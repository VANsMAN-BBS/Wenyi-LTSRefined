# Wenyi Personal 目标架构（TARGET_ARCHITECTURE）

> 状态：Stage 4（架构规划；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有架构决策/路线均为 `PROPOSED`（未获批准）

本文件给出 Wenyi Personal 在“个人长期维护、EPUB 优先”的产品方向下的**目标架构**、当前架构对照、模块边界、数据所有权、同步/异步边界、不变量、可选组件隔离与迁移/共存方式。它是 Stage 4 的规划输入，不构成执行授权：文中所有模块划分、端口名、阶段与取舍均为 `PROPOSED`，任何不可逆或改变产品能力的决定必须由用户明确批准。本阶段没有修改任何业务代码、Prompt、算法、配置、依赖、测试或数据库，也没有运行测试/构建/服务/真实模型调用。Stage 4 兄弟文档（`../../planning/...`、`../../audit/...`、`../../reports/stage4/...`）均已落盘并纳入本文件的一致性基线，包括总规划 [MASTER_REFACTORING_PLAN.md](../../planning/refactoring/MASTER_REFACTORING_PLAN.md) 与 `../../reports/stage4/*` 最终报告。

**产品方向（用户提供，规划约束，非已批准实现决策）**：Wenyi Personal 定位为个人长期 EPUB 翻译工具，优先级为可靠、简单、可维护、可扩展；目标形态是 **Core EPUB 翻译引擎 + EPUB 项目管理 + 独立术语库 + 必要的 Provider 适配层**。所有设计决定均为 `PROPOSED`，等待用户批准。

---

## 1. 目标形态一句话与设计原则

**目标形态（`PROPOSED`）**：一个以 EPUB 为一等输入/输出的翻译核心，加上共享的 EPUB 项目管理层、独立术语域与窄 Provider 适配层；CLI / Desktop / Web 是围绕它装配的宿主，PDF/BabelDOC/非 EPUB 格式/SDK/第三方开发接口是外围可选能力，是否保留、裁剪或隔离由用户逐项决定。

设计原则（`PROPOSED`，与现有 `AGENTS.md` 约束一致的部分标 `VERIFIED`）：

1. **公开语义优先于内部整洁**：公开数据模型（`Segment`/`Chapter`/`Document`/`Unit`/`RichText`）、EPUB 锚点/身份、Prompt 字节与缓存身份、导出格式语义先保持；内部编排/协调/事务/账本可有界替换。依据：`AGENTS.md` 的“请求逐字节一致”“状态与续跑不变量”；`packages/core/tests/test_architecture_boundaries.py` 的边界与提示词稳定性断言（`VERIFIED` 测试存在；未运行）。
2. **窄端口、显式依赖、组合根装配**：领域服务依赖能力端口而不是具体文件/SQLite/PG/宿主；宿主只在 composition root 注入适配器与配置。延续 `wenyi_backend` 的 `BackendContext` 与 `wenyi_core` 的 `Storage` 方向，但把过宽协议拆为能力端口（`PROPOSED`；现状见 `packages/core/wenyi_core/storage/protocol.py:37-47`，`VERIFIED` 路径属性仍存在）。
3. **数据有唯一所有者**：项目状态、术语库、产物/缓存、任务账本、凭据与设置各有明确所有者与写入口；跨所有者引用使用稳定 ID 或不可变快照，不共享可变对象（`PROPOSED`）。
4. **先加后迁、可回退**：数据库/缓存/协议变化遵守 expand → dual-read/backfill → shadow compare → cutover → contract；默认保留旧读路径与导出/备份能力（`PROPOSED`）。
5. **本地优先、无强制外部服务**：CLI/Desktop 不依赖 Redis/PostgreSQL/云服务；Web 才使用 PG 与可选 Redis/Arq；外部 Provider/MinerU/BabelDOC 仅在用户配置后启用（`VERIFIED` 现状如此；目标保持）。
6. **简单优先**：不为“架构纯净”新增框架/服务/ORM/消息中间件；能通过模块边界与测试解决的，不引入新的运维组件（`PROPOSED`；与既有 Stage 2/3 反模式清单一致）。
7. **可回退是设计的一部分**：每批改动都有备份、兼容读、开关/版本边界与回滚触发条件；不可逆事项（GitHub Fork Network、删除功能、外部发布）不在技术批次内自动执行（`PROPOSED`）。

---

## 2. 当前架构（基线快照）

### 2.1 当前架构图

```mermaid
flowchart TB
  subgraph HOSTS["接入层（现状）"]
    CLI["CLI wenyi_cli：本地同步执行；File 状态"]
    WEB["Web：apps/web + wenyi_api + Arq workers"]
    DESK["Desktop：Tauri + Python sidecar + WebView；SQLite"]
    SDK["SDK：wenyi_core.__init__ / Engine / Project"]
  end
  subgraph SHARED["共享后端（现状）"]
    BE["wenyi_backend：routers / 应用服务 / execution / workers / ports"]
    JOB["job_service / runner / recovery / exporting"]
  end
  subgraph CORE["wenyi_core（现状）"]
    ORC["pipeline.orchestrator.Orchestrator（薄 facade + 六阶段服务）"]
    SVC["prepare / translate / annotate / review / autofix / finalize"]
    STEPS["steps → steps/agents（含 glossary_extractor）"]
    LLM["llm：LLMClient / RoutedLLMClient / ProviderAdapter / providers"]
    FMT["formats：EPUB / DOCX / HTML / FB2 / TXT / MD / PDF / pdf_bridge / markup"]
    GLOS["glossary：GlossaryStore；术语数据嵌在每项目存储内"]
    EDIT["review / editing / storage（宽 Storage 协议，含路径属性）"]
    TEXT["text / models / i18n / files"]
  end
  subgraph EXT["外部与平台适配（现状）"]
    PG["PostgreSQL（Web）"]
    REDIS["Redis / Arq（仅 Web）"]
    SQLITE["SQLite：catalog.sqlite3 + 每项目 state.sqlite3 或 glossary.db"]
    NATIVE["Rust _epub_native（进程级 ADMISSION 互斥）"]
    EXTS["LLM APIs / MinerU / BabelDOC bridge / GitHub Releases"]
  end
  CLI --> ORC
  WEB --> BE
  WEB --> ORC
  DESK --> BE
  DESK --> ORC
  SDK --> STEPS
  BE --> JOB
  BE --> ORC
  JOB --> ORC
  ORC --> SVC
  SVC --> STEPS
  SVC --> FMT
  SVC --> GLOS
  SVC --> EDIT
  STEPS --> LLM
  STEPS --> TEXT
  FMT --> TEXT
  FMT --> NATIVE
  FMT --> EXTS
  LLM --> EXTS
  EDIT --> SQLITE
  EDIT --> PG
  GLOS --> SQLITE
  GLOS --> PG
  WEB --> PG
  WEB --> REDIS
  DESK --> SQLITE
  EDIT -.->|"run_dir / source_dir / reviews_dir 路径耦合（TD-12）"| SQLITE
  SVC -.->|"直接调用 GlossaryStore.terms_in；每项目一份术语表"| GLOS
  STEPS -.->|"glossary_extractor 导入 Storage"| EDIT
  ORC -.->|"run_steps 阶段间释放书锁（TD-10）"| SVC
```

图中实线表示主要调用/依赖方向，点划线表示已知会削弱边界的耦合（均来自 Stage 3 只读调查，`VERIFIED` 结构存在；运行期影响为 `INFERRED`）。

### 2.2 当前形态的关键事实（与目标设计的差距）

| 维度 | 当前事实（基线） | 证据 | 目标要解决的问题 |
| --- | --- | --- | --- |
| 产品范围 | 输入 EPUB/DOCX/TXT/MD/HTML/FB2/PDF；输出 EPUB/HTML/DOCX/TXT-MD/PDF；PDF 走 MinerU 或 BabelDOC | `formats/ingest/segmenter.py:load_document`；`formats/assemble/writer.py:assemble`；`maintenance/knowledge/translation/TRANSLATION_PIPELINE.md` §A1（`VERIFIED` 静态） | EPUB 一等公民；其余格式是否保留/隔离待用户决定（`PROPOSED`） |
| 编排边界 | `Orchestrator` 是薄 façade，但 `run_steps` 在阶段间释放并重取书锁；翻译/Review/Autofix 为大服务；`TranslationService` 约 644–690 行 | `packages/core/wenyi_core/pipeline/orchestrator.py:232-348`；`pipeline/translate/translation.py:104`；Stage 3 `COUPLING_ANALYSIS.md` §4（`VERIFIED` 结构、行号近似） | 统一任务生命周期与事务/锁边界；拆分或替换协调层，不动提示词字节（`PROPOSED`） |
| 存储边界 | 一个约 50 方法的 `Storage` 宽协议；暴露 `run_dir/source_dir/reviews_dir`；`ReviewRunStore` 默认 `FileArtifacts` 且使用绝对路径；File/SQLite/PG 在异常、回滚、锁上不一致 | `packages/core/wenyi_core/storage/protocol.py:37-47`；`review/run_store.py:17-23,65,407`；Stage 3 `STABILITY_REVIEW.md`、`TASK_SCHEDULING.md`（`VERIFIED` 代码事实） | 能力端口 + 仓储/工作单元 + 共享契约测试；不换数据库引擎（`PROPOSED`；见 ADR-S4-03/04） |
| 任务调度 | Web：Arq workflow `max_jobs=1`、export `max_jobs=2`、30s 恢复循环/2 分钟阈值；Desktop：workflow 无全局并发上限、导出队列 128/2 消费者、30s 周期恢复/120s 阈值；状态字符串散落且无 lease/heartbeat/fencing | `apps/api/wenyi_api/workers/__init__.py`；`apps/desktop/backend/wenyi_desktop/local_runtime.py:210,234-235,242-263`；`apps/api/wenyi_api/storage_pg.py:115-132`；Stage 3 `TASK_SCHEDULING.md` §4–§5（`VERIFIED` 常量/流程） | 共享 Job 状态机 + lease/idempotency/cancel；复用现有宿主队列与执行器（`PROPOSED`；ADR-S4-02/13） |
| 术语 | 每项目一份术语库（File `glossary.db`、Desktop `state.sqlite3` 表、PG `glossary` 表带 `project_id`）；`GlossaryStore` 被 pipeline/review 直接调用；无历史表、无跨项目复用、无 M:N 关联 | `packages/core/wenyi_core/glossary/store.py:247-338`；`pipeline/translate/translation.py:401,577`；Stage 3 `TERMINOLOGY_SYSTEM.md` §2/§6（`VERIFIED`） | 独立术语域（自有数据模型/存储/稳定接口）+ 项目 M:N 绑定（`PROPOSED`；ADR-S4-09/10） |
| 术语可靠性 | 术语抽取 provider/解析失败经 `_ask_json(default=[])` 静默为 `[]`，仍写 `batch_glossary_extracted` 并加入 `run.extracted` | `steps/agents/glossary_extractor.py:101-118`；`steps/agents/base.py:86,170,210`；`pipeline/translate/translation.py:348,401,481,577`（`VERIFIED` 代码路径；运行影响 `INFERRED`） | B1 先修失败语义与检查点（`PROPOSED`；TD-02） |
| Provider | `LLMClient` → `RoutedLLMClient` → `ProviderAdapter`；操作注册/路由指纹/限额/重试/usage 分离；存在 usage 共享协调器双计风险、JSON 修复 loose/strict 不一致、provider 层 JSON 后缀不在 `PolicyPlan` 指纹内、错误原文外泄风险 | `llm/base.py:22`；`llm/router.py:27`；`llm/transport.py:48,100`；`llm/registry.py:113,143`；`pipeline/run/runtime_usage.py:31-74`；`steps/agents/glossary_extractor.py:118`（`VERIFIED` 结构；TD-03/24/25/28） | 保留接口与路由指纹，加固生命周期/预算/usage/错误本体与适配器隔离（`PROPOSED`；ADR-S4-11） |
| 前端协议 | OpenAPI 生成 TS（api 53 path、desktop 11 path），`client.ts` 52 个手写方法；WS 首帧鉴权 + `changedSnapshots`；`chapterIssues` 不在 `snapshotKeys`；19 处 `refetchInterval`；Desktop 控制路由隐藏于 schema；无运行时响应校验 | `packages/ui/src/lib/projectQuery.ts:6`；`packages/ui/src/features/proofreading/ChapterProofreading.tsx:93`；`packages/shared-schema/src/{api,desktop}.d.ts`；Stage 3 `FRONTEND_ARCHITECTURE.md` §6–§7/§12（`VERIFIED` 静态） | 契约硬化（版本化 schema/错误码/事件失效注册表/运行时校验），不重写传输层（`PROPOSED`；ADR-S4-12） |
| 原生与打包 | 必需 Rust 扩展 `_epub_native`（EPUB/DOCX/PDF/HTML/FB2/TXT/编辑）；进程级 `ADMISSION` 互斥；Core wheel 含全部格式与依赖；Desktop sidecar 由 PyInstaller 打包；BabelDOC 仅 HTTP 进程隔离 | `packages/core/rust/src/epub/workers.rs:7-10`；Stage 3 `EXTERNAL_INTEGRATIONS.md` §1/§5（`VERIFIED` 静态） | EPUB 最小核心；可选适配器/依赖分层；不让 AGPL 进入 Core；性能先测后改（`PROPOSED`；ADR-S4-05/06/08/14） |

