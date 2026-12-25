# Stage 4 风险与回滚计划（RISK_AND_ROLLBACK_PLAN）

> 状态：Stage 4（架构规划；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有架构决策/路线均为 `PROPOSED`（未获批准）

本文件识别 Stage 4 路线在可靠性、数据迁移、裁剪/打包、Provider/密钥、前端、进度与测试方面的风险，定义每批的备份要求、回滚策略、失败检测与事件响应。**本阶段不执行任何回滚、Git 写操作、迁移、备份操作或删除**：文中的命令/工具名/开关名均为规划（`PROPOSED`）；批次状态全部为 `planned / not started`。本文件不包含、也不得被解读为用户已批准任何产品选择（PDF/BabelDOC/SDK/Web/非 EPUB/重写/数据库引擎更换/术语共享），不替代 [REFACTORING_BATCHES.md](REFACTORING_BATCHES.md)、[ARCHITECTURE_DECISION_RECORDS.md](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md) 与 [TESTING_AND_BENCHMARK_STRATEGY.md](TESTING_AND_BENCHMARK_STRATEGY.md)。

**回滚总原则**（`PROPOSED`）：

1. **回滚先于迁移设计**：每项数据/协议/行为变更在批准前必须写明“兼容读 → 备份 → 切换 → 失败检测 → 回滚步骤 → 回滚后验证”；没有可执行回滚方案的迁移不批准。
2. **回滚不是删除**：回滚不回删用户数据、备份、账本、事件或新表；旧代码必须忽略/兼容新数据；新代码保留到确认可回退后再谈 contract。
3. **不靠 Git 重写历史**：本阶段与回滚规划均不执行 `git reset/revert/checkout` 等写操作；未来代码回滚只在获授权后以 revert/修复 PR 或回退到上一发布版本进行，不 force push、不改写 `main`、不移动已发布标签。
4. **不可逆/外部决策排除**：GitHub Fork Network 脱离、remote 解耦、发布/签名密钥、删除用户数据或备份、真实付费模型调用等不在本计划的回滚范围内，需单独授权且不得静默执行（见 §8）。
5. **先停损再定位**：发现数据损坏/丢失/密钥泄漏/重复计费时先隔离写入与迁移、保留现场与备份，再做根因与修复；禁止“先清理再分析”。
6. **验证以实际运行证据为准**：回滚后的契约/故障注入/冒烟/数据核对必须实际执行并记录；未执行不得记为通过。

---

## 1. 风险登记与矩阵（R4-01…R4-23）

可能性/影响为静态判断（`INFERRED`）；“早期信号”中的指标/事件名为规划建议（`PROPOSED`），最终以 B0/B3 实现为准。批次、ADR、TD 使用 Stage 4 与 Stage 3 既有编号。

