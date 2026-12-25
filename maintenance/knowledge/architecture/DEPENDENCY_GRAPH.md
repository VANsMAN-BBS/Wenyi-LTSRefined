# 模块依赖图（DEPENDENCY_GRAPH）

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

本文件给出 Wenyi 的**设计依赖方向**、**实际边界规则**、**近似静态导入图发现**及**运行期跨语言/网络依赖**。详细耦合问题与重构候选见 `../../audit/dependency-analysis/COUPLING_ANALYSIS.md`、`../../reports/stage2/technical-debt-inventory.md`。

> 方法限制：没有使用专门的依赖可视化工具或运行 import 扫描服务；静态近似图来自 Stage 2 的 AST 模块级分析（376 个非测试 Python 模块、1,639 条内部导入边、7 个 SCC），并对边界测试逐条阅读。动态调用（注册表、懒导入、DI、回调）按源码确认。**静态 SCC ≠ 运行期循环导入**。

---

## 1. 设计依赖方向（源码/架构测试确认，`VERIFIED`）

```text
┌────────────────────────────── 入口层 ──────────────────────────────┐
│ CLI (wenyi_cli)   Web API / Workers (wenyi_api + wenyi_backend)     │
│ Desktop backend (wenyi_desktop / local_runtime / local_backend)     │
│ SDK: wenyi_core.Engine + Project ; pipeline.workflow.BookWorkflow   │
└───────────────┬─────────────────────────────────────────────────────┘
                │ 调用（通过显式端口/参数/上下文）
                ▼
┌──────────────────────── 流水线编排（薄 façade）────────────────────┐
│ pipeline.orchestrator.Orchestrator                                  │
│   ├─ pipeline.run.PipelineRuntime（client/steps/usage/language）     │
│   ├─ pipeline.prepare.PreparationService                            │
│   ├─ pipeline.annotate.AnnotationService / DocxStyleService         │
│   ├─ pipeline.translate.TranslationService                          │
│   ├─ pipeline.review.ReviewService                                  │
│   ├─ pipeline.autofix.ReviewAutofixService                          │
│   └─ pipeline.finalize.AssemblyService                              │
└───────┬──────────────────────────────┬──────────────────────────────┘
        │ 仅通过公开名称/端口          │
        ▼                              ▼
┌──────────────────────┐    ┌─────────────────────────────────────────┐
│ 领域服务/存储协议    │    │ 公开模型步骤/引擎                        │
│ storage.* (端口实现) │    │ steps/* → steps/agents/* → text/ llm/    │
│ glossary.* / review.*│    │ i18n/ ; formats（读/写器）/ models/ files │
│ editing.*            │    │ （与 pipeline 相互独立，见下）            │
└──────────┬───────────┘    └──────────────────┬──────────────────────┘
           │                                   │
           ▼                                   ▼
┌──────────────────────────── 外部/平台适配（可替换）───────────────────┐
│ CLI: FileStorage + SQLite glossary    SDK: Project(SQLite)            │
│ Web: PostgresRepository/PostgresStorage + Redis/Arq                  │
│ Desktop: SQLite catalog/per-project SqliteStorage + local runner      │
│ 外部: LLM providers / MinerU / BabelDOC HTTP bridge / native Rust     │
└───────────────────────────────────────────────────────────────────────┘
```

关键设计规则（`VERIFIED` 源码 + `packages/core/tests/test_architecture_boundaries.py` 等）：

