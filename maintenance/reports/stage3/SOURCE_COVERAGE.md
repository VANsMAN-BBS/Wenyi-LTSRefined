# Stage 3 源码覆盖报告（SOURCE_COVERAGE）

> 状态：Stage 3 阶段报告（时点证据快照；静态调查，未运行测试/构建/外部服务）
> 基线：`main` @ `f85d2229c37d711279e8842bca492f32453d5e64`（2026-12-25）
> 方法：`git ls-files` 盘点 + 源码静态阅读 + 调用链/数据模型追踪 + 与 Stage 2 审计交叉核对；四个子系统深读组 + 主整合。**未执行**任何测试/构建/真实模型/外部服务。

## 1. 覆盖深度定义

| 标记 | 含义 |
| --- | --- |
| **A（深读）** | 入口、主要类/函数、状态/数据流、异常/恢复路径逐项读源码；核心结论附路径+符号/行号；关键不变量有测试/配置佐证 |
| **B（重点阅读）** | 主要模块/关键函数与集成点已读；边缘分支、全部子函数或平台特定实现只做结构级/抽样检查 |
| **C（盘点/索引导出）** | 仅文件清单、计数、配置/manifest/测试名称/文档索引级确认，未逐行读实现 |
| **未覆盖** | 未在本阶段阅读；记录于 `INVESTIGATION_GAPS.md` |

> 覆盖是针对“文档中的结论是否有源码依据”的审查覆盖，不等于测试覆盖率或逐行覆盖率。

## 2. 仓库盘点（静态）

| 区域 | 文件数（静态） | 行数（物理行，`Measure-Object`） | 说明 |
| --- | ---: | ---: | --- |
| `packages/core/wenyi_core`（非测试 Python） | 249 | 40,332 | 含根级模块与 11 个子包 |
| `packages/backend/wenyi_backend`（非测试 Python） | 57 | 4,831 | 路由/服务/执行/workers/端口 |
| `packages/cli/wenyi_cli`（非测试） | 20 | 1,906 | 命令与输出 |
| `apps/api/wenyi_api`（非测试 .py） | 20 | 2,597 | FastAPI/PG/Redis/Arq 适配（另有包配置/脚本等） |
| `apps/desktop/backend/wenyi_desktop`（非测试 .py） | 30 | 6,630 | 本地后端/运行时/更新/插件等 |
| `apps/desktop/backend/tests`（.py） | 42 | 9,792 | Desktop 后端测试（含 helper/配置） |
| `packages/core/rust/src` | 36 | 13,156 | 原生扩展（含内联测试） |
| `apps/desktop/src` | 29 | 14,619 | Tauri host（约 5,724 行在测试模块） |
| `packages/ui/src` | 114（TS/TSX） | 13,634 | 共享 UI；另有 CSS 506 行等 |
| `apps/web/src` | 4 | 235 | Web 入口/平台 |
| `apps/desktop/frontend/src` | 28 | 2,438 | Desktop 入口/平台 |
| Python 测试（5 个 pytest 根） | 326 | 73,618 | 静态 3,049 个 `def test_*` |
| Web/Desktop/UI 前端测试/E2E 文件 | 146 | 16,789 | Web 56 spec、Desktop 36 spec、UI 9 Node 测试文件等 |
| 其它（docs/scripts/deploy/docker/manifests/config/资源） | 剩余跟踪文件 | — | 见 `MODULE_MAP.md` |
| **全部跟踪文件** | **1,404** | — | 基线 `git ls-files`；工作区约 14.16 MB |

> 注：本表“行数”为 PowerShell `Get-Content | Measure-Object -Line` 的非空行口径；其他文档若按含空行的物理行（`splitlines`）统计会更高（如 Desktop Rust 14,619 → 15,497、UI TS/TSX 13,634 → 14,033、Core Rust 13,156 → 13,893），引用时须注明口径。行数只作规模参考，不把行数当精确指标。

## 3. 按源码区域覆盖

