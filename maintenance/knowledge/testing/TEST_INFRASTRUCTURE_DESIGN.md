# Stage 5 测试基础设施设计（TEST_INFRASTRUCTURE_DESIGN）

> 状态：Stage 5 基础测试设施与隔离实测（实测/隔离测试；未修改正式业务行为；仅新增隔离测试）
> 基线：main @ f85d2229（2026-12-25）
> 证据标记：VERIFIED / INFERRED / UNKNOWN / CONFLICTING（依次表示实测、静态推断、未验证、冲突证据）

## 1. 目标与边界

Stage 5 在 `packages/core/tests/stage5/` 新增了一套**独立、离线、可复用**的测试基础设施，用于：

1. 生成确定性的合成项目/状态（FileStorage 与 SqliteStorage 同一逻辑输入）；
2. 以脚本化 FakeClient/FakeProvider 覆盖正常与异常 provider 场景，不访问网络、不需要凭据；
3. 在生命周期点注入测试故障，并记录触发事件；
4. 对项目状态做快照、差异比较、完整性检查和只读校验；
5. 用共享契约同时验证 FileStorage 与 SqliteStorage，并显式标注跨后端差异；
6. 固化 Stage 4 已确认的 R-01/R-02 等基线缺陷复现（characterization tests）。

**未做**：未修改任何业务代码、提示词、算法、配置、正式依赖清单、既有测试或既有 Stage 2–4 文档；未访问网络/真实 LLM/真实外部服务/PG/Redis；未运行任何 git 写操作。PostgreSQL/Redis/真实前端渲染不在本次实测范围，文档中均标明未验证。

## 2. 文件与公开 API

| 文件 | 主要符号 | 职责 |
| --- | --- | --- |
| [`synthetic.py`](../../../packages/core/tests/stage5/synthetic.py) | `SyntheticParams`、`PROFILES`、`build_document`、`generate_project`、`content_sha256`、`footprint`、CLI `main` | 参数化合成项目生成与自检；详见 [SYNTHETIC_DATASET_DESIGN.md](SYNTHETIC_DATASET_DESIGN.md) |
| [`fake_provider.py`](../../../packages/core/tests/stage5/fake_provider.py) | `SCENARIOS`、`ScriptedFakeClient`、`ScriptedFakeProvider`、`request_error`、`run_provider_script`、`scripted_context` | 10 种离线 provider 场景；Client 扩展现有 `FakeClient`，Provider 扩展 `FakeProvider` 并走真实 `provider_retry` 分类 |
| [`faults.py`](../../../packages/core/tests/stage5/faults.py) | `FaultInjector`、`FaultRule`、`intercept`、`LIFECYCLE_POINTS`、`STAGE4_RISK_POINTS` | 默认关闭的测试进程内故障注入；详见 [FAULT_INJECTION_FRAMEWORK.md](FAULT_INJECTION_FRAMEWORK.md) |
| [`integrity.py`](../../../packages/core/tests/stage5/integrity.py) | `snapshot_storage`、`check_state_integrity`、`diff_snapshots`、`compare_snapshots`、`sqlite_fingerprint`、`storage_fingerprint`、`full_integrity_report`、`verify_original_manifest` | 通用状态完整性检查与只读证据工具；详见 [DATA_INTEGRITY_AUDIT.md](../../audit/reliability/DATA_INTEGRITY_AUDIT.md) |
| [`storage_contract.py`](../../../packages/core/tests/stage5/storage_contract.py) | `CASES`（10 个场景）、`run_storage_contract`、`run_all_contracts`、`postgres_contract_hook`、`EXPECTED_DIFFERENCES` | File/SQLite 共享契约与显式差异；详见 [STORAGE_CONTRACT_TEST_REPORT.md](../../audit/database/STORAGE_CONTRACT_TEST_REPORT.md) |
| [`test_stage5_infrastructure.py`](../../../packages/core/tests/stage5/test_stage5_infrastructure.py) | 49 个用例 | 合成数据、provider 场景、故障注入、完整性工具 |
| [`test_stage5_storage_contract.py`](../../../packages/core/tests/stage5/test_stage5_storage_contract.py) | 3 个用例 | 两端共享契约全量执行 + PG hook 不伪造结果 |
| [`test_stage5_backup_restore.py`](../../../packages/core/tests/stage5/test_stage5_backup_restore.py) | 5 个用例 | 仅 SQLite 临时目录的备份/恢复/损坏/wal 验证 |
| [`test_stage5_reliability_baseline.py`](../../../packages/core/tests/stage5/test_stage5_reliability_baseline.py) | 12 个用例 | R-01、R-02、R-16 的基线特征化测试 |

