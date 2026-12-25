# Stage 5 存储契约测试报告（STORAGE_CONTRACT_TEST_REPORT）

> 状态：Stage 5 存储契约隔离实测（实测/隔离测试；未修改正式业务行为）
> 基线：main @ f85d2229（2026-12-25）
> 证据标记：VERIFIED / INFERRED / UNKNOWN / CONFLICTING（依次表示实测、静态推断、未验证、冲突证据）

## 1. 范围与方法

- 共享契约实现：[`packages/core/tests/stage5/storage_contract.py`](../../../packages/core/tests/stage5/storage_contract.py)，共 10 个场景（`CASES`），同一组输入/断言分别在 `FileStorage` 与 `SqliteStorage` 上运行；每个场景使用独立临时目录，结束后关闭连接。
- 测试入口：[`test_stage5_storage_contract.py`](../../../packages/core/tests/stage5/test_stage5_storage_contract.py)（`test_storage_contract_all_cases[file|sqlite]`、`test_postgres_hook_does_not_fake_results`）。
- 被测接口：`wenyi_core.storage.protocol.Storage` / `ArtifactStorage` 的公开方法（[`protocol.py`](../../../packages/core/wenyi_core/storage/protocol.py)），以及 `FileStorage`（[`file.py`](../../../packages/core/wenyi_core/storage/file.py)）、`SqliteStorage`（[`sqlite.py`](../../../packages/core/wenyi_core/storage/sqlite.py)）、`RunStore`（[`run_store.py`](../../../packages/core/wenyi_core/storage/run_store.py)）、`GlossaryStore`（[`glossary/store.py`](../../../packages/core/wenyi_core/glossary/store.py)）。
- 运行环境：lab 虚拟环境 + `_wenyi_stage5_lab/src` 覆盖层，仅临时/合成数据，无网络、无真实 LLM、无 PostgreSQL/Redis 服务。命令与完整 pytest 日志见 [TEST_INFRASTRUCTURE_DESIGN.md](../../knowledge/testing/TEST_INFRASTRUCTURE_DESIGN.md) 与 `_wenyi_stage5_lab/logs/stage5_infra_pytest.txt`。
- 结构化结果：`_wenyi_stage5_lab/contract/storage_contract_report.json`（由 `python -m tests.stage5.storage_contract --work-root <lab>/temporary/contract_work --out <lab>/contract/storage_contract_report.json` 生成）。

## 2. 总体结果（VERIFIED）

| 后端 | 场景数 | 通过 | 失败 | 显式标注的跨后端差异 |
| --- | ---: | ---: | ---: | --- |
| FileStorage | 10 | 10 | 0 | `state_lock_nested_rollback`、`formal_artifact_write`、`readonly_snapshot` |
| SqliteStorage | 10 | 10 | 0 | 同上 |
| PostgreSQL | — | — | — | **未运行**（`status=not_run`、`claimed=false`，无隔离服务） |

pytest：`69 passed`（含本文件 3 个用例与其余 Stage 5 用例），本次运行 6.54 s。

## 3. 逐场景结果

