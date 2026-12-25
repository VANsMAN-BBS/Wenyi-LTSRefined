# 稳定性与一致性评审

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

范围：崩溃/重启/续跑路径、并发竞态、部分成功与孤儿清理、幂等与重复防止、状态机缺口、恢复可观测性与测试缺口。方法：只读源码，复核 Stage 2 技术债（TD-02/03/04/07/10/11/13/14/15/16/18/26 等）并交叉核对两份审计线索。未运行任何测试、服务或故障注入；所有“影响/触发时序”除代码直接证明外均标为 `INFERRED`。安全面见 `SECURITY_REVIEW.md`，调度细节见 `TASK_SCHEDULING.md`。

严重度（静态判断）：**高**＝数据丢失/不可恢复或任务长期卡死且触发条件现实；**中**＝部分失败/需人工恢复/资源泄漏；**低**＝窄窗口或可自愈。

## 1. 崩溃/重启/恢复路径核对

### 1.1 初始化与 `prepare`（manifest 最后提交）

- **事实**：`PreparationService.prepare`（`packages/core/wenyi_core/pipeline/prepare/preparation.py:83-240`）先用 `begin_initialization(source_hash)`（PDF 在解析前调用以保留转换缓存/事件），再解析/缓存 `parsed_document.json`（按 `source_sha256` + `ingest_config` 命中，解析后再算哈希检测解析期间变更），在书级 `store.lock()` 内完成选段、语言检测与策略冻结、`stage_document`、语言策略 checkpoint、书名/章节摘要、分析缓存，最后才 `save_manifest`（`initialized=True`）并 `finish_initialization()` 删除 `.initializing.json`；`finally` 中 flush 用量。`exists()` 以 manifest（或文件后端的 pending 发布日志）为准。
- **Web**：`begin_initialization` 在 `state_lock` 下清 `initialized` 并清空派生表/产物；`save_manifest` 置 `projects.initialized=true`；`finish_initialization` 是 manifest 提交后的单条 UPDATE（崩溃窗口留 `initialization_sha256` 非空但 `initialized=true`，无害）。`begin_initialization` 同源清理策略在 PG 与 SQLite 不一致（审计 §3.7）。
- **Desktop/File**：`SqliteStorage` 用 `manifest.json` 产物 + `initializing.json`；`RunStore` 另有 workspace pending 日志。未初始化项目 `GET /projects/{pid}`/摘要走 `parsed_source`（按 `source_sha256` 读取缓存），不读 staged manifest。
- **残余风险**：解析缓存损坏不会自动重建（MinerU 派生 EPUB 损坏时读取失败直到清缓存/重导，`pdf_reader.read_pdf:87-106`）；初始化中断后重跑会重新进入 `begin_initialization`，同源时可保留部分缓存，但若失败发生在 `prepare_usage_commit` 与 checkpoint 推进之间，见 1.3。

### 1.2 章节发布日志（File）与事务等价物

- **File**：`ChapterPublication.commit`（`storage/chapter_publication.py:46-82`）在同一状态锁内读取章节与 manifest 当前文本，计算 `before/after` SHA-256 与规范化 after 镜像，先原子写 `.chapter-publication.json` 并 `sync_directory`，再分别原子写章节与 manifest、再次 `sync_directory`，最后删除日志并 `sync_directory`。`ChapterPublication.read` 校验版本、索引、章节 `index`、源哈希一致、章节条目唯一、镜像 `after` 摘要、磁盘当前内容摘要必须等于 `before` 或 `after`；`materialize()` 只重放未应用的镜像，`RunStore` 在读取状态前恢复。若磁盘内容既非 before 也非 after → `ValueError`（拒绝覆盖外部修改）。
- **SQLite/PG**：章节与修订/状态在单个状态事务/savepoint 内提交（`sqlite.py:710-769`、`storage_pg.py:390-496`），不需要文件日志；嵌套失败回滚 savepoint（PG/SQLite）或仅释放锁（File，无回滚）。
- **残余**：`write_text_atomic` 不自动 fsync 目录，章节发布日志与 workspace 发布显式调用 `sync_directory`，但普通 `save_chapter`/`save_manifest`（非 `save_chapter_with_status` 路径）依赖文件系统对 rename 的持久性；POSIX 掉电窗口内的持久性为 `INFERRED` 风险。

### 1.3 用量账本（两阶段绝对值日志）

- **事实**：`UsageCoordinator.flush`（`pipeline/run/runtime_usage.py:31-81`）与三后端的 `prepare_usage_commit`/`recover_usage` 实现“状态锁内先写 pending 日志（含每目标 `before/planned` 身份）→ 释放锁推进 checkpoint → 第二个状态锁内发布绝对值并删日志”。恢复校验目标身份只允许 `{before, planned}`，否则抛 `ValueError("Usage ledger changed outside its pending commit")`（安全但会卡住后续 flush）。
- **SQLite/PG**：发布+删日志在同一事务（`sqlite.py:1156-1193`、`storage_pg.py:706-722`），崩溃原子回滚或提交。**File**：逐目标原子写，日志删除在所有写之后；崩溃在中间则重试幂等补写剩余目标。
- **残余风险**：TD-03——同一 LLM 客户端被两个活动 runtime/协调器共享时，各自 checkpoint 与 `threading.Lock` 不能跨 runtime 串行，交替 flush 可重复计费（逻辑推断，测试未覆盖共享 tracker）；`prepare_usage_commit` 与 checkpoint 推进之间异常可有窗口（审计以测试覆盖了部分路径）；直接调用 `save_usage`/`write_artifact("usage.json")` 绕过日志；File 的 `prepare_usage_commit` 不自带锁，依赖外层状态锁；`ValueError` 身份冲突会把项目置于需人工处理的状态（无自动修复流程）。

