# 术语表当前架构审计（GLOSSARY_CURRENT_ARCHITECTURE_AUDIT）

> 状态：Stage 4 术语表专项审计（静态源码调查/架构设计；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；设计/迁移决策均为 `PROPOSED`（未获批准）

## 1. 审计范围与方法

- **范围**：`packages/core/wenyi_core/glossary/*`、`models/glossary.py`、抽取/笔记 agents、翻译/标题流水线、Review 证据与冲突、`storage/{protocol,file,run_store,sqlite,workspace,precision_archive}.py`、`editing/*`、`apps/api/wenyi_api/{storage_pg,adapters}.py` 与 `db/schema.sql`、`packages/backend/wenyi_backend/routers/glossary.py`、Desktop 适配、CLI `glossary` 命令、共享 UI `features/glossary/*`。
- **方法**：只读检索与逐行阅读基线源码；不启动服务、不运行测试、不连接数据库、不调用模型。行号是对基线文件的近似位置。
- **交叉参考**：Stage 3 的 [TERMINOLOGY_SYSTEM.md](../../knowledge/translation/TERMINOLOGY_SYSTEM.md)、[QUALITY_CONTROL.md](../../knowledge/translation/QUALITY_CONTROL.md)、[DATA_MODEL.md](../../knowledge/data-model/DATA_MODEL.md)、[ER_DIAGRAM.md](../../knowledge/data-model/ER_DIAGRAM.md)、[COUPLING_ANALYSIS.md](../dependency-analysis/COUPLING_ANALYSIS.md)、[STABILITY_REVIEW.md](../STABILITY_REVIEW.md)、[REFACTORING_TRACKER.md](../../planning/refactoring/REFACTORING_TRACKER.md)、[DECISIONS_AND_OPEN_QUESTIONS.md](../../planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md)。本审计在基线上复核并补充了“存储路径、生命周期、跨后端差异”的细节。

## 2. 结论摘要

| 编号 | 结论 | 标记 |
| --- | --- | --- |
| S1 | 术语表是**项目/运行目录的私有附属物**：每个 EPUB 项目（或 CLI run、Desktop 项目、Web project）各有一份独立术语存储，项目之间零共享；删除/重建项目会删除术语表 | `VERIFIED`（`run_store.py:298-300, 400-409`；`schema.sql:84-98`） |
| S2 | 数据模型只有**两列式映射** `source → target`（`source` 为唯一主键），无 sense、语言列、library、优先级、置信度、来源、版本历史；冲突另存 `term_conflicts` | `VERIFIED`（`store.py:50-80`；`models/glossary.py:37-47`） |
| S3 | 写入路径分裂为至少 5 套语义：`GlossaryStore.upsert_term`（保留旧译并记冲突）、`SqliteStorage.update_term`（原地覆盖、状态置 `ok`、冲突迁移到新 source 并标记已解决）、Postgres `adapters.update_term`（同上但独立 SQL）、workspace `_replace_terms`（整表替换并重排 `rowid`）、Postgres `upsert_term`（独立实现） | `VERIFIED`（`store.py:338-401`；`sqlite.py:1352-1376`；`adapters.py:161-182`；`workspace.py:63-95`；`storage_pg.py:850-899`） |
| S4 | 冲突解决**不是单个原子领域操作**：`resolve_term` 只改术语、`mark_conflicts_resolved` 另行关闭该 source 的**全部**冲突；Web 路由按“一个冲突 ID”选择目标却关闭同 source 的所有冲突 | `VERIFIED`（`store.py:412-422, 495-499`；`routers/glossary.py:165-186`） |
| S5 | 抽取失败会被当作“零术语成功”并写入完成检查点（TD-02），续跑不再重试该批次 | `VERIFIED`（`glossary_extractor.py:118`；`translation.py:388-401`；债务记录见 [technical-debt-inventory.md](../../reports/stage2/technical-debt-inventory.md)） |
| S6 | 提示注入顺序 = SQLite `rowid` / PG `insertion_id` 插入顺序，该顺序同时是模型前缀缓存身份的一部分；workspace 恢复/发布可重排 `rowid`，只读快照被 `seed_terms` 整表物化 | `VERIFIED`（`store.py:325-327, 424-433`；`workspace.py:55-95`；`review_workflow.py:97-100`） |
| S7 | 标题翻译会把每个 EPUB 导航标题作为 `type=term` 写入术语库并进入之后所有翻译提示，无长度/类型过滤 | `VERIFIED`（`title_translation.py:261-285`；`rendering.py:24-37`） |
| S8 | 只读快照（`load_terms_readonly`）只在“当前没有已打开术语连接”时生效；同一进程先翻译再 Review 时可能走实时连接；快照依赖复制 DB+WAL 并做 5 次签名重试 | `VERIFIED`（`store.py:281-330`；`file.py:237-242`；`sqlite.py:1324-1330`） |
| S9 | 读音（`reading`）与“是否渲染读音”只对 `ja` 源语言开放，并在抽取、渲染、Review 证据、Precision 与 Review 缓存身份中多处硬编码 `"ja"` | `VERIFIED`（`glossary_extractor.py:139`；`rendering.py:29`；`evidence.py:251`；`precision.py:197`；`review_workflow.py:72`） |
| S10 | 术语表已存在**多份影子副本**：workspace 私有分支的 `glossary.db`、editing 快照 `terms`、workspace publication 的 `terms` 镜像、PrecisionArchive 的版本化 glossary 对象；它们互不共享版本号 | `VERIFIED`（`workspace.py:55-95, 151-187`；`editing/snapshot.py:96, 115-130`；`precision_archive.py:33-34, 202-261`） |
| S11 | 导入导出能力有限且分层：仅 Web/Desktop 路由提供 JSON/CSV/apkg 导出与 JSON 导入（5 MiB 上限）；CLI 只有 `list`/`conflicts`/`resolve`；CSV 解析在共享 UI 内完成；导入返回值把冲突与未变化也计入 `imported` | `VERIFIED`（`routers/glossary.py:189-244`；`import.ts:15-70`；`cli/commands/glossary.py:24-101`） |
| S12 | 没有任何确定性术语校验门（保存/导出前强制检查或替换）；一致性只靠提示注入与 Reviewer 的模型报告 | `VERIFIED`（Stage 3 [TERMINOLOGY_SYSTEM.md](../../knowledge/translation/TERMINOLOGY_SYSTEM.md) §6 复核；消费方见 §5.5） |

