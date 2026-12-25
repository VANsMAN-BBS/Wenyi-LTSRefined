# Wenyi 架构依赖与耦合分析

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

## 0. 范围与方法

- 本文从**静态 import 结构、实际调用/数据契约、运行时动态加载、锁与环境状态**分析耦合；不修改代码、不运行测试/构建/服务。`VERIFIED` 表示直接读到的 import/符号/DDL/测试约束；`INFERRED` 表示由结构推导的影响；`UNKNOWN` 表示未完整追踪或无单一事实来源。
- 结构层面有一个重要前提：Wenyi 把 **Core**（`packages/core/wenyi_core`，含 pipeline/engine、格式、存储协议、审阅/工作区、Rust native）、**共享 Backend**（`packages/backend/wenyi_backend`，FastAPI 路由/应用服务/执行编排）、**两个宿主适配**（`apps/api/wenyi_api` 与 `apps/desktop/backend/wenyi_desktop`）、**CLI** 和 **前端/Desktop native** 分层。边界既有真实测试强制，也有被文档承认的缺口，不能只按目录名判断。
- 与 Stage 2 报告的关系：依赖图、SCC 统计和若干缺陷线索来自 Stage 2（`maintenance/reports/stage2/architecture-audit.md`、`technical-debt-inventory.md`、`refactoring-roadmap.md`）；本文用源码/配置复核了行号、模块名与关键路径。SCC/import 边计数若未重算，标注为 Stage 2 测量而非本次重跑。

---

## 1. 模块依赖总图

```mermaid
flowchart TD
    subgraph HOSTS[宿主入口]
        CLI["CLI packages/cli"]
        WEBAPI["Web API apps/api/wenyi_api"]
        WEBW["Web Arq workers"]
        DESK["Desktop sidecar wenyi_desktop"]
        TAURI["Desktop native Rust apps/desktop/src"]
        FRONT["Shared UI packages/ui + shared-schema"]
    end

    BE["wenyi_backend: application, context, routers, execution, ports, workers"]
    CORE["wenyi_core public facade __init__.py (lazy getattr)"]
    PIPE["wenyi_core.pipeline: orchestrator, workflow, prepare, translate, review, autofix, annotate, finalize, run"]
    EDIT["wenyi_core.editing: snapshot, workspace, publication, execution, source, book"]
    REVIEW["wenyi_core.review: run_store, session, models, evidence, conflicts, autofix_models"]
    FMT["wenyi_core.formats: ingest, assemble, markup, pdf_bridge, book_export"]
    STORE["wenyi_core.storage: protocol, file, run_store, sqlite, artifacts, locks, precision_archive, workspace"]
    LLM["wenyi_core.llm: registry, configuration, routing, router, limits, retrying, providers"]
    I18N["wenyi_core.i18n: policy, prompts, resources, data"]
    TEXT["wenyi_core.text: units, richtext, editor, alignment, tokens"]
    GLOSS["wenyi_core.glossary: store, rendering, notes"]
    RUST["Python extension _epub_native packages/core/rust"]
    EXTD["外部: PostgreSQL, Redis/Arq, OS keyring, BabelDOC bridge, LLM APIs"]

    CLI --> BE
    CLI --> CORE
    WEBAPI --> BE
    WEBAPI --> CORE
    WEBW --> BE
    DESK --> BE
    DESK --> CORE
    DESK --> EXTD
    TAURI --> DESK
    TAURI --> FRONT
    FRONT --> WEBAPI
    FRONT --> TAURI
    BE --> CORE
    BE --> PIPE
    CORE -. lazy names .-> PIPE
    CORE -. lazy names .-> EDIT
    CORE -. lazy names .-> FMT
    CORE -. lazy names .-> REVIEW
    PIPE --> CORE
    PIPE --> EDIT
    PIPE --> REVIEW
    PIPE --> FMT
    PIPE --> STORE
    PIPE --> LLM
    PIPE --> I18N
    PIPE --> TEXT
    PIPE --> GLOSS
    EDIT --> STORE
    EDIT --> REVIEW
    EDIT --> TEXT
    EDIT -. lazy import locate_input_run .-> PIPE
    REVIEW --> STORE
    REVIEW --> LLM
    FMT --> TEXT
    FMT --> I18N
    FMT --> STORE
    FMT --> RUST
    STORE --> GLOSS
    STORE --> TEXT
    LLM --> TEXT
    LLM --> I18N
    GLOSS --> TEXT
    WEBAPI --> EXTD
    DESK --> EXTD
```

### 1.1 允许的依赖方向（设计目标与测试）

- `AGENTS.md` 与 `docs/development/architecture.md` 规定：`CLI/Web/Desktop → Orchestrator → Runtime/Preparation/Translation/Annotation/Review/ReviewAutofix/Finalization → import wenyi_core (public steps)/formats/glossary/Storage`；`steps → steps/agents → text/llm`；`formats → text/models/files`，formats 不依赖 steps/llm/pipeline；`wenyi_core` 不依赖 CLI/HTTP backend。
- 共享 `wenyi_backend` 不导入 Web/Desktop 适配或 PostgreSQL/Redis/Arq/keyring/sqlite3；平台通过 `BackendContext` 显式注入。`packages/backend/tests/test_backend_boundaries.py:22-67` 用 AST 强制检查 `SHARED_FORBIDDEN`；Desktop 禁止 `wenyi_api`/psycopg/redis/arq（`:43`）；API 禁止 `wenyi_desktop`/keyring（`:45`）；禁止 `local_backend` 出现在共享后端（`:70-72`）；执行服务除 `bindings.py` 外禁止 `current_context`/`dal`/`paths`（`:75-98`）；`workers/tasks.py` 禁止导入 `wenyi_core.pipeline`/`formats.assemble`（`:92-98`）。`VERIFIED`（测试文本）；未运行。
- `packages/core/tests/test_architecture_boundaries.py` 另强制 Orchestrator 薄 facade（不导入 steps/formats/glossary/llm、无自有线程池；Stage 2 已核对）、pipeline 对 format 的剩余导入白名单只减不增、steps 的缓存身份/提示词稳定等；`test_orchestrator_contract.py` 检查编排装配。`VERIFIED`（Stage 2 与源码架构说明）。
- 前端边界：`packages/ui` 不能直接导入 `apps/web` / `apps/desktop/frontend`，不直接使用 `fetch`/`localStorage`/`WebSocket`，通过 `PlatformServices` 接口（`packages/ui/tests/platform-boundaries.test.mjs`；Stage 2 `architecture-audit.md:124`）。共享 UI 消费生成的 `packages/shared-schema` 类型。

### 1.2 与理想边界不一致的耦合（代码事实，非全部由测试覆盖）

