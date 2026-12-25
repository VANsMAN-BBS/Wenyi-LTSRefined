# 翻译核心改写可行性评估（Translation Rewrite Feasibility）

> 状态：Stage 4 可行性评估（仅规划；本阶段未修改业务代码/配置/依赖/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有重构/架构选项均为 `PROPOSED`（未获批准）

## 1. 评估对象与决策问题

- **翻译核心**指：`packages/core/wenyi_core/` 中从输入到导出的执行主体——`pipeline/`（prepare/run/translate/review/autofix/finalize/customization/workflow）、`steps/` 与 `steps/agents/`、`i18n/`（策略、模板、语言数据）、`llm/`、`review/`、`editing/`、`glossary/`、`storage/`（协议与三实现）、`formats/`（ingest/assemble/markup/pdf_bridge）与 Rust `_epub_native`；以及外壳 `packages/backend/wenyi_backend/`（HTTP 契约、应用服务、execution/runner/process/exporting/workers）、`apps/api/wenyi_api/`、`apps/desktop/backend/wenyi_desktop/`、`packages/cli/wenyi_cli/`。前端/平台 UI 不重写，但接口契约（`packages/shared-schema` 与手写 `api/client.ts`）属于迁移约束。
- **决策问题**：面对已确认的结构性问题（见 §2），应选择 **A 现有架构上增量修复/重构**、**B 保留成熟组件、替换/改造结构性问题模块（编排/调度/事务边界/用量账本/选定适配器），保持公开模型/格式/提示词**，还是 **C 彻底重写翻译核心**？
- **证据基础**：Stage 3 知识库 + 本轮源码复核；本阶段未运行测试/基准，所有成本/风险/收益均为 `INFERRED`，所有路线均为 `PROPOSED`。相关审计：[TRANSLATION_CORE_RELIABILITY_AUDIT](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)、[REQUEST_RESPONSE_LIFECYCLE_AUDIT](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)、[DATABASE_BLOCKING_AND_ACCESS_AUDIT](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)、[STABILITY_REVIEW](../../audit/STABILITY_REVIEW.md)、[COUPLING_ANALYSIS](../../audit/dependency-analysis/COUPLING_ANALYSIS.md)、[MAINTAINABILITY_REVIEW](../../audit/MAINTAINABILITY_REVIEW.md)、[PERFORMANCE_REVIEW](../../audit/performance/PERFORMANCE_REVIEW.md)。

## 2. 为什么不能“维持现状”：结构性问题与证据

| 编号 | 结构性问题 | 证据（相对路径·符号·约行） | 置信 | 影响范围 |
| --- | --- | --- | --- | --- |
| X-01 | 编排与事务边界分散：锁由宿主/Orchestrator/服务多层各自获取；`run_steps` 跨步释放重取锁 | `packages/core/wenyi_core/pipeline/orchestrator.py:run_steps` 267-281；`execution/runner.py:execute` 191；`pipeline/translate/translation.py:266-314`；`pipeline/autofix/autofix_publish.py:46-88` | VERIFIED 代码 | 数据覆盖（条件性）、并发审校/编辑、恢复 |
| X-02 | 用量账本基于内存 tracker + 内存 checkpoint + 两阶段日志；共享 client/崩溃窗口有重复/丢失风险 | `pipeline/run/runtime_usage.py:UsageCoordinator.flush` 31-81；`llm/usage.py:UsageTracker`；`pipeline/run/runtime.py` 53-55；`storage_pg.py:prepare_usage_commit/recover_usage` 692-722 | VERIFIED 机制 / 可达性 INFERRED | 计费可信度、预算停止、审计 |
| X-03 | 调度/恢复语义分散在 Web Arq、Desktop LocalRuntime、File 同步执行三套代码；无租约/心跳；Desktop 无 workflow 并发上限 | `workers/recovery.py` 25-93；`local_runtime.py` 199-572；`workers/__init__.py` 81-105；`state` 字符串散落（`STATE_MACHINE.md`） | VERIFIED 代码 | 长尾恢复、资源峰值、取消语义、跨端一致性 |
| X-04 | Provider 契约过薄（`_request -> str`），完整性/usage/reasoning/错误分类/重试在通用层与 adapter 间分叉；prompt 注入与 JSON 严格度不一致 | `llm/transport.py:48-139`；`_openai_compatible.py:31-66,200-274`；`providers/openai_compatible.py:115-179`；`llm/json_parser.py:23-34,91-120`；`steps/agents/base.py:118` | VERIFIED 代码 | 成本对账、截断/空响应、错误处理一致性、缓存身份 |
| X-05 | 检查点/缓存身份靠手拼内容哈希与硬编码版本号；任务级“完成事件”与真实完成可能脱节（如术语抽取） | `steps/agents/glossary_extractor.py:118`；`steps/agents/base.py:26-45,162-179`；`pipeline/translate/translation.py:549-583`；`review/run_store.py:407-441`；`precision.py:147-211`（Stage 3 列多处硬编码） | VERIFIED 机制 | 续跑正确性、审校/术语一致性、旧缓存兼容 |
| X-06 | 三种存储实现语义漂移（File 无回滚、SQLite 专属时间戳/quick_check、PG 锁语义、Web/Desktop 业务规则重复） | `storage/run_store.py:216-245`；`storage/sqlite.py:174-316,377-399,887-950`；`storage_pg.py:98-160`；`apps/api/wenyi_api/adapters.py` vs `local_backend.py`（COUPLING_ANALYSIS §5） | VERIFIED 代码 | 维护成本、跨端 bug、迁移/恢复 |
| X-07 | 模块规模与混合职责：`TranslationService`、`ReviewChunkService`/`review_rounds`、`ReviewRunStore`、`SqliteStorage`、`PostgresStorage`、`LocalBackend` 等千行级且多职责；`formats` 依赖 `i18n.policy`，`pipeline` 仍保留 formats 导入白名单，`editing` 反向函数内导入 `pipeline` | `COUPLING_ANALYSIS.md` §4-§6；`editing/book.py:34-40`；`storage/protocol.py` 路径属性（Stage 3 复核） | VERIFIED（规模/依赖） | 改动风险、测试前置成本 |
| X-08 | 测试资产丰富但关键路径缺运行验证/基准：静态约 3,049 个 `def test_*`、326 个 Python 测试文件，但 PG/Redis 集成默认跳过、无真实打包 WebView CI、无跨语言升级备份 roundtrip、无性能基线 | Stage 3 `SOURCE_COVERAGE.md` §2、`STABILITY_REVIEW.md` §8、`INVESTIGATION_GAPS.md` | VERIFIED（静态盘点） | 任何路线的回归/验收难度 |

