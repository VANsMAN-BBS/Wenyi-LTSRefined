# 可选组件隔离架构（OPTIONAL_COMPONENT_ISOLATION）

> 状态：Stage 4 技术规划文档（静态源码调查；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；裁剪/隔离结论均为 `PROPOSED`（未获批准）

本文回答一个架构问题：**怎样让非 EPUB 核心的功能（PDF/MinerU、BabelDOC、非 EPUB 格式、Review/Autofix、Anki、Web 部署栈、Desktop 更新/插件等）不再污染 EPUB 翻译核心的安装、导入、配置、UI 与测试，同时不删除有价值的抽象、不默认引入微服务、也不破坏现有不变量。**所有边界名、extras 名、注册表与步骤均为 `PROPOSED`，需用户决策（见 [EPUB_FOCUSED_PRODUCT_ARCHITECTURE](EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md) §7）与 ADR（[ARCHITECTURE_DECISION_RECORDS](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)）；逐项分类见 [FEATURE_PRUNING_MATRIX](FEATURE_PRUNING_MATRIX.md)，依赖影响见 [DEPENDENCY_REMOVAL_IMPACT](DEPENDENCY_REMOVAL_IMPACT.md)，目标全图见 [TARGET_ARCHITECTURE](../../knowledge/architecture/TARGET_ARCHITECTURE.md)。

## 1. 目标与非目标

**目标**

1. **核心可独立成立**：默认安装（EPUB 核心）即可完成“EPUB 导入 → 翻译/润色（含术语/上下文）→ 导出 EPUB”，且导入 `wenyi_core`、`formats.documents`、`formats.assemble.writer` 时不会加载 PDF/BabelDOC/Web/Desktop 专属模块。
2. **可选组件“在但不扰”**：保留的组件（PDF、BabelDOC、其他格式、Review/Autofix、Anki、Web）通过**明确契约**接入，按需安装/启用；缺失时给出可操作的降级信息，不产生 `ImportError`/半初始化状态/静默回退。
3. **依赖方向单向**：`外壳/可选组件 → 核心契约`；核心绝不导入可选组件；共享地基（`text/`、`models/`、`formats/markup/`、`storage/`、`llm/` 抽象、`i18n/`）留在核心。
4. **可验证**：每个隔离边界都有导入副作用断言、能力清单断言、打包/安装档测试与回滚方案。

**非目标**

- 不默认拆微服务、不引入新插件框架/新构建后端/新包管理器；不把 Web 的 PG/Redis/Arq 带进 Desktop/CLI；不把 BabelDOC 并入主仓依赖（AGPL 与进程隔离边界保持）。
- 不为了“模块数/行数”删抽象或合并共享 UI；不改变提示词字节、缓存身份、`target is None` 语义、用量账本与格式身份不变量。
- 不通过放宽 `test_architecture_boundaries.py` / `test_backend_boundaries.py` / `platform-boundaries.test.mjs` 来实现隔离。
- 本阶段不授权任何删除或产品决定；§7 的 extras 名、§6 的注册表名均为建议草案。

## 2. 现状污染点（源码事实）

| # | 污染点 | 证据（基线近似位置） | 影响（`INFERRED` 除非注明） |
| ---: | --- | --- | --- |
| P1 | `wenyi-core` 是单一发行包，16 个运行时依赖全为必需 | `packages/core/pyproject.toml:11-25`（含 `pypdf`、`latex2mathml`、`markdown-it-py`、`mdit-py-plugins`、`openai`、`google-genai` 等） | 任何 Core 安装（CLI/Desktop/Web）都拉入 PDF/全部 provider SDK；`VERIFIED` |
| P2 | SDK 格式桥在模块导入时加载 PDF/BabelDOC | `formats/documents.py:30`（`pdf_babeldoc`）、`:35-36`（`pdf_bridge`）；`formats/ingest/segmenter.py:18` 顶部导入 `pdf_reader` | `import wenyi_core.formats.documents` 即把 BabelDOC 客户端/PDF 读取模块拉入；即使只调用 `read("x.epub")`（`VERIFIED` 导入行） |
| P3 | 导出入口在导入时加载 PDF writer（→`pypdf`） | `formats/assemble/writer.py:32` `from .pdf_writer import _assemble_pdf`；`pdf_writer.py:10-11`、`pdf_links.py:8-9` 顶部导入 `pypdf` | 任何 `assemble`（含 EPUB 导出）都加载 `pypdf`；`VERIFIED` |
| P4 | 原生扩展是单 crate 单 cdylib，注册所有格式入口 | `packages/core/rust/src/lib.rs:170-217`；`rust/src/pdf/*` 用 `lopdf`，`docx/*`、`fb2.rs`、`html/*` 与 `epub/*` 同 crate | 删 Python 适配不减原生产物；无运行时开关可关闭原生引擎（`EXTERNAL_INTEGRATIONS.md` §1） |
| P5 | `wenyi_backend` 同时被 Web 与 Desktop 依赖，且一次性挂载全部路由 | `packages/backend/wenyi_backend/application.py`、`routers/*`（projects/chapters/glossary/review/export/configuration/settings/events/health/metrics/style/ws/strategies）；`routers/glossary.py:14` 顶部导入 `glossary.anki` | 不能把“Web 裁剪”等同于删 backend；Web-only 路由（metrics/全局设置等）与本地必需路由混在同一应用 |
| P6 | `/capabilities` 的格式列表是静态常量，不随安装/适配器变化 | `packages/backend/wenyi_backend/routers/configuration.py:36-47`（`input_formats: epub/fb2/txt/markdown/html/pdf/docx`、`output_formats`、`pdf.backends`） | UI 的创建项目/导出页由它派生格式（`CreateProject.tsx` 从 `caps?.input_formats` 派生），即使某组件未安装也会展示并放行到后端报错 |
| P7 | Desktop sidecar 安装 `wenyi-desktop`（带出 backend/core 全部必需依赖）并显式 collect 多项 | `scripts/dev/desktop_sidecar.py:27 EXCLUDED_MODULES`、`:263-292`（`--collect-data latex2mathml`、`--collect-submodules wenyi_core.llm.providers`/`steps`、`uvicorn`、`keyring.backends`、tiktoken 词表） | Web 专属包已被排除，但 PDF/MinerU 依赖随 Core 进入 sidecar（`INFERRED` 按 manifest；实际收集边界 `UNKNOWN`） |
| P8 | CLI PyInstaller 单文件显式收集大量包 | `.github/workflows/build.yml:103-111`（`--collect-all bs4/lxml/openai/pydantic/yaml/wenyi_core/tiktoken/tiktoken_ext/google.genai`、`--collect-data latex2mathml`） | CLI 发行物包含与只译 EPUB 无关的依赖/数据（`VERIFIED` 脚本，体积 `需测量`） |
| P9 | 配置模型把 PDF 后端/凭证相关字段放进通用 `PipelineConfig` | `config.py:101-102,209-210`（`pdf_backend`、`babeldoc_bridge_url`、`babeldoc_pages`、`babeldoc_timeout`）；`PipelineConfig` 约 35 字段 | 非 PDF 用户也携带/校验/文档化这些字段；配置校验在加载期无法表达“组件可用性” |
| P10 | 共享 UI 是单包，页面/设置含 PDF/MinerU/BabelDOC 专属入口 | `packages/ui/src/routes/manifest.tsx`（全页面懒加载）；`features/settings/{PdfSettings,MinerUSettings,GlobalConfiguration}.tsx`、`features/project-create/CreateProject.tsx`；`platform/contracts.ts` 可选能力组 | 若组件被隔离，UI 必须由能力清单驱动隐藏/禁用；当前靠静态 caps |
| P11 | 测试与架构边界按允许列表维护 | `packages/core/tests/test_architecture_boundaries.py`（`PIPELINE_FORMAT_IMPORTS`、`STAGE_IMPORTS`、`AGENT_PIPELINE_EXEMPTIONS`）；`packages/backend/tests/test_backend_boundaries.py`；`packages/ui/tests/platform-boundaries.test.mjs` | 隔离若通过新增例外实现会削弱既有守卫，必须保持“只减不增” |
| P12 | 发布/治理默认值仍指向全局/上游 | `apps/desktop/build.rs:8`、`plugin_packages.py:19-20`、`.github/workflows/{desktop,publish-pypi,docs}.yml` | 与核心污染无关，但属于“非核心发布面”隔离与安全的一部分（TD-05/06） |

