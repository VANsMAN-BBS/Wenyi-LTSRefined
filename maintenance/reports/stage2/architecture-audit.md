# Wenyi 全量代码结构审计（Architecture Audit）

- 审计日期：2026-12-25（本地时间）
- 审计基线：`E:\Opencode_project\Wenyi-Personal`，`main` @ `f85d2229c37d711279e8842bca492f32453d5e64`（工作区干净）
- 审计范围：全仓库源码、配置、脚本、测试、CI（含上游继承的工程约束）；仅规划，不修改代码
- 方法：**只读静态审计**（代码精读 + AST/正则度量 + 测试文件盘点 + 现有文档对照）。**未运行任何测试、构建或外部服务调用**；所有测试数量均为静态计数，不代表通过/失败。
- 证据约定：`[事实]` 直接读自代码/配置；`[推断]` 由代码控制流推导、未经运行验证；`[建议]` 为后续方案。行号基于当前基线，后续变更可能漂移。

> 配套文档：`technical-debt-inventory.md`（逐条债务与证据）、`refactoring-roadmap.md`（分级改造方案）、`github-independence-audit.md`、`git-workflow-design.md`、`maintenance-system-design.md`、`EXECUTIVE_SUMMARY.md`。本文件负责“系统现在是什么样、哪里有问题、哪里有风险”，不重复路线图细节。

---

## 0. 审计快照与规模度量

### 0.1 代码规模（`git ls-files` 实测，物理行数）

| 分组 | 文件数 | 行数 | 备注 |
| --- | ---: | ---: | --- |
| Python — Core 非测试（`packages/core/wenyi_core`） | 249 | 40,332 | 另含包根 `__init__.py`/`config.py`/`engine.py`/`project.py`/`concurrency.py` 等 |
| Python — Backend/API/Desktop backend/CLI 非测试 | 127 | 15,964 | `packages/backend`、`apps/api`、`apps/desktop/backend`、`packages/cli` |
| Python — 测试 | 326 | 73,618 | 5 个 pytest 根 |
| Rust — Core 原生扩展（`packages/core/rust/src`） | 36 | 13,156 | PyO3 `_epub_native` cdylib |
| Rust — Desktop 宿主（`apps/desktop/src`） | 29 | 14,619 | Tauri 2 原生宿主（含内联测试） |
| TS/TSX — 共享 UI（`packages/ui/src`） | 114 | 13,634 | Web/Desktop 共用页面、组件、查询、WS |
| TS/TSX — Web + Desktop 前端入口 | 32 | 2,550 | 两个 host 入口与平台适配 |
| TS/TSX/MJS — 前端测试/E2E | 146 | 16,789 | Web 56 + Desktop 36 个 Playwright spec 文件等 |
| **全部跟踪文件** | **1,404** | — | 工作区约 14.16 MB；Git 对象包约 22.46 MiB |

### 0.2 Core 子包规模（Python，含根级模块之外的子包）

| 子包 | 文件数 | 行数 | 主要职责（由代码确认） |
| --- | ---: | ---: | --- |
| `formats/` | 56 | 9,252 | 输入读取、输出组装、标记/注释/样式、PDF 桥 |
| `pipeline/` | 39 | 7,018 | 内置整书工作流：prepare/run/translate/annotate/review/autofix/finalize |
| `steps/` | 28 | 5,035 | 公开模型步骤 + `steps/agents/` 私有提示词/协议 |
| `storage/` | 19 | 4,219 | Storage 协议与 File/SQLite/RunStore/artifacts/locks |
| `llm/` | 33 | 3,959 | Provider 适配、路由、限流、重试、用量账本 |
| `editing/` | 14 | 2,770 | 版本化编辑工作区、发布、EPUB 编辑 API |
| `review/` | 9 | 1,714 | Review 模型/证据/会话/运行存储（纯模型与状态） |
| `text/` | 11 | 1,462 | Unit/RichText/标记/对齐/编辑/分词与采样 |
| `i18n/` | 12 | 998 | 语言规则、提示词策略、模板资源加载逻辑（`i18n/data` 另含资源） |
| `glossary/` | 6 | 935 | SQLite 术语库、匹配、笔记解析、渲染、Anki |
| `models/` | 6 | 428 | Pydantic 数据模型（document/glossary/contexts 等） |

### 0.3 测试与代码度量

| 指标 | 实测值 | 说明 |
| --- | --- | --- |
| Python 测试函数（`def test_*`） | **3,049** | 静态 AST 计数：core 2,152（175 文件）、backend 218（45）、cli 109（14）、api 198（30）、desktop backend 372（39） |
| 前端 E2E spec 文件 | Web 56、Desktop 36 | Playwright；Desktop E2E 通过注入 `window.__TAURI_INTERNALS__`/`__WENYI_DESKTOP__` 并 mock HTTP/WS，不启动真实打包应用 |
| 前端边界测试 | 9 个 `packages/ui/tests/*.test.*` | 另有源码/构建产物的平台边界与公共导出测试 |
| Rust `#[test]` | Desktop 约 210（2 个 ignored）；Core 另有若干 `#[cfg(test)]` | 静态计数；未执行 |
| Python 非测试函数 ≥60 行 / ≥100 行 / ≥200 行 | 118 / 46 / 12 | 基于 AST 行跨度，非测试源 |
| 最长非测试 Python 函数 | 426 行 | `packages/cli/wenyi_cli/commands/workflows.py:34 register_workflows_commands`（注册函数体，含长 docstring/分支） |
| 最长非测试 Python 类 | 1,402 行 | `apps/desktop/backend/wenyi_desktop/local_backend.py:87 LocalBackend` |
| 近似静态导入图 | 376 模块、1,639 条内部边、7 个 SCC（2–27 模块） | SCC 含 `wenyi_core` 懒加载公共入口与 `TYPE_CHECKING`/局部导入造成的静态环；详见 §C.3 |
| TODO/FIXME/HACK/XXX（非测试源） | 0 | 仓库卫生良好，问题主要不在显式标记 |
| `FakeClient` 引用 | 636 处（测试目录） | 离线模型测试为主 |
| `pytest.mark.integration` 显式标记 | 6 处（4 文件） | 另有按 fixture 动态标记；PG/Redis 相关测试缺服务时跳过 |

### 0.4 审计边界与局限

- 未运行任何测试/构建/服务；关键结论均给出代码位置，但**运行时行为、性能、真实故障率未实测**。
- 未能逐行阅读全部约 10 万行源码；四个子系统审计（core pipeline、backend/storage、frontend/desktop/CI、formats/Rust/editing）覆盖了核心路径与高风险区域，局部细节（如全部 `i18n/data` 模板、完整前端组件树、全部 Rust 安全 FFI 细节）仅作结构级核查。
- 子审计中标注为 `[推断]`/`Unverified` 的内容在本文保留同样标记；不存在“编造的测试通过结果”。

---

## A. 技术栈与项目结构

### A.1 技术栈与核心依赖

| 层次 | 语言/框架 | 关键依赖（manifest 实测） | 构建/包管理 |
| --- | --- | --- | --- |
| CLI | Python ≥3.10；Typer/Rich/python-dotenv（由 `packages/cli/hatch_build.py` 元数据钩子声明） | `wenyi-core`（工作区）；`packages/cli/pyproject.toml`；入口 `wenyi = "wenyi_cli.main:main"` | `uv` workspace（根 `pyproject.toml` 的 `tool.uv.workspace.members` 含 core/cli/backend/api/desktop backend） |
| Core | Python ≥3.10 + 原生 Rust 扩展 | `packages/core/pyproject.toml:11-25`：`openai`、`google-genai`、`pydantic`、`tenacity`、`httpx`/`httpx2`、`beautifulsoup4`、`lxml`、`pypdf`、`tiktoken`、`markdown-it-py`、`regex`、`json-repair`、`latex2mathml`、`pyyaml` | `hatchling + hatch-vcs`；`packages/core/rust/Cargo.toml` 构建 `_epub_native` cdylib（PyO3 `=0.29.2`、`html5ever`、`lopdf =0.47.0`、`quick-xml =0.41.0`、`zip =2.6.1` 等，Rust 1.89） |
| 共享 Backend | FastAPI（`fastapi>=0.115`、`python-multipart`）+ `wenyi-core` | `packages/backend/pyproject.toml` | 工作区包 |
| Web API/Worker | FastAPI/Uvicorn、PostgreSQL（`psycopg[binary]` + pool）、Redis、Arq | `apps/api/pyproject.toml`；入口 `uvicorn wenyi_api.main:app`，worker `arq wenyi_api.workers.WorkerSettings` / `ExportWorkerSettings` | Docker Compose（`deploy/docker-compose.yml`）与 uv |
| Desktop backend | FastAPI/Uvicorn、keyring + `wenyi-backend` | `apps/desktop/backend/pyproject.toml`；私有回环 HTTP 服务 | 打包为 PyInstaller onedir sidecar（`scripts/dev/desktop_sidecar.py`） |
| Desktop host | Rust（Tauri 2）+ WebView | `apps/desktop/Cargo.toml`：`tauri`（tray-icon）、`tauri-plugin-updater`、`reflex reqwest`、`cap-std`、`rfd`、`semver`、`zip`；平台专用 windows-sys/objc2/gtk 等 | Cargo workspace（根 `Cargo.toml` members=`apps/desktop`；`packages/core/rust` 独立 Cargo 工程） |
| 前端（共享 + Web/Desktop） | React 19、React Router 7、TanStack React Query 5、TypeScript、Vite、Tailwind CSS 3、Sonner、Radix UI 等 | `packages/ui/package.json`、`apps/web/package.json`、`apps/desktop/frontend/package.json`；Node `^26.13.0`、pnpm 9.15.9 | pnpm workspace（`pnpm-workspace.yaml` 包含 web、desktop/frontend、ui、shared-schema）；OpenAPI → TS 类型由 `scripts/contract/schema.mjs` 生成 |
| 文档站 | VitePress | `docs/.vitepress/*`；`docs/zh` 镜像 | pnpm |

### A.2 仓库布局与模块职责（由代码/入口确认）

```text
apps/
  api/wenyi_api/                 Web API + 后台 worker（FastAPI + PostgreSQL + Redis/Arq）
    main.py, adapters.py, dal.py, storage_pg.py, telemetry.py, queue.py, workers/, db/
  desktop/                       Tauri 2 宿主（Rust）+ 前端静态资源 + Python sidecar 定义
    src/                         main.rs, process.rs, instance.rs, updates.rs, native_export.rs, diagnostics.rs, ...
    frontend/src/                Desktop React 入口、平台适配（IPC/本机能力）
    backend/wenyi_desktop/       本地模式 backend：本地回环服务、SQLite catalog、本地任务运行器、凭据、更新恢复、BabelDOC 插件
  web/src/                       Web React 入口（仅装配共享 UI + 浏览器平台适配）
packages/
  core/wenyi_core/               翻译引擎/公共步骤/内置 pipeline/格式/存储/LLM/i18n/编辑
  core/rust/                     `_epub_native` PyO3 扩展：EPUB/DOCX/HTML/PDF/FB2/文本/编辑
  backend/wenyi_backend/         共享 HTTP 路由、schema、应用服务、执行编排与平台端口（不导入平台）
  cli/wenyi_cli/                 本地 CLI（命令注册、配置、env、运行）
  ui/src/                        共享页面/组件/API client/WS/状态与样式
  shared-schema/                 生成的 OpenAPI TS 类型（api.d.ts / desktop.d.ts）与 IPC 错误码
deploy/, docker/                 Web Compose 与 Dockerfile
scripts/                         contract（OpenAPI→TS）、dev（desktop/sidecar）、release、style（tokens）
docs/                            guide / reference / sdk / development + zh 镜像
.agents/skills/                  land、release-notes 上游工作流 skill（见独立化审计）
```

### A.3 入口与启动流程（`[事实]`，均有代码入口）

| 形态 | 入口 | 启动/装配流程（摘要） |
| --- | --- | --- |
| CLI | `packages/cli/wenyi_cli/main.py:main` → `cli.py`（32 行装配）→ `commands/*`、`model_commands.py` | 解析命令并通过调用上下文注入依赖；本书翻译/审校/导出由命令调用 Core `pipeline`（`Orchestrator`/`BookWorkflow`）；状态存 `FileStorage`（文件）+ 术语 SQLite |
| Python SDK | `wenyi_core/__init__.py` 公开名称懒加载；`engine.py:Engine` + `project.py:Project` | 以 `Unit`/`RichText` 与 `ModelStep`（`steps/base.py:ModelStep`）为公开 API；`Project` 是独立 SQLite 步骤存储，不依赖 `pipeline/`（`docs/development/architecture.md` 与代码一致） |
| Core 内置流水线 | `pipeline/workflow.py:BookWorkflow` → `pipeline/orchestrator.py:Orchestrator` | `Orchestrator.__init__` 组装 `PipelineRuntime`（LLM client、6 个 public steps、UsageCoordinator）与 6 个阶段服务（Preparation/Annotation/Translation/Review/ReviewAutofix/Assembly）；入口 `prepare`/`prepare_for_translation`/`run`/`run_review`/`run_assemble`/`run_steps`/`run_all` |
| Web API | `apps/api/wenyi_api/main.py:create_app`（`app = create_app()`） | `adapters.py:322-347` 组装 `PostgresRepository`/`PostgresSettings`/`PostgresExports`/`RedisTelemetry`/`PostgresStorage`/`build_client`/Arq enqueue；FastAPI lifespan 打开连接池、在 advisory lock 下运行迁移（`db/migrations.py`）并重建已保存设置（`config_rebuild.py`）；`wenyi_backend/application.py:create_app` 加上可选 Token/CORS/上下文中间件并挂载路由 |
| Web Worker | `arq wenyi_api.workers.WorkerSettings` 与 `ExportWorkerSettings`（`apps/api/wenyi_api/workers/__init__.py:81-105`） | 工作流 worker 每个任务 `max_jobs=1`，由 supervisor 启动独立子进程（`workers/workflow_child.py`，子进程再开自己的 repository 连接池）；导出 worker `max_jobs=2`；两者每 30s 运行 `workers/recovery.py` 恢复陈旧任务；Redis 队列名 `wenyi:workflows` / `wenyi:exports`，Arq payload 用 API token 做 HMAC 签名（`workers/signing.py`） |
| Desktop 打包运行 | `apps/desktop/src/main.rs`（Tauri）→ `process.rs:Backend::spawn` 启动 `wenyi-engine` sidecar（`apps/desktop/backend/wenyi_desktop/desktop.py:main`） | Rust 生成随机 256-bit `WENYI_API_TOKEN` 经环境变量传给 Python；Python 绑定 `127.0.0.1:0`，`LocalBoundary` 校验 Host/Origin，stdout 协议发出 `WENYI_READY {protocol,port,pid}`；随后 Rust 将 `window.__WENYI_DESKTOP__={apiBase,token}` 注入 WebView；Python `main.py:create_app` 组装 `LocalBackend`（SQLite catalog+per-project `state.sqlite3`）、`CredentialStore`、`LocalRuntime`（进程内线程或隔离子进程） |
| Desktop 前端 | `apps/desktop/frontend/src/main.tsx` | 初始化 Desktop 平台适配（loopback HTTP/WS、IPC 本机能力、通知、诊断、更新）后挂载 `@wenyi/ui` 的 `App` |
| Web 前端 | `apps/web/src/main.tsx` | 配置浏览器平台适配（`apps/web/src/platform.ts`）、React Query、Router、`DocumentLanguage` 后挂载共享 `App` |
| 文档站 | `docs/.vitepress/config.mts`；`pnpm docs:dev/build` | VitePress；`docs.yml` 仅在 `github.repository == 'BigDawnGhost/wenyi'` 时部署（见独立化审计） |

