# 任务调度重构设计（Task Scheduling Redesign）

> 状态：Stage 4 重构设计（仅规划；本阶段未修改业务代码/配置/依赖/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有重构/架构选项均为 `PROPOSED`（未获批准）

## 1. 目标与范围

- 目标：在**不改变翻译/审阅语义与提示词字节**的前提下，给出一个可分批落地、可回滚的统一任务调度架构，修复“状态机分散、无租约/心跳、取消不完备、恢复靠启发式、Desktop 无背压、跨存储语义漂移”等结构性问题。
- 范围：`packages/backend/wenyi_backend/{job_service.py,project_service.py,execution/*,workers/*}`、`apps/api/wenyi_api/{workers/*,queue.py,adapters.py,dal.py,export_retention.py}`、`apps/desktop/backend/wenyi_desktop/{local_runtime.py,local_backend.py,workflow_child.py,updates.py}`、Core `pipeline/orchestrator.py` 的锁/续跑边界，以及 Rust 原生 `ADMISSION` 与 Tauri 侧更新闸门。
- 不在范围：翻译 agent/提示词/缓存身份（另见 [PROVIDER_LAYER_REDESIGN](PROVIDER_LAYER_REDESIGN.md)、[TRANSLATION_REWRITE_FEASIBILITY](TRANSLATION_REWRITE_FEASIBILITY.md)）；真实服务性能数字（待基准测试）。
- 关联证据：[TASK_SCHEDULING 知识库](../../knowledge/components/TASK_SCHEDULING.md)、[STATE_MACHINE](../../knowledge/data-model/STATE_MACHINE.md)、[STABILITY_REVIEW](../../audit/STABILITY_REVIEW.md)、[TRANSLATION_CORE_RELIABILITY_AUDIT](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)、[DATABASE_BLOCKING_AND_ACCESS_AUDIT](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)。

## 2. 现状审计（VERIFIED 机制）

### 2.1 参与者与入口

