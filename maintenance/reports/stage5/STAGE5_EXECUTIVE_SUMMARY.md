# Stage 5 执行摘要（STAGE5_EXECUTIVE_SUMMARY）

> 状态：**Stage 5 最终状态 = `PASS_WITH_REVIEW`**（实测与测试基础设施交付完成；PostgreSQL/Redis、发布构建、真实浏览器/冷磁盘/真实 Provider 验证仍被环境或阶段约束阻塞，已在各文档显式标为 `UNKNOWN`/`BLOCKED`）
> 基线：`main` @ `f85d2229`（2026-12-25，`v1.11.0-1-gf85d2229`）
> 证据标记：`VERIFIED`（本次实测/源码事实） / `INFERRED`（静态推断） / `UNKNOWN`（未测） / `CONFLICTING`（矛盾）；目标/验收/建议均为 `PROPOSED`
> 合规边界：Stage 5 仅调查、隔离实测与新增测试设施；**未修改任何业务代码、提示词、Provider 请求、API 契约、DB schema/迁移、依赖/清单、打包配置、既有测试或 Stage 2–4 文档**；未调用付费/真实模型，未写生产 PG/Redis，未做 Git 写操作；原始样例与 pristine 副本未修改，`sanple/` 已排除在 Wenyi 分析外。

---

## 第一部分：最终汇报（7 部分）

### 1. 最终结论与阶段状态

- **最终状态：`PASS_WITH_REVIEW`。** 5–6 秒体感的主因已被实测锁定并量化；真实项目副本基线、SQLite/File 契约、备份恢复、故障注入、合成数据/Fake/故障工具与打包/依赖基线均已交付；27 份新文档 + 69 个新测试通过验证。
- **需要复核/未闭环的原因**：PostgreSQL 与 Redis 无可用隔离服务（Docker daemon 停止、无本地服务二进制，按约束未启动）；无 Rust/PyInstaller/正确 Node/pnpm/Docker 工具链，任何发布构建未复现；真实浏览器渲染/WebView/冷磁盘与真实 Provider/解析/导出未测。上述项目**不是通过**，而是 `UNKNOWN/BLOCKED`。
- **核心结论一句话**：性能问题是**局部机制**（每 API 请求 2–4 个新 SQLite 连接 × 全库 `PRAGMA quick_check` × `.schema.lock` 串行）导致的，而不是正文体积或需要重写翻译核心；数据安全上已复现两个 P0（R-01 术语假检查点、R-02 账本重复计数）和一个 P1 备份风险（WAL 漏拷静默丢已提交事务），备份/恢复与损坏检测在有备份时工作正常；**不建议整体重写**。

### 2. 5–6 秒延迟：实测基线与根因排序

**用户症状与实测对应（`VERIFIED`；详细见 [REAL_PROJECT_PERFORMANCE_BENCHMARK.md](../../audit/performance/REAL_PROJECT_PERFORMANCE_BENCHMARK.md) 与 [MEASURED_PERFORMANCE_BASELINE.md](MEASURED_PERFORMANCE_BASELINE.md)）**：

| 场景 | 实测（ms） | 说明 |
| --- | ---: | --- |
| 单次 `PRAGMA quick_check` P1 / P2 / P3 | 185.8 / 355.3 / 298.7 | 随 DB 体积（54.6 / 90.0 / 80.9 MiB）增长；单次 raw 3 次采样中位 |
| P2 单 API：`GET /projects/{pid}` | P50 1,243.8 / P95 1,274.7 | 3 次连接打开；quick_check 1,223.7 ms（97.3%） |
| P2 普通读 API（chapters/stats/events/glossary 等） | P50 约 804–860 | 2 次连接打开；quick_check 占 92–97% |
| P2 审校页（真实查询组合，热缓存，n=10） | **P50 4,150.1 / P95 4,469.6** | 多查询并发在 `.schema.lock` 上近线性串行 |
| P2 冷 workspace 首次审校页 API 链（新进程） | **5,788.1** | project 1,704.5 + workflow 468.6 + chapters 916.5 + stats 877.8 + review_runs 861.7 + review_run 958.9；直接落入“5–6 秒” |
| P2 各页面 P50：进度/精读/术语/导出/事件/仪表盘 | 3,326.2 / 3,709.0 / 2,858.9 / 2,094.1 / 2,077.6 / 1,926.2 | P1 与 P3 相应更低（见基线表） |
| P2 `POST /projects/{pid}/resume` 入队 API（n=3） | 1,729.6–1,744.4 | 仅入队；其中 4 次 quick_check 1,640.9–1,653.6 ms |
| P2 `Orchestrator.run` 到第一条 Fake Provider 请求（n=3） | 1,385.1–1,425.4（中位 1,387.8） | 含 3 线程连接 quick_check + 策略/摘要重建；首调用 `synopsis.chapter` |
| 并发 4 × `GET …/chapters`（P2） | 3,450.9–3,546.0（1 并发约 854） | 近似 4× 串行；关闭 quick_check 模拟仅 59.7–76.2 ms |
| 反事实模拟（仅 lab 关闭 quick_check）：页面 P50 | 47–320 ms（P1–P3 全部场景） | **只是归因模拟，不是产品修复/承诺** |
| 小写入（已打开连接）：`log_event` / `save_chapter` / `save_manifest` | 约 2.0–2.1 / 2.8–5.1 / 0.6 ms | 写入不是当前主因 |

**根因排序**：

1. **PB-01（主导，P1）**：`LocalBackend.storage_for` 每次新建 `SqliteStorage`；`require_project`/`get_project` 打开一次读 manifest 后关闭；路由处理又 `read_storage_for`/`storage_for` 打开第二次；`GET /projects/{pid}` 还经 `chapter_summaries` 第三次打开；`GET /projects` 对 3 项目各一次；`POST /resume` 触发 4 次。`SqliteStorage._open_connection` 对每个新连接执行全库 `PRAGMA quick_check`，并在 `.schema.lock` 文件锁内进行；并发请求因此排队。源码位置：`packages/core/wenyi_core/storage/sqlite.py:134-201,276-316`、`apps/desktop/backend/wenyi_desktop/local_backend.py:357-388,520-571,1175-1184`、`packages/backend/wenyi_backend/routers/{dependencies,projects,chapters}.py`、`apps/desktop/backend/wenyi_desktop/main.py:282-304`。
2. **PB-02（次级，P1）**：Review 详情投影 N+1 manifest 读取：`review_items` 逐章 `load_chapter`，每次重新读/解析 `manifest.json`；`/review/runs/{rid}` SQL 113/77/45 条、manifest 读取 53/35/19 次（P1/P2/P3）。
3. **PB-03（P1，前端渲染指标 `UNKNOWN`）**：Review 响应重复/全量：`/review/runs` 0.43–1.50 MB、`/review/runs/{rid}` 0.84–3.11 MB；关闭 quick_check 后审校页仍 153–260 ms（进程内 JSON）。
4. **PB-04（P1）**：续翻入队/启动重复打开 + 策略/摘要重建/多线程连接 quick_check；详见 [TRANSLATION_RESUME_PERFORMANCE.md](../../audit/performance/TRANSLATION_RESUME_PERFORMANCE.md)。
5. **PB-05（P2）**：页面查询瀑布/轮询与 WS 失效未统一（活动任务轮询叠加 quick_check 未实测）；其余见 [PERFORMANCE_BOTTLENECK_INVENTORY.md](../../audit/performance/PERFORMANCE_BOTTLENECK_INVENTORY.md)。

