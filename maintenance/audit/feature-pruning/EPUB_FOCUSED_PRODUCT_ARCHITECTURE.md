# EPUB 聚焦产品架构评估（EPUB_FOCUSED_PRODUCT_ARCHITECTURE）

> 状态：Stage 4 技术规划文档（静态源码调查；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；裁剪/隔离结论均为 `PROPOSED`（未获批准）

本文只做 **Stage 4 技术规划**：把用户给出的长期产品方向（个人向、聚焦 EPUB 长篇翻译；“核心 EPUB 翻译引擎 + EPUB 项目管理 + 独立术语库 + 必要的 Provider 适配层”）映射到当前源码，区分“功能名称”与“被多个功能复用的共享能力”，并提出 `KEEP / REMOVE / REPLACE / ISOLATE / DEFER` 的产品级建议。**所有动作均为 `PROPOSED`，不是已批准的产品决策，也不授权删除代码、依赖或数据。**涉及实施批次见 [REFACTORING_BATCHES](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)，目标架构总图见 [TARGET_ARCHITECTURE](../../knowledge/architecture/TARGET_ARCHITECTURE.md)，逐项裁剪矩阵见 [FEATURE_PRUNING_MATRIX](FEATURE_PRUNING_MATRIX.md)，依赖影响见 [DEPENDENCY_REMOVAL_IMPACT](DEPENDENCY_REMOVAL_IMPACT.md)，隔离方案见 [OPTIONAL_COMPONENT_ISOLATION](OPTIONAL_COMPONENT_ISOLATION.md)。

---

## 1. 判定原则

1. **先看职责，再看名字**：`formats/markup/`、`text/`、`llm/`、`storage/` 等目录虽然被非 EPUB 格式或 Web 使用，但也是 EPUB 路径的共享地基；不能因为“只在 PDF 里看到”就删除共享层。
2. **功能可选 ≠ 代码无价值**：Review/Autofix、编辑工作区、SDK 都有独立设计价值；裁剪讨论只决定“是否属于 EPUB 聚焦核心 / 如何隔离”，不以行数或文件数作为依据。
3. **不把外部依赖当功能**：BabelDOC 仅经 HTTP bridge 访问，主仓不含 AGPL 依赖（`formats/pdf_bridge/__init__.py:1-4`）；但 Desktop 插件安装器会下载并运行外部可执行文件，属于供应链面。
4. **共享持久化/缓存身份不可顺手改**：`Segment`/章节索引/锚点、`target is None` 语义、检查点、用量账本、提示词与缓存指纹都是已有不变量（`AGENTS.md`；`maintenance/knowledge/architecture/PROJECT_OVERVIEW.md` §6）。
5. **默认方向是隔离与延后**：没有用户决定时，不删除格式、服务或适配器，只降低其对核心安装/导入/架构的污染。
6. **“独立术语库”需要区分**：当前术语库是每项目/每书籍状态的一部分（SQLite `GlossaryStore`、PG `glossary` 表、`RunStore` 术语快照）；“独立”更可能指“可单独管理、跨项目复用、与翻译流程解耦”，是否存在及范围由用户决定（见 §7 PD-07）。

---

## 2. 现状产品构成映射

> 下表“定位”列是相对 EPUB 聚焦目标的 `PROPOSED` 建议；源码位置为基线近似行号。`VERIFIED` 表示已在当前源码/manifest 中确认存在。

