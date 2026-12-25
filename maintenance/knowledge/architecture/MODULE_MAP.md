# Wenyi Personal 模块地图（MODULE_MAP）

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；文件/行号/符号为近似基线位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

本文件回答：**改某个功能/排查某类问题时，先看哪些文件、哪些符号、对应哪些测试、影响谁**。  
边界规则的详细证据见 `../architecture/DEPENDENCY_GRAPH.md` 与 `../../reports/stage2/architecture-audit.md`；数据结构见 `../data-model/DATA_MODEL.md`；调用链见 `../translation/TRANSLATION_SEQUENCE.md` 等。

---

## 1. 全仓目录 → 职责速查

| 路径 | 主职责 | 主入口/关键符号 | 测试/验证 |
| --- | --- | --- | --- |
| `packages/core/wenyi_core/` | 翻译引擎/内置流水线/格式/存储/LLM/术语/Review/编辑 | `__init__.py` 公开名称；`engine.py:Engine`；`pipeline/orchestrator.py:Orchestrator` | `packages/core/tests/`（175 文件 / 2,152 个静态 `test_*`） |
| `packages/core/rust/` | PyO3 原生 `_epub_native`：EPUB/DOCX/HTML/PDF/FB2/TXT/MD/EPUB 编辑 | `rust/src/lib.rs` PyO3 注册；`epub/{ingest,export,extract,generate,archive,dom}.rs`；`docx/*`；`pdf/*`；`html/*`；`epub/edit/*` | `cargo test --manifest-path packages/core/rust/Cargo.toml`；Core Python 格式测试 |
| `packages/backend/wenyi_backend/` | Web/Desktop 共享 HTTP 契约、路由、应用服务、执行编排、workers、端口 | `application.py:create_app`；`context.py:BackendContext`；`execution/{runner,process,exporting,bindings}.py`；`routers/*`；`workers/*` | `packages/backend/tests/`（45 文件 / 218 测试函数） |
| `packages/cli/wenyi_cli/` | 本地 CLI 装配与命令 | `main.py:main`；`cli.py`；`commands/*`；`model_commands.py` | `packages/cli/tests/`（14 文件 / 109 测试函数） |
| `apps/api/wenyi_api/` | Web API 与 worker 的 PostgreSQL/Redis/Arq 适配与装配 | `main.py:create_app`；`adapters.py`；`dal.py`；`storage_pg.py`；`db/{pool,migrations,schema.sql}`；`workers/*`；`queue.py` | `apps/api/tests/`（30 文件 / 198 测试函数；PG/Redis 用例缺服务会跳过） |
| `apps/desktop/backend/wenyi_desktop/` | Desktop 私有回环服务、SQLite catalog/本地运行器/凭据/更新恢复/插件 | `desktop.py:main`；`main.py:create_app`；`local_backend.py:LocalBackend`；`local_runtime.py:LocalRuntime`；`local_credentials.py:CredentialStore`；`updates.py`；`babeldoc_plugin.py:BabeldocPlugin`；`project_import.py` | `apps/desktop/backend/tests/`（39 文件 / 372 测试函数） |
| `apps/desktop/src/` | Tauri 2 Rust 宿主 | `main.rs`；`process.rs:Backend::spawn`；`instance.rs`；`native_export.rs`；`native_drop.rs`；`updates.rs`；`migration/backup.rs`；`diagnostics.rs`；`notifications/*`；`window_state.rs`；`profile.rs` | Rust 内联单测（约 210 个；2 ignored）；Desktop CI nextest；打包 smoke 部分手动 |
| `apps/desktop/frontend/src/` | Desktop React 入口与原生适配 | `main.tsx`；`platform.ts`；`runtime.ts`；`transport.ts`；`i18n.ts`；`credentials.ts`；`diagnostics.ts`；`notifications.ts`；`nativeExport.ts`；`nativeDrop.ts`；`providerConsole.ts` | `apps/desktop/frontend/tests/` 36 个 spec（mock Tauri/HTTP/WS）+ typecheck/build |
| `apps/web/src/` | Web React 入口与浏览器平台适配 | `main.tsx`；`platform.ts`（fetch/WS/localStorage token/下载/drop/mock 平台） | 56 个 Playwright spec（`apps/web/tests/`；mock API/WS） |
| `packages/ui/src/` | 共享 React 页面/组件/路由/Query/WS/i18n/样式 | `App.tsx`；`routes/manifest.tsx`；`platform/{contracts,runtime}.ts`；`api/client.ts`；`lib/{http,ws,projectQuery}.ts`；`features/*` | 9 个 `packages/ui/tests/*.test.*` 边界/静态测试 + 通过两端 E2E |
| `packages/shared-schema/src/` | 生成 TS 类型与 IPC 错误码 | `api.d.ts`（53 path）、`desktop.d.ts`（11 path）、`ipc-errors.ts` | `pnpm check:schema`；`test_offline_schema.py` 等 |
| `scripts/` | 契约/开发/发布/样式工具 | `contract/schema.mjs`；`dev/{desktop.mjs,desktop_sidecar.py}`；`release/{release_version,package_release,desktop_updates,update_changelog}.py`；`style/tokens.mjs` | 被 CI/各包测试引用；部分脚本单测 `test_release_packaging.py` 等 |
| `deploy/`, `docker/` | Web Compose 部署与镜像 | `deploy/docker-compose.yml`（api/worker/export-worker/postgres/redis/web）；`docker/Dockerfile.*`、`nginx.conf` | Web 集成/构建验证（本阶段未运行） |
| `docs/` | 用户/开发/SDK 文档与 VitePress 站 | `docs/development/*`（架构/流水线/web/desktop/frontend/发布等权威契约）；`docs/zh` 镜像 | `pnpm docs:build`、`docs/.vitepress/docs.test.mjs` |
| `maintenance/` | **本项目唯一维护资料根**（本阶段新建） | `README.md`、`knowledge/*`、`audit/*`、`planning/*`、`reports/stage*`、`research/*` | 链接/证据索引由 `reports/stage3/VALIDATION_REPORT.md` 检查 |

