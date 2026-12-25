# Stage 4 重构批次与实施路线（REFACTORING_BATCHES）

> 状态：Stage 4（架构规划；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有架构决策/路线均为 `PROPOSED`（未获批准）

本文件把 Stage 4 [ARCHITECTURE_DECISION_RECORDS.md](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)（ADR-S4-01…14）转成可独立授权、可独立回退的实施批次。**全部批次状态 = `planned / not started`**；本阶段未改代码/配置/依赖/测试/DB，未运行任何测试/构建/服务。批次不是执行授权：每个批次、每个条件子项都需用户明确批准；需要用户决策的事项（PDF/BabelDOC/SDK/Web/非 EPUB 去留、D-01…D-12、术语共享语义、整书重写等）未批准前不得通过“顺手实现”越过。

**贯穿规则**：①先安全网后重构（B0 必须先于或并行于 B1，B1 先于高风险 B2–B4 的行为变更）；②公开语义（模型/格式/Prompt 字节/缓存与路由指纹/不变量）默认保持，变更需 ADR + 版本化 + 兼容测试；③每批一个可独立审阅/回滚的范围，小 PR 交付；④数据迁移一律只增、可回退、先备份/演练；⑤未运行的验证不得写成通过；⑥所有外部不可逆动作（GitHub Leave fork network、remote 删除、发布/签名密钥、删除用户数据/备份、真实付费调用）均不在批次内自动执行。

---

## 1. 批次总览（计划）

| 批次 | 名称 | 目标一句话 | 主要前置 | 风险 | 状态 |
| --- | --- | --- | --- | --- | --- |
| B0 | 基础保障 | 测试夹具/Fake/故障注入/备份校验/观测与基准基线，后续批次的安全网 | 用户批准工具/测试改动；无需产品决策 | 中低 | planned / not started |
| B1 | 翻译链路可靠性 | 修 TD-02/03/10/28 等已知可靠性与错误/账本缺陷；TD-01 安全默认（D-04 批准后） | B0.1/B0.2/B0.3/B0.5；D-04（仅 B1.5） | 高 | planned / not started |
| B2 | 数据库与数据访问 | 能力端口/仓储与 UoW、路径属性退场、三后端契约、PG 锁/SQLite/删除墓碑/备份契约/缓存；不换引擎 | B0、B1；隔离 PG/Redis；ADR-S4-03/04 批准 | 高 | planned / not started |
| B3 | 任务调度与 Provider 架构 | 宿主内分阶段替换任务生命周期（状态/lease/幂等/取消）；Provider 加固且保留接口/指纹 | B0、B1、B2 端口/锁；ADR-S4-02/11/13 与参数批准 | 高 | planned / not started |
| B4 | 术语库独立化 | 独立术语域 + 稳定接口 + M:N 项目绑定 + 保序迁移与回退 | B0、B2 端口/迁移、B1；ADR-S4-09/10 与术语共享语义（Q-P6）批准 | 高 | planned / not started |
| B5 | EPUB 功能裁剪 | EPUB 一等核心 + 可选组件隔离/安全加固/依赖与死代码清理；删除类动作逐项经用户批准 | B0、B2、B4 接口；ADR-S4-05/06/07/08 与 D-05/D-06/D-09 决策 | 中高（条件性） | planned / not started |
| B6 | 前端与交互 | 协议契约硬化、错误码/schema 生成、统一失效/query-key、术语 M:N/任务状态 UI、E2E 与前端基准 | B1.4、B2、B3、B4、ADR-S4-12；D-04（若涉及鉴权） | 中 | planned / not started |
| B7 | 架构整合与清理 | 退出窗口后的兼容清理、架构边界收紧、全量验证、Route B/门禁重写评估 | B1–B6 完成且稳定期结束；清理需用户批准 | 中 | planned / not started |
| G | 整书重写可行性（门禁程序，非普通批次） | 仅在门禁触发且用户批准时立项的独立程序 | 明确触发条件、独立预算/授权、可行性文档 | 很高 | planned / not started（默认不启动） |

---

## 2. 批次依赖与顺序

```mermaid
flowchart LR
  B0["B0 基础保障（planned）"] --> B1["B1 翻译链路可靠性（planned）"]
  B0 --> B2["B2 数据库与数据访问（planned）"]
  B1 --> B2
  B0 --> B3["B3 任务调度与 Provider 架构（planned）"]
  B1 --> B3
  B2 --> B3
  B2 --> B4["B4 术语库独立化（planned）"]
  B1 --> B4
  B0 --> B4
  B4 --> B5["B5 EPUB 功能裁剪（planned/conditional）"]
  B2 --> B5
  B2 --> B6["B6 前端与交互（planned）"]
  B3 --> B6
  B4 --> B6
  B1 --> B6
  B5 --> B7["B7 架构整合与清理（planned）"]
  B6 --> B7
  B3 --> B7
  B4 --> B7
  B1 --> B7
  B2 --> B7
  B7 -.->|"仅门禁触发且用户批准"| G["G 整书重写可行性（gated，非普通批次）"]
  D["用户产品决策（PDF/BabelDOC/SDK/Web/非 EPUB/术语语义/D-04 等）"] -.->|"条件满足才可进入"| B5
  D -.-> B3
  D -.-> B4
  D -.-> B6
```

**顺序规则（`PROPOSED`）**：

1. **B0 先做**；其中 B0.1（夹具）、B0.2（故障注入）、B0.5（存储契约骨架）、B0.7（提示/请求字节 golden）是 B1/B2 的前置；B0.3/0.4 可并行。
2. **B1 的 B1.1–B1.4 可与 B0 后半并行准备测试，但业务代码修改必须在对应失败回归用例出现后**；B1.5（D-04）未获决策则记录风险并跳过，不阻塞其他项。
3. **B2 与 B1 在文件上有重叠（`storage/*`、`pipeline/run/runtime_usage.py` 相关契约）时必须串行合并顺序**：先 B1.2 账本语义，再 B2 适配器契约/端口；B2.1 的契约测试设计可提前只读讨论，不改共享文件。
4. **B3 的任务生命周期部分依赖 B2 的锁/JobStore 端口**；Provider 部分依赖 B1.2 usage、B1.4 错误摘要与 B3.1 的取消/租约契约。
5. **B4 必须在 B2 的术语仓储端口/迁移工具就绪后**开始业务切换；B4 的“有效术语视图”接口需在 B3/B5/B6 前冻结；B5 不得在 B4 迁移完成前改动术语相关调用/表。
6. **B5 强条件性**：只做“保留 + 隔离”准备与 R-01/R-02 类安全清理；任何功能删除、默认启用变更、依赖剥离顺序必须等用户对 ADR-S4-05/06/07/08 与 D-05/D-06/D-09 的决策；B5 与 B6 的格式列表/UI 必须同步但不同 PR 交叉合并需协调。
7. **B6 只能在 B3/B4 的 API 契约与状态投影稳定后进入协议/UI 切换**；小型低争议修复（如 `chapterIssues` 失效）可在 B6.1 先行，但需保持旧字段兼容。
8. **B7 是 contract/清理阶段**，不得提前到 B1–B4；任何旧路径删除需退出窗口、用户批准与导出/回滚方案。
9. **G（整书重写）不是普通批次**，不排入 B4/B5 并行；仅按 §4 门禁触发并经用户明确批准后独立立项。

---

## 3. 批次详情

### B0 基础保障（planned / not started）

- **目标**：建立可重复、确定性、无真实外部依赖的测试夹具/故障注入/备份校验/可观测与基准基线，使后续批次能以实际运行证据验收；不改业务行为。
- **涉及模块**：`packages/core/tests/`（含新增 `s4_support/`）、`packages/backend/tests/`、`apps/api/tests/`、`apps/desktop/backend/tests/`、`packages/ui/tests/`、`packages/backend/wenyi_backend/metrics.py`、`apps/desktop/backend/wenyi_desktop/diagnostics.py`、新增 `scripts/bench/` 与 `scripts/maintenance/`；`maintenance/reports/stage4/`（仅记录实际运行结果时）。
- **具体修改范围**：
  - B0.1 确定性夹具：合成 EPUB 生成器（单/多章、多图、注释/对象、长段、TOC/NCX）、合成项目/术语库 fixture、FakeClient 脚本化响应序列（成功/429/超时/坏 JSON/截断/空 usage）、可选 Fake HTTP 服务（MinerU/BabelDOC，不连真实网络）。
  - B0.2 故障注入工具：在稳定接口（存储适配器、锁/事务包装、FakeClient、假 HTTP、文件操作包装）注入崩溃/异常/取消/超时；不得依赖修改业务内部逻辑才能注入。
  - B0.3 备份/导出校验工具：为 File/SQLite/PG 输出带清单/SHA-256/计数校验的可移植状态导出（项目状态+术语库+必要元数据），支持导入临时目录比对；不读取真实用户数据、不包含密钥/凭据。
  - B0.4 观测基线：在现有指标上补齐 Job 状态/恢复/租约/锁等待/用量 flush 冲突/术语迁移模式等指标与事件字段定义；只加到端口/适配器层，不带高基数标签（无原文/路径/密钥）。
  - B0.5 存储契约测试骨架：一 Suite 多适配器（File、临时 SQLite、隔离 PG 标记 `integration`），覆盖缺失异常、嵌套 `state_lock` 回滚、用量 journal、并发锁等。
  - B0.6 基准骨架：`scripts/bench/`（夹具、环境指纹、采集器、输出 JSON）+ 合成 EPUB/项目数量梯度（10/100/1000）；只记录不改业务路径。
  - B0.7 字节 golden：在适配器边界捕获 translator/polisher/title/extractor 等模型可见请求（含 provider 层 JSON 后缀），固定基线字节/哈希；API/WS 契约快照沿用/扩展现有 `scripts/contract` 机制。
  - B0.8 可选组件/导入副作用 D0 基线（对齐 [OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) I0）：记录 `import wenyi_core`、`formats.documents`、`formats.assemble.writer`、`formats.ingest.segmenter` 后的 `sys.modules` 集合（是否加载 `pypdf`/`mineru_*`/`pdf_bridge`/`pdf_babeldoc`/`latex2mathml`）、已声明依赖闭包/锁文件、wheel/sdist 与 CLI/Desktop sidecar 收集清单与体积（静态记录，构建产物大小需获批运行后填实测）；`/capabilities`、CLI `--help`、UI 格式列表的基线快照；不做任何依赖/导入改动。
- **前置依赖**：用户批准测试/工具改动；无需产品决策；隔离 PG/Redis 的可用方式（本地 Compose 或 CI 服务容器）由用户确认，不连接真实生产服务。
- **实施步骤**：①定夹具与故障点清单（对齐 [TESTING_AND_BENCHMARK_STRATEGY.md](TESTING_AND_BENCHMARK_STRATEGY.md)）；②实现夹具/Fake/故障注入并自测确定性；③实现备份导出/校验工具与恢复演练脚本；④加指标与测试；⑤实现基准采集器并记录环境/运行说明；⑥记录 B0.8 导入副作用/依赖/能力基线；⑦独立审阅 + 提交实际运行输出（未运行则注明）。
- **数据迁移要求**：无。工具只处理复制/临时目录；不移动/删除用户数据；不把真实书稿/密钥带入仓库；所有生成物位于 `tmp_path`/临时目录或显式输出路径。
- **测试要求**：夹具自测两次运行结果一致；FakeClient/假 HTTP 为零外部调用；PG/Redis 用例仅在隔离服务上运行（缺失时必须显式 skip 并在 CI 专用 job 中 fail）；备份导出可回读到临时副本并校验哈希/计数；基准骨架不输出伪造数值。
- **验收标准**：B0.1–B0.8 均有代码/测试/运行说明；新增测试在离线环境稳定；契约骨架在 File/SQLite 本地通过、PG 在隔离环境通过；golden 对任何模型可见字节变化会失败；D0 导入副作用/依赖/能力基线已记录（静态部分立即，构建产物实测需授权后补）；不改变现有业务输出/Prompt 字节/依赖。
- **风险等级**：中低（工具/测试可能读取或写出错误路径；以“仅临时目录/显式输出、不扫描用户数据根”约束）。
- **回滚方式**：测试/工具/指标改动可整体回退到前一提交（未来授权后按 PR 回退）；不涉及用户数据；已产生的基准/备份报告保留不删，仅停止引用。
- **完成条件**：B0.1–B0.8 完成；基准/环境记录与测试运行证据归档；独立审阅通过；无未解决 Blocker。
- **关联**：ADR-S4-14（主）、ADR-S4-01/02/03/05/08/09/12/13；TD-07/09/32；R4-13、R4-22、R4-23（打包基线/测试与基准污染/假绿）。
- **状态**：planned / not started。

### B1 翻译链路可靠性（planned / not started）