### A.4 前后端结构

- **共享 UI 是唯一页面实现**：`packages/ui/src/App.tsx:18-38` 用 `routes/manifest.tsx` 的 `pageLoaders`/`routeEntries` 驱动 lazy 路由；Web 与 Desktop 只提供各自 `platform.ts` 的平台适配（`PlatformServices` 接口在 `packages/ui/src/platform/contracts.ts`，含 `TransportServices`、`ProgressServices` 及可选能力组 `library`/`diagnostics`/`updates`/`plugins`/`credentials` 等）。`packages/ui/tests/platform-boundaries.test.mjs` 同时检查源码与构建产物，禁止共享代码直接使用 `fetch`/`WebSocket`/`localStorage` 或导入 host。`[事实]`
- **API 契约**：所有 HTTP 路由定义在 `packages/backend/wenyi_backend/routers/*`（项目、章节、术语、审校、导出、设置、配置、事件、样式等）；`packages/shared-schema/src/api.d.ts` 由离线 OpenAPI 生成（`scripts/contract/schema.mjs` + `export_openapi.py`），Desktop 专属路由生成 `desktop.d.ts`（当前仅 11 个 path）。`packages/ui/src/api/client.ts` 是手写的 52 个方法封装，响应类型来自生成的 `components["schemas"]`。`[事实]`
- **Desktop 本机能力**：22 个 Tauri command（`main.rs:364-383`），前端通过 `window.__TAURI_INTERNALS__.invoke` 调用（8 个前端适配文件）；本机保存/导出/拖入通过 opaque handle + 原生对话框 + loopback 协调，文件系统权威在 Rust/原生对话框，不在渲染进程。`[事实]`
- **Web/Desktop 共享后端但不共享状态**：Web 用 PostgreSQL+Redis+Arq+`PostgresStorage`，Desktop 用 SQLite catalog+per-project `SqliteStorage`+`LocalRuntime`；共享 `wenyi_backend` 路由/应用服务/执行编排。`packages/backend/tests/test_backend_boundaries.py` 等禁止相互导入。`[事实]`

### A.5 配置管理

| 配置域 | 位置/机制 | 关键事实 |
| --- | --- | --- |
| CLI/Core 默认 YAML 与模型 | `packages/core/wenyi_core/config.py`（504 行，`_DEFAULT_CONFIG_YAML` + `Config`/`SegmentConfig`/`PipelineConfig`/`OutputConfig`/`LanguageConfig`/`PathsConfig`）与仓库根 `config.yaml`（5,611 字节） | `Config.language_policy(phase)` 缓存 `PolicyPlan`；`freeze_language_policies` 在运行中冻结 analysis/translation/review 策略；`Config.from_dict/load` 手动映射根字段；`parse_config_yaml` 使用 ruamel/YAML 语义（待看具体实现）；`PipelineConfig` 约 35 个字段，混合质量、成本、并发、PDF 后端等开关。`[事实]` |
| 已保存设置重建 | `packages/core/wenyi_core/config_rebuild.py`；`packages/backend/wenyi_backend/config_rebuild.py`；`apps/api/wenyi_api/config_rebuild.py`；`apps/desktop/backend/wenyi_desktop/config_rebuild.py` | 加载已保存配置时校验字段，丢弃不兼容字段并保留备份（Web 写 `configuration_backups` 表，Desktop 写 catalog 表；CLI 原子替换 + 备份）；`DesktopConfigRebuild` 还对每个项目 `config`/`strategy` 做重建。`[事实]` |
| LLM 配置模型 | `packages/core/wenyi_core/llm/configuration.py`（`ProviderConfig`/`ModelConfig`/`RouteConfig`/`QuotaConfig`/`BudgetConfig`/`LLMConfig`）；`operations.py`/`registry.py` 注册表 | `ProviderConfig` 校验 base_url（无 userinfo/query/fragment）、`api_key_env` 名称、并发/重试/配额；`LLMConfig` 校验预设/连接/模型/路由/配额/预算并调用 `resolve_routes`；`PROVIDERS` 注册 `deepseek,openai,openrouter,opencode-go,openai-compatible,orcarouter,ollama,vllm,gemini,fake` 及 `function`。`[事实]` |
| 用户/项目配置 API | `wenyi_backend/routers/configuration.py`、`settings.py`；前端 `GlobalConfiguration`/`ConfigurationEditor`/`ProviderDialog` 等 | 全局设置/项目覆盖/模型路由预览/模型连通性测试；密钥只经环境变量或 Desktop 凭据库（见 A.6/安全）。`[事实]` |
| 环境变量 | `.env.example`；`apps/api/wenyi_api/config.py`；`apps/desktop/backend/wenyi_desktop/desktop.py`；`scripts/dev/desktop.mjs` | Web：`DATABASE_URL`、`REDIS_URL`、`DATA_DIR`、`WENYI_API_TOKEN`（可空！）、`WENYI_REQUIRE_TOKEN` 等；Desktop：`WENYI_API_TOKEN` 必填（来自 Rust parent）、`--data-dir`；构建：`WENYI_UPDATE_REPO`（build.rs 默认上游）、`WENYI_UPDATER_PUBLIC_KEY`、版本环境变量。`[事实]` |

配置复杂度与风险：`PipelineConfig` 字段多且部分并发/重试字段缺少 `ge` 约束（运行时按 `max(1, …)` 截断）；根 `config.yaml` 与 `_DEFAULT_CONFIG_YAML` 存在双份默认值，需人工同步（配置/CLI 测试覆盖，但无自动生成校验）；`config.py` 关于 `max_tokens_per_segment=0` 的注释与实现/测试相反（`segmenter.load_document` 中 `if split_segments and split_segments > 0`，`0` 表示禁用；`test_config.py` 有断言）——见 `technical-debt-inventory.md`。`[事实]`

### A.6 数据持久化（概览）

| 存储模型 | 宿主 | 位置/格式 | 关键实体 |
| --- | --- | --- | --- |
| File + JSONL + SQLite | CLI 默认；SDK 运行目录 | `state/<slug>/targets/<target-lang>/`：`manifest.json`、`chapters/ch*.json`、`events.jsonl`、`usage.json`、`reviews/review-*/`、`artifact` 目录；术语 `glossary.db`（SQLite WAL） | 书稿章节/段落、术语/冲突、检查点事件、审阅记录、用量账本、编辑工作区 |
| SQLite（Desktop） | `apps/desktop/backend` + `wenyi_core/storage/sqlite.py` | `<data-root>/catalog.sqlite3`（projects/jobs/exports/settings/credentials refs/progress 等表，`application_id` 校验，user_version=2）；每项目 `<data-root>/projects/<pid>-<slug>/state.sqlite3`（WAL、`synchronous=FULL`、user_version=3） | catalog 文档型行 + 每项目 artifacts/records/glossary/chapter_statistics/segment_revisions |
| PostgreSQL + Redis + 文件卷 | Web（`apps/api`） | `apps/api/wenyi_api/db/schema.sql`：projects、chapters、segments、segment_revisions、glossary、term_conflicts、artifacts、artifact_events、events、exports、jobs、application_settings、configuration_backups、strategy_templates；`DATA_DIR` 存上传原文/解析缓存/导出物；Arq 队列在 Redis | 同上领域实体，另含任务/导出历史；迁移由 `db/migrations.py` 管理（v1–v3） |
| 版本化工作区 | `wenyi_core/editing/*` | 追加式内容寻址 revision/object/artifact（`workspaces/v1/...`、`workspace-bases/v1/...`、`workspace-objects/v1/...`）；EPUB 独立编辑 `source-revisions/<sha256>/` | 书籍/术语/分析/审阅决定的冻结快照、revision、publication 记录 |

- **CLI 与 SDK 文件状态**：`RunStore` 负责 `manifest.json` 最后原子提交、`ChapterPublication` 双写日志、`usage-pending.json` 用量日志、artifact key 校验；`FileStorage` 组合 `RunStore` + 惰性 `GlossaryStore`。`[事实]`
- **Desktop SQLite**：`SqliteStorage`（1,268 行）实现与 File 相同的 Storage 协议，在单文件内保存 JSON artifacts、章节、术语、修订、事件与统计；`LocalBackend` 通过 SQLite catalog 管理项目/任务/导出/凭据引用。`[事实]`
- **Web PostgreSQL**：`PostgresStorage`（868 行）实现同一协议，使用会话级 advisory lock（运行/导出/装配锁）+ 事务级 advisory lock（状态锁、迁移、设置重建）+ 导出历史锁；`PostgresRepository`/`dal.py` 管理项目/任务/导出。`[事实]`
- **凭据**：Web/CLI 从环境变量读取 API Key（CLI 可从配置旁 `.env` 补缺）；Desktop 的 `CredentialStore` 将密钥存 OS keyring，catalog 只存 `mode` 与不透明引用；若 keyring 不可用则回退 session 内存并标记 `storage=session`，不写 SQLite/日志。`[事实]`

---

## B. 核心业务架构

### B.1 翻译工作流

**主调用链（`[事实]`）**

```text
BookWorkflow.run()                                         pipeline/workflow.py:94
 └─ Orchestrator.run(input_path)                           pipeline/orchestrator.py:102
     ├─ PreparationService.prepare()                       pipeline/prepare/preparation.py:83
     │   ├─ parse_document / load_document                 pipeline/prepare/input_preparation.py:92
     │   │    └─ formats.ingest.segmenter.load_document    formats/ingest/segmenter.py:65
     │   │         → read_epub/read_text/read_fb2/read_html/read_pdf/read_pdf_babeldoc/read_docx
     │   ├─ stage_document → 章节 JSON（先落盘）            storage/run_store.py:445
     │   ├─ initialize_policies / ensure_chapter_digests   pipeline/run/language_policies.py:12 / prepare/book_understanding.py:132
     │   ├─ _analyze_document (style analysis)             pipeline/prepare/preparation.py:242
     │   └─ manifest["initialized"]=True → save_manifest LAST（最后提交）  preparation.py:218-222
     ├─ with store.lock():                                 Orchestrator._run_locked:119
     └─ TranslationService.run(store)                      pipeline/translate/translation.py:104
         └─ 逐章（串行）translate_chapter                  translation.py:243
             ├─ _chapter_batches() / resume_batches()      translation.py:215 / translation_batch.py:96
             │    ├─ 标准: TranslationBatchExecutor.execute → Translator.draft → (可选) Polisher.refine
             │    └─ precision: PrecisionBatchExecutor.execute → 3 个 draft（线程池）→ synthesis → PrecisionRecords/Save
             ├─ _save_batch → store.save_chapter() / annotation & docx align
             ├─ extract_batch_glossary() / GlossaryNotes.maintain()
             ├─ usage.flush(scope="batch")
             └─ _finish_chapter → save_chapter_with_status(DONE) + 全章术语抽取回退
         └─ 所有目标章节都非 pending 后：TitleTranslationService.run() + repair_fallbacks()
```

- **串行与并行**：章节/批次翻译严格串行（保证确定性）；并行只出现在 prepare 的章节 digest 预扫（`book_understanding.py:214`）、precision 3 个草稿线程（`precision.py:444`）、术语笔记 worker（`glossary_notes.py:94`）、review 分块/仲裁/fixer 线程池、annotation aligner 等具体服务内（见 B.7）。`[事实]`
- **检查点**：`target is None` 表示未翻译，`target == ""` 视为已完成（`resume_batches` 按完成/待处理状态重新分批；`_save_batch` 后事件 `batch_translated` 保存段落源/译文的快照）；批次术语抽取通过事件日志 `batch_glossary_extracted` 推导（`run_store.py:794-809`），因此抽取失败被回退成空列表时仍会被记为“已抽取”（见 D/风险）。`[事实]`+`[推断]`
- **Precision（三稿综合）**：`precision.py:147 _PrecisionRun` 把计划/上下文/术语/风格/策略指纹作为绑定；`PrecisionRecords.record()` 为每次付费调用记录请求快照/消息/原始响应/验证结果；`save_precision_batch` 在 `state_lock` 下重新加载章节，确认索引/源文未变且已有目标与模型结果一致后才应用；`recover_publications` 处理“已提交章节但发布日志未完成”的恢复。`[事实]`
- **导出**：`Orchestrator.run_assemble` → `AssemblyService.assemble_snapshot/live` → `formats.book_export.BookExport` → `formats.assemble.writer.assemble` 分发 6 种 writer；生产路径先 `store.create_export_snapshot()` 在 `state_lock` 下复制 manifest+全部章节（`RunStore.create_export_snapshot`, `run_store.py:525-550`；PG 为 `REPEATABLE READ READ ONLY` 事务，`storage_pg.py:567-584`）。`[事实]`
- **编辑工作区（独立于正式状态）**：`editing/workspace.py:Workspaces` 冻结整个 `Book` 为内容寻址对象，revision 追加式；`BookWorkspace.publish()`（`editing/publication.py:301`）做三方合并并用 approval digest 绑定 preview/confirm，才写回正式章节/术语；`run("translate"|"review")` 在私有目录中执行现有 pipeline。`[事实]`

### B.2 审校工作流（Review 与 Autofix）