| 层 | 组件/入口 | 职责与并发 | 证据（相对路径·符号·约行） |
| --- | --- | --- | --- |
| Core 编排 | `Orchestrator`（薄 façade） | `run`/`run_review` 各取一次 `store.lock()` 贯穿；`run_steps` 在 translate 与 `_finish_steps_locked` 之间释放再取锁 | `packages/core/wenyi_core/pipeline/orchestrator.py:102-148,150-191,232-348` |
| Core 内部并行 | 章节摘要预扫、精度 3 草稿、术语笔记、Review chunks/仲裁/fixer/autofix、对齐 | 局部 `ThreadPoolExecutor`；默认 `prescan_concurrency=4`、`review_concurrency=4`、precision 固定 3、`glossary_note_workers` 0..16；结果按输入顺序合并 | `pipeline/prepare/book_understanding.py:208-234`、`pipeline/translate/precision.py:443-462`、`pipeline/translate/glossary_notes.py:91-131`、`pipeline/review/review_chunks.py:430-457`、`pipeline/review/review_rounds.py:115-143,400-422`、`pipeline/autofix/autofix_candidates.py:172-189` |
| Core 并发原语 | `concurrency.parallel`/`ordered_map` | 按输入顺序 yield；首次错误后停止启动新任务 | `packages/core/wenyi_core/concurrency.py:14-51` |
| 预算/限流 | `RequestLimits` | 每 client 实例一份；连接并发、quota group RPM/TPM 60s 窗口、budget `max_requests/max_tokens/deadline`；不持锁等待；取消 Event | `packages/core/wenyi_core/llm/limits.py:33-172` |
| 共享后端 | `job_service.start_job` | `project_write` 内查同 kind 活动 job 复用、生成 `run_id`、冻结 `config_snapshot`、`admit_job`、`await enqueue`；失败 `fail_admission` | `packages/backend/wenyi_backend/job_service.py:33-81` |
| 共享执行外壳 | `runner.execute` / `runner.run` / `publish_outcome` | 取 `storage.lock()` → claim 或复验 preclaimed → `recover_usage` → operation → 写 `workflow_outcome` 回执 → 释锁；monitor 线程 0.25s 轮询暂停并 `client.cancel()` | `packages/backend/wenyi_backend/execution/runner.py:140-247,264-306,325-347` |
| 隔离 supervisor | `execution.process.run` | 先 `claim`（`to_thread`）→ 起子进程 → 等待退出/暂停/停止；暂停或停止直接 `child.kill()`，再 `publish_outcome(forced=True)` 并补记时钟 | `packages/backend/wenyi_backend/execution/process.py:30-155` |
| 导出 | `execution.exporting` | `render_export` 写私有目录，`execute` 持 `export_lock` claim/publish/fail；`run` 用 `shield`，取消要等渲染完成 | `packages/backend/wenyi_backend/execution/exporting.py:27-131` |
| Web 队列 | Arq `WorkerSettings` / `ExportWorkerSettings` | workflow `wenyi:workflows`，`max_jobs=1`、`job_timeout=86400`、`max_tries=1`；export `wenyi:exports`，`max_jobs=2`、`3600s`；签名 HMAC；`_job_id=run_id` 去重 | `apps/api/wenyi_api/workers/__init__.py:81-105`；`apps/api/wenyi_api/queue.py:13-25`；`packages/backend/wenyi_backend/workers/signing.py` |
| Web 恢复 | `recover_jobs` + `_recovery_loop` | 每 30s；筛选 `updated_at < now()-2min` 的 queued/running（或 export job=error 且 export 未完结）；非阻塞取锁 → 锁内重读并比对 `updated_at` → queued 问 Arq 状态 → 置 interrupted/paused 或 fail_export；末尾重试导出清理 | `apps/api/wenyi_api/workers/recovery.py:25-93`；`workers/__init__.py:31-38` |
| Desktop 运行时 | `LocalRuntime` | 每 workflow 一个 `asyncio.Task`（**无全局上限**）→ 线程或 `workflow_child` 子进程；导出 `Queue(maxsize=128)` + 2 消费者（3600s timeout）；启动恢复全量中断、周期恢复仅 >120s 且未在 `_submitted`；关停顺序固定 | `apps/desktop/backend/wenyi_desktop/local_runtime.py:199-572`（关键 210-211,242-272,413-441,465-536,538-571） |
| Desktop 恢复/目录 | `LocalBackend.recoverable_jobs`、`finish_catalog_job` | 两个 UNION：常规 queued/running；export job=error 且 export 未完结；`_interrupt` 仅非阻塞拿锁成功才改状态 | `apps/desktop/backend/wenyi_desktop/local_backend.py:1036` 起；`local_runtime.py:465-513` |
| Desktop 更新准入 | `UpdateGuard`/`UpdateAdmissionMiddleware` | `_control` 内同步置 `closed=True` 再检查插件/`inflight`/活动 job/`runtime.idle`；失败回滚；非控制写请求在关闭时 409 | `apps/desktop/backend/wenyi_desktop/updates.py:46-146` |
| 原生 | Rust `ADMISSION` + rayon | 进程级 `Mutex` 串行化 EPUB/DOCX/PDF/编辑；rayon ≤6 线程；注释处理才并行 | `packages/core/rust/src/epub/workers.rs:9-37`（Stage 3 复核） |
| 前端 | WS + 轮询 | 仅观测/缓存失效；`useProjectQuery` 3s、19 处 `refetchInterval`；不是调度权威 | `packages/ui/src/lib/ws.ts:40-52,64-260`、`packages/ui/src/lib/projectQuery.ts:6-49` |

### 2.2 当前作业状态（跨三端拼接）

- Web 作业行 `jobs.status` 实际取值：`queued → running → done | paused | error | interrupted`（由 `claim`、`WorkflowOutcome` 与恢复写入；`jobs.kind` 为 `parse|prepare|translation|review|export`；行号见 `apps/api/wenyi_api/dal.py` 与 `execution/runner.py:57-137`）。`result.workflow_outcome` 是 runner 在释锁前落下的回执；`finish_catalog_job` 优先用回执，避免旧投递/恢复覆盖终态。`VERIFIED`。
- Desktop 目录库 `jobs` 为 JSON document（`status/run_id/arq_job_id/params/result/error/updated_at`），加 `_submitted/_active/_cancelling/_workflows` 内存集合表示真实归属；`exports` 为 `pending/running/done/error/deleting`。`VERIFIED`（`local_backend.py:113-148`、`local_runtime.py:210-211`）。
- File/CLI 没有独立 job 表：`timing.json` 记录运行时钟，恢复由 `run` 重新进入、依赖 `manifest` 与章节/术语检查点跳过已完成工作。`VERIFIED`（`pipeline/prepare/preparation.py:65-124`、`pipeline/translate/translation.py:306-314`）。
- 因此“状态机”目前是**三套实现 + 字符串约定**：无共享枚举/DB CHECK、无统一 `pause_requested`/`cancel_requested` 字段、无租约/心跳列。`VERIFIED`（`STATE_MACHINE.md` 复核）。

### 2.3 取消/暂停/停止的实际路径（VERIFIED）

