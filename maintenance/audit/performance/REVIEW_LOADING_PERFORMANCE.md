# 人工审校加载性能专项（REVIEW_LOADING_PERFORMANCE）

> 状态：Stage 5 实测专项报告（真实项目副本 + 隔离 lab + 只读 API；未修改业务代码/DB；未调用付费模型）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（本次实测）/ `INFERRED`（静态推断）/ `UNKNOWN`（未测）/ `CONFLICTING`（矛盾）

---

## 1. 用户路径与真实查询组合

“人工校阅”在 Wenyi 中有两个主要界面（前端源码 `packages/ui/src/features/review/ReviewPage.tsx` 与 `packages/ui/src/features/proofreading/`）：

1. **Review 页面（整书审校工作台）**：`ReviewWorkbench`（`ReviewPage.tsx:28-100`）在挂载时并行/依赖地发出：
   - `GET /projects/{pid}`（`useProjectQuery`，`projectQuery.ts:14-21`；AppLayout 与页面共享同一 `["project", pid]` query key）；
   - `GET /projects/{pid}/chapters`（`queryKey ["chapters", pid]`，busy 时每 4s 轮询）；
   - `GET /projects/{pid}/review/runs`（`["review-runs", pid]`，busy 时每 3s 轮询）；
   - `GET /projects/{pid}/workflow`（`["workflow", pid]`，busy 时每 3s 轮询）；
   - `rid = selected || runs.data?.[0]?.id` 后 `GET /projects/{pid}/review/runs/{rid}`（`["review-run", pid, rid]`，仅在非 historical 且 busy 时 3s 轮询）。
   - 浏览器页面还建立 `useProjectProgress(pid)` WebSocket 首帧/失效（`ws.ts`）；未测真实 WS/渲染耗时（`UNKNOWN`）。
2. **人工精读页面（按章校对）**：`ProofreadingPage.tsx:19-55` / `ChapterProofreading.tsx:33-39` / `useChapterWindows.ts:11-36`：
   - `GET /projects/{pid}`；project 完成后 `GET /chapters`；随后 `GET /chapters/{ci}/window?offset=0&limit=32`（`staleTime: Infinity, gcTime: 0`）；当 total > 32 时 `useChapterWindows` 还会预取相邻 `offset=32` 窗口（`useChapterWindows.ts:22-36`）；`ChapterIssues` 在 Disclosure 展开时才请求 `/chapters/{ci}/issues`（`ChapterProofreading.tsx:80-83`）。

**测量对应（`scenario_benchmark_n10_P1_P2_P3.json`）**：
- “审校页”= 并发 wave `{project, chapters, workflow, review/runs → review/runs/{latest}}`；
- “人工精读”= 顺序 project → chapters → window0 → window32；
- 另测单端点 `/review/runs`、`/review/runs/{rid}`、`/chapters/{ci}/window`、`/chapters/{ci}/issues`（`endpoint_benchmark_n10.json`、`api_decompose.json`、`sql_query_profile.json`）。
- 样本项目均为 `done`（不处于 busy），因此默认轮询关闭；**活动任务时 3–4s 轮询叠加 quick_check 的影响未实测**（`INFERRED` 会更差）。

---

## 2. 真实样本的审校数据规模（实测，只读统计，不含正文）

| 指标 | P1 | P2 | P3 |
| --- | ---: | ---: | ---: |
| `reviews/review-*/result.json` 数 | 1 | 1 | 2 |
| Review artifacts 字符数（约）/ 占 `artifacts` 总字符 | ~31.5M / 34.5M（91%） | ~43.6M / 46.6M（94%） | ~48.6M / 52.9M（92%） |
| 其中 `initial/initial-*.json`（每轮/每块初始快照） | 183 个 / 19.47M 字符（最大 128KB） | 174 个 / 36.36M 字符（最大 230KB） | 156 个 / 30.72M 字符（最大 213KB） |
| `agents/r*-chunk-*.json` | 109 个 / 6.53M 字符 | 54 个 / 2.71M 字符 | 121 个 / 9.95M 字符 |
| `autofix/index.json` | 322,112 字符 | 127,369 字符 | 469,351 字符 |
| `checkpoint.json` | 210,872 字符 | 105,012 字符 | 332,672 字符 |
| Review 内 `events.jsonl` 记录数（`artifact_records`） | 937 | 524 | 866 |
| 全项目 events 记录数 / 字符 | 5,961 / 4.73M | 36,050 / 20.39M | 6,278 / 5.14M |
| 章节 artifacts 总字符（对照，正文不在其中） | 1.65M（60 章） | 1.74M（55 章） | 2.42M（17 章） |

