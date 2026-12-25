# 后端组件（Web API/Worker、共享后端、Desktop 本地后端与 CLI）

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

本文描述 `packages/backend/wenyi_backend`（共享应用与领域服务）、`apps/api/wenyi_api`（Web API/Worker 适配）、`apps/desktop/backend/wenyi_desktop`（Desktop 本地后端）以及与之相关的 `wenyi_core.storage` / `packages/cli`。文中“事实”均来自源码静态阅读；“推断”未经运行验证。Tauri/Rust 宿主与前端的完整说明见 `DESKTOP_COMPONENTS.md`、`FRONTEND_ARCHITECTURE.md` 与 `SECURITY_REVIEW.md`。

## 1. 进程拓扑与总体分层

| 进程/入口 | 位置 | 职责 | 证据 |
| --- | --- | --- | --- |
| Web API `uvicorn wenyi_api.main:app` | `apps/api/wenyi_api/main.py:1-57` | 组装 `BackendContext`、FastAPI lifespan 启动 `PostgresRepository`（建池、迁移、重建设置） | `VERIFIED` |
| Workflow worker `arq wenyi_api.workers.WorkerSettings` | `apps/api/wenyi_api/workers/__init__.py:81-94` | 队列 `wenyi:workflows`，`max_jobs=1`，`job_timeout=86400`，`max_tries=1`；每个任务再派生独立子进程 `workflow_child` | `VERIFIED` |
| Export worker `arq ...ExportWorkerSettings` | 同上 `:97-105` | 队列 `wenyi:exports`，`max_jobs=2`，`job_timeout=3600`，`max_tries=1` | `VERIFIED` |
| Web workflow 子进程 `python -m wenyi_api.workers.workflow_child` | `apps/api/wenyi_api/workers/workflow_child.py`；`workers/__init__.py:49-67` | 自带 `PostgresRepository(migrate=False)`，`preclaimed=True` 执行单个 workflow | `VERIFIED` |
| Desktop sidecar（`wenyi-engine` 打包/`python -m wenyi_desktop`） | `apps/desktop/backend/wenyi_desktop/desktop.py:167-244,247-334` | 绑定 `127.0.0.1:0`，`LocalBoundary` 校验 Host/Origin，stdout 私有就绪协议 | `VERIFIED` |
| Desktop workflow 子进程 `--workflow-child` | `desktop.py:248-254`；`workflow_child.py:56-149` | 通过私有 stdin 管道接收请求、会话凭据快照；以 `preclaimed=True` 运行 | `VERIFIED` |
| CLI `wenyi` | `packages/cli/wenyi_cli/main.py`、`cli.py`、`commands/`、`model_commands.py` | 本地文件/SQLite 存储、Typer 命令、工作流命令；不依赖 HTTP/backend | `VERIFIED`（结构） |

分层事实：`wenyi_backend` 不导入 `wenyi_api`/`wenyi_desktop`/psycopg/redis/arq/keyring；平台通过 `BackendContext`（`context.py:133-177`）和显式端口注入（`VERIFIED`，并有 `packages/backend/tests/test_backend_boundaries.py` 约束）。`wenyi_core` 不依赖 CLI/HTTP/backend，但包含 SQLite 存储实现（`wenyi_core/storage/sqlite.py`），供 Desktop 与测试使用（`VERIFIED`）。

## 2. 共享 HTTP 应用装配与横切关注点

- **入口与装配**：`wenyi_backend.application.create_app(context, lifespan=None, origins=None, handle_errors=True)`（`packages/backend/wenyi_backend/application.py:36-102`）建立 `FastAPI`，保存 `app.state.backend=context`，注册异常处理器，按配置添加 token 中间件、CORS、`ContextMiddleware`，最后添加最外层 `RequestContextMiddleware`，然后 include 13 个 router 模块（`VERIFIED`）。Web 的 `wenyi_api.main.create_app`（`apps/api/wenyi_api/main.py:32-54`）注入 PostgreSQL 上下文、lifespan 与 `PoolTimeout -> 503`（带 `Retry-After: 5`）；Desktop 的 `wenyi_desktop.main.create_app`（`main.py:341-445`）追加 7 个 Desktop router 与更新/诊断中间件（`VERIFIED`）。
- **依赖注入/上下文**：`BackendContext` 冻结 dataclass（`context.py:133-177`）持有 `repository`、`settings_store`、`exports`、`telemetry`、`storage_for`、`read_storage_for`、`build_client`、`enqueue`、`data_dir`、`project_dir`、`health`、`update_term`、`remove_project`、`api_token`、`new_project_dir`、`source_paths`、`mineru_token_resolver`、`connection_credential`、`babeldoc_connection`、`run_workflow_sync`、`run_workflow_process`、`notify_workflow_pause`、`metrics`、`require_token`。`ContextMiddleware`（`context.py:199-206`）与 `use_context` 把上下文放进 `ContextVar`（`:180-196`）；每个 worker 入口（`workers/tasks.py:23-27`）和恢复循环（`workers/__init__.py:34`）自行绑定。同步服务通过 `current_context()` 或显式端口取依赖（`VERIFIED`）。
- **中间件顺序（Starlette 语义推断）**：共享栈自外向内为 `RequestContextMiddleware → ContextMiddleware → CORSMiddleware → TokenMiddleware`；Desktop 后加的 `DiagnosticsMiddleware`/`UpdateAdmissionMiddleware` 位于更外层，并被 `LocalBoundary` 包裹（`INFERRED`，依据 `add_middleware` 前置插入与 `desktop.py:197-204`、`main.py:438-445`）。
- **认证**：仅当 `api_token` 非空且 `require_token=True` 时添加 `TokenMiddleware`，对除 `/health`、`/ws/` 前缀外的全部 HTTP 路径要求 `Authorization: Bearer <token>`，用 `hmac.compare_digest` 比较字节（`application.py:53-70`）。未配置 token 时 HTTP 无鉴权（fail-open）；`/metrics` 受保护（`VERIFIED`）。WebSocket 在 `routers/ws.py:15-33` 先 accept，再在 10 秒内等待首帧 `{"token": ...}`，配置了 token 才校验，之后校验项目存在，否则 close 1008（`VERIFIED`）。
- **CORS**：`origins` 缺省 `["*"]`；Web 从 `WENYI_CORS_ORIGINS` 逗号切分（`main.py:49`）；Desktop 传显式 `ORIGINS`。`allow_credentials` 仅在无 `*` 时为真，`expose_headers=["Content-Disposition"]`（`application.py:72-82`）。CORS 位于 token 中间件之外，因此预检请求在 token 检查前被应答（`INFERRED`）。
- **错误信封**：两种形状并存——`ApiError`（继承 `HTTPException`）→ `{"code","message","request_id"?}`（`errors.py:30-73`）；其余 Starlette/FastAPI `HTTPException` → `{"detail": ...}`（`errors.py:76-83`）。`errors.__all__` 未列出部分已定义 code（`EXPORT_NOT_FOUND`、`SOURCE_NOT_READY`、`SETTINGS_CONFLICT`、`CHAPTER_NOT_FOUND`、`SEGMENT_NOT_FOUND`），但常量仍可用（`VERIFIED`）。`PoolTimeout` → 503（Web）。
- **请求关联**：`RequestContextMiddleware`（`request_context.py:35-99`）接受或生成 `x-request-id`（不校验入站值字符集/长度），所有响应带 `x-request-id`，`>=500` 另带 `x-error-id`；未处理异常记录日志、返回 `{"detail":"Internal Server Error"}` 后重新抛出（`VERIFIED`）。
- **路由组与 HTTP 方法（`VERIFIED`，来自 router 装饰器）**：

