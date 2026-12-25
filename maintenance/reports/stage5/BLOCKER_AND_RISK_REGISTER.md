# Stage 5 阻塞与风险登记（BLOCKER_AND_RISK_REGISTER）

> 状态：Stage 5 最终登记（合并环境阻塞、实测风险、未验证项与用户决策点；未修改正式业务；所有处置建议为 `PROPOSED`）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测/环境事实） / `INFERRED`（静态推断） / `UNKNOWN`（未测） / `CONFLICTING`（矛盾）

---

## 1. 环境/阶段阻塞（已核实，非假设）

| 阻塞 ID | 阻塞内容 | 核实证据（`VERIFIED`） | 影响的 Stage 5 交付 | 解除条件 |
| --- | --- | --- | --- | --- |
| **B-S5-01** | PostgreSQL 无法建立隔离实例 | PATH 无 `psql`/`postgres`/`pg_ctl`/`initdb`；Docker 客户端 29.8.0 存在但 `com.docker.service` 为 Stopped，`docker info` 无法连接 daemon；按约束**未启动 Docker Desktop**、未安装任何服务 | PostgreSQL 存储契约、迁移、锁/重入/池、Web 备份恢复（`pg_dump`+`DATA_DIR`）全部未测；`postgres_contract_hook` 返回 `status=not_run, claimed=false` | 提供可丢弃的隔离 PG 测试实例与 `WENYI_TEST_DATABASE_URL`，或显式授权启动隔离 Docker |
| **B-S5-02** | Redis 无法建立隔离实例 | PATH 无 `redis-server`/`redis-cli`；Docker 同上不可用 | Web Arq 队列/进度/缓存/TTL/降级/AOF 恢复未测 | 提供隔离 Redis 测试实例与 `WENYI_TEST_REDIS_URL` |
| **B-S5-03** | 无法复现任何发布构建 | 缺 `cargo`/`rustc`/`rustup`、PyInstaller（lab venv 无、PATH 无）、`makensis`、可用 Docker daemon；Node v24.22.1 低于 `engines.node ^26.13.0`，`pnpm` 版本探测失败；仓库无 `dist/`、`release-assets/`、sidecar、`.venv/`、`node_modules/`、`target/` 等产物 | `wenyi-core`/`wenyi-cli` wheel/sdist、CLI onefile、Desktop sidecar 重建、Tauri/NSIS 安装器、Web 镜像全部未构建；产物大小/启动/裁剪节省 `UNKNOWN`；前端 typecheck/build 未运行 | 提供完整工具链与隔离构建环境（或预构建产物 + 可追溯版本）；按 [打包基线](../../audit/packaging/PACKAGING_BASELINE.md) §5 流程测量 |
| **B-S5-04** | 真实浏览器/WebView/渲染未测 | 未运行 Playwright/前端构建；性能 harness 仅到进程内 ASGI + JSON 解析 | 真实用户端到端体感、React 渲染/DOM/长任务、WebView2 IPC、WS 首帧/重连、冷 OS 缓存均 `UNKNOWN`；当前 5–6 秒解释为 in-process 基线 + 冷 workspace 探针 + 合理推断 | 合规 Node/pnpm 环境 + 真实/打包 WebView/浏览器性能剖析（含冷缓存/磁盘条件） |
| **B-S5-05** | 不调用真实模型/外部解析/计费服务（设计约束） | 全阶段无真实 Provider key/请求；Provider 场景只用 Fake；MinerU/BabelDOC/真实导出未运行 | 真实 SDK/网络/超时/重试/计费/解析延迟/错误文本泄露/质量影响均 `UNKNOWN`；离线测试不得替代真实集成验收 | 经用户授权的受控外部集成测试（限额、脱敏、独立账号、账单核对） |
| **B-S5-06** | 原始样本只读与隐私边界 | 原始 `sample` 的 Wenyi 27 文件复核 27/27 未变（`final_verification.json`）；所有写入只在 `_wenyi_stage5_lab/`；`sanple/` 为无关安装包/压缩包目录，已从 Wenyi 分析排除且未执行其中任何内容 | 不能把真实项目直接作为写入测试库；官方文档仅以 P1/P2/P3 别名与统计量出现 | 保持只读；任何后续真实样例实验只在 lab 副本进行 |
| **B-S5-07** | 本机两份 Desktop 安装副本 | 已安装 v1.11.0（286 文件/93,266,455 B；PE 版本 1.11.0）与旧 v1.7.1 残留（262 文件/88,690,385 B）；以 v1.11.0 为基线，未运行/改动任一安装目录、未查卸载注册表 | v1.7.1 来源/清理状态 `UNKNOWN`（推断为旧安装残留）；不将其作为当前基线 | 如需清理由用户在安装/卸载流程中处理，本阶段不改动 |

---

## 2. 实测确认的风险（数据安全 + 性能/资源）

