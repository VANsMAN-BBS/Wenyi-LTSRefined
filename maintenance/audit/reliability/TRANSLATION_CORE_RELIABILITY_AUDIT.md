# 翻译核心可靠性审计（Translation Core Reliability Audit）

> 状态：Stage 4 可靠性审计（静态源码调查；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有重构/架构选项均为 `PROPOSED`（未获批准）

## 1. 范围、方法与置信边界

- 范围：`packages/core/wenyi_core/pipeline/`（prepare/run/translate/review/autofix/finalize）、`steps/agents/`、`llm/`、`storage/`、`formats/` 导出边界，以及驱动它们的 `packages/backend/wenyi_backend/execution/`、`apps/api/wenyi_api/workers/`、`apps/desktop/backend/wenyi_desktop/local_runtime.py` 与前端 `packages/ui/src/lib/ws.ts`、`projectQuery.ts`。
- 方法：以 Stage 3 知识库为线索，在基线源码上逐项复核入口、顺序、锁与错误处理；本次**未运行**任何测试、服务、模型或故障注入，因此“运行时影响/可达性”一律标 `INFERRED` 或 `UNKNOWN`，不写任何实测耗时、吞吐或内存数字（需要时写“待基准测试”）。
- 与既有文档的关系：调度细节见 [TASK_SCHEDULING_REDESIGN](../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md)，请求级细节见 [REQUEST_RESPONSE_LIFECYCLE_AUDIT](REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)，数据库/锁细节见 [DATABASE_BLOCKING_AND_ACCESS_AUDIT](../database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)，总览与批次见 [MASTER_REFACTORING_PLAN](../../planning/refactoring/MASTER_REFACTORING_PLAN.md)、[REFACTORING_BATCHES](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)。背景知识见 [TRANSLATION_PIPELINE](../../knowledge/translation/TRANSLATION_PIPELINE.md)、[TRANSLATION_SEQUENCE](../../knowledge/translation/TRANSLATION_SEQUENCE.md)、[REVIEW_PIPELINE](../../knowledge/translation/REVIEW_PIPELINE.md)、[QUALITY_CONTROL](../../knowledge/translation/QUALITY_CONTROL.md)、[STABILITY_REVIEW](../STABILITY_REVIEW.md)。

## 2. 可靠性边界总览（VERIFIED 入口）

| 阶段 | 主入口（相对仓库路径：符号·行） | 持久化/检查点 | 主要失败点（静态） |
| --- | --- | --- | --- |
| 输入解析 | `packages/core/wenyi_core/pipeline/prepare/input_preparation.py:parse_document`（约 92-149） | `parsed_document.json` 缓存；`source_sha256` 前后哈希 | 解析中断/缓存损坏不自动重建；MinerU/BabelDOC 外部失败 |
| 初始化 prepare | `pipeline/prepare/preparation.py:PreparationService.prepare`（83-124）、`_initialize_document`（153-240） | 先 `stage_document` → 摘要/分析 → `save_manifest(initialized=True)`（218-220）→ `finish_initialization` | manifest 之前失败可重入；分析/摘要已计费但未记账窗口（`finally` flush 在 151） |
| 批次规划 | `pipeline/translate/translation.py:TranslationService._chapter_batches`（215-224）、`_plan_batch`（404-430） | `BatchPlan.capture` 内存快照 | 术语/上下文随批次变化，身份由内容手拼 |
| LLM 调用 | `llm/router.py:RoutedLLMClient._complete`（163-292）→ `llm/transport.py:ProviderAdapter.generate`（100-125）→ `provider_retry`（`llm/retrying.py:408-468`） | 路由内 `RequestLimits.attempt` 预留；分析器/usage tracker 内存累计 | 重试/fallback 逐层放大；在途 HTTP 不可抢占；usage 记账与持久化分离 |
| 保存译文 | `pipeline/translate/translation.py:_save_batch`（432-460）→ `store.save_chapter`；`storage/run_store.py:RunStore.save_chapter`（579-583） | File 原子替换单文件；SQLite/PG 状态事务 | 标准模式整章回写；`run_steps` 跨步锁间隙（`pipeline/orchestrator.py:232-281`） |
| 对齐/术语 | `translation.py:_align_batch_context`（490-508）、`extract_batch_glossary`（549-583） | `batch_glossary_extracted` 事件即检查点；术语表 upsert 独立事务 | 术语抽取失败被 `_ask_json(default=[])` 静默为空并仍记检查点（TD-02，`steps/agents/glossary_extractor.py:118`、`steps/agents/base.py:144-185`） |
| 三稿精度 | `pipeline/translate/precision.py:PrecisionBatchExecutor.execute`（43 起）、`_PrecisionRun`（147 起）；`translation.py:save_precision_batch`（511-547） | `drafts/*.json`、`calls/*`、`result.json`、`publication.json`、`ready→published` | 多调用崩溃恢复靠 receipt + publication；发布前编辑冲突抛 `PrecisionError` |
| Review | `pipeline/review/review_workflow.py:ReviewService.run_session`（246 起）、`review_chunks.py`、`review_rounds.py` | `ReviewRunStore` 目录/chunks/agents/checkpoint；影子 `target_overrides` | 恢复选择可能取旧失败轮（TD-26，`review/run_store.py:find_resumable` 407-441）；fixer 失败降级为未解决建议 |
| Autofix | `pipeline/autofix/autofix_publish.py:AutofixPublisher.apply`（23-133） | 先写 `autofix/index.json`（`applying`），再校验 before/hash 逐章写入 | 整章回写覆盖并发编辑（条件性，TD-10 关联）；索引失败位置留 `partial` |
| 导出 | `packages/backend/wenyi_backend/execution/exporting.py:render_export`（27-85）、`execute`（88-107）、`run`（122-131） | 私有 `<exports>/<id>/` → 发布；5 条保留轮转 | 取消非抢占（`asyncio.shield`）；失败私有目录无清理；空 target 回退语义（TD-17） |

