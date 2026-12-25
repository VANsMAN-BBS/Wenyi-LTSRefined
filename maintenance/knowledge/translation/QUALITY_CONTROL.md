# 质量控制（Quality Control）
> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

说明：除特别注明外，源码路径相对仓库根；正文使用 `packages/core/wenyi_core/` 前缀下的相对路径。本文只描述源码中能证实的质量机制；**没有运行任何评测、测试或模型调用**，因此不提供任何质量分数、通过率或效果对比。“缺口”指“没有发现自动校验代码”，不等于“客观质量一定差”。

---

## 1. 总览：四个层次要分开看

Wenyi 的“质量”不是单一模块，而是四类机制叠在一起，可信程度完全不同：

| 层次 | 含义 | 例子 | 能否被程序证明 |
| --- | --- | --- | --- |
| A. 软件强制约束 | 程序在边界上校验并在不满足时拒绝/降级/记账 | JSON 字段/长度/段数校验、`before_hash`、`target_digest`、源哈希检查、模型输出修复策略、锁与检查点 | 是（代码路径可核实；运行时行为依赖执行） |
| B. 提示词/契约请求的模型行为 | 通过 prompt 与固定输出契约要求模型遵循的语义规则 | “不合并/不遗漏/不增译”、术语表统一、风格指南、润色不改事实、审校逐段检查 | 否（只约束“回答什么格式”，不能证明模型遵守语义） |
| C. 模型能力与采样本身 | 模型翻译/审校/仲裁质量，采样轮数（如三次草稿） | 翻译文风、误译识别、冲突仲裁判断 | 否（依赖模型与输入） |
| D. 缺失的自动化质量评估 | 仓库中没有自动可计算的翻译质量指标/评测集门禁 | BLEU/COMET/人工盲评/回归语料评分 | 不存在（`UNKNOWN`/未发现） |

`docs/development/pipeline.md`（“Diagnostics and verification”）明确写道：“Offline checks establish contracts, not model quality. Prompt/terminology/context/Review semantic changes need an explicit quality tradeoff and representative public-domain comparisons before claiming an improvement.” 这印证了 A 与 B/C 的边界（`VERIFIED` 文档主张；未发现自动化质量评测流水线）。

---

## 2. 翻译侧守卫

### 2.1 输入过滤、分批与标注

- **不翻译无语言字符段落**：`Translator._needs_translation` 仅对 `strip()` 后非空且含 `str.isalpha()` 字符的段落请求模型；空段、纯数字/符号/占位符原样复制为译文（`steps/agents/translator.py:29-37, 269-303`，`VERIFIED`）。好处是避免模型返回空串触发对齐失败；副作用是若这些段落本应翻译（极少数），会被静默保留（`INFERRED` 边界）。
- **超长段落切分与合并**：源段落超过 `max_tokens_per_segment` 时在句界切分，翻译后由 `continue_slices`/`join_text` 合并边界；恢复时 `resume_batches` 按“已完成/待翻译”边界重新分组，已完成 `target is not None`（含 `""`）不重译（`pipeline/translate/translation_batch.py:96-117`；`pipeline/translate/translation.py:215-224, 437-439`，`VERIFIED`）。`target is None` 是唯一“待翻译”语义（`AGENTS.md` 不变量）。
- **标注上下文结构校验**：`Translator._validate_annotation_contexts` 要求 `annotation_contexts` 是长度等于源段数的列表，每项为列表、每项为 dict 且有非空字符串 `target_key` 与字符串 `source`；带 `marker` 时必须同时有字符串 `source_offset`；否则抛 `ValueError` 并给出段/项下标（`steps/agents/translator.py:40-88`，`VERIFIED`）。这只校验引用结构，不校验模型是否使用了引用。
- **对象/保护标记提示**：批处理把注释引用与保护对象规则渲染进提示（`marked_sources`、`protected_object_rules`、`optional_section`，`steps/agents/translator.py:110-138`）；这些规则是 prompt 级约束（B 层）。导出的对象放置由 §4 的确定性机制另行校验。

### 2.2 翻译批次对齐与回退（A 层核心）

`Translator._call_batch`（`steps/agents/translator.py:90-193`，`VERIFIED`）：

- 请求 `translation.body`，`json_mode=True`，使用 `Agent._complete_json_turn` → `parse_json_loose`（`steps/agents/base.py:104-118`）。**结构性 JSON 修复会被接受**，不像 Review 那样要求 `safe_for_complete_payload`；因此被截断/损坏但可修复的翻译数组，只要最终长度正确就能通过（这是已验证的策略不一致；是否实际发生取决于 provider 输出）。
- 可选 `read_note` 协议：若批处理启用 `glossary_note_workers` 且响应恰好是 `{"read_note": ...}`，调用批内注记工具，把证据追加到同一对话后**再请求一次** `translation.body`；第二次响应才进入对齐校验（153-169）。非法 `read_note` 转 `AlignmentError`（157-158）。
- `TruncatedResponseError` → `AlignmentError("...output token limit")`；`JsonParseError` → `AlignmentError("Cannot parse...")`（170-177）。
- 结构校验：响应为 `{"translations": [...]}` 或裸数组；必须是 list；`len(items) == n`；全部为 `str`；非 `allow_empty_translations` 时不得有 `strip()` 后为空的项；否则抛 `AlignmentError`（178-188）。
  - `allow_empty_translations` 默认为 `False`；`translate_chapter` 暴露该参数并传到 `BatchPlan`（`translation.py:258, 296, 429`），但 `TranslationService.run`/`Orchestrator` 调用时未传 `True`，因此内置流水线实际总是拒绝空译文。`steps/agents/translator.py:104-107` 的 docstring 说明该开关供 MinerU PDF 路径（或 SDK/直接调用方）使用：开启后模型可用空串拒绝翻译 VLM OCR 垃圾，空串会成为正式 `target` 并视为完成（`VERIFIED` 调用点；若未来内置路径开启，`INFERRED` 质量取舍：避免整批失败但可能留空）。
