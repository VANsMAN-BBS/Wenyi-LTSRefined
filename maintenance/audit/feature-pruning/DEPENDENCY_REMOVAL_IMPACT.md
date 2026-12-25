# 依赖移除影响分析（DEPENDENCY_REMOVAL_IMPACT）

> 状态：Stage 4 技术规划文档（静态源码调查；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；裁剪/隔离结论均为 `PROPOSED`（未获批准）

本文从**依赖视角**评估：若按 [FEATURE_PRUNING_MATRIX](FEATURE_PRUNING_MATRIX.md) 的计划裁剪或隔离候选功能，哪些 Python 发行包、Rust crate/原生扩展、前端包、二进制/服务、CI/打包任务会受影响，以及“移除一个包”与“缩小实际分发产物”之间的差别。**本阶段没有安装依赖、构建任何产物或运行任何测试/服务；不给出任何未经测量的体积、启动或内存节省数字（均标注 `需测量`）。**所有移除均为 `PROPOSED` 且需用户决策与门禁，见 [ARCHITECTURE_DECISION_RECORDS](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)、[REFACTORING_BATCHES](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)、[TESTING_AND_BENCHMARK_STRATEGY](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md) 与 [RISK_AND_ROLLBACK_PLAN](../../planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)。

## 1. 方法与限制

- 依赖事实来自：根与各子包 `pyproject.toml`、`packages/core/rust/Cargo.toml`、`apps/desktop/Cargo.toml`、`package.json`/`packages/ui/package.json`/`apps/{web,desktop/frontend}/package.json`、`pnpm-workspace.yaml`、`uv.lock`/`pnpm-lock.yaml`/`Cargo.lock` 的存在与脚本引用（未解析 lock 的完整传递闭包），以及全仓 Python 导入检索（`rg`，排除 `tests`）。
- 非 Python 依赖（Rust crate、Tauri 宿主、PyInstaller、Docker 服务、GitHub Actions）一并列出，因为它们决定“删除是否真的减少产物”。
- 本阶段**未**：`uv sync`/`pip install`/`pnpm install`/`cargo build`/`pyinstaller`/Docker 构建、任何测试、任何网络/真实服务调用。因此“默认安装包含什么”只按 manifest 依赖闭包推断（`INFERRED`），最终以实际构建产物清单为准。
- 相对路径均以仓库根为基准。
- 与并行 ADR 的映射（编号见 [ARCHITECTURE_DECISION_RECORDS](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)）：PDF ↔ `ADR-S4-05`，BabelDOC/插件 ↔ `ADR-S4-06`，SDK 公开面 ↔ `ADR-S4-07`，非 EPUB 格式 ↔ `ADR-S4-08`，术语库 ↔ `ADR-S4-09/10`，Provider 适配器 ↔ `ADR-S4-11`，存储/引擎边界 ↔ `ADR-S4-04`；本文件的依赖动作仅在其推荐方案获批后才进入实施。

## 2. 依赖分层总览（当前基线）

