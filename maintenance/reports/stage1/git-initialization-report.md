# Wenyi Personal 本地 Git 开发环境初始化报告

- 报告日期：2026-12-25（本地时间）
- OpenCode 工作目录：`E:\Opencode_project`
- 本地仓库路径：`E:\Opencode_project\Wenyi-Personal`
- 本地仓库 HEAD：`f85d2229c37d711279e8842bca492f32453d5e64`
- **最终状态：`PASS_WITH_REVIEW`**

> 状态说明：Git 初始化、Remote 配置、上游只读保护、分支策略、安全检查已全部完成并通过验证；origin 推送能力在经你授权刷新凭据后通过 dry-run 验证。  
> OpenCode 原生面板目前**在当前正在运行的实例中无法读取任何 Git 信息**，原因是该实例启动时继承的 PATH 环境过期（不含 `git`），需要完全重启 OpenCode 后复验；同时该版本原生面板本身缺少提交历史、远端管理、任意两分支对比、未 Checkout 远端提交 Diff 等能力。因此总体不是完整 `PASS`，也不是 `BLOCKED`（Git 环境本身可用且完整），判定为 `PASS_WITH_REVIEW`。

## 0. 执行摘要

| 模块 | 状态 | 说明 |
| --- | --- | --- |
| 环境审计 | PASS | Windows 11、Git 2.56.0、GCM 2.9.1 均已安装；`gh` 初始未安装，经你授权后安装 2.108.0 并登录 |
| Clone 与历史保留 | PASS | 完整克隆（非浅克隆）Fork，1655 个提交，`origin/main == HEAD`，工作区干净 |
| Remote 配置 | PASS | `origin` = 个人 Fork；`upstream` = 原始仓库且 push URL 已禁用 |
| 上游只读保护 | PASS | `git push --dry-run upstream ...` 全部被 Git 拒绝（exit 128） |
| origin 推送能力 | PASS（dry-run） | 初始 GCM 凭据 push 403；经授权刷新 GCM 凭据后 `git push --dry-run origin main` exit 0；未实际推送 |
| 分支策略 | PASS | 仅保留 `main`，追踪 `origin/main`，不追踪 `upstream/main`；`remote.pushDefault=origin` |
| 安全检查 | PASS（含提示项） | 未发现真实密钥/私钥、无需 Git LFS、无异常大文件；`.gitignore` 基本合理 |
| OpenCode 面板（当前运行实例） | 需重启复验 | 桌面端/服务端进程 PATH 无 `git`，VCS API 对所有仓库均返回空分支信息 |
| OpenCode 面板能力（同版本隔离实例） | PASS_WITH_REVIEW | 可识别仓库、当前分支、工作区状态、远端分支列表；不支持提交历史、origin/upstream 识别、任意两分支对比、未 Checkout 远端提交 Diff |

本次未执行也未修改：`git reset --hard`、`git clean`、`git push --force`、`git push --mirror`、`git rebase`、`git merge`、`git pull`、`git branch -D`、删除远端仓库或分支、修改 GitHub 可见性、修改上游仓库、批量修改 Wenyi 业务代码。  
未修改 Wenyi 业务代码、依赖版本、项目配置、`.gitignore` 或任何工作区文件；克隆后仓库工作区保持干净。

---

## 1. 环境审计结果

### 1.1 基础环境

| 检查项 | 结果 |
| --- | --- |
| Windows 版本 | Microsoft Windows 11 专业版，版本 `10.0.22631`，Build `22631`，64 位 |
| PowerShell | Windows PowerShell 5.1（64 位进程） |
| 当前 OpenCode 工作目录 | `E:\Opencode_project` |
| OpenCode 桌面端 | OpenCode 2.6.6；`C:\Users\van\AppData\Local\Programs\ai.opencode.desktop\opencode-desktop.exe`（验证时 PID 82120） |
| OpenCode 后台服务 | `opencode-cli.exe serve --service`（验证时 PID 73720），监听 `127.0.0.1:28894` |
| E: 盘剩余空间 | 约 184 GB（检查时） |
| 长路径支持 | `LongPathsEnabled = 1` |

### 1.2 Git

| 检查项 | 结果 |
| --- | --- |
| 是否安装 | 已安装 |
| 版本 | `git version 2.56.0.windows.4` |
| 可执行文件路径 | `C:\Users\van\AppData\Local\Programs\Git\cmd\git.exe` |
| 当前进程 PATH | **不包含 Git**（`Get-Command git` 返回 NOT FOUND；本次全部使用绝对路径执行） |
| 用户注册表 PATH | 包含 `C:\Users\van\AppData\Local\Programs\Git\cmd`，新启动的进程应能直接找到 `git` |
| 系统注册表 PATH | 包含 `D:\Software\Git\cmd`（历史项，实际 Git 位于用户目录）；经核实当前会话是通过绝对路径使用 Git |
| 全局 `user.name` | `VANsMAN-BBS` |
| 全局 `user.email` | `68843740+VANsMAN-BBS@users.noreply.github.com` |
| 全局 `init.defaultBranch` | `main` |
| 全局 `core.autocrlf` | `true`（Git for Windows 系统默认配置） |
| Git LFS | 已安装，`git-lfs/3.8.1`（本仓库未使用） |
| 生效的全局 `credential.helper` | `manager`（GCM），随后显式指向 `C:/Users/van/AppData/Local/Programs/Git Credential Manager/git-credential-manager.exe`；`credential.https://github.com.provider=github` |

### 1.3 Git Credential Manager 状态与凭据修复过程