## 3. 当前组件与职责

| 组件 | 位置 | 职责 | 标记 |
| --- | --- | --- | --- |
| 术语记录模型 | `packages/core/wenyi_core/models/glossary.py:14-66` | `GlossaryTerm` dataclass、6 个内置类型、`SOURCE_ONLY_TYPES`、`normalize_term_type`/`normalize_gender`、`from_row` | `VERIFIED` |
| 术语存储与匹配 | `packages/core/wenyi_core/glossary/store.py:50-512` | 建表、连接/事务、`upsert_term`、冲突记录/解决、分页、`terms_in`、`recurring_terms`、只读快照加载 | `VERIFIED` |
| 笔记事实日志 | `packages/core/wenyi_core/glossary/notes.py:20-129` | 把 `term.note` 文本解析为 `[fact]` JSON 行/旧式 guidance/rationale/自由编辑行；`corrects` 纠正链；分页读取 | `VERIFIED` |
| 提示渲染 | `packages/core/wenyi_core/glossary/rendering.py:14-66` | `render_glossary` 逐条打印映射；`render_term_notes` 按文本命中渲染笔记（4096 字符预算） | `VERIFIED` |
| 冲突解决包装 | `packages/core/wenyi_core/glossary/resolver.py:11-18` | `resolve_term` + `mark_conflicts_resolved` 成对调用 | `VERIFIED` |
| Anki 导出 | `packages/core/wenyi_core/glossary/anki.py:208-235` | 生成 `.apkg`；卡片身份依赖 `project_id` 与 `source`；按 `type` 分组 | `VERIFIED` |
| 抽取 agent | `packages/core/wenyi_core/steps/agents/glossary_extractor.py:59-378` | 模型抽取候选、历史首次出现对齐、入库/冲突统计 | `VERIFIED` |
| 笔记 agent 与证据工具 | `steps/agents/glossary_note.py:54-283`、`note_tools.py:18-56` | 冻结窗口、引用授权、事实校验/修复、`NoteJournal` 读取工具 | `VERIFIED` |
| 公开步骤封装 | `packages/core/wenyi_core/steps/terms.py:31-193` | 内存 `Glossary`、`TermExtractor`、`TermNotes`（SDK 可用） | `VERIFIED` |
| 流水线接入 | `pipeline/translate/{translation,title_translation,glossary_notes,precision}.py` | 批后/章末抽取、标题术语回写、并行笔记维护、Precision 版本冻结 | `VERIFIED` |
| Review 只读消费 | `review/evidence.py:30-289`、`review/conflicts.py:30-113`、`pipeline/review/review_workflow.py:58-124` | 只读术语证据、规范化消歧、全量术语指纹 | `VERIFIED` |
| 存储协议与适配 | `storage/protocol.py:36-98`、`storage/file.py`、`storage/sqlite.py:1295-1392`、`apps/api/wenyi_api/storage_pg.py:790-959`、`adapters.py:161-182` | 把术语 CRUD 混入通用 `Storage` 端口，各后端独立实现 | `VERIFIED` |
| 工作区/编辑/归档 | `storage/workspace.py:55-95, 151-187`、`editing/{models,snapshot,execution}.py`、`storage/precision_archive.py:33-34, 202-261` | 术语整表快照、编辑操作、发布镜像、Precision 版本链 | `VERIFIED` |
| HTTP/CLI/UI | `packages/backend/wenyi_backend/routers/glossary.py:71-270`、`packages/cli/wenyi_cli/commands/glossary.py:24-101`、`packages/ui/src/features/glossary/*`、`packages/ui/src/api/client.ts:116-152` | Web/Desktop 术语页面、导入导出、冲突解决；CLI 三命令 | `VERIFIED` |

## 4. 当前数据模型与存储路径

### 4.1 逻辑 ER（当前）

```mermaid
erDiagram
    PROJECT ||--o{ GLOSSARY_TERM : "own glossary rows"
    PROJECT ||--o{ TERM_CONFLICT : "own conflicts"
    GLOSSARY_TERM ||--o{ TERM_CONFLICT : "source (no FK)"
    GLOSSARY_TERM {
        string source PK "exact spelling"
        string target
        string reading
        string type
        string gender
        json aliases
        int first_chapter
        text note "free text + embedded fact lines"
        string status "ok | conflict | caller value"
        real updated_at
    }
    TERM_CONFLICT {
        int id PK
        string source
        string existing_target
        string proposed_target
        int chapter
        text note "never populated by _log_conflict"
        bool resolved
        real created_at
    }
    PROJECT {
        string project_id PK
        string backend "cli | desktop | web"
        string source_sha256
    }
```

说明：SQLite 版本没有 `project_id`/`insertion_id`，以隐式 `rowid` 作为插入顺序；PostgreSQL 版本增加 `project_id`（外键 `ON DELETE CASCADE`）与 `insertion_id BIGSERIAL`。`aliases` 在 SQLite 是 JSON 文本，在 PG 是 `JSONB`（`store.py:50-80`；`schema.sql:84-113`；`storage_pg.py:793-805`）。`VERIFIED`

### 4.2 术语存储位置与生命周期（全部路径为相对运行/数据目录的逻辑路径）

