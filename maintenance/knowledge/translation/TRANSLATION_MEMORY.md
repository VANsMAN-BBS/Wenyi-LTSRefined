# 翻译记忆（Translation Memory，C2）
> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

说明：除特别注明外，源码路径相对仓库根；正文用 `packages/core/wenyi_core/` 前缀下的相对路径。本文只基于静态源码与元数据/依赖检索下结论；未运行任何测试、模型或外部服务，也不读取用户私有书籍/状态数据。

---

## 1. 结论先行

**Wenyi 没有通用翻译记忆库（TM）**：没有“句子对翻译库 + 模糊检索/相似度召回 + 跨书复用”的子系统；没有嵌入向量数据库、向量索引、相似度搜索或语义近邻检索。`packages/**/*.py`（含 `wenyi_core`、`packages/backend`、`apps/api/wenyi_api`、`apps/desktop/backend` 的 Python 源）以及前端/Rust/JSON 源中检索 `embedding|embeddings|faiss|chromadb|qdrant|pgvector|sentence_transformers|vector_store|VectorStore|cosine_similarity|similarity search` 等关键词没有发现实现或依赖；各 `pyproject.toml` 也没有 `faiss`/`chromadb`/`sentence-transformers`/`pgvector`（`VERIFIED`：检索范围仅限本仓库源码与 manifest，不涵盖二进制、锁定环境外的外部服务或未检出的远端分支）。因此不存在全局可复用的翻译记忆（`VERIFIED` 按上述范围）。

实际存在的是 **6 类“重用”机制**，应按用途区分（均为 `VERIFIED` 代码事实）：

| 机制 | 重用的是什么 | 是否语义 TM | 作用域 | 代表位置 |
| --- | --- | --- | --- | --- |
| 运行内翻译历史 `history` | 已译段落的 `(source, target, chapter, segment)` 证据 | 否（只用于术语首次出现对齐） | 单次 `TranslationService.run` 内存 | `pipeline/translate/translation.py:41-49, 159-213`；`steps/agents/glossary_extractor.py:49-56` |
| 滚动前文 / 邻域上下文 | 同一本书前文章节/批次的正式 `target` 文本 | 否（上下文窗口，不是可检索库） | 本次请求组装的提示窗口（默认 `rolling_context_tokens=512`） | `pipeline/translate/translation.py:585-617`；`text/tokens.py:210+` |
| 术语首次出现对齐缓存 | 历史首现段落的 `(source,target)` 证据与对齐结论 | 否（术语一致性辅助） | 单个运行目录（按书源/策略/模型/提示哈希） | `steps/agents/glossary_extractor.py:178-283` |
| 提示/产物缓存（analysis、digests、synopsis、glossary notes、precision） | 过去模型调用结果的可复用副本 | 否（输入不变时跳过重算） | 单书运行目录 | 见 §4 清单 |
| Review 缓存（chunks/initial/agent/fixer traces） | 过去模型调用的块级/位置级结果 | 否（审校断点续跑） | 单次 Review 目录（round 作用域） | `review/run_store.py`；`pipeline/review/review_chunks.py`；`review_rounds.py` |
| 工作区修订/基线（`editing`/`WorkspaceStorage`） | 某项目内的冻结书籍状态与编辑历史 | 否（版本历史/分支，不是跨书记忆） | 单项目运行目录 | `editing/snapshot.py`；`editing/workspace.py`；`storage/workspace.py` |

“模糊”只存在于**术语表层匹配**（NFKC/casefold、ruby 剥离、按脚本分词的子串/词边界匹配，见 [TERMINOLOGY_SYSTEM.md](./TERMINOLOGY_SYSTEM.md) §4），以及**续跑时按内容/配置指纹找同一工作**；不存在“相似句/相似段”检索或基于向量的翻译复用（`VERIFIED`：未发现相关代码路径）。

---

## 2. 区分：翻译记忆 vs 缓存 vs 状态

- **TM（不存在）**：以任意新句去查询旧译文并返回候选，通常需要双语语料库、检索（精确/模糊/向量）、匹配阈值与采纳策略。Wenyi 的正式翻译始终从源文重新请求模型（`Translator.draft_batch` 每次都组装并发送提示，`steps/agents/translator.py:248-333`）；没有代码根据相似源句返回既有译文。
- **缓存（存在）**：让**同一个输入**（内容、配置、推断/模型身份、提示/上下文等指纹都相同）不重复付费；输入一变即失效或生成新键。缓存不改变“新输入需要重新翻译”的事实。
- **状态与历史（存在）**：已保存的译文/术语/分析/审校结果，用于续跑、上下文、导出与人工编辑；其中“前文正式译文”在本次组装时充当上下文（rolling context），但不是可检索的 TM。
- **工作区修订（存在）**：用户在编辑工作区显式保存的不可变状态与修订链，用于预览、撤回、恢复、发布与私有运行（`editing/workspace.py:46-75, 154-186`）；它是项目内的版本历史，不是跨书翻译记忆。

---

## 3. 运行内重用（不落盘为 TM）

### 3.1 `history`: `TranslatedSegmentEvidence`