| 层 | 发行/产物（源码位置） | 关键依赖（`VERIFIED` 自 manifest） | 说明 |
| --- | --- | --- | --- |
| Core 运行时 | `wenyi-core`（`packages/core/pyproject.toml:11-25`） | `openai>=1.40`、`pydantic>=2.7`、`regex>=2024.11.6`、`pyyaml>=6.0`、`tenacity>=8.2`、`beautifulsoup4>=4.12`、`httpx>=0.27`、`httpx2>=2.12`、`lxml>=5.0,!=6.2.0`、`pypdf>=6.14.2`、`google-genai>=2.13.0`、`json-repair>=0.61,<1`、`tiktoken>=0.14.0`、`markdown-it-py>=4,<5`、`mdit-py-plugins>=0.7,<0.8`、`latex2mathml>=3.81.1,<4`（16 项） | 全部为**必需**依赖；`hatch_build.py` 在安装时调用 `cargo build --release --locked` 编译 `_epub_native`（Rust ≥1.89） |
| Core 原生 | `_epub_native` cdylib（`packages/core/rust/Cargo.toml`） | `pyo3 =0.29.2`（abi3-py310）、`html5ever 0.39`、`quick-xml =0.41.0`、`roxmltree 0.21`、`lopdf =0.47.0`、`zip =2.6.1`、`flate2`、`chardetng`、`encoding_rs`、`rayon`、`sha2`、`serde/serde_json`、`base64`、`percent-encoding`、`regex`、`indexmap`、`anyhow` | **单 crate 单 cdylib**；各格式模块共同编译，删除某格式不会自动缩小产物（需 crate feature 化） |
| CLI | `wenyi-cli`（`packages/cli/pyproject.toml`，`wenyi` 入口） | 元数据钩子动态依赖：`typer>=0.12`、`rich>=13.7`、`python-dotenv>=1.0`；依赖 `wenyi-core` | 根 `pyproject.toml` `dependencies = ["wenyi-cli"]`；默认 `uv sync` 安装 CLI+Core |
| 共享后端 | `wenyi-backend`（`packages/backend/pyproject.toml`） | `wenyi-core`、`fastapi>=0.115`、`python-multipart>=0.0.9` | 被 Web 与 Desktop 同时依赖；边界测试禁止导入 PG/Redis/Arq/keyring |
| Web | `wenyi-api`（`apps/api/pyproject.toml`） | `wenyi-backend`、`uvicorn[standard]>=0.30`、`psycopg[binary]>=3.2`、`psycopg-pool>=3.2`、`arq>=0.26`、`redis>=5.0` | 仅 `apps/api` 与 Web Docker 镜像安装 |
| Desktop Python | `wenyi-desktop`（`apps/desktop/backend/pyproject.toml`） | `wenyi-backend`、`uvicorn[standard]>=0.30`、`keyring>=25` | sidecar 仅安装 `wenyi-desktop`（带出 backend/core 全部必需依赖） |
| Desktop 宿主 | Rust crate `wenyi-desktop`（`apps/desktop/Cargo.toml`） | `tauri 2`（tray-icon）、`reqwest 0.13`、`tauri-plugin-updater 2`、`cap-std 4`/`cap-fs-ext 4`、`rfd 0.15`、`semver 1`、`chrono 0.4`、`zip 9`、`sha2 0.10`、`same-file 1`、`getrandom 0.4`；Windows `winreg`、`windows-sys`、`windows`(WinRT toast)、`native-tls`；macOS `objc2*`/`objc2-web-kit`/`objc2-user-notifications`/`block2`；Linux `gtk 0.18`/`webkit2gtk 2`/`dbus 0.9`/`libc` | 与 Core 原生 crate 分开；平台相关 crate 只在其目标平台编译 |
| 前端 | pnpm workspace：`apps/web`、`apps/desktop/frontend`、`packages/ui`、`packages/shared-schema` | React 19.3、react-router-dom 7、TanStack Query 5/Virtual、Radix（dialog/popper/select）、Tailwind 3、Sonner、`diff`、`lucide-react`、`clsx`、`tailwind-merge`、`class-variance-authority`；Desktop 另用 `react-markdown`、`remark-gfm`、`mdast-util-to-string`；**未使用** `zod`、`react-hook-form`、`@hookform/resolvers`、`react-dropzone`；构建/测试 Vite 8、TS 5.9.3（根/UI）与 TS 7.0.2（apps）、Playwright 1.65、`openapi-typescript`、VitePress | `engines` 要求 Node 26.13/pnpm 9.15.9；`pnpm-workspace.yaml` 允许 `esbuild` 构建 |
| 外部运行依赖 | 服务/二进制（非 pip/npm） | MinerU API（`https://mineru.net/api/v4`，`MINERU_API_KEY` 或 resolver）、BabelDOC HTTP bridge（外部 AGPL 进程/Desktop 插件下载）、PostgreSQL 16、Redis 7-alpine、OS keyring、GitHub Releases/API（updater/插件清单）、LLM provider APIs | 无 `babeldoc`/`pdf2zh`/`ebooklib` 依赖；`check_backend_packages.py` 断言 `ebooklib` 不存在 |
| 开发/构建/CI | 根 `pyproject.toml` dev group、`.github/workflows/*`、`scripts/*` | pytest/xdist/rerunfailures/cov、ruff 0.17.6、pyright 1.1.414、pre-commit、python-docx（测试夹具）、tomli、hatch-vcs、PyInstaller（6.19.0，sidecar 脚本）、cargo-nextest（CI）、Playwright；workspace 5 包 | CI 任务：`tests.yml`（changes/contract/python/python-windows/web/e2e）、`desktop.yml`（plan/cargo-warm/local-package/release）、`build.yml`（CLI 包）、`publish-pypi.yml`、`docs.yml` |

> 结论（`VERIFIED`）：**默认“Python 工作区/核心安装”实际携带全部 16 个 Core 依赖**（含 PDF/MinerU 专属的 `pypdf`、`latex2mathml`、`markdown-it-py`、`mdit-py-plugins`），因为它们在 `wenyi-core` 的必需依赖中，而不是可选 extras。

## 3. 候选动作 → 依赖映射

### 3.1 Python / Rust 侧

