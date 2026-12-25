# Wenyi Personal 长期维护体系设计

- 设计日期：2026-12-25（本地时间）
- 适用范围：`E:\Opencode_project\Wenyi-Personal`（个人独立版）
- 本阶段状态：**设计完成，待批准后落地**；本文件不创建 `docs/engineering/` 下文件，不修改现有业务代码/配置
- 结论等级（本项）：**PASS**（规划完整；待落地项已列出）

> 设计原则：**单一事实源、按风险配置门禁、证据先行、自动化优先但不迷信自动化、Agent 可执行但必须独立审阅、人工保留高风险决策权**。  
> 现有 `docs/development/` 已详细描述上游架构与契约；`docs/engineering/` 不复制这些内容，而是做“个人版的工程治理与索引层”：组合、链接、记录决策与债务、定义流程。

---

## 1. 维护体系总览

```text
docs/engineering/
  ARCHITECTURE.md       系统架构总览（链接权威文档，不复制细节）
  MODULE_MAP.md         目录/模块 → 职责、入口符号、测试、审阅重点
  DATA_FLOW.md          端到端数据流、状态所有权、持久化与一致性
  DESIGN_DECISIONS.md   ADR 决策日志（含个人版独立化初始决策）
  TECH_DEBT.md          技术债唯一登记表（TD-xxx）
  TEST_STRATEGY.md      测试分层、风险→验证矩阵、缺口与门禁
  ROADMAP.md            个人版路线图（M0-M4，与 TECH_DEBT/审计联动）

docs/development/       上游现有权威契约文档（architecture / pipeline / web / desktop / frontend / ...）
reports/stage2_independent_maintenance/   本次审计与规划（历史证据；不替代上面文档）
```

| 文档 | 回答的问题 | 主要读者 | 权威性 |
| --- | --- | --- | --- |
| `ARCHITECTURE.md` | 系统由哪些层/进程组成？依赖方向与边界是什么？ | 人、Agent | 个人版架构入口；细节权威在 `docs/development/*` 与边界测试 |
| `MODULE_MAP.md` | 改某个行为该找哪个目录/符号/测试？ | 人、Agent | 目录与符号归属的权威索引 |
| `DATA_FLOW.md` | 数据/状态存哪、怎么流转、何时落盘、如何恢复？ | 人、Agent | 跨平台状态/契约的索引；字段级契约以 `pipeline.md` 与代码为准 |
| `DESIGN_DECISIONS.md` | 为什么这样决定？哪些方案被否决？ | 人、Agent | 架构/治理决策的权威记录 |
| `TECH_DEBT.md` | 有哪些已知债务、优先级、状态？ | 人、Agent | 技术债唯一登记处 |
| `TEST_STRATEGY.md` | 改什么要跑什么？缺口在哪？ | 人、Agent、CI | 测试与质量门禁策略 |
| `ROADMAP.md` | 接下来做什么、为什么、何时做？ | 人（主导）、Agent（参考） | 个人版优先级与里程碑 |

---

## 2. `docs/engineering/` 各文档规划

> 每份文档均包含：**内容结构 / 数据来源（代码、测试、脚本）/ 维护方式 / 更新触发条件 / 防止漂移的校验**。  
> 后续落地时建议先建立文档骨架与初始内容（基于本次审计），再逐步接入自动检查。

### 2.1 `ARCHITECTURE.md`

| 维度 | 规划 |
| --- | --- |
| 目的 | 个人版的系统架构“总图 + 边界约束 + 权威文档索引”；让新 Agent/维护者在 10 分钟内知道“系统怎么分层、什么不能依赖什么、该读哪篇细节文档” |
| 内容结构 | 1) 产品形态与部署（CLI / Web API+Worker / Desktop Tauri+Python sidecar+SQLite）<br>2) 分层与依赖方向（CLI/Web/Desktop → backend/pipeline → engine steps/formats/llm/storage；`orchestrator.py` 薄 façade；agents 边界；formats 边界；平台端口）<br>3) 平台与状态所有权（CLI 文件/SQLite？以代码为准：CLI `FileStorage`；Web PostgreSQL+Redis/Arq+`DATA_DIR`；Desktop 目录 SQLite+per-project SQLite+本地 runner）<br>4) 外部依赖与隔离（BabelDOC HTTP 进程隔离、MinerU API、PyO3 原生扩展、Tauri/WebView、updater）<br>5) 横切关注点索引（配置、凭据、i18n/提示词策略、可观测性、日志与事件）<br>6) 个人版治理边界（唯一远端 `origin`、不自动同步上游、ADR 与债务流程入口）<br>7) 权威文档链接表与已知偏差（links to `docs/development/architecture.md`、`pipeline.md`、`web.md`、`desktop.md`、`frontend.md`） |
| 数据来源 | `docs/development/architecture.md`（390 行，已有上游权威架构）、`AGENTS.md`、`packages/core/tests/test_architecture_boundaries.py`（边界规则）、`packages/core/wenyi_core/pipeline/orchestrator.py`、`pipeline/run/runtime.py`、`wenyi_core/storage/protocol.py`、`apps/*/` 入口与 `pyproject.toml`/`Cargo.toml`/`package.json`、`deploy/` 与 `docker/` |
| 维护方式 | 人工维护正文（架构变更 PR 同步）；文末附“权威文档索引”；可选脚本生成“依赖边界/包清单”附表并与 `test_architecture_boundaries.py` 对齐；每个 PR 不要求改它，除非触发条件命中 |
| 更新触发条件 | 新增/移除包、进程、端口、存储后端或外部服务；依赖方向/边界规则改变（含 `test_architecture_boundaries.py` 中 `PIPELINE_FORMAT_IMPORTS`、`STAGE_IMPORTS`、豁免清单变化）；部署/发布形态改变；ADR 被接受且影响系统结构；每季度审计复核 |
| 防漂移校验 | 可选 `scripts/engineering/check_docs.py`：检查文中引用的路径/符号存在；PR 模板加入“架构影响：无/已更新 ARCHITECTURE.md”；审计时对照当前目录与依赖图 |

### 2.2 `MODULE_MAP.md`

