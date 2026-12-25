# 数据库阻塞与访问模式审计（Database Blocking and Access Audit）

> 状态：Stage 4 数据库审计（静态源码调查；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有重构/架构选项均为 `PROPOSED`（未获批准）

## 1. 范围与方法

- 范围：三种存储后端（File/CLI、SQLite/Desktop 项目库 + 目录库、PostgreSQL/Web）、Redis（Arq 队列、进度/统计/发布订阅、计数器）及其与调度/执行的交互：`packages/core/wenyi_core/storage/`、`glossary/store.py`、`pipeline/run/runtime_usage.py`、`apps/api/wenyi_api/{storage_pg.py,adapters.py,dal.py,export_retention.py,db/,workers/}`、`packages/backend/wenyi_backend/execution/`、`apps/desktop/backend/wenyi_desktop/{local_backend.py,local_runtime.py,workflow_child.py}`。
- 方法：只读复核 DDL/锁/事务边界与调用点；**未连接任何真实 PostgreSQL/Redis**，未运行基准、`EXPLAIN`、`pg_stat` 或 SQLite 计时；所有性能判断是“疑似机制”，必须以隔离环境的基准回答，本文不给出任何实测数字（统一写“待基准测试”）。
- 背景知识：[DATA_MODEL](../../knowledge/data-model/DATA_MODEL.md)、[DATA_FLOW](../../knowledge/data-model/DATA_FLOW.md)、[STATE_MACHINE](../../knowledge/data-model/STATE_MACHINE.md)、[ER_DIAGRAM](../../knowledge/data-model/ER_DIAGRAM.md)、[TASK_SCHEDULING](../../knowledge/components/TASK_SCHEDULING.md)、[PERFORMANCE_REVIEW](../performance/PERFORMANCE_REVIEW.md)、[STABILITY_REVIEW](../STABILITY_REVIEW.md)。

## 2. 存储职责矩阵（VERIFIED）

| 后端/组件 | 承载数据 | 权威性 | 代码入口 |
| --- | --- | --- | --- |
| File（`state/` 或 run 目录） | `manifest.json`、`chapters/ch*.json`、`events.jsonl`、`usage.json`/`usage-pending.json`、`glossary.db`（SQLite）、`reviews/**`、`precision/**`、`workspaces/**`、`language-policies/**`、`parsed_document.json` 等 | CLI 权威；Desktop/Web 仍把解析缓存/导出等落在 `DATA_DIR` | `packages/core/wenyi_core/storage/run_store.py`、`file.py`、`locks.py`、`chapter_publication.py` |
| SQLite 项目库 `state.sqlite3` | `artifacts`（全部 JSON 产物，含章节/审阅/精度/工作区/语言策略）、`artifact_records`（追加事件）、`segment_revisions`、`chapter_statistics`、`glossary`、`term_conflicts`、reader index 表 | Desktop 每项目唯一权威状态 | `packages/core/wenyi_core/storage/sqlite.py`、`glossary/store.py`、`sqlite_reader_index.py` |
| SQLite 目录库 `catalog.sqlite3` | `projects`/`jobs`/`exports`/`application_settings`/`configuration_backups`/`progress`（JSON document 列 + 表达式/部分索引）、`desktop_credentials` | Desktop 跨项目权威（任务、导出、设置） | `apps/desktop/backend/wenyi_desktop/local_backend.py:87-151`、`catalog.py` |
| PostgreSQL | 项目/章节/段落/修订/术语/冲突/产物/事件/导出/任务/设置/备份/模板（`apps/api/wenyi_api/db/schema.sql`） | Web 权威；`DATA_DIR` 只存源文件、解析缓存、导出产物 | `apps/api/wenyi_api/storage_pg.py`、`dal.py`、`adapters.py`、`db/schema.sql`、`db/migrations.py` |
| Redis | Arq 队列（`wenyi:workflows`/`wenyi:exports`）、进度键（TTL 7 天）、实时统计（TTL 10s）、发布订阅 `project:{pid}`、跨进程计数器（`RedisCounters`） | 非权威：观测/传输/队列；DB 为准 | `apps/api/wenyi_api/queue.py`、`workers/__init__.py`、`telemetry.py`、`emitters.py`、`metrics.py` |

> `Git`/配置文档：项目 `config`/`strategy` 存在各自 DB 中；全局设置存在 `application_settings`（PG/目录库/文件设置）。设置重建产生 `configuration_backups`，无自动保留上限（`DATA_MODEL.md` 复核）。

## 3. 锁与事务清单（VERIFIED 机制）

