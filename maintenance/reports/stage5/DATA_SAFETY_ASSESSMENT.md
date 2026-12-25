# Stage 5 数据安全评估（DATA_SAFETY_ASSESSMENT）

> 状态：Stage 5 最终数据安全评估（Stage 4 R-01…R-20 复核 + Stage 5 隔离实测；未修改正式业务代码/提示词/配置/依赖/DB；PostgreSQL/Redis 未测）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测/源码事实） / `INFERRED`（静态推断） / `UNKNOWN`（未测） / `CONFLICTING`（矛盾）；处置建议与 Top 5 顺序为 `PROPOSED`

本报告合并 Stage 5 的故障注入、完整性、备份恢复与存储契约证据，回答“哪些数据安全风险已实测复现、哪些仍是静态推断、哪些未知、如何修复与验证”。详细证据见 [数据丢失风险评估](../../audit/reliability/DATA_LOSS_RISK_ASSESSMENT.md)、[备份与恢复验证](../../audit/reliability/BACKUP_AND_RESTORE_VALIDATION.md)、[故障注入报告](../../audit/reliability/FAILURE_INJECTION_REPORT.md)、[数据完整性审计](../../audit/reliability/DATA_INTEGRITY_AUDIT.md)、[存储契约测试报告](../../audit/database/STORAGE_CONTRACT_TEST_REPORT.md)。

---

## 1. 一句话结论

**当前没有发现“正文/译文数据在正常使用中被静默删除”的已复现缺陷；但已实测确认两类 P0 状态/账本正确性缺陷（R-01 术语失败写假检查点、R-02 共享 tracker 重复计数）和一类 P1 备份操作静默丢已提交事务的风险（WAL 漏拷 / B-01），以及 File/SQLite 锁契约差异（R-11）与导出/并发资源缺口（R-05/R-06/R-03 锁间隙）。备份与恢复在隔离 lab 中通过了在线备份、关闭后整目录复制、损坏检测恢复与并发未提交排除验证（9/9 组）；但 PostgreSQL/Redis、Desktop 更新恢复端到端、真实 File 样例与并发写覆盖仍未验证（`UNKNOWN`）。**

---

## 2. 已复现确认的问题（`VERIFIED`）

| ID | 问题 | 复现证据 | 数据安全后果 | 优先级 |
| --- | --- | --- | --- | --- |
| **R-01** | 术语抽取遇到 429/超时/5xx/连接断/响应丢失/空响应/坏 JSON 时静默回退为空 `[]`，仍写 `batch_glossary_extracted` 并推进检查点 | `fault-injection/repro_r01_r02.json`；`test_stage5_reliability_baseline.py`（7 种失败场景）；`extract` 无异常、summary 全 0、事件 1 条、`completed_batch_glossary_keys(7)=={"0:1"}` | **术语抽取结果静默缺失 + 假完成检查点**；续跑会跳过该批次；不丢正文/译文、不重复计费；无报错/用户难以察觉 | **P0** |
| **R-02** | 两个 `UsageCoordinator` 共享同一 `UsageTracker` 时各自按旧 checkpoint 计算增量 | `repro_r01_r02.json` 与 `test_r02_*[file|sqlite]`：真实 2 次调用 → 账本 calls=3、tokens=30（应 20）；再次 A flush → calls=4、tokens=40 | **账本重复计数/计费统计高估**（预算/报告失真）；复现中未真实多扣 provider 费用；File/SQLite 一致 | **P0** |
| **R-16** | `UsageTracker.record(..., None, ...)` 直接忽略缺失 usage 样本 | `test_r16_missing_usage_sample_is_not_counted`：calls 不增加、不建 by_stage | 账本可能低估失败/无 usage 请求；**实际计费是否发生 `UNKNOWN`** | P3（观察） |
| **R-11** | File `state_lock` 只有 OS 锁，无嵌套/外层失败回滚；SQLite 用 `SAVEPOINT` 回滚 | `storage_contract_report.json` `state_lock_nested_rollback`：File 嵌套/外层失败后写入仍持久；SQLite 正确回滚 | File 后端复合写失败留下部分写入（状态不一致）；不丢已提交旧数据但破坏原子性 | P2 |
| **B-01** | SQLite 写连接打开、WAL 未检查点时只复制 `state.sqlite3` | `backup-restore/results.json` A3：源 6,899 行、`-wal` 12,392 B；仅复制主库副本 6,898 行、marker 0、`quick_check=ok`、Wenyi 可正常打开但 `list_events=[]`；带 `-wal/-shm`、在线 backup、干净关闭均保留 | **已提交事务静默丢失**，无损坏信号；只有逻辑摘要/计数能发现 | **P1** |
| **R-03（锁间隙部分）** | `run_steps` 在 translate 与 review/assemble 间释放并重新获取整书锁 | `repro_r03_lockgap.json`：File+合成 TXT 上 4 次锁获取，主线程锁间间隙 1.17 ms，并发短锁写者成功进入并持锁 80.33 ms | 写者可在间隙修改状态；**整章回写实际覆盖已提交编辑未构造**（机制静态确认） | **P1** |
| **R-05（模拟依赖部分）** | `render_export` 失败/取消清理与取消语义 | `repro_r05_export.json`：失败后私有 `partial.epub` 残留；600 ms 渲染在 100 ms 取消后仍等待 493.4 ms 才取消，且 `publish` 仍被调用 | 真实效果：磁盘/槽位泄漏、取消不抢占、可能重复导出；非已发布数据丢失；真实导出器/worker 未测 | P2 |
| **R-06（enqueue 部分）** | `LocalRuntime.enqueue` 无全局并发上限 | `repro_r06_runtime.json`：10 次 enqueue → 10 个并发活动任务（测试期伪造 `_run_job`） | 资源耗尽/锁竞争/busy 超时/重试风险；无已证实数据丢失；真实压测未做 | P2 |

