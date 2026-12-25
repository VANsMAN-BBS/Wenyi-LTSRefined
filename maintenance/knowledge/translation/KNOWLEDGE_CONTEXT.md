# 知识上下文（Knowledge Context，C3）
> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

说明：除特别注明外，源码路径相对仓库根；正文使用 `packages/core/wenyi_core/` 前缀下的相对路径。本文盘点术语库之外、会进入模型请求或影响流水线决策的知识资源，逐项说明“生成 → 存储 → 检索 → 注入/使用 → 上限 → 生命周期”，最后列出明确不存在的能力。未运行测试/模型，生命周期结论来自代码控制流。

---

## 1. 资源地图

| 资源 | 形态/位置 | 消费者 | 是否进模型提示 | 详见 |
| --- | --- | --- | --- | --- |
| 翻译风格分析（`analysis.json` 的 `genre/tone/style_guide/...`） | 运行目录 `analysis.json` + `preparation/analysis/<hash>.json` 产物 | 翻译、润色、精度、Review 引导、Fixer、Autofix、摘要/梗概生成 | 是（`style` / `guidance.style`） | §2 |
| 章摘要（chapter digest） | 章节 `meta.source_digest*` + `preparation/digests/<hash>.json` | 翻译批次、精度、Review/Fixer/Autofix、梗概生成 | 是（`chapter_digest` / `guidance`） | §3 |
| 整书梗概（`book_synopsis`） | `analysis.json` 的 `book_synopsis` + `book_synopsis_meta` | 翻译、精度、Review/Fixer/Autofix | 是 | §4 |
| TOC / 标题 / 书名 / 主题翻译 | `manifest.json` 的 `chapters[].title_translated`、`meta.toc_entries[].title_translated`、`meta.book_title_translated`、`meta.epub_subjects_translated` | 导出、标题规划、术语库（TOC 词条） | 间接（作为术语进入提示；书名/主题不进翻译提示） | §5 |
| 书目元数据/核心属性 | `manifest.title/fmt/source_sha256/source_lang/target_lang/meta/*` | 导出、规划、Review 指纹、BabelDOC 回填 | 基本不进提示 | §6 |
| 注释/对象上下文 | 章节 `segment.meta.annotations/epub_annotations/pdf_annotations` + `annotation_contexts.json` | 翻译、Review、Fixer、Autofix、注释对齐 | 是（`annotation_contexts` / `render_annotation_contexts` / `readonly_object_context`） | §7 |
| BabelDOC 版面/角色分组 | 章节/段落 `meta.babeldoc*`、`layout_label`、`pdf_toc_title` 等 | 批次分组、滚动上下文、后文查找、翻译/不翻译判定、导出回填 | 否（间接决定哪些段进入提示/作为上下文） | §8 |
| 工作区编辑决策与 Review 证据 | `editing` 的 `Book.decisions`、`Book.review`（工作区基线/修订对象内） | 编辑工作台、人工决策、工作区 handoff | **否**（不进入翻译/Review 提示） | §9 |
| Prompt 规则/指引/文体/模板 | `i18n/data/**`、`PolicyPlan`（内存+冻结产物） | 全部模型步骤 | 是（通过模板渲染） | §10 |
| 用户提示覆盖与读音策略 | `Config._prompt_overrides` / `_show_reading`（进程内） | 被覆盖的模板与源文显示 | 是 | §11 |
| 项目/平台设置 | Web/Desktop 项目配置文档与全局设置 | 运行配置、模型路由、项目级开关 | 间接（决定策略/模型/功能） | §12 |

---

## 2. 翻译风格分析（style analysis / style brief）

**生成**（`VERIFIED`）：
- 初始化时 `PreparationService._analyze_document(store, units, digests, source_hash)`（`pipeline/prepare/preparation.py:242-279`）：
  - 取 `sample = sample_text(units, _STYLE_SAMPLE_TOKENS)`（`preparation.py:36` 定义 `_STYLE_SAMPLE_TOKENS = 6000`；采样受 `select` 跳过段影响，`units` 是 `wanted_units`）；空样本直接返回 `{}`（不调用模型）。
  - 缓存键 `preparation/analysis/<content_hash({source: source_hash, sample, digests, policy: analysis.task_fingerprint("analyzer"), routing: config.llm.model_dump(mode="json")})>.json`；命中 dict 即返回；否则调用 `runtime.analyst.analyze(sample, chapter_digests=digests)`（当有 digests）或 `analyze(sample)`；结果写 artifact 并在 `finally` 中 `usage.flush(scope="analysis")`。
  - `Analyst.analyze` → `Analyzer.analyze`（`steps/agents/analyzer.py:34-79`）：系统/用户提示 `analyzer_system`/`analyzer_user`（若有 `chapter_digests`，用户提示附加 `[Draft chapter digests: factual context, not naming authority]` + 编号摘要）；`_ask_json(operation="analysis.style")` **无 default**（失败上抛）；仅接受 8 个字段 `genre, tone, style_guide, narration, pacing, register, dialogue_style, rhetoric`；`style_guide` 接受字符串或字符串列表（列表按行连接）；其他字段经 `_text` 归一化；**丢弃包括 people/terms 在内的未请求字段**（注释明确旧 schema 人物/术语不再保留）。
- 初始化完成后写 `analysis.json`：`analysis` + `language_policy = manifest["language_policies"]["analysis"]`（policy 产物引用路径）+ `style_policy = config.language_policy("analysis").task_fingerprint("analyzer")`，然后 `save_analysis` 并记录 `analysis_saved`（`preparation.py:208-218`）。
- 策略修订触发重建：`PreparationService.activate(store, phase="translation")` 调 `translation_revision`（`pipeline/run/language_policies.py:21-42`）；若分析计划引用变化，`_rebuild_analysis`（`preparation.py:294-316`）重新确保章摘要（若启用 `book_understanding`），读取当前 `wanted_units`，若 `analysis["style_policy"] != 当前 task_fingerprint("analyzer")` 则重新调用 `_analyze_document`，最后写回 `language_policy`/`style_policy` 并 `save_analysis`，提交 checkpoint 并记 `language_policy_revision_refreshed`。它不重写正式章节译文或术语库。

**检索/使用**：
- `Analyst.style_brief(analysis)`（`steps/analyst.py:29-31`；`Analyzer.style_brief` `analyzer.py:60-79`）把存在的字段拼成多行：`Genre:`、`Tone:`、`Style guide:`、`Narration:`、`Pacing:`、`Register:`、`Dialogue style:`、`Rhetoric:`；不存在字段不输出；空 analysis 得到 `""`。
- 翻译：`TranslationService.run` 开头 `style = runtime.analyst.style_brief(store.load_analysis() or {})`（`pipeline/translate/translation.py:119`），每章 `_ChapterRun.style`，`_plan_batch` 放进 `BatchPlan.style`；`Translator._call_batch` 渲染到 `translator_user` 的 `style` 槽（空则 `(none)`；`steps/agents/translator.py:120-138`）。
- 润色：`Polisher.refine(... style=plan.style)` → `polisher_user` 的 `style`（`pipeline/translate/translation_batch.py:90-92`；`steps/agents/polisher.py:31-48`）。
- 精度：`_PrecisionRun.inputs.style = plan.style`（`precision.py:178-188`），整个 `plan` 进入绑定（含 style）→ 风格修改会使精度缓存失效。
- Review：`_open_session` 把 `guidance.style = style_brief(analysis)` 写入 `config_snapshot`（`review_workflow.py:167-174`）；`BookEvidenceIndex` 持有 `analysis`，`book_context(section="style_guide")` 只暴露 `analysis["style_guide"]`（不是完整 style brief），`ReviewRoundService` 把 `style = self._style_brief(analysis)` 传给 `fixer.propose`（`review_rounds.py:277-279`）；`AutofixVerification` 同样计算 `style` 传给 fixer（`autofix_verification.py:42-43, 246`）。Review/Fixer 将 `style` 放进各自提示（`review_fixer_user` 的 `style` 槽）。
- 摘要/梗概：`BookUnderstandingService` 用 `style_brief(analysis)` 作为梗概生成输入并纳入梗概指纹（`book_understanding.py:88-104`）；梗概由 `Synopsizer.book_synopsis(digests, style)` 生成。

