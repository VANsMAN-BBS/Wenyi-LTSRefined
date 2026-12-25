# 性能瓶颈清单与优化任务（PERFORMANCE_BOTTLENECK_INVENTORY）

> 状态：Stage 5 实测归因与优化任务提案（**只提出任务，不修改业务代码/配置/依赖/DB**）
> 基线：`main` @ `f85d2229`（2026-12-25）；优先级：P0 数据丢失/不可恢复/重复计费，P1 严重影响日常使用，P2 一般性能/维护，P3 低频/收益不确定
> 证据标记：`VERIFIED`（实测）/ `INFERRED`（静态推断）/ `UNKNOWN`（未测）/ `CONFLICTING`（矛盾）

数据源：`_wenyi_stage5_lab/benchmarks/` 及 `logs/`（详见 [REAL_PROJECT_PERFORMANCE_BENCHMARK.md](REAL_PROJECT_PERFORMANCE_BENCHMARK.md)、[DATABASE_QUERY_AND_LOCK_PROFILE.md](../database/DATABASE_QUERY_AND_LOCK_PROFILE.md)、[TRANSLATION_RESUME_PERFORMANCE.md](TRANSLATION_RESUME_PERFORMANCE.md)、[REVIEW_LOADING_PERFORMANCE.md](REVIEW_LOADING_PERFORMANCE.md)）。所有“预期收益”均为**待实现后验证的目标**，不是已实现承诺；本阶段未改任何产品代码。

---

## 1. 优先级总表（按实测证据与影响）

| 编号 | 优先级 | 问题 | 主要受影响操作 | 当前实测摘要 | 建议批次（Stage 4） | 证据强度 |
| --- | --- | --- | --- | --- | --- | --- |
| PB-01 | **P1（最高，体感主因）** | 每 API 请求打开 2–4 个新 `SqliteStorage` 连接，每次对 55–90MiB DB 执行全库 `PRAGMA quick_check`（约 186–355ms/次），并在 `.schema.lock` 上串行化 | 几乎全部页面与 API（项目列表/详情、章节、精读、审校、术语、导出、事件、续翻入队） | 单 API P2 0.81–1.27s，其中 85–96% 为 open/quick_check；P2 审校页 P50 4.15s / 冷链 5.79s；4 并发 ≈ 4× 单请求；lab 模拟关闭 quick_check 后页面 P50 47–320ms | B1（止血）/B2（连接与完整性策略） | 实测 + 源码 |
| PB-02 | P1（PB-01 修复后的次级主因） | `review_items` 逐章节 `load_chapter`，每次重新读取/解析 `manifest.json`（N+1 manifest 读取） | 打开具体 Review 详情（`/review/runs/{rid}`）、审校页 | `/review/runs/{rid}` SQL 113/77/45 条，manifest 读取 53/35/19 次（P1/P2/P3）；无 quick_check 模拟下审校页仍 153–260ms | B1/B2（与 PB-01 协同） | 实测（SQL trace）+ 源码 |
| PB-03 | P1（用户体验，浏览器指标待测） | Review API 载荷重复/全量（`/review/runs` 每项完整 result，`/review/runs/{rid}` items 无分页，单响应 0.84–3.11MB） | 审校页首屏、切换 run、前端解析/渲染 | `/review/runs` 0.43–1.50MB；`/review/runs/{rid}` 0.84–3.11MB；无 quick_check 模拟下审校页剩余 153–260ms（in-process，含 Python JSON 解析） | B1/B2（API 摘要/分页）+ B6（前端按需加载/虚拟化） | 实测载荷/耗时 + 浏览器渲染 UNKNOWN |
| PB-04 | P1 | 续翻入队/工作流启动路径重复打开/读取；策略重建/摘要校验在首 Provider 请求前耗时 | 点击“继续翻译/续翻”、错误恢复、旧项目升级后继续 | 入队 API P2 1.73s（4 次 quick_check 1.65s）；core 到首请求 P2 1.39s、P1 0.85s（含 0.63s quick_check+摘要/策略路径）；第 1 次调用为 `synopsis.chapter` | B1（重复打开/缓存语义）/B2/B3（生命周期） | 实测（真实副本）+ cProfile |
| PB-05 | P2 | 前端查询瀑布/轮询分散；活动任务时 3–5s 轮询叠加 quick_check；`chapterIssues` 缺失效 | 审校/进度/精读页在任务运行中的流畅度、切换页面 | 页面查询组合/依赖已源码确认；样例为 completed 无轮询，活动任务时未测 | B6（协议/轮询/失效注册表） | 源码推断 + 页面实测组合；轮询 UNKNOWN |
| PB-06 | P2 | 大章节整章回写、`synchronous=FULL`、WAL checkpoint/增长未知 | 翻译批保存/人工编辑/自动修复保存 | 小章节写入 2.8–5.1ms、小事件 ~2ms；大章节/高并发写未测 | B2（存储契约）/B3（保存模型） | 小写入实测；大章节 UNKNOWN |
| PB-07 | P2（Web 保留时） | PostgreSQL 连接池等待/长事务/session 锁/同步 DB 调用；`start_job` 持 `project_write` 跨 `await enqueue` | Web 多用户/多任务并发 | **未实测**（无隔离 PG；Docker 停止） | B2/B3（条件） | 静态 Stage 4；UNKNOWN |
| PB-08 | P2 | 每数据库执行/元数据操作（`load_usage`/`record_timing`/多次 `load_manifest`）在测试/续翻路径重复；ThreadPool 工作线程各自开连接触发额外 quick_check | 续翻前置、任务收尾 | P1 cProfile：3 连接 quick_check 0.632s；`load_usage` 3 次 0.207s；`record_timing` 0.237s；`load_manifest` 5 次 0.202s（profiler 累计，重叠） | B1/B2 | 实测 profile |
| PB-09 | P2 | Desktop workflow 无全局并发上限（TD-13），多项目并跑时多进程 × SQLite 连接/quick_check 放大 | 多项目同时续翻/翻译 | 静态代码确认 `local_runtime.py:242-272`；本次未并发跑真实 workflow（UNKNOWN） | B3（调度配额，Stage 4） | 静态 |
| PB-10 | P3 | File 后端路径/锁细节；术语大表搜索；Redis 降级；本地化/大列表渲染 | CLI/大术语库/Web 降级/极端 UI | 真实样本未覆盖（UNKNOWN） | B2/B5/B6 | 未测 |