| 前缀/模块 | 方法与路径 |
| --- | --- |
| `/health`（meta） | `GET /health`（未鉴权，DB 故障仍 200 `{"status":"ok","db":"unavailable"}`，`routers/health.py:12-25`） |
| `/metrics`（meta） | `GET /metrics`（Prometheus 文本，受 token 保护，`routers/metrics.py`） |
| `/capabilities`（configuration） | `GET`；`/projects/{pid}/config` `GET/PUT`；`/config/defaults` `GET`；`/config/validate` `POST`；`/projects/{pid}/models` `GET`；`/models/check` `POST`；`/projects/{pid}/stats` `GET`；`/projects/{pid}/workflow` `GET`（`routers/configuration.py`） |
| `/projects` | `GET /projects`；`POST /projects`（multipart `project` + `file`）；`GET/DELETE /projects/{pid}`；`POST /{pid}/upload`；`GET /{pid}/preview`；`POST /{pid}/translate`、`/prepare`、`/assemble`、`/pause`、`/resume`（`routers/projects.py`） |
| `/projects/{pid}/chapters` | `GET ""`；`GET /{ci}`；`GET /{ci}/window`；`POST /{ci}/updates`；`GET /{ci}/issues`；`GET /{ci}/segments/{si}/precision-drafts`；`PUT /{ci}/title`（`routers/chapters.py`） |
| `/projects/{pid}/glossary` | `GET /terms`；`GET /terms/page`；`POST /terms/lookup`；`POST /terms`；`PUT /terms/{source}`；`DELETE /terms/{source}`；`GET /conflicts`；`POST /conflicts/{cid}/resolve`；`GET /export`（`routers/glossary.py`） |
| `/projects/{pid}/review` | `POST /run`；`GET /runs`；`GET /runs/{rid}`；`GET /{ci}`；`PUT /{ci}/segments/{seg_idx}`；`GET /{ci}/segments/{seg_idx}/history`（`routers/review.py`） |
| `/projects/{pid}`（style） | `GET/PUT /analysis`；`PUT /chapter-digests/{ci}`（`routers/style.py`） |
| `/projects/{pid}/exports` | `GET ""`；`POST ""`；`GET /{export_id}/download`（`routers/export.py`） |
| `/projects/{pid}/events` | `GET ""`（`routers/events.py`） |
| `/settings` | `GET ""`、`GET /defaults`、`POST /validate`、`PUT ""`、`POST /models/ping`、`POST /models/ping/draft`、`POST /models/list`（`routers/settings.py`） |
| `/strategies` | `GET /steps`、`GET /templates`（`routers/strategies.py`） |
| `/ws/projects/{pid}/progress` | WebSocket（`routers/ws.py`） |
| Desktop `/desktop/credentials` | `GET ""`、`GET /{connection}/secret`、`PUT /{connection}`（`desktop_only` 依赖，`routers/credentials.py`） |
| Desktop `/desktop/external-credentials` | `GET/PUT /mineru`、`GET /mineru/secret`（`routers/external_credentials.py`） |
| Desktop `/desktop/projects` | `POST /import`（`routers/project_import.py`）；`/desktop/projects/{pid}/glossary/plan` `GET`、`/exports/plan` `POST`、`/exports/{id}/plan` `GET`、`/exports/{id}/content` `GET`（`routers/desktop_export.py`） |
| Desktop `/desktop/library` | `POST /admit`（`routers/library_location.py`） |
| Desktop `/desktop/updates` | `POST /prepare`、`/cancel`、`/backup-plan`（`include_in_schema=False`，`updates.py:149-170`） |
| Desktop `/desktop/plugins/babeldoc` | `GET ""`；`POST /enable`、`/check-update`、`/update`、`/cancel-update`、`/disable`（`include_in_schema=False`，`routers/babeldoc_plugin.py`） |

## 3. 核心组件清单

### 3.1 任务受理与项目写边界（`job_service.py`、`project_service.py`）

- **功能职责**：在任何 workflow 入队前持久化 job 身份并串行化项目写操作。`start_job`（`job_service.py:33-81`）在 `project_write` 非阻塞锁内检查源文件、同 kind 活动 run（有则幂等返回）、生成 `run_id`、冻结 `runtime_document` 配置快照、`admit_job` 后 `await enqueue(name, _job_id=run_id, ...)`；入队失败调用 `fail_admission` 并抛 503 `QUEUE_UNAVAILABLE`。
- **入口/输出**：路由依赖 `routers/dependencies.py` 的 `start_job`；输出 `{job_id, project_id, kind}`；任务状态映射 `parse→parsing`、`prepare→preparing`、`translation→translating`、`review→reviewing`。
- **`project_write`**（`project_service.py:39-53`）：调用 `require_project`，取 `storage_for(pid)`，`storage.lock(blocking=False)`，重读项目；项目状态在 `RUNNING_PROJECT_STATUSES` 或任意 `BlockingIOError` 时统一转为 409 `PROJECT_BUSY`（含 `remove_project` 内 export-history 锁失败，信息不精确）。
- **`effective_config`**（`:56-109`）：默认 Config + 策略模板 + 项目保存配置合并；禁止对已初始化项目改目标语言/冲突源语言；`translation_mode`/`prompt_genre`/`glossary_note_workers` 只能建项目时设定；校验通过后调用 `language_policy("translation")`。
- **风险/影响**：锁跨越 `await enqueue` 网络等待（Redis 慢时延长占锁）；`start_job`/`enqueue_export` 在 async 端点内直接执行同步 DB 调用，阻塞事件循环（`INFERRED` 影响，见 `STABILITY_REVIEW.md`）。

