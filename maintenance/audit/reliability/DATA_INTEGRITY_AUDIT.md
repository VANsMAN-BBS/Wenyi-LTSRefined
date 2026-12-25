# Stage 5 数据完整性审计（DATA_INTEGRITY_AUDIT）

> 状态：Stage 5 数据完整性工具与隔离实测（实测/隔离测试；未修改正式业务行为）
> 基线：main @ f85d2229（2026-12-25）
> 证据标记：VERIFIED / INFERRED / UNKNOWN / CONFLICTING（依次表示实测、静态推断、未验证、冲突证据）

## 1. 范围与证据

- 完整性工具实现：[`packages/core/tests/stage5/integrity.py`](../../../packages/core/tests/stage5/integrity.py)；测试：[`test_stage5_infrastructure.py`](../../../packages/core/tests/stage5/test_stage5_infrastructure.py)（完整性/合成/provider/故障部分，49 项）与 [`test_stage5_backup_restore.py`](../../../packages/core/tests/stage5/test_stage5_backup_restore.py)（5 项）。
- 本次实测证据（均在 lab，位于仓库外）：
  - `_wenyi_stage5_lab/logs/stage5_infra_pytest.txt`：`69 passed, 1 warning in 6.54s`；
  - `_wenyi_stage5_lab/integrity/original_samples_verification.json`：原始样例只读哈希复核；
  - `_wenyi_stage5_lab/integrity/real_sample_readonly_facts.json`：样例库只读指纹；
  - `_wenyi_stage5_lab/synthetic/summary.json` 与 `synthetic/*.json`：合成状态生成与完整性；
  - `_wenyi_stage5_lab/contract/storage_contract_report.json`：共享契约与备份恢复。
- 未读取、未复制、未输出任何真实书籍正文、真实书名、用户密钥；真实样例只做哈希、SQLite 只读表计数/完整性检查与结构化统计。

## 2. 原始样例未被修改（VERIFIED）

执行只读校验命令（不写入样例目录）：

```powershell
python -m tests.stage5.integrity verify-manifest `
  --root <workspace>/sample `
  --manifest <lab>/inventory/original_manifest.json `
  --out <lab>/integrity/original_samples_verification.json
