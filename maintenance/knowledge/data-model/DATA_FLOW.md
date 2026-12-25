# Wenyi 端到端数据流与一致性窗口

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

## 0. 读法与总原则

- 本文每条流程按 **触发/输入 → 写入顺序 → 锁与事务边界 → 失败/恢复 → 一致性窗口** 描述。`VERIFIED` 行号见各段；`INFERRED` 明确标出未运行的后果判断。
- 三个持久化后端共用 Core 服务：`Storage` 协议（`storage/protocol.py`）规定 state_lock/lock/artifact 等语义，但实现不同：PG 用事务 + advisory lock，SQLite 用 WAL 事务 + savepoint，File 用 OS 文件锁 + 原子替换（File 的 `state_lock` 不是事务，无嵌套回滚）。同一流程的“原子”范围必须按后端区分。
- **核心不变量（`VERIFIED`）**：
  1. `target is None` 才表示未译；`target == ""` 是已完成空译文（`translation_batch.py:96-117`）。
  2. 书级初始化以 manifest（PG `initialized` 标记/`save_manifest`；SQLite/File manifest artifact）最后提交为完成标志（`preparation.py:200-222`）。
  3. 源身份是内容哈希 `source_sha256`，导出/审校/发布前再次哈希源文件校验（`input_preparation.py:102-149`；`exporting.py:51,83-85`；`review_workflow.py` 内容 digest）。
  4. 用量是累计账本：`UsageCoordinator` 以二阶段 journal 发布绝对总量；重试/续跑不得重复计费（`pipeline/run/runtime_usage.py:31-81`）。
  5. Review 核心只写影子状态和 review 目录，不写正式章节；只有独立 Autofix 发布服务在 index 保护下写正式 target（`pipeline/autofix/review_autofix.py:1-6,106-182`；`autofix_publish.py:23-133`）。
  6. 工作区 publication 用 before/after 镜像与 approval digest 做三方合并；正式状态仍是权威，undo 是新的发布记录（`editing/publication.py:301-366`；`storage/workspace.py:97-187`）。
- 事件是检查点的一部分：`batch_glossary_extracted` 是批次术语抽取是否完成的持久依据（`translation.py:303,388-402`；`run_store.py:794-831`；`sqlite.py:1222-1237`；PG `storage_pg.py:751-767`）。

---

## 1. 项目创建、上传与源身份

### 1.1 创建项目（Web/Desktop 共用路由逻辑）

- **输入/触发**：`POST /projects` multipart：`ProjectCreate`（name/source_lang/target_lang/strategy/prepare/pdf_backend/translation_mode/glossary_notes/prompt_genre/location）+ `UploadFile`（`routers/projects.py:67-125`；schema `schemas.py:18-51`）。
- **写入顺序**（`routers/projects.py:70-125`）：
  1. `input_format` 按扩展名/显式 fmt 判定；同源/目标语言直接 422。
  2. `pid=uuid4().hex[:16]`；调用宿主 `new_project_dir(pid,name,location)`（Web 返回 None；Desktop 走 `library_location.admit` + `paths.project_in`，`local_backend.py:227-241`）。
  3. `save_source` 流式写入 `<project_dir>/source-<uuid>.<suffix>`，边读边 SHA-256，限制 512 MiB；空文件/超限删除候选文件并报错（`source_upload.py:70-115`）。
  4. 在 `registry_guard()` 内读当前全局配置（取默认模板、继承全局路由），生成 strategy/config 文档；`repository.create_project` 插入 project 行（状态 `uploaded`，带 source 元数据 `source_path/sha256/fmt/original_filename`、`initialized=false`、`config`；Desktop 额外写 `library_root` 并 `_remember_root`）；Web 在同一连接上插入，Desktop 在同一 catalog 事务中完成（`local_backend.py:415-473`）。
  5. 失败回滚：配置校验/DB 写失败时 `source.path.unlink`（只删新源文件，不删目录）；`BaseException` 同样清理源文件后重抛（`projects.py:112-117`）。
  6. 调用 `start_job(pid, "prepare" if prepare else "parse", params={"preview": True})`。若返回 503（队列不可用），源与失败 job 保留，项目状态改为 error，返回 `ProjectDetail` 供重试（`projects.py:118-125`；`job_service.py:48-80`）。
- **锁/事务**：Web 的 `registry_guard` 是 settings 共享 advisory lock；项目创建本身无项目写锁（项目尚未存在）；Desktop 创建无项目写锁但 catalog 用 `BEGIN IMMEDIATE`。`start_job` 取得项目 `project_write` 非阻塞锁后才 admit/入队（见 §1.3）。
- **一致性窗口/失败**：
  - 源文件先落盘、project 行后插入；若插入失败，清理源文件但可能遗留空项目目录（Web 默认 `<DATA_DIR>/<pid>` 或 Desktop 自定义目录）——`INFERRED` 小概率垃圾目录，无 reconciler。
  - 若源文件落盘后进程崩溃，留下无 catalog 行的 `source-<uuid>` 文件（孤儿）；不会误发布 project。
  - 若 project 行提交后入队前崩溃/返回 503：project 状态保持 `uploaded`/`created`，无 job 或 job 为 queued；调用方可 `resume`/`translate` 重试（见 `routers/projects.py:249-264`；`test_creation_queue_failure...` 是 PG-gated）。

### 1.2 替换源文件（未初始化项目）

- **触发**：`POST /projects/{pid}/upload`（`routers/projects.py:159-182`）。
- **顺序**：`project_write`（非阻塞 write 锁）→ 读取项目（锁内）→ 若 `initialized` 则 409（已初始化禁止替换源）→ `effective_config` 校验 fmt → `save_source(pid,file,fmt)` 写新 `source-<uuid>` → `storage.state_lock()` 下 `delete_artifact("preview.json")`、`delete_artifact("parsed_document.json")` → 释放 state lock 后 `repository.set_project_source(...)` 更新 catalog/项目源身份（Web PG update；Desktop catalog update）。离开 project_write 后 `start_job(pid,"parse")`。
- **锁/失败**：整个上传/清理/发布在项目写锁内；缓存失效（删除解析缓存）必须在发布源身份前提交（注释 `projects.py:178-180`）：若失效率失败，删除新源文件并保留旧源身份；若更新项目源身份后响应丢失/崩溃，保留完整新候选源（不删）。`parsed_document`/`preview` 与新源 hash 不匹配，后续解析不会误用旧缓存（`load_parsed_document` 校验 `source_sha256` + `ingest_config`）。
- **一致性窗口**：更新 catalog/源行后到 parse job 完成前，旧 preview 已删、新 preview 尚未生成；读取 `get_project`/`preview` 会走 “未初始化 → parsed_source（无匹配缓存）→ None → 422/409”。
- **孤儿**：每次替换留下旧 `source-<uuid>` 文件；没有清理旧源的代码（`INFERRED` 磁盘增长）。

### 1.3 任务 admission/入队（通用）

- `start_job`（`job_service.py:33-81`）：校验 kind→`TASK_FUNCTIONS`；取得 `project_write`（非阻塞 `storage.lock(blocking=False)`；项目 `status` 在 `RUNNING_PROJECT_STATUSES` 时 409 busy；`project_service.py:39-53`）。
- 若已有同 kind 的 queued/running job，返回 `{"job_id": active}` 复用；否则 `run_id=uuid4().hex`，`runtime_document(config)` 冻结完整执行配置（含路由/模型定义），`jobs.admit_job` 在同一事务/事务型操作中插入 queued job 并把 project status 置为 `parsing|preparing|translating|reviewing`（PG `adapters.py:141-147`；Desktop `local_backend.py:929-960`）。
- `await enqueue(task, _job_id=run_id, project_id=pid, run_id=run_id, **params)`：Web 为 Arq HMAC 签名任务；Desktop 为 `LocalRuntime.enqueue`（内存队列/任务）。若 enqueue 抛异常或返回 None：`jobs.fail_admission(db_id, project_previous_status, error)` 把最新 queued job 置 error，project 回到旧 status（Desktop/PG 都做 compensation；`adapters.py:149-159`；`local_backend.py:962-976`），HTTP 返回 503 `QUEUE_UNAVAILABLE`。
- **一致性窗口**：job 行与 enqueue 不是同一原子事务（DB 先写、Redis 后投递）。可能 DB 有 queued 而 Redis 无任务（enqueue 前崩溃/网络失败由补偿或 recovery 处理；补偿也可能失败）。Web recovery 每 30s 对 >2 分钟且锁未持有的 queued/running job 检查 Arq 状态并暂停/失败（`workers/recovery.py:25-93`；见 DATA_FLOW §9 与 STATE_MACHINE）。Desktop 由 `LocalRuntime` 的 `_submitted` 去重及 `recover()` 处理。

---

## 2. 准备与初始化（Preparation）

- **入口**：`PreparationService.prepare`（`pipeline/prepare/preparation.py:83-123`）由 `Orchestrator.prepare/prepare_for_translation/run` 调用。整个 `with store.lock()` 内执行；若 `store.exists()` 直接走 `_resume_existing`（校验 source hash/可续跑条件、记录 `run_resumed`）。
- **解析（可在 prepare 前由 parse job 执行，也可在 prepare 内执行）**（`input_preparation.py:92-149`）：
  1. 计算实际 `digest=source_sha256(input_path)`；若传 `expected_sha256` 不匹配则拒绝；若已初始化校验 manifest source 身份与 PDF 格式/解析器一致。
  2. `load_parsed_document`：读取 `parsed_document.json`，仅当 `source_sha256==digest` 且 `ingest_config==ingest_config(config)`（source/target lang、max_tokens_per_segment、pdf_backend、babeldoc 参数）时复用；MinerU PDF 还要求 `mineru_epub_sha256` 且缓存 EPUB 可读；EPUB 模板对象 schema 必须 `==1`；否则重新 `load_document`。
  3. 解析后再次哈希源文件确认未变；新解析写 `parsed_document.json`（`{source_sha256,ingest_config,document}`）。`parse_source`（`execution/operations.py:30-50`）另写 `preview.json` 并返回 `uploaded`。
  4. 解析文件写缓存 `storage.source_dir`（MinerU/BabelDoc 缓存、EPUB 缓存），与 artifact 同处 run_dir 但非状态表。
