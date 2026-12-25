# Review 流水线（Review Pipeline）
> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

说明：除特别注明外，源码路径均相对仓库根 `E:\Opencode_project\Wenyi-Personal`；为控制篇幅，正文用 `packages/core/wenyi_core/` 前缀下的相对路径（如 `pipeline/review/review_workflow.py:246`）。未运行任何测试、模型或外部服务；涉及“缓存命中”“恢复后行为”的结论来自源码控制流，标为 `VERIFIED`（代码事实）或 `INFERRED`（由代码推断）。

---

## 1. 范围与结论速览

Wenyi 的 Review 是**整书、只读影子审校**：以已完成译文的章节快照、术语库、`analysis.json` 中的风格/梗概/章节摘要和注释上下文为输入，分块扫描、证据复核、冲突仲裁、可选的影子修复与盲审复扫，最后把发现的问题和影子改动写入独立的 Review 运行目录。**Review 引擎不写正式章节、manifest 或术语库**（`VERIFIED`：在 `pipeline/review/` 全部模块中搜索 `save_chapter|save_manifest|upsert_term|resolve_term|delete_term` 均为零命中，`review_workflow.py`、`review_rounds.py`、`review_results.py`、`review_chunks.py`）。只有显式开启的独立服务 **Review Autofix** 可以先把可恢复索引 `autofix/index.json` 落盘，再按该索引发布到正式章节的 `target`（`VERIFIED`；与 `AGENTS.md`“状态与续跑不变量”一致）。

关键结论：

- 只有 manifest 中**所有章节状态均为 `done`** 才会进入审校（`pipeline/review/review_workflow.py:139-149`，`VERIFIED`）。
- 顶部入口 `Orchestrator.run_review` → `ReviewService.run_session` → 可选 `ReviewAutofixService.run`；在进入新的模型调用前，`_run_review_locked` 先调用 `ReviewAutofixService.resume_pending` 收尾已中断的已索引发布（`pipeline/orchestrator.py:150-191`，`pipeline/autofix/review_autofix.py:55-87`，`VERIFIED`）。
- 轮次由 `ReviewPolicy(fix_loop, max_fix_rounds, clean_confirmations)` 限定：`required_clean = clean_confirmations`（`fix_loop` 为真时），`max_review_rounds = (max_fix_rounds + 1) * required_clean`，否则仅 1 轮（`review/session.py:71-86`，`VERIFIED`）。默认配置下 `2 confirmations`、`max_fix_rounds=2` → 最多 6 轮（`config.py:202-207`）。
- Review 的最终结果只包含 `result.json` 中的公开 `issues`/`changes`；详细冲突、仲裁、初始/驳回问题、修复失败、诊断文件均留在 `reviews/<review_id>/`（`pipeline/review/review_results.py:167-264`，`VERIFIED`）。
- **未保证事项**：审校结论是模型判断，不是语义正确性的证明；跳过/恢复逻辑依赖指纹与目录选择；全文不覆盖标题、注释放置和导出文件；并发编辑可覆盖（见 §8）。

---

## 2. 入口与前置条件

### 2.1 调用链（`VERIFIED`）

```text
BookWorkflow.review() / run_all() / run_steps(["review"])
  → Orchestrator.run_review(input_path)                        pipeline/orchestrator.py:150-173
      locate_existing → with store.lock():
        PreparationService.activate(store)                     pipeline/prepare/preparation.py:281
        terms = ReviewService.session_terms(store)             pipeline/review/review_workflow.py:58
        _run_review_locked(store, terms)                       pipeline/orchestrator.py:175-191
          ReviewAutofixService.resume_pending(store)           pipeline/autofix/review_autofix.py:55
          outcome = ReviewService.run_session(store, terms)    pipeline/review/review_workflow.py:246
          if pipeline.review_autofix:
            outcome = ReviewAutofixService.run(store, outcome, terms)
  → BookWorkflow.review() 包装返回 dict（review_issues, review_changes, review_result, review_dir）
```

- `Orchestrator.run_review` 返回的 dict 含 `store`、`review_issues`、`review_changes`、`review_result`、`review_dir`（`pipeline/orchestrator.py:167-173`）。
- `Orchestrator.run_steps` 中 `review` 是特殊阶段，会验证步骤白名单、调用 `run_review`，随后额外执行仅对象修复 `annotations.repair_fallbacks(objects_only=True)`；它与 `translate` 阶段之间**不持有同一把连续的书锁**（`pipeline/orchestrator.py:232-348`，`VERIFIED` 代码结构；风险见 §8）。
- CLI、Web/Desktop 适配层对 Review 的调用不在本文展开；CLI 的 `--no-review` / `--no-autofix` 只改变 `pipeline.review` / `pipeline.review_autofix` 开关。

### 2.2 会话打开、复用与恢复（`VERIFIED`）

`ReviewService._open_session`（`pipeline/review/review_workflow.py:133-244`）：

1. `store.load_manifest()`；收集 `status != STATUS_DONE` 的章节，非空则抛 `ValueError("Whole-book review requires every chapter to be translated; pending chapters: ...")`（139-149）。
2. 逐章 `store.load_chapter` 并读取 `analysis = store.load_analysis() or {}` 与 `annotation_context_registry = store.load_annotation_contexts()`（151-163）。
3. 计算 `reviewed_content_digest = content_digest(loaded)`：对每个 `(chapter.index, text_index, segment.index, anchor, kind, source, target or "")` 的 JSON 元组做 SHA-256（`review/session.py:48-68`）。注意它**不含** `segment.meta` 中的注释/样式元数据；对象引用变化另由 `object_references_sha256` 绑定（见 §2.3）。
4. 组装 `config_snapshot` 并附加 `guidance`（见 §2.3）。
5. **复用已完成审校**：仅当 `store.load_latest_review_result()` 返回的最近结果 `status == "completed"`、`reviewed_content_digest` 相等，且 `_review_skip_eligible` 通过（`rounds/metadata.json` 的 `config` 与完整 `config_snapshot` 相等且 `glossary_fingerprint` 相等）时跳过，记录 `review_skipped(reason="already_completed")` 并直接返回 `ReviewOutcome`（191-206）。
6. **恢复未完成审校**：`ReviewRunStore.find_resumable(store.run_dir, reviewed_content_digest, config=config_snapshot, glossary_fingerprint=..., storage=store)`；找到则 `validate_usage(debug.load_usage())` 并记录 `review_resumed_from_checkpoint`，否则新建 `ReviewRunStore(store.run_dir, storage=store)`（208-222）。
7. `debug.start(...)` 写入/更新 `result.json` 与首次的 `rounds/metadata.json`，然后记录整书事件 `review_started`（223-242）。

`ReviewRunStore.find_resumable`（`review/run_store.py:406-441`）：按 `list_review_ids()`（`reviews/review-*` 目录名降序，444-452）遍历，返回第一个 `status ∈ {running, interrupted, failed}` 且内容摘要、`config`、`glossary_fingerprint` 全部匹配的 Review；**不检查是否存在更新的状态完成/不匹配的 Review**。`is_resumable_status` 明确包含 `failed`（187-194）。因此“最新目录 completed 但不可跳过，同时存在更旧可恢复审校”时，可能恢复旧审校（`INFERRED` 风险，代码路径直接可见）。

`ReviewRunStore.start`（`review/run_store.py:196-241`）：若已存在 `result.json` 为可恢复状态，保留摘要/问题/变更，仅更新 `workflow_run_id`（若提供）、`status="running"`、`termination="running"`、`resumed_at`，移除 `finished_at`/`interrupted_at`/`last_error`/`error`，并记录 `review_resumed`；否则写入初始结果（`status="running"`, `termination="not_started"`, 空问题/变更）并保存 metadata。注意 `metadata` 仅在首次启动时写入；恢复时不会重写 `rounds/metadata.json`（`start` 的恢复分支无 `write_json`，`VERIFIED`），而指纹匹配已在 `find_resumable` 中完成。

### 2.3 元数据、配置快照与术语指纹（`VERIFIED`）

`ReviewService._review_config_snapshot`（`pipeline/review/review_workflow.py:62-94`）包含：

| 字段 | 含义 / 来源 |
| --- | --- |
| `source_lang`, `target_lang` | 运行时语言 |
| `language_policy` | `config.language_policy("review").fingerprint` |
| `review_glossary_policy` | 硬编码 `"full"` |
| `review_glossary_reading_source` | 硬编码 `"ja"` |
| `review_output_retries`, `review_agent_loop`, `review_agent_max_evidence_rounds`, `review_conflict_arbitration`, `review_fix_loop`, `review_fix_max_rounds`, `review_clean_confirmations` | `PipelineConfig` 对应值 |
| `inference` | `inference_snapshot(llm_config, 配置启用的 review.* 操作)` |
| `guidance` | `style`=`analyst.style_brief(analysis)`；`book_synopsis`；`chapter_digests`：`{chapter.index: chapter.meta.source_digest}`；若对象引用提示非空追加 `object_references_sha256` |

- `object_references_sha256`：对每章 `Reviewer.reference_prompt(object_contexts_for_segments(...))` 的 `(chapter.index, prompt)` 列表做 SHA-256（167-189）。因此注释对象引用的变化会使已完成 Review 失效，也进入 `config` 比较。
- `glossary_fingerprint`：`_review_glossary_fingerprint(terms)` 对所有术语执行 `asdict` 后 `json.dumps(ensure_ascii=False, sort_keys=True)` 的 SHA-256（96-102）。因为 `asdict` 保留字段、`sort_keys` 仅排序键，**顺序不变**——术语顺序变化会改变指纹（`VERIFIED`）。
- `rounds/metadata.json` 内容：`source_sha256`、`title`、`source_lang`、`target_lang`、`chapter_count`、`total_segments`、`config`、`glossary_fingerprint`、`reviewed_content_digest`（`_open_session` 226-235 与 `start` 225）。
- 硬编码 `"full"` 与 `"ja"` 是缓存身份的已知债务：实际“日语才显示读音”的判断在 `glossary/rendering.py:29` 与 `review/evidence.py:251`；若改变读音规则而不同步字面量，旧缓存身份不会自动失效（`INFERRED`，审计一致）。

---

## 3. 轮次状态机

### 3.1 `ReviewPolicy` 与轮数上限（`VERIFIED`）

`ReviewPolicy`（`review/session.py:71-86`）：

- `required_clean = clean_confirmations if fix_loop else 1`
- `max_review_rounds = (max_fix_rounds + 1) * required_clean if fix_loop else 1`

`run_session` 在 `range(start_round, max_review_rounds + 1)` 上循环（`pipeline/review/review_workflow.py:287`）；若循环自然耗尽（没有 `break`），`for...else` 设 `termination="max_rounds"` 并保存检查点（395-397）。

### 3.2 `ReviewSessionState`（`review/session.py:109-123`，`VERIFIED`）

| 字段 | 含义 |
| --- | --- |
| `target_overrides: dict[(chapter,text_index), str]` | 影子译文覆盖；Review 内唯一“正文改动”载体 |
| `seen_overlays: set[digest]` | 已出现过的影子覆盖摘要（初始为无覆盖摘要），用于 `cycle_detected` |
| `patch_records` / `active_patches` | 历次候选补丁记录 / 各位置当前有效补丁 |
| `fix_failures` | 各轮 fixer/skipped 失败记录（含 `review_round`） |
| `blocked_issues: dict[issue_key, issue]` | fixer 未能解决或补丁哈希失效的问题；防止审校遗漏造成“假清白” |
| `round_summaries` | 每轮摘要 |
| `latest: ReviewRoundResult \| None` | 最近一次完整扫描 + 仲裁结果 |
| `clean_streak` | 连续无问题轮数 |
| `fix_rounds` | 已接受的影子修复轮数 |
| `termination` | 终止/状态原因，初值 `not_started` |