- **目标**：在不改变公开模型/格式/Prompt 字节与已有成功输出的前提下，修复已识别的翻译链路可靠性、账本、错误与安全默认缺陷，为 B2–B4 建立行为基线与可回退开关。
- **涉及模块**：`packages/core/wenyi_core/steps/agents/{base,glossary_extractor}.py`、`steps/base.py`、`pipeline/translate/{translation.py,title_translation.py}`、`pipeline/orchestrator.py`、`pipeline/run/runtime_usage.py`、`pipeline/review/{review_workflow.py,review_rounds.py}`、`pipeline/autofix/autofix_verification.py`、`storage/{run_store.py,sqlite.py,protocol.py}`、`apps/api/wenyi_api/storage_pg.py`、`packages/backend/wenyi_backend/{execution/runner.py,application.py,workers/signing.py}`、`apps/api/wenyi_api/{config.py,queue.py}`、`deploy/docker-compose.yml`、`.env.example`、`docs/development/web.md`（仅当 B1.5 获批）、对应测试。
- **具体修改范围**：
  - B1.1（TD-02）术语抽取失败不再被当作“成功且零术语”并写入完成检查点；可恢复 provider/解析错误按既有可恢复语义传播/重试；成功空结果仍正常完成；核对 `extract_and_store` 部分写入的幂等恢复。
  - B1.2（TD-03）用量账本协调：以持久账本基线/epoch 等机制消除共享 `UsageTracker` 双协调器双计与 `prepare_usage_commit`→`_checkpoint` 异常窗口；保留两阶段日志/绝对值发布语义、schema v3 兼容；三后端一致（File/SQLite/PG）。
  - B1.3（TD-10 第 1 步）`Orchestrator.run_steps` 在单次 `store.lock()` 内执行 translate→review/assemble（内部改为不允许再入锁的路径）；翻译/Autofix 整章保存前加冲突检查/失败显式化（不做会改变成功路径的段级重写；段级保存模型留待后续评估）。
  - B1.4（TD-28）错误对外安全投影：`pipeline_error`、WS error、标题/Review/Autofix 记录只留稳定分类/状态/request-id 等安全字段；保留内部可恢复分类（如 402/余额/配额/429/5xx），不在事件/API 中写原始 `str(error)`/`repr(error)`。
  - B1.5（TD-01，条件子项：仅在 D-04 批准 fail-closed 方案后）Web 启动时无 token/空签名 secret 拒绝（显式本地开发 opt-out）、任务签名空密钥拒绝、Compose 默认不公开/要求 token 与 Redis 认证或网络隔离、CORS 默认收紧、文档/测试更新。
- **前置依赖**：B0.1、B0.2、B0.3、B0.5、B0.7；B1.5 需 D-04 用户决策；B1.1/B1.2 以失败回归用例先行为前提；不依赖 PDF/术语共享等产品决策。
- **实施步骤**：①为每个子项写最小失败/保护测试（先红后绿，至少覆盖测试策略中的故障注入点）；②逐子项最小修改并跑受影响套件 + 架构边界 + 字节 golden；③B1.2 需三后端契约与崩溃注入矩阵；④B1.3 需锁计数/并发写者/阶段间窗口测试；⑤B1.4 用哨兵密钥/响应体测试全路径；⑥B1.5 按 D-04 决策实施并做无 token/空密钥启动拒绝/伪造任务测试；⑦独立审阅 + 收集实际运行证据。
- **数据迁移要求**：无破坏性迁移；`usage.json` 保持 schema v3 可读，`usage-pending.json` 旧格式可恢复；如新增账本元字段必须只增、旧版本可忽略；任何 B1.5 环境变量/Compose 变化需迁移说明；改动前备份/导出使用 B0.3 对受影响数据集的复制。
- **测试要求**：B1.1 FakeClient 429/超时/坏 JSON/成功 `[]`/成功非空；恢复后重抽取且不重译/不重复计费。B1.2 共享 tracker 两协调器交错两种顺序、每个 `prepare_usage_commit`/checkpoint/事件异常点、File/SQLite 真实写 + PG 集成、旧 journal 升级、书/书+Review 双账本。B1.3 fake storage 锁深度=1、阶段间无窗口、并发编辑/第二 runner 被拒或显式失败、单阶段 API 不变。B1.4 哨兵密钥/响应文本不进入事件/WS/Review JSON 且可恢复分类不变。B1.5 无 token/空密钥启动与签名拒绝、显式开发开关、Compose/文档静态检查。全量离线 + 架构边界 + 字节 golden 不回归。
- **验收标准**：上述测试在报告的实际环境中通过（PG 集成在隔离环境执行，不以 skip 计通过）；模型可见字节 golden 无变化（除 B1.5 不影响模型输入）；故障注入下用量不双计/不丢账；术语抽取失败后无完成事件/无 `run.extracted` 键且续跑会重抽；`run_steps` 仅一次书锁获取；敏感哨兵不出现在落盘/响应的错误字段；B1.5 仅按 D-04 实施或书面记录未实施原因；独立审阅通过。
- **风险等级**：高（账本/安全/锁/术语检查点触及核心不变量；虽然范围有界，回归影响成本与数据）。
- **回滚方式**：每个子项独立开关/兼容路径（建议名，待设计定稿：账本 v2、锁边界、错误投影格式以配置/组合根开关控制，域内不读环境全局开关）；旧协调器/旧事件字段/旧锁路径至少保留一个发布窗口；账本新字段只增不删，回退后旧代码仍能读 v3；B1.5 若需回退只对显式 opt-out 生效并恢复部署文档前须保留安全提示；数据不删除，回退前导出/备份（B0.3）。
- **完成条件**：B1.1–B1.4 完成并验收；B1.5 完成或由 D-04 书面决定不实施/延后；全部有实际测试证据；独立审阅无 Blocker；相关 TD 状态与证据链接更新（由后续授权 PR 更新 `REFACTORING_TRACKER`/证据）。
- **关联**：ADR-S4-01、ADR-S4-11、ADR-S4-13、ADR-S4-12（B1.5）；TD-01/02/03/10/28；R4-01、R4-02、R4-03、R4-06、R4-15、R4-16。
- **状态**：planned / not started。

### B2 数据库与数据访问（planned / not started）

- **目标**：在不更换数据库引擎的前提下，把数据库访问层改为窄能力端口 + 仓储/工作单元 + 共享契约；消除路径属性泄漏与已知锁/时间/删除/备份/缓存不一致；为 B3/B4 提供存储基础。
- **涉及模块**：`packages/core/wenyi_core/storage/{protocol,file,run_store,artifacts,sqlite,chapter_publication,precision_archive,locks}.py`、`review/run_store.py`、`pipeline/**` 与 `editing/*` 的 Storage 消费点、`apps/api/wenyi_api/{storage_pg,adapters,dal,export_retention,segment_history,db/schema.sql,db/migrations.py,db/pool.py}`、`apps/desktop/backend/wenyi_desktop/{local_backend,updates,settings}.py`、`apps/desktop/src/migration/*`（跨语言备份 fixture）、`packages/backend/wenyi_backend/{context,execution,ports}/*`、`formats/ingest/pdf_babeldoc.py`/`formats/documents.py`/`segmenter.py`（缓存布局）、`packages/cli` 装配、测试。
- **具体修改范围**：
  - B2.1 端口契约与共享测试：按能力定义端口（ProjectState/Artifact/Usage/Lock/UoW 等，名称由设计定稿）；共享契约 suite 覆盖三后端；建立非文件内存 fake 以证明领域不依赖路径/OS。
  - B2.2 路径退场与 `ReviewRunStore` 端口化：`ReviewRunStore` 不再默认 `FileArtifacts`（由组合根显式注入），按相对 artifact key/评审 ID 访问；迁移使用 `run_dir/source_dir/reviews_dir` 的调用点；旧 `Storage` 外观保留并委托新端口；`PIPELINE_FORMAT_IMPORTS` 只减不增。
  - B2.3 存储正确性修复：PG session advisory lock 跨实例重入检测/有限等待超时与明确 `LockBusy`/映射（TD-11）；SQLite `quick_check` 降频/按文件身份缓存且保留损坏检测（TD-15/Q-08）；SQLite 历史时间戳 UTC 存储/排序与旧格式兼容读（TD-15/Q-07）；Web 项目删除持久墓碑/隔离 + 恢复清理（TD-04/Q-03）；Desktop 对齐验证（不改变其既有哨兵语义）。
  - B2.4 备份与缓存契约：固化“Rust 生成快照/尝试标记 → Python 校验/恢复”的跨语言 fixture 与反向 backup-plan 检查（TD-07/Q-12），不改恢复算法；BabelDOC 提取缓存统一到按源哈希+页选择+版本的布局，旧路径只兼容读（TD-16/Q-09）；`LocalBackend`/`dal`/`adapters` 的重复纯逻辑（导出准入、保留选择、历史分类、初始化清理）抽出共享纯函数/契约（TD-23/TD-12，按子 PR 分批）。
  - B2.5 可选（若范围过大移到 B7）：`ReviewRunStore`/`WorkspaceStorage`/`RunStore` 大类的职责拆分；SQLite/PG 适配器按能力拆分内部模块。
- **前置依赖**：B0.1/B0.4/B0.5；B1.2（账本/锁契约）；隔离 PostgreSQL 16 + Redis 7 测试环境；ADR-S4-03（访问层）与 ADR-S4-04（不换引擎）获用户批准；B2.4 的备份格式变更需单独审阅（先测试后代码）。
- **实施步骤**：①定义端口/能力声明/契约 matrix 并先写失败测试（含三后端差异点）；②做 B2.2 路径/ReviewRunStore 端口化（不动物理 schema）；③做 B2.3 小 PR：PG 锁、SQLite 时区/quick_check、Web 删除墓碑（每个独立迁移/回退）；④做 B2.4 备份 fixture 与 BabelDOC 缓存统一；⑤做共享纯逻辑抽取；⑥每个迁移在隔离 PG 与临时 Desktop 数据根演练备份/恢复/回滚；⑦独立审阅 + 实际运行证据。
- **数据迁移要求**：PG 迁移只追加版本（`apps/api/wenyi_api/db/migrations.py`，不修改已发布 v1–v3 的语义；B2 新增迁移版本号按与 B3 合并顺序递增）；SQLite/Desktop schema 变更只增列/表/索引并更新 `user_version` 且保留旧读（**Desktop `catalog.sqlite3` 的 `user_version` 升级由 B3 的 Job 字段迁移统一 bump，草案 +1；旧应用会拒绝打开新库，须同时设计旧版回滚包/备份窗口**）；删除墓碑使用可空新列/状态与恢复查询，旧行默认非墓碑；时间戳采用新增 UTC 列/排序键并兼容旧文本时间（双读，不做破坏性重写）；BabelDOC 缓存新写旧读；artifact key 与正式状态键不变；备份契约变更需版本化（接受旧 schema 1/2 判断）；任何迁移前按风险计划备份并用 `export_project_state` 校验。
- **测试要求**：共享契约 suite 在 File/SQLite（本地）与隔离 PG（CI 专用 job，缺服务 fail 而非静默 skip）；PG 真实锁竞争/跨实例重入/超时可取消；Web 删除故障注入（rmtree 部分失败、崩溃后重试、删除期间读取/导出/新任务拒绝、并发删除 vs 导出）；SQLite 跨时区/DST 历史排序；quick_check 基准（Q-08）与损坏仍被检出；Rust↔Python 备份 roundtrip（正常/损坏/截断/未知版本/路径穿越/链接/磁盘不足/中间阶段残留）纳入 CI fixture；BabelDOC fake server 交叉读写/并发/旧缓存兼容；`LocalBackend`/PG parity 用例；全量回归 + 架构边界豁免只减不增。
- **验收标准**：新端口契约测试三后端全通过（隔离 PG 真实执行）；领域/审阅在内存 fake 存储上全流程通过且无路径访问；`FILE_STORAGE_PATH_GAPS`/路径消费清单只减不增；Web 删除崩溃窗口可恢复且无“已删文件、行仍在且 initialized”的可见半损坏状态；PG 锁重入不再无限阻塞（拒绝或超时明确）；SQLite 时区顺序正确且 `quick_check` 调用次数/列表延迟相对基线改善（用实测数据）；跨语言备份 fixture 在 CI 实际通过；BabelDOC 缓存双入口不互相覆盖；迁移幂等/可重入；无引擎更换。
- **风险等级**：高（触及所有持久化路径、锁、迁移、备份恢复；跨语言契约）。
- **回滚方式**：先保留旧外观/旧实现，端口切换由组合根/适配器选择（无域内全局开关）；迁移只增列/表，旧代码可继续忽略；删除墓碑行在回滚代码中须仍可识别（最稳妥：墓碑路径代码保留在前向版本，其他子项可分别回退）；时间戳双读；BabelDOC 旧缓存仍可读；备份契约按版本兼容；所有数据迁移回滚前保留备份/导出并可恢复；禁止删除旧数据/旧表/备份作为回滚动作。
- **完成条件**：B2.1–B2.4 验收通过；B2.5 明确执行或正式延期；迁移/恢复/回滚演练记录在案；隔离 PG/Redis 集成在 CI 证据中实际通过；独立审阅无 Blocker。
- **关联**：ADR-S4-03、ADR-S4-04（辅：ADR-S4-09 的存储基础、ADR-S4-13 的锁契约）；TD-04/07/11/12/15/16/19/23/36；R4-09、R4-10、R4-11、R4-22；[DATABASE_BLOCKING_AND_ACCESS_AUDIT.md](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md) §8 的 Q-DB-01…Q-DB-15（静态嫌疑/未测量）、[TRANSLATION_CORE_RELIABILITY_AUDIT.md](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md) §4.2。
- **状态**：planned / not started。

