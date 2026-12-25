# 任务调度与并发机制

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

本文汇总全仓库的调度、并发与互斥机制：Core 进程内并发与锁、LLM `RequestLimits`、Web Arq 队列与恢复、Desktop `LocalRuntime` 与更新准入、原生 Rust 准入、以及前端触发方式（简述）。组件职责见 `BACKEND_COMPONENTS.md`，可靠性分析见 `STABILITY_REVIEW.md`。

## 1. 并发域总览

| 域 | 机制 | 并发上限/语义 | 证据 |
| --- | --- | --- | --- |
| 同一项目 workflow | 项目写锁（PG session advisory / OS `.run.lock` / SQLite 文件锁） | 互斥；同 kind 活动 job 幂等复用 | `VERIFIED` |
| Web workflow worker | `WorkerSettings.max_jobs=1`，每任务一个子进程 | 进程级 1 个并发 workflow | `VERIFIED` |
| Web export worker | `ExportWorkerSettings.max_jobs=2` | 2 个并发导出（每项目每 export 另有 export 锁） | `VERIFIED` |
| Desktop workflow | 每个 run 一个 `asyncio.Task` + 独立线程或子进程 | **无全局限流**，仅同项目互斥 | `VERIFIED`（文档也明示无 admission cap） |
| Desktop export | `asyncio.Queue(maxsize=128)` + 2 个消费者，单任务 `timeout=3600s` | 有界队列、2 路并发 | `VERIFIED` |
| Core 领域内并行 | 每领域临时 `ThreadPoolExecutor`，结果按输入顺序合并 | `review_concurrency=4`、`prescan_concurrency=4`、`annotation_alignment_concurrency=4`、precision 固定 3、术语笔记 `0..16` | `VERIFIED`（默认值见 `config.py`） |
| LLM 调用限流 | `RequestLimits`（每调用共享） | `max_concurrency`、RPM/TPM 配额、`max_requests`/`max_tokens`/`deadline_seconds` | `VERIFIED` |
| 原生 Rust | 进程级 `ADMISSION` 互斥 + rayon 有界池（≤6 线程） | EPUB/DOCX/PDF/编辑串行；注释仅大文档并行 | `VERIFIED`（同伴审计） |
| 前端 | React Query 轮询 + 每项目 1 个 WebSocket（重连/心跳/失效合并） | 客户端刷新，不是调度权威 | `VERIFIED`（详见 `FRONTEND_ARCHITECTURE.md`） |

## 2. Core 进程内并发与存储锁

### 2.1 线程池清单（`VERIFIED`，`packages/core/wenyi_core`）

| 位置 | 并行单元 | 规模 | 顺序保证 |
| --- | --- | --- | --- |
| `concurrency.py:15-36` `ordered_map` | 通用 `(item,result)` | 调用方给定（默认 4） | 按输入顺序 yield |
| `pipeline/review/review_chunks.py:430-456` | Review 章节内的 chunk 扫描 | `min(review_concurrency, 可运行数)`；=1 时串行 | 事件在主线程按 `(start_index,-count,event_order,attempt)` 写；结果按 job 原序合并 |
| `pipeline/review/review_rounds.py:115-143,400-431` | 冲突仲裁 / patch 提议 | `review_concurrency`；=1 串行 | 仲裁结果按输入位置；fixer 结果按 job 顺序应用 |
| `pipeline/autofix/autofix_candidates.py:172-181` | Autofix 校验/修复 job | `review_concurrency` | 按 `(chapter,index)` 聚合并排序后写计划 |
| `pipeline/translate/precision.py:444` | `three_draft_synthesis` 三份草稿 | 固定 3（`_DRAFT_IDS`） | future 结果按 draft 顺序收集后综合 |
| `pipeline/translate/glossary_notes.py:94-96` | 增量术语笔记 | `glossary_note_workers`（0 关闭，≤16） | 结果合并由服务控制 |
| `pipeline/prepare/book_understanding.py:208-214` | 章节摘要/预处理 | `prescan_concurrency` | 章节独立，按序保存 |
| `steps/agents/annotation_aligner.py:300-304` | 单段落多注释对齐请求 | `annotation_alignment_concurrency` | 按 annotation 顺序合并 |
| `llm/connectivity.py:164` | 模型连通性探测 | `min(MAX_PROBE_WORKERS, targets)` | 探测结果映射回目标 |