| 区域 | 深度 | 已调查的关键内容 | 主要知识落点 | 仍未读/限制 |
| --- | --- | --- | --- | --- |
| Core 根级（`__init__/engine/project/config/concurrency/events/errors/timing/config_rebuild/files`） | A（config/engine/project/files）；B（个别辅助） | 公开懒加载、SDK Engine/Project 区别、Config 字段/策略冻结/语言缓存、原子写/发布/来源哈希、并发原语、密钥/配置边界 | `TRANSLATION_PIPELINE.md`、`PROJECT_OVERVIEW.md`、`DATA_MODEL.md`、`DEVELOPMENT_AND_DEPLOYMENT.md` | 全部 config 字段边界/每个 Engine 方法分支未逐一验证；未运行 |
| `pipeline/`（prepare/run/translate/annotate/review/autofix/finalize + orchestrator/workflow） | A | Orchestrator 锁/入口、prepare 初始化 manifest-last、头部上下文/摘要/synopsis 缓存、translation 批次/保存/对齐/术语/标题、precision 三稿/回执、review 会话/轮次/chunk/仲裁/fixer、autofix 索引发布、导出快照、usage 协调器、事件顺序/恢复 | `TRANSLATION_PIPELINE.md`、`TRANSLATION_SEQUENCE.md`、`REVIEW_PIPELINE.md`、`QUALITY_CONTROL.md`、`DATA_FLOW.md`、`STATE_MACHINE.md`、`STABILITY_REVIEW.md` | 少数边缘分支/错误路径未逐行读；无运行追踪 |
| `steps/` + `steps/agents/` | A | ModelStep/Agent 继承、提示词渲染、Translator/Polisher/Reviewer/Reviser/EvidenceReviewer/ReviewLoop/ActionLoop/Fixer/Arbiter/Analyzer/Synopsis/GlossaryExtractor/GlossaryNote/Precision/Title/Alignment 等、JSON 校验与 fallback | `TRANSLATION_PIPELINE.md`、`REVIEW_PIPELINE.md`、`TERMINOLOGY_SYSTEM.md`、`QUALITY_CONTROL.md`、`PROVIDER_LAYER.md`（相关） | 每个 agent prompt 模板全文未逐行；所有验证分支未逐一列举 |
| `i18n/` + `i18n/data/**` | A（policy/prompts/resources/languages）；C（全部 69 数据文件） | PolicyPlan/fingerprint/semantic fingerprint/overrides、模板加载/渲染、TASK 清单、语言 profile、genre、data 文件计数/类型、硬编码 `ja/full` 风险 | `TRANSLATION_PIPELINE.md`、`TERMINOLOGY_SYSTEM.md`、`QUALITY_CONTROL.md`、`TRANSLATION_ENGINEERING_THEORY.md` | 32 个任务模板、17 个语言 JSON 等**未逐一逐行阅读**（结构/代表样例/加载机制已确认）；模板间语义词未做语言质量评估 |
| `llm/` + `providers/` | A（base/transport/configuration/registry/operations/routing/router/retrying/limits/usage/json_parser/connection/errors/providers 共享层、DeepSeek/Gemini 等要点）；B（SDK/各薄封装） | Provider 注册、operation 路由、primary/fallback 指纹、RequestLimits 估算/配额、tenacity 分类/取消、usage schema v3/流式/Reasoning 字段、错误脱敏、Fake/function、连通性；新增 provider 改动点 | `PROVIDER_LAYER.md`、`TRANSLATION_PIPELINE.md`、`QUALITY_CONTROL.md`、`PERFORMANCE_REVIEW.md` | 每个 provider 的全部 SDK 参数/流式事件字段、真实 provider API 行为（无网络/真实调用）未验证；reasoning token 共享预算标记 `UNKNOWN` |
| `formats/`（ingest/assemble/markup/pdf_bridge/edit/documents/book_export） | A/B | 全部格式分发、EPUB/HTML/DOCX/FB2/TXT/MD/PDF 路径、Unit↔Segment、模板回填、原生/fallback 边界、MinerU/BabelDOC 协议/缓存/错误、PDF spread 合成、编辑 API、导出快照/原子发布 | `TRANSLATION_PIPELINE.md`、`EXTERNAL_INTEGRATIONS.md`、`DATA_FLOW.md`、`QUALITY_CONTROL.md`、`PERFORMANCE_REVIEW.md` | pypdf parity/部分 PDF geometry/links 细节为 B；未执行格式输出对照；DOCX 保真实测未做 |
| `packages/core/rust/src` | B+（结构/关键函数/校验规则）；部分 B | 原生入口/错误/panic/admission、EPUB ingest/extract/export/edit 规则、DOCX OPC/ingest/project/export、HTML paired/ingest、PDF inspect/chunks/spread；关键风险（空 target、DOCX 媒体后处理、身份锚点、严格 parser） | `EXTERNAL_INTEGRATIONS.md`、`TRANSLATION_PIPELINE.md`、`QUALITY_CONTROL.md`、`STABILITY_REVIEW.md`、`COUPLING_ANALYSIS.md` | 13k 行未全部逐行；平台/边界 FFI、部分几何/链接/编辑导航实现只按函数/测试/审计摘录；未 fuzz/未编译 |
| `text/` + `models/` | A（契约/关键算法）；B（全部 helper） | Unit/RichText/Placeholder/Span/markers/editor/Edits/tokens/sampling/ruby/alignment/objects/target_digest；Document/Chapter/Segment/GlossaryTerm/contexts | `TRANSLATION_PIPELINE.md`、`TERMINOLOGY_SYSTEM.md`、`DATA_MODEL.md`、`QUALITY_CONTROL.md` | 个别 helper/边界用例未逐行；未运行 token 计数 |
| `glossary/` | A | schema/事务/冲突、readonly snapshot、抽取/历史对齐/notes、匹配/渲染/Anki、并发/边界 | `TERMINOLOGY_SYSTEM.md`、`DATA_MODEL.md`、`STABILITY_REVIEW.md` | Anki 导出细节/所有测试未逐行；未运行 |
| `review/`（模型/证据/存储/会话/冲突/展示） | A | 模型/issue key、BookEvidenceIndex 工具/预算/refs、ReviewRunStore 路径/锁/恢复、session 状态机、conflicts/仲裁、autofix models | `REVIEW_PIPELINE.md`、`STATE_MACHINE.md`、`DATA_MODEL.md`、`STABILITY_REVIEW.md` | `presentation.py` 的 UI 投影细节 / 若干验证分支未逐行；未运行 |
| `storage/`（File/SQLite/RunStore、locks、chapter publication、precision archive、workspace） | A（协议/主要实现/锁/日志/用量/发布）；B（SQLite 读取索引/部分 helpers） | 全三端协议映射、锁顺序/重入/回滚差异、章节发布日志、初始化 manifest last、用量 journal、快照、artifact key、workspace 恢复、SQLite schema/timestamp/quick_check | `DATA_MODEL.md`、`DATA_FLOW.md`、`STATE_MACHINE.md`、`STABILITY_REVIEW.md`、`COUPLING_ANALYSIS.md`、`PERFORMANCE_REVIEW.md` | SQLite 1,268 行/SQLite reader index/部分 workspace storage 未逐行；未运行 PG 集成 |
| `editing/` | A（模型/工作区/发布/EPUB API 主要路径） | 内容寻址 `Book`、revision 追加/恢复、三方合并 publication/approval digest、独立 EPUB 编辑/比较、history 增长 | `DATA_FLOW.md`、`STATE_MACHINE.md`、`TRANSLATION_PIPELINE.md`（编辑相关）、`PERFORMANCE_REVIEW.md` | `storage/workspace.py` 恢复内部顺序、部分 EPUB editing helper 未逐行；未运行发布恢复 |
| `packages/backend/wenyi_backend` | A（application/context/execution/workers/job/export/ports/主要 routers）；B（全部 router 分支/validator） | 应用装配、中间件/错误 envelope、路由组、admission/claim/cancel/recovery、worker 配置/签名/恢复、端口/绑定；安全/稳定性缺口；其余端点 | `BACKEND_COMPONENTS.md`、`TASK_SCHEDULING.md`、`DATA_MODEL.md`、`SECURITY_REVIEW.md`、`STABILITY_REVIEW.md` | 每个 router 的每个字段校验/错误码、全部 schema DTO 字段逐一列举未完成；未运行 |
| `apps/api/wenyi_api` | A（main/adapters/dal/storage_pg/queue/workers/db/migrations/schema/recovery/export_retention/segment_history）；B（全查询细节） | 启停/迁移/设置重建、PG 表结构、锁、导出保留、删除非原子、认证配置、worker 子进程/恢复、缓存/统计 | `BACKEND_COMPONENTS.md`、`DATA_MODEL.md`、`ER_DIAGRAM.md`、`STABILITY_REVIEW.md`、`SECURITY_REVIEW.md` | 310 行 adapters/377 行 dal 的所有 SQL/分支未逐行；未运行 PG/Redis |
| `apps/desktop/backend/wenyi_desktop` | A（desktop/main/local_backend/local_runtime/local_credentials/updates/babeldoc_plugin/plugin_packages/project_import）；B（routers/诊断/notice 细节） | 回环边界/token、catalog/项目状态、runner/恢复、凭据 keyring/reveal、history 清理/租约、更新恢复/备份 prune、插件信任/安装/回滚、导入 | `DESKTOP_COMPONENTS.md`、`BACKEND_COMPONENTS.md`、`TASK_SCHEDULING.md`、`SECURITY_REVIEW.md`、`EXTERNAL_INTEGRATIONS.md`、`STABILITY_REVIEW.md` | 部分 router/schema/诊断/测试细节未逐行；未运行 Desktop backend/PyInstaller |
| `apps/desktop/src`（Tauri Rust） | B+（main/process/updates/backup/instance/native_export/native_drop/diagnostics/notifications 结构/关键安全路径） | 进程/协议/安全边界/更新备份/原生保存/drop/诊断/通知/单实例/窗口状态摘要 | `DESKTOP_COMPONENTS.md`、`SECURITY_REVIEW.md`、`EXTERNAL_INTEGRATIONS.md`、`TASK_SCHEDULING.md` | 平台特定 FFI/unsafe 细节、全部 210 测试、全部 IPC 参数校验、安装脚本/NSIS 未逐行；未打包/未运行 |
| `apps/desktop/frontend` + `apps/web` + `packages/ui` | A（架构/入口/路由/平台契约/API client/HTTP/WS/Query 策略/关键 feature）；B（各 feature 全部子组件） | 共享 UI 分层/边界、Web/Desktop 平台服务、状态管理、路由/懒加载、WS/轮询/缓存、i18n、样式/无障碍、关键页面（创建/精读/术语/导出/Review/设置）与桌面适配 | `FRONTEND_ARCHITECTURE.md`、`DESKTOP_COMPONENTS.md`、`TESTING_AND_CI.md`、`PERFORMANCE_REVIEW.md`、`MAINTAINABILITY_REVIEW.md` | 100+ UI 文件中每个组件/hook 未逐行；未运行 typecheck/build/E2E/浏览器真实渲染 |
| `packages/cli` | B | 入口/命令注册/配置/env/进度/错误呈现结构、最长注册函数；关键命令与 Core 调用 | `MODULE_MAP.md`、`DEVELOPMENT_AND_DEPLOYMENT.md`、`PROJECT_OVERVIEW.md` | 未逐条验证全部 CLI 命令选项/输出分支；未运行 CLI |
| `packages/shared-schema` + `scripts`（contract/dev/release/style） | A（schema/生成/检查、release_version/package/update/desktop scripts 概览）；B（各发布脚本细节） | OpenAPI→TS 生成与漂移检查、Desktop hidden routes 缺口；版本/标签规则、发布/更新签名、wheel 资源检查、token 生成；开发/打包脚本 | `FRONTEND_ARCHITECTURE.md`、`TESTING_AND_CI.md`、`DEVELOPMENT_AND_DEPLOYMENT.md`、`EXTERNAL_INTEGRATIONS.md` | `update_changelog.py`、style/tokens 细节、dev desktop 等未逐行；未运行脚本 |
| 测试目录（5 Python 根 + 前端 E2E/Node tests） | B（清点 + 关键套件/断言阅读）；C（全部测试函数） | 测试函数静态计数（3,049 Python 等）、FakeClient 636 引用、marker/skip 条件、PG/Redis 跳过、关键新增测试缺口、Playwright mock 事实、CI 矩阵 | `TESTING_AND_CI.md`、`MAINTAINABILITY_REVIEW.md`、`STABILITY_REVIEW.md`、`reports/stage2/refactor...` | 全部 326+ 测试文件未逐行；未运行/未必参数化展开；不算覆盖率 |
| `.github/workflows`、`deploy/`、`docker/` | A（workflow 触发/条件/关键命令/打包/secrets 引用；compose 服务/端口/卷/默认 env/docker 结构） | Tests 矩阵/契约/Web/E2E、Desktop 打包 tiers、build CLI、PyPI 上游 guard、docs Pages guard；Compose/默认无 token/Redis 无密码/端口；Dockerfile 角色 | `TESTING_AND_CI.md`、`DEVELOPMENT_AND_DEPLOYMENT.md`、`SECURITY_REVIEW.md`、`STABILITY_REVIEW.md` | 未逐步骤读 1,400+ 行 YAML/Dockerfile 的所有 shell 行；未运行 CI/构建 |
| `docs/`（上游开发/用户/SDK 文档） | B（对照关键开发契约）；C（全部指南/SDK 页面） | 读取 `docs/development/{architecture,pipeline,web,desktop,frontend,releasing,index}.md` 摘要/契约用于交叉核对；标记与代码不一致处（如 `max_tokens_per_segment=0` 注释、docs 站点上游 guard） | `TRANSLATION_PIPELINE.md`、`QUALITY_CONTROL.md`、`DEVELOPMENT_AND_DEPLOYMENT.md`、`CONFLICTING` 标记处 | 用户指南/SDK 全部页面、中英全部章节、所有示例未逐行；运行时示例未执行 |
| `maintenance/` 既有资料 | A（文件清单/SHA-256/迁移） | Stage 1 报告 + Stage 2 七份报告迁入；哈希一致；外部原件未删 | `reports/stage3/STAGE2_MIGRATION_RECORD.md`、`README.md` | 无既有维护资料需清理（迁移前仅外部目录） |

