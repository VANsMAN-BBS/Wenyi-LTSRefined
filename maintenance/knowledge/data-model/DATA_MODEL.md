# Wenyi 数据模型（跨 Web / Desktop / File）

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

## 0. 阅读约定与总体结论

- 本文把 **领域数据模型**（Core 的 `Document`/`Chapter`/`Segment`/审校/工作区/账本等）与 **持久化模式**（Web PostgreSQL、Desktop SQLite、File/CLI）分开描述，再在 ER 图与数据流中映射。`VERIFIED` 表示直接见源码/DDL；`INFERRED` 表示由代码推导但未运行；`UNKNOWN` 表示本基线内没有找到单一事实来源；`CONFLICTING` 表示不同后端/注释/实现互相矛盾。
- 同一逻辑实体在不同后端**不是同一物理 schema**：Web 为规范化表 + JSONB，Desktop 为每项目 `state.sqlite3` 的 JSON artifact 表 + 独立 catalog，CLI/File 为目录 JSON/JSONL + 独立的 `glossary.db`。跨后端的主键与语义靠代码/测试维持，没有统一迁移层。
- **`target is None` 表示未翻译；`target == ""` 是合法的已保存空译文**是贯穿模型与检查点的不变量（`models/document.py:49-62`；`translation_batch.py:96-117`）。`VERIFIED`。但部分导出 writer 对空白 target 的回退规则存在历史分歧（Stage 2 TD-17 线索，本文不改写其结论）。
- 领域状态里的“内容寻址 (digest/ref)”大量用于缓存、工作区对象、精度档案与发布记录；这些 ID 一般是 SHA-256 或 `content_hash`，**不是数据库主键**，其一致性靠读取时重算校验。
- SDK 的 `wenyi_core.project.Project`（SQLite 表 `units/terms/data/languages/steps/results`，`project.py:37-60`）与 Web/Desktop 的“项目”完全独立；它不参与 pipeline 持久化，不能与 catalog `projects` 混用。`VERIFIED`。

---

## 1. 通用标识、时间与版本

| 标识 | 生成/形态 | 作用域与存储 | 备注 |
|---|---|---|---|
| `project_id` (`pid`) | Web: `uuid4().hex[:16]`（`routers/projects.py:73`）；Desktop 必须匹配 `[0-9a-f]{16}`（`paths.py:24,107-108`） | 目录名 `<pid>-<slug>` 或 `<workspace>/<pid>`；所有项目级行/文档 | Web 以数据库 FK 级联；Desktop 以 catalog 引用 + 每项目目录逻辑关联 |
| 章节索引 `chapter.index` | 从 0 递增；章节清单顺序 | `chapters.seq`（PG）、`chapters/ch{ci}.json` / manifest `chapters[].index` | `segment.index` 是章内稳定位置；`text_index` 是 `text_segments` 过滤后的位置（审校/Autofix 使用） |
| `run_id` / `arq_job_id` | 32 位十六进制（`uuid4().hex`）；Arq 的 `_job_id=run_id` | `jobs.run_id`、`jobs.arq_job_id`（Desktop `run_id`/`arq_job_id` 均唯一） | 一个 run 对应一次任务投递；runner 用 `arq_job_id` 查 job |
| `export_id` | 自增整数（PG `BIGSERIAL` / SQLite `AUTOINCREMENT`） | `exports.id`；jobs.params.export_id | PG/SQLite job params 内冗余保存；`persisted_export_id` 只接受正的 `int`（`ports/exports.py:29-31`） |
| `review_id` | `review-<YYYYMMDD-HHMMSS-ffffff>[-NN]`（本地时区时间，`review/run_store.py:20-37`） | artifact key `reviews/<review_id>/...` | 目录名即 ID；`ReviewRunStore.list_review_ids` 按字符串倒序，天然按时间近似排序 |
| `workspace` ID | `uuid4().hex`（32 hex，`editing/models.py:10`） | artifact key `workspaces/v1/<workspace>/<n>.json` | 与 `parent` workspace 组成 fork lineage |
| `publication` ID | `_checksum(record)`：SHA-256 of JSON `sort_keys=True`（`storage/workspace.py:26-27,97-103`） | `workspace-publications/<sha256>.json` | 记录不可变；重试时同 ID 校验；publication 可被 undo 引用 |
| artifact key | 便携相对路径，`/` 分隔（`storage/artifact_keys.py`） | PG `artifacts.key` / SQLite `artifacts.key` / File 相对 run_dir 路径 | 形如 `chapters/ch0.json`、`precision/chapters/0/12-5/<fingerprint>/...`；不是 OS 绝对路径 |
| 内容引用 | SHA-256 十六进制；对象键 `workspace-objects/v1/<ref>.json` | 工作区/精度档案/语言策略 | 读取时重算并与文件名 ref 比较；失配抛 `ArtifactCorrupt`/`ValueError` |
| 配置/设置 revision | 整数，每次保存 +1；`application_settings.revision`（PG）、settings document `revision`（SQLite/file） | 全局设置；项目 config 无独立 revision | 乐观并发：客户端提交旧 revision 返回 409 `SETTINGS_CONFLICT` |

版本字段：
- PG schema 用 `schema_migrations.version`（当前 v3，`apps/api/wenyi_api/db/migrations.py:38-58`）；Desktop catalog 用 `PRAGMA application_id=0x57594454` + `user_version=2`（`catalog.py:8-9`）；每项目 SQLite `PRAGMA user_version=3`（`storage/sqlite.py:39-49`）；SDK Project SQLite user_version=1（`project.py:37`）。
- 领域 JSON 自带版本：usage `schema_version=3`（`llm/usage.py:157-172`），精度 `_VERSION=3` / `meta.schema=2` / call `schema=1`（`precision.py:26,292-302`；`precision_records.py:67-81`），工作区 `Revision` 无 schema_version 但 `EditPlan.version=1`（`editing/models.py:189-194`），workspace 路径硬编码 `/v1/`（`editing/workspace.py:19`；`snapshot.py:24`），语言策略 `schema_version=1`（`i18n/policy/models.py:160-161`），review result 无显式版本、靠 metadata/config/glossary 指纹匹配。

---

## 2. Core 领域模型（Python 对象与序列化）

### 2.1 Document / Chapter / Segment

`packages/core/wenyi_core/models/document.py:49-95`（Pydantic v2）：
- `Segment`: `index:int`、`source:str`、`kind:str="text"`（`text|heading`）、`target:str|None=None`、`target_before_polish:str|None=None`、`anchor:str|None`、`resource_href:str|None`、`cont:bool=False`（长段拆分的续段）、`meta:dict`。
- `Chapter`: `index:int`、`title:str=""`、`segments:list[Segment]`、`href:str|None`、`template:str|None`、`meta:dict`；`text_segments` 过滤空白 source 与 `meta["skip_translation"]`；`skipped` 判断整章跳过。
- `Document`: `title:str`、`source_lang:str`、`target_lang:str`、`fmt:str`、`source_path:str`、`chapters:list[Chapter]`、`meta:dict`。
- `meta` 约定键（非穷举，证据在读取处）：`mineru_epub_sha256`（`MINERU_EPUB_DIGEST`）、`epub_objects`（对象 schema 版本 1）、`pdf_export`/`babeldoc`、`epub_annotation_contexts`（在持久化前被拆到 `annotation_contexts.json`）、章节级 `source_digest*`、`title_translated`、`skip_translation`、`toc_entries`。`meta` 是宽松扩展点，不是强类型字段：改键名/格式不会得到 Pydantic 保护。

持久化映射：
- Web `segments` 列（`source,target,target_before_polish,kind,anchor,cont,meta,resource_href`）与 `chapters` 表列 + `manifest_entry` JSONB（`schema.sql:43-70`）。
- SQLite/File 把整个 `Chapter.model_dump` 作为 artifact `chapters/ch<ci>.json`；manifest 内仅存章节摘要（index/title/href/status/toc_entry_id 等）。`storage/run_store.py:471-490`、`sqlite.py:609-646`、`storage_pg.py:224-259`。
- `RunStore` 把 manifest/chapter 作为“正式状态”保留名（`manifest.json`、`chapters/ch*.json`，`run_store.py:638-680`）；不能当普通 artifact 覆盖。

### 2.2 Unit / RichText（SDK/引擎层）

`packages/core/wenyi_core/text/units.py:18-58`：
- `Unit`：`text: RichText`、`meta: Any`（格式私有，引擎不读）、`id: str`、`group: str`、`role: str="body"`、`target: RichText|None`；只读 `.output` 返回 target 或 source。
- 这是公开 SDK/format 边界的单位；持久化 pipeline 使用 `Segment` 而非 `Unit`。

