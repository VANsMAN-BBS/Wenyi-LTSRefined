# Stage 6 可靠性修复报告（RELIABILITY_FIX_REPORT）

> 状态：Stage 6 已实施修复汇总（P0 R-01/R-02/R-16；P1 R-03/R-11/R-05/R-06；未修改提示词/公开 API 形状/依赖/DB schema）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（本次实测/源码） / `INFERRED` / `UNKNOWN` / `CONFLICTING`

本报告按“修复前行为 → 修复内容 → 修复后行为 → 故障测试 → 回归测试 → 剩余风险”汇总；每项细节见对应的专项文档。

---

## 1. 修复总览

| 风险 | 级别 | 状态 | 生产代码 | 专项文档 | 关键测试 |
| --- | --- | --- | --- | --- | --- |
| R-01 术语抽取失败静默为空+假检查点 | P0 | **FIXED** | `steps/agents/glossary_extractor.py`、`steps/terms.py` | [R01_GLOSSARY_CHECKPOINT_FIX.md](R01_GLOSSARY_CHECKPOINT_FIX.md) | 21 用例 |
| R-02 共享 tracker 账本重复计数 | P0 | **FIXED** | `llm/usage.py`、`llm/base.py`、`pipeline/run/runtime_usage.py` | [R02_USAGE_LEDGER_IDEMPOTENCY.md](R02_USAGE_LEDGER_IDEMPOTENCY.md) | 20 用例（含 R-16） |
| R-16 无 usage 不计 calls | P0/P3 | **FIXED（运行时）；计费影响 `UNKNOWN`** | `llm/usage.py`、`llm/base.py` | [R02_USAGE_LEDGER_IDEMPOTENCY.md](R02_USAGE_LEDGER_IDEMPOTENCY.md) | 同上 |
| R-03 `run_steps` 锁间隙 + 旧章节覆盖 | P1 | **FIXED（书锁连续 + 乐观章节 guard）；直接存储写者边界保留** | `pipeline/orchestrator.py`、`storage/optimistic.py`、`pipeline/translate/translation.py`、`pipeline/autofix/autofix_publish.py`、`errors.py` | [R03_CONCURRENCY_AND_WRITE_CONFLICTS.md](R03_CONCURRENCY_AND_WRITE_CONFLICTS.md) | 9 用例 |
| R-11 File/SQLite `state_lock` 事务差异 | P2 | **FIXED（通用状态）；专用 journal 边界明确** | `storage/run_store.py`、`storage/workspace.py` | [R11_STORAGE_TRANSACTION_CONTRACT.md](R11_STORAGE_TRANSACTION_CONTRACT.md) | 15 用例 |
| R-05 导出失败残留/取消仍发布 | P2 | **FIXED（协作式取消+清理+安全护栏）；真实渲染/worker 未测** | `backend/execution/exporting.py`、`backend/execution/bindings.py` | [TASK_LIFECYCLE_RELIABILITY.md](TASK_LIFECYCLE_RELIABILITY.md) | 6 用例 |
| R-06 Desktop workflow 无并发上限 | P2 | **FIXED（默认 8、1–32 可配）** | `apps/desktop/backend/wenyi_desktop/local_runtime.py`、`docs/development/desktop.md`、`docs/zh/development/desktop.md` | [TASK_LIFECYCLE_RELIABILITY.md](TASK_LIFECYCLE_RELIABILITY.md) | 4 用例 |
| 错误安全投影 | P1 横切 | **部分加强**：新增 `GlossaryExtractionError`/`ChapterWriteConflict`/`ExportCancelled` 稳定 code；传输错误/取消/冲突/Provider 分类不吞；持久化 OSError 仍归 runner `pipeline_failed` | 上述文件 | 本文 §3 | 各专项测试 |

**不在本阶段范围/未实施**：PG/Redis 后端实测、Web Arq 并发/恢复、真实 Provider/MinerU/BabelDOC、真实导出/worker、Desktop 真实多项目资源压测、PB-01~PB-05 性能优化、EPUB/Provider 依赖裁剪、Prompt/缓存指纹变化。相关风险见 [REMAINING_RISK_REGISTER.md](REMAINING_RISK_REGISTER.md)。

---

## 2. 逐项修复前后对照

### 2.1 R-01 术语抽取与检查点