```mermaid
flowchart TD
    subgraph CLIENT["宿主/前端"]
        UI["UI WS + 轮询<br/>packages/ui/src/lib/ws.ts"]
        CLI["CLI workflows.py"]
        API["Web API routers/job_service.py"]
        HOST["Desktop LocalRuntime<br/>local_runtime.py"]
    end
    subgraph SCHED["调度与执行外壳"]
        ARQ["Arq workers<br/>max_jobs=1 / 2"]
        SUP["workflow supervisor<br/>execution/process.py"]
        RUN["runner.execute<br/>持 storage.lock()"]
        REC["recovery 30s / >2min<br/>workers/recovery.py"]
    end
    subgraph CORE["翻译核心"]
        ORCH["Orchestrator.run_steps<br/>pipeline/orchestrator.py"]
        PREP["PreparationService.prepare"]
        TR["TranslationService.run<br/>章节/批次串行"]
        REV["ReviewService / Autofix"]
        ASS["Assembly / Export snapshot"]
    end
    subgraph LLM["LLM 层"]
        ROUTER["RoutedLLMClient._complete"]
        LIM["RequestLimits.attempt"]
        ADP["ProviderAdapter.generate<br/>+ provider_retry"]
        USAGE["UsageTracker 内存累计"]
    end
    subgraph STORE["持久化"]
        PG["PostgreSQL 项目状态/作业/导出"]
        SQL["SQLite state.sqlite3 + catalog"]
        FILE["File JSON/JSONL + locks"]
        REDIS["Redis 队列/进度/发布订阅"]
    end

    UI --> API
    UI -. "仅观测/失效，不是权威" .-> REDIS
    HOST --> RUN
    API --> PG
    API --> REDIS
    API --> ARQ
    ARQ --> SUP
    SUP --> RUN
    CLI --> ORCH
    RUN --> ORCH
    RUN --> REC
    ORCH --> PREP
    ORCH --> TR
    ORCH --> REV
    ORCH --> ASS
    TR --> ROUTER
    REV --> ROUTER
    ROUTER --> LIM
    ROUTER --> ADP
    ROUTER --> USAGE
    USAGE -. "仅显式 flush 才落盘<br/>runtime_usage.py" .-> PG
    USAGE -. flush .-> SQL
    USAGE -. flush .-> FILE
    TR --> PG
    TR --> SQL
    TR --> FILE
    REC -. "以锁是否可取判定活写者" .-> PG
    REC -. .-> SQL
    TR --> REDIS
    RUN --> REDIS

    FAIL1["F1 run_steps 锁间隙<br/>translate→review/assemble"]
    FAIL2["F2 术语抽取静默为空<br/>却写完成检查点"]
    FAIL3["F3 用量从 provider 成功<br/>到账本落盘的崩溃窗口"]
    FAIL4["F4 取消在途调用/导出<br/>非抢占"]
    FAIL5["F5 失败/取消导出目录<br/>无清理"]
    FAIL6["F6 Desktop workflow 无上限<br/>+ SQLite 每连接 quick_check"]
    FAIL7["F7 恢复判定仅靠锁+updated_at<br/>无心跳"]
    FAIL8["F8 整章回写 vs 并发编辑<br/>条件性覆盖"]
    FAIL9["F9 前端轮询分散/失效表<br/>可能陈旧（含 chapterIssues）"]

    ORCH -.-> FAIL1
    TR -.-> FAIL2
    USAGE -.-> FAIL3
    ADP -.-> FAIL4
    ASS -.-> FAIL5
    HOST -.-> FAIL6
    REC -.-> FAIL7
    REV -.-> FAIL8
    UI -.-> FAIL9
```

> 说明：图中实线为调用/写入关系，`VERIFIED` 于上述入口；虚线失效点是静态识别的风险边界，运行时可达性与放大幅度为 `INFERRED`。

## 3. 端到端顺序复核（关键事实）