- **入口**：`Orchestrator.run_review`（`orchestrator.py:150-173`）在 `store.lock()` 内先尝试 `ReviewAutofixService.resume_pending`，否则 `ReviewService.run_session`；若 `pipeline.review_autofix` 开启，再进入 `ReviewAutofixService.run`。`[事实]`
- **影子审校**：`ReviewService.run_session`（`pipeline/review/review_workflow.py:246`）写 `ReviewRunStore` 下的 session/round/chunk/agent/fixer 记录，**不直接写正式章节**；`ReviewChunkService.review_chapter`（`review_chunks.py:66`，404 行）按 token 预算分块、并发 review、检测非法 JSON/索引错误后自适应二分重试，结果按原始块序合并；`ReviewActionLoop`（`steps/agents/review_actions.py:135`）允许模型通过受控证据工具（`BookEvidenceIndex.execute`：`glossary_term`、`term_occurrences`、`segment_context`、`book_context`）请求证据，refs 必须来自工具返回（`validate_evidence_refs`），最终裁决经过 `ReviewAgentLoop.validate_final`（`review_loop.py:136`）。`[事实]`
- **轮次与修复**：`ReviewSessionState`（`review/session.py`）维护 clean streak、blocked issues、fix_rounds、seen overlay digests；`ReviewRoundService.propose_review_patches`（`review_rounds.py:209`，223 行）通过 `Reviser.propose` 产出 shadow 替换，`state.prepare_fix/after_fix` 检测无进展与循环；`ReviewConflictArbiter.arbitrate`（`steps/agents/review_arbiter.py:38`）处理术语一致性冲突；结束由 `review_results.write_completed/write_partial` 汇总 `issues`/`changes`/`residual_conflicts`/`glossary_alerts`。`[事实]`
- **Autofix 发布**：`ReviewAutofixService`（`pipeline/autofix/review_autofix.py`）在 shadow 上验证剩余问题；`AutofixCandidateService.prepare`（`autofix_candidates.py:38`，246 行）为每处最终问题生成候选补丁；`AutofixPlan.save_plan`（`autofix_plan.py:27`）先持久化 `autofix/index.json`（`status=applying`，含 before/target/hash/record），再由 `AutofixPublisher.apply`（`autofix_publish.py:23`）逐章检查 `current == before` 与哈希后更新正式 target，并重写 index；`finish` 汇总结果。该设计以索引实现幂等恢复（crash 后可继续），且 `review_workflow/rounds/chunks` 中无 `save_chapter` 调用。`[事实]`
- **身份/缓存键**：review 元数据快照包含 `content_digest`（章节/段落 index、anchor、kind、source、target，`review/session.py:48-68`）、review 策略指纹、`glossary_fingerprint`（所有术语排序后的哈希）、guidance（style brief、synopsis、digests、object-reference 哈希）等；resume 需匹配内容/配置/术语指纹。`[事实]`
- **弱边界**：`ReviewRunStore`（`review/run_store.py:17`）职责混合持久化/session 分配/缓存 ID 解析/事件/恢复选择；其默认 `FileArtifacts` 与绝对路径访问见 D.3；`find_resumable` 只按最新可恢复匹配，不检查是否存在更新但不匹配的 review（`review/run_store.py:406-441`）。`[事实/推断]`

### B.3 提示词管理

- **资源**：提示词模板与语言规则位于 `packages/core/wenyi_core/i18n/data/`（实测 69 个文件）：`tasks/*.txt`（32 个任务模板，如 `translator_system/user`、`polisher_*`、`reviewer_*`、`review_agent_*`、`review_fixer_*`、`review_arbiter_*`、`glossary_extractor_*`、`glossary_note_*`、`title_translator_*`、`precision_*`、`analyzer_*`、`book_synopsis_*`、`chapter_digest_*`、`language_detector_system`）、`languages/*.json`、`shared/*`、`genres/*`、`pairs/*`、`catalog/iso639.json`；`i18n/resources.py:read_text` 通过 `importlib.resources.files("wenyi_core.i18n")` 读取并禁止路径穿越，`lru_cache` 缓存原始文本。`[事实]`
- **策略解析**：`i18n/policy/resolver.py:resolve_policy`（约 215 行）按源/目标语言 profile、genre、phase、path、format/backend/export 选项、pair policy、developer overrides 装配 `PolicyPlan`（启用的 operation、rules、模板文本、资源哈希、`fingerprint`/`semantic_fingerprint`）。`i18n/prompts.py:render` 用冻结的 `plan.templates`（若覆盖）或 `template(name)`，把 `plan.prompt_values` 与调用参数一次性 `Template.substitute`。`[事实]`
- **缓存身份**：`PolicyPlan.task_fingerprint(prefix)`（`i18n/policy/models.py:178-203`）只哈希与任务相关的模板和其引用到的规则键，并处理 `translator_system`/`review_fixer_system`/`precision_generation_system` 的 `lang_guidance` 特例；`Config.freeze_language_policies(source_identity)` 与 `pipeline/run/language_policies.py` 将 analysis/translation/review 计划写入 `language-policies/<fingerprint>.json` + checkpoint，`activate(phase="translation")` 会检测指纹变化并重建分析。`[事实]`
- **派生缓存键**：analysis（`preparation.py:250-266`）、chapter digest（`book_understanding.py:162-166`）、synopsis（`:92-104`）、precision（`precision.py:192-207`）、review 元数据（`review_workflow.py:62-125`）、glossary history/notes（`glossary_extractor.py:195-203`、`glossary_notes.py`）、agent trace（`review_actions.py:159-174`）各自手工拼装哈希输入。硬编码字面量如 `"glossary_reading_source": "ja"`、`"incremental_note_view": 1`、`"review_glossary_policy": "full"`、`"review_glossary_reading_source": "ja"` 直接参与身份。`[事实]`
- **存储边界**：`steps/agents/glossary_extractor.py:28` 导入 `storage.protocol.Storage` 并在历史对齐缓存键里调用 `load_manifest()`，是 agent 对运行状态的直接依赖。`[事实]`

### B.4 术语库机制

- **存储**：`glossary/store.py:GlossaryStore` 管理 SQLite（默认 `glossary.db`，WAL、`busy_timeout=5000`）的 `glossary`（source 主键、target、reading、type、gender、aliases JSON、first_chapter、note、status、updated_at）与 `term_conflicts` 表；`upsert_term` 对已有不同 target 保持旧 target 并记冲突；`resolve_term` 更新 target/status，`resolver.resolve` 包装并 `mark_conflicts_resolved`。`all_terms()` 按 rowid 插入顺序返回（服务提示词前缀稳定）。`load_terms_readonly` 将 DB 与 WAL 复制到临时目录，通过 5 次 stat 校验取得只读快照。`[事实]`
- **匹配**：`GlossaryOccurrenceMatcher`、`_source_pattern`/`source_matches_text`、`term_match_sources`/`trusted_match_sources` 处理别名、NFKC、ruby 标记剥离、CJK 子串 vs 空格分词边界、强制 source-only 类型等；`GlossaryStore.terms_in` 被 review/round/autofix 直接调用做纯匹配。`[事实]`
- **抽取与接入**：`steps/agents/glossary_extractor.py:GlossaryExtractor`（353 行）实现抽取、`_history_mappings` 历史首次翻译对齐（缓存 `glossary/history/requests/<hash>.json`，无法确定的历史映射记入 diagnostics 且不发布）、`extract_and_store`（每批译文保存后调用；`translation.py:549-583` 的 `extract_batch_glossary`）；`steps/terms.py` 是 `TermExtractor` 公共步骤封装；标题/目录翻译后也会 `_store_navigation_terms`（`title_translation.py:261-286`）。`[事实]`
- **笔记通道（可选）**：`pipeline/translate/glossary_notes.py:GlossaryNotes` 只对 `glossary_note_workers>0` 启用，按术语窗口并发 `TermNotes.propose`，结果经 `GlossaryNoteAgent`（`steps/agents/glossary_note.py`）验证事实/引用，主线程按 `before` 绑定重新校验后写入；`glossary/notes.py:NoteJournal` 解析 `term.note` 中的 `[fact] {json}`、legacy `[guidance]`/`[rationale]`、编辑行，`when` 触发条件过滤。`[事实]`
- **渲染/导出**：`glossary/rendering.py:render_glossary`（`source_lang=="ja"` 才显示 reading）、`render_term_notes`（4096 字符预算）；`glossary/anki.py` 与 `glossary/resolver.py` 是外围功能（CLI/人工处理），未被内置流水线导入。`[事实]`

### B.5 上下文管理

| 机制 | 产生/存储 | 使用/失效规则（代码事实） |
| --- | --- | --- |
| 风格分析（style brief） | `PreparationService._analyze_document` → `analysis.json`，缓存 artifact `preparation/analysis/<hash>.json` | 哈希输入：源文哈希、抽取的 6000 字 sample、章节 digests、analyzer 任务指纹、`config.llm.model_dump`；策略变化触发 `_rebuild_analysis`（`preparation.py:281-316`） |
| 章节摘要（chapter digests） | `BookUnderstandingService.ensure_chapter_digests`（`book_understanding.py:132-246`）→ 章节 `meta.source_digest*` + artifacts `preparation/digests/<hash>.json`；`ThreadPoolExecutor(prescan_concurrency)` 生成 | 复用需 `source_digest_complete`、版本=2、`source_digest_sha256==sha256(source)`、策略指纹匹配；失败 drain 后抛出 `ValueError("Chapter digests could not be generated...")` 并保存已成功结果 |
| 全书概要（synopsis） | `BookUnderstandingService.ensure_understanding` → `analysis.json` 中 `book_synopsis`/`book_synopsis_meta` | 版本=3；指纹包含 synopsis 任务指纹、`[[chapter,digest]...]`、style brief、语言、`inference_snapshot("synopsis.book")`；空概要会记 `book_synopsis_failed` 并返回空串（后续重试） |
| 滚动上下文（previous translations） | `TranslationService.recent_context`（`translation.py:585-617`）实时从当前章向前并惰性加载前序章节 target 渲染 `render_recent_translations` | 不缓存；受 `rolling_context_tokens` 预算；BabelDOC 用 `BabeldocContext` 按 layout 角色/标题边界裁剪 |
| 下文（lookahead） | `Lookahead`（`translate/lookahead.py:25-64`）首次调用时经 `read_chapters` 构建章节 Units 对齐 | 仅内存；BabelDOC 使用 `TranslationService.babeldoc_following`（`translation.py:619-651`）按 layout 角色/邻章 |
| 术语笔记上下文 | `GlossaryNotes` / `render_term_notes`；批内术语命中触发 | 4096 字符预算；术语笔记只对当前批次出现的术语呈现 |
| 注释/对象引用 | 解析时 `annotation_contexts.json`（`run_store.py:458-463`）→ `annotation_contexts_for_segments`（`models/contexts.py:50-130`） | 默认只把 object 引用送入翻译；note 上下文需 `note_context` 开关；Review 元数据包含 `object_references_sha256` |
| Review 证据索引 | `BookEvidenceIndex`（`review/evidence.py:30`）每轮重建，不持久化文本 | 工具查询有界（`before/after ≤ 6`、`context_radius ≤ 2` 等），结果 JSON ≤64KB、批量 ≤128KB，引用按 ref 校验 |
| Precision 绑定 | `_PrecisionRun`（`precision.py:147-465`） | 包含完整计划上下文（style/synopsis/digest/annotation refs/following source/terms）与策略/推理快照 |

### B.6 模型供应商抽象层

- **分层（`llm/`，`[事实]`）**：
  - 契约/传输：`base.py:LLMClient`（`complete`/`complete_json`/`ask`、usage、事件 sink、`interrupt_scope`）、`transport.py:ProviderAdapter`（`generate`、`provider_retry`、`RequestContext`、`ResolvedModel`）。
  - 配置/注册：`configuration.py`（`LLMConfig` 等校验）、`registry.py`（`PROVIDERS`；provider 专属 options 类）、`operations.py`（`OPERATIONS`：`language.detect`、`analysis.style`、`synopsis.chapter/book`、`translation.body/title`、`polish.body`、`glossary.extract/align_history/note`、`annotation.align`、`review.scan/verify/arbitrate/fix`、`autofix.verify/fix` 等，含 workflow 归属与 flags）、`operation_names.py`。
  - 路由/执行：`routing.py:resolve_model/resolve_routes`（解析连接/模型/fallback；`ResolvedRoute.fingerprint` 绑定物理模型、协议、options、输出上限；`inference_snapshot(config, operations)` 供缓存身份）、`router.py:RoutedLLMClient`（冻结配置、按 operation 查路由、fallback 链、Attempt 预留/取消）、`retrying.py`（分类是否重试/是否可恢复中断；tenacity `provider_retry`；可取消 sleep）、`limits.py:RequestLimits`（请求数/token 预算/并发/RPM/TPM 限制与等待/取消）、`usage.py`（UsageSample/UsageTracker/schema v3/usage_delta/merge/validate）。
  - 供应商：`providers/_openai_compatible.py`（通用 OpenAI 兼容 wire 协议、JSON 模式在 system/last-user 追加 "Output must be valid json."、usage 归一化、流式拼装）、`openai_compatible.py`、`deepseek.py`、`openai.py`、`openrouter.py`、`opencode_go.py`、`gemini.py`、`ollama.py`/`vllm.py`/`orcarouter.py`（薄子类）、`fake.py`、`function.py`。
  - SDK/连接：`connection.py:Model/connect_models`（SDK 公共入口）、`connectivity.py`（连通性探测）、`credentials.py`、`errors.py`、`json_parser.py`（strict `parse_json_result` vs loose `parse_json_loose` + `json_repair` 分类）。
- **关键行为事实**：
  - 密钥只来自 `ProviderConfig.api_key_env` 指向的环境变量或 SDK `Model(api_key=...)` 注入内存；`request_snapshot` 记录路由/连接/模型/协议元数据但不含 key；有 redactor 时截断 provider 错误链（`router.py:_complete`）。
  - `_complete`（`router.py:163-292`）按 primary→fallback 逐个尝试；每次尝试经 `RequestLimits.attempt` 检查预算/并发/配额并预留 token 估算（`token_estimate_divisor`），成功后 adapter 回传实际 usage；失败按 `is_retryable_provider_error` 决定是否换 fallback；adapter 内 `provider_retry` 用 tenacity 做有限重试。
  - 流式/usage：`_openai_compatible` 在检查 `finish_reason=="length"`/空内容之前记录 usage（因此截断的可计费响应也计入），流式中途失败可能无 usage；`gemini.py` 有自己的消息转换/usage 解析（含 thoughts tokens）。
  - **JSON 解析不一致**：reviewer/fixer/review action loop/术语历史对齐使用 strict `parse_json_result` 并拒绝 `safe_for_complete_payload=False` 的结构性修复；translator/polisher/analyzer/title/glossary extractor/synopsis 走 loose 解析（详见 D）。`[事实]`

