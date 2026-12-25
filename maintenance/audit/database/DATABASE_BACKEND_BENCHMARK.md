# 数据库后端基准与职责评估（Database Backend Benchmark）

> 状态：Stage 5 后端基准（实测/隔离测试；未修改正式业务行为、配置或既有测试；PostgreSQL/Redis 因本地服务不可用未测）
> 基线：main @ f85d2229（2026-12-25）；源码行号为基线近似位置
> 证据标记：VERIFIED / INFERRED / UNKNOWN / CONFLICTING；未来目标、阈值与改造建议均标 `PROPOSED`

## 1. 范围、环境与证据来源

- 本文回答三件事：Desktop SQLite 的真实开销与根因、四种存储后端的职责边界、哪些结论是实测而哪些仍是静态推断或未知。
- 实测对象：`_wenyi_stage5_lab` 中 P1/P2/P3 三份真实项目的隔离副本（来自已验证的 pristine 副本，原始样例只读未写）。数据库大小分别为 57,233,408 / 94,420,992 / 84,840,448 字节，均为 Desktop SQLite 项目库 `state.sqlite3`，`user_version=3`、WAL 模式；行数见 [BACKUP_AND_RESTORE_VALIDATION](../reliability/BACKUP_AND_RESTORE_VALIDATION.md) §3。
- 环境：Windows 11（`Windows-11-10.0.22631-SP0`）、Python 3.12.10、SQLite 3.49.1、Stage 5 lab venv；桌面端路由通过 `wenyi_desktop.main.create_app` 的 ASGI 进程内测试客户端调用（`fastapi.testclient.TestClient` / `httpx.AsyncClient(ASGITransport)`），**不经过真实网络、不调用真实 LLM、不是 Web/PostgreSQL API**；OS 文件缓存为热状态；未固定电源计划或磁盘型号。
- 证据文件（均在 `_wenyi_stage5_lab/benchmarks/`，只读引用、未覆盖）：`sqlite_open_bench.json`（n=3 raw quick_check、5 次新实例、冷/热 manifest）、`api_decompose.json`（n=1，逐请求 hook 统计连接/quick_check 次数与耗时）、`endpoint_benchmark_n10.json`（n=10，每端点 p50/p90/p95）、`scenario_benchmark_n10_P1_P2_P3.json` 与 `scenario_benchmark_n10_P1_P2_P3_noquickcheck.json`（n=10 场景总耗时）；本文均直接引用，不重算原始数据。
- 阻塞：本机 PATH 上无 `psql`/`postgres`/`pg_ctl`/`initdb`/`redis-server`/`redis-cli`；Docker 客户端 29.8.0 存在，但 `com.docker.service` 为 Stopped，`docker info --format '{{.ServerVersion}}'` 返回无法连接 `dockerDesktopLinuxEngine`。按任务约束**未启动 Docker Desktop、未安装任何服务**，因此 PostgreSQL 与 Redis 一律 `UNKNOWN`（未测），本文不给出它们的任何实测数字。
- 源码入口：`packages/core/wenyi_core/storage/{sqlite.py,file.py,run_store.py,sqlite_reader_index.py}`、`packages/core/wenyi_core/glossary/store.py`、`apps/desktop/backend/wenyi_desktop/{local_backend.py,local_runtime.py,updates.py}`、`apps/api/wenyi_api/{storage_pg.py,queue.py,metrics.py,telemetry.py,db/pool.py,workers/__init__.py,workers/recovery.py}`、`packages/backend/wenyi_backend/{emitters.py,live_statistics.py,job_service.py}`。

## 2. 后端职责与权威性矩阵