| 耦合点 | 证据 | 性质/影响 | 置信 |
|---|---|---|---|
| `Storage` 协议泄露路径 | `storage/protocol.py:6-11,38-47` 暴露 `run_dir/source_dir/reviews_dir` 并自承契约缺口；`pipeline/prepare/input_preparation.py:61,117,130` 用 `source_dir`；`formats/assemble/writer.py:60,135` 用 `source_dir`；`pipeline/autofix/review_autofix.py:65`、`pipeline/review/review_workflow.py:202-240` 用 `reviews_dir/run_dir`；`editing/execution.py:41,150-152`；`formats/assemble/export_view.py:44` | 非文件后端（PG）也必须提供真实可写目录；复审/工作区与 artifact key 双轨，迁移到纯对象存储需改大量调用点；ReviewRunStore 仍可绕过 Storage 默认 `FileArtifacts`（`review/run_store.py:20-23,455-485`） | `VERIFIED` |
| Agent 直接依赖运行状态 | `steps/agents/glossary_extractor.py:28` 导入 `Storage`，`:198` 调 `load_manifest()`（Stage 2 已定位）；`pipeline/review/review_rounds.py:311`、`pipeline/autofix/autofix_verification.py:173`、`pipeline/translate/glossary_notes.py` 直接调用 `GlossaryStore.terms_in` | 让纯模型步骤/审阅服务知道持久化状态或 glossary 实现细节；单元测试需构造 Storage/GlossaryStore，替换存储/术语端口时易破 | `VERIFIED`（路径来自 Stage 2/Core 导入静态检查；本次未逐行重读每个调用） |
| `editing` 反向依赖 `pipeline` | `editing/book.py:34-40` 在 `_Project.locate` 内局部 `from ..pipeline.prepare.input_preparation import locate_input_run`；`editing/execution.py:132` 局部 `from ..pipeline.workflow import _private_runner` | 编辑工作区与 pipeline 形成运行时耦合（虽然是函数内导入，避免模块导入环但不消除语义依赖）；拆分 editing 为独立包需解 `locate_input_run` 与私有 runner | `VERIFIED`（本次读到 `editing/book.py:34-40`；execution 行来自之前审计/Stage2） |
| `formats` 依赖 `i18n.policy` | `formats/assemble/writer.py` 导入 `i18n.policy.*`（Stage 2 列）；`formats/assemble/export_view.py:11-12,49-57` 构造 `PolicyContext`/`resolve_policy` | formats 本应只读 `text/models/files`，现在又依赖策略/资源系统；policy 变更影响导出格式 | `VERIFIED`（Stage 2/部分读取） |
| `ReviewRunStore` 半脱离 Storage | `review/run_store.py:47-55,65-86` 仍用 `run_dir`/`os.path.join` 计算路径，实际 I/O 经 `_storage` artifact；`path()` 返回绝对路径；`_from_existing` 默认 `FileArtifacts` | 与 `tests/test_architecture_boundaries.py` 的 `FILE_STORAGE_PATH_GAPS` 记录并行；非 File 后端需要模拟 run_dir；review 的 key 与绝对路径双轨 | `VERIFIED` |
| 环境上下文泄漏到数据服务 | `wenyi_backend/routers/dependencies.py:16` 导入 `..workers.enqueue`；`source_upload.py:55-67` 的 `UploadedSource.fields()` 调 `current_context()`；`model_registry.py:24-47` 的 `project_registry_updates` 调 `current_context().settings_store.project_configs`；`routers/*` 普遍直接 `current_context()` | 路由外的单元测试/后台任务需要正确绑定 ContextVar；纯函数不可复用；线程/回调必须复制上下文。测试 `test_context_isolation.py`/`backend_boundaries` 部分覆盖 | `VERIFIED` |
| Core 携带 SQLite/File 适配实现 | `wenyi_core/storage/sqlite.py`（1,392 行）、`run_store.py`（878）、`file.py`、`sqlite_reader_index.py` 位于 core；`wenyi_core` 公共包被 CLI/SDK/API/Desktop 共用 | Core 发行包绑定 SQLite 实现和文件布局；Web API 进程也随 `wenyi-core` 带入 SQLite 代码/依赖（Python 标准库 sqlite3 无额外 wheel），但概念边界变宽；安全/依赖升级需同时考虑 Web | `VERIFIED`（目录/import） |
| 共享 `Storage` 协议过宽 | `protocol.py:26-98` 约 50 个方法：artifact、manifest/chapter、annotation、analysis、usage/timing、events、glossary、locks、export snapshot、batch checkpoints 混在一起；`BackendStorage` 再扩展（`context.py:46-58`） | 新增/替换存储成本高，难以用小 fake 隔离测试；接口默认方法/不同后端实现易漂移（见 TD-23） | `VERIFIED` |

### 1.3 依赖方向未被架构测试覆盖的盲区（`INFERRED`）

- `test_backend_boundaries.py` 检查的是**直接 import 的顶层模块名**（AST `Import/ImportFrom`，`module.split(".")[0]`），不会捕获通过 `importlib.import_module` 动态加载的跨层依赖，也不检查字符串/文件路径/环境变量耦合。因此：`BabeldocPlugin` 下载并启动外部二进制、`_epub_native` 的 pyo3 调用、`EntryPoint`/`PROVIDERS` importlib、`editing` 与 pipeline 的语义依赖都可能在边界测试通过时仍扩大耦合。
- 架构测试不覆盖 `wenyi_core.pipeline` 对 `storage` 具体实现（非 protocol）的导入，也不覆盖 Desktop 对 FastAPI/HTTPX 的传递依赖（见 §5）。`UNKNOWN`：是否有未被现有测试捕获的实际违规；本次只做了静态导入 grep（未发现明显 `wenyi_api`/`wenyi_desktop`/`psycopg` 等直接导入违规）。

---

## 2. 导入结构、间接依赖、循环与懒加载

### 2.1 已核对的导入/懒加载模式

| 模式 | 位置 | 作用/评价 |
|---|---|---|
| 公共 facade 懒加载 | `wenyi_core/__init__.py:22,201-205` 使用 `importlib.import_module(f"{__name__}.{module}")` + `getattr`；`TYPE_CHECKING` 块列公开名 | 避免导入 `wenyi_core` 即加载全引擎；静态分析里 `from wenyi_core import ...` 形成“回指根包”的伪循环（Stage2 SCC 的主因之一）；不改变运行时 API，但让依赖图工具/人类更难追踪实际来源 |
| 配置校验中的局部 registry 导入 | `wenyi_core/llm/configuration.py:177,192` 在 `expand_preset`/`validate_graph` 内 `from .registry import provider_spec`；`registry.py:13-14` 只在 `TYPE_CHECKING` 导入 `ModelConfig/ProviderConfig` | 打破 `configuration <-> registry` 的真实模块级环；代价是配置模型校验依赖全局 provider registry；新增 provider 需同步 `registry.PROVIDERS` 并保持此处局部导入 |
| editing 局部导入 pipeline | `editing/book.py:34-40`；`editing/execution.py:132` | 避免顶层环，但使 editing 功能在运行时依赖私有 pipeline 函数；非纯数据层 |
| Desktop main ↔ workflow_child | `wenyi_desktop/main.py:387-392` 在 lifespan 内 `from .workflow_child import workflow_supervisor`；`workflow_child.py:22` 顶层 `from .main import DesktopServices, assemble_context` | 通过生命周期内延迟导入避免模块环；若把 `create_app` 提到模块导入早期/更换启动顺序会引入真实环；测试 `test_desktop_entry`/`test_local_runtime` 覆盖部分路径 |
| pool ↔ adapters 局部导入 | `wenyi_api/db/pool.py:45-49` 的 `get_pool()` 内 `from ..adapters import postgres_repository`；`adapters.py:16` 顶层 `from .db import init_pool` | 打破 `pool` 与 `adapters` 初始化环；`get_pool` 是 ambient ContextVar 访问（非显式传入 pool），后台/测试必须绑定 context |
| Review 服务内局部导入 | `pipeline/review/review_workflow.py:64` 在 `_review_config_snapshot` 内导入 configured_operations/inference_snapshot；`review/session.py` 只导 `models` | 减少模块加载/环；使静态依赖图中 review_workflow → llm.operations 看似不存在；运行期存在 |
| ReviewRunStore 默认 FileArtifacts | `review/run_store.py:20-23,415,460,480` | 未注入 storage 时静默写本地 run_dir；跨平台调用忘记注入 `storage=store` 会落到 OS 文件，形成隐性分支 |
| Frontend/API 契约生成 | `packages/shared-schema/src/api.d.ts` 由 `scripts/contract/schema.mjs` + `lib` OpenAPI 导出（Stage2）；`packages/ui/src/api/client.ts` 手写方法 | 类型生成是离线脚本而非运行时动态；手写 client 若漏更新方法不会在 Python 侧报错，只在前端类型检查暴露；契约是跨语言强耦合面 |
| Rust native 扩展 | `packages/core/rust/Cargo.toml:10-14`（`name="_epub_native"`, `crate-type=["cdylib"]`, abi3-py310 pyo3）；`rust/src/lib.rs:170-184` 注册 `xhtml_tokens, peek, ingest, export, render_resources, render_html_bodies, append_about, generate_epub, parse_text, write_text, parse_fb2, fb2_title, fb2_binaries` 等 `#[pyfunction]`；`epub/edit/mod.rs:84-88`、`docx/mod.rs:72-73`、`pdf/mod.rs:25-29` 等子模块另注册函数 | Python formats 直接 `from wenyi_core.formats.markup import _epub_native`（如 `epub_reader.py:7`、`html_reader.py:15`、`docx_reader.py:11`、`text_reader.py:14`、`epub_package.py:13`、`pdf_writer.py:15`、`mineru_api.py:17`）；ABI/函数签名变化是强跨语言耦合；`catch_unwind`/panic 转为 Python 异常（Stage2 R-12/测试 `test_panic_injection.py`），但 native 进程级 `ADMISSION` 互斥串行化文档操作（Stage2 C.4/R-13） |

