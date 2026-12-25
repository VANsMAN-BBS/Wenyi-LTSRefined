# 术语表目标数据模型（GLOSSARY_DATA_MODEL）

> 状态：Stage 4 术语表专项数据设计（静态源码调查/架构设计；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；设计/迁移决策均为 `PROPOSED`（未获批准）

## 1. 设计原则

1. **库与项目解耦**：术语、义项、别名、笔记、审计、快照归属 `library_id`；项目只出现在 `glossary_project_link`、`glossary_project_override` 与快照的 `project_id` 字段中，不作为外键级联来源。`PROPOSED`
2. **当前模型兼容**：legacy `GlossaryTerm{source,target,reading,type,gender,aliases,first_chapter,note,status}` 可无损映射并还原（`models/glossary.py:37-47`，`VERIFIED`）；legacy `ok/conflict` 状态保留同名取值，避免兼容层做语义改写。
3. **不可变快照**：库发布与项目视图都是不可变、内容寻址（`digest`）的快照；运行任务固定 `snapshot_id + digest`，不随库更新变化。
4. **追加式审计**：任何影响库内容的变更在同一事务写 `glossary_audit_event` 并推进 `glossary_library.revision`；快照/关联/覆盖的变更也以事件记录（库级事件推进 revision，关联/覆盖事件不推进库 revision）。
5. **SQLite 与 PostgreSQL 同构**：同一逻辑 schema；SQLite 用 TEXT（UTC ISO-8601 时间）、INTEGER 0/1 布尔、TEXT JSON；PG 用 `TIMESTAMPTZ`、`BOOLEAN`、`JSONB`。部分唯一索引两种引擎都支持。`VERIFIED` 两引擎均已在基线使用（SQLite `sqlite.py:225-270`；PG `schema.sql:84-115`）。
6. **删除可恢复**：库/术语/义项软删除并保留墓碑；硬删除只在显式“清理”操作且满足保留期后执行；快照不因源删除而消失（保留到保留策略清理）。

## 2. 逻辑 ER 图

```mermaid
erDiagram
    GLOSSARY_LIBRARY ||--o{ GLOSSARY_TERM : contains
    GLOSSARY_LIBRARY ||--o{ GLOSSARY_SNAPSHOT : releases
    GLOSSARY_LIBRARY ||--o{ GLOSSARY_PROJECT_LINK : "linked by projects"
    GLOSSARY_LIBRARY ||--o{ GLOSSARY_PROJECT_OVERRIDE : "overridden in projects"
    GLOSSARY_LIBRARY ||--o{ GLOSSARY_CONFLICT : owns
    GLOSSARY_LIBRARY ||--o{ GLOSSARY_IMPORT_JOB : imports
    GLOSSARY_LIBRARY ||--o{ GLOSSARY_AUDIT_EVENT : audits
    GLOSSARY_TERM ||--o{ GLOSSARY_SENSE : "has senses"
    GLOSSARY_TERM ||--o{ GLOSSARY_ALIAS : "has aliases"
    GLOSSARY_TERM ||--o{ GLOSSARY_NOTE_FACT : "has facts"
    GLOSSARY_TERM ||--o| GLOSSARY_TERM_NOTE : "has editor note"
    GLOSSARY_TERM ||--o{ GLOSSARY_TERM_TAG : tagged
    GLOSSARY_TAG ||--o{ GLOSSARY_TERM_TAG : labels
    GLOSSARY_SNAPSHOT ||--|{ GLOSSARY_SNAPSHOT_TERM : freezes
    GLOSSARY_SNAPSHOT ||--o{ GLOSSARY_SNAPSHOT_CONFLICT : records
    GLOSSARY_PROJECT_LINK }o--|| GLOSSARY_SNAPSHOT : "pins (optional)"
    GLOSSARY_PROJECT_OVERRIDE }o--o| GLOSSARY_TERM : "targets (optional)"
    GLOSSARY_CONFLICT }o--o| GLOSSARY_TERM : "concerns"
    GLOSSARY_AUDIT_EVENT }o--o| GLOSSARY_TERM : "subject"

    GLOSSARY_LIBRARY {
        string library_id PK
        string name
        string source_lang
        string target_lang
        string status
        int revision
        string origin_kind
    }
    GLOSSARY_TERM {
        string term_id PK
        string library_id FK
        string source
        string source_key
        string reading
        string type
        string gender
        string status
        int position
        real confidence
        string provenance_kind
        string first_seen_project_id
        string deleted_at
    }
    GLOSSARY_SENSE {
        string sense_id PK
        string term_id FK
        string sense_key
        string target
        string status
        int is_default
        real confidence
    }
    GLOSSARY_ALIAS {
        string alias_id PK
        string term_id FK
        string alias
        string alias_key
    }
    GLOSSARY_NOTE_FACT {
        string fact_id PK
        string term_id FK
        string sense_id FK
        string text
        string status
        string corrects_fact_id
    }
    GLOSSARY_SNAPSHOT {
        string snapshot_id PK
        string kind
        string library_id FK
        int library_revision
        string project_id
        string digest
        int term_count
    }
    GLOSSARY_SNAPSHOT_TERM {
        string snapshot_id PK
        int position PK
        string term_id
        string library_id
        string source
        string target
        string status
        string origin
    }
    GLOSSARY_PROJECT_LINK {
        string project_id PK
        string library_id PK
        int priority
        int enabled
        string pin_policy
        string pinned_snapshot_id FK
    }
    GLOSSARY_PROJECT_OVERRIDE {
        string override_id PK
        string project_id
        string library_id FK
        string source_key
        string action
    }
    GLOSSARY_CONFLICT {
        string conflict_id PK
        string kind
        string library_id FK
        string project_id
        string source_key
        string status
        string resolution
    }
    GLOSSARY_IMPORT_JOB {
        string job_id PK
        string library_id FK
        string format
        string mode
        string status
        string input_digest
    }
```