### 3.2 导出受理与发布（`routers/export.py`、`execution/exporting.py`、API `export_retention.py`、Desktop `local_backend.publish_export`）

- **功能职责**：创建导出记录与 job，渲染一致快照，发布成品并保留 5 条历史（`EXPORT_LIMIT`，`wenyi_backend/export_paths.py`）。
- **Web 流程**：`enqueue_export`（`routers/export.py:54-100`）用 `asyncio.to_thread(_resolve_input)` 解析格式/选项/配置快照；`exports.admit_export` 同步受理（Postgres 适配器在 export-history 事务锁内查重并建行，`adapters.py:220-248` 附近）；随后 `enqueue("run_export", ...)`；失败 `fail_export_admission`。渲染 `render_export`（`exporting.py:27-85`）写私有 `<DATA_DIR>/<pid>/exports/<export_id>/<filename>`，`assemble_lock` 内 `BookExport.write`，写后重算源哈希；`execute`（`:88-107`）持有 `export_lock(export_id)`，校验 job 为 queued，`claim_export`，`publish_export`（PG `export_retention.publish_export:62-106`：export-history 事务锁内更新 job/export、把超出 5 条的历史标为 `deleting`，提交后在 session 锁下删文件）或失败 `fail_export`。
- **Desktop 流程**：`LocalBackend.admit_export`（`local_backend.py:978`）每次新建（无 queued 查重，见审计推断）；`publish_export`（`:1311-1363`）在 `.export-history.lock` 下用目录库事务更新 job/export、标记 `deleting`，再 `_cleanup_exports`（跳过内存 `_export_leases` 引用中的文件）；`open_export`（`:1416+`）用钉住的句柄与租约，租约释放后延迟清理；旧版多文件 HTML 在下载时转为自包含 HTML（`local_export_files.py`）。
- **错误处理**：Web `admit_export` 的 `ApiError` 原样透传，其他异常→503；发布校验输出必须位于项目导出目录内；失败渲染遗留的私有目录没有清理路径（`STABILITY_REVIEW.md`）。
- **影响**：导出与翻译可并行（导出不持有项目写锁）；Web 删除项目需先拿 export-history 锁。

### 3.3 上传、源文件与读取投影（`source_upload.py`、`source_view.py`、`routers/projects.py`）

- **`save_source`**（`source_upload.py:70-116`）：扩展名白名单 `epub/fb2/txt/text/md/markdown/html/htm/pdf/docx`；上限 `MAX_SOURCE_BYTES=512 MiB`（声明大小与流式计数双检）；写到项目目录 `source-<uuid>.<ext>`，`open("xb")` 排他创建，边写边算 SHA-256，空文件 422，任何异常删除半成品；`UploadedSource.fields()` 产出 `source_path`（Web 为 `DATA_DIR` 相对路径，Desktop 由 `SourcePaths.source_reference` 生成项目内相对名）、`book_title`、`source_sha256`、`fmt`、`source_meta.original_filename`。
- **建项目**（`routers/projects.py:66-126`）：先 `new_project_dir`（Desktop 可拒绝目录），再写源，再在 `registry_guard` 事务内建行；建行失败删除源；随后 `start_job("prepare" if prepare else "parse", params={"preview": True})`，入队 503 时把项目置 `error` 并返回项目身份（可重试）。
- **替换源**（`:159-181`）：仅未初始化项目；`save_source` 后在 `storage.state_lock()` 删除 `preview.json`/`parsed_document.json`，再 `set_project_source`，最后 `start_job("parse")`；旧 `source-*` 文件不删除（孤儿，静态事实）。
- **`source_view.parsed_source`**（`source_view.py:15-24`）：用项目 `source_sha256` 读取匹配的 `parsed_document.json`，不重算整书哈希；`book_preview` 输出章节概览；`chapter_summaries` 对未初始化项目由解析文档投影、已初始化读取数据库。
- **依赖**：`wenyi_core.pipeline.prepare.input_preparation.load_parsed_document`、`wenyi_core.storage.protocol.Storage`、`routers/dependencies`。

### 3.4 设置与配置重建（`global_settings.py`、`routers/settings.py`、`api/global_settings.py`、`api/config_rebuild.py`、Desktop `settings.py`/`config_rebuild.py`、共享 `config_rebuild.py`）

- **输入输出**：YAML 文本、`default_template`、乐观 `revision`；输出 `GlobalSettings(config, default_template, revision+1)` 与含有效 YAML/routes/registered_models/editable 的响应。
- **契约**（`wenyi_backend/global_settings.py`）：`validate_settings` 校验模板名、禁止全局设置出现项目专属字段（`translation_mode`/`prompt_genre`/`glossary_note_workers`）、源目标语言不同；`registry_guard(exclusive)` 由平台实现；`save_settings` 校验 revision，调用 `project_registry_updates` 同步各项目模型改名，再写设置。
- **Web 存储**：`PostgresSettings`（`apps/api/wenyi_api/global_settings.py`）`guard(exclusive)` 分别取 `pg_advisory_xact_lock`/`_shared`（键 `wenyi:settings`）；`save` 在事务中更新 `projects.config` 与单例 `application_settings(id=1)`。
- **Desktop 存储**：`DesktopSettings`（`settings.py:15-78`）用目录库 JSON 文档；`guard(exclusive)` 忽略 `exclusive` 始终 `BEGIN IMMEDIATE`（读守卫也拿写锁）；`save` 在单一写事务内校验 revision、同步项目配置、保存设置并 `credentials.reconcile`，事务后再 `discard_detached` 删除已脱离的密钥（慢 vault I/O 不在事务内）。
- **启动重建**：Web `rebuild_saved_settings(pool, config_path)`（`config_rebuild.py:18-99`）：若 DB 无设置行且 `config.yaml` 存在则作为种子；在 `wenyi:settings` 排他 advisory 锁与 `FOR UPDATE` 下 `rebuild_settings`/`rebuild_default_template`，变化时写 `configuration_backups`、更新设置并递增 revision；随后逐项目在共享 settings 锁 + 项目行 `FOR UPDATE` 下重建 config/strategy，变化前备份。Desktop 在目录库初始化时调用对应版本（`local-backend.py:149-151`）；共享纯函数在 `wenyi_backend/config_rebuild.py`。
- **配置**：`WENYI_CONFIG`（默认 `config.yaml`）；Compose 只读挂载。**风险**：隐式破坏性重建依赖旧文档备份表；Web 每个迁移型进程启动（API 与两类 worker）都会执行重建；Desktop 读守卫拿写锁（见 `STABILITY_REVIEW.md`）。

