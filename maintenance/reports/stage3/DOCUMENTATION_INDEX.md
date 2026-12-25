# 维护资料总索引（DOCUMENTATION_INDEX）

> 状态：Stage 3 阶段报告（导航索引；内容以各文档为准）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 文档/证据规范：见 [`../../README.md`](../../README.md) 与各文档头部 `VERIFIED / INFERRED / UNKNOWN / CONFLICTING`

本索引列出 `maintenance/` 下全部维护文档。**唯一维护资料根**为仓库内 `maintenance/`；所有链接为相对本文件/仓库的 Markdown 链接。

## 先读什么

| 你的目标 | 推荐阅读顺序 |
| --- | --- |
| 快速了解项目 | [`STAGE3_EXECUTIVE_SUMMARY.md`](STAGE3_EXECUTIVE_SUMMARY.md) → [`../../knowledge/architecture/PROJECT_OVERVIEW.md`](../../knowledge/architecture/PROJECT_OVERVIEW.md) → [`../../knowledge/architecture/MODULE_MAP.md`](../../knowledge/architecture/MODULE_MAP.md) |
| 理解翻译流水线与原理 | [`../../knowledge/translation/TRANSLATION_PIPELINE.md`](../../knowledge/translation/TRANSLATION_PIPELINE.md) → [`TRANSLATION_SEQUENCE.md`](../../knowledge/translation/TRANSLATION_SEQUENCE.md) → [`TRANSLATION_PRINCIPLES.md`](../../knowledge/translation/TRANSLATION_PRINCIPLES.md) → [`TRANSLATION_ENGINEERING_THEORY.md`](../../knowledge/translation/TRANSLATION_ENGINEERING_THEORY.md) |
| 审校/术语/上下文相关开发 | [`REVIEW_PIPELINE.md`](../../knowledge/translation/REVIEW_PIPELINE.md)、[`QUALITY_CONTROL.md`](../../knowledge/translation/QUALITY_CONTROL.md)、[`TERMINOLOGY_SYSTEM.md`](../../knowledge/translation/TERMINOLOGY_SYSTEM.md)、[`TRANSLATION_MEMORY.md`](../../knowledge/translation/TRANSLATION_MEMORY.md)、[`KNOWLEDGE_CONTEXT.md`](../../knowledge/translation/KNOWLEDGE_CONTEXT.md) |
| 改后端/桌面/数据 | [`../../knowledge/data-model/DATA_MODEL.md`](../../knowledge/data-model/DATA_MODEL.md)、[`DATA_FLOW.md`](../../knowledge/data-model/DATA_FLOW.md)、[`STATE_MACHINE.md`](../../knowledge/data-model/STATE_MACHINE.md)、[`ER_DIAGRAM.md`](../../knowledge/data-model/ER_DIAGRAM.md)、[`BACKEND_COMPONENTS.md`](../../knowledge/components/BACKEND_COMPONENTS.md)、[`TASK_SCHEDULING.md`](../../knowledge/components/TASK_SCHEDULING.md)、[`DESKTOP_COMPONENTS.md`](../../knowledge/components/DESKTOP_COMPONENTS.md) |
| 改前端/测试/构建 | [`../../knowledge/frontend/FRONTEND_ARCHITECTURE.md`](../../knowledge/frontend/FRONTEND_ARCHITECTURE.md)、[`../../knowledge/engineering/TESTING_AND_CI.md`](../../knowledge/engineering/TESTING_AND_CI.md)、[`DEVELOPMENT_AND_DEPLOYMENT.md`](../../knowledge/engineering/DEVELOPMENT_AND_DEPLOYMENT.md) |
| 安全/性能/稳定性/可维护性审查 | [`../../audit/security/SECURITY_REVIEW.md`](../../audit/security/SECURITY_REVIEW.md)、[`../../audit/performance/PERFORMANCE_REVIEW.md`](../../audit/performance/PERFORMANCE_REVIEW.md)、[`../../audit/STABILITY_REVIEW.md`](../../audit/STABILITY_REVIEW.md)、[`../../audit/MAINTAINABILITY_REVIEW.md`](../../audit/MAINTAINABILITY_REVIEW.md)、[`../../audit/dependency-analysis/COUPLING_ANALYSIS.md`](../../audit/dependency-analysis/COUPLING_ANALYSIS.md) |
| 规划重构/裁剪/扩展/决策 | [`../../planning/refactoring/REFACTORING_TRACKER.md`](../../planning/refactoring/REFACTORING_TRACKER.md)、[`../../planning/removal-proposals/REMOVAL_PROPOSALS.md`](../../planning/removal-proposals/REMOVAL_PROPOSALS.md)、[`../../planning/feature-proposals/EXTENSION_PROPOSALS.md`](../../planning/feature-proposals/EXTENSION_PROPOSALS.md)、[`../../planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md`](../../planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md) |
| 了解证据边界/缺口/待验证 | [`SOURCE_COVERAGE.md`](SOURCE_COVERAGE.md)、[`INVESTIGATION_GAPS.md`](INVESTIGATION_GAPS.md)、[`VALIDATION_REPORT.md`](VALIDATION_REPORT.md)、[`../../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md`](../../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md) |
| 历史阶段报告 | [`../stage2/EXECUTIVE_SUMMARY.md`](../stage2/EXECUTIVE_SUMMARY.md)、[`../stage2/technical-debt-inventory.md`](../stage2/technical-debt-inventory.md)、[`../stage2/refactoring-roadmap.md`](../stage2/refactoring-roadmap.md)、[`../stage1/git-initialization-report.md`](../stage1/git-initialization-report.md) |