| 后端/组件 | 承载数据 | 权威性 | 完整性与备份机制（基线） | Stage 5 证据状态 |
| --- | --- | --- | --- | --- |
| File（CLI） | `manifest.json`、`chapters/ch*.json`、`events.jsonl`、`usage.json`/`usage-pending.json`、`glossary.db`（项目内嵌 SQLite）、`reviews/**`、精度/工作区目录 | CLI 项目状态权威 | 单文件原子 `os.replace`；`ChapterPublication` 双文件重做日志；**无整库 `quick_check`、无在线备份 API** | 静态；无真实 File 样例，备份/恢复未实测（`UNKNOWN`） |
| SQLite 项目库 `state.sqlite3` | `artifacts`（全部 JSON 产物：章节、审阅、精度、工作区等）、`artifact_records`（事件）、`segment_revisions`、`chapter_statistics`、`glossary`、`term_conflicts`、reader 投影表 | Desktop 每项目唯一权威状态 | 每连接 `PRAGMA quick_check`；`journal_mode=WAL`、`synchronous=FULL`、`busy_timeout=5000`；无内置项目备份命令，依赖关停后复制或 `sqlite3.backup` | **实测**：quick_check 成本、HTTP 请求放大、在线备份/整目录备份/损坏检测均验证 |
| SQLite 目录库 `catalog.sqlite3` | `projects`/`jobs`/`exports`/`application_settings`/`configuration_backups`/`progress`/`desktop_credentials` 等 | Desktop 跨项目权威（任务、导出、设置） | 与项目库相同的 WAL + `busy_timeout=5000` 连接设置；in-app 更新由 Rust 快照 + Python 校验/恢复（含 `-wal/-shm/-journal`） | 静态；Stage 5 备份实验只覆盖项目库，目录库未实测（`UNKNOWN`） |
| PostgreSQL（Web） | 项目/章节/段落/修订/术语/冲突/产物/事件/导出/任务/设置/备份/模板（`apps/api/wenyi_api/db/schema.sql`） | Web 唯一可变状态权威 | 启动迁移用 `pg_advisory_xact_lock('wenyi:schema')`；运维文档给出停机后 `pg_dump` + `DATA_DIR` 归档的成对流程 | 静态；本机无 PG，未连接、未基准、未备份（`UNKNOWN`） |
| Redis（Web 运行时） | Arq 队列 `wenyi:workflows`/`wenyi:exports`、进度键、实时统计键、发布订阅 `project:{pid}`、指标计数器 | **非权威**：传输、观测、队列；DB 为准 | Compose 配置 `redis:7-alpine` + `--appendonly yes` + `redisdata` 卷；运行时 RDB/AOF 策略未测 | 静态；本机无 Redis，未连接、未测持久化（`UNKNOWN`） |

> 职责矩阵的代码依据：File/CLI 见 `packages/cli/wenyi_cli/commands/workflows.py:68` 与 `storage/file.py:21-94`；SQLite 见 `storage/sqlite.py:103-316` 与 `apps/desktop/backend/wenyi_desktop/local_backend.py:150-180,357`；PG 见 `apps/api/wenyi_api/db/pool.py:18-42`、`storage_pg.py:98-160`；Redis 见 `apps/api/wenyi_api/queue.py:7-29`、`workers/__init__.py:81-105`、`deploy/docker-compose.yml:36-42`。

## 3. SQLite 实测结果

### 3.1 单连接成本：每次新连接都做整库 `quick_check`

`SqliteStorage._open_connection`（`storage/sqlite.py:174-274`）对每个新连接依次执行 `busy_timeout=5000` → `_check_database_integrity`（内部 `PRAGMA quick_check`，`sqlite.py:188,276-316`）→ `foreign_keys=ON` → 必要时切 WAL → `synchronous=FULL` → schema 版本检查/升级。`_check_database_integrity` 不缓存、不区分“已校验”的数据库；因此新实例、新线程、每次请求构造的 `SqliteStorage` 都会重跑整库 B-tree 检查。

| 项目 | DB 字节 | raw `PRAGMA quick_check`（3 次，ms） | 新 `SqliteStorage` + `load_manifest` 冷启动（ms） | 同实例再次 `load_manifest`（ms） | 新实例 `load_manifest`（热缓存 5 次，ms） |
| --- | ---: | --- | ---: | ---: | --- |
| P1 | 57,233,408 | 185.83 / 184.79 / 186.45（中位 185.83） | 206.25 | 1.48 | 193.4 – 195.7 |
| P2 | 94,420,992 | 341.42 / 355.25 / 373.47（中位 355.25） | 376.93 | 0.44 | 363.6 – 403.0 |
| P3 | 84,840,448 | 298.66 / 300.07 / 263.45（中位 298.66） | 303.98 | 0.40 | 280.3 – 303.7 |

要点（`VERIFIED`，来自 `sqlite_open_bench.json`）：

