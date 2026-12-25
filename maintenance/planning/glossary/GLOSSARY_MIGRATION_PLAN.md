# 术语表迁移计划（GLOSSARY_MIGRATION_PLAN）

> 状态：Stage 4 术语表专项迁移设计（静态源码调查/架构设计；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；设计/迁移决策均为 `PROPOSED`（未获批准）

## 1. 目标、原则与边界

**目标**：把现有“每项目一份术语表”（CLI `glossary.db`、Desktop `state.sqlite3`、Web PG `glossary`/`term_conflicts`，以及工作区发布镜像与 Precision 归档）迁移为独立 catalog 中的术语库（`legacy_migration` 来源）与项目关联，使术语成为项目删除后仍存活的长期资产，同时保证迁移期提示输出与现网行为一致、可验证、可回滚。

**原则**

1. **不执行**：本阶段只给方案；未来执行需单独授权，并按本文件 Gate 0–4 逐门通过。`PROPOSED`
2. **离线、幂等、先备份**：迁移工具可重复运行且结果一致；任何写入前先完成并校验备份；legacy 源数据在整个影子窗口内**只读**、不删除、不改写。`PROPOSED`
3. **默认一项目一 legacy 库**：保守优先，避免把不同书/不同译者的术语自动混入同一库；合并为“按语言对默认库”是显式可选模式（§3.2），默认关闭。`PROPOSED`
4. **不自动裁决译法冲突**：legacy `term_conflicts` 原样迁移为冲突行；同库/合并时不同 target 只登记冲突，不自动选择。`PROPOSED`
5. **提示字节兼容**：迁移后的 legacy 单库快照经 `render_legacy` 必须与基线 `render_glossary`/`render_term_notes` 在全部迁移项目上逐字节一致（`VERIFIED` 现有格式：`glossary/rendering.py:14-66`）。`PROPOSED` 验收门槛。
6. **无静默降级**：任何无法映射/解析的字段都进入报告并阻断 Gate（或按显式 `--allow-lossy=<rule>` 记录白名单），不静默丢弃。`PROPOSED`

**范围外**：重写抽取/匹配/笔记算法；修改既有提示词文本；删除 legacy 表/文件（属于 Gate 4 之后的单独清理变更）；把工作区旧修订逐个转为新模型（只保留可读并迁移当前 head 覆盖层）。

## 2. 输入清单与数据形状（`VERIFIED`）

| 来源 | 位置/表 | 关键列/内容 | 迁移注意 | 标记 |
| --- | --- | --- | --- | --- |
| CLI 文件术语库 | `<run_dir>/glossary.db` 的 `glossary`、`term_conflicts` | `glossary(source PK, target, reading, type, gender, aliases JSON 文本, first_chapter, note, status, updated_at REAL)`；`term_conflicts(id, source, existing_target, proposed_target, chapter, note, resolved 0/1, created_at)` | 可能伴随 `-wal`/`-shm`，必须以 SQLite 只读方式连同 WAL 打开或先做一致性副本；路径由 `RunStore.glossary_path` 定义（`run_store.py:298-300`）；重新 prepare 会删除该库（`run_store.py:400-409`） | `VERIFIED`（`store.py:50-80`） |
| Desktop 项目库 | `<project_dir>/state.sqlite3` 内同两张表 | 同 SQLite schema | 每项目独立；`SqliteStorage` 在重建时 `DELETE FROM glossary/term_conflicts`（`sqlite.py:602-603`） | `VERIFIED`（`sqlite.py:235, 1295-1392`） |
| Web 项目 | PostgreSQL `glossary`、`term_conflicts` | `glossary(insertion_id BIGSERIAL, project_id, source, target, reading, type, gender, aliases JSONB, first_chapter, note, status, updated_at DOUBLE PRECISION, PK(project_id, source))`；`term_conflicts(id BIGSERIAL, project_id, source, existing_target, proposed_target, chapter, note, resolved BOOLEAN, created_at)` | 顺序按 `insertion_id`；`project_id` 外键 `ON DELETE CASCADE`（删除项目后源数据即不存在，只能从备份/导出恢复） | `VERIFIED`（`schema.sql:84-115`；`storage_pg.py:790-959`） |
| 工作区发布 | `workspace-publications/<sha256>.json` 的 `images.terms`（`before`/`after` 整表列表）、`workspace-pending` | `after` 为完整 `GlossaryTerm` 字段列表；`_finish` 用 `_replace_terms` 整表替换 | 迁移前必须先恢复/排空 pending 发布（`WorkspaceStorage.recover`）；历史 publication 只读留存，不迁移为库版本；head 状态以正式项目术语表为准 | `VERIFIED`（`workspace.py:55-95, 97-187`） |
| 工作区修订 | 修订记录与快照中的 `terms` 列表 | 每个修订一份快照（`editing/snapshot.py:96, 115-130`；`editing/workspace.py:248`） | 旧修订不迁移；迁移当前项目状态（正式术语表）并在 cutover 前确认无未发布的工作区变更 | `VERIFIED` |
| Precision 归档 | `precision/shared/glossary/versions/*.json`、`head.json` | 独立版本链，每术语含 `prompt_line`（`precision_archive.py:33-34, 202-261`） | 自包含、不可变；**不迁移**，已冻结计划继续可重放；新计划改为 pin 快照（§9 兼容策略） | `VERIFIED` |
| Review 结果与指纹 | 审阅工件 `glossary_fingerprint`（`review_workflow.py:97-124`） | 对完整有序 `asdict(term)` 列表哈希 | 不迁移历史结果；为兼容续跑，迁移后对 legacy 快照按同一算法重算指纹（§9） | `VERIFIED` |
| 笔记内嵌事实 | `glossary.note` 文本内 `[fact] {...}`、旧式 `[guidance|rationale c…]` 行、自由文本 | `Fact` 字段与 `corrects` 链（`notes.py:20-95`） | 逐行解析：合法 fact → `glossary_note_fact`；旧式 guidance/rationale → 对应 fact/历史行（保持渲染文本不变）；其余 → `glossary_term_note.body`；解析后必须能重建出与原文相同的 `guidance(note, source)` 输出 | `VERIFIED`（`notes.py:53-125`） |
| 项目身份 | Web `projects.id`；Desktop `pid`；CLI run 目录 | CLI 无现成稳定项目 ID | 迁移时为 CLI 项目生成 `prj_…` 写入工件 `glossary/project.json`（`{schema_version, project_id, source_sha256, created_at}`），并记入迁移台账 | `PROPOSED` |

