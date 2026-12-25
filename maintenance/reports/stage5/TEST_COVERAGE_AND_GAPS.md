# Stage 5 测试覆盖与缺口（TEST_COVERAGE_AND_GAPS）

> 状态：Stage 5 最终测试评估（仅新增 `packages/core/tests/stage5/`；未修改业务代码/既有测试；未调用真实外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测） / `INFERRED`（静态推断） / `UNKNOWN`（未测） / `CONFLICTING`（矛盾）

---

## 1. 新增测试套件与实测结果

- **位置**：`packages/core/tests/stage5/`；公开辅助模块见 [TEST_INFRASTRUCTURE_DESIGN.md](../../knowledge/testing/TEST_INFRASTRUCTURE_DESIGN.md)、[SYNTHETIC_DATASET_DESIGN.md](../../knowledge/testing/SYNTHETIC_DATASET_DESIGN.md)、[FAULT_INJECTION_FRAMEWORK.md](../../knowledge/testing/FAULT_INJECTION_FRAMEWORK.md)。
- **最终验证命令（lab venv，离线）**：

```powershell
$env:PYTHONPATH = "<lab>/src;<repo>/packages/core;<repo>/packages/cli;<repo>/packages/backend;<repo>/apps/api;<repo>/apps/desktop/backend"
$env:WENYI_DESKTOP_VERSION = "1.11.0"; $env:PYTHONUTF8 = "1"; $env:PYTHONDONTWRITEBYTECODE = "1"
<lab>/venv/Scripts/python.exe -m pytest -q -o "pythonpath=" --import-mode=importlib `
  packages/core/tests/stage5 --basetemp <lab>/temporary/pytest_stage5_final -p no:cacheprovider