### 1.4 Review 运行存储与恢复（TD-26）

- **存储**：`ReviewRunStore`（`review/run_store.py`）每次 review 一个目录 `reviews/review-<ts>[-NN]/`，含 `created.json`、`result.json`、`usage.json`、`events.jsonl`、`rounds/metadata.json`、`checkpoint.json`、`chunks/`、`initial/`、`agents/`、`fixers/`、`autofix/index.json` 等；`round_scope` 为实例级状态（不可嵌套）。结果状态可用 `running/interrupted/failed/completed`。
- **恢复判定**：`_open_session`（`review/review_workflow.py:133-244`）要求最新 review 目录的 `result.json` 为 `completed` 且 `reviewed_content_digest`、完整配置快照（含 guidance/object-ref hash）与术语指纹一致才跳过；否则 `find_resumable` 从新到旧找首个状态可恢复且指纹匹配的目录。`ReviewCheckpoint.restore` 从 `checkpoint.json` 恢复状态、clamp 轮数并从 chunk 缓存重建快照；`phase="scan_done"` 可在重新评估决策后继续 fix 轮；`fixers/` 仅在 status finished 且 round/refs/locations/before hash/issue id 集合全部匹配时复用 trace。
- **失败路径**：`BaseException` 捕获——非 `Exception`/可恢复 provider 中断保存用量并 `mark_interrupted` 后重抛；其他 `Exception` 写 `partial_issues.json`/`partial_patches.json`、`status=failed`、保存用量并重抛；两者均可恢复。`write_completed` 用 `effective_issues` 合并 blocked/failed-fixer 问题，保证 fixer 失败不会让问题消失。
- **残余**：`find_resumable` 不检查是否存在更新但不匹配的 completed review，可能恢复更旧的 failed/interrupted review（TD-26，`VERIFIED` 代码逻辑）；陈旧 review 目录无清理策略（磁盘累积）；`round_scope` 实例级并发使用会串轮（当前单线程 review 不受影响，`INFERRED`）。
- **测试**：`test_routing_resume.py`、`test_review*.py` 等存在（未运行）。

### 1.5 Autofix 发布索引

- **机制**：`ReviewAutofixService.resume_pending` 在打开新会话前先处理最新 review 的 `autofix/index.json`：`applying` → `_apply_index`；`completed/partial` 但 `result.json` 尚无 `autofix` 块 → `publisher.finish`；已有则不再发布旧索引。`save_plan` 在任何正式章节改写前写 `plan.json` 与 `index.json`（`status=applying`，含版本、inference、review_id、records、locations 的 `before/before_hash/target/target_hash`）。`AutofixPublisher.apply` 按章节/索引顺序校验类型与范围，仅在 `current == before` 且 `hash(current) == before_hash` 时写入，`current == target` 幂等记 `applied`/`no_net_change`；否则 `failed` 且 `formal_target_changed`；每写一章/对齐后更新索引；`finish` 状态为 `completed` 或 `partial`，重复调用同状态不重写 `result.json`。
- **残余风险**：`apply` 在书锁内加载整章、内存修改后 `save_chapter(chapter)` 整章回写；若存在只持 `state_lock` 的并发编辑路径（Web 编辑路由），其他段落的修改可能被覆盖（TD-10 关联，`INFERRED`，未穷举全部编辑路径是否也取书锁）；索引 `applying` 崩溃后重入可重放，但如果用户/旧版本在崩溃窗口改了同一段，则发布失败并保留 `failed` 记录（设计内）。

### 1.6 Workspace 发布/恢复（`storage/workspace.py`）

- **事实**：`WorkspaceStorage.publish(record)` 在调用方持书锁与状态锁下先把 `workspace-pending` 日志（`{publication: checksum(record), record}`）原子写入并 `sync_directory`，再 `_finish`：校验源哈希、预检所有镜像（当前值必须等于 `after` 或 `before`，否则 `ArtifactCorrupt("Publication conflicts with changed …")`）、写受影响章节/术语表/manifest、写 `workspace-publications/<sha>.json` 历史、`sync_directory`，最后删 pending 日志。`recover(source_sha256)` 在书锁 + `workspace_recovery()` 锁下校验 checksum/源哈希后调用 `_finish`，可重复重放。
- **残余**：每次发布追加一份完整历史记录，`workspace-publications/` 线性增长（TD-18，`VERIFIED` 代码）；`recover_publications` 需要在下次操作前被调用，否则 pending 现象保留到人工/下次运行（`INFERRED` 入口覆盖）；完整历史无垃圾回收。
- **关联**：`Orchestrator.run_steps` 在 translate 后释放书锁再重新获取（TD-10，`pipeline/orchestrator.py:232-348`），期间其他写者可能插入；核心内置流程常规 `run()`/`run_review()` 在单次锁内完成。

### 1.7 项目创建、上传替换与导入