---

## 2. `packages/core/wenyi_core/` 模块地图

### 2.1 顶层模块

| 文件 | 职责/关键符号 | 备注/风险 |
| --- | --- | --- |
| `__init__.py` | 公开 SDK 名称登记与懒加载（`__getattr__` 风格）；避免导入即加载解析器 | 新增公开名称需同步 SDK 文档/测试 |
| `engine.py:Engine`（约 360 行） | 无需 pipeline 的 SDK 外观：模型、语言、提示词与各任务方法 | 与 `pipeline/workflow.py:BookWorkflow` 区分；不拥有运行目录状态 |
| `project.py:Project`（约 543 行） | SDK 独立 SQLite 持久化步骤/续跑；不依赖 `pipeline/` 或 `storage` | `Project` 不是书状态；接口/数据格式独立 |
| `config.py:Config` 等（约 504 行） | 全局/流水线/段/输出/语言/路径配置模型；默认 YAML；语言策略缓存/冻结/覆盖；`language_policy(phase)`、`freeze_language_policies`、`language_policy_revision` | 约 35 个 Pipeline 字段；双默认值（`config.py` vs 根 `config.yaml`）；过期注释（`max_tokens_per_segment=0`） |
| `pipeline/` | 内置整书工作流（薄 façade + 阶段服务） | 见 §2.2 |
| `formats/` | 格式读写、组装、标注/样式、PDF 桥、EPUB 原生 Python 适配 | 见 §2.3；约 613 行死旧模块见 §2.3 末尾 |
| `steps/` | 公开模型步骤与私有 agents | 见 §2.4 |
| `text/` | 引擎数据契约与纯文本算法 | `units.py:Unit`、`richtext.py:RichText`、`markers.py`、`editor.py:Editor/Edits`、`tokens.py`、`ruby.py`、`alignment/*` |
| `models/` | 纯数据模型 | `document.py:Segment/Chapter/Document`、`glossary.py:GlossaryTerm`、`contexts.py`（注释元数据兼容别名）、`agent_tools.py`、`errors.py` |
| `llm/` | Provider 抽象、配置/路由/限流/重试/用量/解析 | 见 `../providers/PROVIDER_LAYER.md` 与 `TRANSLATION_PIPELINE.md` |
| `i18n/` | 语言规则、提示词模板、策略计划与解析、资源加载 | `prompts.py`、`resources.py`、`languages.py`、`genres.py`、`policy/{models,resolver,overrides,registry,tasks}.py`、`data/**`（69 个资源文件） |
| `glossary/` | 术语库/笔记/渲染/冲突/导出入 | 见 `../translation/TERMINOLOGY_SYSTEM.md` |
| `review/` | Review 纯模型/证据/会话/存储/冲突/展示 | `models.py`、`session.py`、`evidence.py`（`BookEvidenceIndex`）、`run_store.py:ReviewRunStore`、`conflicts.py`、`contracts.py`、`autofix_models.py`、`presentation.py` |
| `storage/` | 存储协议与 File/SQLite 适配、run store、锁、发布日志、工作区存储 | 见 `../data-model/DATA_MODEL.md`、`../components/BACKEND_COMPONENTS.md`；`protocol.py` 仍是宽协议 |
| `editing/` | 内容寻址编辑工作区、发布/恢复、独立 EPUB 编辑 API | `workspace.py:Workspaces`、`book.py:BookWorkspace`、`snapshot.py:Book`、`operations.py`、`publication.py`、`source.py:SourceRevisions`、`epub.py:Epub`、`models.py`、`review.py`、`execution.py`；`book.py:38` 唯一导入 pipeline 定位函数 |
| `config_rebuild.py` | 已保存配置重建（Core 侧纯校验/恢复） | 平台 adapter 负责备份/事务 |
| `files/` | 文件/路径/原子写/导出发布/来源哈希 | `atomic_write.py`、`publish.py:publish_target`、`export_paths.py:NumberedOutput`、`source_hash.py`、`io_path.py` 等 |
| `concurrency.py`、`events.py`、`errors.py`、`timing.py` | 公共并发原语（`parallel`）、事件/进度类型、异常、计时 | `Orchestrator` 不直接拥有线程池；并发在各领域服务/Pipeline 步骤 |