| 载体 | 逻辑路径/表 | 写入方 | 删除/重建行为 | 标记 |
| --- | --- | --- | --- | --- |
| CLI 文件运行目录 | `<run_dir>/glossary.db`（含 `-wal`/`-shm`/`-journal`） | `GlossaryStore` 经 `FileStorage`；CLI `glossary` 命令直接打开 | `RunStore` 重新 prepare 时 `shutil.rmtree`/`_remove` 删除术语库与 WAL；删除项目目录即丢失 | `VERIFIED`（`run_store.py:298-300, 400-409`） |
| Desktop 项目状态库 | `<project_dir>/state.sqlite3` 内的 `glossary`、`term_conflicts` 表 | `SqliteStorage` 借连接委托 `GlossaryStore` | `SqliteStorage` 重建时 `DELETE FROM glossary/term_conflicts`（`sqlite.py:602-603`）；删除项目目录即丢失 | `VERIFIED`（`sqlite.py:235, 1295-1330`） |
| Web 项目 | PostgreSQL `glossary`、`term_conflicts`，主键 `(project_id, source)` | `PostgresStorage` / `adapters.update_term` | 外键 `ON DELETE CASCADE`，删除 project 行即删除术语与冲突 | `VERIFIED`（`schema.sql:84-115`；`storage_pg.py:850-959`） |
| Workspace 私有运行分支 | `<run_dir>/workspace-runs/<sha256>/glossary.db` | `editing/execution._seed` 调 `seed_terms` 整表物化 | 分支目录随工作区运行生成；恢复基线/发布时 `_replace_terms` 整表替换并可重排 `rowid` | `VERIFIED`（`workspace.py:46-95`；`editing/execution.py:66-86`） |
| Workspace 发布日志与历史 | `workspace-publications/<sha256>.json` 的 `images.terms`；`workspace-pending` | `WorkspaceStorage.publish/_finish` | 发布前校验 before/after；恢复时重放；是完整术语列表镜像 | `VERIFIED`（`workspace.py:97-187`） |
| Editing 快照/修订 | 工作区修订快照 JSON 的 `terms` 列表；`Book.terms` | `editing/snapshot.py`、`editing/workspace.py` | 每个修订携带一份术语快照；`glossary.*` 操作在内存 `Book` 上应用 | `VERIFIED`（`editing/snapshot.py:96, 115-130`；`editing/models.py:119-138`） |
| Precision 归档 | 工件键 `precision/shared/glossary/versions/<hash>.json` 与 `head.json` | `PrecisionArchive.glossary` | 独立于正式表的版本链，按 `ordered_refs` 校验；用于精确重放 | `VERIFIED`（`precision_archive.py:33-34, 202-261`） |
| 历史对齐缓存 | 工件 `glossary/history/requests/<hash>.json`、`glossary/history/diagnostics/*` | `GlossaryExtractor._history_mappings` | 属项目工件，随项目删除 | `VERIFIED`（`glossary_extractor.py:194-282`） |
| 笔记批缓存 | 工件 `glossary/notes/<digest>/*.json` 与 `done.json` | `GlossaryNotes.maintain` | 属项目工件；`done.json` 决定批次跳过 | `VERIFIED`（`glossary_notes.py:62-66, 83-89, 135`） |
| Desktop 工作区目录 | `catalog.sqlite3`（目录库，无术语表）；`projects/<pid>/…` | Desktop `local_backend` | 术语完全在项目目录内；目录库不保存任何可跨项目复用的术语 | `VERIFIED`（`paths.py:38-49`；`local_backend.py:364-383`） |

**结论**：术语数据没有独立身份或独立生命周期，任何“库级”概念都只能以项目内副本形式存在（`VERIFIED`）。`INFERRED`：只要项目被删除、重新 prepare、迁移到另一后端或恢复旧工作区修订，术语历史与冲突就随该副本一起消失或回退。

## 5. 端到端当前流程

```mermaid
flowchart TD
    A["原文批次/章节已保存译文"] --> B["TranslationService.extract_batch_glossary / _finish_chapter"]
    B --> C["GlossaryExtractor.extract: _ask_json(default=[])"]
    C -->|"失败/429/坏 JSON"| C0["返回空列表; 调用方仍写 batch_glossary_extracted 并加入检查点 (TD-02)"]
    C --> D["_first_occurrences + _align_with_first_occurrences"]
    D --> E["admit (GlossaryNotes) 或 store.upsert_term"]
    E -->|"新 source"| F["INSERT glossary (rowid 追加)"]
    E -->|"同 target"| G["合并 aliases/reading/gender/note; 返回 unchanged"]
    E -->|"不同 target"| H["INSERT term_conflicts + status=conflict; 保留旧 target"]
    F --> I["all_terms() 按 rowid 读取"]
    G --> I
    I --> J["render_glossary / render_term_notes"]
    J --> K["Translator / Polisher / Precision / Title / Reviewer / Fixer 提示"]
    H --> L["Web/Desktop GET conflicts; CLI glossary conflicts"]
    L --> M["POST conflicts/{cid}/resolve 或 CLI glossary resolve"]
    M --> N["resolve_term(target, status=ok) + mark_conflicts_resolved(source) 关闭该 source 全部冲突"]
    N --> I
    K --> O["Review 只读快照 + glossary_fingerprint"]
    O --> P["Reviewer 报告 terminology/glossary_alerts; Fixer 只读引用"]
    T["标题翻译 _store_navigation_terms"] --> E
    U["Web/Desktop 人工增删改、导入"] --> E
    V["Workspace 编辑 glossary.add/update/delete"] --> W["Book.terms 快照 -> publication images.terms -> _replace_terms 整表替换/重排 rowid"] --> I
```

### 5.1 抽取与候选

- `GlossaryExtractor.extract` 把已有术语渲染进抽取提示，要求模型返回 `terms`；`_ask_json(..., default=[])` 在可回退错误时返回空列表（`glossary_extractor.py:101-148`，尤其 `:118`）。字段级清洗：`source`/`target` 为空丢弃；`scope != "stable"` 丢弃；`type in SOURCE_ONLY_TYPES` 时要求 `scope == "stable"`；英文所有格亲属称谓被过滤；`reading` 仅在 `self.src == "ja"` 时保留（`:115-147`）。`VERIFIED`
- 历史对齐：对“尚未入库且在本批之前出现过”的候选，先在历史译文中找首次出现段落（`_first_occurrences`，`:150-176`），再调用 `glossary.align_history` 对齐首次译法；对齐结果按 `source_sha256`、语言策略指纹、路由配置与完整提示做内容寻址缓存；无法确定的候选延后并写诊断工件与 `glossary_history_alignment_deferred` 事件（`:178-328`）。`VERIFIED`
- 入库：`extract_and_store` 设置 `first_chapter`（历史证据章节或当前章），调用 `admit`（若启用笔记通道）或 `store.upsert_term`，汇总 `inserted/conflict/unchanged/history_*`（`:330-378`）。`admit` 对“已存在冲突且同一提议”直接返回 `conflict` 以避免重复记录，并清空候选自带 note（`glossary_notes.py:35-48`）。`VERIFIED`
- 检查点：批后抽取发生在译文保存之后，随后无条件 `run.extracted.add(store.batch_glossary_key(start, len(batch)))` 并写 `batch_glossary_extracted` 事件（`translation.py:386-402, 549-583`）；`completed_batch_glossary_keys` 据此跳过续跑（`run_store.py:788-809`）。因此模型/解析失败与“成功但无术语”不可区分（TD-02，`VERIFIED`）。章末 `_finish_chapter` 再对整章抽取一次（`translation.py:462-488`）。`VERIFIED`

