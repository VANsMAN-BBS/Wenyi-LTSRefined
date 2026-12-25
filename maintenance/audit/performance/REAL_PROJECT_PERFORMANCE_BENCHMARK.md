# 真实项目性能基准（REAL_PROJECT_PERFORMANCE_BENCHMARK）

> 状态：Stage 5 实测报告（真实项目数据副本 + 隔离测试工作区 + 离线 Fake/无外部调用；未修改正式业务代码/配置/依赖/DB）
> 基线：`main` @ `f85d2229`（2026-12-25）；性能数字均为本次 lab 实测（Windows 11 本机、Python 3.12.10 lab venv、ASGI in-process）
> 证据标记：`VERIFIED`（本次实测）/ `INFERRED`（静态推断）/ `UNKNOWN`（未测）/ `CONFLICTING`（矛盾）

---

## 1. 测量方法、环境与边界

- **样本**：三个真实 Desktop 项目副本（`P1/P2/P3`，均来自用户提供的 `sample` 副本的只读复制；原始目录未写入；`sanple/` 为与 Wenyi 无关的安装包/压缩包目录，已排除且未执行/未打开）。
  - 原始文件清单、SHA-256 与副本校验：lab `inventory/original_manifest.json`、`alias_map.json`、`copy_pristine.py`（复制后 3/3 项目逐文件大小+SHA-256 与原件一致）。
  - 原始样本在全部实验后重新校验：与初始 manifest 0 处不一致（见 `VALIDATION_REPORT.md`）。
- **测试工作区**：`_wenyi_stage5_lab/`（仓库外）。真实项目副本通过 `LocalBackend` + `project_import.import_project` 导入 `_wenyi_stage5_lab/benchmarks/workspace/`；所有写入仅发生在这个 lab 副本。原始 `sample` 未启动 Wenyi、未迁移、未 VACUUM、未重建索引。
- **应用运行方式**：直接加载基线源码（lab `src/wenyi_core` + 已安装 v1.11.0 捆绑的 `_epub_native.pyd`，源码为 `v1.11.0-1-gf85d2229`，仅比 v1.11.0 多 README 提交）并创建 Desktop FastAPI 应用 `create_app(workspace=lab_workspace, api_token=...)`。未修改业务代码；`create_app` 未启用任何真实外部调用。
- **Harness**：
  - 单端点基准：`benchmarks/endpoint_benchmark.py`（FastAPI `TestClient`，每端点 n=10，顺序请求；记录总耗时含 ASGI/路由/序列化/HTTP 客户端；不调用 `.json()` 解析）。
  - 页面场景基准：`benchmarks/scenario_benchmark.py`（`httpx.AsyncClient` + `ASGITransport`，不发真实网络包；按真实 React Query 查询组合/依赖并发；计时包含客户端 `r.json()` 解析；每场景 n=10，除注明外 OS 文件缓存已预热）。
  - 冷启动/首次加载：`benchmarks/cold_probe.py` 在新建的 `benchmarks/workspace_cold/` 上以**全新 Python 进程**、顺序执行 P2 审校页 API 链；该副本首次被当前代码打开（首次会执行 SQLite 索引创建/WAL 等一次性步骤）。
  - 连接/quick_check 计数与分解：`benchmarks/api_decompose.py`（lab 进程内对 `SqliteStorage._open_connection` / `_check_database_integrity` 做只读计时包装，不修改源码）。
  - 反事实模拟（仅 lab 进程内 monkeypatch，不是产品修复）：`STAGE5_SKIP_QUICK_CHECK=1` 将 `_check_database_integrity` 临时置为空操作后重跑相同场景；用于衡量“若消除该固定开销，剩余下限在哪里”，**不代表推荐删除完整性检查**。
