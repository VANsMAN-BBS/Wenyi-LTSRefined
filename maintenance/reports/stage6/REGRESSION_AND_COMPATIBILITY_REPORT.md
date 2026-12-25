# Stage 6 回归与兼容性报告（REGRESSION_AND_COMPATIBILITY_REPORT）

> 状态：Stage 6 回归与兼容性记录（生产代码行为变化仅限已授权可靠性修复；无 DB schema/迁移、公开 API 形状、Prompt、缓存指纹、依赖/打包配置变化）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测/源码） / `INFERRED` / `UNKNOWN` / `CONFLICTING`

---

## 1. 测试结果差异（修复前基线 → 修复后）

| 套件 | 修复前（基线/Stage 5） | 修复后（Stage 6） | 说明 |
| --- | --- | --- | --- |
| Stage 6 新增 | 无 | **75 passed**（4.54 s） | 6 个测试文件 |
| Stage 5 套件 | 69 passed（Stage 5 时，旧行为基线特征化） | **69 passed**（6.68 s，翻转断言后） | R-01/R-02/R-16 断言翻转为修复后语义；`state_lock` 契约差异翻转；数量不变 |
| Core 全量 | 基线 HEAD 上同样有 2 个 Windows 环境失败（已用 `git archive HEAD` 还原验证） | **4066 passed, 2 failed, 18 skipped**（134.45 s） | 2 failed 为既有环境问题：大小写不敏感路径 `Glossary`、`waves.wenyi` 未关闭连接导致 Windows unlink PermissionError |
| 后端 + Desktop 全量 | 未在 Stage 6 前完整重跑；Stage 6 首次运行暴露 1 个真实回归（`test_parallel_translation...` 失败于 CAS 外层事务回滚已提交 checkpoint） | **987 passed, 4 failed, 10 skipped**（51.92 s） | 真实回归已修复（`save_chapter_if_unchanged` 对保存后异常保留已提交镜像）；4 failed 为既有 Windows 符号链接权限 `WinError 1314` |
| 后端/Desktop 关键专项 | — | **147 passed, 1 skipped**（41.01 s） | execution_runner、worker_tasks、error_events、local_runtime、desktop_updates、local_workflows |
| Ruff | — | `All checks passed`；`format --check` 全部已格式化 | 修改/新增范围 |

> 完整命令、日志路径和既有失败根因见 [TEST_RESULTS.md](TEST_RESULTS.md)。测试环境需将 `TEMP/TMP` 指向可写临时目录（本机默认 TEMP 不可写导致 SQLite 临时文件 `SQLITE_CANTOPEN`，为环境问题）。

---

## 2. 既有测试的修改（仅语义翻转，未删除/跳过）

| 文件 | 修改内容 | 理由 |
| --- | --- | --- |
| `packages/core/tests/stage5/test_stage5_reliability_baseline.py` | R-01 失败场景改为断言抛异常/无检查点；R-02 共享 tracker 改为断言 calls=2/tokens=20、重复 flush 仍 2；R-16 改为断言 calls=2、`usage_unknown_calls=1` | Stage 5 文档明确标注“基线特征化 / 修复后翻转断言”；Stage 6 修复了这些缺陷，旧断言不再成立。未删除测试，覆盖更严格 |
| `packages/core/tests/stage5/storage_contract.py` | `state_lock_nested_rollback` 由 `documented_difference` 改为 `same`，File/SQLite 均断言内层/外层回滚；verdict `transactional_rollback`；移除对应 `EXPECTED_DIFFERENCES` 项 | File `state_lock` 已实现通用回滚（R-11）；原“差异”不再是差异；`formal_artifact_write`/`readonly_snapshot` 差异仍保留 |
| `packages/core/tests/stage5/test_stage5_storage_contract.py` | 预期差异列表移除 `state_lock_nested_rollback`；verdict 断言更新 | 与上同步 |
| `packages/core/tests/test_usage.py` | `TestMissingUsage` 改为断言 calls=1、`usage_unknown_calls=1`、tokens=0、分组槽存在 | R-16 语义从“忽略 None”改为“计调用但不虚构 token” |
| `packages/core/tests/test_llm_json_modes.py` | plain text `complete`（usage=None）场景 calls 期望 2→3，新增 `usage_unknown_calls=1`；tokens 仍 10 | R-16 记录无 usage 的真实调用 |
| `packages/core/tests/test_glossary_agents.py` | `terms` 非数组由“warning+[]”改为断言 `GlossaryExtractionError` | R-01 结构非法显式失败 |
| `packages/core/tests/test_orchestrator_contract.py` | `run_steps` translate+assemble/review 的锁事件期望从两次 enter/exit 改为一次 | R-03 连续书锁消除间隙 |

> Stage 5 的 10 个测试文件均保留，其中 3 个（baseline/storage_contract/test_storage_contract）按上述约定翻转；Stage 5 的 105 份文档未修改。未修改任何既有测试来掩盖新回归；唯一新发现的真实回归（CAS 外层事务回滚已提交 checkpoint）通过修复生产代码解决，并由既有 `test_local_workflows.py` 与新增 Stage 6 测试共同验证。

---

## 3. 兼容性影响

### 3.1 持久化/数据格式