### 5.2 人工确认、编辑与冲突解决

- **Web/Desktop 路由**（`routers/glossary.py`）：`GET /terms`（全量+Python 过滤）、`GET /terms/page`（分页）、`POST /terms/lookup`、`POST /terms`（已存在返回 409）、`PUT /terms/{source}`（调用 `current_context().update_term`）、`DELETE /terms/{source}`（删除后 `mark_conflicts_resolved`）、`GET /conflicts`、`POST /conflicts/{cid}/resolve`（`current`/`proposed`/自定义 target）、`GET /export`、`POST /import`（`:71-244`）。`VERIFIED`
- **更新语义**：Desktop 上下文调用 `SqliteStorage.update_term`（`sqlite.py:1352-1376`），Web 调用 `adapters.update_term`（`adapters.py:161-182`）。二者都原地覆盖字段、`status='ok'`、并把该 source 的冲突行 `source` 改为新拼写且 `resolved=1`；`first_chapter` 与行位置保留。`FileStorage` 没有 `update_term`（`file.py:222-262`），CLI 也没有编辑命令，只能 `resolve`（`cli/commands/glossary.py:75-101`）。`VERIFIED`
- **冲突解决**：`GlossaryStore.resolve_term` 只更新 `target/status/updated_at`；`mark_conflicts_resolved` 把该 source 的所有 `resolved=0` 行置 1（`store.py:412-422, 495-499`）。`resolver.resolve` 把两者串起来（`resolver.py:11-18`）；Web 路由在 `state_lock` 下手工配对，但用户是按单个 `cid` 决策，结果同一 source 的其余未决冲突（含不同 proposed_target）一并被关闭（`routers/glossary.py:165-186`）。`VERIFIED`
- **删除**：`FileStorage.delete_term` 与 PG `delete_term` 只 `DELETE FROM glossary`，不触碰 `term_conflicts`（`file.py:250-253`；`storage_pg.py:909-914`）；路由随后调用 `mark_conflicts_resolved`（`routers/glossary.py:148-155`），但其他调用方（如直接 Storage 调用、workspace `_replace_terms` 的删除分支）不会清理冲突（`workspace.py:71-72`）。`VERIFIED` 代码路径；`INFERRED` 可能出现“术语已删但冲突仍 open/孤儿”的状态。

### 5.3 导入与导出

- 导出：`GET /projects/{pid}/glossary/export?format=json|csv|apkg`（`routers/glossary.py:189-233`）。JSON 为 `GlossaryTerm` 字段列表；CSV 列固定为 `source,target,reading,type,gender,aliases(| 连接),note,status`，不含 `first_chapter`、冲突、版本或 provenance；`apkg` 调 `export_anki_glossary`，卡片身份由 `project_id`+`source` 决定，按 `type` 分牌组（`anki.py:208-235`）。`VERIFIED`
- 导入：`POST /projects/{pid}/glossary/import`，请求体为 JSON `terms` 列表，路由类在 FastAPI 缓冲前限制 5 MiB（`routers/glossary.py:35-62, 236-270`）；逐条 `upsert_term`，在 `state_lock` 下执行；返回 `{"imported": len(terms), "conflicts": conflicts}`，其中 `imported` 包含冲突与未变化条目（`:236-244`）。CSV/JSON 文件解析在共享 UI 中完成后再提交（`packages/ui/src/features/glossary/import.ts:15-70`）。CLI 没有导入/导出命令（`cli/commands/glossary.py:24-101`）。`VERIFIED`

### 5.4 匹配与约束

- 规范化：`_match_text` 先剥离 `〘…〙` 注音标记，再做 NFKC + `casefold`（`store.py:84-94`）；`_source_pattern` 对 ASCII 与 Latin/Greek/Cyrillic 词使用词边界，其余（CJK 等连续脚本）走子串匹配（`:128-159`）。`VERIFIED`
- 类型约束：`term_match_sources` 对 `appellation`/`honorific`/`speech`/`fixed_expression` 只按完整 source 匹配，不匹配别名；其他类型匹配 `source + aliases`（`:162-170`）。`trusted_match_sources` 在笔记引用时只允许“未被其他术语占用且 status=ok”的别名（`:173-186`）。`VERIFIED`
- 频次与文本过滤：`GlossaryStore.terms_in` 对预取列表逐条匹配（`:463-476`）；`GlossaryOccurrenceMatcher.recurring_terms` 合并 source/alias 跨度后按出现次数筛选（`:219-244`）；抽取时对已有术语仅在全书语料出现 ≥2 次才注入（`glossary_extractor.py:66-99, 348-357`）。`VERIFIED`
- 无强制约束：匹配只用于“把相关术语/笔记放进提示”和 Review 证据，不阻止保存或导出未遵守术语的译文。`VERIFIED`（消费方见 §5.5）

### 5.5 提示注入与渲染（消费方）

| 消费方 | 输入 | 读取方式 | 证据 |
| --- | --- | --- | --- |
| Translator | `glossary_terms` 列表；可选笔记 | `render_glossary` + `render_term_notes`（按批源文）+ `batch_note_tools` | `steps/agents/translator.py:93-145` |
| Polisher | `glossary_terms`；可选笔记 | `render_glossary` + `render_term_notes` | `steps/agents/polisher.py:21-40` |
| GlossaryExtractor（抽取提示） | 已有术语（或 ≥2 次复现者） | `render_glossary(existing, source_lang=self.src)` | `glossary_extractor.py:105-113, 352-357` |
| GlossaryNoteAgent（笔记提示） | 单个术语的 `NoteJournal` 页 | `journal.page("guidance", 0)` 与 `NoteEvidence` 工具 | `glossary_note.py:96-119`；`note_tools.py:18-56` |
| TitleTranslationService | 全部术语 | `glossary.all_terms()` | `title_translation.py:324-328` |
| Precision | 计划内冻结的术语版本 | `PrecisionArchive.glossary` 存 `prompt_line`（单术语 `render_glossary`） | `precision.py:162-200`；`precision_archive.py:202-219` |
| Reviewer | 全量术语 + 块级笔记检查/告警 | `render_glossary` + `_note_checks` | `steps/agents/reviewer.py:76-119, 182-208` |
| Review Fixer | 相关术语（可选笔记） | `render_glossary`/`render_term_notes` | `steps/agents/review_fixer.py:115-127, 255-260`（Stage 3 证据复核） |
| Review 证据工具 | 单个术语（不枚举全库） | `BookEvidenceIndex.glossary_term`/`term_occurrences` | `review/evidence.py:244-287` |