## 3. 映射规则

### 3.1 默认模式：一项目一 legacy 库

| legacy 字段/概念 | 目标字段/实体 | 规则 | 标记 |
| --- | --- | --- | --- |
| 项目 | `glossary_library`（每项目一个）+ `glossary_project_link` | 库 `name = "<项目名> (legacy)"`（项目名来自 manifest/项目登记；仅用于显示）；`origin_kind='legacy_migration'`；`origin_ref='<platform>:<project_id>'`（不含绝对路径）；`source_lang`/`target_lang` 取项目语言配置，缺失用 `auto`/空；`status='active'`；`revision=1` | `PROPOSED` |
| `glossary` 行顺序 | `glossary_term.position` | 按 legacy 插入顺序（SQLite `rowid`；PG `insertion_id`）从 1 递增分配，保证渲染顺序一致 | `PROPOSED` |
| `source` | `term.source` + `source_key` | `source` 原样保留（不 trim 不改大小写）；`source_key = NFKC(source).casefold().strip()`；同库内 `source_key` 冲突（仅大小写/全半角差异）时：第一条进入库，后续行**不合并**，改写为 `glossary_conflict(kind='library_candidate', existing_target=第一条.target, proposed_target=该行.target, proposed_ref_json 标 legacy 来源)` 并保留原始整行于报告；若 target 相同则合并别名/笔记并记 `duplicate_source_merged` | `PROPOSED` |
| `target` | `glossary_sense(sense_key='default', target, status='ok', is_default=1)` | 唯一义项；target 为空字符串视为无效行，阻断并报告（legacy API 本应拒绝空 target：`routers/glossary.py:65-68`，但旧数据可能绕过） | `PROPOSED` |
| `reading`/`type`/`gender` | `term.reading/type/gender` | 原样；`type` 为空 → `term`（`normalize_term_type` 语义，`models/glossary.py:25-28`）；`gender='unknown'` → `''`（`normalize_gender`，`:31-34`） | `PROPOSED` |
| `aliases` JSON | `glossary_alias` 行 | 按原顺序；`alias_key` 规范化去重（保留首次出现的拼写与顺序）；非法 JSON 阻断并报告；空字符串别名跳过并记报告 | `PROPOSED` |
| `note` | `glossary_note_fact` / `glossary_term_note` | 逐行解析：`[fact]` 合法行 → fact（`fact_id` 可由行哈希派生并保证唯一；`legacy_line_hash = sha256(line)[:16]`；`corrects_fact_id` 映射旧哈希到新 `fact_id`；`refs_json/when_json` 保留；`origin='legacy'`；`status` 由纠正链计算：被纠正且未被后续恢复的为 `superseded`，其余 `active`）；旧式 guidance/rationale 行 → 保留在 `glossary_term_note.body`（或历史行表）以确保 `guidance()` 输出不变；自由文本 → `glossary_term_note.body` 原文；**校验**：对每个 source 重建 guidance 并与 legacy 比较 | `PROPOSED` |
| `status` | `term.status` | `ok` → `ok`；`conflict` → `conflict`；`candidate` → `candidate`；`deprecated` → `deprecated`；其他未知字符串 → 阻断报告（不猜测） | `PROPOSED` |
| `first_chapter` | `term.first_seen_chapter` + `first_seen_project_id` | 原值保留；`first_seen_project_id` 写 legacy 项目 ID（纯字符串出处，不建外键） | `PROPOSED` |
| `updated_at` | `term.created_at`/`updated_at`、sense 时间 | legacy `REAL` epoch 转 UTC ISO-8601；`created_at` 未知时取 `updated_at`，再缺省取迁移时间并标 `provenance_ref`；原值保存在审计事件 `before_json` | `PROPOSED` |
| provenance/confidence | `term.provenance_kind='legacy_migration'`，`provenance_ref='legacy:<platform>:<project_id>:<rowid|insertion_id>'`；`confidence=NULL` | 不编造置信度；来源可追溯到 legacy 行号 | `PROPOSED` |
| `term_conflicts` | `glossary_conflict(kind='library_candidate')` | `library_id`=新库；`term_id`=对应 term（若 source 存在）；`existing_target/proposed_target/chapter` 原样；`proposed_ref_json={"legacy":true,"chapter":…,"source":"term_conflicts","legacy_id":…}`；`resolved=1` → `status='resolved'` 且 `resolution` 依情况映射（`resolved_target` 未知则留空并标 `resolution='custom'`? 迁移规则：resolved 行 `status='resolved'`、`resolution=NULL` 仅作历史记录，不参与 open 查询）；`resolved=0` → `status='open'`；`created_at` 转换；孤儿冲突（source 不在 glossary）→ `term_id=NULL`、保留并单独报告 | `PROPOSED` |
| `note`（冲突表） | `resolution_note`（resolved 行）或 `evidence_digest` 之外的说明字段 | legacy `note` 列在基线 `_log_conflict` 从不写入（`store.py:403-410`），若存在则写入 `resolution_note`/报告 | `PROPOSED` |
| `insertion_id`/`rowid` | 不进入目标模型 | 作为 provenance 与 position 依据记录 | `PROPOSED` |
| 项目 link | `glossary_project_link(project_id, library_id, priority=100, enabled=1, pin_policy='follow')` | 一项目一库时 `follow` 即该库；`project_id` 为平台稳定 ID（CLI 新生成） | `PROPOSED` |