- **初始化（`_prepare_locked/_initialize_document`，`preparation.py:131-240`）**：
  1. 进入 `store.lock()`（外层）后再次检查 `store.exists()`；`store.begin_initialization(source_hash)`：File/SQLite 校验 hash、若存在未完成 `.initializing.json` 且 hash 相同则先 `recover_usage`；File 会删 chapters/reviews/analysis/glossary 等派生状态，SQLite/PG 清对应表/artifact（见 DATA_MODEL/ER）；File 同源保留 events/usage/review/preparation 的一部分，SQLite 同源保留 events/usage/reviews/preparation；PG 同源保留 events/usage 及非 timing artifacts、但清 chapters/glossary/conflicts 并把 manifest/meta/analysis/annotation_contexts 置空。**保留策略三套不完全一致**（`CONFLICTING`，静态可比对）。
  2. 可选 `select_paragraphs`（自定义工作流跳过段）；自动源语言时用样例调用语言检测模型（`detect_language_ai`，：318-328），写事件。
  3. `apply_language` + `Config` 派生各 `PolicyPlan`；`stage_document(doc, source_hash)`：写 manifest 草稿（不含 initialized）+ chapters/segments（`storage/run_store.py:445-490`；`sqlite.py:609-646`；`storage_pg.py:224-259`）。
  4. `initialize_policies`：`persist_plan` 写 analysis/translation 的不可变 `language-policies/<fp>.json` 并日志事件；写 `language-policies/checkpoint.json`（`pipeline/run/language_policies.py:12-18`）。
  5. `ensure_chapter_digests`（若 `book_understanding`）：每章基于完整源文生成/复用 digest；写 `preparation/digests/<hash>.json`（`{digest}`）并 `save_chapter` 更新 `chapter.meta.source_digest*`（`book_understanding.py:141-229`）；可并行 `prescan_concurrency` 线程；失败时汇总已成功结果后抛错；`finally usage.flush(scope="prescan")`。
  6. `_analyze_document`：从当前文档取样本；按 source_hash、sample、digests、analysis policy task_fingerprint、llm 配置哈希 `preparation/analysis/<hash>.json` 作为付费缓存；写 `analysis.json`（含 `book_synopsis` 等在后续 `ensure_understanding` 中加），并设置 `analysis["language_policy"]` 与 `style_policy`；`finally usage.flush(scope="analysis")`（`preparation.py:242-279`）。
  7. `manifest["initialized"]=True`；`save_manifest(manifest)` 最后提交（PG 更新 initialized + 章节upsert；File/SQLite 原子写）；`bind_timing`；`finish_initialization`（删 `.initializing`/清 `initialization_sha256`）；写 `run_initialized` 事件（`preparation.py:218-239`）。
  8. 整个 `_prepare_locked` 的 `finally` 调 `usage.flush(scope="prepare")`（`preparation.py:148-151`）。
- **锁/事务**：run lock 覆盖整段；各 storage 写方法内部取 state_lock/事务（PG state_lock nested savepoint；SQLite savepoint；File atomic file + `.state.lock`）。`usage.flush` 自身在 state_lock 提交 `usage-pending` 后再开一次 state_lock 发布（§7）。
- **失败/恢复**：
  - 在 manifest 提交前失败：`.initializing.json` 保留（File/SQLite `initializing.json` artifact；PG `projects.initialization_sha256` 非空、initialized false），manifest 不完整；重试时同源 hash 会 recover_usage（已有付费调用的账本）并清理/重建派生；异源 hash 清旧派生。未提交的 `preparation/*` 缓存可能保留（同源允许复用）；下次模型调用复用缓存需 hash 一致。
  - manifest 提交后、`finish_initialization` 前崩溃：File/SQLite `exists()` 已 true；File `clear_stale_initialization` 在构造/新运行时可删除 stale marker（`run_store.py:426-442`）；PG 遗留 `initialization_sha256` 但 initialized true（`finish_initialization` 可后续清，无功能阻断）。`usage-pending` 在该窗口仍存在，下一次 `activate`/runner 会 `recover_usage`（`preparation.py:283`；`runner.py:202`）。
  - digest/synopsis/analysis 失败：digest 失败会阻止初始化完成（manifest 不写）但成功章节摘要与事件已落盘；synopsis 失败可降级（写 `book_synopsis_failed`，空串返回）不阻止翻译；analysis 失败按异常上抛（manifest 不写）。
- **一致性窗口**：manifest 写出前，chapters 已存在但 `exists()==false`；此时读取 preview/parsed 走缓存，不把半初始化状态当正式项目。`analysis.json` 可能包含旧 summary/digest 缓存（键控 hash 才复用）。`run_initialized` 事件在 manifest 之后，若崩溃缺失不影响状态。

---

## 3. 翻译批次（标准 / 术语检查点）

- **入口**：`TranslationService.run` → `translate_chapter(ci, store, glossary, ...)`（`translation.py:243-316`）；外层 `Orchestrator.run` 有 `store.lock()`（`orchestrator.py`）。
- **章开始**：`with store.state_lock(): chapter=load_chapter(ci); self._precision.recover_publications(store, chapter)`（`translation.py:266-268`）。若章无 `text_segments`（全空/跳过段）直接 `set_chapter_status(ci,"done")` + `chapter_skipped` 事件。
- **准备**：构造 `_ChapterRun`（`translation.py:273-300`）：内存持有 `chapter`、`segments=text_segments`、术语 `run.terms`、上下文 `Lookahead`/`BabeldocContext`、引用、可选 `GlossaryNotes`；`run.extracted = store.completed_batch_glossary_keys(ci)` 从 events/artifact records 恢复本已抽取批次键；`run.terms=glossary.all_terms()`。
- **批次循环**（`translation.py:305-315`）：`_chapter_batches(chapter)`（按 token 预算分组，再按 `target is None` 的完成状态分组 `resume_batches`，`translation_batch.py:96-117`）逐个串行：
  1. 若 batch 全部 `target is not None`：`_resume_batch`（`:327-365`）：`_align_batch_context`；若 `batch_glossary_key(start,len)` 已在 `run.extracted`（或 BabelDoc 覆盖）则跳过抽取；否则补抽取并加 key；写 `batch_skipped` 事件（带 segments 快照）。
  2. 否则 `_translate_batch`（`:367-402`）：
     - `_plan_batch`：懒刷新术语（仅当变化后）、取 `recent_context`（实时从正式 target 向前/邻章读）、`lookahead`、当前章 source digest、annotation refs，`BatchPlan.capture` 深拷输入。
     - `_save_batch`（`:432-460`）：标准模式 `TranslationBatchExecutor.execute`（Translator.draft → 可选 Polisher.refine）→ `continue_slices` 处理长段续段边界 → 将 targets/before_polish 写回内存 `run.chapter.segments` → `store.save_chapter(run.chapter)`；precision 模式走 §4。注意：**内存中保存的是整章对象，保存时整章写回**（`translation.py:444`；PG 的 `save_chapters` 只对实际差异段写/记录 revision，但整章对象仍可能覆盖并发修改；生产 Web 靠运行期 project_write 拒绝人工编辑）。
     - `_align_batch_context`：annotation/docx 样式对齐可能修正早先/当前段偏移（`translation.py:490-508`）。
     - 写 `batch_translated` 事件（含本批 index/source/target 快照）；`run.done += len(batch)`。
     - `extract_batch_glossary`（`:549-583`）：`GlossaryExtractor.extract_and_store` 用本批 source+target+全章历史/证据/notes admission 抽取并 upsert 术语/冲突；写 `batch_glossary_extracted` 事件（chapter/start_index/count/summary）；`run.extracted.add(key)`。**事件在抽取函数返回后写**；若抽取异常按 Stage 2 TD-02 线索 agent 默认可能吞错返回空列表并仍写该事件（这是 CONFLICTING/风险，详见 COUPLING 与 Stage 2 报告，本文不更改结论）。
     - 可选 `run.notes.maintain` 维护术语笔记；`update_translation_history`；`run.terms_changed=True`。
     - `usage.flush(scope="batch")`（在 batch 循环尾部，每批后，含第 1 支路）→ 付费调用优先记账，崩溃不丢已收费用量。
  3. `_finish_chapter`（`:462-488`）：全章范围再抽取一次术语（address/speech/fixed expressions 需全章），`log_event("chapter_glossary_extracted")`，`store.save_chapter_with_status(run.chapter, "done")`（File：ChapterPublication redo journal；SQLite/PG：同 state 事务章节+status），`chapter_done` 事件。
  4. 章目标全部非 None 后，上层做标题翻译（`TitleTranslationService`）及 fallback 修复（Stage 2 已验证；本文不展开）。
- **锁/事务**：整个 run 持 run lock；单次存储 API 各自取 state_lock/事务。`save_chapters` PG 批大小 500 chapters / 1000 segments，在 state_lock 单事务/MERGE 差异更新（`storage_pg.py:382-496`）；SQLite 批 500 单事务（`sqlite.py:710-769`）。
- **失败/恢复**：批次中模型调用失败：内存章未保存该批（除非后备/部分成功）——`INFERRED`；已保存的先前批次/术语/事件/usage 可复用。`batch_translated` 写完但 `batch_glossary_extracted` 未写时崩溃：续跑时 batch 全已译→`_resume_batch` 见无 key→补抽取；`batch_glossary_extracted` 已写而 `run.extracted` 丢失：从 events 恢复并跳过抽取。`save_chapter` 后 alignment/事件前崩溃：章节已保存但未对齐/未记事件；续跑 `_resume_batch` 会补 alignment（`_align_batch_context`）并据事件决定补抽取。`save_chapter_with_status` 在 File 用 `.chapter-publication.json` 恢复双写。
- **一致性窗口**：术语写入发生在“本批译文保存之后”，因此术语提示库可能领先于下一批（设计使然）；但任何术语/译文回退只影响后续批次，不回溯已保存章节。章节状态只在 `_finish_chapter` 置 done；崩溃在最后一步前会重跑剩余/补对齐。

---

## 4. Precision（三稿综合）草稿、发布与恢复

