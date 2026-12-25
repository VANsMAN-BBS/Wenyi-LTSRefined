# Stage 3 验证报告（VALIDATION_REPORT）

> 状态：Stage 3 阶段报告（只读验证记录；OpenCode 面板已复验通过）
> 基线：`main` @ `f85d2229c37d711279e8842bca492f32453d5e64`（2026-12-25）
> 证据标记：`VERIFIED`（实测结果） / `INFERRED`（静态推断） / `UNKNOWN`（未验证） / `CONFLICTING`（冲突）

## 1. 结论摘要

| 验证面 | 结果 | 说明 |
| --- | --- | --- |
| 维护资料结构/链接/头部/围栏/敏感模式检查 | **PASS**（`VERIFIED`） | 50/50 预期文档，0 缺失、0 额外文件、0 坏链、0 围栏问题、0 真实密钥模式命中；最终重跑记录见 §2 |
| Stage 1/2 既有报告归档完整性 | **PASS**（`VERIFIED`） | 8/8 文件 SHA-256 源=目标一致；外部原件保留（见 §4） |
| Git 只读状态（未改动业务/未暂存/未提交） | **PASS**（`VERIFIED`） | 仅 `?? maintenance/`；无 staged/unstaged diff；远端配置未变（见 §3） |
| 源码刻意的“不运行”限制 | **已遵守**（`VERIFIED`） | 未运行测试/构建/lint/服务/真实模型；影响与盲区见 `INVESTIGATION_GAPS.md` |
| OpenCode Changes/Review 面板识别本阶段文档 | **PASS**（`VERIFIED`） | 修正 PATH 重启后（2026-12-25 15:06，桌面 PID 2164 / 服务 PID 82432）：`/api/vcs` 返回 `provider=git, branch.current=main`；`/api/vcs/status` 列出 50 个 `maintenance/` 文档（均 `added`，0 个外部条目）；`rune.open_diff` 成功（见 §5） |

**综合状态：`PASS`**（资料交付、静态只读验证、归档校验与 OpenCode Changes/Review 面板复验全部通过；静态调查的未运行验证边界见 `INVESTIGATION_GAPS.md`，不属于未完成交付）。

---

## 2. 文档与链接自动检查（`VERIFIED`）