`packages/core/wenyi_core/text/richtext.py:22-101`：
- `Placeholder(data:Any=None, hint:str="", key:str="", note:bool=False)`：模型必须保留/移动但不得改写的不可变对象（公式、图片、脚注等）；`text` 中用 U+FFFC（`OBJECT_CHAR`）占位，`note=True` 表示附着在前词后的注号。
- `Span(start:int,end:int,data:Any=None,key:str="")`：样式/链接范围；`RichText` 构造时验证非空、不越界、不交叉，widest-first 嵌套；`key` 由 `_with_keys` 生成并要求所有 item key 唯一。
- `RichText(text, placeholders, spans, unresolved, readings)`；`TextRun` 是把文本切成“字面串或单个占位符 + 外层到内层 spans”的视图。
- 持久化：`to_json/from_json`（`richtext.py:294-...`）只用于 SDK/Project；不进入 `Segment`。`Segment` 自身的对象标记与 `RichText` 的互转在 formats/aligner 层完成。

### 2.3 术语 GlossaryTerm / term_conflicts

`packages/core/wenyi_core/models/glossary.py:37-66`：`GlossaryTerm(source:str, target:str, reading:str="", type:str="term", gender:str="", aliases:list[str], first_chapter:int|None, note:str="", status:str="ok")`。
- 规范化：`type` 空串回退 `term`，保留自定义类别；`gender=="unknown"` 归一为空；常量类型 `person/term/appellation/honorific/speech/fixed_expression`（`:14-34`）。
- 冲突不是独立 model：`term_conflicts` 行为 `id, project_id/source, existing_target, proposed_target, chapter, note, resolved, created_at`。PG `storage_pg.py:850-899` 在 target 不同且已存在时插入冲突并把 glossary.status 置 `conflict`；SQLite `glossary/store.py:338-...` 同语义；File `GlossaryStore` 存在 `glossary.db`。
- 顺序：PG `ORDER BY insertion_id`（`storage_pg.py:916-922`），SQLite/File `ORDER BY rowid`（`glossary/store.py:322-328`）；展示分页另行按 `source COLLATE "C"`/Unicode 搜索排序，不重排提示词快照。`VERIFIED`。

### 2.4 审校（Review）模型、问题身份、证据与状态

- 身份函数：`review_candidate_id(chapter, chunk_base, ordinal, round=None)` → `[r{round}-]ch{ci}-base{base}-candidate{ordinal}`（`review/models.py:15-23`）；稳定问题键 `review_issue_key(issue)` = `review-issue-<sha256([chapter,index,normalized type,subject])[:20]>`，`subject` 优先 `consistency.key`，否则规范化 `detail`（`review/models.py:74-100`）。`text_hash` 是 UTF-8 SHA-256。
- `SegmentRef(global_ordinal, chapter, text_index, segment_index, source, target, baseline_target, target_origin, chapter_title)`；`.ref = "ch{ci}:text{ti}:seg{si}"`，`compact()` 截断文本到 4000 字符并带截断标志（`review/models.py:103-140`）。
- `ReviewOutcome(run_dir, result, usage)`、`ReviewLoopOutcome(issues, dismissed, fallback_reason)`（`review/models.py:26-52`）。
- `ReviewRoundResult(issues, pre_arbitration_issues, arbitration_superseded, conflict_groups, residual_conflicts, fallback_agent_count)`；`ReviewPolicy(fix_loop,max_fix_rounds,clean_confirmations)`；`ReviewDecision(action,summary,clean_progress)`；`ReviewFixPlan(patches,failures,applicable,overrides,candidate_digest,issue_keys_by_id)`（`review/session.py:14-107`）。
- 运行态 `ReviewSessionState`（内存，可 checkpoint）：`target_overrides: dict[(ci,ti),str]`、`seen_overlays`、`patch_records`、`active_patches`、`fix_failures`、`blocked_issues`、`round_summaries`、`latest`、`clean_streak`、`fix_rounds`、`termination`（`session.py:109-124`）。`review_overlay_digest` 把每段当前有效 shadow 文本（override 或 target）序列化后 SHA-256（`:26-45`）；`content_digest` 对正式 `text_segments` 的 `(chapter,text_index,segment_index,anchor,kind,source,target)` 哈希（`:48-68`）。
- 持久化 `result.json` 结构：`review_id`、可选 `workflow_run_id`、`status`、`termination`、`reviewed_content_digest`、`started_at`、`finished_at`/`interrupted_at`、`summary`、`issues`、`changes`、可选 `error`/`last_error`、`autofix`（见 Autofix）。`ReviewRunStore.start/finish/mark_interrupted`（`review/run_store.py:196-316`）。
- 关键 artifact：`reviews/<rid>/created.json`、`result.json`、`events.jsonl`（JSONL/artifact_records；事件带 `seq,seq` 递增、`ts`、`review_round`）、`rounds/metadata.json`、`rounds/final/*.json`（`initial_issues/dismissed_issues/pre_arbitration_issues/arbitration_superseded_issues/residual_conflicts/conflicts/final_issues/patch-history/not_rereported_patches/unresolved_issues/fix_failures/rounds/shadow_targets/glossary_alerts/summary`）、`patches.json`、`fix_failures.json`、`summary.json`、`checkpoint.json`、`chunks/*.json`、`agents/<id>.json`、`autofix/*`、`usage.json`。证据：`review_workflow.py:115-130,382-389`；`review_results.py:182-256`、`:293-300`；`review_rounds.py:173-189`、`:209-431`；`review_checkpoint.py:23-31,133-160`。
- `ReviewItem`（HTTP DTO，`wenyi_backend/schemas.py:342-375`）是展示投影，不是持久实体：`id, kind(issue|change|publication), type, detail, suggestion, status(pending|fixed|failed|unchanged), location, evidence, issue, changes, publications`，由 `review/presentation.review_items` 从 result + autofix index/locations 合成。
- 证据索引 `BookEvidenceIndex` 是每轮内存结构，不持久化文本（`review/evidence.py:30-...`）；工具结果被限制大小；ref 必须来自返回证据（`evidence_refs`，`:372-...`）。

### 2.5 Autofix 记录/位置/索引

`packages/core/wenyi_core/review/autofix_models.py:11-111`（TypedDict，无 Pydantic 校验）：
- `AutofixRecord`: 必填 `record_id`（`autofix-00001` 稳定顺序）、`chapter:int`、`index:int`（text_index）、`segment_ref`、`origin`（如 `change` / `final_issue_fix`）、`before:str`、`before_hash`、`after:str|None`、`after_hash`、`issue_keys:list[str]`（排序去重）、`issue_ids:list[str]`、`review_result`、`status`；可选 `reason`、`evidence_refs`、`source_change`、`related_issues`、`artifacts`。
- `PublishLocation`: `chapter`、`index`、`segment_ref`、`before`、`before_hash`、`target`、`target_hash`、`record_ids:list[str]`、`status`（`pending→applied|no_net_change|failed`）、`alignment_status`（`pending→completed`）。
- `AutofixPlan`（持久化为 `reviews/<rid>/autofix/index.json`）：`version=1`、`inference`（`autofix.verify/fix` 路由快照）、`review_id`、`status`（`applying→completed|partial`）、`reviewed_content_digest`、`records:list[AutofixRecord]`、`locations:list[PublishLocation]`。`save_plan` 在改正式译文前先写 index（`autofix_plan.py:27-78`），`AutofixCandidates.add` 记录 `status` 默认 `planned` 或 `failed` / `dismissed` / `not_applied_no_net_change`（`autofix_candidates.py:89,109,150,222,247,269`）。
- 相关文件：`autofix/plan.json` 仅存 inference（`autofix_plan.py:15-22`）；`autofix/fixers/ch{ci}-text{ti}.json` 存 fixer trace（`autofix_candidates.py:203`；`autofix_verification.py:180`）。

### 2.6 Precision（三稿综合）模型与记录