| 锁/事务 | 位置 | 机制与语义 | 是否跨 LLM/长操作 | 关键事实 |
| --- | --- | --- | --- | --- |
| File `.run.lock` | `packages/core/wenyi_core/storage/locks.py:27`、`run_store.py:RunStore.lock` 206-214 | OS `flock`(POSIX)/字节范围锁(Windows)，非阻塞轮询每 50ms 或超时；`StorageBusyError` | 是：整个 `Orchestrator.run`/`run_review` | 同线程重入抛 `LockReentryError`（`locks.py:54-62`）；等待 ≥5s 打印持有者记录（pid/host/since） |
| File `.state.lock` | `run_store.py:RunStore.state_lock/_state_lock` 216-245 | 线程本地深度可重入；**无事务/回滚** | 否（应为短临界区） | 嵌套失败外层已写 JSON 不回滚 |
| File `.events.lock`/`.assemble.lock`/`.timing.lock`/`.export-history.lock` | `locks.py:29-32`；`run_store.py`、`editing/`、Desktop `local_backend.py` | 专用 OS 文件锁 | assemble 跨导出渲染；其余短 | 锁名即磁盘格式（`locks.py:24-26`） |
| File `ChapterPublication` 重做日志 | `storage/chapter_publication.py:47-83,133-177` | 同一状态锁内先原子写 `.chapter-publication.json`（含 before/after 摘要，`sync_directory`），再写章节与 manifest，最后删日志 | 否 | `read` 校验磁盘为 before/after，否则拒绝覆盖外部修改；普通 `save_chapter` 不走此日志（`run_store.py:579-596`） |
| File `usage-pending.json` | `run_store.py:prepare_usage_commit/recover_usage` 722-768 | 先写 pending（记录每目标 before identity + 目标值），再逐文件原子写并删日志 | 跨越一次锁释放（见 §4.4） | 恢复要求当前值 ∈ {before, planned}，否则 `ValueError` |
| SQLite 项目 `state_lock` | `storage/sqlite.py:377-399` | 每实例 `RLock` + 单线程本地连接；`BEGIN IMMEDIATE`（深度 0）或 `SAVEPOINT state_n`（嵌套）；失败 `ROLLBACK TO`/`RELEASE` | 否（短事务） | `PRAGMA journal_mode=WAL`、`synchronous=FULL`、`busy_timeout=5000`、`foreign_keys=ON`（`sqlite.py:184-195`） |
| SQLite 读连接 | `sqlite.py` 读线程本地连接（Stage 3 复核） | WAL 快照读 | 否 | 读不阻塞写、写不阻塞读；写-写串行 |
| SQLite OS 锁（`.run.lock`/`.export.lock`/`.export-history.lock`/`.assemble.lock`/`.schema.lock`） | `sqlite.py:466` 附近、`locks.py` | 复用 `FileLockHandle`；`schema.lock` 串行首次打开/升级 | run/export/assemble 跨长操作 | 每实例新连接先 `PRAGMA quick_check`（`sqlite.py:174-188,276-316`） |
| SQLite catalog 事务 | `local_backend.py:transaction`（Stage 3 复核） | 每次新建连接（timeout 5s、`foreign_keys=ON`），写 `BEGIN IMMEDIATE`+WAL、读 `BEGIN` + `query_only`、`busy_timeout=5000`；锁忙 → 409 “Local workspace is busy” | 否（代码明确慢操作在事务外） | 项目解析/修改/导出发布等用短事务；部分读守卫实际取写锁（`settings.py`/`credentials.py`，Stage 3） |
| PG 项目 session advisory 锁 | `apps/api/wenyi_api/storage_pg.py:_session_lock` 98-130 | **专用 psycopg 连接**（非池）上 `pg_advisory_lock(key)`（阻塞）或 `pg_try_advisory_lock`（`ProjectBusyError`）；`commit()` 结束事务后持锁；释放 `rollback()`+`pg_advisory_unlock`+`commit()` | 是：`runner.execute` 的 `storage.lock()` 贯穿整个 workflow（`execution/runner.py:191-247`） | 同实例同线程 `_local.lock_depths` 短路重入；**跨实例重入会自阻塞**；连接断开数据库自动释放 |
| PG `state_lock` | `storage_pg.py:state_lock` 144-160 | 池连接上 `pg_advisory_xact_lock(key)` + `conn.transaction()`；嵌套用同一 `state_conn.transaction()`（savepoint） | 否 | 事务结束自动释放；连接池默认 `min_size=1,max_size=16`（`apps/api/wenyi_api/db/pool.py:18-31`，`WENYI_DB_POOL_MAX_SIZE` 可调） |
| PG export/assemble 锁 | `storage_pg.py:135-142` | 同 `_session_lock` 作用域 `export:{id}` / `assemble`；每 export 一把，与项目写锁正交 | 导出渲染期间持 export 锁；assemble 锁只包写入 | 导出可与翻译并行（不取项目 write 锁） |
| PG export-history 锁 | `apps/api/wenyi_api/export_retention.py:16-59` | 事务级 `pg_advisory_xact_lock` 或 `pg_advisory_xact_lock_shared`（键由 `hashtextextended('wenyi:export-history:<pid>',0)` 生成）；长清理/打开用池连接的 session 锁（非阻塞失败 `BlockingIOError`，解锁异常关闭连接） | 打开下载/清理期间 | publish/delete/admit_export/remove_project 都参与该锁 |
| PG schema / settings 锁 | `db/migrations.py` + `db/pool.py`；`apps/api/wenyi_api/global_settings.py` | 事务级 `pg_advisory_xact_lock('wenyi:schema')`；`wenyi:settings` 共享/排他 + `FOR UPDATE` 行锁 | 启动迁移/重建；保存设置 | 启动时每个 API/worker 进程都会执行迁移与设置重建 |
| PG job/项目行锁 | `dal.py:request_pause` 131-151、`finish_workflow` 280-307、`set_job_status` 259 起 | `SELECT ... FOR UPDATE` 锁项目行再锁最新 job / CAS 状态 | 否 | 防止旧投递覆盖终态（`finish_workflow` 复查最新 job） |
| Rust 原生 `ADMISSION` | `packages/core/rust/src/epub/workers.rs:9-37`（Stage 3 复核） | 进程级 `Mutex`，串行化 EPUB/DOCX/PDF/编辑原生调用 | 调用期间（解析/导出） | 与数据库锁正交；放大多 workflow 的等待 |
| Desktop 运行期锁 | `local_runtime.py:48-70`（`.desktop.lock`）、`ownership.py`（profile/lease）、`updates.py:UpdateGuard` | OS 文件锁 + 应用层准入闸门（`closed`/`inflight`/`runtime.idle`） | `.desktop.lock` 贯穿整个 sidecar 生命周期；UpdateGuard 只在更新 prepare 期间 | 更新时先关闸再备份/停引擎 |

