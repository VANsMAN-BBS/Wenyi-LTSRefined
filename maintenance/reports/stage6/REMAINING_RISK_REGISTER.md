# Stage 6 剩余风险登记（REMAINING_RISK_REGISTER）

> 状态：Stage 6 最终剩余风险登记（修复已落地项仍保留的边界/未测项；未实施项明确 DEFERRED/BLOCKED）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测/源码） / `INFERRED` / `UNKNOWN` / `CONFLICTING`；处置均为 `PROPOSED`

---

## 1. 已修复项仍保留的边界（不是未修复，而是明确契约/残余）

| 编号 | 剩余风险 | 状态/证据 | 影响 | 建议/后续 |
| --- | --- | --- | --- | --- |
| RR-01 | **直接调用 `Storage.save_chapter` 仍为最后写入者获胜** | `VERIFIED`（R-03 文档边界；guard 仅用于翻译/Autofix 等路径） | 绕过书锁/guard 的脚本或未来新调用方可能覆盖新章节 | 新业务写路径统一使用 `save_chapter_if_unchanged` 或书锁；评估存储层强制 revision/CAS（需 schema/API 兼容分析，`PROPOSED`） |
| RR-02 | **annotation/docx 样式对齐保存未加独立 CAS** | `VERIFIED`（在书锁内直接 `store.save_chapter(chapter)`；R-03 文档） | 正常 API/工作流写者被书锁互斥；若外部直接状态写者在样式对齐模型调用期间写入，仍可能被对齐保存覆盖（`UNKNOWN` 发生概率） | 若要完全防直接写者，需让对齐方法接收/维护章节基线并改用 guard；需处理“传入未保存内存章节”的既有调用方，留待后续 |
| RR-03 | **Precision 路径沿用自身重载+source/索引/候选检查，未改用统一 guard** | `VERIFIED` 源码/既有测试通过 | 现有语义保留；与统一 guard 的版本摘要机制并存 | 后续重构时统一两套检查并补跨后端回归 |
| RR-04 | **File `state_lock` 回滚不覆盖 `begin_initialization` 的 rmtree/重建、`source/` 缓存、独立 `glossary.db`** | `VERIFIED` 源码/测试；`RELIABILITY_STATE_CONTRACTS.md` §4 | 初始化失败/损坏恢复仍依赖既有流程；glossary SQLite 自身事务；source 缓存可重建 | 文档化（已做）；如未来需全目录事务，引入显式 journal/备份 |
| RR-05 | **File undo 日志在进程内存，硬杀/掉电不能回滚进行中的普通写** | `VERIFIED` 实现边界；掉电行为 `UNKNOWN` | 进程硬崩溃可能留下部分普通状态文件（旧行为）；与 SQLite 的持久回滚日志不同 | 保持“正常异常/中断回滚”契约；若需崩溃原子性，评估磁盘事务日志或切换到 SQLite（`PROPOSED`，非本阶段） |
| RR-06 | **`ChapterPublication` / 两阶段 usage / WorkspaceStorage 明确排除在 File 通用 `state_lock` 回滚之外** | `VERIFIED` 源码/既有恢复测试通过 | 这是有意的专用 journal 恢复语义；调用方不能假设外层失败会回滚这些写入 | 已记录在长期契约；新增专用协议必须自证恢复测试 |
| RR-07 | **未 flush 的硬崩溃调用可能丢失（usage）** | `VERIFIED` 设计边界；崩溃前未 flush 属未提交内存状态 | 进程在 Provider 调用后、flush 前崩溃时该调用不进账本（不重复计费但可能低估） | 保持按批/阶段 flush；若需逐调用持久化，评估 router 侧轻量 pending 日志/批量提交（`PROPOSED`） |
| RR-08 | **`source_snapshots` 随 tracker/进程数增长** | `VERIFIED` 测试/实现；长期上限 `UNKNOWN` | 长书多次恢复后账本/`usage_summary` 事件体积增大（每 source 一份累计快照） | 后续可改为紧凑 source 摘要/裁剪策略；需兼容分析与上限基准（`PROPOSED`） |
| RR-09 | **R-16 传输失败（无响应）仍未记录调用** | `VERIFIED` 源码（Provider 适配器在响应后 `record`）；影响 `UNKNOWN` | 失败请求次数/费用可能未进账本；`record(None)` 仅覆盖返回但无 usage 的调用 | 需 Provider 适配器在请求发出/失败处上报（会改变调用记账语义，需产品/计费口径批准） |
| RR-10 | **`{}` 术语响应按成功空结果兼容** | `VERIFIED` 实现/测试 | 若模型总是返回 `{}` 而不是 `{"terms":[]}`，会被当作成功空抽取并推进检查点（但无结构错误可检测） | 观察真实 Provider 行为；如需更严格可移除空对象兼容并更新既有示例/测试（`PROPOSED`） |
| RR-11 | **`GlossaryExtractionError` 的章节级抽取失败路径未单独列测试** | `VERIFIED` 同一 `extract_and_store` 路径；`INFERRED` 由 batch/续跑测试覆盖 | 章节级失败应阻止 `chapter_done` 并在续跑重试；尚无独立章节级故障用例 | 后续补一条 `_finish_chapter` 章节级 429 测试（成本低） |
| RR-12 | **导出取消是协作式，`edition.write` 内部不可强制打断** | `VERIFIED` 测试/源码 | 取消要等待当前同步渲染调用返回后才清理/结束；真实长时间渲染取消延迟 `UNKNOWN` | 真实渲染器/worker 接入取消 token 或可中断子进程；真实渲染集成测试 |
| RR-13 | **导出 publish 后取消的极小竞态** | `VERIFIED` 设计（publish 前检查；发布后取消不回滚已发布正式文件） | 已完整发布的导出可能已完成但调用方收到取消；不会发布不完整结果 | 如需严格“取消=绝不发布”可在 publish 内部再检查/以状态机原子标记；评估接口契约 |
| RR-14 | **Desktop 并发上限未做真实多项目资源压测/跨进程协调** | `VERIFIED` 确定性 asyncio 测试；真实资源峰值 `UNKNOWN` | 8 个 workflow 仍可能占用大量内存/进程/SQLite 连接；多 Desktop 实例由 workspace 锁防止同工作区并行但未测跨工作区资源 | 后续用隔离真实/合成项目做 N=1/2/4/8 压测与内存/连接/耗时基线；必要时引入每存储/全局配额（`PROPOSED`） |
| RR-15 | **测试环境默认 TEMP 不可写导致 SQLite 临时文件 `SQLITE_CANTOPEN`** | `VERIFIED` 本机环境；raw SQLite `temp_store=MEMORY`/可写 TEMP 规避；非产品改动 | 只影响本机测试/大事务；正常部署需可写 TEMP | CI/本机测试脚本固定 `TEMP/TMP` 到可写临时目录；运维确保 TEMP 可写 |
| RR-16 | **既有 Windows 环境测试失败**（`test_public_names_resolve` 大小写不敏感路径；`test_waves...` 未关闭 SDK Project 文件锁；4 个 symlink 权限用例） | `VERIFIED` HEAD 基线/环境复现；详见 `TEST_RESULTS.md` §4 | 全量 Core/后端/桌面测试不能在本机给出 100% 绿色；与 Stage 6 修复无关 | 单独修复测试/文档示例的资源释放或 Windows 兼容（例如关闭 Project、大小写无关断言、symlink 跳过/权限说明）；本阶段未改这些既有测试 |