### 2.2 静态循环（SCC）与运行期环的判断

- Stage 2 的近似模块图统计为 **376 个模块、1,639 条内部边、7 个 SCC**：最大 27 模块（含 `wenyi_core` 根包、pipeline、editing、formats markup 相关）、8 模块（`wenyi_core.config`、`llm.configuration`、`llm.limits`、`llm.operations`、`llm.registry`、`llm.retrying`、`llm.routing`、`llm.transport`）、8 模块（Desktop 的 `babeldoc_plugin/desktop/main/routers/updates/workflow_child`）、以及 4/3/2/2 模块小组。`VERIFIED`（Stage 2 报告值，本次未重新跑图算法）。
- **推断**：这些 SCC 多数不是“运行期导入失败环”，因为：
  1. 根包 `wenyi_core.__init__` 的 lazy import 使任何 `from wenyi_core import X` 在静态 import 图中回指；
  2. `llm.configuration` 的 registry/routing 导入在 validator 内是局部的；
  3. `TYPE_CHECKING` 导入被部分静态工具计入；
  4. Desktop main/workflow_child 是函数内导入。
- 当前**没有观察到运行期导入失败的证据**（未运行测试）；但局部导入 + 反射/注册表使“静态无环”不等于“低耦合”。真正需要按调用时序审查的环风险：
  - `editing` ↔ `pipeline`：editing 有函数内 import pipeline，pipeline 顶层/函数内使用 editing（workspace/publication）；两个子系统相互引用语义，拆包/复用需先定义共享的 ports（如 `locate_input_run`、`_private_runner` 的接口）；
  - `wenyi_core` root ↔ 所有子模块：facade 名称与子模块名/导入路径必须保持一一对应（`__init__.py:201-205` 的 map 若缺/错名字会延迟到首次属性访问才失败）；新公开 API 需同步 `__all__`、__getattr__ map、docs/测试；
  - `llm.configuration` ↔ `llm.registry` ↔ `llm.routing`：通过局部导入避免环，但 provider 新增/重命名需要同时修改 `registry.PROVIDERS`、`operations.OPERATIONS`、`routing`、`configuration`、`backend/global_settings`/模型列表接口，是一组高耦合维护点；
  - `wenyi_backend.context` 的 ContextVar 是运行时全局桥；服务/路由/worker 在异步/线程切换时的绑定顺序是隐式依赖（`test_context_isolation.py`、`test_request_context.py` 覆盖）。

---

## 3. 动态加载、注册表与插件机制

| 机制 | 入口/注册表 | 加载方式 | 耦合/风险 |
|---|---|---|---|
| LLM provider 注册 | `wenyi_core/llm/registry.py:56-152`：`ProviderSpec(kind,module,client_class,options_class,options_module=None)`；`PROVIDERS` 通过 `register_providers` 固定注册 `deepseek,openai,openrouter,opencode-go,openai-compatible,orcarouter,ollama,vllm,gemini,fake`；`FUNCTION_PROVIDER` 仅 Python 程序可注入 `function` | `ProviderSpec._module` 用 `importlib.import_module(f"wenyi_core.llm.providers.{module}")`；`adapter_type`/`options_type` 反射 `getattr`；`preset_model` 可选函数 | 新增 provider 必须同步 registry、providers 模块中的类名/options 类、模型/路由校验、Docs/测试；名称字符串即跨模块身份；`_check_options` 阻止原始请求覆盖（`:17-53`）；未登记 kind 抛 `ValueError` |
| LLM operations 注册 | `llm/operations.py` 的 `register_operations`/`OPERATIONS`/`require_operation`；`llm/operation_names.py` 名称表 | 模块顶层构造 `MappingProxyType`；`configured_operations`/`inference_snapshot` 等消费 | 操作名是 prompt/缓存/routing/usage `by_stage`/工作流检查点共同 key；改名要同步缓存版本、调用点、配置与测试；`i18n policy` 的 `validate_implementations` 校验 `spec.llm_operations` 必须已在 operations 中注册（`i18n/policy/registry.py:8-18`） |
| 语言策略注册 | `i18n/policy/registry.py:21-46`：`OPERATIONS` 是 `MappingProxyType`，当前有 `prompt.language_rules`、`docx.chinese_font`、`export.language_metadata` 等；`validate_bindings`/`validate_options`；`resolver.py:149+` 组 `PolicyPlan` | 静态注册（非 entry point）；`resources.read_text/read_json` 通过 `importlib.resources.files("wenyi_core.i18n")` 读 `i18n/data`，`lru_cache` 缓存文案；`Config._language_plans` 缓存 plan | 策略模板/语言规则/operation 版本是缓存身份（`PolicyPlan.task_fingerprint`）；`verify_plan_artifact` 在检查点引用的 `implementation_version`/`contract_version` 不匹配时抛 “Pinned language operation is unavailable”；改文案/规则会令旧缓存/检查点不可重放/需重建 analysis（`CONFLICTING` 兼容风险见 Stage2 TD-25） |
| 提示词模板 | `i18n/prompts.py` 的 `template()` / `render`；`i18n/policy/resolver._templates`；`i18n/data/tasks/*.txt` | importlib.resources + lru_cache；policy plan 可冻结模板文本 | 存在两套加载路径（`prompts.template` 与 policy resolver），策略启用/禁用 operation 和 override 可改变实际渲染；`steps` 请求逐字节身份约束要求改提示词需评估缓存 |
| 步骤/自定义 | `steps/base.py:ModelStep`、`steps/agents/*`、`pipeline/customization.BookCustomization`、`pipeline/workflow._private_runner` | 显式 Python 类继承/组合；`PipelineRuntime.customization.step` 返回具体步骤；无 entry-point 外部插件发现 | 模型步骤导入路径属于公共 SDK 扩展 API；`BookCustomization.select/note_context/step` 是工作流注入点；`ReviewAutofixService` 等使用 runtime 构造的 step；测试大量 FakeClient/stub 依赖这种构造 |
| BabelDOC 插件 | `wenyi_desktop/babeldoc_plugin.py:77-539`；`plugin_packages.py:19-161` | 下载官方 release 的 `desktop-plugin.json` + runtime/models zip；用 `httpx.AsyncClient(follow_redirects=True, event_hooks={"request":[require_https]})` 校验 HTTPS；sha256/size 校验；`zipfile` 受限解压；`asyncio.create_subprocess_exec` 启动外部可执行文件（非 Python import） | 进程隔离符合 AGPL 边界（不把 AGPL 引入 Python 包）；但 manifest 无签名，信任根是 GitHub HTTPS 仓库；旧安装/下载不自动清理；phase/status 通过 plugin.json 持久化；`child_environment` 白名单继承（不含 provider key）；HTTP 客户端直连 `httpx`（Desktop pyproject 未声明直接依赖，见 §5） |
| Desktop 原生命令/IPC | `apps/desktop/src/main.rs:364-383`（Stage2 的 command 列表）；`apps/desktop/frontend/src/...` 平台适配 | Rust `#[tauri::command]` + `window.__TAURI_INTERNALS__.invoke` + Python sidecar HTTP loopback；本机文件通过 opaque handle + 原生对话框（Stage2 architecture-audit A.4） | 跨语言/跨进程契约包括：`WENYI_READY`/`WENYI_FAILED`/诊断协议 stdout、Bearer token、HTTP JSON schema、opaque handle；修改需同时动 Rust/TS/Python 与测试；无自动契约生成 |
| 迁移/设置重建 | `db/migrations.py` 固定 tuple；`config_rebuild` 平台实现 | 代码内顺序迁移/重建，无插件；settings YAML 可触发 preset 展开等 | 新迁移需追加版本且保持旧库升级；不要修改已发布迁移 SQL；设置 schema 改变要同步 Core/Backend/Web/Desktop 重建与备份 |

---

## 4. 过大/混合职责模块（按改动风险排序）

行数来自基线静态读取/Stage 2 的计数（含空行略有差异，均注明来源性质；`VERIFIED` 为路径与职责事实，行数近似）。