- `quick_check` 单次成本随库大小增长，在本机热缓存下约为 0.18–0.37 s；`SqliteStorage` 冷启动的主要耗时就是这次检查（构造函数本身 0.07–0.17 ms）。
- 同一实例复用后读取 manifest 只需 0.4–1.5 ms，比新实例快约 100–900 倍；差距来自新连接的 `quick_check` 与打开成本，而非 manifest 解析。
- 连接关闭后不保留 WAL 文件（`wal_after_open=0`）；`journal_mode` 为 `wal`。

### 3.2 Desktop 本地 HTTP 请求：每请求 2–3 次新连接

`api_decompose.json` 在 Desktop ASGI 应用上对单个请求 hook `_open_connection` 与 `_check_database_integrity`（n=1，热缓存）：

| 请求 | 状态/字节 | 总耗时 ms | 新开连接数 | 其中 `quick_check` 合计 ms | `quick_check` 占比 | 其余耗时 ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| `LIST_PROJECTS`（3 个项目） | 200 / 892 | 959.7 | 3 | 903.7 | 94.2% | 54.3 |
| P1 `GET_PROJECT` | 200 / 441 | 671.8 | 3 | 637.9 | 95.0% | 32.8 |
| P1 `CHAPTERS` | 200 / 7,210 | 493.6 | 2 | 453.1 | 91.8% | 39.7 |
| P2 `GET_PROJECT` | 200 / 474 | 1,257.6 | 3 | 1,223.7 | 97.3% | 32.8 |
| P2 `CHAPTERS` | 200 / 6,608 | 837.9 | 2 | 812.7 | 97.0% | 24.4 |
| P3 `GET_PROJECT` | 200 / 489 | 968.1 | 3 | 934.0 | 96.5% | 33.0 |
| P3 `CHAPTERS` | 200 / 2,279 | 648.2 | 2 | 624.0 | 96.3% | 23.6 |

同一批端点按 n=10 重复测得的 p50（`endpoint_benchmark_n10.json`，ms；单次请求只经 ASGI 进程内调用）：

| 端点（每项目） | P1 | P2 | P3 |
| --- | ---: | ---: | ---: |
| `projects_list`（共享） | 955.15 | — | — |
| `project_detail` | 686.37 | 1,243.84 | 971.42 |
| `chapters` | 463.64 | 844.40 | 655.88 |
| `chapter_largest` | 446.71 | 804.07 | 639.61 |
| `stats` | 442.96 | 810.94 | 630.24 |
| `events` | 441.57 | 814.92 | 632.28 |
| `review_run_latest` | 532.95 | 861.20 | 750.48 |
| `workflow` | 244.70 | 429.93 | 338.22 |
| `config` | 248.09 | 433.25 | 343.20 |
| `exports` | 229.09 | 414.18 | 330.35 |
| `glossary_search_q_a` | 450.27 | 860.23 | 657.78 |

解读（`VERIFIED` 测量 + `INFERRED` 归因）：

- `GET_PROJECT` 与 `LIST_PROJECTS` 每次请求打开 3 个连接（项目详情/列表上下文各构造一次存储），其余项目页 2 个；`quick_check` 合计占请求总耗时的约 92%–97%，其余业务工作仅 23–54 ms（列表 54.3 ms、事件列表 75.6 ms 略高）。
- `workflow`/`config`/`exports` 的 p50（P1 约 229–248 ms、P2 约 414–433 ms、P3 约 330–343 ms）与“1 次新连接 quick_check + 轻量读取”量级一致，但 `api_decompose.json` 未覆盖这些端点，连接次数属 `INFERRED`（未单独 hook 验证）。
- 这是 Stage 4 Q-DB-01 的实测回答：**“每个新 SqliteStorage 连接都跑 `PRAGMA quick_check`；每个 API 请求打开 2–3 个连接”是页面/列表延迟的主因**，不是数据库查询或 JSON 序列化慢。Stage 4 `DATABASE_BLOCKING_AND_ACCESS_AUDIT.md` §4.5/Q-DB-01 的静态嫌疑被证实。

其余项目的页端点在 `api_decompose.json` 中均为 2 次连接；下表每格为“总耗时（其中 quick_check 合计）”，单位 ms：