### 3.2 可选模式：合并到按语言对的默认库（默认关闭，需显式 `--consolidate`）

- **分组键**：`(source_lang, target_lang)`（来自各项目配置）；`--consolidate-key` 可改为显式命名的组。组内目标库若不存在则创建 `default-<source>-<target>`（`origin_kind='legacy_migration'`）。
- **顺序**：按项目 `created_at`（缺失按 `project_id` 字典序）依次并入；每个术语按 `source_key` 合并：target 相同 → 合并别名/笔记/facts，保留最早出现的 `position`，`first_seen_project_id` 保留最早；target 不同 → 保留先入者为主行，后入者作为该 term 的非默认 sense（`sense_key='legacy:<platform>:<project_id>'`，`status='conflict'`）**并**登记 `glossary_conflict(kind='library_candidate')`；不自动改主 target。`PROPOSED`
- **link**：每个源项目 link 到该默认库（`priority=100`）；如需保留项目间差异，迁移工具在 cutover 前为每个项目生成 `project_view` 快照并保存；后续差异由项目 override 表达（迁移工具可为“合并时落选 target 等于该项目原 target”的项目自动生成 `override(action='replace')`，该自动规则必须显式 `--preserve-project-targets` 开启并在报告列出）。`PROPOSED`
- **风险**：不同书对同一名字的不同译法会集中冲突；因此默认不启用，建议先完成一项目一库迁移，再由用户在 UI/CLI 中显式合并库（合并工具复用 `merge` 逻辑）。`PROPOSED`

## 4. 去重与冲突策略汇总