## 3. 核心契约边界（PROPOSED）

| 契约 | 现状入口/符号（`VERIFIED`） | 隔离后的职责（`PROPOSED`） | 禁止方向 |
| --- | --- | --- | --- |
| **K1 格式适配契约** | `formats/ingest/segmenter.py:65 load_document`（按扩展名 if/elif）；`formats/assemble/writer.py:66 assemble`（按 `out_format` 分发）；`formats/book_export.py:21 BookExport`；`formats/documents.py` 的 `read/write` | 定义只读的 **能力描述表**（`format id`、方向 input/output、可接受扩展名、依赖的组件 id、是否需要外部服务）；`load_document`/`assemble`/`documents.read/write` 查表后**懒加载**对应适配器；EPUB 适配器为核心内置，其余为可选适配器模块；`/capabilities` 与 CLI/UI 从该表派生 | 核心（`pipeline/**`、`text/**`、`models/**`、EPUB 适配器）不得导入可选适配器或 PDF 专属库；适配器不得反向导入 `pipeline`（保持 `formats/` 边界） |
| **K2 SDK/引擎公开面** | `wenyi_core/__init__.py:74 __all__`、`:138 _EXPORTS`（懒加载）；`engine.py:68 Engine`、`project.py:156 Project`、`pipeline/workflow.py:49 BookWorkflow`；`docs/sdk/*` | 公开名称保持稳定；可选组件不可用时，调用相关方法抛出**类型化异常**（组件 id、安装/启用提示、文档链接）；提供只读能力查询（如 `formats()`/`capabilities()` 之类的只读入口，名称待定）；`PdfBridge` 等仍可从公开面导入但受能力检查 | `wenyi_core` 不得依赖 `wenyi_cli`/`wenyi_backend`/`wenyi_api`/`wenyi_desktop`；不得因缺组件在 `import wenyi_core` 时抛错 |
| **K3 项目/存储契约** | `storage/protocol.py`、`file.py:21 FileStorage`、`sqlite.py:103 SqliteStorage`、`run_store.py:183 RunStore`；`pipeline/prepare/input_preparation.py` | 项目创建/导入先校验格式能力；项目状态格式保持与“格式实现是否安装”解耦（已保存项目可列出/查看/导出为已有译文，即使某可选格式暂不可用）；缺组件不得写半初始化 manifest 或空缓存 | 存储层不得知道具体格式模块/UI；不得为可选组件引入第二套持久化路径 |
| **K4 Provider 契约** | `llm/registry.py:113 PROVIDERS`（`ProviderSpec` 懒 `importlib.import_module`）、`:143 FUNCTION_PROVIDER`；`llm/operations.py`、`i18n/policy/registry.py` | 注册表继续是唯一发现点（校验/路由预览/构造一致）；适配器可选时，`/capabilities.providers` 只列可用 kind，旧配置引用不可用 kind 时在配置校验阶段给出可操作错误；不新增第三方动态加载 | Provider 专属字段/协议不得进入 Core 抽象（`llm/base.py`、`transport.py`、`routing.py`）；`llm` 不得导入 `pipeline` |
| **K5 术语库契约** | `glossary/store.py:247 GlossaryStore`、`glossary/rendering.py`、`glossary/resolver.py`、`pipeline/translate/translation.py:367-402`；PG `glossary`/`term_conflicts` 表 | 术语库核心保持与项目存储解耦（按 PD-07 演进为可独立管理的库）；Anki 导出等“术语附加器”作为可选导出器按契约接入（懒加载、能力可见） | 术语核心不得依赖 Review/Anki/UI；不得在无术语库组件时静默丢术语（核心必需） |
| **K6 阶段契约（Review/Autofix）** | `pipeline/orchestrator.py:33`（薄 façade，禁止直接导入 steps/formats/glossary/llm）；`pipeline/review/review_workflow.py:39 ReviewService`、`pipeline/autofix/review_autofix.py:31 ReviewAutofixService`；`pipeline/run/` 的 runtime/selection | Review/Autofix 作为**可选阶段**通过显式配置/阶段表启用；`Orchestrator` 仍只做路由与锁；未启用或未安装时不加载相关步骤/模板、不写 `reviews/` 产物；已存在 Review 产物仍可只读列出/查看 | 核心翻译/导出不得反向依赖 Review/Autofix；`steps/agents` 不得导入 `pipeline.*`/`run_store`（既有边界） |
| **K7 平台宿主契约** | `packages/backend/wenyi_backend/{application,context,execution/bindings.py}`（唯一绑定 Orchestrator 处）；`apps/desktop/backend/wenyi_desktop/{main,local_backend,local_runtime}.py`；`packages/ui/src/platform/contracts.ts`（8 个可选能力组） | `wenyi_backend` 只保留共享路由/服务；Web-only 路由以独立路由模块或端口按需挂载；Desktop/Web 各自装配所需平台服务；UI 通过 `PlatformServices` 能力组获知可选能力 | `wenyi_backend` 不得导入 Web/Desktop 适配器或 PG/Redis/Arq/keyring；共享 UI 不得导入 host；平台能力不得靠进程全局开关 |
| **K8 原生扩展契约** | `formats/markup/_epub_native.pyi`（手写 72 行）；`rust/src/lib.rs:170-217` 注册函数；`hatch_build.py` 构建 | 保持 Python 侧只通过 `_epub_native` 导入名与 JSON/bytes 协议访问；若将来按 Cargo feature 裁模块，`.pyi`/注册表/缺省错误必须与 feature 矩阵一致；默认构建继续包含 EPUB/共享能力 | Python 侧不得绕开原生扩展自写第二套 EPUB/DOCX 解析替代（HTML/PDF 的既有兼容回退除外）；不得让核心 EPUB 路径依赖可选 feature |