检查工具：仓库外临时目录 `%TEMP%\opencode\stage3\` 下的一次性脚本 `verify_maintenance.py` 与 `validate_stage3.py`（未加入仓库）。

| 检查项 | 规则/方法 | 结果 |
| --- | --- | --- |
| 预期文件 | 50 个 Markdown（含 `README.md`、`archive/README.md`、26 篇 knowledge/audit/planning/research、8 篇归档报告、6 篇 Stage 3 报告） | 50/50 存在 |
| 意外文件 | `maintenance/` 下除预期清单外的文件 | 0 |
| 非 Markdown 文件 | 临时脚本、日志、二进制 | 0（全部临时脚本留在仓库外） |
| Markdown 头部 | 每篇以 `# ` 开头；知识/审计/规划/研究/报告头部含证据标记说明（archived 原文不改写） | 0 问题 |
| 相对链接 | 所有 Markdown 相对链接（方括号链接文字 + 圆括号目标路径）解析，忽略 http/https/mailto/# 锚点，检查目标文件存在性 | 全部解析（含归档报告原始语境链接的已知差异，详见 §2.1） |
| 代码围栏 | 每篇 ```` ``` ```` 数量为偶数 | 0 问题 |
| Mermaid 块 | 时序图/流程图块计数（`TRANSLATION_SEQUENCE.md`、`STATE_MACHINE.md` 等） | 19 个（`STATE_MACHINE.md` 9、`TRANSLATION_SEQUENCE.md` 5、`ER_DIAGRAM.md` 3、`COUPLING_ANALYSIS.md` 1、`DEPENDENCY_GRAPH.md` 1），均随成对围栏闭合 |
| 敏感模式 | `github_pat_*`、`gho_*`、`ghp_*`、`sk-*` 长串正则 | 0 命中（未打印/复制真实密钥） |
| 仓库外临时路径 | 已撰写文档正文中 Windows 用户 Temp/`/tmp` 的 opencode 临时目录等字面量 | 0 命中（不含本句规则说明与归档原文） |
| TD 覆盖 | `TD-01`…`TD-36` 在已撰写文档、`REFACTORING_TRACKER.md` 中 | 36/36 出现；追踪表全部 `OPEN` |
| 证据标记 | 含 `VERIFIED / INFERRED / UNKNOWN / CONFLICTING` 的文档 | 40 篇（共 42 篇撰写文档；另 2 篇为规则/追踪表：`archive/README.md`、`planning/refactoring/REFACTORING_TRACKER.md`，已用头部状态与表格明确性质） |
| 归档报告不改写 | `reports/stage1`、`reports/stage2` 8 篇仅逐字节复制；SQL/示例/外部文档引用保留原文 | 哈希校验通过（§4） |

> 最终一次完整重跑结果见 §8（写入本报告后重跑，避免“报告自身链接”漏检）。

### 2.1 归档报告与相对链接说明

`reports/stage1/`、`reports/stage2/` 为历史时点报告，**逐字节保留**。其中原始相对链接/路径按 Stage 1/2 撰写时的目录语境解释，不因归档而改写；当前导航以 `reports/stage3/DOCUMENTATION_INDEX.md` 与 `README.md` 为准。链接检查对已撰写文档执行；归档译文中的历史文件名引用不做链接重写（如 Stage 2 报告引用其原始报告间路径）。

---

## 3. Git 只读状态（`VERIFIED`，2026-12-25）

使用绝对路径 `git.exe` 执行只读命令；**未执行** `git add / commit / push / pull / merge / rebase / reset / clean` 或远程/分支写操作。

| 检查 | 实际结果 |
| --- | --- |
| 分支/同步行 | `## main...origin/main`（`git status -sb`） |
| HEAD | `f85d2229c37d711279e8842bca492f32453d5e64` |
| `origin` | fetch/push 均 `https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.git`（未变） |
| `upstream` | fetch `https://github.com/BigDawnGhost/wenyi.git`；push `no_push`（未变） |
| `git status --short` | 仅 `?? maintenance/` |
| `git status --porcelain=v1 -uall` | 全部未跟踪文件均在 `maintenance/` 下（50 个 Markdown）；无 `maintenance/` 之外的未跟踪/修改条目 |
| `git diff --stat` | 空（未跟踪文件不出现在 diff，属 Git 正常行为） |
| `git diff --cached --stat` / `--name-only` | 空（未暂存任何文件） |
| `git diff --check` | 空，退出码 0 |
| 业务代码/Prompt/算法/DB/依赖/API/测试/配置 | 未修改；工作区除 `maintenance/` 未跟踪资料外干净 |

> 因未获授权，`maintenance/` 未 `git add`/提交；这是本阶段约束，不是失败。OpenCode Changes 视图对未跟踪文件的支持须在重启后的实际面板中确认（§5）。

---

## 4. Stage 2 / Stage 1 报告归档哈希（`VERIFIED`）

