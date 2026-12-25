# Wenyi 测试体系与 CI/CD
> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

## 1. 范围与方法

本文覆盖 Python 测试（Core/CLI/Backend/API/Desktop backend）、Rust 测试（Core 原生扩展、Desktop Tauri host）、前端 Node 静态边界测试、Playwright E2E、打包/安装 smoke、GitHub Actions 工作流与本地 `justfile`/脚本入口。`[VERIFIED]`

- 下列所有数量均为**静态源码计数**：统计 `test_*.py` 文件中的 `def test_` 文本出现、`*.spec.ts` 文件数量等，**不是执行结果、收集结果或通过数**。
- 未运行 `pytest`、`cargo test/nextest`、`playwright`、`pnpm`、`uv`、构建或安装程序；不声称任何测试当前通过或失败。
- 行号为基线近似位置；工作流行号随文件增长可能漂移。

## 2. 测试资产清单（静态计数）

### 2.1 Python 测试

统计口径：`files` = 测试目录下所有 `.py`（含 `conftest.py`/support）；`test_files` = `test_*.py`；`def test_` = 包含类方法/嵌套定义在内的全部文本出现（顶层 `def test_` 另列）。`[VERIFIED]`

| 测试域 | 根目录 | 全部 `.py` 文件 | `test_*.py` | `def test_`（全部） | 顶层 `def test_` |
|---|---|---:|---:|---:|---:|
| Core | `packages/core/tests` | 190 | 175 | 2152 | 1584 |
| CLI | `packages/cli/tests` | 15 | 14 | 109 | 76 |
| Shared backend | `packages/backend/tests` | 46 | 45 | 218 | 218 |
| Web API | `apps/api/tests` | 33 | 30 | 198 | 198 |
| Desktop backend | `apps/desktop/backend/tests` | 42 | 39 | 372 | 372 |
| **合计** |  | **326** | **303** | **3049** | **2448** |

- 合计 326 个 Python 文件、303 个 `test_*.py`、3049 处 `def test_` 与任务指定静态计数一致；顶层仅 2448 的原因是 Core/CLI 存在类方法或嵌套定义。`[VERIFIED]`
- 测试文件总行数（全部 `.py`，含 support）：Core 60,276；CLI 2,574；backend 4,878；API 6,058；Desktop backend 11,338。Core 占约 71%。`[VERIFIED]`
- **FakeClient**：在 Python 测试目录中文本匹配 `FakeClient` 约 636 处，是离线模型测试的主要替身；Core 测试设计为不访问真实模型/网络。`[VERIFIED]`

### 2.2 Rust 与前端测试

| 资产 | 静态数量 | 位置/说明 |
|---|---|---|
| Desktop Rust `#[test]` | 210；`#[ignore]` 2 | `apps/desktop/src/**/*.rs` 内联测试，约 5,724 行；2 个 ignore 为 Linux GTK 菜单需显示、Linux D-Bus 通知需隔离 session。 |
| Core 原生 Rust 测试 | 由 `cargo test --manifest-path packages/core/rust/Cargo.toml` 在 CI 运行 | `packages/core/rust`（EPUB/DOCX/PDF/HTML/FB2/TXT 原生解析/导出/编辑）；部分测试通过 `.pyi`/PyO3 从 Python 侧覆盖。 |
| Web Playwright spec | 56 个 `*.spec.ts` | `apps/web/tests`；大量为 2 行包装，调用 `packages/ui/tests/e2e/*` 的共享 `registerTests()`。 |
| Desktop Playwright spec | 36 个 `*.spec.ts` | `apps/desktop/frontend/tests`；同样复用共享 suite，另含凭证/更新/诊断/拖放等桌面适配测试。 |
| 共享 UI Node 测试 | 9 个 `*.test.mjs` | `packages/ui/tests`：`bundle-size`、`error-decoding`、`glossary-import`、`platform-boundaries`、`public-surface`、`routing-rules`、`style-guardrails`、`warmup`、`workflow-phases`。 |
| 其他 JS 测试 | `scripts/dev/desktop.test.mjs`、`docs/.vitepress/docs.test.mjs` | Desktop 启动/配置脚本、文档构建测试；由对应 CI job 运行。 |

### 2.3 Python 标记、跳过与条件