| # | 产品组成 / 功能 | 现状职责与关键源码 | EPUB 聚焦定位（PROPOSED） | 证据/备注 |
| ---: | --- | --- | --- | --- |
| 1 | 内置翻译流水线 | `pipeline/orchestrator.py:33 Orchestrator`；`prepare/`、`translate/`、`annotate/`、`review/`、`autofix/`、`finalize/` 阶段服务 | **KEEP**（核心）；Review/Autofix 阶段另行判定 | `VERIFIED` |
| 2 | 文本与数据契约 | `models/document.py:Segment/Chapter/Document`；`text/units.py:Unit`、`richtext.py`、`editor.py`、`tokens.py`、`alignment/*` | **KEEP**（共享地基） | `VERIFIED`；`Unit`↔`Segment` 桥在 `formats/documents.py` |
| 3 | EPUB 读写与原生编辑 | `formats/ingest/epub_reader.py`、`formats/assemble/epub_writer.py`、`epub_native.py`；`rust/src/epub/*`（ingest/export/generate/edit）；`editing/epub.py:Epub` | **KEEP**（核心中的核心） | `VERIFIED`；原生扩展无 Python 回退 |
| 4 | 共享标记、锚点、放置与对齐 | `formats/markup/{segments,anchors,annotations,placements,objects,contracts,epub_dom}.py`；`rust/src/epub/{tokenizer,dom,links,archive}.rs`、`rust/src/html/*`、`alignment.rs` | **KEEP**（EPUB 注释/锚点/对象/链接依赖；即使删除网页 HTML 功能也保留共享部分） | `VERIFIED`；HTML 兼容路径也复用 `markup/html.py`、`markup/segments.py` |
| 5 | 项目状态、检查点与存储端口 | `storage/protocol.py`、`file.py`、`sqlite.py`、`run_store.py:183 RunStore`、`artifacts.py`、`locks.py`、`chapter_publication.py`；`pipeline/run/runtime_usage.py:31 UsageCoordinator` | **KEEP**（EPUB 项目管理的基础） | `VERIFIED`；File/SQLite/PG 三实现的契约差异是既有债务（TD-11/12/15） |
| 6 | 内容寻址编辑工作区与版本/发布 | `editing/workspace.py:22 Workspaces`、`editing/book.py:56 BookWorkspace`、`editing/snapshot.py:47 Book`、`editing/publication.py`、`editing/source.py:29 SourceRevisions` | **ISOLATE / DEFER**（可选质量增强；原生 `Epub` 编辑原语随 EPUB 保留） | `VERIFIED`；历史增长为 TD-19 |
| 7 | 术语库、术语抽取与注释 | `glossary/store.py:247 GlossaryStore`、`glossary/rendering.py`、`glossary/resolver.py`、`glossary/notes.py`、`steps/agents/glossary_extractor.py`；`pipeline/translate/glossary_notes.py`、`glossary_history` 操作 | **KEEP**（核心）；“独立术语库”形态待决定（PD-07） | `VERIFIED`；抽取失败检查点缺陷 TD-02 |
| 8 | 知识上下文（风格、摘要、synopsis、digest） | `pipeline/prepare/book_understanding.py:59 BookUnderstandingService`；`i18n/policy/*`；`pipeline/customization.py:15 BookCustomization` | **KEEP**（长文一致性核心） | `VERIFIED` |
| 9 | Review（全书审校） | `pipeline/review/review_workflow.py:39 ReviewService`、`review_rounds.py`、`review_chunks.py`；`review/*`（模型/证据/存储）；`steps/agents/review_*.py` | **ISOLATE**（保留，作为可选质量阶段，不进入默认必需路径；是否默认开启待定） | `VERIFIED`；Review 为影子状态，不写正式译文 |
| 10 | Autofix（审校修订发布） | `pipeline/autofix/review_autofix.py:31 ReviewAutofixService`、`autofix_publish.py:18 AutofixPublisher` | **ISOLATE**（依赖 Review；单独启用，不删除） | `VERIFIED`；`review_autofix` 默认 `true`（`config.py:99,207`）属于产品默认值决策 |
| 11 | 翻译策略（standard / three_draft_synthesis / polish） | `config.py:134 PipelineConfig`；`steps/precision.py`；`pipeline/translate/precision.py`、`title_translation.py`、`translation_batch.py` | **KEEP**（引擎能力；与 EPUB 无冲突） | `VERIFIED` |
| 12 | Provider 抽象与适配器 | `llm/registry.py:113 PROVIDERS`；`llm/router.py`、`routing.py`、`retrying.py`、`limits.py`、`usage.py`；`llm/providers/*`（deepseek/openai/openrouter/opencode_go/openai_compatible/orcarouter/ollama/vllm/gemini/fake/function） | **KEEP 抽象层**；“必要适配层”范围由用户决定；单个适配器 **ISOLATE/DEFER**，不按名字删除 | `VERIFIED`；`FUNCTION_PROVIDER` 仅 SDK 可注入（`registry.py:143`） |
| 13 | CLI | `packages/cli/wenyi_cli/main.py` → `cli.py`；`commands/{workflows,inspection,glossary,bootstrap}.py`、`model_commands.py` | **KEEP**（低成本、脚本/批处理外壳候选） | `VERIFIED`；命令：`translate`、`prepare`、`review`、`assemble`、`parse`、`mineru-epub`、`glossary`、`models`、`status`/`inspect-run` 等 |
| 14 | Web API / workers / PG / Redis / Arq | `packages/backend/wenyi_backend/*`；`apps/api/wenyi_api/*`；`deploy/docker-compose.yml`（api/worker/export-worker/postgres/redis/web） | **ISOLATE**（可选远程/无头部署；`wenyi_backend` 被 Desktop 复用，不能等同于 Web 删除） | `VERIFIED`；平台边界见 `test_backend_boundaries.py` |
| 15 | Desktop 宿主与后端 | `apps/desktop/src/*`（Tauri Rust）；`apps/desktop/backend/wenyi_desktop/{desktop,main,local_backend,local_runtime,updates,local_credentials,babeldoc_plugin,plugin_packages}.py` | **KEEP（若 Desktop 为主界面）**；更新/插件/通知/诊断属于宿主可选能力，可分离 | `VERIFIED`；TD-05/07/13/27/29/33 |
| 16 | 共享 UI 与两端前端 | `packages/ui/src/*`（页面/平台契约/API client/WS/i18n）；`apps/web/src/*`；`apps/desktop/frontend/src/*`；`packages/shared-schema` | **KEEP 共享 UI**（若保留任一 GUI）；独立维护两套 UI **REPLACE 候选**，但当前共享边界测试有价值，不建议为减文件合并/拆分 | `VERIFIED`；`zod`/`react-hook-form`/`@hookform/resolvers`/`react-dropzone` 在 `packages/ui/src` 零导入 |
| 17 | Python SDK / 公开引擎 API | `wenyi_core/__init__.py:74 __all__`、`:138 _EXPORTS`；`engine.py:68 Engine`；`project.py:156 Project`；`pipeline/workflow.py:49 BookWorkflow`；`formats/documents.py` | **KEEP**（公开 façade，分布即 `wenyi-core` 本体，无独立包）；文档声明“experimental” | `VERIFIED`；`__init__` 懒加载公开名称 |
| 18 | TXT / Markdown 输入输出 | `formats/ingest/text_reader.py`；`formats/assemble/text_writer.py`；`rust/src/text.rs`、`rust/src/fb2.rs`（相邻） | **ISOLATE / DEFER**（低成本通用入口；可保留为可选格式） | `VERIFIED` |
| 19 | HTML 输入输出与兼容渲染 | `formats/ingest/html_reader.py`；`formats/assemble/html_{writer,renderer,inline,bilingual,resources,source}.py`；`rust/src/html/*` | **ISOLATE / DEFER**（HTML 也是 EPUB 内容文档的源语料；删除会把“可导出的网页 HTML”变成失败，Stage 3 C-01） | `VERIFIED` |
| 20 | DOCX 输入输出 | `formats/ingest/docx_reader.py`；`formats/assemble/docx_writer.py`；`rust/src/docx/*` | **ISOLATE / DEFER**（导出保真有限，TD-08；是否长期支持需产品决策 PD-06） | `VERIFIED` |
| 21 | FB2 输入 | `formats/ingest/fb2_reader.py`；`rust/src/fb2.rs` | **ISOLATE / DEFER**（Rust 内约 1 文件，体量小但需要格式契约测试） | `VERIFIED` |
| 22 | PDF：MinerU 摄取 | `formats/ingest/pdf_reader.py`、`mineru_api.py:367 extract_pdf`、`mineru_epub.py`；Rust `rust/src/pdf/{chunks,inspect}.rs` | **ISOLATE / DEFER**（重依赖、外部云服务、凭证面；不属于 EPUB 核心） | `VERIFIED`；`MINERU_API_KEY` 或 resolver |
| 23 | PDF：BabelDOC bridge、回填与拼版 | `formats/pdf_bridge/{client,connection,settings}.py`；`formats/ingest/pdf_babeldoc.py:392/410`；`formats/assemble/pdf_writer.py:84`、`pdf_links.py`；Rust `rust/src/pdf/*` | **ISOLATE**（若保留；已进程隔离）；**DEFER** 去留由 PD-02 决定 | `VERIFIED`；双缓存布局 TD-16、静默回退 pypdf |
| 24 | Anki 牌组导出 | `glossary/anki.py:208 export_anki_glossary`；`routers/glossary.py:14,196`；UI `features/glossary/GlossaryActions.tsx` | **ISOLATE / DEFER**（术语库的轻量导出器，仅标准库） | `VERIFIED`；导入位于 backend router 顶部（隔离时改懒加载） |
| 25 | 多语言规则与任务模板（i18n） | `i18n/data/tasks/*`（32 个模板）、`i18n/data/languages/*`（17 个语言文件）、`catalog/iso639.json`、`genres/`、`pairs/`、`shared/`；`i18n/{prompts,resources,languages,genres,policy/*}.py` | **KEEP**（长文翻译的语言能力；不因“只译 EPUB”而裁掉多语言） | `VERIFIED`；全部经 `importlib.resources` 打包（`resources.py:7`） |
| 26 | 上游耦合的维护/发布面 | `.agents/skills/{land,release-notes}`；`.github/workflows/{docs,publish-pypi,desktop}.yml`；`apps/desktop/build.rs:8`、`plugin_packages.py:19` | **REPLACE**（改为个人策略/签名/固定来源）；见 TD-05/06 与 Stage 3 R-04/R-05/R-06 | `VERIFIED`；不是产品功能 |
| 27 | 旧 Python EPUB 辅助模块（无生产引用） | `formats/ingest/{epub_contexts,epub_toc,epub_package}.py`、`formats/assemble/{epub_navigation,epub_presentation}.py`（5 文件；物理行约 826，其中 4 个主模块按 Stage 3 非空行口径约 613 行，`ingest/epub_package.py` 另约 106 行） | **REMOVE 候选**（先迁移/补原生路径断言；R-01/TD-21） | `VERIFIED`；仅测试与自身互相引用；`assemble/epub_package.py` 是活代码，勿混 |