- **统计口径**：耗时为毫秒（ms）；P50/P90/P95/P99 采用 nearest-rank（`rank = ceil(p/100*n)`，n=10/3 等小样本下 P99=max，已在表注标明；不得把 n=10 的 P99 当高置信尾延迟）。
- **未测/边界**：真实浏览器渲染、React 组件耗时、真实网络栈/WebView IPC、真实 Postgres/Redis、真实模型/供应商调用、冷 OS 文件缓存（重启后首次磁盘读）均未测，标 `UNKNOWN`；本文所有数字仅代表该 lab 环境/副本/ harness（无其他重 CPU 任务时的测量，见 `logs/*.txt` 与 `VALIDATION_REPORT.md`）。

---

## 2. 三个真实项目的数据规模（实测，不含私有文本）

| 指标 | P1 | P2（基准首选） | P3 |
| --- | ---: | ---: | ---: |
| 项目目录总大小（bytes / MiB） | 58,088,764 / 55.4 | 101,234,848 / 96.5 | 87,702,582 / 83.6 |
| `state.sqlite3` 大小（bytes / MiB） | 57,233,408 / 54.6 | 94,420,992 / 90.0 | 84,840,448 / 80.9 |
| source EPUB（bytes） | 411,817 | 3,383,035 | 1,409,504 |
| export EPUB（bytes） | 443,231 | 3,430,513 | 1,452,322 |
| `schema_version` / `user_version` | 2 / 3 | 2 / 3 | 2 / 3 |
| `manifest.chapters`（章节数） | 60 | 55 | 17 |
| 章节 artifacts 中 `segments` 总数 | 2,881 | 3,169 | 4,634 |
| `reader_chapters` / `reader_segments` 行数 | 29 / 1,374 | 12 / 728 | 12 / 4,487 |
| `artifacts` 行数 / 总字符数 | 1,063 / 34,489,443 | 7,369 / 46,606,076 | 1,042 / 52,949,113 |
| `artifact_records` 行数 / 总字符数 | 6,898 / 4,968,663 | 36,574 / 20,510,936 | 7,144 / 5,388,622 |
| `events.jsonl` 记录数 / 字符数 | 5,961 / 4,726,918 | 36,050 / 20,387,625 | 6,278 / 5,141,452 |
| 术语 `glossary` 行数（`ok`/`conflict`） | 2,183（2,105/78） | 4,731（4,648/83） | 4,053（3,943/110） |
| `term_conflicts` 行数 / 未解决 | 142 / 142 | 90 / 90 | 169 / 167 |
| `segment_revisions` 行数 | 5,306 | 5,195 | 7,853 |
| `reviews/review-*/result.json` 数 | 1 | 1 | 2 |
| Review artifacts 字符数（近似，占 `artifacts` 总量） | ~31.5M / 34.5M（约 91%） | ~43.6M / 46.6M（约 94%） | ~48.6M / 52.9M（约 92%） |
| `artifact_records` 中 events 占比（字符） | ~95% | ~99% | ~95% |

> 数据来源：`_wenyi_stage5_lab/inventory/sample_content_profile.json`、`sample_schema_inventory.json`、`original_manifest.json`；由只读 SQLite 查询统计，未输出原文/译文/个人内容。
> **基准选择**：推荐 **P2** 作为主性能基准：数据库最大（90.0 MiB，约 P1 的 1.65 倍/P3 的 1.11 倍）、artifacts/记录/事件最多（36,574 条 events 记录、7,369 个 artifacts）、源/导出 EPUB 最大，且单请求/页面耗时最高；P1 作为中小体量对照，P3 作为“章节少但单章大、review 有 2 轮、reader_segments 4,487”的对照。

**重要结构发现（`VERIFIED`）**：三个项目 DB 体积与读取成本主要来自 **Review 历史 artifacts 与 events 记录**（约占 artifacts 字符 91–94%；P2 的 36,574 条 event 记录约占记录字符 99%），而非正文译文（章节 artifacts 仅约 1.6–2.4M 字符、`parsed_document.json` 1.25–1.89M 字符）。因此任何“每次请求重新打开/检查整个 90MB 数据库”的设计都会让与书正文无关的审校历史成为所有页面延迟的固定成本。

---

## 3. 单端点基准（`endpoint_benchmark_n10.json`，n=10，ms）

