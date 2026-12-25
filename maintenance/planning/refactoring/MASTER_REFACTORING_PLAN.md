# Wenyi Personal 重构总规划（MASTER_REFACTORING_PLAN）

> 状态：Stage 4 总规划（静态源码复核 + 架构决策建议 + 实施路线；**本阶段未修改业务代码/提示词/算法/配置/依赖/DB/测试，未运行测试/构建/外部服务**）
> 基线：`main` @ `f85d2229c37d711279e8842bca492f32453d5e64`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有架构决策、裁剪/隔离、迁移与批次均为 `PROPOSED`（待用户批准，**不是已实施事实**）
> 状态说明：Stage 4 最终状态 `PASS_WITH_REVIEW` — 三项目标已完成源码复核与可执行规划，但关键技术决策须用户批准、性能/恢复结论须后续隔离环境实际测试（见 [STAGE4_EXECUTIVE_SUMMARY](../../reports/stage4/STAGE4_EXECUTIVE_SUMMARY.md)）

---

## 1. 定位与阅读方式

本文件是 Stage 4 的**总纲**：把用户给定的三个目标整合成一致的架构方向与可分批实施、可独立验收、可回滚的路线。详细证据与设计位于下列文档，本文件只给结论、边界与跨目标协调，不重复大段知识库内容：

| 领域 | 必读文档 |
| --- | --- |
| 翻译核心可靠性与请求生命周期 | [TRANSLATION_CORE_RELIABILITY_AUDIT](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)、[REQUEST_RESPONSE_LIFECYCLE_AUDIT](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)、[DATABASE_BLOCKING_AND_ACCESS_AUDIT](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md) |
| 调度/Provider/重写可行性 | [TASK_SCHEDULING_REDESIGN](TASK_SCHEDULING_REDESIGN.md)、[PROVIDER_LAYER_REDESIGN](PROVIDER_LAYER_REDESIGN.md)、[TRANSLATION_REWRITE_FEASIBILITY](TRANSLATION_REWRITE_FEASIBILITY.md) |
| EPUB 聚焦与功能裁剪 | [EPUB_FOCUSED_PRODUCT_ARCHITECTURE](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md)、[FEATURE_PRUNING_MATRIX](../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md)、[DEPENDENCY_REMOVAL_IMPACT](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md)、[OPTIONAL_COMPONENT_ISOLATION](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) |
| 术语库独立化 | [GLOSSARY_CURRENT_ARCHITECTURE_AUDIT](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)、[GLOSSARY_TARGET_ARCHITECTURE](../glossary/GLOSSARY_TARGET_ARCHITECTURE.md)、[GLOSSARY_DATA_MODEL](../glossary/GLOSSARY_DATA_MODEL.md)、[GLOSSARY_PROJECT_RELATIONSHIP](../glossary/GLOSSARY_PROJECT_RELATIONSHIP.md)、[GLOSSARY_MIGRATION_PLAN](../glossary/GLOSSARY_MIGRATION_PLAN.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN](../glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md) |
| 目标架构/决策/路线/风险/测试 | [TARGET_ARCHITECTURE](../../knowledge/architecture/TARGET_ARCHITECTURE.md)、[ARCHITECTURE_DECISION_RECORDS](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)、[REFACTORING_BATCHES](../implementation-roadmap/REFACTORING_BATCHES.md)、[RISK_AND_ROLLBACK_PLAN](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)、[TESTING_AND_BENCHMARK_STRATEGY](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md) |
| Stage 4 报告 | [STAGE4_EXECUTIVE_SUMMARY](../../reports/stage4/STAGE4_EXECUTIVE_SUMMARY.md)、[TECHNICAL_DECISIONS](../../reports/stage4/TECHNICAL_DECISIONS.md)、[IMPLEMENTATION_ROADMAP](../../reports/stage4/IMPLEMENTATION_ROADMAP.md)、[UNRESOLVED_QUESTIONS](../../reports/stage4/UNRESOLVED_QUESTIONS.md)、[VALIDATION_REPORT](../../reports/stage4/VALIDATION_REPORT.md)、[DOCUMENTATION_INDEX](../../reports/stage4/DOCUMENTATION_INDEX.md) |
| 历史证据背景 | Stage 3 [STAGE3_EXECUTIVE_SUMMARY](../../reports/stage3/STAGE3_EXECUTIVE_SUMMARY.md)、[REFACTORING_TRACKER](REFACTORING_TRACKER.md)、[DECISIONS_AND_OPEN_QUESTIONS](../decisions/DECISIONS_AND_OPEN_QUESTIONS.md)、[OPEN_QUESTIONS_AND_EXPERIMENTS](../../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md)、Stage 2 [technical-debt-inventory](../../reports/stage2/technical-debt-inventory.md) |

所有源文件路径相对仓库根；行号是基线近似位置，以“路径 + 符号”为主。**本阶段没有任何代码/数据变更**；所有 `GATE` 与基准均未执行，任何“延迟/内存/体积/耗时”数字均为待测（`UNKNOWN`）。

---

## 2. 三个目标与完成标准

| 目标 | 用户要求 | Stage 4 交付判据 |
| --- | --- | --- |
| **A 翻译核心可靠性修复与架构完善** | 解决 LLM 请求/响应生命周期、DB/持久化、任务调度、前后端响应保持、译文与数据安全等可靠性与性能一致性问题 | 解释真实失效点与证据；给出 A/B/C 路线比较与明确推荐；形成调度/Provider/账本/存储改造设计、批次、测试与回滚；不将未测性能写成已测 |
| **B EPUB 专用化与非必要功能裁剪** | 以 EPUB 长篇翻译为核心；调查 PDF/BabelDOC/SDK/非 EPUB 格式/运行模式/兼容层等，区分功能与底层能力，给出 KEEP/REMOVE/REPLACE/ISOLATE/DEFER | 26 项矩阵与依赖影响图；共享能力不误删；明确产品决策与安全清理/隔离路线；不虚报体积/依赖收益 |
| **C 术语库独立化** | 把术语库从项目附属数据变为可独立管理、长期保存、跨项目复用的资源；多项目/多术语库 M:N、优先级、冲突、版本、迁移、缓存/快照与稳定接口 | 现状耦合审计；A/B/C 方案比较；独立数据模型/ER/M:N 关系/迁移/API 设计；验证不破坏提示词字节与现有数据 |

