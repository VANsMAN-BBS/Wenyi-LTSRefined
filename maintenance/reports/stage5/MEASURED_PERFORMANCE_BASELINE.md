# Stage 5 实测性能基线（MEASURED_PERFORMANCE_BASELINE）

> 状态：Stage 5 最终汇总报告（基于隔离 lab 实测与静态证据；未修改正式业务代码/配置/依赖/DB；没有调用任何付费模型或外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25，`v1.11.0-1-gf85d2229`）
> 证据标记：`VERIFIED`（本次实测/源码事实） / `INFERRED`（静态推断） / `UNKNOWN`（未测） / `CONFLICTING`（矛盾）；所有数值均为单机 Windows 11 x64、Python 3.12.10、SQLite 3.49.1、热 OS 文件缓存、进程内 ASGI（FastAPI `TestClient` / httpx `ASGITransport`）条件下的观测，**不是 SLA**。

本文件把 Stage 5 分散在 6 份专项文档和 lab JSON 中的实测数字汇总成一份可引用基线。详细方法、源码路径与完整表格见 [真实项目性能基准](../../audit/performance/REAL_PROJECT_PERFORMANCE_BENCHMARK.md)、[用户体感延迟审计](../../audit/performance/USER_PERCEIVED_LATENCY_AUDIT.md)、[数据库查询与锁分析](../../audit/database/DATABASE_QUERY_AND_LOCK_PROFILE.md)、[断点续翻性能](../../audit/performance/TRANSLATION_RESUME_PERFORMANCE.md)、[人工审校加载性能](../../audit/performance/REVIEW_LOADING_PERFORMANCE.md)、[数据库后端基准](../../audit/database/DATABASE_BACKEND_BENCHMARK.md) 和 [性能基准框架](../../knowledge/testing/PERFORMANCE_BENCHMARK_FRAMEWORK.md)。所有原始脚本/结果在仓库外 `_wenyi_stage5_lab/benchmarks/`、`packaging/`、`logs/`。

---

## 1. 环境、样本与口径

- **样本**：用户提供的只读真实样例经逐文件校验后复制到 lab，别名 **P1/P2/P3**（禁止在官方文档出现真实书名/正文/密钥）。原始样例的 27 个 Wenyi 文件在实验后哈希 0 变化；所有写入只发生在 lab 副本/工作区。
- **真实项目导入**：通过 `LocalBackend` + `project_import.import_project` 导入 `_wenyi_stage5_lab/benchmarks/workspace/`；使用基线源码（lab `src` overlay + 已安装 v1.11.0 捆绑的 `_epub_native.pyd`）运行 Desktop `create_app`。业务代码零改动。
- **测量工具**：n=10 单端点/场景基准、n=1 请求连接拆解、n=3 并发轮次、n=3 续翻入队/首请求、3 次/5 次 quick_check/新实例读取、单次冷 workspace 探针、n=7/n=5 打包 sidecar 启动；分位数用 nearest-rank（n=10 下 P95=P99=max，无独立尾部含义）。
- **“冷”与“热”**：本文“热”指同一 lab 进程/OS 文件缓存已热；“冷 workspace”指新建工作区 + 全新 Python 进程首次加载，仍使用热 OS 缓存。**重启系统后的冷磁盘缓存、真实浏览器渲染/React/WebView、真实网络、真实 PG/Redis、真实模型、多项目真实 workflow 资源压测均未测（`UNKNOWN`）**。quick_check-bypass 数字是测试进程内 monkeypatch 的**归因模拟**，不是产品修复结果。

### 1.1 三个真实项目的数据规模（`VERIFIED`，只读统计）