`pyproject.toml:59-87` 配置：`addopts = "--strict-markers --basetemp=.pytest-tmp --dist loadgroup"`；注册 marker：`integration`（需要隔离 PostgreSQL/Redis 或 opt-in Docker 服务）、`packaging`（构建分发或检查打包资源）；`filterwarnings` 将 `httpx` 旧 TestClient 弃用警告设为 error。`[VERIFIED]`

- **静态 skip/xfail 行：** 当前使用模式 `pytest.mark.skip|skipif|xfail` 与 `pytest.skip(...)` 共匹配 31 行。此前 Core Stage 2 审计报告曾记录 Core 内 17 处（不同匹配口径）；两数不可直接相加比较，标记为 `[CONFLICTING]`。它们主要是平台条件（Windows/POSIX、符号链接权限、Poppler `pdftoppm`）和可选服务条件。
- **PostgreSQL 条件：** `apps/api/tests/conftest.py:38-43` 对依赖 `pg_pool` 的测试，在未设置 `WENYI_TEST_DATABASE_URL` 时整体 skip；`pytest_collection_modifyitems` 会给依赖 `pg_pool` 的测试自动打 `integration`。`[VERIFIED]`
- **Redis 条件：** `test_web_metrics.py`、`test_worker_state_review.py`、`test_project_routes.py` 的部分测试在未设置 `WENYI_TEST_REDIS_URL` 时 `pytest.skip`。`[VERIFIED]`
- **Desktop backend 条件：** `test_desktop_entry.py` 依据平台跳过非 Windows CPython venv redirector 测试；`test_desktop_export.py` 等跳过 Windows 不允许的路径字符；`test_desktop_updates.py` 跳过非 XDG 平台；符号链接权限不足时跳过。`[VERIFIED]`
- **packaging marker：** Python 静态出现 2 处 `pytest.mark.packaging` 标记/注册；CI 在 `desktop.yml` 显式运行 `-m packaging packages/core/tests/test_release_packaging.py packages/core/tests/test_desktop_updates.py`，`tests.yml` 的离线/回归 job 使用 `-m "not integration and not packaging"`。`[VERIFIED]`

### 2.4 前端 E2E 的真实边界

- Web/Desktop Playwright 配置分别启动 `vite` 开发服务器在 `127.0.0.1:4173`/`4174`，不是生产构建。`[VERIFIED]`
- `packages/ui/sandbox/fixtures.ts` 的 `fakeApi()` 用 `page.route()`/`routeWebSocket()` 拦截 HTTP 与 WS；Desktop 测试通过 `addInitScript` 注入 `window.__WENYI_DESKTOP__` 与 `window.__TAURI_INTERNALS__`（静态检索有 121 处 `addInitScript`，多文件注入）。
- 因而浏览器测试验证的是**共享 UI 行为 + 适配器调用序列**，不能验证真实 HTTP/WS 服务、真实 Tauri IPC/原生对话框、WebView2/WKWebView/WebKitGTK 渲染或打包产物。`[VERIFIED]`
- 性能测试 `proofreading-performance.ts` 仅在 `PLAYWRIGHT_PERF=1` 时启用，默认用 65,000 个合成段落、mock HTTP/WS、Vite dev；断言页面挂载行数 <100、轮询时未变化行不重渲染、编辑/快捷键行为。它不度量真实 SQLite/API/WebView 性能。`[VERIFIED]`
- 桌面 E2E 通过注入 fake invoke 测试原生适配器的错误映射、保存调用、拖放句柄与凭证/诊断 UI；Rust 单元测试单独覆盖真实的命令内部逻辑与文件安全。`[VERIFIED]`

## 3. 测试架构与关键夹具

