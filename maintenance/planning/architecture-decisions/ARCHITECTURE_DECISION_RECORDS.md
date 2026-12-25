# Stage 4 架构决策记录（ARCHITECTURE_DECISION_RECORDS）

> 状态：Stage 4（架构规划；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有架构决策/路线均为 `PROPOSED`（未获批准）

本文件记录 Stage 4 的 14 项架构决策建议（`ADR-S4-01`…`ADR-S4-14`）。**没有任何一项是 `APPROVED`**：状态只有 `PROPOSED`（推荐方案，待用户批准后实施）与 `CONDITIONAL_PROPOSED`（推荐方案附带前置条件/产品决定，条件满足前不得进入实施）。尤其地，本文件**不表示用户已批准**保留或删除 PDF、BabelDOC、SDK、Web、非 EPUB 格式、整书重写、任何数据库引擎更换或术语共享语义；这些都是待用户确认的事项。本阶段未修改任何代码/配置/依赖/测试/DB，也未运行测试/构建/服务/真实模型调用。

**ADR 模板**：每条包含 编号 / 主题 / 当前状态 / 背景与证据 / 备选方案 / 支持与反对证据 / 推荐方案 / 影响范围 / 风险与回退 / 尚待确认问题 / 关联（Stage 3 ADR 候选、TD、Stage 4 文档）。证据引用相对仓库根的源码路径与符号（行号近似）；无法静态确认的写 `INFERRED`/`UNKNOWN`，不同实现/文档矛盾写 `CONFLICTING`。批准后的实现必须遵守 `AGENTS.md` 与 [TARGET_ARCHITECTURE.md](../../knowledge/architecture/TARGET_ARCHITECTURE.md) 的边界与不变量。

---

## 1. ADR 索引

| ADR | 主题 | 当前状态 | 推荐方案摘要（未批准） | 用户决策点 |
| --- | --- | --- | --- | --- |
| ADR-S4-01 | 保留/重写翻译核心 | `PROPOSED` | Route B：保留公开模型/格式/Prompt 契约，对有界编排/协调/事务/账本做替换与重构；整书重写只作为受门禁触发的独立程序 | 是否接受 Route B 及其成本/收益边界 |
| ADR-S4-02 | 重写任务调度 | `PROPOSED` | 在现有宿主（File/SQLite/PG/Desktop）内分阶段替换编排生命周期与所有权；统一 Job 状态/lease/幂等/取消；复用 agents/storage 与宿主队列 | 是否批准统一租约与恢复模型；Web/Desktop 范围 |
| ADR-S4-03 | 重新设计数据库访问层 | `PROPOSED` | 宽 `Storage` 拆为能力端口 + 仓储/工作单元 + 路径属性退场 + `ReviewRunStore` 端口化 + 三后端共享契约测试 | 端口划分与迁移节奏；是否接受临时双轨 |
| ADR-S4-04 | 调整数据库类型/存储架构 | `PROPOSED` | **现在不更换数据库引擎**：SQLite 本地/Desktop、PG Web、Redis/Arq 仅 Web 可选；保留 File 作为 CLI 轻量后端。CLI 是否迁 SQLite 留作后续用户决定 | 是否确认“不换引擎”；是否/何时统一本地存储 |
| ADR-S4-05 | 保留 PDF | `CONDITIONAL_PROPOSED` | 以可选隔离组件保留 PDF/MinerU（不进 EPUB 最小核心）；**不删除**，去留由用户决定 | PDF 是否保留、默认启用还是 extras |
| ADR-S4-06 | 保留 BabelDOC | `CONDITIONAL_PROPOSED` | 保留为可选外部 AGPL HTTP bridge；显式启用、进程隔离、清单签名/固定版本加固；不将 AGPL 引入主仓 | 是否保留 BabelDOC 及插件供应链策略 |
| ADR-S4-07 | 裁剪 SDK/第三方开发接口 | `CONDITIONAL_PROPOSED` | 冻结并保留公开 façade（不拆包/不移模块路径、停止扩大第三方承诺）；是否收缩/移除 `Engine`/`Project`/`function` provider/`BookCustomization`/SDK 文档须先解耦内部依赖并由用户按 PD-03 批准 | SDK 是否作为长期稳定契约；保留/收缩到什么程度 |
| ADR-S4-08 | 隔离非 EPUB 功能 | `CONDITIONAL_PROPOSED` | EPUB 为一等核心，DOCX/HTML/FB2/TXT/MD 作为可选隔离格式适配器；不先删除；DOCX 保真/空 target 语义待 D-05/D-06 | 非 EPUB 保留范围与默认装配 |
| ADR-S4-09 | 术语库独立化：A/B/C | `PROPOSED` | 方案 B：模块化独立术语域（自有数据模型/存储/稳定接口） | 是否采纳 B 及共享术语产品语义 |
| ADR-S4-10 | 术语库—项目关联模型 | `PROPOSED` | M:N 显式绑定 + 确定性合并视图 + 可选项目覆盖层；迁移期保持现有提示顺序/字节 | 绑定/覆盖/冲突优先级/删除语义 |
| ADR-S4-11 | Provider 适配器重构 | `PROPOSED` | 保留公开 Provider 接口与路由/模型指纹；加固生命周期/预算/usage/错误本体与适配器隔离 | 支持哪些 provider；推理 token/预算口径 |
| ADR-S4-12 | 前后端通信协议 | `PROPOSED` | 契约硬化而非更换传输：版本化 schema/错误码、Desktop 控制面 schema-only 生成、运行时校验、单一事件→失效/query-key 注册表 | Web 去留与 D-04；Desktop 控制面暴露方式 |
| ADR-S4-13 | 统一任务生命周期/状态机 | `PROPOSED` | 共享纯状态机 + lease/epoch/fencing + 幂等键 + 协作取消 + 宿主适配；旧状态字段作兼容投影 | 新状态词表、取消/暂停/中断语义、超时与配额 |
| ADR-S4-14 | 建立性能基准与持续回归 | `PROPOSED` | 固定合成夹具 + FakeClient/Fake 服务 + 先采基线后优化 + 分层回归门禁（先观测后阻断） | 阈值、容差、CI 资源与硬件基线 |

**状态规则**：`PROPOSED`/`CONDITIONAL_PROPOSED` 在用户明确批准前不得被代码、PR 或后续文档表述为“已决定”；只有用户批准后才能在后续任务中改为 `ACCEPTED`（或经治理流程记录为 `REJECTED`/`SUPERSEDED`）。本文件中的推荐不等于批准。

**编号对齐说明（最终一致）**：Stage 4 兄弟文档在并行起草时曾使用临时编号草案，本阶段最终一致性检查已统一修正，全部文档以下列固定编号为准：01 翻译核心、02 任务调度、03 数据库访问层、04 数据库类型/存储架构、05 PDF、06 BabelDOC、07 SDK、08 非 EPUB、09 术语独立化、10 术语—项目关联、11 Provider、12 前后端协议、13 任务生命周期/状态机、14 性能基准。跨文档主题对应：调度/编排 ↔ ADR-S4-02/13；用量账本 ↔ ADR-S4-01/13；Provider ↔ ADR-S4-11；缓存身份/迁移兼容 ↔ ADR-S4-01/03/04/14；术语 ↔ ADR-S4-09/10。

---

## 2. Stage 3 ADR 候选（ADR-001…ADR-008）映射

Stage 3 在 `../decisions/DECISIONS_AND_OPEN_QUESTIONS.md` §2 列出 8 个实施前应落为 ADR 的候选；本表把它们映射到 Stage 4 ADR、D 决策与 TD，**映射不表示这些候选已批准**。

| Stage 3 候选 | 主题 | 映射到 Stage 4 | 说明与仍未决的 D 项 |
| --- | --- | --- | --- |
| ADR-001 | 个人版独立治理：`maintenance/` 唯一维护根、本地/远端解耦 | 不进入 ADR-S4-01…14；由治理流程与风险计划“外部/不可逆排除项”承载 | 关联 D-01/D-02/D-11/D-12；GitHub Leave fork network 不可逆，必须单独授权；本阶段不涉及 remote/GitHub 写操作 |
| ADR-002 | Web 鉴权/任务签名 fail-closed 与部署安全基线 | ADR-S4-13（生命周期/签名密钥边界）、ADR-S4-12（协议/部署契约）；实施归 B1/B3 条件子项 | 依赖 D-04；若用户暂不启用 Web 或选择仅本机/可信内网，须显式记录接受的风险（TD-01 在暴露时升级 P0） |
| ADR-003 | 用量账本一致性模型（共享 client/持久基线/版本） | ADR-S4-01、ADR-S4-02、ADR-S4-11、ADR-S4-13；B1 首选任务 | TD-03；需先补失败用例确认 Q-01；账本只可修“只计一次/不丢账”，不得破坏 schema v3 兼容 |
| ADR-004 | 空 target 与导出回退语义 | ADR-S4-08（格式语义）、ADR-S4-01（保留 `Segment` 公开语义）；D-05 仍待用户确认 | TD-17；`target is None` vs `""` 是 Core 不变量，writer 回退差异是产品决策，不由 ADR-S4 自动批准 |
| ADR-005 | DOCX 保真范围与实现路径 | ADR-S4-08（非 EPUB 隔离）、ADR-S4-05/06 同级决策模式；D-06 仍待用户确认 | TD-08；若仅文档化限制则不做 L 型位置感知改写；若立项则独立批次/评估 |
| ADR-006 | 插件/更新信任模型与签名密钥归属 | ADR-S4-06（BabelDOC 插件供应链）、ADR-S4-12（Desktop 控制面错误码）；更新源默认值属 D-03/TD-06 治理 | TD-05、D-03/D-09；不得复用上游凭据或自建密钥入仓；清单签名需要发布侧配合 |
| ADR-007 | Storage 能力端口与路径属性退场 | ADR-S4-03（访问层）、ADR-S4-04（存储类型/引擎边界） | TD-12、TD-11、TD-23；先契约测试后拆端口；不更换引擎 |
| ADR-008 | 缓存身份版本化与模型 JSON 策略 | ADR-S4-01、ADR-S4-11（Provider 层 JSON 策略/身份）、ADR-S4-14（回归夹具与提示字节 golden） | TD-24、TD-25；任何哈希配方变化需版本升级/兼容读与成本评估 |

---

## 3. TD 链接总览（每项 ADR 的债务来源）

| ADR | 主要 TD | 次要 TD / 研究问题 |
| --- | --- | --- |
| ADR-S4-01 | TD-03、TD-10、TD-22、TD-25、TD-26 | TD-12、TD-24；Q-01、Q-05、Q-17 |
| ADR-S4-02 | TD-03、TD-10、TD-13、TD-14、TD-26 | TD-04、TD-11、TD-36；Q-01、Q-05、Q-17 |
| ADR-S4-03 | TD-11、TD-12、TD-15、TD-19、TD-23 | TD-04、TD-16、TD-36；Q-04、Q-07、Q-08、Q-09 |
| ADR-S4-04 | TD-11、TD-12、TD-15、TD-23、TD-36 | TD-04、TD-26；Q-04、Q-07、Q-08 |
| ADR-S4-05 | TD-16、TD-17、TD-18、TD-20 | TD-09；Q-06、Q-09、Q-10 |
| ADR-S4-06 | TD-05、TD-16 | TD-14、TD-17、TD-29；Q-09、Q-18 |
| ADR-S4-07 | TD-20、TD-34、TD-35 | TD-09、TD-22（公共名称/扩展面测试） |
| ADR-S4-08 | TD-08、TD-17、TD-21 | TD-20、TD-33、TD-34；Q-06、Q-11 |
| ADR-S4-09 | TD-02、TD-25 | TD-12、TD-30；Q-02、Q-17 |
| ADR-S4-10 | TD-02、TD-25 | TD-12；Q-02 |
| ADR-S4-11 | TD-03、TD-24、TD-28 | TD-25、TD-01；Q-15、Q-16 |
| ADR-S4-12 | TD-29、TD-31、TD-36 | TD-01、TD-28、TD-32、TD-34；Q-13、Q-14 |
| ADR-S4-13 | TD-03、TD-04、TD-10、TD-11、TD-13、TD-14、TD-26 | TD-36；Q-01、Q-03、Q-04、Q-05、Q-14 |
| ADR-S4-14 | TD-09、TD-18、TD-19、TD-32 | TD-13、TD-14、TD-15；Q-08、Q-10、Q-11、Q-14 |

---

## 4. 决策记录

### ADR-S4-01 保留/重写翻译核心

- **编号**：ADR-S4-01
- **主题**：保留公开语义的“有界重构”与“整书重写”之间选择
- **当前状态**：`PROPOSED`（推荐 Route B；整书重写仅作为 `CONDITIONAL` 独立程序，未获批准）
- **背景与证据**：
  - Stage 3 的可靠性与耦合审计指出现有翻译核心的缺陷集中在编排/协调/事务/账本，而非公开模型或格式算法：`run_steps` 在 translate 与 review/assemble 之间释放并重取书锁（`packages/core/wenyi_core/pipeline/orchestrator.py:232-348`；`VERIFIED` 代码事实；影响 `INFERRED`，TD-10/Q-05）；`UsageCoordinator` 基于内存 checkpoint 的增量在共享 client 双协调器下可能双计（`pipeline/run/runtime_usage.py:31-74`；`INFERRED`，TD-03/Q-01）；`TranslationService` 同时承担批计划、标准/精度调度、保存、对齐、术语抽取、标题与上下文（`pipeline/translate/translation.py:104-157,243-316,432-583`；`VERIFIED` 结构，约 644–690 行，TD-22）。
  - 同时，公开契约高度受测试与下游约束：`AGENTS.md` 要求重构前后请求逐字节一致；`pipeline/` 像外部调用者一样通过公开 `wenyi_core` 名称使用 steps（`packages/core/wenyi_core/__init__.py`；`packages/core/tests/test_architecture_boundaries.py`）；格式/编辑/审阅/工作区共享 `Segment`/`Chapter`/`Document`、锚点、`target is None` vs `""`、artifact key、源哈希校验等不变量（Stage 3 `DATA_MODEL.md`、`STATE_MACHINE.md`、`QUALITY_CONTROL.md`；`VERIFIED` 静态）。
  - 整书重写会同时威胁 Prompt/缓存身份、批量/续跑/计费语义、Review/Autofix 恢复、格式回填字节与约 3,049 个静态 Python 测试（静态计数，非通过数）与真实模型质量；现有证据未证明“必须重写才能可靠”。
  - 可靠性审计（[TRANSLATION_CORE_RELIABILITY_AUDIT.md](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)、[REQUEST_RESPONSE_LIFECYCLE_AUDIT.md](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)）与调度/Provider 重设计文档（[TASK_SCHEDULING_REDESIGN.md](../refactoring/TASK_SCHEDULING_REDESIGN.md)、[PROVIDER_LAYER_REDESIGN.md](../refactoring/PROVIDER_LAYER_REDESIGN.md)）按一致性基线建议：保留公开模型/格式/Prompt，同时有界替换或重构 orchestration/coordination/transaction/usage ledger。
- **备选方案**：
  - A：仅修缺陷、不做结构调整（最小补丁）。
  - B：Route B“有界重构/有界替换”：保留公开模型、格式、Prompt 字节与公开步骤语义；按端口/职责替换编排、协调、锁与账本实现，逐项可回退。
  - C：整书新核心重写（新翻译核心替换 `pipeline/translate`、审查/修复编排与调用链）；仅在门禁触发时作为独立程序评估。
- **支持与反对证据**：
  - 支持 B：缺陷根因集中于协调/事务/锁/账本，可在保留语义的前提下用更小风险替换；有大量现有边界/格式/审阅测试与 FakeClient 作为回归网（`VERIFIED` 测试存在，未运行）；符合“简单、可维护、渐进”的方向。
  - 反对 B/支持 C 的理由：若核心内部状态 `_ChapterRun`/`TranslationService`/Review 轮次等共享变量与跨阶段恢复纠缠过深，局部替换会反复遇到同一问题；但当前没有基准/故障复现证明“局部不可行”，故 C 只能作为门禁后的条件程序，不能先验采用。
  - 反对 A：TD-03/10/26 等可靠性/一致性问题与恢复契约不会因局部补丁消失；后续每加一项功能都继续付耦合成本。
