# 任务生命周期可靠性（TASK_LIFECYCLE_RELIABILITY）

> 状态：Stage 6 已实施并验证（R-05 导出取消/清理 FIXED；R-06 Desktop 全局 workflow 并发上限 FIXED；Web/Redis 未测）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测/源码） / `INFERRED` / `UNKNOWN` / `CONFLICTING`

---

## 1. R-05 导出取消与失败清理

### 1.1 修复前（Stage 5 复现，`VERIFIED`）

`fault-injection/repro_r05_export.json`（模拟 `ExportDependencies`）：

- render 创建 `exports/p1/1/partial.epub` 后抛 `RuntimeError` → 记录 `claim`+`fail`，但私有文件残留（`private_output_left_behind=true`）；
- render 睡眠 600 ms，调用方 100 ms 取消 → `run` 使用 `asyncio.shield` 等渲染完成（493.4 ms 后才结束）且 `publish` 仍被调用（`published_after_cancel=true`）。

### 1.2 修复内容（`VERIFIED` 源码）

`packages/backend/wenyi_backend/execution/exporting.py`：

- **取消传播**：新增 `ExportCancelled(Exception)`（`code="export_cancelled"`）、`ContextVar` `_CANCEL_EVENT`、`cancellation_requested()`、`raise_if_cancelled()`。
- `run(request, dependencies)`：每次执行创建 `threading.Event`，通过 `asyncio.to_thread(execute, request, dependencies, cancel_event)` 运行；取消时设置事件、等待内部执行任务退出（`await asyncio.shield(task)`，捕获 `ExportCancelled`/异常不掩盖调用方取消结果），然后重新抛出 `CancelledError`。不再“等待完成后仍发布”。
- `execute(request, dependencies, cancel_event=None)`：
  - claim 前检查取消（取消已准入任务时调用 `fail_export(..., "Export cancelled")` 并抛 `ExportCancelled`）；
  - claim 后在 `render` 前、render 后、`publish_export` 前调用 `raise_if_cancelled()`；
  - 任何 `BaseException`：先 `_cleanup_private(request, dependencies, output)`，再 `fail_export`；若为 `ExportCancelled` 或 `cancel_event.is_set()` 则错误文本为 `"Export cancelled"` 并抛 `ExportCancelled`，否则记录原始错误并重抛；
  - 发布成功后不再清理该目录（正式导出保留）。
- `render_export(...)`：在 `out_dir = Path(services.exports_dir(pid))/str(export_id)` 之后用 `try/except BaseException: shutil.rmtree(out_dir, ignore_errors=True); raise` 包裹快照构建、`assemble_lock` 内渲染与写文件；在创建目录前、快照后、进入 `assemble_lock` 后、写入后、返回前调用 `raise_if_cancelled()`。渲染期间的取消/异常会清理该次导出私有目录。
- `_cleanup_private(...)` 安全护栏：
  - 私有目录来自 `ExportDependencies.private_dir`（`bindings.export_dependencies` 传入 `<project>/exports/<export_id>`）或输出路径父目录；
  - 只有 `path.name == str(export_id)`、解析后的目录名仍等于 `str(export_id)` 且父目录名为 `exports` 时才 `shutil.rmtree`；否则不删除任何东西（防止误删正式导出/任意路径）。
- `bindings.py`：`ExportDependencies(..., private_dir=lambda request: str(Path(services.exports_dir(request.project_id)) / str(request.export_id)))`；`ExportDependencies` 新字段有默认 `None`，既有测试/调用方兼容。
- 未改导出存储/数据库 schema；`fail_export` 状态仍为现有 `error` 状态（错误文本区分取消）。

### 1.3 修复后行为与测试（`VERIFIED`）

`packages/core/tests/stage6/test_r05_export_lifecycle.py`（6 个用例，使用 FakeStorage/FakeExports/可控阻塞/Fake render）：

1. **render 失败**：私有目录（含 `partial.epub`）被清理；`fail_export("render failed")` 被调用；同项目其他正式导出文件（`exports/0/formal.epub`）保持不变。
2. **成功**：`publish_export` 收到完整路径，私有/正式目录保留；不调用 fail。
3. **清理护栏**：`private_dir` 指向 `important/1`（父目录不是 `exports`）时失败后不删除该目录内文件。
4. **渲染中取消**：render 阻塞并返回完整临时文件（故意不检查取消）→ 取消后 `run` 等待执行单元退出，`execute` 在 publish 前检查取消并抛 `ExportCancelled`；不调用 `publish`、`fail_export("Export cancelled")`、私有目录被清理、调用方收到 `CancelledError`。
5. **claim 前取消**：不调用 render，`fail_export("Export cancelled")`。
6. **取消钩子**：`raise_if_cancelled` 在事件设置时抛 `ExportCancelled`，复位后 `cancellation_requested()` 为 False。