| 模块/类 | 规模/证据 | 混合职责 | 耦合面/测试前置 |
|---|---|---|---|
| `apps/desktop/backend/wenyi_desktop/local_backend.py:87 LocalBackend` | 1,488 行；`remove_project:773-888`、`create_project:415-474`、`publish_export:1311-1363`、`_admitted_project_directory:714-771` | repository（projects/jobs/exports/settings）+ Storage 工厂/目录准入/所有权 + 删除/标记 + 导出发布/租约/清理 + progress + 凭据/导入辅助 | 与 `local_runtime`/`paths`/`library_location`/`settings`/`config_rebuild`/`project_import`/`main` 全部互调；改动删除/导出/路径语义是最高风险区；`test_local_backend.py`/`test_local_runtime.py`/`test_project_*` 需全回归。拆分为协作组件前保持公共方法/协议 |
| `packages/core/wenyi_core/storage/sqlite.py:103 SqliteStorage` | 1,392 行；`_open_connection:174-275`、`load_segment_history:936-1024`、`save_chapters:710-769` | SQLite 连接/schema 创建/升级 + artifact/chapter/glossary/usage/history/reader index 投影 + 锁（RLock、savepoint、OS file lock、close_all） | 所有 Core 服务通过 Storage 依赖；与 PG/File 后端合同漂移（异常、锁回滚、历史）需跨后端测；`test_sqlite_storage.py`、`test_storage_injection.py` 等先跑；拆时保证 SQLite 事务/reader index 原子 |
| `apps/api/wenyi_api/storage_pg.py:47 PostgresStorage` | 959 行；`save_chapters:390-496`、`upsert_term:850-899` | PostgreSQL 全 Storage 协议：session advisory lock、state xact lock + savepoint、章节 batch MERGE、历史/术语/usage/artifact 映射 | 锁顺序/连接池/事务边界/异常类型都是 Web 正确性关键；需真实 PG 集成（默认测试跳过）；拆按能力模块并保留锁/事务语义 |
| `packages/core/wenyi_core/storage/run_store.py:183 RunStore` | 878 行；`create_export_snapshot:525-550`、`prepare/recover_usage:722-768`、`ChapterPublication` 集成 `:552-625` | File run 目录布局 + manifest/chapter 原子写 + 初始化清理/恢复 + 事件 JSONL/检查点 + usage journal + 导出快照 + 路径常量/锁 | CLI/File 与 Desktop SQLite 语义对照基准；`FileStorage`/`ReviewRunStore`/workspaces 都复用；改路径/锁要同时检查 File/SQLite/PG 兼容 |
| `packages/core/wenyi_core/review/run_store.py:17 ReviewRunStore` | 485 行 | review 目录/ID 生成 + session metadata/result/chunks/agents/checkpoint 读写 + usage 合并 + 事件 + resumable 选择 + 快照 | 默认 FileArtifacts + 绝对路径双轨；锁为实例级；多生产者/多实例依赖外层 run lock；`test_review_*` 套件及 PG-gated review 用例需先补契约 |
| `packages/core/wenyi_core/pipeline/translate/translation.py:104 TranslationService` | 644 行（Stage 2）；`translate_chapter:243-316`、`_save_batch:432-460`、`save_precision_batch:510-547`、`extract_batch_glossary:549-583`、`_finish_chapter:462-488` | 章/批计划 + 标准/三稿调度 + 保存/对齐/术语抽取/标题/上下文/lookahead/glossary notes；`_ChapterRun` 持多字段可变状态 | 与 `PrecisionBatchExecutor`、`TranslationBatchExecutor`、GlossaryExtractor、Annotation/DocxStyle 服务、`UsageCoordinator`、`Storage` 强耦合；改动必须测缓存/提示词/续跑/用量；生产 Web 还依赖整章保存锁假设 |
| `packages/core/wenyi_core/pipeline/review/review_chunks.py`/`review_rounds.py`/`review_results.py`/`review_workflow.py` | `review_chunks.py` 487 行（Stage2），`review_chapter` 404 行；`review_rounds.propose_review_patches` 223 行；`review_workflow.run_session` 204 行；`ReviewActionLoop.run` 255 行 | 分块/并发/JSON 校验 + 轮次状态机/冲突仲裁/fixer 循环 + 结果呈现/持久化 + 会话恢复 | 许多私有协议（issue keys、refs、patch schema、trace 缓存）；改提示词/agent 协议会同时改 `review/*` models/evidence、`editing/review.capture_review`、`autofix_candidates/verification`（fixer 重复逻辑）；需要大量 FakeClient 回归 + 缓存/golden |
| `packages/core/wenyi_core/editing/publication.py`/`workspace.py` | `publication.py` 366 行；`workspace.py` 315 行；`_merge` 117 行 | workspace 版本/谱系 + 三方合并 + 审批摘要 + 发布 redo/恢复/撤销 | 依赖 `Book` artifact/object、review snapshot、ReviewRunStore、WorkspaceStorage；改 publication images/merge 必须兼容旧记录与 undo/resume；`test_workspace_publication.py`/`test_editing.py` 全回归 |
| `packages/core/wenyi_core/i18n/policy/resolver.py:149 resolve_policy` | 350 行文件，resolve_policy 215 行（Stage2）；`i18n/policy/models.py` 203 行 | 组合 profile/pair/overrides/templates/rules/resources 为不可变 plan 与指纹 | 所有 prompt/缓存/analysis/翻译/审阅/精度/导出策略的源头；改字段/template/默认值/排序会全局影响缓存身份；需要 `test_i18n.py`/`test_prompt_cache_prefix.py`/golden/旧缓存可读性检查 |

非类级大文件（Support/前端/Rust）：
- Rust：`apps/desktop/src/native_export.rs` 2,230 行（~1,165 测试）、`diagnostics.rs` 1,510、`packages/core/rust/src/epub/export.rs` 1,429、`apps/desktop/src/updates.rs` 1,334、`notifications/mod.rs` 1,092、`migration/backup.rs` 1,076、`process.rs` 892、`epub/ingest.rs` 836、`epub/extract.rs` 821（Stage2 测量，`VERIFIED` 行数近似，未重算）。
- 前端：`packages/ui/src` 的 `CreateProject.tsx` 449、`ProviderConnections.tsx` 335、`ParagraphEditor.tsx` 329、`ImportDialog.tsx` 303、`StylePage.tsx` 299、`api/client.ts` 258（Stage2；本次未审计前端）。
- 这些大模块不宜仅按 LOC 拆分；先处理合同/测试/职责边界（见 §7 候选）。

---

## 5. 重复逻辑与跨语言耦合