---

## 2. 优先优化任务卡（可直接交给后续 Agent；每项 14 字段）

### PB-01 消除每请求重复连接与全库 quick_check（P1，主因）

1. **问题编号**：PB-01。
2. **影响的用户操作**：项目列表/详情/切换、章节目录/打开/精读、审校页/详情、术语页、导出页、事件页、续翻入队点击等几乎所有交互。
3. **当前测量结果**：`sqlite_open_bench.json` 单次 quick_check P1 186ms / P2 355ms / P3 299ms；`api_decompose.json` 普通请求 2 次 open（quick_check 占 85–96%），`/projects/{pid}` 与 `/projects` 3 次，`POST /resume` 4 次；P2 审校页 P50 4,150ms/P95 4,470ms，冷 workspace API 链 5,788ms；并发 4 请求 ≈ 4× 单请求（`concurrency_bench.json`）；lab 模拟关闭 quick_check 后页面 P50 47–320ms（`scenario_benchmark_n10_*_noquickcheck.json`，仅为归因模拟，不是修复结果）。
4. **根因**：`LocalBackend.storage_for` 每次构造新 `SqliteStorage`（`apps/desktop/backend/wenyi_desktop/local_backend.py:357-388`）；`require_project`→`get_project` 打开 store 读 manifest（`:520-571`）；路由又取 `read_storage_for`/`storage_for`（`apps/desktop/backend/wenyi_desktop/main.py:288`；例 `routers/projects.py:128-156`）；`chapter_summaries` 第三次打开（`local_backend.py:1175-1184`、`routers/dependencies.py:54-58`）。`SqliteStorage._connection` 每次新连接在 `.schema.lock` 内 `_open_connection`→`_check_database_integrity`→`PRAGMA quick_check`（`storage/sqlite.py:134-166,174-201,276-316`）；连接缓存仅实例内/线程本地，不能跨请求复用。并发在 `.schema.lock` 串行（日志 `Waiting for lock`）。
5. **证据**：上述 JSON/日志与源码行；原始样本哈希未变。
6. **涉及源码**：`apps/desktop/backend/wenyi_desktop/{local_backend.py,main.py}`；`packages/core/wenyi_core/storage/sqlite.py`；`packages/backend/wenyi_backend/{routers/dependencies.py,routers/projects.py,routers/chapters.py,routers/review.py,routers/configuration.py,project_service.py,job_service.py}`；`packages/backend/wenyi_backend/context.py`（`storage_for`/`read_storage_for` 注入）。
7. **推荐优化方式（两阶段，需设计/批准）**：
   - 阶段 1（行为保持、低风险）：同一 HTTP 请求复用一个 `SqliteStorage`/连接；`require_project` 优先用 catalog 轻量状态（参考 `catalog_project` 的注释 `local_backend.py:510-518`），仅在真正需要 manifest 的路径才读取；`project_write`/`start_job` 不重复 `get_project`；`chapter_summaries`/`get_project` 共享同一次打开/已读 manifest；避免 `_upgrade=True` 在每请求重复设置索引/WAL。
   - 阶段 2（策略决策）：把“每连接全库 quick_check”改为有完整性保证的低频/版本化/后台检查或启动检查+连接复用，明确损坏检测和恢复契约（保留损坏信号、启动/升级时检查、可选快速校验），并与 SQLite 多进程/写者/WAL/备份恢复联动；不得简单删除检查。
   - 额外：评估跨请求/跨线程连接池（注意 SQLite 线程/事务语义）、per-request cache、在 `LocalBackend.get_project` 使用 mtime/尺寸/版本轻量验证而非每次完整打开。