| 端点 | P1 | P2 | P3 |
| --- | --- | --- | --- |
| `CHAPTER0` | 462.2（433.2） | 825.9（799.7） | 633.5（606.1） |
| `CHAPTER0_ISSUES` | 450.8（424.6） | 809.4（784.0） | 632.2（604.4） |
| `REVIEW0` | 465.1（425.8） | 814.6（789.1） | 630.4（604.2） |
| `REVIEW_RUNS` | 468.4（431.3） | 811.0（781.7） | 633.7（597.3） |
| `TERMS_PAGE` | 459.3（432.4） | 803.8（778.4） | 654.0（628.1） |
| `CONFLICTS` | 455.8（430.5） | 810.7（784.4） | 631.0（606.8） |
| `EVENTS` | 504.0（427.5） | 808.7（779.7） | 622.0（594.7） |
| `LIST_PROJECTS`（3 次采样） | 959.7 / 974.6 / 949.2（quick 903.7 / 928.7 / 903.2） | 同左 | 同左 |

连接生命周期解释了为什么每个请求都重复付费（`VERIFIED` 源码 + 实测连接数）：`SqliteStorage` 只在单实例内按线程缓存连接（`storage/sqlite.py:134-166`，`_conn_local`），并回收已退出线程的连接；而 `LocalBackend.storage_for` 每次调用都构造新的 `SqliteStorage`（`apps/desktop/backend/wenyi_desktop/local_backend.py:357`），请求上下文在单次请求内构造 2–3 个实例。检查结果没有在实例间/进程内复用（没有以文件身份、大小、mtime 或 WAL 状态为键的缓存），因此上一请求刚做完的 `quick_check` 不会让下一请求受益。`quick_check` 只校验 B-tree 结构且不修复；Stage 5 损坏实验（见备份验证文档 §6）表明单页字节损坏会被它拦下，但它不验证页面内容的业务正确性。

### 3.3 场景基准与 quick-check 绕过模拟

`scenario_benchmark_n10_P1_P2_P3.json` 的场景总耗时中位数（n=10；每次迭代顺序发若干页面请求）：

| 场景（中位 ms） | P1 正常 | P2 正常 | P3 正常 | P1 跳过 quick_check 模拟 | P2 模拟 | P3 模拟 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| dashboard（共享） | 1,928.0 | 同左 | 同左 | 76.2 | 同左 | 同左 |
| progress | 1,839.6 | 3,337.5 | 2,563.5 | 95.0 | 101.1 | 94.0 |
| review | 2,330.1 | 4,158.8 | 3,345.9 | 229.5 | 154.0 | 270.8 |
| proofreading | 2,013.1 | 3,709.4 | 2,868.4 | 113.3 | 110.2 | 107.1 |
| glossary | 1,590.5 | 2,864.3 | 2,241.7 | 69.1 | 67.0 | 81.7 |
| export | 1,142.0 | 2,096.6 | 1,616.3 | 75.8 | 81.0 | 74.6 |
| events | 1,140.6 | 2,078.3 | 1,586.1 | 49.9 | 47.4 | 53.1 |

- 正常模式：dashboard 场景 1.91–1.96 s；各项目场景中位 1.14–4.16 s（P1 1.14–2.33 s、P2 2.08–4.16 s、P3 1.59–3.35 s），随库大小与场景包含的页面/连接数增长。
- `noquickcheck` 数据来自 `STAGE5_SKIP_QUICK_CHECK=1` 时基准脚本对 `SqliteStorage._check_database_integrity` 的 monkeypatch（`_wenyi_stage5_lab/benchmarks/scenario_benchmark.py` 顶部、`endpoint_benchmark.py` 顶部）：跳过检查后，同一组场景中位耗时降至 47–271 ms（dashboard 1,928.0 → 76.2 ms；progress 场景 1,839.6–3,337.5 ms → 94.0–101.1 ms；review 场景 2,330.1–4,158.8 ms → 154.0–270.8 ms）。
- **标注：以上“跳过 quick_check”数字仅用于定位根因的测试期模拟（test-only simulation），不是产品行为、不是已交付修复，也不能当作修复后的验收指标。** 本文不建议直接删除完整性检查；可行方向（缓存校验结果、按文件身份/大小/mtime 复用已校验连接、异步/增量校验、降低每请求连接数）均属 `PROPOSED`，须另行设计与评审。

### 3.4 写入放大、提交延迟与表/索引占用（源码 + 未测项）