### 2.2 `pipeline/`（39 文件 / 约 7,018 行）

| 子目录/文件 | 关键职责与符号 |
| --- | --- |
| `orchestrator.py:Orchestrator` | 薄 façade：组装 `PipelineRuntime` + 6 个服务；`prepare/prepare_for_translation/run/run_review/run_assemble/run_steps/run_all`；锁范围、事件、返回结构；`run_steps` 阶段间存在锁重获窗口（TD-10） |
| `workflow.py:BookWorkflow` | 公开整书 SDK 工作流外观；每次调用构造配置深拷贝 + 新 `Orchestrator`；`run/translate/review/export` |
| `customization.py:BookCustomization` | 按书定制 step 子类/语言/提示词等 |
| `prepare/` | `preparation.py:PreparationService`（prepare/激活/初始化/理解）；`input_preparation.py`（解析/缓存/源身份/定位）；`book_understanding.py`（章节 digest、synopsis、style 缓存、并发预扫）；`selection.py`（跳段选择） |
| `run/` | `runtime.py:PipelineRuntime`（LLM client/步骤/语言/事件/来源哈希）；`runtime_usage.py:UsageCoordinator`；`language_policies.py`（策略持久化/checkpoint/刷新）；`selection.py` |
| `translate/` | `translation.py:TranslationService`（章/批调度、保存、对齐、术语抽取、标题收尾）；`translation_batch.py`（`BatchPlan`/`TranslationBatchExecutor`/`resume_batches`）；`precision.py`（三稿草稿/综合绑定/发布/恢复）；`precision_records.py`；`glossary_notes.py`（术语笔记 worker 状态机）；`title_translation.py`（标题/目录翻译计划与批处理）；`lookahead.py`；`babeldoc_context.py` |
| `annotate/` | `annotations.py:AnnotationService`（注释/对象/placement 对齐与 fallback 修复）；`docx_styles.py:DocxStyleService`（DOCX 样式范围对齐） |
| `review/` | `review_workflow.py:ReviewService`（会话打开/复用/轮次循环/结束）；`review_rounds.py:ReviewRoundService`（块扫描、冲突仲裁、修复补丁）；`review_chunks.py:ReviewChunkService`（并发 chunk/自适应拆分/缓存）；`review_checkpoint.py`；`review_results.py`（最终 issues/changes 生成；缺直接测试引用） |
| `autofix/` | `review_autofix.py:ReviewAutofixService`（恢复/计划/发布）；`autofix_candidates.py:AutofixCandidateService`；`autofix_plan.py`；`autofix_verification.py:AutofixVerification`；`autofix_publish.py:AutofixPublisher`（索引先行、hash 校验、正式 target 发布） |
| `finalize/` | `finalization.py:AssemblyService`（`assemble_snapshot/assemble_live`、导出计划/部分失败聚合） |
| `customization.py` | 管线定制（未在其它文档展开） |

### 2.3 `formats/`（56 文件 / 约 9,252 行）+ `packages/core/rust/`

| 子目录/文件 | 关键职责/符号 | 关键点 |
| --- | --- | --- |
| `documents.py` | SDK 桥接：`read`、`write`、`load_document`、`paragraph_units`、`saved_translation`、`_fill` 等；Unit↔Segment 映射 | Unit 契约桥；与 pipeline 的 `documents.paragraph_units` 兼容导入；`_fill` 逐段校验源匹配；空 target 语义问题见 TD-17 |
| `book_export.py:BookExport` | 保存书籍状态导出入口；解析 `PolicyPlan`/export plan；调用 `assemble` | `export_plan` 在 `assemble/policy.py` |
| `ingest/segmenter.py:load_document` | 扩展名分发（epub/txt/md/fb2/html/pdf/docx）；处理 BabelDOC 不拆段；`split_long_segments` | 唯一允许的 pipeline→format 兼容入口之一（`PIPELINE_FORMAT_IMPORTS`） |
| `ingest/` | `epub_reader.py`、`html_reader.py`、`text_reader.py`、`fb2_reader.py`、`docx_reader.py`、`pdf_reader.py`（MinerU 缓存/恢复）、`pdf_babeldoc.py`（BabelDOC 映射/缓存）、`mineru_api.py`、`mineru_epub.py`、`encoding.py`、`epub_{contexts,toc,package}.py` | `epub_contexts.py`/`epub_toc.py` 无生产引用（死代码）；`html_reader` 原生 canonical 快速路径 + BeautifulSoup compat；PDF 双后端 |
| `assemble/writer.py:assemble` | 6 种输出分发（EPUB/HTML/DOCX/TXT-MD/PDF）；默认格式规则；`writer_common.py`（`_seg_text`、`_merged_paragraphs`、`ordered_pair`、双语判断） | `_seg_text` 对空白 target 回退源文（TD-17）；`assemble/policy.py`、`export_view.py`（快照视图/占位对象解析） |
| `assemble/` | `epub_writer.py`、`epub_native.py`、`epub_package.py`、`html_writer.py`、`html_source.py`、`html_renderer.py`、`html_inline.py`、`html_bilingual.py`、`html_resources.py`、`docx_writer.py`、`text_writer.py`、`pdf_writer.py`、`pdf_links.py`、`about.py`、`epub_navigation.py`、`epub_presentation.py` | `epub_navigation.py`/`epub_presentation.py` 为无生产引用死模块；`epub_package.write_epub` 仍用于生成 EPUB；`docx_writer` 媒体后处理为字面 XML 依赖（TD-08）；`pdf_writer` pypdf fallback |
| `markup/` | `segments.py`（`_segment_content` 等）、`annotations.py`、`html.py`、`anchors.py`、`placements.py:PlacementRecord`、`docx_styles.py`、`contracts.py`、`epub_dom.py`、`_epub_native.pyi` | 共享标记/注释/放置/样式契约；`PlacementRecord` 只经 pipeline 兼容导入之一；手写 `.pyi` 与原生契约 |
| `pdf_bridge/` | `client.py:BabeldocBridgeClient`、`connection.py:use_bridge_connection`、`settings.py:PdfBridge` | AGPL 隔离：只 HTTP；重试/能力头/会话丢失处理；`client.py:135-332` |
| `edit/` | `epub.py`（inspect/patch/render/compare/validate 的 Python 包装）、`verification.py` | 独立 EPUB 编辑底层；依赖 `_epub_native` 与 `_epub_native.pyi` |
| `packages/core/rust/src/` | `lib.rs` PyO3 入口；`epub/*`、`docx/*`、`html/*`、`pdf/*`、`text.rs`、`fb2.rs`、`alignment.rs`、`epub/edit/*` | 全局 `ADMISSION: Mutex`（`epub/workers.rs`）；严格解析/decline 到 Python/pypdf；最大 `epub/export.rs` 1,429 行；`docx_writer` 媒体 XML 后处理（TD-08） |