- **重试与逐段回退**：`Translator.draft_batch`（248-333）对上述 `AlignmentError` 重试 `align_retry_limit + 1` 次（默认 `align_retry_limit=2` → 3 次，同一批请求）；仍失败则对每个需翻译段落逐一调用 `_call_batch([source], ...)`。逐段回退**不使用**原对话（`turn=None`），失败时抛 `AlignmentError("Single-paragraph fallback failed at paragraph {index}")`；由于前面批次已保存，中断续跑可保留已完成工作、不把失败段落写成空译文（除非 `allow_empty`）。
- **未校验**：译文与原文的语义忠实度、长度比例、术语一致性、专名保留、数字/单位保持、引号/对话完整性（翻译阶段无类似 ReviewFixer 的引号计数校验）；对齐只检查结构、数量、类型与非空。`continue_slices` 只处理切片边界的空白拼接（`translation.py:668-690`）。

### 2.3 润色（polish）

- 流程：`TranslationBatchExecutor.execute` 先 `Translator.draft`，若 `polish=True` 再 `Polisher.refine(draft, sources, ...)`；返回 `BatchResult(targets=polished, before_polish=draft.targets)`（`pipeline/translate/translation_batch.py:75-93`，`VERIFIED`）。润色前草稿保存到 `segment.target_before_polish`（`pipeline/translate/translation.py:432-445`；普通模式下无润色时 `before_polish` 为全 `None`）。
- 延续对话：若 `draft.conversation` 存在且未替换 `polisher_system`（`config.replaces_prompt`），先 `agent.polish_continue(...)` 追加一轮；仅当返回 list 且长度等于 `len(draft.indices)` 时采用，并 `strip_ruby_markers`（`steps/polisher.py:82-90`）。
- 新对话润色：`agent.polish(...)` 用 `polisher_system/polisher_user`（含 glossary、可选 notes、对象规则、style、编号译文、下一段源文），`_ask_json(default=None, item_type=str)`；仅当结果是长度 n 的 list 才采用，否则返回原 `targets`（`steps/agents/polisher.py:17-59`；`steps/polisher.py:91-98`）。
- **校验的限度**：只检查“list 且长度 n”（以及 `_ask_json` 的 `item_type=str`）；`_ask_json` 在 provider 错误时返回 `None`，导致润色被**静默跳过**、原文草稿照常保存（`steps/agents/base.py:162-185`；`steps/agents/polisher.py:49-59`，`VERIFIED`）。不校验润色结果非空（理论上长度 n 的全空字符串列表会被接受；`INFERRED` 风险）、不比较语义是否被改动；"不要改变事实/不要再次翻译"只写在 `shared/polish_contract.txt` 与 `polisher_*` 提示中（B 层）。
- 文本级 `Polisher.polish`（SDK 路径，`steps/polisher.py:27-63`）额外检查 `RichText` 还原后丢失非注释占位符时保留旧译文；`refine` 使用的 `strip_ruby_markers` 只移除读音标记，不检查占位符（`VERIFIED` 路径差异）。

### 2.4 三次草稿与综合（`three_draft_synthesis`）

`PrecisionBatchExecutor.execute` → `_PrecisionRun`（`pipeline/translate/precision.py:43-465`；`VERIFIED`）：

- **生成与校验**：对`T1/T2/T3` 并行（`ThreadPoolExecutor(3)`，`client.interrupt_scope()`）调用 `PrecisionAgent.draft(inputs)` → `_call` → `client.complete(operation="translation.body")`；`validate(raw)` 使用 `parse_json_loose` 并 `PrecisionAgent._targets` 校验：必须是 list、长度等于源段数、每项为 str、可翻译段非空（除非 `allow_empty_translations`）、不可翻译段恢复为源文（`steps/agents/precision.py:155-174`）。格式/截断失败在 `align_retry_limit` 内重试，并附带“上次响应 + 具体失败原因”的反馈消息；无反馈可用（截断/无响应）时直接重试；重试耗尽后 `PrecisionError`（`steps/agents/precision.py:100-153`）。
- **综合**：对三份草稿先各自 `_targets` 校验，按 tuple 内容去重后送入 `PrecisionAgent.synthesize`（`operation="polish.body"`），输出再过 `_targets`（`steps/agents/precision.py:184-195`）。
- **发布前校验**：`publication.json` 在准备发布时写入 `fingerprint`、`source_sha256`、`segment_indices`、`expected_targets`（全 `None` 占位）、`target_hash = identity(result.targets)`、`source_hashes`、`result_ref`（`precision.py:324-344`）。`prepared_publication` 要求 `status ∈ {ready, published}`、`target_hash`/`fingerprint`/`source_sha256` 匹配（`precision.py:63-76`）；`save_precision_batch` 在 `state_lock` 下重新加载章节，校验 `segment_indices` 与当前段 `index`/`source` 匹配、保存的 `(target, target_before_polish)` 只能等于本次接受的或模型返回的 `(targets, before_polish)`（否则“edited before publication”抛 `PrecisionError`），再写章节，最后 `mark_published` 把 `publication.json` 改为 `published`（`pipeline/translate/translation.py:510-547`；`precision.py:78-83`）。这防止了并发手动编辑被静默覆盖（`VERIFIED` 保护；仅限 precision 模式，标准模式见 §7）。
- **恢复对账**：`recover_publications` 扫描 `precision/chapters/<ch>/.../publication.json`，仅处理 `status=="ready"` 且 `source_sha256` 匹配源哈希的项；校验 `ready/result` 记录（`payload_hash`、`fingerprint`、`stage`、结构）；校验当前章节的 `targets`/`target_before_polish`/源文与记录一致后，才把 publication 改为 `published`；不一致或损坏时抛 `PrecisionError`（缺 result 或结构不符）或跳过（`pipeline/translate/precision.py:85-144`）。`read(stage)` 要求 `fingerprint`/`stage`/`payload_hash` 匹配，否则 `PrecisionError("Invalid precision checkpoint; its saved content was changed")`（`precision.py:357-369`）。
- **审计收据（receipts）**：`PrecisionRecords.record` 在调用前持久化 `{fingerprint, stage, operation, status:"started", messages, json_mode, environment_ref, declared_models_ref, effective_model_ref, ...}`；收到原文后先保存 `status:"received"` 和 `response`（“Save the received text before validation so malformed outputs remain diagnosable”）；校验通过后保存 `targets_ref` 与 `status:"completed"`；异常时记录 `failed`/`interrupted`、错误分类（`invalid_output`/`archive_storage_failed`/provider 信息）并重新抛出；每次 `save` 附加 `record_hash = identity(record)`（`pipeline/translate/precision_records.py:34-151`）。`PrecisionArchive` 以 SHA-256 内容寻址存储不可变对象、术语版本和消息配方，读写时校验哈希/深度/顺序（`storage/precision_archive.py` 的 `put/get/_revision/_message_parts` 等，`VERIFIED`）。这些收据保证**可复现/可审计**，不保证译文质量（A 层，非质量评分）。
- **推断**：`three_draft_synthesis` 把评分/综合委托给模型（`precision_synthesize` 提示），没有外部质量打分器或逐候选自动质量比较；候选数量固定为 3（`_DRAFT_IDS`，`precision.py:27`）。