### B3 任务调度与 Provider 架构（planned / not started）

- **目标**：在现有宿主内分阶段替换任务生命周期/所有权（共享状态机 + lease/epoch/fencing + 幂等 + 协作取消）；同时加固 Provider 适配层（保留公开接口、路由与模型指纹），解决重复执行/恢复误判/取消失效/用量与错误策略不一致。
- **涉及模块**：`packages/core/wenyi_core/storage/{locks,protocol}.py` 与 Job/Lease 端口（新）；`packages/backend/wenyi_backend/{job_service,project_service,ports,execution/*,workers/*}.py`；`apps/api/wenyi_api/{adapters,dal,storage_pg,queue,export_retention,workers/*,db/*}.py`；`apps/desktop/backend/wenyi_desktop/{local_runtime,local_backend}.py`；`packages/core/wenyi_core/llm/*`（base/transport/router/routing/limits/retrying/usage/errors/credentials/providers）、`pipeline/run/runtime_usage.py`、`steps/agents/base.py` 与各 agent 的解析/错误路径、对应测试；API/WS DTO（兼容投影）。
- **具体修改范围**：
  - B3.1 生命周期纯状态机（对齐 [TASK_SCHEDULING_REDESIGN.md](../refactoring/TASK_SCHEDULING_REDESIGN.md) §3）：定义共享 `JobStore/JobRunner/LeaseRecoverer` 契约与 `JobRecord` 字段（`owner_id`、`lease_epoch`、`lease_expires_at`、`heartbeat_at`、`cancel_requested_at`、`pause_requested_at`、`idempotency_key`、`attempt_count`、`forced_stop` 等，只增）；状态词表（草案）`queued/leased/running/pausing/paused/cancelling/cancelled/completed/failed` 与转移矩阵、非法转移、旧值映射（`done→completed`、`error→failed`、`interrupted→paused`+`terminal_reason`）、幂等键、回执/终态提交、取消/暂停意图、恢复候选；`claim(owner, expected_epoch)`/`heartbeat`/`complete(epoch, receipt)`/`fail(epoch)` 条件更新，旧 epoch 写入无效；`project.status` 派生兼容投影；先写覆盖率高的单测/状态机模型测试，不接 IO。
  - B3.2 宿主适配：PG/SQLite JobStore/lease 存储（新列/表，只增；PG 新迁移版本草案 v4、Desktop catalog `user_version+1`（草案），见调度重设计 §6）；Web `runner/process/workers/recovery` 接入 lease/心跳（草案 5–10s）/取消安全点与 fencing 写前置；Desktop `LocalRuntime` 接入同一状态机、增加全局/每存储 workflow 并发上限与有界等待队列（可拒绝状态可解释）、修正恢复年龄/所有权检查；supervisor 取消宽限 `grace_seconds` 后强制终止并记 `forced_stop`；旧状态列/回执格式继续写/读一个窗口；幂等/重复投递/过期恢复测试；开关草案 `scheduler_contract`（P1 只读映射默认关，再按宿主启用）。
  - B3.3 导出协作取消与清理：渲染检查点/可取消点（含外部 PDF/BabelDOC 的隔离/超时策略，条件依赖 B5 决策与 ADR-S4-05/06）、临时产物隔离、`exporting`/`worker` 槽位释放、失败/取消/陈旧目录持久清理 sweep（不碰活动/已发布/租约中文件）；meta 只增。
  - B3.4 Provider 加固（对齐 [PROVIDER_LAYER_REDESIGN.md](../refactoring/PROVIDER_LAYER_REDESIGN.md) Q0–Q4）：保留 `LLMClient`/`RoutedLLMClient`/`ProviderAdapter` 公开 API、事件名、路由/模型指纹输入与默认 wire 字节；Q0 契约文档 + 表驱动测试；Q1 旁路引入 `ProviderManifest`、`ProviderCapabilities`、`TokenBudget`、`ErrorClassifier`、`WireTransform`（默认与现 `base_request_kwargs`/Gemini 合并逐字节一致，记录 `transform_ids`/`prompt_digest`）；Q2 适配器改 `SingleAttemptTransport.invoke() -> RawResponse`（单次调用，不做重试/不记账/不解析错误文本；先 fake + 低风险 provider 白名单，旧 adapter 兼容壳）；Q3 `InvocationExecutor` 统一重试/限额/取消/`AttemptRecord`（`call_id` 幂等、usage 缺失显式 `usage_reported=false`），`RoutedLLMClient` 内部委托；`ResponseNormalizer` 统一 finish_reason/completeness/usage 归一化（OpenAI 兼容与 Gemini 差异只留这里）；`ErrorClassifier` 单一 `ErrorCategory → retryable/resumable/safe_message`（含 402/余额配额、Gemini SAFETY/BLOCK→`content_blocked` 等）；`RetryPolicy` 数据驱动、单层重试、`Retry-After` 上限 30s、可取消等待；取消令牌与 deadline 合并/适配；Q4 全 provider 迁移后再评估 `adapter_protocol` 递增/新指纹字段（单独 ADR 与缓存失效评估）；开关草案 `provider_core_v2`，新旧 executor 对同一 fake/录制夹具双跑差异为零才切换；`function` provider 去留随 ADR-S4-07/PD-08；JSON 修复策略表（每 operation 声明允许的 `repair_kind`）与 Provider 层 JSON 指令身份进入请求身份/版本需用户接受语义/缓存影响后再实施。
  - B3.5 可观测：Job 状态/恢复/lease/锁等待/导出/Provider AttemptRecord 的指标与事件（B0.4 定义的扩展）。
  - B3.6 原生准入（条件子项，与 B7/性能基线协调）：按调度重设计 P5 评估把 Rust `ADMISSION` 从进程级 `Mutex` 改为可取消/带 FIFO 的许可队列并在调度层把重 CPU 原生作业视为占用原生槽位；**仅在 B0 基准与单独批准后**实施，不阻塞 B3 其余项；否则留到 B7。
- **前置依赖**：B0；B1.2（usage）、B1.4（错误摘要）、B1.3（锁/run_steps 基线）；B2.1/B2.2/B2.3（JobStore/端口/锁语义与迁移）；ADR-S4-02/11/13 批准；B3.2 若含 Web 需 D-04 决策（否则仅 Desktop + 隔离测试）；B3.4 的 JSON 策略/指令身份改动需用户对行为/缓存影响的确认；lease 参数（TTL/心跳/恢复延迟/`grace_seconds`/Desktop 并发上限）由用户/设计确认；B3.6 需基准与单独批准。
- **实施步骤**：①B3.1 状态机与参数先定稿并单测（Fake JobStore/FakeClock）；②B2 JobStore 适配的契约与故障注入测试（PG/SQLite/Fake 同一矩阵）；③先在 Desktop（或先隔离 PG 测试）灰度接入 B3.2，再 Web（按批准范围），旧字段投影同步验证；④B3.3 导出取消/清理；⑤B3.4 Provider 按 Q0→Q4 推进（先旁路/双跑，再按 kind 白名单，旧事件名兼容）；⑥B3.5 可观测接入并对比 B0 基线；⑦独立审阅 + 证据。
- **数据迁移要求**：Job/Export 新列/表只增（`owner_id`/`lease_epoch`/`lease_expires_at`/`heartbeat_at`/`cancel_requested_at`/`pause_requested_at`/`idempotency_key`/`attempt_count`/`forced_stop`、tombstone 相关），旧列继续写一个兼容窗口；PG 迁移版本按合并顺序追加（草案 v4）；Desktop catalog 只增 JSON 字段并 `user_version+1`（`catalog.require_current` 拒绝旧版本，**旧应用无法直接打开升级后的 catalog**，回滚须依赖升级前备份/上一版本安装包 + 在途任务收敛演练）；旧 `jobs.result.workflow_outcome` 可读；旧 `usage.json`/pending 不重写；迁移幂等、先备份；升级时存在 `queued/running/pausing` 任务、中断续跑（模型已返回但账本未提交/译文已保存但术语未抽取/precision ready 未 published/autofix applying/review failed 有 checkpoint）与回滚演练须覆盖（[TRANSLATION_REWRITE_FEASIBILITY.md](../refactoring/TRANSLATION_REWRITE_FEASIBILITY.md) §5.3）；`STATE_MACHINE.md` 与 DTO 文档同步（后续授权 PR）；回退时新表不删除（保留只读/可重跑恢复），不把新状态硬改回旧字符串；Provider 不改已发布账本/缓存键。
- **测试要求**：纯状态机转移矩阵/非法转移/幂等键/lease 过期/epoch 抢占（Fake/PG/SQLite 三实现同一 `JobStore` 契约）；故障注入：每个崩溃点（claim 后、回执前、lease 续租失败、暂态发布、导出发布前后、取消/暂停请求竞态、worker 被杀、重复投递、租约过期后旧 owner 迟到写入被 fencing 拒绝）；真实 PG advisory/事务锁竞争 + SQLite OS 锁/事务；Desktop 多项目并发峰值/关停/恢复（临时数据根，N=1/2/4/8）；长 FakeClient 延迟与取消在重试/流式/等待中的响应；导出慢渲染/超时可取消与残留清理；Provider：AttemptRecord/`call_id` 幂等、两协调器/共享 tracker 不双计、重试/限额/取消（含 `Retry-After` 上限 30s）、错误哨兵、`ErrorCategory` 全分支表驱动（400/401/402/403/404/408/409/422/429/5xx/超时/连接/截断/空/安全拦截/无效 JSON）、`finish_reason`/流中断/usage 缺失/部分字段、JSON 协商一次性切换、WireRequest/默认 wire 字节 golden（含 json_mode 有/无 system/user 已含 "json" 分支）、路由/模型指纹/缓存身份 golden 不变、Provider 专属字段不进通用层；旧状态投影/旧 API 字段回归；升级时运行中任务/回滚演练。
- **验收标准**：状态机/故障注入/并发/取消/恢复测试通过（真实 PG/SQLite 在允许环境实际运行）；重复投递/恢复不产生重复执行或重复写；租约过期/旧 owner 迟到写入被拒绝且任务可恢复；取消在协作点及时生效、槽位/临时产物被回收；Desktop 全局并发上限生效且状态可解释；Provider 既有路由/模型指纹逐字节/哈希不变、wire 字节 golden 不变、usage 不重/不漏、错误摘要安全、JSON 策略按批准的决策表生效；旧状态字段/API 兼容；性能相对 B0 基线无不可接受的退化（阈值待 B0 后定）；R3 的回滚演练（含 Desktop catalog `user_version`）通过。
- **风险等级**：高。
- **回滚方式**：按子项开关（名称按设计定稿：调度 `scheduler_contract` 及按宿主开关、Provider `provider_core_v2`/kind 白名单、导出取消/清理独立开关；由组合根/配置控制，不做域内环境变量开关）；旧 claim/CAS/轮询恢复路径与旧状态列至少保留一个发布窗口；关闭新 lease 判定前先排空/过期处理新租约任务（防止失管），可回退到旧恢复逻辑；导出旧发布路径保留；Provider 阶段 Q1 旁路可移除，旧 executor/旧事件名持续可用，每个 provider 可单独回退到兼容壳（保留旧解析/摘要/身份行为），指纹/缓存不变式不允许被静默改变；新表/新列不删除，不清空账本/事件；回退前备份/导出；Desktop 回滚到旧版应用前需用升级前备份或上一版本安装包（旧应用会拒绝新 catalog `user_version`），不得手工改版本号绕过。
- **完成条件**：B3.1–B3.5 按批准范围完成（B3.6 明确执行或留 B7）；真实 PG/隔离环境与 Desktop 临时数据根测试通过；旧 API 兼容与升级/回滚演练通过；基准对比记录；独立审阅无 Blocker。
- **关联**：ADR-S4-02、ADR-S4-11、ADR-S4-13、ADR-S4-01；TD-03/10/11/13/14/24/25/26/28/36；R4-04、R4-05、R4-06、R4-17、R4-20、R4-09/R4-11（升级/回滚）；[TASK_SCHEDULING_REDESIGN.md](../refactoring/TASK_SCHEDULING_REDESIGN.md)、[PROVIDER_LAYER_REDESIGN.md](../refactoring/PROVIDER_LAYER_REDESIGN.md)、[REQUEST_RESPONSE_LIFECYCLE_AUDIT.md](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)。
- **状态**：planned / not started。

