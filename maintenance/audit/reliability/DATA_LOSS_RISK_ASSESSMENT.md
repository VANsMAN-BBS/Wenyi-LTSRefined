# 数据丢失风险评估（Data Loss Risk Assessment）

> 状态：Stage 5 数据安全评估（基于 Stage 4 R-01…R-20、Stage 5 隔离实测与静态复核；未修改正式业务行为；PostgreSQL/Redis 未测）
> 基线：main @ f85d2229（2026-12-25）；源码行号为基线近似位置
> 证据标记：VERIFIED / INFERRED / UNKNOWN / CONFLICTING；处置建议与优先级修复顺序均为 `PROPOSED`

## 1. 范围、证据与优先级口径

- 范围：把 Stage 4 [翻译核心可靠性审计](TRANSLATION_CORE_RELIABILITY_AUDIT.md) 的 R-01…R-20 与 Stage 5 的新实测证据合并，回答每个风险：能否复现、造成哪类数据安全后果（已提交数据丢失 / 未提交结果丢失 / 重复运行 / 重复计费或账本失真 / 状态不一致）、如何恢复、有什么可检测信号、优先级如何。
- Stage 5 直接证据：`_wenyi_stage5_lab/backup-restore/results.json`（备份/恢复/WAL/损坏/并发实验）、`originals_reverify.json`（原始样例与 pristine 复核）、`_wenyi_stage5_lab/fault-injection/repro_r01_r02.json`（R-01/R-02 故障注入）、`repro_r03_lockgap.json`（锁间隙）、`repro_r05_export.json`（导出失败/取消）、`repro_r06_runtime.json`（enqueue 并发）、`_wenyi_stage5_lab/contract/storage_contract_report.json`（File/SQLite 共享契约与 R-11 差异）、`_wenyi_stage5_lab/integrity/final_verification.json`（Wenyi 27 文件复核）。备份恢复细节见 [备份与恢复验证](BACKUP_AND_RESTORE_VALIDATION.md)，故障注入细节见 [故障注入报告](FAILURE_INJECTION_REPORT.md)，性能与连接放大见 [数据库后端基准](../database/DATABASE_BACKEND_BENCHMARK.md)。
- 未做的验证（不得当作已通过）：PostgreSQL/Redis 任何运行时测试（本机无服务二进制、Docker daemon 未运行且未启动）、R-04/R-07/R-13/R-14 的端到端故障注入、R-03 的“整章回写实际覆盖已提交编辑”双写者数据结果、R-05 的真实导出器/worker 清理、R-06 的真实多项目资源耗尽压测、Desktop 完整更新备份/恢复的 Rust↔Python 端到端、File 后端真实样例备份、Windows 文件锁定与 PowerShell 场景。这些项保持 `UNKNOWN` 或“静态代码确认、影响未复现”。

| 优先级 | 口径（本评估采用） |
| --- | --- |
| P0 | 已在 Stage 5 实测复现，直接造成持久检查点错误、账本/计费数据错误或已提交数据静默缺失；触发条件现实（常见 provider 失败、受支持的共享 client 用法）。 |
| P1 | 代码缺口已确认或已实测，可能造成已提交数据被覆盖/永久删除/静默丢失；需要特定时序、并发或操作方式，尚未在本阶段端到端复现。 |
| P2 | 代码缺口已确认/实测，主要影响可用性、资源、恢复速度或需要在未测环境（PG/Redis/多进程）才可判定；存在可行的恢复或绕过路径。 |
| P3 | 低概率/仅展示或安全口径/观察项；不直接造成核心持久数据丢失。 |

## 2. 已复现的确认风险与实测证据

### 2.1 R-01 术语抽取失败静默为空且仍写完成检查点（确认，P0）

- 静态机制（Stage 4，`VERIFIED`）：`GlossaryExtractor.extract` 使用 `_ask_json(..., default=[])`（`steps/agents/glossary_extractor.py:118`）；`_is_fallbackable` 把 `ProviderRequestError`、空响应、截断、JSON 解析错误等视为可回退（`steps/agents/base.py:39-45,162-179`）；`TranslationService.extract_batch_glossary` 仍记录 `batch_glossary_extracted`（`pipeline/translate/translation.py:576-582`）。
- Stage 5 复现（`repro_r01_r02.json`）：`FakeClient` 对 `glossary.extract` 抛 `ProviderRequestError(provider="fake", operation="glossary.extract", error_type="rate_limit", status_code=429, reason="rate_limited", resumable=True)`，随后直接调用提取器与真实 `extract_batch_glossary` 辅助函数，事件日志使用 `FileStorage`、术语使用 `SQLite GlossaryStore`。实际输出：
  - `direct_extract_result = []`，`direct_extract_exception = null`；
  - `extract_and_store_summary` 与 `extract_batch_glossary_summary` 均为 `inserted=0, conflict=0, unchanged=0, history_matched=0, history_aligned=0, history_unresolved=0`；
  - `batch_glossary_extracted_events = 1`，`event_payload = {"chapter": 7, "count": 1, "start_index": 0, "event": "batch_glossary_extracted", "summary": <全 0>, "ts": "2026-12-25T19:02:28+08:00"}`。
