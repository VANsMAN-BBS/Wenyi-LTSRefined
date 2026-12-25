# Stage 5 性能基准框架（PERFORMANCE_BENCHMARK_FRAMEWORK）

> 状态：Stage 5 性能基准工具说明与实测结果汇总（实测/隔离测试；未修改正式业务行为）
> 基线：main @ f85d2229（2026-12-25）
> 证据标记：VERIFIED / INFERRED / UNKNOWN / CONFLICTING（依次表示实测、静态推断、未验证、冲突证据）

## 1. 范围与证据来源

- 本节汇总的基准脚本与结果位于实验目录 `_wenyi_stage5_lab/benchmarks/` 与 `_wenyi_stage5_lab/logs/`，**不在仓库内**，不参与 CI，不修改正式代码。脚本在本地进程内使用 FastAPI `TestClient`/httpx `ASGITransport`、Desktop 本地后端和真实 SQLite 副本，不调用真实 LLM/MinerU/BabelDoc 或网络服务。
- 所有真实样例运行均使用 `_wenyi_stage5_lab/samples/pristine/P1..P3` 的副本或 `_wenyi_stage5_lab/benchmarks/workspace` 中的导入副本；原始样例 `sample/` 未被写入（只读哈希校验见 [`DATA_INTEGRITY_AUDIT.md`](../../audit/reliability/DATA_INTEGRITY_AUDIT.md)）。
- 未运行项：前端渲染/浏览器指标、真实导出/PDF 渲染耗时、真实 LLM 延迟与计费、多项目真实 workflow 资源压测、合成数据上的 HTTP 基准、受控的冷 OS 文件缓存（清缓存/重启后首读）。它们均为 `UNKNOWN`。并发请求基准、冷 workspace 首次加载、续翻入队 API 与首请求前置已由主实验补充测量（§3.7）。

## 2. 工具设计（lab 脚本）

| 脚本（`_wenyi_stage5_lab/benchmarks/`） | 输出 | 作用 |
| --- | --- | --- |
| `sqlite_open_bench.py` | `sqlite_open_bench.json` | 对 P1–P3 副本测量 `state.sqlite3` 大小、原始只读 `PRAGMA quick_check`（同一连接 3 次）、`SqliteStorage(create=False, upgrade=False)` 首次 `load_manifest()`（冷/单进程未复用）、同实例二次读取、5 次新实例读取（每次含连接初始化）；打开前后 `journal_mode` 与 WAL 字节。 |
| `api_decompose.py` | `api_decompose.json` | 对 Desktop 本地 API 的 33 条请求拆解 `SqliteStorage._open_connection` 与 `_check_database_integrity` 耗时（通过测试期包装函数记录），给出 `opens`、`open_ms`、`quick_ms`、`residual_ms`。 |
| `endpoint_benchmark.py` | `endpoint_benchmark_n10.json` | 每端点 10 次请求（`TestClient`），统计耗时 min/p50/p90/p95/p99/max/mean 与响应字节数；支持环境变量 `STAGE5_SKIP_QUICK_CHECK=1` 做“若不做 quick_check”对照（脚本内 monkeypatch，非产品改动）。 |
| `scenario_benchmark.py` | `scenario_benchmark_n10_P1_P2_P3.json`、`..._noquickcheck.json` | 模拟桌面典型操作序列（`progress`/`review`/`proofreading`/`glossary`/`export`/`events` + dashboard），每个场景迭代 10 次并汇总每次场景总耗时；`STAGE5_SKIP_QUICK_CHECK=1` 时把 `_check_database_integrity` 替换为 no-op 并写入 `_noquickcheck` 文件。 |
| `resume_bench.py` / `resume_profile.py` | `resume_prep_bench_n1.json`、`resume_prep_bench_n3.json`、`logs/resume_profile.txt` | 重置最后一章 target 后启动运行，记录 `reset_ms`、`ms_to_first_call`、首次调用 operation；n=1 为首次无本地 tiktoken 缓存诊断，n=3 为风控后的稳定基线；`resume_profile.py` 用 cProfile 观察 `Orchestrator.run` 路径热点 |
| `concurrency_bench.py` / `resume_api_bench.py` / `cold_probe.py` / `sqlite_write_bench.py` / `sql_query_profile.py` | `concurrency_bench*.json`、`resume_api_bench_n3.json`、`logs/cold_probe_P2.txt`、`sqlite_write_bench.json`、`sql_query_profile.json` | 并发请求、续翻入队 API、冷 workspace 加载、写入微基准、SQL trace；结果汇总于 §3.7 |