| ID | 类别 | 风险（原因→后果） | 早期信号（规划） | 可能性 | 影响 | 等级 | 批次 | ADR | TD / 依据 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| R4-01 | 可靠性/账本 | 用量账本在共享 `UsageTracker` 双协调器交错 flush 或 `prepare_usage_commit`→checkpoint 异常窗口下重复计费/丢账 | 账本与 provider 用量偏差、`usage_flush_conflict`、重放/差异告警 | 中（条件性） | 高 | 高 | B1 | 01/11/13 | TD-03；Q-01；`pipeline/run/runtime_usage.py:31-74`；Stage 3 `STABILITY_REVIEW.md` R-05 |
| R4-02 | 可靠性/术语 | 术语抽取失败被当作空结果写完成检查点；后续续跑不再重抽，术语一致性长期受损且无失败可见性 | 失败后无重试/术语数量异常低；缺 `glossary_extract_failed` 事件 | 高（现状代码路径） | 中高 | 高 | B1 | 01 | TD-02；Q-02；`steps/agents/glossary_extractor.py:118`；`translation.py:401,481,577` |
| R4-03 | 可靠性/并发 | `run_steps` 阶段锁间隙/整章回写与并发编辑或第二写者冲突，导致覆盖其他段改动 | 阶段间锁释放；并发编辑后段丢失/冲突未报错 | 中（条件性） | 高 | 高 | B1 | 01/13 | TD-10；Q-05；`pipeline/orchestrator.py:232-348`、`pipeline/translate/translation.py:432-444`、`autofix_publish.py:47-88`（行号近似） |
| R4-04 | 可靠性/调度 | 新 Job 状态机/lease 设计或实现错误：误杀长模型调用、重复执行/重复写、恢复后任务失管或永久卡住、状态投影与旧 API 不一致 | 重复 claim/执行、lease 过期率异常、恢复后仍 running、API 状态矛盾 | 中 | 高 | 高 | B3 | 02/13 | TD-04/11/13/26/36；`TASK_SCHEDULING.md` §4–§5/§10；`STATE_MACHINE.md` §1–§3 |
| R4-05 | 可靠性/导出 | 导出取消仍被延迟、worker/Desktop 槽位被长渲染占用，失败/取消/陈旧输出目录未清理或清理误删活动文件 | 取消到释放时延高、`exports/` 私有目录增长、租约冲突 | 高（机制现状） | 中 | 中高 | B3 | 02/13 | TD-14；`execution/exporting.py:122-131`、`export_retention.py`、`local_backend.py:1311-1414` |
| R4-06 | 可靠性/Provider | JSON 修复策略/Provider 层 JSON 指令/重试与预算加固改变模型可见请求、重试分类或失败模式：成本上升、缓存失效、恢复语义变化或原本成功任务失败 | 重试率/失败率/缓存命中变化、请求字节 golden 失败、路由指纹变化 | 中 | 中高 | 中高 | B1/B3 | 11 | TD-24/25/28；`PROVIDER_LAYER.md` §6–§9；Q-15/Q-16 |
| R4-07 | 数据迁移/术语 | 术语独立化回填/影子同步/cutover 丢术语、重复、顺序错乱、note/冲突/别名损坏；旧表被误改；pin 指向缺失快照 | 影子比较计数/字节差异、`sync_gap`、回填台账差异、术语行数/哈希不一致、`GlossarySnapshotMissing` | 中 | 高 | 高 | B4 | 09/10 | TD-02/25；`TERMINOLOGY_SYSTEM.md` §2/§6–§7；[GLOSSARY_MIGRATION_PLAN.md](../glossary/GLOSSARY_MIGRATION_PLAN.md)、[GLOSSARY_DATA_MODEL.md](../glossary/GLOSSARY_DATA_MODEL.md) |
| R4-08 | 数据迁移/缓存与成本 | 术语顺序/内容/绑定/快照变化或冲突合并规则改变导致提示字节、术语指纹、精度/审阅缓存身份变化：旧缓存失效（重跑费用）或错误复用不匹配缓存 | prompt/wire golden 变化、缓存命中/费用变化、`glossary_fingerprint`/快照 digest 变化 | 中 | 高 | 高 | B4 | 01/09/10/11 | TD-25；`glossary/store.py:424-433`、`review/review_workflow.py`、`precision.py`（缓存身份）；GLOSSARY_MIGRATION_PLAN §7/§9；Q-02 |
| R4-09 | 数据迁移/项目状态 | PG/SQLite/File schema 或运行状态迁移（含 Desktop catalog `user_version+1`）导致旧项目无法读取/导出、初始化/恢复失败；备份契约不匹配导致升级/回滚不可用；旧应用拒绝新 catalog 库 | 迁移失败/版本拒绝、`initialized` 异常、升级恢复报 `UPGRADE_RECOVERY_REQUIRED`、旧版应用拒绝打开新 catalog、备份校验失败 | 中 | 高 | 高 | B2/B3 | 03/04/13 | TD-04/07/11/15；`STATE_MACHINE.md` §4/§9；`apps/api/wenyi_api/db/migrations.py`；`catalog.require_current`；Q-03/Q-04/Q-12 |
| R4-10 | 数据迁移/一致性 | 双写/双读/影子同步/双实现期间三后端（File/SQLite/PG）语义漂移：一侧成功一侧失败、锁/异常/时间戳不一致、差异被静默忽略 | 跨后端 parity 失败、双写/同步告警、state_lock 回滚差异、缺失异常类型不一致、影子差异漂移 | 中 | 中高 | 中高 | B2/B4 | 03/04/09 | TD-11/12/15/23；Stage 3 `COUPLING_ANALYSIS.md` §5、`STABILITY_REVIEW.md` R-08/R-09；DATABASE_BLOCKING_AND_ACCESS_AUDIT Q-DB-01…15 |
| R4-11 | 数据迁移/可回退性 | 新写入只存在于新结构（catalog/新 Job 字段/墓碑/时间戳列/新协议），回退旧代码后看不到或丢弃这些写入，且无法自动回补；Desktop catalog 新版升级后旧应用拒绝打开 | 回退后术语/状态缺失、对账差、只能单向迁移的报告、旧版应用拒绝打开 catalog | 中 | 高 | 高 | B2/B3/B4/B7 | 03/09/10/13 | 全局迁移要求；`AGENTS.md` 状态/迁移约束；[TARGET_ARCHITECTURE.md](../../knowledge/architecture/TARGET_ARCHITECTURE.md) §9；GLOSSARY_MIGRATION_PLAN §8；TASK_SCHEDULING_REDESIGN §6 |
| R4-12 | 裁剪/打包 | 可选格式/PDF/BabelDOC/SDK/Review 默认值/Anki 的隔离或移除（若获批）破坏现有项目读写/导出或内部依赖（`pipeline` 依赖公开名称、workspace 依赖 FileStorage、测试依赖旧模块、`pipeline` 依赖公开 steps） | 导入失败、默认档 `sys.modules` 仍加载 PDF/BabelDOC、旧项目导出失败、删除后测试/覆盖缺口、依赖缺失报错 | 中 | 高 | 中高 | B5 | 05/06/07/08 | TD-08/17/21；`MODULE_MAP.md`；`REMOVAL_PROPOSALS.md` R-01/C-01/C-02；Q-P1…Q-P14；OPTIONAL_COMPONENT_ISOLATION §2/§5 |
| R4-13 | 裁剪/打包 | 可选 extras/打包配置错误：核心未安装可选依赖时仍静态导入、wheel/桌面 sidecar 漏文件（PyInstaller 未收集懒加载模块）或收集过多、AGPL 代码或依赖被带入 Core、Web 包含 Desktop 标记、能力清单与真实可用性不一致 | 默认档 `import wenyi_core`/EPUB 流程/CLI `--help` 失败、包体积/依赖清单异常、AGPL 扫描命中、Web 边界测试失败、`/capabilities` 与真实不一致 | 中 | 中高 | 中高 | B0/B5 | 05/06/07/08 | TD-06/34；`formats/pdf_bridge/__init__.py:1-4`；`AGENTS.md` 边界规则；Stage 3 `TESTING_AND_CI.md` §7.2；OPTIONAL_COMPONENT_ISOLATION §2/§8 |
| R4-14 | 范围/治理 | 以“裁剪/重构/优化”为名绕过产品决策，静默删除或默认关闭 PDF/BabelDOC/SDK/Web/非 EPUB/术语库共享语义，或由 Agent 自动执行治理动作 | 变更中出现未批准的删除/默认值变更；文档/PR 把 `PROPOSED` 当批准 | 中 | 高 | 高 | B5/B7 | 05/06/07/08 | 治理约束；`DECISIONS_AND_OPEN_QUESTIONS.md` D-01…D-12；用户要求“不静默批准” |
| R4-15 | 安全/隐私/供应链 | 密钥/凭据/书稿内容进入日志/事件/错误/测试夹具/备份/仓库；BabelDOC 插件未签名清单或默认上游更新源被利用 | 哨兵密钥命中、日志/事件含异常原文、依赖/插件来源异常 | 中 | 高 | 高 | B1/B3/B5/B6 | 07/11/12 | TD-01/05/27/28；`SECURITY_REVIEW.md` S-01/S-03/S-07/S-08；`apps/desktop/build.rs:8`；D-03/D-04/D-09 |
| R4-16 | 安全/部署 | fail-closed 鉴权/签名配置错误阻断本地开发或造成错误安全预期（以为安全实际为空 token/空密钥） | 无 token 启动失败/被绕过、配置混乱、测试环境依赖隐式 opt-out | 中 | 中 | 中 | B1 | 12/13 | TD-01；`SECURITY_REVIEW.md` §2.1；D-04 待定 |
| R4-17 | Provider/契约 | 重构改变已配置路由/模型指纹或 provider 专属字段行为，导致缓存/精度/审阅身份失效、provider 行为回归或无法解释的路由变化 | 路由/模型指纹 golden 失败、provider 契约测试失败、供应商专属字段进通用层 | 中 | 中高 | 中高 | B3 | 11 | TD-24/25；`llm/routing.py:resolve_model`、`llm/transport.py:48-139`；Q-15/Q-16 |
| R4-18 | 前端/协议 | 协议/错误码/事件失效/query key 变化造成旧客户端/缓存失配、陈旧视图（`chapterIssues` 等）或请求风暴；Desktop 控制面 schema 暴露/漂移 | 生成 schema 漂移、E2E 失败、重复/缺失请求、错误显示通用化、控制路由未进类型 | 中 | 中 | 中 | B6 | 12 | TD-29/31/36；`FRONTEND_ARCHITECTURE.md` §7/§11/§12；Q-13 |
| R4-19 | 前端/平台 | mock E2E/Chromium 结果被当作真实 WebView/OS 证据：打包 Tauri/WebKit/通知/保存/更新/重启链路问题延迟到发布才暴露 | 真实打包冒烟失败、CI 仅 mock 通过、平台特定崩溃 | 中 | 中 | 中 | B6/B7 | 12/14 | TD-32/33；`TESTING_AND_CI.md` §2.4/§7.2；Q-14 |
| R4-20 | 进度/合并 | 跨批次并行修改同一热点文件/契约（`storage/*`、`translation.py`、`orchestrator.py`、`schemas.py`、`client.ts`、迁移/锁文件），造成语义冲突或“大爆炸”整合 | 合并冲突、重复实现、测试在合并后才暴露失败 | 中 | 中高 | 中高 | 所有 | 01/14 | 批次交互表；`COUPLING_ANALYSIS.md` §4；B 系列依赖 |
| R4-21 | 进度/资源 | 低估工作量/过度并行 Agent 或过早优化，导致半成品、验收积压或跳过门禁 | 批次延期、PR 堆积、未审即合、实验性分支进入主干 | 中 | 中 | 中 | 所有 | 01/14 | 历史 Stage 2/3 成本估计仅为排序参考；`MAINTAINABILITY_REVIEW.md` §10 |
| R4-22 | 测试/质量门禁 | 测试被 skip/重试/环境缺失掩盖、基准噪声误判或未运行却声称通过，导致缺陷进入后续批次 | 缺 `WENYI_TEST_*` 仍绿、flaky 重试通过、基准无环境记录/波动大 | 中高 | 中高 | 高 | B0–B7 | 14 | TD-09/32；`TESTING_AND_CI.md` §6/§7.2；`STABILITY_REVIEW.md` §8 |
| R4-23 | 测试/隐私 | 夹具/基准/备份扫描真实书籍、真实密钥、用户数据根或生产服务，造成数据/密钥泄露或污染 | 测试读取真实目录/环境密钥、日志出现真实路径/书稿、备份入仓 | 低中 | 高 | 中高 | B0–B7 | 14 | `AGENTS.md` 数据/密钥规则；`INVESTIGATION_GAPS.md` G-01/G-02；隐私要求 |

**高等级风险摘要（需用户重点知晓）**：R4-01、R4-02、R4-04、R4-07、R4-08、R4-09、R4-11、R4-14、R4-15、R4-22。其中 R4-14（未批准产品决策被提前执行）与 R4-15（隐私/安全）属于“任何批次都不得越过”的红线；R4-01/02/04/07/08/09/11 是各批次回滚与验收设计的核心。

---

## 2. 按批次回滚策略

> 通用前提：每批开始前用 B0 的 [export_project_state / verify_export](../implementation-roadmap/REFACTORING_BATCHES.md) 工具备份受影响数据（见 §3）；每项变化必须带组合根级的回退开关或旧版本兼容路径；开关名/配置键为建议（`PROPOSED`），由各批设计定稿并写入交付说明。回滚后的验证至少包含：受影响契约/故障注入/字节 golden/隔离 PG 或 SQLite 冒烟/数据核对（记录实际结果）。

### B0 基础保障

- **保护措施**：仅测试/工具/指标新增；一切只读复制/临时目录；不修改业务；基准/备份结果写到显式输出路径；B0.8 记录 D0 导入副作用/依赖/能力基线（只读脚本，不改变依赖/导入）。
- **回滚触发**：工具误写仓库/用户目录、测试读取真实数据、指标/端口改动影响业务行为。
- **回滚步骤**：停止使用该工具 → 还原其新增文件/测试（未来授权 PR 回退）→ 保留已生成报告但标注无效/来源；若指标新鲜度影响监控，先禁用对应指标发射。
- **回滚后验证**：原测试套件与基线字节 golden 不变；无残留临时文件/密钥/书稿进入仓库；`git status`（只读）确认无预期外文件（本阶段不做 Git 写操作）。
- **禁止动作**：删除已生成备份/基准原件；在工具中默认读取真实 data-root 而不要求显式路径。