## 4. 关键访问路径与阻塞分析

### 4.1 翻译批次（主路径）

- `TranslationService.translate_chapter` 在 `store.lock()`（runner/Orchestrator 外层已持有）内工作；每批读取章节（`load_chapter` 在 `state_lock` 内）→ 规划（可能读前文章节、术语全表）→ LLM 调用（**不持 state_lock，但整个调用期间仍持有书级长锁**，SQLite/PG 还可能持有 `.run.lock`/session advisory lock）→ `save_chapter`（整章写入；File 原子替换 JSON；SQLite/PG 事务内 merge 段落）→ 对齐 → 术语抽取 LLM 调用 → 笔记 → `usage.flush`。`VERIFIED`（`pipeline/translate/translation.py:243-316,367-402,432-460`；`execution/runner.py:191`）。
- 结论：**长锁覆盖 LLM 等待是设计选择**（保证一个书/项目只有一个写者），并非“长 DB 事务”：PG 在 session advisory 锁上执行 `commit()` 结束事务（`storage_pg.py:120`），SQLite `state_lock` 每次短事务提交；File 仅 OS 锁。`VERIFIED` 代码。需要测的是**锁等待对用户交互（暂停/删除/编辑/导出）与 worker 槽位的影响**，而不是“事务持有 CPU”。
- `save_chapter` 在 SQLite/PG 是整章重写（SQLite 序列化整章 JSON 写 `artifacts`；PG `save_chapters` 合并 `segments`、写修订并更新 `chapters`/`manifest_entry`，`storage_pg.py:390-496`），批次越频繁写放大越高；实际时延待基准测试（Q-DB-05）。

### 4.2 初始化/prepare

- `prepare` 在 `store.lock()` 内依次 `begin_initialization`、解析（可能外部 MinerU 秒到分钟级）、语言检测（可能 LLM）、`stage_document`、摘要/分析（多次 LLM）、`save_manifest`、`finish_initialization`（`pipeline/prepare/preparation.py:83-124,153-240`）。整个外部等待期间持书级锁；PG `begin_initialization`（`storage_pg.py:174-215`）先清 `initialized` 和派生数据再逐步写入，manifest 最后置真。
- `parsed_document.json` 按 `source_sha256 + ingest_config` 缓存命中可跳过解析，但仍需持锁流程。`VERIFIED`。
- 风险点：解析/分析中途崩溃留下 `initialized=false` 的已写入数据；再次 prepare 会重入 `begin_initialization` 走同源保留路径（PG/SQLite/File 保留集合不一致，`COUPLING_ANALYSIS.md` 有记录；本轮未复验全部表）。`INFERRED`。

### 4.3 用量账本两阶段（SQLite/PG/File）

- `UsageCoordinator.flush`（`runtime_usage.py:46-81`）：锁 1 内 `recover_usage` → 读 ledger → `prepare_usage_commit`（PG 在 `state_lock` 内写 `usage-pending.json` 产物，`storage_pg.py:692-704`；SQLite 类似，`sqlite.py:1156-1193` 附近；File 原子写文件 722-733）→ 释放锁 → 更新 checkpoint → 锁 2 内 `recover_usage` 发布绝对值并删 pending、写 `usage_summary` 事件。
- 这使**每个批次至少 2 个状态事务 + 多次产物读**；在 SQLite 每个事务 `synchronous=FULL`（提交时 WAL fsync），在 PG 每次 `load_usage`/`read_artifact` 走池连接。开销待基准测试（Q-DB-06）。
- 恢复安全：pending 中 `before` identity 校验失败会抛 `ValueError("Usage ledger changed outside its pending commit")`（`storage_pg.py:719-720`、`run_store.py:763-764`），这是保护也是“人工介入”点。`VERIFIED`（代码事实，Stage 3 已记）。