- 判定：**可复现（是）**。后果：不丢失原文/译文，也不产生重复计费（反而少一次有效抽取）；但**持久检查点错误（假成功）+ 术语抽取结果静默缺失**——续跑/恢复会按检查点跳过该批次，缺失术语进入后续批次与全书提示词。恢复：只能人工发现后清除/绕过该检查点重新抽取，无自动修复；可检测信号：仅事件 payload 的 `summary` 全 0 与 `count`，没有异常向上抛出、没有错误日志，普通用户难以察觉。SQLite/PG 事件写入共用同一 `TranslationService` 代码路径，但本阶段事件日志只对 File 复现，SQLite/PG 未单独跑。

### 2.2 R-02 共享 tracker 下用量账本重复计数（确认，P0）

- Stage 5 复现（`repro_r01_r02.json`，`File` 与 `SQLite` 两种存储结果一致）：两个 `UsageCoordinator` 共享同一 `LLMClient`/`UsageTracker` 交替 flush；A 首次 flush 后账本 `calls=1, prompt_tokens=7, completion_tokens=3, total_tokens=10`；B 第二次 flush 后账本变为 `calls=3, prompt_tokens=21, completion_tokens=9, total_tokens=30`（`expected_calls=2`、`observed_ledger_calls=3`、`duplicated=true`）；A 重试 flush 后 `calls=4, total_tokens=40`。
- 后果：**账本重复计费**（多记 1 次调用、10 tokens；复现中 provider 只被调用 2 次，属于账本/预算重复而非真实重复扣费），预算停止与用量报表失真。Stage 4 §3.5 指出的“两次 state_lock 之间硬崩溃”窗口：pending 已提交则重启后 `recover_usage` 发布绝对值；pending 未提交被回滚则该批 token 丢失而非重复——该结构由既有 `test_runtime_usage.py`/`test_ledger_durability.py` 与源码部分覆盖（Stage 4 静态结论，Stage 5 未重跑这些单测，也未注入崩溃）；共享 tracker 场景现有测试未覆盖。恢复：人工对账并修正账本，无自愈；可检测信号：无自动“账本 vs 供应商账单”核对，事件中无重复告警。

### 2.3 R-03 `run_steps` 跨步锁间隙与整章回写（锁间隙已复现，数据覆盖未复现，P1）

- 静态事实（`VERIFIED` 代码）：`Orchestrator.run_steps` 在 `translate` 调 `self.run(...)` 后释放整书锁，再用新的 `with store.lock():` 进入 review/assemble（`pipeline/orchestrator.py:267-281`）；标准批次 `_save_batch` 走整章 `store.save_chapter`（`pipeline/translate/translation.py:441-444`）；SQLite `save_chapters` 整章 JSON 重写并覆盖 `artifacts`/reader 投影/统计（`storage/sqlite.py:710-768`）；Autofix 另行整章回写（`pipeline/autofix/autofix_publish.py:46-88`）。
- Stage 5 锁间隙复现（`repro_r03_lockgap.json`，File 存储 + 合成 TXT）：观察 4 次锁获取；主锁 1（265.15 ms）释放到主锁 2（158.51 ms）获取之间间隔 **1.17 ms**，并发短锁写者在等待 80.3 ms 后进入并在窗口内持锁 80.33 ms（`writer_entered_between_main_locks=true`、`overlap_observed=false`）。这证明锁间隙真实存在，其他短锁写者可以在其间取得锁。
- 判定：**锁间隙已复现；整章回写实际覆盖已提交编辑的数据结果未复现**（未构造“翻译批次整章回写 vs 手动编辑”的并发数据测试）。潜在后果：窗口内其他短锁写者（手动编辑/其他任务）的已提交修改在随后的整章回写或 autofix 中被静默覆盖 → 已提交数据丢失/状态不一致；不是重复计费。部分恢复线索：`segment_revisions` 记录每段 `previous_target/new_target`，Autofix 有 `before/hash` 校验，但标准 `save_chapter` 无 CAS/版本检查，无法保证可恢复；可检测信号：无冲突报错，只能靠修订历史/用户发现。

### 2.4 B-01 WAL 漏拷导致已提交事务静默丢失（Stage 5 新确认，P1）

- Stage 5 A3 实测（P1 副本）：writer 保持打开并提交合成事件 `stage5-wal-consistency` 后（`artifact_records` 6,899 行，`-wal` 12,392 字节、`-shm` 32,768 字节，`journal_mode=wal`），只复制 `state.sqlite3` 得到的副本 `artifact_records` 为 6,898 行、marker 计数 0，`quick_check` 仍为 `ok`，Wenyi 可正常打开并读到 manifest，但 `list_events` 为空——**已提交事件静默消失**。复制 `state.sqlite3`+`-wal`+`-shm`、在线 `Connection.backup`、或干净关闭后再复制主库，三种方式均保留该事件。
- 判定：**已复现（是）**。后果：已提交数据丢失（仅发生在运行中/未检查点时做文件级复制），无报错、无损坏信号，只能靠逻辑计数/摘要比对发现。恢复：若原项目仍存在，重新用关停整目录复制或在线备份即可；若该副本是唯一备份，丢失事务不可恢复。缓解在日常操作规则与产品文档（退出 Desktop、复制整个数据根、`-wal/-shm` 是数据的一部分）；产品本身没有对“用户手动复制”的强制保护。

