# Stage 6 文档索引（STAGE6_DOCUMENTATION_INDEX）

> 状态：Stage 6 文档导航与交付清单（12 份 Stage 6 报告 + 1 份长期契约；Stage 2–5 的 105 份 `maintenance/` 文档未修改）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测/源码事实） / `INFERRED`（静态推断） / `UNKNOWN`（未测） / `CONFLICTING`（矛盾）；建议/验收/目标为 `PROPOSED`

---

## 1. 推荐阅读顺序

1. **先读**：[STAGE6_EXECUTIVE_SUMMARY.md](STAGE6_EXECUTIVE_SUMMARY.md)（最终状态 `PASS_WITH_REVIEW` + 12 问直答 + 交付索引）
2. **修复总览**：[RELIABILITY_FIX_REPORT.md](RELIABILITY_FIX_REPORT.md)（逐项修复前后、错误投影、变更文件、兼容性摘要）
3. **P0 修复**：[R01_GLOSSARY_CHECKPOINT_FIX.md](R01_GLOSSARY_CHECKPOINT_FIX.md) → [R02_USAGE_LEDGER_IDEMPOTENCY.md](R02_USAGE_LEDGER_IDEMPOTENCY.md)（含 R-16 未知/部分 usage）
4. **P1 修复**：[R03_CONCURRENCY_AND_WRITE_CONFLICTS.md](R03_CONCURRENCY_AND_WRITE_CONFLICTS.md) → [R11_STORAGE_TRANSACTION_CONTRACT.md](R11_STORAGE_TRANSACTION_CONTRACT.md) → [TASK_LIFECYCLE_RELIABILITY.md](TASK_LIFECYCLE_RELIABILITY.md)（R-05 导出取消/清理 + R-06 Desktop 并发上限）
5. **验证与风险**：[TEST_RESULTS.md](TEST_RESULTS.md) → [REGRESSION_AND_COMPATIBILITY_REPORT.md](REGRESSION_AND_COMPATIBILITY_REPORT.md) → [REMAINING_RISK_REGISTER.md](REMAINING_RISK_REGISTER.md) → [VALIDATION_REPORT.md](VALIDATION_REPORT.md)
6. **长期契约**：[RELIABILITY_STATE_CONTRACTS.md](../../knowledge/data-model/RELIABILITY_STATE_CONTRACTS.md)（后续重构必须保持的语义边界）

---

## 2. Stage 6 新文档清单（13 份）

### 2.1 Stage 6 最终报告（`maintenance/reports/stage6/`，12 份）

| 文档 | 核心内容 | 主要证据等级 |
| --- | --- | --- |
| [STAGE6_EXECUTIVE_SUMMARY.md](STAGE6_EXECUTIVE_SUMMARY.md) | 最终状态 `PASS_WITH_REVIEW`、12 问直答、保留 REVIEW 的依据、交付物 | 汇总（逐项标注证据等级） |
| [RELIABILITY_FIX_REPORT.md](RELIABILITY_FIX_REPORT.md) | R-01/R-02/R-16/R-03/R-11/R-05/R-06 修复前后、错误安全投影、变更文件清单、兼容性摘要 | `VERIFIED` 源码/测试；真实外部 `UNKNOWN` |
| [R01_GLOSSARY_CHECKPOINT_FIX.md](R01_GLOSSARY_CHECKPOINT_FIX.md) | 术语抽取吞错根因、严格解析/异常分类、检查点顺序、持久化失败/续跑测试、SDK 兼容边界 | `VERIFIED`；真实 Provider `UNKNOWN` |
| [R02_USAGE_LEDGER_IDEMPOTENCY.md](R02_USAGE_LEDGER_IDEMPOTENCY.md) | tracker 身份、`source_snapshots` 水位线、flush 幂等、崩溃窗口、R-16 None/partial usage、v3 兼容 | `VERIFIED`；真实计费 `UNKNOWN` |
| [R03_CONCURRENCY_AND_WRITE_CONFLICTS.md](R03_CONCURRENCY_AND_WRITE_CONFLICTS.md) | `run_steps` 连续书锁、`save_chapter_if_unchanged` 乐观 guard、冲突错误、应用点与直接存储边界 | `VERIFIED`；真实多进程压力 `UNKNOWN` |
| [R11_STORAGE_TRANSACTION_CONTRACT.md](R11_STORAGE_TRANSACTION_CONTRACT.md) | File `state_lock` undo 事务栈、嵌套/外层回滚、File/SQLite 一致性、专用 journal 排除项 | `VERIFIED` File/SQLite；PG `UNKNOWN` |
| [TASK_LIFECYCLE_RELIABILITY.md](TASK_LIFECYCLE_RELIABILITY.md) | R-05 导出协作式取消/私有目录清理/安全护栏；R-06 Desktop 默认 8、1–32 并发上限与准入关闭 | `VERIFIED` 确定性测试；真实渲染/资源峰值 `UNKNOWN` |
| [TEST_RESULTS.md](TEST_RESULTS.md) | 环境说明、Stage 6 75 用例分布、Stage 5 69、Core 4066、后端/桌面 987、既有失败根因与基线复现、复跑命令 | `VERIFIED` 实测 |
| [REGRESSION_AND_COMPATIBILITY_REPORT.md](REGRESSION_AND_COMPATIBILITY_REPORT.md) | 测试差异、既有测试语义翻转清单、持久化/API/Prompt/缓存/依赖兼容性、回滚方案 | `VERIFIED`；回滚建议 `PROPOSED` |
| [REMAINING_RISK_REGISTER.md](REMAINING_RISK_REGISTER.md) | RR-01…RR-16 残余边界 + Stage 4 未闭环 R-04…R-20 + PB-01~PB-05 延后到 Stage 7 + 后续建议 | `VERIFIED` 边界；未测 `UNKNOWN`/`BLOCKED` |
| [VALIDATION_REPORT.md](VALIDATION_REPORT.md) | 文档/链接/测试/Ruff/样例与 pristine 哈希/维护文档完整性/Git 边界/面板验证的最终记录 | `VERIFIED` |
| [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md) | 本索引 | — |