| 候选/动作（PROPOSED） | Python 发行/包 | Rust crate / 原生 | 说明与源码依据 |
| --- | --- | --- | --- |
| PDF/MinerU 摄取 `ISOLATE/DEFER`（PD-01） | `pypdf`（`mineru_api.py:15` 顶部；`pdf_babeldoc.py:147` 懒加载）、`latex2mathml`、`markdown-it-py`、`mdit-py-plugins`（`mineru_epub.py:20-22` 顶部）、`bs4`（`mineru_epub.py:19`，共享）；`httpx`（共享） | `lopdf` 仅用于 `rust/src/pdf/{mod,chunks,inspect}.rs`；`rust/src/pdf/chunks.rs` 供 MinerU 分块 | `pdf_reader.py:54-55` 对 `mineru_api`/`mineru_epub` 是函数内懒加载；`segmenter.py:18` 顶部导入 `pdf_reader`；`documents.py`/`writer.py`/`segmenter.py` 已因其他模块直接导入 `pypdf`/`pdf_babeldoc` |
| BabelDOC bridge/拼版 `ISOLATE/DEFER`（PD-02） | 无专属包（`babeldoc`/`pdf2zh` 不在依赖）；`httpx`（共享）、`pypdf`（`pdf_writer.py:10-11`、`pdf_links.py:8-9` 顶部） | `lopdf`（`rust/src/pdf/{flat,links,geometry,mod}.rs`） | `documents.py:30,35-36` 与 `writer.py:32` 使 `pdf_babeldoc`/`pdf_bridge`/`pypdf` 随核心导入；`formats/pdf_bridge` 只做 HTTP |
| BabelDOC Desktop 插件 `ISOLATE/DEFER` | `httpx`（`plugin_packages.py:17`、`babeldoc_plugin.py:16`）、`fastapi`（路由，随 backend） | 无（下载外部桥接二进制） | 外部资产 `desktop-plugin.json` + runtime/models ZIP；下载/安装/会话目录无自动清理（TD-05，C-07） |
| DOCX `ISOLATE/DEFER`（PD-06） | 无运行时专属包（`python-docx` 仅根 dev group 做测试夹具） | `quick-xml`、`roxmltree`、`zip`、`regex`、`encoding_rs`、`percent-encoding`（均为共享或 DOCX 模块共用） | `rust/src/docx/*` 与 `formats/{ingest/docx_reader,assemble/docx_writer,markup/docx_styles}.py`；删除不改 Python 依赖，只可能让 Rust 模块未被使用 |
| FB2 `ISOLATE/DEFER` | 无 | `roxmltree`、`encoding_rs`（共享） | `rust/src/fb2.rs`、`formats/ingest/fb2_reader.py`；`segmenter.py:85-86` |
| TXT/Markdown `ISOLATE/DEFER` | 无 | `rust/src/text.rs`（`regex`，共享） | `text_reader.py`/`text_writer.py`；无第三方依赖变化 |
| 网页 HTML 与兼容渲染 `ISOLATE/DEFER` | `beautifulsoup4`（大量共享；EPUB `epub_dom.py`、`markup/*` 也用）、`lxml`（manifest 声明；live 代码无直接导入，实际必要性 `UNKNOWN`） | `html5ever`（`epub/tokenizer.rs`、`epub/dom.rs` 也依赖）、`base64`（`html.rs`、`epub/html.rs`） | 只能隔离“网页 HTML 输入/导出”，共享标记层保留；`bs4`/`html5ever` 不随 HTML 功能移除 |
| Review / Autofix `ISOLATE`（PD-05） | 无新增外部包（`pydantic` 共享） | 无 | 依赖内部 LLM 路由/模板/Storage；`review_output_retries` 等配置与 `review_backend` 数据保留；模型成本节省 `需测量` |
| Anki 导出 `ISOLATE/DEFER`（PD-09） | 无（`glossary/anki.py` 仅标准库 `sqlite3/zipfile/tempfile`） | 无 | 当前 `routers/glossary.py:14` 顶部导入 `anki`；隔离仅需懒加载与能力开关，无包移除收益 |
| 术语库核心 / 上下文 / i18n / SDK / Provider 抽象 `KEEP` | 均保留；`openai`、`google-genai` 是 provider 适配的共享 SDK（懒加载导入于 `_openai_compatible.py:136-137,184`、`gemini.py:188,267`） | 无 | Provider 适配器集合若收敛（PD-08）：可评估把 `google-genai` 移出默认依赖（需把 Gemini 适配做成可选 extra + 清晰错误）；`openai` 是 OpenAI-compatible 家族（含 openai/deepseek/openrouter/opencode-go/orcarouter/ollama/vllm）共享 SDK，移出需先改通用层传输实现 |
| 旧 Python EPUB 模块 `REMOVE`（R-01） | 无（仅 `bs4`，共享） | 无 | 删 5 个模块不改任何 manifest 依赖；收益是测试诚实度与维护面，不是包体 |
| 配置别名/旧缓存布局 `DEFER/REPLACE` | 无 | 无 | `config.py:145-155,316-318`、`pdf_babeldoc.py:392-435`；需兼容窗口与迁移测试 |

### 3.2 前端 / 服务 / CI / 打包侧