> 说明：上图中有意省略 `GLOSSARY_TERM_NOTE`、`GLOSSARY_TAG`、`GLOSSARY_TERM_TAG`、`GLOSSARY_SNAPSHOT_CONFLICT`、`GLOSSARY_AUDIT_EVENT`、`GLOSSARY_SCHEMA_META` 的字段以控制图幅；它们的定义见 §3。关系以 §3 DDL 为准。

## 3. 表定义（SQLite DDL 草案；`PROPOSED`）

```sql
CREATE TABLE glossary_schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE glossary_library (
    library_id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    source_lang TEXT NOT NULL DEFAULT 'auto', target_lang TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','archived','deleted')),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision >= 1),
    origin_kind TEXT NOT NULL DEFAULT 'manual' CHECK (origin_kind IN ('manual','import','legacy_migration')),
    origin_ref TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    archived_at TEXT, deleted_at TEXT
);
CREATE INDEX ix_library_status ON glossary_library(status);

CREATE TABLE glossary_term (
    term_id TEXT PRIMARY KEY, library_id TEXT NOT NULL REFERENCES glossary_library(library_id),
    source TEXT NOT NULL CHECK (length(trim(source)) > 0), source_key TEXT NOT NULL,
    reading TEXT NOT NULL DEFAULT '', type TEXT NOT NULL DEFAULT 'term', gender TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'candidate' CHECK (status IN ('ok','candidate','conflict','deprecated','merged')),
    confidence REAL CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    provenance_kind TEXT NOT NULL DEFAULT 'manual'
        CHECK (provenance_kind IN ('manual','model_extract','import','legacy_migration','note_model')),
    provenance_ref TEXT NOT NULL DEFAULT '', first_seen_project_id TEXT, first_seen_chapter INTEGER,
    position INTEGER NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, deleted_at TEXT,
    merged_into_term_id TEXT REFERENCES glossary_term(term_id)
);
CREATE UNIQUE INDEX ux_term_active_source ON glossary_term(library_id, source_key)
    WHERE deleted_at IS NULL AND status <> 'merged';
CREATE UNIQUE INDEX ux_term_position ON glossary_term(library_id, position);
CREATE INDEX ix_term_library_status ON glossary_term(library_id, status);

CREATE TABLE glossary_sense (
    sense_id TEXT PRIMARY KEY, term_id TEXT NOT NULL REFERENCES glossary_term(term_id) ON DELETE CASCADE,
    sense_key TEXT NOT NULL, target TEXT NOT NULL CHECK (length(trim(target)) > 0),
    context_note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'ok' CHECK (status IN ('ok','candidate','conflict','deprecated')),
    confidence REAL CHECK (confidence IS NULL OR (confidence >= 0 AND confidence <= 1)),
    is_default INTEGER NOT NULL DEFAULT 0 CHECK (is_default IN (0,1)), position INTEGER NOT NULL DEFAULT 0,
    provenance_kind TEXT NOT NULL DEFAULT 'manual', provenance_ref TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE (term_id, sense_key), UNIQUE (term_id, target)
);
CREATE UNIQUE INDEX ux_sense_one_default ON glossary_sense(term_id)
    WHERE is_default = 1 AND status <> 'deprecated';

CREATE TABLE glossary_alias (
    alias_id TEXT PRIMARY KEY, term_id TEXT NOT NULL REFERENCES glossary_term(term_id) ON DELETE CASCADE,
    alias TEXT NOT NULL CHECK (length(trim(alias)) > 0), alias_key TEXT NOT NULL,
    origin TEXT NOT NULL DEFAULT 'manual' CHECK (origin IN ('manual','model_extract','import','legacy_migration')),
    created_at TEXT NOT NULL, UNIQUE (term_id, alias_key)
);
CREATE INDEX ix_alias_key ON glossary_alias(alias_key);

CREATE TABLE glossary_note_fact (
    fact_id TEXT PRIMARY KEY, term_id TEXT NOT NULL REFERENCES glossary_term(term_id) ON DELETE CASCADE,
    sense_id TEXT REFERENCES glossary_sense(sense_id) ON DELETE SET NULL, text TEXT NOT NULL,
    refs_json TEXT NOT NULL DEFAULT '[]', when_json TEXT NOT NULL DEFAULT '[]',
    corrects_fact_id TEXT REFERENCES glossary_note_fact(fact_id), reason TEXT,
    origin TEXT NOT NULL DEFAULT 'editor' CHECK (origin IN ('editor','model','legacy')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','superseded','rejected')),
    evidence_digest TEXT NOT NULL DEFAULT '', legacy_line_hash TEXT,
    created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT ''
);
CREATE INDEX ix_fact_term ON glossary_note_fact(term_id, status);

CREATE TABLE glossary_term_note (
    term_id TEXT PRIMARY KEY REFERENCES glossary_term(term_id) ON DELETE CASCADE,
    body TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL
);
CREATE TABLE glossary_tag (tag_id TEXT PRIMARY KEY, name TEXT NOT NULL UNIQUE, color TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL);
CREATE TABLE glossary_term_tag (
    term_id TEXT NOT NULL REFERENCES glossary_term(term_id) ON DELETE CASCADE,
    tag_id TEXT NOT NULL REFERENCES glossary_tag(tag_id) ON DELETE CASCADE,
    PRIMARY KEY (term_id, tag_id)
);

CREATE TABLE glossary_audit_event (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT, library_id TEXT NOT NULL, revision INTEGER NOT NULL,
    entity_kind TEXT NOT NULL CHECK (entity_kind IN ('library','term','sense','alias','note','conflict','snapshot','link','override','import')),
    entity_id TEXT NOT NULL, action TEXT NOT NULL, actor TEXT NOT NULL DEFAULT 'user',
    before_json TEXT, after_json TEXT, reason TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL
);
CREATE INDEX ix_audit_library_rev ON glossary_audit_event(library_id, revision);
CREATE INDEX ix_audit_entity ON glossary_audit_event(entity_kind, entity_id);

CREATE TABLE glossary_snapshot (
    snapshot_id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK (kind IN ('library_release','project_view')),
    library_id TEXT REFERENCES glossary_library(library_id), library_revision INTEGER, project_id TEXT,
    digest TEXT NOT NULL, label TEXT NOT NULL DEFAULT '', source_lang TEXT NOT NULL DEFAULT 'auto',
    target_lang TEXT NOT NULL DEFAULT '', term_count INTEGER NOT NULL CHECK (term_count >= 0),
    provenance_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT '',
    CHECK ((kind = 'library_release' AND library_id IS NOT NULL AND library_revision IS NOT NULL)
        OR (kind = 'project_view' AND project_id IS NOT NULL))
);
CREATE UNIQUE INDEX ux_release_per_revision ON glossary_snapshot(library_id, library_revision) WHERE kind = 'library_release';
CREATE INDEX ix_snapshot_digest ON glossary_snapshot(digest);
CREATE INDEX ix_snapshot_project ON glossary_snapshot(project_id, created_at);

CREATE TABLE glossary_snapshot_term (
    snapshot_id TEXT NOT NULL REFERENCES glossary_snapshot(snapshot_id) ON DELETE CASCADE,
    position INTEGER NOT NULL, term_id TEXT NOT NULL, library_id TEXT NOT NULL, sense_id TEXT,
    source TEXT NOT NULL, source_key TEXT NOT NULL, target TEXT NOT NULL, reading TEXT NOT NULL DEFAULT '',
    type TEXT NOT NULL, gender TEXT NOT NULL DEFAULT '', aliases_json TEXT NOT NULL DEFAULT '[]',
    note_guidance TEXT NOT NULL DEFAULT '', note_facts_json TEXT NOT NULL DEFAULT '[]', status TEXT NOT NULL,
    confidence REAL, provenance_json TEXT NOT NULL DEFAULT '{}',
    origin TEXT NOT NULL DEFAULT 'library' CHECK (origin IN ('library','override','project_add')),
    priority INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (snapshot_id, position), UNIQUE (snapshot_id, source_key)
);

CREATE TABLE glossary_snapshot_conflict (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    snapshot_id TEXT NOT NULL REFERENCES glossary_snapshot(snapshot_id) ON DELETE CASCADE,
    source_key TEXT NOT NULL, existing_ref_json TEXT NOT NULL, existing_target TEXT NOT NULL,
    proposed_ref_json TEXT NOT NULL, proposed_target TEXT NOT NULL,
    winner TEXT NOT NULL CHECK (winner IN ('existing','proposed')), reason TEXT NOT NULL DEFAULT ''
);
CREATE INDEX ix_snapshot_conflict ON glossary_snapshot_conflict(snapshot_id, source_key);

CREATE TABLE glossary_project_link (
    project_id TEXT NOT NULL, library_id TEXT NOT NULL REFERENCES glossary_library(library_id),
    priority INTEGER NOT NULL DEFAULT 100, enabled INTEGER NOT NULL DEFAULT 1 CHECK (enabled IN (0,1)),
    pin_policy TEXT NOT NULL DEFAULT 'follow' CHECK (pin_policy IN ('follow','pinned')),
    pinned_snapshot_id TEXT REFERENCES glossary_snapshot(snapshot_id),
    merge_policy TEXT NOT NULL DEFAULT 'priority' CHECK (merge_policy IN ('priority')),
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, created_by TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (project_id, library_id), CHECK (pin_policy <> 'pinned' OR pinned_snapshot_id IS NOT NULL)
);
CREATE INDEX ix_link_library ON glossary_project_link(library_id, enabled);

CREATE TABLE glossary_project_override (
    override_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, library_id TEXT REFERENCES glossary_library(library_id),
    source_key TEXT NOT NULL, source TEXT NOT NULL, action TEXT NOT NULL CHECK (action IN ('replace','suppress','add')),
    sense_key TEXT NOT NULL DEFAULT '', target TEXT NOT NULL DEFAULT '', reading TEXT NOT NULL DEFAULT '',
    type TEXT NOT NULL DEFAULT 'term', aliases_json TEXT NOT NULL DEFAULT '[]', note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    CHECK ((action = 'add' AND library_id IS NULL) OR (action IN ('replace','suppress') AND library_id IS NOT NULL))
);
CREATE UNIQUE INDEX ux_override_library ON glossary_project_override(project_id, library_id, source_key, sense_key)
    WHERE library_id IS NOT NULL;
CREATE UNIQUE INDEX ux_override_project_add ON glossary_project_override(project_id, source_key) WHERE action = 'add';

CREATE TABLE glossary_conflict (
    conflict_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL CHECK (kind IN ('library_candidate','cross_library','project_override','note')),
    library_id TEXT REFERENCES glossary_library(library_id), project_id TEXT, source_key TEXT NOT NULL,
    term_id TEXT REFERENCES glossary_term(term_id), sense_id TEXT REFERENCES glossary_sense(sense_id),
    existing_target TEXT, proposed_target TEXT, existing_ref_json TEXT NOT NULL DEFAULT '{}',
    proposed_ref_json TEXT NOT NULL DEFAULT '{}', chapter INTEGER, evidence_digest TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved','dismissed','superseded')),
    resolution TEXT CHECK (resolution IN ('keep_existing','accept_proposed','custom','defer')),
    resolved_target TEXT, resolved_by TEXT, resolved_at TEXT, resolution_note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE UNIQUE INDEX ux_conflict_open_candidate
    ON glossary_conflict(library_id, source_key, existing_target, proposed_target)
    WHERE status = 'open' AND kind = 'library_candidate';
CREATE INDEX ix_conflict_library_status ON glossary_conflict(library_id, status);
CREATE INDEX ix_conflict_project_status ON glossary_conflict(project_id, status);

CREATE TABLE glossary_import_job (
    job_id TEXT PRIMARY KEY, library_id TEXT REFERENCES glossary_library(library_id),
    format TEXT NOT NULL CHECK (format IN ('json','csv')),
    mode TEXT NOT NULL CHECK (mode IN ('merge','replace','create_library')),
    dry_run INTEGER NOT NULL DEFAULT 0 CHECK (dry_run IN (0,1)),
    status TEXT NOT NULL CHECK (status IN ('pending','running','done','failed','cancelled')),
    input_digest TEXT NOT NULL, stats_json TEXT NOT NULL DEFAULT '{}', report_json TEXT NOT NULL DEFAULT '{}',
    error TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, finished_at TEXT
);
```