- **入口**：`TranslationService._save_batch` 在 `pipeline.translation_mode=="three_draft_synthesis"` 时：`_PrecisionRun(plan, store, checkpoint=usage.flush(scope="precision"), ...)`（`precision.py:147-213`）；要求 `pipeline.polish=True`（`:51-52`）。
- **绑定/key**：`binding` 包含 version=3、source_sha256、plan asdict、translation policy `task_fingerprint("precision")`、`glossary_reading_source="ja"`、inference（`translation.body`,`polish.body`）、可选 `incremental_note_view=1`（若启用 notes）与 `protected_objects` 指导；`fingerprint=identity(binding)`；`key=precision/chapters/{ci}/{start}-{count}/{fp}`（`:192-211`）。这意味着任何 plan/term/上下文/策略/路由变化都换 key，不会误用别的付费草稿。
- **执行顺序**（`_PrecisionRun.execute`，`:227-279`）：
  1. `read("result")`：有已保存精度结果→还原并 `prepare_publication` 返回（结果文件包含 `result.json` 或 legacy `ready.json` 的 payload 和引用）。
  2. 否则 `legacy = read("ready") or read("synthesis")`；有则迁移为 `result.json`（保留旧 `legacy_unrecorded_request` 标记）。
  3. `prepare_metadata`：归档 plan（`freeze_plan` 在 archive 存 `plan`/`glossary_ref` 等）并写 `meta.json`（schema=2），构造 `PrecisionRecords`（init 归档 environment/declared models）。
  4. 若含 alphabetic source：`generate()` 三个候选（`_DRAFT_IDS=T1,T2,T3`）：
     - 每个候选先 `read("drafts/<id>")` 已有则复用；
     - 否则查该 stage 的 `PrecisionRecords.completed(stage)`：扫描 `calls/<stage>/*.json`，校验 `record_hash`/fingerprint/stage，取最新 `status=="completed"` 的 targets 并写回 draft（`precision_records.py:153-175`）；
     - 仍无则提交线程池（3 workers）调用 `step(stage).draft(inputs)`（内部 record 回调）；每个完成后在 `state_lock` 归档 targets 并 `self.write("drafts/<id>", {targets_ref,call_ref})`，`write` 触发 usage checkpoint；汇总所有结果，任一失败在保存成功兄弟后抛首个异常（`:429-464`）。
     - `PrecisionRecords.record`（`precision_records.py:53-148`）：在 state_lock 写 `calls/<stage>/<uuid>.json`（status=started，含 archive 消息/env/model refs）→ 调模型 → 收到原文立刻在 state_lock 写 `response`、`events`、`usage_known`、status=received（即使校验失败也保留诊断）→ `validate(raw)` → 成功写 `targets_ref`、status=completed、finished_at；异常写 status=`failed`（Exception）或 `interrupted`（非 Exception 如取消），带 error_type/error_category（invalid_output/archive_storage_failed/provider 字段）并尝试持久化；若失败持久化本身异常按分支处理。每次写入 `record_hash=identity(payload)`。
  5. `synthesis`：先 `records.completed("synthesis")` 恢复已收付费结果，否则调用 synthesis；得到 targets 后 `references(targets, drafts[0], call_ref)`（archive 内容引用）。
  6. `result = self.result(payload); self.write("result", payload)`（`result` stage 写 `result.json`，触发 usage checkpoint）；`prepare_publication(result)` 写 `publication.json` 的初始/更新状态（保留 existing status，默认 ready；目标 hash/source_hashes/segment_indices/result_ref）。
  7. 异常：写 `precision_batch_paused` 事件后重抛（`:271-279`）。usage 由每次 `checkpoint()` flush（失败也可能保留已完成调用的付费记录）。
- **章节发布**（`TranslationService.save_precision_batch`，`:510-547`）：在 `store.state_lock()` 下：
  1. `PrecisionBatchExecutor.prepared_publication(store,result)` 校验 `publication.json` 存在、status ∈ {ready,published}、`target_hash==identity(result.targets)`、fingerprint 与 key 匹配、`source_sha256==manifest.source_sha256`（`precision.py:64-76`）。
  2. 校验 publication.segment_indices == plan.segment_indices、targets/before 长度；加载*最新*章，取 `text_segments[start:start+len]`，要求 segment.index 序列和 sources 与 plan 一致（源文未变）。
  3. `continue_slices` 处理续段（把模型输出按 cont 段恢复空格）；对每段：若旧保存 target 非空且不是 `(target,before_polish)` 或 `(model_target,model_before)` 任一等价，说明人工已改→抛 `PrecisionError("...edited before publication...")`，不覆盖。
  4. 写回 `segment.target/target_before_polish`，`store.save_chapter(chapter)`（同事务/幂等差异）；返回章以便后续 `run.chapter` 使用。
  5. 事务外 `PrecisionBatchExecutor.mark_published(store,result)`：校验后把 `publication.json` status 置 `published`（`precision.py:78-83`）；随后 `_save_batch` 再进对齐/事件/术语抽取等普通后续步骤。
- **恢复**：
  - 每次章开始 `recover_publications(store, chapter)`（`precision.py:85-144`）：遍历该章所有 `publication.json`，仅 status==ready 且 source_sha256 匹配；读 result_ref（`result.json`/旧 `ready.json`），校验 stage/fingerprint/hash/payload hash、segment_indices；取当前 segments；校验 source_hashes（或旧 inputs plan.sources）、当前 targets==目标 targets、当前 before_polish==draft、target_hash；全部匹配（说明章提交已完成但 marker 未写）→ 将 publication 置 published 并写 `precision_publication_recovered` 事件；不匹配则跳过（可能是旧批次或人工编辑）。
  - 若 publication 已 ready 但保存章失败/只保存部分：重跑 `save_precision_batch` 会重新加载章，旧 target 与目标不符时拒绝，需人工处理；同 batch 重试通常看到旧 target 为空/与模型等价而幂等写入。
  - `PrecisionDrafts` 只读查询（`storage/precision_drafts.py:50-203`）在 `state_lock` 下聚合所有 publication，要求 source 匹配/指纹/payload hash/ready 或 published 下当前 target 与最终 target 一致等，返回候选或 ambiguous/corrupt/incomplete/ source_mismatch，不修改状态。
- **一致性窗口**：draft/synthesis 结果已归档但 `result.json`/`publication.json` 未写：`PrecisionRecords.completed(stage)` 在下一轮按 stage 找回 targets；`publication.json` 已 ready 但章尚未保存：`recover_publications` 无法恢复（它只在章已是 targets 时置 published），重跑会用 `result.json` 和 publication 重新保存/发布。`publication.json` 写后但在 state_lock 内保存章成功、mark_published 前崩溃：recover 会补 marker。人工编辑发生在恢复窗口：保存校验拒绝覆盖（安全失败，候选保留）。

---

## 5. Review（审校）产物与影子状态

- **入口**：`Orchestrator.run_review`（有 store.lock）→ `ReviewAutofixService.resume_pending` 优先补完未发布 Autofix；否则 `ReviewService.run_session`；完成后如开启 `pipeline.review_autofix` 调 `ReviewAutofixService.run`（§6）。HTTP review 任务同样经 `run_review` work kind（`execution/operations.py:53-75`）。
- **打开会话**（`pipeline/review/review_workflow.py:133-244`）：
  1. `usage.flush(scope="before_review")`。
  2. 读 manifest；若有章节 `status!="done"` 拒绝（整书 review 需全部完成）；逐章 `load_chapter`，统计 `text_segments`；`content_digest(loaded)`（`review/session.py:48-68`）。
  3. 构造 `config_snapshot`：source/target lang、review policy fingerprint、硬编码 `"review_glossary_policy":"full"`、`"review_glossary_reading_source":"ja"`、output retries/agent loop 配置、review operations 的 `inference_snapshot`、agent rounds、conflict arbitration、fix loop/rounds/confirmations，再加 `guidance`（style_brief、book_synopsis、章节 source_digest map、可选 object_references_sha256）（`:62-94,164-189`）。
  4. `latest_completed=load_latest_review_result()`；若 status 完成且 metadata.config==snapshot 且 metadata.glossary_fingerprint==当前全术语有序 hash，则复用（跳过并返回保存 result/usage）；否则 `find_resumable(book_run_dir, content_digest, config=snapshot, glossary_fingerprint=...)`（仅当最新可恢复匹配；不检查更新的不匹配 review；`review/run_store.py:406-441`）或新建 `ReviewRunStore` 并 `start`。
  5. `ReviewRunStore.start`（`:196-241`）：若 existing 可恢复（status running/interrupted/failed），保留结果/元数据，更新 workflow_run_id 并清 finished/interrupted/last_error/error，置 status=termination="running"，写 `review_resumed` 事件；否则写 `rounds/metadata.json`（含 `reviewed_content_digest` + metadata/config/glossary_fingerprint），写初始 `result.json`（running/not_started/summary 0/issues []/changes []）并 `review_started` 事件。
- **轮次/分块**：`_review_round`/`ReviewRoundService`/`ReviewChunkService` 在内存 `ReviewSessionState` 维护 shadow overrides、seen overlays、active patches、fix rounds、clean streak、blocked issues；chunks 通过 `ReviewRunStore.write_json` 写 `chunks/*.json`（经 `chunk_id` 缓存）、agent traces 写 `agents/*.json`（`ReviewTraceStore`），round 前/后写 `initial_issues.json`、`dismissed_issues.json`、`pre_arbitration_issues.json`、`arbitration_superseded_issues.json`、`final_issues.json`、`summary.json`、patches/fixer traces 等（`review_rounds.py:173-189,316-397`；`review_results.py:182-256`）；每轮 checkpoint `save_checkpoint`（`checkpoint.json`，含 phase/next_round/target_overrides/seen_overlays/patch_records/active_patches/fix_failures/blocked_issues/round_summaries/clean_streak/fix_rounds/latest_* 等，`review_checkpoint.py:133-160`）。`active_round` 是**实例属性**，用于把 `review_round` 注入事件与 round 路径（`run_store.py:72-80,92-104`）。
- **结束**：`review_results.write_completed(debug,state,loaded)` 汇总最终 issues/changes/final diagnostics 并 `debug.finish(status="completed", termination=state.termination, ...)` 写 `result.json`，`save_review_usage` → `usage.flush(scope="review", review=debug)` 写书/ review 两份账本；写领域事件 `review_finished`。`termination` 值：`clean_confirmed|unresolved_fixes|issues_reported|max_rounds|no_progress|cycle_detected`，异常 `error`，进行中 `running/not_started`，中断 `interrupted`（`session.py:236-373`；`review_workflow.py:396-448`；`review_results.py:257-259,309-311`）。
- **异常/中断**：`ReviewService.run_session` 的 except（`review_workflow.py:415-449`）：`KeyboardInterrupt`/可恢复 provider 中断 → `save_review_usage` + `debug.mark_interrupted`（写 `interrupted`/`interrupted_at`/`last_error` 并保留 underlying result）+ `review_interrupted` 事件；其他 Exception 若为可恢复 provider 中断 → `write_partial(..., resumable)` 写 `interrupted`；否则写 `status="failed"`/`termination="error"` 的 partial result 并 `review_finished` 事件，再重抛。`ReviewRunStore.is_resumable_status` 把 running/interrupted/failed 都当作可恢复（`run_store.py:187-194`）——**failed 可被恢复，可能遮蔽更新的不匹配 review（Stage 2 TD-26/CONFLICTING 线索）**。
- **锁/事务**：整段 Review 在书 run lock 内；`ReviewRunStore` 的事件/initial issues 锁只是单实例 `threading.Lock`（多实例/多线程写同一 review 无共享协调，依赖外层锁；`run_store.py:38-41,92-104,137-159`）；`ReviewRunStore._atomic_json` 经 `storage.write_artifact`（PG/SQLite/File 各有原子/事务性）。正式章节不写（无 `save_chapter` 调用）。
- **一致性窗口**：chunk 已写但 session 崩溃：resume 重新校验 content/config/glossary，复用 chunks/agents/checkpoint；若正式章在 review 后被人工修改，`content_digest` 不再匹配 → 不当作可复用 completed；`load_latest_review_result` 包含 failed/interrupted 结果，调用者需自行按 status 判断。