| 候选/动作（PROPOSED） | 前端包 | 服务 / 凭证 / 端口 | 文件、CI、打包、文档 |
| --- | --- | --- | --- |
| Web 部署栈 `ISOLATE/DEFER`（PD-04） | `apps/web` 的 React 入口 + Playwright E2E；共享 UI 仍被 Desktop 使用则不删 | `psycopg[binary]`/`psycopg-pool`、`arq`、`redis`、`uvicorn`（仅 `wenyi-api`）；PostgreSQL 16、Redis 7-alpine；`DATABASE_URL`、`REDIS_URL`、`WENYI_API_TOKEN`、`DATA_DIR` 卷；API `:8000` | `apps/api/wenyi_api/**`、`deploy/docker-compose*.yml`、`docker/Dockerfile.{api,web}`、`docker/nginx.conf`；CI `tests.yml` 的 integration（PG/Redis 启用）与 `contract` 的 Web 部分；`docs/development/web.md`；`check_backend_packages.py` 的 `web` profile |
| Desktop 作为主界面 `KEEP` / 停维 `DEFER`（PD-04） | Desktop 前端依赖 React 栈、`react-markdown`、`remark-gfm`、`mdast-util-to-string`；共享 UI 依赖全部页面库 | `keyring>=25`、OS 凭据库；loopback 随机端口；Tauri updater/GitHub 源；通知平台 FFI | `apps/desktop/**`、`scripts/dev/desktop*.{mjs,py}`、`scripts/release/desktop_updates.py`、`.github/workflows/desktop.yml`、`docs/development/{desktop,releasing}.md`；若 Desktop 保留，`wenyi_backend`+`fastapi`+`uvicorn`+`keyring` 不可移除 |
| 未使用前端依赖 `REMOVE`（R-02） | `zod`、`react-hook-form`、`@hookform/resolvers`、`react-dropzone`（`packages/ui/package.json:24,37,38,42`；源码导入 0） | 无 | `packages/ui/package.json`、`pnpm-lock.yaml`（由 pnpm 重新生成）、`node_modules` 安装面；需两端 typecheck/build/边界测试；E2E 不直接覆盖依赖清单 |
| 前端双 TS 版本 `REPLACE`（R-03） | 根/`packages/ui` 的 `typescript ^5.9.3` vs apps 的 `^7.0.2` | 无 | 根与三个子包 `package.json`、`pnpm-lock.yaml`、CI `tests.yml` 的 web job（typecheck/build）；切版本可能暴露类型差异 |
| 前端单一化/UI 合并或拆分 `DEFER` | 共享 UI（全部页面库）vs `apps/web` vs `apps/desktop/frontend`（独立 `i18n.ts`）；`shared-schema` 生成 `api.d.ts`/`desktop.d.ts` | 无 | 不建议为减文件合并；若 PD-04 去掉某端，删对应入口/E2E/Playwright 配置与 CI job，而不是拆共享 UI |
| CLI 条件化与打包瘦身 `REPLACE` | `apps/desktop/frontend` 不用 CLI 相关前端包；无关 | 无服务；CLI 读取 `.env`（仅补缺） | `.github/workflows/build.yml:99-111` PyInstaller `--collect-all bs4/lxml/openai/pydantic/yaml/wenyi_core/tiktoken/tiktoken_ext/google.genai` + `--collect-data latex2mathml`；`scripts/dev/cli_entry.py`；若 PDF 变可选，需同步收窄收集项（体积变化 `需测量`） |
| Desktop sidecar 打包 `REPLACE` | 无（前端 dist 随 Tauri 打包） | 不打包 PG/Redis/Arq/keyring 之外的 Web 栈：`EXCLUDED_MODULES = ("wenyi_api","wenyi_cli","psycopg","psycopg_pool","arq","redis")` | `scripts/dev/desktop_sidecar.py:27,263-292`；`--collect-data latex2mathml`、`--collect-submodules wenyi_core.{llm.providers,steps}`、`uvicorn`、`keyring.backends`、tiktoken 词表；`verify_bundle` 校验 i18n 数据、原生扩展、许可证、metadata |
| 上游治理/更新源 `REPLACE`（TD-05/06） | 无 | GitHub `BigDawnGhost/wenyi`（updater 默认）与 `BigDawnGhost/wenyi-babeldoc-bridge`（插件清单）；`WENYI_UPDATER_PUBLIC_KEY`/签名 secrets | `apps/desktop/build.rs:8`、`scripts/release/desktop_updates.py:167`、`plugin_packages.py:19-20`、`.github/workflows/{publish-pypi,docs,desktop}.yml`、`.agents/skills/{land,release-notes}`、包 URL（`packages/core/pyproject.toml:29-30`、`packages/cli/pyproject.toml:11-12`） |
| 测试/CI 门禁 `KEEP`（只增强） | 无 | 无 | `tests.yml` 的 Python 单测、Windows、web、e2e 与 integration；`desktop.yml` 分级矩阵；`scripts/release/check_backend_packages.py`（4 个 profile 隔离断言）；`scripts/release/check_wheel_resources.py`；任何隔离都需新增“默认安装”与“可选组件安装”两档测试 |

## 4. 功能—依赖图（突出 REMOVE / REPLACE / ISOLATE）

```mermaid
flowchart LR
  subgraph F["功能 / 候选（PROPOSED）"]
    EPUB["EPUB 核心 KEEP"]
    REV["Review / Autofix ISOLATE"]
    WEB["Web 部署栈 ISOLATE"]
    DESK["Desktop 宿主 KEEP 或 DEFER"]
    PDF["PDF MinerU ISOLATE 或 DEFER"]
    BAB["BabelDOC bridge 与插件 ISOLATE 或 DEFER"]
    DOCX["DOCX / FB2 ISOLATE 或 DEFER"]
    HTML["网页 HTML ISOLATE 或 DEFER"]
    ANKI["Anki 导出 ISOLATE 或 DEFER"]
    DEADMOD["旧 EPUB Python 模块 REMOVE 候选"]
  end
  subgraph PY["Python 依赖"]
    PYC["pydantic / pyyaml / regex / tiktoken / json-repair"]
    PYLLM["openai / google-genai / httpx + httpx2 / tenacity"]
    PYBS4["beautifulsoup4 + lxml"]
    PYPDF["pypdf + latex2mathml + markdown-it-py + mdit-py-plugins"]
    PYFE["zod + react-hook-form + @hookform/resolvers + react-dropzone"]
    PYAN["（Anki 仅标准库）"]
    PYCLI["typer / rich / python-dotenv"]
    PYWEB["fastapi / python-multipart / uvicorn / psycopg / psycopg-pool / arq / redis"]
    PYDESK["uvicorn / keyring（经 wenyi-backend 带出 fastapi）"]
  end
  subgraph RS["Rust / 原生"]
    RSH["_epub_native 共享: html5ever / quick-xml / roxmltree / zip / regex / encoding_rs / ..."]
    RSPDF["lopdf（仅 pdf/*）"]
    RSD["Tauri 宿主: tauri / reqwest / updater / cap-std / rfd / ..."]
  end
  subgraph EXT["服务与分发产物"]
    SMIN["MinerU API"]
    SBAB["BabelDOC bridge 外部进程"]
    SPG["PostgreSQL 16 + Redis 7"]
    ART1["CLI PyInstaller onefile REPLACE 收集项"]
    ART2["Desktop Tauri + sidecar onedir REPLACE 收集项"]
    ART3["Web Docker 镜像 ISOLATE"]
  end
  EPUB --> PYC
  EPUB --> PYLLM
  EPUB --> PYBS4
  EPUB --> RSH
  REV --> PYLLM
  WEB --> PYWEB
  WEB --> SPG
  WEB --> ART3
  DESK --> PYDESK
  DESK --> RSD
  DESK --> ART2
  PDF --> PYPDF
  PDF --> RSPDF
  PDF --> SMIN
  BAB --> PYPDF
  BAB --> RSPDF
  BAB --> SBAB
  DOCX --> RSH
  HTML --> PYBS4
  HTML --> RSH
  ANKI --> PYAN
  DEADMOD --> PYBS4
  PYFE -. "REMOVE 候选 R-02" .-> ART2
  PYPDF -. "REPLACE 急切导入 到 可选 extras" .-> EPUB
  RSPDF -. "REPLACE 需 crate feature 才能缩小" .-> RSH
  PYCLI --> ART1
  classDef keep fill:#e6f4ea,stroke:#2e7d32;
  classDef move fill:#fff4e5,stroke:#b26a00;
  classDef remove fill:#fdecea,stroke:#c62828;
  class EPUB,REV,PYC,PYLLM,PYBS4,PYCLI,RSH keep;
  class PYPDF,RSPDF,SMIN,SBAB,SPG,PYWEB,PYDESK,RSD,ART1,ART2,ART3,WEB,DESK,PDF,BAB,DOCX,HTML,ANKI move;
  class PYFE,DEADMOD remove;
```