> 说明：这些问题并非全部需要“重写”才能解决；X-01/X-02/X-03/X-04 是模块级契约与实现问题，X-05/X-06/X-07 是渐进式重构（拆模块、统一端口）问题。是否走 C 取决于“保留部分的长期成本”与“重写期间的兼容成本”比较，而不是代码行数或审美。

### 2.1 任何路线都必须先回答的兼容面（证据基线）

| 兼容面 | 现状锚点（相对路径·符号·约行） | 为什么影响路线选择 | 置信 |
| --- | --- | --- | --- |
| 提示词与策略身份 | `i18n/data/tasks/*.txt`、`i18n/policy/resolver.py:resolve_policy`、`i18n/policy/models.py:task_fingerprint`；`AGENTS.md` 要求“内置流程已发出的请求内容属于缓存身份，须逐字节一致” | 改写核心若改变渲染/模型消息，所有付费缓存与已发布质量结论失效 | VERIFIED（约束）/ 影响 INFERRED |
| `target is None` vs `""` 不变量 | `models/document.py`；`pipeline/translate/translation_batch.py:resume_batches` 约 96-117；`pipeline/translate/translation.py:306-314`；导出侧待定（TD-17） | 任何新检查点/导出/恢复模型必须保留空译文语义，否则已完成工作被重译或静默回退 | VERIFIED（部分 CONFLICTING） |
| 缓存/检查点身份 | `pipeline/prepare/book_understanding.py:42-50,162-166`、`pipeline/translate/precision.py:147-211`、`pipeline/review/review_workflow.py:62-94`、`glossary/rendering.py:29`、`review/evidence.py:251`（Stage 3 复核） | 内容哈希手拼、硬编码版本（`_DIGEST_VERSION=2`、`_SYNOPSIS_VERSION=3`、精度 `_VERSION=3` 等）；重写要么兼容旧格式，要么让用户缓存全部失效 | VERIFIED（机制）/ 影响 INFERRED |
| 持久状态布局 | File：`manifest.json`/`chapters/ch*.json`/`events.jsonl`/`usage.json`/`glossary.db`/`reviews/**`/`precision/**`/`workspaces/**`（`storage/run_store.py`、`DATA_MODEL.md`）；SQLite：`state.sqlite3`+`catalog.sqlite3`；PG：`db/schema.sql` v3 | 这些就是现有用户项目；迁移成本/可回滚性主要由它们决定，而非 Python 代码量 | VERIFIED |
| 恢复/发布协议 | `storage/chapter_publication.py:ChapterPublication.commit/read/materialize`（47-177）；`storage/workspace.py:WorkspaceStorage.publish/recover`；`pipeline/autofix/autofix_publish.py:apply`（23-133）；`pipeline/run/runtime_usage.py:flush`（46-81） | 重写必须重新实现或兼容“先日志后写入、按 before/after 校验重放”的每一类持久协议，否则崩溃/续跑回归 | VERIFIED（代码） |
| Provider 路由与指纹 | `llm/routing.py:resolve_model` 79-135、`inference_snapshot` 174-185；`llm/router.py:_complete` 163-292 | 指纹参与分析/摘要/精度/审校/自动修复的缓存身份；换 Provider 抽象必须保持默认输入不变 | VERIFIED |
| 原生格式内核 | `packages/core/rust/src`（36 文件，Stage 3 静态约 1.3 万行，覆盖 EPUB/DOCX/PDF/HTML）与 Python `formats/` 的互操作 | 完全重写等于重做格式保真（EPUB 注释/锚点、DOCX 样式/媒体、PDF 版面），是 C 路线最大隐性成本 | VERIFIED（规模）/ 质量回归 UNKNOWN |
| 外部契约 | HTTP 路由/DTO（`packages/backend/wenyi_backend/routers/*`、`schemas.py`）、`packages/shared-schema` 生成类型与手写 `api/client.ts`、CLI 命令、WebView/Desktop IPC 与更新备份格式 | 前后端/CLI/Desktop 同步改造是重写的主要扩散面；保留契约才能让旧前端/旧脚本继续工作 | VERIFIED |

