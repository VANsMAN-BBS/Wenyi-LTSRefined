# Stage 3 调查缺口与未验证事项（INVESTIGATION_GAPS）

> 状态：Stage 3 阶段报告（静态源码调查，未运行测试/构建/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 关联：`SOURCE_COVERAGE.md`（覆盖范围）、`../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md`（Q-01…Q-18 待验证实验）、`VALIDATION_REPORT.md`（验证记录）

本文件如实列出 Stage 3 **未完成/未确认**的部分；这些不是“隐藏缺陷”，而是文档证据边界。凡未在此列出的机制，仍以各知识文档中的 `VERIFIED/INFERRED/UNKNOWN` 标注为准。

## 1. 全局性限制（影响所有结论的置信度）

| 缺口 | 说明/原因 | 影响 | 如何安全补齐 |
| --- | --- | --- | --- |
| G-01 无任何运行验证 | 本阶段禁止业务代码/Prompt/算法/DB 修改，未运行测试、构建、lint、类型检查、CLI、服务或打包；所有测试数量为静态文件/AST 计数 | 运行时行为/性能/恢复/竞态/兼容性只能标 `INFERRED/UNKNOWN`；不存在“测试通过/已复现缺陷”声明 | 获授权后在隔离临时目录/环境运行相关测试、最小复现与基准（见 `research/OPEN_QUESTIONS_AND_EXPERIMENTS.md`）；不使用真实生产/私人书籍数据 |
| G-02 未连接真实外部服务 | 未调用真实 LLM provider、MinerU、BabelDOC bridge、PostgreSQL、Redis/Arq、GitHub（除只读 API 未在本阶段使用）及网络；也未安装依赖 | 供应商真实输出/截断/usage/Reasoning token 预算、MinerU/BabelDOC 服务行为、PG/Redis 锁/恢复/迁移并发、上游插件发布情况均未验证 | 需要真实服务的最小隔离集成环境（容器/测试库/测试账号），单独授权；真实模型调用另需费用/隐私批准，当前禁止 |
| G-03 无真实打包/桌面/WebView 运行 | 未构建 PyInstaller sidecar、Tauri 包、安装器，未启动真实 WebView2/WKWebView/WebKitGTK；未运行 Playwright/Vite | 更新安装/备份恢复、原生保存/拖放、托盘/通知、CSP/导航、真实 IPC 命令的端到端表现、WebView 兼容性/性能未实测 | 在隔离 Windows 配置/临时数据根构建测试包、按 `reports/stage2/technical-debt-inventory.md` TD-32 的 nightly/发布前手工或自动化冒烟；不要在用户真实数据上首验 |
| G-04 未逐行覆盖 100% 源码 | 源码约 10 万行（含测试/前端/Rust）；深读聚焦核心翻译/审阅/术语/存储/数据模型/主要组件；其余为 B/C 级抽样或索引（详见 `SOURCE_COVERAGE.md` §3） | 个别隐藏分支、未读 helper、平台特定代码可能包含未记录的问题/差异；不能把“未提及”当“没有问题” | 后续按模块/风险增量审计并更新 `audit/module-audits/` 或知识文档；优先补充最薄弱区（见 §2） |
| G-05 静态依赖图近似 | 376 模块/1,639 边/7 SCC 是 AST 模块级近似；未运行导入/动态调用追踪；大量懒加载/局部导入造成假环 | 无法精确证明所有循环导入/运行期依赖；运行时调用图与时序由源码推导 | 运行态导入/事件/调用 trace（测试环境）、专门依赖分析工具或按模块人工复核；不要仅凭 SCC 重构 |
| G-06 文档与模板未全审 | `i18n/data` 69 资源中 32 任务模板/17 语言只读结构与代表样例；docs/guide、docs/sdk、docs/zh 未全部阅读；供应商 SDK 全部参数/流式字段未逐项读 | Prompt 语义质量、各语言规则细节、SDK 字段映射可能不完整；理论与模板差异无法完全评估 | 若需改某模板/语言，先局部精读对应文件+相关测试/生成规则并记录证据；不要凭本文档改 Prompt |
| G-07 近似行号/统计口径 | 行号、类行数、LOC、测试函数数量基于基线静态读取；行号有漂移；`Get-Content` vs 行计数工具的统计口径略有差异；参数化测试未展开 | 引用行号只作导航，需配合符号名/路径；测试数不等于用例数/覆盖率 | 修改前重新定位符号；验证结果以实际运行为准并更新文档基线/日期 |
| G-08 未验证上游/外部现状 | 未检查 GitHub Fork 网络当前状态、upstream 最新代码、PyPI/Pages/插件发布的实际现状（非本阶段范围/网络）；Stage 2 的 Fork 元数据为 2026-12-25 快照 | 独立化/上游耦合相关方案需在实施前重新核实平台/上游状态 | 实施 D-01/D-02/D-03/D-09 前按 `reports/stage2/github-independence-audit.md` 做只读复核 |