**边界/未验证**：真实 `BookExport`/BabelDOC/PDF 渲染与真实 worker/Desktop 导出队列未运行（`UNKNOWN`）；`edition.write` 内部无法被强制打断，取消是协作式（在阶段边界检查）；若底层 SDK/渲染器自身支持取消，可后续接入 `RequestCancelled`/取消 token（`PROPOSED`）。`publish_export` 之后的取消不会回滚已发布正式文件（调用方仍收到 `CancelledError` 的极小竞态窗口保留；测试覆盖 publish 前取消）。

---

## 2. R-06 Desktop 全局任务并发限制

### 2.1 修复前（Stage 5 复现，`VERIFIED`）

`fault-injection/repro_r06_runtime.json`：`LocalRuntime.enqueue` 对每次非导出任务直接 `asyncio.create_task(self._run_job(...))`，10 次 enqueue 形成 10 个并发活动 workflow，无全局上限；`export_queue` 另有 128/2 消费者的独立限制。

### 2.2 修复内容（`VERIFIED` 源码）

`apps/desktop/backend/wenyi_desktop/local_runtime.py`：

- 常量：`DEFAULT_MAX_WORKFLOWS = 8`、`MAX_WORKFLOWS_LIMIT = 32`、`MAX_WORKFLOWS_ENV = "WENYI_DESKTOP_MAX_WORKFLOWS"`；
- `_resolve_workflow_limit(value)`：未传时读环境变量（空则默认 8），要求 1–32 整数（bool/非整数/越界抛 `ValueError`）；
- `LocalRuntime.__init__(..., max_workflows: int | None = None)` 设置 `self.max_workflows` 与 `self._workflow_slots = asyncio.Semaphore(limit)`；
- `_run_job`：
  - 开始前检查 `accepting`（关闭时 `_interrupt` 并返回，不进入任务适配器）；
  - `await self._workflow_slots.acquire()` 限制全局活动 workflow；等待期间取消会 `_interrupt` 后重新抛出；获得槽位后再次检查 `accepting`（关闭则中断并返回，不进入适配器）；
  - 原有 `_run_observed` 任务/`_active`/超时/取消 `_stop_job` 逻辑保留；`finally` 释放槽位并清理 `_active`/`_cancelling`/`_submitted`。
- 队列/归属语义保留：`_submitted` 防止重复 enqueue；同一项目书锁/项目状态互斥不变；导出保留独立 `export_queue`（maxsize=128、2 消费者）；未引入跨进程协调/持久化字段。
- 文档同步：`docs/development/desktop.md` 与 `docs/zh/development/desktop.md` 的并发章节更新为默认 8、可配置 1–32、环境变量/构造参数及等待/关闭行为（移除“无 workflow 数量上限”的旧说明）。

### 2.3 修复后行为与测试（`VERIFIED`）

`packages/core/tests/stage6/test_r06_runtime_concurrency.py`（4 个用例）：

1. `test_workflow_limit_defaults_bounds_and_environment`：默认 8、上限 32、环境变量/显式值生效、非法值（0、-1、33、True、非数字）抛 `ValueError`。
2. `test_enqueue_ten_workflows_never_exceeds_global_limit`：limit=3，enqueue 10 个任务，观测 `max_active==3`，10 个全部完成，`runtime.idle`。
3. `test_queued_workflows_do_not_start_after_admission_closes`：limit=1，第一个运行中时关闭准入并释放 → 只运行第 1 个，等待中的 2 个被 `_interrupt`，不进入 `_run_observed`，最终 idle。
4. `test_enqueue_does_not_duplicate_submitted_run`：同 run_id 重复 enqueue 只调度一次。

相关既有测试：`apps/desktop/backend/tests/test_local_runtime.py`（含 `count=[3,8]` 并行重叠、shutdown 所有权、export queue 等）通过；`test_desktop_updates.py` 通过；`test_local_workflows.py` 通过（见 `TEST_RESULTS.md`）。

### 2.4 配置/资源说明（`VERIFIED`）

| 项 | 值/说明 |
| --- | --- |
| 全局 workflow 并发默认 | 8（同时最多 8 个活动 writer supervisor/子进程/线程） |
| 允许范围 | 1–32；`WENYI_DESKTOP_MAX_WORKFLOWS` 或 `LocalRuntime(max_workflows=...)`；非法值 fail fast |
| 超出上限的已准入任务 | 留在 `_workflows` 等待槽位；关闭准入后不进入任务适配器并中断 |
| 每活动 workflow 资源 | 一个独立 writer 线程/进程、独立 `SqliteStorage` 连接（SQLite 每连接 `quick_check` 属 Stage 7 性能范围，本阶段未改） |
| 导出并发 | 独立 `export_queue` maxsize=128、2 个消费者（未改） |
| 项目并发 | 同项目仍由书级锁/项目状态互斥；多项目可并行 |
| 章节/Provider 并发 | 由各自 pipeline 配置/Provider 限流负责，未合并为全局串行 |

**未验证**：真实多项目 workflow 的 CPU/内存/磁盘/SQLite 连接峰值压测、长时间队列堆积/恢复、跨进程协调（未引入）仍为 `UNKNOWN`；本次为确定性 asyncio 测试，不声称生产资源已压测。
