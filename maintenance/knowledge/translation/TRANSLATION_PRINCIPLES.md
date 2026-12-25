# 翻译原则：已实现机制、提示词要求、模型能力与缺口（Translation Principles）

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED`（源码/配置直接确认） / `INFERRED`（由实现推断，未运行） / `UNKNOWN`（尚未确认） / `CONFLICTING`（实现/文档冲突）

本文把“原则”拆成四层，避免把提示词里的要求当成软件保证，也避免把模型理论能力当成已实现功能：
- **(a) 软件已实现机制**：代码实际执行的控制、校验、保存、恢复与派生计算（`VERIFIED`，附路径+符号+近似行）。
- **(b) 通过提示词向模型提出的要求**：模板/策略中写给模型的指令，软件不验证语义正确性（`VERIFIED` 存在于模板内容；语义执行属 `INFERRED`）。
- **(c) 模型自身能力**：由模型训练/推理决定、Wenyi 只能依赖的部分（`UNKNOWN`/非源码事实）。
- **(d) 缺失能力与机会**：源码中未见实现或仅部分处理的方向。

更完整的执行链见 [TRANSLATION_PIPELINE.md](TRANSLATION_PIPELINE.md)，理论对照见 [TRANSLATION_ENGINEERING_THEORY.md](TRANSLATION_ENGINEERING_THEORY.md)，provider 抽象见 [PROVIDER_LAYER.md](../providers/PROVIDER_LAYER.md)；Stage 2 风险见 [EXECUTIVE_SUMMARY](../../reports/stage2/EXECUTIVE_SUMMARY.md) 与 [technical-debt-inventory](../../reports/stage2/technical-debt-inventory.md)。

---

## 1. 翻译粒度（Translation Granularity）

### (a) 软件已实现机制（VERIFIED）
- **输入单位**：解析器产出 `Document.chapters[].segments[]`；`formats/documents.py:paragraph_units`（232-272）把同一段的 `cont` 切片合并为一个 `Unit`（原文=各 slice 拼接、索引回退为整段号）。角色由 `_paragraph_unit`（275-299）判定：`attribute`、`note`、`title`、BabelDOC 版面标签或 `body`；`read()` 另把 TOC/书名等不重复标题放入 `titles` 组（84-93）。整段正文是默认模型请求单位（一个 segment 一个译者输出位）。
- **长段切分**：`formats/ingest/segmenter.py:split_long_segments`（22-62）按 `config.segment.max_tokens_per_segment` 把超长 segment 用 `text/tokens.py:split_text`（247-257）按句末标点/换行切分为多个 slice；首片保留元数据，后续片 `cont=True`、`anchor=None`、`kind=text`、不继承原 `meta`。切分条件：`split_segments>0` 且非 `meta.babeldoc`（`segmenter.py:122-124`）。`max_tokens_per_segment=0` 实际禁用切分，而 `config.py:128-129` 注释称会按句切分 → **`CONFLICTING`**（见 pipeline 文档 A2.2）。
- **批打包**：`pipeline/translate/translation.py:_chapter_batches`（215-224）先经 BabelDOC `groups()`，再 `resume_batches`（`translation_batch.py:96-117`）在 `group_by_budget(max_tokens_per_batch)` 上按完成态（`target is None`）再次切边。默认 `max_tokens_per_batch=1800`、`max_tokens_per_segment=1200`（`config.py:130-131`）。单批可含多段原文；`$n` 是实际送给模型的段数。
- **精度模式**：`pipeline.translation_mode="three_draft_synthesis"` 时每批由 `PrecisionBatchExecutor`/`_PrecisionRun`（`pipeline/translate/precision.py:147-465`）对同一批原文生成 3 个独立草稿（`_DRAFT_IDS=("T1","T2","T3")`，线程池）再调用 `PrecisionAgent.synthesize` 合成一次；要求 `pipeline.polish=true`（`config.py:137-143`；`precision.py:51-52`）。精度请求的输入仍是一批整段（同一 `BatchPlan`），草稿与合成均输出整批译文列表，不按句。
- **公开 Engine 路径**：`steps/translator.py:Translator.translate`（105-175）直接接收 `Unit` 序列并自行按 `max_request_tokens`（默认 4000，78-102）切片：`mark` 标出对象，`_slices` 用 `split_text` 按句切，超长句再 token 前缀硬切（238-244）；`_requests` 按 token 预算分批（247-248）；原文同一 Unit 的多个片翻译后用 `join_text` 拼回（170-174）。`Engine` 的 polish/verify/revise 在整份传入单位上操作。
- **标题**：`translation.py:149-151` 在无 pending 章节时调用 `TitleTranslationService.run`；`title_translation.py:title_batches`（251-258）每请求 ≤40 个、≤4000 token（`_TITLES_PER_REQUEST`/`_TITLE_REQUEST_TOKENS` 246-248）；标题翻译是独立请求，不混入正文批（`engine.py:215-240` 同理）。
- **粒度相关派生**：进度按段落数（`translate_chapter` 的 `done/total`）；`_ChapterRun.report` 用章标题或 `progress.stage.chapter:N`；批/章 token 预算只计原文，不含上下文/提示词。

### (b) 提示词要求（模板/策略）
- 译者在 `i18n/data/tasks/translator_system.txt` 中要求逐段忠实、不得省略/添加/合并/拆分段落，输出等长 JSON 数组，第 i 项对应第 i 个编号原文；`translator_user.txt` 要求只译给定编号段落，把“下一段原文”当作不可译参考；不得把注释引用当作正文。`precision_generate/synthesize` 模板与 `agents/precision.py` 反馈信息同样要求精确段数与逐段对应。提示词要求是“请求模型按粒度对齐”，软件只做条数/类型/空值校验（见 §8）。

### (c) 模型能力
- 模型需要在单次请求内处理多段、在目标语言保持等长语义并输出合法 JSON；长段被 token 切分后，模型只能看到切片局部，需要跨片保持语气/代词一致（靠上下文与提示词，模型行为 `UNKNOWN`）。`Max_tokens` 截断、JSON 漂移等属模型/协议能力边界，软件通过重试/降级处理（见 §6、§8）。

### (d) 缺口与机会
- 没有句级/子句级稳定对齐结构；切片和整段身份只在段落级（`Segment.index`/`Unit.meta`），长句内部翻译无法回溯到源句 `VERIFIED`（数据结构中无句级 ID）。
- `max_tokens_per_segment` 的 0 值语义存在文档冲突（`CONFLICTING`），且 `split_long_segments` 后续片不继承 `meta`（`segmenter.py:51-60`），依赖切片的格式元数据（如注释/版面）可能丢失（`INFERRED` 边界风险）。
- 精度模式对每批 3 次草稿 + 1 次合成，成本约 4 倍（`agents/precision.py` 文档与路由），只有整批开关，无“按段重要性/风险选择精度”的软件机制（源码无此选择逻辑；`Engine.translate(precise=True)` 与 `pipeline.translation_mode` 为全局/调用级布尔）。

---

## 2. 上下文驱动（Context Driving）

### (a) 软件已实现机制（VERIFIED）
- **字段来源与注入**（表格与行号见 [TRANSLATION_PIPELINE.md](TRANSLATION_PIPELINE.md) A3）：
  - `style`：`runtime.analyst.style_brief(store.load_analysis() or {})`（`translation.py:119`），分析由 `PreparationService._analyze_document`（`preparation.py:242-279`）用 `sample_text(units, 6000)` 与可选 chapter digests 生成并缓存，随 `analysis.json` 保存（215）；策略变化时 `_rebuild_analysis`（294-316）可重算。
  - `book_synopsis`：`BookUnderstandingService.ensure_understanding`（`book_understanding.py:67-130`）+ `Orchestrator` 传递（`orchestrator.py:139-145`）。
  - `chapter_digest`：每章 `chapter.meta["source_digest"]`（`book_understanding.py:152-246`），`BatchPlan.chapter_digest`（`translation.py:426`）。
  - `context`（rolling previous translations）：`TranslationService.recent_context`（`translation.py:585-617`）只从正式章节 target 逆序读，受 `rolling_context_tokens`（默认 512）由 `render_recent_translations` 截断（`tokens.py:210-244`），`None` 截止。
  - `next_source`：`Lookahead`（`lookahead.py:25-64`）或 `babeldoc_following`（`translation.py:619-651`），只取下一 PROSE 单位原文，对象显示为 `…`。
  - glossary：`glossary.all_terms()`（`glossary/store.py:424-433`）整表快照，`BatchPlan.capture` 深拷贝（`translation_batch.py:30-60`），prompt 中 `[Glossary]` 全量呈现；可选逐条 note 经 `render_term_notes` 只展示本批出现术语的结论，4096 字符预算（`glossary/rendering.py:40-66`）。
  - annotation/object references：`annotation_contexts_for_segments`（`translation.py:318-325`），`prompts.render_annotation_contexts` 去重成 JSON；`protected_object_rules` 仅在原文含对象 marker 时出现（`steps/agents/prompts.py:11-21`）。
- **模式差异**：
  - 标准批次：上述字段由 `BatchPlan` 冻结后传给 `Translator`/`Polisher`（`translation.py:404-430`；`translation_batch.py:75-93`）。
  - 精度模式：`PrecisionAgent._packet`（`agents/precision.py:51-78`）把 style/synopsis/glossary(含notes条件)/chapter_digest/context/marked sources/annotations/next_source/allow_empty 打包成 JSON `precision_packet`；`_PrecisionRun` 绑定全部 plan 字段用于缓存身份（`precision.py:192-212`）。
  - BabelDOC：`recent_context` 仅取当前 section 的 body 段（`babeldoc_context.py:140-149`），`next_source` 不跨 section，只有 `layout_label=="plain text"` 的段落可作为正文上下文/参考（95-100）；`BabeldocContext.groups` 分开不同版面角色与 section（104-113）。
  - Review：不把全书原文放入每个请求，而是按块（`3*max_tokens_per_batch`）带原文/译文对（`review_chunks.py:89-92`）；跨章查找靠每轮构建的 `BookEvidenceIndex`（`review/evidence.py:30-106`）和受限工具 `glossary_term`/`term_occurrences`/`segment_context`/`book_context`（262-345）；引导 information 来自 analysis 的 style/synopsis/chapter digest 与对象引用 hash（`review_workflow.py:166-189`）。fixer 只看 4 邻段（`review_rounds.py:294-314`）。仲裁只看提案值抽样（`review_arbiter.py:65-151`）。
- **缓存/身份绑定**：上述各部分的派生缓存键见 pipeline 文档 A3；本质是“内容哈希 + 策略指纹 + 路由 inference 快照”。`rolling_context`/`lookahead` 不入缓存，每次从正式状态派生（`VERIFIED`）。

### (b) 提示词要求
- 模板要求模型“使用全书梗概理解上下文，避免与后文矛盾”、“用章节摘要理解局部语境，用最近译文维持代词/称谓/语气/意义连续”、“下一段是参考，不是要翻译的段，不借用其信息”；`translator_system.txt` 第 4 条、`translator_user.txt` 各节标题、`precision_packet` 字段名；review 提示词要求对照原文/译文找漏译/增译/错译/术语/代词问题并提供证据；fixer 提示词要求完整替换单段并保持对话引号数量（见 `steps/agents/review_fixer.py:331-342` 的本地校验）。

### (c) 模型能力
- 模型能否在长上下文中正确使用梗概/摘要/最近译文/下一段参考取决于模型（`UNKNOWN`）；上下文越长并不保证忽略无关信息，术语表/注释可能产生干扰（模型侧风险）。Wenyi 的“软上下文”没有运行时注意力验证。

### (d) 缺口与机会
- **无滚动全文/更远上文**：rolling context 默认 512 token 仅覆盖最近译文；`style_brief`/synopsis/digest 是预先派生的压缩信息，粗粒度且可能滞后（分析/摘要缓存依赖策略/模型；`preparation.py:242-316`、`book_understanding.py:67-130`）。
- **术语表无限增长**：整表放进每个请求（`translation.py:406-409`→`BatchPlan.terms`），没有按批次相关度筛选/截断（与术语备注按出现筛选不同）；大量术语增加 prompt 长度并可能降低指令遵守（`INFERRED`）。
- **注释引用与对象上下文**：`customization.note_context=False` 时只留 `marker` 对象（`translation.py:322-325`）；标准路径没有“相关引用只给注释句”之外的语义理解机制（模板要求模型自行匹配 `applies_to`）。
- **Review 证据视野**：`BookEvidenceIndex` 是只读快照，review 过程中不能追加新证据类型、不能调用外部检索；目标 shadow 文本用 `target_overrides` 覆盖（`review/evidence.py:54-79`），但 `book_context` 仅返回 style/synopsis/chapter_digest 的单段截断（≤6000，317-345）。
- **跨语言/多目标隔离**：状态按 target 目录隔离（`storage/run_store.py:91-150` 及 `locate_input_run`），不同 target 不复用上下文/术语缓存（`VERIFIED`），这是隔离优点也是成本。

---

## 3. 术语约束（Terminology Enforcement）

### (a) 软件已实现机制（VERIFIED）
- 术语按 `source` 唯一映射到 `target`，SQLite 表 `glossary` + 冲突表 `term_conflicts`（`glossary/store.py:50-80`）；`upsert_term`（338-401）在已有 target 不同的时候**保留已有 target**，将原行 `status='conflict'`，并追加一条 `term_conflicts` 记录（403-410）；人工 `resolve_term` + `mark_conflicts_resolved`（412-422；`glossary/resolver.py:11-18`）。
- 抽取来源：批翻译后 `TranslationService.extract_batch_glossary`（`translation.py:549-583`）、恢复批补抽（`_resume_batch` 338-347）、章末整章补抽（`_finish_chapter` 462-488）、TOC/标题对 `_store_navigation_terms`（`title_translation.py:261-286`）。`GlossaryExtractor.extract_and_store`（`agents/glossary_extractor.py:330-378`）对每个术语只在缺失时用首次历史出现对齐 target（`_first_occurrences` 150-176、`_align_with_first_occurrences` 285-328、`_history_mappings` 178-283），不确定时延后而不写入（328）；`admit` 注入见 `GlossaryNotes.admit`（`glossary_notes.py:35-48`）。
- 注入与要求：standard/precision/fixer/reviewer/title prompts 都渲染全部/局部术语（见 §2）；模板要求“仅当 source 实际出现在待译段时应用固定映射，不得插入无关条目；未列出名字复用最近译文中已有的译法”（`i18n/data/tasks/translator_system.txt` 第 3 条）；渲染时对 source-only 类型（称呼/敬称/口癖/固定表达）用 `term_match_sources` 限制仅按完整 source 匹配（`glossary/store.py:162-170`），别名要在无其他术语认领且 `status=="ok"` 时才可信（173-186）。
- 术语备注通道（默认关闭，`glossary_note_workers=0`）：`GlossaryNotes.maintain`（`glossary_notes.py:50-136`）对批次内出现术语并行请求 `GlossaryNoteAgent.update`（`agents/glossary_note.py:97-173`），逐 fact 校验引用/触发词/修正关系，按当前术语绑定 `before` 防并发/语义漂移，再把新增行追加写回 `term.note`（`_publish` 144-156）；`upsert_term` 对同 target 的 note 用 `COALESCE(NULLIF(?,''),note)` 保留现有（`glossary/store.py:373-385`），避免空白覆盖人工/已采纳备注。
- 可观测性：运行中是否实际遵守术语由 review（初始提示词+评审）或人工编辑发现；代码不会在翻译阶段对输出做术语匹配校验（`VERIFIED` 无该检查；也不在 `_save_batch` 中比对）。

### (b) 提示词要求
- 术语表作为“相关子集、可能含本批未出现的条目”（`translator_system.txt` 第 3 条；README/docstring 称全文术语表随正文/评审提供，`config.py:75-76`）；要求一致的术语翻译、禁止无关条目插入、按批注引用处理上下文；标题用 `title_translator_*` 要求用术语表中的译法（模板）。

### (c) 模型能力
- 模型是否在输出中稳定使用给定术语是概率性的；提示词与重复出现只能提升概率；`book_glossary` 是全量还是子集与“模型忽略长列表”的风险见 §2。`GlossaryStore` 不检查译文是否真的用了 target（见 a），因此“术语约束”在生成时是软约束。

### (d) 缺口与机会
- **无确定性 post-check/auto-repair**：没有在保存前扫描译文里 source 出现但 target 未出现并自动替换或用确定性规则修正的代码（源码未发现）；仅在 `GlossaryExtractor` 与 review prompt 中让模型发现（review 的 `_note_checks` 仅给 notes，不给强制术语校验规则）。
- **冲突处理是人工的**：自动抽取不会覆盖既有 target，矛盾被记录待人工解决；`resolve_term` 单独调用不会自动关闭冲突（需 `resolver.resolve`/`mark_conflicts_resolved` 且 protocol 暴露两者，`storage/protocol.py:94-96`），外部适配器若只调前者可能留脏状态（`INFERRED`/需核对全部调用方）。
- **抽取失败会静默为空**：`GlossaryExtractor.extract` 的 `_ask_json(..., default=[])` 在 `from_config` 路径（`raise_request_errors=False`）把 provider/解析失败变成 `[]`，而 `_translate_batch` 仍记录 `batch_glossary_extracted` 检查点（`translation.py:387-402`），后续不重试（详见 Stage 2 `technical-debt-inventory` 与 pipeline 文档 A7）。这是已确认的控制流风险（`VERIFIED` 代码路径；实际触发频率 `UNKNOWN`）。
- **术语 alias/多义未建模**：一个 `source` 只对应一个 `target`，歧义靠 `type`、`aliases`、`note` 与 review 仲裁表达（`glossary/store.py`、`review/conflicts.py`），没有按章节/上下文的路由术语映射（源码无）。

---

## 4. 风格与角色约束（Style / Character Constraints）

### (a) 软件已实现机制（VERIFIED）
- **Genre（文体）**：`Config._prompt_genre`（默认 `literary`，可 `academic`）影响 `i18n/genres.py:compose` 对模板/语言规则的文本组合与 `PolicyPlan` 指纹（`config.py:263-288`；`resolver.py:132-146`）；`Engine(genre=...)` / `BookWorkflow` 设置。可选的 `Readings` 策略（`hint`/`ignore`/`inline` 或自定义对象）控制 `〘…〙` 即时读音如何展示给模型（`config.py:290-304`；`steps/base.py:119-146`；`steps/agents/base.py:render` 使用冻结 plan）。
- **称呼/敬语规则**：`languages.honorific_rule(src,tgt)`（`i18n/languages.py:218-225`）从 pair registry 或共享 `shared/honorific.json` 取规则，参与 `_rules` 的 `lang_guidance`（`resolver.py:90-129`）。
- **段落角色**：`Unit.meta["chapter"]/["chapter_title"]/["segment"]` 与 `role` 控制上下文资格：`chapter_texts` 只取 title/body 用于摘要（`units.py:93-107`），`following_text` 只取 PROSE 且遇其他组标题停止（`units.py:65-84`）；BabelDOC `BabeldocContext` 用版面标签决定正文资格（`babeldoc_context.py:59-113`）；被 `select` 跳过的段不参与采样/扫描/模型（`preparation.py:163-166`；`book_understanding.py:29-39`），也不翻译。
- **角色/说话者**：没有跨段角色跟踪数据结构；人物/口癖/称谓通过 glossary terms、notes（`NoteJournal` 的 fact/when/refs）与 review 证据工具表达（`glossary/notes.py:28-125`；`review/evidence.py:244-260`）。
- **输出格式/风格**：风格属提示词层（`style` 文本由分析或调用方给定），代码不校验风格指标；唯一硬约束是结构（JSON 形状、段落数、对象标记/引号数等，见 §8）。

### (b) 提示词要求
- `translator_system.txt` 要求保持原文声音与风格、遵循 style guide 的维度、角色/文体指引、标点规则（`punct_rule`）与目标语言/源语言 guidance（`_rules` 生成进 `prompt_values`）；`translator_user.txt` 给出 `[Genre style guide]`；`polisher_system/user` 要求在不改含义/段落数的前提下提升文采；review/fixer 提示词要求按 style guide 与上下文修正。
- `languages` 的 profile（`i18n/data/languages/*.json`）与 pair registry 定义目标语的特殊规则（标点、标题、敬语等），作为 `_rules` 文本注入（`resolver.py:90-129`；数据内容未逐一枚举）。

### (c) 模型能力
- 风格一致性、人物语气、敬语/性别/称谓选择本质依赖模型的语言能力；`Readings` 只影响读音标记可见性，不保证术语读音准确；`polisher` 可改进风格但可能引入事实漂移——软件仅做结构校验（`polisher` 保留原文/对象检查，`steps/polisher.py:55-63,82-98`）。

### (d) 缺口与机会
- **风格无量化评估**：style_brief 是模型生成的一段文字，`Analyzer.analyze` 返回的 `style_guide` 只被作为文本使用（`agents/analyzer.py:37-60`；`preparation.py:250-279`），没有角色卡/性格一致性结构化校验。
- **角色/称谓跟踪依赖 glossary/notes/review**：note 抽取默认关闭（`glossary_note_workers=0`），意味着默认配置下没有自动角色/说话习惯结构化跟踪（`config.py:163`；`config.py:75-96` 默认 note workers 0）。
- **`readings` 仅显示策略**：不改变模型实际发音判断，丢失/误读需人工或 review 发现。
- **`note_context=False` 会丢弃非 marker 引用**（`translation.py:322-325`），牺牲上下文换 token；默认 True。

---

## 5. 请求组织（Request Organization）

### (a) 软件已实现机制（VERIFIED）
- **分层装配**：`Orchestrator` 只做服务编排与锁范围（`orchestrator.py:33-67,102-148,232-368`）；`PipelineRuntime` 持有共享客户端、策略、步骤与用量协调器（`runtime.py:33-63`）；领域服务各自拥有状态机/并发；provider 细节被 `RoutedLLMClient`/`ProviderAdapter` 隔离（`llm/router.py:27-302`；`llm/transport.py:48-139`）。边界由 `packages/core/tests/test_architecture_boundaries.py` 静态断言（未运行测试，仅阅读测试源码）。
- **请求批与上下文冻结**：每批 `BatchPlan.capture` 冻结章位置、段索引、源文、术语深拷贝、上下文、风格、梗概、摘要、注释、下一段与 `allow_empty`（`translation_batch.py:13-60`），`_save_batch` 前不读取可变章节状态；批改动检测（precision `save_precision_batch` 511-547）。
- **前缀缓存导向的布局**：system 固定；user 前段放全书/章节慢变块（style/synopsis/glossary/chapter digest），批次可变块放后；`glossary` 插入序稳定、别名只追加（`glossary/store.py:119-125`），`prompts.optional_section` 使缺省块只保留空行（`agents/prompts.py:24-30`）；polisher `polish_continue` 在原翻译对话后追加继续请求复用前缀（`steps/polisher.py:82-90`；`agents/polisher.py:61-95`）；`translator.py:154-169` 术语 note 读取也在同一对话追加。
- **并发与顺序**：仅独立工作并行（摘要章节、3 草稿、术语备注、review 块/仲裁/fixer、autofix）；结果按输入位置合并/主线程落盘（`book_understanding.py:214-246`；`precision.py:442-464`；`glossary_notes.py:91-136`；`review_chunks.py:430-469`；`review_rounds.py:400-431`；`autofix_candidates.py:172-189`）；`concurrency.parallel` 提供输入顺序生成器（`concurrency.py:14-51`）。
- **调度器**：无独立请求队列层；provider 层 `RequestLimits`（并发/请求数/TPM/预算/截止时间）与 `UsageCoordinator`（token 账本增量）构成限流与计量，`ProviderAdapter` 包装 `tenacity` 重试（`limits.py:33-172`；`retrying.py:408-468`；`runtime_usage.py:31-81`）。Web/Desktop 的外部队列见 sequence 文档（`packages/backend/wenyi_backend/workers/tasks.py`、`job_service.py`；`apps/api/wenyi_api/workers/__init__.py`）。
- **输出契约**：不同任务使用不同 JSON 形状/校验（详见 pipeline 文档 A7），无统一 response schema 层；`strict json_mode` 由 provider 的 json 模式 + 解析器保证。

### (b) 提示词要求
- 每个任务模板末尾/系统指令都声明“仅返回 JSON 对象/数组、不要解释/推理”等输出格式要求（如 `translator_system.txt` 第 9 条；review/arbiter/fixer 模板；`glossary_note.py` 的修复反馈文本）；对“不可信引用/不得当作指令”的安全边界（`translator_system.txt` 第 4/5 条；`prompts.readonly_object_context`）也在提示词中声明。

### (c) 模型能力
- 模型对 JSON 模式/长批量请求的服从度、跨请求前缀缓存命中带来的行为/成本差异属于模型/provider 能力（`UNKNOWN`）；Wenyi 只测量/记账 usage（`llm/usage.py`），不测量缓存命中内容。

### (d) 缺口与机会
- **无统一请求调度/优先级/批间流式流水线**：章节/批次串行，只有独立子任务并行；大批次长耗时导致取消响应依赖 provider 重试/取消钩子（`limits.py`、`transport.py`），无自适应拆分（除 review 的失败二分、翻译的逐段降级）。
- **提示词无版本号字段**：身份由内容 hash/策略指纹推导；改动模板会改变相关派生缓存但无显式迁移/版本日志（`PolicyPlan.fingerprint` `i18n/policy/models.py:325-362` 及 pipeline 文档）；provider 层 JSON 指令修改（`_openai_compatible.base_request_kwargs` 31-66）在策略指纹之外。
- **重复逻辑**：review round 与 autofix 的 fixer 上下文/缓存/调用几乎重复（`review_rounds.py:281-398` vs `autofix_verification.py:50-283`；Stage 2 记录）；使用/检查点逻辑跨存储/适配器重复；这是维护层面的耦合机会（`VERIFIED` 结构事实）。

---

## 6. 长文一致性与失败恢复（Long-text Consistency & Failure Recovery）

### (a) 软件已实现机制（VERIFIED）
- **状态/检查点**：`manifest.json` 最后写入作为初始化完成标志（`preparation.py:218-222`；`run_store.py:361-363`）；章节 target 以 `None` 表示待译、空字符串是已完成（`translation_batch.py:96-117`；`translation.py:307-312`）；`save_chapter_with_status` 用 publication journal 原子提交章节+状态（`storage/chapter_publication.py`，`run_store.py:585-596`）；`save_chapter` 在 `state_lock` 下原子写（579-583），`RunStore` 的 `read_artifact` 对正式状态读取考虑 pending journal（648-658）。
- **批/章检查点**：每批目标先存，再抽术语/存事件/刷 usage（`translation.py:367-402,313-314`）；批跳过条件是所有目标非 None（`307-312`），恢复批会补做对齐与术语抽取（`_resume_batch` 327-365）；完成边界由 `batch_glossary_extracted` 事件恢复（`run_store.py:794-809`）；章末 DONE + 标题阶段仅在无 pending 章时运行（`translation.py:148-151`）；`prepare`/`resume` 校验源哈希、策略/语言变更时 `activate` 重冻结与必要时重建分析（`preparation.py:125-129,281-316`）。
- **精度恢复**：`drafts/*.json`、`result.json`、`publication.json`（ready→published）与 `calls/*.json` 存每条完整调用，`_PrecisionRun.execute` 复用已完成结果/旧版 ready/synthesis（`precision.py:227-270`）；`recover_publications` 在章节开始时校验并修复中断的 publications（86-144）；`save_precision_batch` 对同章段源文/索引变化和人工编辑冲突拒绝覆盖（511-547）。
- **Review 恢复**：`ReviewRunStore.find_resumable` 按内容摘要、完整 config 快照（含 guidance/对象引用 hash）与术语指纹匹配查找未完成 review（`run_store.py:406-441`；`review_workflow.py:191-244`）；`ReviewCheckpoint.restore/save` 恢复轮次/覆盖补丁/阻塞 issue/清洁连续计数（`review_checkpoint.py:53-160`）；chunk/initial/agent/fixer 缓存使已完成工作不被重呼（`review_chunks.py:135-202,472-521`；`review_actions.py:169-303`；`review_rounds.py:315-339`）；异常分可恢复 provider 中断（标 interrupted，保留 checkpoint）与其他 Exception（标 failed，保留 partial 诊断，仍可 resume）并保存 usage（`review_workflow.py:415-449`；`review_results.py:267-317`）。
- **Review 结果不污染正式文本**：review 工作流只写 review 目录；只有 `AutofixPublisher.apply` 通过 `before_hash`/当前值比较乐观更新正式章节（`autofix_publish.py:23-133`），先写 `autofix/index.json`（`autofix_plan.py:27-78`），恢复由 `resume_pending` 路由（`review_autofix.py:55-87`）。
- **用量对账**：`UsageCoordinator.flush` 通过 journal 写累积值，先 journal 后 checkpoint，二次发布/事件；`recover_usage` 核对 before/actual hash（`runtime_usage.py:46-81`；`run_store.py:722-768`；`sqlite.py:1163-1193`）。Stage 2 指出共享 client 的多 coordinator 场景存在推断双计数风险（`INFERRED`，未运行验证）。
- **失败重试**：provider 瞬时错误（HTTP 408/409/429/5xx、超时/连接/空响应等）`provider_retry` 重试；`TruncatedResponseError` 只有摘要操作在传输层重试，翻译/精度/审校走自身对齐/拆分/重试（`retrying.py:213-251`；`translators`/`precision`/`review` 见 A7）。`RequestStopped`/`RequestCancelled` 继承 `BaseException` 防止被 Agent fallback 吞掉（`limits.py:15-23`；`agents/base.py:22-31`）。
- **部分降级**：polisher 失败保留原译（`steps/polisher.py:82-98`；`agents/polisher.py:17-59`）；术语备注 worker 失败保留已成功项并抛首错（`glossary_notes.py:91-136`）；章节摘要失败抛出前保存成功章（`book_understanding.py:214-243`）；review fixer 失败把对应 issue 记入 blocked/失败建议（`session.py:125-157,265-344`）。

### (b) 提示词要求
- 模板要求翻译“不得借鉴下一段信息”、续段保留未完成句法（`translator_system.txt` 第 4 条）、review agent 必须经证据工具验证才能保留/升级候选或新增 issue、fixer 返回完整单段替换且保留对话引号/对象；这些要求影响恢复后模型行为一致性（重放对话/证据由代码字节级保存，见 `review_actions.py:259-303`）。

### (c) 模型能力
- 长文一致性最终靠模型在每次请求中依据摘要/上下文保持；模型无法保证全局无矛盾（理论部分见 [TRANSLATION_ENGINEERING_THEORY.md](TRANSLATION_ENGINEERING_THEORY.md)）。恢复后的请求集与原请求在 prompt 指纹/内容一致时复用缓存，否则重跑（由缓存键保证，不保证模型输出相同）。

### (d) 缺口与机会
- **无跨批自动一致性校验（除 review）**：标准翻译阶段不自动检测跨章术语/称谓矛盾，只有 chapter digest/synopsis/glossary 为软引导；全书 review 独立运行且默认开启（`pipeline.review=true`，`config.py:157`），但它是事后阶段，不阻止已保存的初译不一致；review 不改正式文本（除非 `review_autofix=true`，默认 true，`config.py:207`）。
- **事件日志承担检查点状态**：`batch_glossary_extracted` 事件是恢复抽取跳过依据（`run_store.py:794-809`），若 `events.jsonl` 被截断/删除，将导致重复抽取或遗漏抽取；事件不是可选日志（`VERIFIED` 代码依赖）。抽取失败被记录为成功检查点的问题见 §3(d)。
- **review resume 选择**：`find_resumable` 只按指纹找“最新可恢复”的 review，不保证比新的已完成/失败 review 更合适；Stage 2 已作为风险记录（`run_store.py:406-441`）。
- **并发写入冲突**：整章保存（`save_chapter`）与外部 `state_lock` 编辑的竞态条件为 `INFERRED` 风险；精度路径有段级校验但标准翻译无（`translation.py:432-445`）。
- **失败分类与账本**：如果没有 usage sample（provider 未返回或流中断），`UsageTracker.record` 不计数 `calls`（`usage.py:307-309`）；重试/失败请求的计费可见性取决于 provider usage；预算控制只在请求前用估算预留（`router.py:235-245`），不能精确防止 provider 侧超支。

---

## 7. 质量控制（QC）

### (a) 软件已实现机制（VERIFIED）
- **校验型 QC**：结构/数量/空值/类型/对象引用的本地校验（A7 表）；review 的严格 JSON、`safe_for_complete_payload`、候选/证据引用授权（`review_actions.py:22-31,86-117,135-389`）；冲突分组与仲裁 `normalize_review_issues`/`build_conflict_groups`/`apply_review_arbitrations`（`review/conflicts.py:11-173`）；Review 省略保护（`blocked_issues` 由 `effective_issues` 合并，`session.py:125-184`）。
- **审校流水线**（默认 `review=true`、`review_agent_loop=true`、`review_conflict_arbitration=true`、`review_fix_loop=true`、`review_clean_confirmations=2`、`review_fix_max_rounds=2`、`review_autofix=true`，见 `config.py:157-207`）：
  1. `Reviewer.review_result` 初始扫描每块列出 issues（`review_chunks.py:253-259`）；
  2. `ReviewAgentLoop` 证据验证每候选（confirm/dismiss + 可新增 ≤`min(50,max(4,2n))` issues），`EvidenceReviewer.verify` 检查跨块一致性；
  3. 跨块矛盾由 `ReviewConflictArbiter` 仲裁，未解决/禁用时保留 unresolved；
  4. `after_scan` 仅当无 issues 且无 blocked 才累计 clean streak，达到 `required_clean` 才 `clean_confirmed`；有 issues 且 fix loop 开启时进入 fix 轮；`fix_rounds` 达上限 `max_rounds` 停止（`session.py:71-86,186-263`）；
  5. fix 轮由 `ReviewFixer.propose` 生成 shadow patch（`review_rounds.py:209-431`），`after_fix` 检测无进展/循环并更新 shadow overrides（`session.py:346-396`）；下轮复审 shadow 文本，直到 clean 确认或终止（`clean_confirmed`/`issues_reported`/`max_rounds`/`no_progress`/`cycle_detected`/`unresolved_fixes`）。
- **自动发布**：`review_autofix=true` 时 `ReviewAutofixService` 先验证未解决 issue（证据 agent loop 再 fixer），生成 `autofix/index.json` 再通过 `AutofixPublisher.apply` 应用到正式章节；失败/冲突行保留为 failed/not_applied（`autofix_candidates.py:38-283`；`autofix_verification.py:50-283`；`autofix_publish.py:23-203`）。关闭 autofix 时只给建议。
- **非 QC 自动机制**：翻译阶段无术语/风格/事实自动校验；`TranslationBatchExecutor` 只做结构对齐与对象保护；`polisher` 只做对象保留检查（`steps/polisher.py:55-63`）。

### (b) 提示词要求
- 审校模板要求逐段对照原文/译文，报告 missing/added/mistranslation/terminology/pronoun 五类问题及 suggestion；证据 agent 必须用工具核对（术语出处、上下文、全书风格/摘要、书籍上下文）后才 retain/final；仲裁需给出统一建议或 unresolved；fixer 不得改变语义/段结构、不得丢对话边界。`translator` 模板自身无“自我检查”步骤（单次输出）。

### (c) 模型能力
- 模型对错误发现率/误报率、证据查询后决策质量、多轮对话一致性属于模型能力（`UNKNOWN`）；`review` 的最终质量上限依赖模型；多轮 review/fix 可能震荡（代码检测 cycle/no-progress 但无法保证收敛到更好文本，只保证终止与 shadow 不污染正式文本除非发布）。

### (d) 缺口与机会
- **无确定性自动评分/外部评分**：没有基于参考译文的 BLEU/COMET/LLM-as-judge 分数、没有自动一致性/事实性检查；QC 是模型审校+结构校验+人工提示（`UNKNOWN` 是否有外部脚本，核心未见）。
- **review 的候选/结果不经人工确认默认自动发布**（`review_autofix=true` 默认，`config.py:207`），若审校失误会直接写正式章节；可用 `--no-autofix` 关闭（`pipeline.review_autofix` 配置）。是否默认值符合用户预期需产品确认（不是代码缺陷）。
- **证据工具范围有限**：`BookEvidenceIndex` 只有四类工具（`REVIEW_TOOLS`，`models/agent_tools.py` 与 `review/evidence.py:100-106`），不支持任意文件检索/网络查证/外部词典。
- **术语/风格 QC 在翻译阶段缺失**，完全后置到 review；默认 review 覆盖全书但需要额外模型费用和时间（`review` 成本在 `config.yaml` 注释中提示），用户可关闭 `review`。

---

## 8. 对齐、完整性与对象保护（Alignment & Completeness）

### (a) 软件已实现机制（VERIFIED）
- **数量对齐**：翻译 `_call_batch` 检查 `len(items)==n`、项为 `str`、非空（除非 `allow_empty_translations`），否则 `AlignmentError`（`agents/translator.py:178-188`）；`draft_batch` 对可翻译段过滤后仅发送需译段并把结果按原索引放回，直接从原文复制无语言字符段（273-303）；重试 `align_retry_limit` 后逐段兜底（308-333）。精度对 `inputs.sources` 长度/类型/空值做同类校验（`agents/precision.py:155-174`）。
- **对象/占位符保护**：`text/richtext.py:RichText` 用 U+FFFC 保留对象位置，构造校验对象数量一致、key 唯一、span 不交叉（78-101）。`steps/agents/base.py:Agent` 的 `_shown/_shown_all` 按 `show_reading` 显示读音（`steps/base.py:119-146`）；`text/markers.py:Marked`/`mark_pair` 把对象转标记，`Marked.restore`（49-…）只把已验证标记还原为对象，并丢弃模型乱出的 U+FFFC（51-53）；`text/alignment/objects.py:resolve_objects/marked_sources` 负责对象标记匹配；未找到的对象进入 `unresolved`，`RichText.with_fallback` 在写入前把对象追加到末尾、样式丢弃并告警（`richtext.py:178-180,206-217`）。
- **Polisher 保护**：`Polisher.refine` 只接受长度相等的润色结果；`Polisher.polish` 若润色文本丢了非 note 对象则放弃该润色（`steps/polisher.py:55-63`）；`PolisherAgent.polish` 长度不符/失败返回原 targets（`agents/polisher.py:49-59`）。
- **切片续接**：`continue_slices` 补回切片边界空白/换行（`translation.py:668-690`）；`join_text` 保证 token 切片拼接还原（`tokens.py:260-292`）。
- **Annotation/DOCX 对齐**：`AnnotationService.align_annotations_after_batch`（`pipeline/annotate/annotations.py:377` 起，含 `align_segment_annotation` 72-310、`repair_fallbacks` 311-370）与 `DocxStyleService.align_styles_after_batch`（`pipeline/annotate/docx_styles.py:132`、`align_segment_styles` 24-130）在批次保存后重算注释/样式位置；对齐失败有 fallback 位置并由 `repair_fallbacks` 修正（`translation.py:151,320`）。具体对齐算法本次仅按入口/结构核对，细节见 `formats/markup/` 与 annotate 模块（本文件不展开）。
- **Review 修复完整性校验**：`ReviewFixer.propose` 校验 `segment_ref`/`before_hash`/issue_ids 匹配、非空替换、不同于当前文本、对话引号成对数下界（`agents/review_fixer.py:312-342`）；`ReviewSessionState.prepare_fix`/`after_fix` 校验 before_hash，检测无变化/循环（`session.py:265-396`）；`AutofixPublisher` 以 before_hash/当前值二次校验并逐行决定 applied/failed/no_net_change（`autofix_publish.py:54-88`）。
- **标题回退**：`TitlePlan.apply` 对空标题回退源文并保存 manifest（`title_translation.py:61-73`）；`Translator.translate_titles` 校验数量/类型（`agents/title_translator.py:38-41`）并抛 `TitleOutputError`（`title_translation.py:325-346`）。

### (b) 提示词要求
- 翻译/精度/fixer 模板要求保留对象/标点/段落数量与顺序、不得翻译/删除/改写占位符，按给定标记输出；`shared/protected_objects.txt` 与 `object_references.txt` 在对象出现时注入（`steps/agents/prompts.py:11-44`）。这些是软要求，最终靠 (a) 的标记/对象还原与结构校验兑现。

### (c) 模型能力
- 模型在复杂标记字符串（U+FFFC、`[[…]]` 等）、长批多对象、CJK/拉丁混排、带引号对话上维持数量和位置的能力有限；Wenyi 通过对象标记、数量校验、失败逐段降级将“模型不服从”转成失败/回退，而非保证正确。

### (d) 缺口与机会
- **无句级/子句级对象对齐**：对象保护在整段/切片级由 `resolve_objects` 按位置/锚点匹配（`text/alignment/objects.py` 未逐行读）；若模型大幅重排句内对象，可能落入 `unresolved` 并被追加到段末/丢弃样式（`with_fallback`），造成位置/格式退化但不会丢失对象字符（`VERIFIED` 行为取决于对象是 Placeholder：缺失则追加；样式丢弃）。
- **Annotation/DOCX 对齐失败降级**：注释/样式对齐失败时保留 fallback 标记/比例定位（docstring `formats/documents.py:112-117` 描述格式层 fallback；具体算法未逐行核）；`annotation_alignment` 可关闭（`config.py:177-182`），关闭后可能只保留原始 fallback 标记（`INFERRED` 从配置注释：EPUB 使用 fallback markers、PDF 省略失败项，`config.yaml` 注释）。
- **Review 只核对结构/候选**：语义完整性（漏译/增译）由 review 模型发现，非确定性保证；若关闭 review 且打开 autofix，则没有审校验证（`Orchestrator._run_review_locked` 仅在有 review 时调用 autofix，`orchestrator.py:175-191`；autofix 不能脱离 review 直接运行，`run_steps` 只在 review 后调用 `repair_fallbacks`，`283-322`）。

---

## 9. 汇总：四层对照表（VERIFIED 机制 vs 软约束 vs 模型能力 vs 缺口）

| 维度 | 软件实现 (a) | 提示词要求 (b) | 模型能力 (c) | 缺口机会 (d) |
|---|---|---|---|---|
| 翻译粒度 | 段/切片级 Unit、`BatchPlan` 批、token 切分（`documents.py:232-272`；`segmenter.py:22-62`；`translation.py:215-224`） | 逐段忠实/等长/不合并（`translator_system.txt`） | 单批多段长上下文推理 | 无句级对齐；片段 meta 不继承（`segmenter.py:51-60`）；0 值语义 `CONFLICTING` |
| 上下文驱动 | style/synopsis/digest/rolling/next/glossary/notes/annotations 生成与预算（`preparation.py`、`book_understanding.py`、`translation.py:404-430,585-651`） | 使用全局/局部参考，不把引用当指令 | 上下文遵循能力 | glossary 不限量；无动态检索（除 review evidence）；缓存失效依赖内容哈希 |
| 术语约束 | 术语库 upsert/冲突保留/人工解决/抽取对齐/note 追加（`glossary/store.py:338-422`；`glossary_extractor.py:330-378`） | 全量/相关 glossary 渲染并应用固定映射 | 术语使用稳定性 | 无译文确定性校验；抽取失败静默 `[]` 并被 checkpoint；resolve 调用对不齐 |
| 风格/角色 | genre/readings/honorific/profile/角色过滤（`config.py:263-304`；`languages.py:218-225`；`units.py:65-107`） | style guide、语气、标点、人物/叙事要求 | 风格模仿与保持 | 无角色卡/量化风格评估；notes 默认关闭 |
| 请求组织 | 分层服务、前缀缓存导向模板、批冻结、有限并发、provider 限流/重试/用量（`orchestrator.py`；`translation_batch.py`；`limits.py`；`retrying.py`） | 仅返回 JSON、引用不可信、证据规则 | JSON/指令遵循与缓存行为 | 无统一任务调度/优先级；提示词无显式版本；重复 fixer 逻辑 |
| 长文一致性 | 状态/检查点/journal/恢复/策略重算/审核（`run_store.py:365-420,552-596,722-768`；`review_workflow.py:246-449`） | review 逐段对照、fix 保留语气 | 全书一致性能力有限 | 无生成期全局一致性检查；事件日志=检查点；并发整章写风险（`INFERRED`） |
| 质量检查 | 结构/证据校验、审校多轮、仲裁、blocked 保护、autofix 悲观校验（`review_*.py`、`autofix_publish.py`） | 五类问题、证据验证、统一建议/替换 | 发现率/误报率/多轮稳定性 | 无外部评分/人工确认默认发布；默认开启 autofix |
| 对齐/完整性 | 数量/类型/空值校验、对象标记恢复、切片续接、注释/样式对齐（`translator.py`、`markers.py`、`translation.py:668-690`） | 保留对象/标点/段落数/引号 | 复杂标记服从度 | 无句级对齐；未解析对象追加/样式丢弃；对齐算法风险未逐行审 |

---

## 10. 事实 / 推断 / 未知（本文件）

- `VERIFIED`：§1-8 标注的源码机制、模板要求与校验条件；`max_tokens_per_segment=0` 注释与实现冲突；`GlossaryStore` 冲突保留/人工解决接口；review 状态机终止条件与 default 配置；autofix 发布路径的 before_hash/当前值校验；对象替换/恢复函数存在；`from_config` agent 的 `raise_request_errors` 默认 False 与 `GlossaryExtractor` 默认 `[]`。
- `INFERRED`（未运行）：真实模型中上下文/术语/风格要求的遵守程度；抽取失败静默空的实际发生频率；整章保存覆盖并发编辑的条件；未解析对象/样式的实际退化程度；glossary 全量提示词长度对模型行为/成本的影响。
- `UNKNOWN`：模型侧漏译/误译/术语违背率；review 各轮收敛质量；默认 autofix 发布后的用户接受度；对齐算法（annotation/docx/objects）所有边界场景；`readings` 策略数据文件与各语言 profile 的全部内容（本次未枚举 `i18n/data/**` 69 个资源文件）。
- 本文件不复制 Stage 2 推断为事实；Stage 2 风险全文见 [EXECUTIVE_SUMMARY](../../reports/stage2/EXECUTIVE_SUMMARY.md) 与 [technical-debt-inventory](../../reports/stage2/technical-debt-inventory.md)。

相关文档：[TRANSLATION_PIPELINE.md](TRANSLATION_PIPELINE.md) · [TRANSLATION_SEQUENCE.md](TRANSLATION_SEQUENCE.md) · [TRANSLATION_ENGINEERING_THEORY.md](TRANSLATION_ENGINEERING_THEORY.md) · [PROVIDER_LAYER.md](../providers/PROVIDER_LAYER.md)