| 场景 | 处理 | 标记 |
| --- | --- | --- |
| 同库内 `source_key` 重复且 target 相同 | 合并为一条 term：别名去重合并、笔记行合并、position 取最小；报告 `duplicate_merged` | `PROPOSED` |
| 同库内 `source_key` 重复且 target 不同 | 第一条为 term；后续行不建 term，生成 `open` 冲突（若已有同 `(source_key, existing_target, proposed_target)` open 行则只增计数）；原始行进报告 | `PROPOSED` |
| 同一 target 不同大小写/全半角 source | 保留为两条 term（`source_key` 不同），不自动合并；Review 的 `canonical_term` 可能报歧义（`evidence.py:125-145`），报告提示人工检查 | `PROPOSED` |
| 冲突行指向不存在/已删 source | 迁移为 `term_id=NULL` 的冲突并标 `legacy_orphan=true`；默认 `status='resolved'`+`resolution='custom'` 保留历史，避免进入 open 队列阻塞；`--keep-orphan-open` 可改为 open 并报告 | `PROPOSED` |
| 重复冲突行（同 source/existing/proposed，多条） | 全部保留为历史（resolved 各自映射），仅 `open` 行按部分唯一索引去重（多余 open 行标 `superseded` 并记录） | `PROPOSED` |
| 别名与其他术语 source 相同 | 不自动改；按 legacy 原样导入；`trusted_match_sources` 在运行时会忽略被其他术语占用的别名（`store.py:173-186`），保持行为一致 | `PROPOSED` |
| 合并库模式跨项目冲突 | 见 §3.2：非默认 sense + 冲突行 + 可选 override 保留项目原译法 | `PROPOSED` |

## 5. 迁移流程与阶段门（Gate）

```mermaid
flowchart TD
    G0["Gate 0: 用户批准迁移范围/时间窗\n确认无运行中任务; 排空 workspace-pending"] --> B1["备份: legacy 存储 + catalog 目标(若存在) + 项目元数据\n记录备份校验和"]
    B1 --> S1["创建/升级 catalog schema (glossary_schema_meta.schema_version)"]
    S1 --> DR["Dry-run 盘点: 只读扫描所有来源\n输出 inventory.json (计数/异常/校验和/预计库与冲突)"]
    DR --> G1{"Gate 1: 盘点与预期一致?\n异常项均有处置规则"}
    G1 -->|"否"| FIX["修正规则/修复源数据副本后重跑 dry-run\n(legacy 不改)"]
    FIX --> DR
    G1 -->|"是"| M1["正式迁移: 每项目库 + terms/senses/aliases/facts/notes/conflicts/links\n写 glossary_migration_run/glossary_migration_item 台账"]
    M1 --> V1["校验与对账: 计数、校验和、逐项目重建 guidance、\nlegacy 渲染 vs 快照 legacy 渲染逐字节比较"]
    V1 --> G2{"Gate 2: 对账 100% 通过?"}
    G2 -->|"否"| RB0["不切换: 保持 feature flag=legacy\ncatalog 可丢弃重建(legacy 未改)"]
    G2 -->|"是"| SH["影子窗口: flag=shadow\n读 legacy, 写 legacy; 后台比对目标视图; 记录 divergence"]
    SH --> G3{"Gate 3: 影子窗口零阻断差异\n且用户批准 cutover?"}
    G3 -->|"否"| RB0
    G3 -->|"是"| CUT["Cutover: flag=library\nlegacy 冻结只读; 新任务 pin 项目视图快照"]
    CUT --> BAKE["Bake 期: 监控事件/错误/回退请求"]
    BAKE --> G4{"Gate 4: Bake 期满且无 P1 问题?"}
    G4 -->|"否"| RB1["回滚到 legacy(见 §8)"]
    G4 -->|"是"| CLN["单独变更/授权后清理 legacy 写路径与旧表\n(保留只读归档至保留期满)"]
```

### 5.1 各阶段输入/输出/动作（供未来执行 agent 使用）

