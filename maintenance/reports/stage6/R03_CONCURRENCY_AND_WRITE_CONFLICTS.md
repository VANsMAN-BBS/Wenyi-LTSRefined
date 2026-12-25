# R-03 并发与章节写入冲突（R03_CONCURRENCY_AND_WRITE_CONFLICTS）

> 状态：Stage 6 已实施并验证（锁间隙消除；乐观章节写保护已实现；直接存储写入的最后写入者语义仍为明确边界）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测/源码） / `INFERRED` / `UNKNOWN` / `CONFLICTING`

---

## 1. 根因（`VERIFIED` 源码 + Stage 5 复现）

1. `Orchestrator.run_steps` 在包含 `translate` 时调用 `self.run(...)`（内部获取并释放 `store.lock()`），返回后再 `with store.lock(): _finish_steps_locked(...)`。translate 与 review/assemble 之间存在书锁释放间隙；Stage 5 `repro_r03_lockgap.json` 测得主锁间隙 1.17 ms，并发的短锁写者成功进入并持锁 80.33 ms。
2. 标准翻译 `TranslationService.translate_chapter` 在章节开始时加载一次 `Chapter`，在模型调用期间不持有 `state_lock`；`_save_batch` 用内存中的整章对象调用 `store.save_chapter(run.chapter)`，没有版本检查。若在模型调用期间有另一个写入者提交了新章节（例如绕过书锁的直接状态写者/旧任务），翻译回写会静默覆盖新版本。
3. Precision 路径已在 `save_precision_batch` 中重新加载章节并校验 source/segment 索引，但标准批次/章节完成/Autofix 缺少统一保护。

## 2. 修复内容（`VERIFIED`）

### 2.1 连续书锁（消除 `run_steps` 锁间隙）

`packages/core/wenyi_core/pipeline/orchestrator.py` 的 `run_steps` 现在：

```python
store = self._preparation.prepare(input_path, progress=progress)
with store.lock():
    if "translate" in steps:
        self._run_locked(store, only_chapter=None, progress=progress)
    else:
        self._preparation.activate(store)
    return self._finish_steps_locked(...)
```

- `prepare` 的初始化锁保持独立；进入 `with store.lock()` 后，translate 与 review/assemble 在同一书级 OS 锁内完成，不再释放/重取。
- 既有 API 写路径 `project_write` 使用非阻塞 `storage.lock(blocking=False)`，翻译/审校运行期间返回 409 `project_busy`，不会被间隙放行。
- `run_review`/`run_assemble` 的单步骤入口与 `steps=={"review"}`/`steps=={"assemble"}` 分支保持原有锁/快照语义。

### 2.2 乐观章节写保护（`save_chapter_if_unchanged`）

新增 `packages/core/wenyi_core/storage/optimistic.py`：

- `chapter_digest(chapter)`：对 `chapter.model_dump(mode="json")` 做 `sort_keys` 规范化 JSON 后 SHA-256。
- `save_chapter_if_unchanged(store, chapter, expected_digest, *, status=None) -> str`：
  - 在 `store.state_lock()` 内加载当前持久章节并比较摘要；
  - 不匹配抛 `ChapterWriteConflict`（`wenyi_core.errors.ChapterWriteConflict`，`code="chapter_write_conflict"`），**不写入**，新版本保持；
  - 匹配则 `store.save_chapter` 或 `store.save_chapter_with_status`，返回保存后的摘要作为下一次基线；
  - 若保存调用抛出普通 `Exception`（例如“已提交但确认丢失”的故障注入），guard 退出状态事务后重新抛出该异常，不回滚已提交镜像（保持存储自己的提交边界）。

**应用点**：

| 路径 | 变更 |
| --- | --- |
| `TranslationService`（`pipeline/translate/translation.py`） | `_ChapterRun` 新增 `base_digest`，在 `translate_chapter` 加载章节时记录；标准批次 `_save_batch` 改走 `_commit_chapter`（`save_chapter_if_unchanged`）；`_finish_chapter` 的 `save_chapter_with_status(..., STATUS_DONE)` 改走 `_commit_chapter(status=STATUS_DONE)`；Precision 保存后刷新 `base_digest`；`_align_batch_context` 之后刷新基线（annotation/docx 样式对齐仍在书锁内直接保存同一章节对象）。 |
| `AutofixPublisher.apply`（`pipeline/autofix/autofix_publish.py`） | 每个章节开始时记录 `chapter_digest(load_chapter(...))`；有改动时用 `save_chapter_if_unchanged` 保存，旧版本/并发修改冲突会抛 `ChapterWriteConflict`，不覆盖。 |
| 手工编辑 API（`routers/review.py`） | 继续由 `project_write` 非阻塞书锁互斥；未新增独立版本字段/API 字段，避免契约变更。 |