### B1 翻译链路可靠性

- **保护措施**：子项开关/兼容字段（账本 v2、错误投影格式、锁边界、术语抽取失败语义）；旧 `usage-pending.json`/`usage.json` schema v3 兼容读；改动前备份受影响项目运行目录/DB 与术语库；模型可见字节 golden 作为合并门禁；B1.5 仅在 D-04 批准后实施并保留显式本地开发 opt-out。
- **回滚触发**：R4-01 双计/丢账对账异常；R4-02 抽取成功率/重试异常或失败后仍写检查点；R4-03 锁重入/任务卡住/并发覆盖；R4-06 请求字节/路由指纹变化或失败率/重试率显著上升；R4-15 哨兵泄漏；R4-16 部署被误锁死且无明确 opt-out。
- **回滚步骤**：停用对应子项开关并回到旧协调器/旧事件字段/旧锁路径（确认新字段/新表数据仍在且旧代码可读）；若回滚涉及账本，先导出 v2 账本与 pending 日志对照，禁止手工改写累计值；按需回退到上一发布版本；B1.5 若已上线，需在保留安全提示的前提下按用户批准回滚并记录风险接受。回滚不做 Git reset/force push。
- **回滚后验证**：重跑共享 tracker 交错 flush/异常注入矩阵、术语抽取失败用例、`run_steps` 锁计数、错误哨兵用例、原提示字节 golden、原账单数据比对（差额=0 或已解释）；确认没有 pending 日志遗留无人处理。
- **禁止动作**：删除 `usage.json`/`usage-pending.json`/事件来“重置”；直接把账本改回旧值；关闭 fail-closed 后不记录 D-04 风险接受。

### B2 数据库与数据访问

- **保护措施**：旧 `Storage` 外观/旧实现保留；PG 迁移只追加版本、先备份（不修改已发布 v1–v3，新增版本按合并顺序编号）；SQLite/Desktop 只增列/表，先做完整文件备份+完整性检查；Web 删除墓碑先写标记再删文件；备份契约 fixture 先测试；术语表不在此批迁移；`catalog.sqlite3` 的 `user_version` 变更归 B3 统一处理（旧应用会拒绝新库，见 B3）；数据库审计的 Q-DB-01…Q-DB-15 只作静态嫌疑，修复前按 B0 基线实测（尤其 `quick_check` 次数/耗时、整章写放大、两阶段账本每批开销）。
- **回滚触发**：R4-09 项目无法读取/导出/初始化失败、迁移失败或升级恢复 fixture 失败；R4-10 三后端契约/parity 差异；R4-11 旧版本无法读取新数据；R4-22 契约测试在真实 PG 上大面积失败或无法运行。
- **回滚步骤**：关闭端口/墓碑/时间戳等子项开关或回退到旧外观实现（新列/新表保持不动）；若迁移脚本已应用但新代码需回退，使用兼容旧版本/前滚修复脚本（不 DROP 新列）；Web 删除墓碑回滚时保留墓碑识别逻辑或让旧代码跳过墓碑行，不得把已删文件的项目恢复为可见可用；需要恢复数据时从迁移前备份恢复到隔离目录核对后再由用户决定恢复范围。禁止未经批准对生产数据库做 DROP/回滚脚本。
- **回滚后验证**：File/SQLite 本地 + 隔离 PG 契约 suite；备份恢复演练（Rust↔Python fixture）；删除/导出/用量/历史 smoke；旧项目（含旧 schema/旧时间戳/旧 review key）读取与导出；数据计数/哈希与备份对照。
- **禁止动作**：物理删除新列/新表/迁移版本记录；未演练就恢复生产库；跳过隔离 PG 集成仍宣称 B2 验收通过。

### B3 任务调度与 Provider 架构

- **保护措施**：旧状态列/旧 claim/CAS/恢复路径与旧回执格式保留一个发布窗口；lease 新表/列只增且带 epoch（`owner_id/lease_epoch/lease_expires_at/heartbeat_at/cancel_requested_at/pause_requested_at/idempotency_key` 等；PG 新迁移版本草案 v4，Desktop catalog `user_version+1`（草案）、只增 JSON 字段）；默认不上线新 lease 判定给未知任务（先排空/过期）；开关草案 `scheduler_contract`（P1 默认关，按宿主启用）；Provider 按 `provider_core_v2`/kind 白名单分阶段（Q0–Q4）且指纹/默认 wire 字节 golden；旧解析/摘要/重试实现保留；导出旧发布路径保留；Provider 取消延迟受 SDK timeout/deadline 限制，不承诺抢占在途 HTTP。
- **回滚触发**：R4-04 重复执行/重复写、lease 过期误杀长调用、恢复后失管/卡死、旧 API 状态投影不一致；R4-05 取消不释放或清理误删；R4-06/R4-17 wire 字节/路由指纹变化、usage 异常、重试/失败率显著变化；真实 PG/SQLite 故障注入失败；旧版应用无法打开升级后的 Desktop catalog 导致本地不可用。
- **回滚步骤**：先冻结新任务受理/迁移类改动 → 让在途新 lease 任务按“禁止新 lease、旧路径接管前检查 owner/epoch 并等待过期”安全收敛（不能直接杀写者）→ 关闭对应开关/回退到上一版本；旧状态列仍写入以保持投影；**Desktop catalog 回滚特别约束**：`catalog.require_current` 拒绝旧版本库，旧应用无法直接打开已升级的 `catalog.sqlite3`——回滚到旧版应用必须使用升级前备份恢复，或重新安装升级前保留的上一版本并按其数据格式恢复（需演练；禁止手工改 `user_version` 绕过完整性校验）；PG 新列可空/默认，旧应用可忽略；Provider 回退到旧解析/摘要/身份实现（Q1 旁路可移除、旧 executor 保留），保留 usage 已发布值并核对；导出回退旧发布路径，已取消/失败产物由清理 sweep 或人工按批准清理（不删除已发布文件）。
- **回滚后验证**：状态机/故障注入（崩溃点、重复投递、租约过期、旧 owner 迟到写入被拒）与旧路径恢复测试；长模型/Fake 慢响应下 lease 不误杀；导出取消/清理；账本对账；路由/模型指纹与请求字节 golden；旧状态字段/API 兼容；PG/SQLite 锁/并发测试。
- **禁止动作**：删除新 lease/Job 表或 pending 状态；把新状态硬写回旧枚举；停用 lease 前不处理在途租约导致任务失管；未经 D-04 批准贸然对 Web 启用/更改鉴权。

### B4 术语库独立化

- **保护措施**：旧每项目术语表（`glossary.db`、`state.sqlite3` 表、PG `glossary`/`term_conflicts`）在 B4 全程保留且不被迁移改写；新增独立 catalog（CLI `config.state_dir/glossary/catalog.sqlite3`、Desktop `<workspace>/glossary/catalog.sqlite3` 与项目目录/catalog 分离、Web PG `glossary_*` 表），不改旧表；回填幂等可重入并有 `glossary_migration_run/item` 台账；`glossary.backend=legacy|shadow|library` 三态（默认 `legacy`）；`shadow` 期读/写 legacy，后台同步器幂等同步到 catalog + 只读影子比对（**不静默双写**；`sync_gap` 阻断）；迁移前用 `export_project_state` 导出旧术语/冲突（含哈希）并演练恢复；cutover 前必须实现并演练反向导出工具 `export_project_views_to_legacy`；切换前验证有效视图/渲染字节/指纹一致与任务 pin 可解析；备份顺序先 catalog（含快照）再项目（含 pin）。
- **回滚触发**：R4-07 任何术语数/字段/顺序/冲突/notes/别名差异未被解释或影子比较不一致/`sync_gap`；R4-08 提示字节/术语指纹/缓存命中变化、`pin` 缺失或 `GlossarySnapshotMissing`；R4-11 cutover 后新写入只存在 catalog（未反向同步前无法回退）；回填不可重复/中断后无法收敛；pipeline/审阅回归。
- **回滚步骤**：`shadow` 期：设回 `legacy`（catalog 可丢弃/保留重跑，旧表从未改写）；cutover 后 Bake 期内：立即设回 `glossary.backend=legacy`，**先运行已演练的 `export_project_views_to_legacy`** 把 cutover 后 catalog 的变更（库管理/导入/冲突解决/项目 override）按当前项目视图还原为各项目 legacy 术语表整表替换（rowid 顺序按快照 position）并核对报告/校验和，再让新任务在 legacy 下运行（旧 pin 任务继续只读快照）；若反向导出未完成/失败，保持冻结并仅只读旧快照，不得丢弃 catalog 新数据；Bake 期后不再支持直接回滚，只能从备份恢复或从 catalog 导出重建；不得删除新库/旧表；不得擅自清理旧 `term_conflicts`/notes；用户可见状态恢复到切换前行为；缺失 pin 快照时返回 `GlossarySnapshotMissing` 并提示重新 pin，不静默用最新快照。
- **回滚后验证**：逐项目旧术语表与回填前备份/哈希对比（无丢失/篡改）；旧读路径下 pipeline/审阅/术语 UI smoke；渲染字节与术语指纹 golden；迁移中断重试；catalog 数据保留且可再导入；影子/反向导出日志复核；恢复顺序（先 catalog 后 pin）演练。
- **禁止动作**：回滚时删除新术语库/catalog 表/绑定/历史/旧表；未确认反向前直接覆盖旧术语表；跳过影子比较或未演练反向导出就 cutover；把术语共享/覆盖语义（PD-07/Q-P6 未决）随迁移默认开启；Bake 期后未经批准物理删除旧表/备份。