---

## 6. Autofix 索引发布

- **入口**：`ReviewAutofixService.run(store, outcome, all_terms)`（`pipeline/autofix/review_autofix.py:89-104`），外层 `Orchestrator.run_review` 在释放前调用；`resume_pending` 在每次 run_review 开始优先处理最新 review 的未完成 index（`:55-87`）。
- **准备**（`:135-159`）：
  1. `prepare_identity(debug,llm_config)`：计算 `inference_snapshot(llm_config,("autofix.verify","autofix.fix"))`；`autofix/plan.json` 若已存在且 inference 不同则抛 `"Autofix planning models changed..."`；否则写/保留 plan。
  2. 加载全部章节/analysis/annotation contexts；`AutofixCandidateService.prepare` 在 shadow/evidence 上调 verify/fix 候选，产出 `AutofixCandidates(records,overrides,issue_group_count)`；records status 可为 planned/failed/dismissed/not_applied_no_net_change（`autofix_candidates.py:89,109,150,222,247,269`；`autofix_models.py:58-111`）。
  3. `save_plan(chapters,candidates,inference,debug,outcome)`：为每个 `(chapter,text_index)` override 生成 `PublishLocation`（before/before_hash/target/target_hash、关联 planned record_ids、status=pending、alignment_status=pending），写 `autofix/index.json`（version=1, inference, review_id, status=`applying`, reviewed_content_digest, records, locations），写事件 `review_autofix_planned`。**在改任何正式译文前持久化完整 index**（`:27-78`）。
  4. `usage.flush(scope="review_autofix_agent", review=debug)`。
- **发布**（`AutofixPublisher.apply`，`autofix_publish.py:23-133`）：
  - 按章分组 locations；逐章 `store.load_chapter(ci)`，取 `chapter.text_segments`；按 `index` 顺序处理每个 location：
    - 校验 `index` 为 int 且 0≤idx<len(segments)、target/before 为 str；否则 location status=failed reason invalid_index_location。
    - `current=segment.target or ""`（注意 `None` 与 "" 归一，发布只针对文本）；若 `current==target`：status `no_net_change`（current==before 时）或 `applied`（已有相同 target 非 before，如上次崩溃/重试）；若已有 target 但非 before → 不加入 applied_positions（除非 alignment 未完成? 代码条件 `if current != before and alignment_status!="completed"` 才 rebuild alignment）。
    - 若 `current==before` 且 `text_hash(current)==before_hash`：设置 `segment.target=target`，location status=`applied`，记录 applied_positions，`chapter_changed=True`。
    - 否则（被人工/他处改过）status=`failed`, reason=`formal_target_changed`, `actual_hash=text_hash(current)`。
  - 若章有变化，`store.save_chapter(chapter)`（整章保存，正式 state）；对每个 applied_positions（去重且非 failed/已 completed）：调用 AnnotationService.align_annotations_after_batch、DocxStyleService.align_styles_after_batch 刷新字符偏移元数据；location alignment_status=`completed`；否则 failed 行可能无 alignment 更新（`failed` 会在后续条件跳过）。
  - **每章结束** `debug.write_json("autofix/index.json", index)`，使已发布章节的状态与正式章同步落盘。全部章后：按 `(chapter,index)` location 状态回填 records：planned→applied；no_net_change→not_applied_no_net_change；failed→not_applied；保留其他已有状态（已 applied/failed/dismissed 等不重写）。`has_failures` 包含 record status failed/not_applied 或 location failed → index.status=`partial` 否则 `completed`；写 index。写 `review_autofix_finished` 事件只在 finish 中发。
- **收尾**（`AutofixPublisher.finish`，`:135-203`）：汇总 `autofix={enabled:true,status,index:"autofix/index.json",applied_segment_count,applied_change_count,applied_issue_fix_count,failed_issue_count,failed_record_count}`；若 result.autofix 已存在且 index 路径与 status 相同则直接返回（幂等，不重复日志）；否则更新 result.summary 的 `autofix_applied_segment_count`/`autofix_failed_issue_count`、写 `result.json`，追加 `review_autofix_finished` 到 review events 与 store events；返回 `ReviewOutcome`。
- **恢复路径**（`resume_pending`）：只看最新合法 review（`list_review_ids` 倒序）：index 不存在返回 None（让正常路径重新规划，不 bypass 到更老 index）；status=`applying` → 重新打开 debug 记 `review_autofix_resumed` 并 `_apply_index`；status ∈ {completed,partial} 且 result 缺 `autofix` dict → `finish` 补 result 摘要；否则返回 None（不发布更早 index）。`run()` 对 existing index applying/completed/partial 走相同逻辑（`:121-133`）。
- **锁/一致性**：整个 ReviewAutofix 在书 run lock 内；每个 chapter save 单独事务/锁；index 文件在 apply 每章后写，但在章内多个 location 修改完成并 save 后才写 index。崩溃点：
  - 在 chapter save 后、index 写前：重试加载 index 仍 applying/pending；当前 target 等于 target（applied 分支）时**不会再次设置**，会记为 `no_net_change` 若 current==before? 若 current==target 且 target != before → status applied、加入 applied_positions（如果 alignment_status 未 completed），再更新 index；不会重复改译。
  - 在 chapter save 前：index 仍 pending；重试按 before/hash 正常发布。
  - 人工在 index 写后修改正式 target：current != target 且 current != before 或 hash 不匹配 before_hash → failed `formal_target_changed`，**不覆盖**人工译文；该 location record 列为 failed/not_applied，index partial。
  - 在所有章节发布完、finish 写 result 前崩溃：index status completed/partial，result 无 autofix；`resume_pending`/`run()` 调 finish 补齐。
- **边界**：`pipeline/autofix` 只写 `save_chapter`、annotation/docx align 元数据与 review result/events/index；不写 manifest 的章节状态/术语库（AGENTS 不变量）；`ReviewAutofixService` 的 `all_terms` 只作为候选验证上下文，真正 glossary 由主翻译阶段保存。

---

## 7. 导出：快照 → 渲染 → 发布 → 保留/清理

- **请求/准入**（`routers/export.py:54-100`；Desktop native plan `routers/desktop_export.py:50-95`）：
  1. `require_project`；`resolve_input` 在 `asyncio.to_thread` 中读项目/配置生成 `fmt, options, config_snapshot`（`runtime_document(config)`；`_resolve_input` `export.py:37-51`），避免阻塞 loop 的解析读。
  2. `exports.admit_export(pid,fmt,options,uuid4().hex,snapshot,source={source_path,source_sha256,source_meta,fmt,initialized})`：
     - Web `adapters.PostgresExports.admit_export`（`:220-248`）在单连接事务内取 export-history xact lock；若项目不存在 404；查同项目、同 fmt、同 options、同 config_snapshot、同 export_source 的 queued export job + pending export，有则返回已有（created=False）；否则插入 `exports`（pending）+ `jobs`（kind=export，params={export_id,export_source}，params.config_snapshot=snapshot，run_id）。提交后返回 `ExportAdmission`。
     - Desktop `LocalBackend.admit_export`（`local_backend.py:978-995`）在 catalog `BEGIN IMMEDIATE` 内检查 removing/project 存在，**每次都新建 export+job**（无 PG 的 queued 去重），同事务提交。
  3. `await enqueue("run_export", _job_id=run_id, project_id,run_id,export_id,fmt,...options, parsed_source_sha256 if not initialized)`；失败则 `fail_export_admission(job_id,error)`（PG CTE/Desktop transaction 把 job 和 pending export 置 error）并抛 503；队列返回 None 同样补偿。
- **Worker 执行**（`execution/exporting.py:88-131`）：
  1. `with closing(storage_for(pid)) as storage, storage.export_lock(export_id)`（PG session advisory `export:<id>`；SQLite `.export-<sha>.lock`；Desktop 同）；若 request.run_id，`_matching_job` 验证 job kind/项目/export_id 且 status==`queued`，否则直接返回 export_id（不抢）。`claim_export` 在 export-history 锁下按 owner/job 校验把 job queued→running、export pending→running，失败则返回。
  2. `render_export`（`:27-85`）：
     - 计算源 `source_digest=sha256(source)`；取 `project`、config（优先 job params 的 `config_snapshot`，否则 effective config；`bindings.build_config_for` `:59-77`）。
     - `out_dir=Path(exports_dir(pid))/str(export_id)`（Web `DATA_DIR/<pid>/exports/<id>`；Desktop project exports 目录），`mkdir(parents=True,exist_ok=True)`；`out_path=out_dir/export_filename(...)`。
     - 快照：若 `parsed_source_sha256 is None`（已初始化项目），`storage.create_export_snapshot(actual_sha256=source_digest)`：PG 在单连接 `SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY` 事务读取 manifest+全部 chapters 并校验 source hash（`storage_pg.py:567-584`），SQLite 在一个 `_read_lock` WAL 快照中读取所有章（`sqlite.py:653-674`），File 在 state_lock 读取；否则（未初始化但有 parsed_document.json）校验 parsed cache 的 source_sha256 一致，load parsed document，构建 `ExportSnapshotStore.from_parsed_document(run_dir, document, source_digest)`（`run_store.py:839-850`）；若缓存不匹配/缺失抛错。
     - `with storage.assemble_lock()`：构建 `BookExport(snapshot, source, format,... )`；`persist_plan(storage, edition.policy)` 写 `language-policies/<fp>.json` 并日志事件；`edition.write(out_path, pdf_timeout=...)` 渲染（Rust native/format writers；输出写到私有 `out_dir`）。
     - 渲染后再次 `source_sha256(source)==source_digest`，否则抛 `"Source changed during export..."`（输出文件已写但不会发布）。
  3. `dependencies.exports.publish_export(pid,export_id,output,job_id=...)`（Web `export_retention.publish_export:62-106` / Desktop `local_backend.publish_export:1311-1363`）：在 export-history 锁内校验 output 是项目导出目录内真实文件（防止越界/符号链接），读取 size；更新 job（若给定）running→done 且 owner 匹配，更新 export pending/running→done 写相对 path/size/completed_at；把超过 5 个的旧 done export（按 completed_at/created_at、id 倒序）标 `deleting`；提交。若有 expired，立即 `_try_cleanup`。
  4. 异常：`except BaseException` 在 `export_lock` 内调 `fail_export`（`export_transition` 要求 owner job 匹配/最近状态；job queued/running→error、export pending/running→error；若旧记录 job 已是 error 则只保留旧 error 并修 export）；再抛出。
