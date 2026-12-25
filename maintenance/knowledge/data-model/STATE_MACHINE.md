# Wenyi 状态机汇总

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

## 0. 说明

- 本文只记录**代码/SQL 中实际出现的状态值与转移**；如果需求/文档提到但代码不存在的值，在“未采用/UNKNOWN”中注明。例如：export 没有持久化的 `failed` 或 `expired` 状态（实际为 `error`；超限 done 行先变 `deleting` 再删除）；project 没有 `deleted` 状态（删除行）；Desktop 的 `deleting` 是 project 文档上的布尔字段 + `.deleting` 文件，不是 `status` 枚举值。
- 每个状态机给出：状态、触发/守卫、副作用（写了什么）、持久化位置。`VERIFIED` 由对应代码行支持；`INFERRED` 表示由代码推导的状态序列/竞争窗口。
- 状态文字和字段是跨后端契约的一部分：PG/SQLite/File 的 DTO/事件/查询都按字符串比较；修改需要同时改 SQL、迁移、旧数据兼容与 UI。

---

## 1. Project 生命周期 / status

实际 `status` 值（String，无枚举约束）：`created`、`uploaded`、`parsing`、`preparing`、`paused`、`translating`、`pausing`、`reviewing`、`prepared`、`reviewed`、`done`、`error`。来源：`schemas.py:61`（默认 created）；`local_backend.create_project:454`；`job_service.TASK_STATUSES`（`job_service.py:25-30`）；`routers/projects.py:118-124`；`execution/operations.py:50,65-75`（task outcomes：parse→`uploaded`，prepare→`prepared`，review→`reviewed`，translation→`done`）；`runner.py:218`（done 的 `project_status=result`）；`runner.py:120-137`（异常/暂停的 project_status）；`dal.py:131-151` / `local_backend.py:606-626`（pause）。`VERIFIED` 值集合；`UNKNOWN` 是否有未列出的写入点因为 `set_project_status` 接口接受任意字符串（无 DB CHECK）。

```mermaid
stateDiagram-v2
    [*] --> created : create_project without source
    [*] --> uploaded : create_project with source uploaded
    created --> parsing : start_job parse admitted
    uploaded --> parsing : start_job parse admitted
    created --> preparing : start_job prepare admitted
    uploaded --> preparing : start_job prepare admitted
    uploaded --> translating : start_job translation admitted
    prepared --> translating : start_job translation admitted
    prepared --> reviewing : start_job review admitted
    done --> reviewing : start_job review admitted

    parsing --> uploaded : parse operation returns uploaded
    preparing --> prepared : prepare operation returns prepared
    translating --> done : translate operation returns done
    reviewing --> reviewed : review operation returns reviewed

    parsing --> paused : queued pause or worker observes stop
    preparing --> paused : queued pause or worker observes stop
    translating --> paused : queued pause or worker observes stop
    reviewing --> paused : queued pause or worker observes stop
    parsing --> pausing : pause while running
    preparing --> pausing : pause while running
    translating --> pausing : pause while running
    reviewing --> pausing : pause while running
    pausing --> paused : runner reports paused or interrupted
    parsing --> error : operation exception
    preparing --> error : operation exception
    translating --> error : operation exception
    reviewing --> error : operation exception

    uploaded --> error : enqueue failure after create
    prepared --> error : later job failure
```

- **Admission 状态**：`start_job(pid, kind)` 的 `project_write` 先要求 project 不在 `RUNNING_PROJECT_STATUSES = {preparing,translating,reviewing,parsing,pausing}`（`ports/projects.py:5-7`）；因此 `created/uploaded/prepared/paused/error/reviewed/done` 等非运行状态都可作为新任务起点，但路由/业务前置条件可能更严格（例如 review 路由要求 `translated` 全部 done，`routers/review.py:87-97`；`resume` 仅允许 `paused/error/uploaded`，`projects.py:249-256`）。状态图只画常用边，不穷举所有允许的 admission 起点。
- **Admission 效果**（`job_service.py:61-69`）：project.status = TASK_STATUSES[kind]；project.error = None；同时插入 `jobs`(queued) + 更新 status；若 enqueue 失败 `fail_admission` 将 job=error、project 回 `previous_status` 并 `error`（Desktop/PG 一致，`adapters.py:149-159`、`local_backend.py:962-976`）。若 `create_project` 后 503 分支则 project.status=`error`，job status=error，project 保留（`routers/projects.py:118-125`）。
- **Pause**：`request_pause(pid, run_id)` 只在 latest workflow job（kind<>export，id 最大）匹配且 status queued/running 时生效：queued → 直接 job=`paused`、project=`paused` 返回 `paused`；running → project=`pausing`，worker 在下一 progress/stop 观察后写 outcome=`paused`（`dal.py:131-151`、`local_runtime.py:606-626`）。若 project 不在 running 状态或 job 不匹配返回 None。`notify_workflow_pause` Desktop 会设 event；Web 无通知靠轮询。
- **Outcome 映射**（`execution/runner.py:56-68,218-247` 与 `finish_catalog_job` / `finish_workflow`）：job status = outcome.status ∈ {`done`,`paused`,`interrupted`,`error`}；project.status = `outcome.project_status or outcome.status`：
  - `KeyboardInterrupt/RequestCancelled/RequestStopped` → `WorkflowOutcome("paused")` → project=`paused`；supervisor kill/child 非零/无 result → `WorkflowOutcome("interrupted", project_status="paused")`（`process.py:113-116,130-135`）；其他异常 → `WorkflowOutcome("error")` → job/project=`error`（`runner.py:225-237`）。
  - 注意 `finish_workflow` 只有当 job 是该 project 的最新 workflow job 时才更新 project status（`dal.py:300-307` / `local_backend.py:1108-1112`）；旧 job 完成会更新 job 状态但不覆盖新 project 状态。
- **未采用/易混**：`parsed` 不是实际写入的 project.status（parse 返回 `uploaded`）；`deleted` 不存在；Desktop `deleting:true` 在 catalog project JSON 内且 `.deleting` 文件存在，但 `status` 保持原值，`get_project/list_projects` 在删除期间通过 `_removing_projects`（同进程）或文件/记录异常表现，不提供单独 `deleting` status。`deleting` 标记的恢复/重试见 DATA_FLOW §8/§9 与 `local_backend.remove_project`。
- **持久化**：PG `projects.status`（无 CHECK）、Desktop catalog project doc `status`、无 File storage project catalog（CLI 不持久化此状态机）。`project.error` 保存失败消息（可被 409/预览接口读取）。

---

## 2. Jobs 状态机（workflow 与 export job 共表）

实际状态：`queued`、`running`、`paused`、`interrupted`、`error`、`done`（`job_service.py:61-69`；`runner.py:112-137,218-247`；`execution/exporting.py:88-107`；`ports/exports.py:34-56`；`recovery.py:25-93`）。workflow job 可使用全部；export job 实际使用 `queued/running/done/error`（`paused/interrupted` 不在 export 路径写入；`_REMOTE_ACTIVE`/recovery 对 export 只处理 queued/running/error owner）。`VERIFIED`。