### 2.1 数据安全/可靠性风险

| ID | 级别 | 风险 | 状态/证据 | 处置（PROPOSED） |
| --- | --- | --- | --- | --- |
| **R-01** | P0 | 术语抽取失败静默为空并写完成检查点 | **已复现**（7 种失败场景；`repro_r01_r02.json`、`test_r01_*`） | 失败不写检查点/不返回空成功；成功→upsert→事件顺序提交；失败批次可重试 |
| **R-02** | P0 | 共享 `UsageTracker` 的两协调器重复计数 | **已复现**（File/SQLite，2 次调用账本 calls=3→4；`repro_r01_r02.json`、`test_r02_*`） | 单写者/请求幂等键/账本版本；补崩溃窗口注入 |
| **R-03** | P1 | `run_steps` 锁间隙 + 整章回写可能覆盖并发编辑 | 锁间隙**已复现**（1.17 ms 间隙、写者进入持锁 80.3 ms）；数据覆盖未构造 | 双写者回归 + 长锁/CAS/revision；评估叙事 |
| **B-01** | P1 | SQLite 运行中仅复制 `state.sqlite3` 丢 WAL 中已提交事务 | **已复现**（A3：marker 0/1、行 6,898 vs 6,899、副本仍 quick_check ok） | 只允许在线备份或停写关库；文档/UI/更新快照禁止只拷主库 |
| **R-10** | P1 | Web 项目删除先删文件后删行、无墓碑 | 静态；PG/Redis 阻塞未测（B-S5-01/02） | 墓碑/重命名后删行 + 失败注入；隔离 PG 验证 |
| **R-11** | P2 | File `state_lock` 嵌套/外层失败无回滚 | **已复现**（共享契约：File 留下部分写入；SQLite 正确回滚） | 统一回滚语义或禁止 File 复合写依赖；文档化 + 回归 |
| **R-05** | P2 | 导出失败/取消私有目录未清理、取消不抢占 | 模拟依赖**已复现**（失败残留 `partial.epub`；取消等待 493.4 ms 且仍 publish）；真实导出器/worker 未测 | 失败/取消清理（try/finally）+ 取消策略评审 + 真实导出集成测试 |
| **R-06** | P2 | Desktop workflow 无全局并发上限 | `LocalRuntime.enqueue` **已复现**（10 并发测试任务，无上限）；真实资源压力未测 | 全局/每存储并发配额、关停/恢复期限；N=1/2/4/8 压测 |
| **R-16/R-15** | P3 | 无 usage 样本/探活不入账 | R-16 运行时行为**已复现**；计费影响 `UNKNOWN` | 与供应商账单/用量口径核对；必要时记录缺失 usage 指标 |
| **R-04/R-07/R-08/R-09/R-12/R-13/R-14/R-17/R-18/R-19/R-20** | P1–P3 | 取消不中断 HTTP、Review 旧轮、PG 锁重入/删除、Precision、Desktop 取消监控、File 无目录 fsync、错误文本、前端失效、可观测性 | 静态/未复现（Stage 4 结论）；PG/Redis/浏览器/导出环境缺失 | 按 Stage 4 风险清单在对应隔离环境补测；修复批次见 [NEXT_STAGE_RECOMMENDATIONS.md](NEXT_STAGE_RECOMMENDATIONS.md) |
| **B-02/B-03/B-04/B-05** | P2 | 备份缺自动校验/演练、损坏且无备份不可恢复、Web 成对备份未验证、Desktop 更新恢复未端到端 | 有备份恢复 A4 已实测；其余未测/静态 | 备份清单+逻辑摘要+独立恢复演练；PG+DATA_DIR 成对演练；Desktop 升级/回滚演练 |

### 2.2 性能/资源风险