| # | 场景（`CASES` 名称） | 期望 | 实测证据（两后端共同项） |
| ---: | --- | --- | --- |
| 1 | `manifest_and_init` | 相同 | 初始 `exists()==False`、`load_manifest()` 抛 `FileNotFoundError`；`stage_document` 后 manifest 尚未提交（`exists()==False`）；`save_manifest` 后可见且章节状态为 `pending`；空串 `target=""` 原样保留；`ensure_source_identity` 匹配返回摘要、不匹配抛 `ValueError`；`begin_initialization` + `init_from_document` 后 `initialized==True`、2 章均 pending，`set_chapter_status(1,"done")` 后 `pending_chapters()==[0]`。 |
| 2 | `artifacts_records_and_keys` | 相同 | 自定义 JSON 产物写/读/更新/删除；JSONL 追加 2 条顺序一致、删除后记录为空且不再列出；非法 key（`""`、`../x.json`、`/abs.json`、`a//b.json`、`a\b.json`、`C:/x.json`）6/6 抛 `ValueError`；重复删除幂等。 |
| 3 | `events_and_checkpoints` | 相同（行形状差异见 §4） | 4 条事件按追加顺序返回；按类型过滤 2 条 `batch_glossary_extracted`；`limit=1` 返回最后一条 `synthetic_finished`；`completed_batch_glossary_keys(1)=={"0:3","3:2"}`，未出现章节为 `set()`。File 行字段无额外键；SQLite 额外带 `_id`、`_ts`。 |
| 4 | `usage_commit_recover` | 相同 | `prepare_usage_commit({"usage.json":..., "reviews/review-001/usage.json":...})` 后 journal 存在而账本未发布；`recover_usage()` 连调两次幂等发布，pending 删除；外部改写账本后 `recover_usage()` 抛 `ValueError("...changed outside...")` 且 pending 保留；非法目标 `custom/usage.json`、`reviews/not-a-review/usage.json` 均抛 `ValueError`。 |
| 5 | `chapter_and_export_snapshot` | 相同 | `save_chapter` 更新段落；`save_chapter_with_status` 同时更新章节与 manifest 状态；`pending_chapters()==[0]`；`create_export_snapshot(actual_sha256=摘要)` 后修改正式章节不影响快照，修改快照返回的 manifest 也不回写；快照缺失章节抛 `FileNotFoundError`；错误摘要抛 `ValueError`；`read_artifact("manifest.json")` 与 `read_artifact("chapters/ch0.json")` 读到正式状态。 |
| 6 | `glossary_lifecycle` | 相同 | `upsert_term`：首次 `inserted`（`first_chapter=3`）；同 target 新增别名返回 `unchanged`，别名合并为 `["Annie","Anne"]`、保留 `first_chapter=3` 与 reading/gender/note；不同 target 返回 `conflict`，保留旧译 `安`、状态 `conflict`，`open_conflicts()` 记录 `(Ann, 安, 安妮, chapter=4, resolved=0)`，`stats()=={"terms":1,"open_conflicts":1}`；列表分页（`q="ann"`、`term_type="person"`/`"organization"`）、`get_terms`、`terms_in` 按 ASCII 词边界匹配；`resolve_term` 更新译文并置 `ok` 但冲突仍需 `mark_conflicts_resolved` 才从待处理列表消失；`delete_term` 首次 `True` 再次 `False`，统计归零。 |
| 7 | `state_lock_nested_rollback` | **显式差异** | 见 §4.1；两后端各自断言文档化行为，不强行等同。 |
| 8 | `formal_artifact_write` | **显式差异** | 见 §4.2。 |
| 9 | `readonly_snapshot` | **显式差异/共同结果** | 关闭后以 `create=False` 打开并执行 `all_terms()`、`load_manifest()`、`load_chapter(0)`、`read_artifact("custom/note.json")`；除锁文件/`-shm` 的锁簿记外，状态文件字节、mtime 与文件集合前后一致；对缺失状态目录读取 `all_terms()==[]`、`load_manifest()` 抛 `FileNotFoundError` 且不创建任何文件。 |
| 10 | `backup_restore_roundtrip` | 相同 | 关闭后复制状态（SQLite 复制 `state.sqlite3` 及存在的 sidecar；File 复制整个运行目录）到备份并恢复到新目录，以 `create=False` 打开：manifest 摘要、2 章、章节 target/状态、术语 `Ann→安`、用量 calls=1、事件 1 条、最新 Review `review-001` 全部复原。 |

## 4. 显式跨后端差异（不强制 PASS 为“相同”）

### 4.1 `state_lock` 嵌套/外层失败语义（R-11）