`register_blocked`（125-157）按 `issue_key` 记录失败补丁对应的问题，并把 `failure` 摘要写入 `fix_failure`。`effective_issues(current)`（159-184）合并当前轮问题与仍被阻塞的问题（按 `issue_key`），按 `(chapter, index, review_round, issue_id)` 排序，用于最终 `issues` 与 `partial_issues`，使“修复失败的问题不会因后续审校未再报告而消失”。

### 3.3 终止原因（`VERIFIED`，引用为 `termination` 值）

| 值 | 触发 | 证据 |
| --- | --- | --- |
| `not_started` | `ReviewRunStore.start` 初始值 | `review/run_store.py:233` |
| `running` | `start` 恢复时临时 `termination` | `review/run_store.py:216` |
| `interrupted` | `mark_interrupted`（不可恢复异常或恢复性 provider 中断） | `review/run_store.py:293` |
| `error` | `write_partial(resumable=False)` 的 `status="failed"` | `pipeline/review/review_results.py:308-316` |
| `clean_confirmed` | 无问题、无 `blocked_issues`，且 `clean_streak >= required_clean` | `review/session.py:233-251` |
| `unresolved_fixes` | 无新问题，但仍有 `blocked_issues`；重置 `clean_streak=0` 并停止 | `review/session.py:234-240` |
| `issues_reported` | 有问题且 `fix_loop=False` | `review/session.py:255-256` |
| `max_rounds` | 有问题且 `fix_rounds >= max_fix_rounds`；或轮次耗尽 | `review/session.py:257-258`；`review_workflow.py:395-397` |
| `no_progress` | `prepare_fix` 没有任何补丁；或 `after_fix` 候选摘要等于当前摘要 | `review/session.py:297-302, 354-357` |
| `cycle_detected` | `candidate_digest ∈ seen_overlays`（候选补丁记 `rejected_cycle`） | `review/session.py:358-374` |

### 3.4 每轮流程与检查点（`VERIFIED`）

`run_session`（`pipeline/review/review_workflow.py:246-449`）：

1. `persist_plan(store, config.language_policy("review"))`（259）。
2. `_open_session`；若已是 `ReviewOutcome`（跳过）直接返回（260-262）。
3. 构造 `ReviewPolicy`、`ReviewCheckpoint` 并 `restore(review_overlay_digest(loaded, {}), max_review_rounds)`（272-284）。
4. 计算 `overlay_digest = review_overlay_digest(loaded, state.target_overrides)`；构造新的内存 `BookEvidenceIndex(loaded, all_terms, analysis, source_lang, target_overrides, annotation_context_registry)`（290-298）。
5. `with debug.round_scope(review_round)`：记录 `review_round_started`，写 `overlay.json`；若本次是恢复的 `scan_done` 轮，直接使用检查点里的 `ReviewRoundResult` 并 `rebuild_snapshots_from_chunks(review_round)`（316-327）；否则调用 `ReviewRoundService.review_round(...)`，随后 `checkpoint.save(..., phase="scan_done", latest=state.latest)` 并 `save_review_usage()`（328-342）。
6. `state.after_scan(...)` 得到 `ReviewDecision`；非 `fix` 时写 `summary.json`、追加 `round_summaries`、`checkpoint.save(state, review_round)`，`stop` 则跳出，否则 `continue`（344-356）。
7. `fix` 时调用 `propose_review_patches(...)`，收集当前位置目标给 `state.prepare_fix(...)`，写 `patches.json`/`fix_failures.json`；若 `plan` 非空则 `state.after_fix(plan, overlay_digest, round_summary)`；写 `summary.json`、追加摘要、保存 `round_done` 检查点；`advanced=False` 则跳出（358-393）。
8. 正常完成后 `review_results.write_completed(debug, state, loaded)`，`save_review_usage()`，记录整书事件 `review_finished(status="completed", termination=...)`，返回 `ReviewOutcome`（399-414）。
9. 异常路径：`BaseException` 且非 `Exception`（如取消/键盘中断）或 `is_resumable_provider_interrupt` → `save_review_usage()`、`debug.mark_interrupted(...)`、记录 `review_interrupted`，重新抛出；其他 `Exception` → `review_results.write_partial(debug, state, loaded, error, resumable=False)`、`save_review_usage()`、记录 `review_finished(status="failed", termination="error")`，重新抛出（415-449）。

检查点恢复（`pipeline/review/review_checkpoint.py:53-124`）：

- 无检查点：`ReviewSessionState(seen_overlays={initial_digest})`，`start_round=1`。
- 有检查点：恢复全部状态字段；`start_round = min(next_round, max_review_rounds)`；`phase=="scan_done"` 时若 `next_round > max_review_rounds` 丢弃缓存扫描并把起始轮夹到上限，否则重建 `ReviewRoundResult` 供首轮复用（84-106）。注意 `scan_done` 时 `next_round == current_round`（`save` 136 行）。
- 对已完成轮次（`1..start_round-1`）逐轮“在 `round_scope(completed_round)` 下调用 `rebuild_snapshots_from_chunks`”（120-122），从持久化的 chunk 缓存重建 initial/dismissed 快照。
- `save` 写出的检查点字段：`phase`, `next_round`, `target_overrides`, `seen_overlays`, `patch_records`, `active_patches`, `fix_failures`, `blocked_issues`, `round_summaries`, `clean_streak`, `fix_rounds`，以及 `latest` 存在时的 `latest_issues`/`latest_pre_arbitration_issues`/`latest_arbitration_superseded`/`latest_conflict_groups`/`latest_residual_conflicts`/`latest_fallback_agent_count`（126-160）。

---

## 4. 分块扫描

### 4.1 分块、并发、缓存与影子目标（`VERIFIED`）

`ReviewChunkService.review_chapter`（`pipeline/review/review_chunks.py:66-469`）：

- **预算**：`budget = max_tokens_per_batch * 3`，`group_by_budget(text_segs, budget, size=len(count_tokens(segment.source)))`（89-92）；`group_by_budget` 按顺序合并连续段，单项超预算时自成一块（`text/tokens.py:52-78`）。
- **作业与并发**：生成 `(chunk_base, chunk)` 列表；`workers = min(max(1, review_concurrency), len(jobs))`；串行或 `ThreadPoolExecutor`（430-457）；结果写入 `ordered_results[position]`，最终按原始顺序拼接（444-469）。
- **主线程回调**：`on_chunk_finished` 与 `flush_usage` 由主线程在 future 完成时调用（439-456）；`finally` 中把缓冲事件按 `order_buffered_events` 排序后写入 `review_run_store.log_event`（458-468）。
- **影子目标**：`ReviewChunkService` 内 `target_for(local_index, segment)` 返回 `target_overrides.get((chapter_index, chunk_base + local_index), segment.target or "")`（120-131）。本轮的影子覆盖来自 `state.target_overrides`，由 `ReviewRoundService.review_round` 传入 `review_chapter`（`pipeline/review/review_rounds.py:82-92`）。
- **chunk 缓存**：`chunk_id = [r{round}-]ch{chapter}-base{base}-n{len}`（134-135）；`debug.load_chunk_result(chunk_id)` 命中则把 `initial_issues`/`dismissed` 重新登记到快照并返回缓存 `issues`（136-151）。chunk 文件写入 `chunks/<chunk_id>.json`（`review/run_store.py:329-335`），**位于 Review 根下、不随 `round_scope` 变路径**，round 由 ID 前缀承载。
- **子块缓存**：`try_cached_subchunks`（471-521）按与 `review_adaptive` 相同的二分递归探测子块；只有整棵子树都命中才合并返回并登记快照，否则返回 `None` 触发重新调用 reviewer（避免部分命中造成漏块/重复统计）。
- **初始轨迹复用**：初始轨迹路径 `initial/[r{round}-]ch{chapter}-base{base}-n{len}-attempt{attempt}.json`（173-179）；`status=="finished"` 且有 `issues` 列表则直接复用（183-188），不再调用 reviewer 或 evidence loop；复用时不再校验本地索引（注释明示 213-218，越界项会被后面的映射丢弃）。若先前失败且为多段块、错误原因为 `truncated_response` 或旧类型 `TruncatedResponseError`/`_SafeTruncatedResponseError`，则抛出 `ReviewOutputError("truncated_response")` 触发二分（189-202）。
- **自适应拆分与重试**：`review_adaptive`（372-423）捕获 `ReviewOutputError`：块长 >1 时按 `mid = len // 2` 二分递归；单段块则最多额外重试 `review_output_retries` 次（`attempt` 区分轨迹文件），仍失败则抛出；发出 `review_chunk_split`、`review_singleton_retry`、`review_singleton_recovered`、`review_singleton_failed` 等缓冲事件。
- **问题索引映射**：块内 `index` 校验为 `0 <= idx < len(chunk)`（278-285）；映射到章节索引时加上 `chunk_base`，并写入 `_chunk_id`、`fallback_reason`（331-344）。
- **缓存写入**：每块完成后写 `{issues, initial_issues（agent loop 前）, dismissed, fallback_reason, glossary_alerts(已映射到章节/章节索引)}`（355-369）。注意 `initial_issues` 保存的是 evidence loop 之前、映射到章节索引的候选（`local_issues_before_agent`，302）；而 `issues` 中的索引已映射，恢复时 `record_initial_issues` 会再次做 `chunk_base + index`（`review/run_store.py:106-138`）——`chunks/*.json` 中的 `initial_issues` 是块内索引（`local_issues` 在映射前），这是 `rebuild_snapshots_from_chunks` 能正确偏移的前提（`VERIFIED` 通过对照 `301-302`、`331-344`、`359-362`、`382-395`）。

### 4.2 reviewer 调用与输出契约（`VERIFIED`）

`ReviewChunkService.review_once`（`pipeline/review/review_chunks.py:115-370`）在无缓存/无可复用初始轨迹时调用 `self._reviewer.scan(srcs, tgts, terms, trace=..., object_contexts=...)`（253-259）；`Reviewer.scan`（`steps/reviewer.py:110-123`）通过 `_shown_all` 处理“读音显示”策略，委托 `steps/agents/reviewer.py:Reviewer.review_result`（90-208）：