### 2.5 术语抽取与术语事实

- 抽取校验（`steps/agents/glossary_extractor.py:101-148`）：`_ask_json(operation="glossary.extract", key="terms", default=[])`（**loose** JSON，provider/解析失败回落 `[]`）；对每个 dict 项要求 `source`/`target` 非空，`scope` 默认 `"stable"` 且非 `stable` 丢弃（source-only 类型也要求 `stable`）；英文源且是 `my/your/... brother/sister/...` 的本土亲属称谓被过滤；`reading` 仅在源语言为 `ja` 时保留；`aliases` 仅保留字符串列表并过滤同类亲属称谓。
- **静默丢失风险（VERIFIED 代码路径）**：`_ask_json(default=[])` 在 `ProviderRequestError`/`EmptyResponseError`/`TruncatedResponseError`/`JsonParseError` 时返回 `[]`；`extract_and_store` 返回全零 summary；`TranslationService._translate_batch` 仍记录 `batch_glossary_extracted` 并把 batch key 加入 `run.extracted`（`translation.py:388-402`）；`_finish_chapter` 仍记录 `chapter_glossary_extracted` 并保存 `STATUS_DONE`（`translation.py:469-488`）。因此抽取调用失败看起来与“本轮没有术语”相同，后续续跑不会重试该批（`INFERRED` 质量风险：零术语或术语缺失被当作成功；依赖 `Agent.raise_request_errors=False`，`steps/agents/base.py:82-86, 120-185`）。
- 历史首次翻译对齐（`_history_mappings`，`glossary_extractor.py:178-283`）：使用严格 `parse_json_result` 且要求 `safe_for_complete_payload`；每个返回 target 必须出现在对应的历史译文中（`source_matches_text(target, historical_targets[source])`）；同一 source 多次给出不同 target 记为 ambiguous 并移除；未解决项写诊断与 `glossary_history_alignment_deferred` 事件；缓存键含版本、源哈希、策略指纹、模型配置、完整渲染 prompt；无效缓存直接抛 `ValueError`。这一路径比主抽取更严格（严格 vs loose 的不一致，`VERIFIED`）。
- 术语笔记（可选，`glossary_note_workers>0`）：
  - `GlossaryNoteAgent.update`（`steps/agents/glossary_note.py:97-173`）只接受 `_object(raw) = parse_json_result(raw)` 且 `safe_for_complete_payload` 且为 dict 的响应；允许 `{"updates":[...最多2条]}` 或 `{"reads":[...1..2条]}`；`reads` 最多 2 轮（且要求 `repair_available` 仍为真，但读取本身不消耗它）；只有收到无效响应时才把 `repair_available` 置假并先给一次 repair 提示（同对话追加 user），再无效则 `NoteResult(rejections={"response": ...})`。
  - 事实校验 `_validated_lines`（251-283）：`Fact` 用 Pydantic `strict=True, extra="forbid"`（`glossary/notes.py:28-47`）：`text` 1..320 字符单行、`refs` 1..4 个 `c^:s^:start-end`、`when` ≤4 个 1..96 字符触发词、`corrects` 16 位十六进制且必须搭配 `reason`；所有 refs 必须已被本次或此前工具读取（`cited`），且至少一个来自“fresh”读取（初始 `preview = window.read(hits[0], 0)` 或 `read_context`；`read_reference` 只加入 `cited`，仅读 note 页不算）；每个 `when` 必须出现在其引用段落源文中（`source_matches_text`）；`corrects` 必须指向当前 active fact、不能重复纠正、且新证据至少包含旧引用之外的 fresh ref；重复 text（casefold）跳过，重复 correction 拒绝。
  - 未匹配触发词会触发一次定向修复：只允许 `{"replacements":[...]}` 且长度等于缺失槽位数；`null` 表示撤回该条；不改写已验证的同组事实；修复响应也走严格 `_object`（210-249）。
  - 发布守卫：`GlossaryNotes.admit` 在 `state_lock` 下检查冲突（已有 `status=="conflict"` 且同三元组冲突仍开放则返回 `"conflict"`），再用 `upsert_term(replace(term, note=""))`，**丢弃抽取器提供的未引用候选 note**（`pipeline/translate/glossary_notes.py:35-48`）；`_publish` 在 `state_lock` 下比较 `record["before"]` 与当前术语绑定哈希 `content_hash([source,target,type,status,aliases,note])`，只有绑定未变才把尚未出现的行追加到 note 并 `upsert_term`（144-156）。因此并发人工编辑不会被迟到笔记覆盖。
  - 仍只是证据支持的事实记录，不是真值证明；`GlossaryNoteAgent` 拒绝是编辑性判断，错误事实可能来自模型对引用的误读（B/C 层）。

---

## 3. Review 与 Autofix 的质量闸门

完整流程见 [REVIEW_PIPELINE.md](./REVIEW_PIPELINE.md)；这里只列“校验/防护”及其层次（除标注外均为 `VERIFIED` 源码事实）。

