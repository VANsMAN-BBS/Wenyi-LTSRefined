# Wenyi ER 图与实体关系

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

## 0. 读图约定

- 三张 Mermaid `erDiagram`：**1) Web PostgreSQL 物理 schema**；**2) 跨后端概念实体模型**（PG 表/列、SQLite artifact、File 文件逻辑映射）；**3) Desktop catalog ↔ 每项目 SQLite ↔ 工作区对象**。
- `||--o{` = 一必须对多可选；`|o--o{` = 零或一对多；`||..o{`/`|o..o{`/`}o..o{` = **逻辑关系，数据库无 FK**（标签注明 `logical_no_fk`）。`VERIFIED`：关系/约束来自 DDL 与代码；`INFERRED`：跨后端概念等价性由服务层维护，无 DB 约束。
- `ER_DIAGRAM` 表达 **数据关系**，不表达状态时序（见 `STATE_MACHINE.md`）和写入先后（见 `DATA_FLOW.md`）。图中属性块只列关键字段，完整字段见 `DATA_MODEL.md`。
- 只使用基础 ER 语法：实体名 `[A-Z_][A-Z0-9_]*`，单 token 类型，标签/注释用双引号；没有反引号/尖括号。**未运行 Mermaid 渲染器做验证**。

---

## 1. Web PostgreSQL 物理 schema

来源：`apps/api/wenyi_api/db/schema.sql:2-191`；最终 schema = v1 + v2（drop `chapters.review_status`）+ v3 partial indexes（`db/migrations.py:38-56`）。

```mermaid
erDiagram
    %% Web PostgreSQL physical schema after migrations v1-v3
    PROJECTS ||--o{ CHAPTERS : "contains, FK cascade"
    CHAPTERS ||--o{ SEGMENTS : "contains by project_id+seq, composite FK cascade"
    CHAPTERS ||--o{ SEGMENT_REVISIONS : "records by project_id+seq, composite FK cascade"
    PROJECTS ||--o{ GLOSSARY : "owns, FK cascade"
    PROJECTS ||--o{ TERM_CONFLICTS : "owns, FK cascade"
    PROJECTS ||--o{ ARTIFACTS : "owns, FK cascade"
    PROJECTS ||--o{ ARTIFACT_EVENTS : "owns, FK cascade"
    PROJECTS ||--o{ EVENTS : "owns, FK cascade"
    PROJECTS ||--o{ EXPORTS : "owns, FK cascade"
    PROJECTS ||--o{ JOBS : "owns, FK cascade"
    PROJECTS |o--o{ CONFIGURATION_BACKUPS : "project_id nullable, FK cascade"
    EXPORTS |o..o{ JOBS : "logical params.export_id, logical_no_fk"

    PROJECTS {
        text id PK
        text status
        text source_sha256 "64 hex or null"
        text initialization_sha256 "64 hex or null"
        bool initialized
        jsonb config
        jsonb strategy
        jsonb manifest
        jsonb analysis
        jsonb usage
    }
    CHAPTERS {
        text project_id PK "FK projects.id"
        int seq PK
        text status "pending/done"
        jsonb manifest_entry
        jsonb meta
    }
    SEGMENTS {
        text project_id PK "FK chapters"
        int chapter_seq PK "FK chapters"
        int seg_seq PK
        text target "null means untranslated"
        text kind "text/heading"
        jsonb meta
    }
    SEGMENT_REVISIONS {
        bigint id PK
        text project_id "FK chapters"
        int chapter_seq "FK chapters"
        int seg_seq
        text kind
    }
    GLOSSARY {
        bigint insertion_id
        text project_id PK "FK projects.id"
        text source PK
        text target
        text status "ok/conflict"
        jsonb aliases
    }
    TERM_CONFLICTS {
        bigint id PK
        text project_id "FK projects.id"
        text source
        text existing_target
        text proposed_target
        bool resolved
    }
    ARTIFACTS {
        text project_id PK "FK projects.id"
        text key PK
        jsonb value
    }
    ARTIFACT_EVENTS {
        bigint id PK
        text project_id "FK projects.id"
        text key
        jsonb payload
    }
    EVENTS {
        bigint id PK
        text project_id "FK projects.id"
        text type
        jsonb payload
    }
    EXPORTS {
        bigint id PK
        text project_id "FK projects.id"
        text format
        jsonb options
        text status "pending/running/done/error/deleting"
        text path
        bigint size
    }
    JOBS {
        bigint id PK
        text project_id "FK projects.id"
        text kind
        text status "queued/running/paused/interrupted/error/done"
        text arq_job_id "not unique in PG"
        text run_id "not unique in PG"
        jsonb params
        jsonb result
    }
    APPLICATION_SETTINGS {
        int id PK "check id=1"
        jsonb document
        text default_template
        int revision
    }
    CONFIGURATION_BACKUPS {
        bigint id PK
        text project_id "nullable FK projects.id"
        jsonb document
        jsonb removed
    }
    STRATEGY_TEMPLATES {
        bigint id PK
        text name "unique"
        jsonb definition
        bool builtin
    }
```

