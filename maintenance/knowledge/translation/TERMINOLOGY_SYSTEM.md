# 术语系统（Terminology System，C1）
> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

说明：除特别注明外，源码路径相对仓库根；正文使用 `packages/core/wenyi_core/` 前缀下的相对路径（如 `glossary/store.py:338`）。本文只描述当前实现；“缺失”表示源码/依赖检索中不存在相应机制，不代表上游或未来版本。

---

## 1. 职责与数据流总览

术语系统负责一件事：为“源词形 → 目标译名”提供**确定性、可复用、可人工修订**的映射，并在翻译、润色、标题翻译、精度三草稿、Review、Autofix 中以文本形式注入模型提示，同时用纯函数判断术语是否出现在某段文本中。它不是知识图谱，也不是多义词词典——关键设计是“**一个 source 只有一条已确认 target**；自动流程只追加、不覆盖；不同 target 只记录为待人工处理的 conflict”（`glossary/store.py:1-4`，`VERIFIED`）。

```text
翻译/标题/整章 → GlossaryExtractor.extract_and_store ──┐
GlossaryNotes（可选）→ TermNotes.propose → admit/_publish ├─→ GlossaryStore.upsert_term
Web/Desktop/CLI 人工编辑（add/update/delete/resolve）    ──┘        │
                                                                     ▼
                           glossary.db: glossary(source PK) + term_conflicts
         ┌──────────────────────────┬───────────────┬───────────────┬────────────────┐
         ▼                          ▼               ▼               ▼                ▼
 Translator/Polisher/        Reviewer(全表 +    BookEvidenceIndex  TitleTranslator  GlossaryNoteAgent
 Precision/TitleTranslator   _note_checks)      (canonical/术语    (_store_navigation_terms
 (全量/相关渲染 + 可选 notes)                    查询/出现次数)     回写 TOC 词条)
```

- **写入方（`VERIFIED`）**：翻译流水线的 `TranslationService.extract_batch_glossary` / `_finish_chapter`（`pipeline/translate/translation.py:462-488, 549-583`）；标题服务 `TitleTranslationService` 的 `_store_navigation_terms`（`pipeline/translate/title_translation.py:261-285`）；`GlossaryNotes.admit/_publish`（`pipeline/translate/glossary_notes.py:35-48, 144-156`）；人工 API/编辑（`packages/backend/wenyi_backend/routers/glossary.py`；`editing/operations.py:45-57` 的 workspace 视图不直接写库，经发布后才生效）。
- **只读方（`VERIFIED`）**：Review 引擎、复审、Fixer、证据索引、仲裁（见 §6）；没有任何 `glossary` 写调用出现在 `pipeline/review/`、`pipeline/autofix/`、`review/`。
- 术语库既是**运行时状态**（流水线读写），又是**提示上下文的稳定前缀**（按插入顺序 `rowid` 输出，避免已有术语位置漂移破坏 prompt prefix 缓存；`glossary/store.py:424-433`）。

---

## 2. 存储与模式

### 2.1 SQLite schema（本地/File 与 SqliteStorage 适配器共用，`VERIFIED`）

`glossary/store.py:50-80`：

```sql
CREATE TABLE IF NOT EXISTS glossary (
    source        TEXT PRIMARY KEY,
    target        TEXT NOT NULL,
    reading       TEXT,
    type          TEXT,
    gender        TEXT,
    aliases       TEXT,            -- JSON 字符串数组
    first_chapter INTEGER,
    note          TEXT,
    status        TEXT DEFAULT 'ok',
    updated_at    REAL
);

CREATE TABLE IF NOT EXISTS term_conflicts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    source          TEXT NOT NULL,
    existing_target TEXT,
    proposed_target TEXT,
    chapter         INTEGER,
    note            TEXT,
    resolved        INTEGER DEFAULT 0,
    created_at      REAL
);
```

字段语义（`models/glossary.py:14-66`；`glossary/store.py:50-80`，`VERIFIED`）：

| 字段 | 含义 | 备注 |
| --- | --- | --- |
| `source` | 源词形/短语，主键 | 精确保留大小写与空白（不自动 casefold）；`source` 也是唯一身份，同一 source 不能有第二条释义 |
| `target` | 已确认的目标译名 | 冲突时**保留旧值**，不覆盖；可为空串（新插入时由模型/用户提供） |
| `reading` | 读音（如日文假名读音） | 只有 `source_lang == "ja"` 时在提示中打印；抽取器只在 `self.src == "ja"` 时保留模型给出的 reading（`glossary_extractor.py:139`） |
| `type` | `term`（默认）/`person`/`appellation`/`honorific`/`speech`/`fixed_expression`/自定义 | `normalize_term_type` 只把空白折叠为默认 `term`，不拒绝自定义类别；`person/…/fixed_expression` 中 `SOURCE_ONLY_TYPES = {appellation, honorific, speech, fixed_expression}` 只按 `source` 匹配（`store.py:162-170`） |
| `gender` | 性别/称谓信息 | `normalize_gender` 把 `"unknown"` 变为空串 |
| `aliases` | 别名列表（JSON） | 合并时保留旧顺序、追加未见项（`merge_aliases`，`store.py:119-125`），防止提示前缀抖动 |
| `first_chapter` | 首次出现章节索引 | 新术语：`term.first_chapter if not None else chapter`；历史对齐命中时写首个历史出现章节（`glossary_extractor.py:373-376`） |
| `note` | 自由文本 + `[fact] {...}` 事实日志 + 旧版 `[guidance ...]` 行 | 解析/写入见 `glossary/notes.py`；抽取器可产生候选 note，但流水线的 `GlossaryNotes.admit` 会丢弃候选 note（`pipeline/translate/glossary_notes.py:35-48`） |
| `status` | `ok` / `conflict`（默认 `ok`） | `upsert_term` 遇目标不同时设为 `conflict`，`resolve_term` 恢复 `ok`；其他状态值未在核心代码中定义（`UNKNOWN`） |
| `updated_at` | Unix 时间戳（REAL） | 每次 upsert/resolve/显式 edit 更新；不保存历史 |

`term_conflicts` 记录每一次“已有 source 被提出不同 target”的候选；`resolved` 默认 0，`open_conflicts()` 取 `resolved=0 ORDER BY created_at`。当前 `_log_conflict` 只写 `source/existing_target/proposed_target/chapter/created_at`（`store.py:403-410`），`note` 列存在但此路径未写入（`VERIFIED`）。

### 2.2 连接、事务与所有权（`VERIFIED`）

- `GlossaryStore.__init__`：`sqlite3.connect(db_path)`、`row_factory=sqlite3.Row`、`PRAGMA busy_timeout=5000`、`PRAGMA journal_mode=WAL`、执行 schema、`commit()`、`_owns_connection=True`（`store.py:248-258`）。
- `GlossaryStore.from_connection(conn)`（260-266）：借用外部连接，`_owns_connection=False`；不提交、不关闭；调用方拥有事务。`storage/sqlite.py:1295-1296` 用 `GlossaryStore.from_connection(self._connection())` 复用 SqliteStorage 的连接，并在外层以 `state_lock()`/`_mutex` 包住操作（例如 `upsert_term` `sqlite.py:1320-1322`）。`initialize_schema` 只在调用方事务内建表、不提交（268-273）。
- `close()` 仅在自有连接时关闭（275-278）。`FileStorage.lock()` 在释放书锁前通过 `FileStorage.close()` 关闭惰性 `GlossaryStore` 连接（`storage/file.py:152-164`），满足“锁退出释放连接”的约束。
- 自有连接下 `upsert_term` 用 `BEGIN IMMEDIATE` 先取得写锁再读旧值，成功 `commit`、异常 `rollback`；借用连接时不自开事务、不提交（`store.py:344-401`）。`resolve_term`/`mark_conflicts_resolved` 自有连接时各自 `commit`（412-422, 495-499）；`delete_term` 在 FileStorage 中直接执行 SQL 并 commit（`storage/file.py:250-253`）。

