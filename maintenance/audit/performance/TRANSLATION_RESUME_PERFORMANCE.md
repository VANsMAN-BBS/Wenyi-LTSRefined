# 断点续翻性能专项（TRANSLATION_RESUME_PERFORMANCE）

> 状态：Stage 5 实测专项报告（真实项目副本 + 隔离 lab + FakeClient 拦截首请求；**未调用任何付费/真实 Provider**，未修改业务代码）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（本次实测）/ `INFERRED`（静态推断）/ `UNKNOWN`（未测）/ `CONFLICTING`（矛盾）

---

## 1. 范围与测量设计

真实样本 P1/P2/P3 均为 `status=done` 的已完成项目，没有可直接点击的“继续翻译”。为了在不改动原始样本、不调用真实模型的前提下测量断点续翻，本专项使用两个**隔离**实验：

1. **API 入队路径（真实 Desktop HTTP 路由，Fake enqueue）**：在 lab workspace 副本中把 catalog 项目状态临时置为 `paused` 并插入一条 `paused` 的 `translation` job（只写 lab catalog；项目 `state.sqlite3` 不修改），用 `TestClient` 调用真实 `POST /projects/{pid}/resume`。为防止任务真的执行，在 lab 进程内将 `LocalRuntime.enqueue` 替换为只返回 job 身份的 stub（不修改源码/仓库；不产生模型调用）。记录完整 HTTP 路由耗时与 `SqliteStorage` 打开/quick_check 次数（`benchmarks/resume_api_bench.py`、`resume_api_bench_n3.json`）。
2. **Worker/核心到首条 Provider 请求（真实项目状态副本 + FakeClient 哨兵）**：每个 iteration 从 pristine 重新复制项目到 lab；用 `SqliteStorage` 把**最后一章**的译文清空（`target=None`、`target_before_polish=None`）并在 manifest 中把该章标为 `pending`（模拟中断后尚有未译段落；这是写 lab 副本，不触碰原始样本）；用与项目语言一致的 `Config`（`source=en,target=zh,llm.preset=fake`）和 `FakeClient(handler=...)` 运行 `Orchestrator(config, client, storage).run(source_epub)`；handler 在真正第一次 `complete()` 被调用时记录经过时间并抛出 `StopBeforeProvider(BaseException)`，因此**没有任何真实 Provider/网络请求**，测量的是“调用续翻工作流 → 发起第一条 Provider 请求之前”的耗时（`benchmarks/resume_bench.py`、`resume_prep_bench_n3.json`）。tiktoken 编码缓存指向已安装生产包内的本地缓存（避免 lab 首次联网下载这一非 Wenyi 因素）；n=3。
3. 另用 `cProfile` 对 P1 的一次运行做函数级剖析（`benchmarks/resume_profile.py`、`logs/resume_profile.txt`），说明耗时构成。

> `UNKNOWN/未测`：真实 Desktop 生产模式下 workflow 子进程启动/import 时间、Web(Arq/Redis) 入队等待与 Worker 排队、真实 Provider 的 TTFB、真实浏览器点击/轮询/WS 对账时间、恢复多章节时完整扫描所有历史 `chapters/<ci>.json` 的大规模成本（本实验仅重开一章；正文 artifacts 仅 1.6–2.4M 字符，预计远小于 review/quick_check，但未单独计全量）。

---

## 2. 实测结果

### 2.1 点击“继续翻译”的同步入队 API（`POST /projects/{pid}/resume`，n=3）

| 项目 | 耗时范围 / 中位（ms） | 其中 quick_check 次数 / 合计（ms） | 响应 |
| --- | --- | --- | --- |
| P1（54.6 MiB DB） | 958.7–1,003.8 / 984.2 | 4 次 / 868.1–909.1 | `200 {job_id, project_id, kind:"translation"}` |
| P2（90.0 MiB DB） | 1,729.6–1,744.4 / 1,736.6 | 4 次 / 1,640.9–1,653.6 | 同上 |
| P3（80.9 MiB DB） | 1,341.3–1,366.0 / 1,341.3 | 4 次 / 1,250.7–1,276.8 | 同上 |

- **入队 API 本身即需 0.96–1.74 秒，其中 88–95% 是 4 次重复的 `PRAGMA quick_check`**（`VERIFIED`）；真正同步业务（project_write 锁、job 记录、config snapshot、返回）仅约 30–90ms。
- 代码路径：`routers/projects.py:249-264`（`resume`）→ `require_project`（`local_backend.py:520-571` 打开 `SqliteStorage` 读 manifest）→ `latest_resumable_job`（catalog 查询）→ `start_job`（`job_service.py:33-81`）→ `project_write`（`project_service.py:39-53`：进入前后两次 `require_project` + 打开 storage 获取非阻塞 lock）→ `admit_job` → `enqueue`（本实验 stub）。`require_project` 的 manifest 读取和 `project_write` 的锁/再次检查分别触发新的 `SqliteStorage` 实例与 quick_check。
- 前端在 `ProgressPage`（`packages/ui/src/features/progress/ProgressPage.tsx:49-59`）点击恢复后调用 `api.resume(pid)`，成功后 `invalidate` `project/workflow/chapters/stats`，又会触发页面查询重取（每次重取同样各带 2–3 次 quick_check）；WS 进度/重连也会更新页面。因此真实点击到页面反映“开始运行”的感知时间 ≥ API 时间 + 后续 refetch + 浏览器渲染（渲染 `UNKNOWN`）。