> 环境：预热 lab 副本；`TestClient.get` 计时（含 HTTP/ASGI 往返、路由处理、SQLite 访问与响应序列化；不含调用方 JSON 解析/前端渲染）。P99 在 n=10 下等于最大值，仅作参考。
> 每个端点的请求会新建 2–3 个 `SqliteStorage` 实例/连接（`api_decompose.json` 计数）：`/projects`=3，`/projects/{pid}`=3，其余大多数=2（`/workflow`、`/config`、`/exports`=1 的为仅 catalog/轻量路由例外，见 §5）。

| 操作 / 端点 | P1 P50 / P95 / P99 | P2 P50 / P95 / P99 | P3 P50 / P95 / P99 | 响应字节（P1/P2/P3） |
| --- | --- | --- | --- | --- |
| 项目列表 `GET /projects` | 955.2 / 978.5 / 978.5 | 955.2 / 978.5 / 978.5（全局，一行为三项目合并） | 同左 | 892 |
| 项目详情 `GET /projects/{pid}` | 686.4 / 704.3 / 704.3 | 1,243.8 / 1,274.7 / 1,274.7 | 971.4 / 986.4 / 986.4 | 441 / 474 / 489 |
| 章节列表 `…/chapters` | 463.6 / 470.7 / 470.7 | 844.4 / 851.3 / 851.3 | 655.9 / 693.0 / 693.0 | 7,210 / 6,608 / 2,279 |
| 最大章节全文 `…/chapters/{ci}` | 446.7 / 457.3 / 457.3 | 804.1 / 827.7 / 827.7 | 639.6 / 665.6 / 665.6 | 101,978 / 163,088 / 495,385 |
| 最大章节窗口 `…/chapters/{ci}/window?offset=0&limit=32` | 444.6 / 457.1 / 457.1 | 820.8 / 857.1 / 857.1 | 632.8 / 648.3 / 648.3 | 31,230 / 28,780 / 23,273 |
| 章节问题 `…/chapters/{ci}/issues` | 442.4 / 457.0 / 457.0 | 823.4 / 867.6 / 867.6 | 632.0 / 648.4 / 648.4 | 2 / 439 / 2 |
| Review 列表 `…/review/runs` | 451.1 / 460.4 / 460.4 | 811.6 / 826.5 / 826.5 | 637.8 / 650.6 / 650.6 | 1,077,247 / 432,203 / 1,495,774 |
| 最新 Review 详情 `…/review/runs/{rid}` | 533.0 / 573.0 / 573.0 | 861.2 / 920.4 / 920.4 | 750.5 / 808.0 / 808.0 | 2,356,907 / 839,797 / 3,111,323 |
| 用量/耗时统计 `…/stats` | 443.0 / 462.3 / 462.3 | 810.9 / 835.3 / 835.3 | 630.2 / 647.9 / 647.9 | 10,700 / 9,396 / 11,329 |
| 工作流 `…/workflow` | 244.7 / 253.6 / 253.6 | 429.9 / 443.3 / 443.3 | 338.2 / 352.4 / 352.4 | 560 / 560 / 560 |
| 项目配置 `…/config` | 248.1 / 256.2 / 256.2 | 433.3 / 453.3 / 453.3 | 343.2 / 351.1 / 351.1 | 15,448 / 15,448 / 15,448 |
| 导出列表 `…/exports` | 229.1 / 267.6 / 267.6 | 414.2 / 430.7 / 430.7 | 330.4 / 344.2 / 344.2 | 2 / 2 / 2 |
| 事件列表 `…/events` | 441.6 / 457.8 / 457.8 | 814.9 / 825.9 / 825.9 | 632.3 / 662.7 / 662.7 | 140,324 / 139,357 / 127,076 |
| 术语分页 `…/glossary/terms/page?offset=0&limit=50` | 437.9 / 453.3 / 453.3 | 814.8 / 832.1 / 832.1 | 629.8 / 682.5 / 682.5 | 11,841 / 26,300 / 9,889 |
| 术语搜索 `…?q=a&offset=0&limit=50` | 450.3 / 469.4 / 469.4 | 860.2 / 882.9 / 882.9 | 657.8 / 663.7 / 663.7 | 11,833 / 26,300 / 11,047 |
| 术语冲突 `…/glossary/conflicts` | 437.1 / 445.4 / 445.4 | 809.9 / 853.2 / 853.2 | 635.2 / 648.5 / 648.5 | 16,760 / 11,333 / 19,113 |

