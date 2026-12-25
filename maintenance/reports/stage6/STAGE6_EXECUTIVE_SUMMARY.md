# Stage 6 执行摘要（STAGE6_EXECUTIVE_SUMMARY）

> 状态：**Stage 6 最终状态 = `PASS_WITH_REVIEW`**（授权范围内核心修复已实现、测试通过；存在明确的边界/未测环境项，见 [REMAINING_RISK_REGISTER.md](REMAINING_RISK_REGISTER.md)）
> 基线：`main` @ `f85d2229`（2026-12-25；Stage 5 105 文档未改）
> 证据标记：`VERIFIED`（实测/源码） / `INFERRED` / `UNKNOWN` / `CONFLICTING`；未实施/后续建议为 `PROPOSED`/`DEFERRED`/`BLOCKED`

---

## 1. 最终状态与核心结论

**`PASS_WITH_REVIEW`**。本阶段完成了 R-01、R-02、R-16、R-03、R-11、R-05、R-06 的生产代码修复与自动化测试（新增 Stage 6 75 用例；Stage 5 69 用例通过；全量 Core 4066 passed、后端+桌面 987 passed，剩余失败均为已定位的既有 Windows 环境问题）。没有修改 DB schema/迁移、公开 API 形状、Prompt、缓存指纹、依赖/打包配置；未调用真实 Provider/MinerU/BabelDOC/PG/Redis。

保留 REVIEW 的原因：

- 直接调用底层 `Storage.save_chapter` 仍为最后写入者获胜；annotation/docx 样式对齐与 Precision 保留其既有保存语义（R-03 文档边界）；
- File `state_lock` 回滚覆盖通用状态，但 `ChapterPublication`、两阶段 usage journal、`WorkspaceStorage` 保留各自 journal 恢复协议（有意边界）；
- 未 flush 的硬崩溃调用可能不进账本；`source_snapshots` 体积随 source 增长；传输失败（无响应）的 Provider 调用仍未记账；
- 导出取消为协作式、真实渲染/worker 未测；Desktop 并发上限未做真实多项目资源压测；
- 真实 Provider、真实 PG/Redis、真实导出/前端渲染、构建产物仍为 `UNKNOWN`/`BLOCKED`。

---

## 2. 最终汇报 12 问直答

1. **R-01、R-02、R-16 是否真正修复？**
   - **R-01：是（FIXED）**。`GlossaryExtractor.extract` 不再把 7 类 Provider/解析/结构失败吞为 `[]`；失败抛明确异常且不写 `batch_glossary_extracted`/检查点；成功顺序为抽取→术语 upsert→检查点；合法空结果正常完成；术语持久化失败/检查点失败/续跑均有测试。`21 passed`（`test_r01_glossary_checkpoint.py`）。公共 SDK `TermExtractor.extract` 保留可选积木降级（传输级 `ConnectionError` 仍传播）。
   - **R-02：是（FIXED）**。共享同一 tracker 的两个 coordinator 真实 2 次调用账本 calls=2、tokens=20（旧为 3/30，再 flush 4/40）；重复 flush、并发 flush、prepare 失败、发布确认丢失、模拟进程重启后恢复均不重复；File/SQLite 一致。`20 passed`（`test_r02_r16_usage_ledger.py` 含 R-16）。
   - **R-16：运行时语义是（FIXED）；真实计费影响 `UNKNOWN`**。`record(..., None, ...)` 计入 `calls=1` 与 `usage_unknown_calls=1`、token=0；部分 usage 只累计已知 token 并标记 `usage_partial_calls=1`；缺失/非法核心字段不虚构零样本。未调用真实 Provider 核对计费。

2. **UsageTracker 的调用身份、持久化和幂等机制具体如何设计？**
   - 每个 `UsageTracker` 实例有唯一 `identity`（UUID）；调用身份 = `(source identity, 累计调用位置)`；`LLMClient.usage_snapshot()` 返回 `(identity, summary)`，包装器可通过 `.tracker`/`.usage` 解析同一身份。
   - 账本 `usage.json`/review usage 在 `schema_version=3` 下新增可选顶层 `source_snapshots: {source_id: 累计快照}`。`UsageCoordinator.flush` 以账本中该 source 的快照为基线（没有时用初始化 checkpoint），计算 `usage_delta(current, baseline)`；增量 calls=0 直接返回；否则把当前快照附加到增量副本、合并累计账本，先 `prepare_usage_commit` 写 `usage-pending.json`，退出事务后 `recover_usage` 发布并记事件。快照/增量随 journal 持久化，所以重复 flush/多 coordinator/崩溃重放/确认丢失重试都会读到已应用水位线，不重复；不同 tracker 各自累加。
   - 旧 v3 账本无快照/新字段按 0/空兼容；旧 v2 仍升级。无 SQLite schema 变更/迁移。