> 说明：本表是“目标要解决什么”的摘要，不表示上述差距都必须在同一批解决；批次与前置依赖见 [REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)。

---

## 3. 目标架构

### 3.1 目标架构图

```mermaid
flowchart TB
  subgraph HOSTS["接入与宿主（外围；保留对外形态，PROPOSED）"]
    CLI["CLI：本地同步；File 或本地 SQLite"]
    DESK["Desktop：Tauri + sidecar + WebView；SQLite"]
    WEB["Web：FastAPI + worker；PostgreSQL；Redis/Arq 可选"]
    SDKM["SDK 与第三方接口：冻结维护，去留待用户决定"]
  end
  subgraph CONTRACT["协议与同步层（PROPOSED）"]
    PROTO["版本化 HTTP/WS 契约：生成 schema、稳定错误码、事件失效注册表、query key 工厂"]
  end
  subgraph MGMT["EPUB 项目管理域（PROPOSED）"]
    PROJ["Project / Source / Config / Settings"]
    JOB["Job 生命周期：共享状态机 + lease + idempotency + cancel"]
    EXPT["导出/导入编排：一致快照、原子发布、保留与清理"]
  end
  subgraph ENGINE["Core EPUB 翻译引擎（PROPOSED）"]
    PREP["Prepare：EPUB 解析、策略冻结、摘要/大纲"]
    TRANS["Translate：批次、续跑、对齐、术语端口调用"]
    QA["Review / Autofix：可选质量阶段（保留）；影子状态 → 显式发布"]
    OUT["渲染与导出计划：EPUB 快照回填"]
  end
  subgraph GLOSS["独立术语域（PROPOSED，方案 B）"]
    GDOM["Glossary Catalog：Library / Term / Sense / Alias / NoteFact / Conflict / Audit"]
    GBIND["Project 与 Glossary 的 M:N link+override；不可变 view snapshot；task pin"]
  end
  subgraph PORTS["端口与适配器（PROPOSED）"]
    PLLM["Provider 适配层：保留入口与路由指纹；生命周期/预算/usage/错误本体加固"]
    FEPUB["EPUB 格式适配器：Rust _epub_native 与 Python 边界"]
    OPT["可选适配器：DOCX/HTML/FB2/TXT/MD；PDF + MinerU；BabelDOC HTTP bridge"]
    PORTS2["能力端口：ProjectState / Artifact / Glossary / Job / Usage / Lock / UnitOfWork"]
    ADPTS["存储适配器：File / SQLite / PostgreSQL / Redis-Arq 可选"]
  end
  subgraph CROSS["横切与交付（PROPOSED）"]
    OBS["可观测：结构化事件、指标、健康检查、追踪 ID、基准脚本"]
    PKG["打包：EPUB core 为最小集；hosts 与 optional extras 分层；AGPL 不入 core"]
  end
  CLI --> PROJ
  DESK --> PROTO
  WEB --> PROTO
  SDKM -.->|"冻结，去留待定"| ENGINE
  PROTO --> PROJ
  PROTO --> JOB
  PROJ --> JOB
  PROJ --> EXPT
  JOB --> ENGINE
  EXPT --> OUT
  ENGINE --> PLLM
  ENGINE --> GDOM
  ENGINE --> FEPUB
  ENGINE --> PORTS2
  GDOM --> PORTS2
  GBIND --> GDOM
  PROJ --> GBIND
  PORTS2 --> ADPTS
  PLLM --> OBS
  JOB --> OBS
  EXPT --> OBS
  OPT --> PORTS2
  OPT -.->|"仅显式安装/配置时启用"| PKG
  FEPUB --> PKG
```

> 图读法：上层只能向下依赖；`GLOSS` 与 `ENGINE` 之间通过术语端口交互，`ENGINE` 不直接持有 `GlossaryStore`；`PLLM` 不依赖项目状态/术语/存储；`OPT` 永远不被 `ENGINE` 核心静态导入。宿主与可选组件的最终去留（Web、SDK、PDF、BabelDOC、非 EPUB 格式）都是等待用户确认的 `PROPOSED` 事项，不在本图中预先批准。

### 3.2 目标模块边界与职责（`PROPOSED`）

| 目标逻辑模块 | 核心职责 | 对外端口/接口 | 现有落点（anchor） | 目标依赖规则 |
| --- | --- | --- | --- | --- |
| 领域模型与文本算法 | `Document`/`Chapter`/`Segment`、`Unit`/`RichText`、对齐、token 预算、稳定身份 | 纯数据模型 + 纯函数；无端口 | `packages/core/wenyi_core/{models,text}` | 不依赖 pipeline/格式化实现/存储/LLM |
| Core EPUB 翻译引擎 | 准备、批次翻译、润色、上下文/提示、发布校验、EPUB 导出计划；Review/Autofix 作为可选质量阶段（保留、可条件化启用，是否默认开启待 PD-05 用户决定；见 [EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md) §2/§7） | 公开步骤与内部阶段服务；只通过端口访问术语、Provider、存储、格式适配器；可选阶段通过能力注册表/阶段表发现（`PROPOSED`） | `pipeline/*`、`steps/*`、`i18n/*`、`formats/{ingest,assemble}`、`editing/*` | 依赖领域模型 + 端口；不直接打开 SQLite/文件状态、不导入宿主；核心翻译/导出不得反向依赖 Review/Autofix 或可选格式 |
| EPUB 格式适配器 | EPUB ingest/export/edit/render 的模板、锚点、注释、对象、目录、导航 | `FormatAdapter` 契约：`read` / `plan_export` / `write` / `validate` / `warnings`（名称 `PROPOSED`） | `formats/ingest/epub_reader.py`、`formats/assemble/epub_*.py`、`formats/markup/*`、`packages/core/rust/src/epub/*` | 依赖领域模型/文件工具；不依赖 pipeline、LLM、宿主 |
| 可选格式与 PDF 适配器 | DOCX/HTML/FB2/TXT/MD、PDF+MinerU、BabelDOC bridge | 同一 `FormatAdapter` 能力端口；外部服务配置显式注入 | `formats/ingest/{docx,html,fb2,text,pdf}*`、`formats/assemble/{docx,html,text,pdf}*`、`formats/pdf_bridge/*`、`rust/src/{docx,html,fb2,text,pdf}` | 仅由组合根/可选扩展装配；核心静态不导入；BabelDOC 只走 HTTP |
| 独立术语域 | 术语库、术语、冲突/裁定、笔记事实日志、别名/匹配规则、渲染、绑定关系 | `GlossaryRepository` / `GlossaryService`（`PROPOSED`）；读/写/快照接口；不暴露 SQLite 细节 | `packages/core/wenyi_core/glossary/*`；新增自有数据模型与存储（见 [GLOSSARY_TARGET_ARCHITECTURE.md](../../planning/glossary/GLOSSARY_TARGET_ARCHITECTURE.md)） | 依赖自身模型/端口；不依赖 pipeline、Provider、宿主；被引擎通过端口调用 |
| Provider 适配层 | 请求/路由/指纹、适配器注册、限额/重试/取消、用量归一化、错误本体、凭证脱敏 | `LLMClient.complete/complete_json`、`ProviderAdapter`、`RoutedLLMClient`（保留）；omitted 生命周期/预算/usage 视图 | `packages/core/wenyi_core/llm/*`、`providers/*` | 依赖自身配置/usage/error 模型；不依赖存储、术语、pipeline、宿主 |
| EPUB 项目管理域 | 项目、源文件、配置、章节/状态、导出记录与产物、设置、迁移编排 | Repository/UoW/服务接口；项目状态端口；导出编排服务 | `wenyi_backend` routers/services/execution/ports；`apps/api` 与 `wenyi_desktop` 适配器 | 依赖引擎公开入口 + 端口；不直接依赖具体 DB 驱动 |
| 任务生命周期（横切） | 统一 Job 状态、转移、lease、幂等键、取消、恢复、回执/审计 | 纯状态机 + JobStore/Lease 端口 + 宿主执行适配器（`PROPOSED`） | `packages/backend/wenyi_backend/job_service.py`、`execution/*`、`workers/*`；`wenyi_desktop/local_runtime.py` | 纯状态机无 IO；宿主/存储只实现端口；调度权威来自 JobStore 与锁/lease |
| 存储端口与适配器 | 项目状态、产物、术语、Job、用量、锁、工作单元 | 窄能力端口；共享契约测试 | `packages/core/wenyi_core/storage/*`、`apps/api/wenyi_api/{storage_pg,dal,adapters}.py`、`apps/desktop/backend/wenyi_desktop/local_backend.py` | 适配器依赖端口；领域只依赖端口；不反向依赖宿主/HTTP |
| 协议/同步层 | HTTP/WS schema、错误码、事件、失效规则、query key 工厂 | OpenAPI/JSON Schema 派生 TS、WS 事件 envelope、稳定错误码、运行时校验器 | `packages/shared-schema/*`、`packages/ui/src/api/*`、`packages/ui/src/lib/{ws,projectQuery}.ts`、backend `routers/*`、`schemas.py` | 依赖应用服务 DTO；不包含平台特化逻辑；Web/Desktop 共用 |
| 可观测与基准 | 结构化日志、事件、指标、进度、健康/就绪、基准采集 | 日志/指标/事件端口；只读诊断；不参与业务决策（除取消/暂停检查点） | `wenyi_core/observability.py`、`wenyi_backend/metrics.py`、`wenyi_backend/live_statistics.py`、Desktop diagnostics | 横切依赖端口，不反向依赖领域内部；不记录密钥/书稿正文（默认） |

