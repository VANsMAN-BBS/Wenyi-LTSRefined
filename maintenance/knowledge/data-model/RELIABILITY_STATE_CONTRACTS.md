# 可靠性状态与写入契约（RELIABILITY_STATE_CONTRACTS）

> 状态：Stage 6 长期设计说明（记录已实施的可靠性语义；业务实现见对应源码；未改动公开 API 形状/提示词/缓存指纹）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（本次测试/源码事实） / `INFERRED`（静态推断） / `UNKNOWN`（未验证） / `CONFLICTING`（矛盾）；未实施/未验证的扩展为 `PROPOSED`

本文件把 Stage 6 修复后**业务层可以依赖的语义**集中在一处，避免后续重构重新引入已修复的问题。详细修复前后证据见 `maintenance/reports/stage6/`。

---

## 1. 术语抽取与检查点

- **严格抽取**：`GlossaryExtractor.extract` 直接调用 `client.complete(... operation="glossary.extract", json_mode=True)`，用 `parse_json_result` 区分严格 JSON、边界修复与结构修复：
  - Provider/传输失败保留原异常（`ProviderRequestError` / `EmptyResponseError` / `TruncatedResponseError`）；
  - JSON 不可解析抛 `JsonParseError`；
  - 结构修复（`repair_kind == "structural"`，无法确认）抛 `GlossaryExtractionError(code="glossary_extraction_unconfirmed")`；
  - 缺少 `terms`、`terms` 非数组或包含非对象项抛 `GlossaryExtractionError(code="glossary_extraction_invalid_response")`；
  - 合法空结果（`[]`、`{"terms": []}`、兼容的空对象 `{}`）是**成功**，返回空列表并允许写检查点。
- **持久化顺序**：`TranslationService.extract_batch_glossary` 先调用 `extract_and_store`（抽取→逐条 `upsert_term`），全部成功后才 `store.log_event("batch_glossary_extracted", ...)`。任何失败都不写事件/不推进 `completed_batch_glossary_keys`。
- **重试安全**：术语写入失败时没有检查点；检查点事件失败时术语已写入，重试通过 `upsert_term` 幂等返回 `unchanged`，不会重复/破坏术语，再写检查点。
- **公共 SDK 边界**：`steps.terms.TermExtractor.extract` 作为可选 SDK 积木仍把不可用模型回复（抽取/解析/Provider 分类错误）降级为 `[]`；传输级 `ConnectionError` 仍传播。工作流路径使用 `GlossaryExtractor.extract_and_store`，不受该 SDK 兼容回退影响。

---

## 2. 用量账本身份、水位线与未知 usage

- **调用身份**：每个 `UsageTracker` 实例有唯一 `identity`（`UsageTracker.identity`，UUID）；一次 Provider 调用在账本中的身份是 `(source identity, 该 source 的累计调用位置)`。`UsageTracker` 线程安全地累计调用与 token，并保持原 `totals/by_tier/by_stage/by_provider/by_model/labels` 查询结构。
- **水位线**：账本新增可选顶层字段 `source_snapshots: {source_id: 该 source 的累计快照}`。`UsageCoordinator.flush` 以账本中该 source 的快照作为基线（没有时用本 coordinator 初始化时的 source 快照作为基线，保持“初始化前旧调用不计入”的兼容语义），计算 `usage_delta(current, baseline)`，把当前快照连同增量写入 journal（`usage-pending.json`）再发布。增量/事件里的 `increment` 不携带快照；累计账本携带最新快照。
- **幂等性**：同一 source 的调用位置若已被持久化快照覆盖，则增量 calls=0，不重复写账本；共享同一 tracker 的多个 `UsageCoordinator`、重复 flush、并发 flush、崩溃后 `recover_usage` 重放、确认丢失后的重试都受同一水位线保护。不同 tracker（不同 `identity`）各自增量相加，互不吞并。
- **两阶段日志**：先 `prepare_usage_commit` 写 `usage-pending.json`，退出状态事务后再 `recover_usage` 发布 `usage.json` 和可选 `reviews/<rid>/usage.json` 并记 `usage_summary` 事件。SQLite 中 journal 与发布在同一数据库连接的事务语义内；File 后端的两阶段 journal 文件明确排除在通用 `state_lock` 回滚之外（保留崩溃可恢复性）。
- **缺失/部分 usage（R-16）**：
  - `UsageSample` 末尾新增默认字段 `partial: bool = False`；
  - `make_usage_sample` 在没有任何有效核心计数（`prompt_tokens`/`completion_tokens`/`total_tokens` 均缺失或非非负整数）时返回 `None`；部分字段有效时只累计已知字段并标记 `partial=True`；不猜测缺失 token；
  - `UsageTracker.record(..., None, ...)` 仍计入 `calls` 与 `usage_unknown_calls`，不增加任何 token；`UsageSample(partial=True)` 计入 `calls` 与 `usage_partial_calls`；
  - 账本 `totals` 与各分组新增 `usage_unknown_calls`、`usage_partial_calls`。`calls` = 实际已记录的 Provider 调用次数（含未知 usage）；`total_tokens`/`prompt_tokens`/`completion_tokens` = 已知 token；未知/部分调用数量由新字段表达；**没有成本估算/虚构 token**。旧 v3 账本缺少这些字段时按 0 读取，旧 v2 账本仍按原逻辑升级；`schema_version` 保持 3（附加字段兼容）。
