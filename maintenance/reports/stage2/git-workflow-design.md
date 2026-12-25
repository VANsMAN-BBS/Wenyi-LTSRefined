# Wenyi Personal 本地 Git 独立化与长期分支/版本工作流设计

- 设计日期：2026-12-25（本地时间）
- 适用仓库：`E:\Opencode_project\Wenyi-Personal`（远端 `origin = https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.git`）
- 本阶段状态：**方案规划完成，待授权执行**；本文件所述 Git 变更**均未执行**
- 结论等级（本项）：**PASS_WITH_REVIEW**（方案与影响已核实；写操作等待你批准）

> 本文只规划 **本地 Git Remote 解耦** 与个人分支/版本规范；**不包含** GitHub Fork Network 解耦（见 `github-independence-audit.md`）。两者相互独立，不能互相替代。

---

## 1. 目标与约束

1. 个人版本正式定位为独立演进分支：**不再以追踪、同步或合并 `BigDawnGhost/wenyi` 主线为开发目标**。
2. `origin` 保留为唯一远端；`upstream` 不再参与日常工作流。
3. 移除不再需要的 `upstream` Remote 及远端跟踪引用；**保留本地 `main`、全部已提交历史、标签对象与工作区文件**。
4. `main` 作为个人稳定主线；不默认与其它远端或上游分支自动整合。
5. 建立清晰的功能 / 修复 / 重构 / 实验分支策略与版本 Tag 规则。
6. 不重写历史、不做 `git reset --hard` / `git clean` / `git rebase` / `git merge` / `git pull` / `git push --force` / `git push --mirror` / `git branch -D` 等操作；不修改业务代码。
7. 本阶段“先报告具体操作和预期影响，不提前执行尚未获批的破坏性操作”。

---

## 2. 现状事实（2026-12-25 实测）

| 项目 | 当前值 |
| --- | --- |
| 本地 `HEAD` / 分支 | `f85d2229c37d711279e8842bca492f32453d5e64` / `main` |
| 本地分支列表 | 仅 `main`（`branch.main.remote=origin`，`branch.main.merge=refs/heads/main`） |
| `git remote -v` | `origin`：fetch/push `https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.git`；`upstream`：fetch `https://github.com/BigDawnGhost/wenyi.git`，push `no_push` |
| `remote.pushDefault` | `origin` |
| `refs/remotes/origin` | 2 条：`origin/HEAD -> origin/main`、`origin/main` |
| `refs/remotes/upstream` | 192 条引用：`upstream/HEAD -> upstream/main` + 191 个上游分支（`192 = HEAD + 191`）；`git branch -r` 共 194 行 |
| 本地标签 | **65 个**：`v0.1.0`、`v0.1.1`、`v0.2.0` … `v1.10.0`、`v1.11.0`（PE P 440/SemVer 形式）；全部已并入 `main`；`git tag --no-merged main` 为空 |
| 标签来源 | 克隆 Fork（当时无标签）后 `git fetch upstream` 获取；GitHub Fork API `tags=0`、`releases=0`，即标签尚未推到 `origin` |
| 当前版本推导 | `git describe --tags --long` → `v1.11.0-1-gf85d2229`（`v1.11.0` 指向 `d304022b`，`main` 多 1 个 README 提交） |
| 仅上游引用可达的提交 | 24 个（`git rev-list --count --all ^main ^refs/remotes/origin/main` = 24；位于其它上游分支） |
| 全部 refs 可达提交 | 1679 个（`main` 自身 1655 个） |
| 工作区 | 干净（`git status --porcelain` 为空）；无 stash；仅有主 worktree |
| 本地 `.git` 体积 | 约 22.92 MB（226 个文件） |

架构约束（来自项目现有测试与配置）：

- 公开版本由 `hatch-vcs` / `setuptools-scm` 从 Git 标签推导（`packages/core/pyproject.toml:46-49` 等；`scripts/release/release_version.py` 使用 `get_version(root)` 并校验标签）；
- `scripts/release/release_version.py:24-52` 只接受 `MAJOR.MINOR.PATCH` + 可选 `a/b/rc`；拒绝 epoch、post release、local/dev 标签与超过 `255.255.65535` 的数值；
- 上游 `CONTRIBUTING.md:21-35` 使用 `feat/*`、`fix/*`、`docs/*`、`chore/*` 分支；个人版本将采用下面第 5 节的独立前缀规范（以 Stage 1 已确定的 `feature/`、`fix/`、`refactor/`、`experiment/` 为准）。