### B4 术语库独立化（planned / not started）

- **目标**：按 ADR-S4-09 方案 B 与 GLOSSARY 专项设计建立独立术语域（独立 catalog/数据模型/端口/稳定接口），按 ADR-S4-10 支持项目 M:N `glossary_project_link` + `glossary_project_override` + 不可变 `library_release`/`project_view` 快照 + 任务 pin；迁移现有每项目术语表时保持有效术语视图、提示顺序/字节与缓存身份不变；通过 `glossary.backend=legacy|shadow|library` 分阶段切换并可回退。
- **涉及模块**：`packages/core/wenyi_core/glossary/*`（及/或新 `glossary_domain` 子包，命名由设计定稿：模型/仓储/服务/快照/pin/渲染适配/候选准入/迁移）、`storage/{protocol,run_store,file,sqlite}.py`（旧术语方法保留为兼容门面）、`apps/api/wenyi_api/{storage_pg,adapters,db/schema.sql,db/migrations.py}`（PG `glossary_*` 表 + 迁移版本）、`pipeline/translate/{translation.py,glossary_notes.py,title_translation.py}`、`pipeline/review/{review_rounds.py,review_workflow.py}`、`pipeline/autofix/autofix_verification.py`、`review/evidence.py`、`editing/*`（TermEdit/workspace 发布）、`packages/backend/wenyi_backend/routers/glossary.py`、`packages/cli/wenyi_cli/commands/glossary.py`、`apps/desktop/backend/wenyi_desktop/{local_backend,project_import}.py`、`scripts/`（迁移/反向导出/影子比较工具）、术语相关测试/文档。
- **具体修改范围**：
  - B4.0 设计/基线冻结：定稿 [GLOSSARY_DATA_MODEL.md](../glossary/GLOSSARY_DATA_MODEL.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN.md](../glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md)、[GLOSSARY_PROJECT_RELATIONSHIP.md](../glossary/GLOSSARY_PROJECT_RELATIONSHIP.md)、[GLOSSARY_MIGRATION_PLAN.md](../glossary/GLOSSARY_MIGRATION_PLAN.md) 的待决项（目录/端口/错误码/事件/flag 名称、`glossary.backend` 默认 `legacy`、catalog 位置、跟随策略），用户批准范围/时间窗/备份/迁移 Gate 0；记录 legacy fixture。
  - B4.1 术语域自有模型与存储：`glossary_library/term/sense/alias/note_fact/audit_event/conflict/snapshot/snapshot_term/snapshot_conflict/project_link/project_override` + 迁移台账（`glossary_migration_run/item`，见 GLOSSARY_MIGRATION_PLAN §6）；CLI `config.state_dir/glossary/catalog.sqlite3`、Desktop `<workspace>/glossary/catalog.sqlite3`（独立文件，与项目目录/catalog 分开）、Web PG `glossary_*` 表；schema 版本元数据/完整性检查；自有 schema 迁移（不改旧表）；不依赖 pipeline/hosts。
  - B4.2 稳定接口（按 GLOSSARY_API/目标架构定稿）：`GlossaryRepository`、`GlossaryLinkRepository`、`GlossarySnapshotStore`、`GlossaryPinStore`、`GlossaryQueryService`、`GlossaryConflictService`（`resolve_conflict` 单事务，解决“术语已更新但冲突仍 open”）、`GlossaryPromptAdapter`（`render_legacy` 逐字节兼容，新格式仅经显式 `renderer_version` 引入）；候选幂等提交（带来源/置信度）、库/绑定/覆盖 CRUD + 乐观版本（`expected_revision`/`expected_updated_at` → `GlossaryVersionConflict`）、导入导出（json/csv/apkg 导出）、错误码/事件；保留 `GlossaryTerm` 字段、匹配/渲染纯函数与“冲突不静默覆盖”规则；统一跨入口人工编辑语义待用户确认。
  - B4.3 调用方迁移：翻译/标题/精度/Review/Autofix 任务启动时 `GlossaryPinStore.pin_for_task(project_id, task_id, policy)` 写入 `glossary/pins/<task_id>.json`（`schema_version/task_id/project_id/snapshot_id/digest/pinned_at/pin_policy/renderer_version/inputs_digest`），运行期只读该 pin 快照、不读可变库表；`GlossaryExtractor.extract_and_store`/`GlossaryNotes.admit` 改为候选准入调用 `GlossaryConflictService.propose_candidate(...)`（不再直接 `upsert_term`，不再导入 `Storage`/`load_manifest`，所需身份通过显式参数/快照）；`GlossaryStore` 变为 legacy 适配器/兼容包装（仅迁移/回退读取旧 `glossary.db`/旧表）；`Storage` 术语方法内部委托新端口且不再被新代码使用；工作区 `TermEdit` 在 `library` 模式写项目覆盖层（`replace`/`suppress`/`add`），发布不整表替换共享库。
  - B4.4 项目 M:N：`glossary_project_link`（PK `(project_id, library_id)`、`priority` 默认 100 数值小优先、`enabled`、`pin_policy=follow|pinned` + `pinned_snapshot_id`、`merge_policy=priority`、时间/来源；不建指向项目表的外键，避免级联删库）、`glossary_project_override`、`build_project_view` 确定性合并（按 GLOSSARY_PROJECT_RELATIONSHIP §4：`(priority ASC, library_id ASC)`；override > 库优先级 > 默认 sense > 库内 position；跨库不同 target 记 `snapshot_conflict`/`glossary_conflict(kind='cross_library')` 不丢弃；按库优先级分块、块内 position、`add` 追加末尾；同 `inputs_digest` 复用快照）；项目创建/导入/导出/删除（先幂等 `detach_all`，库/快照/审计保留；孤儿 link 检测/`prune`）；库归档/删除（有 link 默认拒绝、`force` 才解除）；三端统一应用服务/DTO/错误码。
  - B4.5 迁移与切换：按下述迁移要求与 GLOSSARY_MIGRATION_PLAN Gate 0–4 执行：备份 → catalog schema → dry-run/inventory → 正式回填（每项目一个 `legacy_migration` 库 + link，`priority=100`，保留原 `rowid/insertion_id` 顺序 → `position`；冲突/notes/aliases 原样映射；默认不合并库，`--consolidate` 为显式可选）→ 对账/逐字节 `render_legacy` → `glossary.backend=shadow`（读/写 legacy；后台同步器把 legacy 变化幂等同步到 catalog；旁路比较并写 `glossary.shadow_divergence` 事件/计数，不改变返回结果；`sync_gap` 阻断）→ 用户批准 cutover（`library`）→ Bake 期监控 → Gate 4 后另行授权清理旧表。
  - B4.6 回退/反向导出工具：`export_project_views_to_legacy`（cutover 后把 catalog 中库/导入/冲突解决/项目 override 变更按项目视图还原为 legacy `GlossaryTerm` 列表写回旧表并写报告/校验和）必须在 cutover 前实现并演练；迁移台账/校验和/报告不含绝对路径/主机名/用户名（GLOSSARY_MIGRATION_PLAN §10）。
  - B4.7 UI/CLI 接口适配（B4 只做必要 API/数据契约与最小 CLI 子命令；完整 M:N 管理界面与交互在 B6）。
- **前置依赖**：B0；B1.1（TD-02 抽取语义）与 B1.2（usage 不干扰）；B2.1/B2.2/B2.3（存储端口/迁移/备份工具）；ADR-S4-09/10 与用户术语共享/覆盖语义（PD-07/Q-P6）、迁移计划与目录/备份范围批准；`GLOSSARY_*` 设计定稿；术语历史/多义项（sense）/标题自动入库是否纳入首批范围需用户确认（GLOSSARY_TARGET §9）；B6 的完整 UI 依赖 B4.2 冻结接口。
- **实施步骤**：①B4.0 冻结模型/接口/迁移/顺序规则与不变量测试（M-01…M-14 先写为未来验收用例）；②新增只增 schema 与仓储/服务（未接调用方）；③实现回填（幂等、可重入、dry-run/台账）与影子比较器/同步器；④改调用方走端口并接任务 pin（每处保留 legacy 开关/兼容）；⑤默认库/绑定迁移与 `shadow` 观察，影子差异为 0/已解释且 `sync_gap`=0；⑥实现并演练反向导出工具，获用户批准后按宿主 cutover（Desktop/CLI/Web，顺序按批准）；⑦保留旧表只读、监控 Bake 期；⑧独立审阅 + 证据。
- **数据迁移要求**：**最高风险迁移**（详见 [GLOSSARY_MIGRATION_PLAN.md](../glossary/GLOSSARY_MIGRATION_PLAN.md)）。先备份/导出旧术语（`glossary.db` 连同 `-wal` 一致性副本、每项目 `state.sqlite3`、PG `pg_dump`/快照、`workspace-publications`、`precision/`；校验和 + 恢复演练；Gate 0 要求无运行中/排队任务且已恢复 `workspace-pending`）；新增独立 catalog 文件/PG `glossary_*` 表，不修改/删除旧 `glossary`/`term_conflicts` 及 `glossary.db`；每项目生成默认库/link 并保留 `rowid`/`insertion_id` 顺序与全部字段（`source` 原样、`source_key=NFKC+casefold+strip`、空 target/未知 status/非法 JSON 阻断并报告；`note` 解析为 fact/legacy 行并校验 `guidance()` 重建一致；`aliases` 原序；`term_conflicts` 原 `resolved`/时间；`first_chapter`/`updated_at` 保留）；回填幂等可重复（台账 `(source_kind, source_project_id)` 唯一映射库，行级 `(entity_kind, legacy_key)` 幂等，源变化默认 error 不覆盖）；影子窗口读/写 legacy + 后台幂等同步（无静默双写）；cutover 前必须实现/演练反向导出工具；备份/恢复顺序先 catalog（含快照）再项目（含 pin）；pin 指向缺失快照报 `GlossarySnapshotMissing`，不静默用最新；不搬迁用户数据到仓库；旧表在 B4 不删除。
- **测试要求**：GLOSSARY_MIGRATION_PLAN §11 的 M-01…M-14（单项目 SQLite/PG 迁移、重复运行 `unchanged`、崩溃重跑、大小写/全半角碰撞、孤儿/重复冲突/非法输入、笔记重建、影子同步与 `sync_gap`、cutover 冒烟翻译/标题/Review/Precision 各一、反向导出回滚、合并模式/覆盖、已删项目/空库/无语言/工作区 pending、备份恢复、安全）全部以合成 fixture 编写（不触真实数据）；术语域单元/仓储契约（SQLite/PG）与匹配/渲染/冲突/notes 回归；旧新有效视图逐字节/逐字段/顺序/指纹 parity + 边界（重复、冲突、别名、空 note、多语言、ruby、长标题）；`render_legacy` 与基线 `render_glossary`/`render_term_notes` 逐字节 golden；影子比较差异/同步失败/反向导出注入；回填每个项目事务边界/崩溃点重试；任务 pin（库修改后旧任务续跑读旧 pin、新任务读新快照、显式 re-pin 事件、pin 缺失报错）；M:N 场景（多库优先级、同优先级 `library_id` 决胜、跨库冲突、锁定 release、override replace/suppress/add、删除库/解绑/删除项目、孤儿 link/`prune`）；pipeline/审阅/Autofix 在 legacy/shadow/library 模式下请求/缓存身份/输出 golden；`GlossaryExtractor` 无 Storage 依赖的边界测试；隔离 PG + SQLite + Desktop 临时数据根；项目导出导入；备份/恢复/回滚演练；全量回归 + 性能（快照构建/渲染/指纹成本）相对 B0 基线。
- **验收标准**：Gate 2 对账 100% 通过（计数、校验和、逐项目 `guidance`、`render_legacy` 逐字节一致、冲突 open/resolved 计数一致）；Gate 3 影子窗口零阻断差异、无 `sync_gap`；cutover 后旧项目有效术语视图（顺序/字节/指纹）与基线一致，运行中任务仍读旧 pin；`glossary.backend` 三模式可切换，反向导出/回退演练成功且新数据不丢；无术语丢失/重复/冲突静默覆盖；删除项目后库/快照/审计仍可读；三端契约/错误码一致；pipeline/review 不再直接依赖 `GlossaryStore`/`Storage` 术语细节；旧表保持只读完整；性能不超基线约定阈值；独立审阅通过。
- **风险等级**：高（数据迁移、翻译质量/成本、缓存身份）。
- **回滚方式**：`glossary.backend` 三态开关（默认 `legacy`；由组合根/配置生效）；`shadow` 期 legacy 从未被改写，设回 `legacy` 即可（catalog 可保留供重跑）；cutover 后 Bake 期内设回 `legacy` 并先运行反向导出工具（`export_project_views_to_legacy`）把 catalog 变更同步回旧表，旧 pin 任务继续只读快照，新任务在 legacy 下启动（需用户知晓提示顺序可能按快照 `position`）；Bake 期后不再支持直接回滚，只能从备份恢复或从 catalog 导出重建；新库文件/表不删除；不删除任何旧术语数据/备份；回退触发条件/责任人见风险计划与 GLOSSARY_MIGRATION_PLAN §8。
- **完成条件**：B4.0–B4.7 按批准范围完成；M-01…M-14 与实际迁移脚本/演练证据齐全；影子/cutover/反向导出回滚与 PG/SQLite/Desktop 证据；M:N 语义按用户批准实现；独立审阅无 Blocker；TD-02/25 相关证据更新（后续 PR）。
- **关联**：ADR-S4-09、ADR-S4-10、ADR-S4-01（Prompt/缓存身份）、ADR-S4-03；TD-02/25/12；PD-07；R4-07、R4-08、R4-11、R4-22；[TERMINOLOGY_SYSTEM.md](../../knowledge/translation/TERMINOLOGY_SYSTEM.md)、[GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md](../../audit/glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)、[GLOSSARY_TARGET_ARCHITECTURE.md](../glossary/GLOSSARY_TARGET_ARCHITECTURE.md)、[GLOSSARY_DATA_MODEL.md](../glossary/GLOSSARY_DATA_MODEL.md)、[GLOSSARY_PROJECT_RELATIONSHIP.md](../glossary/GLOSSARY_PROJECT_RELATIONSHIP.md)、[GLOSSARY_MIGRATION_PLAN.md](../glossary/GLOSSARY_MIGRATION_PLAN.md)、[GLOSSARY_API_AND_INTERFACE_DESIGN.md](../glossary/GLOSSARY_API_AND_INTERFACE_DESIGN.md)。
- **状态**：planned / not started。