- 渲染格式：每术语一行 `- source → target(type[, gender][, Pronunciation: reading])[ [Aliases:  a, b]]`，仅 `source_lang == "ja"` 且 `reading` 非空时输出读音；笔记作为附加块追加，单条 JSON `{"term","note"}`，总预算 4096 字符，超出时截断并追加省略提示（`rendering.py:14-66`）。`VERIFIED`
- 顺序：`all_terms()` 按 `rowid`（PG 为 `insertion_id`）返回，代码注释明确要求不得按 type/source 排序，以免插入新术语时移动后续提示文本、破坏 provider 前缀缓存（`store.py:424-433`；`storage_pg.py:916-922`）。显示层另行按 `source COLLATE BINARY/C` 排序（`store.py:445-461`）。`VERIFIED`

### 5.6 Review、只读快照与冲突处理

- Review 开始时 `session_terms(store)` 取 `store.all_terms()` 作为本次运行的“最终术语快照”，并把完整有序术语列表哈希为 `glossary_fingerprint`，用于跳过/续跑判定（`review_workflow.py:58-60, 97-124, 197-234`）。`VERIFIED`
- `BookEvidenceIndex` 用 `normalize_value` 建 source/alias 查找；若规范化后命中多个不同 source 则返回歧义候选（`evidence.py:86-145`）。术语证据裁剪到固定长度，读音只在 `source_lang == "ja"` 时暴露，note 合并自由编辑行与当前 active facts（`:244-260`）。`VERIFIED`
- `review/conflicts.py` 在规范化值冲突时用 `glossary:<canonical>` 作为分组键，并在不修改正文与术语表的前提下做最终仲裁（`conflicts.py:30-59, 113`）。`VERIFIED`（局部阅读；完整仲裁逻辑见 Stage 3 [REVIEW_PIPELINE.md](../../knowledge/translation/REVIEW_PIPELINE.md)）
- 只读快照：`load_terms_readonly` 把 DB 与 WAL 复制到临时目录，比较复制前后 `(dev, ino, size, mtime_ns)` 签名，最多重试 5 次，然后读取 `ORDER BY rowid`（`store.py:281-330`）。`FileStorage.all_terms` 仅在 `self._glossary is None` 时走该路径（`file.py:237-242`）；`SqliteStorage.all_terms` 仅在当前线程无连接时走该路径（`sqlite.py:1324-1330`）。`FileStorage.lock()` 退出时关闭术语连接（`file.py:152-164`）。`VERIFIED`
- 细节不一致：`load_terms_readonly` 文档字符串声称 `immutable=1` 避免创建 shm，但实际以普通 `sqlite3.connect(snapshot_path)` 打开临时副本（`store.py:284-287` 对比 `:322`）；临时目录内产生 shm 不影响正式库，但文档与实现不完全一致。`CONFLICTING`（注释 vs 代码，低影响）

### 5.7 版本化、审计与工作区编辑

- 正式表只保留 `updated_at`（SQLite `REAL`、PG `DOUBLE PRECISION`）；冲突表保留 `existing_target/proposed_target/chapter/created_at/resolved`；`note` 列在 `_log_conflict` 中从不写入（`store.py:403-410`）。`VERIFIED`
- 术语笔记内嵌 `[fact] {...}` 行：`Fact` 约束 `text` ≤320、`refs` 1–4 条 `c{ch}:s{idx}:{start}-{end}`、`when` ≤4 条、`corrects` 为前一条 fact 行 SHA-256 前 16 位且必须同时给 `reason`（`notes.py:20-50`）。`NoteJournal` 顺序解析：合法 fact 覆盖同 ID；`corrects` 移除被纠正项；旧式 `[guidance|rationale c…]` 行兼容；非法 `[fact]` 前缀与自由文本归入 `editor`（`:53-95`）。`guidance(note, source)` 输出 `editor` 行 + 适用于该 source 的 active facts（`:97-125`）。`VERIFIED`
- 工作区：`WorkspaceStorage.seed_terms` 把快照整表物化（`workspace.py:55-58`）；`_replace_terms` 先删多余 source、再 upsert 变化项，若顺序不同则把所有行 `rowid` 重排到 `max(rowid)+1` 起（`:63-95`）；发布日志把 `terms` 作为 after-image 写入并在恢复时重放（`:151-187`）。`editing` 把术语编辑限制为 `glossary.add/update/delete` 三种操作，`terms_only` 修订可在不加载章节的情况下重放（`editing/models.py:119-138`；`editing/workspace.py:144-180, 248-286`）。`VERIFIED`
- Precision：`PrecisionArchive` 把术语列表序列化为带 `base`/`kind="glossary"` 的版本对象，`head.json` 记录有序 refs 与 `source_sha256` 校验；每个术语存 `prompt_line`（`precision_archive.py:33-34, 130-181, 202-261`）。`VERIFIED`

## 6. 耦合图