### 3.3 目标依赖方向（硬规则，`PROPOSED`）

```text
CLI / Web(API+Worker) / Desktop(sidecar+UI) / 可选 SDK
        │  （组合根：显式注入配置、凭据、存储适配器、Provider 凭据、格式扩展）
        ▼
EPUB 项目管理 + Job 生命周期 + 协议服务
        │
        ▼
Core EPUB 翻译引擎（pipeline / steps / i18n / editing 的公开契约）
        ├──► 领域模型与文本算法（models / text / files）
        ├──► Glossary Port ──► 独立术语域（自有模型与存储）
        ├──► Provider Port ──► Provider 适配层（LLMClient / ProviderAdapter）
        ├──► Storage Ports ──► File / SQLite / PostgreSQL 适配器
        └──► EPUB Format Port ──► EPUB 适配器（Rust _epub_native）
可选：非 EPUB / PDF / MinerU / BabelDOC 适配器 ──► 同一格式/服务端口（不进入核心静态依赖）
可观测/基准 ──► 只通过事件/指标/日志端口被上层调用
```

必须保持的边界（与现有架构测试一致的标 `VERIFIED` 规则，新增的标 `PROPOSED`）：

- `pipeline/` 只能像外部调用者一样使用 `wenyi_core` 的公开名称（`from wenyi_core import ...`），相对导入仅限自身内部；`pipeline` 对 `formats` 的兼容导入白名单（`PIPELINE_FORMAT_IMPORTS`）只减不增（`VERIFIED`：`AGENTS.md`、`packages/core/tests/test_architecture_boundaries.py`；未运行）。
- `orchestrator.py` 是薄 façade：不直接导入 `steps`/`formats`/`glossary`/`llm`，不拥有线程池，不直接写状态（`VERIFIED` 规则，测试存在）。目标上它应保持薄，或由共享 Job 适配器替代它持有的锁编排（`PROPOSED`）。
- `steps/agents/` 不依赖 pipeline/状态机/RunStore；目标同样不直接依赖具体 `Storage` 或 `GlossaryStore` 实现（现状有 `glossary_extractor` 与 `GlossaryStore.terms_in` 直接调用，属于 B3/B4 要收紧的点；`VERIFIED` 现状，`INFERRED` 影响）。
- `formats/`（含 EPUB）不依赖 `steps`/`llm`/`pipeline`；只依赖 `text`/`models`/`files` 与格式端口（`VERIFIED` 规则）。
- 独立术语域不依赖 `pipeline`、`review`、任何宿主或 Provider；`pipeline`/`review` 通过术语端口获取只读快照或提交候选（`PROPOSED`）。
- Provider 适配层不依赖项目状态、术语、存储或 pipeline；路由身份/指纹只由 Provider 配置与 adapter 协议决定（`PROPOSED`，现状基本如此：`llm/*` 不导入 storage；`VERIFIED` 静态）。
- 领域服务不打开 SQLite、不解析运行目录路径、不写文件状态；文件/目录布局只存在于存储适配器与宿主组合根（`VERIFIED` 约束，但 `Storage` 路径属性与 `ReviewRunStore` 默认 `FileArtifacts` 是已知缺口：`storage/protocol.py:41-47`、`review/run_store.py:23,415,460,480`）。
- 宿主不绕过项目管理/执行服务直接调用 Core 内部实现；`wenyi_backend` 不导入 `wenyi_api`/`wenyi_desktop`/psycopg/redis/arq/keyring/sqlite3；只有组合根（`execution/bindings.py`）绑定 `Orchestrator`（`VERIFIED`：`test_backend_boundaries.py` 约束，未运行）。
- 可选适配器不被核心包静态导入；是否可安装/可启用由打包与配置声明，不靠运行期进程全局开关决定平台（`PROPOSED`，沿用 `AGENTS.md` 的“不用进程全局开关决定当前平台”）。

---

## 4. 数据所有权模型（`PROPOSED`）

目标数据分为七类，每类只有一个写入口所有者；跨类只引用 ID/版本或不可变快照。

| 数据类 | 所有者（写入口） | 持久化落点（目标） | 内容示例 | 权威性/不变量 |
| --- | --- | --- | --- | --- |
| 源文件与源身份 | 项目管理 | Web：`DATA_DIR/<pid>/source-*` + 元数据；Desktop：项目目录 `source-*`；File：运行目录源文件 | 原始 EPUB/其他格式、`source_sha256`、`source_meta` | 内容寻址；`source_sha256` 绑定输入，不按文件名复用状态；替换源需显式失效派生缓存（`VERIFIED` 现状不变量） |
| 项目状态 | 项目管理 + 引擎（经存储端口） | PG：`projects/chapters/segments/segment_revisions`；Desktop：每项目 `state.sqlite3` 的 artifacts；File：`manifest.json` + `chapters/ch*.json` | `project.status`、`manifest`、章节/段落 target、`target_before_polish`、语言策略 checkpoint、配置快照 | `manifest` 最后提交；`target is None` 未译、`""` 为合法空译；章节/段索引与锚点稳定；`source_sha256` 校验（`VERIFIED` 不变量；导出空值回退是 TD-17 待决） |
| 术语库与项目绑定 | 独立术语域（catalog 自有） | 术语 catalog：CLI `config.state_dir/glossary/catalog.sqlite3`（可覆盖）与 Desktop `<workspace>/glossary/catalog.sqlite3`（独立文件，与目录库/项目目录分离），Web 为 PG `glossary_*` 表；可导出 `.wenyi-glossary.json`/CSV | `glossary_library` / `glossary_term` / `glossary_sense` / `glossary_alias` / `glossary_note_fact` / `glossary_audit_event`、`glossary_project_link`（M:N）、`glossary_project_override`、`glossary_snapshot`（`library_release` / `project_view`）、项目工件 `glossary/pins/<task_id>.json` | 库独立存活（项目删除只删 link/override/pin，不级联删库）；库内冲突保留旧译；快照不可变且内容寻址；任务按 pin 读取固定快照；legacy 单库迁移后渲染字节/顺序/指纹保持；详见 [GLOSSARY_TARGET_ARCHITECTURE.md](../../planning/glossary/GLOSSARY_TARGET_ARCHITECTURE.md)、[GLOSSARY_DATA_MODEL.md](../../planning/glossary/GLOSSARY_DATA_MODEL.md)（`PROPOSED`） |
| 项目产物与缓存 | 项目管理（产物）/引擎（缓存） | PG `artifacts`/`artifact_events`；Desktop `state.sqlite3.artifacts`；File 运行目录相对路径文件；**与术语库分离** | 审阅运行（影子）`reviews/<rid>/*`、Autofix 索引、精度草稿/档案、编辑工作区对象/发布记录、解析缓存、`parsed_document.json`、digest/synopsis/analysis 缓存、reader 投影 | artifact key 为运行目录相对路径、`/` 分隔；正式状态键（manifest/chapter）保留；缓存可重建且带版本身份；发布/导出只读一致快照（`VERIFIED` 现状原则） |
| 任务/队列/租约/进度 | Job 生命周期（宿主适配器 + JobStore） | Web：PG `jobs`/`exports` + 可选 Redis 队列/遥测；Desktop：catalog `jobs`/`exports`/`progress`；File/CLI：无持久 job 或后续可选本地 JobStore | `job_id`/`run_id`、kind、状态、lease owner/epoch/expiry、幂等键、回执、导出 tombstone、暂停/取消请求 | 同一项目同一时刻一个有效写者；重复投递不产生第二次执行；状态由 CAS/lease 保护；恢复不误杀活写者；控制面/查询面共享同一权威（`PROPOSED`） |
| 用量账本与审计事件 | 账本协调器 / 事件日志 | 书级 `usage.json`（PG `projects.usage`）、`reviews/<rid>/usage.json`、`usage-pending.json`（两阶段日志）；`events.jsonl`/PG `events` | 用量 `schema_version=3`、计时、`pipeline_*`、`usage_summary`、审阅/术语事件 | 追加/累计账本；重试与续跑不重复计费；用量发布基于持久基线而非仅内存 checkpoint；事件只追加、可裁剪策略单列（`VERIFIED` 设计意图；TD-03 需修） |
| 设置、配置与凭据 | 设置服务（全局/项目配置）；宿主凭据端口（Desktop） | PG `application_settings` + `configuration_backups`；Desktop catalog `application_settings` + `desktop_credentials`（只存引用）；File 本地配置 | 全局设置、模板、项目 `config`/`strategy`、Provider 路由配置（仅 `api_key_env`/引用）、Desktop vault 引用 | 密钥绝不写入配置、项目状态、事件、日志、WebView 存储；`config_snapshot` 随 Job 冻结；设置 revision 乐观并发；`api_token`/签名 secret 属于部署机密，不入库（`VERIFIED` 约束） |

**不属于权威数据的派生/可重建项**：解析预览、章节摘要、全书梗概、风格分析、digest/synopsis 缓存、reader 投影（`reader_chapters`/`reader_segments`）、导出列表之外的临时渲染目录、进度缓存（可丢，重算）。这些内容必须有独立命名空间/版本，丢失不得破坏项目状态（`PROPOSED`）。

### 4.1 术语库与项目关联的边界（目标，`PROPOSED`；细化设计见 [GLOSSARY_PROJECT_RELATIONSHIP.md](../../planning/glossary/GLOSSARY_PROJECT_RELATIONSHIP.md) 与 [GLOSSARY_DATA_MODEL.md](../../planning/glossary/GLOSSARY_DATA_MODEL.md)）