### 2.4 `steps/`（28 文件 / 约 5,035 行）

| 文件/组 | 关键符号/职责 |
| --- | --- |
| `steps/base.py` | `ModelStep`：agent/template/contract/customization/from_config/prompt override/readings；`raise_request_errors=True` 仅直接构造时设置（影响 TD-02） |
| `translator.py`、`polisher.py`、`reviewer.py`、`analyst.py`、`terms.py`、`precision.py`、`aligner.py` | 公开步骤类（`Translator`、`Polisher`、`Reviewer`、`Reviser`、`EvidenceReviewer`、`Analyst`、`TermExtractor`、`PrecisionTranslator`、`Aligner` 等） |
| `steps/agents/`（私有） | `base.py:Agent`（`_ask_json/_ask_text/raise_request_errors`）、`translator.py`、`polisher.py`、`reviewer.py`、`review_loop.py`、`review_actions.py`、`review_fixer.py`、`review_arbiter.py`、`analyzer.py`、`synopsis.py`、`glossary_extractor.py`、`glossary_note.py`、`note_tools.py`、`precision.py`、`annotation_aligner.py`、`title_translator.py`、`prompts.py` | 仅公开步骤可导入；禁止依赖 pipeline/run_store/evidence 具体存储（边界测试）；agent 却直接导入 `Storage`（`glossary_extractor.py`，已知偏差） |

### 2.5 其它 Core 子包速查

| 子包 | 关键文件/符号 | 备注 |
| --- | --- | --- |
| `llm/` | 见 `../providers/PROVIDER_LAYER.md`；核心 `base.py:LLMClient`、`transport.py:ProviderAdapter`、`configuration.py:LLMConfig`、`operations.py:OPERATIONS`、`registry.py:PROVIDERS`、`routing.py:resolve_routes`、`router.py:RoutedLLMClient`、`retrying.py`、`limits.py:RequestLimits`、`usage.py`、`json_parser.py`、`providers/*` | 新供应商通常改 `providers/` + `registry.py` + `configuration.py`/operations 校验；注意 `configuration`/`routing` 局部导入环 |
| `i18n/` | `resources.py`（importlib.resources + lru_cache）、`prompts.py:template/render`、`languages.py`、`genres.py`、`policy/{models,resolver,overrides,registry,tasks}.py`、`data/**` | `data/tasks/*` 32 模板；`data/languages/*` 17；`catalog/iso639.json`；`policy.PolicyPlan` 缓存身份；硬编码 `"ja"`/`"full"` 在 pipeline 中（TD-25） |
| `glossary/` | `store.py:GlossaryStore`（约 512 行）、`notes.py:NoteJournal`、`rendering.py`、`resolver.py`、`anki.py` | 详见 `../translation/TERMINOLOGY_SYSTEM.md` |
| `review/` | `models.py`（issue key/稳定 id/整数索引）、`session.py:ReviewSessionState/ReviewPolicy`、`evidence.py:BookEvidenceIndex`、`run_store.py:ReviewRunStore`、`conflicts.py`（归一化/冲突分组/仲裁合并）、`contracts.py`、`autofix_models.py`、`presentation.py` | `ReviewRunStore` 路径耦合/锁实例级（TD-12/26） |
| `storage/` | `protocol.py:Storage/ArtifactStorage`；`file.py:FileStorage`；`sqlite.py:SqliteStorage`；`run_store.py:RunStore`；`artifacts.py:FileArtifacts`；`locks.py`；`chapter_publication.py`；`precision_archive.py`；`precision_drafts.py`；`sqlite_reading.py`/`sqlite_reader_index.py`；`workspace.py`；`artifact_keys.py`；`file_migrations.py`；`chapter_reading.py`；`language_policies.py`；`names.py`；`jsonl.py`；`artifacts.py` | 宽协议约 50 方法；路径属性（`run_dir/source_dir/reviews_dir`）已知缺口；详见数据模型文档 |
| `editing/` | 见 §2.1 与 `../data-model/DATA_FLOW.md` | 版本化工作区 + 独立 EPUB 编辑 |
| `models/`、`text/` | 见 §2.1 | `Unit`/`RichText`/`Marker`/`Editor` 是跨格式核心契约 |