| 层次 | 主要机制 | 覆盖对象 | 证据 |
|---|---|---|---|
| Core 离线单测 | pytest + FakeClient + 临时文件/SQLite | workflow、LLM 路由/重试/usage、review/autofix、glossary、格式与编辑、存储合约 | `packages/core/tests`（175 个 `test_*.py`） |
| 共享 backend 单测 | 显式 `BackendContext`/端口替身，不依赖平台包 | `wenyi_backend` 应用工厂、job/export/配置重建/错误处理 | `packages/backend/tests`（45 个文件） |
| Web API 集成 | FastAPI `TestClient`/httpx，真实 PostgreSQL+Redis（可选跳过） | 路由、认证、PG 存储、Arq 队列、指标 | `apps/api/tests`（30 个文件） |
| Desktop backend 集成 | `LocalBackend`、SQLite 临时目录、ASGI app、subprocess 测试 | catalog、导出/保留、更新/恢复、导入、凭证、runtime | `apps/desktop/backend/tests`（39 个文件） |
| Rust Desktop | `cargo test/nextest`，大量模块内测试 | 单实例、协议、进程回收、导出/拖放安全、诊断、更新闸门、通知策略、迁移复制 | `apps/desktop/src` 内联 `#[cfg(test)]` |
| Rust Core 原生 | `cargo test`（CI）+ Python 侧 `test_*native*` | EPUB 安全解析/导出、DOCX/PDF/HTML 原生路径 | `packages/core/rust`、`packages/core/tests` |
| 静态前端合约 | Node `node:test`（不跑浏览器） | 平台边界、公开导出、路由/Suspense、样式护栏、schema/错误码、bundle 大小 | `packages/ui/tests/*.test.mjs` |
| 浏览器 E2E | Playwright + mock API/WS + dev server | 共享页面交互、双语言/主题/缩放/响应式、可访问性 | `packages/ui/tests/e2e`、`apps/web/tests`、`apps/desktop/frontend/tests` |

**静态边界测试的重点：** `platform-boundaries.test.mjs` 同时扫描共享源码与 `apps/web/dist`、`apps/desktop/frontend/dist`，断言 Web 包无 `__TAURI`/原生导出等标记、Desktop 包包含原生适配器且路由保持懒加载 chunk；`bundle-size.test.mjs` 要求 JS chunk 不超过 500,000 字节；`public-surface.test.mjs` 要求宿主只能通过 `@wenyi/ui/*` 显式导出 import。它们需要先 build 才能通过。`[VERIFIED]`

## 4. 如何运行（文档化命令，未在本审计执行）

以下来自仓库 `justfile`、`package.json`、`CONTRIBUTING.md`/`AGENTS.md` 与 CI，仅转录：`[VERIFIED]`

| 目的 | 命令/入口 |
|---|---|
| 安装依赖 | `just setup` → `uv sync --locked --all-packages --group dev` + `pnpm install --frozen-lockfile` |
| 全量 Python（离线/不含服务） | `uv run --no-sync pytest -q -n auto -m "not integration"`；`just test [paths]`；`just core` |
| 集成服务测试 | `uv run --no-sync pytest -q -n 2 -m integration`，需 `WENYI_TEST_DATABASE_URL`、`WENYI_TEST_REDIS_URL` |
| Python lint/format/type | `just lint`/`just fmt`（Ruff）；CI 另跑 `uv run --no-sync pyright` |
| Web 构建/类型 | `just web` → `pnpm -C apps/web typecheck` + `build`；`pnpm -C apps/web typecheck:tests` |
| Desktop 本地栈 | `just desktop` → Desktop backend pytest + `pnpm -C apps/desktop/frontend typecheck` + `build` |
| Desktop 原生测试 | `cargo nextest run --locked --manifest-path apps/desktop/Cargo.toml`；Linux 菜单测试 `xvfb-run -a cargo test ... gtk_menu_stays_hidden_after_repeated_window_remaps -- --ignored` |
| 前端合约检查 | 先 build 两个前端，再 `pnpm test:frontend-boundaries`；`pnpm check:schema`；`pnpm check:tokens` |
| E2E | `pnpm -C apps/web test:e2e`；`pnpm -C apps/desktop/frontend test:e2e`；WebKit 通过 `PLAYWRIGHT_PROJECTS=web-webkit`；性能通过 `PLAYWRIGHT_PERF=1` |
| Desktop dev/build | `pnpm desktop`（dev）；`pnpm desktop:build --bundles <...>`（需 sidecar/uv/Tauri CLI/平台依赖） |

## 5. CI/CD 工作流

### 5.1 `tests.yml`（428 行）

触发：push/PR 到 `main`、`workflow_dispatch`、nightly cron（`0 18 * * *`）。`[VERIFIED]`