- **术语库（library）是独立聚合根**：拥有自己的 catalog 存储（CLI/Desktop 独立 SQLite catalog 文件；Web 为 PG `glossary_*` 表），术语由 `glossary_term → glossary_sense / glossary_alias / glossary_note_fact` 组成，带 revision、审计与不可变快照（`library_release` / `project_view`）；删除项目不删除库；旧每项目术语表（`glossary.db`、`state.sqlite3` 表、PG `glossary`/`term_conflicts`）在迁移期保持只读，不作为目标权威（`PROPOSED`；现状证据见 `glossary/store.py:50-80` 与 Stage 3 `DATA_MODEL.md` §2.3/§4.2）。
- **M:N 关联**：通过 `glossary_project_link(project_id, library_id, priority, enabled, pin_policy, pinned_snapshot_id, merge_policy)` 关联（同一项目对同一库一条；`priority` 数值小者优先；`pin_policy=follow|pinned`；`enabled` 可停用而保留历史）；项目还可用 `glossary_project_override`（`replace` / `suppress` / `add`）表达项目本地覆盖，不修改共享库、不影响其他项目（`PROPOSED`）。
- **确定性合并与顺序**：合并发生在快照构建时（不在每次查询动态合并）：启用的 link 按 `(priority ASC, library_id ASC)` 排序，项目 override 优先级最高；跨库同一 `source_key` 的冲突由高优先级库进入快照主行，其余进入冲突记录（不丢弃）；排序按库优先级分块、块内按库内 `position`，`add` 行追加末尾；**legacy 单库迁移必须保持原插入序，`render_legacy` 输出与现状 `render_glossary`/`render_term_notes` 逐字节一致**（`PROPOSED`；提示前缀与指纹约束见 `glossary/rendering.py:14-66`、`glossary/store.py:424-433`）。
- **任务固定（task pin）**：任务启动时把项目视图快照固定到项目工件 `glossary/pins/<task_id>.json`（`snapshot_id + digest + renderer_version`），运行期间只读该快照、不读可变库表；续跑沿用原 pin，显式 re-pin 才切换并记录事件；pin 缺失（如 catalog 恢复到旧备份）报 `GlossarySnapshotMissing`，不静默改用最新快照（`PROPOSED`；与 [TASK_SCHEDULING_REDESIGN.md](../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md) 的任务 ID/租约模型对齐）。
- **迁移与开关**：`glossary.backend ∈ {legacy, shadow, library}`（默认 `legacy`）；`shadow` 期读/写仍以 legacy 为权威、后台同步器把 legacy 变化幂等同步到 catalog 并做只读影子比较（不静默双写）；进入 `library` 前须通过影子零差异、备份与反向导出工具 `export_project_views_to_legacy` 演练（见 [GLOSSARY_MIGRATION_PLAN.md](../../planning/glossary/GLOSSARY_MIGRATION_PLAN.md)）；任何共享/覆盖/标题自动入库等语义变化须用户单独批准（PD-07，对应 Q-P6）。

---

## 5. 同步/异步边界、端口与事务

### 5.1 同步与异步的分界（`PROPOSED`）

| 区域 | 调用形态 | 约束 |
| --- | --- | --- |
| 引擎核心（翻译批次、上下文、对齐、审阅块、自动修复校验、EPUB 计划/渲染） | 同步 Python 调用；并发由领域内部的显式执行策略控制（有序合并） | 不直接等待网络/DB 异步对象；不拥有全局进程级队列；所有外部 IO 经端口或注入的 client；能在 CLI 同步运行，也能在 Web/Desktop worker 内运行 |
| Provider 调用 | 同步 `LLMClient.complete` 语义保留；重试/退避/取消由 `retrying.py`/`RequestLimits` 负责 | 取消是协作式（检查点+HTTP 客户端超时）；不假装能强行中断在途 HTTP；路由/usage/错误本体与传输解耦 |
| Job 生命周期/队列 | 宿主边界异步：Web Arq/worker、Desktop LocalRuntime、CLI 同步或本地任务 | 领域不依赖 asyncio；JobStore 是唯一权威；队列是投递机制；入队失败/陈旧消息/重复投递都不改变业务结果；恢复基于 lease/锁而非仅时间阈值 |
| Web 请求处理 | 异步 HTTP/WS 端点；同步 DB/锁/文件操作通过线程池/显式 offload，不在事件循环线程阻塞 | 锁不跨网络等待持有（如 `project_write` 包裹 `await enqueue` 的现状要拆开：先持久化受理，再入队，失败补偿或由恢复收敛；`INFERRED` 风险、`PROPOSED` 目标） |
| 导出/渲染 | 可取消的长任务（协作检查点）；在一致快照上渲染，临时目录原子发布 | 取消/超时释放 worker 槽位；失败/取消/陈旧输出由持久清理 sweep 回收；不删除活动渲染/下载租约文件 |
| 前端同步 | HTTP 读取/变更 + WebSocket 进度/失效；重连以服务端序号/游标补齐 | 前端不是调度权威；query 失效/轮询由事件→keys 注册表统一驱动；服务端 API 提供权威状态；离线/重连后重读权威 |
| 外部服务（MinerU/BabelDOC/插件/更新） | 显式子进程/HTTP 边界；超时、取消、重试、能力探测 | 仅可选组件使用；不进入核心领域模型；失败带明确能力/版本错误；不静默重试不可重放操作 |

### 5.2 目标端口清单（名称 `PROPOSED`，实现时由 ADR/设计文档定稿）

| 端口 | 方向 | 主要方法（概念） | 现有对应/说明 |
| --- | --- | --- | --- |
| `ProjectStateStore` | 引擎/项目管理 → 存储 | 读 manifest/章节、保存章节/批次（带冲突守卫/版本）、初始化 begin/commit/finish | 现 `Storage` 的 manifest/chapters 部分 + `RunStore`/`SqliteStorage`/`PostgresStorage` |
| `ArtifactStore` | 引擎/审阅 → 存储 | 读写/列举/追加快照 artifact、按相对 key；不暴露 OS 路径 | 现 `ArtifactStorage` + `FileArtifacts`/DB artifacts；目标去掉 `run_dir/source_dir/reviews_dir` |
| `GlossaryRepository` / `GlossaryService` | 引擎/项目管理/宿主 → 术语域 | 只读快照（用于提示/审阅）、候选提交（幂等）、冲突/裁定、库 CRUD、绑定管理 | 替代 `GlossaryStore` 直接调用；保留 `GlossaryTerm` 公开字段/匹配纯函数 |
| `JobStore` / `JobLifecycle` | 项目管理/宿主 → Job | admit/claim/renew/complete/fail/cancel/request_pause、按项目/幂等键查询、恢复候选 | 替代散落的状态字符串拼装；纯状态机共享；Storage/host 适配 |
| `UsageLedger` | 引擎/Provider → 账本 | `prepare_usage_commit`/`recover_usage`/读写账本/基线 | 现接口保留语义；修复协调器共享 client 问题（TD-03） |
| `LockManager` / `UnitOfWork` | 引擎/项目管理 → 存储 | 书级/项目级长锁、短状态事务、导出/产物专用锁、可重入/超时/异常契约 | 现 `locks.py`/`Storage.lock/state_lock`；明确 File 无回滚的能力声明 |
| `FormatAdapter` | 引擎/项目管理 → 格式 | EPUB：read/plan_export/write/validate；可选格式同契约 | 现 `formats/ingest/segmenter.py` + `formats/assemble/writer.py` 的分发；目标改为注册/选择而非核心硬编码 |
| `ProviderPort`（`LLMClient`） | 引擎 → Provider | `complete/complete_json`、`usage_summary`、`cancel`、`validate_credentials`、`request_snapshot` | 保留现有公开形状与路由指纹；只做 hardening 与内部拆分 |
| `Clock` / `UuidGen` / `IdGen` | 引擎/领域 → 注入 | 确定性测试所需的当前时间、ID | 测试确定性（TID/clock）；生产用系统实现（`PROPOSED`） |

**事务/锁语义目标（`PROPOSED`）**：每个适配器用共享契约测试证明同一套语义：缺失对象异常类型、状态锁嵌套行为、长锁与状态锁关系、锁顺序（项目写锁 → 状态/事务 → 行；导出锁 → history 锁 → publish；禁止反向）；File 后端不声称具备事务回滚，若不能补齐则把回滚能力建模为可选事务能力，调用方按能力使用而非假设三者等价。锁持有者记录与超时可用于诊断与恢复判定；PG session lock 跨实例重入必须有检测/超时（TD-11）。

---

## 6. 不变量清单（目标必须保持；变更需显式 ADR/版本；`PROPOSED` 批准后生效）