### 2.1 指标与分位数方法

分位数实现（`endpoint_benchmark.py` 与 `scenario_benchmark.py` 相同）：

```python
def pct(values, p):
    s = sorted(values)
    rank = max(1, min(len(s), int((p / 100.0) * len(s) + 0.999999)))
    return round(s[rank - 1], 2)
```

- 采用最近秩（nearest-rank）；`mean` 为 `statistics.fmean`；耗时单位为毫秒（`time.perf_counter()` 差值）。
- **n=10 的小样本警告**：`p90` 对应第 9 个值，`p95` 与 `p99` 都等于最大值（第 10 个值），因此 `p95/p99` 在 `n=10` 下没有独立尾部含义；所有数字是单机单次批次的基线观测，不是 SLA，也不含置信区间。未控制 OS 文件缓存预热/清理，因此“冷/热”仅指进程/连接实例层面（首次打开、同实例复用、新实例），不是受控的冷缓存实验。

## 3. 实际运行结果（VERIFIED）

### 3.1 SQLite 打开与完整性检查（`sqlite_open_bench.json`）

| 样例 | DB 字节 | 原始 `PRAGMA quick_check`（3 次，ms） | 首次 `load_manifest`（含 quick_check，ms） | 同实例二次读取（ms） | 新实例读取 5 次（ms） |
| --- | ---: | --- | ---: | ---: | --- |
| P1 | 57,233,408 | 185.8 / 184.8 / 186.5 | 206.2 | 1.48 | 193.4 / 195.6 / 195.7 / 195.5 / 195.5 |
| P2 | 94,420,992 | 341.4 / 355.3 / 373.5 | 376.9 | 0.44 | 401.3 / 403.0 / 382.6 / 371.0 / 363.6 |
| P3 | 84,840,448 | 298.7 / 300.1 / 263.4 | 304.0 | 0.40 | 303.7 / 287.8 / 291.9 / 282.4 / 280.3 |

- 三个样例 `raw_quick_check_result` 均为 `ok`；打开后 `journal_mode` 为 `wal`，`wal_after_open` 均为 0 字节。
- 观察（VERIFIED）：每次新连接/新实例的首次访问都执行全库 `quick_check`，耗时约 190–400 ms，与 DB 大小正相关；同实例复用后 `load_manifest` 降至 0.4–1.5 ms。

### 3.2 API 请求拆解（`api_decompose.json`）

- 33 条请求累计总耗时 23,028.3 ms；其中 `_open_connection` 累计 21,998.2 ms（95.5%），`_check_database_integrity`（quick_check）累计 21,969.1 ms（95.4%），剩余路径耗时 1,030.2 ms。
- 每条请求触发 2–3 次打开（`LIST_PROJECTS` 为 3 次；单项目请求通常 2 次）；例：`LIST_PROJECTS` total 959.7 ms / opens 3 / open 905.4 ms / residual 54.3 ms；`P1:GET_PROJECT` 671.8 ms / opens 3 / residual 32.8 ms；`P1:CHAPTERS` 493.6 ms / opens 2 / residual 39.7 ms。

### 3.3 端点基准 n=10（`endpoint_benchmark_n10.json`）

所有已记录端点最后一次状态码均为 200，同一端点响应字节数在 10 次迭代中相同。代表性 p50（ms）：

| 端点 | p50 | min–max | 响应字节 |
| --- | ---: | --- | ---: |
| `projects_list` | 955.15 | 947.04–978.48 | 892 |
| `P1:project_detail` | 686.37 | 678.27–704.29 | 441 |
| `P1:chapters` | 463.64 | 458.38–470.65 | 7,210 |
| `P1:review_runs` | 451.12 | 445.94–460.43 | 1,077,247 |
| `P1:glossary_terms_page` | 437.93 | 434.96–453.34 | 11,841 |
| `P1:events` | 441.57 | 435.27–457.81 | 140,324 |
| `P2:project_detail` | 1,243.84 | 1,226.84–1,274.73 | 474 |
| `P2:chapters` | 844.40 | 838.70–851.25 | 6,608 |
| `P2:review_runs` | 811.57 | 805.80–826.54 | 432,203 |
| `P3:project_detail` | 971.42 | 959.66–986.36 | 489 |
| `P3:chapters` | 655.88 | 654.03–693.02 | 2,279 |
| `P3:review_runs` | 637.83 | 635.08–650.56 | 1,495,774 |