- **SqliteStorage（实测，`verdict=sqlite_savepoint_rollback`）**：外层 `state_lock` 内写 `lock/outer.json`，嵌套 `state_lock` 写 `lock/inner.json` 后抛错；嵌套期间读到的 `inner.json` 仍是旧值 `{"stage":"before"}`，外层提交后仍为旧值，`outer.json` 为 `{"stage":"kept"}`。外层作用域内写两个文件后抛错，二者全部回滚：`outer.json` 保持 `{"stage":"kept"}`，`second.json` 为 `None`。
- **FileStorage（实测，`verdict=file_lock_only_no_rollback`）**：同一操作下嵌套写入立即持久，`inner.json` 在嵌套期间/提交后均为 `{"stage":"inner-write"}`；外层失败后 `outer.json=="{"stage":"outer-failed"}"` 且 `second.json` 已存在。`RunStore.state_lock`（[`run_store.py`](../../../packages/core/wenyi_core/storage/run_store.py) 约 217–245 行）只获取 OS 锁并复用外层锁，不做事务回滚；SQLite 在 [`sqlite.py`](../../../packages/core/wenyi_core/storage/sqlite.py) 约 377–405 行用 `BEGIN IMMEDIATE`/`SAVEPOINT` 实现回滚。
- **影响（INFERRED）**：File 后端上依赖“复合写失败自动回滚”的调用方会留下部分写入；Stage 5 未修改业务代码，只固定契约。PostgreSQL 的同类行为未实测（`UNKNOWN`）。

### 4.2 正式状态名的通用产物写入

- **FileStorage（实测，`verdict=file_rejects_formal_generic_write`）**：`write_artifact("manifest.json", ...)` 与 `write_artifact("chapters/ch0.json", ...)` 均抛 `ValueError`（含 `reserved`），因 `RunStore._require_mutable_artifact`（[`run_store.py`](../../../packages/core/wenyi_core/storage/run_store.py) 约 673–676 行，配合约 639–646 行 `_formal_artifact`）把正式状态留给 `save_manifest`/`save_chapter*`。
- **SqliteStorage（实测，`verdict=sqlite_accepts_generic_formal_write`）**：同名键可直接经 `write_artifact` 写入并立即被 `load_manifest()`/`load_chapter(0)` 读到；与 SQLite 把正式状态与普通产物统一存于 `artifacts` 表的结构一致。

### 4.3 其他已记录差异

- **事件行形状（实测）**：`SqliteStorage.list_events` 返回的每行额外带 `_id`、`_ts`（[`sqlite.py`](../../../packages/core/wenyi_core/storage/sqlite.py) 约 1249–1270 行），File 直接返回 JSONL 原始字段；事件名、顺序与 `limit` 语义一致。快照工具在比较前会剥离 `_` 前缀字段以归一化。
- **只读快照范围（实测+静态）**：两端 `create=False` 下的 `all_terms()`/manifest/chapter 读取不改变状态数据。`FileStorage.stats()` 与术语写方法会经 `_g` 打开可写 `GlossaryStore` 并设置 WAL（[`file.py`](../../../packages/core/wenyi_core/storage/file.py) 约 90–94、261–262 行），因此契约的只读场景不调用这些写路径；只读 `all_terms()` 在 [`file.py`](../../../packages/core/wenyi_core/storage/file.py) 约 237–242 行与 [`sqlite.py`](../../../packages/core/wenyi_core/storage/sqlite.py) 约 1324–1330 行使用临时副本读取。
- **初始化标记键名（静态）**：File 使用文件 `.initializing.json`（`RunStore.initialization_path`），SQLite 使用产物键 `initializing.json`；完整性工具同时识别二者。该差异来自源码结构，测试以各后端对应键验证 `initialization_pending`。
- **File 目录列表范围（静态）**：`FileStorage.list_artifacts` 遍历运行目录（可见正式文件、锁文件等）；SQLite 只列 `artifacts` 表键。契约只对自定义前缀 `custom/` 与正式 `read_artifact` 做等值断言，快照工具按各自后端过滤。

## 5. 备份/恢复专项（SQLite，VERIFIED）

由 [`test_stage5_backup_restore.py`](../../../packages/core/tests/stage5/test_stage5_backup_restore.py) 在临时目录实测：