3. **进程在提交前后崩溃，恢复结果是否正确？**
   - 已测试（确定性模拟）：`prepare` 失败保留内存调用、重试计入；`prepare` 成功但发布前崩溃（pending journal 留存）→ 新进程新 tracker 启动，`recover_usage` 发布旧快照 + 新调用一次计入，结果 calls=2/tokens=20，重复恢复仍 2；发布成功但确认丢失（recover 后抛错）→ 重试幂等 calls 不增；同 coordinator 重复 flush 不增。**限制**：Provider 调用后从未 flush 的硬进程崩溃会丢失该调用（内存态未提交，`UNKNOWN`/残余风险）；未做真实操作系统 kill -9 测试（用异常/新进程对象模拟）。

4. **R-03 是否消除了锁间隙与旧数据覆盖风险？**
   - **锁间隙：是**。`Orchestrator.run_steps` 现在只获取一次 `store.lock()` 覆盖 `_run_locked` 与 `_finish_steps_locked`（translate + review/assemble 连续）；测试中另一存储的 `lock(blocking=False)` 在两个阶段均被阻塞；既有契约测试锁事件由两次变为一次。
   - **旧数据覆盖：标准翻译批次/章节完成、Autofix、精度基线刷新均加乐观章节 guard**（`save_chapter_if_unchanged` 比较 `chapter_digest`，冲突抛 `ChapterWriteConflict(code="chapter_write_conflict")`，不写入）。测试覆盖旧写者拒绝、冲突后重载成功、保存失败保持旧版、模型调用期间人工提交不被覆盖、不同章节独立保存。
   - **边界**：直接调用底层 `Storage.save_chapter` 仍最后写入者获胜；annotation/docx 样式对齐与 Precision 保留既有保存逻辑（书锁内），未加独立 CAS。

5. **R-11 是否建立了明确且经过测试的 Storage 事务契约？**
   - **是（通用状态）**。`RunStore` 实现线程本地 undo 事务栈：嵌套失败只恢复内层、外层失败逆序恢复全部普通状态文件（JSON 章节/清单/分析/用量、artifacts、delete、事件追加）；File 与 SQLite 在相同业务序列最终状态一致（15 个 Stage 6 用例；Stage 5 契约 `state_lock_nested_rollback` 从 documented difference 翻转为 same）。
   - **明确边界**：`save_chapter_with_status` 的 `ChapterPublication`、两阶段 usage journal、`WorkspaceStorage` redo journal 有各自恢复协议，明确排除在 File 通用回滚外；`source/` 缓存、`glossary.db`、`begin_initialization` rmtree 不在事务内；File undo 仅内存，硬杀/掉电不能回滚进行中的普通写（`UNKNOWN` 掉电行为）。PG 未测。

6. **R-05 是否能够真正取消并清理失败导出？**
   - **是（在模拟导出依赖/可控阻塞范围内）**。`run` 取消时设置线程事件、等待执行线程退出后再抛 `CancelledError`；`execute` 在 claim 前、render 前/后、publish 前检查取消，失败/取消清理私有目录并 `fail_export("Export cancelled")`，不调用 `publish_export`；`render_export` 在阶段边界检查取消并在异常/取消时删除 `<exports>/<id>/`。清理护栏只允许删除目录名等于 `export_id` 且父目录名为 `exports` 的目录，不触碰其他正式导出。
   - **测试**：render 失败清理私有目录并保留 `exports/0/formal.epub`；渲染中取消（即使 render 忽略取消返回完整文件）也不发布、清理私有目录、调用方收到 `CancelledError`；claim 前取消不渲染；可疑路径不删除；成功发布保留目录。
   - **限制**：真实 `BookExport`/BabelDOC/PDF 渲染与真实 worker 未测（`UNKNOWN`）；`edition.write` 内部不可强制打断（协作式取消）；publish 后取消不回滚已发布正式文件（极小竞态）。

7. **R-06 是否建立了有效的并发限制？**
   - **是（Desktop LocalRuntime）**。全局 workflow 执行上限默认 **8**，范围 **1–32**，由 `WENYI_DESKTOP_MAX_WORKFLOWS` 或 `LocalRuntime(max_workflows=...)` 配置（非法值 fail fast）；`_run_job` 用 `asyncio.Semaphore` 限制活动 workflow，等待中任务在准入关闭后不进入适配器并被 `_interrupt`。导出保留独立 `export_queue`（128/2 消费者）；同项目仍互斥；多项目仍可并行（默认 8 允许既有 8 并发测试）。测试：limit=3 enqueue 10 → 最大并发 3 全部完成；limit=1 关闭准入等待任务不进入；重复 enqueue 去重；默认/上限/非法配置。**限制**：未做真实多项目资源压测/跨进程协调（未引入跨进程协调）。