| Job | 依赖/条件 | 主要步骤 | 门禁作用 |
|---|---|---|---|
| `changes` | 总是 | `dorny/paths-filter` 计算 `python`/`web`/`force`/`e2e` | 控制 PR 跳过范围；`pyproject.toml`、`uv.lock`、`config.yaml`、workflow 文件强制全部运行。 |
| `contract` | 仅 PR | 安装 Python/Rust/uv；head 运行 `openapi_snapshot.py`；`git worktree` 检出 base，比较 base 与 head 的 OpenAPI JSON | 若 HTTP 合约变化则置 `changed=true` 以触发 E2E；无 schema 漂移本身不使 job 失败。 |
| `python` | push/manual/nightly 或 `python`/`force` 过滤；矩阵 Python 3.10、3.12；Postgres 16 + Redis 7 服务 | CLI-only 安装 smoke；Core Rust `cargo test`（Rust 1.89）；Ruff check/format；Pyright（仅 3.12）；离线 pytest + report-only coverage；集成 pytest（`-n 2 --reruns 1`，nightly 开启 Docker proxy）；3.12 构建 5 个 wheel 并校验资源 | 核心 Python 回归门禁；服务集成只在具备 PG/Redis 服务时有效。 |
| `python-windows` | 同 `python` 条件；Python 3.12 | Ruff + 两个文件处理测试文件（atomicio/file_storage） | Windows 文件语义 smoke，不跑全量。 |
| `web` | 非 PR 或 web/e2e/contract-changed/force；`node-version-file: package.json` | `pnpm install --frozen-lockfile`；安装 Python 3.12/uv/Rust 并同步 `wenyi-backend` dev；`check:schema`、`check:tokens`、双端 src+tests typecheck、双端 build、`test:frontend-boundaries` | 前端类型/构建/Schema/样式边界门禁。 |
| `e2e` | `web` 成功且（非 PR 或 e2e/force/contract changed）；矩阵 `web`(Chromium)、`web-webkit`、`desktop`(Chromium) | 安装 Playwright 浏览器；`PLAYWRIGHT_WORKERS=3`、JSON reporter 输出；汇总 per-spec 耗时到 job summary；失败上传 results/report | 浏览器行为门禁；nightly 才启用性能项目（`PLAYWRIGHT_PERF=1`，仅 Chromium）。 |

### 5.2 `desktop.yml`（457 行）

触发：push 到 `main`、限定路径 PR、`workflow_dispatch`（可要求回传已有 release）、published release。`[VERIFIED]`

| Job | 条件 | 主要步骤 |
|---|---|---|
| `plan` | 总是 | release 回传校验 tag 为稳定且已发布；路径过滤 `desktop`/`windows_installer`。PR 仅生成 Linux + Windows 矩阵：仅改通用业务代码时 `tier=test`/Windows `smoke`，改 `apps/desktop/**`、脚本或锁文件才 `full`；Windows installer 相关变更才 Windows `full`。非 PR 生成 4 平台 full 矩阵。 |
| `cargo-warm` | 仅 push | 构建前后端并 `cargo test --no-run`/`cargo build --release`，保存 Rust 缓存，不打包。 |
| `local-package` | 非 push（PR/release/manual 回传） | 解析 hatch-vcs 版本与稳定 updater 签名（公开 key+私钥+密码二选一校验）；构建 sidecar（`desktop:build` 流程中）；`node --test scripts/dev/desktop.test.mjs`；packaging pytest；Windows 额外文件/编排测试；Desktop backend 完整 pytest（Windows 上对旧版 `test_desktop_entry.py` TCP_NODELAY 断言做临时测试兼容补丁）；前端 typecheck/build；`cargo nextest`；Windows TLS 依赖图检查；Linux xvfb ignored 菜单测试；full tier 构建安装包、验证 PE/版本/安装卸载 smoke、收集 updater 签名资产并上传 artifact。 |
| `release` | release 或 manual publish | 下载 artifact、生成 SHA256SUMS、`gh release upload`；若存在 `.sig` 则生成并最后上传 `latest.json`。 |

### 5.3 其他工作流

| 工作流 | 触发 | 主要内容 |
|---|---|---|
| `build.yml`（215 行） | 限制路径 PR、manual、release | PR 只构建 Linux x64 CLI；非 PR 矩阵覆盖 Windows x64/Linux x64/Linux arm64/macOS arm64/macOS x64。用 PyInstaller 构建单文件 `wenyi`，校验版本、PE/ELF/Mach-O 架构、内嵌 EPUB native 扩展、`--help`/`--version`/`languages`、MinerU CLI 检查；打包 ZIP/校验和，release 上传资产。 |
| `publish-pypi.yml`（290 行） | release、manual、限制路径 PR | 校验版本/许可证/原生 notices；构建 `wenyi-core`/`wenyi-cli` sdist+wheel、twine check、资源检查、离线 wheelhouse CLI smoke；`cibuildwheel` 只构建 `cp310-*` 的 5 平台 Core wheel；在 `BigDawnGhost/wenyi` 的 release 上用 trusted publishing 发布 Core 与 CLI。 |
| `docs.yml`（78 行） | docs/package 路径、manual | `pnpm docs:build`（内含 `test:docs`），main 上上传/部署 GitHub Pages。 |