## 3. 离线运行方式（VERIFIED）

- 准备：使用 lab 虚拟环境 `<lab>/venv/Scripts/python.exe`（已安装 pytest 与项目依赖，无需联网）；`<lab>/src` 是基线源码叠加已安装 `_epub_native.pyd` 的覆盖层。
- 设置环境变量（PowerShell 示例；`<lab>` 为与仓库同级的 `_wenyi_stage5_lab`）：

```powershell
$env:PYTHONPATH = "<lab>/src;<repo>/packages/core;<repo>/packages/cli;<repo>/packages/backend;<repo>/apps/api;<repo>/apps/desktop/backend"
$env:WENYI_DESKTOP_VERSION = "1.11.0"
$env:PYTHONUTF8 = "1"
$env:PYTHONDONTWRITEBYTECODE = "1"
```

- 运行 Stage 5 新增测试（注意 `-o "pythonpath=" --import-mode=importlib`）：

```powershell
<lab>/venv/Scripts/python.exe -m pytest -q -o "pythonpath=" --import-mode=importlib `
  packages/core/tests/stage5 `
  --basetemp <lab>/temporary/pytest_stage5 -p no:cacheprovider
```

原因（VERIFIED）：仓库 `pyproject.toml` 的 `pythonpath = ["packages/core", "packages/cli"]` 会在默认 prepend 导入模式下把仓库 `packages/core` 插到 `PYTHONPATH` 之前，导致导入未编译的仓库 `wenyi_core`（缺少 `_epub_native`）而收集失败；清空 `pythonpath` 并改用 `importlib` 导入模式后，导入顺序回到 `PYTHONPATH`，lab 覆盖层优先。测试仍通过 `tests.stage5.*` 与 `tests.pipeline_fixtures` 复用仓库测试包（`packages/core` 在 `PYTHONPATH` 中）。

- 本次实际结果：`69 passed, 1 warning in 6.54s`（警告为第三方 anyio 对 pytest 10 的弃用提示，与本套件无关）；完整输出见 `_wenyi_stage5_lab/logs/stage5_infra_pytest.txt`。按文件用例数：infrastructure 49、storage_contract 3、backup_restore 5、reliability_baseline 12。
- 合成数据/契约报告生成命令：

```powershell
<lab>/venv/Scripts/python.exe -m tests.stage5.synthetic --profile medium --backend sqlite --out <lab>/synthetic --replace
<lab>/venv/Scripts/python.exe -m tests.stage5.storage_contract --work-root <lab>/temporary/contract_work --out <lab>/contract/storage_contract_report.json
<lab>/venv/Scripts/python.exe -m tests.stage5.integrity verify-manifest --root <workspace>/sample --manifest <lab>/inventory/original_manifest.json --out <lab>/integrity/original_samples_verification.json
```

## 4. 各测试模块覆盖内容

### 4.1 `test_stage5_infrastructure.py`（49）

- **合成数据**：参数校验与档位规模；tiny 合成（3 章×6 段）在 File/SQLite 上计数、术语/冲突、事件、Review、用量与完整性 0 发现；跨后端内容/源哈希一致、同参数可复现、换种子改变内容；非空目标目录拒绝写入。
- **Provider 场景**：`SCENARIOS` 10 种场景目录断言；`ScriptedFakeClient` 每种场景的返回/异常、调用与尝试记录、延迟与脚本推进；`ScriptedFakeProvider` 单次失败异常类型（`EmptyResponseError`、`TruncatedResponseError`、`ProviderRequestError`）、正常/非法 JSON/延迟、瞬态错误重试一次成功（429、5xx、timeout、connection drop、response lost、empty response）、截断响应不重试、重试耗尽事件 `llm_retry_exhausted`。
- **故障注入**：默认关闭；非 pytest 进程启用抛错；`at_call`/`times`/回调/守卫前后触发与记录；在真实 `FileStorage`/`SqliteStorage` 上拦截 `write_artifact`（`save.before` 阻止写入、`save.after` 写入已发生但调用方收到异常）、`save_chapter_with_status`（`commit.after` 后章节与 manifest 已提交、重试幂等）、`ScriptedFakeClient.complete`（`provider.after` 请求已返回但确认丢失），以及模拟导出目标的 `export.render`/`export.publish` 守卫。
- **完整性工具**：干净状态 0 发现；删除章节文件/行被识别为 `missing`；`usage-pending.json`、`.initializing.json`/`initializing.json`、孤儿章节被识别为 `uncommitted`；重复章节索引被识别为 `inconsistent`；检查过程自身创建文件被识别为 `tool_caused`；快照差异分类；manifest 校验工具检测篡改/缺失/多余文件。