- **推荐方案**：采用 B。先 B0 建安全网，B1 修已知可靠性缺陷（TD-02/03/10/28 等），B2–B4 收敛存储/调度/术语边界；把 C 放进 [TRANSLATION_REWRITE_FEASIBILITY.md](../refactoring/TRANSLATION_REWRITE_FEASIBILITY.md) 的 Gated Program：仅在“Route B 验收门禁失败/仍存在无法通过端口隔离解决的正确性或基准问题/用户明确要求”时按独立预算与批准立项。
- **影响范围**：`packages/core/wenyi_core/pipeline/*`、`storage/*`、`review/*`、`editing/*`、`steps/*`（仅接口稳定前提下）、`llm/usage` 协调；不改变 `__init__` 公开名称、格式输出语义、Prompt 字节或模型可见请求（除获批的显式变更）。
- **风险与回退**：有界重构也可能累积“新旧双轨”长期残留；每个子项以开关/兼容读/旧实现回退；逐批验收（提示字节 golden、故障注入、双后端契约、基准不退化）；重写程序自身若启动，必须先完成契约冻结、并行运行/影子对照与回滚演练，详见 `TRANSLATION_REWRITE_FEASIBILITY.md`。
- **尚待确认问题**：用户是否接受 Route B 及其较长但可回退的节奏；是否允许在个别子项上触发重写可行性评估；可接受的缓存失效/升级窗口与成本；是否支持共享 client 多 runtime（影响账本协议选择）。
- **关联**：Stage 3 候选 ADR-003/ADR-004/ADR-008；TD-03、TD-10、TD-22、TD-24、TD-25、TD-26；B1/B2/B3/B4/B7；[TARGET_ARCHITECTURE.md](../../knowledge/architecture/TARGET_ARCHITECTURE.md) §6（INV-05/06/07/08）。

### ADR-S4-02 重写任务调度

- **编号**：ADR-S4-02
- **主题**：任务编排/生命周期/所有权是否重写，以及如何重写
- **当前状态**：`PROPOSED`（推荐：在现有宿主内分阶段替换 orchestration 生命周期/所有权，统一 Job 状态/lease/幂等/取消；不新增调度框架）
- **背景与证据**：
  - Web 调度：`apps/api/wenyi_api/workers/__init__.py` 中 workflow worker `max_jobs=1`/`job_timeout=86400s`、export worker `max_jobs=2`/`job_timeout=3600s`；恢复循环每 30s 查询 `updated_at < now()-2min` 的 queued/running（`packages/backend/wenyi_backend/workers/recovery.py`）；任务签名依赖 `api_token`，空 token 时密钥为空（`workers/signing.py`；TD-01）；没有独立心跳/lease 表（Stage 3 `TASK_SCHEDULING.md` §4，`VERIFIED` 常量/流程）。
  - Desktop 调度：`apps/desktop/backend/wenyi_desktop/local_runtime.py:210,234-235,242-263` 导出队列 `maxsize=128` + 2 个消费者，但每个 workflow 直接 `asyncio.create_task`，无全局并发上限（TD-13）；启动/周期恢复（>120s）以“能否取到 OS 锁”判定活写者（`local_runtime.py:465-536`；`VERIFIED` 机制，资源后果 `INFERRED`）。
  - 现有 Web/Desktop 都复用 `packages/backend/wenyi_backend/execution/runner.py`、`exporting.py`、`process.py` 与 `ports/exports.py:export_transition` 等，但 job/export 状态机与恢复分支在两侧各自实现，存在语义漂移（PG `admit_export` 对 queued 相同导出查重复用，Desktop 每次新建：`apps/api/wenyi_api/adapters.py:220-248` vs `local_runtime.py`/`local_backend.py:978-995`；Stage 3 `TASK_SCHEDULING.md` §9/§10，`VERIFIED` 代码差异）。
  - 协作取消与恢复缺陷：导出取消被 `asyncio.shield` 延迟到渲染发布后（`execution/exporting.py:122-131`；TD-14）；`run_steps` 阶段锁间隙（TD-10）；Review 恢复可能选中更旧的失败记录（TD-26）；`LocalRuntime` 无界并发与关停无期限（TD-13）。
  - 执行/存储可复用：`Orchestrator`、`PipelineRuntime`、agents/steps、`Storage`、Desktop SQLite、PG schema、Arq/`LocalRuntime` 均已存在且被测试；重写只应替换生命周期/所有权层。
- **备选方案**：
  - A：保留 Web/Desktop 两套调度逻辑，各自打补丁（加锁/超时/上限）。
  - B：在现有宿主内做分阶段替换：定义共享纯状态机 + lease/epoch/幂等/取消契约；在 PG/SQLite（以及可选 File/本地）JobStore 上实现；Web Arq 与 Desktop LocalRuntime 作为宿主执行适配器；复用现有 runner/agents/storage。
  - C：引入外部工作流引擎/新队列框架（Temporal/新 broker/自研通用调度器）统一替代 Arq 与 LocalRuntime。
- **支持与反对证据**：
  - 支持 B：问题集中在生命周期/归属/恢复语义而非缺少分布式引擎；现有锁（PG advisory/OS 文件/SQLite 事务）与 `runner.execute` 回执、`export_transition`、`finish_catalog_job` 可作为迁移基础；不增加新依赖，符合个人维护/简单原则；可先在 SQLite + PG 两适配器落地，风险可控。
  - 反对 B/支持 C 的理由：若未来需要多机分布式、跨主机任务迁移或复杂 DAG，则需要更强引擎；但个人版当前规模没有证据证明需要，引入 Temporal 等会带来运维/依赖/迁移成本，且仍要处理原有的存储/锁正确性。
  - 反对 A：两套恢复/去重/取消逻辑继续漂移；无 lease 无法可靠判定崩溃/卡死/重复执行；边界补丁难以证明不破坏幂等/续跑。
- **推荐方案**：采用 B，与 [TASK_SCHEDULING_REDESIGN.md](../refactoring/TASK_SCHEDULING_REDESIGN.md) §3–§5 对齐：定义共享 `JobStore/JobRunner/LeaseRecoverer` 契约与 `JobRecord`（`owner_id`、`lease_epoch`、`lease_expires_at`、`heartbeat_at`、`cancel_requested_at`、`pause_requested_at`、`idempotency_key`、`attempt_count`、`forced_stop` 等只增字段）；状态词表（草案）`queued→leased→running→pausing/paused、cancelling/cancelled、completed/failed`；`heartbeat` 每约 5–10s 续期（建议值，需基准/测试确定），`claim(epoch)`/完成/失败均带期望状态与 epoch 条件更新，旧 epoch 写入一律拒绝；只恢复租约已过期任务（有回执按回执，无回执→`paused` 可恢复或 `failed`，导出→清理私有目录）；取消/暂停写持久意图，执行器在安全检查点响应，supervisor 等待 `grace_seconds` 后强制终止并记 `forced_stop`；Desktop 增加全局/每存储并发上限与有界 workflow 队列，Redis/Arq 仅 Web 可选投递/遥测，生命周期权威在 JobStore 与锁/lease。分阶段：P0 测试/基准基线 → P1 契约+只读映射（开关 `scheduler_contract` 默认关）→ P2 租约/取消意图（PG 新增迁移、Desktop catalog `user_version+1`，均为 `PROPOSED`）→ P3 Desktop 配额/导出协作取消 → P4 顺序/账本 outbox 与 `run_steps` 单锁（与 ADR-S4-01/13 协调）→ P5 原生可取消许可队列/清理（与 B7 协调）。File/CLI 暂不强制 job 表，保持“manifest/检查点跳过”语义，可选观测扩展。
- **影响范围**：`packages/backend/wenyi_backend/{job_service,execution/*,workers/*,ports/*}.py`；`apps/api/wenyi_api/{adapters,dal,storage_pg,workers,queue,export_retention,db/*}.py`；`apps/desktop/backend/wenyi_desktop/{local_runtime,local_backend}.py`；`packages/core/wenyi_core/storage/{protocol,locks,run_store,sqlite,chapter_publication}.py`（锁/lease/事务部分）；`STATE_MACHINE.md` 描述的状态词表与 API DTO；Web/Desktop 前端状态显示。
- **风险与回退**：租约/失效判定错误可能误杀长模型调用、重复执行或双写；必须加 fencing/owner epoch、续租心跳、只读核对与安全默认（宁可让大任务进入 `paused/interrupted` 可恢复，也不误杀活写者）；旧状态列继续写入/投影并保留旧映射（`done→completed`、`error→failed`、`interrupted→paused`+原因，见调度重设计 §6），可关闭新 lease 判定回退到旧 claim/CAS 路径；**Desktop catalog `user_version+1` 会被旧应用拒绝打开**（`catalog.require_current`），回滚必须保留旧版可用的备份/升级包并先对在途租约收敛，不能假设旧应用可读新库；对 `run_steps`/导出取消的行为改变先在 fake 与隔离 PG/SQLite 上验证；详见 [RISK_AND_ROLLBACK_PLAN.md](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md) 与 [TASK_SCHEDULING_REDESIGN.md](../refactoring/TASK_SCHEDULING_REDESIGN.md)。
- **尚待确认问题**：是否接受“lease + fencing + 兼容旧状态字段”的方案；默认 lease TTL/续租间隔（草案 5–10s）/恢复延迟/`grace_seconds` 与 Desktop 工作流并发上限；`run_steps` 长锁是否可接受；Web 是否继续作为一等宿主及其 Redis 依赖策略（Q-P4）；是否引入 `cancelled` 等新状态词（见 ADR-S4-13）；File/CLI 是否继续无 job 表。
- **关联**：Stage 3 候选 ADR-003、ADR-007；TD-03/04/10/11/13/14/26/36；B1/B2/B3；[TASK_SCHEDULING.md](../../knowledge/components/TASK_SCHEDULING.md)。

### ADR-S4-03 重新设计数据库访问层

- **编号**：ADR-S4-03
- **主题**：把宽 `Storage` 协议与宿主直连 SQL/路径的访问方式，改为能力端口 + 仓储/工作单元 + 共享契约
- **当前状态**：`PROPOSED`
- **背景与证据**：
  - `Storage`/`ArtifactStorage` 协议约 50 个方法，混合产物、章节、事件、用量、术语、锁、导出快照；协议自身承认 `run_dir/source_dir/reviews_dir` 路径属性是兼容缺口（`packages/core/wenyi_core/storage/protocol.py:27-47`；Stage 3 `COUPLING_ANALYSIS.md` §1.2，`VERIFIED`）。
  - `ReviewRunStore` 仍可使用默认 `FileArtifacts` 并按绝对路径计算；`pipeline/review/review_workflow.py`、`pipeline/autofix/review_autofix.py` 消费 `reviews_dir/run_dir`（`packages/core/wenyi_core/review/run_store.py:13,17-23,65,415,460,480`；Stage 3 `STABILITY_REVIEW.md`/`TASK_SCHEDULING.md`；`VERIFIED` 结构）。
  - PostgreSQL session advisory lock 跨 `PostgresStorage` 实例同线程重入会阻塞（`apps/api/wenyi_api/storage_pg.py:52,115-132`；TD-11/Q-04，`VERIFIED` 代码形态、可达性 `UNKNOWN`/`INFERRED`）；`start_job` 在 `project_write` 锁内 `await enqueue`（`packages/backend/wenyi_backend/job_service.py:48,71`；TD-36 相关，`VERIFIED` 代码，延迟影响 `INFERRED`）；Web 删除先 `rmtree` 再删 PG 行（`apps/api/wenyi_api/adapters.py:97-130`；TD-04，`VERIFIED` 顺序）。
  - SQLite 每次新连接 `PRAGMA quick_check`，而 Desktop `storage_for` 每次构造新 `SqliteStorage`（TD-15；`apps/desktop/backend/wenyi_desktop/local_backend.py:357`；Stage 3 `PERFORMANCE_REVIEW.md` §6.4，`VERIFIED`）；SQLite 历史时间戳本地偏移文本排序（TD-15，`INFERRED` 错序风险）；File `state_lock` 无回滚而 SQLite/PG 有 savepoint（Stage 3 `STABILITY_REVIEW.md` R-08，`VERIFIED` 机制差异）；缺失章节异常 `KeyError` vs `FileNotFoundError`（Stage 3 `MAINTENANCE_REVIEW.md` §7，`VERIFIED`）。
  - `LocalBackend`/`dal.py`/`adapters.py`/`export_retention.py` 与三套 Storage 适配器重复实现任务/导出/初始化/用量 journal/历史逻辑（TD-23；Stage 3 `COUPLING_ANALYSIS.md` §5，`VERIFIED`）。
- **备选方案**：
  - A：保持宽 `Storage` 与现有访问方式，只逐点修 bug（事务/锁/性能）。
  - B：重新设计访问层：按能力拆分窄端口（`ProjectStateStore`、`ArtifactStore`、`UsageLedger`、`GlossaryRepository`、`JobStore`、`LockManager/UnitOfWork` 等，名称待设计定稿）+ 适配器实现 + 共享契约测试 + 仓储/工作单元边界 + 宿主不再拼 SQL/路径；拆分为可并行迁移的子 PR。
  - C：引入 ORM/查询框架或把所有 SQL 集中为新的数据访问框架后重写适配器。
- **支持与反对证据**：
  - 支持 B：现有漂移点（异常、回滚、锁、路径、重复逻辑）恰由宽协议与缺契约造成；窄端口使领域测试可用内存 fake、非文件后端不需伪造目录；可在不改物理 schema/引擎的前提下推进；为术语独立域与 JobStore 提供接口基础。
  - 反对 B/支持 C 的理由：ORM 可减少手写 SQL，但当前无 ORM、SQL 已参数化且受审查，引入 ORM/迁移框架会增大依赖、隐藏锁/事务语义并需重写所有查询；收益不足且风险更高。
  - 反对 A：宽协议下每加一个能力都扩大接口；路径属性使非文件存储与测试隔离持续困难；锁/回滚差异继续靠调用方记忆（TD-11/12/23）。
- **推荐方案**：采用 B，按“先契约、后拆分、再退场”推进：为 File/SQLite/PG 建共享契约套件与内存 fake；先拆 `ReviewRunStore` 的 artifact 端口与路径属性消费点；再按能力拆 `Storage` 并让旧 `Storage` 作为兼容外观委托新端口；`LocalBackend`/`dal` 抽共享纯逻辑（导出准入、删除墓碑、恢复查询、历史分类）并保留平台适配。**本 ADR 只决定访问层接口与事务/仓储边界，不决定更换数据库引擎（见 ADR-S4-04）**。
- **影响范围**：`packages/core/wenyi_core/storage/*`、`pipeline/**` 所有使用 `Storage` 的服务、`editing/*`、`review/run_store.py`、`apps/api/wenyi_api/{storage_pg,dal,adapters,export_retention,segment_history}.py`、`apps/desktop/backend/wenyi_desktop/{local_backend,local_runtime}.py`、`packages/cli/wenyi_cli/**`、`packages/backend/wenyi_backend/{context,execution,ports}/*` 与存储注入/架构测试。
- **风险与回退**：影响面大、跨三后端；迁移期可能出现双实现/双重锁；以兼容外观逐步委托、每端口独立开关/回退到旧实现、旧数据格式先不变；每个阶段在真实 PostgreSQL（隔离）与 SQLite 临时库上跑契约/并发/崩溃注入；未验证的路径不得宣称安全。File 后端不强行伪造事务回滚，而是把“回滚能力”作为显式能力声明并让调用方按能力处理（或先只在 SQLite/PG 引入强契约）。
- **尚待确认问题**：端口划分粒度（按需求/按读写/按事务能力）；是否接受临时双轨与迁移窗口长度；File 后端长期定位（Q-P7）；是否允许在阶段 2 为 Desktop/CLI 引入统一 UnitOfWork 语义；PG 锁超时阈值与错误映射（409/503）由哪层定义。
- **关联**：Stage 3 候选 ADR-007、ADR-003；TD-04/11/12/15/16/19/23/36；B2（主）与 B3/B4；[DATABASE_BLOCKING_AND_ACCESS_AUDIT.md](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md) 的 Q-DB-01…Q-DB-15（静态嫌疑，均未测量）、[TRANSLATION_CORE_RELIABILITY_AUDIT.md](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md) §4.2/§7。

### ADR-S4-04 调整数据库类型/存储架构