- **未覆盖边界**：Provider 在返回响应前抛错的调用目前仍不调用 `record`，不进入 `calls`（`UNKNOWN`，需 Provider 适配器/账本协议变更才能记录失败请求；本阶段未改）。

---

## 3. 章节写入与并发

- **书级锁覆盖完整逻辑事务**：`Orchestrator.run_steps` 对 `translate + review/assemble` 等组合只获取一次 `store.lock()`，在其中调用 `_run_locked` 与 `_finish_steps_locked`；`prepare` 在进入该锁之前完成。外部 API 写操作经 `project_write` 使用非阻塞 `storage.lock(blocking=False)`，冲突返回 409 `project_busy`。
- **乐观章节写保护**：`wenyi_core.storage.optimistic.save_chapter_if_unchanged(store, chapter, expected_digest, status=None)` 在 `state_lock` 内比较 `load_chapter(index)` 的规范化摘要与 `expected_digest`，不匹配抛 `ChapterWriteConflict(code="chapter_write_conflict")`，不写入；匹配则调用存储保存并返回新摘要。`chapter_digest` 是 `Chapter.model_dump(mode="json")` 的排序 JSON SHA-256。
- **应用点**：标准翻译批次提交（`TranslationService._save_batch`）、章节完成状态提交（`_finish_chapter`）、精度翻译保存后刷新基线、Autofix 章节保存（`AutofixPublisher.apply`）。批间 annotation/docx 样式对齐继续在书锁内直接保存同一 `chapter` 对象，随后刷新基线。若 `store.save_chapter` 已提交但在返回前报错（如故障注入的“提交后确认丢失”），guard 会保留已提交镜像并在退出状态事务后重新抛出错误，不把已提交结果回滚。
- **边界**：直接调用存储的 `save_chapter` 仍是最后写入者获胜；业务并发必须走书级锁或 `save_chapter_if_unchanged`。手工编辑 API 目前由 `project_write` 书锁互斥，未增加独立版本号字段（无 schema 变化）。

---

## 4. Storage `state_lock` 事务语义（File/SQLite）