### 4.2 `test_stage5_storage_contract.py`（3）

- `test_storage_contract_all_cases[file|sqlite]`：各执行 `storage_contract.CASES` 的 10 个场景并核对显式差异证据；`test_postgres_hook_does_not_fake_results`：无服务时与仅有 URL 时均返回 `status=not_run`、`claimed=false`，不产生伪造的 PG 结论。

### 4.3 `test_stage5_backup_restore.py`（5，SQLite 临时目录）

- 静止状态整库复制恢复后快照一致且完整性干净；在线 `sqlite3.Connection.backup` 能捕获尚在 WAL 中的 `custom/online-marker.json` 与新增术语；运行中仅复制 `state.sqlite3` 会静默丢失未 checkpoint 的产物（且副本完整性检查仍显示干净）；损坏备份被拒绝为 `database_corrupt` 且原字节不变；只读打开缺失数据库不会创建文件。

### 4.4 `test_stage5_reliability_baseline.py`（12）

- 以**基线特征化 / 修复后翻转断言**方式固定 R-01（7 种失败场景 extractor 返回 `[]`、正常对照可抽取、失败批次仍写 `batch_glossary_extracted` 且 `completed_batch_glossary_keys(7)=={"0:1"}`）、R-02（File/SQLite 两个共享同一 `UsageTracker` 的 `UsageCoordinator` 使账本 calls 1→3→4 而非 2）、R-16（`UsageTracker.record(..., None, ...)` 不增加 calls 且不建 `by_stage`）。详见 [FAILURE_INJECTION_REPORT.md](../../audit/reliability/FAILURE_INJECTION_REPORT.md)。

## 5. 已知限制

- 所有用例只使用合成/临时目录；真实样例仅由 `integrity.py` 的只读命令校验，不进入 pytest 写入路径。
- FakeClient/FakeProvider 是离线替身，不验证真实 SDK 解析、网络超时或真实计费；真实 provider 行为为 `UNKNOWN`。
- 故障注入只在测试显式 `intercept`/`guard` 的位置生效，不是产品内建钩子；导出/解析等映射点目前仅通过模拟目标验证框架语义，未接入真实导出渲染链路。
- 未执行 PostgreSQL、Redis、Desktop 进程/工作流并发、前端 Playwright 或真实 LLM 测试（`UNKNOWN`）。
- 未与既有全套测试一起运行；本次运行新增 Stage 5 套件（69 passed）并以 `test_test_layout.py`（2 passed）做测试目录布局回归，另执行 `ruff check`/`ruff format --check`（均通过）。

## 6. 相关文档

- [SYNTHETIC_DATASET_DESIGN.md](SYNTHETIC_DATASET_DESIGN.md)
- [FAULT_INJECTION_FRAMEWORK.md](FAULT_INJECTION_FRAMEWORK.md)
- [PERFORMANCE_BENCHMARK_FRAMEWORK.md](PERFORMANCE_BENCHMARK_FRAMEWORK.md)
- [STORAGE_CONTRACT_TEST_REPORT.md](../../audit/database/STORAGE_CONTRACT_TEST_REPORT.md)
- [FAILURE_INJECTION_REPORT.md](../../audit/reliability/FAILURE_INJECTION_REPORT.md)
- [DATA_INTEGRITY_AUDIT.md](../../audit/reliability/DATA_INTEGRITY_AUDIT.md)