| ID | 不变量 | 现状证据 | 目标要求/说明 |
| --- | --- | --- | --- |
| INV-01 | `target is None` 表示未译；`target == ""` 是合法译文（不能按真假值判未完成） | `models/document.py:49-62`；`pipeline/translate/translation_batch.py:96-117`；`AGENTS.md`（`VERIFIED`） | 保留；导出层空值回退差异是 TD-17，由 D-05 产品决定；统一前不改语义 |
| INV-02 | 状态与输入内容绑定：`source_sha256`/初始化身份校验；同文件名不同内容不得复用状态 | `files/source_hash.py`、`prepare/input_preparation.py`、`storage/*`（`VERIFIED` 规则） | 保留并扩展到术语绑定快照与导出快照；源失效触发派生缓存失效 |
| INV-03 | 初始化 manifest 最后提交；失败重试可重建派生状态 | `pipeline/prepare/preparation.py`；`storage/run_store.py`（`VERIFIED`） | 保留；新增 Job/迁移状态不得先于数据提交可见 |
| INV-04 | 章节/锚点/段索引/`babeldoc_id` 等身份稳定；发布/导出以稳定身份与摘要校验 | `formats/ingest/epub_reader.py`、`formats/markup/*`、`formats/assemble/html_source.py`（`VERIFIED`） | 保留；格式适配器拆分不改变身份生成规则 |
| INV-05 | Prompt 可见字节与缓存/路由身份稳定；重构前后请求逐字节一致，除非有意变更并显式版本化 | `AGENTS.md`；`i18n/policy/models.py`；`test_architecture_boundaries.py`（`VERIFIED` 规则） | 保留；术语独立化/Provider 加固不得静默改变模型可见文本；provider 层的 JSON 后缀若影响模型可见请求，纳入版本化测试与身份说明（TD-24/25 待决） |
| INV-06 | 审阅只写影子状态；只有显式启用的 Autofix 发布可在先写索引后更新正式 `target`，且不改 manifest/术语库 | `pipeline/review/*`、`pipeline/autofix/autofix_plan.py`、`autofix_publish.py`（`VERIFIED` 设计） | 保留；统一生命周期后仍禁止普通运行写正式译文；Autofix 与并发编辑的冲突需拒绝或合并而非覆盖 |
| INV-07 | 用量与事件是追加/累计账本；重试/续跑不重复计费或重复计事件（事件可去重键） | `pipeline/run/runtime_usage.py:31-74`；三后端 `prepare_usage_commit`/`recover_usage`（`VERIFIED` 设计意图；TD-03 例外） | 目标以持久账本基线 + 幂等提交消除共享 client 双计/异常窗口；修正不得丢账（丢失比重复更糟） |
| INV-08 | 书级长锁、状态锁、事件/产物专用锁作用域与顺序明确；长流程期间单写者 | `storage/locks.py:27-32`；`TASK_SCHEDULING.md` §2.3/§9（`VERIFIED` 规则） | 保留并形式化为 Job lease/fencing + 锁契约；`run_steps` 阶段间不得出现无主窗口（TD-10） |
| INV-09 | 导出从 manifest+章节的一致快照读取；源哈希前后校验；原子发布 | `pipeline/finalize/finalization.py`；`storage/run_store.py:create_export_snapshot`；`files/publish.py`（`VERIFIED`） | 保留；导出取消/清理不得破坏已发布或正在读取的文件 |
| INV-10 | 术语冲突保留旧译；自动流程不静默覆盖已确认 target；人工裁定/更新语义跨入口一致 | `glossary/store.py:338-401`；`TERMINOLOGY_SYSTEM.md` §2.3/§7（`VERIFIED`；Web 与 File 更新语义差异是已知债务） | 术语独立化后统一语义；跨库冲突按显式策略可追溯；任何自动写入必须幂等且带来源 |
| INV-11 | 术语注入顺序稳定（当前为插入序）；审阅/精度缓存指纹包含完整有序术语 | `glossary/store.py:424-433`；`review/review_workflow.py`；`precision.py`（`VERIFIED`） | M:N 绑定后有确定排序规则；迁移保序；顺序/内容/绑定变化进入术语身份 |
| INV-12 | 密钥只在环境/系统凭据库/会话内存/调用参数中；不进入配置、项目状态、事件、日志、WebView 存储、备份 | `AGENTS.md`；`local_credentials.py`；`llm/credentials.py`（`VERIFIED` 设计；TD-27/28 例外面） | 保留并收紧错误/备份/测试路径；测试只用哨兵假密钥 |
| INV-13 | 错误对外只暴露稳定 code/摘要；原始 provider 响应/请求体不落事件/API/审阅记录 | `llm/errors.py:describe_provider_failure`；TD-28 现状缺口（`VERIFIED` 方法存在；`INFERRED` 泄漏面） | 统一错误本体：分类用于控制流，摘要用于展示；重试分类不因脱敏丢失（如余额/配额仍可恢复） |
| INV-14 | Provider 路由/模型身份/指纹由协议版本、endpoint、模型选项、输出上限与连接选项决定；已配置路由不得因内部重构改变指纹 | `llm/routing.py:resolve_model`；`llm/router.py`（`VERIFIED` 现状设计） | 保留；新增字段/语义变更需版本化与 ADR；usage 账本字段兼容升级 |
| INV-15 | BabelDOC/AGPL 仅通过 HTTP 进程隔离；主仓不引入 AGPL 依赖 | `formats/pdf_bridge/__init__.py:1-4`；`AGENTS.md`（`VERIFIED`） | 保留；若用户决定移除 BabelDOC，只能通过独立授权批次移除接口与文档，不在核心中夹带 AGPL |
| INV-16 | 原生/格式输出 fail-closed：锚点/源文/摘要不一致时拒绝导出或给出明确未解决警告，不静默输出错位内容 | `formats/assemble/html_source.py:56-138`；`epub_native.py:81-140`；`markup/objects.py`（`VERIFIED`） | 保留；可选格式适配器同样需声明验证/警告责任与可观察输出 |
| INV-17 | artifact key 为可移植相对路径（`/` 分隔）；正式状态键保留；跨平台一致 | `storage/artifact_keys.py`、`storage/run_store.py:638-688`（`VERIFIED`） | 保留；端口不再返回 OS 绝对路径；术语域自有 key 命名空间不得与项目 artifact 冲突 |
| INV-18 | 同一项目/同一 connector 的配额与预算在单次运行内一致；取消/暂停是协作式但必须在安全点生效；不宣称能强行终止在途 HTTP | `llm/limits.py`；`execution/runner.py`；Desktop supervisor（`VERIFIED` 机制） | 保留语义并清晰化：lease 过期/取消/失败后的状态与产物一致；禁止在取消后仍静默发布成功（除非原子提交已完成，需明确回执） |
| INV-19 | 所有迁移可回退或前滚：只增字段/新增版本化表与 artifact 命名空间；旧读路径保留到退出窗口结束 | `AGENTS.md` 迁移/兼容期望；既有迁移 v1–v3 只增；`INFERRED` 目标要求 | 禁止原地破坏性重写已有业务数据；迁移脚本幂等、可重入；旧版本应用读新库的行为有明确策略 |
| INV-20 | 不变量可测试：每个 INV 至少一个架构边界/契约/故障注入用例；未运行的验证不得记为通过 | Stage 3 全部为静态；`TESTING_AND_CI.md`（`VERIFIED` 测试存在但未运行） | B0 起建立测试与基准门禁；每批附实际运行证据；无证据即未验证 |

---

## 7. 运行形态、存储拆分与平台职责

### 7.1 存储拆分（`PROPOSED`，目标不是换引擎）

| 宿主/场景 | 权威项目状态 | 术语域存储 | 队列/租约 | 文件/产物 |
| --- | --- | --- | --- | --- |
| CLI / 本地脚本（File 模式） | 运行目录 `manifest.json` + `chapters/*.json` + `events.jsonl`（同步执行，无持久 job；`TASK_SCHEDULING_REDESIGN` 建议不强制引入 job 表，仅可选观测扩展） | 独立 catalog：`config.state_dir/glossary/catalog.sqlite3`（可覆盖）；项目侧工件 `glossary/project.json` 与 `glossary/pins/<task_id>.json`；旧 `glossary.db` 仅迁移期只读 | 无（进程内锁/OS 文件锁）；CLI 同步任务直接以进程内状态机执行 | 运行目录相对文件；导出 `publish_target` 原子发布；备份=目录+catalog+哈希清单（先 catalog 后项目） |
| Desktop | `catalog.sqlite3`（项目/Job/导出/设置/进度/凭据引用）+ 每项目 `state.sqlite3` | 独立 catalog：`<workspace>/glossary/catalog.sqlite3`（与目录库并列、独立文件，不放入项目目录）；项目侧 pin 工件在 `state.sqlite3` artifacts | `LocalRuntime` + SQLite JobStore + OS 文件锁 + lease 列（`TASK_SCHEDULING_REDESIGN` 提议 catalog `user_version+1`，需兼容旧应用拒绝新库问题）；无 Redis | 项目目录内相对路径；原生保存经 Rust 安全边界；备份=目录库+项目+catalog+校验 MANIFEST；备份顺序先 catalog 后项目 |
| Web | PostgreSQL（项目/章节/artifact/usage/events/exports/settings） | PostgreSQL `glossary_*` 表（独立表族，与项目表同库；项目删除只删 link/override/pin，不删库） | JobStore 在 PG（`TASK_SCHEDULING_REDESIGN` 提议新增 lease 列/迁移版本）；Redis/Arq 是可选投递/遥测（Web 多进程并发依赖 PG 锁，不是 Redis 锁） | `DATA_DIR` 仅存原文、解析缓存、导出产物与必要的临时渲染目录；元数据不落回文件副本 |
| 跨后端共享 | 存储能力端口 + 共享契约测试；不共享物理 schema | 术语域仓储接口 + 可移植导出格式（JSON/CSV）；`glossary.backend` 三态（legacy、shadow、library） | Job 生命周期纯状态机 + 端口 | artifact key 规则统一；备份/恢复演练；pin 对应快照缺失报 `GlossarySnapshotMissing` |

- **不决定换数据库引擎**：本文件只规定端口与所有权；SQLite（本地/Desktop）与 PostgreSQL（Web）保留，Redis/Arq 仅 Web 可选；是否长期淘汰 File 后端、是否让 CLI 改用 SQLite、是否保留 Web 形态，均为等待用户批准的产品/架构决策（见 ADR-S4-04）。
- **术语域存储位置**：独立术语库是自有聚合，不再默认“一个项目一份内嵌表”；CLI/Desktop 的 catalog 是独立 SQLite 文件（带 schema 版本元数据），与项目目录解耦；Web 为 PG `glossary_*` 表；项目关联/覆盖/快照/pin 见 §4.1 与 [GLOSSARY_MIGRATION_PLAN.md](../../planning/glossary/GLOSSARY_MIGRATION_PLAN.md)。迁移期 `glossary.backend` 默认 `legacy`，`shadow` 读/写 legacy + 后台同步/影子比对，`library` 才切换权威。

### 7.2 前端协议与状态同步（概要，细节见 ADR-S4-12 与测试策略）

- **协议**：HTTP 请求/响应与 WS 事件共享版本化契约；从后端 schema 生成 TS 类型（含 Desktop 控制路由的 schema-only 生成），错误使用稳定 code + 安全 message + 冗余 detail 兼容；前端在边界做运行时校验（可用已有依赖或轻量手写校验器，是否引入/启用新校验库需单独评估，当前 `zod` 等属未使用依赖见 TD-34）。
- **状态同步**：服务端权威；WS 事件带项目/运行身份与单调序号或可恢复游标；前端维护单一事件→查询失效/轮询注册表（替代散落 `refetchInterval` 与手写 `snapshotKeys`），`chapterIssues` 等遗漏键定点修复；重连/完成后重新对账；轮询仅作为 WS 不可用时的降级；前端不维护调度状态机副本，只投影服务端状态。
- **Desktop 控制面**：更新/插件/凭据/库位置等控制路由必须有可生成契约与稳定错误码；若运行时仍隐藏于主 OpenAPI，应通过独立 schema-only app 生成类型（见 [MAINTENANCE_REVIEW.md](../../audit/MAINTAINABILITY_REVIEW.md) 与 TD-29）。
- **兼容性**：API/WS 版本以可加字段为先；旧客户端兼容窗口内的字段不删除/不改语义；破坏性变化通过新版本/新端点与显式升级检查；Desktop 宿主与 sidecar 同版本发布时仍需校验协议版本，防止回滚混用。

### 7.3 可观测性（`PROPOSED`）

- **结构化事件/日志**：所有 Job、恢复、租约、锁等待、用量 flush、术语迁移、导出发布、取消/超时事件带 `project_id`/`job_id`/`request_id` 关联；不记录书稿正文、prompt 内容或密钥（错误仅安全摘要与分类）。
- **指标**（在现有 `wenyi_tasks_total`、`wenyi_llm_retries_total`、`wenyi_task_cancel_drains_total`、`wenyi_queue_depth` 基础上扩展，不替换）：Job 各状态计数/时延、lease 过期/续租失败、恢复动作、锁等待与超时、usage flush 冲突/重放、导出取消/清理、术语迁移模式与差异计数、各存储后端错误分类、Web 事件循环延迟/连接池等待（若有负载能力）。
- **健康/就绪**：区分 liveness 与 readiness；DB/Redis/worker/存储不可用或迁移未完成时 readiness 非 200（改变现有 `/health` 恒 200 的行为，需与部署探针协调，TD-36）。
- **诊断**：Desktop 维持字段白名单与本地隐私安全诊断；新增字段走同一投影，不把原始异常/路径带入诊断包。
- **基准采集**：基准是独立脚本/报告的只读过程，不作为业务遥测上传；结果带环境、提交、夹具哈希与原始样本（见 [TESTING_AND_BENCHMARK_STRATEGY.md](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)）。

### 7.4 打包（`PROPOSED`）