### 3.5 执行子系统：runner / process / exporting / bindings（`execution/`）

- **`bindings.py`**：组合边界。`workflow_dependencies(context)` 组装 `ExecutionDependencies(projects, jobs, storage_for, operation, telemetry, metrics, run_sync)`，`operation` 为同步调用 `Orchestrator` 的闭包；`export_dependencies(context)` 组装 `ExportDependencies(jobs, storage_for, render, exports)`；`export_input`/`resolve_export` 解析导出请求（丢弃退役选项 `pdf_engine`/`punctuation_normalize`）。
- **`runner.py`**：`execute(request, deps, stop, preclaimed=False)`（`:140-247`）在 `storage.lock()` 内 claim（或复验 running+latest）、`recover_usage()`、进入 `LiveStatistics`、绑定 LLM 客户端事件/取消、调用 operation 并在释放写锁前把 `{"workflow_outcome": ...}` 回执写入 job.result。后台 daemon 线程每 0.25s 轮询 `projects.is_paused` 并 `client.cancel()`；`progress()` 在暂停/停止时抛 `PauseRequested(KeyboardInterrupt)`。`publish_outcome`（`:264-306`）经 `finish_catalog_job` 发布终态（优先回执），写指标、错误事件与 `state` 事件（Redis 失败被吞）。`run`（`:325-347`）用 `asyncio.shield` + `cancel` 设置 stop 后 `drain` 等待写者退出。
- **`process.py`**：`run`（`:30-155`）为隔离写者的 supervisor：先 `claim`，`create_subprocess_exec` 传 `[sys.executable, "-m", ..., workflow_child]`，stdin 发送 `{"request": asdict(request), **options}`，读取 stdout JSON 帧（`result`/`clock`/其他转给 `receive`）；并等子进程退出、暂停轮询（`dependencies.projects.is_paused` 每 0.1s 或 `pause_requested`）、stop；暂停/停止时直接 `child.kill()` 不等最终保存，再从 supervisor 调 `publish_outcome(forced=True, clocks=...)`。`run_child`（`:213-245`）启动 `watch_owner` 线程阻塞读 stdin，父进程消失即 `os._exit(1)`；`_report_clocks` 每 0.25s 上报运行中的时钟。
- **`exporting.run`**（`:122-131`）：把 `execute` 放到 `asyncio.to_thread` 并用 `shield`；收到取消时再次 `await asyncio.shield(task)`，即渲染必须完成发布才释放 worker 槽（非抢占式取消）。
- **`contracts.py`/`ports.py`/`operations.py`**：`ExecutionRequest(kind, project_id, run_id, params)`、`ExportRequest(project_id, export_id, run_id, params)`、`WorkflowKind = Literal["parse","prepare","translation","review"]`；`OperationServices` 提供 `source_for/config_for/exports_dir/projects` 等闭包。
- **异常处理**：`KeyboardInterrupt`/`RequestCancelled` → paused；`RequestStopped` → paused；`BaseException`（含 PyO3 panic）→ 记录 `pipeline_error` 事件并置 error；`finish_catalog_job` 只在 job 仍为 queued/running 时生效，不覆盖已知结果。
- **影响**：所有平台共用 runner/exporting，但 Web 与 Desktop 对 op/claim 的预声明方式不同（Web worker 内 claim；隔离模式 supervisor 先 claim）。

### 3.6 Workers、签名与恢复（`workers/signing.py`、`workers/tasks.py`、API `queue.py`、`workers/*`）

- **入队**（`apps/api/wenyi_api/queue.py:13-29`）：按 Redis URL 缓存 `ArqRedis` 池（进程级，不关闭）；`sign_task` 用 `api_token` 作 HMAC-SHA256 密钥签 `{"name","kwargs"}`（排除下划线开头键与签名字段）；`run_export` 投 `wenyi:exports`，其余投 `wenyi:workflows`；`_job_id=run_id` 用于每个 run 去重。token 为空时签名密钥为空字符串（`signing.py:34`，`VERIFIED`）。
- **消费**：`_worker_entry`（`workers/tasks.py:16-29`）先 `verify_task`，不通过抛 `ValueError`；进入 `use_context(ctx["backend"])` 与 `use_bridge_connection(babeldoc_connection)`。`_run` 若 `run_workflow_process` 已设置则委托 supervisor，否则直接 `runner.run`。`run_export` 调 `exporting.run`。
- **启动**：`startup` 建上下文、`postgres_repository(context).start()`（迁移+设置重建），并创建每 30s 的 `_recovery_loop`；`workflow_startup` 再用 `workflow_supervisor` 替换 `run_workflow_process`（子进程命令固定 `sys.executable -m wenyi_api.workers.workflow_child`，传序列化 settings）。`shutdown` 取消恢复任务并关闭连接池。
- **恢复**（`workers/recovery.py:25-93`）：查询 `updated_at < now()-2min` 且状态 queued/running（或 export job=error 且 export pending/running）的 job；非阻塞取项目或 export 的 session 锁，竞争则跳过；锁内重读并比较 `updated_at.isoformat()`；queued 时用 Arq `Job(arq_id, ..., _queue_name=...).status()` 判断是否仍在队列；导出→`fail_export` 并记 `export_interrupted`；workflow→`finish_catalog_job(..., WorkflowOutcome("interrupted","paused"))`；最后 `recover_export_cleanup` 重试导出清理。
- **配置**：`REDIS_URL`、`DATABASE_URL`、`WENYI_API_TOKEN`、`WENYI_DB_POOL_MAX_SIZE`；worker 必须能写 DB（迁移/设置重建）。

