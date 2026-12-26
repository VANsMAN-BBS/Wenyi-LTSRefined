# 开发

## 仓库布局

| 路径 | 职责 |
| --- | --- |
| `packages/core` | EPUB 引擎：导入、翻译、注释、Review、Autofix、术语、SQLite 存储与原生 Rust EPUB 辅助模块 |
| `packages/backend` | 共享本地 HTTP 契约、路由、项目/术语服务与执行绑定 |
| `apps/desktop/backend` | Desktop sidecar：本地目录、凭据、项目位置、运行时与回环 HTTP 服务 |
| `apps/desktop/frontend` | Windows Tauri/WebView 前端入口与平台适配器 |
| `apps/desktop/src` | Rust Tauri 壳、原生对话框、WebView2 与 sidecar 生命周期 |
| `packages/ui` | 共享 React 界面与平台契约 |
| `packages/shared-schema` | 类型化本地 API 与 Desktop IPC 契约 |
| `scripts` | 构建、打包、schema 与验证辅助脚本 |

产品仅支持 Windows x64。仓库不包含 CLI 包、Web 应用、PostgreSQL/Redis 适配器、Docker 部署、公开 SDK 分发、Anki 集成、自动更新器或自动备份服务。

## 环境

在 Windows x64 上安装 Python 3.12、Node.js 26.13+、pnpm 9.15.9、Rust 1.89+ 与 WebView2 Runtime。Rust/PyO3 需要 Windows C 工具链；标准选择为 MSVC Build Tools 和 Windows SDK。GNU Rust 目标配合 UCRT64 工具链也可构建当前源码，但发布构建推荐 MSVC。构建安装程序时 Tauri 会下载 NSIS 到 `target/.tauri`。

```powershell
uv sync --locked --all-packages --group dev
pnpm install --frozen-lockfile
```

## 日常检查

```powershell
uv run --no-sync ruff check packages/core packages/backend apps/desktop/backend scripts
uv run --no-sync ruff format --check packages/core packages/backend apps/desktop/backend scripts
uv run --no-sync pytest -q -n auto
pnpm -C apps/desktop/frontend typecheck
pnpm -C apps/desktop/frontend build
pnpm test:frontend-boundaries
cd apps/desktop/frontend; pnpm test:e2e
cargo check --locked --manifest-path apps/desktop/Cargo.toml
```

前端 Playwright 套件针对 Desktop 前端运行。单元与 HTTP 测试使用确定性 FakeClient provider 与临时目录，不调用真实 provider，也不触碰原始图书。详见 [testing.md](testing.md)。

## 契约

共享 FastAPI schema 与 Desktop 专用 schema 由 Python 路由生成：

```powershell
pnpm gen:schema
pnpm check:schema
```

修改请求/响应模型或 Desktop 路由后请重新生成 schema。Provider 实现继续放在 `packages/core/wenyi_core/llm/registry.py` 的现有注册表之后。

## 编码规则

- 在导入、API schema、UI 与文档中保持仅 EPUB 行为。不要新增其他文档导入器或导出器。
- 状态写入保持在所属存储锁内，并保留原子 manifest 发布。
- 保留任务术语固定项、项目锁语义、已提交数据的宽松恢复与 Review 精简响应契约。
- 面向用户的文本与生成摘要跟随当前目标语言；代码、注释、docstring 与默认无 CLI 文案使用英文。