| 产物 | 最小内容 | 可选内容 | 约束 |
| --- | --- | --- | --- |
| Core（`wenyi-core` 分发） | 领域模型、EPUB 引擎/适配器、术语域契约与客户端、Provider 契约与内置适配器、存储端口、纯能力注册表（组件 id/方向/缺失提示）；Rust `_epub_native` 的 EPUB/共享部分 | 由 extras（草案 `wenyi-core[pdf]` 等）/独立适配层提供的非 EPUB 格式、PDF/MinerU、BabelDOC 客户端、可选 Provider SDK；公开 SDK façade（`KEEP`，PD-03 前不拆包/不移模块路径） | Core 默认安装不应强制拉入可选专属依赖（`pypdf`/`latex2mathml`/`markdown-it` 等）与 BabelDOC（AGPL 永不入 Core）；`import wenyi_core`、`formats.documents`、`formats.assemble.writer` 不得急切加载 PDF/BabelDOC 模块（现状急切导入见 `formats/documents.py:30,35-36`、`formats/assemble/writer.py:32`、`formats/ingest/segmenter.py:18`）；CPU 构建必需的 native 核心继续安装即编译（或预构建 wheel，需单独设计） |
| CLI | Core + File 存储 + 本地术语 catalog + 可选 extras | 非 EPUB/PDF 扩展 | 本地同步；`uv run wenyi` / 单文件构建保持可用性；不得依赖 Web/Redis/PG；`--help`/能力与已安装组件一致；未安装 PDF extra 时 `mineru-epub`/PDF 命令给出可操作错误 |
| Desktop | sidecar（Core + Desktop SQLite 存储/术语 catalog + 内置 EPUB/Rust 端）+ Tauri host + 共享 UI | BabelDOC 插件（独立下载/进程）、非 EPUB/PDF 扩展（若用户保留）；通知/诊断/更新器等宿主能力（PD-10 决定） | 可选组件未安装时入口隐藏/禁用或给出安装提示而非崩溃/ImportError；更新/恢复仍走现有闸门与备份；sidecar 默认与完整档打包矩阵需实际验证；体积与启动时间纳入基准 |
| Web | `wenyi-backend` + `wenyi-api` + PG 适配 + 共享 UI 静态产物；Redis/Arq 按需要 | 可选格式/PDF 扩展 | Docker 只安装 Web 与共享运行依赖；不包含 Desktop 代码/凭据库/本地运行器标记；Web-only 路由（metrics/全局设置等）可按需挂载；无 token/空签名默认策略由 D-04 决定（安全基线见 ADR-S4-12/13）；`/capabilities` 从能力注册表派生 |
| SDK/第三方接口 | 公开 `wenyi_core` 名称与 `Engine`/`Project` 等；当前与 `wenyi-core` 同包；产品架构建议 `KEEP` 公开 façade、不拆独立包、不移模块路径 | — | 是否作为长期稳定对外契约/是否收缩由 PD-03（ADR-S4-07）用户决定；缺可选组件时是调用期能力错误（类型化）而非删符号；不因内部重构破坏已发布名称 |

> 打包/能力原则（`PROPOSED`）：引入**单一能力注册表**（组件 id 如 `format.pdf`/`format.docx`/`stage.review`/`export.anki`/`provider.gemini`，含方向、依赖、缺失时的安装/启用提示）；探测只查“模块可导入 + 内置静态注册表”，不联网、不读凭证；未安装/未启用时返回类型化错误（草案 `OptionalComponentUnavailable`，API 映射稳定错误码如 `optional_component_unavailable`）而不是 `ImportError`、空译文或半初始化状态；`/capabilities`（现 `routers/configuration.py:36-47` 静态常量）、CLI 帮助与 UI 选项从同一注册表派生；可选组件通过**安装单元/编译特性/显式装配**表达，不依赖运行时全局环境变量判定“当前是什么平台”；测试必须验证未安装可选 extras 时 Core/CLI/Desktop 的最小路径可用（见 [OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) §6–§8 与测试策略）。

---

## 8. 核心之外：可选组件与隔离边界（待用户决策）

> 本节只定义“若保留，如何与核心隔离”；**不表示已决定保留或删除**。用户尚未批准 PDF/BabelDOC/SDK/Web/非 EPUB/Review 默认值等的具体去留（见 [EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md) §7 的 PD-01…PD-10）；任何移除都需要单独授权与影响评估（见 [FEATURE_PRUNING_MATRIX.md](../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md)、[DEPENDENCY_REMOVAL_IMPACT.md](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md)、[OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md)）。隔离按“默认核心 → 能力契约/懒加载 → 可选 extras/阶段 → 决策后删除”的分阶段方式（I0–I5，见隔离文档 §10）；共享地基（`text/`、`models/`、`formats/markup/`、`i18n/`、`storage/` 端口、Provider 抽象、术语核心）永远留在核心。

| 组件 | 当前耦合（基线） | 目标隔离边界（`PROPOSED`） | 明确不在本阶段做的事 |
| --- | --- | --- | --- |
| PDF（MinerU 默认） | `formats/ingest/pdf_reader.py`、`mineru_api.py`、`mineru_epub.py` 在 core；`pypdf`、`latex2mathml`、`markdown-it` 为 core 必需依赖；`formats/documents.py:30,35-36`、`formats/assemble/writer.py:32`、`formats/ingest/segmenter.py:18` 导入时即加载 PDF/BabelDOC 模块；`rust/src/pdf/*`；`PipelineConfig` 含 `pdf_backend`/`babeldoc_*` 字段；`/capabilities` 为静态列表 | 作为可选 `FormatAdapter`/外部服务适配器（隔离文档 I2–I3）：先做能力注册表 + 懒加载 + 类型化不可用错误（不改默认依赖/不删功能），再把 PDF 专属依赖移入可选 extra（草案 `wenyi-core[pdf]`），`/capabilities` 由注册表派生（`available` 状态）；外部服务需显式凭据；旧 `pdf_backend` 等配置字段仍可解析，已保存 PDF 项目可列出/查看/已有译文导出，触发不可用组件时给可操作错误 | 不删除 PDF 路径、不改默认行为，除非用户明确批准（PD-01/ADR-S4-05）；不把 MinerU 云端处理伪装成本地；不在未解耦急切导入前移动依赖/模块路径 |
| BabelDOC bridge | `formats/pdf_bridge/*`（HTTP 客户端）、`pdf_babeldoc.py`、`pdf_writer.py`、Desktop `babeldoc_plugin.py`/`plugin_packages.py`（上游仓库拉取） | 保持独立 AGPL 进程/HTTP；客户端与插件生命周期可选安装/默认不导入（`pdf_bridge`/`pdf_babeldoc` 仅按需懒加载）；清单签名/固定可信版本/禁用自动 latest 属于安全加固（TD-05，D-09/PD-02 待定）；缓存布局统一按源哈希+页选择+版本（TD-16）；只经显式配置连接；未启用/不可达给出可操作错误，不伪造成功 | 不把 `babeldoc`/`pdf2zh` 代码或依赖引入主仓/Core；不在未获密钥管理批准前自建发布签名链条；不未经授权移除 BabelDOC 功能 |
| 非 EPUB 格式（DOCX/HTML/FB2/TXT/MD） | 与 EPUB 一起在 `formats/` 分发；`load_document`/`assemble` 用静态 if/elif；DOCX 位置感知媒体有限（TD-08）；空 target 回退不一致（TD-17） | EPUB 核心；其他格式作为可选 `FormatAdapter`，由能力注册表声明方向/依赖并懒加载；是否默认启用逐格式由 PD-06 决定（隔离文档建议默认保留为可选，先做契约不删）；DOCX 保真范围按 D-06 决定（可能仅文档化限制或另立 L 型改造）；HTML 兼容路径与共享 `markup/html` 在原生等价前不删除（C-01）；已保存项目仍可查看已有译文/导出 EPUB | 不因“EPUB 优先”直接删除这些能力；不移动模块路径/不拆共享层；`bs4`/`html5ever`/`markup/` 等共享地基保留；pypdf/BeautifulSoup 回退是正确性职责，不按 LOC 清理 |
| Review / Autofix | `pipeline/review/*`、`pipeline/autofix/*`、`review/*`、`steps/agents/review_*`；当前属于内置流程阶段，`review_autofix` 默认值见 `config.py`；已有运行产物可读 | 作为**可选质量阶段**保留（隔离文档 K6/C 模式）：通过显式配置/阶段表启用；未启用时不加载相关步骤/模板、不写 `reviews/` 产物；已有 Review 产物仍可只读列出/查看；默认是否开启由 PD-05 用户决定；影子状态/显式 Autofix 发布不变量不变 | 不删除 Review/Autofix 算法或已有产物读取能力；不擅自改默认开关；核心翻译/导出不反向依赖它们 |
| Anki 导出 | `glossary/anki.py`（标准库）；`routers/glossary.py:14` 顶部导入 | 懒加载导出器/能力位；若 PD-09 决定移除则经用户批准后处理；未启用时端点明确说明；术语其余接口不受影响 | 不因隔离误伤术语核心；不默认删除 |
| 富编辑工作区 / 独立 Review 工具 | `editing/*`（修订历史/发布/恢复）；原生 `Epub` 编辑原语随 EPUB 保留；历史 publication 增长（TD-19） | 富编辑工作区作为可选质量增强（ISOLATE/DEFER，不阻塞“翻译→导出”）；`Epub` 编辑原语保留；独立 Review 工具去留由 PD-09/后续用户决定 | 不删除编辑工作区或已有历史数据；不改发布/恢复不变量 |
| SDK / 第三方开发接口 | `wenyi_core.__init__` 公开名称、`Engine`、`Project`（SQLite）、`BookWorkflow`、公开 `steps`、`Model(call=…)`/`function` provider、`BookCustomization`、`docs/sdk`；内部 `pipeline` 通过公开名称使用 steps；共享 `steps/` 是内部必需 | 产品架构审计建议 `KEEP` 公开 façade、不拆独立包、不移动模块路径（PD-03 待用户决定）；先冻结并显式化支持面：区分内部必需的公开名称与第三方扩展承诺，停止新增第三方扩展点；缺可选组件时公开符号仍可导入、调用报类型化能力错误；是否收缩/移除个别导出由用户批准并先解耦内部依赖 | 不静默移除已发布公共名称；不把第三方扩展承诺扩散到新模块；不在本阶段改 SDK 文档承诺或模块路径 |
| 宿主附加能力（Desktop 通知/诊断/更新器、Web-only 路由、CLI 条件命令） | Desktop `apps/desktop/src/*`、`wenyi_desktop`、`wenyi_backend/routers/*`；CLI `commands/*`；`/capabilities` 静态 | 按 PD-04/PD-10 决定维护档；Desktop 更新器/通知/诊断可代码内可选或 Cargo feature；Web 独立部署包保持；CLI 命令按能力条件化（`--help` 与注册表一致）；`/capabilities` 与能力注册表同源 | 不改更新源/签名/发布渠道（D-03/PD-10 另批）；不删除 Desktop/CLI/Web 任意宿主（用户未决定） |
| CLI | `packages/cli/wenyi_cli` 是本地宿主，依赖 Core + File 存储；有 20 文件/约 1,906 行 | 保留为最小本地宿主/参考实现；如果 CLI 改用 SQLite 或共享 Job 生命周期，按 ADR-S4-02/04 分阶段；命令入口/输出兼容 | 不在本阶段删除 CLI 或改其默认用户体验 |
| Web（API+Worker+PG+Redis/Arq） | `apps/api` + `wenyi_backend` + `apps/web`；默认鉴权 fail-open/TD-01；Redis 队列仅在 Web | 保留为可选多进程宿主：D-04 决定安全基线（fail-closed/部署方式）；若用户最终不需要 Web，可整体退出而不影响 Core/CLI/Desktop；队列是可替换投递，JobStore 在 PG；Redis 不可用时行为需明确（不静默成功） | 不默认暴露到不可信网络；不在本阶段执行安全默认变更（需 D-04 批准）；不把 PG/Redis 引入 Desktop/CLI |
| Desktop | Tauri host + Python sidecar + SQLite；更新源默认仍指上游（TD-06）；setup/update 复杂 | 保留为主要个人宿主；核心之外仅保留 Tauri/更新/凭据/插件等宿主服务；可选格式/插件通过声明式装配；个人发布/更新源治理另行授权（D-03） | 不修改 `DEFAULT_UPDATE_REPO`、发布 workflow、签名密钥或 Leave fork network（均需单独授权、部分不可逆） |

