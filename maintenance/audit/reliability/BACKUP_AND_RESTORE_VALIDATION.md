# 备份与恢复验证（Backup and Restore Validation）

> 状态：Stage 5 备份恢复实测（隔离 lab 副本与合成事件；未修改正式业务行为；PostgreSQL/Redis/Desktop 更新恢复端到端未测）
> 基线：main @ f85d2229（2026-12-25）；源码行号为基线近似位置
> 证据标记：VERIFIED / INFERRED / UNKNOWN / CONFLICTING；RPO/RTO、验收门槛与规则均为 `PROPOSED`

## 1. 范围、环境与合规边界

- 目标：用 P1/P2/P3 三份真实项目（Desktop SQLite 项目库 `state.sqlite3`）的**全新 lab 副本**验证 SQLite 在线备份、整项目目录备份/恢复、WAL 文件复制风险、字节损坏检测与恢复、并发读写下备份一致性，并复核原始样例与 pristine 副本未被改动。
- 环境：Windows 11（`Windows-11-10.0.22631-SP0`）、Python 3.12.10、SQLite 3.49.1、Stage 5 lab venv；所有工作文件位于 `_wenyi_stage5_lab/backup-restore/` 的 `copies/`、`backups/`、`restore/`、`wal_demo/`、`corruption/`、`concurrency/` 子目录；脚本与结果：`run_backup_restore.py`、`verify_originals.py`、`results.json`、`originals_reverify.json`（本文数字全部取自最终一次运行，`generated_at=2026-12-25T11:18:24+00:00`，总耗时 48.87 s）。
- 只读边界：原始样例根目录只被 `verify_originals.py` 读取三个 Wenyi 项目目录做哈希比对；其下非 Wenyi 条目（清单中 10 个）**未打开、未哈希、未执行**；`_wenyi_stage5_lab/samples/pristine/P1..P3` 只作为复制源，实验前后哈希一致。未修改任何业务代码、提示词、配置、清单、既有测试或 Stage 2–4 文档。
- 工具：SQLite 在线备份用 Python 标准库 `sqlite3.Connection.backup`；校验用只读 `immutable=1` 连接执行 `PRAGMA quick_check` / `PRAGMA integrity_check`、逐表行数与排序后行内容的 SHA-256（`logical_digest`）、文件级 SHA-256；恢复后用基线 `wenyi_core.storage.sqlite.SqliteStorage(run_dir, create=False, upgrade=False)` 打开并调用 `load_manifest()` / `stats()`。
- 未测与阻塞（`UNKNOWN`）：PostgreSQL（PATH 无 `psql`/`postgres`/`pg_ctl`/`initdb`，Docker daemon 未运行且按约束不启动）、Redis（PATH 无 `redis-server`/`redis-cli`，Docker 同上）、Desktop 完整更新备份/恢复的 Rust↔Python 端到端（仅静态核对源码）、File 后端真实样例（CLI 状态样本未在 lab 中）、PowerShell 复制、Windows 被锁定文件的复制行为。未验证项不计入成功率。
- 背景与关联：[数据库后端基准](../database/DATABASE_BACKEND_BENCHMARK.md)、[数据库阻塞审计](../database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)、[数据丢失风险评估](../reliability/DATA_LOSS_RISK_ASSESSMENT.md)、[Desktop 数据与恢复指南](../../../docs/guide/desktop-data.md)、[Web 备份指南](../../../docs/guide/web.md)。

## 2. 测试矩阵与结果总览