## 6. 版本矩阵、缓存、重试与耗时

| 维度 | 现状（静态配置） | 影响/风险 |
|---|---|---|
| Python | `requires-python >=3.10`；CI 3.10+3.12（Ubuntu），Windows 3.12；Ruff `0.17.6`、Pyright `1.1.414`。 | 双版本完整回归覆盖 CPython 差异；耗时接近翻倍。`[VERIFIED]` |
| Node/pnpm | `engines.node ^26.13.0`、`pnpm ^9.15.9`，setup-node 读 `package.json`。 | 较新的 Node 26 约束；用户本地版本不一致时可能行为不同。`[VERIFIED]` |
| TypeScript | 根/`packages/ui` `^5.9.3`；`apps/web` 与 `apps/desktop/frontend` `^7.0.2`；lock 同时解析两版。 | 双编译器版本，编辑器/脚本可能选到不同版本。`[VERIFIED]` |
| Rust | Desktop crate `rust-version = "1.89"`；Core native 测试固定 Rust 1.89；Desktop 打包/nextest 用 stable；Core native 另在本地 wheel 构建中由 hatch 编译。 | Desktop 未在 CI 验证 1.89 MSRV；stable 升级可能改变行为。`[VERIFIED]` |
| Playwright 缓存 | CI cache key 硬编码 `playwright-1.63.0`，而依赖声明/lock 为 `1.65.1`。 | 缓存键过期导致命中不到/缓存语义错误，仅影响耗时或浏览器产物可追溯性。`[VERIFIED]` |
| 重试 | Playwright `retries: CI ? 1 : 0`；Python 集成 `--reruns 1`；nightly Docker proxy。 | 重试通过会以 flaky 报告但 job 仍绿；降低门禁确定性（TD-32）。`[VERIFIED]` |
| 覆盖率 | `--cov=... --cov-report=term-missing`，无 fail-under。 | 仅报告，不阻止覆盖率下降。`[VERIFIED]` |
| 超时 | `tests.yml` job 5/10/15/20/25/30–60 分钟；`desktop.yml` 5/45/90 分钟；`build.yml` 60；`publish-pypi` 20/40/10。 | Python 双版本+服务、E2E 三矩阵、Desktop 双 Rust profile 和 sidecar 是主要长路径。`[VERIFIED]` |
| 并发 | pytest `-n auto --dist loadgroup`，集成 `-n 2`；Playwright PR/nightly `PLAYWRIGHT_WORKERS=3`；性能单 worker。 | `loadgroup` 防止共享资源测试分散；E2E 3 workers 在 4 核 runner 上折中。`[VERIFIED]` |

## 7. 覆盖边界、缺口与失败模式

### 7.1 哪些确实被门禁（静态判断）

- Python：Core/backend/API/Desktop backend 的离线单测与（有服务时）集成测试；Ruff check/format；Pyright 对 `pyrightconfig.json` 当前覆盖域；CLI 安装与原生 EPUB smoke；wheel 构建/资源检查。`[VERIFIED]`
- Rust：Desktop 的 210 个内联测试、Core native 测试、打包/安装/版本 smoke（full tier）；`cargo nextest` 在 Desktop 矩阵；Linux 菜单 ignore 测试显式运行。`[VERIFIED]`
- 前端：双端 typecheck（src+tests）、生产 build、schema/tokens 校验、9 个 Node 静态合约测试、Playwright 三浏览器矩阵的 mock E2E。`[VERIFIED]`
- 合约：`check:schema` 对共享与 Desktop 两套 generated `.d.ts` 做字节比对；PR `contract` 通过 base/head OpenAPI 差异决定是否跑 E2E。`[VERIFIED]`

### 7.2 明确缺口