### 1.1 每条 PostgreSQL 关系

| 关系 | 约束/含义 | 备注 |
|---|---|---|
| `PROJECTS → CHAPTERS` | `chapters.project_id REFERENCES projects(id) ON DELETE CASCADE`；PK `(project_id, seq)` | 章索引 `seq` 0 基；删除项目级联删除章。 |
| `CHAPTERS → SEGMENTS` | `(project_id, chapter_seq) REFERENCES chapters(project_id, seq) ON DELETE CASCADE`；PK `(project_id,chapter_seq,seg_seq)` | 无孤立段；删章删段；段序号为章内稳定身份。 |
| `CHAPTERS → SEGMENT_REVISIONS` | 同样的复合 FK + cascade | 不以 `segments` 为 FK：删单段不删历史；但 `load_history` 先查当前段，缺段即抛错（`segment_history.py:52-58`），所以删段后的历史实际查不到。 |
| `PROJECTS → GLOSSARY / TERM_CONFLICTS / ARTIFACTS / ARTIFACT_EVENTS / EVENTS / EXPORTS / JOBS` | 全部 `project_id REFERENCES projects(id) ON DELETE CASCADE` | 项目删除由 DB 清行；外部文件/导出目录不自动清（`adapters.remove_project` 先 rmtree 再删行）。 |
| `PROJECTS → CONFIGURATION_BACKUPS` | 可空 FK + cascade；`project_id IS NULL` 表示全局设置备份 | 全局备份不随项目删除；项目备份随项目删除。 |
| `EXPORTS .. JOBS` | **无 FK**。export job 通过 `jobs.params.export_id`（JSONB 整数）+ `kind='export'` 逻辑绑定；`export_transition` 用同项目 export 与 owner job 行校验（`ports/exports.py:34-56`） | `persisted_export_id` 只接受正 `int`；手工改 DB/params 可破坏关联但不会获得发布权限；`jobs.params` 还可含 `config_snapshot`、`export_source`。 |
| `APPLICATION_SETTINGS` | `id INTEGER PRIMARY KEY CHECK(id=1)`；无项目 FK | 单行全局；rebuild/保存/加载直接 SQL。 |
| `STRATEGY_TEMPLATES` | `name UNIQUE`；无 FK | 内置模板也可由 `wenyi_backend.strategies` 常量生成；DB 表作为模板存储保留。 |
| `SEGMENTS/CHAPTERS` JSON 与列 | `projects.manifest` 内 `chapters[]` 是历史副本；读取以 `chapters` 表补全/覆盖（`storage_pg.py:282-319`） | 查 `projects.manifest` 不能当作章节最新状态。 |
| `projects.usage/analysis/annotation_contexts` | 是独立 JSONB 列，不是 `artifacts` 行；`usage.json` 的读写特例映射到 `projects.usage`（`storage_pg.py:610-645`） | `list_artifacts` 不包含 `usage.json`；备份/迁移要注意列而非单表 artifacts。 |
| 查询索引（非关系） | `segment_revisions(project_id,chapter_seq,seg_seq,id DESC)`；`glossary` insertion + `COLLATE "C"` + GIN trgm；`term_conflicts(project_id,resolved,id)`；`events` project/time、project/type、partial manual edits；`exports(project_id,status,id DESC)`；`jobs` project/time、arq、status/updated + v3 partial active/workflow/export owner；`artifact_events(project_id,key,id)`；`configuration_backups` 无项目索引 | 完整 DDL 在 `schema.sql:82-191`；v3 partial indexes 在 migrations。GIN trgm 当前不被 `q` 术语分页的 Python 流式搜索使用（`storage_pg.py:825-848`）。 |
| 最终 schema 差异 | baseline 仍 `CREATE TABLE chapters (... review_status ...)`，migration v2 再 drop | 直接只跑 `schema.sql` 会得到含旧列的未版本化 schema；应始终走 `run_migrations`。 |