贯穿标准：三个目标之间无架构冲突（§6）；决策有证据或明确待验证项；批次可独立授权/验收/回滚；资料全部在 `maintenance/`；不修改业务代码、不 add/commit/push。

---

## 3. 当前系统关键事实（Stage 4 源码复核摘要）

### 3.1 产品与代码形态

- 单体仓库含共享 Core（`packages/core/wenyi_core`，249 文件/40,332 非空行，Stage 3 静态盘点）、共享 HTTP/应用服务 `packages/backend/wenyi_backend`、Web 适配 `apps/api/wenyi_api`、Desktop 本地后端 `apps/desktop/backend/wenyi_desktop` 与 Tauri Rust 宿主、CLI、共享 UI（`packages/ui`）及原生扩展 `_epub_native`（Rust 36 文件）。基线为 1,404 个跟踪文件（`git ls-files`，Stage 3 静态计数，`VERIFIED` 仅指文件清单/计数时点）。
- 核心分层（Stage 3 [PROJECT_OVERVIEW](../../knowledge/architecture/PROJECT_OVERVIEW.md)、[MODULE_MAP](../../knowledge/architecture/MODULE_MAP.md)）：入口（CLI/API/Desktop/Orchestrator）→ 阶段服务（prepare/translate/annotate/review/autofix/finalize）→ 公开 steps/agents 与 LLM 适配 → formats/glossary/storage；`wenyi_core/__init__.py` 懒加载公开名称（`__init__.py:74,138`）。
- 三种持久化并存：CLI File（运行目录 JSON/JSONL + `glossary.db`）、Desktop SQLite（每项目 `state.sqlite3` + catalog）、Web PostgreSQL + Redis/Arq；术语方法目前混在通用 `Storage` 协议（`storage/protocol.py:86-98`）。三端契约差异与重复逻辑是既有债务（见 [COUPLING_ANALYSIS](../../audit/dependency-analysis/COUPLING_ANALYSIS.md)、[DATABASE_BLOCKING_AND_ACCESS_AUDIT](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)）。

### 3.2 Stage 4 复核确认/细化的关键事实（带证据）