---

## 3. 当前架构图

```mermaid
flowchart TB
  subgraph Entry["入口与宿主层"]
    CLI["CLI wenyi_cli"]
    SDK["Python SDK Engine / Project / BookWorkflow"]
    API["Web API wenyi_api + wenyi_backend"]
    WK["Web workers Arq + 子进程"]
    DH["Desktop Tauri 宿主 apps/desktop/src"]
    DBK["Desktop sidecar wenyi_desktop"]
  end
  subgraph Core["共享核心 wenyi-core 单发行包"]
    ORC["Orchestrator 与阶段服务"]
    STEPS["steps / steps.agents"]
    LLM["llm 抽象 / 路由 / limits / usage / providers"]
    FMT["formats EPUB/DOCX/FB2/TXT/MD/HTML/PDF"]
    MARK["text / models / markup / editing"]
    GLOS["glossary / review / autofix"]
    STORE["storage 端口 File / SQLite / RunStore"]
  end
  subgraph UI["前端"]
    SHUI["packages/ui 共享页面与平台契约"]
    WUI["apps/web 适配"]
    DUI["apps/desktop/frontend 适配"]
  end
  subgraph Ext["外部与平台"]
    NAT["_epub_native Rust 单 cdylib"]
    PG["PostgreSQL"]
    REDIS["Redis"]
    LLMAPI["LLM API"]
    MINERU["MinerU API"]
    BABEL["BabelDOC HTTP bridge 进程"]
    PLUG["Desktop BabelDOC 插件"]
  end
  CLI --> ORC
  SDK --> STEPS
  SDK --> FMT
  API --> ORC
  WK --> ORC
  DH --> DBK
  DBK --> ORC
  WUI --> API
  DUI --> DBK
  WUI --> SHUI
  DUI --> SHUI
  ORC --> STEPS
  ORC --> FMT
  ORC --> GLOS
  ORC --> STORE
  STEPS --> LLM
  FMT --> NAT
  FMT --> MARK
  GLOS --> MARK
  API --> PG
  WK --> REDIS
  LLM --> LLMAPI
  FMT --> MINERU
  FMT --> BABEL
  DBK --> STORE
  DBK --> PLUG
  PLUG --> BABEL
```