| 阶段 | 输入 | 动作 | 输出/工件 | 通过条件 | 标记 |
| --- | --- | --- | --- | --- | --- |
| Gate 0 准备 | 用户书面批准；三端当前无运行中/排队中任务；无 `workspace-pending` 未恢复发布（调用现有 `WorkspaceStorage.recover` 或确认其不存在） | 记录时间窗与负责人；生成迁移运行 ID `run_id` | `migration-plan.json`（范围、开关、白名单） | 批准记录在案；活动任务数为 0；pending 发布为 0 | `PROPOSED` |
| 备份 | 各平台数据目录/PG | 本地：SQLite 在线备份/`VACUUM INTO` 复制 `glossary.db`、`state.sqlite3`、`workspace-publications/`、`precision/`；Web：`pg_dump` 或快照 | 备份文件 + `SHA-256` 清单 + 恢复演练记录（至少抽样一个项目恢复到临时目录并只读打开） | 备份校验和记录；恢复演练成功 | `PROPOSED` |
| 建 schema | catalog 文件/PG | 本地创建 `catalog.sqlite3` 并执行 schema DDL；Web 新增 PG 迁移版本创建 `glossary_*` 表（不改 legacy 表） | `glossary_schema_meta.schema_version = 1` | schema 版本与工具期望一致；完整性检查通过 | `PROPOSED` |
| Dry-run | 只读副本或只读连接 | 按 §2–§4 规则计算映射与异常，不写 catalog（或写入临时目录） | `inventory.json`、`dry-run-report.json`（每项目计数、异常明细、校验和） | 所有异常已分类（阻断/可自动/白名单）；计数与源查询一致 | `PROPOSED` |
| 正式迁移 | 源（只读）+ 空/已有 catalog | 逐项目事务：创建库、term/sense/alias/fact/note、冲突、link、首个 `library_release` 快照、`project_view` 快照；写台账；每个项目一个事务，失败可重跑 | `glossary_migration_run`、`glossary_migration_item`、`reconciliation-report.json` | 每项目事务提交；台账记录 `done` | `PROPOSED` |
| 校验与对账 | 源 + catalog | 计数比对；逐术语字段比对（含别名顺序、position）；逐术语 `guidance` 重建比对；对每个项目用 legacy 渲染器渲染整库并与 legacy `all_terms()` 渲染结果比较；冲突 open/resolved 计数比对 | `reconciliation-report.json`（差异列表必须为空或全部白名单） | 差异数 = 0（或白名单内且用户签字） | `PROPOSED` |
| 影子窗口 | `glossary_backend=shadow` | 读路径仍走 legacy 并返回给调用方；每次读同时用目标快照计算并比较（异步/旁路，记录 `glossary.shadow_divergence` 事件，不改变结果）；写路径只写 legacy，并在可安全映射时把同内容写到 catalog 的“影子副本”或标记脏，由后台同步器重放（推荐：**写只写 legacy**，同步器以幂等方式把 legacy 变化追加到 catalog，避免双写不一致） | 影子差异事件、覆盖统计 | 连续 N 个任务/自然日（建议 7 天且至少覆盖 3 个真实任务，具体由用户定）零阻断差异；无未解释的同步失败 | `PROPOSED` |
| Cutover | 用户批准 + Gate 3 | 停止写入 legacy（flag=library）；切换前最后一次同步器追平；为所有未完成任务确认已有 pin；新任务开始 pin 目标快照 | `cutover-record.json`、`glossary.migration.cutover` 事件 | 切换后冒烟任务成功；三端读取一致 | `PROPOSED` |
| Bake / 清理 | 运行数据 | 监控错误、pin 缺失、冲突解决事件；期满后另行授权删除 legacy 写代码/表 | 清理 PR（不在迁移脚本内） | 用户批准清理；回滚窗口已过 | `PROPOSED` |

## 6. 幂等、台账与校验设计

**台账表（catalog 内，`PROPOSED`）**

```sql
CREATE TABLE glossary_migration_run (
    run_id          TEXT PRIMARY KEY,
    tool_version    TEXT NOT NULL,
    scope           TEXT NOT NULL,              -- e.g. all | platform:web | project:<id>
    mode            TEXT NOT NULL,              -- per_project | consolidate
    status          TEXT NOT NULL CHECK (status IN ('planned','running','done','failed','rolled_back')),
    options_json    TEXT NOT NULL DEFAULT '{}',
    counts_json     TEXT NOT NULL DEFAULT '{}',
    checksums_json  TEXT NOT NULL DEFAULT '{}',
    started_at      TEXT NOT NULL,
    finished_at     TEXT,
    error           TEXT NOT NULL DEFAULT ''
);
CREATE TABLE glossary_migration_item (
    run_id            TEXT NOT NULL REFERENCES glossary_migration_run(run_id),
    source_kind       TEXT NOT NULL CHECK (source_kind IN ('cli_file','desktop_sqlite','web_pg','workspace_publication','precision_archive')),
    source_project_id TEXT NOT NULL,
    entity_kind       TEXT NOT NULL CHECK (entity_kind IN ('library','link','term','sense','alias','fact','note','conflict','snapshot','skip')),
    legacy_key        TEXT NOT NULL,            -- e.g. term:<rowid|insertion_id> / conflict:<id> / project
    legacy_hash       TEXT NOT NULL,            -- sha256 of canonical legacy JSON
    target_entity_id  TEXT NOT NULL DEFAULT '',
    outcome           TEXT NOT NULL CHECK (outcome IN ('created','updated','unchanged','conflict_opened','skipped','error')),
    detail_json       TEXT NOT NULL DEFAULT '{}',
    created_at        TEXT NOT NULL,
    PRIMARY KEY (run_id, source_kind, source_project_id, entity_kind, legacy_key)
);
```