### B5 EPUB 功能裁剪（planned / not started；大部分子项为条件性）

- **目标**：让产品与代码边界真正围绕 EPUB 核心，同时不擅自删除用户能力：按 [OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) 的 I0–I5 分阶段做“D0 基线/决策 → 安全清理 → 能力注册表+懒加载（不改依赖）→ extras/可选安装 → 可选阶段/宿主收敛 → 仅执行已批准的删除/归档”。所有功能去留/默认启用/删除均由用户对 ADR-S4-05/06/07/08 与 PD-01…PD-10 的明确决定驱动。
- **涉及模块**：`packages/core/wenyi_core/formats/**`、`packages/core/wenyi_core/formats/documents.py`、`formats/assemble/writer.py`、`formats/ingest/segmenter.py`、`rust/src/**`（编译特性/注册，暂不移动模块路径）、`packages/core/wenyi_core/{engine.py,project.py,__init__.py,pipeline/*}`（SDK 边界）、`packages/core/pyproject.toml`、`packages/cli/pyproject.toml`、`apps/desktop/{backend/wenyi_desktop/*,src/*,frontend/*,Cargo.toml,tauri*.json}`、`apps/web`/`packages/ui` 的格式/能力 UI、`packages/backend/wenyi_backend/routers/{configuration.py,glossary.py}`、`packages/shared-schema`、`.github/workflows/*`、`scripts/dev/desktop_sidecar.py`、`scripts/release/*`、`scripts/maintenance`/D0 脚本、格式/SDK/打包测试与文档。
- **具体修改范围**：
  - B5.0（I0/I1，可先做、低风险、需用户批准后执行）：记录 I0 决策与 D0 基线（B0.8）；R-01 旧 Python EPUB 死模块清理——先把 6 个测试文件中仍有效断言迁到原生/端到端 EPUB 测试，再删除 `formats/ingest/{epub_contexts,epub_toc,epub_package}.py`、`formats/assemble/{epub_navigation,epub_presentation}.py` 及其专属导入（`formats/assemble/epub_package.py` 是活代码不要删；5 文件物理行约 826、4 主模块非空行约 613）；R-02 未使用前端依赖（`zod`/`react-hook-form`/`@hookform/resolvers`/`react-dropzone`）先全仓复查再移除并更新 `pnpm-lock.yaml`；不得借清理顺手改行为/TS 版本（R-03 单列）。
  - B5.1（I2，契约化与懒加载；**不移动依赖、不删功能、不改默认行为**）：新增纯能力注册表（组件 id 如 `format.pdf`/`format.docx`/`format.epub`/`stage.review`/`stage.autofix`/`export.anki`/`provider.*`，方向/扩展名/依赖/缺失提示；只读查询接口名称待 ADR 定稿）；类型化不可用错误（草案 `OptionalComponentUnavailable`，API 映射 `optional_component_unavailable`，建议 409/422 待 API 设计定稿）；去除急切导入：`formats/documents.py:30,35-36`（`pdf_babeldoc`/`pdf_bridge`）、`formats/assemble/writer.py:32`（`pdf_writer`→`pypdf`）、`formats/ingest/segmenter.py:18`（`pdf_reader`）、`routers/glossary.py:14`（`glossary.anki`）改为按需懒加载；`load_document`/`assemble`/`documents.read/write` 查表后懒加载对应适配器（EPUB 内置，其余为可选适配器模块）；`/capabilities`（`routers/configuration.py:36-47` 静态常量）改为从注册表派生（`available` 四态草案 `available/installed/needs_config/disabled`），UI `CreateProject.tsx`/导出/设置页继续消费 `caps`，CLI `--help`/错误与能力一致；`native_drop.rs` 扩展名白名单与后端同源（或由后端校验）；**不移动 `formats/*` 模块路径、不拆发行包、不新增架构豁免**。
  - B5.2（I3/I4，按用户决策的 extras/可选阶段/宿主收敛）：PDF/MinerU 按 ADR-S4-05 + PD-01（先把 `pypdf`/`latex2mathml`/`markdown-it-py`/`mdit-py-plugins` 移入可选 extra 草案 `wenyi-core[pdf]`，同步 `uv.lock`、`Dockerfile.api`、CLI/sidecar 收集清单、`check_backend_packages.py`；默认是否捆绑由用户定）；BabelDOC 按 ADR-S4-06 + PD-02（客户端/插件可选、固定可信版本或签名清单、默认 loopback、旧安装清理 C-07、错误码稳定）；非 EPUB 按 ADR-S4-08 + PD-06（可选适配器 + 能力/懒加载，是否默认启用逐格式待定；保留共享 `markup/`、`text/`、`bs4`/`html5ever`、`rust` 共享核心）；Review/Autofix 按 PD-05 做仓内可选阶段（K6：保留算法/数据/恢复不变量；未启用时不加载步骤/模板、不写 `reviews/`，已有产物可只读查看；默认值未批准前不改）；Anki 按 PD-09 懒加载/能力位；SDK 按 ADR-S4-07 + PD-03 冻结保留公开 façade、不拆包/不移模块路径、是否收缩由用户批准；Provider extras 按 PD-08；Web/Desktop 更新/通知/诊断按 PD-04/PD-10。
  - B5.3（I3/I4 打包与 CI）：Core/CLI/Desktop/Web 最小安装/构建矩阵（默认档无 extras、完整档含 `wenyi-core[pdf]` 等）、wheel/sdist/资源检查、CLI 帮助与最小流程、Desktop sidecar 打包/启动/能力报告、Web 镜像依赖最小化（仅 Web/共享运行依赖）、AGPL/许可证扫描、Desktop 控制面/格式能力错误码与 schema 同步（与 B6 协调）；优先扩展现有 job，不新增无边界工作流。
  - B5.4（文档与 UI 能力声明）：README/docs（用户/参考/格式/SDK 中英同步）与 UI 明确哪些是核心/可选/未安装；未安装可选组件时隐藏/禁用入口或给出可操作安装/启用提示而非 `ImportError`/崩溃；旧项目可列出/查看/导出已有译文；诊断/CLI 显示可用组件表。
  - B5.5（I5，仅经用户明确批准的删除/移除/归档）：提供弃用窗口、只读/导出、迁移说明、测试调整与回滚包；同步删除/归档代码、Rust feature、依赖、工作流、文档、第三方声明；未获批则不进入。
- **前置依赖**：B0（含 B0.8 D0 基线）；B2（端口/迁移/打包测试基础）；B4（术语接口已冻结，避免格式/术语交叉改动）；ADR-S4-05/06/07/08 与 PD-01/02/03/04/05/06/08/09/10、D-05/D-06/D-09 的用户决策（I0 需要 PD-01/02/04/05/06/08 方向）；R-01 断言迁移完成；B6 的 UI 能力声明需协调；不依赖整书重写。
- **实施步骤**：①I0：记录用户决策与“不做清单”、D0 基线可复现、形成契约名/extras 名/错误码 ADR 决策；②I1：R-01/R-02 清理（独立小 PR）；③I2：能力注册表 + 类型化错误 + 懒加载（默认全集/输出字节不变；先跑 `sys.modules` 断言）；④I3：按 PD 结果把 PDF 专属依赖移入 extras 并同步打包清单/锁/文档；⑤I4：可选阶段/宿主收敛（Review/Autofix、Anki、Web、Desktop 更新器等按决定）；⑥I5：如获批删除/归档（弃用公告 → 只读/导出工具 → 移除 → 清理）；⑦独立审阅 + 证据。
- **数据迁移要求**：隔离/保留阶段无数据迁移；默认装配/格式列表变化不得改写已有项目数据；旧 `pdf_backend`/`babeldoc_bridge_url`/`terminology_context` 等配置字段在兼容窗口内可解析（不被静默改写）；BabelDOC 缓存按 B2.4 旧读新写；插件旧安装/下载清理不得删除当前或回滚所需版本；若未来批准删除某格式：已存在项目的状态文件/导出保留只读或离线导出路径，绝不静默删除；SDK `Project` SQLite 若移除需导出/只读方案；默认值/提示词/缓存身份不随隔离改变（E-04/TD-25 另行版本化）。
- **测试要求**：I2 必测：默认档（无 extras）`import wenyi_core`、`import wenyi_core.formats.documents`、`import wenyi_core.formats.assemble.writer`、`formats.ingest.segmenter` 后 `sys.modules` 不含 `pypdf`/`latex2mathml`/`mineru_*`/`pdf_bridge`/`pdf_babeldoc`（运行断言；当前为 `INFERRED` 目标）；`.pdf`/`.docx` 等未启用时返回类型化能力错误且不创建项目状态/半初始化 manifest/不写缓存；`import wenyi_core` 不因缺可选组件抛错；`/capabilities` 与注册表/CLI 帮助/UI 一致；完整档（安装 extras 后）原 PDF/BabelDOC 测试全部通过且行为/提示词/缓存/输出字节与基线一致；无 extras 最小 Core/CLI/Desktop 安装/启动/EPUB 全流程冒烟；各 extras 组合矩阵；Desktop sidecar 打包/启动/能力报告；Web Docker 只含 Web/共享依赖、无 Desktop 标记；AGPL 依赖扫描；`PIPELINE_FORMAT_IMPORTS` 等豁免只减不增；R-01 删除后原生路径断言等价；旧配置/旧缓存兼容用例；文档/链接/构建检查；打包产物大小/依赖集合与 D0 对比（需实际测量，不虚构）。
- **验收标准**：I0 决策/基线可复现；I2 导入副作用断言通过、能力清单与真实可用组件一致、缺组件错误可操作；最小 EPUB 核心可安装/运行且所有保留功能行为不变；用户未批准的能力未被删除/默认关闭；I3/I4 隔离后的包/依赖/体积/启动数据有实测基线对比（未测量不得写收益）；打包矩阵在批准环境实际通过；BabelDOC 若不删除则供应链风险按批准方案缓解；R-01/R-02 完成且测试诚实；文档同步；无新增架构豁免/模块路径移动/拆包。
- **风险等级**：中高（条件性；打包/跨平台/依赖/许可证/PyInstaller 收集不确定性；删功能不可逆风险最高，故严格门控）。
- **回滚方式**：I2 回退能力注册表/懒加载 PR（原导入路径恢复、功能不变）；I3 把依赖移回必需项/恢复打包清单并由包管理器重新生成锁文件；I4 配置/功能开关切回并恢复路由/CI（不删数据）；隔离阶段可选模块仍在仓库；默认装配可恢复全集；缓存/插件清理不删活动/回滚所需；已批准的 I5 以“前一版本仍可用”为回滚包，旧版本保留一个迁移/弃用窗口；任何删除前导出/只读能力先就绪；不删除用户数据/备份。回滚不新增架构豁免、不手工改锁文件。发布/签名/更新源治理（D-03/D-09/PD-10）不随此批次自动进行。
- **完成条件**：B5.0 完成；B5.1–B5.4 按用户批准范围完成并验收；B5.5 仅列批准项并逐项完成迁移/回滚包；打包矩阵与 D0 对比证据齐全；独立审阅无 Blocker。
- **关联**：ADR-S4-05、ADR-S4-06、ADR-S4-07、ADR-S4-08（辅助：ADR-S4-03/04/09/10）；TD-05/06/08/16/17/20/21/33/34；PD-01…PD-10；R4-12、R4-13、R4-14、R4-15；[REMOVAL_PROPOSALS.md](../removal-proposals/REMOVAL_PROPOSALS.md)、[EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md](../../audit/feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md)、[FEATURE_PRUNING_MATRIX.md](../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md)、[DEPENDENCY_REMOVAL_IMPACT.md](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md)、[OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md)。
- **状态**：planned / not started。