---

## 3. Backend / API / Desktop backend 模块地图

### 3.1 `packages/backend/wenyi_backend/`（约 57 文件 / 4,831 行）

| 范围 | 文件/符号 | 职责与备注 |
| --- | --- | --- |
| 应用装配/上下文 | `application.py:create_app`；`context.py:BackendContext/current_context/ContextMiddleware`；`request_context.py`；`errors.py`（`ApiError` + legacy `HTTPException` 双信封）；`security.py` | FastAPI 例外处理/CORS/TokenMiddleware（仅配置 token 时）/上下文中件；平台通过显式上下文注入；ambient `current_context` 残留见 TD-36 |
| 路由 `routers/` | `projects.py`、`chapters.py`、`glossary.py`、`review.py`、`export.py`、`configuration.py`、`settings.py`、`events.py`、`health.py`、`metrics.py`、`style.py`、`ws.py`、`dependencies.py`、`strategies.py` | 项目创建/上传/任务/暂停恢复/删除；章节标题/分段编辑/刷新/审校运行/审校结果；术语 CRUD/冲突/导入；配置/全局设置/模型检查；导出；事件；样式/分析/摘要；WS 进度（首帧 token） |
| 应用服务/端口 | `job_service.py:start_job`；`project_service.py:project_write`；`export_plan.py`；`export_response.py`；`config_rebuild.py`；`global_settings.py`；`source_view.py`；`source_upload.py`；`runtime.py`?（在 execution） | 任务准入（非阻塞项目写锁后入队，失败补偿）；导出准入；保存设置重建；只读源预览；上传字段等 |
| 执行 `execution/` | `contracts.py`；`bindings.py`（唯一绑定 `Orchestrator` 的位置）；`runner.py`（execute/run/finish/publish_outcome/WorkflowRunner）；`process.py`（子进程 supervisor/ready protocol stdout）；`exporting.py`（render_export/run/execute，cancel shield）；`operations.py`；`ports.py` | 工作流/导出生命周期、锁、子进程、取消、恢复；平台提供 ports |
| Workers | `workers/__init__.py`（`WorkerSettings`/`ExportWorkerSettings`/`workflow_startup`）；`workers/tasks.py`（任务入口/verify signature/绑定上下文）；`workers/recovery.py`（每 30s 扫描>2min jobs）；`workers/signing.py`（HMAC） | Arq 队列 `wenyi:workflows`/`wenyi:exports`；redis key/签名；无独立健康检查 worker |
| 其它 | `schemas.py`（请求/响应 Pydantic）、`metrics.py`、`emitters.py`、`live_statistics.py`、`telemetry.py`?（在 api）、`source_view.py`、`chapter_state.py`、`chapter_reading.py`、`review_presentation.py`、`model_registry.py`、`schema_export.py` | HTTP 契约/data schema；Prometheus 指标/WS 事件；在线统计缓存；模型注册校验 |

### 3.2 `apps/api/wenyi_api/`（约 21 文件 / 2,788 行）

| 文件 | 职责/关键符号 |
| --- | --- |
| `main.py:create_app/app` | 组装 `BackendContext`；uvicorn 入口；PoolTimeout→503；lifespan 启动 `PostgresRepository`/迁移/`rebuild_saved_settings` |
| `adapters.py` | `PostgresRepository`（projects/jobs/exports 准入与删除等）、`PostgresSettings`、`PostgresExports`、`RedisTelemetry`、`enqueue_export` 等；`remove_project` 删除非原子（TD-04） |
| `dal.py` | 参数化 SQL 数据访问（项目/任务/CAS 完成/导出行/历史等） |
| `storage_pg.py:PostgresStorage` | Storage 协议的 PostgreSQL 实现（约 868 行）：章节/术语/事件/artifacts/usage journal/locks；会话 advisory 锁跨实例重入问题（TD-11） |
| `db/{schema.sql,migrations.py,pool.py}` | 14 张表/索引；v1–v3 迁移在 `pg_advisory_xact_lock('wenyi:schema')` 下；连接池 `min=1,max=16` 默认、启动迁移、关闭清理 |
| `workers/{__init__.py,workflow_child.py,recovery.py}` | Arq worker 配置；子进程 workflow child（`migrate=False`）；恢复；worker 生命周期启动迁移/重建设置 |
| `queue.py` | 每进程缓存 `ArqRedis` 连接池（`_pools` 不关闭，TD-36）；任务签名/入队 |
| `telemetry.py`、`metrics.py`、`global_settings.py`、`config_rebuild.py`、`channel`? 其它 | Redis 遥测（PUBLISH? pubsub/polling）；Prometheus；全局设置 DB 行；配置重建 SQL 适配；`export_retention.py`（导出保留/清理 5 个历史/租约/tombstone）；`segment_history.py`（segment 修订分类/历史）；`config.py`（`Settings` 模块导入即读 env） |