| 阶段 | 结果 |
| --- | --- |
| GCM 安装 | 已安装，版本 `2.9.1+6760f0ef069c994aa2bb1d703fb374986ee82a3e` |
| GCM 所在目录 | `C:\Users\van\AppData\Local\Programs\Git Credential Manager\git-credential-manager.exe` |
| Windows 凭据管理器 | 存在 `git:https://github.com` 条目；`git credential-manager github list` 返回 `VANsMAN-BBS` |
| GCM 诊断 | Environment / File system / Networking / Git / Credential storage / Microsoft authentication 均 `[OK]`；`GitHub API` 项 `[FAIL]`，原因为未认证诊断请求触发 `403 rate limit exceeded` |
| 初始凭据 | 一个 fine-grained PAT（`github_pat_...`，长度 93，到期时间 2027-01-09），账号 `VANsMAN-BBS`，但对 Fork 推送被拒（见第 4 节） |
| 凭据修复（经你明确授权） | 通过 GCM 浏览器 OAuth 流程重新授权（`git credential-manager github login --browser --no-ui --force`，请求 scope：`repo gist workflow`）；你完成浏览器授权后，GCM 中凭据替换为 `gho_...` OAuth 凭据（长度 40），API 验证 `x-oauth-scopes = [gist, repo, workflow]`，无到期时间头，Authenticated login = `VANsMAN-BBS`（id 68843740） |
| 修复后验证 | `git push --dry-run origin main` 成功（exit 0，`Everything up-to-date`，未修改远端） |

> 说明：凭据修复只替换了 GCM 中存储的 GitHub 凭据，没有把任何 token 写入 git 配置文件或仓库。

### 1.4 GitHub CLI（gh）

| 检查项 | 结果 |
| --- | --- |
| 初始状态 | **未安装**（无 `gh.exe`、无 `gh` 配置目录、无安装记录；`where gh` 为空） |
| 处理方式 | 按你的要求先报告并征求授权；获得“允许安装 gh 后继续”的授权后，使用 `winget install --id GitHub.cli --exact --source winget` 安装 |
| 安装结果 | `gh version 2.108.0 (2026-12-16)`，路径 `C:\Program Files\GitHub CLI\gh.exe`；已写入系统 PATH |
| 首次登录 | 通过 GCM 当时保存的 fine-grained PAT 执行 `gh auth login --with-token`，登录为 `VANsMAN-BBS`（该 token 仅只读，导致后面的推送 403 检查） |
| 同步 GCM 新 OAuth 凭据 | 尝试复用刷新后的 GCM token 失败：`error validating token: missing required scope 'read:org'` |
| 最终登录（经你完成浏览器设备码授权） | 独立 gh 设备码登录成功；当前为 `gho_...` 可刷新短期 token，账号 `VANsMAN-BBS`，scopes：`gist`、`read:org`、`repo`；`gh auth status` exit 0；token 到期时间约 8 小时后（`2026-12-25T06:50:51Z`），由 gh 自动刷新，refresh token 到期时间 `2027-06-24T22:50:51Z` |
| gh 配置副作用 | gh 自身配置 `git_protocol=https`；全局 git 配置未被改动（未执行 `gh auth setup-git`） |

设备码/浏览器授权过程中的一次性代码、GCM/session 密码、token 均未写入本报告，相关临时日志与目录已清理。

### 1.5 现有 Wenyi 本地仓库与 GitHub Fork

- `E:\Opencode_project\Wenyi-Personal` 在 Clone 前**不存在**，无覆盖冲突。
- `E:\Opencode_project` 下未发现同名 Wenyi 仓库或其它 Wenyi Git 仓库。
- 磁盘上存在与本任务无关的 Wenyi 阅读器安装/数据痕迹（如 `E:\<中文目录>\wenyi\wenyi-*`、`%LOCALAPPDATA%\Wenyi*`、`C:\Users\van\Downloads\wenyi-desktop-*.exe`），均非 Git 仓库，未做任何修改。
- GitHub 账号 `VANsMAN-BBS` 下与 Wenyi 相关的 Fork 唯一：
  - `gh repo list VANsMAN-BBS --fork --json nameWithOwner,parent,defaultBranchRef` 返回：`VANsMAN-BBS/Wenyi-LTSRefined`，parent 为 `BigDawnGhost/wenyi`，默认分支 `main`。
  - 该账号下其他仓库（`Proxmark3-GUI-NEW`、`Render-VERITAS`、`bilibili-action`）均不是 Wenyi 相关 Fork。
- 因此 Fork 与上游地址通过 GitHub API/gh 唯一识别，并在执行前经你确认：
  - Fork：`https://github.com/VANsMAN-BBS/Wenyi-LTSRefined`
  - 上游：`https://github.com/BigDawnGhost/wenyi`

---

## 2. 仓库地址及身份关系

### 2.1 身份关系

| 角色 | 地址 | 默认分支 | 许可证 | 可见性 | 备注 |
| --- | --- | --- | --- | --- | --- |
| 个人 Fork / `origin` | `https://github.com/VANsMAN-BBS/Wenyi-LTSRefined` | `main` | GPL-3.0 | Public | `isFork=true`；创建于 `2026-12-24T15:02:13Z`；上次 push `2026-12-24T15:04:31Z`；`viewerPermission=ADMIN` |
| 原始仓库 / `upstream` | `https://github.com/BigDawnGhost/wenyi` | `main` | GPL-3.0 | Public | `isFork=false`；上次 push `2026-12-24T15:55:46Z`；242 forks、44 open issues；`main` 分支受保护；`viewerPermission=READ` |
| 本地工作副本 | `E:\Opencode_project\Wenyi-Personal` | `main` | GPL-3.0（随仓库） | 本地 | 由 Fork 克隆；目录名与 Fork 仓库名不同属于预期 |

许可证：Fork 与上游均为 **GNU General Public License v3.0（GPL-3.0）**。

### 2.2 Fork 与上游的提交关系（Clone 后实测）

| 指标 | 值 |
| --- | --- |
| 比较方向 | `upstream/main...main`（GitHub compare API 与本地 `git rev-list` 一致） |
| 关系 | `diverged`（已分叉） |
| 领先（Fork 独有） | 1 个提交：`f85d2229 Update README.md` |
| 落后（上游独有） | 2 个提交：`f0f8ca59 fix(core): bundle the tokenizer vocabulary`、`5bca0663 Merge pull request #599 from BigDawnGhost/fix/bundle-token-vocabulary` |
| merge-base | `d304022ba9112afce32601d27cea29d969ae4d73` — `Merge pull request #597 from BigDawnGhost/chore/release-v1.11.0`（`2026-12-24T06:52:29Z`） |
| `origin/main` | `f85d2229c37d711279e8842bca492f32453d5e64`（与本地 `main`/HEAD 相同） |
| `upstream/main` | `5bca0663d300224e31d7bceb67ea2cf0edc4a812` |