1. **术语抽取失败仍写完成检查点（TD-02）**：`GlossaryExtractor.extract` 用 `_ask_json(..., operation="glossary.extract", key="terms", default=[])`（`packages/core/wenyi_core/steps/agents/glossary_extractor.py:118`），`_is_fallbackable` 把 `ProviderRequestError`/空响应/解析错误及非 `WenyiError/ValueError` 的异常（如 Gemini 安全拦截抛出的 `RuntimeError`，`llm/providers/gemini.py:302-303`）降级为 `[]`；`TranslationService.extract_batch_glossary` 无条件写 `batch_glossary_extracted` 事件/检查点（`pipeline/translate/translation.py:549-583`）。`VERIFIED` 代码事实；用户可见漏抽为 `INFERRED`。
2. **用量账本语义缺口（TD-03/TD-16）**：`UsageCoordinator.flush` 采用“状态锁内写 pending → 释放锁更新内存 checkpoint → 第二次状态锁发布累计值并删除 pending”（`pipeline/run/runtime_usage.py:31-81`）；同一 `UsageTracker`/`LLMClient` 被两个活跃 runtime 共享时会各自计算增量（`pipeline/run/runtime.py:36-55`，`VERIFIED` 逻辑，现有测试未覆盖共享 tracker）。另 `max_requests` 预算按传输 attempt 计数并随重试/JSON 切换递增（`llm/limits.py:124-131`、`llm/router.py:235-249`）；OpenAI 兼容/Gemini 在截断/空内容/安全校验之前即记账（`_openai_compatible.py:250-274`、`gemini.py:287-316`），流式中断的 usage 可能不入账（`_openai_compatible.py:158-167`）。实际可达性与频率 `UNKNOWN`/待测试。
3. **跨步锁间隙与整章回写覆盖风险（TD-10）**：`Orchestrator.run_steps` 在含 translate 时先 `run()` 释放书锁（`pipeline/orchestrator.py:102-148`），返回后才再次 `with store.lock()` 进入 review/assemble（`:232-281`）；`AutofixPublisher.apply` 逐章加载整章、校验 before 后整章 `save_chapter`（`pipeline/autofix/autofix_publish.py:46-88`），标准批次也是整章回写（`pipeline/translate/translation.py:432-460`）。全仓并行编辑者的可达性未穷举（`INFERRED`），但锁不连续与整章覆盖机制 `VERIFIED`。
4. **取消/暂停非抢占与导出清理缺口（TD-14）**：预算/重试检查点可取消（`llm/retrying.py:427-449`），在途 HTTP 仅受 SDK timeout 约束（`llm/transport.py:100-125`）；Desktop supervisor 暂停/停止会直接 `child.kill()`（`packages/backend/wenyi_backend/execution/process.py:113-128`）；导出 `run` 用 `asyncio.shield` 等待完成且失败/取消的私有 `<exports>/<id>/` 无清理路径（`execution/exporting.py:56-58,99-109,122-131`）。`VERIFIED` 代码；真实延迟/累计磁盘量 `UNKNOWN`。
5. **Desktop 调度无全局并发上限（TD-13）**：`LocalRuntime.enqueue` 对每个 workflow 直接 `asyncio.create_task`，仅导出队列有界（maxsize=128、2 消费者）（`apps/desktop/backend/wenyi_desktop/local_runtime.py:210-272`）；每子进程独立 SQLite 连接且每次新连接触发 `quick_check`（`storage/sqlite.py:174-201,276-316`）。机制 `VERIFIED`，资源放大倍数待压测。
6. **数据库锁/删除/排序待测点**：PG session advisory 锁在专用连接持有（`apps/api/wenyi_api/storage_pg.py:98-130`），跨实例同线程重入可能无限等待（Q-04 待真实 PG 验证）；Web 删除 `PostgresRepository.remove_project` 先删文件后删 PG 行且无墓碑（`apps/api/wenyi_api/adapters.py:97-130`）；SQLite 历史按本地偏移文本 `created_at DESC` 排序（`storage/sqlite.py:887-950`）在跨时区/DST 下可能错序；`start_job` 持 `project_write` 跨 `await enqueue`（`packages/backend/wenyi_backend/job_service.py:48-73`）。真实锁等待/查询耗时全部未测（Q-DB-01…15）。
7. **Provider 层边界**：`RoutedLLMClient` 同时承担路由/fallback/预算/usage/事件，adapter 与 retry/退役逻辑分裂于各 provider；携带 `adapter_protocol`/operation 版本的路由指纹与请求 wire 字节是缓存身份（`llm/routing.py:107-135`、`llm/operations.py:83-152`）。重构必须默认字节/指纹不变（[PROVIDER_LAYER_REDESIGN](PROVIDER_LAYER_REDESIGN.md)）。
8. **术语库耦合**：当前每个项目/运行目录一份术语表（File `run_dir/glossary.db`：`storage/run_store.py:300`；Desktop/SQLite 使用 `GlossaryStore.from_connection` 复用状态连接；Web PG `glossary`/`term_conflicts` 在项目存储中）；`source` 单主键、无 sense/library/版本审计/项目优先级；`resolve_term` 与 `mark_conflicts_resolved` 分离，跨后端人工编辑语义不一致（`VERIFIED`，[TERMINOLOGY_SYSTEM](../../knowledge/translation/TERMINOLOGY_SYSTEM.md) 与 [GLOSSARY_CURRENT_ARCHITECTURE_AUDIT](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)）。
9. **EPUB 核心导入污染**：`formats/documents.py:30,35-36` 在导入时加载 `pdf_babeldoc`/`pdf_bridge`，`formats/assemble/writer.py:32` 加载 `pdf_writer`（顶部 `pypdf`），`formats/ingest/segmenter.py:18` 加载 `pdf_reader`，`routers/glossary.py:14` 加载 `glossary.anki`；`/capabilities` 返回静态格式列表（`routers/configuration.py:36-47`）。因此“先隔离/懒加载再改依赖清单”比直接删功能更重要；旧 Python EPUB 死模块 5 个约 826 物理行（Stage 3 口径约 613 行，另有 `ingest/epub_package.py`；`assemble/epub_package.py` 是活代码）。详见 [EPUB_FOCUSED_PRODUCT_ARCHITECTURE](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md)。

> 重要限制：Stage 4 没有运行任何测试、故障注入、基准、真实 PostgreSQL/Redis、真实模型/供应商、打包或 WebView；上述性能/恢复/并发结论的“影响”均为 `INFERRED/UNKNOWN`。

---

## 4. 总体架构方向（推荐组合，均为 `PROPOSED`）

**一句话方向**：保留 `wenyi_core` 中已经被测试与下游契约固化的公开模型、文本/格式/markup、提示词/步骤协议与本地数据格式；把**编排/任务生命周期、事务与账本、术语域、可选格式/宿主边界**改造为明确端口与稳定契约；以“有界替换 + 逐批开关/双读/回滚”推进，不整体重写，不更换数据库引擎，不新增微服务。

```mermaid
flowchart TB
    subgraph Hosts["入口与宿主（按用户批准范围保留）"]
        CLI["CLI（本地批处理）"]
        DESK["Desktop Tauri + wenyi_desktop"]
        WEB["Web API/Workers（可选部署）"]
        SDK["公开 Engine/Project/SDK façade（先冻结分层）"]
    end
    subgraph App["共享应用服务（稳定端口）"]
        ORC["编排 / Job 生命周期（统一状态机 + lease/取消）"]
        PIPE["翻译核心：prepare / translate / Review / Autofix / export"]
        ACC["术语域应用服务：Library / Link / Snapshot / Conflict / Query"]
        PROV["Provider 契约层：SingleAttemptTransport + Normalizer + ErrorClassifier"]
    end
    subgraph Core["稳定核心（保留语义/字节）"]
        MOD["models / text / i18n 模板与策略"]
        FMT["EPUB 内置；DOCX/HTML/FB2/TXT/MD/PDF 可选隔离"]
        STORE["Storage 能力端口 + JobStore/LockStore"]
        AG["steps.agents 提示词/协议（golden）"]
    end
    subgraph Data["数据所有权"]
        PROJ["项目状态（File CRUD / SQLite / PG）+ artifacts"]
        GL["独立术语 catalog（SQLite/PG glossary_*）+ 快照 + task pin"]
        LED["幂等用量账本（AttemptRecord/水位线）"]
    end
    CLI --> ORC
    DESK --> ORC
    WEB --> ORC
    SDK --> PIPE
    ORC --> PIPE
    ORC --> PROV
    PIPE --> ACC
    PIPE --> PROV
    PIPE --> MOD
    PIPE --> FMT
    PIPE --> STORE
    PROV --> AG
    ACC --> GL
    PIPE --> PROJ
    ORC --> LED
    STORE --> PROJ
    STORE --> GL
    STORE --> LED
```