```mermaid
flowchart LR
    subgraph Project["项目/运行目录 (生命周期所有者)"]
        M["manifest.json / source_sha256"]
        C["章节与译文"]
        RS["state.sqlite3 或 PG"]
        GD["glossary.db (CLI/File)"]
        EV["events.jsonl / events"]
    end
    subgraph Storage["存储适配"]
        FS["FileStorage"]
        SS["SqliteStorage"]
        PG["PostgresStorage"]
        WS["WorkspaceStorage"]
    end
    subgraph Glossary["glossary 包"]
        GS["GlossaryStore"]
        MD["GlossaryTerm 模型"]
        RN["rendering / notes"]
        EX["GlossaryExtractor"]
        GN["GlossaryNotes"]
    end
    subgraph Consumers["消费方"]
        TR["Translator / Polisher / Precision / Title"]
        RV["Review + BookEvidenceIndex"]
        ED["Editing / Workspace 发布"]
        API["backend glossary 路由"]
        CLI["CLI glossary 命令"]
        UI["共享 UI"]
    end

    GD --> GS
    RS --> GS
    PG --> GS
    FS --> GS
    SS --> GS
    WS --> FS
    GS --> MD
    RN --> GS
    RN --> MD
    EX --> GS
    EX --> MD
    EX -->|"Storage.load_manifest 取 source_sha256 与历史对齐缓存"| FS
    GN -->|"state_lock + get_term/open_conflicts/upsert_term"| FS
    TR --> RN
    TR -->|"all_terms()"| FS
    RV -->|"all_terms() 只读快照或实时连接"| FS
    RV --> RN
    ED -->|"seed_terms / _replace_terms / publication images.terms"| WS
    API -->|"Storage 术语方法 + context.update_term"| SS
    API -->|"Storage 术语方法 + adapters.update_term"| PG
    UI --> API
    CLI -->|"直接打开 run_dir/glossary.db"| GD
    M --> RS
    EV --> RS
    C --> RS
```

**耦合要点（`VERIFIED`）**

1. **项目身份耦合**：术语库路径由 run/project 目录推导（`run_store.py:298-300`；`paths.py:43-49`），PG 表以 `project_id` 为复合主键前缀并级联删除（`schema.sql:84-98`）。
2. **章节/书级字段耦合**：`first_chapter`、冲突 `chapter`、`NoteJournal` 引用 `c{chapter}:s{index}:{offset-end}`、历史对齐都直接嵌入书内位置（`models/glossary.py:45`；`notes.py:21`；`glossary_note.py:54-93`）。
3. **任务/锁耦合**：术语写入依赖 `Storage.state_lock()`、书锁、`BEGIN IMMEDIATE`/`busy_timeout`；workspace 分支通过 `seed_terms` 复制；抽取检查点事件与 `completed_batch_glossary_keys` 绑定（`file.py:152-164`；`sqlite.py:1320-1322`；`glossary_notes.py:38, 145`；`translation.py:388-401`）。
4. **Provider/提示缓存耦合**：术语行序与文本渲染直接进入抽取/翻译/润色/Precision/Review/笔记提示；历史对齐与笔记缓存键包含路由配置与提示哈希（`glossary_extractor.py:194-203`；`glossary_notes.py:28-33`；`precision.py:192-207`；`review_workflow.py:62-102`）。
5. **存储实现耦合**：`GlossaryStore` 被 `FileStorage`/`SqliteStorage` 直接实例化；PG 完整复制了一套 SQL 语义；`GlossaryNotes`、`GlossaryExtractor` 同时接受 `Storage | GlossaryStore`；`steps/agents` 直接依赖 `Storage` 与 SQLite 词汇（`glossary_extractor.py:28, 153, 198`；`glossary_notes.py:10-15`）。

## 7. 缺陷与风险清单

