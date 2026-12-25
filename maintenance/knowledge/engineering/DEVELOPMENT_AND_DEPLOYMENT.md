# 开发、构建与部署

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

本文记录开发环境、依赖、构建、容器、数据库迁移、环境变量、日志监控、发布/版本与 CI/CD 概览。所有命令均为**文档/配置中记载**的用法，本次调查未执行构建、测试或服务；测试与 CI 细节以另行编写的 `TESTING_AND_CI.md` 为准。

## 1. 工具链与版本（`VERIFIED`，来自配置）

| 领域 | 要求/版本 | 证据 |
| --- | --- | --- |
| Python | `requires-python >=3.10`；`.python-version` 为 `3.12`；CI 矩阵 3.10 与 3.12 | `pyproject.toml`、`.python-version`、`.github/workflows/tests.yml` |
| Python 包管理 | `uv`（workspace 含 `packages/core`、`packages/cli`、`packages/backend`、`apps/api`、`apps/desktop/backend`；根项目 `package=false` 不安装） | `pyproject.toml` |
| Python 运行时依赖 | core 自带 PyO3 扩展；backend：`fastapi>=0.115`、`python-multipart>=0.0.9`；api：`uvicorn[standard]>=0.30`、`psycopg[binary]>=3.2`、`psycopg-pool>=3.2`、`arq>=0.26`、`redis>=5.0`；desktop：`uvicorn[standard]>=0.30`、`keyring>=25`；cli：`typer>=0.12`、`rich>=13.7`、`python-dotenv>=1.0` | 各 `pyproject.toml` |
| 开发依赖组 | `hatch-vcs>=0.5`、`httpx2>=2.13`、`pre-commit>=3.7`、`python-docx>=1.2.0`、`ruff==0.17.6`、`pytest>=8`、`pytest-rerunfailures>=14`、`pytest-xdist>=3`、`tomli>=2`、`pyright==1.1.414` | 根 `pyproject.toml [dependency-groups].dev` |
| Node / pnpm | `engines.node ^26.13.0`、`pnpm ^9.15.9`（`packageManager pnpm@9.15.9`）；lockfile v9 | `package.json`、`pnpm-workspace.yaml` |
| 前端 | React 19、React Router 7、TanStack Query 5、Vite 8、Tailwind 3、Sonner、Playwright；`browserslist` 含 `safari >= 15.4`；TS 根 5.9 / web 与 desktop 7.0 两套大版本 | `package.json`、各 `package.json`、同伴前端审计 |
| Rust | Core native crate `wenyi-core-native`：edition 2021、`rust-version 1.89`、PyO3 abi3-py310、cdylib `_epub_native`、rayon/lopdf/quick-xml/zip 等，独立 workspace；Desktop：Tauri 2、`rust-version 1.89`，根 `Cargo.lock` | `packages/core/rust/Cargo.toml`、`apps/desktop/Cargo.toml` |

**原生扩展是安装时必需项**：`packages/core/hatch_build.py` 在每次 wheel/sdist 构建时编译 `_epub_native`，缺少 `cargo`/`rustc` 会提前失败（`VERIFIED`，见同伴格式审计）。Desktop 打包时 `scripts/dev/desktop_sidecar.py` 生成独立 PyInstaller **onedir** 引擎（含 prompt/i18n 资源、provider 模块、tokenizer 词表与凭据后端；排除 CLI、Web API、PG/Redis/Arq 与 BabelDOC），BabelDOC 为单独下载的进程隔离插件。

## 2. 本地开发环境（文档记载，未执行）