### 2.2 长期设计契约（`maintenance/knowledge/data-model/`，1 份）

| 文档 | 核心内容 | 主要证据等级 |
| --- | --- | --- |
| [RELIABILITY_STATE_CONTRACTS.md](../../knowledge/data-model/RELIABILITY_STATE_CONTRACTS.md) | 术语检查点、用量身份/水位线、章节并发写、Storage `state_lock` 事务覆盖/排除边界、导出/Desktop 生命周期、错误分类投影 | `VERIFIED` 已实施语义；扩展项 `PROPOSED` |

---

## 3. 相关既有文档（未修改）

| 主题 | 文档 |
| --- | --- |
| Stage 5 最终状态与 36 问 | [STAGE5_EXECUTIVE_SUMMARY.md](../stage5/STAGE5_EXECUTIVE_SUMMARY.md) |
| Stage 5 验证基线 | [VALIDATION_REPORT.md](../stage5/VALIDATION_REPORT.md) |
| 数据丢失风险 R-01…R-20 | [DATA_LOSS_RISK_ASSESSMENT.md](../../audit/reliability/DATA_LOSS_RISK_ASSESSMENT.md) |
| 故障注入复现 | [FAILURE_INJECTION_REPORT.md](../../audit/reliability/FAILURE_INJECTION_REPORT.md) |
| 性能瓶颈 PB-01…PB-12 | [PERFORMANCE_BOTTLENECK_INVENTORY.md](../../audit/performance/PERFORMANCE_BOTTLENECK_INVENTORY.md) |
| 存储契约报告（Stage 5 时点） | [STORAGE_CONTRACT_TEST_REPORT.md](../../audit/database/STORAGE_CONTRACT_TEST_REPORT.md) |
| Desktop 并发开发文档（已同步上限） | [desktop.md](../../../docs/development/desktop.md) / [desktop.md（中文）](../../../docs/zh/development/desktop.md) |

> Stage 5 文档保留其历史时点结论（如 `state_lock` 的 File/SQLite 差异、R-01/R-02/R-16 的旧行为复现）；Stage 6 修复后的当前语义以本目录报告与 `RELIABILITY_STATE_CONTRACTS.md` 为准。

---

## 4. 代码与测试交付位置

- **Stage 6 测试**：`packages/core/tests/stage6/`（`__init__.py` + 6 个测试文件，75 用例；跨层用例使用 `packages/backend`/`apps/desktop/backend` 的 Fake 依赖）。
- **生产代码**：见 [RELIABILITY_FIX_REPORT.md](RELIABILITY_FIX_REPORT.md) §4（15 个文件 = 14 个修改 + 新增 `packages/core/wenyi_core/storage/optimistic.py`）。
- **未跟踪/未提交**：本目录及 Stage 5/6 测试、`maintenance/` 均未 `git add`/commit；生产代码修改为工作区未暂存变更。