1. **静止状态复制恢复**（`test_quiescent_file_copy_restore_roundtrip`）：关闭存储后复制 `state.sqlite3`，恢复目录快照与原目录快照完全相同，`full_integrity_report` 0 发现，指纹 `quick_check=="ok"`。
2. **在线 backup API**（`test_online_sqlite_backup_api_captures_uncheckpointed_wal_writes`）：存储打开并写入 `custom/online-marker.json` 与术语 `Online→在线` 后，`sqlite3.Connection.backup` 生成备份；恢复后两个写入均存在、完整性 0 发现、快照与原状态一致（原状态在 `close_all` 后比较）。运行中观察到 `state.sqlite3-wal` 存在，说明写入尚未 checkpoint 时备份仍有效。
3. **仅复制主库文件的风险**（`test_db_only_copy_while_wal_active_silently_loses_uncheckpointed_artifact`）：运行中只复制 `state.sqlite3` 到新目录，副本可打开、manifest 存在、完整性检查 0 发现，但 `custom/uncheckpointed.json` 为 `None`（写入只在 WAL 中）——**静默丢失最近提交**。详见 [`DATA_INTEGRITY_AUDIT.md`](../../audit/reliability/DATA_INTEGRITY_AUDIT.md)。
4. **损坏备份拒绝**（`test_corrupted_backup_is_rejected_without_modifying_the_file`）：内容为 `not a sqlite database` 的 `state.sqlite3` 经 `SqliteStorage(create=False).load_manifest()` 抛 `WenyiError`，`code=="database_corrupt"`，消息含 `backup` 提示，文件字节前后不变。
5. **缺失数据库只读打开**（`test_missing_database_is_not_created_by_read_only_open`）：空目录 `load_manifest()` 抛 `FileNotFoundError`、`all_terms()==[]`，目录保持为空。

File 后端的备份恢复仅在共享契约场景中验证“关闭后整目录复制恢复”；运行中并发复制 File 目录的一致性**未验证（UNKNOWN）**。

## 6. PostgreSQL / Redis 状态

- **PostgreSQL：未运行（blocked，无隔离服务）**。lab 环境未提供 `WENYI_TEST_DATABASE_URL` 或隔离 PostgreSQL；`postgres_contract_hook()` 仅返回 `status=not_run`、`hook=designed`、`claimed=false`；即使传入 URL 也未执行任何 PG 断言，不伪造通过结果。因此 `PostgresStorage` 的锁、契约、备份与迁移行为均未在 Stage 5 验证（`UNKNOWN`），仅有 Stage 4 静态审计与仓库既有测试资产可参考。
- **Redis：不在存储协议内**。`Storage`/`ArtifactStorage` 协议（[`protocol.py`](../../../packages/core/wenyi_core/storage/protocol.py)）不包含 Redis 方法；Redis 属于 Web API 的队列/缓存等基础设施，本次未运行也未验证（`UNKNOWN`），不将其计入存储契约结果。
- **术语冲突在 PG 上未测试**：File/SQLite 的冲突/解决/删除已实测一致；PostgreSQL 的 `upsert_term`/冲突表行为未实测。

## 7. 证据索引

- 测试：`packages/core/tests/stage5/test_stage5_storage_contract.py::test_storage_contract_all_cases[file|sqlite]`、`::test_postgres_hook_does_not_fake_results`；`packages/core/tests/stage5/test_stage5_backup_restore.py`（5 项）。
- 结果：`_wenyi_stage5_lab/contract/storage_contract_report.json`；pytest 输出 `_wenyi_stage5_lab/logs/stage5_infra_pytest.txt`（`69 passed, 1 warning in 6.54s`）。
- 相关文档：[TEST_INFRASTRUCTURE_DESIGN.md](../../knowledge/testing/TEST_INFRASTRUCTURE_DESIGN.md)、[DATA_INTEGRITY_AUDIT.md](../reliability/DATA_INTEGRITY_AUDIT.md)、[DATABASE_BLOCKING_AND_ACCESS_AUDIT.md](DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)。
