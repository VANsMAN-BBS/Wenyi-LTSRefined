# Stage 5 验证报告（VALIDATION_REPORT）

> 状态：Stage 5 最终验证记录（文档/测试/样例保护/工作区/Git 边界；未修改业务代码/既有测试/既有文档）
> 基线：`main` @ `f85d2229`（2026-12-25；验证时 HEAD `f85d2229c37d711279e8842bca492f32453d5e64`）
> 证据标记：`VERIFIED`（本次实际检查）/ `INFERRED` / `UNKNOWN` / `CONFLICTING`

---

## 1. 验证结论

**Stage 5 交付验证通过，最终状态 `PASS_WITH_REVIEW`。** 27 份新文档、69 个新测试、原始样例只读保护、隔离边界与 Git/工作区约束全部满足；未通过/未闭环的仅为环境阻塞的 PostgreSQL/Redis、发布构建、真实浏览器/冷磁盘、真实 Provider/解析/导出验证（详见 [BLOCKER_AND_RISK_REGISTER.md](BLOCKER_AND_RISK_REGISTER.md) 与 [STAGE5_EXECUTIVE_SUMMARY.md](STAGE5_EXECUTIVE_SUMMARY.md)）。

---

## 2. 文档交付与格式校验（`VERIFIED`）

- **数量**：`maintenance/` 下 Markdown 共 **105** 份 = 既有 **78** + Stage 5 新增 **27**（`stage5_present=27/27`）。Stage 5 新文档清单见 [DOCUMENTATION_INDEX.md](DOCUMENTATION_INDEX.md)。
- **既有文档未修改**：78 份既有文档最新 mtime 为 `2026-12-25 16:08`（Stage 4 收尾），Stage 5 新增/修改均发生在约 19:00 之后；`git diff --stat` 为空、无 tracked 文件变更。Stage 2–4 文档内容未改。
- **校验脚本与结果**：`_wenyi_stage5_lab/tools/validate_stage5_docs.py` → `_wenyi_stage5_lab/logs/stage5_docs_validation.json`：
  - `total_markdown=105`、`stage5_present=27`、`issues=[]`、`ok=true`；
  - 27 份 Stage 5 文档均 UTF-8 无 BOM、首行 H1、含 `> 状态：` / `> 基线：` / `> 证据标记：` 三行头；代码围栏成对；
  - 所有 Stage 5 文档中的相对 Markdown 链接/锚点路径目标均存在（包括跨文档相对路径与源码行号链接；修复了 `DATABASE_QUERY_AND_LOCK_PROFILE.md` 指向 `TRANSLATION_RESUME_PERFORMANCE.md` 的相对路径一处）；
  - 无真实书名/私有样例名（P1/P2/P3 别名制）、无密钥/token 字面量模式、无本机盘符绝对路径字面量（仓库/用户目录绝对路径均以占位或相对名称表述；lab 路径仅以 `_wenyi_stage5_lab/...` 相对提及或 `<lab>` 占位）；
  - `maintenance/` 下没有非 `.md` 文件（无大样本、DB、日志、JSON、图片或构建产物被带入仓库）。
- **证据口径**：27 份新文档均区分 `VERIFIED / INFERRED / UNKNOWN / CONFLICTING`；建议/验收/目标均标 `PROPOSED`；性能数字均注明单机热缓存进程内条件、n=10 分位口径与“非 SLA”；quick_check-bypass 明确标为测试进程 monkeypatch 归因模拟，不是产品修复收益。

---

## 3. 测试验证（`VERIFIED`）

