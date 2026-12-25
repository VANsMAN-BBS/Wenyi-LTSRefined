# Stage 4 维护资料总索引（DOCUMENTATION_INDEX）

> 状态：Stage 4 最终报告（导航索引；内容以各文档为准；Stage 4 最终状态 `PASS_WITH_REVIEW`）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；Stage 4 架构决策/路线均为 `PROPOSED`（待你批准，不是已实施事实）

本索引登记 `maintenance/` 下全部文档（Stage 1–4），并给出 Stage 4 推荐阅读路径。Stage 4 只做调查、技术决策建议与实施规划；**未修改业务代码，未暂存/提交/推送，未运行测试或真实外部服务**。`maintenance/` 当前为 Git 未跟踪文件，OpenCode Changes/Review 面板可审阅。

## 快速入口（Stage 4）

| 目标 | 文档 |
| --- | --- |
| 先读总览 | [`STAGE4_EXECUTIVE_SUMMARY.md`](STAGE4_EXECUTIVE_SUMMARY.md) → [`../../planning/refactoring/MASTER_REFACTORING_PLAN.md`](../../planning/refactoring/MASTER_REFACTORING_PLAN.md) |
| 技术决策/待你拍板 | [`TECHNICAL_DECISIONS.md`](TECHNICAL_DECISIONS.md)、[`../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md`](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)、[`UNRESOLVED_QUESTIONS.md`](UNRESOLVED_QUESTIONS.md) |
| 实施顺序/首批编码任务 | [`IMPLEMENTATION_ROADMAP.md`](IMPLEMENTATION_ROADMAP.md)、[`../../planning/implementation-roadmap/REFACTORING_BATCHES.md`](../../planning/implementation-roadmap/REFACTORING_BATCHES.md) |
| 翻译核心可靠性与重写评估 | [`../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md`](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)、[`../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md`](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)、[`../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md`](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)、[`../../planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md`](../../planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md) |
| 任务调度与 Provider 重构 | [`../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md`](../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md)、[`../../planning/refactoring/PROVIDER_LAYER_REDESIGN.md`](../../planning/refactoring/PROVIDER_LAYER_REDESIGN.md) |
| EPUB 裁剪与组件隔离 | [`../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md`](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md)、[`../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md`](../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md)、[`../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md`](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md)、[`../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md`](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) |
| 术语库独立化 | [`../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md`](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)、[`../../planning/glossary/GLOSSARY_TARGET_ARCHITECTURE.md`](../../planning/glossary/GLOSSARY_TARGET_ARCHITECTURE.md)、[`../../planning/glossary/GLOSSARY_DATA_MODEL.md`](../../planning/glossary/GLOSSARY_DATA_MODEL.md)、[`../../planning/glossary/GLOSSARY_PROJECT_RELATIONSHIP.md`](../../planning/glossary/GLOSSARY_PROJECT_RELATIONSHIP.md)、[`../../planning/glossary/GLOSSARY_MIGRATION_PLAN.md`](../../planning/glossary/GLOSSARY_MIGRATION_PLAN.md)、[`../../planning/glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md`](../../planning/glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md) |
| 目标架构/风险/测试基准 | [`../../knowledge/architecture/TARGET_ARCHITECTURE.md`](../../knowledge/architecture/TARGET_ARCHITECTURE.md)、[`../../planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md`](../../planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)、[`../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md`](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md) |
| 验证与边界 | [`VALIDATION_REPORT.md`](VALIDATION_REPORT.md)、[`../stage3/INVESTIGATION_GAPS.md`](../stage3/INVESTIGATION_GAPS.md)、[`../stage3/VALIDATION_REPORT.md`](../stage3/VALIDATION_REPORT.md) |
| 历史背景 | [`../stage3/STAGE3_EXECUTIVE_SUMMARY.md`](../stage3/STAGE3_EXECUTIVE_SUMMARY.md)、[`../stage2/EXECUTIVE_SUMMARY.md`](../stage2/EXECUTIVE_SUMMARY.md) |

