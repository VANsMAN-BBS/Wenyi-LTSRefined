# Stage 6 验证报告（STAGE6_VALIDATION_REPORT）

> 状态：Stage 6 最终验证记录（文档/链接/测试/Ruff/原始样例与 pristine/维护文档完整性/Git 边界；验证对象为 Stage 6 授权修复，未调用真实 Provider/MinerU/BabelDOC/PG/Redis）
> 基线：`main` @ `f85d2229`（2026-12-25；验证时 HEAD `f85d2229c37d711279e8842bca492f32453d5e64`）
> 证据标记：`VERIFIED`（本次实际检查） / `INFERRED` / `UNKNOWN` / `CONFLICTING`

---

## 1. 验证结论

**Stage 6 交付验证通过，最终状态 `PASS_WITH_REVIEW`。** 授权范围内的 7 项修复（R-01、R-02、R-16、R-03、R-11、R-05、R-06）均已实现并由新增 75 个确定性测试覆盖；Stage 5 69 个测试与既有 Core/后端/桌面测试回归通过（剩余失败均为已定位的既有 Windows 环境问题，其中 Core 2 项已用 HEAD 基线源码复现同样失败）。13 份新维护文档（12 份 Stage 6 报告 + 1 份长期契约）格式/链接校验通过；Stage 2–5 的 105 份 `maintenance/` 文档与 10 个 Stage 5 测试文件保留；原始样例 27/27 哈希未变；未执行任何 Git 写操作。

保留 `REVIEW` 的原因见 [STAGE6_EXECUTIVE_SUMMARY.md](STAGE6_EXECUTIVE_SUMMARY.md) 与 [REMAINING_RISK_REGISTER.md](REMAINING_RISK_REGISTER.md)（直接存储写入边界、专用 journal 排除项、未 flush 崩溃窗口、真实外部/资源压测未测、PG/Redis/构建阻塞等）。

---

## 2. 文档交付与格式校验（`VERIFIED`）

- **数量**：`maintenance/` 下 Markdown 共 **118** 份 = 既有 **105** 份（Stage 2–5）+ Stage 6 新增 **13** 份（`maintenance/reports/stage6/` 12 份 + `maintenance/knowledge/data-model/RELIABILITY_STATE_CONTRACTS.md` 1 份）。
- **既有文档未修改**：105 份既有文档的最新 mtime 为 `2026-12-25T19:39:46`（Stage 5 收尾），全部 Stage 6 新文档创建/修改发生在 20:59 之后；Stage 5 的 8 份最终报告（含 `VALIDATION_REPORT.md`、`DOCUMENTATION_INDEX.md`）未改写。Stage 5 文档保留其历史时点结论（修复前复现/差异），当前语义以 Stage 6 文档与长期契约为准。
- **校验脚本与结果**：`_wenyi_stage5_lab/tools/validate_stage6_docs.py` → `_wenyi_stage5_lab/logs/stage6_docs_validation.json`：
  - `total_markdown=118`、`legacy_markdown=105`、`stage6_present=12`、`knowledge_new_present=1`、`issues=[]`、`ok=true`；
  - 13 份新文档均 UTF-8 无 BOM、首行 H1、含 `> 状态：` / `> 基线：` / `> 证据标记：` 三行头；代码围栏成对；
  - 所有 Stage 6 新文档中的相对 Markdown 链接目标存在（含跨目录链接 `../../audit/...`、`../../../docs/...` 与长期契约链接）；
  - 无真实书名/私有样例名（P1/P2/P3 别名制）、无密钥/token 字面量模式、无本机盘符绝对路径字面量（lab/仓库/安装路径均以 `<lab>`、`<repo>`、`<installed-bundle>` 占位或相对名称表述）；
  - `maintenance/` 下无非 `.md` 文件（`maintenance_non_md=0`）；Stage 6 测试文件未包含私有样例名/密钥字面量。
- **证据口径**：所有 Stage 6 文档区分 `VERIFIED / INFERRED / UNKNOWN / CONFLICTING`；未实施/建议/验收均标 `PROPOSED` / `DEFERRED` / `BLOCKED`；未用估算冒充实测。

---

## 3. 测试与静态检查（`VERIFIED`）