| 指标 | P1 | P2（主基准） | P3 |
| --- | ---: | ---: | ---: |
| `state.sqlite3` bytes / MiB | 57,233,408 / 54.6 | 94,420,992 / 90.0 | 84,840,448 / 80.9 |
| 项目目录 bytes / MiB | 58,088,764 / 55.4 | 101,234,848 / 96.5 | 87,702,582 / 83.6 |
| 章节数 | 60 | 55 | 17 |
| 章节段落总数 | 2,881 | 3,169 | 4,634 |
| `artifacts` 行数 | 1,063 | 7,369 | 1,042 |
| `artifact_records` 行数 | 6,898 | 36,574 | 7,144 |
| `events.jsonl` 记录数 | 5,961 | 36,050 | 6,278 |
| 术语行数（冲突状态） | 2,183（78） | 4,731（83） | 4,053（110） |
| `term_conflicts` 行数（open） | 142（142） | 90（90） | 169（167） |
| `segment_revisions` 行数 | 5,306 | 5,195 | 7,853 |
| Review runs | 1 | 1 | 2 |
| Review artifacts 约占 `artifacts` 字符 | ~91% | ~94% | ~92% |

> 关键结构事实：DB 体积主要来自 **Review 历史 artifacts 与 events 记录**（约 91–94% 字符；P2 的 36,574 条记录约占 artifact_records 字符 99%），正文/译文并非 DB 体积主体。P2 因 DB 最大且单请求最慢被选为性能主基准；P1 为较小对照，P3 为“章节少但单章大、2 个 review run、reader_segments 4,487”的对照。

---

## 2. SQLite 打开/完整性检查成本（主因，`VERIFIED`）

| 项目 | 原始 `PRAGMA quick_check`（3 次，ms） | 新 `SqliteStorage` 首次 `load_manifest`（ms） | 同实例再次 `load_manifest`（ms） | 新实例读取 5 次（ms） |
| --- | --- | ---: | ---: | --- |
| P1 | 185.8 / 184.8 / 186.5 | 206.2 | 1.48 | 193.4–195.7 |
| P2 | 341.4 / 355.3 / 373.5 | 376.9 | 0.44 | 363.6–403.0 |
| P3 | 298.7 / 300.1 / 263.4 | 304.0 | 0.40 | 280.3–303.7 |

- 原始样本/副本真实 `journal_mode=wal`、`synchronous=FULL`、`busy_timeout=5000`；`SqliteStorage._open_connection` 在**每个新连接**上都执行全库 `PRAGMA quick_check`，并在 `.schema.lock` 内打开；每 `SqliteStorage` 实例只复用自身线程连接。
- 单实例内复用读取 0.4–1.5 ms，新实例约 193–403 ms（差距约 200–900×）。
- 请求拆解（`api_decompose.json`，n=1）：普通读 API 每请求打开 **2** 个连接，`GET /projects/{pid}` 与 `GET /projects` 打开 **3** 个，`POST /projects/{pid}/resume` 打开 **4** 个触发 quick_check；`_open_connection` 累计 21,998.2 ms（总 23,028.3 ms 的 **95.5%**），其中 quick_check 21,969.1 ms（**95.4%**）。例：P2 `/chapters` 837.9 ms（2 次 open/quick 812.7 ms，残余 24.4 ms）；P2 `/projects/{pid}` 1,257.6 ms（3 次 quick 1,223.7 ms，残余 32.8 ms）；P1 `/projects` 959.7 ms（3 次 quick 903.7 ms，残余 54.3 ms）。

---

## 3. 单端点基线（`endpoint_benchmark_n10.json`，n=10，ms，`TestClient`）

