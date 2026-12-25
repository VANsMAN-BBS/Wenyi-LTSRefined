# 术语库与项目关系设计（GLOSSARY_PROJECT_RELATIONSHIP）

> 状态：Stage 4 术语表专项关系设计（静态源码调查/架构设计；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；设计/迁移决策均为 `PROPOSED`（未获批准）

## 1. 关系模型总览

目标关系：**EPUB 项目（project）↔ 术语库（glossary library）为多对多（M:N）**；关联本身是一等实体 `glossary_project_link`（带优先级、启用、固定策略与合并策略），项目还可以对某个库的术语写 `glossary_project_override`；项目与库之间的“合并结果”固化为不可变快照 `glossary_snapshot(kind='project_view')`，运行任务再通过项目工件 `glossary/pins/<task_id>.json` 固定到某个快照。库内部是 `term → sense / alias / note_fact` 的一对多结构（详见 [GLOSSARY_DATA_MODEL.md](./GLOSSARY_DATA_MODEL.md)）。

```mermaid
erDiagram
    PROJECT ||--o{ PROJECT_GLOSSARY_LINK : "attaches (0..n)"
    GLOSSARY_LIBRARY ||--o{ PROJECT_GLOSSARY_LINK : "used by (0..n)"
    PROJECT ||--o{ PROJECT_GLOSSARY_OVERRIDE : "overrides"
    GLOSSARY_LIBRARY ||--o{ PROJECT_GLOSSARY_OVERRIDE : "overridden in"
    PROJECT ||--o{ TASK_GLOSSARY_PIN : "pins per task"
    GLOSSARY_SNAPSHOT ||--o{ TASK_GLOSSARY_PIN : "pinned as"
    GLOSSARY_SNAPSHOT ||--o{ SNAPSHOT_TERM : "freezes"
    GLOSSARY_SNAPSHOT ||--o{ SNAPSHOT_CONFLICT : "records merge conflicts"
    GLOSSARY_LIBRARY ||--o{ GLOSSARY_TERM : "owns"
    GLOSSARY_TERM ||--o{ GLOSSARY_SENSE : "has senses"
    GLOSSARY_TERM ||--o{ GLOSSARY_ALIAS : "has aliases"
    GLOSSARY_TERM ||--o{ GLOSSARY_NOTE_FACT : "has facts"
    PROJECT_GLOSSARY_LINK }o--o| GLOSSARY_SNAPSHOT : "may pin release"
    PROJECT_GLOSSARY_LINK ||--o{ PROJECT_GLOSSARY_OVERRIDE : "scoped to"

    PROJECT {
        string project_id PK
        string platform "web | desktop | cli"
        string source_lang
        string target_lang
        string source_sha256
    }
    GLOSSARY_LIBRARY {
        string library_id PK
        string name
        string source_lang
        string target_lang
        string status "active | archived | deleted"
        int revision
    }
    PROJECT_GLOSSARY_LINK {
        string project_id PK
        string library_id PK
        int priority "smaller = higher precedence"
        int enabled
        string pin_policy "follow | pinned"
        string pinned_snapshot_id FK "nullable"
        string merge_policy "priority"
        string created_at
        string updated_at
    }
    PROJECT_GLOSSARY_OVERRIDE {
        string override_id PK
        string project_id
        string library_id FK "nullable for add"
        string source_key
        string action "replace | suppress | add"
        string target
    }
    GLOSSARY_SNAPSHOT {
        string snapshot_id PK
        string kind "library_release | project_view"
        string project_id "nullable"
        string digest
        int term_count
        string provenance_json
    }
    SNAPSHOT_TERM {
        string snapshot_id PK
        int position PK
        string source
        string target
        string origin "library | override | project_add"
        int priority
    }
    SNAPSHOT_CONFLICT {
        int id PK
        string snapshot_id FK
        string source_key
        string existing_target
        string proposed_target
        string winner
    }
    TASK_GLOSSARY_PIN {
        string task_id PK
        string project_id
        string snapshot_id FK
        string digest
        string pin_policy
        string renderer_version
    }
    GLOSSARY_TERM {
        string term_id PK
        string library_id FK
        string source
        string source_key
        int position
    }
    GLOSSARY_SENSE {
        string sense_id PK
        string term_id FK
        string target
        int is_default
    }
    GLOSSARY_ALIAS {
        string alias_id PK
        string term_id FK
        string alias
    }
    GLOSSARY_NOTE_FACT {
        string fact_id PK
        string term_id FK
        string text
    }
```