## 3. 三条路线逐项评估（PROPOSED）

### 3.1 路线 A：现有架构上增量修复/重构

- **范围**：不改变现有分层/入口；按 Stage 3 路线图 B0–B8 逐项修复（测试基线、安全默认、TD-02、TD-03、TD-04、TD-07、TD-10、TD-13、TD-14、TD-24/25、TD-12/18 等）。保留所有现有 `Orchestrator`、`UsageCoordinator`、`runner`、`LocalRuntime`、provider adapter 结构，仅在原文件内修补。
- **能解决哪些问题**：可解决大部分**局部、可枚举**的缺陷：术语检查点（X-05 部分）、账本共享 tracker 复现后的特定补丁（X-02 部分，若只修共享锁）、Desktop 并发上限（X-03 部分）、导出取消/清理（X-03 部分）、PG 跨实例重入、Web 删除墓碑、JSON/缓存版本常量（TD-24/25）等。Stage 3 的 B1–B8 大多数卡片属于此类。
- **无法解决/仅缓解**：X-01 的锁边界结构（`run_steps` 双锁、整章回写与并发编辑）只能逐点补；X-02 的账本模型（内存增量 + checkpoint）若不做协议升级仍依赖脆弱假设；X-03 三套调度仍各自演化（状态/恢复/取消规则继续漂移）；X-04 的薄接口与重复错误/重试表仍在；X-07 的千行混合职责与路径属性泄漏继续扩大改动成本。
- **可复用模块**：全部现有模块（无需迁移）。
- **需要替换/改造的模块**：无结构性替换；可选把少量纯逻辑抽出（如 usage journal 校验、segment history 分类）但不改接口。
- **数据迁移成本**：低；新增列/字段多为可空或常量常量变更；旧缓存可能因指纹变化失效（TD-25 需版本策略）。
- **开发/维护成本**：短期最低；**长期最高**：每次新增 workflow 状态/存储/Provider 都要在 3+ 处同步，修复面持续增长（X-03/X-04/X-06）。
- **用户数据影响**：最小；逐项可控；但每次补丁都可能触碰共享语义（例如 File 与 SQLite 的 state_lock 含义）。
- **测试/回归难度**：单点测试容易；跨端/跨后端契约仍需大量矩阵（Coordination/账本/锁），且无基准时难以判断收益。
- **旧版本如何保持可用**：天然兼容（不改变入口/格式）。
- **技术风险**：低到中（局部回归）；但**战略风险**高：问题随补丁增长而累积，可能形成第四套“特殊路径”。
- **回滚**：逐 PR 回滚容易。

### 3.2 路线 B：保留成熟组件，替换/改造结构性问题模块（推荐）

- **范围（边界提案）**：
  - **保留不动（语义与字节）**：`models/`（Document/Chapter/Segment/GlossaryTerm）、`text/`（Unit/RichText/tokens/alignment/editor）、`i18n/`（模板、语言/策略数据、引用实现 `resolve_policy` 与指纹语义）、`steps/agents/` 的提示词与协议（作为黄金字节处理）、`formats/` 的读写与回填（含 Rust，仅做必要边界改造）、`glossary/` schema 与匹配/渲染、`review/` 的模型/证据/会话语义、`editing/` 的快照/发布语义（把内部依赖 `pipeline` 的 `locate_input_run`/`_private_runner` 抽成端口）、`precision` 的检查点格式与版本。
  - **替换/改造（结构性问题模块）**：① **调度与作业生命周期**（[TASK_SCHEDULING_REDESIGN](TASK_SCHEDULING_REDESIGN.md)）：统一 Job 状态机、租约/心跳、取消意图、恢复器、Desktop 配额与有界队列，复用现有 Arq/LocalRuntime/子进程隔离与 `runner` 外壳；② **用量账本**（ADR-S4-01/13）：`UsageCoordinator` 由“内存增量 + checkpoint + 两阶段日志”改为“`call_id` 幂等 outbox/水位线”账本，保留 `usage.json` v3 可读；③ **Provider 内层契约**（[PROVIDER_LAYER_REDESIGN](PROVIDER_LAYER_REDESIGN.md)，ADR-S4-11）：`SingleAttemptTransport`、`ErrorClassifier`、`WireTransform`、`AttemptRecord`，保持 `fingerprint` 输入与 wire 字节不变，旧 adapter 以兼容壳过渡；④ **编排/事务边界**：`Orchestrator.run_steps` 改为单锁贯穿；明确“翻译保存 → 术语 → 账本 → 作业进度”的顺序与幂等键；把 review/autofix 的整章回写改为带 revision/CAS 的章内写入或锁定写；⑤ **存储端口**：`Storage` 协议按能力拆分、ReviewRunStore 去路径化以支持纯 Storage 访问（TD-12），先做适配层不动上层；⑥ **模块拆分**：`TranslationService`（规划/执行/提交/术语抽取协作者）、`ReviewServiceImpl`（chunk/round/fixer 协作者）与 `LocalBackend`（project/job/export/settings 协作者）按“可独立测试的纯函数 + 端口”拆；⑦ **selected adapters**：generic `openai-compatible` 的 JSON 协商并入统一 executor；`Connectivity` 走只读预算策略。
  - **明确不碰**：提示词文本、翻译算法（三稿综合/润色/审校协议）、输出格式保真规则、术语库/项目文件布局（除非 ADR 单独批准），以及用户可见的 API/CLI 参数。