- **保留/清理**：
  - Web `export_retention._remove_expired_files`（`:129-159`）：export-history session lock（pooled conn）→ 查项目 status=deleting 的 exports → commit（不持事务）→ 逐个校验 path 在导出目录内（`export_path`），HTML 同时删 `<stem>.assets` 目录、删文件；成功 list 后 `DELETE FROM exports ... WHERE status='deleting'` 并 commit；失败日志并保留 tombstone 待重试。`open_export`（`:162-175`）取 shared history xact lock，校验 status=done、path 合法存在后先 `open("rb")` 再返回句柄（锁随事务结束释放，但文件句柄已开；PG 行保留直到清理）。
  - Desktop `publish_export` 将旧 export 标 deleting 后 `_cleanup_exports`：在 history OS lock 下检查 `_export_leases`（内存 refcount，`open_export` 打开成功且加 lease），跳过有活动下载的，删文件/资产后删除 catalog 行（单事务 id）；`_release_export` 在最后一个下载句柄 close 后重新取 history lock 尝试清理。`recover_export_cleanup(pid)` 可重试 tombstones。
  - 失败/中断：渲染失败时 export/job=error，**已写入的私有 `<export>/` 输出不删除**（`exporting.py:99-107` 无清理调用；`export_retention` 只处理 done/deleting，Desktop `_cleanup_exports` 只处理 status=deleting）→ 失败的大导出会留下磁盘文件（`INFERRED` 长期泄漏；`remove_project` 才清）。成功但被保留淘汰的空 `<export_id>/` 目录不删除（文件删除后留下空目录；占用小，但目录数量增长）。下载中的 Desktop 文件由 lease 保护；Web 用 shared lock 只保护到 open 完成，后续删除依赖 Unix open handle 语义，Windows rmtree/unlink 失败会保留 tombstone（`INFERRED`）。
  - Worker 中途退出：job 仍 running/export running；Web recovery 2 分钟后取 export_lock 并尝试 fail_export（`workers/recovery.py:71-83`）；Desktop 启动/周期 `_interrupt` 同理；如果渲染文件已写但未 publish，保持 error 后仍残留文件。
- **取消**：`exporting.run` 捕获 CancelledError 后 `await asyncio.shield(task)` 等待渲染与 publish 完成再抛出（`:122-131`）；因此取消/超时不会立刻释放 export 槽，也没有部分发布（除非异常路径 fail_export）。Desktop `LocalRuntime` shutdown 会等待 active 或由 30s watchdog 强制退出（见 STATE_MACHINE），`INFERRED` 强制退出时留下 running 行+私有输出，由下次 recovery 失败化。

---

## 8. 工作区修订、发布与撤销

- **打开/创建**：`Workspaces(store, source_sha256)`（`editing/workspace.py:22-44`）要求 `store.exists()` 且 manifest `source_sha256` 匹配；记录 `identity={source_sha256,source_lang,target_lang}`。`create(name,parent=None,revision=None)`（`:46-75`）在 `store.lock()` 内：无 parent 时 `Book.capture(store)` 冻结当前正式书（含最新 review 的 capture）；有 parent 时 `read(parent,revision)` 取已有版本；snapshot `{identity, ...Book.freeze(store)}` 写 `workspace-bases/v1/<digest>.json`（若已存在比较内容否则 `ArtifactCorrupt`）；创建 `Revision(workspace=uuid4().hex,revision=0,summary=name,baseline=ref,parent,parent_revision,review_snapshot=...)` 并 `_append`（state_lock 校验 identity/head/revision 连续性后写 `workspaces/v1/<ws>/0.json`）。
- **编辑/应用**：`apply(EditPlan,dry_run)`/`restore` → `_submit`（`:267-315`）：`_head` 取当前 head 必须等于 `base_revision`/`expected_head`；若 `before` view 缓存缺失或 restore 则重读 history+baseline；应用 `apply_edits` 到 `Book.branch()` 副本（只在内存覆盖 terms/chapters/decisions）；`differences(before,after)` 和 `position_warnings`；`dry_run` 不写，否则 `Revision` 以 `operations` 追加（`_append`：state_lock + `_head` + write artifact）并更新 `_views` 缓存。`restore` 通过 `Revision(restore=number)` + `_submit`，`_view` 反演到被引用版本，历史仍追加。
- **工作区试运行**：`editing/execution.run(storage, project, source, workspace, expected_head, stage, config, ...)`（`:89-157`）：`check_head`；构造运行请求 → `run_id=digest({request, config.model_dump})`；在私有 `WorkspaceStorage`（`workspace-runs/<run>/`）上 `workflow_lock` → `_seed(branch, book)`（若 branch 未初始化：begin_initialization → save each chapter → seed_terms → analysis/contexts/policies → log checkpoints → **manifest 最后** → finish_initialization；`:66-86`）；写 `workspace-attempts/<ws>/<run_id>.json`（首次）；`_private_runner(config,branch)` 运行现有 pipeline（`stage=review` 为 run_review，否则 run 指定章/至某章）；最后校验源未变，从 branch `Book.capture` + 保留 book.decisions + 最新 review capture，调 `project.save_run(workspace, expected_head,...)` 追加 result snapshot revision（先冻结 Book 到 workspace-objects，再追加 Revision(result=ref,run=run_id)）；返回历史与 branch usage。失败/中断：branch 与 attempt 文件保留（可重开重试）；不会自动追加 revision；`attempts()` 读取 attempts 和 branch usage 供展示，不移动 usage。
- **Publication 预览/确认**（`editing/publication.py:301-366`）：
  1. `with store.lock()`：若任何最新 review 有 autofix `status=="applying"` 拒绝（“先完成 pending Autofix”）；否则继续。`live=Book.capture(store)`；若 `undo` 参数给定：取 publication `store.publication(undo)`（校验 source_sha256），`_reverse(live,record)` 得到 `common,proposal`（before/after 反演）；否则必须给 `workspace,expected_head`，`check_head`，`common=project.read(lineage(workspace)[-1][0],0)`（fork 根初始版本），`proposal=project.read(workspace,expected_head)`；`live.adopt(common,proposal)` 共享相同对象/段做身份比较。
  2. `keys=_apart(live,proposal)`（比较所有 proposal 章中非同一段对象的 segment → 需要合并的段集合）；`selected=_paragraphs(proposal,set(only))`（整段边界扩展）；`base=_cells(common,keys)`；非 undo 时 `_exchange(...)` 把基线经已发布 deltas 移动到 workspace 与项目共同状态（forks 冲突处理）；`_merge(base,live,proposal,keys,selected,reversing=...)` 三方合并：冲突 → conflicts（concurrent_edit / unresolved_term / incomplete_chapter），合并 terms/manifest/title/status/metadata/segments；产生 changes/conflicts/warnings。
  3. `images=_images(live,merged)`：对 manifest、terms、以及 `_apart(live,merged)` 的段记录 `{before,after}` 全对象；`request={workspace,revision,undo,source_sha256,images}`；`approval=digest({"request":request,"live":project.fingerprint(live),"selected":sorted(only)})`。
  4. 若 `confirm is None`：返回 `{changes,conflicts,warnings,approval(images非空且无冲突时)}`，**不写正式状态/不写 publication**。客户端需保存 approval。
  5. 若 `confirm` 给定：必须等于 approval、无 conflicts、images 非空，否则 `ValueError`；再 `with store.state_lock()`：再次 `project.check_head`（若 workspace）且 `live == Book.capture(store)`（重新计算 fingerprint/当前书），任何变化 → “Project changed during publication. Preview again.”；`store.publish({**request,created_at})`。
- **发布落盘/redo**（`storage/workspace.py:97-187`）：`publish` 先 `write_artifact(".workspace-publication.json", {"publication": checksum(record), "record": record})`，`sync_directory(run_dir)`；调 `_finish`：校验 manifest source_sha256；遍历 images：segments 按章/段收集，manifest/terms 计算 `_outstanding`（当前==after 则已完成；当前!=before 则 `ArtifactCorrupt` 表示外部改动；否则待写）；**先校验每一张镜像/每章**（`_edited` 对当前章验证 segments 存在且 before/after 匹配），再写 chapters（`save_chapter`）、必要时 `sync_directory(chapters_dir)`；再 `_replace_terms`（BEGIN IMMEDIATE 下逐项 upsert 并保持插入顺序，重排 rowid 若恢复被删中间项）；若 manifest 待写 `save_manifest`；写 `workspace-publications/<publication>.json`（若已存在必须一致）；`sync_directory(publications_dir)`、`sync_directory(run_dir)`；最后删除 `.workspace-publication.json` 并 sync。`recover(source_sha256)`（`:105-120`）：存在 pending 时校验 checksum + source，重跑 `_finish`；校验失败/外部改动抛 `ArtifactCorrupt`/ValueError。`_records`/`publications` 读全部 publication（含 images）按 created_at 排序（`editing/publication.py:283-298`）。
- **一致性/失败**：在 confirm 前任何修改只会改变 live fingerprint，使旧 approval 失效（安全）；在 state_lock 内 check live 再 publish 关闭了预览-确认间改动窗口。Publication 写入过程中失败：`.workspace-publication.json` 保留；下次 `WorkspaceStorage.recover` 从 before/after 幂等补写；外部修改导致 `_outstanding` 抛 `ArtifactCorrupt`（不会用旧 before/after 覆盖）。Undo 用 `record["images"]` 的 before/after 反演为新的 publication；不删除原 publication 或 revision，因此历史线性增长，`_records` 读取全会变慢（Stage2 TD-19/INFERRED 性能）。
- **与正式 run 的关系**：workspace 试运行在私有目录，不写正式 state；只有 `publish` 经 `_finish` 写正式 chapters/terms/manifest。`workspace publication` 与 `Review Autofix` 不能并行发布：publication 检查最新 review 的 autofix index 是否 applying；反向没有显式互斥，外层书 run lock 仍序列化正常 run。

---

## 9. Desktop 配置、凭据、更新备份与恢复

### 9.1 启动设置重建（config rebuild）