| 检查 | 命令/范围 | 结果 | 日志（lab） |
| --- | --- | --- | --- |
| Stage 6 新增（格式化后复跑） | `pytest ... packages/core/tests/stage6` | **75 passed**（4.29 s；6 个测试文件 + `__init__.py`） | `logs/stage6_pytest_postformat.txt` |
| Stage 6 新增（首次最终） | 同上 | **75 passed**（4.54 s） | `logs/stage6_pytest_final.txt` |
| Stage 5 套件 | `pytest ... packages/core/tests/stage5` | **69 passed**（6.68 s；10 个文件均保留） | `logs/stage5_after_stage6_pytest.txt` |
| Core 全量（含 Stage 6） | `pytest -n auto packages/core/tests` | **4066 passed, 2 failed, 18 skipped**，85 subtests passed（134.45 s） | `logs/stage6_core_pytest_final.txt` |
| 后端 + Desktop 全量 | `pytest -n auto packages/backend/tests apps/desktop/backend/tests` | **987 passed, 4 failed, 10 skipped**（51.92 s） | `logs/stage6_backend_desktop_final.txt` |
| 后端/Desktop 关键专项 | execution_runner、worker_tasks、error_events、local_runtime、desktop_updates、local_workflows | **147 passed, 1 skipped**（41.01 s） | `logs/stage6_cross_final.txt` |
| Ruff check | 修改/新增生产代码、Stage 5/6 测试、更新的既有测试 | **All checks passed!** | 本次命令输出 |
| Ruff format --check | 同上范围（359 files） | **359 files already formatted** | 本次命令输出 |

**说明**：

- 测试使用 lab venv（Python 3.12.10）与 `_wenyi_stage5_lab/src` overlay；`PYTHONPATH` 依次包含 overlay、仓库各包及 tests 目录；`-o "pythonpath=" --import-mode=importlib`；`TEMP/TMP` 指向 lab 可写临时目录（本机默认 TEMP 不可写，SQLite 大事务 spill 会报 `SQLITE_CANTOPEN`，属环境问题）；`TIKTOKEN_CACHE_DIR` 指向已安装生产包内离线缓存；`WENYI_DESKTOP_VERSION=1.11.0`、`PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`。
- Core 全量/后端+桌面全量/Stage 5 套件/关键专项运行于 `optimistic.py` 最终修复之后、Ruff 仅格式化之前；格式化后已复跑 Stage 6 全部 75 用例（4.29 s 通过），Ruff 检查亦在格式化后重跑。格式化不改变语义，但全量日志对应的精确提交前状态以此说明为准。
- **Core 2 failed（既有 Windows 环境问题，已用 HEAD 基线复现）**：
  1. `test_architecture_boundaries.py::test_public_names_resolve`：Windows 大小写不敏感文件系统上 `wenyi_core/Glossary` 被判定与既有 `wenyi_core/glossary/` 同路径存在。
  2. `test_engine_docs.py::test_waves_give_the_same_result_for_any_timing`：SDK 文档示例 `waves.py` 未 `close()` Project，Windows 下 `waves.wenyi` 仍被持有导致 `Path.unlink()` `PermissionError [WinError 32]`。
  用 `git archive HEAD packages/core/wenyi_core` 还原基线源码（仅复制生产 `_epub_native.pyd` 以导入）单独运行上述两项，**同样 2 failed**；与 Stage 6 修改无关，未修改这两个既有测试/示例。
- **后端/Desktop 4 failed（Windows 符号链接权限环境）**：`test_desktop_export.py::test_html_save_rejects_links_outside_export[False|True]`、`test_local_backend.py::test_retention_refuses_unsafe_paths[symlink|assets_symlink]`，失败于测试创建符号链接 `OSError: [WinError 1314] 客户端没有所需的特权`，非业务断言失败；其余 987 passed。
- **既有测试语义翻转**：仅按 Stage 5“修复后翻转断言”约定更新 Stage 5 的 R-01/R-02/R-16/`state_lock` 契约断言，并更新 4 个既有 Core 测试对应行为（`TestMissingUsage`、`test_llm_json_modes` unknown call 计数、非法 glossary terms、`run_steps` 单次锁）。未删除/跳过测试，未放宽断言掩盖回归；`test_local_workflows.py::test_parallel_translation_isolates_pause_failure_resume_and_usage` 曾发现 CAS 外层事务回滚已提交 checkpoint 的真实回归，已通过修复 `optimistic.py` 解决并复跑通过。详见 [REGRESSION_AND_COMPATIBILITY_REPORT.md](REGRESSION_AND_COMPATIBILITY_REPORT.md)。
- **未运行**：真实 Provider/MinerU/BabelDOC/真实导出/真实浏览器、PostgreSQL/Redis 集成、前端 typecheck/build/E2E、构建产物；这些为范围外/环境阻塞（`UNKNOWN`/`BLOCKED`）。