| 维度 | 规划 |
| --- | --- |
| 目的 | 从“行为/符号”快速定位到“目录、入口类/函数、测试、审阅重点”，降低跨模块修改的认知成本 |
| 内容结构 | 表 A：顶层模块（`packages/core/wenyi_core` 各子包、`packages/backend/wenyi_backend`、`apps/api/wenyi_api`、`apps/desktop/backend/wenyi_desktop`、`packages/cli/wenyi_cli`、`apps/desktop/src`、`apps/desktop/frontend/src`、`apps/web/src`、`packages/ui/src`、`packages/shared-schema`、`scripts/`、`deploy/`、`docker/`）<br>每行字段：目录、职责（一句话）、关键入口符号（类/函数，带文件路径）、对外接口/被谁依赖、对应测试目录/代表测试、常见改动风险、LOC（事实列）。<br>表 B：核心调用链索引（如翻译：`Orchestrator.run → TranslationService.run → TranslationService.translate_chapter → ...`；Review：`Orchestrator.run_review → ReviewService.run_session → ReviewRoundService → ReviewChunkService`；存储：`Storage` 协议 → File/SQLite/Postgres 适配器；Web 执行：`wenyi_backend.execution.*`；Desktop 运行：`local_runtime.LocalRuntime`）<br>表 C：测试地图（测试目录/文件前缀 → 覆盖领域） |
| 数据来源 | 仓库实际文件与符号；**建议脚本** `scripts/engineering/module_map.py`（新增，不属于本次范围）用 `git ls-files` + Python AST/TypeScript/Rust 简单扫描生成“事实表”（路径、LOC、顶层类/函数、可能的测试名匹配），人工只填“职责/边界/风险/审阅重点”列；`test_architecture_boundaries.py` 的 stage/agent 约束作为注释链接 |
| 维护方式 | 事实表由脚本按需重建（并有 CI 检查漂移可选）；人工列在同 PR 更新；不要手抄大量会变的行号/LOC 到正文（用脚本输出或只写文件名+符号） |
| 更新触发条件 | 新增/重命名/移动/拆分模块或包；公开导出（`wenyi_core/__init__.py`、`packages/ui/package.json` exports）变化；测试目录/关键测试移动；模块职责变化；每季度审计刷新事实表 |

### 2.3 `DATA_FLOW.md`

| 维度 | 规划 |
| --- | --- |
| 目的 | 把“数据在哪、如何流动、何时持久化、失败/续跑如何恢复”集中呈现，服务改存储、锁、检查点、导出、缓存时的风险评估 |
| 内容结构 | 1) 端到端工作流图（创建项目 → 源文件存储/解析 → prepare（输入准备/理解：章节 digest、synopsis）→ translate（批次/术语/上下文/精准模式）→ annotate（注释/样式对齐）→ review（会话/轮次/块/证据）→ autofix（索引/发布）→ assemble/export → 产物发布）<br>2) 每条流程：输入、输出、状态写入点、检查点/缓存键、锁范围、可重入/续跑语义、相关代码入口<br>3) 三种持久化模型：CLI 文件布局（`state/<slug>/targets/<lang>/`、`manifest.json` 最后提交、`usage.json`/事件、`reviews/`、artifacts；`FileStorage`/`RunStore`）；Web（PostgreSQL 核心表：`projects`、`chapters`、`segments`、`segment_revisions`、`glossary`、`term_conflicts`、`artifacts`、`artifact_events`、`events`、`jobs`、`exports`、`configuration_backups`、`application_settings`、`strategy_templates`，见 `apps/api/wenyi_api/db/schema.sql`；`DATA_DIR` 仅存上传原文/解析缓存/导出产物；Redis/Arq 队列；advisory lock/事务）；Desktop（目录 SQLite、per-project SQLite、`data-dir` 所有权、`SqliteStorage`、本地 runner、凭据库/keyring、更新/备份）<br>4) 用量/事件账本：`UsageCoordinator.flush`（`pipeline/run/runtime_usage.py`）先 journal 后累计、`usage.json`、`reviews/<id>/usage.json`、“只合并一次”的语义、崩溃恢复路径<br>5) 配置/凭据流：`config.yaml`/全局设置/项目覆盖/revision/backups（`config_rebuild.py`、`wenyi_backend.config_rebuild`、`wenyi_desktop.config_rebuild`）；API Key 来源（CLI 环境变量 + 配置旁 `.env` 只补缺；Web 环境变量；Desktop keyring 优先/会话内存回退），**绝不写入项目状态/日志**<br>6) 外部数据流：MinerU HTTP（上传/轮询/下载结果）、BabelDOC bridge（AGPL 独立进程 HTTP）、模型 provider（OpenAI-compatible/DeepSeek/Gemini 等）<br>7) 已知一致性风险与不变量表（引用 `pipeline.md` 的 locks/checkpoint/publication 契约，不重复全文） |
| 数据来源 | `docs/development/pipeline.md`（495 行）、`architecture.md`、`web.md`、`desktop.md`；核心代码：`wenyi_core/pipeline/prepare/*`、`translate/*`、`review/*`、`autofix/*`、`finalize/*`、`pipeline/run/runtime_usage.py`、`storage/*`、`review/run_store.py`、`apps/api/wenyi_api/db/schema.sql`、`dal.py`、`storage_pg.py`、`wenyi_backend/execution/*`、`apps/desktop/backend/wenyi_desktop/local_backend.py`、`local_runtime.py`、`local_credentials.py`、`packages/core/rust/src/*`（原生格式处理）；对应测试与集成测试 |
| 维护方式 | 以 Mermaid 图 + 表格为主，正文只保留当前事实；与 `docs/development/pipeline.md` 等分工：DATA_FLOW 做跨层索引/图示，详细字段/状态机仍链接原文档；每次状态/契约变更 PR 更新对应条目 |
| 更新触发条件 | 新表/字段/迁移（`schema.sql`/`sqlite.py`/`migrations.py`）；新 artifact key/检查点/缓存键/锁/恢复路径/状态机变化；新导出/文件格式/外部服务；平台存储所有权变化；用量计费逻辑变化；每季度审计复核 |

### 2.4 `DESIGN_DECISIONS.md`