- **项目级幂等键**：`(source_kind, source_project_id)` 在台账中唯一映射到一个 `library_id`；重跑时先查台账复用库，不重复建库。`PROPOSED`
- **行级幂等键**：`(entity_kind, legacy_key)`；若已迁移且 `legacy_hash` 相同 → `unchanged`；若不同（源在 dry-run 后被修改）→ 默认**不覆盖**，记 `error` 并阻断，除非 `--update-changed` 显式允许（此时写审计 `migration.reapplied` 并以新 hash 更新台账）。`PROPOSED`
- **校验和**：每项目 `legacy_digest = sha256(规范 JSON 的 legacy terms+conflicts)`；目标 `target_digest = sha256(规范 JSON 的目标行经 legacy 映射还原后的表示)`；二者必须相等（顺序、别名、position、note 重建一致）；`render_digest = sha256(render_glossary(all_terms) + "\n" + render_term_notes(...))` 在若干固定 source 文本上比较。`PROPOSED`
- **崩溃恢复**：每个项目单事务提交，台账项与实体同事务；重跑跳过 `done` 项目，继续未完成项目；`running` 且无提交的项目视为未开始。`PROPOSED`

## 7. 双读/影子窗口与 feature flag

- **开关**：配置项 `glossary.backend ∈ {legacy, shadow, library}`（环境变量/配置文件覆盖，按平台生效）；默认 `legacy`，Gate 3 前不改变。`PROPOSED`
- **legacy**：现有全部行为不变（读 `GlossaryStore`/`Storage` 术语方法；写 legacy）；catalog 即使已迁移也不参与运行。`PROPOSED`
- **shadow**：读路径仍走 legacy 并返回；写路径只写 legacy（不双写）；同步器在后台把 legacy 的新增/变化/删除幂等应用到 catalog（以 `legacy_key`/`legacy_hash` 比对；无法安全映射的写入记 `sync_gap` 事件并阻断 Gate 3 直到处理）。读取侧并行计算目标视图并比较：术语集合（source_key→target/status/aliases 顺序/guidance）与 `render_legacy` 字节；差异写 `glossary.shadow_divergence` 事件与计数指标，不改变返回结果。`PROPOSED`
- **library**：读写全部走新端口；legacy 冻结只读（仅迁移/回滚工具可读）；新任务 pin 项目视图快照。`PROPOSED`
- **退出影子条件**：零未解释差异；同步器无 `sync_gap`；所有迁移项目至少被一个任务读取且无差异；用户批准。`PROPOSED`

## 8. 回滚与恢复

| 时点 | 回滚动作 | 数据影响 | 标记 |
| --- | --- | --- | --- |
| 迁移后、cutover 前（flag=legacy 或 shadow） | 设 `glossary.backend=legacy`；丢弃/归档 catalog 文件或 PG 新表（可保留供重跑）；legacy 从未被改写 | 无用户数据丢失；catalog 可重建 | `PROPOSED` |
| Cutover 后、Bake 期内 | 设回 `glossary.backend=legacy`；将 cutover 之后在 catalog 中的变更**反向导出**回 legacy：库管理/导入的变更写入各项目 legacy 术语表（按当前项目视图还原为 legacy `GlossaryTerm` 列表并用原 `_replace_terms` 语义写回）；冲突解决同步回 legacy `glossary`/`term_conflicts`；项目 override 仅影响项目视图，反向后即成为该项目 legacy 术语表内容；新任务在 legacy 模式下以 legacy 术语表启动新 pin（旧 pin 任务继续只读快照） | 需要反向迁移工具；反向过程中 legacy 术语表按项目视图整表替换（rowid 顺序按快照 position），提示顺序保持快照顺序；反向工具同样写报告与校验和 | `PROPOSED` |
| Cutover 后、Bake 期后 | 不再支持直接回滚；只能从备份恢复（丢失窗口内数据）或从 catalog 导出重建 | 以备份为准 | `PROPOSED` |
| 数据损坏 | 本地用 catalog 在线备份/导出文件恢复；Web 用 PG 备份恢复；恢复后校验 `glossary_snapshot.digest` 与台账 | 见 [RISK_AND_ROLLBACK_PLAN.md](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)（规划中） | `PROPOSED` |

**回滚预置条件**：cutover 前必须实现并测试反向导出工具（`export_project_views_to_legacy`），并至少在一个预发/临时工作区演练；否则不得 cutover。`PROPOSED`

## 9. 边界情况