---

## 4. 原始样例、pristine 与数据保护（`VERIFIED`）

- **原始样例只读**：`_wenyi_stage5_lab/backup-restore/verify_originals.py` 复核 Wenyi 三个项目（P1/P2/P3，`sanple/` 排除且未打开）：**27/27 文件 SHA-256 与初始清单一致、247,026,194 字节、无缺失/大小/哈希不匹配、无 unexpected**；输出 `_wenyi_stage5_lab/backup-restore/originals_reverify.json`（`all_ok=true`）。原始 `sample` 在 Stage 6 未被启动 Wenyi、未迁移、未写入。
- **pristine 副本**：lab 的 `samples/pristine/P1/P2/P3` 复核 **27/27 文件哈希一致、无缺失/不匹配**。验证过程中发现 lab 副本存在 Stage 5 实验（19:26:35）遗留的 SQLite 瞬时 sidecar（`state.sqlite3-wal`/`-shm`，0/32768 字节，不在初始清单内）；按原始 manifest 哈希确认副本数据未变后，用 `inventory/copy_pristine.py` 从原始样例只读重建 lab pristine 副本（9/9/项目，共 27 文件）并重新运行 `verify_originals.py`：`all_ok=true`、`unexpected=[]`。原始样例未被修改。
- **写入隔离**：所有测试与故障验证使用 lab `temporary/` 下 `tmp_path` 或 lab 工作区；未复制私有正文/标题/密钥到仓库文档或日志；Stage 6 文档只使用 P1/P2/P3 别名与合成数据描述。

---

## 5. Git、工作区与面板边界（`VERIFIED`）

- **分支/提交**：`main` @ `f85d2229c37d711279e8842bca492f32453d5e64`；未 `git add`/commit/push/pull/merge/rebase/reset/clean，未修改远端或 Git 配置。
- **暂存区**：`git diff --cached --name-only` 为空（无 staged 变更）。
- **tracked 修改**：20 个文件（未暂存）= 14 个生产代码（`packages/core/wenyi_core/` 下 11 个修改 + `packages/backend/wenyi_backend/execution/{exporting,bindings}.py` 2 个 + `apps/desktop/backend/wenyi_desktop/local_runtime.py` 1 个）+ 2 个开发文档（`docs/development/desktop.md`、`docs/zh/development/desktop.md`）+ 4 个既有 Core 测试更新；准确清单见 §5.1。
- **未跟踪**：`maintenance/`（118 份 `.md`）、`packages/core/tests/stage5/`（10 个 `.py`）、`packages/core/tests/stage6/`（7 个 `.py`）、`packages/core/wenyi_core/storage/optimistic.py`（1 个新生产模块）；`git status --porcelain=v1 -uall` 无其他意外文件（无构建产物/大样本/日志/DB/图片入仓）。
- **空白检查**：`git diff --check` 退出码 0（仅 LF/CRLF 提示，无空白错误）。
- **OpenCode/Rune 面板**：`rune.open_diff(mode="uncommitted", path="maintenance/reports/stage6/STAGE6_EXECUTIVE_SUMMARY.md", view="unified")` 调用成功（面板接受该路径；Git CLI 为最终事实依据）。

### 5.1 工作区变更清单（`VERIFIED`）

**tracked 修改（20）**

