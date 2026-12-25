# 用户体感 5–6 秒延迟专项审计（USER_PERCEIVED_LATENCY_AUDIT）

> 状态：Stage 5 实测专项审计（真实项目副本 + 隔离 lab；未修改正式业务代码/配置/依赖/DB，未调用付费模型）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（本次实测）/ `INFERRED`（静态推断）/ `UNKNOWN`（未测）/ `CONFLICTING`（矛盾）

本文直接回答“为什么很多看似简单的操作需要 5–6 秒甚至更久”。数字来自 `_wenyi_stage5_lab/benchmarks/` 的实测（P1/P2/P3 真实项目副本，详见 [REAL_PROJECT_PERFORMANCE_BENCHMARK.md](REAL_PROJECT_PERFORMANCE_BENCHMARK.md)）；用户体感只作为症状线索，不作为服务端耗时证据。

---

## 1. 一句话结论

**主因不是正文/译文数据量大，也不是 SQL 慢查询或前端渲染本身，而是每个 API 请求都会新建 2–4 个 SQLite 连接，每次连接对 55–90 MiB 的 `state.sqlite3` 执行完整 `PRAGMA quick_check`（单次约 0.19–0.40 秒，随 DB 体积增长），并且这些检查在 `.schema.lock` 上串行化；一个页面并发的多个查询叠加后，4–6 秒的等待就成为常态。**（`VERIFIED`：见 §2/§3 实测与 §4 源码）

---

## 2. 哪些用户操作确实存在 5–6 秒或更高延迟？

| 操作 | 项目规模 / 场景 | 实测（ms） | 证据 |
| --- | --- | ---: | --- |
| 打开审校页（首次加载，冷 workspace/新进程） | P2（DB 90.0 MiB）：project → workflow → chapters → stats → review/runs → review/run 顺序链 | **5,788.1 ms** | `cold_probe.py` / `logs/cold_probe_P2.txt`（`VERIFIED` 本次 harness） |
| 审校页（预热缓存，真实 UI 查询组合） | P2：P50 4,150.1 / P95 4,469.6；P3 3,343.0 / 3,453.4；P1 2,325.6 / 2,450.9 | 2.3–4.5 s | `scenario_benchmark_n10_P1_P2_P3.json` |
| 人工精读章节页 | P2 P50 3,709.0 / P95 3,796.4；P3 2,867.8 / 2,892.7；P1 2,013.0 / 2,071.0 | 2.0–3.8 s | 同上 |
| 进度页 | P2 P50 3,326.2 / P95 3,381.2；P3 2,560.4 / 2,603.7；P1 1,833.6 / 1,901.8 | 1.8–3.4 s | 同上 |
| 术语页 | P2 P50 2,858.9；P3 2,237.2；P1 1,586.8 | 1.6–2.9 s | 同上 |
| 导出页 / 事件页 | P2 2,094.1 / 2,077.6；P3 1,615.1 / 1,580.9；P1 1,141.4 / 1,137.6 | 1.1–2.2 s | 同上 |
| 仪表盘（`/projects` → 首个项目详情） | 全局，P50 1,926.2 / P95 1,956.0 | ~1.9 s | 同上 |
| 单次“打开项目详情” API | P2 1,243.8 / P95 1,274.7；P3 971.4；P1 686.4 | 0.69–1.27 s | `endpoint_benchmark_n10.json` |
| 点“继续翻译”触发的同步入队 API | P2 1,729.6–1,744.4；P3 1,341.3–1,366.0；P1 958.7–1,003.8 | 0.96–1.74 s（仅入队，不含 worker 启动/模型请求） | `resume_api_bench_n3.json` |
| 断点续翻、到第一条 Provider 请求前（core 进程内） | P2 1,385–1,425；P3 1,240–1,260；P1 843–933 | 0.84–1.43 s | `resume_prep_bench_n3.json` |

> 未达到 5–6 秒的单个请求也包括：普通读 API P2 约 0.81–0.92s、P1 约 0.44–0.57s、P3 约 0.63–0.81s；但页面多个查询并发时会在线性化放大（§3.3）。
> **没有测量** 的项目/指标明确标 `UNKNOWN`：真实浏览器 React 渲染/布局、真实 WebView2 与 Tauri IPC、真实网络/防火墙/杀毒扫描开销、真实冷 OS 磁盘缓存（重启后第一次读）。

---

## 3. 逐项回答专项问题

### 3.1 哪些操作冷启动慢，哪些热缓存仍慢？（`VERIFIED` + `UNKNOWN`）