8. **预期收益（目标，待实测）**：目标将普通读 API P50 从 0.44–1.27s 降到接近业务/序列化下限（what-if 模拟显示页面 P50 可达 47–320ms；实际修复需实测）；页面首屏 2–4s 级问题消除；并发不再线性排队。**不承诺具体数值**，须在 B0 基线后测量改进并保留完整性测试。
9. **可能副作用**：缓存连接/manifest 可能与并发写/多进程修改不同步；完整性检查降低频率可能延迟损坏发现；共享连接跨线程/异步线程池的事务/锁语义风险；`get_project` 轻量状态可能缺少 manifest 标题/语言（需保留按需读）；跨后端（File/SQLite/PG）契约差异。必须保持 `Storage` 三端一致性与现有测试语义。
10. **复杂度**：中–高（阶段 1 中；阶段 2 中–高，需 ADR/安全审阅）。
11. **回归测试**：`test_storage_injection.py`/`test_locks_contract.py`/`test_sqlite_storage.py`/`test_file_storage.py`/`test_backend_boundaries.py` 及 API 路由/E2E；新增：单请求连接/quick_check 次数断言、并发锁/损坏检测/多进程写者测试、迁移/回滚测试、Golden 响应不变；性能基准（本 lab 脚本可复用）。
12. **验收标准**：同一请求连接打开次数满足明确上限（建议 1 次，写/只读分离时 ≤2）；无业务行为/响应字段/排序变化；quick_check 新策略的损坏检测用例通过（损坏库仍能拒绝并给可操作错误）；并发 4 请求墙钟不呈 n× 线性或达到约定目标；页面/端点基准相对基线达到用户批准阈值（B0 后定）。
13. **是否需要数据库迁移**：通常不需要；若引入持久化校验状态/连接池元数据，需可空增量迁移 + 回滚方案（不删旧数据）。
14. **是否需要用户批准**：是（涉及完整性检查策略、连接生命周期与性能门禁；在 B1/B2 授权后实施）。D-04/Web 相关另计。

### PB-02 修复 Review 投影 N+1 manifest 读取（P1，次级）