1. **批次内顺序固定为“计划 → 模型 → 保存译文 → 对齐 → 日志 → 术语抽取 → 笔记 → 历史 → flush 用量”**。`_translate_batch`（`translation.py:367-402`）先 `_plan_batch`、`_save_batch`，再对齐、写 `batch_translated`、调用 `extract_batch_glossary`（内部还有一次 `glossary.extract` 模型调用）、更新笔记与内存历史；`translate_chapter` 在循环末尾才 `self._runtime.usage.flush(store, scope="batch")`（306-314）。因此：**译文落盘先于术语，术语先于账本**。`VERIFIED`。
2. **BatchPlan 不是持久检查点，只是内存快照**；恢复时由 `resume_batches` 按 `segment.target is None` 重新切批（`pipeline/translate/translation_batch.py:96-117` 附近），`_resume_batch` 会对已保存批次补做对齐与术语抽取（`translation.py:327-365`）。`VERIFIED`。
3. **异常与取消路径**：`RequestStopped/RequestCancelled` 继承 `BaseException`（`llm/limits.py:15-23`），不会被 `Agent._ask_json/_ask_text` 的 `except Exception` 吞掉；但会被 `TranslationService.run` 的 `finally` 触发一次 `usage.flush(scope="translate")`（`translation.py:152-153`）。而 `runner.execute` 中 monitor 线程每 0.25s 轮询 `projects.is_paused` 并调用 `client.cancel()`（`execution/runner.py:154-163`）；已发出的 HTTP 请求仍受 SDK `timeout` 约束，取消只在重试等待/下次 attempt 前生效（`llm/retrying.py:427-438,446-449`，`llm/transport.py:100-125`）。`VERIFIED`（代码）；真实取消延迟 `UNKNOWN`。
4. **run_steps 锁间隙（TD-10）**：`Orchestrator.run_steps` 若含 `translate` 调 `self.run(...)`（其内部 `with store.lock()` 在执行完即释放，`orchestrator.py:102-148`），返回后在 `with store.lock():`（272）再进入 `_finish_steps_locked` 做 review/assemble。两段锁不连续，窗口内任何只取较短锁的写者（或另一进程）可插入。`VERIFIED`（代码事实）；Web/Desktop 的 API 常规写多经 `project_write` 拒绝 running/pausing 项目，因此真实可达路径需枚举所有 `state_lock` 写者，`INFERRED`。
5. **用量账本两阶段**：`UsageCoordinator.flush`（`pipeline/run/runtime_usage.py:31-81`）在 `with self._lock:` 内先持 `state_lock` 调 `recover_usage`、计算 `usage_delta`、读累计账本、`prepare_usage_commit` 写 pending；退出锁后更新内存 `_checkpoint = current`（72），再开第二次 `state_lock` 调 `recover_usage` 发布并写 `usage_summary` 事件。`VERIFIED`。若进程在两个锁之间硬崩溃：pending 日志已在盘上，重启后任何 `recover_usage`（如 `runner.execute` 入口 202 行）会把绝对增量发布；但**如果第一次锁的提交阶段尚未完成就崩溃**，checkpoint 仍是旧值，重启后内存 tracker 归零，等待下次 flush 的增量会重新包含未发布部分（是否重复取决于 pending 是否落盘；若 pending 已落盘且已被恢复发布，新进程 tracker 从 0 开始，不会重复；若 pending 未提交且被回滚，则该批 token 丢失而非重复）。`VERIFIED` 结构；三条路径与真实 PG 行为 `INFERRED`/`UNKNOWN`，见 Q-01。
6. **共享客户端/多协调器**：`PipelineRuntime.__init__` 允许注入 `client` 并创建自己的 `UsageCoordinator`（`pipeline/run/runtime.py:36-55`）；若同一 `LLMClient`（同一 `UsageTracker`）被两个活跃 runtime 交替 flush，两个 coordinator 各自维护 checkpoint，第二个会把第一个已 flush 的增量再次计入。`VERIFIED`（代码逻辑，Stage 3 TD-03/Q-01 仍开放）；现有测试未覆盖（`packages/core/tests/test_runtime_usage.py` 存在，但未运行且不含该场景）。`INFERRED`。
7. **术语检查点语义**：`GlossaryExtractor.extract` 使用 `_ask_json(..., default=[])`（`steps/agents/glossary_extractor.py:118`）；`_is_fallbackable` 将 `ProviderRequestError`/空响应/截断/JSON 解析错误以及任何非 `WenyiError/ValueError` 异常视为可回退（`steps/agents/base.py:26-45,162-179`）。因此可重试 provider 失败、熔断安全拦截（Gemini 的 `RuntimeError`，`llm/providers/gemini.py:302-303`）等都会变成空术语列表；`extract_batch_glossary` 仍写 `batch_glossary_extracted`（`translation.py:576-582`）。`VERIFIED`。
8. **Review 影子状态与 Autofix 正式写入**：Review 仅在 `target_overrides` 中推进（见 `review/session.py`、`QUALITY_CONTROL.md`），只有 `pipeline.review_autofix=True` 时才在 `_run_review_locked` 进入 `ReviewAutofixService.run`（`orchestrator.py:185-191`）；`AutofixPublisher.apply` 逐章加载整章、校验 `current == before` 与 `before_hash` 才改 target 并 `store.save_chapter(chapter)`（`pipeline/autofix/autofix_publish.py:46-88`）。`VERIFIED`。
9. **导出**：`render_export` 在 `assemble_lock()` 内从快照写私有输出，`execute` 在 `export_lock(export_id)` 内 claim/publish/fail；`run` 对 `to_thread(execute)` 任务加 `shield`，取消时再次 `await asyncio.shield(task)`（`execution/exporting.py:122-131`）。`VERIFIED`。