> 说明：这些是 `artifacts`/`artifact_records` 表存储量（`inventory/sample_content_profile.json`），不是页面一次返回的量；页面返回量见 §3。90%+ 的数据库 JSON 体积是 Review 历史（初始快照/agent 输出/checkpoint/autofix），这也解释了数据库 quick_check 随审校历史增长。

---

## 3. 实测加载耗时与返回载荷

### 3.1 单端点（`endpoint_benchmark_n10.json`，n=10；TestClient，无 `.json()` 解析）

| 端点 | P1 P50 / P95 | P2 P50 / P95 | P3 P50 / P95 | 响应字节（P1/P2/P3） |
| --- | --- | --- | --- | --- |
| `GET …/review/runs` | 451.1 / 460.4 ms | 811.6 / 826.5 ms | 637.8 / 650.6 ms | 1,077,247 / 432,203 / 1,495,774 |
| `GET …/review/runs/{latest}` | 533.0 / 573.0 ms | 861.2 / 920.4 ms | 750.5 / 808.0 ms | 2,356,907 / 839,797 / 3,111,323 |
| `GET …/chapters/{largest}` | 446.7 / 457.3 ms | 804.1 / 827.7 ms | 639.6 / 665.6 ms | 101,978 / 163,088 / 495,385 |
| `GET …/chapters/{largest}/window?offset=0&limit=32` | 444.6 / 457.1 ms | 820.8 / 857.1 ms | 632.8 / 648.3 ms | 31,230 / 28,780 / 23,273 |
| `GET …/chapters/{largest}/issues` | 442.4 / 457.0 ms | 823.4 / 867.6 ms | 632.0 / 648.4 ms | 2 / 439 / 2 |
| `GET …/review/{ci}`（同 chapter payload） | 约 440–470 ms | 约 800–830 ms | 约 630–660 ms | 同章节 |

### 3.2 页面场景（`scenario_benchmark_n10_P1_P2_P3.json`，含 `r.json()` 解析，n=10）

| 场景 | P1 P50 / P95 / P99 | P2 P50 / P95 / P99 | P3 P50 / P95 / P99 |
| --- | --- | --- | --- |
| 审校页 Review | 2,325.6 / 2,450.9 / 2,450.9 ms | **4,150.1 / 4,469.6 / 4,469.6 ms** | 3,343.0 / 3,453.4 / 3,453.4 ms |
| 人工精读页 | 2,013.0 / 2,071.0 / 2,071.0 ms | 3,709.0 / 3,796.4 / 3,796.4 ms | 2,867.8 / 2,892.7 / 2,892.7 ms |
| 冷 workspace 顺序链（P2，含首次索引/WAL，`cold_probe`） | — | **5,788.1 ms**（project 1,704.5 + workflow 468.6 + chapters 916.5 + stats 877.8 + review_runs 861.7 + review_run 958.9） | — |

- 子请求耗时（场景 JSON `sub`）显示 P2 审校页中 `project` 约 2.07s（并发下被放大）、`review-runs` 3.38s、`review-run` 0.86s、`chapters` 2.92s、`workflow` 0.43s；每个调用都被其他并发请求的 quick_check 串行化拖慢（见 [DATABASE_QUERY_AND_LOCK_PROFILE.md](../database/DATABASE_QUERY_AND_LOCK_PROFILE.md) §3）。
- **主因仍是 quick_check 固定成本**：`api_decompose.json` 中 P2 `/review/runs` 1 次请求总 811ms = 2 次 open/quick_check 782.5ms + 业务/JSON 28.4ms；`/review/runs/{rid}` 额外大头同样是 2 次 open；仅当消除 quick_check 后才显出 ~100–300ms 的载荷/投影成本。

### 3.3 反事实模拟（仅 lab 关闭 quick_check；不是产品修复）与载荷/投影成本

`scenario_benchmark_n10_P1_P2_P3_noquickcheck.json`：