| 场景 | 传播 | 生效点 | 缺口 |
| --- | --- | --- | --- |
| Web 暂停 running | `request_pause` 置项目 `pausing`；runner monitor 线程 0.25s 查 `projects.is_paused` → `stop.set()` + `client.cancel()`；`progress()` 也检查并抛 `PauseRequested` | 下一次 `limits.check`/重试等待切片/`progress()`/子进程 supervisor 轮询 `is_paused`（0.1s） | 在途 HTTP/流不可抢占（等 SDK timeout）；阻塞式 `pg_advisory_lock` 等待也不可取消 |
| Web 取消（Arq 超时/关停） | `runner.run` 的 `asyncio.shield`；`CancelledError` 设置 `stop` 后 `drain` 等写者退出 | 写者到安全检查点退出；导出则 `shield` 等渲染完成 | 导出取消可能超过 Arq `job_timeout`；Arq 已记失败而导出随后可能发布（`INFERRED`，需实测） |
| Web 隔离 worker 暂停/停止 | supervisor `process.run` 等待 `pausing`/`closing` 任务 | 直接 `child.kill()`，随后 `publish_outcome(forced=True)` 补记时钟/事件 | 子进程内尚未落盘的结果丢失；仅靠已保存批次恢复 |
| Desktop 暂停 | `notify_pause` 唤醒 `watch_pause` 事件 → `process.run` 的 `pause_requested`；或轮询 `is_paused` | 同 Web supervisor：kill 子进程后强制置 paused；in-process `run_workflow_sync` 走 runner monitor | 打包/非打包路径行为略有差异（`workflow_child.py:94-149`、`local_runtime.py:285-298`） |
| Desktop 超时/关停 | `_run_job` 的 `wait_for(timeout=86400/3600)`；`_shutdown` 取消 `_active` 并等 `_workflows`（无超时，父进程 30s 看门狗） | `_stop_job` → cancel → join → `_interrupt`（非阻塞锁）；关停清空导出队列逐个 `_interrupt` | 无全局并发上限；慢原生渲染让关停拖到父看门狗强杀；`_interrupt` 记录只写日志 |
| 本地取消（CLI） | `LLMClient.interrupt_scope`（主线程 SIGINT）→ `client.cancel()` + `KeyboardInterrupt` | 同 `RequestLimits` 检查点 | 嵌套/线程内 SIGINT 语义受限（`llm/base.py:108-124`） |

### 2.4 问题清单（S-xx）

| ID | 问题 | 证据 | 置信 | 影响 |
| --- | --- | --- | --- | --- |
| S-01 | 作业状态/终态规则在 Web/Desktop/File 三处独立实现，字段与合法迁移不统一 | `execution/runner.py:57-137`；`local_backend.py`（admit/finish）；`local_runtime.py:443-536` | VERIFIED 结构 | 语义漂移、修复遗漏、难以加新状态 |
| S-02 | 无租约/心跳：恢复以“`updated_at` 够旧 + 非阻塞锁可取得”判定死写者 | `workers/recovery.py:29-68`；`local_runtime.py:515-526` | VERIFIED 代码 | 崩溃后最长约 2.5min 假 running；`updated_at` 不随进度更新；无进程死亡通知；PG 阻塞锁等待无法取消 |
| S-03 | Desktop workflow 无全局并发上限 | `local_runtime.py:242-272` | VERIFIED 代码 | 多项目并跑时线程/子进程/内存/句柄/SQLite 连接与 `quick_check` 放大；关停变慢（影响待基准测试） |
| S-04 | 导出取消失效（`shield` 等渲染完成）、失败/取消私有目录不清理 | `execution/exporting.py:56-58,99-107,122-131`；`local_runtime.py:554-571` | VERIFIED 代码 | 槽位占用、磁盘泄漏（TD-14） |
| S-05 | `run_steps` 锁间隙：translate 释放书锁后再取锁做 review/assemble | `pipeline/orchestrator.py:267-281` | VERIFIED 代码 | 跨步插入写者/覆盖风险（条件性，TD-10） |
| S-06 | PG session advisory 锁跨实例同线程重入自死锁；阻塞等待不可取消 | `storage_pg.py:98-130` | VERIFIED 代码 / 条件性 | 线程永久阻塞（当前未找到生产路径） |
| S-07 | `start_job` 持项目写锁跨 `await enqueue`，且 async 端点内做同步 DB 操作 | `job_service.py:48-73`；性能审计 §5.1 | VERIFIED 代码 / 影响推断 | Redis 慢时延长同项目写拒绝窗口；事件循环阻塞 |
| S-08 | 共享 LLM client 的 `UsageCoordinator` 以进程内 checkpoint 为准；跨 runtime/崩溃窗口有重复或丢失风险 | `runtime_usage.py:31-81`；`pipeline/run/runtime.py:53-55` | VERIFIED 机制 / 可达性推断 | 账本不一致（TD-03） |
| S-09 | Review 恢复选择旧轮、`round_scope` 实例级状态；Export/任务去重规则 Web 与 Desktop 不同 | `review/run_store.py:407-441`；`adapters.py:220-248`；`local_backend.py:978` | VERIFIED 代码 | 审校结果错配/重复导出 |
| S-10 | 原生 `ADMISSION` 进程级互斥与无界 workflow 叠加：并行不增吞吐只增等待 | `rust/src/epub/workers.rs:9-37`；`local_runtime.py:242-272` | VERIFIED 机制 / 影响推断 | 多项目并跑的资源竞争（TD-18） |
| S-11 | 前端/可观测缺口：`chapterIssues` 不在统一失效映射；无 job 心跳指标；`/health` DB 故障仍 200 | `ws.ts:40-52`、`projectQuery.ts:6-11`、`routers/health.py` | VERIFIED 代码 | 陈旧视图、故障发现慢 |
| S-12 | 恢复循环跳过条件不完备：`ProjectLocationUnavailable` 时跳过且只写日志；tombstone 清理依赖有限触发 | `local_runtime.py:465-513`、`recovery.py:25-93`；`local_backend.py:1365-1414` | VERIFIED 代码 / 部分推断 | 库恢复后任务滞留到下次扫；清理延迟 |

