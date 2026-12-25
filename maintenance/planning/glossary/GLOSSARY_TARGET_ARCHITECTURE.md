# 术语表目标架构（GLOSSARY_TARGET_ARCHITECTURE）

> 状态：Stage 4 术语表专项架构设计（静态源码调查/架构设计；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；设计/迁移决策均为 `PROPOSED`（未获批准）

## 1. 目标、约束与非目标

**用户目标（输入）**：把术语表做成**不依赖任何翻译项目即可独立存在的长期资产**；项目删除后术语库仍存活；一个库可关联多个项目、一个项目可使用多个库并带优先级/冲突规则；保留 provenance/confidence/status/versioning；支持导入导出、缓存与批量查询、运行任务固定快照、迁移与备份。单用户、本地优先；除非证据要求，不引入微服务或分布式架构；在现有代码库内以模块化独立术语域 + 稳定接口落地。

**约束（`VERIFIED` 基线事实）**

1. 现有三个后端：CLI `FileStorage`（每运行目录 `glossary.db`）、Desktop `SqliteStorage`（每项目 `state.sqlite3`）、Web `PostgresStorage`（PG 表）。术语方法混在通用 `Storage` 协议中（`storage/protocol.py:86-98`；详见 [GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)）。
2. 提示词内容是缓存身份：修改 `steps/` 或提示渲染必须保持重构前后请求逐字节一致，除非有意改变语义（仓库 `AGENTS.md` 架构边界）。`render_glossary` 的输出格式与术语插入顺序因此是兼容性契约（`rendering.py:14-37`；`store.py:424-433`）。
3. Review 引擎只读术语快照，不得写术语库；Autofix 不得修改术语库（仓库 `AGENTS.md` 状态不变量）。
4. 单用户本地优先：CLI/Desktop 离线可用；Web 为单实例 PostgreSQL + 队列，不假定多租户 SaaS。
5. 不改变业务算法与提示语义是迁移期的默认要求；任何行为变化单独批准。

**非目标（本阶段 `PROPOSED` 不做）**：微服务拆分、独立术语服务器进程、跨设备实时同步、云托管多租户、术语自动写入正式译文、用确定性替换替代模型翻译、在迁移期重写匹配/抽取/笔记算法。

## 2. 方案比较

| 维度 | 方案 A：在现有“每项目术语表”内解耦 | 方案 B：独立术语域模型 + 独立目录存储/服务层（模块化单体） | 方案 C：独立术语服务/子系统（独立进程或独立数据库服务） |
| --- | --- | --- | --- |
| 核心做法 | 保留 `glossary` 表在项目库内，把表拆成“库模板 + 项目副本”，项目内增加多库引用表；库只是复制源 | 新建 glossary catalog（本地 SQLite / Web PG 表），含 library/term/sense/alias/audit/snapshot/conflict/link；通过 `GlossaryRepository` 等端口接入；项目只保存 link、override 与 task pin | 独立进程暴露 HTTP/RPC，自有 DB；CLI/Desktop/Web 都作为客户端 |
| 独立存活（项目删除后库仍在） | 部分：库是项目外副本，但共享/更新仍需复制，易漂移 | 满足：库与项目无生命周期绑定，项目删除只删 link/override/pin | 满足，但需运维另一个进程与数据目录 |
| 多项目多库/优先级 | 需在每项目副本上手工同步，规则分散 | 原生 M:N link + priority + override + 快照合并 | 同 B，但合并发生在服务端 |
| 一致性与事务 | 项目库内事务容易，跨项目“库更新”无法原子 | 单 catalog 事务：改术语、写审计、开/关冲突、生成快照可原子；SQLite WAL / PG 事务 | 服务端事务，但客户端与项目状态之间无共享事务，需补偿/幂等 |
| 迁移风险 | 最低（表内加列/加表） | 中：需迁移脚本、双读影子窗口、pin 切换 | 高：进程、网络、部署、离线打包、认证、失败重试 |
| 离线/单用户适配 | 好 | 最好：无新进程；CLI/Desktop 打开本地 catalog 文件即可 | 差：Desktop 需随包启动/守护服务；离线故障面增大 |
| 维护成本 | 初期低、长期高（共享逻辑在多处复制） | 中：新增一个领域包与三个适配器，但替换现有重复 SQL 后可降低净复杂度 | 高：多一套部署/监控/版本/升级/备份单元 |
| 可扩展性（多语言、sense、标签、共享库） | 受项目 schema 限制 | 好：库模型独立演进；接口稳定 | 最好（网络边界），但当前无跨进程消费者 |
| 失败模式 | 副本漂移、项目删除连带丢失 | 单文件/单库损坏影响所有库；靠备份+校验+导出缓解 | 服务不可用则全部阻塞；需服务发现/健康检查 |
| 结论 | 不满足“独立长期资产/多项目复用”的核心目标 | **推荐** | 仅在出现第二进程/多客户端并发直连需求时作为 B 的可选演进 |