复制（非移动/非删除）并在复制前后比对 SHA-256；外部原目录 `E:\Opencode_project\reports\` 保留未删。逐文件哈希、字节数与源/目标路径见 [`STAGE2_MIGRATION_RECORD.md`](STAGE2_MIGRATION_RECORD.md)。

- Stage 2 七份报告：`reports/stage2/{architecture-audit,EXECUTIVE_SUMMARY,github-independence-audit,git-workflow-design,maintenance-system-design,refactoring-roadmap,technical-debt-inventory}.md` → 7/7 SHA-256 一致。
- Stage 1 报告：`reports/stage1/git-initialization-report.md` → 1/1 SHA-256 一致。
- 合计 8/8；外部原件仍存在（`Test-Path` 为真）。
- 归档文件未改写（哈希与外部原件相同）；归档说明仅写入本阶段新增记录与索引。

---

## 5. OpenCode Changes/Review 面板验证（已通过）

### 5.1 第一次核验（Stage 3 写作时，未通过）

- 当时运行中的桌面端 PID 54164、后台服务 `opencode-cli.exe serve --service` PID 73720；服务 `http://127.0.0.1:28894`。进程/本会话 `PATH` 不含 `C:\Users\van\AppData\Local\Programs\Git\cmd`、Git Credential Manager 或 GitHub CLI 目录。
- 通过同版本 CLI 对运行中服务查询（只读）：
  - `GET /api/vcs?location[directory]=E:\Opencode_project\Wenyi-Personal` → `{"location":{...},"data":{"branch":{}}}`
  - `GET /api/vcs/status?...` → `data: []`
  - `GET /api/vcs/branch?...` → `data: []`
- 因此面板无法把真实 Git 改动（`maintenance/` 文档）识别为仓库变更。已向用户说明；用户选择 **“先写完文档，之后你重启复验”**，故当时未重启应用/服务，也未伪造面板通过。

### 5.2 第二次核验（用户重启 OpenCode 后，2026-12-25 15:00–15:01，仍未通过）

- 用户回复“继续验证”后实测：新桌面进程 `opencode-desktop.exe` PID **75852**（创建时间 15:00:18），新后台服务 `opencode-cli.exe serve --service` PID **88684**（创建时间 15:00:22），证明 OpenCode 本身已重启；但只读查询结果仍旧：
  - `GET /api/vcs?location[directory]=E:\Opencode_project\Wenyi-Personal` → `data.branch = {}`
  - `GET /api/vcs/status?...` → `data = []`
  - `GET /api/vcs/branch?...` → `data = []`
