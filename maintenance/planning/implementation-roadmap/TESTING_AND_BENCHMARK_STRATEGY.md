# Stage 4 测试与基准策略（TESTING_AND_BENCHMARK_STRATEGY）

> 状态：Stage 4（架构规划；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有架构决策/路线均为 `PROPOSED`（未获批准）

**本阶段没有运行任何测试、构建、lint、类型检查、打包、基准、故障注入、真实服务或真实模型调用。** 本文中的测试数量/文件数全部是 Stage 3 的**静态源码计数**（标 `STATIC`），不是收集/通过数；所有性能指标只有定义与采集方法，**没有任何实测数字**（基线待 B0 获批并实际运行后生成；在此之前不得填写或引用任何未经测量的数值）。本文为 [REFACTORING_BATCHES.md](REFACTORING_BATCHES.md) 与 [RISK_AND_ROLLBACK_PLAN.md](RISK_AND_ROLLBACK_PLAN.md) 提供验证方法、故障注入矩阵、基准口径和批次门禁；内容全部为 `PROPOSED`，不构成执行授权，也不替代 `AGENTS.md` 的验证规则。

**基线事实声明**：Stage 3 的源码调查/审计/测试计数均来自只读静态检查（`git ls-files`、文件读取、AST/文本计数），`RUNNING_GAPS` 中 G-01（无任何运行验证）、G-02（未连接真实外部服务）、G-03（无真实打包/WebView 运行）仍成立（见 [INVESTIGATION_GAPS.md](../../reports/stage3/INVESTIGATION_GAPS.md)）。本阶段没有改变这些事实。

---

## 1. 当前测试资产盘点（STATIC；来自 Stage 3）

### 1.1 Python 测试（STATIC，未运行）

| 测试域 | 根目录 | `.py` 文件 | `test_*.py` | `def test_`（全部） | 顶层 `def test_` | 静态计数来源 |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Core | `packages/core/tests` | 190 | 175 | 2,152 | 1,584 | Stage 3 `TESTING_AND_CI.md` §2.1 |
| CLI | `packages/cli/tests` | 15 | 14 | 109 | 76 | 同上 |
| Shared backend | `packages/backend/tests` | 46 | 45 | 218 | 218 | 同上 |
| Web API | `apps/api/tests` | 33 | 30 | 198 | 198 | 同上 |
| Desktop backend | `apps/desktop/backend/tests` | 42 | 39 | 372 | 372 | 同上 |
| **合计** |  | **326** | **303** | **3,049** | **2,448** | Stage 3；Stage 4 只读抽查 `^def test_` 顶层匹配仍为 2,448（STATIC） |

- `FakeClient` 在 Python 测试目录中约 636 处文本引用（STATIC，Stage 3），是离线模型测试的主要替身；测试设计不访问真实模型/网络（`AGENTS.md` 规则，`VERIFIED` 规则文本）。
- `pytest` 配置：`--strict-markers --basetemp=.pytest-tmp --dist loadgroup`；marker `integration`（需隔离 PostgreSQL/Redis 或 opt-in Docker 服务）、`packaging`（构建分发/打包资源检查）；静态 `skip`/`skipif`/`xfail` 匹配约 31 行（STATIC；Stage 2 旧口径 Core 17 行，`CONFLICTING` 口径差异，不能直接相加比较）。
- 集成条件（`STATIC`，来自 `apps/api/tests/conftest.py:38-43` 等）：未设 `WENYI_TEST_DATABASE_URL` 时依赖 `pg_pool` 的 PG 测试整体 skip；未设 `WENYI_TEST_REDIS_URL` 时 `test_web_metrics.py`、`test_worker_state_review.py`、`test_project_routes.py` 的部分测试 skip；`pytest.mark.integration` 约 6 处（Stage 3 静态）。PG 锁/删除测试中部分使用 fake psycopg/连接（`test_storage_pg_session_lock.py`、`test_storage_pg_state_lock.py`、`test_project_deletion.py`）。
- `packaging` marker 静态 2 处；`desktop.yml` 显式运行 `-m packaging packages/core/tests/test_release_packaging.py packages/core/tests/test_desktop_updates.py`；离线回归用 `-m "not integration and not packaging"`（STATIC）。

### 1.2 Rust 与前端测试（STATIC，未运行）

| 资产 | 静态数量 | 位置/边界 | 说明 |
| --- | --- | --- | --- |
| Desktop Rust `#[test]` | 210（2 个 `#[ignore]`：Linux GTK 菜单需显示、Linux D-Bus 通知需隔离 session） | `apps/desktop/src/**/*.rs` 内联（约 5,724 行测试） | 单实例、进程协议、导出/拖放、诊断、更新闸门、通知、迁移复制等单侧逻辑 |
| Core 原生 Rust 测试 | 由 `cargo test --manifest-path packages/core/rust/Cargo.toml` 在 CI 运行 | `packages/core/rust` | EPUB/DOCX/PDF/HTML/FB2/TXT 原生解析/导出/编辑；部分经 PyO3 从 Python 侧覆盖；`test_panic_injection.py` 仅 `panic-injection` feature |
| Web Playwright spec | 56 个 `*.spec.ts` | `apps/web/tests` | 多为 2 行包装，调用共享 `packages/ui/tests/e2e/*` |
| Desktop Playwright spec | 36 个 `*.spec.ts` | `apps/desktop/frontend/tests` | 共享 suite + 凭证/更新/诊断/拖放等桌面适配测试 |
| 共享 UI Node 测试 | 9 个 `*.test.mjs` | `packages/ui/tests` | 边界/公开导出/错误解码/样式/路由/预热/术语导入/性能口径等 |
| 其他 JS 测试 | `scripts/dev/desktop.test.mjs`、`docs/.vitepress/docs.test.mjs` | 脚本/文档 | 对应 CI job |
| 前端 E2E 真实边界 | Playwright 启动 Vite dev（4173/4174），以 `page.route`/`routeWebSocket` 注入 `fakeApi()`，Desktop 以 `addInitScript` 注入 `window.__WENYI_DESKTOP__`/`__TAURI_INTERNALS__` | Web/Desktop spec | 验证共享 UI 行为 + 适配器调用序列；**不验证**真实 HTTP/WS 服务、真实 Tauri IPC/对话框、WebView2/WKWebView/WebKitGTK 渲染或打包产物 |
| 前端性能 | `proofreading-performance.ts` 仅 `PLAYWRIGHT_PERF=1` 启用；65,000 合成段落、mock HTTP/WS、Vite dev；断言挂载行数/未变化行不重渲染 | `packages/ui/tests`/共享 e2e | 只度量该 mock 场景，不代表真实 SQLite/API/WebView 性能 |

### 1.3 CI 工作流与门禁现状（STATIC，未运行）

- `tests.yml`：`changes` 路径过滤；`contract` 仅 PR 比较 base/head OpenAPI（漂移不直接失败，只触发后续 E2E）；`python` 矩阵 3.10/3.12 + PostgreSQL 16 + Redis 7 服务（Rust `cargo test`、Ruff、Pyright 仅 3.12、离线 pytest + report-only coverage、集成 pytest `-n 2 --reruns 1`、wheel 构建/资源校验）；`python-windows` 仅 Ruff + 两个文件语义测试；`web` 做 schema/tokens/双端 typecheck/build/前端边界；`e2e` 矩阵 web(Chromium)/web-webkit/desktop，CI 下 `retries: 1`；nightly 才加性能项目（`VERIFIED` 静态配置，Stage 3 `TESTING_AND_CI.md` §5–§6）。
- `desktop.yml`：PR 仅 Linux + Windows（tier=test/smoke 或 full 视路径）；非 PR 4 平台 full；Core/backend-only PR 不进入 full 打包 tier；`cargo nextest`、Desktop backend pytest、`-m packaging` 指定文件、sidecar 构建/Windows 安装卸载 smoke 等；macOS 打包只在非 PR 矩阵（STATIC）。
- 其他：`build.yml`（CLI 单文件多平台构建 + 版本/资源/架构校验）、`publish-pypi.yml`（上游仓库 guard；个人仓库不发布）、`docs.yml`（docs 构建 + Pages guard）。
- 已知门禁缺口（Stage 3）：无 JS/TS lint/format、无 Rustfmt/Clippy；Playwright 缓存键 `1.63.0` 与依赖 `1.65.1` 不一致；E2E `retries:1`、集成 `--reruns 1` 可能掩盖 flake；覆盖率仅报告无 fail-under；真实打包 WebView 无自动化验收；PG/Redis 集成在本地默认 skip；静态计数口径不一（3,049 vs 2,448；skip 31 vs 旧 17，`CONFLICTING`）。均已登记（TD-09/TD-32/TD-07 等），本阶段未改变。

---

## 2. 主要测试缺口（映射到 Stage 4 批次）

| 缺口 ID | 缺口（当前证据） | 风险/影响 | 目标补齐（批次/方法） |
| --- | --- | --- | --- |
| G-S4-T01 | 关键路径缺自动化：共享 `UsageTracker` 两存活协调器、抽取失败不 checkpoint、`review_results.py` 直测、默认无 token/空签名、Web 删除崩溃窗口、PG 跨实例重入（Stage 3 `STABILITY_REVIEW.md` §8、TD-09） | 高风险缺陷可在全绿下存在 | B0 夹具/故障注入 + B1/B2/B3 指定回归（F-01…F-37） |
| G-S4-T02 | PG/Redis 集成默认跳过；锁/删除测试用 fake；缺服务时仍显式 skip | 真实并发/事务语义未验证 | 隔离 PG/Redis job 强制运行（§6）；缺服务 fail；不把 skip 当通过 |
| G-S4-T03 | 无 Rust↔Python 升级/备份 roundtrip fixture（TD-07/Q-12） | 升级后首启恢复可能失败 | B2 跨语言 fixture（Rust 生成→Python 恢复；反向计划）纳入 CI |
| G-S4-T04 | 无故障注入/崩溃点回归（存储 journal、墓碑、导出、租约、术语迁移） | 半写/孤儿/双计/恢复错 | B0.2 注入工具 + 各批故障矩阵（§5） |
| G-S4-T05 | 无 glossary 独立域/M:N 迁移/影子对比测试（尚未有新结构） | 术语丢失/顺序/缓存风险 | B4 迁移/影子/回退/保序测试（F-09/F-36） |
| G-S4-T06 | 无 Job lease/取消/幂等/重复投递/长请求测试；Desktop 无并发上限/关停期限测试（TD-13 相关） | 重复执行/误杀/卡死 | B3 状态机/故障/并发/隔离 PG+SQLite 测试 |
| G-S4-T07 | 真实打包 WebView/更新恢复/原生文件对话框未自动化；更新恢复真实链路未被单次集成贯穿（Q-14） | 发布前才暴露 | B0/B5 打包 smoke + B6/B7 真实 WebView 冒烟清单（nightly/发布前）；mock 不冒充 |
| G-S4-T08 | 无系统 fuzz/property/golden 语料；`.pyi`/PyO3 JSON payload 手写无一致性检查（TD-20） | 畸形输入/跨语言漂移 | B7（获批后）最小语料/字段一致性/静态 `.pyi` 检查；fuzz 不阻塞普通 PR |
| G-S4-T09 | 无性能基线；只有 mock 前端性能用例；无内存/锁/查询计数/重试/用量回归（TD-09/TD-18/TD-19） | 无法证明优化/退化 | B0 基准 harness+基线；§10 指标；B7 门禁 |
| G-S4-T10 | 前端无运行时响应校验；WS 重连/丢帧/乱序/后台恢复与 `chapterIssues` 失效缺测试；Desktop 控制路由无生成契约 | 陈旧视图/错误显示/契约漂移 | B6 运行时校验/注册表/WS 模拟/E2E/schema-only 生成 |
| G-S4-T11 | 无可选组件/extras 安装矩阵（隔离/裁剪后）；无导入副作用断言（`import wenyi_core`/`formats.documents`/`writer` 是否急切加载 `pypdf`/`mineru_*`/`pdf_bridge`/`pdf_babeldoc`）；无能力注册表/`OptionalComponentUnavailable`/`/capabilities` 与真实一致测试；AGPL/依赖边界扫描未成门禁 | 最小核心不可安装/漏依赖/功能缺失时 `ImportError`/AGPL 违规 | B0.8 D0 基线 + B5 能力/懒加载/打包冒烟矩阵（F-33/F-40）+ AGPL/边界检查 |
| G-S4-T12 | 无迁移备份/回滚演练自动化；备份契约只各自合成测试；无“升级时存在运行中任务/中断续跑/回滚后旧版打开”的场景测试 | 回滚失败/数据丢失/升级后旧版拒开 catalog | B0.3 工具 + 各批迁移前备份/恢复/回滚演练（风险计划 §3）+ §6.4 迁移场景；F-06/F-08/F-09/F-26/F-27/F-39 |
| G-S4-T13 | lint/format/类型门禁不足（无 JS lint、无 Rustfmt/Clippy、UI 无独立 typecheck、TS 双版本、未用依赖） | 质量退化/工具不一致 | B5/B7 经用户批准后以基线 allowlist 渐进引入；本阶段不动 |
| G-S4-T14 | 无 DB 访问嫌疑的实测（`quick_check`、整章写放大/WAL、两阶段账本每批开销、连接池/事件循环、`project_write` 跨 `await enqueue`、PG 专用连接占用等 Q-DB-01…Q-DB-15）；无 D0 依赖闭包/产物体积基线 | 无法验证 B2/B3 的收益或退化 | B0 基准 harness + DB 审计 §8 测量计划；§10 指标表；结果全部需实际测量（当前无数字） |