- **编号**：ADR-S4-04
- **主题**：是否更换数据库引擎/存储类型，以及 SQLite / PostgreSQL / Redis-Arq / File 的长期边界
- **当前状态**：`PROPOSED`（推荐：**现在不更换数据库引擎**；结构化访问层改造归 ADR-S4-03）
- **背景与证据**：
  - 当前三后端：CLI/File（JSON/JSONL + 术语 SQLite；`packages/core/wenyi_core/storage/run_store.py`、`file.py`），Desktop（`catalog.sqlite3` + 每项目 `state.sqlite3`；`apps/desktop/backend/wenyi_desktop/local_backend.py:87-151`，`storage/sqlite.py`），Web（PostgreSQL + 可选 Redis/Arq；`apps/api/wenyi_api/{db,storage_pg,dal,adapters}.py`）。`wenyi_core` 不依赖 CLI/HTTP backend，存储任务/导出/锁在 PG、SQLite 与 File 各自实现（Stage 3 `DATA_MODEL.md` §3–§4、`ER_DIAGRAM.md` §1/§3，`VERIFIED`）。
  - 部署对齐：Desktop/CLI 单机本地优先（SQLite/文件、无需外部服务），Web 需要多进程并发与跨进程锁（PostgreSQL advisory locks + 事务，`apps/api/wenyi_api/storage_pg.py:82-160`）；Redis/Arq 只在 Web 用于投递/遥测（`apps/api/wenyi_api/queue.py:13-29`；`VERIFIED`）。
  - 成本与不一致：三套实现导致语义/异常/锁/时间戳/历史差异（TD-11/12/15/23；Stage 3 `COUPLING_ANALYSIS.md` §5、`MAINTENANCE_REVIEW.md` §5）；File `state_lock` 无回滚、无 job catalog、无段历史（`STABILITY_REVIEW.md` R-08；`ER_DIAGRAM.md` §2.1）；SQLite `quick_check`/时区排序问题（TD-15，`INFERRED` 影响）；PG session lock 跨实例重入潜在（TD-11，Q-04）。
  - 项目方向是个人长期 EPUB 工具：简单/可靠优先；没有性能或规模基准证明 SQLite/PG 本身是瓶颈；Stage 3 性能审查只给出静态热点（如 `quick_check`、锁等待、事件循环阻塞），未运行基准（`UNKNOWN` 数值）。
- **备选方案**：
  - A：现在保持引擎不变（SQLite 本地/Desktop，PG Web，Redis/Arq 仅 Web 可选，File 保留为 CLI 轻量后端），通过 ADR-S4-03 统一访问层与契约，解决具体缺陷。
  - B：本地收敛为 SQLite 单一引擎（CLI 从 File 迁到 SQLite；File 只保留只读/导入导出或退役）；Web 仍 PG。
  - C：全平台统一为单引擎（例如都用 PG，或都用 SQLite 并让 Web 单进程运行）/替换为嵌入式新数据库或新 ORM 技术栈。
- **支持与反对证据**：
  - 支持 A：与现有部署和锁语义最契合；不改物理 schema 的迁移风险最低；File 后端在 CLI 与测试中承担轻量/可读状态的角色；PG 的多进程锁与 SQLite 的本地零运维各有真实价值；先把契约与实现差异解决可带来大部分收益。
  - 支持 B 的理由：File 后端能力弱（无回滚/无历史/job 不持久化）且是第三套语义来源；CLI、Desktop、Web 若共享 SQLite/PG 两套可减少维护面；但需要历史数据迁移、备份/导入导出与 CLI 兼容策略，且与产品是否保留 File 模式/便携状态有关——应作为后续明确用户决策，不在本轮自动采用。
  - 支持 C 的理由：一套引擎最“简单”；但 Web 多进程需要跨进程锁与事务，纯 SQLite 多写者受限；全用 PG 会让 Desktop/CLI 依赖外部服务，违背本地优先；全换新 DB/ORM 需要重写所有适配器与迁移，成本和风险远大于当前证据；不推荐。
- **推荐方案**：采用 A：**不更换数据库引擎**，不引入 ORM/新数据库依赖；SQLite（本地项目状态/Desktop `catalog.sqlite3` + 每项目 `state.sqlite3` + 独立术语 `glossary/catalog.sqlite3`）、PostgreSQL（Web 项目表 + `glossary_*` 独立表族）、Redis/Arq（仅 Web 可选队列/遥测）的职责按 [TARGET_ARCHITECTURE.md](../../knowledge/architecture/TARGET_ARCHITECTURE.md) §4/§7 固定；通过 ADR-S4-03 的端口/契约与共享契约测试让三后端行为可验证；File 后端补齐明确的能力声明（哪些操作可用/不可用，如 `state_lock` 无回滚、无 job 表/段历史）与墓碑/恢复能力，或对 CLI 只读兼容。把 B（CLI/File → SQLite）作为后续可选决策（Q-P7），需要独立迁移/备份方案与用户批准；本 ADR 不预先决定。**明确区分**：本 ADR 的“现在不换引擎”不阻止、也不替代 ADR-S4-03 的访问层/端口重构；也不阻止独立术语 catalog 作为新的 SQLite 文件/PG 表族（已有设计，见 GLOSSARY_* 文档），后者不是更换数据库引擎。
- **影响范围**：`apps/api/wenyi_api/db/*`（迁移版本只增）、`storage_pg.py`、`storage/sqlite.py`、`storage/run_store.py`、`file.py`、Desktop catalog 版本、`deploy/docker-compose.yml`/Docker 镜像、备份/恢复文档与测试。**与 ADR-S4-03 的区别**：03 改的是“如何访问、由谁拥有、用什么接口/事务语义”；04 决定“用哪种存储引擎/是否统一引擎”。两者可分别批准：可以只做 03 而保留 04 的“不换引擎”。
- **风险与回退**：A 的风险是“保留三套后端会继续有漂移成本”，用共享契约测试、能力声明与差异化测试缓解；不改变物理 schema 则无数据迁移回退风险。若未来启动 B（CLI→SQLite），必须有双读/回填/导出与回滚计划，不可直接切换。
- **尚待确认问题**：用户是否确认“现在不换数据库引擎”；CLI 是否应长期脱离 File 运行目录（Q-P7）；Web 是否长期保留、若保留 Redis/Arq 是否必须（Q-P4）；是否允许未来为性能在 SQLite/Worker 上做局部非引擎级优化（如缓存 `quick_check`、只读投影）。
- **关联**：Stage 3 候选 ADR-007；TD-11/12/15/23/36；B2；[ER_DIAGRAM.md](../../knowledge/data-model/ER_DIAGRAM.md)、[DATA_MODEL.md](../../knowledge/data-model/DATA_MODEL.md)。

### ADR-S4-05 保留 PDF

- **编号**：ADR-S4-05
- **主题**：EPUB 优先方向下 PDF（MinerU / BabelDOC 后端）是保留、隔离还是移除
- **当前状态**：`CONDITIONAL_PROPOSED`（推荐：以可选隔离组件保留 PDF/MinerU；**未获用户批准前不得删除**；去留本身是用户决策）
- **背景与证据**：
  - PDF 路径当前在 Core 内：`packages/core/wenyi_core/formats/ingest/pdf_reader.py`（MinerU 缓存/转换后走 EPUB 解析）、`mineru_api.py`（`https://mineru.net/api/v4`、200 页分块、600s 轮询等待）、`mineru_epub.py`（latex2mathml/markdown-it 渲染）、`formats/ingest/pdf_babeldoc.py`、`formats/assemble/{pdf_writer,pdf_links}.py`、`formats/pdf_bridge/*`、`packages/core/rust/src/pdf/*`；Core 依赖 `pypdf`、`latex2mathml`、`markdown-it-py`/`mdit-py-plugins`（Stage 3 `EXTERNAL_INTEGRATIONS.md` §1.4/§2/§3，`VERIFIED` 源码/依赖）。
  - 相关风险/债务：BabelDOC 缓存双布局（`pdf_babeldoc.py:31,392,410`；TD-16/Q-09）；空/空白 target 回退源文（`pdf_babeldoc._fillback_text`；TD-17/Q-06）；原生 `ADMISSION` 全局互斥与 PDF 原生路径串行（`rust/src/epub/workers.rs:7-10`；TD-18/Q-10）；原生/严格解析缺 fuzz/契约（TD-20）；翻译/集成测试的 PDF 用例大多基于 fake/临时文件，真实服务未验证（`UNKNOWN`；G-02/G-10）。
  - 隔离审计补充（`VERIFIED` 导入行）：`formats/documents.py:30,35-36` 在导入时即加载 `pdf_babeldoc`/`pdf_bridge`，`formats/assemble/writer.py:32` 导入 `pdf_writer`（进而 `pypdf`），`formats/ingest/segmenter.py:18` 顶部导入 `pdf_reader`；`/capabilities` 的 `input_formats/output_formats/pdf.backends` 为静态常量（`routers/configuration.py:36-47`），因此即使未安装 PDF 也会展示/放行；`PipelineConfig` 含 `pdf_backend`/`babeldoc_*` 字段（`config.py`）；`wenyi-core` 目前把 `pypdf`/`latex2mathml`/`markdown-it-py` 等列必需依赖（Stage 4 [OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) §2，`VERIFIED`）。
  - 产品方向（用户提供）为 EPUB 优先、简单/可靠；但用户**没有**批准移除 PDF；Stage 3 的移除提案也未把 PDF 列为可删项（`REMOVAL_PROPOSALS.md` 明确不删除 pypdf 回退/原生拒绝层，`VERIFIED` 规划文本）。PDF 数据可能已存在于用户现有项目；移除将破坏已有 PDF 项目的导入/续跑/导出。
- **备选方案**：
  - A：保持 PDF 在 Core 内（现状）并继续修 bug（如缓存/回退语义）。
  - B：保留 PDF 功能但作为**可选隔离组件**：独立格式适配器/扩展包（或可选装配模块），Core 最小安装不含 PDF 依赖与原生 PDF 编译特性；仅显式安装/配置时启用；文档与 UI 明确“可选”。
  - C：移除 PDF（MinerU 与 BabelDOC 后端）及相关依赖/原生代码/测试，转入历史分支或另仓；对已有 PDF 项目提供只读/迁移说明。
- **支持与反对证据**：
  - 支持 B：符合 EPUB 优先与“简单核心”，同时不单方面夺走用户功能；把 PDF 的依赖/内存/串行风险从最小核心隔离；可选择安装使 Core/Desktop 更轻、更快；保留现有代码与测试，迁移可逆。
  - 反对 B/支持 A 的理由：PDF 路径已与共享格式/注释/工作区模型耦合（`formats/markup`、`pdf_annotations`、`babeldoc_id`、`assemble` 分发），拆分需处理导入边界/测试与打包，短期工作量增加；若用户实际重度使用 PDF，隔离可能带来安装摩擦（可默认在 Desktop 捆绑、CLI/Core 可选来缓解，但这是装配策略，需批准）。
  - 反对 C/支持 C 的理由：C 最能减少代码/依赖，但需要用户明确同意删除能力，并承担现有 PDF 项目的迁移/兼容成本；在没有产品确认和用户数据盘点情况下不应执行；且 pypdf 回退是原生拒绝时的正确性兜底，不能按 LOC 删除。
- **推荐方案**：采用 B（条件：用户确认“保留 PDF 作为可选隔离组件”，对应 PD-01；在批准前仅做不改变行为的能力/边界设计与 D0 基线测量）。与 [OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) 的 I0–I5 对齐：**I2 先做能力注册表 + 类型化不可用错误（草案 `OptionalComponentUnavailable`）+ 懒加载**（`documents.py`/`writer.py`/`segmenter.py` 去除 PDF/BabelDOC 急切导入；`/capabilities` 从注册表派生；UI/CLI 按能力显示；不移动依赖、不删功能、不改默认行为）；**I3 再按 PD-01 决定把 `pypdf`/`latex2mathml`/`markdown-it-py`/`mdit-py-plugins` 等移入可选 extra（草案 `wenyi-core[pdf]`）并同步 Docker/CLI/sidecar/打包清单**；默认档（无 extras）必须可完成 EPUB 导入→翻译→导出，`.pdf` 返回可操作错误而非 `ImportError`；已保存 PDF 项目仍可列出/查看/导出已有译文，旧 `pdf_backend`/`babeldoc_bridge_url` 字段可解析；BabelDOC 客户端作为其可选子能力（见 ADR-S4-06）。默认构建/安装是否捆绑 PDF extra 由用户决定；若用户最终选择 C（移除），必须另行批准（I5）并提供项目弃用/导出/只读方案，不能在本批次顺手删除；不建议为减体积先拆多个发行包或移动 `formats/*` 模块路径。
- **影响范围**：`packages/core/pyproject.toml` 依赖与可选 extras（草案 `wenyi-core[pdf]`）、`hatch_build.py`/Rust 编译特性（`rust/src/pdf/*`/`lopdf` 的 feature 化仅评估，不先删）、`formats/ingest/{pdf_reader,mineru_api,mineru_epub,pdf_babeldoc}.py`、`formats/assemble/{pdf_writer,pdf_links}.py`、`formats/pdf_bridge/*`、`formats/documents.py`、`formats/assemble/writer.py` 分发、`formats/ingest/segmenter.py`、`routers/configuration.py`（能力派生）、`rust/src/pdf/*` 与 `lib.rs`、Desktop/CLI/Web 装配与打包（`scripts/dev/desktop_sidecar.py`、`.github/workflows/build.yml` 收集清单）、格式测试/文档。
- **风险与回退**：拆分可能导致导入路径/注册缺失、打包漏文件（PyInstaller 对懒加载模块收集不足/过多，需实测）或 PDF 项目导出失败；风险由“可选包仍保留完整既有模块 + 注册回退到静态分发 + 安装/冒烟测试矩阵（含无 PDF extras 与有 PDF extras 两种）+ `import wenyi_core`/`documents`/`writer` 后 `sys.modules` 不含 `pypdf`/`mineru_*`/`pdf_bridge` 的断言（INFERRED，需运行）”缓解；回退=回退懒加载/注册表/打包清单 PR（恢复依赖/注册到旧装配，不改用户数据、不新增架构豁免）。若未来执行 C，必须双读/导出与弃用窗口，不能静默丢弃 PDF 状态。共享 `formats/markup/`、`text/`、`bs4`/`html5ever` 等不因 PDF 隔离而删除。
- **尚待确认问题**：用户选择 PD-01 的 A（保留并隔离为可选 extra）/B（仅保留已译 PDF 导出）/C（移除）；若保留，默认在 CLI/Desktop/Web 哪种安装中启用/捆绑；MinerU 云处理（书稿内容上传外部服务）是否仍可接受、是否需要显式同意；是否仍支持 BabelDOC 后端（与 ADR-S4-06 联动）；旧 `pdf_backend` 字段的兼容窗口；现有 PDF 项目的实际使用/数据分布（`UNKNOWN`，不得未经授权扫描用户数据）；`lxml` 等依赖真实必要性（`UNKNOWN`）。
- **关联**：Stage 3 候选 ADR（无直接对应；与 ADR-005 DOCX 同类产品范围决策）、TD-16/17/18/20；PD-01；B5（I0–I5）；[REMOVAL_PROPOSALS.md](../removal-proposals/REMOVAL_PROPOSALS.md)、[FEATURE_PRUNING_MATRIX.md](../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md) F-01/F-02、[OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) §5–§10、[DEPENDENCY_REMOVAL_IMPACT.md](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md)。

### ADR-S4-06 保留 BabelDOC