| ID | 级别 | 风险 | 实测摘要 | 处置 |
| --- | --- | --- | --- | --- |
| **PB-01 / B-06** | P1（最高） | 每 API 请求 2–4 个新 `SqliteStorage`，每连接全库 `quick_check`（约 0.19–0.40 s）并在 `.schema.lock` 串行 | P2 单 API 0.81–1.27 s（quick_check 占 92–97%）；审校页 P50 4.15 s / 冷 workspace 5.79 s；4 并发 ≈ 4×；关闭 quick_check 模拟页面 47–320 ms | 同请求连接/存储复用 + 去除重复打开；重新设计完整性检查（缓存/生命周期/损坏信号），不得削弱损坏检测；需 ADR/用户批准 |
| **PB-02** | P1 | `review_items` N+1 manifest 读取 | `/review/runs/{rid}` SQL 113/77/45 条，manifest 读取 53/35/19 次 | 一次加载 manifest/批量章节/共享存储复用 |
| **PB-03** | P1（前端指标 `UNKNOWN`） | Review API 载荷重复/全量（0.84–3.11 MB 详情、0.43–1.50 MB 列表） | 关闭 quick_check 后审校页仍 153–260 ms（in-process JSON） | 列表摘要 DTO + 详情 items 分页/按需加载；前端虚拟化/按需 |
| **PB-04** | P1 | 续翻入队/启动重复打开 + 策略/摘要重建 | 入队 API P2 1.73 s（4 次 quick_check 1.65 s）；core 到首 Fake 请求 0.84–1.43 s；首次 `synopsis.chapter` | 入队复用连接/manifest；策略命中时跳过冗余重建、保留缓存身份；worker 多线程连接打开治理 |
| **PB-05** | P2 | 前端查询瀑布/轮询 + `chapterIssues` 缺失效 | 页面查询组合实测；活动任务轮询未测 | 统一 query-key/失效/轮询注册表；WS 驱动补齐 |
| **PB-06/PB-09/PB-07** | P2 | 大章节整章回写/长稳 WAL；多项目 workflow 并发；Web PG 池/锁/同步 DB 调用 | 小写入 2–5 ms；大章节/真实并发/PG 均未测 | 先建基线再决定；隔离 PG/Redis 后按 Stage 4 Q-DB 计划测 |
| 证据风险 | — | 性能数字为单机热缓存进程内，非 SLA；n=10 P95=P99=max；quick_check 模拟非修复收益 | 见 [MEASURED_PERFORMANCE_BASELINE.md](MEASURED_PERFORMANCE_BASELINE.md) §1/§9 | 后续修复后按同 harness + 真实浏览器/冷缓存复测；不得把模拟值当承诺 |

---

## 3. 需用户决策/批准的事项（Agent 不自行决定）

| 决策 | 选项/建议 | 影响 |
| --- | --- | --- |
| **D-S5-01 完整性检查策略** | 建议保留“损坏必须拒绝打开”，将每连接全库 `quick_check` 改为受控缓存/按库身份与版本/启动或低频检查/后台校验 + 连接复用；不直接删除检查 | 直接决定 5–6 秒主因修复幅度与损坏检测延迟；需 ADR 与损坏/并发测试 |
| **D-S5-02 性能批次授权** | 建议先批准 B0 基线固化 + B1 止血（同请求复用/去重）；随后 B2 连接与完整性策略、B3 调度/保存模型；PB-02/PB-03/PB-04 可随 B1/B2 进行 | 决定后续实现范围与时序；未批准前 Stage 5 不修改业务代码 |
| **D-S5-03 P0 数据安全修复** | 建议立即排期 R-02、R-01（独立于性能批次），翻转基线测试并补回归 | 账本/术语检查点正确性；不修复会持续累积假检查点与账本偏差 |
| **D-S5-04 API 契约变更** | PB-03（Review 摘要/分页）会改变响应结构，需定兼容窗口/版本化；PB-05 涉及前端与 Web 保留决策 | 跨后端 DTO、前端、旧客户端兼容 |
| **D-S5-05 Web 后端验证环境** | 需授权提供隔离 PG/Redis（或可丢弃 Docker 测试环境）以解除 B-S5-01/02；本阶段未启动 Docker | 决定 Web 存储/队列/备份能否进入下一阶段验收 |
| **D-S5-06 构建与外部集成授权** | 需完整工具链构建环境；真实 Provider/MinerU/BabelDOC 测试需单独授权、限额与脱敏 | 解除 B-S5-03/05，得到真实产物大小/启动与真实外部延迟/计费 |
| **D-S5-07 重写/裁剪路线** | 建议**不整体重写**；保留成熟翻译核心与回填链路，按 B0→B1→B2 渐进修复主因，按 Stage 4 D2→D3 处理 PDF/Provider 依赖裁剪 | 避免高风险重写；性能主因是局部连接/完整性检查问题 |

---

## 4. 事实 / 推断 / 未知

- **事实（`VERIFIED`）**：§1 环境阻塞（无 PG/Redis/Rust/PyInstaller/正确 Node/Docker daemon）；R-01/R-02/R-16/R-11/B-01/R-03 锁间隙/R-05 模拟/R-06 enqueue 已复现；PB-01 的 quick_check 主导耗时与并发串行实测；原始 Wenyi 27 文件未变；`sanple/` 已排除；Stage 5 未修改业务代码/配置/依赖/既有测试/Stage 2–4 文档。
- **推断（`INFERRED`）**：真实浏览器/冷磁盘/活动任务轮询会使用户体感延迟高于进程中位数；PB-03 大载荷在真实浏览器解析/渲染成本较高；R-03 整章回写可能覆盖间隙写者；R-06 无上限在真实多项目下可能资源争用。
- **未知（`UNKNOWN`）**：§1/§2 标记的全部未测项（PG/Redis、构建、浏览器、真实 Provider/解析/导出、Desktop 更新恢复、大章节/并发写/掉电、R-04 等静态风险）。