图是结构级依赖（`VERIFIED` 来自 `PROJECT_OVERVIEW.md` §2 与 `DEPENDENCY_GRAPH.md` §3）；注意 `formats/documents.py:30,35-36` 在导入时即加载 `pdf_babeldoc` 与 `pdf_bridge`，`formats/assemble/writer.py:32` 在导入时即加载 `pdf_writer`（进而导入 `pypdf`）——**“非 EPUB 功能”当前并未与核心导入解耦**（`VERIFIED` 源码导入行）。BabelDOC 仅 HTTP（`VERIFIED`）。

---

## 4. EPUB 聚焦目标产品边界图（PROPOSED）

```mermaid
flowchart TB
  subgraph KEEP["核心 KEEP：EPUB 长篇翻译"]
    ENG["翻译核心 Orchestrator / 阶段服务 / 策略"]
    TXT["text / models / Unit / RichText / 对齐"]
    EFMT["EPUB 适配 ingest / export / 编辑原语"]
    PROJ["EPUB 项目状态与检查点 Storage 端口"]
    TERM["术语库核心 GlossaryStore 注入 / 抽取 / 对齐"]
    PROV["Provider 抽象 / 路由 / 用量账本"]
    I18N["多语言规则与任务模板"]
  end
  subgraph SHELL["外壳与公开面 KEEP，可替换"]
    CLI["CLI"]
    SDK["公开 SDK façade"]
    DESK["Desktop 宿主 若选为主界面"]
    WEB["可选 Web 服务"]
  end
  subgraph OPT["可选能力边界 ISOLATE / DEFER"]
    REV["Review / Autofix 阶段"]
    XFMT["TXT / MD / HTML / DOCX / FB2 适配"]
    PDF["PDF MinerU 摄取"]
    BABEL["BabelDOC 外部 bridge 与桌面插件"]
    WS["Web 部署 PG / Redis / Arq / Compose"]
    HOSTX["Desktop updater / 通知 / 诊断 / 插件安装器"]
    ANKI["Anki 导出"]
  end
  subgraph OUT["外部服务"]
    LLMAPI["LLM APIs"]
    EXT["MinerU / BabelDOC 服务"]
  end
  CLI --> ENG
  SDK --> ENG
  DESK --> ENG
  WEB --> ENG
  ENG --> TXT
  ENG --> EFMT
  ENG --> PROJ
  ENG --> TERM
  ENG --> PROV
  ENG --> I18N
  PROV --> LLMAPI
  REV -. "可选阶段契约" .-> ENG
  XFMT -. "格式适配契约" .-> EFMT
  PDF -. "可选适配器" .-> EFMT
  BABEL -. "HTTP bridge" .-> PDF
  WS -. "仅 Web 外壳" .-> WEB
  HOSTX -. "仅 Desktop 外壳" .-> DESK
  ANKI -. "术语导出器" .-> TERM
  PDF --> EXT
  BABEL --> EXT
```