| 编号 | 对象 | 方法 | 重复 | 证据（`results.json`） | 结果 |
| --- | --- | --- | ---: | --- | --- |
| A1 | P1/P2/P3 `state.sqlite3` | 对 lab 副本执行 SQLite 在线备份到独立文件；校验备份并恢复到独立目录后用 Wenyi 打开 | 每项目 3 次备份 | `A1_online_backup.{P1,P2,P3}` | 3/3 通过 |
| A2 | P1/P2/P3 整项目目录（9 文件） | Wenyi 干净打开/读取/关闭后复制整目录；恢复到独立目录；逐文件 SHA-256 + 逻辑校验 | 每项目 3 次备份、3 次恢复 | `A2_full_directory.{P1,P2,P3}` | 3/3 通过 |
| A3 | P1 副本 + 合成 `stage5_wal_consistency` 事件 | 写连接保持打开，比较仅主库 / 主库+WAL+SHM / 在线备份 / 关闭后仅主库 | 1 | `A3_wal_demo` | 通过（a 丢失、b/c/d 保留） |
| A4 | P1 副本 | 改写 1 个 4096 字节页；raw `quick_check` 与 Wenyi 打开；从备份恢复 | 1 | `A4_corruption` | 1/1 通过 |
| A5 | P1 副本 | 持读快照 + 未提交写事务时执行在线备份，验证已提交包含、未提交排除 | 1 | `A5_sharing` | 1/1 通过 |
| O1 | 原始样例 3 个项目目录 | 与 `_wenyi_stage5_lab/inventory/original_manifest.sha256.json` 逐文件比对 | 1 | `originals_reverify.json` | 27/27 文件一致 |
| O2 | pristine P1/P2/P3 | 与同一清单逐文件比对；实验前后 DB 哈希比对 | 1 | `originals_reverify.json`、`results.json.meta` | 27/27 一致，前后未变 |

总成功率为 `run_backup_restore.py` 9/9 组 `ok=true`（A1×3、A2×3、A3、A4、A5），加上原始样例与 pristine 复核 `all_ok=true`；各组细节如下。

计时与复现口径：

- 在线备份耗时包含源/目标 `sqlite3.connect`、`backup()` 与目标连接关闭，不含后续校验；整目录备份/恢复只计 `shutil.copytree(..., copy_function=copy2)`；恢复单文件只计 `shutil.copyfile`；其它表内数字均为该次校验操作自身的 wall-clock 毫秒（单次，未取 p95 或多机分布）。
- 校验使用 `immutable=1` 只读连接以避免在源/备份文件旁创建 `-wal`/`-shm` 或触发检查点；仅 A3 情形 (b) 这类“副本自带 sidecar”的验证使用普通连接让 SQLite 在副本上恢复 WAL。
- 复现：用 Stage 5 lab venv 的 Python 依次运行 `_wenyi_stage5_lab/backup-restore/run_backup_restore.py`（自动清理并重建自己的 `copies/backups/restore/wal_demo/corruption/concurrency` 子目录，不触碰 pristine 与原始样例，本机约 49 s 生成 `results.json`）和 `verify_originals.py`（生成 `originals_reverify.json`）。脚本只读取 pristine 和原始样例三个项目目录；再次运行会重新生成 `results.json` 中的时间戳与合成事件 marker。

## 3. SQLite 在线备份（A1）

方法：把 pristine 副本复制为 `copies/Pn_online_src`，先计算源 DB 的 SHA-256、`quick_check`、`integrity_check` 与逻辑快照；对源 DB 以普通连接（非 immutable）执行 `source_conn.backup(dest_conn)` 写入独立备份文件，重复 3 次；每次只读校验时用 `immutable=1` 避免在待验文件旁生成 sidecar；最后把 `rep0` 复制到独立目录 `restore/Pn_online/state.sqlite3` 并做恢复校验与 Wenyi 打开。

| 指标 | P1 | P2 | P3 |
| --- | ---: | ---: | ---: |
| DB 字节 | 57,233,408 | 94,420,992 | 84,840,448 |
| 在线备份 3 次（ms） | 327.1 / 304.2 / 305.9（中位 305.9） | 477.6 / 466.0 / 465.0（中位 466.0） | 423.9 / 425.9 / 423.9（中位 423.9） |
| 3 份备份字节 | 57,233,408（均相同） | 94,420,992（均相同） | 84,840,448（均相同） |
| 备份 `quick_check`（ms / 结果） | 206.2 / ok | 361.7 / ok | 284.2 / ok |
| 备份 `integrity_check`（ms / 结果） | 225.6 / ok | 440.6 / ok | 315.2 / ok |
| 恢复到独立目录复制耗时（ms） | 26.6 | 42.8 | 37.8 |
| 恢复文件 `quick_check`（ms / 结果） | 191.7 / ok | 378.6 / ok | 291.3 / ok |
| 恢复文件 `integrity_check`（ms / 结果） | 223.6 / ok | 439.9 / ok | 304.1 / ok |
| 恢复后 Wenyi `load_manifest`（ms / 结果） | 210.1 / ok | 383.7 / ok | 297.7 / ok |
| 3 份备份逻辑摘要均等于源 | 是 | 是 | 是 |
| 源副本备份前后 raw SHA-256 不变、无 sidecar 新增 | 是 | 是 | 是 |