| 维度 | 规划 |
| --- | --- |
| 目的 | 轻量 ADR（Architecture Decision Record）日志：记录有长期影响的决策、备选方案与后果，避免反复争论/遗忘原因 |
| 内容结构 | 顶部“决策索引表”（ID、日期、标题、状态、影响领域、替代关系）；每条 ADR 模板：<br>`## ADR-NNNN: 标题`<br>`- 状态: Proposed / Accepted / Superseded by ADR-XXXX / Rejected`<br>`- 日期 / 决策人: ...`<br>`- 背景与约束`（含证据/审计链接）<br>`- 决策`<br>`- 备选方案与否决理由`<br>`- 后果（正面/负面/风险与缓解）`<br>`- 验证/回滚方式`<br>`- 相关文档/PR/TD` |
| 初始 ADR 建议（待批准后写入） | ADR-0001 个人版定位：独立演进、不再以同步/合并上游为目标（链接本阶段 GitHub 审计）；ADR-0002 GitHub Fork Network 解耦方案（Leave fork network）与本地 remote 解耦分开治理；ADR-0003 本地 Git：`origin` 唯一远端、移除 `upstream`、`pull.ff only` 等防误合并配置；ADR-0004 分支规范（`main` + `feature/`、`fix/`、`refactor/`、`experiment/`）与合并策略（默认 squash）；ADR-0005 版本规则（自 `v2.0.0` 起、hatch-vcs 兼容标签、annotated tag、禁止移动已发布标签）；ADR-0006 维护文档体系（`docs/engineering/` 与现有 `docs/development/` 的分工，不复制）；ADR-0007 Agent 工作区隔离与审阅治理；ADR-0008 技术债登记表与审计节奏 |
| 数据来源 | 本次 Stage 2 的 `github-independence-audit.md`、`git-workflow-design.md`、`maintenance-system-design.md`、`refactoring-roadmap.md`；后续重大设计 PR；现有 `docs/development/*` 中已成文的长期约束（引用而非重写） |
| 维护方式 | 任何影响架构/边界/公共契约/数据格式/依赖/安全/许可证/发布/Agent 治理的变更，在实现 PR 中同时提交 ADR（Proposed）；审阅通过后置 Accepted；变更时新增 ADR 并标旧 ADR 为 Superseded（不删除历史）；小 bugfix、样式、文案不需要 ADR |
| 更新触发条件 | 引入/替换重要依赖或外部服务；存储/一致性/锁/数据格式/迁移策略变化；模块边界调整或架构测试豁免变更；发布/版本/分支政策变化；Agent 权限/审阅门禁变化；许可证/合规相关变化；每季度复核状态 |

### 2.5 `TECH_DEBT.md`

| 维度 | 规划 |
| --- | --- |
| 目的 | 技术债的唯一登记处：让债务可见、可排序、可追踪、可验收；避免“知道有问题但没人记得” |
| 内容结构 | 1) 汇总（按领域/级别/状态计数；高风险开放项列表）<br>2) 登记表（建议每行一条）：`ID`（TD-001…）、标题、类别（复杂度/重复/边界泄漏/隐式状态/配置/兼容遗留/异常处理/测试缺口/性能/安全/文档/供应链）、证据（路径:符号/行号、命令、审计报告链接）、影响与风险、建议层级（L1-L4，对应 `refactoring-roadmap.md`）、优先级（P0 紧急 / P1 高 / P2 中 / P3 低）、工作量估计（S/M/L 或 人日区间）、前置条件、验收标准（可验证）、状态（Open / Triaged / In Progress / Blocked / Resolved / Accepted Risk / Won't Fix）、关联 PR/ADR/路线图项、最后复核日期<br>3) 已解决/接受风险归档表（保留摘要与链接）<br>4) 债务引入防护规则（审阅清单：新增长函数/重复/兼容分支/跳过测试需登记或说明） |
| 数据来源 | 本次 `technical-debt-inventory.md`（初始录入并按主题合并）；后续 PR 审阅、事故复盘、审计报告、静态指标脚本、测试缺口记录；`docs/engineering/audits/`（后续） |
| 维护方式 | 技术债的**唯一登记源**（GitHub Issues 当前关闭；若未来开启 Issues，则 Issues 作为讨论/任务载体，`TECH_DEBT.md` 保留索引与状态汇总，ID 保持一致）；每次合并 PR 时检查是否新增/解决债务；每月/每季度 triage 一次（个人节奏可定为每季度 + 大改前临时 triage）；更新优先级/状态/复核日期 |
| 更新触发条件 | 任何 PR 引入或偿还债务；审计/复盘产生新发现；解决、接受风险或拒绝修复；优先级因路线图/事故变化；每季度复核 |

### 2.6 `TEST_STRATEGY.md`

| 维度 | 规划 |
| --- | --- |
| 目的 | 让“改了什么 → 最少必须验证什么”有章可循，并诚实记录测试缺口与不能离线验证的风险 |
| 内容结构 | 1) 质量目标与原则（风险驱动、离线可重复、不调用真实模型/外部服务、测试数据用临时目录、不把未执行的验证算通过）<br>2) 测试分层与现有资产：Python 单测/契约/架构边界（`packages/core/tests` 等实测 3049 个测试函数、175 个 core 测试文件；`FakeClient` 636 处引用；`ruff`/`pyright`）；Rust（`cargo test`，native EPUB/DOCX/PDF、Desktop crates）；前端（`tsc`、构建、Web/Desktop E2E 56/36 个 spec 文件、shared UI 边界测试、`check:schema`/`check:tokens`）；集成（`@pytest.mark.integration` 需要隔离 PostgreSQL/Redis，目前 6 处标记、`WENYI_TEST_DATABASE_URL`/`WENYI_TEST_REDIS_URL`）；打包（sdist/wheel/CLI ZIP/Desktop sidecar/冒烟）；<br>3) **风险→验证矩阵**（按变更区域列最少命令 + 何时升级到全量）：文档/注释、纯函数/格式解析、翻译/提示词/缓存身份、术语、Review/Autofix、存储协议/适配器、SQLite/Postgres 锁与迁移、API/worker/队列、Desktop 本地后端、Tauri/Rust 原生、共享 UI/前端、依赖/版本/打包、发布；每条给出具体命令（来自 `AGENTS.md`、`justfile`、CI）<br>4) 模型语义变更的质量评估流程（prompt/glossary/context/review 语义变动：固定公版文本样例、前后对比、人工/评审标准、记录限制；离线测试不能替代质量评估）<br>5) CI 门禁与本地对应（`.github/workflows/tests.yml` 等，Python 3.10/3.12、Windows、Web/contract、E2E、integration、packaging）；独立化后需审阅 `.github/workflows/*` 与 secrets<br>6) 测试缺口登记（来自 `technical-debt-inventory.md` 的测试项，例如：真实外部 MinerU/BabelDOC 网络路径不可在离线单测完全覆盖、真实模型质量、跨平台打包需真机冒烟、部分 Postgres/Redis 集成需服务等）<br>7) flaky 处理与例外（rerun 只用于定位基础设施问题，不掩盖产品竞态；失败必须有记录；skip 必须说明缺少服务/理由） |
| 数据来源 | `pyproject.toml`（pytest/ruff 配置、markers、addopts、testpaths）、`pyrightconfig.json`、`.github/workflows/tests.yml` 等 CI、`justfile`、`AGENTS.md#验证与完成`、`CONTRIBUTING.md`、各测试目录与用例统计、`packages/core/tests/test_architecture_boundaries.py` |
| 维护方式 | 变更测试框架/命令/CI 门禁时同 PR 更新；每次审计核对测试缺口；新模块/新风险域增加矩阵行；季度复核 |
| 更新触发条件 | 新增/移除测试类型、CI job、marker、外部依赖或平台；重构改写测试边界；事故暴露验证缺口；发布流程/独立化后 CI 策略变化 |