翻译主循环（章节、批次）严格串行：`TranslationService.run` 逐章 `translate_chapter`，每批后写回并 flush 用量（`pipeline/translate/translation.py:104-157,313-314`）；翻译只读/写同项目状态，精度模式的 3 线程使用 `client.interrupt_scope()` 并在 `save_precision_batch` 中于 `state_lock` 下复核段索引、源文与目标值后才提交。

### 2.2 用量账本协调（`pipeline/run/runtime_usage.py:31-81`）

- `UsageCoordinator` 每客户端一个内存 checkpoint，`threading.Lock` 串行化 `flush`：`store.state_lock()` 内先 `recover_usage()`，读 `source.usage_summary()` 与 checkpoint 差值，读累计账本与可选 review 账本，再 `prepare_usage_commit` 写入待提交日志；释放状态锁后推进 `checkpoint=current`，再开第二个 `state_lock` 调 `recover_usage()` 发布绝对值并记 `usage_summary` 日志。
- 幂等性来自“绝对值发布 + 待提交日志校验”：恢复时只接受 `{before, planned}` 目标身份后写入并删日志。已知限制见 `STABILITY_REVIEW.md` 与 TD-03（共享客户端两活 runtime 交替 flush）。

### 2.3 存储锁与顺序

**命名与分工**（`packages/core/wenyi_core/storage/locks.py:27-32`）：`.run.lock`（长流程书级锁）、`.state.lock`（短状态事务）、`.events.lock`（JSONL 追加）、`.assemble.lock`（装配/导出写）、`.timing.lock`（计时合并）、`.export-history.lock`（导出历史）。

- `FileLockHandle.acquire`（`locks.py:151-229`）：POSIX `flock(LOCK_EX|LOCK_NB)` / Windows `msvcrt.locking(LK_NBLCK)` 每 50ms 重试；非阻塞或超时抛 `StorageBusyError`（继承 `BlockingIOError`）；仅把 `EACCES/EAGAIN/EDEADLK/EWOULDBLOCK` 认作竞争，ENOSPC/只读目录原样抛出；等待 ≥5s 向 stderr 打印持有者记录（pid/host/since，写在偏移 64 字节处）；同进程同线程重入抛 `LockReentryError`（`_HELD_LOCKS` 进程级 dict，无显式锁，依赖 GIL）。
- **File / CLI**（`run_store.py`）：`lock()` 跑锁，`state_lock()` 用线程本地深度表实现可重入**但无事务回滚**，`events` 用独立锁，`assemble` 由 `assemble_lock` 守护，`RunStore.prepare_usage_commit` 不自带锁，依赖调用方已持 `state_lock`。
- **SQLite / Desktop**（`sqlite.py:376-489`）：每实例 `RLock` + `BEGIN IMMEDIATE` 保护状态写；嵌套 `state_lock` 用 `SAVEPOINT state_n`，失败只回滚到 savepoint；读线程本地连接在 WAL 快照上；run/export/export-history/assemble 为 OS 文件锁；`close_all()` 在全量释放跑锁时排空读者并清缓存。打开/升级 schema 由 `.schema.lock` 串行化。
- **PostgreSQL / Web**（`storage_pg.py:82-160`）：长锁 `lock()`/`export_lock(export_id)`/`assemble_lock()` 为专用 psycopg 连接上的 session advisory lock（`pg_advisory_lock` 阻塞或 `pg_try_advisory_lock` 非阻塞，非阻塞失败抛 `ProjectBusyError`）；同实例同线程深度表短路同 scope 重入；执行前 `commit()` 结束事务，避免在 LLM 调用期间持开放事务；释放时 `rollback()`+`pg_advisory_unlock`+`commit()`，连接关闭即由数据库释放。`state_lock` 用池连接 `pg_advisory_xact_lock(state)` 并在 `self._local.state_conn` 上嵌套 savepoint。
- **导出历史锁（Web）**（`export_retention.py:16-59`）：短事务用 `pg_advisory_xact_lock` / `pg_advisory_xact_lock_shared` 包住 `hashtextextended('wenyi:export-history:<pid>')`；长清理/打开用 `export_history_session_lock(pool, pid, blocking=...)`（复用池连接，失败 `BlockingIOError`，解锁异常时关闭连接以免池中残留锁）。
- **定义域锁**：`wenyi:schema`（迁移，事务级）、`wenyi:settings`（设置共享/排他，事务级）；Desktop 的 `.desktop.lock`、`.desktop-profile*.lock`、`.desktop-writers/<instance>-<pid>.lock` 见第 5 节。