- **热缓存（OS 文件缓存已热、同进程/多次请求）仍然慢**：所有普通读 API 每次仍重复执行 quick_check，P1 约 0.44–0.49s、P2 约 0.80–0.92s、P3 约 0.63–0.71s；页面场景 P2 2.0–4.15s（§2）。因此不是“冷启动一次性成本”，而是**每次请求的固定成本**。
- **冷启动更慢**：全新 workspace/进程下 P2 审校页 API 链 5.79s（首次还会创建 review 事件/手工译文索引并做 WAL 模式转换；`cold_probe_P2`）。真实“重启操作系统后的第一次磁盘读”未做（`UNKNOWN`），预计只会比 5.79s 更高而非更低。
- **热缓存仍慢与数据大小强相关**：同操作耗时 P1 < P3 < P2，与 `state.sqlite3` 大小（54.6 / 80.9 / 90.0 MiB）排序一致（P2 > P3）。`quick_check` 原始耗时 P1 186ms、P3 299ms、P2 355ms（`sqlite_open_bench.json`）。

### 3.2 哪些延迟主要来自数据库？

**几乎全部已测 API 延迟都来自数据库连接打开时的完整性检查，而不是某条业务 SQL**（`api_decompose.json`、`sqlite_open_bench.json`）：
- P2 `/chapters`：总 837.9ms = 2 次 open 813.5ms（其中 quick_check 812.7ms）+ 剩余 24.4ms。
- P1 `/projects`：总 959.7ms = 3 次 open 905.4ms（quick_check 903.7ms）+ 剩余 54.3ms。
- P2 `/projects/{pid}`：总 1,257.6ms = 3 次 open 1,224.8ms（quick_check 1,223.7ms）+ 剩余 32.8ms。
- P2 `/review/runs/{rid}`（返回 0.84MB）总 861ms，其中两次 open/quick_check 占 ~782–800ms；业务 SQL + JSON 约 60–80ms。
- 小写入实测不是瓶颈：`log_event` P50 约 2.0–2.1ms、`save_chapter`（23–30 段章节）约 2.8–5.1ms、`save_manifest` 约 0.6ms（`sqlite_write_bench.json`）；未测大章节（数百 KB/数千段）保存，标 `UNKNOWN`。

### 3.3 哪些来自前端/网络/后端不必要工作？

- **前端/网络**：本次 harness 是进程内 ASGI + httpx，未走真实网络/浏览器，真实前端耗时 `UNKNOWN`。但已观测到的前端侧放大因素有代码依据（`INFERRED` + 部分实测响应体）：
  - 页面并发触发多个 API 查询（`ReviewPage.tsx:34-57`、`ProgressPage.tsx:26-42`、`ProofreadingPage.tsx:19-26`、`GlossaryPage.tsx:58-95`、`ExportPage.tsx:28-46`、`EventsPage.tsx:96-103`）；并发请求在服务端 `.schema.lock` 上近似线性排队（见下）。
  - `review/runs/{rid}` 响应 P3 达 3.1MB、P1 2.36MB；`review/runs` 列表 P3 1.5MB、P1 1.08MB（`endpoint_benchmark_n10.json`）；前端需传输/解析/渲染大对象，且 `ReviewPage` 在没有进入详情时也会先拉完整 `runs` 列表（每项含完整 `result`/`issues`/`changes`/`autofix`）。这部分浏览器渲染耗时未测（`UNKNOWN`），但载荷规模 `VERIFIED`。
  - 轮询：当项目 `status` 处于活动状态时，`useProjectQuery` 默认 3s、章节/审校/统计等各自 2.5–5s 轮询（`projectQuery.ts:14-48`、`ProgressPage`、`ReviewPage` 等），每个轮询请求同样触发 2–3 次 quick_check；任务运行期间会持续放大延迟（`INFERRED` 影响，机制 `VERIFIED`）。样例项目均为 `done`，不轮询；活动任务时的影响未实测。
- **后端不必要工作**：
  - `LocalBackend.get_project` 为读取 manifest 而打开整个 `SqliteStorage` 并执行 quick_check（`local_backend.py:520-571`），即使调用方只需要 catalog 级状态（对比 `catalog_project` 注释 `:510-518` 明确避免打开 store）。
  - 路由再次 `read_storage_for`/`storage_for` 打开新实例，导致同一请求重复 open（`routers/projects.py:128-156`、`routers/chapters.py:94-126`）。
  - `GET /projects/{pid}` 又调用 `chapter_summaries` → `LocalBackend.chapter_summaries` 第三次 open（`routers/dependencies.py:54-58`、`local_backend.py:1175-1184`）。
  - `ReviewRun` 详情投影 `review_items` 对每个涉及的章节调用 `storage.load_chapter(ci)`（`packages/core/wenyi_core/review/presentation.py`），而 `SqliteStorage.load_chapter` 每次都重新 `read_artifact("manifest.json")`（`storage/sqlite.py:1037-1045`）：实测 `review/runs/{rid}` 执行 113（P1）/77（P2）/45（P3）条 SQL，其中 **53/35/19 次**是重复读取 `manifest.json`（`sql_query_profile.json`）；P1 对应的 review 有约 60 章。
  - 详情/列表响应重复携带完整字段（`review/runs` 每项同时给 `issues`/`changes` 与完整 `result`；`review/runs/{rid}` 又给 `result` 与 `items`），增加载荷；代码位置 `routers/review.py:29-49,99-120`，大小实测见上。