- 结构：`TranslatedSegmentEvidence(chapter, segment, source, target)`，`frozen dataclass`（`steps/agents/glossary_extractor.py:49-56`）。
- 构建：`TranslationService.load_translation_inputs` 在进入章节循环前遍历所有章节（`read_chapters`，包括未完成章节），对每章调用 `update_translation_history(history, ci, 0, segments)`（`pipeline/translate/translation.py:159-193, 195-213`）：
  - 只收录 `(segment.target or "").strip()` 非空的段落；空译文不算证据；
  - key 为 `(chapter, 从 0 开始的段位置)`；`segment` 字段写该位置值；`target` 是 strip 后的文本（写回提示/对齐用 strip 后文本）。
  - 因为传入起点为 0，**恢复运行**时已有章节（包括本次不重译的已完成章节）也会进入 `history`；`targets` 只含待译章节（`load_translation_inputs` 对 `ChapterSnapshotReader` 只收 `status != done`，否则用 `store.pending_chapters()`）。
- 更新：每完成一批并保存后，`_translate_batch` 调 `update_translation_history(run.history, ci, start, batch)`（`translation.py:400`）；`build` 时按章节/批起点写 key。
- 使用：仅传给 `GlossaryExtractor.extract_and_store(history=..., before=...)`（`translation.py:338-347, 388-397, 469-477`），在 `_first_occurrences` 里：
  - 只对库中不存在的候选 `term.source` 查历史（`store.get_term(source) is None`）；
  - 排序 `(chapter, segment)` 后只接受 `(evidence.chapter, evidence.segment) < before` 的段落；
  - 用 `source_matches_text(source, evidence.source)` 找**第一次出现**，返回最早匹配段落；
  - 必须提供 `before`，否则 `occurrences={}`，不会做历史对齐（`extract_and_store` 359-361）。
- **范围与生命周期**：只是本次 `TranslationService.run` 的内存字典；每次运行从存储重建；不单独落盘、不跨运行保存、不按相似度检索。`history` 中的 `target` 若其后被人工修改，下一次运行会从最新正式章节重建（`VERIFIED`）。
- **注意**：`history` 的 `segment` 是段位置（`start_index + offset`，`translation.py:203-213`），而 `TranslatedSegmentEvidence` 又有章节和段落文本，术语对齐缓存把首现的 `(chapter, segment, source, target)` 写进候选 JSON。`_first_occurrences` 的 `before=(chapter,start_index)` 按同一坐标比较。

### 3.2 滚动前文（rolling recent context）

- `TranslationService.recent_context(store, chapter, start, policy)`（`pipeline/translate/translation.py:585-617`）：
  - “正式章节是唯一上下文来源（fresh 与 resumed 都是）”；从当前章节 `start` 往前读取 `target`，跨章节边界时按需 `store.load_chapter` 前面章节；当前章节到头后继续加载前一章，直到渲染预算用尽。
  - 由 `render_recent_translations(targets, pipeline.rolling_context_tokens)`（`text/tokens.py:210+`）生成提示文本；默认 `rolling_context_tokens=512`（`config.py:161`），可设为 0（不提供前文）。
  - 有 `BabeldocContext` 时只用同节（section）的 `body` 目标（`BabeldocContext.recent_targets`，`pipeline/translate/babeldoc_context.py:140-149`），并按 `recent_context` 的 `policy` 逻辑过滤排版噪声/标题边界。
- 每次 `_plan_batch` 都按当前已保存的正式 `target` 重新计算（`translation.py:404-430`），所以同一章内刚保存的前一批会立即成为后一批的前文；没有单独的“前文缓存”。
- 批次计划把 `context` 字段固定进 `BatchPlan`（`pipeline/translate/translation_batch.py:14-28`），它参与精度缓存绑定（`precision.py:195` 的 `asdict(plan)`）；但**非精度模式没有为上下文本身做缓存**。
- **限制**：512 token 窗口、只取正式已保存译文（影子 Review/Autofix 工作文本不参与翻译）、BabelDOC 模式下受节边界/`body` 标记限制；它不是跨会话可检索的 TM。`Project._recent`（SDK）用 `render_recent_translations` 读项目层 `results`（`project.py:434-445`），是同一思想的项目内实现。

### 3.3 `Lookahead`（后文源文缓存，不是译文记忆）

`Lookahead`（`pipeline/translate/lookahead.py:25-64`）：`following()` 首次调用时通过 `read_chapters(store)` 加载全部章节，构造 `paragraph_units` 派生的 `Unit` 列表，按 `unit_list`/切片起点切分并对齐到当前章节；在本次运行内缓存（源文不可变）。只提供“下一段源文/后文参考”，不提供旧译文；不落盘。

### 3.4 术语首次出现对齐（历史翻译证据的受限复用）

见 [TERMINOLOGY_SYSTEM.md](./TERMINOLOGY_SYSTEM.md) §3.2-3.3。要点：

- 只复用“术语第一次出现的历史译文”用于给**新术语**选 target；不会把别的术语、别的句子的旧译文当候选翻译。
- 对齐请求的缓存 `glossary/history/requests/<content_hash(identity)>.json`，identity = `{version:1, source_sha256, policy: language_policy.fingerprint, routing: config.llm.model_dump(mode="json"), prompts: [system,user]}`（`glossary_extractor.py:194-204`）。
  - 命中复用前严格校验 `schema_version`、`resolved` 类型、source 属于当前候选、target 非空且出现在对应历史译文中；不合法抛 `ValueError`，不会静默重算（205-221）。
  - 只缓存 `resolved`（含明确留下的未解决候选的缺席）；未解决候选同时写 `glossary/history/diagnostics/<hash>.json` 并记录 `glossary_history_alignment_deferred` 事件（250-282）。
  - 缓存只在 `store` 是 `Storage`（流水线路径）时启用；SDK 的 `TermExtractor.extract` 传 `_align_with_first_occurrences(new, first)` 不带 store，直接每次调用模型（`steps/terms.py:121-125`）。