### 4.4 导出与导出历史

- 导出 admission：Web 在 `project_write` 之外，用 `export_history_lock` 事务锁查重（同格式/选项/快照/配置/源相同且 `queued` 的 export 复用）并 `admit_export`（`apps/api/wenyi_api/adapters.py:220-248`）；Desktop `admit_export` 每次都新建（无 queued 查重，`local_backend.py:978`）。`VERIFIED`。
- 渲染：`execute` 先取 `export_lock(export_id)`，claim 后调 `render_export`（内部取 `assemble_lock`、写私有目录）；**不持项目写锁**，所以导出可与翻译并行，读取的是 `create_export_snapshot`（PG 用 `REPEATABLE READ READ ONLY`，`storage_pg.py:567-585`）的一致快照。`VERIFIED`。
- 发布：PG `publish_export` 在 export-history 事务锁内更新 job/export，并把超出 5 条的旧 done 导出标 `deleting`（`export_retention.py:62-106`），提交后删除文件；删除失败留下的 `deleting` 行由恢复循环每 30s 重试（`recover_export_cleanup`，109 起）。`VERIFIED`。
- Desktop：`.export-history.lock` 包住目录库事务 +轮转，文件删除在租约保护下进行（`local_backend.py:1311-1363`、`1377-1388`）。`VERIFIED`。
- 风险：`open_export`/下载也参与 export-history 锁；频繁下载与发布/清理竞争同一项目级锁（`INFERRED`，待测）。失败/取消渲染留下的私有目录无清理（TD-14，见可靠性审计）。

### 4.5 Desktop 列表/读取与 `quick_check`

- `LocalBackend.storage_for` 每次构造新的 `SqliteStorage`（`local_backend.py:357` 起），而 `SqliteStorage._open_connection` 对**每个新连接**先 `PRAGMA quick_check`（`sqlite.py:188,276-316`）。项目列表/详情/章节窗口/导出渲染/恢复中的 `_interrupt` 等都可能触发新实例与新连接。`VERIFIED`。
- **影响（INFERRED）**：`quick_check` 是整库 B-tree 检查，耗时随 DB 大小增长；列表 N 个项目可能做 O(N) 次检查；并发 workflow 各子进程各自打开连接再放大；Desktop 无全局并发上限（`local_runtime.py:242-272`）。具体次数/耗时必须基准（Q-DB-03、Q-DB-04），当前不能给出任何数值。
- 读路径的 `reader_chapters`/`reader_segments` 是懒建投影（`sqlite_reader_index.py`）；新库/迁移会重建 `chapter_statistics`。

### 4.6 Web API 事件循环、连接池与作业受理

- `job_service.start_job`（`packages/backend/wenyi_backend/job_service.py:33-81`）是 `async def`，但内部同步调用 `project_write`（拿项目写锁/重读项目）、`jobs.active_run_id`、`jobs.admit_job`，并在 `with project_write(...)` 内 `await enqueue(...)`（71）；即**持项目写锁跨越 Redis/Arq 入队等待**。`VERIFIED`。
- 连接池默认 16（`db/pool.py:18-31`）；同步路由运行在 Starlette 线程池、异步路由直接在事件循环线程调用同步 psycopg，阻塞事件循环（`INFERRED`；Stage 3 已记）。`PoolTimeout` 在 HTTP 侧映射 503 + `Retry-After:5`，但 worker 侧无该映射（`runner`/background 抛 `PoolTimeout` 直接失败）（Stage 3 复核）。
- 启动风暴：每个 API/worker 进程启动都跑 `run_migrations`（`wenyi:schema` 事务锁）与 `rebuild_saved_settings`（`wenyi:settings` 排他/共享锁 + 行锁 + 可能写 `configuration_backups`），多副本同时启动会串行等待。`VERIFIED`（代码结构）；真实等待待测（Q-DB-09）。
- 恢复循环查询：`recovery.py:29-37` 用 `updated_at < now() - interval '2 minutes'` 和状态过滤，依赖部分/复合索引 `idx_jobs_status_updated(status, updated_at)`（`schema.sql` 索引；`schema_migrations` v3 加 active/workflow/export partial indexes）。恢复候选量小，不是主要热点（`INFERRED`）。

### 4.7 Redis 的角色与边界