- 全部端点与字节数见 `_wenyi_stage5_lab/benchmarks/endpoint_benchmark_n10.json` 与日志 `_wenyi_stage5_lab/logs/endpoint_bench.txt`（日志为 UTF-16 编码，读取需按 UTF-16）。

### 3.4 场景基准 n=10：基线 vs “关闭 quick_check”对照（`scenario_benchmark_n10_P1_P2_P3*.json`）

| 场景 | 基线 P50（ms） | no-quickcheck 对照 P50（ms） |
| --- | ---: | ---: |
| dashboard | 1,926.23 | 76.17 |
| P1 progress / review / proofreading / glossary / export / events | 1,833.58 / 2,325.63 / 2,013.00 / 1,586.79 / 1,141.41 / 1,137.60 | 94.59 / 221.46 / 112.70 / 66.37 / 74.88 / 49.86 |
| P2 progress / review / proofreading / glossary / export / events | 3,326.21 / 4,150.06 / 3,708.96 / 2,858.91 / 2,094.07 / 2,077.59 | 99.37 / 152.80 / 109.28 / 66.25 / 78.71 / 46.91 |
| P3 progress / review / proofreading / glossary / export / events | 2,560.40 / 3,342.97 / 2,867.75 / 2,237.23 / 1,615.13 / 1,580.88 | 92.00 / 259.55 / 107.01 / 79.44 / 72.13 / 52.65 |

- 对照脚本只在测试进程内将 `SqliteStorage._check_database_integrity` 置为 no-op（`STAGE5_SKIP_QUICK_CHECK=1`），用于定位耗时来源，**不是**产品建议或已实现改动。
- 观察（VERIFIED）：在基线场景中，绝大多数请求耗时来自每次打开连接时的 quick_check；移除该检查后同一批 HTTP 场景 P50 从约 1.1–4.2 s 降到约 0.05–0.26 s。该对照掩盖了崩溃损坏检测的安全价值，不能据此直接主张移除 quick_check。

### 3.5 续跑准备（`resume_prep_bench_n1.json` / `resume_prep_bench_n3.json` 与 `logs/resume_profile.txt`）

- **首次单次诊断（`resume_prep_bench_n1.json`，n=1，环境未设本地 tiktoken 缓存目录）**：P1 重置章节 `ci=59`、23 个段落，`reset_ms=295.1`，`ms_to_first_call=5766.9`；首次调用 `operation=synopsis.chapter`。该值包含首次 tiktoken 词表缓存获取/初始化的一次性成本，**不应作为稳定续翻基线**（后续同机设置 `TIKTOKEN_CACHE_DIR` 指向已安装生产包内本地缓存后，同一路径降至秒级，见 §3.7）。
- **后续 n=3（`resume_prep_bench_n3.json`，使用本地 tiktoken 缓存）**：P1 843.1–933.4 ms（中位 852.5）、P2 1,385.1–1,425.4 ms（中位 1,387.8）、P3 1,240.0–1,260.3 ms（中位 1,257.2）到达第一条 FakeClient 请求；均为 `synopsis.chapter`。
- `resume_profile`（cProfile，P1 单次约 1.35–1.36 s，含 profiler 开销）：`_open_connection` 累计约 0.63–0.69 s，其中 `_check_database_integrity` 约 0.63 s（3 次）；`_rebuild_analysis` 约 0.65 s（其内部 SQLite `execute` 合计 0.65 s）；`_ensure_chapter_digests`/`_build_chapter_digests` 约 0.59 s（受配置/策略重建分支影响）。

### 3.6 合成数据上的耗时（VERIFIED，仅生成，不是 HTTP 基准）

合成生成器（见 [SYNTHETIC_DATASET_DESIGN.md](SYNTHETIC_DATASET_DESIGN.md)）实测单次生成总耗时：small 228.1 ms（sqlite）/ 390.8 ms（file）；medium 1,850.9 ms / 2,470.6 ms；large（50×500=25,000 段）1,466.0 ms / 1,800.6 ms。未在合成项目上运行 API/场景基准（`UNKNOWN`）。

### 3.7 并发、冷启动、续翻入队与写入基准（主实验补充，VERIFIED）

以下脚本/结果位于同一 lab `benchmarks/`，均为隔离副本；`TestClient` 或 `httpx.ASGITransport` 进程内调用，不调真实外部服务：