## 4. 专题覆盖对照（用户要求）

| 专题 | 覆盖状态 | 主要交付物 | 证据/限制摘要 |
| --- | --- | --- | --- |
| A1 输入解析/内部模型 | 完整深入 | `knowledge/translation/TRANSLATION_PIPELINE.md` | 全格式入口/原生 vs Python/模型/失败处理；原生所有解析分支/真实文件未实测 |
| A2 标准化与翻译单元 | 完整深入 | 同上 + `MODULE_MAP.md` | 段落/cont/长段切分/标题/注释/Unit/RichText/映射；切分数值 0 语义冲突已列；未跑 token 行为 |
| A3 上下文构建 | 完整深入 | 同上 + `KNOWLEDGE_CONTEXT.md` | 所有上下文来源/筛选/预算/缓存/模式差异 |
| A4 Prompt 构建 | 完整深入 | 同上 + `PROVIDER_LAYER.md` | 模板资源/策略/渲染/覆盖/供应商层追加指令；全部 32 模板未逐字审阅 |
| A5 Token/调度 | 深入（部分未知） | `TRANSLATION_PIPELINE.md` + `TASK_SCHEDULING.md` | 预算/分组/并发/重试/队列/取消/恢复；Reasoning 与可见输出共享上限标注 UNKNOWN/需读 provider 语义 |
| A6 Provider 抽象 | 完整深入 | `PROVIDER_LAYER.md` | 注册/配置/路由/limits/retry/usage/错误/新增供应商步骤；未真实调用 provider |
| A7 响应解析 | 完整深入 | `TRANSLATION_PIPELINE.md`、`PROVIDER_LAYER.md` | 原始响应→流式/usage→JSON strict/loose→任务验证→截断/重试/恢复；真实模型输出分布未知 |
| A8 翻译结果保存 | 完整深入 | `TRANSLATION_PIPELINE.md` + `DATA_FLOW.md` + `DATA_MODEL.md` | 映射/文件/PG/SQLite/检查点/恢复/冲突/版本；未运行持久化测试 |
| A9 翻译时序图 | 完成 | `TRANSLATION_SEQUENCE.md` | 多场景 Mermaid 时序（标准/三稿/precision/BabelDOC/CLI/Web/Desktop 等）；静态重建非运行 trace |
| A10 翻译原理总结 | 完成 | `TRANSLATION_PRINCIPLES.md` + `TRANSLATION_ENGINEERING_THEORY.md` | 软件机制 vs Prompt 行为 vs 模型能力 vs 缺失能力分层 |
| B 审校系统与质量控制 | 完整深入 | `REVIEW_PIPELINE.md`、`QUALITY_CONTROL.md` | 会话/轮次/块扫描/证据/仲裁/fixer/autofix/测试缺口/边界；未运行/质量效果未评估 |
| C1 术语库 | 完整深入 | `TERMINOLOGY_SYSTEM.md` | schema/匹配/抽取/冲突/notes/渲染/使用；无历史版本/多义管理等明确标注缺失或限制 |
| C2 翻译记忆 | 调查明确（多为“不存在通用 TM”） | `TRANSLATION_MEMORY.md` | 区分真正 TM（未发现向量/相似检索）与上下文历史/缓存/对齐；逐项列出缓存 |
| C3 知识资源 | 完整深入 | `KNOWLEDGE_CONTEXT.md` | 风格/synopsis/digest/annotation/object/术语/决策/配置；人物表/世界观 KB 等不存在已注明 |
| D1 后端 | 完整深入 | `BACKEND_COMPONENTS.md`、`TASK_SCHEDULING.md`、`DATA_*` | API/服务/DAL/DB/队列/worker/WS/缓存/权限/日志/配置/异常；未运行 |
| D2 前端 | 完整深入 | `FRONTEND_ARCHITECTURE.md` | 页面/路由/状态/API/WS/组件/编辑器/进度/导入导出/错误/同步；未构建/E2E |
| D3 Desktop | 完整深入 | `DESKTOP_COMPONENTS.md` | 宿主/sidecar/IPC/打包更新/凭据/插件/平台差异；未打包运行 |
| D4 外部集成 | 完整深入 | `EXTERNAL_INTEGRATIONS.md`、`PROVIDER_LAYER.md` | BabelDOC/MinerU/native/pypdf/DB/Redis/updater/插件/其他；真实外部服务未调用 |
| D5 开发部署 | 完整深入 | `DEVELOPMENT_AND_DEPLOYMENT.md`、`TESTING_AND_CI.md` | 环境/依赖/构建/测试/Docker/Compose/CI/CD/发布/env/迁移/日志监控；未执行 |
| E 数据模型与数据流 | 完整深入 | `DATA_MODEL.md`、`DATA_FLOW.md`、`STATE_MACHINE.md`、`ER_DIAGRAM.md` | 实体/ER/状态机/事务/一致性/清理/内存/文件/缓存；PG 实跑与恢复验证未做 |
| F 依赖与耦合 | 完成（近似图+人工审计） | `DEPENDENCY_GRAPH.md`、`MODULE_MAP.md`、`COUPLING_ANALYSIS.md` | 模块依赖/环/重复/大类/隐式依赖/动态注册/可删可换可并/核心敏感模块；静态图非运行时调用图 |
| G 安全/性能/稳定性/可维护性 | 完成（静态） | `SECURITY_REVIEW.md`、`PERFORMANCE_REVIEW.md`、`STABILITY_REVIEW.md`、`MAINTAINABILITY_REVIEW.md` | 与 TD-01…TD-36 交叉复核；无渗透/基准/崩溃复现 |
| H 翻译理论 vs 实现 | 完成 | `TRANSLATION_ENGINEERING_THEORY.md` | 12 个指定方向，理论/实现/UNKNOWN 明确区分 |
| I 裁剪/优化/扩展 | 完成（提案） | `REMOVAL_PROPOSALS.md`、`EXTENSION_PROPOSALS.md`、`REFACTORING_TRACKER.md`、`DECISIONS...` | 每项含现状/证据/风险/成本/优先级/是否值得；未批准未实施 |
| 维护资料统一 + Stage1/2 归档 | 完成 | `README.md`、`archive/README.md`、`reports/stage1/*`、`reports/stage2/*`、`STAGE2_MIGRATION_RECORD.md` | SHA-256 8/8 一致；外部原件保留 |
| OpenCode Changes/Review 识别 | **已通过**（2026-12-25 15:07–15:08 复验） | `VALIDATION_REPORT.md` §5 | 修正 PATH 重启后（桌面 PID 2164 / 服务 PID 82432）：`/api/vcs` 返回 `provider=git, branch.current=main`；`/api/vcs/status` 列出 50 个 `maintenance/` 文件（均 `added`，0 外部条目）；`rune.open_diff` 成功 |