### 2.5 损坏检测、恢复与并发边界（A4/A5）

- A4：改写 P1 备份副本第 6986 页（字节偏移 28,614,656）后，raw `quick_check` 立即报 `*** in database main *** / Tree 2 page 6978 cell 0: invalid page number 66051`，Wenyi 打开在 214.0 ms 内抛 `WenyiError(code="database_corrupt")` 并拒绝打开；从在线备份恢复后完整性、逻辑摘要与 Wenyi 打开全部通过。说明**检测与“有备份时可恢复”已验证**；残余风险在于“用户没有可用备份”时无修复手段，且 `quick_check` 只保证结构、不保证业务语义。
- A5：持读快照与未提交写事务（`BEGIN IMMEDIATE` 内插入 `stage5/uncommitted.json`）时执行在线备份，备份包含已提交 marker、正确排除未提交行、`quick_check=ok`。未提交数据未进入备份是正确语义，不是数据丢失。

### 2.6 部分复现与仍为静态的风险（R-04…R-07、R-11、R-13、R-14）

- R-04（P2）：取消仅在重试等待/下次 attempt 前生效，在途 HTTP 只能等超时；Desktop 暂停由 supervisor 直接 `kill()` 子进程（`execution/process.py:113-128`）。Stage 5 未注入慢响应或暂停时序，故“暂停延迟多少、最后多少 token 丢失”为 `UNKNOWN`；可确定的是它丢的是**未提交在途结果**，重跑可能带来额外模型花费，但不会丢已保存章节（与 §5 语义一致）。
- R-05（P2，部分复现）：静态上 `execution/exporting.py:122-131` 用 `asyncio.shield` 等待后台渲染，取消不会抢占已开始的渲染；`exporting.py:56-58,99-107` 的失败/取消私有目录没有清理分支。Stage 5 用 `ExportDependencies` + 模拟 render/exports（`repro_r05_export.json`）复现：渲染抛错后 `private_output_left_behind=true`（残留 `partial.epub`，事件 `claim→fail`）；取消场景（模拟 render 600 ms）从请求取消到结束等待 493.4 ms，渲染完成后仍 `published_after_cancel=true`。真实导出器与 Desktop worker 未测；不删除已发布导出，但会占用磁盘与 worker 槽位，并可能诱发用户重复发起导出（重复运行，不重复计费）。
- R-06（P2，部分复现）：静态上 `local_runtime.py:242-272` 对每个 workflow 直接 `asyncio.create_task`，无全局并发上限；导出为 `Queue(128)` + 2 消费者。Stage 5 以伪造 `_run_job` 的 `LocalRuntime.enqueue`（`repro_r06_runtime.json`）复现：连续 10 次 enqueue 后 80 ms 仍有 10 个并发任务存活（`configured_limit_in_enqueue=null`）。这证明无全局上限；真实多项目 CPU/内存/DB 资源耗尽与关停时长仍未压测，`UNKNOWN`，不能把 Stage 5 基准数字当作 R-06 已完整复现。
- R-07（P2）：`review/run_store.py:find_resumable` 选择旧 failed/interrupted 轮的条件与 `_open_session` 的匹配逻辑为静态确认；Stage 5 未构造多 run 目录组合，未复现。若触发，后果是审校状态不一致（恢复旧语义轮次），不直接修改正式章节正文，因此归为状态不一致而非正文丢失。
- R-11（P2，File/SQLite 契约已复现；PG 未测）：`_wenyi_stage5_lab/contract/storage_contract_report.json` 的共享契约用例显示 File 嵌套/外层 `state_lock` 失败均留下已写内容，而 SQLite 通过 savepoint 回滚；PG 因无服务未测。后果是同一领域代码在 File 上失败时可能部分持久/状态不一致。
- R-13/R-14（P2）：Precision 在草稿/综合/保存/publication 各阶段崩溃时的恢复行为、以及 Desktop 子进程模式下暂停/截止时间的锁释放与回执时序，均只保留 Stage 4 静态结论；本阶段没有相应故障注入，`UNKNOWN`。
- R-08/R-09/R-10（P2/P1）：均依赖真实 PostgreSQL/Redis 才能判定。其中 R-10 的代码路径是 `adapters.py:97-130` 先 `shutil.rmtree(directory)` 再删项目行、无墓碑或隔离重命名；一旦 `rmtree` 中途失败或进程被杀，数据库仍把项目列为 `initialized=true` 但源文/导出已缺失——这是**永久数据丢失 + 状态不一致**，只能靠备份恢复。由于本机无 PG 且未启动 Docker，该路径**未测试**（静态代码确认）。

## 3. 风险登记表