- **修复前（Stage 5 复现）**：`GlossaryExtractor.extract` 对 429/5xx/超时/连接断/响应丢失/空响应/非法 JSON 返回 `[]`；`extract_and_store` 全 0 摘要；`extract_batch_glossary` 仍写 `batch_glossary_extracted` 并推进 `completed_batch_glossary_keys(7)=={"0:1"}`。
- **修复内容**：严格解析 `client.complete` 响应；区分 Provider/JSON 解析/结构非法/无法确认（结构修复）与合法空结果；失败抛异常不写事件；成功顺序为抽取→术语 upsert→检查点事件；空对象 `{}` 兼容为合法空结果；公共 SDK `TermExtractor.extract` 保留可选积木降级（仅分类抽取/解析/Provider 错误，`ConnectionError` 仍抛出）。
- **修复后**：7 类失败均抛明确异常、无事件/无检查点；合法空/非空成功正常写检查点；术语持久化失败无检查点、重试安全；检查点事件失败后重试 `unchanged` 不重复；真实 `translate_chapter` 失败后续跑不重译且重试抽取成功；已完成章节不再进入翻译目标。
- **故障测试**：`test_r01_*`（21 用例）。
- **回归测试**：`test_glossary_agents.py`（非法 terms 集合改为显式异常）、`test_engine_robustness.py`（SDK 回退与 ConnectionError）、Stage 5 基线翻转测试、全量 Core 通过（除 2 个既有 Windows 环境失败，见 `TEST_RESULTS.md`）。
- **剩余风险**：真实 Provider 错误/重试分类未实测；`{}` 兼容规则；SDK 回退语义。

### 2.2 R-02/R-16 用量账本与未知 usage

- **修复前**：共享 tracker 两 coordinator 2 次真实调用账本 calls=3、tokens=30；再次 flush 4/40；`record(None)` 不计调用；缺失/异常 usage 可能产生伪零样本。
- **修复内容**：`UsageTracker.identity` + `LLMClient.usage_snapshot()`；账本新增可选 `source_snapshots` 水位线（随 journal/累计账本持久化，按 source identity 去重）；flush 以账本水位线（否则初始化 checkpoint）为基线计算 delta，重复/并发/崩溃重放幂等；`UsageSample.partial`、`make_usage_sample` 缺失/异常返回 `None`、部分字段标记 partial；`record(None)` 计入 `calls` 与 `usage_unknown_calls`，partial 计入 `usage_partial_calls`；不虚构 token/成本。
- **修复后**：共享 tracker 顺序/并发 flush 账本 calls=2、tokens=20，重复 flush 仍 2；`prepare` 失败/发布确认丢失/模拟进程重启/重复恢复全部 calls 守恒且不丢未持久调用；File/SQLite 一致；旧 v3/v2 账本兼容；`record(None)` calls=1/unknown=1/tokens=0；partial usage 已知 token 保留并标记 partial。
- **故障测试**：`test_r02_r16_usage_ledger.py`（20 用例）。
- **回归测试**：`test_runtime_usage.py`、`test_usage.py`（更新 `TestMissingUsage` 与 `test_llm_json_modes` 的调用计数预期）、`test_cache_accounting.py`、`test_routing_resume.py`、`test_ledger_durability.py`、Stage 5 翻转测试；全量 Core 通过。
- **剩余风险**：未逐调用持久化，硬崩溃前未 flush 的调用会丢；账本/事件随 source 数增长；真实 Provider 计费/缺失频率未验证。

### 2.3 R-03 并发与写入冲突

- **修复前**：`run_steps` translate 与 review/assemble 两次锁（间隙可被写者进入）；标准批次整章覆盖无版本检查。
- **修复内容**：`run_steps` 单次连续书锁覆盖 `_run_locked` + `_finish_steps_locked`；新增 `optimistic.py`（`chapter_digest`、`save_chapter_if_unchanged`、`ChapterWriteConflict`）；标准翻译批次/章节完成、精度基线刷新、Autofix 使用 guard；若保存调用在提交后抛错，guard 保留提交并重抛。
- **修复后**：运行期间其他书锁不可获取；旧任务基于旧摘要保存抛 `ChapterWriteConflict` 且新版本保留；翻译模型调用期间人工直接存储提交的新版本不被覆盖；冲突后重载可成功；不同章节独立保存成功。
- **故障测试**：`test_r03_concurrency.py`（9 用例）。
- **回归测试**：`test_orchestrator_contract.py` 锁事件断言更新为一次；`test_local_workflows.py`（“提交后抛错”场景保持 checkpoint 持久化并恢复成功）；全量 Core/后端/桌面相关测试通过。
- **剩余风险**：直接 `save_chapter` 仍最后写入者获胜；annotation/docx 对齐保存未加独立 CAS；真实多进程压力未测。

### 2.4 R-11 Storage 事务契约