- **安装**：`uv sync --locked` 仅选 CLI/Core；完整 Python workspace 用 `uv sync --locked --all-packages --group dev`；前端 `pnpm install --frozen-lockfile`。之后 Python 命令用 `uv run --no-sync ...`，避免重新同步回默认包集合而移除 API 依赖（`AGENTS.md`、`docs/development/web.md:7-18`）。Desktop 源码开发另见 `docs/development/desktop.md:8-53`：`uv sync --locked --package wenyi-desktop --group dev`、`pnpm install --frozen-lockfile`、`pnpm desktop`（可加 `--data-dir <临时根>`）；Rust 测试用 `cargo test --locked --manifest-path apps/desktop/Cargo.toml`；直接 `cargo` 构建前需先 `pnpm -C apps/desktop/frontend build`。沙箱禁止写用户级 uv 缓存时可设 `UV_CACHE_DIR=/tmp/wenyi-uv-cache`（不要改 `HOME`）。
- **`justfile` 配方**（`justfile`）：`setup`（uv sync + pnpm install）、`test *paths`（`pytest -q -n auto`）、`core`（Core 测试目录）、`web`（web typecheck+build）、`desktop`（Desktop 后端 pytest + desktop 前端 typecheck+build）、`lint`（Ruff check 覆盖 core/cli/backend/api/desktop backend/scripts）、`fmt`（Ruff format）。`just desktop`/`just web` **不包含** E2E、schema/token 检查、边界测试或 `cargo test`（同伴审计）。
- **根 `pnpm` 脚本**（`package.json`）：`dev:web`、`build:web`、`dev:desktop-ui`、`build:desktop-ui`、`dev:api`（`uv run uvicorn wenyi_api.main:app --reload --port 8000`）、`dev:worker`、`desktop`/`desktop:build`、`docs:dev`/`docs:build`/`docs:preview`、`test:frontend-boundaries`、`gen:schema`/`check:schema`、`gen:tokens`/`check:tokens`。
- **Web 本地四进程**（`docs/development/web.md:20-63`）：`docker compose -p wenyi-dev -f deploy/docker-compose.yml -f deploy/docker-compose.dev.yml up -d postgres redis` 起仅绑定 `127.0.0.1` 的 PG 5432/Redis 6379；环境设 `DATABASE_URL/REDIS_URL/DATA_DIR/WENYI_CONFIG`（可选 `WENYI_API_TOKEN`、`WENYI_CORS_ORIGINS`）；分别运行 API、`arq wenyi_api.workers.WorkerSettings`、`arq wenyi_api.workers.ExportWorkerSettings`、`pnpm -C apps/web dev`（Vite 5173，代理 `/api` 与 `/ws`）。`MOCK_API=1` 与 `MOCK_SCENARIO=<id>` 可用共享 fixtures 模拟 API/WS；`VITE_MOCK_PLATFORM=1` 替换整个平台服务（Web 与 Desktop UI 均支持）。Mock 不证明认证、事务、队列恢复或解析器可用。
- **常用验证命令（文档列出的用法，未执行）**：`uv run --no-sync ruff check packages/core packages/cli packages/backend apps/api apps/desktop/backend scripts`；`... ruff format --check ...`；`uv run --no-sync pytest -q -n auto`（全量，`AGENTS.md` 称全量并行约 80–120 秒）；`-m "not integration"`；集成测试需 `WENYI_TEST_DATABASE_URL` 与 `WENYI_TEST_REDIS_URL`（隔离服务，`-n 2 -m integration apps/api/tests`）；`pnpm check:schema`；`pnpm -C apps/web typecheck && pnpm -C apps/web build`；`pnpm -C apps/web test:e2e`（Playwright Chromium，mock HTTP/WS）；共享 UI 改动需两端验证并跑 `pnpm test:frontend-boundaries`；`git diff --check`。`.pre-commit-config.yaml` 仅运行 Ruff check（带修复）与 format。

## 3. 契约与令牌生成（`VERIFIED`）

- **OpenAPI → TypeScript**：`scripts/contract/schema.mjs` 用离线 OpenAPI 生成两个声明文件：`scripts/contract/export_openapi.py` → `wenyi_backend.schema_export.build_schema()` → `packages/shared-schema/src/api.d.ts`；`scripts/contract/export_desktop_openapi.py`（`PYTHONPATH=packages/core:packages/backend:apps/desktop/backend`）→ `packages/shared-schema/src/desktop.d.ts`。脚本调用 `uv run --no-sync python ...` 管道给 `openapi-typescript`，输出到临时目录，`--check` 归一化 CRLF 后逐字节比较，`--write` 覆盖。`pnpm check:schema` 在 CI `web` job 执行。`scripts/contract/openapi_snapshot.py` 用于 PR 判断是否需要 E2E。
- **已知缺口**：`/desktop/updates/*` 与 `/desktop/plugins/babeldoc*` 设 `include_in_schema=False`，Desktop 前端手写相关类型/路径；`desktop.d.ts` 仅 11 个 path；响应无运行时校验；IPC 命令名/参数无生成契约（TD-29，见 `SECURITY_REVIEW.md`）。
- **设计令牌**：`scripts/style/tokens.mjs` 从 `packages/ui/src/index.css` + `packages/ui/tailwind.preset.js` 生成中英双语令牌文档；`pnpm check:tokens` 检测漂移。
- **其它脚本**：`scripts/dev/`（`desktop.mjs` 版本解析/前端构建/`cargo run --locked` 或 sidecar+Tauri 打包、`desktop_sidecar.py`、`desktop_entry.py`、`cli_entry.py`、`desktop_pe.py`、`desktop_installer_smoke.py`、`language_catalog.py`、`e2e_spec_timings.py`）；`scripts/release/`（`release_version.py`、`package_release.py`、`desktop_updates.py`、`update_changelog.py`、`check_wheel_resources.py`、`check_backend_packages.py`、`check_mineru_cli.py`、`core_native_notices.py`、`smoke_document_formats.py`）。

## 4. Docker 与 Compose

### 4.1 镜像（`VERIFIED`：`docker/Dockerfile.api`、`Dockerfile.web`、`docker/nginx.conf`、`docker/logging.json`）