| 情况 | 处理 | 标记 |
| --- | --- | --- |
| 已删除项目（Web 源行已随 CASCADE 消失） | 无源数据可迁；若存在备份/导出可 `--include-archived-source` 从备份导入为独立库（不自动 attach 任何项目）；否则报告列出“不可迁移项目” | `PROPOSED` |
| 运行中/排队中任务 | Gate 0 要求无活动任务；若必须迁移，先在 legacy 模式下等待完成或为任务写 pin（目标快照）并记录其 `snapshot_id`，cutover 后任务从 pin 读；不允许“任务中途换源” | `PROPOSED` |
| 并发修改（人工在 UI/CLI 编辑、工作区发布、导入） | 迁移/切换窗口内暂停写入口（维护模式或按平台全局迁移锁）；shadow 期间同步器按台账幂等追平；检测到源在 dry-run 后变化且未同步 → 阻断 Gate | `PROPOSED` |
| `workspace-pending` 发布日志存在 | 先执行现有 `WorkspaceStorage.recover`（`workspace.py:105-120`）排空；无法恢复则阻断，不迁移半成品 | `PROPOSED` |
| 工作区当前有未发布修订 | 记录其修订头与 `terms` 列表；迁移以正式项目术语表为准，未发布编辑不进入库；cutover 前提示用户发布或丢弃；cutover 后工作区改为覆盖层语义（关系文档 §7） | `PROPOSED` |
| Precision 已冻结计划/归档 | 不迁移；计划按 `PrecisionArchive` 原有版本链继续重放（`precision_archive.py:202-261`）；新计划使用快照 pin；报告中列出自包含归档数量 | `PROPOSED` |
| 旧 Review 结果/未完成 Review | 已完成结果保留；未完成 Review 在 cutover 前完成或放弃（cutover 后不续跑 legacy 指纹会话）；迁移后 legacy 快照指纹按原算法重算，使“内容与术语都未变”的已完成结果仍可复用 | `PROPOSED` |
| 标题术语（`type=term` 的 TOC 长句） | 按 legacy 原样迁移并保持 `type`，不改变提示行为；可选用 `--tag-navigation-titles` 给疑似标题加 `navigation-title` 标签（仅管理用，不参与快照过滤）；是否停止写入标题术语属于行为变更，另行批准 | `PROPOSED` |
| 未知 `status`/非法 JSON/空 target/重复 source | 阻断并报告（§3.1、§4）；仅显式白名单规则可跳过并留痕 | `PROPOSED` |
| 空术语库项目（0 术语、可能有冲突） | 仍创建空库 + link（保留库身份与 provenance），报告 `empty_library`；或 `--skip-empty` 跳过并记录（默认创建） | `PROPOSED` |
| 语言配置缺失/`auto` | 库语言用 `auto`/空；不阻断；attach 时语言校验只警告 | `PROPOSED` |
| 同名库/重复迁移 | 库名不唯一；以台账 `(source_kind, source_project_id)` 判重，不以名称判重 | `PROPOSED` |
| 备份缺失或校验失败 | 阻断 Gate 0，不进入迁移 | `PROPOSED` |

## 10. 安全与隐私

- 迁移只处理术语、笔记、冲突与项目标识；不读取/不写入 API Key、凭据、`.env`、请求头或模型响应原文。`PROPOSED`
- 报告与台账不写绝对路径、主机名或用户名；`origin_ref`/`provenance_ref` 使用平台与不透明项目 ID。`PROPOSED`
- 库导出文件（JSON）包含术语与笔记，按用户数据对待：本地文件权限沿用现有状态目录策略；Web 导出经现有鉴权与下载路径；不写入日志。`PROPOSED`
- 备份文件与导出文件不提交 Git；测试只用合成 fixture（不得使用私有书籍/运行数据）。`PROPOSED`

## 11. 验收测试清单（未来实现时编写；本阶段未运行）