### 3.1 Stage 4 R-01 … R-20 的 Stage 5 状态

| ID | 风险（简） | 复现状态（Stage 5） | 数据安全影响 | 恢复与可检测信号 | 优先级 |
| --- | --- | --- | --- | --- | --- |
| R-01 | 术语抽取失败静默为空并写完成检查点 | **已复现**（File 事件日志 + SQLite 术语库；SQLite/PG 事件路径未单跑） | 术语结果丢失 + 假检查点状态不一致；不丢正文；无重复计费 | 恢复：人工清检查点重抽；信号：仅事件 summary 全 0，无报错 | **P0** |
| R-02 | 共享 tracker 用量账本重复 / 崩溃窗口 | **已复现**（File & SQLite，1→3 次调用）；崩溃窗口静态/既有测试部分覆盖 | 账本重复计费；崩溃窗口可能低估或丢失增量；预算/报告失真 | 恢复：人工对账；信号：无自动账单核对 | **P0** |
| R-03 | `run_steps` 锁间隙 / 整章回写 | 锁间隙**已复现**（translate→assemble 主锁间隙 1.17 ms，并发短锁写者成功进入持锁 80.3 ms，File+合成 TXT）；整章回写实际覆盖数据未复现 | 可能覆盖已提交编辑（数据丢失/状态不一致）；非重复计费 | 恢复有限（修订历史/哈希仅局部）；无冲突信号 | **P1** |
| R-04 | 取消/暂停不中断在途 HTTP；Desktop 暂停杀子进程 | 静态；未复现 | 未提交在途结果丢失；重跑可重复调用/增加成本；非已提交数据丢失 | 信号：暂停延迟；恢复：重跑；见 §5 | P2 |
| R-05 | 导出取消非抢占 + 失败/取消私有目录不清理 | **模拟导出依赖已复现**：失败残留 `partial.epub`；取消等待渲染完成 493.4 ms 且仍 publish；真实导出器/worker 未测 | 非数据丢失：磁盘泄漏/槽位占用；可能触发重复导出 | 信号：磁盘增长/日志；恢复：人工清理 | P2 |
| R-06 | Desktop workflow 无全局并发上限；关停/恢复无期限 | `LocalRuntime.enqueue` **已复现无全局上限**（10 次 enqueue → 10 并发任务，测试期伪造 `_run_job`）；真实资源耗尽未压测 | 资源耗尽/锁竞争/busy 超时；无已证实数据丢失；可能重试/重复运行 | 信号：进程/内存/409 busy；恢复：重启/重试 | P2 |
| R-07 | Review 恢复可能取旧的不匹配失败轮 | 静态；未复现 | 审校状态不一致/混入陈旧轮次；不丢正文 | 仅人工比对 run 目录；无自动信号 | P2 |
| R-08 | 恢复把孤儿 job 标 interrupted 的延迟与误判 | 静态；PG/Redis 阻塞未复现 | 最长约 2.5 min 状态滞后；队列丢失/重复投递可致重复运行；不直接丢已提交数据 | 恢复：Resume/恢复循环；指标缺口（R-20） | P2 |
| R-09 | PG session advisory lock 跨实例同线程重入自阻塞 | 静态；PG 阻塞未复现 | 线程永久阻塞、关停 drain 超时；非直接数据丢失 | 需线程转储/PG 锁视图；未测 | P2 |
| R-10 | Web 项目删除先删文件后删行、无墓碑 | 静态；**因 PG 不可用未测** | `rmtree` 中断/失败 → 项目行仍在但源文/导出永久丢失 + 状态不一致 | 无墓碑；恢复依赖备份；信号：缺失文件报错 | **P1** |
| R-11 | File `state_lock` 嵌套无回滚 | **共享存储契约已复现**（File 嵌套/外层失败均留下写入；SQLite savepoint 回滚）；PG 未测 | File 复合写失败时部分持久/状态不一致；非重复计费 | 需失败注入；无自动信号 | P2 |
| R-12 | 空/空白 target 导出回退不一致 | `CONFLICTING` 静态；未复现 | 导出内容与预期不一致（展示/产物），非存储丢失 | 需三态导出测试；人工发现 | P3 |
| R-13 | Precision 多调用恢复/发布边界 | 静态；未复现 | 崩溃窗口可致重复付费调用/发布状态不一致 | receipts/publication 恢复有限；需故障注入 | P2 |
| R-14 | 共享客户端/取消监控在 Desktop 子进程边界 | 静态；未复现 | 未提交在途结果丢失/暂停延迟；重复调用成本 | supervisor 轮询/kill；恢复：重跑 | P2 |
| R-15 | 连通性探活不记账 | 静态；未复现；计费语义 UNKNOWN | 账本低估（计费口径）；非数据丢失 | 无信号；观察项 | P3 |
| R-16 | 失败/无 usage 响应不入账 | 静态；未复现 | 账本低估；非数据丢失 | 需日志/账单核对 | P3 |
| R-17 | File 普通写依赖 rename 持久性、无目录 fsync | 静态；未测试 | POSIX 掉电窗口最近 File 写入可能丢失 | 无检测；依赖备份/演练 | P3 |
| R-18 | 失败/异常文本落盘可能含 provider 文本 | 静态；未复现 | 隐私/敏感信息进入事件日志；非数据丢失 | 日志审计；脱敏测试 | P3 |
| R-19 | 前端 `chapterIssues` 失效映射缺口 | 静态；未复现 | 页面短时陈旧（展示不一致）；非持久数据丢失 | E2E/手动刷新 | P3 |
| R-20 | 长任务可观测性不足（心跳/队列深度/健康） | 静态；未复现 | 不直接丢数据，但延长故障发现与暴露窗口 | 需心跳/指标/锁视图 | P3 |