哈希与逻辑摘要（完整值见 `results.json`；备份 raw 哈希 3 次相同，恢复文件 raw 哈希与备份相同）：

- P1：源 raw `3f6e37647e4f2b720aa819257e026b97e8a809b2f89d4add3f46b45b62701dfe`；备份 raw `055affe9cedae97bd99727c1f2cae2c0e9a55f810b58d3bf17be49c706d05b15`；`logical_digest` `816642c16734d60930cb05e59217c0883e7f4bf9903a0617fa8590ec4e059842`。
- P2：源 raw `7378b1d551a8010481d11f24f2924646c5711f86f76d61c4945be62024f307f0`；备份 raw `84ae1bc54a4d7bdf0f24b17100e04acafffdd81eedec5dee0302d056b48f9cab`；`logical_digest` `b0412ae04ab838ade9271a49ed8b16c3e2821c9d995558a3705f8e090897b5e5`。
- P3：源 raw `105f91d24f07e075678db9b6b65a2dfa702770db917c87c561e440ed688b1d44`；备份 raw `fc6f32c6967c48fb7ef427947c450f719736b39f903725a4b84ffb3758ed41ff`；`logical_digest` `c1de083aa0ab7fec224891095576d808ce3e1634c6d0023cbc4921e7738ae897`。

观察：在线备份的 **raw 文件哈希与源 DB 不同**（P1 `3f6e…` → `055a…`），但 `quick_check`/`integrity_check` 均为 `ok` 且 `logical_digest` 完全一致；3 次独立备份彼此 raw 哈希相同，说明备份输出稳定。因此验收不能以“备份 raw 哈希等于活动源文件”为标准；正确标准是完整性检查 + 行数/逻辑摘要一致，而**恢复出的文件 raw 哈希必须等于备份文件**（本轮全部满足）。源 DB 在备份过程前后 raw 哈希不变、且未遗留 `-wal`/`-shm`。

备份与恢复后的逐表行数（三份备份、源、恢复后完全一致；Wenyi 打开后 `stats()` 返回术语数/未解决冲突数与表一致）：

| 表 | P1 | P2 | P3 |
| --- | ---: | ---: | ---: |
| `artifact_records` | 6,898 | 36,574 | 7,144 |
| `artifacts` | 1,063 | 7,369 | 1,042 |
| `chapter_statistics` | 60 | 55 | 17 |
| `glossary` | 2,183 | 4,731 | 4,053 |
| `reader_chapters` | 29 | 12 | 12 |
| `reader_segments` | 1,374 | 728 | 4,487 |
| `segment_revisions` | 5,306 | 5,195 | 7,853 |
| `sqlite_sequence` | 3 | 3 | 3 |
| `term_conflicts` | 142 | 90 | 169 |

Wenyi 打开恢复副本后 `load_manifest()` 均返回 9 个键（`chapters`、`fmt`、`initialized`、`language_policies`、`meta`、`source_lang`、`source_sha256`、`target_lang`、`title`），`initialized=true`，`stats()` 分别为 terms=2,183/4,731/4,053、open_conflicts=142/90/167（P3 中 2 条历史冲突已 resolved，因此 `stats` 为 167 而 `term_conflicts` 行数 169）。

## 4. 整项目目录备份与恢复（A2）

方法：先把副本用基线 `SqliteStorage` 做一次“打开→`load_manifest`→`close_all`”模拟正常关闭（记录 sidecar 状态），随后用 `shutil.copytree(..., copy_function=copy2)` 复制整目录到独立备份目录，重复 3 次；再用同样方式恢复到独立目标目录 3 次；对源、备份、恢复目录做逐文件 SHA-256 对比（9 个文件：`state.sqlite3`、`project.json`、source epub、1 个已导出 epub、5 个空/状态锁文件）。