> 图中 `PYPDF` 当前由 `documents.py`/`writer.py` 两条急切导入边连到 `EPUB`（实线经代码路径），所以“把 PDF 依赖变为可选”必须先做 `REPLACE`（懒加载/契约化），否则删除依赖会直接破坏 EPUB 导入与导出；`RSPDF` 与 `RSH` 同属一个 crate，仅删代码不减 crate 依赖，除非加 Cargo feature 并验证构建矩阵。

## 5. 为什么“移除 Python 包”不等于“缩小分发产物”

1. **Core 是单发行包**：16 个运行时依赖均为必需项（`packages/core/pyproject.toml:11-25`），不是 extras；`pip install wenyi-core`、`uv sync`、Docker `wenyi-api`（`Dockerfile.api:43`）、Desktop sidecar `wenyi-desktop`（`desktop_sidecar.py:333-334`）都会解析同一依赖闭包。**只改代码不加 extras/分包，不会去掉任何安装包**；只加 extras 而不改代码，导入仍会失败或拉起可选包。
2. **PyInstaller 是显式收集清单**：CLI onefile 构建显式 `--collect-all` `bs4`、`lxml`、`openai`、`pydantic`、`yaml`、`wenyi_core`、`tiktoken`、`tiktoken_ext`、`google.genai` 与 `--collect-data latex2mathml`（`.github/workflows/build.yml:103-111`）。即使运行期只译 EPUB，这些也被收进单文件；要让产物变小，必须同时改依赖声明、导入路径与该构建脚本，并在隔离环境重建后对比产物清单/大小（`需测量`）。
3. **Desktop sidecar 是 onedir 且按 `wenyi-desktop` 安装**：只排除 `wenyi_api`/`wenyi_cli`/`psycopg`/`psycopg_pool`/`arq`/`redis`（`desktop_sidecar.py:27`），仍包含 `wenyi-core` 全部必需依赖（含 `pypdf`、`latex2mathml` 数据、`markdown-it-py` 等）；脚本显式 `--collect-data latex2mathml`、`--collect-submodules wenyi_core.llm.providers`、`wenyi_core.steps`、`uvicorn`、`keyring.backends`，并内置 tiktoken 词表。函数内懒加载模块是否都被自动收集、以及去掉 optional 后包体/文件数变化，均需实际构建核对（`UNKNOWN`/`需测量`）。
4. **Rust 原生是单 crate 单 cdylib**：删除 DOCX/FB2/PDF 的 Python 适配不会减少 `_epub_native` 的 crate 依赖或编译单元；只有把模块放到 `#[cfg(feature = ...)]` 后并同步 `Cargo.toml`、`hatch_build.py`、`pyi` 与 `lib.rs` 注册才可能改变产物；即便如此，`quick-xml`/`roxmltree`/`zip`/`regex`/`encoding_rs` 等仍被 EPUB 使用，真正 PDF 专属的只有 `lopdf` 等少数依赖。
5. **Tauri 宿主是独立 Rust 产物**：`apps/desktop/Cargo.toml` 把 `tauri-plugin-updater`、`reqwest`、`cap-std`、`rfd` 等直接列为依赖（非可选 feature），平台 crate 仅按目标平台编译；停用 updater 或通知需要改 Cargo 特性与代码，之后才影响安装器大小（`需测量`）。
6. **Web 镜像本来就是按包隔离的**：`docker/Dockerfile.api:43` 安装 `wenyi-api`（带出 backend/core），不安装 desktop/cli；Desktop sidecar 也排除 Web 包。因此“裁剪 Web”对 CLI/Desktop 分发体积的直接影响≈0，收益主要在维护面、CI 与安全暴露面。
7. **工作区 vs 发布产物**：开发者的 `uv sync --all-packages`/`pnpm install` 会看到所有 workspace 成员；用户实际拿到的是单个 wheel、CLI 可执行文件、Desktop 安装包或 Web 镜像。讨论“省了多少”必须指明是哪一个产物，并区分 Python 包、Rust 二进制、数据资源（i18n 数据、tiktoken 词表、latex2mathml 数据、Rust 许可证）与锁文件。
8. **锁文件与可复现性**：`uv.lock`、`pnpm-lock.yaml`、`Cargo.lock` 是校验过的产物；任何依赖变更必须通过包管理器重新生成并走各自构建/检查流程，不手工改锁文件；回滚也应回退 manifest 并重新生成。

### 5.1 产物归属速查（现有 manifest/脚本的静态推断）