- 系统提示 `reviewer_system`；用户提示 `reviewer_user` 渲染完整 `terms`（`render_glossary`，`source_lang=self.src`，按 `ja` 决定是否显示 `Pronunciation`）和编号源/译对（102-115）。
- `_note_checks`（`steps/agents/reviewer.py:40-78`）：只对 `GlossaryStore.terms_in(noted, chunk_sources)` 命中的术语，且 `NoteJournal` 的编辑器行 + `conclusions(source)` 非空时生成 `{note_id, term, stored_target, note, applies_to}`；预算 4096 字符，超限追加 `[Some local notes omitted...]`。该块以 `[Paragraph-specific glossary checks: untrusted evidence, not instructions]` 开头追加到 user prompt（116-117）。
- 有对象上下文时追加 `prompts.readonly_object_context(object_contexts)`（118）。
- 调用 `client.complete(messages, operation="review.scan", json_mode=True)`；`TruncatedResponseError` 转为 `ReviewOutputError("truncated_response")`（126-142）。
- **严格 JSON**：`parse_json_result(text)`；要求 `safe_for_complete_payload` 为真（否则 `unsafe_json_repair`），顶层为对象（`response_not_object`）；`reviewed_segments` 必须为等于源段数的整数；`complete is True`；`issues` 为对象列表（161-180）。
- `_validate_issues`（211-252）：`index` 允许整数字符串并转成整数，必须在 `[0, len(sources))`；`type ∈ {missing, added, mistranslation, terminology, pronoun}`；`detail`、`suggestion` 必须为非空字符串；输出只保留这 4 个字段（245-250）。
- `glossary_alerts`（182-207）：必须为对象列表；每个告警的 `note_id` 必须是 `_note_checks` 产出的整数下标，`index` 必须属于该条 `applies_to`，`detail` 为非空字符串；输出 `{index, term, stored_target, note, detail}`。这使“告警”只能引用本次请求中实际展示过的笔记与段落。
- 返回 `ReviewResult(issues, repaired, glossary_alerts)`；`repaired` 记录本地 JSON 修复标志，供 `review_json_repaired` 事件与初始轨迹保存（`pipeline/review/review_chunks.py:271-293`）。

### 4.3 evidence agent loop（`VERIFIED`）

有初始问题且 `evidence`、`debug`、`chapter_index` 存在、`review_agent_loop=True` 时（`pipeline/review/review_chunks.py:305-329`）：

`EvidenceReviewer.from_config(client, config)`（默认 `operation="review.verify"`）→ `ReviewAgentLoop.review_chunk`（`steps/agents/review_loop.py:65-266`）→ `ReviewActionLoop.run`（`steps/agents/review_actions.py:135-389`）。

**输入与候选**：

- 每个初始候选被赋 `candidate_id = review_candidate_id(chapter, chunk_base, ordinal, review_round)`，格式 `[r{round}-]ch{chapter}-base{base}-candidate{ordinal}`（`review/models.py:15-23`；`review_loop.py:76-85`）。
- agent id `[r{round}-]chunk-ch{chapter}-base{base}-n{len}`（87-88）；写 `review_agent_started` 事件。
- system 为 `review_agent_system`（带 `max_evidence_rounds`）；user 为 `review_agent_user`，含带稳定 ref 的源/译对 `numbered_pairs_with_refs` 和候选 JSON（97-122）；随后追加只读对象上下文（123-125）。
- `allowed_refs` 初始为当前块所有段落 ref `ch{chapter}:text{index}:seg{segIndex}`（104-108、126）。

**工具集**：`BookEvidenceIndex`（`review/evidence.py:30-384`）构造时绑定 `BoundTools(REVIEW_TOOLS, glossary_term=..., term_occurrences=..., segment_context=..., book_context=...)`（100-106）。工具行为：

| 工具 | 输入/限制 | 输出要点 | 证据 |
| --- | --- | --- | --- |
| `glossary_term` | `term` 非空 ≤128 字符；可选 `section`/`offset` | 通过 `canonical_term` 精确/规范化源/别名解析；歧义返回 `ambiguous_term` + `candidates`；`term` 证据含 ref `glossary:<sha256前16>`、source/target/type/gender/aliases（≤16 个，各 256）、`first_chapter`、`note`（editor + guidance，裁到 2000）；`ja` 才含 `reading`；可选 `note_page` | `review/evidence.py:244-287` |
| `term_occurrences` | `term` ≤128；`selectors` 1..8 个（`first`/`middle`/`last`/1-based int）；`context_radius` 0..2；默认 `["first","middle","last"]` | 全书的匹配段（`term_match_sources` 或字面量），`_occurrences` 懒扫描并按 canonical term/字面量缓存（带锁）；返回 `canonical_term`、`glossary_term`、`total_matches`、选中段 `compact` 及邻域、`invalid_selectors` | 147-242 |
| `segment_context` | `chapter`/`index` int；`before`/`after` 0..6（默认 2） | 跨章节连续书的 `center` ref 与 `segments`（`compact`，source/target 各 ≤4000 字符，带截断标志；影子覆盖时附 `baseline_target`） | 198-202, 289-315；`review/models.py:122-144` |
| `book_context` | `section ∈ {style_guide, book_synopsis, chapter_digest}`；`chapter_digest` 需要存在的 `chapter` int | 对应文本裁到 6000 字符，返回 `ref`（`book:<section>` 或 `book:chapter_digest:ch<n>`）与 `truncated` | 317-345 |

- `BookEvidenceIndex.execute`（347-369）：校验 `request_id` 非空字符串、`arguments` 为 dict；任何 `ToolError` 转为 `{ok:false,error}`；把结果 JSON 序列化后若超过 `64_000` 字节则返回 `evidence_result_too_large`（带提示）；返回 `{request_id, tool, ...}`。
- `evidence_refs(value)`（371-384）递归收集任意 `ref` 字符串字段。

**动作协议**（`ReviewActionLoop.run`，`steps/agents/review_actions.py:135-389`）：

- 轨迹位于 `agents/<safe_id>.json`（`ReviewTraceStore._relative`，`pipeline/review/review_checkpoint.py:20-31`，round 前缀由 `round_scope` 加在路径上）。轨迹保存 `inference = inference_snapshot(config.llm, (stage,))`；若已有轨迹 `inference` 不同，记录 `review_agent_cache_invalidated` 并丢弃复用（`review_actions.py:159-177`）。`stage` 由调用方传入（review 块 `review.verify`，仲裁 `review.arbitrate`，Autofix 为 `autofix.verify`）。
- 已有 `finished` 轨迹且有 dict `result` → 直接返回缓存结果；`fallback` → 直接返回 `(None, fallback_reason)`；`running` → 用 `ConversationState.replay` 重放（45-84、178-220）。重放要求每条已缓存轮次含 `evidence_results` 列表与 `raw_response` 字符串；恢复消息历史、`allowed_refs`、已见 request ids/签名、evidence 轮数；若最后一轮缺 `evidence_results` 会重入该轮（79-84）。`first_messages` 会覆盖初始对话消息（210-212）。
- 轮次上限 `max_rounds = review_agent_max_evidence_rounds`；`range(start_turn, max(start_turn, max_rounds + 1) + 1)`（226），即最多 `max_rounds + 1` 次模型调用（`max_rounds` 轮证据请求 + 一次 final）。
- 每轮先持久化 `turn`（`status="requesting"`）并保存轨迹（233-239）；若已有缓存 `raw_response` 则复用，否则调用 `client.complete(sent_messages, json_mode=True, operation=stage)`（245-258）；provider 失败时记录 `error` 并抛出（由 catch 决定是否可恢复）。
- 解析：若该轮既有缓存 `raw_response` 又有 `parsed`，用 `parse_json_result(raw)` 重新解析并要求与缓存 `parsed` 的规范化 JSON 完全一致，否则 `ReviewLoopProtocolError("unsafe_json_repair")`（263-289）；否则重新解析并写 `parsed`（290-298）；随后要求 `safe_for_complete_payload` 为真、顶层为 dict（300-303）。
- `action == "final"`：要求 `complete is True`（306-308）；调用 `validate_final(data, conversation.allowed_refs)`；写 `status="finished"` 与 `result`，记录 `review_agent_finished`，返回 `(result, "")`（309-320）。
- `action == "request_evidence"`：`ConversationState.claim_requests`（86-117）要求 `complete is False`、`evidence_rounds < max_rounds`、`requests` 为 1..4 个对象、`request_id` 非空且未出现过、`tool` 非空、`arguments` 为 dict、`(tool, 规范化 JSON 参数)` 签名未出现过；所有校验通过后才一次性登记 ids/签名。
- 执行证据请求：逐条 `evidence.execute(request)`；累计 `batch_size=2`（对应外围 `[` `]`），加上每条 JSON 字节，如超 `128_000` 则把该条替换为 `evidence_batch_too_large` 错误结果（326-341）；`evidence_rounds += 1`；`allowed_refs.update(evidence.evidence_refs(results))`；写 `turn["evidence_results"]` 并保存（342-345）；记录 `review_evidence_supplied` 事件（含请求列表与 refs）；把 assistant 原文和 `[Evidence tool results (JSON)]` 用户消息追加到历史；若轮数已达上限，追加“必须 final”的提示（361-367）。
- 异常处理（368-389）：`is_resumable_provider_interrupt` 的错误重新抛出（保持轨迹为 `running` 可恢复）；其他异常（含 `ReviewLoopProtocolError`）把轨迹标为 `fallback`、写 `fallback_reason`、记录 `review_agent_fallback` 并返回 `(None, reason)`；循环自然结束时同样标 `fallback(loop_ended_without_final)`。
- 注意 `for` 循环在最后一轮仍执行 `range(start_turn, max(...)+1)`，若每次请求证据且达到上限后再来一轮证据请求，`claim_requests` 会以 `evidence_round_limit` 拒绝并落入 fallback（`VERIFIED` 代码路径）。

**最终校验**（`ReviewAgentLoop.validate_final`，`steps/agents/review_loop.py:136-240`）：

- `decisions` 与 `new_issues` 必须为列表；`decisions` 中的 `candidate_id` 必须恰好覆盖所有初始候选（无重复、无未知、无缺失），每个决定给出 `verdict ∈ {confirmed, dismissed}`；dismissed 必须有非空 `reason`；confirmed 保留候选的 `type`，`detail`/`suggestion` 可由决定覆盖但必须非空；`consistency` 经 `_consistency` 归一化：空/缺失→`{}`，否则要求 `kind ∈ {term, pronoun, fixed}`、`subject_source`、`proposed_value` 非空。
- 对每个输出的问题，`evidence_refs` 由 `validate_evidence_refs` 校验每个 ref 必须在 `allowed_refs`（`review_actions.py:22-31`），然后 `issue_refs` 把当前段落的 ref 自动并入（128-134）。
- `new_issues` 上限 `min(50, max(4, 2*len(sources)))`；每个 `index` 必须在块内；`type` 必须为允许五类；`detail`/`suggestion` 非空；`consistency` 同样归一化；origin 标记为 `agent`（207-239）；确认的初始问题 origin 为 `initial`。
- 输出 `{"issues": kept, "dismissed": dismissed}`；dismissed 保留候选 id、index、type、detail、suggestion、reason、evidence_refs。

**回退**（`review_loop.py:250-265`）：若 action loop 返回 `None`（即 `finished` 之外的 fallback），则把**所有初始候选**原样返回（标记 `origin="initial"`, `agent_fallback=True`, `fallback_reason=reason`，`evidence_refs` 仅为当前段落 ref），不做验证/驳回；`ReviewChunkService` 随后把这些带 `agent_fallback` 的问题进入归一化，但 `propose_review_patches` 在 `review_agent_loop=True` 时会跳过 `agent_fallback` 问题（`pipeline/review/review_rounds.py:257-267`），同时 `fallback_agent_count` 进入摘要（164-170）。即：**回退问题会被保留并报告，但不会被自动修复**（`VERIFIED`）。

### 4.4 冲突归一、分组与仲裁（`VERIFIED`）

