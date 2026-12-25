# Wenyi Personal 项目总览（PROJECT_OVERVIEW）

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

本文件是项目全景入口：定位、技术栈、仓库布局、规模、架构原则、核心入口与推荐阅读路径。更深的源码证据与调用链分别见：
- 翻译核心：`../translation/TRANSLATION_PIPELINE.md`、`TRANSLATION_PRINCIPLES.md`、`TRANSLATION_SEQUENCE.md`
- 审校与知识管理：`../translation/REVIEW_PIPELINE.md`、`TERMINOLOGY_SYSTEM.md`、`TRANSLATION_MEMORY.md`、`KNOWLEDGE_CONTEXT.md`
- 组件/模型供应商/前端/桌面/部署：`../components/*`、`../providers/PROVIDER_LAYER.md`、`../frontend/FRONTEND_ARCHITECTURE.md`、`../engineering/*`
- 数据与依赖：`../data-model/*`、`./MODULE_MAP.md`、`./DEPENDENCY_GRAPH.md`、`../../audit/dependency-analysis/COUPLING_ANALYSIS.md`
- 阶段审计：`../../reports/stage2/architecture-audit.md`、`../../reports/stage2/technical-debt-inventory.md`、`../audit/*`

---

## 1. 项目定位与许可证

- **Wenyi**：面向长篇文本（小说、社科专著、非虚构等）的多语言翻译工具；能力包括整书上下文翻译、术语一致、润色、全书 Review（审校）、按需 Autofix、多格式导出、桌面/Web/CLI/SDK 多入口。（`README.md`；`AGENTS.md:23`）
- **Wenyi Personal**：由上游 `BigDawnGhost/wenyi` Fork 而来、**独立长期维护的个人版本**；定位为个人使用、独立功能开发、系统性清理技术债，**不再以追踪/同步/合并上游主线为目标**（见 `reports/stage2/github-independence-audit.md`、`git-workflow-design.md`；Stage 2 方案尚未获授权执行）。
- 许可证：GPL-3.0-only（`LICENSE`、根 `pyproject.toml`、各包 manifest、`README.md` “License”）；可选 BabelDOC 是独立 AGPL 服务，通过 HTTP 进程隔离，禁止并入主仓的 Python 依赖（`docs/development/architecture.md`、`formats/pdf_bridge/__init__.py` 注释）。第三方 Rust 依赖声明在 `packages/core/THIRD_PARTY_NOTICES.md`。

---

## 2. 形态与部署拓扑

```text
① CLI / Python SDK / 内置流水线（本地单进程，文件状态）
   wenyi_cli → Orchestrator/BookWorkflow → PipelineRuntime + 阶段服务 → 领域服务/步骤/格式/存储
   SDK: wenyi_core.Engine + Project（独立于 pipeline）

② Web（自托管服务）
   Browser (apps/web + packages/ui)
        │ HTTP / WebSocket（可选 Bearer token）
        ▼
   FastAPI API (apps/api/wenyi_api)  ──Arq/Redis──> workflow worker（max_jobs=1，子进程执行）
        │                                   └────────> export worker（max_jobs=2）
        ├─ PostgreSQL（项目/章节/术语/任务/导出/设置等）
        ├─ Redis（队列 + 遥测/进度统计）
        └─ DATA_DIR（原文、解析缓存、导出产物）

③ Desktop（Tauri 2 原生宿主 + Python sidecar）
   Tauri Rust host (apps/desktop/src) ── stdin/stdout ready 协议、随机 loopback token ──> Python 私有回环服务
        │                                                                                  ├─ SQLite catalog
        └─ WebView（apps/desktop/frontend + packages/ui）──HTTP/WS 127.0.0.1:<随机端口>──┤─ per-project state.sqlite3
                                                                                            ├─ 本地任务运行器/子进程
                                                                                            └─ 可选 BabelDOC 插件
```

