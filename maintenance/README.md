# Wenyi Personal 维护资料库（maintenance/）

> 状态：Stage 3 建立的单一维护资料根目录（活文档）
> 基线：`main` @ `f85d2229`（2026-12-25）；本目录全部为文档/资料，不包含业务代码
> 证据规范：关键结论标注 `VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`（定义与规则见 §4）
> 适用项目：Wenyi Personal（`VANsMAN-BBS/Wenyi-LTSRefined` 本地克隆 `E:\Opencode_project\Wenyi-Personal`）

本目录是 Wenyi Personal 的**唯一维护资料根目录**。阶段报告、源码考古、技术原理、审计、研究笔记、重构/扩展方案、决策记录和归档资料都收束在这里；禁止把维护报告、临时审计、研究 Markdown 散落到仓库根目录、`src/`、`backend/`、`frontend/`、`apps/`、`packages/`、`docs/` 或仓库外部（既有外部报告已复制归档，见下）。

---

## 1. 目录结构

```text
maintenance/
├── README.md                         本文件：目录约定、命名、生命周期、归档规则
├── knowledge/                        已核实的长期工程知识（Agent/人可直接依赖）
│   ├── translation/                  翻译/审校/术语/上下文/理论
│   │   ├── TRANSLATION_PIPELINE.md
│   │   ├── TRANSLATION_PRINCIPLES.md
│   │   ├── TRANSLATION_SEQUENCE.md
│   │   ├── TRANSLATION_ENGINEERING_THEORY.md
│   │   ├── REVIEW_PIPELINE.md
│   │   ├── QUALITY_CONTROL.md
│   │   ├── TERMINOLOGY_SYSTEM.md
│   │   ├── TRANSLATION_MEMORY.md
│   │   └── KNOWLEDGE_CONTEXT.md
│   ├── architecture/                 项目总览、模块地图、依赖图
│   │   ├── PROJECT_OVERVIEW.md
│   │   ├── MODULE_MAP.md
│   │   └── DEPENDENCY_GRAPH.md
│   ├── components/                   后端、Desktop、任务调度、外部集成组件
│   │   ├── BACKEND_COMPONENTS.md
│   │   ├── DESKTOP_COMPONENTS.md
│   │   ├── TASK_SCHEDULING.md
│   │   └── EXTERNAL_INTEGRATIONS.md
│   ├── data-model/                   数据模型、数据流、状态机、ER 图
│   │   ├── DATA_MODEL.md
│   │   ├── DATA_FLOW.md
│   │   ├── STATE_MACHINE.md
│   │   └── ER_DIAGRAM.md
│   ├── frontend/                     共享 UI / Web / Desktop 前端
│   │   └── FRONTEND_ARCHITECTURE.md
│   ├── providers/                    模型供应商抽象层
│   │   └── PROVIDER_LAYER.md
│   └── engineering/                  开发/部署/测试/CI 工程体系
│       ├── DEVELOPMENT_AND_DEPLOYMENT.md
│       └── TESTING_AND_CI.md
├── audit/                            审计与问题清单（带证据与风险推断）
│   ├── module-audits/                （按需）模块级审计记录
│   ├── dependency-analysis/
│   │   └── COUPLING_ANALYSIS.md
│   ├── security/
│   │   └── SECURITY_REVIEW.md
│   ├── performance/
│   │   └── PERFORMANCE_REVIEW.md
│   ├── STABILITY_REVIEW.md
│   └── MAINTAINABILITY_REVIEW.md
├── research/                         尚未确认的研究笔记/实验计划/开放问题
│   └── OPEN_QUESTIONS_AND_EXPERIMENTS.md
├── planning/                         待批准的方案（不是已执行变更）
│   ├── refactoring/
│   │   └── REFACTORING_TRACKER.md    TD → 路线图批次/状态追踪（规划）
│   ├── feature-proposals/
│   │   └── EXTENSION_PROPOSALS.md    优化/扩展机会评估
│   ├── removal-proposals/
│   │   └── REMOVAL_PROPOSALS.md      裁剪/清理候选评估
│   └── decisions/
│       └── DECISIONS_AND_OPEN_QUESTIONS.md   待决策事项与 ADR 候选
├── reports/                          各阶段正式报告（不可改写的时点证据）
│   ├── stage1/
│   │   └── git-initialization-report.md
│   ├── stage2/                       Stage 2 七份正式报告（逐字节归档）
│   │   ├── github-independence-audit.md
│   │   ├── git-workflow-design.md
│   │   ├── architecture-audit.md
│   │   ├── technical-debt-inventory.md
│   │   ├── maintenance-system-design.md
│   │   ├── refactoring-roadmap.md
│   │   └── EXECUTIVE_SUMMARY.md
│   └── stage3/                       Stage 3 报告
│       ├── STAGE3_EXECUTIVE_SUMMARY.md
│       ├── SOURCE_COVERAGE.md
│       ├── INVESTIGATION_GAPS.md
│       ├── DOCUMENTATION_INDEX.md
│       ├── VALIDATION_REPORT.md
│       └── STAGE2_MIGRATION_RECORD.md
└── archive/                          被替代/过时的历史资料（不删除，标注归档原因）
    └── README.md
```