**上限/生命周期**：
- 采样大小由 `sample_text(units, _STYLE_SAMPLE_TOKENS)` 决定（默认 6000 token，`preparation.py:36`）；`book_understanding` 的 `synopsis_source_tokens`/`synopsis_reduce_tokens`（默认 8000/12000）用于摘要/梗概分块与合并，不用于 style sample；梗概提示中 `analysis_brief`（style）另有 4000 token 预算，超出时追加省略说明（`steps/agents/synopsis.py:108-124`）。
- `analysis.json` 是正式状态：Web/Desktop 路由 `GET/PUT /projects/{pid}/analysis` 可整体读取/覆盖（`packages/backend/wenyi_backend/routers/style.py:17-42`），只写 `save_analysis` 并记 `analysis_edited`；不重新生成 artifact，也不更新 `style_policy`/`language_policy` 字段。若人工只改 `style_guide`/`book_synopsis` 等，`style_policy` 仍是旧值，`_rebuild_analysis` 不会因人工编辑重跑模型；`ensure_understanding` 是否重生成梗概取决于 `book_synopsis_meta.inputs_sha256` 是否仍等于当前指纹（人工改梗概文本但 meta 未变时，指纹若仍匹配旧计算值即保留人工文本；若指纹不匹配则可能覆盖人工梗概——`VERIFIED` 判定代码、交互 `INFERRED`）。
- 风格字符串本身无渲染截断上限（随提示上下文预算）；`book_context(style_guide)` 截到 6000 字符（`review/evidence.py:317-345`）。

---

## 3. 章摘要（chapter digests）

**生成**（`VERIFIED`，`pipeline/prepare/book_understanding.py:132-246`）：
- 输入源文 `_chapter_sources(chapters, registry)`（29-39）：用 `paragraph_units(chapters, registry)` 把章节切成 unit/slices，跳过任一 slice 带 `SKIP_META_KEY` 的 unit；按 `unit.group`（chapter）映射为 `chapter_texts` 文本（标题+正文完整段落）。
- 指纹：`policy = language_policy("analysis").task_fingerprint("chapter_digest")`；`fingerprint = content_hash([policy, inference_snapshot(config.llm, ("synopsis.chapter",))])`；每个章节源文本 SHA-256 `source_hash`。
- 复用顺序：
  1. 章节 `meta` 已有 `_digest_complete`（非空 `source_digest`、`source_digest_complete is True`、`source_digest_version == _DIGEST_VERSION(2)`）且 `source_digest_sha256 == source_hash` 且 `source_digest_policy == fingerprint` → 直接跳过。
  2. 查 artifact `preparation/digests/<content_hash([2, source_hash, fingerprint])>.json` 的 `digest` 字段；有则 `save_digest` 写回章节 meta 并跳过模型。
  3. 否则提交 `ThreadPoolExecutor(max(1, prescan_concurrency))` 并发调用 `analyst.digest_chapter(src)`（`Synopsizer.digest_chapter`，`operation="synopsis.chapter"`；超长章节按 token 预算分块并可失败返回空串，`steps/agents/synopsis.py` 经 `steps/analyst.py:33-35` 包装）。
  4. 主线程按完成顺序接收 future：成功（`digest.strip()` 非空）则写 `preparation/digests/<key>.json = {"digest": digest}` 并 `save_digest`（更新 `chapter.meta` 的 `source_digest`、`source_digest_complete=True`、`source_digest_policy`、`source_digest_version`、`source_digest_sha256`，`store.save_chapter`），记录 `book_understanding_chapter_digest_saved`；失败/空则记录 `book_understanding_chapter_digest_failed`。**注意**：每个成功结果立即写章节并保存，失败章节不影响已成功章节落盘。
  5. 若任何 future 异常：先排空并保存其余成功，再抛出第一个异常（236-237）；若有失败但无异常：抛 `ValueError("Chapter digests could not be generated for chapters: ... Retry prepare/translate; completed digests have been saved.")`（238-243）。
  6. 返回 `{容量索引: chapter.meta["source_digest"]}` 按 `sources` 顺序（manifest 顺序，245-246）。
- `ensure_chapter_digests(store, chapters, progress)`（132-139）只返回按序列表，并在 `finally` flush `prescan` 用量（147-150）。`ensure_understanding`（67-130）在 `book_understanding=False` 时记录 `book_understanding_skipped` 返回 `""`；启用时先确保摘要，空则返回 `""`。

**存储**：章节 `meta.source_digest`（提示/审校读取）、`meta.source_digest_complete/policy/version/sha256`（完整性/失效判定），以及 artifact `preparation/digests/<hash>.json`（仅 `{"digest": str}`）。Web 路由 `GET /projects/{pid}/analysis` 同时返回 `chapter_digests` 列表（`storage.read_chapter_digests()`），`PUT /projects/{pid}/chapter-digests/{ci}` 可直接写 `chapter.meta["source_digest"] = body.digest`、保存章节并记 `chapter_digest_edited`（`packages/backend/wenyi_backend/routers/style.py:17-55`）；它**不**更新 `source_digest_sha256/policy/complete/version`，也不验证空串。

**检索/使用**：
- 翻译：`_plan_batch` 取 `run.chapter.meta.get("source_digest","")` 作为 `BatchPlan.chapter_digest`（仅 `body` 为真时；`translation.py:411-430`）→ `translator_user` 的 `chapter_digest` 槽（空则 `(none)`）。
- 精度：`plan.chapter_digest` 进入 `PrecisionInputs` 与绑定。
- 梗概生成：`BookUnderstandingService.ensure_understanding` 收集所有 index 的 digest 列表作为 `analyst.book_synopsis(digests, style)` 的输入（`book_understanding.py:83-118`）。
- 审校：`_open_session` 把 `{str(chapter.index): chapter.meta.get("source_digest","")}` 写入 `guidance.chapter_digests`；`BookEvidenceIndex.chapter_digests` 供 `book_context("chapter_digest", chapter=...)` 查询（≤6000 字符）；Fixer/Autofix fixer 的 `chapter_digest` 槽使用 `evidence.chapter_digests.get(chapter, "")`（`review_rounds.py:364`；`autofix_verification.py:248`）。
- `ReviewAgentLoop` 的 user 提示不直接包含完整摘要（仅 `book_context` 工具按需读取）；`reviewer_user`（初始扫描）不含 digest（仅有 glossary、pairs、notes、object contexts；`steps/agents/reviewer.py:104-118`）。

**上限/生命周期**：
- 摘要生成长度由语言文件的 `digest_length` 引导（如 `i18n/data/languages/ja.json` 为 `"200 characters"`），这是提示约束，非软件截断。
- 摘要输入受 `synopsis_source_tokens` / `synopsis_reduce_tokens`（默认 8000/12000，`config.py:174-176`）影响分块/合并；模型/策略/源文变化使指纹变，旧 meta/artifact 不再复用；旧 artifact 不删除。人工改 `source_digest` 不改指纹字段 → 源和模型不变时后续会被当作“已验证摘要”继续使用（`VERIFIED` 代码逻辑；是否期望由产品决定）。

---

## 4. 整书梗概（book synopsis）