额外事实：PG `jobs.arq_job_id`/`run_id` **无 UNIQUE**；`get_job_by_arq_id` 用 `ORDER BY id DESC LIMIT 1`（`dal.py:330-336`）；Desktop catalog 对这两列有 UNIQUE（见 §3）。`VERIFIED`。

---

## 2. 跨后端概念实体模型

同一逻辑实体在三后端的落点：PG 规范化表/JSONB，Desktop `state.sqlite3` 的 artifacts 表 + 专用 glossary/stats 表，File 文件。图里只画关系与少量关键字段；属性列完整清单见 `DATA_MODEL.md`。

```mermaid
erDiagram
    %% Conceptual cross-backend model; dashed edges have no database foreign key
    PROJECT ||--o{ CHAPTER : "owns"
    CHAPTER ||--o{ SEGMENT : "contains"
    SEGMENT ||--o{ SEGMENT_REVISION : "changed_by"
    PROJECT ||--o{ GLOSSARY_TERM : "defines"
    GLOSSARY_TERM ||--o{ TERM_CONFLICT : "raises"
    PROJECT ||--o{ JOB : "schedules"
    PROJECT ||--o{ EXPORT : "produces"
    EXPORT |o..o{ JOB : "params.export_id logical_no_fk"
    PROJECT ||--o{ ARTIFACT : "stores"
    ARTIFACT ||--o{ ARTIFACT_RECORD : "appends"
    PROJECT ||--o{ EVENT : "logs"
    PROJECT ||--o| USAGE_LEDGER : "book usage"
    PROJECT ||--o{ LANGUAGE_POLICY : "pins policy"
    LANGUAGE_POLICY ||..o{ POLICY_CHECKPOINT : "hash path ref logical_no_fk"
    PROJECT ||..o{ REVIEW_RUN : "artifact prefix reviews/id logical_no_fk"
    REVIEW_RUN ||--o{ REVIEW_ROUND : "rounds"
    REVIEW_RUN ||--o{ REVIEW_ISSUE : "issues"
    REVIEW_RUN ||--o| AUTOFIX_INDEX : "autofix index"
    AUTOFIX_INDEX ||--o{ AUTOFIX_RECORD : "records"
    AUTOFIX_INDEX ||--o{ AUTOFIX_LOCATION : "locations"
    SEGMENT ||..o{ AUTOFIX_LOCATION : "chapter and text index logical_no_fk"
    ARTIFACT ||..o{ PRECISION_BATCH : "prefix precision logical_no_fk"
    PRECISION_BATCH ||--o{ PRECISION_CALL : "calls"
    PRECISION_BATCH ||--o{ PRECISION_DRAFT : "drafts"
    PRECISION_BATCH ||--o| PRECISION_PUBLICATION : "publication"
    ARTIFACT ||..o{ WORKSPACE : "prefix workspaces logical_no_fk"
    WORKSPACE ||--o{ REVISION : "append_only"
    WORKSPACE ||--|| WORKSPACE_BASE : "revision0 baseline"
    REVISION }o..o{ WORKSPACE_OBJECT : "result ref logical_no_fk"
    REVISION ||--o{ EDIT_OPERATION : "operations"
    WORKSPACE ||..o{ PUBLICATION : "workspace or undo logical_no_fk"
    PUBLICATION ||--o{ PUBLICATION_IMAGE : "images"
    SEGMENT ||..o{ PUBLICATION_IMAGE : "segment:ci:si logical_no_fk"

    REVIEW_RUN {
        string review_id
        string status "running/completed/interrupted/failed"
        string termination
        string reviewed_content_digest
    }
    AUTOFIX_INDEX {
        string status "applying/completed/partial"
        string review_id
        jsonb inference
    }
    PRECISION_BATCH {
        string key "precision/chapters/... fingerprint"
        string fingerprint
    }
    WORKSPACE {
        string id "32 hex"
        string source_sha256
    }
    WORKSPACE_OBJECT {
        string ref "sha256, filename"
        jsonb value
    }
    REVISION {
        string workspace
        int revision
        string summary
        string result "object ref or null"
        string run
    }
    PUBLICATION {
        string id "sha256 of record"
        string workspace "nullable for undo"
        int revision "nullable for undo"
        string undo "nullable"
        jsonb images "before/after images"
    }
```