- **限制**：缓存键绑定了整段渲染后的 `system+user` 提示（候选 JSON 包含全组术语与首现完整段落），候选中任一术语/段落变化即生成新键；旧缓存不清理；单书目录内有效，跨书不共享（键不含书名但文件位于运行目录，且 `source_sha256` 绑定源）。

### 3.5 `GlossaryNotes` 批缓存（可选）

- 键 `glossary/notes/<digest>`，digest = `content_hash([identity, scope, chapter, start, window.pairs])`，identity = `[3, task_fingerprint("glossary_note_system"), inference_snapshot(llm, ("glossary.note",)), manifest.source_sha256]`（`pipeline/translate/glossary_notes.py:28-33, 58-63`）。
- `done.json` 记录该窗口已覆盖的 `terms`（来源见 §5）；存在即返回。每术语结果 `<root>/<content_hash(term.source)>.json` 保存 `{before, lines, outcome, rejections, published}`；重跑时未发布的已缓存结果会按当前绑定 `_publish`。
- 它缓存的是“术语笔记模型输出+发布状态”，不缓存术语映射本身（映射走 `GlossaryStore`），也不缓存普通译文。

### 3.6 精度模式的草稿/综合/发布缓存

详见 §4.2 与 [QUALITY_CONTROL.md](./QUALITY_CONTROL.md) §2.4。该缓存最具“可复用译文”的意味：它保留同一批次 `T1..T3` 草稿、综合结果与发布记录，输入相同（同一绑定指纹）时复用这些产物；但它不是按源句检索的 TM，且每个键只对应固定章节/起点/长度与整组输入（`pipeline/translate/precision.py:192-212`）。

---

## 4. 落盘缓存/状态全清单（键、范围、失效、复用条件、限制）

> 以下均在单书运行目录（或项目存储）内，路径相对运行目录；`UNKNOWN`/限制已逐项注明。

### 4.1 解析与源缓存

| 产物 | 键 / 路径 | 范围 | 失效/复用条件 | 限制 |
| --- | --- | --- | --- | --- |
| 解析文档缓存 | `<run>/parsed_document.json`；内容 `{source_sha256, ingest_config, document}` | 单运行目录 | 仅当 `source_sha256` 等于当前输入 SHA-256 且 `ingest_config` 等于当前配置时复用；`ingest_config` 仅含 `source_lang,target_lang,max_tokens_per_segment,pdf_backend,babeldoc_bridge_url,babeldoc_pages,babeldoc_timeout`（不含模型/流水线/切批大小）；MinerU PDF 还要求 `epub_object` schema 匹配且派生的缓存 EPUB 存在；否则重新解析并覆盖（`pipeline/prepare/input_preparation.py:29-69, 92-149`） | 旧解析缓存只按上述键；更改分段批预算不会使解析缓存失效（`VERIFIED` 键范围） |
| BabelDOC 抽取缓存 | `source_dir/<source_sha256>/babeldoc_extract.json`，内容 `{pages, extract}`（含 bridge `session_id`、paragraphs 等）；`read_pdf_babeldoc_once` 保存；`read_pdf_babeldoc` 可按 `cache_dir` 保存 | 源缓存目录（按源 SHA-256） | 复用需文件存在、`_saved_extract` 中 `pages == 当前 babeldoc_pages`、`renew` 为假；抽取前后再比对源 SHA-256（变化抛 `BabeldocBridgeError`）（`formats/ingest/pdf_babeldoc.py:392-471`） | 页面选择变化则重抽；不校验 bridge 版本/抽取 schema（除非反序列化失败再报错）；缓存包含私有源文本 |
| MinerU 派生 EPUB 缓存 | `source_dir` 下按 `(source_sha256, MINERU_EPUB_DIGEST)` 定位的缓存 EPUB（由 `cached_epub_source` 读取） | 源缓存目录 | 存在且摘要匹配；缺失或改变在 `require_resumable`/`load_parsed_document` 阶段即失败，停止后续付费步骤（`input_preparation.py:55-60, 72-89, 116-117`） | 仅 MinerU 路径；`UNKNOWN` 具体文件命名/清理策略（在 `files/` 内） |
| 文档对象/清单 | `manifest.json`、`chapters/*.json`、`annotation_contexts.json`、`analysis.json` | 单书运行目录 | 以 `manifest.initialized` 为初始化成功标志；`source_sha256` 绑定输入（`AGENTS.md`；`storage/run_store.py`）；编辑/重译覆盖对应 artifact | 不是缓存，是正式状态；见下 |

### 4.2 分析与理解缓存（prescan/analysis）