（`VERIFIED`：`docs/development/architecture.md`、`apps/api/wenyi_api/{main,workers/__init__,queue}.py`、`deploy/docker-compose.yml`、`apps/desktop/src/{main,process,updates,native_export}.rs`、`apps/desktop/backend/wenyi_desktop/{desktop,main,local_runtime,local_backend}.py`、`packages/core/wenyi_core/pipeline/orchestrator.py`）

---

## 3. 技术栈总览（来源为 manifest/config/代码，非运行结果）

| 领域 | 技术与关键版本/依赖 | 依据 |
| --- | --- | --- |
| Core/CLI/Backend 语言 | Python ≥3.10（CI 覆盖 3.10/3.12）；`uv` 工作区 | `pyproject.toml`、`packages/*/pyproject.toml`、`.github/workflows/tests.yml` |
| Core 运行依赖 | pydantic 2、httpx/httpx2、openai、google-genai、tenacity、json-repair、tiktoken、regex、PyYAML、BeautifulSoup4、lxml、pypdf、markdown-it-py/mdit-py-plugins、latex2mathml | `packages/core/pyproject.toml:11-25` |
| 原生格式引擎 | Rust 1.89+、PyO3 `=0.29.2` cdylib `_epub_native`、html5ever 0.39、quick-xml `=0.41.0`、roxmltree、lopdf `=0.47.0`、zip `=2.6.1`、rayon、sha2 | `packages/core/rust/Cargo.toml`、`packages/core/hatch_build.py` |
| Web API/Worker | FastAPI≥0.115、Uvicorn、psycopg 3 + pool、Redis、Arq≥0.26、python-multipart | `packages/backend/pyproject.toml`、`apps/api/pyproject.toml` |
| Desktop backend | Uvicorn、keyring≥25、wenyi-backend | `apps/desktop/backend/pyproject.toml` |
| Desktop 宿主 | Rust/Tauri 2（tray-icon）、tauri-plugin-updater、reqwest 0.13（Windows native-tls/schannel；其它 rustls）、cap-std、rfd、semver、chrono、zip | `apps/desktop/Cargo.toml`、`apps/desktop/tauri.conf.json` |
| 前端 | React 19.3、React Router 7、TanStack Query 5、TanStack Virtual、Radix UI、Tailwind CSS 3、Sonner、Vite 8、TypeScript（根/UI `^5.9.3`，apps `^7.0.2` 双版本共存）、Playwright `^1.65.1` | `packages/ui/package.json`、`apps/{web,desktop/frontend}/package.json`、根 `package.json`、`pnpm-lock.yaml` |
| Node/包管理 | Node `^26.13.0`、pnpm `9.15.9`（lockfile） | 根 `package.json`（engines/packageManager）、`pnpm-workspace.yaml` |
| 文档站 | VitePress（docs/.vitepress；`docs/zh` 镜像） | `docs/package`/scripts、`docs/development/index.md` |
| 工程检查 | Ruff（target py310、E/F/W/I、line-length 100）、Pyright（basic 模式，pyrightconfig.json）、pytest + xdist + rerunfailures、pytest-cov（仅报告）、cargo test/nextest、Playwright、`scripts/contract/schema.mjs`、`scripts/style/tokens.mjs` | `pyproject.toml`、`pyrightconfig.json`、`justfile`、`.github/workflows/*` |

---

## 4. 仓库布局（顶层）