### 3.4 是否存在多个串行步骤本可并行？

- 前端部分：`ProgressPage` 的 chapters/stats 依赖 project 查询完成（`enabled: !!project`）；`ReviewPage` 的 review-run 依赖 review-runs 的 `rid`；`ProofreadingPage` 的 chapters 依赖 project、chapterWindow 依赖 chapters，导致自然的串行瀑布。但即使并行请求，服务端 quick_check 也会在 `.schema.lock` 上串行化：
  - P2 `GET /chapters`：单请求 854ms；2 并发 1,729–1,790ms；4 并发 3,451–3,546ms（近似 n×单请求；`concurrency_bench.json`）。
  - P2 `/review/runs`：单请求 822–837ms；2 并发 1,625–1,638ms；4 并发 3,260–3,366ms。
  - lab 日志出现 `Waiting for lock ... .schema.lock held by pid=...`（`logs/scenario_probe.err` 等）。
  - 反事实关闭 quick_check 后：P2 `/chapters` 4 并发仅 60–76ms；单请求 24ms（`concurrency_bench_noquickcheck.json`）——说明**并行化本身不能解决当前主因**，先消除重复全库检查才谈并行收益。
- 后端部分：`GET /projects/{pid}` 先打开 storage 读 manifest，关闭后再调 `chapter_summaries` 再打开读统计；`POST /resume` 在一个同步路径中重复调用 `require_project` + `project_write` 内两次 `require_project` 等（见 [TRANSLATION_RESUME_PERFORMANCE.md](TRANSLATION_RESUME_PERFORMANCE.md)）；均可在同一存储/连接内合并（未来优化）。

### 3.5 哪些只需少量数据却读取了整个项目/重复读取？

- 几乎所有 API 请求即使只返回 2 字节（`/issues`、`/exports`）也会打开 2 个连接、针对整个 55–90MiB DB 执行 `quick_check`（`endpoint_benchmark_n10.json`、`api_decompose.json`）。`quick_check` 不是逻辑查询，而是对整个数据库页的 B-tree 完整性检查。
- 同一请求多次读取 `manifest.json`：`sql_query_profile.json` 显示普通路由 2–4 次，`review_run_latest` 19–53 次（N+1 样式；每个引用章节一次）。
- `/review/runs` 一次读取所有 review run 的完整 `result.json` + `autofix/index.json`（`routers/review.py:29-49,99-110`）；样本仅 1–2 个 run 所以目前数据量 0.43–1.5MB，但历史 run 增长后会线性增大。
- `/events` 一次读取/返回全部事件（`EventsPage` select 排序；`routers/events.py`），样本 127–140KB 目前不算大；P2 底层 events 记录 36k 条/20.4M 字符，但 API 只返回模型中裁剪的列表（`event limit=200` 默认路由参数），不是全量历史；`/events` 的 SQL 仍只有 7 条（`sql_query_profile.json`），**不是当前主因**。

### 3.6 是否存在数据库锁等待/连接池等待？

- **SQLite**：`.schema.lock` OS 文件锁等待已在并发场景出现（日志 `Waiting for lock`），并发 4 请求 ≈ 4× 串行耗时；WAL 读快照本身不是主要冲突点，冲突来自每次新连接在 `.schema.lock` 内执行 `quick_check` + 首次 schema 检查（`SqliteStorage._connection` `storage/sqlite.py:158-159`）。
- 无连接池：SQLite 每线程懒连接 + 每 `SqliteStorage` 实例独立；请求新建实例导致连接不重用。`SqliteStorage.close_all()` 等不涉及当前每请求长连接场景。
- **PostgreSQL 连接池**：本机没有可用隔离 PG（Docker 服务未运行、无 `postgres.exe`），本次**未实测**（`UNKNOWN`）；静态证据仅来自 Stage 4（`db/pool.py:18-31` 池大小 14/16、同步 DB 调用等）。不要将 PG 推测当作本次已证实问题。
- **Redis**：Desktop/CLI 不使用 Redis（`VERIFIED` 静态职责：Redis 仅 Web Arq/进度/缓存）；本机无 Redis 测试实例，本次未测（`UNKNOWN`）。

### 3.7 哪些延迟可简单优化，哪些需要重构架构？