- **生成**：`BookUnderstandingService.ensure_understanding`（`book_understanding.py:67-130`）。需 `book_understanding=True` 且至少有一个非空 digest（`_chapter_digests` 返回空 dict 时返回 `""`；源章节无文本时可能如此）。读取 `analysis = load_analysis() or {}`；`style = style_brief(analysis)`；计算 `fingerprint = sha256(json({language_policy.task_fingerprint("book_synopsis"), chapters:[[index,digest]...], style, source_lang, target_lang, routing: inference_snapshot(llm, ("synopsis.book",))}, sort_keys))`。
- **复用**：仅当 `analysis["book_synopsis"]` 非空、`book_synopsis_meta.version == _SYNOPSIS_VERSION(3)`、`book_synopsis_meta.inputs_sha256 == fingerprint` 时直接返回，不再调用模型（105-114）。
- **生成/失败**：否则调用 `analyst.book_synopsis(digests, style)`（`Synopsizer.book_synopsis`，`operation="synopsis.book"`；`steps/agents/synopsis.py` 做 token 分组归并；失败/空返回 `""`）。非空则写 `analysis["book_synopsis"]`、`analysis["book_synopsis_meta"] = {version, inputs_sha256}`、`save_analysis`、事件 `book_synopsis_saved`；空则只记 `book_synopsis_failed` 和 warning，返回 `""`，**不覆盖**已有 `book_synopsis`，下次 prepare/translate 会重试（115-130）。
- **检索/使用**：`Orchestrator._run_locked` 调 `preparation.ensure_understanding(store)` 并把返回值作为 `book_synopsis` 传给 `TranslationService.run`（`pipeline/orchestrator.py:138-145`）；`TranslationService.run` 把它存入 `_ChapterRun.synopsis`，`_plan_batch` 写入 `BatchPlan.book_synopsis`（仅 body），`translator_user` 的 `book_synopsis` 槽（空则 `(none)`）。润色 `refine` 不接收 synopsis（只传 style/following/glossary）；精度把 `plan.book_synopsis` 放进绑定和输入。Review：`guidance.book_synopsis = str(analysis.get("book_synopsis","") or "")`；`BookEvidenceIndex.book_context("book_synopsis")` 返回 ≤6000 字符；Fixer/Autofix 的 `book_synopsis` 槽（`review_rounds.py:278`；`autofix_verification.py:44, 247`）。标题翻译不接收 synopsis。
- **生命周期**：依赖章摘要/风格/语言/梗概路由；任一变则指纹变并重新生成（即使 `analysis["book_synopsis"]` 是人工编辑的）。人工编辑 `book_synopsis` 但保留旧 `book_synopsis_meta` 时：若输入指纹仍匹配则保留；不匹配则重新生成覆盖（`INFERRED` 依据代码）。`book_understanding=False` 时完全跳过；翻译继续但无 synopsis。

---

## 5. TOC / 标题 / 书名 / 主题翻译（title & navigation context）

**生成/规划**（`pipeline/translate/title_translation.py`，`VERIFIED`）：
- `plan_titles(manifest, chapters, skipped=())`（117-243）深拷贝 manifest，解析 `meta.toc_entries`（非空 `title` 的 dict），从:
  - **标题复用**：若 TOC 条目有 `segment_anchor` 且对应章节标题段译文完整（`_heading_targets` 汇总 `kind=="heading"`、`anchor` 且 `complete` 的逻辑标题，按 `anchor` 合并 `cont` 续段；`76-114`），且 `_flat(linked_source) == _flat(entry.title)`，则复用该译文到 `entry.title_translated`。
  - **章节标题**：`sync_chapter_titles()` 优先用同 `toc_entry_id` 的已译 TOC 标题；否则若章节首个 heading 的锚点与章节 title 匹配且该 heading 译文完整，复用。
  - **待译项**：无 `title_translated` 的 TOC 条目（跳过 `skipped` 章节所属条目）、无 `toc_entry_id` 且无 `title_translated` 的章节标题。
  - **EPUB 核心属性**：当 `fmt=="epub"` 且有 `meta.opf_path`：`book_title_translated` 空时，若首章标题与书名相同且已有译文则复用，否则追加 `TitleRequest(epub_meta, book_title, field="book_title_translated")`；`epub_subjects` 为非空列表而 `epub_subjects_translated` 缺失/长度不等/有空项时，对缺项按 `list_index` 追加 `TitleRequest(..., field="epub_subjects_translated", list_size=len(subjects))`。
- `TitleTranslationService.run`（294-366）：调用 `plan_titles`；若 `plan.changed` 先 `save_manifest(plan.manifest)`（复用标题/同步章节标题的变更）；无待译项时仍 `_store_navigation_terms` 并记 `titles_skipped`；否则 `title_batches` 按 `_TITLE_REQUEST_TOKENS=4000` token、`_TITLES_PER_REQUEST=40` 条分批，逐批 `translator.translate_titles(titles, glossary=terms)`（`terms = glossary.all_terms()` 在循环前取一次，`title_translation.py:324`），`plan.apply(batch, translated)` 后立即 `save_manifest`，并记录 `titles_translated` 事件（含每对 source/target）与进度。`TitleTranslator.translate` 走 `client.complete_json`（loose parse），要求 `{"titles":[...]}` 或裸 list，长度一致，返回 strip 后字符串；否则 `TitleOutputError`（`steps/agents/title_translator.py:21-39`）。`plan.apply` 对空译文回退为源文（`title_translation.py:61-73`）。
- **TOC 回写术语**：全部标题提交后 `_store_navigation_terms(plan, glossary)` 把 EPUB TOC 词条 `(title, title_translated)` upsert 到术语库（跳过已相同/已开放冲突），见 [TERMINOLOGY_SYSTEM.md](./TERMINOLOGY_SYSTEM.md) §3.5。

**存储/使用**：
- 存储于 `manifest`（`chapters[].title_translated`、`meta.toc_entries[].title_translated`、`meta.book_title_translated`、`meta.epub_subjects_translated`）；没有独立标题缓存文件。恢复时 `plan_titles` 跳过已有 `title_translated` 的项，复用规则只基于已保存的章节标题译文与 manifest。
- 导出：`formats/assemble/policy.py:export_plan`（38-90）把完整 manifest 身份（`source_sha256/source_lang/target_lang/fmt/title/meta`）+ 章节（index、`_ch_title(row)`、href、template、meta 去掉 `source_digest*`、segments 去掉 `target_before_polish`）组成导出策略身份；写出器从 manifest/chapter 读标题（`epub_native.options` 的 `chapter_titles` 与 `toc_entries` 逻辑 `epub_native.py:54-128`，`about` 页、DOCX/HTML 标题由 writer_common 管理）。
- 翻译正文**不直接**使用书名/作者/主题元数据作为提示；只有 TOC 标题经术语库间接进入（且仅 EPUB）。

**上限/生命周期**：标题批次上限 40 条/4000 token；`TitleTranslator` 的 `max_request_tokens` 等见 `steps/translator.py`；没有单独的“书名/主题提示预算”。标题翻译失败（`TitleOutputError` 或 provider 异常）会中止并已在事件中记录；已提交的批次保留（按批 `save_manifest`），恢复时从剩余 `title_translated` 为空项继续。主题/书名的 `epub_subjects_translated` 仅重生成“缺失或空”的索引项，已有非空项不重译（`title_translation.py:223-242`）。

---

## 6. 书目元数据与核心属性

