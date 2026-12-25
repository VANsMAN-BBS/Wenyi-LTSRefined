# Stage 4 技术决策摘要（TECHNICAL_DECISIONS）

> 状态：Stage 4 最终报告（架构决策摘要；本阶段未修改业务代码/配置/依赖/DB/测试，未运行测试/外部服务）
> 基线：`main` @ `f85d2229c37d711279e8842bca492f32453d5e64`（2026-12-25）
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；**全部 ADR 状态为 `PROPOSED` 或 `CONDITIONAL_PROPOSED`，没有任何一项是 `APPROVED` / `ACCEPTED`**
> 权威全文：[ARCHITECTURE_DECISION_RECORDS.md](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)（每条含背景/证据/正反证据/影响/风险回退/待确认问题）；总纲见 [MASTER_REFACTORING_PLAN.md](../../planning/refactoring/MASTER_REFACTORING_PLAN.md)

本文件用于快速审阅 14 项必须记录的决策；详细论证与源码行号以 ADR 全文和各专项文档为准。未获用户明确批准前，任何 Agent/PR 不得把这些建议写成既定事实、据此删功能或开始大规模替换。

---

## 1. 决策总表（ADR-S4-01…14）

| ADR | 主题 | 当前状态 | 推荐（未批准） | 主要反对/风险 | 需你确认 |
| --- | --- | --- | --- | --- | --- |
| ADR-S4-01 | 保留/重写翻译核心 | `PROPOSED` | **Route B 有界重构**：保留公开模型/格式/Prompt/数据兼容；按模块替换编排、协调、事务、账本；整书重写仅门禁触发、独立程序 G | 过渡期双实现/开关长期残留；局部替换可能遇到共享内部状态；若真实运行证据证明 B 不可行才评估 C | 是否接受 Route B 与门禁条件/预算；是否允许未来按门禁申请 G |
| ADR-S4-02 | 重写任务调度 | `PROPOSED` | 在现有宿主内**分阶段替换生命周期/所有权**：共享纯状态机 + `JobStore/JobRunner/LeaseRecoverer` + lease/epoch/fencing + 幂等键 + 取消/暂停意图 + Desktop 配额；复用 Arq/LocalRuntime/子进程；不新增框架 | 租约误判活任务/长调用、Desktop catalog `user_version+1` 旧应用拒绝打开、状态投影漂移；需真实 PG/SQLite 与故障注入 | 统一状态词表/lease/恢复/取消语义；默认参数由基准定值；Web/Desktop 范围 |
| ADR-S4-03 | 重新设计数据库访问层 | `PROPOSED` | 宽 `Storage` 拆为**能力端口 + 仓储/工作单元 + ReviewRunStore 端口化 + 三后端共享契约测试**；保留旧 `Storage`/façade 兼容窗口；`PIPELINE_FORMAT_IMPORTS`/路径清单只减不增 | 端口迁移周期长、三后端语义差异暴露（File 无回滚 vs SQLite savepoint/PG）；领域代码可能仍依赖路径；先契约后实现 | 端口划分/迁移节奏；是否接受临时双轨与旧 façade 窗口 |
| ADR-S4-04 | 调整数据库类型/存储架构 | `PROPOSED` | **现在不换引擎**：SQLite 本地/Desktop、PostgreSQL Web、File 作 CLI 轻量后端；Redis/Arq 仅 Web 可选；CLI 是否迁 SQLite 留后续决定 | 维持三后端长期成本；若未来放弃某宿主/统一存储可简化，但属于产品决策；性能优化须先基准 | 是否确认“不换引擎”；是否/何时统一本地存储、Web 是否保留 |
| ADR-S4-05 | 保留 PDF 支持 | `CONDITIONAL_PROPOSED` | **以可选隔离组件保留** PDF/MinerU（不进 EPUB 最小核心/默认依赖）；不删除；去留与默认启用由用户决定 | 外部 MinerU API/密钥/隐私面与 Python/Rust 代码维护；隔离不彻底会继续污染导入；删除会破坏已有 PDF 项目重解析 | PDF 是否保留、默认启用/extras/完全不支持（PD-01） |
| ADR-S4-06 | 保留 BabelDOC | `CONDITIONAL_PROPOSED` | 保留为**可选外部 AGPL HTTP bridge**，显式启用、进程隔离；Desktop 插件按固定可信版本/清单签名加固，禁止将 AGPL 引入主仓；去留由用户决定 | 插件从上游下载未签名清单（TD-05）供应链风险；双缓存布局（TD-16）；外部进程/兼容矩阵维护 | 是否保留 BabelDOC/插件；自动 latest 还是固定版本/签名（PD-02/D-09） |
| ADR-S4-07 | 裁剪 SDK / 第三方开发接口 | `CONDITIONAL_PROPOSED` | **先冻结并分层**公开 `wenyi_core` façade（`__all__`/`_EXPORTS`）、`Engine/Project/BookWorkflow`、SDK 文档与第三方承诺；不拆包、不移模块路径；是否收缩/移除由用户决定（内部 `pipeline` 依赖公开名称） | 公开 SDK 与内部 `pipeline`/测试/文档高度耦合；移除会牵连架构测试与 SDK 示例；保留则承担对外兼容 | SDK 是否长期产品能力、保留/冻结范围（PD-03） |
| ADR-S4-08 | 隔离非 EPUB 功能 | `CONDITIONAL_PROPOSED` | EPUB 为一等核心；DOCX/HTML/FB2/TXT/MD 作为**可选隔离格式适配器**（能力注册表/懒加载/类型化不可用错误）；不先删除；保留共享 `markup/text/bs4/html5ever`；DOCX 保真/空 target 语义待 D-05/D-06 | 删除共享层会破坏 EPUB 间接功能；Rust 单 cdylib 不会因删格式自动缩小；格式分发/错误/UI 必须同步；格式去留是用户产品决定 | 非 EPUB 格式支持范围与默认装配；D-05/D-06（PD-06） |
| ADR-S4-09 | 术语库独立化方案 A/B/C | `PROPOSED` | **方案 B**：现有代码库内独立术语域 + 自有 catalog 存储（CLI/Desktop SQLite、Web PG `glossary_*`）+ 稳定端口；模块化单体，不引入微服务/新进程/新 DB | 术语域迁移高风险（丢术语/顺序/冲突/备注/指纹变化）；单 catalog 文件损坏影响所有库（需备份/校验/导出）；三适配器成本 | 是否采纳方案 B；共享/覆盖/多义/历史/标题入库等产品语义（PD-07/Q-P6） |
| ADR-S4-10 | 术语库—项目关联模型 | `PROPOSED` | **M:N 显式绑定** `glossary_project_link`（PK `(project_id, library_id)`、`priority` 小者优先、`enabled`、`pin_policy=follow|pinned`、`pinned_snapshot_id`）+ `glossary_project_override`（`replace/suppress/add`）+ 不可变 `project_view` 快照 + task pin | 合并/覆盖规则改变翻译提示/质量/成本；任务 pin 缺失/陈旧；删除项目/库/解绑/孤儿 link；UI 复杂化；无共享语义时不应开放多库 UI | 绑定/覆盖/冲突裁定/删除语义/是否按语言对或多库共享 |
| ADR-S4-11 | Provider 适配器重构 | `PROPOSED` | 保留 `LLMClient`/`ProviderAdapter`/事件名/路由/模型指纹输入与默认 wire 字节；加固为 `ProviderManifest/Capabilities/TokenBudget/SingleAttemptTransport/ResponseNormalizer/ErrorClassifier/WireTransform/AttemptRecord`；单层重试、可取消、usage 先记录/幂等、安全错误投影；逐 provider 白名单切换 | 默认 wire/指纹若误变会致缓存/精度/索引失效；推理/可见 token 语义 `UNKNOWN`；Retry-After/取消/usage 缺失真实行为未知；额外契约层可能变复杂 | 支持哪些 provider；推理 token/预算口径；JSON 修复策略/探活是否计费（PD-08/Q-15/Q-16） |
| ADR-S4-12 | 前后端通信协议 | `PROPOSED` | **不更换传输/状态库**：契约硬化（稳定错误码/安全 message、Desktop 隐藏控制路由 schema 生成 TS、运行时边界校验、版本化事件 envelope、统一“事件→失效注册表”与类型化 query key、清理旧键）；旧字段至少保留一个兼容窗口 | 旧客户端/缓存失配、WS 重连/游标语义、query 失效回归引发陈旧视图/请求风暴；前端大改风险；Desktop 控制面暴露/生成复杂度 | Web 是否保留/D-04；协议版本与兼容窗口；Desktop schema 暴露方式 |
| ADR-S4-13 | 统一任务生命周期/状态机 | `PROPOSED` | 共享纯状态机 `queued/leased/running/pausing/paused/cancelling/cancelled/completed/failed`（旧 `done/error/interrupted` 映射投影）+ lease TTL/epoch/fencing + 幂等提交键 + 取消宽限 `grace_seconds` + 心跳/恢复；宿主只是执行适配器 | 长模型调用可能被误判过期（心跳由执行器/子进程 supervisor 负责）；旧 API/DB 兼容窗口；Desktop catalog 升级不可回退；状态词变化牵动 UI/测试 | 是否接受新状态词/取消暂停语义/默认 lease/heartbeat/恢复/宽限参数；File/CLI 是否无 job 表 |
| ADR-S4-14 | 建立性能基准与持续回归 | `PROPOSED` | **先基线后优化**：B0 固定合成夹具、FakeClient/假服务、故障注入、环境指纹、持续基准脚本；维度含延迟 p50/p95、重试/usage、锁/pool 等待、查询数、RSS/进程/线程、导出/加载、前端请求峰值、打包产物；先报告后门禁，阈值/容差由用户按 B0 结果批准 | 基准噪声/环境差异导致误判、CI 时间与资源成本；不能伪造/用旧数字；无基线就优化会误伤 | 指标/阈值/CI 资源/是否接受分阶段门禁 |