- 生产代码（14 修改）：`packages/core/wenyi_core/errors.py`、`llm/base.py`、`llm/usage.py`、`pipeline/run/runtime_usage.py`、`steps/agents/glossary_extractor.py`、`steps/terms.py`、`pipeline/orchestrator.py`、`pipeline/translate/translation.py`、`pipeline/autofix/autofix_publish.py`、`storage/run_store.py`、`storage/workspace.py`；`packages/backend/wenyi_backend/execution/exporting.py`、`bindings.py`；`apps/desktop/backend/wenyi_desktop/local_runtime.py`（计 14 修改生产文件）。
- 既有测试更新（4 修改）：`packages/core/tests/test_usage.py`、`test_llm_json_modes.py`、`test_glossary_agents.py`、`test_orchestrator_contract.py`。
- 文档（2 修改）：`docs/development/desktop.md`、`docs/zh/development/desktop.md`。
- 注：Stage 5 的 3 个测试/辅助文件翻转位于未跟踪的 `packages/core/tests/stage5/`（`test_stage5_reliability_baseline.py`、`storage_contract.py`、`test_stage5_storage_contract.py`），不计入 tracked 修改。

**未跟踪（按目录）**

- `maintenance/`：118 份 `.md`（105 既有 + 12 Stage 6 报告 + 1 长期契约）。
- `packages/core/tests/stage5/`：10 个 `.py`（保留；3 个按约定翻转）。
- `packages/core/tests/stage6/`：`__init__.py` + 6 个测试 `.py`（75 用例）。
- `packages/core/wenyi_core/storage/optimistic.py`：新增乐观章节写 guard。

---

## 6. 限制、未验证与复核事项

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| PostgreSQL / Redis 实测 | `UNKNOWN / BLOCKED` | 未启动 Docker/本地服务；PG `state_lock` 事务/锁重入/孤儿恢复未测 |
| 真实 Provider / MinerU / BabelDOC / 真实导出 | `UNKNOWN / 禁止调用` | 未使用真实 key/付费调用；Fake/可控阻塞不代表真实集成 |
| 真实多项目 Desktop 资源压测、跨进程协调 | `UNKNOWN` | 仅确定性 asyncio 并发上限测试；无跨进程协调实现 |
| 真实操作系统硬杀/掉电、File 目录 fsync | `UNKNOWN` | 仅异常/新进程对象模拟；File undo 为进程内存 |
| 前端 typecheck/build/E2E、构建产物 | `UNKNOWN / BLOCKED` | 缺工具链/未运行 |
| 本机默认 TEMP 不可写 | 已规避（环境事实） | 测试固定 TEMP/TMP 到 lab 可写目录；正常部署应确保 TEMP 可写 |
| 既有 Windows 测试失败（Core 2 + 后端/桌面 4） | 已定位、非 Stage 6 回归 | Core 2 项已在 HEAD 基线复现；后端/桌面 4 项为 symlink 权限 |
| 全量测试日志与最终格式化的时序 | 已说明 | 全量在 `optimistic.py` 最终修复后、Ruff 格式化前运行；格式化后复跑 Stage 6 75 通过 |
| 面板 UI 截图/文档站渲染 | `UNKNOWN` | 仅调用 `open_diff` 接受路径；链接校验不渲染 Markdown/HTML |

---

## 7. 事实 / 推断 / 未知

- **事实（`VERIFIED`）**：§2–§5 全部计数与检查（118 文档、13 新文档、validator `ok=true`、Stage 6 75 passed 4.29 s/4.54 s、Stage 5 69 passed、Core 4066 passed/2 failed/18 skipped、后端+桌面 987 passed/4 failed/10 skipped、关键专项 147 passed/1 skipped、Ruff check/format 通过、原始/pristine 27/27 哈希一致 `all_ok=true`、Git 无 staged/无意外文件、`git diff --check` 退出码 0、`open_diff` 调用成功）。
- **推断（`INFERRED`）**：链接校验覆盖相对 Markdown 目标存在性，不渲染 Mermaid/HTML；格式化后 Stage 6 复跑通过 + Ruff 通过推断全量行为不变（全量未在格式化后再跑一遍）；R-01 章节级抽取失败由同一 `extract_and_store` 路径保证但未单列用例。
- **未知（`UNKNOWN`）**：§6 所列真实外部服务/资源压力/硬崩溃/构建/前端项；真实 Provider usage 缺失频率与计费影响；`source_snapshots` 长期体积上限；直接存储写者绕过 guard 的并发覆盖概率。