### 2.3 写入规则 `upsert_term`（`store.py:338-401`，`VERIFIED`）

对于传入的 `GlossaryTerm` 与可选 `chapter`：

1. **新 source**：插入整行，`first_chapter = term.first_chapter if term.first_chapter is not None else chapter`，`status = term.status`（默认 `ok`），`aliases = merge_aliases([], term.aliases)`（保持给出顺序、去重），返回 `"inserted"`。
2. **已有 source 且 `existing.target == term.target`**：不视为冲突。更新：
   - `reading = COALESCE(NULLIF(?, ''), reading)` —— 空串不会擦除已有读音；
   - `gender` 同理；
   - `aliases = merge_aliases(existing.aliases, term.aliases)`；
   - `note = COALESCE(NULLIF(?, ''), note)` —— 空 note 不覆盖旧 note（所以 `GlossaryNotes.admit` 可用 `replace(term, note="")` 来只合并映射而不动已有笔记，`glossary_notes.py:36-48`）；
   - `updated_at = now`；`status` 不变；返回 `"unchanged"`（即使实际更新了字段，返回值仍是 `"unchanged"`）。
3. **已有 source 且 `existing.target != term.target`**：保留 `existing.target`；向 `term_conflicts` 追加一行；把 `glossary.status` 设为 `'conflict'` 并更新 `updated_at`；返回 `"conflict"`。不会因冲突更新 reading/gender/aliases/note。

> 设计含义：自动抽取、标题翻译、人工“新增”都不会悄悄改变已确认译名；人工“更新/解决”则需要显式的 `resolve_term`/`update_term`。

### 2.4 冲突解决路径与包装器（`VERIFIED`）

- `GlossaryStore.resolve_term(source, target)`（412-422）：`UPDATE glossary SET target=?, status='ok', updated_at=? WHERE source=?`；返回是否存在。**不**修改 `term_conflicts`。
- `GlossaryStore.mark_conflicts_resolved(source)`（495-499）：`UPDATE term_conflicts SET resolved=1 WHERE source=?`；关闭该 source 的**所有**未解决冲突（不区分 proposed_target）。
- 包装器 `glossary/resolver.py:resolve(store, source, target)`（11-18）：先 `resolve_term`，成功后再 `mark_conflicts_resolved`；这是 CLI `wenyi glossary resolve` 使用的路径（`packages/cli/wenyi_cli/commands/glossary.py:75-85`，`VERIFIED` 导入）。
- Web/Desktop 路由同样成对调用：`routers/glossary.py:183-185` 先 `storage.resolve_term(existing.source, target)`，再 `storage.mark_conflicts_resolved(existing.source)`，记录 `glossary_conflict_resolved` 事件。
- `Storage` 协议同时暴露 `resolve_term` 与 `mark_conflicts_resolved`（`storage/protocol.py:94-96`）；如果调用者只调 `resolve_term` 而忘记后者，`glossary.status` 会成为 `ok` 但旧冲突行仍 `resolved=0`（在 `open_conflicts()` 中继续出现）——这是接口层的已知组合风险（`VERIFIED` 代码事实；本次审计未发现仓库内遗漏成对调用的位置）。
- `GlossaryStore.update_term` 不由 store 提供；`SqliteStorage.update_term`/Web 的 Postgres `adapters.py:161-182` 实现“显式编辑”：原地 `UPDATE` 全部字段并设 `status='ok'`、`updated_at`，同时把以旧 source 为键的 `term_conflicts` 的 `source` 改为新 source 且 `resolved=1`；不改变 `rowid`，因此保持提示顺序与 `first_chapter`（`storage/sqlite.py:1352-1376`；`apps/api/wenyi_api/adapters.py:161-182`）。**FileStorage 没有同名方法**（`storage/file.py` 无 `update_term`；CLI 本地文件路径用 `upsert_term`/`resolve`了）；不同入口的编辑语义不完全一致（`VERIFIED` 差异，`INFERRED` 使用影响见 §8）。
- `delete_term` 只从 `glossary` 删除行，不清理 `term_conflicts`（`storage/file.py:250-253`；`storage/sqlite.py:1343-1350`；`apps/api/wenyi_api/storage_pg.py:151-158`）；被删术语的开放冲突仍留在表中（`VERIFIED`）。

### 2.5 只读快照与读取路径（`VERIFIED`）

- `GlossaryStore.load_terms_readonly(db_path)`（`store.py:280-330`）：在临时目录（`tempfile.TemporaryDirectory(prefix="wenyi-glossary-review-")`）中复制主库与存在的 `-wal` 文件：对每个文件取 `(dev, ino, size, mtime_ns)` 签名；复制前/后签名一致才接受，否则重试，最多 5 次；仍不稳定则抛 `RuntimeError("The glossary kept changing during snapshot capture; retry review later.")`。在临时库上让 SQLite 恢复 WAL 后 `SELECT * FROM glossary ORDER BY rowid`，不触碰正式数据库文件或其 WAL/SHM（也避免 `immutable=1` 忽略已提交 WAL 数据的问题）。
- 使用点：`FileStorage.all_terms()` 在术语连接尚未打开时调用该快照（`storage/file.py:237-242`）；`SqliteStorage.all_terms()` 在调用线程未建立连接时使用（`storage/sqlite.py:1324-1330`）。也就是说：**只读审校/CLI 检查可以先拿到含已提交 WAL 数据的稳定术语视图，而不打开写连接**；一旦本进程已打开 `GlossaryStore`（或 `_conn_local.conn` 存在），`all_terms` 走实时连接。`AGENTS.md` 的“本地独立 Review 使用术语库只读快照”即此机制。
- `all_terms()`：`SELECT * FROM glossary ORDER BY rowid`；不按类型/字母排序，理由见函数 docstring（424-433）。
- `get_term(source)` 精确主键查询（333-336）；`get_terms(sources)` 生成 `IN (?,...)` 的批量精确查询，空列表直接返回 `[]`（435-443）。
- `list_terms_page(q, term_type, offset, limit)`（445-461）：无搜索词时按 `source COLLATE BINARY` 分页 + `COUNT(*)`；有搜索词时流式读出（可选 `type` 过滤）并用 Python `search_term_page`（100-116）对 `source/target/reading/note/aliases` 做 `needle.strip().casefold() in value.casefold()` 子串匹配后分页。它**只影响显示**，不改变 `all_terms()` 的 rowid 顺序。
- `open_conflicts()` 按 `created_at` 升序返回未解决冲突 dict；`stats()` 返回 `{terms, open_conflicts}`（501-512）。

---

## 3. 抽取（Translation 流水线）

### 3.1 `GlossaryExtractor.extract`（`steps/agents/glossary_extractor.py:101-148`，`VERIFIED`）