### 2.1 概念关系与三后端落点

| 概念关系 | PG | Desktop SQLite | File | 约束强度/差异 |
|---|---|---|---|---|
| `PROJECT → CHAPTER → SEGMENT` | `projects/chapters/segments` 表 | `manifest` + `chapters/ch*.json` artifacts；`chapter_statistics`/`reader_*` 派生 | `manifest.json` + `chapters/ch*.json` | PG FK 强；SQLite/File 靠 key+manifest，缺章行为不同（`KeyError` vs `FileNotFoundError`） |
| `SEGMENT → SEGMENT_REVISION` | `segment_revisions` 表 | 同表（FK artifact，按 `chapter_index/segment_index`） | **无表/无 `load_segment_history` 实现** | FileStorage 不提供段历史（`protocol.py` 无历史方法）；Web/Desktop 才有 |
| `PROJECT → GLOSSARY_TERM → TERM_CONFLICT` | 两表带 `project_id` | 每项目 `glossary/term_conflicts` 表（库即项目） | `glossary.db` 同两表 | 一个项目一个 glossary 库/表；PG 以 insertion_id、SQLite/File 以 rowid 保持插入顺序；冲突保留旧译 |
| `PROJECT → JOB` | `jobs` 表 | catalog `jobs` 表（JSON 文档） | 无 job catalog | Job 仅 Web/Desktop；PG 无 `run_id/arq_job_id` UNIQUE，Desktop 有 |
| `PROJECT → EXPORT` | `exports` 表 | catalog `exports` 表 | 无 export store | 文件产物在 FS，行在 DB，清理不是跨存储事务 |
| `EXPORT ↔ JOB` | `jobs.params.export_id`（JSONB）+ `kind`；无 FK | `json_extract(document,'$.params.export_id')`；无 FK | 无 | 靠 `export_transition` owner rows + `persisted_export_id` 防错配；非数据库约束 |
| `PROJECT → ARTIFACT → ARTIFACT_RECORD` | `artifacts` / `artifact_events` | `artifacts` / `artifact_records` | 文件 + JSONL/文件 | 键空间扁平无 schema；artifact_records 在 File 是 JSONL 追加；PG 无 key 外键（artifact_events 的 key 不 FK artifacts） |
| `PROJECT → EVENT` | `events` 表（BIGSERIAL PK, JSONB payload） | `artifact_records` 中 key=`events.jsonl`（append_artifact_record） | `events.jsonl` | 事件追加；PG 事件 id 与 File `seq` 不同；时间格式不同（PG timestamptz，File 本地 offset ISO，SQLite UTC ISO） |
| `PROJECT → USAGE_LEDGER` | `projects.usage`（书）+ `artifacts`（review usage） | artifacts 中 `usage.json` 等 | 文件 | `usage.json` 为协议特例：PG 落列，非 artifacts；`usage-pending` 是二阶段 journal |
| `PROJECT → LANGUAGE_POLICY → POLICY_CHECKPOINT` | artifacts 中 `language-policies/<fp>.json` 与 `checkpoint.json` | 同 | 同 | 逻辑引用：checkpoint 通过 artifact key（路径）指向不可变 plan；无 FK；`verify_plan_artifact` 校验版本 |
| `PROJECT .. REVIEW_RUN` | artifacts 前缀 `reviews/<rid>/` | 同 | 目录 `reviews/review-*/` | `review_id` 时间戳+后缀；目录/键前缀即关联；`review_id` 不是项目表列 |
| `REVIEW_RUN → REVIEW_ROUND / REVIEW_ISSUE` | round 是 JSON；issue 是 result/chunks/round 内 dict（`issue_id`,`issue_key`） | 同 | 同 | 嵌套对象非独立表；无 DB CHECK；`issue_id` 轮内临时，`issue_key` 跨轮稳定 |
| `REVIEW_RUN → AUTOFIX_INDEX → RECORD/LOCATION` | `reviews/<rid>/autofix/index.json` 单 JSON | 同 | 同 | records/locations 为数组；index 先于正式译文写入；record_id 顺序 `autofix-%05d` 仅一次 index 内稳定 |
| `SEGMENT .. AUTOFIX_LOCATION` | 无 FK；`chapter`+`index`（`text_segments` 下标）在发布时重新定位；`before`/`before_hash`/`target` 校验 | 同 | 同 | 人工改 target 后 `formal_target_changed` 失败行不覆盖；`segment_ref` 仅供诊断/展示 |
| `ARTIFACT .. PRECISION_BATCH → CALL/DRAFT/PUBLICATION` | artifacts key 前缀 `precision/chapters/...`；共享 archive `precision/shared/...` | 同 | 同 | `PrecisionArchive` 内容寻址对象无 FK；`publication.json` 对 `result.json` 的 key 引用 + `target_hash` 校验 |
| `ARTIFACT .. WORKSPACE → REVISION → OPERATION` | artifacts `workspaces/v1/<ws>/<n>.json` | 同 | 同 | workspace 目录必须连续编号 0..head（`_head` 校验）；`Revision` 五选一 kind；不可变追加 |
| `REVISION .. WORKSPACE_OBJECT / WORKSPACE_BASE` | `result`/`baseline` 是 sha256 ref；`workspace-objects/v1/<ref>.json` / `workspace-bases/v1/<ref>.json` | 同 | 同 | 读取时重算 digest；缺失/篡改抛 `ArtifactCorrupt`；baseline 为 revision 0 专属 |
| `WORKSPACE .. PUBLICATION → IMAGE` | `workspace-publications/<sha>.json`；images 为内嵌 before/after 对象 | 同 | 同 | publication ID 为记录 checksum；undo 是新的 publication 记录（`undo=<旧id>`）；`PUBLICATION_IMAGE` 不是独立表/对象引用（当前实现内嵌） |
| `SEGMENT .. PUBLICATION_IMAGE` | key `segment:<ci>:<si>`；发布 `_edited/_outstanding` 对当前章段逐项比较 | 同 | 同 | 三方合并落盘校验；current 不是 before/after 抛 `ArtifactCorrupt`；避免外部改动被覆盖 |
| SDK `Project`（独立） | 独立 SQLite 文件表 `units,terms,data,languages,steps,results`（`project.py:37-60`） | 同（与 Desktop catalog 无关） | 同 | 不参与 backend catalog/pipeline Storage，禁止混同 |