- `BatchPlan`（`translation_batch.py:13-60`）是内存不可变输入切片：`chapter,start_index,segment_indices,sources,terms,context,style,book_synopsis,chapter_digest,annotation_contexts,next_source,allow_empty_translations`；`BatchResult(targets, before_polish, precision_key=None)`。
- `PrecisionArchive` 内容寻址对象（`storage/precision_archive.py`）：`precision/shared/objects/<sha256>.json`、`.../glossaries/<sha>.json`、`.../revisions/<sha>.json`、`.../texts/<sha>.json`（`_ROOT="precision/shared/"`、`put/get` 在 `:111-129`；`_write` 读取-比较-写入并回读验证）。对象内容 `{"schema":1,"kind":"object|glossary|...","value":...}`；`safe_model_snapshot` 去除敏感字段（`:534-...`）。
- `_PrecisionRun` 绑定（`precision.py:147-211`）：`version=3`、`source_sha256`、`plan`（asdict）、`policy`（translation `task_fingerprint("precision")`）、`glossary_reading_source="ja"`、`inference`（`translation.body`/`polish.body` 路由快照）、可选 `incremental_note_view=1`、可选 `protected_objects`；`fingerprint=identity(binding)`；`key=precision/chapters/{ci}/{start}-{count}/{fingerprint}`。
- `meta.json`（`schema=2`）：`fingerprint`、`source_sha256`、`policy`、`glossary_reading_source`、`inference`、`plan`（plan_refs：archive 的 plan/glossary refs）、`legacy_unrecorded_requests`（`precision.py:289-302`）。
- `PrecisionRecords.record` 每次付费调用前先持久化（`precision_records.py:53-119`）：`schema=1`、`fingerprint`、`stage`（如 `drafts/T1|T2|T3`、`synthesis`）、`operation`、`status`（`started→received→completed|failed|interrupted`）、`started_at`、`finished_at`、`environment_ref`、`declared_models_ref`、`effective_model_ref`/`effective_model_known`、`messages`（archive 消息引用，去除重复内容）、`json_mode`、`max_tokens`；收到响应后写 `response`、`events`、`usage_known`；验证后写 `targets_ref`；失败写 `error_type`/`error_category`/`error_message` 或 provider 失败字段；顶层 `record_hash=identity(payload)`。存储 key：`{precision_key}/calls/{stage}/{uuid4.hex}.json`。
- 精度结果：`{precision_key}/drafts/T1|T2|T3.json`、`synthesis.json`、`result.json`（旧 `ready.json`）、`publication.json`。每个 stage 文件：`fingerprint`、`stage`、`payload_hash=identity(payload)`、`payload`；payload 里用 `targets_ref`/`draft_ref`/`call_ref` 指向 archive（或旧内联 `targets`/`draft`）。`publication.json`: `status`（`ready|published`）、`fingerprint`、`source_sha256`、`segment_indices`、`expected_targets`（占位全 None）、`target_hash=identity(targets)`、`source_hashes`（各源文 identity）、`result_ref`（`result.json` 或旧 `ready.json`）。
- `PrecisionDrafts/PrecisionCandidate` 是只读投影（`storage/precision_drafts.py:26-39,50-203`）：从 `precision/chapters/{ci}/` 下所有 `*/publication.json` 聚合匹配当前 segment，校验 fingerprint/payload_hash/source_hash/target_hash/当前 target 与 before_polish 一致性；不可用时返回 `reason`（`no_archive|incomplete|source_mismatch|ambiguous|corrupt`）。`PrecisionDrafts` 的 `candidates` 是 `T1/T2/T3`，`synthesized_target`，`before_polish_candidate="T1"`。

### 2.7 编辑工作区：Book / Revision / Publication / Decision

- `Book`（`editing/snapshot.py:46-58`）是一次 revision 的内存物化：`terms: dict[source, GlossaryTerm|None]`、`manifest:dict`、`chapters:dict[int,Chapter]`、`analysis:dict|None`、`contexts:dict|None`、`policies:dict`、`checkpoints:list`、`review:dict|None`、`decisions:dict[str,dict]`。`Book.capture(store)` 在 `store.state_lock()` 下读 manifest/chapters/all_terms/analysis/contexts/language-policies/events；`Book.freeze(store)` 把 manifest/chapter/analysis/contexts/policies/review 存为 `workspace-objects/v1/<digest>.json`，`terms/checkpoints/decisions` 内联（`:61-107`）。
- `Revision`（`editing/models.py:213-253`，strict Pydantic）：`workspace`（32 hex）、`revision`（int >=0）、`created_at`（ISO str）、`summary`、可选 `baseline`（64 hex，仅 revision 0）、`review_snapshot`、`parent`+`parent_revision`（仅 revision 0 允许 fork 来源）、`restore`（引用的旧 revision 号 < 自身）、`operations:list[Edit]`、`result`（内容对象 ref，用于 `save_run`/restore? restore 里通过 `_view` 读取被引用 revision 的 result）、`run`（工作线 run_id）、`discarded:bool`。校验器要求恰好一种 kind：baseline / restore / operations / result / discarded（`sum(kinds)==1`）。
- `EditPlan`（`editing/models.py:189-210`）：`version=1`、`workspace`、`base_revision`、`summary`、`operations`（至少 1），并禁止同位置重复：`term:{source}`、`decision:{topic}`、`review:{review_id}:{issue_id}`、其他按 `TargetEdit.id`。
- `Edit` 联合（`models.py:119-186`）：`TermEdit`（`glossary.add|update|delete`；add 必须给 target，delete 只允许 source）、`TargetEdit`（`segment.update` 的 id 必须 `segment:<ci>:<si>`；`title.update` 的 id 必须 `chapter:`/`toc:` 开头且 target 非空，title 不允许 placements）、`Decision`（`decision.add`: topic/decision/reason/exceptions/evidence）、`Resolution`（`review.resolve`: review_id/issue_id/decision in accepted|dismissed|deferred/reason）。`Placement(id,start,end)` 是段落合并译文中对象的位置（不含 marker）。
- 工作区存储：`Workspaces._append` 在 `state_lock` 下检查项目 identity 未变且 `head == revision-1`，写 `workspaces/v1/<id>/<n>.json`（`workspace.py:86-97`）；`0.json` 以 `baseline=<ref>` 指向 `workspace-bases/v1/<ref>.json`（snapshot: `{identity, ...Book.freeze()}`，`workspace.py:56-58`）。`_head` 枚举 prefix 并要求键连续（`:77-84`）。
- `Revision` 读取：`_view` 从 baseline 向后应用 operations，遇到 `result` 就 thaw 该 snapshot 并截断更早操作，遇到 `restore` 跳到引用号（`workspace.py:154-180`）。`save_run` 把运行后的整本冻结为 result 对象并追加 revision（`:213-223`）；`discard` 追加 `discarded=True` revision（`:225-235`）；`restore(workspace, number, expected_head, dry_run)` 追加 `restore` revision（`:257-265`）；`_submit` 用 `expected base_revision/head` 做乐观并发，`before` 只缓存最近一次 view（`:267-315`）。
- `workspace-publications/<sha256>.json` 记录（`editing/publication.py:343-365`；`storage/workspace.py`）：`workspace`、`revision`、`undo`（被撤销的 publication id 或 None）、`source_sha256`、`created_at`、`images`（键为 `manifest`、`terms`、`segment:<ci>:<si>`，值为 `{before, after}`）。`images` 只在变更位置记录整对象镜像；`manifest`/`terms` 差异各一条，段级差异逐段。`approval = digest({request, live: project.fingerprint(live), selected: sorted(only)})`；confirm 必须匹配。Undo 不是删除记录，而是`undo=<publication_id>` 的新 publication（`publication.py:301-366`）。
- `workspace-attempts/<workspace>/<run_id>.json`：`{workspace,parent,stage,chapter,until_chapter,autofix,run}`（`editing/execution.py:117-131`），用于把私有工作流分支与 usage 回联；`workspace-runs/<run_id>/` 是私有 `WorkspaceStorage` 目录（`:46-53,126`）。
- 独立 EPUB 源修订 `SourceRevisions`（`editing/source.py:29-180`）：`<state_dir>/source-revisions/<source_sha256>/revisions/<n>.json` + `workspace-objects`（成员内容 base64）。记录 `{source_sha256,revision,parent,created_at,summary,members:{name:ref},operations}`；历史 revision 0 为原书；不与正式翻译状态共享身份。

### 2.8 语言策略（Language Policy）与检查点