> 说明：R-01/R-02/R-16/R-11 已在新增 `packages/core/tests/stage5/` 中固化为**基线特征化测试**（修复后需翻转断言）；R-03/R-05/R-06 的复现脚本/结果在 `_wenyi_stage5_lab/fault-injection/`，未进入仓库测试套件（依赖 lab 环境），修复时应转为正式回归测试。

---

## 3. 未复现 / 仅静态或未知的风险状态

| 风险/主题 | Stage 5 状态 | 说明 |
| --- | --- | --- |
| R-03 实际整章回写覆盖、R-04 取消不中断 HTTP、R-07 Review 旧轮、R-08 PG/Redis 孤儿 job 恢复、R-09 PG advisory 重入、R-10 Web 项目删除非原子、R-12 空白 target 导出、R-13 Precision 恢复、R-14 Desktop 子进程取消监控、R-15 探活不记账、R-17 File rename 无目录 fsync、R-18 错误文本事件、R-19 前端 `chapterIssues` 失效、R-20 可观测性 | **UNKNOWN / 仅静态**（除已列复现项） | 不当作已确认运行时事实；Stage 4 静态审计仍有效，需在具备隔离 PG/Redis、真实导出/Desktop/前端环境后补测 |
| R-15/R-16 实际供应商计费 | **UNKNOWN** | 未调用真实 Provider、未采集账单 |
| Web 删除/备份（R-10、B-04） | **UNKNOWN（PG/Redis 阻塞）** | 本机无服务二进制，Docker daemon 未运行且按约束不启动；仅有静态与文档证据 |
| Desktop 更新备份/恢复 Rust↔Python 端到端 | **UNKNOWN** | 静态：更新快照含 `catalog.sqlite3` 及 `-wal/-shm/-journal` 与 `projects/`，逐文件 SHA-256 清单、保留 3 份/5 GiB 上限、可重跑 `--recover-upgrade`；本轮未端到端执行 |
| File 后端真实样例备份/运行中复制 | **UNKNOWN** | 只验证关闭后整目录复制（共享契约场景 10）；无真实 File 规模样例 |
| 大章节/高并发写/掉电/磁盘耗尽/Windows 文件锁定 | **UNKNOWN** | 小写入 2–5 ms；大章节/慢盘/fsync/断电窗口未测 |

---

## 4. 备份与恢复实测结果（`VERIFIED`，`backup-restore/results.json`）