1. **`pipeline/` 必须像外部调用者**：pipeline 通过 `from wenyi_core import ...` 使用公开 steps，不直接导入 `steps.agents`、内部 LLM/格式实现；相对导入只在 pipeline 内部。
2. **`orchestrator.py` 是薄 façade**：边界测试禁止其导入 `formats/glossary/llm/steps`、创建 `ThreadPoolExecutor`、调用文档/模型 API；它只组装服务、路由步骤、持有锁。
3. **下层服务不得反向导入 `orchestrator.py`**（`test_no_lower_module_imports_orchestrator`）。
4. **阶段包有向无环**（`STAGE_IMPORTS`）：`translate → annotate`、`autofix → annotate, review`；其余跨阶段依赖被禁止；`prepare/translate/annotate/review/autofix/finalize` 均可依赖 `run/`。
5. **agent 隔离**：`steps/agents/` 只供公开 steps 使用；不能导入 `pipeline.*`、`review.run_store`、`review.evidence`（例外清单当前为空 `AGENT_PIPELINE_EXEMPTIONS = {}`）。
6. **格式边界**：`formats/markup/` 不依赖 pipeline/LLM/具体 writer；`formats/` 不导入 `steps`、`llm`、`pipeline`（允许 `text/models/files` 与 `text` 对齐原语）；`engine` 独立于 formats/pipeline/storage。
7. **pipeline↔format 仅 3 个历史兼容导入**（`PIPELINE_FORMAT_IMPORTS`，只减不增）：
   - `formats/documents.py: paragraph_units`
   - `formats/ingest/segmenter.py: load_document`
   - `formats/markup/placements.py: PlacementRecord`
8. **平台边界**：`wenyi_backend` 不导入 Web/Desktop 适配器、PG/Redis/Arq/keyring；HTTP 层以外只有 `packages/backend/wenyi_backend/execution/bindings.py` 被允许绑定 `Orchestrator`（`ORCHESTRATOR_COMPOSITION_BOUNDARIES`）；其他平台模块通过端口获取能力（`test_platform_layers_do_not_import_the_orchestrator`）。
9. **存储边界**：领域服务经 `Storage`/`ArtifactStorage` 端口；CLI 文件、SQLite、PG 各自实现；低层不得导入 `orchestrator`（测试覆盖）。已知泄漏：路径属性 `run_dir/source_dir/reviews_dir` 与 `ReviewRunStore`（见 §4 与耦合分析）。
10. **BabelDOC 进程隔离**：只允许通过 `formats/pdf_bridge` HTTP 客户端访问；不向 Core/CLI 加入 `babeldoc`/`pdf2zh` AGPL 依赖（`formats/pdf_bridge/__init__.py` 注释与依赖清单）。

---

## 2. 实际静态导入图（近似；`[事实/推断]`）

度量（Stage 2 脚本）：376 个非测试 Python 模块、1,639 条内部导入边（规范化为模块级），7 个强连通分量（SCC > 1）。内部包名：`wenyi_core`、`wenyi_backend`、`wenyi_cli`、`wenyi_api`、`wenyi_desktop`。

### 2.1 高 fan-in（最常被内部导入）— 核心契约点

| 模块 | 导入方数量（近似） | 说明 |
| --- | ---: | --- |
| `wenyi_core.config` | 55 | 配置模型/Config 被几乎所有领域服务使用；改字段/默认值影响面最大 |
| `wenyi_core.models.document` | 44 | `Segment/Chapter/Document` 数据契约；格式/流水线/存储/审阅共享 |
| `wenyi_backend.context` | 39 | FastAPI/worker 应用上下文桥；协议/端口集中 |
| `wenyi_core.llm.base` | 29 | `LLMClient` 公共接口与事件/重试分类依赖 |
| `wenyi_core.models`（包导出） | 28 | 纯模型（GlossaryTerm 等） |
| `wenyi_core.errors` | 27 | 异常类型 |
| `wenyi_core`（公开包入口） | 23 | 懒加载公开名称；静态图上表现为环的根源之一 |
| `wenyi_core.models.glossary`、`events`、`formats.markup` | 21–22 | 术语/事件类型/格式标记 |
| `wenyi_core.llm.configuration`、`routing`、`usage`、`storage.protocol`、`i18n.policy.models` | 19–20 | 缓存/路由/账本/存储接口/策略模型 |

### 2.2 高 fan-out（内部导入最多）— 集成中心

