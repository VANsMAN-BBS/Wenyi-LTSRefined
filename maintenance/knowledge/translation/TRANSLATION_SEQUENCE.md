# 翻译执行顺序与调用链（Translation Sequence）

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED`（源码/配置直接确认） / `INFERRED`（由实现推断，未运行） / `UNKNOWN`（尚未确认） / `CONFLICTING`（实现/文档冲突）

说明：下列 Mermaid `sequenceDiagram` 是**静态调用流重建**，不是运行时 trace；函数名/路径来自基线源码，消息里的异步/队列只是调用关系，不代表已实测时序。Web/Desktop 的进度回传链路中，前端 WebSocket 消费与后端发布之间的网络细节（Redis/WS fan-out）只做了部分源码核对，相关跳转标注 `INFERRED` / `UNVERIFIED` 细节。深入机制见 [TRANSLATION_PIPELINE.md](TRANSLATION_PIPELINE.md)、[PROVIDER_LAYER.md](../providers/PROVIDER_LAYER.md)。

---

## 1. CLI 客户端 + Pipeline 主流程（VERIFIED 入口与调用）

入口：`packages/cli/wenyi_cli/commands/workflows.py:translate`（338）→ `_translate_impl`（约 180-294）装配 `Orchestrator`（237）并调用 `orch.run_all(...)`（268）或 `orch.run(..., only_chapter=...)`（256）；高级流程 `_prepare_impl`（296）→`prepare_for_translation`（314），`review`（423/451）→`run_review`。

```mermaid
sequenceDiagram
    autonumber
    actor User as 用户(CLI)
    participant CLI as wenyi_cli commands/workflows.py
    participant Orch as Orchestrator
    participant Prep as PreparationService
    participant Ingest as segmenter/readers
    participant TR as TranslationService
    participant Batch as TranslationBatchExecutor / PrecRun
    participant Agent as TranslatorAgent / PolisherAgent / PrecisionAgent
    participant Cli as RoutedLLMClient
    participant Adp as ProviderAdapter
    participant Model as 外部模型服务
    participant Store as Storage(RunStore/Glossary)

    User->>CLI: wenyi translate book.epub
    CLI->>CLI: Config.load / validate_api_configuration
    CLI->>Orch: Orchestrator(config, allow_glossary_notes=True)
    Orch->>Orch: PipelineRuntime + services
    CLI->>Orch: run_all(input_path, progress=cb)
    Orch->>Orch: run_steps({"translate","assemble",[review]})
    Orch->>Orch: run(input_path)
    Orch->>Prep: prepare(input_path)
    Prep->>Store: lock(); locate_input_storage / bind_llm_events
    Prep->>Ingest: parse_document -> load_document(...)
    Ingest-->>Prep: Document(chapters, segments, meta)
    Prep->>Store: parse cache, begin_initialization, stage_document
    Prep->>Prep: detect_language_ai (可选) -> apply_language
    Prep->>Prep: chapter digests + _analyze_document
    Prep->>Store: save_analysis; offline cache; save_manifest(initialized=True)
    Prep-->>Orch: store
    Orch->>Prep: activate(phase="translation"); ensure_understanding
    Orch->>TR: run(store, book_synopsis)
    loop 每个待译章节 (串行)
        TR->>Store: load_chapter; recover_publications(state_lock)
        loop 每个 batch
            TR->>TR: _plan_batch(BatchPlan)
            alt standard mode
                TR->>Batch: TranslationBatchExecutor.execute(plan)
                Batch->>Agent: Translator.draft(...)
                Agent->>Cli: complete(operation="translation.body", json_mode=True)
                Cli->>Adp: generate()
                Adp->>Model: HTTP/SDK request
                Model-->>Adp: 响应/usage
                Adp-->>Cli: text + usage
                Cli-->>Agent: text
                Agent-->>Batch: targets
                opt polish=true
                    Batch->>Agent: Polisher.refine(draft,...)
                    Agent->>Cli: complete(operation="polish.body")
                    Cli->>Adp: generate()
                    Adp->>Model: HTTP/SDK request
                    Model-->>Cli: polished text
                    Agent-->>Batch: polished
                end
            else three_draft_synthesis
                TR->>Batch: PrecisionBatchExecutor.execute(plan)
                Batch->>Batch: 3× PrecisionAgent draft (线程池) + synthesize
                Batch-->>TR: BatchResult + precision_key
            end
            TR->>Store: save_chapter / save_precision_batch (targets)
            TR->>TR: align annotations / docx styles
            TR->>Agent: extract_batch_glossary -> GlossaryExtractor
            Agent->>Cli: complete(operation="glossary.extract")
            Cli->>Adp: generate()
            Adp->>Model: HTTP/SDK request
            Model-->>Cli: JSON terms
            Agent->>Store: upsert_term(...)
            TR->>Store: log_event(batch_translated / batch_glossary_extracted); usage.flush(batch)
        end
        TR->>TR: _finish_chapter: 整章抽取 + save_chapter_with_status(done)
    end
    TR->>Store: title_translation (若无 pending) -> save_manifest
    Orch->>Orch: _finish_steps_locked: review? / assemble_live -> outputs
    Orch-->>CLI: result{store, outputs, review_*}
    CLI-->>User: Usage / Timing / 输出路径