8. **哪些生产代码、测试代码、维护文档被修改？**
   - **生产代码（15 文件 = 14 修改 + 1 新增，含 1 新模块）**：`packages/core/wenyi_core/llm/{usage.py,base.py}`；`pipeline/run/runtime_usage.py`；`steps/agents/glossary_extractor.py`、`steps/terms.py`；`pipeline/orchestrator.py`、`pipeline/translate/translation.py`、`pipeline/autofix/autofix_publish.py`；`errors.py`、`storage/run_store.py`、`storage/workspace.py`、**新增** `storage/optimistic.py`；`packages/backend/wenyi_backend/execution/{exporting.py,bindings.py}`；`apps/desktop/backend/wenyi_desktop/local_runtime.py`。
   - **测试**：新增 `packages/core/tests/stage6/`（`__init__.py` + 6 文件 = 75 用例）；更新既有 `test_usage.py`、`test_llm_json_modes.py`、`test_glossary_agents.py`、`test_orchestrator_contract.py`；按 Stage 5“修复后翻转断言”更新 Stage 5 的 `test_stage5_reliability_baseline.py`、`storage_contract.py`、`test_stage5_storage_contract.py`（Stage 5 10 个测试文件均保留，其余未改）。
   - **维护/开发文档**：新增 `maintenance/reports/stage6/` 12 份报告 + `maintenance/knowledge/data-model/RELIABILITY_STATE_CONTRACTS.md`（共 13 份新维护文档）；更新 `docs/development/desktop.md`、`docs/zh/development/desktop.md` 并发章节。**Stage 2–5 的 105 份 maintenance 文档未修改。** 详细见 [RELIABILITY_FIX_REPORT.md](RELIABILITY_FIX_REPORT.md) 与 [VALIDATION_REPORT.md](VALIDATION_REPORT.md)。

9. **是否发生 schema、API、Prompt、缓存或依赖变化？**
   - **DB schema/迁移：无**（无新表/列/索引，SQLite `user_version` 仍 3）。
   - **持久化格式：兼容附加**：`usage.json` 等保持 `schema_version=3`，新增可选 `source_snapshots` 与 `usage_unknown_calls`/`usage_partial_calls`；`UsageSample`/`llm_usage` 事件新增默认 `partial=false`。旧账本可读；旧版本读取新账本可能忽略并在旧版本重写时丢弃新字段（既有 calls/tokens 保留）。
   - **公开 API/DTO/HTTP 状态码：无变化**；`Storage` Protocol 签名未变；`ExportDependencies` 新增可选 `private_dir=None`、`execute` 新增可选 `cancel_event=None`；`LocalRuntime.__init__` 新增可选 `max_workflows=None` + 环境变量；新增异常类型 `GlossaryExtractionError`、`ChapterWriteConflict`、`ExportCancelled`。
   - **Prompt/缓存指纹：无变化**（未改模板、operation、路由/策略/指纹/请求参数）。
   - **依赖/打包配置：无变化**（未改 pyproject/uv.lock/package.json/pnpm-lock/Cargo/构建脚本）。
   - 详见 [REGRESSION_AND_COMPATIBILITY_REPORT.md](REGRESSION_AND_COMPATIBILITY_REPORT.md)。

10. **修复前后测试结果有什么差异？**
    - 新增 Stage 6：**75 passed**（4.54 s）；Stage 5：**69 passed**（6.68 s，翻转断言后数量不变）；Core 全量：**4066 passed、2 failed、18 skipped**（134.45 s）；后端+桌面全量：**987 passed、4 failed、10 skipped**（51.92 s）；关键后端/桌面专项 **147 passed、1 skipped**；Ruff check/format 通过。
    - 修复前 Stage 5 基线特征化断言（R-01 返回 `[]`+写检查点；R-02 calls=3→4；R-16 不计 calls；`state_lock` File 无回滚差异）均已按 Stage 6 修复语义翻转；其他既有测试预期仅更新 4 处对应行为变化（`TestMissingUsage`、`test_llm_json_modes` 的 unknown call 计数、非法 glossary terms、`run_steps` 单次锁）。
    - Core 2 failed（`test_public_names_resolve` 大小写不敏感 `Glossary`/`glossary`；`test_engine_docs::test_waves...` SDK 示例未关闭 Project 的 Windows 文件锁）已用 `git archive HEAD` 还原基线验证**基线同样失败**；后端/桌面 4 failed 为 Windows 创建符号链接权限 `WinError 1314`（既有测试环境问题）。未新增 skip/xfail。详见 [TEST_RESULTS.md](TEST_RESULTS.md)。