---

## 3. 本地 Git 独立化方案（待授权，不提前执行）

### 3.1 变更总览

| 步骤 | 操作 | 性质 | 是否可逆 | 影响范围 |
| --- | --- | --- | --- | --- |
| G0 | 只读记录当前状态 + 仓库外备份（如 `git bundle`） | 备份 | 是 | 无仓库变更 |
| G1 | `git remote remove upstream` | 本地 Git 配置/引用变更 | 可逆（重新 `git remote add` + `fetch` 即可恢复引用） | `.git/config` 中 3 个 `remote.upstream.*` 键；`refs/remotes/upstream/*` 192 条 |
| G2 | 设置本地防误合并保护：`git config --local pull.ff only`、确认 `remote.pushDefault=origin`、`fetch.prune=true` | 本地 Git 配置 | 是（unset/改回） | 仅 `.git/config` |
| G3 | 标签策略：保留 65 个上游历史标签（推荐）或经二次授权清理 | 标签 ref | 保留=无变更；清理=可恢复（重新 fetch） | `refs/tags/*` |
| G4 | 只读验证（remote/branch/ref/log/status/版本推导） | 只读 | — | 无 |
| G5 | 推送到 `origin`（含标签/分支） | 远端写操作 | 分支推送可回滚；标签不可移动 | **本阶段不执行**；后续按发布流程单独确认 |

> **未执行声明**：截至本报告，G1–G3、G5 均未执行；仓库状态与 Stage 1 结束时一致（`main` 干净，`upstream` 仍在）。

### 3.2 G0：执行前快照与备份（建议）

```powershell
# 仅记录（只读）
git -C E:\Opencode_project\Wenyi-Personal remote -v
git -C E:\Opencode_project\Wenyi-Personal branch -vv
git -C E:\Opencode_project\Wenyi-Personal for-each-ref --format="%(refname) %(objectname)" > <仓库外>\refs-before.txt
git -C E:\Opencode_project\Wenyi-Personal tag --list --sort=version:refname > <仓库外>\tags-before.txt

# 备份（写出到仓库外，不在工作区产生未跟踪文件）
git -C E:\Opencode_project\Wenyi-Personal bundle create E:\Opencode_project\backups\wenyi-personal-pre-independent-20261225.bundle --all
```