- **编号**：ADR-S4-06
- **主题**：BabelDOC（外部 AGPL HTTP bridge）是保留并隔离加固、维持现状，还是移除
- **当前状态**：`CONDITIONAL_PROPOSED`（推荐：保留为可选外部组件并加固供应链/隔离；是否为产品能力由用户确认；不先删除）
- **背景与证据**：
  - 许可证边界：`formats/pdf_bridge/__init__.py:1-4` 明确不导入 `babeldoc`/`pdf2zh`，只走 HTTP（`VERIFIED`）；`AGENTS.md` 禁止向 Core/CLI 引入 AGPL 依赖；BabelDOC 是独立 AGPL 服务（`PROJECT_OVERVIEW.md` §1，`VERIFIED` 文档约束）。
  - 协议/实现：`BabeldocBridgeClient`（`formats/pdf_bridge/client.py`；extract/fillback/health，能力头门控，重试与 session-lost 处理）；`pdf_babeldoc.py` 的 `read_pdf_babeldoc`/`read_pdf_babeldoc_once` 两套缓存（`pdf_babeldoc.py:392-435`；TD-16/Q-09）；`pdf_writer._assemble_pdf` 失败时原生 `pdf_spread_source` 降级到 pypdf 且只用 debug 日志（Stage 3 `EXTERNAL_INTEGRATIONS.md` §3.4；`VERIFIED` 代码路径，用户不可见为 `INFERRED`）。
  - Desktop 供应链：`wenyi_desktop/plugin_packages.py` 从 `https://github.com/BigDawnGhost/wenyi-babeldoc-bridge` 读取 `desktop-plugin.json`（HTTPS+清单内 SHA-256），**清单未签名/无固定公钥/无防回滚**，下载解压后启动外部可执行文件（TD-05；Stage 3 `SECURITY_REVIEW.md` §8，`VERIFIED`）；旧安装/下载/sessions 无清理（C-07，`INFERRED` 磁盘增长）；插件路由 `include_in_schema=False` 存在于 `routers/babeldoc_plugin.py` 与 `updates.py`（TD-29，`VERIFIED`）。
  - 运行时：真实 BabelDOC bridge 版本行为/能力头未验证（G-02，`UNKNOWN`）；测试用 fake bridge/临时文件（`EXTERNAL_INTEGRATIONS.md` §3.4）；`babeldoc_bridge_url` 在配置中可指向任意 http(s) 主机（`SECURITY_REVIEW.md` S-05/SEC-N2，`INFERRED` SSRF/外泄面，管理员可配）。
- **备选方案**：
  - A：保持现状（作为 Core/Desktop 的现有 PDF 后端之一，插件按现状自动跟随 latest）。
  - B：保留为可选外部组件：仅显式启用/配置；客户端代码留在可选 PDF 适配器/扩展中；Desktop 插件供应链加固（固定可信版本/禁用自动 latest，或独立签名清单/固定公钥，按 D-09 与可用的发布控制权选择）；默认 bridge 仅 loopback；缓存布局统一（TD-16）；旧安装/缓存清理；控制面错误码纳入契约；不改变 AGPL 边界。
  - C：移除 BabelDOC 支持（卸载插件分发/客户端/缓存/文档/测试；保留或迁移已用 BabelDOC 数据的只读/导出说明）。
- **支持与反对证据**：
  - 支持 B：BabelDOC 提供“尽量保留版式”的 PDF 路径，用户可能重视；隔离 + 可选 + 加固可消除默认供应链风险，同时不违背 AGPL 边界；与 ADR-S4-05（PDF 可选）自然组合。
  - 反对 B/支持 C 的理由：这是外部 AGPL 服务、依赖上游插件仓库、增加信任链/运维/文档负担；若个人实际不需要版式保留 PDF，可显著简化（只留 MinerU 或 PDF 整体退出）；但删功能属于产品决策，当前没有用户授权或使用数据支持。
  - 反对 A：当前清单无签名/自动 latest + 可执行下载是明确高风险（TD-05，P1）；插件隐藏在 schema 外导致错误显示与 UI 状态漂移（TD-29）；缓存双布局会造成重复外部调用/费用（TD-16）。
- **推荐方案**：采用 B（条件：用户确认保留 BabelDOC；若用户不需要 PDF 版式保留或无 PDF，则由用户选择 C 并单独立项）。加固顺序：先做不依赖发布控制权的“固定可信版本/禁用自动 latest + 显式确认边界”（D-09 的保守选项），再评估自建签名清单/镜像；无论签名方案如何，默认 bridge 连接只允许 loopback（或显式配置的开明白名单）；插件仍以独立进程运行，主仓/Core 不引入 AGPL 代码。
- **影响范围**：`formats/pdf_bridge/*`、`formats/ingest/pdf_babeldoc.py`、`formats/assemble/pdf_writer.py`、`apps/desktop/backend/wenyi_desktop/{plugin_packages,babeldoc_plugin}.py`、`routers/babeldoc_plugin.py`、`updates.py`（如控制面契约联动）、`apps/desktop/frontend/src/{BabeldocPlugin.tsx,...}`、`packages/shared-schema`、Desktop 设置/文档、发布脚本；`WENYI_BABELDOC_TOKEN`/插件进程边界不变。
- **风险与回退**：固定版本会阻止自动获取上游更新（需要人工升级/公告）；签名/固定公钥若密钥丢失会阻断更新（需备份与轮换方案）；移除自动 latest 可能影响依赖上游修复的用户（提供显式手动升级入口）；回退=恢复旧 manifest 协议前先保留旧清单读取兼容窗口；清理旧安装不得删除当前/回滚正在使用的目录（C-07）。完整迁移/回滚见风险计划。
- **尚待确认问题**：用户是否使用/需要 BabelDOC（PD-02/Q-P2）；是否接受“固定版本/禁用 latest”作为过渡；是否自建独立发布与签名密钥（D-03/D-09，密钥不入仓）；是否允许自定义 bridge URL 及其网络边界；已使用 BabelDOC 的现有项目/缓存处置（`UNKNOWN`）；若移除插件，保留手动/自定义 bridge 还是同时移除 PDF BabelDOC 后端（PD-02 选项 B/C）。
- **关联**：Stage 3 候选 ADR-006；TD-05/16/17/29、D-09；PD-02；B5（可选组件隔离）与 B2（缓存统一）；[SECURITY_REVIEW.md](../../audit/security/SECURITY_REVIEW.md) §8、[EXTERNAL_INTEGRATIONS.md](../../knowledge/components/EXTERNAL_INTEGRATIONS.md) §3–§4、[FEATURE_PRUNING_MATRIX.md](../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md) F-02/F-03、[OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) §5/§7。

### ADR-S4-07 裁剪 SDK/第三方开发接口

- **编号**：ADR-S4-07
- **主题**：SDK/第三方开发接口是否保留、冻结还是裁剪
- **当前状态**：`CONDITIONAL_PROPOSED`（推荐：**冻结并保留公开 façade、不扩大第三方承诺、不拆包/不移动模块路径**；产品架构审计亦建议 `KEEP`；是否收缩/移除个别导出或第三方扩展面须先解耦内部依赖并由用户按 PD-03 批准；本 ADR 不批准任何删除）
- **背景与证据**：
  - 现有公开表面：`packages/core/wenyi_core/__init__.py` 懒加载公开名称（`__all__`、`_EXPORTS`）；`engine.py:Engine`（模型/语言/提示词/各任务方法）；`project.py:Project`（独立 SQLite 步骤/续跑，非 pipeline 书状态）；`pipeline/workflow.py:BookWorkflow`；`steps/*` 公开步骤（`Translator`、`Polisher`、`Reviewer` 等）；`docs/sdk/` 用户文档（`manual/`、`reference/`、`getting-started/`，`test_engine_docs.py` 运行参考页签名）；`Model(call=...)`/`function` provider（`llm/registry.py:143` `FUNCTION_PROVIDER`，`connection.py` 构造 `FunctionProvider`）；`BookCustomization.step/select/note_context` 扩展点。以上为 Stage 3 `MODULE_MAP.md` §2.1/§2.4、`PROVIDER_LAYER.md` §1/§2.1、`PROJECT_OVERVIEW.md` §4 与 Stage 4 [EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md) §2 行 17（`VERIFIED` 文件/符号存在；实际 API 细节未逐条复核）。
  - 内部依赖：内置 `pipeline/` 必须像外部调用者一样 `from wenyi_core import …` 使用公开 steps，`test_architecture_boundaries.py` 强制该模式与 `steps/agents` 禁止导入 pipeline；`AGENTS.md` 要求新增公开名称同步 `__init__.py`/文档/测试（`VERIFIED` 规则，未运行）。
  - 产品方向与审计：目标形态列为“Core EPUB 翻译引擎 + EPUB 项目管理 + 独立术语库 + Provider 适配层”；用户要求讨论“裁剪 SDK/第三方开发接口”且决策待定。Stage 4 产品架构审计的暂定建议是 `KEEP` 公开 façade（与 `wenyi-core` 同包、不拆独立包、不移模块路径；见 [OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) §5/§7），同时 `docs/sdk` 自称 experimental 与“公开 SDK 是否是稳定契约”存在口径差（`CONFLICTING`，PD-03）。没有信息表明存在活跃第三方使用者（`UNKNOWN`）。
  - 相关债务：`Project`（SQLite）与 pipeline 状态完全独立（`DATA_MODEL.md` §0，`VERIFIED`）；`function` provider 与 `extra_body`/request overrides 等逃生舱属安全审查面（`PROVIDER_LAYER.md` §8）；`set_experimental_prompt_genre` 等外部调用方未知（`REMOVAL_PROPOSALS.md` C-04，`UNKNOWN`，TD-35）；`docs/sdk` 的示例/签名受测试约束但本阶段未运行。
- **备选方案**：
  - A（暂定推荐/冻结保留）：**冻结并保留公开 façade**（`KEEP`）：公开名称与符号保留、与 `wenyi-core` 同包、不拆独立包/不移模块路径；停止新增第三方扩展点与兼容承诺，明确支持矩阵与 experimental/稳定口径；缺可选组件时保留符号、调用报类型化能力错误；不扩展 `Project`/`function` provider 等承诺。
  - B：稳定并兼容全部公开 SDK/第三方扩展面为一等长期契约（继续扩展文档/扩展点/兼容承诺）。
  - C：收缩/移除第三方扩展面或个别导出（`PdfBridge`、`Project`、`Model(call=...)`、`BookCustomization`、部分 `steps`/`docs/sdk`）；必须先解耦 pipeline 对公开名称的依赖、提供迁移/弃用窗口，并由用户逐项批准。
- **支持与反对证据**：
  - 支持 A（冻结保留）：符合“简单/可维护”（减少新承诺/测试矩阵扩张）；不破坏内部 pipeline（依赖公开名称模式）；不拆包/不移路径可避免破坏 SDK `PdfBridge`、状态/缓存路径与 import 兼容；与产品架构审计建议一致；冻结比立即删除风险低。
  - 反对 A/支持 B 的理由：个人可能用 SDK 做脚本化/批量处理，`Engine`/`Project` 是既有能力；但目标形态未列其为支柱，且无证据表明它是日常核心路径（`UNKNOWN`）；将其升格为完整稳定契约会增加长期兼容负担。
  - 反对 C 的理由：`pipeline` 自身依赖公开名称与公开 steps 模式；直接移除会破坏 `test_architecture_boundaries.py` 与大量导入/文档测试；`Project` 有独立用户数据（SQLite）需迁移/只读策略；外部使用情况未调查（`UNKNOWN`）；故 C 必须经用户明确批准与独立迁移计划，不可先做。
- **推荐方案**：采用 A（冻结并保留公开 façade/不拆包/不移路径；对应 PD-03 的“先冻结分层，是否收缩/移除须用户批准”）；把 `Engine`/`Project`/`function` provider/`BookCustomization`/`docs/sdk` 列为 PD-03 的去留清单，仅对用户明确批准的项在 B5 条件评估中做收缩/迁出；`function` provider 是否保留随 Provider 集合（PD-08）与 PD-03 共同决定；`Project` 若移除需提供现有 SQLite 项目结果的导出/只读路径。未经用户批准，不删除 `__init__` 名称、不破坏 `docs/sdk` 示例或 `test_engine_docs.py`。
- **影响范围**：`packages/core/wenyi_core/__init__.py`、`engine.py`、`project.py`、`pipeline/workflow.py`、`pipeline/customization.py`、`steps/*`、`llm/{registry,connection}.py`、`docs/sdk/**`、`docs/zh/sdk/**`、`packages/core/tests/test_engine*`/`test_engine_docs.py`、`test_architecture_boundaries.py`、发布包 `pyproject.toml` 的导出/文档元数据。
- **风险与回退**：冻结可能导致文档/承诺含糊，需明确支持矩阵（experimental vs 稳定）；移除/收缩类动作可能破坏内部架构测试/外部脚本，须先解耦与迁移测试；回退=A 的冻结/标注是低风险变更；C 若执行则需保留旧版本可安装/文档归档与迁移指南，并以弃用窗口分阶段。
- **尚待确认问题**：用户/任何外部使用者是否实际依赖 `Engine`、`Project`、`BookWorkflow`、`Model(call=...)`、公开 steps、`PdfBridge` 或 `BookCustomization`（`UNKNOWN`）；PD-03 选择 A（稳定兼容）/B（仅内部使用）/C（收缩导出面）中的哪项；是否保留 `docs/sdk` 与 `wenyi_core.__init__` 全部已发布名称；是否将 SDK 放入独立包/extra（隔离审计建议不做）；收缩/删除后的版本/弃用窗口。
- **关联**：Stage 3 候选 ADR-008（公共请求/缓存身份约束相关，不直接等同）；TD-20/34/35；PD-03；B5（条件）；[EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md) §7（PD-03）、[OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) §3（K2）/§5/§7、[REMOVAL_PROPOSALS.md](../removal-proposals/REMOVAL_PROPOSALS.md)（C-04 暂缓，`VERIFIED`）。

### ADR-S4-08 隔离非 EPUB 功能

- **编号**：ADR-S4-08
- **主题**：EPUB 优先下的非 EPUB 格式（DOCX/HTML/FB2/TXT/MD）与 DOCX 保真/空 target 的处理
- **当前状态**：`CONDITIONAL_PROPOSED`（推荐：EPUB 为一等核心，其余格式作为可选隔离适配器；不先删除；最终范围与 D-05/D-06 由用户决定）
- **背景与证据**：
  - 现有输入/输出：`formats/ingest/segmenter.py:load_document` 按扩展名分发 TXT/MD、FB2、EPUB、DOCX、HTML、PDF；`formats/assemble/writer.py:assemble` 分发 EPUB/HTML/DOCX/TXT-MD/PDF；`formats/markup/*` 是共享标记/注释/放置层；原生 Rust 覆盖 EPUB/DOCX/HTML/PDF/FB2/TXT 与 EPUB 编辑（Stage 3 `TRANSLATION_PIPELINE.md` §A1 / `MODULE_MAP.md` §2.3，`VERIFIED` 分发结构）。
  - 非 EPUB 的差异/限制：DOCX 导出为简化重建（固定 styles/Letter、页眉页脚/脚注/批注/超链接不保留），媒体由 Python 字面 XML 后处理追加到文末（`formats/assemble/docx_writer.py:114-187`；TD-08/Q-11，`VERIFIED` 代码/`INFERRED` Word 表现）；空/空白 target 在 writers/Rust/BabelDOC 回退源文，与 `target is None` 语义不一致（`writer_common._seg_text`、`rust/src/docx/project.rs:66-71`、`pdf_babeldoc._fillback_text`；TD-17/D-05/Q-06，`VERIFIED` 代码事实）；HTML 兼容路径是真实网页输入的唯一实现，不可按 LOC 删除（`REMOVAL_PROPOSALS.md` C-01，`VERIFIED` 分析）；旧 Python EPUB 死模块约 613 行（R-01/TD-21，可安全清理但与功能裁剪不同）。
  - 架构边界与急切导入：`formats/` 被要求不依赖 steps/llm/pipeline（`test_architecture_boundaries.py`，`VERIFIED` 规则）；`pipeline` 对 formats 仅保留 3 个兼容导入（`PIPELINE_FORMAT_IMPORTS` 只减不增）；`load_document`/`assemble` 当前为静态 if/elif 分发，`/capabilities.input_formats/output_formats` 是静态常量（`routers/configuration.py:36-47`），Desktop 原生拖放另有硬编码扩展名白名单（`apps/desktop/src/native_drop.rs:93` 附近，Stage 3 静态线索）；`formats/documents.py:30,35-36`、`formats/assemble/writer.py:32`、`formats/ingest/segmenter.py:18` 在导入时即加载 PDF/BabelDOC 模块（`OPTIONAL_COMPONENT_ISOLATION.md` §2，`VERIFIED` 导入行）。因此“格式适配器化”有现成边界基础，但需要先拆急切导入再做能力/懒加载。
  - 共享层保留：`formats/markup/{segments,anchors,annotations,placements,objects,html}.py`、`text/alignment/*`、`bs4`/`html5ever`/`quick-xml`/`zip` 等同时被 EPUB 使用；`rust/src/{docx,html,fb2,text,pdf}` 与 EPUB 同处一个 `_epub_native` crate，删 Python 适配不会自动缩小原生产物（`OPTIONAL_COMPONENT_ISOLATION.md` §2 P4、`EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md` §8，`VERIFIED`/`INFERRED`）。
  - 产品方向（用户提供）：EPUB 优先；SDK 等列为核心之外；PDF/BabelDOC/非 EPUB 是否保留未批准。默认 `PipelineConfig.translation_mode` 两种策略与格式无关（`config.py:134-141`，`VERIFIED`）。Stage 4 产品架构审计的暂定建议是全部保留为可选（ISOLATE/DEFER，默认不删、不动共享层；见 [EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md) §5–§7 的 PD-05/PD-06）。