| 端点 | P1 P50 / P95 | P2 P50 / P95 | P3 P50 / P95 | 响应字节 P1 / P2 / P3 |
| --- | --- | --- | --- | --- |
| `GET /projects`（全局合并 3 项目） | 955.1 / 978.5 | 同左 | 同左 | 892 |
| `GET /projects/{pid}` | 686.4 / 704.3 | **1,243.8 / 1,274.7** | 971.4 / 986.4 | 441 / 474 / 489 |
| `GET …/chapters` | 463.6 / 470.6 | 844.4 / 851.2 | 655.9 / 693.0 | 7,210 / 6,608 / 2,279 |
| `GET …/chapters/{largest}` | 446.7 / 457.3 | 804.1 / 827.7 | 639.6 / 665.6 | 101,978 / 163,088 / 495,385 |
| `GET …/chapters/{ci}/window?offset=0&limit=32` | 444.6 / 457.1 | 820.8 / 857.1 | 632.8 / 648.3 | 31,230 / 28,780 / 23,273 |
| `GET …/chapters/{ci}/issues` | 442.4 / 457.0 | 823.4 / 867.6 | 632.0 / 648.4 | 2 / 439 / 2 |
| `GET …/review/runs` | 451.1 / 460.4 | 811.6 / 826.5 | 637.8 / 650.6 | 1,077,247 / 432,203 / 1,495,774 |
| `GET …/review/runs/{latest}` | 533.0 / 573.0 | 861.2 / 920.4 | 750.5 / 808.0 | 2,356,907 / 839,797 / 3,111,323 |
| `GET …/stats` | 443.0 / 462.3 | 810.9 / 835.3 | 630.2 / 647.9 | 10,700 / 9,396 / 11,329 |
| `GET …/events` | 441.6 / 457.8 | 814.9 / 825.9 | 632.3 / 662.6 | 140,324 / 139,357 / 127,076 |
| `GET …/glossary/terms/page` | 437.9 / 453.3 | 814.8 / 832.0 | 629.8 / 682.5 | 11,841 / 26,300 / 9,889 |
| `GET …/glossary/terms/page?q=a` | 450.3 / 469.4 | 860.2 / 882.9 | 657.8 / 663.7 | 11,833 / 26,300 / 11,047 |
| `GET …/glossary/conflicts` | 437.1 / 445.4 | 809.9 / 853.2 | 635.2 / 648.5 | 16,760 / 11,333 / 19,113 |
| `GET …/workflow` | 244.7 / 253.6 | 429.9 / 443.3 | 338.2 / 352.4 | 560 |
| `GET …/config` | 248.1 / 256.2 | 433.2 / 453.3 | 343.2 / 351.1 | 15,448 |
| `GET …/exports` | 229.1 / 267.6 | 414.2 / 430.7 | 330.4 / 344.2 | 2 |

> 观察：响应仅 2 字节的 `/issues`、`/exports` 仍耗 ~0.44 s（P1）、~0.82 s（P2）、~0.63 s（P3）；响应体大小与基础耗时几乎无关。`/workflow`、`/config`、`/exports` 为仅 1 次连接打开的轻量路由（p50 约为普通路由的一半）。`review_runs`/`review_run_latest` 的大响应体（0.43–3.11MB）在固定 quick_check 之上仅增加数十至约 100–120 ms。

---

## 4. 页面场景基线与冷加载（n=10，ms）

### 4.1 热缓存、页面查询组合（`scenario_benchmark_n10_P1_P2_P3.json`，含客户端 JSON 解析）

| 页面场景（真实查询组合） | P1 P50 / P95 | P2 P50 / P95 | P3 P50 / P95 |
| --- | --- | --- | --- |
| 仪表盘：`/projects` → 首个项目详情（顺序依赖） | 1,926.2 / 1,956.0 | 同左 | 同左 |
| 进度页 `{project, workflow}` → `{chapters, stats}` | 1,833.6 / 1,901.8 | 3,326.2 / 3,381.2 | 2,560.4 / 2,603.7 |
| 审校页 `{project, chapters, workflow, review/runs → review/run/{rid}}` | 2,325.6 / 2,450.9 | **4,150.1 / 4,469.6** | 3,343.0 / 3,453.4 |
| 人工精读页 project → chapters → window0 → window32 | 2,013.0 / 2,071.0 | 3,709.0 / 3,796.4 | 2,867.8 / 2,892.7 |
| 术语页 `{project, terms/page, conflicts}` | 1,586.8 / 1,623.8 | 2,858.9 / 2,883.2 | 2,237.2 / 2,294.5 |
| 导出页 `{project, config, exports}` | 1,141.4 / 1,173.8 | 2,094.1 / 2,134.1 | 1,615.1 / 1,694.6 |
| 事件页 `{project, events}` | 1,137.6 / 1,183.2 | 2,077.6 / 2,195.6 | 1,580.9 / 1,619.3 |

### 4.2 冷 workspace 首次加载（`cold_probe.py`，`logs/cold_probe_P2.txt`）

P2 全新 `workspace_cold` + 全新 Python 进程，顺序执行审校页 API 链：`project 1,704.5 + workflow 468.6 + chapters 916.5 + stats 877.8 + review_runs 861.7 + review_run 958.9 = **5,788.1 ms**`（含首次索引/投影/WAL 等一次性步骤）。这是本次实测直接落入用户所述“5–6 秒”区间的场景；真实浏览器渲染/IPC/WS 未测（`UNKNOWN`）。