> 图中 `TASK_GLOSSARY_PIN` 是**项目侧工件**的逻辑实体（`glossary/pins/<task_id>.json`），不是 catalog 表；`PROJECT` 也不是 catalog 表，只用于表达关系。`PROPOSED`

## 2. 关联实体字段与约束

### 2.1 `glossary_project_link`（catalog 表；PK `(project_id, library_id)`）

| 字段 | 类型 | 语义 | 约束/默认 | 标记 |
| --- | --- | --- | --- | --- |
| `project_id` | TEXT | 项目在该平台内的稳定标识：Web 为 `projects.id`；Desktop 为 `pid`（目录名即 ID，`paths.py:47-49`，`VERIFIED`）；CLI 为首次关联时生成并写入项目工件 `glossary/project.json` 的 `prj_…` | 非空；**不建**指向项目表的外键，避免级联删除库；唯一性由 PK 保证 | `PROPOSED` |
| `library_id` | TEXT | 被关联的库 | FK → `glossary_library(library_id)`；库为 `deleted` 时禁止新 attach | `PROPOSED` |
| `priority` | INTEGER | 合并优先级，**数值越小越优先**；默认 100；同值时按 `library_id` 升序决胜 | `CHECK (priority >= 0)`（建议实现时补充） | `PROPOSED` |
| `enabled` | INTEGER/BOOL | 是否参与新快照构建；禁用后保留配置与历史快照 | 默认 1 | `PROPOSED` |
| `pin_policy` | TEXT | `follow`：新任务用“最新发布/最新 revision 构建的视图快照”；`pinned`：新任务用 `pinned_snapshot_id` 指向的库发布快照（单库场景）或固定的项目视图快照 | `IN ('follow','pinned')`；`pinned` 必须有 `pinned_snapshot_id` | `PROPOSED` |
| `pinned_snapshot_id` | TEXT | 可选；指向 `glossary_snapshot`。语义：当项目只有一个启用库时可直接 pin 该库 release；多库时建议 pin 项目视图快照（由 `GlossarySnapshotService` 校验快照覆盖的库集合） | FK；`CHECK (pin_policy <> 'pinned' OR pinned_snapshot_id IS NOT NULL)` | `PROPOSED` |
| `merge_policy` | TEXT | 预留；当前仅 `priority` | 默认 `priority` | `PROPOSED` |
| `created_at`/`updated_at` | TEXT | UTC ISO-8601 | 非空 | `PROPOSED` |
| `created_by` | TEXT | `user`/`import`/`migration` 等审计来源 | 默认 `''` | `PROPOSED` |

**复合键与索引**：`PRIMARY KEY (project_id, library_id)` 保证同一项目对同一库只有一条关联；`INDEX (library_id, enabled)` 支撑“哪些项目在用这个库”；`(project_id, enabled, priority)` 可加索引支撑“项目启用库按优先级列出”。`PROPOSED`

### 2.2 `glossary_project_override`（catalog 表；PK `override_id`）

| 字段 | 语义 | 标记 |
| --- | --- | --- |
| `project_id` + `library_id` + `source_key` + `sense_key` | 唯一覆盖目标：`replace`/`suppress` 必须绑定一个库；`add` 的项目本地词 `library_id IS NULL`，按 `(project_id, source_key)` 唯一（部分唯一索引） | `PROPOSED` |
| `action` | `replace`：替换该库来源术语在**本项目视图**中的译法/读音/笔记；`suppress`：在本项目视图中屏蔽该词（不进入提示）；`add`：项目本地新增词（不写入共享库） | `PROPOSED` |
| `target`/`reading`/`type`/`aliases_json`/`note` | 覆盖或新增的内容（`suppress` 时忽略） | `PROPOSED` |
| `created_at`/`updated_at` | 审计时间 | `PROPOSED` |

覆盖只影响本项目视图快照与之后启动的任务；不会修改库本身，也不会影响其他项目。`PROPOSED`

### 2.3 `glossary/pins/<task_id>.json`（项目工件）

`{schema_version, task_id, project_id, snapshot_id, digest, pinned_at, pin_policy, renderer_version, inputs_digest}`；任务 ID 由任务调度/运行标识生成（见规划中的 [TASK_SCHEDULING_REDESIGN.md](../refactoring/TASK_SCHEDULING_REDESIGN.md)）。`PROPOSED`