| 路径 | 角色 |
| --- | --- |
| `packages/core/` | `wenyi_core` Python 引擎 + 内置 `pipeline/` + `packages/core/rust` 原生扩展 + 175 个测试文件（core 测试根） |
| `packages/backend/` | `wenyi_backend` 共享 HTTP 契约、路由、应用服务、执行编排、workers、端口 |
| `packages/cli/` | `wenyi_cli` 本地 CLI（`wenyi` 命令） |
| `packages/ui/` | 共享 React 页面/组件/平台服务契约/API client/WS/i18n/样式 |
| `packages/shared-schema/` | 由离线 OpenAPI 生成的 TS 类型（`api.d.ts`、`desktop.d.ts`）与 IPC 错误码 |
| `apps/api/` | Web API + 后台 worker 装配（FastAPI、PostgreSQL DAL/storage_pg、Arq、迁移） |
| `apps/web/` | Web 宿主入口、平台适配、Vite/Playwright 配置与 E2E |
| `apps/desktop/` | Tauri Rust 宿主 `src/`、React 桌面入口 `frontend/`、Python 本地 backend `backend/wenyi_desktop/`、图标/配置 |
| `docs/` | 用户/开发/SDK 文档与网站（上游继承；个人版维护文档统一在 `maintenance/`） |
| `scripts/` | contract（OpenAPI→TS）、dev（desktop/sidecar）、release（版本/打包/更新清单）、style tokens |
| `deploy/`, `docker/` | Compose 文件与 Dockerfile（Web 部署镜像） |
| `.github/workflows/` | Tests、Desktop 打包/发布、CLI 构建、PyPI 发布、文档部署 |
| `.agents/skills/` | 上游工作流 skills（`land`、`release-notes`；见独立化风险） |
| `maintenance/` | **本阶段建立的个人维护知识库/审计/规划/报告唯一根目录**（`README.md`） |

---

## 5. 规模与测试静态度量（2026-12-25，未运行）

> 行数口径：除非注明，均为非空行（`Get-Content | Measure-Object -Line`）；含空行总行数为 Rust Desktop 15,497、共享 UI 14,033、Rust Core 13,893（`SOURCE_COVERAGE.md` 同口径）。

| 指标 | 数值 | 来源/说明 |
| --- | ---: | --- |
| 跟踪文件总数 | 1,404 | `git ls-files`（基线） |
| Core Python 非测试 | 249 文件 / 40,332 行 | `packages/core/wenyi_core`（含根级模块） |
| Backend/API/Desktop backend/CLI Python 非测试 | 127 文件 / 15,964 行 | 四个目录 |
| Python 测试 | 326 文件 / 73,618 行 | 5 个 pytest 测试根 |
| Python 测试函数 `def test_*` | **3,049**（静态） | AST：core 2,152/175 文件；backend 218/45；cli 109/14；api 198/30；desktop backend 372/39 |
| Rust Core 原生扩展 | 36 文件 / 13,156 行 | `packages/core/rust/src`（含内联测试） |
| Rust Desktop 宿主 | 29 文件 / 14,619 行 | `apps/desktop/src`（约 5,724 行在 `mod tests`；约 210 个 `#[test]`） |
| 共享 UI TS/TSX | 114 文件 / 13,634 行 | `packages/ui/src` |
| Web+Desktop 入口 TS/TSX | 32 文件 / 2,550 行 | `apps/{web,desktop/frontend}/src` |
| 前端测试/E2E 文件 | 146 文件 / 16,789 行 | Web 56 个 spec、Desktop 36 个 spec、UI 9 个 Node 测试等 |
| 最长 Python 函数（非测试） | 426 行；404 行 | `commands/workflows.py:34 register_workflows_commands`；`pipeline/review/review_chunks.py:66 ReviewChunkService.review_chapter` |
| 最长 Python 类 | 约 1,402 行 | `local_backend.py:87 LocalBackend`；次为 `SqliteStorage` 约 1,290 行 |
| TODO/FIXME/HACK/XXX（非测试源） | 0 | grep 结果（说明无显式标记，不代表无债务） |

> 所有测试计数为静态文件统计，**未运行 pytest/cargo/Playwright**；不得视为通过/覆盖率证据。

---

## 6. 架构核心原则（由代码与架构测试确认的关键约束）