### 3.3 `apps/desktop/backend/wenyi_desktop/`（约 74 文件 / 16,998 行含测试；非测试约 5,700 行）

| 文件 | 职责/关键符号 |
| --- | --- |
| `desktop.py` | 私有回环服务入口 `main`、`serve`：AF_INET 127.0.0.1:0、`LocalBoundary` Host/Origin、stdin watch/30s watchdog、`WENYI_READY` 协议、强制回环 token 要求 |
| `main.py` | `create_app`：`LocalBackend`+`CredentialStore`+`DesktopServices`、lifecycle 启动 `LocalRuntime`/插件、路由挂载、更新 admission 中间件、diagnostics 中间件；legacy 数据检测提示 |
| `local_backend.py:LocalBackend`（约 1,402 行） | catalog（projects/jobs/exports/settings/credentials refs/progress/configuration_backups）与 per-project SQLite 存储工厂；项目创建/导入/删除哨兵；任务/导出状态事务；导出发布/保留/清理/下载租约；进度落盘 |
| `local_runtime.py:LocalRuntime` | 工作空间锁、`ProgressHub`、有界导出队列（128，2 consumer）/无界 workflow tasks、子进程隔离（packaged）、暂停/取消/关停、周期恢复（>120s） |
| `local_credentials.py:CredentialStore` | 凭据 mode+不透明引用；keyring 优先级/会话回退；三阶段提交；secret reveal 接口；env 不落盘 |
| `catalog.py`、`settings.py`、`config_rebuild.py`、`paths.py`、`ownership.py`、`library_location.py`、`project_import.py`、`local_export_files.py` | 目录库格式标识/校验；`DesktopSettings`（`guard(exclusive)` 忽略 exclusive 总写事务，TD-36）；启动重建；路径；owner 租约；库路径准入；显式项目导入（哈希/预检/重命名/清理）；历史多文件 HTML→单文件转换/下载句柄 |
| `updates.py`（约 757 行） | `UpdateGuard`/中间件、`prepare`/`backup_plan`/`cancel`、升级恢复/校验阶段、`prune_backups`；与 Rust backup 契约（TD-07/TD-15? 见 TD-07） |
| `babeldoc_plugin.py`（约 494 行）+ `plugin_packages.py` | BabelDOC 插件 manifest 下载/校验/解压/安装/启动/健康检查/更新回滚；上游仓库、未签名清单供应链（TD-05） |
| `routers/{credentials,external_credentials,babeldoc_plugin,desktop_export,project_import,library_location}.py` | Desktop 专属 HTTP 路由（其中部分 `include_in_schema=False` → 契约缺口 TD-29）；secret reveal 路由（TD-27） |
| `diagnostics.py`、`notices.py`、`workflow_child.py`、`schema_export.py` | 诊断报告；通知适配；子进程入口；Desktop 专属 OpenAPI schema app |
| `tests/`（39 文件/约 9,600+ 行） | catalog/backend/runtime/credentials/updates/plugins/import 等测试（未运行） |

---

## 4. CLI / 前端 / 共享契约模块地图

### 4.1 `packages/cli/wenyi_cli/`（20 文件 / 约 1,906 行）

- `main.py`（入口）、`cli.py`（约 32 行装配）、`commands/`（`bootstrap.py`、`workflows.py`（`register_workflows_commands` 426 行，最长函数）、`inspection.py`、`glossary.py`、`progress.py`、`validation.py`、`run_report.py`、`machine_output.py`、`presentation.py`、`context.py`、`error_pointer.py`、`logging_config.py`）、`model_commands.py`、`env_file.py`。
- 职责：Typer 命令注册、`--out`/格式/章节选项、`.env` 读取（仅补缺）、进度输出、人类/机器可读展示；配置/翻译/审校/导出/解析命令编排。测试：`packages/cli/tests/`（未运行）。

### 4.2 `packages/ui/src/`（114 文件 / 约 13,634 行）