### 2.2 续翻工作流到第一条 Provider 请求（真实副本；FakeClient 哨兵；n=3）

| 项目 | 到第一条 `complete()` 耗时（ms） | 首次调用 operation | 备注 |
| --- | --- | --- | --- |
| P1 | 843.1 / 852.5 / 933.4（中位 852.5） | `synopsis.chapter` | 3 次独立复制/重置均稳定 |
| P2 | 1,385.1 / 1,387.8 / 1,425.4（中位 1,387.8） | `synopsis.chapter` | 同上 |
| P3 | 1,240.0 / 1,257.2 / 1,260.3（中位 1,257.2） | `synopsis.chapter` | 同上 |

- 上述时间为 `Orchestrator.run(source)` 入口到首次 `FakeClient.complete()` 的墙钟（含 `prepare` 的 `store.lock()`/resume、`activate`、`ensure_understanding`、`TranslationService` 准备与首请求前处理）；没有发出任何 Provider 请求（handler 放弃）。读取的最后一章分别 23/27/30 段（不改变总体结论）。
- **重要口径**：本次 lab 测试 Config 的语言策略 checkpoint 与样本项目持久化的 `language-policies/checkpoint.json` 指纹不同（样本存的是 `analysis:1609… / translation:52a5…`；本实验配置产生不同指纹），因此 `prepare.activate(phase="translation")` 进入 `_rebuild_analysis` 路径（`pipeline/prepare/preparation.py:290-316`）：重新计算/校验章节摘要（`book_understanding.py:132-200`，受 `book_understanding` 配置影响）并首次调用 `synopsis.chapter`。这代表**配置/策略版本变化后的续翻**或“旧项目升级”路径；若策略指纹完全一致且摘要/观测缓存都命中，理论上前置路径更短，但本次没有原始项目配置快照可精确还原该场景，不能编造“同配置续翻”数字（`UNKNOWN`）。`_rebuild_analysis` 本身是现有产品逻辑的真实分支，不是测试工具制造的数据变更。
- 结论（`VERIFIED` 机制）：续翻前等待由三部分叠加：
  1. API 入队：4 次 quick_check（0.87–1.65s）；
  2. Worker/核心打开数据库：`Orchestrator` 首次操作打开 `state.sqlite3` 触发 quick_check（P1 profile 中 3 个线程连接/约 0.63s，因 `book_understanding` 线程等）；及**多线程各自打开连接**会再次触发 quick_check（SQLite 每线程连接）；
  3. 前置计算：`prepare`/`activate`/`ensure_understanding`/策略重建/章节摘要（tiktoken 编码）、`load_manifest`/`load_chapter`/`load_analysis`/配置解析等——P1 cProfile 中 `_rebuild_analysis` 0.649s、`ensure_chapter_digests` 0.589s、`_build_chapter_digests` 0.588s（其中 `tiktoken` 编码 0.448s、首次加载编码 0.336s；本次已使用本地缓存；profile 本身有开销，耗时仅作构成排序）。
- 若加上 API 与 worker 前置两段，P2 在“首条模型请求发出前”至少约 3.1 秒（1.73s + 1.39s；未含 worker 进程创建/import、队列与调度、前端序列化/渲染；`INFERRED` 合并值，非单次端到端实测）；P1 约 1.8s、P3 约 2.6s。再叠加真实多查询页面/WS/前端时间，足以对应 5–6 秒体感。

### 2.3 cProfile 构成（P1，`logs/resume_profile.txt`，仅作归因，不作基准）

| 累计耗时（约） | 函数/路径 | 说明 |
| ---: | --- | --- |
| 1.347s | `Orchestrator.run`（含 profiler 开销） | 实验副本（1 章待译）到首请求 |
| 0.874s | `Orchestrator._run_locked` | 包含 `activate`/`ensure_understanding`/translation 准备 |
| 0.686s | `_connection`（476 次调用） | 3 次真正 `_open_connection`/quick_check 占 0.632s；其余为每线程本地连接查找 |
| 0.673s | `PreparationService.activate` → `_rebuild_analysis` 0.649s | 策略重建分支（配置指纹不一致） |
| 0.589s | `ensure_chapter_digests` / `_build_chapter_digests` | 60 章摘要重建 + tiktoken 编码；0.460s 为并发线程读写 artifact |
| 0.650s | `sqlite3.Connection.execute`（397 次） | 包含 quick_check 扫描、manifest/章节/artifact 查询 |
| 0.237s | `timing.__exit__` → `record_timing` | 结束时写 timing artifact（需下载连接/quick_check 后写） |
| 0.228s | `PreparationService.prepare` | 锁/恢复/事件等（不含后续 activate/run） |
| 0.216s | `runtime.bind_llm_events` | 绑定事件（读取/写入？） |
| 0.207s | `load_usage`（3 次） | 每次 `load_usage` 触达新连接路径 |
| 0.202s | `load_manifest`（5 次） | 每次 ~40ms（连接+大 JSON 读取/解析） |

