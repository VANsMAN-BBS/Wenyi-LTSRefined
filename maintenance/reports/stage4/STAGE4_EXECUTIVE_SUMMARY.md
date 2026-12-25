# Stage 4 执行摘要（STAGE4_EXECUTIVE_SUMMARY）

> 状态：Stage 4 最终报告（静态源码复核 + 架构决策建议 + 实施总规划；本阶段未修改业务代码/提示词/算法/配置/依赖/DB/测试，未运行测试/构建/外部服务）
> 基线：`main` @ `f85d2229c37d711279e8842bca492f32453d5e64`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有决策、路线、批次、裁剪/隔离结论均为 `PROPOSED`（待用户批准，**不是已实施事实**）
> **Stage 4 最终状态：`PASS_WITH_REVIEW`** —— 三项目标的源码复核、架构决策建议、目标架构与可执行路线已完整交付；关键技术/产品选择仍为 `PROPOSED` 待你批准，运行时性能/恢复结论待后续隔离环境实际测试（见 [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md)、[UNRESOLVED_QUESTIONS.md](UNRESOLVED_QUESTIONS.md)、[VALIDATION_REPORT.md](VALIDATION_REPORT.md)）

---

## 1. 阶段交付一览

| 类别 | 数量 | 入口 |
| --- | ---: | --- |
| Stage 4 新增文档 | 28 篇 | 本报告、[TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md)、[IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md)、[UNRESOLVED_QUESTIONS.md](UNRESOLVED_QUESTIONS.md)、[VALIDATION_REPORT.md](VALIDATION_REPORT.md)、[DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md)，以及规划/审计/知识文档（见 §1.1） |
| 维护文档总数 | 78 篇 | 既有 50 篇 Stage 1–3 文档保持原文；全库索引见 [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md) |
| 必需 Mermaid 图 | 8 类均覆盖 | 当前/目标架构、请求时序、DB/调度关系、术语 ER、项目↔术语库 M:N、裁剪依赖图、批次依赖图（位置见 §1.2） |
| 代码/数据/Git 写操作 | 0 | 未修改业务源码/配置/测试/依赖/DB；未 `git add/commit/push`；`maintenance/` 为未跟踪工作区资料 |

### 1.1 新增文档地图

- **总体决策**：[MASTER_REFACTORING_PLAN.md](../../planning/refactoring/MASTER_REFACTORING_PLAN.md)（三目标总纲与推荐）。
- **翻译核心可靠性**：[TRANSLATION_CORE_RELIABILITY_AUDIT.md](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)、[REQUEST_RESPONSE_LIFECYCLE_AUDIT.md](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)、[DATABASE_BLOCKING_AND_ACCESS_AUDIT.md](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)、[TASK_SCHEDULING_REDESIGN.md](../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md)、[PROVIDER_LAYER_REDESIGN.md](../../planning/refactoring/PROVIDER_LAYER_REDESIGN.md)、[TRANSLATION_REWRITE_FEASIBILITY.md](../../planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md)。
- **EPUB 聚焦与裁剪**：[EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md)、[FEATURE_PRUNING_MATRIX.md](../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md)、[DEPENDENCY_REMOVAL_IMPACT.md](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md)、[OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md)。
- **术语库独立化**：[GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)、[GLOSSARY_TARGET_ARCHITECTURE.md](../../planning/glossary/GLOSSARY_TARGET_ARCHITECTURE.md)、[GLOSSARY_DATA_MODEL.md](../../planning/glossary/GLOSSARY_DATA_MODEL.md)、[GLOSSARY_PROJECT_RELATIONSHIP.md](../../planning/glossary/GLOSSARY_PROJECT_RELATIONSHIP.md)、[GLOSSARY_MIGRATION_PLAN.md](../../planning/glossary/GLOSSARY_MIGRATION_PLAN.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN.md](../../planning/glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md)。
- **综合架构与实施**：[TARGET_ARCHITECTURE.md](../../knowledge/architecture/TARGET_ARCHITECTURE.md)、[ARCHITECTURE_DECISION_RECORDS.md](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)、[REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)、[RISK_AND_ROLLBACK_PLAN.md](../../planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)、[TESTING_AND_BENCHMARK_STRATEGY.md](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)。

### 1.2 必需图表位置（均可渲染的 Mermaid 源码）

| 图 | 位置 |
| --- | --- |
| 当前架构图 | [TARGET_ARCHITECTURE.md](../../knowledge/architecture/TARGET_ARCHITECTURE.md)（当前 vs 目标）、[EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md) §3 |
| 目标架构图 | [TARGET_ARCHITECTURE.md](../../knowledge/architecture/TARGET_ARCHITECTURE.md) §3–§5、[MASTER_REFACTORING_PLAN.md](../../planning/refactoring/MASTER_REFACTORING_PLAN.md) §4 |
| 翻译请求完整时序图 | [REQUEST_RESPONSE_LIFECYCLE_AUDIT.md](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)（当前生命周期 + PROPOSED 加固执行器）、[PROVIDER_LAYER_REDESIGN.md](../../planning/refactoring/PROVIDER_LAYER_REDESIGN.md) §3 |
| 数据库访问与任务调度关系图 | [DATABASE_BLOCKING_AND_ACCESS_AUDIT.md](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md) §7、[TASK_SCHEDULING_REDESIGN.md](../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md) |
| 术语库独立化 ER 图 | [GLOSSARY_DATA_MODEL.md](../../planning/glossary/GLOSSARY_DATA_MODEL.md) §2（3 张：目标 ER/关系）、[GLOSSARY_TARGET_ARCHITECTURE.md](../../planning/glossary/GLOSSARY_TARGET_ARCHITECTURE.md) |
| EPUB 项目↔术语库多对多图 | [GLOSSARY_PROJECT_RELATIONSHIP.md](../../planning/glossary/GLOSSARY_PROJECT_RELATIONSHIP.md) §1/生命周期 |
| 功能裁剪依赖图 | [DEPENDENCY_REMOVAL_IMPACT.md](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md) |
| 重构批次依赖图 | [REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md) §2、[IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md) |