| 测量 | 脚本 → 结果 | 关键实测（ms，另有说明除外） |
| --- | --- | --- |
| 并发请求墙钟（n=3 轮范围） | `concurrency_bench.py` → `concurrency_bench.json`；`concurrency_bench_noquickcheck.json` | P2 `GET /chapters`：1 并发 853.8–858.7，2 并发 1,728.5–1,789.5，4 并发 **3,450.9–3,546.0**（近似 4× 串行）；P2 `/review/runs` 1 并发 821.8–836.7、4 并发 3,260.0–3,365.8；P1/P3 4 并发 `/chapters` 1,893.9–1,948.8 / 2,652.0–2,724.7。lab 关闭 quick_check 对照：P2 4 并发 `/chapters` 59.7–76.2，`/review/runs` 91.5–147.1。并发日志出现 `.schema.lock` 等待 |
| 冷 workspace 首次加载 | `cold_probe.py` → `logs/cold_probe_P2.txt` | 全新 `workspace_cold` + 全新 Python 进程，P2 顺序执行 project→workflow→chapters→stats→review_runs→review_run：合计 **5,788.1**（project 1,704.5 / workflow 468.6 / chapters 916.5 / stats 877.8 / review_runs 861.7 / review_run 958.9）；含首次索引/WAL/投影创建 |
| 续翻入队 API（n=3） | `resume_api_bench.py` → `resume_api_bench_n3.json` | `POST /projects/{pid}/resume`（仅 `LocalRuntime.enqueue` stub）：P1 958.7–1,003.8、P2 1,729.6–1,744.4、P3 1,341.3–1,366.0；每请求 **4 次** quick_check（P1 868.1–909.1、P2 1,640.9–1,653.6、P3 1,250.7–1,276.8） |
| 续翻到首条 Provider 请求前（n=3） | `resume_bench.py` → `resume_prep_bench_n3.json` | P1 中位 852.5 / P2 1,387.8 / P3 1,257.2；`FakeClient` 哨兵在首次 `complete()` 抛出 `StopBeforeProvider`，**无任何真实 Provider 请求** |
| SQLite 写微基准 | `sqlite_write_bench.py` → `sqlite_write_bench.json` | 已打开连接/预热后 `log_event` P50 约 2.0–2.1；`save_chapter`（最后小章 23–30 段）约 2.8–3.5（P1 首次 5.11）；`save_manifest` 约 0.6；WAL 177–235 KB。大章节/并发写未测 |
| SQL 查询画像 | `sql_query_profile.py` → `sql_query_profile.json` | 普通端点 7–16 条 SQL、2–3 次打开、manifest 读取 2–4 次；`review_run_latest` 为 113/77/45 条 SQL、manifest 读取 **53/35/19** 次（P1/P2/P3） |

## 4. 未测量项（UNKNOWN）

- 前端渲染/交互与 Playwright E2E 耗时（未运行）。
- DOCX/EPUB/PDF 等真实导出渲染耗时（未运行）。
- 真实 LLM 首 token/整体延迟、重试与并发限制（未运行，且禁止调用真实服务）。
- 真实多项目并发 workflow 的资源峰值、CPU/内存与长时间 WAL 增长（未运行；仅做了合成 `LocalRuntime.enqueue` 并发语义复现与单进程只读并发请求基准）。
- 受控冷 OS 文件缓存（清缓存/重启后首读）与冷磁盘耗时（未运行；冷 workspace 探针仅代表新建工作区/新进程 + 热 OS 缓存）。
- PostgreSQL/Redis 后端基准（无隔离服务）。

## 5. 复跑方式（概要）

在 lab 环境中按 `_wenyi_stage5_lab/benchmarks/` 下各脚本头部说明执行即可（脚本内硬编码 `_wenyi_stage5_lab` 路径，仅使用 lab 副本；`endpoint_benchmark.py`/`scenario_benchmark.py` 可传入 workspace 路径与迭代次数）。由于脚本不属于仓库测试，本文件只记录本次实际输出；重跑数字会随机器/缓存状态变化。

## 6. 相关文档

- [SYNTHETIC_DATASET_DESIGN.md](SYNTHETIC_DATASET_DESIGN.md)
- [TEST_INFRASTRUCTURE_DESIGN.md](TEST_INFRASTRUCTURE_DESIGN.md)
- [DATA_INTEGRITY_AUDIT.md](../../audit/reliability/DATA_INTEGRITY_AUDIT.md)
- [`packages/core/wenyi_core/storage/sqlite.py`](../../../packages/core/wenyi_core/storage/sqlite.py)（`_check_database_integrity` 约 276–307 行、`_open_connection` 约 174–274 行）
