# Stage 5 文档索引（STAGE5_DOCUMENTATION_INDEX）

> 状态：Stage 5 文档导航与交付清单（27 份 Stage 5 新文档；既有 78 份 Stage 2–4 + 前置文档保持未修改）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测/源码事实） / `INFERRED`（静态推断） / `UNKNOWN`（未测） / `CONFLICTING`（矛盾）；建议/验收/目标为 `PROPOSED`

---

## 1. 阅读顺序（推荐）

1. **先读**：[STAGE5_EXECUTIVE_SUMMARY.md](STAGE5_EXECUTIVE_SUMMARY.md)（7 部分最终汇报 + 36 问直答 + `PASS_WITH_REVIEW` 依据）
2. **性能主因**：[USER_PERCEIVED_LATENCY_AUDIT.md](../../audit/performance/USER_PERCEIVED_LATENCY_AUDIT.md) → [REAL_PROJECT_PERFORMANCE_BENCHMARK.md](../../audit/performance/REAL_PROJECT_PERFORMANCE_BENCHMARK.md) → [DATABASE_QUERY_AND_LOCK_PROFILE.md](../../audit/database/DATABASE_QUERY_AND_LOCK_PROFILE.md) → [PERFORMANCE_BOTTLENECK_INVENTORY.md](../../audit/performance/PERFORMANCE_BOTTLENECK_INVENTORY.md)
3. **数据安全/备份**：[DATA_SAFETY_ASSESSMENT.md](DATA_SAFETY_ASSESSMENT.md) → [DATA_LOSS_RISK_ASSESSMENT.md](../../audit/reliability/DATA_LOSS_RISK_ASSESSMENT.md) → [BACKUP_AND_RESTORE_VALIDATION.md](../../audit/reliability/BACKUP_AND_RESTORE_VALIDATION.md) → [FAILURE_INJECTION_REPORT.md](../../audit/reliability/FAILURE_INJECTION_REPORT.md) → [DATA_INTEGRITY_AUDIT.md](../../audit/reliability/DATA_INTEGRITY_AUDIT.md)
4. **测试设施/契约**：[TEST_INFRASTRUCTURE_DESIGN.md](../../knowledge/testing/TEST_INFRASTRUCTURE_DESIGN.md) → [SYNTHETIC_DATASET_DESIGN.md](../../knowledge/testing/SYNTHETIC_DATASET_DESIGN.md) → [FAULT_INJECTION_FRAMEWORK.md](../../knowledge/testing/FAULT_INJECTION_FRAMEWORK.md) → [STORAGE_CONTRACT_TEST_REPORT.md](../../audit/database/STORAGE_CONTRACT_TEST_REPORT.md) → [TEST_COVERAGE_AND_GAPS.md](TEST_COVERAGE_AND_GAPS.md)
5. **数据库/打包与决策**：[DATABASE_BACKEND_BENCHMARK.md](../../audit/database/DATABASE_BACKEND_BENCHMARK.md) → [PACKAGING_BASELINE.md](../../audit/packaging/PACKAGING_BASELINE.md) → [DEPENDENCY_BASELINE.md](../../audit/packaging/DEPENDENCY_BASELINE.md) → [EPUB_CORE_DEPENDENCY_ANALYSIS.md](../../audit/packaging/EPUB_CORE_DEPENDENCY_ANALYSIS.md) → [BLOCKER_AND_RISK_REGISTER.md](BLOCKER_AND_RISK_REGISTER.md) → [NEXT_STAGE_RECOMMENDATIONS.md](NEXT_STAGE_RECOMMENDATIONS.md) → [VALIDATION_REPORT.md](VALIDATION_REPORT.md)

---

## 2. Stage 5 新文档清单（27 份）

### 2.1 性能专项（`maintenance/audit/performance/`，5 份）