> 所有图由静态源码/设计重建，不是运行时 trace；Mermaid 语法人工检查、未用渲染器渲染（`INFERRED` 验证边界）。

---

## 2. 当前系统与三目标核心结论

### 2.1 目标 A：翻译核心最值得优先修复的五个问题（`VERIFIED` 代码事实 / 影响 `INFERRED`）

| 排名 | 风险 ID | 问题（含源码证据） | 现有/待补验证 | 候选批次 |
| --- | --- | --- | --- | --- |
| 1 | R-01 / TD-02 | 术语抽取 provider/解析失败被 `default=[]` 吸收（Gemini 安全拦截 `RuntimeError` 也在内），仍写 `batch_glossary_extracted` 检查点，续跑不再重抽（`glossary_extractor.py:118`、`steps/agents/base.py:39-45,162-179`、`translation.py:549-583`） | 现有测试未直接断言；需 FakeClient 429/超时/坏 JSON/安全拦截→检查点回归（Q-02） | B1 |
| 2 | R-02 / TD-03 | 用量账本共享 `UsageTracker` 两个活跃 coordinator 交错 flush 可能重复计费；`prepare_usage_commit`→checkpoint 间异常窗口有丢账/重放风险（`runtime_usage.py:31-81`、`runtime.py:36-55`、`run_store.py:722-768`）；另 `max_requests` 按 attempt 计数，截断/空/安全拦截在 usage 记账后才校验（`_openai_compatible.py:250-274`、`gemini.py:287-316`） | 现有 `test_runtime_usage.py` 未覆盖共享 tracker；需交错 flush/崩溃注入/三后端契约（Q-01） | B1 |
| 3 | R-03 / TD-10 | `Orchestrator.run_steps` 在 translate `run()` 释放书锁后重新取锁才做 review/assemble（`orchestrator.py:232-281`）；标准/精度批次与 Autofix 整章回写（`translation.py:432-460`、`autofix_publish.py:46-88`）在并发编辑/第二写者下可能覆盖 | 需枚举全部 `state_lock` 写者并做双写者并发测试（Q-05）；写覆盖可达性 `UNKNOWN` | B1 |
| 4 | R-05 / TD-14 | 导出取消非抢占（`asyncio.shield` 等待完成）、失败/取消私有 `<exports>/<id>/` 不清理（`execution/exporting.py:56-58,99-109,122-131`）；Desktop supervisor 暂停/停止直接 `child.kill()`（`execution/process.py:113-128`） | 需慢渲染/取消/超时注入断言槽位释放与目录清理（Q-10 相关） | B3 |
| 5 | R-06 / TD-13 | Desktop 每个 workflow 直接 `asyncio.create_task` 无全局并发上限（`local_runtime.py:242-272`）；每子进程独立 SQLite 连接且每次新连接触发 `quick_check`（`sqlite.py:174-201,276-316`），多项目并跑资源/写锁放大 | 需临时数据根 N=1/2/4/8 并发压测与关停期限验证（Q-10 扩展） | B3 |

> 若优先审校正确性，可用 R-07（Review 恢复可能选中旧失败轮，`review/run_store.py:407-441`）替代第 5 项；详见 [TRANSLATION_CORE_RELIABILITY_AUDIT.md](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md) R-01…R-20。

### 2.2 目标 B：EPUB 产品边界与裁剪结论

- **保留核心/共享能力**：翻译核心流水线、EPUB 原生读写/编辑原语、`models/text/markup/alignment`、Storage、上下文/摘要、术语核心、Provider 抽象、i18n 多语言资源、CLI、公开 SDK façade（先冻结分层）、共享 UI（若保留 GUI 之一）为 `KEEP`。
- **隔离/延后**：PDF（MinerU 摄取、BabelDOC 桥/回填/拼版、Desktop 插件）、DOCX/HTML/FB2/TXT/MD、富编辑工作区、Review/Autofix（作为可选阶段）、Anki、Web 部署栈、Desktop 更新/通知/诊断、可选 Provider 适配器为 `ISOLATE/DEFER`；**保留不等于默认启用，也不是已批准**。
- **可安全清理候选（需批准）**：5 个旧 Python EPUB 死模块（`formats/ingest/{epub_contexts,epub_toc,epub_package}.py`、`formats/assemble/{epub_navigation,epub_presentation}.py`；物理行约 826，Stage 3 非空行口径 4 主模块 613 + `ingest/epub_package.py` 106 = 719；注意 `formats/assemble/epub_package.py` 是活代码）、前端未使用依赖（`zod`/`react-hook-form`/`@hookform/resolvers`/`react-dropzone`）、上游绑定的技能/工作流守卫/默认更新源（治理类）。任何删除前先迁移有效测试断言与全仓复查。
- **关键实现约束**：`formats/documents.py:30,35-36`、`formats/assemble/writer.py:32`、`formats/ingest/segmenter.py:18`、`routers/glossary.py:14` 的急切导入会在默认 EPUB 路径加载 PDF/BabelDOC/Anki；必须先做“能力注册表 + 懒加载 + 类型化不可用错误”，再按用户决策移动依赖到 extras；`/capabilities` 目前是静态格式列表（`routers/configuration.py:36-47`）。删除格式/Rust 模块**不会自动缩小单个 Rust cdylib**，收益必须构建后实测。