> 说明：K1–K8 是对**现有边界**的显式化与懒加载化，不新建运行时框架；所有新增名称（能力注册表、异常类、只读查询）都是草案，实施前需在 ADR 中定名并写契约测试。与并行 ADR 的对应：K1 ↔ `ADR-S4-05/08`（PDF 与非 EPUB 格式可选隔离）、K2 ↔ `ADR-S4-07`（SDK 先冻结分层）、K4 ↔ `ADR-S4-11`（Provider 适配器重构）、K5 ↔ `ADR-S4-09/10`（术语库独立与项目关联）、K7 ↔ `ADR-S4-12`（前后端协议）与 `ADR-S4-04`（存储边界）；ADR 编号取自 [ARCHITECTURE_DECISION_RECORDS](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)，全部仍为 `PROPOSED`/`CONDITIONAL_PROPOSED`。

### 3.1 契约数据形状草案（PROPOSED，伪代码；名称待 ADR 定稿）

```python
# 仅示意数据形状与错误语义，不是已存在的模块/API。
@dataclass(frozen=True)
class ComponentSpec:          # 例：format.pdf、format.docx、stage.review、export.anki、provider.gemini
    id: str
    kind: Literal["format", "stage", "exporter", "provider"]
    requirements: tuple[str, ...]   # 需要的可选 Python 分发/数据，如 ("pypdf", "latex2mathml")
    directions: tuple[str, ...] = ()  # format 用："input" / "output"

@dataclass(frozen=True)
class FormatSpec:
    format_id: str               # "epub"（核心）、"pdf"、"docx" ...
    component: str               # 依赖的 ComponentSpec.id
    input: bool
    output: bool
    extensions: tuple[str, ...]

class OptionalComponentUnavailable(RuntimeError):
    component: str               # 机器可读 id，供 API/UI 映射错误码
    hint: str                    # 安装/启用指引（不含绝对路径）
```

- 能力探测只检查“分发可导入 + 内置静态注册表”，不扫描第三方目录、不联网、不读凭证；返回 `available/installed/needs_config/disabled` 四态（草案）。
- 格式/阶段/导出器/Provider 各自用同一组件模型登记；`/capabilities` 输出由它派生，UI 与 CLI 只消费结果。
- 错误在 API 层映射为稳定错误码（如 `optional_component_unavailable`，具体由 `ADR-S4-12` 统一命名），细节与安装提示放 payload；不得返回 traceback 或本机绝对路径。

## 4. 隔离选项评估

| 选项 | 含义 | 适用 | 优点 | 代价/风险 |
| --- | --- | --- | --- | --- |
| **A. 删除（REMOVE）** | 直接移除代码与依赖 | 仅无生产引用的死代码（旧 EPUB Python 模块）、无规划用途的死依赖；或在用户明确决定后移除整项功能 | 最彻底、无长期维护 | 不可逆；可能丢失兼容数据/对外 SDK 名称；对活代码风险高 |
| **B. 仓内可选子包 / extras + 懒加载** | 代码仍在仓内（模块或独立 workspace 包），默认不安装其专属依赖、默认不导入；通过 extras/能力清单启用 | PDF/MinerU、非 EPUB 格式适配、Anki、未来可选 provider SDK | 不引入新运行时/服务；用户按需安装；测试可同时覆盖“默认”和“完整”两档；改动集中 | 需要拆急切导入、改 manifest/锁/打包脚本/能力清单；extras 组合需测试矩阵；包体是否缩小 `需测量` |
| **C. 仓内可选阶段（保留、默认关闭/接口条件化）** | 不拆依赖包，只把入口、默认配置、路由/UI 入口与导入路径条件化 | Review/Autofix（无额外第三方包）；Desktop 通知/诊断 | 保留全部算法与数据兼容；可逆；实现成本低于分包 | 代码仍在，需持续维护；默认开关是产品决策（PD-05）；误启用仍会触发模型成本 |
| **D. 外部插件 / 独立进程（HTTP/IPC）** | 组件作为独立进程/可执行文件，经受控协议访问 | BabelDOC（已是 HTTP bridge + Desktop 插件）；未来第三方格式服务 | 进程/许可证/崩溃隔离；核心不加载其代码 | 需协议版本化、健康检查、安装/信任（签名/固定版本）、会话/缓存一致性；运维成本高；不应作为默认 |
| **E. 独立 app / 独立部署包** | 已是独立 workspace 包/应用，只是默认安装不包含、维护/CI 可选 | Web 栈（`wenyi-api` + `apps/api` + Compose）、若 Desktop 不再主推的 Desktop 壳 | 现有边界已存在（Docker 只装 `wenyi-api`；sidecar 排除 Web 包）；无需新架构 | 停维会失去对应能力；共享 `wenyi_backend` 需按路由切分；CI 与文档需同步 |

**结论（`PROPOSED`）**：默认优先 **B / C / E**；仅 BabelDOC 保持 **D**；**A** 只用于死代码/死依赖或经用户明确批准的移除；**不新增微服务**，不把已有进程内可选功能（Review、格式适配器）改成独立服务。

## 5. 按功能组的推荐方案