1. **薄编排 façade**：`pipeline/orchestrator.py:Orchestrator` 只组装服务、路由步骤、持有锁作用域；禁止直接导入 `steps`/`formats`/`glossary`/`llm`、创建线程池、直接读写状态。`packages/core/tests/test_architecture_boundaries.py` 强制检查（`VERIFIED`）。
2. **公开引擎积木 vs 内置流程**：`wenyi_core/__init__.py` 懒加载公开步骤/模型；`steps/` 基于 `ModelStep`/`Agent`，`pipeline/` 像外部调用者一样使用公开名称；`formats/` 只依赖 `text/models/files` 不依赖 `steps`/`llm`/`pipeline`；`steps/agents/` 不依赖 `pipeline`。`PIPELINE_FORMAT_IMPORTS` 少数兼容项只减不增（`segmenter.load_document`、`documents.paragraph_units`、`markup.placements.PlacementRecord`）。
3. **存储端口隔离**：领域服务通过 `Storage`/`ArtifactStorage` 端口运行；CLI 用文件 + JSON/JSONL + 术语 SQLite；Desktop 注入 `SqliteStorage`；Web 注入 `PostgresStorage`；不存在“领域服务直接打开生产 SQLite/写文件状态”的合法路径（但 `Storage` 路径属性与 `ReviewRunStore` 仍有已知缺口，见 `audit/dependency-analysis/COUPLING_ANALYSIS.md`、`reports/stage2/technical-debt-inventory.md`）。
4. **平台端口/上下文显式化**：`wenyi_backend` 不导入 Web/Desktop 适配器、PostgreSQL/Redis/Arq/keyring；各应用/worker/任务通过显式 `BackendContext`/端口与 `ContextVar` 桥获取请求/任务作用域身份（`packages/backend/wenyi_backend/context.py:1-6`）。
5. **格式身份稳定**：`Segment`/章节索引/锚点/注释/DOCX 样式/`babeldoc_id` 等是持久化身份；源文件以 `source_sha256` 绑定，`target is None` 表示待翻译、`""` 也是有效译文（导出层对空串的回退是已知不一致，TD-17）。
6. **Review 影子状态与显式 Autofix 发布**：Review 引擎只能修改本次运行的影子 target/overlay，不写正式章节；只有 `ReviewAutofixService`/`AutofixPublisher` 在持久化 `autofix/index.json`（含 before/target hash）后可在 `review_autofix` 启用时更新正式 segment target；不改 manifest 或术语库。
7. **用量与事件的追加账本**：`usage.json`/review usage 由 `UsageCoordinator` 两阶段 journal（`prepare_usage_commit` → `recover_usage`）绝对量发布，目标是恢复/重试不重复计费（共享 client 条件性风险见 TD-03）。
8. **外部集成进程隔离**：BabelDOC 仅通过 HTTP bridge（`formats/pdf_bridge`）访问，AGPL 代码不进入主仓依赖；MinerU 通过 HTTPS API + 临时目录流式下载。
9. **原子发布**：`files/atomic_write.py`、`files/publish.py:publish_target`、`storage/chapter_publication.py:ChapterPublication`（章+manifest 双写日志）、`RunStore` 初始化 manifest 最后提交、导出快照（File/SQLite 内存快照、PG `REPEATABLE READ READ ONLY`）、workspace publication 索引与 approval digest。
10. **个人版治理**：`maintenance/` 为唯一维护资料根；独立化方案（本地 remote 解耦 + GitHub Leave fork network）尚未执行；本阶段禁止业务代码/Prompt/算法/DB/依赖/API 修改。

---

## 7. 核心入口速查