```mermaid
flowchart LR
    subgraph KEEP["保留（稳定内核）"]
        M["models/ text/ i18n/"]
        AG["steps/agents 提示词与协议"]
        FMT["formats/ + Rust _epub_native"]
        GL["glossary/ review/ 模型与数据"]
        CHK["章节/术语/精度/审阅检查点与格式"]
    end
    subgraph REWORK["替换/改造（结构性问题模块）"]
        SCH["Job 状态机/租约/取消/配额<br/>(TASK_SCHEDULING_REDESIGN)"]
        LED["用量账本 outbox<br/>(ADR-S4-01/13)"]
        PRV["Provider 传输契约<br/>(PROVIDER_LAYER_REDESIGN / ADR-S4-11)"]
        ORC["Orchestrator 单锁与提交顺序<br/>(ADR-S4-01)"]
        STO["Storage 能力端口<br/>(ADR-S4-03)"]
    end
    subgraph HOST["外壳（保留并接新内核）"]
        ARQ["Arq worker"]
        LR["Desktop LocalRuntime"]
        CLI["CLI 同步路径"]
        API["Backend HTTP/执行"]
    end
    HOST --> SCH --> ORC
    ORC --> AG --> PRV
    ORC --> CHK
    ORC --> GL
    ORC --> FMT
    ORC --> LED
    CHK --> STO
    LED --> STO
    ORC --> STO
```

- **能解决哪些问题**：X-01（单锁 + 明确提交顺序 + CAS 写入）、X-02（幂等账本与请求级记录）、X-03（统一作业生命周期/租约/取消/Desktop 配额）、X-04（厚契约与单一错误/重试来源）、X-05（术语检查点失败语义与缓存版本策略）、X-06（逐步统一存储端口；三后端契约矩阵）、X-07（按协作者拆分，测试前置成本降低）；X-08 通过“先测试/基准再替换”的 gate 一并改善。
- **可复用模块**：`text/`、`models/`、`i18n/`（策略与模板资源作为缓存身份源头）、`glossary/`、`formats/`（含 Rust 原生）与全部现有测试资产（静态约 3,049 个 Python 测试函数、146 个前端测试/E2E 文件）作为回归网；`steps/agents` 的协议与提示词字节作为 golden；三套存储后端作为可替换适配器而非重写对象。
- **需要替换/改造的模块**：上列 ①–⑥；其中 `UsageCoordinator`、`RoutedLLMClient` 内部实现、`run_steps`、`LocalRuntime` 调度、`review`/`autofix` 的写入 API、`Storage` 端口可能与旧接口并存一段时间（双实现/兼容壳）。
- **数据迁移成本**：中低。用户数据格式（项目目录/`state.sqlite3`/PG 表/工作区/精度/审阅目录）保持可读；新增字段以可空/JSON 扩展与版本增量实现；账本从 v3 读取并双写/迁移；缓存身份默认不变（未改动 prompt/模型/策略指纹），只有明确改变语义的 Provider 版本才考虑缓存版本升级。复杂点在“旧应用读新库”的回退窗口（Desktop catalog `user_version`、PG 新列）与旧中间状态（`queued/running/done`）的映射。
- **开发/维护成本**：中期中等（2 条实现并存的过渡期、接口设计、契约测试）；长期显著低于路线 A。
- **用户数据影响**：中低；需双读/备份/回滚路径；对正在运行的中断任务，升级时应处理“旧状态机遗留的 `running/queued` 作业”（ADR-S4-02/13）。
- **测试/回归难度**：中高：需要 golden 字节、跨后端契约矩阵、故障注入、隔离 PG/Redis、Desktop 临时数据根压测；但现有测试资产与 FakeClient 体系（636 处引用，Stage 3）可复用，难度低于路线 C。
- **旧版本如何保持可用**：按宿主分阶段启用；旧字段/旧响应/旧状态持续可读；CLI/File 无 schema 变化；迁移只增不删；必要时保留上一版本兼容读取窗口（见 §5 与 [RISK_AND_ROLLBACK_PLAN](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)）。
- **技术风险**：中。最大风险是过渡期双实现不一致与调度/账本同时切换；通过“一个模块一个开关 + 契约测试 + 影子双跑”控制。
- **回滚**：按宿主/模块开关回退；数据变更以可空列/JSON 字段/版本化账本保证旧逻辑可继续读取；不删除旧表/旧字段直到稳定窗口结束。