### 2.3 目标 C：术语库现状与目标

- **现状最大缺陷**：术语表是每项目/每书的附属存储（CLI `run_dir/glossary.db`、Desktop `state.sqlite3` 表、Web PG `glossary`/`term_conflicts`），项目删除即失去；`source` 单主键且只有一个 `target`，无独立 library/多义项 sense/多语言库/项目关联/优先级/覆盖；无改动审计/版本历史（仅 `updated_at` 与冲突记录）；`resolve_term` 与 `mark_conflicts_resolved` 分离非原子；`update_term` 仅在 SQLite/PG 适配器存在、File 缺少，人工编辑语义跨端分叉；导入返回 `imported=len(terms)` 未区分冲突/未变化；`load_terms_readonly` 文档字符串与实现不符（声称 `immutable=1`，实际普通临时副本）；PG `open_conflicts` 返回列少于 SQLite；标题自动写入术语表（长标题可能污染提示）；`all_terms` 顺序依赖插入 `rowid` 且工作区重排影响提示前缀缓存；硬编码 `"ja"` 读音。完整证据见 [GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md) G-01…G-17。
- **推荐**：方案 B —— 模块化单体中的独立术语域 + 自有 catalog 存储（CLI/Desktop 独立 `catalog.sqlite3`，Web PG `glossary_*` 表）+ 稳定端口；不新增独立服务/新数据库；详见 §4.3。

---

## 3. 架构路线比较与明确推荐

### 3.1 翻译核心：A 渐进修补 / B 保留成熟组件 + 有界替换 / C 整体重写

| 路线 | 可解决问题 | 复用/替换 | 数据迁移/成本/风险 | 结论 |
| --- | --- | --- | --- | --- |
| A 仅补丁 | 局部缺陷（部分 TD-02/03/10/13/14 等） | 全保留；改动小 | 成本低；但结构性契约缺失（锁缝/账本无幂等/调度语义分散）会继续产生同类问题 | 不推荐单独采用；作为 B 的第一阶段 |
| **B 保留 + 有界重构（推荐）** | 账本/调度/取消/恢复/Provider/存储契约/术语域/裁剪等结构性问题 | 保留公开模型、格式/回填、Prompt/步骤协议、现有数据格式；替换/重构编排协调/事务/账本/Provider 内层/术语域/能力边界 | 中；逐批开关/兼容读/回滚；旧应用读新库窗口需备份/旧安装包（Desktop catalog）；测试/基准先建 | **推荐（`PROPOSED`）**；当前证据最匹配 |
| C 整体重写 | 设计层问题（若被证实） | 需重建绝大多数兼容面 | 高；作废大量现有测试/格式/缓存/用户数据兼容；无法证明收益，冻结窗口长 | 仅作为门禁触发、独立预算/批准的 G 程序；当前证据不足 |

**是否需要重写才能彻底解决？** 需按“有界替换/重构”处理的是：任务调度内核（生命周期/租约/取消/恢复分散在 Web/Desktop）、数据库访问层（宽 `Storage`+路径属性+三后端差异）、Provider 内层（传输/重试/usage/错误契约分散）、术语库领域（从项目附属表变为独立 catalog 域）、可选组件边界（急切导入/静态能力清单/宿主与打包混写）。**不需要**重写公开模型/文本/格式回填/Prompt/步骤协议等已被不变量与测试固化的资产。

**整体重写证据评估**：目前**没有充分证据**支持整体重写翻译核心；缺少的关键证据包括：可在隔离环境实际运行的测试/故障注入基线（Q-01/Q-02/Q-05 等复现）、真实 PG/Redis/Desktop 并发/恢复时序、基准（延迟/内存/导出/锁等待）证明结构而非局部缺陷、格式/模型质量问题的设计层根因证据、以及用户放弃现有数据/缓存兼容的明确决定。只有这些证据命中 [TRANSLATION_REWRITE_FEASIBILITY.md](../../planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md) §6 的门禁（如 T-1…T-6）并获用户批准，才启动独立 G 重写程序。

### 3.2 三个目标的方案选择

- A：Route B 翻译核心；调度在现有宿主内分阶段替换内核（不换 Arq/LocalRuntime/新框架）；Provider 保留接口/指纹/wire，加固内层；数据库访问层做能力端口/仓储/工作单元，不更换 DB 引擎。
- B：EPUB 为核心，默认核心不做功能删除；先能力注册表+懒加载，再按用户决策做 extras/可选阶段/隔离；删除仅限批准的安全候选；共享底层能力不误删。
- C：术语库方案 B（独立领域模型 + catalog 存储 + 端口），M:N `glossary_project_link` + override + 不可变快照 + task pin；迁移采用 `legacy → shadow → library` 三态与反向导出回滚工具。

---

## 4. 三个目标方案比较（摘要）

> 完整比较、证据与风险见各专项文档；本节给出决策所需的最短结论。

### 4.1 术语库三方案

| 维度 | A 在现有每项目表内解耦 | **B 独立术语域 + 自有 catalog/端口（推荐）** | C 独立进程/独立服务 |
| --- | --- | --- | --- |
| 独立长期资产（项目删除仍存活） | 部分（副本易漂移） | 满足（库/快照/审计与项目生命周期解耦） | 满足 |
| M:N/多库优先级/覆盖 | 需在各项目副本同步，规则分散 | 原生 link + override + 快照合并 | 同 B，但跨进程 |
| 维护/部署 | 初期低、长期高（复制逻辑） | 中：新增领域包与三适配器，去重后净复杂度降低 | 高：多进程/服务/升级/监控 |
| 单用户离线适配 | 好 | 最好（SQLite 本地/PG Web，无新进程） | 差（Desktop/CLI 需托管服务） |
| 迁移风险 | 最低但目标不完整 | 中：需备份、影子窗口、反向导出；分阶段可回退 | 高：网络/补偿/双写复杂 |