| 范围 | 关键文件/职责 |
| --- | --- |
| 应用壳/路由 | `App.tsx`（ErrorBoundary → DesktopOnly → Workspace → Routes + warmPages）、`components/layout/{AppLayout,Navigation}.tsx`、`routes/{manifest.tsx,RouteGate,LazyBoundary,DesktopOnly,AppErrorBoundary,warmup}.ts` |
| 平台服务/API | `platform/contracts.ts:PlatformServices`（Transport/Progress/Activity/Preferences/可选能力组）、`platform/runtime.ts`（单例 `configurePlatform`/`platform()`）、`api/client.ts`（52 方法）、`api/types.ts`（`Output<Name>` 别名）、`lib/http.ts`（超时、ApiError、JSON 解码）、`lib/error-codes.ts`、`lib/websocket`（`lib/ws.ts:useProjectProgress`）、`lib/projectQuery.ts`、`lib/toast.ts` |
| 状态/样式/i18n | React Query（页面内 inline query keys）；本地 state/URL params；`i18n/{catalog,index,labels,status,DocumentLanguage}.tsx`（en/zh-CN）；`theme.ts`；`index.css`/Tailwind preset；`components/ui/*`（Radix/Tailwind 控件） |
| 功能域 `features/` | `project-create/CreateProject.tsx`（452 行；创建+恢复轮询+源生命周期+PDF 设置）；`dashboard`；`contents`（目录/章节列表/编辑）；`proofreading`（`ProofreadingPage`、虚拟化 `VirtualChapter`、`ParagraphEditor`、修订历史、精准草稿、layout hooks）；`review`（ReviewPage/Issues/ItemDetails/ReviewActivity/reviewData）；`glossary`（GlossaryPage/ConflictList/TermTable/dialogs/import/export）；`progress`（ProgressPage/WorkflowPanel/Accounting/RunTimeChart/UsageChart/useLiveTiming/workflowPhases）；`export`；`events`（EventsPage）；`style`（StylePage）；`settings`（SettingsPage/GlobalConfiguration/ConfigurationEditor/ProviderSettings/ProviderDialog/ModelSelection/WorkflowSettings/...）；`project-create/SourceFilePicker/SourcePreview` |

### 4.3 `apps/web/src/` 与 `apps/desktop/frontend/src/`

- Web：`main.tsx`（React Query/Router 初始化 + `@wenyi/ui/app`）、`platform.ts`（fetch `/api`、Bearer token `localStorage("wenyi_token")`、WS、下载锚点、HTML5 drop、`VITE_MOCK_PLATFORM` 开发 mock）、`sandbox-main.tsx`。
- Desktop 前端：`main.tsx`（平台配置 + diagnostics/context menu + runtime bootstrap + notifications prompt）、`platform.ts`（loopback 传输/WS、原生 drop/save/library/diagnostics/updates/plugins/credentials/mineru）、`runtime.ts`、`transport.ts`、`activity.ts`（前后台 reconcile）、`i18n.ts`（351 行独立字典）、`nativeExport.ts`、`nativeDrop.ts`、`credentials.ts`、`mineruCredentials.ts`、`diagnostics.ts`、`notifications.ts`、`providerConsole.ts`、`settings` 相关 (`ProviderConnections.tsx` 335 行、`DesktopUpdates.tsx`、`BabeldocPlugin.tsx`、`DesktopDiagnostics.tsx`、`Hint...`/`InterfaceZoomSettings.tsx`、`ReleaseNotes.tsx`、`TransferStatus.tsx`、`DesktopCredential.tsx`、`MinerUCredential.tsx`)。

### 4.4 `packages/shared-schema/src/`

- `api.d.ts`（约 3,988 行生成物，53 path）、`desktop.d.ts`（约 730 行，11 path；更新/插件路由被隐藏未纳入）、`index.ts`（re-export）、`ipc-errors.ts`（与 Rust `ipc_error.rs` 对齐的错误码列表）。生成脚本：`scripts/contract/schema.mjs`、`scripts/contract/export_openapi.py`、`export_desktop_openapi.py`、`openapi_snapshot.py`。CI `pnpm check:schema` 做字节对比。

---

## 5. 测试/文档/脚本与维护目录地图

| 路径 | 内容 |
| --- | --- |
| `packages/core/tests/` | 175 文件，按领域涵盖 engine/llm/i18n/glossary/review/orchestrator/precision/config/storage/format/editing/architecture 边界/packaging 等 |
| `packages/backend/tests/`、`apps/api/tests/`、`apps/desktop/backend/tests/`、`packages/cli/tests/` | 共享 backend 契约/路由/schema；API PG/Redis 集成与路由；Desktop catalog/runtime/credentials/updates/plugins；CLI 命令与输出 |
| `apps/web/tests/`、`apps/desktop/frontend/tests/`、`packages/ui/tests/` | 56 Web spec / 36 Desktop spec（Playwright，mock API/WS）；共享 UI 边界/公共导出/路由/样式/性能测试（9 个 `.test.mjs` 等） |
| `docs/development/` | 现有权威开发文档：`architecture.md`、`pipeline.md`、`web.md`、`desktop.md`、`frontend.md`、`design-tokens.md`、`releasing.md`、`publishing.md`、`versioned-workspaces.md`、`index.md` |
| `scripts/contract/`、`scripts/dev/`、`scripts/release/`、`scripts/style/` | 契约类型生成；桌面开发/构建/sidecar/PE/安装冒烟；版本/打包/更新/changelog/wheel 资源检查；设计 token 生成 |
| `maintenance/` | 本项目维护知识库；索引见 `../../reports/stage3/DOCUMENTATION_INDEX.md` |