- Web 启动（API/worker 的 repository.start）：`rebuild_saved_settings(pool,config_path)`（`config_rebuild.py:18-99`）：第一连接确认 `application_settings` 是否有行；无行且 config 文件存在则 `seed=read_bootstrap_settings`；第二个连接取 `pg_advisory_xact_lock('wenyi:settings')` + `SELECT ... FOR UPDATE`，对 original 调 `rebuild_settings`、`rebuild_default_template`；若 `removed` 非空：备份 `{config,default_template,revision}` 到 `configuration_backups(project_id NULL)` 并 upsert 设置（revision+1）；否则不写。然后在每个项目事务里取 shared settings lock + 项目 `FOR UPDATE`，重建 `config/strategy`；changed 则备份原 config/strategy 到 `configuration_backups(project_id)` 并 UPDATE。
- Desktop `rebuild_saved_settings(backend)`（`wenyi_desktop/config_rebuild.py:51-113`）：启动时 `LocalBackend.__init__` 末尾调用；先 `initial=load_settings()`，`defaults=backend.defaults()` if none else `Config()`；catalog `BEGIN IMMEDIATE` 中 re-read settings，有 saved 则 `rebuild_settings(saved["config"])`、`rebuild_default_template`；removed 非空→备份到 `configuration_backups(project_id NULL)`、`save_settings`（保留 library_roots）、若 `llm.providers.default` 被移除则 `_move_preset_credential` 改 credential ref 的 connection 键；项目逐个事务读取 JSON、`load_settings(connection)` 得到 current default、重建 config/strategy、changed 时备份并 UPDATE catalog project document。
- **一致性**：Desktop 单写者用 BEGIN IMMEDIATE；Web settings 锁 + 项目行锁；重建是幂等的（已 rebuilt 的 removed 为空，不再备份）。`application_settings.revision` 在 removed 时 +1；正常 save 也 +1（§9.2）；`_remember_root` 的 save_settings 不 bump revision（创建项目时与 project insert 同事务）。`rebuild_saved_settings` 不重建/回滚项目领域 state（manifest/chapters）。

### 9.2 全局设置保存 & Desktop 凭据

- 全局 settings `save(value,default_template,revision)`（Web `global_settings.py:51-75`；Desktop `settings.py:43-78`）：
  1. `validate_settings`（YAML parse、禁止项目级 pipeline 字段、语言不相同），序列化 global_document；`guard(exclusive=True)` 取得独占（Web settings xact advisory；Desktop catalog BEGIN IMMEDIATE）。
  2. 读取 current；`revision != current.revision` → 409 `SETTINGS_CONFLICT`；校验模型/Provider rename（`project_registry_updates` 计算所有项目受影响的 config 更新并校验引用）；逐个更新项目 `config`（保留 library roots 在 Desktop 下由 save_settings 合并）与写入 settings revision+1；同一事务提交。
  3. Desktop 额外：`credential_store.reconcile(retained,renames,conn)`：把凭据 ref 的 connection 键按 rename 搬移、detach 不在 `retained` 的项（仅 SQL 行变更，返回 removed）；事务提交后再 `discard_detached(removed)` 删除旧 vault/session secret（`local_credentials.py:414-430`；`settings.py:73-77`）。失败则事务回滚，已删除的 vault 旧 ref 可能成为孤儿（retained 判断保证不会误删新 ref；`INFERRED` 孤儿清理缺失）。
- **凭据写入**（`local_credentials.py`）：`prepare(previous,...secret)` 在无 catalog 锁时做 vault `set_password`（或 `storage=="session"` 写内存；`auto` 无 vault 自动降级 session；`system` 无 vault 抛 `CredentialUnavailable`）；`update(connection,...)` 写 `BEGIN IMMEDIATE`，`commit_change` 读当前记录与 `previous` 比较，不等抛 `CredentialConflict`；写新 ref；成功后 `finish` 删除旧 ref（vault delete 失败仅日志）。`save_mineru` 为 `desktop_external_credentials` 的 standalone 版本，带 `revision` compare-and-swap；`clear` 用 `clear` flag 清 ref 并 `abort/finish`。启动/session 结束时 `clear_session` 清空内存 session 密钥。子进程通过 stdin 私有 JSON 传 session 快照（`workflow_child.py:115-123`）；`credential_store` 的 `_session` 当前实现线程安全 RLock。
- **凭据读取**：`snapshot(providers)` / `resolve(connection,provider)` 读 ref 行再按 `mode:"environment"` 读 env 变量（含 `provider.api_key_env` 或 adapter default；无则 None）或 `mode:"manual"` 按 storage 从 vault/session 取。`manual_secret` 只返回 manual 值，env 值永不返回；`resolve_mineru_token` 环境优先（`_mineru_snapshot`），否则按 reference。`_records` 读整个表，不在数据行存 secret。

### 9.3 Desktop 更新（原生 + 后端 guard）与升级恢复

- **原生更新流程**（`apps/desktop/src/updates.rs:736-810` 等，Stage 2 线性追踪，本文只核对关键路径）：
  1. `install`: 检查 state.closing/error/connection；取 `profile.exclusive(owned_writer)` 独占 lease（防其他 native/standalone engine 共享 data root）；`engine.closing.swap(true)`、`saves.close_if_idle()`、`notifications.disarm()`、`state.closing=true` 并 publish；关闭数据修改入口。
  2. `prepare_engine(&connection)` → HTTP `POST /desktop/updates/prepare`：`UpdateGuard.prepare`（`updates.py:62-87`）在 `_control` 异步锁中检查 runtime 可用、未 closed、无 busy plugin、inflight==0、catalog 无 queued/running jobs、runtime idle；设 `closed=True`、`_plugin_control=False`；若任一步失败或取消，finally 重置 closed（不泄漏关闭状态）。`backup-plan`（`:99-117`）在 guard 仍关闭时返回 `{schema_version:1, sources:[{"name":"catalog.sqlite3","path":...},{"name":"projects/<index>","path":...}]}`，不返回整个根目录（避免把 backups 自身复制进去）。
  3. Rust `snapshot`（`updates.rs:650-668`）调用 `migration::snapshot_sources(&sources, &target, version)`：`stopped_sources` 把 catalog 的 `-wal/-shm/-journal` 一起加入来源；写到 `<data-root>/backups/<version-timestamp>/` 并生成 MANIFEST；`snapshot.arm_upgrade(target_version)` 写 `.upgrade-attempt.json`（phase=prepared）；`install_prepared` 仅在 backup 成功后运行 installer。`stop_engine` 后安装新引擎；失败/取消走 `recover`（清 connection、重启旧 backend、对错误码返回）。
  4. 真正替换安装程序/下载验证在 native updater（未在本次读全；`UNKNOWN` 细节）。
- **Python 升级尝试/恢复状态**：attempt marker 在 `<root>/backups/.upgrade-attempt.json`，结构校验（`updates.py:237-256`）：`schema_version=1, snapshot, target_version, manifest_sha256, phase∈{prepared,quarantining,publishing}`。
  - 启动 `check_upgrade_startup(root)`（`:259-266`）：若 marker 存在且 phase!="prepared" → `UpgradeRecoveryRequired`，`serve()` 在 uvicorn started 后 `finish_upgrade_startup` 前停止服务器；非零退出；不打开 SQLite/Rust 数据。
  - 若 phase=="prepared"：启动允许，`finish_upgrade_startup` 在发出 `WENYI_READY` 之前把 marker 移到 `.retired-upgrade-attempt.json`（消费它）并启动 `prune_backups`（保留 3/5 GiB/最新/恢复关联）。`recover_upgrade` 是离线命令（`--recover-upgrade [SNAPSHOT]`，需显式 `--data-dir` 且非 `--native-startup`）：`_offline` 取 profile/native/desktop/writer leases；`_attempt` 读 marker；`_snapshot` 校验 MANIFEST schema 2/时间/来源/文件哈希/无链接/无 `.lock`/catalog SQLite magic；`_restore_units` 仅允许 catalog 文件与 `projects/<n>` 且拒绝外接库；`_prepare_restore` 逐文件复制到 `upgrade-recovery/<snapshot>/staged`、再校验哈希并 `_check_staged_databases`（用临时副本 `quick_check`，不打开原备份）；phase→quarantining；`_move` 把 live 被替换单元移到 `preserved/`（Windows MoveFileExW WRITE_THROUGH / POSIX rename + dir fsync），phase→publishing；把 staged 的单元移入 live（缺失/多余安装检查）；`_verify_publication` 校验每个已发布文件 size/sha；清 marker；返回 restored。任何 `_RestoreRejected`/OSError 返回 failed，并可能留下 intermediate phase 由下次同版本离线命令继续（或用户按指引恢复）。
  - 恢复不会自动“猜测”旧快照：`recover_upgrade` 必须指定精确 snapshot ID 且 target_version==当前 engine version；`pending_upgrade` 只报告可用 snapshot；不匹配/损坏返回 absent/failed。`prune_backups` 先 `_snapshot` 验证，保护 active attempt snapshot、已 restored（有 `MANIFEST.restored.json` 或 recovery 目录名）、最新快照；预算内的才删除，失败保留并记入 outcome。
- **配置/凭据与更新的交互**：更新前 `UpdateGuard.prepare` 关闭所有 mutation 与任务 admission；`backup-plan` 冻结 catalog/projects 源；原生快照复制（包括 catalog WAL/SHM/journal）在引擎停止后；更新失败时 native `recover` 重启旧引擎并将状态发布回 UI（不自动执行 Python 数据恢复；只有 phase 未停在 prepared 才要求离线恢复）。`UpdateGuard.closed` 为内存状态，Python 进程重启后自然重置；attempt marker 是磁盘状态，是真正跨重启的恢复依据。`INFERRED` 若 native 在 backup 后、写 attempt 前崩溃，会留下无 marker 的 backups 目录（prune 会校验后可能删除）；迁移完整性依赖 Rust 的 snapshot_sources 原子性（未读全）。

---

## 10. 缓存与失效（derived caches / invalidation）