| ID | 严重度 | 问题 | 证据 | 影响 | 标记 |
| --- | --- | --- | --- | --- | --- |
| G-01 | 高 | 抽取失败静默为空并写完成检查点（TD-02） | `glossary_extractor.py:118`；`translation.py:388-401, 549-583` | 该批次永久漏抽，续跑不重试；无失败事件 | `VERIFIED` 代码；`INFERRED` 质量影响 |
| G-02 | 高 | 冲突解决非原子；单冲突决策关闭同 source 全部冲突；`resolve_term` 不关闭冲突 | `store.py:412-422, 495-499`；`routers/glossary.py:165-186` | 多义/多提议场景丢失未审提议；直接调用 `Storage.resolve_term` 会留下 open 冲突 | `VERIFIED` |
| G-03 | 中 | 更新语义跨后端不一致（`update_term` 原地覆盖 vs `upsert_term` 冲突保护；`FileStorage` 无 `update_term`） | `sqlite.py:1352-1376`；`adapters.py:161-182`；`file.py:222-262`；`store.py:338-401` | 同一操作在 Desktop/Web 与 CLI 结果不同；更新后 `status='ok'` 会静默压过未决冲突 | `VERIFIED` 代码；`INFERRED` 用户可见差异 |
| G-04 | 中 | 删除术语不级联清理冲突；workspace 整表替换只删术语 | `file.py:250-253`；`storage_pg.py:909-914`；`workspace.py:71-72` | 孤儿冲突；若冲突仍 open，`open_conflicts` 仍列出已删 source；路由/CLI 解决时报 term not found | `VERIFIED` 代码路径；`INFERRED` 触发面 |
| G-05 | 中 | 标题翻译把所有 EPUB 导航标题写成 `type=term` 并进入全部提示 | `title_translation.py:261-285`；`rendering.py:24-37` | 长句/章节名作为“术语”膨胀提示、稀释真正术语、增加 token 成本并影响前缀长度 | `VERIFIED` 写入；`INFERRED` 成本/质量（需基准与质量评估） |
| G-06 | 中 | 只读快照有条件：存在打开的术语连接时走实时连接；复制失败 5 次后抛错 | `store.py:281-330`；`file.py:237-242`；`sqlite.py:1324-1330` | “Review 只读隔离”依赖调用顺序；繁忙写入下快照捕获可能失败需重试 | `VERIFIED` 条件；`INFERRED` 影响 |
| G-07 | 中 | 无多义项/语言/库/优先级/置信度/来源；`source` 单主键 | `store.py:50-63`；`models/glossary.py:37-47` | 无法表达“同一拼写不同语境不同译法”；跨书复用只能复制；无法表达权威度 | `VERIFIED` |
| G-08 | 中 | 无完整版本历史与审计：仅 `updated_at`；`term_conflicts.note` 从不写入；无操作者/决定记录 | `store.py:50-80, 403-410`；`storage_pg.py:890-899` | 无法追溯谁在何时改了什么；回滚只能依赖 workspace/Precision 的整表副本 | `VERIFIED` |
| G-09 | 中 | 身份规范化不一致：存储精确 `source`，匹配 NFKC+casefold；`merge_aliases` 精确去重；Review `canonical_term` 可歧义 | `store.py:84-94, 119-125, 147-159`；`evidence.py:125-145` | `Alice`/`alice` 可并存为两条；别名重复；冲突归一被歧义阻止 | `VERIFIED` 代码；`INFERRED` 实际频率 `UNKNOWN` |
| G-10 | 低-中 | `upsert_term` 同 target 时更新元数据仍返回 `unchanged`；冲突分支不合并 aliases/reading/note | `store.py:370-394` | 调用方误判是否写入；未解决冲突期间新读音/别名/笔记丢失 | `VERIFIED` |
| G-11 | 低-中 | 读音与缓存身份硬编码 `"ja"`（抽取、渲染、Review 证据、Precision、Review 指纹） | `glossary_extractor.py:139`；`rendering.py:29`；`evidence.py:251`；`precision.py:197`；`review_workflow.py:72` | 扩展其他有读音语言时缓存身份与渲染不同步 | `VERIFIED` 字面量；`INFERRED` 风险 |
| G-12 | 低-中 | 行序 = 插入序且参与提示前缀；workspace 恢复/发布可重排 `rowid` | `store.py:325-327, 424-433`；`workspace.py:88-95` | 同一术语集合可能因顺序不同产生不同提示前缀，降低前缀缓存命中 | `VERIFIED` 机制；`INFERRED` 命中率影响（需基准） |
| G-13 | 低-中 | 并发无乐观版本号；`update_term` 为最后写入者胜；借用连接依赖外层锁；`busy_timeout=5000` | `store.py:253-255, 344-347`；`sqlite.py:1352-1376`；`storage_pg.py:850-899` | 并发编辑/导入可能覆盖；超时抛 SQLite busy | `VERIFIED` 机制；`INFERRED` 竞争概率 `UNKNOWN` |
| G-14 | 低 | 导入报告 `imported=len(terms)` 把冲突/未变化计入；CLI 无导入导出；CSV 无 provenance/first_chapter/冲突 | `routers/glossary.py:189-244`；`cli/commands/glossary.py:24-101` | 用户高估导入成功数；跨端能力不对称 | `VERIFIED` |
| G-15 | 低 | 性能：每批抽取加载全部术语；`terms_in` 全表扫描式匹配；分页搜索在 Python 逐行 casefold；无全文/规范化索引 | `store.py:100-116, 445-476`；`storage_pg.py:825-848`；`glossary_extractor.py:352-357` | 大术语库时 CPU/IO 增长；具体阈值 `UNKNOWN`，须基准 | `VERIFIED` 结构；性能结论待基准 |
| G-16 | 低 | `load_terms_readonly` 文档称 `immutable=1` 但代码未使用；PG `open_conflicts` 返回列与 SQLite 不同 | `store.py:284-287, 322`；`storage_pg.py:934-946` vs `store.py:501-506` | 文档误导；依赖 `created_at/resolved` 的调用方在 PG 上拿不到 | `CONFLICTING` / `VERIFIED` |
| G-17 | 低 | Anki 卡片身份绑定 `project_id`，同一术语跨项目重复学习；导出按项目 | `anki.py:208-235` | 项目删除重建后卡片身份变化；无库级导出 | `VERIFIED` |

## 8. 性能与缓存特征（定性；数值均需基准）

- **提示前缀缓存**：术语按插入序渲染，新增追加在末尾；注释明确要求保持该顺序（`store.py:122-125, 325-327, 424-433`）。`INFERRED`：任何重排（workspace 恢复、整表替换）都会让后续提示前缀失效；实际命中率变化需 provider 基准。
- **抽取上下文**：每次抽取把全部已有术语（或全书 ≥2 次复现者）交给 `render_glossary`；每批一次额外模型调用（`glossary_extractor.py:105-118, 348-357`）。`VERIFIED` 结构。
- **匹配复杂度**：`terms_in` 对每个术语的每个匹配键执行规范化与正则/子串查找；`GlossaryOccurrenceMatcher` 复用一次规范化语料并按 `(source, type, aliases)` 缓存复现结果（`store.py:219-244, 463-476`；`glossary_extractor.py:66-99`）。`INFERRED`：O(术语数 × 文本长度) 量级，需大库基准。
- **分页搜索**：`list_terms_page` 在 SQLite/PG 都按 `source` 排序后流式读取并做 Python `casefold` 子串匹配，保证跨后端 Unicode 语义一致（`store.py:445-461`；`storage_pg.py:825-848`）。`VERIFIED` 结构；大库延迟 `UNKNOWN`。
- **只读快照复制**：复制 DB+WAL 并做签名校验，重试上限 5 次（`store.py:289-320`）。`INFERRED`：WAL 较大时复制 I/O 与临时磁盘占用上升，需基准。
- **并发**：SQLite WAL + `busy_timeout=5000` + 自有连接 `BEGIN IMMEDIATE`；PG 走 `state_lock` 事务（`store.py:251-257, 344-347`；`storage_pg.py:850-852`）。`VERIFIED` 机制。

## 9. 与目标需求的差距

| 目标能力 | 当前状态 | 差距 | 标记 |
| --- | --- | --- | --- |
| 独立长期资产、脱离翻译项目存在 | 每项目一份，随项目删除/重建 | 需独立 catalog 与生命周期 | `VERIFIED` |
| 一个项目关联多个库、库被多项目复用 | 不存在，跨项目零共享 | 需 M:N 关联、优先级与合并 | `VERIFIED` |
| 库优先级/冲突规则 | 仅单库内 `upsert` 冲突表 | 需跨库确定性合并与项目级覆盖 | `VERIFIED` |
| provenance/confidence/status/versioning | 仅 `status`、`updated_at`、冲突行；笔记内有引用事实 | 需字段、审计事件、库版本与快照 | `VERIFIED` |
| 导入/导出 | 项目级 JSON/CSV/apkg；JSON 导入；无库级/合并/报告 | 需库级导入导出、任务与报告 | `VERIFIED` |
| 缓存/批量查询 | 仅内存 `terms_in` 与行级读取；无快照级缓存 | 需快照级匹配缓存与批量接口 | `VERIFIED` |
| 运行任务固定快照 | Review 有全量指纹；翻译按批实时读 `all_terms`；Precision 有独立版本链 | 需统一 task pin 与不可变快照 | `VERIFIED` |
| 迁移/备份 | 备份随项目/工作区；无术语库独立备份与迁移脚本 | 需独立备份、迁移与校验 | `VERIFIED` |