---

## 3. 目标测试金字塔（Stage 4 批次适用；`PROPOSED`）

| 层级 | 名称/目的 | 典型测试（示例） | 确定性/依赖 | 运行时机/门禁 |
| --- | --- | --- | --- | --- |
| L0 | 静态与架构契约 | Ruff/pyright（已有）；`test_architecture_boundaries.py`、`test_backend_boundaries.py`、前端 `platform-boundaries`/`public-surface`、`pnpm check:schema`、生成物快照；新增 `.pyi` 一致性/禁用导入检查；能力注册表与 `/capabilities`/CLI 帮助/UI 选项一致性；导入副作用静态/运行断言 | 无 IO/无网络 | 每个 PR；失败阻断 |
| L1 | 纯领域/单元 | 状态机转移矩阵（`queued/leased/running/pausing/paused/cancelling/cancelled/completed/failed` + 旧值映射）、术语匹配/渲染纯函数（`render_legacy` 逐字节）、迁移合并/冲突/笔记重建纯函数、缓存身份/golden、解析/回填纯函数、`ErrorCategory`/脱敏、JSON 策略表、`WireTransform` | 无网络、内存、FakeClock | 每个 PR；失败阻断 |
| L2 | 端口契约/存储矩阵 | `storage_contract`（File/临时 SQLite/隔离 PG）、术语仓储/链接/快照/迁移台账契约（SQLite/独立 catalog/隔离 PG）、Provider 契约（Fake transport/脚本化响应）、JobStore/Lease 契约（Fake/PG/SQLite 同一矩阵）、能力注册表/类型化不可用错误 | 本地临时；PG 用隔离库 | 每个 PR 本地 File/SQLite；PG 在隔离 job；失败阻断 |
| L3 | 组件集成与故障注入 | 假 HTTP（BabelDOC/MinerU）+ 临时目录、隔离 PG/Redis、崩溃/取消/租约/锁超时/DB 故障注入、迁移中断重试、影子同步/反向导出、备份恢复、升级时运行中任务演练 | 受控服务/临时目录；无外部网络/付费 | 受影响套件每 PR；隔离服务 job 必跑；失败阻断 |
| L4 | 前端组件/E2E（mock API/WS） | Playwright（mock+伪 WS）完成/恢复/重连/术语 M:N/override/错误码（含 `optional_component_unavailable`）/备份失败/无效响应/`/capabilities` 驱动 UI；共享 UI Node 边界；a11y/焦点 | Vite dev + mock；无真实后端 | 每个前端 PR/合入前；失败阻断 |
| L5 | 打包/安装冒烟 | sdist/wheel 资源与导入、默认档（无 extras）`sys.modules` 断言与 EPUB 全流程、完整档 `wenyi-core[pdf]`、CLI 安装/`--help`/版本、桌面 sidecar 构建/启动/单 IPC/能力报告、Web 镜像依赖最小化、AGPL 扫描、旧配置/旧缓存兼容档 | 隔离构建环境/临时数据根 | B0 之后按批次/发布前；获批的打包 job/夜间；失败阻断相应发布/合入 |
| L6 | 基准/回归与真实环境冒烟 | 合成 EPUB/项目规模基准（§10）、前端请求峰值、真实打包 WebView/OS 更新恢复/原生对话框冒烟 | 固定环境/隔离机器/真实 OS（经授权） | 夜间/发布前/专项；先报告后阻断（阈值基线后定） |
| L7 | 模型质量评估（非自动化门禁） | 公版文本前后人工对比/评审；真实模型调用需单独授权与预算 | 真实 Provider（批准后） | 变更 Prompt/术语/上下文/Review 语义时，不进入 CI 默认 |

**分层的补充规则**：①离线(默认)测试不得访问真实网络/外部服务/用户数据根；②真实服务/真实模型/打包 WebView 输出单独报告（环境/版本/是否真实），不与 mock/临时数据混算；③测试数量不是目标，关键路径/故障注入/契约/回归优先；④覆盖既有测试资产（见 §1）而不是另起框架，新增测试使用现有 pytest/Playwright/cargo test 体系。

---

## 4. 确定性测试基础设施（`PROPOSED`；B0 先行）

| 组件 | 目标设计 | 约束/验收 |
| --- | --- | --- |
| 合成夹具（`s4_support/fixtures.py`） | 生成最小/中型/压力型 EPUB（单章/多章、标题、注释/对象、图片、长段、TOC/NCX、ruby/占位符等可选变体）；合成项目/术语库/冲突/notes 数据集；夹具清单含参数与内容哈希 | 全部合成/公版短文本，不含真实书籍；同一参数两次生成归一化内容一致；不写入仓库（测试用 `tmp_path`）；不依赖网络/字库外部下载 |
| 脚本化 `FakeClient` | 按 operation/消息/调用次序返回预设响应；记录完整调用（messages、operation、json_mode、max_tokens，供 golden/断言）；支持脚本化异常（带安全字段与可选的“原始文本”哨兵）、空/部分 usage、延迟（FakeClock/受控） | 不触发真实 Provider；测试可断言调用次数/内容/顺序；异常分类与真实 `ProviderFailure`/`ProviderRequestError` 形状一致；哨兵只用于断言“不泄露” |
| Fake Provider / 假 HTTP 服务 | 本地假 BabelDOC bridge（extract/fillback/health/session-lost/能力头版本）与假 MinerU（上传/轮询/zip 下载/失败）；loopback/`httpx.MockTransport`；可选 OpenAI 兼容假端点（测试 adapter 线协议） | 仅 loopback/内存传输；拒绝非 loopback/外部 DNS；覆盖 408/409/429/5xx/超时/中断/坏 JSON/大响应/能力缺失；不调用真实服务、不产生费用 |
| 时间控制 | 向 Job/lease/retry/等待/导出/性能 benchmark 注入 `Clock`（生产用系统时钟）；测试用可推进 FakeClock，禁止真实 `sleep` 等待长超时 | 租约到期/续租、重试退避/`Retry-After` 上限、截止时间、SSE/流等待可确定推进；测试不因时钟抖动 flaky；生产时钟与测试时钟实现同一接口 |
| 临时数据库 | SQLite：每测试 `tmp_path` 新库，不共享文件；PG：每测试隔离 schema/数据库（唯一随机名），环境由 `WENYI_TEST_DATABASE_URL` 提供，测试前后清理；Redis：独立 DB index/前缀并清理 | 临时/隔离，不连生产/个人数据；PG DSN 必须指向测试服务（校验库名/主机配置/显式开关）；失败时输出 skip/fail 原因；文件/锁/连接清理 |
| 隔离与随机性 | 默认离线层加 socket/网络禁令（除显式 loopback 假服务）；随机种子固定；并发测试用 barrier/事件而非 sleep；有序合并断言顺序；每测试独立目录/环境变量 | 不因执行顺序/并发时序/系统时区/本地化（locale/timezone）变化；对时区/DST 用例显式注入时区；重复运行稳定 |
| 哨兵与秘密 | 假密钥用明显哨兵（如 `WENYI_TEST_SENTINEL_KEY_DO_NOT_USE_...`），不采用真实形态的密钥；环境变量仅测试内注入并在 teardown 清除；不读取 `.env`/用户环境/OS keyring | 断言日志/事件/WS/Review JSON/备份/诊断不含哨兵；真实密钥永不进入测试、夹具、文档、提交 |
| 字节/身份 golden | 模型可见请求（含 Provider 层 JSON 后缀）在 adapter 边界捕获；路由/模型指纹、术语指纹、导出文件（EPUB/DOCX 等保留格式）哈希/结构 golden | 更新需显式说明语义变化/版本升级/成本影响，golden 变动必须经过审阅；不因环境/平台时间戳变化（固定时间/zip 元数据） |
| 测试数据与产物管理 | 夹具/基准/备份输出位于临时目录或显式批准输出路径；不在仓库保留大二进制；测试结束清理临时目录（备份按风险计划保留策略） | 不把真实数据/大文件/密钥/临时路径/机器名带入提交或报告 |

**B0 工具建议落点**（未来授权后）：`packages/core/tests/s4_support/{fixtures.py,faults.py,clock.py,golden.py,storage_contract.py}`、`apps/api/tests/test_s4_pg_contract.py`、`scripts/maintenance/export_project_state.py`、`scripts/bench/s4_bench.py`；名称/结构以获批实施设计为准（这些文件目前不存在，本阶段未创建）。

---

## 5. 故障注入矩阵（F-01…F-38；`PROPOSED`）

> 方法：通过 B0.2 注入工具在稳定接口（存储/锁/FakeClient/假 HTTP/文件系统包装/时钟）触发故障；期望状态按目标架构不变量（`INV-01…INV-20`）描述；不得通过修改业务内部判断或在生产数据上执行来测试。标记“服务”的用例在隔离 PG/Redis job 中运行；标记“伪”使用假服务/临时目录；标记“打包”按 L5/L6 执行。