**推荐：方案 B（`PROPOSED`）**。理由：单用户本地优先下，独立“域 + 端口 + 适配器”已足以解耦生命周期；SQLite catalog 文件（CLI/Desktop）与 PG 表（Web）沿用现有技术栈，不新增运行单元；同时把 `GlossaryRepository` 设计成传输无关，使未来若真需要独立服务，只需换适配器（方案 C 作为可逆演进而非起点）。

## 3. 推荐方案 B 的总体架构

```mermaid
flowchart TB
    subgraph Clients["入口层"]
        WEB["Web 前端 packages/ui"]
        DESK["Desktop 前端 + local_backend"]
        CLI["CLI wenyi glossary"]
        SHARED["共享 HTTP 路由 wenyi_backend/routers/glossary.py"]
    end
    subgraph App["应用服务层（wenyi_core/glossary_domain 或等价包）"]
        LIB["GlossaryLibraryService<br/>库/术语/义项/别名/笔记/审计"]
        LINK["GlossaryLinkService<br/>项目↔库关联、优先级、覆盖"]
        SNAP["GlossarySnapshotService<br/>发布快照、项目视图快照、task pin"]
        QRY["GlossaryQueryService<br/>读取、匹配、批量、渲染适配"]
        CONF["GlossaryConflictService<br/>冲突查询与原子解决"]
        IO["GlossaryImportExportService<br/>导入任务、导出、迁移"]
    end
    subgraph Ports["端口（Protocol）"]
        REPO["GlossaryRepository"]
        LINKP["GlossaryLinkRepository"]
        SNAPP["GlossarySnapshotStore"]
        PINP["GlossaryPinStore<br/>(项目工件)"]
        RENDER["GlossaryPromptAdapter"]
    end
    subgraph Adapters["适配器"]
        SQLITE["SQLiteGlossaryCatalog<br/>CLI state_dir / Desktop workspace"]
        PG["PostgresGlossaryCatalog<br/>Web PG"]
        PROJ["项目工件适配器<br/>ArtifactStorage / Project DB"]
    end
    subgraph Consumers["领域消费方（只读快照）"]
        TR["Translation / Title / Precision"]
        REV["Review / Evidence"]
        EDT["Editing / Workspace 发布"]
        EXT["抽取候选写入（经 Conflict/Candidate 端口）"]
    end

    WEB --> SHARED
    DESK --> SHARED
    SHARED --> LIB
    SHARED --> LINK
    SHARED --> CONF
    SHARED --> IO
    CLI --> LIB
    CLI --> LINK
    CLI --> IO
    LIB --> REPO
    LINK --> LINKP
    SNAP --> SNAPP
    SNAP --> PINP
    QRY --> SNAPP
    QRY --> RENDER
    CONF --> REPO
    CONF --> SNAPP
    IO --> REPO
    IO --> SNAPP
    REPO --> SQLITE
    REPO --> PG
    LINKP --> SQLITE
    LINKP --> PG
    SNAPP --> SQLITE
    SNAPP --> PG
    PINP --> PROJ
    TR -->|"读取 task 固定快照"| QRY
    REV -->|"读取固定快照 + 证据适配"| QRY
    EDT -->|"经 LinkService 写 override / 生成新快照"| LINK
    EXT -->|"propose_candidate（带来源/置信度）"| CONF
```

**分层规则（`PROPOSED`）**