完整当前/目标架构图、数据所有权、不变量 INV-01…20 与迁移共存矩阵见 [TARGET_ARCHITECTURE](../../knowledge/architecture/TARGET_ARCHITECTURE.md)。

### 4.1 目标 A：翻译核心——保留 + 有界重构（Route B）

[TRANSLATION_REWRITE_FEASIBILITY](TRANSLATION_REWRITE_FEASIBILITY.md) 对路线 A（仅补丁）、B（保留成熟组件、替换/改造结构性问题模块）、C（整体重写）做了问题覆盖、复用、迁移成本、用户数据影响、回归/回滚比较，**推荐 B**：

- **保留**：公开模型/Document/Segment/RichText/Unit、EPUB/格式回填规则（默认输出字节）、i18n 模板/策略及 `PolicyPlan`、`steps/agents` 提示词与请求协议、Review/Autofix 数据格式、workspace/Precision/usage v3 已有数据的可读性。
- **替换/重构（逐项门控）**：
  1. **任务调度内核**（[TASK_SCHEDULING_REDESIGN](TASK_SCHEDULING_REDESIGN.md)）：在既有宿主内分阶段引入共享纯状态机 + `JobStore/JobRunner/LeaseRecoverer` 契约，统一状态词表（旧值兼容投影）、租约/epoch/fencing、心跳、取消/暂停意图与 `grace_seconds`、Desktop 全局/每存储并发上限与有界队列、导出协作取消与私有目录清理；复用 Arq/LocalRuntime/子进程隔离与 `runner.execute` 回执；**不引入 Temporal 等新调度框架**。
  2. **数据库访问层**（[DATABASE_BLOCKING_AND_ACCESS_AUDIT](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)、ADR-S4-03/04）：**不更换引擎**（File CLI 轻量、SQLite 本地/Desktop、PG Web）；把宽 `Storage` 按能力拆端口（状态/artifact/lock/UoW 等）+ 仓储/工作单元 + 三后端共享契约测试；PG 锁重入/删除墓碑、SQLite `quick_check` 降频与 UTC 时间戳、File 嵌套锁语义、Rust↔Python 备份 fixture 等进入 B2 校准后再改；性能优化必须由 Q-DB 基准证明。
  3. **账本与提交顺序**（[REQUEST_RESPONSE_LIFECYCLE_AUDIT](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)）：引入不可变 `AttemptRecord`（含 `call_id`/route 指纹/`usage_reported`/错误类别）与持久 outbox/水位线，幂等提交；保留 `usage.json` v3 与旧 `usage-pending.json` 可恢复；共享 tracker 两协调器、准备提交后崩溃、流式中断/截断/无 usage 的入账语义全部先写成失败测试再改。
  4. **Provider 适配层**（[PROVIDER_LAYER_REDESIGN](PROVIDER_LAYER_REDESIGN.md)）：保留 `LLMClient`/`ProviderAdapter`/事件名/路由与模型指纹输入/默认 wire 字节；新增 `ProviderManifest`/`Capabilities`/`TokenBudget`/`SingleAttemptTransport`/`ResponseNormalizer`/`ErrorClassifier`/`WireTransform`/`AttemptRecord` 分层；单层重试、可取消、usage 先落 outbox 再决策，错误从分类器派生安全消息；逐 provider 白名单切换、旧 adapter 兼容壳，`adapter_protocol` 递增与指纹变更留待独立评估。推理/可见 token 是否共享上限为 `UNKNOWN`（Q-15），需只读 SDK 协议确认及获授权实验。
  5. **可靠性第一批修复**：术语抽取失败/恢复检查点语义、用量账本、`run_steps` 单锁、错误脱敏、以及获批后的 Web 安全默认（TD-01/02/03/10/28）；Review 恢复选择与 Autofix 写边界随调度/锁契约处理。
- **整书重写（G 程序）**：仅在独立门禁触发且用户批准时立项；触发条件、证据要求与“何时重写反而不智”见 [TRANSLATION_REWRITE_FEASIBILITY](TRANSLATION_REWRITE_FEASIBILITY.md) §6。当前证据不足以支持整体重写。

### 4.2 目标 B：EPUB 聚焦——默认核心 + 可选隔离，先契约/懒加载后删除

依据 [EPUB_FOCUSED_PRODUCT_ARCHITECTURE](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md)、[FEATURE_PRUNING_MATRIX](../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md)、[DEPENDENCY_REMOVAL_IMPACT](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md)、[OPTIONAL_COMPONENT_ISOLATION](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md)：