> **证据边界**：以上均为单机 Windows 11 x64、Python 3.12.10、进程内 ASGI、热 OS 文件缓存；真实浏览器渲染/WebView2 IPC/WS、冷 OS 磁盘缓存、真实 Provider TTFB、真实多项目 workflow 资源压测未测（`UNKNOWN`）。样本项目均为 `done`，活动任务轮询未实测。[USER_PERCEIVED_LATENCY_AUDIT.md](../../audit/performance/USER_PERCEIVED_LATENCY_AUDIT.md)

### 3. 数据安全与备份恢复结论

- **已复现的 P0 缺陷（`VERIFIED`，真实代码路径、无真实 Provider 请求）**：
  - **R-01**：术语抽取遇 429/超时/5xx/连接断/响应丢失/空响应/坏 JSON 时静默返回 `[]`，`extract_and_store` 全 0 摘要，`extract_batch_glossary` 仍写 `batch_glossary_extracted` 并使 `completed_batch_glossary_keys(7)=={"0:1"}` → **术语缺失 + 假检查点**；无正文丢失/重复计费；仅事件 summary 全 0 可观察。
  - **R-02**：两个 `UsageCoordinator` 共享同一 `UsageTracker`，真实 2 次调用后账本 calls=**3**、tokens=30（应 2/20），再次 flush → calls=4、tokens=40；**账本重复计数**，File 与 SQLite 一致；无自动账单核对。
  - **R-16**：`UsageTracker.record(..., None, ...)` 不增加 calls/tokens（运行时行为已确认；实际计费 `UNKNOWN`）。
- **已复现的 P1/P2 风险**：**B-01** 运行中仅复制 `state.sqlite3` 会静默丢失 WAL 中已提交事务（A3：6,899→6,898 行、marker 0/1，副本却 `quick_check=ok` 且可打开）；**R-03** `run_steps` translate→assemble 主锁间隙 1.17 ms，并发短锁写者成功进入持锁 80.33 ms（整章回写实际覆盖数据未复现）；**R-05** 模拟导出依赖失败残留 `partial.epub`、取消等待渲染 493.4 ms 且仍 publish（真实导出器/worker 未测）；**R-06** `LocalRuntime.enqueue` 10 次→10 个并发任务无全局上限（真实资源压测未测）；**R-11** File `state_lock` 嵌套/外层失败不回滚，SQLite savepoint 正常回滚。
- **备份/恢复（9/9 组 `ok=true`，`VERIFIED`，隔离 lab 真实规模副本）**：A1 在线 `Connection.backup` ×3 每项目全部通过（P1/P2/P3 中位 305.9/466.0/423.9 ms；逻辑摘要=源，恢复文件 raw 哈希=备份）；A2 关闭后整目录复制/恢复 ×3 逐文件 SHA-256 9/9 一致（备份中位 29.4/50.6/50.1 ms，恢复中位 28.7/46.8/37.9 ms）；A3 WAL 漏拷演示（a 丢失，b/c/d 保留）；A4 改写一页后 `quick_check`/Wenyi 打开（214.0 ms 抛 `database_corrupt`）拒绝，恢复备份后完整性/摘要/manifest 全通过；A5 持读快照+未提交写事务下在线备份 315.5 ms 成功，含已提交、正确排除未提交。**未测**：PostgreSQL/Redis、Desktop 更新恢复端到端、File 真实样例、Windows 锁定/磁盘耗尽/高并发写。
- **原始样例/合规**：Wenyi 项目 27/27 文件（247,026,194 B）与初始清单一致（`integrity/final_verification.json`），pristine P1/P2/P3 各 9/9 一致；`sanple/` 排除；所有写入只在 `_wenyi_stage5_lab/`。
- **数据安全 Top 5 修复**：① R-02 账本幂等/单写者；② R-01 失败不写检查点、固定“抽取成功→术语 upsert→检查点事件”顺序、失败可重试；③ R-03 双写者回归 + 整段书级锁或章节 revision/CAS；④ B-01/B-02 在线备份/停写关库为默认、禁止只拷主库、清单+`quick_check`+逻辑摘要+独立目录恢复演练；⑤ R-10 Web 删除改可回滚墓碑 + 隔离 PG/Redis 补齐契约/恢复验证。详见 [DATA_SAFETY_ASSESSMENT.md](DATA_SAFETY_ASSESSMENT.md)、[DATA_LOSS_RISK_ASSESSMENT.md](../../audit/reliability/DATA_LOSS_RISK_ASSESSMENT.md)、[BACKUP_AND_RESTORE_VALIDATION.md](../../audit/reliability/BACKUP_AND_RESTORE_VALIDATION.md)。

### 4. 三个数据库后端对比与存储契约