**PostgreSQL 对应物（`PROPOSED`）**：表名可沿用 `glossary_library`、`glossary_term` 等（与 legacy `glossary`/`term_conflicts` 不重名）；`TEXT` 保留，`INTEGER` 可改 `BIGINT`，`REAL` → `DOUBLE PRECISION`，0/1 → `BOOLEAN`，`*_json` → `JSONB`，时间 → `TIMESTAMPTZ`；`AUTOINCREMENT` → `BIGSERIAL`/identity；部分唯一索引语法一致。legacy 表 `glossary`/`term_conflicts` 迁移后保留只读并从新写入路径摘除，最终由单独迁移删除（见迁移计划）。

## 4. ID、身份与唯一性规则

| 规则 | 定义 | 标记 |
| --- | --- | --- |
| `library_id` | 应用生成的不透明 ID（推荐 UUIDv7/ULID 风格的 `glb_<26位>` 文本）；导出/导入保持同一 ID，导入到已有同名 ID 库时由调用方选择“合并/另建新 ID”；绝不使用名称或项目路径作为 ID | `PROPOSED` |
| `term_id` / `sense_id` / `alias_id` / `fact_id` / `override_id` / `conflict_id` | 不透明稳定 ID（前缀区分实体，如 `trm_`、`sns_`、`als_`、`fct_`、`ovr_`、`cfl_`、`snp_`）；永不因拼写修改而变化，保证快照、审计、覆盖可追溯 | `PROPOSED` |
| `source_key` | `unicodedata.normalize("NFKC", source).casefold().strip()`（与现有 `_match_text` 去掉注音标记后的规范化一致，但不剥离 `〘〙` 以保持“身份=可见拼写”；是否剥离见开放问题）；同一库内 active 术语的 `source_key` 唯一 | `PROPOSED`，纯函数见 `store.py:84-94`（`VERIFIED` 现状） |
| `alias_key` | 同 `source_key` 规则作用于 `alias`；同一术语内唯一；不同术语可共享别名（匹配与 `trusted_match_sources` 的既有规则处理） | `PROPOSED` |
| 多义项 | 一个 `term` 可有多条 `sense`：`sense_key ∈ {default, 自定义标签, 来源标识}`；同一 term 至多一个未废弃默认 sense（部分唯一索引）；`(term_id,target)` 唯一避免重复义项 | `PROPOSED` |
| legacy 身份映射 | legacy 的 `source` 直接作为 `source`，`source_key` 由规范化生成；若同一库内迁移时出现 `Alice`/`alice` 两个 legacy source，则保留两条 term（不同 `source_key` 不冲突；`casefold` 后相同则第二条记冲突/合并候选），不自动合并 | `PROPOSED` |
| 位置 `position` | 库内单调递增整数，创建时取 `max(position)+1`；编辑不改变位置；删除留空不复用；快照按各库 `position` 排序 | `PROPOSED` |