## 2. 模块级调查缺口（按影响排序）

| 缺口 | 未充分覆盖的内容 | 风险/说明 | 建议补齐 |
| --- | --- | --- | --- |
| G-09 LLM Provider 运行时语义 | 各供应商 `max_tokens`/思考 token 是否共享上限、usage 缺失/缓存/思考字段的真实映射、OpenAI/Gemini/DeepSeek/OpenRouter 等 SDK 的真实异常形态/流式分片；审计仅确认代码如何读取/分类字段 | 预算是否真正覆盖思考 token、`ProviderRequestError` 分类/成本统计与 provider 实际行为可能不符（`UNKNOWN`）；影响 TD-25/预算/重试/费用 | 先读各 SDK 文档/源码只读分析；若实际调用需单独授权并限定测试 key/预算；用 fake response 覆盖结构分支（Q-15/Q-16） |
| G-10 原生 Rust 细节 | 全部 36 文件/13,156 行未逐行；平台 FFI/unsafe、部分 PDF `links/geometry/flat` 精细逻辑、epub/edit navigation patch 的全部边界、DOCX/WORD 互操作实际效果、错误/panic 全路径仅按审计与函数列表覆盖 | 潜在边界 bug/兼容性未完全登记；性能内存仅推断；影响格式导出正确性 | 以真实/生成 fixture 做格式回归、fuzz/property、Word/LibreOffice 渲染核对；逐模块审计补 `audit/module-audits/`（Q-10/Q-11/Q-14） |
| G-11 前端全部页面/交互细节 | 100+ 组件/hook 中的每个分支、全部表单校验/焦点/移动门禁/性能/WS 缓存竞态/可访问性只覆盖架构与关键页面；Playwright spec 未执行 | UI 级 bug、陈旧状态、无障碍/性能问题可能遗漏；`[INFERRED]` 前端性能影响未实测 | 运行前端 typecheck/build/E2E 与性能基准（获授权）；按高风险页面补组件审计；真实 WebView 冒烟 |
| G-12 Desktop Rust 平台实现 | 平台特定模块（Windows toast/注册表/文件锁定、macOS 通知/WebKit 缩放、Linux GTK/DBus/WebKitGTK、native_export/native_drop 全部分支、NSIS 安装器/卸载脚本）只做结构/关键安全路径审计；未读所有测试 | 跨平台行为差异/边界 bug、无签名/版本兼容问题可能未列入缺口；仅在 Windows 当前环境 | 分平台构建+真实/VM 测试；逐平台安全代码评审；把确认结果补进 `DESKTOP_COMPONENTS.md`/`SECURITY_REVIEW.md` |
| G-13 后端所有 router/DTO 字段与分支 | 路由组/schema/关键服务/执行/worker 已深读，但每个 DTO 字段/validator/HTTP 错误分支、个别 `styles/strategies/events` 路由细节、部分 `apps/api` SQL/迁移分支未逐行 | 隐藏校验差异/错误码/HTTP 行为可能未全列；契约漂移风险仍在 | 对目标路由做字段级审计 + 生成契约/测试对比；运行 API/PG 测试（Q-03/Q-04 等） |
| G-14 CLI/脚本边缘 | CLI 所有命令选项/输出分支，`scripts/release/update_changelog.py`、`style/tokens.mjs`、`dev/*` 全部逻辑、打包/sign/发布秘密流仅结构级；未运行 | 维护自动化脚本的隐藏副作用/版本兼容未验证；开发体验问题未知 | 只读审阅指定脚本、在临时目录 dry-run（获授权）；发布改动前必须实跑验证 |
| G-15 真实数据格式库风险 | 未做真实 EPUB/DOCX/PDF 样本集回归、MathML/latex2mathml 渲染、MinerU 输出变体、BabelDOC bridge 版本兼容矩阵；没有 fuzz corpus | 复杂格式输出保真/失败模式未实测（DOCX 媒体已代码级发现） | 建公开/合成格式语料与 golden/fuzz，LibreOffice/Word 验证；不读私有书籍 |