| 功能组 | 推荐选项 | 默认安装/启用 | 依赖与打包影响 | 降级/错误 | 决策依赖 |
| --- | --- | --- | --- | --- | --- |
| PDF/MinerU 摄取 | **B**（仓内可选适配器 + 懒加载；可先以 extra 承载 `pypdf`/`latex2mathml`/`markdown-it-py`/`mdit-py-plugins`） | 默认不安装 PDF 专属依赖、不导入；保留代码 | `packages/core/pyproject.toml` 增可选 extras（PD-01 通过后）；CLI/sidecar 收集清单条件化 | `.pdf` 导入/`mineru` 后端/`--format pdf` 返回类型化“未安装 PDF 支持”+ 安装提示；`/capabilities` 不列 `pdf` | PD-01 |
| PDF 导出 / BabelDOC bridge/拼版 | **D + B**（BabelDOC 保持外部 HTTP 进程；Python 侧适配懒加载） | 默认不导入 `pdf_bridge`/`pdf_babeldoc`；插件默认不启用（维持现状） | `pypdf` 随 B 移出默认依赖；Rust `pdf/*` 与 `lopdf` 如需减产物则 feature 化（`需测量`）；Desktop 插件安装器可独立 | bridge 不可达/未启用：`BabeldocBridgeError` 可操作提示；绝不伪造成功；不删除会话/缓存数据 | PD-02 |
| BabelDOC Desktop 插件 | **D**（外部资产 + 可选安装；保留或停用由 PD-02） | 不自动安装/不自动跟随 latest（先做签名或固定版本哈希，TD-05） | 外部仓库/清单；本地目录清理策略（C-07）；不增加 Core 依赖 | 未启用插件时允许自定义 bridge URL；下载/校验失败保持旧安装 | PD-02、D-09 |
| 非 EPUB 格式（TXT/MD/HTML/DOCX/FB2） | **B**（可选格式适配器 + 懒加载；共享 `markup/`/`text/`/原生核心保留） | 是否默认启用逐格式由 PD-06；共享层永远默认 | 多数格式无额外 Python 依赖，收益主要是能力清单/回归面与 Rust `cfg(feature)` 选择；`bs4`/`html5ever` 仍为核心共享 | `load_document`/`assemble` 对未启用格式返回能力错误；`/capabilities` 与 UI 格式列表一致；已保存项目仍可查看已有译文/导出 EPUB | PD-06 |
| Review / Autofix | **C**（仓内可选阶段；保留算法、数据与恢复不变量） | 默认是否开启由 PD-05；不删除代码/产物读取能力 | 无第三方包变化；仅动态加载步骤/模板与 UI 入口条件化 | 未启用时跳过阶段且不加载 Review 模块；已有 `reviews/` 可只读展示或提示需启用组件 | PD-05 |
| Anki 导出 | **B**（后端路由内懒加载 + 能力位）；若 PD-09 决定移除则 **A** | 默认可在（仅标准库）或关闭 | `routers/glossary.py:14` 改懒加载；无包变化 | 未启用时导出端点返回明确未启用/404 说明；术语其余接口不受影响 | PD-09 |
| 术语库核心 | **KEEP + 契约化**（按 PD-07 决定独立库形态） | 默认启用 | 不裁剪；若做独立库，新增 schema/同步需迁移与缓存身份测试 | 缺术语库不应静默继续（核心必需）；冲突/失败路径保持现有错误语义并修 TD-02 | PD-07 |
| Provider 适配器 | **B**（抽象/路由/limits/retry/usage 留核心；官方 SDK 可按 extras 懒加载） | 默认保留现有 kind；仅当 PD-08 决定收敛时移动 `google-genai` 等 | `openai` 是 OpenAI-compatible 家族共享 SDK；`google-genai` 目前为必需依赖但在 `gemini.py:188,267` 懒加载 | 不可用 kind 在配置校验/`/capabilities` 中清晰呈现；旧配置不静默改路由 | PD-08 |
| Web 部署栈（API/workers/PG/Redis/Arq/Compose） | **E**（已是独立包/应用；保持可选部署档；仅 Web-only 路由按需挂载） | 默认不安装到 CLI/Desktop（现状：sidecar 排除 Web 包；Docker 只装 `wenyi-api`） | 若停维：移除 `apps/api`、Compose/Docker、`wenyi-api` profile、`tests.yml` 集成 job；对 CLI/Desktop 依赖无影响 | 若保留：默认安全基线需另立 ADR（TD-01）；Web-only 能力（metrics/全局设置）独立路由、不可用时不影响本地 backend | PD-04 |
| Desktop 宿主与更新/通知/诊断 | **KEEP（若 Desktop 为主）/ E（若转可选 app）**；更新器/通知/诊断按 **C**（代码内可选）或 Cargo feature | 由 PD-04/PD-10 决定 | Tauri crate 依赖为整体；停用更新器需 Cargo feature + 代码条件化；通知/诊断 FFI 可按平台条件编译 | 更新不可用退化为 `Manual`/`Unconfigured` 明确提示；通知/诊断缺失不影响任务与导出 | PD-04、PD-10 |
| CLI | **KEEP**（薄入口）；命令按能力条件化 | 默认启用 | 若 PDF 可选，`mineru-epub`/`--format pdf` 的帮助与 PyInstaller 收集项同步（`build.yml:99-111`） | 不可用命令给出明确错误/退出码（避免 traceback）；`--help` 与能力清单一致 | PD-01/06 |
| Python SDK / 公开引擎 API | **KEEP**（公开 façade）；不拆独立包 | 默认启用 | 只需保证缺可选组件时公开名称仍可导入、调用报类型化错误 | `PdfBridge` 等名称保留；文档注明能力依赖与安装指引；不发布破坏性移除 | PD-03 |
| 旧 Python EPUB 模块 / 未用前端依赖 | **A**（独立小 PR） | — | 不改运行时依赖集合；删除未用前端依赖需重新生成 `pnpm-lock.yaml` | 无运行时降级；断言迁移后原生测试覆盖 | R-01/R-02 |

### 5.1 隔离后的目标依赖方向（PROPOSED）