### B.7 任务调度与并发机制

| 调度域 | 机制 | 代码证据 |
| --- | --- | --- |
| CLI/Core 流水线 | 单进程内按章/批串行；`Orchestrator` 自身无线程池（架构测试禁止）；并发只在领域服务内的 `ThreadPoolExecutor`/`concurrency.parallel`/`asyncio.to_thread` | `pipeline/orchestrator.py`；`pipeline/prepare/book_understanding.py:214`；`pipeline/translate/precision.py:444`；`pipeline/translate/glossary_notes.py:94`；`pipeline/review/review_chunks.py:445`；`review_rounds.py:132,414`；`autofix_candidates.py:181`；`steps/aligner.py:63`；`steps/agents/annotation_aligner.py:304`；`llm/connectivity.py:164`；`concurrency.py:parallel` |
| Core 锁 | `Store.lock()`（长工作流运行锁）→ `state_lock()`（短事务，File 无回滚、SQLite 用 savepoint、PG 用 xact advisory lock）→ `event_lock()`/`assemble_lock()`/`export history` 等；`locks.py` 使用 OS 文件锁并检测同线程重入（`LockReentryError`），等待时报告持有者 | `storage/locks.py`、`storage/run_store.py:216-245`、`storage/sqlite.py:376-405`、`storage/protocol.py`；`test_locks_contract.py` |
| Web 队列/Worker | Arq + Redis；工作流 `max_jobs=1`、导出 `max_jobs=2`；`WorkflowSupervisor` 子进程隔离；admission 由 `project_write`（非阻塞 book lock）与 `admit_job` 事务；恢复任务 30s 扫描陈旧 queued/running 任务；取消通过停顿事件 + 监控线程/子进程杀死 + `publish_outcome` | `apps/api/wenyi_api/workers/__init__.py:81-105`；`packages/backend/wenyi_backend/execution/{runner.py,process.py,exporting.py}`；`packages/backend/wenyi_backend/workers/recovery.py:25-93`；`job_service.py:33-81` |
| Web 锁 | 项目 write session advisory lock（`storage.lock`）；导出历史 xact/session lock；导出渲染 `export_lock`；导出 worker 结束时任务与导出历史同事务提交；`recovery` 根据锁是否被持有判断存活 | `apps/api/wenyi_api/storage_pg.py:82-160`；`export_retention.py:16-106`；`execution/exporting.py:88-107`；`workers/recovery.py` |
| Desktop 本地运行器 | `LocalRuntime` 维护 `asyncio` 任务集、导出队列（maxsize 128，2 个消费任务）、`ProgressHub`（有界缓存，约 0.25s 异步落 catalog）、`WorkspaceLock`（`.desktop.lock`）与 `.desktop-profile*` 锁；工作流在独立线程（开发/测试）或隔离子进程（打包）中运行；**工作流并发无全局上限** | `apps/desktop/backend/wenyi_desktop/local_runtime.py:199-572`（enqueue 242-272）；`workflow_child.py:94-149`；`ownership.py` |
| Desktop 原生 | `_epub_native` 全局 `ADMISSION: Mutex<()>` 序列化所有 EPUB/DOCX/PDF/编辑原生调用；rayon 线程池最多 6 线程（仅当 items≥12 时并行） | `packages/core/rust/src/epub/workers.rs:9-37`；`lib.rs` 各 pyfunction 先 `admit()` |
| 前端 | React Query 管理服务端状态；WebSocket 推送事件后按映射 invalidate；`refetchInterval` 分散在各页面；`useProjectQuery` 在 active 状态轮询，繁忙→空闲时 invalidate `snapshotKeys`；桌面还按窗口前后台暂停/恢复 | `packages/ui/src/lib/ws.ts`、`lib/projectQuery.ts`、`features/**`；`apps/desktop/frontend/src/activity.ts` |

**并发相关事实/风险点**：`Orchestrator.run_steps` 在 translate 与 review/assemble 之间释放 book lock（`orchestrator.py:267-273`）；Web 导出在 `asyncio.shield` 内运行，取消/超时不会提前终止渲染（`execution/exporting.py:122-131`）；Desktop 工作流并发不受限（`local_runtime.py:242-272`）；PostgreSQL 会话锁重入按 adapter 实例的 `threading.local` 记录，跨 `PostgresStorage` 实例嵌套同 scope 会在 `pg_advisory_lock` 阻塞（`storage_pg.py:98-130`；是否有当前可达路径未发现，见 D）。`[事实/推断]`

### B.8 结果解析与持久化

- **JSON 解析**：`llm/json_parser.py` 先严格 `json.loads`，失败时调用 `json_repair.repair_json` 并按 `repair_kind`（`none`/`boundary_only`/`structural`）判断；`parse_json_result` 返回 `safe_for_complete_payload`，`parse_json_loose` 不检查。`complete_json`/agent `_complete_json_turn` 用 loose；Reviewer/Fixer/ReviewActionLoop/术语历史对齐用 strict + safe 检查。`[事实]`
- **各任务验证（事实摘要）**：
  - Translator：`translations` 与源数量一致、全为字符串、长度/内容按 `allow_empty` 校验；不一致抛 `AlignmentError` 后重试/单段回退；支持 `read_note` 工具续问。
  - Reviewer/Fixer/Arbiter：严格字段/计数/哈希/issue-id 集合与证据引用验证；不合法输出转 `ReviewOutputError`（触发二分/重试/fallback）或 `agent_fallback`。
  - GlossaryExtractor：宽松 JSON（`parse_json_loose`/`dict_items` 跳过坏项）；异常被 `_ask_json(default=[])` 吞掉（见 D）。
  - TitleTranslator：`complete_json` 抛错；空/非法标题回退源标题。
  - PrecisionAgent：`PrecisionTranslator.validate` 检查目标列表与逐项规则；失败/部分保存记录在 `PrecisionRecords`。
- **持久化路径**：运行状态经 `Storage`（`storage/protocol.py`）；`RunStore` 的原子 JSON、`ChapterPublication` 双写日志、`usage-pending.json` 账本、`ExportSnapshotStore` 快照；SQLite（WAL、`synchronous=FULL`、savepoint）与 PostgreSQL（事务、advisory lock、`REPEATABLE READ` 导出快照）各自实现同一端口；`editing/` 使用内容寻址对象与 publication journal。`[事实]`
- **用量账本**：`UsageCoordinator.flush`（`pipeline/run/runtime_usage.py:41-81`）在 `state_lock` 内先 `recover_usage()`，读取 client 当前用量并与内存 `_checkpoint` 做差，写累计账本（`usage.json` + `reviews/<id>/usage.json`）的 durable journal（`prepare_usage_commit`），退出锁后再 `recover_usage()` 发布绝对总量并清理 journal，同时记录 `usage_summary` 事件。`[事实]`；共享 client/多 coordinator 异常窗口见 D。
- **编辑/发布持久化**：`editing/snapshot.py` 的 `Book` 冻结 manifest/chapter/analysis/contexts/policies/review/decisions 为内容寻址对象；`Workspaces._submit` 追加 revision；`publication.publish` 以 `approval = digest({request, live fingerprint, selected})` 做 preview/confirm 绑定并写 publication 记录；`storage/workspace.py` 提供 recovery（本次未逐行审计其内部恢复顺序）。`[事实]`

### B.9 前端状态管理

- **服务端状态**：TanStack React Query；全项目约 40 个 `useQuery`、24 个 `useMutation` 调用点；没有全局客户端状态库（无 Redux/Zustand/Jotai），无持久化 query cache；查询键在各 feature 内联声明（字符串数组），无集中 key 工厂。`[事实]`
- **本地/UI 状态**：React 本地 state/ref + URL 查询参数（`CreateProject` 的 `?project=<pid>` 恢复创建、术语 `?type=`、proofreading `?segment=` 等）；偏好通过 `platform().preferences` 持久化（Web/Desktop 均为 `localStorage`：locale/theme/sidebarCollapsed/lastProject）；桌面另有 native preferences（zoom、通知、窗口状态）。`[事实]`
- **API/传输**：`packages/ui/src/lib/http.ts` 统一超时（读 30s/写 120s/下载 600s）、`ApiError` 保留 `status/code/detail`、错误码表 `error-codes.ts`；Desktop 传输在错误消息追加 `[X-Error-ID]` 并保持 code/status；`api/client.ts` 的 52 个手写方法覆盖 HTTP 端点。`[事实]`
- **进度/失效**：`useProjectProgress`（`lib/ws.ts`）每 hook 一条 WebSocket，首帧 `{token}` 鉴权，指数重连 500ms→5s，60s watchdog；按事件类型 invalidate 查询（如 `translation/batch → chapters/stats`）；500ms 合并失效、后台暂停渲染、重连/最终事件强制刷新。`useProjectQuery` 在项目活跃时轮询并在 busy→idle 时失效 `snapshotKeys`；桌面 `activity.ts` 还做前后台 reconcile。`[事实]`
- **已知漂移**：`["chapterIssues", pid, ci]` 由 `ChapterProofreading.tsx:93-99` 查询但不在 `snapshotKeys`/WS `changedSnapshots` 中（`[推断]` 任务结束后可能陈旧直到自身轮询/重挂）；`projectQuery.snapshotKeys` 残留 `"review"` 键；19 处分散的 `refetchInterval` 形成隐式轮询策略。`[事实]`
- **i18n**：共享 UI 使用 `packages/ui/src/i18n/catalog.ts`（仅 en/zh-CN，自研 `createTranslator` 插值 + `Intl.NumberFormat`）；Desktop 另有 351 行 `apps/desktop/frontend/src/i18n.ts` 自建字典/回退；Rust 通知文案有独立 `locale == "zh-CN"` 分支。`[事实]`

### B.10 格式读写、原生扩展与编辑（补充）

- **格式入口**：`formats/ingest/segmenter.py:load_document` 按扩展分发：EPUB→Rust `read_epub`；TXT/MD→Python 解码 + Rust `text::parse`；FB2→Rust `fb2::ingest`；HTML→Rust canonical 快速路径或 BeautifulSoup 兼容路径；PDF→MinerU（默认，v4 API，200 页分块，Content List V2→派生 EPUB 缓存）或 BabelDOC（HTTP-only AGPL bridge）；DOCX→仅 Rust `docx::ingest`。`[事实]`
- **原生扩展**：`packages/core/rust` 编为 `_epub_native` cdylib（`hatch_build.py` 在每次构建 wheel/sdist 时编译，缺少 `cargo`/`rustc` 直接失败）；无纯 Python 回退的格式：EPUB 读/写/编辑、DOCX、FB2、TXT/MD、EPUB 生成；HTML 与 PDF 有长尾 Python/pypdf 回退。`[事实]`
- **导出**：`formats/documents.py:write`（SDK）与 `formats/book_export.py:BookExport`（保存状态）→ `formats/assemble/writer.py:assemble` 分发 EPUB（模板回填/生成）、HTML、DOCX、TXT/MD、PDF；`html_reader._annotate_html`/`html_renderer._render_segments_html`/`html_present`/`html_inline_media` 由原生返回 `None` 时回退 Python 实现。`[事实]`
- **PDF**：MinerU 客户端（`mineru_api.py` 重试/清理敏感日志、`mineru_epub.py` 渲染）与 BabelDOC bridge（`pdf_bridge/client.py`：`/extract` 整书响应内存缓冲、`/fillback` 流式写入临时文件、能力头检查、错误预览限 500 字符）；原生 `pdf/` 在 lopdf 严格模型下负责分块、检查、spread 合成，遇到加密/OCProperties/Type3/透明组等 decline 到 pypdf/pypdf fallback。`[事实]`
- **编辑子系统**：两套入口共享 `text/editor.py:Editor/Edits` 与 `Unit` 合约：（1）`editing/book.py:BookWorkspace`/`editing/workspace.py:Workspaces` 的保存书籍版本化工作区（冻结 `Book`、追加 revision、三方合并发布、撤销、在私有状态中运行 translate/review）；（2）`editing/epub.py:Epub`/`editing/source.py:SourceRevisions` 的独立 EPUB 编辑（原生 inspect/patch/compare + 导航/TOC 编辑）。`[事实]`
- **DOCX 还原限制**：原生 writer 只生成文本/段落样式/列表/表格的简化文档，固定 `styles.xml`/Letter section；Python `docx_writer._restore_media/_write_media` 重新打开输出 DOCX 并把所有图片追加到 `w:sectPr` 之前，依赖字面 XML 片段（`word/document.xml` 等）；不保留页眉页脚/脚注/批注/超链接/图片原始位置。`[事实]`
- **原生边界**：所有 `#[pyfunction]` 先 `admit()` 获取进程级互斥；PyO3 错误经 `lib.rs::value_error` 把含 `io::Error` 的 anyhow 链映射为 `OSError`，其余为 `ValueError`；panic 由 `guard/catch_unwind` 转 `RuntimeError("native panic: …")`；`.pyi` 为手写存根（`formats/markup/_epub_native.pyi`），与 Rust 参数/JSON payload 没有生成式契约校验。`[事实]`

---

## C. 技术债务（摘要与索引）

> 完整 30+ 条登记（ID、证据、优先级、验收标准、状态）见 `technical-debt-inventory.md`；分级改造方案见 `refactoring-roadmap.md`。以下为按类别的摘要与关键证据。

### C.1 超大模块与过长函数（`[事实]`，详见度量）