- `queue.py:13-21` 进程级 `_pools: dict[str, ArqRedis]` 缓存，不显式关闭、不区分事件循环；注释说明为省 TCP 握手而保留。`VERIFIED`。
- 进度发布（`RedisEmitter`）失败被记录并吞掉，不阻塞业务；实时统计有 10s TTL 并在读取时校验 run 身份（Stage 3）。`VERIFIED`（Stage 3 复核）。
- 队列去重依赖 Arq `_job_id=run_id`；worker `max_jobs=1`（workflow）/`2`（export），`max_tries=1`（`workers/__init__.py:82-105`），不自动重试任务，失败靠恢复循环置 interrupted/paused。`VERIFIED`。

## 5. 锁顺序、重入与跨层约束

**已观察到的获取顺序（VERIFIED 调用点；无环为静态推断）**：

1. Web workflow：`storage.lock()`（PG session `write`）→ `state_lock`（xact `state`）→ 行级 `FOR UPDATE`。
2. Web 删除：`project_write`（`write`，非阻塞）→ `export_history_session_lock` → 查活动 job/export → 删文件 → 删行（`adapters.py:97-130`）。
3. Web 导出：`export_lock(export_id)` → `claim_export`（临时 history 锁）→ `render_export`（`assemble_lock`）→ `publish_export`（history 锁；之后 session 锁删旧文件）。
4. 暂停：`request_pause` 先锁项目行再锁最新 job 行；`finish_workflow` 锁项目行后 CAS job 并复查最新（`dal.py:131-151,280-307`）。
5. Desktop：`.run.lock`（项目）→ SQLite `state_lock`；删除 `project_write` → `.export-history.lock` → catalog 事务；导出 worker 不反向取项目写锁。
6. 启动：`schema` 事务锁 / `settings` 排他锁 → 行锁；无业务锁嵌套。

**重入与异常风险（VERIFIED 代码）**：

- PG session 锁只在同一 `PostgresStorage` 实例的 `threading.local` 深度表短路；同线程用另一个实例对同一 `(scope,pid)` 再取锁会在 `pg_advisory_lock` 上无限阻塞（`storage_pg.py:99-120`），且阻塞等待不可被取消/暂停打断。当前未找到生产可达嵌套路径（Stage 3 扫描结论，`INFERRED`）。见 Stage 3 Q-04。
- File 锁显式拒绝同线程重入（`LockReentryError`），但 `_HELD_LOCKS` 是无锁进程级 dict，依赖 GIL（`locks.py:65-82`）；free-threaded Python 下不安全（条件性）。
- File `state_lock` 嵌套无回滚，SQLite/PG 有 savepoint（`run_store.py:226-245`、`sqlite.py:377-399`、`storage_pg.py:144-160`）——同一领域代码在 File 上可能部分写入。
- Desktop 目录库写事务与慢操作：代码把文件/vault I/O 放到事务外（Stage 3），但 `settings.guard`/凭据读守卫实际取写锁（`exclusive` 被忽略，Stage 3），会偶发 409 busy（`INFERRED`）。
- Rust `ADMISSION` 与 Python run lock 两层串行：同进程多 workflow 不会并行原生解析/导出，反而增加等待（`INFERRED`，TD-18）。

## 6. 迁移、备份、清理与完整性

| 主题 | 现状（VERIFIED 代码） | 残余风险/说明 |
| --- | --- | --- |
| PG 迁移 | `db/migrations.py:39-58`：v1=基线 `schema.sql`，v2=`DROP COLUMN chapters.review_status`，v3=jobs 三个 partial index；启动时 `pg_advisory_xact_lock('wenyi:schema')` 内按序执行；`run_migrations` 拒绝 `max(known) > LATEST_VERSION`（84-93），不校验中间缺号 | 无 down migration；新旧应用滚动升级期间依赖 advisory 锁；手改 `schema_migrations` 可跳过 baseline（UNKNOWN 实际发生） |
| Desktop catalog schema | `PRAGMA application_id=0x57594454`、`user_version=2`；`catalog.require_current` 拒绝旧版本，不迁移（Stage 3） | 目录库升级只随应用版本整体前进；`executescript` 初始化非严格事务（INFERRED，IF NOT EXISTS 可自愈） |
| SQLite 项目库 schema | `user_version=3`；`_open_connection` 在 `.schema.lock` 下创建/升级：v<2 清空并重建 `chapter_statistics` 与 reader index（`sqlite.py:239-270`） | 旧库升级前有 `quick_check`；降级由 `_check_schema_version` 拒绝（须确认，见 `sqlite.py:318` 起） |
| 配置重建备份 | PG：`configuration_backups` 在 settings 排他锁 + 行锁下先备份再更新；Desktop：同一 catalog 事务 | 备份行无自动清理；启动时每次可能新增 |
| 导出保留 | 保留 5 条（`EXPORT_LIMIT`）；轮转在发布事务中标 `deleting`，提交后删文件；失败清理由恢复循环重试 | 失败/取消渲染的私有目录不进入保留清单、无人清理（TD-14）；成功清理后可能留空 `<export_id>/` 目录 |
| 删除项目 | Web：先 `shutil.rmtree(directory)` 再 `dal.delete_project`（`adapters.py:97-130`），无墓碑/隔离重命名；Desktop：`.deleting` 哨兵 → 行 `deleting=true` → 删目录 → 删行（`local_backend.py:773-888`） | Web 部分删除后项目仍在且 `initialized=true`（TD-04）；旧 `source-*` 永不删除；孤儿 `<DATA_DIR>/<pid>` 无扫描 |
| 失败/旧数据产物 | `reviews/**` 旧目录、`workspace-publications/**` 全量历史、失败导出目录、旧 BabelDOC 安装均无 TTL/GC | 存储长期增长（TD-18/TD-19 关联） |
| 历史/修订 | PG `segment_revisions` 按 `(project_id,chapter_seq,seg_seq,id DESC)` 索引；SQLite `load_segment_history` 按 `ORDER BY created_at DESC, id DESC`，`created_at` 为本地时区 offset ISO 文本（`sqlite.py:887-950`） | SQLite 跨时区/DST 文本排序可能错序（TD-15/16）；File 无同功能历史（产品差异） |
| 完整性 | SQLite 每新连接 `PRAGMA quick_check`；PG 无应用层完整性巡检；共享 `GlossaryStore` 使用 `BEGIN IMMEDIATE` 写（`glossary/store.py:338-401`）；只读快照读取 WAL 副本（`load_terms_readonly`，Stage 3） | `quick_check` 只做 B-tree 检查，不修复；损坏时提示保留整个项目目录（`sqlite.py:309-316`） |