- **KEEP（EPUB 核心或共享地基）**：内置翻译流水线（含三稿/润色/标题/精度）、EPUB 原生读写/编辑原语（Rust `_epub_native`）、`models/text/markup/alignment` 共享层、Storage/端口、内容上下文（风格/摘要/synopsis/digest/annotation/对象）、术语核心（独立形态由目标 C 决定）、Provider 抽象、i18n 多语言模板资源、CLI、公开 SDK façade（先冻结分层）、共享 UI（若保留 GUI）。
- **ISOLATE / DEFER（保留能力但移出默认核心路径，去留由用户决定）**：PDF（MinerU/BabelDOC 桥与桌面插件）、DOCX/HTML/FB2/TXT/MD 等非 EPUB 格式、Review/Autofix 可选阶段、Anki 导出、Web 部署栈（PG/Redis/Arq/Compose）、Desktop 更新/通知/诊断、可选 Provider 适配器。`ISOLATE` 不是删除；`DEFER` 保持现状并降低耦合。
- **REPLACE（边界替换）**：急切导入 → 能力注册表 + 懒加载；`/capabilities` 静态列表 → 由注册表派生（可用/已安装/需配置/禁用）；重复 i18n/格式白名单 → 单一来源；上游绑定的更新源/技能/工作流守卫 → 个人策略（治理决策另行授权）。
- **REMOVE 候选（需用户批准、断言迁移与测试后）**：仅安全项——5 个旧 Python EPUB 死模块（R-01/TD-21）、4 个未用前端依赖（R-02/TD-34）、上游绑定技能/守卫/默认更新源（R-04..06，治理类）；不得删除共享 `markup/text/bs4/lxml?/html5ever` 等被 EPUB 间接复用的能力（`lxml` 实际必要性 `UNKNOWN`）。
- **不能从名称判断**：删除 DOCX/FB2/PDF 不会自动缩小单个 Rust cdylib 或 PyInstaller sidecar；依赖移除收益需测量打包产物；`dependencies` 变更前必须先完成懒加载/能力契约与最小安装矩阵（B5 的 I2→I3 顺序）。
- **待用户拍板的 PD-01…PD-10**：PDF 是否保留/默认启用、BabelDOC+插件是否保留及信任方案、SDK 保留范围、Web 是否仍是主运行模式、Review/Autofix 默认启用、非 EPUB 格式支持范围、Anki、支持的 Provider 范围、Desktop 通知/诊断/更新器、格式删除/归档。详见 [EPUB_FOCUSED_PRODUCT_ARCHITECTURE](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md) §7 与 [UNRESOLVED_QUESTIONS](../../reports/stage4/UNRESOLVED_QUESTIONS.md)。

### 4.3 目标 C：术语库——独立领域模型（方案 B，模块化单体）

[GLOSSARY_TARGET_ARCHITECTURE](../glossary/GLOSSARY_TARGET_ARCHITECTURE.md) 比较了 A（项目内表解耦）、B（独立 catalog + 稳定端口 + 现有代码库内模块化单体）、C（独立服务进程/DB），**推荐 B**（与单用户本地优先、CLI/Desktop 离线可用一致；未来若真出现跨进程客户端，端口边界允许平滑演进到 C 而不重写领域）。

- **自有数据模型**：`glossary_library`、`glossary_term`、`glossary_sense`、`glossary_alias`、`glossary_note_fact`/`term_note`、`glossary_audit_event`、`glossary_conflict`、`glossary_snapshot` / `glossary_snapshot_term` / `glossary_snapshot_conflict`、`glossary_project_link`、`glossary_project_override`、`glossary_migration_run/item`（详见 [GLOSSARY_DATA_MODEL](../glossary/GLOSSARY_DATA_MODEL.md) 的 ER 与 DDL 草案）。
- **数据所有权与位置**：CLI 本地独立 catalog（`config.state_dir/glossary/catalog.sqlite3` 草案）、Desktop 独立文件（`<workspace>/glossary/catalog.sqlite3` 草案）、Web 为 PG `glossary_*` 表；均与项目目录/`state.sqlite3`/legacy `glossary.db` 解耦，**删除项目只删 link/override/pin，不删库/快照/审计**；删除库需显式解除/归档规则（被绑定库默认拒绝删除，`force` 才解除 link）。独立 catalog 单文件损坏会影响所有库，因此备份/校验/导出为必选。
- **M:N 项目关联**：`glossary_project_link` 以 `(project_id, library_id)` 为主键，携带 `priority`（数值小优先）、`enabled`、`pin_policy=follow|pinned`、`pinned_snapshot_id`、`merge_policy`；项目可加 `glossary_project_override`（`replace/suppress/add`）；合并结果在**快照构建时**冻结为 `project_view`，排序 `(priority ASC, library_id ASC)`，override 优先，跨库冲突保留（不静默覆盖），`add` 追加末尾；任务启动时写入 `glossary/pins/<task_id>.json`，运行期只读固定快照；缺失 pin 报 `GlossarySnapshotMissing`，不得静默用最新库。ER/关系图与查询 SQL 见 [GLOSSARY_PROJECT_RELATIONSHIP](../glossary/GLOSSARY_PROJECT_RELATIONSHIP.md)。
- **稳定接口**（[GLOSSARY_API_AND_INTERFACE_DESIGN](../glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md)）：`GlossaryRepository`、`GlossaryLinkRepository`、`GlossarySnapshotStore`、`GlossaryPinStore`、`GlossaryQueryService`、`GlossaryConflictService`（单事务解决术语+冲突）、`GlossaryPromptAdapter`（`render_legacy` 逐字节兼容）、`GlossaryImportExportPort`；翻译/标题/精度/Review/Autofix 只依赖只读快照/端口，不再导入 `GlossaryStore`/`Storage` 细节；抽取/笔记改为 `propose_candidate`（带来源/置信度），不直接覆盖已确认目标；保留冲突规则与插入顺序/提示前缀缓存约束。
- **迁移与回退**（[GLOSSARY_MIGRATION_PLAN](../glossary/GLOSSARY_MIGRATION_PLAN.md)）：`glossary.backend=legacy|shadow|library`（默认 `legacy`）；备份→盘点→回填（默认每项目一个 `legacy_migration` 库 + link、`priority=100`、保留 `rowid/insertion_id → position`、字段/备注/冲突原样映射）→ 对账（计数/校验和/`guidance` 重建/`render_legacy` 逐字节）→ `shadow` 窗口（读写 legacy，后台幂等同步到 catalog + 只读影子比对，不静默双写；`sync_gap` 阻断）→ 用户批准 cutover → `library` + Bake；**cutover 前必须实现并演练反向导出 `export_project_views_to_legacy`**；旧表在 B4 不删除；任何共享/覆盖/标题自动入库等语义变化必须用户单独批准。

### 4.4 架构决策（14 项，全部 `PROPOSED` / `CONDITIONAL_PROPOSED`）