`packages/core/wenyi_core/i18n/policy/models.py:43-203`：
- `OperationBinding(mode: Literal["auto","on","off"]="auto", options:dict)`（`extra=forbid,frozen`）。
- `ProfilePolicy(source,target,export)`，`PairPolicy(operations,export)`，`ExportDefaults(language_tag?,about_locale?)`。
- `OperationSpec`: `id, point, implementation_version="1", contract_version=1, roles, languages, paths, formats, backends, options_schema, requires, after, before, exclusive_group, writes, failure_policy, llm_operations`。
- `PolicyContext`: `source,target,phase, path="book", format, backend="native", source_identity, task_groups, bilingual, order, preserve_source_style, about_page, genre`。
- `ResolvedOperation`: `id, point, implementation_version, contract_version, options(tuple pairs), origins, enabled, reason, llm_operations`。
- `PolicyPlan`: `context, selections, prompt_values, templates, resources, export, fingerprint, semantic_fingerprint`；`to_dict()={"schema_version":1, **asdict(self)}`。`task_fingerprint(prefix)` 仅哈希匹配 `name==prefix` 或 `name.startswith(prefix+"_")` 的模板、被模板引用到的 rule values、启用的 `prompt.compose` operations（id/实现版本/契约版本/options）；对 `translator/review_fixer/precision` 特判 `lang_guidance` 使用 `configured_lang_guidance`。
- 持久化：`persist_plan` 写不可变 artifact `language-policies/<fingerprint>.json` 并 `log_event("language_policy_resolved", phase, artifact, fingerprint, operations, selections)`（`storage/language_policies.py:18-34`）；`language-policies/checkpoint.json` 保存 `{"analysis": ref, "translation": ref}`（`pipeline/run/language_policies.py:9-18`）；`verify_plan_artifact` 校验 schema_version=1、fingerprint、enabled bool、operation 已注册且 implementation_version/contract_version 与当前 registry 匹配，否则抛 “Pinned language operation is unavailable”（`storage/language_policies.py:37-69`）。Review 阶段策略不放进这个 checkpoint 文件：review config snapshot 只存 `config.language_policy("review").fingerprint`（`review_workflow.py:62-94`）。

### 2.9 用量账本与计时

`packages/core/wenyi_core/llm/usage.py`：
- `UsageSample(prompt_tokens, completion_tokens, total_tokens, cache_hit_tokens?, cache_miss_tokens=0, cache_write_tokens?, uncached_tokens?, cache_write_5m_tokens?, cache_write_1h_tokens?, max_tokens?)`；`cache_unknown_tokens` 属性为 prompt 减去 hit/write/uncached 的下限 0。
- 账本 `schema_version=3`：顶层 `totals` + 四个分组 `by_tier`、`by_stage`、`by_provider`、`by_model`（每组 `slot -> {calls, prompt_tokens, completion_tokens, total_tokens, cache_hit_tokens, cache_miss_tokens, cache_write_tokens, uncached_tokens, cache_unknown_tokens, cache_write_5m_tokens, cache_write_1h_tokens, max_tokens, cache_hit_rate, cache_*_reported_calls}`）+ `labels`。`totals` 由 `by_tier` 重算；`cache_hit_rate` 在 validate/构造时重算；`validate_usage` 接受 v2 并在内存升级，更老需 `wenyi models migrate-usage`（`usage.py:157-207,222-237`）。`UsageTracker` 线程安全累加（`:290-329`）。
- 存储键：书级 `usage.json`（PG 落到 `projects.usage` JSONB，SQLite/File 落 artifact 文件）；Review 级 `reviews/<review_id>/usage.json`；二阶段日志 `usage-pending.json`（`{"version":1,"entries":[{"path":"usage.json"|"reviews/review-.../usage.json","before": identity, "value": ledger}]}`，`runtime_usage.py` + 三后端 `prepare_usage_commit/recover_usage`）。完整算法见 `DATA_FLOW.md`。
- 计时 `timing.json`：`{total_seconds, runs:[RunTimer.snapshot()]}`；run 记录含 `id`（uuid hex）、`operation`、`started_at`、`finished_at`、`elapsed_seconds`、`status`（`running/completed/failed/interrupted`）等（`timing.py:65-122`；PG/SQLite `record_timing` 重新计算总和）。

### 2.10 配置、项目设置与文档

- `Config`（`wenyi_core/config.py:122-273`）：`source_lang`、`target_lang`、`llm: LLMConfig`、`segment: SegmentConfig`、`pipeline: PipelineConfig`（~35 字段：翻译模式、polish、review 多轮/并发、book_understanding、glossary_note_workers、PDF backend/babeldoc 参数、autofix 等）、`output: OutputConfig`、`state_dir`。私有内存属性 `_language_plans`、`_prompt_genre`、`_prompt_overrides`、`_show_reading` **不序列化**，重启后由 config+内置数据重建（`config.py:260-273`）。
- 后端文档变换（`packages/backend/wenyi_backend/config_documents.py:11-56`）：`config_document` 序列化 `language,llm,segment,pipeline,output`；`runtime_document` 再加 `pipeline.prompt_genre`（完整运行快照）；`global_document` 移除创建期项目字段 `translation_mode/prompt_genre/glossary_note_workers`；`project_document` 的 `llm` 只保留 `routes,budget`（`PROJECT_LLM_FIELDS`）。`config_from_document` 单独取 `prompt_genre` 再喂给 `Config.from_dict`（Core YAML 不认识该字段）。
- 持久化域：Web 全局 `application_settings(document, default_template, revision)`、项目 `projects.config/strategy` JSONB；Desktop 全局 `application_settings.document`（含 `config/template/revision/library_roots/last_library_root`）与项目行 `config/strategy`；CLI/桌面重建备份表 `configuration_backups`。
- `plans/defaults`：`config.yaml` 和内置 `_DEFAULT_CONFIG_YAML` 双来源是已知同步负担；`load_bootstrap_defaults` 只读重建（`wenyi_backend/config_rebuild.py:21-23`）。

### 2.11 关键实体字段级快照（生成 / 持久化 / 内存）

| 实体.字段 | 类型/约束 | 生成方式 | 持久化位置 | 内存/派生说明 |
|---|---|---|---|---|
| `Segment.index` | int，章内唯一 | ingest 切分，稳定 | PG `segments.seg_seq`；SQLite/File 章 JSON | 发布时以它作 `segment:{ci}:{si}`；`text_index` 另行计算 |
| `Segment.source` | str | 源解析（ruby/对象标记保留） | 同上 | hash/缓存身份输入；source 变更应触发重建 |
| `Segment.target` | str\|None | 模型/人工/Autofix | 同上，NULL 表示未译 | `""` 是完成；Autofix 发布内部以 `or ""` 归一，需注意 None/空差别 |
| `Segment.target_before_polish` | str\|None | 润色前初译 | 同上 | Precision 的 draft=T1/润色前；历史 `before_polish` 展示用 |
| `Segment.meta` | dict | ingest/清理/对齐/摘要写 | JSON/JSONB | 含 `source_digest*`、`title_translated`、`skip_translation`、`toc_entry_id`、object 上下文等；宽松扩展 |
| `Chapter.status` | str | 初始化 pending；完成 `done` | PG `chapters.status`；manifest chapters[].status | 摘要/读模型从行/manifest 合并；没有 CHECK |
| `manifest.source_sha256` | 64 hex | 上传/确认源时计算并校验 | PG projects.source_sha256 + manifest；SQLite/File manifest | 初始化/恢复/导出的源身份锚点；`_validate_source_identity` |
| `GlossaryTerm.source/target` | str，source 主键 | 抽取/人工/导入 | PG glossary / SQLite glossary / glossary.db | 提示词中顺序按 insertion_id/rowid；target 变动保留冲突 |
| `GlossaryTerm.aliases` | list[str] | 合并去重保序（`merge_aliases`） | JSONB / JSON 文本 | 展示/匹配/提示词共用；`type`/`gender` 经 normalize |
| `Job.status` | str | admission/claim/outcome/recovery | PG jobs / Desktop catalog jobs | 状态机见 STATE_MACHINE；`result.workflow_outcome` 为额外 receipt |
| `Job.run_id` / `arq_job_id` | str | run_id=uuid4.hex；Arq `_job_id=run_id` | 同上 | 业务随运行不变；resume 产生新 job/run_id，旧 job 归档 |
| `Job.params.config_snapshot` | dict | admission 时 `runtime_document(config)` | JSONB/JSON | 冻结执行配置（含 prompt_genre/llm）；任务运行优先于当前项目设置 |
| `Export.status` | str | admit pending / claim running / fail error / publish done / retention deleting | PG exports / Desktop exports doc | 无 failed/expired 持久值；`deleting` 清理后删行 |
| `Review.result.issues` | list[dict] | Review write_completed/partial | `reviews/<rid>/result.json` artifact | 含候选/issue_id/issue_key/severity/evidence 等；结构由 agent 协议约束非 Pydantic 全局模型 |
| `Review.result.changes` | list[dict] | Review 汇总 shadow patch | 同上 | 只建议，不写正式 target（除非 Autofix 服务） |
| `Review.result.reviewed_content_digest` | 64 hex | `content_digest(loaded)` | review result + metadata | 正式内容变化后 review 不可复用/续跑 |
| `Review` round metadata | JSON dict | `_review_config_snapshot` + glossary fingerprint | `rounds/metadata.json` | 复用/恢复身份；含硬编码 policy/reading 值与 guidance |
| `AutofixRecord.record_id` | `autofix-00001` 顺序 | `AutofixCandidates.add` 按加入顺序 | `autofix/index.json` | 只在一次 index 内稳定；location.record_ids 引用它 |
| `AutofixRecord.status` | str | 候选服务/Publisher 回填 | 同上 | planned→applied/not_applied(_no_net_change)；或 failed/dismissed |
| `PublishLocation.before_hash/target_hash` | sha256 text | `text_hash` | 同上 | 发布时防覆盖：current 必须等于 before 且 hash 匹配，或已是 target |
| `Precision.call.record_hash` | sha256 | `identity(payload)` | `calls/<stage>/<uuid>.json` | 读取校验；防篡改；不是数据库 PK |
| `Precision.publication.target_hash` | sha256 | `identity(result.targets)` | `publication.json` | 与章 targets 一致性验证；source_hashes 验证源 |
| `LanguagePolicy.fingerprint` / `semantic_fingerprint` | 64 hex | resolver 计算 | `language-policies/<fp>.json`/checkpoint | 指纹由 policy context/templates/rules/operations 决定；semantic 用于预览/兼容 |
| `UsageLedger.totals/by_*` | dict[slot, counters] | UsageTracker/merge/delta | usage.json / reviews usage / PG projects.usage | `schema_version=3`；validate 重算 totals/labels；`usage-pending` 事务日志 |
| `Book` 冻结 snapshot | refs + inline | `Book.freeze` | workspace-bases/objects artifact | 内存 `Book` 含 terms/manifest/chapters/analysis/contexts/policies/checkpoints/review/decisions |
| `Revision` | strict model | `_append`（state_lock、head 校验） | workspaces/v1/<ws>/<n>.json | 五选一 kind；不可变追加；`_records/_views` 仅会话缓存 |
| `Publication.images` | dict[location, {before,after}] | `_images(live,merged)` | workspace-publications/<sha>.json | 整对象镜像；`_outstanding` 验证 current∈{before,after}；undo 反向 images |
| `ApplicationSettings.document/revision` | JSON dict/int | API save / rebuild | PG/SQLite settings | revision 乐观并发；初始化创建时可无行，load fallback 默认 |
| `CredentialStore` ref | document/row | prepare/commit | Desktop catalog `desktop_credentials` | 仅 `{mode,reference,storage}`；secret 在 vault/session 内存；`system` 无 vault 拒绝 |
| `Desktop project.deleting` | bool + sentinel | remove_project | catalog project doc + `.deleting` 文件 | 非 status；重试删除依据；`_removing_projects` 仅进程内存 |
| `UpgradeAttempt.phase` | str enum | Rust arm / Python _phase | `backups/.upgrade-attempt.json` | prepared/quarantining/publishing；retired marker 表示已消费 |