> 注意：`reports/stage2/` 七份与 `reports/stage1/` 一份为**逐字节归档**的时点报告（SHA-256 见 [`STAGE2_MIGRATION_RECORD.md`](STAGE2_MIGRATION_RECORD.md)），其中相对链接（若有）保留原始语境，不在归档时改写；当前导航以本索引为准。
> `research/` 的 Q 项为未验证假设，`planning/` 为未批准提案，不得当作已实现事实。

---

## 根目录

| 文档 | 标题/用途 | 行数 |
| --- | --- | ---: |
| [../../README.md](../../README.md) | Wenyi Personal 维护资料库（maintenance/） | 206 |

## 知识库 · 翻译核心（translation）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [knowledge/translation/KNOWLEDGE_CONTEXT.md](../../knowledge/translation/KNOWLEDGE_CONTEXT.md) | 知识上下文（Knowledge Context，C3） | 265 |
| [knowledge/translation/QUALITY_CONTROL.md](../../knowledge/translation/QUALITY_CONTROL.md) | 质量控制（Quality Control） | 245 |
| [knowledge/translation/REVIEW_PIPELINE.md](../../knowledge/translation/REVIEW_PIPELINE.md) | Review 流水线（Review Pipeline） | 576 |
| [knowledge/translation/TERMINOLOGY_SYSTEM.md](../../knowledge/translation/TERMINOLOGY_SYSTEM.md) | 术语系统（Terminology System，C1） | 348 |
| [knowledge/translation/TRANSLATION_ENGINEERING_THEORY.md](../../knowledge/translation/TRANSLATION_ENGINEERING_THEORY.md) | 长文翻译工程理论 vs Wenyi 实现（Translation Engineering Theory） | 188 |
| [knowledge/translation/TRANSLATION_MEMORY.md](../../knowledge/translation/TRANSLATION_MEMORY.md) | 翻译记忆（Translation Memory，C2） | 236 |
| [knowledge/translation/TRANSLATION_PIPELINE.md](../../knowledge/translation/TRANSLATION_PIPELINE.md) | 翻译执行管线（Translation Pipeline） | 242 |
| [knowledge/translation/TRANSLATION_PRINCIPLES.md](../../knowledge/translation/TRANSLATION_PRINCIPLES.md) | 翻译原则：已实现机制、提示词要求、模型能力与缺口（Translation Principles） | 244 |
| [knowledge/translation/TRANSLATION_SEQUENCE.md](../../knowledge/translation/TRANSLATION_SEQUENCE.md) | 翻译执行顺序与调用链（Translation Sequence） | 314 |

## 知识库 · 架构（architecture）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [knowledge/architecture/DEPENDENCY_GRAPH.md](../../knowledge/architecture/DEPENDENCY_GRAPH.md) | 模块依赖图（DEPENDENCY_GRAPH） | 235 |
| [knowledge/architecture/MODULE_MAP.md](../../knowledge/architecture/MODULE_MAP.md) | Wenyi Personal 模块地图（MODULE_MAP） | 221 |
| [knowledge/architecture/PROJECT_OVERVIEW.md](../../knowledge/architecture/PROJECT_OVERVIEW.md) | Wenyi Personal 项目总览（PROJECT_OVERVIEW） | 183 |