- `SqliteStorage.save_chapters`（`storage/sqlite.py:710-768`）在一个 `state_lock` 事务内对每章执行：删除该章旧 `artifact_records` → 整章 JSON 重新序列化并 upsert 到 `artifacts` → `sqlite_reader_index.refresh` 重写该章 `reader_chapters`/`reader_segments` 投影 → 删除并重插 `chapter_statistics` → 对比旧章按段追加 `segment_revisions`。**每个批次保存都是整章 JSON 回写 + 派生投影重建**，章节越大、批次越密，写放大越高（`VERIFIED` 代码）。
- 每次 `state_lock` 提交前执行 `PRAGMA synchronous = FULL`（连接级，`sqlite.py:192-194`），WAL 提交需 fsync；`UsageCoordinator.flush` 每批至少两次 `state_lock` 事务并读写 `usage-pending.json`（`pipeline/run/runtime_usage.py:46-81`、`sqlite.py:1163-1193`），进一步放大提交次数（`VERIFIED` 代码；耗时未测）。
- 表/索引在磁盘上的逐项字节占用**未测得**：lab 的 SQLite 3.49.1 构建没有 `dbstat` 虚拟表（探测返回 `no such table: dbstat`），且未安装 `sqlite3_analyzer`。已测得的是逻辑行数、文件总字节与 `quick_check` 耗时；逐段写入延迟、WAL 增长、`synchronous=FULL` fsync 成本仍为 `UNKNOWN`（Stage 4 Q-DB-05/06/10 保持开放）。
- 目录库 `catalog.sqlite3` 连接设置（`local_backend.py:150-180`）：`timeout=5`、`foreign_keys=ON`、写事务 `BEGIN IMMEDIATE` + WAL、`busy_timeout=5000`，锁忙映射为 HTTP 409；其连接/提交成本本轮未单独测量。

## 4. File 后端（CLI）

- 角色：CLI 的默认项目状态后端（`packages/cli/wenyi_cli/commands/workflows.py:68` 导入 `FileStorage`）。`FileStorage` 组合 `RunStore`（JSON/JSONL 与 OS 文件锁）和惰性打开的 `GlossaryStore`（项目内嵌 `glossary.db`，`storage/file.py:21-94`）。
- 契约差异（静态，`VERIFIED` 代码；Stage 4 已列，本轮未运行契约测试）：
  - `FileStorage.state_lock` 仅持 OS 锁并维护线程本地深度，**嵌套失败无 savepoint/回滚**（`storage/run_store.py:217-245`），而 SQLite/PG 用 `SAVEPOINT`；同一领域代码依赖嵌套回滚时 File 可能留下部分写入（R-11）。
  - 写入依赖单文件原子替换（`run_store.py:333-337`）与 `ChapterPublication` 双文件重做日志；普通 `save_chapter`/`save_manifest` 不写目录 fsync，掉电持久性弱于 SQLite `synchronous=FULL`（R-17，`INFERRED`）。
  - **无整库完整性检查（无 `quick_check` 等价物）**、无在线备份 API、无跨文件原子快照；JSON 损坏通常要到读取/解析该文件时才暴露。一致性需要跨 `manifest.json`、`chapters/`、`events.jsonl`、`usage.json`、`glossary.db` 多文件人工核对。
  - 正面事实：`GlossaryStore.load_terms_readonly`（`glossary/store.py:279-326`）已采用“复制 DB 与 `-wal` 到临时目录、前后签名比对、最多重试 5 次”的方式获取含已提交 WAL 数据的一致读取视图，并明确注释 `immutable=1` 会忽略未检查点 WAL 数据——说明产品对 File 内嵌 SQLite 的 WAL 边界有局部防护，但不构成整项目备份方案。
- Stage 5 状态：lab 无真实 CLI File 状态样本，未做 File 目录备份/恢复/损坏实验；相关验收均为 `UNKNOWN`，未来须补真实 File 样例的备份/恢复/损坏演练（`PROPOSED`）。

## 5. PostgreSQL（Web，仅静态）