- **Python 最大文件（非测试）**：`apps/desktop/backend/wenyi_desktop/local_backend.py` 1,348 行（`LocalBackend` 单类约 1,400 行含空行）；`packages/core/wenyi_core/storage/sqlite.py` 1,268 行（`SqliteStorage`）；`apps/api/wenyi_api/storage_pg.py` 868 行（`PostgresStorage`）；`packages/core/wenyi_core/storage/run_store.py` 764 行（`RunStore`）；`pipeline/translate/translation.py` 644 行（`TranslationService` 575 行）；`i18n/policy/resolver.py` 350 行；`pipeline/review/review_chunks.py` 487 行。`[事实]`
- **最长函数**（AST 行跨度）：`commands/workflows.py:34 register_workflows_commands` 426 行（CLI 注册）；`ReviewChunkService.review_chapter` 404 行（含 256 行嵌套 `review_once`）；`ReviewActionLoop.run` 255 行；`AutofixCandidateService.prepare` 246 行；`AnnotationService.align_segment_annotation` 238 行；`AutofixVerification.fix_job` 234 行；`ReviewRoundService.propose_review_patches` 223 行；`i18n/policy/resolver.py:149 resolve_policy` 215 行；`ReviewService.run_session` 204 行；`ReviewAgentLoop.review_chunk` 202 行；`formats/markup/segments.py:109 _segment_content` 197 行；`html_inline.py:100 _annotation_restorations` 191 行。`[事实]`
- **Rust 最大文件**：`apps/desktop/src/native_export.rs` 2,230 行（其中约 1,165 行测试）、`diagnostics.rs` 1,510 行、`packages/core/rust/src/epub/export.rs` 1,429 行、`apps/desktop/src/updates.rs` 1,334 行、`notifications/mod.rs` 1,092 行、`migration/backup.rs` 1,076 行、`process.rs` 892 行、`epub/ingest.rs` 836 行、`epub/extract.rs` 821 行、`html/paired.rs` 584 行。`[事实]`
- **前端最大文件**：`CreateProject.tsx` 449 行、`ProviderConnections.tsx` 335 行、`ParagraphEditor.tsx` 329 行、`ImportDialog.tsx` 303 行、`StylePage.tsx` 299 行、`AppLayout.tsx` 295 行、`GlossaryPage.tsx` 282 行、`WorkflowPanel.tsx` 280 行、`lib/ws.ts` 279 行、`api/client.ts` 258 行。`[事实]`
- **判断**：这些大单元并非都该立刻拆；但 `review_chunks.review_chapter`、`review_actions.run`、`resolve_policy`、`local_backend.LocalBackend`、`sqlite.SqliteStorage`、`native_export.rs`、`updates.rs` 混合了多个职责，是修改风险与审阅成本的集中点（对应 TD-19、TD-22、TD-25 等）。

### C.2 重复逻辑（`[事实]`）

| 重复项 | 证据位置 |
| --- | --- |
| Review fixer job 准备（4 邻域上下文/相关术语/trace 缓存/resumable 处理/失败记录）在 review 轮次与 autofix 验证各写一份 | `pipeline/review/review_rounds.py:281-398` vs `pipeline/autofix/autofix_verification.py:50-283` |
| 用量账本 journal/恢复在三个存储适配器各自实现 | `storage/run_store.py:722-768`、`storage/sqlite.py:1156-1193`、`apps/api/wenyi_api/storage_pg.py:686-722`（另有 `ReviewRunStore.save_usage`） |
| 初始化清理/来源校验三套逻辑 | `run_store.py:365-420`、`sqlite.py:580-607`、`storage_pg.py:174-215` |
| 任务/导出/历史保留在 Web 与 Desktop 各一套（部分共享 `export_transition`） | `apps/api/wenyi_api/dal.py`、`adapters.py`、`export_retention.py`、`segment_history.py` vs `local_backend.py`、`local_runtime.py` |
| EPUB 注释/note 分类、锚点/对象标记、target_digest、比例 placement、ruby 剥离、双语 source 判定在 Python 与 Rust 各一份 | `formats/markup/{annotations,segments,docx_styles}.py` vs `rust/src/epub/extract.rs`、`html/paired.rs`、`docx/project.rs`、`text/alignment/*`；`text/ruby.py`、`writer_common.py` vs `export.rs`/`text.rs`/`project.rs` |
| 旧 Python EPUB TOC/NAV 呈现实现与原生 `export.rs::rewrite_xml/rewrite_nav` 重复（且已无生产导入） | 见 C.6 |
| 提示词模板加载两条路径：`i18n/prompts.template()` 与 `i18n/policy/resolver._templates()` | `i18n/prompts.py:18-22`、`i18n/policy/resolver.py` |
| PDF 原生 spread 合成与 pypdf fallback 两套布局/链接重写逻辑 | `rust/src/pdf/{mod,flat,links,geometry}.rs` vs `formats/assemble/{pdf_writer,pdf_links}.py` |
| 前端 i18n 双字典、格式白名单三处（后端 `configuration.py:40`、`CreateProject.tsx:106-113`、Rust `native_drop.rs:93`）、轮询/失效策略分散 | 见 `architecture` B.9/B.10 与前端审计 |
| 桌面更新/备份 manifest 与 attempt 格式在 Rust 与 Python 各有一套；迁移/恢复由 Python 读 Rust 写的数据但无跨语言 fixture 测试 | `apps/desktop/src/migration/backup.rs`、`updates.rs` vs `apps/desktop/backend/wenyi_desktop/updates.py:191-303,380-715` |
| 输入格式扩展名列表在 Rust/TS/Python 多处 | 同上 |

### C.3 循环依赖与抽象层问题（`[事实]` + `[推断]`）

- **静态导入图**：近似模块级分析得到 376 个模块、1,639 条内部边、7 个强连通分量（SCC）：最大 27 模块（含 `wenyi_core` 根包、pipeline、editing、formats markup 相关）、8 模块（`wenyi_core.config`、`llm.configuration`、`llm.limits`、`llm.operations`、`llm.registry`、`llm.retrying`、`llm.routing`、`llm.transport`）、8 模块（`wenyi_desktop` 的 `babeldoc_plugin/desktop/main/routers/updates/workflow_child`）、4、3、2、2。`[事实]`
- **解释**：这些环**大多不是运行期导入环**：`wenyi_core/__init__.py` 的懒加载公共入口让任何 `from wenyi_core import X` 在静态图上看似回指根包；`llm.configuration` 在 validator 内局部导入 `routing/registry`；`TYPE_CHECKING` 与函数内导入也会影响静态图。因此不能仅凭 SCC 判定存在真实循环依赖；**当前没有观察到运行期导入失败的证据**（未运行测试）。`[推断]`
- **真实边界泄漏（代码事实）**：
  - `storage/protocol.py:5-11,38-47` 仍暴露 `run_dir/source_dir/reviews_dir` 路径属性；`ReviewRunStore` 默认 `FileArtifacts` 且用 `os.path.join(run_dir, …)` 绝对路径读写，与 artifact-key 的 Storage 抽象并存（`review/run_store.py:17-69,455-485`；`test_architecture_boundaries.py` 的 `FILE_STORAGE_PATH_GAPS` 记录了 File 适配器的未声明路径方法）。
  - 架构测试未覆盖的偏差：`steps/agents/glossary_extractor.py:28,198`（agent 导入 `storage.protocol.Storage` 并调用 `load_manifest()`）；`pipeline/review/review_rounds.py:311`、`autofix_verification.py:173`、`glossary_notes.py` 直接调用 `GlossaryStore.terms_in`；`pipeline/translate/translation.py` 接受 `Storage | GlossaryStore` 并在章内构建 `GlossaryNotes/TermNotes`；`editing/book.py:38` 依赖 `pipeline.prepare.input_preparation.locate_input_run`（`editing` 唯一导入 pipeline 的位置）；`formats/assemble/writer.py` 导入 `i18n.policy.*`。
  - 共享/环境状态：`wenyi_backend/context.py:180` 的 `ContextVar` 是显式上下文桥，但 `wenyi_backend/routers/dependencies.py:16` 反向导入 `workers.enqueue`（ambient `current_context`），`source_upload.UploadedSource.fields()` 与 `model_registry.project_registry_updates` 在数据/函数内部调用 `current_context()`；`apps/api/wenyi_api/config.py` 模块导入时实例化 `Settings()`；`queue._pools` 模块级字典不会关闭/驱逐；`storage/locks.py:_HELD_LOCKS` 为进程全局字典（无独立锁，依赖 CPython GIL）。
- **抽象层评价**：`Orchestrator` 薄 façade 与 `test_architecture_boundaries.py` 的约束是真实有效的（`orchestrator.py` 346 行只做组装/路由/锁，不含 `steps/formats/glossary/llm` 导入或线程池）；但 `Storage` 协议过宽（约 50 方法，混合章节、事件、用量、术语、锁等），且路径属性泄漏使非文件后端必须模拟文件布局；`ReviewRunStore` 对文件路径的依赖是主要破口。`[事实]`

### C.4 隐式/全局状态（`[事实]`）

- `PlatformServices` 单例在挂载前配置（`packages/ui/src/platform/runtime.ts:4-10`），共享 UI 通过 `platform()` 获取；前端模块级可变状态：i18n locale/listeners、theme、diagnostics rate map（`packages/ui/src/i18n/index.ts`、`theme.ts`、`apps/desktop/frontend/src/diagnostics.ts`）。
- `LLMClient.interrupt_scope` 在主线程安装/恢复进程级 SIGINT handler（`llm/base.py:108-124`）；`ContextVar` 事件观察者在普通 `ThreadPoolExecutor` 工作线程中不自动传播（`[推断]` 影响 `capture_events` 覆盖范围）。
- `Config` 的私有缓存/覆盖（`_language_plans`、`_prompt_overrides`、`_prompt_genre`）不在 pydantic dump 内；`PipelineRuntime.llm_config` 与 `runtime.config.llm` 是两份分离快照；`get_store()` 忽略传入的 `run_dir` 直接返回注入 storage。`[事实]`
- `ReviewRunStore._event_lock/_result_lock` 为每实例锁，`_active_round` 为实例状态（非线程本地/上下文变量）；`open_existing`/多实例并发写同一 review 目录没有跨实例锁（`[推断]` 依赖外层 run lock 约束）。
- `LocalBackend._export_leases`/`_removing_projects` 为进程内存状态（依赖单实例 `.desktop.lock` 保证单进程）。
- Rust `ADMISSION` 进程级 Mutex 序列化全部原生文档操作（`epub/workers.rs:9-13`）。

### C.5 配置过度复杂（`[事实]`）

- `PipelineConfig` 约 35 个字段（`config.py:134-212`）：batch/token 预算、polish、translation_mode、三稿、并发（prescan/annotation/review）、PDF 后端/超时/页数、MinerU/BabelDOC 参数、review 多轮/fix loop/agent loop/仲裁/autofix、术语笔记 worker 数、book_understanding 等；多个整数字段未设上下界，使用处以 `max(1, …)` 兜底但分散。
- `Config` 内部默认 YAML 与仓库根 `config.yaml` 双份；`Config.set_experimental_prompt_genre` 等遗留/实验入口；`retire_terminology_context` 处理已退役字段；`PathsConfig.state_dir` 与 `Config.state_dir` 重复。
- `LLMConfig` 嵌套预设（preset/providers/models/routes/quotas/budget）校验复杂（preset 展开为浅合并）；修改 `operations.py`/`registry.py`/`configuration.py` 需同步；这是合理设计但维护门槛高（无专门 ADR/生成文档）。

### C.6 不必要的兼容代码与已废弃实现（`[事实]`）

- **死代码（无生产导入，仅测试引用）**：`formats/ingest/epub_contexts.py`（178 行）、`formats/ingest/epub_toc.py`（179 行，仅被 `assemble/epub_navigation.py` 引用）、`formats/assemble/epub_navigation.py`（169 行）、`formats/assemble/epub_presentation.py`（87 行）——合计约 613 行（`Get-Content` 行数；其中 `epub_toc` 只服务于 `epub_navigation`）。测试仍在导入它们（`test_assemble.py:19`、`test_epub_concurrency.py:177`、`test_export_guards.py:19`、`test_ingest.py:15-18`、`test_object_contexts.py`、`test_epub_objects.py` 等），造成“测试覆盖了旧实现而非生产原生路径”的错觉。`formats/assemble/epub_package.py` 本身仍被 `epub_writer.py`/`mineru_epub.py` 使用（不是死代码）。`[事实]`
- **兼容层**：PDF pypdf fallback、HTML BeautifulSoup compat（非 canonical 输入时整篇走兼容路径，锚点编号与原生路径不同 `tn{chapter}_{i}` vs `tn{resource}_{i}`）、`epub/export.rs::prepare` 的 legacy decoder 重试、`models/contexts.annotation_metadata` 对 `annotations/epub_annotations/pdf_annotations` 旧键兼容、`config_rebuild` 丢弃旧配置字段、Web `ApiError` 与裸 `HTTPException` 双错误信封、Desktop 拒绝/转换 legacy catalog/HTML 历史等。多数是有意兼容，但缺少统一的退场（retirement）清单/到期条件。`[事实]`
- **文档/注释漂移**：`config.py:127-129` 注释称 `max_tokens_per_segment=0` 会把所有句子拆段，而 `segmenter.load_document`（L123 `if split_segments and split_segments > 0`）与 `test_config.py:137` 实现/断言 0=禁用；`docs/development/index.md` 仍把文档站点描述为上游 Pages（`/wenyi/`），独立化后需改。`[事实]`

### C.7 异常处理不一致（`[事实]`）

- **吞错回退**：`Agent.raise_request_errors=False`（`steps/agents/base.py:80-83`）；`from_config`（`steps/base.py:88-93`）不将其设为 True（仅直接 `ModelStep.__init__` 设置），于是 `_ask_json_matches` 对 `ProviderRequestError/EmptyResponseError/TruncatedResponseError/JsonParseError` 及非 `WenyiError` 异常在提供 `default` 时返回默认值并仅 `LOGGER.warning`（`:120-218`）。具体后果：`GlossaryExtractor.extract` 的 `_ask_json(..., default=[])` 把 provider 失败变成空术语列表；`Polisher` 的 `default=None` 使润色被静默跳过；`Synopsizer._ask_text` 失败返回空串（记录 `book_synopsis_failed` 后可重试）；`Translator`（`_ask_json` 无 default）失败会按 `align_retry` 回退/抛错。`[事实]`
- **严格/宽松 JSON 不一致**：见 B.6/B.8。
- **异常类型漂移**：缺失章节：PG `KeyError`（`storage_pg.py:529-536`）vs SQLite/File `FileNotFoundError`；`RunStore.state_lock` 无回滚 vs PG/SQLite savepoint；`Orchestrator.run` 的 review 路径捕获 `BaseException` 区分中断/错误，`ReviewAutofix` 把非法数据记 failed 行而非抛错；`docx_reader.read_docx` 用 `str(error).startswith("No translatable paragraphs")` 匹配错误信息；`title_translation.py:338-345` 与 `review_workflow.py:437-448` 把 `repr(error)`/`str(error)` 写入事件/结果（可能包含 provider 响应片段，尤其未注入凭据、无 `CredentialRedactor` 时）。`[事实]`
- **错误信封**：FastAPI 路由同时抛 `ApiError`（`{"code","message"}`）与裸 `HTTPException`（`{"detail":...}`）；`errors.__all__` 漏列若干已定义码；客户端需同时处理两种；Web `/health` 恒返回 200 即使 DB 不可用（`routers/health.py:12-25`）。`[事实]`