| ID | 注入点/场景 | 注入方法 | 期望可观察/状态 | 验收不变量/断言 | 批次 |
| --- | --- | --- | --- | --- | --- |
| F-01 | `prepare` 初始化中崩溃（manifest 写前，章节/缓存已部分写入） | 临时目录/存储包装在下一次关键写前抛 `CrashInjected` | 无 manifest/初始化未完成；重试可重新初始化或按设计恢复；旧项目状态不损坏 | INV-02/03；无“已完成”伪状态；不残留可被误读的 manifest | B1/B2 |
| F-02 | 章节+manifest 发布 journal（File）在写 journal 后/写章节后/写 manifest 后/删 journal 前崩溃；SQLite/PG 事务 rollback/savepoint 失败 | 文件系统/存储包装崩溃；事务 BEGIN 中异常 | 重启/读取时重放或全部回滚到旧/新一致状态；绝不出现章新 manifest 旧或相反 | INV-03/04；`ChapterPublication` 规则（Stage 3 `STABILITY_REVIEW.md` §1.2）；`state_lock` 回滚一致 | B1/B2 |
| F-03 | 用量 `prepare_usage_commit` 后/发 pending 前/写 pending 后/第二锁发布前/发布后删 pending 前/checkpoint 前崩溃；共享 client 两协调器交错 flush | 存储/Fake 包装在每个调用边界抛异常；两活跃 `UsageCoordinator` 共享同一 `UsageTracker` | 账本最终=实际应计一次；pending 可恢复；无重复/丢失；身份冲突不静默覆盖 | R4-01/TD-03；`UsageLedger` 幂等/绝对值/兼容旧格式；file/SQLite/PG 一致 | B1 |
| F-04 | Autofix 发布：`index.json` 写为 `applying` 后/逐章保存中/索引更新前/`finish` 合并前崩溃；并发人工已改同段 | 存储/Fake 崩溃 + 预置并发修改 | 重启按索引恢复/幂等；`current != before` 记 `failed( formal_target_changed )` 且不覆盖；结果合并一次 | INV-06；Stage 3 `STATE_MACHINE.md` §6；Review 仍只读影子 | B1/B3 |
| F-05 | Workspace 发布 pending journal 写入后/应用 images 中/写 publication 记录前/删 pending 前崩溃 | 存储包装崩溃 | `recover` 重放或按校验拒绝；无半应用状态泄漏；已发布记录不可变 | INV-09；`STATE_MACHINE.md` §7；Open/undo 恢复 | B1/B2 |
| F-06 | Web 删除：写墓碑后/目录删除部分完成（文件被占用/权限）/删行前/清理重试中崩溃；删除期间并发读/导出/新任务 | 真实隔离 PG + 临时 DATA_DIR，文件系统包装抛错/保留句柄；并发请求 | 项目保持“删除中/不可操作”而非半损坏可见；重试可完成；删除中拒绝读取/导出/新任务并给明确错误 | TD-04；风险计划 §4.3；级联/无孤儿可重试 | B2 |
| F-07 | 导出发布前后崩溃（claim 后/渲染完成写临时目录后/`publish_export` 中/标 `deleting` 后/清理文件后删行前）；取消与租约 | 存储/Fake 崩溃；下载租约持有期间触发清理 | 不出现“job done 但 export 无文件/反之”；历史保留数正确；`deleting` 可重试；活动下载/活动渲染文件不被清理 | TD-14；`STATE_MACHINE.md` §3；失败/取消私有目录清理 | B3 |
| F-08 | Job 生命周期：claim(queued→leased) 后/回执写入前/终态发布前/lease 续租失败/epoch 被接管后旧 owner 迟到写入/worker 被杀/子进程非零退出/重复投递同 `run_id`/`pausing`→`paused`、`cancelling`→`cancelled` 竞态 | Fake JobStore 包装/子进程 kill/并发投递/推进 FakeClock；真实 PG/SQLite/Fake 同一 `JobStore` 契约矩阵 | 非法转移被拒；已终态 job 不被旧投递覆盖；回执优先；旧 epoch 写入/complete/fail 被 fencing 拒绝；恢复只产生一个权威终态（有回执按回执，无回执→`paused` 或 `failed`）；不丢已提交章节/账本 | R4-04；ADR-S4-13；`TASK_SCHEDULING_REDESIGN` §3/§6–§8；无重复执行写、无永久 `leased/running` 无人处理 | B3 |
| F-09 | 术语迁移：回填中断/重复执行；台账幂等；影子窗口读/写 legacy + 同步器 `sync_gap`；影子比较差异；cutover 切换中崩溃；pin 缺失；`glossary.backend` 切换 | 注入存储/迁移步骤崩溃；构造差异数据/同步失败；`export_project_state` 副本 | 回填幂等收敛（重复运行 `unchanged`）；差异/`sync_gap` 被记录且不切换；cutover 可重入或回退；pin 缺失报 `GlossarySnapshotMissing` 而非用最新；旧表全程只读完整 | R4-07/08/11；GLOSSARY_MIGRATION_PLAN M-01…M-14；影子差异=0（或解释）才切换；旧表只读 | B4 |
| F-10 | BabelDOC 缓存写入中断/旧布局读取/同源不同 pages 交叉读写/并发读取 | 临时目录崩溃、假 bridge 记录调用次数 | 新布局完整/原子；旧缓存只读兼容；不同 pages 不互相覆盖；可复现不重复外部调用 | TD-16/Q-09；缓存格式/版本校验 | B2（若保留 PDF/BabelDOC） |
| F-11 | Provider 429 含/不含 `Retry-After`、超大值（应封顶 30s）、随机退避；取消等待 | FakeClient/Fake adapter + FakeClock | 按分类重试/等待、不嵌套重试（SDK 内置关闭）；取消在退避中快速停止；不重复计费 | `retrying.py` 规则；`llm_retry_wait` 事件/计数；INV-18 | B1/B3 |
| F-12 | Provider 402 余额不足/配额、408/409/5xx | FakeClient 抛对应 `ProviderRequestError`/状态响应 | 按 `is_resumable_provider_interrupt`/重试策略处理；安全摘要分类稳定；任务进入可恢复的 paused/interrupted 而非静默成功 | `PROVIDER_LAYER.md` §6/§9；不把 provider 文本直接落事件 | B1/B3 |
| F-13 | Provider 超时/连接重置/DNS/SSL 永久错误/401 无效凭证 | Fake adapter 抛对应异常类型/状态 | 可重试类按策略重试/fallback（仅允许路由且非 resumable-conversation）；401/永久错误不重试不 fallback；安全摘要不含密钥/响应体 | `llm/retrying.py:retry_reason`；`PROVIDER_LAYER.md` §6；错误哨兵 | B1/B3 |
| F-14 | 流式响应中断（无 `finish_reason`/中途无状态 `APIError`/空流） | Fake 流事件脚本 | 判为 `InterruptedStreamError`/可重试或按策略失败；不把半截内容当完整结果；usage 只记一次（如已报告） | `_openai_compatible.assemble_stream` 规则（Stage 3 `PROVIDER_LAYER.md` §5.2） | B3 |
| F-15 | 输出截断（`finish_reason=length`/超出上限）/空响应/仅 reasoning 回退 | Fake/假端点返回 | 截断按操作规则（synopsis 可重试、其余失败/诊断）；空响应可重试；reasoning fallback 仅按配置且过 JSON 校验 | `PROVIDER_LAYER.md` §6.1/§5.2；TD-25；不静默接受半响应 | B3 |
| F-16 | 坏 JSON：截断/多余文本/结构破坏/非数组/数量不符/空译文 | 脚本化响应 | 各任务按批准的修复策略表（strict/loose）接受或拒绝；不因修复引入未批准的行为变化；失败有明确分类/重试 | TD-24；JSON 策略表；模型可见字节 golden | B1/B3 |
| F-17 | usage 缺失/部分字段/`None`/缓存字段异常/推理 token 存在与否 | 脚本化 Fake usage/sample | 账本不把 `None` 当 0；字段归一化/存在性计数正确；缺失样本不伪造 token；真实 provider 缺失策略待 Q-16 决定 | `llm/usage.py:make_usage_sample`；schema v3 兼容；不虚增/不静默丢账 | B1/B3 |
| F-18 | JSON 模式不支持（400/422）时 wire 协议回退/切换；凭证缺失/无效 | 假 OpenAI 兼容端点 | 仅对特定拒绝切换一次并缓存成功模式；不无限重试；凭证错误安全提示不泄露；不修改 prompt golden 之外未记录的内容 | `providers/openai_compatible.py` 逻辑；`PROVIDER_LAYER.md` §5.2；路由指纹 golden | B3 |
| F-19 | 取消/暂停在：重试等待、限流/配额等待、在途 Fake 慢响应、批保存前/后、术语抽取前/后、Review 轮次间、导出慢渲染、Desktop 关停 | FakeClock 推进 + 取消请求/close；Fake 慢响应 | 在安全点生效（协作式）；已保存进度可续跑；不重复计费/不发布半成品；槽位/锁最终释放；超时/强杀由恢复接管 | INV-18；`RequestLimits.cancel`；`runner`/supervisor 语义；F-07/F-08 | B1/B3 |
| F-20 | 锁竞争/超时/重入：同线程 File 重入（`LockReentryError`）、PG 跨实例同 scope 重入、SQLite/catalog busy、state_lock 嵌套失败 | 隔离 PG 两 adapter；File/SQLite 临时库；真实并发线程 | 拒绝/超时明确（不无限阻塞）；嵌套 state 回滚一致（SQLite/PG；File 明确无回滚或按能力声明）；无 ABBA 死锁路径；锁最终释放 | TD-11；`locks.py`/`storage_pg.py:115-132`；`locks_contract`；R4-04 | B2 |
| F-21 | 租约：长 Provider Fake 响应期间心跳/续租；进程挂起超过 TTL；租约过期后恢复；旧 owner 迟到写 | FakeClock 推进/暂停任务/竞争 owner | 长调用在续租/宽限内不被误杀；过期任务可恢复且仅一个 owner；旧 epoch 写入/提交被拒；不重复执行 | ADR-S4-13；fencing token；R4-04；Desktop/Web 适配器一致 | B3 |
| F-22 | 重复投递/重复导出请求：相同 `run_id` 再次投递；Web/Desktop 重复导出（同格式/选项/快照） | 两次 enqueue/HTTP 请求；模拟 Arq 重复/本地重复 | 不产生第二个执行/写；幂等复用或按批准语义；旧终态 job 不被覆盖；导出历史/保留正确 | `TASK_SCHEDULING.md` §9；Web/Desktop 语义差异需按决定统一；R4-04 | B3 |
| F-23 | PG 故障：连接池耗尽（`PoolTimeout`）、连接中途断开、事务序列化失败/死锁、advisory xact 锁超时、迁移锁竞争 | 隔离 PG 设置小池/强制断开/并发事务 | HTTP 503（带重试信息）或可恢复错误；不泄漏连接/锁；事务完整回滚；worker 不静默成功；事件/指标记录 | TD-36；`db/pool.py`；`STABILITY_REVIEW.md` R-07；R4-10 | B2/B3 |
| F-24 | SQLite 故障：busy（RLock/事务/OS 锁争用）、磁盘满/只读、损坏 DB（`quick_check` 失败）、WAL 恢复 | 临时库设置/文件包装/写坏副本 | busy 给出明确错误/重试策略；损坏被检测并拒绝（不是静默继续）；WAL 恢复安全；不误删数据 | TD-15；`storage/sqlite.py`；`quick_check` 缓存不降低检测 | B2 |
| F-25 | 导出/保存磁盘满、临时文件写失败、原子发布失败、部分 `rmtree` 失败/文件被占用 | 文件系统包装/临时目录限额（无需真实满盘） | 不发布半成品；临时文件/私有目录可清理（含失败/取消/陈旧）；已发布/活动文件不被误删；错误可解释 | TD-14；INV-09/INV-17；清理 sweep 锁顺序 | B2/B3 |
| F-26 | 备份/恢复：备份生成后任一文件损坏/截断/哈希不符/路径穿越/链接/未知 schema 版本/磁盘不足/阶段标记残留 | 篡改副本/包装文件系统/构造坏清单 | 校验拒绝或安全恢复；不覆盖 live 数据；错误报告精确；恢复后校验通过；中间阶段可重试 | TD-07/Q-12；`STATE_MACHINE.md` §9；风险计划 §3 | B2 |
| F-27 | 迁移中断：PG 迁移在中间语句失败/未知未来版本；SQLite `user_version` 升级中崩溃；旧数据读取；升级时存在 `queued/running/pausing` 任务与中断续跑点（账本 pending、术语未抽取、precision ready 未 published、autofix applying、review failed 有 checkpoint） | 在事务/文件替换点注入失败；构造未来版本库；升级前后快照对照；隔离环境重放升级/续跑 | 迁移幂等/回滚或明确拒绝；不把未来版本库当旧库打开；旧数据只读可用；升级后不重复投递/不丢已保存批次/不把有效长任务误判死/不重复计费/不重复发布 | `db/migrations.py` 规则；R4-09/R4-11；INV-19；`TRANSLATION_REWRITE_FEASIBILITY` §5.3 | B2/B3 |
| F-28 | WS/前端同步：首帧鉴权失败、断线重连、服务端丢 final 帧、重复/乱序事件、后台恢复、慢查询/请求风暴 | Playwright mock WS/route 脚本；共享 UI 集成 | 重连后对账权威状态、最终一致；重复/乱序不造成错误状态；不丢关键失效（`chapterIssues` 等）；请求峰值可控 | TD-31/Q-13；ADR-S4-12；B0 请求计数基准 | B6 |
| F-29 | 前端收到畸形/缺字段/未知枚举响应；错误 envelope 双轨 | mock route 返回缺字段/坏 JSON/两形状错误 | 运行时校验捕获→显示明确错误/降级，不崩溃/不渲染未定义结构；错误本地化按 code 映射 | ADR-S4-12；`error-codes.ts`；E2E | B6 |
| F-30 | 鉴权/部署：无 token、空签名 secret、错误 token、错误 Origin、未设 CORS 白名单、WebSocket 未鉴权/项目不存在 | 隔离部署/TestClient/真实 compose 测试环境 | fail-closed 启动拒绝（或按 D-04 批准策略）；401/403/1008 行为一致；空密钥签名被拒；无匿名写/队列伪造 | TD-01（D-04）；`SECURITY_REVIEW.md` §2；B1.5 | B1 |
| F-31 | 错误/隐私泄漏：带哨兵密钥/响应体/书稿片段的 Provider 异常贯穿 runner/WS/标题/Review/Autofix/前端诊断/备份/日志 | 注入哨兵异常；执行相关路径并扫描输出 | 所有落盘/响应/事件/诊断不含哨兵与原始响应；保留稳定分类/恢复行为；日志最小化 | TD-28/R4-15；F-12；B1.4 前后均验证 | B1/B3/B6 |
| F-32 | 插件/更新（若保留）：清单哈希不符/签名无效（批准后）/旧版本降级/旧安装缺失/磁盘不足/更新中止/备份恢复失败 | 假 HTTPS/本地 fixture/文件系统包装（不触真实网络/真实更新） | 拒绝不安全更新并保留可用旧服务；不误删当前/回滚版本；错误显示为稳定 code；备份失败不显示为普通安装失败 | TD-05/TD-29（D-09/D-03）；B5/B6；需用户批准后实现 | B5/B6 |
| F-33 | 可选组件缺失/能力边界：Core/CLI/Desktop 在未安装 PDF/BabelDOC/非 EPUB extras 时启动/导入 `wenyi_core`/`formats.documents`/`formats.assemble.writer`/打开已有项目/导出 EPUB；请求 `.pdf`/`.docx`/Review 等可选功能；`/capabilities`、CLI `--help`、UI 选项与真实安装集合对比；安装 extras 后能力自动出现 | 隔离 venv/打包环境不装 extras；`sys.modules` 断言；请求可选功能；安装 `wenyi-core[pdf]` 后对照；假 HTTP/临时目录 | 默认档导入后 `sys.modules` 不含 `pypdf`/`latex2mathml`/`mineru_*`/`pdf_bridge`/`pdf_babeldoc`；缺组件返回类型化能力错误（草案 `OptionalComponentUnavailable`/`optional_component_unavailable`）且不创建项目状态/半初始化 manifest/缓存；不 `ImportError` 崩溃；最小 EPUB 流程正常；已有项目可查看已有译文/导出 EPUB；完整档原测试全通过且行为/字节不变；`/capabilities` 与真实可用一致；AGPL/依赖边界符合批准范围 | R4-13/R4-12；OPTIONAL_COMPONENT_ISOLATION §3/§6/§8；B0.8 基线 + B5 打包矩阵 | B0/B5 |
| F-34 | 术语 M:N 边界：多库绑定优先级/跨库同 source 冲突/别名冲突/锁定 revision/解除绑定/删除库/项目 overlay/删除项目 | 术语域单元/契约 + 隔离 PG/SQLite + API/E2E | 有效视图确定且可解释；冲突不静默覆盖；删除/解绑按批准规则无孤儿；缓存身份随绑定/修订变化 | ADR-S4-09/10；Q-P6；R4-07/08 | B4/B6 |
| F-35 | 格式/导出兼容（若保留）：空/空白/`None` target（按 D-05 最终决定前只测现状）、EPUB 模板/锚点/注释/对象、DOCX 媒体/结构、HTML 源重推导失败 | 临时合成 fixture + 结构断言/解包比较（批准后可用 LibreOffice headless） | 未决定前不改输出；决定后所有 writer/Rust/BabelDOC 规则一致并通过单语/双语矩阵；源/锚点不一致时 fail-closed 或明确警告 | TD-17/TD-08（D-05/D-06）；Q-06/Q-11；INV-01/INV-16 | B5（若保留/决定后） |
| F-36 | 术语影子读/同步/回滚与 M:N：影子窗口差异/同步失败（`sync_gap`）、shadow→library cutover、cutover 后 Bake 期回退（`export_project_views_to_legacy`）、catalog 备份旧导致 pin 缺失、工作区 TermEdit 变为 override/本地库发布、多库优先级/同优先级决胜/override `replace/suppress/add`/删除库/删除项目/孤儿 link `prune` | 注入差异与切换/回退；导出比对；隔离 PG/SQLite/Desktop 临时数据根；术语域契约 + 合成迁移 fixture | 影子差异为 0/`sync_gap`=0 才切换；反向导出可收敛且新数据不丢；pin 缺失报 `GlossarySnapshotMissing`；旧表全程未被修改；多库合并确定（`(priority ASC, library_id ASC)`、override > 库优先级 > 默认 sense > position）、跨库冲突保留不丢弃；删除项目后库/快照/审计仍可读；三端一致 | R4-07/08/11；GLOSSARY_MIGRATION_PLAN M-01…M-14、GLOSSARY_PROJECT_RELATIONSHIP §10；B4 | B4/B6 |
| F-37 | 性能/内存退化：大 EPUB 导出、大项目列表、SQLite quick_check、前端完成瞬间请求峰值、长 Provider 重试等待 | B0 基准夹具 + 与基线对照 | 指标有基线、原始样本、环境记录；异常波动可复现/解释；阈值未定前报告不阻断 | §10；R4-22；B0/B7 | B0/B7 |
| F-38 | 漂移检查：`.pyi`/PyO3 注册/JSON payload 字段、OpenAPI/TS schema、Desktop 隐藏路由契约、`/capabilities` 与注册表/CLI/UI 一致性、架构边界豁免 | 静态测试/快照对比；能力注册表派生校验 | 字段/函数名/签名不一致会失败；隐藏路由 schema-only 生成受测；豁免不增加；静态格式常量不再出现于 UI/CLI | TD-20/29；OPTIONAL_COMPONENT_ISOLATION §6；B5/B6/B7 | B5/B6/B7 |
| F-39 | Desktop catalog `user_version+1` 升级/回滚：升级后旧版应用打开、新版回滚到旧应用/旧代码、升级前备份恢复、在途 Job 租约与旧状态列 | 隔离 Desktop 数据根（临时目录）：旧应用包/旧代码与新版分别启动；升级前备份→升级→回滚→恢复；构造 queued/running/paused 任务 | 升级后新应用正常；旧应用被 `catalog.require_current` 拒绝时给出明确不可用（不是静默损坏）；回滚按批准方案使用升级前备份/上一版本包恢复，数据（项目/术语/账本）完整；不手改 `user_version` 绕过；PG/File 对应回滚测试 | R4-04/R4-09/R4-11；TASK_SCHEDULING_REDESIGN §6；风险计划 §4.3 旧应用读新库矩阵 | B3 |
| F-40 | 导入副作用/能力注册表回归：默认档未安装 extras 时 `import wenyi_core`/`formats.documents`/`writer`/`segmenter` 的 `sys.modules`；重复导入/子进程导入；`/capabilities` 与真实可用组件、CLI 帮助、UI 格式选项一致性 | 独立 venv 只装 Core（无 extras）；Python 子进程断言；能力表驱动测试；打包产物导入 smoke | 默认档不加载 PDF/BabelDOC/可选格式等可选模块；核心模块集合与 B0.8 D0 基线相比按批准只减；能力探测不联网/不读凭证；新增格式/阶段必须带能力声明测试 | R4-12/R4-13；OPTIONAL_COMPONENT_ISOLATION §3/§6/§8；TD-34 | B5 |

