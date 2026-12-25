# 优化与扩展提案（EXTENSION_PROPOSALS）
> 状态：Stage 3 知识库/规划文档（静态源码调查，未运行测试/外部服务；本阶段不实施方案）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`
本文对应 Investigation I 的"优化/扩展"方向：基于源码证据评估值得做的改进，同时明确"现在不做"与"不建议新增依赖/框架"的边界。
- **已实现**：当前代码已有；
- **缺失**：源码/目录中不存在；
- **提案**：本文建议，尚未实施。
成本用 S/M/L 粗估（S≈0.5 天内、M≈1–3 天、L≈一周以上，仅排序参考，不是工期承诺）。
优先级：P1（高，近期做）/ P2（中，排期）/ P3（低，观察）。
本阶段未运行任何测试/构建/外部命令；验收均需在实施 PR 中真实执行。
相关文档：
- [外部集成](../../knowledge/components/EXTERNAL_INTEGRATIONS.md)
- [移除提案](../removal-proposals/REMOVAL_PROPOSALS.md)
- [项目总览](../../knowledge/architecture/PROJECT_OVERVIEW.md)
- [模块地图](../../knowledge/architecture/MODULE_MAP.md)
- [前端架构](../../knowledge/frontend/FRONTEND_ARCHITECTURE.md)
- [Stage 2 技术债清单](../../reports/stage2/technical-debt-inventory.md)
- [重构路线图](../../reports/stage2/refactoring-roadmap.md)
- [maintenance/README.md](../../README.md)
---

## 0. 总表

| ID | 提案 | 现状 | 优先级 | 成本 | 现在是否值得做 |
| --- | --- | --- | --- | --- | --- |
| E-01 | 翻译策略可插拔（strategy 规格与 config/operation 解耦） | 部分实现（2 个枚举模式） | P3 | S–M | 有条件；先做小重构，不新增模式 |
| E-02 | Token/推理预算统一计量与说明 | 部分实现（`BudgetConfig`/tiktoken 并存） | P2 | S–M | **值得**（先文档+计量核对） |
| E-03 | 任务恢复/队列/背压可观察与有界 | 部分实现；Desktop 无全局并发上限 | P2 | M | **值得**（先背压与状态可见性） |
| E-04 | 缓存身份集中登记与版本化 | 缺失（散落硬编码） | P2 | M | **值得（分步）** |
| E-05 | 术语系统：冲突/歧义/变更历史 | 部分实现（冲突表，无术语历史） | P2 | M | **值得**（先 schema 增量） |
| E-06 | 翻译记忆（Translation Memory） | **缺失** | P3 | M–L | **现在不做**；仅保留为可选新功能 |
| E-07 | Review/质量：黄金评测与结构化输出策略统一 | 评测缺失；JSON 修复策略不一致 | P2 | S–M | **值得**（先黄金夹具+统一策略） |
| E-08 | 对齐/完整性导出预检报告 | 部分实现（warnings/pending 已记录） | P2 | S–M | **值得** |
| E-09 | 成本核算与可观测性增强 | 部分实现（用量账本/事件/指标） | P3 | S–M | 有条件；在账本语义修复后 |
| E-10 | 测试与打包强化（native 语料、`.pyi` 契约、CI 门禁） | 部分实现 | P1–P2 | S–M | **值得（分层做）** |
| E-11 | 架构边界与跨语言契约（只做有收益的） | 部分实现 | P3 | M | 有条件；见 E-10 |
| E-12 | UI/Desktop：凭据回显最小化、查询失效、插件信任 | 部分实现 | P1–P2 | S–M | **值得**（拆分做） |

说明：本表"现状"一列只描述本阶段静态读到的代码；没有一项目前已实现为本文所提案的完整形态。
---

## 1. E-01 翻译策略灵活性（config 与 operation 解耦）
**现有实现（`VERIFIED`）**
- 策略由 `PipelineConfig.translation_mode: Literal["standard","three_draft_synthesis"]` 决定，且 `three_draft_synthesis` 要求 `polish=True`（`config.py:137-143`）。
- `PrecisionTranslator._settings = {"translation_mode": "three_draft_synthesis"}` 写死在步骤类上（`steps/precision.py:40`）。
- `BookWorkflow` 按枚举值二选一准备提示词覆盖（`pipeline/workflow.py:74-83`）；`Config._policy_tasks` 再按该枚举选择任务组（`config.py:348-378`）。
- `configured_operations` 由 `OperationSpec` 注册表 + 配置 flags 推导启用操作（`llm/operations.py:18-55,177`）。
**当前问题/理由**
- 新增一种策略（如"逐段多候选 + 编辑选择"）需要同时改 Literal、validator、`workflow.py`、`translation.py:379,435`、`_policy_tasks`、`_settings` 与文档。
- 策略名、步骤实现、依赖的操作集合没有单一登记点，容易出现"配置允许但管线不认"或"路由名对了但策略没切"。
**目标设计（提案）**
- 定义 `StrategySpec`（名称、启用所需配置约束、启用的 operation/steps、步骤类映射、是否为 precision 风格），在 `Config`/`BookWorkflow` 通过注册表解析。
- 现有两个模式作为首批规格，行为与缓存身份逐字节不变；`translation_mode` 仍限制在登记名称内。
- **不**引入外部插件框架或动态导入。
**涉及模块**：`config.py`、`pipeline/workflow.py`、`pipeline/translate/translation.py`、`steps/precision.py`、`steps/agents/prompts.py`、`llm/operations.py`、`test_config.py`、`test_precision_*`、`test_prompt_cache_prefix.py`。
**依赖条件**：先为两种现有策略固定请求/输出回归（提示词与缓存身份是契约，`AGENTS.md` 要求逐字节一致）。
**风险**：中；策略切换影响提示词/请求身份/成本，必须保持现有模式完全等价；新增策略应走独立任务与质量评估。
**成本 / 优先级 / 是否值得**：S–M / P3 / **有条件**（有第三种策略真实需求时再做；现在只值得做"把枚举改为登记表"的小重构，避免大改）。
---

## 2. E-02 Token 与推理预算的清晰计量
**现有实现（`VERIFIED`）**
- 分段/批次预算用 `tiktoken cl100k_base`：
  - `SegmentConfig.max_tokens_per_batch`（>0，默认 1800）与 `max_tokens_per_segment`（≥0，默认 1200；0 关闭长段切分，`config.py:122-131`、`segmenter.py:122-124`）。
- `BudgetConfig`（`llm/configuration.py:144-151`）：
  - `max_requests`、`max_tokens`、`deadline_seconds`；
  - `token_estimate_divisor`（默认 2.0，按字节/系数估算 token）。
- `RouteConfig.thinking`（L127-133）与 `ModelConfig.max_output_tokens`（L103-108）分属路由与模型层。
- 预算估算说明见 `config.py:59-64`；`llm/routing.py:64-116` 应用 `thinking` 覆盖并计算输出上限。
**当前问题/理由**
- 同一"预算"概念存在两套计数：tiktoken 精确估算用于分段；字节/2 的保守估算用于费用/配额预留。文档、配置项名与事件里没有统一口径，用户难以判断哪个数字决定请求形状、哪个数字仅作上限估算。
- 推理（thinking）token 是否计入 `max_tokens`/输出上限随 provider 而异，代码中未见统一说明（`UNKNOWN`）。
- `config.py:127-129` 的注释仍说 `max_tokens_per_segment=0` 会"每句一段"，与 `segmenter.py:123` 和 `test_config.py:137`（0 禁用切分）矛盾。
**目标设计（提案）**
- 新增一页文档 + 一个小型只读诊断函数/命令，展示计算链："分段预算（tiktoken）→ 单次请求最大输入估算 → 输出/推理上限（`max_output_tokens`、`thinking`）→ 预算预留估算（divisor）"及实际取值。
- 修正过期注释；事件或导出报告中附带同一口径的估算。
- 不改计数算法本身，不改默认系数。
**涉及模块**：`config.py`、`llm/configuration.py`、`llm/routing.py`、`text/tokens.py`、`llm/usage.py`（如暴露归一化字段）、配置文档。
**依赖条件**：provider 适配层的 usage 字段（含缓存/推理 token 的归一化方式）需先核对；本阶段未读各适配器细节（`UNKNOWN`）。
**风险**：低（以文档/诊断为主）；若顺手改估算系数默认值会影响预算行为，不应做。
**成本 / 优先级 / 是否值得**：S–M / P2 / **值得**（先做注释修正与口径说明，成本 S）。
---

## 3. E-03 任务恢复、队列与背压
**现有实现（`VERIFIED` 部分 + Stage 2 线索）**
- Web 用 Arq 两队列（`apps/api/wenyi_api/queue.py:8-29`）：任务参数 HMAC 签名；进程级 `_pools` 连接池不显式关闭。
- Review 有 `find_resumable` 与事件/结果文件（`pipeline/review/review_workflow.py`；细节见 Stage 2 Core 审计与 TD-26，本次未复读）。
- `UsageCoordinator.flush` 先 journal 后累计（`pipeline/run/runtime_usage.py:31-81`）；Stage 2 推断共享 client 双 coordinator 可能重复计费（TD-03）。
- Desktop 每个工作流在 `local_runtime.py` 直接 `asyncio.create_task`，无全局并发上限（Stage 2 TD-13，`INFERRED`；本阶段未复读该文件）。
**当前问题/理由**
- 缺少一个"当前有多少任务在跑、在等什么、为什么被拒/排队"的统一可观察面。
- Web 队列与 Desktop 本地 runner 的背压策略不同；`queue._pools` 在进程关闭时不清理（TD-36）。
- 恢复策略在 Review 中存在"可能回到旧失败 attempt"的边界（TD-26，`INFERRED`）。
**目标设计（提案）**
- (a) Desktop 增加保守的全局工作流并发上限与等待队列，状态（queued/running/rejected）在 job 记录/UI 可解释；
- (b) Web 暴露队列深度/准入拒绝指标（已有 Prometheus 路由可复用），应用关闭时关闭 Redis 池；
- (c) 明确并测试 Review 恢复选择规则（只复用最新或显式指定）。
- 不新增调度框架。
**涉及模块**：`apps/desktop/backend/wenyi_desktop/local_runtime.py`、`apps/api/wenyi_api/queue.py`、`packages/backend/wenyi_backend/execution/*`、`packages/core/wenyi_core/pipeline/review/review_workflow.py`、`review/run_store.py`。
**依赖条件**：先写并发/恢复回归测试（多项目并发、取消、双实例、中断续跑）；与 TD-03 的账本修复顺序协调。
**风险**：中（并发与取消语义易引入新竞态）；只做上限/可观察性比改恢复算法风险低。
**成本 / 优先级 / 是否值得**：M / P2 / **值得**（先做 Desktop 并发上限与队列指标；Review 恢复策略另立小任务）。
---

## 4. E-04 缓存身份集中化与版本化
**现有实现（`VERIFIED` 线索 + Stage 2 TD-25）**
- 缓存键分散在翻译精度草稿、Review、分析摘要、章节 digest、synopsis、历史/精确模式中，各自带 `_DIGEST_VERSION`/`_SYNOPSIS_VERSION`/`_VERSION` 等局部常量与手拼 `content_hash([...])`（Stage 2 审计位置）。
- 两处硬编码 `glossary_reading_source: "ja"`、`review_glossary_policy: "full"`（`pipeline/translate/precision.py:192-207`、`pipeline/review/review_workflow.py:71-72`）。
- 导出语言策略以整书内容哈希为 `source_identity`（`formats/assemble/policy.py:70-90`，本阶段已读）。
- 文件缓存与派生模板各有摘要：`source_sha256`、`MINERU_EPUB_DIGEST`、`target_digest`、BabelDOC 双布局。
**当前问题/理由**
- 口径与版本没有登记处；渲染条件扩展到更多语言/注音模式时，缓存身份可能落后于真实提示。
- 改哈希配方会无提示地让旧缓存失效或被误判。
- 评审/翻译缓存与格式缓存各自为政，难以回答"这份结果为何命中/未命中"。
**目标设计（提案）**
- 新增只读的 `cache_identity` 模块（不引入外部库）：集中定义命名身份（如 `GlossaryIdentity`、`ReviewIdentity`、`FormatCache`）与版本号，每个身份由配置/策略派生并输出稳定 JSON 摘要与人类可读组件列表。
- 所有既有 `content_hash` 调用改由它拼装；**先保持输出字节或显式升级版本并兼容读取旧键**。
- 在报告中打印身份组件以便审计。
**涉及模块**：`pipeline/translate/precision.py`、`pipeline/review/review_workflow.py`、`pipeline/prepare/*`、`glossary/rendering.py`、`review/evidence.py`、`formats/assemble/policy.py`、`files/source_hash.py`、`formats/ingest/pdf_babeldoc.py`。
**依赖条件**：必须先有"相同输入身份稳定、变化输入身份变化、旧缓存仍可读"的测试；不能顺手改变提示词内容。
**风险**：中–高（缓存身份是核心不变量，错误会导致复用错误草稿或全量失效）；需分 PR、逐身份迁移。
**成本 / 优先级 / 是否值得**：M / P2 / **值得（分步）**；先做常量登记与测试，再逐项迁移。
---

## 5. E-05 术语系统：冲突、歧义与历史
**现有实现（`VERIFIED`）**
- 模型字段（`models/glossary.py:38-47`）：`source, target, reading, type, gender, aliases, first_chapter, note, status="ok"`。
- SQLite `GlossaryStore`（`glossary/store.py`）：
  - `glossary` 表（约 L51-66，含 `status`、`updated_at`）；
  - `term_conflicts` 表（L69 起，记录同一 source 的候选译文冲突）；
  - `upsert_term`（L339-401）在已有条目与新候选 target 不同且无法合并别名/补空字段时记冲突并把状态置 `conflict`；
  - `resolve`（L413-419）改 target 恢复 `ok` 并 `mark_conflicts_resolved`（L495）；`resolver.py:11-17` 为 CLI 人工裁定辅助。
- Web PostgreSQL 有独立 `glossary` 与 `term_conflicts` 表（`apps/api/wenyi_api/db/schema.sql:84-115`），按 `(project_id, source)` 主键、`insertion_id` 排序；冲突表有 `resolved` 索引。
- `glossary_history` 操作（`llm/operations.py` 注册）是"把术语与书中已有译文对齐"的抽取/校验任务，不是术语字段的审计历史（`VERIFIED` 命名；其执行细节本阶段未读）。
**缺口（`VERIFIED` schema 层面）**
- 没有术语变更历史/审计表：谁在何时因何把 target/reading/status 从 A 改为 B，无法按术语查询；事件日志可能记录相关动作，但不是可查询的术语历史。
- 冲突只围绕 target 不同：未记录"候选来源（哪一章节/哪次抽取/哪个人工）"与严重度/理由字段，也没有未决冲突的歧义提示（如多音 reading、同形异义 term）。
- `first_chapter` 是单值，后续出现章节不累积；别名合并规则与冲突边界在 `store.py` 中有特判但无显式数据结构说明。
**目标设计（提案）**
- 在现有 SQLite/PG schema 上做只增迁移：
  - `glossary_term_history(term_source, changed_at, actor, op, before_json, after_json, reason, chapter)`；
  - `term_conflicts` 增 `source_kind/source_ref/detail` 可空列；
- 在挖出/人工更新/冲突裁定路径写历史；提供按术语查询与导出。
- **不**引入向量检索或外部术语服务。
**涉及模块**：`glossary/store.py`、`models/glossary.py`、`pipeline/translate/translation.py`（术语抽取写回）、`glossary/resolver.py`、`apps/api/wenyi_api/db/schema.sql` 与 `storage_pg.py`/`sqlite.py`、`editing/operations.py`（`TermEdit` 也应产生历史）、CLI/Web 术语接口。
**依赖条件**：确认 SQLite/PG 迁移框架的向后兼容约束（`schema.sql` 只增、SQLite `CREATE TABLE IF NOT EXISTS` 风格）；现有 `GlossaryTerm` 序列化与工作区 digest 兼容（新增字段要有默认值）。
**风险**：中（迁移与双后端一致性；历史写入不能破坏事务与冲突裁定语义）；先用只读测试固定现有冲突规则。
**成本 / 优先级 / 是否值得**：M / P2 / **值得**（先做 schema 增量 + 写入历史，再谈 UI）。
---

## 6. E-06 翻译记忆（Translation Memory）
**现状（`VERIFIED` 缺失）**
- 仓库中没有独立的翻译记忆模块/表/跨项目复用机制。
- 已有的是运行内/运行间的**请求级缓存**（草稿、digest、synopsis 等）与术语 `glossary_history` 对齐，不是可检索的句对记忆库。
- 导出/导入通过重新翻译或项目快照完成。
**理由与边界**
- 长篇翻译的一致性主要靠术语表、上下文与润色/审阅。
- 引入通用 TM 会增加隐私（跨项目源文存储）、检索策略、缓存失效、与现有 `target is None`/锚点不变量交互等复杂度。
- **当前没有证据表明它是必需能力**，因此仅作为可选的新功能提出。
**目标设计（提案，若未来要做）**
- 项目本地、默认关闭的精确匹配 TM：键 = 规范化（可选 NFKC）+ 源语言/目标语言 + 源文哈希。
- 命中时只作为**模型上下文或审阅参考**，不自动写入 target。
- 不跨项目共享，不新增服务；提供清除/导出命令。
- 绝不让 TM 绕过 `source_sha256` 与锚点校验。
**涉及模块（若做）**：`pipeline/translate/*`（上下文注入）、`storage/protocol.py`（新 artifact 或独立 SQLite）、设置页与文档、测试。
**依赖条件**：先有 E-04 缓存身份与 E-07 评测，才能判断质量收益；需维护者明确需求。
**风险 / 成本 / 优先级 / 是否值得**：高（隐私、错误复用、缓存身份复杂化）/ M–L / P3 / **现在不做**。
---

## 7. E-07 Review / 质量门控
**现有实现（`VERIFIED` 部分 + Stage 2 线索）**
- Review 采用整书轮次/块扫描与独立 Autofix 发布；配置在 `PipelineConfig`：`review, review_concurrency, review_output_retries, review_agent_loop, review_agent_max_evidence_rounds, review_conflict_arbitration, review_fix_loop, review_fix_max_rounds, review_clean_confirmations, review_autofix`（`config.py:186-207`）。
- JSON 解析有 strict/loose 分级：`llm/json_parser.py:24-35,59-68` 的 `repair_kind` 为 `none/boundary_only/structural`。
- Stage 2 读取到翻译/润色/分析走 loose、review/fixer 走 strict（TD-24，`INFERRED`；本阶段未逐文件复核）。
**缺口（`VERIFIED` 检索）**
- 仓库 `scripts/`、`packages/core/wenyi_core/` 中未发现 golden/eval/benchmark 语料或离线评分脚本目录（检索 `golden|eval harness|evaluation corpus|benchmark` 无命中）。
- 模型语义变更目前依靠人工对比（`AGENTS.md` 要求但无工具支撑）。
**目标设计（提案）**
- (1) 建立极小的"黄金夹具"目录（公版短文本 + 固定 FakeClient 响应序列），用于证明提示词、缓存身份、结构化输出策略、Review 合并顺序的行为不回归；不做自动翻译质量评分（避免伪精确）。
- (2) 统一结构化输出修复策略表：每个 operation 声明允许的 `repair_kind`（如 review/fixer 只允许 `none|boundary_only`，翻译至少记录是否 structural），在 `OperationSpec` 或集中表登记并测试；任何 provider 层追加的固定指令纳入请求身份或显式版本化（TD-24）。
**涉及模块**：`steps/agents/base.py`、`llm/json_parser.py`、`llm/base.py`、`steps/agents/*`、policy 身份相关文件、`packages/core/tests/fixtures`（或新夹具目录）、`scripts/` 可选校验脚本。
**依赖条件**：先确认各任务当前 loose/strict 使用点（实施任务内完成）；夹具不包含私有书籍/密钥。
**风险**：低–中（改变解析宽容度可能使某些模型响应从"被修复后成功"变为"重试/失败"，需评估重试成本与体验）。
**成本 / 优先级 / 是否值得**：S–M / P2 / **值得**（先黄金夹具与策略统一，先写测试再改行为）。
---

## 8. E-08 对齐/完整性诊断（导出预检）
**现有实现（`VERIFIED`）**
- `PlacementRecord`（`formats/markup/placements.py:21-105`）将失败项落为 `fallback`（note/link → 段末 `paragraph_end`）、`pending`（受保护对象无位置）或比例回退（DOCX 样式）。
- EPUB 原生导出把因 placement 无效而被省略的对象 id 作为警告返回（`rust/src/epub/export.rs:629`、`formats/assemble/epub_native.py:164-176` `_warn_omitted`）。
- `assemble` 在 EPUB 输出时写 `<out>.warnings.json` 并记日志（`formats/assemble/writer.py:48-51,214-217`）。
- `editing/query.position_warnings`（`editing/query.py:116-146`）对编辑导致位置丢失给出警告。
- PDF `_annotations` 对省略的受保护对象发警告（`pdf_babeldoc.py:736-742`）。
**当前问题/理由**
- 这些信息分散在日志、sidecar 与各层返回值中；用户/调用方在导出前无法知道"本书有多少段存在未对齐的注释/对象、是否将省略公式或被丢样式"。
- `documents.write` 这类 SDK 直调路径不会生成 sidecar，警告只在返回值/日志。
- PDF 省略对象仅日志（bridge 统计也只日志）。
**目标设计（提案）**
- 给 `BookExport`/`assemble` 增加统一的只读预检结果（如 `edition.preflight()`）：按格式统计 `aligned/fallback/pending/omitted` 项数与受影响段落 id，并列出将使用兼容路径（pypdf/兼容渲染器）的事实。
- CLI/Web 导出前可展示并可保存为报告；不改变既有 fallback 策略与导出字节。
**涉及模块**：`formats/assemble/export_view.py`、`formats/markup/placements.py`、`formats/markup/objects.py`、`formats/assemble/{epub_native.py,writer.py,pdf_writer.py}`、`formats/book_export.py`、CLI/Web 导出层。
**依赖条件**：统计需基于与实际导出相同的快照（`ExportSnapshotStore`），避免预检与写出不一致。
**风险**：低（附加只读接口）；注意不要把警告误报为失败或改变现有导出字节。
**成本 / 优先级 / 是否值得**：S–M / P2 / **值得**。
---

## 9. E-09 成本核算与可观测性
**现有实现（`VERIFIED` 部分）**
- `UsageCoordinator.flush` 把客户端累计用量差量写入 `usage.json` 与 `reviews/<id>/usage.json` 并记 `usage_summary` 事件（`pipeline/run/runtime_usage.py:31-81`）。
- 预算配置见 `BudgetConfig`（`llm/configuration.py:144-151`）。
- Web 有受鉴权保护的 Prometheus 风格指标路由（`packages/backend/wenyi_backend/routers/metrics.py`，Stage 2 读取）。
- 桌面诊断日志是内容白名单事件（`apps/desktop/src/diagnostics.rs`，Stage 2 读取）。
**当前问题/理由**
- 用量是"账本级"的累计，缺少按阶段/操作/章节的清晰分解与模型侧缓存/推理 token 口径说明。
- Stage 2 指出共享 client 场景可能重复累计（TD-03，`INFERRED`）。
- 预算预留估算（`token_estimate_divisor`）与实际 `max_tokens` 的关系没有暴露。
**目标设计（提案）**
- 在账本语义修正后，于 `usage_summary` 事件/报告里增加稳定分组（operation、model route、cached/reasoning 归一化字段是否可用取决于 provider 适配器）与预算消耗视图。
- 提供只读 `wenyi` 查询/诊断输出，不新增遥测上报或外部服务。
**涉及模块**：`llm/usage.py`、`pipeline/run/runtime_usage.py`、`llm/providers/*`（归一化字段）、`routers/metrics.py` 可选、CLI 报告命令。
**依赖条件**：先修复/验证 TD-03 的账本语义；确认各 provider usage 字段（`UNKNOWN`，未读适配器）。
**风险**：中（账本与计费口径敏感，必须只增字段并兼容旧 `usage.json`）。
**成本 / 优先级 / 是否值得**：S–M / P3 / **有条件**；不要在 TD-03 未确认前做花哨报表。
---

## 10. E-10 测试与打包强化
**现有实现（`VERIFIED` 线索）**
- Python 测试规模大（Stage 2 统计 core 175 文件、2152 个测试函数，未运行）。
- 原生侧只有 `alignment.rs`、`epub/html.rs`、`epub/edit/source.rs` 的少量 `#[cfg(test)]`，其余是端到端示例测试。
- `test_panic_injection.py` 仅在 `panic-injection` Cargo feature 下测试 panic→`RuntimeError`。
- 签名存根 `.pyi` 为手写（72 行）。
- Stage 2 指出无 Rustfmt/Clippy、无 JS/TS lint、Playwright 缓存键落后、Core-only 变更不跑 Desktop 打包（TD-32）。
- 跨语言备份契约（Rust 写、Python 恢复）无共享 fixture（TD-07）。
**缺口**
- 严格 tokenizer（`epub/tokenizer.rs::scan`）、`mask_entities`、OPC 关系解析、`archive::rewrite` 成员校验、PDF 对象图复制/页树边界缺 fuzz/属性/黄金语料。
- Rust↔Python JSON 字段与手写 `.pyi` 靠高层测试间接约束。
**目标设计（提案）**
- (1) 增加最小回归语料与（可选）短时 fuzz/property 测试目标，优先覆盖"拒绝非法输入"的校验器，使用固定种子/小语料，不引入大型新框架（可用 Rust 现有 `cargo test` + 简单确定性生成器；如要 cargo-fuzz 需单独论证）。
- (2) 增加 `.pyi` 与运行时模块导出函数名/参数名的静态一致性测试（Python 侧即可完成）。
- (3) 以基线 allowlist 的方式逐步纳入 `cargo fmt/clippy` 与前端 lint，修 Playwright 缓存键。
- (4) 跨语言备份 fixture 纳入 CI。
**涉及模块**：`packages/core/rust/**`、`packages/core/wenyi_core/formats/markup/_epub_native.pyi`、`packages/core/tests/`、`.github/workflows/*`、`apps/desktop/src/migration/*` 与 `wenyi_desktop/updates.py` 的测试。
**依赖条件**：CI 时长预算；Rust 1.89 工具链；不得在测试中访问真实书籍/服务。
**风险**：低（测试基础设施）；fuzz 若纳入需注意耗时与 flake。
**成本 / 优先级 / 是否值得**：S–L（按子项拆分）/ P1–P2 / **值得（分层）**：先 `.pyi` 一致性、跨语言备份 fixture、CI 缓存键，再考虑 fuzz。
---

## 11. E-11 架构边界与契约（只做有收益的）
**现有实现（`VERIFIED`）**
- `Storage` 协议仍暴露 `run_dir/source_dir/reviews_dir` 路径（Stage 2 TD-12，`INFERRED` 交付范围）。
- `ReviewRunStore` 使用文件路径。
- `text/` 与 `formats/` 边界由 `test_architecture_boundaries.py` 守卫。
- PyO3 数据面是 JSON（`Document`、导出 `Options`、DOCX header/chapter）。
**判断**
- `Storage` 路径泄漏与 `ReviewRunStore` 迁移到 `ArtifactStorage` 是真实架构改进，但属于 L4 级、影响面大（Web PG、Desktop SQLite、文件后端、Review/Autofix）。
- 现阶段**不建议**为"纯净"而重写；更小的收益点是 E-10 的 `.pyi`/JSON schema 契约测试。
**提案（条件性）**
- 仅当出现非文件后端的新需求或 `ReviewRunStore` 路径缺陷实际触发时，才启动"Review 存储端口化"。
- 先写跨后端合同测试再改。
- 当前优先级 P3，成本 M–L，**现在不做**。
---

## 12. E-12 UI / Desktop 改进
**现有实现（`VERIFIED`）**
- 凭据：`apps/desktop/backend/wenyi_desktop/routers/credentials.py:66-79` 提供 `GET /desktop/credentials/{connection}/secret` 回显手动保存的密钥（返回 `{"secret": ...}`，有 loopback 鉴权中间件与 `desktop_only` 依赖）；凭据写入走 `PUT` 且请求模型用 `SecretStr`（L82-116），注释提到避免 FastAPI 默认校验回显密钥；`mineru` 密钥有类似的 `external_credentials.py` 状态路由（L41）。
- 查询失效：`packages/ui/src/lib/projectQuery.ts:6-11` 的 `snapshotKeys` 列出 `chapters, review, segmentHistory, precisionDrafts, terms, conflicts, workflow, stats, review-runs, review-run, events, analysis, preview, chapterUpdates`；任务从 busy 转 idle 时统一失效活跃查询并 refetch（L24-48）。
- 插件：见 [外部集成](../../knowledge/components/EXTERNAL_INTEGRATIONS.md) §4.2（未签名清单、无回滚保护、无旧安装清理）。
**提案**
- **凭据回显最小化**：评估删除或收窄 `/desktop/credentials/{connection}/secret`（改为后端代理连通性测试/仅写入覆盖、不回显明文）；若保留须有显式确认、短期 scope 或最小必要字段，并确保密钥不进日志/事件（TD-27，P1–P2，M）。
- **查询失效显式化**：把 `snapshotKeys` 等常量收拢为类型化 key 工厂/单一"事件→失效键"表，核查如章节问题类查询是否缺失于集合（本阶段未在集合中看到 `chapterIssues` 之类键，但相关页面是否已用不同 key 未验证，`UNKNOWN`/TD-31）；E2E 覆盖完成/恢复/后台返回（P2，S–M）。
- **插件信任**：为插件清单增加独立签名/固定公钥，或至少固定可信版本哈希并禁用自动跟随 `latest`；增加防回滚（拒绝低于当前版本或记录最低允许版本）与旧安装/下载/会话清理策略；前端改用稳定错误码而非匹配文案（需要 `routers/babeldoc_plugin.py`/`updates.py` 不再 `include_in_schema=False` 或生成独立 Desktop 契约）（P1–P2，M–L）。
**风险**：凭据 API 变更影响桌面凭据表单（错误恢复/连通性测试需替代）；插件签名需要发布侧配合（独立仓库）与密钥管理；前端失效表改动需两端 typecheck/build/E2E。
**成本 / 优先级 / 是否值得**：S–M / P1–P2 / **值得**（先做凭据回显最小化与插件固定版本/校验强化，再谈签名基础设施）。
---

## 13. 建议的优先级与"现在不做"
1. **先做（P1–P2，小步、可用测试固定）**：
   - E-10 的 `.pyi` 一致性/跨语言备份 fixture/CI 缓存键；
   - E-12 的凭据回显最小化；
   - E-12 插件固定版本+防降级；
   - E-02 注释与预算口径说明；
   - E-08 导出预检。
2. **随后（P2，需要设计）**：
   - E-07 黄金夹具与结构化输出策略统一；
   - E-04 缓存身份登记（先常量，再迁移）；
   - E-05 术语历史/冲突 schema 增量；
   - E-03 Desktop 并发上限与队列可观察性。
3. **有条件/延后（P3）**：
   - E-01 策略登记表（等真实第三种策略）；
   - E-09 成本分组（等 TD-03 确认）；
   - E-11 存储端口化（等真实后端需求）；
   - E-12 插件清单签名（等发布侧密钥/流程）。
4. **现在不做**：E-06 翻译记忆。没有证据表明它是当前瓶颈，且会显著扩大隐私与缓存身份复杂度；若未来要做，仅作为项目本地、默认关闭、精确匹配的参考来源。
---

## 14. 事实 / 推断 / 未验证
**事实（本阶段源码直接可见）**
- 翻译策略只有两个枚举值且 `three_draft_synthesis` 依赖 `polish`；`PrecisionTranslator._settings` 写死模式名；`BookWorkflow`/`_policy_tasks` 按枚举分支；`OperationSpec` 注册表与 flags 校验存在。
- tiktoken 预算与 `BudgetConfig.token_estimate_divisor=2.0` 并存；`config.py` 中 `max_tokens_per_segment=0` 的注释与代码/测试不一致。
- `UsageCoordinator.flush` 的 journal→累计顺序；Arq 两队列与签名任务；`_pools` 无显式关闭。
- `GlossaryTerm` 字段、`glossary`/`term_conflicts` 表与冲突状态/裁定路径；无术语变更历史表。
- 无 golden/eval 目录或脚本（检索无命中）；`json_parser` 的 `repair_kind` 分级存在。
- 导出 warning 的既有来源（EPUB `_warn_omitted` + sidecar、`position_warnings`、PDF 省略对象警告）。
- `snapshotKeys` 集合内容与 `useProjectQuery` 的失效/重取逻辑；凭据回显路由与写入使用 `SecretStr`；`tauri.conf.json`/`Cargo.toml`/配置的版本与上限。
**推断（`INFERRED`，未运行/未复现）**
- 策略扩展需要改多处的成本、缓存身份漂移风险、Review 恢复选择可能回旧失败 attempt、共享 client 双 coordinator 重复计费、Desktop 多任务资源放大、插件旧目录增长、查询键可能漏失效——分别来自 Stage 2 的 TD-24/25/26/03/13/05/31 与本次静态阅读，均需实施前用测试或最小复现验证。
- 凭据回显 + 渲染进程可读 token 的组合会扩大 XSS/供应链窃取面（Stage 2 前端/桌面审计推断，本次只确认了 API 与 token 注入的存在）。
**未验证（`UNKNOWN`）**
- 各 provider 适配器对 usage（缓存/推理 token）的归一化方式；`thinking` 是否计入输出上限。
- `set_experimental_prompt_genre` 外部调用方；Review `find_resumable` 与前端各查询实际使用的 key；`BabeldocPlugin.tsx` 的字符串匹配现状。
- 任何性能/内存数据、测试运行结果、CI 真实状态（本阶段仅做文件读取与文本检索，未运行命令级验证）。