---

## 3. Web PostgreSQL 物理模型

来源：`apps/api/wenyi_api/db/schema.sql` + `db/migrations.py`。所有项目级表都带 `project_id`（除全局表/模板/备份可为 NULL）。

| 表（行号） | 主键/唯一/关键列 | FK / 级联 | 索引（除 PK 外） | JSONB/语义 |
|---|---|---|---|---|
| `application_settings` (`schema.sql:2-8`) | `id INTEGER PK CHECK(id=1)`、`document JSONB`、`default_template TEXT`、`revision INTEGER`、`updated_at` | 无 | 无 | 全局 config 文档 + 模板 + 乐观 revision |
| `projects` (`:9-35`) | `id TEXT PK`、`name`、`title`、`fmt`、`source_lang/target_lang`、`source_path`、`source_sha256`、`source_meta JSONB NOT NULL DEFAULT {}`、`initialized BOOL`、`initialization_sha256`、`status`、`error`、`strategy JSONB`、`config JSONB`、`manifest JSONB`、`meta JSONB`、`annotation_contexts JSONB`、`analysis JSONB`、`usage JSONB`、`book_title`、`created_at/updated_at`；CHECK hash 64 hex | 自身被所有项目表引用 | 无显式附加（PK） | manifest 内章节为初始化时副本，真实章节以 `chapters` 表为准，`load_manifest` 合并两者（`storage_pg.py:282-319`） |
| `configuration_backups` (`:36-42`) | `id BIGSERIAL PK`、`project_id TEXT NULL`、`document JSONB`、`removed JSONB`、`created_at` | `project_id → projects(id) ON DELETE CASCADE`（NULL 为全局备份） | 无 | 重建前原文档 + 被移除字段列表；无自动保留上限（应用层未清理） |
| `chapters` (`:43-55`) | PK `(project_id, seq)`；`title`、`title_translated`、`href`、`template`、`status`、`review_status`（baseline 有列，migration v2 drop；见下）、`manifest_entry JSONB`、`meta JSONB` | `project_id → projects ON DELETE CASCADE` | 无 | `manifest_entry` 保存额外摘要；`status` pending/done 等；迁移后实际表无 `review_status` |
| `segments` (`:56-70`) | PK `(project_id, chapter_seq, seg_seq)`；`source`、`target`、`target_before_polish`、`kind`、`anchor`、`cont`、`meta JSONB`、`resource_href` | FK `(project_id, chapter_seq) → chapters(project_id, seq) ON DELETE CASCADE` | 无 | 段落文本 + 对象锚点；`target NULL` 未译 |
| `segment_revisions` (`:71-83`) | `id BIGSERIAL PK`、`project_id/chapter_seq/seg_seq`、`kind`、`previous_target`、`new_target`、`created_at` | FK `(project_id, chapter_seq) → chapters(...) ON DELETE CASCADE` | `idx_segment_revisions_paragraph(project_id, chapter_seq, seg_seq, id DESC)` | 只追加变更历史；不存整章快照（显示用 snapshot 条目由历史读取合成） |
| `glossary` (`:84-101`) | `insertion_id BIGSERIAL NOT NULL`、PK `(project_id, source)`；`target`、`reading`、`type`、`gender`、`aliases JSONB`、`first_chapter`、`note`、`status`、`updated_at DOUBLE` | `project_id → projects ON DELETE CASCADE` | `idx_glossary_insertion(project_id,insertion_id)`、`idx_glossary_source_codepoint(project_id,source COLLATE "C")`、GIN trgm on source/target (`:190-191`) | 以 insertion_id 维持提示词稳定顺序；`status` ok/conflict；target 冲突保留旧译并写 `term_conflicts` |
| `term_conflicts` (`:102-112`) | `id BIGSERIAL PK`、`project_id`、`source`、`existing_target`、`proposed_target`、`chapter`、`note`、`resolved BOOL`、`created_at DOUBLE` | `project_id → projects ON DELETE CASCADE` | `idx_term_conflicts_project(project_id,resolved,id)` | 未解决冲突供 resolve 流程；resolve 后更新 glossary.target/status='ok' 并 `resolved=TRUE` |
| `artifacts` (`:119-125`) | PK `(project_id,key)`；`value JSONB NOT NULL`、`updated_at` | `project_id → projects ON DELETE CASCADE` | PK 前缀可用于 `starts_with` | 通用 JSON artifact（除 `usage.json` 特例落 `projects.usage`）；承载审校/精度/策略/工作区/准备缓存等 |
| `artifact_events` (`:126-133`) | `id BIGSERIAL PK`、`project_id`、`key`、`payload JSONB`、`created_at` | `project_id → projects ON DELETE CASCADE` | `idx_artifact_events_key(project_id,key,id)` | 追加记录（如 review events、workflow JSONL 语义） |
| `events` (`:134-146`) | `id BIGSERIAL PK`、`project_id`、`type`、`payload JSONB`、`created_at` | `project_id → projects ON DELETE CASCADE` | `idx_events_project_time(project_id,id DESC)`、`idx_events_project_type(project_id,type,id DESC)`、partial `idx_events_manual_paragraph` for manual edits | 业务事件/审计/术语批次检查点（`batch_glossary_extracted` 从 events 查）；无 source 全文保护（事件 payload 由写入方裁剪） |
| `exports` (`:147-162`) | `id BIGSERIAL PK`、`project_id`、`format`、`options JSONB`、`path`、`size BIGINT`、`status`、`error`、`created_at`、`completed_at`（幂等 ALTER 加列） | `project_id → projects ON DELETE CASCADE` | `idx_exports_project(project_id,status,id DESC)` | `path` 是相对 `DATA_DIR` 的导出路径；`status` pending/running/done/error/deleting；删除 tombstone 后物理删行 |
| `jobs` (`:163-180`) | `id BIGSERIAL PK`、`project_id`、`kind`、`status`、`arq_job_id TEXT`、`run_id TEXT NOT NULL`、`params JSONB`、`result JSONB`、`error`、`created_at/updated_at` | `project_id → projects ON DELETE CASCADE` | `idx_jobs_project_time(project_id,id DESC)`、`idx_jobs_arq_job_id(arq_job_id)`、`idx_jobs_status_updated(status,updated_at)`；migration v3 partial：`idx_jobs_active_kind(project_id,kind,id DESC) WHERE status IN ('queued','running')`、`idx_jobs_workflow(project_id,id DESC) WHERE kind <> 'export'`、`idx_jobs_export_owner(project_id,(params->'export_id')) WHERE kind='export'` | `run_id` 是业务 run；`arq_job_id` 是投递；`params.config_snapshot` 冻结运行配置；`result.workflow_outcome` 保存完成回执；`kind` 实际 `parse|prepare|translation|review|export`（另有已退役 `chapter_translation` 在 resume 时归一） |
| `strategy_templates` (`:181-187`) | `id BIGSERIAL PK`、`name UNIQUE`、`description`、`definition JSONB`、`builtin BOOL` | 无 | UNIQUE(name) | 工作流模板；当前 API 可读写/列出（`routers/strategies.py` 主要从内置常量返回，DB 表保留） |