- **`Dockerfile.api`**（共享 API/worker 镜像，target `api | worker`）：`python:3.12-slim` 构建阶段安装 `ca-certificates curl gcc libc6-dev` 与 rustup（编译 Core 原生扩展），用 `uv sync --no-cache --frozen --package wenyi-api --no-dev --no-editable`，用 `SETUPTOOLS_SCM_PRETEND_VERSION=${WENYI_VERSION:-0.0.0+docker}` 注入版本（Docker 上下文排除 `.git`）；构建期断言 `wenyi_desktop`、`wenyi_cli`、`keyring`、`PyInstaller` 均未安装并预热 tiktoken 编码。运行阶段只复制 `.venv`、`config.yaml`、`logging.json`；`api` EXPOSE 8000，CMD `uvicorn wenyi_api.main:app --host 0.0.0.0 --port 8000 --log-config logging.json`；`worker` CMD `arq wenyi_api.workers.WorkerSettings`（compose 对 `export-worker` 覆盖为 `ExportWorkerSettings`）。构建参数 `UV_DEFAULT_INDEX`、`UV_IMAGE`（默认 `ghcr.io/astral-sh/uv:0.12.15`）、`DEBIAN_MIRROR`。
- **`Dockerfile.web`**：`node:26-slim` 构建阶段按 `package.json` 的 `packageManager` 安装 pnpm，`pnpm --filter @wenyi/web... install --frozen-lockfile`，`pnpm -C apps/web run build`；运行阶段 `nginx:alpine`，复制 `docker/nginx.conf` 与 `apps/web/dist`，EXPOSE 80。
- **`nginx.conf`**：`upstream wenyi_api` 使用 Docker DNS `resolver 127.0.0.11 valid=5s` + `server api:8000 resolve`（需要 Nginx ≥1.27.3）；`/` SPA 回退 `index.html`；`/api/` 反向代理去掉前缀，`client_max_body_size 100m`；`/ws/` 升级 WebSocket，`proxy_read_timeout 86400`。
- **`docker/logging.json`**：`wenyi_core.observability.JsonFormatter` 输出到 stderr，root 级别 INFO，`service=wenyi-api`。
- **`Dockerfile.*.buildx`**：可选缓存构建变体，配合 `deploy/docker-compose.buildx.yml`（`docs/development/web.md:264-278`）。

### 4.2 `deploy/docker-compose.yml` 服务、端口、卷与依赖（`VERIFIED`）

| 服务 | 镜像/构建 | 命令 | 端口 | 卷 | 依赖/健康检查 |
| --- | --- | --- | --- | --- | --- |
| `postgres` | `postgres:16` | 默认 | 不发布 | `pgdata:/var/lib/postgresql/data` | `pg_isready -U wenyi -d wenyi`（5s 间隔） |
| `redis` | `redis:7-alpine` | `redis-server --appendonly yes` | 不发布 | `redisdata:/data` | `redis-cli ping` |
| `api` | 构建 `docker/Dockerfile.api` target `api` | 默认（uvicorn） | `8000:8000` | `data:/data`；`${WENYI_CONFIG_FILE:-../config.yaml}:/app/config.yaml:ro` | 依赖 postgres/redis `service_healthy` |
| `worker` | 同镜像 target `worker` | `arq wenyi_api.workers.WorkerSettings` | — | 同 api | 同上 |
| `export-worker` | 同镜像 target `worker` | `arq wenyi_api.workers.ExportWorkerSettings` | — | 同 api | 同上 |
| `web` | 构建 `docker/Dockerfile.web` | 默认（nginx） | `8080:80` | — | `depends_on: api`（无健康条件） |

- 公共锚点 `x-app`：`env_file: .env`；环境强制 `DATABASE_URL=postgresql://wenyi:wenyi@postgres:5432/wenyi`、`REDIS_URL=redis://redis:6379/0`、`DATA_DIR=/data`、`WENYI_CONFIG=/app/config.yaml`；`restart: unless-stopped`。Postgres 凭据 `wenyi/wenyi` 为开发默认值。`.env.example` 提供变量模板（模型/MinerU key 留空；`WENYI_API_TOKEN=` 空；`WENYI_CORS_ORIGINS=*`；可选镜像源与 `WENYI_VERSION`）。启动命令文档：`cd deploy && cp ../.env.example .env && docker compose up -d --build`（`docs/guide/web.md` 有更完整步骤）。
- **开发叠加** `deploy/docker-compose.dev.yml`：仅给 postgres/redis 发布 `127.0.0.1:5432` 与 `127.0.0.1:6379`。
- **安全注意（详见 `SECURITY_REVIEW.md`）**：默认 token 为空时 API/WS 无鉴权且队列签名退化；Redis 无密码；API 8000 直接发布；Web 容器只依赖 `api` 启动（无 healthcheck）；Compose 不配置 TLS、无多用户授权；`.env` 同时注入全部容器（export worker 也会拿到模型/MinerU key，尽管不需要）。公开部署需按 `docs/guide/web.md#authentication-and-network` 配置 token、显式 CORS 源、反代 TLS 与网络隔离。
- **数据备份**：PG 是唯一可变 Web 状态；`data` 卷存上传原文/解析缓存/导出产物；`redisdata` 仅队列/实时进度/计数器，不是账本。备份需在停止 API/worker 后做 PG 逻辑 dump + `data` 归档（`docs/guide/web.md`，运维手工流程，无内建原子备份）。

## 5. 数据库迁移与启动重建（`VERIFIED`）