- **新增测试套件**：`packages/core/tests/stage5/`，10 个 `.py` 文件（5 个辅助模块 + 4 个测试文件 + `__init__.py`），共 **69 个用例**。
- **最终复跑命令/环境**：lab venv（`_wenyi_stage5_lab/venv/Scripts/python.exe`）、`PYTHONPATH` 指向 `_wenyi_stage5_lab/src` + 仓库各包、`WENYI_DESKTOP_VERSION=1.11.0`、`PYTHONUTF8=1`、`PYTHONDONTWRITEBYTECODE=1`、`TIKTOKEN_CACHE_DIR` 指向已安装生产包内本地缓存；pytest 参数 `-q -o "pythonpath=" --import-mode=importlib packages/core/tests/stage5 --basetemp <lab>/temporary/pytest_stage5_final -p no:cacheprovider`。
- **结果**：`69 passed, 1 warning in 6.63s`，退出码 0；warning 为第三方 anyio 对 pytest 10 的 `PytestRemovedIn10Warning`，与本套件无关。日志：`_wenyi_stage5_lab/logs/stage5_infra_pytest_final.txt`。无 skip/xfail；全部使用合成/临时目录，无网络/真实 LLM/PG/Redis。
- **静态检查**：`ruff check packages/core/tests/stage5` → `All checks passed!`（退出码 0）；`ruff format --check packages/core/tests/stage5` → `10 files already formatted`（退出码 0）。
- **覆盖分布**：`test_stage5_infrastructure.py` 49、`test_stage5_storage_contract.py` 3、`test_stage5_backup_restore.py` 5、`test_stage5_reliability_baseline.py` 12；其中 storage contract 的 PG hook 只返回 `status=not_run, claimed=false`，不伪造 PG 通过。
- **未运行**：既有全量 Python 测试、前端 typecheck/build/Playwright E2E、集成 PG/Redis 测试、真实 Provider/导出测试；未修改业务代码所以未重跑既有全量套件，任何后续修复必须按其风险补跑（见 [TEST_COVERAGE_AND_GAPS.md](TEST_COVERAGE_AND_GAPS.md) §3）。

---

## 4. 原始样例、pristine 与数据保护（`VERIFIED`）

- **原始样例只读**：最终复核只针对 Wenyi 三个项目（过滤 `sanple` 后的 27 文件清单 `inventory/original_manifest_wenyi27.json`）：**27/27 文件 SHA-256 与初始清单一致、247,026,194 字节、无缺失/大小/哈希不匹配**；`integrity/final_verification.json`、`integrity/original_samples_verification.json`。`sanple/` 为与 Wenyi 无关的安装包/压缩包目录，已排除在 Wenyi 分析之外，未执行其中任何内容。
- **pristine 副本**：`samples/pristine/P1/P2/P3` 各 9/9 文件（合计 27/27、247,026,194 字节）与初始清单一致；实验前后 DB 哈希未变（备份专项 `originals_reverify.json` + `final_verification.json`）。
- **写入隔离**：所有真实项目实验均使用 lab 副本/导入工作区（`_wenyi_stage5_lab/benchmarks/workspace*`、`backup-restore/copies`、`fault-injection/...` 等）；原始 `sample` 从未启动 Wenyi、未迁移、未 VACUUM、未重建索引；未复制私有正文/标题/密钥到官方文档或日志。
- **真实数据规模与隐私**：官方文档只出现 P1/P2/P3 别名、表计数/字节数/耗时/哈希前缀；完整性工具与 lab 证据不含正文文本。

---

## 5. 性能/故障/备份证据可追溯性（`VERIFIED`）

- **性能 JSON 与脚本**：`_wenyi_stage5_lab/benchmarks/` 包含 `sqlite_open_bench.{py,json}`、`api_decompose.{py,json}`、`endpoint_benchmark_n10.json`、`scenario_benchmark_n10_P1_P2_P3{,_noquickcheck}.json`、`concurrency_bench{,_noquickcheck}.json`、`resume_api_bench_n3.json`、`resume_prep_bench_n1/n3.json`、`cold_probe.py` + `logs/cold_probe_P2.txt`、`sql_query_profile.json`、`sqlite_write_bench.json` 等；所有脚本/结果均在仓库外。
- **备份/恢复**：`backup-restore/results.json`（A1–A5 + O1/O2，9/9 组 `ok=true`，生成于 2026-12-25T11:18:24+00:00，总耗时 48.87 s）与 `originals_reverify.json`；脚本 `run_backup_restore.py`、`verify_originals.py` 保留在 lab。
- **故障注入/契约/完整性**：`fault-injection/repro_r01_r02.json`、`repro_r03_lockgap.json`、`repro_r05_export.json`、`repro_r06_runtime.json`；`contract/storage_contract_report.json`（File/SQLite 各 10/10，PG `not_run`）；`integrity/{original_samples_verification,real_sample_readonly_facts,final_verification}.json`；合成数据 `synthetic/summary.json` 与 6 份报告。
- **打包/依赖**：`packaging/{bundle_baseline,dependency_inventory,venv_footprint,import_baseline,sidecar_archive,sidecar_startup,build_environment,static_import_scan}.json` 与对应脚本、`importtime/` 日志；全部只读测量，无构建产物入仓。
- **文档中引用的数字**均能在上述 JSON/日志或源码行找到对应；局部 cProfile 累计时间已注明相互重叠、不能相加；未用估算冒充实测（明确的 `INFERRED`/“目标，待实测”均标注）。