- 预期：bundle 约 20+ MB，包含全部 refs 与对象；即使本地 `.git` 出错也可恢复。
- 风险：`git bundle create --all` 仅写备份文件，不改仓库；需确保备份目录（如 `E:\Opencode_project\backups\`）不是 Git 仓库工作区；不把备份提交到仓库。

### 3.3 G1：移除 `upstream` Remote（核心步骤）

**计划命令（获批后执行）**

```powershell
git -C E:\Opencode_project\Wenyi-Personal remote remove upstream
```

**预期具体变化**

| 对象 | 变更前 | 变更后 |
| --- | --- | --- |
| `.git/config` 的 `remote.upstream.url` / `fetch` / `pushurl` | 3 个键均存在 | 随 remote 整体移除 |
| `refs/remotes/upstream/*` | 192 条（HEAD + 191 分支） | 全部移除（0 条） |
| `git remote -v` | origin 2 行 + upstream 2 行 | 仅 origin 的 fetch/push 2 行 |
| `git branch -r` | 194 行（origin 2 + upstream 192） | 2 行：`origin/HEAD -> origin/main`、`origin/main` |
| 本地 `main` / `HEAD` / SHA | `main` @ `f85d2229`，追踪 `origin/main` | **不变** |
| 本地 65 个标签 | 存在（全部并入 `main`） | **保留，不受 `remote remove` 影响**（标签不属于 remote-tracking refs） |
| 仅上游分支可达的 24 个提交 | 通过 `refs/remotes/upstream/*` 可达 | 从 refs 不可达；对象仍在对象库中（未执行 gc/prune，不删除）；不影响 `main` 的 1655 个提交 |
| `remote.pushDefault` | `origin` | 不变 |
| GitHub 端仓库 | Fork（`fork=true`） | **不变**（本地操作不会改变 GitHub Fork 关系；见 `github-independence-audit.md`） |
| 工作区文件 | 干净 | 不变（`git status` 仍干净） |

**说明**

- `git remote remove upstream` 仅移除本地配置与远端跟踪引用，不访问网络、不删除 `main` 的提交、不修改工作区；它**不**删除标签，也**不**清理对象库。
- 该步骤是可逆的：如需恢复只读参考，可执行 `git remote add upstream https://github.com/BigDawnGhost/wenyi.git` 后重新 `git fetch upstream`（需要网络/认证）。
- 若你不希望一次性移除全部上游引用，替代方案是仅禁用自动 fetch：`git config --local remote.upstream.skipDefaultUpdate true` 并保留引用；但不符合“`origin` 保留为唯一远端、移除不再需要的 upstream Remote”的目标，故不推荐。

### 3.4 G2：防自动整合的本地保护配置（建议一并执行）

```powershell
# 让本地 main 的 pull 只允许 fast-forward，避免无意产生 merge commit / 自动整合
git -C E:\Opencode_project\Wenyi-Personal config --local pull.ff only
# 显式声明默认推送目标（当前已是 origin，幂等）
git -C E:\Opencode_project\Wenyi-Personal config --local remote.pushDefault origin
# 拉取 origin 时清理已删除的远端跟踪分支
git -C E:\Opencode_project\Wenyi-Personal config --local fetch.prune true
# 如需更明确：仅推送当前分支到同名远端分支
git -C E:\Opencode_project\Wenyi-Personal config --local push.default simple
```

| 配置 | 作用 | 风险/取舍 |
| --- | --- | --- |
| `pull.ff only` | `git pull` 遇到分叉时直接失败，要求你显式选择 merge/rebase；防止“自动合并”个人 `main` | 个人若习惯直接 `git pull` 合并 `origin/main` 会报错，需要改用 `git merge --ff-only` 或 PR 合并；正符合“禁止默认自动整合” |
| `remote.pushDefault origin` | 所有未单独配置的新分支默认推送到 `origin`（唯一远端） | 无（已有） |
| `fetch.prune true` | 删除 origin 上已删除分支的本地跟踪引用，保持 `branch -r` 干净 | 低 |
| `push.default simple` | 新分支默认推送到同名分支；避免 `matching` 批量推送 | 低 |
| `remote.upstream.*` | 已由 G1 移除 | — |

> 是否设置 `pull.ff only` 属于个人工作习惯；如你偏好本地手动 merge 提交，可以不加，但“`origin` 为唯一远端 + 不配置 upstream 跟踪”已从结构上禁止上游自动整合。待你确认是否纳入 G2。

### 3.5 G3：标签处理方案（上游历史标签 vs 个人版本标签）

当前本地 65 个标签全部来自上游且全部已并入 `main`；GitHub origin 上为 0 个标签。两种方案：

| 方案 | 操作 | 优点 | 缺点 | 建议 |
| --- | --- | --- | --- | --- |
| **T1（推荐）保留上游标签作为历史来源** | 不删标签；文档声明这 65 个 `v0.1.0`–`v1.11.0` 为上游历史标签；**不批量推送**到 origin；个人首个版本使用更高版本标签（建议 `v2.0.0`） | 保留完整历史溯源；`hatch-vcs` 继续能解析最近标签；零风险；可随时清理 | 本地标签列表仍含上游版本号，需靠版本号（v2+）或文档区分 | **推荐**（默认） |
| T2 清理上游标签 | 记录列表后 `git tag -d <tags...>`（65 个） | 标签命名空间最干净 | 删除 refs 需额外授权；需重新 fetch 才能恢复；无实际版本收益（`hatch-vcs` 需新标签） | 仅当你明确要求时执行 |

- 明确不做：`git push --tags` 或 `git push --follow-tags` 批量推送上游标签；推送单个个人标签由发布流程显式执行（`git push origin v2.0.0`）。
- 说明：`hatch-vcs` 默认会读取仓库中所有可达标签（包括上游标签）。保留 T1 时，`main` 上的未打标提交会得到 `v1.11.0+N.g<hash>` 开发版本；打下 `v2.0.0` 标签后变为 `2.0.0`，满足版本连续性与独立性。

### 3.6 G4：执行后验证清单（预期输出）

```text
git remote -v
origin  https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.git (fetch)
origin  https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.git (push)

git branch -vv
* main f85d2229 [origin/main] Update README.md

git branch -r
  origin/HEAD -> origin/main
  origin/main

git status --short --branch
## main...origin/main

git log --oneline -3
f85d2229 Update README.md
d304022b Merge pull request #597 from BigDawnGhost/chore/release-v1.11.0
9fc62082 chore(release): prepare v1.11.0 changelog

git tag --list | measure  → 65 个（T1）
git describe --tags --long → v1.11.0-1-gf85d2229
git config --local --get-regexp '^(remote\.|branch\.|pull\.|fetch\.|push\.)' → 仅 origin / main / 上述保护配置
git fsck --no-progress → 无错误
```

回滚方式：`git remote add upstream https://github.com/BigDawnGhost/wenyi.git`、`git remote set-url --push upstream no_push`、`git fetch upstream` 即恢复 fetch refs（需网络）。如果仅想撤销保护配置：逐项 `git config --local --unset <key>`。

---

## 4. 独立后的远端模型

```text
个人工作区 (E:\Opencode_project\Wenyi-Personal)
        │ push/fetch（唯一）
        ▼
origin = https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.git
        │ （GitHub 独立仓库，脱离 Fork Network 后不再关联上游）
        ✕  不再配置 upstream remote / 不自动 fetch 上游
```

- **唯一远端**：`origin`。所有分支（`main`、`feature/*`、`fix/*`、`refactor/*`、`experiment/*`）都只 push 到 `origin`。
- **不再有 upstream Remote**：本地配置层面即无法 `git fetch upstream` / `git pull upstream`；`git branch -r` 只有 `origin/*`。
- **上游代码仅作为外部参考资料**：如确需查看上游最新变化，使用只读的 GitHub API / 网页（如 `gh api repos/BigDawnGhost/wenyi/commits?sha=main` 或浏览器查看），或在本仓库之外的临时目录临时 clone；不默认写回个人仓库，也不配置为 remote。任何上游代码进入个人仓库都必须走“审阅 → 新分支/PR → 测试 → 显式合并”的流程，并遵守 GPL-3.0。
- **不自动整合**：不配置 `branch.main.remote=upstream`；不设置自动合并/自动 sync；`main` 只接受经审阅的 PR/显式合并；`pull.ff only` 阻止意外 merge commit（如纳入 G2）。

---

## 5. 分支策略（个人版）

### 5.1 长期分支与短期分支

| 类型 | 命名 | 生命周期 | 说明 |
| --- | --- | --- | --- |
| 稳定主线 | `main` | 长期 | 唯一长期分支；个人稳定版本；始终保持可构建、可测试、可发布（至少满足当前最低验证门槛） |
| 功能开发 | `feature/<slug>` | 短期 | 新能力；对应 Stage 1 规定前缀 |
| Bug 修复 | `fix/<slug>` | 短期 | 修复缺陷；从最新 `main` 开出 |
| 架构重构 | `refactor/<slug>` | 短期 | 行为保持的内部重构（Large-scale 重构可拆分为多个连续 refactor PR） |
| 实验性工作 | `experiment/<slug>` | 短期/可弃 | 原型、技术选型、性能实验；默认不直接合并；若验证成功，重做为 `feature/` 或 `refactor/` 分支合入 |
| 辅助（可选） | `docs/<slug>`、`chore/<slug>` | 短期 | 仅文档/维护/依赖治理，不改变产品行为；为保持简单可不建辅助前缀而并入 `chore/` |

- 命名规则：全小写、连字符分隔（kebab-case）、语义清晰、不含空格/中文/人名，建议 `feature/glossary-import-export`、`fix/review-checkpoint-resume`；长度控制在 ≤ 50 字符；可附带议题编号（如 `fix/123-checkpoint-race`）。
- 不建立 `develop`、`dev`、`webui`、`release`、`hotfix` 等长期分支；如未来确需维护旧版本补丁，再单独批准 `release/x.y` 临时分支策略。
- 一个分支只做一件事；从最新 `origin/main` 开出；尽快（建议 ≤ 数天）通过 PR 合并；合并后删除远端/本地分支（`git branch -d`；仅在已合并时使用，避免 `-D`）。
- 不直接向 `main` 提交（除经明确批准的极小型元数据/发布提交外）；个人仓库同样建议通过 PR 留下审阅记录（自己的 PR 也可启用 CI/ diff 审阅）；Agent 产出的改动必须走分支与审阅流程（见 `maintenance-system-design.md`）。

### 5.2 合并方式

| 分支类型 | 默认合并方式 | 说明 |
| --- | --- | --- |
| `feature/*`、`fix/*` | **Squash merge** 到 `main`（PR）；或本地 `git merge --squash` 后单独 commit | 保持 `main` 线性、易于回滚与 `git bisect`；分支内细碎提交保留在 PR 记录中（CI 历史/PR 页面） |
| `refactor/*` | 默认 Squash；若为多步可审阅的连续重构且需要保留中间提交，使用 **merge commit**（`--no-ff`）需在 PR 说明理由 | 保证 `main` 行为在每个落点可验证 |
| `experiment/*` | 不直接合并 | 验证成功后新建 `feature/` 或 `refactor/` 分支；`experiment` 分支可关闭/删除 |
| 发布提交（版本号/CHANGELOG） | 小提交直接 PR 或随 release PR 合并 | 随后打 annotated tag |

- 合并前必须满足：基于最新 `origin/main` 重新验证相关测试；完整 diff 审阅（而非只看最后一次 commit）；无未审查的密钥/临时文件；架构边界测试按需通过。具体命令与门禁见 `maintenance-system-design.md`。
- 禁止对已推送分支 force push；禁止改写 `main` 历史；PR 合并默认要求线性/无冲突；如个人分支需要同步最新 `main`，优先本地 `git merge origin/main` 到分支（不 rebase 已推送分支，避免 force push）；rebase 仅限尚未推送的纯本地分支且需谨慎。
- 合并后清理：`git switch main`、`git pull --ff-only`（个人 `main` 只 fast-forward）、`git branch -d <branch>`、`git push origin --delete <branch>`（仅删除已合并分支，远端删除需单独确认）。

### 5.3 分支保护（GitHub 端，后续独立化后可考虑）

当前 Fork 的 `main` 未受保护、无 rulesets。脱离 Fork Network 后建议（需另行授权）：
- 对 `main` 启用保护/规则集：禁止 force push、禁止删除；要求 PR 审阅/状态检查（若启用个人 Actions）；
- 由于个人仓库可能无第二审阅人，可允许管理员在紧急情况下并记录理由；不做自动绕过。

---

## 6. Commit 规范摘要

完整规范见 `maintenance-system-design.md` 第 5 节；摘要：

- 采用 **Conventional Commits**：`<type>(<scope>)?: <description>`；常用 type：`feat`、`fix`、`refactor`、`perf`、`test`、`docs`、`chore`、`ci`、`build`、`revert`；scope 示例：`core`、`pipeline`、`review`、`glossary`、`llm`、`storage`、`api`、`desktop`、`ui`、`docs`、`release`。
- `main` 合并后的 commit 信息必须能独立说明变更；Squash 时以 PR 标题作为 squash commit 标题；破坏性变更使用 `!` 与 `BREAKING CHANGE:` 说明。
- 中文/英文：沿用项目既有代码与提交多为英文的惯例，commit 说明建议使用英文；PR 描述可用中文补充说明。
- 不在 commit message、日志或测试中写入任何真实 API Key/Token；不提交 `.env`、本地数据库、构建产物。

---

## 7. 版本 Tag 规则

### 7.1 标签格式（与现有构建系统兼容）

基于 `scripts/release/release_version.py` 与 `hatch-vcs` 的实测约束：

| 类型 | 格式 | 示例 | 说明 |
| --- | --- | --- | --- |
| 稳定版 | `vMAJOR.MINOR.PATCH` | `v2.0.0` | annotated tag（`git tag -a`）；指向已通过验证的 `main` 提交 |
| 预发布 | `vMAJOR.MINOR.PATCHaN` / `bN` / `rcN` | `v2.1.0rc1` | PEP 440 风格（与上游 `CONTRIBUTING.md` 的 `v1.2.8rc1` 示例及 `release_version.py` 一致） |
| 禁止 | `v2.0`、`v2`、epoch、post、`.dev`、local `+` 标签、`latest`、`stable` 等 | — | `normalize()` 会拒绝 |
| 数值范围 | `MAJOR ≤ 255`、`MINOR ≤ 255`、`PATCH ≤ 65535` | — | Windows 安装包版本限制（`release_version.py:34-35`） |

### 7.2 个人版本号策略

- 由于历史已含上游 `v0.1.0`–`v1.11.0`，**个人第一个正式版本建议使用 `v2.0.0`**（标志个人独立主线开始），避免与上游现有 `v1.11.x` 序列混淆，也满足 `hatch-vcs` 比较与 `v1.11.0` 之后递增。
- 版本递增语义（personal 版本）：
  - `MAJOR`：不兼容的架构/数据格式/公共 API 变更（或明确里程碑）；
  - `MINOR`：向后兼容的新功能；
  - `PATCH`：向后兼容的缺陷修复与小型维护；
  - 预发布：`rcN`（候选）优先；如需 alpha/beta 再用 `aN`/`bN`。
- 在 `v2.0.0` 之前，仓库处于“个人独立化基线”阶段：可继续用 `v1.11.0+N` 开发版本，不创建 `v1.11.1` 等与上游序列交织的标签；如希望尽快发布基线，可在独立化治理完成后打 `v2.0.0`。

### 7.3 打标与推送规则

1. 仅从 `main` 的**干净工作区**、已通过所需测试的提交打标签；`git status --porcelain` 为空；`HEAD == origin/main`。
2. 使用 annotated tag：
   ```powershell
   git switch main
   git pull --ff-only
   git tag -a v2.0.0 -m "Wenyi Personal v2.0.0"
   git push origin v2.0.0        # 仅推送这一个标签；需单独确认
   ```
3. **禁止**移动、删除或覆盖已推送的发布标签；禁止 `git push --tags` 批量推标签；不把 65 个上游标签推到 `origin`（除非单独批准）。
4. 标签与发布记录：同步更新 `CHANGELOG.md`（可沿用上游脚本 `scripts/release/update_changelog.py`，但需确认其面向个人仓库的产出符合预期）；GitHub Release 的个人发布流程与签名密钥另行审阅（上游 `.github/workflows/desktop.yml`、`build.yml`、`publish-pypi.yml` 目前面向上游设置，详见 `github-independence-audit.md` 第 7 节）。
5. 若使用 `WENYI_BUILD_TAG` / `release_version.py` 构建：显式标签必须指向当前 checkout HEAD、工作区无 tracked 修改、且与 `hatch-vcs` 推导版本一致（`release_version.py:55-77`）。当前本地无签名配置，是否对标签做 GPG/SSH 签名由你决定（推荐启用，非强制）。

---

## 8. 日常操作示例（独立化完成后）

```powershell
# 1) 开始新工作
git switch main
git pull --ff-only
git fetch origin --prune
git switch -c feature/glossary-import-export origin/main

# 2) 开发、验证（命令见 maintenance-system-design.md / 项目文档），提交
git add <仅本次文件>
git commit -m "feat(glossary): support importing CSV terms"
git push -u origin feature/glossary-import-export

# 3) 个人 PR / 审阅（gh 可用；origin 为唯一远端）
gh pr create --repo VANsMAN-BBS/Wenyi-LTSRefined --base main --head feature/glossary-import-export --fill
gh pr checks --repo VANsMAN-BBS/Wenyi-LTSRefined

# 4) 合并后清理（squash 方式示例，PR 页面或 CLI）
gh pr merge --repo VANsMAN-BBS/Wenyi-LTSRefined --squash --delete-branch
git switch main
git pull --ff-only

# 5) 发布（经批准）
git tag -a v2.0.0 -m "Wenyi Personal v2.0.0"
git push origin v2.0.0
```

- 如果只想本地合并、不走 GitHub PR：在 `main` 上 `git merge --squash feature/...` → `git commit` → 推送；仍建议保留分支与审阅记录。
- 查看上游参考资料（只读，不在个人仓库配置 remote）：
  - 网页/`gh api repos/BigDawnGhost/wenyi/...`；或
  - 在本仓库外临时 `git clone --filter=blob:none https://github.com/BigDawnGhost/wenyi.git <temp>` 查阅；不把临时 clone 的 remote 加进个人仓库。

---

## 9. 操作影响与风险矩阵（申请授权时请逐项确认）

| 编号 | 操作 | 需要的授权 | 风险 | 缓解 | 未执行状态 |
| --- | --- | --- | --- | --- | --- |
| G-0 | 仓库外 bundle 备份 + 记录 refs | 一般允许（只写仓库外备份） | 低（磁盘空间约 25 MB） | 备份不放入仓库；执行前确认路径 | 未执行 |
| G-1 | `git remote remove upstream` | **明确授权** | 低-中：移除 191 个上游分支跟踪引用，24 个仅上游可达提交不再被 refs 引用；不影响 `main`/工作区；可逆 | 先备份；验证 `main` SHA 与标签不变；如需恢复可重新 add+fetch | 未执行 |
| G-2 | `pull.ff only` + `fetch.prune` + `push.default simple` | 明确授权（可选项） | 低：改变本地默认行为 | 个人 `main` 只用 `pull --ff-only`；可 unset | 未执行 |
| G-3 | 保留或清理 65 个上游标签 | 保留=无需（默认）；清理=单独授权 | 保留=零；清理=删 refs，可重新 fetch 恢复 | 推荐保留；清理前记录列表 | 未执行 |
| G-4 | 后续首次 `git push origin <branch/tag>` | 每次/每类发布另行授权 | 中：向个人 GitHub 写入；不涉及上游 | 只推个人新分支/标签；不 `--tags`/`--mirror`/`--force` | 未执行 |
| GH | GitHub Leave fork network | 单独强授权（不可逆） | 见 `github-independence-audit.md` | 记录快照；本地备份；执行前再次确认 | 未执行 |

**执行后必须复核（只读）**：`git remote -v` 仅 `origin`；`git branch -r` 仅 `origin/HEAD` 与 `origin/main`；`git branch -vv` 中 `main` 仍为 `f85d2229 [origin/main]`；`git status` 干净；`git tag` 仍 65 个（T1）；`git fsck` 通过；`git log --oneline -10` 与执行前一致；`git describe --tags --long` 仍为 `v1.11.0-1-gf85d2229`。

---

## 10. 不在本方案内的事项

- GitHub Leave fork network、任何 GitHub 仓库设置/可见性/分支保护变更（见 `github-independence-audit.md`）；
- 改写历史、清理对象库（`git gc --prune=now` 不在计划内）、rebase/merge/pull/force push/mirror push；
- 推送任何分支或标签到 `origin`（后续发布流程单独执行）；
- 修改业务代码、README、工作流或上游默认配置（列在路线图，需另立任务与授权）。

---

## 11. 事实 / 推断 / 建议

**事实**：第 2 节全部为本次只读命令实测（`git remote -v`、`git for-each-ref`、`git tag`、`git rev-list`、`git describe` 等）。`git remote remove upstream` 的语义（移除 remote 配置与 remote-tracking refs，不删标签/提交）为 Git 标准行为，尚未在本地实际执行。

**推断**：删除 `upstream` 后，唯一 `origin` 的工作流与个人维护定位一致；`pull.ff only` 能减少无意 merge commit；`v2.0.0` 作为个人首个版本标签可由现有 `hatch-vcs`/`release_version.py` 正常解析（需实际打标时验证）。

**建议**：先批准并执行 G0–G2（G3 采用默认保留标签），只读验证后再决定 GitHub Leave fork network（GH 项）；完成解耦后再处理第 7 节列出的上游默认值/治理文件；本阶段保持只读，等待你的下一步指令。