- 系统提示 `glossary_extractor_system`；用户提示 `glossary_extractor_user`，传入 `glossary`（`render_glossary(existing, source_lang=self.src)`，不含 notes）、拼接后的 `source_text` 与 `target_text`。
- 调 `self._ask_json(system, user, operation="glossary.extract", key="terms", default=[])`（118）。如 [QUALITY_CONTROL.md](./QUALITY_CONTROL.md) 所述，这是 **loose JSON** 且默认 `[]` 会吸收 provider/解析错误。
- 逐项归一化（120-147）：
  - `source`/`target` 经 `_text`（字符串 strip；数字转字符串）后任一为空则跳过；
  - `dict_items` 丢弃非 dict 项；
  - `scope` 缺省视为 `"stable"`，仅接受 `"stable"`（`if d.get("scope", "stable") != "stable"` 跳过）；`SOURCE_ONLY_TYPES` 还要显式 `scope == "stable"`（因第一个条件已保证 `scope` 缺省或 stable，实际等价于拒绝非 stable）；
  - 英文源（`self.src.split("-")[0] == "en"`）且 source/alias 匹配 `_POSSESSIVE_KIN` 正则（`my/your/his/her/its/our/their [elder/older/…] brother/sister/…`）时跳过（避免把语境中的“我哥哥”当固定术语）；
  - `reading` 仅在 `src == "ja"` 时取；`aliases` 只接受 list；`gender`、`note` 归一化为字符串；
  - 返回 `GlossaryTerm(source, target, reading, type, gender, aliases, note, status="ok", first_chapter=None)` 列表。
- 未校验 target 是否出现在当前 target_text；未调用 store。

### 3.2 `extract_and_store`（`glossary_extractor.py:330-378`，`VERIFIED`）

参数：`store: Storage | GlossaryStore`、`source_text`、`target_text`、`chapter`、`history: Iterable[TranslatedSegmentEvidence] = ()`、`before: tuple[int,int] | None`、`source_corpus: str | None`、`admit: Callable[[GlossaryTerm, int|None], str] | None`。

1. `all_existing = store.all_terms()`。
2. 若提供 `source_corpus`：`existing = _recurring_existing_terms(all_existing, source_corpus)`（66-99）——只为“在全书源文中出现 ≥2 次”的已存术语注入抽取提示；实现用 `GlossaryOccurrenceMatcher`（规范化全源文后对每个术语的 `term_match_sources`（source-only 类型只有 source）做不重叠跨度合并计数）；按 `(source,type,tuple(aliases))` 缓存判断；缓存在 `source_corpus` 对象**身份**变化时清空（`if source_corpus is not self._recurrence_corpus`）。不传 `source_corpus` 时 `existing = all_existing`。低频术语仍在库中，只是不再反复消耗抽取提示。
3. `terms = self.extract(source_text, target_text, existing)`。
4. 若 `before is not None`：`occurrences = _first_occurrences(terms, store, history, before)`（150-176）：
   - 只处理库中**尚不存在**的候选 `term.source`（`store.get_term(source) is None`）；
   - `history` 按 `(chapter, segment)` 排序，只看 `< before` 的位置；
   - 对每个待定 source，遇到第一个 `source_matches_text(source, evidence.source)` 的段落即记录（按最早章节/段）；
   - 全部找到可提前结束；返回 `{source: TranslatedSegmentEvidence}`。
5. `_align_with_first_occurrences(terms, occurrences, store=store if isinstance(store, Storage) else None)`（285-328）：
   - 对每个有首次出现的术语构造候选 `{source, proposed_target, first_occurrence:{chapter,segment,source,target}}`；
   - 调 `_history_mappings(candidates, store)`；返回 `resolved: dict[source, target]`；
   - 对每个 term：无 occurrence 保留原 `target`；有 occurrence 且 resolved 有 target → `replace(term, target=历史译名)`，计 `history_aligned`；无 resolved → **丢掉该术语**（`unresolved += 1`），不写库（避免把后续轮次才明确的译名锁进术语库污染后文）。
6. 写库循环：`t.first_chapter = occurrences[t.source].chapter if occurrences 有该 source 的 evidence else chapter`；`admit(t, chapter)` 若提供，否则 `store.upsert_term(t, chapter=chapter)`；把返回状态计数到 `summary`。
7. 返回 summary：`inserted`、`conflict`、`unchanged`、`history_matched`（`len(occurrences)`）、`history_aligned`、`history_unresolved`。注意 `history_unresolved` 不包含被丢弃的术语数以外的信息；`history_matched` 是找到首次出现的数量（即使最后 unresolved）。

### 3.3 历史首次出现对齐 `_history_mappings`（`glossary_extractor.py:178-283`，`VERIFIED`）

- 这是术语抽取的第二个模型请求：提示 `glossary_history_system`/`glossary_history_user`（候选 JSON 包含 proposed target 与 first_occurrence），`operation="glossary.align_history"`。
- 缓存（仅当 `store` 是 `Storage`，即流水线路径）：
  - `identity = {version: _HISTORY_VERSION(1), source_sha256: store.load_manifest().get("source_sha256"), policy: self.language_policy.fingerprint, routing: self.config.llm.model_dump(mode="json"), prompts: [system, user]}`
  - 键 `glossary/history/requests/{content_hash(identity)}.json`；
  - 命中后校验：`schema_version == 1`、`resolved` 为 dict、每个 `source` 必须在当前候选的 `historical_targets` 中、每个 target 是非空且已 strip 的字符串且 `source_matches_text(target, historical_targets[source])`。任一不满足 → `ValueError("Invalid glossary history alignment cache")`（不会悄悄重算）。返回缓存 dict。
- 未命中：直接 `client.complete(..., json_mode=True)`（错误向上抛）；严格 `parse_json_result`；`JsonParseError` → `ValueError("Invalid glossary history alignment JSON response")`；`safe_for_complete_payload` 不为真 → `ValueError("Unsafe glossary history alignment JSON repair")`。响应为 `{"terms":[...]}` 或裸值；逐项要求 `source` 在候选集合中、`target` 非空且 `source_matches_text(target, historical_targets[source])`；同一 source 出现不同 target → 加入 ambiguous 并从未解决 dict 中删除；否则记录。
- 若 `store` 可用：对未 resolved 的候选写诊断 `glossary/history/diagnostics/{hash}.json`（`schema_version/request_key/operation/reason="unresolved"/candidate_count/aligned_count/deferred_count/deferred_indices`），记录 `glossary_history_alignment_deferred` 事件并 `_LOGGER.warning`；随后把 `{"schema_version": 1, "resolved": resolved}` 写入请求缓存（即使有 deferred 也缓存，后续相同请求不再付费重试）。这既是缓存，也是历史对齐的审计入口。

### 3.4 流水线中的调用点（`VERIFIED`）

- **每批翻译后**：`TranslationService.extract_batch_glossary`（`pipeline/translate/translation.py:549-583`）用当前批的 `source/target` 拼接文本调 `_runtime.extractor.extract_and_store(glossary, src, tgt, chapter, history=translation_history.values(), before=(chapter, start_index), source_corpus=source_corpus, admit=admission.admit if admission else None)`，随后记录 `batch_glossary_extracted` 事件。在 `_translate_batch`（367-402）中发生在 `save_chapter` 成功后，随后 `update_translation_history` 把本批加入内存历史，并把 `store.batch_glossary_key(start, count)` 加入 `run.extracted`。
- **恢复批次**：`_resume_batch`（327-365）中若 batch key 已在 `store.completed_batch_glossary_keys(ci)`（从 `events.jsonl` 的 `batch_glossary_extracted` 事件派生）或 BabelDOC 角色边界重分导致旧范围覆盖新 batch（`_glossary_checkpoint_covers`，226-241），跳过抽取并记录 `glossary_extraction={"skipped":1}`；否则补跑抽取并加入 `run.extracted`。
- **章末兜底**：`_finish_chapter`（462-488）用整章拼接文本调 `extract_and_store(..., history=run.history.values(), before=(ci, len(run.segments)), source_corpus=..., admit=...)`，记录 `chapter_glossary_extracted`，再 `save_chapter_with_status(run.chapter, STATUS_DONE)`。注释说明地址、称呼和固定表达往往只有整章可见后才明确；最终 Review 读整书稳定后的术语库。
- **抽取检查点其实来自事件日志**（`storage/run_store.py:794-809` 按审计定位；`translation.py:303` 读取）；若日志缺失/被截断，恢复会重新抽取。
- **`TermExtractor`/`terms` 步骤**（`steps/terms.py:82-149`）：SDK 的 `TermExtractor.extract(units, known=..., history=...)` 只用模型抽取 + 可选历史对齐，**不写任何 store**；`extract_and_store` 委托给 `GlossaryExtractor.extract_and_store`。`extract` 在有 `history` 时另算第一批首次出现并调 `agent._align_with_first_occurrences(new, first)`；若对齐抛 `ValueError`（解析/缓存等错误），捕获后 `_LOGGER.warning` 并改为返回“没有历史首次出现”的新术语（丢掉有 first 的），不让整个 SDK 步骤失败。`Glossary`（SDK 内存类，31-80）按 source 保序，`add` 不覆盖已有、`set` 覆盖但保持位置，`remove` 可删除，`matching` 用 `GlossaryStore.terms_in`。`Project.glossary` 是存储在 Project SQLite 中的同接口类（`project.py:500-523`）。