---

## 2. Stage 4 未闭环风险（本阶段未实施/未验证）

| 风险/主题 | Stage 6 状态 | 说明 |
| --- | --- | --- |
| R-04 取消/暂停不中断在途 HTTP；Desktop 暂停杀子进程 | **DEFERRED / UNKNOWN** | 未改 Provider 传输取消/预算检查；R-05 仅导出协作式取消 |
| R-07 Review 恢复取旧轮 | **DEFERRED / UNKNOWN** | 未复现/未修 |
| R-08 PG/Redis 孤儿 job 恢复延迟/误判 | **BLOCKED / UNKNOWN** | 无隔离 PG/Redis；未改恢复循环 |
| R-09 PG session advisory 锁重入自阻塞 | **BLOCKED / UNKNOWN** | 无 PG 实例 |
| R-10 Web 删除先删文件后删行无墓碑 | **BLOCKED / UNKNOWN** | 无 PG/Redis；未改 Web 适配器 |
| R-12 空白 target 导出回退不一致 | **DEFERRED / UNKNOWN** | 未改导出语义 |
| R-13 Precision 多调用恢复/发布边界 | **DEFERRED / UNKNOWN** | 未改 Precision 恢复 |
| R-14 Desktop 子进程取消监控 | **DEFERRED / UNKNOWN** | 未改子进程监控 |
| R-15 探活不记账 | **DEFERRED / UNKNOWN** | 未改探活/计费口径 |
| R-17 File rename 无目录 fsync（掉电窗口） | **DEFERRED / UNKNOWN** | 未做 fsync 改造 |
| R-18 错误文本事件泄漏 | **PARTIAL**：新错误消息不含模型原文/凭据；未审计所有既有错误/事件路径 | 真实 Provider 原始错误文本未测（`UNKNOWN`） |
| R-19 前端 `chapterIssues` 失效缺口 | **DEFERRED / UNKNOWN** | 未改前端；无浏览器 E2E |
| R-20 可观测性不足（心跳/队列深度/健康/锁等待） | **DEFERRED / UNKNOWN** | 未新增指标/健康端点；Desktop 并发上限文档化 |
| Stage 4 P1 性能 PB-01~PB-05（quick_check/连接复用/N+1/Review 载荷/续翻前置/前端轮询） | **DEFERRED（Stage 7 性能专项）** | 按用户边界本阶段未优化；不得顺手删除 quick_check 或放宽损坏拒绝 |
| PG/Redis 存储契约/备份/故障注入 | **BLOCKED / UNKNOWN** | 无隔离服务（Docker daemon 停止，按约束未启动） |
| 真实 Provider/MinerU/BabelDOC/真实导出/真实浏览器 | **UNKNOWN** | 无付费调用/真实 key；Fake 不替代真实集成验证 |
| 构建产物（wheel/CLI/sidecar/Tauri/镜像） | **BLOCKED / UNKNOWN** | 缺工具链；本阶段未构建 |

---

## 3. 下一阶段（Stage 7）建议优先验证

1. 在真实可写 TEMP/CI 环境重跑本阶段 Stage 5/6 与全量 Core/后端/桌面，处理或记录 2+4 个既有 Windows 测试环境问题。
2. 补章节级 R-01 故障测试、导出真实渲染/worker 清理测试、Desktop N=1/2/4/8 资源压测。
3. 若获授权：实现 Stage 4 B1/B2 性能止血（同请求连接复用/去除重复打开/完整性检查策略 ADR），并复测 Stage 5 性能基线；注意不得直接删除 `quick_check`。
4. 解除 PG/Redis 阻塞后补 Web 存储契约/锁/重入/`pg_dump`+`DATA_DIR` 恢复、Redis 丢失恢复、R-08/R-09/R-10/R-13。
5. 评估 `source_snapshots` 体积优化、失败 Provider 调用记账口径、直接存储写者的 revision/CAS 统一方案（均需兼容性/迁移方案与用户批准）。