## 4. 重点失效模式分析

### 4.1 请求生命周期与取消缺口

- 取消是协作式的：预算检查（`limits.check`）、等待循环（`attempt` 每次 0.1s）、重试等待切片、每次 attempt 入口检查 `should_cancel`；ProviderAdapter 不主动中断底层 HTTP（`llm/transport.py:100-125`、`llm/providers/_openai_compatible.py:181-194` 仅设置 SDK timeout）。`VERIFIED`。
- 在 `RoutedLLMClient._complete` 里，若 adapter 在重试耗尽后抛出可重试错误，router 才切下一个 fallback；非可重试错误（如 400/401）立即终止（`llm/router.py:270-291`）。`RequestStopped` 不属于 `Exception`，不会进入该 `except Exception`，直接向上传播。`VERIFIED`。
- 风险：暂停请求到达时若恰好处于一个长 HTTP 响应中，任务会等到该请求返回或超时才响应 pause；Desktop 的 supervisor 在 pause 时**直接 `child.kill()` 不等最后保存**（`execution/process.py:113-128`），因此最后在途结果可能丢失，但已落盘批次保留。`VERIFIED` 代码；用户感知延迟与丢失窗口 `INFERRED`/待测。

### 4.2 持久化与保存顺序

- File 后端：`RunStore.state_lock` 仅持有 OS 文件锁并维护线程本地深度，嵌套失败**没有回滚**（`storage/run_store.py:216-245`）；`save_chapter` 直接原子替换章节 JSON（579-583），`save_chapter_with_status` 走 `ChapterPublication.commit` 两文件重做日志（585-596，`storage/chapter_publication.py:47-83`）。SQLite/PG 的 `state_lock` 嵌套为 savepoint（`storage/sqlite.py:377-399`、`apps/api/wenyi_api/storage_pg.py:144-160`）。`VERIFIED`。
- 因而共享领域代码只有在“外层事务不要求回滚”的前提下才三端一致；当前批次保存是“写一次就成功”的简单路径，所以风险主要是**未来/现有的复合写**（例如初始化清理与评测中记录的差异）。`VERIFIED`（机制）；是否已存在依赖 savepoint 语义的多端差异路径 `UNKNOWN`（Stage 3 审计 §3.7 有线索，未复现）。
- 标准批次的 `save_chapter` 整章回写与 Web 段落编辑（假设其可能只持 `state_lock` 或短锁）的条件性覆盖风险见 TD-10/R-06：需枚举所有段落编辑路由的锁层级才能证实可达。`INFERRED`。

### 4.3 调度与并发

- 核心翻译主循环逐章、逐批串行（`translation.py:132-147,306-314`）；并发只出现在：章节摘要预扫、精度 3 草稿、术语笔记、Review chunks/仲裁/fixer/autofix、注释/样式对齐（`ThreadPoolExecutor` 局部，默认 `review_concurrency=4` 等，见 `TASK_SCHEDULING.md` §2.1 与 `translation.py` 调用点）。`VERIFIED`。
- Web：workflow worker `max_jobs=1`、每次再起子进程；export worker `max_jobs=2`（`apps/api/wenyi_api/workers/__init__.py:82-105`）；恢复循环每 30s、阈值 `updated_at < now()-2min`、以能否取得 session/OS 锁判定写者是否存活（`apps/api/wenyi_api/workers/recovery.py:29-93`）。`VERIFIED`。
- Desktop：`LocalRuntime.enqueue` 对每个 workflow 直接 `asyncio.create_task`，**无全局并发上限**；导出是 `Queue(maxsize=128)` + 2 个消费者（`apps/desktop/backend/wenyi_desktop/local_runtime.py:210-211,242-272`）。每个子进程自带 SQLite 连接与新实例 `quick_check`；多项目并跑会线性放大线程/进程/连接/内存（`INFERRED`，待基准测试）。`VERIFIED`（代码）。
- Rust 原生扩展用进程级 `ADMISSION` 互斥 + rayon（≤6 线程），同进程内原生解析/导出串行（Stage 3 复核；本次未逐行读 Rust）。`VERIFIED`（Stage 2/3 证据，行号近似）。

### 4.4 前后端任务一致性（轮询/WS）