### 3.2 Stage 5 新增或实测强化的风险

| ID | 风险 | 复现状态 | 数据安全影响 | 恢复与可检测信号 | 优先级 |
| --- | --- | --- | --- | --- | --- |
| B-01 | 运行中仅复制 `state.sqlite3`（遗漏 WAL/SHM） | **已复现**（A3：marker 0/1，6,898 vs 6,899 行，`quick_check ok`） | 已提交事务静默丢失；无报错；非重复计费 | 恢复：从源重做在线备份/整目录复制；信号：仅逻辑摘要/计数差异 | **P1** |
| B-02 | 用户/运维备份缺少自动校验与独立恢复演练 | 未测产品功能；lab 手动流程 9/9 通过；文档已有规则 | 不完整/损坏/混杂备份可能到恢复时才暴露，放大丢失窗口 | 建议：清单哈希 + `quick_check` + 逻辑摘要 + 独立目录恢复演练 | P2 |
| B-03 | 数据库损坏且无可用备份 | 检测与“有备份恢复”已实测（A4 1/1）；无备份情形未测 | 已提交数据不可用（不可恢复）；非重复计费 | 检测强（打开即拒绝）；恢复依赖备份覆盖与保留策略 | P2 |
| B-04 | Web 备份边界（PG + `DATA_DIR` 成对、Redis 非权威） | PG/Redis 阻塞未测；静态：文档要求停服成对 `pg_dump` + 文件归档 | 若恢复到不匹配对/遗漏 `DATA_DIR`：源文或导出缺失、与 DB 不一致；Redis 丢失仅需 Resume/重新导出 | 文档流程 + 恢复后验证源访问/导出；本阶段未演练 | P2 |
| B-05 | Desktop 目录库与更新快照端到端（Rust 快照 + Python 校验/恢复） | 静态（`updates.py`、`apps/desktop/src/updates.rs`）；Stage 5 未端到端跑 | 若快照/恢复缺陷：目录库与项目不匹配或回退失败，影响项目列表/任务/导出 | 已有逐文件清单校验、失败可重跑 `--recover-upgrade`；未实测耗时/失败路径 | P2 |
| B-06 | SQLite 每连接 `quick_check` 放大（性能/资源，非数据丢失本身） | **已实测**（每请求 2–3 连接，quick_check 0.18–0.37 s，占总耗时 92%–97%；Stage 5 基准） | 无已证实数据丢失；高并发/关停时增加延迟、锁竞争与 busy 风险 | 症状：页面秒/亚秒级延迟、409 busy；缓解方向（缓存/复用连接）属 `PROPOSED` | P2 |

## 4. 数据安全不变量与验收清单（PROPOSED）

以下不变量把上述风险转成可验证的验收条件；均为建议，不是当前版本已满足的承诺：

1. **检查点只代表成功输出（R-01）**：`batch_glossary_extracted` 只能在抽取成功且术语已 upsert 后写入；失败、超时、空响应、坏 JSON、安全拦截都不得被当成“成功但为空”。验收：`FakeClient` 注入 429/坏 JSON/超时，断言无新增检查点、重跑会重新抽取；恢复后 `artifact_records.sequence` 与术语内容一致。
2. **账本幂等（R-02、R-16）**：一次逻辑模型调用最多入账一次，重试/续跑/多协调器/崩溃恢复都不重复计入；无法确认 usage 的失败请求必须有明确策略（不计或估算并标注），不能静默低估。验收：共享 tracker 双 coordinator 断言 `calls=2`；覆盖 `prepare_usage_commit` 前、中、后的崩溃矩阵及预算停止行为。
3. **单写者与版本保护（R-03、R-11）**：章节写入必须以 revision/CAS 检测并发修改，或让同一书级锁覆盖整个 `run_steps`；File/SQLite/PG 对嵌套 `state_lock` 失败提供一致的回滚契约。验收：双写者（翻译批次 vs 手动编辑/autofix）并发测试断言不静默覆盖，人工编辑可恢复。
4. **已提交数据可恢复（B-01、B-02、B-03）**：备份必须用在线备份 API 或关停后整目录复制；文件复制必须包含 `-wal/-shm/-journal`；每个备份带 SHA-256 清单 + `quick_check` + 逻辑摘要，并定期恢复到独立目录后用 Wenyi 打开。验收：重演 A3 四种情形，任何“仅主库拷贝”不得被当作有效备份；损坏副本必须被 `database_corrupt` 拒绝（A4）。
5. **删除可恢复（R-10、R-05）**：Web/Desktop 删除项目先将项目置为可恢复的 `deleting`/墓碑状态，再删文件，最后删行；中断后可重试或回滚，不出现“行在文件亡”。验收：在 `rmtree` 中途注入失败并重启恢复流程，项目要么完整、要么处于明确可重试状态并可从备份复原。
6. **未提交与已提交边界清晰（R-04、A5）**：备份/恢复只承诺已提交事务；未提交的在途结果允许丢失并重跑，但重跑不得重复入账或产生假检查点。验收：A5 场景与 R-04/R-02 组合测试。
7. **完整性拒绝优先（B-06、A4）**：任何为降低 `quick_check` 成本而做的缓存、复用或异步策略，都必须保留首次打开与文件身份/大小/mtime/WAL 状态变化时的校验；损坏副本必须继续以明确错误拒绝打开，不能以“跳过检查”换取延迟。