1. **关键路径缺自动化服务级覆盖（TD-09）。** 默认/离线运行会跳过依赖 PG/Redis 的测试；API 测试中涉及真实锁、跨实例重入、服务启动竞态、Web 删除崩溃窗口的用例不足（`test_storage_pg_*` 使用 fake，`test_project_deletion.py` 使用 fake connection）。Desktop 恢复、备份、更新 admission 有较重的单测/集成，但 Rust 写快照 → Python 恢复的跨语言联调未见测试。`[VERIFIED]`
2. **CI/工具门禁缺口（TD-32）。** 未发现 JS/TS lint/format（ESLint/Biome/Prettier）配置或 CI 步骤；未发现 `cargo fmt --check` 或 `cargo clippy`；Web `tsconfig` 关闭 `noUnusedLocals`/`noUnusedParameters`，且未开启全仓 `noUncheckedIndexedAccess`；覆盖率仅报告；Playwright 缓存键过期；Core/backend-only PR 触发 `desktop.yml` 但不进入 full 打包 tier，sidecar/PyInstaller 问题可能延后到 release；macOS 打包只在非 PR 矩阵；nightly 只运行 `tests.yml`。
3. **真实 WebView/原生 UX 无自动化验收。** 浏览器 E2E 跑 Vite dev + mock API/WS + fake Tauri bridge；文档 `docs/development/desktop.md` 明确要求打包产物在真实 WebView 上手动验收。`[VERIFIED]`
4. **测试数据/环境敏感性。** Python 服务测试在本地默认 skip（缺 `WENYI_TEST_DATABASE_URL`/`WENYI_TEST_REDIS_URL`），易被误认为通过；`.pre-commit` 只运行 Ruff，不运行测试/类型检查/前端合约。`[VERIFIED]`
5. **重试掩盖间歇失败。** 集成 `--reruns 1` 与 Playwright CI `retries: 1` 会让部分不稳定用例以 flaky 通过，不阻止合并；性能项目仅 nightly/manual。`[VERIFIED]`
6. **静态计数与文档口径冲突。** Python `def test_` 统计依赖是否计类方法（3049 vs 2448）；skip/xfail 匹配当前 31 行，Stage 2 旧报告 Core 17 行。使用者应以明确口径重新生成计数；这不改变覆盖事实。`[CONFLICTING]`

### 7.3 变更类型 → 实际触发门禁（静态推导）

| 变更范围 | `tests.yml` | `desktop.yml` | `build.yml` / `publish-pypi.yml` | 主要未覆盖项 |
|---|---|---|---|---|
| 仅 `packages/core/**` | `python`（`python` 过滤含 `packages/**`）；`contract` 比较 OpenAPI，只有实际改变 API 文档时才触发 `web`/`e2e` | 触发但 `desktop` 过滤为 false → PR 走 `tier=test`/Windows `smoke`，不打包；仍跑 Desktop backend 全套与 `cargo nextest` | CLI `build.yml` 仅在列出的 release/packaging 路径变更时 PR 构建 Linux；PyPI 只在列出的文件变更时 PR 验证 | sidecar/PyInstaller 打包、安装器、macOS/Linux 包回归可能延后 |
| 仅 `packages/ui/**` 或 `apps/web/**` | `web` 全量 typecheck/build/schema/tokens/boundaries；`e2e` 三浏览器矩阵（`web`/`web-webkit`/`desktop`） | `desktop.yml` 触发路径包含 `packages/ui/**`/`apps/web/**`，但 `desktop` 过滤 false → 只跑测试 tier，不打包 | 无 | 真实 WebView UI、打包后的共享 UI 行为 |
| 仅 `apps/desktop/frontend/**` 或 `apps/desktop/**` | `web` 全量（UI/desktop frontend 过滤）；`e2e`（含 desktop frontend）；`python` 过滤不含 desktop frontend | `desktop` 过滤 true → PR Linux `full`、Windows 视 installer 过滤为 `smoke`/`full`；构建 sidecar 与 Linux 包 | 视 release 触发 | macOS 包、真实 Tauri WebView |
| 仅 `apps/api/**` | `python`、`web`、`e2e` 过滤均含 `apps/api/**`（`web` 因后端与 schema 可能变化；已部署 API 合约由 contract 比较） | 触发但 `desktop` 过滤 false；仅跑测试 tier | 视文件 | Desktop sidecar 打包 |
| 仅 `apps/desktop/backend/**` | `python` 过滤含 desktop backend；`web`/`e2e` 不因该路径单独触发（除非 contract 检测到 API 文档变更） | 触发但 `desktop` 过滤 false；仍跑测试 tier（Desktop pytest + nextest） | 视文件 | 数据/SQLite 改动引起的 sidecar 打包问题 |
| 仅 `apps/desktop/installer.*` / `tauri.windows.conf.json` | `web` 可能不触发 | Windows `windows_installer=true` → Windows `full` 安装/卸载 smoke；Linux 仍 test（除非 apps/desktop 也变） | 无 | 非 Windows 包 |
| 仅文档 `docs/**` | 不触发 `tests.yml` | 不触发 | `docs.yml` | 文档测试在 docs workflow 独立 |