| 项 | 变更 | 兼容性/回滚 |
| --- | --- | --- |
| SQLite 数据库 schema | **无变更**（无新表/列/索引/迁移；`user_version` 仍 3） | 可直接用旧版本打开；本阶段未运行任何迁移 |
| `usage.json` / `reviews/*/usage.json` / `usage-pending.json` | `schema_version` 仍 3；新增可选顶层 `source_snapshots`（仅非空写出）；槽位新增 `usage_unknown_calls`、`usage_partial_calls`（缺省按 0） | 旧账本可读（缺字段=0、无快照）；新账本被旧版本读取时未知字段可能被忽略并在旧版本再次写入时丢弃（旧版本仍保留既有 calls/tokens；回滚旧版本会失去新水位线/未知计数，不损坏既有数据）。`usage-pending.json` 的 entries value 同样为兼容结构；SQLite/File 的 `validate_usage` 校验快照 |
| `UsageSample` / `llm_usage` 事件 | 末尾新增默认字段 `partial: bool=False`；`asdict(sample)` 事件会多出 `partial` | 旧读取方按默认/忽略额外字段；JSON 事件兼容；旧日志无该字段 |
| 章节/清单/其他 artifacts | 格式未变 | 旧数据直接可用；`chapter_digest` 仅内存计算，不持久化新字段 |
| 导出 | 无 schema/状态枚举变化；取消/失败仍记录 `error` 状态，错误文本 `"Export cancelled"` | 旧 API/导出记录兼容；已发布文件不删除 |

### 3.2 公开 API / 内部接口

- **HTTP API/共享 DTO**：未改路径、请求/响应字段、状态码或错误码；手工编辑仍 409 `project_busy`。
- **`Storage` Protocol**：未改方法签名；新增 `optimistic.save_chapter_if_unchanged` 为附加辅助函数；`RunStore.transactional_state` 为内部属性；`FileStorage`/`SqliteStorage` 现有方法语义按上表/专项文档。
- **`ExportDependencies`**：新增可选字段 `private_dir: Callable[[ExportRequest], str | None] | None = None`（默认 `None`），既有构造调用兼容；`execute(request, deps, cancel_event=None)` 新增可选参数；`run` 签名不变；新增 `ExportCancelled`/`cancellation_requested`/`raise_if_cancelled`。
- **`LocalRuntime`**：`__init__` 新增可选 `max_workflows: int | None = None`；新增环境变量 `WENYI_DESKTOP_MAX_WORKFLOWS`（默认 8，范围 1–32；非法值 fail fast）；现有 `enqueue`/导出/关闭调用兼容。
- **异常**：新增 `GlossaryExtractionError`（`WenyiError`）、`ChapterWriteConflict`（`WenyiError`）、`ExportCancelled`（`Exception`，`code="export_cancelled"`）；保留既有异常类型与错误分类；`runner.error_code` 自动保留其 `.code`。`OSError` 仍映射 `pipeline_failed`（未改既有契约）。
- **`UsageCoordinator`/`UsageTracker`/`LLMClient`**：`UsageTracker` 新增 `identity` 属性；`LLMClient` 新增 `usage_snapshot()`；`UsageCoordinator` 构造/`flush` 签名不变；`usage_summary`/`validate_usage`/`usage_delta`/`merge_usage_summaries` 返回结构为向后兼容的附加字段；`schema_version` 不变。

### 3.3 Prompt / 缓存指纹 / 依赖 / 打包

- **Prompt**：未修改任何模板/指令；`glossary.extract` 操作 ID、路由、`json_mode=True` 请求与既有缓存身份保持一致；`GlossaryExtractor` 仍使用同一渲染模板与 `operation="glossary.extract"`。
- **缓存指纹**：未改语言策略/路由指纹/版本常量/请求参数；`UsageSample` 字段仅影响 usage 事件/账本。
- **依赖/打包**：未修改 `pyproject.toml`、`uv.lock`、`package.json`、`pnpm-lock.yaml`、Cargo 清单/锁、构建脚本；未新增依赖；无打包配置变化。
- **文档**：`docs/development/desktop.md` 与 `docs/zh/development/desktop.md` 的并发章节同步上限行为；其他用户/开发文档未改。

### 3.4 回滚方案（`PROPOSED`）

- 代码回滚：按 Stage 6 变更文件清单回退即可；无 DB schema 迁移/数据格式硬升级，旧版本可读取新状态（新账本未知字段可能被旧版本忽略/丢弃，见 §3.1；如担心水位线丢失，回滚前备份 `usage.json`/`reviews/*/usage.json`）。
- 无需回滚脚本/迁移脚本；若后续需要控制 `source_snapshots` 体积或把水位线改为紧凑格式，需单独设计（`PROPOSED`，本阶段未做）。

---

## 4. 回归检查清单（`VERIFIED`）

- 受影响 Core 测试、Stage 5/6 套件、Core 全量、后端/Desktop 全量与关键专项均已运行；失败均为已定位的既有 Windows 环境问题（见 `TEST_RESULTS.md` §4）。
- 既有测试失败不归因于本次修改，且已用 HEAD 基线还原验证 2 个 Core 失败在基线同样存在；后端 4 个 symlink 失败为 Windows 权限环境问题（失败发生在测试创建符号链接，不在业务断言）。
- 新增测试未被跳过/未放宽断言；所有故障场景确定性 Fake/可控阻塞，无真实网络/付费调用。
- Ruff check/format 通过；`git diff --check` 通过；无意外文件修改（见 `VALIDATION_REPORT.md`）。
- 三个真实样例与 pristine 副本哈希复核未变（见 `VALIDATION_REPORT.md`）。
