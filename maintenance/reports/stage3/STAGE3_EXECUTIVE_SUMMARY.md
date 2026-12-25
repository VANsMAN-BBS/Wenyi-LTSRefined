# Stage 3 执行摘要（STAGE3_EXECUTIVE_SUMMARY）

- 项目：Wenyi Personal（`E:\Opencode_project\Wenyi-Personal`；Fork `VANsMAN-BBS/Wenyi-LTSRefined`；上游 `BigDawnGhost/wenyi`）
- 基线：`main` @ `f85d2229c37d711279e8842bca492f32453d5e64`（2026-12-25）
- 证据标记：`VERIFIED`（源码/实测直接确认） / `INFERRED`（静态推断，未运行） / `UNKNOWN`（尚未确认） / `CONFLICTING`（冲突）
- 阶段性质：源码技术考古 / 翻译机制研究 / 维护知识库建设 / 资料归档；**未修改业务代码、Prompt、算法、DB、依赖、API、测试或 Git 历史**
- **Stage 3 最终状态：`PASS`**
  - 核心源码调查与知识库已交付（统一位于 `maintenance/`），维护资料已收束并完成 Stage 1/2 归档哈希校验；
  - 仍存在静态调查/未运行验证的边界（见 `INVESTIGATION_GAPS.md` 与 `research/OPEN_QUESTIONS_AND_EXPERIMENTS.md`，属于本阶段不运行代码/外部服务的设计边界，不是未完成交付）；
  - **OpenCode Changes/Review 面板已复验通过**：修正进程 PATH 并重启后 `/api/vcs` 返回 `provider=git`、`branch.current=main`，`/api/vcs/status` 列出 50 个 `maintenance/` 文档且 `rune.open_diff` 成功打开（见 `VALIDATION_REPORT.md` §5）；
  - 未执行任何未授权 Git/GitHub/业务代码操作。

---

## 1. 本阶段交付了什么

### 1.1 单一维护资料根目录（`maintenance/`）

- `maintenance/README.md`：目录用途、命名、证据规范、生命周期、归档规则。
- 全部维护资料均在仓库内 `maintenance/`；未在根目录/源码/前端目录散落报告。
- **既有报告归档**（逐字节复制，SHA-256 前后一致，外部原件保留未删）：
  - Stage 2 七份报告 → `maintenance/reports/stage2/`
  - Stage 1 初始化报告（一并归档）→ `maintenance/reports/stage1/`
  - 哈希/路径/校验记录：`maintenance/reports/stage3/STAGE2_MIGRATION_RECORD.md`

### 1.2 知识库（`maintenance/knowledge/`）

| 领域 | 文档 |
| --- | --- |
| 翻译核心 | `translation/TRANSLATION_PIPELINE.md`、`TRANSLATION_PRINCIPLES.md`、`TRANSLATION_SEQUENCE.md`、`TRANSLATION_ENGINEERING_THEORY.md`、`REVIEW_PIPELINE.md`、`QUALITY_CONTROL.md`、`TERMINOLOGY_SYSTEM.md`、`TRANSLATION_MEMORY.md`、`KNOWLEDGE_CONTEXT.md` |
| 架构 | `architecture/PROJECT_OVERVIEW.md`、`MODULE_MAP.md`、`DEPENDENCY_GRAPH.md` |
| 组件 | `components/BACKEND_COMPONENTS.md`、`DESKTOP_COMPONENTS.md`、`TASK_SCHEDULING.md`、`EXTERNAL_INTEGRATIONS.md` |
| 数据模型 | `data-model/DATA_MODEL.md`、`DATA_FLOW.md`、`STATE_MACHINE.md`、`ER_DIAGRAM.md` |
| 前端/Provider/工程 | `frontend/FRONTEND_ARCHITECTURE.md`、`providers/PROVIDER_LAYER.md`、`engineering/DEVELOPMENT_AND_DEPLOYMENT.md`、`TESTING_AND_CI.md` |

### 1.3 审计、规划与研究

- 审计：`audit/dependency-analysis/COUPLING_ANALYSIS.md`、`audit/security/SECURITY_REVIEW.md`、`audit/performance/PERFORMANCE_REVIEW.md`、`audit/STABILITY_REVIEW.md`、`audit/MAINTAINABILITY_REVIEW.md`
- 规划：`planning/refactoring/REFACTORING_TRACKER.md`、`planning/feature-proposals/EXTENSION_PROPOSALS.md`、`planning/removal-proposals/REMOVAL_PROPOSALS.md`、`planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md`
- 研究：`research/OPEN_QUESTIONS_AND_EXPERIMENTS.md`（Q-01…Q-18，均为待验证/未执行）
- 阶段报告：本文件、`SOURCE_COVERAGE.md`、`INVESTIGATION_GAPS.md`、`DOCUMENTATION_INDEX.md`、`VALIDATION_REPORT.md`、`STAGE2_MIGRATION_RECORD.md`
- 归档区说明：`archive/README.md`