## 3. 目标调度架构（PROPOSED）

### 3.1 设计原则

1. **一个作业模型，三种存储适配**：领域层定义 `JobState`/迁移校验/租约/幂等键契约；PG、SQLite catalog、File timing 各自提供 `JobStore` 适配器，不再各自发明终态规则。
2. **调度与执行分离**：宿主（Arq/Desktop/CLI）只负责“投递 + 并发配额 + 唤起”；所有权以持久化 `owner_id + lease_epoch` 为准，`runner` 仅执行。
3. **所有状态变更带幂等键与期望状态**：`admit(run_idempotency_key)`、`claim(job_id, owner, expected_epoch)`、`heartbeat`、`complete(epoch, receipt)`、`release(epoch)`；旧 epoch 的写入一律无效。
4. **取消是持久意图 + 协作检查点**：`cancel_requested_at` 落库；执行者在检查点读取并抛 `JobCancelled`；超时后由 supervisor 强制终止并记录 `forced`。
5. **用量与结果按序提交**：先保存结果检查点，再提交账本增量（同一逻辑状态事务或持久 outbox），最后回报作业终态；任何重放按 `call_id`/批次键幂等。
6. **背压先于并发**：workflow 并发受每存储/每宿主配额约束；超过配额进入 `queued` 并给出位置，而不是无界创建任务。

### 3.2 统一作业生命周期（PROPOSED 状态机）

```mermaid
stateDiagram-v2
    [*] --> QUEUED: admit(幂等键, 冻结 config_snapshot)
    QUEUED --> LEASED: claim(owner, epoch++) 成功
    QUEUED --> CANCELLED: cancel_queued(原子)
    LEASED --> RUNNING: 执行器启动并写回执类型
    RUNNING --> PAUSING: request_pause(写 cancel/pause 意图)
    RUNNING --> CANCELLING: request_cancel(写意图)
    RUNNING --> COMPLETED: complete(epoch, receipt=done)
    RUNNING --> FAILED: fail(epoch, 安全错误)
    RUNNING --> LEASE_EXPIRED: heartbeat 超时(由恢复器判定)
    PAUSING --> PAUSED: 检查点停止 + 回执(paused)
    CANCELLING --> CANCELLED: 检查点停止或强制终止
    LEASE_EXPIRED --> PAUSED: 有回执/无回执按策略(可恢复)
    LEASE_EXPIRED --> FAILED: 不可恢复错误(如损坏)
    PAUSED --> QUEUED: resume(新 run_id, 继承检查点)
    FAILED --> QUEUED: 用户显式重试(新 run_id)
    COMPLETED --> [*]
    CANCELLED --> [*]
    FAILED --> [*]
    note right of RUNNING: 取消/暂停意图持久化;<br/>执行器只在检查点响应;<br/>强制终止记 forced=true
```

### 3.3 调用与所有权关系（PROPOSED）