迁移细节（`db/migrations.py:38-99`）：
- v1 = `schema.sql` 全文（`CREATE TABLE IF NOT EXISTS`、`ALTER TABLE exports ADD COLUMN IF NOT EXISTS`、`CREATE INDEX IF NOT EXISTS`、`CREATE EXTENSION IF NOT EXISTS pg_trgm`）；v2 = `ALTER TABLE chapters DROP COLUMN IF EXISTS review_status`；v3 = 三个 jobs partial indexes。
- 启动时 `init_pool` 在 `pg_advisory_xact_lock(hashtextextended('wenyi:schema',0))` 下运行迁移；`run_migrations` 拒绝 `max(known) > LATEST_VERSION`，但不校验 known 的缺口。`CONFLICTING/UNKNOWN` 旧库若手改 schema_migrations 可能跳过 baseline；高风险但非当前已知生产路径。
- 新库执行 v1 时 `chapters.review_status` 仍被创建（schema.sql baseline 包含该列），随后 v2 删除；所以最终 schema 无该列，`schema.sql` 单独阅读会看到历史列。`VERIFIED`（migration 顺序）。

索引/查询注意：
- `segment_revisions` 仅按项目/章/段查询；`load_history` 还 UNION `events` 的 `manual_translation_edited`（`apps/api/wenyi_api/segment_history.py:52-101`），依赖 partial index `idx_events_manual_paragraph`（`schema.sql:144-146`）。
- GIN trgm 索引在 baseline 创建，但 `storage_pg.py:825-848` 的带 `q` 术语分页使用服务端游标把 `source COLLATE "C"` 全行流到 Python `search_term_page` 做 Unicode 搜索；trgm 索引当前不服务该查询路径。`VERIFIED` 代码路径。

---

## 4. File 状态布局与 SQLite 模型

### 4.1 CLI/File 运行目录布局（相对 run_dir）

`RunStore`/`FileStorage`/`FileArtifacts` + 各领域写 key 汇总：

| 路径/键 | 类型 | 内容/写入方 | 说明 |
|---|---|---|---|
| `manifest.json` | JSON 文件（原子替换） | 初始化最后写；`save_manifest`/`set_chapter_status` | 初始化完成权威标志；含 `source_sha256`、title/fmt/languages、`meta`、`chapters[]`（index/title/href/status/toc_entry_id）、`language_policies`、`initialized=true` |
| `chapters/ch<ci>.json` | JSON | `save_chapter`/`save_chapter_with_status` | 整个 `Chapter` dump；含 segments |
| `events.jsonl` | 追加 JSONL | `log_event` | 运行/术语抽取/手动编辑/精度/审校等事件；按 `batch_glossary_extracted` 推检查点 |
| `usage.json` / `usage-pending.json` | JSON | 用量协调器/恢复 | 账本；pending 是二阶段日志（仅事务中短暂存在） |
| `glossary.db` (+ `-wal/-shm/-journal`) | SQLite | `GlossaryStore` | `glossary` + `term_conflicts` 两表；不存于 JSON |
| `.initializing.json` | JSON | `begin_initialization` / `finish_initialization` | `{source_sha256}`；manifest 成功后删除；存在时 `state_lock` 拒绝继续（除非 workspace recovery） |
| `.state.lock` / `.run.lock` / `.events.lock` / `.assemble.lock` / `.timing.lock` | OS 锁文件 | `locks.py` | run 长锁；state 短锁；event/assemble/timing 专用锁 |
| `.chapter-publication.json`、`.chapter-publication.json.*` | 临时 redo journal | `ChapterPublication` | 仅 chapter+manifest 双写期间短暂存在；读取时隐藏（`run_store.py:638-680`） |
| `analysis.json` | JSON | `save_analysis` | 风格分析 + `book_synopsis`/meta + language/style policy refs |
| `annotation_contexts.json` | JSON | `save_annotation_contexts` | EPUB 注释/对象上下文索引（从 `Document.meta` 拆出） |
| `timing.json` | JSON（原子） | `record_timing`/`save_timing` | `{total_seconds,runs[]}`；PG/SQLite 中同名 artifact |
| `parsed_document.json` | JSON | `parse_document` | `{source_sha256, ingest_config, document}`；解析缓存、非初始化状态；`preview` 解析可复用 |
| `preview.json` | JSON | `parse_source`/upload 失效 | 解析预览摘要；upload 时删除 |
| `preparation/analysis/<hash>.json` | JSON | `_analyze_document` | 风格分析付费缓存 |
| `preparation/digests/<hash>.json` | JSON | `BookUnderstandingService` | `{digest}` 章节摘要付费缓存（同时写回 chapter.meta.source_digest*） |
| `language-policies/<fingerprint>.json`、`language-policies/checkpoint.json` | JSON | `persist_plan`/`initialize_policies`/`commit_revision` | 不可变策略计划 + analysis/translation 当前引用 |
| `reviews/<review_id>/...` | JSON + JSONL 记录 | `ReviewRunStore` | 详见 §2.4：created/result/events/metadata/rounds/agents/chunks/patches/summary/autofix/usage |
| `precision/chapters/<ci>/<start>-<count>/<fingerprint>/...` | JSON | `_PrecisionRun`/`PrecisionRecords` | meta/drafts/synthesis/result/ready/publication/calls；见 §2.6 |
| `precision/shared/...` | JSON 内容寻址 | `PrecisionArchive` | objects/glossaries/revisions/texts：消息、术语、模型快照等去重存储 |
| `workspaces/v1/<ws>/<n>.json` | JSON | `Workspaces._append` | `Revision`（不可变追加） |
| `workspace-bases/v1/<digest>.json` | JSON | `Workspaces.create` | `{identity, ...Book.freeze()}` 初始完整基线 |
| `workspace-objects/v1/<digest>.json` | JSON | `snapshot.save_object`/SourceRevisions | 内容寻址冻结对象（manifest/chapter/analysis/contexts/policies/review, EPUB source member `{content:base64}`） |
| `workspace-publications/<sha>.json` | JSON | `WorkspaceStorage.publish` | publication 记录（images before/after）；见 §2.7 |
| `.workspace-publication.json` | JSON | `WorkspaceStorage.publish` | 发布 redo journal `{publication, record}`；`_finish` 成功并写入 publication 后删除；恢复入口 `WorkspaceStorage.recover` |
| `workspace-attempts/<ws>/<run>.json` | JSON | `editing/execution.run` | 私有工作流运行请求/usage 关联 |
| `workspace-runs/<run>/` | 目录（私有 `WorkspaceStorage`） | `WorkspaceStorage.workflow_store` | 工作区试运行隔离状态，含自己的 manifest/chapters/events/usage/glossary.db/reviews 等；`.workspace-run.lock` 串行重试 |
| `source-revisions/<source_sha256>/...` | 目录（独立 `FileStorage`） | `SourceRevisions` | `revisions/<n>.json` + `workspace-objects/v1/<ref>.json`；EPUB 源编辑历史 |