| 缓存/派生 | 生产/位置 | 身份/失效条件 | 强制点 |
|---|---|---|---|
| `parsed_document.json` | `parse_document` 写（`input_preparation.py:140-149`） | `source_sha256` + `ingest_config`（source/target lang、max_tokens_per_segment、PDF backend/babeldoc 参数）；对象 schema（EPUB）必须匹配 `OBJECT_SCHEMA_VERSION`；MinerU 还需缓存的 EPUB 源可读（`mineru_epub_sha256`） | 不匹配返回 None 重新解析；上传替换时 `delete_artifact("parsed_document.json")`/`preview.json`；解析后再次哈希源 |
| `preview.json` | `execution/operations.parse_source` 写；`parse_source` 不写章节状态 | 随源/解析结果变化；upload 删除 | 同上；读取 `preview` 若不存在走未初始化 `parsed_source` 或 409 |
| 章节 digest cache + meta | `BookUnderstandingService._build_chapter_digests` | `preparation/digests/<content_hash([_DIGEST_VERSION,source_hash,dpl_policy])>.json`；章节复用需 `meta.source_digest_complete=True`、版本、`source_digest_sha256==sha256(source)`、`source_digest_policy==fingerprint`（`_DIGEST_VERSION`、`_SYNOPSIS_VERSION` 常量见 `book_understanding.py` 顶部） | policy/LLM inference 改变→fingerprint 变；`save_digest` 更新章节；失败 drain 后抛错 |
| Synposis cache | 存于 `analysis.json` 的 `book_synopsis` + `book_synopsis_meta`（不在单独 artifact） | 指纹 = hash(`language_policy.analysis.task_fingerprint("book_synopsis")`, chapter `[ci,digest]`, style brief, languages, `inference_snapshot("book_synopsis")`) + version；不匹配则重新生成；成功写回 analysis；失败写空/事件稍后重试 | `analysis.json` 可能被 `_rebuild_analysis` 重建，但只替换 style policy 变化时；新 synopsis 覆盖旧 |
| 风格分析 cache | `preparation/analysis/<content_hash({source, sample, digests, analyzer policy, config.llm})>.json` | sample/digests/policy/llm dump 任一变化换 key；读取前不校验内容但读出 dict 直接用 | `_analyze_document` 先 read 后 generate/write；`finally usage.flush("analysis")`；`_rebuild_analysis` 仅当 `analysis.style_policy != 当前 analyzer policy` 才重调（`:294-316`）：若 policy 未变但 cache hit 不重写 analysis |
| 语言策略 artifact/checkpoint | `language-policies/<fp>.json` + `checkpoint.json` | Plan 不可变按 fingerprint；`translation_revision(store,config)`（`pipeline/run/language_policies.py:21-42`）比较 checkpoint 当前 analysis/translation refs：无 checkpoint/不同 → changed；若未变，对所有 ref 调 `verify_plan_artifact`（注册 operation 版本不匹配抛错）；随后 persist 当前策略；若 analysis 未变则 `commit_revision`，否则返回 `analysis_changed=True` 让调用者重建 analysis 后再 `commit_revision`（`preparation.py:290-316`）。 | `activate(store,phase="translation")` 在 `prepare_for_translation` 时调用；analysis 重建保留 formal targets/glossary，只更新 analysis.style_policy/language_policy；`persist_plan` 对每个 phase 记事件 |
| Precision cache | `precision/chapters/<ci>/.../<fingerprint>/...` 与 `precision/shared/...` | fingerprint 包含 plan/terms/context/style/synopsis/digest/annotations/next_source/policy/inference/notes view/protected objects；同 fingerprint 复用 draft/result/ready；`PrecisionRecords.completed(stage)` 仅按 stage+fingerprint+record_hash；`meta.legacy_unrecorded_requests` 标旧缓存 | 不同 fingerprint 完全隔离；损坏/人工修改导致 `ValueError`/`PrecisionError`，不回退到不安全 old；花费用量每次 record 完成即 flush |
| Review metadata/caches | `reviews/<rid>/rounds/metadata.json`、chunks/agents/checkpoint | `content_digest`（正式 text_segments）+ `config_snapshot`（含 policies/inference/guidance/object refs）+ 有序术语 `glossary_fingerprint`；`find_resumable` 仅匹配 status∈running/interrupted/failed 且这三个匹配的**最新?** 实际是倒序第一个匹配；`load_latest_review_result` 只按最新目录（含 failed）判断 skip | 新的完成 review 只有在 config/glossary/content 完全匹配才 skip；否则新建 review；旧 chunk 缓存只在其 review 目录内按 review_id 使用；`autofix/plan.json` inference 不同则拒发布并要求恢复旧路由 |
| Autofix index | `reviews/<rid>/autofix/index.json` + plan | 同 review 内 `applying→completed|partial`；按 location/record 状态与 before/target hash 幂等；人工改 target 使 before_hash 不匹配 → failed 不覆盖 | `ReviewAutofixService.resume_pending` 只处理最新有效 review；`publish` 检查最新 review index 若 applying 则拒 |
| Workspace views | 内存 `Workspaces._views`（每 session 最多 1 个整本 view）；`_records`/`_chapters` 缓存 | 历史 append-only，所以缓存不会变 stale（`workspace.py:197-205`）；`save_run` 后 `_share` 新 view；`_records` 按 workspace/revision 缓存 revision（不失效，append-only） | Fresh create/read 始终校验 digest/identity；旧 session 的 view 不能跨项目复用（构造时校验 identity） |
| Web live progress/stats | Redis `project:<pid>:progress`（TTL 604800s）、`project:<pid>:stats`（TTL 10s）；`GET /workflow`/`/stats`/WS 读取 | 非持久；`read_live_statistics` 仅当 job.status=="running" 且 snapshot.project_id/run_id 匹配；WS relay 订 pubsub | 进度仅由 runner emitter 更新（非事务）；Redis 失败静默；DB events/usage 是权威；项目删除不主动删 Redis key（TTL 过期/新项目同 pid 不可能复用） |
| Desktop progress | `ProgressHub` 内存 LRU/TTL + catalog `progress` 表；`GET/workflow`/WS snapshot | 仅当 `project_id` 匹配且 `updated_at` 在 7 天内；`ProgressHub.flush` 异步持久化 latest dirty；不用于恢复/计费 | 项目删除 catalog row cascade 删 progress 行；缓存条目会过期/被淘汰；progress 不作为任务状态 |
| Desktop catalog 目录索引 | 单次读取 `paths.ProjectDirectoryIndex`（`local_backend.list_projects/get_project`） | 每次 `list_projects` 新建，不持久；同一 read 中共享给所有项目查找 | 不用于写准入（`storage_for` 要求 fresh lookup 当 create/upgrade） |
| Settings / model configs | `Config._language_plans` 私有内存缓存；`PolicyPlan` 重建；项目 config 存 DB | 全局设置 revision 检查 + `SettingsStore.load/Config.from_dict`；项目 config 修改经 `project_write` 或 settings guard；`config_rebuild` 启动时重建失效旧字段 | 每次请求 `effective_config` 重新构造 Config/策略；`PolicyPlan` 缓存仅对象生命周期内；修改设置后新请求生效，运行中的 job 使用 admission 冻结的 `config_snapshot` |
| Metrics/Redis counters | `RedisCounters` 独立命名空间；API scrape | 计数器与去重集合（`max_seen`）由 Redis 持久；非领域数据 | 进程级/跨进程 metrics 设计（test_web_metrics 是 Redis-gated） |

---

## 11. 内存 / DB / 文件系统 / 缓存与丢失窗口

### 11.1 数据存在位置（按载体）

| 数据 | 仅内存 | DB/catalog | 文件系统 | 缓存（Redis/内存） | 权威/备注 |
|---|---|---|---|---|---|
| 项目/任务/导出行 | 运行时对象/任务集合 | PG 表 / Desktop catalog JSON 行 | 无（exports 文件在 FS） | Web progress/stats；Desktop progress | DB/catalog 行；Desktop catalog 不是 domain DB |
| 源文件 + 源身份 | upload 流缓冲 | project.source_path/hash | `source-<uuid>.<ext>`（Web `DATA_DIR/<pid>`；Desktop project dir） | 无 | 原文文件 + hash；旧源文件不 GC |
| 章节/段落/术语/分析/manifest | `_ChapterRun`/`Document`/`Book` | PG 表 / SQLite artifacts / File JSON+glossary.db | File 章节/manifest/glossary | `parsed_document.json`（可重建）、analysis/digest caches | manifest/initialized 是初始化权威；concurrent run 用 run lock |
| Review 过程产物 | `ReviewSessionState`、chunk 结果、agent loop 状态 | artifacts 行 / File 同名 JSON/JSONL | 同左 | review chunk/agent/checkpoint JSON 可恢复 | `result.json` 是结果；events 追加；`_event_lock` 仅单实例 |
| 精度三稿 | `_PrecisionRun`、线程池 futures | artifacts 行 / File JSON | precision/... 文件 | archive 内容寻址，可复用 | `publication.json` 状态；calls 完成回执是 paid 恢复依据 |
| Autofix | `AutofixCandidates`/`AutofixPublisher` 临时字典 | artifacts 行 / File index JSON | 同左 | index/plan/fixers | index 是恢复权威；target 是正式章节数据 |
| Workspace | `Workspaces._views`（单本 Book）、`_records`/`_chapters` | artifacts 行 / File JSON | workspaces/objects/bases/publications | `workspace-runs/<run>` 私有状态 | 正式章节/术语可被 publication 修改；revision 不可变 |
| Usage ledger | `UsageTracker` _groups + coordinator checkpoint | PG projects.usage+artifacts / SQLite/File usage.json | File usage.json | Live stats 是缓存 | `usage-pending.json` 是原子发布重做日志；恢复绝对总量 |
| Config / settings | `Config`（含私有 policy/prompt overrides） | PG/SQLite settings + project config | config.yaml 仅种子 | `Config._language_plans` | 全局 revision 乐观；job config_snapshot 冻结 |
| Credentials | Desktop `_session` (仅 session 模式) / LLM client snapshot | catalog refs 行（无 secret） | OS keyring（system 模式） | 子进程 stdin session snapshot | 明文绝不写 SQLite/YAML/log；OS vault 是 system 权威 |
| Update attempt/backup | `UpdateGuard.closed` 内存 | 无（catalog/project SQLite 被备份） | `backups/<snapshot>/` + `MANIFEST.json` + `.upgrade-attempt.json` + `upgrade-recovery/` | 无 | marker/备份是跨重启恢复依据；guard 仅在线准入 |
| 导出输出 | 渲染缓冲/下载句柄（Desktop lease refcount） | export row path/size/status | `<exports>/<export_id>/<file>` | 无 | DB status=done 是历史权威；失败输出/空目录可能残留 |

### 11.2 数据可能丢失或变得不一致的窗口（按流程）