- WS 仅用于观测与缓存失效：`useProjectProgress` 收到首帧 snapshot、按 `changedSnapshots(kind)` 500ms 合并后 invalidate React Query；`batch→chapters,stats`、`chapter→project,chapters,stats`、`review→workflow,review-runs,review-run`、`log→events` 等（`packages/ui/src/lib/ws.ts:40-52,111-133`）。`useProjectQuery` 在项目 `ACTIVE_STATUSES` 时按 3s 轮询并在 busy→idle 时重取 `snapshotKeys`（`packages/ui/src/lib/projectQuery.ts:6-49`）；`chapterIssues` 不在 `changedSnapshots` 与 `snapshotKeys` 中（TD-31 线索，`projectQuery.ts:6-11`、`ws.ts:40-52`）。`VERIFIED`（代码）；陈旧视图是否发生、持续多久 `INFERRED`/待 E2E。
- 后端重启/断线时前端靠轮询与重连后 `state` 事件对账，不是调度权威；恢复循环在作业崩溃后最长约“30s 轮询 + 2min 宽限”才把 `running` 改为 `interrupted`（Web），期间 `progress_quiet` 只是提示。`VERIFIED` 机制；真实可见延迟待测试。
- 进度丢失不改变持久状态；但 `runner.execute` 仅在 operation 返回/异常后写终态回执，若进程在 `claim` 后、回执前崩溃且锁已释放，依赖恢复循环把 job/项目拉回一致。`VERIFIED`。

### 4.5 数据安全、空 target 与导出保真

- `target is None` 才是未译，`""` 是合法已完成空译（`translation_batch.py:resume_batches`、`translation.py:306-309`）。导出侧是否对空/空白 target 回退源文是 TD-17（D-05 未决），本次只复核到 Autofix 发布把 `segment.target or ""` 作为 current（`autofix_publish.py:69-79`），以及标准保存原样保留 `None`/`""`。导出 writer 的端到端表现本次未执行，标 `CONFLICTING`/`UNKNOWN`。
- 导出使用 `create_export_snapshot` 的一致快照（PG `REPEATABLE READ READ ONLY`，`storage_pg.py:567-585`；File `RunStore.create_export_snapshot` 约 525-550；`ExportSnapshotStore` 再深拷贝），`render_export` 在写前写后校验源哈希（`exporting.py:49-84`）。`VERIFIED`。
- 失败/取消导出私有目录无清理路径；成功保留只轮转 5 条历史；Desktop 周期恢复只看 `recoverable_jobs()`（`local_runtime.py:515-536`、`exporting.py:56-58,99-107`）。`VERIFIED`（代码缺口）；磁盘增长量待测。

### 4.6 可观测性

- 有：`events.jsonl`/`events` 表、`pipeline_error`/`task_paused`/`task_completed`、`llm_*` 事件（`llm/router.py:215,233,245,271-285`、`llm/retrying.py:347-405`）、指标 `wenyi_tasks_total`/`wenyi_llm_retries_total`/`wenyi_queue_depth`/`wenyi_task_cancel_drains_total`（`packages/backend/wenyi_backend/metrics.py`，Stage 3 复核）、`progress_quiet` 提示。
- 缺口：无 job 心跳字段/表；`wenyi_queue_depth` 只统计 queued；`/health` 在 DB 不可用时仍 200 且仅返回 `db` 状态；恢复跳过/锁竞争只写日志，无专门指标；`runner.execute` 的 `pipeline_error` 直接写 `error=str(error)`（`execution/runner.py:225-234`，TD-28 脱敏不一致线索）；失败请求 `sample=None` 不入账（`llm/usage.py:UsageTracker.record`，Stage 3 复核）。`VERIFIED` 代码缺口；监控在真实事故中的覆盖度 `UNKNOWN`。

## 5. 风险登记表（R-01 … R-20）

> 候选批次已对齐 Stage 4 正式批次 [REFACTORING_BATCHES](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)（B0 基础保障、B1 翻译链路可靠性、B2 数据库与数据访问、B3 任务调度与 Provider 架构、B4 术语库独立化、B5 EPUB 功能裁剪、B6 前端与交互、B7 架构整合与清理；G 为门禁触发的整书重写可行性程序，不是普通批次）。现有测试列仅指静态存在的测试文件/套件，**未运行**。