### 2.2 非 FK 字符串身份

| 身份 | 形态/生成 | 使用位置 | 校验/约束 |
|---|---|---|---|
| `run_id` / `arq_job_id` | uuid hex；Arq `_job_id=run_id` | jobs、enqueue payload、runner `current_job`、events/metrics | PG 无 UNIQUE（按 id DESC 取）；Desktop UNIQUE；claim 需 latest+status CAS |
| `export_id` | 自增整数 | exports PK；jobs.params.export_id；`export:<id>` 锁；`<exports>/<id>/` 输出目录 | `persisted_export_id` 仅正 int；owner rows 校验；不能跨项目使用 |
| `segment_ref` | `ch{ci}:text{ti}:seg{si}`（Review/Autofix）或 `segment:{ci}:{si}`（Workspace/Publication） | Review evidence、Autofix location、workspace cells/publication keys | `ti` 是 `text_segments` 下标而非 `segment.index`；变更章结构后可能漂移，发布用 hash+重载校验 |
| `review_id` / `issue_id` / `issue_key` | review 时间戳目录；issue_id 由候选/agent 产生；issue_key=hash(chapter,index,type,subject) | Review artifacts、dedupe/arbitration、autofix issue_keys、workspace review snapshot | review_id 需 `review-` 前缀/目录存在；issue_key 稳定函数；无 DB 唯一约束 |
| artifact key | 便携相对路径；`/` 分隔；`validate_artifact_key` | 全部 artifact；workspace/precision/language/review prefix | 数据库不约束前缀语义；代码按前缀/正则扫描，形状变化需兼容旧 key |
| `ref` / `publication` ID | 64 hex sha256（对象/记录 checksum） | workspace objects/bases/publications、Precision archive | 读取重算；不匹配抛错；不是 SQL FK |
| `content_digest` / `glossary_fingerprint` / policy fingerprint | sha256（规范化 JSON） | Review metadata、resume/reuse、policy checkpoint | 变更输入 → 不匹配 → 不 resume/reuse；无 DB 约束 |