- **Web（PostgreSQL）**：`apps/api/wenyi_api/db/schema.sql` 定义当前 schema；`db/migrations.py` 的 `Migration` 记录（v1 基线、v2 删废弃列、v3 部分索引）由 `run_migrations(conn)` 在调用方事务中按序执行；`init_pool` 在 `pg_advisory_xact_lock(hashtextextended('wenyi:schema',0))` 下执行，失败关闭连接池并抛出。迁移记录版本高于代码 `LATEST_VERSION` 时拒绝启动。v3 的大表索引可在升级前手工 `CREATE INDEX CONCURRENTLY`，启动会跳过已存在索引名（`docs/development/web.md:161-165`）。
- **启动顺序**：`PostgresRepository.start()` → `init_pool(migrate=True)`（迁移）→ `rebuild_saved_settings`（见 `BACKEND_COMPONENTS.md` 3.4）。API lifespan 与两类 worker 的 `startup` 都调用 `start()`；workflow 子进程以 `migrate=False` 启动，不执行迁移/重建。并发启动由 schema 与 settings advisory 锁串行化。
- **Desktop**：目录库 `catalog.sqlite3` 以 `PRAGMA application_id=0x57594454`、`user_version=2` 识别，`catalog.initialize` 只接受当前格式或空文件（拒绝任何已填充/旧格式库，不迁移）；项目 `state.sqlite3` 的 `user_version`（当前 3）惰性升级在 `.schema.lock` 下执行，遇到更新版本抛 `SchemaTooNew` 并映射 409 `project_schema_too_new`。旧 Desktop 数据仅在启动时只读检测并打印指引；显式项目导入只接受带 `project.json` schema 2 的当前格式。
- **重建的运维含义**：启动会改写旧配置文档并写入 `configuration_backups`，因此升级前应备份 PG；worker 需要 DDL/DML 权限。

## 6. 环境变量目录（仅名称与用途，不含任何真实值；`VERIFIED` 来自代码/配置）

| 变量 | 使用位置 | 用途/默认 |
| --- | --- | --- |
| `DATABASE_URL` | `apps/api/wenyi_api/config.py` | PG DSN，默认 `postgresql://wenyi:wenyi@localhost:5432/wenyi`；`postgres://` 前缀会规范化 |
| `REDIS_URL` | 同上、`queue.py`、`telemetry.py`、`metrics.py` | Redis DSN，默认 `redis://localhost:6379/0` |
| `DATA_DIR` | 同上 | Web 文件根（上传、缓存、导出），默认 `./data` |
| `WENYI_CONFIG` | 同上 | 引导配置文件路径，默认 `config.yaml`（Compose 中为 `/app/config.yaml`，只读挂载） |
| `WENYI_API_TOKEN` | API `config.py`、Desktop 父进程注入 | Web：启用共享 Bearer token 的密钥，默认空=不启用；Desktop：每次启动由原生父进程生成的随机 token；同时是 Arq HMAC 密钥 |
| `WENYI_REQUIRE_TOKEN` | API `config.py` | 配置了 token 时是否强制校验；默认 true，仅 `0/false/no/off` 关闭 |
| `WENYI_CORS_ORIGINS` | `apps/api/wenyi_api/main.py` | 逗号分隔允许源，默认 `*` |
| `WENYI_DB_POOL_MAX_SIZE` | API `config.py`、`db/pool.py` | 共享 PG 连接池上限，默认 16 |
| `DEEPSEEK_API_KEY`、`OPENAI_API_KEY`、`OPENROUTER_API_KEY`、`GEMINI_API_KEY`、`ORCAROUTER_API_KEY`、`MINERU_API_KEY`（以及自定义 provider 的 `api_key_env` 指定名） | `.env.example`、core provider 配置、`pdf_reader` | 模型/MinerU 凭据，仅从环境读取；CLI 另可从配置旁 `.env` 补充缺失项 |
| `WENYI_TEST_DATABASE_URL`、`WENYI_TEST_REDIS_URL` | `apps/api/tests/conftest.py` 等 | 启用真实 PG/Redis 集成测试；缺失则跳过相应用例 |
| `WENYI_LOG_FORMAT` | `wenyi_core.observability` | `json` 选择 JSON 日志（Docker 已固定 JSON 配置） |
| `WENYI_LOG_MAX_BYTES`、`WENYI_LOG_BACKUP_COUNT` | 同上 | 文件日志轮转参数 |
| `WENYI_DESKTOP_PYTHON` | `scripts/dev/desktop.mjs`、Rust debug 启动路径 | 仅 debug 指定替代开发解释器 |
| `WENYI_DESKTOP_VERSION` / `WENYI_DESKTOP_ENGINE_VERSION` | 原生父进程→引擎环境、`main.verify_version_handshake`、`updates.py` | shell/engine 版本握手；缺失时仅警告；不匹配抛 `VERSION_MISMATCH` |
| `WENYI_DIAGNOSTICS_PROTOCOL=1`、`WENYI_DIAGNOSTICS_LOCAL`、`WENYI_DIAGNOSTIC`/`WENYI_READY`/`WENYI_FAILED`/`WENYI_NOTICE`/`WENYI_OWNER` | Desktop 私有管道协议 | 诊断/就绪/失败/通知/所有权握手，非用户配置 |
| `WENYI_BABELDOC_TOKEN` | `babeldoc_plugin.child_environment` | 每次启动随机生成的 bridge 子进程 bearer token（内部） |
| `WENYI_UPDATE_REPO` | `apps/desktop/build.rs`、更新器 | 更新仓库 `owner/repo`（构建期）；缺省沿用上游 `BigDawnGhost/wenyi`（TD-06） |
| `WENYI_UPDATER_PUBLIC_KEY` | 构建期注入（`scripts/dev/desktop.mjs`、`build.rs`） | Tauri 更新签名公钥；缺失/非稳定版时更新器为 Manual/Unconfigured |
| `WENYI_BUILD_TAG` / `WENYI_VERSION` | `scripts/release/release_version.py`、Docker 构建参数 | 显式发布标签（必须指向 HEAD、与 hatch-vcs 一致、无 tracked 改动）/Docker 无 Git 元数据时的版本 |
| `WENYI_CONFIG_FILE`、`DEBIAN_MIRROR`、`UV_DEFAULT_INDEX`、`UV_IMAGE`、`NPM_REGISTRY` | `deploy/docker-compose*.yml`、`.env.example` | Compose 配置挂载与构建镜像源，可选 |
| `MOCK_API`、`MOCK_SCENARIO`、`VITE_MOCK_PLATFORM`、`VITE_MOCK_SCENARIO` | `apps/web/vite.config.ts`、`docs/development/web.md` | 仅开发/演示的 API 与平台 mock |
| `SETUPTOOLS_SCM_PRETEND_VERSION` | `docker/Dockerfile.api` | 仅 Docker 构建期设置版本；`release_version.py` 明确拒绝该覆盖 |