1. 应用服务只依赖端口与 DTO，不导入 SQLite/PG/HTTP 框架；适配器实现端口。
2. 消费方（翻译、Review、Precision、标题、编辑）只通过**只读快照接口**取术语，不再直接调用 `Storage.all_terms()` 或打开 `GlossaryStore`。
3. 写入方只有三类：库管理/导入（人工或导入任务）、抽取候选准入（生成候选/冲突，不直接覆盖已确认译法）、项目覆盖（显式用户操作）。每类都写审计事件并推进库 `revision`。
4. `Storage` 协议保留旧术语方法作为兼容门面，内部委托到新端口；新代码不再新增对 `Storage` 术语方法的依赖。

## 4. 限界上下文与所有权

| 限界上下文 | 拥有（写） | 读取 | 对外接口 | 标记 |
| --- | --- | --- | --- | --- |
| 术语库管理（Library Management） | `glossary_library`、`glossary_term`、`glossary_sense`、`glossary_alias`、`glossary_note_*`、`glossary_audit_event`、`glossary_tag*`、`revision` | 自身 | `GlossaryLibraryService` / `GlossaryRepository` | `PROPOSED` |
| 快照与版本（Snapshot & Release） | `glossary_snapshot`、`glossary_snapshot_term`、`glossary_snapshot_conflict`、`glossary_release`（或快照 kind） | 库、link、override | `GlossarySnapshotService` / `GlossarySnapshotStore` | `PROPOSED` |
| 项目关联（Project Association） | `glossary_project_link`、`glossary_project_override` | 库元数据、快照 | `GlossaryLinkService` / `GlossaryLinkRepository` | `PROPOSED` |
| 冲突（Conflict） | `glossary_conflict`、库内 sense 变更（经原子操作） | 库、link、override | `GlossaryConflictService` | `PROPOSED` |
| 检索/匹配/渲染（Retrieval） | 无（只读 + 可失效缓存） | 快照、渲染器版本 | `GlossaryQueryService`、`GlossaryPromptAdapter` | `PROPOSED` |
| 导入/导出/迁移（Exchange） | `glossary_import_job`、导入报告；迁移台账 | 库、快照 | `GlossaryImportExportService` | `PROPOSED` |
| 翻译消费（Translation） | 自己的 task pin、章节与检查点 | 固定快照 | `GlossaryPinStore.pin_for_task` + 只读查询 | `PROPOSED` |
| Review（审阅） | 审阅结果/证据缓存；**不写术语** | 固定快照（与任务启动时一致） | 只读查询 + 证据适配 | `PROPOSED` |
| 工作区编辑与发布（Editing） | 项目修订、`glossary.*` 编辑操作转为 override/项目本地库变更；发布后生成新快照 | link、快照 | `GlossaryLinkService`（不直接改库） | `PROPOSED` |

**所有权判据**：库数据只由 `GlossaryRepository` 所在 catalog 拥有；项目状态库只拥有 link 的镜像缓存（若有）、override、task pin 与运行结果；二者不共享事务，跨边界一致性用“快照不可变 + 显式版本校验 + 幂等操作”保证。

## 5. 关键语义

### 5.1 快照、任务固定与更新可见性

- **库快照（library snapshot / release）**：不可变、内容寻址（`digest` = 规范化 JSON 行的 SHA-256）；记录 `library_id`、`library_revision`、`term_count`、`created_at`。库的任何变更（术语/义项/别名/笔记/状态/合并/拆分/删除）在同一事务内推进 `revision` 并写审计；发布快照是显式动作（人工发布或策略自动发布）。
- **项目视图快照（project view snapshot）**：按项目当前启用的 link、优先级、override 对若干库快照做确定性合并后的不可变结果；记录 `project_id`、参与的 `(library_id, revision/snapshot_id)`、`digest`、有序术语行与合并时发现的跨库冲突。项目视图快照也存入 glossary catalog（与库同库），便于审计和跨端读取。
- **任务固定（task pin）**：任务（翻译运行、Review 运行、Precision 计划、导出/工作区私有运行）开始时调用 `GlossaryPinStore.pin_for_task(project_id, task_id, policy)`：若项目存在 pin 策略 `follow`，先确保最新项目视图快照存在（或按当前 revision 构建），再把 `snapshot_id + digest + project_revision` 写入项目工件 `glossary/pins/<task_id>.json`；`pinned_release` 策略则使用 link 指定的 release。任务运行期间只读该快照，**不再读取可变库表**。
- **更新可见性**：库编辑提交后立即影响“之后构建”的项目视图快照；已固定快照的任务、已完成的 Review 结果（其指纹绑定旧快照）与已生成的 Precision 计划不受影响；续跑任务沿用原 pin（除非用户显式 `re-pin`，该动作记录事件并需重新校验缓存指纹）。`PROPOSED`
- **快照读取**：`get_snapshot(snapshot_id)` 返回不可变行集；`render` 在快照上按显式 `position` 排序，而不是数据库 `rowid`，因此快照一经生成，提示顺序永久稳定。