| 指标 | P1 | P2 | P3 |
| --- | ---: | ---: | ---: |
| 文件数 | 9 | 9 | 9 |
| 目录总字节 | 58,088,764 | 101,234,848 | 87,702,582 |
| 其中 `state.sqlite3` 字节（占比） | 57,233,408（98.5%） | 94,420,992（93.3%） | 84,840,448（96.7%） |
| 干净关闭后 sidecar | 无 | 无 | 无 |
| 整目录备份 3 次（ms） | 26.9 / 29.5 / 29.4（中位 29.4） | 58.8 / 47.8 / 50.6（中位 50.6） | 54.5 / 50.1 / 36.9（中位 50.1） |
| 整目录恢复 3 次（ms） | 28.8 / 28.6 / 28.7（中位 28.7） | 46.3 / 46.8 / 59.9（中位 46.8） | 37.9 / 39.9 / 37.2（中位 37.9） |
| 源 vs 备份逐文件 SHA-256 | 9/9 一致 | 9/9 一致 | 9/9 一致 |
| 备份 vs 恢复逐文件 SHA-256 | 9/9 一致 | 9/9 一致 | 9/9 一致 |
| 源 vs 恢复逐文件 SHA-256 | 9/9 一致 | 9/9 一致 | 9/9 一致 |
| 备份 / 恢复 `quick_check`（ms） | 189.5 / 185.7，均 ok | 371.6 / 349.9，均 ok | 303.8 / 282.0，均 ok |
| 恢复 `integrity_check`（ms / 结果） | 210.2 / ok | 452.8 / ok | 323.3 / ok |
| 恢复逻辑摘要等于源 | 是 | 是 | 是 |
| 恢复后 Wenyi `load_manifest`（ms / 结果） | 210.1 / ok | 383.3 / ok | 300.9 / ok |
| 源目录在备份与恢复后未变（逐文件） | 是 | 是 | 是 |

要点：连接关闭后（无 `-wal`/`-shm`）整目录复制和恢复可做到逐文件 bit-exact，且逻辑摘要、完整性与 Wenyi 打开全部通过；本轮 `copy2` 在热缓存下 29–51 ms 完成 58–101 MB 备份、29–47 ms 完成恢复。原始源目录始终未被写入（逐文件哈希一致）。注意这**不**证明“运行中复制文件夹”安全——见 §5。

## 5. WAL 一致性与风险演示（A3）

方法：复制 P1 为 `wal_demo/source`，用基线 `SqliteStorage` 打开（WAL + `synchronous=FULL`）并调用 `log_event("stage5_wal_consistency", marker="stage5-wal-marker-20261225T111903Z")` 提交合成事件（耗时 8.3 ms），保持连接打开；随后在同一目录做四种捕获并校验。此时源主库 57,233,408 字节，`state.sqlite3-wal` 12,392 字节，`state.sqlite3-shm` 32,768 字节，`journal_mode=wal`，`artifact_records` 共 6,899 行（原 6,898 + 合成事件 1）。

| 情形 | 操作（连接状态） | 捕获文件与字节 | 耗时（ms） | 备份/副本中 marker 计数 / 总记录数 | `quick_check` | 副本经 Wenyi 打开后可读到事件 |
| --- | --- | --- | ---: | --- | --- | --- |
| (a) 仅主库 | writer 保持打开；只复制 `state.sqlite3` | 主库 57,233,408；无 `-wal`/`-shm` | 19.3 | **0 / 6,898** | ok（结构有效） | 否（`list_events` 为 `[]`）；manifest 正常打开 |
| (b) 主库 + WAL + SHM | writer 空闲但连接打开；复制三个文件 | 57,233,408 + 12,392 + 32,768 | 30.2 | 1 / 6,899 | ok | 是（`["stage5-wal-marker-…"]`） |
| (c) SQLite 在线备份 | writer 保持打开；另一连接执行 `connection.backup` | 单文件 57,233,408 | 293.9 | 1 / 6,899 | ok；逻辑摘要等于打开中源的快照 | 是 |
| (d) 干净关闭后仅主库（对照） | `storage.close_all()` 后；sidecar 已移除；只复制主库 | 主库 57,233,408；无 sidecar | 未单独计时 | 1 / 6,899 | ok | 未再开；raw 校验已含事件 |