| 闸门 | 强制内容 | 证据 | 不保证 |
| --- | --- | --- | --- |
| 整书完成门槛 | 任一章节非 `done` 拒绝开始 | `pipeline/review/review_workflow.py:139-149` | 不检查章节内容语义 |
| 输入快照绑定 | 复用/恢复要求 `content_digest`、完整 `config_snapshot`（含 `guidance`、`object_references_sha256`）和有序术语指纹一致 | `review_workflow.py:62-125, 164-236`；`review/session.py:48-68` | `content_digest` 不含 `segment.meta` 注释/样式；对象引用 prompt 变更有摘要兜底，普通注释位置变化不绑定（见 §4/§7） |
| 扫描输出校验 | 严格 JSON + `safe_for_complete_payload`；`reviewed_segments == n`；`complete is True`；issue 字段/类型/下标合法；告警必须引用本次展示的 note_id 与段落 | `steps/agents/reviewer.py:145-252` | 不检查 suggestion 是否真的正确/可执行 |
| 自适应拆分与有限重试 | 协议失败按块二分；单段最多 `review_output_retries` 次重试；仍失败则该轮中断/失败而不是假装通过 | `pipeline/review/review_chunks.py:372-423` | 模型成功返回错误内容不会被拆出 |
| 证据循环回退 | 非可恢复异常 → 初始候选全部保留并标 `agent_fallback`；`propose_review_patches` 跳过 `agent_fallback`；最终问题仍报告 | `steps/agents/review_actions.py:368-389`；`review_loop.py:250-265`；`review_rounds.py:257-267` | 回退问题未被验证；仅靠“不自动修”限制其影响 |
| 证据引用白名单 | 最终每条 `evidence_refs` 必须在循环实际获得的 ref 集合内（当前段 ref 自动并入）；工具只能读 `BookEvidenceIndex` 四工具 | `review_actions.py:22-31`；`review_loop.py:128-134`；`review/evidence.py:347-369` | ref 存在不代表引用能证明结论 |
| 证据规模限制 | 单结果 64,000 字节、单批 128,000 字节、上下文前后 ≤6、occurrence radius ≤2、selector ≤8、book_context ≤6000 字符、term note ≤2000 | `review/evidence.py:207-214, 306-307, 334-345, 361-368`；`review_actions.py:326-341` | 溢出返回错误，不截断后继续 |
| 仲裁约束 | `status∈{suggested,unresolved}`、推荐值必须归一化后属于原提案、reason 非空、禁止模型返回 supported/rejected ids（由服务端按提案重算）；提案数 ≤32、payload ≤96,000 字节；失败即 unresolved | `steps/agents/review_arbiter.py:15-17, 69-72, 133-136, 156-199` | 只解决“同一 consistency key 的互斥提案”；非冲突问题不仲裁 |
| Fixer 协议 | 严格字段集、`segment_ref`/`before_hash` 匹配、issue id 集合精确相等、replacement 非空且不同于当前目标、对话引号对数不低于源/译最小值 | `steps/agents/review_fixer.py:312-342` | 不检查替换是否改变事实/漏译；引号计数是启发式 |
| 补丁基底 | `prepare_fix` 要求当前影子目标哈希等于 `before_hash`；不匹配记失败并阻塞该问题 | `review/session.py:310-334` | 只在本次内存影子快照内校验 |
| 无进展/循环 | 无可应用补丁或候选摘要等于当前摘要 → `no_progress`；候选摘要在 `seen_overlays` → `cycle_detected`；补丁不应用 | `review/session.py:346-374` | 模型可能提出“看似变化但语义相同”的改写，摘要不同仍会进入下一轮 |
| 失败问题保留 | fixer 失败按 `issue_key` 进 `blocked_issues`；后续轮无问题也以 `unresolved_fixes` 停止并输出；最终 `effective_issues` 合并它们 | `review/session.py:125-184, 233-240`；`review_results.py:173-180` | 如果问题在后续轮被模型重新报告且修复成功，阻塞被清除（预期）；不保证报告完整 |
| 盲审复扫 | 下一轮证据索引只看新影子文本（`target_overrides`），不带旧问题解释；问题 key 跨轮稳定以便比较 | `review_workflow.py:290-298`；`review_rounds.py:49-69`；`review/models.py:81-100` | 不是严格双盲；同一模型/提示，偏差相关 |
| 仅影子可写 | Review 引擎不调用正式章节/ manifest/ 术语写接口 | `AGENTS.md`；`pipeline/review/*` 搜索无写调用；`review_workflow.py:1-7` 文档 | 不是运行时沙箱；约束靠架构与代码审查 |
| Autofix 先索引 | `prepare_identity` 检查 inference 未变；`save_plan` 在任何正式章节写入前写 `autofix/index.json(status="applying")` | `pipeline/autofix/autofix_plan.py:15-78`；`review_autofix.py:106-159` | 索引本身不保证候选正确；不校验章节状态是否仍 `done` |
| Autofix 乐观发布 | 仅当 `current == before and text_hash(current) == before_hash` 才写入；`current == target` 幂等识别；否则 `formal_target_changed` 失败 | `pipeline/autofix/autofix_publish.py:58-84` | 整章保存可能与并发编辑竞争（§7） |
| Autofix 对齐/部分状态 | 已应用位置刷新注释与 DOCX 样式对齐；失败行/记录使 index 为 `partial`；每章后写索引 | `autofix_publish.py:87-133` | 对齐调用失败会抛错（索引已为 `applying`，恢复可再进）；部分失败仍会发布其他行 |
| Autofix 幂等摘要 | `finish` 对同 status/index 不重写 `result.json`；否则合并摘要并写 `autofix` 块 | `autofix_publish.py:135-203` | 幂等比较不看计数，只比较 index 路径与 status（`VERIFIED`） |

**Autofix 特有的质量注意点**：

- `AutofixCandidateService.prepare` 的 `change` 不按 `review_result` 再次筛选（只跳过 `after == before`/非法），所以来自影子轮但最终 `not_rereported` 的补丁也可能被视为候选；`dismissed`/`failed` 记录会保留在索引中便于审计（`autofix_candidates.py:55-114`；`review_results.net_changes` 会为所有 `overrides` 与基线不同的位置生成 change，`active.status` 只是标签，`pipeline/review/review_results.py:13-54`）。
- `AutofixVerification.fix_job` 的 fixer 轨迹缓存只比较 `object_references_sha256` 和 `status`，不比较 `fixer_round`、issue 集合、问题文本或目标文本（`autofix_verification.py:177-222`）。在同一 Review 目录内重跑/恢复且对象引用未变时，可能复用与当前验证问题已不同的旧补丁或旧失败；这是 `INFERRED` 风险（缓存命中时会返回本次 live evidence loop 的 `verified`/`dismissed`，但补丁来自旧轨迹）。Review 轮的 fixer 缓存校验则更严格（`review_rounds.py:315-339`）。
- `save_plan` 中 location 的 `before` 取正式章节当前 `target`，而 `AutofixCandidateService` 的 `change` 记录 `before` 可能是“叠加前序变化后的 `overrides` 值”；`locations` 与 `records` 各自服务不同用途，排查时不能把 record.before 当作发布基线（`autofix_candidates.py:94-114`；`autofix_plan.py:38-60`，`VERIFIED` 差异）。

---

## 4. 注释/对象放置验证（target_digest、pending 与警告）

### 4.1 对齐前的门槛