| 产物 | 产生方式（现有） | 包含的 workspace 包 | 与可选组件相关的当前包含情况 | 证据/未知 |
| --- | --- | --- | --- | --- |
| CLI onefile 可执行文件 | `.github/workflows/build.yml:99-117`（PyInstaller `--onefile`，入口 `scripts/dev/cli_entry.py`） | `wenyi_cli` + `wenyi_core`（带出其 16 个必需依赖） | `--collect-all` 显式收集 `bs4`、`lxml`、`openai`、`pydantic`、`yaml`、`wenyi_core`、`tiktoken`、`tiktoken_ext`、`google.genai`，并 `--collect-data latex2mathml`；PDF/MinerU 相关代码随 Core 进入 | `VERIFIED` 脚本；体积 `需测量` |
| Desktop sidecar onedir（`wenyi-engine`） | `scripts/dev/desktop_sidecar.py`（`uv sync --package wenyi-desktop` → PyInstaller `--onedir`） | `wenyi_desktop` + `wenyi_backend` + `wenyi_core` | 排除 `wenyi_api`、`wenyi_cli`、`psycopg`、`psycopg_pool`、`arq`、`redis`；仍装 Core 全部必需依赖；显式 `--collect-data latex2mathml`、`--collect-submodules wenyi_core.llm.providers`/`steps`/`uvicorn`/`keyring.backends` 与 tiktoken 词表 | `VERIFIED` 脚本；函数内懒加载模块的收集边界 `UNKNOWN` |
| Tauri 安装包（NSIS/DMG/AppImage） | `.github/workflows/desktop.yml` + Tauri 打包配置 | Desktop Rust crate + Desktop 前端/共享 UI 构建产物 + 上述 sidecar | 体积由 Rust/WebView/前端与 sidecar 组成；停用 updater/通知需同时改 Cargo 依赖与代码才可能变化 | 脚本结构 `VERIFIED`；大小 `需测量` |
| Web API / worker 镜像 | `docker/Dockerfile.api:43`（`uv sync --package wenyi-api --no-dev`）+ `docker/Dockerfile.web`/nginx | `wenyi_api` + `wenyi_backend` + `wenyi_core` | 不安装 `wenyi_desktop`、`wenyi_cli`、`keyring`、`PyInstaller`；仍装 Core 全部必需依赖（即使 Web 不使用 PDF） | `VERIFIED`（Dockerfile:43,50）；镜像大小 `需测量` |
| Web 前端构建（`apps/web/dist`） | `pnpm -C apps/web build` | `@wenyi/ui` + `@wenyi/shared-schema` + Web 入口 | 只取决于实际被引用模块；四个未用依赖静态上无源码引用，但当前仍增加安装、锁文件与供应链面 | `INFERRED`；`dist` 与 `node_modules` 大小 `需测量` |
| Desktop 前端构建 | `pnpm -C apps/desktop/frontend build` | `@wenyi/ui` + 共享 schema + Desktop 适配器（含 `react-markdown`、`remark-gfm`、`mdast-util-to-string`） | Desktop 独有 i18n 与依赖不进入 Web 产物（反之亦然） | `INFERRED`；大小 `需测量` |
| Python 发布物（wheel/sdist） | `publish-pypi.yml`（带上游 guard）、`scripts/release/{package_release,check_wheel_resources}.py` | 5 个 workspace 包各自发布 | `wenyi-core` wheel 的 `METADATA` 列出全部必需依赖；extras 变更必须能在 `METADATA` 与 `uv.lock` 中审计 | 脚本存在 `VERIFIED`；实际产物未构建 `UNKNOWN` |

## 6. 需要实际测量的产物清单（当前全部“需测量”）

| 产物 | 记录项 | 建议方法（获授权后在隔离环境） | 当前值 |
| --- | --- | --- | --- |
| `wenyi-core` wheel / sdist | 文件大小、压缩/解压后大小、依赖元数据、`_epub_native` 大小 | 干净环境构建 + 解压统计 + `METADATA` diff | 需测量 |
| `wenyi-cli` wheel 与 CLI onefile | 二进制大小、启动/`--help` 时间、导入的顶层包 | PyInstaller 构建后记录大小与启动基线（多轮取分布）；`--collect-all` 改前后对比 | 需测量 |
| Desktop sidecar onedir | 整体目录大小、文件数、`_internal` 各顶层包占比、冷启动就绪时间、常驻内存 | `desktop_sidecar.py` 构建 + smoke 计时/采样；对比可选组件拆分前后 | 需测量 |
| Tauri 安装包（NSIS/DMG/AppImage） | 安装包大小、安装后大小、updater 启用/停用差异 | `desktop.yml` 同构构建（本地/CI 干跑需授权） | 需测量 |
| Web API 镜像 | 镜像层大小、安装的 Python 包列表 | `docker build` 后在容器内导出包列表（本阶段未运行 Docker） | 需测量 |
| 前端构建产物 | `apps/{web,desktop/frontend}/dist` 大小、安装 `node_modules` 大小 | `pnpm install --frozen-lockfile` + `pnpm build` 前后对比；删除 4 个未用依赖前后对比 | 需测量 |
| 导入副作用 | `import wenyi_core`、`formats.documents`、`formats.assemble.writer` 后 `sys.modules` 中 `pypdf`/`latex2mathml`/`mineru_*`/`pdf_bridge` 是否出现；耗时 | 子进程 `python -X importtime` + `sys.modules` 断言（EPUB 场景） | 需测量 |
| EPUB 翻译运行 | 峰值 RSS、耗时、导出字节 | 合成 EPUB 语料的基准（使用 fake provider，不调用真实模型） | 需测量 |