```

- **结果（`VERIFIED`，最终复跑日志 `_wenyi_stage5_lab/logs/stage5_infra_pytest_final.txt`）**：`69 passed, 1 warning in 6.63s`（warning 为 anyio `PytestRemovedIn10Warning`，与本套件无关）；子代理此前运行记录为 6.34 s / 6.54 s，差异为正常运行波动。`ruff check`：`All checks passed!`；`ruff format --check`：`10 files already formatted`。
- **为何必须清空 pytest pythonpath**：仓库 `pyproject.toml` 的 `pythonpath = ["packages/core", "packages/cli"]` 在默认 prepend 模式下会先导入未编译 `_epub_native` 的仓库 `wenyi_core`，导致收集失败；`-o "pythonpath=" --import-mode=importlib` 让 `PYTHONPATH` 的 lab overlay（基线源码 + 已安装 v1.11.0 的 `_epub_native.pyd`）优先。**未修改仓库 `pyproject.toml`/conftest 或既有测试来规避此问题。**

### 1.1 文件与用例分布

| 文件 | 类型 | 用例数 | 覆盖 |
| --- | --- | ---: | --- |
| `synthetic.py` | 生成器模块（572 行） | — | 参数化合成项目（File/SQLite）、伪词表、确定性哈希、自检、CLI |
| `fake_provider.py` | 替身模块（323 行） | — | 10 种离线 provider 场景（`ScriptedFakeClient`、`ScriptedFakeProvider` + 真实 `provider_retry`） |
| `faults.py` | 故障注入模块（235 行） | — | 默认关闭、仅 pytest 可启用；`FaultInjector`/`FaultRule`/`intercept`/`guard`、生命周期点与 R-01…R-20 映射 |
| `integrity.py` | 完整性工具（851 行） | — | 快照/差异/完整性分类（missing/uncommitted/inconsistent/tool_caused）、File/SQLite 指纹、只读 manifest 校验 |
| `storage_contract.py` | 共享契约（824 行） | — | 10 个契约场景、显式跨后端差异、PG hook（无服务时不伪造结果） |
| `test_stage5_infrastructure.py` | 测试 | 49 | 合成数据、provider 场景、故障注入、完整性工具正反例 |
| `test_stage5_storage_contract.py` | 测试 | 3 | File/SQLite 契约全量 + PG hook `not_run/claimed=false` |
| `test_stage5_backup_restore.py` | 测试 | 5 | SQLite 临时目录：静止复制恢复、在线 backup（含 WAL）、仅主库静默丢失、损坏拒绝、只读缺失库不创建 |
| `test_stage5_reliability_baseline.py` | 测试 | 12 | R-01（7 种失败+正常对照+检查点）、R-02（File/SQLite 共享 tracker 双计）、R-16 |
| **合计** | **10 个文件** | **69** | 全部通过（无 skip/xfail） |

---

## 2. 覆盖矩阵与证据质量

| 能力/风险域 | 覆盖内容 | 测试/证据 | 强度 |
| --- | --- | --- | --- |
| 合成数据 | 参数校验、档位、File/SQLite 同逻辑内容/源哈希一致、可复现、换 seed 变内容、拒绝非空目录；生成后完整性 0 发现 | `test_synthetic_*`；lab `synthetic/{small,medium,large}_{sqlite,file}.json` | 强（契约/机制）；不代表真实文本/语言质量 |
| 离线 Provider 场景 | normal、delay、timeout、connection_drop、response_lost、rate_limit_429、server_error_5xx、empty_response、truncated_response、invalid_json；重试 1 次成功/429 耗尽/截断不重试事件 | `test_scripted_*`；`ScriptedFakeProvider` 走真实 `provider_retry` 分类 | 中–强（离线）；真实 SDK 解析/网络/计费未测 |
| 故障注入框架 | 默认关闭、非 pytest 抛错；`at_call`/`times`/回调/guard；`save.before` 不写入、`save.after` 已写但报错、`commit.after` 已提交且重试幂等、`provider.after` 已收响应、模拟 export 前后置 | `test_fault_*` | 强（框架语义）；未接入真实导出渲染器/worker |
| 完整性工具 | 干净 0 发现；缺章节 missing；`usage-pending`/初始化标记/孤儿章节 uncommitted；重复章节索引 inconsistent；工具读副作用 tool_caused；快照差异分类；manifest 篡改/缺失/多余 | `test_integrity_*`、`test_verify_manifest_*` | 强（合成状态） |
| 存储契约 | 10 场景：manifest/init、artifact/record/key 安全、events/checkpoint、usage 两阶段恢复与外部修改拒绝、章节与导出快照、术语生命周期/冲突/解析/删除、state_lock 差异、正式产物写入差异、只读快照、备份恢复 | `test_storage_contract_all_cases[file|sqlite]`；`contract/storage_contract_report.json` | 强（File/SQLite）；PG 未跑 |
| 备份/恢复 | 见 §1 的 5 个 SQLite 用例 + lab A1–A5（真实规模副本） | 本套件 + [备份与恢复验证](../../audit/reliability/BACKUP_AND_RESTORE_VALIDATION.md) | 强（SQLite 本地）；PG/Redis/Desktop 更新未测 |
| 基线缺陷固化 | R-01 全 0 摘要 + 事件 + 检查点；R-02 calls 1→3→4；R-16 不计 calls | `test_stage5_reliability_baseline.py` | 强（真实代码路径，无 Provider 请求） |
| 性能基线 | 真实副本 quickcheck/端点/页面/并发/续翻/写入/SQL 画像 | lab `benchmarks/`；见 [MEASURED_PERFORMANCE_BASELINE.md](MEASURED_PERFORMANCE_BASELINE.md) | 中（单机、进程内、热缓存；非 SLA） |
| 打包/依赖 | 已安装包结构、PYZ、启动、依赖计数、导入延迟 | lab `packaging/`；见 [PACKAGING_BASELINE.md](../../audit/packaging/PACKAGING_BASELINE.md) | 中（仅静/已安装包；未重建） |

---

## 3. 覆盖缺口（未运行/不可运行，均不计为通过）

| 缺口 | 状态 | 原因/影响 | 后续所需 |
| --- | --- | --- | --- |
| PostgreSQL 存储契约/迁移/锁/连接池/备份恢复 | **UNKNOWN（BLOCKED）** | 本机无 `psql`/`postgres`/`pg_ctl`/`initdb`，Docker `com.docker.service` 停止且按约束不启动；`postgres_contract_hook` 仅返回 `not_run/claimed=false` | 隔离测试 PG（`WENYI_TEST_DATABASE_URL`）后执行契约 hook、锁/重入/池压力、`pg_dump -Fc`+`DATA_DIR` 恢复演练 |
| Redis 队列/进度/缓存/TTL/降级 | **UNKNOWN（BLOCKED）** | 无 `redis-server`/`redis-cli`，Docker 不可用；Redis 非存储权威但属 Web 运行时 | 隔离 Redis（`WENYI_TEST_REDIS_URL`）验证入队/重试/进度/故障降级/AOF 恢复 |
| 真实浏览器/React 渲染、WebView2、WS、E2E | **UNKNOWN** | 未运行 Playwright/前端构建（Node v24.22.1 低于 `engines ^26.13.0`，`pnpm` 探测失败）；性能与 `chapterIssues` 陈旧性按代码推断 | 合规 Node/pnpm 环境 + Playwright mock/真实服务 E2E + 浏览器性能指标 |
| 真实 Provider/LLM/MinerU/BabelDOC/计费 | **UNKNOWN / 禁止调用** | Stage 5 约束禁止付费调用与真实 key；仅 Fake/静态 | 经授权的受控测试环境、最小配额与账单核对；不在 CI 使用真实 key |
| PyInstaller / CLI onefile / wheel / Tauri / Docker 镜像重建 | **UNKNOWN（BLOCKED）** | 缺 `cargo`/`rustc`、PyInstaller、`makensis`、Docker daemon、正确 Node/pnpm；仓库无构建产物目录 | 完整工具链/隔离构建机，按打包基线 §5 流程重建并测量 |
| 导出/PDF/DOCX 真实渲染与失败清理 | **UNKNOWN**（部分模拟） | 复现仅用模拟 render/exports；真实导出器与 Desktop worker 未运行 | 真实导出集成测试 + 故障注入 + 临时目录清理断言 |
| 大章节/高并发写/掉电/Windows 锁定/磁盘耗尽/长稳 WAL | **UNKNOWN** | 只测小章节/小事件与单进程读并发 | 压测/故障注入环境与慢盘/断电模拟 |
| 既有 Python 全量测试、前端 typecheck/build/E2E | **未在 Stage 5 重跑** | Stage 5 约定仅新增测试；未修改产品代码故未重跑既有全量套件；子代理另跑 `test_test_layout.py` 2 passed（非本次最终复跑） | 任何后续业务修复必须按其风险运行受影响及全量测试 |
| 真实 File 后端样例/备份/并发复制 | **UNKNOWN** | 无真实 File 样例；仅合成契约与关闭后整目录复制 | 用合成/真实规模 File 状态补备份、运行中复制、损坏 JSON 注入 |
| Desktop 更新备份/恢复 Rust↔Python 端到端 | **UNKNOWN** | 仅静态核对更新快照/校验/recover 代码 | Windows 安装包升级/回滚演练（隔离数据根） |

---

## 4. 基线特征化测试的使用规则

1. `test_stage5_reliability_baseline.py` 中的 R-01/R-02/R-16 断言描述**当前缺陷行为**，用于防止无意改变行为或“修一半”；修复对应产品代码时必须**翻转断言**为正确语义（例如 R-01 失败不写完成检查点、R-02 账本 calls 等于真实调用次数），不得删除测试规避。
2. `StorageContract` 的 `EXPECTED_DIFFERENCES` 明确记录 File/SQLite 的 `state_lock` 回滚、正式产物写入、事件行形状、只读范围差异；未来统一契约时需更新报告与差异文档，而不是把差异当作“全部相同”。
3. 故障注入默认关闭且仅允许在 pytest 进程启用；不得在生产代码路径默认打开或把故障钩子带入产品构建。
4. 新增测试与生成器只使用合成/临时目录；真实样例仅通过 `integrity` 只读校验命令访问，绝不进入 pytest 写入路径。

---

## 5. 事实 / 推断 / 未知

- **事实（`VERIFIED`）**：新增 10 个文件/69 用例全部通过（6.63 s 最终复跑）；ruff check/format 通过；File/SQLite 契约各 10/10；合成 small/medium/large 生成 6 次、完整性 0 发现、跨后端哈希一致；PG hook 不伪造；SQLite 备份/恢复/WAL 丢失/损坏拒绝均实测；R-01/R-02/R-16 基线实测。
- **推断（`INFERRED`）**：合成契约和基线测试可有效防止后续重构回归；但离线 Fake 行为不能替代真实 SDK/网络/计费；无浏览器 E2E 无法确认前端失效/渲染。
- **未知（`UNKNOWN`）**：§3 全部缺口；真实 PostgreSQL/Redis/Desktop 更新/前端/真实 Provider/构建产物/大章节与掉电。