### 3.5 标题/TOC 术语（`VERIFIED`）

`_store_navigation_terms(plan, glossary)`（`pipeline/translate/title_translation.py:261-285`）：

- 仅当 `plan.entries` 非空且 `uses_epub_template(manifest.fmt, manifest.meta)` 为真时执行；非 EPUB 标题不进入术语库。
- 读取当前 `glossary.all_terms()` 建 `{source: target}` 快照和 `open_conflicts()` 的 `(source, existing_target, proposed_target)` 集合。
- 遍历 `plan.entries`（TOC 词条）：`source = _flat(entry["title"])`，`translated = entry["title_translated"]` 非空才处理；`target = translated.strip()`；若快照中 source 已有相同 target，或该三元组已在开放冲突集合中，跳过；否则 `glossary.upsert_term(GlossaryTerm(source=source, target=target))`。若返回 `"conflict"`，把三元组加入本地集合避免重复尝试；否则更新本地 `targets[source]`。
- 调用时机：`TitleTranslationService.run` 在标题全部提交后（或无需翻译时）调用；注释说明“先提交标题，随后术语写入即使中断也可无模型调用地恢复”（`title_translation.py:312-317, 365-366`）。因为标题翻译用 `complete_json`/`parse_json_loose`（`steps/agents/title_translator.py:21-39`），Term 的 source 是标题文本而非词条，所以会把整条标题/书名/主题作为 glossary 条目（可能较长；没有专门长度上限）。
- EPUB 书名/主题（`epub_subjects`）不在 `_store_navigation_terms` 中（只遍历 `plan.entries`）；它们保存在 `manifest.meta.book_title_translated`/`epub_subjects_translated`，不属于术语库（`title_translation.py:191-242`，`VERIFIED` 代码范围）。

### 3.6 术语笔记通道（可选，`glossary_note_workers > 0`）

**数据格式**（`glossary/notes.py`，`VERIFIED`）：

- `Fact`（Pydantic，`extra="forbid", strict=True`）：`text` 1..320 字符单行（`StringConstraints(strip_whitespace, min_length=1, max_length=320)` 且 `splitlines` 检查）；`refs` 1..4 个匹配 `^c\d+:s\d+:\d+-\d+$` 的引用且不重复；`when` 0..4 个 1..96 字符触发词；`corrects` 16 位小写十六进制 + `reason`（1..320）必须同时给或同时不给；`extra="forbid"`（`notes.py:20-47`）。
- `Fact.line()` = `"[fact] " + model_dump_json(exclude_defaults=True)`。
- `NoteJournal(note)`（53-95）逐行解析：
  - `[fact] {...}` 合法 Fact：若带 `corrects`，把被纠正的旧 fact id 从 `active` 移除（旧行仍在 `history`）；带 `reason` 的加入 `rationale`；该 fact 加入 `active` 与 `history`；id 为行字符串 SHA-256 前 16 位（63）。
  - 旧版 `[guidance cX:sY:a-b] text` / `[rationale ...]`：解析为 legacy fact（最后一条 guidance 生效；`rationale` 仅入 `rationale`/`history`）；`[guidance ...]` 之前的行作为 editor 文本？实现中非 fact 非 legacy 行走 `editor`。
  - 其他自由文本行走 `editor`（人工备注）。
  - `conclusions(source)`（97-104）：返回 `active` 中 `when` 为空或任一 `when` 经 `source_matches_text` 命中 `source` 的 fact 显示文本，按插入顺序。
  - `guidance(note, source)`（123-125）：`editor` 行 + 匹配的 `conclusions(source)` 用换行拼接。
  - `page(section, offset)`（106-120）：`section ∈ {guidance, history, rationale, editor}`；除 `editor` 外均为逆序（最新在前）行以 `\n` 连接后按 `PAGE=800` 字符分页，返回 `{section, text, length}`；非法 section/offset 抛 `ValueError`。`guidance` 页使用 `key + " " + fact.line()` 格式。
  - `note_page(note, section, offset)` 是薄包装（128-129）。

**生成/维护**（`pipeline/translate/glossary_notes.py`；`steps/agents/glossary_note.py`，`VERIFIED`）：

- `GlossaryNotes(step: TermNotes, store, history)` 构造时计算 `identity = [3, step.fingerprint, inference_snapshot(step.config.llm, ("glossary.note",)), manifest.source_sha256]`（28-33）；`step.fingerprint = language_policy.task_fingerprint("glossary_note_system")`（`steps/terms.py:176-179`）。
- `maintain(chapter, start, segments, exclude=None)`（50-136）：
  - `NoteWindow(chapter, start, pairs=((source,target or ""),...), history)`（`NoteWindow.read/reread` 见 `glossary_note.py:54-93`，只允许读取窗口或已译历史内的 ref，offset/切片 ≤ `PAGE=800`）；
  - `scope = "batch"`（正常）或 `"fallback"`（`exclude` 非空，章末补充）；`digest = content_hash([identity, scope, chapter, start, window.pairs])`；`root = glossary/notes/<digest>`；若 `done.json` 存在直接返回 `set(terms)`（该批已覆盖的术语集合）；
  - `terms = store.all_terms()`；`relevant = GlossaryStore.terms_in(terms, 窗口源文)`；
  - 对每个 relevant 且不在 `exclude` 的术语：用 `trusted_match_sources(term, terms)` 计算可信别名（见 §4）找命中索引；`covered.add(term.source)`；缓存文件 `<root>/<content_hash(term.source)>.json`（含 `before` 绑定哈希、`lines`、`outcome`、`rejections`、`published`）；已有缓存且 `published=False` 且 outcome != `not_adopted` 时尝试 `_publish` 重放；否则加入 `jobs`；
  - 对 jobs 以 `min(len(jobs), glossary_note_workers)` 线程池并发 `step.propose(term, window, hits)`（`client.interrupt_scope()` 包裹）；主线程按提交顺序消费 futures；每个成功结果写缓存（`published=False`），记录失败/拒绝；若 `outcome != "not_adopted"` 调 `_publish`；被拒绝事件 `glossary_note_not_adopted`；任何异常先存已成功项，再抛第一个错误（`done.json` 不写，续跑重试缺失项）；`finally` 取消未完成 futures；
  - 全部完成后写 `<root>/done.json = {"terms": sorted(covered)}` 并返回 covered。
  - `GlossaryNotes.admit`/`_publish` 见 §2/QUALITY：`admit` 遇“已有冲突且同三元组仍开放”返回 `"conflict"`，否则 `upsert_term(replace(term, note=""))`；`_publish` 在 `store.state_lock()` 下校验 `before` 绑定并只追加当前 note 中尚不存在的行，然后 `upsert_term(replace(current, note=note))`；最后写缓存 `published=True`。注意 `upsert_term` 的 `note` 更新用 `COALESCE(NULLIF(...))`，非空新 note 会覆盖同 target 的 note，但因为传入的是 `current` 的完整 note + 新行，所以等价于追加（在绑定检查之后）。