**推荐 B**（`PROPOSED`）；C 只有在未来出现第二进程/多客户端并发直连需求时才考虑，且 B 的端口边界使该演进可逆。

### 4.2 实现“一个术语库关联多个项目、一个项目关联多个术语库”

- 关联实体 `glossary_project_link`：主键 `(project_id, library_id)`；字段 `priority`（数值小者优先）、`enabled`、`pin_policy=follow|pinned`、`pinned_snapshot_id`、`merge_policy=priority`、创建/更新时间。`project_id` 是各平台稳定标识（Desktop `pid`、CLI 在 catalog 的项目登记 ID、Web projects id）；**不建指向项目表/项目目录的级联外键**。
- 项目级覆盖 `glossary_project_override`（`replace/suppress/add`，按 `source_key`）与 link 一起构成项目视图输入；多库在同一 `source_key` 上 target 不同不丢弃，高优先级库进入主行、其余写入 `glossary_snapshot_conflict`/`glossary_conflict(kind='cross_library')` 供裁定；合并顺序固定 `(priority ASC, library_id ASC)`，override > 库优先级 > 默认 sense > 库内 `position`；`add` 追加末尾。
- 合并不是每次查询动态拼装，而是**构建不可变 `project_view` 快照**（内容寻址 `digest`）；翻译/标题/精度/Review/Autofix 任务启动时写 `glossary/pins/<task_id>.json`（`snapshot_id/digest/renderer_version`），运行期只读固定快照；续跑读旧 pin，显式 re-pin 才切换；pin 指向缺失快照报 `GlossarySnapshotMissing`。
- 查询在 `GlossaryQueryService` 封装：按项目取有效快照、按库管理分页、批量 `get_terms(sources)`、`match_text/match_many`、`render_legacy`；消费方不再直接读 `Storage` 术语方法。

### 4.3 如何保证术语库长期独立存在

- 存储分离：CLI 独立 catalog 文件（`config.state_dir/glossary/catalog.sqlite3` 草案，可由配置覆盖）、Desktop 独立 `<workspace>/glossary/catalog.sqlite3`（与项目目录/catalog 分开）、Web 独立 `glossary_*` 表（不借用项目 legacy 表）；库/术语/快照/审计归属 `library_id`，不含指向项目目录的外键。
- 生命周期：删除项目只清理 `glossary_project_link`/`glossary_project_override`/pin（幂等 `detach_all`），库/快照/审计保留；删除库默认被绑定拒绝（`force` 才解除 link，且先归档/软删保留墓碑）；术语/义项软删可恢复；历史与快照不可变；硬删需显式清理并在保留期满后单独批准。
- 迁移/备份/恢复：`glossary.backend=legacy|shadow|library`；迁移只增表/文件，不修改/删除旧 `glossary`/`term_conflicts`/`glossary.db`；先备份并演练，回填幂等，对账 100% 与 `render_legacy` 逐字节一致，`shadow` 期零阻断差异且无 `sync_gap` 才允许用户批准 cutover；cutover 前必须实现并演练 `export_project_views_to_legacy`；恢复顺序先 catalog（含快照）再项目（含 pin）；损坏/备份恢复/导出格式（`.wenyi-glossary.json`/CSV）支持长期维护。

### 4.4 裁剪后预计减少的依赖/模块/维护负担（定性，不虚报数字）

- **可量化收益（待用户批准后实施并测量）**：R-01 删除旧 Python EPUB 死模块（5 文件约 826 物理行/719 非空行口径）、R-02 移除 4 个前端未用依赖；PDF 若隔离为 extras，可将 `pypdf`/`latex2mathml`/`markdown-it-py`/`mdit-py-plugins` 从默认 Core 运行时依赖移出；BabelDOC 插件若不保留则移除插件下载/解压/启动/更新/缓存清理代码与上游仓库绑定；Web 若不再保留则移除 FastAPI/PG/Redis/Arq/Docker 维护面（及对应测试/部署）；Anki/可选阶段可懒加载减少默认导入。**实际体积/启动/内存收益必须用打包产物与基准测量**（B0.8/D0、B5.3），当前无数字。
- **不能直接量化/不一定减少**：单个 Rust `_epub_native` cdylib 不会因删除 DOCX/FB2/PDF 顶层代码而自动变小（需 cargo feature/构建拆分，另有兼容测试成本）；PyInstaller CLI 的 `--collect-all`、Desktop sidecar 当前仍会收集 Core 全部依赖，需打包矩阵实测；共享 `bs4`/`markup`/`text`/`i18n`/Storage/Provider 抽象等**不应为减行数删除**；SDK façade 与内部公开名称同包，拆离/移除会牵连 `pipeline` 与测试，收益需先解耦。
- **待用户决策（阻塞进一步裁剪）**：PDF、BabelDOC/插件、非 EPUB 格式、Review/Autofix 默认值、Anki、SDK、Web 去留/默认装配、Provider 集合（PD-01…PD-10 ↔ ADR-S4-05/06/07/08/11/12）。

---

## 5. 实施顺序与第一批任务