补充：`RunStore` 的 `FileArtifacts.list_artifacts` 会扫描 run_dir 下所有文件（除 journal 临时名），因此 `glossary.db`、`events.jsonl`、`usage.json` 等特殊文件在“列出 artifacts”时也可能作为键出现；`write_artifact/delete_artifact/append_artifact_record` 对保留的正式状态名（`manifest.json`、`chapters/ch*.json`、journal）抛 `ValueError`（`run_store.py:638-688`）。`Storage` 协议只规定 artifact key，不规定这些物理特例；File 兼容路径是已知契约缺口（`storage/protocol.py:6-11`）。

### 4.2 SQLite 项目库 `state.sqlite3`

`SqliteStorage`（`storage/sqlite.py`）与 `GlossaryStore`/`sqlite_reader_index`：

| 表 | 定义位置 | 关键列/约束 | 语义 |
|---|---|---|---|
| `artifacts` | `sqlite.py:203-205` | `key TEXT PK, value TEXT NOT NULL` | JSON 序列化后的所有 artifact（manifest/chapter/analysis/review/precision/workspace/language-policies/…）；特殊键 `usage.json` 等同样在这里 |
| `artifact_records` | `sqlite.py:207-215` | `sequence INTEGER PK AUTOINCREMENT, key TEXT REFERENCES artifacts(key) ON DELETE CASCADE, value TEXT` | 追加记录（review events、events.jsonl 等）；建 `(key, sequence)` 索引 |
| `chapter_statistics` | `sqlite.py:217-222` | `chapter_index INTEGER PK, artifact_key REFERENCES artifacts(key) ON DELETE CASCADE, title, meta, word_count, target_word_count` | 章节摘要派生投影，供列表/阅读快速读取；由 `save_chapters`/迁移重建，generic `write_artifact` 写 chapters 键时删除该摘要，读取时回退整章 |
| `segment_revisions` | `sqlite.py:224-234` | `id INTEGER PK AUTOINCREMENT, artifact_key REFERENCES artifacts(key) ON DELETE CASCADE, chapter_index, segment_index, kind, previous_target, new_target, created_at TEXT` | 段落修订历史；按 `(chapter_index, segment_index, id)` 索引；文本时间戳 |
| `glossary` | `glossary/store.py:50-63` | `source TEXT PRIMARY KEY, target NOT NULL, reading, type, gender, aliases TEXT, first_chapter, note, status DEFAULT 'ok', updated_at REAL` | 每项目独立术语表，无 `project_id`（库即项目） |
| `term_conflicts` | `glossary/store.py:69-79` | `id INTEGER PK AUTOINCREMENT, source, existing_target, proposed_target, chapter, note, resolved INTEGER DEFAULT 0, created_at REAL` | 同上；`resolved` 0/1 |
| `reader_chapters` | `sqlite_reader_index.py:13-17` | `artifact_key, chapter_index PK, title, meta, binding, total, saved_count`；FK artifact key cascade | 懒建的可重建阅读投影（只对打开过的章） |
| `reader_segments` | `sqlite_reader_index.py:20-28` | `artifact_key, chapter_index, position PK`、`segment_index` UNIQUE within chapter、source/target/target_before_polish/kind/anchor；FK to reader_chapters cascade | 与 chapters/chX 或 parsed_document.json 同步；不作为权威 |

附加：索引 `review_events_by_day`、`manual_translation_events_segment`、`glossary_events_by_chapter` 为 expression partial indexes on `artifact_records`（`sqlite.py:257-270`）。`user_version=3`，`PRAGMA synchronous=FULL`、WAL、foreign_keys=ON、busy_timeout=5000（`sqlite.py:184-195`）。`schema.lock` 串行首次打开；`_batch_glossary_event_cache` 仅为单个 `RunStore`/`FileStorage` 实例内存缓存，不是数据库表。

### 4.3 Desktop catalog `catalog.sqlite3`

来源：`apps/desktop/backend/wenyi_desktop/local_backend.py:113-148`、`local_credentials.py:95-104`、`paths.py`。

| 表 | 列/约束 | 存储形态 | 说明 |
|---|---|---|---|
| `projects` | `id TEXT PK, document TEXT NOT NULL` | JSON 文档 | 字段：`id,name,source_lang,target_lang,strategy,status,title,fmt,book_title,source_path,source_sha256,source_meta,initialized,error,config,created_at,library_root` + 可选 `location`/`deleting`/`deleting_since` 等（`create_project` `:448-469`；`update_project` `:593-601`）；`source_path` 对自定义库仅为文件名引用（`source_reference`） |
| `jobs` | `id INTEGER PK AUTOINCREMENT, project_id REFERENCES projects ON DELETE CASCADE, run_id TEXT UNIQUE, arq_job_id TEXT UNIQUE, document TEXT` | JSON 文档 | 字段：`project_id,kind,status,arq_job_id,run_id,params,result,error,created_at,updated_at,id`；索引：`workflow_jobs_by_project(project_id,id) WHERE kind<>'export'`、`active_jobs_by_kind(status,project_id,kind,id) WHERE status IN ('queued','running')`、`export_jobs_by_export(project_id,params.export_id) WHERE kind='export' AND json_type(export_id)='integer'`（`:122-131`） |
| `exports` | `id INTEGER PK AUTOINCREMENT, project_id REFERENCES projects ON DELETE CASCADE, document TEXT` | JSON 文档 | 字段：`project_id,format,options,status,path,size,error,created_at,completed_at,id`；partial index `unfinished_exports(project_id,id) WHERE status IN ('pending','running')`（`:132-137`） |
| `application_settings` | `id INTEGER PK CHECK(id=1), document TEXT NOT NULL` | JSON 文档 | `config`,`template`,`revision` + `library_roots:list[str]`,`last_library_root`（`_saved_roots` `:266-279`；`save_settings` 合并 `:1463-1473`） |
| `configuration_backups` | `id INTEGER PK AUTOINCREMENT, project_id REFERENCES projects ON DELETE CASCADE, document TEXT, removed TEXT, created_at TEXT DEFAULT CURRENT_TIMESTAMP` | JSON 文本 | 全局备份 project_id NULL；项目备份记录原 config/strategy 与 removed 列表（`config_rebuild.py:65-79,96-105`） |
| `progress` | `id TEXT PK REFERENCES projects ON DELETE CASCADE, document TEXT` | JSON 文档 | 每项目最新进度 `{project_id,run_id,...}`（`local_runtime.ProgressHub` 写入 `save_progress` `:1475-1485`）；仅 advisory，7 天后 snapshot 视为过期（`local_runtime.py:574-585`） |
| `desktop_credentials` | `connection TEXT PK, document TEXT NOT NULL` | JSON 文档 | 仅 `{mode:"environment"|"manual", reference:"<uuid hex>"?, storage:"system"|"session"?}`，无密钥明文（`local_credentials.py:134-141,283-307`） |
| `desktop_external_credentials` | `service TEXT PK, mode TEXT NOT NULL, reference TEXT, storage TEXT, revision INTEGER NOT NULL` | 列 | 当前只 `service='mineru'`；`revision` 用于 compare-and-swap（`local_credentials.py:143-200`） |

Desktop 没有把项目状态放进 catalog；项目域数据只在 `<data-root>/projects/<pid>-<slug>/state.sqlite3`（或自定义 library root）与 `project.json` / `.deleting` 标记里。`project.json` 不是业务表，字段 `{schema_version:2,pid,name,library_root,created_at}`（`local_backend.mark_project` `:335-355`）；`.deleting` 是空 sentinel 文件（`:849-870`）。`catalog.sqlite3` 的 `PRAGMA application_id=0x57594454`, `user_version=2` 由 `catalog.py` 校验，不兼容旧 catalog 时拒绝启动而非迁移。

---

## 5. 生命周期与“在哪里存在”

