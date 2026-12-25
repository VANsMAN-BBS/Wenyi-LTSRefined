# R-11 Storage 事务契约（R11_STORAGE_TRANSACTION_CONTRACT）

> 状态：Stage 6 已实施并验证（File 通用 `state_lock` 回滚与 SQLite savepoint 对齐；专用 journal 协议边界明确）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测/源码） / `INFERRED` / `UNKNOWN` / `CONFLICTING`

---

## 1. 根因（`VERIFIED`）

Stage 5 共享存储契约 `state_lock_nested_rollback` 复现：

- `SqliteStorage.state_lock` 用 `BEGIN IMMEDIATE` + 嵌套 `SAVEPOINT state_N`；内层异常 `ROLLBACK TO/RELEASE` 内层写，外层异常回滚整个事务。
- `FileStorage`/`RunStore.state_lock` 只有 OS 文件锁（`exclusive_file_lock(.state.lock)`），没有回滚：内层/外层异常后写入仍留在文件里；嵌套调用仅复用锁标记。

## 2. 修复内容（`VERIFIED`）

`packages/core/wenyi_core/storage/run_store.py`：

- 新增线程本地事务栈 `self._state_local.tx_stack` 与 `_transaction_frame()`：
  - 外层 `state_lock` 建立帧；嵌套 `state_lock` 建立子帧；
  - `_record_undo(path)` 首次触碰某文件时保存原字节（文件不存在记 `None`），同一帧内重复写入只记一次；
  - 子帧成功退出时合并进父帧（父帧保留更早的原字节）；子帧失败只恢复子帧并继续外层；外层失败逆序恢复全部文件（有原字节则 `open(...,"wb")` 写回，原来不存在则 `os.remove`）；
  - `_rollback_frame` 清理 `_state_local.publication` 缓存并失效 `_batch_glossary_event_cache`；回滚本身失败时抛出包含原因的错误（不静默吞掉）。
- 覆盖的普通状态写入：
  - `_write_json_tx`（`save_manifest`/`set_chapter_status`/`save_chapter`/`save_annotation_contexts`/`save_analysis`/`save_usage`/初始化标记等）；
  - `RunStore.write_artifact` / `delete_artifact` / `append_artifact_record`（记录 `FileArtifacts._artifact_path` 后委托原实现）；
  - `RunStore.log_event`（记录 `events.jsonl` 原字节）；
  - 所有文件访问使用 `to_io_path` 扩展长度路径（通过 `test_file_storage.py` 的静态检查）。
- **明确排除的专用恢复协议**（不伪装为通用事务）：
  1. `save_chapter_with_status` 的 `ChapterPublication`：`_record_undo` 不记录其 journal/chapter/manifest；其设计是“写重做日志→逐文件发布→删除日志”，中途失败保留 journal 供下次打开恢复。这与既有 `test_file_storage.py`（如 `test_second_formal_replace_failure_is_invisible_to_public_readers`、`test_retry_after_journal_removal_failure_does_not_rewrite_formal_files`）契约一致。
  2. `prepare_usage_commit`/`recover_usage` 两阶段用量 journal：其写入/删除不使用 `_write_json_tx`、不记录 undo；两阶段发布协议自己负责恢复（见 `R02_USAGE_LEDGER_IDEMPOTENCY.md`）。SQLite 中同一连接的事务会一并回滚/提交。
  3. `WorkspaceStorage`：构造时设置 `self._run.transactional_state = False`，因为 workspace publication 拥有自己的 `WORKSPACE_PENDING` 重做日志与 `recover()`；其 `publish` 中途失败必须保留 journal（既有 `test_workspace_publication.py` 契约）。
- `FileStorage` 委托的 `state_lock`/`save_*`/`write_artifact`/`log_event` 等自动获得上述语义。未修改 `Storage` Protocol 公开方法签名。

## 3. 统一后的契约（`VERIFIED` 测试）

`packages/core/tests/stage6/test_r11_storage_transactions.py`（15 个用例，File/SQLite 参数化）：

| 场景 | File | SQLite |
| --- | --- | --- |
| 嵌套成功 | 两帧写入均提交 | 嵌套 savepoint 释放，提交 |
| 内层失败 | 内层写入恢复原值/删除新文件；外层继续 | `ROLLBACK TO` 内层 savepoint；外层继续 |
| 外层失败（含已提交的内层与部分写） | 所有被记录文件恢复原值/删除新文件 | 整事务回滚 |
| `delete_artifact` + `log_event` 后外层失败 | 删除的文件恢复、事件行恢复 | 同一事务回滚 |
| `save_chapter`/`save_manifest` 后外层失败 | 两文件恢复 | 两文件回滚 |
| `BaseException`（模拟中断） | 回滚，重试成功 | 回滚，重试成功 |
| File/SQLite 同一业务序列最终状态 | 完全一致（artifact 存在性/章节 target/事件） | 同左 |
| `save_chapter_with_status` 外层失败 | **边界**：已完成的发布保持新章节+done（协议自有 journal；中途失败保留 journal 供恢复） | 随外层事务回滚为旧章节+pending |

**Stage 5 契约测试更新**：`packages/core/tests/stage5/storage_contract.py` 的 `state_lock_nested_rollback` 预期由 `documented_difference` 改为 `same`（verdict `transactional_rollback`，两后端均断言内层/外层回滚）；`test_stage5_storage_contract.py` 移除该差异项并断言新 verdict。Stage 5 其余测试与全部 Stage 5 文档未改。

## 4. 边界与剩余风险

- **事务覆盖边界**：File 的 `state_lock` 回滚覆盖 RunStore 受管状态文件（JSON/JSONL/artifacts/章节/事件）；不覆盖 `source/` 解析缓存、独立 `glossary.db`（自身 SQLite 事务）、目录 rmtree/初始化重建（`begin_initialization` 的 `shutil.rmtree` 不在 undo 日志内；初始化失败重建按既有流程）。`ChapterPublication`、两阶段 usage journal、`WorkspaceStorage` 各自保留专用 journal 恢复语义；业务代码不得假设 File `state_lock` 会回滚这三类文件。
- **崩溃/掉电**：File undo 日志保存在进程内存中；进程在 `state_lock` 中途被硬杀时无法回滚未完成的普通写入（与旧 File 行为相同，无磁盘事务日志）；SQLite 依赖自身 WAL/回滚日志。掉电/目录 fsync（Stage 4 R-17）仍为未验证风险。
- **Windows 临时目录**：本机默认 TEMP 不可写导致 SQLite 大事务 spill 临时文件时 `SQLITE_CANTOPEN`；测试通过将 TEMP/TMP 指向可写实验临时目录规避（环境问题，非本次 File 改动）。
- **PostgreSQL**：未运行，PG 的 `state_lock` 事务语义仍基于源码静态（`pg_advisory_xact_lock` + savepoint），本阶段未验证。
- **未覆盖的 File 边界**：`begin_initialization` 的 rmtree/重建、`source/` 缓存、`glossary.db` 的回滚未在本次测试中覆盖（`UNKNOWN`）；真实 File 样例未测。