- **批次顺序**：B0 基础保障 → B1 翻译链路可靠性 → B2 数据库与数据访问 → B3 任务调度与 Provider 架构 → B4 术语库独立化 → B5 EPUB 功能裁剪 → B6 前端与交互 → B7 架构整合与清理；G（整书重写可行性）为门禁触发的独立程序，默认不启动。B2 与 B3/B4 存在文件/契约先后依赖；B5 强条件依赖用户产品决策与 B4 接口冻结；B6 依赖 B3/B4/B5 契约。详见 [MASTER_REFACTORING_PLAN.md](../../planning/refactoring/MASTER_REFACTORING_PLAN.md) §5、[IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md)、[REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)。
- **第一批真正值得开始编码的任务（需批准）**：
  1. **B0 安全网**（S4-B0-01…08）：合成 EPUB/项目/术语 fixture、脚本化 FakeClient/假 HTTP、故障注入、状态导出/备份校验、指标、基准采集器、三后端存储契约骨架、模型可见请求/缓存身份 golden、D0 依赖/导入/打包基线。
  2. **B1 可靠性与安全**（先红后绿）：S4-B1-01 术语抽取失败不写完成检查点（TD-02）；S4-B1-02 账本幂等 outbox/水位线与共享 tracker/崩溃窗口修复（TD-03）；S4-B1-03 `run_steps` 单锁与章节保存冲突检查（TD-10 第一步）；S4-B1-04 错误脱敏（TD-28）；S4-B1-05 Web 安全默认（TD-01，**依赖你批准 D-04**）；S4-B1-06 Review 结果/恢复矩阵测试基线（TD-26，仅测试）。
  3. **可提前的低风险安全清理（B5.0，需批准）**：R-01 旧 Python EPUB 死模块（先迁移有效断言到原生路径）、R-02 未使用前端依赖（全仓复查后）；不依赖 PDF/SDK/Web 决策。
- **反目标**：不要先整体重写/换框架/换 DB；不要先删 PDF/BabelDOC/SDK/Web/非 EPUB/Review 等未获批功能；不要无基线做性能优化；不要先做 M:N UI 或切术语读写权威；不要先做协议 v2；不要跨批并行改热点文件（`storage/*`、`translation.py`、`orchestrator.py`、`client.ts`、迁移/锁文件）。

---

## 6. 必须先由用户决策的问题（Agent 不得自行决定）

**产品方向/不可逆**：
1. PDF/MinerU 是否保留、默认启用还是 extras（PD-01/ADR-S4-05）。
2. BabelDOC 与 Desktop 插件是否继续支持、插件清单签名/固定版本策略（PD-02/ADR-S4-06/D-09）。
3. SDK/公开引擎 API 长期保留范围（PD-03/ADR-S4-07）。
4. Web 是否为长期一等运行模式；若保留，D-04 Web 鉴权/队列签名是否默认 fail-closed（PD-04/ADR-S4-12/TD-01）。
5. 非 EPUB 格式（DOCX/HTML/FB2/TXT/MD）支持范围、DOCX 保真（D-06/TD-08）、空 target 语义（D-05/TD-17）（PD-06/ADR-S4-08）。
6. Review/Autofix 默认是否开启、Anki、Desktop 更新/通知/诊断、支持 Provider 集合、macOS 最低版本（PD-05/08/09/10、D-07/TD-33）。
7. 术语库共享语义：按语言对拆分？项目绑定多库/本地覆盖？跨库冲突裁定？标题是否自动入库？多义项/历史是否进首批？（PD-07/ADR-S4-09/10）。
8. 治理类单独授权：GitHub 本地/远端解耦（D-01/D-02，Leave fork network 不可逆）、发布/签名/文档/更新渠道（D-03）、Issues/分支保护（D-10）、文档提交（D-11）、是否另建 `docs/engineering`（D-12）。

**技术与验收**：
9. 是否接受 Route B 及较长可回退节奏；是否授权门禁触发后的独立重写评估（ADR-S4-01）。
10. 是否接受统一 Job 生命周期/租约/取消模型及初值参数（由 B0/B3 基准定值；ADR-S4-02/13）。
11. 是否确认“不更换数据库引擎”并接受 Storage 能力端口分阶段迁移与 Desktop catalog 升级后回滚方式（ADR-S4-03/04）。
12. Provider 预算/推理 token 语义、连通性探活是否计费、JSON 修复策略是否改变（ADR-S4-11/Q-15/Q-16）。
13. 性能/基准阈值、回归门禁、隔离 PG/Redis/打包/WebView 测试投入（ADR-S4-14）。

> 所有问题当前均为“待定”；选项/证据/影响见 [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md)、[ARCHITECTURE_DECISION_RECORDS.md](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)、[UNRESOLVED_QUESTIONS.md](UNRESOLVED_QUESTIONS.md)；未获批准前不授权任何实现/迁移/删除/Git 写操作。

---

## 7. 验证与限制（`PASS_WITH_REVIEW` 的依据）