1. **问题编号**：PB-02。
2. **影响用户操作**：打开 Review 详情/审校工作台（`/review/runs/{rid}`）。
3. **当前测量结果**：`sql_query_profile.json`：`review/runs/{rid}` SQL 113/77/45 条、manifest 读取 53/35/19 次（P1/P2/P3），约 50–120ms 额外（真实 P50 审校详情 P1 533ms vs stats 443ms；无 quick_check 模拟下审校页仍 153–260ms）。
4. **根因**：`review_items`（`packages/core/wenyi_core/review/presentation.py`）的 `location()` 逐章 `storage.load_chapter(ci)`；`SqliteStorage.load_chapter` 每次 `read_artifact("manifest.json")`（`storage/sqlite.py:1037-1045`）；无 manifest 缓存/批量章节读取。
5. **证据**：SQL trace JSON、源码行；批注：章节缓存 `chapters` 只按 chapter 去重，故约等于“引用章节数”次 manifest 读取。
6. **涉及源码**：`packages/core/wenyi_core/review/presentation.py`；`packages/core/wenyi_core/storage/{sqlite.py,file.py,protocol.py}`；`packages/backend/wenyi_backend/routers/review.py`。
7. **推荐优化方式**：`review_items`/应用层一次加载 manifest（或 `load_chapters` 批量/受控缓存），`location()` 使用已加载章节；`SqliteStorage.load_chapter` 可接受已读 manifest 或使用 reader 投影；与 PB-01 的存储复用协同。保持 Cross-backend 与 evidence/location 语义完全一致。
8. **预期收益（目标，待实测）**：消除 19–53 次重复 manifest 读取/解析；目标减少审校详情数十至百毫秒（在 PB-01 修后更显著）；不改变输出内容/顺序。
9. **副作用**：缓存失效（章节写入后需失效/读取最新 manifest）；大章节/所有章节一次加载的内存峰值；三后端实现差异；不要破坏 lazy loading/大书内存边界。
10. **复杂度**：中。
11. **回归测试**：`test_review_*`、`test_routing_resume.py`、`test_review_autofix.py`；新增 SQL 条数/读取次数断言、issue 位置/evidence 等价 fixture（含 replay/historical run）、跨后端（File/SQLite）对比。
12. **验收标准**：同一 `/review/runs/{rid}` 的 manifest 读取 ≤1（或与章节数无关的常数）；响应 JSON 与基线等价（忽略字段顺序）；无新增 N+1 SQL；性能基准回归通过。
13. **是否需要数据库迁移**：否（内部读取方式优化）。
14. **是否需要用户批准**：是（B1/B2 批次内）。

### PB-03 Review API 载荷瘦身与前端按需加载（P1/P2）