| 测试 | 方法 | P1 / P2 / P3 实测 | 结果 |
| --- | --- | --- | --- |
| A1 SQLite 在线备份 | 对 lab 副本用 `sqlite3.Connection.backup` 写独立文件 ×3，校验并恢复到独立目录后用 Wenyi 打开 | 备份中位 305.9 / 466.0 / 423.9 ms；3 份备份字节=源（57.2/94.4/84.8 MB）；备份/恢复 `quick_check`、`integrity_check` 均 ok；恢复后 `load_manifest` 210.1 / 383.7 / 297.7 ms；3 份逻辑摘要全等于源 | **3/3 通过**；备份 raw 哈希≠源 DB（P1 `3f6e…` → `055a…`），但逻辑摘要一致；恢复文件 raw 哈希=备份 |
| A2 整项目目录（关闭后） | 基线存储打开→读取→关闭后 `copytree` ×3，再恢复 ×3；9 文件逐文件 SHA-256 | 备份中位 29.4 / 50.6 / 50.1 ms；恢复中位 28.7 / 46.8 / 37.9 ms；9/9 文件源=备份=恢复；`quick_check` ok、逻辑摘要一致、Wenyi 打开 ok | **3/3 通过** |
| A3 WAL 漏拷演示 | P1 副本提交合成事件并保持写连接打开；比较仅主库 / 主库+WAL+SHM / 在线备份 / 干净关闭 | 仅主库：marker 0/1、6,898 vs 6,899 行、副本仍 `quick_check=ok` 正常打开；带 sidecar：1/1、6,899 行；在线备份：1/1；干净关闭：1/1 | **通过（a 丢失，b/c/d 保留）→ B-01 已复现** |
| A4 损坏检测与恢复 | 改写 P1 备份副本一整页（4096 B）→ `quick_check`/Wenyi 打开 → 从在线备份恢复 | 损坏文件 `quick_check` 191.0 ms 报错；Wenyi 打开 214.0 ms 抛 `WenyiError(code="database_corrupt")` 并拒绝打开；恢复后 `quick_check` 198.9 ms ok、逻辑摘要等于损坏前 | **1/1 通过**；无备份时无自动修复 |
| A5 并发读写下的在线备份 | 持读快照 + `BEGIN IMMEDIATE` 未提交写事务时执行在线备份 | 备份 315.5 ms / 57,233,408 B；含已提交 marker、**不含未提交 artifact**、`quick_check=ok`；回滚后源仍正确 | **1/1 通过** |
| O1/O2 原始与 pristine 复核 | 逐文件哈希/字节比对（Wenyi 27 文件） | 原始 27/27 匹配（247,026,194 B），pristine P1/P2/P3 各 9/9 匹配；`final_verification.json` | **通过**；原始文件 0 修改；`sanple/` 排除在 Wenyi 分析之外 |

**备份/恢复结论**：
1. 关闭写连接后整目录复制/恢复可做到逐文件 bit-exact；运行中必须使用 SQLite 在线备份 API 或一致捕获 `state.sqlite3`+`-wal`+`-shm`（或停写关闭），**禁止仅复制主库**（B-01）。
2. 验收不能用“在线备份 raw 哈希 = 活动源 DB”；正确标准是 `quick_check`/`integrity_check` + 逐表行数/逻辑摘要一致 + Wenyi 打开验证，且恢复文件 raw 哈希 = 备份文件。
3. 损坏会被打开时 `quick_check` 明确拒绝并提示备份恢复；没有可用备份时无内置修复。
4. RPO/RTO 目标、备份规则（清单哈希、独立目录恢复、成对 PG+DATA_DIR、保留至少 3 代等）为 `PROPOSED`，见 [备份与恢复验证](../../audit/reliability/BACKUP_AND_RESTORE_VALIDATION.md) §9。

---

## 5. 三个数据库后端的数据安全职责与实测边界

| 后端 | 权威数据 | 锁/事务证据 | Stage 5 实测覆盖 | 未覆盖/未知 |
| --- | --- | --- | --- | --- |
| **SQLite（Desktop 项目库）** | `state.sqlite3`（artifacts 全量 JSON、events 记录、术语/冲突、修订、reader 投影）；catalog 另有 `catalog.sqlite3` | WAL、`synchronous=FULL`、`busy_timeout=5000`；每连接 `quick_check`；`state_lock` 用 `BEGIN IMMEDIATE`/`SAVEPOINT` 支持嵌套回滚 | 10/10 共享契约；备份 A1–A5；损坏拒绝；WAL 丢事务复现；R-01/R-02/R-16 基线；`state_lock` 嵌套回滚差异 | catalog 备份/恢复、Desktop 更新快照端到端、大章节/并发写、长稳 WAL/checkpoint、冷盘/断电未测 |
| **File（CLI）** | `manifest.json`、`chapters/ch*.json`、`events.jsonl`、`usage*.json`；术语嵌入 `glossary.db` | 书级 OS 文件锁；`state_lock` 仅锁无回滚（R-11）；无 `quick_check` 等价物；JSON 原子替换依赖 `os.replace`，通用写无目录 fsync（R-17 静态） | 10/10 共享契约（显式差异 `state_lock_nested_rollback`、`formal_artifact_write`、`readonly_snapshot`）；`run_steps` 锁间隙复现；关闭后整目录复制恢复 | 真实 File 样例、运行中复制一致性、掉电/损坏 JSON 注入、大文件性能未测 |
| **PostgreSQL（Web）** | 项目/章节/译文/修订/术语/冲突/用量/事件/导出/任务等（`db/schema.sql`）；`DATA_DIR` 只存上传原文/解析缓存/导出产物 | `psycopg_pool.ConnectionPool`（1–16）；workflow/export/assemble 使用专用连接上的 session advisory lock；`state_lock` 用 `pg_advisory_xact_lock` + savepoint | **未运行**（`postgres_contract_hook` 返回 `status=not_run, claimed=false`）；静态职责/迁移/备份文档 | 锁/死锁/重入、连接池等待、同步 DB 调用阻塞、契约 parity、`pg_dump`+`DATA_DIR` 成对恢复、Web 删除非原子全部 `UNKNOWN` |
| **Redis（Web 运行时）** | **非权威**：Arq 队列、进度/实时统计/缓存/发布订阅；项目状态与账本权威在 PG/DB/文件 | 未在本地运行；Docker Compose 使用 AOF | 未运行；不在 `Storage` 协议内 | TTL/过期、故障降级、队列/进度丢失后的恢复行为 `UNKNOWN` |