## 知识库 · 组件（components）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [knowledge/components/BACKEND_COMPONENTS.md](../../knowledge/components/BACKEND_COMPONENTS.md) | 后端组件（Web API/Worker、共享后端、Desktop 本地后端与 CLI） | 192 |
| [knowledge/components/DESKTOP_COMPONENTS.md](../../knowledge/components/DESKTOP_COMPONENTS.md) | Desktop 组件与原生宿主（Tauri / Sidecar / 安装包） | 219 |
| [knowledge/components/EXTERNAL_INTEGRATIONS.md](../../knowledge/components/EXTERNAL_INTEGRATIONS.md) | 外部集成与运行时依赖（EXTERNAL_INTEGRATIONS） | 253 |
| [knowledge/components/TASK_SCHEDULING.md](../../knowledge/components/TASK_SCHEDULING.md) | 任务调度与并发机制 | 200 |

## 知识库 · 数据模型（data-model）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [knowledge/data-model/DATA_FLOW.md](../../knowledge/data-model/DATA_FLOW.md) | Wenyi 端到端数据流与一致性窗口 | 350 |
| [knowledge/data-model/DATA_MODEL.md](../../knowledge/data-model/DATA_MODEL.md) | Wenyi 数据模型（跨 Web / Desktop / File） | 323 |
| [knowledge/data-model/ER_DIAGRAM.md](../../knowledge/data-model/ER_DIAGRAM.md) | Wenyi ER 图与实体关系 | 343 |
| [knowledge/data-model/STATE_MACHINE.md](../../knowledge/data-model/STATE_MACHINE.md) | Wenyi 状态机汇总 | 350 |

## 知识库 · 前端（frontend）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [knowledge/frontend/FRONTEND_ARCHITECTURE.md](../../knowledge/frontend/FRONTEND_ARCHITECTURE.md) | Wenyi 前端架构（Web 与 Desktop 共享界面） | 228 |

## 知识库 · 模型供应商（providers）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [knowledge/providers/PROVIDER_LAYER.md](../../knowledge/providers/PROVIDER_LAYER.md) | LLM Provider 抽象层（Provider Layer） | 258 |

## 知识库 · 工程（engineering）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [knowledge/engineering/DEVELOPMENT_AND_DEPLOYMENT.md](../../knowledge/engineering/DEVELOPMENT_AND_DEPLOYMENT.md) | 开发、构建与部署 | 189 |
| [knowledge/engineering/TESTING_AND_CI.md](../../knowledge/engineering/TESTING_AND_CI.md) | Wenyi 测试体系与 CI/CD | 192 |

## 审计（audit）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [audit/dependency-analysis/COUPLING_ANALYSIS.md](../../audit/dependency-analysis/COUPLING_ANALYSIS.md) | Wenyi 架构依赖与耦合分析 | 302 |
| [audit/MAINTAINABILITY_REVIEW.md](../../audit/MAINTAINABILITY_REVIEW.md) | Wenyi 可维护性审查（前端 / Desktop / Core / Backend / CI） | 202 |
| [audit/performance/PERFORMANCE_REVIEW.md](../../audit/performance/PERFORMANCE_REVIEW.md) | Wenyi 性能静态审查（后端 / 前端 / 原生扩展 / LLM） | 185 |
| [audit/security/SECURITY_REVIEW.md](../../audit/security/SECURITY_REVIEW.md) | 安全评审（静态） | 185 |
| [audit/STABILITY_REVIEW.md](../../audit/STABILITY_REVIEW.md) | 稳定性与一致性评审 | 203 |

## 规划（planning）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md](../../planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md) | 决策与开放问题（DECISIONS_AND_OPEN_QUESTIONS） | 45 |
| [planning/feature-proposals/EXTENSION_PROPOSALS.md](../../planning/feature-proposals/EXTENSION_PROPOSALS.md) | 优化与扩展提案（EXTENSION_PROPOSALS） | 312 |
| [planning/refactoring/REFACTORING_TRACKER.md](../../planning/refactoring/REFACTORING_TRACKER.md) | 重构/技术债追踪表（REFACTORING_TRACKER） | 82 |
| [planning/removal-proposals/REMOVAL_PROPOSALS.md](../../planning/removal-proposals/REMOVAL_PROPOSALS.md) | 裁剪候选评估（REMOVAL_PROPOSALS） | 316 |