## 7. 数据库与调度关系图

```mermaid
flowchart LR
    subgraph Hosts["宿主进程"]
        CLI["CLI 进程"]
        API["Web API 进程"]
        WW["Arq workflow worker<br/>max_jobs=1"]
        WE["Arq export worker<br/>max_jobs=2"]
        DESK["Desktop sidecar<br/>LocalRuntime"]
    end
    subgraph Locks["锁/事务（按后端）"]
        FL["File OS 锁<br/>.run/.state/.assemble/.export-history"]
        SL["SQLite RLock + BEGIN IMMEDIATE/SAVEPOINT<br/>.run/.export/.assemble/schema 文件锁"]
        PGL["PG session advisory(write/export/assemble)<br/>xact advisory(state)+savepoint<br/>行锁 FOR UPDATE"]
        CAT["catalog BEGIN IMMEDIATE (单写者)"]
        RG["Redis: Arq 队列/进度/计数<br/>(无业务锁)"]
    end
    subgraph Stores["持久化"]
        FILES["manifest/chapters/events/usage/glossary.db"]
        SQLITE["state.sqlite3 (每项目)"]
        CATDB["catalog.sqlite3"]
        PGDB["PostgreSQL 表"]
        REDIS[("Redis")]
    end

    CLI --> FL --> FILES
    CLI --> SL
    DESK --> CAT --> CATDB
    DESK --> SL --> SQLITE
    DESK --> FL
    API --> PGL --> PGDB
    API --> RG --> REDIS
    WW --> RG
    WE --> RG
    WW --> PGL
    WE --> PGL
    WW -->|"runner.execute 持 write 锁贯穿 LLM"| PGL
    DESK -->|"每个 workflow 单独 task；无全局上限"| SL
    DESK -. "恢复: 非阻塞锁判定活写者" .-> SL
    WW -. "恢复: 非阻塞 session 锁 + updated_at>2min" .-> PGL
    WE -. "恢复: export 锁 + history 锁" .-> PGL
```

> 实线=直接使用；虚线=恢复路径。关系与对象来自基线源码（§3 表），真实竞争强度/等待时间为 `UNKNOWN`。

## 8. 优先嫌疑清单（Q-DB-xx；均需基准测试，未测量）