- **备选方案**：
  - A：所有格式留在 Core 内作为一等输入/输出（现状），继续统一维护全部格式与测试。
  - B：EPUB 为最小核心一等格式；DOCX/HTML/FB2/TXT/MD 通过 `FormatAdapter` 端口作为可选格式包/extra（保留现有实现与行为，独立测试/文档/依赖声明）；Core 只依赖 EPUB 适配器，可选格式仅在显式装配/安装时可用；PDF 按 ADR-S4-05、BabelDOC 按 ADR-S4-06 另行处理。
  - C：只保留 EPUB，移除其余格式（或除 EPUB 外全部下线）；对已有项目提供只读/导出/迁移说明。
- **支持与反对证据**：
  - 支持 B：与 EPUB 优先/简单核心方向一致；保留用户现有 DOCX/HTML/TXT 等能力不搞突然删除；把 DOCX 的复杂 OOXML 与 HTML 兼容渲染的维护负担从最小核心剥离；可选格式仍能共享 `text/models` 与标记契约。
  - 支持 C 的理由：最少代码/依赖/测试与最清晰产品叙事；但会让现有非 EPUB 项目无法继续翻译/导出（除非只读），需求未确认；且 TXT/MD 是简单、常用的输入，删除收益不一定正向；需用户明确授权并评估影响。
  - 反对 A：核心继续携带多种格式原生/兼容逻辑与依赖（尤其 DOCX/HTML），增加新功能/重构的回归面；与“EPUB 优先”的简洁定位冲突，但 A 在短期风险最低。
- **推荐方案**：先执行 B 的**结构隔离**（对应隔离文档 I2，不做删除）：保留现有 `load_document`/`assemble` 行为作为兼容路径，引入纯能力注册表（格式 id/方向/扩展名/依赖组件/缺失提示）+ 类型化不可用错误（草案 `OptionalComponentUnavailable`）+ 懒加载；`/capabilities`、CLI `--help`、UI 格式列表从同一注册表派生；把非 EPUB 依赖/测试/文档逐步迁到可选层（无额外 Python 依赖的格式以能力开关/cfg feature 控制，是否设 extras 由 PD-06 定）；EPUB 最小核心在无 extras 时必须可运行，已保存项目仍可查看已有译文/导出 EPUB。DOCX 保真范围（D-06）与空 target 语义（D-05）作为独立产品决策，在 B5 中只做“不改变现有输出”的测试/文档/适配器准备，不做行为变更。Review/Autofix、Anki、富编辑工作区等可选阶段/导出器另行按 K6/PD-05、PD-09 条件化（见 TARGET_ARCHITECTURE §8）。C 只有用户明确批准（I5）才进入独立迁移/弃用批次。
- **影响范围**：`packages/core/wenyi_core/formats/{ingest,assemble,markup}/*`、`formats/{documents,book_export}.py`、`rust/src/{docx,html,fb2,text,pdf}` 注册/编译特性（与 ADR-S4-05 协调）、`pipeline/translate/translation.py`/`pipeline/prepare/*` 的格式假设、`packages/backend/wenyi_backend/routers/configuration.py`（`/capabilities` 常量）、`apps/desktop/src/native_drop.rs`（扩展名白名单）、`packages/ui/src/features/{project-create,export,settings}/**`（格式/设置入口按能力显示）、Core/CLI/Desktop 打包 extras 与收集清单、大量格式测试与 `docs/reference/formats.md`、`docs/zh/reference/formats.md`。
- **风险与回退**：格式适配器拆分可能改变分发顺序/错误类型/导出字节；以现有格式测试/黄金样例 + “无 extras 最小核心”与“有 extras”双安装冒烟 + `import wenyi_core`/`formats.documents`/`writer` 后 `sys.modules` 不加载 PDF/BabelDOC 模块的断言验证；每个格式迁移独立开关/回退到旧静态分发；不移动模块路径、不拆共享层、不新增架构豁免；不迁移用户数据格式；不改变 `Segment`/锚点/模板回填身份。若后续 C 获批准，先做项目审计/只读导出/弃用窗口再移除。
- **尚待确认问题**：用户 PD-06 逐格式选择（默认支持/可选扩展/移除；Q-P3）；DOCX 仅文档化限制还是立项位置感知改造（D-06）；空 target 导出语义（D-05）；HTML/TXT 等格式是否也进入可选层或保持内置；Review/Autofix 默认值（PD-05）与 Anki 去留（PD-09）；非 EPUB 的 UI/CLI 能力提示/错误码如何呈现（`optional_component_unavailable` 草案）。
- **关联**：Stage 3 候选 ADR-004/ADR-005（空 target/DOCX 相关，但其 D 项仍未决）、TD-08/17/20/21/33/34；PD-05/PD-06/PD-09；B5；[FEATURE_PRUNING_MATRIX.md](../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md)、[DEPENDENCY_REMOVAL_IMPACT.md](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md)、[OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) §5（非 EPUB/Review/Anki 行）与 §8。

### ADR-S4-09 术语库独立化：方案 A/B/C

- **编号**：ADR-S4-09
- **主题**：术语库是继续嵌入项目、成为独立模块化领域，还是独立服务
- **当前状态**：`PROPOSED`（推荐方案 B；用户决策点：是否采纳独立术语域与共享语义）
- **背景与证据**：
  - 现状嵌入：每项目一份术语库——File 为运行目录 `glossary.db`；SQLite/Desktop 为每项目 `state.sqlite3` 中的 `glossary`/`term_conflicts` 表；Web 为 PG 中带 `project_id` 的 `glossary`/`term_conflicts` 表（`packages/core/wenyi_core/glossary/store.py:50-80,247-338`；`apps/api/wenyi_api/db/schema.sql`；Stage 3 `TERMINOLOGY_SYSTEM.md` §2、`ER_DIAGRAM.md` §1/§2.1，`VERIFIED`）。
  - 直接依赖：`Storage` 协议暴露术语读写/冲突方法；`pipeline/translate/translation.py` 通过 `all_terms/upsert_term` 抽取写入；`steps/agents/glossary_extractor.py:28` 导入 `Storage` 并在 `:198` 调 `load_manifest`（Stage 3 `COUPLING_ANALYSIS.md` §1.2，`VERIFIED`）；`pipeline/review/review_rounds.py`、`pipeline/autofix/autofix_verification.py`、`pipeline/translate/glossary_notes.py` 直接调用 `GlossaryStore.terms_in`；`review_evidence`/`rendering` 等纯函数仍可保留（Stage 3 `TERMINOLOGY_SYSTEM.md` §5/§8）。
  - 缺口与债务：无通用跨项目复用/多语言分库；无术语变更历史（E-05）；`update_term` 语义 File 与 Web/SQLite 不一致（`TERMINOLOGY_SYSTEM.md` §2.4/§7，`VERIFIED` 差异）；`resolve_term` 与 `mark_conflicts_resolved` 非原子对（`glossary/resolver.py`，`VERIFIED` 接口形状）；抽取失败静默 `[]` 且 checkpoint（`steps/agents/glossary_extractor.py:118`；`translation.py:401,481,577`；TD-02/Q-02，`VERIFIED` 代码路径）；术语指纹/排序身份硬编码 `"ja"`/`"full"` 与插入序（`precision.py`、`review_workflow.py`；`glossary/store.py:424-433`；TD-25，`VERIFIED` 字面量/近似行）。
  - 需求方向与专项设计：目标形态明确“独立 glossary”，用户要求方案 B“模块独立 glossary domain，自有数据模型/存储 + 稳定接口 + M:N 项目关联”，但最终产品语义待批准。专项设计已细化（均为 `PROPOSED`，未批准）：[GLOSSARY_TARGET_ARCHITECTURE.md](../glossary/GLOSSARY_TARGET_ARCHITECTURE.md)（方案 B：独立 catalog + `GlossaryRepository/LinkRepository/SnapshotStore/PinStore/QueryService/ConflictService/PromptAdapter` + 只读快照消费）、[GLOSSARY_DATA_MODEL.md](../glossary/GLOSSARY_DATA_MODEL.md)（library/term/sense/alias/note_fact/audit/snapshot/conflict/link/override/migration 台账）、[GLOSSARY_MIGRATION_PLAN.md](../glossary/GLOSSARY_MIGRATION_PLAN.md)（`glossary.backend=legacy|shadow|library`、默认一项目一 legacy 库、影子窗口、反向导出与 Gate 0–4）。
- **备选方案**：
  - A：保持每项目内嵌术语表（现状），仅做局部修复（TD-02、历史表可选）；不满足“独立长期资产/多项目复用”。
  - B：模块化独立术语域（Glossary Domain）：独立 catalog（CLI `config.state_dir/glossary/catalog.sqlite3`、Desktop `<workspace>/glossary/catalog.sqlite3`、Web PG `glossary_*` 表；内容：`glossary_library/term/sense/alias/note_fact/audit_event/snapshot/conflict/project_link/project_override`），独立数据模型/存储/迁移/服务接口/端口；不依赖 pipeline/宿主；引擎/审阅/项目管理/宿主只通过稳定接口（端口）访问，消费方只读项目视图快照（任务 pin）；与项目通过 M:N 绑定关联（ADR-S4-10）；保留现有 `GlossaryTerm` 字段、匹配/渲染纯函数（原样保留为纯函数）与冲突不静默覆盖规则。
  - C：独立术语服务进程/外部应用（HTTP/独立数据库，跨工具共享，类似 TMS/术语平台）；仅在出现第二进程/多客户端并发直连需求时作为 B 的可选演进（B 的端口传输无关，可换适配器）。
- **支持与反对证据**：
  - 支持 B：直接对应产品方向；取消项目生命周期绑定（项目删除只删 link/override/pin，不删库）；解除术语与项目/存储/Pipeline 的耦合；单 catalog 事务可原子完成改术语+审计+冲突+快照；可本地运行（SQLite WAL/PG），不引入新进程/新服务；可逐模块迁移并保留兼容读/回退；GLOSSARY 专项设计给出可测试的验收场景（多库合并、任务 pin、删除库、备份恢复、legacy 逐字节渲染）。
  - 反对 B/支持 A 的理由：现状每项目内嵌让项目备份/删除天然包含术语，事务简单；拆出后需处理跨聚合一致性（快照不可变 + 显式版本校验 + 幂等）、绑定/删除/孤儿、缓存身份与迁移，工作量大；但这是产品方向要求且专项设计已给出影子/回退路径。
  - 支持 C 的理由：多个工具/项目共享术语最彻底；但违背“简单/个人本地优先”，增加部署/认证/同步/离线成本与单点故障；当前没有多工具共享需求证据，故不推荐。
- **推荐方案**：采用 B（与 GLOSSARY 专项设计一致）。步骤：①冻结公开 `GlossaryTerm`、匹配/渲染纯函数、现有冲突语义与 legacy 渲染字节格式；②按 GLOSSARY_DATA_MODEL/API 设计实现术语域自有模型、仓储/端口（`GlossaryRepository`、`GlossaryLinkRepository`、`GlossarySnapshotStore`、`GlossaryPinStore` 等）与 SQLite/PG 适配器；③把 `GlossaryStore` 变为 legacy 适配器（只读旧 `glossary.db`/旧表用于迁移与回退），`Storage` 术语方法保留为兼容门面并内部委托；`GlossaryExtractor`/`GlossaryNotes` 改为候选准入（propose_candidate），不再直接 `upsert_term`；翻译/标题/精度/Review/工作区只读固定快照（task pin）；④按 GLOSSARY_MIGRATION_PLAN 执行备份→dry-run→回填（默认一项目一 legacy 库、保序）→影子窗口（`glossary.backend=shadow`：读/写仍 legacy，后台同步器幂等同步 + 只读比对）→用户批准 cutover（`library`）→稳定期后另行清理；⑤再向项目/宿主开放 M:N 绑定、库管理与新界面（UI 在 B6）。**B 不自动批准共享/覆盖/标题自动入库语义**（见 ADR-S4-10/PD-07/Q-P6）。
- **影响范围**：`packages/core/wenyi_core/glossary/*`（及/或新子域包，命名由设计定稿）、`storage/{protocol,file,run_store,sqlite}.py`、`apps/api/wenyi_api/{storage_pg,adapters,db}`、`pipeline/translate/*`、`pipeline/review/review_rounds.py`、`pipeline/autofix/autofix_verification.py`、`pipeline/run/runtime.py`、`wenyi_backend/routers/glossary.py`、`wenyi_backend/execution/*`、`editing/*`（TermEdit/workspace 发布改为项目覆盖层/本地库，不再整表替换共享库）、CLI `commands/glossary.py`（新增库/link/import/export/conflicts/migrate 子命令）、Desktop `local_backend.py`/项目导入/备份、审阅/精度/术语缓存身份与 UI `features/glossary/*`、`GLOSSARY_API_AND_INTERFACE_DESIGN.md` 中的错误码/事件。
- **风险与回退**：术语数据丢失/重复/顺序变化会直接造成翻译质量与成本影响；旧术语表全程只读保留、先备份/演练、影子窗口零差异才 cutover、迁移期保序与 `render_legacy` 逐字节一致；cutover 前必须实现并演练反向导出工具 `export_project_views_to_legacy`，否则不得 cutover；回退 `glossary.backend=legacy` 并把 cutover 后 catalog 变更反向导出回 legacy（详见 GLOSSARY_MIGRATION_PLAN §8）；术语注入顺序/绑定/库 revision 变化必须进入缓存身份；冲突/语义统一可能改变 Web 与 File 现有行为（需用户知晓）；单 catalog 文件损坏影响所有库，需在线备份/完整性检查/导出。详见 [GLOSSARY_MIGRATION_PLAN.md](../glossary/GLOSSARY_MIGRATION_PLAN.md) 与风险计划。
- **尚待确认问题**：是否采纳 B 及独立 catalog 默认位置/备份纳入 Desktop 升级恢复（GLOSSARY_TARGET §9 开放问题 1）；库发布是人工显式还是每次提交自动、follow 跟随最新 release 还是最新 revision；项目覆盖是否允许 `replace/suppress/add`；跨库冲突默认优先级与裁定入口；标题翻译是否继续自动写入术语库（现状写入，改变需批准）；人工编辑语义统一；是否在未来考虑 C（当前不推荐，且需新需求）。
- **关联**：Stage 3 候选 ADR-008（缓存/JSON 身份相关）、TD-02/25；PD-07；B4（主）与 B2/B6；[TERMINOLOGY_SYSTEM.md](../../knowledge/translation/TERMINOLOGY_SYSTEM.md)、[EXTENSION_PROPOSALS.md](../feature-proposals/EXTENSION_PROPOSALS.md) E-05、[GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)、[GLOSSARY_TARGET_ARCHITECTURE.md](../glossary/GLOSSARY_TARGET_ARCHITECTURE.md)、[GLOSSARY_DATA_MODEL.md](../glossary/GLOSSARY_DATA_MODEL.md)、[GLOSSARY_MIGRATION_PLAN.md](../glossary/GLOSSARY_MIGRATION_PLAN.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN.md](../glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md)。

### ADR-S4-10 术语库—项目关联模型