> 注：F-35 的“空 target”与“DOCX 保真”只能在用户对 D-05/D-06 做出决定后改变行为；在此之前测试只锁定现状并在对应批次作为“决策后更新测试”的显式门禁。PDF/BabelDOC/SDK/非 EPUB 相关用例仅在对应能力被保留且进入批准范围时实施；不因写了测试就默认保留这些功能。

---

## 6. SQLite 与隔离 PostgreSQL/Redis 集成门禁

### 6.1 规则

1. **隔离环境**：PG/Redis 集成测试只用隔离的测试服务（容器/专用测试实例/专用测试库）；`WENYI_TEST_DATABASE_URL`、`WENYI_TEST_REDIS_URL` 由运行环境提供；禁止连接用户真实数据/生产 DSN；测试启动时校验 DSN（如库名含 `test`、显式 `WENYI_TEST_*` 来源、非仓库默认生产串），不满足即拒绝运行。
2. **不把 skip 当通过**：本地缺 PG/Redis 时相关用例可 `pytest.skip` 并在交付/摘要中明确“未运行/跳过”；但**专用 CI 集成 job 必须启动 PG16/Redis7 服务并运行受影响批次要求的集成用例；缺服务或跳过必须失败/阻断该批验收**。Stage 3 集成测试默认跳过造成“本地全绿≠集成正确”（TD-09），本策略要求从 B1/B2 起受影响批次的集成 job 证据纳入验收；不能以缺少环境为由宣称验收通过。
3. **CI 与本地命令（规划，均未在本阶段执行）**：本地/CI 通过 `uv run --no-sync pytest -q -n 2 -m integration`（或等价）配合 `WENYI_TEST_DATABASE_URL`/`WENYI_TEST_REDIS_URL` 运行；现有 `tests.yml` `python` job 已带 PG16/Redis7 服务，但集成步骤带 `--reruns 1`（flaky 可能被掩盖）；新增强制 job 需显式记录 flake/重试原因（后续获批修改 `.github/workflows/*`；本阶段不改 CI）。SQLite 测试由本地 pytest 直接运行，无需服务；但真实 SQLite 文件/锁/崩溃/WAL/损坏测试必须在临时目录实际写文件，不得用内存 stub 代替。
4. **Redis 的角色**：Redis/Arq 仅为 Web 可选队列/遥测。B0–B2 的强制集成 job 仅需 PG（若未改动队列）；涉及 Web 队列/worker/WS 遥测的批次（B3/B6，若 Web 保留）才强制 Redis；不用 Redis 作为核心领域/CLI/Desktop 测试前提，不引入 Redis 到本地核心路径。
5. **必跑的真实 PG/Redis 用例集**（按批次）：B1（账本 journal 的 PG 适配、鉴权/队列签名若 D-04 批准）；B2（PG 锁跨实例/超时可取消、state_lock savepoint/回滚、删除墓碑崩溃/竞争、迁移从旧版本升级、备份 fixture 的 Web 侧、导出保留锁；Redis 如触及导出/worker）；B3（Job/lease 并发 PG+SQLite、重复投递、取消/恢复、锁顺序、导出发布/清理、Redis 队列去重/签名/worker 恢复若 Web 保留）；B4（术语域 PG 契约/迁移/影子读/回滚、SQLite 术语库）；B6（真实后端 + mock 前端之外的 API/WS 集成若可行，含 schema-only 生成）；B7 全量。
6. **测试数据清理/隔离**：每测试/每套件使用唯一 schema/库/Redis DB 或前缀并在 teardown 清理；失败时保留最小必要日志（脱敏），不留连接/进程/锁；并行测试不共享 schema/文件；使用 `-n 2` 限并发（现有约定）。
7. **记录**：每次实际运行记录环境（OS/服务镜像版本/提交/夹具）、命令、通过/失败/跳过数与原因、重试/flake 记录；写入对应批次验收证据（由后续授权 PR 完成）。

