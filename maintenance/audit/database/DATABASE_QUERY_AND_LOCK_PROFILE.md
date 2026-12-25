# 数据库查询与锁分析（DATABASE_QUERY_AND_LOCK_PROFILE）

> 状态：Stage 5 实测报告（真实项目副本 + 隔离 lab + 只读/临时 SQLite；未修改业务代码/DB schema；未使用生产 PostgreSQL/Redis）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测）/ `INFERRED`（静态推断）/ `UNKNOWN`（未测）/ `CONFLICTING`（矛盾）

数据来源：`_wenyi_stage5_lab/benchmarks/` 下 `sqlite_open_bench.json`、`api_decompose.json`、`sql_query_profile.json`、`concurrency_bench.json`、`concurrency_bench_noquickcheck.json`、`sqlite_write_bench.json`、`cold_probe_P2.txt`、`scenario_benchmark_n10_*.json`；源码证据相对仓库根。范围：Desktop 真实样本为 SQLite；File/CLI 静态；PostgreSQL/Redis 无法在本机建立隔离实例（§5），相关实测为 `UNKNOWN`。

---

## 1. SQLite 连接打开与完整性检查（主因，`VERIFIED`）

### 1.1 单次连接成本（`sqlite_open_bench.json`，unpatched baseline）

| 项目 | DB 大小 | 原始 `PRAGMA quick_check`（同连接 3 次） | 新 `SqliteStorage` + `load_manifest`（5 次，预热） | 同实例再次 `load_manifest` |
| --- | ---: | --- | --- | ---: |
| P1 | 57,233,408 B（54.6 MiB） | 185.8 / 184.8 / 186.5 ms | 193.4 / 195.6 / 195.7 / 195.5 / 195.5 ms | 1.48 ms |
| P2 | 94,420,992 B（90.0 MiB） | 341.4 / 355.3 / 373.5 ms | 401.3 / 403.0 / 382.6 / 371.0 / 363.6 ms | 0.44 ms |
| P3 | 84,840,448 B（80.9 MiB） | 298.7 / 300.1 / 263.4 ms | 303.7 / 287.8 / 291.9 / 282.4 / 280.3 ms | 0.40 ms |

- 成本随数据库体积近似线性（约 3.5–4 μs/KiB 量级；本表仅本机本环境）；**同一连接复用后同一读取仅 0.4–1.5ms，约 200–900 倍差距**（`VERIFIED`）。
- 源码：`packages/core/wenyi_core/storage/sqlite.py:174-201`（`_open_connection` 中 `PRAGMA busy_timeout=5000` → `_check_database_integrity` → `foreign_keys=ON` → 若 journal_mode 非 WAL 则设置为 WAL → `synchronous=FULL` → schema 检查；`:276-316` `PRAGMA quick_check`）；`:134-166` 每线程缓存连接；`:158-159` 在 `.schema.lock` 文件锁内打开；`:239-270` 当 `_upgrade=True` 时每次连接执行 `CREATE INDEX IF NOT EXISTS`（三条事件索引）。
- 初始 `journal_mode`：原始样本/副本文件本身为 WAL（直接 `PRAGMA journal_mode` 在可写副本上返回 `wal`；早期用 `mode=ro&immutable=1` 只读探测显示的 `delete` 是 immutable 只读视图的现象，不是实际模式，已更正）。`synchronous=FULL` 为每连接设置（`sqlite.py:192-194`）。
- `SqliteStorage.__init__`（`create=False`）本身不打开连接；首次方法调用才 `_connection()`（`cold.ctor_ms` 0.08–0.17ms，`load_manifest` 201–377ms）。

### 1.2 每个 API 请求的连接/quick_check 次数（`api_decompose.json`，单次顺序请求）