### 2.7 `ROADMAP.md`

| 维度 | 规划 |
| --- | --- |
| 目的 | 把审计发现、技术债与重构策略收敛为个人版的可执行阶段计划（做什么、为什么、先后、何时复核） |
| 内容结构 | 1) 个人版愿景与非目标（独立演进、长期自用、安全重构、不追逐上游、不为架构而架构）<br>2) 里程碑：**M0 独立化与治理基线**（本地 remote 解耦、GitHub Leave fork network、上游默认值/skill/发布 workflow 治理、`docs/engineering` 初始文档、ADR 录入）→ **M1 安全清理（L1）** → **M2 模块级重构（L2）** → **M3 核心流程重构（L3）** → **M4 整体架构优化（L4）**<br>3) Now（当前 2-4 周）/ Next（1-2 月）/ Later（季度+）列表；每项：目标、动机（TD/审计证据）、范围/非目标、前置条件、验收/度量、风险、状态、目标时间窗<br>4) 发布节奏（何时打 `v2.0.0`、补丁/新功能节奏、tag 检查）<br>5) 复审节奏（每月轻量、每季度正式）与变更记录 |
| 数据来源 | `refactoring-roadmap.md`、`TECH_DEBT.md`、审计报告、版本发布记录、用户目标/优先级输入 |
| 维护方式 | 你（维护者）主导优先级；Agent 只能建议，不擅自改变路线图；每次发布/审计/季度评审更新；已完成项移入归档（保留链接）；只保留当前 + 未来 2-3 个季度，避免长清单 |
| 更新触发条件 | 季度评审、重大审计/事故、依赖 EOL/重大版本、发布节点、目标变化、技术债优先级变化 |

---

## 3. 文档间关系与防重复原则

- **事实归属**：某个行为的详细契约只在 `docs/development/*`（或代码/测试）有一份权威描述；`docs/engineering/*` 只做索引、图示、决策与治理。任何规则重复出现时，以权威文档为准，其余只放链接。
- **审计报告 vs 长期文档**：`reports/stage2_independent_maintenance/*` 是某时点的证据快照（含行号、计数）；`docs/engineering/*` 是持续维护的活文档，初始从审计报告提炼但不复制全部证据；日后结论变化需在活文档更新并在 ADR/TD 记录。
- **自动生成 vs 人工**：`MODULE_MAP` 的路径/LOC/符号清单、`ARCHITECTURE` 的依赖摘要可由脚本辅助生成（建议后续实现 `scripts/engineering/*`），但“职责/边界/风险/决策”必须人工维护并在 PR 中审阅。
- **语言**：`docs/engineering/` 建议以中文为主（个人维护者语言），代码符号/命令/文件名保留英文；若未来公开贡献再考虑中英双语镜像（当前不增加双语维护负担）。
- **变更同步**：PR 模板加检查项：“是否触发 `docs/engineering/*` 更新？（ARCHITECTURE / DATA_FLOW / DESIGN_DECISIONS / TECH_DEBT / TEST_STRATEGY / ROADMAP / 无）”。

---

## 4. 流程设计

### 4.1 代码审计流程

**类型与触发**

| 审计类型 | 触发 | 范围 | 产出 |
| --- | --- | --- | --- |
| 季度常规审计 | 每季度一次（或个人在每个里程碑开始前） | 全仓库（分层抽样 + 静态指标 + 高风险路径必看） | `docs/engineering/audits/YYYY-QN.md` + `TECH_DEBT.md` 更新 + `ROADMAP.md` 调整 |
| 变更前专项审计 | L3/L4 重构、存储/并发/格式/凭据/发布变更前 | 受影响模块 + 跨模块影响面 + 测试缺口 | 专项报告（可放 PR/`reports/`），更新 DATA_FLOW/ADR/TD |
| 事故复盘（Postmortem） | 数据损坏/丢失、重复计费、严重回归、凭据风险、发布事故 | 直接原因、根因、检测/缓解、行动项 | 复盘文档 + 回归测试 + TD/ROADMAP 更新（无责、聚焦系统） |
| PR 级审阅 | 每个 PR | 见 4.8 | PR 审阅记录 |

**执行步骤（以季度审计为例）**

1. **确定基线与范围**：记录 `main` SHA、工作区干净；确定是否只读（默认只读；发现问题不直接改业务代码，另立修复分支）。
2. **自动采集（只读脚本/命令）**：`git status`、`git log`、LOC/文件/函数长度（可用本次脚本）、AST 导入图与循环（近似）、TODO/legacy/compat 标记、测试统计、依赖清单/锁文件差异、OpenAPI/schema 漂移检查（`pnpm check:schema` 等，执行前确认环境）、架构边界测试（`test_architecture_boundaries.py` 等）；记录命令与原始结果位置。
3. **高风险路径深读**：按风险域清单逐项读实际代码：状态/锁/检查点/发布、用量账本、Review/Autofix 影子状态、存储适配器（file/sqlite/postgres）、外部服务桥（MinerU/BabelDOC）、凭据、Worker/Desktop 进程生命周期、原生扩展 FFI、导出前沿。证据标准：文件路径 + 符号 + 行号 + 调用关系 + 测试证据；**禁止根据目录名猜测**。
4. **交叉验证**：静态结论用测试/运行结果（若环境允许）/文档对照；冲突时以代码为准并记录文档漂移；未执行的测试明确写“未执行”。
5. **分类与定级**：发现分“事实 / 推断 / 建议”；风险用可能性×影响定级；每项债务登记 TD 并给出验收标准；需要决策的写 ADR（Proposed）。
6. **审阅与发布**：审计报告可由另一 Agent/你审阅；更新 `TECH_DEBT.md`/`ROADMAP.md`/必要的 `DATA_FLOW.md`；报告归档到 `docs/engineering/audits/`（含日期和基线 SHA）。
7. **跟踪**：审计行动项进入 ROADMAP/TD 并纳入后续 PR 审阅；下次审计检查上次行动项关闭情况。