- `manifest` 由 `RunStore._document_manifest(doc, digest, document_meta)` 生成（`storage/run_store.py` 内）：`title`（原书名）、`fmt`、`source_sha256`、`source_lang`、`target_lang`、`meta`（`document_meta`，在 `stage_document` 时从 `doc.meta` 弹出 `epub_annotation_contexts` 后剩余部分写入）、`chapters[]`（`index,title,href,toc_entry_id,status`；初始 `pending`，`status` 后由流水线更新）。`stage_document` 会把 `epub_annotation_contexts` 单独写 `annotation_contexts.json`（`storage/run_store.py:445-468` 及后续 `_document_manifest`）。
- `meta` 中实际被消费的核心属性（由格式读取器写入、导出/规划读取；`VERIFIED` 用法）：
  - EPUB 导航/模板：`opf_path`、`toc_entries`（含 `entry_id,title,title_translated,segment_anchor,toc_path,node_index,resource_href,fragment,external,...`）、`toc_paths`、`epub_resources`、`epub_subjects`/`epub_subjects_translated`、`book_title_translated`、`epub_objects` 版本（`input_preparation.py:63-67`；`title_translation.py:130-242`；`epub_native.py:17-70`）。
  - HTML 解析策略：`html_parse`（版本、编码、`preserve_inline_markup`）、`chapter_tags`（`html_source.py:24-53`）。
  - PDF/BabelDOC：`babeldoc: true`、`babeldoc_session_id`、`babeldoc_bridge_url`、`pdf_toc_title`、章节/段落 `layout_label`、`babeldoc_id`、`babeldoc_row`、`page` 等（`pdf_babeldoc.py:504-510`；`babeldoc_context.py`）。
  - MinerU：`MINERU_EPUB_DIGEST` 等（`input_preparation.py:55-67`）。
  - 生成字段：`source_digest*`（§3）、`editable` 选择标记 `SKIP_META_KEY="skip_translation"`（`models/document.py:22`；`pipeline/run/selection.py`）。
- 消费位置：`export_plan` 身份计算把 `title/meta` 全部纳入（见 §5）；`Review` 元数据只保存 `title`、`source_sha256`、语言、章节/段数，不把 `meta` 放提示；`BookEvidenceIndex`/`Translator` 不读取 manifest 元数据；书名/主题不进入正文翻译提示（`VERIFIED` 检索：`steps/agents` 与 `pipeline/translate` 中无 `manifest.title` 读取，除 `title_translation.py`）。
- **核心属性成品**：`manifest.meta` 中还有 `epub_subjects_translated` 等由标题服务写入的翻译结果；`about` 页是导出期按语言生成的静态模板（`formats/assemble/about.py`，不属于模型知识）。

---

## 7. 注释 / 对象上下文（annotation & object context）

**数据来源与存储**（`VERIFIED`）：
- 格式摄取器把注释信息挂在**逻辑段第一片**的 `segment.meta`：新键 `annotations`，兼容旧键 `epub_annotations`（EPUB）与 `pdf_annotations`（PDF）；`annotation_metadata(segment)` 按 `annotations → epub_annotations → pdf_annotations` 取第一个 dict（`models/contexts.py:20-26`）。典型结构：`{source_length, items:[{id, relation: noteref|inline_object, target_key, mode: point|range, source_start, source_end, marker, ...}], target_digest, placements, object_repairs, object_marker_errors}`。
- 注册表 `annotation_contexts.json`：来自 `doc.meta["epub_annotation_contexts"]`（`stage_document` 弹出后写入，`storage/run_store.py:445-468`）；内容为 `{"contexts": {target_key: {"source_blocks": [...]}}, ...}`（结构由 `reference_source` 读取 `registry["contexts"][key]["source_blocks"]`，`models/contexts.py:29-47`）。单次运行内通过 `store.load_annotation_contexts()` 读取（`Storage` 协议 `save_annotation_contexts/load_annotation_contexts`）。

**投影为模型引用**（纯函数 `annotation_contexts_for_segments(segments, registry)`，`models/contexts.py:50-130`）：
- 把 `cont` 连续段并为逻辑段，计算每片在逻辑源文中的起止 `boundaries`；逻辑首段必须有 `annotations` 元数据且 `source_length == 逻辑源文总长`，否则该逻辑段全部跳过（不注入）。
- 只处理 `relation ∈ {noteref, inline_object}`、非空 `target_key`、`reference_source(item, registry)` 非空的项：
  - `source = registry["contexts"][target_key].source_blocks`（非空字符串块以 `\n\n` 连接）→ 否则若为 object 则 `item.object_source` 非空时用该字符串 → 否则 object 返回 `"Original immutable object"` → 普通 noteref 返回 `""`（跳过）。
  - `source_start/source_end` 必须为 int、`0 <= start <= end <= cursor`；object 还要求非空字符串 `marker`。
  - `mode=="range"` 且 `start < end` 时，范围与所有相交切片匹配；否则归属第一个满足 `start <= piece_end` 的切片；每个切片内按 `target_key` 去重；输出 `{target_key, source}`，对象额外加 `{marker, source_offset: str(start - piece_start)}`。
- `object_contexts_for_segments(segments, registry)`（133-141）只保留含 `marker` 的引用（对象），不暴露普通注记。

**注入各阶段**（`VERIFIED`）：
- **翻译**：`TranslationService._references(chapter, registry)` 调 `annotation_contexts_for_segments`；当 `customization.note_context` 为 `False` 时只保留对象项（`translation.py:318-325`）。结果按段切片放入 `BatchPlan.annotation_contexts`（`translation.py:418-430`）。`Translator.draft_batch` 调 `_validate_annotation_contexts`（要求顶层 length==源段数、各段 list、每项 dict 有非空 `target_key` 与字符串 `source`，带 `marker` 时还要字符串 `source_offset`；`steps/agents/translator.py:40-88`），`marked_sources(sources, contexts)` 将对象以保护标记嵌入待译源文；`translator_user` 的 `annotation_contexts` 槽由 `render_annotation_contexts` 去重（按 `target_key`，验证同 key 的 source 一致并聚合 `applies_to` 段索引；`steps/agents/prompts.py:47-70`），并为含对象标记的批次加 `protected_object_rules` 到 `object_guidance`（`translator.py:110-138`）。`allow_empty`/`read_note` 等路径沿用同一上下文校验。
- **润色**：`Polisher.polish` 使用 `protected_object_rules(targets)` 作为 object guidance（`steps/agents/polisher.py:43`）；`polish_continue` 使用 `protected_object_guidance([...turn])`（81）；对象占位符由 `RichText`/`strip_ruby_markers` 处理；注释的富文本不进入润色提示（只对象规则）。
- **精度**：`PrecisionTranslator.object_guidance([...markers...])` 放进用户提示；`plan.annotation_contexts` 进入绑定（含 `protected_objects` guidance）与 `PrecisionInputs`（`precision.py:202-206`；`steps/agents/precision.py:83-98`）。
- **Review**：`_open_session` 保存 `annotation_context_registry` 到 `ReviewInputs`；计算 `object_references_sha256`；`BookEvidenceIndex` 为每个 `(chapter,text_index)` 缓存 `object_contexts_for_segments`，`reviewer` 用 `object_contexts(..., chunk)` 并 `readonly_object_context` 追加到 user（`review/evidence.py:57-65, 113-123`；`review_chunks.py:248-258`；`steps/agents/reviewer.py:116-118`）。`ReviewAgentLoop`/arbiter 的 `ReviewAgentLoop.review_chunk` 提示也追加只读对象上下文（`review_loop.py:123-125`）；`ReviewFixer`/`AutofixVerification` 的 `propose` 接收 `object_contexts`，`ReviewAgentLoop` 中该上下文属于不可编辑证据（`Reviewer.reference_prompt` 用于指纹）。
- **对齐**：`AnnotationService.align_segment_annotation` 读取 `annotation_metadata` 与（若有对象）`load_annotation_contexts()` 组装 `object_reference`/`validation_errors` 请求，写入 `placements`、`target_digest`、`object_repairs`、`object_marker_errors`；导出时 `readonly` 重建（见 [QUALITY_CONTROL.md](./QUALITY_CONTROL.md) §4）。