- **Web 创建**：`new_project_dir`（如适用）→ `save_source`（排他写、SHA）→ `registry_guard` 事务内 `create_project`（失败删源）→ `start_job`；若 `start_job` 返回 503，把项目置 `error` 并返回身份（源已持久化，可重试）。崩溃在“源已写、目录行未建”之间：留下 `<pid>` 目录与 `source-*` 孤儿（无 GC，`VERIFIED` 无清理路径）。
- **Web 上传替换**：`project_write` 内 `save_source` → `state_lock` 删 `preview.json`/`parsed_document.json` → `set_project_source`；崩溃在删缓存后、更新行前：旧缓存缺失但源引用仍指旧源（需重新 parse），新 `source-*` 孤儿；旧 `source-*` 永不删除。
- **Desktop 创建/导入**：`LocalBackend.create_project` 在目录库事务与显式库根登记（`_remember_root` 同事务）；`import_project` 先全树哈希→`copytree` 到 `<dest>.importing`→复算哈希→`rename`→建行/重写 marker/回读→最后 `rmtree` 原目录。崩溃窗口：`.importing` 残留会被后续导入拒绝（提示人工检查）；`rename` 后、建行前崩溃则留下未登记但完整的项目目录（不自动发现）；建行后、删原目录前崩溃则原目录与库内副本并存（用户可再导入被 `ALREADY_REGISTERED` 拒绝，需手工删原目录）。这些窗口不会丢数据，但会产生孤儿/重复副本。
- **Desktop 删除**：见 1.10。

### 1.8 导出保留与清理（Web/Desktop）

- **事实**：成功发布时在同一事务内把 job/export 置 done，并把超出 `EXPORT_LIMIT=5` 的旧 done 导出标为 `deleting`（Web `export_retention.publish_export:62-106`；Desktop `publish_export:1311-1363`）；提交后再删文件（Web session history 锁；Desktop `.export-history.lock`），文件删除成功后删行/留 tombstone 供重试。Desktop 下载用引用计数租约（`_export_leases`）阻止清理正在下载的文件；HTML 资产目录递归删除；旧版多文件 HTML 下载时转自包含。
- **恢复**：Web 恢复循环每 30s `recover_export_cleanup`；Desktop 启动/周期 `recover(export job=error & export unfinished)` 只把 job/export 置 error，tombstone 清理由下次 publish/open 释放或 `recover_export_cleanup` 触发；Desktop 已 `deleting` 但文件删失败的重试依赖 `publish_export`/`open_export` 释放租约、下次启动或周期恢复？`LocalRuntime.recover` 只枚举 `recoverable_jobs()`（job 层面），因此仅当对应 job 仍为 error/未完结时才触发；已被标 `deleting` 且无活动 job 的历史条目，若文件删除失败且此后无新发布/下载，可能不再被重试（`INFERRED`，见 `local_runtime.py:515-536`、`local_backend.py:1365-1385,1397-1414`）。
- **失败/孤儿**：渲染失败只写私有 `<exports>/<export_id>/<filename>` 后抛错，`fail_export` 不改文件；没有任何路径清理失败/取消导出的私有目录（`exporting.py:56-58,99-107`，Web/Desktop 相同，TD-14 关联）；成功清理后留下空的 `<export_id>/` 目录（`unlink` 文件不删目录）；Desktop 失败 job 若没有 export_id 会被恢复直接置 error；Web `fail_export_admission` 失败则靠恢复循环的第二个 UNION 兜底。

### 1.9 Desktop 更新备份/恢复（TD-07）

- **写入（Rust）**：`desktop_update_install` 经 `UpdateGuard.prepare/backup-plan` 后停引擎，`migration/backup.rs` 逐字节复制 catalog+WAL/SHM/journal 与项目目录（排除 `.lock`、拒绝链接/特殊/他人文件、拒绝源与目标重叠、按 10% 余量检查磁盘），写 `MANIFEST.json`（逐文件 SHA-256 与源映射）并复读校验，写 `.upgrade-attempt.json` 武装目标版本，再调 `update.install(bytes)`。
- **恢复（Python）**：启动时 `check_upgrade_startup`/`create_context` 检测未完成尝试（`updates.py:191-303,505-714`）：快照 MANIFEST schema（1/2）与目标版本、文件集合（`catalog.sqlite3` + `projects/<n>`）、`_owned` 文件类型/属主/硬链接检查、SHA-256、在一次性副本上 `sqlite3 quick_check`；暂时不可恢复时启动拒绝并给出 `UPGRADE_RECOVERY_REQUIRED`（`StartupFailure`），不自动回滚。离线 `--recover-upgrade [SNAPSHOT]` 才执行：阶段 `prepared → quarantining → publishing`，隔离现网单元、发布暂存副本、原子移动+目录 fsync、外部库项目拒绝恢复（`:513-516`）；启动门仅接受 `prepared`，`finish_upgrade_startup`（在服务可用后、发 `WENYI_READY` 前）才消费武装标记。`prune_backups` 保留 3 份且 ≤5 GiB、保护 active/recovered/latest、经回收站删除。
- **残余风险**：Rust 写 MANIFEST/武装标记与 Python 读/校验为两套独立实现（常量/schema 版本/路径命名双份），`Snapshot::load/verify` 在 Rust 侧当前未被此构建使用；测试各自合成快照，无 CI 用例让“Rust 生成快照 → Python 恢复”端到端通过（TD-07，`VERIFIED` 审计结论）。字段漂移会在升级后首启才暴露。恢复失败/隔离目录残留需人工处理；`upgrade-recovery` 目录与 `backups-trash` 无自动清理（`INFERRED`）。

### 1.10 删除、配置重建与设置