方向约束（`PROPOSED`）：箭头只能从外壳/可选组件指向核心契约，核心不得导入可选组件；`任选组件缺失时核心仍可完成 EPUB 导入→翻译→导出` 是验收前提。原生 Rust 扩展仍是单 crate，因此“移除某格式 Python 适配”不会自动缩小 `_epub_native` 体积（见 [DEPENDENCY_REMOVAL_IMPACT](DEPENDENCY_REMOVAL_IMPACT.md)）。

---

## 5. 核心能力 vs 可选能力（EPUB 聚焦）

| 能力 | 是否 EPUB 核心 | 判定理由（源码事实 + 推断） | 建议动作（PROPOSED） |
| --- | --- | --- | --- |
| EPUB 原生 ingest/export、模板回填、TOC/锚点/对象 | 是 | `epub_reader`/`epub_writer`/`epub_native` 与 `rust/src/epub/*`；无 Python 回退（`EXTERNAL_INTEGRATIONS.md` §1.3） | **KEEP**，并把原生路径回归作为格式重构前提 |
| 项目状态、检查点、续跑、导出快照 | 是 | `RunStore`/`FileStorage`/`SqliteStorage`、`ExportSnapshotStore`、原子发布 | **KEEP**；解决 TD-10/11/12/17/19 属于质量而非裁剪 |
| 术语库注入/抽取/冲突/对齐 | 是 | `GlossaryStore`、`BatchPlan` 术语、`steps/agents/glossary_extractor.py` | **KEEP**；独立形态与历史能力另议 |
| Provider 抽象、路由、限额、重试、用量 | 是 | 没有 Provider 层就无法调用模型；`llm/registry.py` 以字符串 kind 懒加载 | **KEEP 抽象**；适配器集合按“必要”收敛，但不删抽象与既有 provider 代码 |
| 多语言规则、风格/摘要/理解 | 是 | `i18n/data/languages` 17 个文件、`book_understanding`；这是长篇一致性的来源 | **KEEP** |
| Review/Autofix | 可选（质量增强） | 影子状态 + 独立发布；关闭后仍可翻译/导出 | **ISOLATE**；默认是否开启由 PD-05 决定 |
| 富编辑工作区（人工精修、修订历史、发布恢复） | 可选 | 依赖 `editing/*`，Web/Desktop 均有入口；原生 `Epub` 编辑保留 | **DEFER** 扩展；“只读翻译→导出”不依赖 UI 编辑 |
| Web 远端服务（API/worker/PG/Redis） | 可选 | 与 Desktop 共享 `wenyi_backend`，但远程部署需要 PG/Redis/Arq | **ISOLATE**，作为独立部署档 |
| Desktop 宿主 | 视产品主界面而定 | 是个人本地长文翻译的最完整 UX；但携带 Tauri/PyInstaller/updater 复杂度 | **KEEP（若选为主界面）**，否则 **DEFER** |
| 非 EPUB 格式 | 可选 | TXT/MD 低成本；HTML 共用标记层；DOCX 有 TD-08；FB2 单点；PDF 依赖外部服务 | **ISOLATE/DEFER**，绝不先删共享层 |
| Python SDK | 是（公开面） | 公开 `Engine`/`Project`/`BookWorkflow`/步骤；与 `wenyi-core` 同一发行包，文档声明 experimental | **KEEP** 并逐步稳定散文契约；不把 SDK 当“文件多”裁掉 |
| Anki 导出 | 可选 | 标准库实现，只在 backend glossary 路由暴露 | **ISOLATE**（懒加载导出器） |