| ID | 风险 | 证据（相对路径·符号·约行） | 置信 | 影响 | 触发 | 现有测试 | 需要的验证 | 候选批次 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| R-01 | 术语抽取失败静默为空且仍记完成检查点 | `steps/agents/glossary_extractor.py:extract` 118；`steps/agents/base.py:_is_fallbackable` 39-45、`_ask_json_messages` 162-179；`pipeline/translate/translation.py:extract_batch_glossary` 576-582 | VERIFIED 代码 / INFERRED 影响 | 后续批次与全书提示词缺术语、续跑不再重试 | provider 429/超时/空响应/坏 JSON/安全拦截 | `test_glossary_agents.py` 等（未运行） | FakeClient 注入可重试错误跑最小批次，断言事件/检查点/术语表（Q-02） | B1 |
| R-02 | 用量账本共享 tracker 重复计费 / 崩溃窗口丢失增量 | `pipeline/run/runtime_usage.py:UsageCoordinator.flush` 46-81；`pipeline/run/runtime.py` 53-55；`storage/run_store.py:prepare_usage_commit/recover_usage` 722-768 | VERIFIED 机制 / INFERRED 可达 | 账本重复或低估，预算/报表失真 | 同 client 两 runtime 交替 flush；两次锁间崩溃 | `test_runtime_usage.py`、`test_ledger_durability.py`（未运行，未覆盖共享 tracker） | 共享 tracker 交错 flush + 各异常注入单测（Q-01） | B1 |
| R-03 | `run_steps` 跨步锁间隙 / 整章回写覆盖并发编辑 | `pipeline/orchestrator.py:run_steps` 267-281；`pipeline/autofix/autofix_publish.py:apply` 46-88；`pipeline/translate/translation.py:_save_batch` 441-444 | VERIFIED 代码 / INFERRED 可达 | 人工编辑或其他写者修改被覆盖 | 编辑/其他任务在 translate 完成到 review/assemble 之间或 autofix 期间写入 | `test_orchestrator_*.py`、`test_review_autofix.py`（未运行） | 枚举全部 `state_lock` 写路径 + 双写者并发集成测试（Q-05） | B1 |
| R-04 | 取消/暂停不能中断在途 HTTP；Desktop 暂停直接杀子进程 | `llm/retrying.py:decorate/cancellable_sleep` 427-449；`llm/transport.py:generate` 100-125；`execution/runner.py:monitor_pause` 154-163；`execution/process.py:run` 113-128 | VERIFIED 代码 | 暂停延迟到超时；已返回但未保存的最后结果丢失 | 用户暂停/关闭时正处长模型调用或刚返回 | `test_runtime_usage.py`、`test_local_runtime.py`（未运行） | 注入慢响应/暂停时序测延迟与丢失窗口 | B3 |
| R-05 | 导出取消非抢占 + 失败/取消私有目录不清理 | `execution/exporting.py:run` 122-131、`render_export` 56-58、`execute` 99-107；`execution/process.py:123-124` | VERIFIED 代码 | worker 槽位/Desktop 消费者被长渲染占住；磁盘累积 | 大书/PDF 渲染时取消、worker 超时、渲染抛错 | `test_export_*`、`test_local_runtime.py`（未运行） | 慢渲染 + 取消/超时注入，断言槽位释放与目录清理（Q-10 相关） | B3 |
| R-06 | Desktop workflow 无全局并发上限；关停/恢复无期限 | `apps/desktop/backend/wenyi_desktop/local_runtime.py:enqueue` 242-272、`recover` 515-536、`_shutdown` 554-571；`workflow_child.py:workflow_supervisor` 94-149 | VERIFIED 代码 / INFERRED 资源影响 | 多项目并跑时进程/内存/句柄/SQLite 连接膨胀；关停拖长 | 同时启动多个项目 workflow | `apps/desktop/backend/tests/test_local_runtime.py`（未运行） | 临时数据根 N 项目压测资源峰值与关闭时长（Q-10 扩展） | B3 |
| R-07 | Review 恢复选择可能取旧的不匹配失败轮 | `review/run_store.py:find_resumable` 407-441；`pipeline/review/review_workflow.py:_open_session` 133-244 | VERIFIED 逻辑 / INFERRED 触发 | 恢复旧语义的审校轮次，混入陈旧版本 | 存在旧 failed/interrupted 与新 completed 不匹配或新完成但配置变化 | `test_routing_resume.py`、`test_review_*.py`（未运行） | 构造多目录组合断言选择（Q-17） | B3 |
| R-08 | 恢复把崩溃/孤儿 job 标为 interrupted 的延迟与误判 | `apps/api/wenyi_api/workers/recovery.py:recover_jobs` 29-93；`apps/desktop/backend/wenyi_desktop/local_runtime.py:recover` 515-526；`workers/__init__.py:_recovery_loop` 31-38 | VERIFIED 机制 / INFERRED 时序 | 最长约 2.5min 显示 running；PG 锁等待不可取消；跨实例重入风险 | 进程在 claim 后崩溃；慢锁等待；多副本 | `test_worker_state_review.py`、`test_worker_queues.py`、PG 测试默认跳过（未运行） | 隔离 PG/Redis 崩溃恢复、锁等待取消、重复投递（Q-04/Q-05） | B3 |
| R-09 | PG session advisory lock 跨实例同线程重入自阻塞 | `apps/api/wenyi_api/storage_pg.py:_session_lock` 98-130 | VERIFIED 代码 / INFERRED 条件性 | 线程永久阻塞且不可取消 | 同一线程用新 `PostgresStorage` 实例对同项目同 scope 重入 | `test_storage_pg_session_lock.py`（fake psycopg，未运行） | 真实 PG 两实例嵌套测试（Q-04） | B2 |
| R-10 | Web 项目删除先删文件后删行、无墓碑 | `apps/api/wenyi_api/adapters.py:PostgresRepository.remove_project` 97-130 | VERIFIED 代码 | 崩溃/部分删除后项目仍列出但源/缓存缺失 | `rmtree` 中途失败/断电 | `test_project_deletion.py`（mock，未运行） | 隔离 PG 注入 rmtree 失败后重启验证（Q-03） | B2 |
| R-11 | File `state_lock` 嵌套无回滚，与 SQLite/PG 语义不同 | `storage/run_store.py:_state_lock` 216-245；`storage/sqlite.py:state_lock` 377-399；`storage_pg.py:state_lock` 144-160 | VERIFIED 代码 | 未来/现有复合写在 File 部分持久 | 嵌套状态锁内层异常被外层捕获继续 | `test_file_storage.py`、`test_locks_contract.py`（未运行） | 三后端同一嵌套失败契约测试 | B2 |
| R-12 | 空/空白 target 在导出侧回退源文（不一致） | `pipeline/translate/translation.py:306-309`；`pipeline/autofix/autofix_publish.py:69-79`；导出 writer 待复核 | CONFLICTING（TD-17） | 空白译文页被替换为原文或反之 | 存在 `target==""` 的已完成段落时导出 | `test_bilingual.py`、`test_export_guards.py`（未运行） | 构造 None/空串/空白三态导出各格式（Q-06） | B5 |
| R-13 | Precision 多调用恢复/发布边界复杂 | `pipeline/translate/precision.py:prepared_publication` 64-76、`mark_published` 79-84、`recover_publications` 86-143；`translation.py:save_precision_batch` 511-547 | VERIFIED 代码 | 恢复窗口状态不一致或重复付费调用 | 草稿/综合/保存/publication 各阶段间崩溃 | `test_precision_pipeline.py` 等（未运行） | 各阶段故障注入 + 恢复矩阵 | B3/B7 |
| R-14 | 共享 LLM 客户端/取消监控在 Desktop 子进程模式下的边界 | `execution/runner.py:execute` 154（`preclaimed` 时不启动 monitor 线程）；`execution/process.py:wait_for_pause` 45-59；`desktop/workflow_child.py:workflow_supervisor` 105-149 | VERIFIED 代码 | 依赖 supervisor 轮询 + kill；子进程内预算取消依赖自身 timeout | 子进程模式下暂停/截止时间 | `test_local_runtime.py`、`test_local_workflows.py`（未运行） | 注入慢写者 + pause/stop 时序，验证锁释放与回执优先 | B3 |
| R-15 | 账单之外的 provider 调用（连通性探活不记账） | `llm/connectivity.py:_probe_all` 146-247（Stage 3 复核）；`llm/router.py:probe_profiles` 100-111 | VERIFIED 机制 | 探活产生真实计费/配额但账本不计 | 设置页/模型检查/自动探活 | `test_llm_connectivity.py`（未运行） | 确认探活触发频率与供应商计费语义（UNKNOWN） | 观察项 |
| R-16 | 失败请求/无 usage 响应不入账导致账本低估 | `llm/router.py:record` 218-233；`llm/usage.py:UsageTracker.record`（`calls += 1` 仅当 sample 非 None，Stage 3 复核） | VERIFIED 代码 / INFERRED 频率 | 实际花费高于账本 | provider 不返回 usage、超时、安全拦截但已计费 | `test_usage.py`（未运行；Stage 3 提到 `test_none_usage_silently_skipped`） | 用真实风格 fake fixture 检查缺失 usage 路径；收集真实日志需授权（Q-16） | B1 |
| R-17 | File 普通 `save_chapter`/`save_manifest` 依赖 rename 持久性（无目录 fsync） | `storage/run_store.py:_write_json`/`write_text_atomic`；只有发布日志/工作区显式 `sync_directory`（`storage/chapter_publication.py:169-177`） | VERIFIED 代码 / INFERRED 掉电窗口 | POSIX 掉电后最近写入可能丢失；Windows 行为不同 | 断电/系统崩溃恰好落在 rename 后目录元数据未落盘 | 无专门测试 | 故障注入/文件系统语义评审 | B2 |
| R-18 | 失败/异常信息经事件落盘可能含 provider 文本（脱敏不一致） | `execution/runner.py:publish_outcome` 227-234,296；`pipeline/review/review_workflow.py` 442 附近（Stage 3） | VERIFIED 代码 / INFERRED 内容 | 错误文本泄漏到事件/日志（若含敏感数据） | provider 返回异常文本进入 `str(error)` | `test_llm_safe_errors.py` 等（未运行） | 注入含敏感片段的错误，检查事件/诊断/日志字段 | B1 |
| R-19 | 前端 `chapterIssues` 不在统一失效映射，页面轮询分散 | `packages/ui/src/lib/ws.ts:changedSnapshots` 40-52；`packages/ui/src/lib/projectQuery.ts:snapshotKeys` 6-11 | VERIFIED 代码 / INFERRED UI 陈旧 | 项目完成/恢复后问题列表可能短暂陈旧；轮询请求峰值 | 任务完成或从暂停恢复 | E2E spec 存在（未运行；Q-13） | Mock E2E 断言失效与重取；真实 API 录制对比 | B6 |
| R-20 | 长任务可观测性不足（心跳/队列深度/健康端点） | `workers/recovery.py`、`execution/runner.py`、`routers/health.py`、`metrics.py`（Stage 3 复核） | VERIFIED 缺口 | 卡住/恢复被跳过难以定位；探针无法摘除病态实例 | worker 死、DB 故障、锁竞争 | 无专门测试 | 增加指标/心跳后的故障演练（需先设计） | B0/B3 |