### 6.2 SQLite 专项

- 必测：新建/升级旧 `user_version`、WAL 并发读写、`busy_timeout`、`BEGIN IMMEDIATE` 写串行、嵌套 `state_lock` savepoint 回滚、OS 文件锁（run/export/assemble/export-history/schema/workspace）、`quick_check` 损坏检测与缓存命中/失效、时间戳 UTC 排序（含跨时区/DST 旧数据）、章发布/同步目录、`close_all`/连接清理、catalog 与 per-project store 关系、Desktop 多项目列表/基线（10/100/1000 项目，与 B0 基准对照）。
- 注意：主进程与 workflow 子进程的锁/DB 竞争需在临时数据根模拟；不得触碰真实 Desktop 数据根；损坏/磁盘满通过临时文件/包装注入，不实际破坏系统。

### 6.3 隔离 PostgreSQL / Redis 专项

- PG 必测：`run_migrations` 从 v1/v2/v3 到新版本（含未知未来版本拒绝；B3 Job 租约列的新迁移版本草案 v4）、advisory session/xact 锁重入/超时/释放、连接池耗尽/断线/并发事务、`save_chapters`/历史/术语/usage journal、Job/lease 条件更新与并发 claim、导出保留/清理锁顺序、Web 删除墓碑/恢复、备份恢复/跨语言 fixture、长事务/管理锁竞争、权限不足/只读角色（若运维依赖启动写权限）、B4 `glossary_*` 表族/迁移/快照/影子同步/反向导出、Q-DB-03/04/07/08/09/12/15（池与事件循环延迟、`project_write` 跨 `await enqueue`、PG session 锁不可取消、事务锁竞争、启动迁移/重建、`list_terms_page` 扫描、长 workflow 专用连接）。
- Redis（若 Web 保留/队列被改）：空密钥签名拒绝、签名错误/过期/重复任务、Arq 去重/重试/`max_jobs` 限制、worker 恢复循环、Redis 不可用时入队失败补偿/明确错误、遥测 pubsub 断线与进度缓存不成为调度权威。

### 6.4 迁移/升级场景与旧版本共存测试（`TRANSLATION_REWRITE_FEASIBILITY.md` §5.3；`PROPOSED`）

| 场景 | 测试方法（隔离/合成数据） | 期望/验收 | 批次 |
| --- | --- | --- | --- |
| 升级时存在运行中任务（旧版 `queued/running/pausing` job） | 旧版/新代码在临时数据根分别构造旧状态与旧回执；升级后由新代码接手；FakeClock + 隔离 PG/SQLite | 不重复投递、不丢已保存批次、不把有效长任务误判为死任务；状态映射（`done→completed`、`error→failed`、`interrupted→paused`+原因）兼容旧 API 投影；`leased/running` 新租约需要旧路径收敛后再回退 | B3 |
| 中断续跑（账本 pending、术语未抽取、precision `ready` 未 `published`、autofix `applying`、review `failed` 有 checkpoint） | 在 5 个点构造崩溃→升级/重启→恢复；FakeClient/假服务；检查报告/账本/术语/章节/结果 | 不重复计费、不重复发布、不丢术语；每项恢复只产生一次权威结果；对应故障注入 F-02/F-03/F-04/F-05/F-09/F-26 | B1/B2/B3/B4 |
| 回滚演练（新版写入新列/新账本/新租约/新术语 catalog 后回滚旧版本） | 临时 Desktop 数据根/隔离 PG：升级前备份→升级→模拟回滚（旧版本包/旧代码/恢复备份）→旧版读取/继续翻译/导出→再前滚 | Desktop catalog `user_version` 升级后旧应用按设计被拒绝，须用备份/上一版本包恢复；PG 旧应用忽略可空新列可运行；术语 cutover 后用反向导出回 legacy；不丢数据、不重复累计；不手改版本号/不删新表 | B2/B3/B4 |
| 多端并存（Web PG / Desktop SQLite / CLI File） | 三类临时存储各自升级/回滚，互不读写对方数据；核对无跨端修改 | 各端独立可升级/回滚；CLI File 不强制 job 表；Desktop 不依赖 PG/Redis；Web 不读 Desktop 数据根 | B2/B3/B4 |
| 缓存命中不回归 | 同一配置/同一合成书/同一夹具在升级前后（Fake 记录）计算 analysis/digest/precision/review/glossary history 缓存键/消息字节 | 升级前后键/字节一致；仅经 ADR 明确版本升级的项允许失效并记录重建成本；术语 legacy 单库 `render_legacy` 逐字节一致、指纹按原算法重算可复用 | B1/B3/B4 |

---

## 7. 前端 E2E、Mock WS 与真实打包 WebView

- **沿用现有资产**：`packages/ui/tests/e2e` 共享 suite + `apps/web/tests`（56 spec）+ `apps/desktop/frontend/tests`（36 spec）的 mock API/WS/Vite dev 方式；不改用真实后端做 PR 默认（保持快速、离线、可重复）。E2E 断言**当前可见行为**与真实事件的项目/运行身份（`AGENTS.md` 要求）。
- **新增/补齐场景（B6）**：
  - 状态同步：项目完成/暂停/恢复/失败/删除中；WS 断线重连、丢 final 帧、重复/乱序事件、后台→前台恢复；`chapterIssues` 完成后刷新；请求峰值/轮询收敛；`chapterWindow` 不被错误整体重取。
  - 契约/错误：稳定错误码显示（含更新备份失败、插件拒绝码、租户/项目不存在、`optional_component_unavailable` 等，按实际错误码表）；运行时校验对缺字段/坏 JSON/未知枚举的降级提示；构建产物不含 Desktop 标记（Web）/含 Desktop 适配（Desktop）；`/capabilities` 的 `available` 状态驱动可选组件入口隐藏/禁用与安装/启用提示（按 B5 能力注册表）。
  - 术语：独立库列表/绑定（`priority` 数值小优先、`enabled`、`pin_policy=follow|pinned`/锁定快照）/项目覆盖 `replace/suppress/add`/冲突裁定/历史（按 B4 批准范围）、`glossary.backend` legacy 回退/`GlossarySnapshotMissing` 提示；导入/导出与错误处理；键盘焦点/ARIA 回归。
  - 任务/导出：租约/取消/超时/清理状态（按 B3 投影字段）；导出历史 5 条、下载/租约阻塞清理的状态提示；Desktop 原生保存错误码（mock）。
  - 隐私：哨兵密钥/响应文本不出现在 DOM/URL/localStorage（Web 现有 token 例外按 D-04 决策）/诊断上报；前端诊断事件字段符合白名单。
- **Mock WS 测试设施（`PROPOSED`）**：测试驱动可脚本化发送首帧鉴权结果、`snapshot`、各类 `changedSnapshots`、重复/乱序/缺失 `final`、心跳超时/断线/重连；断言前端对账后查询键/请求次数/错误恢复。服务端事件 envelope 变更时同一契约夹具驱动前端单元与 E2E。
- **真实打包 WebView/OS 冒烟（L5/L6，独立于 mock E2E）**：在隔离 Windows/Linux（macOS 发布前）配置/临时数据根安装打包产物：启动→sidecar 就绪（`WENYI_READY` 协议/随机端口/token）→ 一个 IPC/页面往返 → 打开/关闭/单实例 → 升级备份/恢复演练（测试签名/构建）→ 原生保存/拖放/托盘/通知基础路径（按范围）；记录实际结果/环境/未自动化项。该活动需构建/打包/OS 交互与用户批准（Q-14），**不能**用 Playwright mock Tauri 结果代替；本阶段未运行。真实模型/外部服务不在其中。
- **前端性能测量**：沿用 `PLAYWRIGHT_PERF=1` mock 夹具作为可重复的“相对回归”指标（请求数、首屏挂载行数、long task、React commit 数；65k 段落虚拟化），并新增完成/恢复瞬间请求峰值与 `EventsPage` 大列表（100/1000/5000）测量；与真实 API/WebView 的分开报告，绝不混用。

---

## 8. 打包与安装冒烟测试（规划）