## 3. 应用层 attach / detach 语义

**attach（`GlossaryLinkService.attach_library(project_id, library_id, priority, pin_policy, pinned_snapshot_id, expected_link_revision, request_id)`）**

1. 校验库存在且 `status='active'`（或允许只读使用 `archived`，默认允许并给出提示）；库语言对与项目不一致时返回警告（`allow_language_mismatch` 可强制）。`PROPOSED`
2. 幂等：若 `(project_id, library_id)` 已存在且配置相同，返回现状；配置不同则要求调用方改用 `update_link`（避免静默覆盖）。`PROPOSED`
3. 同一事务写 link、写审计事件 `link.attached`（不推进库 `revision`，但记录 `link_epoch`/项目视图失效标记）、构建或复用当前项目视图快照（除非 `defer_snapshot=true`）。`PROPOSED`
4. 返回 `{link, view_snapshot_id, digest, warnings, conflicts_opened}`；已有运行任务不受影响（它们持有旧 pin）。`PROPOSED`

**detach（`detach_library(project_id, library_id, *, remove_overrides=true, request_id)`）**

1. 删除 link（以及该项目对该库的 overrides，默认 `remove_overrides=true`；否则保留但标记不可达）。`PROPOSED`
2. 写审计 `link.detached`；不删除库、不删除历史快照；**被历史 pin 引用的快照必须保留**，直到没有 pin 引用且满足保留策略。`PROPOSED`
3. 下一次任务启动时构建新的项目视图快照；未完成的旧任务继续使用其 pin。`PROPOSED`

**update_link**：调整 `priority`/`enabled`/`pin_policy`/`pinned_snapshot_id`，带 `expected_updated_at` 乐观校验；变更后项目视图快照“标脏”，下次构建/任务启动时重建（旧快照不变）。`PROPOSED`

**并发**：同一项目的 attach/detach/update 在 catalog 单写事务内串行；与库编辑并发时，快照构建读到的是某一已提交的库 revision，并在快照 `provenance_json` 中记录实际使用的 revision，不阻塞库编辑。`PROPOSED`

## 4. 多库合并与优先级（查询时/快照构建时）

**核心决策**：合并在**快照构建时**完成并冻结，而不是在每次查询/每批翻译时动态合并；这样任务读取稳定、可复现、可缓存。`PROPOSED`

**确定性算法（`build_project_view(project_id, options)`）**

1. 取 `enabled=1` 的 link，按 `(priority ASC, library_id ASC)` 排序；跳过 `deleted` 库；`archived` 库默认跳过（除非 link 带 `include_archived=true`，实现可作为 link 扩展列，当前默认跳过并返回提示）。`PROPOSED`
2. 确定每个库的输入：`pin_policy='pinned'` 且快照覆盖该库时用 `pinned_snapshot_id` 对应的行；否则用该库“最新 `library_release`（若项目策略 `follow=release`）”或“按当前 `revision` 即时冻结的行（若策略 `follow=latest`）”。两种策略二选一由 ADR 决定；默认建议 `follow` 指“最新已发布 release”，未发布过 release 的库在 attach 时自动生成首个 release。`PROPOSED`
3. 收集所有库的 active 行（term `status ∈ {ok, conflict}`，sense 取默认；`conflict` 术语按“已确立 target”进入主行并保留冲突标记；`candidate` 默认不进入，除非 `include_candidates=true`）。`PROPOSED`
4. 应用项目覆盖（按 `source_key` 索引）：
   - `add`：生成 `origin='project_add'` 行，追加在末尾（按 `override.created_at` 排序）；
   - `suppress`：从结果中移除该 `source_key`（若来自多个库则全部移除）并记录 `snapshot_conflict`/审计原因；
   - `replace`：替换指定库来源行的 `target/reading/note`，保留其位置与 `origin='override'`。
5. 按 `source_key` 合并：首次遇到（最高优先级库）的行成为主行；后续库若 `target` 相同则合并别名（保持出现顺序去重）并把笔记按库优先级追加（受预算约束）；若 `target` 不同，则记入 `glossary_snapshot_conflict`（`winner='existing'`，`reason='priority'`），并可选在 `glossary_conflict` 登记 `cross_library` 行（`record_conflicts=true`，默认 true，幂等去重）。`PROPOSED`
6. 排序：按库优先级分块；块内按库内 `position`；`replace` 行保持原位置；`project_add` 行在末尾。legacy 单库快照即“一个库块 + 原插入序”，与现有提示顺序一致。`PROPOSED`
7. 计算 `inputs_digest` 与快照 `digest`；若已有相同 `inputs_digest` 的 `project_view` 快照则复用（幂等）；否则插入 `glossary_snapshot` + `glossary_snapshot_term` + `glossary_snapshot_conflict`。`PROPOSED`