```mermaid
flowchart TB
    subgraph Clients["触发方"]
        UI["UI / API routers"]
        CLI2["CLI"]
        UPD["Desktop UpdateGuard"]
    end
    subgraph Admission["受理/准入"]
        JOB["JobService.submit(idempotency_key, kind, params)"]
        Q["Queue/Quota 策略<br/>per-store 并发上限 + 全局上限"]
        STORE["JobStore 适配器<br/>PG jobs / Desktop catalog / File timing"]
    end
    subgraph Sched["调度器（宿主内，薄）"]
        ARQ2["Arq 队列/worker 槽位"]
        LR["LocalRuntime 调度队列<br/>workflow 有界队列 + 导出队列"]
        RUNNER["JobRunner<br/>claim(epoch) / heartbeat / run / settle"]
    end
    subgraph Exec["执行（既有组件复用）"]
        ORCH2["Orchestrator<br/>run / run_review (单锁贯穿)"]
        CHILD["workflow_child 子进程<br/>(隔离写者)"]
        EXPORT["exporting.execute<br/>可取消检查点"]
        NATIVE["Rust 原生调用<br/>ADMISSION 串行"]
    end
    subgraph Ledger["账本/检查点"]
        CKPT["章节/术语/精度/审阅检查点<br/>(现有 artifact/表)"]
        USAGE2["UsageLedger outbox<br/>call_id 幂等 + 水位线"]
    end
    UI --> JOB
    CLI2 --> RUNNER
    UPD -->|"关闭准入: 拒新作业, 等 idle"| JOB
    JOB --> Q --> STORE
    Q --> ARQ2
    Q --> LR
    ARQ2 --> RUNNER
    LR --> RUNNER
    RUNNER -->|"epoch 有效"| ORCH2
    RUNNER --> CHILD --> ORCH2
    RUNNER --> EXPORT --> NATIVE
    ORCH2 --> CKPT
    ORCH2 --> USAGE2
    RUNNER -->|"completed/failed + 释放租约"| STORE
    HEART["Heartbeater<br/>lease_expires_at 续期"] --- RUNNER
    RECOVER["LeaseRecoverer<br/>过期租约 → PAUSED/FAILED"] --> STORE
    RECOVER -. "只清理到期租约, 不判断'慢=死'" .-> RUNNER
```

### 3.4 核心契约（PROPOSED）

**JobRecord（最小字段集）**

| 字段 | 说明 | 兼容性 |
| --- | --- | --- |
| `job_id` / `run_id` | 现有 `run_id` 保留；`job_id` 为存储主键 | 不变 |
| `kind` | `parse|prepare|translation|review|export`（与现有 `TASK_FUNCTIONS` 对齐） | 不变 |
| `status` | 统一枚举 `queued|leased|running|pausing|paused|cancelling|cancelled|completed|failed`；旧值映射见 §6 | 新增 `leased/cancelling/cancelled`，旧行按 §6 读入 |
| `owner_id` / `lease_epoch` / `lease_expires_at` | 所有权与租约；`heartbeat` 单调延长；epoch 每次 claim 递增 | 新增列/JSON 字段（PG 迁移 v4、Desktop catalog user_version++，均为 PROPOSED） |
| `cancel_requested_at` / `pause_requested_at` | 持久取消/暂停意图 | 新增；替代部分 `projects.status=pausing` 的隐式约定（保留旧字段同步写） |
| `idempotency_key` | 受理幂等键（默认 `project_id+kind+params_digest`，同 kind 活动作业复用；resume 用新 `run_id`） | 兼容 `active_run_id` 语义 |
| `priority` / `queue_position` | 调度顺序（先入先出，可按 kind 加权） | 新增（可选） |
| `heartbeat_at` / `attempt_count` / `forced_stop` | 观测与恢复；`forced_stop` 记录强制终止 | 新增 |
| `config_snapshot` | 沿用 `runtime_document` 冻结 | 不变 |

**状态与所有权规则**