---

## 6. 产品级动作汇总

- **KEEP（建议保留为核心）**：翻译流水线与公开步骤、`text/` 与 `models/`、EPUB 原生读写/编辑原语、共享 `formats/markup/` 与 `text/alignment/`、Storage 端口与 CLI/Desktop 适配、术语库核心、知识上下文、Provider 抽象/路由/计量、多语言与模板、CLI、SDK façade。
- **ISOLATE（保留能力但不进入默认核心路径）**：Review/Autofix、TXT/MD/HTML/DOCX/FB2 适配、PDF/MinerU、BabelDOC bridge 与桌面插件、Web 部署栈（`apps/api` + PG/Redis/Arq/Compose）、Anki 导出、Desktop 的更新/插件/通知/诊断子能力。
- **REPLACE（替换实现或边界，不删能力）**：核心模块中对 PDF/BabelDOC/Anki 的导入时急切依赖（改懒加载 + 能力清单，见 [OPTIONAL_COMPONENT_ISOLATION](OPTIONAL_COMPONENT_ISOLATION.md)）；静态 `/capabilities` 格式列表（改为按已安装适配器计算）；上游默认更新源/插件源与工作流 guard（改为个人策略）；重复的桌面/共享 i18n 字典与格式白名单。
- **DEFER（暂不做决定）**：是否支持 DOCX 导出（PD-06）、富编辑是否进入默认 EPUB 工作流、BabelDOC 去留、Web 是否长期维护。
- **REMOVE（仅列候选，需审批与门禁）**：旧 Python EPUB 死模块（R-01，先迁移断言）；`packages/ui` 四个未使用依赖（R-02）；`/land` 与 release-notes 上游 skill、上游 guard 的发布任务条件（R-04/R-05）。**不在本阶段执行，也不建议删除任何共享抽象。**

---

## 7. 需要用户决策的问题（PROPOSED，全部未决）