结论（`VERIFIED`）：**在 SQLite 写连接打开（WAL 尚未检查点）时，仅复制 `state.sqlite3` 会静默丢失已提交事务**——副本通过 `quick_check`、manifest 可读、项目看起来完全正常，但 `artifact_records` 少 1 行、已提交事件消失，且没有损坏报错。补上 `-wal`/`-shm` 后副本包含该事件；`connection.backup` 在连接打开时也包含该事件并与源逻辑一致；干净关闭后 sidecar 被检查点并移除，主库自身包含事件。源副本在演示结束后仍有效且保留事件。这一实测直接解释了产品文档为何要求“退出 Desktop、复制整个数据根、`-wal`/`-shm` 属于数据”，也与 `GlossaryStore.load_terms_readonly` 必须复制 DB+WAL 的实现相互印证。

## 6. 损坏检测与从备份恢复（A4）

方法：先对干净 P1 副本做在线备份（`backups/P1_corruption_backup/state.sqlite3`，57,233,408 字节）作为已知良好备份并记录期望 `logical_digest`；再复制该备份并在候选页中改写 4096 字节（`page_size=4096`、`page_count=13973`）。第一个候选页（零基页号 6986，字节偏移 28,614,656，即文件中部一个完整页）覆盖为固定字节模式后，raw 检查即失败。

| 步骤 | 结果 |
| --- | --- |
| raw `PRAGMA quick_check`（损坏文件） | 191.0 ms，非 `ok`：首行 `*** in database main ***`，随后 `Tree 2 page 6978 cell 0: invalid page number 66051` 及 `Page 6977..6986: never used` 等（返回 1 个多行结果） |
| raw `PRAGMA integrity_check`（损坏文件） | 207.8 ms，同样报错（首部与 `quick_check` 一致） |
| Wenyi 打开损坏副本（`SqliteStorage(create=False, upgrade=False).load_manifest()`） | 214.0 ms 内抛出 `WenyiError`，`code="database_corrupt"`，未打开成功；错误信息提示用户保留整个项目目录（含 SQLite sidecar）并从已知良好备份恢复 |
| 从备份复制恢复到独立目录 `restore/P1_corruption_restored` | 复制 28.4 ms；恢复文件 raw SHA-256 等于备份；`quick_check` 198.9 ms ok；`integrity_check` 216.8 ms ok；`logical_digest` 等于损坏前期望值 `816642c1…e059842` |
| 恢复后 Wenyi 打开与读取 | `load_manifest` 211.0 ms，ok；manifest 正常、`initialized=true` |
| 备份文件在恢复后是否被改动 | 否（SHA-256 与初始一致） |

说明：损坏文件仍保留在 `_wenyi_stage5_lab/backup-restore/corruption/` 供复核；本轮只注入 1 个候选页且首次即被检测到（`corruption_attempts` 长度 1）。Wenyi 的 `quick_check` 在打开时即失败并以明确错误拒绝打开，没有自动修复或部分读取。若没有已知良好备份，该损坏副本不具备内置修复手段。

## 7. 并发读/写共享下的在线备份（A5）

方法：在 P1 副本上用 `SqliteStorage` 提交合成事件 `stage5-concurrent-committed-111911`；另开 raw `reader` 连接执行 `BEGIN` 并读取 `events.jsonl` 记录数（5,962，持快照）；另开 raw `writer` 连接执行 `BEGIN IMMEDIATE` 并向 `artifacts` 插入未提交行 `stage5/uncommitted.json`；此时由第三个连接执行 `connection.backup`。