## 5. 版本、时间、审计与 confidence

- **时间**：新表统一 UTC ISO-8601 文本（SQLite）/ `TIMESTAMPTZ`（PG）；legacy `REAL` epoch 迁移时转换并保留原 `updated_at`（`store.py:61`、`schema.sql:96`，`VERIFIED`）。
- **库 revision**：每次库内容变更 +1；`glossary_audit_event.revision` 记录变更后的值；`expected_revision` 用于乐观并发。快照记录 `library_revision`，因此“库 → 发布快照”可追溯。
- **审计内容**：`before_json/after_json` 只保存变更实体快照（不含密钥/凭据；`provenance_ref` 不写绝对路径）；`actor` 取值 `user`、`model:glossary.extract`、`model:glossary.note`、`system:migration`、`import:<job_id>`、`system:snapshot`。
- **provenance**：术语/义项级 `provenance_kind + provenance_ref`；快照行 `provenance_json` 记录 `{library_id, library_revision, sense_id, source_snapshot_id, origin_project_id?}`；候选冲突 `proposed_ref_json` 记录 `{project_id, chapter, evidence_digest, source_kind}`（`project_id` 仅作历史出处，不是外键，项目删除后仍保留字符串标识）。
- **confidence**：0–1 浮点，可空（`NULL` 表示未评估）；人工确认默认 `NULL` 或 1.0 由服务层约定（`PROPOSED`：人工=1.0，模型抽取由调用方给值或留空，导入按文件）；不把 `confidence` 自动当作合并优先级的唯一依据，优先级由 link/override 决定。
- **status 语义**：term：`candidate`（候选，默认不进入无确认策略的快照）→ `ok`（确认）→ `conflict`（存在未决冲突）→ `deprecated`/`merged`；sense：`ok/candidate/conflict/deprecated`。快照默认只纳入 `ok` 义项与 `ok` 术语（`include_candidates` 作为快照构建选项，默认 `false`）。legacy 迁移时 `status='ok'` 保持 `ok`、`conflict` 保持 `conflict`，保证视图一致。`PROPOSED`