**优先级规则摘要**：`项目 override（replace/suppress/add） > 库 priority（数值小者优先） > 库内默认 sense > 库内 position 较小者`；并列库按 `library_id` 字典序；任何落选的不同 target 都不丢弃，进入快照冲突记录与（可选）冲突表。`PROPOSED`

**查询时**：消费方不再看到多个库；`GlossaryQueryService` 只针对 `snapshot_id` 提供 `get_terms`、`match_text`、`match_many`、`render_legacy` 等。项目视图的“当前可用术语”页面展示由最新项目视图快照或即时预览视图提供，并标注每行来源库/覆盖/优先级。`PROPOSED`

## 5. 生命周期

### 5.1 关联与快照生命周期（流程图）

```mermaid
flowchart TD
    L0["库 L: active (revision r)"] -->|"attach_library(project P, priority p)"| L1["link 行写入 + 审计 link.attached"]
    L1 --> S0{"已有相同 inputs_digest 的 project_view 快照?"}
    S0 -->|"是"| S1["复用 snapshot_id"]
    S0 -->|"否"| S2["构建 project_view 快照\n(库行 + overrides -> 合并/冲突 -> 排序 -> digest)"]
    S1 --> T0["任务启动 pin_for_task(P, task)"]
    S2 --> T0
    T0 --> T1["写入 P 的 glossary/pins/<task>.json"]
    T1 --> R0["任务只读 snapshot_id + digest"]
    L0 -->|"库编辑提交: revision r+1 + 审计"| L2["新 release/快照可见"]
    L2 -->|"下一次任务启动"| S0
    L0 -->|"archive_library"| L3["status=archived; 新快照默认跳过; 历史快照/pin 仍可读"]
    L3 -->|"delete_library(force=false)"| L4{"存在 link?"}
    L4 -->|"是"| L5["拒绝: 先 detach 全部项目"]
    L4 -->|"否"| L6["墓碑 status=deleted; 行软删; 快照保留"]
    L1 -->|"detach_library"| D1["删除 link 与 overrides; 审计; 库不变"]
    P0["项目删除"] --> D2["尽力 detach_all(P) + 删除 pin 工件"]
    D2 --> D3["库/快照/审计保留; 若绕过则产生无害孤儿 link"]
```

### 5.2 库删除/归档对项目的影响

| 库事件 | 对已关联项目的影响 | 对运行中任务的影响 | 对历史数据的影响 | 标记 |
| --- | --- | --- | --- | --- |
| 归档库 | 新快照默认不再包含该库；已有项目页提示“库已归档”；`pinned` 到旧 release 的 link 仍可读该快照 | 无（任务读旧 pin） | 历史快照、pin、审计全部保留 | `PROPOSED` |
| 删除库（无 link） | 无 | 无 | 墓碑与快照保留到保留期 | `PROPOSED` |
| 删除库（有 link） | 默认拒绝，返回 `GlossaryLinkExistsError` 与关联项目列表；`force=true` 时原子删除所有 link/overrides，受影响项目下一次构建视图快照时不再含该库 | 无（旧 pin 快照保留） | 审计记录强制解除列表 | `PROPOSED` |
| 恢复归档库（`restore_library`） | link 保持，新快照重新包含（`enabled` 不变） | 无 | 审计 | `PROPOSED` |

### 5.3 项目删除 / 重建 / 迁移 / 恢复