说明：Fork 相对上游包含 1 个个人提交（README 更新），并非上游的完全镜像；本次未执行任何合并、rebase、pull 或 push 变更。

---

## 3. 本地仓库路径

- 路径：`E:\Opencode_project\Wenyi-Personal`
- Clone 命令：`git clone https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.git E:\Opencode_project\Wenyi-Personal`
- Clone 前检查：目标目录不存在；仓库 URL 来自 `gh repo view` / GitHub API 的唯一识别结果并经你确认。
- 克隆后状态：
  - 当前分支：`main`，`HEAD = f85d2229c37d711279e8842bca492f32453d5e64`
  - 本地 `main` 提交数：**1655**
  - 浅克隆：否（`git rev-parse --is-shallow-repository` → `false`）
  - 标签：65 个（随 Clone/Fetch upstream 获取）
  - 工作区：干净（`git status --porcelain` 为空）
  - `git fsck --no-progress --no-dangling`：exit 0，无输出
  - 工作区被跟踪文件：1404 个，约 14.16 MB；Git 对象包约 22.46 MiB
  - 已跟踪文件最大约 1.68 MB（`cl100k_base.tiktoken` 词表）

---

## 4. Remote 配置

### 4.1 `git remote -v`

```text
origin    https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.git (fetch)
origin    https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.git (push)
upstream  https://github.com/BigDawnGhost/wenyi.git (fetch)
upstream  no_push (push)
```

### 4.2 本地 `.git/config`（关键项）

```ini
[remote "origin"]
	url = https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.git
	fetch = +refs/heads/*:refs/remotes/origin/*
[branch "main"]
	remote = origin
	merge = refs/heads/main
[remote "upstream"]
	url = https://github.com/BigDawnGhost/wenyi.git
	fetch = +refs/heads/*:refs/remotes/upstream/*
	pushurl = no_push
[remote]
	pushDefault = origin
```

说明：

- `origin`：fetch 与 push 均指向个人 Fork，使用 HTTPS；凭据由 GCM 提供。
- `upstream`：fetch URL 为原始仓库；独立 push URL 设置为 `no_push`（非真实仓库路径），使任何对 upstream 的推送在 Git 解析远端阶段即失败，不会访问 GitHub 上游。
- `remote.pushDefault = origin`：即使未设置 tracking 的新分支，默认 push 目标也是 `origin`，不会落到 upstream。
- `branch.main.remote = origin`、`branch.main.merge = refs/heads/main`：`main` 仅追踪 `origin/main`；**不追踪 `upstream/main`**。
- 未添加任何带内嵌用户名/令牌的 Remote URL；`.git/config` 中无凭据。

### 4.3 推送能力验证记录（均为只读 dry-run，未实际推送）

| 检查 | 结果 |
| --- | --- |
| 刷新 GCM 凭据**之前**：`git push --dry-run origin main` | **失败**，exit 128：`remote: Permission to VANsMAN-BBS/Wenyi-LTSRefined.git denied to VANsMAN-BBS.` / `fatal: unable to access '...': The requested URL returned error: 403` |
| 原因定位 | GCM 中保存的是 fine-grained PAT；`gh api` 显示账号对 Fork 的角色为 ADMIN，但该 PAT 并无可写权限（API `/user` 无 OAuth scope 头；token 为 `github_pat_` 前缀，到期 2027-01-09） |
| 修复后：`git push --dry-run origin main` | **成功**，exit 0：`Everything up-to-date` |
| 未做的事 | 未执行真实 `git push`、未创建远端测试分支（当前无任何本提交需要推送的空分支） |

结论：`origin` 的 URL、认证与写权限链路已打通；真实执行 push 时由 GCM 的 `gho_` 凭据认证，账号 `VANsMAN-BBS` 对 Fork 具有 ADMIN/push 权限。

---

## 5. 分支结构

### 5.1 本地分支

```text
* main f85d2229 [origin/main] Update README.md
```

- 本地仅存在 `main` 一个分支；未提前创建任何 `feature/`、`fix/`、`refactor/`、`experiment/` 空分支。
- `main` 作为个人版本的长期稳定主线；跟踪 `origin/main`，**不自动追踪或合并 `upstream/main`**。

### 5.2 远端跟踪分支（`git branch -r` 摘要）

- 共 194 条远端跟踪引用：
  - `origin/HEAD -> origin/main`
  - `origin/main`（Fork 当前只有 `main` 一个分支）
  - `upstream/HEAD -> upstream/main`
  - `upstream/*` 分支共 192 个（来自 Fetch upstream）
- 示例：`upstream/main`、`upstream/feat/frontend-all-in-one`、`upstream/fix/bundle-token-vocabulary`、`upstream/chore/release-v1.11.0`、`upstream/refactor/wenyi-skill`、`upstream/dependabot/...` 等。
- 远端分支只作为只读的 remote-tracking refs 存在于本地，未创建对应的本地工作分支。

### 5.3 分支命名与维护约定（本次仅记录，不创建分支）

| 类型 | 前缀 | 示例 |
| --- | --- | --- |
| 长期稳定主线 | `main` | `main` |
| 功能开发 | `feature/` | `feature/<topic>` |
| Bug 修复 | `fix/` | `fix/<topic>` |
| 架构重构 | `refactor/` | `refactor/<topic>` |
| 实验性工作 | `experiment/` | `experiment/<topic>` |

- 同步上游时建议仅 `git fetch upstream` 后在临时分支/只读 diff 中审查，再决定 cherry-pick 或手动合入 `main`；不要设置 `main` 追踪 `upstream/main`，也不要直接 `git pull upstream main`。
- Fork 的 `main` 在 GitHub 上当前未启用分支保护（`protected=false`）；本地通过 `remote.pushDefault=origin` 与 upstream push URL 禁用进行约束。