- **Web 删除**（TD-04）：`PostgresRepository.remove_project` 在 `project_write` + export-history session 锁内查活动 job/export，`shutil.rmtree(directory)` 后才删 PG 行；无持久墓碑/隔离重命名。崩溃/部分 `rmtree` 失败：目录可能已缺源文件/章节缓存/导出，但 PG 行仍在且 `initialized=true`，重试删除可继续；在重试前项目可被列出，读取/恢复/导出可能失败。`rmtree` 抛 `OSError` 时整体报 409 `PROJECT_BUSY`（文案说“running task/关闭占用文件”），不留中间状态标记。
- **Desktop 删除**：`.deleting` 哨兵 → 目录库 `deleting=True` → 删目录 → 删行；重启时 `deleting` 行被过滤/重试，`_admitted_project_directory` 用记录根/归属链接/marker 派生目录，不信任用户输入路径（`local_backend.py:714-888`）。崩溃窗口安全，最坏留下哨兵目录需下次重试。
- **配置重建**：Web 在 settings 排他事务锁 + `application_settings ... FOR UPDATE` 内：变化时先 `INSERT configuration_backups` 再更新设置（同事务提交）；随后逐项目在 settings 共享锁 + `projects ... FOR UPDATE` 下先备份再更新 config/strategy（各自事务）。崩溃后重启会幂等重试；备份/更新不会出现“有备份无更新”或反向的持久分裂（同一事务）。API 与两类 worker 启动都执行（并发由锁串行），额外写入负载与权限要求见审计。Desktop 的 `rebuild_saved_settings` 在目录库事务中完成同样逻辑（`desktop/config_rebuild.py`），目录库 `executescript` 初始化的隐式提交使首次建表非完全原子，但 `IF NOT EXISTS` 可自愈（`INFERRED`）。
- **Desktop 设置**：`DesktopSettings.save` 在单个 `BEGIN IMMEDIATE` 事务中校验 revision、同步项目配置、写设置并 `credentials.reconcile`，提交后再做 vault 删除；若提交后进程崩溃，被移除连接的 vault 密钥成为不可达孤儿（不泄露使用面，只占 vault 条目），`discard_detached` 丢失重试（`INFERRED`）。

### 1.11 任务恢复与终态发布（详见 `TASK_SCHEDULING.md`）

- **回执优先**：`runner.execute` 在释放写锁前把 `workflow_outcome` 写入 `jobs.result`；`finish_catalog_job` 在 job 仍 queued/running 时优先采用回执，否则用 fallback（recovery 的 interrupted/paused）。已终态 job 不会被覆盖；`finish_workflow` 只更新最新 workflow 才改项目状态。
- **Web 恢复**：每 30s（两 worker 各自）查 >2min 的 queued/running（及 export error + export 未完结）；非阻塞锁 + 取到锁后重读、比较 `updated_at` 字符串、queued 时问 Arq；导出置 error 并记 `export_interrupted`，workflow 置 interrupted/paused 并记 `task_interrupted`。长模型调用因持 session 锁不被误杀。
- **Desktop 恢复**：启动时全量中断 `recoverable_jobs()` 中不在 `_submitted` 的项；周期恢复只处理 >120s 的项；`_interrupt` 以非阻塞锁判定活写者，`BlockingIOError` 返回 False。`_run_job` 在 `accepting=False` 时把未进入的任务直接中断。
- **残余**：job 在 claim 后、写回执前崩溃且写锁已释放，要等恢复周期（Web 最多约 30s 轮询；Desktop 周期最多 30s + 120s 年龄门槛）才变 interrupted/paused，此间 UI 显示 running（`progress_quiet` 标记仅在 2 分钟无阶段更新时提示）；PG 恢复的 `updated_at.isoformat()` 字符串相等依赖同一列格式化（推断通常成立，时区/会话差异会跳过真正陈旧 job）；Desktop 周期恢复先快照再在锁内重读但未在锁内复核 120s 年龄（窄竞态，`_submitted` 缓解）。

## 2. 并发与竞态风险（含证据、触发、影响、缓解、残余、验证）