**已观察到的获取顺序**（`VERIFIED` 调用点，死锁为推断）：

1. Web workflow：`storage.lock(write)` → `state_lock`/savepoint → 行操作；`runner.execute` 持写锁贯穿整个 operation。
2. Web 删除：`project_write(write)` → `export_history_session_lock` → 查活动 job/export → 删文件 → 删行（`adapters.py:105-130`）。
3. Web 导出：`export_lock(export_id)` → `claim_export`（history 事务锁）→ render（`assemble_lock`）→ `publish_export`（history 事务锁；过期清理另取 history session 锁）。
4. 暂停/完成：`request_pause` 锁项目行再锁最新 job 行；`finish_workflow` 锁项目行后 CAS job 并复查最新 job（`dal.py:131-151,280-307`）。
5. Desktop workflow 同 Web 顺序（`.run.lock` → SQLite 状态事务）；Desktop 删除 `project_write` → `.export-history.lock` → 目录库写事务 → 哨兵/清理；导出 worker 不反向取项目写锁。
6. 未发现反向获取造成环的当前路径；潜在风险是锁重入语义而非 ABBA。

## 3. LLM `RequestLimits`（`packages/core/wenyi_core/llm/limits.py`）

- **作用域**：每次 workflow 调用/客户端一个 `RequestLimits(config.llm)`，所有操作共享预算；`config.llm.providers[*].max_concurrency` 按连接限并发，`quotas[provider.quota_group]` 按组做 60 秒滑动窗口 RPM/TPM，`budget` 控制 `max_requests`、`max_tokens`（按预留估计值累计）与 `deadline_seconds`。
- **获取（`attempt`，`:69-172`）**：在 `Condition` 下循环检查：取消/超时→`check()` 抛 `RequestCancelled`/`RequestStopped`；单请求估算超过 TPM → 直接 `RequestStopped`；`requests>=max_requests` → 不可等待的 `request_budget`；`reserved_tokens+estimate>max_tokens` 且无活动请求 → `token_budget`，否则等待活动请求结算；连接并发满、RPM 满、TPM 满则等待 0.1s 并仅在原因变化时发 `llm_request_waiting` 事件。成功时 `requests+=1`、`reserved_tokens+=estimate`、`_active[conn]+=1`、向组窗口追加 `Reservation`。事件 sink（可能拿文件锁）在释放 `Condition` 后调用。
- **释放**：正常返回且 provider 回报 `actual_tokens` 时调整 `reserved_tokens` 并以实际值替换窗口占用；异常时释放预留 token；`_active` 递减并 `notify_all`。失败重试不重复消耗请求预算（请求数已计入不可退）。
- **等待与重试**：`wait_for_retry(delay)` 在退避期间不持有并发许可，每 0.1s 响应取消；统一重试由 `llm/retrying.py` 负责，provider SDK 内置重试关闭；重试等待事件 `llm_retry_wait` 进 `Metrics.record_event`（按 `call_id:attempt` 去重）。`router.py` 的 `RoutedLLMClient` 用 `CredentialRedactor` 对事件参数做字面量脱敏。
- **取消传播**：`runner.execute` 的 monitor 线程每 0.25s 查 `is_paused`，置 stop 后调 `client.cancel()` → `RequestLimits.cancel()` 设置事件并唤醒所有等待者；`progress()` 也检查暂停并抛 `PauseRequested`。
- **边界**：共享凭据没有账号级全局限流（每个 invocation 一份 `RequestLimits`），Desktop 文档明确说明这一点。

## 4. Web Arq 调度（队列、受理、Supervisor、恢复）

### 4.1 队列与 Worker 配置（`VERIFIED`）