- `TermNotes.update(term, units)`（SDK，`steps/terms.py:159-170`）：仅在源文命中 term.source 时调用 `propose` 并把新行拼到 `term.note` 返回新 term（不写库）。
- `GlossaryNoteAgent.update`（`steps/agents/glossary_note.py:97-283`）已在 [QUALITY_CONTROL.md](./QUALITY_CONTROL.md) §2.5 说明：`NoteWindow` 包成 `NoteEvidence`（`steps/agents/note_tools.py`：`NOTE_TOOLS` 的 `read_note` 读 `NoteJournal.page`，`read_reference` 读旧引用段并加入 `cited`（不加入 fresh），`read_context` 读窗口段并加入 `cited`+`fresh`；初始 `preview = window.read(hits[0], 0)` 作为唯一初始 fresh ref）。模型每次响应要么 `{"updates":[…]}`（≤2 条）要么 `{"reads":[…]}`（1..2 条，最多 2 轮，且要求 `repair_available` 未被用掉，但读取不消耗它）；读结果追加到对话；只有无效响应才消耗一次 repair 机会（追加修复提示后再给一次机会），仍无效则 `NoteResult(rejections={"response": reason})`；参数/引用/触发词不符合即拒绝并可由一次 repair 重问；最终返回 `Fact.line()` 列表。

---

## 4. 匹配规则（纯函数）

全部位于 `glossary/store.py`（`VERIFIED`）：

- **规范化 `_match_text(text)`**（87-94）：若含 `〘` 则先用 `_RUBY_MARK_RE = r"〘[^〙]*〙"` 删除读音标记（`Segment.source` 中的注音），再 `unicodedata.normalize("NFKC", text).casefold()`。这会影响匹配与显示查找，但**不改存储的 `source`/`target`/`reading`**。
- **源词匹配 `source_matches_text(source, text)`**（147-159）：先 `_match_text(source).strip()`，空则 False；再把 text 规范化。若 `_source_pattern(key)`（128-144）返回正则则按其搜索，否则做子串包含：
  - `key.isascii()` → `(?<![a-z0-9_]){escaped}(?![a-z0-9_])`（ASCII 词边界：避免 `Ann` 匹配 `Anna`，但 `e` 后接重音/非 ASCII 字母不会被挡住）；
  - 否则若 key 的所有字母都属于 `LATIN/GREEK/CYRILLIC` 脚本 → 在首字符为字母数字时加 `(?<!\w)`、末字符为字母数字时加 `(?!\w)`；否则（CJK、假名、韩文等连续文字）返回 `None` → 子串匹配（不做词边界，因为无空格分词）。
  - 因此：拉丁/希腊/西里尔按词边界（大小写/全半角经 casefold/NFKC 归一）；CJK 等按子串；ruby 标记先删除。
- **可用匹配形 `term_match_sources(term)`**（162-170）：`term.type ∈ SOURCE_ONLY_TYPES`（`appellation`, `honorific`, `speech`, `fixed_expression`）→ 仅 `[term.source]`（别名不参与，理由：称呼类译名依赖语境，裸名别名不应注入普通称呼）；其他类型 → `[term.source, *term.aliases]`。注意它不检查 `term.status`。
- **可信别名 `trusted_match_sources(term, all_terms)`**（173-186，术语笔记用）：对 `dict.fromkeys(term_match_sources(term))` 中的每个 key：保留 `term.source`；别名 key 只在 `term.status == "ok"` 且该别名（规范化后）**未被其他 source 不同的术语**作为 source/alias 占用时保留。即冲突术语（`status=="conflict"`）的别名不被信任；有别名撞车的别名不被用于笔记命中。
- **`terms_in(terms, text)`**（463-476）：先把 `text` 规范化一次，再遍历 terms，若 `any(source_matches_text(k, normalized_text) for k in term_match_sources(term))` 则保留，保持 terms 输入顺序。注意它把已规范化的文本再次传给 `source_matches_text`（会再 NFKC/casefold，幂等）且不检查 `status`。按对象身份去重？不，保留重复项。
- **出现次数与复发匹配 `GlossaryOccurrenceMatcher`**（219-244；静态 `GlossaryStore.recurring_terms` 478-493）：
  - `GlossaryOccurrenceMatcher(text).normalized_text = _match_text(text)` 仅规范化一次；
  - `recurring_terms(terms, min_occurrences=2)`：对每个 term 取 `term_match_sources` 的 keys（规范化去重），收集每个 key 的 `_source_occurrence_spans`（`_source_pattern` 时正则 `finditer`，否则 `str.find` 非重叠），合并重叠/相邻跨度（`_merged_occurrence_count`：`start >= active_end` 计新出现，否则延长 active_end）后 `>= min_occurrences` 则保留；`min_occurrences <= 1` 时直接 `terms_in`。用于 `_recurring_existing_terms` 的抽取提示缩减。
  - `GlossaryStore.terms_in` 不统计复发；用于批内术语笔记、fixer 相关术语、review note checks 等“是否出现”判断。
- **Review 中的 canonical/冲突键**（`review/evidence.py:86-145`）：
  - 构造 `_exact_source_lookup[term.source]`、`_source_lookup[normalize_value(source)]`、`_alias_lookup[normalize_value(alias)]`（`normalize_value = NFKC + casefold + strip`，`review/models.py:59-61`）；
  - `canonical_term(query)`：先 strip 精确命中 source；否则 NFKC/casefold 查 source 规范化集合（多个不同 source → `(None, sorted(sources))` 歧义）；再查别名集合；无 → `(None, [])`。Review 的 `normalize_review_issues` 只有在唯一 canonical 时建立 `consistency.key`（`review/conflicts.py:30-59`），歧义则不自动归并冲突；
  - `BookEvidenceIndex._occurrences` 对 canonical term 用 `term_match_sources(term)` 做全书扫描（与 `terms_in` 不同，它用 `normalize_value` 而非 `_match_text` 的 ruby 剥离？实际上 `segment.source` 原始文本未去 ruby；`source_matches_text` 内部会 `_match_text` 去 ruby，所以仍一致），结果按 `term:<source>` 或 `literal:<normalized>` 缓存（`evidence.py:147-171`）。
- **大小写折叠的范围**：匹配/搜索/`normalize_value`/`search_term_page` 使用 `NFKC + casefold`（或 `casefold`）；存储主键 `source`、`get_term`、`upsert_term` 比较、别名去重 `merge_aliases`、`get_terms` 的 `IN` 查询是**精确字符串（区分大小写）**。因此库中可同时存在 `Alice` 与 `alice` 两条（`UNKNOWN` 是否应禁止；代码未禁止），匹配时都能命中；`canonical_term` 规范化后可能把它们判为歧义（`VERIFIED` 代码逻辑）。

---

## 5. 渲染与注入（Prompt 层的术语消费）

### 5.1 `render_glossary`（`glossary/rendering.py:14-37`，`VERIFIED`）

- 空列表 → 字符串 `"(none)"`。
- 每个 term 一行：`- {source} → {target}({type}[, gender][, Pronunciation: reading])[ [Aliases:  a, b]]`：
  - `gender` 非空才加入括号内的逗号列表；
  - **仅当 `source_lang == "ja"` 且 `reading` 非空**才追加 `Pronunciation: ...`；
  - `type` 总在括号内（即使为默认 `term`）；
  - 别名存在时追加 `[Aliases:  ...]`（注意模板里是两个空格，`VERIFIED` 字符串字面量）。