> Stage 2/3 报告保持原文；Stage 4 新文档都带统一状态、基线与证据标记。决策状态为 `PROPOSED`（待批准），`research/`、`audit/` 和 Stage 4 推断不得当作已实现事实。

---

## Stage 4 最终报告（reports/stage4）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [reports/stage4/STAGE4_EXECUTIVE_SUMMARY.md](STAGE4_EXECUTIVE_SUMMARY.md) | Stage 4 执行摘要（STAGE4_EXECUTIVE_SUMMARY） | 226 |
| [reports/stage4/TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md) | Stage 4 技术决策摘要（TECHNICAL_DECISIONS） | 55 |
| [reports/stage4/IMPLEMENTATION_ROADMAP.md](IMPLEMENTATION_ROADMAP.md) | Stage 4 实施路线总览（IMPLEMENTATION_ROADMAP） | 89 |
| [reports/stage4/UNRESOLVED_QUESTIONS.md](UNRESOLVED_QUESTIONS.md) | Stage 4 未决问题与待验证事项（UNRESOLVED_QUESTIONS） | 77 |
| [reports/stage4/DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md) | Stage 4 维护资料总索引（DOCUMENTATION_INDEX） | (本文件) |
| [reports/stage4/VALIDATION_REPORT.md](VALIDATION_REPORT.md) | Stage 4 验证报告（VALIDATION_REPORT） | 130 |

## Stage 4 架构决策与实施规划（planning）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [planning/refactoring/MASTER_REFACTORING_PLAN.md](../../planning/refactoring/MASTER_REFACTORING_PLAN.md) | Wenyi Personal 重构总规划（MASTER_REFACTORING_PLAN） | 251 |
| [planning/refactoring/TASK_SCHEDULING_REDESIGN.md](../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md) | 任务调度重构设计（Task Scheduling Redesign） | 242 |
| [planning/refactoring/PROVIDER_LAYER_REDESIGN.md](../../planning/refactoring/PROVIDER_LAYER_REDESIGN.md) | Provider 层重构设计（Provider Layer Redesign） | 242 |
| [planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md](../../planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md) | 翻译核心改写可行性评估（Translation Rewrite Feasibility） | 224 |
| [planning/refactoring/REFACTORING_TRACKER.md](../../planning/refactoring/REFACTORING_TRACKER.md) | 重构/技术债追踪表（REFACTORING_TRACKER） | 82 |
| [planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md) | Stage 4 架构决策记录（ARCHITECTURE_DECISION_RECORDS） | 431 |
| [planning/implementation-roadmap/REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md) | Stage 4 重构批次与实施路线（REFACTORING_BATCHES） | 329 |
| [planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md](../../planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md) | Stage 4 风险与回滚计划（RISK_AND_ROLLBACK_PLAN） | 325 |
| [planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md) | Stage 4 测试与基准策略（TESTING_AND_BENCHMARK_STRATEGY） | 348 |
| [planning/glossary/GLOSSARY_TARGET_ARCHITECTURE.md](../../planning/glossary/GLOSSARY_TARGET_ARCHITECTURE.md) | 术语表目标架构（GLOSSARY_TARGET_ARCHITECTURE） | 239 |
| [planning/glossary/GLOSSARY_DATA_MODEL.md](../../planning/glossary/GLOSSARY_DATA_MODEL.md) | 术语表目标数据模型（GLOSSARY_DATA_MODEL） | 401 |
| [planning/glossary/GLOSSARY_PROJECT_RELATIONSHIP.md](../../planning/glossary/GLOSSARY_PROJECT_RELATIONSHIP.md) | 术语库与项目关系设计（GLOSSARY_PROJECT_RELATIONSHIP） | 341 |
| [planning/glossary/GLOSSARY_MIGRATION_PLAN.md](../../planning/glossary/GLOSSARY_MIGRATION_PLAN.md) | 术语表迁移计划（GLOSSARY_MIGRATION_PLAN） | 224 |
| [planning/glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md](../../planning/glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md) | 术语表 API 与接口设计（GLOSSARY_API_AND_INTERFACE_DESIGN） | 449 |
| [planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md](../../planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md) | 决策与开放问题（DECISIONS_AND_OPEN_QUESTIONS） | 45 |
| [planning/removal-proposals/REMOVAL_PROPOSALS.md](../../planning/removal-proposals/REMOVAL_PROPOSALS.md) | 裁剪候选评估（REMOVAL_PROPOSALS） | 316 |
| [planning/feature-proposals/EXTENSION_PROPOSALS.md](../../planning/feature-proposals/EXTENSION_PROPOSALS.md) | 优化与扩展提案（EXTENSION_PROPOSALS） | 312 |