| 设置 | Workflow worker | Export worker |
| --- | --- | --- |
| 入口 | `arq wenyi_api.workers.WorkerSettings` | `arq wenyi_api.workers.ExportWorkerSettings` |
| queue | `wenyi:workflows` | `wenyi:exports` |
| functions | `run_parse`、`run_prepare`、`run_translation`、`run_review` | `run_export` |
| `max_jobs` | 1 | 2 |
| `job_timeout` | 86400s | 3600s |
| `max_tries` | 1 | 1 |
| `on_startup` | `workflow_startup`（含 supervisor 替换） | `startup` |
| Redis pool | 独立进程；`queue._pools[url]` 进程级缓存不显式关闭 | 同左 |

签名：`sign_task(name, kwargs, api_token)` 对规范 JSON 做 HMAC-SHA256；`_worker_entry` 校验失败抛 `ValueError`；token 为空时键为 `b""`（仅完整性、无认证，TD-01）。`run_id` 由受理生成并作为 Arq `_job_id`，Arq 依此去重投递。

### 4.2 Workflow 生命周期

```text
(无 job) --admit_job--> queued --claim(CAS queued->running)--> running --回执 workflow_outcome--> 终态(done/paused/error/interrupted)
   |                       |                                      |
   | pause(queued)         | recovery(>2min, 无锁持有者, 非队列活跃)  | pause(running): 项目 pausing -> monitor 置 stop -> 写者到检查点停 -> paused
   v                       v
 paused(终态)           interrupted/paused 或 error
```

- **受理**：`job_service.start_job` 在 `project_write` 非阻塞锁内检查项目状态与同 kind `active_run_id`（复用则返回旧 `job_id`），`admit_job` 原子写 job+项目状态（PG 适配器单事务；Desktop 事务内复查状态），再 `enqueue`；失败 `fail_admission` 恢复项目状态并 503。`_job_id=run_id` 让 queued 重复提交由 Arq 去重。
- **Claim**：非隔离路径 `runner.execute` 先取写锁再 `claim`（`current_job(status="queued")` 校验 `project_id/kind/arq_job_id` 且是最新 workflow，再 CAS 到 running）。隔离 worker 由 supervisor 在 `process.run:62` 先 claim，再起子进程；子进程 `preclaimed=True` 只复验 running+latest，不再次 CAS（`runner.py:191-199`）。重复投递到达时 job 已非 queued → 直接返回，不碰活写者。
- **执行与回执**：`execute` 在块内完成 operation 后、释放写锁前把 `{"workflow_outcome": outcome.as_record()}` 写入 `jobs.result`（`:238-247`）；随后 `publish_outcome`（dispatch 层）将 job/项目落终态并写指标/事件。`WorkflowOutcome.as_record` 含 `status/project_status/message[:4000]/code`。
- **暂停**：`request_pause` 对 queued workflow 立即置 job paused + 项目 paused；对 running 只把项目置 `pausing` 并返回 `pausing`（Desktop 额外经 `notify_workflow_pause` 唤醒 Supervisor 的 `pause_requested` 事件；Web 靠每 0.25s 轮询 DB）。写者在安全检查点（`progress()` 或 LLM 取消）抛出 `PauseRequested`，`execute` 捕获后记 `task_paused` 并回执 `paused`。之后目标状态由 `finish_workflow` 以 `expected_status="running"` 条件更新落库。
- **取消/停止（Arq 超时、worker shutdown）**：`runner.run` 用 `asyncio.shield` 包 `_run_owned`；收到 `CancelledError` 时置 `stop`、记录 `CANCEL_DRAIN_WARNING_SECONDS=30s` 告警并 `drain` 等待；在途写者继续持锁直到检查点退出。`process.run` 收到取消后设置 stop，supervisor 杀掉子进程、等退出、再以 `forced=True` 发布 `interrupted/paused` 并按子进程上报的时钟补记 `interrupted` 计时。
- **导出**：`exporting.run` 取消时 `await asyncio.shield(task)` 等渲染完成并发布后才重新抛出；`execute` 持 `export_lock(export_id)`，claim 仅在 job 仍 queued 且匹配时成功，发布在 `publish_export` 中把 job 置 done；任何 `BaseException` 在锁内 `fail_export` 后再抛。

### 4.3 恢复循环（`workers/recovery.py`，每 30s，两类 worker 各自启动）