```mermaid
stateDiagram-v2
    [*] --> queued : admit_job inserts job and sets project running status
    queued --> running : runner.claim / export claim_export / preclaimed child validates
    queued --> paused : request_pause on queued workflow job
    queued --> error : enqueue compensation or recovery export_id missing
    queued --> interrupted : recovery finds stale queued without remote worker
    running --> done : operation returns and finish_workflow / publish_export
    running --> paused : pause / RequestCancelled observed at progress
    running --> interrupted : supervisor kill or orphan recovery
    running --> error : operation exception / export fail_export
    paused --> archived : resume creates new job run_id
    interrupted --> archived : resume creates new job run_id
    error --> archived : new start or retry creates new job run_id
    done --> [*]
    archived --> [*]
```

- **queued→running**：workflow `claim()` 先 `current_job(request,status="queued")`（要求 project/kind 匹配且是最新 workflow job），再 `set_job_status(running, expected_status="queued")`（`runner.py:99-117`）；隔离 worker 的 supervisor 在启动 child 前 claim（`process.py:61-63`），child `preclaimed=True` 只校验 current_job status running（`runner.py:194-197`）。export `_matching_job` 验证 arq id/kind/project/export_id 且 status=="queued"，`claim_export` 在 export-history 锁下用 owner rows 与 export pending/running 校验，写 job queued→running + export pending→running（`exporting.py:88-98`；`ports/exports.py:47-50`；`adapters.py:268-302` / `local_backend.py:1246-1274`）。重复投递若 job 已非 queued（paused/running/done/error）会直接返回/不修改。
- **queued→error**：`fail_admission` 在 enqueue 失败（503）时把最新 queued job 改 error、project 回 previous_status（`job_service.py:76-80`；`adapters.py:149-159`；`local_backend.py:962-976`）；recovery 对 export job 缺 `persisted_export_id` 也置 job error（`recovery.py:40-46`；Desktop `_interrupt` `local_runtime.py:477-483`）。`fail_export_admission` 把 queued export job + pending export → error。
- **queued→paused/interrupted**：`request_pause` 可把 queued workflow job 直接 `paused`（project 也 paused；`dal.py:146-149`）；recovery 对 queued workflow 超过 2 分钟且 Arq remote 非 active：生成 `WorkflowOutcome("interrupted","paused")` 调 `finish_catalog_job` → job `interrupted`、project `paused`（`recovery.py:66-88`；Desktop `_interrupt` 对 queued 使用同样 `WorkflowOutcome` `local_runtime.py:496-506`）。若 job 是 export 则 recovery fail_export 把 export error、job 由 queued→error（`export_transition` failure 分支）。
- **running→done**：workflow 正常返回 `WorkflowOutcome("done", project_status=result)`；`finish_catalog_job` 优先读取 `job.result.workflow_outcome` receipt（`runner.py:80-96`；receipt 在 `runner.execute` 退出写锁前用 `set_job_status(..., result={"workflow_outcome":...})` 保存，`runner.py:238-246`）；`finish_workflow` CAS 把 job 从 running→done 并更新 project 状态（仅当 latest workflow job）。export `publish_export` 在同一事务把 job running→done（`WHERE status='running'`）与 export pending/running→done（`export_retention.py:79-94`；Desktop `local_backend.py:1333-1346`）。
- **running→paused**：`PauseRequested`（KeyboardInterrupt）→ `WorkflowOutcome("paused")`；`RequestCancelled`/`RequestStopped` → paused 带 error；`runner.execute` 写 outcome receipt 后 supervisor/publish 落 job status；`request_pause` 设 project pausing 由 monitor/stop 触发。export 不进入 paused。
- **running→interrupted**：supervisor 自己的 `closing` 事件（Web parent cancel/shutdown）或 child 非 0/无 result 时用 `WorkflowOutcome("interrupted", project_status="paused")`（`process.py:113-116,130-135`）；orphan recovery 用同 outcome（`recovery.py:85-88`）；job=`interrupted`、project=`paused`，但注意 paused 与 interrupted 两个 job 状态都能导致 project `paused`。
- **running→error**：workflow 操作异常且已在 write lock 下 claim（`runner.py:225-237`）；若在 claim 前异常则 re-raise 不写 job？claim 失败/未 claim 时 `claimed is None` -> raise（`runner.py:235-237`），job 保持 queued 由 recovery 处理；supervisor/publish_outcome 再把 running job 发布为 error（`runner.py:264-306`）；export `fail_export` 在异常路径把 running job/export→error（`exporting.py:103-107`）。
- **paused/interrupted/error→archived**：`resume` 不重用旧 job：`latest_resumable_job` 返回 latest workflow job（paused/error/interrupted）后，`start_job` 生成新 `run_id` 插入新 queued job（`routers/projects.py:249-264`；`dal.py:359-363`；`local_backend.py:1125-1127`）。旧 job 永久保留为历史，状态不再变化（除 recovery 修复旧 export error owner 的 export 行时 job 可保持 error）。`latest_resumable_job` 排除 export kind（通过 `latest_workflow_job`）。
- **持久化**：PG `jobs.status/error/result/updated_at`；Desktop catalog `jobs.document`（status/error/result/updated_at）；export job 与 export 行在 transitions 中同事务/单 UPDATE CTE（`_transition_export` `adapters.py:274-302`、`local_backend.py:1252-1274`）；`jobs.updated_at` 也用于 recovery 的 stale 判定（`recovery.py:28-35`）。File/CLI 无 job 表。

---

## 3. Exports 状态机

实际状态：`pending`、`running`、`done`、`error`、`deleting`；`deleting` 是终态前 tombstone，成功清理后**物理删除行**（无 `expired` 状态）。`VERIFIED`（`schema.sql:147-162`；`export_retention.py:62-159`；`local_backend.py:1204-1430`；`dal.py:405-418`）。

```mermaid
stateDiagram-v2
    [*] --> pending : admit_export creates pending row and queued job
    pending --> running : claim_export inside export history lock
    pending --> error : enqueue failure compensation or recovery owner error
    running --> done : publish_export verifies file and commits row plus job
    running --> error : fail_export on render or claim/publish exception
    done --> deleting : publish_export marks done rows beyond EXPORT_LIMIT
    deleting --> deleting : cleanup failure or active download lease, retry later
    deleting --> [*] : files removed and row deleted
    error --> [*] : retained error row until project delete
```