| 项目事件 | 处理 | 库侧结果 | 标记 |
| --- | --- | --- | --- |
| 项目删除（Web 删除 project 行、Desktop 删除项目目录、CLI 删除运行目录） | 项目删除服务先调用 `GlossaryLinkService.detach_all(project_id)`（幂等）；随后删除项目数据 | 库、术语、审计、release 快照不受影响；project_view 快照按保留策略保留；link/override 被删除并写审计 | `PROPOSED` |
| 项目删除时调用失败/离线删除 | 无操作；link 成为孤儿 | 库仍可用；Web 通过 `projects` 表反连接检测孤儿 link；Desktop/CLI 在 `prune` 时按项目登记/目录存在性提示清理；孤儿 link 不参与任何其他项目 | `PROPOSED` |
| 项目重建（重新 prepare/重新导入同一本书） | 新项目或同一 `project_id` 重新 attach；`project_id` 变化时旧 link 成孤儿并清理；同一 ID 时沿用 link | 库不变；旧快照按 digest 可复用 | `PROPOSED` |
| 项目迁移（CLI→Desktop 导入、后端切换） | 迁移工具读取项目工件 `glossary/project.json` 与 pin 记录；在新平台按名称/ID 映射库并 attach，或导入库导出文件；pin 快照按 digest 匹配，匹配不到则以新视图快照重建并记录 | 源平台库不变；目标平台创建/复用库（ID 相同则合并策略由导入模式决定） | `PROPOSED` |
| 项目恢复（Desktop 备份/升级回滚、工作区恢复） | 项目状态与 `glossary/pins/*` 恢复；catalog 由 workspace 备份同步恢复，或按 digest 在现有 catalog 中重新解析快照；无法解析的 pin 标记 `pin_unresolved` 并要求重建任务 | 若 catalog 回滚到较旧备份，可能出现 pin 指向不存在快照：启动时校验并报可操作错误，不静默改用新术语 | `PROPOSED` |
| 工作区恢复旧修订（`WorkspaceStorage`） | 旧修订携带 `Book.terms` 快照，但目标架构下工作区不再直接替换共享库；恢复旧修订只影响项目覆盖/项目本地库的修订状态 | 共享库不变 | `PROPOSED` |

### 5.4 任务固定（task pin）时序

1. 任务调度器创建任务时生成 `task_id`（或使用已持久化的运行 ID）。`PROPOSED`
2. 任务准备阶段调用 `GlossaryPinStore.get_pin(project_id, task_id)`；存在则直接使用（续跑/重试）；不存在则调用 `GlossarySnapshotService.ensure_project_view(project_id, policy)` 并写 pin。`PROPOSED`
3. 翻译、标题、Review、Precision 都从 pin 读取同一快照；Review 指纹 = 快照 digest + 旧格式兼容指纹；续跑时若发现库/项目关联已变但 pin 未变，继续使用旧快照（不重算）。`PROPOSED`
4. 用户显式 `re-pin(task_id)`：仅在任务未完成且用户确认后允许；写新 pin 并记录 `glossary.task_repinned` 事件，相关缓存指纹随新快照变化而失效。`PROPOSED`

## 6. 关键查询（SQL 草案；SQLite/PG 通用，`?` 占位符）

```sql
-- Q1: 项目 P 启用的库（按优先级）
SELECT l.library_id, l.name, l.status, l.revision,
       k.priority, k.pin_policy, k.pinned_snapshot_id
FROM glossary_project_link k
JOIN glossary_library l ON l.library_id = k.library_id
WHERE k.project_id = ? AND k.enabled = 1
ORDER BY k.priority ASC, k.library_id ASC;

-- Q2: 正在使用库 L 的项目（含被禁用的关联）
SELECT project_id, priority, enabled, pin_policy, pinned_snapshot_id
FROM glossary_project_link
WHERE library_id = ?
ORDER BY project_id;

-- Q3: 库 L 当前 revision 的术语行（构建快照输入）
SELECT t.term_id, t.source, t.source_key, t.reading, t.type, t.gender, t.position,
       s.sense_id, s.sense_key, s.target, s.is_default, s.status AS sense_status,
       t.status AS term_status, t.confidence, t.provenance_kind, t.provenance_ref
FROM glossary_term t
JOIN glossary_sense s ON s.term_id = t.term_id
WHERE t.library_id = ? AND t.deleted_at IS NULL
  AND s.status <> 'deprecated'
ORDER BY t.position, s.position;

-- Q4: 项目 P 对库 L 的覆盖
SELECT override_id, source_key, action, sense_key, target, reading, type, aliases_json, note
FROM glossary_project_override
WHERE project_id = ? AND library_id = ?;

-- Q5: 项目 P 的最新项目视图快照
SELECT snapshot_id, digest, term_count, created_at
FROM glossary_snapshot
WHERE kind = 'project_view' AND project_id = ?
ORDER BY created_at DESC, snapshot_id DESC
LIMIT 1;

-- Q6: 读取某快照的提示行（有序）
SELECT position, source, target, reading, type, gender, aliases_json, note_guidance, status, origin
FROM glossary_snapshot_term
WHERE snapshot_id = ?
ORDER BY position;

-- Q7: 某个 pin 是否仍被引用（用于快照清理）
-- 本地/Web 由项目侧 pin 索引提供 snapshot_id 集合，清理时先排除这些集合。
```