---

## 2. 关键取舍与“为什么不是更激进方案”

1. **为什么保留翻译核心而不整体重写**：故障集中在校验/锁/协调/事务/账本/边界契约，而公开模型/格式回填/Prompt 字节/缓存指纹是受 `AGENTS.md`、约 3,049 个静态 Python 测试函数与真实用户数据约束的兼容资产（静态计数、未运行）；整体重写会同时作废这些资产并引入未验证的新风险（详见 [TRANSLATION_REWRITE_FEASIBILITY.md](../../planning/refactoring/TRANSLATION_REWRITE_FEASIBILITY.md) §3–§6）。整书重写不是永远禁止：G 程序有明确触发证据（T-1…T-6）和 G0–G4 门禁。
2. **为什么调度不换引擎**：Web 已有 Arq/子进程/锁，Desktop 已有 LocalRuntime/工作进程；主要缺口是**契约**（状态/租约/取消/恢复/幂等）而非队列不可用；新增 Temporal/独立调度服务会增加部署/迁移成本且仍需修同样契约（[TASK_SCHEDULING_REDESIGN.md](../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md) §4）。
3. **为什么不换数据库**：SQLite 本地/Desktop、PG Web、File CLI 的职责分工与现有用户数据/备份/权限/迁移工具绑定；先做访问层端口/契约/基准；是否统一本地存储是独立产品决策（ADR-S4-04）。
4. **为什么术语库选 B 而不是 C**：单用户本地优先，独立领域模型+catalog+端口已满足生命周期隔离/M:N/迁移/回退；独立服务进程会在离线/打包/升级/失败面增加运维负担，若未来真正需要跨进程再沿端口边界演进（[GLOSSARY_TARGET_ARCHITECTURE.md](../../planning/glossary/GLOSSARY_TARGET_ARCHITECTURE.md) §2）。
5. **为什么裁剪先隔离而非删除**：共享层与间接依赖（`markup`/Rust 单 cdylib/PyInstaller 收集/静态 `/capabilities`/格式测试）以及已有用户项目/PDF/DOCX/工作流决定了删除必须基于产品决策与断言迁移；直接删模块既可能破坏 EPUB 也会给出虚假的“瘦身”收益（[DEPENDENCY_REMOVAL_IMPACT.md](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md)）。