| 模块 | 内部导入数（近似） | 说明 |
| --- | ---: | --- |
| `wenyi_core`（包） | 24 | 公开名称再导出 |
| `wenyi_desktop.main` | 24 | Desktop 应用装配（路由/运行器/设置/凭据/插件/更新） |
| `wenyi_core.engine` | 23 | SDK 外观组装 steps/models/llm |
| `wenyi_core.steps.reviewer` | 21 | Reviewer/Reviser/EvidenceReviewer 与协议共用 |
| `wenyi_core.pipeline.review.review_workflow` | 20 | Review 编排中心 |
| `wenyi_core.formats.documents` | 19 | 格式/Unit 映射中心 |
| `wenyi_core.pipeline.translate.translation` | 18 | 翻译编排中心 |
| `wenyi_backend.application` | 18 | 共享 FastAPI 装配 |
| `wenyi_api.adapters` | 18 | Web 平台上下文装配 |
| `wenyi_desktop.local_backend` | 18 | Desktop 本地 catalog/storage 大中心 |
| `wenyi_core.editing.book` | 17 | 编辑工作区外观 |

### 2.3 近似 SCC（强连通分量）及解释

| 大小 | 主要成员（节选） | 解读 |
| ---: | --- | --- |
| 27 | `wenyi_core`、`pipeline.{orchestrator, custom...}`、`editing.book/execution`、`pipeline.annotate.*`、`pipeline.autofix.*`、`pipeline.finalize.*`、`formats.*`、`pipeline.translate/run/prepare...` 等 | **多数是静态假环**：pipeline 顶部 `from wenyi_core import ...` 解析到包 `wenyi_core`，而 `wenyi_core/__init__.py` 懒加载名称到 pipeline/steps/formats；模块级静态图因而回指。还有局部 import（`runtime.get_store()` 内导入 `FileStorage`）、`TYPE_CHECKING` 边。**运行期是否互相循环导入未被测试执行验证；源码阅读未发现 import 失败路径** |
| 8 | `config`、`llm.{configuration,limits,operations,registry,retrying,routing,transport}` | `llm` 内部合法分层但紧耦合；`configuration` 在 validator 内局部导入 `routing.resolve_routes`/`registry.provider_spec` 打破初始循环；变更配置/路由/限额需同步测试 |
| 8 | `wenyi_desktop.{babeldoc_plugin,desktop,main,updates,workflow_child}` + `routers.{babeldoc_plugin,credentials,external_credentials}` | Desktop 进程/路由/插件/更新共享上下文与模型，天然高耦合；新增平台服务要留意启动/生命周期顺序 |
| 4 | `wenyi_api.{adapters,dal,db,db.pool}` | Web 装配↔DAL↔连接池；数据库层职责边界需靠代码规范保持 |
| 3 | `wenyi_backend.{context,execution.contracts,global_settings}` | 上下文/执行契约/全局设置互相引用（类型/请求上下文桥） |
| 2 | `wenyi_desktop.{config_rebuild,local_backend}`；`wenyi_desktop.{local_credentials,settings}` | 运行时/设置/凭据互调，符合装配关系，但类过大 |

> 结论：**不要把 SCC 数量当作循环依赖 bug 数量**；真实风险集中在「大 fan-in 契约（document/config/context/llm base）改动」与「高 fan-out 集成中心（LocalBackend/application/orchestrator/review/translation）」；真正的循环导入需运行环境/测试确认。环保守起见，新增依赖应遵守 §1 规则，禁止扩大兼容列表。

---

## 3. 各层依赖细节

### 3.1 依赖方向（模块级）