## Stage 4 审计（audit）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md) | 翻译核心可靠性审计（Translation Core Reliability Audit） | 232 |
| [audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md) | LLM 请求/响应生命周期审计（Request/Response Lifecycle Audit） | 210 |
| [audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md) | 数据库阻塞与访问模式审计（Database Blocking and Access Audit） | 212 |
| [audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md) | EPUB 聚焦产品架构评估（EPUB_FOCUSED_PRODUCT_ARCHITECTURE） | 257 |
| [audit/feature-pruning/FEATURE_PRUNING_MATRIX.md](../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md) | 功能裁剪矩阵（FEATURE_PRUNING_MATRIX） | 407 |
| [audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md) | 依赖移除影响分析（DEPENDENCY_REMOVAL_IMPACT） | 224 |
| [audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) | 可选组件隔离架构（OPTIONAL_COMPONENT_ISOLATION） | 264 |
| [audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md) | 术语表当前架构审计（GLOSSARY_CURRENT_ARCHITECTURE_AUDIT） | 341 |
| [audit/dependency-analysis/COUPLING_ANALYSIS.md](../../audit/dependency-analysis/COUPLING_ANALYSIS.md) | Wenyi 架构依赖与耦合分析 | 302 |
| [audit/security/SECURITY_REVIEW.md](../../audit/security/SECURITY_REVIEW.md) | 安全评审（静态） | 185 |
| [audit/performance/PERFORMANCE_REVIEW.md](../../audit/performance/PERFORMANCE_REVIEW.md) | Wenyi 性能静态审查（后端 / 前端 / 原生扩展 / LLM） | 185 |
| [audit/STABILITY_REVIEW.md](../../audit/STABILITY_REVIEW.md) | 稳定性与一致性评审 | 203 |
| [audit/MAINTAINABILITY_REVIEW.md](../../audit/MAINTAINABILITY_REVIEW.md) | Wenyi 可维护性审查（前端 / Desktop / Core / Backend / CI） | 202 |