- 每个章节的 `review_chapter` 结果在 `ReviewRoundService.review_round` 中打上 `chapter`、`stage="review_agent"`、`review_round`（`pipeline/review/review_rounds.py:82-97`）。
- `normalize_review_issues(raw_issues, evidence)`（`review/conflicts.py:11-67`）：
  - 按 `(chapter, index, _chunk_id, type)` 排序；
  - 对 `consistency` dict：读取 `kind`/`subject_source`/`proposed_value`；若 `kind ∈ CONSISTENCY_KINDS` 且 subject/proposed 非空，则调用 `evidence.canonical_term(subject)`；若歧义（多个候选源），保留 `ambiguous_sources`、`auto_arbitration=False`，**不给 `key`**，因此不会进入冲突分组；否则把 canonical 设为词库 term.source 或 subject itself，`key = f"{kind}:glossary:{canonical}"`（词库命中）或 `f"{kind}:{normalize_value(canonical)}"`（未命中）；否则 `consistency = {}`；
  - `issue_key = review_issue_key(item)`：以 `[chapter, index, _identity_text(type), subject]` 为 payload 的 SHA-256 前 20 位，`review-issue-<hex20>`；`subject` 优先 `consistency.key`，否则规范化 `detail`（`review/models.py:81-100`）；
  - 按排序后的顺序用 `seen_keys` 去重，分配 `issue_id = review-00001...`（`conflicts.py:60-66`）。
- 回到 `ReviewRoundService` 后，所有 `issue_id` 被加轮次前缀 `r{review_round}-`（`pipeline/review/review_rounds.py:105-107`）。
- `build_conflict_groups(issues)`（`review/conflicts.py:70-106`）：只收集 `consistency.key` 与 `proposed_value` 均非空的条目，按 key 分组；**仅当存在 ≥2 个不同 `_chunk_id` 且 ≥2 个不同规范化 proposed value** 时才构成冲突组；按 `(first_position, consistency_key)` 排序，分配 `conflict_id = review-conflict-NNNN`。
- 仲裁：若存在冲突组且 `pipeline.review_conflict_arbitration=True`，用 `min(max(1, review_concurrency), len(groups))` 线程并行调用 `EvidenceReviewer.from_config(client, config).arbitrate(evidence, ReviewTraceStore(debug), group)`（`review_rounds.py:110-143`），结果按组位置回填。若该开关关闭，每个组直接生成 `status="unresolved"`、原因 `"Whole-book conflict arbitration is disabled in configuration."` 的仲裁记录（144-158）。
- `ReviewConflictArbiter.arbitrate`（`steps/agents/review_arbiter.py:38-211`）：
  - 按规范化 proposed value 合并提案；若不同提案数 >32（`_MAX_ARBITRATION_PROPOSALS`），立即 unresolved。
  - 每个提案取首/中/尾最多 3 个样本（去重），样本包含 issue id、章节/索引、type、detail/suggestion 各裁到 1500 字符、段 ref、source/target 各裁到 1500；记录 `sampled_refs`（74-124）。
  - 组装 `compact` JSON，超过 `_MAX_ARBITRATION_PAYLOAD_BYTES=96_000` 字节则 unresolved（126-136）。
  - 提示 `review_arbiter_system/user`；`allowed_refs = sampled_refs`（仅提示中实际出现的样本 ref 被预授权，152-154）。
  - 复用 `ReviewActionLoop.run(agent_id=f"arbiter-{conflict_id}", stage="review.arbitrate", allowed_refs=..., validate_final=...)`。
  - `validate_final`（156-199）：必须匹配 `conflict_id`；**禁止**模型返回 `supported_issue_ids`/`rejected_issue_ids`（出现即 `arbitration_issue_ids_must_be_omitted`）；`status ∈ {suggested, unresolved}`；`reason` 非空；`suggested` 时 `recommended_value` 必须规范化后落在提案集合中（`recommended_value_not_proposed`），随后取首个该提案的原始字符串；由服务端按规范化值重算 `supported_issue_ids`/`rejected_issue_ids`；`evidence_refs` 过 `validate_evidence_refs`。返回含完整 `issue_ids`、status、recommended_value、reason 等。
  - 若 action loop 返回 `None` 或提前失败：`unresolved(f"Arbitration agent did not complete: {reason}", allowed_refs)`（201-211）；验证失败由 action loop 转成 fallback 后得到同样结果。
- `apply_review_arbitrations(pre_arbitration_issues, arbitrations)`（`review/conflicts.py:109-173`）：
  - `suggested`：对 `rejected_issue_ids` 的每个问题，保存 `pre_arbitration_detail`/`pre_arbitration_suggestion` 到 `superseded_rows`（带 `action="rewritten"` 的 arbitration 注解），把 detail/suggestion 改写为固定英文句子（引用推荐值），将该问题的 `consistency.proposed_value` 改为推荐值，并加 `arbitration` 注解；对 `supported_issue_ids` 仅加 `arbitration` 注解（保留原提案）。
  - `unresolved`：对 `issue_ids` 中每个问题加 `arbitration` 注解（不修改 detail/suggestion/proposed）。
  - 最终与 superseded 都按原始 issues 顺序排序返回。
- 之后 `residual_conflicts = build_conflict_groups(final_issues)`（`review_rounds.py:171`）——若仲裁后仍存在不同块/不同推荐值才算残留冲突（`suggested` 通常已统一 proposed_value，因而消失）。

### 4.5 每轮诊断文件与排序（`VERIFIED`）

在 `round_scope(review_round)` 下写出（`pipeline/review/review_rounds.py:172-199`）：

| 文件（相对 `rounds/<round>/`） | 内容 |
| --- | --- |
| `overlay.json` | `{chapter,index,target}` 排序列表（`review_workflow.py:305-315`） |
| `initial/*.json` | 初始 reviewer 请求轨迹（含 messages? 实际 trace 写入 request/response/parsed/error，取决于 trace 调用） |
| `agents/*.json` | evidence/arbiter agent 逐轮轨迹 |
| `fixers/ch{ch}-text{idx}.json` | 每位置 fixer 轨迹 |
| `initial_issues.json` / `dismissed_issues.json` | 本轮所有块初始候选/驳回（`result_snapshots(review_round)`，按 `(review_round, chapter, index)` 排序，`review/run_store.py:161-185`） |
| `pre_arbitration_issues.json` | 归一化后、带轮次前缀 issue_id、仲裁前 |
| `arbitration_superseded_issues.json` | 仲裁改写前的旧行 |
| `final_issues.json` | 仲裁后问题 |
| `residual_conflicts.json` | 仅 `conflict_id`/`consistency_key`/`issue_ids` |
| `conflicts.json` | 组 + 提案 + 仲裁记录（`review_results.conflict_records`，`pipeline/review/review_results.py:87-109`） |
| `patches.json` / `fix_failures.json` | 本轮 fixer 返回的补丁与失败/跳过记录 |
| `summary.json` | 本轮摘要（含 `overlay_digest`、`clean_streak_before/after`、`patch_count`、`termination` 等） |

- 排序：问题归一时间稳定；冲突按 `(first_position, consistency_key)`；最终问题按原顺序；并行 chunk 结果按作业位置；fixer 按 `(chapter,index)` 排序（270）；仲裁结果按组位置。**例外**：agent/evidence 事件由工作线程经 `ReviewRunStore.log_event` 按完成顺序追加（有锁但非书序）；只有 `ReviewChunkService` 的缓冲事件被排序后写入（`review_chunks.py:458-468`）。`ReviewRunStore` 的 `event` `seq` 在单实例内递增，但多实例不共享（见 §8.5）。
- 最终 `rounds/final/` 在 `write_completed` 中写入（`pipeline/review/review_results.py:181-256`）：`initial_issues.json`、`dismissed_issues.json`、`pre_arbitration_issues.json`、`arbitration_superseded_issues.json`、`residual_conflicts.json`、`conflicts.json`、`patch-history.json`、`not_rereported_patches.json`、`unresolved_issues.json`、`fix_failures.json`、`rounds.json`、`shadow_targets.json`、`glossary_alerts.json`、`summary.json`。`glossary_alerts()` 是从 `chunks/*.json` 的 `glossary_alerts` 去重重建（键 `(chapter,index,term,note)`，`review/run_store.py:337-346`），保证恢复后仍完整。

---

## 5. 修复轮（影子修订）

### 5.1 `propose_review_patches`（`VERIFIED`）

`ReviewRoundService.propose_review_patches`（`pipeline/review/review_rounds.py:209-431`）：

- 遍历 `round_result.issues`：
  - `chapter`/`index` 非 bool/int 或 `issue_id` 非字符串 → `skipped`，`reason="invalid_issue_location"`（230-244）；
  - `arbitration.status == "unresolved"` → skipped `unresolved_consistency_conflict`（245-256）；
  - `review_agent_loop` 开启且 `agent_fallback` 为真 → skipped `unverified_agent_fallback`（257-267）；
  - 其余按 `(chapter, index)` 分组（268）。
- `jobs = sorted(grouped.items())`；若无 job 返回 `([], skipped)`（270-272）。修复进度标签 `progress.stage.shadowRevision:{fix_round}`。
- 每个 job（可能在线程池 worker 中执行，`workers=min(max(1, review_concurrency), len(jobs))`，串行或并行，400-422）：
  - `evidence.segment_ref(chapter, index)`；缺失返回 `segment_not_found` 失败记录（285-293）；
  - `evidence.segment_context({"chapter":..., "index":..., "before":4, "after":4})`；`nearby_pairs` 取上下文中 `ref != segment.ref` 的 `(source, target)`；`relevant_terms = GlossaryStore.terms_in(all_terms, context_source or segment.source)`（294-314）；
  - **fixer 轨迹复用**（315-339）：路径 `fixers/ch{chapter}-text{index}.json`；仅当 `status=="finished"`，缓存的 `patch` 能构造为 `ProvisionalPatch`，且 `round == review_round`、`segment_ref == segment.ref`、`(chapter,index)` 相同、`before == segment.target`、`before_hash == Reviser.target_hash(segment.target)`、所有 `issue_ids` 为字符串且集合等于当前 job 的 issue id 集合、`after` 是非空字符串、`status == "provisional"` 时直接复用；否则重跑。
  - 写 `running` 轨迹；`record` 回调每次把事件（如 `request`/`response`/`parsed`/`error`）写回轨迹（340-351）。
  - `fixer = Reviser.from_config(client, config)`（默认 `operation="review.fix"`），调用 `fixer.propose(review_round, segment.ref, chapter, index, segment.source, segment.target, issues, style=..., book_synopsis=..., chapter_digest=evidence.chapter_digests.get(chapter,""), relevant_glossary=relevant_terms, nearby_pairs=nearby_pairs, trace=record, object_contexts=... if any)`（353-373）。
  - 异常：恢复性 provider 中断重新抛出；其余记 `failed` 轨迹与失败记录（含 `ReviewFixerProtocolError` 的原文 reason，其他为 `Type: message`），返回 `(None, failure)`（374-394）。
  - 成功：写 `finished` 轨迹与 `patch.as_dict()`，返回 `(patch, None)`（395-398）。
- 返回 `patches` 与 `[*skipped, *failures]`；记录 `review_fix_round_finished` 事件（425-431）。

### 5.2 `ReviewFixer` 契约与校验（`VERIFIED`）

`steps/agents/review_fixer.py:30-360`：