```mermaid
flowchart LR
  subgraph Entry["入口/宿主"]
    CLI["wenyi_cli"]
    WEB["wenyi_api + wenyi_backend"]
    DESK["wenyi_desktop + Tauri Rust + Desktop UI"]
    SDK["wenyi_core.Engine / Project"]
  end
  subgraph Pipe["pipeline（内置流程）"]
    ORC["orchestrator（薄 façade）"]
    PREP["prepare / run / translate / annotate / review / autofix / finalize"]
  end
  subgraph Domain["领域/公开步骤/引擎"]
    STEPS["steps → steps.agents"]
    LLM["llm（providers / routing / limits / retrying）"]
    TEXT["text / models / i18n"]
    FMT["formats（读/写/标记/PDF bridge）"]
    GLOS["glossary / review（模型+记录）"]
    EDIT["editing（workspace/epub）"]
    STORE["storage（protocol / File / SQLite / RunStore）"]
    FILES["files"]
  end
  subgraph Ext["外部/平台"]
    PG["PostgreSQL + Redis/Arq"]
    NATIVE["Rust _epub_native"]
    EXTSVC["LLM APIs / MinerU / BabelDOC bridge"]
    OS["OS keyring / WebView / 文件系统"]
  end
  CLI --> ORC
  WEB --> ORC
  DESK --> WEB
  ORC --> PREP
  PREP --> STEPS
  PREP --> FMT
  PREP --> GLOS
  PREP --> STORE
  STEPS --> LLM
  STEPS --> TEXT
  FMT --> TEXT
  FMT --> NATIVE
  FMT --> EXTSVC
  GLOS --> STORE
  EDIT --> FMT
  EDIT --> STORE
  WEB --> PG
  WEB --> STORE
  DESK --> OS
  LLM --> EXTSVC
  STORE --> PG
```

> 图中箭头为“依赖/调用方向”（近似汇总；`pipeline` 对公开 `wenyi_core` 名称的 ring 在图里表现为 PREP→STEPS；不表示所有子模块直接相互访问）。`formats/pdf_bridge`→BabelDOC 仅为 HTTP；不包含 AGPL 库导入。

### 3.2 平台边界与测试约束（`VERIFIED`）

| 边界 | 执行证据 | 说明/已知缺口 |
| --- | --- | --- |
| Core 架构边界 | `packages/core/tests/test_architecture_boundaries.py`（约 726 行；`FORBIDDEN_TOP_LEVEL`、`SERVICE_MODULES`、`STAGE_IMPORTS`、`PIPELINE_FORMAT_IMPORTS`、`AGENT_PIPELINE_EXEMPTIONS={}`、`FILE_STORAGE_PATH_GAPS` 等） | 断言精确计数/允许列表（如 `len(staged)==28`），重构需同步更新；测试本身未运行 |
| Backend 平台边界 | `packages/backend/tests/test_backend_boundaries.py`（据审计：禁止 wenyi_api/wenyi_desktop/psycopg/redis/arq/keyring/sqlite3 导入；共享 backend 不导入 local_backend；execution 服务不用 current_context/dal/paths；只有 bindings 导入 Orchestrator） | 与 `AGENTS.md` 一致；仍有少量 ambient `current_context()` 残留（`source_upload`/`model_registry`/dependencies） |
| 前端平台边界 | `packages/ui/tests/platform-boundaries.test.mjs`、`public-surface.test.mjs`、`apps/web/vite.config.ts:69-85` | 共享源码禁 `fetch/WebSocket/localStorage`、host 导入；构建后包再次扫描防止 Desktop 标记进入 Web |
| Schema 边界 | `scripts/contract/schema.mjs`、`scripts/contract/openapi_snapshot.py`、`test_offline_schema.py` | 共享与 Desktop 各生成独立 schema；Desktop 部分路由 `include_in_schema=False` → 类型手写（TD-29） |
| 存储边界 | `test_storage_injection.py`、`test_file_storage.py`、`test_sqlite_storage.py`、`test_storage_pg_integration.py`、`test_architecture_boundaries.py` | 端口较宽，`Storage.run_dir/source_dir/reviews_dir` 与 `ReviewRunStore` 绝对路径为已知缺口（TD-12） |
| BabelDOC 隔离 | `formats/pdf_bridge/__init__.py`、`formats/pdf_bridge/client.py`、依赖清单、`test_babeldoc_bridge_client.py` | 仅 HTTP；个人版仍需评估上游 bridge 版本兼容 |

### 3.3 跨语言/运行时依赖（不能仅靠 Python import 图体现）