**上限/生命周期**：
- `render_annotation_contexts` / `readonly_object_context` **没有字符/条数上限**（`steps/agents/prompts.py:33-70`）：`source_blocks` 可较长，重复引用按 key 去重但不同 key 全量输出；实际受模型上下文长度限制（`INFERRED` 风险：大量注释/长对象 source 可能膨胀提示）。
- `annotation_contexts.json` 每书一份（覆盖式 `save_annotation_contexts`）；修改它不会自动让已完成 Review 失效，除非 `Reviewer.reference_prompt(object_contexts_for_segments(...))` 结果变化（`object_references_sha256`；仅当至少一个对象引用存在时才加该字段：`review_workflow.py:177-189`）。修改普通注记（非对象）的 `source_blocks`（仍进入 translator 的 `references`，但 `note_context=False` 时被过滤）或注记项但不影响对象 prompt 时，已完成 Review 的 `content_digest` 与 config 不变，仍可能被复用（`VERIFIED` 字段范围；`INFERRED` 后果）。

---

## 8. BabelDOC 版面/角色上下文（layout groups）

- **元数据来源**（`VERIFIED`）：BabelDOC 摄取（`formats/ingest/pdf_babeldoc.py`，经 bridge `/extract`；结果含段落、版面标签、标题/分节、对象/注释等）生成单章文档（或按 TOC 分章），章节 `meta` 含 `babeldoc: true`、`babeldoc_session_id`、`babeldoc_bridge_url`，段落 `meta` 含 `babeldoc_id`、`layout_label`（如 `plain text`、`title`、`table_caption` 等）、`page`、`babeldoc_row` 等。读取入口 `BabeldocContext.for_chapter(chapter)`（`pipeline/translate/babeldoc_context.py:59-102`）：仅当章节 `meta.babeldoc` 或任一段 `babeldoc_id` 时启用，否则返回 `None`（普通 EPUB/HTML/TXT/DOCX 不使用）。
- **派生结构**（每次读取章节时纯函数计算，不落盘）：
  - 标题索引：`kind == "heading"` 或 `layout_label == "title"` 的段，标题文本经 `_heading_text`（NFKC + casefold + 去编号前缀 + 去 `.:|`）规范化。
  - `body_start`：仅第 0 章且存在文本为 `abstract`/`摘要` 的标题时，从该标题位置开始；否则 0。
  - 辅助节判定：`_AUXILIARY_HEADINGS`（参考文献、致谢、作者贡献、利益冲突、数据可用性、基金、附录支持信息等英/中文标题）标记 `auxiliary`。
  - 逐段：遇到标题增加 `section`；`body[i] = index >= body_start and 不在标题集合 and layout_label == "plain text" and not auxiliary`；`labels[i] = layout_label or "unknown"`。
  - `groups(segments)`（104-113）按连续 `(section, "body" if body else label, body)` 分组；`next_source(segments, end)`（115-138）只在同一节内寻找下一个 `body` 段，不跨节；若队首是表格题注（`table_caption`）且是下一页开头，可把该题注的句首作为补充。`recent_targets(segments, end)`（140-149）只取同节 `body` 段的正式 `target`（可含已对齐文本）。
- **使用**：
  - `TranslationService._chapter_batches`：先 `BabeldocContext.for_chapter`，`policy.groups(segments)` 分组后再 `resume_batches` 按 token/完成态切批（`translation.py:215-224`）；批次不跨不同角色/节；
  - `_plan_batch`：`body = policy is None or policy.body[start]`；非 body 段不提供 `following`（`""`）、`context`（`""`）、`synopsis`（`""`）、`chapter_digest`（`""`），但 `style` 仍传；`references` 仍在；`following` 来源为 `babeldoc_following`（同节下一个非空目标/邻章），普通模式为 `Lookahead.following`（`translation.py:404-430, 619-651`）。
  - 滚动前文 `recent_context` 用 `policy.recent_targets`（在 `translation.py:585-617`）。
  - `_glossary_checkpoint_covers`（226-241）用范围覆盖判断 BabelDOC 角色边界改变导致的分批差异。
  - `BookEvidenceIndex`/Review 不直接使用 `BabeldocContext`（Review 扫描所有 `text_segments`；`review_workflow` 的章节加载不带 BabelDOC 策略；`VERIFIED` 检索未见引用）。
  - 导出回填：`formats/ingest/pdf_babeldoc.py` 的 `fillback_from_store`/`pdf_writer` 用 `manifest.meta.babeldoc_session_id`/`babeldoc_bridge_url` 与保存译文映射回填 PDF（`pdf_babeldoc.py:596-610, 683-691`；`formats/assemble/pdf_writer.py:94-120`）。
- **限制**：版面标签只是“证据，不是完整语义模型”；未知/回退标签的段仍可翻译但不能成为正文上下文（`babeldoc_context.py:46-53` 注释）；`body_start` 只在有 Abstract 标题时识别论文前言；辅助标题集合是硬编码启发式；`layout_label` 缺失→`unknown` 且 `body=False`。BabelDOC 抽取缓存与 bridge session 生命周期见 [TRANSLATION_MEMORY.md](./TRANSLATION_MEMORY.md) §4.1。

---

## 9. 工作区决策与 Review 证据（人工知识输入）

**数据模型**（`editing/models.py`，`VERIFIED`）：
- `Decision(op="decision.add", topic, decision, reason, exceptions=[...], evidence=[...])`（168-174）：显式人工决策；`evidence` 是**位置键**（`book.cells` 的键：`term:<source>`、`segment:ch:idx`、`chapter:<idx>`、`toc:<id>`、`status:<idx>`、`metadata:<field>` 等，见 `editing/snapshot.py:183-209`）；`apply_edits` 要求每个 evidence 键在当前 book 中存在，否则抛 `ValueError("Unknown decision evidence location")`（`editing/operations.py:25-30`）；存为 `book.decisions["decision:<topic>"] = edit.model_dump()`。
- `Resolution(op="review.resolve", review_id, issue_id, decision ∈ {accepted,dismissed,deferred}, reason)`（177-182）：要求 `book.review` 存在、`review_id` 匹配且该 `issue_id` 在 `book.review["issues"]` 中（`operations.py:31-38`）；存为 `book.decisions["review:<rid>:<issue_id>"]`。
- 工作区创建（`Workspaces.create`，`editing/workspace.py:46-75`）：首次从当前正式状态 `Book.capture(self.store)` 取 `terms/manifest/chapters/analysis/contexts/policies/checkpoints`；若 `store.load_latest_review_result()` 存在，`capture_review`（`editing/review.py:16-59`）把最近 Review 的压缩快照写入 `book.review`：`{review_id,status,termination,summary,autofix,glossary_alerts,issues:[{issue_id,type,status,detail,suggestion,location:"segment:ci:si"|None,reasons,evidence,before_autofix,snapshot_target}]}`。`location` 经 `ReviewStore.review_items`/`segment_index` 映射到 chapter 的 `text_index`/segment index（`review/presentation.py:34-168`）。
- 存储：这些 `Book.decisions`/`Book.review` 随 `Book.freeze` 写入工作区基线/修订对象（`editing/snapshot.py:92-107`）；`review_snapshot` 也单独存一份（`Revision.review_snapshot`，`editing/workspace.py:59-66`）；`editing/execution.py:150-153` 私有运行后把旧 `decisions` 带过去，并用私有运行的最近 Review 结果更新 `review`。
- 展示/使用：`editing/review.py:review_view(book, units)`（100-125）读取 `book.review` 与 `book.decisions`，对每个 issue 建 `Finding`（含 `resolution`、`current_target`、`unit`、`changed_since_snapshot`），并计算 `by_status`、`unresolved_issues`、`unresolved_locations`、`unlocated`。`BookWorkspace.review` 返回 `ReviewSnapshot`；`.decisions` 返回副本（`editing/book.py:126-132`）。`Workspaces.handoff` 输出 `review`、`decisions`、`history`（`editing/workspace.py:237-252`）；`WorkspaceEdits.decide/resolve` 生成对应操作（`editing/book.py:281-322` 区域）。私有工作区运行不会把 `decisions` 送入翻译/Review 模型提示（`editing/execution.run` 只 `_seed` 术语/章节/分析/上下文/策略/检查点；`storage/workspace.py:55-95`）。
- **是否进入提示**：**否**（`VERIFIED` 检索 `steps/`、`pipeline/` 无 `Book.decisions`/`decisions` 读取；`editing` 的 `review`/`decisions` 只在编辑 API/工作区/界面/ handoff 中消费）。它们属于人工知识/审阅记录，不是模型上下文。
- **限制**：`ReviewSnapshot` 在创建工作区时冻结，之后新 Review 不会自动更新到旧工作区（除非重新建/运行）；解析只能引用当前 `book.review.issues`；`decisions` 无结构化类型（topic/decision 是自由文本 `_Text`），没有校验主题唯一性以外的语义（`EditPlan.unique_locations` 要求同批每个 `decision:<topic>` 只一次，`editing/models.py:196-210`）。