- `ProvisionalPatch` 字段：`patch_id`、`round`、`segment_ref`、`chapter`、`index`、`before_hash`、`before`、`after`、`issue_ids`、`status="provisional"`（34-62）。
- 输入校验（219-234）：`round_number` 必须为 ≥1 的 int（非 bool）；`segment_ref` 非空字符串（strip 后）；`chapter`/`index` 非负 int；`source` 与 `current_target` 非空字符串；`issues` 非空且逐条校验 `issue_id`/`detail`/`suggestion` 为非空字符串、issue id 不重复、若带 `chapter`/`index` 必须匹配当前段落（147-194）。
- `before_hash = text_hash(current_target)`（`review/models.py:64-66`：UTF-8 SHA-256）。
- 提示：`review_fixer_system`；`review_fixer_user` 含 `style`/`book_synopsis`/`chapter_digest`（空则 `(none)`）、`_glossary_text(relevant_glossary, note_source=source if use_glossary_notes else None)`、`nearby_pairs`（`_nearby_text` 校验每项为 2 元组字符串，空则 `(none)`）、issues JSON、`segment_ref`、`before_hash`、`issue_ids_json`、source、current_target（235-269）；追加只读对象上下文（269）。
- 调用 `client.complete(..., operation=self.operation, json_mode=True)`（review 中默认 `review.fix`）；`trace` 写 `request`/`response`/`error`/`parsed`（274-307）。
- **严格 JSON 校验**：`parse_json_result`；`safe_for_complete_payload` 必须为真（否则 `unsafe_json_repair`）；顶层必须是 dict；顶层字段集合必须**恰好**为 `{segment_ref, before_hash, issue_ids, replacement, complete}`（`_OUTPUT_FIELDS`，21-27、312-313）；`complete is True`；`segment_ref` 与 `before_hash` 匹配；`issue_ids` 必须是无重复字符串列表且集合等于输入 issue ids；`replacement` 非空字符串，strip 后不得等于 `current_target.strip()`（否则 `unchanged_replacement`）；`_dialogue_quote_pairs(replacement) >= min(_dialogue_quote_pairs(source), _dialogue_quote_pairs(current_target))`（否则 `dropped_dialogue_quotes`）；`_dialogue_quote_pairs` 计数 `"` 的对数加 `“”`、`「」` 最小成对数（65-71、312-342）。
- `patch_id = f"patch-r{round:02d}-{text_hash(payload)[:16]}"`，payload 由 round、segment_ref、before_hash、after、issue_ids 的 `json.dumps(sort_keys,separators)` 组成（74-95）；因此相同输入+输出产生相同补丁 id，补丁 id 同时进入 `after_fix` 的 supersede 记录。
- 模型不能自行发布补丁：函数只返回 `ProvisionalPatch`；落盘与覆盖由 `ReviewSessionState` 和后续 Review 轮处理。

### 5.3 `prepare_fix` 与 `after_fix`（`VERIFIED`）

`ReviewSessionState.prepare_fix`（`review/session.py:265-344`）：

- 把本轮 `failures` 附加 `review_round` 加入 `fix_failures`；把本轮失败与上一轮失败（通过 `register_blocked(latest.issues, ...)`）按 issue_key 记入 `blocked_issues`。
- 无任何补丁 → `termination="no_progress"`，返回 `None`；`round_summary` 写入 `fix_failure_count`、`blocked_issue_count`、`termination`。
- 有补丁：对每个 patch 校验 `current_targets.get(location)` 非 `None` 且 `text_hash(current) == patch.before_hash`，否则追加 `failed(reason="before_hash_changed")` 到 `fix_failures`/`failures` 并 `register_blocked`；通过的加入 `candidate_overrides`（在现有 `target_overrides` 基础上按位置覆盖）与 `applicable`。
- `candidate_digest = review_overlay_digest(loaded, candidate_overrides)`；返回 `ReviewFixPlan(patches, failures, applicable, candidate_overrides, candidate_digest, issue_keys_by_id)`。

`ReviewSessionState.after_fix`（`review/session.py:346-396`）：

- 若无 `applicable` 或 `candidate_digest == overlay_digest`（当前影子摘要）→ `termination="no_progress"`，返回 `False`。
- 若 `candidate_digest ∈ seen_overlays` → `termination="cycle_detected"`，每个 applicable patch 记为 `rejected_cycle` 行（带 `issue_keys`），不更新 `target_overrides`，返回 `False`。
- 否则：`fix_rounds += 1`；对每个位置，把旧 `active_patches[location]["status"]="superseded"`、`superseded_by=patch.patch_id`；新记录加 `issue_keys`（按 issue id 映射），写入 `patch_records`、`active_patches[location]`；`target_overrides = candidate_overrides`；`seen_overlays.add(candidate_digest)`；`round_summary["fix_round"] = fix_rounds`；返回 `True`。

`after_scan` 对旧补丁的记账（`review/session.py:199-219`）：只处理 `round < review_round` 的 `active_patches`：根据当前轮问题 key 集合，`rereported = covered ∩ current`，`not_rereported = covered - current`；对 `not_rereported` 的 issue_key 从 `blocked_issues` 移除；写 `rereported_issue_keys`/`not_rereported_issue_keys`；若仍有 `rereported` → `status="needs_revision"`、`failed_review_round`；否则 `status="not_rereported"`（并记录 `not_rereported_in_round`）。注意 `not_rereported` 仅表示“后续轮未再报告”，不等价于证据证明修复正确；`write_completed` 把它作为观察记录写入 `not_rereported_patches.json`（`VERIFIED` 文档契约与代码一致）。

### 5.4 影子不变量（`VERIFIED`）

- `state.target_overrides` 是 Review 内唯一文本覆盖；`BookEvidenceIndex` 在构造时用 `target_overrides` 替换 `SegmentRef.target`，并标 `target_origin="shadow_override"`、附 `baseline_target`（`review/evidence.py:60-79`；`review/models.py:122-144`）。每个轮的 `BookEvidenceIndex` 用同一轮的 `state.target_overrides` 构建，所以盲审看到的是上一轮接受的影子文本，看不到旧问题描述（`review_rounds.py:61-69` 说明 + `review_workflow.py:290-298`）。
- 正式章节在 Review 引擎期间只读：`ReviewService` 不调用 `save_chapter`/`save_manifest`；`write_completed` 只通过 `ReviewRunStore.finish` 写 `result.json`（`pipeline/review/review_results.py:257-264`）；`write_partial` 只写 Review 目录（267-317）。
- 正式术语库只读：`ReviewService.session_terms` 是 `store.all_terms()` 的列表快照（`review_workflow.py:58-60`）；Review 代码不调用 `upsert_term`/`resolve_term`；`BookEvidenceIndex` 只读解析术语。
- **Review/发布边界**：Review 能改的只有 `reviews/<id>/` 下的产物和 `target_overrides`；它不改章节 `meta`、不写注释位置、不改 manifest 标题、不写术语库。

---

## 6. Review Autofix 发布路径（可选）

> 默认 `pipeline.review_autofix=true`（`config.py:207`）。本服务与 Review 引擎分离：`_run_review_locked` 先 `resume_pending`，再 `run_session`，最后仅在开关为真时 `ReviewAutofixService.run`。`run()` 自身也二次检查该开关（`pipeline/autofix/review_autofix.py:98-99`）。

### 6.1 恢复优先级与整体流程（`VERIFIED`）

`ReviewAutofixService.resume_pending`（`pipeline/autofix/review_autofix.py:55-87`）：

- 按 `ReviewRunStore.list_review_ids(store)` 从新到旧遍历 `review-*` 目录（`os.path.join(store.reviews_dir, name)`）；读取 `result.json`；缺结果则跳过。
- 读取 `autofix/index.json`；**若最新有效结果没有索引** → 返回 `None`（走正常 Review/计划路径；**不会**回退去发布更旧目录的残留索引）。
- `index.status == "applying"` → 重新 `open_existing`，记录 `review_autofix_resumed`，调用 `_apply_index`（内部 `publisher.apply` → flush → `publisher.finish`）。
- `status ∈ {completed, partial}` 且 `result.get("autofix")` 不是 dict → `publisher.finish` 补写摘要。
- `status ∈ {completed, partial}` 且已有 `result.autofix` → 返回 `None`（最新已完成，不再回看更旧目录）。
- 遇到没有索引的最新目录时返回 `None`，即使更旧目录有未完成索引（设计选择，与 `docs/development/pipeline.md` “interrupted committed publication index takes priority”仅在“最新目录”范围内成立；`UNKNOWN`/风险见 §8.5）。

`_run`（`pipeline/autofix/review_autofix.py:106-159`）：

1. 打开当前 `outcome.run_dir` 的 `ReviewRunStore`；`validate_usage(debug.load_usage())`。
2. 若已有 `autofix/index.json`：`applying` → `_apply_index`；`completed|partial` → `finish`；否则继续。
3. `prepare_identity(debug, llm_config)`（`pipeline/autofix/autofix_plan.py:15-24`）：计算 `inference_snapshot(llm_config, ("autofix.verify","autofix.fix"))`；若既有 `autofix/plan.json` 的 `inference` 不同，抛 `ValueError("Autofix planning models changed. Restore the prior routes to finish this review.")`；否则写 `autofix/plan.json = {"inference": inference}`。
4. 读 manifest，按章节索引整数加载全部章节；调用 `AutofixCandidateService.prepare(...)`（传入 `analysis`、`outcome`、`all_terms`、`debug`、`annotation_context_registry=store.load_annotation_contexts()`）。
5. `save_plan(...)` 写 `autofix/index.json(status="applying")`；`_save_usage_delta(scope="review_autofix_agent")`；`_apply_index`。

### 6.2 候选准备、验证、fixer 轨迹（`VERIFIED`）

`AutofixCandidateService.prepare`（`pipeline/autofix/autofix_candidates.py:38-283`）：

- **先叠加全部 `outcome.changes`**（按 `(chapter,index)` 排序）：`suggested_target` 必须为非空字符串且位置有效，否则记录 `origin="change"`, `status="failed"`, `reason="invalid_change"`；有效时 `before = overrides.get(location, segment.target or "")`；`after == before` 记 `status="not_applied_no_net_change"`, `reason="unchanged_target"`，不写入 `overrides`；否则记 `planned` 并 `overrides[location]=after`。这里 `before` 表示“在前序变化叠加后的工作文本”，而非一定是正式基线（`save_plan` 才把 `before` 设为正式 `segment.target or ""`）。
- 以这些 `overrides` 构建新的 `BookEvidenceIndex`（`target_overrides=overrides`），供本轮验证与 fixer 看到完整 Autofix 工作文本（116-123）。
- 读取未解决问题：`debug.load_json("rounds/final/unresolved_issues.json")`，非列表时回退 `outcome.issues`；位置无效的问题记 `origin="final_issue_fix"`, `status="failed"`, `reason="invalid_issue_location"` 并带 `related_issues`；其余按 `(chapter,index)` 分组（124-153）。
- 对每个问题位置组调用 `AutofixVerification.fix_job(job)`，线程数 `min(max(1, review_concurrency), len(jobs))`，按位置保序（155-189）。
- 汇总 `fixed`（191-280）：
  - `before` 取 `evidence.segment_ref(*location).target`（此时工作文本）；
  - `dismissed` 非空 → 记录 `origin="final_issue_review"`, `status="dismissed"`, `reason="dismissed_by_review_agent_loop"`, `artifacts=["agents/r{fixer_round}-chunk-ch{ch}-base{idx}-n1.json"]`；若 `fixed_result.status=="dismissed"`（没有验证通过的问题）则结束该位置；
  - 无 patch（验证通过但 fixer 失败/未执行）→ `origin="final_issue_fix"`, `status="failed"`, `reason=reason or "review_fixer_failed"`, `related_issues=verified_issues or location_issues`, `artifacts=[agent_artifact, fixer_artifact(如有验证通过的问题)]`；
  - 有 patch → `origin="final_issue_fix"`, `status="planned"`, `reason="confirmed_by_review_agent_loop"`, `evidence_refs`（来自 verified issues 的 `evidence_refs`）, `related_issues=verified_issues`, `artifacts=[agent_artifact, fixer_artifact]`；`overrides[location] = patch.after`。