| 重复/跨语言项 | 证据（文件/符号） | 风险/同步成本 | 置信 |
|---|---|---|---|
| Web/Desktop repository、job/export admission/retention、deletion gate、config rebuild | `apps/api/wenyi_api/{dal,adapters,export_retention,config_rebuild}.py` vs `wenyi_desktop/{local_backend,local_runtime,config_rebuild}.py`；共享只有 `ports/exports.export_transition`、`runner.finish_catalog_job` 等（Stage2 C.2；本文 DATA_FLOW） | 已出现语义漂移：PG `admit_export` 对 queued 相同导出做去重（`adapters.py:225-237`），Desktop 每次新建（`local_backend.py:978-995`）；Desktop `list_exports` 硬编码 `[:5]`（`local_backend.py:1239-1244`）而其他处用 `EXPORT_LIMIT`；任何导出/任务修复通常要双改 | `VERIFIED`（代码对照） |
| 三后端 Storage 实现 + 重复纯逻辑 | `storage/run_store.py`、`sqlite.py`、`storage_pg.py` 的 `begin_initialization`、`prepare_usage_commit/recover_usage`、`save_chapter(s)`、history；`apps/api/wenyi_api/segment_history.py` 的 revision 分类/history 与 `sqlite.py:_record_chapter_changes/load_segment_history` 各一份 | 保留集合、时间戳（PG timestamptz vs SQLite 本地 offset 字符串 vs File ts）、异常类型（`KeyError` vs `FileNotFoundError`）、state_lock 嵌套回滚（PG/SQLite savepoint vs File 无回滚）已经不一致；新增存储语义容易漏一个后端 | `VERIFIED`（本次读到代码；无运行复现） |
| Python/Rust 文档模型与导出行为 | `formats/ingest/*`、`formats/assemble/*`、`formats/markup/*`、`text/ruby.py`、`writer_common.py` vs `rust/src/epub/{export,ingest,extract}.rs`、`html/paired.rs`、`docx/project.rs`、`text/alignment/*`、`pdf/*`（Stage2 C.2） | 同一规则（EPUB 注释/锚点、对象/注号、ruby、双语 source 选择、DOCX 样式、PDF spread/link）两套实现；Python fallback 与 native 路径若不一致，测试可能只覆盖一方。Stage2 列 N-04/N-05/N-08 等与 native/Python 差异相关（未在本审计重验） | `VERIFIED`（Stage2 证据 + 本次核对 `_epub_native` 调用；具体差异未全部复现） |
| Desktop 更新/备份/恢复跨 Rust/Python | `apps/desktop/src/updates.rs`、`migration/backup.rs` vs `wenyi_desktop/updates.py:191-303,380-714` | MANIFEST schema 2、`.upgrade-attempt.json` phase、备份/恢复路径/保留规则跨两语言维护；Rust 写 marker/备份，Python 读/校验/恢复；无跨语言共享 schema 生成，字段改名可静默不匹配（`updates.py` 的 `_snapshot` 只接受精确 schema 2） | `VERIFIED`（两侧字段/常量）+ `INFERRED`（无跨语言 fixture） |
| Review fixer 准备逻辑 | `pipeline/review/review_rounds.py:281-398` vs `pipeline/autofix/autofix_verification.py:50-283`（Stage2 C.2） | 4 邻域上下文/相关术语/trace 缓存/resumable/failure 记录两份；修 bug 易只改一条；测试需两边覆盖 | 来自 Stage2 静态比对（`VERIFIED` 线索；本次未逐行重读两段） |
| 前端/后端/Rust 格式白名单/枚举 | 后端 `routers/configuration.py` 的 formats/capabilities；前端 `CreateProject.tsx`；Rust `native_drop.rs`；`formats/...`（Stage2 C.2） | 新格式/新输入扩展需三处同步，否则 UI 允许但 native/后端拒绝或相反 | 来自 Stage2（本次未读前端/Rust native_drop） |
| 模板/根 `config.yaml` 双默认 | `wenyi_core/config.py` `_DEFAULT_CONFIG_YAML` vs 根 `config.yaml` | 默认值不一致会使用户默认行为、Web bootstrap 与 CLI 行为漂移；无自动 generated 校验（但配置测试覆盖部分） | 来自 Stage2/现有 docs；`VERIFIED` 存在双来源，逐字段一致性未审计 |

---

## 6. 隐式依赖、全局状态与锁耦合

### 6.1 隐式契约表

| 隐式依赖 | 位置/例子 | 为什么危险 | 置信 |
|---|---|---|---|
| artifact key 命名与 JSON 形状 | `reviews/<id>/result.json`、`rounds/metadata.json`、`autofix/index.json`、`precision/chapters/<ci>/<start>-<count>/<fp>/...`、`workspace-objects/v1/<sha>.json`、`language-policies/<fp>.json`、`usage-pending.json`、`parsed_document.json`；`storage/protocol.py` 只定义方法，不定义 key/schema | 新代码拼错前缀/JSON 字段不会在类型系统报错；旧数据兼容要手写（如 `ready.json`/`result.json`、`legacy_unrecorded_requests`、`legacy` payload）；跨后端 artifact 行为不同（PG usage 列/File 文件） | `VERIFIED` |
| 状态/事件字符串散落 | `project.status`、`jobs.status`、`exports.status`、`review result.status`、`autofix index/location/record.status`、event types（`batch_glossary_extracted`、`manual_translation_edited`、`precision_publication_recovered`、`review_autofix_finished`、`language_policy_resolved` 等） | 无集中 Enum/DB CHECK；SQL 查询、UI、恢复分支各自字符串比较；拼写/大小写变更静默失效（见 STATE_MACHINE） | `VERIFIED`（多文件字符串） |
| 缓存身份硬编码字面量 | `precision.py:192-207` (`glossary_reading_source:"ja"`, incremental_note_view=1), `review_workflow.py:62-94` (`"review_glossary_policy":"full"`, `"review_glossary_reading_source":"ja"`), `glossary/rendering.py:29`, `review/evidence.py:251`；`_DIGEST_VERSION=2`/`_SYNOPSIS_VERSION=3`/`_VERSION=3`/`_HISTORY_VERSION=1` | 这些字面量参与付费缓存身份；实际提示渲染条件若扩展到其他语言/notes，身份不变仍可能错误复用；改哈希配方使旧缓存失效/误读而无迁移（Stage2 TD-25） | `VERIFIED`（Stage2 引用的行；本文读到的 `precision.py:192-207`/`review_workflow.py:62-94` 核实） |
| `target is None` vs `""` | `Segment.target`、`translation_batch.resume_batches`、`autofix_publish` 里 `current = segment.target or ""`、export writer 回退（Stage2 TD-17） | Core 不变量与 writer/Autofix 的“或空/回退源文”规则不一致：Autofix 发布把 None 和 "" 归一为 current，但 before/target 是字符串，会忽略“None vs 空”的差异；导出可能把空译回退源文（Stage2 TD-17） | `VERIFIED`（本次读 `autofix_publish.py:69-79`；TD-17 未本次复验 writer） |
| 路径/目录布局 | `run_dir`、`source_dir`、`reviews_dir`、`DATA_DIR/<pid>/source-*`、Desktop `<library_root>/<pid>-<slug>`、`workspace-runs/<run>`、`.desktop.lock`、`.export-history.lock` | 目录名/相对位置是文件锁、移动/所有权检查、清理与恢复的输入；路径拼写差异（Windows verbatim/大小写/符号链接）导致跨平台 bug；`Storage` 抽象未隔离 | `VERIFIED` |
| 锁顺序与事务语义 | Web: project write lock → state lock → row locks；export lock → history lock；delete write→history；Desktop: write→history；SQLite catalog 单 writer；File state_lock 无回滚；PG session lock 跨实例重入风险（见 Stage2 报告与 DATA_FLOW） | 依赖没有集中锁图/静态检查；后续新增入口顺序不一致可死锁；异常/取消路径必须释放；不同后端同一服务的原子性假设不同 | `VERIFIED`（代码/Stage2）；跨实例死锁未运行复现 |
| ContextVar 与环境变量 | `wenyi_backend/context._context`、`use_context`；`wenyi_api/config.settings` 导入时实例化；`wenyi_desktop` `WENYI_API_TOKEN`/`WENYI_DATA_DIR`；`config.yaml`、`.env`；`_HELD_LOCKS`、`queue._pools` | 后台线程/回调必须显式传递 ContextVar（`execution/runner` 用 copy_context/to_thread；普通 ThreadPoolExecutor 不自动传播）；测试/后台任务漏绑 current_context 才抛 RuntimeError；模块级 settings/pools 生命周期跨测试/关停难清理 | `VERIFIED`（路径/调用）+ `INFERRED`（未运行并发） |
| 跨库持久化引用 | `run_id`/`arq_job_id`/`export_id`/`segment_ref`/`issue_key`/`workspace`/publication 是字符串/JSON 约定；`jobs.params.export_id` 非 FK；`project_id` 在 PG 是 FK、Desktop per-project DB 无 `project_id` 列；`ReviewRunStore` 默认 FileArtifacts | 修改 schema/ID 生成规则没有跨存储 FK 拦截；TTL/旧数据/手工编辑 DB 可产生悬空引用；只能在代码层校验（部分检查如 `persisted_export_id`、`_outstanding` 已有） | `VERIFIED` |
| 跨 Python/Rust/TS 序列化 | `shared-schema` 生成类型 vs 手写 `ui/api/client.ts`；Desktop native export/drop 返回值/opaque handle；Rust/Python update marker；Rust native `_epub_native` 输入 dict/list 约定 | 运行时无共享 IDL 校验；一端增字段另一端忽略/报错；更新/导出协议需要手写 fixture/E2E；仅由测试/契约脚本部分保护 | `VERIFIED`（结构）+ `UNKNOWN`（全部字段无遗漏追踪） |

### 6.2 事件/回调机制（控制流耦合）