| 产物 | 键 | 失效/复用 | 限制 |
| --- | --- | --- | --- |
| 风格分析产物 | `preparation/analysis/<content_hash({source: source_hash, sample, digests, policy: analysis.task_fingerprint("analyzer"), routing: llm.model_dump(mode="json")})>.json`（`pipeline/prepare/preparation.py:242-279`） | 键变即不命中；命中直接返回 artifact，**不检查其中字段结构**（`isinstance(saved, dict)` 即返回）；`_rebuild_analysis` 另按 `analysis["style_policy"] != current task_fingerprint` 决定是否重跑模型（294-316） | 未做版本号；依赖 `model_dump` 序列化稳定；保存的 `analysis.json` 可能被人工编辑（Web `PUT /analysis`）而 artifact 不变 |
| `analysis.json` | 不是哈希缓存，而是正式状态：`style_guide` 等字段 + `language_policy` + `style_policy` + 可选 `book_synopsis`/`book_synopsis_meta`（`preparation.py:208-218`；`book_understanding.py:88-130`） | 人工编辑直接覆盖；`ensure_understanding` 仅在 `book_synopsis_meta.version==3` 且 `inputs_sha256 == 当前指纹` 时复用梗概，否则重新生成（`book_understanding.py:92-130`） | 手工编辑 `book_synopsis` 不会更新 `book_synopsis_meta`，下一次 `ensure_understanding` 会按指纹判断是否重生成（`INFERRED` 行为：若原指纹不匹配则覆盖人工编辑的梗概；`VERIFIED` 代码无“人工编辑”标记） |
| 章摘要产物 | `preparation/digests/<content_hash([_DIGEST_VERSION=2, source_hash, policy_fingerprint])>.json`，其中 `policy_fingerprint = content_hash([task_fingerprint("chapter_digest"), inference_snapshot(llm, ("synopsis.chapter",))])`（`book_understanding.py:23-26, 162-200`） | 复用需章节 `meta` 中 `source_digest` 非空、`source_digest_complete is True`、`source_digest_version==2`、`source_digest_sha256` 等于源码文本 SHA-256、`source_digest_policy==fingerprint`；否则查 `preparation/digests/*` 产物；都没有才调用模型（186-200） | `source_digest` 存在章节 `meta`，修改正文源/策略/模型会使旧 digest 失效；缓存写 `{"digest": digest}`；Web `PUT /chapter-digests` 可人工覆盖 `source_digest` 但不更新 policy/complete/sha 字段——若源和 fingerprint 未变，人工值会在下次被当作“复用”保留（`VERIFIED` 代码路径） |
| 章节摘要（正式状态） | `chapters/*.json` 的 `meta.source_digest*` 字段（`source_digest, source_digest_complete, source_digest_policy, source_digest_version, source_digest_sha256`） | 由 `ensure_chapter_digests`/`_build_chapter_digests` 填充；后续 `_plan_batch` 直接读 `chapter.meta.get("source_digest","")` 作为 `BatchPlan.chapter_digest`（`translation.py:418-430`） | 不是单独 cache；随章节保存 |
| 整书梗概 | 存于 `analysis.json` 的 `book_synopsis` + `book_synopsis_meta.version==3, inputs_sha256`；指纹 `sha256(json({language_policy.task_fingerprint("book_synopsis"), chapters:[[idx,digest]], style, source_lang, target_lang, routing: inference_snapshot(llm,("synopsis.book",))}, sort_keys))`（`book_understanding.py:92-115`） | 仅当 `book_synopsis` 非空且 meta 版本/指纹匹配时复用；否则 `analyst.book_synopsis(digests, style)`，空结果记 `book_synopsis_failed` 不覆盖旧值并在下次重试（105-130） | 不含 `translation`/`review` 策略；含风格与路由 → 风格/模型变化会失效；无独立 artifact 文件 |

### 4.3 术语/Notes 缓存

| 产物 | 键 | 失效/复用 | 限制 |
| --- | --- | --- | --- |
| 历史对齐结果 | `glossary/history/requests/<hash(identity)>.json`（`schema_version:1, resolved`） | 同 §3.4；命中前严格校验，不合法抛错不重算；永不过期/不清理 | 仅单书；候选变化→新键；旧键积累；`UNKNOWN` 清理策略 |
| 历史对齐诊断 | `glossary/history/diagnostics/<same hash>.json` + 事件 | 每次有 deferred 时写入/覆盖；仅诊断，不参与复用 | 不阻塞主流程 |
| Notes 批摘要/每术语结果 | `glossary/notes/<digest>/done.json` 与 `<content_hash(term.source)>.json` | 同 §3.5；`done.json` 存在即整窗跳过；每术语结果有 `before` 绑定与 `published` | digest 身份包含 `source_sha256`、任务指纹、`glossary.note` 路由和窗口段对；窗口内容变→新键；未发布结果可重放，`not_adopted` 不发布；`done.json` 只在全部成功时写（`glossary_notes.py:130-136`） |

### 4.4 精度缓存（`three_draft_synthesis`）