### 4.3 归因模拟：关闭 quick_check 后（**仅 lab 进程 monkeypatch，不是产品修复方案**）

| 页面 P50（ms） | P1 真实 → 模拟 | P2 真实 → 模拟 | P3 真实 → 模拟 |
| --- | --- | --- | --- |
| 进度页 | 1,833.6 → 94.6 | 3,326.2 → 99.4 | 2,560.4 → 92.0 |
| 审校页 | 2,325.6 → 221.5 | 4,150.1 → 152.8 | 3,343.0 → 259.6 |
| 精读页 | 2,013.0 → 112.7 | 3,709.0 → 109.3 | 2,867.8 → 107.0 |
| 术语页 | 1,586.8 → 66.4 | 2,858.9 → 66.3 | 2,237.2 → 79.4 |
| 导出页 | 1,141.4 → 74.9 | 2,094.1 → 78.7 | 1,615.1 → 72.1 |
| 事件页 | 1,137.6 → 49.9 | 2,077.6 → 46.9 | 1,580.9 → 52.7 |
| 仪表盘 | 1,926.2 → 76.2 | 同左 | 同左 |

剩余约 47–320 ms 为 JSON 序列化/解析、artifact 读取、Review 投影等；模拟证明 quick_check 是当前主导项，但不代表可以删除完整性检查（必须设计受控缓存/复用/检查策略并保留损坏检测）。

---

## 5. 并发、写入与 SQL 画像（`VERIFIED`）

### 5.1 并发请求近似线性串行化（`concurrency_bench.json`、`concurrency_bench_noquickcheck.json`，n=3 轮）

| 测试（P2） | 1 并发墙钟（ms） | 2 并发（ms） | 4 并发（ms） |
| --- | ---: | ---: | ---: |
| `GET …/chapters` 真实 | 853.8–858.7 | 1,728.5–1,789.5 | **3,450.9–3,546.0** |
| `GET …/chapters` 关闭 quick_check 模拟 | 23.5–24.3 | 36.7–79.1 | 59.7–76.2 |
| `GET …/review/runs` 真实 | 821.8–836.7 | 1,624.5–1,637.9 | 3,260.0–3,365.8 |
| `GET …/review/runs` 关闭 quick_check 模拟 | 30.5–44.2 | 44.3–47.2 | 91.5–147.1 |
| P1 `GET …/chapters` 真实 | 466.6–518.1 | 920.3–975.0 | 1,893.9–1,948.8 |
| P3 `GET …/chapters` 真实 | 671.7–676.5 | 1,316.8–1,379.9 | 2,652.0–2,724.7 |

并发日志出现 `Waiting for lock ... .schema.lock`；`.schema.lock` 包住含 quick_check 的 `_open_connection`，使并发请求近似串行，4 并发无吞吐收益。

### 5.2 写入微基准（`sqlite_write_bench.json`，lab 副本，已打开连接/预热）

| 项目 | `log_event` P50（10 次） | `save_chapter`（最后小章 23–30 段，3 次） | `save_manifest` | 探测后 WAL 大小 |
| --- | ---: | --- | ---: | ---: |
| P1 | 2.08 ms（1.87–2.94） | 5.11 / 3.10 / 2.95 ms | 0.63 ms | 234,872 B |
| P2 | 2.04 ms（1.89–2.90） | 3.53 / 2.93 / 2.95 ms | 0.63 ms | 197,792 B |
| P3 | 2.08 ms（1.88–2.97） | 2.82 / 3.14 / 2.94 ms | 0.62 ms | 177,192 B |

小写入为毫秒级，**不是 5–6 秒主因**；大章节整章回写、并发写锁、`synchronous=FULL` 掉电/慢盘、长时间 WAL/checkpoint 行为未测（`UNKNOWN`）。

### 5.3 SQL 查询画像（`sql_query_profile.json`，单次顺序请求 SQLite trace）