- **准入** `pending`：PG `PostgresExports.admit_export` 在 export-history xact 锁下，可能复用已有匹配的 queued job+pending export（created=False）；否则 `dal.create_export(... status='pending')` + `dal.create_job(kind='export', params.export_id, config_snapshot...)` 同一连接事务提交（`adapters.py:220-248`）。Desktop `LocalBackend.admit_export` 在 `BEGIN IMMEDIATE` 内无条件新建 export+job，返回 `ExportAdmission(..., created=True)`（`local_backend.py:978-995`）。事务提交后若 enqueue 失败，`fail_export_admission` 将 job queued→error 且 export pending→error（PG CTE `:250-261`；Desktop transaction `:997-1010`）。
- **待处理 recovery**：`recover_jobs` 的 SQL 包括 `kind='export' AND status='error'` 且存在同项目 pending/running export 的 job（`recovery.py:28-47`）；export 缺 id 则只将 job error（`persisted_export_id` 校验，`ports/exports.py:29-31`）。对 export 路径，若有 export_id 取 `storage.export_lock(export_id,blocking=False)`，检查 current job 状态仍 queued/running 或 error（`recovery.py:71-83`），调用 `exports.fail_export(pid,export_id,msg,job_id)`；`export_transition` failure 分支：owner job 必须匹配，export 必须 pending/running；若 job queued/running → job/export error；若 job 已是 error → 只把 export 置 error（保留原 job error/timestamp，update_job=False）（`ports/exports.py:42-56`）。Desktop `recoverable_jobs` 的第二 UNION 同样把 `exports.status in (pending,running)` 且 export job error 的行纳入（`local_backend.py:1036-1058`），`_interrupt` 走 `fail_export`。
- **claim/pending→running**：`_matching_job` 要求 queued；`claim_export`→`_transition_export(failure=None)`，`export_transition` 要求唯一 owner（`len(owners)<=1`），owner==job_id（若 jobless 允许 owner None），export pending/running + queued job 时：若 job_id None 或（pending&&queued）→ `ExportTransition("running",None, job_id is not None)`；PG 在 history xact 锁下 `SELECT ... jobs ... FOR UPDATE`、`SELECT exports ... FOR UPDATE`，更新 job + export；Desktop 对应在 `BEGIN IMMEDIATE` 中。`claim` 返回 False 时 worker 不重试（`exporting.py:97-98`）。
- **running→done**：`publish_export` 先校验输出在项目导出目录且为普通文件，取 size/相对 path；在 history 锁/事务内：若 job_id 给定，`UPDATE jobs ... status='running' AND params.export_id=...`→ done（失败则 ValueError，不更新 export）；`UPDATE exports ... status IN ('pending','running')`→done、写 path/size/completed_at=clock_timestamp()；然后把同项目 done 且 path 非空的 export 按 completed_at desc,id desc `OFFSET EXPORT_LIMIT(5)` 的行标 `deleting`（PG `RETURNING id` 只 fetchone 但仅用布尔判断是否需清理，清理函数会处理所有 deleting）；提交后立即尝试清理（PG `_try_cleanup(pool,pid,data_dir,blocking=True)`；Desktop `_cleanup_exports`）。
- **done→deleting→删除**：PG `_remove_expired_files` 取 `export_history_session_lock(pool,pid,blocking=...)`，查询所有 deleting 行并 commit（不持事务），逐个 `export_path` 校验目录边界、HTML `.assets` 目录 rmtree、unlink；成功列表后 `DELETE FROM exports WHERE ... status='deleting'` 并 commit；失败行保留（tombstone）。Desktop `_cleanup_exports` 在 `.export-history.lock` 下检查 `_export_leases` 计数，逐个校验路径/删除文件/assets，然后 catalog transaction 删除行；失败跳过保留 deleting。`recover_export_cleanup`/Desktop `recover_export_cleanup` 在 worker recovery 循环/启动后重试。
- **下载/保留**：`open_export` 对 `status='done'` 且 path 在导出目录内、普通文件的存在性检查并打开；Desktop 分配内存 lease（`ExportLease` close 调 `_release_export`，lease>0 时清理跳过），Web 用 shared history xact lock 仅保护打开过程（打开后返回文件句柄）。文件缺失/越界/非普通文件不会改状态，只是 404/`FileNotFound`/409（Desktop inline HTML 转换异常）。
- **失败/残留**：`error` 是保留状态（列表包含 `< > deleting`，因此 error 行显示）；失败渲染时 `exporting.execute` 在 export_lock 下 `fail_export` 后重抛，私有 `out_dir/<export_id>/` 文件不自动删除；成功但被保留淘汰的空 `<export_id>/` 目录也不删除。项目删除会 rmtree 整个 `<pid>` 目录并 DB cascade 删除 exports 行。
- **未采用**：`expired` 仅逻辑概念（超限标 deleting 后删除），`failed` 不是实际存储值（都是 `error`）。**`deleting` 行不会出现在 `list_exports`/`open_export`**（列表过滤，open 只认 done）。

---

## 4. 初始化 / manifest 协议状态机

这种状态跨 File/SQLite/PG 用不同标记表示；逻辑状态如下：

```mermaid
stateDiagram-v2
    [*] --> absent
    absent --> preparing : begin_initialization(source_hash) sets initializing marker
    preparing --> preparing : stage chapters / policies / digests / analysis / caches
    preparing --> ready : save_manifest(initialized=true) commits manifest last
    ready --> finish_pending : finish_initialization not yet completed or crash
    finish_pending --> ready : finish_initialization clears marker
    preparing --> preparing : retry begin_initialization drops derived state, recovers usage
    preparing --> absent : source changed and retry resets derived state
    ready --> [*] : normal resume uses manifest, no re-init
```

- **逻辑状态与标记**：
  - `absent`：不存在可用初始化状态；`store.exists()` false。
  - `preparing`：`begin_initialization` 已写初始化身份但 manifest 未提交。File/SQLite 标记：`.initializing.json` / artifact `initializing.json` `{source_sha256}`；PG 标记：`projects.initialization_sha256` 非空、`initialized=false`、`manifest='{}'::jsonb`（`storage_pg.py:174-215`；`sqlite.py:580-604`；`run_store.py:365-420`）。此阶段 `store.exists()` 仍 false（File 以 manifest/publication 文件；SQLite 以 manifest artifact；PG 以 `projects.initialized`）。
  - `ready`：manifest 已提交。File/SQLite `manifest.json` artifact 存在（SQLite `exists()` = read_artifact("manifest.json") is dict；File `_exists(manifest)` or publication journal）；PG `projects.initialized=true` 且 `save_manifest` 已写 manifest/章节/项目列（`storage_pg.py:330-365`）。`finish_initialization` 清理标记：File 删 `.initializing.json`，SQLite 删 `initializing.json` artifact，PG `UPDATE projects SET initialization_sha256=NULL WHERE id=%s AND initialized`（`storage_pg.py:217-222`）。
  - `finish_pending`：manifest 已提交但 finish 未做（PG `initialization_sha256` 残留；File/SQLite `.initializing.json` 残留）。恢复：File `clear_stale_initialization` 构造时可删 stale marker（`run_store.py:426-442`）；SQLite constructor 不自动 clear，`begin_initialization` 已因 exists 拒绝；残留 `initializing.json` 可能留着，但 `exists()` 为 true 且读取不依赖它；PG `finish_initialization` 或下次 `begin_initialization`? 已 initialized 会抛 already initialized；残留 init_sha 主要不阻断（`initialization_sha256` 被 `begin_initialization` 的 same_source 标记使用；已 initialized 项目不会再 begin）。