## 10. 未决问题（`UNKNOWN`）

1. 现有真实用户数据中 `glossary` 表规模、冲突数、`term_conflicts.note` 使用情况、`Alice`/`alice` 类并存的实际频率：`UNKNOWN`（未读取任何私有书籍/运行数据）。
2. 各平台真实并发写术语的频率与 SQLite busy 超时发生率：`UNKNOWN`。
3. 标题术语污染对模型质量与成本的实际影响：`UNKNOWN`（需离线/公版文本对照评估）。
4. 是否需要把 `type` 扩展为受控词表、以及词性/领域标签的产品需求：`UNKNOWN`（见 [DECISIONS_AND_OPEN_QUESTIONS.md](../../planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md)）。

## 11. 证据索引

| 证据（相对仓库根） | 符号/行 | 证明内容 | 标记 |
| --- | --- | --- | --- |
| `packages/core/wenyi_core/glossary/store.py:50-80` | `_CREATE_GLOSSARY_TABLE`, `_SCHEMA` | 两表 schema、主键与列 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/store.py:247-330` | `GlossaryStore.__init__`, `from_connection`, `load_terms_readonly` | 连接/WAL/事务所有权/只读快照复制与重试 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/store.py:333-512` | `upsert_term`, `_log_conflict`, `resolve_term`, `all_terms`, `terms_in`, `mark_conflicts_resolved`, `open_conflicts`, `stats` | 写入/冲突/顺序/匹配语义 | `VERIFIED` |
| `packages/core/wenyi_core/models/glossary.py:14-66` | 类型常量、`SOURCE_ONLY_TYPES`, `GlossaryTerm` | 术语记录字段与默认值 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/notes.py:20-129` | `Fact`, `NoteJournal`, `guidance` | 笔记事实日志与纠正链 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/rendering.py:14-66` | `render_glossary`, `render_term_notes` | 提示行格式、`ja` 读音、4096 预算 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/resolver.py:11-18` | `resolve` | 解决包装器 | `VERIFIED` |
| `packages/core/wenyi_core/glossary/anki.py:208-235` | `export_anki_glossary` | Anki 导出身份与分组 | `VERIFIED` |
| `packages/core/wenyi_core/steps/agents/glossary_extractor.py:101-148, 330-378` | `extract`, `extract_and_store` | 抽取清洗、`_ask_json(default=[])`、入库 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/translation.py:386-402, 462-488, 549-583` | `_save_batch`, `_finish_chapter`, `extract_batch_glossary` | 抽取调用点与检查点 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/title_translation.py:261-285` | `_store_navigation_terms` | 标题写入术语库 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/translate/glossary_notes.py:35-48, 50-156` | `admit`, `maintain`, `_publish` | 笔记通道、缓存、绑定校验 | `VERIFIED` |
| `packages/core/wenyi_core/review/evidence.py:86-145, 244-287` | `canonical_term`, `_term_evidence`, `glossary_term` | 只读术语证据与消歧 | `VERIFIED` |
| `packages/core/wenyi_core/pipeline/review/review_workflow.py:58-124` | `session_terms`, `_review_glossary_fingerprint` | 全量术语快照与指纹 | `VERIFIED` |
| `packages/core/wenyi_core/storage/protocol.py:36-98` | `Storage` | 术语方法混入通用存储端口 | `VERIFIED` |
| `packages/core/wenyi_core/storage/file.py:89-94, 152-164, 222-262` | `FileStorage._g/lock/all_terms/delete_term` | 惰性连接、只读快照条件、无 `update_term` | `VERIFIED` |
| `packages/core/wenyi_core/storage/run_store.py:298-300, 400-409` | `glossary_path`, 重建清理 | `glossary.db` 路径与删除 | `VERIFIED` |
| `packages/core/wenyi_core/storage/sqlite.py:235, 602-603, 1295-1392` | `_open_connection`, 重建、术语方法 | 状态库内术语表、`update_term` | `VERIFIED` |
| `packages/core/wenyi_core/storage/workspace.py:55-95, 151-187` | `seed_terms`, `_replace_terms`, `_finish` | 整表快照、rowid 重排、发布镜像 | `VERIFIED` |
| `packages/core/wenyi_core/storage/precision_archive.py:33-34, 202-261` | `PrecisionArchive.glossary` | Precision 独立术语版本链 | `VERIFIED` |
| `apps/api/wenyi_api/db/schema.sql:84-115` | `glossary`, `term_conflicts`, 索引 | PG schema 与外键级联 | `VERIFIED` |
| `apps/api/wenyi_api/storage_pg.py:790-959` | `PostgresStorage` 术语方法 | PG 独立 SQL 实现 | `VERIFIED` |
| `apps/api/wenyi_api/adapters.py:161-182` | `update_term` | Web 显式编辑语义 | `VERIFIED` |
| `packages/backend/wenyi_backend/routers/glossary.py:71-270` | 术语路由 | API、导入导出、冲突解决 | `VERIFIED` |
| `packages/cli/wenyi_cli/commands/glossary.py:24-101` | `glossary list/conflicts/resolve` | CLI 能力边界 | `VERIFIED` |
| `packages/ui/src/features/glossary/import.ts:15-70` | `parseCsv` | 前端 CSV 解析 | `VERIFIED` |

> 后续设计文档（规划中）：[GLOSSARY_TARGET_ARCHITECTURE.md](../../planning/glossary/GLOSSARY_TARGET_ARCHITECTURE.md)、[GLOSSARY_DATA_MODEL.md](../../planning/glossary/GLOSSARY_DATA_MODEL.md)、[GLOSSARY_PROJECT_RELATIONSHIP.md](../../planning/glossary/GLOSSARY_PROJECT_RELATIONSHIP.md)、[GLOSSARY_MIGRATION_PLAN.md](../../planning/glossary/GLOSSARY_MIGRATION_PLAN.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN.md](../../planning/glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md)。本审计只陈述基线事实与影响判断；所有目标设计均为 `PROPOSED`，未获批准、未实施。