- 普通路由：7–16 条 SQL、2–3 次打开、manifest 读取 2–4 次；业务 SQL 本身轻量。
- `GET …/review/runs/{rid}`：P1 **113 条 SQL / 53 次 manifest 读取**；P2 **77 / 35**；P3 **45 / 19**。原因：`review_items` 的 `location()` 逐章 `storage.load_chapter(ci)`，而 `SqliteStorage.load_chapter` 每次重新 `read_artifact("manifest.json")`（N+1 manifest 读取）。
- Review 载荷：`/review/runs` 0.43–1.50 MB；`/review/runs/{rid}` 0.84–3.11 MB；列表逐 run 返回完整 `result`+`autofix`，详情追加全量 `items`（含 evidence 文本）。修复 quick_check 后这将成为审校页剩余 153–260 ms 与浏览器渲染的主要优化对象（浏览器渲染 `UNKNOWN`）。

---

## 6. 断点续翻基线（`VERIFIED`，Fake/sentinel；无真实 Provider 请求）

| 指标 | P1 | P2 | P3 |
| --- | ---: | ---: | ---: |
| `POST /projects/{pid}/resume` 入队 API（n=3，`LocalRuntime.enqueue` stub） | 958.7–1,003.8 ms（中位 984.2） | 1,729.6–1,744.4 ms（中位 1,736.6） | 1,341.3–1,366.0 ms（中位 1,341.3） |
| 其中 quick_check 次数 / 合计 | 4 次 / 868.1–909.1 ms | 4 次 / 1,640.9–1,653.6 ms | 4 次 / 1,250.7–1,276.8 ms |
| `Orchestrator.run` 到第一条 `FakeClient.complete()`（n=3） | 843.1–933.4 ms（中位 852.5） | 1,385.1–1,425.4 ms（中位 1,387.8） | 1,240.0–1,260.3 ms（中位 1,257.2） |
| 首次调用 operation | `synopsis.chapter` | `synopsis.chapter` | `synopsis.chapter` |

- 入队 API 的 88–95% 时间为 4 次重复全库 quick_check；`project_write`/`require_project`/`job_service` 重复打开是原因。
- 首请求前耗时由多线程 SQLite 连接 quick_check + 策略/理解重建（`_rebuild_analysis`、`ensure_chapter_digests`、tiktoken 编码）构成；本次 lab `Config` 与样本持久化 `language-policies/checkpoint.json` 指纹不同触发了 `_rebuild_analysis` 分支，代表“策略/配置版本变化或旧项目升级后续翻”路径。P1 cProfile：3 个线程连接 quick_check 约 0.63 s，`_rebuild_analysis` 约 0.65 s，摘要重建约 0.59 s。**完全相同策略指纹的续翻路径未精确还原（`UNKNOWN`）**；真实 Provider TTFB、Desktop 生产子进程启动/import、Web Arq/Redis 排队未测。
- 首次无本地 tiktoken 缓存的 n=1 诊断出现 5.77 s（包含首次词表缓存获取/初始化）；后续固定 `TIKTOKEN_CACHE_DIR` 指向安装包本地缓存后 n=3 为 0.84–1.43 s。该一次性因素已在性能框架文档中说明，**不作为稳定基线**。
- 合并估算（`INFERRED`，非单次端到端实测）：入队 + core 前置在首条模型请求前至少约 P1 1.8 s、P2 3.1 s、P3 2.6 s（未含子进程启动/队列/前端/渲染/真实模型等待）。

---

## 7. 打包/依赖基线（与性能相关的实测，`VERIFIED`）