- `terms` 的顺序就是调用方给的顺序（通常是 `all_terms()` 的 rowid 顺序或既有顺序的过滤子集）；不排序、不分组。
- 若 `note_source is not None`，再追加 `render_term_notes(terms, note_source, genre=genre)`。

### 5.2 `render_term_notes`（40-66，`VERIFIED`）

- `relevant = {id(term) for term in GlossaryStore.terms_in(terms, note_source)}`（按对象身份，避免自定义 dataclass eq 问题）。
- 预算 `note_budget = 4096`（字符数）；按 `terms` 顺序，对命中的术语取 `current = guidance(t.note, note_source)`（编辑器行 + 匹配 `when` 的 active 事实）；若为空跳过；否则 `json.dumps({"term": t.source, "note": current}, ensure_ascii=False)`，若该行长度 `<=` 剩余预算则加入并扣减，否则标记 `omitted=True`（**整条不加入**，不截断）。
- 无笔记返回 `""`；否则首行是 `compose(read_text("shared/glossary_notes.txt"), genre=genre)` 去尾换行，随后每行一个 JSON；若有省略追加 `[Some relevant notes omitted in full to respect the evidence budget.]`。
- 它按 `id` 依赖 `terms` 中实际对象；`BookEvidenceIndex` 等会传入新列表对象但保留原 term 对象（`terms` tuple 内对象），需调用方保证。

### 5.3 各消费方（`VERIFIED`，除特别注明）

| 消费方 | 传入术语 | 渲染/使用方式 | 备注 / 证据 |
| --- | --- | --- | --- |
| `Translator`（正文翻译） | 批次计划 `BatchPlan.terms`（`_plan_batch` 在 `terms_changed` 时刷新为 `glossary.all_terms()`） | `render_glossary(terms, source_lang=self.src, genre=...)` 注入 `translator_user` 的 `[Glossary]`；当 `use_glossary_notes` 时另调 `render_term_notes(terms, "\n".join(sources))` 放入 `glossary_notes` 槽（按模板顺序在 digest 之后） | `steps/agents/translator.py:90-138`；`pipeline/translate/translation.py:404-430`；`pipeline/translate/translation_batch.py:14-28` |
| 批内 `read_note` 工具 | 批内命中的术语及其 note | `batch_note_tools(terms, source)` 只绑定在源文中命中且 `note` 非空的术语，允许 `read_note(term, section, offset)` → `note_page`；`tools` 非空时提示加 `glossary_note_lookup` 段，返回 `{"read_note": ...}` 后继续对话 | `steps/agents/note_tools.py:45-56`；`steps/agents/translator.py:139-169` |
| `Polisher` | `plan.terms`（完整当批术语） | `render_glossary(..., note_source="\n".join(sources) if use_glossary_notes else None)` 于 `polisher_user`；`polish_continue` 路径不重渲染 glossary（续用翻译对话） | `steps/agents/polisher.py:17-48`；`steps/polisher.py:82-90` |
| `PrecisionTranslator` | `plan.terms`；启用笔记时只对批内出现术语的 `note` 预冻结为 `guidance(t.note, source)`，其余清空 | 打包进 `PrecisionInputs` → `_packet`/`precision_*` 提示；三草稿绑定包含冻结结果（`incremental_note_view=1`） | `pipeline/translate/precision.py:162-173, 200-201`；`steps/agents/precision.py:51-98` |
| `TitleTranslator` | 标题服务 `terms = glossary.all_terms()` 一次取快照 | 只渲染 `render_glossary(term_list(glossary), source_lang=agent.src)` 于 `title_translator_user`；每批 `translate_titles` 复用同一 `terms`（标题翻译过程中新写术语不进入本批提示） | `pipeline/translate/title_translation.py:322-329`；`steps/translator.py` 的 `translate_titles`；`steps/agents/title_translator.py:21-39` |
| `Reviewer`（初始扫描） | 每章传入同一个 `all_terms` 列表（`ReviewRoundService` 传入 `review_chapter` 的 `terms`） | `reviewer_user` 用 `render_glossary(terms, source_lang=self.src, genre=...)`（完整术语表，含 `status=="conflict"` 的项照常打印 established target）；另有 `_note_checks` 仅对块内出现且有 note 的术语，经 `terms_in` 过滤、按段落匹配 `when`，预算 4096 字符，告警绑定 `note_id` | `steps/agents/reviewer.py:40-119`；`pipeline/review/review_rounds.py:82-92` |
| `ReviewFixer` | 仅**局部相关术语**：`GlossaryStore.terms_in(all_terms, context_source or segment.source)`（上下文 4 段 + 当前段） | `render_glossary(list(relevant), source_lang=self.src, note_source=source if use_glossary_notes else None, genre=...)`；空返回 `"(none)"` | `pipeline/review/review_rounds.py:294-314`；`steps/agents/review_fixer.py:115-127, 255-260` |
| `AutofixVerification` | 同 Fixer：上下文 4+4 命中术语（inputs 为当前工作文本的源文） | 传给 `Reviser(operation="autofix.fix")` 的 `relevant_glossary`；对象引用摘要用于轨迹缓存 | `pipeline/autofix/autofix_verification.py:156-179, 237-253` |
| `BookEvidenceIndex` 工具 | 构造时的完整 `terms` | `glossary_term`/`term_occurrences` 按 canonical 解析后返回 `_term_evidence`：source/target 各裁 256，`reading` 仅 `source_lang=="ja"`，type/gender 各裁 64，aliases 前 16 个各 256，`first_chapter`，`note` = `journal.editor` + `journal.page("guidance",0).text` 裁到 2000（只含 active 事实，不含 superseded 历史）；`glossary_term` 可按 section/offset 取 `note_page` | `review/evidence.py:244-287`；`review_workflow.py:291-298`（source_lang 来自 config） |
| `ReviewConflictArbiter` | 无直接 glossary 参数；通过同一个 `ReviewActionLoop`/`BookEvidenceIndex` 工具可查术语；冲突文本来自 issues 的 `consistency` | 提示 `review_arbiter_user` 仅含压缩后的冲突 JSON（提案样本、issue 元数据、段落 source/target 片段），不直接塞完整术语表；推荐值必须在原提案内 | `steps/agents/review_arbiter.py:126-154, 156-199` |
| `GlossaryNoteAgent` | 单术语 `term`（源/目标/类型/活动事实/历史计数/editor 标记）+ 窗口与命中 | 提示 `glossary_note_system` + JSON packet；可 `read_note` 读该术语 journal 分页、`read_reference` 重读既有引用段、`read_context` 读窗口段；工具返回 `PAGE=800` 字符分页 | `steps/agents/glossary_note.py:97-160`；`glossary/notes.py:106-129`；`steps/agents/note_tools.py:18-56` |
| `Review` 跳过/恢复指纹 | 完整有序 `all_terms` | `_review_glossary_fingerprint` 对 `[asdict(t) for t in terms]`（含 note、status、reading、aliases、first_chapter 等全部字段、保持顺序）做 SHA-256；`_open_session` 在任何 Review/ReviewAutofix 之前用 `session_terms` 取得快照 | `pipeline/review/review_workflow.py:58-60, 96-102`；`pipeline/orchestrator.py:161` |

**Review/Autofix 不写术语库**：以上只读消费之外，Review 的 `BookEvidenceIndex`、`ReviewConflictArbiter`、`ReviewFixer`、`AutofixVerification` 均无写调用（`VERIFIED` 搜索 `pipeline/review`、`pipeline/autofix`、`review/` 无 `upsert_term/resolve_term/delete_term/update_term`；`glossary/notes.py` 仅被读）。Autofix 的候选验证和 fixer 只读 `all_terms` 与 `terms_in`。

---

## 6. 现状 vs 缺失：逐项判定