> 说明：上列文件为 Stage 3 交付范围；子目录按实际内容建立，不创建没有内容的空文件。`audit/module-audits/` 与 `archive/` 后续按需加入。

---

## 2. 各类目录的用途与权威性

| 目录 | 用途 | 权威性/状态 | 典型读者 |
| --- | --- | --- | --- |
| `knowledge/` | 已核实的长期工程知识：架构、翻译流程、审校、术语、数据模型、组件、工程体系；作为未来 Agent 的第一入口 | **活文档**；应随代码 PR 同步更新；与代码冲突时以代码/测试为准并回写文档 | 人、Agent |
| `audit/` | 时点审计发现与风险（安全、性能、稳定性、可维护性、依赖耦合）；记录证据与严重度 | 审计时点快照 + 可更新风险状态；不等同于已修复 | 维护者、审阅者 |
| `research/` | 尚未确认的假设、需运行验证/实验的问题、外部资料摘要 | **未确认**；不得作为已实现能力引用；验证后结论并入 `knowledge/` 并在研究文件标注结论 | 研究者、Agent |
| `planning/` | 待批准的重构、功能/扩展、裁剪方案、决策问题 | **提案**（未执行）；获批并实施后更新状态；重大决策进入 `planning/decisions/` | 维护者、Agent |
| `reports/stageN/` | 阶段正式交付报告（审计/规划时点证据） | **存档后不改写历史结论**（如需纠错，新增修订报告并在索引注明）；`STAGE*_EXECUTIVE_SUMMARY.md` 为入口 | 维护者、审计 |
| `archive/` | 被替代、过时、已退出维护但仍需查阅的资料 | 只读历史；不得作为当前实现依据；写入归档原因/日期/替代链接 | 查阅者 |

### 2.1 与 `docs/development/` 的关系

- `docs/development/`（上游继承的开发契约/用户文档）继续作为源码行为/开发约束的权威说明之一；本目录的 `knowledge/` 是**个人版维护知识库**：提供源码考古级调用链、跨模块机制解释、证据索引与审计结论，不复制大段现有文档。
- 两者冲突时：以实际源码与测试为准；把冲突记录在 `knowledge/` 的“事实/冲突”小节或 `research/`，不要静默改动产品文档或代码（Stage 3 禁止业务代码/Prompt 修改）。
- `maintenance/reports/stage2/` 的 7 份报告来自 Stage 2 外部目录，**正文逐字节保持**；归档产生的路径差异由 `reports/stage3/STAGE2_MIGRATION_RECORD.md` 说明。

---

## 3. 命名规则