## 6. 删除、归档、合并与拆分语义

| 操作 | 语义 | 级联/保留 | 标记 |
| --- | --- | --- | --- |
| 归档库（`archive_library`） | `status='archived'`，`archived_at` 置位；仍可读、可导出、可被已有 link 使用（默认不参与新快照，除非 link 显式允许） | 不删任何行；审计事件 | `PROPOSED` |
| 删除库（`delete_library`） | 两步：必须先 `archive`；有任一 `glossary_project_link`（含 disabled）时拒绝删除并返回冲突错误，除非显式 `force=true` 先原子解除全部 link 并把受影响项目视图标脏；随后写墓碑（`status='deleted'` + `deleted_at`） | 快照保留；term/sense/alias 软删；物理清理仅由保留策略执行 | `PROPOSED` |
| 解除项目关联（`detach`） | 删除 `glossary_project_link` 行与该项目对该库的 overrides（或保留 overrides 标记 orphan，建议删除并写审计）；不影响库 | 现有快照保留供历史任务读取 | `PROPOSED` |
| 删除项目 | 项目侧调用方尽力调用 `detach_all(project_id)` 并删除 pin 工件；若绕过（崩溃/离线删除），link/override/pin 成为**无害孤儿**（库仍存活），由 `prune_orphan_links` 在 Web 以 `projects` 表存在性检查清理，在本地由项目登记表检查 | 库、审计、快照、first_seen_project_id 字符串全部保留 | `PROPOSED` |
| 删除术语（软删） | `deleted_at` 置位、`status` 不变或置 `deprecated`；`source_key` 唯一约束释放，可重新创建同名术语（新 `term_id`）；审计记录 | 历史快照保持原样；link/override 以 `source_key` 指向的覆盖会成为孤儿提示，需清理或重新绑定 | `PROPOSED` |
| 硬清理术语 | 仅对软删超过保留期且未被任一保留快照引用的术语；`ON DELETE CASCADE` 清理 sense/alias/facts/note/tags | 快照行保存的是拷贝，不依赖 FK | `PROPOSED` |
| 合并术语（`merge_terms(source_term, target_term)`） | 同一事务：`source` 的 active sense 按 target 去重（相同 target 合并 provenance，不同 target 转 target 的非默认 sense 或产生 `conflict`）、别名并入、facts 迁移并重写 `corrects` 链引用、target 位置保留、source 置 `status='merged'`, `merged_into_term_id=target`, `deleted_at` 置位；审计 `term.merged`；冲突/overrides 以 `source_key` 重定向记录 | 不可用于跨库合并（跨库通过 link/优先级或显式复制） | `PROPOSED` |
| 拆分术语（`split_term(term, new_source/target/sense)`） | 同一事务：为拆分出的义项创建新 sense 或新 term（新 ID、末尾 position 或显式 position），迁移对应 facts/aliases；审计 `term.split`；提示用户检查引用旧 ID 的冲突 | 不影响历史快照 | `PROPOSED` |