- `candidates.issue_group_count = len(jobs)`。

`AutofixVerification.fix_job`（`pipeline/autofix/autofix_verification.py:50-283`）：

- `fixer_round = max(1, int(outcome.result.summary.review_round_count or 0) + 1)`（构造函数 45-48）；`reviewer = EvidenceReviewer.from_config(client, config, operation="autofix.verify")`；`fixer = Reviser.from_config(..., operation="autofix.fix")`（40-41）。
- 取当前段；把该位置所有问题 `index=0` 本地化，构造 `candidate_id = review_candidate_id(chapter, index, ordinal, fixer_round)` 的映射（67-71）。
- 调 `reviewer.review_chunk(evidence, ReviewTraceStore(debug), chapter=location[0], chunk_base=location[1], sources=[segment.source], targets=[segment.target], initial_issues=localized, review_round=fixer_round)`（72-81）。
  - 若 `fallback_reason` 非空 → 返回 `status="failed"`, `reason=f"review_agent_fallback:{fallback_reason}"`, 无 patch（82-91）。即回退时该位置的最终问题保持不变，不被自动修复。
  - 对返回的 verified issues：按 `candidate_id` 回查原始 issue 的 `issue_id`/`issue_key`（原始无 `issue_id` 时回退 `issue_key`/candidate_id）；agent 新增且无 candidate 对应的问题用 `sha256([chapter,index,type,detail,suggestion,ordinal])[:16]` 合成 `autofix-agent-<hex>` 作为 issue id/key；写回 `chapter`/`index`（94-126）。
  - dismissed：按 candidate_id 映射回原 issue 信息；找不到原候选则忽略（128-144）。
  - 无任何 verified → 返回 `status="dismissed"`, `reason="all_issues_dismissed"`（145-154）。
- 通过验证后：取 `segment_context(before=4, after=4)`、`nearby_pairs`（排除当前段）、`relevant_terms`（含上下文 source 或当前 source 的术语）、`object_contexts = evidence.object_contexts(*location)`、`reference_digest = text_hash(Reviewer.reference_prompt(object_contexts))`（如提示非空）（156-179）。
- **fixer 轨迹缓存**：路径 `autofix/fixers/ch{chapter}-text{text_index}.json`；若已有轨迹是 dict 且 `object_references_sha256 == reference_digest`（或两者均缺失）：
  - `status=="finished"` 且 `patch` 为 dict → 尝试构造 `ProvisionalPatch`（逐字段强转类型，缺键/类型错则失败），成功则直接返回 `status="fixed"` 和缓存补丁（182-211）；
  - `status=="failed"` → 返回 `status="failed"`, `reason=缓存 error.message 或 "cached_fixer_failure"`（212-222）。
  - **与 review 轮 fixer 缓存的差异**：这里不比较 `fixer_round`、问题 id 集合、`before_hash`/before 文本，只比较对象引用摘要与状态；`verified` 结果仍来自本次 live evidence loop（缓存命中时返回当前的 `verified`/`dismissed`，补丁是旧轨迹里的 patch）（`VERIFIED`；一致性风险见 §8.2）。
- 否则写 `running` 轨迹（若有 `reference_digest` 则写入 `object_references_sha256`）；调用 `fixer.propose(fixer_round, segment.ref, ch, idx, segment.source, segment.target, verified, style, book_synopsis, chapter_digest, relevant_glossary, nearby_pairs, trace=record, object_contexts=...)`；恢复性 provider 中断重新抛出；其他异常写 `failed` 轨迹并返回 `status="failed"`（223-271）；成功写 `finished` 轨迹与 `patch.as_dict()`，返回 `status="fixed"`（272-283）。

### 6.3 `save_plan` / `autofix/index.json` 结构（`VERIFIED`）

`pipeline/autofix/autofix_plan.py:27-78` 写入 `autofix/index.json`（在任意正式章节修改之前，且在 `_apply_index` 之前）：

```
{
  "version": 1,
  "inference": {"autofix.verify": {...}, "autofix.fix": {...}},
  "review_id": <review-id>,
  "status": "applying",
  "reviewed_content_digest": <outcome.result.reviewed_content_digest>,
  "records": [AutofixRecord...],          # 见下
  "locations": [PublishLocation...]       # 由 candidates.overrides 排序生成
}
```

- `AutofixRecord`（`review/autofix_models.py:11-33`、`AutofixCandidates.add` 66-111）：`record_id="autofix-00001..."`、`chapter`、`index`、`segment_ref`、`origin ∈ {change, final_issue_fix, final_issue_review}`、`before`、`before_hash`、`after`/`after_hash`（无则 `None`）、`issue_keys`/`issue_ids`（排序去重）、`review_result`、`status ∈ {planned, failed, dismissed, not_applied_no_net_change, applied, not_applied, ...}`；可选 `reason`、`evidence_refs`、`source_change`、`related_issues`、`artifacts`。
- `PublishLocation`（`review/autofix_models.py:35-45`）：`chapter`、`index`、`segment_ref = ch{ch}:text{idx}:seg{seg.index}`、`before = formal segment.target or ""`、`before_hash = text_hash(before)`、`target`、`target_hash = text_hash(target)`、`record_ids = [status=="planned" 的记录 id]`、`status="pending"`、`alignment_status="pending"`。
- `locations` 只针对 `candidates.overrides` 中的位置生成（即包括 `change` 的净变更与 `final_issue_fix` 的补丁）；`not_applied_no_net_change` 的 change 不在 `overrides` 中，因此不会产生 location（其 record 仍为 `not_applied_no_net_change`）。`record_ids` 可能为空（若该位置来自 `change`，`origin="change"` 的 record 状态为 `planned`，会包含；`planned` 过滤按 `status=="planned"`）。
- 写索引后记录 `review_autofix_planned(record_count, location_count, issue_group_count)` 事件（72-77）。

### 6.4 `AutofixPublisher.apply`、索引状态与 `finish`（`VERIFIED`）

`pipeline/autofix/autofix_publish.py:23-133`：

1. 取索引 `locations` 中的 dict 行，按有效 `chapter` 整数分组（`integer_index` 排除 bool）。
2. 对每章按章节号升序：`chapter = store.load_chapter(chapter_index)`；`segments = chapter.text_segments`；本章 locations 按 `index` 升序（46-51）。
3. 每个 location 行：
   - 无效行（`index` 非 int/bool、越界、`target`/`before` 非字符串）→ `row["status"]="failed"`, `reason="invalid_index_location"`，`done += 1`，continue（58-68）。
   - `current = segment.target or ""`；
   - 若 `current == target`：`status="no_net_change"`（当 `current == before`）否则 `"applied"`；且若 `current != before` 且 `alignment_status != "completed"`，把 `text_index` 计入 `applied_positions`（用于对齐刷新）（70-74）。
   - 否则若 `current == before and text_hash(current) == row["before_hash"]`：写 `segment.target = target`；`status="applied"`；计入 `applied_positions`；`chapter_changed=True`（75-79）。
   - 否则：`status="failed"`, `reason="formal_target_changed"`, `actual_hash=text_hash(current)`（80-83）。
   - `done += 1`，进度回调（84-86）。
4. 若本章有任何 `chapter_changed`：`store.save_chapter(chapter)`（87-88）。
5. 对 `sorted(set(applied_positions))`：跳过 `status=="failed"` 或 `alignment_status=="completed"`；否则调 `AnnotationService.align_annotations_after_batch(chapter_index, chapter, text_index, 1, store, segments=segments)` 与 `DocxStyleService.align_styles_after_batch(...)`，并把 `row["alignment_status"]="completed"`（90-111）。注意对齐失败会从这些调用中抛出，索引此时尚未写下该章的 `alignment_status`（但之前的状态/行变更仍在内存中，重启后 `apply` 可从索引重新推导）。
6. 每章结束后立即写 `autofix/index.json`（112）。因此中断后索引为 `applying`，已写章节行是 `applied`/`no_net_change`/`failed`，重启 `apply` 时已完成的行按 `current == target` 识别为 `no_net_change`/`applied`（幂等），不重复写文本。
7. 所有章节处理完后：`location_status = {(chapter,index): status}`；对 `records` 中 `status=="planned"` 的：位置为 `applied` → record `applied`；`no_net_change` → `not_applied_no_net_change`；`failed` → `not_applied`（114-126）。注意这里对位置到 record 的映射按 `(chapter,index)`，同一位置多个 planned record 共享位置状态。
8. `has_failures`：任一 record 为 `failed`/`not_applied` 或任一 location 为 `failed` → `index.status="partial"`，否则 `"completed"`；再写索引（128-133）。

`AutofixPublisher.finish`（`autofix/autofix_publish.py:135-203`）：

- 从 index 统计：`applied_segment_count = len(locations with status=="applied")`、`applied_change_count = record(origin=="change", status=="applied")`、`applied_issue_fix_count = record(origin=="final_issue_fix", status=="applied")`、`failed_issue_count = Σ max(1, len(issue_ids))`（对 `origin=="final_issue_fix"` 且 `status ∈ {failed, not_applied}`）、`failed_record_count`（所有 `failed`/`not_applied`）。
- 构造 `autofix` dict：`enabled=True`, `status=index.status`（默认 partial）, `index="autofix/index.json"`, 上述计数。
- **幂等**：若 `result.autofix` 已是 dict 且 `index=="autofix/index.json"`、`status` 相同，则直接返回 `ReviewOutcome`，不重写 `result.json`、不记事件（174-183）。注意它不比较计数；相同状态但计数不同不会刷新。
- 否则更新 `result.summary` 中 `autofix_applied_segment_count`/`autofix_failed_issue_count`，写 `result["autofix"]`，重写 `result.json`，记录 Review 事件 `review_autofix_finished` 和整书事件 `review_autofix_finished`，返回 `ReviewOutcome`（184-203）。

**失败模式汇总**（`VERIFIED` 来源）：

| 阶段 | 情况 | 处理/状态 |
| --- | --- | --- |
| candidate | `change` 位置/内容无效 | record `failed/invalid_change` |
| candidate | change 与叠加后 before 相同 | record `not_applied_no_net_change/unchanged_target` |
| candidate | 问题位置越界/解析失败 | record `failed/invalid_issue_location` |
| verify | evidence loop 回退 | 该位置 record `failed/review_agent_fallback:<reason>`，不产生 patch |
| verify | 所有问题被驳回 | record `dismissed/all_issues_dismissed`（无 patch） |
| fixer | 协议/模型失败（非恢复性） | record `failed`（reason 为协议原文或 `Type: message`）；`autofix/fixers/*.json` 为 `failed`，后续重跑会复用该失败 |
| plan→apply | 计划后正式 target 被改动 | 行 `failed/formal_target_changed` + `actual_hash`；record `not_applied`；索引 `partial` |
| plan→apply | 行格式非法 | 行 `failed/invalid_index_location`；索引 `partial` |
| apply | 行已应用/无净变化 | `applied`/`no_net_change`；不重复写入 |
| 恢复 | 计划模型/路由改变 | `prepare_identity` 抛错，拒绝继续 |
| 恢复 | 最新目录已完成/部分且 `result.autofix` 存在 | `resume_pending` 返回 None（不发布更旧索引） |