- 只处理**完整逻辑段落**：`align_segment_annotation` 从 `start_position` 向前回退到非 `cont` 的起始段，`_logical_segments` 收集后续 `cont` 段；任一逻辑段 `target is None` 则直接返回、不请求对齐（`pipeline/annotate/annotations.py:90-106, 370-375`）。
- 只处理有 `annotation_metadata(segment)`（兼容旧键 `annotations`/`epub_annotations`/`pdf_annotations`）且有非空 `items` 的段（97-102；`models/contexts.py:20-26`）。
- 对象项通过 `resolve_objects(targets, anchors, source)` 按标记和源偏移重新求值；若对象未损坏且非 PDF 保留标记模式，则从正式 `target`/`target_before_polish` 清洗标记（119-132）。对象标记的全局错误写入 `metadata["object_marker_errors"]` 并记录 `object_marker_validation_failed` 事件（168-176）。

### 4.2 `target_digest` 缓存绑定

- `PlacementRecord` 把 `placements` 与 `target_digest(target)` 一起存于段元数据（`formats/markup/placements.py:74-105`）。`positions(target)` 只在记录的 `target_digest` 等于当前 `target_digest(target)` 时才返回 `status=="aligned"` 且区间合法（点模式必须 `start == end`，且 `0 <= start <= end <= len(target)`）的行（52-72）。
- 对齐入口用 `digest_current = metadata.get("target_digest") == target_digest(target)` 与 `cache_current = digest_current and expected_ids and placement_ids == expected_ids` 判断缓存；`cache_current` 且非修复模式且没有新复制对象且无对象时直接返回、不花模型调用（`annotations.py:136-145`）。因此**目标文本任何字符变化都会使旧放置失效**（`target_digest` 由文本决定），避免复用过期偏移。
- 导出时 `export_object_placements` 同样只保留 digest 匹配的 positions 或本次求解的直接结果；对象若不满足 `status=="aligned"`、`mode=="point"`、`start==end`、`0<=start<=len(target)`、`target_order` 非负整型，则写为 `pending_object(item)`（`status="pending"`，`mode="point"`，`target_start/end=None`，`method` 为 `unresolved_object` 或 `damaged_object_marker`）（`formats/markup/objects.py:21-30, 33-74`）。

### 4.3 失败/重试策略与未解决对象

- 已有缓存的非 aligned 项，修复模式（`retry_fallbacks=True`）只重试 `fallback`/`pending` 项（以及对象项），不会重复付费处理已 `aligned` 的项（`annotations.py:148-161`）。
- 对象项的额外重试由输入指纹控制：`fingerprints[id] = target_digest(json.dumps([source, target, item], sort_keys=True))`；若 `object_repairs[id]["input_digest"]` 已等于当前指纹且状态非 `aligned`，本次请求项会把它过滤掉，不重复调用（177-197）；每次对齐尝试后把 `input_digest`、错误列表、状态、原因写入 `metadata["object_repairs"]`（如未禁用对齐）（261-287）。
- 对齐调用异常被捕获，记录 `annotation_alignment_failed`（含 `error=type(error).__name__`, `detail=str(error)`）；无对象时直接保留既有状态，有对象时使用 `unresolved_alignment(unit)` 生成 pending 记录（242-255）。
- `annotation_alignment=False` 时记录 `annotation_alignment_skipped(reason="disabled")`；有对象时用 `unresolved_alignment` 作为结果（224-235）。
- 普通注释（非对象）未对齐时在 `PlacementRecord.settle` 中回退为 `status="fallback"`、`method="paragraph_end"`、位置在译文末尾（`objects.py:77-100`）；对象没有安全回退，保持 `pending`（84-88）。
- `repair_fallbacks`（`annotations.py:311-368`）作为整书后处理再次尝试：
  - 调用方持书锁；遍历所有 manifest 章节；`cont` 段或非注释元数据跳过；
  - 有对象项的段：直接 `align_segment_annotation(..., retry_fallbacks=True)`，即使目标未变也可重查 pending 对象（但受 `object_repairs` 输入指纹限制，不会无限重试）；
  - `objects_only=True` 时跳过其余注释；
  - PDF 注释（`"pdf_annotations" in segment.meta`）：仅当 `target` 非空且 `target_digest` 过期时重新对齐；未变化的 PDF 失败不在此重试（“best-effort omissions, not another paid repair pass”），因为 PDF 导出不能凭空生成公式几何或使用旧位置（347-357）；
  - 其他注释：仅当存在 `fallback`/`pending` 放置时重试；普通注释回退等待后续运行（358-366）。

**警告/错误的可见性**：

- HTML 导出在恢复内联注释时，若元数据 `target_digest` 不匹配，或放置状态/方法属于 `fallback|pending|failed|invalid|missing|stale`，或偏移越界：普通引用/链接走 `fallback(root, item, marker_text)`；**受保护对象**则记录警告 “Omitting protected object %s: pending or stale alignment; inspect this paragraph” 并跳过该对象（`formats/assemble/html_inline.py:172-193`）。因此未解决的对象不会悄悄放错位置，但可能在导出产品中被省略（`VERIFIED` 行为；影响语义完整性，属人工需处理事项）。
- `html_inline.py:444` 对未解决保护内联节点（非 `object_ids`）在偏移严格位于内部且 source_length 条件不满足时抛 `ValueError(f"Protected object {inline_id} has pending alignment")`。该路径会让导出失败而非产出错误位置（`VERIFIED` 代码）。
- `filter_fallbacks` 之外，`annotation_alignment_completed` 事件记录 `used_fallback`、`pending_objects`、`object_repairs`（`annotations.py:293-309`），Web/CLI 可据此提示“存在未解决对象”，但**没有中文 UI 层的阻断发布校验**（仓库中搜索未发现后端/API 在导出前对 pending 对象做统一拦截；`UNKNOWN` 是否有前端提示不在本次范围，`UNVERIFIED`）。

---

## 5. 导出验证

导出路径不调用模型，靠快照、哈希与重解析保证“导出的是被验证的源与状态”：