## 7. 日志、诊断与监控（`VERIFIED` 配置/代码，运行效果 `INFERRED`）

- **日志**：`configure_logging(service=...)`（API=`wenyi-api`，Desktop=`wenyi-desktop`）；`JsonFormatter` 字段包含 `request_id`/`run_id` 等上下文；Docker logging.json 强制 JSON；`/health` 不打日志之外的诊断。请求 ID 通过 `X-Request-ID` 返回，5xx 另有 `X-Error-ID`；404 等未捕获异常在 `RequestContextMiddleware` 记录方法/路径并再抛。
- **指标**：`GET /metrics`（受 token 保护）文本格式暴露 `wenyi_tasks_total`、`wenyi_llm_retries_total`、`wenyi_task_cancel_drains_total`、`wenyi_queue_depth`；存储不可用返回 503。未内置 Prometheus 抓取器，需 scrape token。指标是运维观测，不是计费/用量账本。
- **健康**：`GET /health` 未鉴权、始终 200，DB 失败时 `{"status":"ok","db":"unavailable"}`；仅能区分 API 进程存活，不能作为 DB 故障探针。
- **WebSocket 进度**：`/ws/projects/{pid}/progress`（详见 `BACKEND_COMPONENTS.md` 3.9、`FRONTEND_ARCHITECTURE.md`）；30s 心跳，客户端 60s 静默重连。
- **Desktop 诊断**：本地 `<data-root>/logs/`，单条 16 KiB、文件 10 MiB/总量 200 MiB、保留 7 天；事件/字段白名单、HMAC 关联；原生导出包带 `manifest.json`；详见 `DESKTOP_COMPONENTS.md` 与 `SECURITY_REVIEW.md`。

## 8. 版本、发布与更新制品（`VERIFIED` 文档/脚本，未执行）

- **版本身份**：Python 各包动态版本由 `hatch-vcs` 从 Git tag 生成；`scripts/release/release_version.py` 用同一 setuptools-scm 源解析并输出 Python 版本、SemVer（native）与 bundle 版本。规则：`vMAJOR.MINOR.PATCH`（可带 `aN/bN/rcN`）；拒绝 epoch/post/local/dev 标签、超过三段、超过 Windows 安装器上限 `255.255.65535`；显式 `WENYI_BUILD_TAG` 必须存在、指向 HEAD、与 Python 元数据一致、无 tracked 修改；拒绝 `SETUPTOOLS_SCM_PRETEND_*`/`HATCH_VCS_PRETEND_*` 覆盖（Docker 构建在 `SETUPTOOLS_SCM_PRETEND_VERSION` 下单独设置）。`v1.2.3rc1` → Python `1.2.3rc1`、native `1.2.3-rc.1`（`docs/development/releasing.md`）。
- **Desktop 构建**：`pnpm desktop:build`（可设 `WENYI_BUILD_TAG=v1.2.3`）；`scripts/dev/desktop.mjs` 构建前端、调用 `desktop_sidecar.py` 生成 PyInstaller onedir 引擎，再用 Tauri 打包（叠加临时版本/更新配置与 `tauri.bundle.conf.json`）。`tauri.conf.json` 的 bundle 默认关闭，打包产物含 LICENSE/第三方声明与 sidecar 目录；CSP 禁止外连脚本，`connect-src` 允许 loopback；无 Tauri capability 权限授予主窗口（同伴审计）。
- **制品命名**（`docs/development/releasing.md`）：`wenyi-desktop-<version>-<platform>-<arch>.<ext>`；`linux-x64`：AppImage/deb/rpm + AppImage `.sig`；`windows-x64`：NSIS `.exe` + `.sig`；`macos-arm64/macos-x64`：dmg + `.app.tar.gz` 及 `.sig`；校验和 `wenyi-desktop-SHA256SUMS.txt`；CLI 制品为 `wenyi-cli-<version>-<platform>-<arch>.zip` + `wenyi-cli-SHA256SUMS.txt`（保留 Unix 可执行位）。版本解析/收集由 `scripts/release/package_release.py` 严格校验版本、架构与完整格式集合，不重命名旧输出。
- **更新签名**：Tauri updater 公钥编译期嵌入（`WENYI_UPDATER_PUBLIC_KEY`），私钥/口令由维护者保管在仓库外（`tauri signer generate --write-keys`）；`latest.json` 最后发布；`scripts/release/desktop_updates.py` 校验签名/key id/版本。**不做** Windows/macOS OS 代码签名或 notarization（文档明确）。更新器仅在 debug-off、有公钥、稳定 SemVer 且支持的平台/安装形态下为 Automatic，其余为 Manual/Unconfigured（同伴审计）。
- **发布工作流**（`.github/workflows/`）：`desktop.yml`（push main / PR paths / workflow_dispatch / release published）：plan 矩阵、PR 打包与测试（tier 视改动而定）、release 构建 4 平台资产、写 checksums、最后发布 `latest.json`（仅当存在 `.sig`）；`build.yml`（CLI PyInstaller 单文件构建，非 PR 覆盖 5 平台，发布资产与校验和）；`publish-pypi.yml`（release published / manual / PR 限路径）：校验版本与打包/许可证测试，构建 Core/CLI sdist/wheel + cibuildwheel Core wheels（`cp310-*`，5 平台），仅稳定 release 且仓库为 `BigDawnGhost/wenyi` 时可信发布到 PyPI；`docs.yml` 构建 VitePress 文档并部署 Pages（同上仓库 guard）。