---

## 9. 迁移与共存架构（`PROPOSED`）

**总策略**：expand（新增结构/端口/兼容入口）→ backfill（回填历史数据）→ shadow（兼容读写 + 新实现影子比对；术语域明确为“写 legacy + 幂等同步器”，不静默双写）→ cutover（按宿主切换读/写权威）→ contract（退出窗口后移除旧路径）。每一批只推进一个可独立回滚的步骤；不进行“大爆炸式”切换。

### 9.1 共存矩阵（目标）

| 变化领域 | 扩展期共存 | 切换条件 | 回退方式 | 旧路径退出条件 |
| --- | --- | --- | --- | --- |
| 用量账本协议（TD-03） | v2 提交协议与现有 `usage.json` schema v3 并存；`usage-pending.json` 兼容读；旧日志可被 v2 识别 | 故障注入下不双计/不丢账；File/SQLite/PG 契约通过；旧数据迁移读通过 | 关闭 v2 协调器开关，旧协调器继续用同一账本；保留 pending 日志原样 | 连续若干发布周期无旧协议数据/无回退；用户批准后移除旧协调路径 |
| 存储端口/能力拆分（ADR-S4-03） | 旧 `Storage` 外观继续存在（delegating），内部按新端口实现；`ReviewRunStore` 可注入新 artifact 端口；旧 File/SQLite/PG 适配器逐个迁移 | 每个端口的共享契约测试在三后端通过；不再有路径属性读取（非文件 fake 证明）；Web/Desktop/CLI 全流程 | 旧外观指向旧实现；新实现逐端口回退；数据格式不变（先不迁 schema） | `FILE_STORAGE_PATH_GAPS` 与兼容导入白名单清零且无调用方；独立授权清理 |
| Job 生命周期/lease（ADR-S4-02/13） | 旧状态字段（`projects.status`/`jobs.status`/`exports.status`）保留为兼容投影；新状态词表（`queued/leased/running/pausing/paused/cancelling/cancelled/completed/failed` 草案）与 lease 列/表只增、旧值映射（`done→completed`、`error→failed`、`interrupted→paused`+原因）；Web Arq 与 Desktop LocalRuntime 各自接适配器；Desktop catalog 升级 `user_version` 后旧应用会拒绝新库（`catalog.require_current`），必须先升级应用或保留旧版回滚包/备份 | 故障注入/并发/取消/恢复测试覆盖所有转移；两个宿主一致；旧 API 投影等值；升级时存在运行中任务/排队任务的恢复演练通过 | 关闭新 lease 判定，回退到旧 claim/CAS 路径（仍写旧状态字段）；新表/新列保留只读；回滚前对在途新租约做收敛与备份（Desktop catalog 不能直接被旧版打开） | 所有宿主迁移完成、恢复指标稳定、退出窗口结束；移除旧投影/字段需迁移计划 |
| 术语独立域（ADR-S4-09/10） | 旧每项目术语表（`glossary.db`/`state.sqlite3` 表/PG `glossary`/`term_conflicts`）在全程只读；`glossary.backend` 三态：`legacy`（现状）→ `shadow`（读 legacy、写 legacy，后台同步器幂等同步到 catalog + 影子比较，不做静默双写）→ `library`（新任务 pin 项目视图快照，legacy 冻结只读）；默认一项目一 legacy 库，`--consolidate` 合并库为显式可选项 | 影子窗口连续零未解释差异/无 `sync_gap`；术语数量/内容/冲突/顺序/渲染字节 100% 一致；任务 pin 可解析；反向导出工具 `export_project_views_to_legacy` 已实现并演练；用户批准 cutover | 设回 `glossary.backend=legacy`；cutover 后先用反向导出 `export_project_views_to_legacy` 把 catalog 变更写回 legacy 再切回（依赖 pin 快照）；catalog/新表保留不删；旧表全程未改写 | 稳定期结束且用户批准（迁移计划 Gate 4）；旧术语表转只读归档/清理；不能早期删除旧数据 |
| 格式适配器/可选组件隔离（ADR-S4-05/06/08） | I2 先引入能力注册表 + 懒加载（`formats.documents`/`writer`/`segmenter`/`routers/glossary` 去除急切导入 PDF/BabelDOC/Anki），**不移动依赖、不删功能**；I3 按 PD 决策把 PDF 专属依赖移入 extras（草案 `wenyi-core[pdf]`）；I4 可选阶段/宿主（Review/Autofix、Anki、Web、Desktop 更新器等）按能力条件化；默认档与完整档并存 | EPUB 最小核心（无 extras）可安装/运行；`import wenyi_core`/`formats.documents`/`writer` 不加载 `pypdf`/`mineru_*`/`pdf_bridge`；`/capabilities` 与真实可用组件一致；现有格式输出字节不变（或差异经批准）；包安装矩阵测试通过 | 回退能力注册表/懒加载/打包清单 PR（原导入路径恢复、功能不变）；重新打包依赖；不改写用户数据、不移动模块路径 | 用户确认去留并完成弃用说明/迁移；未获批准前不进入 I5（删除/归档）；不新增架构测试豁免 |
| 前端协议（ADR-S4-12） | 同一端点可加字段；新事件 envelope/游标与旧字段并存；旧客户端继续工作；schema 快照新增而不删除 | 新旧客户端 E2E/契约测试通过；Desktop 隐藏控制路由 schema-only 生成；运行时校验器对已知契约不误报 | 协议版本开关回旧 envelope/查询失效逻辑；后端保留旧字段/接口 | 旧协议使用窗口结束（应用同版本发布仍保留一个版本兼容期）；移除旧字段需显式变更 |
| 打包分层（ADR-S4-05/06/07/08） | 现有 monorepo 包布局保留；可选依赖从强制安装改为 extras/独立包；核心模块通过可选注册发现扩展（不依赖运行期扫描任意第三方） | Core/CLI/Desktop/Web 各自的最小安装/构建 smoke 通过；AGPL 扫描/依赖清单通过；打包体积/启动时间达基线可接受 | 恢复依赖到核心安装集合（构建配置回退）；可选组件仍可走旧入口 | 用户确认裁剪/保留策略且稳定期结束；构建/发布/文档全部同步 |

### 9.2 迁移守卫（对所有变化适用）

1. **只增不改**：schema 变更只增列/表/索引、放宽约束、新增迁移版本；不重命名/删除既有列直到退出窗口结束；不修改已发布的迁移脚本（与现状 `apps/api/wenyi_api/db/migrations.py` 迁移纪律一致，`VERIFIED` 规则）。
2. **版本化身份**：缓存/artifact/协议/备份格式带显式版本；新版本写入新键或带版本字段，旧读路径至少保留一个退出窗口；无法兼容时必须明确拒绝并给出迁移/重建说明，不能静默误用旧数据。
3. **双写不是默认永久态**：每处双写有明确主写方、退出条件与清理任务，避免长期分叉；差异监控/告警在迁移模式中启用。
4. **可观测即验收**：迁移相关差异计数、回退次数、旧路径命中率必须可查询；验收以实际运行证据为准（测试证据见测试策略文档）。
5. **回退不是隐藏风险**：备份/导出/回滚步骤在实施前演练并记录；回滚不会删除新数据，最多使其不再被读写（详见 [RISK_AND_ROLLBACK_PLAN.md](../../planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)）。
6. **与产品决策解耦**：需要用户决定的项（PDF/BabelDOC/SDK/Web/非 EPUB 保留、D-01…D-12、术语共享语义等）未获批前只做不依赖其结论的兼容性准备，不进入 contract/删除阶段；所有此类问题集中在第 11 节与 [ARCHITECTURE_DECISION_RECORDS.md](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)。

### 9.3 批次与依赖（概览）

批次顺序与前置依赖以 [REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md) 为准（B0 基础保障 → B1 翻译链路可靠性 → B2 数据库与数据访问 → B3 任务调度与 Provider → B4 术语库独立化 → B5 EPUB 功能裁剪 → B6 前端与交互 → B7 架构整合与清理）；翻译核心整书重写只作为“门禁触发”的独立程序，不混入普通批次。任何批次状态均为 `planned / not started`，执行前需单独授权。

---

## 10. 实施引导（给后续 Agent 的约束）

- 修改前先读受影响契约对应的知识文档与目标文件；以本文件第 3–6 节作为边界检查清单；若实现需要偏离上述端口/所有权/依赖方向，先回写 ADR 并等用户批准，不在代码中悄悄绕开。
- 一次只推进一个批次子项；保持边界测试通过并只收紧豁免（`PIPELINE_FORMAT_IMPORTS`、`FILE_STORAGE_PATH_GAPS`、`AGENT_PIPELINE_EXEMPTIONS` 等豁免只能减少，不能为过测试新增；需要新增时先停下说明原因）。
- 不改变 prompt 可见字节、路由/缓存指纹、公开数据模型字段语义，除非该项获批且带版本化/兼容测试；任何 `INFERRED` 结论先以最小复现/契约测试确认再改业务代码。
- 编写/运行测试遵循 `TESTING_AND_BENCHMARK_STRATEGY.md`：临时数据、FakeClient/fake server、隔离 PG/Redis、哨兵密钥、无真实书籍/真实付费调用；未运行的测试/基准如实标注。
- 不执行未经授权的 Git 写操作、GitHub 设置/Leave fork network、删除用户数据/备份、外部发布/签名配置；不修改业务代码/配置/依赖除非任务明确进入某批次并获批准。

---

## 11. 未决产品与架构问题（等待用户批准；均不阻塞 B0 的规划性准备）

> 编号对应：产品架构审计 [EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md) §7 使用 PD-01…PD-10。对应关系：PD-01↔Q-P1，PD-02↔Q-P2，PD-06↔Q-P3/Q-P8，PD-04↔Q-P4，PD-03↔Q-P5，PD-07↔Q-P6，PD-05↔Q-P11，PD-08↔Q-P12，PD-09↔Q-P13，PD-10↔Q-P14；Q-P7（CLI/File 是否迁 SQLite）与 Q-P9（整书重写门禁）为本文件补充。两组编号都只是待用户决策的标签，不表示已批准任何选项。