1. `submit` 原子检查幂等键与同 kind 活动作业（等价现 `active_run_id`），写入 `queued` 并入队；入队失败把作业置 `failed` 并回滚项目状态（等价 `fail_admission`）。
2. `claim(job_id, owner, expected_epoch)` 仅允许 `queued→leased` 或 `leased→leased`（过期租约接管，epoch+1）；旧 epoch 的 `heartbeat/complete/fail` 被条件更新拒绝。Web 用 `UPDATE ... WHERE status=... AND lease_epoch=%s`，Desktop 用 catalog 事务内 CAS。
3. `heartbeat` 由执行器/子进程 supervisor 每 `heartbeat_interval`（PROPOSED 5–10s，由测试/基准确定）续期 `lease_expires_at`；子进程经父进程或独立通道上报；不进入 `updated_at` 业务语义。
4. `recover` 只处理 `lease_expires_at < now()` 的 `leased/running/pausing/cancelling` 作业（以及现有“queued 超时且不在队列”的补丁）：若存在有效回执按回执；否则写 `paused`（可恢复）或 `failed`（不可恢复），清理导出/资源。
5. 取消/暂停：`request_pause/cancel` 只写意图并唤醒（Desktop `notify_pause`；Web 现有 0.25s 轮询 DB 或事件通道）；执行器在检查点抛 `PauseRequested/JobCancelled`；supervisor 最多等待 `grace_seconds`（PROPOSED，可配置，当前为 0：直接 kill）再强制终止，并写 `forced_stop`。导出渲染在 `native_export`/渲染循环中增加协作取消点（文件 I/O 块之间），仍保证已发布产物不被半写覆盖。
6. **顺序与幂等**：批次内顺序固定为“保存结果检查点（现有 `save_chapter`/precision publication）→ 账本 outbox 提交（`call_id` 幂等）→ 作业进度/终态”。作业 `completed` 只在整个 operation 返回并写完回执后写入；`paused` 不写完成；恢复后由新 `run_id` 续跑既有检查点。
7. **配额**：`max_workflows`（全局，Desktop 默认与测试基线确定）+ `max_per_store`（SQLite 每项目写者 1、PG 每项目写者 1、原生调用 1）+ `max_exports`（沿用 2）。超过全局配额时作业保持 `queued`，调度队列有界（PROPOSED：workflow 队列上限由配置确定，满时 `submit` 返回 429/503 可重试错误），导出队列保留 128 上限。
8. **Rust 准入**：`ADMISSION` 从“process-wide Mutex”改为“可等待的许可队列（带 FIFO 与取消）”，并让预算考虑原生阶段；在调度层把“需要原生重 CPU”的作业视为占用一个原生槽位，避免无界 workflow 全部卡在互斥锁上。

## 4. 路线比较：增量重构 vs 替换调度器 vs 维持现状（PROPOSED）

| 维度 | 方案 A：增量修补 | 方案 B：宿主内分阶段替换调度内核（推荐） | 方案 C：维持现状 |
| --- | --- | --- | --- |
| 具体做法 | 补心跳列/清理/并发上限/导出取消点，保留现有 `runner`/`LocalRuntime`/Arq 逻辑分散 | 在共享后端抽 `JobService + JobStore + JobRunner + LeaseRecovery` 统一契约；Web 仍用 Arq 槽位、Desktop 仍用 asyncio 宿主、CLI 保持同步；Core `Orchestrator`/agents/存储检查点复用；`run_steps` 改为单锁贯穿 | 不改 |
| 解决的问题 | S-02/S-03/S-04 的部分；S-01/S-05/S-08 结构性风险残留 | S-01..S-12 大部分；状态机/租约/取消/顺序统一；保留现有对外 API/存储格式兼容 | 无 |
| 改动面/风险 | 小、风险低；但多次补丁可能造成第四套实现 | 中：需要共享 `JobStore` 端口、PG 迁移 v4、Desktop catalog 迁移、File 侧轻量 job 文件；但可逐宿主切换、特性开关回退 | 无新增；风险随时间累积 |
| 测试/回归 | 局部单测 | 可用 Fake JobStore + 现有 `test_local_runtime.py`/`test_worker_state_review.py` 等作为回归基线；需要新增恢复/租约/取消契约矩阵 | 无 |
| 回滚 | 容易 | 每个宿主独立开关；旧列/旧字段双写期只读旧状态即可回滚（见 §6） | 不适用 |
| 结论 | 作为方案 B 的第 1 阶段（先补安全洞） | **推荐**：分阶段替换宿主内调度内核，而不是另起独立调度服务 | 不推荐 |

**推荐理由（证据导向）**：现有 Arq/Desktop 宿主已提供持久队列与进程隔离（`workers/__init__.py`、`process.py`、`local_runtime.py`），主要缺陷是**契约缺失**（状态、租约、取消、顺序）而非宿主本身不可用；直接替换为独立调度器会引入新的部署面与迁移/兼容成本，却仍需修复同一批契约。方案 B 复用既有 agent/storage/检查点与子进程隔离，把变更限制在调度内核与适配器。

## 5. 分阶段实施（PROPOSED，不修改任何代码）