- **修复前**：File `state_lock` 仅 OS 锁，无嵌套/外层回滚；SQLite 有 savepoint 回滚。
- **修复内容**：`RunStore` 线程本地 undo 事务栈（普通 JSON/artifact/event/delete 写前记录原字节，嵌套失败只恢复子帧，外层失败逆序恢复全部）；`_write_json_tx` 接入内部状态写；`WorkspaceStorage` 关闭通用回滚保留自己的 redo journal；`ChapterPublication` 与两阶段 usage journal 明确排除。
- **修复后**：嵌套/外层失败、删除/事件、章节/清单、BaseException 回滚 File 与 SQLite 结果一致；专用 journal 协议既有恢复测试保持通过；`save_chapter_with_status` 在 File 的显式边界按文档化行为（成功发布保留；中途失败保留 journal）。
- **故障测试**：`test_r11_storage_transactions.py`（15 用例）。
- **回归测试**：Stage 5 `storage_contract.py` 差异翻转 + 全量 Core 通过；`test_file_storage.py`（含静态扩展路径检查、ChapterPublication 失败恢复）、`test_workspace_publication.py` 通过。
- **剩余风险**：进程硬崩溃时 File 内存 undo 不可用；`begin_initialization`/source 缓存/glossary.db 不在事务内；PG 未测。

### 2.5 R-05 导出生命周期

- **修复前**：失败残留私有文件；取消等待完成后仍发布。
- **修复内容**：`ExportCancelled` + 取消 contextvar；`run` 取消设置事件并等待执行单元退出；`execute` 在 claim/render/publish 前后检查取消、失败/取消清理私有目录、安全护栏只删 `<exports>/<id>`；`render_export` 异常/取消清理私有目录并在阶段边界检查取消；`bindings` 提供生产 `private_dir`。
- **修复后**：render 失败清理私有目录且保留其他正式导出；成功保留发布目录；取消后不 publish、fail 文本 `"Export cancelled"`、清理私有目录、调用方收到 `CancelledError`；claim 前取消不渲染；可疑路径不删除。
- **故障测试**：`test_r05_export_lifecycle.py`（6 用例）。
- **回归测试**：`test_execution_runner.py`、`test_worker_tasks.py`、`test_local_runtime.py`、`test_local_workflows.py` 通过；全量后端/桌面测试 987 passed、4 个既有 Windows symlink 权限失败。
- **剩余风险**：真实渲染内部不可强制打断（协作式取消）；真实导出器/worker 清理未测；publish 后取消的极小竞态。

### 2.6 R-06 Desktop 并发上限

- **修复前**：enqueue 10 次→10 个并发 workflow，无全局上限。
- **修复内容**：`LocalRuntime` 全局 `max_workflows` 默认 8/范围 1–32/环境变量 `WENYI_DESKTOP_MAX_WORKFLOWS`/构造参数；`_run_job` 用 `asyncio.Semaphore` 限流，等待中关闭准入则中断不进入适配器；保留导出队列/项目互斥；同步中英文开发文档。
- **修复后**：limit=3 时 10 个任务最大并发 3 且全部完成；limit=1 时等待任务在准入关闭后不进入适配器并被中断；重复 enqueue 去重；默认/边界/非法配置测试通过；既有 8 并行测试、shutdown 所有权、export queue 测试通过。
- **故障测试**：`test_r06_runtime_concurrency.py`（4 用例）。
- **回归测试**：`apps/desktop/backend/tests/test_local_runtime.py`、`test_desktop_updates.py`、`test_local_workflows.py` 通过。
- **剩余风险**：真实多项目资源峰值/长时间队列堆积/跨进程协调未测（跨进程未引入）。

---

## 3. 错误安全投影（横切）

| 层 | 已实施行为 | 验证 |
| --- | --- | --- |
| Provider → Step | `GlossaryExtractor.extract` 不再吞 `ProviderRequestError`/`EmptyResponseError`/`TruncatedResponseError`/`JsonParseError`；结构化非法抛 `GlossaryExtractionError`（不含模型原文/密钥）；公共 SDK 可选积木保留分类降级 | `test_r01_*`、`test_engine_robustness.py` |
| Step → Orchestrator/Workflow | 异常向上传播，批次/章节不标记完成、不写成功检查点；持久化失败不伪装成功；`ChapterWriteConflict` 阻止旧覆盖 | R-01/R-03 测试 |
| Job/任务 | `runner.error_code` 对带 `code` 的异常保留稳定 code（`llm_provider_request`、`chapter_write_conflict`、`glossary_extraction_*`、`export_cancelled`）；`OSError` 仍映射 `pipeline_failed`（既有测试契约未改）；取消/暂停由既有 `RequestCancelled`/`RequestStopped`/PauseRequested 处理 | `test_execution_runner.py`、`test_error_events.py`、`test_local_workflows.py` |
| Storage | SQLite/File 持久化错误向上抛出；不吞异常；File undo 回滚失败会抛包含原因的错误；导出失败/取消先清理再 `fail_export` | R-11/R-05 测试 |
| API/Desktop | 手工编辑仍由 `project_write` 非阻塞锁返回 409 `project_busy`；未改 HTTP 契约/错误码；导出失败记录 `error` 状态及 `"Export cancelled"` 文本；`ChapterWriteConflict`/`GlossaryExtractionError` 在 workflow job 中保留 code；不向日志写入密钥/请求头/模型原文 | 后端/桌面测试 |
| 日志 | 失败消息只含稳定分类/operation/错误类型/路径摘要；新增测试断言日志不含模型内容（R-01 测试/既有测试） | `test_r01_*`、`test_glossary_agents.py` |