**原则**：只读审计不改业务代码；证据可复现（记录命令/脚本版本）；不伪造测试/执行结果；不以行数作为唯一指标；行业“最佳实践”不能凌驾于本项目约束（数据一致性/许可证/兼容性）之上。

### 4.2 技术债追踪机制

| 环节 | 规则 |
| --- | --- |
| 登记 | 统一 `docs/engineering/TECH_DEBT.md`，ID `TD-NNN`；每条：标题、类别、证据（路径:符号/行号或审计链接）、影响/风险、建议层级（L1-L4）、优先级（P0-P3）、工作量（S/M/L）、前置条件、验收标准、状态、关联项、复核日期 |
| 来源 | 本阶段审计（初始导入）、PR 审阅发现、事故复盘、测试缺口、依赖/版本升级、Agent 审阅意见、用户反馈 |
| 定级 | P0：数据损坏/丢失、安全/凭据泄漏、重复计费、发布阻断级；P1：高风险/高概率缺陷、关键路径测试空白、阻塞后续重构；P2：明确但可控的复杂度/重复/测试缺口；P3：优化/整洁度/低优先清理 |
| 状态流 | `Open → Triaged → (In Progress) → Resolved / Accepted Risk / Won't Fix`；状态变化须有理由/链接；Resolved 移入归档表（保留 ID、解决方案、PR、日期） |
| 节奏 | 每个 PR：更新受影响条目；每月或每季度 triage（个人版建议**季度正式 triage + 每月 15 分钟轻量扫视**）；L3/L4 重构启动前对相关条目做专项 triage |
| 与路线图联动 | ROADMAP 的 Now/Next 项必须引用 TD/ADR 或审计编号；P0/P1 必须进入最近一个里程碑或明确 Accepted Risk；完成合并后同步关闭 |
| 度量（轻量，不考核数量） | 开放 P0/P1 数量与年龄；超期未 triage 的条目；由事故新增的条目；不鼓励“为了清零而关闭”或“为减少行数删抽象” |
| 反模式 | 不在多个文档/Issue 多处维护同一债务状态；不以 TODO 注释替代登记（当前源码无 TODO/FIXME，保持干净）；不把架构决策当技术债（应写 ADR） |

### 4.3 Git 分支规范（摘要，详见 `git-workflow-design.md`）

- 唯一长期分支 `main`（个人稳定主线）；短期分支：`feature/<slug>`、`fix/<slug>`、`refactor/<slug>`、`experiment/<slug>`（辅助 `docs/`、`chore/` 可选）。
- 分支从最新 `origin/main` 开出；一个分支一个目标；小步提交；通过 PR（或个人审阅后合并）合入 `main`；`experiment/*` 不直接合并。
- 默认 squash merge；多提交 `refactor` 可保留 merge commit；合并后删除分支（`git branch -d`，禁止未授权 `-D`）；不 force push、不改写 `main` 历史。
- 本地 `origin` 唯一远端；无 `upstream` remote；`pull.ff only`（建议）防止自动合并；不追踪/不自动同步上游。
- 独立化后建议在 GitHub 启用 `main` 保护（禁止 force push/删除，要求 PR/checks，另行授权）。

### 4.4 Commit 规范

- 采用 **Conventional Commits**：
  ```text
  <type>(<scope>)<!>: <summary>

  <body: what/why, 关键设计取舍, 影响面>

  <footer: BREAKING CHANGE: ... / Refs: TD-012 / Closes #...>
  ```
- `type`：`feat`（新功能）、`fix`（缺陷）、`refactor`（行为不变重构）、`perf`（性能）、`test`、`docs`、`chore`、`ci`、`build`、`revert`。
- `scope`（按实际改动选）：`core`、`pipeline`、`review`、`glossary`、`llm`、`storage`、`formats`、`editor`、`api`、`worker`、`backend`、`desktop`、`frontend`、`ui`、`cli`、`release`、`deps`、`docs`。
- 规范：标题 ≤ 72 字符、英文祈使/描述式（与现有提交一致，如 `fix(core): bundle the tokenizer vocabulary`）、一个提交只含一个逻辑变更；squash 后用 PR 标题为 commit；破坏性变更必须 `!` + `BREAKING CHANGE:` 说明。
- 不提交生成物/缓存/`.env`/密钥/用户数据；提交前检查 `git diff --cached` 与 `git status`；不提交本机绝对路径（除文档示例所需的通用路径外）。
- 个人项目可选 trailer 记录 Agent 协助（如 `Co-authored-by: ...` / `Agent: ...`），不强制；审阅记录留在 PR，不写进代码注释。

### 4.5 版本发布规范

| 阶段 | 要求/步骤 |
| --- | --- |
| 版本号 | `vMAJOR.MINOR.PATCH`（annotated tag）；预发布 `vX.Y.ZrcN`（PEP 440 `aN/bN/rcN`）；个人首版建议 `v2.0.0`；遵守 `release_version.py` 的格式和数值限制；不移动/删除已发布标签 |
| 发布前 | 从 `main` 且与 `origin/main` 同步；工作区干净；完整验证（`TEST_STRATEGY.md` 发布矩阵：Python 全套、Rust、前端构建/E2E（适用时）、打包、文档检查）；更新 `CHANGELOG.md`（`Unreleased → version`）；确认无未审阅变更/密钥；确认 `LICENSE`/第三方 notices 完整 |
| 打标/推送 | `git tag -a vX.Y.Z -m "Wenyi Personal vX.Y.Z"`（建议签名 `-s`）；只显式推送该标签 `git push origin vX.Y.Z`；**禁止 `--tags`/`--mirror`/force**；推送前确认标签指向 `main` 的已测提交 |
| 发布产物 | 独立化后重新评估个人发布管道：GitHub Releases（由创始人仓库发布）与桌面 updater 签名密钥（`TAURI_SIGNING_*`、`WENYI_UPDATER_PUBLIC_KEY`、`WENYI_UPDATE_REPO`）需个人化；当前 `.github/workflows/publish-pypi.yml` 只在上游仓库执行（`github.repository == 'BigDawnGhost/wenyi'` guard），个人版默认不发布 PyPI；不得复用上游 PyPI/签名凭据 |
| 发布后 | 只读验证 GitHub Release 资产与 tag 指向；在 `CHANGELOG.md` 保持已发布条目；记录已知问题；如严重缺陷，不回改已发布标签，发布新的 patch 版本（`vX.Y.Z+1`） |
| 回滚 | 代码回滚通过新提交/新 patch 版本；已发布 tag 不移动；产物撤回按 GitHub Release 规则谨慎处理并记录 |