```mermaid
flowchart LR
  subgraph Shell["外壳：只依赖核心契约"]
    CLI["CLI"]
    SDK["公开 SDK"]
    DESK["Desktop 宿主与本地服务"]
    WEB["可选 Web 服务"]
  end
  subgraph Core["EPUB 核心：默认安装、无 PDF/Web 专属依赖"]
    CONTRACT["能力注册表 + 格式/阶段/导出/Provider 契约 + 类型化错误"]
    ENG["翻译核心 Orchestrator / 阶段服务"]
    FMT["EPUB 适配器与共享 markup/text/models"]
    STORE["Storage 端口 + 术语核心 + i18n + Provider 抽象"]
  end
  subgraph Opt["可选组件：默认不安装/不启用，缺省时报能力错误"]
    PDF["PDF/MinerU 适配器 extra"]
    BAB["BabelDOC 客户端 + 外部 HTTP bridge"]
    XFMT["TXT/MD/HTML/DOCX/FB2 适配器"]
    REV["Review / Autofix 可选阶段"]
    ANKI["Anki 导出器"]
    PROVX["可选 provider SDK extra"]
  end
  CLI --> CONTRACT
  SDK --> CONTRACT
  DESK --> CONTRACT
  WEB --> CONTRACT
  CONTRACT --> ENG
  ENG --> FMT
  ENG --> STORE
  PDF -. "注册 format.pdf" .-> CONTRACT
  BAB -. "仅 PDF 适配器调用" .-> PDF
  XFMT -. "注册 format.*" .-> CONTRACT
  REV -. "注册 stage.review" .-> CONTRACT
  ANKI -. "注册 export.anki" .-> CONTRACT
  PROVX -. "注册 provider.*" .-> CONTRACT
  classDef core fill:#e6f4ea,stroke:#2e7d32;
  classDef opt fill:#fff4e5,stroke:#b26a00;
  class CONTRACT,ENG,FMT,STORE core;
  class PDF,BAB,XFMT,REV,ANKI,PROVX opt;
```

> 箭头的实线只出现在“外壳/可选组件 → 核心契约”方向；核心内部不得反向引用可选组件。BabelDOC 仍是独立进程（HTTP），不属于 `wenyi-core` 的 Python 依赖闭包；Web 与 Desktop 的装配差异保留在各自 `apps/*` 中，核心不感知。

## 6. 能力发现、配置与降级 UX（PROPOSED）

1. **单一能力来源**：新增只读能力注册表（建议落点 `wenyi_core/formats` 的纯数据描述 + 薄查询函数，名称待 ADR：如 `capabilities()`）。每个可选组件声明：`id`（如 `format.pdf`、`format.docx`、`stage.review`、`export.anki`、`provider.gemini`）、方向（input/output/stage/export/provider）、缺失时的安装/启用提示。`wenyi_backend` 的 `/capabilities`（现 `routers/configuration.py:36-47` 静态常量）改为调用同一来源并包含 `available` 状态；UI/CLI/Desktop 不各自维护格式白名单。
2. **探测方式**：以“模块可导入 + 必要数据/二进制存在”为准（例如 `importlib.util.find_spec` 与轻量探测），**不在探测时触发网络或读取凭证**；不自动安装/下载组件（插件安装仍是显式用户操作，并受签名/固定版本约束）。探测结果可按进程缓存（包安装集合在进程生命周期内不变）。
3. **错误与状态**：
   - 模块未安装/未启用：类型化错误（如 `OptionalComponentUnavailable`，携带组件 id、用户可执行的安装/启用提示、文档路径），由 CLI 渲染为简洁错误与退出码，由 API 映射为 4xx（建议 409/422，具体由 ADR 定）并能被 UI 展示；SDK 抛出同一类型化错误。
   - **不**在探测/导入阶段抛 `ImportError`/`ModuleNotFoundError`；**不**把“未安装”降级成空译文、跳过导出或写半成品缓存/清单；PDF 的扫描件/不支持输入仍保留现有明确失败语义。
   - 已保存项目/配置引用未启用组件：项目列表/查看/已有译文导出仍可用；触发该组件时才报错并说明如何启用；旧 `pdf_backend`/`babeldoc_bridge_url` 字段仍可解析（兼容字段），不被静默改写。
4. **UI 降级**：`CreateProject.tsx` 继续从 `caps.input_formats` 派生（无需改架构）；`PdfSettings`/`MinerUSettings`/BabelDOC 插件面板在组件不可用时隐藏或禁用并给提示；导出页按 `caps.output_formats` 显示；Desktop 诊断/CLI `info` 可输出可用组件表。共享 UI 只读能力，不导入 host 模块（保持 `platform-boundaries.test.mjs`）。
5. **配置默认值**：可选组件关闭时不改变现有默认提示词/缓存身份；开启/关闭仅影响阶段/格式是否运行，不得让同一已保存项目在开关切换后命中错误的缓存（与 E-04/TD-25 的缓存身份登记协同）。

### 6.1 降级错误与提示草案（PROPOSED；文案为示例，不是现有实现）

| 触发场景 | 当前行为（基线） | 隔离后的目标行为（PROPOSED） |
| --- | --- | --- |
| CLI 对 `.pdf` 执行 `translate`，但未安装 PDF extra | 依赖存在时直接走 MinerU；缺依赖会在导入/调用处报 `ImportError`（`INFERRED`） | 非零退出码 + 单行说明组件 `format.pdf` 不可用 + 安装/启用提示；不创建项目状态、不写缓存、不打印 traceback |
| `POST /projects` 上传 `docx` 或创建 `pdf` 项目，但组件未启用 | `/capabilities` 仍列出该格式，由后端处理 | 创建前校验能力：4xx + 稳定错误码 `optional_component_unavailable`（草案）+ 安装提示；`/capabilities.input_formats` 不含该格式 |
| SDK `wy.read("book.pdf")` / `wy.PdfBridge` 使用，但未安装 PDF extra | 依安装情况在导入阶段失败 | 仍可 `import wenyi_core`；调用时抛出 `OptionalComponentUnavailable`（含组件 id 与提示）；`PdfBridge` 符号保留（PD-03 前不删除） |
| 旧项目 `pdf_backend="babeldoc"` 或启用了 Review，但对应组件不可用 | 总能导入相应模块 | 项目可列出/查看；触发翻译/导出时给出“组件未启用”的可操作错误；配置字段可解析、不被静默改写；不产生半初始化 manifest |
| Desktop 设置页/项目创建在缺 PDF extra 时打开 | 显示 PDF/MinerU 设置与 PDF 格式选项 | 由能力清单隐藏或禁用相关控件并附提示；EPUB 创建/翻译/导出不受影响；诊断报告列出可用组件 |
| BabelDOC 插件未启用或 bridge 不可达 | `BabeldocPlugin.connection` 抛 `BabeldocBridgeError` | 保持错误语义并附启用/启动提示；绝不把失败伪装成仅输出 EPUB 或空 PDF |

## 7. 打包与 extras 设计（草案，全部 PROPOSED）

