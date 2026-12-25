# Stage 6 测试结果（TEST_RESULTS）

> 状态：Stage 6 最终测试记录（全部为离线/隔离测试；未调用真实 Provider/MinerU/BabelDOC/网络；未改业务代码以外的测试预期仅限已修复语义）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（本次实际运行） / `INFERRED` / `UNKNOWN` / `CONFLICTING`

---

## 1. 测试环境与关键说明（`VERIFIED`）

- 解释器/环境：lab venv `_wenyi_stage5_lab/venv/Scripts/python.exe`（Python 3.12.10，依赖由 Stage 5 `requirements-stage5.txt` 安装）；`PYTHONPATH` 优先指向 `_wenyi_stage5_lab/src`（基线源码 + 已安装 v1.11.0 的 `_epub_native.pyd`），其后为仓库 `packages/core`、`packages/cli`、`packages/backend`、`apps/api`、`apps/desktop/backend` 及对应 tests 目录（桌面/后端测试需要 `desktop_test_support` 等模块）。
- **本机临时目录注意**：主机默认 `TEMP`/`TMP` 指向的目录在当前权限下不可写；SQLite 大事务 spill 临时文件时因此返回 `OperationalError: unable to open database file`（raw SQLite 复现 `PRAGMA temp_store=MEMORY` 可规避，确认是临时目录环境问题）。本次所有正式测试命令将 `TEMP`/`TMP` 设为可写的实验临时目录（`_wenyi_stage5_lab/temporary`，环境变量，非产品改动），之后结果稳定。该环境事实不影响正常可写 TEMP 的部署，但后续 CI/本机运行测试应确保 TEMP 可写。
- 环境变量：`WENYI_DESKTOP_VERSION=1.11.0`、`PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`、`TIKTOKEN_CACHE_DIR` 指向已安装生产包内的本地 tiktoken 缓存（离线）。
- pytest 参数：`-q -o "pythonpath=" --import-mode=importlib`（避免仓库 pyproject 的 pythonpath 优先加载未编译 `_epub_native` 的仓库 `wenyi_core`，确保加载实验区 overlay）；`--basetemp _wenyi_stage5_lab/temporary/...`、`-p no:cacheprovider`。

---

## 2. 修复后测试结果总览（`VERIFIED`）

| 测试范围 | 结果 | 时间 | 日志（仓库外） | 备注 |
| --- | --- | ---: | --- | --- |
| Stage 6 新增（`packages/core/tests/stage6/`） | **75 passed** | 4.54 s | `logs/stage6_pytest_final.txt` | 无失败/跳过；见 §3 分布 |
| Stage 5 既有套件（`packages/core/tests/stage5/`） | **69 passed** | 6.68 s | `logs/stage5_after_stage6_pytest.txt` | R-01/R-02/R-16 与 `state_lock` 契约断言按修复后翻转；其余保持 |
| Core 全量（`packages/core/tests`，`-n auto`） | **4066 passed, 2 failed, 18 skipped**，85 subtests passed | 134.45 s | `logs/stage6_core_pytest_final.txt` | 2 failed 为 HEAD 基线在 Windows 上同样复现的既有环境失败（§4） |
| 后端 + Desktop 全量（`packages/backend/tests` + `apps/desktop/backend/tests`，`-n auto`） | **987 passed, 4 failed, 10 skipped** | 51.92 s | `logs/stage6_backend_desktop_final.txt` | 4 failed 均为 Windows 创建符号链接权限 `WinError 1314`（§4） |
| 后端/Desktop 关键专项（execution_runner、worker_tasks、error_events、local_runtime、desktop_updates、local_workflows） | **147 passed, 1 skipped** | 41.01 s | `logs/stage6_cross_final.txt` | R-05/R-06 及任务生命周期回归 |
| `ruff check`（修改/新增范围） | All checks passed | — | 本次命令输出 | 无 lint 错误 |
| `ruff format --check` | 全部已格式化 | — | 本次命令输出 | 修改/新增文件均通过 |

> 说明：Core 全量测试包含 Stage 6 75 个新用例；Stage 5 测试套件单独运行 69 个全部通过。没有通过跳过/放宽断言来掩盖失败；新增/更新的测试预期均对应 Stage 6 明确修复的语义（见 `REGRESSION_AND_COMPATIBILITY_REPORT.md`）。

---

## 3. Stage 6 新增测试分布（`VERIFIED`）