---

## 6. 上游只读保护验证

配置：`remote.upstream.pushurl = no_push`（`.git/config` 中唯一改写的 upstream push 地址）。

以下验证均为 `--dry-run`，不会更改 GitHub 上任何内容：

| 命令 | exit code | 输出要点 | 结论 |
| --- | --- | --- | --- |
| `git push --dry-run upstream main` | 128 | `fatal: 'no_push' does not appear to be a git repository` / `fatal: Could not read from remote repository.` | 被拒绝 |
| `git push --dry-run upstream HEAD:refs/heads/readonly-guard-probe` | 128 | 同上 | 被拒绝 |
| `git push --dry-run upstream` | 128 | 同上 | 被拒绝 |

补充：

- `git fetch upstream` 正常成功（只读），获取了 upstream 的分支与标签；这正是“只允许 Fetch”的预期行为。
- 因为 push URL 是无效本地路径 `no_push`，Git 在解析远端时即拒绝，不会连接或写入 `BigDawnGhost/wenyi`。
- 未对 upstream 执行任何实际推送。

---

## 7. 安全检查结果

> 仅执行只读检查，未修改任何项目文件或 `.gitignore`。检查对象为当前克隆后的 Fork 内容（提交 `f85d2229`）。

### 7.1 凭据泄漏风险

| 检查项 | 结果 |
| --- | --- |
| `.git/config` 中 URL 内嵌凭据 / extraheader | 未发现；Remote 为纯 HTTPS URL，无 `http.extraheader`、无 `url.insteadOf` 注入 |
| `.git-credentials` / `.netrc` | 不存在 |
| 全局凭据存储 | GCM 使用 Windows 凭据管理器（`git:https://github.com`）；gh 使用系统 keyring；未写入仓库或明文文件 |
| 仓库内真实密钥/Token | 对 1404 个跟踪文件中的文本文件进行规则扫描（`github_pat_`、`ghp_/gho_`、`sk-`、`AKIA`、`AIza`、`xox*`、JWT、`BEGIN ... PRIVATE KEY`、带凭据 URL、通用 `api_key/secret/token/password = "..."`）：**未发现真实云密钥、GitHub token、私钥或生产凭据** |
| 高置信规则命中 | 仅 `url_with_creds` 16 处：全部为本地开发/测试用 PostgreSQL DSN（如 `postgresql://wenyi:wenyi@localhost:5432/wenyi`）或测试中的伪 URL（`https://user:pass@...`） |
| 通用字面量命中（88 处） | 76 处在测试目录、10 处在文档、2 处在桌面端（`build.rs` 的程序集 `publicKeyToken` 常量；`updates.rs` 的 `offline-test-token` 测试常量）；均为占位/测试数据，未见真实凭据 |
| 本次操作产生的临时敏感数据 | GCM/gh 授权用的临时日志与目录已清理；本报告不包含任何 token、一次性代码或密码明文 |

### 7.2 `.gitignore` 合理性

- 仓库 `.gitignore`（1761 字节）覆盖：
  - Python/JS/Rust 构建与缓存：`__pycache__/`、`*.pyc`、`.venv/`、`venv/`、`build/`、`dist/`、`node_modules/`、`.next/`、`.turbo/`、`/target/`、`*.tsbuildinfo` 等
  - 测试/覆盖率缓存：`.pytest_cache/`、`.ruff_cache/`、`.coverage`、`htmlcov/`、`.pytest-tmp/` 等
  - 环境文件：`.env`、`.env.local`
  - 本地数据/输出：`output/`、`data/`、`state/`、`*.db`、`local_references`、`.scratch/`、`/*.log` 规则等
  - 电子书/输入输出：`*.epub`、`*.pdf`、`*.mobi`、`*.azw3`、`*.fb2`、`*.wenyi` 等
- 判断：**合理且针对项目结构**；未修改。
- 提示（未修改）：仅忽略了 `.env` 与 `.env.local`，其它 `.env.*`（如 `.env.production`、`.env.development`）不在 `.gitignore` 中；`.env.example` 被正常跟踪。`.dockerignore` 已覆盖 `.env`、`.env.*`。后续如产生其它环境文件名，建议再评估是否增补规则。

### 7.3 敏感文件（`.env`、API Key、Token 等）

- 工作区内与敏感文件模式相关的文件仅有 `.env.example`：
  - API Key 项（`DEEPSEEK_API_KEY`、`OPENAI_API_KEY`、`OPENROUTER_API_KEY`、`GEMINI_API_KEY`、`ORCAROUTER_API_KEY`、`MINERU_API_KEY`、`WENYI_API_TOKEN`）**均为空值**；
  - `DATABASE_URL=postgresql://wenyi:wenyi@localhost:5432/wenyi` 为本地开发默认值，仅指向 `localhost`；`REDIS_URL` 无密码；
  - 不是真实密钥。
- 未发现实际的 `.env`、`.env.local`、私钥（`*.pem`、`*.key`、`id_rsa*` 等）、`.npmrc`、`.pypirc`、`*.p12`、keystore 等文件。
- `config.yaml` 中无 API Key；仅有 token 预算类数值配置。
- 源码中与凭据相关文件（`credentials.py`、`credentials.ts`、`routers/credentials.py`）是凭据管理实现代码，不是泄漏的密钥。

### 7.4 不应提交的缓存、构建产物与本地配置

- 未发现被跟踪的 `node_modules/`、`.venv/`、`venv/`、`__pycache__/`、`.pytest_cache/`、`dist/`、`build/`、`target/`、`.next/`、`.turbo/`、`coverage/`、`*.log`、`*.db`、`*.sqlite` 等产物。
- `git status --ignored --porcelain` 返回 0 条，说明当前克隆工作区没有额外未跟踪或被忽略的构建产物。
- 克隆后没有活动的 Git hook（`.git/hooks/` 仅默认 `.sample` 文件）。

### 7.5 Git LFS 需求