> 现状提醒：当前 `main` 为 `v1.11.0-1-gf85d2229`，GitHub 上尚无 Release/Tag；上游发布工作流/更新源默认值仍存在，个人首次发布前须完成 `github-independence-audit.md` 第 7 节的发布/更新源治理。

### 4.6 Agent 工作区隔离机制

| 机制 | 设计 |
| --- | --- |
| 任务单元 | 每个写任务有唯一 `task-id`、目标、允许修改路径（scope）、明确非目标/禁止路径、基线 SHA、验证命令、完成定义（DoD）、负责人（人/Agent 会话） |
| 分支 + Worktree 隔离 | 一个写任务 = 一个短期分支 + 一个独立 Git worktree（建议 `git worktree add E:\Opencode_project\worktrees\<task-id> -b feature/<slug> origin/main`）；主工作区 `E:\Opencode_project\Wenyi-Personal` 保持 `main` 干净用于整合/审计；**禁止两个写 Agent 共用同一 worktree**；OpenCode 的 worktree 功能可作为实现载体（需配置其 worktree 根目录在仓库外或忽略目录） |
| 只读审计隔离 | 审计/审阅 Agent 使用只读 worktree（detached at 指定 SHA）或只读命令；不修改仓库文件；报告写到 `reports/` 或临时目录 |
| 依赖/环境 | 每个 worktree 独立 `.venv`（`uv sync --locked --all-packages --group dev`；或 `UV_PROJECT_ENVIRONMENT` 指向 worktree 专属目录）；Node `pnpm install --frozen-lockfile` 在 worktree 内；Rust 设置独立 `CARGO_TARGET_DIR` 或接受首次构建成本；不共享可写数据库/状态目录 |
| 数据隔离 | 测试只用临时目录（`--basetemp`/`tmp_path`）与 fake 客户端；不读取/修改真实用户项目、书籍、凭据；PostgreSQL/Redis 集成测试使用独立测试库/schema 与 `WENYI_TEST_DATABASE_URL`/`WENYI_TEST_REDIS_URL`；私有数据永不进入仓库/报告 |
| 并发协调 | 默认同一仓库同时只允许一个“发布/合并”操作；共享热点文件（`AGENTS.md`、`pyproject.toml`、锁文件、`packages/shared-schema`、`docs/engineering/*`）串行修改；若并行开发，先约定各自 scope 并 rebase/合并顺序由整合者控制 |
| 完成与清理 | Agent 完成任务：自检 → 运行验证命令并记录真实输出 → commit（Conventional Commits）→ push 分支 → 开 PR（或交回人工）→ 等待独立审阅；**不直接 push `main`**；合并后由整合者删除 worktree（`git worktree remove`，仅在干净时；禁止 `--force` 除非你明确同意）与分支 |
| 安全与权限 | Agent 的写权限限定在任务 worktree 与 `origin` 个人仓库分支；禁止访问上游写权限/其它仓库凭据；`gh` 操作限定 `--repo VANsMAN-BBS/Wenyi-LTSRefined`；工具审批按最小权限；不自动安装全局软件/插件（需你确认） |
| 失败/中断处理 | 保留 worktree 与分支现场（不 `reset --hard`/`clean`）；在任务记录写明状态、已执行命令、未完成项；由你或后续 Agent 恢复；实验分支不合并可直接放弃（删除需确认） |
| OpenCode/Agent 上下文 | 每个任务会话只加载必要文档（AGENTS.md 路由 + 对应 docs/development 章节 + 本文件）；任务结束输出：变更摘要、验证结果（实际命令/是否执行）、未解决风险、需人工决策项 |

### 4.7 自动化测试与回归机制

```text
提交前（Agent/本地）     →     PR 门禁（CI）          →   合并后/夜间        →   发布门禁
快速静态 + 受影响测试          全量离线单测/架构边界        定时全量 + 集成        打包/安装/冒烟/E2E
ruff / pyright / tsc          Python 3.10+3.12 / Windows     （可选）每周/夜间       wheel/sdist/CLI ZIP
受影响 pytest / cargo test    前端 typecheck/build/边界       依赖/安全扫描          Desktop sidecar + 安装/升级
                             E2E / contract / docs           性能/质量基准
```

