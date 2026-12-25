# Stage 4 实施路线总览（IMPLEMENTATION_ROADMAP）

> 状态：Stage 4 最终报告（实施路线摘要；**仅规划，未执行任何业务代码/配置/依赖/DB/测试变更，未运行测试/外部服务**）
> 基线：`main` @ `f85d2229c37d711279e8842bca492f32453d5e64`（2026-12-25）
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有决策/路线/批次均为 `PROPOSED`，**所有批次状态 = `planned / not started`，不是已授权**
> 权威 12 字段批次卡、依赖与验收：[REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)；总纲：[MASTER_REFACTORING_PLAN.md](../../planning/refactoring/MASTER_REFACTORING_PLAN.md)；ADRs：[ARCHITECTURE_DECISION_RECORDS.md](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)；风险：[RISK_AND_ROLLBACK_PLAN.md](../../planning/implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)；测试：[TESTING_AND_BENCHMARK_STRATEGY.md](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)

---

## 1. 路线结论

- **默认路线**：Route B 有界重构（保留公开模型/格式/Prompt/兼容面，分阶段替换/改造编排、调度、账本、Provider 内层、数据库访问层、术语域与可选组件边界）。
- **不整体重写翻译核心**；整书重写是**门禁触发的独立程序 G**，默认不启动；当前 Route B 的前置门 G0–G4 均未满足（尚未运行测试/基准）。
- **批次顺序**：B0 基础保障 → B1 翻译链路可靠性 → B2 数据库与数据访问 → B3 任务调度与 Provider 架构 → B4 术语库独立化 → B5 EPUB 功能裁剪（强条件）→ B6 前端与交互 → B7 架构整合与清理；B0 先做，B1 的可靠性修复先于高风险 B2–B4 行为变化；B2 与 B1/B3/B4 有共享文件/契约者按合并顺序串行。
- 每个批次独立授权、独立 PR、独立回滚；产品去留（PDF/BabelDOC/SDK/Web/非 EPUB/Review 默认/术语共享语义）、数据库引擎、整书重写均需用户明确批准，不得由 Agent 擅自决定。

---

## 2. 批次依赖图（PROPOSED）

```mermaid
flowchart LR
    B0["B0 基础保障<br/>planned"] --> B1["B1 翻译链路可靠性<br/>planned"]
    B0 --> B2["B2 数据库与数据访问<br/>planned"]
    B1 --> B2
    B0 --> B3["B3 任务调度与 Provider 架构<br/>planned"]
    B1 --> B3
    B2 --> B3
    B0 --> B4["B4 术语库独立化<br/>planned"]
    B1 --> B4
    B2 --> B4
    B4 --> B5["B5 EPUB 功能裁剪<br/>planned/conditional"]
    B2 --> B5
    B1 --> B6["B6 前端与交互<br/>planned"]
    B2 --> B6
    B3 --> B6
    B4 --> B6
    B5 --> B6
    B1 --> B7["B7 架构整合与清理<br/>planned"]
    B2 --> B7
    B3 --> B7
    B4 --> B7
    B5 --> B7
    B6 --> B7
    B7 -. "仅门禁触发且用户批准" .-> G["G 整书重写可行性<br/>gated / not started"]
    D["用户产品/架构决策（PD/ADR）"] -. "条件满足才可进入" .-> B5
    D -.-> B3
    D -.-> B4
    D -.-> B6
```

> 图与 [REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md) §2 一致；未满足决策/前置的批次保持 `blocked`/未开始，不用“顺手实现”绕过。

---

## 3. 批次总览（12 字段完整版见 REFACTORING_BATCHES）