1. **长期知识/审计/规划文档**：`UPPER_SNAKE_CASE.md`（如 `TRANSLATION_PIPELINE.md`、`SECURITY_REVIEW.md`），文件名表达主题而非日期；同一主题只保留一个权威文件，避免 `xxx_v2.md` 之类的并行版本。
2. **阶段报告**：`stageN/` 内的报告沿用 Stage 2 既有命名（如 `EXECUTIVE_SUMMARY.md`）；Stage 3 用 `STAGE3_EXECUTIVE_SUMMARY.md` 等带阶段前缀的名称避免同名混淆；其他新报告用 `UPPER_SNAKE_CASE.md`。
3. **提案/审计**：保留对象与类型后缀：`*_REVIEW.md`（审计）、`*_PROPOSALS.md`（提案）、`*_TRACKER.md`（追踪）；不把“提案”写进 `knowledge/`。
4. **研究记录**：可在 `research/` 下用 `TOPIC_NOTES.md` 或带 `YYYY-MM-DD` 前缀的小笔记；验证完成后结论迁移到 `knowledge/`，过程笔记标注结论链接或归档。
5. **链接**：文档内相对链接必须使用真实存在的相对路径（同级 `./NAME.md`，父级 `../...`）；不用绝对本机路径作为知识库链接（迁移记录/证据例外可写绝对路径作溯源）。
6. **禁止**：`Untitled.md`、`temp.md`、`report1.md`、`notes_final_final.md` 等无意义命名；不得在仓库根/源码目录新建阶段报告/研究 Markdown。

---

## 4. 文档头部与证据规范

所有 `knowledge/`、`audit/`、`research/`、`planning/` 文档建议使用统一头部：

```markdown
# 标题
> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（YYYY-MM-DD）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`
```

- `VERIFIED`：源码/配置/文档直接核实，或明确记录的只读运行验证结果。
- `INFERRED`：由实现与控制流合理推导，**未运行/未复现**。
- `UNKNOWN`：尚未确认，需运行/实验/更多阅读。
- `CONFLICTING`：代码、测试、文档之间不一致。
- 关键结论须有：相对源码路径 + 类/函数/符号名 + 近似行号（或调用链/数据结构）；不把计划/测试想法写成已执行结果。
- 不要在文档中粘贴大段源码；不输出真实 API Key、Token、密码或私有书籍内容。环境变量只写名称与用途。
- `[推断]` 与 `[事实]` 不可混写；审计结论要区分“当前触发”与“潜在/条件性”。

---

## 5. 资料生命周期

```text
新发现/问题
  ├─ 未确认假设/需实验 ──> research/（UNKNOWN；记录验证方法）
  ├─ 审计/风险证据 ──────> audit/（时点快照；严重度与 TD 关联）
  ├─ 待批准改动方案 ─────> planning/（提案，不生效）
  └─ 已核实稳定知识 ─────> knowledge/（活文档，随源码变更更新）
              │
              ├─ 被代码变更/新结论替代 → archive/（保留历史，写明原因/替代文档）
              └─ 阶段收束 → reports/stageN/（不可改写）