- `.gitattributes` 仅包含 `LICENSE` 与 `THIRD_PARTY_NOTICES.md` 的 `text eol=lf` 规则；无 `filter=lfs` 规则。
- `git lfs ls-files` 无输出；无 `.git/info/attributes`。
- 当前 **不需要 Git LFS**。Git LFS 3.8.1 虽已安装，但未启用。

### 7.6 大文件与异常文件

- 工作区被跟踪文件 ≥ 512 KB 的仅有 4 个：
  - `apps/desktop/icons/icon.icns`（约 770 KB）
  - `packages/ui/src/assets/wenyi-emblem.png`（约 609 KB）
  - `docs/images/wenyi-emblem.png`（约 609 KB）
  - `uv.lock`（约 516 KB）
- 全历史可达 blob 最大为 `packages/core/wenyi_core/text/vocabulary/cl100k_base.tiktoken`（1,681,126 字节）；其余主要为图标、图片、`uv.lock` 的多个历史版本。
- 无 > 5 MB 的跟踪文件，无 Git LFS 必要，也不存在接近 GitHub 100 MB 限制的异常文件。
- 仓库对象包约 22.46 MiB，对象数量与 65 个标签、上游 192 个分支的历史一致，无损坏（`git fsck` 通过）。

### 7.7 安全检查小结

- 未发现需要立即处理的凭据泄漏；无任何真实密钥被输出或写入报告。
- 需注意（提示级，均未改动）：
  1. `.gitignore` 只忽略 `.env` / `.env.local`，不含任意 `.env.*` 模式；
  2. 上游历史中包含测试/示例性质的字面量 token、本地 Postgres DSN，属正常测试数据，但后续新增测试时请避免写入真实密钥。

---

## 8. OpenCode Git 面板验证结果

### 8.1 当前运行实例的环境问题（已实测）

检查时（2026-12-25 本地时间）OpenCode 桌面端（PID 82120）与其后台服务（PID 73720）**都是在旧环境变量下启动的**：

- 两个进程的 PATH 均**不包含** `C:\Users\van\AppData\Local\Programs\Git\cmd`，也不包含 Git Credential Manager、GitHub CLI 或 `C:\msys64\usr\bin` 等注册表 PATH 中较新的条目。
- 父进程环境（通过只读读取 PEB 环境块确认）PATH 只有 22 项，无任何 Git 目录；`Gh`/`GCM` 也不在其 PATH 中。
- 这直接导致当前 OpenCode 服务端的 VCS 能力无法工作：通过 `opencode-cli.exe api GET` 调用服务端接口，对 `Wenyi-Personal`、`Translation_Audit`、`Proxmox...` 等已知 Git 仓库以及 `E:\Opencode_project` 均返回：

```json
{"location":{"directory":"E:\\Opencode_project\\Wenyi-Personal"},"data":{"branch":{}}}
```

  即服务端找不到/无法调用 `git`，所有仓库都被识别为“无分支信息”。

- 该问题**不是**本次 Clone/Remote 配置造成的，也不能靠修改仓库配置解决；需要让 OpenCode 桌面端及其后台服务在包含 Git 的新环境中重新启动（新进程会继承已更新的注册表 PATH）。
- 由于当前会话正运行在该后台服务中，本次**没有**重启桌面端或服务（重启会中断当前会话），因此当前运行实例的面板在重启前不能正常读取 Git 数据。

### 8.2 当前界面实际可见的 Git 相关面板

使用 OpenCode (Rune) 会话内置的 `rune.open_diff` 面板工具（`mode: "uncommitted"` 与 `mode: "branch"`）实际打开了侧边面板并对桌面窗口截图核对（截图仅为临时验证，已清理）：

- 右侧出现“OpenCode”与“审查”两个页签，当前显示“审查”面板；
- 面板顶部为变更范围下拉框（当前显示“**分支变更**”，另有未提交变更等范围，与 `open_diff` 的 `uncommitted` / `branch` 模式对应）与“筛选文件”输入框；
- 面板正文显示“没有已更改的文件。请使用‘打开文件…’浏览工作区。”——与当前工作区 `E:\Opencode_project` 不是 Git 仓库、以及服务端 PATH 无 Git 的现状一致；
- 桌面端界面**没有**名为“Git”或“Source Control”的独立面板；Git 相关入口是“审查/Changes”面板、Worktree 相关入口和分支选择器，而不是 VS Code 式的完整源代码管理面板。

### 8.3 同版本隔离实例验证（排除 PATH 影响）

为确认“在 Git 可用时同一版本 OpenCode 的 VCS 能力究竟如何”，使用同一 `opencode-cli.exe`（2.6.6）在 `127.0.0.1:29001` 启动了一个**隔离的临时实例**（独立 XDG data/state/config/cache 目录，PATH 前置 Git 目录），仅做只读 API 查询，随后已停止并删除临时目录：

| 调用（对 `E:\Opencode_project\Wenyi-Personal`） | 结果 |
| --- | --- |
| `GET /api/vcs` | `{"provider":"git","branch":{"current":"main","default":"main"}}` —— 识别为 Git 仓库、当前分支 `main` |
| `GET /api/vcs/status` | `[]` —— 工作区干净（无未提交修改） |
| `GET /api/vcs/branch?limit=15` | 返回包括 `upstream/main`、`upstream/feat/frontend-all-in-one`、`upstream/fix/bundle-token-vocabulary`、`main`、`origin/main`、`upstream/chore/release-v1.11.0`、`upstream/refactor/wenyi-skill` 等分支字符串 —— 本地与远端分支可见 |
| 对照：`GET /api/vcs` 对另一个已知仓库 | 也返回 provider=git；说明隔离实例的 Git 调用正常 |

同一实例的 OpenAPI（`GET /openapi.json`）显示与 Git/VCS 相关的全部服务端接口只有：