## 5. 提交语义、部分/未提交与数据丢失边界

区分以下状态，避免把“未提交”误报为数据丢失，或把“已提交但在 WAL”误判为安全：

| 状态 | 实例 | 崩溃/备份时表现 | 是否算数据丢失 |
| --- | --- | --- | --- |
| 已提交且已检查点到主库 | A1 在线备份、A2 干净关闭后的整目录复制 | 完整存在于主库；校验/恢复通过 | 否 |
| 已提交但仅在 WAL（未检查点） | A3 合成事件在 `-wal` 中 | 仅复制主库会静默丢失（B-01）；带 `-wal/-shm` 或在线备份保留；干净关闭会自动检查点 | **是（当且仅当备份漏掉 WAL 时）** |
| 未提交事务 | A5 的 `BEGIN IMMEDIATE` 插入 | 在线备份正确排除；回滚后不存在 | 否（按设计不属于持久状态） |
| 在途 LLM 调用/尚未 `save_chapter` 的批次 | R-04/R-14：暂停时 Desktop kill 子进程 | 内存结果丢失，需重跑；供应商可能已计费；失败/缺失 usage 还可能使账本低估（R-16） | 否（未提交）；但会造成重复调用成本与账本偏差 |
| 两阶段用量 pending | `prepare_usage_commit` 写 `usage-pending.json` 后、第二次 `state_lock` 前崩溃 | pending 已提交：下次 `recover_usage` 发布绝对值并删除 pending；pending 未提交被回滚：该批增量丢失而非重复；若账本被外部改动则抛 `ValueError` 拒绝恢复（`sqlite.py:1177-1193`、`run_store.py:722-768`） | 取决于 pending 是否已提交；结构已静态确认，异常注入未在本阶段重跑 |
| 派生/可重建数据 | `reader_chapters`/`reader_segments`、`chapter_statistics`、解析缓存 `parsed_document.json` | 丢失可重建（SQLite 旧版本升级重建统计/reader 索引、解析缓存可重算） | 否（可重建，但影响性能与首次打开体验） |
| 导出私有目录/未发布产物 | `render_export` 私有目录、失败/取消导出（R-05） | 未发布给用户，不进入已发布导出；取消/失败目录无人清理造成磁盘泄漏 | 否（不丢已发布数据；但占资源） |
| 假检查点覆盖的缺失输出 | R-01：`batch_glossary_extracted` 已写入但术语为空 | 恢复时不再重试该批次，术语缺失延续到后续批次 | 算“状态不一致 + 抽取结果丢失”（已持久化的检查点错误） |

### 5.1 可检测信号与恢复路径对照

| 信号 / 观测 | 能发现的风险 | 可靠性 | 建议恢复动作 |
| --- | --- | --- | --- |
| 事件 payload 中 glossary summary 全 0 或术语数未增加 | R-01 | 低（需主动检查事件，无报错） | 清除对应检查点并重跑术语抽取；核对 `glossary` |
| 账本 calls/tokens 与供应商账单不符 | R-02、R-16 | 中（需对账，无自动检查） | 按实际调用重建账本并冻结预算判断 |
| 打开项目报 `database_corrupt` | A4、B-03 | 高（实测 214 ms 内拒绝打开） | 保留整个项目目录（含 sidecar），从最近备份恢复到独立目录 |
| 副本行数/逻辑摘要比源少而 `quick_check` 仍 ok | B-01 | 高（前提是做了摘要比对） | 从源重新在线备份，或关停后整目录复制 |
| 页面/列表秒级延迟、409 busy | B-06、R-06 | 高（用户可见） | 降低并发/重试；记录连接数；不得以跳过完整性检查作为修复 |
| 项目列表有项目但源文/导出缺失（Web） | R-10 | 高（打开时报错） | 从备份恢复项目与 `DATA_DIR`；核对删除日志 |
| 暂停响应延迟、重跑时重复调用或预算跳变 | R-04、R-14、R-02 | 中（耗时/用量可见） | 重跑未提交批次，核对账本与实际调用 |
| 磁盘增长/残留导出私有目录 | R-05 | 中（需巡检） | 人工清理失败导出私有目录，补失败清理路径 |