## 7. 事务与并发

1. **写事务边界**：每个应用服务方法 = 一个 catalog 事务（SQLite `BEGIN IMMEDIATE`；PG 事务 + 锁）。单事务内完成实体写入、审计事件、`revision` 递增、冲突开/关、快照生成。
2. **原子冲突解决**（`resolve_conflict`）：读冲突（`open` 校验）→ 按 `resolution` 计算目标 → 更新/新增 sense 并重算 `is_default` → 更新 term 状态（无剩余 open 冲突时 `conflict → ok`）→ 仅把本次决策关联的冲突置 `resolved`（同源其他未决冲突保留为 `superseded` 或保持 `open`，由参数 `close_related` 明确决定，默认仅关闭本次冲突）→ 写审计 `conflict.resolved` → `revision += 1`。`PROPOSED`
3. **乐观并发**：`update_term`/`update_library`/`set_link`/`set_override` 接受 `expected_revision`（或 `expected_updated_at`）；不匹配抛 `GlossaryVersionConflict`，不覆盖。导入批次按 `input_digest` 幂等，重复提交返回同一 `job_id` 结果。
4. **快照生成并发**：同一项目并发构建视图快照时，以 `(project_id, inputs_digest)` 幂等：若已存在相同 `provenance_json` 输入摘要的 `project_view` 快照则复用其 `snapshot_id`；否则在单写事务内创建。`inputs_digest` 由参与库 revision、link 配置、override 集合规范化计算。
5. **锁顺序**：不跨 catalog 与项目库持有锁；先完成 catalog 事务（生成快照），再写项目 pin 工件；失败重试从“确保快照存在”重新开始。