| 文档 | 核心内容 | 主要证据等级 |
| --- | --- | --- |
| [USER_PERCEIVED_LATENCY_AUDIT.md](../../audit/performance/USER_PERCEIVED_LATENCY_AUDIT.md) | 5–6 秒延迟症状对照、冷/热、数据库/前端/串行化/重复读取逐项回答、源码证据链 | `VERIFIED` 实测+源码；浏览器/冷磁盘 `UNKNOWN` |
| [REAL_PROJECT_PERFORMANCE_BENCHMARK.md](../../audit/performance/REAL_PROJECT_PERFORMANCE_BENCHMARK.md) | P1/P2/P3 数据规模、单端点 n=10、页面场景 n=10、冷 workspace 5.79 s、quick_check-bypass 模拟、写入/并发摘要 | `VERIFIED` |
| [TRANSLATION_RESUME_PERFORMANCE.md](../../audit/performance/TRANSLATION_RESUME_PERFORMANCE.md) | 续翻入队 API（4 次 quick_check）、到首条 Fake Provider 请求、策略/摘要重建、cProfile、RES-1…RES-6 建议 | `VERIFIED` 机制；真实 Provider/子进程 `UNKNOWN` |
| [REVIEW_LOADING_PERFORMANCE.md](../../audit/performance/REVIEW_LOADING_PERFORMANCE.md) | Review/精读查询组合、真实数据规模、端点/页面耗时与载荷、N+1 manifest、Review API 瘦身建议 | `VERIFIED` 载荷/SQL；浏览器渲染 `UNKNOWN` |
| [PERFORMANCE_BOTTLENECK_INVENTORY.md](../../audit/performance/PERFORMANCE_BOTTLENECK_INVENTORY.md) | PB-01…PB-12 优先级排序 + PB-01…PB-05 十四字段任务卡 + Top 5 | `VERIFIED` 证据 + `PROPOSED` 任务 |

### 2.2 数据库与存储契约（`maintenance/audit/database/`，3 份）

| 文档 | 核心内容 | 主要证据等级 |
| --- | --- | --- |
| [DATABASE_QUERY_AND_LOCK_PROFILE.md](../../audit/database/DATABASE_QUERY_AND_LOCK_PROFILE.md) | SQLite 连接/quick_check、每请求打开次数与源码路径、SQL 画像、`.schema.lock` 并发串行、写入/WAL、PG/Redis 阻塞边界 | `VERIFIED` SQLite；PG/Redis `UNKNOWN` |
| [DATABASE_BACKEND_BENCHMARK.md](../../audit/database/DATABASE_BACKEND_BENCHMARK.md) | 四后端职责/权威矩阵、SQLite 实测、File 契约差异、PostgreSQL/Redis 静态边界与未测原因 | `VERIFIED` 实测+静态；PG/Redis `UNKNOWN` |
| [STORAGE_CONTRACT_TEST_REPORT.md](../../audit/database/STORAGE_CONTRACT_TEST_REPORT.md) | 10 个共享契约场景 File/SQLite 各 10/10、显式差异（R-11/正式写入/事件形状/只读）、SQLite 备份 5 用例、PG hook 不伪造 | `VERIFIED`；PG/Redis `UNKNOWN` |

### 2.3 可靠性、数据安全与备份（`maintenance/audit/reliability/`，4 份）

| 文档 | 核心内容 | 主要证据等级 |
| --- | --- | --- |
| [BACKUP_AND_RESTORE_VALIDATION.md](../../audit/reliability/BACKUP_AND_RESTORE_VALIDATION.md) | A1–A5 矩阵（在线备份×3、整目录×3、WAL 漏拷、损坏恢复、并发备份）、原始/pristine 复核、PROPOSED RPO/RTO 与备份规则 | `VERIFIED` SQLite 本地；PG/Redis/更新恢复 `UNKNOWN` |
| [DATA_LOSS_RISK_ASSESSMENT.md](../../audit/reliability/DATA_LOSS_RISK_ASSESSMENT.md) | R-01…R-20 Stage 5 状态 + B-01…B-06 新风险、提交语义边界、Top 5 数据安全优先级 | `VERIFIED` 复现项；静态项明确标注 |
| [FAILURE_INJECTION_REPORT.md](../../audit/reliability/FAILURE_INJECTION_REPORT.md) | R-01（7 场景+检查点）、R-02（File/SQLite 1→3→4）、R-16、离线 Provider 10 场景、故障注入框架、R-03/R-05/R-06 补充复现、R-01…R-20 状态表 | `VERIFIED` 实测；其余 `UNKNOWN` |
| [DATA_INTEGRITY_AUDIT.md](../../audit/reliability/DATA_INTEGRITY_AUDIT.md) | 原始 Wenyi 27 文件复核、真实库只读指纹、完整性工具能力与测试、备份/WAL 发现、数据丢失决策表 | `VERIFIED`（合成/SQLite） |