1. **Python ↔ Rust `_epub_native`**：`formats/markup/epub_dom.py` 等导入 `_epub_native`（PyO3 cdylib）；EPUB/DOCX/FB2/TXT/MD/EPUB 编辑/生成原生路径无 Python fallback（原生 `ModuleNotFoundError` 时 `epub_dom.xhtml_tokens=None` 仅用于测试兼容）。JSON/bytes 载荷和手写 `_epub_native.pyi` 是隐式契约；Rust 构建是 Core 安装必需（`hatch_build.py`）。证据：`packages/core/rust/src/lib.rs`、`formats/markup/_epub_native.pyi`、`hatch_build.py`、审计 §D。
2. **浏览器/WebView ↔ API/WS**：`packages/ui/src/lib/http.ts`、`api/client.ts`、`lib/ws.ts`；Desktop 用 loopback 端口/随机 token，Web 用 `/api` + Bearer（可从 localStorage 读取 `wenyi_token`）；WS 首帧认证。Desktop Rust 通过 `window.__WENYI_DESKTOP__`/`__TAURI_INTERNALS__` 注入 token/命令，22 个 IPC 命令。
3. **前端 ↔ 后端契约**：`packages/shared-schema` 从 Python FastAPI OpenAPI 离线生成；API path 字符串在 `api/client.ts` 手写，不在 TS 编译期校验路径；Desktop 隐藏路由/更新协议为手写（TD-29）。
4. **后端跨进程**：API ↔ PostgreSQL/Redis/Arq workers ↔ workflow/export child 进程；任务 payload 经 HMAC 签名；PG advisory locks 是跨进程互斥语义的基础；`BackendContext` 的 `ContextVar` 在 ASGI 请求和 worker 任务边界绑定，线程池需 `to_thread`/`copy_context` 保留。
5. **Desktop Rust ↔ Python sidecar**：stdin/stdout 私有协议（`WENYI_READY`/`WENYI_DIAGNOSTIC`/`WENYI_NOTICE`/`WENYI_FAILED`）、环境 token/数据根、stdin EOF/关闭命令/watchdog；Rust updater 写备份 → Python 恢复。
6. **插件注册/动态加载**：
   - LLM `registry.PROVIDERS` 按字符串 kind 懒导入 provider 模块/类（`registry._module`）；provider options 类由配置校验动态检查。
   - `i18n` policy/tasks 由注册的 operation/registry 与 `tasks.py` 枚举驱动；`i18n/data` 运行时资源加载（`importlib.resources`）。
   - Desktop `BabeldocPlugin` 从外部清单下载/解压/启动独立可执行 bridge（非进程内插件）。
   - `pipeline` 定制 `BookCustomization.step(...)` 可替换 step 子类（测试/扩展点）。
   - 没有发现运行时热加载任意 Python 第三方的通用插件系统（除上述注册/外部 bridge）；如后续引入需在架构文档限制。

---

## 4. 契约漂移/隐式依赖（要点；详见耦合分析）

- `PipelineRuntime.llm_config` 与 `config.llm` 两份快照；缓存身份使用 `config`/`llm_config` 的具体代码路径需一致（否则指纹与路由漂移）——见 `TD-25` 相关。
- `Storage` 协议与三个 adapter 在 missing errors、savepoint/回滚、锁重入上并非完全一致（`KeyError` vs `FileNotFoundError`、File `state_lock` 无回滚、PG 直接写方法不取 state lock）→ 调用方必须知道后端差异（TD-11/12）。
- `ReviewRunStore` 默认 `FileArtifacts` + 绝对路径 vs artifact key：Storage 注入/非文件后端面临双轨寻址（TD-12）。
- `steps/agents/glossary_extractor.py` 导入 `Storage`、`pipeline/review/review_rounds.py`/`autofix_verification.py` 直接调用 `GlossaryStore.terms_in`、`editing/book.py` 导入 pipeline 定位函数：架构测试未覆盖的边界偏差。
- Rust/Python 共享的格式身份/JSON 载荷（`_epub_native.pyi` 手写、`docx_writer._SEGMENT_FIELDS`、`epub_native.options` keys vs Rust serde struct）无生成式 schema（TD-20）。
- 前端 query key/WS 事件映射跨 8+ 文件靠约定，`chapterIssues` 缺失效映射（TD-31）。
- Desktop update/backup manifest/attempt 格式在 Rust 与 Python 两处维护（TD-07）。