| 批次 | 目标/核心范围 | 前置/条件 | 主要数据迁移 | 关键测试/验收 | 风险/回滚 | 状态 |
| --- | --- | --- | --- | --- | --- | --- |
| **B0 基础保障** | 合成 EPUB/项目/术语夹具、脚本化 FakeClient/假 HTTP、故障注入、状态导出/备份校验、指标、基准采集、三后端存储契约骨架、模型可见请求/缓存身份 golden、D0 导入/依赖/打包基线；不改业务行为 | 用户批准测试/工具改动；隔离 PG/Redis 方式确认 | 无（临时目录/显式输出，不触真实数据） | 夹具确定性、零网络/零仓库写入/零真实书稿、golden 可变即失败、PG 缺失显式 skip/fail；基线记录可复现 | 中低；测试/工具可整体回退，不涉及用户数据 | planned / not started |
| **B1 翻译链路可靠性** | B1.1 术语抽取失败不写完成检查点（TD-02）；B1.2 账本幂等 outbox/水位线、共享 tracker/崩溃窗口（TD-03）；B1.3 `run_steps` 单锁与整章保存冲突检查（TD-10 第 1 步）；B1.4 错误安全投影（TD-28）；B1.5 Web 鉴权/队列签名 fail-closed（TD-01，条件）；B1.6 Review 结果/恢复矩阵测试基线（TD-26，测试） | B0.1–0.5/0.7；B1.5 需 D-04 批准 | 无破坏性；`usage.json` v3/旧 pending 可读；只增字段；迁移前备份/导出 | 失败/保护测试先红后绿；共享 tracker 交错 flush/各崩溃点；双写者/锁计数；哨兵密钥不进事件/WS/Review JSON；模型可见请求字节 golden 不变 | 高；各子项开关/旧路径保留一个窗口；账本旧格式可读；回滚前备份，数据不删 | planned / not started |
| **B2 数据库与数据访问** | 能力端口/共享契约；`ReviewRunStore` 去路径化/路径退场；PG session 锁重入/超时、SQLite `quick_check` 降频与时间戳 UTC、Web 删除墓碑；Rust↔Python 备份 fixture、BabelDOC 缓存布局统一；共享纯逻辑抽取；不换引擎 | B0.1/0.4/0.5；B1.2；隔离 PG 16 + Redis 7；ADR-S4-03/04 批准 | 只增 PG 迁移（不改已发布 v1–v3 语义）、只增 SQLite/Desktop catalog 字段/索引并保留旧读；墓碑可空列/状态；时间戳双读；旧缓存兼容读；迁移前备份+恢复演练 | 三后端契约矩阵（File/SQLite 本地、隔离 PG 真实执行）；PG 锁竞争/跨实例重入/超时可取消；Web 删除故障注入；SQLite 时区/DST/`quick_check` 基准；Rust↔Python 备份 roundtrip；BabelDOC fake server 双入口；架构豁免只减不增 | 高；旧 façade/旧实现保留；只增列/表，旧代码可忽略；墓碑/双读/旧缓存回滚路径；不删旧数据/备份 | planned / not started |
| **B3 任务调度与 Provider 架构** | B3.1 共享纯状态机/`JobRecord`/lease-epoch-fencing/幂等键；B3.2 Web/Desktop 宿主适配、lease/心跳/取消/恢复、Desktop 全局与每存储并发上限、`grace_seconds`/`forced_stop`；B3.3 导出协作取消/清理；B3.4 Provider 加固（单次传输/Normalizer/ErrorClassifier/WireTransform/AttemptRecord/预算与取消，保留接口/指纹/wire 字节）；B3.5 可观测；B3.6 原生可取消准入（条件） | B0；B1.2/B1.4/B1.3；B2.1–B2.3；ADR-S4-02/11/13 批准；参数由 B0 基准定；B3.6 需单独批准 | Job/Export 新列/表只增（PG 迁移草案 v4、Desktop catalog `user_version+1` 草案）；旧列/字段继续写读一个窗口；旧 `jobs` 结果/`usage` 可读；升级中任务与回滚演练；Provider 不改已发布账本/缓存键 | 状态机转移/非法转移/epoch 抢占/FakeClock/Fake JobStore/PG/SQLite 同契约；每崩溃点/重复投递/旧 owner 迟到写入拒绝；Desktop N=1/2/4/8 并发与关停；慢渲染取消；Provider wire/usage/错误表驱动、golden 字节/指纹不变、旧状态投影回归；隔离 PG/Redis 集成 | 高；按宿主/子项开关（`scheduler_contract`、`provider_core_v2`/白名单、导出清理）；旧 claim/恢复路径保留；新表/列不删除；回退前备份；Desktop catalog 升级后旧应用拒绝打开，回滚依赖升级前备份/上一版本安装包 | planned / not started |
| **B4 术语库独立化** | B4.0 冻结设计/迁移/不变量；B4.1 独立术语域模型与 catalog（`glossary_library/term/sense/alias/note_fact/audit_event/conflict/snapshot/.../project_link/project_override/migration_run/item`）；B4.2 稳定端口/应用服务/渲染适配（`render_legacy` 逐字节）；B4.3 调用方迁移 + task pin；B4.4 M:N link/override/确定性合并/删除语义；B4.5 `legacy→shadow→library` 三态迁移与 cutover；B4.6 反向导出 `export_project_views_to_legacy`；B4.7 最小 API/CLI（完整 UI 在 B6） | B0；B1.1/B1.2；B2.1–2.3；ADR-S4-09/10 批准；PD-07/Q-P6 共享/覆盖/语义批准；`GLOSSARY_*` 设计定稿；迁移计划/备份/范围批准 | **最高风险迁移**：备份旧 `glossary.db`（含 WAL）、`state.sqlite3`、PG `glossary`/`term_conflicts`、workspace/precision；只增新 catalog/PG `glossary_*`，不改/不删旧表；每项目一个 `legacy_migration` 库+link、`priority=100`、保序/保字段/备注/冲突；回填幂等台账；shadow 读/写 legacy+后台幂等同步+只读影子比对（不静默双写）；cutover 前反向导出工具就绪并演练 | 术语域单元/仓储契约（SQLite/PG）+ 匹配/渲染/冲突/notes 回归；M-01…M-14；影子差异/`sync_gap`；回填崩溃重跑；cutover 冒烟；反向导出/回滚；pin 缺失 `GlossarySnapshotMissing`；三端临时数据根；性能（快照构建/渲染）相对 B0 | 高；`glossary.backend=legacy|shadow|library`（默认 legacy）；shadow 期 legacy 从未改写，设回 legacy 即可；cutover 后 Bake 期先反向导出再回退；Bake 期后只能备份/导出重建；不删除新库/旧表/备份 | planned / not started |
| **B5 EPUB 功能裁剪** | B5.0 I0/I1 决策与 D0 基线 + R-01 旧 Python EPUB 死模块清理 + R-02 未用前端依赖（先迁移断言）；B5.1 I2 能力注册表+类型化不可用错误+懒加载（默认全集行为不变）；B5.2 I3/I4 按决策做 extras/可选阶段/宿主收敛（PDF/BabelDOC/非 EPUB/Review/Autofix/Anki/SDK/Provider/Web/Desktop 更新器）；B5.3 打包与 CI 矩阵；B5.4 文档/UI 能力声明；B5.5 I5 仅经批准的删除/归档 | B0（含 B0.8 D0）；B2；B4 接口冻结；ADR-S4-05/06/07/08 与 PD-01…10、D-05/D-06/D-09 决策；R-01 断言迁移完成 | 隔离/保留阶段无数据迁移；不静默改写旧配置字段/已有项目数据；若未来批准删除格式，旧项目状态/导出保留只读或离线导出路径；不删除旧数据 | 默认档 `import wenyi_core`/`documents`/`writer`/`segmenter` 后 `sys.modules` 不含 `pypdf`/`latex2mathml`/`mineru_*`/`pdf_bridge`/`pdf_babeldoc`（I2 后）；未安装可选组件返回类型化错误且不写状态；能力清单/CLI/UI 一致；完整档原 PDF/BabelDOC 测试全回归；各 extras/最小 Core/CLI/Desktop/Web 打包矩阵、AGPL 扫描、golden/字节不回归、包体对比实测 | 中高（条件性）；I2 回退注册表/懒加载 PR；I3 回退依赖清单/锁文件；I4 开关回退并恢复路由/CI；隔离阶段不删数据；I5 以“前一版本仍可用”回滚包+弃用窗口；不删除用户数据/备份；不自动改发布/签名/更新渠道 | planned / not started（多数子项 conditional） |
| **B6 前端与交互** | B6.1 契约/错误码/隐藏 Desktop 控制路由 schema 生成/运行时校验/能力 UI；B6.2 query-key 工厂+统一失效注册表、修复 `chapterIssues`/旧 `"review"`、WS 版本/游标/重连对账、收敛轮询；B6.3 术语 M:N/覆盖/冲突/历史/导入导出 UI 与 task pin 提示（按 B4 冻结 API）；B6.4 任务/导出/项目/可选组件错误状态投影展示；B6.5 E2E/前端性能/WebView 真实冒烟清单 | B1.4；B2；B3；B4；B5 能力清单；ADR-S4-12 批准；D-04 若涉 Web 鉴权 | 前端无本地权威数据迁移；保留偏好键/旧协议字段兼容窗口；API/WS 只增字段/版本协商；不在 WebView 存密钥 | `pnpm check:schema`、两端 typecheck/build、前端边界测试、Node 测试、Playwright mock API/WS 场景、可访问性/键盘焦点、错误哨兵不落 UI/URL/日志、WS 重连/乱序/重复、前端基准（请求峰值/大列表/轮询）、真实打包 WebView 冒烟（未运行须注明） | 中；协议 v2 服务端+客户端版本开关，旧事件字段/query key 别名/旧 API 兼容；UI 按子项回退；术语 UI 可退回 legacy 模式；不删用户数据 | planned / not started |
| **B7 架构整合与清理** | B7.1 退出窗口后按批准项移除旧实现/旧表读/旧字段/旧模式；B7.2 架构边界收紧与豁免清零/只保留批准项、跨语言契约/fuzz；B7.3 CI/门禁（按 B0 基线，lint/format/clippy/打包/WebView 冒烟、Playwright 缓存/flake）；B7.4 Route B/重写评估；B7.5 文档/运维 | B1–B6 完成且经过至少一个稳定发布窗口；每个清理项用户批准；B7.3/B7.4 需 B0 基线与实际数据 | 退出旧数据兼容前确认无活跃依赖，提供导出/归档与回滚版本；不删备份/日志/账本历史；物理删除需单独批准并在备份后；不删除旧数据 | 全量离线 Python/Rust/前端/契约/打包/隔离 PG·Redis 集成；架构豁免零新增；故障注入/恢复矩阵回归；基准对比 B0；迁移/回滚演练；文档/链接检查 | 中；逐清理项保留上一发布版本可回退；数据退场先归档/导出；性能门禁可降回报告模式；不删备份，不重引入已确认安全漏洞 | planned / not started |
| **G 整书重写可行性（门禁程序）** | 仅当 T-1…T-6 触发条件命中且用户明确批准才立项；阶段 R0 契约冻结/基线→R1 并行原型→R2 影子/回放→R3 受控切换→R4 稳定与退出 | 默认不启动；Route B 执行/评估证据 + 用户批准独立预算/兼容放弃决定 | 需独立完整迁移/兼容/回滚设计；不自动放弃旧用户数据/缓存 | 独立门禁/双跑/回滚/性能/质量评估方案 | 很高；未批准不启动；不得在 B1–B6 夹带重写 | planned / not started（gated） |