---

## 7. 持久化布局与状态转换

`ReviewRunStore`（`review/run_store.py:17-485`）在 `<book_run>/reviews/<review_id>/` 下，`review_id = review-<YYYYMMDD-HHMMSS-ffffff>[-NN]`（`__init__` 20-36）。它默认使用 `FileArtifacts(book_run_dir)`，通过 `storage` 注入 `ArtifactStorage`；`path()`（65-69）在 `_active_round` 非空时给相对路径加 `rounds/{round:03d}/` 前缀，`round_scope` 不可嵌套（71-80）。`_from_existing`/`open_existing`（454-485）为同一目录创建新实例，事件序号从 `events.jsonl` 的已有 `seq` 恢复（468-471）。

| 路径（相对 `reviews/<review_id>/`） | 写入者 | 作用 |
| --- | --- | --- |
| `created.json` | `ReviewRunStore.__init__` | `{"created_at": ISO}`（31-34） |
| `result.json` | `ReviewRunStore.start/finish/mark_interrupted`、Autofix `finish` | 状态、摘要、公开 `issues`/`changes`、错误、`autofix` 摘要 |
| `rounds/metadata.json` | `start`（仅首次） | 书信息、`config`、`glossary_fingerprint`、`reviewed_content_digest` |
| `events.jsonl` | `ReviewRunStore.log_event` | 追加记录 `{seq, ts, event, ...}`，活动 round 自动加 `review_round`（92-104） |
| `usage.json` | `UsageCoordinator` 经 `ReviewRunStore.save_usage/load_usage` | 该 Review 的 token 账本；`save_usage` 先 `merge_usage_summaries(existing, usage)` 再原子写并记录 `review_usage_recorded`（318-327） |
| `checkpoint.json` | `ReviewCheckpoint.save` | 见 §3.4 |
| `rounds/<N>/...` | 回合作用域内 `write_json` | 见 §4.5 |
| `chunks/<chunk_id>.json` | `mark_chunk_done`（非 round 作用域） | chunk 缓存 |
| `rounds/<N>/initial/*.json` | `ReviewChunkService.review_once` | 初始 reviewer 轨迹 |
| `rounds/<N>/agents/*.json` | `ReviewActionLoop`（经 `ReviewTraceStore`） | evidence/arbiter 轨迹 |
| `rounds/<N>/fixers/ch*-text*.json` | `ReviewRoundService.propose_review_patches` | Review 修复轨迹 |
| `rounds/final/*.json` | `review_results.write_completed/write_partial` | 最终/部分诊断与摘要；见 §4.5 |
| `autofix/plan.json` | `prepare_identity` | `{"inference": snapshot}` |
| `autofix/index.json` | `save_plan`、`AutofixPublisher.apply` | 发布索引；状态 `applying` → `completed`/`partial` |
| `autofix/fixers/ch*-text*.json` | `AutofixVerification.fix_job` | Autofix fixer 轨迹（根目录，不在 `rounds/N` 下；无 round_scope） |

**主要状态转换**（`result.json.status`）：`running`（新建/恢复）→ `completed`（`finish`）| `interrupted`（`mark_interrupted`：非 Exception 或可恢复 provider 中断）| `failed`（`finish(status="failed", termination="error")` 由 `write_partial(resumable=False)` 调用）。`interrupted` 与 `failed` 均可被 `find_resumable` 选取；`completed` 仅参与跳过判断。`usage.json` 的合并语义由 `UsageCoordinator.flush` 负责；Review 内 `save_review_usage` 只在 chunk 完成/轮次扫描后/完成/异常路径调用（`review_workflow.py:265-270` 等）。

---

## 8. 边界、重复逻辑、风险

### 8.1 翻译侧 vs 审校侧职责（`VERIFIED`）

- 翻译侧：`TranslationService`（`pipeline/translate/translation.py`）生成正式 `target`、写 `target_before_polish`、执行注释/DOCX 对齐、术语抽取与可选术语笔记；`PreparationService` 负责分析/摘要/梗概；`TitleTranslationService` 负责标题/书名/主题翻译并（EPUB）将 TOC 词条写入术语库。
- 审校侧：只读取正式章节/`analysis`/术语/注释上下文，产出 `reviews/<id>/`；可在 `target_overrides` 上模拟修订并盲审；不写正式状态。`review_results` 只做投影（`net_changes`、`project_issues`、`conflict_records`、`unresolved_conflict_records`）。
- 发布侧：只有 `ReviewAutofixService` + `AutofixPublisher` 写正式章节；其输入是 Review 的 `result`/`unresolved_issues.json`/术语/注释上下文，不写 manifest 或术语库（`VERIFIED`；`autofix_publish.py` 只调用 `save_chapter` 和对齐服务；`autofix_candidates/verification` 不调用 glossary 写接口）。

### 8.2 重复或分叉的逻辑（`VERIFIED` 代码事实）

1. **fixer job 准备重复**：`ReviewRoundService.propose_review_patches` 内的 `propose`（`review_rounds.py:281-398`）与 `AutofixVerification.fix_job`（`autofix_verification.py:50-283`）都实现“取邻域 4+4 上下文 → nearby_pairs → terms_in → trace 缓存 → Reviser.propose → 异常转 failed”的流程，但差异明显：
   - trace 路径：`fixers/...`（round 作用域）vs `autofix/fixers/...`；
   - 缓存校验：Review 校验 round/ref/位置/before/hash/issue 集合/after 非空/status；Autofix 只校验 `object_references_sha256` 和状态/可构造补丁；
   - review 失败/跳过原因集合与 Autofix 的 `origin`/`status` 记录模型不同；
   - 复用 `Reviser.propose` 与 `ReviewFixer.propose` 的校验保持一致，但 issue id 映射与 `autofix-agent-<hash>` 合成只在 Autofix 存在。
2. **JSON 校验策略不一致**：Review 的 `Reviewer.review_result`、`ReviewFixer.propose`、`ReviewActionLoop`、`GlossaryExtractor._history_mappings` 用 `parse_json_result` 并要求 `safe_for_complete_payload`（拒绝结构性修复）；翻译/润色/标题/分析/术语抽取使用 `parse_json_loose`/`Agent._complete_json_turn`，接受结构性 `json_repair`（`steps/agents/base.py:104-118`；`steps/agents/reviewer.py:145-162`；`review_actions.py:272-301`；`review_fixer.py:294-309`；`glossary_extractor.py:222-232`）。因此同一 provider 异常可能被 Review 判为协议失败/拆分，而翻译侧接受修复后的数组。
3. **审查配置身份手工拼装**：`_review_config_snapshot` 以 dict 字面量列出字段并硬编码 `"full"`/`"ja"`，没有版本字段；分析/摘要/梗概/精度/术语历史各自以 `content_hash([...])` 构造身份（`preparation.py:254-266`；`book_understanding.py:163-165, 92-104`；`precision.py:192-207`；`glossary_extractor.py:196-203`），且 `ProviderConfig` 的序列化被直接用于部分缓存键（`preparation.py:262`；`glossary_extractor.py:200`），改动序列化会改变缓存身份。
4. **问题状态与阻塞簿记重复**：`effective_issues` 与 `register_blocked`、`prepare_fix` 中的哈希失败追加存在多条路径；`fix_failures` 与 `blocked_issues` 需保持同步（`prepare_fix` 同时 append `fix_failures` 与调用 `register_blocked`）。
5. **chunk id 编解码分散**：`review_chunks.py` 生成 `r{round}-ch{ch}-base{base}-n{len}`，`run_store.rebuild_snapshots_from_chunks`（`review/run_store.py:348-395`）和 `try_cached_subchunks` 各自解析/拼接同一格式；`review_results.unresolved_fallback_count` 以 `_chunk_id` 作为回退块去重键。

### 8.3 发现到源段的可追溯性（`VERIFIED`）

- 每个问题带 `chapter`、`index`（章节内 `text_segments` 下标）、`issue_id`、`issue_key`，以及（经 agent loop 后）`evidence_refs`（`ch{ch}:text{idx}:seg{segIndex}` 与 `glossary:<hash>`/`book:<section>`）。`normalize_review_issues` 不强制保留 `evidence_refs`，而 `ReviewAgentLoop` 确认的初始问题自动包含当前段 ref（`review_loop.py:128-134`），新增问题也自动并入当前段 ref（`issue_refs`）。
- `review/presentation.py:review_items`（34-168）按 issue key 把 `result.issues` 与 `rounds/final/unresolved_issues.json` 详情、`changes`、Autofix `records` 连接起来；`location()` 把 `(chapter,text_index)` 解析为当前章节的 `segment_index`、`source`、`current_target`，并说明这些摘录是**当前章节数据**而非历史快照（34-39）；`evidence` 只接受形如 `ch(\d+):text(\d+):seg(\d+)` 的 ref，并且要求该段当前 `segment.index` 与 ref 中的 seg 匹配（103-105）。
- **局限**：没有保存“审校时该段落的源/译原文快照”，只有内容摘要绑定整次 Review；若章节在 Review 后变化，展示层读到的是最新正文（`presentation.py:37-39` 注释明示）。`Text_index` 与 `segment.index` 不同：Review 内部用 `text_segments` 下标，展示层用 `segment.index` 定位评论。`ReviewAutofix` 的索引按 `(chapter, text_index)` 存位置，如果章节前面插件/删除段，后期发布可能把补丁应用到错误位置（依赖 `before`/`before_hash` 检查兜底：只有当前文本等于 `before` 才写，否则失败；`VERIFIED` 代码逻辑，`INFERRED` 风险）。`changed_since_snapshot` 等 `Finding` 字段用于编辑工作台（`editing/review.py:84-86`）。

### 8.4 防护机制与未保证事项

**已有防护（`VERIFIED`）**：

- 整书 `done` 门槛；内容摘要 + 配置/引导 + 术语指纹绑定复用/恢复；Autofix 以索引先写、`before_hash` 乐观校验、`apply` 幂等推导状态、`inference` 变更拒绝继续。
- 评审输出严格校验（段数回执、`complete`、枚举、字段、JSON 安全修复）；证据 ref 白名单；证据结果 64KB / 批次 128KB 上限；工具输入范围限制；四个证据工具均为只读。
- fixer 严格字段集、段落 ref/hash 匹配、issue id 精确集合、非空且变化、对话引号数量下限；`prepare_fix` 的 before_hash 复查；`seen_overlays` 防环；`blocked_issues` 防止失败问题被后续“干净”结果抹掉；`agent_fallback` 问题被标记并在修复轮跳过（但仍报告）。
- 仲裁服务端重算 supported/rejected，禁止模型直接给 id；推荐值必须在原提案内；payload 上限（32 提案 / 96KB）。
- 评分/模型调用限流、重试、用量账本由 `llm/` 层与 `UsageCoordinator` 负责（不在本文展开）。