---

## 5. 第三方依赖分布（按运行区域；`VERIFIED` 来自 manifest/import 搜索，版本见 manifest）

| 区域 | 关键第三方依赖 | 备注 |
| --- | --- | --- |
| Core Python | `openai`、`google-genai`、`httpx/httpx2`、`tenacity`、`pydantic`、`json-repair`、`tiktoken`、`regex`、`PyYAML`、`beautifulsoup4`、`lxml`、`pypdf`、`markdown-it-py`/mdit-py-plugins、`latex2mathml` | 版本/行为与重试、流式解析、token 预算/缓存强烈相关；详见 `../providers/PROVIDER_LAYER.md` |
| 原生 Rust | `pyo3`、`html5ever`、`quick-xml`、`roxmltree`、`lopdf`、`zip`、`flate2`、`rayon`、`sha2`、`regex`、`indexmap`、`chardetng`、`encoding_rs`、`percent-encoding`、`base64` | 精确 pin 多处；升级=解析/导出行为风险 |
| Web backend/API | `fastapi`、`starlette`（FastAPI 依赖）、`uvicorn`、`psycopg`/`psycopg-pool`、`redis`、`arq`、`python-multipart` | PG/Redis/Arq 语义深入调度/恢复 |
| Desktop Python | `keyring`、`uvicorn`、`wenyi-backend`、`wenyi-core` | keyring 决定安全存储 vs session 回退 |
| Desktop Rust | `tauri` + 插件、`reqwest`、`serde/serde_json`、`cap-std`、`rfd`、`semver`、`chrono`、`zip`、`sha2`、`same-file`；平台 FFI（windows-sys/windows、objc2、gtk/webkit2gtk、dbus 等） | 构建/签名/平台 WebView 兼容风险（TD-32/33） |
| 前端 | React/React DOM、React Router、TanStack Query/Virtual、Radix UI、Tailwind CSS、Sonner、Vite、TypeScript、Playwright、react-markdown/remark-gfm/mdast-util-to-string、lucide-react、zod、react-hook-form、@hookform/resolvers、react-dropzone、diff、clsx、tailwind-merge、class-variance-authority、react-dropzone | `zod`/`react-hook-form`/`@hookform/resolvers`/`react-dropzone` 当前源码未发现导入（死依赖 TD-34）；TS 双版本 |
| 工程/测试 | pytest、pytest-xdist、pytest-rerunfailures、pytest-cov、ruff、pyright、pre-commit、twine、cibuildwheel、uv、pnpm、just、Playwright、cargo-nextest（CI）、PyInstaller（sidecar） | 详见 `../engineering/*` |
| 运行基础 | PostgreSQL 16、Redis 7-alpine（Compose）、Docker、nginx、SQLite (stdlib) | 无额外 ORM/迁移框架（原生 SQL/schema.sql） |

---

## 6. 事实 / 推断 / 未知

**事实（VERIFIED）**：§1 的边界规则与允许列表来自架构测试源码与直接阅读；§3.2 的平台边界测试来自对应测试文件；§3.3 的跨语言/网络路径与插件注册来自代码/配置；§5 依赖来自各 manifest 与 import 检索；§2 的 fan-in/fan-out/SCC 为 Stage 2 近似静态脚本结果，非运行期追踪。

**推断（INFERRED）**：SCC 中大部分为懒加载公共入口/局部导入造成的静态环；尚未发现运行期导入失败，但未运行测试确认。耦合影响面和“核心模块不应轻改”的判断基于 fan-in/职责重叠/跨语言契约与测试覆盖综合评估；需后续架构测试与运行验证。

**未知/待补**：精确运行时调用图、线程/进程间全量通信时序（由 `../components/TASK_SCHEDULING.md`、`../translation/TRANSLATION_SEQUENCE.md` 近似重建）；Rust 模块内部依赖（按文件职责而非自动 import 图审计）；未发现其它隐藏动态加载/反射（除已述 provider/policy/agent/customization/插件）。完整耦合风险与候选见 `../../audit/dependency-analysis/COUPLING_ANALYSIS.md`。