## 5. 与 Stage 2 技术债交叉核对

- Stage 2 的 36 项技术债（TD-01…TD-36）已全部进入 `planning/refactoring/REFACTORING_TRACKER.md` 并映射到路线图卡片/批次；知识库各文档在对应机制处引用关联 TD。
- Stage 3 源码调查**未发现需要新增独立 TD 编号的新类问题**（Stage 2 的清单已覆盖主要安全/性能/稳定性/维护性问题）；本次对其中的机制增加了源码级解释和确认，并把若干从“代码事实”细分为“已证实机制/推断影响/需实验”。
- 若后续在特定模块发现新问题，按 `README.md` 流程新增 TD/报告，不改写 Stage 2 报告。

## 6. 事实 / 推断 / 未知

- **事实**：盘点计数/文件路径/归档哈希来自本阶段只读命令与文件系统；文档内容基于源码阅读；本阶段生成的知识/审计/规划文档已在上述矩阵及 `DOCUMENTATION_INDEX.md` 登记。
- **推断**：性能/可靠性/安全影响与实际运行时语义多为静态推断，已在各文档逐条标注。
- **未知/缺口**：见 `INVESTIGATION_GAPS.md`（真实服务/模型、打包 WebView、运行基准、未逐行覆盖的模块/模板）；OpenCode 面板已完成复验并通过（`VALIDATION_REPORT.md` §5.5）。