### 3.3 路线 C：彻底重写翻译核心

- **范围**：重新设计并实现核心数据模型/编排/存储/插件边界/Provider/审校/导出（可能保留 `i18n/data` 模板与部分 Rust，但接口与状态模型重新定义）；新旧版本并行或一次性切换。
- **能解决哪些问题**：理论上可一次性消除 X-01…X-07 与历史包袱（路径属性、三套存储语义、隐式版本常量、`pipeline` 对 formats 的导入白名单、`editing` 反向依赖等），获得干净的状态机/事务/端口边界。**但收益依赖大规模设计正确性**，并非自动获得。
- **可复用模块**：提示词与语言资源（`i18n/data`，但迁移时需重新验证渲染字节）、Rust 原生格式库（作为格式内核，可保留但接口需重接）、`text/` 与 `models/` 的部分纯函数（需重写导入/契约测试）、测试用例语义（但几乎都要改写）。
- **需要替换的模块**：几乎全部 `pipeline/`、`steps/`、`llm/`、`review/`、`editing/`、`storage/`、`glossary/`、`formats/` 边界、`packages/backend/` 与三个宿主适配；前端契约大部分需要重新对齐。
- **数据迁移成本**：高。所有现有用户状态（File 目录、SQLite `state.sqlite3`、Desktop `catalog.sqlite3`、PG 表、`glossary.db`、`reviews/**`、`precision/**`、`workspaces/**`、`language-policies/**`、`usage.json`、`timing.json`、事件流）都需迁移器或兼容读取层；已有未完成任务、审校会话、精度档案、工作区 publication 的语义要逐类映射；版本回退困难。
- **开发/维护成本**：开发成本极高（核心 + 三端 + 格式 + Rust 接口 + 测试重建）；长期维护未必低于 B，因为仍需维护同一组外部格式/供应商/用户状态兼容面。
- **用户数据影响**：高；迁移失败/遗漏可能造成不可逆的译文、术语或审校结果丢失；需要冻结升级窗口、完整备份与“旧版本可打开新库”或“仅单向迁移”的明确承诺。
- **测试/回归难度**：极高：所有现有回归资产大多不能直接复用（接口/数据结构变了），需重建 golden（提示词字节、统计/导出格式、缓存身份、恢复语义），且没有基线基准；最容易出现“重写后质量/保真/计费悄悄回退”。
- **旧版本如何保持可用**：很难；只能双版本并行（旧版只读或冻结写入）+ 一次性切换，或强迫用户导出再导入；两套调度/存储并存会带来所有权冲突（同一状态目录/DB），需要额外隔离层。
- **技术风险**：高（范围/周期/隐性语义丢失/质量不可复现/外部格式回归/迁移不可逆）；在缺少运行测试基线与真实格式语料（X-08）时更高。
- **回滚**：最难；如果切换后数据已按新模型写入，回滚需要反向迁移器或恢复升级前备份（可能丢失切换后新数据）。

## 4. 决策矩阵（PROPOSED；权重与评分为定性判断，不是实测）

| 准则（权重示意） | A 增量修补 | B 保留核心 + 替换问题模块 | C 彻底重写 |
| --- | --- | --- | --- |
| 解决 X-01 编排/事务边界 | 低（逐点缓解） | 高 | 高（但需重新验证） |
| 解决 X-02 用量账本可信度 | 中（补丁可修共享锁，但模型脆弱） | 高（幂等账本模型） | 高 |
| 解决 X-03 调度/取消/恢复一致 | 中低 | 高 | 高 |
| 解决 X-04 Provider 契约/错误/JSON 一致 | 中低 | 高 | 高 |
| 解决 X-05/X-06 检查点/存储漂移 | 中 | 中高（端口化渐进） | 高 |
| 解决 X-07 模块规模/耦合 | 低 | 中高（按协作者拆） | 高 |
| 保留提示词/算法/格式/数据兼容 | 高 | 高（明确保留） | 低 |
| 用户数据迁移风险（越低越好） | 低 | 中低 | 高 |
| 开发成本（越低越好） | 低 | 中 | 极高 |
| 长期维护成本（越低越好） | 高 | 中低 | 中（重新积累后仍面对同一外部复杂度） |
| 测试/回归可行性 | 高（局部） | 中高（有资产可复用） | 低（资产作废） |
| 可回滚性 | 高 | 中高（分阶段开关） | 低 |
| 综合（`INFERRED`） | 不推荐（问题累积） | **推荐** | 仅在条件满足时（§6） |

## 5. 建议与落地轮廓（PROPOSED）

**建议：路线 B（保留成熟组件，分阶段替换/改造结构性问题模块）**。理由：X-01..X-04 与 X-06 是契约/边界问题，可在保留提示词、模型、格式与用户数据格式的前提下被替换；而路线 C 的最大成本来自同一批外部兼容面与语义回归，而这些在 B 中可通过现有测试资产与用户状态兼容显著降低。证据边界：该建议基于静态源码与 Stage 3 审计；**尚缺运行基线（测试是否通过、基准数据、真实 PG/Redis/Desktop 表现）**，因此必须先过 §6 的 G0/G1 gate。