## Stage 4 架构与知识库

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [knowledge/architecture/TARGET_ARCHITECTURE.md](../../knowledge/architecture/TARGET_ARCHITECTURE.md) | Wenyi Personal 目标架构（TARGET_ARCHITECTURE） | 461 |
| [knowledge/translation/TRANSLATION_PIPELINE.md](../../knowledge/translation/TRANSLATION_PIPELINE.md) | 翻译执行管线（Translation Pipeline） | 242 |
| [knowledge/translation/TRANSLATION_PRINCIPLES.md](../../knowledge/translation/TRANSLATION_PRINCIPLES.md) | 翻译原则：已实现机制、提示词要求、模型能力与缺口（Translation Principles） | 244 |
| [knowledge/translation/TRANSLATION_SEQUENCE.md](../../knowledge/translation/TRANSLATION_SEQUENCE.md) | 翻译执行顺序与调用链（Translation Sequence） | 314 |
| [knowledge/translation/TRANSLATION_ENGINEERING_THEORY.md](../../knowledge/translation/TRANSLATION_ENGINEERING_THEORY.md) | 长文翻译工程理论 vs Wenyi 实现（Translation Engineering Theory） | 188 |
| [knowledge/translation/REVIEW_PIPELINE.md](../../knowledge/translation/REVIEW_PIPELINE.md) | Review 流水线（Review Pipeline） | 576 |
| [knowledge/translation/QUALITY_CONTROL.md](../../knowledge/translation/QUALITY_CONTROL.md) | 质量控制（Quality Control） | 245 |
| [knowledge/translation/TERMINOLOGY_SYSTEM.md](../../knowledge/translation/TERMINOLOGY_SYSTEM.md) | 术语系统（Terminology System，C1） | 348 |
| [knowledge/translation/TRANSLATION_MEMORY.md](../../knowledge/translation/TRANSLATION_MEMORY.md) | 翻译记忆（Translation Memory，C2） | 236 |
| [knowledge/translation/KNOWLEDGE_CONTEXT.md](../../knowledge/translation/KNOWLEDGE_CONTEXT.md) | 知识上下文（Knowledge Context，C3） | 265 |
| [knowledge/components/BACKEND_COMPONENTS.md](../../knowledge/components/BACKEND_COMPONENTS.md) | 后端组件（Web API/Worker、共享后端、Desktop 本地后端与 CLI） | 192 |
| [knowledge/components/DESKTOP_COMPONENTS.md](../../knowledge/components/DESKTOP_COMPONENTS.md) | Desktop 组件与原生宿主（Tauri / Sidecar / 安装包） | 219 |
| [knowledge/components/TASK_SCHEDULING.md](../../knowledge/components/TASK_SCHEDULING.md) | 任务调度与并发机制 | 200 |
| [knowledge/components/EXTERNAL_INTEGRATIONS.md](../../knowledge/components/EXTERNAL_INTEGRATIONS.md) | 外部集成与运行时依赖（EXTERNAL_INTEGRATIONS） | 253 |
| [knowledge/data-model/DATA_MODEL.md](../../knowledge/data-model/DATA_MODEL.md) | Wenyi 数据模型（跨 Web / Desktop / File） | 323 |
| [knowledge/data-model/DATA_FLOW.md](../../knowledge/data-model/DATA_FLOW.md) | Wenyi 端到端数据流与一致性窗口 | 350 |
| [knowledge/data-model/STATE_MACHINE.md](../../knowledge/data-model/STATE_MACHINE.md) | Wenyi 状态机汇总 | 350 |
| [knowledge/data-model/ER_DIAGRAM.md](../../knowledge/data-model/ER_DIAGRAM.md) | Wenyi ER 图与实体关系 | 343 |
| [knowledge/frontend/FRONTEND_ARCHITECTURE.md](../../knowledge/frontend/FRONTEND_ARCHITECTURE.md) | Wenyi 前端架构（Web 与 Desktop 共享界面） | 228 |
| [knowledge/providers/PROVIDER_LAYER.md](../../knowledge/providers/PROVIDER_LAYER.md) | LLM Provider 抽象层（Provider Layer） | 258 |
| [knowledge/engineering/DEVELOPMENT_AND_DEPLOYMENT.md](../../knowledge/engineering/DEVELOPMENT_AND_DEPLOYMENT.md) | 开发、构建与部署 | 189 |
| [knowledge/engineering/TESTING_AND_CI.md](../../knowledge/engineering/TESTING_AND_CI.md) | Wenyi 测试体系与 CI/CD | 192 |
| [knowledge/architecture/PROJECT_OVERVIEW.md](../../knowledge/architecture/PROJECT_OVERVIEW.md) | Wenyi Personal 项目总览（PROJECT_OVERVIEW） | 183 |
| [knowledge/architecture/MODULE_MAP.md](../../knowledge/architecture/MODULE_MAP.md) | Wenyi Personal 模块地图（MODULE_MAP） | 221 |
| [knowledge/architecture/DEPENDENCY_GRAPH.md](../../knowledge/architecture/DEPENDENCY_GRAPH.md) | 模块依赖图（DEPENDENCY_GRAPH） | 235 |

## 研究（research）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [research/OPEN_QUESTIONS_AND_EXPERIMENTS.md](../../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md) | 开放问题与待验证实验（OPEN_QUESTIONS_AND_EXPERIMENTS） | 46 |