---

## 10. Prompt 规则、模板与 `PolicyPlan`（`i18n/data`）

**资源目录**（`packages/core/wenyi_core/i18n/data/**`，通过 `i18n/resources.py` 的 `read_text`/`read_json` 从包内读取，`read_text` 有 `lru_cache` 与路径遍历保护；`VERIFIED` 文件清单）：
- `tasks/*.txt`：各任务模板（`translator_system/user`、`polisher_*`、`precision_*`、`reviewer_*`、`review_agent_*`、`review_arbiter_*`、`review_fixer_*`、`glossary_extractor_*`、`glossary_history_*`、`glossary_note_*`、`analyzer_*`、`chapter_digest_*`、`book_synopsis_*`、`title_translator_*`、`language_detector_system` 等）。`i18n/policy/tasks.py:TASKS` 是模板 allowlist。
- `shared/*.txt` 与 `shared/*.json`：固定契约与通用文案，如 `translation_contract.txt`、`polish_contract.txt`、`review_contract.txt`、`target_language.txt`、`review_evidence_tools.txt`、`protected_objects.txt`、`object_references.txt`、`glossary_notes.txt`、`metadata_guidance.txt`、`guidance.json`、`honorific.json`。
- `languages/*.json`（en, ja, zh, ko, fr, de, es, it, pt, ru, vi 等）：`source_guidance`、`target_guidance`（可含 genre 模板槽）、`punctuation_rule`、`title_rule`、`term_guidance`、`reading_field`、`digest_length`、`synopsis_length` 等；`pairs/registry.json` + `pairs/ja__zh.json` 等提供语言对特化规则（如日语敬称处理）；`genres/literary/fragments.json` 为默认片段，`genres/academic/fragments.json` 覆盖对应片段；`catalog/iso639.json`；`export/about.{en,zh}.xhtml`。
- 组装规则：`i18n/genres.py:compose`（22-53）在加载时把 `${genre_*}` 槽（如 `genre_prose_kind`、`genre_japanese_reference_guidance`）替换为对应文体片段，未知/嵌套槽抛 `ValueError`；`i18n/policy/resolver.py:resolve_policy` 读取语言 profile、pair 规则、registry 操作、按阶段 `task_groups`（`Config._policy_tasks`，`config.py:348-378`）选择模板集并计算有效规则/资源哈希，得到 `PolicyPlan`（`i18n/policy/models.py`）。`PolicyPlan` 含 `templates`（已组装的完整模板文本）、`prompt_values`（语言规则、工具说明、阅读策略等槽值）、`fingerprint` 与 `semantic_fingerprint`；`content_hash` 为稳定 JSON 的 SHA-256。
- 冻结/存储：`Config.freeze_language_policies(source_identity)`（`config.py:380-387`）在语言检测后构建并缓存 `analysis/translation/review` 三个 plan；`initialize_policies`（`pipeline/run/language_policies.py:12-18`）把 analysis/translation plan 以 `language-policies/<fingerprint>.json` 持久化并写 `language-policies/checkpoint.json`；`translation_revision` 在每次翻译激活时验证/持久化并判断 analysis 是否需重建；Review `run_session` 入口 `persist_plan(review plan)`（`review_workflow.py:259`）；导出每个 edition `persist_plan(edition.policy)` 到运行存储（`finalization.py:74-75`）。`persist_plan`/`verify_plan_artifact` 在 `storage/language_policies.py`（`VERIFIED` 导入与调用）。
- 渲染：`i18n/prompts.py:render(name, *, src, tgt, plan, **kwargs)` 使用传入或按 `(src,tgt)` 解析的 `PolicyPlan`；`plan.templates[name]` 已组装；用 `string.Template.substitute` 单次替换；缺参数抛 `ValueError`；`translator_system`/`review_fixer_system`/`precision_generation_system`/`lang_guidance` 的 `lang_guidance` 槽取 `configured_lang_guidance`（避免覆盖指令重复应用）（`i18n/prompts.py:25-57`）。`Agent.render` 固定使用构造时捕获的 `self.language_policy`（`steps/agents/base.py:98-102`）；`PipelineRuntime` 在语言解析后调用各步骤 `refresh_languages()` 以更新（审计 §3.1）。
- 与缓存身份的关系：模板/规则/工具说明等通过 `PolicyPlan.fingerprint` / `task_fingerprint(prefix)` 进入分析、摘要、梗概、精度、术语历史、Review 配置等缓存身份（`preparation.py:253-263`；`book_understanding.py:92-104, 162-165`；`precision.py:196`；`glossary_extractor.py:199`；`review_workflow.py:70`）。因此修改 `i18n/data/**`（含工具说明/语言规则）可能使这些产物全部失效；`steps` 路径上还通过 `lru_cache` 缓存模板读取，进程内改文件不生效，需重进程（`INFERRED` 常规行为）。
- 上限：单条提示无硬截断；长上下文由各块预算（`max_tokens_per_batch`、`rolling_context_tokens`、glossary notes 4096、review evidence 64KB）控制；语言规则文本、任务模板长度属于资源文件本身，没有单独大小校验（`UNKNOWN` 是否有测试约束资源大小；`VERIFIED` 无运行时上限检查）。

---

## 11. 用户提示覆盖（instructions）与读音策略（readings）