- **触发与副作用**：
  - `begin_initialization(source_hash)`：校验 64-hex；File 若已有 pending chapter publication 抛 ValueError；若 previous marker hash==source_hash 则 `recover_usage`；否则删除 `usage-pending.json`/`usage.json`；清 `chapters/`、`analysis.json`、`annotation_contexts.json`、`glossary.db`（含 WAL/SHM/journal）和（异源）`reviews/`、`events.jsonl`，写 marker；SQLite/PG 清对应 artifacts/表、按同源保留集合保留（见 DATA_MODEL/§3.7）；PG 还 `FOR UPDATE` 拒绝已 initialized（`storage_pg.py:174-215`）。
  - `stage_document`：写 chapters + 返回 manifest 草稿；PG 同时更新 `projects.source_path/source_sha256/annotation_contexts` 并 `save_chapters`；SQLite 保存 annotation contexts 并 `save_chapters`；File 写 chapters 与可选 annotation contexts 文件。
  - `save_manifest(manifest)`：File 在 state_lock 下 `_recover_chapter_publication` 后原子写 `manifest.json`；SQLite 写 artifact；PG 更新 projects manifest/title/fmt/source/initialized=true 并 upsert chapters（`save_manifest` 被调用时 manifest 必须含 initialized true；`init_from_document` 自动置 true）。**manifest 必须是初始化过程中最后提交的持久状态**（`preparation.py:218-222`）。
  - `finish_initialization`：清耗时 marker；随后 `run_initialized` 事件等。
- **chapter publication 子状态（File 专有）**：`ChapterPublication.commit` 先写 `.chapter-publication.json`（version=1，含 chapter/manifest before/after text 与 hash），再 `_materialize_images` 写两文件并删除 journal（`storage/chapter_publication.py:46-160`）；读取时若 journal 存在但文件仍是旧/新内容，按 `_check_image` 校验并 materialize；journal 若不匹配抛错；`RunStore._read_formal_state` 在读 manifest/chapter 时返回 journal 的 after 内容（`run_store.py:606-636`）。`state_lock` 遇到 `workspace-pending`（见 §7）拒绝一般操作。`write_artifact` 禁止写保留名（`manifest.json`/`chapters/ch*.json`/journal）。
- **失败/重试**：manifest 提交前任何失败都可重试 `prepare`（`store.lock` 内 `store.exists()` 仍 false 时进入 begin/initialize）；`usage.flush` 在 `_prepare_locked` finally 可能留下已提交 pending；下次 begin/runner recover。manifest 后失败视为已初始化，`prepare`/`translate` 走 `_resume_existing`（`ensure_store_source` + `require_resumable` + `run_resumed` 事件）。

---

## 5. Review 运行状态（`ReviewRunStore`）

实际 `result.status` 值：`running`、`completed`、`interrupted`、`failed`（`ReviewRunStore.start/finish/mark_interrupted`、`review_workflow.py:415-449`、`review_results.py:257-259,309-311`）。`termination` 值：`not_started`（初始）、`running`（resume/start 写 running 后）、`clean_confirmed`、`unresolved_fixes`、`issues_reported`、`max_rounds`、`no_progress`、`cycle_detected`、`interrupted`、`error`（`review/session.py:123,236-373`；`run_store.py:196-316`；`review_results.py`）。`VERIFIED`（字符串；非 Enum，未知值可能在兼容旧数据）。

```mermaid
stateDiagram-v2
    [*] --> new_session : no reusable completed and no matching resumable
    [*] --> resumable : existing latest review status in running/interrupted/failed
    new_session --> running : start writes result.json and metadata
    resumable --> running : start clears terminal timestamps/errors, logs review_resumed
    running --> completed : review_results.write_completed and finish status completed
    running --> interrupted : KeyboardInterrupt or resumable provider error, mark_interrupted/partial
    running --> failed : non-resumable exception, write_partial status failed termination error
    running --> running : crash leaves durable status running, next resume treats as resumable
    interrupted --> running : find_resumable match then start
    failed --> running : find_resumable match then start (status failed is resume eligible)
    completed --> [*] : reused only if content/config/glossary fingerprints match
    interrupted --> completed : resume later completes
    failed --> completed : resume later may complete
```

- **新/恢复判定**：`_open_session`（`review_workflow.py:191-244`）：先 `latest_completed = load_latest_review_result()`；只有 latest 是 completed 且 `metadata.config == config_snapshot` 且 `metadata.glossary_fingerprint == _review_glossary_fingerprint(terms)` 才 skip 返回已有 outcome；否则 `find_resumable(book_run_dir, content_digest, config=config_snapshot, glossary_fingerprint=...)` 按 review 目录倒序找第一个 status∈{running,interrupted,failed} 且 metadata 三项都匹配的 review；找到用 `_from_existing` 打开；否则 `ReviewRunStore(...).start(...)` 新建目录（`review_id` 时间戳+可选后缀）。
- **start（resume 分支）**：existing 为可恢复时保留已有 `result` 的 issues/changes/summary 等，删除旧 workflow_run_id 再写新（若传入），status=`running`，termination=`running`，加 `resumed_at`，清 `finished_at`/`interrupted_at`/`last_error`/`error`；写 `review_resumed` 事件（`run_store.py:207-222`）。新会话：写 metadata 文件（含 `reviewed_content_digest` 及调用方传入的 config/glossary 等）并写初始 result（status running/termination not_started/summary zeros/issues []/changes []）+ `review_started` 事件（`:224-241`）。
- **completed**：`review_results.write_completed` 写各 final 文件（initial/dismissed/pre-arbitration/arbitration-superseded/residual-conflicts/conflicts/patch-history/not_rereported/unresolved/fix_failures/rounds/shadow_targets/summary/final_issues 等）并 `debug.finish(status="completed", termination=state.termination, summary, issues, changes)`；`termination` 来自 `ReviewSessionState`：`clean_confirmed`/`unresolved_fixes`/`issues_reported`/`max_rounds`/`no_progress`/`cycle_detected`（`session.py:236-248,256-258,298,301,355-356,359,373`；`review_workflow.py:396-406`）。`review_finished` 事件写领域事件与 `save_review_usage`/usage flush。`completed` 不是不可变锁：ReviewRunStore 不阻止另一个调用者写它；但新的 `run_session` 一般 skip，不会新建同目录。`INFERRED` 并发写同一 review 需外锁（当前书 run lock）。
- **interrupted**：`KeyboardInterrupt`/可恢复 provider 中断的 `run_session` handling：`save_review_usage()`，`debug.mark_interrupted(error=...)` 写/保留 result（status=interrupted、termination=interrupted、interrupted_at、last_error、summary/issues/changes 为已有/传入），写 `review_interrupted` 事件；`BaseException`（非 Exception）同样 mark_interrupted 后重抛。对于 Exception 但 `is_resumable_provider_interrupt(error)` 为真：`review_results.write_partial(..., resumable=True)` → `debug.finish(status="interrupted", termination=state.termination 或默认?, ...)`（`review_workflow.py:430-443` 只显式传 status/termination? 实际 `write_partial` 调用 `debug.finish(status=..., termination=..., ...)`；需以 `review_results.py:270-315` 为准：`write_partial` 中 status=failed 时 termination=error；对 interrupted 可能传 `termination=state.termination`，见 DATA_FLOW 引用）。`mark_interrupted` 不删除旧 issues/changes，支持后续 resume。`is_resumable_status` 把 running/interrupted/failed 都视为可恢复（`run_store.py:187-194`）。
- **failed**：非可恢复 Exception → `review_results.write_partial(debug,state,loaded,error,resumable=False)` → `debug.finish(status="failed", termination="error", ...)`；领域事件 `review_finished`（带 status failed/termination error）；再重抛。Result 保留 partial issues/changes、error 摘要；仍是 `find_resumable` 候选（`failed` eligible），这是 Stage2 TD-26 指出的风险（可能遮盖更新但不匹配的 review）。
- **持久化**：Review 目录 artifact（PG artifacts/artifact_events；SQLite artifacts/artifact_records；File 文件）；result.json 为当前状态权威；metadata 用于 resume/reuse；events 累计 `seq`/`ts`；没有 DB CHECK 约束 status/termination。
- **未列入状态**：`paused`/`cancelling` 不是 ReviewRunStore status（Review 中断在 result 用 interrupted/failed；workflow job/project 层才 paused）。`cancelled`/`done`/`error` 不是 Review result 的 status 字面值（是 `failed`/`completed`）。`UNKNOWN` 旧版本可能有其他字符串；`load_latest_review_result` 不校验 status 白名单，只按最新目录与 result dict 返回。