| 编号 | 问题 | 影响范围 | 当前状态 |
| --- | --- | --- | --- |
| Q-P1（PD-01） | PDF/MinerU 是否保留？若保留，默认启用还是显式可选（extras/独立包）？ | ADR-S4-05、B5、打包/依赖/文档 | 待用户决定；不得先删功能；隔离文档暂定“保留并隔离为可选，不改 manifest” |
| Q-P2（PD-02） | BabelDOC 是否继续作为可选外部组件支持？是否允许自动跟随外部 latest（涉及签名/固定版本策略）？ | ADR-S4-06、B5、安全/供应链（D-09） | 待用户决定；清单无签名为现状风险 |
| Q-P3（PD-06） | 非 EPUB 格式（DOCX/HTML/FB2/TXT/MD）保留范围？DOCX 保真是否仅文档化限制还是立项改造（D-06）？ | ADR-S4-08、B5、格式测试 | 待用户决定；删除须单独授权；默认全部保留为可选、不动共享层 |
| Q-P4（PD-04） | Web 宿主是否长期保留？若保留，鉴权/签名是否默认 fail-closed（D-04）？Redis/Arq 是否继续作为默认部署组件？ | ADR-S4-04/12/13、B1/B3/B6、安全 | 待用户决定；Web 当前默认暴露风险（TD-01）；不得默认删除 Web 或 Desktop |
| Q-P5（PD-03） | SDK/第三方开发接口保留到什么程度？是否允许 `Project` SQLite/第三方 `Model(call)`/公开 steps 继续作为对外承诺？公开 SDK 是否作为长期稳定契约？ | ADR-S4-07、B5、文档/公共 API | 待用户决定；内部 `pipeline` 依赖公开名称，不能直接删除；产品架构审计建议 `KEEP` 公开 façade、不拆包 |
| Q-P6（PD-07） | 术语库共享语义：库是否按语言对拆分？项目是否可绑定多个库、是否允许项目本地覆盖条目（`replace/suppress/add`）？跨库冲突的默认优先级/裁定规则？标题是否继续自动写入术语库？ | ADR-S4-09/10、B4/B6、GLOSSARY_* 文档 | 待用户确认；推荐方案 B + M:N + 显式绑定；迁移默认“一项目一 legacy 库、保序”，合并库为显式可选 |
| Q-P7 | CLI 是否从 File 运行目录迁移到 SQLite（以统一本地高频状态）？File 后端是否长期保留为无状态/轻量模式？ | ADR-S4-04、B2、CLI/备份/文档 | 待用户确认；默认“现在不换引擎”；调度重设计暂建议 File/CLI 不强制 job 表 |
| Q-P8（含 D-05/D-06） | 空/空白 target 导出语义（D-05）与 DOCX 保真范围（D-06）是否改变现有导出输出？ | ADR-S4-08、格式测试、B5；D-05 同时影响各格式 writer 的统一谓词 | 待用户确认；改变会牵动现有项目导出；决定前只锁定现状测试、不改输出 |
| Q-P9 | 翻译核心是否维持“Route B 有界重构”，还是未来进入受门禁的整书重写程序？ | ADR-S4-01、B7/Gated Program、[TRANSLATION_REWRITE_FEASIBILITY.md](../../planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md) | 推荐先 Route B；重写仅为 `CONDITIONAL` 程序，需 G0–G4 前置门与用户批准 |
| Q-P10 | 独立治理事项（本地 remote 解耦、GitHub Leave fork network、更新源/发布/签名归属、`docs/engineering` 去留，对应 D-01/D-02/D-03/D-11/D-12） | 风险计划“外部/不可逆排除项”；不进入技术批次自动执行 | 待用户逐项授权；不可逆操作绝不静默执行 |
| Q-P11（PD-05） | Review/Autofix 默认是否开启？是否作为可条件化的可选质量阶段（保留算法与产物读取）？ | 隔离文档 K6、ADR-S4-08 相关、B5/B6、配置默认与测试基线 | 待用户决定；暂保持现状默认但列为可选隔离对象，不擅自改默认值或删功能 |
| Q-P12（PD-08） | Provider 适配器集合（OpenAI/DeepSeek/Gemini/OpenRouter/OpenCode Go/OpenAI-compatible/Ollama/vLLM/OrcaRouter/Fake/Function）中哪些必须默认支持、哪些可移为可选 extra？ | ADR-S4-11、B3/B5、凭证配置面与 `google-genai`/`openai` 依赖 | 待用户决定；默认全部保留，仅规划可选安装/懒加载；`function` provider 与 SDK 决定联动 |
| Q-P13（PD-09） | 独立 Review 工具与 Anki 导出是否属于个人版长期功能？ | 隔离文档 F-11/F-08、B5/B6 | 待用户决定；暂保留为可选、懒加载，不删除 |
| Q-P14（PD-10） | 发布与更新渠道（个人 GitHub Releases+自签 updater / 仅手动安装 / 不做自动更新）；Desktop 更新器/通知/诊断是否随主界面保留 | B5/B7、D-03、ADR-S4-06/12、安全与供应链 | 待用户决定；先只做安全加固，不改渠道或默认更新源 |

---

## 12. 关联文档

- 决策记录（规划）：[ARCHITECTURE_DECISION_RECORDS.md](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)（ADR-S4-01…14）
- 批次路线（规划）：[REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)
- 风险与回滚（规划）：[RISK_AND_ROLLBACK_PLAN.md](../../planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)
- 测试与基准（规划）：[TESTING_AND_BENCHMARK_STRATEGY.md](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)
- Stage 4 规划、审计与报告（全部已落盘并用于一致性对齐）：[MASTER_REFACTORING_PLAN.md](../../planning/refactoring/MASTER_REFACTORING_PLAN.md)、[TASK_SCHEDULING_REDESIGN.md](../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md)、[PROVIDER_LAYER_REDESIGN.md](../../planning/refactoring/PROVIDER_LAYER_REDESIGN.md)、[TRANSLATION_REWRITE_FEASIBILITY.md](../../planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md)、[TRANSLATION_CORE_RELIABILITY_AUDIT.md](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)、[REQUEST_RESPONSE_LIFECYCLE_AUDIT.md](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)、[DATABASE_BLOCKING_AND_ACCESS_AUDIT.md](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)、[EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md)、[FEATURE_PRUNING_MATRIX.md](../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md)、[DEPENDENCY_REMOVAL_IMPACT.md](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md)、[OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md)、[GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)、[GLOSSARY_TARGET_ARCHITECTURE.md](../../planning/glossary/GLOSSARY_TARGET_ARCHITECTURE.md)、[GLOSSARY_DATA_MODEL.md](../../planning/glossary/GLOSSARY_DATA_MODEL.md)、[GLOSSARY_PROJECT_RELATIONSHIP.md](../../planning/glossary/GLOSSARY_PROJECT_RELATIONSHIP.md)、[GLOSSARY_MIGRATION_PLAN.md](../../planning/glossary/GLOSSARY_MIGRATION_PLAN.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN.md](../../planning/glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md)、[STAGE4_EXECUTIVE_SUMMARY.md](../../reports/stage4/STAGE4_EXECUTIVE_SUMMARY.md)、[TECHNICAL_DECISIONS.md](../../reports/stage4/TECHNICAL_DECISIONS.md)、[IMPLEMENTATION_ROADMAP.md](../../reports/stage4/IMPLEMENTATION_ROADMAP.md)、[UNRESOLVED_QUESTIONS.md](../../reports/stage4/UNRESOLVED_QUESTIONS.md)、[VALIDATION_REPORT.md](../../reports/stage4/VALIDATION_REPORT.md)、[DOCUMENTATION_INDEX.md](../../reports/stage4/DOCUMENTATION_INDEX.md)
- Stage 3 基线证据：[STAGE3_EXECUTIVE_SUMMARY.md](../../reports/stage3/STAGE3_EXECUTIVE_SUMMARY.md)、[PROJECT_OVERVIEW.md](PROJECT_OVERVIEW.md)、[MODULE_MAP.md](MODULE_MAP.md)、[DEPENDENCY_GRAPH.md](DEPENDENCY_GRAPH.md)、[ER_DIAGRAM.md](../data-model/ER_DIAGRAM.md)、[DATA_MODEL.md](../data-model/DATA_MODEL.md)、[STATE_MACHINE.md](../data-model/STATE_MACHINE.md)、[TASK_SCHEDULING.md](../components/TASK_SCHEDULING.md)、[TERMINOLOGY_SYSTEM.md](../translation/TERMINOLOGY_SYSTEM.md)、[PROVIDER_LAYER.md](../providers/PROVIDER_LAYER.md)、[FRONTEND_ARCHITECTURE.md](../frontend/FRONTEND_ARCHITECTURE.md)、[STABILITY_REVIEW.md](../../audit/STABILITY_REVIEW.md)、[COUPLING_ANALYSIS.md](../../audit/dependency-analysis/COUPLING_ANALYSIS.md)、[SECURITY_REVIEW.md](../../audit/security/SECURITY_REVIEW.md)、[REMOVAL_PROPOSALS.md](../../planning/removal-proposals/REMOVAL_PROPOSALS.md)、[DECISIONS_AND_OPEN_QUESTIONS.md](../../planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md)

---

## 13. 事实 / 推断 / 未知 / 冲突（本文件）

- **事实（`VERIFIED`，静态）**：当前模块/入口/常量与源码引用均来自基线源码读取与 Stage 3 知识库复核（例如 `orchestrator.py:232` 的 `run_steps`、`runtime_usage.py:31-74` 的协调器、`storage/protocol.py:37-47` 的路径属性、`glossary_extractor.py:118` 的默认空列表、`local_runtime.py:242-263` 的无上限 `create_task`、`rust/src/epub/workers.rs:7-10` 的全局 `ADMISSION`）；Stage 3 测试数量/覆盖结论均为静态计数，本阶段未运行。
- **推断（`INFERRED`）**：目标架构带来的可靠性/可维护性/性能收益、迁移风险、可选组件隔离成本与各不变量在运行期的可达性；均需在对应批次以测试/基准/迁移演练验证。
- **未知（`UNKNOWN`）**：真实模型/服务行为、真实 PG/Redis/Arq 并发与恢复、真实打包 WebView/更新链路、真实用户数据规模与术语共享需求、各 Provider 的推理 token/用量语义、上游插件/发布现状。
- **冲突/需产品决策（`CONFLICTING` / 未决）**：空 target 导出语义（TD-17/D-05）、DOCX 保真范围（TD-08/D-06）、Web 鉴权默认（TD-01/D-04）、macOS 最低版本（TD-33/D-07）、凭据 reveal UX（TD-27/D-08）、插件信任（TD-05/D-09）、SDK/PDF/BabelDOC/非 EPUB/Web/Review 默认值/Provider 集合/Anki/发布渠道去留（Q-P1…Q-P14，对应 PD-01…PD-10）、术语共享与覆盖语义（Q-P6）、整书重写门禁（Q-P9）；本文件不替用户决定。