## 阶段报告 · Stage 3

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [reports/stage3/STAGE3_EXECUTIVE_SUMMARY.md](../../reports/stage3/STAGE3_EXECUTIVE_SUMMARY.md) | Stage 3 执行摘要（STAGE3_EXECUTIVE_SUMMARY） | 129 |
| [reports/stage3/SOURCE_COVERAGE.md](../../reports/stage3/SOURCE_COVERAGE.md) | Stage 3 源码覆盖报告（SOURCE_COVERAGE） | 109 |
| [reports/stage3/INVESTIGATION_GAPS.md](../../reports/stage3/INVESTIGATION_GAPS.md) | Stage 3 调查缺口与未验证事项（INVESTIGATION_GAPS） | 46 |
| [reports/stage3/DOCUMENTATION_INDEX.md](../../reports/stage3/DOCUMENTATION_INDEX.md) | 维护资料总索引（DOCUMENTATION_INDEX） | 161 |
| [reports/stage3/VALIDATION_REPORT.md](../../reports/stage3/VALIDATION_REPORT.md) | Stage 3 验证报告（VALIDATION_REPORT） | 165 |
| [reports/stage3/STAGE2_MIGRATION_RECORD.md](../../reports/stage3/STAGE2_MIGRATION_RECORD.md) | Stage 2（及 Stage 1）既有报告归档迁移记录 | 56 |

## 阶段报告 · Stage 2（归档原文）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [reports/stage2/EXECUTIVE_SUMMARY.md](../../reports/stage2/EXECUTIVE_SUMMARY.md) | Stage 2 执行摘要（EXECUTIVE SUMMARY） | 153 |
| [reports/stage2/architecture-audit.md](../../reports/stage2/architecture-audit.md) | Wenyi 全量代码结构审计（Architecture Audit） | 522 |
| [reports/stage2/technical-debt-inventory.md](../../reports/stage2/technical-debt-inventory.md) | Wenyi Personal 技术债务清单（Technical Debt Inventory） | 107 |
| [reports/stage2/refactoring-roadmap.md](../../reports/stage2/refactoring-roadmap.md) | Wenyi Personal 精简重构策略与路线图（Refactoring Roadmap） | 484 |
| [reports/stage2/maintenance-system-design.md](../../reports/stage2/maintenance-system-design.md) | Wenyi Personal 长期维护体系设计 | 358 |
| [reports/stage2/git-workflow-design.md](../../reports/stage2/git-workflow-design.md) | Wenyi Personal 本地 Git 独立化与长期分支/版本工作流设计 | 349 |
| [reports/stage2/github-independence-audit.md](../../reports/stage2/github-independence-audit.md) | GitHub 仓库独立化审计（Fork Network Independence Audit） | 252 |

## 阶段报告 · Stage 1（归档原文）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [reports/stage1/git-initialization-report.md](../../reports/stage1/git-initialization-report.md) | Wenyi Personal 本地 Git 开发环境初始化报告 | 607 |

## 根目录与归档区

- [`README.md`](../../README.md) — Wenyi Personal 维护资料库（maintenance/）（206 行）
- [`archive/README.md`](../../archive/README.md) — 维护资料归档区（archive/）（18 行）

## 统计与校验

- 文档总数：**78** 篇（预期 78：Stage 3 原有 50 + Stage 4 新增 28；Stage 3 既有文件未改写）。
- 机器检查结果（文件/链接/围栏/敏感模式/临时路径/归档哈希/Git/VCS 面板）见 [`VALIDATION_REPORT.md`](VALIDATION_REPORT.md)。
- 源码覆盖边界、未运行验证项见 `../stage3/INVESTIGATION_GAPS.md`、`../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md` 与 [`UNRESOLVED_QUESTIONS.md`](UNRESOLVED_QUESTIONS.md)。

> 本索引由 Stage 4 汇总生成并核对；后续再调整文档时请同步更新本索引与验证报告。