| 端点 | P1 opens / quickcheck 合计 / 总计 | P2 | P3 |
| --- | --- | --- | --- |
| `GET /projects` | 3 / 903.7 / 959.7 ms | 3 / 928.7 / 974.6 ms | 3 / 903.2 / 949.2 ms |
| `GET /projects/{pid}` | 3 / 637.9 / 671.8 ms | 3 / 1,223.7 / 1,257.6 ms | 3 / 934.0 / 968.1 ms |
| `GET …/chapters` | 2 / 453.1 / 493.6 ms | 2 / 812.7 / 837.9 ms | 2 / 624.0 / 648.2 ms |
| `GET …/chapters/{ci}` | 2 / 433.2 / 462.2 ms | 2 / 799.7 / 825.9 ms | 2 / 606.1 / 633.5 ms |
| `GET …/stats` | 2 / 421.2 / 446.3 ms | 2 / 777.0 / 801.5 ms | 2 / 606.0 / 633.3 ms |
| `GET …/review/runs` | 2 / 431.3 / 468.4 ms | 2 / 781.7 / 811.0 ms | 2 / 597.3 / 633.7 ms |
| `GET …/glossary/terms/page` | 2 / 432.4 / 459.3 ms | 2 / 778.4 / 803.8 ms | 2 / 628.1 / 654.0 ms |
| `GET …/workflow`（仅 1 次 open） | 1 | 1 | 1 |
| `POST …/resume`（`resume_api_bench_n3.json`） | 4 次 quick_check / 887.5 / 984.2 ms | 4 / 1,653.6 / 1,744.4 ms | 4 / 1,252.4 / 1,342.5 ms |

- `open_connection` 时间 ≈ `quick_check` 时间；除打开外的业务 SQL/JSON 处理仅约 23–76ms（大响应 review 明细稍高；见 §2）。**结论：`VERIFIED`——当前所有普通读请求的主要延迟是重复连接打开 + 全库 quick_check。**

### 1.3 每条请求为何多次打开（代码路径）

1. `routers/dependencies.py:19-20` `require_project` → `project_service.require_project` → `LocalBackend.get_project`（`apps/desktop/backend/wenyi_desktop/local_backend.py:520-571`）：为读取 manifest/title/languages 调用 `storage_for(pid, create=False)` 并 `load_manifest()`，然后 `close()`；这是第 1 次打开。
2. 路由处理函数再取 storage：`read_storage_for(pid)`（`local_backend.py` 由 `main.py:288` 绑定为 `backend.storage_for(pid, create=False, upgrade=True)`）或 `storage_for(pid)`（`create=True`）：第 2 次打开；`upgrade=True` 会在连接上执行 `CREATE INDEX IF NOT EXISTS`（已存在时为 no-op，但仍在 quick_check 之后）。
3. `GET /projects/{pid}`（`routers/projects.py:128-156`）在自身 `load_manifest` 后再调用 `chapter_summaries(project)`（`routers/dependencies.py:54-58`）→ `LocalBackend.chapter_summaries`（`local_backend.py:1175-1184`）再开一次 store：第 3 次。
4. `GET /projects`（`local_backend.py:573-591`）对每个项目调用 `get_project`，每项第 1 次打开；3 个项目共 3 次。
5. `POST /projects/{pid}/resume`：路由 `require_project` + `project_write` 前后 `require_project`/storage 等，实测 4 次 quick_check（详见 [TRANSLATION_RESUME_PERFORMANCE.md](../performance/TRANSLATION_RESUME_PERFORMANCE.md)）。
6. SQLite 每线程连接缓存（`sqlite.py:134-166`）只在同一 `SqliteStorage` 实例内生效；`LocalBackend.storage_for` 每次返回新实例（`local_backend.py:357-388`），所以缓存不跨请求；多线程请求（FastAPI 同步路由在线程池）也不共享连接。

---

## 2. SQL 查询画像（`sql_query_profile.json`，单次顺序请求，SQLite trace 回调）

| 端点 | P1 SQL 条数 / distinct / manifest 读取次数 | P2 | P3 |
| --- | --- | --- | --- |
| `GET /projects/{pid}` | 14 / 5 / 4 | 14 / 5 / 4 | 14 / 5 / 4 |
| `GET …/chapters` | 11 / 5 / 3 | 11 / 5 / 3 | 11 / 5 / 3 |
| `GET …/chapters/{ci}`（最大章节） | 16 / 6 / 3 | 16 / 6 / 3 | 16 / 6 / 3 |
| `GET …/chapters/{ci}/window` | 15 / 7 / 3 | 15 / 7 / 3 | 15 / 7 / 3 |
| `GET …/stats` | 12 / 5 / 2 | 12 / 5 / 2 | 12 / 5 / 2 |
| `GET …/workflow` | 9 / 4 / 2 | 9 / 4 / 2 | 9 / 4 / 2 |
| `GET …/review/runs` | 15 / 6 / 2 | 15 / 6 / 2 | 21 / 8 / 2 |
| **`GET …/review/runs/{rid}`** | **113 / 59 / 53** | **77 / 41 / 35** | **45 / 25 / 19** |
| `GET …/glossary/terms/page` | 10 / 5 / 2 | 10 / 5 / 2 | 10 / 5 / 2 |
| `GET …/events` | 7 / 4 / 2 | 7 / 4 / 2 | 7 / 4 / 2 |