### C.8 关键路径测试缺口（`[事实]` 静态检查，未运行）

- **服务依赖 skip**：`apps/api/tests/conftest.py:38-43` 在未设置 `WENYI_TEST_DATABASE_URL` 时跳过依赖 `pg_pool` 的测试；`test_web_metrics.py`/`test_worker_state_review.py` 等 Redis 用例缺少 `WENYI_TEST_REDIS_URL` 时跳过。受影响的真实 PG 路由/工作流/迁移/导出保留/设置重建测试在默认本地运行中不执行（CI 集成步骤开启）。`[事实]`
- **伪测试对象**：`test_storage_pg_session_lock.py`/`test_storage_pg_state_lock.py` 使用 fake psycopg，不覆盖真实跨实例锁重入/竞争；`test_project_deletion.py:31-45` 的 fake 连接 `pg_try_advisory_lock` 恒为 True，不覆盖真实锁顺序与崩溃窗口；SQLite 时间戳跨时区排序、Web 删除中途崩溃、失败导出私有目录清理、Desktop 无限并发、Babeldocs 清单真实性等无测试。`[事实]`
- **Core**：`pipeline/review/review_results.py` 在测试文件中无直接名称引用（只可能经由编排集成测试）；`review_chunks.py`/`review_rounds.py` 各只在 1 个测试文件中被名称引用；未发现“两个活跃 `UsageCoordinator` 共享同一 `UsageTracker`”或“抽取失败不 checkpoint”的测试；未发现并发人工编辑与整章保存竞争测试；未见 native parser 的 fuzz/property harness（仅 `test_panic_injection.py` 在 `panic-injection` feature 下覆盖 panic 转换；`alignment.rs`/`html.rs`/`edit/source.rs` 含少量 Rust 内联测试）；`test_epub_native.py` 等端到端测试存在，但原生 vs Python 回退分支组合多靠 monkeypatch 局部覆盖。`[事实]`
- **前端/桌面**：无真实打包 Tauri WebView/OS 的自动化验收（E2E 为 Vite dev server + mock HTTP/WS + 注入 `__TAURI_INTERNALS__`；`docs/development/frontend.md:292-294`/`desktop.md` 明确要手动验收）；无 JS lint/format gate；无 Rustfmt/Clippy gate；macOS 打包/签名不在 PR CI；`tests.yml` Playwright cache key `1.63.0` 与安装的 `1.65.1` 不一致；E2E `retries: 1`、集成 `--reruns 1` 可能掩盖间歇失败。`[事实]`
- **已有强覆盖（应予保留）**：大量 `FakeClient` 离线测试（636 处引用）、`test_architecture_boundaries.py`（边界/agent/停用豁免检查）、`test_orchestrator_contract.py`、`test_storage_injection.py`、`test_runtime_usage.py`、`test_review_*` 套件、`test_local_runtime.py`（1,075 行）、`test_local_backend.py`（846 行）、`test_desktop_upgrade_recovery.py`（424 行）、前端 11 个 Node 边界/构建测试、Rust 各模块内联测试（如 `native_export` 测试 1,165 行）。`[事实]`

### C.9 低内聚、高耦合模块（`[事实]` + `[推断]`）

- `LocalBackend`（`local_backend.py:87`）：同时承担 repository（projects/jobs/exports/settings）、Storage 工厂、路径准入、项目删除、导出发布/租约/清理、进度落盘、凭据/导入辅助；`settings.py`/`config_rebuild` 与其互调，是 Desktop 最大耦合点。`[事实]`
- `TranslationService`（`translation.py` 644 行）：混合章节批次计划、标准/precision 调度、批后保存/对齐/术语抽取/标题/上下文读取；`_ChapterRun` 持 18 字段；`_translate_batch/_resume_batch/_finish_chapter` 共享可变状态。`[事实]`
- `ReviewService`/`ReviewRoundService`/`ReviewChunkService`/`ReviewRunStore`：持久化、恢复策略、并发、协议验证、状态机相互交织；`ReviewRunStore` 承担会话 ID 分配/缓存重建/恢复匹配。`[事实]`
- `GlossaryStore`：SQLite schema/事务、匹配算法（NFKC/别名/正则）、分页/搜索、只读快照复制、CRUD 混在 500 行单类文件；`glossary/rendering.py` 与 `review/evidence.py` 的 reading 规则分别硬编码 `"ja"`。`[事实]`
- `llm/`：`registry → configuration → routing → retrying → limits` 之间通过 TYPE_CHECKING/局部导入保持可导入，但耦合紧；`_openai_compatible.base_request_kwargs` 在通用层改写提示词（追加 JSON 指令）而缓存身份层未体现。`[事实]`
- `editing/book.py:38` 对 `pipeline.prepare.input_preparation.locate_input_run` 的导入使“编辑子系统”在模块层依赖 pipeline；`formats/assemble/writer.py` 依赖 `i18n.policy`。`[事实]`

---

## D. 架构风险

### D.1 修改某个模块可能影响的其他模块（影响面）

| 改动位置 | 可能受影响 | 证据 |
| --- | --- | --- |
| `steps/agents/*` 提示词/模板/字段顺序/JSON 格式 | 所有模型请求字节、prompt prefix cache、analysis/digest/synopsis/precision/review/glossary history 缓存有效性、Review 继续/恢复 | `i18n/policy/models.py:178-203`、`AGENTS.md:77`（修改 steps/提示词需保持请求逐字节一致除非有意）；`steps/agents/*`；`i18n/data/tasks/*` |
| `text/units.py`、`text/richtext.py`、`formats/documents.py` 的 Unit/RichText/placement | 翻译批次、review、editing 工作区、所有格式 writer、SDK 公共 API | `formats/documents.py:232-560`；`editing/units.py`；`pipeline/**`；架构文档、测试 `test_engine_documents.py` 等 |
| Rust `epub/extract.rs`（目标选择/注释/ID 分配）或 `dom.rs` 解码 | 所有已保存 EPUB/HTML 状态锚点与 source 校验；HTML 原生/兼容路径切换会改变锚点方案导致旧状态拒绝 | `rust/src/epub/extract.rs:599-777`、`epub/export.rs:225-237`、`html_reader.py:59-87`、`html_source.py:100-128` |
| `docx_writer._restore_media/_write_media` 或 DOCX 原生 writer 的 XML 形状 | 依赖字面锚点 `</w:body>`/`<w:sectPr` 的媒体恢复、导出包完整性 | `formats/assemble/docx_writer.py:114-187` |
| `Storage` 协议/锁语义（`state_lock` 回滚、事件、usage journal） | CLI/Desktop/Web 三个适配器与全部领域服务；review 恢复、导出快照、usage 去重 | `storage/protocol.py`、`run_store.py`、`sqlite.py`、`storage_pg.py`；`protocol.py:5-11` 路径缺口 |
| `wenyi_backend/execution/*`（runner/process/exporting/bindings） | Web API 路由、Arq workers、Desktop `LocalRuntime`（通过共享 runner 与 ports）与前端进度/任务状态 | `packages/backend/wenyi_backend/execution/*`；`apps/desktop/backend/wenyi_desktop/local_runtime.py`、`workflow_child.py`；`apps/api/wenyi_api/workers/*` |
| 前端查询键/WS 事件/`snapshotKeys`/`refetchInterval` | 所有页面的缓存失效、进度显示、后台恢复；缺漏会导致陈旧数据（如 `chapterIssues`） | `packages/ui/src/lib/ws.ts:40-55`、`lib/projectQuery.ts:6-11`、`ChapterProofreading.tsx:93-99`、各 feature |
| `apps/desktop/src/migration/backup.rs` 的 manifest/attempt 格式 | Python `updates.py` 的恢复/验证/清理；升级后首次启动数据安全 | `backup.rs`；`wenyi_desktop/updates.py:191-303,380-715`；无跨语言 fixture 测试 |
| `apps/desktop/backend/wenyi_desktop/schema_export.py`/routers schemas | 生成的 `desktop.d.ts`、前端类型、E2E mock；hidden routers 不在契约中 | `scripts/contract/schema.mjs`、`packages/shared-schema/src/desktop.d.ts`、`updates.py:152`、`routers/babeldoc_plugin.py:10` |
| `apps/desktop/src/updates.rs`/`process.rs`/`instance.rs` | 更新安装/恢复、sidecar 生命周期、单实例激活、凭据与 token 注入；错误编码与 `ipc-errors.ts` 对齐 | `updates.rs`、`process.rs`、`instance.rs`、`ipc-errors.ts`、`main.rs:364-383` |

### D.2 隐藏数据依赖

1. **位置型锚点与内容/摘要绑定**：`Segment.anchor`（EPUB `tn{resource}_{index}`、HTML canonical `tn{chapter}_{ordinal}`）由解析器分配；编辑/导出时重新解析并验证 anchor/source 完全一致，否则 fail-closed（`html_source.py:100-128`、`epub/export.rs:225-237`）。正文的 `target_digest` 绑定注释/对象/样式 placement（`formats/markup/placements.py:21-105`、`text/alignment/__init__.py:56-58`、`rust/src/alignment.rs`）；任何目标文本/空白变化都会使 placement 失效并按策略回退（注释移到段尾、受保护对象可能被省略并写 warning）。
2. **`source_sha256` 是全书运行状态身份**：`RunStore.ensure_source_identity`、`SqliteStorage`、`PostgresStorage`、`editing/source.py`、导出（`input_preparation.py:84`、`exporting.py` 再哈希）均绑定；MinerU 派生 EPUB digest（`models/document.py:17`、`pdf_reader.py:71-141`）、HTML 源重读校验也依赖它。
3. **Prompt/策略指纹作为缓存身份**：模板/规则/operation/tool 描述/语言 profile 的字节变化会改变 `PolicyPlan.task_fingerprint`，但手写的派生键（analysis/digest/synopsis/precision/review/history）并未全部覆盖所有模型可见输入：`_openai_compatible.base_request_kwargs` 在 JSON 模式下追加 "Output must be valid json." 是通用层提示词变换；硬编码 `"ja"`/`"full"` 只在 source_lang 为 ja 等条件下与实际渲染一致（`precision.py:192-207`、`review_workflow.py:71-72`、`glossary/rendering.py:29`、`review/evidence.py:251`）。
4. **事件日志充当检查点**：批次术语抽取完成状态由 `events.jsonl` 的 `batch_glossary_extracted` 推导（`run_store.py:794-809`）；事件顺序/丢失/重复会影响后续是否重抽取及成本；`review` 的 skip 依据 `load_latest_review_result` + `content_digest` + `glossary_fingerprint`。
5. **PDF 外部会话身份**：`babeldoc_session_id`/`babeldoc_bridge_url`/`babeldoc_pages` 持久化在 manifest/segment meta；BabelDOC 布局与 session 所在 bridge 进程/版本绑定，会话丢失需重抽；`babeldoc_id`/行号/`para_index`/`layout_label`/`target_digest` 共同决定填回位置（`pdf_babeldoc.py:528-747`）。
6. **文件布局隐式契约**：`run_dir`/`source_dir`/`reviews_dir` 路径、`parsed_document.json`、`analysis.json`、`glossary.db`、`language-policies/*`、review 目录命名与 usage 白名单等被多个服务直接假设；`Reference` 到 `ReviewRunStore` 的绝对路径与 Storage artifact key 双轨。
7. **Rust/Python 共享的格式元数据**：`Segment.meta` 中的 `epub_annotations`/`pdf_annotations`/`docx_styles`/`html_markup`/`babeldoc_*`/`source_digest_*` 等由两侧读写，`.pyi` 只描述函数签名不约束 JSON 结构；一侧字段重命名可能在远端才暴露。
8. **前端/桌面隐式契约**：`window.__WENYI_DESKTOP__`/`window.__TAURI_INTERNALS__` 的全局对象、事件名、22 个 IPC 命令名、hidden router 的 HTTP 路径/错误字符串（`BabeldocPlugin.tsx:37-54`）均无生成式类型；`chapterIssues` 不在统一失效表。

### D.3 模块边界不明确之处

- **Review 持久化边界**：`review/run_store.py` 本应依赖端口，却默认实例化 `FileArtifacts` 并用绝对路径写入；`pipeline/review_workflow._review_usage_from_dir` 用 artifact key 读写同一文件；`review_autofix.resume_pending` 通过 `store.reviews_dir` 拼路径。`[事实]`
- **代理对运行状态的访问**：`GlossaryExtractor`（agent）导入 `Storage` 并调用 `load_manifest()` 仅为历史缓存键；`TranslationService` 同时接受 `Storage | GlossaryStore`；`review_rounds/autofix_verification/glossary_notes` 直接调 `GlossaryStore.terms_in`，绕开 Storage 的 `terms_in`。`[事实]`
- **编辑 ↔ 流水线**：`editing/book.py` 依赖 `pipeline.prepare.input_preparation.locate_input_run` 进行项目定位，`BookWorkspace.run` 调用 `pipeline.workflow._private_runner`（私有函数）；使编辑层难以脱离 pipeline 独立使用。`[事实]`
- **HTML/EPUB 原生与兼容双实现**：`formats/markup/*` Python 与 Rust 分别实现注释/锚点/内容提取；`html/paired.rs::compatible_metadata` 用规则拒绝“可能不一致”的形状，但两套实现的等价性没有契约测试覆盖全部情况。`[事实]`
- **Desktop 更新/备份协议**：Rust 侧拥有锁、备份写入与安装；Python 侧拥有 admission、backup plan、恢复/清理；两侧各自定义 manifest/attempt JSON，无共享 schema 生成或跨语言测试。`[事实]`
- **Web 与 Desktop 的后端双实现**：`LocalBackend` vs `PostgresRepository/dal.py`；竞态/幂等语义（如导出 admission 去重、删除 tombstone、锁回滚）靠人同步，现有测试多各自 mock。`[事实]`

### D.4 难以测试的业务流程