### B5 EPUB 功能裁剪

- **保护措施**：按隔离文档 I0–I5 推进：I0 记录决策 + D0 基线（导入副作用/依赖闭包/产物大小/能力清单）；I1 仅 R-01/R-02 清理（先迁移等价断言）；I2 能力注册表 + 类型化错误（`OptionalComponentUnavailable`/`optional_component_unavailable`）+ 懒加载（`formats/documents.py`、`formats/assemble/writer.py`、`formats/ingest/segmenter.py`、`routers/glossary.py` 去除急切导入），**不移动依赖、不删功能、默认全集行为不变**；I3 按 PD 决策把 PDF 依赖移入可选 extra（草案 `wenyi-core[pdf]`），同步 `uv.lock`、`Dockerfile.api`、sidecar/CLI 收集清单、`check_backend_packages.py`；I4 可选阶段/宿主（Review/Autofix、Anki、Web、Desktop 更新器等）按 PD 决策；打包矩阵（默认档无 extras/完整档各 extras）；BabelDOC 插件清理不删当前/回滚目标；未获用户逐项批准不做删除（I5）/默认关闭/移出安装；不新增架构豁免。
- **回滚触发**：R4-12 默认档 `import wenyi_core`/EPUB 导入/导出/CLI `--help` 失败或仍加载 `pypdf`/`mineru_*`/`pdf_bridge`；保留格式/项目导出失败、内部依赖断裂；R4-13 最小安装导入失败/漏文件/PyInstaller 收集过多或不足/AGPL 或边界违规；R4-14 出现未批准删除/默认变更；打包/安装/启动/签名冒烟失败（批准环境内）；提示词/缓存身份/导出字节出现差异或关闭可选组件后既有项目数据不可读。
- **回滚步骤**：I2 回退能力注册表/懒加载 PR（原导入路径恢复、功能不变，不新增架构豁免）；I3 把依赖移回必需项并恢复打包清单，由 `uv`/`pnpm` 重新生成锁文件（不手工改锁）；I4 配置/功能开关切回并恢复路由/CI（不删数据）；默认全集装配恢复；R-01 若删后暴露回归则从上一版本恢复模块并修正迁移断言（测试不得回退成测旧死代码）；插件旧安装清理若误删运行版本则从保留的上一版本/缓存恢复；若已批准 I5 删除项出问题，回滚到上一发布版本并停止后续删除，恢复弃用窗口。
- **回滚后验证**：默认档 `sys.modules` 断言/最小 Core/CLI/Desktop 安装/启动/EPUB 全流程冒烟；完整档（安装 extras）原 PDF/BabelDOC/格式测试通过且行为/提示词/缓存/输出字节与基线一致；保留格式/EPUB 输出字节回归；旧项目读写/导出（含旧配置字段可解析）；AGPL/依赖扫描；`/capabilities`/CLI 帮助/UI/真实可用组件一致；文档与 UI 能力提示一致；与 D0 基线对比（实测才写收益）。
- **禁止动作**：为回滚恢复用户数据/书稿到仓库；未经用户批准重新引入已确认的安全风险（如未签名清单自动 latest）而不加临时缓解；删除用户既有格式状态/项目文件；在 I2/I3 混合阶段移动 `formats/*` 模块路径或拆包；通过放宽 `test_architecture_boundaries.py`/`test_backend_boundaries.py`/`platform-boundaries.test.mjs` 实现隔离。

### B6 前端与交互

- **保护措施**：协议/事件版本化、旧字段与旧失效路径保留一个兼容窗口；Schema 生成快照可回退；`chapterIssues` 等修复单独可回退；运行时校验对旧字段宽容；术语 UI 支持 legacy 模式；本地偏好键不变；Web token/Desktop token 不写新存储；真实 WebView 冒烟独立于 mock E2E。
- **回滚触发**：R4-18 旧客户端/事件失配、陈旧或请求风暴、控制面类型/错误码漂移；R4-19 真实打包 WebView 失败；R4-15 密钥/敏感信息进入前端/日志。
- **回滚步骤**：服务端协议版本开关切回旧事件/字段（保留新增字段为可选），客户端回退上一发布版本或切回旧查询失效/轮询策略；注册表改动按子项回退（旧 key 别名保留）；术语 UI 回退 legacy 页面；不回滚用户本地偏好，不删除用户数据；真实 WebView 回归阻塞发布，不绕过。
- **回滚后验证**：两端 typecheck/build、schema 生成/`check:schema`（若启用）、共享 UI 边界测试；Web/Desktop Playwright mock E2E（完成/恢复/重连/术语/错误码）；请求峰值/首屏基准；打包 WebView 冒烟（按计划实际运行或明确未运行）。
- **禁止动作**：删除用户 Web 本地 token/偏好以“修复”；把 mock E2E 结果当真实 WebView 验证；绕过 schema-only 生成保护把 Desktop 控制路由暴露到主 OpenAPI 以图省事。

### B7 架构整合与清理

- **保护措施**：清理只在退出窗口、数据/调用方审计与用户批准后进行；旧数据/旧表/旧 artifact 不先删；上一发布版本/标签可回退；备份/归档/导出路径先保留；性能/回归门禁可降级为报告而非删除测试。
- **回滚触发**：清理后发现未识别调用方/旧数据依赖、回归/性能退化、文档/迁移说明缺失、R4-11/R4-14/R4-21/R4-22 风险出现。
- **回滚步骤**：停止后续清理项；恢复被清理的上一版本组件/兼容读（以 revert/修复 PR 方式，未来授权）；若已物理删除旧数据（仅限用户明确批准且备份存在），从备份恢复到隔离位置核对后再按用户决定恢复；不删除备份；不执行未授权 Git 历史操作。
- **回滚后验证**：完整验证矩阵（离线 Python/Rust/前端/契约/隔离 PG-Redis/打包冒烟）；基准与 B0 对比；架构边界豁免核对；迁移/恢复演练。
- **禁止动作**：未经用户批准删除旧表/旧数据/备份；为过门禁删除或无限重试失败测试；用未运行的环境结果填验收。

### G 整书重写程序（若触发）

- **保护措施**：独立分支/worktree/预算与授权；契约冻结与 golden/回放/双跑；新旧并行、按项目/开关切换；新核心不直接写生产数据除非 R3 获批；旧核心与旧数据保留。
- **回滚触发**：影子/回放对照不达标、输出/Prompt/费用/用量/性能不可接受、恢复/一致性回归、用户撤销立项。
- **回滚步骤**：在 R1/R2 直接停止原型（不影响生产）；R3 后关闭新核心开关切回旧核心，保留新核心写入的隔离数据并导出/核对，绝不删除旧核心数据/账本；按用户决定是否终止程序。
- **禁止动作**：把 G 混入普通批次、未冻结契约先切换、同时改产品范围（PDF/BabelDOC/SDK/Web/非 EPUB/术语语义）。

---

## 3. 迁移前备份要求（所有数据迁移/破坏性变更前必须满足）

> “破坏性”包括：写生产库/数据根的迁移、改变权威读写路径的切换（术语 cutover、Job/lease 权威、协议切换）、可能影响旧版本读取的 schema/索引变更。备份与恢复演练在隔离环境执行，不在本阶段（Stage 4）执行。