1. 选出 `updated_at < now()-interval '2 minutes'` 且 `status IN ('queued','running')`，或 `kind='export' AND status='error'` 且对应 export 仍 `pending/running` 的 job。
2. 对每行取 `storage_for(pid)`，按 export/ workflow 非阻塞获取 `export_lock(export_id)` 或 `lock()`；`BlockingIOError`（有活写者）→ 跳过。
3. 锁内重读 job，要求 `updated_at.isoformat()` 与快照一致且状态仍为 queued/running（或 export error）；queued 时查询 Arq `Job(arq_job_id, _queue_name=...).status()`，仍为 queued/deferred/in_progress 则跳过。
4. 导出：`fail_export(..., job_id=job_id)` 且记 `export_interrupted`；workflow：`finish_catalog_job(repo, job, WorkflowOutcome("interrupted","paused",...))`（有回执则用回执）且记 `task_interrupted`。
5. 循环末尾 `asyncio.to_thread(recover_export_cleanup, pool, data_dir)`：对所有 `exports.status='deleting'` 的项目非阻塞拿 history session 锁，删文件成功后删行。
6. 恢复任务在 `startup` 中先于 max_jobs 槽位运行（独立 asyncio task），因此即使 workflow 槽位被长任务占满仍执行。

**限制/推断**：没有独立心跳表，`jobs.updated_at` 只在 claim/终态（及暂停）变化；活写者的判据是 advisory/OS 锁仍被持有。`updated_at` 字符串相等比较依赖同一列在同一会话的格式化一致（`INFERRED` 通常成立）。`_run_job`/恢复不重试绕过，只把 workflow 标为 interrupted，由用户 resume 继续。

## 5. Desktop `LocalRuntime` 与准入

### 5.1 锁与所有权层级（`VERIFIED`）

- **原生单实例**（Rust）：OS 排他锁 `<data-root>/locks/.desktop-instance.lock` + `.desktop-instance.json` 发现记录（协议/端口/pid/随机实例 id）+ 仅经 stdin 传给 Python 的 32 字节 owner capability；第二实例经 TCP 激活消息转交。
- **`profile_lock`**（`ownership.py:119-163`）：所有引擎（含 standalone）先拿 `.desktop-profile-admission.lock` 短锁；native owner 在此锁下再次校验 `NativeOwner.valid()`（父 pid、端点 JSON、owner socket 质询）并取 `.desktop-writers/<instance>-<pid>.lock`；standalone 则临时取原生实例锁并持 `.desktop-profile.lock` 共享锁。
- **`WorkspaceLock`**（`local_runtime.py:48-70`）：`LocalRuntime.start()` 非阻塞取 `.desktop.lock`；失败 → runtime 启动失败（此前目录库初始化/设置重建已执行）。`close()` 在 `_shutdown` 的 `finally`。
- **项目/导出锁**：沿用 `SqliteStorage` 的 OS 文件锁与 SQLite 事务；`_interrupt` 只以非阻塞方式尝试，持锁即视为活写者。
- **`UpdateGuard`**（见 5.4）是应用层准入闸门，与文件锁正交。

### 5.2 `LocalRuntime` 调度结构（`local_runtime.py:199-572`）