- 键根：`precision/chapters/<chapter>/<start>-<count>/<fingerprint>/`；`fingerprint = identity(binding)`，binding 含 `version:3`、`source_sha256`、`plan: asdict(plan)`（`sources, terms（启用 notes 时已把批内出现术语的 note 冻结为 guidance 结果，其余清空）, context, style, book_synopsis, chapter_digest, annotation_contexts, next_source, allow_empty_translations` 等）、`policy: language_policy("translation").task_fingerprint("precision")`、`glossary_reading_source:"ja"`、`inference: inference_snapshot(llm, ("translation.body","polish.body"))`，以及可选 `incremental_note_view:1`、`protected_objects: object_guidance`（`pipeline/translate/precision.py:162-212`）。
- 产物：
  - `meta.json`（schema 2；fingerprint、source_sha256、policy、inference、冻结 plan 引用、`legacy_unrecorded_requests` 标记；`prepare_metadata` 289-311）。
  - `drafts/T1.json`、`T2`、`T3`：`{targets_ref, call_ref}`；`result.json`（`{targets_ref, draft_ref, call_ref, legacy_unrecorded_request}`）；`ready.json`/`synthesis.json` 为旧版兼容入口（`execute()` 先 `read("result")`，否则 `read("ready") or read("synthesis")`，`precision.py:227-242`）。
  - `publication.json`：状态 `ready`/`published`、segment_indices、target_hash、source_hashes、result_ref 等（`precision.py:324-344` 与 `63-83`）。
  - `calls/<stage>/<uuid>.json`：逐调用收据与 `record_hash`（`precision_records.py:53-151`）。
  - `precision/shared/objects/<sha256>.json` 内容寻址对象；`precision/shared/glossary/versions/<sha256>.json` 术语版本链（最多每 32 层一个 base）；`glossary/head.json` 唯一可变优化指针（`storage/precision_archive.py:1-14, 111-329`）。
- 复用顺序：`execute()` 读 `result` → 校验 `fingerprint/stage/payload_hash` → `prepare_publication` 校验 → 返回；若 `result` 缺失则先查每份 `drafts` 缓存，再查 `records.completed(stage)` 恢复“已收原文但未记账”的调用（`precision.py:227-270, 395-465`；`precision_records.py:153+`）；`read()` 校验失败抛 `PrecisionError`（不静默重算）。
- 失效：binding 任一字段变化 → 新 fingerprint 目录；同目录内旧 fingerprint 不删除。不跨书、不做句子级检索；`legacy` 产物无调用收据时标记 `legacy_unrecorded_requests`（F 级可审计性略低）。
- 发布恢复：`recover_publications` 在章节开始时对 `status=="ready"` 且源哈希匹配的 publication 重新核对当前章节 target/target_before_polish/source 后置 `published`（`precision.py:85-144`）。这属于“恢复对账”，不是 TM。

### 4.5 Review 缓存

- 复用前提：同一 Review 目录被 `ReviewRunStore.find_resumable` 选中（内容摘要 + config 快照 + 术语指纹完全一致；见 [REVIEW_PIPELINE.md](./REVIEW_PIPELINE.md) §2.2）；或 `ReviewCheckpoint` 在同一 Review 目录内恢复。
- 缓存层级：
  - `chunks/<chunk_id>.json`（`chunk_id = [r{round}-]ch{chapter}-base{base}-n{len}`）：命中则跳 reviewer 与 evidence loop；子块全命中时合并；可用 `review_chunk` 事件观察拆分（`pipeline/review/review_chunks.py:133-165, 471-521`）。
  - `initial/<id>-attemptN.json`（round 作用域）：`status=="finished"` 复用 issues/glossary_alerts；多段块旧失败且原因为 `truncated_response` 时触发拆分（`review_chunks.py:173-235`）。
  - `agents/<agent_id>.json`（round 作用域；`ReviewTraceStore`）：agent id 含 round/chapter/base/len 或 `arbiter-<conflict_id>`；`finished` 直接返回 `result`，`fallback` 直接返回原因，`running` 重放已存轮次；**仅当 `inference`（按 stage 的模型路由快照）不同才失效**（`steps/agents/review_actions.py:159-220`）。缓存不检查提示模板/配置文本，但同一 Review 目录只在 config 快照一致时才会被恢复（跨轮共享同一 config）；若手工改目录内 config/metadata 并恢复，`VERIFIED` 逻辑仍可能复用旧 trace（`INFERRED` 风险）。
  - `fixers/ch{ch}-text{idx}.json`（round 作用域）：仅 `status=="finished"`、round/ref/位置/before/before_hash/issue id 集合/after 非空/status provisional 全匹配才复用（`pipeline/review/review_rounds.py:315-339`）。
  - `autofix/fixers/ch{ch}-text{idx}.json`（Review 根，无 round 前缀）：仅比较 `object_references_sha256` 与 status 复用，见 [REVIEW_PIPELINE.md](./REVIEW_PIPELINE.md) §8.2/§8.5（`pipeline/autofix/autofix_verification.py:177-222`）。
  - `checkpoint.json`：轮状态与状态机恢复（非模型缓存）。
- 失效：新书内容/配置/术语/引导变化会让新 Review 不命中旧目录；旧目录保留。没有跨书/跨 Review 的共享结果缓存。Review 的 chunk/trace 均含源文或译文，属于私有数据（`review/run_store.py` 文档、`docs/development/pipeline.md`）。
- `ReviewRunStore.rebuild_snapshots_from_chunks`（`review/run_store.py:348-395`）用 chunk 缓存重建 initial/dismissed 快照；按块大小降序并跳过已被父块覆盖的子块，防重复计数。

### 4.6 精确缓存与工作区内容寻址修订

**工作区（`editing`）**：