> 说明：Q3 的 JOIN 在“一个 term 多个非默认 sense”时返回多行；快照构建默认只取 `is_default=1` 或唯一 active sense，其余 sense 仅在显式 `include_all_senses` 时输出到快照的扩展字段（当前快照表每 `source_key` 仅一行，不存多义项；多义项选择由 override 的 `sense_key` 在构建时完成）。`PROPOSED`

## 7. 与现有工作区编辑/发布的关系

现状（`VERIFIED`）：工作区私有分支通过 `seed_terms` 物化一份 `glossary.db`（`storage/workspace.py:55-58`），`glossary.add/update/delete` 在 `Book.terms` 上重放（`editing/models.py:119-138`；`editing/workspace.py:144-180, 248-286`），发布时把完整 `terms` 列表作为 after-image 写入 `workspace-publications/<sha>.json` 并在 `_finish` 里 `_replace_terms` 整表替换正式项目术语库，必要时重排 `rowid`（`workspace.py:63-95, 151-187`）。这是“工作区修订 → 整表替换 → 可能改变提示顺序”的耦合点（审计 G-12）。

目标（`PROPOSED`）：

1. 工作区修订中的术语编辑不再直接整表替换库；编辑对象改为**项目视图覆盖层**：`glossary.add` → `override(action='add')`（或显式“加入某库”作为独立动作，默认不写共享库）；`glossary.update` → 对来源库写 `override(action='replace')`（若编辑的是项目本地词则改 add 行）；`glossary.delete` → 对来源库写 `override(action='suppress')` 或删除 add 行。`PROPOSED`
2. 修订快照仍保存 `terms` 列表（兼容旧修订与显示），发布时把“覆盖层差异”作为发布镜像的一部分，在项目状态事务内应用；**库本体只经 `GlossaryRepository` 显式库管理/导入/候选准入修改**。`PROPOSED`
3. 发布完成后项目视图快照标脏；新任务按新视图快照运行，运行中任务保持旧 pin。`PROPOSED`
4. 迁移期（feature flag = `legacy`）保持现状；`shadow` 期把工作区编辑同时算成 legacy terms 与目标 override 并比较两者渲染结果；`library` 期切换为上述语义。具体开关与回滚见 [GLOSSARY_MIGRATION_PLAN.md](./GLOSSARY_MIGRATION_PLAN.md)。`PROPOSED`

## 8. Web / Desktop / CLI 一致性

| 维度 | Web | Desktop | CLI | 标记 |
| --- | --- | --- | --- | --- |
| 项目身份 | `projects.id` | `pid`（目录名） | `glossary/project.json` 中的 `prj_…`（首次关联/迁移时生成） | `PROPOSED` |
| Catalog | PG `glossary_*` 表 | `<workspace>/glossary/catalog.sqlite3` | `<state_dir>/glossary/catalog.sqlite3`（可覆盖） | `PROPOSED` |
| 项目删除清理 | 删除 project 行的同一服务调用 `detach_all`；FK 不级联到库 | `remove_project` 流程中调用 `detach_all`；catalog 独立于项目目录 | 删除运行目录前调用 `detach_all`；`prune-orphans` 子命令 | `PROPOSED` |
| Pin 工件 | `artifacts` 表键 `glossary/pins/<task>.json` | `state.sqlite3` artifacts | 运行目录 `artifacts/glossary/pins/<task>.json`（沿用 `ArtifactStorage` 键） | `PROPOSED` |
| 关联/覆盖管理入口 | HTTP + 共享 UI | 同左（本地 backend） | `wenyi glossary link/unlink/override` | `PROPOSED` |
| 迁移来源 | PG legacy `glossary`/`term_conflicts` | `state.sqlite3` 内同表 | `glossary.db` | `PROPOSED` |
| 备份 | PG 备份/恢复 | workspace 备份包含 `glossary/catalog.sqlite3` | 备份 `state_dir/glossary/` 与导出文件 | `PROPOSED` |