### B6 前端与交互（planned / not started）

- **目标**：把前后端契约、错误码、事件失效/轮询与 query key、运行时校验与关键交互（术语 M:N 绑定/冲突/历史、任务/导出租约状态、错误展示）做成可验证、可兼容演进的系统，并补齐 E2E/前端基准。
- **涉及模块**：`packages/ui/src/{api,lib,platform,features,i18n}/**`、`packages/shared-schema/src/**`、`scripts/contract/**`、`packages/backend/wenyi_backend/{routers,schemas,errors,application,ws?}/*`、`apps/api/wenyi_api/**`（错误码/DTO 相关）、`apps/web/src/**`、`apps/desktop/frontend/src/**`、`apps/desktop/backend/wenyi_desktop/{updates.py,routers/*,schema_export.py}`、`packages/ui/tests/**`、`apps/*/tests/**`、`docs/development/frontend.md`（若后续授权）。
- **具体修改范围**：
  - B6.1 契约与错误：错误 envelope 统一为稳定 code + 安全 message + 兼容 detail；Desktop 隐藏控制路由（`/desktop/updates/*`、`/desktop/plugins/babeldoc*`）走 schema-only 导出生成 TS 类型（运行时 OpenAPI 仍可隐藏，保持既有测试意图）；`packages/ui/src/api/client.ts` 方法/路径与生成类型一致性检查；运行时边界校验（优先复用/评估现有依赖，若引入新库需单独批准）；`X-Error-ID` 关联与错误本地化；`/capabilities` 从 B5 能力注册表派生（含 `available` 状态），错误码映射 `optional_component_unavailable` 等，UI 按能力隐藏/禁用可选组件入口并给安装/启用提示；CLI 输出与能力一致。
  - B6.2 状态同步：类型化 query key 工厂与单一“事件→失效 keys/轮询策略”注册表（Web/Desktop 共用）；修复 `chapterIssues` 漏失效/清理遗留 `"review"` key；WS 事件带版本/项目/运行身份与单调序号或游标、重连/补齐/对账语义；把散落 19 处 `refetchInterval` 收敛到策略表；前后台 reconcile 与 `chapterWindow` 例外保持明确；对轮询做请求峰值基准。
  - B6.3 术语交互：按 B4 冻结 API 实现库管理/绑定（添加/移除/`priority` 数值小优先/`enabled`/`pin_policy=follow|pinned`/锁定快照）、项目覆盖 `replace/suppress/add`、跨库冲突/裁定/历史展示（若 B4 包含历史）、导入导出（json/csv/apkg）、项目创建/导入时的库选择（按用户批准 PD-07/Q-P6 语义）；运行中任务 pin 与 re-pin 的显式确认/事件提示；`glossary.backend=legacy|shadow|library` 模式在 UI 有明确回退到 legacy 术语视图；pin 缺失（`GlossarySnapshotMissing`）提示重建与可操作错误。
  - B6.4 任务/导出/项目状态 UI：新状态投影/租约/取消/超时/失败清理的可解释展示（`leased/pausing/cancelling/cancelled` 等按服务端投影映射；不显示内部 epoch/token）；导出取消失败/清理中状态；Desktop 更新备份失败等错误 code 映射（TD-29 修复）；删除墓碑/删除中项目状态展示（不展示可操作但损坏的项目）；旧状态投影兼容窗口。
  - B6.5 E2E/前端性能：Playwright mock API/WS 覆盖完成/恢复/重连/回填、术语绑定/覆盖、错误 code、备份失败、可选组件不可用状态；`chapterIssues` 回归；性能项目对比 B0 请求峰值；打包 WebView 真实冒烟清单（与 B7 发布门禁协调，不用 mock E2E 冒充）。
- **前置依赖**：B1.4（安全错误摘要）、B2（读模型/迁移/墓碑）、B3（Job/导出租约/契约与状态投影）、B4（术语 M:N/历史 API）、ADR-S4-12 批准；D-04 若涉及 Web 鉴权；B5 的能力声明（格式/可选组件未安装时 UI 状态）可并行但格式列表需同步。
- **实施步骤**：①先契约/错误码/生成 schema 与 `chapterIssues` 修复（低争议、独立 PR）；②事件 envelope/游标与失效注册表（服务端+共享 UI，两端适配/测试）；③运行时校验；④术语 M:N/状态 UI（按 B4 API）；⑤E2E/性能/WebView 冒烟；⑥独立审阅 + 证据；旧协议字段至少保留一个兼容窗口。
- **数据迁移要求**：前端无本地权威数据迁移；持久偏好（`localStorage`/Desktop 原生设置）键/语义保持；Web token 存储策略随 D-04（若改为更安全存储需兼容/迁移说明）；不在 WebView 存储密钥；API/WS 变更只加字段/新版本，不删除旧字段；ws 协议版本与 Desktop/Web 同版本发布、回滚混用需版本协商。
- **测试要求**：`pnpm check:schema`/生成漂移检查、两端 `typecheck`/`build`、`test:frontend-boundaries`、共享 UI Node 测试、Playwright Web/Desktop（mock API/WS）新增场景、可访问性/键盘焦点回归（对话框/选择器/术语编辑）、错误哨兵不进 UI/URL/日志、WebSocket 重连/乱序/重复/丢帧/后台恢复模拟、运行时校验正反例、前端性能基准（请求数/长任务/首屏/轮询峰值、事件页大列表）；真实打包 WebView 冒烟作为独立 nightly/release 手工或自动化项，未运行须注明。
- **验收标准**：`chapterIssues` 在项目完成/恢复后正确刷新；Desktop 控制面调用均有生成类型/稳定错误码且备份失败等有本地化展示；前端对已知旧字段兼容且对非法响应有明确降级；事件失效注册表覆盖全部 snapshot/轮询查询键（表驱动测试）；WS 断线重连/游标补齐无陈旧/重复状态；术语 M:N/冲突/历史 UI 通过 E2E；新旧协议兼容窗口内旧客户端参数测试通过；B0 前端基准无显著退化；真实 WebView 未验证项明确列出。
- **风险等级**：中。
- **回滚方式**：协议 v2 由服务端+客户端版本开关控制，保留旧事件字段/旧失效路径；注册表/UI 改动可按子项回退（老 query key 别名兼容）；生成 schema 可回退旧快照；术语 UI 回退到旧术语页（B4 legacy 模式）；本地偏好不破坏；API 只增字段；不涉及用户数据删除。
- **完成条件**：B6.1–B6.5 完成并验收；新协议/注册表/错误码测试与 E2E 通过；前端性能与基线对比；真实 WebView 冒烟按计划执行或明确未执行；独立审阅无 Blocker。
- **关联**：ADR-S4-12、ADR-S4-13、ADR-S4-09/10、ADR-S4-08（格式能力）；TD-27/28/29/31/32/34；R4-15、R4-18、R4-19；[FRONTEND_ARCHITECTURE.md](../../knowledge/frontend/FRONTEND_ARCHITECTURE.md)、[TESTING_AND_CI.md](../../knowledge/engineering/TESTING_AND_CI.md)。
- **状态**：planned / not started。

### B7 架构整合与清理（planned / not started）

- **目标**：在前序批次稳定运行一个发布窗口后，按退出标准移除兼容层/旧路径（仅获批项）、收紧架构边界与性能/回归门禁、同步文档，并用实际指标评估“继续 Route B 还是进入受门禁的整书重写可行性”。
- **涉及模块**：全仓库受影响的兼容路径（`storage/*` 旧外观/路径属性、旧 Job/Export 状态分支、旧术语表/legacy 模式、旧协议字段、旧旧格式分发静态列表、SDK 已批准移除项等）；`packages/core/tests/test_architecture_boundaries.py`、`packages/backend/tests/test_backend_boundaries.py`、`packages/ui/tests/*`、`.github/workflows/*`、`justfile`、`docs/**`、`maintenance/**`（后续授权 PR 更新状态/证据）。
- **具体修改范围**：
  - B7.1 兼容退场（逐项、逐批准）：移除已超过退出窗口的旧实现/旧表读取/旧字段/旧模式（例如旧术语表只读/旧 `glossary.db`/旧 `state.sqlite3` 术语表/旧 PG `glossary`/`term_conflicts`（仅在 GLOSSARY_MIGRATION_PLAN Gate 4、Bake 期满、无 pin 引用且用户批准后）、`FileArtifacts` 默认、旧状态恢复分支、旧协议字段、旧静态格式分发兼容、旧 SDK 名称/项目（若 PD-03 批准收缩）等），每项必须满足“无调用方/无数据仍依赖/有导出或只读归档方案/用户批准”；不删除备份或历史数据。
  - B7.2 架构边界收紧：`FILE_STORAGE_PATH_GAPS`、`PIPELINE_FORMAT_IMPORTS`、`AGENT_PIPELINE_EXEMPTIONS` 等豁免清零或只保留经批准项；防止新 ambient/反向依赖；API/WS/Desktop schema 与错误码一致性；跨语言（Rust/Python/TS）契约/fixture 覆盖（TD-20 的 `.pyi`/payload 一致性、fuzz 最小语料按用户批准纳入）。
  - B7.3 门禁与 CI：按 B0 基线把关键性能/故障注入/打包/WebView 冒烟按批准阶段设为报告/阻断；修复 Playwright 缓存键、flake 可见性、缺失 lint/format/clippy 等（TD-32，按用户批准范围与基线 allowlist）；不把未运行的测试算通过。
  - B7.4 Route B/重写评估：汇总 B1–B6 的可靠性指标（故障注入通过率、恢复/重复执行/双计缺陷数、未解决不变量违例、基准趋势、变更/缺陷数据、未闭合接口问题），按 §4 门禁决定“继续 Route B”或“向用户申请启动 G 程序”；本批次不自动启动重写。
  - B7.5 文档/运维：同步知识库/决策状态（仅用户批准后）、迁移/备份/恢复手册、发布检查表、支持范围与已知限制。
- **前置依赖**：B1–B6 完成且至少经过一个稳定发布窗口；旧路径退出条件有指标/调用方证据；每个清理项需用户批准；B7.3 的 lint/format/clippy/性能阈值需用户确认范围；G 评估需 B0 基线与 B1–B6 实际证据。
- **实施步骤**：①收集退出窗口指标与调用方/数据残留审计；②逐项候选取舍并获用户批准；③先做“无数据风险”的清理与边界收紧；④执行有数据兼容的退场（保留导出/回滚版本）；⑤跑完整验证矩阵并基准对照；⑥形成 Route B/重写评估报告，交用户决定；⑦独立审阅 + 证据。
- **数据迁移要求**：退出清理如涉及旧数据（旧术语表、旧状态列、旧 artifact 版本），先确认退出窗口内无活跃项目依赖，提供导出/归档路径与回滚版本；物理删除仅在用户明确批准并保留备份后进行；不删除备份/日志/账本历史；离线/旧格式导出保留期按计划；迁移脚本最后再清理，不先行。
- **测试要求**：全量离线 Python/Rust/前端/契约/打包/隔离 PG-Redis 集成；架构边界零新增豁免；故障注入与故障恢复矩阵回归；性能基准对比 B0（报告 p50/p95、内存、锁等待、查询次数、payload 等）；迁移/回滚演练；文档/链接构建；若纳入 lint/format/clippy 则用基线 allowlist 逐项收紧。
- **验收标准**：获批清理项全部完成且无回归；豁免列表只减不增；全量验证矩阵在允许环境中实际通过（含 PG/Redis 与打包 smoke）；性能/可靠性相对 B0 与各批次无未解释退化；Route B/重写评估报告经用户审阅；无未关闭的 Blocker/高风险项；文档与实现一致。
- **风险等级**：中（清理类变更本身可控，主要风险是过早删除/测试不足/性能门禁噪声）。
- **回滚方式**：每个清理项保留上一发布版本/标签可回退（由发布流程保证，不在本阶段执行 Git 写操作）；数据退场先归档/导出；旧实现可在需要时从上一版本恢复，但不得重新引入已确认的安全漏洞（需评估）；性能门禁可降回报告模式；不删除备份；回滚步骤写入每项 PR 说明。
- **完成条件**：B7.1–B7.5 完成；所有清理经批准与验收；完整验证与基准归档；Route B/重写决策记录（用户未决定则为待决）；独立审阅无 Blocker。
- **关联**：全部 ADR-S4-01…14；TD-09/11/12/13/14/18/19/20/21/22/23/30/31/32/33/34/36；R4-11、R4-14、R4-20、R4-21、R4-22；[TRANSLATION_REWRITE_FEASIBILITY.md](../refactoring/TRANSLATION_REWRITE_FEASIBILITY.md)。
- **状态**：planned / not started。