- 真实模型输出质量与 JSON 修复/fallback 行为：离线 `FakeClient` 只能验证结构/协议，无法复现供应商截断/流式/配额/返回体差异；`json_repair`/SDK 版本变化可能改变验收结果。
- 多阶段崩溃恢复：`UsageCoordinator` 两次 `state_lock` 之间的窗口、`ChapterPublication` 双写恢复、`AutofixPublisher` 每章保存/重建 index、workspace publication 恢复、SQLite `quick_check` 失败路径；现有测试覆盖若干显式中断点，但组合/并发/真实跨进程竞争难覆盖。
- 真实 PG/Redis 行为：跨实例 advisory lock 重入死锁、池饱和、Arq 投递重复/恢复、迁移与设置重建并发启动；默认本地测试会跳过且现有锁测试使用 fake。
- 外部服务：MinerU（200 页分块、ZIP/JSON 变体、数学公式）、BabelDOC bridge（session/版本能力/布局）、真实 PDF spread 合成（加密/透明组/Type3/非 Flate）；测试用 fake HTTP/最小 PDF。
- 原生格式与 Rust/Python FFI：EPUB/DOCX/PDF 真实世界样本多样；没有 fuzz/golden corpus 系统性覆盖严格 tokenizer/OPC/对象图校验；panic/错误边界只在小范围测试。
- 桌面/前端真实运行时：打包后的 WebView2/WKWebView/WebKitGTK 启动、更新安装+恢复、原生保存/拖放、通知、单实例激活无自动化 E2E；现有 Playwright 仅 mock（`docs/development/frontend.md:292-294`、`test_e2e` 注释）。
- 并发编辑与长流程：API `edit_segment`/`update_chapter_title` 在 `project_write`（非阻塞 `storage.lock`）下会拒绝运行中项目的编辑，但 `Orchestrator.run_steps` 的阶段间锁间隙、workspace 发布与其他写者、`TranslationService` 内存章节整体回写等组合未被测试覆盖（`[推断]`）。

### D.5 难以替换的第三方依赖

| 依赖 | 绑定深浅 | 证据 |
| --- | --- | --- |
| **MinerU 精确 API v4**（model_version `"vlm"`、`/file-urls/batch`、预签名 PUT 无 Content-Type、轮询、Content List V2 ZIP 命名/结构、200 页限制） | 硬编码在 `mineru_api.py`/`mineru_epub.py`；更换需重写客户端+渲染器+缓存身份 | `formats/ingest/mineru_api.py`、`mineru_epub.py`；`test_mineru_client.py`/`test_mineru_epub.py` |
| **BabelDOC HTTP bridge**（`/extract`、`/fillback`、session、capability header、`babeldoc_id`/layout/rows/annotations 协议） | 独立 AGPL 进程但协议为自定义 JSON；版本漂移靠状态码/字符串/capability 检测；缓存布局两套 | `formats/pdf_bridge/client.py:135-332`、`pdf_babeldoc.py`、`docs`；插件来自上游 `wenyi-babeldoc-bridge` |
| **Rust 原生 crate 精确版本**：`lopdf =0.47.0`、`quick-xml =0.41.0`、`zip =2.6.1`、`pyo3 =0.29.2`、`html5ever 0.39` 等 | 直接依赖内部 API（lopdf 严格解码/对象图复制、html5ever TokenSink/Tokenizer）；升级为破坏性；`html5ever`、`zip` 等 pre-1.0，PyO3 ABI 绑定 | `packages/core/rust/Cargo.toml`、`Cargo.lock` |
| **pypdf**（PDF 长尾 fallback/测试 fixture） | `pdf_writer._write_spreads`/`pdf_links.merge_page_with_links` 依赖 pypdf 内部对象/注解 API；PDF 兼容性随版本变化 | `formats/assemble/pdf_writer.py`、`pdf_links.py`、`test_pdf_bilingual_parity.py` |
| **tiktoken cl100k_base** | token 预算与句子拆段边界是缓存身份/输出约定；版本/词表变化会改变批次与 prompt | `text/tokens.py`、`config.py` 默认预算；`AGENTS.md` 将提示词/缓存身份约束列为不变量 |
| **OpenAI / google-genai SDK + httpx/httpx2 + tenacity + json-repair** | 重试分类按异常类名/状态码/文本；流式 usage 形状、DeepSeek/OpenRouter 缓存字段依赖 SDK/供应商行为；`json_repair` 决定 strict/loose 验收 | `llm/retrying.py:213-275`、`providers/_openai_compatible.py`、`gemini.py`、`json_parser.py` |
| **Tauri 2 / WebView2 / WKWebView / WebKitGTK / PyInstaller** | 桌面宿主、IPC、窗口/通知/缩放/托盘/自动更新、打包 sidecar 与安装器深度绑定；Tauri 插件升级与 WebView 行为影响大 | `apps/desktop/Cargo.toml`、`src/*`、`scripts/dev/desktop_sidecar.py`、`tauri.conf.json` |
| **PostgreSQL advisory lock / Redis+Arq** | 应用语义（存活判定、恢复、准入、任务去重、取消）依赖其锁/队列语义，不是纯可替换传输 | `storage_pg.py:82-160`、`workers/*`、`execution/*`、`queue.py` |
| **react-markdown/remark-gfm/mdast/util、Radix、TanStack Query/Virtual、Sonner、Vite 8、TypeScript 5.9/7.0** | 前端渲染、无障碍弹层、虚拟列表、WS 缓存、toast DOM 补丁（`NotificationToaster` 依赖 Sonner 内部时序/CSS）；双 TS 版本（workspace 5.9.3 vs apps 7.0.2） | `apps/desktop/frontend/package.json`、`packages/ui/package.json`、root `package.json`、`pnpm-lock.yaml`、`NotificationToaster.tsx` |
| **BabelDOC 插件分发仓库**（上游 `BigDawnGhost/wenyi-babeldoc-bridge`） | 从 GitHub Releases 下载 runtime/models ZIP，仅靠 HTTPS 清单+清单内 SHA-256（无签名/固定公钥），并依赖上游仓库可用性 | `apps/desktop/backend/wenyi_desktop/plugin_packages.py:19-113`、`babeldoc_plugin.py:325-368` |

### D.6 潜在数据一致性 / 丢失 / 计费 / 安全问题（按影响排序）

| 编号 | 风险 | 证据与状态 | 影响 / 触发条件 | 备注 |
| --- | --- | --- | --- | --- |
| **R-01** | **Web 部署默认鉴权缺失 + 队列签名空密钥** | `[事实]` `apps/api/wenyi_api/config.py:37-41`（`api_token` 默认空/None）、`wenyi_backend/application.py:53-70`（仅当配置 token 才挂 `TokenMiddleware`）、`workers/signing.py:26-35`（`secret or ""` 做 HMAC）、`deploy/docker-compose.yml:59-60`（发布 8000）、`:36-40`（Redis 无密码）、`.env.example:35-36`（token 空、CORS `*`） | 若按默认部署且 8000 对不可信网络可达：无鉴权调用 API（创建项目/读取/删除/触发模型消费）并可用空密钥伪造队列任务；`docs/development/web.md` 已声明单 token 模型 | **高（部署暴露时）**；未实际部署测试；CI 不覆盖默认无 token 启动安全 |
| **R-02** | **共享 LLM 客户端 + 多活跃 UsageCoordinator 可能导致重复计费** | `[推断，逻辑推导]` `pipeline/run/runtime_usage.py:41-81`：`__init__` 快照 usage，`flush` 以 `usage_delta(current, self._checkpoint)` 算增量并加到累计账本；`BookWorkflow._start`/`PipelineRuntime` 每次构造新 coordinator；若两个长期存活 coordinator 共享同一 `UsageTracker` 交替 flush，后 flush 的陈旧 checkpoint 会把对方已累计的用量再次计入；另 prepare 提交后到 `_checkpoint = current` 之间异常也可重放 | 影响用量报告/成本统计（不破坏译文）；外部 SDK 复用 client 或未来并发复用同一 client 时触发；默认 CLI/Web 每次运行新建 client 时通常不触发 | 需按 `refactoring-roadmap` 的 S1 先验证/修复；现有 `test_runtime_usage.py` 未覆盖共享 tracker 双 coordinator |
| **R-03** | **术语抽取在 provider/解析失败时静默产出空结果并记为已检查点** | `[事实代码路径 + 推断后果]` `steps/agents/base.py:80-83,120-218`（`raise_request_errors=False`、`_ask_json(default=[])` 回退）、`steps/agents/glossary_extractor.py:118`、`steps/base.py:88-93`（`from_config` 不设 True）、`pipeline/translate/translation.py:367-402,549-583`（日志 `batch_glossary_extracted` + `run.extracted.add(batch_key)` 无条件执行） | 429/超时/解析失败时本批次术语缺失且以后续跑不会重试抽取；影响术语一致性与质量，不损坏已有译文 | 概率不低（取决于 provider 稳定性）；可导致系统性漏词 |
| **R-04** | **Web 项目删除跨文件系统与 PostgreSQL 非原子，崩溃窗口可留下“已初始化但源文件缺失”的项目** | `[事实]` `apps/api/wenyi_api/adapters.py:97-130`：加项目写锁+导出历史锁 → 检查无活动任务 → `shutil.rmtree(directory)` → `dal.delete_project` → commit；无持久化 deleting 标记/墓碑（Desktop `local_backend.py:773-888` 有 `.deleting` 哨兵三步法） | rmtree 部分完成后进程崩溃/失败：目录行仍存在且 `initialized=true`，source/chapters/export 文件丢失 → 项目不可用/导出失败，需重试删除（若源文件已不可恢复则数据丢失）；已有活动任务检查减少并发 | 中；PG 集成测试在默认本地会跳过，删除测试用 fake lock |
| **R-05** | **Desktop BabelDOC 插件供应链：未签名的最新清单 + 下载可执行桥接程序** | `[事实]` `apps/desktop/backend/wenyi_desktop/plugin_packages.py:19-20,33-35,49-64,78-113`（唯一来源 `https://github.com/BigDawnGhost/wenyi-babeldoc-bridge/releases/latest/download/desktop-plugin.json`，仅 HTTPS 校验 + 清单内 SHA-256；无清单签名/固定公钥/回滚保护）；`babeldoc_plugin.py:325-368,438-476` 解压并启动 bridge | 上游仓库/发布/Trusted TLS 被攻破，或上游发布恶意版本时，已启用/更新的 Desktop 用户执行任意代码；解压有较严格的路径/大小校验（100k 条目、6 GiB、拒绝链接），但不验证发布者签名 | 中-高（供应链）；依赖上游仓库，独立化后无法仅靠 Leave fork network 消除 |
| **R-06** | **Desktop 凭据可被持有 loopback token 的渲染进程/攻击者读取** | `[事实]` `routers/credentials.py:70-79`（`GET /desktop/credentials/{connection}/secret`）、`routers/external_credentials.py:50-58`（MinerU secret）、`local_credentials.py:223-241,402-405`（`manual_secret`）；token 经 `window.__WENYI_DESKTOP__` 注入页面（`main.rs:152-165`） | 任何 XSS/恶意前端依赖/能读取 token 的同机进程可读出用户手动保存的全部 provider/MinerU 密钥（环境变量凭据不回显）；Origin/Host/loopback 检查降低远程风险但不防 token 持有者 | 中-高（取决于前端供应链/XSS 威胁模型） |
| **R-07** | **`Orchestrator.run_steps` 释放书锁后再获取，可能允许阶段间并发编辑/运行；长驻内存章节整章回写有覆盖竞态** | `[事实]` `pipeline/orchestrator.py:232-348`（`run()` 自己加锁/释放，再 `with store.lock()` 做 review/assemble；`run_all` 使用它）；`translation.py:432-444`、`autofix_publish.py:47-88` 用章开始时加载的整章对象 `save_chapter`。**已核实** Web 手工编辑路由（`routers/review.py:133-158`、`routers/chapters.py:232+`）通过 `project_write` 获取非阻塞 `storage.lock(blocking=False)`，正常运行期间会被 409 拒绝（`project_service.py:40-53`） | 在 translate 完成到 review/assemble 重获锁之间，另一个人工编辑/另一运行可能插入；随后 review/autofix 的写回可能覆盖其变更。`run_steps` 之外，若未来有调用方在未持书锁情况下调用 `TranslationService`，或工作流内部释放锁，整章保存会丢其他段的修改。未发现当前生产路径在持锁期间被 `state_lock`-only 编辑穿透 | 中（条件性/设计脆弱性）；需单锁边界测试；见 `refactoring-roadmap` L3 |
| **R-08** | **PostgreSQL 会话锁跨 adapter 实例重入会自死锁（潜在）** | `[事实]` `apps/api/wenyi_api/storage_pg.py:82-130`：`_session_lock` 用每 adapter `threading.local` 的 `depths` 做重入；同线程同 scope 嵌套需经过同一实例；新 `PostgresStorage`（如 `storage_for` 每次新建）再取相同 scope 会新开连接 `SELECT pg_advisory_lock` 无超时阻塞。对比 Desktop/File 同线程重入会 `LockReentryError`（`storage/locks.py:54-69`） | 如果未来代码路径在已持 `lock()` 的同一线程里创建新 `PostgresStorage` 并调用 `lock()`，该线程永久阻塞并占用连接；本次审计未发现现有可达路径（删除用不同导出历史锁；导出 worker 持有 export 锁再取 assemble 锁） | 中（潜在设计陷阱，高影响）；需 PG 真实锁测试与契约 |
| **R-09** | **Desktop 工作流并发无上限 + 每工作流子进程/连接池/quick_check 开销** | `[事实]` `apps/desktop/backend/wenyi_desktop/local_runtime.py:242-272`：每个 workflow 直接 `asyncio.create_task(_run_job(...))`，无全局信号量/队列；`workflow_child.py:94-149` 每个子进程自建 repository pool；`local_backend.storage_for` 每次构造 `SqliteStorage`，SQLite 打开时执行 `PRAGMA quick_check`（`sqlite.py:279`，`_open_connection`） | 同时运行多个项目任务时可能大量线程/PyInstaller 子进程、SQLite 连接、CPU/内存/文件句柄与 `quick_check` 争用；关闭/恢复变慢；无背压，不同于 Web `max_jobs=1` | 中（资源耗尽/稳定性）；推断，未压测 |
| **R-10** | **导出取消不可抢占 + 失败的私有导出目录未清理** | `[事实]` `packages/backend/wenyi_backend/execution/exporting.py:122-131`：`run()` 用 `asyncio.shield(task)`，`CancelledError` 仍等待完整渲染+发布后才重新抛出；`execution/exporting.py:56-58,99-107` 仅成功发布路径进入 retention；`export_retention.py`/Desktop cleanup 仅处理已发布/删除标记的导出 | 长 PDF 渲染取消/超时（Arq 3600s/Desktop 关闭）不能及时释放 worker slot；每次失败渲染遗留 `<exports>/<export_id>/` 私有文件（含中间输出），可能持续占磁盘且无自动清理路径 | 中；PDF/MinerU 失败较多或磁盘紧张时放大 |
| **R-11** | **BabelDOC 提取缓存存在两套布局，同一 `source/` 目录可能互相覆盖/无法复用** | `[事实]` `formats/ingest/pdf_babeldoc.py:392-408`（`read_pdf_babeldoc` 写 `<cache_dir>/babeldoc_extract.json`，无 pages/digest 封装）vs `:410-435`（`read_pdf_babeldoc_once` 写 `<cache_dir>/<source_sha256>/babeldoc_extract.json`，带 `{"pages","extract"}`）；调用方：`formats/documents.py:209`（SDK 用 `_once` + `<cache>/source`）与 `formats/ingest/segmenter.py:95`（pipeline 用 plain `read_pdf_babeldoc` + `storage.source_dir`，`input_preparation.py:125-130`） | 若 SDK 与 pipeline/不同 pages 选择共用同一缓存根，plain 写会覆盖/忽略 digest 子目录缓存，不能正确复用且有互相踩踏风险；缓存不匹配时不报错但重新调用 BabelDOC 产生成本，并发时可能读到另一 pages 的旧文件 | 中；局部修复收益高 |
| **R-12** | **DOCX 导出还原度受限且依赖脆弱的字面 XML 后处理** | `[事实]` `formats/assemble/docx_writer.py:114-187`（`_restore_media`/`_write_media` 重新打开原生 DOCX，追加媒体 parts/rels/content types，并以字面 `</w:body>`/`<w:sectPr` 把全部图片作为居中段落插入末尾；缺锚点/部件会 KeyError/静默不插）；原生 `docx/export.rs` 固定样式/Letter section，不输出 headers/footers/comments/footnotes/hyperlinks；`docx/ingest.rs` 不记录图片原始位置 | 用户对图文混排 Word 稿件导出 DOCX 时：图片全部移到文末、页眉页脚/超链接/脚注/批注丢失；原生 writer XML 形状变化会导致媒体恢复失败 | 中-高（输出保真度，用户可感知）；适合作为产品限制/重构项，不宜仅当内部债 |
| **R-13** | **原生引擎全局互斥 + EPUB 导出整书内存驻留 + workspace 历史无压缩** | `[事实]` `packages/core/rust/src/epub/workers.rs:9-13`（`ADMISSION` 在全部 EPUB/DOCX/PDF/编辑 pyfunction 整个调用期持有）；`epub/export.rs:1006-1046`（`resource_pages`/`prepare` 一次性读入所有资源并生成全部输出）；`editing/publication.py:22-42,283-291`、`workspace.py`（每个 publication 存 before/after 图片，`_records` 读取全部 publication JSON；revision 对象/缓存随历史线性增长） | 单进程内多个书并发导入/导出被串行化；大书 EPUB 导出峰值内存约数倍书大小（Python 状态 + JSON + Rust DOM/输出）；长寿命工作区/发布历史查询变慢；影响吞吐与内存，不直接损坏数据 | 中（性能/扩展性）；未做 profiling |
| **R-14** | **SQLite 历史时间排序依赖本地偏移文本 + 每次新连接 `quick_check`** | `[事实]` `storage/sqlite.py:895` 用 `datetime.now().astimezone().isoformat()` 写历史时间戳，`:950`/`:998` 按文本 `created_at` 排序；事件用 UTC（`:1243`）；`:279` 每次新连接 `PRAGMA quick_check`，Desktop `storage_for` 每次新建（`local_backend.py:357-383`） | 夏令时/时区切换或不同偏移的时间戳按字典序可能错序（人工与自动修订交织时显示/读取顺序异常）；每次数据访问的完整性检查增加延迟（项目/章节多时明显） | 中/低-中；本地未复现，由代码推导 |
| **R-15** | **Desktop 更新/备份恢复的跨语言契约脆弱** | `[事实]` Rust `migration/backup.rs` 写 `MANIFEST.json`/`.upgrade-attempt.json`，Python `updates.py:191-303,380-715` 独立读取/校验/恢复/清理，常量与 schema 版本在两侧各自维护；未发现跨语言 fixture 测试（Rust 测试读 Rust 快照，Python 测试自造快照） | 任一侧字段/路径/阶段名变化而未同步，用户升级/回滚的首次启动备份恢复可能失败或拒绝启动；这是数据安全单点 | 中-高（升级关键路径）；建议优先补 fixture 互操作测试 |
| **R-16** | **Web 删除/导出保留与任务状态大量依赖 PostgreSQL/Redis 语义；默认无服务测试只覆盖 fake** | `[事实]` `apps/api/tests/conftest.py:38-43`、`test_storage_pg_session_lock.py` 等 fake；`export_retention.py`、`workers/recovery.py`、`storage_pg.py` 使用 session/xact advisory lock 与事务语义 | 锁顺序/连接释放/迁移并发/恢复竞争等 bug 无法在默认测试中发现；CI 集成步骤开启但需要真实 PG/Redis 服务；`LocalBackend` 与 PG 语义分歧（如导出 admission 去重仅 PG 有：`adapters.py:220-248` vs `local_backend.py:978-995`；Desktop 删除有 tombstone 而 Web 无） | 中；作为质量风险与测试策略缺口 |