| 接口 | 说明（OpenAPI 描述） |
| --- | --- |
| `GET /api/vcs` | 当前分支与默认分支信息 |
| `GET /api/vcs/base` | 根据分支创建历史推断 review base；仅在当前位于默认分支时退回仓库默认值；无 base 时返回 null |
| `GET /api/vcs/status` | 列出工作副本中未提交的更改（文件、增删行数、状态） |
| `GET /api/vcs/branch` | 列出本地与远端分支（字符串数组，支持 search/limit） |
| `GET /api/vcs/diff` | `mode` 仅 `working`（HEAD→工作区）、`branch`（base merge-base→工作区）、`committed`（base merge-base→HEAD）；`base` 可选，用于覆盖比较基准 |
| `POST /api/vcs/init` | 初始化 Git/Hg 仓库（写操作） |
| `GET/POST/DELETE /api/worktree`、`POST /api/worktree/refresh` | Worktree 列表、创建、删除、刷新 |
| `GET /api/session/{sessionID}/diff` | 会话级 diff |

**不存在**提交历史/日志、remote 配置读取、fetch/pull/push、任意两个 ref 比较、按远端提交 SHA 查看 diff 或 checkout 远端 commit 的接口。

前端实现（同版本构建的 `app_bg.wasm`，已做只读字符串与字段核查）可见的 Git 相关文案/标识包括：

- “Open review”、“Track, review, and undo changes in this project”、“Create a Git repository”、“No Git”
- “No branch changes yet”、“No uncommitted changes yet”、“No changed files”、“Couldn't load changes”、“Loading changes”
- “Worktrees”、“New worktree”、“Delete worktree”、“Unable to verify git status”、“Unmerged changes will be lost”
- “No branch”、“Search branches”、“Worktree from {{branch}}”、“Local repository”
- 前端调用路径包括 `/api/vcs`、`/api/vcs/branch`、`/api/vcs/diff?mode=working&context=0`、`/api/worktree`、`/api/worktree/refresh`

（`rune.open_diff` 工具本身支持 `uncommitted | branch | turn` 三种范围；其中 `turn` 是会话轮次 diff，不是提交历史。）

### 8.4 逐项能力矩阵

> 下表“面板能力”按重启后 Git 可用的同版本 OpenCode 2.6.6 原生能力判断；“当前运行实例”一列反映本次实测时的实际可用性。

| # | 验证项 | 当前运行实例（重启前） | 原生面板能力（重启后，同版本） | 依据 / 说明 |
| --- | --- | --- | --- | --- |
| 1 | 能否识别本地仓库 | 否（服务端判为无分支信息） | **支持** | `/api/vcs` 返回 `provider=git`；Changes 面板可加载仓库变更；UI 有 “Create a Git repository / No Git” 分支。依赖 PATH 中有 `git` |
| 2 | 能否识别当前分支 | 否（返回 `branch: {}`） | **支持** | `/api/vcs` 返回 `branch.current="main"`、`default="main"`；Worktree/分支选择器也显示分支；当前 `main` |
| 3 | 能否显示工作区状态 | 否（所有仓库均返回空数据，无法区分干净/有改动） | **支持** | `/api/vcs/status` 返回未提交变更列表（文件、增/删行、状态），`/api/vcs/diff?mode=working` 提供 diff；Changes 面板有“未提交/分支变更”范围与文件计数 |
| 4 | 能否读取本地提交历史 | 否 | **不支持** | 无 `/api/vcs/log` 或等价接口；无 commit 列表/逐提交历史 UI 文案；diff 仅按 `working/branch/committed` 范围显示相对 base 的差异，不是提交历史浏览器。需用终端 `git log` 等 |
| 5 | 能否识别 `origin` 和 `upstream` | 否 | **不支持（作为 remote 配置识别）** | 无 remote 列表/URL 读取端点或 UI 文案；`/api/vcs/branch` 只返回带 `origin/`、`upstream/` 前缀的分支字符串，可间接看到远端跟踪命名空间，但不能查看/管理 remote 配置、URL 或 push 规则 |
| 6 | 能否查看远端分支 | 否（接口返回空数组） | **部分支持** | 隔离实例 `/api/vcs/branch` 返回 `upstream/main`、`origin/main` 及大量 `upstream/*`；前端有分支搜索选择器（“Search branches”、“Worktree from {{branch}}”），主要用于选择 Worktree 起点分支；没有独立的远端分支浏览/管理面板 |
| 7 | 能否对比两个指定分支 | 否 | **不支持任意两分支对比（仅部分）** | `/api/vcs/diff` 仅支持 `base`（单个 merge-base 覆盖）到 working/HEAD 的比较，或 working 相对 HEAD；无“选择任意 A 分支与 B 分支”的 UI/端点；Changes 面板的“分支变更”使用推断的默认 base，并可由服务端按名为“base”的参数覆盖，但前端并非通用分支比较器。需用 `git diff A...B` |
| 8 | 能否查看尚未 Checkout 的远端提交 Diff | 否 | **不支持** | 无 fetch/checkout 远端分支或按提交 SHA 查看 diff 的接口/ UI；`/api/vcs/diff` 不能以任意远端 commit 为对象；远端分支只能作为新建 Worktree 的起点（会实际创建 Worktree/checkout，而不是“未 Checkout 直接查看 diff”）。需在终端用 `git fetch` + `git show`/`git diff` 查看 |

结论：原生面板实际是 **Changes/审查 + Worktree/分支选择** 能力，不是完整的 Git Source Control 面板；8 项中 3 项完整支持（本地仓库、当前分支、工作区状态），1 项部分支持（远端分支列表），4 项不支持/仅部分（提交历史、origin/upstream 识别、任意两分支对比、未 Checkout 远端提交 Diff）。

### 8.5 插件评估

- `~/.config/opencode/` 仅有 `opencode.json`（其中只配置了本地 MCP `rea`）与 `service.json`；不存在 `plugin/`、`plugins/` 或 `plugins.json`，未安装任何插件。
- 因此“GitHub Panel”等兼容插件未安装、未配置、也**未做功能性验证**；本次没有修改 OpenCode 全局配置或安装任何插件。
- 如后续需要更完整的 Git 面板，建议先明确具体插件与来源，经你确认后再单独评估安装；在此之前继续使用 `git` 终端命令或外部 GUI（VS Code、GitHub Desktop 等）更可靠。

### 8.6 OpenCode 面板最终判定