---

## 4. 翻译核心整书重写可行性（Gated Program，不是普通批次）

**定位**：ADR-S4-01 推荐的 Route B 是默认路线；整书重写（替换翻译/审阅编排核心实现）不是 B0–B7 中的任何可顺手执行的重构，而是一个**受门禁触发的独立程序 G**，默认不启动。可行性研究/设计与门禁见 [TRANSLATION_REWRITE_FEASIBILITY.md](../refactoring/TRANSLATION_REWRITE_FEASIBILITY.md)（本文件只定门禁/结构，不复制其全部内容，也不预设结论）。

- **Route B 的进入前置门（可行性文档 G0–G4；未满足前不做大规模替换）**：G0 基线可运行（隔离环境实际跑通 Core 测试、关键前端 E2E 与隔离 PG/Redis 集成；记录通过与跳过清单；当前全部未运行）→ G1 缺陷复现（至少 Q-01/Q-02/Q-05 在测试中复现或有明确反证）→ G2 契约冻结（提示词/wire/缓存身份 golden 自动可比、三后端状态契约矩阵存在、相关 ADR 获批准）→ G3 性能基线（Desktop 列表/并发、导出内存/耗时、Web pool/锁等待、SQLite 写延迟有基线）→ G4 分批授权（每批单独授权/PR/回滚）。对应本路线 B0（B0.1–B0.8）/B1 与后续各批的验收。
- **启动 G（整书重写）的触发条件（需同时具备“Route B 已执行/评估”与下列证据之一，并由用户批准；全部为 `PROPOSED`）**：
  - T-1 可靠性/结构门禁失败：B1–B3（及必要 B4）后仍存在无法通过端口/局部替换解决的可复现数据丢失、重复计费、重复执行、恢复错误或未解决的不变量违例，且有故障注入/隔离环境证据。
  - T-2 基准门禁失败：在相同夹具/环境下，Route B 后仍无法达到用户批准的性能/内存目标，且有基线/剖析证据表明瓶颈由核心结构导致（非推断）。
  - T-3 设计层缺陷/产品需求：主流格式或真实模型上的质量/保真缺陷被证明是设计层不可修（现有数据模型缺失必要信息），且有用户/产品明确要求；或可维护性证据（变更缺陷率、恢复类事故、结构度量）表明 Route B 边际收益低于重写风险。
  - T-4 兼容面可放弃：用户明确决定放弃对现有用户状态/历史缓存的部分或全部兼容（如仅保留导入导出），使迁移成本显著下降；或用户明确要求重写。
  - T-5 契约冻结/双跑可行：能为公开模型、格式输出、Prompt 字节、路由/缓存身份、状态/事件格式建立可自动对照的 golden/回放/双跑机制；新核心可与旧核心并行/影子运行、按项目/功能开关切换、回滚不丢数据（可行性文档 §6.2）。
  - T-6 资源/授权/合规可行：用户明确批准独立预算、时间窗与数据/成本影响（真实模型调用回放评估如需调用须另批预算与授权）；GPL/AGPL 边界可行。
- **若获批，程序阶段（`PROPOSED`，对齐可行性文档 §5.1/§6）**：R0 可行性/契约冻结与基线补强（冻结兼容面：提示词字节、wire 请求体、缓存身份、导出格式、File/SQLite/PG 状态布局、合成书与隔离服务基线）→ R1 并行原型（只读旧数据/只写隔离存储，不改生产路径）→ R2 影子/回放对照（同一输入比对新旧译文结构、Prompt 字节、审查/修复结果、适用时用量、性能/恢复/回滚场景）→ R3 受控切换（按用户/项目/宿主，开关+迁移/双写/双读）→ R4 稳定期与旧路径退出（单独批准）。
- **不智/禁止**：不得在 B1–B6 中夹带“顺手重写模块/替换引擎”；不得在尚无运行测试/基准/隔离 PG·Redis·Desktop 验证时因代码“看起来旧/大/乱”就重写；不得试图同时重写调度、账本、Provider、存储端口与全部格式/导出；不得以“重写”为名改变产品决策（PDF/BabelDOC/SDK/Web/非 EPUB/术语语义）或引入未批准的新框架/服务；不得把外部服务/供应商/用户数据的不确定性当作重写能自动解决的问题。
- **状态**：`planned / not started`（默认不启动；Route B 前置门 G0–G4 也尚未满足，均为待执行）。

---

## 5. 最先编码任务（B0 + B1 首批；已授权后才可实施）

> 以下为未来获得批准后的执行清单，**本阶段未执行**；文件路径中新增文件为建议落点，最终以实施 PR 设计为准；已有文件/符号为基线近似。每项先写失败/保护测试再改业务代码；工具/测试项不需产品决策，业务修复项需对应批次批准。

1. **S4-B0-01 确定性夹具与脚本化 FakeClient**（B0.1）：新增 `packages/core/tests/s4_support/fixtures.py`（`synthetic_epub`、`scripted_fake_client`、`make_text_fixture`）与 `packages/core/tests/test_s4_harness_smoke.py`。验收：两次独立临时目录运行生成相同归一化内容；零网络/零仓库写入/零真实书稿；FakeClient 支持成功、429、超时、坏 JSON、截断、空 usage 等脚本响应。关联：B0、B3/B4 前置。
2. **S4-B0-02 故障注入工具**（B0.2）：新增 `packages/core/tests/s4_support/faults.py`（`FaultPlan`、`CrashInjected`、包装存储/锁/Fake 响应的注入器）。验收：可在不修改业务内部逻辑的情况下注入“用量 prepare 后/发布前、章节发布 journal 前后、Autofix 发布中、Workspace publish 中、Web 删除 rmtree 前后、导出发布前后”等崩溃点；测试自身覆盖这些点并用于 B1/B2/B3。
3. **S4-B0-03 状态导出与备份校验工具**（B0.3）：新增 `scripts/maintenance/export_project_state.py`（`export_state`、`verify_export`，File/Desktop 临时根/隔离 PG 适配；输出 manifest+逐文件哈希+计数，排除凭据/密钥）。验收：对临时夹具导出后能在新临时目录恢复并逐项比对哈希/计数；拒绝把输出写入源目录/仓库；不扫描真实用户目录；用例只用合成数据。
4. **S4-B0-04 观测指标基线**（B0.4）：在 `packages/backend/wenyi_backend/metrics.py` 现有指标（`wenyi_tasks_total`、`wenyi_llm_retries_total`、`wenyi_task_cancel_drains_total`、`wenyi_queue_depth`）旁新增规划中的 lease/恢复/锁等待/用量冲突/术语迁移指标与发射点（平台适配器/端口层），测试 `packages/backend/tests/test_s4_metrics.py`。验收：无高基数标签/原文/路径/密钥；Web 与 Desktop 计数实现各自测试；缺失/失败不伪造 0；不改变业务逻辑。
5. **S4-B0-05 基准采集器与基线运行手册**（B0.6）：新增 `scripts/bench/s4_bench.py`（`FixtureSpec`、`EnvFingerprint`、`BenchmarkRecorder`、`run_suite`），覆盖合成 EPUB 小/中/大、导出、项目列表 10/100/1000、设计中的 WS/HTTP mock；输出带 commit/OS/CPU/RAM/后端/夹具哈希/冷热/迭代/原始样本的 JSON；验收：不伪造数值、未运行不产出基线、支持只读/显式输出路径，测试 `packages/core/tests/test_s4_bench_harness.py` 验证记录格式与夹具确定性。
6. **S4-B0-06 存储契约测试骨架**（B0.5）：新增 `packages/core/tests/s4_support/storage_contract.py`（共享用例 mixin：缺失对象异常、嵌套 `state_lock` 回滚、用量 journal 原子性/恢复、并发锁/重入、初始化清理/保留集合），File/SQLite 入口本地运行；`apps/api/tests/test_s4_pg_contract.py` 走 `WENYI_TEST_DATABASE_URL` 标记 `integration`。验收：File/SQLite 本地通过；PG 在隔离环境运行；本地缺 PG 时显式 skip 并报告，专用 CI job 缺服务 fail（不得静默算通过）。
7. **S4-B0-07 模型可见请求字节 golden**（B0.7）：新增 `packages/core/tests/s4_support/golden.py` 与 `packages/core/tests/test_s4_prompt_bytes.py`（golden 存于 `packages/core/tests/s4_support/golden/` 的 JSON 哈希/字节摘要；在 `RoutedLLMClient`/adapter 边界捕获 translator/polisher/title/glossary extractor 的 system/user 消息含 provider 层 JSON 后缀）。验收：任何模型可见字节变化都会失败并指出模板/字段；golden 用合成夹具+脚本化 FakeClient 生成，不调用真实模型；作为 B1/B3/B4 的合并门禁。
8. **S4-B0-08 可选组件/导入副作用 D0 基线**（B0.8，对齐隔离文档 I0）：新增 `scripts/maintenance/d0_import_baseline.py` 与 `packages/core/tests/test_s4_import_side_effects.py`（当前基线断言可先记录现状：`import wenyi_core.formats.documents`/`formats.assemble.writer` 后会加载 `pdf_babeldoc`/`pdf_bridge`/`pypdf` 等，作为 B5 I2 的修复目标对照）；记录 `packages/core/pyproject.toml` 依赖集合、lock 文件哈希、`/capabilities`（`routers/configuration.py`）与 CLI `--help` 快照、打包收集清单（`scripts/dev/desktop_sidecar.py`、`.github/workflows/build.yml`）与静态配置；实测包体大小留待获批构建后记录。验收：脚本只读、零网络、不读真实数据；基线可复现；不改变依赖/导入/业务行为。
9. **S4-B1-01 术语抽取失败不写完成检查点（TD-02）**（B1.1）：修改 `packages/core/wenyi_core/steps/agents/glossary_extractor.py:GlossaryExtractor.extract`（区分“成功空结果”与可恢复 provider/解析失败，避免 pipeline 路径静默 `[]`）及 `pipeline/translate/translation.py:TranslationService._translate_batch`、`extract_batch_glossary`、`_finish_chapter`、`resume_batches` 的检查点写入条件；新增 `packages/core/tests/test_s4_glossary_extract_failure.py`。验收：FakeClient 429/超时/坏 JSON 时无 `batch_glossary_extracted`/`chapter_glossary_extracted` 事件、无 `run.extracted` 键、抛出既有可恢复分类；续跑重抽且不重译已存译文/不重复计费；成功 `[]` 仍正常完成；历史对齐/notes 路径回归不变；独立审阅。
10. **S4-B1-02 用量账本共享/异常窗口修复（TD-03）**（B1.2）：修改 `packages/core/wenyi_core/pipeline/run/runtime_usage.py:UsageCoordinator`（以持久账本基线/`call_id` 幂等 outbox/水位线或等价机制替代仅内存 `_checkpoint`；保证 `prepare_usage_commit`→发布→checkpoint 的幂等/原子语义）与三后端 `prepare_usage_commit`/`recover_usage`（`storage/run_store.py`、`storage/sqlite.py`、`apps/api/wenyi_api/storage_pg.py`）；新增 `packages/core/tests/test_s4_usage_ledger.py`。验收：两个存活协调器共享同一 `UsageTracker` 交错 flush（两种顺序）不双计/不丢账；每个崩溃/异常点恢复后账本等于正确累计值；旧 `usage.json`（schema v3）/旧 `usage-pending.json` 可读；书级+Review 双账本；File/SQLite 真实写通过、PG 隔离集成通过；不改变 `usage.json` v3 既有字段语义；不要求引入真实模型调用。
11. **S4-B1-03 `run_steps` 单锁与章节保存冲突检查（TD-10 第 1 步）**（B1.3）：修改 `packages/core/wenyi_core/pipeline/orchestrator.py:Orchestrator.run_steps`（单次 `store.lock()` 覆盖 translate→review/assemble，内部走不再入锁的路径）及 `pipeline/translate/translation.py` 的 `_save_batch`/`save_precision_batch` 与 `pipeline/autofix/autofix_publish.py` 的整章写回前冲突检查（拒绝并明确报错，不静默覆盖并发编辑）；扩展 `packages/core/tests/test_orchestrator_contract.py`，新增 `packages/core/tests/test_s4_run_steps_lock.py`。验收：锁获取次数=1、无重入；阶段间第二写者被拒；模拟并发人工编辑后不丢其他段（拒绝或显式失败）；`run()`/`run_review()`/`run_assemble()` 单阶段语义与恢复回归通过；真实锁计数/并发测试证据。
12. **S4-B1-04 错误安全投影（TD-28）**（B1.4）：新增/复用安全失败投影 helper（基于 `packages/core/wenyi_core/llm/errors.py:describe_provider_failure` 的安全分类字段并保留内部可恢复分类），替换 `packages/backend/wenyi_backend/execution/runner.py` 的 `pipeline_error`/`publish_outcome`/WS error 中 `str(error)` 落盘，及 `pipeline/translate/title_translation.py`、`pipeline/review/review_workflow.py`、`pipeline/review/review_rounds.py`、`pipeline/autofix/autofix_verification.py` 中 `repr(error)`/`str(error)` 记录；新增 `packages/core/tests/test_s4_safe_errors.py` 与 backend 用例。验收：带哨兵密钥/响应体的 provider 异常不会出现在事件/WS/Review JSON/trace；稳定 code/分类/状态/request-id 保留；402/408/409/429/5xx、余额/配额、超时/连接、截断/空响应等恢复分类不变；不带凭证注入与注入两种路径都测试。
13. **S4-B1-05 Web 鉴权/签名 fail-closed（TD-01；受 D-04 门控）**（B1.5）：仅在用户批准 D-04 的 fail-closed 选项后修改 `apps/api/wenyi_api/config.py`、`packages/backend/wenyi_backend/application.py:create_app`、`workers/signing.py:sign_task/verify_task`、`apps/api/wenyi_api/queue.py:enqueue`、`deploy/docker-compose.yml`、`.env.example` 与 `docs/development/web.md`；新增 `apps/api/tests/test_s4_auth_defaults.py`。验收：非开发模式无 token/空签名 secret 拒绝启动（有显式本地开发 opt-out 并文档化）；`verify_task` 拒绝空密钥签名；Compose 默认不公开 8000/要求 secrets/Redis 认证与 fail-closed 方案一致；无 token/错误 token/错误 Origin 的 HTTP/WS 测试；若 D-04 未批准或选择仅可信内网，则记录决定/接受风险，不改代码、不宣称已加固。
14. **S4-B1-06 Review 结果投影/恢复矩阵测试（Q-17/TD-26 基线）**（B1 测试基线）：新增 `packages/core/tests/test_s4_review_results.py` 与恢复选择矩阵用例，覆盖 `review_results.py` 投影在 completed/partial/failed/interrupted、问题归一化/去重/排序及多个 review 目录（最新 completed 不匹配、较旧 failed/interrupted、`find_resumable`）下的当前行为。验收：先固定当前行为（代码未改则测试表达现状并标出待改风险，测试必须通过）；若发现明确 bug 不顺手修，登记决定与后续批次（B3）；不修改 Review 只读/影子不变量。