**边界**：未新增通用持久化错误 code（`OSError` 仍 `pipeline_failed`，避免改变既有 API/测试契约）；真实 Provider 原始异常文本脱敏/事件投影未在真实 SDK 上验证（`UNKNOWN`）。

---

## 4. 变更文件清单（生产代码 + 测试 + 文档）

**生产代码（15 个文件 = 14 个修改 + 1 个新模块）**

- `packages/core/wenyi_core/llm/usage.py`、`llm/base.py`
- `packages/core/wenyi_core/pipeline/run/runtime_usage.py`
- `packages/core/wenyi_core/steps/agents/glossary_extractor.py`、`steps/terms.py`
- `packages/core/wenyi_core/pipeline/orchestrator.py`、`pipeline/translate/translation.py`、`pipeline/autofix/autofix_publish.py`
- `packages/core/wenyi_core/errors.py`、`storage/run_store.py`、`storage/workspace.py`、**新增** `storage/optimistic.py`
- `packages/backend/wenyi_backend/execution/exporting.py`、`execution/bindings.py`
- `apps/desktop/backend/wenyi_desktop/local_runtime.py`

**测试**

- 新增 `packages/core/tests/stage6/`：`__init__.py` + 6 个测试文件（75 用例）。
- 更新既有测试以匹配已修复语义：`packages/core/tests/test_usage.py`（`TestMissingUsage` 语义）、`test_llm_json_modes.py`（plain call 计入 unknown calls）、`test_glossary_agents.py`（非法 terms 抛异常）、`test_orchestrator_contract.py`（单次锁）；Stage 5 的 `test_stage5_reliability_baseline.py`、`storage_contract.py`、`test_stage5_storage_contract.py` 按 Stage 5“修复后翻转断言”的约定更新（Stage 5 其余文件/全部文档未改）。
- 未删除/跳过/放宽断言来掩盖回归；Stage 5 文档保持原文（历史证据）。

**文档**

- 本目录 12 份 Stage 6 报告 + `maintenance/knowledge/data-model/RELIABILITY_STATE_CONTRACTS.md`（长期契约说明）。
- `docs/development/desktop.md` 与 `docs/zh/development/desktop.md` 并发章节更新（反映默认 8/1–32 上限；未改其他用户/开发文档）。
- Stage 2–5 的 105 份 `maintenance/` 文档未修改。

---

## 5. 兼容性与验证摘要

- **无 DB schema/迁移变更**：SQLite `user_version` 保持 3；无新表/列；`usage.json` 为兼容的 schema_version=3 附加字段（`source_snapshots` 可选；`usage_unknown_calls`/`usage_partial_calls` 新增计数；`UsageSample.partial` 事件字段默认 false）。
- **无公开 API 形状/提示词/缓存指纹/依赖/打包配置变更**：未改 `Storage` Protocol 方法签名、HTTP 路由/DTO、Prompt 模板、路由指纹、依赖清单/锁/构建脚本；`ExportDependencies` 新增可选 `private_dir=None` 默认字段；`LocalRuntime` 新增可选 `max_workflows=None` 与 env 配置；`docs/development/desktop.md` 文档同步。
- **测试**：Stage 6 75 passed（4.54s）；Stage 5 69 passed（6.68s）；全量 Core 4066 passed、2 failed（均为 HEAD 基线同样存在的 Windows 环境失败：`test_public_names_resolve` 大小写不敏感路径、`test_waves_give_the_same_result_for_any_timing` 未关闭 SDK Project 的 Windows 文件锁）、18 skipped、85 subtests passed（134.45s）；后端+桌面全量 987 passed、4 failed（既有 Windows 创建符号链接权限 `WinError 1314`，均在 `test_desktop_export.py`/`test_local_backend.py` 的 symlink 用例）、10 skipped（51.92s）。详见 [TEST_RESULTS.md](TEST_RESULTS.md)。
- **剩余风险**：见 [REMAINING_RISK_REGISTER.md](REMAINING_RISK_REGISTER.md)。