| 机制 | 位置/符号 | 流/耦合特性 | 风险 |
|---|---|---|---|
| 进度回调 `ProgressFn` | `wenyi_core/events.py` 的 `ProgressFn`/`emit_progress`；各 pipeline/服务通过参数向下传 progress（如 `preparation.py`、`translation.py`、`review_workflow.py`、`book_understanding.py`）；`execution/operations.run_operation` 把 progress 传入 Orchestrator；`runner.progress` 再包 stop/pause 检查并调 emitter | 显式参数传递，层层透传；`runner.progress` 在 paused/stop 时抛 `PauseRequested`，使进度回调兼作取消检查点；底层服务若忘记调用 progress 则暂停响应延迟/失效 | 高扇入/透传成本；不能在 progress 回调外阻塞太久；错误传播语义（KeyboardInterrupt）依赖调用约定（`VERIFIED` 代码） |
| LLM 事件 sink/observer | `wenyi_core/llm/base.py:28-85`：实例 `_event_sink` + `_event_sink_lock`；`_event_observer: ContextVar[EventSink|None]`；`set_event_sink`、`capture_events`（临时 ContextVar 观察者并 yield）、`observe_events`（组合观察者）；`_emit_event` 依次调用 sink 与 observer，错误日志吞掉；`pipeline/run/runtime.py:104` 及 `execution/runner.py:205-211` 绑定 `storage.log_event`、`metrics.record_event`、`LiveStatistics` 观察者 | 事件写库/统计/实时统计通过统一回调扇出；ContextVar 观察者不自动传播到普通线程池；pg/SQLite/File 的 log_event 是每次回调同步写（可能影响模型调用延迟）；异常吞掉保证不破坏主流程但可能丢事件 | `VERIFIED`；线程池传播/延迟为 `INFERRED` |
| 实时遥测 | `wenyi_backend/live_statistics.LiveStatistics`（定时线程每秒 publish 到 Redis stats TTL10）；`emitters.RedisEmitter`（progress set TTL7d + publish）；`apps/api/telemetry.RedisTelemetry`；Desktop `ProgressHub`/`_PipeServices` | `runner.execute` 在 storage write lock 内使用 telemetry cache（Redis/本地 hub）；核心只依赖 `StatisticsCache` Protocol（get/set/publish）/`StatisticsStore`；失败吞掉 | telemetry 回调在写锁内运行（设计保证状态不被缓存失败阻断，但 Redis 慢调用会拖慢写锁）；`StatisticsCache` 抽象小，替换实现容易；Web WebSocket 与 Desktop relay 是两套实现 |
| 桌面诊断/通知 | `wenyi_desktop/diagnostics.py` 的 `Reporter`/`scope`/`DiagnosticsMiddleware`/`EngineDiagnostics`；`desktop.py` 的 `WENYI_READY/WENYI_FAILED` 协议；`notifications` Rust/Python | 诊断是 ContextVar scope + 队列线程写 stdout 私有协议；`DiagnosticsMiddleware` 在外层处理错误体/Correlation；通知通过 native shell 发 | 诊断字段/事件名与 Rust 消费端有隐式 schema；错误文本可能含敏感信息，代码有 redaction 测试；本次未逐行审计 diagnostics/notification |
| Review trace hooks | `pipeline/review/review_checkpoint.ReviewTraceStore`（load/save，`agents/<id>.json`）；`review_contracts.ReviewTrace/EvidenceTools/EvidenceQueries` Protocol；`BookEvidenceIndex` 内存索引 | 审阅 agent 通过 Protocol 与 trace/evidence 协作；trace 路径按 agent_id 清理（safe_id）；agent 通过工具 ref 约束证据；`ReviewRunStore` 的事件/round scope 是实例状态 | 改 agent 协议会同时影响 evidence/tool schema、trace 缓存、结果合并、Autofix 验证；refs/issue keys 无 DB 约束 |
| 适配层回调 | `BackendContext` 的 `build_client`、`enqueue`、`telemetry`、`update_term`、`remove_project`、`new_project_dir`、`source_paths`、`connection_credential`、`mineru_token_resolver`、`babeldoc_connection`、`notify_workflow_pause`、`metrics`（`context.py:133-177`） | 宿主平台差异通过回调注入，port 较窄；`build_client`/`enqueue` 等是函数字段，测试可替换；但 ContextVar 让服务仍隐式访问 | 添加上下文能力需改 BackendContext + 两平台装配 + 测试；`routers/dependencies` 对 `enqueue` 的直接 import 是旁路 |
| 工作区/流程回调 | `Workspaces._submit` 返回 changes/warnings；`WorkspaceStorage._finish` 同步目录；`review`/`autofix` 的 `progress`；`_private_runner` 在私有 branch 运行 | 工作区与 pipeline 通过函数/回调式调用互调，事务边界靠调用者持锁；新增串行化 hook 必须遵守 publication/autofix 门禁 | `VERIFIED` 结构；跨组件并发未运行验证 |

### 6.3 锁与全局状态耦合清单

- **锁**：PG advisory keys 由字符串 scopes 生成（`storage_pg._lock_key(scope)`；`export_retention` `hashtextextended`）；Desktop/File OS 锁文件名是磁盘格式（`locks.py:24-32`）；`WorkspaceStorage` 另有 `.workspace-run.lock`/`.workspace-publication.json`；Desktop 更新 `.desktop*.lock`；Web DB 迁移/settings 锁；`_HELD_LOCKS` 进程全局重入表。修改 scope 字符串/文件路径会改变锁身份，可能使新旧版本互不排斥（并发启动不同版本）；`CONFLICTING` 这类升级并发策略未见版本化锁名。
- **全局变量/环境**：`wenyi_api.queue._pools`（不关闭、不按 loop 区分）；`wenyi_api.config.settings`（import 时 env）；`_HELD_LOCKS`（无显式锁）；`LocalBackend._export_leases/_removing_projects`（仅进程内，依赖 `WorkspaceLock` 单实例）；`ProgressHub._dirty/_cache`（事件循环 + 线程锁）；Rust `native` 文档操作 `ADMISSION` 互斥（Stage2）与 Python 侧 run lock 是两层串行。`INFERRED`：在多进程/测试多事件循环/嵌入式调用时，这些全局状态是主要不可重入源。
- **环境/配置注入**：Web `Settings` dataclass 字段默认值在 import 时求值；`settings = Settings()` 模块级单例；测试用 `replace(Settings(), ...)` 绕过。Desktop `WENYI_API_TOKEN`/`--data-dir`/`WENYI_DESKTOP_*_VERSION` 环境；`config.yaml` 根文件同时是 CLI/Web/Desktop 默认来源；`WENYI_UPDATE_REPO` Rust build env（Stage 2）。修改优先级（env vs file vs DB）需要跨组件同步。

---

## 7. 第三方依赖与范围