### 3.7 PostgreSQL 持久层（`apps/api/wenyi_api/dal.py`、`adapters.py`、`storage_pg.py`、`db/`）

- **`dal.py`**：25+ 个模块级 SQL 帮助函数（项目、章节摘要、job、export、设置等），SQL 为参数化 `%s`，仅列名常量（`_JOB_COLUMNS`）以 f-string 拼入（`VERIFIED`，静态检查）。`set_job_status`/`finish_workflow` 使用条件更新与行锁（`projects ... FOR UPDATE`、最新 job 复查）；`request_pause` 对 queued workflow 立即置 paused，对 running 置项目 `pausing`。
- **`adapters.py`**：`PostgresRepository` 静态转发 dal 并实现 `start/close/storage_for/remove_project/health/queued_job_count`；`PostgresExports` 实现 `claim_export/publish_export/fail_export/admit_export/fail_export_admission/list_exports/open_export`；`create_context(settings)` 组装 `BackendContext`。`remove_project`（`:97-130`）：先校验项目目录在 `DATA_DIR` 内且非符号链接；`project_write` + `export_history_session_lock`；查活动 job/export；`shutil.rmtree`；`dal.delete_project`；提交。无持久删除墓碑。
- **`storage_pg.py`**：`PostgresStorage` 实现 `BackendStorage`。项目写入锁/导出锁/assemble 锁为**专用连接**上的 PostgreSQL session advisory lock（`pg_advisory_lock`/`pg_try_advisory_lock`，键由 `blake2b("wenyi:<scope>:<pid>")` 生成，`storage_pg.py:82-142`），同实例同线程通过 `threading.local().lock_depths` 重入；`state_lock` 用 `pg_advisory_xact_lock(state)` + 池连接，嵌套调用在同连接上用 savepoint（`:144-160`）。章节 `save_chapters`（`:390-496` 附近）在状态事务中对章节/段落/修订/删除做合并；`create_export_snapshot` 用 `REPEATABLE READ READ ONLY` 事务读取 manifest+全部章节；usage 两阶段日志见 `STABILITY_REVIEW.md`。
- **`db/pool.py`**：`init_pool` 建 `ConnectionPool(min_size=1, max_size=WENYI_DB_POOL_MAX_SIZE 默认16, client_encoding=UTF8)`；迁移在 `pg_advisory_xact_lock('wenyi:schema')` 事务内执行，失败关池重抛。
- **`db/migrations.py`**：`Migration` 列表 v1 基线、v2 删除废弃列、v3 部分索引；`run_migrations` 按版本顺序执行并拒绝低于已记录最新版本的库。
- **`db/schema.sql`**：`projects` 聚合根（含 `usage`/`analysis`/`annotation_contexts` JSONB、`initialized`、source 身份）、`chapters`/`segments`/`segment_revisions`、`glossary`/`term_conflicts`、`artifacts`/`artifact_events`、`events`、`exports`、`jobs`、`application_settings`（`CHECK(id=1)`）、`configuration_backups`、`strategy_templates`；`pg_trgm`/GIN 索引；项目删除级联。
- **异常映射**：`PoolTimeout` → HTTP 503（仅 HTTP 路径）；`StorageBusyError`/`ProjectBusyError` 由服务转换为 409；缺失章节在 PG 抛 `KeyError`、SQLite/File 抛 `FileNotFoundError`（适配器漂移）。

### 3.8 Desktop 本地后端与运行时