| ADR | 主题 | 推荐（未批准） |
| --- | --- | --- |
| ADR-S4-01 | 保留/重写翻译核心 | Route B 有界重构；整体重写仅门禁触发、独立立项 |
| ADR-S4-02 | 重写任务调度 | 宿主内分阶段替换生命周期/所有权（lease/epoch/幂等/取消），不换框架 |
| ADR-S4-03 | 重新设计数据库访问层 | 能力端口 + 仓储/UoW + 路径退场 + 三后端契约；分阶段 |
| ADR-S4-04 | 调整数据库类型/存储架构 | 不换引擎：SQLite/Desktop、PG/Web、File/CLI；Redis/Arq 仅 Web 可选 |
| ADR-S4-05 | 保留 PDF | 以可选隔离组件保留（`ISOLATE/DEFER`），不进 EPUB 最小核心；去留待定 |
| ADR-S4-06 | 保留 BabelDOC | 保留为可选外部 AGPL HTTP bridge，显式启用/进程隔离/清单签名与版本固定待批 |
| ADR-S4-07 | 裁剪 SDK/第三方开发接口 | 先冻结公开 façade 并分层；是否收缩/移除待用户决定 |
| ADR-S4-08 | 隔离非 EPUB 功能 | EPUB 一等核心；DOCX/HTML/FB2/TXT/MD 可选隔离格式适配器，不先删除 |
| ADR-S4-09 | 术语库独立化方案 | 方案 B：独立术语域 + 自有 catalog + 稳定端口（模块化单体） |
| ADR-S4-10 | 术语库—项目关联模型 | M:N link + priority/enabled/pin + override + 不可变 project_view 快照 |
| ADR-S4-11 | Provider 适配器重构 | 保留接口/路由指纹/wire 字节；加固生命周期/预算/usage/错误/取消 |
| ADR-S4-12 | 前后端通信协议 | 不换传输；契约/错误码/schema 生成/运行时校验/统一失效注册表 |
| ADR-S4-13 | 统一任务生命周期/状态机 | 共享纯状态机 + lease/fencing + 取消意图；旧状态字段兼容投影 |
| ADR-S4-14 | 性能基准与持续回归 | B0 固定夹具/Fake/故障注入/基准；先基线后优化；门禁分阶段 |

完整记录（背景证据、正反证据、影响、风险回退、待确认问题）见 [ARCHITECTURE_DECISION_RECORDS](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)；摘要见 [TECHNICAL_DECISIONS](../../reports/stage4/TECHNICAL_DECISIONS.md)。

---

## 5. 三项目标的优先顺序与理由

1. **先 B0 安全网，再 B1 翻译链路可靠性**：没有实际可运行的测试/基准/备份校验，任何大型替换都无法验收；可靠性缺陷（术语漏抽仍写检查点、账本双计/提交窗口、锁间隙、错误泄漏）数据/正确性风险最高且改动面相对有界。
2. **B2 存储能力端口与契约**：B3 调度租约/JobStore、B4 术语 catalog/迁移、B6 前端状态投影都需要稳定存储契约；同时先消掉 PG 重入/Web 删除/SQLite 时间排序等局部正确性风险（需真实 PG/SQLite 测试）。
3. **B3 调度生命周期与 Provider**：统一 Job 状态/租约/取消/恢复/配额后，导出取消/清理、Desktop 并发、Provider 取消/账本顺序才有统一落点；Provider 内部契约与 wire 字节 golden 必须先冻结再切换。
4. **B4 术语库独立化**：依赖 B2 的存储/迁移/备份基础与 B1 的抽取检查点语义；先冻结 `GlossaryQueryPort`/快照契约与 legacy 渲染字节，再做迁移/阴影/cutover；B4 未就绪前 B5/B6 不动术语调用点/UI。
5. **B5 EPUB 功能裁剪（大部分条件性）**：先做 I2 能力注册表 + 懒加载 + 类型化不可用错误与最小能力清单（行为/字节不变），依赖 B4 冻结术语接口与 B2 迁移/打包测试；PDF/BabelDOC/SDK/Web/格式去留与任何删除必须等用户决策（PD/ADR）与最小安装/打包矩阵实测。
6. **B6 前端与交互**：在 B3/B4 的 API/状态投影与 B5 能力清单冻结后切换协议/失效注册表/术语 M:N UI/错误码 UI；小型低争议修复（`chapterIssues` 失效）可先行但保持旧字段兼容。
7. **B7 架构整合与清理**：稳定发布窗口后按批准项退场旧兼容层、收紧架构边界与测试门禁，并用实际指标评估继续 Route B 或向用户申请 G 重写程序。
8. **G（整书重写）**：不是普通批次；只有门禁（G0 基线可运行、G1 缺陷复现、G2 契约冻结、G3 基准、G4 分批授权）以及 B7 评估指向重写时才立项。

详细 12 字段批次卡、依赖图（Mermaid）、首批编码任务与反目标见 [REFACTORING_BATCHES](../implementation-roadmap/REFACTORING_BATCHES.md)；一页总览见 [IMPLEMENTATION_ROADMAP](../../reports/stage4/IMPLEMENTATION_ROADMAP.md)。

**第一批真正值得开始编码的任务（需用户批准后）**：
- B0.1–B0.5、B0.7：合成 EPUB/项目/术语 fixture、FakeClient/假 HTTP、故障注入、备份导出/恢复校验、存储契约矩阵、字节/请求 golden；B0.6/B0.8 基准骨架与 D0 打包/依赖基线。
- 随后 B1.1（TD-02 术语抽取失败不写完成检查点）、B1.2（TD-03 账本 outbox/水位线与共享 tracker/崩溃测试）、B1.3（TD-10 `run_steps` 单锁与冲突检查）、B1.4（TD-28 错误脱敏）——**每个都必须先有失败/保护测试**。B1.5（TD-01 Web 安全默认）依赖 D-04 决策。
- 可在用户批准后先行的小型安全清理：B5.0 的 R-01（旧 Python EPUB 死模块，迁移有效断言到原生路径后）与 R-02（未用前端依赖，全仓复查后）；它们不依赖 PDF/SDK/Web 产品决策，但仍需批准与回归。