- 角色：Web 唯一可变项目状态权威（表清单见 `apps/api/wenyi_api/db/schema.sql`）；`DATA_DIR` 只放上传原文、解析缓存和导出产物，**不保存可变状态的 JSON/SQLite 副本**。运维备份必须把 PG dump 与 `DATA_DIR` 归档当作匹配对（见 [Web 指南](../../../docs/guide/web.md) 的备份章节与 [Web 开发](../../../docs/development/web.md)）。
- 连接池（`apps/api/wenyi_api/db/pool.py:18-42`）：`DEFAULT_POOL_MAX_SIZE = 16`（`WENYI_DB_POOL_MAX_SIZE` 可调），`ConnectionPool(min_size=1, max_size=max_size, open=True)`；每个 API/worker 进程自有连接池，无进程级全局池。启动时在 `pg_advisory_xact_lock('wenyi:schema',0)` 下执行 `run_migrations`。
- 同步 DB 调用：核心/仓储接口是同步 psycopg；同步 FastAPI 路由跑在线程池，而 `async def` 的 `job_service.start_job`（`packages/backend/wenyi_backend/job_service.py:33-81`）在事件循环线程内同步调用 `project_write`、`jobs.active_run_id`、`jobs.admit_job`，并在持有项目写锁期间 `await enqueue(...)`（Redis 入队）。高延迟或池等待会同时拉长项目写拒绝窗口并阻塞事件循环（Stage 4 Q-DB-03/04；`INFERRED`）。
- 锁：项目 workflow/export/assemble 使用**专用连接**上的 session advisory lock（`storage_pg.py:98-130`，不占共享池）；`state_lock` 使用池连接 + `pg_advisory_xact_lock` + 事务（`storage_pg.py:144-160`，嵌套用 savepoint）。`getconn` 等待时间、PoolTimeout、长 workflow 占用的专用连接峰值均为 `UNKNOWN`（Q-DB-03/07/08/15）。
- 完整性与备份：PG 无应用层完整性巡检；备份依赖运维手册的 `pg_dump -Fc` + `DATA_DIR` tar，手册要求先停 web/api/worker/export-worker、恢复用匹配对并在隔离部署验证。Stage 5 未连接 PG、未执行 `pg_dump`/恢复、未测连接池或锁竞争，原因见 §1；所有 PG 性能/可靠性结论保持 `UNKNOWN`，待隔离 PostgreSQL 环境补齐 Stage 4 Q-DB-03…09、Q-DB-12、Q-DB-15。

## 6. Redis（Web 运行时，仅静态）

从源码可确认 Redis 在 Web 栈中的真实职责（`VERIFIED` 代码；运行时未测 `UNKNOWN`）：

1. **Arq 任务队列**：`WORKFLOW_QUEUE="wenyi:workflows"`、`EXPORT_QUEUE="wenyi:exports"`（`apps/api/wenyi_api/queue.py:7-29`）；`enqueue_job(name, _job_id=run_id, _queue_name=...)`，进程级 `_pools` 按 URL 缓存。worker 配置：workflow `max_jobs=1`、`job_timeout=86400`、`max_tries=1`；export `max_jobs=2`、`job_timeout=3600`、`max_tries=1`（`workers/__init__.py:81-105`）。任务身份先落 PostgreSQL `jobs` 行再入队，入队失败回滚/标错（`job_service.py:61-80`）；`recover_jobs` 每 30 s 扫描超过 2 分钟未更新的 `queued/running` 行，并通过 `Job(...).status()` 查询 Arq 状态，队列丢失时把孤儿任务标为 `interrupted`（`workers/recovery.py:25-93`）。**队列不是权威**，丢失队列最多要求 Resume/重新导出。
2. **进度与实时统计缓存**：`RedisEmitter` 写 `project:{pid}:progress`，`ex=604800`（7 天），并向 `project:{pid}` 发布（`packages/backend/wenyi_backend/emitters.py:17-51`）；`LiveStatistics` 每秒写 `project:{pid}:stats`，TTL 10 s，并校验 `run_id` 后读取（`live_statistics.py:19,100-107,147-170`）。写/发布失败只记录 warning 并吞掉，不阻断翻译（`emitters.py:44-51`、`live_statistics.py:109-114`）。
3. **发布订阅**：`RedisTelemetry.relay` 为 WebSocket 订阅 `project:{pid}`，连接时先发 DB 快照，30 s 心跳（`apps/api/wenyi_api/telemetry.py`）；阅读进度快照用同步 Redis GET，`socket_timeout=1`。
4. **运行指标计数器**：`RedisCounters` 用 Lua 原子去重/自增 `wenyi:metrics:{tasks,retries,task_cancel_drains}` 与 seen/order 结构（`apps/api/wenyi_api/metrics.py`），服务于 Prometheus 指标，不是业务账本。
5. **不承担**：未发现 Redis 结果缓存读取路径（只有 `Job.status()`）；未发现 Redis 驱动的取消/中止（`abort`/cancel job）路径——Web 暂停走 PostgreSQL `request_pause` + 数据库状态轮询（Desktop 则由本地运行器通知，`local_runtime.py` 明确无 Redis），`notify_workflow_pause` 在 Web 上下文未配置。Redis 中没有用量账本、章节、术语、事件等权威数据。
6. **持久化配置**：`deploy/docker-compose.yml` 为 `redis:7-alpine`、`command: [redis-server, --appendonly, "yes"]`、`redisdata:/data`；实际 AOF fsync 策略、RDB 快照、故障恢复时间未测试。用户文档说明 Redis 持久化只影响队列/计数器连续性，不是 PostgreSQL 与文件备份的替代品。
7. **CLI/Desktop 不使用 Redis**：CLI 无 Redis 依赖；Desktop 本地运行器用进程内任务 + SQLite 目录库（`local_runtime.py` 文档字符串 “without Redis”，进度用本地 hub，`workflow_child.py:40`），不启动/不连接 Redis。