| 范围 | 声明依赖（pyproject / Cargo / package.json） | 实际使用/范围问题 | 置信 |
|---|---|---|---|
| `wenyi-core` (`packages/core/pyproject.toml:10-27`) | `pydantic>=2.7`, `openai>=1.40`, `google-genai>=2.13`, `httpx>=0.27`, `httpx2>=2.12`, `beautifulsoup4`, `lxml>=5.0,!=6.2.0`, `pypdf>=6.14.2`, `regex`, `pyyaml`, `tenacity`, `json-repair`, `tiktoken`, `markdown-it-py`, `mdit-py-plugins`, `latex2mathml` | 多 provider SDK（OpenAI/Gemini）+ 解析/排版库直接进核心；`httpx2` 是 OpenAI 传输依赖；`lxml` 版本排除注释；Core 还编译 pyo3 Rust crates（`Cargo.toml`: anyhow, base64, chardetng, encoding_rs, html5ever, indexmap, lopdf=0.47, percent-encoding, pyo3=0.29.2 abi3-py310, quick-xml=0.41, rayon, regex, roxmltree, serde/serde_json, sha2, zip=2.6.1, flate2） | `VERIFIED` 依赖清单 |
| `wenyi-backend` (`packages/backend/pyproject.toml`) | `wenyi-core`, `fastapi>=0.115`, `python-multipart>=0.0.9` | 共享 HTTP 层不声明 redis/arq/psycopg（好）；但 `wenyi_backend` 代码通过 `BackendContext` 间接依赖 core 的很多模块（LLM/Config/Storage）；`ContextVar` 是 FastAPI/Starlette 核心耦合 | `VERIFIED` |
| `wenyi-api` (`apps/api/pyproject.toml`) | `wenyi-backend`, `uvicorn[standard]>=0.30`, `psycopg[binary]>=3.2`, `psycopg-pool>=3.2`, `arq>=0.26`, `redis>=5.0` | 代码直接 import `wenyi_core`（adapters/storage）/`wenyi_backend`，但只声明 `wenyi-backend`（传递得到 wenyi-core，依赖卫生问题）；Postgres/Redis/Arq 正确隔离在 API 适配层，但 `workers/recovery` 等绑定 Arq 类型；uvicorn/psycopg-pool 版本下限未上限 | `VERIFIED`（pyproject + imports） |
| `wenyi-desktop` (`apps/desktop/backend/pyproject.toml`) | `wenyi-backend`, `uvicorn[standard]>=0.30`, `keyring>=25` | 代码直接 `import httpx`（`babeldoc_plugin.py:16`、`plugin_packages.py:17`）却未直接声明 `httpx`，靠 `wenyi-core` 传递；直接 `import fastapi`/pydantic/SecretStr（main/routers/updates/diagnostics）靠 `wenyi-backend` 传递；同样直接 import `wenyi_core` 靠传递；依赖声明未反映真实直接使用 | `VERIFIED`（导入/依赖表）+ `INFERRED`（打包环境若收紧传递依赖会断） |
| Rust core (`packages/core/rust/Cargo.toml`) | 见上；独立 workspace（`[workspace]`），`publish=false`，crate-type cdylib，abi3；build-dep `pyo3-build-config=0.29.2` | 独立 Cargo 工程用于 Core sdist；与 Desktop workspace 的 `zip v9` 等版本不同（core zip 2.6.1，desktop zip 9）；重复 `serde_json`/`sha2`/`zip` 等 crate 两套版本，二进制体积/漏洞修补面翻倍；pyo3 只从 Python 调 Rust（无反向） | `VERIFIED`（Cargo 文件） |
| Rust desktop (`apps/desktop/Cargo.toml`) | tauri 2, tauri-plugin-updater 2, reqwest 0.13 (Windows native-tls / 其他 rustls), cap-std/cap-fs-ext 4, rfd 0.15, semver, chrono, sha2 0.10, zip 9, same-file; Windows `windows-sys 0.61`, `windows 0.62`; macOS objc2 0.6/block2/objc2-*; Linux gtk 0.18/webkit2gtk 2/dbus 0.9 | 平台条件依赖多（macOS/Linux/Windows 不同 TLS/通知/窗口后端），CI 平台覆盖和签名/打包复杂；`tauri` command 与 Python sidecar HTTP 接口强耦合；Updater 信任根在 build 配置/签名 | `VERIFIED`（Cargo清单）；构建/签名未验证 |
| Frontend | `packages/ui/package.json`: React 19, react-router 7, TanStack Query 5/Virtual, Radix dialog/popper/select, react-hook-form/zod, sonner, tailwind-merge, clsx, diff, lucide-react, react-dropzone, @wenyi/shared-schema; dev TypeScript 5.9.3, Playwright 1.65.1. `apps/desktop/frontend/package.json`: react-markdown/remark-gfm/mdast-util-to-string, TS 7.0.2, Vite 8, Tailwind 3.4 | 两个 app/共享 UI 的 TypeScript/Vite/Tailwind 版本不同（Stage2 也提到 TS 5.9.3 vs 7.0.2），构建产物/行为风险；`@wenyi/ui` 直接依赖 shared-schema 类型但 `api/client.ts` 手写方法，schema 变化与手写调用间存在漂移；Playwright 1.65.1 与 Stage2 记录 cache key 1.63.0 不一致（未本次复核 workflows）；UI 是纯前端，不直接访问 OS，通过 platform contract 隔离 | `VERIFIED`（package.json）；构建/CI 未验证 |
| 外部系统 | PostgreSQL 16 + Redis 7 in compose; LLM provider APIs; MinerU API/CLI; BabelDOC AGPL bridge (external executable/HTTP); OS keyring (Windows/macOS/SecretService/kwallet); GitHub plugin release | 外部协议/凭据格式是隐式契约；BabelDOC 通过进程/HTTP 隔离符合许可证边界，但 manifest 信任链/下载/版本兼容是独立供应链接口；MinerU 通过 `mineru_token_resolver` 注入凭据，模型/错误分类在 core；数据库/Redis 依赖只出现在 API adapter，但 `db` schema/migrations 是核心数据合同 | `VERIFIED`（路径/配置）；运行时服务未验证 |

---

## 8. 可移除 / 可隔离 / 可合并 / 必须谨慎修改 / 重构前需补测试

### 8.1 可移除或隔离候选（不改变公共行为）

| 候选 | 证据 | 建议/前置条件 | 置信 |
|---|---|---|---|
| BabelDOC 插件下载/进程管理从 Desktop backend 核心隔离为可选边缘服务 | `babeldoc_plugin.py`（539 行）+ `plugin_packages.py`（161）+ `routers/babeldoc_plugin.py`；仅默认 bridge 使用；自定义 `BridgeConnection(url)` 直连 | 保留 `BabeldocPlugin` 公共 HTTP 路由/状态结构，抽为受控模块/包；需要 manifest 签名、旧安装清理、离线/取消/回滚测试；不属于 Core/Web | `VERIFIED`（结构）+ 建议 |
| `apps/api/wenyi_api/queue.py` 的全局 pool 字典移入 context/adapter 生命周期 | `queue.py:13-29`；`_pools` 无关闭/无 loop 维度 | 作为 API adapter 的内部资源，放入 `PostgresRepository`/上下文关闭；需要 shutdown/关闭测试和 `test_queue_pool.py` 回归 | `VERIFIED`（代码） |
| 死/重复 EPUB Python 路径（Stage 2 C.6 列出的 `epub_contexts.py`、`epub_toc.py`、`epub_navigation.py`、`epub_presentation.py`） | Stage 2 清单与测试引用分析；生产 native 路径 `formats/assemble/epub_native.py`/Rust `export.rs` | 不应在未核对测试依赖前直接删；先把测试从旧实现迁到 native/对照 fixture，再删；可能影响 `test_assemble.py`/`test_epub_concurrency.py` 等 | `VERIFIED`（Stage 2 线索，本次未逐文件重验） |
| `Workspaces` 私有运行所需目录的 File 专用实现隔离为 CLI/Desktop 适配 | `storage/workspace.WorkspaceStorage(FileStorage)` + `editing/execution.py` `workflow_store`；`editing` 依赖 FileStorage/run_dir | 若 Web 编辑 API 需要纯 PG workspace，必须把 workspace 对象/发布后写入改成 Storage 协议 + WorkspaceStorage per backend；当前先隔离文件实现，不要扩大 `Storage` 路径接口 | `VERIFIED`（代码结构；Web 是否已用 workspace API `UNKNOWN` 未全路由追踪） |
| `wenyi_core/storage/sqlite.py` 从 core 公共包拆为可选后端包 | 文件位置/`pyproject` wheel 打包整个 `wenyi_core`；Desktop 使用 `SqliteStorage`；Web 不用 | 拆包会改变导入路径（`from wenyi_core.storage.sqlite import SqliteStorage` 被 Desktop/tests 导入），需要兼容 re-export/发行包拆分；在依赖安装体积/打包边界需求出现前不优先 | `VERIFIED`（结构）+ 建议 |

### 8.2 可替换 / 可合并重复逻辑

| 重复项 | 合并/提取建议 | 风险/测试 |
|---|---|---|
| Web/Desktop job/export/repository 语义 | 抽纯逻辑/端口实现（如 `ExportAdmission` 去重策略、`recoverable_jobs` 查询语义、retention 选择）到共享 backend/core 纯函数；平台仅保留 SQL/事务适配 | 先对齐 PG 重复导出取消 vs Desktop 新建的差异；`test_local_backend.py`/`test_local_runtime.py`/PG-gated `test_export_retention.py` 等全回归；别在重构 PR 改变行为 |
| Segment revision 分类/history 渲染（PG `segment_history.py` vs SQLite `sqlite.py`） | 抽纯函数（输入 before segments + after chapter + kind；输出 revisions/history），时间戳由适配器传入规范化 | SQLite 文本时间戳跨时区排序需先修/迁移；File 是否补同功能需产品决定；跨后端合同测试 |
| Usage journal 三后端 | 抽纯逻辑（key 校验、before/after identity、pending entry 构造/校验），适配器只提供读/写/事务（`RunStore` 无事务除外） | 已有 `test_runtime_usage`/`test_storage_pg_integration` 等；File 非事务语义需保持或显式升级；改动影响付费账本必须最高回归 |
| 初始化清理/保留策略三后端 | 统一“同源保留集合”规格 + 合同测试（events/usage/reviews/preparation/parsed/preview/timing） | 三套当前不同；改错会删用户数据/缓存；先补后端矩阵测试与旧数据迁移说明 |
| Review fixer / Autofix 验证中的重复 job 准备 | 抽共享协作者（上下文/术语/trace/失败记录），保留两个调用入口的差异参数 | 审阅/autofix golden trace、缓存键、resume 行为不变；对应 Stage2 L2-I/J |
| Rust/Python 规则（注释/对象/ ruby/PDF spread/更新 manifest） | 先建立跨语言 fixture/golden，明确单一实现归属（native 主路径/Python fallback 仅兼容）；更新 manifest schema 可由两端共享 JSON schema/常量生成 | 任何规则统一都可能改变导出字节/用户旧数据；必须逐格式对比/测试与版本策略；不在没有 golden/E2E 时大改 |
| `config.yaml` 与 `_DEFAULT_CONFIG_YAML` | 生成/校验一致性测试或单一来源生成模板 | 默认值改变需迁移/文档；CLI/Web bootstrap 都读；配置/CLI 测试先行 |