| ID | 风险 | 证据 | 触发 | 影响 | 现有缓解 | 残余 | 建议验证 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| R-01 | Web 项目删除跨文件/DB 非原子（TD-04，高） | `adapters.py:97-130` | `rmtree` 中途崩溃/部分失败/断电 | 项目仍在列表且 `initialized=true` 但缺源/缓存/导出；恢复/导出失败 | 活动 job/export 检查、锁、可重试；409 文案 | 无墓碑/隔离，无恢复扫描 | 真实 PG：标记删除→杀进程→重试/列表/读取/导出；部分文件占用模拟 |
| R-02 | Desktop workflow 无并发上限（TD-13，中-高） | `local_runtime.py:190-196,242-272,554-571`；`workflow_child.py` | 多项目同时启动 workflow | 进程/线程/内存/句柄/DB 连接膨胀；关停等待变长；SQLite 每连接 `quick_check` 放大 | 同项目 OS 锁、每 run 独立线程/进程、父看门狗 30s | 无全局信号量/队列/关停期限 | 突发 N 个项目启动，测资源峰值、关停时长、恢复时长（临时数据根） |
| R-03 | 导出取消失效/关停被渲染拖住（TD-14，中） | `execution/exporting.py:122-131`；`local_runtime.py:554-567` | 长 PDF/大书渲染时用户取消、worker 关闭、Arq 超时 | 槽位（Web 1/2；Desktop 消费者）长时间占用；关停等待直至父看门狗强杀；超时后任务仍持锁 | shield 保证发布一致；父看门狗最终强退 | 渲染无取消点/超时中断；强杀后导出 job/export 靠恢复置 error | 注入慢渲染/挂起渲染，验证取消延迟、槽位释放、强杀后的恢复 |
| R-04 | PG session 锁跨实例重入自死锁（TD-11，中，条件性） | `storage_pg.py:98-130` | 同线程用新 `PostgresStorage` 实例对同项目同 scope 重入 `lock/export_lock/assemble_lock` | `pg_advisory_lock` 无限阻塞、不可取消；连接/线程挂死 | 同实例 thread-local 深度表；调用点当前未出现同 scope 跨实例嵌套 | 无超时/跨实例登记；阻塞等待不会被 stop/取消打断 | 真实 PG 写测试：两实例同 scope 嵌套 + 超时/取消；审计调用图防回归 |
| R-05 | 共享 LLM 客户端/多协调器用量重复计费（TD-03，中-高） | `runtime_usage.py:31-81`；`workflow.py:138-147` | 同一 client 被两个活 runtime 交替 flush，或 prepare 后 checkpoint 前进前异常 | 账本重复/不一致计费 | 两阶段日志、绝对值发布、`recover_usage` 身份校验、flush 线程锁 | 锁/checkpoint 仅进程内单 coordinator；异常窗口未完全封死 | 共享 tracker 两 runtime 交替 flush 单测；故障注入 prepare→checkpoint 异常 |
| R-06 | Autofix 整章回写与并发编辑覆盖（TD-10 关联，中，条件性） | `autofix_publish.py:47-88`；`translation.py:432-444`；`orchestrator.py:232-348` | `run_steps` 锁间隙或其他仅持 `state_lock` 的写者与 reviewer 并行 | 其他段落编辑被整章内存副本覆盖 | 常规 workflow 持有书锁贯穿；API 常规写经 `project_write` 对 running/pausing 项目拒绝 | `run_steps`/直接 state_lock 写者未全局排他 | 枚举所有 `state_lock` 写路径；并发编辑 vs autofix/`run_steps` 集成测试 |
| R-07 | async 端点内同步 DB/受理阻塞事件循环 + 池 16（中） | `job_service.py:48-73`；`routers/export.py:58-65`；`routers/projects.py:66-126`；`db/pool.py` | PG 慢/锁等待/Redis 慢时并发请求 | 全部 HTTP/WS 卡顿；池耗尽 → 503；worker 侧 `PoolTimeout` 未映射 | 部分路由用 `to_thread`（导出解析、settings ping）；`PoolTimeout→503 Retry-After` | 受理与创建仍同步；池大小对线程池偏小 | 压测并发创建/启动 + 慢 DB 代理，观测事件循环心跳与 503 比例 |
| R-08 | File `state_lock` 无事务回滚（TD 无独立编号，中，CLI 路径） | `run_store.py:216-245` | 嵌套状态锁内层失败而外层继续/捕获 | 外层已写 JSON 部分持久、调用方以为原子 | 状态锁互斥；章节发布/用量日志各自补偿 | 共享领域代码假设 savepoint 语义时 CLI 行为不同 | File 后端嵌套失败契约测试（对照 SQLite/PG） |
| R-09 | PG 直接产物/字段写入未取 `state_lock`（中，条件性） | `storage_pg.py:587-644` | 未来调用方在无锁下做读改写 | 并发丢失更新 | 当前调用方持状态锁/单语句原子 | 端口未标注锁定要求 | 契约测试：无锁并发 `write_artifact`/`_save_field` |
| R-10 | Desktop 设置/凭据读守卫拿目录库写锁（低-中） | `desktop/settings.py:35-38`；`routers/credentials.py:57,104,119` | 状态读取与写事务并发；vault 慢 | 状态查询/凭据页偶发 409 “workspace busy” | 5s `busy_timeout`；vault I/O 在事务外 | `exclusive=False` 被忽略 | 并发读写目录库测试，观察 busy 频率 |
| R-11 | SQLite 每连接 `quick_check` 与 N 项目列表放大（TD-15，中，性能） | `sqlite.py:188,276-317`；`local_backend.py:357-388,541-591` | 列表/详情/每次 `storage_for` | 启动/列表延迟随项目数放大 | 每项目独立库；无共享连接池 | 每次新实例都检查；无缓存策略 | 基准：50 项目列表/摘要请求的耗时与 I/O |
| R-12 | SQLite 历史时间戳文本排序/时区（TD-16，低-中） | `sqlite.py:887-934,936-1024,1239-1247` | 本地偏移不同的修订/事件混排 | 历史顺序错乱（未复现） | 同一环境通常偏移一致 | 无排序键/UTC 归一 | 构造跨 DST/时区偏移的历史行，断言顺序（对照 PG） |
| R-13 | Desktop 导出 tombstone 清理重试不完整（中，低概率） | `local_runtime.py:515-536`；`local_backend.py:1365-1385,1397-1414` | 已标 `deleting` 的历史文件删除失败，且此后无新发布/下载/重启 | 文件与 tombstone 残留至下次触发（启动时并无全量 tombstone 扫描） | 发布/打开导出时重试、租约保护 | 启动/周期恢复只看 `recoverable_jobs()` | 删除失败注入（文件占用）后仅重启，检查 tombstone 是否被清理 |
| R-14 | 长任务占满槽位时的可见性与恢复（低-中） | `workers/recovery.py:25-93`；`docs/development/web.md:184-199` | 模型调用数小时或锁等待 | 任务看似 running；Web `progress_quiet` 2 分钟提示但无强制；阻塞锁等待不可取消 | 恢复以锁为活写者判据、不误杀；Arq 超时/取消 final drain | 无心跳行；`BlockingIOError`/PG 等待中的任务无取消点 | 模拟锁等待中的重复投递与暂停，测 stop/取消延迟与 drain 告警 |
| R-15 | worker/API 启动竞争与重建写入（低-中） | `workers/__init__.py:41-46`；`api/config_rebuild.py:18-99`；`db/pool.py:21-42` | 多副本同时启动/迁移/重建设置 | 启动串行等待；权限不足导致 worker 启动失败 | schema/settings advisory 锁、行锁、幂等重写、备份 | 运维耦合（DDL 权限/启动写放大） | 两 API + 两 worker 并发冷启动；只读角色启动失败演练 |
| R-16 | Desktop 周期恢复 120s 年龄未在锁内复核（低） | `local_runtime.py:515-526,465-513` | 快照后、取锁前任务被更新/新建 | 理论上误中断新鲜 queued/running job（`_interrupted` 只在拿不到 `_submitted` 时） | `_submitted` 集合、同事件循环串行、重新读状态/回执 | 年龄条件未在锁内复验 | 人工调度交错（hook `_interrupt` 前更新 job）测试 |