| 场景 P50 | P1 | P2 | P3 |
| --- | ---: | ---: | ---: |
| 审校页（真实 → 模拟） | 2,325.6 → 221.5 ms | 4,150.1 → 152.8 ms | 3,343.0 → 259.6 ms |
| 人工精读页 | 2,013.0 → 112.7 ms | 3,709.0 → 109.3 ms | 2,867.8 → 107.0 ms |

即审校页剩余 150–320ms 来自响应序列化、服务端 artifact 读取/投影和客户端 JSON 解析（3.1 中响应体 0.8–3.1MB）；在真实浏览器中 JS 解析/React 渲染/大列表 DOM 还会增加时间（未测 `UNKNOWN`）。P1 虽 payload 2.36MB 但剩余 221ms；P2 载荷 0.84MB 剩余 153ms；P3 载荷 3.11MB 剩余 260ms——载荷大小与剩余耗时方向一致但不完全成比例（投影复杂度不同）。

---

## 4. 服务端额外开销：Review 投影的 N+1 manifest 读取与大响应结构

1. **N+1 manifest 读取**（`sql_query_profile.json`，实测）：
   - `GET …/review/runs/{rid}` 执行 SQL：P1 **113 条**（distinct 59，其中 `SELECT value FROM artifacts WHERE key='manifest.json'` **53 次**）、P2 77 条（41 distinct，manifest 35 次）、P3 45 条（25 distinct，manifest 19 次）。
   - 原因：`review_items`（`packages/core/wenyi_core/review/presentation.py`）对每个 issue/change/publication 调 `location()`；`location` 按 `chapter_index` 缓存章节，但每进入一个新章节调用 `storage.load_chapter(ci)`；`SqliteStorage.load_chapter` 每次都 `read_artifact("manifest.json")`（`packages/core/wenyi_core/storage/sqlite.py:1037-1045`）。于是“review 涉及的章节数”次完整 manifest 解析（P1 review 约 53 个被引用章节；P3 17 章 + evidence 重复解析后 19 次）。
   - 性能归因：P1 `/review/runs/{rid}` 真实 P50 533ms vs `/stats` 443ms；差的 ~90ms 与 53 次 manifest 读取 + 章节加载 + 大 JSON 序列化相符；P2 差 ~50ms（35 次）；P3 差 ~120ms（19 次 + 3.1MB 载荷）。在未消除 quick_check 时这不是最大项；**修复 quick_check 后将成为审校页 150–320ms 剩余时间中的主要部分**（`INFERRED`，待修复后复测）。
2. **列表/详情载荷重复与全量投影**：
   - `_review_run`（`routers/review.py:29-49`）对每个 run 同时返回顶层 `issues`、`changes`、`autofix`（含 `records`）、`summary` 以及完整 `result`（同一个 `result` 字典再次包含 issues/changes）；`/review/runs` 列表对**每个历史 run** 读取 `result.json` + `autofix/index.json`（`routers/review.py:99-110`）并返回全部字段。因此随着历史轮次增加，列表载荷线性增长；样本 P3 仅 2 个 run 已 1.50MB。
   - `/review/runs/{rid}` 在 `_review_run` 基础上再附加 `items`（`routers/review.py:113-120`），其中每项包含 `issue`、`changes`、`publications`、`location`、`evidence`（含 source/current_target 段落文本）；P3 单 run 响应 3.11MB。`review_items` 的 source/current-target 是当前章节数据（非历史证据），一次返回所有 issue/change/publication 的全文片段，缺少分页/裁剪。
   - 前端 `ReviewPage` 初始只显示列表/选中 run；却先加载完整列表（每项完整 result）再加载完整详情（含 items），二次放大了 JSON 传输与解析。首屏只需要 run 摘要（id/status/时间/计数），items 可按需分页/按选中 run 加载。
3. **前端重复请求/轮询**（代码证据 `INFERRED`，未在浏览器实测）：
   - `ReviewPage` 的 `chapters`、`workflow`、`review-runs` 在项目 busy 时分别 4s/3s/3s 轮询，`review-run` 3s；WebSocket invalidations（`useProjectProgress`）与轮询可能并存，完成任务后 `useProjectQuery` 还会 refetch `snapshotKeys`。每次轮询请求都触发 2–3 次 quick_check，任务运行时延迟会持续被放大（`VERIFIED` 机制 + `UNKNOWN` 实际 UI 次数）。
   - `chapterIssues` 未在 `ws.ts:changedSnapshots` 与 `projectQuery.ts:snapshotKeys` 中（Stage 4 R-19/TD-31）；本次未做浏览器 E2E 复现。