> 知识库文档均带统一头部（状态/基线/证据标记）与 `VERIFIED / INFERRED / UNKNOWN / CONFLICTING` 标注；关键结论附源码路径/符号/近似行号；不复制大段源码，不输出任何真实密钥。

---

## 2. 核心技术发现（便于快速建立心智模型）

### 2.1 翻译完整链路（源码事实）

```text
文件（EPUB/DOCX/TXT/MD/HTML/FB2/PDF-MinerU|BabelDOC）
  → formats/ingest/segmenter.load_document + 原生 Rust/_epub_native 或 Python parser
  → Document{Chapter{Segment{source,target,kind,anchor,meta}}}（统一书模型；格式特定 meta 保留）
  → PreparationService.prepare：stage_document、语言/策略冻结、chapter digests/synopsis/style、manifest 最后提交
  → TranslationService.run：固定输入快照 → 章节串行 → token 预算分组批
       ├─ BatchPlan（terms/context/style/synopsis/digest/annotation/lookahead）
       ├─ Translator.draft →（可选）Polisher.refine → 保存章节（target/before_polish/events）
       ├─ 每批后对齐注释/DOCX 样式、提取/更新术语（含 vocab-notes 可选）
       ├─ precision/三稿模式：3 草稿→验证/记录→综合→published 标记（独立恢复）
       └─ 章完成后标题/目录翻译 →（所有章完成）Review（若启用）→ Export 快照/writers
```

- 详细入口/函数/数据结构/异常/存储证据见 `knowledge/translation/TRANSLATION_PIPELINE.md`；图形化时序见 `TRANSLATION_SEQUENCE.md`；机制/原理与理论对照见 `TRANSLATION_PRINCIPLES.md`、`TRANSLATION_ENGINEERING_THEORY.md`。
- **核心机制**：批 token 预算（`max_tokens_per_batch`/`max_tokens_per_segment` 0=禁用拆段，注意配置注释与实现相矛盾）；`target is None` 才待译、`""` 也视为已完成；所有缓存身份（analysis/digest/synopsis/precision/review/glossary history）由内容/策略/路由指纹手拼；检查点文件（manifest 最后提交、章节发布日志、usage journal、autofix index）；导出先做一致快照再按格式写入/原子发布。

### 2.2 审校与质量控制（源码事实）

- **Review 是影子状态**：`ReviewService` 在 `ReviewRunStore` 中保存会话/轮次/块/agent/fixer/冲突/结果；`review_chunks` 并发扫描并按位置合并，支持 adaptive 二分/重试、证据工具循环（refs 仅可来自工具返回）与确定性案卷。多轮修复通过 shadow overlay、哈希校验、no-progress/cycle 检测推进。
- **Autofix 才可能写正式译文**：`AutofixPublisher` 先落 `autofix/index.json`（含 before/target hash/status），再逐章校验当前值与 before 一致才写 target；支持恢复，不改 manifest/术语库。
- **QA 边界**：软件强制手段（对齐长度/源文匹配/哈希/结构校验/JSON 严格度）与 Prompt 请求行为、模型能力三者已在知识库中明确区分；没有自动化翻译质量分数模型；`review_results.py` 等测试缺口/JSON strict-vs-loose 不一致/Review 恢复选择与实例级锁等风险已登记（TD-22/24/26 等）。
- 详见 `REVIEW_PIPELINE.md`、`QUALITY_CONTROL.md`。

### 2.3 术语、翻译记忆与知识资源

- **术语库**：SQLite `glossary`/`term_conflicts`；`upsert_term` 冲突保留旧译；`GlossaryStore` 匹配规则（NFKC/别名/前缀/源语言类型限制/ruby 处理）；批次后及章末抽取、历史对齐缓存、可选 `GlossaryNotes` fact 通道；全量术语注入所有提示词（插入序，前缀缓存友好），只有 `glossary_note_workers>0` 才注入 notes。**缺陷**：抽取 provider 失败被 `_ask_json(default=[])` 静默为 `[]` 且仍记完成检查点（TD-02）。
- **翻译记忆**：**未发现通用 TM/向量/相似度检索/跨书复用**（源码检索确认搜索范围）；实际存在的是书内已译段落复用（续跑/批跳过）、术语历史对齐、滚动前文、内容哈希缓存、精确/草稿缓存、workspace 修订等。详见 `TRANSLATION_MEMORY.md`（明确区分缓存与 TM）。
- **知识资源**：风格 guide、synopsis、章节 digests、标题/TOC、注释/对象上下文、glossary notes、Review 决策/证据、Prompt/policy 覆盖等；不存在显式人物表/世界观数据库/向量知识库（`KNOWLEDGE_CONTEXT.md`）。
- 详见 `TERMINOLOGY_SYSTEM.md`、`TRANSLATION_MEMORY.md`、`KNOWLEDGE_CONTEXT.md`。