```

备注（VERIFIED）：`Orchestrator.run_all`（`pipeline/orchestrator.py:350-368`）只在 `config.pipeline.review` 为真时加入 `review`；`run_steps` 中 `translate` 调 `self.run`（持有一次 `store.lock()`），随后 `_finish_steps_locked` 再取一次锁（`orchestrator.py:267-281`），两阶段之间锁不连续（Stage 2 已记）。进度回调 `cb` 把 `progress(done,total,label,payload)` 转发到 Rich/machine 输出（`workflows.py:246-252`）。

### 1.1 SDK 单次调用链（`Engine`，不经过整书 state，VERIFIED）

`wenyi_core.Engine.translate`（`engine.py:192-240`）→ 按 `group` 拆分 titles：`Translator.translate_titles`（`steps/translator.py:224-235`→`TitleTranslator.translate`→`client.complete_json(operation="translation.title")`）与正文 `Translator.translate`（`steps/translator.py:105-175`）：
`mark(source,"u{i}")` → `_slices`（`split_text`/`split_text` token 切片）→ `_requests`→`_Slice` 批 → `TranslatorAgent.draft_batch`（`steps/agents/translator.py:248-333`）→`TranslatorAgent._call_batch`→`RoutedLLMClient.complete`→`ProviderAdapter.generate`→模型；返回 `Draft`/`RichText`，由 `as_translation` 绑定对象；`Engine.translate` 末步 `self.align(...)`→`Aligner.align`（可选）。不产生磁盘状态。

---

## 2. Web API + Arq Worker 链路（入口/调用 VERIFIED；WS 扇出细节部分 INFERRED）

- 前端：`packages/ui/src/api/client.ts:api.translate`（91-95）`POST /projects/{pid}/translate`，body `{strategy?}`；Review 用 `api.runAiReview`（209-213）`POST /projects/{pid}/review/run`。
- 后端路由：`packages/backend/wenyi_backend/routers/projects.py:start_translation`（202-219）可选应用 strategy 配置，再 `start_job(pid,"translation")`；`routers/dependencies.py:start_job`（61-…）委托 `job_service.start_job`（`job_service.py:33-81`）：检查 `TASK_FUNCTIONS`、项目/来源存在、活跃同 kind 任务去重（idempotent admission，51-55）、生成 `run_id=uuid4().hex`、保存 runtime config snapshot、`jobs.admit_job(...)`、`await enqueue(TASK_FUNCTIONS[kind], _job_id=run_id, project_id=..., run_id=..., **params)`；队列失败 `jobs.fail_admission` + 503。Review 路由 `routers/review.py:run_ai_review`（87-96）调用 `start_job(pid,"review",params={"autofix":...})`；缺章/凭证等校验在路由/operation 中。
- Worker：`apps/api/wenyi_api/workers/__init__.py:WorkerSettings`（81-89）注册 `run_parse/run_prepare/run_translation/run_review`，`workflow_startup`（49-52）把 `context.run_workflow_process` 设为 `workflow_supervisor(context)`（55-67）→`process.run(request, dependencies, [python,"-m","wenyi_api.workers.workflow_child"], ...)`；子进程 `apps/api/wenyi_api/workers/workflow_child.py:execute`（12-21）→`runner.execute(request, workflow_dependencies(context), preclaimed=True)`。
- 执行：`packages/backend/wenyi_backend/workers/tasks.py:run_translation`（51-53）/`run_review`（56-58）经 `_worker_entry` 验签（16-29）→`_run`（32-38）→`context.run_workflow_process(request)` 或 `runner.run`。`runner.execute`（`execution/runner.py:140-247`）持有 `storage.lock()`，启动 pause 监控线程，绑定 client 事件 sink/指标观察者，调用 `dependencies.operation(request, storage, progress, bind_client)`；进度通过 `progress`→`redis_progress_fn` 发出（180-189）；异常映射为 `WorkflowOutcome("paused"/"error")` 并记录 `task_paused`/`pipeline_error`（219-246）。
- 业务操作：`packages/backend/wenyi_backend/execution/operations.py:run_operation`（78-106）→`services.config_for`→（prepare 首次可能 `parse_source`）→`services.build_client(config)`→`client.validate_credentials(configured_operations(...))`→`book_operation`（53-75）：`services.build_workflow(config, client, storage, workflow_run_id=...)`（`bindings.py:build_workflow` 构造 `Orchestrator`）→ `prepare_for_translation` / `run_review` / `run_steps({"translate",[review]})`。
- 进度到前端：`packages/ui/src/lib/ws.ts:useProjectProgress`（64 起）连接 WebSocket，按 `kind`（snapshot/progress/translation/batch/chapter/parse/prepare/review/term/log/error…）失效对应 React Query 快照并更新 `ProgressPage`（`features/progress/ProgressPage.tsx:7,56` 等）。后端 Redis→API WebSocket 的广播实现本次未逐行核对 → 全链路为 `INFERRED` 的扇出细节；"Worker 进度经 Redis 发布"由 `runner.py:180` 的 `redis_progress_fn` 与 `live_statistics`/telemetry 代码佐证。

```mermaid
sequenceDiagram
    autonumber
    actor User as 用户(Web)
    participant UI as packages/ui (client.ts/ws.ts/ProgressPage)
    participant API as FastAPI routers/projects.py
    participant Job as job_service.start_job
    participant Arq as Arq queue
    participant Task as backend/workers/tasks.py run_translation
    participant Sup as Arq workflow supervisor
    participant Child as apps/api workflow_child
    participant Run as backend execution/runner.execute
    participant Op as execution/operations.book_operation
    participant Orch as Orchestrator
    participant Core as pipeline Runtime/Translate/Review
    participant LLM as RoutedLLMClient -> Provider -> Model
    participant PG as PostgresStorage / usage/state

    User->>UI: 点击“开始翻译”
    UI->>API: POST /projects/{pid}/translate {strategy?}
    API->>API: start_translation (可选 strategy_to_config)
    API->>Job: start_job(pid,"translation")
    Job->>Job: 校验项目/去重 admit_job(run_id, config_snapshot)
    Job->>Arq: enqueue("run_translation", job_id=run_id, project_id, run_id)
    Arq-->>API: job accepted
    API-->>UI: {job_id, project_id, kind} (JobEnqueued)
    Arq->>Task: run_translation(ctx, ...)
    Task->>Task: _worker_entry verify_task / use_context
    Task->>Sup: context.run_workflow_process(ExecutionRequest)
    Sup->>Child: process.run -> spawn python -m wenyi_api.workers.workflow_child
    Child->>Run: execute(preclaimed=True)
    Run->>Run: storage.lock(); claim job; start pause watcher
    Run->>Op: operation(request, storage, progress, bind_client)
    Op->>Op: config_for -> build_client -> validate_credentials
    Op->>Orch: bindings.build_workflow + run_steps / run_review / prepare_for_translation
    Orch->>Core: prepare -> detect/digest/analyze; translate/review/autofix
    Core->>LLM: complete(...)
    LLM-->>Core: 文本 + usage 事件
    Core->>PG: save_chapter/manifest/usage/events (state_lock/lock/journal)
    Core-->>Run: progress(done,total,label)
    Run->>Run: redis_progress_fn 发布进度 (Redis pub/sub)
    Run-->>UI: (INFERRED fan-out) WebSocket 进度/结果
    UI->>UI: useProjectProgress 按 kind 失效 queries + 刷新页面
    Run->>PG: job 终态/outcome + task_completed/pipeline_error