## 8. 快照与 task pin 存储

- **库发布快照**：`glossary_snapshot(kind='library_release')` + `glossary_snapshot_term`（行 `origin='library'`、`priority=0`）；`glossary_snapshot_term` 行内容为自包含拷贝（source/target/aliases/note_guidance/note_facts/provenance），不依赖 term 是否仍存在。
- **项目视图快照**：`kind='project_view'`，`provenance_json` 记录 `{inputs_digest, links:[{library_id, priority, snapshot_id|library_revision}], overrides_revision}`；行内 `origin ∈ library|override|project_add`；合并中的落选候选写入 `glossary_snapshot_conflict`。
- **digest 规范**：对快照头（`kind, source_lang, target_lang`）与按 `position` 排序的行（`source, target, reading, type, gender, aliases 有序, note_guidance, status, origin`）做 UTF-8 JSON（键排序、无多余空白）后 SHA-256。`PROPOSED`；实现时在数据模型测试中固定 golden 向量。
- **task pin**：不属于 catalog，存项目侧 `ArtifactStorage` 工件 `glossary/pins/<task_id>.json`：`{schema_version, task_id, project_id, snapshot_id, digest, pinned_at, pin_policy, renderer_version, inputs_digest}`；任务从此记录读取快照。`glossary/pins/index.json` 可选用于列出 pin；清理策略按任务保留期。`PROPOSED`
- **渲染器版本**：`renderer_version` 存在 pin 中（不进快照数据），使同一快照在渲染器升级后可识别缓存身份变化；legacy 渲染器版本固定为 `legacy-1`。

## 9. 多语言与多义词

- 库级 `source_lang`/`target_lang` 描述库的适用范围；项目 link 时可校验与项目语言对是否一致（不一致默认警告，可强制）。`auto` 表示不限定。`PROPOSED`
- `reading` 存在 term（读音属于词形）；渲染条件改为“快照 `source_lang` 匹配读音语言且 renderer_version 支持”，legacy 渲染器继续只对 `ja` 输出 `Pronunciation`（`rendering.py:29`，`VERIFIED`）。
- 多义词：`sense.context_note` 提供短语境提示；`sense_key` 供稳定引用（默认 `default`；迁移时 legacy 单 target 一律 `default`）；快照构建默认只选 default sense，项目 override 可用 `sense_key` 精确选择其他义项；渲染 legacy 格式时多义项非默认 sense 不进入旧格式提示（需新 renderer_version 才显示语境提示）。`PROPOSED`
- 笔记：term 级 facts/note 对全部 sense 生效；`sense_id` 非空的 fact 仅对该义项生效；`note_guidance` 在快照生成时按 legacy `guidance(note, source)` 规则预渲染（facts 顺序、editor 行在前），并同时保存结构化 facts 供 Review 证据工具读取。`PROPOSED`

## 10. 跨后端持久化与“共享库 vs 每库一 DB”