### 8.3 不应随意改动的核心模块（高耦合/高影响）

- **Core 公共 API / 步骤协议**：`wenyi_core/__init__.py`（lazy 名称表/`__all__`）、`steps/base.py`/`steps/agents/*`、`text/units.py`/`richtext.py`、`formats/documents.py`、`i18n/policy/*`、`llm/routing.py`/`operations.py`/`registry.py`。这些定义 SDK 契约、模型提示/缓存身份、格式回填和操作注册；改动会波及所有客户端与所有缓存（Stage 2 "不要随手碰" 清单类似）。
- **Storage 协议/三后端锁事务**：`storage/protocol.py`、`run_store.py`、`sqlite.py`、`storage_pg.py`、`locks.py`、`chapter_publication.py`、`workspace.py`、`exports`/`runtime_usage`。任何状态锁/事务/恢复修改都是数据完整性风险；需真实 PG + File + SQLite 合同矩阵。
- **Workspace publication 合并/发布**：`editing/publication.py`、`editing/workspace.py`、`editing/snapshot.py`、`storage/workspace.WorkspaceStorage`。涉及用户正式译文/术语/章节状态的三方合并、redo journal 与 undo；必须先做旧 publication JSON 兼容与多 publication 场景测试。
- **Review/Autofix 协议**：`review/run_store.py`、`review/models.py`、`session.py`、`pipeline/review/*`、`pipeline/autofix/*`。issue key/ref/trace/checkpoint/index 与正式 target 发布安全；并发/恢复路径复杂。
- **Desktop local_backend/local_runtime 与原生更新**：`local_backend.py`、`local_runtime.py`、`updates.py`、`apps/desktop/src/updates.rs`、`migration/backup.rs`、`native_export.rs`、`process.rs`。涉及目录所有权、删除/恢复/升级和跨进程锁；单点改错可能导致数据丢失/无法启动。
- **LLM provider/credentials/queue auth 边界**：`llm/providers/*`、`llm/configuration.py`、`llm/retrying.py`、`llm/base.py`、`wenyi_backend/workers/signing.py`、`apps/api/wenyi_api/queue.py`、Desktop `local_credentials.py`、`safety/security` redaction。涉及密钥、重试、签名、跨 provider JSON/思考/缓存协议；改前需 provider 契约测试与安全测试。
- **架构测试/CI 的边界**：`packages/backend/tests/test_backend_boundaries.py`、`packages/core/tests/test_architecture_boundaries.py`、`packages/ui/tests/platform-boundaries.test.mjs`；修改目录/导入路径/打包配置时会首先被它们捕获或被它们遗漏（别削弱断言）。

### 8.4 重构前需要补测试的模块

1. **PostgresStorage 锁/异常/直接 artifact 写**：跨实例同线程重入、真实竞争、`_save_field/write_artifact` 无 state_lock 的合同测试（Stage2 TD-11；PG-gated 环境）；PG 删除崩溃/历史时间/退款等（Stage2 列 L1-D）。
2. **File/SQLite/PG 存储合同矩阵**：missing chapter/manifest 异常类型、nested `state_lock` 回滚、`save_chapter_with_status`、usage journal、initialization 保留策略、artifact listing 特例；把 `Storage` 路径缺口改成端口。
3. **Review/Autofix 恢复矩阵**：最新 completed 不匹配/更早 failed 匹配、多实例并发写同一 review、index applying/完成边界每章/每段、人工编辑 target 冲突、autofix plan inference 变更；`review_results.py` 直接单测（Stage2 TD-26/测试缺口）。
4. **Workspace publication**：多 publication/undo/restore 线性增长、旧记录兼容、每类冲突/并发 live 改动、redo journal 每个写入点中断恢复、`_replace_terms` 顺序恢复；性能基准。
5. **Desktop 更新/备份/恢复 + credentials**：Python↔Rust 的 MANIFEST/`attempt` 字段跨语言 fixture；备份复制中断、恢复中每个 `_move`/fsync 点、磁盘满/权限/符号链接/挂载；更新取消/并发 prepare/plugin 控制竞争；keyring 不可用/session-only/rename/删除失败。
6. **Precision**：call started/received/validate 失败点、三 draft 部分成功、线程取消、本地人工改 target、legacy `ready`/`synthesis` 迁移、payload corrupt/archive missing；PG/SQLite/File 后端的 state_lock 与 usage flush。
7. **Desktop 并发/资源**：无界 workflow 的准入/背压/关闭（Stage 2 TD/风险）；catalog 读写竞争（BEGIN IMMEDIATE/busy_timeout）；`executescript` 初始化中断自愈。
8. **跨语言导出/提示词回归**：Rust/Python EPUB/DOCX/PDF 行为对照、空 target/双语/ruby/注释锚点；prompt 模板逐字节 golden/缓存身份变更审计（`test_prompt_cache_prefix.py` 等）。

---

## 9. 事实 / 推断 / 未知 / 冲突

- `VERIFIED`：各包依赖声明（pyproject/Cargo/package.json）；架构边界测试规则与禁止项；`wenyi_core` lazy facade、LLM provider/operation registry 的 importlib 动态加载、policy registry 与资源加载、BabelDOC 外部插件机制、`_epub_native` pyo3 接口与调用点；上述混合职责文件及静态行数（近似）；重复逻辑的关键代码位置与三后端差异；`BackendContext` 回调端口与 Progress/LLM event sink/telemetry 机制；隐式 artifact key/状态字符串/缓存字面量/路径/锁事实。
- `INFERRED`：SCC 不构成运行期导入失败环（由局部导入/lazy facade 推断，未运行导入失败复现）；未测试的传递依赖（Desktop 的 `httpx`/`fastapi`/`pydantic` 来自传递依赖而非直接声明）在更严格打包环境下会断；设计耦合导致的改动扇出/回归成本；`wenyi_core.storage` 路径属性在纯 PG/对象存储方向的迁移难度。
- `UNKNOWN`：Stage 2 的 376 模块/1,639 边/7 SCC 数值未在本次重新计算；Rust/TS 全量模块依赖图未构建；`native_export.rs`/`updates.rs`/`notifications` 的完整内部耦合（仅依据 Stage 2 摘要和局部读取）；Web 编辑 API 是否已全量使用 `WorkspaceStorage`（定位到 `editing` 是 File-backed，但未穷举所有路由装配）；`/land` 等上游 workflow skill 与个人仓库的治理耦合（不属于本审计后端范围；见 Stage 2 独立化审计）；真实 CI/打包环境是否在收紧传递依赖后失败。
- `CONFLICTING`：AGENTS 声称 `wenyi_core` 不依赖 CLI/HTTP backend 且 formats 不依赖 steps/llm/pipeline（顶层 import 确实无违例），但 Core 包含 SQLite/File storage 实现且 `editing` 运行时依赖 pipeline、Review 组件依赖 FileArtifacts/路径（语义边界比 import 边界宽）；`wenyi_core` 的 `__init__` lazy API 与静态图 SCC 的表面循环并存；Desktop `pyproject.toml` 依赖列表与源码直接 import `httpx`/`fastapi`/`wenyi_core` 不一致（打包靠传递依赖，声明不完整）；Stage 2 `TD-11` 的“跨实例 PG 重入自死锁”是静态可证的潜在路径但本次未找到当前生产调用方，不能当作已发生故障。