| 后端 | 职责/权威 | Stage 5 实测/契约结果 | 未测/阻塞 |
| --- | --- | --- | --- |
| **SQLite（Desktop）** | `state.sqlite3` 为项目唯一权威（artifacts/全量 JSON、events 记录、术语/冲突、修订、reader 投影）；catalog 另库 | File/SQLite 共享契约各 **10/10**；WAL/`synchronous=FULL`/`busy_timeout=5000`/每连接 `quick_check`；`state_lock` 用 savepoint 支持嵌套回滚；备份 A1–A5 通过；损坏拒绝；但每请求 2–4 次 quick_check 是性能主因 | catalog 备份/恢复、Desktop 更新快照端到端、大章节/并发写/长稳 WAL 未测 |
| **File（CLI）** | `manifest.json` + `chapters/ch*.json` + `events.jsonl` + `usage*.json`；术语嵌 `glossary.db` | 共享契约 10/10；显式差异：`state_lock` 无嵌套/外层回滚（File 留下写入，SQLite 回滚）、正式状态名通用写入被拒（SQLite 接受）、只读范围/事件行形状差异；关闭后整目录复制恢复通过 | 真实 File 样例、运行中复制、损坏 JSON 注入、掉电/目录 fsync（R-17 静态）、性能未测 |
| **PostgreSQL（Web）** | Web 项目/章节/译文/修订/术语/冲突/用量/事件/导出/任务唯一权威（`db/schema.sql`）；`DATA_DIR` 仅源文/解析缓存/导出产物 | **未运行**：`postgres_contract_hook` 返回 `status=not_run, claimed=false`；静态：`psycopg_pool.ConnectionPool` 1–16、workflow/export/assemble 专用连接 session advisory lock、`state_lock` 用 `pg_advisory_xact_lock`+savepoint | 本机无 PG/PG 服务、Docker daemon 停止；契约/锁/重入/池/同步 DB 调用/备份恢复/Web 删除全部 `UNKNOWN` |
| **Redis（Web 运行时）** | **非权威**：Arq 队列、进度/实时统计/缓存/发布订阅；不存项目权威状态 | 未运行、不在 `Storage` 协议内；静态 Compose 使用 AOF；未验证 TTL/降级/恢复 | 无 Redis 服务/未启动 Docker；全部 `UNKNOWN` |

- 详细职责矩阵与源码依据：[DATABASE_BACKEND_BENCHMARK.md](../../audit/database/DATABASE_BACKEND_BENCHMARK.md)；共享契约：[STORAGE_CONTRACT_TEST_REPORT.md](../../audit/database/STORAGE_CONTRACT_TEST_REPORT.md)；查询/锁画像：[DATABASE_QUERY_AND_LOCK_PROFILE.md](../../audit/database/DATABASE_QUERY_AND_LOCK_PROFILE.md)。

### 5. 测试设施、合成数据、打包与依赖基线

- **新增测试设施（`packages/core/tests/stage5/`，10 个文件 / 69 用例）**：**69 passed, 1 warning in 6.63s**（最终复跑，`_wenyi_stage5_lab/logs/stage5_infra_pytest_final.txt`）；`ruff check`/`format --check` 通过；无 skip/xfail。包含 `synthetic.py`、`fake_provider.py`（10 种离线 provider 场景，含真实 `provider_retry`）、`faults.py`（默认关闭、仅 pytest 启用的故障注入）、`integrity.py`（快照/差异/完整性/missing-uncommitted-inconsistent-tool_caused/指纹）、`storage_contract.py`（10 场景 + 显式差异 + 不伪造 PG hook）；4 个测试文件 49+3+5+12。详见 [TEST_COVERAGE_AND_GAPS.md](TEST_COVERAGE_AND_GAPS.md)。
- **合成数据（`VERIFIED`，lab 输出）**：small 10×100=1,000 段（228.1 ms sqlite/390.8 ms file；DB 540,672 B）；medium 100×300=30,000 段（1,850.9/2,470.6 ms；DB 13,066,240 B）；large 50×500=25,000 段（1,466.0/1,800.6 ms；DB 10,870,784 B）；同档 File/SQLite 的 `content_sha256`/`source_sha256`/计数完全一致，完整性 0 发现，固定 seed 可复现。**不是 500×500 或 100×500**；伪词文本不能用于翻译质量/语言检测评估。
- **打包基线（`VERIFIED`，只读已安装包）**：v1.11.0 安装目录 **286 文件 / 93,266,455 B（88.95 MiB）**；`sidecar/` 83.5%（74.27 MiB），`wenyi-engine.exe` 16,515,248 B，内嵌 PYZ 16,142,742 B / 4,247 模块条目 / 模块压缩字节 15,898,209 B；`openai` 18.5% + `google` 9.7% = 28.3% 的 PY 模块压缩字节；`_epub_native.pyd` 7,245,824 B（6.91 MiB）；6 个 `EXCLUDED_MODULES` 在包内不存在；资源/dist-info/许可证齐全；旧 v1.7.1 副本为残留未使用。sidecar 启动：`--help` 中位 545.28 ms（n=7），完整到 `WENYI_READY` 中位 1,608.90 ms（n=5，热缓存、隔离临时 data-dir，不含 Tauri/WebView/前端）。**未构建** wheel/CLI onefile/sidecar/Tauri/NSIS/Docker 镜像；产物大小与节省 `UNKNOWN`。
- **依赖基线（静态清单/锁 + lab 实测）**：Python `uv.lock` 114 包（5 workspace + 1 virtual root + 108 registry，0 多版本）；直接外部运行时声明去重 27、根 dev 新增 9、全仓直接外部 36 唯一名；core/cli/backend/api/desktop 运行时闭包 registry 44/51/49/65/67（win32+3.12 导出 pin 适用 42/49/47/61/59）；JS pnpm 5 importers/518 package keys/512 唯一名/6 个多版本名；Rust 根 550 包、core native 116 包；lab venv 104 dist/151,723,479 B（144.70 MiB，不代表安装包）。关键导入中位（n=7）：`wenyi_core` 10.0 ms、`documents` 707.8、`orchestrator` 1,075.0、`desktop.main` 1,359.9、`application` 1,444.6。
- **EPUB 核心结论**：纯 EPUB 读写实测只急切需要 `pydantic(+pydantic_core)`、`bs4`、`lxml` 与原生 `_epub_native`；`pypdf` 是 `documents`/`assemble.writer`/`orchestrator` 的可避免急切导入（带 `cryptography`/`httpx`）；`latex2mathml`/`markdown-it-py`/`mdit-py-plugins` 仅 MinerU PDF 路径使用且代码级已懒加载但仍是必需依赖并被收集；`openai`/`google-genai` 已懒加载但被 PyInstaller 收集。裁剪必须按 D2 先拆 `pypdf` 急切边，再 D3 extras/feature；**Rust 单一 cdylib 未 feature 化前，删 Python 适配不会缩小 `_epub_native.pyd`**。详见 [DEPENDENCY_BASELINE.md](../../audit/packaging/DEPENDENCY_BASELINE.md)、[PACKAGING_BASELINE.md](../../audit/packaging/PACKAGING_BASELINE.md)、[EPUB_CORE_DEPENDENCY_ANALYSIS.md](../../audit/packaging/EPUB_CORE_DEPENDENCY_ANALYSIS.md)。

### 6. 阻塞、未知与限制（决定 `PASS_WITH_REVIEW` 的依据）