> 其他值得注意但影响较低的问题：Desktop 的 `_export_leases`/`_removing_projects`/`ProgressHub` 为进程内存态（依赖单实例锁）；`_HELD_LOCKS` 无显式锁（CPython GIL 前提）；`Job` 恢复的 `updated_at` 字符串相等比较（`recovery.py:60`）依赖驱动格式；`/health` 始终 200；`Settings` 模块导入时读取环境变量；`queue._pools` 不关闭；`source_upload.UploadedSource.fields()`/`model_registry` 使用 ambient `current_context()`。详见债务清单。

### D.7 架构风险矩阵（快速浏览）

| 编号 | 类别 | 可能性 | 影响 | 当前状态 | 优先级 |
| --- | --- | --- | --- | --- | --- |
| R-01 | 安全/部署 | 中（仅暴露且未设 token 时高） | 高 | 代码事实；默认 Compose 可见 | **P0/高**（若运行 Web） |
| R-02 | 计费/用量 | 低-中（外部 SDK 共享 client 时） | 中-高 | 逻辑推断；未复现 | 高（条件性） |
| R-03 | 质量/成本 | 中-高（provider 波动时） | 中 | 代码路径事实 | 高 |
| R-04 | 数据丢失 | 低-中（删除时崩溃/磁盘错误） | 高 | 代码事实 | 高 |
| R-05 | 供应链安全 | 低-中 | 高 | 代码事实 | 高（若启用插件） |
| R-06 | 凭据泄露 | 低-中（需 token/XSS） | 高 | 代码事实 | 中-高 |
| R-07 | 数据一致性 | 低-中（阶段间隙/未来调用） | 中-高 | 部分事实、部分推断；API 常规路径有锁保护 | 中 |
| R-08 | 死锁 | 低（暂无已知路径） | 高 | 代码事实（潜在） | 中 |
| R-09 | 资源耗尽 | 中（多项目并发时） | 中 | 代码事实 | 中 |
| R-10 | 资源/取消 | 中 | 中 | 代码事实 | 中 |
| R-11 | 缓存/成本 | 中（SDK+pipeline 同缓存时） | 中 | 代码事实 | 中 |
| R-12 | 输出保真度 | 高（DOCX 导出含图/页眉等时） | 中-高 | 代码事实 | 中-高（产品决策） |
| R-13 | 性能/内存 | 中 | 中 | 代码事实（模式）；未度量 | 中 |
| R-14 | 数据展示顺序/性能 | 低-中 | 中/低 | 代码事实 | 中-低 |
| R-15 | 升级数据安全 | 低-中 | 高 | 代码事实；缺跨语言测试 | 高（测试优先） |
| R-16 | 质量保障 | 高（默认本地跳过） | 中-高 | 代码/测试事实 | 中-高 |

---

## E. 事实 / 推断 / 建议汇总

### E.1 主要事实（本报告已由代码/配置直接核实）

- 技术栈、入口、目录、核心调用链、格式/PDF/编辑/LLM/存储/前端的结构与关键符号位置见 A/B 各节。
- 四条核心数据路径的持久化与身份机制：`source_sha256` 绑定全书状态；`manifest.json` 初始化最后提交；`usage-pending.json` 两阶段账本；`autofix/index.json` 先写索引后改正式译文；workspace revision/publication 内容寻址 + approval digest。
- 规模与测试静态度量见 §0；死代码模块（约 613 行）无生产导入；空 target 回退/agent 吞错/`Orchestrator.run_steps` 锁间隙/Web 删除非原子/插件无签名清单/凭据 reveal/缓存双布局/DOCX 后处理等均有明确代码位置（见 C/D）。
- 未运行测试/构建；所有测试数量为静态计数；PG/Redis 集成在默认本地环境会跳过。

### E.2 主要推断（待运行验证）

- R-02 用量双计、R-03 术语漏抽后果、R-07 阶段间隙编辑覆盖、R-08 跨实例 PG 锁自死锁可达性、R-09 并发资源压力、R-13 大书内存峰值、R-14 时区排序错序、前端 `chapterIssues` 过期等属于逻辑推断/条件性风险，未通过实际运行复现。
- 多个静态 SCC 大多由 `wenyi_core/__init__.py` 懒加载公共入口、TYPE_CHECKING 与局部导入导致，并不自动等价于运行期循环导入；未运行测试确认导入健康。

### E.3 建议主线（详细见 `refactoring-roadmap.md`）

1. **先处理安全/数据完整性关键项（M1/L1 高优先）**：Web 鉴权/签名 fail-closed（R-01）、BabelDOC 插件发布信任（R-05）、术语抽取失败不可 checkpoint（R-03）、用量协调器共享 client 修复（R-02）、Web 删除墓碑化（R-04）、canonical 缓存布局（R-11）、空 target 语义统一（R-07 相关/DOCX）。
2. **补关键测试与契约（跨语言/真实 PG/Redis/打包 WebView）**，特别是 R-15 的 Rust↔Python 备份 fixture、R-08 真实锁与 R-02/R-03 回归测试。
3. **再做结构性重构**：单锁 `run_steps`（L3）、ReviewRunStore 回到 Storage 端口（L4）、锁/事务契约统一、拆分 `LocalBackend`/`SqliteStorage`/`ReviewChunkService` 等大单元、清理死 EPUB 模块与重复 fixer 逻辑、统一 LLM JSON 修复策略与缓存身份常量。
4. **避免**为行数而删抽象/引入新框架；保持现有强项：薄 `Orchestrator` façade、边界测试（含明确豁免清单）、离线 `FakeClient` + 多浏览器 E2E + 架构测试、显式 ports/context 与私有 loopback 安全边界、备份先行更新。

---

## F. 关键证据索引（便于后续复核）

| 主题 | 代码/测试 |
| --- | --- |
| 架构边界与公开 API | `AGENTS.md`、`docs/development/architecture.md`、`packages/core/wenyi_core/__init__.py`、`pipeline/orchestrator.py`、`packages/core/tests/test_architecture_boundaries.py`、`test_orchestrator_contract.py` |
| 翻译/检查点/用量 | `pipeline/translate/translation.py`、`translation_batch.py`、`precision.py`、`precision_records.py`、`pipeline/run/runtime_usage.py`、`storage/run_store.py:722-768`、`storage/sqlite.py:1156-1193`、`storage_pg.py:686-722`、`tests/test_runtime_usage.py` |
| Review/Autofix | `pipeline/review/{review_workflow,review_rounds,review_chunks,review_results}.py`、`steps/agents/{reviewer,review_loop,review_actions,review_fixer,review_arbiter}.py`、`review/{session,evidence,run_store,conflicts,models,presentation}.py`、`pipeline/autofix/{review_autofix,autofix_candidates,autofix_plan,autofix_publish,autofix_verification}.py`、`tests/test_review_*.py`、`test_orchestrator_review.py` |
| 提示词/i18n | `i18n/prompts.py`、`i18n/policy/{models,resolver,overrides,registry,tasks}.py`、`i18n/genres.py`、`i18n/languages.py`、`i18n/data/**`、`pipeline/run/language_policies.py`、`tests/test_prompt_cache_prefix.py`、`test_i18n.py` |
| 术语 | `glossary/{store,notes,rendering,resolver,anki}.py`、`steps/agents/{glossary_extractor,glossary_note,note_tools}.py`、`steps/terms.py`、`pipeline/translate/glossary_notes.py`、`tests/test_glossary*.py` |
| LLM | `llm/{base,transport,configuration,registry,operations,operation_names,routing,router,retrying,limits,usage,connection,connectivity,json_parser}.py`、`llm/providers/*`、`tests/test_llm_*.py`、`test_usage.py`、`test_routing_resume.py` |
| 存储/后端/桌面 | `storage/{protocol,file,run_store,sqlite,artifacts,locks,chapter_publication,workspace,precision_archive}.py`、`wenyi_backend/{application,context,execution/*,workers/*,routers/*}.py`、`apps/api/wenyi_api/{main,adapters,dal,storage_pg,export_retention,queue,workers/*,db/*}.py`、`apps/desktop/backend/wenyi_desktop/{desktop,main,local_backend,local_runtime,local_credentials,updates,babeldoc_plugin,plugin_packages,workflow_child}.py` |
| 格式/Rust/编辑 | `formats/{documents,book_export}.py`、`formats/ingest/*`、`formats/assemble/*`、`formats/markup/*`、`formats/pdf_bridge/*`、`editing/*`、`text/{units,richtext,editor,markers,alignment/*}.py`、`packages/core/rust/src/**`、`tests/test_{epub,docx,pdf,html,ingest,assemble,editing,editor,workspace_publication}*.py` |
| 前端/桌面宿主/CI | `packages/ui/src/{App.tsx,api/client.ts,api/types.ts,lib/http.ts,lib/ws.ts,lib/projectQuery.ts,platform/*,routes/manifest.tsx,i18n/*}`、`apps/web/src/*`、`apps/desktop/frontend/src/*`、`apps/desktop/src/*`、`packages/shared-schema/src/*`、`scripts/**`、`.github/workflows/*.yml`、`pyrightconfig.json`、`packages/core/tests/test_release_packaging.py` |