**一致性要求**：三端共享同一套应用服务与 DTO（放在 `wenyi_core`），平台差异只在端口适配器与装配；HTTP 路由与 CLI 命令调用相同服务方法；错误码与事件名统一（见 [GLOSSARY_API_AND_INTERFACE_DESIGN.md](./GLOSSARY_API_AND_INTERFACE_DESIGN.md)）。`PROPOSED`

## 9. 迁移与备份一致性

- **迁移期间**：legacy 术语仍留在各项目存储；catalog 生成 `legacy_migration` 来源的库与 link；双读影子窗口校验“legacy 渲染结果 = 目标快照经 legacy 渲染器的结果”（详见迁移计划 §6–§7）。`PROPOSED`
- **备份一致性**：catalog 与项目数据是两个存储单元，备份顺序应为“先备份 catalog（含快照），再备份项目（含 pin）”；恢复时若项目 pin 指向的 `snapshot_id` 不在 catalog 中，任务启动返回 `GlossarySnapshotMissing` 并提示重新 pin，绝不静默替换为最新快照。反向（catalog 有而项目无）无害。`PROPOSED`
- **迁移/备份的跨端边界**：Web 的 catalog 与项目同库，单次 PG 备份天然一致；本地两文件不共享事务，靠上述顺序与 pin 校验保证可诊断。`PROPOSED`

## 10. 验收场景（`PROPOSED`，供后续测试契约使用）

1. **多库合并**：项目 P 关联库 A（priority 10）与 B（priority 20），同词不同译法 → 视图快照主行取 A 的译法，`snapshot_conflict` 记录 B 候选，`cross_library` 冲突可查；调换优先级后重建快照结果反转。
2. **同优先级确定性**：priority 相同的两个库，合并结果始终按 `library_id` 升序，重复构建 `inputs_digest` 相同并复用快照。
3. **项目覆盖**：对库 A 的某词写 `replace` → 视图快照该行 `origin='override'`、位置不变；`suppress` 后该词从快照消失且不影响库 A 与其他项目；`add` 词追加末尾。
4. **任务固定**：任务 T1 pin 快照 S1；随后库 A 修改并生成 S2；T1 续跑仍读 S1；新任务 T2 读 S2；显式 re-pin 后 T1 记录事件并使用新快照。
5. **删除库**：库有 link 时删除被拒绝并列出项目；force 删除后项目下次构建不再包含该库，历史 pin 仍可读其快照。
6. **删除项目**：删除项目（含绕过 detach 的模拟）后库、术语、审计、快照仍在；孤儿 link 被 `prune` 检出；其他项目关联不受影响。
7. **库归档**：归档后新视图快照不包含该库；已有 `pinned` link 仍读旧 release；恢复归档后重新纳入。
8. **工作区发布**：工作区编辑某词并发布 → 仅该项目视图变化，库本体 revision 不变；发布前崩溃重放不重复写覆盖（幂等）。
9. **三端一致**：同一组场景在 CLI/Desktop/Web 的适配器契约测试中结果一致；错误码一致。
10. **备份恢复**：仅恢复 catalog 到较旧备份时，pin 指向缺失快照的任务启动失败并给出可操作错误；恢复完整备份后所有 pin 可解析。

> 关联文档：[GLOSSARY_TARGET_ARCHITECTURE.md](./GLOSSARY_TARGET_ARCHITECTURE.md)、[GLOSSARY_DATA_MODEL.md](./GLOSSARY_DATA_MODEL.md)、[GLOSSARY_MIGRATION_PLAN.md](./GLOSSARY_MIGRATION_PLAN.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN.md](./GLOSSARY_API_AND_INTERFACE_DESIGN.md)、[GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)；规划中的 [TASK_SCHEDULING_REDESIGN.md](../refactoring/TASK_SCHEDULING_REDESIGN.md)、[RISK_AND_ROLLBACK_PLAN.md](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)、[ARCHITECTURE_DECISION_RECORDS.md](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)；Stage 3 [DATA_FLOW.md](../../knowledge/data-model/DATA_FLOW.md)、[STATE_MACHINE.md](../../knowledge/data-model/STATE_MACHINE.md)、[DESKTOP_COMPONENTS.md](../../knowledge/components/DESKTOP_COMPONENTS.md)、[FRONTEND_ARCHITECTURE.md](../../knowledge/frontend/FRONTEND_ARCHITECTURE.md)。