| 层级 | 内容与要求 | 备注 |
| --- | --- | --- |
| 静态 | `ruff check` + `ruff format --check`（Python 选定目录）；`pyright`（Python 3.12 job，basic 模式）；`tsc --noEmit`（Web/Desktop/test tsconfig）；`cargo check/clippy`（若纳入） | 命令来源：`pyproject.toml`、CI `tests.yml:208-233`、`justfile`、`package.json` |
| 单元/契约（离线） | `pytest -q -n auto --dist loadgroup -m "not integration and not packaging"`；覆盖面按矩阵缩小；测试必须离线、临时数据、`FakeClient`（现有 636 处引用） | 现有实测：Python 测试函数 3049 个（core 2152/175 文件、backend 218/45、cli 109/14、api 198/30、desktop backend 372/39）；CI 使用 pytest-cov（仅信号，不作唯一目标） |
| 架构/契约守卫 | `packages/core/tests/test_architecture_boundaries.py`（边界、agent 隔离、pipeline façade 等）；`test_orchestrator_contract.py`；`test_storage_injection.py`；`pnpm check:schema`/`check:tokens`；前端边界测试 | 边界豁免只能减少不能增加（`PIPELINE_FORMAT_IMPORTS`） |
| 原生扩展 | `cargo test --locked --manifest-path packages/core/rust/Cargo.toml`；Desktop crate 相关 `cargo test`（见 CI/desktop workflow） | 需要 Rust 1.89 toolchain（`Cargo.toml: rust-version = "1.89"`） |
| 前端 E2E | Web 与 Desktop E2E（Playwright；现有 56+36 个 spec 文件）；共享 UI 改动需两端 typecheck/build/边界测试 | E2E 需 mock/隔离后端、不访问真实书籍/凭据 |
| 集成 | `-m integration` + 隔离 PostgreSQL/Redis（`WENYI_TEST_DATABASE_URL`/`WENYI_TEST_REDIS_URL`）；当前 integration 标记 6 处，缺失服务时的 skip 必须记录（skip 不算通过） | 建议在个人仓库 CI 用 service containers 或在本地容器运行 |
| 打包/发布 | `pytest -m packaging`（若适用）；sdist/wheel 资源检查（`scripts/release/check_wheel_resources.py`）、CLI 安装冒烟、Desktop sidecar 构建/隔离冒烟（发布前） | 见 `docs/development/releasing.md`、`.github/workflows/build.yml`、`desktop.yml` |
| 质量评估（模型语义） | 改动 prompt/glossary/review/context 语义时：固定公版样例 + 变化前后输出/评分/人工复核；离线单测只证明结构/缓存/请求一致性，不证明翻译质量 | AGENTS.md 明确要求说明质量取舍和未执行限制 |
| 回归规则 | 缺陷修复先加最小失败回归测试；重构保持行为（现有测试 + 必要时新增黄金/契约测试）；竞态/恢复类修复必须在可中断/可重试的测试中验证；不删测试来换绿灯 | 禁止用 rerun 掩盖真实 flake；`pytest-rerunfailures` 仅用于基础设施重试（CI 集成步骤 `--reruns 1`） |
| 测试缺口管理 | 所有无法自动化/成本过高的风险登记为 TD（例如真实 MinerU/BabelDOC 服务、真实模型输出质量、跨平台安装器、Windows 打包）；每季度审计复核 | 测试策略不声称“覆盖率=质量”；优先补关键路径与高风险边界 |

### 4.8 独立代码审阅流程

```text
实现者（人或 Agent） → 自检 + 自动化验证 → PR（描述模板） → 自动门禁 → 独立审阅者（另一 Agent/人）
        → 问题修复/复审 → 你的批准（按风险）→ 合并 → 合并后验证/文档/债务同步
```

| 角色 | 职责与限制 |
| --- | --- |
| 实现者 | 完成变更、测试、文档；提供真实执行过的验证结果（未执行要注明）；不得批准自己的 PR；不得跳过门禁 |
| 自动化门禁 | 静态检查、受影响测试、架构/契约检查、前端构建/E2E（按矩阵）；必须通过且对应最新基线；失败日志可审阅 |
| 独立审阅者 | 必须是与实现者**不同的会话/上下文**（独立 Agent 或你）；只读审查 `git diff origin/main...HEAD` 全量改动 + 相关上下文文件 + 测试输出；按严重度输出问题（Blocker/Major/Minor/Nit），每条给文件:行号+理由+建议；不得自行改业务代码（除非另授权的修复任务）；最终结论：Approve / Request changes |
| 维护者（你） | 最终决策者；高风险变更（见下）必须你人工确认；审批记录在 PR |
| 合并者 | 合并前确认审阅结论、最新 `origin/main` 上重新验证、无未解决 Blocker/Major；按分支策略 squash/merge；合并后清理分支/worktree |

**审阅重点清单（按改动类型）**

- 通用：行为是否符合任务目标/非目标；是否隐藏兼容分支/重复逻辑/过大函数；异常处理是否一致（区分用户错误/外部错误/内部不变量）；是否新增隐式全局状态/ContextVar/线程；是否修改 `.gitignore`/凭据/发布配置；Commit 信息与变更一致。
- 数据/状态：写入是否原子/可恢复；锁顺序/作用域；检查点/缓存身份是否覆盖新字段；旧状态升级/回滚；事务边界；跨进程/多 worker 一致性；数据库迁移是否只增不破坏。
- 并发/执行：线程/进程/取消/超时/重试；是否重复计费或重复发布；取消后是否留下半成品；信号与清理。
- 安全/凭据：日志/异常/事件/导出是否泄露 API Key、路径、书籍内容；外部 URL/文件路径/归档解析（zip 安全、路径穿越）；桌面 IPC/loopback 鉴权/CSP/权限；依赖供应链（锁定版本、来源）。
- 前端/桌面：共享 UI 是否反向导入 app；Web/Desktop 两端验证；可访问性/键盘焦点/本地化（中英一致）；CSP/权限/进程边界。
- 格式/原生：锚点/偏移/稳定身份是否保持；Rust/Python 边界错误处理；内存/大文件/取消；PDF/MinerU/BabelDOC 失败路径；格式回归样例。
- 测试：是否先有失败回归（缺陷修复）；新增/修改测试是否真实断言行为；是否只 mock 掉关键逻辑（过宽 mock）；是否运行了受影响平台/集成测试；缺口是否登记。
- 文档/债务：是否触发 ADR/DATA_FLOW/TECH_DEBT/TEST_STRATEGY 更新；API/配置/格式变更是否同步文档/类型。

**风险分级与批准权限（建议，待你确认）**

| 级别 | 示例 | 需要的批准 |
| --- | --- | --- |
| R0 低风险 | 纯文档/注释/测试补充（不改行为）、格式化 | 自动门禁 + 独立审阅 Approve；维护者可在试行期后授权自动合并 |
| R1 常规 | 局部 bug 修复/小功能（带回归测试）、内部重构 | 自动门禁 + 独立审阅 Approve + 维护者（你）最终批准（可批量/异步） |
| R2 高 | 存储/迁移/锁/检查点/发布/凭据/外部服务/依赖大版本/原生 FFI/CI 权限/许可证 | 自动门禁 + 独立审阅 + **维护者逐项人工批准**；必要时先有 ADR/专项审计；发布类另需发布检查表 |
| R3 紧急 | 数据损坏/安全事件修复 | 可先最小修复并记录，事后补审阅/复盘；仍不得跳过测试与记录 |

**PR 描述模板（建议）**