| 编号 | 阻塞/限制 | 证据（`VERIFIED` 环境事实） | 后果（`UNKNOWN`） |
| --- | --- | --- | --- |
| B-S5-01 | PostgreSQL 不可用 | 无 `psql/postgres/pg_ctl/initdb`；Docker 客户端 29.8.0 但 `com.docker.service` Stopped、`docker info` 失败；未启动 Docker | Web 存储契约/锁/池/重入/`pg_dump`+`DATA_DIR` 恢复/R-08/R-09/R-10 全部未测 |
| B-S5-02 | Redis 不可用 | 无 `redis-server/redis-cli`，Docker 同上 | Arq 队列/进度/缓存/TTL 降级/AOF 恢复全部未测 |
| B-S5-03 | 发布构建不可复现 | 无 `cargo`/`rustc`/`rustup`、PyInstaller、`makensis`、Docker daemon；Node v24.22.1 < `^26.13.0`，`pnpm` 探测失败；无构建产物目录 | core wheel/sdist、CLI onefile、sidecar、Tauri/NSIS、Web 镜像未构建；前端 typecheck/build 未运行 |
| B-S5-04 | 真实浏览器/渲染/冷磁盘未测 | 性能 harness 仅到进程内 ASGI + Python JSON 解析；未运行 Playwright/WebView；OS 文件缓存热 | 真实体感、React/DOM/长任务、WS、重启后冷读未测 |
| B-S5-05 | 真实外部服务未调用（设计约束） | 无真实 Provider/key/MinerU/BabelDOC/真实导出；仅 Fake/模拟/静态 | 真实 SDK 解析/网络/重试/计费/质量/真实导出清理未测 |
| B-S5-06 | 只读与隐私边界 | 原始样例 Wenyi 27 文件 0 变化；所有写入仅在 lab；`sanple/` 排除且未执行 | 真实样例不可直接用于写入实验 |
| B-S5-07 | 已安装副本并存 | v1.11.0（当前基线）与旧 v1.7.1 残留；未修改安装目录/未查卸载注册表 | 旧副本清理状态 `UNKNOWN` |
| — | 性能口径限制 | 单机/热缓存/进程内、n=10（P95=P99=max）、quick_check-bypass 为归因模拟 | 数字不是 SLA/承诺；修复后必须复测 |
| — | 未复现的静态风险 | R-04/R-07/R-08/R-09/R-12/R-13/R-14/R-17/R-18/R-19/R-20 等仍为 Stage 4 静态/未知；R-03 覆盖数据结果、R-05 真实 worker 清理、R-06 真实资源压测未做 | 不得当作已证实，也不得当作已排除 |

### 7. 建议（Top 5 性能、Top 5 数据安全、重写建议、下一步）

- **是否重写**：**不建议整体重写。** 主因是局部连接/完整性检查机制，反事实模拟显示消除重复 quick_check 后页面 P50 47–320 ms；保留成熟翻译核心与回填链路、按 B0→B1→B2 渐进修复风险更低、收益更集中。裁剪按 Stage 4 D2→D3 渐进。详见 [NEXT_STAGE_RECOMMENDATIONS.md](NEXT_STAGE_RECOMMENDATIONS.md)。
- **Top 5 性能优化（`PROPOSED`，目标待实测）**：
  1. **PB-01/B-06**：同请求复用 `SqliteStorage`/连接，去除 `require_project`/`get_project`/`chapter_summaries`/`project_write` 重复打开；把每连接全库 `quick_check` 改为受控缓存/库身份版本/启动或低频验证（**不得直接删除**，保留 `database_corrupt` 拒绝语义）。目标普通读 API 从 0.44–1.27 s 降至业务/序列化下限、并发不再线性。
  2. **PB-02**：消除 `review_items`/`load_chapter` 的 N+1 manifest 读取（19–53 次 → 常数 ≤1）。
  3. **PB-03**：Review API 摘要/分页 + 前端按需加载/虚拟化（列表/详情 0.43–3.11 MB 降一个数量级，目标待浏览器实测）。
  4. **PB-04**：续翻/启动路径去重打开；策略未变且缓存有效时跳过多余 `_rebuild_analysis`/`ensure_chapter_digests` 重建，保持策略指纹/缓存身份与用量正确。
  5. **PB-05**：前端统一 query-key/失效/轮询注册表、WS 驱动、补齐 `chapterIssues`、减少首屏瀑布。
- **Top 5 数据安全修复（`PROPOSED`，优先于/并行性能）**：① R-02 账本幂等/单写者；② R-01 失败不写检查点/不返回空成功、固定成功→upsert→事件顺序、失败可重试；③ R-03 双写者回归 + 整段书级锁或章节 revision/CAS；④ B-01/B-02 在线备份/停写关库为默认、WAL 安全备份、清单+`quick_check`+逻辑摘要+独立恢复演练；⑤ R-10 Web 删除改可回滚墓碑 + 隔离 PG/Redis 补齐验证。
- **下一步顺序**：P0 数据安全修复 → B0 基线/CI 固化 → B1 性能止血 → B2 连接/完整性策略与 Review 瘦身 → 数据安全续项（R-03/B-01/R-05/R-06）→ B3/B4 调度/术语 → B5 打包/依赖裁剪 → B6 前端/Web 验证 → B7 可观测性。需用户先决策：D-S5-01 完整性检查策略、D-S5-02 性能批次授权、D-S5-03 P0 修复排期、D-S5-04 API 契约兼容、D-S5-05 隔离 PG/Redis 环境、D-S5-06 构建与外部集成授权、D-S5-07 不整体重写/按 D2→D3 裁剪。

---

## 第二部分：36 问直答

> 说明：以下 36 问按 Stage 5 关注域组织，覆盖延迟诊断、基线、数据库/契约、备份恢复、故障注入/数据安全、测试工具、打包/依赖与决策；答案均给出证据等级与详细文档入口。