> 上表为对 workflow path filters 的静态组合推导，不是实际 CI 运行记录；动态 `contract`/`force` 条件可能扩大触发范围。`[INFERRED]`

### 7.4 关键未自动化流程的运动部件

- **真实引擎与打包产物：** `wenyi-desktop`（Tauri）进程 + sidecar + WebView2/WKWebView/WebKitGTK 的握手与 CSP。Rust/Python 各有单侧测试，但没有跨越这三层的自动测试。`[VERIFIED]`
- **原生文件系统对话框：** `rfd` 保存/打开、拖放 OS 事件、大小写/符号链接/Windows reparse/junction；主要靠 Rust 单元测试模拟路径和代码审阅，未在真实桌面会话自动交互。`[VERIFIED]`
- **更新/恢复真实链路：** Rust updater 安装需要签名发行物与操作系统安装器，CI 用闭包/测试模式验证编排闸门，真实升级后由 Python 恢复的链路未被单次集成测试贯穿。`[VERIFIED]`
- **系统 keyring/通知：** Windows Credential Manager/DPAPI、macOS Keychain/UNUserNotificationCenter、Linux SecretService/D-Bus 的差异化行为需要各自 OS 会话；CI 未对这些执行真实自动化。`[VERIFIED]`
- **性能：** 只有 nightly Chromium/mock 的精读页合成数据测量，不覆盖后端、SQLite、真实 WebView、LLM 或内存峰值。`[VERIFIED]`

## 8. 与 Stage 2 技术债的交叉引用

- **TD-09（关键路径覆盖缺失）：** 对应 §7.2 第 1 条。重点补：真实 PG/Redis 隔离测试（锁、删除崩溃窗口、恢复、usage）、Rust↔Python 备份/恢复联调、真实 WebView 打包 smoke、在缺服务时对关键 job 明确 fail 而非 skip 的策略。`[VERIFIED]`
- **TD-32（CI/门禁缺口）：** 对应 §7.2 第 2–5 条及 §5 的 `tests.yml`/`desktop.yml`。优先项：lint/format/clippy/rustfmt 以 allowlist 渐进启用；修正 Playwright cache key；对 Core/backend 变更加 sidecar smoke 或 nightly 打包；macOS 定期打包；输出 flaky 清单而非静默重试。`[VERIFIED]`
- 其他相关：TD-07（跨语言备份格式）、TD-29（隐藏 Desktop 路由无 schema/前端口径）、TD-31（失效映射缺测试）、TD-33（构建依赖与 macOS 基线）。`[VERIFIED]`

## 9. 事实 / 推断 / 未知

- **事实（`VERIFIED`）：** 测试目录与静态计数、`pytest` 配置与 marker、PG/Redis 跳过条件、Playwright mock 边界、工作流 job/矩阵/版本/缓存/重试配置、`justfile`/脚本命令、已知缺口（无 JS lint、无 Rust fmt/clippy、真实 WebView 无自动化）均来自所列文件与静态搜索。
- **推断（`INFERRED`）：** 某次 PR 被哪些路径过滤跳过、缓存键过期对耗时影响、Docker proxy/nightly 的耗时长、flaky 率与真实 WebView 缺陷暴露概率均为代码逻辑推断，未有运行数据。
- **未知（`UNKNOWN`）：** 测试真实通过率、覆盖率数字、运行时 flake 率、CI 总 wall-clock、Playwright WebKit 与真实 WKWebView/WebKitGTK 的差异、打包产物安装/升级/恢复的真实成功率。未执行任何构建/测试/安装命令，未读取任何私有 CI 运行记录。