- **编号**：ADR-S4-10
- **主题**：独立术语库与项目之间的关联语义（1:1 内嵌、M:N 绑定、或每项目快照）
- **当前状态**：`PROPOSED`（推荐：M:N 显式绑定 + 确定性合并视图 + 可选项目覆盖层；用户决策点：绑定/覆盖/冲突/删除语义）
- **背景与证据**：
  - 现状是隐式 1:1（每项目一份内嵌术语表，见 ADR-S4-09 证据；`packages/core/wenyi_core/glossary/store.py:50-80`；`TERMINOLOGY_SYSTEM.md` §2、§6，`VERIFIED`）。
  - 提示词与缓存依赖“完整有序术语表”：`render_glossary` 按传入顺序逐行渲染；`all_terms()` 按 rowid 插入序；审阅/精度指纹对 `[asdict(t) for t in terms]`（含顺序）哈希；`GlossaryNotes`/`terms_in` 按输入顺序（`glossary/store.py:424-433`；`glossary/rendering.py:14-37`；`pipeline/review/review_workflow.py:58-60`；Stage 3 `TERMINOLOGY_SYSTEM.md` §4/§5、`DATA_MODEL.md` §2.3，`VERIFIED`）。
  - 跨库合并若没有确定规则，会导致：同一 `source` 在不同库有不同 `target`、别名冲突、提示顺序漂移（缓存失效/费用）、审阅指纹失配、`canonical_term` 歧义（`review/evidence.py:125-145`；`TERMINOLOGY_SYSTEM.md` §4/§7，`VERIFIED` 逻辑）。现有冲突规则：同库内 `upsert_term` 保留旧 `target` 并写冲突（`glossary/store.py:338-401`，`VERIFIED`）；跨库尚无规则。
  - 工作区 `TermEdit`/基线发布可重排术语顺序（`storage/workspace._replace_terms`；`TERMINOLOGY_SYSTEM.md` §6/§7，`VERIFIED` 线索），独立域需定义等价行为或迁移策略。
  - 专项设计文档 [GLOSSARY_PROJECT_RELATIONSHIP.md](../glossary/GLOSSARY_PROJECT_RELATIONSHIP.md)、[GLOSSARY_DATA_MODEL.md](../glossary/GLOSSARY_DATA_MODEL.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN.md](../glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md) 已给出概念 schema 与验收场景（均为 `PROPOSED`）；本 ADR 定上层模型决策。
- **备选方案**：
  - A：保持 1:1（项目私有术语表；若做独立域也仅作为“项目内嵌库”实现，无共享/M:N）。
  - B：M:N：独立术语库 + 显式 `glossary_project_link`（`project_id`、`library_id`、`priority`（数值小者优先）、`enabled`、`pin_policy=follow|pinned`、可选 `pinned_snapshot_id`、`merge_policy=priority`、时间/来源）；项目可用 `glossary_project_override`（`replace`/`suppress`/`add`，不修改共享库、不影响其他项目）；项目视图合并结果冻结为不可变 `glossary_snapshot(kind='project_view')`；任务启动时把快照固定到项目工件 `glossary/pins/<task_id>.json`（`snapshot_id + digest + renderer_version`），运行期间只读该快照。
  - C：每项目引用库的某个 revision 的只读快照（copy-on-write/fork）：绑定即复制或冻结库版本，更新库后项目显式 pull。
- **支持与反对证据**：
  - 支持 B：实现“一次维护、多项目复用”（个人系列书/同一作者世界观的术语一致性）；显式绑定/优先级/覆盖与不可变快照让提示顺序与缓存身份可解释、可复现；运行中任务 pin 后库修改不影响当前任务（续跑一致），新任务见新快照；与 ADR-S4-09 方案 B、GLOSSARY 专项设计一致。
  - 支持 C 的理由：可复现性最好（项目结果可精确重放）；库更新不会意外改变项目行为/成本；但需要版本化库/revision 与显式同步/更新流程，用户操作更重；可与 B 组合（`pin_policy=follow|pinned` 即“跟随/锁定快照”）而非二选一。
  - 反对 A：不能跨项目复用，仍需独立域但失去主要收益；维持现状的每项目迁移/维护成本。
- **推荐方案**：采用 B。与 [GLOSSARY_PROJECT_RELATIONSHIP.md](../glossary/GLOSSARY_PROJECT_RELATIONSHIP.md) §2–§5 一致：**合并在快照构建时完成并冻结**，不在每次查询/每批翻译时动态合并（`build_project_view`：取 `enabled=1` 的 link 按 `(priority ASC, library_id ASC)` 排序 → 取各库 active 主行（默认 sense；`conflict` 术语保留确立 target 并带冲突标记；`candidate` 默认不入）→ 应用项目覆盖 `add`（末尾、按创建时间）/`suppress`（移除并记录）/`replace`（原位置替换）→ 同 `source_key` 先入（最高优先级）为主行，同 target 合并别名/笔记，不同 target 记 `glossary_snapshot_conflict` 与可选 `glossary_conflict(kind='cross_library')`（不丢弃）→ 按库优先级分块、块内库内 `position` 排序；相同 `inputs_digest` 复用快照）。默认一项目一 legacy 库+link（`priority=100`、`enabled=1`），按原插入序保序；`--consolidate` 合并到按语言对的默认库为显式可选、默认关闭。任务启动 pin 快照（`follow` 默认建议“最新已发布 library_release”，未发布过则在 attach 时生成首个 release；具体 `follow=release|latest` 产品语义待用户确认）；续跑沿用原 pin，显式 re-pin 才切换并记录事件；pin 指向缺失快照（如 catalog 恢复旧备份）报 `GlossarySnapshotMissing`，不静默改用最新。项目删除先幂等 `detach_all` 再删项目数据（库/快照/审计保留）；有 link 的库删除默认拒绝，`force=true` 才解除全部关联并写审计；库归档默认从新快照跳过、历史 pin 仍可读。工作区 `TermEdit` 在 `library` 模式改为项目覆盖层（add/replace/suppress），不再整表替换共享库；迁移期 `legacy` 保持现状、`shadow` 读/写 legacy + 后台幂等同步 + 只读影子比对（不静默双写）。
- **影响范围**：术语域数据模型/仓储/服务（`glossary_project_link`、`glossary_project_override`、`glossary_snapshot/snapshot_term/snapshot_conflict`、`glossary_migration_run/item` 等，详见 GLOSSARY_DATA_MODEL）；项目创建/导入/导出/删除与迁移；项目工件 `glossary/project.json`（CLI 稳定 `prj_…`）与 `glossary/pins/<task_id>.json`；引擎的术语读取（按 pin 快照而非实时 `all_terms()`）与缓存指纹（`precision.py`、`review_workflow.py`、`glossary/rendering.py`、`review/evidence.py`、`pipeline/translate/*`）；`editing` 的 `TermEdit` 发布与历史；Web/Desktop/CLI 术语 UI/API；备份顺序（先 catalog 含快照，再项目含 pin）。
- **风险与回退**：合并规则错误会同时影响翻译质量、审阅一致性与模型费用；绑定/库删除/快照清理会产生孤儿或缺失 pin；迁移期必须以“一项目一 legacy 库保序”+ 影子窗口零差异为切换条件，保留旧每项目术语表读路径；反向导出工具未实现并演练前不得 cutover（GLOSSARY_MIGRATION_PLAN §8）；`glossary.backend=legacy|shadow|library` 可回退；冲突策略改变需告知用户并保留旧语义回退；若 M:N 产品语义未批准，只完成库/兼容绑定基础设施，不开放多库绑定 UI。
- **尚待确认问题**：库是否按语言对/领域拆分（库携带 `source_lang`/`target_lang`，`auto` 允许；一个库混多语言对是否允许）；是否允许项目 `override` 的 `add` 及是否可晋升到共享库；跨库冲突默认优先级（数值小优先、`library_id` 决胜）与人工裁定入口；解除绑定/删除库/删除项目对数据的影响（当前建议：项目删除保留库；有 link 的库删除默认拒绝）；`follow` 指向最新 release 还是最新 revision（未发布过 release 的库自动生成首个 release）；库发布是人工显式还是自动；workspace `TermEdit` 在 M:N 下写哪个层；导出项目时是否携带库快照或只携带引用；标题翻译是否继续自动写入术语库。
- **关联**：Stage 3 候选 ADR-008；TD-02/25；PD-07；B4（主）与 B6；[TERMINOLOGY_SYSTEM.md](../../knowledge/translation/TERMINOLOGY_SYSTEM.md) §5/§7、[ER_DIAGRAM.md](../../knowledge/data-model/ER_DIAGRAM.md) §1–§2、[GLOSSARY_PROJECT_RELATIONSHIP.md](../glossary/GLOSSARY_PROJECT_RELATIONSHIP.md)、[GLOSSARY_DATA_MODEL.md](../glossary/GLOSSARY_DATA_MODEL.md)、[GLOSSARY_MIGRATION_PLAN.md](../glossary/GLOSSARY_MIGRATION_PLAN.md)、[GLOSSARY_TARGET_ARCHITECTURE.md](../glossary/GLOSSARY_TARGET_ARCHITECTURE.md)。

### ADR-S4-11 Provider 适配器重构

- **编号**：ADR-S4-11
- **主题**：Provider 层保留接口/指纹前提下的加固与重构
- **当前状态**：`PROPOSED`（推荐：保留公开 Provider 接口与路由/模型指纹；加固生命周期/预算/usage/错误本体，隔离适配器；不换 SDK 框架）
- **背景与证据**：
  - 现有分层：`LLMClient`（`packages/core/wenyi_core/llm/base.py:22`）、`ProviderAdapter`/`RequestContext`（`llm/transport.py:48-139`）、`RoutedLLMClient`（`llm/router.py:27`）、配置/路由/指纹（`llm/configuration.py`、`llm/routing.py:resolve_model`、`inference_snapshot`）、操作注册（`llm/operations.py`、`operation_names.py`）、Provider 注册表（`llm/registry.py:113-152`；`PROVIDERS` 10 项 + `FUNCTION_PROVIDER`）、限额（`llm/limits.py:RequestLimits`）、重试分类（`llm/retrying.py:retry_reason`/`is_resumable_provider_interrupt`/`provider_retry`）、用量（`llm/usage.py` schema v3）、脱敏（`llm/credentials.py`、`llm/errors.py`）；Stage 3 `PROVIDER_LAYER.md` §1–§9（`VERIFIED` 结构）。
  - 需加固的问题：① usage 协调器共享 client 双计/异常窗口（`pipeline/run/runtime_usage.py:31-74`；TD-03/Q-01，`INFERRED`）；② JSON 输出策略不一致：翻译/润色/术语抽取等走 loose `parse_json_loose`，Review/Fixer/历史对齐走 strict+safe（`steps/agents/glossary_extractor.py:118,227-233` 等；TD-24）；③ OpenAI 兼容底层在 JSON 模式追加 `"Output must be valid json."` 到消息，但不进 `PolicyPlan`/提示身份（`llm/providers/_openai_compatible.py:base_request_kwargs`；Stage 3 `PROVIDER_LAYER.md` §8、TD-25，`INFERRED` 身份/缓存不一致）；④ 错误文本泄漏面：`runner.py` 把 `str(error)` 写入 `pipeline_error`/WS error，标题/Review/fixer/autofix 记录 `repr(error)`/`str(error)`（TD-28；`SECURITY_REVIEW.md` §9，`VERIFIED` 路径、泄漏 `INFERRED`）；⑤ 推理 token 与 `max_tokens`/usage 的关系仅部分映射，`max_tokens` 是否包含推理 token 随 provider 未知（`PROVIDER_LAYER.md` §7/Q-15/Q-16，`UNKNOWN`）；⑥ 通用层按异常类名/`httpx` 类型分类，SDK 升级敏感（`INFERRED`，`PROVIDER_LAYER.md` §8）；⑦ 重试/限流等待不释放上游任务锁/槽位，长尾风险（`PERFORMANCE_REVIEW.md` §3.2，`INFERRED`）。
  - 专项设计与审计（`VERIFIED` 机制，建议 `PROPOSED`）：[PROVIDER_LAYER_REDESIGN.md](../refactoring/PROVIDER_LAYER_REDESIGN.md) 结论为“**契约加厚 + 适配器薄化**的增量重构，而非重写所有 provider”：`_request -> str` 过薄（P-04），finish_reason/usage/reasoning/完整性/错误分类/重试堆在通用层或 adapter；新增 `ProviderManifest`（注册表单一来源）、`ProviderCapabilities`（json_modes/streaming/reasoning/output_limit_policy/usage_fields，`UNKNOWN` 为合法值）、`TokenBudget`、`SingleAttemptTransport.invoke() -> RawResponse`、`ResponseNormalizer`、`ErrorClassifier`（category→retryable/resumable/safe_message 单一定义）、`RetryPolicy`、`CancelToken`、`UsageSink/AttemptRecord`（`call_id` 幂等）、`WireTransform`（带 id/版本、默认与现 `base_request_kwargs`/Gemini 合并逐字节一致，记录 `prompt_digest`）；`fingerprint` 输入/字段顺序/规范化在阶段 1 不变；`adapter_protocol` 仅在行为语义变化时递增并单独评估缓存失效；新 executor 与旧 `RoutedLLMClient` 并存（开关草案 `provider_core_v2`），同一 fake/录制夹具双跑差异为零才切换。[REQUEST_RESPONSE_LIFECYCLE_AUDIT.md](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md) §3/§4 提供 C-01…C-14 缺口与 `CallEnvelope`/`AttemptRecord`/`Completion` 草案。
- **备选方案**：
  - A：只在现有文件上做最小补丁（错误脱敏/usage 修正/JSON 策略）——不做结构化加固。
  - B：**契约加厚 + 适配器薄化**：保留 `LLMClient`/`RoutedLLMClient`/`ProviderAdapter`/路由/指纹/注册表等公开契约与默认行为；内部按专项设计引入 `ProviderManifest`、`ProviderCapabilities`、`TokenBudget`、`SingleAttemptTransport`（单次 `invoke`，不做重试/不记账/不解析错误文本）、`ResponseNormalizer`、`ErrorClassifier`、`RetryPolicy`、`CancelToken`、`AttemptRecord/UsageSink`、`WireTransform`；重试/限额/取消/usage/错误投影收归一层，provider 差异留在薄适配器与归一化纯函数；旧 adapter 通过兼容壳逐步迁移。
  - C：重写为新一代 Provider 框架/更换 SDK 抽象（统一网关/自研 HTTP 客户端层），或改为外部网关服务。
- **支持与反对证据**：
  - 支持 B：风险点多为横切策略（usage/错误/身份/限额/完整性）不一致，可在现有结构上收敛；保留路由指纹与 provider 协议/适配器差异，阶段 1 不改指纹输入/不改 wire 字节，避免大范围缓存失效与行为变化；可增量旁路/双跑/按 kind 白名单切换并用 FakeClient/假 transport 测试，不调用真实模型；专项设计给出分阶段 Q0–Q4 与回滚。
  - 反对 B/支持 C 的理由：多 provider 适配代码重复与 SDK 差异可能长期存在；但重写会改变指纹/重试/usage/错误分类，成本高，且真实 provider 语义未经验证（G-09/Q-15/Q-16），不宜在未测基线前重写。
  - 反对 A：TD-03/24/25/28 会继续造成成本/隐私/缓存风险；没有统一的错误本体和 usage 基线，后续调度/协议重构难验证。