---

## 6. Autofix 索引 / 记录 / 位置状态

实际持久化在 `reviews/<review_id>/autofix/index.json`（结构见 DATA_MODEL §2.5/§2.6）。状态分三层：index.status、records[].status、locations[].status/alignment_status。`VERIFIED`（`autofix_plan.py:62-71`；`autofix_publish.py:23-133`；`review_autofix.py:55-182`；`autofix_candidates.py` 行号见 DATA_MODEL）。

```mermaid
stateDiagram-v2
    [*] --> absent
    absent --> applying : save_plan writes index with status applying before formal edits
    applying --> applying : resume_pending or run finds applying, _apply_index again
    applying --> partial : apply completes with any failed or not_applied record/location
    applying --> completed : apply completes with no failures
    partial --> finish_pending : finish not yet merged into result.json
    completed --> finish_pending : finish not yet merged into result.json
    finish_pending --> finished : finish writes result.autofix and logs event
    partial --> finished : finish
    completed --> finished : finish
    finished --> [*]
    applying --> aborted_outside : process crash, no terminal index write
```

子元素状态：
- **records[].status**：候选构造时 `planned`；候选服务可直接给 `failed`、`dismissed`、`not_applied_no_net_change`（`autofix_candidates.py:89,109,150,222,247,269`）。apply 后仅对 `planned` 的记录按 location 聚合状态回填：location applied→record `applied`；location no_net_change→`not_applied_no_net_change`；location failed→`not_applied`；其他状态（failed/dismissed/not_applied_no_net_change 已置）保持（`autofix_publish.py:117-127`）。`has_failures` 看 record 的 `failed`/`not_applied` 或 location `failed`（`:128-133`）。
- **locations[].status**：初始 `pending`（`autofix_plan.py:57-58`）；apply 时：
  - `invalid_index_location` → `failed`（reason 设置）。
  - `current == target`：`target == before` 时 `no_net_change`，否则 `applied`（如果 `current != before` 且 alignment 非 completed，则加入 applied_positions 仅做 alignment，不再次改 target）。
  - `current == before` 且 `text_hash(current)==before_hash`：`applied` 并改正式 target。
  - 其他：`failed`、reason `formal_target_changed`、actual_hash。
  - `alignment_status`: 初始 `pending`；对 applied/applied_positions 且 alignment_status!="completed" 调用 `align_annotations_after_batch`/`align_styles_after_batch` 后置 `completed`；失败行跳过、invalid 行保持 pending（**未统一成 failed 的 alignment**，`CONFLICTING` 但非关键）。
- **index.status**：`save_plan` 初始 `applying`（在任何正式章修改前已持久化）；apply 结束写 `partial`（有失败）或 `completed`；`finish` 不改 index.status，只在 result 中写 `autofix` 汇总并写事件。`resume_pending` 只处理最新有效 review 的最新目录：
  - index 缺失返回 None（不跳到更早 review）；
  - `applying` → 重新打开 debug，记 `review_autofix_resumed`，`_apply_index`（幂等 apply）；
  - `completed|partial` 且 result 无 `autofix` dict → `finish` 补写；
  - `completed|partial` 且 result 已有 autofix → 返回 None（不再发布更早 index）；
- **跨状态守卫**：Workspace `publish()` 检查最新有效 review 的 `autofix/index.json`，若 status=="applying" 则拒绝 publication（`editing/publication.py:313-320`）；`finish` 仅当 result 已有 autofix 且 status 未变时幂等返回不重复写（`autofix_publish.py:172-183`）。`apply` 的 `no_net_change`/`applied` 分支以 `before_hash` 和 `text_hash` 保证不覆盖人工改动（改则 failed）。
- **失败/崩溃**：见 DATA_FLOW §6：index 保留 applying 直到一次完整 apply 写终态；在 `_publish_index` 逐章写回的崩溃窗口重跑安全；`finish` 未写前 result 无 autofix，`resume_pending`/正常 `run` 补；若用户在 applying 状态下发 workspace publication 会被 409/ValueError 拒绝，直到恢复完成。

---

## 7. Workspace Revision / Publication / Restore / Discard

这是两套关联但不同的状态：**workspace 活跃/丢弃**（由最新 Revision.discarded 决定）与 **publication redo journal**（`.workspace-publication.json` 存在与否）。

```mermaid
stateDiagram-v2
    [*] --> active : create writes revision 0 baseline, discarded false
    active --> active : apply(EditPlan, dry_run=false) appends operations revision
    active --> active : save_run / restore / fork appends revision, dry_run does not
    active --> discarded : discard(expected_head) appends discarded revision
    discarded --> active : restore(number, expected_head) appends restore revision
    discarded --> discarded : history/read/list still allowed, edits refused
    active --> publication_preview : publication preview (lock held, no writes)
    publication_preview --> active : conflicts or confirm missing or preview only
    publication_preview --> publishing : confirm equals approval and live book unchanged
    publishing --> published : WorkspaceStorage.publish writes journal, applies images, writes publication, clears journal
    publishing --> publishing : crash leaves .workspace-publication.json, recover() reruns _finish
    published --> active : new revision/publication still allowed
    published --> publishing : undo creates new publication with undo=old id
    active --> [*] : never physically deleted by workspace API
```