---

## 3. Desktop catalog ↔ 每项目 state ↔ 工作区对象

```mermaid
erDiagram
    %% Desktop catalog and per-project state split
    CATALOG ||--o{ CATALOG_PROJECT : contains
    CATALOG ||--o| APPLICATION_SETTINGS : singleton
    CATALOG ||--o{ CREDENTIAL_REF : stores_metadata
    CATALOG ||--o{ EXTERNAL_CREDENTIAL_REF : stores_metadata
    CATALOG ||--o{ CONFIGURATION_BACKUP : records
    CATALOG_PROJECT ||--o{ JOB : queues
    CATALOG_PROJECT ||--o{ EXPORT : produces
    CATALOG_PROJECT ||--o| PROGRESS : advisory_latest
    CATALOG_PROJECT ||--o| CONFIGURATION_BACKUP : project_backup
    CATALOG_PROJECT ||..|| PROJECT_MARKER : "logical marker file, logical_no_fk"
    CATALOG_PROJECT ||..|| PROJECT_STATE_DB : "logical dir and state.sqlite3, logical_no_fk"
    CATALOG_PROJECT ||..|| PROJECT_SOURCE : "source ref inside project dir, logical_no_fk"
    PROJECT_STATE_DB ||--o{ STATE_ARTIFACT : artifacts
    PROJECT_STATE_DB ||--o{ STATE_RECORD : records
    PROJECT_STATE_DB ||--o{ STATE_GLOSSARY_TERM : glossary
    PROJECT_STATE_DB ||--o{ STATE_TERM_CONFLICT : conflicts
    PROJECT_STATE_DB ||--o{ CHAPTER_STAT : derived
    PROJECT_STATE_DB ||--o{ SEGMENT_REVISION : revisions
    PROJECT_STATE_DB ||--o{ READER_PROJECTION : derived_lazy
    PROJECT_STATE_DB ||..o{ WORKSPACE_OBJECT : "artifact prefix workspace-objects, logical_no_fk"
    WORKSPACE_OBJECT ||..o{ WORKSPACE_REVISION : "result ref logical_no_fk"
    WORKSPACE_OBJECT ||..o{ WORKSPACE_BASE : "baseline snapshot ref logical_no_fk"
    WORKSPACE_OBJECT ||..o{ WORKSPACE_PUBLICATION : "images inline, logical_no_fk"
    CATALOG_PROJECT ||..|| DATA_ROOT_LIBRARY : "recorded library_root, logical_no_fk"
```

### 3.1 关系解释