### 5.2 合并与优先级（跨库）

1. 只考虑 `enabled=1` 且项目/库状态允许的 link；按 `priority` 升序（数值小者优先），并列时按 `library_id` 升序，保证确定性。
2. 对每个规范化 `source_key` 收集各库的 active sense；项目 `override` 优先级最高（`replace` 替换目标，`suppress` 屏蔽该词，`add` 增加项目本地词）。
3. 同一库内默认取 `is_default=1` 的 sense；无默认时若仅一个 active sense 取之；多个候选且无默认则记跨库/库内冲突并默认保留 `position` 最小者（旧译法保护），其余进入冲突列表。
4. 跨库不同 target：优先级高者进入快照主行，其余进入 `glossary_snapshot_conflict`（并在 `glossary_conflict` 中登记 `cross_library` 行供人工处理）；相同 target 的别名/笔记合并进快照（别名去重、笔记按库优先级拼接并受预算约束）。
5. 顺序：按库优先级分块，块内按快照 `position` 升序；被 override 替换的词保留原位置；`add` 词追加在末尾。迁移期对 legacy 单库快照保持原插入序，确保渲染逐字节一致。

### 5.3 并发与一致性

- **单写者模型**：每个 catalog 是单写者事务域。SQLite 使用 WAL + `busy_timeout` + `BEGIN IMMEDIATE`；PG 沿用 `state_lock` 事务/advisory lock 风格。`VERIFIED` 现有机制可复用（`store.py:253-257`；`storage_pg.py:850-852`）。
- **乐观版本**：写操作带 `expected_revision`（库级）或 `expected_updated_at`（link/override）；不匹配返回 `GlossaryVersionConflict`，由调用方重读后重试，不做静默覆盖。
- **原子冲突解决**：`resolve_conflict(conflict_id, resolution)` 在同一事务内更新目标 sense/新建 sense、写审计、关闭关联冲突、推进 `revision`；不再拆成两个 API。
- **幂等**：`attach`/`detach`/导入批次/候选提议带幂等键（`request_id`/内容哈希）；重试不重复写审计或冲突。
- **跨存储边界**：任务 pin 写入项目工件与快照生成不是同一事务；顺序固定为“先确保快照存在并落库 → 再写 pin 工件 → 任务开始”，中途崩溃时重试可复用同 digest 快照。`PROPOSED`

### 5.4 缓存与提示前缀

- **快照级缓存键**：`(snapshot_id, digest, renderer_version, source_lang, note_policy)`；匹配缓存键 `(snapshot_id, digest, matcher_version)`；翻译/Review 的模型缓存身份继续绑定原有提示哈希与 `glossary_fingerprint`，但指纹来源改为“固定快照的有序行”（兼容期按旧格式计算，保证既有 Review 结果仍可复用）。`PROPOSED`
- **失效**：快照不可变，无需失效；项目视图快照在 link/override/库发布变化后按需重建（旧快照按保留策略清理）；进程内 matcher 缓存随快照 ID 更换自然淘汰。
- **渲染兼容**：`GlossaryPromptAdapter.render_legacy(snapshot, source_lang, genre, note_source)` 必须对“legacy 单库快照”输出与现有 `render_glossary`/`render_term_notes` 逐字节相同（含 `(type, gender, Pronunciation)` 格式、`[Aliases:  ...]` 双空格、4096 笔记预算、`ja` 读音规则）；新格式只能通过显式 `renderer_version` 引入。`VERIFIED` 现有格式（`rendering.py:14-66`）；`PROPOSED` 适配器契约。
- 性能声明（快照读取、批量匹配、渲染耗时）均需按 [TESTING_AND_BENCHMARK_STRATEGY.md](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)（规划中）实测，本文不给出数值。