1. **问题编号**：PB-03。
2. **影响用户操作**：Review 页面首屏/切换 run/浏览 issue；大项目审校页响应与渲染。
3. **当前测量结果**：`endpoint_benchmark_n10.json` `/review/runs` P1 1,077,247B/P2 432,203B/P3 1,495,774B；`/review/runs/{rid}` P1 2,356,907B/P2 839,797B/P3 3,111,323B；无 quick_check 模拟下审校页剩余 153–260ms（in-process 含客户端 Python JSON 解析）。浏览器 JS 解析/React 渲染/DOM 未测（`UNKNOWN`）。
4. **根因**：`_review_run`（`packages/backend/wenyi_backend/routers/review.py:29-49`）同时返回完整 `result` 与顶层 `issues/changes/autofix(records)`；`/runs` 对每个历史 run 读取 `result.json`+`autofix/index.json`（`:99-110`）；`/runs/{rid}` 追加全量 `items`（`:113-120`；`review_items` 每项含 `issue/changes/publications/location/evidence` 全部文本）；`ReviewPage` 先拉全量列表再拉全量详情（`packages/ui/src/features/review/ReviewPage.tsx:34-57`）。
5. **证据**：实测响应字节/耗时/SQL；源码行。
6. **涉及源码**：`packages/backend/wenyi_backend/routers/review.py`、`packages/core/wenyi_core/review/presentation.py`；`packages/shared-schema`（DTO 生成）、`packages/ui/src/features/review/{ReviewPage.tsx,ReviewIssues.tsx,ReviewActivity.tsx,reviewData.ts}`、API types。
7. **推荐优化方式**：`/review/runs` 返回摘要 DTO（id/status/created_at/summary/计数；不返回完整 result/autofix records）；`/review/runs/{rid}` 的 `items` 分页或拆分（issues/changes/evidence 按需/游标），避免同一数据在 `result` 与 `items` 重复；保留旧字段兼容期或新版本端点；前端请求摘要列表、按选中 run 加载 item 页面/虚拟列表。
8. **预期收益（目标，待实测）**：首屏载荷目标降低一个数量级（P3 列表/详情从 1.5MB/3.1MB 级大幅下降，需实测）；浏览器解析/渲染改善；服务端序列化时间下降。不要承诺兆字节/毫秒变化，须在 PB-01 修复后结合浏览器基准测量。
9. **副作用**：API 契约/生成类型/前端多处改动；旧客户端/历史 run 兼容；分页后导出/打印/审校完整性依赖变化；需保留全部问题可见性/筛选/详情（不能丢证据文本）；`result` 兼容字段维护窗口。
10. **复杂度**：中–高（跨后端 DTO + 前端 + 契约测试）。
11. **回归测试**：契约生成检查（`pnpm check:schema` 类）、Review API 响应快照/字段兼容、前端单元/Playwright mock E2E（打开 run、分页/筛选、定位 evidence、空/大列表）、性能基准（响应字节、JS parse/DOM 指标用真实浏览器）；历史 run/旧字段兼容测试。
12. **验收标准**：列表响应只含摘要且大小与 run 数线性但单条小；详情按页加载且所有 issue/evidence 可访问；前端全部审校功能回归通过；浏览器性能/请求峰值相对基线改善（阈值由 B0/B6 确定）；旧字段兼容窗口内旧客户端不崩。
13. **是否需要数据库迁移**：否（API/投影层；若加索引/缓存则按 B2 规则）。
14. **是否需要用户批准**：是（涉及 API 契约/前端改动，B6 需另批准；后端摘要可先行）。

### PB-04 续翻入队/启动路径重复打开与前置重建（P1）

1. **问题编号**：PB-04。
2. **影响用户操作**：点击“继续翻译/续翻/错误恢复后继续”；旧项目升级或策略变更后的续翻。
3. **当前测量结果**：`resume_api_bench_n3.json`: P1 0.96–1.00s / P2 1.73–1.74s / P3 1.34–1.37s，均 4 次 quick_check（占 0.87–1.65s）；`resume_prep_bench_n3.json`: Orchestrator 到第一条 Fake 请求 P1 0.84–0.93s / P2 1.39–1.43s / P3 1.24–1.26s，首次调用 `synopsis.chapter`；P1 profile 3 个线程连接 quick_check 0.63s + `_rebuild_analysis`/摘要/tiktoken 约 0.6s。
4. **根因**：`POST /resume`（`routers/projects.py:249-264`）→ `require_project` 打开 store 读 manifest → `project_write`（`project_service.py:39-53`）前后再次 `require_project`/打开 storage → `enqueue`；worker 启动 `Orchestrator.run` 又打开新连接（线程/进程）与 `translation_revision`→`_rebuild_analysis`/`ensure_understanding`（`preparation.py:281-336`、`book_understanding.py:67-200`）；tiktoken 摘要重算与 `load_usage`/`record_timing` 等额外打开。测试 Config 与样本策略指纹不同触发重建分支；同策略真实项目路径可能更短（未测）。
5. **证据**：两份 JSON、P1 cProfile、源码行；未调用真实 Provider。
6. **涉及源码**：`packages/backend/wenyi_backend/{routers/projects.py,project_service.py,job_service.py}`；`apps/desktop/backend/wenyi_desktop/{local_backend.py,local_runtime.py,workflow_child.py}`；`packages/core/wenyi_core/pipeline/{orchestrator.py,prepare/preparation.py,prepare/book_understanding.py,run/runtime_usage.py,run/language_policies.py}`；`storage/sqlite.py`；`llm/usage.py`/`timing.py`。
7. **推荐优化方式**：续翻入队复用一次 `require_project`/storage 与已读 project/manifest；将 `project_write` 锁检查和需要的数据一次读取；worker 起首连接与 `ensure_understanding` 复用同一连接/避免每线程重复 quick_check；对“策略未变且摘要/缓存有效”跳过全量 `ensure_chapter_digests`/重建（保持缓存身份与重算规则）；tiktoken 编码惰性/缓存复用；`load_usage`/`record_timing` 减少冗余打开。需保持 resume 恢复正确性（检查点、usage、策略重建语义）。
8. **预期收益（目标，待实测）**：目标入队 API <0.1–0.2s（去除 3–4 次 quick_check 后）+ core 前置降到百毫秒级（若摘要/策略命中）；总计首 Provider 请求前等待目标显著低于 1s（非承诺，需修复后测）；同时保留策略/缓存正确性。
9. **副作用**：缓存/策略命中判断错误会漏重建分析/摘要（影响翻译质量/缓存身份）；锁检查复用可能放过并发写者；worker 线程连接复用要注意 SQLite 线程/WAL 语义；usage/计时记录时序不能丢。
10. **复杂度**：中–高。
11. **回归测试**：`test_runtime_usage.py`、`test_language_policy_resume.py`、`test_book_understanding.py`、`test_preparation.py`、`test_orchestrator_*.py`；新增：API 入队连接计数/锁互斥测试、续翻中断/恢复场景（含策略变更与不变）、首 Provider 调用时间基准（FakeClient 哨兵）、缓存身份 golden；usage 崩溃注入。
12. **验收标准**：入队路径连接/quick_check 次数在约定上限内；续翻恢复不丢失待译章节/不重复计费（usage 回归通过）；策略变化时仍正确重建、未变时不重建（缓存命中验证）；首 Provider 请求前耗时有前后基准对比并达到用户阈值；三后端/锁测试通过。
13. **是否需要数据库迁移**：否（可能新增缓存元数据时只增可空字段/版本化，按 B1/B2）。
14. **是否需要用户批准**：是（B1/B2/B3 授权；策略/缓存行为变更需单独确认）。