## 6. 数据安全优先级 Top 5（PROPOSED，按建议顺序）

1. **R-02（P0）：先把共享 tracker 的用量账本钉成幂等/单写者。** 已实测两协调器把 2 次调用记为 3 次（账本重复计费）。建议先写两个 `UsageCoordinator` 共享同一 `UsageTracker` 的失败回归（断言 calls=2、tokens 守恒），再决定单写者所有权、按请求幂等键或账本版本号；同时补齐两次 `state_lock` 间崩溃注入用例，避免修复引入低估。
2. **R-01（P0）：术语抽取失败不得静默变成空成功并写检查点。** 区分“成功得到空列表”和“模型调用失败”；只有成功抽取并 upsert 后才写 `batch_glossary_extracted`，失败时让批次可重试且恢复时重新抽取。建议用 429/超时/坏 JSON/安全拦截的 `FakeClient` 测试固定语义，并先钉住“抽取成功 → 术语写入 → 检查点事件”的顺序（同时作为备份/恢复的一致性验收）。
3. **R-03（P1）：消除跨步锁间隙与整章回写覆盖。** 锁间隙已在 File + 合成 TXT 复现（1.17 ms 窗口内并发短锁写者进入并持锁 80.3 ms，`repro_r03_lockgap.json`）；下一步先构造“translate→review/assemble 窗口 + 手动编辑/其他写者整章回写”的数据结果，再决定把 `state_lock`/书级锁贯穿整个 `run_steps` 或为章节写入引入 revision/CAS，避免人工编辑被静默覆盖。
4. **B-01/B-02（P1/P2）：把 WAL 安全备份变成默认、可验证、可演练的操作。** 有写者时只用 SQLite 在线备份或先关停检查点；文件复制必须包含 `-wal/-shm/-journal` 并校验；每个备份产出 SHA-256 清单 + `quick_check` + 逻辑摘要，并在独立目录做恢复演练；禁止“仅复制 `state.sqlite3`”。补齐 CLI File 状态与 Desktop 目录库的同类验收。
5. **R-10 与 Web 存储验证（P1/P2）：Web 删除改为可恢复的原子流程，并在隔离 PG/Redis 上补齐验证。** `rmtree` 先于删行会留下“行在文件亡”的孤儿项目；建议改为墓碑/重命名后删行的可回滚顺序，并用失败注入验证。同时必须在隔离 PostgreSQL/Redis 环境补做 Stage 5 阻塞的项：`pg_dump` + `DATA_DIR` 成对恢复、Redis AOF/队列丢失后的恢复、R-08/R-09/R-13 的故障注入。

> 说明：B-06（SQLite 每连接 `quick_check` 导致页面/列表 0.44–1.26 s、场景 1.1–4.2 s）不是数据丢失问题，但它是最高优先级的**可用性/资源**问题（实测根因见 [数据库后端基准](../database/DATABASE_BACKEND_BENCHMARK.md)），建议与上述工作并行处理，且任何缓存/跳过策略都不得削弱“损坏数据库必须被拒绝打开”的现有保证。

建议采用 test-first 的验证顺序（PROPOSED）：

- R-02：先落共享 tracker 双 coordinator 的失败回归（期望 `calls=2`），再加崩溃注入矩阵；在此之前不要用“加锁粒度”掩盖账本版本问题。
- R-01：先落 429/坏 JSON/空响应三类 `FakeClient` 用例，断言“无新检查点且术语未写”；修复后再断言恢复路径会重试并最终写入检查点。
- R-03：先落双写者并发用例（翻译批次 + 手动编辑 / autofix），固定“覆盖/拒绝/合并”的期望，再改锁或 CAS。
- B-01/B-02：把 Stage 5 的 A3 四情形与 A4 损坏恢复写成可重复的 lab/CI 用例；任何备份工具或文档改动都必须通过这些情形。
- R-10：在隔离 PostgreSQL 环境注入 `rmtree` 中途失败并重启，验证项目处于可恢复状态；在环境就绪前保持 P1 不改动 Web 删除代码。
- 每次修复后重跑受影响单测、Ruff 与 `git diff --check`；涉及存储/锁/续跑时按仓库指南运行完整测试集（本阶段未运行，不影响上述结论的证据等级）。

## 7. 验证缺口与 UNKNOWN