```

Desktop 本地链路（VERIFIED 关键组件）：同一 `api.translate` 请求到达本地后端（服务由 `apps/desktop/backend/wenyi_desktop/desktop.py:main/serve` 启动；具体本地 HTTP 适配层未逐行核对 → `INFERRED` 复用共享 backend router）→ `LocalRuntime.enqueue`（`local_runtime.py:242-273`）→ `workflow_supervisor`（`workflow_child.py:94-149`）以 `--workflow-child` 启动 `wenyi_desktop` 子进程并注入 workspace/config/credentials/bridge 快照（115-123），父进程通过 `receive` 处理 cache/publish/diagnostic 帧（125-134）；子进程 `workflow_child.execute`（56-91）`use_context` + `use_bridge_connection` → `runner.execute(request, workflow_dependencies(context), preclaimed=True)` → 与 Web 相同的 `book_operation`→`Orchestrator` 核心；进度经发布帧/本地运行时→前端 `useProjectProgress`。Desktop 状态由 SQLite workspace 适配，Web 由 Postgres；核心 pipeline 代码相同。

---

## 3. 标准批次 vs 精度三草稿（VERIFIED）

标准模式（默认 `pipeline.translation_mode="standard"`）每批：一次 `translation.body`（可能因对齐失败重试若干次/逐段兜底）+ 可选一次 `polish.body`（优先继续对话形式 `polisher_continue_user`）；精度模式（`translation_mode="three_draft_synthesis"`，要求 `polish=true`，`config.py:137-143`）每批：3 次并发 `translation.body`（草稿）+ 1 次 `polish.body`（`precision_synthesize`，`agents/precision.py:184-195`），另有 `PrecisionRecords` 逐调用落盘。

```mermaid
sequenceDiagram
    autonumber
    participant T as TranslationService.translate_chapter
    participant R as _ChapterRun/_plan_batch
    participant B as _save_batch
    participant Std as TranslationBatchExecutor
    participant P as _PrecisionRun
    participant A as Agents
    participant C as RoutedLLMClient
    participant S as Storage

    T->>R: per batch: BatchPlan.capture(...)
    alt standard
        T->>B: _save_batch(plan)
        B->>Std: execute(plan, polish=config.polish)
        Std->>A: Translator.draft(sources, refs, glossary, context, following, ...)
        loop attempt <= align_retry_limit+1
            A->>C: complete("translation.body", json_mode=True)
            C-->>A: JSON text
            A->>A: 验证长度/类型/非空；失败 -> AlignmentError
        end
        opt polish
            Std->>A: Polisher.refine(draft, sources, glossary, ...)
            A->>C: complete("polish.body") [优先 continue 对话]
            C-->>A: polished
        end
        Std-->>B: BatchResult(targets, before_polish, precision_key=None)
        B->>T: continue_slices 修正切片边界，写 segment.target/target_before_polish
    else three_draft_synthesis
        T->>B: _save_batch(plan)
        B->>P: PrecisionBatchExecutor.execute(plan, store, checkpoint, progress)
        P->>P: _PrecisionRun.__init__: binding/fingerprint/key; read result / legacy ready
        alt 缓存命中
            P->>S: read precision/.../result.json (校验 payload_hash/fingerprint)
        else 需要生成
            par 3 个草稿线程
                P->>A: PrecisionTranslator.draft (agents[0].translate)
                A->>C: complete("translation.body")
                C-->>A: draft JSON
                P->>S: PrecisionRecords.record(call) + archive targets_ref
            end
            P->>A: PrecisionTranslator.synthesize(drafts)
            A->>C: complete("polish.body")
            C-->>A: synthesis JSON
            P->>S: write drafts/*.json, result.json, publication.json(ready)
        end
        P-->>B: BatchResult(targets, before_polish, precision_key)
        B->>T: save_precision_batch(state_lock: reload, verify indices/sources, save_chapter)
        T->>S: mark_published(publication -> published)
    end
    T->>S: _align_batch_context; extract_batch_glossary; notes; update history; usage.flush(batch)
```

进度/检查点差异：标准模式失败只保留已保存批次的译文与用量；精度模式的每次调用 receipt（`precision/.../calls/...`）、草稿、结果和 ready publication 都可在重启后恢复（`precision.py:227-279,395-465`；`precision_records.py:53-175`）。渲染异常/`PrecisionError` 在 `_PrecisionRun.execute` 中记录 `precision_batch_paused` 并上抛（271-279）。

---

## 4. BabelDOC PDF 路径（VERIFIED 关键函数；外部桥内部与装配器细节未展开）

```mermaid
sequenceDiagram
    autonumber
    actor User as 用户
    participant Prep as input_preparation.parse_document
    participant Seg as load_document[.pdf,babeldoc]
    participant BD as ingest/pdf_babeldoc
    participant Insp as _PdfInspection / bridge client
    participant Bridge as 外部 BabelDOC HTTP 服务
    participant Store as Storage / 章节状态
    participant TR as TranslationService
    participant BC as BabeldocContext
    participant AL as Annotation/DocxStyle services
    participant Exp as 导出(fillback helpers; assembler 未展开)

    User->>Prep: translate PDF (pdf_backend="babeldoc")
    Prep->>Seg: parse_document -> load_document(pdf_backend="babeldoc")
    Seg->>BD: read_pdf_babeldoc(path, bridge_url, pages, timeout, cache)
    BD->>Insp: _PdfInspection(path).is_image_only(pages)
    alt 选中页仅图片无文本层
        BD-->>Seg: raise BabeldocBridgeError(提示 MinerU/OCR)
    else 有文本层
        BD->>Insp: BabeldocBridgeClient(...).extract(path, pages)
        Insp->>Bridge: HTTP /extract
        Bridge-->>Insp: {session_id, paragraphs:{paragraphs:[...]}}
        BD->>BD: 校验 session_id/paragraphs；保存 babeldoc_extract.json(cache)
        BD->>BD: _PdfInspection.chapter_starts() -> _chapters_from_paragraphs()
        BD->>BD: _segments_from_para: 段落/rows 拆分、protected formula 转对象、babeldoc_id/layout_label/page
        BD-->>Seg: Document(fmt="pdf", meta.babeldoc=true, babeldoc_session_id...)
    end
    Seg-->>Prep: doc (不触发 split_long_segments)
    Prep->>Store: 缓存 parsed_document.json -> prepare/初始化
```

```mermaid
sequenceDiagram
    autonumber
    participant Prep as PreparationService
    participant Store as Storage(RunStore)
    participant TR as TranslationService
    participant BC as BabeldocContext
    participant Agents as Translator/Polisher/Extractor
    participant Align as AnnotationService / DocxStyleService
    participant Write as formats/documents.write and pdf_babeldoc fillback

    Prep->>Store: stage_document -> manifest/analysis/annotation_contexts
    Store-->>TR: TranslationService.run
    loop 章节
        TR->>BC: for_chapter(chapter) -> sections/body/labels
        TR->>TR: _chapter_batches: BC.groups(segments) -> resume_batches(max_tokens_per_batch)
        loop 分组后的 batch
            TR->>TR: _plan_batch: recent_context(BC.recent_targets同section) + babeldoc_following/next_source
            TR->>Agents: translate/polish (metadata tags/roles 随原文/标记进入 prompt)
            Agents-->>TR: targets (无切分长段, 无 Babeldoc 切分)
            TR->>Store: save_chapter; 对齐 annotations/docx styles
            TR->>Agents: extract_batch_glossary
        end
        TR->>Store: _finish_chapter + save_chapter_with_status(done)
    end
    Note over TR,Align: BabelDOC 段落中保护对象按 annotation.items 进入 Translator/Review 的 object contexts
    Write->>Store: 读取 manifest/正式章节 (导出阶段)
    Write->>Write: pdf_babeldoc._fillback_groups/rows_from_store/translations_from_store
    Write->>Write: 经 BabelDOC bridge 或 PDF 写回管线输出 (assembler 细节本次未展开; UNKNOWN)
```

BabelDOC 的验证事实：`read_pdf_babeldoc_once` 使用 `cache_dir/<digest>/babeldoc_extract.json`，仅在 `renew=False` 且 `pages` 匹配时复用（`pdf_babeldoc.py:426-435,466-471`）；read 之后写 PDF 的 assembler 与 bridge session 回填异常重试（`formats/documents.py:153-164`）本次仅核对到读取侧/`fillback_*` 辅助函数，具体 writer 组装顺序为 `UNKNOWN`。分段图注：`_segments_from_para` 中 `pages` 字段、`toc_starts` 为 0-based，导出 1-based 仅用于 `Unit.meta["page"]`（`documents.py:292-293`）。

---

## 5. 紧凑函数级调用序列（备查，VERIFIED 源码符号）

1. **整书标准翻译（CLI）**
   `wenyi_cli/commands/workflows.py:translate` → `context().load_config` / `validate_api_configuration` → `Orchestrator(config, allow_glossary_notes=True)` → `Orchestrator.run_all` → `Orchestrator.run_steps` → `Orchestrator.run` → `PreparationService.prepare` → `locate_input_storage/locate_input_run` → `storage.lock` → (`_resume_existing` | `begin_initialization`→`parse_document`→`load_document`→`read_*`/`_epub_native.*`→`_prepare_locked`→`_initialize_document`→`detect_language_ai`→`apply_language`→`stage_document`→`initialize_policies`/`ensure_chapter_digests`→`_analyze_document`→`save_manifest`/`finish_initialization`) → `Orchestrator._run_locked` → `PreparationService.activate` → `ensure_understanding` → `TranslationService.run` → `load_translation_inputs` → 每章 `translate_chapter` → `_chapter_batches` → `_plan_batch` → `_save_batch` → (`TranslationBatchExecutor.execute` | `PrecisionBatchExecutor.execute`) → `save_chapter`/`save_precision_batch` → `_align_batch_context` → `extract_batch_glossary` → `GlossaryNotes.maintain` → `usage.flush("batch")` → `_finish_chapter` → `TitleTranslationService.run` → `repair_fallbacks` → `Orchestrator._finish_steps_locked` → (`ReviewService.run_session` → `ReviewAutofixService.run`?) → `AssemblyService.assemble_live` → `usage.flush("pipeline")`。
2. **静默 LLM 请求（所有任务共用）**
   `Agent._ask_json/_complete_json_turn` 或 `Reviewer.review_result`/`ReviewFixer.propose`/`ReviewActionLoop.run`/`GlossaryNoteAgent.update` → `RoutedLLMClient.complete(messages, operation, json_mode, max_tokens)` → 查 `self.routes[operation]`（未注册且 custom_steps_like 时借用 custom 路由）→ `_complete` → `limits.check` → `adapter.generate` → `ProviderAdapter.generate`→`provider_retry(...)(request)` → `context.attempt_scope()` → `RequestLimits.attempt` → `_request`（SDK/HTTP）→ `record_usage`/`record` → `usage.record` + `limits` actual 调整 → 返回文本 → Agent 解析/验证 → 任务级保存。
3. **Review/Autofix 摘要**
   `Orchestrator.run_review` → `ReviewService.run_session` → `_open_session`（`load_latest_review_result`/`ReviewRunStore.find_resumable`/`start`）→ 每轮 `ReviewRoundService.review_round` → 每章 `ReviewChunkService.review_chapter` → `review_once`（`Reviewer.review_result`→`ReviewAgentLoop.review_chunk`→`ReviewActionLoop.run`）→ `normalize_review_issues`→`build_conflict_groups`→`ReviewConflictArbiter.arbitrate`→`apply_review_arbitrations` → `ReviewSessionState.after_scan` →（fix 分支）`propose_review_patches`（`ReviewFixer.propose`）→`prepare_fix`→`after_fix` → `review_results.write_completed` → `ReviewRunStore.finish` → `usage.flush(review=debug)`；启用 autofix 时 `ReviewAutofixService.run`→`AutofixCandidateService.prepare`（`AutofixVerification.fix_job`）→`save_plan`→`AutofixPublisher.apply`→`save_chapter`+对齐→`finish`。
4. **Engine SDK（无状态）**
   `Engine.translate` → `Translator.translate`（`mark`/`_slices`/`_requests`）→ `TranslatorAgent.draft_batch`→`_call_batch`→`RoutedLLMClient.complete`；polish/verify/revise/extract_terms/summarize/describe_style 分别走对应 `ModelStep`；`Engine.verify` 最终 `EvidenceReviewer.verify`（`BookEvidenceIndex`+`ReviewAgentLoop`）。`Project`/`BookWorkflow` 另见 `project.py`/`workflow.py`。

---

## 6. 事实/推断/未知（本文件）

- `VERIFIED`：第 1-5 节所有函数名、路径与调用边均来自上述源码行；CLI 入口/Orchestrator 方法、Arq Worker 注册与子进程 supervisor、`execution/operations.py` 的 `book_operation`、Desktop `workflow_child`/`LocalRuntime.enqueue`、UI `api.translate` 与 `useProjectProgress` 存在性；标准/精度与 BabelDOC 分支条件/调用序列。
- `INFERRED`：Web Redis→WebSocket 广播到 `useProjectProgress` 的具体 fan-out 实现；Desktop 前端经由本地后端共享同一个 `/projects/{pid}/translate` 路由（共享 backend API 的封装未逐行读）。
- `UNKNOWN`：真实网络延迟/并发下的时序；Desktop/Web 暂停在进程级别的完整信号传播路径；BabelDOC PDF 最终写回 assembler 内部；`process.run` 子进程 IPC 异常边界的所有分支；`Project`/`BookWorkflow` 用户侧驱动的细节（见源码 `project.py`/`workflow.py`，本文不展开）。

返回：[TRANSLATION_PIPELINE.md](TRANSLATION_PIPELINE.md) · [TRANSLATION_PRINCIPLES.md](TRANSLATION_PRINCIPLES.md) · [TRANSLATION_ENGINEERING_THEORY.md](TRANSLATION_ENGINEERING_THEORY.md) · [PROVIDER_LAYER.md](../providers/PROVIDER_LAYER.md) · Stage 2 [EXECUTIVE_SUMMARY](../../reports/stage2/EXECUTIVE_SUMMARY.md)