| ID | 嫌疑 | 证据（相对路径·符号·约行） | 置信 | 影响方向 | 测量计划（隔离环境） |
| --- | --- | --- | --- | --- | --- |
| Q-DB-01 | SQLite 每连接 `PRAGMA quick_check` 随库增大线性变慢；列表/详情/导出/恢复反复触发 | `storage/sqlite.py:_open_connection` 174-188、`_check_database_integrity` 276-316；`local_backend.py:storage_for` 357 起 | VERIFIED 机制 / 性能待测 | Desktop 列表/打开/恢复延迟、并发写出更多连接 | 合成 10/100 个不同大小 `state.sqlite3`（小/中/大章节），计数 `storage_for` 调用次数与每次打开耗时、I/O；对比缓存连接/轻量检查策略；映射 Stage 3 Q-08 |
| Q-DB-02 | Desktop workflow 无并发上限 × 每子进程 SQLite 连接/池 → 资源与写锁竞争放大 | `local_runtime.py:242-272,554-571`；`workflow_child.py:56-91` | VERIFIED 代码 / 影响待测 | 进程/内存/句柄/写锁等待 | 临时数据根同时启动 N=1/2/4/8 项目翻译（FakeClient 延迟固定），采集 RSS、线程/进程数、SQLite `busy` 次数、关停时长；映射 Q-10 扩展 |
| Q-DB-03 | PG 14/16 连接池对 FastAPI 线程池/多异步调用偏小；同步 DB 调用阻塞事件循环 | `db/pool.py:18-31`；`job_service.py:48-81`；`routers/export.py`、`routers/projects.py`（Stage 3 行号） | VERIFIED 代码 / 影响待测 | 高并发下 503 与尾延迟 | 隔离 PG/Redis 压测 1..64 并发创建/启动/查询；采集 pool `getconn` 等待、PoolTimeout 数、事件循环 lag 探针 |
| Q-DB-04 | `start_job` 持 `project_write` 跨 `await enqueue`（Redis 慢/超时时拉长项目写拒绝窗口） | `packages/backend/wenyi_backend/job_service.py:48-73`；`project_service.py:project_write` 39-53 | VERIFIED 代码 / 影响待测 | 同项目其他写请求 409 变多、请求变慢 | 注入 Redis 延迟/断连，测入队耗时与 `project_write` 持有时长分布 |
| Q-DB-05 | 整章 JSON 写放大（SQLite `artifacts` 序列化整章/ PG `save_chapters` 合并 + 修订/ manifest 更新）随章节规模与批次数量增长 | `translation.py:_save_batch` 441-444；`sqlite.py:save_chapter(s)` 609-769 附近；`storage_pg.py:save_chapters` 390-496 | VERIFIED 机制 / 耗时待测 | 每批提交延迟、WAL 增长 | 合成 500/2000/5000 段章节，测量单次 `save_chapter` 的 CPU/墙钟/WAL 增量与 `synchronous=FULL fsync` 次数 |
| Q-DB-06 | 每批至少 2 次 `state_lock` 事务 + 多次产物读的用量两阶段提交开销 | `runtime_usage.py:46-81`；`storage_pg.py:692-722`；`run_store.py:722-768` | VERIFIED 机制 / 开销待测 | 批次尾延迟、PG 往返次数 | FakeClient 零延迟翻译小/中/大书，统计每批 SQL 语句数、事务数、flush 耗时 |
| Q-DB-07 | PG session advisory 锁阻塞等待不可取消；跨实例重入会无限等待 | `storage_pg.py:98-130`；`execution/runner.py:drain`（Stage 3） | VERIFIED 代码 / 可达性待证 | 线程卡死、关停 drain 超时 | 隔离 PG：两连接竞争、两实例同线程嵌套（带 `statement_timeout`/取消）、暂停/关停时锁等待的退出时间；映射 Q-04 |
| Q-DB-08 | `state_lock`/`export_history` 事务锁与行锁的竞争在多实例下出现死锁或长时间等待 | `dal.py:131-151,280-307`；`export_retention.py:16-59`；`adapters.py:97-130` | VERIFIED 锁存在 / 竞争待测 | 请求 409/503、恢复延迟 | 隔离 PG 并发混合（暂停、完成、删除、导出发布、打开下载），记录等待图/超时与 409/503 率 |
| Q-DB-09 | 启动/扩缩容时多进程并发迁移 + 设置重建串行化 | `db/pool.py`、`migrations.py`、`config_rebuild.py`（Stage 3） | VERIFIED 机制 / 耗时待测 | 冷启动延迟、写入竞争 | 同时启动 N 个 API/worker 进程，测迁移/重建耗时与锁等待；只读角色启动失败演练 |
| Q-DB-10 | SQLite WAL + `synchronous=FULL` 的提交延迟（尤其目录库/项目库高频写）与 `busy_timeout=5s` 后的 409 | `sqlite.py:184-201`；`local_backend.py:transaction` | VERIFIED 设置 / 延迟待测 | 单次写延迟、并发写冲突率 | 合成工作负载（并发存储/导出/设置保存）测提交 p50/p95、busy 重试次数；对比测试环境不同磁盘/OS |
| Q-DB-11 | SQLite 历史时间戳按本地偏移文本排序，跨时区/DST 错序 | `sqlite.py:887-950` | VERIFIED 代码 / 错序未复现 | 历史显示顺序错乱 | 注入不同 offset 的时间戳行验证 `ORDER BY created_at DESC`（Q-07） |
| Q-DB-12 | PG `list_terms_page` 带 `q` 时用服务端游标全行流到 Python 做 Unicode 搜索，GIN trgm 索引未服务该路径 | `storage_pg.py:825-848`（Stage 3 复核） | VERIFIED 代码 / 性能待测 | 大术语表搜索延迟 | 合成 1k/10k/50k 术语，测带/不带 `q` 的分页延迟与扫描行数 |
| Q-DB-13 | 目录库 `storage_for`/项目读取在 Web/Desktop 各自重复代码语义漂移（如导出排队、删除、保留） | `adapters.py` vs `local_backend.py`（COUPLING_ANALYSIS 已列） | VERIFIED 结构 / 行为差异 | 跨端不一致与修复遗漏 | 契约测试矩阵：同输入在 PG/Desktop 上状态迁移与幂等结果对照（需真实 PG 或 fake 适配器） |
| Q-DB-14 | 导出历史清理不完整/锁竞争（`deleting` 行、失败私有目录、下载租约） | `export_retention.py:62-158`；`local_backend.py:1311-1414`；`exporting.py:56-58,99-107` | VERIFIED 缺口 / 规模待测 | 磁盘增长、下载与发布互等 | 文件占用注入 + 反复导出/下载/清理，统计残留目录/行与等待时间 |
| Q-DB-15 | 长工作流占 PG 专用连接（session advisory lock 每锁一条）与恢复专用连接 | `storage_pg.py:_lock_connection` 86-96；`execution/runner.py:191`；`workers/recovery.py` | VERIFIED 代码 / 容量待测 | 多项目并发时 PG 连接数超池上限（专用连接不在池配额内） | 并发 N 个项目 workflow/导出/下载，统计 `pg_stat_activity` 连接数峰值与 DB 连接上限关系 |