**关键观察（`VERIFIED`）**：

1. **几乎所有响应都慢在一个固定下限**：绝大多数端点耗时 ≈ **2 × 单次 `SqliteStorage` 新连接成本（含完整 `PRAGMA quick_check`）**，与 RESPONSE BODY 大小几乎无关（`/issues` 仅 2 字节仍耗 ~440ms P1/~823ms P2/~632ms P3；`/chapters/{ci}/window` 23–31KB 同样耗时）。
2. **项目详情/列表更慢**：`/projects/{pid}` 需 3 个连接（`LocalBackend.get_project` 读 manifest + 路由 `load_manifest` + `chapter_summaries` 再开 storage）；`/projects` 对 3 个项目各开 1 次，合计约 3 次完整 quick_check（P1+P2+P3 共约 0.9–1.0s）。
3. **响应体大的 Review 端点有额外成本**：`/review/runs/{rid}` P3 返回 3,111,323 字节，P50 750.5ms，仅比 `/stats` 高约 120ms；`/review/runs` 返回 1.0–1.5MB，P50 452–638ms；主要仍是固定 quick_check，其次才是 JSON/投影开销（见 [REVIEW_LOADING_PERFORMANCE.md](REVIEW_LOADING_PERFORMANCE.md)）。
4. **P2 单请求最慢**：项目详情 P95 1,274.7ms；任一普通读端点 P95 0.69–0.92s；P1 普通读 ~0.45–0.47s；P3 ~0.63–0.69s。

---

## 4. 用户页面场景基准（真实查询组合，`scenario_benchmark_n10_P1_P2_P3.json`，n=10，ms）

> 按当前前端源码的 query 组合与依赖关系模拟（`ASGITransport`，含客户端 JSON 解析，未含浏览器渲染/DOM/WS 首帧）。每个请求的 `sub` 时间也保存在 JSON 中。P99 在 n=10 下等于 max。

| 页面场景（真实查询） | P1 P50 / P95 / P99 | P2 P50 / P95 / P99 | P3 P50 / P95 / P99 |
| --- | --- | --- | --- |
| 仪表盘：`/projects` → `/projects/{first}`（AppLayout 回退首个项目，顺序依赖） | 1,926.2 / 1,956.0 / 1,956.0 | 1,926.2 / 1,956.0 / 1,956.0（全局） | 同左 |
| 进度页：wave1 `{project, workflow}`；wave2 `{chapters, stats}` | 1,833.6 / 1,901.8 / 1,901.8 | 3,326.2 / 3,381.2 / 3,381.2 | 2,560.4 / 2,603.7 / 2,603.7 |
| 审校页：`{project, chapters, workflow, review/runs→review/run/{rid}}` | 2,325.6 / 2,450.9 / 2,450.9 | **4,150.1 / 4,469.6 / 4,469.6** | 3,343.0 / 3,453.4 / 3,453.4 |
| 人工精读章节页：project → chapters → window0 → window32 | 2,013.0 / 2,071.0 / 2,071.0 | 3,709.0 / 3,796.4 / 3,796.4 | 2,867.8 / 2,892.7 / 2,892.7 |
| 术语页：`{project, terms/page, conflicts}` 并发 | 1,586.8 / 1,623.8 / 1,623.8 | 2,858.9 / 2,883.2 / 2,883.2 | 2,237.2 / 2,294.5 / 2,294.5 |
| 导出页：`{project, config, exports}` 并发 | 1,141.4 / 1,173.8 / 1,173.8 | 2,094.1 / 2,134.1 / 2,134.1 | 1,615.1 / 1,694.6 / 1,694.6 |
| 事件页：`{project, events}` 并发 | 1,137.6 / 1,183.2 / 1,183.2 | 2,077.6 / 2,195.6 / 2,195.6 | 1,580.9 / 1,619.3 / 1,619.3 |