---

## 6. Git、工作区与面板边界（`VERIFIED`）

- **分支/提交**：`main` @ `f85d2229c37d711279e8842bca492f32453d5e64`；`origin`/`upstream` 远端 URL 与 push 配置未变（`upstream` 仍为 `no_push`）。
- **工作区**：`git status --short` 仅 `?? maintenance/` 与 `?? packages/core/tests/stage5/`；`git diff --stat` 为空（无 tracked 修改）；`git diff --check` 退出码 0。
- **未跟踪文件**：加入本报告后 `git status --porcelain=v1 -uall` 共 **115** 项 = `maintenance/` 下 **105** 份 `.md` + `packages/core/tests/stage5/` 下 **10** 个 `.py`；无其他文件、无构建产物/大样本/日志/DB 入仓；未 `git add`/commit/push/pull/merge/rebase/reset/clean，未改远端、未做 Fork Network 操作。
- **OpenCode/Rune 面板验证**：本地 OpenCode CLI 的 VCS API（`api GET /api/vcs`，以仓库目录作为 `location[directory]` 参数）返回 `provider=git`、`branch.current=main`、`branch.default=main`；`rune.open_diff(mode="uncommitted", path="maintenance/reports/stage5/STAGE5_EXECUTIVE_SUMMARY.md", view="unified")` 调用成功接受该路径。未将面板 UI 截图作为本轮必需证据；文件系统/Git 状态已验证变更文件均为未跟踪新增。

---

## 7. 限制、未验证与复核事项

| 项目 | 状态 | 说明 |
| --- | --- | --- |
| PostgreSQL / Redis 实测 | `UNKNOWN / BLOCKED` | B-S5-01/02；未启动 Docker、未安装服务；`postgres_contract_hook` 不伪造 |
| 发布构建与前端构建 | `UNKNOWN / BLOCKED` | B-S5-03；缺工具链、无产物；未运行 typecheck/build/E2E |
| 真实浏览器/WebView/冷磁盘/真实网络 | `UNKNOWN` | B-S5-04；未测 |
| 真实 Provider/MinerU/BabelDOC/真实导出 | `UNKNOWN / 禁止调用` | B-S5-05；Fake/模拟/静态替代，不代表真实集成通过 |
| 既有全量测试/前端 E2E | 未在 Stage 5 重跑 | 仅新增 Stage 5 套件 69 通过；未改业务代码 |
| 大章节/高并发写/掉电/Windows 锁定/桌面更新恢复 | `UNKNOWN` | 仅小章节写入、合成并发、单页损坏、本地备份验证 |
| 性能数字外推 | 非 SLA | 单机热缓存进程内；修复收益需实现后按同 harness + 真实浏览器复测 |
| VCS API 返回波动 | 已恢复 | 首次调用返回 `branch={}`，重试返回 `provider=git`/`branch.current=main`；以重试结果与 Git CLI 验证为准，不影响变更判定 |

---

## 8. 事实 / 推断 / 未知

- **事实（`VERIFIED`）**：§2–§6 的全部检查结果与计数（105 文档、27 新文档、validator `ok=true`、69 tests passed 6.63 s、ruff 通过、原始/pristine 27/27 哈希一致、Git 仅未跟踪 `maintenance/` 与 `packages/core/tests/stage5/`、VCS/`open_diff` 调用成功）。
- **推断（`INFERRED`）**：文档链接与结构校验覆盖 Markdown 相对链接目标存在性，但不渲染 Mermaid/HTML 样式；未运行 markdown linter 的语义规则或文档站构建（非本阶段要求）。
- **未知（`UNKNOWN`）**：§7 所列环境阻塞与未测项；真实浏览器/前端/真实外部服务/构建产物中的实际表现。