| 档位/产物 | 必测冒烟（隔离环境、临时目录、无真实数据） | 触发/门禁 | 关联 |
| --- | --- | --- | --- |
| 默认/核心档（I2 后；无 extras 的 `wenyi-core`） | 构建成功；`check_wheel_resources`/提示词资源；干净 venv（不装 extras）安装 `wenyi-core`+`wenyi-cli`；导入公开名称；`import wenyi_core`/`formats.documents`/`formats.assemble.writer`/`formats.ingest.segmenter` 后 `sys.modules` 不含 `pypdf`/`latex2mathml`/`mineru_*`/`pdf_bridge`/`pdf_babeldoc`（断言，当前目标为 `INFERRED`）；EPUB 读取→计划/导出最小流程（合成 fixture）；CLI `--help`/版本/最小 EPUB 流程；`.pdf` 等返回类型化能力错误且不写半初始化状态；`/capabilities` 不列未安装格式；公开 SDK 名称仍可导入（PD-03 前不删符号） | B0.8 建立 D0 → B5 I2 默认档门禁 → B7/发布前 | TD-20/34/R4-12/R4-13；`OPTIONAL_COMPONENT_ISOLATION` §8；`scripts/release/check_wheel_resources.py` |
| 完整档（`wenyi-core[pdf]` 等保留的 extras/格式/BabelDOC 客户端） | 安装 extras 后能力自动出现；`test_mineru_*`/`test_pdf_*`/`test_babeldoc_*`/`test_pdf_bilingual*` 等原有测试回归；对应合成 fixture 导出/解析；AGPL/许可证依赖扫描；Core 依赖树无 AGPL 包（BabelDOC 仅 HTTP 客户端/外部进程）；`/capabilities` 与真实可用一致 | B5 I3 矩阵；按 PD 批准范围；发布前 | ADR-S4-05/06/08 + PD-01/02/06；R4-13 |
| CLI（`uv run wenyi` 与单文件/独立构建按 CI） | 版本/`--help`/语言等命令与能力一致；合成 EPUB 的翻译流程用 Fake/脚本 Provider（若允许在打包环境注入）；配置加载/旧 `pdf_backend` 等兼容字段可解析；PDF 命令未装 extra 时明确错误/退出码；PyInstaller 收集清单（`build.yml:99-117`）随 extras/能力更新（不 collect 未安装可选模块或提供明确降级） | B0 现有；B5/B7 回归；发布前 | `build.yml`；`AGENTS.md` 安装/入口规则；R4-13 |
| Desktop sidecar/安装包 | PyInstaller sidecar 构建/启动；`WENYI_READY`/stdin 协议；单实例；`verify_bundle` 校验 i18n 数据/原生扩展/许可证/metadata；sidecar `EXCLUDED_MODULES` 排除 Web 包；无 PDF extra 时启动/创建项目正常且 PDF 标记不可用；侧车能力报告；导出/保存边界（Rust 单测+真实打包冒烟分开）；更新备份/恢复 fixture；旧配置/旧项目数据可读 | nightly/发布前；PR 增量按批准 tier；打包/升级改动必跑 | TD-32/TD-33/Q-14；`desktop.yml`；`scripts/dev/desktop_sidecar.py`；OPTIONAL_COMPONENT_ISOLATION §7/§8 |
| Web 容器/镜像 | 仅安装 Web 与共享运行依赖（不装整个 workspace/Desktop；Docker 只装 `wenyi-api`）；如 Web 保留 PDF 则镜像构建显式安装 `wenyi-core[pdf]`，否则不装；前端构建产物无 Desktop 代码；API/worker 启动；无 token 配置行为按 D-04；PG/Redis 隔离部署 smoke；`/capabilities` 来自同一注册表；Web-only 路由可独立装配 | 改动 Web/依赖/打包时；发布前 | `docker/Dockerfile.*`、`deploy/docker-compose.yml`；R4-13；OPTIONAL_COMPONENT_ISOLATION §7 |
| 前端档 | `pnpm install --frozen-lockfile`；`pnpm -C apps/web typecheck/build`；`pnpm -C apps/desktop/frontend typecheck/build`；`pnpm test:frontend-boundaries`；`pnpm check:schema`/`check:tokens`（按范围）；受影响 Playwright E2E；共享 UI 不导入 host；能力消费不硬编码格式清单 | 每个前端/契约/能力相关 PR；合入前 | R4-18；`packages/ui/tests/*`、`apps/*/tests` |
| 兼容档 | 旧配置/旧缓存/旧项目 fixture：`test_config.py`、`test_terminology_policy.py`、BabelDOC 新旧缓存交叉测试（若保留）、旧 `user_version`/`schema_migrations` 升级、旧 `usage.json`/pending、旧 `pdf_backend`/`babeldoc_bridge_url`/`terminology_context` 解析与弃用提示；不静默改写 | 迁移/配置/缓存相关每批；发布前 | R4-09/R4-11；风险计划 §3；GLOSSARY_MIGRATION_PLAN M-12/M-13 |
| 数据库迁移/备份工具 | 迁移从旧 fixture 到新版本（PG/SQLite/Desktop catalog `user_version`）；备份/恢复工具生成并验证清单；备份顺序（先 catalog 后项目/pin）；旧版本兼容读取（按声明的窗口，Desktop catalog 旧应用拒绝行为受测）；旧应用读新库矩阵验证 | B2/B3/B4 迁移相关每批；发布前 | R4-09/R4-11；风险计划 §3/§4.3；F-39 |
| 文档/内容构建 | `pnpm docs:build`/docs 测试/链接检查；README/文档中英对应（若改动）；能力/安装说明与真实 extras/错误一致 | 文档改动；发布前 | `AGENTS.md` 文档维护规则 |

验收：每个获批批次涉及的产物/组合在隔离环境实际执行并留记录；未安装可选组件的最小核心与完整组合都不能互相回归；打包/安装 smoke 未执行不得以单测或 mock 代称通过；AGPL/许可证与边界检查失败阻断。

---

## 9. 隐私与测试数据规则（强制）

1. **不使用真实书籍/用户数据**：不得读取、复制、提交或作为夹具使用用户私有 EPUB/PDF/DOCX/状态目录/日志；使用合成夹具或经批准的公版短文本（最小、可追溯来源），不把内容上传外部。`AGENTS.md` 明确保留 `state/`、`output/`、`review-*`、Web `DATA_DIR`、Desktop 工作区、缓存、构建目录与样例书籍；测试不得触碰。
2. **不使用真实密钥/凭据**：不读取 `.env`/系统环境/Keyring/Desktop 凭据/Web token；测试只用哨兵假值并在 teardown 清除；不把任何真实形式的 token/密钥写入源码、测试、夹具、文档、事件、日志或提交。`credential redactor`/安全摘要类测试断言哨兵不泄漏。
3. **不调用真实付费模型/外部服务**：默认所有测试使用 FakeClient/假 HTTP/临时目录；真实 LLM 调用（含付费/免费额度）、MinerU 云端、真实 BabelDOC bridge、真实 GitHub/插件的调用与费用**必须经用户明确书面授权并限定范围/预算/测试数据**，不得在 CI/自动测试中执行；本阶段未进行任何真实调用。
4. **隔离服务与数据流**：PG/Redis 只用隔离测试服务/测试库（§6）；不连生产/个人数据；Desktop 测试用 `tmp_path` 数据根，不碰真实 `--data-dir`；不把测试临时路径/机器名/用户目录写入提交/报告。
5. **输出物脱敏**：测试/基准/迁移/回滚报告只含合成数据、汇总指标、ID/哈希/错误码；不粘贴书稿正文、Prompt 内容、真实密钥/响应体、完整私有路径；事件/诊断/日志遵循最小化与白名单；备份（风险计划 §3）按用户控制/受控访问保存，不入仓库。
6. **清理与失败安全**：测试结束清理临时服务/文件/进程/连接（不删用户备份）；测试失败时也保留最小调试信息并脱敏；不通过“删除/重置用户数据”解决测试失败。
7. **合规**：BabelDOC 仅 HTTP/独立进程（AGPL 不进入主仓依赖/Core）；许可证/第三方 notices 在打包/夹具使用中保持；不把未授权来源的文本/资源放入仓库。

---

## 10. 性能基准方法与指标（先测量，后优化；`PROPOSED`）

### 10.1 原则

- **先基线后改动**：任何优化/并发/存储/裁剪变更前，先在 B0 建立基线并记录环境；用同一夹具、同一机器/后端、同一并发与迭代次数做前后对比；不同环境/夹具/是否真实服务的数字不可直接比较，更不能把 mock 数字当真实 WebView/服务承诺（Stage 3 `PERFORMANCE_REVIEW.md` §10）。
- **只记录实测**：本阶段没有任何性能数字；B0 获批运行后按本节产出基线报告（建议存放 `maintenance/reports/stage4/benchmarks/<YYYYMMDD>-<commit>/`，具体路径/格式由执行任务定稿；本阶段未创建）。基准输出记录 commit、Git 状态、OS/CPU/RAM/磁盘、Python/Node/Rust/依赖版本、存储后端/服务镜像、夹具参数与哈希、冷/热缓存、并发、迭代次数、原始样本（成功/错误/重试）、分位数、峰值 RSS、是否 Fake/真实；一次运行的环境与原始数据同报告保存，不只手写结论。
- **区分层级**：Python/原生单元级（导出内存/耗时）、宿主机级（SQLite/PG/Desktop sidecar/Web 进程）、浏览器 mock 级（前端请求/渲染）、真实打包 WebView 级、真实服务/模型级（仅经批准）分开报告；不混算。
- **先报告后阻断**：B0–B6 的性能指标先作为报告/对比，对明显退化（> 基线约定阈值）需解释或阻塞相应批次；B7 起在稳定 runner 上把少量关键指标设为阻断（阈值基线后由用户确认，本文不虚构数字）。CI 共享 runner 噪声大，阻断阈值优先在固定/专用机器或 nightly 运行，PR 用轻量冒烟。
- **可重复性与噪声**：每项至少预热 + 多次迭代（建议 N≥5，报告每次/中位数/p95/离散度）；固定种子/夹具；控制后台进程/缓存/磁盘状态；不把单次异常当指标；记录 flake/失败率；阈值/回归需可复现，环境异常先复核再判定。

### 10.2 指标清单（B0 起采集；当前全部“待实测”）