**现在不要做**：整体重写翻译核心；更换 SQLite/PostgreSQL/Redis 架构或引入新调度框架；未经批准删除 PDF/BabelDOC/非 EPUB/SDK/Web/术语共享语义；未经测试先改 `Storage`/调度/Provider/提示词；未经数据备份与反向导出工具先 cutover 术语库；直接 `git add/commit/push` 或执行 GitHub 解耦（见 [RISK_AND_ROLLBACK_PLAN](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)）。

---

## 6. 跨目标影响与一致性约定（Phase 4）

1. **提示词/缓存身份是共同不变量**：术语库目标要求 `render_legacy` 与现有 `render_glossary`/`render_term_notes` 逐字节一致（`glossary/rendering.py:14-66`）；Provider 目标要求默认 wire/路由指纹/事件名不变（`routing.py:107-135`）；裁剪目标要求默认核心行为与格式输出不变（B5 I2 前先固定 golden）；翻译核心改造要求提示词与成功输出字节不变。任何有意改变语义（多库共享、覆盖、标题自动入库、JSON 修复策略、空 target 回退等）必须单独 ADR/用户批准并记录缓存失效与重建成本（ADR-S4-01/14，D-05/D-06）。
2. **调度生命周期 × 术语 task pin**：B3 的任务续跑恢复必须保留 `task_id` 的术语 pin；`B4.3` 在任务启动时写 `glossary/pins/<task_id>.json`，恢复时读旧 pin；re-pin 显式事件；`glossary.backend=legacy` 回退期间旧任务继续只读旧快照。任务结束/取消后 pin 的清理与保留策略需在 B4.0 定稿（`GlossarySnapshotMissing` 必须显式报错）。
3. **存储/账本 × 调度 × Provider**：`AttemptRecord` 的 `call_id` 幂等落盘与“保存结果检查点 → 账本 outbox 提交 → 作业进度/终态”顺序，是 B1/B3 共享契约；Job 状态机与账本 outbox 都必须只增 schema、保留旧字段投影，避免三层各自二次提交。B2 提供三后端端口/事务契约后再启用 B3 租约与 B4 catalog 迁移。
4. **EPUB 裁剪 × 解析/调度/导出**：能力注册表与懒加载（B5.1 I2）先于 extras/依赖移动（I3），且不能改变默认装配下格式列表、错误码与提示词；移除/隔离 PDF/BabelDOC 必须同时评估外部服务缓存（TD-16）与导出路径；Review/Autofix 可选阶段开关需保留其数据与恢复契约，不能只隐藏 UI；Web/Desktop 宿主可选化需保留共享 `wenyi_backend` 边界测试与打包矩阵。
5. **术语独立化 × DB/缓存/Prompt**：迁移默认“一项目一 legacy 库”保留 `position` 与顺序，保证提示前缀与缓存身份不变；多库合并/override/新 sense 渲染需新 `renderer_version` 并重算受影响指纹，不能静默混入正在运行任务的快照；B4 使用独立 catalog 文件/PG `glossary_*` 表，不覆盖旧 `glossary`/`term_conflicts`；备份顺序先 catalog（含快照）再项目（含 pin），恢复逆序校验。
6. **Provider × 翻译/审校/术语注入**：Provider 改造只改传输/重试/usage/错误归一化，不改变请求 wire 与提示词；JSON 修复策略按 operation 声明（翻译/精度/术语抽取/Review/GlossaryNote 当前严格度不同，TD-24），要统一必须列出每个 operation 的接受度、缓存与输出影响；provider 不直接调用术语库或写账本，只产出 `AttemptRecord` 交编排层提交。
7. **前端 × 全部 API**：B6 依赖 B3/B4 的稳定 DTO/状态投影与 B5 的 `/capabilities` 动态派生；统一错误 envelope/错误码、事件失效/query-key 注册表、术语 M:N/冲突/历史 UI、Job/租约/导出状态投影；旧字段与旧事件至少保留一个兼容窗口（ADR-S4-12/13）。
8. **统一决策：不引入新基础设施**：不新增消息队列/调度引擎/独立术语服务/第二个数据库；不把 Rust 原生/Python/TS 拆成多发行包（除非产品决策后另行评估）；所有持久化仍按 File/SQLite/PG 分工。

---

## 7. 实施门禁、测试与风险回滚（摘要）

- **总门禁**：每批 12 字段（目标/模块/修改范围/前置/步骤/数据迁移/测试/验收/风险/回滚/完成条件/状态）见 [REFACTORING_BATCHES](../implementation-roadmap/REFACTORING_BATCHES.md)；未实际运行的测试不得计为通过；PG/Redis 集成在隔离环境执行，缺服务明确 skip/fail 而非静默；结果/env/夹具写入 `reports/stage4/` 仅限未来授权 PR。
- **测试与基准**：[TESTING_AND_BENCHMARK_STRATEGY](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md) 定义确定性夹具、FakeClient/Fake HTTP、故障注入矩阵 F-01…F-40、迁移/回滚演练、隐私约束（不读真实书籍/密钥/生产数据）与指标（延迟 p50/p95、请求/重试/usage、锁等待、pool wait、SQLite/PG 查询数、RSS/进程/线程、产物大小、打包对比、前端请求峰值/交互延迟）。**当前无基线数值**。
- **风险与回滚**：[RISK_AND_ROLLBACK_PLAN](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md) 风险 R4-01…R4-23 映射批次/ADR/TD，包含备份校验、旧数据只增不删、旧应用读新库窗口（Desktop `catalog.user_version` 升级会使旧应用拒绝打开新库，必须依赖升级前备份/上一版本安装包；PG 只增列/新迁移版本）、`glossary.backend=legacy|shadow|library` 三态回退、Shadow/反向导出、不可逆外部动作排除（Git 远端/Fork 解耦、发布签名密钥/真实付费调用需单独授权）。
- **不可做**：不得把 Backlog 决策（PDF/BabelDOC/SDK/Web/Review 默认/术语共享语义/整书重写）视为已批准；不得把 `PROPOSED` 写入代码或 PR 描述为既定；不得修改或删除用户数据/旧表/旧备份；不得读取私有书籍/生产数据做测试。