## 9. CI/CD 工作流概览（详见 `TESTING_AND_CI.md`；`VERIFIED` 触发器和步骤摘要）

| 工作流 | 触发 | 主要门禁（按同伴审计与源码摘要） |
| --- | --- | --- |
| `tests.yml` | push/PR main、manual、每日 18:00 UTC cron | `changes` 路径过滤；PR 的 `contract` 判断是否需 E2E；`python`（3.10/3.12 + PG16 + Redis7）：CLI 安装冒烟、Rust EPUB 测试、Ruff check/format、Pyright 3.12、离线 pytest（coverage 仅报告）、集成 pytest（`--reruns 1`，Docker proxy 仅 nightly）、构建 wheel 与资源检查；`python-windows` 冒烟（Ruff + 原子/文件存储测试）；`web`：`check:schema`、`check:tokens`、两端 typecheck（src+tests）、build、`test:frontend-boundaries`；`e2e`：Chromium、WebKit、Desktop（Chromium，mock API/WS）；perf 仅 nightly/manual |
| `desktop.yml` | push main、PR、manual、release | 版本解析；Linux/Windows PR 打包/测试（Desktop pytest、Rust nextest、前端 typecheck/build、NSIS/AppImage 等按 tier）；release 构建并发布各平台资产/校验和/`latest.json` |
| `build.yml` | PR 限路径、manual、release | CLI 单文件（PyInstaller）构建、版本/架构/内嵌 native 检查、`--help/--version/languages` 冒烟、发布校验和 |
| `publish-pypi.yml` | release、manual、PR 限路径 | 打包与许可证测试、twine 检查、离线 wheel/sdist CLI 安装冒烟、cibuildwheel、稳定 release 的 Trusted Publishing |
| `docs.yml` | push/PR main、manual | `pnpm docs:build`（含 `node --test docs/.vitepress/docs.test.mjs`）与 Pages 部署 guard |

**已知 CI 缺口**（TD-32，详见 `SECURITY_REVIEW.md`/`STABILITY_REVIEW.md`）：无 JS/TS lint/format、无 Rustfmt/Clippy；Playwright 缓存 key 与 lock 版本可能不一致；Core-only 测试不覆盖 Desktop 打包；无真实打包 WebView 自动冒烟；E2E `retries:1` 与 pytest `--reruns 1` 可能掩盖 flake；macOS 安装器仅 release 构建；`publish-pypi.yml`/`docs.yml` 仍含上游仓库 guard（TD-06）。

## 9.1 工作区包与构建产物速查（`VERIFIED`）

| 工作区成员 | 目录 | 入口/产物 | 依赖与构建 |
| --- | --- | --- | --- |
| `wenyi-core` | `packages/core` | Python 包 `wenyi_core` + 原生扩展 `_epub_native` | 独立构建；`hatch_build.py` 调用 cargo 编译 `packages/core/rust`；sdist 内含原生源码；模板资源在 `wenyi_core/i18n/data/` |
| `wenyi-cli` | `packages/cli` | 控制台脚本 `wenyi = wenyi_cli.main:main`；单文件可执行由 `build.yml` 用 PyInstaller（`scripts/dev/cli_entry.py`）生成 | 依赖 `wenyi-core`、`typer/rich/python-dotenv`；带 `hatch_build.py` |
| `wenyi-backend` | `packages/backend` | 共享 HTTP/服务库，无独立可执行 | 依赖 `wenyi-core`、`fastapi`、`python-multipart`；不依赖 PG/Redis/Arq/keyring |
| `wenyi-api` | `apps/api` | `wenyi_api.main:app`、`wenyi_api.workers.WorkerSettings`、`wenyi_api.workers.ExportWorkerSettings` | 依赖 `wenyi-backend`、`uvicorn[standard]`、`psycopg[binary]`、`psycopg-pool`、`arq`、`redis`；`Dockerfile.api` 只装此闭包 |
| `wenyi-desktop` | `apps/desktop/backend` | `wenyi_desktop.main:main()`（`python -m wenyi_desktop`）；PyInstaller onedir 引擎 | 依赖 `wenyi-backend`、`uvicorn[standard]`、`keyring`；`desktop_sidecar.py` 组装；不装入 Web API/PG/Redis/Arq |
| 前端私有包 | `packages/ui`、`packages/shared-schema`、`apps/web`、`apps/desktop/frontend` | 共享 UI、生成类型、两宿主静态构建 | pnpm workspace；不发布版本；`@wenyi/ui` 通过公开导出面被宿主引用 |