- 不可变对象：`workspace-objects/v1/<sha256>.json`；`save_object(store, value)` 用 `digest(value) = sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")))` 命名；写入前若同键存在且不等则抛 `ArtifactCorrupt("Workspace object digest mismatch")`；`load_object(ref)` 校验 64 位十六进制格式与内容摘要一致（`editing/snapshot.py:17-39`）。
- `Book.freeze(store)`（92-107）把 `manifest`、每个 `Chapter`、`analysis`、`annotation_contexts`（`contexts`）、`policies`（所有 `language-policies/*.json`）、`review` 快照作为内容寻址对象保存，同时内联 `terms`（asdict 列表）、`checkpoints`（batch glossary extracted 事件摘录）与 `decisions`。`Book.thaw` 按引用恢复并校验摘要。
- 基线：`workspace-bases/v1/<ref>.json`，`ref = digest({"identity": {source_sha256, source_lang, target_lang}, **book.freeze(...)})`；首次创建工作区时生成（`editing/workspace.py:42-75`）；读取时校验 `identity` 与 `digest(snapshot)==record.baseline`（144-152）。
- 修订记录：`workspaces/v1/<workspace>/<revision>.json`（`Revision`）；修订 0 为基线引用；后续修订为 `operations`（编辑操作差量）、`restore`（指向旧修订）、`result`（`run` 后冻结的完整 Book 对象引用）、`discarded` 之一；`_append` 在 `state_lock` 下校验项目 identity 与 head 连续性（`editing/models.py:213-253`；`editing/workspace.py:86-97`）。`_view` 读取从最近 `result` 或基线出发重放稀疏操作（154-180）。
- 私有运行：`editing/execution.run(...)` 计算 `run_id = digest({workspace, parent, stage, chapter, until_chapter, autofix, config.model_dump})`；在 `workspace-runs/<run_id>/`（`WorkspaceStorage.workflow_store`）中 `_seed` 该 revision 的章节/术语/分析/上下文/策略/术语检查点事件，再用 `_private_runner` 跑真实流水线（`editing/execution.py:89-157`；`storage/workspace.py:46-53`）。同一请求+配置重试时复用该私有运行的检查点（“Reopen the same private checkpoints on retry”）；成功后 `save_run` 把更新后的 Book 冻结为新的 `Revision.result`。`workspace-attempts/<workspace>/<run_id>.json` 记录尝试以便中断后仍可报告用量（`execution.py:129-131, 160-199`）。
- 私有运行发布记录：`WorkspaceStorage.publish/recover` 把 `{before, after}` 镜像记录以 `checksum(record)` 命名写到 `workspace-publications/<sha256>.json`，`workspace-pending` 为提交日志；`recover(source_sha256)` 可幂等重放（`storage/workspace.py:26-36, 97-187`；`editing/publication.py`）。
- **是不是 TM？** 不是。它以完整书籍状态/修订为单位做内容寻址以共享未改动对象（`Book.branch/adopt` 仅复制索引并复用相同段对象；`editing/snapshot.py:141-166`），支持撤回/恢复/私有重跑；不能按源句搜索，也不跨项目共享（`Workspaces.__init__` 校验 `source_sha256`、`source_lang`、`target_lang`，`editing/workspace.py:37-44`）。

**SDK `Project`（独立 SQLite）**：

- 表 `results(name, digest, step, target)`，主键 `(name, digest, step)`；`digest` 是源/单元内容摘要，`step` 是步骤层序号（`project.py:38-68`）。`_save` 写入当前步骤结果时会**删除同一 `(name,digest)` 下更后步骤的结果**（因为上游源变了，下游必须重跑；有 warning 日志），同一 `(name,digest,step)` 覆盖旧值（382-407）。`redo(step, where=...)` 删除所选单元的该步骤及后续结果（351-380）。`_SELECT` 取 `step <= layer ORDER BY step DESC LIMIT 1` 的最近结果作为当前 target（61-68）。
- 这是“按步骤层保存的当前结果”，用于增量/分层翻译与断点重跑，不是跨书 TM；同一 `Project` 文件内仅保留每单元当前源摘要下的步骤结果，不保留历史版本（`VERIFIED`）。

**BabelDOC bridge session**：抽取结果含 `session_id` 并写入章节元数据 `babeldoc_session_id`，manifest 还有 `babeldoc_bridge_url`；PDF 导出 `pdf_writer` 通过 `fillback_from_store` 用该 session 回填版面（`formats/ingest/pdf_babeldoc.py:504-509, 596-610`；`formats/assemble/pdf_writer.py:94-97`）。这是与外部 bridge 的一次会话引用，不是翻译记忆；若 bridge 会话消失，回填失败（`UNKNOWN` 具体错误处理，本次未读 bridge 服务端）。

---

## 5. 可复用的上下文/模糊匹配：准确界定

- **存在的“模糊”**：
  1. 术语匹配的规范化与边界：`_match_text`（去 `〘…〙` ruby、NFKC、casefold）+ `source_matches_text`（拉丁/希腊/西里尔词边界，CJK 子串）（`glossary/store.py:87-159`）；`GlossaryOccurrenceMatcher` 合并重叠跨度计复发（189-244）。这是**词形层**的模糊，不是句子相似度。
  2. 历史对齐允许模型把“候选 target”对齐到最匹配的历史译文片段（要求返回的 target 实际出现在历史原文/译文中），但这是一个模型调用，不是向量检索（`glossary_extractor.py:222-283`）。
  3. 恢复/跳过按内容与配置**精确哈希**匹配（sha256 摘要），不是相似度匹配：`content_digest`/`config_snapshot`/`glossary_fingerprint`/`source_sha256`/`content_hash`。