| 类型 | 事项 | 说明 |
| --- | --- | --- |
| **局部优化即可覆盖主因（待批准，B1/B2）** | 同一请求复用 `SqliteStorage`/连接；消除 `require_project`/`get_project`/`chapter_summaries` 的重复打开；把全库 `quick_check` 从“每连接”改为带完整性保证的启动/缓存策略（或把完整性校验与打开连接解耦）；`load_chapter` 复用 manifest；`review_items` 复用 manifest/章节或使用 reader 投影 | 反事实模拟显示消除 quick_check 后页面 P50 降至 47–320ms；实际收益取决于完整性与并发安全设计，未实施/未测 |
| **局部优化（次级）** | `review/runs` 列表返回精简摘要、详情按需加载 issue/changes/items；分页/裁剪大数组；避免重复字段；前端避免不必要轮询/统一失效 | 在 quick_check 修复后，审校页剩余 150–320ms 与 3.1MB 载荷需进一步压测；前端渲染未测 |
| **需要结构/契约改造（B2/B3）** | 连接生命周期与锁语义统一（Ports/Unit-of-Work）；任务入队/恢复路径减少重复打开；Review/Autofix 任务状态/恢复与页面投影解耦；PostgreSQL/Web 连接池与同步 DB 调用（如保留 Web） | 属于 Stage 4 B2/B3 范围；本次不修改源码 |
| **不在当前实测证据内** | Steam 等无关软件、杀毒/磁盘故障、真实模型 TTFB、真实 WebView 渲染 | `UNKNOWN`；不要在后续优化中当作原因 |

---

## 4. 源码证据链（与测量互相对应）

1. `packages/core/wenyi_core/storage/sqlite.py:158-166`：`_connection` 在 `with self._file_lock(".schema.lock")` 内 `conn = self._open_connection()`；`:174-201` 打开后先 `_check_database_integrity(conn)` 再 `PRAGMA journal_mode=WAL`、`synchronous=FULL`；`:276-316` `_check_database_integrity` 执行 `PRAGMA quick_check`。
2. `apps/desktop/backend/wenyi_desktop/local_backend.py:357-388`：`storage_for` 每次构造新 `SqliteStorage`；`:520-571` `get_project` 调用 `storage_for(create=False)` 并 `load_manifest()` 后 `close()`；`:1175-1184` `chapter_summaries` 再开 store。
3. `apps/desktop/backend/wenyi_desktop/main.py:282-304`：`read_storage_for=lambda pid: backend.storage_for(pid, create=False, upgrade=True)`；`routers/projects.py:128-156`、`chapters.py:94-126` 等路由再次取 storage。
4. `packages/backend/wenyi_backend/routers/review.py:29-49,99-120` + `packages/core/wenyi_core/review/presentation.py:76-...` + `storage/sqlite.py:1037-1045`：review 明细投影逐章节 `load_chapter`，每次再读 manifest。
5. `packages/ui/src/lib/projectQuery.ts:14-21`、`features/progress/ProgressPage.tsx:29-42`、`features/review/ReviewPage.tsx:34-57`、`features/proofreading/ProofreadingPage.tsx:19-26,33-39`、`features/glossary/GlossaryPage.tsx:58-95`、`features/export/ExportPage.tsx:28-46`、`features/events/EventsPage.tsx:96-103`：页面查询组合/依赖/轮询。
6. `apps/desktop/backend/wenyi_desktop/local_runtime.py:242-272`：Desktop 每个 workflow 直接 `asyncio.create_task` 无全局并发上限（TD-13；本次未做多任务资源实测，`UNKNOWN`）。

---

## 5. 事实 / 推断 / 未知

- **事实（`VERIFIED` 实测）**：真实 P1/P2/P3 副本的尺寸/表计数/结构；quick_check 单次耗时（P1 186ms/P2 355ms/P3 299ms）；每请求 2–4 次打开且占时 85–96%；P2 冷审校页 API 链 5.79s、预热审校页 P50 4.15s/P95 4.47s；并发 4 请求近似 4× 串行；关闭 quick_check 的 lab 模拟下页面降至 47–320ms；样本项目均为 `done` 状态；原始样本大小/哈希 0 变化。
- **推断（`INFERRED`）**：真实浏览器渲染/WS 对账/轮询使体感延迟可能比 in-process API 更高；活动任务期间轮询叠加 quick_check 会更差；修改连接复用/完整性检查后的实际收益需实现并复测；PG/Redis 相关延迟未测。
- **未知（`UNKNOWN`）**：真实浏览器/WebView 渲染耗时、真实网络/系统盘冷缓存、真实 PostgreSQL 连接池/锁等待、真实 Redis 行为、真实模型首字节时间、长时间运行下内存/CPU 占用。