| 检查 | 结果 |
| --- | --- |
| 在线备份耗时 / 大小 | 315.5 ms / 57,233,408 字节 |
| 备份 `quick_check` | ok |
| 备份包含已提交 marker 事件 | 是 |
| 备份包含未提交 artifact | **否**（正确排除未提交事务） |
| 回滚 writer/reader 后源副本 | 已提交 marker 仍在；未提交 artifact 不存在；`quick_check` ok |

结论：在简单并发读快照 + 持写锁未提交事务下，`sqlite3.Connection.backup` 成功且在 WAL 模式下未被未提交写阻塞，备份是“已提交状态”的一致快照；未提交数据不出现在备份中属于正确语义，不是数据丢失（见风险文档 §4 的提交语义区分）。本轮未做高频持续写入/长时间 reader 压力测试。

## 8. 原始样例与 pristine 副本完整性复核

`verify_originals.py` 只读取 `original_manifest.sha256.json` 中属于三个 Wenyi 项目目录的条目，逐文件 SHA-256 比对（清单共 37 条，其中 3 个项目目录 27 条纳入，另有 10 条位于这三个项目之外，未读取）：

| 对象 | 文件数 | 总字节 | 与原始清单不一致 | 缺失/多余 |
| --- | ---: | ---: | ---: | --- |
| 原始样例 P1 目录 | 9 | 58,088,764 | 0 | 0 / 0 |
| 原始样例 P2 目录 | 9 | 101,234,848 | 0 | 0 / 0 |
| 原始样例 P3 目录 | 9 | 87,702,582 | 0 | 0 / 0 |
| pristine 副本 P1/P2/P3 | 各 9 | 同上 | 0 | 0 / 0 |

`results.json.meta` 同时记录实验开始与结束时 pristine P1/P2/P3 `state.sqlite3` 的字节数与 SHA-256，前后完全相同（`pristine_unchanged=true`）。三个项目 DB 的 SHA-256 为 P1 `3f6e3764…62701dfe`、P2 `7378b1d5…24f307f0`、P3 `105f91d2…8b1d44`，与原始清单一致。

## 9. 覆盖差距与恢复验收标准（PROPOSED）

已测覆盖与缺口：

- 覆盖：Desktop 项目库 `state.sqlite3` 的在线备份、整目录（关停状态）备份/恢复、WAL 漏拷对比、单页损坏检测与备份恢复、单读快照+未提交写下的在线备份；全部在 Windows + 热 OS 缓存 + 57–95 MB 真实项目副本上进行。
- 未覆盖（`UNKNOWN`）：PostgreSQL dump/restore（`pg_dump -Fc` + `DATA_DIR` 成对恢复）与 Redis `--appendonly yes` 持久化/恢复因本地服务阻塞未测；Desktop 目录库 `catalog.sqlite3` 的备份/恢复与完整更新快照（Rust 制作快照 + Python 校验/`--recover-upgrade`）仅静态核对源码（`updates.py:99-115,403-485,578-660,733+`、`apps/desktop/src/updates.rs:625-677`），未端到端执行；File 后端（CLI）无真实样例备份/恢复测试；未模拟 Windows 文件被占用（共享冲突/锁定）时的复制失败与重试；未测 PowerShell 脚本/路径长度/权限/磁盘耗尽；未做冷缓存、慢盘、>100 MB 或并发进程规模测试；未测备份文件加密与访问控制。
- 已有产品基础（静态）：Desktop 更新快照会包含 `catalog.sqlite3` 及其 `-wal/-shm/-journal` 与 `projects/`，保存逐文件 SHA-256 清单并校验，保留 3 份且总大小上限 5 GiB（`RETENTION_KEEP_BACKUPS=3`、`RETENTION_MAX_BYTES=5 GiB`），恢复失败可重跑 `--recover-upgrade`；Web 文档给出停机后 `pg_dump` + `DATA_DIR` 归档的成对流程。

以下均为面向未来版本的 **PROPOSED** 验收标准与备份规则（不是当前已实现能力，也未获批准）：