| 草案项 | 内容 | 备注 |
| --- | --- | --- |
| `wenyi-core[pdf]`（可选 extra） | 承载 PDF/MinerU 专属依赖：`pypdf`、`latex2mathml`、`markdown-it-py`、`mdit-py-plugins`（在代码已懒加载并可缺省后，从必需依赖移入 extras） | 需同步 `uv.lock`、`Dockerfile.api` 安装参数（Web 若仍需 PDF 则显式 `[pdf]`）、`check_backend_packages.py` profile、CLI/sidecar 打包清单、README/docs；实际包体变化 `需测量` |
| `wenyi-core` 默认依赖 | 保留 `pydantic`、`pyyaml`、`regex`、`tiktoken`、`json-repair`、`bs4`、`lxml`（待核实用途）、`httpx`/`httpx2`、`tenacity`、`openai`、`google-genai`（若 PD-08 未定则保留） | 不为了减依赖删 `tiktoken`/`bs4`/`httpx` 等 EPUB 核心也在用的包；`lxml` 先核实再定 |
| `wenyi-core[providers-google]`（候选） | 把 `google-genai` 移为可选，`gemini.py` 缺包时给能力错误 | 仅在 PD-08 明确“Gemini 非必要”时实施；`openai` 是否可移出取决于 OpenAI-compatible 家族能否改用其他传输实现，不先做 |
| 可选格式适配器（无额外 Python 依赖时） | 以能力注册表 + 懒加载 + `cfg(feature)`（Rust）控制，不必新建发行包；若未来要独立安装再评估拆 `wenyi-formats-extra` | 不移动模块路径以保 SDK/缓存/状态兼容；共享 `markup/`、`text/` 留核心 |
| Review/Autofix | 不新增包；模块保留，入口/默认配置/测试分组/UI 入口按能力开关 | 默认值由 PD-05 决定；不改算法 |
| Web 栈 | 已是独立 workspace 包：`wenyi-api` 依赖 `wenyi-backend`+PG/Redis/Arq；不合并进 `wenyi-core`；若保留 PDF 需求在镜像构建中显式安装 `wenyi-core[pdf]` | 不新增微服务；`wenyi_backend` 继续共享 |
| Desktop 打包 | `desktop_sidecar.py` 的 `--package wenyi-desktop` 安装；若 PDF 变可选，sidecar 默认不装 extra、按需在 Tauri 更新或单独安装；`EXCLUDED_MODULES` 保持排除 Web 包 | 需实际构建验证缺失可选包时的 sidecar 启动/能力报告；签名/固定版本仍按 TD-05 |
| 构建元数据 | 不换构建后端（仍 hatchling + hatch-vcs + uv workspace + pnpm workspace）；版本由 Git 标签产生；不新增锁文件格式 | 任何 manifest 改动通过 `uv lock`/`pnpm install` 生成锁并接受 CI frozen 检查 |

**不建议现在做的**：把 `wenyi_core` 拆成多个发行包或移动 `formats/*` 模块路径（破坏 SDK `PdfBridge`、缓存/状态路径与 import 兼容）；引入 `importlib.metadata.entry_points` 的第三方 Python 插件加载（信任与稳定性成本高，当前无需求；外部桥接二进制继续走显式安装/签名路线）；用 extras 隐藏核心必需功能（如术语/Provider 抽象/Review 默认开启时）。

## 8. 测试与 CI 矩阵（PROPOSED）

| 档位 | 安装内容 | 必跑（后续实际执行） | 关键断言 |
| --- | --- | --- | --- |
| 默认/核心档 | `wenyi-core` 默认依赖 + `wenyi-cli`（不装 extras） | Core EPUB 相关测试子集（导入/导出/翻译 FakeClient/术语/存储）、CLI 帮助与 EPUB 流程、架构边界测试 | `import wenyi_core` 与 `formats.documents`/`writer` 不加载 `pypdf`/`latex2mathml`/`mineru_*`/`pdf_bridge`；`/capabilities` 与 CLI 帮助不列 PDF；`.pdf` 返回类型化错误 |
| 完整档 | `wenyi-core[pdf]`（或全部 extras） | `test_mineru_*`、`test_pdf_*`、`test_babeldoc_*`、`test_pdf_bilingual*` 等原测试 | 安装 extra 后能力自动出现；行为与基线一致（提示词/缓存/导出字节不变） |
| Desktop 档 | `wenyi-desktop`（+ 可选 PDF extra，按产品决定）+ Tauri/前端构建 | `apps/desktop/backend/tests`、`test_desktop_credentials*`、插件/更新测试、sidecar 打包 smoke、Desktop Playwright | sidecar `verify_bundle` 仍验证 i18n 数据、原生扩展、许可证与 metadata；不包含 `EXCLUDED_MODULES`；缺 PDF extra 时启动/创建项目正常且 PDF 被标记不可用 |
| Web 档 | `wenyi-api`（+ 可选 `[pdf]` 若 Web 保留 PDF） | `packages/backend/tests`、`apps/api/tests`（有 PG/Redis 时跑集成，缺服务不得算通过）、contract schema 校验 | `/capabilities` 来自同一注册表；Web-only 路由与本地路由可独立装配；不把 PG/Redis 导入带入 Desktop 测试 |
| 前端档 | `pnpm install --frozen-lockfile` | `pnpm -C apps/web typecheck/build`、`pnpm -C apps/desktop/frontend typecheck/build`、`pnpm test:frontend-boundaries`、受影响 E2E、`pnpm check:schema` | 共享 UI 不导入 host；能力消费不引入硬编码格式清单；未用依赖删除后无引用 |
| 发布/打包档 | `build.yml`、`desktop.yml`、`publish-pypi.yml` 相关 job（仅描述，不运行） | CLI onefile smoke（`--help/--version/languages` 等）、Desktop 安装包 smoke、wheel 资源检查、`check_backend_packages.py` | 打包收集项与默认/完整档一致；产物清单与 D0 基线对比（`需测量`）；不默认信任上游更新/插件源 |
| 兼容档 | 旧配置/旧缓存 fixture | `test_config.py`、`test_terminology_policy.py`、BabelDOC 新旧缓存交叉测试、旧项目读取 | 旧 `terminology_context`/`pdf_backend` 等可解析并给弃用提示；旧缓存只读兼容（先双读单写） |