- **Revision（不可变追加）**：
  - revision 0 由 `create()` 写：`baseline` 必填（`workspace-bases/v1/<ref>.json` 的 sha256），可 `parent`+`parent_revision`（fork），op 为空；`baseline`/`restore`/`operations`/`result`/`discarded` 五选一由 `Revision.check_kind` 强制（`editing/models.py:228-247`）。
  - `apply(plan,dry_run)`：要求 plan.workspace 32hex、base_revision==当前 head；head 最新若 `discarded` 则拒绝（`workspace.py:293-294`）；dry_run 返回 changes/warnings 不写；非 dry_run `_append(Revision(operations=...))`。`_append` 在 `state_lock` 校验 identity/`_head == revision-1` 后写 artifact；并发 head 改变→ValueError "Workspace head changed. Inspect history before retrying."（`:86-97`）。
  - `restore(number, expected_head, dry_run)`：构造 `Revision(restore=number)`，`_submit` 要求 head==expected_head；restore 引用 `< self.revision`；即使当前 head discarded 也允许（因为 `isinstance(request,Revision)` 分支不检 discarded；`check_head` 在 publication 会拒绝 discarded）。dry_run 计算反演后视图；非 dry_run 追加 restore revision，随后 `_view` 把 restore 号转成新的历史支点（`workspace.py:154-180,257-265,288-291`）。
  - `save_run`：**不通过 `_submit`**；在 `_run_job` 完成后直接构造 `Revision(result=save_object(Book.freeze(...)), run=run_id)` 并 `_append`，要求当前 head==expected (caller check_head 在 `preview_head` 传入 `editing/execution.py:109,154-156`); result 对象是整本冻结快照，`_view` 读 result 时截断更早历史，所以每次 workflow revision 都是后续 `_view` 的新起点。
  - `discard`：`check_head` 保证 head==expected 且最新未 discarded? `check_head` 若 expected revision discarded 抛 "Workspace discarded. Restore an earlier revision first."；因此不能在已 discarded 上重复 discard；追加 `discarded=True` revision 后 `list_workspaces` 的 `discarded` = latest.discarded；`check_head` 对新操作拒绝 discarded；`history`/`read`/`list` 仍可读；restore 可重新激活（新的 restore revision 不是 discarded）。
- **Publication 预览/确认/redo**：
  - 预览阶段（`confirm=None`）不写任何状态；返回 `approval`（仅 `images and not conflicts` 时非 None）。`confirm` 必须==approval 且无 conflicts 且 images 非空；然后在 `store.state_lock()` 内重新 `check_head`、`Book.capture(store)==live` 才进入 `store.publish`（`publication.py:351-366`）。所以状态图里 `publication_preview` 是调用层（无持久状态）。
  - `WorkspaceStorage.publish(record)`（`storage/workspace.py:97-103`）：计算 `publication=checksum(record)`，先写 `.workspace-publication.json`（`WORKSPACE_PENDING`）+ sync dir，再 `_finish(publication,record)`。`_finish` 校验 manifest source；对 images 的 `manifest`/`terms`/段图分别计算 `_outstanding`（current==after 为已应用；current!=before 抛 `ArtifactCorrupt`）；预校验所有章段存在性并在任何写前验证 `_edited`；然后按顺序写 chapters（`save_chapter`，并 sync chapters dir）、`_replace_terms`（BEGIN IMMEDIATE，恢复术语并调整 rowid 保持插入顺序）、`save_manifest`（若待写）；写 `workspace-publications/<sha>.json`（若已存在必须等于 `publication(sha)`）；sync publications dir/run dir；最后删除 `.workspace-publication.json` 并 sync。`recover(source_sha256)` 要求 store.exists，持 `self.lock()`+`workspace_recovery()`（允许 state_lock 无视 workspace pending），pending 存在则校验 checksum/source 后重跑 `_finish`，不存在返回 recovered=False；pending 存在但并非合法 journal 抛 `ArtifactCorrupt`。
  - **Publication 记录本身不可变**：`WorkspaceStorage.publication(id)` 重算 `_checksum(record)==id`；`_records`/`publications` 读全部并返回非 images 摘要；undo 不删原记录，而是以 `undo=id`、images 为反向（`_reverse`: before=after, after=before）生成新的 publication；新 ID 是新的 checksum。`/workspace` 的 `publish` 在 images 为空/conflicts/approval 失效时拒绝。
  - **Pending 与 state_lock**：File `RunStore._state_lock` 在遇到 `WORKSPACE_PENDING` 且不是 `workspace_recovery` 时抛 `ValueError("Workspace publication interrupted. Use ... recover")`（`run_store.py:233-239`）；因此崩溃留下 journal 后，普通读取/写入可能被阻止，需要显式调用 `recover`（或应用层恢复入口）才清 journal。SQLite/PG 的对应恢复由各自 `WorkspaceStorage` 子类实现（File-based WorkStore? `editing` 目前使用 `WorkspaceStorage(FileStorage)`；PG/SQLite 是否使用 WorkspaceStorage 视调用而变，`UNKNOWN` 未找到独立 SQLite/PG WorkspaceStorage 实现，可能 Web 编辑 API 走 File-backed workspace? 需以 `editing` 注入为准；Stage2 记为通用 `WorkspaceStorage(FileStorage)`）。
- **版本/历史增长**：每次 publication 都把 images 的 before/after 整对象内嵌在记录中；`_records` 读取所有 publication JSON（Stage2 TD-19），历史线性增长；workspace `_head` 枚举该 workspace 下所有 revision key 并检查连续，revision 多了之后每次读取 history/head 为 O(n)（`workspace.py:77-84,108-112`）。`INFERRED` 性能。

---

## 8. Precision 发布状态

Precision 批次的持久状态由 `publication.json.status`、`result.json`/legacy `ready.json`、`drafts/T*`、`synthesis`、`calls` 状态共同表达。`VERIFIED`（`precision.py:64-144,227-380`；`precision_records.py:53-175`）。

```mermaid
stateDiagram-v2
    [*] --> no_meta : precision key absent
    no_meta --> meta_ready : prepare_metadata writes meta schema 2 and call env refs
    meta_ready --> drafts_pending : generate discovers missing drafts
    drafts_pending --> drafts_completed : T1 T2 T3 cached or completed call receipts or new calls succeed
    drafts_pending --> failed : any draft call or validation fails after saving siblings
    drafts_completed --> synthesis_completed : synthesis call succeeds or completed receipt recovered
    synthesis_completed --> result_ready : result.json written with archive refs
    result_ready --> publication_ready : prepare_publication writes publication status ready
    publication_ready --> publication_published : save_precision_batch applies to chapter then mark_published
    publication_ready --> publication_published : recover_publications verifies chapter already equals targets
    publication_published --> [*] : reuse on later batches, status stays published
    result_ready --> publication_ready : legacy ready/synthesis migrated to result
    failed --> drafts_pending : retry same fingerprint after calls failed/interrupted
```