## 6. 最值得先修复的五个问题

1. **R-01 术语抽取静默失败仍写检查点（TD-02）**：影响翻译上下文与术语一致性，改动面小、可离线复现（Q-02），且与“检查点必须可安全跳过”的不变量直接冲突。建议先写失败回归再修。
2. **R-02 用量账本共享 tracker 与崩溃窗口（TD-03）**：直接涉及计费可信度与预算停止逻辑；先用共享 tracker 单测和异常注入把语义钉死，再决定是否改为持久化账本版本/请求级幂等键。
3. **R-03 `run_steps` 锁间隙与整章回写覆盖（TD-10）**：数据覆盖是最高等级的数据安全风险；优先枚举所有写路径并补并发测试，再决定“单锁贯穿”或“显式 revision/CAS 写入”。
4. **R-05 导出取消/失败清理（TD-14）**：资源泄漏与 worker 槽位长期占用在真实用户取消/大书导出时即可触发；补取消契约、清理路径与测试，收益直接。
5. **R-06 Desktop workflow 并发上限（TD-13）**：本地多项目并跑是 Desktop 主场景，结合每连接 `quick_check` 与原生互斥，资源放大风险最高；先测基线再加每存储/全局准入与关停期限。

> 若维护者更看重审校正确性，可将 R-07（Review 恢复）替换 R-15/R-16；R-15/R-16 更偏账本准确性而非数据丢失。