| 文件 | 用例数 | 覆盖 |
| --- | ---: | --- |
| `packages/core/tests/stage6/test_r01_glossary_checkpoint.py` | 21 | 7 类失败、合法空/非空、非法结构/不可确认修复、术语持久化失败、检查点失败重试、续跑不跳过失败批次/不重复已完成批次、SDK 兼容 |
| `test_r02_r16_usage_ledger.py` | 20 | 单/双 coordinator、共享 tracker 顺序/并发、重复 flush、prepare 失败、确认丢失、模拟进程重启、初始化前旧调用排除、旧账本兼容、File/SQLite 一致、R-16 None/partial/异常 usage |
| `test_r03_concurrency.py` | 9 | `run_steps` 连续锁、旧写者冲突拒绝、冲突后重载成功、保存失败保持旧版本、翻译模型调用期间人工提交保护、不同章节独立保存 |
| `test_r05_export_lifecycle.py` | 6 | 失败清理私有目录/保留其他正式导出、成功发布、清理安全护栏、渲染中取消不发布并清理、claim 前取消、取消钩子 |
| `test_r06_runtime_concurrency.py` | 4 | 默认 8/上限 32/env/非法值、enqueue 10 个最大并发 3、准入关闭等待任务不进入适配器、重复 enqueue 去重 |
| `test_r11_storage_transactions.py` | 15 | 嵌套成功/内层失败/外层失败、delete+event 回滚、章节+清单回滚、BaseException 回滚+重试、File/SQLite 最终状态一致、`save_chapter_with_status` 专用协议边界 |
| **合计** | **75** | 全部通过 |

---

## 4. 既有测试失败/跳过说明（不得归因于本次修改）

### 4.1 Core 全量 2 个失败（`VERIFIED` 基线同样失败）

用 `git archive HEAD packages/core/wenyi_core` 在仓库外 `_wenyi_stage5_lab/baseline_head` 还原基线源码（仅复制生产 `_epub_native.pyd` 以导入），运行同一两个测试，结果同样失败（`2 failed`）：

1. `packages/core/tests/test_architecture_boundaries.py::test_public_names_resolve`
   - 失败：`AssertionError: Glossary`；`assert not (TRANS_NOVEL_DIR / "Glossary").exists()`。
   - 原因：Windows 文件系统大小写不敏感，仓库既有 `wenyi_core/glossary/` 目录被 `Path(.../"Glossary").exists()` 判为存在；公共名 `Glossary` 与目录 `glossary` 大小写不同但同路径。该测试/目录在本次未修改。
2. `packages/core/tests/test_engine_docs.py::test_waves_give_the_same_result_for_any_timing`
   - 失败：`PermissionError: [WinError 32] ... 'waves.wenyi'`（`Path("waves.wenyi").unlink()`）。
   - 原因：SDK 文档示例 `docs/sdk/manual/concurrency.md` 的 `waves.py` 使用 `project = engine.open("waves.wenyi", "story.txt")` 而未调用 `project.close()`；同进程 `runpy` 运行后 SQLite 文件在 Windows 上仍被持有，删除失败。这是既有文档示例/测试在 Windows 上的资源释放问题，与 Stage 6 修改无关（基线同样失败）。

### 4.2 后端/Desktop 全量 4 个失败（Windows 权限，环境原因）

- `apps/desktop/backend/tests/test_desktop_export.py::test_html_save_rejects_links_outside_export[False|True]`
- `apps/desktop/backend/tests/test_local_backend.py::test_retention_refuses_unsafe_paths[symlink|assets_symlink]`

均为 `OSError: [WinError 1314] 客户端没有所需的特权`（测试需要创建符号链接，当前 Windows 用户/进程无 `SeCreateSymbolicLinkPrivilege` 或开发者模式）；不是业务断言失败。其余 987 个后端/桌面测试通过。

### 4.3 跳过项（既有测试自身条件）

- Core 18 skipped、后端/桌面 10 skipped（及专项 1 skipped）为既有测试中平台/环境条件跳过（如需要真实服务/可选工具/Windows 不适用的用例）；未新增 skip/xfail，未将跳过计为通过。

---

## 5. 复跑命令（概要）

```powershell
$lab = '<lab>'; $repo = '<repo>'
$env:TEMP = "$lab\temporary"; $env:TMP = $env:TEMP
$env:PYTHONPATH = "$lab\src;$repo\packages\core;$repo\packages\core\tests;$repo\packages\cli;$repo\packages\backend;$repo\packages\backend\tests;$repo\apps\api;$repo\apps\desktop\backend;$repo\apps\desktop\backend\tests"
$env:WENYI_DESKTOP_VERSION = '1.11.0'; $env:PYTHONUTF8 = '1'; $env:PYTHONDONTWRITEBYTECODE = '1'
$env:TIKTOKEN_CACHE_DIR = '<installed-bundle>\sidecar\wenyi-engine\_internal\tiktoken_cache'
& "$lab\venv\Scripts\python.exe" -m pytest -q -o "pythonpath=" --import-mode=importlib `
  "$repo\packages\core\tests\stage6" --basetemp "$lab\temporary\pytest_stage6" -p no:cacheprovider
```

> `TEMP/TMP` 重定向仅用于本机不可写默认临时目录的环境；若 CI 的 TEMP 可写可省略。真实 Provider、真实 PG/Redis、真实导出/前端渲染不在 Stage 6 范围（`UNKNOWN`）。