其他已核对事实：`locks._HELD_LOCKS` 无锁依赖 GIL；`queue._pools` 不关闭；`PostgresStorage` 部分 f-string 仅常量列名（无注入）；`workspace-publications` 历史线性增长（TD-18）；插件旧安装/缓存不清理；`ProjectLocationUnavailable` 使孤儿恢复跳过外部库不可用项目（`_interrupt` 返回 False），库恢复后依赖下一次周期/启动重试。

## 3. 失败与部分成功处理

- **Workflow 失败**：operation 抛 `BaseException` → 记 `pipeline_error` 事件（`error=str(error)`、`error_type`）→ 回执 `error` → `publish_outcome` 更新 job/项目为 error 并写指标/Redis 错误事件；已提交的批次/章节/用量保持可续跑。暂停（`KeyboardInterrupt/RequestCancelled/RequestStopped`）回执 `paused` 项目状态转换由 `finish_workflow` 决定（`project_status or status`）。
- **Workflow 子进程**：启动 OSError → supervisor `publish_outcome(error)` 后抛出；非零退出或无 result → `interrupted/paused` 并附通用错误；暂停/停止 → kill → 强制发布 + 补记时钟。supervisor 自身被取消时等子进程 reap 后重抛。
- **导出失败**：`execute` 捕获 `BaseException` 并在 export 锁内 `fail_export` 后重抛；失败的私有输出留盘（见 1.8）；`publish_export` 校验 job/export 归属与状态，非法则抛错，此时 `execute` 的异常路径会尝试 `fail_export`（若 export 已 done 则不匹配，状态保持不变，`INFERRED`）。
- **入队补偿**：Web `fail_admission`（按最新 job 条件恢复项目状态）与 `fail_export_admission`（PG CTE 更新 job/export）幂等且带 owner 条件；Desktop 在事务内完成并复查状态；若补偿本身失败，恢复循环第二 UNION / Desktop `recoverable_jobs` 兜底。
- **设置保存**：revision 冲突→409 `SETTINGS_CONFLICT`；Desktop vault 新密钥写入失败时按 `storage` 回退 session 或报错并 `abort` 清掉已写 vault；提交失败 `abort`，提交成功后 `finish` 删旧密钥（提交后清理失败留下 vault 孤儿，见 1.10）。
- **Review Autofix 部分成功**：位置级失败（`formal_target_changed`/`invalid_index_location`）记 `failed`，整体索引状态 `partial`，已成功位置保留并写回索引；`finish` 汇总写入 `result.json` 的 `autofix` 块；后续 resume 看到 `completed/partial` 且有 `autofix` 块则不再重复发布。

## 4. 孤儿与清理一览

| 对象 | 产生原因 | 清理机制 | 残余 |
| --- | --- | --- | --- |
| 失败/取消导出的私有目录 `<exports>/<export_id>/` | 渲染抛错/被杀 | 无 | 永久占盘直到项目删除（TD-14）；成功保留后空目录也残留 |
| 旧 `source-*`（Web 上传替换） | 替换源不删旧文件 | 无 | 永久占盘；项目删除时随目录清掉 |
| `source-*` 与 `<DATA_DIR>/<pid>`（Web 创建在入行前失败/崩溃） | 源先写后入行 | 创建异常路径删源；崩溃无 | 目录孤儿，无扫描 |
| Desktop `.importing` 暂存 | 导入中断 | 异常时 `rmtree(staging)`；已存在则拒绝新导入 | 需人工检查/删除 |
| Desktop `.deleting` 目录/行 | 删除中断 | 重启后 `recoverable_jobs`/删除重试按标记推进 | 最终一致 |
| Web 导出 `deleting` 行 | 发布时轮转或清理中断 | 恢复循环 30s `recover_export_cleanup` | 文件被占用持续失败会反复告警 |
| 空 target / Worker 子进程 / 插件子进程 | 关停/崩溃 | stdin EOF/owner 看门狗/父看门狗 30s；`_watch` 标记 exit | 非 Windows Job Object，树杀依赖管道观察（`INFERRED`） |
| BabelDOC 旧安装与 `.part`/下载缓存 | 更新/重试 | `.part` 在 finally 删；旧安装与已完成缓存不删 | 占盘；无版本 GC |
| Desktop 备份/`upgrade-recovery`/`backups-trash` | 更新恢复 | `prune_backups` 保留 3 份/≤5 GiB、回收站删除 | 恢复隔离目录/回收站残留需手工/系统清理（`INFERRED`） |
| 终止 Arq job 记录 / 旧 review 目录 / workspace 发布历史 | 正常运行累积 | 无 TTL/GC | 存储长期增长（TD-18 等） |

## 5. 幂等与重复防止