## 9. 测量计划与停止条件（不伪造结果）

1. **先离线后集成**：Desktop/SQLite 的 `quick_check`、整章写放大、WAL 提交延迟可在临时数据根/合成库上先测；PG/Redis 的锁等待与池饱和必须在隔离容器数据库上测，不得使用生产/私人数据。
2. **固定夹具**：小型（约数百段、无图）、中型（数千段、多章）、压力型（上万段/多图）合成书；每次记录 commit、OS、磁盘类型、并发数、p50/p95、等待时间、错误码（503/409/busy）。
3. **每项嫌疑至少两个指标**（例如 Q-DB-01：`storage_for` 调用次数 + 每次 `quick_check` 耗时；Q-DB-03：pool wait + loop lag）。
4. **停止条件**：当某项嫌疑在隔离环境复现且收益明显（不得自行设阈值，由 [TESTING_AND_BENCHMARK_STRATEGY](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md) 统一约定验收口径），才把“疑似”升级为已证实问题并进入对应批次；否则保持 `INFERRED` 并在 [OPEN_QUESTIONS_AND_EXPERIMENTS](../../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md) 更新。

## 10. 事实 / 推断 / 未知

- **事实（VERIFIED）**：§2 职责矩阵、§3 锁表、§4 关键路径、§6 迁移/保留/清理事实均来自基线源码复核（路径/符号/近似行已列）；PG session 锁在专用连接且释放前 `commit()`；SQLite 每新连接 `quick_check` + WAL + `synchronous=FULL` + `busy_timeout=5s`；`start_job` 持 `project_write` 跨 `await enqueue`；`UsageCoordinator.flush` 两次 `state_lock`；Web 删除先 `rmtree` 后删行；Desktop 删除三步走；导出保留 5 条；SQLite 历史 `ORDER BY created_at DESC` 文本时间戳。
- **推断（INFERRED）**：各嫌疑的性能/争用方向与相对优先级；锁等待对暂停/删除/编辑/导出体验的影响；多副本/多 workflow 的放大；Web/Desktop 语义漂移带来的运维成本。
- **未知（UNKNOWN）**：任何具体耗时、吞吐、连接/进程峰值、WAL 增长量（全部待基准测试）；真实 PostgreSQL/Redis 的锁竞争与恢复时序；生产 Web 是否启用 token/网络隔离与连接池配置；Rust 原生细节沿用 Stage 3 证据未逐行复审。

## 11. 关联文档

- [TRANSLATION_CORE_RELIABILITY_AUDIT](../reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)、[REQUEST_RESPONSE_LIFECYCLE_AUDIT](../reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)
- [TASK_SCHEDULING_REDESIGN](../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md)、[PROVIDER_LAYER_REDESIGN](../../planning/refactoring/PROVIDER_LAYER_REDESIGN.md)
- [TARGET_ARCHITECTURE](../../knowledge/architecture/TARGET_ARCHITECTURE.md)、[ARCHITECTURE_DECISION_RECORDS](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)
- [REFACTORING_BATCHES](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)、[RISK_AND_ROLLBACK_PLAN](../../planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)、[TESTING_AND_BENCHMARK_STRATEGY](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)
- [DATA_MODEL](../../knowledge/data-model/DATA_MODEL.md)、[DATA_FLOW](../../knowledge/data-model/DATA_FLOW.md)、[STATE_MACHINE](../../knowledge/data-model/STATE_MACHINE.md)、[STABILITY_REVIEW](../STABILITY_REVIEW.md)、[PERFORMANCE_REVIEW](../performance/PERFORMANCE_REVIEW.md)