> 矩阵中的档位名称与命令为建议；CI 现有 job 命名见 `.github/workflows/tests.yml`（changes/contract/python/python-windows/web/e2e）、`desktop.yml`（plan/cargo-warm/local-package/release）、`build.yml`、`publish-pypi.yml`、`docs.yml`。实施时优先扩展现有 job 而非增加无边界的新工作流。

## 9. 版本化与兼容策略（PROPOSED）

- **能力 id 稳定**：组件 id、能力查询字段与错误类别一旦发布按语义化版本演进；新增可选组件只做“追加”，不改变缺省能力发现语义。
- **extras 的稳定性**：extras 名（如 `pdf`）视为安装契约；改名前需弃用窗口；旧配置中的 `pdf_backend="babeldoc"` 等字段在兼容窗口内继续可解析。
- **公开 SDK 名称**：`wenyi_core.__all__` 名称保留（PD-03）；缺组件时是调用期能力错误而非删除符号；若最终批准收缩（例如 `PdfBridge` 迁移到可选模块），必须走弃用说明 + 文档测试。
- **外部协议**：BabelDOC bridge（能力头 `annotation-best-effort-v1` 等、会话丢失语义）与 Desktop 插件 manifest/protocol（`protocol==1`）是独立兼容表面；插件若保留需签名/固定版本/防回滚（TD-05）。Python extras 与外部 bridge 协议不相耦合。
- **缓存/状态身份**：隔离不改变既有提示词、`PolicyPlan`、`review`/`glossary` 缓存身份与文件布局；若必须改变（E-04/TD-25），先做身份版本化与兼容读取，再切换。
- **可回滚性**：每个隔离步骤以“能力注册表/懒加载/可选项”为开关，保留旧路径可用；回滚以回退独立 PR 或关闭能力开关实现，不依赖数据迁移回滚。

## 10. 分阶段隔离 rollout（PROPOSED；每阶段独立授权）

| 阶段 | 内容 | 验收 | 回滚 |
| --- | --- | --- | --- |
| **I0 基线与决策** | 记录 D0 依赖/产物/导入副作用基线（见依赖文档 §6）；用户对 PD-01/02/04/05/06/08 给出方向；形成 ADR（契约名、extras 名、错误语义） | 基线可复现；ADR 批准；不改业务代码 | 无代码变更 |
| **I1 独立小清理（可与 I0 并行）** | 迁移断言后删除旧 EPUB 死模块（R-01）；删除 4 个未用前端依赖（R-02）；更新锁文件（由工具生成） | Core 相关测试 + 架构边界；两端 typecheck/build + 边界测试；全仓无引用 | 回退 PR，重新生成锁文件 |
| **I2 契约化与懒加载（REPLACE）** | 增加只读能力注册表与类型化不可用错误；`documents.py`/`writer.py`/`segmenter.py`/`routers/glossary.py` 去除 PDF/BabelDOC/Anki 急切导入；`/capabilities` 改为从注册表派生；UI 按能力显示；**不移动依赖、不删功能** | 默认安装 EPUB 路径 `sys.modules` 断言通过；完整安装原测试全通过；`/capabilities` 与 CLI/UI 一致；架构边界测试不加豁免 | 回退懒加载/注册表 PR；原导入路径恢复，功能不变 |
| **I3 extras 与可选安装** | 按 PD 结果把 PDF 专属依赖移入 `wenyi-core[pdf]`（或先提供而不改变默认）；同步 `Dockerfile.api`、sidecar/CLI 打包、`check_backend_packages.py`、文档与许可证声明 | 默认档与完整档矩阵均绿；打包 smoke；产物清单/大小对比 D0（`需测量`）；缺组件错误可操作 | 把依赖移回必需项、恢复打包清单；释放说明标注 |
| **I4 可选阶段/宿主收敛** | Review/Autofix 按 PD-05 条件化默认与入口；Anki 按 PD-09；Web 栈按 PD-04 明确维护档；Desktop 更新/通知/诊断按 PD-10（Cargo feature 若需要）；Provider extras 按 PD-08 | 各自档位测试；Review 关闭前后正式译文/缓存身份不变；Web 停维/保留的 CI 与文档一致 | 配置/功能开关切回；恢复被移除的 CI job/路由模块（若未删除数据） |
| **I5 决策后的删除/归档** | 仅执行已批准的 REMOVE（如 PDF 全量移除、Web 归档、格式移除）；同步删除/归档代码、Rust feature、依赖、工作流、文档，更新第三方声明 | D0 基线对比；完整构建/测试/发布前检查；无悬挂引用与死 CI 检查 | 通过 release/PR 回退；旧版本仍可读取既有项目（兼容窗口结束后才停止） |

### 10.1 回滚触发条件（PROPOSED）

- 默认档（无 extras）下 `import wenyi_core`、EPUB 导入/导出或 CLI `--help` 失败，或导入后出现 `pypdf`/`mineru_*`/`pdf_bridge` → 回退 I2/I3 对应 PR，不新增架构豁免。
- 完整档（带 extras）下原有 PDF/BabelDOC/格式测试失败，或 `/capabilities` 与真实可用能力不一致 → 回退注册表/懒加载改动；可选组件安装后能力必须自动出现。
- 打包 smoke 失败（sidecar `verify_bundle`、CLI PyInstaller smoke、Desktop 安装包启动、Web 镜像导入断言）→ 回退打包清单/extra 改动，先修构建验证。
- 提示词/缓存身份/导出字节出现差异，或既有项目数据在关闭可选组件后不可读 → 立即回退并按不变量变更流程重新立项。
- 回滚统一动作：回退独立 PR → 由包管理器重新生成锁文件 → 重跑对应档位测试与构建（需获授权后实际执行并记录）；**不**在仓库内手工改锁文件或删除用户数据。

## 11. 风险与缓解