### 5.1 迁移、双跑与回滚轮廓

1. **冻结兼容面（Gate G0）**：在改动前把“提示词字节、wire 请求体、缓存身份（analysis/digest/precision/review/autofix/glossary history）、导出格式、File/SQLite/PG 状态布局”用现有测试 + 新增 golden 固化为可对比资产；建立合成书（小/中/大）、Fake provider 延迟/错误分布、隔离 PG/Redis 与 Desktop 临时数据根基线。对应 [TESTING_AND_BENCHMARK_STRATEGY](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)。
2. **批次顺序（与 Stage 4 [REFACTORING_BATCHES](../implementation-roadmap/REFACTORING_BATCHES.md) 对齐）**：
   - B0：基础保障（夹具/故障注入/备份校验/契约与字节 golden/基准基线）。
   - B1：翻译链路可靠性（术语检查点 TD-02、账本 TD-03、`run_steps` 单锁 TD-10 第一步、错误脱敏 TD-28、TD-01 条件项）。
   - B2：数据库与数据访问（存储能力端口/路径退场、锁/PG 重入/Web 删除墓碑、SQLite quick_check/时区、BabelDOC 缓存布局与备份契约）。
   - B3：任务调度与 Provider 架构（统一 Job 生命周期/租约/取消/Desktop 并发上限/导出清理 + Provider 契约，ADR-S4-02/11/13）。
   - B4：术语库独立化（ADR-S4-09/10）；B5：EPUB 功能裁剪与可选组件隔离；B6：前端契约/失效/交互；B7：架构整合与清理（兼容退场、边界收紧、门禁与 Route B/重写评估，ADR-S4-14）。
   - 详见 [REFACTORING_BATCHES](../implementation-roadmap/REFACTORING_BATCHES.md) 与 [MASTER_REFACTORING_PLAN](MASTER_REFACTORING_PLAN.md)；决策记录见 [ARCHITECTURE_DECISION_RECORDS](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)（ADR-S4-01/02/11/13）。
3. **双跑/影子模式**：
   - Provider：新旧 executor 对同一 fake/录制夹具生成 wire payload 与 usage/错误分类，差异为零才切换 provider 白名单。
   - 账本：新 outbox 账本与旧 `UsageCoordinator` 在隔离环境并行记录（只读双算，不双写正式账本，直到校验一致）；真实切换以 ADR-S4-01/13 为准。
   - 调度：新 Job 契约先以“只读映射 + 影子 heartbeat”运行，再按宿主（先 Web 或先 Desktop，二者独立）切换 claim/recovery；旧字段同步写双写期只增不删。
   - 导出/格式：新写入路径与旧路径对同一快照输出做逐字节/结构比对（含 EPUB/DOCX/PDF 辅助数据）。
4. **回滚**：每个批次/开关独立；数据只增不删（可空列、JSON 扩展字段、版本化 artifact 保留旧键）；回滚时关闭开关回到旧代码路径，旧数据仍在；跨版本“旧应用读新库”在 Desktop catalog/PG 上通过“先升级应用再升级 schema / 可空列向前兼容”解决；不可逆步骤（如删除旧列/旧目录/缓存键重命名）推迟到稳定窗口并在 [RISK_AND_ROLLBACK_PLAN](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md) 单列。
5. **退出标准**：每阶段必须满足：相关测试在隔离环境实际运行并通过（不是“未跳过”）、golden 无未解释差异、无新增未决 `UNKNOWN` 被当成结论、回滚演练成功；否则不进入下一批次。

### 5.2 路线 B 的结构性改造切片（候选 PR，PROPOSED）