- **已完成的只读/静态验证**：全部 78 篇文档的结构/相对链接/代码围栏/证据标记/敏感模式/临时路径检查；归档 8/8 哈希；Git 仅 `?? maintenance/`、未暂存/未提交；OpenCode Changes/Review 面板 VCS 状态与 `rune.open_diff` 复验（记录与最终数字见 [VALIDATION_REPORT.md](VALIDATION_REPORT.md)）。
- **未执行（设计边界，不得声称通过）**：任何测试/构建/打包/前端 E2E/真实 PG·Redis/真实模型/供应商/MinerU/BabelDOC/WebView；任何性能/延迟/内存/体积数字；任何数据迁移/回滚演练；任何代码/配置/依赖/DB 修改。
- **验证边界与未知**：真实模型请求/usage/推理 token/截断/JSON 分布、真实 PG/Redis 并发/恢复、Desktop 打包/WebView、用户现有数据规模与术语迁移成本等均为 `UNKNOWN`，见 [UNRESOLVED_QUESTIONS.md](UNRESOLVED_QUESTIONS.md) 与 [TESTING_AND_BENCHMARK_STRATEGY.md](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)。
- **为什么是 `PASS_WITH_REVIEW` 而不是 `PASS`/`BLOCKED`**：三份核心审计与全部方案/路线已完成且有源码证据（非 BLOCKED）；但全部关键架构/产品决策仍是 `PROPOSED` 待用户批准、关键运行时假设未经测试（不能称完全 PASS）。获批并完成 B0/B1 实测后可按实际证据更新状态。

---

## 8. 事实 / 推断 / 未知

- **事实（`VERIFIED`，静态源码/配置/文档事实）**：上述关键代码机制、路径/符号/近似行号与既有测试存在性；Stage 4 交付物/验证/面板状态；本阶段零业务代码/数据/Git 写操作。
- **推断（`INFERRED`）**：风险可达性/用户影响、方案收益与成本、批次工作量、隔离/依赖移除后的打包收益、性能瓶颈方向；均需按测试与基准验证。
- **未知（`UNKNOWN`）**：真实模型/供应商行为与用量/推理预算、真实 PostgreSQL/Redis/Desktop 并发与恢复、真实打包 WebView、用户数据规模与共享需求、用户决策选择。

---

## 9. 最终汇报 13 问直答

> 以下为对用户“最终汇报要求”逐问的直接回答；证据/细节链接见各答案后文档，全部方案为 `PROPOSED`、未获批准、未实施。

1. **当前翻译核心最值得优先修复的五个问题是什么？**  
   ① 术语抽取失败被静默当成空结果并写完成检查点（R-01/TD-02，`glossary_extractor.py:118`、`base.py:39-45,162-179`、`translation.py:549-583`）；② 用量账本共享 tracker 双协调器重复计费/提交窗口丢账，及 usage 先记账后截断/空/安全校验、`max_requests` 按 attempt 计数（R-02/TD-03，`runtime_usage.py:31-81`、`_openai_compatible.py:250-274`、`gemini.py:287-316`、`limits.py:124-131`）；③ `Orchestrator.run_steps` 跨步锁间隙与整章回写覆盖并发编辑（R-03/TD-10，`orchestrator.py:232-281`、`autofix_publish.py:46-88`）；④ 导出取消非抢占、私有输出目录不清理、Desktop 暂停直接杀子进程（R-05/TD-14，`exporting.py:56-58,99-109,122-131`、`process.py:113-128`）；⑤ Desktop workflow 无全局并发上限，叠加每子进程连接与 `quick_check` 资源放大（R-06/TD-13，`local_runtime.py:242-272`、`sqlite.py:174-201,276-316`）。若更重视审校正确性，可将⑤换为 R-07（Review 恢复选择旧失败轮，`review/run_store.py:407-441`）。详见 [TRANSLATION_CORE_RELIABILITY_AUDIT.md](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md) §5–§6。

2. **哪些问题可能需要重写模块才能彻底解决？**  
   不是整个产品重写，而是**有界替换/重构以下边界模块**：任务调度/生命周期内核（Web/Desktop 两套状态/恢复/取消语义分散）；数据库访问层（宽 `Storage` + 路径属性 + 三后端差异）；Provider 内层传输/重试/usage/错误契约；术语库领域（从项目附属表改为独立 catalog 域）；可选组件边界（急切导入/静态能力清单/宿主与打包耦合）。公开模型/EPUB/格式回填/Prompt/步骤协议不在此列。见 §3.1、[TRANSLATION_REWRITE_FEASIBILITY.md](../../planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md) §3–§5。

3. **是否有充分证据支持整体重写翻译核心？还缺什么证据？**  
   **没有充分证据**。当前失效集中在协调/事务/锁/账本/边界契约，尚无实际运行/故障注入/基准证明这些不能在有界重构内解决；整体重写会作废公开契约、格式/Prompt 字节兼容、缓存指纹与约 3,049 个静态 Python 测试函数、现有用户数据兼容。所需额外证据：隔离环境实际测试/故障注入复现（Q-01/02/05）、真实 PG/Redis/Desktop 并发与恢复数据、性能/内存/导出基准证明瓶颈属核心结构、格式或模型质量缺陷的设计层不可修证据、或用户明确决定放弃兼容；并需通过 G0–G4 前置门与 T-1…T-6 触发条件、独立预算/批准。见 [TRANSLATION_REWRITE_FEASIBILITY.md](../../planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md) §6 与 [REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md) §4。

4. **当前数据库阻塞和加载缓慢的主要嫌疑点在哪里？哪些已证实、哪些待测？**  
   **已证实的代码机制**（静态）：SQLite 每新连接执行 `quick_check`（`sqlite.py:174-201,276-316`）；Desktop 每 workflow 独立 task/子进程/连接且无全局并发上限；PG 连接池配置偏小/同步 DB 调用可能阻塞事件循环（`db/pool.py:18-31`、`job_service.py:48-81`）；`start_job` 持 `project_write` 跨 `await enqueue`（`job_service.py:48-73`）；整章 JSON 写放大（`translation.py:441-444`、`sqlite.py:609-769`、`storage_pg.py:390-496`）；每批至少两次 `state_lock` 的用量两阶段提交（`runtime_usage.py:46-81`）；PG session advisory 锁阻塞不可取消/跨实例同线程重入风险（`storage_pg.py:98-130`）；长 workflow/导出占用专用 PG 连接（`storage_pg.py:86-96`）；SQLite WAL+`synchronous=FULL`；删除/导出清理不完整。**仅待测**（Q-DB-01…15）：上述各项实际延迟/等待/死锁/连接/峰值/放大倍数均 `UNKNOWN`，需按 [DATABASE_BLOCKING_AND_ACCESS_AUDIT.md](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md) §8–§9 在合成库/临时数据根/隔离 PG·Redis 实测；另 Q-DB-11（SQLite 本地偏移时间戳排序）是正确性而非性能嫌疑。**没有任何实测耗时/吞吐数字**。