| 对象 | 迁移前必须备份/导出 | 校验与恢复演练 | 保留/访问 |
| --- | --- | --- | --- |
| File/CLI 运行目录 | 整个项目运行目录（`manifest.json`、`chapters/`、`events.jsonl`、`usage*.json`、`glossary.db` 及 `-wal/-shm`、`reviews/`、`precision/`、`workspaces*` 等）或经 `export_project_state` 的规范导出 + 文件清单/SHA-256 | 复制到隔离临时目录 → `verify_export` 逐文件哈希/计数 → 用旧/新版本只读打开并核对 manifest/章节/术语/账本；确认 `glossary.db` WAL 已正确处理 | 备份保存到用户控制、仓库外、访问受控的路径；至少保留到迁移后稳定窗口结束 + 一个发布周期；不放入仓库/不提交 Git |
| SQLite（Desktop 目录库 `catalog.sqlite3` + 每项目 `state.sqlite3` + 术语 `glossary/catalog.sqlite3` + 旧 `glossary.db`） | 在写者停止/快照一致时用 SQLite backup API 或安全复制（含 WAL/SHM）生成文件副本 + 清单哈希；目录库先记 `application_id`/`user_version`；术语 catalog 与项目分开记录；**本地两存储单元（catalog 与项目）不共享事务，备份顺序先 catalog（含快照）再项目（含 pin）** | 副本上运行 `PRAGMA integrity_check/quick_check`、`user_version` 检查、关键表计数；在隔离数据根启动旧版/新版只读流程核对项目/章节/术语/任务/导出；恢复时若 pin 指向的 `snapshot_id` 不在 catalog 中，任务启动必须报 `GlossarySnapshotMissing` 并提示重新 pin（不静默用最新）；`verify_export` 校验 | 同上；Desktop 备份不得与数据根混放；保留策略与 Desktop 更新备份的 3 份/5 GiB 账本区分（迁移备份单独管理），不自动清理未确认备份；**`user_version` 升级后旧应用拒绝新库**（`catalog.require_current`），升级前那份备份/上一版本安装包必须保留到稳定窗口+一个发布周期 |
| PostgreSQL（Web） | 迁移前 `pg_dump`（或等效一致快照/只读副本）+ 记录当前 `schema_migrations` 版本/迁移脚本校验；关键表行数/SHA 摘要（projects/chapters/segments/glossary/term_conflicts/artifacts/events/jobs/exports/usage 列；B4 后含 `glossary_*` 表） | 恢复到隔离测试库/临时 schema → 运行 `run_migrations`/只读烟雾（项目/章节/术语/导出/任务）与行数/摘要对比；确认连接池/锁不跨到生产 | 备份加密/访问受控（个人也需防泄露）；不存入仓库/产物包/诊断包；保留到稳定窗口 + 一个发布周期；不删除旧备份直到用户确认 |
| 独立术语库（B4 及以后） | 备份 catalog 文件（SQLite 在线备份/`VACUUM INTO`，WAL/SHM 由备份 API 处理）或 PG（同库 `pg_dump`）+ 可移植导出 `.wenyi-glossary.json`（库级、带 digest）；导出全部库/术语/义项/别名/fact/note/冲突/绑定/快照/迁移台账 + 校验和；旧每项目术语表也一并备份（见上） | 导入临时术语域并逐条/逐顺序比较；旧/新有效视图（渲染字节、顺序、指纹）对比；恢复演练后确认旧表未被改写；恢复顺序先 catalog 后项目 pin，缺失快照报错 | 与用户数据同等级保护；导出可给用户自持；报告/台账不写绝对路径/主机名/用户名；不删除旧表备份直到稳定窗口结束 |
| Artifacts/工作区/审阅/精度历史 | 若迁移会新增命名空间/改写键：先打包受影响前缀（`reviews/`、`precision/`、`workspaces*`、`workspace-publications/`）或导出清单哈希；不需要改写的也保留原样 | 抽样打开/校验（review result、autofix index、precision publication、workspace recover）；确认新代码可读旧键或旧代码忽略新键 | 只读归档，不进入仓库；保留至退出窗口结束 + 一个发布周期 |
| 配置/设置/凭据引用 | 全局/项目配置文档与 `configuration_backups` 行导出；凭据只备份**引用元数据**（不导出密钥明文；Desktop 仍由 keyring/session 管理） | 在隔离环境重建设置/项目 config 快照并验证 revision/校验函数；确认备份中不含密钥/令牌 | 凭据备份不得含明文；不含真实 `.env`；备份访问受控 |
| 备份通用校验 | 清单（文件/表、大小、SHA-256、schema/版本、时间戳、来源）写入备份目录；执行恢复演练记录（隔离路径、结果、耗时/错误） | 恢复演练必须成功才可执行迁移；失败则迁移阻塞（不跳过） | 备份不自动删除；清理需用户明确批准；清理前确认至少一份可用备份 |

**迁移前检查表（全部 Yes 才执行）**：①受影响对象已备份并校验；②恢复演练成功；③迁移/回填可幂等重入且已测试中断；④有可执行回滚步骤与开关（或前滚修复方案）并演练；⑤用户已批准迁移与窗口（尤其不可逆步骤）；⑥隔离环境/临时目录/测试服务就绪，未连接真实用户数据做实验；⑦旧读路径/旧数据保留承诺明确；⑧回滚后验证用例与负责人已记录。任一 No → 不上生产/不切换。

---

## 4. 数据迁移专项策略（项目状态 & 术语库）

### 4.1 阶段与共存

1. **Expand**：新增表/列/库/端口/兼容字段（只增）；旧代码不改也能运行（新结构可空/默认）。先备份并演练。
2. **Backfill**：幂等回填旧数据到新结构（分批/可重入/进度记录/校验和）；记录每批开始/结束/跳过数；失败可重跑；不修改旧数据。
3. **Dual-read / Shadow-compare**：读请求仍以旧结构为权威；同时读新结构生成影子比较（术语：条数、逐字段、顺序、有效视图渲染字节/指纹；项目状态：关键字段、章节/段/usage/事件计数）；差异写入迁移专用指标/日志（不含书稿正文），差异必须为 0 或逐项由用户确认；比较失败不改变业务响应。
4. **Dual-write（仅在明确需要时）**：为每处定义唯一主写方（旧主+新镜像，或新主+旧镜像）；失败可重试/补偿；双写失败告警并使该次业务请求按策略失败或回退，不能静默成功一边；双写不长期保留，定义退出条件。**术语域专项不使用静默双写**：GLOSSARY_MIGRATION_PLAN 规定 `shadow` 期读/写 legacy、后台同步器把 legacy 变化幂等同步到 catalog（写只写 legacy），如需其他双写必须单列设计/批准。
5. **Cutover**：按宿主/项目/用户批准逐步切读/切写权威；切换前最后一轮影子比较为 0 差异；保留旧权威为只读和导出；观察窗口内可切回。
6. **Contract**：退出窗口和用户批准后由后续独立任务移除旧路径/旧表/旧字段/双写代码；不在此前删除任何旧数据/备份。

### 4.2 术语库专项（B4，最高数据风险）

- **流程与门（GLOSSARY_MIGRATION_PLAN Gate 0–4）**：Gate 0 用户批准范围/时间窗且无运行中/排队任务、已恢复 `workspace-pending` → 备份 + 恢复演练 → 建 catalog schema → dry-run/inventory → Gate 1 盘点一致 → 正式回填（每项目事务 + 台账）→ 对账 → Gate 2 计数/校验和/`guidance` 重建/`render_legacy` 逐字节比较 100% 通过 → `shadow` 影子窗口（零阻断差异/无 `sync_gap`）→ Gate 3 用户批准 cutover → `library` + Bake 期 → Gate 4 后另行授权清理旧表。
- **保序与字节**：默认一项目一 `legacy_migration` 库 + link（`priority=100`、`follow`），回填保留 `rowid`/`insertion_id` 顺序 → `position` 与字段；有效视图排序规则在迁移期必须让每项目与旧 `all_terms()` 顺序一致；验证 `render_glossary`/`render_term_notes` 与审阅/精度指纹逐字节一致（`renderer_version` 固定 legacy）；未确认前不开启多库绑定对既有项目的影响（默认单库/锁定快照）；`--consolidate` 合并库默认关闭，仅显式使用。
- **冲突/notes/别名**：旧 `term_conflicts` 按原 `resolved`/时间戳/字段迁移，不合并/丢弃（resolved 行作历史，open 行保留/按部分唯一索引去重；孤儿冲突 `term_id=NULL` 并报告）；`note` 逐行解析为 `glossary_note_fact`/`glossary_term_note.body`，must 保证 `guidance(note, source)` 与旧输出逐字符一致，非法输入阻断并报告（不静默丢弃）；aliases 原序/原拼写（`alias_key` 仅规范化去重）；同 `source` 大小写/全半角碰撞不自动合并，按规则进入冲突/报告；空 target/未知 status/非法 JSON 阻断。
- **回退的完整性**：`shadow` 期 legacy 从未被改写，设回 `legacy` 即可；cutover 后 Bake 期回退必须先用 `export_project_views_to_legacy` 把 catalog 变更（库/导入/冲突解决/项目 override）反向导出回各项目 legacy 术语表并核对校验和，**该工具未实现并演练前不得 cutover**；Bake 期后不支持直接回滚，只能从备份恢复或从 catalog 导出重建；pin 缺失报 `GlossarySnapshotMissing`，不得静默用最新快照。
- **验收数据**：影子比较/对账覆盖 M-01…M-14 合成夹具 + 冲突/别名/多语言/ruby/长标题/空 note/大小写碰撞/孤儿冲突/大量术语（性能）；真实用户项目只在用户授权的备份副本上、由其选择是否做迁移演练（本阶段不读私有书籍）。