> 以上为 cProfile 的累计时间，函数间存在重叠（例如 `activate` 的耗时包含 quick_check/摘要），不能相加；它证明**quick_check/连接打开与 `ensure_understanding`/tiktoken 摘要重建是两大块**，业务 SQL 本身很轻。

---

## 3. 与 Stage 4 假设核对

| Stage 4 风险/假设 | Stage 5 结论 | 证据 |
| --- | --- | --- |
| R-02/TD-03 用量账本共享 tracker 双计 | **已复现（逻辑级，File+SQLite）**：两个 `UsageCoordinator` 共享一个 `UsageTracker`，A flush 后 B flush，账本 calls=3 而实际 2 | `fault-injection/repro_r01_r02.json` |
| R-03/TD-10 `run_steps` 锁间隙/整章回写 | 代码事实仍在；本次未做真实并发写覆盖复现（见 `FAILURE_INJECTION_REPORT.md`） | 静态 + Stage 4 |
| quick_check 是当前体感主因 | **实测证实**：单次 186–355ms；每 API 请求 2–4 次；续翻 API 入队 4 次；页面/并发线性叠加 | §2、`DATABASE_QUERY_AND_LOCK_PROFILE.md` |
| 断点续翻等待主要在处理/Provider | 本次实测：在发首条 Provider 请求前已消耗 API 入队 0.96–1.74s + core 0.84–1.43s（视项目）；且首请求前还包含策略重建/摘要路径；真实 Provider TTFB 未测 | §2.1/2.2 |

---

## 4. 可执行优化建议（仅提案，对应 Stage 4 B1/B2；本阶段未改代码）

| 编号 | 建议 | 预期（待实现后测量，不编造） | 风险/约束 |
| --- | --- | --- | --- |
| RES-1 | 同一请求内共享一个 `SqliteStorage`/连接；`require_project` 使用 catalog-only 或复用已读 manifest；`project_write` 不重复 `get_project`/打开 storage | 去除入队路径的 3–4 次 quick_check，目标入队 API 从 0.96–1.74s 降至 <0.1–0.2s（目标值，需实现后实测） | 不能绕过锁/状态一致性；需三后端契约测试；`get_project` 的轻量 catalog 状态与真实 manifest 的语义需保持 |
| RES-2 | 完整性检查策略改造：不在每次新连接全库 `quick_check`；改为受控缓存/按库版本或低频率检查+损坏信号保留，配合打开的连接复用 | 所有 API/页面主因消失大半（反事实模拟页面 47–320ms）；需定义“多久/何时检查、如何仍检测损坏” | 安全/可靠性权衡，需 ADR/用户决策，不能直接删检查 |
| RES-3 | `ensure_understanding`/`translation_revision`：策略未变且摘要/摘要缓存有效时跳过全量章节摘要重建；tiktoken 编码缓存/惰性计算；避免 `activate` 在无关策略变化时重算全部章节 | 目标续翻 core 前置从 0.84–1.43s 降到百毫秒级（目标值，需实测） | 不能改变提示词/缓存身份；需 golden 与缓存失效策略；策略版本变化时保持正确重建 |
| RES-4 | Worker/线程池共享连接或减少 `book_understanding` 每线程独立打开连接；避免 `load_usage`/`record_timing` 等重复打开/写路径 | 减少首请求前的多线程 quick_check | SQLite 每线程连接/锁语义需测试；`record_timing` 等时序 |
| RES-5 | 前端续翻后只重取必要查询；轮询退避/WS 对账替代高频 refetch | 减少入队后页面重取叠加 2–6 次 quick_check | 旧字段/旧 WS 语义兼容；需 E2E |
| RES-6 | Provider 首请求前耗时分解埋点（仅测试/临时埋点）与真实 provider TTFB 单独测量 | 明确真实模型等待占比 | 本阶段不调用付费模型；埋点如长期保留需单独批准 |

---

## 5. 事实 / 推断 / 未知

- **事实（`VERIFIED`）**：P1/P2/P3 续翻 API 入队 n=3 耗时/quick_check 数；真实副本到第一条 Fake 请求的时间 n=3；第一次调用为 `synopsis.chapter`；样本策略 checkpoint 与 lab Config 指纹不同的实测差异；P1 cProfile 构成；样本项目均为 `done`；初始样本 0 改动；未调用真实模型、未发出 Provider 请求。
- **推断（`INFERRED`）**：API + worker + 前端叠加可解释用户 5–6s；生产 Desktop 子进程启动/import/WS 会增加时间；若策略完全一致的真实续翻可能不走 `_rebuild_analysis`，前置时间会更短（未测）。
- **未知（`UNKNOWN`）**：真实生产同策略续翻的端到端时间；真实 Desktop 子进程启动、Web Arq/Redis 排队；真实 Provider 首字节/重试/限流耗时；恢复包含大量待译章节时全量扫描的 CPU/IO 成本；真实浏览器渲染耗时。