5. **EPUB 产品中哪些功能可以删除，哪些应独立隔离？**  
   - **REMOVE 候选（必须先获批准、迁移断言/全仓复查；当前不删）**：5 个旧 Python EPUB 死模块（`ingest/{epub_contexts,epub_toc,epub_package}.py`、`assemble/{epub_navigation,epub_presentation}.py`；`assemble/epub_package.py` 是活代码勿删）、`packages/ui` 4 个未用依赖（`zod`/`react-hook-form`/`@hookform/resolvers`/`react-dropzone`）、上游绑定的技能/工作流守卫/默认更新源（治理类）。  
   - **ISOLATE / DEFER**：PDF（MinerU）、BabelDOC + Desktop 插件、DOCX/HTML/FB2/TXT/MD、富编辑工作区、Review/Autofix（可选阶段）、Anki、Web 部署栈、Desktop 更新/通知/诊断、可选 Provider 适配器；保留能力但移出默认核心路径/默认安装。  
   - **KEEP**：EPUB 原生读写/编辑、翻译流水线、共享 `models/text/markup/alignment/i18n`、Storage、术语核心、Provider 抽象、CLI、公开 SDK façade、共享 UI（若保留 GUI）。任何删除/默认关闭均需你决定；名称含 PDF/SDK 不等于可删，共享底层与急切导入必须按 [EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md)、[FEATURE_PRUNING_MATRIX.md](../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md) 处理。

6. **裁剪后预计能减少哪些依赖、模块和维护负担？哪些收益暂时无法量化？**  
   - **可列出但须测量/批准后实施**：删除 R-01 可少 5 个旧模块（约 826 物理行；非空行口径 719）与专属测试/引用；R-02 可移 4 个前端包及其锁文件传递依赖；PDF 若隔离为 extras，可把 `pypdf`/`latex2mathml`/`markdown-it-py`/`mdit-py-plugins` 移出默认 `wenyi-core` 运行时依赖；BabelDOC 插件若不保留可除去下载/解压/启动/更新/清理代码与上游仓库耦合；Web 若不留可除去 FastAPI/PG/Redis/Arq/Compose 维护面；Anki/可选阶段懒加载可减少默认导入；`openai`/`google-genai` 目前已懒加载，移除对应 Provider 才可移依赖。  
   - **暂时无法量化/不一定减少**：打包体积/启动时间/内存/安装大小必须按 B0.8 D0 与 B5.3 实测；单个 Rust `_epub_native` cdylib 不会因删格式源码自动变小（需 cargo feature/构建拆分）；PyInstaller CLI 当前 `--collect-all` 与 Desktop sidecar 仍收集 Core 全部依赖；共享 `bs4`/`html5ever`/`lxml`（实际必要性 `UNKNOWN`）/markup/text/i18n 不可误删；SDK 与内部公开名称同包，收缩/拆包成本待解耦评估。当前**无任何 MB/耗时/内存数字**，不得虚报；见 [DEPENDENCY_REMOVAL_IMPACT.md](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md) §6。

7. **术语库目前最大的架构缺陷是什么？**  
   术语表是每项目/每书的附属数据（CLI `run_dir/glossary.db`、Desktop `state.sqlite3`、Web `glossary`/`term_conflicts`），随项目删除消失；`source` 单主键且仅一个 target（无独立 library/多义项 sense/多语言库/项目 M:N/优先级/覆盖）；无版本改动审计；冲突解决与人工编辑跨后端不一致（File 无 `update_term`、`resolve_term` 与 `mark_conflicts_resolved` 分离）；PG `open_conflicts` 列/UPSERT 语义与 SQLite 差异；标题自动入库污染；`all_terms` 顺序与工作区重排影响提示前缀缓存；`load_terms_readonly` 注释与实现不符；`ja` 硬编码；导入计数不区分冲突/未变化。证据见 [GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md) G-01…G-17。

8. **推荐的术语库目标架构是什么？**  
   **方案 B**：现有代码库内的独立术语域（模块化单体）+ 自有 catalog 存储（CLI/Desktop 独立 `glossary/catalog.sqlite3`、Web PG `glossary_*` 表）+ 稳定端口：`GlossaryRepository`、`GlossaryLinkRepository`、`GlossarySnapshotStore`、`GlossaryPinStore`、`GlossaryQueryService`、`GlossaryConflictService`（单事务）、`GlossaryPromptAdapter`（`render_legacy` 逐字节兼容）、`GlossaryImportExportPort`。翻译/Review/精度/标题只读任务 pin 的不可变快照，抽取走 `propose_candidate`（来源/置信度，不直接覆盖）；不引入微服务/新数据库/新进程。见 [GLOSSARY_TARGET_ARCHITECTURE.md](../../planning/glossary/GLOSSARY_TARGET_ARCHITECTURE.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN.md](../../planning/glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md)。