---

## 4. 最先编码任务（需用户批准后）

来源：[REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md) §5；以下均为“批准后未来任务”，当前未执行。

1. **B0 安全网（先）**：S4-B0-01 合成夹具 + 脚本化 FakeClient；S4-B0-02 故障注入；S4-B0-03 状态导出/备份校验；S4-B0-04 指标；S4-B0-05 基准采集；S4-B0-06 三后端存储契约骨架；S4-B0-07 模型可见请求/缓存身份 golden；S4-B0-08 D0 导入/依赖/打包基线（只读）。
2. **B1 可靠性/安全（先失败测试后修改）**：S4-B1-01 术语抽取失败不写检查点（TD-02）；S4-B1-02 账本 outbox/水位线与共享 tracker/崩溃窗口（TD-03）；S4-B1-03 `run_steps` 单锁/保存冲突（TD-10 第 1 步）；S4-B1-04 错误安全投影（TD-28）；S4-B1-06 Review 结果/恢复矩阵测试（TD-26，仅测试）；S4-B1-05 Web 安全默认（TD-01，等 D-04 批准，不批准则记录风险/不改代码）。
3. **可提前的低风险安全清理（B5.0，需批准）**：R-01（先迁移 6 个测试文件的有效断言到原生/端到端测试，再删 5 个旧 Python EPUB 模块）；R-02（全仓复查后移除 4 个未用前端依赖并更新 lock）。
4. **完成顺序**：S4-B0-01 → 02/05/06 → 03/04/07/08；随后 B1-01/02/04 可准备测试（共享文件按合并顺序串行），B1-03 在 02 后；B1-05 仅 D-04 批准后。