### 4.3 项目状态/存储专项（B2/B3）

- **Web 删除墓碑**：先持久化删除标记（表/列），使列表/读取/导出/新任务拒绝或隐藏删除中项目；文件清理可重试；最后删行/删除目录。回滚代码必须识别墓碑，避免把半删除项目当正常项目。崩溃测试覆盖：标记后崩溃、rmtree 部分失败、删行前崩溃、清理重试、删除期间导出/下载竞争。
- **Job/lease**：新增表/列只增，旧状态列继续写；旧回执优先读；切回旧恢复逻辑前必须把“已被新 lease 接管/处理中”的任务安全收敛（等待过期/显式完成/标记中断可恢复），不能直接让旧逻辑误认领或永久 running。`project.status` 投影保持旧 API 值域；升级时存在 `queued/running/pausing` 任务与中断续跑场景按 `TRANSLATION_REWRITE_FEASIBILITY.md` §5.3 逐项演练。
- **时间戳/quick_check**：UTC 排序新增列/双读兼容旧文本；`quick_check` 缓存策略先验证损坏检测仍有效（注入损坏文件）；不做无回退的物理重写。
- **备份契约**：Rust 写快照/Python 恢复的 fixture 先行；schema 版本未知/旧版/损坏/中断的安全拒绝/恢复测试纳入 CI；回退到旧代码时旧版本需仍能读新备份（或在 fixture 中明确拒绝并提示）。
- **旧应用读新库矩阵（回滚前必须查表）**：

| 写入变化 | 旧应用/旧代码读新数据 | 回滚含义/限制 |
| --- | --- | --- |
| PG 可空新列/新表/jobs 租约列、部分索引 | 旧代码忽略新列/表可运行（不带新 lease 语义）；旧应用不写新列 | 可回滚到旧应用（新列保留，旧应用走旧恢复逻辑；需先收敛新租约） |
| Desktop catalog `user_version+1`（B3 草案） | **旧应用拒绝打开**（`catalog.require_current`） | 回滚旧应用必须使用升级前备份恢复或保留的上一版本安装包/数据；禁止手改 `user_version` 绕过；升级前备份必须保留到稳定窗口+一个发布周期 |
| SQLite 项目 `state.sqlite3` 新列/表（`user_version` 递增） | 旧应用可能按版本检查拒绝（须确认具体 `_check_schema_version` 行为）；至少未知表/列存在风险 | 同样保留升级前备份/回滚包；回滚前先在隔离数据根用旧版应用实测打开 |
| File 旧目录内新 naming/新文件（若有） | 旧代码忽略未知文件或按旧键读取；不得覆盖旧键语义 | 新键/版本化 artifact 保留；回退不清空新键（导出/归档） |
| 术语 catalog 独立文件/PG `glossary_*` 表 | 旧应用不读新库（legacy 模式继续读写旧表）；legacy 表全程只读保留 | 回滚 `glossary.backend=legacy`，cutover 后先用反向导出同步 catalog 变更；旧表不被改写，Bake 期内可回退 |
| 协议/事件新增字段/新版本 | 旧客户端忽略未知字段（按兼容窗口验证）；新状态由服务端投影旧值 | 关闭协议版本开关/回退客户端；旧字段保留一个兼容窗口 |

### 4.4 可回退性检查（每项迁移）

- 新写入是否会被旧代码读取/忽略/拒绝？列出矩阵（旧读新=OK/明确拒绝不可静默破坏）；旧写新读同理。
- 回退是否丢失新结构独有写入（如 `library` 期 catalog 变更、新租约列/账本字段）？若是，是否已提供导出/反同步/反向导出（`export_project_views_to_legacy`）？没有则不得 cutover。
- 是否可在隔离环境完整演练“迁移→回滚→再迁移”循环？未演练不得上生产/真实数据。

---

## 5. 失败检测、验收与事件响应

### 5.1 检测信号（规划；实际名称以 B0/B3 落地为准）

- **数据/状态**：迁移影子差异计数/字节比较、双写失败/重试计数、回填进度/跳过数、备份校验失败、跨后端契约失败、行数/哈希对账异常。
- **任务/调度**：lease 过期/续租失败、重复 claim/重复执行检测（同 job 回执/写次数）、恢复动作、任务状态停留时长（running 无进展/无心跳）、取消到释放时延、导出清理失败/残留目录计数、队列深度与池等待。
- **账本/Provider**：usage flush 冲突/重放、账本对账（与 provider 报告/已知样本偏差仅作触发，不伪称真实费用）、重试率/原因分布、failover/等待/预算耗尽、请求字节/路由指纹 golden 变化。
- **安全/隐私**：哨兵密钥/书稿文本命中（测试与日志扫描）、错误摘要投影测试失败、未授权外部请求/主机、插件/清单校验失败、备份中疑似密钥/凭据字段。
- **前端/平台**：协议/schema 漂移、E2E 失败/flake 率、WS 重连/补齐失败、请求峰值、真实打包 WebView 冒烟结果、页面错误/请求失败诊断（不含敏感内容）。
- **测试/进度**：关键测试 skip/未运行、CI 门禁失败/flake、基准环境/方差异常、批次未验收即启动下一依赖项。

**“停线”（stop-the-line）触发（任何一条立即暂停相关写入/迁移/切换，保留现场）**：疑似数据丢失/损坏或账本双计/丢账；密钥/书稿内容进入事件/日志/仓库/备份；重复执行导致重复写入或不可解释状态；迁移影子差异不可解释；隔离环境测试大面积失败或生产 smoke 失败；用户撤销授权。

### 5.2 验收门禁（摘要，详细方法/阈值见 [TESTING_AND_BENCHMARK_STRATEGY.md](TESTING_AND_BENCHMARK_STRATEGY.md)）

- **每批通用**：受影响测试实际通过；故障注入矩阵通过；字节/指纹 golden 通过；迁移/回滚演练（涉及数据时）通过；独立审阅无 Blocker；备份校验完成；未执行项如实列出；用户对条件/范围批准。
- **B0**：harness 自测/确定性/零真实依赖通过；备份校验工具恢复演练；基准基线记录（仅授权运行后）、环境/夹具信息完整。
- **B1**：TD-02/03/10/28 对应用例通过；共享 tracker/异常窗口不重不漏；无哨兵泄漏；`run_steps` 单锁；golden 不变；B1.5 按 D-04 或记录缺省。
- **B2**：三后端契约/真实 PG 集成通过；内存 fake 无路径；墓碑崩溃恢复；PG 锁不无限阻塞；SQLite 时区/quick_check 基准；跨语言备份 fixture；缓存统一；无引擎更换。
- **B3**：状态机/lease/幂等/取消/恢复故障注入与真实 PG/SQLite 通过；Desktop 并发上限；导出插槽释放/清理；Provider 指纹/字节 golden 不变、usage/错误策略通过；旧状态兼容。
- **B4**：影子窗口差异为 0/解释且无 `sync_gap`；cutover 后旧视图/渲染/指纹一致；`glossary.backend` 三态（legacy、shadow、library）切换、影子同步/反向导出 `export_project_views_to_legacy` 与回退演练通过；pin 缺失报 `GlossarySnapshotMissing`；无术语丢失/静默覆盖；M:N 语义符合用户批准。
- **B5**：批准范围内最小核心与 extras 安装/冒烟/AGPL/边界通过；保留功能行为不变；未批准能力未被删除/关闭；打包矩阵有记录。
- **B6**：`chapterIssues`/控制面错误码/schema/事件补齐/运行时校验 E2E 通过；协议兼容窗口；基准对比；WebView 结论如实。
- **B7**：清理项获批且无回归；全量矩阵实际通过；基准对比；Route B/重写评估经用户审阅。

### 5.3 事件处理流程（事故/回滚时；个人项目轻量版）