**覆盖与读音**（`config.py:290-318`；`pipeline/customization.py`；`steps/customization.py`；`i18n/policy/overrides.py`，`VERIFIED`）：
- `BookCustomization`（`pipeline/customization.py:14-51`）字段：`select: Callable[[Unit], bool] | None`、`prompts: Mapping[task, Mapping[template, PromptOverride]]`、`readings: str | Readings = "hint"`、`note_context: bool = True`、`steps: Mapping[ModelStep, ModelStep]`；`apply(config)` 逐个校验 `_used`（覆盖的模板必须在 `analysis/translation/review` 某 plan 的 `templates` 中），合并成 `overrides` 后 `config.customize(overrides, Readings.resolve(readings))`。`select` 在 `update_selection`/`prepare` 时对 `units` 判定并写 `segment.meta[SKIP_META_KEY]`；被排除段落不请求、不审校、不产术语（`pipeline/run/selection.py`；`customization.py:18-23`）。
- `Prompt(instructions="", system=None)`（`steps/customization.py:9-19`）：`instructions` 追加到内置指引；`system` 替换系统模板（对允许覆盖的步骤；固定输出契约仍由 `PromptOverride` 附加保持可解析）。`PromptOverride` 应用：`apply_overrides` 把替换后的 system 与契约拼接，把 `instructions` 作为字面量 `Additional instructions` 段（`$` 转义为 `$$`），并从旧/新模板重新计算 `fingerprint`/`semantic_fingerprint`（`i18n/policy/overrides.py:28-48`）。
- **作用域**：`Config._prompt_overrides`/`_prompt_genre`/`_show_reading` 是 `PrivateAttr`，只存在于进程内配置对象；**Core YAML 没有这些设置**，`Config.from_dict`/`model_dump` 不序列化它们；`Config.customize`/`set_prompt_genre` 清空 `_language_plans` 缓存。Web/Desktop/CLI 不直接暴露通用 prompt 覆盖（项目配置仅 `prompt_genre` 等，见 §12）；SDK `Engine`/`BookWorkflow` 可设置：`BookWorkflow.__init__` 由 `engine.prompt_overrides(...)`/`engine.readings` 构造 `BookCustomization`（`pipeline/workflow.py:61-92`），每次 `_start` 复制 `Config` 并传 `customization` 给 `Orchestrator`，`PipelineRuntime.__init__` 调 `customization.apply(config)`（`pipeline/workflow.py:138-147`；`pipeline/run/runtime.py:48-50`）。
- **读音策略** `Readings`（`steps/customization.py:22-59`）：
  - `"hint"`（默认）→ `Readings.resolve` 返回 `None`，`_show_reading=None`，源文保留注音标记 `〘…〙` 作为内置提示（翻译/术语提示明确说明不要输出标记和假名）。
  - `"ignore"` → `show(reading) -> ""` + instructions “Pronunciation printed above words was removed from the source. Do not add any.”
  - `"inline"` → `show(reading) -> "（reading）"` + instructions 解释括号可能是读音/释义，只保留有意义的释义翻译、省略纯读音。
  - 自定义 `Readings(show=..., instructions=...)` 可编程控制。
  - 覆盖模板：`READING_TEMPLATES = (translator_system, precision_generation_system, polisher_system, polisher_continue_user, reviewer_system, review_agent_system, review_arbiter_system, review_fixer_system)`（`config.py:22-31`）；`customize` 把 `PromptOverride((readings.instructions,))` 合并进这些模板的覆盖（若已有覆盖则 `.merged(notice)`；`config.py:298-303`）。显示侧由步骤的 `_shown`/`_shown_all`（`steps/base.py:119-146`，使用 `config.show_reading` 与 `present_readings`）处理源文/近邻/对象引用等（如 `steps/reviewer.py:110-123, 180-250`；`steps/polisher.py/_agents` 中的 `next_source` 也经 `_shown`）；这只改变发给模型的源文呈现，不改存储的 `source`。
- **限制**：提示覆盖/读音指令是 `B` 层（prompt-requested），程序只保证文本进入相应模板与指纹变化；不改写源文文件；`glossary` 的 `reading` 字段只在 `source_lang=="ja"` 时渲染（与 `reading_field` 模板独立，见 [TERMINOLOGY_SYSTEM.md](./TERMINOLOGY_SYSTEM.md) §5.1）。未在 CLI/Web/Desktop 发现读音或自定义 `Readings` 的项目级设置（`UNKNOWN` 是否通过前端 SDK 插件暴露；检索项目配置字段未见 readings）。

---

## 12. Desktop / Web 项目设置

**项目配置文档**（`packages/backend/wenyi_backend/config_documents.py:1-91`，`VERIFIED`）：
- `config_document(config)` 序列化 `language`（`source/target`）、`llm`（完整 resolved model 定义）、`segment`、`pipeline`（`PipelineConfig` 全字段）、`output`；`runtime_document` 额外在 `pipeline.prompt_genre` 写入 `config.prompt_genre`（Core YAML 不含该字段）。
- `config_from_document` 读出 `pipeline.prompt_genre`（默认 `DEFAULT_GENRE`），从 `pipeline` 移除后 `Config.from_dict`，再 `config.set_prompt_genre(genre)`。
- `PROJECT_LLM_FIELDS = {"routes", "budget"}`：项目只能覆盖 `llm.routes` 与 `llm.budget`；provider/model 定义由全局 Settings 管理（`global_settings.py:32-46` 等）。`PROJECT_PIPELINE_FIELDS = {"translation_mode", "prompt_genre", "glossary_note_workers"}` 是创建时项目选择，`global_document` 会把它们从应用默认设置中移除；`project_document` 输出 `llm` 仅 routes/budget。`merge_project` 合并项目覆盖时对 `llm` 用 `merge_llm_settings`，其他 section 浅合并（`config_documents.py:70-91`）。
- Web/Desktop 路由 `POST/PUT` 项目时调用 `config_from_document`/`set_prompt_genre`（`routers/projects.py:97`；`project_service.py:78, 105`）；`routers/configuration.py` 的 workflow 展示只读最近 job 的 `config_snapshot` 或当前配置的 pipeline 开关（`156-194`）。`strategies.py` 把 `book_understanding/polish/annotation_alignment/review/review_autofix` 等列为 workflow 开关（`strategies.py:18-64`）。
- 平台层另有全局 Settings（provider/model 注册、默认配置模板、`GlobalSettings`）与项目存储（Postgres/SQLite）的配置快照；`config_rebuild.rebuild_settings` 从保存的 bootstrap settings 重建默认配置、丢弃已退役字段并校验 `prompt_genre`（`config_rebuild.py:15-86`）。这些是**控制面配置**，不是给模型的知识；它们决定模型路由、语言、流水线开关、genre profile 与项目级 `translation_mode`/`glossary_note_workers`。
- **Desktop/Web 项目知识入口**：除了术语库/Review/workspace 编辑外，Web 路由可编辑 `analysis` 与章节摘要（§2/§3）；未发现项目级“角色表/世界观/自定义知识库”设置（`UNKNOWN` 是否有前端静态演示数据；后端 schema 中没有相应表/字段）。`AnalysisUpdate.analysis: dict` 允许客户端提交任意 `analysis` JSON 内容（`schemas.py:296-298`），这些字段若被后续读取（`style_guide/genre/tone/.../book_synopsis`）会进入提示；未知字段通常被忽略，除非读取方直接读取（`style_brief` 只读 8 个字段；`BookEvidenceIndex.book_context` 只读 `style_guide`/`book_synopsis`；但导出 `policy.py:73` 的 `meta` 与 `analysis` 无关）。因此可把自定义文本放入 `style_guide`/`analysis` 字段作为“隐式知识”，但没有结构化校验/独立表（`VERIFIED` 写入与读取路径）。

---

## 13. 明确不存在的能力（知识上下文缺口）

以下是在本仓库源码、schema/settings 与检索范围内**未发现**的（`VERIFIED` 范围见下；不排除外部插件/未检出的远端分支）：