| 操作 | 机制 | 残余缺口 |
| --- | --- | --- |
| Workflow 启动 | `active_run_id` 复用；`_job_id=run_id`；claim CAS + latest 校验；终态不覆盖 | 同 kind 复用依赖项目状态未 busy；`paused` 后需显式 resume |
| 导出受理 | Web 在 history 锁内复用 queued 且 format/options/配置快照/源身份匹配的记录；Desktop 无查重 | 已完成导出再次请求重新生成（预期）；Desktop 重复 queued 导出 |
| 恢复/补偿 | `finish_catalog_job` 仅在 queued/running 生效；已完成 job 不被旧投递/恢复覆盖；导出状态 owner 行校验（`ports/exports.py:export_transition`） | 恢复把孤儿导出置 error 后不能自动续跑（需新建导出） |
| 用量 | 两阶段绝对值日志、`recover_usage` 写前恢复、每批/章 flush | TD-03 共享客户端；直接 `save_usage` 绕过 |
| 章节发布 | File 发布日志幂等重放；SQLite/PG 单事务；`save_chapters` 合并修订 | File 普通写入无回滚（R-08） |
| Review Autofix | 索引 `applying` 重放；位置 `current==target` 记已应用；hash 绑定；inference 变更拒绝 | 整章回写竞态（R-06）；成功/部分成功后不重复发布 |
| Workspace 发布 | `workspace-pending` + before/after 校验 + checksum 历史；`recover` 幂等 | 历史无 GC；需触发 `recover` |
| 上传替换 | 每次新 UUID 文件、先失效缓存再换引用 | 旧源孤儿 |
| 设置保存 | 乐观 revision + 事务锁 | 无 |
| Desktop 更新安装 | `UpdateGuard.prepare` 关闸并拒绝活动任务；快照后才安装；启动门只认 `prepared` | 失败/取消后的闸门恢复由控制路径显式 `cancel` 或重启；备份保留策略可能删旧快照 |

## 6. 状态机缺口与不一致

1. **运行中 job 在崩溃后长时间显示 running**：回执未落盘时只有恢复循环（Web 30s 轮询 + 2min 年龄；Desktop 30s + 120s 年龄）能改状态；无外部心跳表（`UNKNOWN` 前端超时表现）。
2. **Desktop 任务超时语义**：`_stop_job(timed_out=True)` 先取消再 `_interrupt`，若写者未响应取消且拿不到锁（锁被自己仍持有的写者占用？取消目标已完成时释放）则以 `paused/interrupted` 接受并通知 `task_timeout`，不必然落 `error`（依代码路径 `local_runtime.py:443-463`，实际结果 `INFERRED`）。
3. **导出取消/超时**：`shield` 使取消语义变为“等完成”；Arq `job_timeout` 触发取消但渲染继续，Arq 可能已按超时记失败而导出随后发布成功（同一 job 状态先被谁写由锁与 owner 校验决定，`INFERRED` 需实测）。
4. **Review resume**：`find_resumable` 可能恢复更旧的不匹配 completed 的 failed review（TD-26）；`mark_chunk_done`/checkpoint 与 chunk 文件之间崩溃按重建逻辑处理，未覆盖所有组合（`INFERRED`）。
5. **`run_steps`**：translate 后释放书锁再取（TD-10），与其他写者的交错未完全排他；Autofix 与并发编辑覆盖风险见 R-06。
6. **部署/启动**：Web `ProjectLocationUnavailable` 类似情况在 Desktop 恢复中跳过（返回 False），外部库重新挂载前无法恢复；项目仍显示 running/error 直到下次周期。
7. **Web 删除 409 语义混淆**：`project_write` 把 export-history 锁竞争与“运行中任务”都报 `PROJECT_BUSY`，`remove_project` 的 `rmtree` 失败也报 `PROJECT_BUSY`（状态码一致但原因/重试建议不精确）。
8. **Desktop 更新闸门**：`prepare` 成功关闭后，若原生侧在安装前崩溃/取消而未调用 `/desktop/updates/cancel`，Python 进程内 `closed` 保持直到 sidecar 重启；原生 `UpdateGuard.cancel` 与插件控制权限由 `_plugin_control` 区分（`updates.py:62-105`）。

## 7. 健康与恢复可观测性

- `/health` 始终 200（DB 失败仅 `db: unavailable`），不能作为数据库故障告警；无 worker 健康端点；worker 恢复循环成功/失败只体现在日志（失败 `Could not inspect interrupted tasks`）与指标（`wenyi_tasks_total` 的 interrupted 计数、`wenyi_queue_depth`）；`wenyi_queue_depth` 只统计 queued，不含 running 或长时间卡住的任务。
- `progress_quiet`（工作流视图标记运行中任务 2 分钟无阶段更新）不授权停止/接管写者（`docs/development/web.md:188`）；Redis 进度 7 天 TTL + 10s 统计 TTL 是观测值，DB 为准。
- Desktop 诊断记录受限字段的失败类别/任务事件（`task_started/failed/cancelled/finished/timeout`、`task_timeout` 通知），不含原始错误消息；`FailureAttributes` 投影用于脱敏。诊断文件轮转/上限见 `DEVELOPMENT_AND_DEPLOYMENT.md`。恢复期间的锁竞争、`ProjectLocationUnavailable` 跳过只写 debug/常规日志（`local_runtime._interrupt` 无事件），可观测性弱。
- `/metrics` 在计数器存储/DB 不可用时返回 503（不伪造 0），指标写入失败只告警；无恢复循环专用指标、无备份恢复/升级阶段指标。

## 8. 测试缺口（静态核对，未运行）