**首批任务完成顺序**：S4-B0-01 → 02/05/06 → 03/04/07/08；随后 S4-B1-01、02、04 可并行准备测试但共享文件改动按合并顺序串行；S4-B1-03 在 02 之后；S4-B1-05 等 D-04；S4-B1-06 仅测试。

---

## 6. What NOT to do first（反目标与禁止项）

- **不要先重写翻译核心**、不要新建引擎/编排框架/调度器/Provider 框架/数据库/ORM；不要以“架构更干净”为名更换 Arq/React Query/存储/语言。
- **不要先删功能**：PDF、MinerU、BabelDOC、DOCX/HTML/FB2/TXT/MD、SDK/第三方接口、Web/CLI/Desktop 任何一项的去留都不由本计划决定；未获用户逐项批准，不得删除、默认关闭、移出安装包或取消文档/测试。
- **不要先改 Prompt 字节/缓存或路由指纹**：B1–B4 的重构不得顺带修改模板、规则、术语顺序、`PolicyPlan`、provider 层指令、模型指纹；需要改变的项（如 JSON 后缀身份、JSON strict 策略）先做测试/ADR/用户确认，并版本化兼容读。
- **不要在无基线时做“性能优化”**：TD-18/19/15/13 等先按 B0 采基线；没有前后对比不要改并发/存储/原生准入/`quick_check` 策略。
- **不要在 B4 前建 M:N UI 或改术语读写主路径**：先做 B2 端口、B4 模型/回填/影子读；未完成保序与回退前不得切换读写权威，不得删除旧 `glossary`/`term_conflicts`/`glossary.db`。
- **不要先做协议 v2/前端大改**：B6 依赖 B3/B4 的 API/状态；`chapterIssues` 等低争议修复可先做，但不先引入新传输/状态库/运行时校验重依赖。
- **不要合并大 PR/跨批次开工**：不同批次触及同一文件（`storage/*`、`pipeline/translate/translation.py`、`pipeline/orchestrator.py`、`packages/ui/src/api/client.ts`、`schemas.py`、迁移文件、lock/package 文件）必须串行合并，不得并行 agent 各改同一热点文件。
- **不要把“未来可以删除/替换”写进现网代码**（如需兼容开关，必须可测试/可回退/由组合根配置）；不要把临时开关演变为永久分叉而不设退出条件。
- **不要越界执行治理/外部动作**：不得在本计划下执行 `git remote`/GitHub 设置/Leave fork network/发布/签名/GitHub 写/用户数据删除/真实付费调用/真实服务压测；不得写真实密钥、真实书稿或未脱敏数据到仓库/日志/测试夹具。
- **不要把未运行当通过**：不得用 skip 的 PG/Redis 测试、未跑的打包/WebView 冒烟或 mock 性能数据来声称验收通过；未执行项必须列明。

---

## 7. 批次交互与跨批契约（必须协调）

| 交叉面 | 上游变化 | 下游影响 | 协调要求（`PROPOSED`） |
| --- | --- | --- | --- |
| 术语接口（B4） × 翻译/审阅/调度/裁剪/前端 | 独立术语 catalog、`GlossaryRepository/LinkRepository/SnapshotStore/PinStore/QueryService/ConflictService/PromptAdapter`、M:N `link` + `override`、`library_release`/`project_view` 快照、task pin、旧表只读；调用从 `GlossaryStore`/`Storage` 改为端口 | B1.1 的抽取/检查点依赖术语写入语义（改为 `propose_candidate` 后不得静默覆盖/丢候选）；B3 的任务恢复按 `task_id` 复用 pin（续跑读旧快照，新任务读新快照；re-pin 显式）；B5 的格式核心仍通过同一术语端口/不读旧 `glossary.db`；B6 的术语页/绑定/override/历史 UI 依赖新 API；缓存/指纹（B1/B3/B6）随快照 digest/position | B4.2 端口接口在 B4.3 改动前冻结并经独立审阅；抽取候选提交必须幂等；B4 迁移期 `glossary.backend` 三态（legacy、shadow、library；shadow 读/写 legacy + 后台同步/影子比较，不静默双写）必须覆盖 B1/B3 的路径；任务 pin 与 B3 调度 `task_id` 对齐；B6 术语 UI 只依赖已冻结接口并保留 legacy 回退；B5 不得在 B4 期间改术语调用/表；pin 缺失报 `GlossarySnapshotMissing` 不静默用最新 |
| 裁剪/隔离（B5） × 解析器/调度器/导出/UI | 能力注册表 + 类型化错误 + 懒加载（I2）、可选 extras/阶段（I3/I4）、PDF/BabelDOC/SDK/非 EPUB/Review 默认值/Anki 去留、格式分发从静态 if/elif 改为能力表；急切导入点在 `formats/documents.py:30,35-36`、`formats/assemble/writer.py:32`、`formats/ingest/segmenter.py:18`、`routers/glossary.py:14` | `load_document`、`assemble`/`writer`、`BookExport`、`book_export` 校验与导出格式列表变化；调度器对 BabelDOC（不拆段、`BabeldocContext` 分组、桥接会话）与 PDF 任务类型/等待逻辑的假设受影响；`export_snapshot`/`assemble_lock` 仍共享；Desktop `native_drop.rs` 扩展名白名单、后端 `input_formats`/`output_formats`、前端创建/导出/设置页、`docs/reference/formats.md` 需同步；Review/Autofix 默认值（PD-05）影响流程阶段与测试基线 | B5.1 先以“默认全集行为不变”的能力注册表+懒加载落地并测试 `sys.modules`/字节/分发，再按 PD 决策做 I3/I4；所有 dispatch/白名单点列清单（`documents.py`、`writer.py`、`segmenter.py`、`routers/configuration.py`、`routers/glossary.py`、`native_drop.rs`、`CreateProject.tsx`、`formats/book_export.py`、`translation.py`/`babeldoc_context.py`），删除类动作（I5）最后做且只在用户批准后；不移动 `formats/*` 模块路径、不拆共享层；B6 能力清单与 B5 同源（后端下发） |
| Provider 变化（B3） × 提示词/usage/预算/锁/审计 | usage 协调接入 B1.2（`call_id` 幂等/水位线）；错误本体/安全摘要接入 B1.4；`ProviderManifest/Capabilities/TokenBudget/SingleAttemptTransport/ResponseNormalizer/ErrorClassifier/RetryPolicy/CancelToken/AttemptRecord/WireTransform`；JSON 修复策略表与 provider 层 JSON 指令身份版本化；生命周期/取消接入 lease；可选 `function` provider 随 SDK 决策 | 模型可见请求字节（Prompt/wire golden）、路由/模型指纹/缓存身份、`usage.json` 账本、显式失败/重试分类、长请求的 lease 续租/取消（取消延迟受 SDK timeout/deadline 限制）、Review/精度缓存指纹与 `ProviderFailure` 分类、`adapter_protocol`/`protocol_version` 是否递增 | 每项改动前用模型可见 wire 字节 golden 与路由指纹 golden 锁定；阶段 1 不改 `fingerprint` 输入/字段顺序/规范化；任何指纹/字节变化需 ADR 更新+版本化+兼容读+成本影响说明；`WireTransform` 默认逐字节一致，`transform_ids` 先记录事件/AttemptRecord 不立即进 `PolicyPlan`；usage 只修“不重/不漏”，字段只增；错误分类单一定义、脱敏不改变控制流；与 B3.2 的租约心跳在同批设计（长调用不能因 lease 过期被误判死，心跳由执行器/子进程 supervisor 负责）；新旧 executor 同一 fake/录制夹具双跑差异为零才切换 |
| 前端协议/状态（B6） × 调度/术语/存储/裁剪 | 错误码（含 `optional_component_unavailable`）、事件 envelope/游标、失效注册表、运行时校验、`/capabilities` available 状态、术语 M:N/override/历史 UI、Job/租约/导出状态、格式能力 | 旧客户端/本地偏好/缓存；WS 失效与轮询策略改变前端行为；`project.status`/job 投影必须兼容旧字段（新状态词表由服务端投影/映射）；术语 legacy/shadow/library 模式需回退 UI；删除墓碑项目的展示；可选组件 UI 入口隐藏/禁用与安装提示 | B6.1 低争议项先行；服务端先提供兼容字段/版本化事件，客户端后切；注册表与 WS 服务端同 PR 契约测试；B3 状态投影变更与 B6 UI 同步验证；B4 `glossary.backend` 模式在 UI 有明确回退；B5 能力清单同源（后端下发），`/capabilities` 由注册表派生；UI 不硬编码格式列表 |
| 存储/端口（B2） × 所有 | 能力端口、UoW、路径退场、锁/SQLite/删除墓碑/备份契约 | B1.2 账本接口、B3 JobStore/lease、B4 术语仓储、B5 导出快照/文件发布、B6 读模型 | B2.1 契约测试先于 B3/B4 业务改动；B2 期间旧外观保留；跨批文件合并串行（尤其 `storage/*`、`protocol.py`、`locks.py`、`local_backend.py`）；所有批次的备份/恢复入口统一使用 B0.3 工具与风险计划的备份要求 |

---

## 8. 状态、证据与更新规则

- **状态枚举**（本文件与后续追踪）：`planned / not started`（当前全部）→ `in_progress`（仅在某批次/子项获授权并开始修改后）→ `blocked` / `done`；未获授权不得从 `planned` 变为 `in_progress`。条件子项注明 `conditional` 与所需用户决策。
- **每个 PR/子项的交付证据**：实际执行的命令与结果摘要（通过/失败/未运行及原因）、涉及的测试文件/新增用例、故障注入/基准/迁移演练结果、备份/回滚演练记录、已批准范围与未纳入事项；不得只写“测试通过”没有证据，也不得把未运行的测试列为通过。
- **知识/追踪文档更新**：仅在后续获授权的实施 PR 中更新 `maintenance/planning/refactoring/REFACTORING_TRACKER.md` 的 TD 状态/证据链接、相关 ADR 状态（获批后）、Stage 4 报告（如需要）；本阶段不改任何现有维护文档。
- **基线/环境记录**：所有基准/迁移/恢复结果记录 commit、环境（OS/CPU/RAM/存储后端/服务镜像版本）、夹具/数据版本与是否真实服务 vs Fake；基线数字只在其环境内比较，不把旧文档/其他环境数字当当前结论。
- **本文件事实/推断/未知**：批次划分/前置/顺序/验收均为 `PROPOSED` 规划；源码/测试/债务引用来自 Stage 3 基线与基线源码复核（`VERIFIED` 静态存在，未运行），批次成本/风险等级/收益/时间均为 `INFERRED`，真实缺陷可达性/性能数值/真实服务行为为 `UNKNOWN`；产品去留/重写/D 项为待用户决策（`CONFLICTING`/未决，不在本文件预设结果）。