- **状态**：`accepting`、`_submitted`（已登记 run_id）、`_active`（run_id→task）、`_cancelling`、`_workflows`（所有 supervisor task）、`_pause_requests`、`export_queue`（`asyncio.Queue(maxsize=128)`）、两个 `_consume` 任务（timeout=3600s）、`_recover_periodically`、`_shutdown_task`、`ProgressHub`。
- **`enqueue(name, **kwargs)`**（`:242-272`）同步执行：校验 accepting、任务名在 `TASK_NAMES`、`_job_id` 与 `run_id` 一致、目录库 `get_job_by_arq_id(run_id)` 存在且项目匹配；若 `run_id in _submitted` 或 job 状态非 queued → 返回 `LocalJob(run_id)`（幂等）。否则登记 `_submitted`：`run_export` 用 `put_nowait` 进有界队列（满则 `QueueFull` 抛出，上层 `fail_export_admission` 补偿）；workflow 直接 `asyncio.create_task(self._run_job(name, values, run_id, 86400))` 并加入 `_workflows`。**workflow 无并发上限**（每个项目自行排他），每个运行另占一个专用线程（`run_workflow_sync` 每次新建 `ThreadPoolExecutor(max_workers=1)`）或打包模式下 `workflow_child` 子进程。
- **`_run_job`**（`:413-441`）：若 `accepting=False` 则在线程里 `_interrupt(run_id, "Desktop is shutting down.")`；否则建 `_run_observed` 任务登记 `_active`，`asyncio.wait_for(asyncio.shield(task), timeout)`；超时走 `_stop_job(timed_out=True)`（取消、`gather`、再 `_interrupt`，若已落 paused/interrupted 则接受并通知）；`CancelledError` 走 `_stop_job()` 并在非 stopping 时重抛；`finally` 清 `_active/_cancelling/_submitted`。
- **`_run_observed`**（`:300-335`）：本地用 `sign_task(name, values, context.api_token)` 签发并调用 `wenyi_backend.workers.tasks.<name>({"backend": context}, **payload)`，因此与 Web 共用任务适配函数与签名校验（Desktop token 未设时同样空键）；失败时若持久 job 已是 `error` 发通知，成功返回时仅在 job 为 `done` 时发完成通知（paused 不算成功）。
- **恢复**（`:515-536`）：`start()` 中 `recover(startup=True)` 对所有 `recoverable_jobs()` 直接 `_interrupt`（workspace 锁保证旧主人已退出）；周期恢复每 30s 只处理 `updated_at` 早于 120s 的 job；`_interrupt` 取非阻塞项目/导出锁，workflow 调 `finish_catalog_job`，export 调 `fail_export`；锁竞争返回 False（绝不判定慢写者死亡）；`ProjectLocationUnavailable` 跳过。
- **Shutdown 顺序**（`stop → _shutdown`，`:538-571`）：`begin_shutdown` 置 `accepting=False`、`_stopping.set()` 并取消 `_active` 任务（不等待）→ 等进行中的 `_active` 和 `_workflows`（无超时；父进程 30s 看门狗强制退出兜底）→ 逐个取空导出队列条目并 `_interrupt`（不执行）→ 放两个 `None` 哨兵 → 等两个消费者退出（正在渲染的导出需完成/被取消后退出）→ 等维护任务 → `hub.stop()`（写回脏进度、向订阅者发 `None`）→ `finally` 释放 `.desktop.lock`。重复 `stop()` 复用 `_shutdown_task` 并 shield 等待。
- **`ProgressHub`**：`_cache` 上限 256 条、TTL 由写入方给定；`subscribe(pid)` 队列上限 64，满则丢最旧；`_persist` 等待 `_wake`/关闭事件，最多 0.25s 合并后 `flush`（`asyncio.Lock` 串行，`to_thread(save_progress)` 失败仅告警）；`stop` 后清空。

### 5.3 Desktop 任务生命周期

```text
admit_job(目录库) --enqueue--> _submitted (workflow: 独立 asyncio.Task -> _run_observed -> runner/process；export: 有界队列 -> 消费者)
   |                               |
   | 不接受/重复 run_id/非 queued    | 完成: job=done/error/paused（runner 发布）-> 通知 -> finally 清 _submitted
   v                               | 超时(3600/86400): _stop_job -> cancel -> _interrupt（若仍活动）-> paused/error
 抛异常（admission 补偿）               | 关停: begin_shutdown -> 取消 -> 等 drain -> _interrupt 排队导出 -> hub.stop -> 释放锁
```

## 6. Desktop 更新准入（`updates.py`）

- `UpdateGuard` 字段 `closed`、`inflight`、`_control`（asyncio.Lock）、`_plugin_control`。`prepare(allow_plugin_activity=False)` 在 `_control` 内**同步**置 `closed=True` 后再 await 检查（插件 busy、`inflight>0`、所有 job 无 queued/running、同一 runtime 且 `runtime.idle`）；任一失败在 `finally` 回滚 `closed=False`（包括取消）。`runtime.idle` 依据 `_submitted/_active/_cancelling/_workflows` 而非仅目录库状态。
- `cancel(allow_plugin_activity)` 需匹配 `_plugin_control`；`backup_plan()` 要求已 prepare 且非插件控制。
- `UpdateAdmissionMiddleware`：非控制路径的写方法（非 GET/HEAD/OPTIONS）先校验 token（若配置），`closed` 时 409“Desktop is preparing an update”，否则 `inflight+=1` 覆盖整个 ASGI 生命周期（包含流式上传/响应）；控制路径（`CONTROL_PATHS` 6 条）绕过计数与闸门，由路由依赖 `desktop_only` 鉴权。
- 原生安装门（Rust）：独占 profile lease → 原子置 engine closing → 拒绝活动导出（`Saves::close_if_idle`）→ 撤销通知 → 调 Python prepare/backup-plan → 停/reap engine 并确认写者静默 → 生成含 MANIFEST 的快照 → 校验后才 `update.install`；失败重起旧 engine 并重开能力。