| 缺口 | 证据 | 说明 |
| --- | --- | --- |
| PG/Redis 集成默认跳过 | `apps/api/tests/conftest.py:38-43`；`test_web_metrics.py`、`test_worker_state_review.py:157-159`、`test_project_routes.py:350-352` 等 | 无 `WENYI_TEST_DATABASE_URL`/`WENYI_TEST_REDIS_URL` 时 Web 路由/工作流/保留/重建/升级迁移的真实用例大多不跑；本次未运行 |
| PG 锁测试用 fake psycopg | `test_storage_pg_session_lock.py`、`test_storage_pg_state_lock.py`、`test_project_deletion.py:31-45,59-63` | 只覆盖同实例重入/释放/savepoint；无跨实例重入、真实竞争、history 锁顺序、池耗尽 |
| 删除崩溃窗口 | `test_project_deletion.py`（部分 mock） | 无部分 `rmtree` 后崩溃/重启/列表/读取验证；无真实锁竞争 |
| 共享用量协调器 | `packages/core/tests/test_runtime_usage.py` | 覆盖并发 flush/故障注入，但无共享 client 两活 runtime（TD-03）与 PG 真实集成默认跳过 |
| Desktop 无限并发/关停/渲染卡住 | `apps/desktop/backend/tests/test_local_runtime.py` | 覆盖恢复/重复投递/有界导出队列/取消 drain/慢写者，但无全局限流/挂起原生渲染下的关停期限/强制退出后的状态 |
| 跨语言升级备份 | `test_desktop_upgrade_recovery.py` 自造快照；Rust 测试校验 Rust 快照 | 无“Rust 生成 → Python 恢复”fixture/端到端（TD-07） |
| 时间戳排序 | 无 | 未测试不同本地偏移/时区/DST 的 SQLite 历史排序（TD-16） |
| 失败导出产物清理 | 无 | 未断言渲染失败后私有目录/空目录被清理（TD-14） |
| Desktop tombstone 清理重启 | 无明确用例 | 见 R-13 |
| `run_steps`/并发编辑 vs autofix | 无明确跨写者用例 | 见 R-06/TD-10 |
| CI 门禁 | `.github/workflows/*` | E2E `retries:1`、pytest `--reruns 1`；Playwright 缓存 key 与 lock 版本不一致；无真实打包 WebView 自动冒烟（TD-32） |
| 强覆盖（应保留） | `test_local_runtime.py`（约 1,075 行）、`test_local_backend.py`、`test_desktop_upgrade_recovery.py`、`test_runtime_usage.py`、`test_locks_contract.py`、`test_ledger_durability.py`、`test_sqlite_storage.py`、`test_backend_boundaries.py` | 静态存在，未运行 |

## 9. Stage 2 TD 对照

| TD | 复核结论 | 本文对应 |
| --- | --- | --- |
| TD-02 | 仍开放：术语抽取异常被吞为 `[]` 仍写完成事件/检查点，批次恢复时 `_glossary_checkpoint_covers` 认为已覆盖 → 永久漏抽（`steps/agents/base.py:80-83`、`glossary_extractor.py:118`、`translation.py:549-583`；静态事实） | 与 1.3 检查点语义同源，建议纳入恢复测试 |
| TD-03 | 仍开放（逻辑推断） | R-05 / 1.3 |
| TD-04 | 仍开放 | R-01 / 1.10 |
| TD-07 | 仍开放 | 1.9 / 第 8 节 |
| TD-10 | 仍开放（条件性） | R-06 / 6.5 |
| TD-11 | 仍开放（潜在） | R-04 |
| TD-13 | 仍开放 | R-02 |
| TD-14 | 仍开放 | R-03 / 1.8 / 4 |
| TD-15/16 | 仍开放 | R-11 / R-12 |
| TD-17 | 仍开放：空 target `""` 在 BabelDOC 回填/导出回退源文与 `None`/`""` 契约冲突（`pdf_babeldoc._fillback_text`，同伴审计） | 导出语义，非崩溃；列此供交叉引用 |
| TD-18 | 仍开放 | 1.6 / 4 |
| TD-26 | 仍开放 | 1.4 / 6.4 |
| TD-32 | 仍开放 | 第 8 节 CI 行 |

## 10. 事实/推断/未知

- **事实（VERIFIED）**：`prepare` 的 manifest 最后提交与 `.initializing.json` 清除；`ChapterPublication` 的 before/after 摘要、重放与冲突拒绝；`WorkspaceStorage.publish/recover` 的 pending 日志、镜像校验、历史追加；`UsageCoordinator` 两阶段流程与三后端 `recover_usage` 事务性；review 存储文件集、`interrupted/failed/completed` 状态与 `find_resumable` 逻辑（TD-26）；autofix 索引状态与按位置校验；导出 5 条保留、bump 为 `deleting`、租约与清理函数；Web 删除无墓碑/Desktop 三步删除；启动配置重建的锁/备份/单事务；更新快照 MANIFEST/阶段常量/`_owned` 校验/`prune_backups` 限额；恢复循环周期/阈值/判定；`exporting.run` shield；`_HOME` 等代码级参数；测试文件与 skip 条件。
- **推断（INFERRED）**：各崩溃窗口的具体用户可见后果；R-03 在超时/取消交错下的最终 job 状态；R-05/R-06 的重复计费与覆盖可达性；R-13 的 tombstone 残留路径；Desktop 周期恢复窄竞态；`executescript` 初始化非原子但可自愈；高性能/长稳测试下的资源与延迟表现；PG `updated_at` 字符串比较在跨会话/时区设置下失效的可能。
- **未知（UNKNOWN）**：未运行任何测试/故障注入/基准；真实 PG 锁竞争、Redis/Arq 崩溃恢复、SQLite 忙等、`quick_check` 耗时未观测；未审计全部并发编辑路径是否取书锁（R-06 可达性）；Rust 快照写入器与 Python 恢复器的实际兼容性（仅静态对照）；生产备份/回收站/升级恢复的人工操作结果；诊断与监控在真实事故中的覆盖度。