| # | 问题 | 直接回答 | 证据 |
| ---: | --- | --- | --- |
| 1 | 真实 5–6 秒延迟是否复现？哪些操作？ | **是**（harness/副本层面）：P2 冷 workspace 审校页 API 链 **5,788.1 ms**；热缓存审校页 P50 4,150.1/P95 4,469.6 ms，精读 3,709.0、进度 3,326.2；真实浏览器额外耗时未测（`UNKNOWN`） | `VERIFIED` [REAL_PROJECT_PERFORMANCE_BENCHMARK.md](../../audit/performance/REAL_PROJECT_PERFORMANCE_BENCHMARK.md) |
| 2 | 首要根因是什么？ | 每 API 请求新建 2–4 个 `SqliteStorage`，每次新连接对 55–90 MiB DB 执行全库 `PRAGMA quick_check`（单次 0.19–0.40 s，占响应 92–97%），且在 `.schema.lock` 上串行；页面多查询叠加成 4–6 s | `VERIFIED` [USER_PERCEIVED_LATENCY_AUDIT.md](../../audit/performance/USER_PERCEIVED_LATENCY_AUDIT.md) |
| 3 | 为什么每请求 2–4 次打开？来源？ | `require_project`→`get_project` 开一次读 manifest 并关闭；路由再 `read_storage_for`/`storage_for` 开第二次；`GET /projects/{pid}` 的 `chapter_summaries` 第三次；`GET /projects` 对 3 项目各一次；`POST /resume` 经 `require_project`+`project_write` 前后检查共 4 次；每实例连接缓存不跨请求 | `VERIFIED` 源码+计数 [DATABASE_QUERY_AND_LOCK_PROFILE.md](../../audit/database/DATABASE_QUERY_AND_LOCK_PROFILE.md) |
| 4 | quick_check 单次多少、随什么增长？ | raw 中位：P1 185.8 ms（54.6 MiB）/P2 355.3 ms（90.0 MiB）/P3 298.7 ms（80.9 MiB）；同实例复用读取仅 0.4–1.5 ms，新实例 193–403 ms。成本随 DB 体积近似线性 | `VERIFIED` `sqlite_open_bench.json` |
| 5 | 是正文/译文数据量或大 JSON 造成吗？ | **不是主因**。DB 字符 91–94% 是 Review 历史 artifacts，P2 events 记录占 artifact_records 字符约 99%；正文并不大；2 字节响应 `/issues` 仍 442–823 ms；大响应 Review 仅额外数十至约 120 ms。但 Review 载荷 0.84–3.11 MB 与 N+1 是修复主因后的次级重点 | `VERIFIED` [REVIEW_LOADING_PERFORMANCE.md](../../audit/performance/REVIEW_LOADING_PERFORMANCE.md) |
| 6 | 只是前端渲染/网络/冷启动吗？ | **不是**。热缓存进程内每个新连接仍做 quick_check；冷 workspace 新进程再加首次索引/WAL/投影到 5.79 s；真实浏览器/WebView/网络/重启后冷磁盘未测（`UNKNOWN`），可能使体感更高 | `VERIFIED` 机制 + `UNKNOWN` 边界 |
| 7 | 并发多查询是并行还是叠加？ | **近似线性串行**：P2 `/chapters` 1/2/4 并发 853.8–858.7 / 1,728.5–1,789.5 / 3,450.9–3,546.0 ms；`/review/runs` 4 并发 3,260.0–3,365.8 ms；日志出现 `.schema.lock` 等待；关闭 quick_check 模拟下 4 并发仅 59.7–76.2 ms | `VERIFIED` `concurrency_bench.json` |
| 8 | 断点续翻为何慢？点后到首 Provider 请求前发生什么？ | 入队 API（4 次 quick_check）P1 0.96–1.00 / P2 1.73–1.74 / P3 1.34–1.37 s；`Orchestrator.run` 到首条 Fake 请求（多线程连接 quick_check + 策略/摘要重建/tiktoken）P1 0.84–0.93 / P2 1.39–1.43 / P3 1.24–1.26 s；首调用 `synopsis.chapter`。本次 lab 配置指纹不同触发 `_rebuild_analysis`；同策略真实路径未测。无真实模型请求 | `VERIFIED` [TRANSLATION_RESUME_PERFORMANCE.md](../../audit/performance/TRANSLATION_RESUME_PERFORMANCE.md) |
| 9 | Review 页面为何慢？载荷多大、N+1 在哪？ | P2 审校页 P50 4,150.1/P95 4,469.6 ms（主因 quick_check，并发放大）；`/review/runs` 0.43–1.50 MB、`/review/runs/{rid}` 0.84–3.11 MB；详情 SQL 113/77/45 条、manifest 重读 53/35/19 次；`review_items` 逐章 `load_chapter` 每次重读 manifest | `VERIFIED` [REVIEW_LOADING_PERFORMANCE.md](../../audit/performance/REVIEW_LOADING_PERFORMANCE.md) |
| 10 | 写入/保存慢吗？ | 不是当前主因：已打开连接上 `log_event` P50 2.0–2.1 ms、最后小章 `save_chapter` 2.8–5.1 ms、`save_manifest` 约 0.6 ms；大章节整章回写/高并发写/慢盘/断电未测（`UNKNOWN`） | `VERIFIED` `sqlite_write_bench.json` |
| 11 | 局部优化还是需要重构？先做什么？ | 主因可局部修复：先 B0 基线，再 B1 同请求复用/去重打开，再 B2 重新设计每连接 quick_check（受控缓存/库身份/启动或低频检查，非直接删除）并修 N+1；连接生命周期/锁/API 瘦身/前端失效属后续结构批次；不建议整体重写 | `VERIFIED` 实测 + `PROPOSED` 计划 |
| 12 | 清除 quick_check 后还剩多少？能当承诺吗？ | 仅 lab 进程 monkeypatch 模拟：页面 P50 降至 47–320 ms（P1–P3），如 P2 审校页 4,150.1→152.8、精读 3,709.0→109.3、事件 2,077.6→46.9；**只是归因上界参考，不是产品修复，不能承诺** | `VERIFIED` 模拟 [REAL_PROJECT_PERFORMANCE_BENCHMARK.md](../../audit/performance/REAL_PROJECT_PERFORMANCE_BENCHMARK.md) §4 |
| 13 | 三个真实项目规模与主基准是谁？ | P1 60 章/2,881 段/DB 57.2 MB/1,063 artifacts；P2 55 章/3,169 段/DB 94.4 MB/7,369 artifacts/36,574 records；P3 17 章/4,634 段/DB 84.8 MB/1,042 artifacts/4,487 reader_segments/2 review runs。**P2** 为性能主基准（DB 最大、单请求最高），P1/P3 为对照 | `VERIFIED` [MEASURED_PERFORMANCE_BASELINE.md](MEASURED_PERFORMANCE_BASELINE.md) §1 |
| 14 | 单端点与页面基线是多少？ | 单端点 P2：project_detail P50 1,243.8/P95 1,274.7，普通读约 804–861 ms，workflow/config/exports 414–433 ms；P1 普通读约 442–533 ms，P3 约 630–750 ms。页面热缓存 P2：审校 4,150.1、精读 3,709.0、进度 3,326.2、术语 2,858.9、导出 2,094.1、事件 2,077.6、仪表盘 1,926.2 ms P50 | `VERIFIED` `endpoint_benchmark_n10.json`、`scenario_benchmark_n10_P1_P2_P3.json` |
| 15 | 冷 workspace 首次加载多少？ | P2 全新 workspace + 新进程顺序审校 API 链 **5,788.1 ms**（project 1,704.5 + workflow 468.6 + chapters 916.5 + stats 877.8 + review_runs 861.7 + review_run 958.9）；含首次索引/WAL/投影；Windows 重启后冷磁盘未测 | `VERIFIED` `logs/cold_probe_P2.txt` |
| 16 | 哪些没测，数字能当 SLA 吗？ | 未测：真实浏览器/React/WebView2/WS、重启后冷磁盘、真实网络/杀毒、活动任务轮询、真实多项目 workflow 资源、真实 Provider/MinerU/BabelDOC/计费、真实导出、PG/Redis、发布构建。全部为单机热缓存进程内 n=10（P95=P99=max）单次基准，**不是 SLA，也不含置信区间** | `VERIFIED` 边界 + `UNKNOWN` |
| 17 | SQLite/File/PostgreSQL/Redis 各自职责与权威？ | SQLite=Desktop 每项目唯一权威 `state.sqlite3`（另 catalog）；File=CLI 项目状态权威（manifest/chapters/events/usage/嵌入 glossary.db）；PostgreSQL=Web 唯一可备份状态权威（`DATA_DIR` 只存源文/缓存/导出）；Redis=Web 运行时非权威（队列/进度/缓存/发布订阅），丢失可由 Resume/重导出恢复（具体降级未测） | `VERIFIED` 静态/文档 + 部分实测 [DATABASE_BACKEND_BENCHMARK.md](../../audit/database/DATABASE_BACKEND_BENCHMARK.md) |
| 18 | File 与 SQLite 存储契约一致吗？差异？ | 共享 10 场景各 **10/10** 通过；显式差异：`state_lock` 嵌套/外层失败 File 不回滚、SQLite savepoint 回滚（R-11）；`write_artifact("manifest.json"/"chapters/..")` File 拒绝、SQLite 接受；事件行 SQLite 多 `_id`/`_ts`；只读范围/初始化键不同（已登记）；关闭后整目录复制恢复与在线备份语义已验证 | `VERIFIED` [STORAGE_CONTRACT_TEST_REPORT.md](../../audit/database/STORAGE_CONTRACT_TEST_REPORT.md) |
| 19 | PostgreSQL 实测结果如何？为何没测？ | **未运行（BLOCKED/UNKNOWN）**：本机无 `psql/postgres/pg_ctl/initdb`，Docker 客户端存在但 `com.docker.service` Stopped、`docker info` 失败，按约束未启动 Docker/未装服务；`postgres_contract_hook` 仅返回 `status=not_run, claimed=false`，不伪造通过。迁移/锁/池/备份恢复/Web 删除均待隔离 PG 验证 | `VERIFIED` 环境 + `UNKNOWN` 结果 |
| 20 | Redis 实测结果如何？ | **未运行（BLOCKED/UNKNOWN）**：无 `redis-server/redis-cli`，Docker 不可用；Redis 不在 `Storage` 协议内，静态为 Web Arq 队列/进度/缓存/发布订阅 + AOF；TTL/降级/恢复未验证 | `VERIFIED` 环境 + `UNKNOWN` 结果 |
| 21 | 备份/恢复测了什么、结果如何？ | 9/9 组通过（lab 真实规模副本）：A1 在线 backup ×3 每项目（P1/P2/P3 中位 305.9/466.0/423.9 ms，逻辑摘要=源，恢复文件 raw=备份）；A2 关闭后整目录复制/恢复 ×3（9/9 SHA-256 一致；备份中位 29.4/50.6/50.1 ms）；A3 WAL 演示；A4 损坏页检测（Wenyi 214.0 ms 抛 `database_corrupt`）并从备份恢复；A5 并发读+未提交写在线备份 315.5 ms 含已提交/排除未提交 | `VERIFIED` [BACKUP_AND_RESTORE_VALIDATION.md](../../audit/reliability/BACKUP_AND_RESTORE_VALIDATION.md) |
| 22 | 运行中只复制 `state.sqlite3` 会怎样？ | **静默丢失 WAL 中已提交事务**：A3 源 6,899 行→副本 6,898 行、marker 0/1，副本仍 `quick_check=ok` 且 Wenyi 可正常打开但读不到事件；带 `-wal/-shm`、在线 backup、干净关闭后复制均保留。**禁止运行中只复制主库** | `VERIFIED` A3 / `test_stage5_backup_restore.py` |
| 23 | 数据库损坏如何检测/恢复？验收标准是什么？ | 改写一页后 `quick_check` 报错，Wenyi 打开 214.0 ms 抛 `WenyiError(code="database_corrupt")` 拒绝且不覆盖；从已知良好备份恢复到独立目录后完整性/逻辑摘要/manifest 全通过；无备份时无内置修复。在线备份 raw 哈希可不同于活动源（因 WAL/页面布局），**不能以 raw 哈希相等验收**；应验收 `quick_check`/`integrity_check`+逐表行数/逻辑摘要一致+Wenyi 打开，且恢复文件 raw 哈希=备份 | `VERIFIED` A1/A4 |
| 24 | 哪些数据安全风险已实测复现？ | R-01（术语失败静默为空+假完成检查点）、R-02（共享 tracker 账本重复计数 1→3→4，File/SQLite）、R-16（无 usage 样本不入账）、R-11（File state_lock 无回滚）、B-01（运行中只复制主库丢 WAL 已提交事务）、R-03 锁间隙（1.17 ms，写者进入 80.3 ms）、R-05 模拟导出失败残留/取消仍发布、R-06 enqueue 10 并发无上限 | `VERIFIED` [DATA_SAFETY_ASSESSMENT.md](DATA_SAFETY_ASSESSMENT.md) |
| 25 | R-01 的具体后果、恢复与检测？ | 7 种失败（429/5xx/timeout/connection_drop/response_lost/empty/invalid_json）`extract` 均返回 `[]` 无异常，`extract_and_store` 全 0，事件 `batch_glossary_extracted` 1 条，`completed_batch_glossary_keys(7)=={"0:1"}`。后果：**术语抽取结果丢失 + 检查点假成功**，续跑跳过该批次；不丢正文、不重复计费；只能人工清检查点重抽；仅事件 summary 全 0 可观察，无报错 | `VERIFIED` `repro_r01_r02.json`、`test_r01_*` |
| 26 | R-02 的具体后果？真实多扣费了吗？ | 两个 `UsageCoordinator` 共享一个 `UsageTracker`：真实 2 次调用后账本 calls=3、tokens=30（应 2/20），再次 flush→calls=4/tokens=40；File/SQLite 一致。后果是**账本/预算/报表重复计数**，不是实际多调用 Provider；复现中 provider 仅被调用 2 次，因此未证明真实多扣费。无自动账单核对/告警 | `VERIFIED` `repro_r01_r02.json`、`test_r02_*` |
| 27 | R-03/R-05/R-06 复现了什么？哪些仍未证实？ | R-03：File+合成 TXT `run_steps` 主锁间隙 1.17 ms，并发短锁写者成功进入并持锁 80.33 ms；**整章回写覆盖已提交编辑未构造/未证实**。R-05：模拟 `ExportDependencies` 失败后私有 `partial.epub` 残留；取消后等待 493.4 ms 且仍 `publish`；**真实导出器/worker 清理未测**。R-06：`LocalRuntime.enqueue` 10 次→10 并发任务、无上限；**真实多项目 CPU/内存/DB 压测未测** | `VERIFIED` 脚本结果 + `UNKNOWN` 边界 |
| 28 | R-11 的 File `state_lock` 差异是什么？ | 共享契约实测：File `state_lock` 只有 OS 锁，嵌套失败/外层抛错后内层与外层写入仍持久（`lock/inner.json`、`outer.json`、`second.json` 留下）；SQLite 用 `BEGIN IMMEDIATE`/`SAVEPOINT` 正确回滚，外层读不到嵌套未提交写入。影响：File 上复合写失败可能部分持久；PG 同类行为未测 | `VERIFIED` `storage_contract_report.json` |
| 29 | 数据安全 Top 5 修复是什么？ | ① R-02 账本单写者/幂等+崩溃窗口测试；② R-01 失败不写检查点/不返回空成功，固定成功→upsert→事件顺序，失败可重试；③ R-03 双写者回归+整段书级锁或 revision/CAS；④ B-01/B-02 WAL 安全备份默认化、禁止只拷主库、清单+quick_check+逻辑摘要+独立恢复演练；⑤ R-10 Web 删除墓碑/可回滚 + 隔离 PG/Redis 补齐验证 | `PROPOSED` [DATA_SAFETY_ASSESSMENT.md](DATA_SAFETY_ASSESSMENT.md) §6 |
| 30 | 新增测试多少、覆盖什么、是否通过？ | `packages/core/tests/stage5/` 10 个文件、**69 用例全部通过**（最终 `69 passed, 1 warning in 6.63s`）；infrastructure 49（合成/provider/故障/完整性）、storage_contract 3（File/SQLite 10 场景 + PG hook 不伪造）、backup_restore 5（SQLite）、reliability_baseline 12（R-01/R-02/R-16 基线特征化）；无 skip/xfail；`ruff check`/`format --check` 通过；无既有测试修改 | `VERIFIED` [TEST_COVERAGE_AND_GAPS.md](TEST_COVERAGE_AND_GAPS.md) |
| 31 | 合成数据生成器规模/可复现/跨后端如何？ | small 10×100=1,000 段（sqlite 228.1 ms/540,672 B；file 390.8 ms/471,241 B）；medium 100×300=30,000 段（1,850.9/2,470.6 ms；DB 13,066,240 B）；large 50×500=25,000 段（1,466.0/1,800.6 ms；DB 10,870,784 B）；6 次生成完整性 0 发现；同档 File/SQLite `content_sha256`/`source_sha256`/计数一致、同 seed 可复现、换 seed 变；纯伪词文本不能用于语言/翻译质量评估 | `VERIFIED` [SYNTHETIC_DATASET_DESIGN.md](../../knowledge/testing/SYNTHETIC_DATASET_DESIGN.md) |
| 32 | Fake/fallback Provider 与故障注入覆盖什么、边界？ | `fake_provider.py` 10 场景（normal/delay/timeout/connection_drop/response_lost/429/5xx/empty/truncated/invalid_json），`ScriptedFakeProvider` 走真实 `provider_retry`：瞬态重试 1 次成功、429 耗尽发 `llm_retry_wait`+`llm_retry_exhausted`、truncated 不重试。`faults.py` 默认关闭、非 pytest 禁止启用；支持 `at_call`/`times`/回调/守卫，验证 save.before 不写入、save.after 已写但报错、commit.after 已提交且重试幂等、provider.after 已收响应、模拟 export 前后置。边界：只离线替身/测试期注入，不验证真实 SDK/网络/计费/真实导出/worker | `VERIFIED` [FAULT_INJECTION_FRAMEWORK.md](../../knowledge/testing/FAULT_INJECTION_FRAMEWORK.md) |
| 33 | 完整性工具能检查什么？原始样例校验结果？ | 工具：快照/差异/`missing`/`uncommitted`/`inconsistent`/`tool_caused` 分类、File 逐文件哈希、SQLite `quick_check`/表行数/索引指纹、manifest 大小+SHA-256 校验、不写回被测目录。原始样例 Wenyi 项目 **27/27 文件、247,026,194 B 与清单一致**（`final_verification.json`）；pristine P1/P2/P3 各 9/9 一致；`sanple/` 排除在 Wenyi 分析外；三份真实库只读 `quick_check=ok`、`user_version=3` | `VERIFIED` [DATA_INTEGRITY_AUDIT.md](../../audit/reliability/DATA_INTEGRITY_AUDIT.md) |
| 34 | 依赖基线（Python/JS/Rust）与已安装包基线？ | Python：`uv.lock` 114 包（5 workspace + 1 virtual root + 108 registry，0 多版本）；直接外部运行时去重 27，dev 新增 9，全仓直接外部 36 唯一名；运行时闭包 registry core/cli/backend/api/desktop=44/51/49/65/67；JS：5 importers/518 keys/512 唯一名/6 多版本名；Rust：根 550、core native 116；lab venv 104 dist/144.70 MiB（非安装包）。已安装 v1.11.0 Desktop：286 文件/93,266,455 B（88.95 MiB），sidecar 83.5%，`wenyi-engine.exe` 16.5 MB + PYZ 4,247 模块、PY 压缩字节 15,898,209 B（`openai` 18.5%+`google` 9.7%=28.3%）；sidecar `--help` 中位 545.28 ms，完整 READY 中位 1,608.90 ms | `VERIFIED` [DEPENDENCY_BASELINE.md](../../audit/packaging/DEPENDENCY_BASELINE.md)、[PACKAGING_BASELINE.md](../../audit/packaging/PACKAGING_BASELINE.md) |
| 35 | 哪些构建未复现？EPUB 核心依赖实际需要什么/如何裁剪？ | 未构建：core wheel/sdist、CLI onefile、Desktop sidecar、Tauri/NSIS 安装器、Web 镜像（无 Rust/PyInstaller/正确 Node/pnpm/makensis/Docker daemon）；产物大小/节省 `UNKNOWN`。纯 EPUB 读写只急切需要 `pydantic`+`pydantic_core`、`bs4`、`lxml`、`_epub_native`；`pypdf` 是可避免急切污染（`documents`/`assemble.writer`/`orchestrator`）；`latex2mathml`/`markdown-it-py`/`mdit-py-plugins` 仅 MinerU 使用且已懒加载但仍是必需并被收集；`openai`/`google-genai` 已懒加载但被收集。按 D2 拆 `pypdf` 急切导入→D3 PDF/Provider extras+Rust feature；当前 PYZ 占比不是削减承诺 | `VERIFIED` 观察 + `PROPOSED` [EPUB_CORE_DEPENDENCY_ANALYSIS.md](../../audit/packaging/EPUB_CORE_DEPENDENCY_ANALYSIS.md) |
| 36 | 性能 Top 5、是否重写、下一步与决策？ | Top 5 性能：PB-01 去重连接+完整性检查策略、PB-02 Review N+1、PB-03 Review 载荷/前端按需、PB-04 续翻/启动前置、PB-05 前端失效/轮询。**不建议整体重写**。下一步：P0 修复→B0 基线→B1 止血→B2 策略/契约→数据安全续项→B3/B4→B5→B6→B7。待决策：D-S5-01 完整性策略、D-S5-02 性能批次、D-S5-03 P0 排期、D-S5-04 API 兼容、D-S5-05 隔离 PG/Redis、D-S5-06 构建/外部集成授权、D-S5-07 不重写/按 D2→D3 裁剪 | `PROPOSED` [NEXT_STAGE_RECOMMENDATIONS.md](NEXT_STAGE_RECOMMENDATIONS.md) |