| 编号 | 测试 | 期望 | 标记 |
| --- | --- | --- | --- |
| M-01 | 单项目 SQLite legacy（含别名顺序、多行 note、facts/corrects、resolved/open 冲突）迁移 | 字段/顺序/guidance/冲突状态逐项一致；`render_digest` 相同 | `PROPOSED` |
| M-02 | PG legacy（`insertion_id` 乱序于 source、JSONB 别名、resolved 布尔）迁移 | 顺序按 `insertion_id`；其余同 M-01 | `PROPOSED` |
| M-03 | 重复运行迁移两次/三次 | 第二次起全部 `unchanged`；无新库/新行/新审计噪音；`revision` 不无谓递增 | `PROPOSED` |
| M-04 | 首次运行中途崩溃（每个项目事务边界注入失败）后重跑 | 已完成项目不重复；未完成项目完整迁移；无半成品库 | `PROPOSED` |
| M-05 | 大小写/全半角 source 碰撞（`Alice`/`alice`、全角/半角） | 按 §4 处理；无自动合并；冲突可查；报告列出 | `PROPOSED` |
| M-06 | 孤儿冲突（source 已删）、重复 open 冲突、非法别名 JSON、空 target、未知 status | 分别按 §4/§9 处理；阻断类进入报告且 Gate 1 失败 | `PROPOSED` |
| M-07 | 笔记重建：`[fact]` 纠正链、旧式 `[guidance c…]`、`[rationale c…]`、自由文本、非法 `[fact]` 前缀 | 迁移后 `guidance(note, source)` 与 legacy 逐字符一致；facts 结构化可查 | `PROPOSED` |
| M-08 | 影子模式：legacy 读与目标快照比较 | 迁移后无差异；人为修改 legacy 写入后同步器追平；不可映射写入产生 `sync_gap` 且阻断 Gate 3 | `PROPOSED` |
| M-09 | Cutover 冒烟：翻译/标题/Review/Precision 各一任务 | 均从 pin 快照读；库修改不影响运行中任务；新任务见新快照 | `PROPOSED` |
| M-10 | 回滚：cutover 后反向导出到 legacy 并切回 `legacy` | legacy 项目术语表等于当前项目视图快照映射；新任务在 legacy 下可运行；报告校验和一致 | `PROPOSED` |
| M-11 | 合并模式（`--consolidate`）与项目覆盖保留 | 同 target 合并、不同 target 成非默认 sense + 冲突；`--preserve-project-targets` 生成 override 后各项目视图与原 legacy 渲染一致 | `PROPOSED` |
| M-12 | 已删除项目/空库/无语言配置/工作区 pending | 按 §9 处理并出报告 | `PROPOSED` |
| M-13 | 备份恢复演练 | 仅恢复 catalog 旧备份时 pin 缺失被检出；完整恢复后所有 pin 可解析 | `PROPOSED` |
| M-14 | 安全 | 报告/台账/导出中无凭据、无绝对路径；日志不打印术语笔记全文 | `PROPOSED` |

## 12. 执行检查表（未来执行 agent 的最小步骤）

1. 阅读并确认 [GLOSSARY_DATA_MODEL.md](./GLOSSARY_DATA_MODEL.md)、[GLOSSARY_PROJECT_RELATIONSHIP.md](./GLOSSARY_PROJECT_RELATIONSHIP.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN.md](./GLOSSARY_API_AND_INTERFACE_DESIGN.md) 与 [ARCHITECTURE_DECISION_RECORDS.md](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)（规划中）中已批准的决策；未批准项不得开工。`PROPOSED`
2. 实现并测试 catalog 适配器、`GlossaryRepository`、迁移工具、反向导出工具与影子比较器；全部用临时目录与合成 fixture 测试，不接触真实私有数据。`PROPOSED`
3. 在临时工作区构造 CLI/Desktop/Web 三端 legacy fixture（可由现有测试夹具风格生成）跑通 M-01…M-14；记录实际输出与耗时（性能数值以实测为准）。`PROPOSED`
4. 向用户提交 Gate 0 申请（范围、时间窗、备份计划、回滚演练结果）；获批准后才对真实数据执行备份与 dry-run。`PROPOSED`
5. 逐门执行并产出 `inventory.json`、`dry-run-report.json`、`reconciliation-report.json`、影子差异报告、`cutover-record.json`；任何门未过即停止并按 §8 回滚到 legacy。`PROPOSED`

> 关联文档：[GLOSSARY_TARGET_ARCHITECTURE.md](./GLOSSARY_TARGET_ARCHITECTURE.md)、[GLOSSARY_DATA_MODEL.md](./GLOSSARY_DATA_MODEL.md)、[GLOSSARY_PROJECT_RELATIONSHIP.md](./GLOSSARY_PROJECT_RELATIONSHIP.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN.md](./GLOSSARY_API_AND_INTERFACE_DESIGN.md)、[GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)；规划中的 [RISK_AND_ROLLBACK_PLAN.md](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)、[REFACTORING_BATCHES.md](../implementation-roadmap/REFACTORING_BATCHES.md)、[TESTING_AND_BENCHMARK_STRATEGY.md](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)、[MASTER_REFACTORING_PLAN.md](../refactoring/MASTER_REFACTORING_PLAN.md)；Stage 3 [TERMINOLOGY_SYSTEM.md](../../knowledge/translation/TERMINOLOGY_SYSTEM.md)、[DATA_MODEL.md](../../knowledge/data-model/DATA_MODEL.md)、[STATE_MACHINE.md](../../knowledge/data-model/STATE_MACHINE.md)、[STABILITY_REVIEW.md](../../audit/STABILITY_REVIEW.md)。