**明确边界**：直接调用 `Storage.save_chapter`（未走 `save_chapter_if_unchanged`）仍是最后写入者获胜；这是底层存储契约，业务层并发必须使用书锁或乐观 guard。`begin_initialization`/导入阶段和 `chapter_digest` 仅覆盖 `Chapter` 模型字段，不包含同目录其他文件。人工编辑在书锁内加载+保存，不与运行中的翻译并发（API 返回 409），但若外部脚本绕过书锁直接写存储，需要调用方自行使用 guard 或锁。

## 3. 测试（`VERIFIED`）

`packages/core/tests/stage6/test_r03_concurrency.py`（9 个用例）：

1. `test_run_steps_holds_one_lock_across_translate_and_remaining_steps`：在 `_run_locked` 与 `_finish_steps_locked` 执行期间，另一 `SqliteStorage` 的 `lock(blocking=False)` 均抛 `BlockingIOError`；事件顺序为 translate→assemble；锁退出后可再次获取。既有 `test_orchestrator_contract` 的锁事件断言已更新为单次 `lock:enter/exit`（从两次减少为一次，直接对应消除间隙）。
2. `test_optimistic_save_rejects_stale_writer_and_preserves_newer_chapter[file|sqlite]`：两个旧读取者 A/B；A 保存 v2 成功；B 用旧摘要保存 stale 抛 `ChapterWriteConflict`，持久仍为 v2。
3. `test_optimistic_save_retry_after_conflict_succeeds_when_reloaded[file|sqlite]`：冲突后重新加载章节、以新摘要保存 v3 成功。
4. `test_optimistic_save_failure_leaves_previous_chapter_intact[file|sqlite]`：保存抛 `OSError` 时旧章节保持 v1。
5. `test_translation_does_not_overwrite_manual_edit_committed_during_model_call`：FakeClient 在 `translation.body` 回调中用独立 `FileStorage` 提交“人工版本”，翻译 `_save_batch` 抛 `ChapterWriteConflict`；持久章节保持“人工版本”，章节仍 pending，无 `batch_translated` 事件。
6. `test_different_chapters_can_be_saved_independently[file|sqlite]`：两线程同时通过 guard 保存不同章节均成功。

## 4. 修复前后对比

| 场景 | 修复前 | 修复后 |
| --- | --- | --- |
| `run_steps` translate→review/assemble 锁事件 | 两次进入/退出锁，中间有间隙 | 一次连续锁；间隙写者无法进入 |
| 旧任务用旧章节镜像回写 | 直接整章覆盖新版本 | `ChapterWriteConflict` 拒绝，新版本保留 |
| 翻译过程中直接存储提交人工编辑 | 翻译回写静默覆盖 | 翻译提交冲突失败；人工版本保留 |
| 冲突后重试 | 无检测 | 重新加载后以新基线保存成功 |
| 不同章节并发保存 | 无版本检查 | guard 各自校验章节摘要，均成功 |

## 5. 剩余风险与未验证

- **直接存储写入者**：绕过书锁/`save_chapter_if_unchanged` 的底层 `save_chapter` 调用仍可最后写入者覆盖；本阶段未把所有存储调用点改为强制 CAS（会改动大量测试/调用方与公开语义，超出最小兼容范围）。
- **annotation/docx 样式对齐保存**：在书锁内直接保存同一章节对象，未加独立 CAS（既有调用方/测试会在未先保存章节时传入内存章节，直接加 guard 会破坏兼容）；若外部直接状态写者在 annotation 对齐的模型调用期间写入，仍存在覆盖窗口（`UNKNOWN`，书锁可防止所有正常 API/工作流写者）。
- **Precision**：继续使用现有 `save_precision_batch` 的重新加载+source/索引/候选检查，未改为 guard；其现有语义保留。
- **真实多进程/高并发压力**：本次为确定性单进程测试 + 锁互斥测试，未做真实多进程长时间压测（`UNKNOWN`）。
- **API 手工编辑冲突**：`project_write` 返回 409 `project_busy`，没有新的章节版本字段/错误码；未来若支持离线编辑/多窗口，需要显式版本或 CAS 字段（`PROPOSED`）。