---

## 第三部分：交付物与状态依据

### 3.1 Stage 5 新文档（27 份；完整索引见 [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md)）

- **性能专项（6）**：[USER_PERCEIVED_LATENCY_AUDIT](../../audit/performance/USER_PERCEIVED_LATENCY_AUDIT.md)、[REAL_PROJECT_PERFORMANCE_BENCHMARK](../../audit/performance/REAL_PROJECT_PERFORMANCE_BENCHMARK.md)、[TRANSLATION_RESUME_PERFORMANCE](../../audit/performance/TRANSLATION_RESUME_PERFORMANCE.md)、[REVIEW_LOADING_PERFORMANCE](../../audit/performance/REVIEW_LOADING_PERFORMANCE.md)、[PERFORMANCE_BOTTLENECK_INVENTORY](../../audit/performance/PERFORMANCE_BOTTLENECK_INVENTORY.md)、[DATABASE_QUERY_AND_LOCK_PROFILE](../../audit/database/DATABASE_QUERY_AND_LOCK_PROFILE.md)。
- **数据库/可靠性/打包审计（9）**：[DATABASE_BACKEND_BENCHMARK](../../audit/database/DATABASE_BACKEND_BENCHMARK.md)、[STORAGE_CONTRACT_TEST_REPORT](../../audit/database/STORAGE_CONTRACT_TEST_REPORT.md)、[BACKUP_AND_RESTORE_VALIDATION](../../audit/reliability/BACKUP_AND_RESTORE_VALIDATION.md)、[DATA_LOSS_RISK_ASSESSMENT](../../audit/reliability/DATA_LOSS_RISK_ASSESSMENT.md)、[FAILURE_INJECTION_REPORT](../../audit/reliability/FAILURE_INJECTION_REPORT.md)、[DATA_INTEGRITY_AUDIT](../../audit/reliability/DATA_INTEGRITY_AUDIT.md)、[DEPENDENCY_BASELINE](../../audit/packaging/DEPENDENCY_BASELINE.md)、[PACKAGING_BASELINE](../../audit/packaging/PACKAGING_BASELINE.md)、[EPUB_CORE_DEPENDENCY_ANALYSIS](../../audit/packaging/EPUB_CORE_DEPENDENCY_ANALYSIS.md)。
- **测试知识/工具（4）**：[SYNTHETIC_DATASET_DESIGN](../../knowledge/testing/SYNTHETIC_DATASET_DESIGN.md)、[TEST_INFRASTRUCTURE_DESIGN](../../knowledge/testing/TEST_INFRASTRUCTURE_DESIGN.md)、[FAULT_INJECTION_FRAMEWORK](../../knowledge/testing/FAULT_INJECTION_FRAMEWORK.md)、[PERFORMANCE_BENCHMARK_FRAMEWORK](../../knowledge/testing/PERFORMANCE_BENCHMARK_FRAMEWORK.md)。
- **Stage 5 报告（8）**：本摘要、[MEASURED_PERFORMANCE_BASELINE.md](MEASURED_PERFORMANCE_BASELINE.md)、[DATA_SAFETY_ASSESSMENT.md](DATA_SAFETY_ASSESSMENT.md)、[TEST_COVERAGE_AND_GAPS.md](TEST_COVERAGE_AND_GAPS.md)、[BLOCKER_AND_RISK_REGISTER.md](BLOCKER_AND_RISK_REGISTER.md)、[NEXT_STAGE_RECOMMENDATIONS.md](NEXT_STAGE_RECOMMENDATIONS.md)、[VALIDATION_REPORT.md](VALIDATION_REPORT.md)、[DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md)。