| 维度 | 方案 1：共享 catalog（推荐） | 方案 2：每库一个 SQLite 文件 |
| --- | --- | --- |
| 结构 | 每 profile（CLI `state_dir`、Desktop `workspace`、Web PG 库）一个 catalog，含全部库、link、override、快照、审计 | 每个库独立文件；另设索引 DB 存 link/快照 |
| 跨库操作 | 单事务：改库、开/关冲突、生成合并快照、关联 | 需跨文件 ATTACH/两阶段补偿，快照与 link 容易不一致 |
| 查询 | “项目可用库”“用某库的项目”直接 SQL/JOIN | 需聚合多个文件或维护冗余索引 |
| 备份 | 备份一个文件/一次 `pg_dump` | 备份目录 + 一致性停写或快照协调 |
| 可移植/分享 | 通过库级导出文件（JSON/归档）交换 | 直接复制单文件（但 link/快照不随文件走） |
| 损坏影响 | 全部库受影响（靠备份/校验/导出缓解） | 单库损坏隔离 |
| 实现成本 | 低：复用现有 SQLite/PG 适配模式 | 中-高：多文件连接管理、迁移、GC |

**推荐方案 1（`PROPOSED`）**：单用户本地优先、库数量与术语体量预计有限、最看重事务一致性与实现简单；库级可移植性通过显式导出/导入满足。若未来单库规模大到需要独立分发/独立损坏域，再评估把某库导出为独立文件；不改变 ID 与快照模型。

**跨后端独立性说明**：库的持久性只依赖 catalog 文件/PG 表与备份，不依赖任何项目目录、项目库或 `manifest.json`；Web 中 `glossary_project_link.project_id` **不建** `REFERENCES projects(id) ON DELETE CASCADE` 外键（与 legacy `glossary` 表不同，见 `schema.sql:84-98`），以确保删除项目行不会级联删除关联配置之外的东西；关联行由项目删除服务显式清理。本地后端中 link 的 `project_id` 是项目自身稳定标识（Desktop `pid`、CLI 在 `glossary/project.json` 中生成的 ID），catalog 不记录项目目录的绝对路径。`PROPOSED`

## 11. 增长、归档与开放问题

- **增长来源**：审计事件（每次编辑数行）、快照行（每次发布/每次任务视图构建一份）、导入任务报告；术语本体增长通常远小于前两者。`INFERRED`（未测实际数据）。
- **保留策略（`PROPOSED`，默认值待批准）**：库审计默认永久保留（可导出）；`project_view` 快照保留最近 N 个或 M 天（N/M 由配置决定，默认建议保留所有被任务 pin 引用的快照 + 最近 20 个未被引用的视图快照）；`library_release` 默认永久保留，除非显式 prune；导入任务报告保留最近 100 个。清理前检查 pin 引用（本地读项目 pin 索引，Web 查 artifacts/pin 表）。容量与清理耗时需基准。

**开放问题（`UNKNOWN`）**

1. `source_key` 是否应剥离 `〘…〙` 注音标记（当前匹配函数剥离，但存储 source 不含标记的可能性高，需数据调查）。
2. 墓碑库与软删术语的物理清理保留期（默认建议 30 天）及是否允许管理员立即硬清理，待 ADR 确认。
3. `project_view` 快照的输入摘要是否需要把 renderer 选项（是否含候选、note 策略）计入 `inputs_digest`；建议计入，但会增加快照数量。
4. 标签是否参与快照筛选（默认不参与，只用于管理筛选）。
5. 多义项的“语境标签”是否需要受控词表/与项目对象上下文（object contexts）联动；当前仅保留自由文本 `context_note` 与 `sense_key`。

> 关联文档：[GLOSSARY_TARGET_ARCHITECTURE.md](./GLOSSARY_TARGET_ARCHITECTURE.md)、[GLOSSARY_PROJECT_RELATIONSHIP.md](./GLOSSARY_PROJECT_RELATIONSHIP.md)、[GLOSSARY_MIGRATION_PLAN.md](./GLOSSARY_MIGRATION_PLAN.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN.md](./GLOSSARY_API_AND_INTERFACE_DESIGN.md)、[GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)、Stage 3 [DATA_MODEL.md](../../knowledge/data-model/DATA_MODEL.md)、[ER_DIAGRAM.md](../../knowledge/data-model/ER_DIAGRAM.md)、[TERMINOLOGY_SYSTEM.md](../../knowledge/translation/TERMINOLOGY_SYSTEM.md)，以及规划中的 [ARCHITECTURE_DECISION_RECORDS.md](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)、[TESTING_AND_BENCHMARK_STRATEGY.md](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)。