| 阶段 | 内容 | 交付/开关 | 回滚 |
| --- | --- | --- | --- |
| P0 基线 | 固化现有行为：离线 fake 调度/恢复/取消测试矩阵、PG/Redis 隔离集成入口、Desktop 临时数据根并发压测脚本 | 仅测试与文档（不改变业务） | 无行为变化 |
| P1 契约与只读观测 | 定义 `JobStatus`/`JobRecord`/`JobStore` 端口；先在 Web/Desktop 读路径接入状态映射与观测（`heartbeat_at` 可空，租约为空=旧逻辑） | 特性开关 `scheduler_contract` 默认关 | 关开关即回旧路径 |
| P2 租约与取消意图 | PG 增量迁移加列（可空）、Desktop catalog `user_version+1` 加 JSON 字段；claim/heartbeat/complete 带 epoch 条件；暂停/取消写意图并保留旧字段同步；`heartbeat` 与 `lease_expires_at` 接管恢复判定（旧 `updated_at` 逻辑作为后备） | 开关按宿主启用；双写期旧版本仍可读/取消 | 停用开关恢复旧恢复规则；新列可保留 |
| P3 Desktop 配额与导出取消 | `LocalRuntime` 加全局/每存储信号量与有界 workflow 队列；`process.run` 支持优雅取消宽限；导出渲染增加协作取消点并清理私有目录 | 配额默认值由 P2 基准结果确定；可配置关闭 | 配置回退为“无上限/立即 kill”；清理逻辑独立无害 |
| P4 顺序与账本 | 引入账号/批次账本 outbox（`call_id` 幂等）与“先检查点后账本”顺序；`run_steps` 改单锁（在 `Orchestrator` 内合并 translate 与 finish 步骤） | 账本版本迁移（与 ADR-S4-01/13 一起）；`run_steps` 变更单独 PR | 账本双读旧 schema（v3 兼容）；`run_steps` 可回退调用旧路径 |
| P5 原生许可与清理 | Rust `ADMISSION` 改可取消许可队列；清理失败导出目录、Web 删除墓碑（按 TD-04 独立决策）、`chapterIssues` 失效表补齐 | 各自独立 PR + 基准/测试 | 单独回退各 PR |

## 6. 兼容性与数据迁移（PROPOSED）

- **旧状态映射**：`done→completed`、`error→failed`、`interrupted→paused`（可恢复，保留 `interrupted` 作为审计原因字段 `terminal_reason`）、`running` 在无租约旧行上按“租约字段为空 → 用旧 `updated_at` 逻辑”只读兼容；`pausing` 作为 `pausing` 意图态保留。
- **PG**：新增可空列（`lease_epoch int not null default 0`、`owner_id text`、`lease_expires_at timestamptz`、`heartbeat_at timestamptz`、`cancel_requested_at`、`pause_requested_at`、`idempotency_key text`），加部分唯一索引约束“同项目同 kind 活动作业”与幂等键；旧代码忽略新列仍可运行（迁移只增不改，PROPOSED 为 v4）。索引/锁策略需在隔离 PG 验证。
- **Desktop catalog**：JSON document 向后兼容（旧版本忽略未知字段；新版本读旧行补默认值）；`user_version` 升级必须与 `catalog.require_current` 的拒绝策略一起设计（旧应用会拒绝新库，需在 RISK_AND_ROLLBACK_PLAN 中说明升级/回滚窗口）。
- **File/CLI**：不强制引入 job 表；可选的 `jobs.jsonl`/timing 扩展只作观测，CLI 继续同步运行；恢复语义保持“manifest/检查点跳过”。
- **API 兼容**：`JobEnqueued` 响应、`/projects/{pid}/workflow` 投影与前端状态映射需把新状态映射到既有 UI 语义（`cancelling` 可显示为 stopping，`cancelled` 可映射为 paused/error 由产品决定，PROPOSED）；不改变现有路由与 id 格式。

## 7. 各存储后端的恢复语义（PROPOSED）

| 后端 | 租约存储 | 崩溃后首个观察者 | 判定 | 动作/保留 |
| --- | --- | --- | --- | --- |
| File/CLI | 无独立作业行；timing 记录 `run_id/status` | 下次 `run`/`prepare`/`run_review` | `manifest`/检查点决定跳过；发布日志/用量 pending 恢复 | 不引入租约；中断由用户重新执行，保持现有“manifest 最后提交”与章节发布日志 |
| SQLite 项目 + Desktop catalog | catalog `jobs` 行 + `lease_expires_at` | LocalRuntime 启动恢复 + 每 30s `LeaseRecoverer` | 到期租约（不依赖“锁是否可拿”作为唯一判据；锁仍用于避免并发写） | 有回执按回执；无回执→`paused`（可恢复）；导出→`failed` + 清理私有目录；不误杀持有有效租约的长任务 |
| PostgreSQL/Web | `jobs` 行 + 租约列；Arq 仅作投递 | 每 30s `LeaseRecoverer`（独立 asyncio task，先于槽位） | 租约到期且条件更新成功（epoch 校验）；queued 超时且不在 Arq 队列则置 interrupted | 写 `terminal_reason` + 指标/事件；导出失败/清理；旧 Arq 投递因 `claim` 条件失败直接返回 |
| 进程内/嵌入调用 | 无持久化 | 调用方 | 不参与恢复 | 保持现有 `Engine`/`File` 语义 |