| 能力 | 现状 | 证据 / 标记 |
| --- | --- | --- |
| 术语表基本 CRUD + 冲突记录 | **存在** | `glossary/store.py`；`storage/protocol.py:86-98` |
| 多义词 / 一词多义项（sense） | **不存在**：`source` 是主键，只有一条 `target`；无法为不同语境/含义保存多条已确认译名（不同提议只会成为 `term_conflicts` 的行，冲突解决后只保留一个 target） | `store.py:51-62, 338-401`；`UNKNOWN` 是否为未来计划 |
| 词性、领域、语境标签 | **不存在**专用字段：`type` 是称呼/人物/术语等类别，不是词性；无语境/领域列；`term_conflicts` 只有 proposer chapter 与 proposed_target | `store.py:51-80`；`models/glossary.py` |
| 版本历史 / 审计（每次改动的旧值） | **部分/有限**：`glossary` 只有 `updated_at`；无 term history 表；`term_conflicts` 保留冲突提案与 `created_at`/`resolved`；术语笔记内部以 `[fact]` 追加式日志保存新增/纠正及 `corrects` 链；`PrecisionArchive` 保存供重放的术语版本（SHA-256 版本对象/头指针 `precision/shared/glossary/head.json`，独立于正式术语表），以及 `editing` 工作区基线/修订里冻结的术语快照 | `store.py:50-80, 338-422`；`glossary/notes.py:64-95`；`storage/precision_archive.py:1-14, 130-291`；`editing/snapshot.py:92-139`（`VERIFIED`；无“任意修改的完整逐版本审计”`UNKNOWN`/缺失） |
| 删除 | **存在但无级联/墓碑**：`delete_term` 删除 `glossary` 行，不删 `term_conflicts`；无软删除或回收站；工作区可用 `glossary.delete` 后经发布删除 | `storage/file.py:250-253`；`apps/api/wenyi_api/storage_pg.py:151-158`；`editing/models.py:119-138`（`VERIFIED`） |
| 优先级 / 强制大小写 / 敏感度 | **不存在**每术语优先级或权重字段；提示顺序=插入顺序（rowid）；更新/解决不改变位置；工作区重排/基线恢复可重排 rowid（`WorkspaceStorage._replace_terms`）；大小写匹配规则见 §4；存储层无 casefold 唯一约束 | `store.py:338-433, 463-493`；`storage/workspace.py:63-95`（`VERIFIED`） |
| 导入 / 导出 | **存在但分层**：核心只有 `glossary/anki.py:export_anki_glossary`（生成 Anki `.apkg`，按 type 分组），由 Web/Desktop 后端 `GET /projects/{pid}/glossary/export?format=json|csv|apkg` 调用；该路由同时支持 `POST .../import`（JSON 术语列表 → 逐条 `upsert_term`，计 conflict）。CLI 只有 `list`/`conflicts`/`resolve`，无导入/导出命令。无 TSV/XLIFF/TMX 等 TM 交换格式；无 MCP 等 | `glossary/anki.py:208-...`；`packages/backend/wenyi_backend/routers/glossary.py:189-244`；`packages/cli/wenyi_cli/commands/glossary.py:24-85`（`VERIFIED`） |
| 多语言分支 / 每语言多个术语表 | **不存在**：每本书/项目一份术语库（文件路径在运行目录/项目内)；源/目标语言是书级配置，术语无语言列 | `storage/run_store.py` glossary 路径；`storage/sqlite.py`、`apps/api/wenyi_api/storage_pg.py`（`VERIFIED` 单表/单文件） |
| 自动术语检查（强制替换/校验译文是否使用术语） | **不存在强制检查**：术语通过提示注入翻译/润色/precision/title/fixer/notes，Reviewer 由模型报告 `terminology` 问题；没有导出前/保存前的确定性术语一致性校验或自动替换 | `steps/agents/translator.py:114-138`；`steps/agents/reviewer.py:102-118`；`review_models` 的 `terminology` 类型；无 glossary 匹配用于发布门（`VERIFIED`） |
| 术语 TMS 同步 / 外部术语库 | **不存在**（`UNKNOWN` 是否有仓库外计划） | 仓库依赖/源码无 |
| 多义笔记与冲突的展示 | Web 路由有分页 `GET /glossary/terms/page`、`POST /glossary/terms/lookup`、冲突列表/解决；CLI 有 `glossary list/conflicts/resolve`；`NoteJournal.page` 支持分页读取 note 的 guidance/history/rationale/editor | `routers/glossary.py:71-186`；`glossary/notes.py:106-120`（`VERIFIED`） |

---

## 7. 已知债务与风险（含 `VERIFIED` / `INFERRED` 标注）

1. **冲突解决不是原子的单 API**：`resolve_term` 与 `mark_conflicts_resolved` 分离；调用方必须成对调用（`glossary/resolver.py:11-18` 包装了它，Web 路由显式配对）。直接通过 `Storage.resolve_term` 的外部调用者可能留下 open conflict（`VERIFIED` 接口形状；实际遗漏调用点在本仓库内未发现）。
2. **`upsert_term` 的 `"unchanged"` 语义**：同 target 时即使更新了 reading/gender/aliases/note 也返回 `"unchanged"`，调用方若依据返回字符串判断“没有发生写入”会误判（`store.py:370-386`，`VERIFIED`）。`updated_at` 在同一秒/同一次调用中变化，但无字段级 diff。
3. **冲突时不更新元数据**：`upsert_term` 的 conflict 分支只记冲突+设 status，不合并 aliases/reading/note（`VERIFIED`）；若不先解决冲突，后来抽取到的别名/读音信息不会入库，直到人工 resolve 后再次 upsert。
4. **术语抽取失败静默为空**：见 [QUALITY_CONTROL.md](./QUALITY_CONTROL.md) §7；`_ask_json(default=[])` + 无条件检查点（`translation.py:388-402, 469-488`），`GlossaryExtractor.extract` 的 loose JSON 与历史对齐 strict 校验不一致。
5. **人工编辑语义跨入口不一致**：Web/Sqlite/Postgres 用 `update_term`（原地覆盖、`status='ok'`、冲突转到新 source 并 resolved）；FileStorage 无 `update_term`，`upsert_term` 在已有不同 target 时只记 conflict，不覆盖（`storage/file.py` 对比 `storage/sqlite.py:1352-1376`；`apps/api/wenyi_api/adapters.py:161-182`）。CLI 本地编辑需走 `resolve`/重加等组合；Web 与 CLI 的“更新术语”语义不同（`VERIFIED` 代码差异，`INFERRED` 用户影响）。
6. **大小写/规范化身份不一致**：存储精确、匹配 casefold/NFKC；`canonical_term` 可能因 `Alice`/`alice` 并存返回歧义并阻止冲突归一（`review/evidence.py:125-145`；`review/conflicts.py:30-59`，`VERIFIED` 逻辑）。`merge_aliases` 只按精确字符串去重，`Alice`/`alice` 可同时作为别名存在（`VERIFIED`）。
7. **只读快照仅在未打开连接时生效**：`FileStorage.all_terms`/`SqliteStorage.all_terms` 在已有打开的连接时走实时连接（`storage/file.py:237-242`；`storage/sqlite.py:1324-1330`）。同一进程中先执行过翻译再开 Review 时，快照路径可能不触发（虽然 Review 引擎本身不写词库）；对只读隔离的保证依赖调用顺序与 `FileStorage.lock()` 释放连接（`storage/file.py:152-164`）（`VERIFIED` 条件，`INFERRED` 影响）。
8. **`load_terms_readonly` 依赖文件签名**：在繁忙写入下最多重试 5 次后报错而不是阻塞等待（`store.py:304-320`），需要调用者重试；临时复制大 WAL 有 I/O 成本（`VERIFIED` 实现，`INFERRED` 性能）。
9. **硬编码 `"ja"` 的读音条件与缓存身份**：`render_glossary` 的 `source_lang=="ja"`、`BookEvidenceIndex._term_evidence` 的 `self.source_lang=="ja"` 与 Review/Precision 身份里的 `"ja"` 字面量（`review_workflow.py:72`；`precision.py:197`）；新增/修改读音规则时容易产生身份不同步（`VERIFIED` 字面量；`INFERRED` 缓存风险）。
10. **标题写入术语库的副作用**：EPUB 的每个 TOC 标题在翻译后成为 `source=整条标题, type=term` 的术语；这会把长句/章节题目作为术语注入以后所有翻译提示的 `[Glossary]`（`title_translation.py:261-285`；`render_glossary` 一律打印），可能导致提示膨胀/per-token 成本增加；未做长度/类型过滤（`VERIFIED` 代码；`INFERRED` 成本/质量影响）。
11. **无自动质量评测/术语一致性指标**：术语是否被遵守仅由模型审校（Review 的 `terminology` 类型问题）间接评估，无确定性检查或评测集（与 [QUALITY_CONTROL.md](./QUALITY_CONTROL.md) §6 一致）。
12. **并发写入**：`GlossaryStore` 自有连接用 SQLite `BEGIN IMMEDIATE` + `busy_timeout=5000`；借用连接依赖外层 `SqliteStorage.state_lock()`；`GlossaryNotes._publish` 在 `state_lock` 下做绑定检查并 `upsert_term`（`glossary_notes.py:144-156`）。文件后端多个进程写术语（例如同时编辑与翻译）由书锁/状态锁与 SQLite busy timeout 限制，但没有跨进程乐观版本号；超过 timeout 会抛 SQLite busy 错误（`VERIFIED` 机制，`INFERRED` 竞争后果）。