4. **人工精读的窗口加载**：`ChapterProofreading` 首次 `window0` 后 `useChapterWindows` 预取 `offset=32`（`useChapterWindows.ts:22-36`）；`VirtualChapter` 等虚拟化/渲染未测；单次 `/window` 服务端开销两条 quick_check + <5ms 业务（`api_decompose`），载荷 23–31KB。`ChapterIssues` 属于懒加载 Disclosure，默认不请求；若展开则多一次 2 quick_check 请求（`/issues` P1 返回 2 字节仍 442ms）。章节列表 `GET /chapters` 返回 P1 60/P2 55/P3 17 行仅 2.3–7.2KB，却需 2× quick_check（0.47–0.85s）。

---

## 5. 优化建议（交给后续 B1/B2/B6；本阶段未改实现）

| 编号 | 优化 | 直接针对 | 预期（目标，待实测） | 副作用/注意 |
| --- | --- | --- | --- | --- |
| REV-1 | 修复每请求重复打开/quick_check（连接/存储复用或完整性检查策略改造；同 [DATABASE_QUERY_AND_LOCK_PROFILE.md](../database/DATABASE_QUERY_AND_LOCK_PROFILE.md)） | P2 审校页 4,150ms P50 → 目标接近模拟下 ~150ms + 修复开销（非承诺） | 主因；必须保留损坏检测契约；需 ADR |
| REV-2 | `review_items`/`location` 复用一次加载的 manifest（或 `load_chapters` 批量/reader index）；避免每章节重读/重解析 manifest | `review_run` 113/77/45 条 SQL 中的 53/35/19 次 manifest 读取 | 目标减少 ~50–120ms 冗余（修复 quick_check 后）；需保持 issue 位置/evidence 语义与跨后端 parity | 仅内部实现；不改输出字段/顺序；补单测/回归 |
| REV-3 | API 瘦身：`/review/runs` 返回摘要（不附完整 `result/issues/changes/autofix.records`），详情 `/review/runs/{rid}` 的 `items` 分页/按需加载，避免重复字段 | 1.0–1.5MB 列表、0.84–3.11MB 详情；浏览器 JSON 解析/渲染 | 目标首屏载荷降低一个数量级、解析/渲染时间下降（数值待浏览器测）；须兼容前端读取路径/旧字段窗口 | API 契约变更需版本化/兼容字段与 E2E；不能丢 issue/evidence 数据 |
| REV-4 | 前端：审校页仅在需要时加载 review-run 详情；聚合/去重轮询；事件驱动失效表补齐（`chapterIssues` 等）；大列表虚拟化/分页 | busy 期间重复请求；`chapterIssues` 陈旧（TD-31） | 目标减少请求峰值/等待（待 Playwright/浏览器基准） | 需保持刷新/旧字段兼容；本阶段未测浏览器，建议作为 B6 |
| REV-5 | 人工精读：章节列表按需缓存；窗口预取并发受控；issue 与窗口合并/按需请求；避免 `staleTime:Infinity` 下必要刷新缺失（若有） | 精读页 2.0–3.8s（主因 quick_check） | 在 REV-1 后目标 100–200ms 级（目标，需实测） | 需 E2E 验证编辑后刷新/历史/冲突 |

---

## 6. 事实 / 推断 / 未知

- **事实（`VERIFIED` 本次实测）**：§2 样本审校数据规模/体积；§3 单端点与页面场景耗时/载荷（n=10）；P2 冷 workspace 审校 API 链 5.79s；§3.3 quick_check 模拟下审校页 153–260ms；§4 SQL trace 的 N+1 manifest 读取计数与代码位置；样本原始哈希未变；未调用真实模型、未修改业务代码。
- **推断（`INFERRED`）**：真实浏览器渲染/JS 解析会使大载荷（1–3MB）耗时高于 in-process JSON 解析；busy 时轮询/WS 与 quick_check 叠加会更差；REV-1/2/3 的收益需实现后复测。
- **未知（`UNKNOWN`）**：真实浏览器/WebView 渲染与滚动帧率、真实网络传输时间、活跃任务轮询/WS 场景的实测、不同历史 run 数量的扩展性（样本仅 1–2 个 run）、大章节编辑保存后的刷新耗时。