| ID | 决策问题 | 选项 | 对架构/依赖的影响（静态推断） | 无决定时的暂定处理 |
| --- | --- | --- | --- | --- |
| PD-01 | 是否长期支持 PDF（MinerU 摄取） | A 保留并隔离为可选扩展；B 仅保留已译 PDF 的导出；C 移除 PDF 功能 | 影响 `pypdf`、`latex2mathml`、`markdown-it-py`/`mdit-py-plugins`、Rust `lopdf` 及 MinerU 凭证面 | 保留代码、ISOLATE、不改 manifest |
| PD-02 | BabelDOC bridge 与 Desktop 插件是否保留 | A 保留（先做插件签名/固定来源）；B 仅保留外部自管 bridge；C 移除 | BabelDOC 本身无 Python 依赖；牵涉 `pdf_bridge`、Desktop 插件安装器、`httpx`、Rust `lopdf` 拼版 | 保留并加固信任，ISOLATE |
| PD-03 | 公开 SDK / `BookWorkflow` 是否作为稳定对外契约 | A 稳定并兼容；B 仅内部使用；C 收缩导出面 | SDK 与 `wenyi-core` 同包；影响 `__init__` 导出、`formats/documents.py`、文档与测试 | KEEP，不改公开面 |
| PD-04 | 主界面/主分发形态 | A Desktop 为主 + CLI；B CLI 为主；C Web 自托管为主；D Desktop+Web 双端 | 决定 `apps/desktop`（Tauri/PyInstaller/updater）与 `apps/api`（PG/Redis/Arq/Compose）哪个是必须维护面 | 两者都保留但隔离；不删除 Web 或 Desktop |
| PD-05 | Review/Autofix 的产品默认值 | A 默认开启；B 默认关闭、显式开启；C 作为独立可选扩展 | 影响默认模型成本、配置默认值、UI 入口与测试基线 | 保持现状默认，但列为首批隔离对象 |
| PD-06 | 非 EPUB 格式支持范围（DOCX/HTML/FB2/TXT/MD） | 逐格式选择“默认支持 / 可选扩展 / 移除” | DOCX 涉及 Rust 导出与保真债 TD-08；HTML 共用标记层；TXT/MD 成本低 | 全部保留为可选，不动共享层 |
| PD-07 | “独立术语库”的形态 | A 现有每项目术语库 + 单独术语管理入口；B 跨项目全局术语库；C 两者并存并同步 | 涉及 `GlossaryStore`、PG/SQLite 作用域、冲突/历史语义 | 仅把“解耦与可独立管理”列为规划，不改 schema |
| PD-08 | Provider 适配器集合 | 逐项：OpenAI、DeepSeek、Gemini、OpenRouter、OpenCode Go、OpenAI-compatible、Ollama、vLLM、OrcaRouter、Fake/Function | 主要影响凭证配置面与可选 SDK 依赖（`openai`、`google-genai`）；全部经懒加载注册 | 全部保留；只规划“可选安装/延迟加载” |
| PD-09 | 独立 Review 工具与 Anki 导出是否属于个人版长期功能 | 保留为可选 / 移除 | 影响 `glossary/anki.py`、backend glossary 路由 | 保留为可选 |
| PD-10 | 发布与更新渠道 | 个人 GitHub Releases + 自签 updater / 仅手动安装 / 不做自动更新 | 影响 `.github/workflows`、`build.rs`、`desktop_updates.py`、插件清单信任 | 先只做安全加固，不改渠道 |

> 上述 PD 编号为 Stage 4 新增规划编号，避免与 Stage 3 `D-01…D-12` 混用；与并行 ADR 的映射为：PD-01↔`ADR-S4-05`、PD-02↔`ADR-S4-06`、PD-03↔`ADR-S4-07`（SDK 先冻结分层，是否移除须用户批准）、PD-06↔`ADR-S4-08`、PD-07↔`ADR-S4-09/10`、PD-08↔`ADR-S4-11`、PD-04 关联 `ADR-S4-12` 与 Web 去留问题；最终应落入 [ARCHITECTURE_DECISION_RECORDS](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)（全部仍为 `PROPOSED`/`CONDITIONAL_PROPOSED`）。

---

## 8. 关键约束与反模式

1. **不要把“移除 EPUB 之外的格式”理解为“删共享代码”**：`formats/markup/segments.py`、`anchors.py`、`annotations.py`、`text/editor.py`、`text/alignment/*` 被 EPUB 注释/对象/对齐直接使用；`rust/src/epub/*` 依赖的 html5ever/quick-xml/zip 等也不因删 DOCX/HTML 而消失。
2. **不要通过移动文件来绕过架构测试**：`packages/core/tests/test_architecture_boundaries.py` 的允许列表（`PIPELINE_FORMAT_IMPORTS` 等）只减不增；隔离必须先定义契约再动导入。
3. **不要为了减小安装体积先删依赖**：`wenyi-core` 是单一发行包（`packages/core/pyproject.toml`），`documents.py`/`writer.py`/`segmenter.py` 的急切导入使 PDF 依赖随核心安装；需先做导入解耦与 extras，再谈移除依赖（见依赖文档）。
4. **不要把 BabelDOC 并入主仓依赖**：许可证与进程隔离边界保持（GPL-3.0 主仓 + 外部 AGPL 服务）。
5. **不要用静态模块名判断可删**：`pdf_writer.py` 被 `writer.py` 直接导入；`ingest/epub_package.py` 与 `assemble/epub_package.py` 同名不同命；须用生产导入图/打包清单/动态注册共同核验。
6. **公共提示词/缓存身份不变**：任何隔离重构不得改变内置流程已发出的请求内容与缓存指纹（`AGENTS.md`）。