1. **导出前选项与存在性校验**：`BookExport.__init__` 调用 `validate_pdf_source_format(manifest)`，确定/校验输出格式（不在 `_OUT_EXT` 中抛 `ValueError`），解析并固定版面/语言策略；不创建文件（`formats/book_export.py:31-66`；`formats/assemble/writer.py:54-63, 90-135`）。`validate_output_path` 拒绝输出指向原文或派生的 MinerU 模板缓存（`writer.py:54-63`）。
2. **源哈希前后校验（live 与 snapshot）**：`AssemblyService.assemble_live` 在 `assemble_lock` 内 `ensure_store_source(store, input_path)` → 写 → 再校验；`assemble_snapshot` 先 `store.create_export_snapshot(actual_sha256=source_sha256(input_path))`（在 `state_lock` 下冻结 manifest+章节），随后 `ensure_store_source`、渲染、再 `ensure_store_source`；若源在渲染中被替换，最后一次校验失败，导出不成功（`pipeline/finalize/finalization.py:116-174`；`storage/run_store.py:525`；`VERIFIED`）。
3. **HTML 重新推导与锚点/内容核对**（`formats/assemble/html_source.py:56-138`）：
   - 重新读原始 HTML 字节；若 manifest 有 `source_sha256` 而实际 SHA-256 不符 → `ValueError("HTML source does not match translation state: source file changed")`；
   - 校验/解析记录的 `html_parse` 策略（版本、编码、`preserve_inline_markup`、章节标签列表），非法策略/标签抛错；
   - 用 `annotate_html_document` 对原 HTML 重新提取派生 `fresh` 的 anchor→segment；
   - 校验保存的状态：章节首段不能是孤儿 `cont`；同一章节/全书不能有重复的 backfill anchor；
   - 校验保存的 anchor 与重提取 anchor 集合：缺失 anchor 报错（列出前 3 个）；保存的 source 文本与 fresh source 不一致或 fresh 集合不同 → `ValueError("HTML source does not match translation state: extracted content changed")`；
   - 全部通过后才用原模板 + 保存的译文渲染。这使 HTML 导出不信任可能被手工改动过的章节状态：任何源/锚点不一致都会拒绝导出，而不是产出错位 HTML。
4. **EPUB 结构检查**（Python 侧）：`epub_native.options` 把连续切片按 `anchor` 合并，只有完整 `anchor` 段能承载模板块；缺失 anchor 的普通段抛 `ValueError("EPUB state is inconsistent: segment ... has no anchor")`；缺失 anchor 的孤儿 `cont` 段记录警告并忽略该续段（保留模板原块，避免整书失败）；`epub_native` 把资源、TOC、注释等投影给原生 Rust 引擎（`formats/assemble/epub_native.py:81-140`，`VERIFIED` Python 侧；Rust 原生引擎内部校验未在此审计）。
5. **PDF 源哈希**：PDF 写出在读取原文件时再次检查 `manifest.source_sha256` 与数据 SHA-256（`formats/assemble/pdf_writer.py:102`）；PDF 失败/限制在前端由 `ExportProductOutcome` 记录，不中断其他产品的尝试，最后以 `ExportPartialError` 聚合报告（`finalization.py:88-114`）。
6. **产物隔离**：`ExportSnapshotStore` 继承 `RunStore` 提供只读快照，`_selected`（选择要翻译的段落）只修改内存快照，不回写保存的选择（`finalization.py:4-8, 177-184`）。
7. **未验证/缺口**：导出不对译文语义/漏译做任何检查；不检查术语一致性；不验证 HTML/EPUB 的每个可见译文是否与 `Segment.target` 一致（只验证模板、源、锚点与重提取内容）；不检查注释 `pending` 的全局清单（仅在渲染时逐项警告/跳过或抛错）；不同格式的校验能力不对称（HTML 源重推导最严格，EPUB 部分靠 Rust 引擎与 Python 检查，DOCX/TXT/Markdown 主要依赖共享写出路径与路径保护，未在本次审计逐一验证写出器内部断言，标为 `UNKNOWN`）。`formats/edit/verification.py` 的 `unexpected_members`/`compare_epub` 用于 EPUB 编辑校验/差异（独立于流水线导出），会以独立 ZIP 读取对照预期清单，但那是编辑工具路径，不是自动翻译质量验证。

---

## 6. 各机制属于哪一层（清晰拆分）

| 机制 | 层次 | 证据 |
| --- | --- | --- |
| 输出 JSON 结构/数量/类型/非空校验 | A（翻译/润色/Review/Fixer/仲裁/precision） | `steps/agents/translator.py:178-188`；`steps/agents/reviewer.py:145-252`；`steps/agents/review_fixer.py:294-342`；`steps/agents/precision.py:155-174` |
| 重试、逐段回退、自适应拆块 | A（错误恢复，非质量评价） | `translator.py:286-333`；`review_chunks.py:372-423`；`precision.py:100-153` |
| `safe_for_complete_payload` 严格/宽松差异 | A（但策略不一致） | 严格：`reviewer.py:161-162`、`review_fixer.py:308-309`、`review_actions.py:300-301`、`glossary_extractor.py:231-232`；宽松：`steps/agents/base.py:104-118`、`precision.py:112-116` |
| 哈希/摘要/乐观并发/索引优先 | A（状态与一致性） | §3、§4、§5 |
| 术语/笔记/风格/梗概/摘要注入 | B（提示层） | `steps/agents/translator.py:114-138`；`steps/reviewer.py:102-118`；`glossary/rendering.py:14-66` |
| “不要改事实/统一术语/逐段审校” | B（提示与契约） | `i18n/data/shared/translation_contract.txt`、`polish_contract.txt`、`review_contract.txt`；`reviewer_system.txt` 等 |
| 翻译/润色/审校/仲裁的语义判断 | C（模型能力） | `steps/agents/*`；无独立语义评分器 |
| BLEU/COMET/人工评测/质量回归集 | D（缺失） | 全仓检索无相关实现/依赖（与 [TRANSLATION_MEMORY.md](./TRANSLATION_MEMORY.md) 相同检索范围；`docs/development/pipeline.md` 的声明仅要求人工权衡） |

**提示请求 vs 软件保证的关键结论**：

- 软件能保证的最多是“模型输出满足某种形状、引用或状态约束”；不能保证“译文正确/完整/文体一致”。
- `Review` 的 `clean_confirmed`、`precision` 的三草稿、`polish` 的润色都是模型参与的质量启发式，不是可验证的正确性证书。
- 程序会将无法使用的输出降级为“保持原译文/回退/失败”，这减少灾难性破坏，但会把“未润色”“术语提取为空”“问题未修复”变成成功状态的一部分（见 §7）。

---

## 7. 残余缺口、误报与“假信心”风险

### 7.1 已验证的缺口（代码事实，未运行）