## 8. 测试与验收（PROPOSED；待授权后实施）

1. **单元契约**：`JobStore` 契约测试在 Fake/PG/SQLite 三实现上跑同一迁移矩阵（合法/非法迁移、旧 epoch 被拒、幂等键复用、租约接管）；`JobRunner` 在 Fake 时钟下测 heartbeat 续期/过期/强制停止。
2. **恢复矩阵**：在 claim 后/运行中/回执前/回执后各点崩溃；有/无回执；租约有效/过期；导出/工作流；对照现有“最长 2.5min 假 running”的旧行为基线。
3. **取消矩阵**：queued/running/pausing/cancelling 各状态收到 pause/cancel；在途慢 HTTP、慢原生导出、子进程被杀；等待上限与 `forced_stop` 记账。
4. **并发/背压**：Desktop N 项目同时提交；Web 多 worker 槽位（max_jobs=1/2）与多副本恢复；断言全局/每存储上限、队列长度、关停时长（基准策略见 [TESTING_AND_BENCHMARK_STRATEGY](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)）。
5. **顺序/幂等**：批次翻译成功后/账本提交前崩溃、账本提交后回执前崩溃；验证不重复计费、不丢账本、检查点与作业终态一致。
6. **不回归**：既有 `test_local_runtime.py`、`test_worker_tasks.py`、`test_worker_queues.py`、`test_worker_state_review.py`、`test_runtime_usage.py`、`test_ledger_durability.py`、隔离 PG 的 `test_storage_pg_*.py` 与真实 PG/Redis 集成（需环境变量）全部通过并有记录。

## 9. ADR 与批次映射（PROPOSED）

- ADR-S4-02（任务调度重构）与 ADR-S4-13（统一任务生命周期/状态机）：本文件 §3–§5 作为输入；相关 ADR-S4-01（翻译核心/账本与提交顺序）、ADR-S4-11（Provider 契约）与 ADR-S4-01/14（迁移兼容与回归门禁）见 [ARCHITECTURE_DECISION_RECORDS](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)。
- 批次（Stage 4 正式批次，见 [REFACTORING_BATCHES](../implementation-roadmap/REFACTORING_BATCHES.md)）：B0（测试/基准基线）→ B1（翻译链路可靠性：账本/提交顺序/单锁/检查点语义）→ B2（数据库与数据访问：锁一致性/JobStore 端口/契约）→ B3（任务调度与 Provider：生命周期/租约/取消/Desktop 并发/导出清理）→ B7（兼容清理与门禁）。历史背景见 Stage 3 [REFACTORING_TRACKER](REFACTORING_TRACKER.md)；总览见 [MASTER_REFACTORING_PLAN](MASTER_REFACTORING_PLAN.md)；回滚细节见 [RISK_AND_ROLLBACK_PLAN](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)。
- 与翻译核心改写的关系：本方案属于 [TRANSLATION_REWRITE_FEASIBILITY](TRANSLATION_REWRITE_FEASIBILITY.md) 的路线 B 中“替换结构性问题模块（调度/所有权/账本顺序）”的部分。

## 10. 事实 / 推断 / 未知

- **事实（VERIFIED）**：§2 表格中的入口、并发参数、锁/恢复/取消路径与行号均来自基线源码复核；`run_steps` 双锁、`LocalRuntime` 无 workflow 配额、导出 `shield` 与失败目录不清理、PG session 锁在专用连接上、`UsageCoordinator` 两阶段、`UpdateGuard` 逻辑与 `recovery.py` 条件均为代码事实。
- **推断（INFERRED）**：各问题的运行时影响与优先级；新状态机对用户体验与恢复时间的影响；方案 B 的改动成本与收益；跨宿主同时切换的风险。
- **未知（UNKNOWN）**：真实 PG/Redis/Desktop 并发下的租约/心跳间隔取值、队列上限取值、取消等待宽限取值、Arq 超时与导出发布的交错结果、Rust 原生许可队列实现细节；均需基准与故障注入后确定。