1. **显式角色表/人物卡（character tables / cast lists）**：无表/模型/字段；`Analyzer._FIELDS` 不含人物；注释说明旧 schema 的 people/terms 被丢弃（`steps/agents/analyzer.py:22-31, 57`）。人物/称呼只能由术语库（`type=person/appellation/honorific/speech` + `note`）和术语笔记间接表达。
2. **世界观/设定知识库（worldbuilding KB）**：无独立存储、schema 或提示注入通道。最接近的是术语 `note` 与 `analysis.style_guide`/`book_synopsis`，均为自由文本且不结构化。
3. **向量知识库 / RAG / 语义检索**：无 embedding 生成、向量存储或相似度召回；`packages/**/*.py`、`*.ts/tsx/rs/json` 与 `pyproject.toml` 检索无相关实现/依赖（与 [TRANSLATION_MEMORY.md](./TRANSLATION_MEMORY.md) §1 同一检索范围与限制）。`BookEvidenceIndex` 的 `term_occurrences` 是字面/别名扫描，不是语义检索。
4. **用户知识库 / 自定义资料库**：无项目级/全局“知识文档”上传、切分、引用 UI/API；无法把外部资料作为检索上下文注入。用户只能通过 `analysis` 字段、风格指南、术语库、术语 note、注释 `source_blocks`（由输入文件注释派生）或 prompt 覆盖（SDK）间接提供文本。
5. **结构化实体/关系图 / 人物关系表**：`glossary` 的 `type` 只是字符串标签，无关系边或人物关联表；术语 note 是行文本；workspace 的 `Decision`/`Resolution` 是自由文本 + 位置引用，无实体模型。
6. **跨书/全局知识继承**：所有知识存储位于单书运行目录或单项目存储；无全局知识库（除全局 LLM settings）。`Workspaces` 强制项目 `source_sha256` 与语言身份（`editing/workspace.py:37-44`）；不同书不共享 analysis/术语/摘要/梗概。
7. **外部知识服务/MCP 检索工具**：`BookEvidenceIndex` 仅绑定本地四个只读工具（`glossary_term`, `term_occurrences`, `segment_context`, `book_context`；`review/evidence.py:100-106`），`REVIEW_TOOLS`/`NOTE_TOOLS`/`BODY_TOOLS` 是静态声明；没有网络检索/工具调用外部知识源。

---

## 14. 证据表（知识与上下文机制）

| 证据（相对仓库根） | 符号 / 位置 | 证明内容 | 标记 |
| --- | --- | --- | --- |
| `packages/core/wenyi_core/pipeline/prepare/preparation.py:208-218, 242-316` | `_initialize_document`（analysis 写入）, `_analyze_document`, `_rebuild_analysis` | 风格分析生成/缓存/重建；`analysis.json` 字段 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/analyzer.py:22-79` | `_FIELDS`, `Analyzer.analyze`, `style_brief` | 8 字段 schema、忽略 people/terms、style brief 格式 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/prepare/book_understanding.py:29-246` | `_chapter_sources`, `_digest_complete`, `_build_chapter_digests`, `ensure_understanding` | 摘要/梗概的生成、指纹、缓存、失败处理 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/translation.py:119, 318-325, 404-430` | `run`, `_references`, `_plan_batch` | style/digest/synopsis/annotation 注入 `BatchPlan`；BabelDOC body 限制 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/title_translation.py:76-366` | `_heading_targets`, `plan_titles`, `_store_navigation_terms`, `TitleTranslationService.run` | 标题/TOC/书名/主题复用、分批、失败与术语回写 | `VERIFIED` |
| `packages/core/wenyi_core/formats/assemble/policy.py:24-90` | `export_options`, `export_plan` | 导出策略身份包含 manifest title/meta 与章节 | `VERIFIED` |
| `packages/core/wenyi_core/storage/run_store.py:445-468, 491+` | `stage_document`, `_document_manifest` | manifest 字段、annotation_contexts.json 落盘 | `VERIFIED` |
| `packages/core/wenyi_core/models/contexts.py:20-141` | `annotation_metadata`, `reference_source`, `annotation_contexts_for_segments`, `object_contexts_for_segments` | 注释/对象投影规则与校验 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/translator.py:40-88, 110-138`；`packages/core/wenyi_core/steps/agents/prompts.py:11-70` | `_validate_annotation_contexts`, `marked_sources`, `readonly_object_context`, `render_annotation_contexts` | 注释注入校验/渲染；无长度上限 | `VERIFIED` |
| `packages/core/wenyi_core/review/evidence.py:57-65, 113-123, 317-345`；`packages/core/wenyi_core/pipeline/review/review_workflow.py:164-189` | `BookEvidenceIndex` 对象上下文/`book_context`；`object_references_sha256` | Review 的对象/风格/梗概/摘要上下文与指纹 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/babeldoc_context.py:12-149` | `_AUXILIARY_HEADINGS`, `BabeldocContext` | 版面标签、分组、节内上下文/后文 | `VERIFIED` |
| `packages/core/wenyi_core/formats/ingest/pdf_babeldoc.py:392-471, 504-510, 596-691` | 抽取/章节 meta/session/fillback | BabelDOC 元数据与缓存 | `VERIFIED` |
| `packages/core/wenyi_core/editing/models.py:119-253`；`packages/core/wenyi_core/editing/operations.py:18-43`；`packages/core/wenyi_core/editing/review.py:16-125`；`packages/core/wenyi_core/editing/workspace.py:46-75, 237-252` | `Decision`, `Resolution`, `apply_edits`, `capture_review`, `review_view`, `Workspaces.create/handoff` | 工作区人工决策/Review 快照及使用边界 | `VERIFIED` |
| `packages/core/wenyi_core/config.py:22-31, 290-346, 348-387`；`packages/core/wenyi_core/pipeline/customization.py:14-58`；`packages/core/wenyi_core/steps/customization.py:9-59`；`packages/core/wenyi_core/i18n/policy/overrides.py:28-48` | `READING_TEMPLATES`, `customize`, `_policy_tasks`, `freeze_language_policies`, `BookCustomization`, `Prompt`, `Readings`, `apply_overrides` | 提示覆盖、读音、genre/任务分组与策略冻结 | `VERIFIED` |
| `packages/core/wenyi_core/i18n/genres.py:22-53`；`packages/core/wenyi_core/i18n/prompts.py:25-57`；`packages/core/wenyi_core/i18n/policy/resolver.py`；`packages/core/wenyi_core/pipeline/run/language_policies.py:12-52` | `compose`, `render`, `resolve_policy`, `initialize_policies/translation_revision` | 模板片段、渲染、策略计划持久化 | `VERIFIED` |
| `packages/backend/wenyi_backend/config_documents.py:1-91`；`packages/backend/wenyi_backend/project_service.py:78-105`；`packages/backend/wenyi_backend/routers/projects.py:97` | `runtime_document`, `config_from_document`, `PROJECT_LLM_FIELDS`, `PROJECT_PIPELINE_FIELDS`, `set_prompt_genre` | Desktop/Web 项目设置字段与限制 | `VERIFIED` |
| `packages/backend/wenyi_backend/routers/style.py:17-55`；`packages/backend/wenyi_backend/schemas.py:296-298` | `get_analysis`, `update_analysis`, `update_chapter_digest`, `AnalysisUpdate` | 人工编辑 analysis/摘要的入口与无校验写 | `VERIFIED` |
| `packages/core/wenyi_core/formats/assemble/pdf_writer.py:94-120`；`formats/assemble/html_source.py:24-138` | `pdf_writer`, `_html_parse_options`, `_render_html_source` | 元数据/解析策略在导出时的使用 | `VERIFIED` |

相关测试文件名（仅列出、**未运行**）：`test_preparation.py`、`test_book_understanding*`（如存在）、`test_title_translation.py`、`test_title_glossary.py`、`test_babeldoc_context.py`、`test_object_contexts.py`、`test_annotations.py`、`test_annotation_aligner.py`、`test_i18n.py`、`test_prompt_cache_prefix.py`、`test_prompt_evidence.py`、`test_config.py`、`test_editing.py`、`test_workspace_publication.py`、`test_glossary_fact_log.py`。