- **不存在的“模糊”**：按原文相似度在各章/各书旧译文里找候选；句子嵌入；向量索引；模糊匹配已译句去重；跨项目翻译复用；用户级 TM 导入/导出（TMX 等）。这些在源码和依赖中均未发现（检索范围见 §1）；若用户从外部导入 TM，需自行拼接为 glossary/上下文或改写数据，流水线没有此入口（`VERIFIED` 无相关接口/格式）。
- **上下文复用**：前文 `recent_context`、下一段 `following`/`Lookahead`/BabelDOC `next_source`、章摘要、整书梗概、风格分析、术语注释与对象引用构成“请模型参考的上下文”，全部随输入注入 prompt（见 [KNOWLEDGE_CONTEXT.md](./KNOWLEDGE_CONTEXT.md)）；它们不是从 TM 中检索出来的。

---

## 6. 复用条件与限制一览（摘要）

| 复用对象 | 何时复用 | 变化即失效/失败 | 主要限制 / 风险 |
| --- | --- | --- | --- |
| 解析文档 | 源 SHA + `ingest_config` 匹配 | 源/解析配置/对象版本/MinerU 缓存缺失 | `ingest_config` 不含批预算/模型；PDF 后端切换要求重新导入（`input_preparation.py:29-39, 105-117`） |
| BabelDOC 抽取 | 源 SHA + `pages` 相同且不 `renew` | 源变化（前后校验）、pages 变 | bridge 会话依赖、私有源文本缓存；`UNKNOWN` bridge 兼容性 |
| 风格分析产物 | 内容键匹配 | 源、样本、digests、策略、模型 dumps 变 | 只看外层 dict，不校验结构；`analysis.json` 可人工编辑但不回写 artifact（`preparation.py:254-279, 302-313`） |
| 章摘要 | 章节 meta 的 sha/policy/version/complete 匹配，或 artifact 键命中 | 源文本/策略/摘要模型变 | 人工改 digest 后若指纹仍匹配会继续复用人工值（`book_understanding.py:186-200`） |
| 整书梗概 | `book_synopsis_meta` 版本 3 + inputs 指纹匹配 | 摘要、风格、语言、路由变 | 空输出不保存，下次重试；人工改梗概可能被重新生成覆盖（`book_understanding.py:105-130`） |
| 术语历史对齐 | 缓存键匹配且校验通过 | 源、策略、模型 dump、完整提示变；缓存损坏抛错 | 不校验“无候选变化但 prompt 不同”以外的语义；旧缓存不清理（`glossary_extractor.py:194-221`） |
| Notes | digest 匹配 `done.json`；未发布缓存按绑定重放 | 身份/窗口段对变；绑定变则 `_publish` 不写 | 仅在 `glossary_note_workers>0`；`not_adopted` 不发布（`glossary_notes.py`） |
| Precision | 绑定指纹相同的 `result`/`drafts`/收据/发布记录 | 任一绑定成分变 → 新目录；损坏抛错 | 无句子级检索；旧 binding 目录不清理；`legacy` 无收据（`precision.py`） |
| Review | 同一审校目录且在摘要/config/术语指纹匹配时恢复；内部 chunk/trace 各自校验 | 新审校不匹配旧目录；trace inference 变则 agent 重跑；fixer 校验更严 | 跨实例锁/缓存选择/`autofix` fixer 缓存风险见 `REVIEW_PIPELINE.md` §8 |
| Workspace 对象/修订 | 同项目、同身份，按内容摘要共享；私有运行按 `run_id` 重入 | 对象内容与摘要不符抛 `ArtifactCorrupt`；head 变则拒绝提交 | 仅项目内；不跨书；发布前需工作区审批/恢复；非 TM（`editing/snapshot.py`, `workspace.py`, `storage/workspace.py`） |
| Project 层结果 | 同一单元源摘要 + 步骤层的最新记录 | 源摘要变/重做步骤即删旧层结果 | 单 Project 文件；不是 TM；`project.py:61-68, 382-407` |

---

## 7. 设计含义、风险与未验证点

- **没有跨项目/跨书翻译复用**：每本书从源文重新翻译；同系列书的术语/风格/摘要不会自动继承，除非通过工作区/术语导入等人工方式带入（核心流水线无跨项目知识存储）。
- **缓存存在“身份漂移”风险**：多个缓存键直接使用 `config.llm.model_dump(mode="json")`（`preparation.py:262`；`glossary_extractor.py:200`）或手拼字段（precision binding，含硬编码 `"ja"`，`precision.py:192-201`；Review config 手拼，`review_workflow.py:62-94`）。序列化格式/schema 变化、provider 配置字段变化或硬编码读音规则变化都会使旧缓存全部不命中或错误命中（`VERIFIED` 代码事实；`INFERRED` 影响）。
- **“缓存即成功”假象**：术语抽取失败被记成空结果并提交检查点（`translation.py:388-402`），Notes 仅在全部成功时写 `done.json`（`glossary_notes.py:130-136`），而风格分析产物命中不校验结构（`preparation.py:267-269`）。缓存状态不等于质量状态（详见 [QUALITY_CONTROL.md](./QUALITY_CONTROL.md)）。
- **人工编辑与缓存**：`analysis.json`/`source_digest` 可被 Web 路由直接编辑（`packages/backend/wenyi_backend/routers/style.py:37-55`），但对应 artifact（`preparation/analysis/*`、`preparation/digests/*`）仍保留旧内容；后续若命中 artifact/条件，可能用旧产物覆盖人工结果，或反之人工结果被当作缓存值复用（`VERIFIED` 两个独立写入路径；具体交互 `INFERRED`）。
- **私有数据**：这些缓存/轨迹/工作区对象包含源文与译文；`docs/development/pipeline.md` 提醒“Full event streams, Review traces and precision archives may contain source and translated text; do not share them as sanitized diagnostics.” 不应把运行目录当可公开日志（`VERIFIED` 文档）。
- **未验证**：未运行任何恢复/缓存测试；未检查 `apps/desktop/backend` 与 Web 存储（Postgres/SQLite 适配器）是否实现相同的缓存键/清理策略（它们复用 `wenyi_core.storage` 接口，但本审计只读了 SqliteStorage 术语部分与 storage_pg 少数方法；标为 `UNKNOWN`）。未核实 `packages/core/tests` 之外是否存在外部评测/记忆脚本。