1. **术语抽取静默为空并提交检查点**：`GlossaryExtractor.extract` 的 `_ask_json(default=[])` + `Agent.raise_request_errors=False`；`_translate_batch`/`_finish_chapter` 无条件记事件/检查点/章节完成（`translation.py:388-402, 469-488`；`glossary_extractor.py:118`；`steps/agents/base.py:82-86, 162-185`）。这会把 provider/配额/解析故障伪装成“没有术语”，且后续恢复不会重试该批（`INFERRED` 影响）。对应的 `_history_mappings` 路径则严格校验（`glossary_extractor.py:222-232`），策略不一致。
2. **润色失败静默保留草稿**：`Polisher` 的 `_ask_json(default=None)` 在失败时返回 `None` → `list(targets)` 原样返回，调用方无法从结果区分“润色成功且未改变”与“润色调用失败”（`steps/agents/polisher.py:49-59`；`steps/agents/base.py:162-185`）。无持久化失败标记到章节；仅日志 warning。
3. **润色结果只校验长度**：`Polisher.refine` 的继续/新对话路径仅检查长度（续路径还 `strip_ruby_markers`），不检查非空/语义/占位符；如果模型返回 n 个空串，标准保存路径会写入（`steps/polisher.py:86-98`；`steps/agents/polisher.py:57-59, 93-95`；`pipeline/translate/translation.py:432-445`）。这是 `INFERRED` 风险（需模型返回全空列表才触发）。
4. **结构修复的宽松接受**：翻译/润色/标题/术语抽取/分析接受 `json_repair` 的结构性修复（`parse_json_loose`），仅 Review/Fixer/历史对齐要求严格安全修复；`json_repair` 升级可能改变 `repair_kind`/解析结果（外部依赖风险，`llm/json_parser.py`；未运行验证）。
5. **Review `content_digest` 不包含注释元数据**：`content_digest` 只覆盖 segment 的 index/text_index/index/anchor/kind/source/target（`review/session.py:48-68`）；注释元数据变化不会使已完成 Review 失效，除非对象引用 prompt 变化进入 `object_references_sha256`；普通注释放置/状态变化不影响跳过判断（`VERIFIED` 字段范围，`INFERRED` 影响：旧 Review 可能基于旧注释上下文复用）。
6. **标准翻译与 Autofix 的整章写回**：标准翻译在章节开始时载入 `run.chapter`，每批 `store.save_chapter(run.chapter)` 覆盖整章（`translation.py:266-267, 432-445`）；Autofix 同样按章 `load_chapter` 后整章保存（`autofix_publish.py:46-88`）。对照 precision 模式在 `state_lock` 下重载并比对段级 source/target（`translation.py:510-547`），standard/Autofix 没有段级合并；若 Web/Desktop 编辑只持 `state_lock` 而流水线持书级 `lock`，并发编辑可能被覆盖（`INFERRED`；取决于各编辑路由是否也取书锁——本次静态审计未逐一验证全部路由）。
7. **Review/Autofix 恢复选择的局限**：`find_resumable` 可能恢复较旧失败/中断 Review（`review/run_store.py:406-441`）；`resume_pending` 只查看最新 Review 目录（`review_autofix.py:62-87`）；Autofix fixer 缓存仅按对象摘要校验（`autofix_verification.py:177-222`）；fixer 失败可在 Autofix 缓存中被永久复用（`autofix_verification.py:212-222`）。
8. **术语/笔记质量只靠证据循环约束**：`Fact` 校验引用可溯、触发词出现、纠正有据，但不验证事实真假；`GlossaryExtractor` 直接信任模型给出的 `target`（在没有历史对齐时不校验 `target` 在译文中出现；`extract_and_store` 只在历史对齐路径验证 target 包含于历史译文，`glossary_extractor.py:239-243, 319-327`）。
9. **待处理对象没有统一导出前闸门**：`export_object_placements` 把未对齐对象标 `pending`；HTML 渲染警告并省略或抛错；其他格式/后端没有在导出前统一统计并阻断 pending 对象（`UNKNOWN` 是否有调用层检查；源码中未发现集中的校验器）。

### 7.2 未执行、无法验证的事项（明确声明）

- 上述代码路径均未通过运行测试/真实模型验证；`INFERRED` 项是基于控制流的推断，可能被测试或上层调用条件规避（例如 provider 失败可能先由 `RoutedLLMClient` 以重试耗尽后的异常抛出，但 `Agent._ask_json` 的 fallback 逻辑仍会捕获）。
- 未运行 `packages/core/tests/`、未进行任何人工翻译质量评估、未调用任何模型/provider、未检查用户私有书籍数据；也没有找到自动化质量评分脚本/依赖（在 `packages/**/*.{py,ts,tsx,rs,json}` 与各 `pyproject.toml` 中检索 `embedding|faiss|chromadb|sentence-transformers|pgvector` 等无相关实现/依赖；这不等于绝对不存在于未检索的二进制或外部服务）。

---

## 8. 与人工校对、UI 编辑、修订历史的关系

- **人工校对/编辑工具**：`packages/core/wenyi_core/editing/` 提供独立的编辑工作区（`BookWorkspace`/`Workspaces`），保存不可变基线（`workspace-bases/v1/<digest>.json`）与稀疏修订（`workspaces/v1/<workspace>/<n>.json`）；`EditPlan` 支持 `TermEdit`、`TargetEdit`（`segment.update`/`title.update`，可带 `placements`）、`Decision`（主题/结论/理由/例外/证据）、`Resolution`（`accepted|dismissed|deferred`，绑定 review_id/issue_id）（`editing/models.py:119-253`；`editing/operations.py:18-43`；`editing/workspace.py:46-75, 254-315`）。这是**人工质量输入**的显式渠道：`Resolution`/`Decision` 记录人的判断和依据，`ReviewSnapshot` 用它们显示 unresolved/finding 状态（`editing/review.py:84-125`），但 `Decision` 不会被翻译/Review 提示自动引用（流水线中无 `decisions` 读取，见 [KNOWLEDGE_CONTEXT.md](./KNOWLEDGE_CONTEXT.md)）。
- **UI/Web 直接改稿**：`routers/style.py` 允许 Web 编辑 `analysis.json` 与章节摘要（`PUT /analysis`、`PUT /chapter-digests/{ci}`），只写存储并记事件；不触发摘要重算/不验证内容语义（`packages/backend/wenyi_backend/routers/style.py:17-55`）；章节/术语路由的编辑类似。这些编辑不自动证明质量，但成为后续翻译/审校的上下文（`analysis`/digest 被读入提示），所以“改摘要”实际上会影响模型行为（`VERIFIED` 路径；效果 `INFERRED`）。
- **修订历史**：`Workspaces` 的 `Revision` 是工作区层级的追加式历史（操作/恢复/运行结果/丢弃），不是逐段翻译修订日志；`Publication` 记录把工作区修订发布到正式运行状态（`storage/workspace.py:97-187`；`editing/publication.py:301+` 未全文审计）。Review 的修复历史保存在 `reviews/<id>/rounds/final/patch-history.json` 与 `summary`，不写回章节；Autofix 发布历史保存在 `autofix/index.json` 的 `records`/`locations`。
- **边界**：软件能保证人工修改在通过正确接口时不被某些自动步骤覆盖（precision 发布检查、GlossaryNotes 绑定检查、workspace 发布冲突检查），但不能把人工编辑本身变成“质量通过”的证明；Review 通过 `Resolution` 记录接受/驳回/暂缓只是流程记录（`VERIFIED`）。