```

结果（`original_samples_verification.json`，最终复核只针对 Wenyi 项目，`--no-extra`）：

| 字段 | 值 |
| --- | ---: |
| `manifest_file_count`（Wenyi 项目） | 27 |
| `manifest_total_bytes` | 247,026,194 |
| `checked_files` / `matched_files` | 27 / 27 |
| `checked_bytes` | 247,026,194 |
| `missing` / `size_mismatch` / `hash_mismatch` / `extra_files` | 全部 `[]` |
| `unchanged` | `true` |

- Wenyi 清单（`inventory/original_manifest_wenyi27.json`，由完整清单过滤 `sanple` 得到）覆盖 P1/P2/P3 三个项目目录（各 9 个文件：5 个 `.lock`、1 个 `project.json`、2 个 `.epub`、1 个 `state.sqlite3`）。27 个文件逐字节 SHA-256 与初始清单一致。
- 初始完整清单（37 项）还包含 `sanple/` 的 10 个非 Wenyi 文件（`.zip`/`.exe`/`.rar`）。`sanple/` 已从 Wenyi 分析中排除，不参与 Wenyi 完整性结论；最终复核不读取/不分析该目录，且未执行其中任何文件。
- 同一只读复核确认 `samples/pristine/P1..P3` 各 9/9 文件与清单一致（合计 27/27，247,026,194 字节；`integrity/final_verification.json`）。
- 该校验只读文件；原始样例目录在本次任务中未被写入、移动或删除。

## 3. 真实样例只读指纹（VERIFIED）

对 `_wenyi_stage5_lab/samples/pristine/P1..P3` 的 `state.sqlite3` 使用 `mode=ro` 只读连接运行 `sqlite_fingerprint()`，并把文件 SHA-256/字节数与原始清单比对：

| 别名 | pid | DB 字节 | SHA-256 与清单一致 | 字节数一致 | `quick_check` | `user_version` | `artifacts` | `artifact_records` | `chapter_statistics` | `glossary` | `term_conflicts` | `segment_revisions` | 指纹耗时 ms |
| --- | --- | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| P1 | `0c0de7d6defe4470` | 57,233,408 | 是 | 是 | ok | 3 | 1,063 | 6,898 | 60 | 2,183 | 142 | 5,306 | 251.048 |
| P2 | `104d9c541b4342e4` | 94,420,992 | 是 | 是 | ok | 3 | 7,369 | 36,574 | 55 | 4,731 | 90 | 5,195 | 450.269 |
| P3 | `98b43d653fbd4144` | 84,840,448 | 是 | 是 | ok | 3 | 1,042 | 7,144 | 17 | 4,053 | 169 | 7,853 | 355.633 |

- Reader 投影表（`sample_schema_inventory.json`）：`reader_chapters`/`reader_segments` 分别为 P1 29/1,374、P2 12/728、P3 12/4,487，均只覆盖部分章节（与 `chapter_statistics` 行数 60/55/17 不等）；这是真实样例的懒投影状态，不是本次工具造成。
- 语义计数（`sample_content_profile.json`）：未解决冲突 `open_conflicts` 为 142/90/167，其中 P3 的 `term_conflicts` 总行 169 表示有 2 条已标记解决；`glossary.status="conflict"` 为 78/83/110 条；`events.jsonl` 记录 5,961/36,050/6,278 条；`reviews/review-*` 产物 758/547/853 个。
- 原始样例清单显示三份样例均无 `-wal`/`-shm` 伴随文件；本次只读指纹打开前后均未在样例副本产生持久化修改（`mode=ro`，未执行 checkpoint/写入）。

## 4. 完整性工具检查项与测试结果（VERIFIED）

### 4.1 工具能力

| 函数 | 作用 |
| --- | --- |
| `snapshot_storage(store, check_side_effects=True)` | 通过公开协议读取 manifest、章节（哈希/段落数/目标数）、术语表、冲突、用量、事件、Review 结果键与哈希、其他产物哈希、pending 标记；在读取前后对运行目录做状态签名（忽略 `.lock`、`-shm` 与 0 字节 `-wal` 锁簿记），把检查过程自身造成的修改记录为 `read_side_effects`。 |
| `check_state_integrity(store, snapshot=...)` | 输出带类别的 findings：`missing`（manifest/章节缺失）、`uncommitted`（`usage-pending.json`、初始化标记、孤儿章节）、`inconsistent`（来源摘要格式、重复章节索引、章节 index 不一致、术语/冲突统计不符、用量账本非法、事件字段缺失、批次术语检查点与事件不一致、最新 Review 不一致）、`tool_caused`（快照读取产生副作用）。 |
| `diff_snapshots` / `compare_snapshots` | 对比前后快照的 manifest、章节、术语、其他产物、用量/事件/Review 摘要、pending 标记；分类为 missing/uncommitted/changed 等 findings。 |
| `storage_fingerprint` / `sqlite_fingerprint` | File 后端逐文件 SHA-256（打开中的锁文件标记 `open_handle`）；SQLite 只读连接输出 `quick_check`、`user_version`、页统计、表行数、显式索引列表及文件校验和。 |
| `verify_original_manifest` | 按清单逐文件核对大小与 SHA-256，并检测缺失与多余文件；只读。 |

### 4.2 测试实际结果（节选，全部通过）

| 测试（各 Stage 5 测试文件，见 §1） | 实际断言结果 |
| --- | --- |
| `test_integrity_clean_state_has_no_findings[file|sqlite]` | 3 章×6 段合成状态 `findings==[]`；SQLite 指纹 `quick_check=="ok"`、`glossary==4` 行；File 指纹含 `manifest.json`/`usage.json`/`events.jsonl` |
| `test_integrity_detects_missing_chapter[file|sqlite]` | 删除 `chapters/ch1.json`（File 直接删文件；SQLite `delete_artifact`）后得到 `missing/chapter_missing`，快照差异 `chapters.1` 归入 missing |
| `test_integrity_detects_uncommitted_markers_and_orphan_chapter[file|sqlite]` | `usage-pending.json` → `uncommitted/usage_commit_pending`；`.initializing.json`/`initializing.json` → `uncommitted/initialization_pending`；孤儿 `chapters/ch9.json` → `uncommitted/orphan_chapter_artifact` |
| `test_integrity_detects_inconsistent_manifest[file|sqlite]` | 复制章节索引造成重复后得到 `inconsistent/manifest_duplicate_chapter_index`（scope `manifest.chapters[1]`） |
| `test_integrity_detects_tool_caused_side_effect[file|sqlite]` | 让 `all_terms()` 读取时写入 `tool-side-effect.tmp`，得到 `tool_caused/snapshot_read_side_effect`，`read_side_effects.added` 含该文件 |
| `test_integrity_compare_classifies_missing_added_and_pending_changes` | 删除/新增产物、写入 pending 后，差异分别进入 `missing`（`artifacts.custom/data.json`）、`added`（`artifacts.custom/added.json`）、`pending`（`pending.usage_pending`），分类计数符合预期 |
| `test_verify_manifest_detects_tampering_without_writing` | 篡改内容 → `hash_mismatch=["a.txt"]`；删除文件 → `missing=["sub/b.txt"]`；新增文件 → `extra_files=["extra.txt"]`；不写回被测目录 |
| `test_synthetic_generation_is_complete_and_integrity_clean[file|sqlite]` | 生成结束时 `integrity.findings==[]`、`summary.clean==true`，清单/术语/事件/Review/用量计数与参数一致 |
| `test_storage_contract_all_cases[file|sqlite]` | `readonly_snapshot` 断言检查前后状态文件字节、mtime、文件集合一致（锁簿记除外）；两端 `backup_restore_roundtrip` 恢复 7 项状态一致 |
| `test_quiescent_file_copy_restore_roundtrip` | 恢复库 `full_integrity_report.findings==[]`，`quick_check=="ok"`，快照与原库完全一致 |
| `test_online_sqlite_backup_api_captures_uncheckpointed_wal_writes` | 在线 backup 恢复后 `online-marker.json` 与 `Online→在线` 术语存在，完整性 0 发现 |
| `test_corrupted_backup_is_rejected_without_modifying_the_file` | 垃圾字节库打开抛 `WenyiError(code="database_corrupt")`，错误提示含备份建议，文件字节不变 |
| `test_missing_database_is_not_created_by_read_only_open` | 缺失库 `load_manifest()` 抛 `FileNotFoundError`、`all_terms()==[]`，目录仍为空 |

## 5. 备份/恢复与 WAL 实测发现（VERIFIED）

1. **静止复制可用**：关闭存储后复制 `state.sqlite3`（含已有 sidecar）到备份并恢复到新目录，清单、章节、术语、用量、事件与 Review 结果全部一致，完整性检查 0 发现。
2. **在线 backup API 可用**：存储打开并写入未 checkpoint 数据后，用 SQLite `Connection.backup` 生成的备份包含 WAL 中的 `custom/online-marker.json` 与新增术语（恢复后完整）。
3. **仅复制主库文件会静默丢失未 checkpoint 数据**：在 `state.sqlite3-wal` 存在时只复制 `state.sqlite3`，副本能正常打开、manifest 与历史状态存在、`full_integrity_report` 返回 0 发现，但写入只落在 WAL 中的 `custom/uncheckpointed.json` 读回为 `None`；原目录在关闭后仍保留该数据。**结论**：SQLite 运行中备份必须使用 SQLite backup API 或同时一致复制 `-wal`/`-shm`（更稳妥是停机/关闭后复制或使用在线备份 API），不能只复制主库文件；且不要依赖事后完整性检查发现此类丢失。
4. **损坏备份被拒绝**：损坏文件不会被当作空状态继续写入，抛 `database_corrupt` 并保留原字节。
5. **File 后端**：仅验证了关闭后整目录复制恢复一致性；运行中并发复制 File 状态目录、部分文件复制失败等场景未验证（`UNKNOWN`）。

## 6. 数据丢失/完整性决策表

| 场景/对象 | 事实或推断 | 分类 | 证据 |
| --- | --- | --- | --- |
| 原始样例 Wenyi 项目文件（27 个，247,026,194 字节） | 逐文件 SHA-256 与清单一致，无缺失/改动 | **无丢失（已确认）** | `original_samples_verification.json`、`final_verification.json`（VERIFIED） |
| 合成状态在 File/SQLite 生成并可读回 | 计数/哈希/术语/事件/Review/用量一致，完整性 0 发现 | **无丢失（已确认，仅合成状态）** | `synthetic/*.json`、生成测试（VERIFIED） |
| 真实样例 SQLite 文件结构 | 三份 DB `quick_check=ok`、`user_version=3`、SHA-256 与清单一致 | **结构完整（只读观察）** | `real_sample_readonly_facts.json`（VERIFIED） |
| File `state_lock` 内层/外层失败 | 内层失败不回滚内层写入；外层失败仍留下部分文件；不会自动恢复一致 | **部分写入/逻辑回滚缺失（已确认）** | `state_lock_nested_rollback`（VERIFIED；R-11） |
| SQLite 运行中仅复制主库文件 | 副本看似完整且完整性检查干净，但最近只在 WAL 中的写入静默丢失 | **静默丢失（已确认可复现，仅限该备份方式）** | `test_db_only_copy_while_wal_active_silently_loses_uncheckpointed_artifact`（VERIFIED） |
| SQLite 在线 `Connection.backup` / 关闭后复制 | 备份包含 WAL 中数据，恢复后快照一致 | **可恢复（已确认）** | `test_online_sqlite_backup_api_captures_uncheckpointed_wal_writes`（VERIFIED） |
| SQLite 损坏备份 | 打开失败并提示 `database_corrupt`，不覆盖、不静默初始化 | **已拒绝（已确认）** | `test_corrupted_backup_is_rejected_without_modifying_the_file`（VERIFIED） |
| R-01 失败抽取后仍记录完成检查点 | 失败时返回空术语并写入 `batch_glossary_extracted` 与检查点 `{"0:1"}`；后续批次/续跑是否会遗漏术语属推断 | **检查点/术语数据风险（行为已确认，业务影响 INFERRED）** | `repro_r01_r02.json`、`test_r01_*`（VERIFIED 行为） |
| R-02 共享 tracker 重复计费 | 2 次真实调用被账本记为 3 次，再 flush 为 4 次（File/SQLite） | **账本高估（已确认，非文本数据丢失）** | `repro_r01_r02.json`、`test_r02_*`（VERIFIED） |
| R-16 无 usage 样本跳过记账 | `record(None)` 不增加 calls；provider 是否实际计费未知 | **账本低估风险（运行时行为已确认，计费影响 UNKNOWN）** | `test_r16_missing_usage_sample_is_not_counted`（VERIFIED） |
| R-03 并发写覆盖/锁间隙 | 未构造双写者并发；仅单线程 `commit.after` 验证幂等 | **可能丢失更新（未复现，UNKNOWN）** | Stage 4 静态审计；本次未实测 |
| R-05 导出取消/失败清理 | 未运行真实导出器与 Desktop worker；仅模拟守卫 | **可能残留/占用（未复现，UNKNOWN）** | [FAILURE_INJECTION_REPORT.md](FAILURE_INJECTION_REPORT.md) §6 |
| R-13 Precision 发布边界 | 未运行 | **未知（UNKNOWN）** | Stage 4 静态审计 |
| R-17 File rename 无目录 fsync | 未做掉电/断电注入 | **掉电窗口可能丢失最近写入（静态推断，未验证）** | `run_store.py`/`files/atomic_write.py` 静态 |
| PostgreSQL 数据/备份/恢复 | 无隔离服务，未连接、未测试 | **未验证（UNKNOWN）** | `storage_contract_report.json` 中 `postgres.status=not_run` |
| Redis 数据 | 不在 `Storage` 协议内，未连接、未测试 | **未验证（UNKNOWN）** | [`protocol.py`](../../../packages/core/wenyi_core/storage/protocol.py) 无 Redis 方法 |
| File 损坏 JSON 处理 | 源码 `FileArtifacts.read_artifact` 将 JSON 解析失败转为 `ArtifactCorrupt` | **已设计为显式报错（静态 INFERRED；本次未单独注入损坏文件）** | [`artifacts.py`](../../../packages/core/wenyi_core/storage/artifacts.py) 约 45–55 行 |

## 7. 结论与建议

- 原始样例的 Wenyi 项目文件保持未修改（27/27 文件、247,026,194 字节哈希一致；`sanple/` 不在 Wenyi 分析范围）；真实样例库只读结构完整，未发现本次任务造成的数据变化。
- 合成状态上的完整性工具能明确区分 **缺失 / 未提交 / 不一致 / 工具自身副作用（tool_caused）**，并通过了全部正反例测试；工具在 File 与 SQLite 上均可运行。
- 备份操作上，**SQLite 运行期间禁止只复制主库文件**；应使用 SQLite 在线备份 API 或关闭后复制（含 sidecar）。该风险是本轮新增的可复现实证事实。
- 已确认的检查点/账本缺陷（R-01、R-02）与状态锁差异（R-11）均已固化为基线测试；Stage 5 未修改业务代码，修复时需翻转相应断言并补充回归。
- 未验证范围（PG/Redis、并发写覆盖、Drop/掉电、真实导出清理、前端）保持 `UNKNOWN`，不得在后续结论中表述为已确认。

## 8. 相关文档

- [SYNTHETIC_DATASET_DESIGN.md](../../knowledge/testing/SYNTHETIC_DATASET_DESIGN.md)
- [TEST_INFRASTRUCTURE_DESIGN.md](../../knowledge/testing/TEST_INFRASTRUCTURE_DESIGN.md)
- [STORAGE_CONTRACT_TEST_REPORT.md](../database/STORAGE_CONTRACT_TEST_REPORT.md)
- [FAILURE_INJECTION_REPORT.md](FAILURE_INJECTION_REPORT.md)
- [PERFORMANCE_BENCHMARK_FRAMEWORK.md](../../knowledge/testing/PERFORMANCE_BENCHMARK_FRAMEWORK.md)