---

## 8. 证据表（类/函数 → 作用）

| 证据（相对仓库根） | 符号 / 行 | 证明内容 | 标记 |
| --- | --- | --- | --- |
| `packages/core/wenyi_core/glossary/store.py:50-80` | `_CREATE_GLOSSARY_TABLE`, `_SCHEMA` | 两张表及全部列 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/store.py:87-244` | `_match_text`, `_source_pattern`, `source_matches_text`, `term_match_sources`, `trusted_match_sources`, `GlossaryOccurrenceMatcher` | 规范化/词边界/CJK/源-only/可信别名/复发计数 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/store.py:248-330` | `__init__`, `from_connection`, `initialize_schema`, `close`, `load_terms_readonly` | 连接/WAL/批处理事务/只读快照 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/store.py:333-512` | `get_term`, `upsert_term`, `_log_conflict`, `resolve_term`, `all_terms`, `get_terms`, `list_terms_page`, `terms_in`, `recurring_terms`, `mark_conflicts_resolved`, `open_conflicts`, `stats` | 读写 API、冲突规则、顺序、分页、解决 | `VERIFIED` |
| `packages/core/wenyi_core/models/glossary.py:14-66` | 类型常量、`SOURCE_ONLY_TYPES`, `GlossaryTerm`, `from_row` | 术语记录模型与默认值 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/notes.py:20-129` | `Fact`, `NoteJournal`, `guidance`, `note_page` | fact/legacy/editor 解析、纠正链、分页、条件结论 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/rendering.py:14-66` | `render_glossary`, `render_term_notes` | 提示行格式、`ja` 读音、别名、4096 字符预算 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/resolver.py:11-18` | `resolve` | `resolve_term` + `mark_conflicts_resolved` 包装 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/anki.py:208+` | `export_anki_glossary` | Anki `.apkg` 导出（Web 路由使用） | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/glossary_extractor.py:59-378` | `TranslatedSegmentEvidence`, `GlossaryExtractor.extract`, `_first_occurrences`, `_history_mappings`, `_align_with_first_occurrences`, `extract_and_store` | 抽取归一化、历史对齐/缓存/诊断、入库摘要、fallback 空列表 | `VERIFIED` |
| `packages/core/wenyi_core/steps/terms.py:31-193` | `Glossary`, `TermExtractor`, `TermNotes` | SDK 内存术语、无存储抽取、notes 步骤 API | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/glossary_note.py:42-283`; `packages/core/wenyi_core/steps/agents/note_tools.py:18-56` | `_object`, `NoteWindow`, `GlossaryNoteAgent.update/_validated_lines`, `NoteEvidence`, `batch_note_tools` | notes 协议、读取/引用授权、触发词修复、严格解析 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/glossary_notes.py:18-156` | `GlossaryNotes` | 绑定身份、批缓存、线程、发布、准入 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/translation.py:303-365, 462-488, 549-583` | `_resume_batch`, `_finish_chapter`, `extract_batch_glossary` | 抽取调用点、检查点、摘要事件 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/title_translation.py:261-366` | `_store_navigation_terms`, `TitleTranslationService.run` | EPUB TOC 标题回写术语与冲突去重 | `VERIFIED` |
| `packages/core/wenyi_core/review/evidence.py:86-145, 244-287` | `BookEvidenceIndex` 的查询/证据方法 | canonical/歧义、术语证据裁剪与只读 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/reviewer.py:40-119` | `_note_checks`, `review_result` | 完整术语渲染、块内 notes 预算与告警绑定 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/review_fixer.py:115-127, 255-260` | `_glossary_text` | 相关术语渲染、notes 可选 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/review_workflow.py:58-102, 96-102` | `session_terms`, `_review_glossary_fingerprint` | 快照与指纹 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/store.py:424-433`；`packages/core/wenyi_core/models/glossary.py:37-47` | `all_terms`, `GlossaryTerm` | rowid 插入顺序与 dataclass 字段（影响提示前缀） | `VERIFIED` |
| `packages/core/wenyi_core/storage/file.py:89-164, 237-262`；`packages/core/wenyi_core/storage/sqlite.py:1295-1392` | `FileStorage._g/lock/all_terms`, `SqliteStorage` 术语方法、`update_term` | 惰性连接/只读快照条件/平台显式更新语义 | `VERIFIED` |
| `packages/core/wenyi_core/storage/workspace.py:55-95` | `WorkspaceStorage.seed_terms/_replace_terms` | 工作区术语快照与 rowid 重排 | `VERIFIED` |
| `packages/core/wenyi_core/storage/precision_archive.py:1-14, 202-329` | `PrecisionArchive.glossary/load_glossary/glossary_text/freeze_plan` | 精度重放用术语版本（独立于正式表） | `VERIFIED` |
| `packages/backend/wenyi_backend/routers/glossary.py:71-244` | 术语列表/分页/新增/更新/删除/冲突/导出/导入路由 | Web/Desktop 人工入口与导入/导出格式 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/store.py:463-476`；`packages/core/wenyi_core/pipeline/translate/precision.py:162-173`；`packages/core/wenyi_core/steps/agents/translator.py:139-169` | `terms_in`, 精度冻结, 批内 read_note | 各消费方术语过滤/冻结 | `VERIFIED` |

相关测试文件名（仅列出、**未运行**）：`packages/core/tests/test_glossary.py`、`test_glossary_agents.py`、`test_glossary_fact_log.py`、`test_glossary_history_cache.py`、`test_glossary_note_loop.py`、`test_glossary_pagination.py`、`test_glossary_path_derivation.py`、`test_glossary_readings.py`、`test_glossary_snapshot_checkpoint_race.py`、`test_glossary_anki.py`、`test_orchestrator_glossary.py`、`test_title_glossary.py`、`test_review_note_conflicts.py`、`test_review_glossary*.py`（如有）、`test_precision_archive.py`。