```bash
# 文档记载的常用命令（本次未执行）
uv sync --locked --all-packages --group dev      # 完整 Python 工作区
pnpm install --frozen-lockfile
pnpm gen:schema && pnpm check:schema             # 生成/校验 TS 契约
pnpm gen:tokens && pnpm check:tokens             # 生成/校验设计令牌文档
pnpm desktop:build                               # Desktop 前端 + sidecar + Tauri 打包
pnpm docs:build                                  # 文档测试 + VitePress 构建
docker compose -p wenyi-dev -f deploy/docker-compose.yml -f deploy/docker-compose.dev.yml up -d postgres redis
cd deploy && docker compose up -d --build        # 完整 Web 栈
```

## 10. 开发约定与验证门禁（来自 `AGENTS.md` 与开发文档）

- **分支与提交**：`main` 为唯一长期集成主干；新工作从 `origin/main` 开短期分支、PR 直接合入 `main`；提交信息用 Conventional Commits（如 `fix(glossary): ...`）。破坏性 Git 操作、重写远端历史、推送/提交需明确授权；保留用户已有修改与忽略/未跟踪数据。
- **交付验证（按风险选择，本次未执行）**：Python 改动跑受影响测试 + `ruff check`/`ruff format --check` + `git diff --check`；状态、锁、续跑及跨领域高风险改动跑完整测试集（保留 `-n auto`）；涉及模块边界跑 `packages/core/tests/test_architecture_boundaries.py`，装配/依赖改动同时跑 `test_orchestrator_contract.py`；存储适配变更跑 `test_storage_injection.py` 与对应后端测试；CLI/Core 安装、入口或打包改动在干净环境验证默认安装并构建 sdist/wheel、检查版本与提示词资源（`check_wheel_resources.py` 等）。
- **前端验证**：`pnpm -C apps/web typecheck`、`build`、`test:e2e`（Chromium；可选 `PLAYWRIGHT_PROJECTS=web-webkit`），`apps/desktop/frontend` 同样 typecheck/build/E2E；共享 UI 改动两端验证后运行 `pnpm test:frontend-boundaries`；E2E 需要 Playwright 浏览器，`web.md` 给出安装命令。
- **验证环境约束**：PostgreSQL/Redis 集成测试只用隔离测试服务并通过 `WENYI_TEST_DATABASE_URL`/`WENYI_TEST_REDIS_URL` 启用；缺失服务而跳过的用例不得算作验证通过；模型/解析服务测试用 `FakeClient`/mock 与临时目录，不调用真实付费模型、MinerU、BabelDOC，不依赖私有书籍与本地状态。
- **代码风格与提示词**：注释、docstring、配置注释、默认 CLI 文案用标准英语；Ruff 目标 Python 3.10、行宽 100、`E/W/F/I`；修改 `steps/`/`agents/` 或提示词时，内置流程已发请求内容视为缓存身份，除非有意改变语义，重构前后须逐字节一致。
- **配置/密钥**：API Key 只从环境读取（CLI 可补充配置旁 `.env` 的缺失项、不覆盖已有变量）；Desktop 手动凭据仅 OS vault 或 session；禁止把真实密钥写入源码、测试、文档示例或提交；配置变更需同步模型默认、模板、`config.yaml`、中英 configuration 文档与测试。新模型操作/provider 使用既有注册入口并保持操作 ID/路由预览/校验/执行一致；重试统一由 `llm/retrying.py` 负责，provider SDK 内置重试应关闭。
- **架构边界**：`wenyi_core` 不依赖 CLI/HTTP/backend；`wenyi_backend` 不导入 Web/Desktop 适配或 PG/Redis/Arq/keyring；共享 UI 不导入 app 而经平台服务取原生能力；Web 产物不含 Desktop IPC/凭据/本地运行器；Desktop 不依赖 Web 数据库/队列；Docker 只装 Web 与共享运行依赖。`pipeline/` 只把 `wenyi_core` 当外部包用公开积木，`orchestrator.py` 保持薄 façade、不拥有线程池；并发属于具体领域服务且结果按稳定原序合并。
- **文档维护**：`docs/` 按 `guide/`、`reference/`、`sdk/`、`development/` 归档且 `docs/zh/` 镜像；中英文同步修改；设计讨论与测试运行记录留在 PR/提交/发行说明，不新增 `design/`/`archive/`；文档构建用 `pnpm docs:build`，导航改动需验证本地页面/搜索/语言切换；文档站命令需 `node --test docs/.vitepress/docs.test.mjs` 通过。

## 11. 故障排查与运维速查（`docs/guide/web.md` 记载；未实测）