9. **如何实现一个术语库关联多个项目、一个项目关联多个术语库？**  
   用一等关联实体 `glossary_project_link`（主键 `(project_id, library_id)`，`priority` 数值小者优先、`enabled`、`pin_policy=follow|pinned`、`pinned_snapshot_id`、`merge_policy`），加项目级 `glossary_project_override`（`replace/suppress/add`）。合并快照 `project_view` 时按 `(priority ASC, library_id ASC)` 排序、override 优先、默认 sense、库内 `position`；`add` 追加末尾；跨库不同 target 不丢弃，写入 `glossary_snapshot_conflict`/`glossary_conflict(kind='cross_library')`。任务启动时写 `glossary/pins/<task_id>.json` 固定快照；项目 `project_id` 不建指向项目表/目录的级联外键，删除项目只幂等解除 link/override/pin，不删库/快照/审计。见 [GLOSSARY_PROJECT_RELATIONSHIP.md](../../planning/glossary/GLOSSARY_PROJECT_RELATIONSHIP.md) 与 [GLOSSARY_DATA_MODEL.md](../../planning/glossary/GLOSSARY_DATA_MODEL.md) 的 ER 图。

10. **如何保证术语库长期独立存在，不受项目删除、重建或迁移影响？**  
   库/术语/义项/审计/快照归属独立 catalog 的 `library_id`，存储不由项目目录/项目库外键级联；删除项目只清理关联/覆盖/任务 pin；删除库默认被绑定拒绝（`force` 才解绑并归档/软删），术语软删可恢复、快照不可变、硬删仅在保留期满后单独批准；`glossary.backend=legacy|shadow|library` 迁移只增表/文件，不修改/删除旧表；先备份/恢复演练，回填幂等并与 legacy `render_legacy` 逐字节对账，`shadow` 零阻断差异且无 `sync_gap` 才允许用户批准 cutover；cutover 前必须实现并演练反向导出 `export_project_views_to_legacy`；备份顺序先 catalog（含快照）再项目（含 pin），恢复逆序校验；pin 指向缺失快照报 `GlossarySnapshotMissing` 不静默用最新。见 [GLOSSARY_MIGRATION_PLAN.md](../../planning/glossary/GLOSSARY_MIGRATION_PLAN.md)。

11. **三个目标应该按照什么顺序实施？**  
   **B0 基础保障 → B1 翻译链路可靠性 → B2 数据库与数据访问 → B3 任务调度与 Provider 架构 → B4 术语库独立化 → B5 EPUB 功能裁剪（强条件）→ B6 前端与交互 → B7 架构整合与清理**；G 整书重写为门禁触发的独立程序，默认不启动。理由：先有可运行测试/备份/基准安全网；先修数据/计费/锁等最高风险局部缺陷；再做存储端口与三后端契约，为调度/术语域铺路；调度/Provider 统一生命周期后术语 M:N/pin 与裁剪能力注册表才稳定；B6 依赖 B3/B4/B5 的 API/能力清单；B7 最后做兼容退场与门禁评估。B2/B3/B4 共享文件按串行合并顺序；详见 §5、[REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md) 与 [IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md)。

12. **第一批真正值得开始编码的任务是什么？**  
   获批后先做 **B0 安全网**（S4-B0-01 合成 EPUB/项目/术语夹具与脚本化 FakeClient → B0-02 故障注入、B0-05 基准采集、B0-06 三后端存储契约骨架 → B0-03 备份导出校验、B0-04 指标、B0-07 模型可见请求/缓存 golden、B0-08 D0 导入/依赖/打包基线）；随后做 **B1 可靠性四项**（先写失败测试）：B1-01 术语抽取失败不写检查点（TD-02）、B1-02 账本幂等 outbox/水位线与共享 tracker/崩溃窗口（TD-03）、B1-03 `run_steps` 单锁/保存冲突（TD-10 第 1 步）、B1-04 错误安全投影（TD-28）；B1-05（Web 安全默认）仅 D-04 批准后；另外经批准可先做低风险 B5.0 清理（R-01 旧 EPUB 死模块、R-02 未用前端依赖）。详见 [REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md) §5。

13. **哪些问题必须先获得用户决策，不能交给 Agent 自行决定？**  
   全部产品去留与不可逆/治理事项：PDF/MinerU、BabelDOC 与插件信任（PD-01/02、D-09）、SDK 保留范围（PD-03）、Web 是否保留及 D-04 Web 鉴权/签名安全默认（PD-04）、非 EPUB 格式范围 + 空 target 语义 D-05 + DOCX 保真 D-06（PD-06）、Review/Autofix 默认/Anki/Desktop 更新通知诊断/Provider 集合/macOS 最低版本/凭据 reveal（PD-05/08/09/10、D-07/D-08）、术语共享/覆盖/标题入库/多义项/历史（PD-07/Q-P6）、Git 本地/远端解耦与 Leave fork network（D-01/D-02）、发布/签名/文档/更新渠道（D-03）、Issues/分支保护（D-10）、文档提交（D-11）、是否另建 `docs/engineering`（D-12）；技术批准：Route B 与重写门禁（ADR-S4-01）、统一 Job 生命周期/lease 参数（ADR-S4-02/13）、不换 DB 引擎/存储端口与 Desktop catalog 升级回滚方式（ADR-S4-03/04）、Provider 预算/推理 token/探活计费/JSON 策略（ADR-S4-11/Q-15/Q-16）、基准阈值/CI 资源/测试门禁（ADR-S4-14）。未批准前不得据此改代码/配置/数据、删功能、迁移或执行 Git/GitHub 写操作。完整清单见 [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md)、[UNRESOLVED_QUESTIONS.md](UNRESOLVED_QUESTIONS.md)。