| Redis 用途 | 键 / 通道 / 列表 | 保留策略（源码） | 丢失后的影响 | 权威来源 |
| --- | --- | --- | --- | --- |
| 工作流/导出队列 | `wenyi:workflows`、`wenyi:exports`（Arq） | 任务结束/过期由 Arq 管理；`max_tries=1` | 未完成任务由 `recover_jobs` 标 `interrupted`，用户 Resume 或重新导出 | PostgreSQL `jobs`/`exports` 行 |
| 进度快照 | `project:{pid}:progress` | TTL 604,800 s（7 天），覆盖写 | 进度条暂时为空；不影响恢复/导出 | 持久事件与检查点 |
| 实时统计 | `project:{pid}:stats` | TTL 10 s，每秒心跳刷新 | 实时用量/计时卡片消失，REST 仍读已提交账本 | Storage 中 `usage.json`/`timing.json` |
| 发布订阅 | `project:{pid}` | 无保留（pub/sub） | WebSocket 无增量推送；重连先收 DB 快照 | PostgreSQL 快照 |
| 指标计数器 | `wenyi:metrics:{tasks,retries,task_cancel_drains}`、`:seen`、`:order` | 无 TTL（进程运行期累计） | Prometheus 计数从零重新累计 | 非业务数据 |

测量边界（避免过度外推）：上述 Desktop 数字是**热 OS 缓存、进程内 ASGI、无并发负载、无前端渲染/网络**条件下的单机结果，不包含 Web/PG/Redis 或真实 LLM 调用；n=3（连接/备份）与 n=10（端点/场景）样本较小，未做冷缓存、慢盘、杀毒软件扫描或并发多项目测量。它们足以证明根因与数量级（`quick_check` 主导延迟），但不应直接当作所有用户机器的绝对延迟承诺。

## 7. 已验证 / 推断 / 未知对照

| 主题 | 结论 | 证据标记 |
| --- | --- | --- |
| SQLite 新连接 `quick_check` 成本（57–94 MB 库，热缓存 0.18–0.37 s） | 已实测 | `VERIFIED` |
| Desktop 本地 HTTP 每请求 2–3 次新连接、`quick_check` 占 92%–97% 耗时 | 已实测（n=1 decompose + n=10 endpoints） | `VERIFIED` |
| 跳过 quick_check 后场景耗时降至 47–271 ms | 仅测试脚本 monkeypatch 模拟 | `VERIFIED`（模拟）/`PROPOSED`（不可当修复） |
| SQLite 整章回写 + reader 投影 + 修订 + `synchronous=FULL` 写放大 | 源码确认；写入延迟与 WAL 量未测 | `VERIFIED` 机制 / `UNKNOWN` 数值 |
| SQLite 在线备份、整目录备份、WAL 漏拷、损坏检测/恢复 | Stage 5 实测（见备份验证文档） | `VERIFIED` |
| File 后端无 quick_check/备份 API、嵌套 state_lock 无回滚 | 源码确认；真实 File 样例备份未测 | `VERIFIED` 机制 / `UNKNOWN` 实测 |
| PostgreSQL 池配置、同步调用、session/xact 锁 | 源码确认；性能、锁等待、备份恢复未测 | `VERIFIED` 机制 / `UNKNOWN` 实测 |
| Redis 队列/进度/统计/发布订阅/计数器/非权威 | 源码确认；持久化与恢复未测 | `VERIFIED` 机制 / `UNKNOWN` 实测 |
| Stage 4 Q-DB-01 | 已被 Stage 5 实测回答（连接级 quick_check 是主因） | `VERIFIED`；策略修复仍 `PROPOSED` |
| Stage 4 Q-DB-02…15 | 除 Q-DB-01 外均未在本阶段实测（Q-DB-02 资源放大仅有单请求连接数/耗时侧面证据；PG/Redis 项阻塞） | `UNKNOWN` / `INFERRED` |