---

## 9. 证据表（质量机制 → 文件 / 符号 / 测试线索）

| 证据（相对仓库根） | 符号 / 范围 | 证明内容 | 标记 |
| --- | --- | --- | --- |
| `packages/core/wenyi_core/steps/agents/translator.py:29-37, 40-193, 248-333` | `_needs_translation`, `_validate_annotation_contexts`, `_call_batch`, `draft_batch` | 过滤、标注校验、批次对齐、重试/逐段回退、loose JSON | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/translation_batch.py:75-93` | `TranslationBatchExecutor.execute` | draft → polish、`before_polish` | `VERIFIED` |
| `packages/core/wenyi_core/steps/polisher.py:65-98`；`packages/core/wenyi_core/steps/agents/polisher.py:17-95` | `Polisher.refine`/`polish`/`polish_continue` | 续话/新话润色、长度校验、失败返回原文 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/precision.py:80-195` | `PrecisionAgent._call/_targets/translate/synthesize` | loose JSON、反馈重试、结构校验、去重综合 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/precision.py:63-144, 227-369, 395-465` | `PrecisionBatchExecutor`, `_PrecisionRun` | 缓存/哈希/发布校验、恢复、三草稿并行 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/precision_records.py:34-151`；`packages/core/wenyi_core/storage/precision_archive.py` | `PrecisionRecords.record`, `PrecisionArchive` | 收据先记后调、原文先存、哈希寻址不可变存档 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/annotate/annotations.py:72-368` | `AnnotationService.align_segment_annotation`, `repair_fallbacks` | 逻辑段门槛、digest 缓存、对象重试指纹、失败保留 | `VERIFIED` |
| `packages/core/wenyi_core/formats/markup/placements.py:52-105`；`packages/core/wenyi_core/formats/markup/objects.py:21-100` | `PlacementRecord.positions/settle`, `pending_object`, `export_object_placements` | digest 绑定、aligned 位置校验、pending/fallback 语义 | `VERIFIED` |
| `packages/core/wenyi_core/formats/assemble/html_inline.py:172-227, 425-445` | `_annotation_restorations`, inline 恢复 | 非可用放置回退、对象警告省略、pending 节点抛错 | `VERIFIED` |
| `packages/core/wenyi_core/formats/assemble/html_source.py:56-138` | `_render_html_source` | 源哈希、锚点重推导、内容/重复/孤儿校验 | `VERIFIED` |
| `packages/core/wenyi_core/formats/assemble/epub_native.py:81-140` | `options` | 锚点合并、无锚点段抛错/孤儿续段警告 | `VERIFIED`（Python 侧） |
| `packages/core/wenyi_core/formats/assemble/pdf_writer.py:102` | 源哈希检查 | PDF 导出前原文一致性 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/finalize/finalization.py:116-174` | `assemble_live`, `assemble_snapshot` | 源哈希前后校验、快照导出、选择仅内存 | `VERIFIED` |
| `packages/core/wenyi_core/formats/book_export.py:31-103`；`packages/core/wenyi_core/formats/assemble/writer.py:54-135` | `BookExport`, `validate_output_path`, `assemble` | 格式/输出路径/策略一致性检查 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/*`、`packages/core/wenyi_core/review/*` | 见 `REVIEW_PIPELINE.md` 证据表 | 扫描/证据/仲裁/fixer/Autofix 的强制校验 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/glossary_extractor.py:101-148, 178-283, 330-378` | `extract`, `_history_mappings`, `extract_and_store` | 抽取过滤、历史对齐严格校验、失败默认空列表 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/glossary_note.py:42-283`；`packages/core/wenyi_core/glossary/notes.py:28-125` | `_object`, `update`, `_validated_lines`, `Fact`, `NoteJournal` | 严格笔记协议、引用/触发词/纠正校验、事实日志 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/glossary_notes.py:35-156` | `GlossaryNotes.admit/maintain/_publish` | 冲突准入、绑定哈希、追加发布、断点产物 | `VERIFIED` |
| `packages/core/wenyi_core/editing/models.py:119-253`；`packages/core/wenyi_core/editing/review.py:16-125` | `TermEdit`, `TargetEdit`, `Decision`, `Resolution`, `capture_review`, `review_view` | 人工决定/Review 处置/快照展示 | `VERIFIED` |
| `packages/backend/wenyi_backend/routers/style.py:17-55` | `get_analysis`, `update_analysis`, `update_chapter_digest` | 人工编辑分析/摘要及其事件，无质量校验 | `VERIFIED` |
| `docs/development/pipeline.md`（"Diagnostics and verification"） | 文档声明 | 离线检查只证明契约，不证明模型质量 | `VERIFIED`（文档原文） |

相关测试文件（仅列出、**未运行**）：`packages/core/tests/test_translator.py`、`test_translation_batch.py`、`test_translation_context.py`、`test_precision_agent.py`、`test_precision_pipeline.py`、`test_precision_records.py`、`test_precision_archive.py`、`test_annotations.py`、`test_annotation_aligner.py`、`test_annotation_repair.py`、`test_object_contexts.py`、`test_html_translation.py`、`test_book_export.py`、`test_export_guards.py`、`test_glossary_agents.py`、`test_glossary_fact_log.py`、`test_glossary_note_loop.py`、`test_review_*.py`。`AGENTS.md` 声明测试使用 `FakeClient`/临时目录、不调用真实服务；本审计未执行它们。