## 研究（research）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [research/OPEN_QUESTIONS_AND_EXPERIMENTS.md](../../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md) | 开放问题与待验证实验（OPEN_QUESTIONS_AND_EXPERIMENTS） | 46 |

## 阶段报告 · Stage 3

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [reports/stage3/DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md) | 维护资料总索引（本文件） | (本文件) |
| [reports/stage3/INVESTIGATION_GAPS.md](../../reports/stage3/INVESTIGATION_GAPS.md) | Stage 3 调查缺口与未验证事项（INVESTIGATION_GAPS） | 46 |
| [reports/stage3/SOURCE_COVERAGE.md](../../reports/stage3/SOURCE_COVERAGE.md) | Stage 3 源码覆盖报告（SOURCE_COVERAGE） | 109 |
| [reports/stage3/STAGE2_MIGRATION_RECORD.md](../../reports/stage3/STAGE2_MIGRATION_RECORD.md) | Stage 2（及 Stage 1）既有报告归档迁移记录 | 56 |
| [reports/stage3/STAGE3_EXECUTIVE_SUMMARY.md](../../reports/stage3/STAGE3_EXECUTIVE_SUMMARY.md) | Stage 3 执行摘要（STAGE3_EXECUTIVE_SUMMARY） | 129 |
| [reports/stage3/VALIDATION_REPORT.md](../../reports/stage3/VALIDATION_REPORT.md) | Stage 3 验证报告（VALIDATION_REPORT） | 165 |

## 阶段报告 · Stage 2（归档，原文不改）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [reports/stage2/architecture-audit.md](../../reports/stage2/architecture-audit.md) | Wenyi 全量代码结构审计（Architecture Audit） | 522 |
| [reports/stage2/EXECUTIVE_SUMMARY.md](../../reports/stage2/EXECUTIVE_SUMMARY.md) | Stage 2 执行摘要（EXECUTIVE SUMMARY） | 153 |
| [reports/stage2/git-workflow-design.md](../../reports/stage2/git-workflow-design.md) | Wenyi Personal 本地 Git 独立化与长期分支/版本工作流设计 | 349 |
| [reports/stage2/github-independence-audit.md](../../reports/stage2/github-independence-audit.md) | GitHub 仓库独立化审计（Fork Network Independence Audit） | 252 |
| [reports/stage2/maintenance-system-design.md](../../reports/stage2/maintenance-system-design.md) | Wenyi Personal 长期维护体系设计 | 358 |
| [reports/stage2/refactoring-roadmap.md](../../reports/stage2/refactoring-roadmap.md) | Wenyi Personal 精简重构策略与路线图（Refactoring Roadmap） | 484 |
| [reports/stage2/technical-debt-inventory.md](../../reports/stage2/technical-debt-inventory.md) | Wenyi Personal 技术债务清单（Technical Debt Inventory） | 107 |

## 阶段报告 · Stage 1（归档）

| 文档（相对 maintenance/） | 首个标题 | 行数 |
| --- | --- | ---: |
| [reports/stage1/git-initialization-report.md](../../reports/stage1/git-initialization-report.md) | Wenyi Personal 本地 Git 开发环境初始化报告 | 607 |

## 归档区

- [`archive/README.md`](../../archive/README.md) — 归档规则；当前无已归档文档（归档规则说明见该文件）。

## 归档阶段报告

- Stage 2 七份报告：`reports/stage2/`（逐字节归档；SHA-256 校验见 [`STAGE2_MIGRATION_RECORD.md`](STAGE2_MIGRATION_RECORD.md)）。
- Stage 1 初始化报告：`reports/stage1/git-initialization-report.md`（逐字节归档；同上校验记录）。

## 校验

- 文档链接、证据标记、代码围栏、TD 覆盖、归档哈希、Git 工作区状态与 OpenCode 面板状态见 [`VALIDATION_REPORT.md`](VALIDATION_REPORT.md)。
- 覆盖范围与已知盲区见 [`SOURCE_COVERAGE.md`](SOURCE_COVERAGE.md) 与 [`INVESTIGATION_GAPS.md`](INVESTIGATION_GAPS.md)。

> 本索引由 Stage 3 汇总生成后核对；如后续新增/移动维护文档，请同步更新本索引与 VALIDATION_REPORT。