---

## 9. 交叉引用

- Stage 4 规划：[TARGET_ARCHITECTURE](../../knowledge/architecture/TARGET_ARCHITECTURE.md)、[ARCHITECTURE_DECISION_RECORDS](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)、[REFACTORING_BATCHES](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)、[RISK_AND_ROLLBACK_PLAN](../../planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)、[TESTING_AND_BENCHMARK_STRATEGY](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)
- 本组文档：[FEATURE_PRUNING_MATRIX](FEATURE_PRUNING_MATRIX.md)、[DEPENDENCY_REMOVAL_IMPACT](DEPENDENCY_REMOVAL_IMPACT.md)、[OPTIONAL_COMPONENT_ISOLATION](OPTIONAL_COMPONENT_ISOLATION.md)
- 相关专题：[DATABASE_BLOCKING_AND_ACCESS_AUDIT](../database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)、[GLOSSARY_CURRENT_ARCHITECTURE_AUDIT](../glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)、[MASTER_REFACTORING_PLAN](../../planning/refactoring/MASTER_REFACTORING_PLAN.md)、[TRANSLATION_REWRITE_FEASIBILITY](../../planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md)、[TASK_SCHEDULING_REDESIGN](../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md)、[PROVIDER_LAYER_REDESIGN](../../planning/refactoring/PROVIDER_LAYER_REDESIGN.md)
- Stage 3 事实基线：[PROJECT_OVERVIEW](../../knowledge/architecture/PROJECT_OVERVIEW.md)、[MODULE_MAP](../../knowledge/architecture/MODULE_MAP.md)、[DEPENDENCY_GRAPH](../../knowledge/architecture/DEPENDENCY_GRAPH.md)、[REMOVAL_PROPOSALS](../../planning/removal-proposals/REMOVAL_PROPOSALS.md)、[EXTENSION_PROPOSALS](../../planning/feature-proposals/EXTENSION_PROPOSALS.md)、[EXTERNAL_INTEGRATIONS](../../knowledge/components/EXTERNAL_INTEGRATIONS.md)、[TECHNICAL_DEBT_INVENTORY](../../reports/stage2/technical-debt-inventory.md)

---

## 10. 事实 / 推断 / 未知

- **事实（VERIFIED，静态源码/manifest 读取）**：§2 中目录、类/函数名、配置字段与命令均来自当前基线的源码与 manifest；`formats/documents.py:30,35-36`、`formats/assemble/writer.py:32`、`formats/ingest/segmenter.py:18` 的急切导入属实；`registry.py:113-137` 注册的 provider kind 与 `FUNCTION_PROVIDER` 属实；backend `/capabilities` 的格式列表为静态常量（`routers/configuration.py:40-41`）；四个前端依赖在 `packages/ui/src` 中零导入；旧 EPUB 模块无生产导入；BabelDOC 仅在 HTTP 客户端与 Desktop 插件生命周期中出现。
- **推断（INFERRED，未运行）**：将 Review/非 EPUB 格式/PDF 隔离后，EPUB 主路径可保持行为不变，但需先拆掉急切导入；可选 extras 能减少默认安装的依赖面（实际安装体积/启动/内存节省未测量，`需测量`）；Desktop sidecar 与 CLI PyInstaller 的打包内容是否可随 extras 缩小取决于打包脚本（`build.yml`、`desktop_sidecar.py` 当前显式 collect 多项依赖）。
- **未知（UNKNOWN）**：真实用户对 PDF/BabelDOC/Web/Desktop 的使用分布；独立术语库的期望语义；删除某格式后的真实兼容性回归面；打包器对函数内懒加载模块的自动包含边界（需实际构建 + 产物清单核对）。
- **冲突/需注意（CONFLICTING）**：Stage 3 `MODULE_MAP.md` 将 `formats/ingest/epub_package.py` 列为死代码，而 `formats/assemble/epub_package.py` 仍是活代码（`epub_writer.py:14`、`mineru_epub.py:24`）；两者不可混淆。SDK 文档自称 experimental 与“公开 SDK 是否稳定契约”存在产品口径差（PD-03）。