- 普通路由 SQL 条数很少（7–16），业务查询本身轻量；`BEGIN`/`ROLLBACK` 各 2–5 次是 `state_lock`/publication 事务等（读路径无长写事务；具体 `SqliteStorage.state_lock` 使用 `SAVEPOINT`/`_mutex`）。
- **`review/runs/{rid}` 存在 N+1 式重复读**：`review_items`（`packages/core/wenyi_core/review/presentation.py:76` 起）对每个引用章节调用 `storage.load_chapter(ci)`（`location()` 内的 `chapters` 只按 chapter 去重），而 `SqliteStorage.load_chapter` 每次都 `read_artifact("manifest.json")`（`storage/sqlite.py:1037-1045`）。P1 的 1 个 review 有约 53 个被引用章节 → 53 次 manifest 读取；总 SQL 113 条。P3 虽只 17 章，按 19 次 manifest 读取（含 evidence/issue 多次调用去重后）。
- 重复读取 manifest 也出现在 `get_project`→`load_manifest` 链及 `require_project` 中；P1 project_detail 14 条 SQL 中 4 次读 manifest（3 个连接各 1 次 + `chapter_summaries` 路径/重复 `get_project` 调用）。
- **无证据表明普通端点存在 N+1 查询**；只有 review 明细的 manifest 重读是本次实测确认的 N+1 样式问题。`glossary/terms/page` 当前 SQLite 实现会在 `list_terms_page` 读术语（样本 2.1k–4.7k 行）并返回 50 条分页，但耗时与 2 次 quick_check 基本一致（额外 <10ms）；大规模术语库（>50k）未测（`UNKNOWN`）。

---

## 3. 锁、并发与序列化（`concurrency_bench.json` / `concurrency_bench_noquickcheck.json`）

| 测试（P2，3 轮范围） | 1 并发 | 2 并发（墙钟） | 4 并发（墙钟） |
| --- | ---: | ---: | ---: |
| `GET …/chapters`（真实） | 853.8–858.7 ms | 1,728.5–1,789.5 ms | **3,450.9–3,546.0 ms** |
| `GET …/chapters`（lab 关闭 quick_check 模拟） | 23.5–24.3 ms | 36.7–79.1 ms | 59.7–76.2 ms |
| `GET …/review/runs`（真实） | 821.8–836.7 ms | 1,624.5–1,637.9 ms | **3,260.0–3,365.8 ms** |
| `GET …/review/runs`（模拟关闭 quick_check） | 30.5–44.2 ms | 44.3–47.2 ms | 91.5–147.1 ms |
| P1 `/chapters`（真实） | 466.6–518.1 ms | 920.3–975.0 ms | 1,893.9–1,948.8 ms |
| P3 `/chapters`（真实） | 671.7–676.5 ms | 1,316.8–1,379.9 ms | 2,652.0–2,724.7 ms |

- **真实并发呈近似 n×单请求的串行化**，4 并发没有吞吐收益；`logs/scenario_probe.err` 等记录 `Waiting for lock ... .schema.lock held by pid=...`（`FileLockHandle` 等待信息）。这是 `.schema.lock` 包裹整个 `_open_connection`（含 quick_check）以及磁盘/CPU 竞争共同结果。
- 关闭 quick_check 的模拟下并发性能显著改善（P2 4 并发 `/chapters` 60–76ms vs 3,451–3,546ms）；但仍需在真实修复中保持完整性检查的安全语义与并发正确性（本阶段不修改代码，不把模拟当已实现收益）。
- `state_lock`/事务嵌套：源码 `sqlite.py:376-...` 使用 `_mutex` + savepoint（`SAVEPOINT state_n`）；File 后端嵌套 state_lock 无回滚（Stage 4 R-11）；SQLite 写事务 `BEGIN IMMEDIATE`。本次只读请求未出现长写事务阻塞读；未测真实多写者竞争（除并发只读测试）。Stage 4 Q-DB-07/08（PG 锁/死锁）仍 `UNKNOWN`（无 PG）。

---

## 4. 写入路径与 WAL（`sqlite_write_bench.json`，对 lab 副本写入）