| 切片 | 改造对象 | 现状证据 | 改造要点（不改变提示词/格式/旧数据） | 验证/回滚 | 候选批次 |
| --- | --- | --- | --- | --- | --- |
| B-01 | `UsageCoordinator` + 三后端 usage journal | `runtime_usage.py:31-81`；`storage_pg.py:692-722`；`run_store.py:722-768` | 引入 `AttemptRecord` 持久 outbox（`call_id` 幂等）与账本水位线；保留 `usage.json` v3 读取/导出；旧 `usage-pending.json` 仅作迁移输入 | 共享 tracker 交错 flush + 各崩溃点注入 + 三后端契约；开关回退旧 coordinator；账本双读 | B1（ADR-S4-01/13） |
| B-02 | `Orchestrator.run_steps` 与章节写模型 | `orchestrator.py:232-348`；`autofix_publish.py:46-88`；`translation.py:432-460` | translate/review/assemble 单锁贯穿；章节写入带 revision/CAS（先读版本，写时校验）或把编辑与 autofix 序列化在同一项目写锁；明确“保存 → 术语 → 账本 → 进度”顺序 | 双写者并发/回滚测试 + `test_orchestrator_*.py`；单 PR 可回退调用旧 `run_steps` 分支 | B1（ADR-S4-01） |
| B-03 | 作业调度内核 | [TASK_SCHEDULING_REDESIGN](TASK_SCHEDULING_REDESIGN.md) §3 | 统一 `JobStore/JobRunner` 契约 + 租约/心跳 + 取消意图 + Desktop 配额与有界队列；复用 Arq/LocalRuntime/子进程/`runner` 回执 | 假时钟租约/崩溃/取消矩阵 + 现有 `test_local_runtime.py`/`test_worker_*.py`；按宿主开关 | B3（ADR-S4-02/13） |
| B-04 | Provider 传输契约 | [PROVIDER_LAYER_REDESIGN](PROVIDER_LAYER_REDESIGN.md) §3 | `SingleAttemptTransport` + `ResponseNormalizer` + `ErrorClassifier` + `WireTransform` + `AttemptRecord`；旧 adapter 兼容壳；默认 wire/指纹不变 | 字节 golden + usage/错误/重试表驱动测试 + 开关按 kind 白名单 | B3（ADR-S4-11） |
| B-05 | 术语/审阅检查点语义 | `glossary_extractor.py:118`、`steps/agents/base.py:39-45,162-179`、`translation.py:549-583`；`review/run_store.py:407-441` | 失败不得写完成检查点；`resume` 选择最新匹配且优先 completed/最新失败；失败原因/投影写入结果；引入“可回退错误类别”策略 | FakeClient 失败矩阵 + 恢复组合测试；单独开关/回退只影响新写入的检查点标记 | B1/B3 |
| B-06 | Review/Autofix 写边界 | `review_rounds.py`、`autofix_candidates.py`、`autofix_publish.py`（Stage 3 职责表） | 把 fixer 准备逻辑抽共享协作者；发布走 B-02 的 CAS 写；影子评审与正式写入边界用类型/端口强制 | `test_review_autofix.py` 等全回归 + 新并发用例；保留 `autofix/index.json` 格式 | B1/B3 |
| B-07 | `Storage` 能力端口与路径退场 | `storage/protocol.py`（约 50 方法 + 路径属性）；`review/run_store.py` 默认 `FileArtifacts`；`formats/assemble/export_view.py:44` 等 | 拆成 `StateStore/ArtifactStore/LockStore/GlossaryStore` 能力协议；`ReviewRunStore` 仅用 artifact 键；为旧 `Storage` 保留适配 façade；纯 PG 不依赖真实目录（分阶段） | 三后端契约矩阵 + `test_storage_injection.py`；旧 façade 保证调用方零改动回退 | B2（ADR-S4-03） |
| B-08 | `LocalBackend`/平台适配拆分 | `apps/desktop/backend/wenyi_desktop/local_backend.py`（约 1.5k 行，职责见 COUPLING_ANALYSIS §4）；`apps/api/wenyi_api/adapters.py` | 拆为项目/作业/导出/设置协作者，共享去重/保留纯函数（如 export admission、recoverable_jobs 选择）；不改变 HTTP/JOB 语义 | 现有 `test_local_backend.py`/`test_local_runtime.py`/PG 集成；按模块迁移，旧类保留委托 | B2/B7 |
| B-09 | 大服务协作者拆分 | `pipeline/translate/translation.py`（约 644 行 `TranslationService`）；`pipeline/review/review_chunks.py`（约 487 行）；`review_rounds.py` | 先抽纯函数/协作者（批次规划、保存提交、术语抽取；chunk 校验/合并、fixer job 准备），不改调用顺序与事件 | 用现有 `test_translation*.py`/`test_review_*.py` + 事件顺序 golden；逐 PR 回退 | B7 |

### 5.3 迁移期用户场景演练清单（必须覆盖，未执行）

1. **升级时存在运行中的任务**：旧版本 `queued/running/pausing` 的 job 在新代码接手后按 ADR-S4-02/13 映射；不得重复投递、不得丢已保存批次、不得把有效长任务误判为死任务。
2. **中断后续跑**：在“模型已返回但账本未提交”“译文已保存但术语未抽取”“评分 publication=`ready` 未 `published`”“autofix `applying`”“review `failed` 有 checkpoint”五种点升级，逐项核对恢复后不重复计费、不重复发布、不丢术语。
3. **回滚演练**：新版本写入新列/新账本/新租约后回滚到旧版本，旧版本仍能打开项目、继续翻译、导出（只读兼容期）；再前滚不得重复累计。
4. **多端并存**：Web（PG）、Desktop（SQLite catalog）、CLI（File）各自升级/回滚不互相要求同步（产品上互相独立），但都不得修改对方数据。
5. **缓存命中不回归**：升级前后同一配置/同一书的 analysis/digest/precision/review/glossary history 缓存键一致；只有明确列入 ADR-S4-01/14 的版本升级才允许失效并给出重建成本说明。

## 6. Gate 与“什么证据才值得走 C / 什么是不智”

### 6.1 推荐门槛（B 的进入条件；当前均为待满足，非已完成）

- **G0 基线可运行**：在隔离环境实际跑通 Core 测试、关键前端 E2E 与隔离 PG/Redis 集成（当前全部未运行）；记录通过的绝对数量与跳过清单。**未满足前不要开始任何大规模替换**。
- **G1 缺陷复现**：至少 Q-01（账本重复）、Q-02（术语检查点）、Q-05（run_steps 锁间隙）在测试中复现或有明确反证；据此调整 B 的模块优先级。
- **G2 契约冻结**：提示词/wire/缓存身份 golden 可自动对比；三后端状态契约矩阵存在；ADR-S4-01/02/11/13 获批准。
- **G3 性能基线**：Desktop 列表/并发、导出内存/耗时、Web pool/锁等待、SQLite 写延迟均有基线（否则无法验证替换收益）。
- **G4 分批授权**：每批次单独授权、单独 PR、可独立回滚。