- **CATALOG**：一个 SQLite 文件 `<data-root>/catalog.sqlite3`；`PRAGMA application_id=0x57594454`、`user_version=2`（`catalog.py:8-9`）。表 `projects/jobs/exports/application_settings/configuration_backups/progress`（`local_backend.py:113-148`），另由 `CredentialStore` 建 `desktop_credentials/desktop_external_credentials`（`local_credentials.py:95-104`）。图中 `CATALOG` 是逻辑包装，不映射单表；`application_id/user_version` 是 PRAGMA 不是列。
- **CATALOG_PROJECT → JOB / EXPORT / PROGRESS**：catalog 内真实 FK 且 ON DELETE CASCADE（`local_backend.py:115-137`）。`jobs.project_id` / `exports.project_id` 引用 `projects(id)`；`progress.id` 引用 projects(id)（一个项目一行 latest advisory）。`APPLICATION_SETTINGS` 单行 `CHECK(id=1)` 无项目 FK。`CONFIGURATION_BACKUP.project_id` 可空 FK（NULL=全局）；cascade 删除项目备份。
- **CATALOG_PROJECT ↔ PROJECT_STATE_DB（无 FK）**：catalog project 文档记录 `library_root`（实际创建/登记的根）；`LocalBackend.project_dir` 根据 `_recorded_roots`/`_admitted_roots` 校验后定位 `<root>/<pid>-<slug>` 或 workspace `<pid>` 目录（`local_backend.py:182-241,289-317`；`paths.py:47-53,111-124`）。目录内 `state.sqlite3` 是每项目领域库，不由 SQLite ATTACH 或 FK 与 catalog 连接。目录名/`project.json` marker 的 `pid` 必须与记录一致，否则 `ProjectLocationUnavailable`/拒绝删除（`local_backend.py:714-771`）。
- **PROJECT_MARKER (`project.json`)**：字段 `{schema_version:2,pid,name,library_root,created_at}`，原子替换写入（`local_backend.py:319-355`）；用于目录扫描重建身份/删除校验；不是 SQL 表。缺失 marker 的旧目录在删除时可被接受（历史兼容），但 import 要求 marker 存在（`project_import.py:148-161`）。
- **PROJECT_SOURCE**：Desktop 项目文档的 `source_path` 只存文件名（`source_reference` `local_backend.py:281-283`），实际文件在项目目录内 `source-<uuid>.<ext>`；`source_sha256` 记录在项目 doc/扫描校验；与 `source_view` 的 Web 相对 `DATA_DIR` 路径不同。
- **PROJECT_STATE_DB**：`state.sqlite3` 的 `user_version=3`（`sqlite.py`），表与 SQLite 说明见 DATA_MODEL §4.2：`artifacts`/`artifact_records`/`chapter_statistics`/`segment_revisions`/`glossary`/`term_conflicts`/`reader_chapters`/`reader_segments`。`STATE_GLOSSARY_TERM` 等是真实表；`CHAPTER_STAT`、`READER_PROJECTION` 是派生可重建表（reader 懒建，只对打开章）。
- **WORKSPACE_OBJECT / REVISION / BASE / PUBLICATION（逻辑）**：Desktop 的 workspace 内容存于 `state.sqlite3.artifacts` 行（PG 为 `artifacts` 行，File 为文件）：`workspace-objects/v1/<ref>.json`、`workspace-bases/v1/<ref>.json`、`workspaces/v1/<ws>/<n>.json`、`workspace-publications/<sha>.json`。`REVISION.result` / `.baseline` 是 sha256 字符串引用；`PUBLICATION.images` 内嵌 before/after 对象，**不引用 `WORKSPACE_OBJECT`**；undo 是 `undo=<旧 publication id>` 的新记录（`editing/publication.py:301-366`；`storage/workspace.py:97-187`）。
- **DATA_ROOT_LIBRARY**：不是表；settings document 中 `library_roots`/`last_library_root`（`local_backend._saved_roots:266-279`、`_remember_root:475-508`）与显式 `library_root`/默认 `projects` 组成 `_admitted_roots`；项目 doc 的 `library_root` 必须匹配 admitted root（拼写或 resolve 后）才能打开/删除。外部/未挂载的 custom library 目录会使项目 `available=false`（`get_project:552-570`）。
- **project.deleting**：catalog project doc 的布尔字段（`deleting`, `deleting_since`）+ 目录 `.deleting` sentinel 文件；不是 `status` 枚举值（`local_backend.py:812-848`）。
- **Desktop 与 Web 相同的业务实体**：catalog `projects/jobs/exports/application_settings/configuration_backups` 的 JSON 文档字段与 PG 表/DTO 语义相近，但物理 schema 不同；`job.params`、`export.path`、`status` 等字符串没有共享生成 schema，跨平台传输/测试需要手动一致。