- **layer 1 — calls**（`precision_records.py:67-148`）：`status` 写入顺序：`started`（调用前，持久化 messages/env/declared model refs）→ 模型返回后 `received`（保存 archive response、events、usage_known）→ validate 成功 `completed`（保存 `targets_ref`、finished_at）或异常 `failed`（Exception）/`interrupted`（非 Exception）；失败时若已 `phase="validate"` 标 `error_category=invalid_output`，archive 失败标 `archive_storage_failed`，其他用 `describe_provider_failure` 字段；若持久化失败本身失败，Exception 分支重抛原 error（并记录日志），非 Exception 保留取消语义。`completed(stage)` 只取 `record_hash`/fingerprint/stage 合法且 `status=="completed"` 的最新 `finished_at` targets（`:153-175`）；`started`/`received`/`failed`/`interrupted` 不会自动产出结果（但 `failed` 可由同 stage 新调用重试）。`record_hash` 校验不通过抛 `ValueError`（不会用篡改结果）。
- **layer 2 — stage files**：`drafts/T1|T2|T3.json` 由 `self.write(stage,payload)` 写 `{fingerprint,stage,payload_hash,payload}` 并触发 checkpoint usage（`precision.py:371-382`）；`synthesis.json` 同；`read(stage)` 校验 fingerprint/stage/payload_hash/payload dict（`:357-369`），篡改抛 `PrecisionError`。`generate()` 对每个 T 候选：先 `read(draft)`；否则 `records.completed("drafts/<T>")` 恢复 targets 并写 draft；否则调用模型；`pending` 候选在线程池执行，所有 future 完成后先保存成功兄弟；任一失败在保存成功后抛首个异常；`write(draft,payload)` 若写失败会把该失败也加入 failures，最终抛首个（`precision.py:395-464`）。
- **layer 3 — result/publication**：`result.json` 由 `_PrecisionRun.execute` 在 drafts+synthesis 完成后 `self.write("result",payload)`（`payload={targets_ref,draft_ref,call_ref,legacy_unrecorded_request}`）；`synthesis` 本身也可在 `result` 缺失时作为 legacy 兼容（读 `ready`/`synthesis`，`legacy=True` 时写 `result` 并将 meta legacy mark true，`:234-241`）。`prepare_publication` 写 `publication.json`：首次 status=ready；如果已存在且 `result_ref` 不是当前 `result.json`（例如旧 `ready.json`），更新为当前 result_ref 但保留 existing status（通常 ready）；否则直接校验 `prepared_publication`/返回（`:324-344`；`:64-76`）。`publication.json` 校验 `target_hash==identity(result.targets)`、`fingerprint==key 尾段`、`source_sha256==manifest`、status ready/published。`mark_published` 将 status 置 published。`save_precision_batch` 检查 publication 和当前章 segment_indices/sources/targets 等价后写章；`recover_publications` 仅在章已经等于结果时把 ready→published 并写恢复事件。
- **失败/重试**：任何 stage 失败后，同 fingerprint 下已完成的 calls/drafts/result 可复用；未完成/失败调用按 stage 重新执行并新写 call json；`meta.legacy_unrecorded_requests` 与 `legacy` 标记只是元数据。`publication` 已 published 的批不会再被 `execute` 修正（`result.json` 已在 `read("result")` 命中直接走 `prepared_publication` 校验）；若校验不一致抛 `PrecisionError`（不会回退覆盖正式章）。正式章的最终状态不是由 publication.status 单独决定：`save_precision_batch` 写入成功或 `recover_publications` 校验成功才视为发布完成；`PrecisionDrafts` 只读返回可用候选（`storage/precision_drafts.py:50-203`）。

---

## 9. Desktop 更新准入与升级恢复 phases

### 9.1 Upgrade attempt marker / 恢复 phases

在线更新准入（`UpdateGuard` open→closed/plugin_closed→cancel open，`backup_plan` 仅 closed 且非 plugin 时可用，`UpdateAdmissionMiddleware` 对非 control mutation 的 token/closed/inflight 计数；BabelDOC 更新在下载后 `prepare(allow_plugin_activity=True)`、失败 cancel 回滚）是 update phases 的前置条件，详见 `DATA_FLOW.md` §9.3；其内存状态在引擎重启后复位。


`backups/.upgrade-attempt.json` 是跨重启的恢复依据（`updates.py:237-302,505-714`）：

```mermaid
stateDiagram-v2
    [*] --> absent
    absent --> prepared : Rust snapshot_sources creates backup and arm_upgrade writes phase prepared
    prepared --> quarantining : offline recover _recover calls _prepare_restore then _phase quarantining
    quarantining --> publishing : live units moved to upgrade-recovery/.../preserved then _phase publishing
    publishing --> absent : replacement verified, _clear_attempt renames marker to .retired-upgrade-attempt.json
    prepared --> absent : healthy startup finish_upgrade_startup consumes marker before READY
    quarantining --> quarantining : interrupted offline recovery resumed by next exact offline command
    publishing --> publishing : interrupted offline recovery resumed by next exact offline command
    prepared --> prepared : startup allowed; non-prepared startup blocks until offline recover_upgrade
```