- **当前运行实例**：面板界面本身可打开（Changes/审查侧栏正常出现），但 Git 数据不可用（PATH 过期）；本次未重启应用，因此当前实例的仓库/分支/状态展示**未通过实时验证**，列为待重启后复验项。
- **软件能力**：已在同版本隔离实例 + 静态实现 + OpenAPI 层面完成验证；缺失能力已如实记录，不伪造为支持。

---

## 9. 尚未解决的问题

1. **当前 OpenCode 实例的过期 PATH**：桌面端与后台服务（验证时 PID 82120 / 73720）启动时的 PATH 不含 Git、gh、GCM，导致：
   - 当前运行实例的原生 Changes/审查面板与 Worktree/VCS 接口无法检测任何 Git 仓库（对所有仓库返回空分支信息）；
   - 当前实例内使用终端/子进程时可能同样找不到 `git`、`gh`。
   - 解决方式：在本任务会话结束后**完全重启 OpenCode 桌面端及其后台服务**（新进程将继承更新后的注册表 PATH），然后复验；本次不重启是因为会中断当前会话。
2. **OpenCode 原生面板功能缺口（产品能力限制，非配置错误）**：
   - 不能查看本地提交历史（提交列表/逐提交日志）；
   - 不能识别/管理 `origin`、`upstream` 等 remote 配置；
   - 不能对比任意两个指定分支（仅当前分支相对 base / working）；
   - 不能查看尚未 Checkout 的远端提交 Diff；
   - 远端分支仅在分支选择/Worktree 创建场景下可见，非专门的远端分支浏览器。
3. **OpenCode 当前实例的原生面板功能未能在重启后实测**：仅通过同版本隔离实例与静态/API 证据验证了重启后的预期能力。
4. **GitHub CLI 与 GCM 的凭据状态**：
   - GCM 中现为 `gho_` OAuth 凭据（scopes：`gist`、`repo`、`workflow`；API 未返回到期时间）；gh 自身为可自动刷新的短期 token（验证时约 8 小时到期，refresh token 至 2027-06-24）；均为正常状态，但 gh token 依赖后台自动刷新机制，若长期未使用/刷新失败需重新 `gh auth login`。
   - 初始的 fine-grained PAT 已被替换（不再存于 GCM）；如你还有其它地方在使用该旧 PAT，与本环境无关。
5. **上游已分叉且未合并**：`main` 领先 1 个提交、落后 `upstream/main` 2 个提交；本次未做任何同步/合并，上游独有提交需后续人工审阅决定是否引入。
6. **`.gitignore` 的轻微提示**：未覆盖任意 `.env.*`（仅 `.env`、`.env.local`）；本次按要求只检查不修改。
7. **插件未评估**：GitHub Panel 等兼容插件尚未安装/验证，需要你另行确认。

---

## 10. 后续建议

1. **完成本任务后重启 OpenCode 并复验面板**
   - 先保存/结束本会话；完全退出 OpenCode（注意当前设置 `closeToTray=true`、`keepServiceRunning=true`，仅关闭窗口可能不会重启后台服务；请从托盘退出或确认后台 `opencode-cli` 服务停止）。
   - 如退出桌面端后后台服务仍在，可在**新开的 PowerShell 窗口**中运行（新窗口 PATH 会包含 Git 与 GitHub CLI）：
     ```powershell
     & "C:\Users\van\AppData\Roaming\rune-opencode.stable\cli\2.6.6-x64-f91d737a6ff1\opencode-cli.exe" service restart
     ```
     或直接重启电脑。随后重新打开 OpenCode，并打开项目文件夹 `E:\Opencode_project\Wenyi-Personal`。
   - 复验点：Changes/审查面板能显示 `main` 与工作区状态（干净）；`git`、`gh`、`git lfs` 在 OpenCode 终端可直接调用；可选新建一个测试文件查看未提交 diff，再撤销（仅在工作区测试，不要提交无关文件）。
2. **日常分支工作流**
   - 功能分支：`git switch -c feature/<name>`；Bug 修复：`git switch -c fix/<name>`；重构：`git switch -c refactor/<name>`；实验：`git switch -c experiment/<name>`。
   - 首次推送新分支：`git push -u origin <branch>`（`remote.pushDefault=origin`）。
   - 合并回个人 `main` 前先审查；本仓库以 GPL-3.0 发布，注意衍生版本许可证义务。
3. **审查与同步上游（只读优先）**
   - 定期只读查看：`git fetch upstream`（仅 fetch）；`git log --oneline main..upstream/main`；`git diff main...upstream/main`。
   - 需要引入上游改动时，在临时分支（如 `experiment/upstream-review-<date>`）或本地审阅后 `git cherry-pick`/手动合并，不设置 `main` 自动追踪 `upstream/main`，不直接 `git pull upstream main`。
   - 保持 `remote.upstream.pushurl=no_push`；不要执行 `git remote set-url --push upstream ...` 指向真实地址。
4. **提交前安全检查**
   - 永不提交 `deploy/.env`、`.env`、真实 API Key；仅提交 `.env.example` 的空占位。
   - 如产生其他 `.env.*` 文件，可考虑本地/仓库级 `.gitignore` 增补（需另行确认修改项目文件）；提交前用 `git status`、`git diff --cached` 复核。
5. **OpenCode 面板能力缺口的使用替代**
   - 提交历史：`git log --oneline --graph --decorate -20`、`git show <sha>`；
   - remote 与远端分支：`git remote -v`、`git branch -r`、`gh repo view`；
   - 任意两分支对比：`git diff branchA...branchB`、`git log branchA..branchB`；
   - 未 Checkout 远端提交 Diff：`git fetch origin`（或 upstream，只读）后 `git show <remote>/<branch>` / `git diff base...<remote>/<branch>`（不要随意 checkout 或合并）；或使用 `gh api` / GitHub 网页 Compare。
   - 若需要图形化 Source Control，优先使用 VS Code / GitHub Desktop 等成熟工具；OpenCode 兼容插件需另行确认后评估。
6. **Git LFS 与体积**
   - 当前无需 LFS；若未来引入超过约 50 MB 的二进制资源（音频、模型、字体、电子书等），请在首次提交前启用 LFS 并更新 `.gitattributes`（需另行授权）。