## 7. 测试与验证缺口（静态核对，未运行）

| 缺口 | 证据 | 建议验证 |
| --- | --- | --- |
| 术语抽取失败→检查点 | 现有测试未发现直接断言（Stage 3） | FakeClient + 最小批次；覆盖 429/空/坏 JSON/安全拦截 |
| 共享 `UsageTracker` 两活 coordinator | `test_runtime_usage.py` 存在但未覆盖共享（Stage 3） | 交错 flush + 各异常注入 |
| 真实 PG/Redis 恢复与锁竞争 | `apps/api/tests/conftest.py` 无环境变量时跳过（Stage 3） | 隔离 PG/Redis 环境运行集成用例 |
| File/SQLite/PG 三端契约矩阵 | 后端实现分散 | 同一用例矩阵（嵌套失败、锁重入、时间戳排序） |
| 导出取消/失败清理/慢渲染 | 无专门用例 | 注入慢渲染/抛错，断言槽位与目录 |
| Desktop 无限并发/关停期限 | `test_local_runtime.py` 有覆盖但无并发上限用例 | 临时数据根 N 项目并跑测资源/关停 |
| `run_steps` 与并发写者 | 无跨写者用例 | 双写者并发集成测试 |
| Review 多目录恢复组合 | 仅部分单测（Stage 3） | 组合矩阵 + 投影结果断言 |
| 真实模型 usage/推理/截断 | 全部 `UNKNOWN`（Q-15/Q-16） | 先只读 SDK/协议文档；真实调用需单独授权与预算 |

## 8. 事实 / 推断 / 未知

- **VERIFIED**：§2 表与 §3 的顺序/锁/检查点事实均来自基线源码复核（路径、符号与近似行已给出）；`_openai_compatible.py` 的 usage 记录先于 finish_reason/空内容检查（250-274），Gemini 同样先记账后校验（`gemini.py:287-316`）；`PrecisionRecords.record` 先写 `started` 再调用（`precision_records.py:53-151`）；`RoutedLLMClient._complete` 的 fallback 条件与安全错误投影（`router.py:270-291`）。
- **INFERRED**：各风险的运行时可达性、用户可见后果、恢复延迟、资源放大幅度与数据陈旧持续时间；未运行任何故障注入/基准。
- **UNKNOWN**：真实 PG/Redis 锁竞争与恢复时序、真实模型 usage/推理 token/截断/JSON 分布、真实打包 Desktop/WebView 行为、导出 writer 对空 target 的端到端行为、Rust 原生细节（本轮未逐行复审，沿用 Stage 3 证据）。

## 9. 关联文档

- 请求级： [REQUEST_RESPONSE_LIFECYCLE_AUDIT](REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)
- 数据库/锁： [DATABASE_BLOCKING_AND_ACCESS_AUDIT](../database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)
- 调度重构： [TASK_SCHEDULING_REDESIGN](../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md)
- Provider 重构： [PROVIDER_LAYER_REDESIGN](../../planning/refactoring/PROVIDER_LAYER_REDESIGN.md)
- 翻译核心改写可行性： [TRANSLATION_REWRITE_FEASIBILITY](../../planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md)
- 目标架构与 ADR： [TARGET_ARCHITECTURE](../../knowledge/architecture/TARGET_ARCHITECTURE.md)、[ARCHITECTURE_DECISION_RECORDS](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)
- 批次/风险/测试： [REFACTORING_BATCHES](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)、[RISK_AND_ROLLBACK_PLAN](../../planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)、[TESTING_AND_BENCHMARK_STRATEGY](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)
- 开放问题： [OPEN_QUESTIONS_AND_EXPERIMENTS](../../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md)