| 范围 | SQLite | File（RunStore/FileStorage） |
| --- | --- | --- |
| 嵌套 `state_lock` 成功 | 外层事务 + 嵌套 `SAVEPOINT state_N` 释放 | 嵌套事务帧合并到外层，无回滚 |
| 内层失败 | `ROLLBACK TO`/`RELEASE` 内层 savepoint；外层继续 | 仅恢复内层帧记录的原文件字节/删除新建文件；外层继续 |
| 外层失败 | 整事务 rollback | 逆序恢复所有被记录文件的原字节/删除新建文件 |
| 覆盖的普通状态 | 同一连接上的 `artifacts`/`artifact_records`/`chapter_statistics`/`segment_revisions` 等 | `save_manifest`/`save_chapter`/`set_chapter_status`/`save_analysis`/`save_usage` 等 `_write_json` 写入、`write_artifact`/`delete_artifact`/`append_artifact_record`、`log_event`、`save_chapter` 的章节 JSON |
| 明确排除（各有自己的恢复协议） | —（数据库事务天然一起回滚） | `save_chapter_with_status` 的 `ChapterPublication` 重做日志（失败保留 journal 供下次恢复）；`prepare_usage_commit`/`recover_usage` 两阶段用量 journal；`WorkspaceStorage` 的 workspace redo journal（`transactional_state=False`） |
| 不在事务内 | — | `source/` 外部解析缓存、`glossary.db`（独立 SQLite 自身事务）、目录创建/`begin_initialization` 的 rmtree 重置 |

`RunStore.transactional_state` 默认 `True`；`WorkspaceStorage` 覆盖为 `False`，使其 `publish/recover` 的待恢复镜像不会被外层失败回滚。业务层不得假设 File 的 `state_lock` 能回滚上述排除项；需要原子性的新状态写入应使用 `_write_json_tx`/`RunStore` 现有受管方法，或先引入新的显式 journal 协议。

---

## 5. 导出与任务生命周期

- **导出私有目录**：`render_export` 的 `<exports_dir>/<export_id>/` 在 `publish_export` 成功前是私有目录；渲染/校验/取消失败时删除该目录（异常路径 `shutil.rmtree(out_dir)`）。`execute` 在失败/取消时用 `private_dir`（生产绑定为 `<project>/exports/<id>`）或输出路径父目录清理，但仅当目录名等于 `str(export_id)` 且父目录名为 `exports` 时执行；绝不触碰其他正式导出文件/目录。
- **取消传播**：`run(request, deps)` 为每次执行创建 `threading.Event`；取消时设置事件、等待线程执行单元退出后再抛出 `CancelledError`。`execute` 在 claim 前、render 前/后、publish 前调用 `raise_if_cancelled()`；`render_export` 在创建目录前、快照后、assemble lock 内、写入后检查同一 contextvar 取消事件。取消或失败均调用 `exports.fail_export`（取消错误文本 `"Export cancelled"`），不调用 `publish_export`；已发布结果不被当作取消清理对象。`ExportCancelled.code = "export_cancelled"`。
- **Desktop 并发上限**：`LocalRuntime.max_workflows` 默认 8、允许 1–32，可由 `WENYI_DESKTOP_MAX_WORKFLOWS` 或构造参数配置；`_run_job` 用 `asyncio.Semaphore` 限制活动 workflow，等待中的任务在准入关闭后不进入任务适配器并调用 `_interrupt` 收尾。导出保留独立 `export_queue`（maxsize=128、2 个消费者）；同一项目仍由书锁/项目状态互斥。上限约束的是同时运行的 writer 线程/进程及其 SQLite 连接数，不承诺吞吐或 Provider 配额。

---

## 6. 错误分类（跨层投影）

| 情况 | 异常/代码 | 传播行为 |
| --- | --- | --- |
| Provider 请求失败 | `ProviderRequestError`（`code="llm_provider_request"`） | R-01 术语抽取/工作流不再吞为 `[]`；公共 SDK `TermExtractor.extract` 保留可选降级 |
| JSON 无法解析/结构修复不可确认/结构非法 | `JsonParseError` / `GlossaryExtractionError`（`glossary_extraction_unconfirmed`/`glossary_extraction_invalid_response`） | 向上传播；不写完成检查点 |
| 章节版本冲突 | `ChapterWriteConflict`（`chapter_write_conflict`） | 旧任务拒绝覆盖；新版本保持；runner/任务记录保留 code |
| 导出取消 | `ExportCancelled`（`export_cancelled`） | 导出记录 error=`Export cancelled`，不发布 |
| 持久化 I/O 失败 | `OSError`/SQLite 错误 | 原异常向上传播，不伪装成功；runner 归为 `pipeline_failed`（未新增通用持久化 code，保持现有契约） |