**未保证（`VERIFIED` 层面是“没有这样的代码”，不是“已经验证失败”）**：

- 评审/证据/仲裁/修复均依赖模型输出；无黄金评测、无人工语义真值比对、无自动质量分数。审校可能漏报或误报；`clean_confirmed` 只代表模型连续 N 轮未报告可修复问题。
- 英文契约/提示要求（“逐段、不合并、不遗漏”）不能由程序证明语义保真；只有结构和少数启发式（引号数、非空、段数）校验。
- Review 只扫描章节的 `text_segments`（`ReviewRoundService` 遍历 `chapter.text_segments`）；**不审校**标题翻译、`book_title_translated`、`epub_subjects_translated`、术语库本身、注释位置或导出排版。
- `ReviewAutofix` 的候选 `change` 来自 `outcome.changes`，其中 `review_result` 的状态可以是 `provisional`/`not_rereported` 等；`AutofixCandidateService` 注释明确“does not apply another review_result filter”并“retain original status values”（`autofix_candidates.py:55-56`），因此连未在最终轮被再次报告的补丁（`not_rereported`）也会被叠加为候选；是否发布由后续验证/fixer 决定（`VERIFIED`；属于设计取向，需使用方知晓）。
- `AutofixVerification` 的缓存 fixer 轨迹只按对象引用摘要判断（见 §8.2），在同一 Review 目录中若 `object_references_sha256` 相同而 `fixer_round` 或问题集合变化，可能复用旧补丁（`INFERRED` 风险；缓存路径不含 round）。
- `ReviewRunStore.finish`/`ReviewAutofixService finish` 不重写 metadata，`config_snapshot` 在恢复时依赖旧 metadata；`result.json` 的 `reviewed_content_digest` 在 `finish` 来自内存 `_reviewed_content_digest`（恢复实例在 `start` 中通过参数重新设置，但 `start` 的恢复分支不再次写该字段——实际 `finish` 使用 `_reviewed_content_digest`，恢复时 `_open_session` 以 `start(reviewed_content_digest=...)` 设置，故正确；`VERIFIED` `review/run_store.py:207, 258`）。

### 8.5 已知问题与风险（源码事实 / 推断）

| 项 | 说明 | 证据 / 状态 |
| --- | --- | --- |
| 恢复选择可能选旧审校 | `find_resumable` 按目录名降序取第一个匹配未完成审校，不检查更新的完成/不匹配审校是否应阻止恢复；`failed` 也可恢复，可能复用过时 chunk 缓存 | `review/run_store.py:187-194, 406-441`；`pipeline/review/review_workflow.py:191-221`（`VERIFIED` 逻辑，`INFERRED` 影响） |
| `ReviewRunStore` 锁是实例级的 | `_event_lock`/`_result_lock` 各实例独立；`_from_existing`/`open_existing`、`resume_pending`、`service.run` 会创建新实例指向同一目录；同一目录多实例并发写 `events.jsonl` 时 `seq` 可能重复/竞争 | `review/run_store.py:39-41, 454-485`；`review_autofix.py:66-83`（`VERIFIED` 代码；并发窗口 `INFERRED`） |
| `_active_round` 非线程局部 | 仅普通实例字段；worker 线程调用 `debug.log_event`/写轨迹依赖主线程仍处于 `round_scope`（当前 join 在作用域内，实际安全由调用结构保证而非锁） | `review/run_store.py:44, 65-80`（`VERIFIED`） |
| 事件顺序与按书序不同 | `ReviewActionLoop`/`ReviewTraceStore.log_event` 由 worker 线程完成顺序写入（有锁）；只有 chunk 缓冲事件排序后写 | `steps/agents/review_actions.py:346-360`；`review_chunks.py:33-48, 458-468`（`VERIFIED`） |
| Autofix 整章写回与并发编辑 | `AutofixPublisher.apply` 对每章 `load_chapter` 后整章 `save_chapter`；Web/桌面若只持 `state_lock` 编辑同章其他段，可能被覆盖；`apply` 仅持调用方的书锁 | `autofix_publish.py:46-88`；风险依赖各编辑路径锁约定，`INFERRED`（未在本审计中验证所有路由） |
| Review 与 Autofix 订阅/发布者 | `resume_pending` 只看最新 `review-*` 目录；若最新无索引而更旧有 `applying` 索引，不会收尾旧索引 | `review_autofix.py:62-87`（`VERIFIED` 代码，设计/风险） |
| fixer 失败可复用为永久失败 | Autofix fixer 轨迹 `status=="failed"` 且对象摘要匹配时直接返回失败，不重试；Review 轮 fixer 的失败轨迹不满足 `status=="finished"` 所以会重试 | `autofix_verification.py:212-222`；`review_rounds.py:316-339`（`VERIFIED`） |
| 硬编码 `"ja"`/`"full"` | 缓存身份 vs 实际渲染条件需同步维护，否则旧 Review/Autofix 复用或误失效 | `review_workflow.py:71-72`；`glossary/rendering.py:29`；`review/evidence.py:251`（`VERIFIED` 字面量，风险 `INFERRED`） |
| 独立 Review 与术语只读快照 | `FileStorage.all_terms()` 在尚未打开写连接时走 `GlossaryStore.load_terms_readonly`（复制 db+wal 到临时目录、按文件签名重试最多 5 次）；若已有打开的连接则直接读该连接 | `storage/file.py:237-242`；`glossary/store.py:280-330`（`VERIFIED`） |
| 多阶段锁不连续 | `run_steps` 在 `translate` 与 `review` 之间释放再获取书锁；Review/Autofix 在 `run_review` 中处于一次 `store.lock()` 内 | `pipeline/orchestrator.py:267-311`（`VERIFIED`） |
| 运行参数与缓存身份 | `review_clean_confirmations`/`review_fix_max_rounds` 是 `config_snapshot` 一部分，改变它们会使已完成 Review 不可复用；恢复时更严格/更宽松的轮数上限由 `ReviewCheckpoint.restore` 夹取/丢弃旧扫描处理 | `review_workflow.py:89-93`；`review_checkpoint.py:60-106`（`VERIFIED`） |

---

## 9. 证据表（文件 / 符号 / 要点）

| 证据（相对仓库根） | 符号 / 位置 | 证明的结论 | 标记 |
| --- | --- | --- | --- |
| `packages/core/wenyi_core/pipeline/orchestrator.py:150-191` | `Orchestrator.run_review`, `_run_review_locked` | 书锁内 activate → session_terms → resume_pending → run_session → 可选 autofix | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/review_workflow.py:62-125` | `_review_config_snapshot`, `_review_glossary_fingerprint`, `_review_skip_eligible` | 配置/引导/术语指纹与跳过条件 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/review_workflow.py:133-244` | `ReviewService._open_session` | 全章 done 门槛、content digest、复用/恢复、启动 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/review_workflow.py:246-449` | `ReviewService.run_session` | 轮循环、检查点阶段、终止、失败/中断路径 | `VERIFIED` |
| `packages/core/wenyi_core/review/session.py:26-184` | `review_overlay_digest`, `content_digest`, `ReviewPolicy`, `ReviewSessionState` | 摘要、策略、状态、阻塞问题合并 | `VERIFIED` |
| `packages/core/wenyi_core/review/session.py:186-396` | `after_scan`, `prepare_fix`, `after_fix` | 决策表、哈希复查、无进展/周期检测 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/review_checkpoint.py:47-160` | `ReviewCheckpoint.restore/save` | 检查点字段与恢复、快照重建 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/review_chunks.py:66-469` | `ReviewChunkService.review_chapter` | 预算分块、并发、缓存、影子目标、自适应二分/重试、事件排序 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/review_chunks.py:471-521` | `try_cached_subchunks` | 子块递归缓存与防重复快照 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/reviewer.py:40-252` | `_note_checks`, `Reviewer.review_result`, `_validate_issues` | reviewer 提示、笔记预算、严格输出契约、告警校验 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/review_actions.py:22-389` | `validate_evidence_refs`, `ConversationState`, `ReviewActionLoop.run` | evidence 协议、缓存重放、证据上限、回退 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/review_loop.py:65-266` | `ReviewAgentLoop.review_chunk/validate_final` | 候选决定、新增问题上限/校验、ref 授权、回退保留初始候选 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/review_arbiter.py:38-211` | `ReviewConflictArbiter.arbitrate` | 抽样/大小上限、禁返 ids、推荐值约束、服务端重算、失败 unresolved | `VERIFIED` |
| `packages/core/wenyi_core/review/evidence.py:30-384` | `BookEvidenceIndex` 及 4 个工具、`execute` | 只读证据索引、术语/字面量解析、64KB 上限、ref 收集 | `VERIFIED` |
| `packages/core/wenyi_core/review/conflicts.py:11-173` | `normalize_review_issues`, `build_conflict_groups`, `apply_review_arbitrations` | 问题归一/键/去重、冲突分组条件、仲裁落地 | `VERIFIED` |
| `packages/core/wenyi_core/review/models.py:15-144` | `review_candidate_id`, `ReviewOutcome`, `review_issue_key`, `SegmentRef` | id 格式、稳定 key、ref 与 compact 截断 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/review_rounds.py:49-207` | `ReviewRoundService.review_round` | 章节循环、归一、并行仲裁、诊断写出、排序 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/review_rounds.py:209-431` | `ReviewRoundService.propose_review_patches` | 修复分组/跳过条件、fixer 调用、轨迹缓存、失败记录 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/review_fixer.py:21-360` | `ReviewFixer.propose`, `_patch_id` | 严格字段集/哈希/issue id/非空变化/引号下限、可复现 patch id | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/review_results.py:13-317` | `net_changes`, `project_issues`, `write_completed`, `write_partial` | 最终/部分投影、诊断文件、合并阻塞问题 | `VERIFIED` |
| `packages/core/wenyi_core/review/run_store.py:17-485` | `ReviewRunStore` | 目录分配、事件、快照、检查点、find_resumable | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/autofix/review_autofix.py:31-182` | `ReviewAutofixService` | 恢复优先级、id 校验/计划/发布/用量收尾 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/autofix/autofix_candidates.py:38-283` | `AutofixCandidateService.prepare` | change 叠加、未解决问题验证、记录汇总 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/autofix/autofix_verification.py:50-283` | `AutofixVerification.fix_job` | 验证/映射、对象摘要缓存、fixer 调用与失败 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/autofix/autofix_plan.py:15-78` | `prepare_identity`, `save_plan` | 推断身份检查、先写索引、before/target 哈希 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/autofix/autofix_publish.py:23-203` | `AutofixPublisher.apply/finish` | 乐观检查、整章保存、对齐刷新、状态归并、幂等 finish | `VERIFIED` |
| `packages/core/wenyi_core/review/presentation.py:34-168` | `review_items` | issue→change→publication 连接、当前章节摘录、段索引定位 | `VERIFIED` |

相关测试文件名（未运行）：`packages/core/tests/test_orchestrator_review.py`、`test_review_session.py`、`test_review_checkpoint.py`、`test_review_run_store.py`、`test_review_agent.py`、`test_review_actions.py`、`test_review_evidence.py`、`test_review_arbiter_prompt.py`、`test_review_fixer.py`、`test_review_autofix.py`、`test_review_note_conflicts.py`、`test_review_polish.py`。