---

## 8. 必须由用户决策的问题（非 Agent 可自行决定）

**产品边界（PD/ADR）**：
1. PDF 支持去留/默认启用/是否 extras（ADR-S4-05 / PD-01）。
2. BabelDOC 与 Desktop 插件是否保留、插件信任/签名/固定版本策略（ADR-S4-06 / PD-02 / D-09）。
3. SDK/公开引擎 API 的长期承诺与收缩范围（ADR-S4-07 / PD-03）。
4. Web 部署（PG/Redis/Arq/Compose）是否保留为一等运行模式；若保留，D-04 Web 鉴权/签名 fail-closed 方案（ADR-S4-12 / TD-01）。
5. Review/Autofix 是否默认启用；Anki 导出；Desktop 更新/通知/诊断；非 EPUB 格式（DOCX/HTML/FB2/TXT/MD）保留范围与默认装配（PD-05/06/09/10）。
6. 术语共享阈值/覆盖/合并规则：库按语言对拆分？项目可绑定多库并本地覆盖？跨库冲突优先级/裁定？标题是否继续自动入库？多义项/历史是否纳入首批（ADR-S4-09/10 / PD-07 / Q-P6）。
7. 空/空白 target 的导出一致语义（D-05/TD-17）；DOCX 保真范围（D-06/TD-08）；macOS 最低版本（D-07/TD-33）；凭据 reveal UX（D-08/TD-27）。
8. 治理类（不随重构自动执行）：GitHub 解耦/Leave fork network（D-01/D-02）、发布/文档/更新通道（D-03）、Issues/分支保护（D-10）、Stage 4/后续文档提交（D-11）、是否另建 `docs/engineering`（D-12）。

**技术与验收决策**：
9. 是否接受 Route B 作为翻译核心路线，允许各批次分阶段开关与较长维护窗口；是否授权 G 门禁条件（ADR-S4-01）。
10. 是否接受统一 Job 状态/租约/取消模型与 `grace_seconds`/心跳/并发上限参数（由 B0/B3 基准后定值，但方向需批准；ADR-S4-02/13）。
11. 是否接受“不换数据库引擎”与 Storage 能力端口分阶段迁移；是否接受 Desktop catalog 升级后的回滚方式（备份/旧安装包；ADR-S4-03/04）。
12. Provider 支持范围、推理/可见 token 预算语义、连通性探活是否计费/记账（ADR-S4-11，Q-15/Q-16）。
13. 性能回归门禁阈值、CI 资源与隔离 PG/Redis/打包/WebView 测试投入（ADR-S4-14）。

> 上述问题的当前状态全部为“待定”；每个问题的影响/选项/证据见 [ARCHITECTURE_DECISION_RECORDS](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)、[UNRESOLVED_QUESTIONS](../../reports/stage4/UNRESOLVED_QUESTIONS.md)、Stage 3 [DECISIONS_AND_OPEN_QUESTIONS](../decisions/DECISIONS_AND_OPEN_QUESTIONS.md)。
> 未获批准前，本规划不授权任何业务代码/配置/DB/依赖/测试改动、数据迁移或 Git 写操作。

---

## 9. Stage 4 交付与验证

- **28 篇 Stage 4 新文档**（6 份最终报告 + 总规划 + 6 可靠性/DB/调度/Provider/重写可行性 + 4 EPUB 裁剪 + 6 术语库 + 5 目标架构/ADR/路线/风险/测试）与既有 50 篇维护文档，共 **78 篇**；详见 [DOCUMENTATION_INDEX](../../reports/stage4/DOCUMENTATION_INDEX.md)。
- 机器检查（文件数/相对链接/头部/围栏/敏感模式/临时路径/归档哈希/Git 状态/OpenCode VCS 面板）与限制记录在 [VALIDATION_REPORT](../../reports/stage4/VALIDATION_REPORT.md)；Stage 4 最终状态 **`PASS_WITH_REVIEW`**（规划完整，关键决策待用户批准、运行时数据待验证）。

---

## 10. 事实 / 推断 / 未知

- **事实（`VERIFIED` 静态源码/配置）**：当前架构、调用链、锁/事务/检查点/usage/调度/Provider/格式/术语耦合与上述关键问题均已在 Stage 3/4 文档给出相对路径+符号+近似行；文档交付/链接/归档/Git 只读与面板状态由 Stage 4 验证报告记录；本阶段未修改代码/配置/数据、未运行测试/服务。
- **推断（`INFERRED`）**：性能/内存/锁竞争/恢复延迟/用户可见触发频率、移除依赖后的打包体积收益、裁剪对实际使用者的影响、术语迁移对翻译质量/成本的影响；均需按 Q/A/B0 测试和用户决策验证。
- **未知（`UNKNOWN`）**：真实模型/供应商的 usage/推理 token/截断/JSON 分布；真实 PostgreSQL/Redis/Desktop 并发与恢复时序；真实打包 WebView/安装器/备份恢复；用户现有项目/术语数据规模与分布（不读取私有数据）；用户对上述 13 类决策的选择。