> 详细后端矩阵与源码依据见 [数据库后端基准](../../audit/database/DATABASE_BACKEND_BENCHMARK.md)；存储契约逐场景见 [存储契约测试报告](../../audit/database/STORAGE_CONTRACT_TEST_REPORT.md)。

---

## 6. 数据安全优先修复 Top 5（`PROPOSED`）

1. **R-02（P0）共享 tracker 用量账本幂等/单写者化**：先添加两协调器共享 tracker 的失败回归（断言真实 2 次调用账本 calls=2、tokens 守恒），再实现单写者所有权或按请求幂等键/账本版本；补两次 `state_lock` 间崩溃注入，防止修复引入低估。
2. **R-01（P0）区分“成功 0 条”与“调用失败”**：失败不得返回空成功、不得写 `batch_glossary_extracted`/完成检查点；只有抽取成功且术语 upsert 后按固定顺序提交“抽取成功 → 术语写入 → 检查点事件”；失败批次可重试且恢复时重新抽取；用 429/超时/坏 JSON/空响应 Fake 回归固定语义。
3. **R-03（P1）消除跨步锁间隙与整章回写覆盖**：先用双写者集成测试固定 `translate→review/assemble` 窗口 + 手动编辑/并发任务行为；考虑整段 `run_steps` 持书级锁、章节 revision/CAS 或合并保存，避免已提交人工编辑被静默覆盖；Autofix 发布继续保留 before/hash 校验。
4. **B-01/B-02（P1/P2）把 WAL 安全备份默认化、可验证、可演练**：有写者时只允许 SQLite 在线备份或先停写关库；文件复制必须包含 `-wal/-shm/-journal` 并校验；每个备份生成 SHA-256 清单 + `quick_check` + 逻辑摘要，恢复必须进入独立目录并验证；在 UI/文档/更新快照/CLI 中禁止“只复制 `state.sqlite3`”；补 CLI File 与 Desktop 更新恢复验收。
5. **R-10 + Web 数据安全验证（P1/P2）**：Web 项目删除改为可回滚的墓碑/重命名后删行并做失败注入；在隔离 PostgreSQL/Redis 环境补做存储契约、`pg_dump`+`DATA_DIR` 成对恢复、Redis 丢失恢复、R-08/R-09/R-13 故障注入；在此之前不得把 Web 数据安全标记为通过。

> 次优先：R-11（File `state_lock` 回滚语义统一或文档化禁止复合写依赖）、R-05 导出私有目录清理与取消策略、R-06 Desktop workflow 全局并发上限、R-16/R-15 计费口径核对、R-17 目录 fsync 评估。性能主因 B-06（每连接 quick_check）不是数据丢失问题，但会放大锁竞争/busy 风险，应与上述并行处理且不得削弱损坏数据库拒绝打开的能力。

---

## 7. 事实 / 推断 / 未知

- **事实（`VERIFIED`）**：R-01、R-02（File/SQLite）、R-16 运行时行为、R-11、B-01、R-03 锁间隙、R-05 模拟导出失败/取消、R-06 enqueue 无上限；A1–A5 备份/恢复结果；损坏库 `database_corrupt` 拒绝；原始样例 Wenyi 27 文件与 pristine 哈希未变；存储契约 File/SQLite 10/10；R-01/R-02 失败发生在真实代码路径，无真实 Provider 请求。
- **推断（`INFERRED`）**：R-03 整章回写可能覆盖间隙中的已提交编辑；真实桌面/Web 生产环境下 R-05 磁盘泄漏、R-06 资源争用会放大；R-10 静态非原子删除可能导致“行在文件亡”；长期未修复的 R-01/R-02 会导致术语缺失与账本偏差持续累积。
- **未知（`UNKNOWN`）**：PostgreSQL/Redis 全部运行时与备份恢复项；Web 删除、Desktop 更新恢复端到端、真实 File 样例备份、大章节/并发写/掉电/Windows 锁定；真实供应商 billing 与 R-15/R-16 频率；R-04/R-07/R-08/R-09/R-12/R-13/R-14/R-17/R-18/R-19/R-20 的运行时表现。