**What NOT to do first**：不先整体重写/换框架/换 DB；不先删 PDF/BabelDOC/SDK/Web/非 EPUB/Review 等未批准功能；不无基线做性能优化；不先建术语 M:N UI 或切术语读写权威；不先做协议 v2/新状态库；不跨批并行改热点文件（`storage/*`、`translation.py`、`orchestrator.py`、`client.ts`、迁移/锁文件）；不把未运行测试/打包/基准当通过；不写真实书稿/密钥/生产数据到夹具/仓库。

---

## 5. 事实 / 推断 / 未知

- **事实（`VERIFIED`）**：批次表/依赖/任务范围来自 Stage 4 规划文档与基线源码；所有批次为 `planned / not started`；本阶段无代码/配置/依赖/DB/测试修改、无测试/基准运行、无 Git/GitHub 写操作；数据迁移/回滚工具均尚未实现。
- **推断（`INFERRED`）**：批次工作量/成本/收益/并行性、参数默认值（lease TTL/心跳/`grace_seconds`/并发上限/基准阈值）需 B0/B3 实测与用户确认后定稿；性能与内存收益未测。
- **未知（`UNKNOWN`）**：真实 PG/Redis/SQLite 并发/恢复、真实模型 Provider 行为/用量/推理 token，真实打包/WebView、用户对产品/架构决策的选择与资源投入。