- **进程与装配**：`desktop.main()` 校验 `WENYI_API_TOKEN`，解析 `--data-dir`、`--install-root`、`--native-startup`、`--recover-upgrade`；`NativeOwner.read(stdin)` → `profile_lock` → `serve()`。`serve()` 构建 `create_app(..., isolate_workflows=True)`，随机 loopback 端口，`LocalBoundary` 校验单一 Host（`127.0.0.1:<port>`/`localhost:<port>`）与可选 Origin（`ORIGINS` 含 tauri 与 dev 5173），WebSocket 必须带允许 Origin；就绪前执行 `finish_upgrade_startup`（否则 `WENYI_FAILED`/`UPGRADE_RECOVERY_REQUIRED`），再写 `WENYI_READY {"protocol":1,"port","pid"}`；`watch_parent` 读 stdin，`{"command":"shutdown"}` 或 EOF 触发关停，并启动 30s `os._exit(1)` 看门狗。`main.create_app` 的 lifespan 启动 `LocalRuntime`、恢复 BabelDOC 插件，关闭时依次 stop runtime（有界等待任务与导出消费者）、stop 插件、清除 session 密钥、关闭 LocalBackend（`main.py:384-412`）。[证据：`VERIFIED`]
- **目录库 `LocalBackend`**（`local_backend.py:87-151`）：`<data-root>/catalog.sqlite3`，`PRAGMA application_id=0x57594454`、`user_version=2`（`catalog.initialize/require_current` 拒绝旧格式，不迁移）。初始化 SQL 建 `projects/jobs/exports/application_settings/configuration_backups/progress`（JSON `document` 列 + 表达式索引；`desktop_credentials` 等表由 `CredentialStore` 建）。`transaction()` 每次新建连接（`timeout=5`、`foreign_keys=ON`、写用 WAL+`BEGIN IMMEDIATE`、读 `BEGIN`+`query_only`、`busy_timeout=5000`），锁忙 `OperationalError` → 409“Local workspace is busy”。`initialize=False` 的 child 只 `require_current`。注意 `executescript` 会先隐式提交，初始化脚本并非真正包在事务中（审计推断）。
- **项目存储定位**：`storage_for(pid)` 每次构造新的 `SqliteStorage`（`SqliteStorage.open` 会跑 `PRAGMA quick_check`，因此列表/读取会重复检查）；`project_dir(pid)` 从目录库记录或 `library_root` 库存解析唯一身份；`ProjectLocationUnavailable`（409）用于库不可用/重复；`PROJECT_SCHEMA_TOO_NEW` 映射 409。
- **目录库方法族**：`create_project/get_project/list_projects/delete_project`、`admit_job/fail_admission/finish_workflow/latest_*`、`admit_export/claim_export/fail_export/publish_export/open_export/list_exports/recover_export_cleanup`、`save_settings/load_settings/project_configs/save_progress/load_progress`、`recoverable_jobs`（两个 UNION：常规 queued/running 与 export job=error 且 export 未完结）。与 Postgres 适配语义由 `ports/exports.export_transition` 等部分共享，亦有大量重复实现。
- **删除**：`remove_project`（`:773-888`）三步：写 `.deleting` 哨兵 → 目录库置 `deleting=True` → 删目录 → 删行；已标记的重试跳过拿锁；`_admitted_project_directory` 校验根、归属链接与 marker。
- **`LocalRuntime`**（`local_runtime.py:199-572`）：见 `TASK_SCHEDULING.md` 第 5 节；摘要：`WorkspaceLock`（`.desktop.lock` 排他，防两个 task-owning 进程）、`ProgressHub`、有界导出队列 `maxsize=128` + 2 个消费者、每个 workflow 一个 `asyncio.Task`（无限并发）+ 独立线程或子进程、启动恢复 + 每 30s 恢复（仅 >120s）、`begin_shutdown/stop`。
- **凭据**：`CredentialStore`（`local_credentials.py`）只在目录库保存 `mode/reference/storage/revision`，密钥存 OS vault（仅接受 `keyring.backends.Windows/macOS/SecretService/kwallet`）或 session 内存；`prepare` 在事务外做慢 vault 写，失败时 `auto` 回退 session、`system` 报错；`commit_change` 在调用方事务内 CAS 旧引用；`abort`/`finish` 清理新/旧密钥；读取用 revision 稳定快照最多重试 3 次；`build_local_client` 在构造 `DesktopLLMClient` 时冻结凭据快照；workflow child 通过私有 stdin 管道拿 `session_snapshot()`，shutdown 时 `clear_session()`。MinerU 凭据表 `desktop_external_credentials`，`resolve_mineru_token` 环境变量优先。
- **更新**（`updates.py`）：`UpdateGuard` 串行化控制请求，`prepare()` 先关闸再检查插件/`inflight`/目录库活动 job/`runtime.idle`，失败回滚闸门；`UpdateAdmissionMiddleware` 对非控制写请求计数整个 ASGI 生命周期，关闭时 409，token 校验先于闸门（`desktop_only` 已先返回 401 语义）；`backup_plan()` 只返回 `catalog.sqlite3` 与各项目目录（不含数据根）。升级恢复：校验快照 MANIFEST（schema/大小写/文件集合/链接/属主/SUM）、在一次性副本上 `quick_check`、按 `prepared→quarantining→publishing` 阶段移动、启动门只接受 `prepared`、`finish_upgrade_startup` 在健康启动后才消费尝试、`recover_upgrade` 仅离线显式调用、外部库项目拒绝恢复；`prune_backups` 保留 3 份且 ≤5 GiB、经回收站删除。Rust 侧写入快照/执行安装，Python 读取校验（契约双实现，见 `STABILITY_REVIEW.md`）。
- **BabelDOC 插件**（`babeldoc_plugin.py`、`plugin_packages.py`）：独立进程桥接（默认 `http://127.0.0.1:8765`），安装在 `<data-root>/runtime/plugins/babeldoc`，`_load` 只接受 32 位 hex 安装目录；从固定 GitHub 仓库 `desktop-plugin.json` 读清单（HTTPS-only，含各平台 runtime/models 的 SHA-256/大小），按清单校验后解压（拒绝绝对路径、`..`、反斜线、冒号、尾点/空格、大小写重复、链接/特殊类型；≤100k 项且 ≤6 GiB；写普通文件）；新版解压到 `.staging-*` 后改名，旧版不自动清理。启动时生成随机 bearer token，等待 ≤180s 的 `WENYI_READY` 风格行（pid+port）并 `/health`（`trust_env=False`）；`_watch` 记录意外退出；更新流程下载新包后 `guard.prepare(allow_plugin_activity=True)` 切换并在失败时恢复旧服务。清单本身未签名（安全评审 TD-05）。
- **项目导入**（`project_import.py`）：拒绝链接/带删除标记/旧 schema；`scan_project` 只读打开 `state.sqlite3`，要求 `project.json` schema 2、manifest/preview/initializing 的 `source_sha256` 与唯一 `source-*` 原始文件哈希匹配；`_adopt_directory` 先哈希全树→`copytree` 到 `<dest>.importing`→复算哈希→rename；然后建目录库行、重写 marker、回读，全部成功后才删除用户选中的原目录；导入目标必须经 `local_backend.create_project` 路径校验。
- **库位置准入**（`library_location.py`）：`admit` 要求绝对路径、非卷根、非用户主目录、不与 workspace/runtime/已记录库根/安装目录重叠、不落在系统目录；基于路径拼写比较（`abspath`、`normcase`、前缀分量），**不解析符号链接**（审计 S4）。
- **诊断**（`diagnostics.py`）：`Reporter` 用随机 salt 做 HMAC 关联，事件/字段白名单投影，有界队列与文件/总量限额；`DiagnosticsMiddleware` 在 Desktop `create_app` 中最外层，负责安全诊断与 `handle_errors=False` 时的外层错误应答（`main.py:418,441-445`）。详见 `DESKTOP_COMPONENTS.md`。

### 3.9 WebSocket 遥测、进度与实时统计

- **遥测端口**：`Telemetry` 协议（`context.py:116-121`）：`connect/release/progress_snapshot/statistics_snapshot/relay`。Web 实现 `RedisTelemetry`（`apps/api/wenyi_api/telemetry.py`）用 `redis.Redis`（1s 超时）做 GET/SET，`AsyncRedis` pubsub 订阅 `project:{pid}`，初始发 `{"kind":"snapshot","project","chapters"}`，之后转发消息，30s 无消息发 `{"kind":"heartbeat"}`，断开时取消接收任务并关闭 pubsub/redis。
- **Desktop 实现** `DesktopServices.relay`（`main.py:196-238`）+ `ProgressHub`（`local_runtime.py:72-173`）：每个订阅者一个有界 `asyncio.Queue(maxsize=64)`，Hub 缓存 `OrderedDict` 上限 256 条带 TTL，`project:<pid>:progress` 脏数据每 ~0.25s 批量写目录库 `progress` 表（失败仅告警）；relay 的发送循环与心跳逻辑同 Web。
- **事件产生**：`emitters.RedisEmitter.emit`（`emitters.py:16-52`）写 `project:{pid}:progress`（`ex=604800`）并发布 `project:{pid}`；Redis 异常被记录并吞掉；`publish_error` 发 `kind=error`。`runner.execute` 的 progress 经 `redis_progress_fn` 推送；`bind_client` 把 `storage.log_event` 绑为 LLM 事件 sink。
- **实时统计**：`LiveStatistics`（`live_statistics.py:31+`）记录 `usage.json` 基线 + 客户端 usage 增量、计时器快照，写短 TTL（`LIVE_TTL_SECONDS=10`）快照并在停止线程中发布；`read_live_statistics` 在读取时校验项目/run 身份，陈旧快照不返回。
- **配置**：无独立配置；Web 依赖 `REDIS_URL`；Desktop 无 Redis。**风险**：Redis 中 progress key 保留 7 天；`queue._pools` 与 pubsub 资源生命周期依赖进程退出。