1. **发现与分级**：按影响分 **S0**（数据丢失/损坏、密钥泄漏、不可逆错误删除）、**S1**（重复计费/重复执行、迁移不一致、关键路径不可用）、**S2**（局部回归/性能退化/测试门禁失效）、**S3**（轻微/文档/工具问题）。
2. **立即止损**：S0/S1 立即停止相关迁移/切换/新任务/发布；不删除任何现场文件、日志、账本、备份、数据库；隔离受影响服务/目录；不把敏感内容贴到公开/仓库（用哨兵/哈希描述）。
3. **保留证据**：记录时间线、commit/版本、环境、命令/输出、受影响的指标/事件 ID（脱敏）；保存故障前后备份/导出；不手工改写账本或数据库记录来“修复外观”。
4. **诊断与选择**：用回滚决策树（§6）判断停用开关/回退上一版本/前滚修复/数据恢复；任何恢复生产数据先恢复到隔离位置核对（哈希/计数/只读 smoke）再经用户确认覆盖范围。
5. **执行与验证**：按批次回滚步骤或前滚修复；执行回滚后验证（契约/故障注入/冒烟/数据对账）；记录结果与未解决项；若回滚无法恢复一致，则保持冻结并升级给用户决策（可能需要从备份恢复/进一步开发修复）。
6. **复盘**：24–72 小时内（个人节奏可自定）写无责复盘：根因、检测缺口、缓解、行动项、补回归测试/故障注入用例、更新风险登记/批次/ADR 状态（仅后续授权 PR）；不删除事故记录。
7. **重新进入**：只有根因修复、回归测试、恢复/回滚演练与用户批准都完成后才恢复迁移/切换；不在未验证前重复原动作。

---

## 6. 回滚决策树

```mermaid
flowchart TD
  A["发现异常：数据/账本/密钥/迁移/行为/性能"] --> B{"涉及数据丢失损坏、密钥泄漏、重复计费或重复执行？"}
  B -->|"是（S0/S1）"| C["立即停止迁移/切换/新任务；保留现场、日志、账本与备份；不删除任何数据"]
  B -->|"否"| D{"影响是否可通过已批准的子项开关或单宿主回退控制？"}
  D -->|"是"| E["关闭对应开关/回退该子项实现；保留新表新字段数据"]
  D -->|"否或不确定"| F{"是否已向新结构/新协议写入旧代码不可读的数据？"}
  F -->|"否"| G["回退到上一已知良好发布版本；保留备份并记录批准"]
  F -->|"是"| H["保留并导出新数据；切回旧读写路径或前滚修复；反同步需要在先"]
  C --> F
  E --> I["回滚后验证：契约、故障注入、golden、隔离 PG/SQLite、数据对账与冒烟"]
  G --> I
  H --> I
  I --> J{"验证通过且数据一致？"}
  J -->|"是"| K["记录事件与决定；安排复盘、补回归测试；经用户批准后才重新进入"]
  J -->|"否"| L["保持冻结；禁止继续迁移/清理/删除；保留现场；必要时从备份恢复到隔离位置核对后交用户决策"]
```

> 禁止分支：禁止以“重新跑一遍迁移/清空表/重置账本/删除失败目录/删库重建”作为首选修复；任何数据恢复/清理/物理删除需用户明确批准并保留备份。

---

## 7. 外部/不可逆事项（排除在回滚范围外，本阶段均不执行）

| 项目 | 性质 | 为何不在本计划回滚范围 | 授权/处理 |
| --- | --- | --- | --- |
| 本地 Git `remote remove upstream`、`pull.ff only` 等 | 本地配置/可逆 | 属治理决策 D-01，不是技术批次动作；本阶段不执行 Git 写 | 需用户单独批准；回滚=重新添加 remote/fetch（另行授权） |
| GitHub `Leave fork network` | **不可逆** | 离开后无法重新接入 Fork Network，会失去 Sync fork；本阶段不执行任何 GitHub 写 | D-02 明确批准 + 网页操作专门确认；不在批次/回滚计划内 |
| 个人发布/更新源/签名密钥/PyPI/Pages/插件清单签名（D-03/D-09） | 外部发布与密钥治理 | 涉及外部仓库/平台/凭据，回滚需发布新版本而非撤回历史；本阶段不配置 | 用户单独决定发布渠道与密钥归属；不复用上游凭据；不可逆发布按发布流程处理 |
| 真实付费模型/外部服务调用、真实用户数据恢复演练 | 费用/隐私/外部 | 未授权禁止；成本与外部影响不可“回滚” | 单独预算/环境/密钥批准；本阶段不做任何真实调用 |
| 物理删除用户数据/备份/旧表、清空事件/账本、DROP 列 | 破坏性 | 与回滚原则冲突；需用户逐项批准并保留备份 | 仅 B7 contract 或明确清理任务；本计划默认不做 |
| 删除功能（PDF/BabelDOC/SDK/Web/非 EPUB） | 产品/不可逆体验 | 未获用户批准不得执行；回滚需旧版本可用且可能需要弃用/导出 | 按 ADR-S4-05…08 用户决定；删除仅作为独立批准任务，不在隔离阶段自动发生 |
| 操作系统签名/公证、GitHub Issues/保护等 | 外部/治理 | 独立平台/费用/治理事项 | 单独授权；本计划不涉及 |

---

## 8. 隐私与安全要求（回滚/测试/备份全过程）

- **禁止真实数据进入仓库/测试**：不读取、不复制、不提交用户私有书籍、真实项目状态、真实 `.env`、真实密钥/令牌/签名；所有夹具/基准为合成或公版短文本；测试/基准/备份输出落在临时目录或用户显式指定的仓库外受控位置，并由创建者记录/清理（需经用户批准，不自动删用户备份）。对应 `AGENTS.md` 数据/密钥规则与 `INVESTIGATION_GAPS.md` G-01/G-02。
- **密钥最小暴露**：测试只用明显哨兵假密钥并在断言中确认不泄露；日志/事件/错误/备份/诊断/Review JSON/trace 不包含密钥或原文异常；Desktop 继续只存凭据引用，密钥在 OS keyring/会话；Web 仅环境变量；不在 WebView localStorage 中保存 Desktop token/密钥；不把 `.env`/token 打进备份/镜像/诊断包。
- **备份安全**：备份可能含书稿/设置等隐私数据；存放在用户控制、访问受控、仓库外位置；权限最小化；传输/云存储需用户明确同意；备份清单不包含秘密或全文（只含路径/大小/哈希/计数）；恢复演练在隔离环境，使用后按用户决定清理临时副本；迁移备份与 Desktop 自动备份分开管理，不混入 `state/` 或 Git。
- **错误与观测**：新事件/指标遵循“排除原则”——不含书稿正文、prompt 内容、密钥、完整文件路径（仅必要相对 ID 或哈希）；错误使用稳定 code/分类/安全摘要；原始终端日志也需遵守数据最小化；诊断继续白名单投影。
- **供应链/外部**：BabelDOC 插件解压/签名/固定版本按批准方案；不从未知源下载可执行文件；插件旧目录清理不删除正在使用/回滚版本；不把 AGPL 带入主仓依赖；外部 bridge 默认仅 loopback/显式白名单；更新源治理不随批次偷偷修改。
- **Web 安全默认（D-04 未决）**：在 D-04 批准前，不宣称 Web 默认安全；若用户选择保留无 token/仅内网，需在风险登记/文档中记录为接受风险；未获批准不得擅自切换部署暴露面，但任何对外暴露上线前必须满足 fail-closed 要求或经用户书面例外。
- **回滚中的隐私**：事件复盘/报告/PR 中只记录脱敏事实（项目 ID/哈希/时间/指标/错误码），不粘贴书稿片段/密钥/完整 prompt；需要共享日志时用哨兵替换或摘要。

---

## 9. 风险 → 批次 / ADR / TD 对照（速查）