### 6.2 什么证据会让“转向 C”变得合理（目前均不成立）

1. B 的契约加厚被证明无法在不破坏用户数据/提示词字节的前提下实现（例如关键不变量必须重定义，兼容壳成本超过重写）。
2. 实测表明核心结构性问题相互耦合到“任何局部替换都会导致系统性不一致”（例如调度与存储/账本/审校 snapshot 的耦合在真实并发/恢复测试中大面积失败）。
3. 现有核心在主流格式（EPUB/DOCX/PDF）或真实模型上的质量/保真缺陷是**设计层**不可修的（例如数据模型缺失必要信息，只有新模型才能表达），且有用户/产品明确要求。
4. 项目决定放弃对现有用户状态与历史缓存的兼容（例如产品重构/只保留导入导出），使迁移成本骤降。
5. 维护者拥有持续的大规模开发资源与可接受的长冻结窗口，并已建立新的运行基线与验收体系。

### 6.3 什么情况下走 C 是“不智”的（当前场景）

- 在尚无任何运行测试/基准/真实 PG·Redis·Desktop 验证的情况下，仅因代码“看起来旧/大/乱”就重写：无法区分“设计缺陷”与“未验证假设”，也无法证明新实现更好。
- 在提示词、翻译算法、术语/审校数据模型仍然有效且用户已有大量项目的现实下，重写会让现有兼容资产（约 3,049 个 Python 测试函数、格式 golden、缓存身份、三端用户数据）大部分作废，风险/收益比差。
- 试图同时重写调度、账本、Provider、存储端口与全部格式/导出（没有分阶段 gate）：一次失败无法回滚，且几乎必然在某个语义角落（提示词字节、空 target、恢复边界）悄悄回归。
- 期望通过重写解决外部服务/供应商/用户数据本身的不确定性（真实 provider 行为、打包 WebView、PG/Redis 并发）——这些问题换语言/换架构不会自动消失。

## 7. ADR / 批次 / 文档映射

- ADR-S4-01（保留/有界重构翻译核心）与 ADR-S4-02/13（任务调度与统一生命周期/状态机）：本文件 §3.2 与 [TASK_SCHEDULING_REDESIGN](TASK_SCHEDULING_REDESIGN.md)；记录于 [ARCHITECTURE_DECISION_RECORDS](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)。
- ADR-S4-01/13（用量账本与提交顺序）：X-02 与 [TASK_SCHEDULING_REDESIGN](TASK_SCHEDULING_REDESIGN.md) §3.4、[REQUEST_RESPONSE_LIFECYCLE_AUDIT](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md) §4.3。
- ADR-S4-11（Provider 契约与兼容）：[PROVIDER_LAYER_REDESIGN](PROVIDER_LAYER_REDESIGN.md) §3–§4。
- ADR-S4-01/14（缓存身份/回归门禁/迁移兼容与回滚策略）：[ARCHITECTURE_DECISION_RECORDS](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md) 与 [RISK_AND_ROLLBACK_PLAN](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)。
- 目标形态：[TARGET_ARCHITECTURE](../../knowledge/architecture/TARGET_ARCHITECTURE.md)。
- 批次与总纲：[REFACTORING_BATCHES](../implementation-roadmap/REFACTORING_BATCHES.md)、[MASTER_REFACTORING_PLAN](MASTER_REFACTORING_PLAN.md)。
- 测试与基准：[TESTING_AND_BENCHMARK_STRATEGY](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)；原始开放问题：[OPEN_QUESTIONS_AND_EXPERIMENTS](../../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md)；待决策事项：[DECISIONS_AND_OPEN_QUESTIONS](../decisions/DECISIONS_AND_OPEN_QUESTIONS.md)。

## 8. 事实 / 推断 / 未知

- **事实（VERIFIED，静态）**：§2 的结构性问题均有基线源码路径/符号/近似行或 Stage 3 已复核证据支撑；保留/改造模块的划分基于现有模块边界（`MODULE_MAP`/`COUPLING_ANALYSIS`）与代码行号；测试资产数量来自 Stage 3 静态盘点（3,049 个 `def test_*`、326 个 Python 测试文件、146 个前端测试/E2E 文件），**不代表覆盖率或运行结果**。
- **推断（INFERRED）**：三条路线的成本/风险/收益评分、建议路线 B、gate 的可执行性；未运行任何测试/基准/故障注入，故“B 能否在预算内落地”与“C 是否必要”均为待验证判断。
- **未知（UNKNOWN）**：真实测试通过率与跳过清单；真实性能/内存基线；真实 PG/Redis/Desktop 并发表现；真实 provider 行为；用户已有数据的实际规模与分布（不得读取私有书籍）；维护者可投入的周期与冻结窗口。