## 7. 分阶段依赖退出序列（PROPOSED；每步独立授权、可回滚）

| 阶段 | 内容 | 前置门禁 | 验收（需后续实际执行） | 回滚方式 |
| --- | --- | --- | --- | --- |
| **D0 基线** | 不改代码；在干净环境构建/记录 §6 各产物与 `sys.modules` 副作用；保存对比样本 | 用户授权构建/安装；不触碰私有书籍与真实服务 | 基线清单与命令可复现；不把未测数字写进文档 | 无代码变更 |
| **D1 零行为清理** | 删除 4 个未用前端依赖（R-02，更新 `pnpm-lock.yaml`）；迁移断言后删除旧 EPUB Python 模块（R-01）；独立 PR | 全仓（含 `.mjs`/测试/动态导入）再检索无引用；断言迁移到原生路径 | 两端 typecheck/build、`test:frontend-boundaries`、受影响 Playwright；Core 测试 + 架构边界测试通过 | 回退 PR 并重新生成锁文件；无运行时兼容影响 |
| **D2 导入解耦（REPLACE）** | `documents.py`、`writer.py`、`segmenter.py`、`routers/glossary.py` 的 PDF/BabelDOC/Anki 急切导入改懒加载；`/capabilities` 改由能力清单计算；不删依赖 | 固定当前公开面与提示词/缓存身份；架构边界测试仍通过（不放宽豁免） | 断言 EPUB 场景 `sys.modules` 无 PDF/BabelDOC 模块；现有全量相关测试通过；capabilities 与实际可用格式一致 | 回退导入边改动；功能仍按原路径可用 |
| **D3 可选 extras / 可选包（REPLACE/ISOLATE）** | 把 PDF 专属依赖（`pypdf`、`latex2mathml`、`markdown-it-py`、`mdit-py-plugins`）从 Core 必需依赖移到可选 extras（或独立可选包）；同步打包脚本、profile 校验、文档 | D2 完成；用户对 PD-01/PD-02 有明确决定；更新 `packages/core/pyproject.toml` 与锁文件；不改变现有默认完整安装的可用功能（若默认改为精简，需明确发布说明） | 默认安装：EPUB 翻译/导出测试 + 无 PDF 依赖断言 + `import wenyi_core` 惰性；完整安装：原 PDF/BabelDOC/MinerU 测试全部通过；`check_backend_packages.py`、sidecar/CLI 打包 smoke | 把依赖移回必需项并回退打包/能力改动；旧 wheel 仍可安装 |
| **D4 决策驱动的删除/收敛** | 仅当 PD 决定移除时：删 PDF/MinerU 模块并把 Rust `pdf/*` 与 `lopdf` feature 化；或停维 Web 栈并移除对应 profile/CI；或把非常用 provider 的 SDK 依赖移出默认；删除已弃用配置别名/旧缓存读取（先双读单写窗口） | 每项有 ADR 记录（用户批准）；回滚计划与旧数据兼容说明；完整构建/测试矩阵 | 目标产物清单/大小对比（D0 基线）；用户文档/许可证/第三方声明更新；不再被引用的 CI job 删除且无悬挂必需检查 | 通过 release/PR 回退；旧版本仍可读取既有项目（兼容读取窗口未结束前不删） |
| **D5 收尾** | 清理不再使用的 CI job、依赖升级机器人/锁文件、docs/development 与 maintenance 文档、`.agents/skills`；更新许可证清单 | 所有变更合并后；一轮完整发布前检查 | 仓库无死引用、无重复来源；文档链接与 schema 校验通过 | 文档回退即可 |

> 关键顺序规则：**D2（解耦）必须先于 D3（移出默认依赖）**；**D3 必须先于 D4（删除）**；任何情况下都不先删共享标记/文本/存储/Provider 抽象（见 [OPTIONAL_COMPONENT_ISOLATION](OPTIONAL_COMPONENT_ISOLATION.md)）。

### 7.1 回滚触发条件与预置动作（PROPOSED）

- 任一目标安装档的导入冒烟或 `sys.modules` 断言失败（默认档仍加载 PDF/BabelDOC 模块，或完整档找不到可选组件）→ 回退该阶段 PR，恢复原导入边/依赖；**不得**通过放宽断言或新增架构豁免让流水线变绿。
- EPUB 黄金导出字节、提示词/`PolicyPlan` 指纹或缓存身份测试出现任何差异 → 立即回退并登记；任何行为变化必须走独立批准与版本化。
- 打包产物缺少必需资源/原生扩展/许可证，或安装可选组件后 `/capabilities` 仍未出现对应能力 → 回退打包与注册表改动，先修测试与探测逻辑。
- 默认档在无网络、无凭证、无新增服务的前提下不能完成 EPUB 翻译与导出 → 阻止发布，回退到上一稳定 manifest/锁文件组合。
- 回滚动作统一为：回退独立 PR → 用 `uv`/`pnpm`/`cargo` 重新生成锁文件（不手改）→ 重跑受影响档位测试与打包 smoke（需获授权后实际执行并记录结果）。

## 8. 被产品决策阻塞的依赖动作