- **写入者**：Rust `snapshot()` 调用 `migration::snapshot_sources` 生成 `backups/<snapshot>/`（含 `MANIFEST.json`），然后 `arm_upgrade(target_version)` 写 `.upgrade-attempt.json`（`apps/desktop/src/updates.rs:650-668`）；`manifest_sha256` 绑定 MANIFEST 内容。Python 侧只校验/消费/转换 phase，不自动创建 attempt（`updates.py:237-256` 只读校验；`_phase` 写 phase 文件，`:340-356`）。
- **phase 语义/守卫**（`updates.py:259-302,505-714`）：
  - `prepared`：备份完成但尚未开始替换 live 数据。`check_upgrade_startup` 允许启动；`serve` 在 uvicorn started 后且在写 `WENYI_READY` 前调用 `finish_upgrade_startup`：`_attempt` 校验通过后 `_clear_attempt` 把 marker 改名 `.retired-upgrade-attempt.json`，返回 True 并启动 `prune_backups`；若 rename 失败抛 `UpgradeRecoveryRequired` 并停服。因此一个“健康启动”会消费 prepared 尝试（表示安装未破坏数据/已由新版本成功打开），不再提供恢复。
  - 非 `prepared`（`quarantining`/`publishing`）：`check_upgrade_startup` 抛 `UpgradeRecoveryRequired`；`serve` 捕获后设置 should_exit、等 server task、写 `StartupFailure(UPGRADE_RECOVERY_REQUIRED)`（非 0 退出）；此时不会打开 catalog/SQLite、不会消费 marker。
  - `recover_upgrade(workspace,snapshot_id,version)` 离线命令：只接受匹配 attempt.snapshot、尝试 target_version==当前 engine version；`_offline` 通过文件锁排除其他进程；`_snapshot` 校验 MANIFEST checksum/文件哈希/来源/无链接/无 `.lock`/SQLite 头部；`_restore_units` 只允许 `catalog.sqlite3*` 与 `projects/<0|1|...>` 且拒绝外部路径/重复 pid；`_prepare_restore` 复制/哈希校验到 `upgrade-recovery/<snapshot>/staged`，做 staged SQLite quick_check（允许 WAL/热日志回滚的临时副本）；`phase prepared→quarantining`；把 live units（若存在）移到 `preserved/`（只对同一 device、拒绝挂载/链接；先检查所有目标）→ `phase publishing`；把 staged 单元移动到 live（缺失/多余检查）；`_verify_publication` 按 MANIFEST 逐文件 size/sha 验证；`_clear_attempt` 改名为 retired；返回 `RestoreOutcome(status="restored", backup, files)`。任何 `_RestoreRejected`/OSError → failed，不写成功状态；intermediate phase 留给下一次同 snapshot 离线重试。
  - `pending_upgrade` 报告 `available|absent|failed`（RestoreOutcome）；`prune_backups` 校验所有 backups、保留 active attempt 对应 snapshot、recovery 目录对应 snapshot、已 restored 的（`MANIFEST.restored.json` 或 recovery 目录名）、最新快照，其他按 3 个/5 GiB 预算保留或通过回收站/trash 删除；删除失败记 failed 保留。`UNKNOWN`：Rust 侧 `recover()` 在更新失败时只重启旧 engine，并不自动调用 Python `recover_upgrade`（两者职责不同，见 DATA_FLOW §9.3）。

---

## 10. 配置 revision / rebuild 状态

没有独立的持久状态机表；revision 是乐观并发版本号，重建由“removed 字段非空”驱动。`VERIFIED`（`applications_settings` 行 / Desktop settings doc；`global_settings.py:51-75`；`config_rebuild.py:18-99`；`desktop config_rebuild.py:51-113`）。

| 场景 | 条件 | 写入/状态变化 |
|---|---|---|
| 全局保存 / 启动 rebuild | 保存需 `guard(exclusive=True)` 且 revision==current；启动时 `rebuild_settings(original).removed` 或 template 变更非空 → 写 backup（project NULL）+ upsert settings（revision+1），否则不改；每 worker/API 启动都检查，幂等 | revision r→r+1；旧 revision 并发保存 409 `SETTINGS_CONFLICT`；每项事务独立回滚 |
| 项目配置 + Desktop settings | 项目重建在 settings shared lock + `FOR UPDATE` 下进行，changed 才备份 project config/strategy 并 UPDATE；Desktop `save_settings(conn)` merge 当前 saved 与传入文档（保留 library_roots/last_library_root），`_remember_root` 不 bump revision，settings.save 传 revision+1 | 不改变项目领域状态（除 config/strategy）；revision 仅 settings.save/rebuild 变；项目创建/库登记不变 |

- **rebuild 幂等/失败**：Web rebuild 的第一个事务按 `pg_advisory_xact_lock('wenyi:settings')` + `SELECT ... FOR UPDATE` 串行，两个 worker 并发 rebuild 只有一个做 backup/update，另一个看到已重建后的文档（removed 空）不写；项目循环每个项目事务同样使用 shared settings lock 和 `FOR UPDATE`，防止与全局 save 交叉；若在其中失败，该项事务回滚保留旧 config/备份一致性。Desktop `BEGIN IMMEDIATE` 串行。项目 config 无独立 revision（由 `project_write` + runner lock 串行化）。

---

## 11. 未采用 / 不得假定

- **Export `failed` / `expired`**：不存在；`error` 等价失败行；过期是 done→deleting→删除。**Project `deleting` status**：不存在（Desktop project doc bool + sentinel 文件）。**Review `paused`/`cancelled`/`error` status**：不存在（用 interrupted/failed/completed/running）。**Precision `publication.failed`**：不存在（ready/published）。**Autofix index 外部状态**：仅 applying/completed/partial。
- **任何状态字段的 Enum/CHECK**：PG 无 CHECK、SQLite JSON 无约束、Core 多为普通 str/Literal 校验；状态漂移/旧值可在 DB 存在（`UNKNOWN` 历史升级后旧值，仅靠读取容错）。`CONFLICTING`：Review `failed` 被 `is_resumable_status` 当作可恢复，但 skip 逻辑只在 completed/eligible 时跳过；`ReviewRunStore.result.status`、`project.status`、`job.status` 是三套不同状态，不要强行对齐。

---

## 12. 事实 / 推断 / 未知 / 冲突

- `VERIFIED`：上述各状态机的状态字符串、代码位置与主要转移/守卫/副作用；PG `exports`/`jobs` 无 CHECK、Desktop `deleting` 非 status；UpdateGuard/marker phases；Review/Autofix/Precision/Workspace 的核心状态字段；配置 revision 的写入规则。
- `INFERRED`：未在所有历史版本/旧项目数据中验证所有 status 值；`Review failed` 作为 resume 候选在“更新但不匹配的 completed/failed review”组合下的实际选择结果（Stage2 TD-26 线索，需用真实目录序列复现）；Desktop `UpdateGuard._plugin_control` 在 cancel 后的残留状态对后续 prepare 的影响（closed=false 下应被 prepare 重置，未运行验证）；Review/Autofix 多实例并发调用同一 review 目录的竞争（依赖外锁，未在 Store 内部强制）。
- `UNKNOWN`：旧数据库/旧项目里可能存在的遗留 status/termination 字符串（读取路径无完整白名单）；Rust 更新失败路径在异常/杀进程下的 marker 细节（除已读 `snapshot`/`install_prepared`/`recover` 外未逐行追踪）；是否存在自动化把 `status` 从旧值迁移（仅 `config_rebuild` 重建 config/strategy，没有 status 迁移）。
- `CONFLICTING`：Project status 实际是字符串集合而非 schema enum，`schema.sql` 没有 DEFAULT 的枚举/CHECK（只默认 `created`），但文档/API 假定有限值；Review `result.status` 集合（running/completed/interrupted/failed）与 `ReviewItem.status`（pending/fixed/failed/unchanged，`schemas.py:351-358`）是两个不同枚举；Autofix record `status` 与 location `status` 都有 `failed` 但语义层级不同（一个候选来源，一个发布位置），阅读旧代码时不可混用；Precision `publication.status=published` 与 `recover_publications` 的“ready 可恢复为 published”不表示正式章一定已写入（需结合章 targets 检查）。