与 Stage 4 Q-DB 清单的逐项对照（Stage 5 只读复核，不改变原审计编号）：

| Q-DB | Stage 5 状态 | 说明 |
| --- | --- | --- |
| Q-DB-01 | 已回答（实测） | 新连接 `quick_check` 0.18–0.37 s（57–94 MB）；每请求 2–3 次；占总耗时 92%–97%；连接策略修复待设计 |
| Q-DB-02 | 部分/`UNKNOWN` | 仅测单请求连接数；未做 N=1/2/4/8 项目并发资源压测；风险方向与 Stage 4 一致 |
| Q-DB-03 | `UNKNOWN`（阻塞） | 需隔离 PostgreSQL：池深度、`getconn` 等待、事件循环 lag |
| Q-DB-04 | `UNKNOWN`（阻塞） | 需 Redis 延迟/断连注入测 `project_write` 持有时长 |
| Q-DB-05 | `UNKNOWN` | 写放大机制已静态确认；未测单章 `save_chapters` 延迟/WAL 增量 |
| Q-DB-06 | `UNKNOWN` | 两阶段用量提交机制已确认；未测每批事务/往返耗时 |
| Q-DB-07 | `UNKNOWN`（阻塞） | 需真实 PG 测 session lock 等待/重入/取消 |
| Q-DB-08 | `UNKNOWN`（阻塞） | 需真实 PG 混合并发测等待/409/503 |
| Q-DB-09 | `UNKNOWN`（阻塞） | 需多进程同时启动测迁移/设置重建串行 |
| Q-DB-10 | `UNKNOWN` | WAL + `synchronous=FULL` 设置已确认；未测提交 p50/p95 与 busy 重试 |
| Q-DB-11 | `UNKNOWN` | SQLite 历史时间戳排序未注入复现 |
| Q-DB-12 | `UNKNOWN`（阻塞） | 需真实 PG 测术语 `q` 搜索扫描/延迟 |
| Q-DB-13 | `UNKNOWN` | 跨端契约矩阵未运行；Stage 5 仅验证 Desktop SQLite 备份/恢复路径 |
| Q-DB-14 | `UNKNOWN` | 未做导出目录残留/锁竞争规模测试 |
| Q-DB-15 | `UNKNOWN`（阻塞） | 需真实 PG 统计长 workflow 专用连接峰值 |

## 8. 关联文档

- [数据库阻塞与访问模式审计](DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)（Stage 4 静态审计与 Q-DB-01…15）
- [备份与恢复验证](../reliability/BACKUP_AND_RESTORE_VALIDATION.md)、[数据丢失风险评估](../reliability/DATA_LOSS_RISK_ASSESSMENT.md)
- [翻译核心可靠性审计](../reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)
- [Stage 4 未解决问题](../../reports/stage4/UNRESOLVED_QUESTIONS.md)、[Stage 4 技术决策](../../reports/stage4/TECHNICAL_DECISIONS.md)
- [Desktop 数据与恢复指南](../../../docs/guide/desktop-data.md)、[Web 指南](../../../docs/guide/web.md)、[Web 开发](../../../docs/development/web.md)
- Lab 证据（非仓库）：`_wenyi_stage5_lab/benchmarks/{sqlite_open_bench,api_decompose,endpoint_benchmark_n10,scenario_benchmark_n10_P1_P2_P3,scenario_benchmark_n10_P1_P2_P3_noquickcheck}.json`、`_wenyi_stage5_lab/backup-restore/results.json`