| 现象 | 建议检查 |
| --- | --- |
| 任务一直 queued | `worker` 是否运行并消费 `wenyi:workflows`；API 与 worker 是否连同一 PostgreSQL/Redis 库；看 `docker compose logs api worker` |
| 导出一直 queued | 启动消费 `wenyi:exports` 的 `export-worker`（workflow worker 不消费导出）；检查其环境与共享 `/data` 卷 |
| 缺少模型凭据 | API 的模型连接测试与 workflow worker 翻译各自需要对应 provider 变量；修改 Compose `.env` 后重建受影响容器；未使用 provider 与 export worker 不需要模型 key |
| PDF 解析/导出失败 | 检查 `pipeline.pdf_backend` 选择、独立凭据与容器到 MinerU/BabelDOC 的网络可达性；BabelDOC 需单独部署 |
| 浏览器 401 或 CORS 错误 | 检查部署 token、精确浏览器 origin 与反向代理转发；换 provider key 不影响 API 认证 |
| Web 代理 502 | 比较 `http://localhost:8000/health` 与 `http://localhost:8080/api/health`，再看 `docker compose logs web api` |
| 构建时包镜像 403 | 检查镜像访问权限（PyPI 可改用官方索引）；清缓存不修复拒绝访问；构建失败后不要用 `--no-build` 启动并假定镜像已更新 |
| 配置被拒绝 | 使用当前校验器/配置参考；不要假设退役字段或旧项目会自动迁移 |
| 异常退出后的中断任务 | 恢复服务并等待保存的 job 被对账；长模型请求不等于任务丢失；不要因耗时长而删锁或重置状态；界面确认 workflow 已 paused 后用 Resume，导出则新建；恢复无固定完成期限，DB/Redis 故障会延迟 |
| 报告故障 | 保留 project/run 身份与响应 `X-Request-ID`（5xx 另有 `X-Error-ID`）及相关服务日志（不含凭据/私有书稿）；`/metrics` 可辅助监控但不是用量/计费账本 |

**默认端口/路径速查**：Web 本地开发 API `8000`、Vite `5173`、PostgreSQL `5432`、Redis `6379`；Compose 发布 API `8000`、Web(nginx) `8080`；容器内 `DATA_DIR=/data`、`WENYI_CONFIG=/app/config.yaml`、日志配置 `/app/logging.json`；Desktop 数据根默认 `%LOCALAPPDATA%\Wenyi\Desktop`（Windows）、`~/Library/Application Support/Wenyi/Desktop`（macOS）、`$XDG_DATA_HOME/wenyi/Desktop`（Linux），子目录 `projects/`、`logs/`、`locks/`、`runtime/`、`backups/`；CLI 默认书籍状态在 `state/<slug>/targets/<target-language>/`。

### 本地开发数据与清理提示

- Web 开发叠加使用独立 Compose 项目名（`-p wenyi-dev`）获得独立命名卷；停止服务不要删除数据卷（`docs/development/web.md:23-29`）。Mock 模式（`MOCK_API`/`VITE_MOCK_PLATFORM`）只在内存与 fixtures 上运行，不写服务端状态。
- Desktop 自动化必须注入临时 `--data-dir`、临时外部库与假凭据存储；OS 凭据库不在数据根内；不得把真实项目库当一次性测试数据（`docs/development/desktop.md:30-34`）。
- `--data-dir` 是完整数据根（目录库、设置、日志、锁、运行时、备份）；旧 Desktop 数据不自动迁移、不被发现，需显式导入当前格式项目；CLI/Web 项目不被 Desktop 读取。
- 失败构建后不要用 `--no-build` 启动并假定镜像已更新；需要缓存构建时仅使用 `docker-compose.buildx.yml` 叠加，并保持普通与缓存 Dockerfile 步骤一致（`docs/guide/web.md`、`docs/development/web.md:264-278`）。
- 已发布版本标签不得移动/删除；禁止 `git push --tags`/`--mirror`/force 推送；发布前确认 tag 指向 HEAD、工作区无 tracked 修改且版本解析一致。

## 12. 事实/推断/未知

- **事实（VERIFIED）**：`pyproject.toml`/各子包依赖与工具版本、`justfile` 配方、`package.json` 脚本、Dockerfile 三阶段内容与构建参数、Compose 六服务/端口/卷/健康检查/默认环境、nginx 代理配置、logging.json、迁移与 advisory 锁、Desktop catalog/schema 版本与重建路径、环境变量名与用途、`release_version.py` 规则、releasing.md 的制品/签名/构建说明、五个 workflow 的触发器与主要步骤（据源码与同伴审计）。
- **推断（INFERRED）**：镜像构建与 Compose 启动在目标环境的具体资源/耗时；启动重建对多副本并发启动的实际影响；日志/指标字段在真实故障下的可观测性；`.env` 全容器共享导致密钥暴露面扩大；文档中的排查步骤在具体部署上的有效性。
- **未知（UNKNOWN）**：本次未执行任何构建/测试/服务，故镜像是否可构建、CI 当前是否全绿、PyPI/Pages 发布 guard 在个人 fork 下的实际行为、OS 信任签名/公证状态、真实部署的 token/CORS/网络策略、`docker-compose` 版本对 `service_healthy` 与动态 upstream 的实际兼容性均未验证。