## 7. 原生 Rust 准入与并行（摘要，同伴审计）

- `packages/core/rust/src/epub/workers.rs:9-37`：进程级 `ADMISSION` 互斥把 EPUB/DOCX/PDF/编辑的原生调用串行化；`ordered_map` 在元素数 ≥12 时才用 rayon，线程上限 6；EPUB 导出将整书资源读入内存。`config.py` 的 `prescan/review/annotation` 并发只影响 Python 线程侧，进入原生时仍被串行。
- 影响：单进程内原生 CPU 工作不能靠多 workflow 并行加速；多 Desktop workflow 会增加等待而非吞吐（`INFERRED`）。

## 8. 前端轮询与 WebSocket 触发（简述）

- `useProjectProgress(pid)`（`packages/ui/src/lib/ws.ts`）每次 mount 一条 WebSocket，open 后首帧发 `{"token": ...}`，断线指数退避 500ms→5s，60s 无帧判定死链；消息按 `changedSnapshots` 合并 500ms 后 invalidate React Query（`translation/batch→chapters,stats` 等），后台标签页忽略帧并在恢复时由活动层对账。
- `useProjectQuery` 在项目处于 `ACTIVE_STATUSES` 时轮询项目，busy→idle 时 invalidate 固定快照键并重取活跃查询；各页面另有 19 处 `refetchInterval` 字面量（1.5s–30s）。Desktop 在健康 socket 下把轮询降为 5s，并在原生可见性恢复时 `reconcileQueries`（排除凭据查询与 `chapterWindow`）。WebSocket/轮询只是观测与触发层，调度权威仍是服务端 job 表与锁。详见 `FRONTEND_ARCHITECTURE.md`。

## 9. 幂等、失败与恢复规则汇总

| 场景 | 规则 | 证据 |
| --- | --- | --- |
| 同 kind workflow 重复启动 | `active_run_id` 复用已有 job，不新建 | `job_service.py:51-55` |
| 队列重复投递 | `_job_id=run_id` + claim CAS + `current_job` 最新性校验；非 queued 直接返回 | `queue.py`、`runner.py:99-117,191-199` |
| 入队失败 | `fail_admission` 回滚 job/项目状态并 503；导出 `fail_export_admission` | `job_service.py:70-80`、`routers/export.py:80-90` |
| 重复导出请求 | Web 仅在 history 锁内复用 queued 且 format/options/快照/配置/源一致的记录；Desktop 不去重 | `adapters.py`、`local_backend.py:978` |
| worker/进程崩溃 | 锁自动随连接/进程释放；30s 恢复循环检查 >2min 且锁可取的 job；有回执按回执 | `recovery.py`、`runner.finish_catalog_job` |
| 暂停 | queued 立即 paused；running 置 pausing，写者自行停在检查点并回执 | `dal.request_pause`、`runner.execute` |
| 更新期间写入 | prepare 关闸后所有非控制写请求 409；控制路径独占 `_control` | `updates.py:62-146` |

## 10. 已知问题与风险（调度视角）