| 类别 | 指标 | 口径/采集 | 夹具/场景 | 用途/关联 |
| --- | --- | --- | --- | --- |
| 请求/批次时延 | 请求延迟 p50/p95（必要时 p99）；每 operation（翻译批、润色、Review 扫描/验证/修复、术语抽取、标题、摘要/大纲、术语 notes） | FakeClient/Fake adapter 注入固定延迟或本地假服务；记录端到端与适配器调用时长；分别报告首 token（若有流式，需说明是否启用）与完整响应 | 固定合成 EPUB 批次；操作各自分布；含重试与不含重试两组 | TD-03/14/18/19；R4-06/17 |
| 每批额外开销 | 每批在模型调用之外的耗时：BatchPlan/上下文构建、术语渲染/notes、消息序列化、响应解析/校验、对齐、保存、usage flush、事件写入 | 在测试中用分段计时/注入 Fake 延迟扣除模型时间；输出每批中位/p95 与批大小（token/段数） | EPUB-S/M；批次大小扫描（如 500/1800/4000 tokens 按配置）；术语 0/500/5k | TD-02/03/22；B0/B1/B3 |
| 重试/失败转移 | 重试率、平均重试次数、重试等待总时长、按原因分布（429/5xx/timeout/connection/truncated/JSON）、fallback 次数、预算/配额等待、取消延迟 | Fake 脚本化错误 + FakeClock；记录 `llm_retry_*`/`llm_model_failover`/等待事件/指标；不要真实 sleep | 固定错误序列（F-11…F-18） | R4-06/R4-17；TD-25/Q-15/Q-16 |
| Token/用量 | prompt/completion/total、cache hit/write/uncached/unknown、max_tokens、usage 报告完整性、按 operation/阶段/模型分组；账本一致性（应计=入账） | Fake usage 样本与真实结构字段；账本对账；不把 Fake token 当真实费用 | 各操作脚本化 usage；缺字段/None 用例 | TD-03；INV-07；B1/B3 |
| D0 导入副作用/依赖/产物 | `import wenyi_core`/`formats.documents`/`writer`/`segmenter` 后的 `sys.modules` 模块集合（是否含 `pypdf`/`latex2mathml`/`mineru_*`/`pdf_bridge`/`pdf_babeldoc`）；声明依赖闭包数与 lock 哈希；默认档 vs 完整档 wheel/sidecar/CLI 产物体积、文件数、启动时间；`/capabilities` 与 CLI 帮助条目 | B0.8 静态记录 + 获批后隔离 venv/打包构建测量；不联网、不读真实数据；报告区分静态/实测 | Core 默认/完整 extras；Desktop sidecar；CLI 单文件 | R4-13；OPTIONAL_COMPONENT_ISOLATION §10（D0）；B0/B5/B7 |
| SQLite | 打开/连接建立、`quick_check` 次数/耗时、列表/读取（10/100/1000 项目）、事务时长、写锁等待、WAL 大小/增长、历史/发布查询、迁移/回填耗时、RSS；**整章 `save_chapter` 写放大/WAL 增量/`synchronous=FULL` 提交延迟（Q-DB-05/10）**；`quick_check` 随库大小曲线（Q-DB-01） | 临时/合成 SQLite 数据根；真实文件操作；benchmark 脚本与 SQLite 统计/包装计时 | 10/100/1000 项目；单项目 5万/20万/50万词；术语 0/5k；历史/发布数量梯度；单章 500/2000/5000 段 | TD-15/19；Q-07/Q-08；Q-DB-01/02/05/10/11；B0/B2 |
| PostgreSQL（隔离） | 查询次数/耗时（按请求/操作）、事务时长、锁等待/超时（advisory/行锁/连接池获取）、连接池等待/耗尽率、事件循环延迟（Web）、慢查询样例（合成）；**每批两阶段账本 SQL/事务数与 flush 耗时（Q-DB-06）**；**`project_write` 跨 `await enqueue` 持锁时长（Q-DB-04，注入 Redis 延迟）**；**PG session 专用连接总数 vs 连接上限（Q-DB-15）**；**`list_terms_page` 带 `q` 扫描行数/延迟（Q-DB-12）**；启动迁移/设置重建锁等待（Q-DB-09） | 隔离 PG16 + 连接/锁计时包装；压测脚本 1/4/16/64 并发（获批环境）；记录 `EXPLAIN` 仅用于合成数据 | 项目/章节/术语（1k/10k/50k）/Job/导出表规模梯度（合成种子）；并发 1/4/16/64；多副本启动 | TD-11/36/R4-10；B0/B2/B3；Q-DB-03/04/06/07/08/09/12/13/15 |
| 大项目加载/列举 | Desktop `list_projects`/`get_project`/打开项目时间；Web `/projects`、项目详情、章节/统计读取；首次打开精读页请求数 | 合成项目元数据/状态库；冷/热缓存分开；记录样本数、中位/p95、I/O/查询次数 | Desktop 10/100/1000 项目；大书多章 | TD-15；Q-08；B0/B2 |
| 内存/RSS | 进程峰值 RSS（Python/全部子进程/Rust 内部估算）；导出/编辑/解析/原生并发 1/2/4；内存分配峰值（tracemalloc 辅助）；桌面多 workflow 并发峰值 | 子进程隔离测量；固定夹具；记录基线/峰值/增量；原生可用分配器/RSS 读数 | EPUB-S/M/L（多图/多章/长段）；导出与编辑；Desktop 2–4 项目并发（仅测试，不改默认） | TD-18/R4-04/R4-05；Q-10；B0/B7 |
| 导出 | EPUB 导出耗时/峰值内存/临时空间/输出大小；若保留：DOCX/PDF 导出耗时/临时空间/警告/回退路径次数 | 合成目标状态；临时目录；不计网络外部服务（PDF 外部服务另测/需批准） | EPUB 小/中/大；单/双语；多图/注释/对象 | TD-14/18/R4-05；B0/B3/B5 |
| Payload 大小 | 模型可见请求字节/消息条数（prompt golden 可顺带记录）；章节 JSON/artifact 大小；WS 帧/HTTP 响应大小；事件/日志单条大小；发布/工作区记录大小 | 序列化前/后字节计数；不记录正文到报告（只记长度/哈希） | EPUB-S/M/L；术语 0/5k；Review/精度产物；WS 快照/增量 | TD-19/25/31；INV-05；B0/B3/B4/B6 |
| 存储增长/历史 | events/reviews/workspace publications/precision 产物/导出历史/插件缓存体积随操作次数增长；清理后回收量 | 合成重复操作（N 次运行/发布/导出）测磁盘/行数/耗时；对照保留策略 | 10/100 次编辑/发布/导出/Review | TD-14/19/18；R4-05；B0/B2 |
| 队列/恢复/租约 | 入队/准入时延、排队等待、恢复检测到状态收敛时间、lease 过期/续租次数、取消到槽位释放时间、关停耗时、Desktop 并发上限排队/拒绝分布 | FakeClock + 真实 PG/SQLite/临时数据根；注入慢任务/崩溃；记录时间与状态机计数 | 并发 1/4/16 workflow；慢 Fake 响应；导出慢渲染；重复投递 | R4-04/R4-05；ADR-S4-13；B0/B3 |
| 前端（mock 级，单独报告） | 完成/恢复瞬间 2–5s 请求数、首屏挂载行数、长任务数、React commit、轮询请求数、后台→前台请求峰值、`EventsPage` 100/1000/5000 事件渲染、bundle chunk 大小 | 现有 `PLAYWRIGHT_PERF=1` + 新性能用例（mock API/WS、Vite dev、Chromium）；固定 65k 段落夹具 | mock 前端；大事件列表；慢 WS/断线重连 | TD-31/32；R4-18；B0/B6 |
| 打包/启动（L5/L6） | 安装包/sidecar/wheel 体积、安装/冷启动时间、sidecar 就绪时间、内存、单文件 CLI 启动/版本 | 隔离环境构建/安装；固定机器；不将 mock/打包数字混用 | Core 最小/含 extras；Desktop 安装包；CLI | R4-13；B0/B5/B7 |

### 10.3 固定夹具与工作负载（B0 起；`PROPOSED`）

| 夹具 | 规模/内容 | 用途 |
| --- | --- | --- |
| EPUB-S | ≤5 万词、无图或极少图、约 10–20 章、少注释 | 快速功能/基准冒烟、PR 级 |
| EPUB-M | 约 20 万词、多章、多图、注释/对象、长段边界、TOC/NCX | 主基准（导出/内存/加载/请求） |
| EPUB-L | 压力型（更多章/图/长段/对象，具体规模由 B0 定稿并记录） | 内存/扩展性/限制测试；避免 CI PR 默认跑 |
| 术语夹具 | 0 / 500 / 5,000 术语（含别名、冲突、notes、多语言/ruby 边界） | 术语渲染/注入/指纹/迁移基准 |
| 项目夹具 | 10 / 100 / 1,000 个合成项目 + 状态库/目录 | Desktop 列表/加载、Web 列表查询（PG 合成数据） |
| Provider 脚本 | 固定成功/慢响应/重试/失败序列 | 批次额外开销、重试率、取消/租约（不调用真实 Provider） |
| 前端夹具 | 既有 65k 段落虚拟化 + 大事件列表 + WS 序列 | 前端请求峰值/渲染回归（mock 级） |
| 可选 PDF/DOCX 夹具 | 仅当对应能力保留并由用户批准后生成（不含外部服务） | 可选导出基准；BabelDOC/MinerU 真实性能不默认测 |

### 10.4 基线记录模板（`PROPOSED`；B0 填写）

```text
运行ID / 日期 / commit / git status
环境：OS、CPU、RAM、磁盘、Python、Node、Rust、依赖/镜像版本
夹具：名称、参数、SHA-256（内容摘要）、是否合成
执行：命令/脚本、冷或热缓存、并发、迭代次数、预热、Fake 或真实服务
结果：指标 p50 / p95 / p99 / 最大、失败/错误/取消/重试数、峰值 RSS、输出字节、磁盘写入、备注
异常/未运行项与原因；原始样本文件名/路径（如保存）
```

**验收/回归策略（`PROPOSED`）**：①每项基准结果须可复现且带环境/夹具信息；②阈值：0 容忍项=数据丢失、重复计费、重复执行、密钥泄漏、跨后端不变量违例；性能阈值在 B0 基线后按指标/机器协商，建议初始“报告 + 超过基线某百分比先复核”，专用 runner 上才阻断（阈值/百分比未在此文件预设）；③基准异常先复核环境/夹具/代码差异，不直接归因代码或删除测试；④B7 前完成“同一夹具前后对比”报告，作为 Route B 与整书重写门禁依据。

---

## 11. 各批次验收门禁（测试/基准视角；与风险计划一致）