### PB-05 前端查询瀑布、轮询与失效注册表（P2）

1. **问题编号**：PB-05。
2. **影响用户操作**：审校/进度/精读/术语/导出/事件页在任务运行中与切换页面时的响应、请求峰值、陈旧视图（`chapterIssues`）。
3. **当前测量结果**：页面查询组合实测（无任务轮询）见场景表；活动任务时 3–5s 轮询与 WS 叠加的浏览器耗时未测（`UNKNOWN`）；代码证据 `projectQuery.ts:14-48`、`ProgressPage.tsx:21-42`、`ReviewPage.tsx:34-57`、`ProofreadingPage.tsx:19-26`、`ws.ts:40-52`、`projectQuery.ts:6-11`（`chapterIssues` 不在 snapshotKeys）。
4. **根因**：页面挂载依赖链（project→chapters/stats/window；review-runs→review-run）与各页分散 `refetchInterval`（19 处）未统一；WS 失效表与轮询并存；每个轮询请求触发服务端 2–3 次 quick_check（PB-01），放大为持续卡顿。
5. **证据**：场景实测、源码行；浏览器未测。
6. **涉及源码**：`packages/ui/src/{lib/projectQuery.ts,lib/ws.ts,features/progress/*,features/review/*,features/proofreading/*,features/glossary/*,features/export/*,features/events/*}`；`packages/shared-schema`；后端 WS/事件路由。
7. **推荐优化方式**：类型化 query-key 工厂 + 单一“事件→失效/轮询策略”注册表（Stage 4 ADR-S4-12）；任务完成/恢复时一次性 refetch 所需 snapshot；WS 首帧/游标补齐替代重复轮询；补齐 `chapterIssues`；高成本页面减少首屏并发请求数量/延迟加载非关键数据；大列表虚拟化/分页（结合 PB-03）。
8. **预期收益（目标，待实测）**：任务运行时请求数/延迟峰值下降、陈旧视图消除；在 PB-01 修后进一步改善；具体需 Playwright/浏览器指标（请求数、长任务、交互延迟）测量。
9. **副作用**：缓存失效错误导致陈旧数据；WS/轮询兼容窗口；旧字段/旧 query key 需别名；E2E mock 行为变化；不要引入新状态库/大依赖。
10. **复杂度**：中。
11. **回归测试**：Playwright mock API/WS（完成/恢复/重连/回填、术语 M:N/覆盖、错误 code）、`test:frontend-boundaries`、两端 typecheck/build、请求峰值/列表基准、`chapterIssues` 回归。
12. **验收标准**：活动任务期间按注册表只重新获取必要查询；页面完成/恢复后 snapshot 正确刷新（含 chapterIssues）；请求数/交互延迟相对 B0 基线改善并达到用户阈值；Web 鉴权/WS 重连旧字段兼容。
13. **是否需要数据库迁移**：否。
14. **是否需要用户批准**：是（B6；Web 保留/D-04 相关另批）。