---

## 4. 约束总结与常见误解

- **有 FK 约束**：PG 项目内表全部由 `project_id`（及段/修订的复合章 FK）约束/级联；Desktop catalog 内 jobs/exports/progress/backups→projects 由 SQLite FK 级联；每项目 `state.sqlite3` 内 `artifact_records`/derived tables → artifacts 由 FK 级联（`state` 自身没有 project_id 列）。`VERIFIED`。
- **没有 FK（只能应用校验）**：`EXPORTS↔JOBS`、所有 `SEGMENT/SEGMENT_REVISION` 到 artifact/review/precision/workspace 的引用、`review_id`/`issue_key`/`record_id`、`workspace/publication/ref`、`parsed_document` 与章节、Desktop catalog project ↔ 文件目录/目录库、Desktop config `library_roots` ↔ 项目目录、Rust/Python 备份 manifest ↔ SQLite 文件。`VERIFIED`。
- **`project_id` 在 Desktop 每项目库中不存在**：`state.sqlite3` 的 artifacts/glossary 等没有 `project_id` 列；它由“目录/数据库文件”隐式隔离。把多个项目的 state 合并到同一 SQLite 或复制错文件无法由 schema 发现。`VERIFIED`。
- **JSON 嵌套不是表**：Review 的 result/issues/chunks、Autofix index/records/locations、Precision call/publication、Workspace revision images 都是 artifact JSON 的嵌套字段；`erDiagram` 的“关系”仅帮助理解引用，SQL 查询需 JSON 操作/应用层索引（SQLite 仅对 events/review 少量表达式建立索引）。`VERIFIED`。
- **删除级联不等于文件清理**：PG/SQLite catalog 的 cascade 只清数据库行；Desktop 删除按 sentinel→文件 rmtree→catalog row 三步；Web 清 DATA_DIR 目录后再删项目行；失败/崩溃重试语义见 `DATA_FLOW.md` §11.2。`VERIFIED`。

---

## 5. 事实 / 推断 / 未知 / 冲突

- `VERIFIED`：PostgreSQL 表/列/FK/cascade/索引与迁移后 schema；Desktop catalog 与每项目 SQLite 表/关系；`project.json`/`.deleting`/library root；artifact 前缀与内容寻址路径；Review/Autofix/Precision/Workspace 的 JSON 结构与关系；`run_id`/`export_id`/`segment_ref`/`review_id` 生成点与约束。
- `INFERRED`：概念图中 `REVIEW_RUN → REVIEW_ISSUE`、`AUTOFIX_INDEX → RECORD/LOCATION` 的 ER 关系只是嵌套 JSON 的可读映射，不代表可直接 SQL join；`SEGMENT_REVISION` 在 File 缺失导致跨后端“同实体不同能力”的差距（由 `protocol.py`/`FileStorage` 静态方法清单比对，未运行 CLI 所有命令）。
- `UNKNOWN`：生产数据中是否存在脱离迁移的 PG schema、直接读 Desktop catalog 的外部工具、真实数据规模；`ReviewRunStore`/`WorkspaceStorage` 是否在 Web API 的所有编辑端点都用在完整路径（本次未穷举路由装配）；跨后端概念模型的任何自动迁移工具是否存在。
- `CONFLICTING`：`SEGMENT_REVISIONS` 的复合 FK 指向 chapter 而不是 segment，删除单段后历史 db 行仍在但 `load_history` 先查当前段会失败；`schema.sql` baseline 含被 v2 删除的 `review_status`；`EXPORT` 无 `failed/expired` 持久状态（`error` + `deleting`）；`Review.status` 与 `ReviewItem.status` 是不同枚举；`projects.manifest` 章节副本与 `chapters` 表权威之间需以 `load_manifest` 合并规则为准。