**冷启动首次加载（`cold_probe.py`，全新 workspace/进程，顺序执行 P2 审校页 API 链）**：`project 1,704.5 + workflow 468.6 + chapters 916.5 + stats 877.8 + review_runs 861.7 + review_run 958.9 = **5,788.1 ms**`（含首次索引/WAL 等一次性步骤；响应体大小 474/560/6,608/9,396/432,203/839,797 字节）。这是本次实测直接落在用户所述“5–6 秒”区间的场景；温缓存并发审校页为 4.15s P50 / 4.47s P95，加上真实浏览器渲染/IPC/WS 对账可能更高（渲染耗时 `UNKNOWN`，未测）。

**反事实模拟（仅 lab 进程 monkeypatch 关闭 `_check_database_integrity`；不是产品修复）**：

| 场景 P50（无 quick_check 模拟 vs 真实） | P1 | P2 | P3 |
| --- | --- | --- | --- |
| 进度页 | 94.6 vs 1,833.6（19×） | 99.4 vs 3,326.2（33×） | 92.0 vs 2,560.4（28×） |
| 审校页 | 221.5 vs 2,325.6（10×） | 152.8 vs 4,150.1（27×） | 259.6 vs 3,343.0（13×） |
| 精读页 | 112.7 vs 2,013.0（18×） | 109.3 vs 3,709.0（34×） | 107.0 vs 2,867.8（27×） |
| 术语页 | 66.4 vs 1,586.8（24×） | 66.3 vs 2,858.9（43×） | 79.4 vs 2,237.2（28×） |
| 导出页 | 74.9 vs 1,141.4（15×） | 78.7 vs 2,094.1（27×） | 72.1 vs 1,615.1（22×） |
| 事件页 | 49.9 vs 1,137.6（23×） | 46.9 vs 2,077.6（44×） | 52.7 vs 1,580.9（30×） |
| 仪表盘 | 76.2 vs 1,926.2（25×） | 同左 | 同左 |

剩余 47–320ms 主要是 JSON 序列化/解析、artifact 读取与投影（如审校页 150–320ms）；说明即使消除 quick_check 固定开销，审校载荷/投影仍是次级优化点（见 [REVIEW_LOADING_PERFORMANCE.md](REVIEW_LOADING_PERFORMANCE.md)）。

---

## 5. 根因证据摘要（端点分解与源码）

- `api_decompose.json`（单请求内连接计数/耗时）：每个普通 API 请求打开 **2 个**新 `SqliteStorage` 连接，`/projects/{pid}` 与 `/projects` 打开 **3 个**；`open_connection` 耗时几乎等于 `quick_check` 耗时（例如 P2 `/chapters`：total 837.9ms，2 次 open 813.5ms，其中 quick_check 812.7ms，剩余 24.4ms；P1 `/projects`：total 959.7ms，3 次 open 905.4ms，quick_check 903.7ms）。
- 为什么每次请求有 2–3 次打开（源码证据，详见 [DATABASE_QUERY_AND_LOCK_PROFILE.md](../database/DATABASE_QUERY_AND_LOCK_PROFILE.md)）：
  - `SqliteStorage._open_connection` 在每次新连接执行 `PRAGMA quick_check`（`packages/core/wenyi_core/storage/sqlite.py:174-201,276-316`），并对整个数据库 B-tree 做完整性检查；`SqliteStorage` 以**每线程连接缓存**保存连接（`sqlite.py:134-166`），但每个 API 请求都新建 `SqliteStorage` 实例（`LocalBackend.storage_for` 返回新对象，`apps/desktop/backend/wenyi_desktop/local_backend.py:357-388`），所以缓存永远不跨请求复用。
  - `require_project(pid)` → `LocalBackend.get_project` 为读取 manifest 打开一次 `SqliteStorage` 并关闭（`local_backend.py:520-571`，`:541-550`）；路由处理函数随后又 `read_storage_for`/`storage_for` 打开新实例（例：`packages/backend/wenyi_backend/routers/projects.py:128-156`、`chapters.py:94-126`）。`GET /projects/{pid}` 还调用 `chapter_summaries`，内部 `LocalBackend.chapter_summaries` 再开一次（`local_backend.py:1175-1184`，`routers/dependencies.py:54-58`）。
  - `POST /projects/{pid}/resume`（用户点“继续翻译”）的同步路径触发 **4 次** quick_check（1.0–1.7s），见 [TRANSLATION_RESUME_PERFORMANCE.md](TRANSLATION_RESUME_PERFORMANCE.md)。