- **推荐方案**：采用 B，与 [PROVIDER_LAYER_REDESIGN.md](../refactoring/PROVIDER_LAYER_REDESIGN.md) §4/§7 对齐：Q0 契约文档+测试矩阵（不改行为）→ Q1 新模块旁路（`ProviderCapabilities`/`ErrorClassifier`/`WireTransform`，`provider_core_v2=False`）→ Q2 适配器改 `SingleAttemptTransport`（先 fake + 低风险 provider 白名单；旧 adapter 兼容壳继续暴露）→ Q3 `InvocationExecutor` 接管重试/限额/取消/AttemptRecord，`RoutedLLMClient` 内部委托、对外 API/事件名兼容（新增字段只增）→ Q4 全 provider 迁移后再评估是否递增 `adapter_protocol`/加入新指纹字段（需单独 ADR 与缓存失效评估）。业务优先项仍包括：usage 协调器边界/持久基线（B1，ADR-S4-01/13）、错误安全摘要（B1，TD-28）、JSON 修复策略表与 Provider 层 JSON 指令身份（需用户接受语义/缓存影响）。**保留**已配置路线的 `fingerprint`/`model_identity`/`provider_identity` 不变；`WireTransform` 默认与现状逐字节一致（含 json_mode 有/无 system/user 已含 "json" 分支）；`transform_ids` 先只记录事件/AttemptRecord，不立即加入 `PolicyPlan` 指纹，后续加入作为独立 cache identity 版本（TD-25）。
- **影响范围**：`packages/core/wenyi_core/llm/*`（base/transport/router/routing/configuration/operations/registry/limits/retrying/usage/errors/credentials/json_parser/connectivity/providers/*）、`pipeline/run/runtime_usage.py`、`steps/agents/base.py` 及各 agent 的 JSON 解析/错误记录、`packages/core/tests/test_llm*`、`test_usage.py`、`test_routing_resume.py`、`test_prompt_cache_prefix.py`、`test_llm_streaming.py`、`test_provider_errors.py`、`docs/reference/configuration.md`/`docs/zh/...`（若配置说明变化）、`docs/development/web.md` 等（若说明变化）。
- **风险与回退**：错误分类/重试变化会影响成本与恢复（可重试错误变不可重试或反之；Gemini `SAFETY/BLOCK` 的 `RuntimeError` 被带默认值 agent 吸收的问题需按统一 ErrorCategory 修正并测试）；usage 账本修复不能丢账（AttemptRecord 的 usage 缺失/截断/失败路径必须显式 `usage_reported=false`，截断/空/安全拦截保留已到账 usage）；JSON 策略变严可能增加失败/重试；指纹变化会使缓存/审阅/精度失效并产生费用；provider 层指令身份变化亦可能影响缓存；取消在途 HTTP 仍只能等 SDK timeout/剩余 deadline，最坏延迟记 `cancel_latency_bound`。回退：新 executor 与旧 `RoutedLLMClient` 按 `provider_core_v2`/kind 白名单并存；Q1 旁路可移除；未迁移 provider 保留旧路径；旧事件名持续发出；账本只增不减，旧数据可读；对真实 provider 行为的结论必须来自用户授权的离线文档/授权调用，不凭猜测修改。
- **尚待确认问题**：长期支持哪些 provider（PD-08；是否把 `google-genai` 等移为可选 extra、是否剥离 `function` provider 与 SDK/ADR-S4-07 一起决定）；`Output must be valid json.` 是否纳入统一请求身份/是否接受缓存失效（或先只记录）；各任务允许的 JSON 修复等级（产品/质量取舍）；推理 token 是否/如何计入输出上限与预算（Q-15）；usage 缺失/截断时的记账规则（Q-16；含探活调用不计账是否继续，C-13）；`budget.max_requests` 现按传输尝试计数是否改名/拆分 `max_attempts` 与 `max_logical_calls`（C-10）；是否允许在 CI/评测中进行任何真实 Provider 调用（需用户明确批准预算与密钥）。
- **关联**：Stage 3 候选 ADR-003、ADR-008；TD-01/03/24/25/28；PD-08；B1/B3；[PROVIDER_LAYER.md](../../knowledge/providers/PROVIDER_LAYER.md)、[PROVIDER_LAYER_REDESIGN.md](../refactoring/PROVIDER_LAYER_REDESIGN.md)、[REQUEST_RESPONSE_LIFECYCLE_AUDIT.md](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)、[OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) §5（Provider 行/K4）。

### ADR-S4-12 前后端通信协议

- **编号**：ADR-S4-12
- **主题**：Web/Desktop 前端与后端的协议、类型生成、状态同步与错误契约
- **当前状态**：`PROPOSED`（推荐：契约硬化演进，不更换 HTTP/WS 传输；与 Web 去留/D-04 条件联动）
- **背景与证据**：
  - 共享 UI/宿主：`packages/ui/src` 提供页面/组件/平台契约；`apps/web`（fetch `/api`、Bearer token 存 `localStorage("wenyi_token")`）与 `apps/desktop/frontend`（loopback HTTP/WS、`window.__WENYI_DESKTOP__.token`、Tauri IPC）只做宿主适配（Stage 3 `FRONTEND_ARCHITECTURE.md` §1–§2/§5；`VERIFIED` 静态）。
  - 类型/契约：生成 `packages/shared-schema/src/api.d.ts`（53 path）与 `desktop.d.ts`（11 path），`api/client.ts` 手写 52 个方法，路径字符串无编译期校验；`api/types.ts` 用 `Required<>` 把输出字段视为必选但无运行时校验（`FRONTEND_ARCHITECTURE.md` §6.1/§12；`VERIFIED`）；Desktop 控制路由（`updates.py:152`、`routers/babeldoc_plugin.py:10` 附近）`include_in_schema=False` 使契约缺失，前端手写状态并匹配英文拒绝句（TD-29；`VERIFIED` 静态）。
  - 错误信封：`ApiError`（`code/message/request_id`）与 FastAPI `HTTPException`（`detail`）双轨；`error-codes.ts` 兼容两种；错误信息/摘要与 `X-Error-ID` 关联已有但映射不完整（`MAINTENANCE_REVIEW.md` §7，TD-28/29；`VERIFIED` 静态）。
  - 状态同步/失效：`useProjectProgress` WS 首帧 token、指数退避 500ms→5s、60s watchdog、`changedSnapshots(kind)` 固定映射（`packages/ui/src/lib/ws.ts`；`FRONTEND_ARCHITECTURE.md` §7，`VERIFIED`）；`snapshotKeys` 在 `projectQuery.ts:6`，`chapterIssues` 在 `ChapterProofreading.tsx:93` 使用但不在集合（TD-31；Q-13）；19 处 `refetchInterval` 分散；前后台 reconcile 与 `chapterWindow` 排除（`FRONTEND_ARCHITECTURE.md` §7/§11，`VERIFIED` 静态）。
  - 安全默认：Web 无 token 不鉴权、空 HMAC 密钥、Compose 发布 8000、CORS 默认 `*`（TD-01；`SECURITY_REVIEW.md` §2.1，`VERIFIED` 配置）；D-04 未决。
- **备选方案**：
  - A：保持现状，只修 `chapterIssues` 等具体 bug 与补测试。
  - B：契约硬化：保留 HTTP/WS 与现有端点；协议版本化/可加字段；从后端生成完整 TS 类型（含 Desktop 控制路由的 schema-only 生成，不暴露到主 OpenAPI）；稳定错误码 + 安全 message + 兼容 detail；`/capabilities` 改为从能力注册表派生（含 `available` 状态）并输出稳定错误码 `optional_component_unavailable`，UI/CLI 按能力显示/禁用可选组件入口而不是依赖静态格式清单；统一事件 envelope（项目/运行身份、单调序号或游标、重连对齐）；前端边界运行时校验；单一 query-key 工厂与事件→失效/轮询注册表；补齐 E2E 与打包 WebView 冒烟；auth/签名按 D-04 决定。
  - C：更换协议/传输（GraphQL/tRPC/gRPC-Web 或 WS-only 请求响应，或重写为另一个前端数据层）。
- **支持与反对证据**：
  - 支持 B：问题集中在契约生成缺口、分散失效表与错误双轨，不需要更换传输；可增量交付（先生成/错误码，再事件失效，再运行时校验）；保留现有前端状态库与平台契约（React Query + `PlatformServices`）；与调度/术语/存储批次解耦，便于回退。
  - 反对 B/支持 C 的理由：若 Web 最终被放弃或要大幅重塑 UI，投资新协议可能不划算；但当前无证据证明必须替换；C 会重写所有调用/测试/平台适配并增加框架锁定，成本/风险显著更高。
  - 反对 A：隐藏控制路由/英文句子匹配使重要错误（如 `update_backup_failed`）显示错误；`chapterIssues` 等失效漂移导致陈旧数据；双信封/无运行时校验让字段漂移成为运行时异常；这些是现实可维护性问题。
- **推荐方案**：采用 B，并把 `chapterIssues` 漏失效、Desktop 控制面 schema-only 生成与稳定错误码作为低争议先行项（B6.1）；事件失效/query-key 注册表统一由共享 UI 维护、两端复用；协议变更必须同步生成 schema 快照与 E2E；Web 是否保留、是否强制鉴权由 D-04/Q-P4 决定；若用户选择放弃 Web，则只维护 Desktop 所需契约并缩减范围，不进入无意义的协议大改。
- **影响范围**：`packages/ui/src/{api,lib,platform,features}/**`（含 `features/{project-create,export,settings,glossary}/**` 的能力/错误码/术语绑定 UI）、`packages/shared-schema/src/**`、`scripts/contract/**`、`packages/backend/wenyi_backend/{routers,schemas,errors,application,context,workers}/*`（`routers/configuration.py` 的能力派生、`routers/glossary.py` 的 Anki 懒加载/库 API）、`apps/api/wenyi_api/{main,adapters,telemetry}.py`、`apps/web/src/**`、`apps/desktop/frontend/src/**`、`apps/desktop/backend/wenyi_desktop/{updates,routers/*,schema_export}.py`、`packages/ui/tests/**`、`apps/*/tests/**`。
- **风险与回退**：协议/事件变化可能使旧缓存/旧客户端失配；通过可加字段、旧字段保留一个兼容窗口、事件序号/游标对账、版本协商与 E2E 漏斗降低；Desktop 控制面 schema-only 生成需防止误暴露到主 OpenAPI/契约测试（TD-29 既有约束）；运行时校验对已知旧字段需宽容。回退=协议版本开关、旧查询失效路径保留、schema 生成可回退到旧快照；不改变业务数据。
- **尚待确认问题**：Web 是否长期保留及 D-04 安全默认（Q-P4/PD-04）；Desktop 控制路由是纳入主 schema 还是 schema-only 独立生成；是否引入新的运行时校验库（当前 `zod` 等未使用，TD-34）或用手写轻量校验；前后端发布版本兼容窗口；是否需要离线/弱网专用事件游标协议；能力注册表的 `available` 四态（`available/installed/needs_config/disabled`，草案）与 HTTP 状态（建议 409/422，待 ADR/API 设计定稿）；可选组件缺失时 Web/Desktop/CLI 的 UI 降级文案与本地化。
- **关联**：Stage 3 候选 ADR-002（Web 鉴权/签名）、ADR-006（控制面/插件错误码）；TD-01/28/29/31/32/34/36；PD-04/PD-05/PD-06/PD-08/PD-10；B6（主）与 B1/B3/B4/B5；[FRONTEND_ARCHITECTURE.md](../../knowledge/frontend/FRONTEND_ARCHITECTURE.md)、[OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) §6–§7。

### ADR-S4-13 统一任务生命周期/状态机

- **编号**：ADR-S4-13
- **主题**：跨 Web/Desktop/CLI 的任务状态词表、转移、租约、幂等、取消与恢复
- **当前状态**：`PROPOSED`（推荐：共享纯状态机 + lease/epoch/fencing + 幂等键 + 协作取消 + 宿主适配；旧字段作兼容投影）
- **背景与证据**：
  - 状态分散且为字符串：`project.status` 实际值 `created/uploaded/parsing/preparing/paused/translating/pausing/reviewing/prepared/reviewed/done/error`（`packages/backend/wenyi_backend/schemas.py`、`ports/projects.py:RUNNING_PROJECT_STATUSES`、`job_service.TASK_STATUSES`；`STATE_MACHINE.md` §1，`VERIFIED` 值集合）；`job.status` 为 `queued/running/paused/interrupted/error/done`（`STATE_MACHINE.md` §2）；`export.status` 为 `pending/running/done/error/deleting`（`STATE_MACHINE.md` §3）；Review result 状态 `running/completed/interrupted/failed`、Autofix 三层状态、Precision 三层状态各自独立（`STATE_MACHINE.md` §5–§8，`VERIFIED` 字符串，无 DB CHECK）。
  - 同 jobs/exports 表：Web `apps/api/wenyi_api/db/schema.sql` 与 Desktop `local_backend.py:113-148`；PG `jobs.run_id/arq_job_id` 无 UNIQUE（按 `ORDER BY id DESC LIMIT 1`），Desktop 有 UNIQUE（Stage 3 `ER_DIAGRAM.md` §1/§3，`VERIFIED`）；Web/Desktop 在导出 admission（PG 去重 vs Desktop 新建）、恢复阈值（30s/2min vs 30s/120s）、Desktop workflow 无并发上限、导出取消 shield 与 job/export 发布语义上不一致（`TASK_SCHEDULING.md` §4–§5/§10，`VERIFIED` 常量/代码路径；后果 `INFERRED`）。
  - 回执/恢复：`execution/runner.py:execute` 在释放写锁前写 `{"workflow_outcome": ...}`（`runner.py:238-247`），`finish_catalog_job` 优先回执；恢复依赖 `updated_at` + 锁能否取得；无心跳表；长模型调用会让 job 显示 running 直到锁释放/恢复；暂停经 `request_pause`（queued→paused；running→项目 `pausing`，写者在检查点退出）；`run_steps` 阶段间释放锁（TD-10）；`exporting.run` 取消 shield（`exporting.py:122-131`；TD-14）。以上与 `STABILITY_REVIEW.md` R-01/R-03/R-05/R-06/R-14 对应。
  - 生命周期是 API/前端/数据库/恢复逻辑的共享契约：Stage 3 明确指出状态字符串跨后端/UI/查询使用，改词表需同时改 SQL/迁移/旧数据/UI（`STATE_MACHINE.md` §0，`VERIFIED`）。
- **备选方案**：
  - A：不改状态模型，保留各宿主状态机，只修具体缺陷/加测试（文档化现状）。
  - B：统一生命周期契约：以共享纯状态机定义 Job 的状态/转移/守卫（含 export 子类型/取消/暂停/恢复选择），以 lease（owner、epoch/fencing、心跳/过期）替代“纯时间阈值 + 能否取锁”的活性判定；幂等键/回执/提交协议统一；取消是协作式并定义安全点；旧 `project.status`/`job.status`/`export.status` 作为 API 兼容投影保留（由新状态派生或双写）；宿主执行器/队列（Arq、LocalRuntime、可选 CLI）只作为适配器。
  - C：引入通用工作流引擎（Temporal/Cadence/新调度服务）托管全部生命周期与重试。
- **支持与反对证据**：
  - 支持 B：状态/恢复/租约语义本就是跨宿主共享的领域规则，适合作为纯状态机 + 端口测试；不引入新基础设施；可直接修复 TD-03/10/13/14/26 与 Web/Desktop 漂移；保留现有 API 字段可为前端/旧数据提供兼容窗口；是 ADR-S4-02 的形式化基础。
  - 反对 B/支持 C 的理由：若未来多机/持久化长流程/复杂重试策略是刚需，Temporal 类引擎更完备；但当前 Web/Desktop 为单机/单服务部署，已有 PG/SQLite/OS 锁，新增引擎需要部署/运维/学习成本，且无法替代码消除存储/锁错误；暂不推荐。
  - 支持 A 的理由：改状态语义风险高（会触达 DB、API、UI、恢复），但保留分散逻辑会持续产生“同一状态不同含义/不同恢复结果”；且 B 已用兼容投影降低迁移风险。
- **推荐方案**：采用 B，与 [TASK_SCHEDULING_REDESIGN.md](../refactoring/TASK_SCHEDULING_REDESIGN.md) §3.2/§3.4/§6 对齐：先定稿并测试纯状态机，统一 Job 状态词表（草案）`queued → leased → running → pausing/paused、cancelling/cancelled、completed/failed`（`leased` 为已 claim 未开始执行，`cancelled` 需产品确认；`failed` 可由用户显式重试生成新 `run_id`；`paused` 续跑生成新 `run_id` 继承检查点；`completed/failed/cancelled` 终态），并给出与旧 API 值的映射（`done→completed`、`error→failed`、`interrupted→paused` 且保留 `terminal_reason`/旧字段作审计；`project.status` 作为派生兼容投影继续返回旧值集合）。每个转移是显式命令/守卫：`submit(idempotency_key)` 原子检查同 kind 活动作业并写 `queued`；`claim(job_id, owner, expected_epoch)` 仅允许 `queued→leased` 或过期租约接管（epoch+1）；`heartbeat` 续期 `lease_expires_at`；`complete/fail(epoch, receipt)` 带 epoch 条件更新，旧 epoch 写入一律无效；`request_pause/cancel` 只持久化意图并唤醒执行器；执行器在检查点（`progress()`/限额等待/重试等待/批次保存前等）响应并抛对应异常，supervisor 在宽限 `grace_seconds` 后强制终止并记 `forced_stop`（当前直接 kill，宽限为 PROPOSED）；`recover` 仅处理到期租约（有有效回执按回执；无回执→`paused` 可恢复或 `failed` 不可恢复；导出→`failed` + 私有目录清理）与 queued 超时且不在队列的任务。lease 判活依据必须包含“租约 token/epoch + 当前锁持有者”，不再只用 `updated_at` + 能否取锁；宁可让不可确认的任务进入可恢复的 `paused`，也不要自动双执行。取消不保证立即中断在途 HTTP（最坏等 SDK timeout/剩余 deadline），但必须释放/可回收 worker 槽位与临时产物（协作点+导出清理 sweep）。数据兼容：PG 新列可空/默认（草案迁移 v4）、Desktop catalog 只增 JSON 字段并 `user_version+1`（旧应用会拒绝打开新库，回滚窗口须在风险计划与发布说明中处理）；File/CLI 不强制 job 表/租约，保持“manifest/检查点跳过”与可选观测。
- **影响范围**：`packages/core/wenyi_core/storage/{locks,protocol}.py` 与锁/租约原语；`packages/backend/wenyi_backend/{job_service,project_service,ports,execution,workers}/**`；`apps/api/wenyi_api/{dal,adapters,storage_pg,db/migrations,queue,export_retention,workers}/**`；`apps/desktop/backend/wenyi_desktop/{local_runtime,local_backend}/**`；`packages/ui/src/features/{progress,export,review}/**` 与 API DTO/`packages/shared-schema`；`STATE_MACHINE.md` 类文档/测试。
- **风险与回退**：新状态/lease 语义若设计或实现有误会误杀长请求、造成重复执行、丢失取消或卡死；采用纯状态机单测 + 故障注入（崩溃点/时钟/租约过期/重复投递/并发写）+ 隔离 PG/SQLite 集成 + 真实验证；迁移期旧字段保留写/投影，可关闭新 lease 判定回到旧路径（但新表保留只读）；状态新增/更名只经显式迁移与兼容读取，不重写既有历史记录；保留旧 `workflow_outcome` 回执格式可读（`VERIFIED` 当前格式）。详见风险计划与测试策略。
- **尚待确认问题**：是否正式采纳 `queued/leased/running/pausing/paused/cancelling/cancelled/completed/failed` 词表与旧值映射（含 `cancelled` 在 UI 映射为 paused/error 的产品语义）；`pausing`/`cancelling` 是否持久化为独立状态（当前草案持久化）；`paused`/`failed` 的自动/手动重试策略（默认不自动重试）；`project.status` 是否继续作为公开 API 字段及其投影规则；lease TTL/心跳间隔（草案 5–10s）/过期阈值/`grace_seconds` 与长 provider 调用的关系；Desktop 全局与每存储并发上限/排队公平性；Rust `ADMISSION` 是否改为可取消许可队列（与 B7/原生性能配套）；是否允许自动重试永久性/非幂等任务（默认不）；Web 与 Desktop 统一程度（Q-P4）；Desktop catalog 升级/回滚窗口。
- **关联**：Stage 3 候选 ADR-002、ADR-003；TD-03/04/10/11/13/14/26/36；B1/B2/B3；[STATE_MACHINE.md](../../knowledge/data-model/STATE_MACHINE.md)、[TASK_SCHEDULING.md](../../knowledge/components/TASK_SCHEDULING.md)、[TASK_SCHEDULING_REDESIGN.md](../refactoring/TASK_SCHEDULING_REDESIGN.md) §3/§6–§8。

### ADR-S4-14 建立性能基准与持续回归

- **编号**：ADR-S4-14
- **主题**：性能基准、故障注入回归与持续门禁的建立（先测后改）
- **当前状态**：`PROPOSED`（推荐：固定合成夹具 + 确定性 Fake + 基线先行 + 分层门禁；不把未测数字当结论）
- **背景与证据**：
  - 当前没有任何实测性能基线：Stage 3 `PERFORMANCE_REVIEW.md` 明确未运行 benchmark/profiler/压力测试/真实服务/打包产物，未产出耗时/吞吐/RSS/CPU/用量数字（`UNKNOWN`）；静态热点包括 Rust `ADMISSION` 全局互斥 + EPUB 全量内存（`packages/core/rust/src/epub/workers.rs:7-10`；TD-18/Q-10）、导出快照+多层深拷贝（`storage/run_store.py:create_export_snapshot`、`formats/assemble/export_view.py`）、Desktop 无界 workflow（`local_runtime.py:242-263`；TD-13）、SQLite 每连接 `quick_check`（`storage/sqlite.py`；`local_backend.py:357`；TD-15/Q-08）、Web async 端点同步 DB/受理（`job_service.py:48,71`；`routers/export.py`；TD-36）、前端 19 处轮询 + WS 瞬时失效（TD-31）、BabelDOC/MinerU 整书内存（`UNKNOWN` 峰值）、publication/修订历史增长（TD-19）、LLM 重试/配额等待占锁（`PERFORMANCE_REVIEW.md` §3.2，`INFERRED`）。
  - 测试体系已有基础但缺性能/回归门禁：Python 静态 3,049 个 `def test_`（326 个 `.py`，303 个 `test_*.py`；Core 175 文件/2,152；`FakeClient` 约 636 处引用）、Rust Desktop 210 个 `#[test]`（2 ignored）、Web 56/Desktop 36 个 Playwright spec、共享 UI 9 个 Node 测试；前端性能用例 `proofreading-performance.ts` 仅在 `PLAYWRIGHT_PERF=1` 且为 mock/Vite dev；CI 覆盖率仅报告不设阈值；`Playwright` 缓存键 `1.63.0` 与依赖 `1.65.1` 不一致；E2E `retries:1`、集成 `--reruns 1` 可能掩盖 flake（Stage 3 `TESTING_AND_CI.md` §2/§6/§7，`VERIFIED` 静态配置，未运行）。
  - 集成缺口：真实 PG/Redis 测试在缺少 `WENYI_TEST_DATABASE_URL`/`WENYI_TEST_REDIS_URL` 时跳过；PG 锁/删除测试多用 fake；无“Rust 生成备份 → Python 恢复”的跨语言 fixture；真实打包 WebView/OS 无自动化验收（TD-09/TD-32/TD-07；`STABILITY_REVIEW.md` §8、`TESTING_AND_CI.md` §7.2，`VERIFIED` 静态；G-01/G-02/G-03）。
  - 已有性能测量建议但未执行：`PERFORMANCE_REVIEW.md` §8–§10 给出先建基线、固定夹具、分别记录环境/提交/夹具/并发/分位数、不混淆 mock 与真实服务、不伪造数字的原则（`VERIFIED` 规划文本）。Stage 3 Q-08（quick_check 耗时）、Q-10（原生串行/内存）等均为待验证。Stage 4 [DATABASE_BLOCKING_AND_ACCESS_AUDIT.md](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md) §8 追加 Q-DB-01…Q-DB-15 静态嫌疑（`quick_check`、Desktop 并发资源、PG 池/事件循环、`project_write` 跨 `await enqueue`、整章写放大/WAL、两阶段账本每批开销、PG session 锁不可取消、事务锁竞争、启动迁移/重建、SQLite `synchronous=FULL` 延迟、历史时间排序、`list_terms_page` 扫描、跨端语义漂移、导出清理、长 workflow 占 PG 专用连接），全部未测量；[OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) §10 还要求先记录 D0 导入副作用/依赖闭包/产物基线（`import wenyi_core`/`formats.documents`/`writer` 是否加载 PDF/BabelDOC 模块、依赖与包体大小）再谈裁剪收益。
- **备选方案**：
  - A：不建立专门基准/门禁，继续以功能测试和人工观察为主。
  - B：建立固定、可重复、分层的基准与回归体系：合成夹具（小/中/大 EPUB、多图/多章、项目数 10/100/1000、可选 PDF 夹具）+ FakeClient/Fake HTTP 服务 + 隔离 PG/Redis；先采当前基线（B0），再对优化/重构做前后对比；B0–B6 以功能/故障注入/契约门禁为主，性能门禁先报告、后在高价值路径（B7 或稳定 runner）设为非阻断/阻断阈值（阶段可配置）；覆盖关键指标并记录原始数据。
  - C：立即在本地/CI 引入硬阈值与全量压力测试/真实服务/真实模型性能回归。
- **支持与反对证据**：
  - 支持 B：现有性能结论全是静态推断，没有基线就无法证明优化收益/无退化，也无法给 TD-18/19/13/15 等排序；固定夹具+Fake 可在无网络/无密钥环境下运行；先记录后阻断可避免噪声/环境差异造成假失败（TD-32 已有 flake 掩盖问题）；与批次门禁结合可防止重构悄悄增加成本（如提示膨胀、双写开销、轮询峰值）。
  - 反对 B/支持 C 的理由：硬阈值/全量压力测试看起来更严格；但当前无硬件基线、CI 共享 runner 噪声大、真实模型/服务需费用与授权，过早设阈值容易制造 flake/误报；应先测基线再定阈值。
  - 反对 A：没有基准就只能靠主观判断，“优化”可能变慢或增加内存；TD-18/19/15 等长期积压且无数据支撑优先级。
- **推荐方案**：采用 B。范围：①固定夹具与确定性环境（见 [TESTING_AND_BENCHMARK_STRATEGY.md](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)）；②核心指标：请求/操作时延 p50/p95（必要时 p99）、每批额外开销（计划/序列化/对齐/flush）、重试率与等待、token/用量与缓存命中（Fake 记录/已报告 usage，不伪称真实费用）、SQLite/PG 锁等待/事务耗时/查询次数、大项目加载/列表时间（10/100/1000 项目）、RSS/峰值内存、EPUB（及可选 DOCX/PDF）导出耗时/临时空间、payload 大小（prompt/artifact/WS/HTTP）、队列/恢复/租约耗时；③记录模板：commit、环境、夹具哈希、冷/热、并发、迭代次数、原始分位数、是否 mock/真实、异常/跳过；④门禁：先“报告 + 同环境对比”，在专用 runner/夜间稳定后逐步对少量关键指标设容差阈值（例如 p95/内存退化超过约定百分比阻断，具体阈值基线后定，不在本文件中虚构数字）；⑤每次基准结果落文档/报告，未运行必须写“未运行”。
- **影响范围**：新增基准/夹具/故障注入脚本与测试支持（`scripts/bench/*`、`packages/core/tests/s4_support/*` 等，最终位置见测试策略）；CI（`.github/workflows/tests.yml` 等）增加可选/定时性能 job 与 flake 记录；`benchmark` 报告；可能影响 `storage/*`/`formats/*`/前端性能测试的观测点与接口；不改变业务行为。
- **风险与回退**：基准噪声/环境漂移、夹具不具代表性、把 Fake 指标当真实服务结论、性能门禁造成 PR 阻塞/flake；缓解：固定硬件或归一化/多次测量/中位数+p95、标记 mock vs 真实、先在报告模式运行、允许有理由的例外并留记录；回退=性能门禁降级为报告、保留原始数据；修复性优化一旦导致回归按批次回退。
- **尚待确认问题**：可用的专用/隔离 runners 与硬件基线；性能门禁的阈值/容差/阻断阶段；是否允许（以及预算/密钥）开展任何真实 Provider/服务性能测量（默认禁止，需单独授权）；基准结果存放位置与保留周期；是否将性能 job 设为夜间/发布前必跑。
- **关联**：TD-09/13/14/15/18/19/32；Q-08、Q-10、Q-11、Q-14、Q-15、Q-16；Q-DB-01…Q-DB-15；B0（基线）与 B7（门禁）；[PERFORMANCE_REVIEW.md](../../audit/performance/PERFORMANCE_REVIEW.md)、[DATABASE_BLOCKING_AND_ACCESS_AUDIT.md](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md) §8–§9、[TESTING_AND_CI.md](../../knowledge/engineering/TESTING_AND_CI.md)、[TESTING_AND_BENCHMARK_STRATEGY.md](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md) §10。

---

## 5. 跨 ADR 的一致性检查与未决问题汇总

- **一致性约束**：①ADRs 不改变用户未批准的产品范围（PDF/BabelDOC/SDK/Web/非 EPUB 移动/删除均需用户决定）；②ADR-S4-03（访问层）与 ADR-S4-04（引擎类型）相互独立，可只批准前者而保持“不换引擎”；③ADR-S4-01（Route B）与 ADR-S4-02/03/11/13（可靠性与边界）相互支撑，重写不在普通批次内；④ADR-S4-09/10（术语独立域/M:N）必须以字节/顺序/缓存身份兼容迁移为前提；⑤ADR-S4-12（协议）依赖 D-04 与 Web 去留，但 Desktop 控制面错误码/schema-only 生成可独立先行；⑥ADR-S4-14（基准）是所有性能相关决策（尤其原生并发/内存、存储 quick_check、重试）的前置，不是可选项。
- **全局待用户确认**：D-01…D-12（见 `DECISIONS_AND_OPEN_QUESTIONS.md`，均待定）；Q-P1…Q-P14（见 [TARGET_ARCHITECTURE.md](../../knowledge/architecture/TARGET_ARCHITECTURE.md) §11；对应产品架构审计 PD-01…PD-10：PDF/BabelDOC/SDK/非 EPUB/Web/Review 默认值/Provider 集合/Anki/发布渠道）；各 ADR 的“尚待确认问题”。本文件不包含任何 `APPROVED` 项。
- **与 Stage 4 兄弟文档的接口**：批次依赖/顺序见 [REFACTORING_BATCHES.md](../implementation-roadmap/REFACTORING_BATCHES.md)；风险/回滚/备份见 [RISK_AND_ROLLBACK_PLAN.md](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)；测试/基准方法与门禁见 [TESTING_AND_BENCHMARK_STRATEGY.md](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)；总纲见 [MASTER_REFACTORING_PLAN.md](../refactoring/MASTER_REFACTORING_PLAN.md)，核心可靠性/调度/Provider/重写可行性见 [TASK_SCHEDULING_REDESIGN.md](../refactoring/TASK_SCHEDULING_REDESIGN.md)、[PROVIDER_LAYER_REDESIGN.md](../refactoring/PROVIDER_LAYER_REDESIGN.md)、[TRANSLATION_REWRITE_FEASIBILITY.md](../refactoring/TRANSLATION_REWRITE_FEASIBILITY.md)；数据库/裁剪/术语审计与设计见 `../../audit/{database,feature-pruning,glossary}/*` 与 `../glossary/*`；最终报告见 [STAGE4_EXECUTIVE_SUMMARY.md](../../reports/stage4/STAGE4_EXECUTIVE_SUMMARY.md)、[TECHNICAL_DECISIONS.md](../../reports/stage4/TECHNICAL_DECISIONS.md)、[IMPLEMENTATION_ROADMAP.md](../../reports/stage4/IMPLEMENTATION_ROADMAP.md)、[UNRESOLVED_QUESTIONS.md](../../reports/stage4/UNRESOLVED_QUESTIONS.md)、[VALIDATION_REPORT.md](../../reports/stage4/VALIDATION_REPORT.md)、[DOCUMENTATION_INDEX.md](../../reports/stage4/DOCUMENTATION_INDEX.md)。

## 6. 证据与限制声明（本文件）

- **事实（`VERIFIED`，静态）**：本文件引用的路径、符号、行号、常量、状态值/配置事实来自基线 `f85d2229` 的源码读取与 Stage 3 知识库/审计交叉核对（`maintenance/knowledge/**`、`maintenance/audit/**`、`maintenance/reports/stage2/**`、`maintenance/reports/stage3/**`）；未运行任何测试、构建、服务或真实模型。
- **推断（`INFERRED`）**：各项缺陷的运行期可达性、性能/内存影响、迁移成本与收益排序；需按测试策略在隔离/临时/假服务环境中确认后再实施。
- **未知（`UNKNOWN`）**：真实 Provider/Reasoning token/用量行为、真实 PG/Redis/Arq 并发与恢复、真实打包 WebView/OS 行为、用户对 PDF/BabelDOC/SDK/Web/非 EPUB/术语共享的真实使用与偏好、上游插件/发布现状、各基准数值。
- **冲突（`CONFLICTING`）**：现有空 target 导出回退（TD-17）、DOCX 保真/能力边界（TD-08）、Web 鉴权/签名默认（TD-01）、最小 macOS 版本（TD-33）、Desktop 凭据 reveal 与 token 暴露面（TD-27）、插件清单信任与默认上游更新源（TD-05/06）、JSON loose/strict 策略（TD-24）；均保持开放由用户决定，本文件不擅自裁定。