| 流程/窗口 | 可能丢失/不一致 | 现有保护/恢复 | 推断严重度 |
|---|---|---|---|
| project 行提交后 enqueue 前/失败 | DB queued 无 Redis 任务；project 状态为 running | 补偿 fail_admission 或 recovery 2min/Desktop startup 恢复；HTTP 重试需先 resume/重新 start | 中（任务停工到恢复） |
| `admit_export` 提交后 enqueue 失败/崩溃 | pending export + queued job 无 worker | fail_export_admission；recovery 对 export error + pending 的 union 处理；Desktop recoverable_jobs | 中（导出滞留/需重试） |
| 初始化 manifest 提交前崩溃 | 半初始化 chapters/analysis/caches；`.initializing`/init_sha 保留 | 下次同源 begin_initialization 清理/重建；usage recover；File/SQLite/PG 保留策略不同 | 中（重做成本；需按后端核对清理） |
| 批次译文保存后、事件/术语抽取前崩溃 | 章节已有该批译文；无 batch_glossary_extracted；术语未更新 | 续跑 `_resume_batch` 补对齐/补抽取；术语下一批可用；不会重译 | 中（术语缺一批的机会成本；TD-02 失败空列表是另一问题） |
| 批次术语抽取失败但事件已写（Stage2 TD-02） | 该批术语永久缺失，续跑不重试 | 无；需要修复 agent 错误语义（CONFLICTING 线索） | 中（质量）/未在本审计重验 |
| 整章对象保存覆盖并发编辑（整章 `save_chapter`） | 并发只改某段的写入可能被旧章内存对象覆盖 | Web/Desktop 正常运行靠 run lock/project_write 拒绝编辑；阶段间隙/新调用者可穿透（Stage2 TD-10） | 中（条件性；PG SQLite 只会写差异段但差异以旧整章为基准） |
| Precision 调用的 `record` 写入前/后崩溃 | 已付费调用未归档/仅为 started；草稿 stage 未写 | 调用前写 started + 模型响应后立即写 received 再验证；`PrecisionRecords.completed` 找 completed receipt；仅 started/received 的调用不会重放输出，需要重新调用 | 中（已付费但未完成的调用可能损失一次） |
| 章保存后 Autofix index 更新前崩溃 | index pending，章 target 已改 | 重试 `applied`/`no_net_change` 判定 + hash，不重复改；如人工改动则 failed not overwrite | 低 |
| Review 进行中正式章被编辑 | review content_digest 过期；旧 result 不能 reuse/skip；resume 不匹配则新建 | 新 review 会重新扫描；旧 review 保留但不 force 删除；整章 run lock 防止在正常 run 中编辑 | 中（返工/成本） |
| Export 渲染中源文件变化 | 输出可能混合/源不符 | 渲染前后都哈希，变化则抛错不 publish；旧私有输出残留 | 中（失败+残留） |
| Export publish 后保留清理失败 | done 文件已删/tombstone 保留/下载中文件被删风险 | 先提交 DB 再删文件；Desktop lease + tombstone；Web history lock + tombstone；失败保留待重试。Web 只保护 open 到返回，之后 POSIX open handle 安全、Windows 删除可能失败重试 | 低/中（取决于 OS） |
| Export 失败输出未清理 | `<exports>/<export_id>/` 大文件残留 | 无自动清理（仅项目删除清整个目录）；推断长期磁盘增长 | 中（磁盘） |
| `rmtree` 中途崩溃（Web 项目删除） | catalog 行在、部分文件缺失（含源文件） | 重试 delete 可完成；非 initialized 的读取可能 409/找不到 source；无删除标记/自动恢复 | 中（部分损坏观感/需重试） |
| Workspace publication 中途崩溃 | 正式 chapters/terms/manifest 部分已写；`.workspace-publication.json` 留 | `WorkspaceStorage.recover` 校验 before/after 幂等补写；外部并发改动抛错不覆盖；必须调用 recover 才解锁 state_lock（pending 存在时） | 低（可恢复，但需要调用者触发 recover） |
| Desktop 更新备份过程中崩溃 | 无 attempt marker 的 backups 目录；或 marker prepared 未消费 | native 写 marker 后才 arm；启动对非 prepared phase 强制离线恢复；prepared 被健康启动消费；prune 校验 snapshot 后才删；`INFERRED` backups 目录/临时文件可能残留 | 中（升级数据安全由 Rust/Python 多道校验） |

### 11.3 跨流程锁 / 事务提交点速查

| 流程 | 进入的长锁/短锁 | 关键原子提交点 | 失败后的恢复/重试入口 |
|---|---|---|---|
| prepare 初始化 | 整个 `store.lock()` run lock；每写 `state_lock`；usage flush 二次 state_lock | manifest 最后 `save_manifest`（PG tx / SQLite tx / File atomic）；`usage-pending` 先于账本发布 | 未初始化则重新 prepare（begin_initialization 清理）；已初始化走 resume/recover_usage；`.initializing`/init_sha 清理 |
| 翻译批次 | run lock；单次 save state_lock/事务；alignment 内部锁 | 每批 `save_chapter`（PG state tx；SQLite tx；File atomic）后事件/术语抽取/usage flush；章末 `save_chapter_with_status` | resume 按 `target is not None` 分批判定已译；事件 `batch_glossary_extracted` 恢复检查点；File journal 恢复双写 |
| Precision | run lock；每章 `save_precision_batch` state_lock；每次 call/stage 写 state_lock | call 文件 started→received→completed；draft/synthesis/result 文件；publication ready→published；save_chapter 单 state tx | `PrecisionRecords.completed(stage)` 恢复已收调用；`read("result")`；`recover_publications` 补 marker；`publication.json` 保留 ready |
| Autofix | run lock；chapter save 的 state_lock/事务；index 写每章后 | `save_plan` 先持久化 index applying；每章 save_chapter 后 index 更新；finish 写 result.autofix | `resume_pending`/`run` 对 applying 重放 `_apply_index`；completed/partial 但 result 无 autofix 则 finish；before/hash 防覆盖 |
| Export | 每 export `export_lock`；admission/history 锁；渲染 `assemble_lock` | claim（owner 校验）→渲染→publish 的 job done+export done+deleting tombstone 单事务；清理在提交后 | fail_export；recovery 以 export lock + owner rows 重试/失败化；retention tombstone 清理重试；重新请求导出 |
| Workspace publication | `store.lock()` run lock；确认时 state_lock | `.workspace-publication.json` 先写，`_finish` 按 images 写 chapters/terms/manifest + publication 文件，最后删 journal | `WorkspaceStorage.recover(source_sha256)` 重放 `_finish`；`_outstanding` 拒绝外部改动；重新预览获取新 approval |

### 11.4 “最小不可丢失集合”与对应后端

| 不可丢失集合 | 权威载体 | 若丢失的核心影响 | 校验/恢复代码 |
|---|---|---|---|
| 上传原文件 + `source_sha256` | source 文件 + project.source_sha256 | 无法解析/续跑/导出；导出前 hash 校验失败 | `source_upload`、`input_preparation.require_resumable`、`ensure_source_identity` |
| 正式 manifest + chapters + segments | PG tables/项目列；SQLite artifacts；File manifest+chapters | 书状态/翻译/进度丢失；manifest 是初始化权威 | `save_manifest` 最后写；`create_export_snapshot`；`chapter_publication` |
| glossary + term_conflicts | PG/SQLite 表/File glossary.db | 术语一致性与提示词顺序变化 | `upsert_term`/resolve；insertion order；`_replace_terms` |
| usage ledger + usage-pending | usage 文件/列/artifact | 计费丢失/重复；审计不可信 | `UsageCoordinator` + `recover_usage` |
| Review result/index/autofix 正式 target | review artifacts + chapters | 审阅结论丢失；Autofix 发布半途覆盖风险 | `result.json`、`autofix/index.json`、before/target hash；`recover_publications` 不适用 |
| Precision publication/calls | precision artifacts + archive | 付费调用不可恢复；批发布状态不明 | record_hash、publication ready/published、`recover_publications`、`PrecisionDrafts` |
| Workspace revisions/publications/objects | workspace artifacts | 历史/审批丢失或正式合并错误 | digest 校验、`.workspace-publication` redo、approval digest |
| Export done 行+文件（以及 deleting tombstones） | exports + 文件系统 | 下载失败/误删/历史丢失 | publish 校验、history lock/lease、tombstone 清理 |
| Desktop catalog + 凭据 refs + keyring secrets | catalog 行/keyring | 项目索引/凭据不可用（secrets 不可丢但可重配） | `catalog.initialize` 校验、credential revision CAS、vault 回退 session 明示 |
| 升级 attempt marker + 已验证备份 | backups/attempt + MANIFEST | 升级中断后无法判定恢复路径/数据回滚 | `check_upgrade_startup`、`_snapshot` 校验、离线 `recover_upgrade` |

---

## 12. 事实 / 推断 / 未知 / 冲突

- `VERIFIED`：各流程的入口/函数/写入顺序/锁与事务边界/文件名/键名/状态值（引用行号）；`target None` 语义；初始化 `manifest last`；Precision call/publication 结构与 `recover_publications`/`save_precision_batch` 校验；Review artifact 路径与 statuses；Autofix index hash 校验与状态；Export snapshot（PG RR RO / SQLite WAL / File state_lock）、私有输出与 retention 行为；Workspace redo journal/approval/undo；Web/Desktop 配置 rebuild 与 Desktop 凭据 prepare/commit；UpdateGuard 与 Python 恢复 phases。
- `INFERRED`（未运行）：失败导出私有目录长期泄漏的规模；Web 删除部分文件后的实际 UI/重试体验；并发写入在缺少 run lock 时的覆盖概率；Postgres 大 JSONB artifacts 的性能/锁影响；Review `failed` 恢复策略在真实状态序列中的选择结果；Desktop 原生更新安装失败在具体 OS 上的 rollback 完整度（Rust 流程仅部分阅读）。
- `UNKNOWN`：真实生产中各后端数据量、单 JSON artifact 最大大小、失败导出残留最大规模；Rust `migration::snapshot_sources` 的逐步落盘/验证细节（除 `snapshot()`/`install_prepared` 调用与 MANIFEST 结构外未读全）；MinerU/BabelDoc 外部服务失败的具体网络重试语义（Stage2 另有线索）；真实 OS vault 行为/升级路径。上述均不应当作已验证事实。
- `CONFLICTING`：三后端 `begin_initialization` 同源保留集合不同（`run_store.py:380-420`、`sqlite.py:580-604`、`storage_pg.py:174-215`）；File `state_lock` 无回滚 vs PG/SQLite savepoint；File/CLI 无段历史 API 而 SQLite/PG 有；Review `failed` 状态既可 resume 又被 `latest_completed`/skip 逻辑部分视为终态（`run_store.py:187-194`、`review_workflow.py:191-244`）；Stage2 TD-02 的“抽取失败为空列表仍写 checkpoint”与本文按代码路径（事件在 `extract_and_store` 返回后写）结论不矛盾但需注意默认吞错策略；`LANGUAGE_POLICY` 的 review policy 不在 checkpoint 而在 review metadata。