### 5.5 备份、恢复与迁移

- **本地（CLI/Desktop）**：catalog 是独立文件（建议 `glossary/catalog.sqlite3`，与项目目录分离）；备份用 SQLite 在线备份 API 或 `VACUUM INTO` 生成一致性副本，连同 `-wal` 处理由备份 API 负责；同时支持导出 `.wenyi-glossary.json`（库级、带 digest）作为可移植备份。
- **Web**：与现有 PG 同库同备份（`pg_dump`）；表为 `glossary_*` 前缀，迁移走 `db/migrations.py` 的版本化迁移链（`VERIFIED` 现有机制）。
- **迁移**：见 [GLOSSARY_MIGRATION_PLAN.md](./GLOSSARY_MIGRATION_PLAN.md)；架构上要求双读影子窗口与 feature flag（`legacy | shadow | library`），且 legacy 存储在整个窗口保持只读可回退。

### 5.6 导入/导出

- **库级导入任务**：`create_import_job(library_id, format, source, mode, dry_run)` 生成 `glossary_import_job` 与报告（新增/更新/未变化/冲突/跳过计数与行级原因）；支持 `json`（新规范）、`csv`（兼容现有列并扩展可选列）、`apkg` 仅导出；合并模式不覆盖不同 target，而是生成冲突。
- **库级导出**：`json`（含 schema_version、library 元数据、术语/义项/别名/笔记/状态/provenance、可选审计）、`csv`（兼容现有 8 列）、`apkg`（卡片身份改用 `library_id`+`source`，项目导出保留旧行为）。
- **项目视图导出**：保留现有 `/projects/{pid}/glossary/export` 兼容路由，内部从当前项目视图快照导出。

## 6. 平台落地（CLI / Desktop / Web）

| 平台 | Catalog 位置 | 项目侧数据 | 说明 | 标记 |
| --- | --- | --- | --- | --- |
| CLI | `config.state_dir/glossary/catalog.sqlite3`（可 `--glossary-catalog` 覆盖） | 项目工件 `glossary/project.json`（稳定 `project_id`）、`glossary/pins/<task_id>.json`；旧 `glossary.db` 仅迁移期只读 | 不依赖某个 run 目录，删项目不影响 catalog | `PROPOSED` |
| Desktop | `<workspace>/glossary/catalog.sqlite3`（与 `catalog.sqlite3` 目录库并列、独立文件） | `<project_dir>/state.sqlite3` 工件 `glossary/pins/*`、link 缓存（可重建） | 备份/升级恢复需覆盖 glossary 目录；不放入项目目录 | `PROPOSED` |
| Web | 现有 PostgreSQL 中的 `glossary_*` 表 | `glossary_project_link`/`override` 同库；task pin 存项目 artifacts 表（或 `glossary_task_pin`） | 复用现有 PG 备份与迁移链；项目删除只级联删除 link/override/pin，不删库 | `PROPOSED` |

- 共享应用服务与 DTO 放在 `wenyi_core` 的新子包（例如 `wenyi_core/glossary_domain/` 或 `wenyi_core/glossary/{domain,ports,services}`，最终命名由 ADR 决定）；`wenyi_backend` 只做路由/鉴权/上下文注入；Desktop 与 Web 的差异仅在适配器装配。`PROPOSED`
- CLI 与 Desktop/Web 的功能对齐目标：库管理、关联、冲突、导入导出、快照查看在三个入口可用；CLI 至少提供库 CRUD、link、import/export、conflicts、migrate 子命令。`PROPOSED`

## 7. 与现有代码的映射（增量替换）