- `quick_check` 成本与 DB 大小正相关（`sqlite_open_bench.json`）：P1（54.6MiB）186ms、P2（90.0MiB）~355ms、P3（80.9MiB）~299ms；同一 `SqliteStorage` 实例复用连接时 `load_manifest` 仅 0.4–1.5ms（对比新实例 193–401ms）。
- 并发请求并非并行加速而是**近似线性串行化**（`concurrency_bench.json`）：P2 `GET /chapters` 单请求 854ms；2 并发 1,729–1,790ms；4 并发 3,451–3,546ms（≈4×）。P2 `/review/runs` 4 并发 3,260–3,366ms（单次 822–837ms）。原因是每次打开都在 `.schema.lock` 文件锁内执行 `quick_check`（`SqliteStorage._connection` `sqlite.py:158-159`）；并发场景日志出现 `Waiting for lock ... \.schema.lock held by pid=...` 等待消息（lab `logs/scenario_probe.err` 等）。反事实关闭 quick_check 后 P2 `/chapters` 4 并发仅 60–76ms（`concurrency_bench_noquickcheck.json`）。
- **数据量小时也一样慢**：P1 `/chapters/{ci}/issues` 返回 2 字节仍 442ms；P1 `/exports` 返回 2 字节仍 229ms（1 次 open）。响应体大小（`/review/run` 3.1MB）只贡献额外 ~10–120ms（无 quick_check 模拟下审校页仍 150–320ms），不是 5–6 秒的主因。

---

## 6. 结论与后续

- **5–6 秒体感的主因已被实测锁定**：每次 API 请求 2–4 次重复打开 SQLite 连接，每次对 55–90MiB DB 执行完整 `PRAGMA quick_check`（约 0.19–0.40s/次），并发时在 `.schema.lock` 上串行放大；页面多查询叠加即可达 4–6s。数据库自身小写入（`log_event` ~2ms、`save_chapter` ~3–5ms、`save_manifest` ~0.6ms，`sqlite_write_bench.json`）不是当前主因。
- **可局部优化（B1/B2 候选，仍需批准与完整性/安全设计）**：同一请求/连接复用 `SqliteStorage`；避免 `require_project`/`get_project`/`chapter_summaries` 对 manifest 的重复打开与重复读取；把完整性检查从“每连接全库 quick_check”改为有保证的缓存/抽样/启动检查策略（需评估损坏检测契约）；对同一文件锁/连接池做跨请求复用；评估 `LocalBackend.get_project` 轻量 catalog 状态读取（其 docstring 已说明通知路径应避免打开 store，见 `catalog_project`）。这些是后续 B1/B2 改造输入，本阶段未修改业务代码，不承诺未测收益。
- 其次级瓶颈：Review 投影的 N+1 manifest 读取（`review_run` 113/77/45 条 SQL，其中 53/35/19 次读 manifest；见 [DATABASE_QUERY_AND_LOCK_PROFILE.md](../database/DATABASE_QUERY_AND_LOCK_PROFILE.md)）、大 JSON 载荷（1–3MB）与前端口径；见 [PERFORMANCE_BOTTLENECK_INVENTORY.md](PERFORMANCE_BOTTLENECK_INVENTORY.md)。
- 复现脚本与原始 JSON 均在 `_wenyi_stage5_lab/benchmarks/`（`sqlite_open_bench.py`, `endpoint_benchmark.py`, `scenario_benchmark.py`, `api_decompose.py`, `concurrency_bench.py`, `cold_probe.py`, `sqlite_write_bench.py`）；原始样本未被修改。