## 3. 需求/环境验证缺口（含 OpenCode 面板）

| 缺口 | 现状 | 需要的验证 | 当前状态 |
| --- | --- | --- | --- |
| G-16 OpenCode Changes/Review 面板识别本阶段文档 | **已通过**（2026-12-25 15:07–15:08）。前两次（写作时桌面 54164/服务 73720；仅重启 OpenCode 后桌面 75852/服务 88684）因继承 2026-10-27 启动的旧 `mydesk.exe` 环境而无 Git PATH，VCS API 为空。经用户授权由独立后台助手以修正 PATH 重启（桌面 PID 2164、服务 PID 82432）后：`/api/vcs` 返回 `provider=git, branch.current=main`；`/api/vcs/base` 返回 `refs/remotes/origin/main`；`/api/vcs/status` 列出 50 个 `maintenance/` 文件（全部 `added`、0 个外部条目）；`rune.open_diff` 成功打开未提交视图并定位 `maintenance/README.md`。`maintenance/` 仍为未跟踪文件（未 add/commit） | 已按 §5 步骤完成；后续如需提交见 D-11；若再从旧 MyDesk 会话启动 OpenCode 可能复现 PATH 问题，需保证新进程 PATH 含 Git | **PASS / 已验证** |
| G-17 Git 暂存/提交历史 | 遵守 Stage 3 禁止 `git add/commit/push`；文档未暂存、未提交；`git diff --stat` 对未跟踪文件为空 | 决定 D-11 后由你授权独立文档提交/PR；在此之前 Changes 工具仅能显示 untracked 变更（取决于客户端支持），不能看到 staged/unstaged diff 行级差异 | 未授权，保持未跟踪 |
| G-18 上游/个人仓库设置未改 | Stage 2 建议未执行（remote 解耦、Leave fork network、Issues/branch protection、上游默认值等均未动） | 依据阶段计划另行授权执行 | 未开始 |

## 4. 事实 / 推断 / 未知

- **事实**：全局未运行测试/构建/外部服务；OpenCode 面板前两次因旧父进程环境失败、修正 PATH 重启后 VCS API 返回 `provider=git, branch.current=main` 且 `/api/vcs/status` 列出 50 个 `maintenance/` 文档、`rune.open_diff` 调用成功；当前 `maintenance/` 为未跟踪工作区文件；Stage 2 报告迁移哈希全部一致；覆盖深度与各文档限制见 `SOURCE_COVERAGE.md`。
- **推断**：部分静态推断风险（Q 表）可能在实际运行中不触发或表现不同；需实验确认。
- **未知**：真实 provider/MinerU/BabelDOC 行为、真实 WebView/打包、真实 PG/Redis 并发、性能内存峰值、未逐行模块中的隐藏缺陷。