### 3.10 文件与 SQLite 存储概览（`wenyi_core.storage`）

- **接口**：`Storage`/`ArtifactStorage` 协议（`protocol.py`），仍暴露 `run_dir`/`source_dir`/`reviews_dir` 路径属性（协议自身标注为契约缺口）。`BackendStorage` 在共享后端扩展 `lock/export_lock/save_chapter(revision_kind)/load_segment_history/read_chapter_digests`（`context.py:47-58`）。
- **File（CLI 默认）**：`FileStorage`（`file.py`）包装 `RunStore`（`run_store.py`）与惰性 `GlossaryStore`（`glossary.db`）；JSON 产物/章节/manifest 为文件，事件为 JSONL，锁为 `.run.lock/.state.lock/.events.lock/.assemble.lock/.timing.lock`（`locks.py`）；`RunStore.state_lock` 仅做互斥、无嵌套回滚；`manifest.json` 最后写入作为初始化提交，`ChapterPublication` redo 日志（`chapter_publication.py`）用于章节+状态崩溃恢复；`write_text_atomic` 用同目录临时文件 + fsync + `os.replace` 重试，不自动 fsync 目录。
- **SQLite（Desktop/测试）**：`SqliteStorage`（`sqlite.py`，约 1,268 行有效代码）把 JSON 产物、章节、术语、修订、事件存于项目 `state.sqlite3`（`PRAGMA user_version` 3）；打开时 `quick_check`、WAL、`synchronous=FULL`、外键、`busy_timeout=5s`，schema 初始化/升级在跨进程 `.schema.lock` 下进行；每实例 `RLock` + `BEGIN IMMEDIATE`，嵌套 `state_lock` 用 savepoint；读线程本地连接 + WAL 读快照；OS 文件锁用于 run/export/export-history/assemble。`SchemaTooNew`、`StorageBusyError` 等有类型异常。
- **锁原语**：`locks.py` 见 `TASK_SCHEDULING.md` 第 2 节；`FileLockHandle` 统一 POSIX `flock`/Windows `msvcrt.locking` 非阻塞重试、同线程重入检测（`LockReentryError`）、等待 >5s 打印持有者记录（pid/host/since）。
- **对上层影响**：共享领域代码按“PG/SQLite 事务状态锁、File 仅互斥”的最弱语义书写；新增直接调用 `save_usage`/`write_artifact` 会绕过用量日志或状态锁。

### 3.11 日志与可观测性

- **服务日志**：`wenyi_core.observability.configure_logging(service=...)`；`WENYI_LOG_FORMAT=json` 或 `JsonFormatter`（Docker logging.json 用于 Web 容器）；`WENYI_LOG_MAX_BYTES`/`WENYI_LOG_BACKUP_COUNT` 控制轮转；日志记录携带 `wenyi_request_id` 等 ContextVar 字段（`VERIFIED`，`observability.py:20-22,78+`）。`RequestContextMiddleware` 为每个请求绑定/重置 request id。`runner.py` 记录 `Pipeline task failed` 异常日志并写 `pipeline_error` 事件（`error=str(error)`，可能含 provider 文本，TD-28）。
- **指标**：`wenyi_backend/metrics.py` 定义 `wenyi_tasks_total`、`wenyi_llm_retries_total`、`wenyi_task_cancel_drains_total`、`wenyi_queue_depth`；Web `RedisCounters`（Lua 脚本原子去重/递增，20,000 身份 FIFO）跨进程，Desktop 用进程内 `MemoryCounters`；`/metrics` 在存储/DB 不可用时返回 503；指标不是计费账本。`WENYI` 的 retry 事件由 `Metrics.record_event` 只关注 `llm_retry_wait`。
- **健康与诊断**：`/health` 仅返回 200/`db` 状态；Desktop 另有 `diagnostics.py` 本地隐私安全诊断与原生导出；`engine_diagnostics`/`Reporter` 经私有管道发 `WENYI_DIAGNOSTIC`；`core` 侧 `credential redactor`（`llm/credentials.py`）在 router/retrying 的事件参数中替换调用快照里的密钥字面量。

### 3.12 跨组件数据流（典型路径）

- **Web 创建→翻译→导出**：`POST /projects`（`save_source` → `registry_guard` 建行 → `start_job("prepare")`）→ Arq `run_prepare`（supervisor claim → 子进程 `runner.execute` 持 PG 写 session 锁 → `Orchestrator.prepare` 初始化提交）→ 终态回执与 `finish_workflow` → 前端经 WS `state` 事件与轮询对账。`POST /projects/{pid}/translate` 复用 `start_job`，worker 的 `TranslationService` 分批/按章 flush 用量并经 `RedisEmitter` 发进度；`POST /projects/{pid}/exports` 异步解析输入→`admit_export`→`run_export`→`render_export`（快照+`assemble_lock`）→`publish_export`（history 锁内落库与轮转）→`GET /{export_id}/download`（shared history 锁内打开文件）。
- **Desktop 本地翻译→导出**：`POST /projects`（`new_project_dir` 准入→`save_source` 到项目目录→目录库事务建行→`start_job`）→ `LocalRuntime.enqueue` 登记 `_submitted` 并起 Task →（打包模式）`workflow_supervisor` 经 `process.run` claim 后派生 `--workflow-child` 子进程，凭据/桥接快照经私有 stdin 传入 → 子进程 `runner.execute(preclaimed=True)` 写 `state.sqlite3` 并经管道回传 progress/缓存/诊断帧 → 父进程 `ProgressHub`/WS 转发。导出任务进有界队列，消费者线程执行同一 `exporting.execute`，`LocalBackend.publish_export` 在目录库与 `.export-history.lock` 下落库；原生导出经 `/desktop/projects/{pid}/exports/plan` + `/content` 拉流写入用户选定目标。
- **Review 与 Autofix**：`POST /projects/{pid}/review/run` 经 `start_job("review")`；`Orchestrator.run_review` 在书锁内读取全章→影子 `ReviewRunStore`（`reviews/<id>/` 产物经 `Storage` 落盘/落库）→`write_completed` 只写 review 结果；只有显式启用 `pipeline.review_autofix` 时 `ReviewAutofixService` 先把 `autofix/index.json`（`applying`）写入，再由 `AutofixPublisher` 逐章校验并 `save_chapter` 改写正式 target，最后更新 `result.json` 的 `autofix` 块。