验证完成后：research/ 结论 → knowledge/（或 audit/ 更新）；planning/ 批准实施后 → 代码 PR + 状态更新；重大决策 → planning/decisions/（ADR 候选/记录）。
```

### 5.1 更新触发

- `knowledge/`：
  - 翻译/审校/术语/上下文/Prompt 机制变更 → 更新对应 `knowledge/translation/*`，并检查 `TRANSLATION_SEQUENCE.md` 调用链。
  - 数据表/schema/迁移/存储协议/状态机变化 → `data-model/*`。
  - 组件/API/IPC/插件/外部服务/依赖变化 → `components/*`、`frontend/*`、`providers/*`。
  - 构建/测试/CI/发布变化 → `engineering/*`。
  - 变更若使现有文档失真，同一 PR（或文档 PR）更新并标明证据基线；不要只追加“本次修改了什么”的日记式段落。
- `audit/`：新审计/复测时更新受影响项状态；历史报告（含 Stage 2）不改写。
- `planning/`：你批准/拒绝/完成某方案后更新状态、日期、关联 PR/TD；未批准前保持“提案”。
- `reports/`：每阶段结束新增目录；不覆盖历史阶段报告。

### 5.2 临时文件与过程产物

- 所有临时日志、扫描结果、候选脚本、下载缓存放在**仓库外**临时目录（如 `%TEMP%\opencode\...`）；不进入仓库。
- 仓库内只保留有长期价值的资料；不为满足文件数量创建空文档/占位文档。
- 生成/辅助脚本如未来获准进入仓库，放 `scripts/`（属代码变更，须单独授权与测试），不要在 `maintenance/` 下堆积一次性脚本。

---

## 6. 归档规则（`archive/`）

- 触发：文档被新版本取代、主题废弃、实现已删除、阶段报告被新报告替代（阶段报告通常不归档，留在原 `reports/stageN/`）。
- 动作：将旧文档**移动**（或复制并删除原文件，保持单一位置）到 `archive/`，在文件顶部加一段 `> [已归档 YYYY-MM-DD] 原因：…；替代：…`；更新所有引用链接与 `DOCUMENTATION_INDEX`；`archive/README.md` 记录索引。
- 不删除历史结论；如需纠正事实，新增文档并链接旧文档；不悄悄改写审计证据。
- Git 历史保留由正常提交保存（本阶段不执行 git commit；归档需另经授权）。

---

## 7. 当前状态与入口

- **Stage 3 交付入口**：`reports/stage3/STAGE3_EXECUTIVE_SUMMARY.md`（总览）与 `reports/stage3/DOCUMENTATION_INDEX.md`（全库导航/校验）。
- **源码基线**：`main` @ `f85d2229c37d711279e8842bca492f32453d5e64`；Stage 3 新增/修改仅限 `maintenance/` 文档；未修改业务代码/Prompt/依赖/数据库/API，未暂存或提交。
- **既有资料迁移**：`reports/stage2/`（7 份，SHA-256 记录见 `reports/stage3/STAGE2_MIGRATION_RECORD.md`）与 `reports/stage1/git-initialization-report.md`；外部原目录 `E:\Opencode_project\reports\` 保留未删。
- **已知环境事项（已解决）**：OpenCode Changes/Review 面板复验已通过（2026-12-25 15:07–15:08）。此前因从长期运行的旧 MyDesk 会话启动而继承无 Git 的 PATH；经授权由独立进程以修正 PATH 重启 OpenCode 后，`/api/vcs` 返回 `provider=git, branch.current=main`，`/api/vcs/status` 列出 50 个 `maintenance/` 文档（均 `added`），`rune.open_diff` 成功打开。详情和后续注意见 `reports/stage3/VALIDATION_REPORT.md` §5。
- **验证边界**：所有知识文档为静态源码调查，未运行测试/构建/外部服务；推断与未验证项在各文档与 `reports/stage3/INVESTIGATION_GAPS.md` 中列明。

---

## 8. 给未来 Agent 的使用建议

1. 先读 `reports/stage3/STAGE3_EXECUTIVE_SUMMARY.md` 与 `DOCUMENTATION_INDEX.md`，再按任务进入对应 `knowledge/` 文档。
2. 修改代码前对照相关 `knowledge/` 的调用链、不变量和 `audit/` 风险；在 `technical-debt-inventory`/`REFACTORING_TRACKER` 中核对 TD 状态（Stage 2 文档为时点快照，当前实施状态以 `planning/refactoring/REFACTORING_TRACKER.md` 为准）。
3. 不要把 `research/` 的 UNKNOWN、`planning/` 的提案或审计中的 INFERRED 当作已实现事实。
4. 新知识/新审计/新提案放入对应目录并遵守本文命名/证据/生命周期；临时文件留在仓库外。