### 2.4 Provider 与 Token/Prompt 事实

- 3 层：`LLMClient`/`ProviderAdapter` + `RoutedLLMClient`；操作路由注册；Provider-specific 模块（OpenAI-compatible/DeepSeek/Gemini 等）与通用层分离；路由指纹包含物理模型/连接/options/输出上限；fallback 只在可重试时；重试分类/限流/额度/预算在 `retrying.py`/`limits.py`；usage schema v3 记录输入/缓存/输出/Reasoning 等字段。
- Token 预算：`RequestLimits` 估算 = 输入字节/`token_estimate_divisor` + 256 + `max_output_tokens`；批次大小由 `tiktoken cl100k_base` 计源文 token 分组；模型上下文窗口没有显式字段建模；reasoning token 是否与可见输出共享上限因 provider/模型而异，本阶段无真实调用，标记 `UNKNOWN`（详见 `PROVIDER_LAYER.md`、`TRANSLATION_PIPELINE.md`、`OPEN_QUESTIONS_AND_EXPERIMENTS.md` Q-15/Q-16）。
- 模型可见 Prompt：模板资源 `i18n/data/tasks/*.txt` + `PolicyPlan` 固定/动态规则 + Agent 拼装；`_openai_compatible.base_request_kwargs` 在 JSON 模式追加 `"Output must be valid json."` 属通用层、未直接进入 `PolicyPlan` 指纹；`parse_json_loose` vs `parse_json_result` 严格度不一致（TD-24/25）。

### 2.5 组件、数据模型、外部集成

- 三种持久化：File/SQLite/PostgreSQL 共享 `Storage` 协议（约 50 方法，路径属性/ReviewRunStore 仍泄漏）；Web 使用 PG + Redis/Arq（workflow max_jobs=1/导出 2、子进程隔离、30s 恢复、锁与签名）；Desktop 使用 SQLite catalog + per-project state + LocalRuntime（无工作流全局并发上限、更新先备份后安装、PyInstaller sidecar）；详见 `data-model/*`、`components/*`、`DESKTOP_COMPONENTS.md`、`TASK_SCHEDULING.md`。
- 外部集成：原生 Rust `_epub_native` 是安装必需（多格式无 Python fallback；HTML/PDF 有兼容路径）；MinerU Precision API v4（200 页分块、预签名 PUT、Content List V2、缓存派生 EPUB）；BabelDOC 仅 HTTP 桥（会话/能力头/重试；缓存双布局 TD-16）；插件分发来自上游仓库且清单未签名（TD-05）。详见 `EXTERNAL_INTEGRATIONS.md`。
- 前端：唯一共享 UI，React Query + inline query keys + WS 首帧鉴权/invalidations + 19 处轮询；Web/Desktop 平台能力契约（8 个可选能力组）；`chapterIssues` 未纳入失效映射（TD-31）；没有运行时 schema 校验；无真实打包 WebView E2E；详见 `FRONTEND_ARCHITECTURE.md`、`TESTING_AND_CI.md`。

---

## 3. 与 Stage 2 技术债的交叉核对

- 36 项 TD（TD-01…TD-36）全部在 `planning/refactoring/REFACTORING_TRACKER.md` 映射至路线图卡片/批次（B0–B8）；**本阶段所有项仍为 `OPEN / NOT_STARTED`**，未改任何代码或配置。
- 本次源码复核确认/细化了关键风险（详见 `audit/SECURITY_REVIEW.md`、`STABILITY_REVIEW.md`、`PERFORMANCE_REVIEW.md`、`MAINTAINABILITY_REVIEW.md`、`COUPLING_ANALYSIS.md`）：
  - 安全：Web 无 token 默认暴露+空密钥签名（TD-01）、插件未签名清单（TD-05）、Desktop reveal 凭据面（TD-27）、错误文本落盘（TD-28）、Desktop hidden 控制面契约缺口（TD-29）；未发现新 SQL 注入/路径穿越类确定漏洞，但未做渗透/动态验证。
  - 数据/稳定：术语抽取失败 checkpoint（TD-02）、用量账本共享 client/崩溃窗口推断（TD-03）、Web 删除无墓碑（TD-04）、Rust↔Python 更新备份无跨语言测试（TD-07）、`run_steps` 锁间隙（TD-10）、PG 会话锁跨实例重入潜在（TD-11）、Desktop 无限并发（TD-13）、导出取消非抢占/残留目录（TD-14）、SQLite quick_check/时区排序（TD-15）、BabelDOC 缓存双布局（TD-16）、空 target 语义（TD-17）、原生全局互斥/内存（TD-18）、历史增长（TD-19）。
  - 维护/测试：无 JS lint/Rustfmt/Clippy、无真实打包 WebView CI、Core-only PR 跳过 packaging（TD-32）、Playwright 缓存键过旧、macOS 最低版本与 Web 基线冲突（TD-33）、死旧 EPUB 模块约 613 行（TD-21）等。