| 场景 | 入口（文件:符号/行） | 主要下游 |
| --- | --- | --- |
| CLI 命令 | `packages/cli/wenyi_cli/main.py:main` → `cli.py` → `commands/*`、`model_commands.py` | Core `Orchestrator`/`BookWorkflow` 或 Engine |
| Python SDK | `packages/core/wenyi_core/__init__.py`（公开导出清单）；`engine.py:Engine`；`project.py:Project`；`pipeline/workflow.py:BookWorkflow` | `ModelStep`、`formats.documents`、`Project` SQLite |
| 内置整书流程 | `pipeline/orchestrator.py:Orchestrator.run/run_review/run_assemble/run_steps/run_all` | 六阶段服务（prepare/annotation/translation/review/review_autofix/finalization） |
| 翻译核心 | `pipeline/translate/translation.py:TranslationService.run`；`steps/translator.py:Translator`；`steps/agents/translator.py` | batches、glossary、annotations、LLM router、storage |
| Review/Autofix | `pipeline/review/review_workflow.py:ReviewService.run_session`；`pipeline/autofix/review_autofix.py:ReviewAutofixService` | `ReviewRunStore`、review agents/evidence、`AutofixPublisher` |
| 格式 ingest/export | `formats/ingest/segmenter.py:load_document`；`formats/documents.py:read/write`；`formats/book_export.py:BookExport`；`formats/assemble/writer.py:assemble` | readers/writers、`_epub_native`、MinerU/BabelDOC bridge |
| LLM/Provider | `llm/base.py:LLMClient`；`llm/router.py:RoutedLLMClient`；`llm/configuration.py:LLMConfig`；`llm/operations.py`；`llm/registry.py:PROVIDERS` | provider adapters、routing/limits/retrying/usage |
| Web API | `apps/api/wenyi_api/main.py:create_app`；`packages/backend/wenyi_backend/application.py:create_app`；`routers/*`；`workers/__init__.py` | `BackendContext`、`PostgresRepository`、`PostgresStorage`、Arq |
| Desktop 宿主 | `apps/desktop/src/main.rs`；`process.rs:Backend::spawn`；`apps/desktop/backend/wenyi_desktop/{desktop.py:main,main.py:create_app,local_backend.py:LocalBackend,local_runtime.py:LocalRuntime}` | Tauri WebView、Python sidecar、SQLite、keyring、plugin/updater |
| 前端 | `apps/web/src/main.tsx` / `apps/desktop/frontend/src/main.tsx` → `packages/ui/src/App.tsx`、`routes/manifest.tsx`、`platform/contracts.ts`、`api/client.ts`、`lib/ws.ts` | React Query、feature 页面、平台服务 |
| 维护入口 | `maintenance/README.md`、`maintenance/reports/stage3/DOCUMENTATION_INDEX.md` | 全部维护知识/审计/规划/报告 |

---

## 8. 主要数据/状态流一句话版本

- **章节翻译**：源文件 → `load_document` 解析为 `Document/Chapter/Segment` → `stage_document` 写章节 → 章节/批次经 `BatchPlan` 组装 Prompt → `Translator/Polisher` 模型调用 → `save_chapter` 保存 target/`target_before_polish` → 对齐 annotations/styles → 每批术语抽取/笔记 → 章末全章抽取 + `save_chapter_with_status(DONE)` → 所有章完成后标题/目录翻译 → 导出（快照 → writer / 原生引擎/BabelDOC）。（详见 `../translation/TRANSLATION_PIPELINE.md`、`../data-model/DATA_FLOW.md`）
- **Review**：书完成 → `ReviewService` 打开/复用 review 目录 → 每轮按 chunk 扫描 + 证据 agent + 冲突仲裁 → 必要 fixer 生成 shadow 补丁并在下一轮复审 → 写入 `result.json`/issues/changes；若开启 autofix，先写 `autofix/index.json` 再按章发布正式译文。（详见 `../translation/REVIEW_PIPELINE.md`）
- **Web 任务**：API 准入写 PG jobs/exports → 入 Redis/Arq 队列 → Worker 抢占锁并执行/子进程 → 取消通过共享 `stop` 事件/轮询 pause/关停 → 结果与任务状态由 runner/adapter 事务提交；恢复任务定期扫描 2 分钟以上未完成队列任务。（详见 `../components/TASK_SCHEDULING.md`）
- **Desktop**：Rust 单实例锁 → 启动 Python sidecar（随机 token/端口、stdin 协议）→ WebView 通过 loopback API/WS + IPC 操作 → `LocalRuntime` 用 SQLite catalog + 每项目 `state.sqlite3`、本地线程/子进程跑任务；更新先备份再替换。（详见 `../components/DESKTOP_COMPONENTS.md`）