| 批次 | 最低测试/数据门禁（全部需实际运行并记录） | 基准/性能门禁 | 证据落点（后续授权 PR） |
| --- | --- | --- | --- |
| B0 | harness 自测、夹具确定性、零外部依赖、备份校验/恢复演练、契约骨架 File/SQLite（PG 隔离）、golden 基线捕获、B0.8 D0 导入副作用/依赖/能力基线、§6.4 升级场景测试设计、无业务回归 | 采集基线（仅授权后）；记录环境/夹具/原始数据；D0 静态项立即记录、构建产物/性能实测待授权；无可比数字不比较 | 测试文件 + 基线报告路径/结果 + D0 基线 |
| B1 | B1.1–B1.4 的失败→通过回归（F-01…F-03、F-16、F-19、F-31、F-30 若 D-04）；共享 tracker/异常矩阵；锁计数；哨兵；File/SQLite + 隔离 PG for usage；全套离线 + 架构边界 + 模型可见字节 golden | 批次额外开销/重试/用量对账无不可接受退化（对照 B0） | 测试/运行摘要 + 故障注入记录 + golden 对比 |
| B2 | 三后端契约 suite（PG 隔离 job 必跑）、内存 fake 无路径；墓碑/删除/清理崩溃注入；PG 锁、SQLite 时区/quick_check/损坏；跨语言备份 fixture；BabelDOC 缓存（若保留）；迁移/回滚演练；F-27 迁移中断与升级续跑场景 | quick_check 次数/耗时、整章写放大/WAL/提交延迟、列表/读取、事务/锁等待与 B0 对比（Q-DB-01/05/06/10）；无退化证据 | 契约/集成结果 + 基准对比 + 备份恢复演练记录 |
| B3 | 状态机矩阵/非法转移/旧值映射；F-07/F-08/F-19/F-21/F-22/F-39；真实 PG/SQLite 并发/重复投递/租约/取消/恢复；Desktop 并发/关停（临时根）与 catalog `user_version` 升级/回滚；Provider 契约/安全摘要/指纹/wire 字节 golden/AttemptRecord/ErrorCategory；旧状态字段/API 兼容；§6.4 升级场景 | 队列/恢复/取消时延、Desktop 并发资源、PG 锁/pool/事件循环、Provider 重试/等待与 B0 对比（Q-DB-03/04/07/08/09/15）；租约参数经批准 | 状态机/故障/集成结果 + Provider 契约记录 + 准基准对比 + 升级/回滚演练 |
| B4 | M-01…M-14 合成迁移测试；旧新有效视图逐字节/逐字段/顺序/指纹 parity；影子窗口差异=0/无 `sync_gap`；回填/cutover/反向导出回退崩溃点；`glossary.backend` 三态（legacy、shadow、library）；F-09/F-36/F-34；隔离 PG + SQLite/Desktop 临时根 + catalog 备份/恢复；pipeline/审阅 golden 不变 | 术语快照构建/渲染/指纹/迁移耗时/内存与基线对比；缓存命中未意外失效；pg 术语搜索 Q-DB-12 | 影子差异报告 + 迁移/回退演练记录 + 基准对比 |
| B5 | D0 基线对照；默认档（无 extras）`sys.modules`/EPUB 全流程/CLI/Desktop 冒烟；完整档 `wenyi-core[pdf]` 等 extras 回归；保留格式回归/EPUB golden；AGPL/边界/文档/能力一致性检查；F-33/F-40/F-32（若保留/批准）；未批准项零变更审计 | 包体积/依赖集合/启动/最小核心资源与 D0 基线对比（实测；无数据不写收益） | 打包矩阵结果 + D0 对比 + 审计清单 + 用户决策记录 |
| B6 | 生成 schema/错误码/运行时校验/`chapterIssues`/WS 重连（F-28/F-29）E2E；术语 M:N/状态 UI；a11y/焦点；两端 typecheck/build/前端边界；真实 WebView 冒烟按计划记录；旧协议兼容 | 前端请求峰值/长任务/首屏/bundle 与 B0 对比；mock 与真实分开 | E2E/契约结果 + 前端性能对比 + WebView 冒烟记录（或未运行说明） |
| B7 | 全量离线 Python/Rust/前端/契约/打包/隔离 PG-Redis；架构豁免只减不增；已批准清理项回归；`.pyi`/payload/schema 一致性（获批）；性能/应急恢复演练 | 与 B0 最终对比（各指标 + 原始样本）；阈值/容差经用户确认；Route B/重写评估输入 | 全量验证证据 + 最终基准报告 + 决策评估 |

通用：每批结束跑一次完整受影响集合（最终合入前全量；`AGENTS.md` 的风险驱动验证范围）；失败/未运行必须明确写出；任何“性能通过”以实际测量为准。

---

## 12. 待验证问题（Q-01…Q-18）与测试/基准映射

> 来自 [OPEN_QUESTIONS_AND_EXPERIMENTS.md](../../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md)；全部本阶段未执行。是否需要真实服务/费用/额外授权见列。

| Q | 问题摘要 | 主要测试/故障注入/基准 | 批次 | 真实服务/费用/授权边界 |
| --- | --- | --- | --- | --- |
| Q-01 | `UsageCoordinator` 共享 `UsageTracker` 双协调器重复计数 / prepare 后异常窗口 | F-03；`test_s4_usage_ledger.py`；共享 tracker 交错 flush + 每个异常点；File/SQLite + 隔离 PG | B1（F-03 为门禁） | 离线；PG 用隔离测试服务（无需付费模型） |
| Q-02 | 术语抽取失败被 `_ask_json(default=[])` 吞掉且写完成键 → 续跑不重抽 | F-16 语义 + `test_s4_glossary_extract_failure.py`；FakeClient 429/超时/坏 JSON/成功空；事件/键/续跑断言 | B1 | 纯离线 |
| Q-03 | Web 删除在 `rmtree` 部分完成后崩溃/失败：PG 行仍在且 `initialized` | F-06；隔离 PG + 临时 `DATA_DIR`；文件占用/崩溃注入；删除中列表/读取/导出/新任务 | B2 | 隔离 PG；无费用 |
| Q-04 | PG session advisory lock 跨 `PostgresStorage` 实例同线程重入自阻塞；可达性 | F-20；隔离 PG 两 adapter 同 scope（带超时/取消避免挂死）+ 调用点静态扫描 | B2 | 隔离 PG；无费用 |
| Q-05 | `run_steps` 阶段间锁释放窗口让另一写者进入/覆盖 | F-08/F-20 相关；`test_s4_run_steps_lock.py` + 并发 runner/编辑；fake 锁计数 + SQLite/PG 集成 | B1（行为）/B3（调度） | 离线 + 隔离 PG；无费用 |
| Q-06 | 空/空白 target 在 EPUB/HTML/DOCX/TXT/PDF 导出的回退效果 | F-35；合成书状态 `None`/`""`/空白三态单/双语导出；DOCX/PDF 需工具/fake bridge（按 D-05/D-06 决定后才改行为） | B5（条件）；测试基线可在 B0/B1 锁定 | 离线；PDF 外部 bridge 用假服务；本阶段不改 |
| Q-07 | SQLite 修订历史本地偏移文本时间戳排序在跨时区/DST 错序 | F-24；临时 SQLite 注入不同偏移时间戳，断言 `load_segment_history` 顺序；对照 PG 行为 | B2 | 离线 SQLite；无费用 |
| Q-08 | SQLite 每连接 `PRAGMA quick_check` 耗时/列表放大倍率 | F-37（SQLite 指标）；B0 基准 10/100/1000 项目列表/打开/`quick_check` 次数与耗时；合成库大小梯度 | B0（基线）/B2（优化对比） | 离线；无真实数据 |
| Q-09 | BabelDOC 提取缓存双路径互相覆盖/不能复用（共享 `source/`） | F-10；假 bridge + 临时目录，pipeline `read_pdf_babeldoc` 与 SDK `_once` 交叉读写、不同 pages/并发 | B2（若保留 BabelDOC） | 假 bridge，纯离线；真实 bridge 不调用 |
| Q-10 | Rust `ADMISSION` 串行化所有格式操作；EPUB 导出整书内存峰值 | F-37（内存/RSS/导出）；B0 合成 EPUB-S/M/L 单/并发导出 RSS/耗时/CPU；输出字节回归；原生并发改变需批准 | B0（基线）/B7（优化决策） | 离线；大内存测试在隔离机器/限额下，不碰真实书 |
| Q-11 | DOCX 导出图片位置/页眉页脚/脚注/超链接丢失与 `_write_media` 字面 XML 依赖 | F-35；生成最小 DOCX fixture（行内图/表格图/页眉/超链接等），解包/XML/LibreOffice（批准后工具）比对；先文档化限制 | B5（若保留/决定 D-06 后） | 离线；LibreOffice 可用性需批准/环境 |
| Q-12 | Rust 写升级备份/Python 恢复 roundtrip 与未来 schema 漂移 | F-26；Rust 生成 snapshot → Python 校验/恢复 → 回读；反向 Python backup-plan → Rust snapshot；损坏/未知版本/链接/穿越 | B2 | 隔离临时数据根/构建；无真实数据 |
| Q-13 | 前端 `chapterIssues` 不在失效表导致完成/恢复后陈旧 | F-28；Playwright mock WS：完成/恢复/重连后观察请求/显示；E2E | B6（B0 测试骨架） | 离线 mock；无真实服务 |
| Q-14 | 真实打包 Tauri/WebView 更新/备份/原生保存/托盘/通知端到端可靠性 | L5/L6 打包 WebView 冒烟计划（§7/§8）；不在 mock E2E 中替代；记录未自动化项 | B0 计划 / B6/B7 执行（按批准） | 需打包/OS/GUI/人工参与，高成本，必须授权；不调用真实模型 |
| Q-15 | `max_tokens` 是否与 thinking/reasoning token 共享上限；各 provider 真实语义 | Provider 契约/Fake 响应（结构分支）；只读 SDK/文档；真实测量需单独批准与预算 | B3 设计 / 授权实验 | 真实调用需用户明确批准、限定测试 key/预算；默认禁止 |
| Q-16 | LLM 命中/拦截/流式异常时 usage 缺失/截断；JSON 修复行为实际分布 | F-11…F-18/F-17；Fake/已有离线样本；真实分布需提供日志或授权实验 | B1/B3 | 默认离线；真实调用/日志涉及隐私需授权 |
| Q-17 | `review_results.py` 等投影在混合失败/恢复序列下的分支行为 | `test_s4_review_results.py` + 恢复矩阵（completed/partial/failed/interrupted/取消/旧 review 目录）；FakeClient，临时目录 | B1（基线）/B3（恢复策略） | 纯离线 |
| Q-18 | 插件清单/升级通道当前上游实际发布状态与签名能力 | 只读网络检查（若未来允许）或目标仓库当前状态记录；不在测试中联网；加固方案按 D-09 | B5（若保留 BabelDOC） | 只读网络需用户允许；本阶段未查；不默认联网 |

**未验证声明**：以上 Q-01…Q-18 全部未执行；本文件没有运行任何测试/基准/外部服务，所有数量为 Stage 3 静态计数，所有性能/阈值/基线数字待 B0 及后续获批执行后生成。本阶段结束时测试/基准状态仍为 `planned / not started`。

---

## 13. 事实 / 推断 / 未知 / 冲突（本文件）

- **事实（`VERIFIED`，STATIC）**：§1 测试资产与 CI/配置来自 Stage 3 静态盘点（`TESTING_AND_CI.md`、`STABILITY_REVIEW.md` §8、`PERFORMANCE_REVIEW.md`、`SOURCE_COVERAGE.md`、`MAINTENANCE_REVIEW.md` §3.2）；Stage 4 只读复核了顶层 `def test_`=2,448、Web/Desktop spec=56+36=92（静态）及关键源码路径；本阶段未运行任何测试/构建/基准/服务/外部调用。
- **推断（`INFERRED`）**：测试基础设施可复用性、故障注入可捕获的缺陷、基准指标对真实瓶颈的代表性、门禁成本/耗时；均需 B0 起实际执行验证。
- **未知（`UNKNOWN`）**：测试真实通过率/覆盖率/flake 率、真实打包 WebView/OS/升级恢复行为、真实 PG/Redis 并发与延迟、真实模型/Provider 语义/用量/质量、性能基线数值与内存峰值、用户真实数据规模（不得未经授权查看）。
- **冲突/口径（`CONFLICTING`）**：现有测试函数计数 3,049（含类/嵌套）vs 2,448（顶层）/skip 行 31 vs 旧 17 属口径差异；空 target 导出（D-05）、DOCX 保真（D-06）、Web 鉴权默认（D-04）、凭据 reveal（D-08）、macOS 最低版本（D-07）等未决；PDF/BabelDOC/SDK/Web/非 EPUB 去留与术语共享语义（Q-P1…Q-P6）均为用户待决事项；本文件测试不得把任何推荐当成已批准范围。