- 新会话/服务 `PATH` 仍不含任何 Git/GCM 条目（也不含 Python 等 2026-10-27 之后安装的条目）；但注册表中的用户 `PATH` 已含 `C:\Users\van\AppData\Local\Programs\Git\cmd`、`C:\Users\van\AppData\Local\Programs\Git Credential Manager`，机器 `PATH` 含 `C:\Program Files\GitHub CLI\`（另有失效的 `D:\Software\Git\cmd`）。直接执行 `C:\Users\van\AppData\Local\Programs\Git\cmd\git.exe -C E:\Opencode_project\Wenyi-Personal status --short` 正常返回 `?? maintenance/`。
- 根因（`VERIFIED` 事实 + `INFERRED` 因果）：新桌面的父进程是 `mydesk.exe` PID **2236**（启动于 **2026-10-27 14:33:42**；其父进程已退出），而 Git 安装于 2026-11-09、GCM 于 2026-11-15、Python 于 2026-11-03；MyDesk 的进程环境早于这些安装，未重新加载注册表 PATH。重启 OpenCode 只新建了子进程，仍继承 MyDesk 的旧环境，所以 VCS 仍找不到 `git`。
- 结论：**仅退出/重启 OpenCode 不够**；需要刷新其父进程树（MyDesk）的环境，或从不受 MyDesk 旧环境影响的会话启动 OpenCode。该次核验时面板验证仍为 PENDING（未通过）；后续 §5.4–§5.5 已完成修正与复验。

### 5.3 同版本隔离实例验证（仅证明环境依赖，不代表实际面板已验）

- 在仓库外临时 `XDG_*` 目录启动隔离 `opencode-cli serve`（端口 29003），环境变量 `PATH` 显式加入 Git/GCM/gh 目录（不触碰运行中的桌面会话与服务，不写仓库数据）。
- 等待 warmup 后只读查询：
  - `GET /api/vcs` → `{"data":{"provider":"git","branch":{"current":"main","default":"main"}}}`
  - `GET /api/vcs/base` → `{"data":{"name":"main","ref":"refs/remotes/origin/main","source":"default"}}`
  - `GET /api/vcs/status` → 列出 `maintenance/` 下文档为 `added`（测试时 33 条，文档仍在编写中）
  - `GET /api/vcs/branch` → 返回本地/远端分支列表
- 隔离实例已停止、临时目录已清理；未连接/修改真实 GitHub 远端。该结果说明“进程 PATH 含 Git”是当前版本 VCS/Git 功能生效的必要条件；仍不能替代真实桌面面板的目视/工具验证。

### 5.4 环境修正与重启（用户授权后执行，2026-12-25 15:05–15:06，`VERIFIED`）

- 用户明确授权“结束当前 OpenCode 桌面与服务，并在带正确 PATH 的新进程中重启 OpenCode”。
- 通过仓库外独立后台助手（WMI `Win32_Process.Create` 启动，运行于用户会话 1，日志在仓库外）执行：
  - 15:05:57 启动并等待约 12 秒，15:06:09 左右结束旧 `opencode-desktop.exe`（PID 75852）、`opencode-cli.exe serve --service`（PID 88684）与 `opencode-pty.exe`；
  - 构造新进程 `PATH`：前置 `C:\Users\van\AppData\Local\Programs\Git\cmd`、`C:\Users\van\AppData\Local\Programs\Git Credential Manager`、`C:\Program Files\GitHub CLI`，再接原环境 PATH；
  - 15:06:14 启动 `opencode-desktop.exe`（退出码 0）。
- 重启结果：新桌面 PID **2164**（15:06:14），新服务 PID **82432**（15:06:18，`serve --service`），pty PID 82428；新会话 `PATH` 含 Git/GCM/gh，`Get-Command git` 解析到 `C:\Users\van\AppData\Local\Programs\Git\cmd\git.exe`。

### 5.5 最终复验结果（PASS，2026-12-25 15:07–15:08，`VERIFIED`）

- `/api/vcs?location[directory]=E:\Opencode_project\Wenyi-Personal`：预热后返回 `{"data":{"provider":"git","branch":{"current":"main","default":"main"}}}`。
- `/api/vcs/base?...`：返回 `{"name":"main","ref":"refs/remotes/origin/main","source":"default"}`。
- `/api/vcs/status?...`：返回 **50 条**，全部位于 `maintenance/`（`status="added"`，`deletions=0`，各文件 `additions` 与该文件行数一致）；`maintenance/` 之外的条目为 **0**。
- `/api/vcs/branch?...`：返回分支列表，含 `main`、`origin/main`、`upstream/main` 等。
- 只读 UI 工具调用：`rune.open_diff({mode:"uncommitted"})` 以及指定 `path:"maintenance/README.md"` 的 `rune.open_diff` 均成功返回（打开 Changes 面板并定位到该文件）；`rune.open_file("maintenance/reports/stage3/VALIDATION_REPORT.md", preview=true)` 成功。
- 结论：**OpenCode Changes/Review 面板能够识别并展示 `maintenance/` 下全部 50 个文档的未提交/新增变更**；面板验证状态 **PASS**。仍遵守约束：未执行 `git add/commit/push`，`maintenance/` 保持未跟踪文件。

### 5.6 后续注意事项

- `maintenance/` 当前仍是 Git 未跟踪文件；面板把它们显示为新增（VCS API `status="added"`），`git diff --stat` 仍为空属正常。如需提交，按 `planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md` D-11 另行授权。
- 若以后从长期运行的旧 MyDesk 会话重新启动 OpenCode，旧环境可能再次导致 PATH 缺 Git；届时先启动一个含正确 PATH 的进程，或退出/重启 MyDesk/Windows 后再启动 OpenCode。

---

## 6. 未执行的验证（与 `INVESTIGATION_GAPS.md` 一致）

- 未运行任何 pytest/Playwright/Vitest、Ruff、typecheck、build、lint、打包/PyInstaller/Tauri 构建、Desktop/Web 服务或 CLI。
- 未调用真实 LLM provider、MinerU、BabelDOC bridge、真实 PostgreSQL/Redis、GitHub API/gh 写操作（本阶段未读取私人书籍或用户运行数据；GitHub 远端未变）。
- 因此运行时性能/并发/恢复/安全利用/DOCX/PDF 保真、各 provider 的思考 token 预算等均未实测，详见 `INVESTIGATION_GAPS.md` 与 `../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md`（Q-01…Q-18）。
- Stage 3 的状态检查覆盖文档交付与 OpenCode 面板验证；面板复验已通过，最终状态为 `PASS`（静态源码调查未运行代码/外部服务的边界见 `INVESTIGATION_GAPS.md`）。

---

## 7. 事实 / 推断 / 未知

- **事实（`VERIFIED`）**：文件计数/链接/围栏/敏感模式/TD 覆盖、归档 8/8 哈希、Git 分支/HEAD/远端/未跟踪状态；第一次与第二次运行中服务 VCS API 曾返回空；隔离实例与最终修正后实例（桌面 PID 2164 / 服务 PID 82432，PATH 含 Git/GCM/gh）均返回 `provider=git`、`branch.current=main`、`base=refs/remotes/origin/main`；最终 `/api/vcs/status` 返回 50 条全部位于 `maintenance/`（`added`），`rune.open_diff` 调用成功。
- **推断（`INFERRED`）**：前两次 VCS 失败的原因是继承了 2026-10-27 启动的旧 MyDesk 进程环境（早于 2026-11-09 的 Git 安装）；该推断由修正 PATH 后立即恢复所支持。
- **已解除的未知项**：面板此前是否继承 Git PATH、是否显示未跟踪文档——已实测通过；若以后从旧父进程启动 OpenCode，PATH 环境问题可能复现（§5.6）。其余未运行验证（真实模型/外部服务/打包 WebView/基准等）仍为静态调查边界，见 `INVESTIGATION_GAPS.md`。

---

## 8. 最终检查记录（写入本报告后重跑，`VERIFIED`）

在 `VALIDATION_REPORT.md` 写入并修正后，重新运行 `verify_maintenance.py` 与 `validate_stage3.py` 的最终结果：

- `expected=50 missing=0`；`markdown_files=50`；`actual_all_files=50`；`extra_md=[]`；`non_md_files=[]`；`bad_headers=[]`。
- `bad_links_count=0`（检查 204 个相对链接，含报告间交叉链接；`links_checked=204`）；`fence_issues=[]`；`secret_hits=[]`；`temp_path_mentions=[]`；Mermaid 代码块 19 个。
- TD 覆盖：36/36（`td_missing_anywhere=[]`、`td_missing_tracker=[]`）；全部仍为 `OPEN`。
- 证据标记文档：40 篇（含本报告与 README）；`VERIFIED` 39 篇、`INFERRED` 38 篇、`UNKNOWN` 40 篇、`CONFLICTING` 36 篇；仅 `archive/README.md` 与 `planning/refactoring/REFACTORING_TRACKER.md` 不含四类标记（已在 §2 说明）。
- 归档哈希：8/8 与外部原件 SHA-256 一致（`archive_checks_all_true=True`）。
- Git：`git status --short` 仅 `?? maintenance/`；`git status --porcelain=v1 -uall` 共 50 条全部位于 `maintenance/` 下，0 条位于外部；`git diff --stat`、`git diff --cached --name-only`、`git diff --check` 均为空（退出码 0）。
- 文档规模：50 篇 Markdown 共 11,994 行（其中 Stage 3 撰写的 42 篇共 9,162 行；归档 8 篇为原文，不计入撰写量）。

> 面板复验已于 2026-12-25 15:07–15:08 完成并记入 §5.5；最终状态为 `PASS`。如后续文档再修改，需重跑链接/围栏/敏感模式检查并同步更新本节计数。