| # | 问题 | 证据 | 性质 |
| --- | --- | --- | --- |
| 1 | Desktop workflow 并发无上限（每 run 一线程/子进程、各自 SQLite 连接与 `quick_check`、子进程各有 DB 池），缺少背压与关停期限 | `local_runtime.py:190-196,242-272,554-571`；`workflow_child.py:56-91`；`docs/development/desktop.md` 明示无 cap（TD-13） | `VERIFIED` 事实；资源影响 `INFERRED` |
| 2 | 导出取消不可抢占：`exporting.run` 再次 shield 直到渲染发布完成；Arq `job_timeout=3600`/Desktop `timeout=3600` 无法中断长渲染，会占用（Web 1/2 个槽位或 Desktop 消费者/关停等待） | `execution/exporting.py:122-131`（TD-14） | `VERIFIED` 代码；时长后果 `INFERRED` |
| 3 | PG session advisory lock 跨 `PostgresStorage` 实例同线程重入会永久阻塞（`pg_advisory_lock` 无超时），同实例重入表救不了新实例；Desktop/文件锁有 `LockReentryError` 保护 | `storage_pg.py:98-130`；`locks.py:54-69`（TD-11） | 事实（潜在，未找到当前可达路径） |
| 4 | 阻塞式 `pg_advisory_lock` 等待不可被停止/取消打断，`run` 的 drain 会一直等写者取得锁并 claim 失败返回 | `storage_pg.py:114-116`；`runner.py:325-347` | `INFERRED` |
| 5 | `project_write` 持锁跨 `await enqueue`；Redis 慢时延长项目写拒绝窗口 | `job_service.py:48-73` | `INFERRED` |
| 6 | async 端点内同步受理/DB 调用阻塞事件循环（`start_job`、`admit_export`、`create_project` ）、连接池 16 与同步线程池不匹配 | `job_service.py`、`routers/export.py:58-65`、`routers/projects.py:66-126` | 代码事实 + 影响推断 |
| 7 | Desktop 周期恢复先快照再在锁内重读，但未在锁内复核 120s 年龄；`_submitted` 降低实际暴露 | `local_runtime.py:515-526,465-513` | `INFERRED` 窄竞态 |
| 8 | 共享 LLM 客户端被两个活 runtime 交替使用时 `UsageCoordinator` 各自 checkpoint 与锁无法跨 runtime 串行；prepare→checkpoint 异常窗口可重计（TD-03） | `runtime_usage.py:31-81`、`workflow.py:138-147` | 逻辑推断，需测试确认 |
| 9 | 文件锁 `_HELD_LOCKS` 为无锁进程级 dict，依赖 GIL；free-threaded Python 下不安全 | `locks.py:65-82` | 代码事实；风险条件性 |
| 10 | 前端轮询策略分散（19 处字面量，`chapterIssues` 不在完成失效集合中），可能陈旧或突发重取 | `packages/ui/src/lib/projectQuery.ts:6-11`、`ChapterProofreading.tsx:93-99`（TD-32 关联） | `INFERRED` |
| 11 | 原生 `ADMISSION` 进程级互斥使并行 workflow 在原生解析/导出上串行，并放大内存峰值 | `rust/src/epub/workers.rs:9-37`、`epub/export.rs:1006-1046`（TD-18） | 代码事实；性能 `INFERRED` |
| 12 | 导出历史清理（Web 过期清理、Desktop `_cleanup_exports`）依赖成功路径或 30s 恢复重试；失败渲染的私有输出目录无人清理 | `export_retention.py`、`local_backend.py:1365-1385`、`exporting.py:56-58` | `VERIFIED` 缺口 |

## 11. 事实/推断/未知

- **事实（VERIFIED）**：两组 Arq Worker 的队列名、`max_jobs/job_timeout/max_tries`、任务函数与签名校验路径；`runner.execute` 的 claim/回执/暂停/取消流程；`process.run` 的 claim→子进程→kill→强制发布流程；`exporting.run` 的 shield；恢复循环 30s 周期、2 分钟阈值与锁判定；`LocalRuntime` 的队列上限 128、2 消费者、无穷 workflow、超时 3600/86400、恢复 30s/120s 与关停顺序；`UpdateGuard`/`UpdateAdmissionMiddleware` 判定与 6 条控制路径；`RequestLimits` 的等待/预算/取消逻辑；Core 线程池调用点与默认并发值；`locks.py` 的锁名、重试、重入与持有者记录；PG/SQLite/File 三类锁实现。
- **推断（INFERRED）**：锁顺序无环（基于当前调用点枚举）；PG 跨实例重入为潜在而非现网 bug；事件循环阻塞/池饱和/无限并发的性能影响；Desktop 周期恢复窄竞态；原生串行化对多 workflow 吞吐的影响。
- **未知（UNKNOWN）**：真实 Redis/Arq 去重与超时取消的时序、PG 锁竞争下的实际等待与恢复延迟、Desktop 多项目满载时的进程/内存/句柄表现、Updater 原生侧与 Python 恢复的实际联调结果（未运行任何测试/服务；相关集成测试在缺少环境变量时跳过）。