### 2.4 打包与依赖（`maintenance/audit/packaging/`，3 份）

| 文档 | 核心内容 | 主要证据等级 |
| --- | --- | --- |
| [DEPENDENCY_BASELINE.md](../../audit/packaging/DEPENDENCY_BASELINE.md) | Python/JS/Rust 依赖计数、共享/多版本、关键锁定版本、lab venv 占用、导入耗时与急切依赖、版本对照 | `VERIFIED` 静态/实测；构建未复现 |
| [PACKAGING_BASELINE.md](../../audit/packaging/PACKAGING_BASELINE.md) | v1.11.0 安装包结构/扩展名/PYZ 4,247 模块、排除模块核验、PyInstaller/Tauri 规则静态审计、sidecar 启动计时、无法构建项与复现口径 | `VERIFIED` 只读安装包；重建 `UNKNOWN` |
| [EPUB_CORE_DEPENDENCY_ANALYSIS.md](../../audit/packaging/EPUB_CORE_DEPENDENCY_ANALYSIS.md) | EPUB 核心实际导入、`pypdf` 急切污染、依赖 KEEP/懒加载/候选、理论最小集、D2→D3 裁剪与不缩小 cdylib 说明 | `VERIFIED` 导入/源码；裁剪收益 `UNKNOWN`/`PROPOSED` |

### 2.5 测试知识与工具（`maintenance/knowledge/testing/`，4 份）

| 文档 | 核心内容 | 主要证据等级 |
| --- | --- | --- |
| [SYNTHETIC_DATASET_DESIGN.md](../../knowledge/testing/SYNTHETIC_DATASET_DESIGN.md) | 参数化合成生成器、伪词表/seed/哈希、small/medium/large 实测生成记录、真实样例统计特征、限制 | `VERIFIED`（lab 生成） |
| [TEST_INFRASTRUCTURE_DESIGN.md](../../knowledge/testing/TEST_INFRASTRUCTURE_DESIGN.md) | 10 个文件/公开 API、离线运行方式（`-o pythonpath= --import-mode=importlib`）、69 用例覆盖、已知限制 | `VERIFIED` 测试通过 |
| [FAULT_INJECTION_FRAMEWORK.md](../../knowledge/testing/FAULT_INJECTION_FRAMEWORK.md) | 生命周期点、`FaultInjector`/`FaultRule`/`intercept`/`guard`、R-01…R-20 映射、注入示例与限制 | `VERIFIED` 框架语义 |
| [PERFORMANCE_BENCHMARK_FRAMEWORK.md](../../knowledge/testing/PERFORMANCE_BENCHMARK_FRAMEWORK.md) | lab 基准脚本/输出/分位数口径、SQLite/API/端点/场景结果、续翻 n1/n3 与修正、并发/冷 workspace/写入/SQL 画像、未测量项 | `VERIFIED` 基准；非 SLA |

### 2.6 Stage 5 最终报告（`maintenance/reports/stage5/`，8 份）