| 对象 | RPO 目标（PROPOSED） | RTO 目标（PROPOSED） | 计量边界 |
| --- | --- | --- | --- |
| Desktop 项目库/目录库用户备份 | 0 个已提交事务（在线备份或关停后复制） | ≤ 60 s（单项目 ≤ 100 MB，含校验与 Wenyi 打开） | 恢复到独立目录并验证 `quick_check`+摘要+manifest |
| Desktop 更新前快照恢复 | 更新前完整状态（现有机制） | ≤ 2 min（≤ 100 MB 项目） | 从 `--recover-upgrade` 到新版本可打开项目 |
| Web（PostgreSQL + `DATA_DIR`） | ≤ 24 h（每日成对逻辑备份）；若启用归档/PITR 可收紧至 ≤ 15 min | ≤ 2 h（单节点 Compose 恢复 + 校验） | 隔离部署恢复后项目、源文、导出可用 |
| CLI File 状态 | 0 个已完成检查点（无写者时复制整目录） | ≤ 60 s（含 manifest/章节/术语一致性抽查） | 单书状态目录恢复到新位置打开 |

备份规则（PROPOSED）：

1. 有写连接时只允许 SQLite 在线备份 API（`Connection.backup`）或先停写、关闭连接并完成检查点；**禁止仅复制 `state.sqlite3`**（A3 已证明会静默丢失已提交 WAL 事务）。
2. 若采用文件级复制：必须在无写者/连接关闭后执行；若无法关停（如更新快照），必须同时捕获 `-wal`/`-shm`/`-journal` 并在捕获时校验源文件身份/大小/签名或使用冻结机制，避免跨时刻混拷；不得把旧 DB 与新项目文件混配。
3. 每个备份必须生成并保存校验清单（文件级 SHA-256 + 大小），并验证数据库完整性（`quick_check`，重大恢复时 `integrity_check`）与逻辑摘要（逐表行数 + 内容摘要）；在线备份 raw 哈希可不同于源，验收以完整性与逻辑摘要为准，恢复文件 raw 哈希必须等于备份。
4. 恢复一律进入独立目标目录，禁止原地覆盖源/唯一副本；恢复后必须核对清单、完整性、行数/摘要，并用 Wenyi `SqliteStorage.load_manifest()` / 术语统计打开验证；每次发布前至少做一次独立恢复演练。
5. 成对备份：Desktop 同时备份 `catalog.sqlite3`（含 sidecar）、数据根内 `projects/` 与登记在数据根外的项目文件夹；Web 将 PostgreSQL dump 与完整 `DATA_DIR` 归档作为一对；只恢复同一应用版本兼容的匹配对。
6. 术语与检查点顺序固定（future glossary）：备份/恢复必须保留 `artifact_records.sequence`、`batch_glossary_extracted` 事件顺序与 `glossary`/`term_conflicts` 内容；未来修复 R-01 前应先钉住“术语抽取成功 → 术语 upsert → 写检查点事件”的提交顺序，并把该顺序与“恢复后不得因假检查点跳过缺失术语”列入备份/恢复验收。
7. 保留策略：沿用 Desktop 更新快照的 3 份/5 GiB 下限作为基线；用户备份建议至少保留 3 代、其中 1 份位于另一磁盘或离线介质（PROPOSED）；备份目录不得位于被备份的数据根内部。

## 10. 关联文档

- [数据丢失风险评估](DATA_LOSS_RISK_ASSESSMENT.md)、[翻译核心可靠性审计](TRANSLATION_CORE_RELIABILITY_AUDIT.md)
- [数据库后端基准](../database/DATABASE_BACKEND_BENCHMARK.md)、[数据库阻塞与访问模式审计](../database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)
- [Desktop 数据与恢复指南](../../../docs/guide/desktop-data.md)、[Desktop 指南](../../../docs/guide/desktop.md)、[Web 指南](../../../docs/guide/web.md)、[Desktop 开发](../../../docs/development/desktop.md)、[Web 开发](../../../docs/development/web.md)
- [Stage 4 未解决问题](../../reports/stage4/UNRESOLVED_QUESTIONS.md)、[Stage 4 执行摘要](../../reports/stage4/STAGE4_EXECUTIVE_SUMMARY.md)
- Lab 证据（非仓库）：`_wenyi_stage5_lab/backup-restore/{run_backup_restore.py,verify_originals.py,results.json,originals_reverify.json}`