- 无本地 PostgreSQL/Redis 服务且按约束未启动 Docker：R-08/R-09/R-10、B-04 与 Stage 4 Q-DB-03…09、Q-DB-12、Q-DB-15 全部未测；R-10 的“删除非原子 → 数据丢失”仅为静态代码事实（`apps/api/wenyi_api/adapters.py:97-130`），未注入失败。
- R-03 只复现了锁间隙与并发写者可进入，未构造“整章回写覆盖已提交编辑”的数据结果；R-05 使用 `ExportDependencies` + 模拟 render/exports 复现了失败残留与取消等待/发布，真实导出器与 Desktop worker 未测；R-06 只复现了 `LocalRuntime.enqueue` 无全局上限（10 并发测试任务），未做真实多项目 CPU/内存/DB 压测；R-07 及 R-04/R-13/R-14 保持“静态源码确认、未复现”，本阶段未做多 Review run 目录组合或 Precision 阶段故障注入。
- 未运行既有 Python 单测（含 `test_runtime_usage.py`、`test_ledger_durability.py`、`test_storage_pg_*` 等）；“既有测试部分覆盖”沿用 Stage 4 静态结论，需在隔离环境重新执行确认。
- 未端到端测试 Desktop 更新备份/恢复（Rust↔Python）、File 后端真实样例、Windows 锁定文件复制、PowerShell、加密备份与磁盘耗尽；A1–A5 仅覆盖 57–95 MB 项目库副本、热缓存与本机单进程条件。
- 未采集真实供应商账单/usage 数据，R-15/R-16 的真实频率与计费语义仍为 `UNKNOWN`；未做真实模型调用。
- R-01 的 Stage 5 复现只用了 File 事件日志（SQLite 术语库），未单独验证 SQLite `SqliteStorage` 与 PostgreSQL 的事件写入路径；代码共用同一 `TranslationService`，但三端存储行为差异仍需补测。
- R-02 的共享 tracker 复现只覆盖两次交替 flush（A→B→A 重试），未覆盖并发线程同时 flush 的竞争；崩溃窗口的测试文件存在但本阶段未运行，结论沿用 Stage 4 静态与既有测试描述。

## 8. 复现命令与证据索引

- R-01/R-02：证据来自 `_wenyi_stage5_lab/fault-injection/repro_r01_r02.json`，由同目录 `repro_r01_r02.py`（FakeClient + FileStorage + SqliteStorage + SQLite GlossaryStore，无真实模型/外部服务）生成；本阶段只读取结果，未修改或重跑该脚本。
- R-03/R-05/R-06/R-11 与其他证据：`_wenyi_stage5_lab/fault-injection/{repro_r03_lockgap,repro_r05_export,repro_r06_runtime}.json`、`_wenyi_stage5_lab/contract/storage_contract_report.json`、`_wenyi_stage5_lab/integrity/final_verification.json`；对应报告为同目录的 [FAILURE_INJECTION_REPORT.md](FAILURE_INJECTION_REPORT.md)、[DATA_INTEGRITY_AUDIT.md](DATA_INTEGRITY_AUDIT.md) 与 [STORAGE_CONTRACT_TEST_REPORT.md](../database/STORAGE_CONTRACT_TEST_REPORT.md)。
- A1–A5：使用 Stage 5 lab venv 的 Python 3.12.10 运行 `_wenyi_stage5_lab/backup-restore/run_backup_restore.py`（自动清理并重建自己的 lab 工作子目录，不触碰 pristine/原始样例；本机约 49 s），输出 `_wenyi_stage5_lab/backup-restore/results.json`；`ok` 字段位于 `A1_online_backup.{P1,P2,P3}`、`A2_full_directory.{P1,P2,P3}`、`A3_wal_demo`、`A4_corruption`、`A5_sharing` 与 `meta.pristine_unchanged`。
- 原始样例与 pristine 复核：运行 `_wenyi_stage5_lab/backup-restore/verify_originals.py`，输出 `originals_reverify.json`；只读取三个 Wenyi 项目目录，跳过清单中其余 10 条。
- 性能与连接放大：见 [数据库后端基准](../database/DATABASE_BACKEND_BENCHMARK.md) §1 列出的 `_wenyi_stage5_lab/benchmarks/*.json`。
- 关键字段速查：`A3_wal_demo.{a,b,c,d}_*` 对应 WAL 四情形；`A4_corruption.wenyi_open_corrupt.error_code="database_corrupt"`；`A5_sharing.backup_has_committed_event=true`、`backup_has_uncommitted_artifact=false`；`repro_r01_r02.json.R-01.event_payload.summary` 全 0、`R-02.{file,sqlite}.observed_ledger_calls=3` 且 `expected_calls=2`。

## 9. 关联文档

- [备份与恢复验证](BACKUP_AND_RESTORE_VALIDATION.md)、[翻译核心可靠性审计](TRANSLATION_CORE_RELIABILITY_AUDIT.md)、[请求响应生命周期审计](REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)
- [数据库后端基准](../database/DATABASE_BACKEND_BENCHMARK.md)、[数据库阻塞与访问模式审计](../database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)
- [Stage 4 未解决问题](../../reports/stage4/UNRESOLVED_QUESTIONS.md)、[Stage 4 技术决策](../../reports/stage4/TECHNICAL_DECISIONS.md)、[Stage 4 执行摘要](../../reports/stage4/STAGE4_EXECUTIVE_SUMMARY.md)
- [Desktop 数据与恢复指南](../../../docs/guide/desktop-data.md)、[Web 指南](../../../docs/guide/web.md)
- Lab 证据（非仓库）：`_wenyi_stage5_lab/fault-injection/repro_r01_r02.json`、`_wenyi_stage5_lab/backup-restore/{results.json,originals_reverify.json}`