11. **仍有哪些数据丢失、重复计账、并发覆盖和恢复风险？**
    - 数据/账本：未 flush 硬崩溃的调用可能未记账；传输失败无响应调用仍未记账；`source_snapshots` 随 source 增长；旧版本回滚会丢新字段；R-16 真实计费语义 `UNKNOWN`。
    - 并发覆盖：直接 `save_chapter` 最后写入者获胜；annotation/docx 样式对齐与 Precision 未统一 CAS；真实多进程压力未测。
    - 恢复：File undo 仅内存（硬杀/掉电不保证回滚普通写）；`ChapterPublication`/两阶段 usage/`WorkspaceStorage` 依赖各自 journal；`begin_initialization`/source 缓存/glossary.db 不在事务内；File 掉电/目录 fsync（R-17）未验证。
    - 生命周期：导出取消协作式、真实渲染/worker 未测；publish 后取消竞态；Desktop 上限未做真实资源压测/跨进程协调；R-04/R-07/R-12/R-13/R-14/R-15/R-18/R-19/R-20 未实施或仅部分覆盖；PG/Redis/真实 Provider/构建/浏览器均 `UNKNOWN`/`BLOCKED`。
    - 完整清单见 [REMAINING_RISK_REGISTER.md](REMAINING_RISK_REGISTER.md)。

12. **下一阶段性能优化应从哪些代码位置开始？**
    - 按 Stage 5 性能基线（本阶段未做 PB-01~PB-05）：
      1. **PB-01/B-06（最高）**：`packages/core/wenyi_core/storage/sqlite.py`（`_connection`/`_open_connection`/`_check_database_integrity`/`.schema.lock` 每连接全库 `quick_check`）与 `apps/desktop/backend/wenyi_desktop/local_backend.py`（`storage_for` 每请求新建实例、`get_project`/`chapter_summaries` 重复打开）及 `packages/backend/wenyi_backend/routers/{dependencies,projects,chapters}.py`、`project_service.py`、`job_service.py`（同请求复用/去重打开；完整性检查策略 ADR，**不得直接删除 quick_check/放宽损坏拒绝**）。
      2. **PB-02**：`packages/core/wenyi_core/review/presentation.py`（`review_items`/`location` 逐章 `load_chapter`）与 `storage/sqlite.py` 的 `load_chapter`（每次重读 manifest）——消除 N+1。
      3. **PB-03**：`packages/backend/wenyi_backend/routers/review.py`（列表/详情全量/重复载荷）+ `packages/ui/src/features/review/*`（摘要/分页/按需加载）。
      4. **PB-04**：`pipeline/translate/translation.py`/`pipeline/prepare/*`/`pipeline/run/*`（续翻前置策略重建、摘要/tiktoken、多线程连接打开）与入队路径（`routers/projects.py`、`job_service.py`、`project_service.py`）。
      5. **PB-05**：`packages/ui/src/lib/{projectQuery,ws}.ts` 与各页面 `refetchInterval`/失效映射（统一 query key/失效/轮询，补 `chapterIssues`）。
    - 建议先按 Stage 4 B0 建立可重复基线，再实施 B1 止血与 B2 连接/完整性策略；详细见 Stage 5 `maintenance/audit/performance/PERFORMANCE_BOTTLENECK_INVENTORY.md`。

---

## 3. 交付物索引

- 修复专项：[R01_GLOSSARY_CHECKPOINT_FIX.md](R01_GLOSSARY_CHECKPOINT_FIX.md)、[R02_USAGE_LEDGER_IDEMPOTENCY.md](R02_USAGE_LEDGER_IDEMPOTENCY.md)、[R03_CONCURRENCY_AND_WRITE_CONFLICTS.md](R03_CONCURRENCY_AND_WRITE_CONFLICTS.md)、[R11_STORAGE_TRANSACTION_CONTRACT.md](R11_STORAGE_TRANSACTION_CONTRACT.md)、[TASK_LIFECYCLE_RELIABILITY.md](TASK_LIFECYCLE_RELIABILITY.md)、[RELIABILITY_FIX_REPORT.md](RELIABILITY_FIX_REPORT.md)
- 测试/回归/风险：[TEST_RESULTS.md](TEST_RESULTS.md)、[REGRESSION_AND_COMPATIBILITY_REPORT.md](REGRESSION_AND_COMPATIBILITY_REPORT.md)、[REMAINING_RISK_REGISTER.md](REMAINING_RISK_REGISTER.md)、[VALIDATION_REPORT.md](VALIDATION_REPORT.md)、[DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md)
- 长期契约：[RELIABILITY_STATE_CONTRACTS.md](../../knowledge/data-model/RELIABILITY_STATE_CONTRACTS.md)
- 代码变更可通过 OpenCode Changes/Review 查看（工作区未 add/commit；无 Git 写操作）。