| 指标 | 实测值 | 边界 |
| --- | --- | --- |
| 已安装 Desktop 生产包 v1.11.0 | 286 文件 / 93,266,455 B（88.95 MiB）；`sidecar/` 282 文件 77,875,105 B（83.5%）；根 2 文件 15,089,448 B | 当前唯一可测构建基线；旧 v1.7.1 残留未使用 |
| `wenyi-engine.exe` | 16,515,248 B；内嵌 PYZ 16,142,742 B / **4,247 模块条目**；模块压缩字节 15,898,209 B | 只读 CArchive/PYZ 解析 |
| PYZ 顶层代码占比 | `openai` 2,948,759 B（18.5%）、`google` 1,548,567 B（9.7%）、`wenyi_core` 1,210,576 B（7.6%）、`setuptools` 848,101 B、`pydantic` 822,082 B、`pypdf` 800,421 B（5.0%） | 压缩字节不是安装器大小或删除后节省 |
| `_epub_native.pyd` | 7,245,824 B（6.91 MiB），Rust 单一 cdylib | 未做 feature 化前删 Python 适配不会缩小此文件 |
| Sidecar `--help`（n=7） | 中位 **545.28 ms**（503.54–613.42） | 仅 `--help` 路径 |
| 完整 sidecar 到 `WENYI_READY`（n=5，隔离临时 data-dir） | 中位 **1,608.90 ms**（1,569.24–1,754.82）；`/health` 全 200；到 shutdown 退出中位 2,010.68 ms | 不含 Tauri 宿主、WebView、前端加载、真实任务 |
| 关键导入中位（n=7 新进程） | `wenyi_core` 10.0 ms；`epub_reader` 269.1；`documents` 707.8；`orchestrator` 1,075.0；`desktop.main` 1,359.9；`application` 1,444.6 | lab venv + overlay（含 dev 包），非冻结进程内导入 |
| 依赖计数 | Python `uv.lock` 114 包（5 workspace + 1 virtual root + 108 registry，0 多版本）；直接外部运行时去重 27；根 dev 直接 10；JS pnpm 518 package keys / 512 唯一名（6 个多版本）；Rust 根 550、Core 原生 116 | 静态清单/锁；JS/Rust 未构建 |
| 构建复现 | **未构建**：core wheel/sdist、CLI onefile、Desktop sidecar、Tauri/NSIS、Docker 镜像；缺 Rust/PyInstaller/Node 版本/makensis/Docker daemon | 构建产物大小/启动对比 `UNKNOWN` |

> 纯 EPUB 读写实测只急切加载 `pydantic`/`pydantic_core`、`beautifulsoup4`、`lxml` 与原生 `_epub_native`；`pypdf` 是 `formats.documents`/`assemble.writer`/`orchestrator` 的可避免急切导入（带 `cryptography`/`httpx`）；`latex2mathml`/`markdown-it-py`/`mdit-py-plugins` 仅 MinerU PDF 路径使用但仍是必需依赖并被收集；`openai`/`google-genai` 代码已懒加载但 PyInstaller 仍收集。详见 [EPUB 核心依赖分析](../../audit/packaging/EPUB_CORE_DEPENDENCY_ANALYSIS.md)。

---

## 8. 合成数据/测试基础设施相关耗时（`VERIFIED`，非产品性能结论）

| 档位 | 规模 | sqlite 生成耗时 / DB 字节 | file 生成耗时 / 根目录总字节 | 完整性发现 |
| --- | --- | --- | --- | ---: |
| small | 10×100 = 1,000 段 | 228.1 ms / 540,672 | 390.8 ms / 471,241 | 0 |
| medium | 100×300 = 30,000 段 | 1,850.9 ms / 13,066,240 | 2,470.6 ms / 13,118,004 | 0 |
| large | 50×500 = 25,000 段 | 1,466.0 ms / 10,870,784 | 1,800.6 ms / 10,916,239 | 0 |

同档位 File/SQLite 的 `content_sha256`、`source_sha256` 与计数完全一致。合成数据仅用于契约/完整性/故障注入，不作为真实大书性能替代。

---

## 9. 基线读取与限制清单

- 本基线的逐项复跑脚本与原始 JSON 位于 `_wenyi_stage5_lab/benchmarks/`、`_wenyi_stage5_lab/packaging/`、`_wenyi_stage5_lab/synthetic/`；仓库内不保存大样本、DB、日志或构建产物。
- **未测/不可当作已证实的项**：真实浏览器渲染/DOM/WebView2 IPC、真实网络/杀毒/冷磁盘、活动任务轮询/WS 实测、真实多项目 workflow 资源峰值与长稳 WAL、真实 Provider 延迟/计费/重试、真实导出渲染、File 后端真实规模、PostgreSQL/Redis 全部运行时指标、构建产物大小/启动。
- 所有性能优化收益在实现前都只是目标，不得引用 quick_check-bypass 模拟值作为已实现或承诺值。