| 现有符号 | 目标归属 | 处理方式 | 标记 |
| --- | --- | --- | --- |
| `GlossaryStore`（`glossary/store.py`） | Legacy 适配器 | 保留用于读取旧 `glossary.db` 与迁移；新写入走 `GlossaryRepository` | `PROPOSED` |
| `GlossaryTerm`（`models/glossary.py`） | 兼容 DTO | 保留为旧接口/渲染输入；新域模型 `TermRecord`/`SenseRecord` 映射到它 | `PROPOSED` |
| `source_matches_text`、`term_match_sources`、`trusted_match_sources`、`GlossaryOccurrenceMatcher`、`search_term_page`、`merge_aliases` | 检索/匹配纯函数 | 原样保留，作为 `GlossaryQueryService` 的内部纯函数；不重写匹配语义 | `PROPOSED` |
| `render_glossary`、`render_term_notes` | 渲染适配器 | 保留并包装为 `GlossaryPromptAdapter.render_legacy`；新增多库/多义项渲染另立版本 | `PROPOSED` |
| `NoteJournal`/`Fact` | 笔记模型 | 迁移为结构化 `glossary_note_fact` 行；保留解析器兼容旧文本并用于渲染 | `PROPOSED` |
| `Storage` 术语方法（`get_term`…`stats`） | 兼容门面 | 保留签名，内部委托；新代码只用 `GlossaryQueryPort`/`GlossaryRepository` | `PROPOSED` |
| `GlossaryExtractor.extract_and_store` / `GlossaryNotes.admit` | 候选准入 | 改为产出候选并调用 `GlossaryConflictService.propose_candidate(...)`，不再直接 `upsert_term` | `PROPOSED` |
| `TranslationService.extract_batch_glossary`、`TitleTranslationService._store_navigation_terms` | 任务消费方 | 任务启动固定快照；标题写入改走候选/项目本地规则（是否入库可配置，默认保持现状以兼容） | `PROPOSED` |
| `BookEvidenceIndex`、`review_workflow.session_terms` | Review 消费方 | 输入从 `list[GlossaryTerm]` 改为快照行（映射到 `GlossaryTerm`），指纹按快照 digest + 旧格式双算兼容 | `PROPOSED` |
| `WorkspaceStorage.seed_terms/_replace_terms`、publication `terms` 镜像 | 编辑/工作区 | 迁移期保留；目标改为工作区分支固定快照 + 发布时写项目 override/本地库，不再整表替换共享库 | `PROPOSED` |
| `PrecisionArchive` glossary 版本 | Precision | 可保留为计划级冻结副本；也可直接引用快照 ID + digest，迁移期不改以降低风险 | `PROPOSED` |

## 8. 扩展性

- **多语言**：`glossary_library` 携带 `source_lang`/`target_lang`（`auto` 允许）；`reading` 不再绑定 `ja` 渲染条件，而由快照的 `source_lang` 与渲染器版本决定；旧 `"ja"` 字面量仅在 legacy 渲染器内保留并随 `renderer_version` 演进。`PROPOSED`
- **多义词**：一个 `term` 可含多个 `sense`；`sense_key` 由语境标签/来源/人工命名区分；项目覆盖可按 `source_key`（默认 sense）或 `sense_id` 精确指定。`PROPOSED`
- **标签与领域**：`glossary_tag`/`glossary_term_tag` 用于筛选与按标签选择库子集；是否进入提示由项目规则决定。`PROPOSED`
- **共享与发布**：库可导出为单文件归档，供另一工作区导入；release 可标记为推荐版本供项目 pin。`PROPOSED`
- **可选独立服务（C）**：若未来出现“同一台机器多个进程同时直连同一 catalog”或“第二个产品需要实时共享库”，只需实现 HTTP 版 `GlossaryRepository`/`GlossaryQueryPort` 适配器并把本地适配器替换为客户端；应用服务与消费方契约不变。触发条件与评估记录在 ADR，不在本阶段实施。

## 9. 风险、权衡与开放问题