| 文档 | 核心内容 | 主要证据等级 |
| --- | --- | --- |
| [STAGE5_EXECUTIVE_SUMMARY.md](STAGE5_EXECUTIVE_SUMMARY.md) | 7 部分最终汇报、36 问直答、状态 `PASS_WITH_REVIEW` 依据、交付物 | 汇总（标注证据等级） |
| [MEASURED_PERFORMANCE_BASELINE.md](MEASURED_PERFORMANCE_BASELINE.md) | 真实规模/quick_check/端点/页面/并发/续翻/写入/打包启动/合成生成的可引用实测基线汇总 | `VERIFIED`；边界 `UNKNOWN` |
| [DATA_SAFETY_ASSESSMENT.md](DATA_SAFETY_ASSESSMENT.md) | R-01…R-20 + B-01…B-06 合并评估、备份 A1–A5、三后端职责/实测边界、Top 5 数据安全修复 | `VERIFIED` 复现项；建议 `PROPOSED` |
| [TEST_COVERAGE_AND_GAPS.md](TEST_COVERAGE_AND_GAPS.md) | 69 用例分布、覆盖矩阵、缺口（PG/Redis/构建/浏览器/真实外部/真实导出/大写入等）、基线测试使用规则 | `VERIFIED` 测试结果；缺口 `UNKNOWN` |
| [BLOCKER_AND_RISK_REGISTER.md](BLOCKER_AND_RISK_REGISTER.md) | B-S5-01…07 阻塞、数据安全/性能风险登记、D-S5-01…07 用户决策点 | `VERIFIED` 环境事实 + `PROPOSED` 处置 |
| [NEXT_STAGE_RECOMMENDATIONS.md](NEXT_STAGE_RECOMMENDATIONS.md) | 不整体重写结论、P0→B0→B1→B2→…→B7 顺序与门禁、Top 5 性能/数据安全、最小环境清单、测量原则 | `PROPOSED` 路线 + `VERIFIED` 依据 |
| [VALIDATION_REPORT.md](VALIDATION_REPORT.md) | 文档/链接/格式/测试/原始样例/工作区/Git 边界/面板验证的最终结果与限制 | `VERIFIED` |
| [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md) | 本索引 | — |

---

## 3. 既有文档（未修改，78 份）与上游导航

- Stage 5 未修改既有 78 份文档；其清单/导航以 [maintenance/README.md](../../README.md)、[Stage 4 执行摘要](../stage4/STAGE4_EXECUTIVE_SUMMARY.md)、[Stage 4 文档索引](../stage4/DOCUMENTATION_INDEX.md)、[Stage 4 验证报告](../stage4/VALIDATION_REPORT.md) 为准。
- 关键上游背景：[MASTER_REFACTORING_PLAN.md](../../planning/refactoring/MASTER_REFACTORING_PLAN.md)、[REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)、[TRANSLATION_CORE_RELIABILITY_AUDIT.md](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)、[DATABASE_BLOCKING_AND_ACCESS_AUDIT.md](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)、[Desktop 数据与恢复指南](../../../docs/guide/desktop-data.md)、[Web 指南](../../../docs/guide/web.md)。
- 文档总量：既有 **78** + Stage 5 新增 **27** = **105** 份 Markdown（`maintenance/` 内）。

---

## 4. 证据与合规约定

- **仓库外证据**：真实样例副本、lab 工作区/DB、benchmark 原始 JSON/日志、打包测量脚本与结果、合成数据与备份演练文件全部位于 `_wenyi_stage5_lab/`，**不入仓**；仓库内只保留可复用的 Stage 5 测试代码与文档。
- **隐私/密钥**：官方文档只出现别名 P1/P2/P3 与统计量，不含真实书名/正文/译文/密钥；`sanple/` 为与 Wenyi 无关目录，已排除且未执行；不记录任何 API key/token。
- **证据分级**：`VERIFIED` 仅用于本次实际运行/测量或源码直接事实；静态推断标 `INFERRED`；未测标 `UNKNOWN`；冲突标 `CONFLICTING`。性能数字是单机热缓存进程内基线，不是 SLA；quick_check-bypass 是归因模拟，不是修复收益。
- **不可变边界**：Stage 2–4 文档、既有测试、业务代码、提示词、API 契约、DB schema/迁移、依赖/锁/打包配置均未修改；Git 无 add/commit/push/remote 变更。
- **验证摘要**：27/27 新文档存在、相对链接目标全部存在、无 BOM、围栏成对、无绝对临时路径/密钥模式；69 个 Stage 5 测试通过（6.63 s，最终复跑）；`ruff check`/`format --check` 通过；原始样例 Wenyi 27 文件与 pristine 27 文件 27/27 哈希一致；`git status` 仅显示未跟踪 `maintenance/` 与 `packages/core/tests/stage5/`。详细见 [VALIDATION_REPORT.md](VALIDATION_REPORT.md)。