| 决策（见产品文档 PD-xx） | 被阻塞的依赖动作 | 未决前的默认 |
| --- | --- | --- |
| PD-01 PDF/MinerU 去留 | D3 中把 `pypdf`/`latex2mathml`/`markdown-it-py`/`mdit-py-plugins` 移出 Core 必需依赖；D4 Rust `lopdf` feature 化；MinerU 凭证/文档清理 | 保留全部依赖；只做 D2 导入解耦（经批准后） |
| PD-02 BabelDOC bridge/插件 | `pdf_bridge`/`pdf_babeldoc` 可选化、Desktop 插件运行时目录/路由、`httpx` 复用边界 | 保留；先做插件签名/固定来源（TD-05）与缓存布局统一（TD-16） |
| PD-04 主界面/Web 去留 | Web 栈（`psycopg`/`arq`/`redis`/Compose/CI integration）与 Desktop 栈（Tauri crates/PyInstaller/`keyring`）的去留；前端 `apps/web` 或 `apps/desktop/frontend` 入口与 E2E | 两者都保留；不删任一 profile |
| PD-03 SDK 公开契约 | 从 `__all__`/`_EXPORTS` 收缩 `PdfBridge` 等；拆分 `wenyi-core` 发行包或独立 SDK 包 | KEEP 公开面；只做内部导入解耦 |
| PD-05 Review/Autofix 默认值/入口 | 关闭默认 Review 后减少默认模型成本；隔离 UI/配置默认值；无依赖包可移除 | 保持默认值；仅规划可选阶段 |
| PD-06 DOCX/非 EPUB 格式范围 | Rust `docx/*`/`fb2.rs`/`html/*` 是否 feature 化；`lxml` 实际必要性验证；格式能力清单 | 保留；只做共享层保护与能力清单 |
| PD-08 Provider 集合 | 把 `google-genai`（甚至 `openai`）移出必需依赖；裁剪适配器注册与配置 UI | 全部保留为必需依赖；不删适配器 |
| PD-10 发布/更新渠道 | 移除或替换 `tauri-plugin-updater`/`reqwest` 相关宿主依赖；清理 `.github/workflows` 发布 job 与 `scripts/release/*` | 仅加固源与签名（先经批准），不删更新器 |

## 9. 验证与证据边界

- **已有检查入口（只读确认存在，未运行）**：`scripts/release/check_backend_packages.py`（`cli`/`shared`/`web`/`desktop` 四个 profile，断言不安装的包与 `ebooklib` 不存在并做导入冒烟）、`scripts/dev/desktop_sidecar.py`（隔离构建环境 + `verify_bundle` + smoke）、`scripts/release/check_wheel_resources.py`、`scripts/release/check_mineru_cli.py`、`.github/workflows/tests.yml` 的 contract/python/web/e2e、`desktop.yml` 的分级矩阵、`build.yml` 的 CLI PyInstaller 构建。
- **隔离实施时需要新增的门禁（PROPOSED）**：① 默认安装（无 extras）下“EPUB 导入→Fake 翻译→导出”与 `sys.modules` 副作用断言；② 完整/各可选 extras 安装下原有格式/provider 测试；③ `check_backend_packages.py` 增加“core 默认”profile；④ CLI onefile 与 Desktop sidecar 的“不含已移出模块”断言（沿用现有 `verify_bundle` 风格）；⑤ 前端未用依赖删除后的两端构建与边界测试；⑥ 旧配置/旧缓存兼容 fixture。
- **不可省略的诚实性**：缺少 PG/Redis 服务时被 skip 的集成测试不能算通过；没有实际构建就没有包体结论；没有测量就不写节省百分比。

## 10. 事实 / 推断 / 未知

- **事实（VERIFIED，静态读取 manifest/源码/脚本）**：§2 的依赖清单、版本约束、workspace 成员与脚本/工作流引用均直接来自 `pyproject.toml`、`Cargo.toml`、`package.json` 与 `.github/workflows/*`、`scripts/**`、`docker/Dockerfile.api`；Core 16 个必需依赖含 PDF 相关包；`documents.py:30,35-36`、`writer.py:32`、`segmenter.py:18`、`routers/glossary.py:14` 的急切导入；`desktop_sidecar.py:27` 排除列表；`build.yml:103-111` 收集清单；四个未用前端依赖为零导入；`google-genai` 与 `openai` 在适配器内为函数/类内懒加载；`babeldoc` 无 Python 依赖。
- **推断（INFERRED，未运行/未构建）**：把 PDF 依赖变为可选后，默认 wheel 的运行时依赖集合会减少（具体体积 `需测量`）；D2 懒加载后 EPUB 场景不会导入 PDF 模块；Rust/ PyInstaller 产物只有在同步修改 feature/收集清单后才会变化；Anki 隔离对依赖无影响。
- **未知（UNKNOWN）**：实际产物大小/启动时间/内存（全部 `需测量`）；`lxml` 在 live 代码中的真实用途与移除可行性；`markdown-it-py`/`mdit-py-plugins` 是否仅 MinerU 使用（当前检索只出现在 `mineru_epub.py:21-22`，`UNKNOWN` 是否被传递依赖或测试使用）；PyInstaller 对函数内懒加载模块的收集边界；`uv.lock`/`pnpm-lock.yaml` 的传递依赖细节（未逐条解析）；真实用户对 PDF/BabelDOC/Web/Desktop/Provider 的使用分布。
- **冲突/需注意（CONFLICTING）**：manifest 把 `lxml` 标为“6.2.0 丢弃 BeautifulSoup 命名空间”的必需依赖，但 live 代码未直接导入 `lxml`，仅死模块与 `bs4` 的 XML 解析器可能用到；`desktop_sidecar.py` 收集 `latex2mathml` 数据而 MinerU 渲染为函数内懒加载，是否存在“收集了数据但模块未被打包/或反之”的情况需实际构建核对；Stage 3 文档中“移除某功能即可去掉某依赖”的说法应理解为“完成 D2+D3 后才成立”。