```markdown
## 目标 / 关联
- 目标：...（关联 TD-xxx / ADR-xxxx / 路线图项）
- 非目标：...

## 变更
- [模块] 摘要（文件/符号）

## 验证（实际执行结果）
- 命令：... → 通过/失败（摘要/日志链接）
- 未执行及原因：...

## 风险与回滚
- 风险等级：R0/R1/R2
- 回滚方式：...

## 审阅
- 独立审阅者：...（Approve / Request changes）
- 人工批准：...
- 文档同步：ARCHITECTURE / DATA_FLOW / ADR / TD / TEST_STRATEGY / 无
```

**独立审阅 Agent 行为约束**

- 不读取/沿用实现者会话的自我结论；审阅前重新读取 PR 全量 diff 与相关基线文件。
- 不因“测试通过”自动 Approve：必须检查测试是否覆盖新行为、是否存在仅过拟合断言的测试；必须实际查看关键代码路径。
- 不在审阅中直接改业务代码；发现小问题可给出 patch 建议，但由实现者分支提交新 commit 或另立任务。
- 证据要求：每条问题带 `path:line` 或命令输出；对无法确认的推断标注“推断/待验证”。
- 独立审阅通过后，PR 里记录审阅结论；高风险由你最终确认。

---

## 5. 落地计划（待你批准；本阶段不创建/不修改）

| 步骤 | 交付物 | 触发/前置 | 备注 |
| --- | --- | --- | --- |
| S1 | 建立 `docs/engineering/` 7 份初始文档（基于本次 7 份报告提炼） | 本次报告获批后 | 不改业务代码；先作为独立文档 PR（`docs/` 分支）以便审阅 |
| S2 | 建立 PR 模板、审阅记录约定、TD/ADR 初始条目 | S1 之后 | 同步更新 `AGENTS.md`/`CONTRIBUTING.md` 的个人版流程（需单独授权，因上游规则冲突需仔细改写） |
| S3 | 可选脚本 `scripts/engineering/*`（生成 MODULE_MAP 事实表、文档路径/schema 漂移检查） | S1 稳定后 | 不引入不必要重依赖；尽量只用 Python 标准库/已有工具 |
| S4 | Git 本地解耦（G0-G4，见 `git-workflow-design.md`）与 GitHub 独立化（GH-1..GH-4） | 你逐项授权 | 顺序可先本地后 GitHub 或并行；均不在此阶段执行 |
| S5 | 个人版 CI/发布治理（workflows 审阅、`WENYI_UPDATE_REPO`、land skill、包 URL、README、docs base） | 独立化后、发布 v2.0.0 前 | 涉及代码/CI/文档的修改，需另立任务与测试；不得复用上游发布凭据 |
| S6 | 启用 GitHub Issues/main 保护（可选） | 独立化后，你确认 | 当前 Issues 关闭；建议至少保护 main |

---

## 6. 度量与复审节奏

| 节奏 | 动作 | 输出 |
| --- | --- | --- |
| 每个 PR | 审阅清单 + 自动化门禁 + TD/ADR 同步检查 | PR 记录 |
| 每月（15 分钟） | 扫视 `TECH_DEBT.md` 新增/到期项；检查 `main` 健康/未处理失败 | 轻量更新 |
| 每季度 | 正式审计（4.1）+ TD triage + ROADMAP 复盘 + 文档漂移检查 | 审计报告/更新后的 engineering docs |
| 每次发布 | 发布检查表 + 只读验证 + 发布后 24-48h 观察 | Release 记录/CHANGELOG |
| 每次事故 | 复盘 + 回归测试 + TD/ADR 更新 | Postmortem |

轻量指标（仅作趋势参考，避免形式主义）：开放 P0/P1 债务数量与年龄；独立审阅问题按阶段发现数；CI 主分支失败率/时长；回滚/事故数；文档更新是否随变更同步。

---

## 7. 事实 / 推断 / 建议

**事实（现有项目资产，已核实）**

- 现有开发文档：`docs/development/` 下 10 篇（含 `architecture.md` 390 行、`pipeline.md` 495 行、`desktop.md` 415+ 行、`web.md` 182 行等，计数以 `Get-Content` 实测为准）。
- CI：`.github/workflows/tests.yml` 420 行，包含 contract、python 3.10/3.12（Linux）、Windows Python、Web（typecheck/build/边界/schema/tokens）、E2E 等 job；`build.yml` 195 行、`desktop.yml` 451 行、`docs.yml` 73 行、`publish-pypi.yml` 279 行。
- 测试实测：Python 测试函数 3049 个、core 测试 175 文件/2152 个；Web E2E `*.spec.ts` 56 个、Desktop E2E 36 个、UI 测试 9 个文件；`FakeClient` 引用 636 处；`pytest.mark.integration` 在 4 个文件（backend/api/core 测试）共 6 处；`skipif`/`skip` 17 处。
- 构建配置：`pyrightconfig.json` 为 `basic` 模式，Python version 3.10（类型检查在 CI Python 3.12 job）；Ruff `select E,F,W,I`；pytest `testpaths` 覆盖 5 个 Python 测试根；`addopts` 使用 `--basetemp=.pytest-tmp --dist loadgroup`。
- 版本/发布：`hatch-vcs` + `scripts/release/release_version.py`（已读）；`.github/workflows/publish-pypi.yml` 的 `publish-core` job 带 `github.repository == 'BigDawnGhost/wenyi'` guard。
- 本次未运行任何项目测试/构建（审计只读；本轮未验证 `uv`/`pnpm`/`cargo` 环境），上述测试统计为静态文件统计，不代表测试通过。

**推断**

- 现有测试/文档基础很强，个人维护体系应“继承并治理”而不是另起炉灶；`docs/engineering` 作为索引/决策/债务层可避免与 `docs/development` 重复。
- 上游 CONTRIBUTING/AGENTS 的部分规则（`feat/*`、PR 到上游、`/land` 发布到上游）与个人独立版不一致；落地 S2 时必须显式改写个人规则（ADR 记录），不能原样沿用。

**建议**

- 先批准 S1/S4（文档与本地解耦）→ 再执行 GitHub 独立化（GH-3 不可逆，需再次确认）→ 再推进 M1 安全清理与 CI 发布治理；详见 `refactoring-roadmap.md`。
- 维护体系保持“轻量、可执行”：不要一次引入 7 份空文档之外的复杂工具；先把 `TECH_DEBT.md`、`DESIGN_DECISIONS.md`、`ROADMAP.md` 真正用起来，再考虑脚本化自动检查。