---

## 8. 证据表

| 证据（相对仓库根） | 符号 / 位置 | 证明内容 | 标记 |
| --- | --- | --- | --- |
| `packages/core/wenyi_core/pipeline/translate/translation.py:159-213` | `load_translation_inputs`, `update_translation_history` | 运行内历史构建/更新；只收非空 strip 译文 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/glossary_extractor.py:49-56, 150-176, 178-283, 285-378` | `TranslatedSegmentEvidence`, `_first_occurrences`, `_history_mappings`, `_align_with_first_occurrences`, `extract_and_store` | 首次出现查找、历史对齐缓存/诊断/校验、入库 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/translation.py:585-617`；`packages/core/wenyi_core/text/tokens.py:210+` | `recent_context`, `render_recent_translations` | 滚动前文来自正式已保存 target，token 预算 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/babeldoc_context.py:59-149` | `BabeldocContext` | BabelDOC 节/角色边界上下文与 `recent_targets` | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/lookahead.py:25-64` | `Lookahead` | 后文源文内存缓存 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/translation_batch.py:14-28, 96-117` | `BatchPlan`, `resume_batches` | 批次计划快照、完成/待译边界 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/glossary_notes.py:18-156` | `GlossaryNotes` | notes 缓存身份/键、发布 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/precision.py:63-144, 162-212, 227-369, 395-465` | `PrecisionBatchExecutor`, `_PrecisionRun` | 精度绑定/缓存/草稿/恢复/发布 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/precision_records.py:34-200+`；`packages/core/wenyi_core/storage/precision_archive.py:1-145, 202-329` | `PrecisionRecords`, `PrecisionArchive` | 收据、对象/术语版本、消息配方 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/prepare/input_preparation.py:29-69, 92-149` | `ingest_config`, `load_parsed_document`, `parse_document` | 解析缓存键与复用条件 | `VERIFIED` |
| `packages/core/wenyi_core/formats/ingest/pdf_babeldoc.py:392-471, 504-509, 596-610` | `read_pdf_babeldoc_once`, `_saved_extract`, `_session_identity` | BabelDOC 抽取缓存与 bridge session | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/prepare/preparation.py:242-316` | `_analyze_document`, `_rebuild_analysis` | 分析 artifact 键、重建指引 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/prepare/book_understanding.py:23-26, 67-246` | `BookUnderstandingService` | 章摘要/梗概缓存键与复用条件 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/review_chunks.py:133-235, 355-369, 471-521`；`packages/core/wenyi_core/review/run_store.py:329-395`；`packages/core/wenyi_core/steps/agents/review_actions.py:159-220` | chunk/initial/agent 缓存 | Review 缓存与重建 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/review_rounds.py:315-339`；`packages/core/wenyi_core/pipeline/autofix/autofix_verification.py:177-222` | fixer 轨迹缓存 | Review 与 Autofix 缓存条件差异 | `VERIFIED` |
| `packages/core/wenyi_core/editing/snapshot.py:17-166`；`packages/core/wenyi_core/editing/workspace.py:22-315`；`packages/core/wenyi_core/editing/execution.py:89-199` | `digest/save_object/load_object/Book`, `Workspaces`, `run` | 工作区内容寻址对象、基线、修订、私有运行 | `VERIFIED` |
| `packages/core/wenyi_core/storage/workspace.py:26-187` | `WorkspaceStorage._replace_terms/publish/recover/_finish` | 工作区运行存储、发布日志与恢复 | `VERIFIED` |
| `packages/core/wenyi_core/project.py:38-68, 351-407, 434-445` | `_SCHEMA`、`redo`、`_save`、`_recent` | SDK Project 分层结果非 TM | `VERIFIED` |
| `packages/core/wenyi_core/storage/file.py:237-242`；`packages/core/wenyi_core/storage/sqlite.py:1324-1330` | `all_terms` | 未打开连接时用只读快照 | `VERIFIED` |
| 检索范围：`packages/**/*.py`, `*.ts`, `*.tsx`, `*.rs`, `*.json`, `pyproject.toml` | `grep embedding|faiss|chromadb|...` 无实现/依赖 | 无向量库/相似度检索 | `VERIFIED`（限于该范围；`UNKNOWN` 外部环境） |

相关测试文件名（仅列出、**未运行**）：`packages/core/tests/test_glossary_history_cache.py`、`test_glossary_snapshot_checkpoint_race.py`、`test_precision_archive.py`、`test_precision_drafts.py`、`test_precision_pipeline.py`、`test_precision_records.py`、`test_translation_context.py`、`test_translation_batch.py`、`test_rolling_context.py`、`test_review_checkpoint.py`、`test_review_run_store.py`、`test_review_autofix.py`、`test_workspace_publication.py`、`test_editing.py`、`test_sqlite_segment_history.py`。