---

## 9. 质量现状与已知主要风险（摘要）

- 强项：架构边界测试、大规模离线 `FakeClient` 测试、契约 schema 生成/漂移检查、多浏览器 E2E、内容寻址工作区、检查点/账本设计、桌面原生文件安全边界、严格 fail-closed 源哈希/锚点校验（`VERIFIED` 源码；未运行）。
- 主要风险（证据见 `reports/stage2/technical-debt-inventory.md`、`../audit/*`）：
  - Web 默认鉴权/任务签名 fail-open 与 Compose 暴露（TD-01，Web 暴露时 P0）；
  - 术语抽取失败静默为空并 checkpoint（TD-02）、共享 client 用量协调器重复计费条件风险（TD-03）；
  - Web 删除无持久墓碑（TD-04）、Rust↔Python 升级备份契约无跨语言测试（TD-07）；
  - Desktop BabelDOC 插件未签名供应链（TD-05）、凭据 reveal 面（TD-27）；
  - `run_steps` 阶段间锁间隙/整章回写（TD-10）、Desktop 工作流并发无界（TD-13）、导出取消不可抢占与残留输出（TD-14）；
  - 原生引擎全局互斥与整书内存（TD-18）、旧 Python EPUB 死代码约 613 行（TD-21）、缓存身份/JSON 策略不一致（TD-24/25）、Review 恢复选择（TD-26）；
  - DOCX 导出保真度（TD-08）与若干测试/CI 缺口（TD-09/32）。
- 未验证：真实 PG/Redis/Arq、真实 LLM/MinerU/BabelDOC、打包 Tauri WebView/安装器、性能/内存基准、跨语言备份恢复回放。**本阶段为纯静态调查**。

---

## 10. 推荐阅读路径

| 目标 | 建议顺序 |
| --- | --- |
| 理解翻译如何端到端工作 | `translation/TRANSLATION_PIPELINE.md` → `TRANSLATION_SEQUENCE.md` → `TRANSLATION_PRINCIPLES.md` → `providers/PROVIDER_LAYER.md` |
| 研究审校/质量 | `translation/REVIEW_PIPELINE.md` → `QUALITY_CONTROL.md` → `data-model/STATE_MACHINE.md` → `TRANSLATION_ENGINEERING_THEORY.md` |
| 做术语/上下文相关开发 | `translation/TERMINOLOGY_SYSTEM.md` → `KNOWLEDGE_CONTEXT.md` → `TRANSLATION_MEMORY.md` → `data-model/DATA_MODEL.md` |
| 修改 Web/Desktop 或持久化 | `components/BACKEND_COMPONENTS.md` → `components/TASK_SCHEDULING.md` → `data-model/*` → `components/DESKTOP_COMPONENTS.md` → `audit/STABILITY_REVIEW.md` |
| 修改前端/交互 | `frontend/FRONTEND_ARCHITECTURE.md` → `audit/PERFORMANCE_REVIEW.md` → `reports/stage2/technical-debt-inventory.md`（TD-29/31/34） |
| 规划重构/裁剪/扩展 | `reports/stage2/refactoring-roadmap.md` → `planning/refactoring/REFACTORING_TRACKER.md` → `planning/removal-proposals/REMOVAL_PROPOSALS.md` → `planning/feature-proposals/EXTENSION_PROPOSALS.md` → `planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md` |
| 做安全/可靠性审查 | `audit/security/SECURITY_REVIEW.md` → `audit/STABILITY_REVIEW.md` → `audit/dependency-analysis/COUPLING_ANALYSIS.md` → `audit/MAINTAINABILITY_REVIEW.md` |
| 上手开发/测试/发布 | `engineering/DEVELOPMENT_AND_DEPLOYMENT.md` → `engineering/TESTING_AND_CI.md` → `reports/stage2/maintenance-system-design.md` |