---

## 3. 决策对 Stage 4 路线/批次的约束

- 14 项 ADR 与 [REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md) 各批次（B0–B7，G 门禁程序）对应；每个条件子项在获批前不得启动。尚未满足的前置：**G0 基线可运行**（隔离环境实际跑通 Core/前端 E2E/隔离 PG·Redis）、**G1 缺陷复现**（Q-01/02/05）、**G2 契约冻结**（提示词/wire/缓存 golden、三后端状态契约）、**G3 性能基线**、**G4 分批授权**。
- ADR 状态规则：`PROPOSED` / `CONDITIONAL_PROPOSED` →（用户明确批准）→ `ACCEPTED`；被否决则记录 `REJECTED`/`SUPERSEDED` 并更新引用。Stage 4 不修改 ADR 为已批准，不据此改代码/配置/数据或执行 Git/GitHub 操作。
- 与既有 Stage 3 决策（`planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md` D-01…D-12）的关系：D-01/D-02（本地/远端 Git 解耦、Leave fork network）与 D-03/D-10/D-11/D-12 属治理/不可逆/外部动作，**不进入技术批次自动执行**；D-04/D-05/D-06/D-07/D-08/D-09 对应 Web 默认安全、空 target、DOCX 保真、macOS 最低版本、凭据 reveal、插件信任，需你逐项决定并与 ADR-S4-05/06/08/11/12 联动。

---

## 4. 事实 / 推断 / 未知

- **事实（`VERIFIED` 静态）**：ADR 全文中的源码/配置/测试引用存在（行号近似）；各专项文档给出的问题机制、现有实现与未运行限制；本阶段未修改业务代码/配置/依赖/DB/测试/用户数据，未运行测试/基准/外部服务，未执行 Git 写操作。
- **推断（`INFERRED`）**：各推荐方案的净收益、风险概率/影响、批次工作量与迁移成本；需按 B0/B1 实际测试与基准修正。
- **未知（`UNKNOWN`）**：真实模型/供应商行为、真实 PG/Redis/Desktop 并发/恢复、真实打包/WebView、用户数据规模与需求、你对 §1 表中待确认项的选择；在获得批准/实际数据前，状态保持 `PROPOSED`。