---

## 3. 其他优化候选（简卡，均待批准）

| 编号 | 问题/建议 | 当前证据 | 预期/目标（待测） | 复杂度 | 批次 |
| --- | --- | --- | --- | --- | --- |
| PB-06 | 大章节整章回写/大事务/synchronous=FULL/WAL checkpoint；评估段落级/增量写或异步化、批量提交 | 小章节 `save_chapter` 3–5ms，写操作实测非主因；大章节/高并发写 `UNKNOWN` | 先建 B0 基准，再决定是否需要改保存模型（TD-10/22） | 中–高 | B2/B3 |
| PB-07 | PostgreSQL 连接池/同步 DB 调用/session 锁/`start_job` 持 `project_write` 跨 await | **未实测**（无 PG；静态 Stage 4 Q-DB-03/04/07/08/15） | 需隔离 PG+Redis 后按 Q-DB 计划测量；不可用当前证据驱动大改 | 中–高 | B2/B3（若 Web 保留） |
| PB-08 | 续翻/任务收尾中 `load_usage`/`record_timing`/`load_manifest` 重复读取；worker Engine 连接隔离 | P1 cProfile 累计；代码 | 与 PB-01/PB-04 合并实施；目标减少冗余连接/解析 | 中 | B1/B2 |
| PB-09 | Desktop workflow 无全局并发上限（TD-13）/每子进程连接 | `local_runtime.py:242-272`；未压测多 workflow | B0 用临时数据根 N=1/2/4/8 压测后加全局/每存储配额与关停上限（Stage 4 B3） | 中 | B3 |
| PB-10 | 术语库大表分页/搜索（SQLite 读全量术语后 Python 过滤；PG `q` 搜索未用索引） | 样本 2.1k–4.7k 术语；单页耗时与 2×quick_check 基本相同；50k 未测 | 大规模基准后决定索引/FTS/分页下推；与 B4 术语独立化合并 | 中 | B4/B2 |
| PB-11 | File 后端/CLI 性能与锁契约差异、Redis 降级、浏览端大列表渲染 | 真实样本无 File；Redis/PG 未测 | 先契约/基准，再做针对性修复 | 低–中 | B2/B5/B6 |
| PB-12 | 提供长期可用的测试内观测/性能基线（不是仅临时脚本） | 当前 lab 脚本在仓库外；B0 测试基础设施在 Stage 5 由测试专项建立 | 后续把关键基准纳入 B0/CI（仅报告/按批准阻断） | 低–中 | B0/B7 |

---

## 4. 最值得优先实施的五项性能优化（直接回答）

1. **PB-01**：同请求连接/存储复用 + 去除重复打开 + 重新设计全库 quick_check（证据最强、直接覆盖 5–6 秒主因；P1）。
2. **PB-02**：消除 `review_items`/`load_chapter` 的 N+1 manifest 读取（修复 quick_check 后的次级后端成本）。
3. **PB-03**：Review API 摘要/分页与前端按需加载（降低 1–3MB 载荷及解析/渲染成本）。
4. **PB-04**：续翻/启动路径重复打开与策略重建/摘要校验/tiktoken 成本（针对断点续翻体感；保持缓存身份正确）。
5. **PB-05**：前端统一查询失效/轮询与页面瀑布优化（结合生产任务运行时的真实浏览器基准；B6）。

> 这些不是本阶段已实施的改动；需要用户批准 B0/B1/B2（以及 B6 若动前端）后按 `maintenance/planning/implementation-roadmap/REFACTORING_BATCHES.md` 执行并重新测量。预期收益均为目标，验收以实测前后对比为准。