| 风险 | 说明（`INFERRED` 除非注明） | 缓解 |
| --- | --- | --- |
| 静态/运行期导入环 | `wenyi_core/__init__` 懒加载会掩盖静态环（`DEPENDENCY_GRAPH.md` §2.3）；把注册表放进核心可能引入新环 | 能力注册表保持纯数据/无反向导入；改动后跑架构边界测试并检查 `pipeline/` 仍只经公开名称导入 |
| 隐藏动态导入/打包遗漏 | 注册表/懒加载使部分模块不再被静态分析器看到，PyInstaller 可能收集不足或过多；`desktop_sidecar.py`/`build.yml` 当前显式 collect | 打包 smoke 增加能力枚举与最小调用（EPUB 导出 + 可选组件可用性）；显式 collect 只在需要时列可选模块；以产物清单验证 |
| 缓存/提示词身份漂移 | 任何人顺手改 `i18n`/模板/PolicyPlan/配置默认值都会破坏缓存身份 | 隔离 PR 不触碰提示词/模板/默认值；缓存身份测试作为门禁；配置默认值变更仅随 PD 决策并版本化 |
| 架构测试被放宽 | 为让新导入通过而加 `PIPELINE_FORMAT_IMPORTS`/边界豁免 | 明确“只减不增”；代码评审拒绝新增例外；必要时重构调用位置而非改测试 |
| 能力清单与真实可用性不一致 | `/capabilities` 若仍静态（现状 P6）会造成 UI 展示不可用格式；新增组件忘记注册 | 单一注册表来源；CI 断言 CLI/API/UI schema 与注册表一致；新增格式/阶段必须带能力声明测试 |
| 用户困惑/能力“消失” | 可选组件未安装时 PDF/DOCX 等不可见或被拒 | 错误信息给出安装/启用步骤与文档链接；Desktop/CLI `info`/诊断展示可用组件；保留既有数据只读能力 |
| extras 组合爆炸 | 多 extras × 多平台 × 打包档导致 CI 成本 | 先只设一个 `pdf` extra（加默认/完整两档）；其余组件无额外依赖时用能力开关而非新 extra；按需再扩 |
| 供应链与发布面 | 插件未签名、更新默认上游（TD-05/06，`VERIFIED`） | 在启用任何可选分发/自动更新前完成签名/固定来源/防回滚；隔离不代替这些安全修复 |
| 回滚成本 | 依赖/打包改动涉及 manifest/锁/CI/文档多处 | 分阶段独立 PR；每阶段保留可切换开关；回滚脚本/步骤写入 [RISK_AND_ROLLBACK_PLAN](../../planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md) |

## 12. 交叉引用

- 同组文档：[EPUB_FOCUSED_PRODUCT_ARCHITECTURE](EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md)、[FEATURE_PRUNING_MATRIX](FEATURE_PRUNING_MATRIX.md)、[DEPENDENCY_REMOVAL_IMPACT](DEPENDENCY_REMOVAL_IMPACT.md)
- Stage 4 规划：[TARGET_ARCHITECTURE](../../knowledge/architecture/TARGET_ARCHITECTURE.md)、[ARCHITECTURE_DECISION_RECORDS](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)、[REFACTORING_BATCHES](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)、[RISK_AND_ROLLBACK_PLAN](../../planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)、[TESTING_AND_BENCHMARK_STRATEGY](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)、[MASTER_REFACTORING_PLAN](../../planning/refactoring/MASTER_REFACTORING_PLAN.md)、[TRANSLATION_REWRITE_FEASIBILITY](../../planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md)、[TASK_SCHEDULING_REDESIGN](../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md)、[PROVIDER_LAYER_REDESIGN](../../planning/refactoring/PROVIDER_LAYER_REDESIGN.md)、[DATABASE_BLOCKING_AND_ACCESS_AUDIT](../database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)、[GLOSSARY_CURRENT_ARCHITECTURE_AUDIT](../glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)
- Stage 3 事实基线：[PROJECT_OVERVIEW](../../knowledge/architecture/PROJECT_OVERVIEW.md)、[MODULE_MAP](../../knowledge/architecture/MODULE_MAP.md)、[DEPENDENCY_GRAPH](../../knowledge/architecture/DEPENDENCY_GRAPH.md)、[EXTERNAL_INTEGRATIONS](../../knowledge/components/EXTERNAL_INTEGRATIONS.md)、[BACKEND_COMPONENTS](../../knowledge/components/BACKEND_COMPONENTS.md)、[DESKTOP_COMPONENTS](../../knowledge/components/DESKTOP_COMPONENTS.md)、[FRONTEND_ARCHITECTURE](../../knowledge/frontend/FRONTEND_ARCHITECTURE.md)、[TESTING_AND_CI](../../knowledge/engineering/TESTING_AND_CI.md)、[REMOVAL_PROPOSALS](../../planning/removal-proposals/REMOVAL_PROPOSALS.md)、[EXTENSION_PROPOSALS](../../planning/feature-proposals/EXTENSION_PROPOSALS.md)、[TECHNICAL_DEBT_INVENTORY](../../reports/stage2/technical-debt-inventory.md)

## 13. 事实 / 推断 / 未知

- **事实（VERIFIED，静态源码/manifest 读取）**：§2 的 P1–P12 均来自当前基线的文件行（`packages/core/pyproject.toml:11-25`、`formats/documents.py:30,35-36`、`formats/assemble/writer.py:32`、`formats/ingest/segmenter.py:18`、`routers/glossary.py:14`、`routers/configuration.py:36-47`、`desktop_sidecar.py:27,263-292`、`.github/workflows/build.yml:103-111`、`config.py:209-210`、`apps/desktop/build.rs:8`、`plugin_packages.py:19-20`）；K1–K8 的现状符号与边界测试位置均经阅读确认；`wenyi_core/__init__.py:74,138` 为懒加载公开表；Desktop sidecar 的排除项与 Docker 仅安装 `wenyi-api` 均属实。
- **推断（INFERRED，未运行/未构建）**：I2 懒加载后 EPUB 场景不加载 PDF/BabelDOC 模块；I3 后默认档可减少依赖集合与潜在产物大小（数值 `需测量`）；UIS 能力驱动隐藏可在不改页面结构下完成；各类降级 UX 可复用现有错误 envelope/能力字段（具体 HTTP 状态与异常名待 ADR）。
- **未知（UNKNOWN）**：PyInstaller/Tauri 对懒加载模块的实际收集行为与产物变化（`需测量`）；`lxml` 的实际必要性；真实用户对 PDF/Review/Desktop 更新等能力的依赖；外部脚本对 SDK 公开名称与 Desktop 隐藏路由的依赖（TD-29 未完全契约化）；各平台 WebView/打包环境差异（TD-32/33，未运行）。
- **冲突/需注意（CONFLICTING）**：`/capabilities` 目前是静态列表而 UI 已按它派生格式（能力声明与真实可用性可能不一致）；`docs/sdk` 称公开名 experimental 但用户可能已依赖（PD-03 前不应按 experimental 删除）；`PipelineConfig` 同时服务普通翻译与 PDF/BabelDOC 后端，隔离需保留旧字段可解析；`.github/workflows/build.yml` 显式 collect 的依赖清单与“可选组件”目标存在维护漂移风险，必须由同一能力/打包清单驱动。