| 风险 | 说明 | 缓解 | 标记 |
| --- | --- | --- | --- |
| 单 catalog 损坏影响所有库 | 所有库共用一个 SQLite 文件 | 在线备份、启动完整性检查、库级导出、WAL；PG 由既有备份覆盖 | `PROPOSED` |
| 迁移期双写不一致 | legacy 与 catalog 并行 | 双读影子比较、单一写开关、legacy 只读冻结、可一键回退 | `PROPOSED` |
| 提示字节不兼容导致缓存/质量漂移 | 渲染顺序或格式变化 | legacy 渲染器逐字节 golden 测试；顺序用快照 `position` 固定；灰度对照 | `PROPOSED` |
| 快照存储增长 | 每次项目视图快照存一份术语行 | 内容寻址去重（同 digest 不重存）、保留策略与归档；容量阈值需基准 | `PROPOSED` |
| 与 `Storage` 旧接口并存期复杂度 | 两套读路径 | 兼容门面薄层、feature flag、迁移完成后删除旧写路径 | `PROPOSED` |
| 多库合并语义争议 | 优先级相同/多义项/别名冲突 | 确定性规则 + 快照冲突记录 + 项目 override 人工裁决 | `PROPOSED` |

**开放问题（`UNKNOWN`，需用户/ADR 决策）**

1. Catalog 默认位置与 Desktop 备份/升级回滚是否纳入 glossary 目录（与 [ARCHITECTURE_DECISION_RECORDS.md](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)（规划中）一并记录）。
2. 库发布是人工显式发布还是每次提交自动生成 release；`follow` 项目跟随“最新 release”还是“最新 revision”。
3. 迁移时每个项目生成一个 legacy 库，还是按语言对合并为一个默认库（见迁移计划 §3 的建议与开关）。
4. 标题翻译是否继续自动写入术语库（现状为写入，见审计 G-05）；目标可改为“仅写项目本地候选/可关闭”，但会改变行为，需单独批准。
5. 是否允许项目覆盖直接新增项目本地词（`add`）以及其是否进入共享库的晋升流程。

## 10. 架构验收标准（`PROPOSED`）

1. 删除任一项目后，其关联过的库、术语、审计与快照仍可读取；其他项目的 link 不受影响。
2. 同一库可被 ≥2 个项目以不同优先级/覆盖同时使用；每个项目的视图快照可复现且合并结果确定。
3. 运行中任务在库被修改后仍读取其 pin 的同一快照；新任务看到更新后的视图快照。
4. 冲突解决是单个事务操作；不存在“术语已更新但冲突仍 open”或“冲突已关但未记录决定”的状态。
5. 对 legacy 单库快照，`render_legacy` 输出与基线 `render_glossary`/`render_term_notes` 在固定用例上逐字节一致。
6. 三端（CLI/Desktop/Web）通过同一组端口契约测试；catalog 备份可恢复到空环境并校验 digest。
7. 无新增常驻进程、无新增外部服务依赖；离线可用。

> 关联文档：[GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)、[GLOSSARY_DATA_MODEL.md](./GLOSSARY_DATA_MODEL.md)、[GLOSSARY_PROJECT_RELATIONSHIP.md](./GLOSSARY_PROJECT_RELATIONSHIP.md)、[GLOSSARY_MIGRATION_PLAN.md](./GLOSSARY_MIGRATION_PLAN.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN.md](./GLOSSARY_API_AND_INTERFACE_DESIGN.md)；规划中的总架构 [TARGET_ARCHITECTURE.md](../../knowledge/architecture/TARGET_ARCHITECTURE.md)、[MASTER_REFACTORING_PLAN.md](../refactoring/MASTER_REFACTORING_PLAN.md)、[TASK_SCHEDULING_REDESIGN.md](../refactoring/TASK_SCHEDULING_REDESIGN.md)、[PROVIDER_LAYER_REDESIGN.md](../refactoring/PROVIDER_LAYER_REDESIGN.md)、[TRANSLATION_REWRITE_FEASIBILITY.md](../refactoring/TRANSLATION_REWRITE_FEASIBILITY.md)、[REFACTORING_BATCHES.md](../implementation-roadmap/REFACTORING_BATCHES.md)、[RISK_AND_ROLLBACK_PLAN.md](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)、[TESTING_AND_BENCHMARK_STRATEGY.md](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)、[ARCHITECTURE_DECISION_RECORDS.md](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)，以及 Stage 3 [TERMINOLOGY_SYSTEM.md](../../knowledge/translation/TERMINOLOGY_SYSTEM.md)。