| 风险 | 批次 | ADR | TD | 回滚/缓解要点 |
| --- | --- | --- | --- | --- |
| R4-01 | B1 | 01/11/13 | TD-03 | 账本 v2 开关、旧 pending 兼容、对账/故障矩阵 |
| R4-02 | B1 | 01 | TD-02 | 抽取失败回归、无完成事件/键、续跑重抽 |
| R4-03 | B1 | 01/13 | TD-10 | `run_steps` 单锁、保存冲突拒绝、锁计数测试 |
| R4-04 | B3 | 02/13 | TD-04/11/13/26/36 | 共享状态机+lease/epoch、旧路径保留、在途租约收敛后再回退 |
| R4-05 | B3 | 02/13 | TD-14 | 导出取消安全点/槽位释放、持久清理 sweep 不误删 |
| R4-06 | B1/B3 | 11 | TD-24/25/28 | 请求字节/路由指纹 golden、策略表逐项批准、逐步回退 |
| R4-07 | B4 | 09/10 | TD-02 | 旧表只读保留、回填幂等、影子窗口=0 差异/无 `sync_gap`、反向导出 `export_project_views_to_legacy` |
| R4-08 | B4 | 01/09/10/11 | TD-25 | 一项目一 legacy 库保序/锁定快照、`render_legacy` 逐字节 golden、快照 digest/position 进缓存身份、成本影响说明 |
| R4-09 | B2/B3 | 03/04/13 | TD-04/07/11/15 | 只增迁移、备份/恢复演练、墓碑旧代码可识别、Desktop catalog `user_version+1` 需备份/回滚包（旧应用拒绝新库） |
| R4-10 | B2/B4 | 03/04/09 | TD-11/12/15/23 | 三后端契约/fake 无路径、parity 测试、Q-DB-01…15 实测、`glossary_*` 仓储契约 |
| R4-11 | B2/B4/B7 | 03/09/10 | 全局 | 回退前导出/反同步（术语反向导出）/双写单主、不删新数据、旧应用读新库矩阵、Desktop catalog 升级窗口 |
| R4-12 | B5 | 05/06/07/08 | TD-08/17/21 | I0–I5 分阶段：能力注册表+懒加载先落地（不改依赖/不删功能）、断言迁移后删旧模块、保留上一版本 |
| R4-13 | B0/B5 | 05/06/07/08 | TD-06/34 | D0 基线、默认档/完整档 extras 安装矩阵、`sys.modules` 断言、AGPL/边界扫描、构建配置可回退 |
| R4-14 | B5/B7 | 05/06/07/08 | 治理 | 未批准不删/不改默认；ADR/D 决策留痕；逐项授权 |
| R4-15 | B1/B3/B5/B6 | 07/11/12 | TD-01/05/27/28 | 哨兵扫描、错误安全投影、插件加固/固定版本、备份不含密钥 |
| R4-16 | B1 | 12/13 | TD-01 | D-04 批准后再做、显式开发 opt-out、文档/测试、记录例外 |
| R4-17 | B3 | 11 | TD-24/25 | 指纹/模型身份 golden、适配器契约测试、按子项开关回退 |
| R4-18 | B6 | 12 | TD-29/31/36 | 协议版本/旧字段保留、注册表表驱动、E2E、schema-only 生成 |
| R4-19 | B6/B7 | 12/14 | TD-32/33 | mock/真实分开报告、打包 WebView 冒烟独立验收 |
| R4-20 | B0–B7（全部） | 01/14 | 全局 | 批次顺序/文件所有权串行、热点文件禁止并行修改、小 PR |
| R4-21 | B0–B7（全部） | 01/14 | 历史估算 | 前置未完成不启动、不按乐观工期跳过门禁、分批授权 |
| R4-22 | B0–B7 | 14 | TD-09/32 | 隔离服务 job 缺服务 fail、显式记录 skip、基准环境/容差、重试记录 |
| R4-23 | B0–B7 | 14 | 隐私 | 合成/公版夹具、临时目录、禁真实书稿/密钥、备份仓库外受控、清理需批准 |

**与 Stage 3 既有风险的衔接**：本表风险不是替代 Stage 3 `STABILITY_REVIEW.md` 的 R-01…R-16、`REMOVAL_PROPOSALS.md` 的 R-01…R-06 或 `SECURITY_REVIEW.md` S-01…S-16，而是把它们映射到 Stage 4 批次/回滚动作；例如 TD-04→R4-09/R4-10、TD-03→R4-01、TD-14→R4-05、TD-05→R4-15、TD-09/32→R4-22；所有 Stage 3 风险仍为 OPEN（除用户后续批准实施并验收的项）。

---

## 10. 事实 / 推断 / 未知 / 冲突（本文件）

- **事实（`VERIFIED`，静态）**：现有缺陷/结构与风险引用来自基线源码与 Stage 3 知识库/审计（例如 `runtime_usage.py:31-74` 的协调器、`glossary_extractor.py:118` 默认空列表、`pipeline/orchestrator.py:232-348` 的 `run_steps`、`storage/protocol.py:37-47` 路径属性、`local_runtime.py:210-263` 队列/无界 workflow、`storage_pg.py:115-132` session advisory lock、`exporting.py:122-131` shield、`upstream/DEFAULT_UPDATE_REPO` 等）；本阶段未运行任何测试/备份/迁移/基准/回滚演练。
- **推断（`INFERRED`）**：风险概率/影响等级、早期信号阈值、回滚时长、批次工期与收益；需 B0 基线与各批实际测试确认。
- **未知（`UNKNOWN`）**：真实用户数据规模/分布与旧项目依赖、真实 PG/Redis/Arq 锁与恢复行为、真实打包 WebView/OS/升级恢复表现、Provider 真实异常/用量/推理 token 语义、备份数据量与恢复耗时、当前上游插件发布状态与签名能力。
- **冲突/待决（`CONFLICTING` / 未决）**：D-01…D-12 与 Q-P1…Q-P10（含 PDF/BabelDOC/SDK/Web/非 EPUB 去留、D-04 Web 安全默认、D-05 空 target、D-06 DOCX、D-09 插件信任、术语共享语义、整书重写）均未定；本文件不替用户决定，不把任何推荐写成批准。所有处理以“用户批准前不做不可逆/产品变更”为准。

---

## 11. 关联文档

- [ARCHITECTURE_DECISION_RECORDS.md](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)、[REFACTORING_BATCHES.md](REFACTORING_BATCHES.md)、[TESTING_AND_BENCHMARK_STRATEGY.md](TESTING_AND_BENCHMARK_STRATEGY.md)、[TARGET_ARCHITECTURE.md](../../knowledge/architecture/TARGET_ARCHITECTURE.md)
- Stage 3 证据：[STABILITY_REVIEW.md](../../audit/STABILITY_REVIEW.md)、[SECURITY_REVIEW.md](../../audit/security/SECURITY_REVIEW.md)、[PERFORMANCE_REVIEW.md](../../audit/performance/PERFORMANCE_REVIEW.md)、[COUPLING_ANALYSIS.md](../../audit/dependency-analysis/COUPLING_ANALYSIS.md)、[TASK_SCHEDULING.md](../../knowledge/components/TASK_SCHEDULING.md)、[STATE_MACHINE.md](../../knowledge/data-model/STATE_MACHINE.md)、[TERMINOLOGY_SYSTEM.md](../../knowledge/translation/TERMINOLOGY_SYSTEM.md)、[STAGE3_EXECUTIVE_SUMMARY.md](../../reports/stage3/STAGE3_EXECUTIVE_SUMMARY.md)、[REFACTORING_TRACKER.md](../refactoring/REFACTORING_TRACKER.md)、[DECISIONS_AND_OPEN_QUESTIONS.md](../decisions/DECISIONS_AND_OPEN_QUESTIONS.md)
- Stage 4 并行文档（全部已落盘）：[MASTER_REFACTORING_PLAN.md](../refactoring/MASTER_REFACTORING_PLAN.md)、[TASK_SCHEDULING_REDESIGN.md](../refactoring/TASK_SCHEDULING_REDESIGN.md)、[PROVIDER_LAYER_REDESIGN.md](../refactoring/PROVIDER_LAYER_REDESIGN.md)、[TRANSLATION_REWRITE_FEASIBILITY.md](../refactoring/TRANSLATION_REWRITE_FEASIBILITY.md)、[TRANSLATION_CORE_RELIABILITY_AUDIT.md](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)、[REQUEST_RESPONSE_LIFECYCLE_AUDIT.md](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)、[DATABASE_BLOCKING_AND_ACCESS_AUDIT.md](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)、[GLOSSARY_TARGET_ARCHITECTURE.md](../glossary/GLOSSARY_TARGET_ARCHITECTURE.md)、[GLOSSARY_MIGRATION_PLAN.md](../glossary/GLOSSARY_MIGRATION_PLAN.md)、[FEATURE_PRUNING_MATRIX.md](../../audit/feature-pruning/FEATURE_PRUNING_MATRIX.md)、[OPTIONAL_COMPONENT_ISOLATION.md](../../audit/feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md)、[STAGE4_EXECUTIVE_SUMMARY.md](../../reports/stage4/STAGE4_EXECUTIVE_SUMMARY.md)、[IMPLEMENTATION_ROADMAP.md](../../reports/stage4/IMPLEMENTATION_ROADMAP.md)、[UNRESOLVED_QUESTIONS.md](../../reports/stage4/UNRESOLVED_QUESTIONS.md)、[VALIDATION_REPORT.md](../../reports/stage4/VALIDATION_REPORT.md)、[DOCUMENTATION_INDEX.md](../../reports/stage4/DOCUMENTATION_INDEX.md)