7. **可选加固**
   - 可在 GitHub Fork 的 `main` 上启用分支保护，防止误 force push；
   - 如希望额外的本地防线，可自行添加 `.git/hooks/pre-push` 检测 `upstream`，但当前 push URL 禁用已足够满足要求；
   - 如需更严格的凭据隔离，可把 gh/GCM token 的有效期与权限收敛到最小集（当前 GCM scope 含 `workflow`、`gist`，为 GCM 默认请求范围）。

---

## 附录 A：关键命令输出原文汇总

### A.1 `git branch -vv`

```text
* main f85d2229 [origin/main] Update README.md
```

### A.2 `git status`

```text
On branch main
Your branch is up to date with 'origin/main'.

nothing to commit, working tree clean
```

### A.3 `git log --oneline -10`

```text
f85d2229 Update README.md
d304022b Merge pull request #597 from BigDawnGhost/chore/release-v1.11.0
9fc62082 chore(release): prepare v1.11.0 changelog
fed59b79 docs(readme): send agents to the skill repository
88ccc39a Merge pull request #595 from BigDawnGhost/refactor/wenyi-skill
d237517f docs(configuration): show one model for every operation
3e181b8d feat(cli): read API keys from a .env file beside the configuration
cad08c74 fix(sdk): list workspaces by the id and revision that open them
c1da91b8 refactor(cli): move the agent skill to its own repository
a83b8b4b Merge pull request #578 from BigDawnGhost/feat/agent-glossary-workspaces
```

### A.4 `git branch -r`（计数与示例）

```text
remote branch refs total: 194
  origin/HEAD -> origin/main
  origin/main
  upstream/HEAD -> upstream/main
  upstream/chore/deduplicate-regression-coverage
  upstream/chore/deduplicate-translation-tests
  upstream/chore/dependabot-monthly
  upstream/chore/dependency-upgrade-2026-12
  upstream/chore/dependency-upgrade-batch
  upstream/chore/main-trunk-development
  upstream/chore/node-26-lts
  upstream/chore/release-v1.10.0
  upstream/chore/release-v1.11.0
  upstream/chore/release-v1.8.0
  upstream/chore/release-v1.8.1
  ...（其余为 upstream/*，共 192 个 upstream 分支）
```

### A.5 分叉关系

```text
$ git rev-list --left-right --count upstream/main...main
2	1
$ git merge-base upstream/main main
d304022ba9112afce32601d27cea29d969ae4d73
$ git log --oneline main..upstream/main
5bca0663 Merge pull request #599 from BigDawnGhost/fix/bundle-token-vocabulary
f0f8ca59 fix(core): bundle the tokenizer vocabulary
$ git log --oneline upstream/main..main
f85d2229 Update README.md
```

### A.6 上游保护与 origin 推送测试

```text
$ git push --dry-run upstream main
fatal: 'no_push' does not appear to be a git repository
fatal: Could not read from remote repository.
...
exit=128

$ git push --dry-run upstream HEAD:refs/heads/readonly-guard-probe
fatal: 'no_push' does not appear to be a git repository
...
exit=128

$ git push --dry-run origin main          # GCM 刷新前（旧 fine-grained PAT）
remote: Permission to VANsMAN-BBS/Wenyi-LTSRefined.git denied to VANsMAN-BBS.
fatal: unable to access 'https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.git/': The requested URL returned error: 403
exit=128

$ git push --dry-run origin main          # GCM 刷新后（OAuth 凭据）
Everything up-to-date
exit=0
```

### A.7 `gh auth status`（最终）

```text
github.com
  ✓ Logged in to github.com account VANsMAN-BBS (keyring)
  - Active account: true
  - Git operations protocol: https
  - Token: gho_************************************
  - Expiring token that gh refreshes automatically
  - Token expires: 2026-12-25T06:50:51Z (in about 8 hours)
  - Refresh token expires: 2027-06-24T22:50:51Z (in about 6 months)
  - Token scopes: 'gist', 'read:org', 'repo'
```

---

## 附录 B：执行的写操作与未执行的敏感操作清单

已执行（均在本任务授权范围内）：

- `winget install --id GitHub.cli`（经你明确授权）
- `gh auth login --with-token`（使用 GCM 旧 PAT）→ 后续因 scope 不足，经你授权完成 `gh auth login --web` 设备码登录（最终 gh 持有自己的 OAuth 凭据）
- GCM 凭据刷新：`git credential-manager github login --browser --no-ui --force`（经你明确授权并完成浏览器授权；替换了 Windows 凭据管理器中 `git:https://github.com` 的旧 PAT）
- `git clone https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.git E:\Opencode_project\Wenyi-Personal`
- `git remote add upstream https://github.com/BigDawnGhost/wenyi.git`
- `git remote set-url --push upstream no_push`
- `git config remote.pushDefault origin`
- `git fetch upstream`（只读，获取分支与标签）
- 只读查询：`git status`、`git branch -vv`、`git branch -r`、`git log`、`git remote -v`、`git config --list`、`git fsck`、`git lfs ls-files`、`git rev-list` 等
- 只读 `--dry-run` 推送测试：origin（成功）、upstream（均被拒绝）
- 临时隔离 OpenCode 实例（端口 29001、独立临时目录）仅用于只读 API 验证，验证后已停止并删除
- 在 `E:\Opencode_project\reports\` 生成本报告

未执行（受限制或未授权）：

- `git reset --hard`、`git clean`、`git push --force`、`git push --mirror`、`git rebase`、`git merge`、`git pull`、`git branch -D`
- 任何真实 `git push`（仅 `--dry-run`）
- 删除任何远端仓库/分支、修改 GitHub 仓库可见性、修改上游仓库
- 修改 Wenyi 业务代码、依赖、项目配置、`.gitignore` 或任何工作区文件
- 修改 OpenCode 全局配置或安装插件
- 重启当前 OpenCode 桌面端/后台服务（会中断当前会话）
- 向 upstream 执行任何写操作或向 origin 写入测试分支