## 4. Web / Desktop 差异与共享边界（速查）

| 维度 | Web | Desktop | 共享 |
| --- | --- | --- | --- |
| 状态存储 | PostgreSQL（`storage_pg.py` + `dal.py` + `adapters.py`） | 目录库 `catalog.sqlite3` + 每项目 `state.sqlite3`（`LocalBackend` + `SqliteStorage`） | `wenyi_backend` 路由/服务/端口；`execution/runner.py`、`exporting.py`、`process.py`；`ports/` |
| 队列 | Arq + Redis 两类 worker，`_job_id=run_id`，HMAC 签名 | 进程内 `LocalRuntime`，导出队列有界、workflow 无限；仍调 `tasks.*` 并本地签发/校验签名 | `workers/tasks.py` 适配函数与签名格式（Desktop 用 `context.api_token` 签） |
| 锁 | PG session/xact advisory；导出历史事务/会话锁 | OS 文件锁（run/export/assemble/export-history/schema/workspace/profile）+ SQLite 事务 | `storage.locks`：File 与 Desktop 共用 `FileLockHandle`；`project_write` 语义 |
| 认证 | 可选静态 token（未设即无鉴权）；CORS 默认 `*` | 每次启动 256-bit token（由原生父进程注入）；`LocalBoundary` Host/Origin；`desktop_only` 路由再校验 token+Origin | `TokenMiddleware`、WS 首帧、`hmac.compare_digest` |
| 凭据 | 仅环境变量 | OS vault 或 session；手动输入；reveal 路由 | `build_client` 端口、`CredentialRedactor` |
| 导出产物 | `<DATA_DIR>/<pid>/exports/<id>/...`，下载由 HTTP 流式返回 | 同左相对项目目录；原生 Rust 先选目标再经 `/plan` + `/content` 拉流写临时文件发布 | `render_export`、`BookExport`、`export_paths`、5 条保留策略 |
| 更新 | 无 | `UpdateGuard` + 原生快照/安装 + Python 恢复校验 | 无 |
| 指标 | Redis 计数器 | 内存计数器 | `metrics.py` 渲染与接口 |
| 遥测 | Redis pubsub + 7 天 progress key | `ProgressHub` 内存缓存 + 目录库进度表 + 30s 心跳 | `emitters.py`、`live_statistics.py`、`ws.py` 首帧鉴权 |

## 5. 已知问题与风险（组件视角，详见两份审计）

1. **默认部署无鉴权/空密钥签名**（TD-01）：`api_token` 缺省 `None` 使 HTTP 不鉴权，且 Arq 签名密钥为 `""`；Compose 发布 8000 且 Redis 无密码。`VERIFIED`（配置/部署），利用后果为 `INFERRED`。
2. **错误契约双轨**与 lock/异常适配漂移（`KeyError` vs `FileNotFoundError`；File `state_lock` 不回滚）；`project_write` 把任何 `BlockingIOError` 报成 “running task”。
3. **同步 DB 调用阻塞事件循环**：`start_job`、`enqueue_export`、`create_project` 等在 `async def` 内执行同步数据库/文件操作；连接池 16 对 FastAPI 同步线程池偏小，`PoolTimeout→503` 只在 HTTP 侧处理。
4. **Web 删除非原子**（TD-04）：文件树先删、目录行后删、无墓碑；`rmtree` 中途崩溃可留下已列出但缺源文件的项目。
5. **Desktop 无限 workflow 并发**（TD-13）、**导出取消不可抢占且失败输出不清理**（TD-14）、**SQLite 每连接 `quick_check`/本地偏移文本时间戳**（TD-15/16）。
6. **插件供应链**（TD-05）：清单未签名，HTTPS 到 GitHub 为唯一信任根；下载的可执行 bridge 以用户权限运行。
7. **Desktop 凭据 reveal**（TD-27）：任何持 loopback token 者可读出手动保存的 provider/MinerU 密钥；token JS 可读。
8. **健康检查盲区**：`/health` DB 故障仍 200；worker 无健康端点；恢复仅依赖日志/指标；Web 设置重建在 API 与两个 worker 启动时均执行。
9. **路径属性泄漏**：`Storage.run_dir/source_dir/reviews_dir` 仍被 review/format/pipeline 消费，非文件后端必须提供可写路径。

## 6. 事实/推断/未知

- **事实（VERIFIED）**：以上带路径/行号的进程入口、路由表与方法、`BackendContext` 字段与中间件添加顺序、Stack 组件（`job_service`/`project_service`/`runner`/`process`/`exporting`/`recovery`/`signing`）、`LocalBackend` 目录库表与版本号、`LocalRuntime` 队列与恢复参数、`CredentialStore` 存储格式、插件解包校验规则、更新闸门与恢复阶段常量、指标名、compose 服务与端口、环境变量名。
- **推断（INFERRED）**：Starlette 中间件最终嵌套顺序与预检绕过 token；Redis 慢导致 `project_write` 延迟放大；Desktop 无 queued 导出去重；`executescript` 破坏目录库初始化原子性；并发/池饱和的具体时延与失败率。
- **未知（UNKNOWN）**：真实 PG/Redis 环境下的锁竞争与恢复时序（相关测试在无 `WENYI_TEST_DATABASE_URL`/`WENYI_TEST_REDIS_URL` 时跳过，本次未运行）；生产部署是否实际设置 token、网络隔离与 TLS；不同 OS 上 keyring 后端真实行为；大规模项目下 Desktop/SQLite 性能；未阅读原生 Rust 与前端源码逐行（依赖同伴审计与本文引用的 Stage 2 结论）。