- 未发现需要新增独立 TD 类别的遗漏；Stage 2 报告作为时点证据保持原文（已哈希归档）。

---

## 4. 验证与限制（必须与结论一起阅读）

### 4.1 已执行的只读验证

- 源码/配置/测试/脚本静态阅读与度量（`git ls-files` 1,404 文件；Python 3,049 个静态 `def test_*`、326 测试文件；Rust ~14.6k + 13.2k 行等）；文档链接/证据标记/代码围栏/密钥模式/归档哈希/工作区状态等机器检查（细节与结果见 `VALIDATION_REPORT.md`）。
- Stage 1/2 报告归档：8/8 文件 SHA-256 源=目标一致，外部原件保留。
- 同一版本 OpenCode 隔离实例（临时 XDG 目录/端口 29003，Git 在 PATH）：warmup 后 `/api/vcs` 返回 `provider=git, branch.current=main, default=main`，`/api/vcs/base` 返回 `{name:main, ref:refs/remotes/origin/main, source:default}`，`/api/vcs/branch` 返回分支列表；对未跟踪的 `maintenance/` 文档，`/api/vcs/status` 会将它们列为 `added`（测试时 33 条）。**该实例仅用于只读验证，已停止并清理；不代表当前桌面面板已完成验证。**

### 4.2 尚未验证 / 已知缺口

- **未运行任何测试、构建、lint、类型检查、打包、真实服务或真实模型调用**；所有性能/并发/恢复结论为静态分析或 `INFERRED`，详见 `INVESTIGATION_GAPS.md` 和 `research/OPEN_QUESTIONS_AND_EXPERIMENTS.md`（Q-01…Q-18）。
- 未逐行阅读全部约 10 万行；覆盖深度/盲区按 `SOURCE_COVERAGE.md` 标明（如全部 32 个任务模板/17 个语言文件、每个 UI 组件、部分 Rust FFI/几何、部分 router/schema 分支）。
- **OpenCode Changes / Review 面板（已通过）**：第一次（写作时）与第二次（仅重启 OpenCode 后）因继承旧父进程 MyDesk 的无 Git PATH 而 VCS API 为空；经用户授权后由独立进程以修正 PATH 重启（2026-12-25 15:06，新桌面 PID 2164 / 新服务 PID 82432）。随后只读复核：`/api/vcs` 返回 `provider=git, branch.current=main, default=main`；`/api/vcs/base` 返回 `refs/remotes/origin/main`；`/api/vcs/status` 列出 **50 个** `maintenance/` 文件（全部 `added`，0 个非 `maintenance/` 条目）；`rune.open_diff`（uncommitted，指定 `maintenance/README.md`）调用成功、`rune.open_file` 可打开报告。**当前面板验证状态：PASS**（详见 `VALIDATION_REPORT.md` §5）。
- `maintenance/` 当前为 Git **未跟踪**文件（按约束未 `git add/commit/push`）；`git diff --stat` 不包含未跟踪文件是 Git 行为，不是失败；面板重启后应显示为新增/未跟踪变更（是否显示取决于面板对 untracked 的 UI 呈现）。

---

## 5. 下一步 / 待你决策

1. **已完成**：OpenCode 已由授权助手以修正 PATH 的新进程重启（原桌面 PID 75852 / 服务 PID 88684 已结束；新桌面 PID 2164 / 服务 PID 82432），VCS/Changes 面板复验通过（见 `VALIDATION_REPORT.md` §5）。若以后从旧 MyDesk 会话重新启动 OpenCode，仍需保证 PATH 含 Git（或重启 MyDesk/Windows）。
2. 阅读 `reports/stage3/DOCUMENTATION_INDEX.md`（导航）与 `INVESTIGATION_GAPS.md`（边界）；需要补充哪个盲区再指定专项。
3. 如需实施：先在 `planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md` 决定 D-01…D-12（GitHub 解耦、本地 Git 解耦、发布/更新治理、安全默认、空 target、DOCX 保真、macOS 版本、凭据 reveal UX、插件信任、Issues/保护、文档提交、docs/engineering）；再按 `planning/refactoring/REFACTORING_TRACKER.md` B0–B8 分批授权。
4. 本阶段不执行任何业务代码重构、Prompt/算法/API/DB/依赖修改、Git 提交/推送、GitHub 设置或 Fork 解耦；完成并复验后停止，等待下一阶段指令。