| 实体/数据 | 内存（运行时） | DB/catalog | 文件系统 | 缓存/临时 | 生命周期/权威 |
|---|---|---|---|---|---|
| Project catalog 行 | `LocalBackend`/`PostgresRepository` 读模型 | PG `projects` / SQLite `projects` | `project.json` 仅 Desktop 标记 | 目录索引 `ProjectDirectoryIndex` 仅单次读 | 持久；不存在时拒绝写（新建流程 handler 负责） |
| Document/Chapter/Segment | `Document`/`Chapter`/`Segment` 对象（翻译章内可变） | PG chapters/segments；SQLite/File chapter artifact + manifest | File chapters/ch*.json | 整章读入后 `_ChapterRun`/autofix 内存副本 | 正式状态在 DB/artifact；manifest 是初始化/清单 */
| 源文件 | `UploadFile` 流 | `projects.source_path/source_sha256` | Web `DATA_DIR/<pid>/source-<uuid>.<ext>`；Desktop 项目目录 `source-<uuid>.<ext>` | 解析缓存 `source/`、`parsed_document.json` | 原文持久；hash 绑定；上传替换后旧源文件不自动清理 |
| Parsed document/preview | `Document` | `parsed_document.json`/`preview.json` artifact（或 PG artifacts/projects preview 列/映射） | 同左 | `ingest_config`决定失效；`parsed_document.json` 是可选缓存 | 可丢弃重建；不是项目初始化权威 |
| Style analysis | dict | `analysis.json`（PG `projects.analysis` 列；SQLite/File artifact） | File 文件 | `preparation/analysis/<hash>.json` 是模型结果缓存 | 初始化提交前写；策略变化会重建；只保留一份 current+历史缓存 |
| 术语/冲突 | `GlossaryTerm` 列表（提示词快照） | PG `glossary/term_conflicts`；SQLite 同库表；File `glossary.db` | 仅 glossary.db | `GlossaryNote` worker 内存 | 持久；顺序是请求缓存身份的一部分 |
| Review result/chunks/rounds | `ReviewSessionState`/`ReviewRoundResult`/agents | `reviews/<rid>/**` artifacts（PG artifact rows/SQLite artifacts/File） | File 同名文件 | agent traces/chunk caches 可恢复；`_active_round`/locks 仅内存 | result.json 是 review 当前结果；events/JSONL 只追加；文件/键双轨见 `ReviewRunStore` |
| Autofix index/records | `AutofixCandidates`/plan | `reviews/<rid>/autofix/index.json` + plan/fixers | File | 保存 index 在改正式译文之前 | index 是发布恢复权威；正式 target 是最终权威 |
| Precision calls/archive | `_PrecisionRun` + threads | `precision/chapters/...`、`precision/shared/...`（artifact） | File | archive 内容寻址对象 | 持久可重放；`publication.json` 是精度批次发布状态；旧 `ready.json` 兼容 |
| Workspace revisions/publications | `Book`/`Workspaces._views` 单视图缓存 | `workspaces/v1/`、`workspace-bases/v1/`、`workspace-objects/v1/`、`workspace-publications/` artifacts | File | `workspace-runs/<run>/` 私有分支；`workspace-attempts/` 描述 | revisions 追加不可变；publications 不可变；正式章节/术语仍由 storage 管理；`.workspace-publication.json` 是 redo 日志 |
| Usage ledger | `UsageTracker`（客户端累计）+ `UsageCoordinator._checkpoint`（已落盘水位） | `usage.json` + `reviews/<rid>/usage.json` + `usage-pending.json`（PG 书级落 projects.usage 列） | File 同名 | LiveStatistics（Redis stats TTL 10s）是内存/缓存，**不是账本** | 持久；`UsageCoordinator` 串行发布绝对总量 |
| Events | 调用方 payload | PG `events` / SQLite `artifact_records(key='events.jsonl')` / File `events.jsonl` | File JSONL | `completed_batch_glossary_keys` 缓存可重建 | 追加；事件是部分检查点的唯一来源（batch glossary） |
| Jobs | 运行时 Arq/`LocalRuntime` task 对象 | PG `jobs` / SQLite `jobs` 文档 | 无（结果见 exports） | `run_id` 在进程内 `_submitted` 集合 | 持久状态机；Arq/Local job id 与 DB 行可能短暂不一致（窗口见 DATA_FLOW） |
| Exports | 渲染输出文件句柄/租约计数（仅 Desktop 内存） | PG/SQLite `exports` + jobs | Web `DATA_DIR/<pid>/exports/<id>/<file>`；Desktop `<project>/exports/<id>/<file>` | cleanup tombstones | DB 行是历史权威；文件存在性由 publish 校验；失败/旧文件可能残留（见 DATA_FLOW） |
| Language policy | `Config._language_plans` 缓存 + `PolicyPlan` | `language-policies/<fp>.json` + checkpoint（artifact） | File | `Config._prompt_overrides` 仅内存 | artifact 不可变；checkpoint 可重写；内置 policy 变化时重建 analysis |
| Settings/Project config | `Config` 对象 + 私有 prompt caches | PG `application_settings/projects.config/strategy`；SQLite `application_settings` + `projects.document` | config.yaml 只读种子（Web/CLI） | `Config._language_plans` 不持久 | 全局设置 revision 乐观锁；项目 config 无 revision（靠任务写锁/行更新） |
| Credentials | Desktop `CredentialStore._session`（若 session-only 或未保存） | catalog reference 行（无密钥） | OS keyring（system） | 子进程 stdin 传入 session snapshot；LLM client 构造时冻结 | 明文只在 OS vault/内存/请求 SecretStr；DB 只存 opaque ref |
| Timing | `RunTimer` 对象/观察者回调 | `timing.json` artifact | File | 监督进程 `_report_clocks` 内存累计 | 持久累计；按 run id upsert |
| SDK Project (独立) | `Batch`/`Unit`/`Glossary` | 独立 `.wenyi` SQLite：`units,terms,data,languages,steps,results`（`project.py:37-60`） | 该 SQLite 文件 | `_connection`/locks 仅对象内 | 不参与 Web/Desktop catalog；与 pipeline Store 不可混用 |

### 5.1 实体关系与关键约束摘要（细节见 `ER_DIAGRAM.md`）

- `projects` 1:N `chapters`，`chapters` 1:N `segments`（PG 复合 FK + cascade）；`segments`/`segment_revisions` 的 `project_id` 既由 `project_id` 也由父章节 FK 保护。
- `jobs`/`exports` 独立 N:1 `projects`；**export job 与 export 的关联不是 FK**：PG 用 `(jobs.params->>'export_id')::bigint` + `kind='export'` + 应用层 `export_transition` 约束；SQLite 用 `json_extract(params.export_id)`。损坏/手工修改的 job params 可通过 `persisted_export_id` 的整数检查被拒绝，但 DB 无法 FK 约束 JSON。
- `run_id`/`arq_job_id` 在 PG jobs 无 UNIQUE 约束（`schema.sql:163-180`），Desktop catalog `jobs` 有 UNIQUE 两列（`:120`）；PG 依赖应用生成 UUID 与 `ORDER BY id DESC LIMIT 1` 查询，跨平台一致性由服务层而非 DDL 保证。`VERIFIED` DDL 差异。
- `project_id` 在 SQLite 每项目 DB 内**不作为列存在**（库文件即项目）；catalog 中的 `project_id` 仅指向项目目录/行，不与 per-project `state.sqlite3` 做数据库级 FK。项目目录可移动/外接盘；`paths.ProjectDirectoryIndex` 通过目录名/`project.json` 找项目，`LocalBackend.project_dir` 以 catalog `library_root` 为权威。
- `artifact key` 是跨后端唯一的“非 FK 外键”：PG/SQLite/File 的 reviews/autofix/precision/workspaces 通过约定字符串查找；其数量、命名、JSON 结构无集中 schema 校验。

---

## 6. 事实 / 推断 / 未知 / 冲突

- `VERIFIED`：PG 表/列/约束/索引与三版迁移；SQLite catalog 与 project 表；File 特殊文件与 artifact key；Document/Chapter/Segment、GlossaryTerm、Review/Autofix/Precision/Workspace 模型字段；usage 账本 schema；语言策略 PolicyPlan 与 artifact；`target None` 语义。
- `INFERRED`：artifact 数据（review/autofix/precision/workspace）在 PG 把所有 JSON 放入 `artifacts.value/artifact_events.payload` 时，单行 JSONB 大小与写入频次可能成为大项目性能/锁竞争瓶颈；File `timing.json` 与 `glossary.db` 作为非 artifact 文件被 `list_artifacts` 扫描时可能出现“列出但不属于 artifact”的调用者假设差异（代码可证，调用者是否依赖未全量追踪）。这两点未运行 profiling。
- `UNKNOWN`：生产 PG 数据库实际 `schema_migrations` 状态、是否存在历史手工 schema（非迁移创建）；各部署的 `application_settings.document` 是否早于当前 v3 rebuild 格式。Desktop 实际 OS keyring 后端与真实用户升级路径上的 keyring 可用性未验证。
- `CONFLICTING`：`schema.sql` baseline 仍创建随后被 v2 删除的 `chapters.review_status`；`Storage` 协议暴露路径属性但注释承认是契约缺口；`PostgresStorage.load_chapter` 缺失抛 `KeyError` 而 SQLite/File 抛 `FileNotFoundError`（`storage_pg.py:529-536`、`sqlite.py:1037-1042`、`run_store.py:598-600`）；`review_status` 在 `schema.sql` 与实际表状态之间需以迁移后 schema 为准。