---

## 6. 按任务快速定位（修改前先读）

| 任务 | 首选模块/文件 | 必读知识/规则 |
| --- | --- | --- |
| 改输入格式解析 | `formats/ingest/segmenter.py` + 对应 reader + `rust/src/<format>/ingest` | `../translation/TRANSLATION_PIPELINE.md`、`../data-model/DATA_MODEL.md`、`../../reports/stage2/architecture-audit.md` §B.10 |
| 改翻译批次/Prompt/上下文 | `pipeline/translate/*`、`steps/agents/translator.py`、`steps/agents/prompts.py`、`i18n/policy/*`、`i18n/data/tasks/*`、`config.py` | `../translation/TRANSLATION_PIPELINE.md`、`TRANSLATION_PRINCIPLES.md`、`../providers/PROVIDER_LAYER.md`、`docs/development/architecture.md`、`AGENTS.md`（提示词字节/缓存身份约束） |
| 改 LLM 路由/限额/重试/usage | `llm/*`、`pipeline/run/runtime_usage.py` | `../providers/PROVIDER_LAYER.md`、`TD-03`、`docs/development/pipeline.md` |
| 改术语/笔记/上下文 | `glossary/*`、`steps/agents/glossary_extractor.py`、`glossary_notes.py`、`models/contexts.py`、`pipeline/translate/*` | `../translation/TERMINOLOGY_SYSTEM.md`、`KNOWLEDGE_CONTEXT.md`、`TD-02/25` |
| 改 Review/Autofix | `pipeline/review/*`、`pipeline/autofix/*`、`review/*`、`steps/agents/review_*.py`、`review_loop.py` | `../translation/REVIEW_PIPELINE.md`、`QUALITY_CONTROL.md`、`../data-model/STATE_MACHINE.md`、`TD-26/22/30` |
| 改导出/HTML/EPUB/DOCX/PDF | `formats/assemble/*`、`formats/documents.py`、`formats/markup/*`、`rust/src/{epub,docx,html,pdf}` | `../data-model/DATA_FLOW.md`、`../components/EXTERNAL_INTEGRATIONS.md`、`TD-08/16/17/18/20` |
| 改存储/DB/锁/迁移 | `storage/*`、`apps/api/wenyi_api/{db,storage_pg,dal,adapters,export_retention}.py`、`wenyi_desktop/{local_backend,local_runtime}.py` | `../data-model/*`、`../components/BACKEND_COMPONENTS.md`、`TASK_SCHEDULING.md`、`audit/STABILITY_REVIEW.md`、`TD-04/11/12/15` |
| 改 Web/API/Worker | `wenyi_backend/{routers,execution,workers,job_service,...}`、`apps/api/wenyi_api/*` | `../components/BACKEND_COMPONENTS.md`、`TASK_SCHEDULING.md`、`engineering/DEVELOPMENT_AND_DEPLOYMENT.md`、`TD-01/04/14/36` |
| 改 Desktop 宿主/IPC/打包/更新/插件 | `apps/desktop/src/*`、`apps/desktop/backend/wenyi_desktop/*`、`apps/desktop/frontend/src/*` | `../components/DESKTOP_COMPONENTS.md`、`../frontend/FRONTEND_ARCHITECTURE.md`、`audit/SECURITY_REVIEW.md`、`TD-05/07/27/29/33` |
| 改前端页面/状态/WS/缓存 | `packages/ui/src/*`、`apps/{web,desktop/frontend}/src/*`、`shared-schema` | `../frontend/FRONTEND_ARCHITECTURE.md`、`audit/PERFORMANCE_REVIEW.md`、`TD-31/34` |
| 改 CI/发布/构建 | `.github/workflows/*`、`scripts/*`、`justfile`、Cargo/pyproject/package manifests | `../engineering/TESTING_AND_CI.md`、`../engineering/DEVELOPMENT_AND_DEPLOYMENT.md`、`TD-32/33` |
| 做清理/裁剪/重构/扩展规划 | TD 台账 + planning 目录 | `planning/refactoring/REFACTORING_TRACKER.md`、`planning/{removal,feature}-proposals/*`、`reports/stage2/refactoring-roadmap.md` |

---

## 7. 事实 / 推断 / 未知

**事实（VERIFIED，静态源码/配置读取）**：上述目录、文件、入口类/函数名与主要职责均来自当前基线源码/manifest/测试目录；边界规则来自 `test_architecture_boundaries.py`、`test_backend_boundaries.py` 等；规模统计来自文件/AST 计数。

**推断（INFERRED，未运行）**：“改某模块会影响谁”的影响面基于调用关系、共享持久化/缓存键、跨语言 JSON/事件协议与测试定位；运行时耦合强度/性能影响未实测。

**未知/待补**：个别边缘子目录/文件未逐行阅读（如部分 `pipeline/*` 服务、`packages/ui/src/features/*` 细枝、Rust 全量函数）；未见 `docs` 中未列出的动态插件加载（除 LLM provider/i18n policy/task/agent 注册外）。如发现遗漏，在后续审计增量补充到本文件与 `reports/stage3/INVESTIGATION_GAPS.md`。
