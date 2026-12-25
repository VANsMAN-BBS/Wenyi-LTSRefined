# 长文翻译工程理论 vs Wenyi 实现（Translation Engineering Theory）

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED`（源码/配置直接确认） / `INFERRED`（由实现推断，未运行） / `UNKNOWN`（尚未确认） / `CONFLICTING`（实现/文档冲突）

说明：本文每个方向分两半——“一般理论”（LLM 长文翻译的通用机理与工程经验，属于外部知识/推理，**不是**本仓库已验证事实，标 `INFERRED`/理论）与“Wenyi 实际实现”（来自源码，`VERIFIED`）——并单列差距。理论描述不表示 Wenyi 已具备该能力，也不以理论“应有”反推代码“已有”。实现细节与行号见 [TRANSLATION_PIPELINE.md](TRANSLATION_PIPELINE.md)、[TRANSLATION_PRINCIPLES.md](TRANSLATION_PRINCIPLES.md)；provider 细节见 [PROVIDER_LAYER.md](../providers/PROVIDER_LAYER.md)；Stage 2 债务清单见 [technical-debt-inventory](../../reports/stage2/technical-debt-inventory.md)。

---

## 1. LLM 长文翻译的基本机制

- **一般理论（理论/`INFERRED`）**：LLM 以固定上下文窗口内的 token 序列为输入，自回归生成输出；长文无法一次放入时，必然要切分为多次请求。每次请求彼此独立（除了显式传入的上下文与同一对话历史），模型没有跨请求记忆；一致性来自请求中显式携带的信息（前文、摘要、术语表、风格 guide）以及模型自身的模式补全能力。长文系统的核心工程问题因此是：切分、上下文选择、状态/缓存、失败恢复、跨请求一致性约束。
- **Wenyi 实现（`VERIFIED`）**：
  - 没有“整书单次请求”；流程把书解析为章/段，段落按 token 预算组批，逐章串行发送（`pipeline/translate/translation.py:132-146, 215-224, 304-316`；`pipeline/translate/translation_batch.py:96-117`），默认批预算 `max_tokens_per_batch=1800`、段上限 `max_tokens_per_segment=1200`（`config.py:130-131`）。
  - 模型调用通过 `LLMClient`/`RoutedLLMClient`；请求之间没有隐式共享对话（只有 polisher 在同一批内复用 draft 的三段对话，`steps/polisher.py:82-90`、`steps/agents/polisher.py:61-95`；translator 的 note 证据轮也在同一对话内追加，`steps/agents/translator.py:153-169`）。
  - 跨请求状态落在磁盘/存储（章节 JSON、术语 SQLite、analysis、manifest、usage 日志、review 目录），并由显式检查点恢复（`storage/run_store.py`；`pipeline/translate/precision.py:227-279, 357-393`；`pipeline/review/review_workflow.py:133-244`）。
- **差距/风险**：上下文窗口容量没有显式建模（`LLMConfig` 没有 context-window 字段，`llm/configuration.py:103-163`）；固定前缀（system+glossary+style+synopsis+annotations+context）不计入 `max_tokens_per_batch`，真实输入 token 可能超模型窗口或挤占效果（`INFERRED`）。

---

## 2. 逐段翻译 vs 整章翻译 vs 整书一次

- **一般理论（`INFERRED`）**：段落是最小自然单位，但段落间存在指代、对话轮次、称谓、时态/体、称呼变化与语气连续性；仅逐段独立翻译会丢失这些依赖。整章一次可提供更多上下文，但受上下文窗口与“lost in the middle”/长文注意力衰减影响；同时整章输出更长，JSON/段落对齐失败率和截断风险上升。实践中常用“段落级翻译 + 章级/书级压缩上下文（摘要、风格、术语、最近译文）+ 批级上下文（前后段落）”，在成本、窗口、可恢复性与一致性之间折中。
- **Wenyi 实现（`VERIFIED`）**：
  - 请求单位始终是“段”（`Segment`/`Unit`），每请求可由多个段组成（批），但模型必须按段一一对应返回（`steps/agents/translator.py:178-188`）。没有整章或整书单次翻译的实现；整书信息只能通过压缩后的 `chapter_digest`/`book_synopsis`/`style_brief`/glossary 进入（`preparation.py:242-279`；`book_understanding.py:67-246`）。
  - 长段超过 `max_tokens_per_segment` 时按句切为多个 slice（`formats/ingest/segmenter.py:22-62`），仍以整段作为 `Unit` 对调用者暴露（`formats/documents.py:232-272`）；slice 边界用 `continue_slices` 补回空白（`translation.py:668-690`）。
  - 章节级压缩上下文：`chapter_digests` 在初始化时按章生成并缓存于 `chapter.meta["source_digest"]`（`book_understanding.py:152-246`）；全书 `book_synopsis` 由各章 digest 归约生成（`book_understanding.py:67-130`）。
  - BabelDOC PDF 因版面/阅读顺序特殊，不允许 token 切片（`segmenter.py:122-124`），但按 `BabeldocContext.groups` 将不同版面角色/section 分开批处理（`pipeline/translate/babeldoc_context.py:104-113`）。
- **衡量**：Wenyi 选择的是“段级输出 + 压缩上文 + 可选整章/全书摘要”；是否足够取决于模型对压缩信息的利用（`UNKNOWN`），并非理论上的最优上下文。

---

## 3. 上下文窗口与全书一致性

- **一般理论（`INFERRED`）**：有效上下文受模型训练长度、位置偏置、噪声干扰与成本影响；不是“窗口越大越好”。上下文选择（相关性、近因性、压缩）常比长度更关键；一致性需要可验证/可更新的状态（术语表、人物表、摘要树），而不是简单拼接前文。
- **Wenyi 实现（`VERIFIED`）**：
  - 滚动最近译文：`TranslationService.recent_context`（`translation.py:585-617`）逆序读取正式章节 target，经 `render_recent_translations(targets, pipeline.rolling_context_tokens)` 截断，默认 512 tokens（`config.py:161`；`text/tokens.py:210-244`）。当 `start=0` 或跨章时按需加载前一章；BabelDOC 只取同 section 的正文段（`babeldoc_context.py:140-149`）。
  - 下一段参考：`Lookahead`（`lookahead.py:25-64`）或 `babeldoc_following`（`translation.py:619-651`），只给紧邻下一段原文，不跨越标题/新的逻辑分组（`text/units.py:65-84`）。
  - 风格/摘要/梗概：`_analyze_document` 采样 `_STYLE_SAMPLE_TOKENS=6000`（`preparation.py:36,250`）；`chapter_digests`/`book_synopsis` 预算由 `synopsis_source_tokens=8000`、`synopsis_reduce_tokens=12000` 控制（`config.py:175-176`）。
  - 全局状态：术语库全量注入每批（`translation.py:404-430`；见 §4）；`analysis.json` 的 `style_guide`/`book_synopsis` 保存后由所有后续阶段共享（`preparation.py:215-222`；`translation.py:119`；`review_workflow.py:166-189`）。
  - 全书 review 在翻译完成后以只读 shadow 视图逐章/块审校（`review_workflow.py:246-449`），作为独立一致性检查；`review_concurrency` 并行块，结果按位置合并（`review_chunks.py:89-92,430-469`）。
- **差距/风险**：滚动窗口仅 512 tokens，跨章处上下文很快截断；long-range 人物/情节一致性主要靠 synopsis/digest/glossary（压缩质量依赖于模型总结能力，`UNKNOWN`）；无自动上下文相关性打分，style/synopsis 对所有批次都注入（`translation.py:404-430`），可能稀释关键信息并增加 token 成本（`INFERRED`）。

---

## 4. 术语与上下文提示（Terminology / Context Prompting）

- **一般理论（`INFERRED`）**：术语表作为约束提示可提高一致性，但长列表会带来注意力分散、token 成本、冲突/过时条目污染；有效做法包括按批次相关度检索术语、结构化字段（类型/性别/别名/备注）、先抽取—确认—再约束的闭环、以及在解码后做确定性校验/修复。
- **Wenyi 实现（`VERIFIED`）**：
  - `GlossaryStore`（`glossary/store.py`）以 SQLite 保存 source→target、reading/type/gender/aliases/first_chapter/note/status 及 `term_conflicts`；`upsert_term` 对已有 target 不同的候选 **保留旧译**、置原行 `status='conflict'`、写冲突记录（338-410）；人工 `resolve_term`+`mark_conflicts_resolved`（412-422；`glossary/resolver.py:11-18`）。
  - 抽取在每批翻译后/恢复时/章末进行（`translation.py:367-402,462-488,327-365`），标题阶段也把 TOC/标题对写入术语库（`title_translation.py:261-286`）；新术语若在更早历史中出现，先调用 `glossary.align_history` 以首次出现的译文对齐候选（`steps/agents/glossary_extractor.py:285-328,178-283`）。
  - 注入：所有相关提示词渲染完整 glossary（`glossary/rendering.py:14-37`；`translation.py:404-430`；`agents/precision.py:51-78`），按插入序保持前缀缓存友好（`glossary/store.py:424-433`）；仅当 `pipeline.glossary_note_workers>0` 时才注入每批相关术语的 notes（`glossary/rendering.py:40-66`），而默认 `glossary_note_workers=0`（`config.py:163`）。
  - 类型化限制：`term_match_sources` 对 `SOURCE_ONLY_TYPES` 只按 source 精确匹配，避免称呼/敬称/口癖/固定表达的别名污染普通段落（`glossary/store.py:162-170`）；`trusted_match_sources` 对 note 引用只允许未被其他术语认领的别名且 `status=="ok"`（173-186）。
  - **没有任何确定性 post-check**：保存前不扫描译文是否包含应出现的术语/是否使用指定 target；一致性靠模型提示与后续 review（`review` 提示词含 glossary+note checks；`steps/agents/reviewer.py:102-122`）发现。`GlossaryExtractor.extract` 的请求失败会被 `_ask_json(default=[])` 吞为 `[]`（`steps/agents/base.py:162-185`；`steps/agents/glossary_extractor.py:118`），随后批仍记录 `batch_glossary_extracted` 事件检查点（`translation.py:387-402`）→ 抽取失败可被误当“无术语”（`VERIFIED` 代码路径，实际发生率 `UNKNOWN`）。
- **关系**：Wenyi 实现了“术语记忆 + 抽取 + 冲突人工解决 + 全量注入 + note 实验通道”的闭环，但注入是全量的（无按批相关度裁剪，除 note/alias 匹配规则），且缺少确定性执行与失败显式化，离理论上的“检索增强 + 验证 + 纠错”闭环仍有差距。

---

## 5. 翻译记忆（Translation Memory）的实际价值

- **一般理论（`INFERRED`）**：翻译记忆（TM）通过精确/模糊匹配复用过往译文，可节省成本并提高一致性；价值取决于重复率（系列书、修订、多版本/多格式）、匹配与维护成本、以及过期译文的污染风险。对全新单本书，TM 的收益主要来自“续跑不重译已完成段”而非跨书复用。
- **Wenyi 实现（`VERIFIED`）**：
  - **项目内/运行内记忆**：`RunStore` 将每段 `target` 持久化到章节 JSON（`storage/run_store.py:579-596`），同书同 target 语言的目录隔离（`run_store.py:91-150`；`config.py` 的 `paths.state_dir`/`targets`）。续跑时 `TranslationService.load_translation_inputs` 统计 `target is not None` 的段为 done（`translation.py:159-193`）；`resume_batches` 把已完成/未完成段切开（`translation_batch.py:96-117`）；完全已译批次在 `_resume_batch` 仅补对齐/术语抽取并记录 `batch_skipped`（`translation.py:327-365`）。
  - **内容身份**：`manifest.json` 绑定 `source_sha256`（`run_store.py:471-489,491-523`），源文变更会被拒绝复用（`input_preparation.py:102-106`；`preparation.py:125-129`）；`parsed_document.json` 绑定 `source_sha256`+ingest settings（`input_preparation.py:42-69`）。这相当于按整书内容身份 + 段落位置/源文复用译文，而非跨书 TM。
  - **引擎级 `Project`**：`project.py` 以 SQLite 按 `(unit name, source digest, step)` 保存分层结果（`project.py:38-69` 的表结构/查询），允许用户以 Unit id/digest 复用已完成步骤（文档注释 1-11）；`Unit.id`（`text/units.py:19-34`）可提供外部稳定身份。该路径独立于整书 `Orchestrator`。
  - **源文本/解析/上下文缓存**：`parsed_document.json`、`preparation/analysis/*`、`preparation/digests/*`、`glossary/history/requests/*`、`precision/...`、`review/...` 均为内容寻址缓存（见 pipeline A3/A8），续跑/改配置时避免重复模型调用。
- **差距/机会**：没有跨项目的翻译记忆库/模糊匹配（跨书 TM）；同一内容改文件名/换 target 语言不会复用已有译文（按运行目录与 source hash/manifest 隔离，`VERIFIED` 设计）；`Project` 的分层 digest 复用依赖调用方正确提供稳定 `Unit.name/digest`（用户 API，`project.py`），与内置工作流不共享同一存储。重复内容在书内不同位置不会自动复用（每段位置独立翻译）。

---

## 6. 提示词设计的影响（Prompt Design Effects）

- **一般理论（`INFERRED`）**：提示词的角色设定、示例、评分标准、格式约束、上下文顺序、语言/术语指令会显著影响生成质量与稳定性；provider 的 system message 权重、JSON mode、缓存前缀（前缀相同可提高 provider prompt cache 命中）以及温度/推理设置都会与提示词交互。指令过长会稀释关键约束；模板版本漂移会使缓存/评估失效。
- **Wenyi 实现（`VERIFIED`）**：
  - 模板文件位于 `i18n/data/tasks/*.txt`，经 `i18n/genres.py:compose` 生成 literary/academic 变体；`PolicyPlan` 冻结每个 phase 的模板/规则/资源，并把内容哈希写入 `fingerprint`/`semantic_fingerprint`（`i18n/policy/resolver.py:132-146,303-362`）；`task_fingerprint(prefix)` 只哈希选定模板与其实用 rule keys（`i18n/policy/models.py:178-203`）。
  - 覆盖机制：`Config.customize(prompts, readings)` / `PromptOverride` 替换 system（并附加 contract）或追加 literal instructions（`config.py:290-304`；`i18n/policy/overrides.py:28-48`），`steps/base.py:75-86` 把 `Prompt` 映射到 step 的 `_templates`。`READING_TEMPLATES`（`config.py:22-31`）决定哪些提示词接收 `readings` 说明；`lang_guidance` 对 translator/review_fixer/precision 特殊取 `configured_lang_guidance` 防止 instructions 影响该规则。
  - 提示词布局服务于 provider 前缀缓存：system 固定在先，`translator_user` 先放全书/章节慢变段，后放 batch 动态段（`i18n/data/tasks/translator_user.txt`；`steps/agents/translator.py:112-138`）；`optional_section` 保持空节字节稳定（`steps/agents/prompts.py:24-30`）；glossary 插入序/别名只追加（`glossary/store.py:119-125`）。
  - 任务级指令分离：`polisher_continue_user` 复用翻译对话（`steps/polisher.py:82-90`）；precision 将 `precision_packet` 固定前缀与 `precision_translate`/`precision_synthesize` 任务载荷分开（`steps/agents/precision.py:51-98`）；reviewer 的 note checks/object references 追加在 user 末尾（`steps/agents/reviewer.py:116-122` / `_note_checks` 40-78）；feedback 纠正追加在验证失败后（`steps/agents/precision.py:139-153`）。
  - **Provider 层额外提示词修改**：`providers/_openai_compatible.py:base_request_kwargs`（31-66）在 `json_mode=True` 时给 system 末尾追加 `Output must be valid json.`，并在最后 user 内容不含 `"json"` 时也追加；这是线协议层，**不纳入** `PolicyPlan` 指纹。Gemini 改为 `response_mime_type="application/json"`（`providers/gemini.py:250-252`）。`OpenAICompatibleClient.generate` 在 JSON 模式失败时可在 `json_object`/`json_schema` 间切换（`providers/openai_compatible.py:115-179`）。
  - **无显式 prompt 版本字段**；版本语义由内容哈希间接实现（改了模板→相关 derived cache 键变化），但没有变更日志/密钥轮换/灰度能力（`VERIFIED` 未见；`CONFLICTING` 风险：provider 侧提示后追加不在指纹里，改 provider 行为不导致本地缓存失效）。
- **关系**：Wenyi 把提示词当作“可冻结的配置 + 缓存身份”管理（工程化较好），但模板措辞/语言规则的科学评估没有内置（见 §12），新增 provider 的提示词修改可能绕过策略身份。

---

## 7. 多轮审校 vs 单次翻译

- **一般理论（`INFERRED`）**：单次生成快且便宜但易漏错；多轮“生成→审校→修订→复审”可提高某些错误类型的召回，但每轮增加成本/延迟，且可能引入新错误、震荡、或审校模型被误导；审校智能体的独立性（盲审、证据约束、仲裁）决定收益。是否值得取决于任务价值、错误代价、模型能力。
- **Wenyi 实现（`VERIFIED`）**：
  - 主翻译默认单次 draft + 可选一次 polish（`config.pipeline.polish=true` 默认），精度模式 3 draft+1 synthesis（`translation.py:432-460`；`agents/precision.py:176-195`）。没有在翻译进行中做自我审校；翻译阶段只做结构对齐与对象保护。
  - 全书审校在翻译完成后独立运行（`Orchestrator._run_review_locked`，`orchestrator.py:175-191`）：初始 `Reviewer` 按块（`review_chunks.py:89-92` 预算=3×batch）扫描 → `ReviewAgentLoop`（证据工具循环，最多 `review_agent_max_evidence_rounds=2`）验证/驳回/新增 issue → 跨块冲突 `ReviewConflictArbiter` 仲裁（`review_rounds.py:105-158`；`review_arbiter.py`）→ 进入 fix 轮（`ReviewFixer` 单段替换）直到 clean 连续 `review_clean_confirmations=2` 或达到 `review_fix_max_rounds=2`（`session.py:71-86,186-263`；`config.py:191-207`）。初始/修复均严格校验 JSON/候选/证据引用（A7 表）。
  - 默认 `review=true`、`review_agent_loop=true`、`review_fix_loop=true`、`review_conflict_arbitration=true`、`review_autofix=true`（`config.py:157-207`），意味着默认在翻译后执行多轮审校并自动发布修复；可关闭（`pipeline.review`、`review_fix_loop`、`review_autofix` 等）。
  - shadow-only 审校：审校与 fix 轮只改 `ReviewSessionState.target_overrides`（`session.py:113-123,393-394`），不写正式章节；只有 `review_autofix=true` 时 `AutofixPublisher.apply` 用 before_hash/current 校验后写正式章节（`autofix_publish.py:23-133`），失败/不匹配保留为 failed/partial。
- **成本/风险（理论+实现）**：多轮 review 的调用量取决于 chunk 数、issue 数、fix rounds（`review_concurrency` 只并行不减少 token）；`review` 是独立模型路由（`review.scan`/`review.verify`/`review.arbitrate`/`review.fix`，`llm/operations.py`）。收益未知（`UNKNOWN`）：没有内置离线 A/B 评估；`review` 可能漏检/误报/循环（代码检测 `cycle_detected`/`no_progress` 并停止，`session.py:354-375`）。质量上“多轮审校”不自动等于更好；Wenyi 通过证据约束与状态保护降低风险，但不能证明净收益。

---

## 8. 结构化输出可靠性（Structured Output Reliability）

- **一般理论（`INFERRED`）**：要求 JSON/固定 schema 可提升可解析性，但模型仍可能截断、加解释、漏字段、错类型、合并/拆分段落；“JSON mode”不同 provider 支持度/严格度不同（json_object vs json_schema）；本地修复库（如 json-repair）能提高可恢复率但可能生成结构上“看似合法、内容失真”的输出；严格校验 + 有限重试 + 减小请求规模比无限修复更可靠。
- **Wenyi 实现（`VERIFIED`）**：
  - 解析器 `llm/json_parser.py:parse_json_result`（91-116）：严格 `json.loads` 失败后 `json_repair.repair_json`，并区分 `none`/`boundary_only`/`structural`；仅 `none`/`boundary_only` 满足 `safe_for_complete_payload`（31-34）。
  - 使用策略并不统一：`parse_json_loose` 用于翻译/润色/分析/术语抽取/摘要（`llm/base.py:151-160`；`steps/agents/base.py:104-118`），严格+safe 用于 reviewer/fixer/agent loop/术语历史对齐/术语备注（`steps/agents/reviewer.py:145-174`；`review_fixer.py:294-310`；`review_actions.py:263-303`；`glossary_extractor.py:227-233`；`glossary_note.py:42-51`）。即主翻译接受 `structural` 修复，审校拒绝（`VERIFIED` 不一致；实际影响 `UNKNOWN`/`INFERRED` 风险）。
  - 任务校验严格：条数/类型/空值（translator/precision/polisher）、index/type/detail/suggestion 枚举与字符（reviewer）、`reviewed_segments`/`complete`（reviewer）、agent loop 候选/证据/请求去重与限制（`review_actions.py:86-117,135-389`）、fixer 精确字段集/hash/quote pairs（`review_fixer.py:312-342`）、note 事实 schema/触发词/引用（`glossary_note.py:174-261` + `glossary/notes.py:28-47`）、标题长度（`title_translator.py`）。
  - 失败处理：翻译对齐失败重试 `align_retry_limit` 次后逐段兜底（`agents/translator.py:286-333`）；review 块失败二分到单段并 `review_output_retries` 次重试（`review_chunks.py:372-423`）；precision 对齐失败带反馈重试（`agents/precision.py:100-153`）；JSON 模式在 OpenAI 兼容端可切换 dialect 一次（`providers/openai_compatible.py:115-179`）。
  - **反例/缺口**：`GlossaryExtractor.extract` 的解析/请求异常被 `_ask_json(default=[])` 吞成空列表（`steps/agents/base.py:162-185`；`glossary_extractor.py:118`），且抽取事件仍被记录为完成检查点（`translation.py:387-402`）——结构化失败变成“无术语”的静默数据丢失路径（`VERIFIED` 代码；实际频率 `UNKNOWN`）。
  - 截断：`TruncatedResponseError` 对不同任务含义不同：`retrying.retry_reason` 只对 `synopsis.chapter/book` 在传输层重试（`retrying.py:213-251`）；translator 把 `TruncatedResponseError`/`JsonParseError` 转 `AlignmentError` 进入对齐重试/逐段降级（`agents/translator.py:170-177`）；review 把截断映射成 `ReviewOutputError("truncated_response")` 以触发二分（`review_chunks.py:196-202`）。
- **关系**：Wenyi 的结构校验与分层重试是工程强项；loose/strict 策略不一致与 extractor 静默兜底是缺口；若 provider 返回“结构修复后长度刚好正确”的错误 JSON，主翻译无法识别（`INFERRED`）。

---

## 9. 推理/思考 token vs 可见输出预算（Reasoning vs Visible Output Budget）

- **一般理论（`INFERRED`）**：带思考/推理的模型常先生成不可见（或另行字段返回）的 reasoning/thinking tokens；不同 provider 对“reasoning 是否计入 `max_tokens`/`max_output_tokens`”以及是否在 usage 中单列 `reasoning_tokens` 处理不同。工程上若推理与可见答案共享输出预算，较小的 `max_tokens` 可能导致可见答案被截断；若上限只约束可见输出则不会。可靠做法是按 provider 明确文档/实测设置并给思考留足余量，统一用量统计需包含 reasoning token。
- **Wenyi 实现（`VERIFIED` / `UNKNOWN`）**：
  - `ProviderConfig`/`ModelConfig` 只有 `max_output_tokens`、timeout、max_retries、max_concurrency、stream 等（`llm/configuration.py:61-108`），无独立 reasoning budget 字段；`thinking` 通过 model options 控制（见 provider 文档）。
  - `OpenAICompatibleBaseClient.output_limit`（`providers/_openai_compatible.py:200-210`）：若 thinking 开启且显式 `max_output_tokens<4096` 直接报错；若未显式且传入 hint，则返回 `max(hint, 4096)`；这反映了“thinking 需要至少约 4k 输出余量”的工程经验，但代码没有说明/验证 4k 是否包含推理。`thinking_control` 的 levels 定义在 `llm/thinking.py:32-45`、`providers/*`。
  - 请求构造：OpenAI 用 `max_completion_tokens`（`providers/openai.py:33-49`）；OpenAI 兼容/DeepSeek/OpenRouter/OpenCode Go 用 `max_tokens`（各 `build_request_kwargs`）；Gemini 用 `max_output_tokens`（`providers/gemini.py:253-256`）；都没有另设 reasoning token cap。
  - 用量：Gemini 的 `extract_gemini_usage` 把 `candidates_token_count + thoughts_token_count` 计入 `completion_tokens`（`gemini.py:114-120`），说明 Gemini usage 中推理 token 被 Wenyi 归入输出侧统计；OpenAI 兼容 `normalize_openai_usage` 只读取 `prompt_tokens/completion_tokens/total_tokens` 及 cache 字段（`_openai_compatible.py:81-127`），`UsageSample`（`llm/usage.py:38-65`）无独立 reasoning 字段；DeepSeek normalize 也只看 prompt/completion/cache（`deepseek.py:22-35`）。Router 的 `RequestLimit` 预留以 `estimate = bytes/divisor + 256 + route.max_output_tokens`（`router.py:235-245`），若 reasoning 与 output 共享上限，预留估计包含该上限；若 reasoning 另计，则实际 `usage` 的 total_tokens 会更大并回写 reservation actual（`limits.py:156-172`）。
  - **结论（`UNKNOWN`）**：Wenyi 代码没有解决“推理 token 是否与可见输出共享 `max_output_tokens`”的 provider 语义——代码中看不到统一答案；这取决于每个模型/网关的实际行为。可验证的是：Gemini usage 把 thoughts 计入 completion；OpenAI 兼容基类在 thinking 时强制/默认给到至少 4096 的输出预算；其他 provider 的预算/截断行为需按真实服务验证（本审计未运行外部服务）。
- **风险**：管线大多数 `complete` 调用不传 `max_tokens`（`steps/agents/base.py:112-117`），因此思考模型可能使用模型配置里的 `max_output_tokens`（若未配置则传 None，由 provider 默认）；若 provider 默认较小，可见答案被 reasoning 挤压截断的风险未在客户端被识别（`UNKNOWN`/`INFERRED`）。`TruncatedResponseError` 仅在 `finish_reason=="length"`（`_openai_compatible.py:257-262`）或 Gemini `MAX_TOKENS`（`gemini.py:299-301`）等被显式识别时触发。

---

## 10. 多模型协作的收益与成本（Multi-model Collaboration）

- **一般理论（`INFERRED`）**：多模型可带来互补能力（翻译/审校/仲裁/结构化任务用不同模型，按成本分层），但增加配置复杂度、成本核算难度、上下文/格式不一致（不同 provider 的 JSON/指令行为不同）、延迟与运维面。通常让技能不同的模型承担不同角色（便宜模型做抽取/摘要，强模型做主译/审校）比同一模型多轮更可控；路由 fallback 可提高可用性但需注意失败时状态可恢复。
- **Wenyi 实现（`VERIFIED`）**：
  - 操作级路由：17 个注册操作（`llm/operations.py:58-155`），每个可在 `LLMConfig.routes.<operation>.model` 独立选 profile（连接/模型）与 `fallbacks`，以及 `thinking` 覆盖（`llm/configuration.py:127-134,231-249`；`llm/routing.py:138-150`）。`Engine(models={...})` 可按任务名（translate/polish/review/verify/revise/extract_terms/summarize/describe_style）为不同步骤指定模型（`engine.py:49-65,108-118`）；`BookWorkflow`/`Config` 可通过 routes 配置。
  - `Numbered fallback`：仅非 `resumable_conversation` 操作允许 `fallbacks`；`review.verify`/`review.arbitrate`/`autofix.verify` 被禁止（`operations.py:111-145`；`routing.py:156-162`；`connection.py:85-89`），保证多轮证据/仲裁不被中途换模型截断；主路由失败且异常可重试时 `RoutedLLMClient._complete` 切到下一个 fallback（`router.py:189-286`）。
  - 操作间模型独立：翻译（`translation.body`/`polish.body`）、标题（`translation.title`）、术语抽取（`glossary.extract`/`glossary.align_history`/`glossary.note`）、审校（`review.scan`/`verify`/`arbitrate`/`fix`）、自动修复（`autofix.verify`/`fix`）、分析/摘要（`analysis.style`/`synopsis.*`）、语言检测（`language.detect`）都有独立 operation；`LLMConfig` 默认可都由同一 provider 预设（如 deepseek）承担，也可分别路由（`configuration.py:165-262`；`registry.py:113-139`）。
  - 用量按 provider/model 归因：`UsageTracker.record` 分 `by_provider/by_model/by_stage/by_tier` 四个维度（`llm/usage.py:298-329`），`Engine.usage()`/`usage_summary` 输出按模型/任务（`engine.py:374-390`）；`UsageCoordinator` 将增量累计到 `usage.json`/review ledger（`runtime_usage.py:46-81`）。
  - 精度模式内部并不是多模型：3 个草稿共享同一 `translation.body` 路由与 `PrecisionTranslator` agent（`agents/precision.py:176-195` 调用 `translation.body`/`polish.body`），没有“草稿用不同模型”的配置；多模型协作仅通过 operation 级路由/fallback 实现。
- **成本/收益**：多模型带来费用归因和 fallback，但也带来路由/凭据/JSON 方言/usage 归一化的复杂度；不同 provider 的 `normalize_*_usage`、thinking 字段、JSON 模式实现分散在 `llm/providers/`（见 provider 文档）。收益（质量/可用性）没有内置评估工具验证（`UNKNOWN`）。`fallback` 在重试耗尽后发生，可能重复计费（首个 provider 的失败尝试与 fallback 成功调用都消耗 token，`router.py:218-233` 记录每次带 sample 的调用）。

---

## 11. 对齐与完整性（Alignment & Completeness）

- **一般理论（`INFERRED`）**：长文翻译系统需要保证每个输入单元都有对应输出、对象/标记不丢失、格式可回填。常见手段：数量校验、结构化输出（每段独立 ID/标记）、逐段降级、占位符约束与后校验、切分边界的显式恢复；“模型输出结构正确”与“语义完整”不同，完整性（漏译/增译）需要审校/人工/自动评估。
- **Wenyi 实现（`VERIFIED`）**：
  - `RichText`（`text/richtext.py`）用 U+FFFC 占位对象、校验数量/span/key；`Marked.restore` 只还原已验证标记；`as_translation` 将译文与源 item 绑定，未覆盖项进入 `unresolved`（`text/units.py:110-138`）；写入前 `with_fallback` 追加未解析对象并丢弃未解析样式（`richtext.py:206-217`）。
  - 翻译/精度/标题/审校/修复每任务都有长度/类型/字段校验（A7 表；`steps/agents/translator.py:178-188`；`review_actions.py:135-389`；`review_fixer.py:312-342`；`agents/precision.py:155-174`；`agents/title_translator.py:38-41`）。
  - 翻译过滤无需翻译的段（`_needs_translation`，`agents/translator.py:29-37`），长度按过滤后段数；对齐失败逐段兜底（308-333）；审校 chunk 失败递归二分（`review_chunks.py:372-423`）。
  - 切片边界：`continue_slices` 用 `join_text` 补齐（`translation.py:668-690`）；`segmenter.split_long_segments` 保留首片元数据（`segmenter.py:37-49`），后续片不继承 `meta`（`51-60`，对象/注释主要落在首片）。
  - 回填：`formats/documents.write`→`_fill` 按 `(chapter, segment)` 匹配原解析文档并逐 Unit 写回 `segment.target`/`_place` 生成 placement（`formats/documents.py:473-502,539-560`）；`ExportSnapshotStore` 用冻结 manifest/chapters（`run_store.py:525-550,834-878`）；`saved_translation` 按保存切片重建 RichText 并对未匹配项保持 unresolved（`documents.py:393-454`）。
  - 注释/样式对齐：`AnnotationService.align_annotations_after_batch` / `repair_fallbacks`（`pipeline/annotate/annotations.py:311-370,377-...`）、`DocxStyleService.align_styles_after_batch`（`pipeline/annotate/docx_styles.py:132-...`）在批次后执行；失败有 fallback 位置策略，PDF 可省略失败项（`config.yaml` 注释 `annotation_alignment`）。
- **差距**：语义完整性（漏译/增译）不在翻译阶段自动验证，仅靠结构对齐 + review（`review` 可关）；对象丢失时写入器会 append unresolved placeholders（`with_fallback`），不是阻止发布（`INFERRED` 对质量的影响）；对齐算法全边界未审计（`UNKNOWN`）。

---

## 12. 自动化质量评估的边界（Automated Quality Assessment Limits）

- **一般理论（`INFERRED`）**：自动指标（BLEU/COMET/chrF/TER/LLM-as-judge）各有偏差：参考译文缺乏时无法计算；LLM 评判有位置/冗长/自偏好偏差；低资源语言/文学文本/风格保持难以量化；统计显著性与人工评审成本不可忽略。自动评分只能作为筛选/回归信号，不能替代人工或证明语义正确。对文学长文，风格、人物声音、文化适配、语气与节奏的评估尤其依赖读者/领域专家。
- **Wenyi 实现（`VERIFIED`）**：
  - 代码中没有任何内建自动翻译质量评分指标或评估 pipeline（未发现 BLEU/COMET/LLM judge/参考对比；`grep`/模块阅读范围内无对应实现 → 若外部脚本存在则超出本次范围，`UNKNOWN`）。
  - 内置“质量相关”输出是模型审校结果：`ReviewerAgent.review_result` 的 issues（type/index/detail/suggestion/glossary_alerts）、agent loop 的 confirmed/dismissed、仲裁结果、fix patches、`ReviewRunStore` 的最终 `issues`/`changes`/`summary`（`review_workflow.py:246-449`；`review_results.py:167-317`；`review/run_store.py`）。它们是**模型判断的结构化记录**，不是客观质量分数；代码保证的是流程/字段/引用/恢复完整性，而非判断正确性。
  - 有测试（如 `packages/core/tests/test_review_*.py`、`test_orchestrator_review.py`）用 FakeClient 校验行为/恢复，但本次未运行测试，且这些测试不能衡量真实翻译质量（测试仅验证软件行为，`VERIFIED` 通过测试文件命名/内容调查；未执行）。
  - 文档/AGENTS 要求重大 prompt 语义变更用公版文本做前后对比（`AGENTS.md` 验证章节），但仓库核心没有内置评估命令/基准数据（`VERIFIED` 源码范围内未见；外部贡献流程层面）。
- **边界**：审校结果本身可能漏检/误报（模型能力限制）；`review` 若默认开启并 `review_autofix=true`，自动质量评估直接驱动正式发布，因此对审校模型错误的容忍度很低（Stage 2/本审计风险）。没有参考译文的文学翻译无法自动断言“正确”，Wenyi 的 QC 只能降低明显结构/术语/漏译错误并保留人工编辑入口。

---

## 13. 汇总：理论 vs 实现对照

| 方向 | 一般理论要点（`INFERRED`） | Wenyi 已实现（`VERIFIED`） | 关键缺口/风险 |
|---|---|---|---|
| 1 LLM 长文机制 | 多请求、无跨请求记忆；工程管状态/上下文 | 章/段/批切分串行；磁盘/存储状态与检查点（`translation.py`；`run_store.py`） | 无 context-window 配置；前缀不计入批预算（`llm/configuration.py`） |
| 2 段 vs 章 vs 全书 | 段级上下文缺失；整章受窗口/长度限制 | 段/切片+批；摘要树/梗概/风格/最近 512 token；不给整章/整书一次（`config.py:130-131,161`；`book_understanding.py`） | 上下文质量/模型利用率 `UNKNOWN`；0 值注释 `CONFLICTING` |
| 3 上下文窗口/一致性 | 上下文选择/噪声/位置偏置 | rolling 512、Lookahead、synopsis/digest/glossary；review 后置检查（`translation.py:585-651`；`review_workflow.py`） | 无相关性打分/窗口建模；rolling 很短；长程一致性依赖摘要 |
| 4 术语/上下文提示 | 检索相关术语、结构化、确定性校验 | SQLite 术语+冲突保留+人工解决+首次出现对齐+全量注入+可选 notes（`glossary/store.py:338-422`；`glossary_extractor.py`） | 无确定性 post-check；全量注入；抽取失败静默 `[]`+仍 checkpoint |
| 5 TM 实际价值 | 重复率决定价值；避免过期污染 | 同书续跑复用 targets/内容寻址缓存；`Project` SQLite 分层复用（`run_store.py`；`project.py`） | 无跨书 TM/模糊匹配/书内重复段复用；target 语言隔离 |
| 6 提示词设计 | 角色/格式/顺序/缓存/版本交互 | 模板文件+genre+PolicyPlan 指纹+override+前缀布局+可选 notes（`i18n/policy/resolver.py`；`translator_user.txt`） | 无显式版本/灰度；provider 追加的 JSON 指令不在策略指纹内 |
| 7 多轮审校 vs 单次 | 收益成本权衡、需独立与终止 | 翻译单次+可选 polish/精度；review 扫描→证据 agent→仲裁→fix 轮→clean 确认→可选 autofix 发布（`review_*.py`；`session.py`） | 无自动 A/B/质量验证；默认自动发布；多轮成本高；模型错误无法避免 |
| 8 结构化输出 | schema 校验/截断/修复风险 | 严格校验+loose/strict 修复分级+重试/二分/降级+逐调用记录（`json_parser.py`；`precision_records.py`） | loose 用于主翻译、strict 用于审校；extractor 静默 `[]`；修复可能“结构合法语义错” |
| 9 reasoning vs 可见输出 | provider 语义不同、需留余量/统计 | thinking 控件/下限 4096（OpenAI 兼容）；Gemini thoughts 计入 completion；usage 有/无 thinking 字段差异（`providers/_openai_compatible.py:200-210`；`gemini.py:105-136`） | 是否共享输出预算 `UNKNOWN`；多数管线调用不传 max_tokens；无独立 reasoning 预算/计量 |
| 10 多模型协作 | 角色分工+成本归因+复杂度 | 17 个操作独立路由/thinking/用量；allow fallback 限制；Engine 任务映射；`by_provider/by_model/by_stage`（`operations.py`；`routing.py`；`usage.py`） | 精度/草稿非多模型；fallback 重试计费；无质量评估；provider 方言差异 |
| 11 对齐/完整性 | 数量/占位/边界/完整性 | `RichText`/`Marked`/`as_translation`；逐任务校验；切片补白；写回 placement；注释/样式对齐；审校 chunk 二分（`richText.py`；`translation.py:668-690`；`review_chunks.py:372-423`） | 语义完整性仅靠 review；unresolved 对象 append 不阻止保存；对齐算法全边界 `UNKNOWN` |
| 12 自动质量评估边界 | 指标有偏、文学难量化、需人工 | 仅模型审校结构化 issues/changes；无内建 BLEU/COMET/judge；测试为行为测试 | 审校漏检/误报未量化；默认 autofix 直接发布；无参考基准/离线评估 |

---

## 14. 事实 / 推断 / 未知（本文件）

- `VERIFIED`：第 1-13 节中所有带路径/函数/行号的 Wenyi 实现；模板/策略指纹机制；review 状态机、默认开关与 autofix 发布规则；JSON 解析分级与各任务校验；thinking 控件/用量归一化/输出上限下限 4096；`GlossaryExtractor` 默认 `[]` 与检查点事件；`pipeline/translate/precision.py`、`book_understanding.py`、`review_chunks.py` 的并发与恢复代码；Stage 2 已记录的风险摘要。
- `INFERRED`（一般理论/推断，未运行验证）：上下文长度与位置偏差对质量的影响；多轮审校净收益；TM 在真实重复率下的收益；修复库导致语义失真的概率；共享输出预算对 thinking 截断的实际发生率；loose/strict 不一致带来错误译文保存的概率；glossary 全量注入对模型注意力/成本的量化影响。
- `UNKNOWN`：各 provider 对 `max_output_tokens`/`max_tokens` 与 reasoning tokens 的确切计费/上限语义；模型实际漏译/误译/术语违背率；review 各模型的检出率/误报率/收敛质量；真实 provider 返回需要修复 JSON 的频率；自动质量评估若由外部脚本提供的情形（本仓库核心无实现）；`i18n/data` 全部资源与 `llm/providers/` 其余 adapter（openai_compatible 之外部分）的细节未逐行读。
- 本文件不将理论能力表述为已实现；如与代码有冲突，以 [TRANSLATION_PIPELINE.md](TRANSLATION_PIPELINE.md) 的带行号证据为准。Stage 2 完整报告：[EXECUTIVE_SUMMARY](../../reports/stage2/EXECUTIVE_SUMMARY.md)、[technical-debt-inventory](../../reports/stage2/technical-debt-inventory.md)。