### 3.2 最终状态为何是 `PASS_WITH_REVIEW` 而非 `PASS` 或 `BLOCKED`

- **PASS 的部分**：全部可在本机隔离环境完成的 Stage 5 工作已完成并验证：真实项目副本性能基线、主因实测与归因、SQLite/File 契约、备份恢复/损坏/WAL/并发、R-01/R-02/R-16 基线复现、R-03/R-05/R-06 补充复现、合成数据三档 × 两后端、Fake/故障/完整性工具、69 个新测试通过、打包/依赖只读基线、原始样例未变、27 份文档与链接/格式校验。
- **REVIEW/未闭环的部分**：PostgreSQL/Redis（B-S5-01/02）、发布构建（B-S5-03）、真实浏览器/冷磁盘（B-S5-04）、真实外部服务（B-S5-05）为环境或约束阻塞；对应结论均未标通过。这些缺口不影响已交付主因诊断与测试设施的价值，但阻止给出 `PASS`。同时 P0 数据安全缺陷（R-01/R-02）与 P1 性能主因需要用户批准并在后续批次修复，不属于 Stage 5 可自行修改的范围。
- **不是 `BLOCKED`**：Stage 5 核心目标（解释 5–6 秒、建立性能/存储/备份/故障/合成/打包基线与测试设施、给出可执行修复清单）均可交付并已实测验证；阻塞只影响 Web 后端、构建、真实浏览器/外部服务的验证范围。