| 项目 | 新实例预热后 `log_event` P50（10 次） | `save_chapter`（最后章节，23–30 段，3 次） | `save_manifest` | 探测后 WAL 大小 |
| --- | ---: | --- | ---: | ---: |
| P1 | 2.08 ms（范围 1.87–2.94） | 5.11 / 3.10 / 2.95 ms | 0.63 ms | 234,872 B |
| P2 | 2.04 ms（1.89–2.90） | 3.53 / 2.93 / 2.95 ms | 0.63 ms | 197,792 B |
| P3 | 2.08 ms（1.88–2.97） | 2.82 / 3.14 / 2.94 ms | 0.62 ms | 177,192 B |

- 在已打开连接上，小事件/小章节写入为毫秒级，不是 5–6 秒延迟主因；本测试写入的是每项目最后一个小章节（23–30 段），**大章节（数百 KB、数百/千段）整章回写与并发写锁竞争未测**（`UNKNOWN`），HDD/低速盘及 `synchronous=FULL` 下的延迟未测。
- SQLite 设置：`journal_mode=WAL`、`synchronous=FULL`、`busy_timeout=5000`（源码 `sqlite.py:187-194`）；WAL 在读多写少下读不阻塞写，但本次并发读的瓶颈在 `.schema.lock` 的 quick_check 而非 WAL 读锁。WAL 增长/checkpoint 长期行为未做长时间运行测试（`UNKNOWN`）。
- 备份/恢复、WAL 文件拷贝风险详见 [BACKUP_AND_RESTORE_VALIDATION.md](../reliability/BACKUP_AND_RESTORE_VALIDATION.md)（由并行专项实测补充）。

---

## 5. PostgreSQL / Redis / File 范围与阻塞

- **PostgreSQL**：本机无隔离 PG 可用（`psql` 不存在、Docker 服务 `com.docker.service` 停止且 daemon 不可连接），本次**未执行**任何 PG 实测。静态事实（未运行验证）：`apps/api/wenyi_api/db/pool.py:17-32` 使用 `psycopg_pool.ConnectionPool(min_size=1, max_size=16)`，注释说明同步核心操作直接使用、FastAPI 同步端点在线程池运行，workflow/export/assembly 锁使用专用连接（`pool.py:26-28`、`storage_pg.py:82-160,98-130`）；同步 DB 调用在异步路径中的阻塞风险、`start_job` 持 `project_write` 跨 `await enqueue`、session advisory 专用连接/跨实例重入等属于 Stage 4 `Q-DB-03/04/07/08/15` 待验证；**不得当作本次已证实**。
- **Redis**：Desktop/CLI 不使用；Web 仅用 Redis/Arq 做队列、进度/遥测、缓存/发布订阅（`apps/api/wenyi_api/queue.py`、`workers/`；详见 Stage 3 `BACKEND_COMPONENTS`/`TASK_SCHEDULING`）。本机无 Redis 服务/测试实例，未实测 TTL/过期/故障降级；Redis 不是项目状态/译文/术语/账本的持久化权威（`storage_pg`/文件/PG 才是），Redis 不可用主要影响 Web 入队/进度（具体降级行为未测）。
- **File 后端**：真实样本没有 File 项目，本次未做真实规模 File 性能；File 的锁/存储语义差异见 Stage 4 与 [STORAGE_CONTRACT_TEST_REPORT.md](STORAGE_CONTRACT_TEST_REPORT.md)（并行实测报告）。

---

## 6. 事实 / 推断 / 未知

- **事实（`VERIFIED` 本次实测）**：表 §1–§4 中 SQLite 数字（P1/P2/P3、n=10/n=3、并发 2/4、冷探针 5,788ms）、`open≈quick_check≈85–96%` 请求耗时、每请求 2–4 次打开、`review_run` 的 113/77/45 SQL 与 53/35/19 次 manifest 重读、`.schema.lock` 并发等待日志、小写入 ~2–5ms、WAL/quick_check 计时、原始样本哈希未变。
- **推断（`INFERRED`）**：上述机制在用户真实桌面应用/WebView/活动任务轮询下会叠加（前端渲染/WS 延迟未测）；复用连接/缓存 quick_check 的收益可能接近 what-if 模拟（页面 47–320ms 剩余），但具体设计需保证完整性检查不被削弱。
- **未知（`UNKNOWN`）**：PostgreSQL/Redis 全部实测项；大章节/高并发写锁/磁盘冷缓存/长稳 WAL；真实模型/前端渲染；File 真实样本性能。
