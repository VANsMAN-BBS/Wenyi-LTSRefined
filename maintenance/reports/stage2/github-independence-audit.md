# GitHub 仓库独立化审计（Fork Network Independence Audit）

- 审计日期：2026-12-25（本地时间）
- 审计对象：`VANsMAN-BBS/Wenyi-LTSRefined`（本地 `E:\Opencode_project\Wenyi-Personal`，HEAD `f85d2229`）
- 阶段状态：**审计与方案规划完成；未执行任何 GitHub 写操作，等待授权**
- 结论等级（本项）：**PASS_WITH_REVIEW**（事实已核实、方案已给出；实际解耦操作待你明确授权）

> 本文严格区分 **事实（Fact）**、**推断（Inference）** 与 **建议（Recommendation）**。涉及 GitHub 平台行为的结论来自公开 GitHub API 实测与 GitHub 官方文档仓库 `github/docs` 当前内容；未使用任何推测性权限操作。

---

## 1. 结论摘要

1. **当前仓库仍是原始 Fork Network 的成员**：`fork=true`，`parent=source=BigDawnGhost/wenyi`（上游），API 返回 `network_count=242`。
2. **仓库为 Public、体积约 17.1 MiB（API `size=17471` KB）**，远小于 1 GB；默认分支 `main`；GPL-3.0；你（`VANsMAN-BBS`）具有 ADMIN 权限。
3. **没有任何子 Fork**（`forks_count=0`，`/forks` 返回空数组），没有 Issue、PR、Release、Tag、Star、Watcher，也没有 Wiki 仓库内容（`*.wiki.git` 不存在）；`has_issues=false`。
4. 按 GitHub 官方文档，离开 Fork Network（Settings → General → Danger Zone → **Leave fork network**）的三个平台条件（公开、<1 GB、无子 Fork）**全部满足**；管理员权限也满足。最终是否显示可点击按钮由 GitHub 页面判定，本次未点击。
5. **离开 Fork Network 会永久脱离且不可重新加入**；按文档，新独立仓库不保留 issues、PR、wikis、stars、watchers、comments、child forks 等元数据，但**保留全部 Git 提交元数据**。就本仓库现状看，实际会损失的元数据接近于零，主要是“Fork 关系/上游同步入口”本身。
6. **本地 Git Remote 解耦**与 **GitHub Fork Network 解耦**彼此独立：
   - 删除本地 `upstream` Remote 不会改变 GitHub 上的 Fork 关系；
   - 在 GitHub 上 Leave fork network 不会删除本地 `upstream` Remote 或 `refs/remotes/upstream/*`，也不会改写提交历史。
   两者都需要单独执行、分别授权。
7. **推荐方案 A**：先做可逆的本地 Remote 解耦（见 `git-workflow-design.md`，待授权），再在 GitHub 设置页执行 Leave fork network（不可逆，需你二次确认）；不做“删除仓库后重建 + mirror push”的方案 C。
8. **仅做 GitHub 解耦还不够**：仓库内仍存在若干“默认指向原始上游”的实现与流程文件，属于代码/治理层面的遗留耦合（见第 7 节），例如：
   - `apps/desktop/build.rs:8` 的 `DEFAULT_UPDATE_REPO = "BigDawnGhost/wenyi"`（未设置 `WENYI_UPDATE_REPO` 时，桌面端更新器默认查询上游 Releases）；
   - `.agents/skills/land/SKILL.md:22-23, 66-69, 294, 338-345, 367, 381` 将 `BigDawnGhost/wenyi` 写死为 land 目标仓库（在个人仓库中调用该 skill 可能把 PR/检查指向上游，属**高风险治理隐患**）；
   - `packages/core/pyproject.toml:29`、`packages/cli/pyproject.toml:11-12`、`README.md` 与 `docs/` 等处的上游 URL；
   - `.github/workflows/docs.yml:50,60` 与 `publish-pypi.yml` 的上游仓库判断（对个人仓库是“跳过而非误发”，但需明确个人发布策略）。
   这些不在本阶段修改范围内，已列入后续路线图。

---

## 2. 事实快照（GitHub API 实测，2026-12-25）

数据来源：`gh api repos/VANsMAN-BBS/Wenyi-LTSRefined`、`/forks`、`/issues?state=all`、`/pulls?state=all`、`/milestones`、`/rulesets`、`/keys`、`/branches`、`/releases`、`/tags`、`/collaborators`、GraphQL/`git ls-remote` 对 wiki 的检查，以及 `gh repo view`。

| 字段 | 值 | 说明 |
| --- | --- | --- |
| `full_name` | `VANsMAN-BBS/Wenyi-LTSRefined` | 个人 Fork |
| `fork` | `true` | 仍是 Fork |
| `parent.full_name` / `source.full_name` | `BigDawnGhost/wenyi` / `BigDawnGhost/wenyi` | 源头与上游一致 |
| `private` / `visibility` | `false` / `public` | 公开 |
| `default_branch` | `main` | 唯一分支，`protected=false` |
| `size` | `17471` KB（约 17.1 MiB） | 远小于 1 GB |
| `forks_count` | `0` | 无子 Fork |
| `network_count` | `242` | 属于 242 个仓库的 Fork Network（上游 `forks_count=242`） |
| `open_issues_count` / issues?state=all | `0` / 空 | 无 Issue（且 `has_issues=false`） |
| PR `state=all` | 空（0） | 无 PR |
| `releases` / `tags`（GitHub 端） | 0 / 0 | 注意：本地有 65 个从上游 fetch 的标签，但尚未推到 GitHub |
| `stargazers_count` / `subscribers_count` / `watchers_count` | 0 / 0 / 0 | 无 Star / Watcher |
| `has_issues` / `has_projects` / `has_wiki` / `has_pages` / `has_discussions` | `false` / `true` / `true` / `false` / `false` | Wiki 功能开关为默认 true，但 wiki 仓库不存在；Issues 关闭 |
| `has_downloads` | `false` | — |
| `archived` / `disabled` / `is_template` | `false` / `false` / `false` | 正常活跃 |
| `license` | `GPL-3.0` | 与上游一致 |
| `created_at` / `pushed_at` | `2026-12-24T15:02:13Z` / `2026-12-24T15:04:31Z` | 新 Fork，仅 1 个个人提交 |
| `permissions`（`VANsMAN-BBS`） | admin / push / pull / maintain / triage 均 `true`；`viewerPermission=ADMIN` | 可管理仓库 |
| `collaborators` | 1 人：`VANsMAN-BBS` | 无其他协作者（以当前 token 可见范围为准） |
| `rulesets` / branch protection / `keys` | 0 / `main` 未保护（404）/ 0 | 无规则集、无保护分支、无 Deploy Key |
| Wiki 仓库 | `git ls-remote https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.wiki.git` → `Repository not found` | 无 Wiki 内容 |
| Labels | 10 个（API 返回数组长度；默认标签） | 无实际 Issue 使用 |
| Milestones | 0 | — |
| Pages | 404（无 Pages） | — |

上游对照（`BigDawnGhost/wenyi`）：`fork=false`，`forks_count=242`，`network_count=242`，`stargazers_count=3067`，`open_issues_count=44`，`has_issues=true`，`has_wiki=true`，`has_discussions=true`，`default_branch=main`，`pushed_at=2026-12-24T15:55:46Z`，`size=19901` KB。

本地 Git 相关事实（用于区分两层解耦）：

- `.git/config`：`origin = https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.git`；`upstream = https://github.com/BigDawnGhost/wenyi.git`（pushurl=`no_push`）；`remote.pushDefault=origin`。
- `refs/remotes/upstream`：192 条引用（`upstream/HEAD` 符号引用 + 191 个上游分支）；`refs/remotes/origin`：2 条（`origin/HEAD`、`origin/main`）。
- 本地标签 65 个（`v0.1.0` … `v1.11.0`），全部已并入 `main`；均为从上游获取，GitHub Fork 端标签数为 0。
- 全部可达对象包含 1679 个提交，其中 24 个提交仅可通过其它上游分支/tag 到达（不在 `main` 或 `origin/main` 历史中）；删除本地 `upstream` 只影响这些引用的可达性，不影响 `main` 的 1655 个提交。

---

## 3. 两个层面的“独立化”必须分开

| 维度 | 本地 Git Remote 解耦 | GitHub Fork Network 解耦 |
| --- | --- | --- |
| 对象 | 本地 `.git/config` 中的 `upstream` remote 与 `refs/remotes/upstream/*` | GitHub 平台上仓库的 `parent` / `source` / fork network 关系 |
| 典型操作 | `git remote remove upstream`（详见 `git-workflow-design.md` 的待批计划） | GitHub Settings → General → Danger Zone → **Leave fork network** |
| 现状 | 仍存在 `upstream` remote、191 个上游分支引用、65 个上游标签 | 仍为 Fork（`fork=true`，parent/source 指向 `BigDawnGhost/wenyi`） |
| 执行后效果 | 本地只剩 `origin`；无法再直接 `git fetch upstream`；`main` 与提交历史不变；可逆（可重新 `git remote add`） | 仓库变为独立仓库（`fork=false`，parent/source 清空）；失去 “Sync fork” 与 Fork Network 关联；不可逆；Git 提交历史不变 |
| 不会自动发生的事 | **不会**让 GitHub 上的 Fork 标记消失 | **不会**删除本地 `upstream` Remote、上游引用或上游标签；**不会**改写提交 SHA |
| 是否需要授权 | 需要（属于 Stage 2 第二阶段计划，尚未执行） | 需要（本阶段明确禁止执行） |

> 常见误解：在 GitHub 上离开 Fork Network 后，本地 `git remote -v` 仍会显示 `upstream`，且 `git push upstream` 仍会被本地 `no_push` 配置拒绝；本地 `git fetch upstream` 仍能读取上游公开仓库。因此 **GitHub 端解耦与本地 Remote 清理必须分别完成**，不能互相替代。

---

## 4. Leave fork network 条件评估

依据：GitHub 官方文档 `github/docs` 仓库 `content/pull-requests/how-tos/work-with-forks/detaching-a-fork.md`（本次通过 `gh api repos/github/docs/contents/...` 获取的原文，检索日期 2026-12-25）。文档原文列出可以 “leave network” 的条件：

1. The fork is public；
2. The fork is less than 1 GB；
3. The fork does not have any child forks attached。

| 条件 | 要求 | 本仓库实测 | 判定 |
| --- | --- | --- | --- |
| 管理员权限 | 文档在操作步骤中要求拥有该 Fork 的 admin 访问权限 | `viewerPermission=ADMIN`，`permissions.admin=true` | 满足 |
| 公开 | public | `visibility=public`，`private=false` | 满足 |
| 大小 | < 1 GB | `size=17471` KB ≈ 17.1 MiB | 满足 |
| 无子 Fork | 没有 child forks | `forks_count=0`；`GET /repos/.../forks` 返回 `[]` | 满足 |
| 不处于 archived/disabled | 页面未列为条件，但仓库正常 | `archived=false`、`disabled=false` | 正常 |

**评估结论**：按官方文档条件，本仓库符合“Leave fork network”自助脱离条件。**推断**：GitHub 设置页的 Danger Zone 应显示 “Leave fork network” 入口；但本次未进入网页操作，最终以页面实际显示为准。若页面因平台额外限制不显示该按钮，文档给出的备选是手动 clone→新建→mirror push，或联系 GitHub Support；本报告不建议在未授权情况下采用这两种路径。

**重要限制**：本次在 GitHub 官方文档、REST API 索引与仓库设置 API 中**未发现**可通过 `gh`/REST 调用的 “leave fork network” 接口；文档只描述了 Web UI 操作流程。因此方案 A 需要由你在 GitHub 网页完成确认，或由你明确授权后再评估浏览器自动化；Stage 2 仅做规划，不执行。

---

## 5. 脱离 Fork Network 后的变化与元数据损失评估

### 5.1 官方文档说明的变化（事实）

- 脱离后仓库**不再自动与原始仓库同步**；成为独立的 standalone repository。
- 文档警告：新仓库**不会保留**与当前 Fork 相关的 issues、pull requests、wikis、stars、watchers、comments、child forks 或其它元数据。
- **所有 Git 提交元数据都会保留**（All git commit metadata will be preserved）。
- 提交可能符合条件被计入贡献（commits may become eligible to be counted as contributions if they meet criteria），取决于提交邮箱是否关联 GitHub 账号及 GitHub 贡献规则。
- 离开 Fork Network 是**永久性的**，之后**不能重新连接**回该 Fork Network。
- 操作期间部分操作会短暂不可用，脱离完成后恢复。
- 官方文档还提到：对私有 Fork 或有子 Fork 的 Fork，GitHub Support 可协助脱离（可保留 issues/PR 历史）；“extraction” 会把该仓库变为新网络根并把子 Fork 一起迁移。本仓库公开且无子 Fork，**无需走 Support 路径**。

### 5.2 对本仓库的实际影响（逐项对照）

| 元数据/行为 | 当前状态 | 脱离后 | 实际影响 |
| --- | --- | --- | --- |
| 父仓库/Fork 标记 | `fork=true`，显示 “forked from BigDawnGhost/wenyi” | `fork=false`，parent/source 清空 | 平台标识变为独立仓库；Fork 徽标消失 |
| Issues | 0 条；`has_issues=false` | 文档列为不保留 | 无实际损失（本来无 Issue）；如未来想用 Issue 跟踪技术债，可在独立后按需开启 |
| Pull Requests / Comments | 0 条 | 文档列为不保留 | 无实际损失 |
| Wiki | wiki 仓库不存在 | 文档列为不保留 | 无实际内容损失；`has_wiki` 功能的默认开关不等于有 Wiki 内容 |
| Stars / Watchers | 0 / 0 | 文档列为不保留 | 无实际损失 |
| 子 Fork | 0 | 文档列为不保留；有子 Fork 本身也无法自助 Leave | 满足条件，无损失 |
| Releases / Tags（GitHub 端） | 0 / 0 | 未列入警告，预期保留（当前为空） | 无损失；本地 65 个上游标签不在 GitHub 上 |
| Labels / Milestones / Projects | 10 个默认标签 / 0 / `has_projects=true` | 未逐项列明；可能受平台处理影响 | 无实际项目数据依赖；可接受（**推断项**） |
| 提交历史、SHA、树对象 | 1655 个 `main` 提交 | 文档明确保留 Git commit metadata | **无损失**；无需 force push/rewrite |
| 分支与保护 | 仅 `main`，未保护；rulesets 0 | 预期保留（文档未提删除分支） | 无实际变化；建议独立后启用保护（需另行授权） |
| 本地 clone / `origin` URL | 指向该仓库 | URL 不变 | 本地无需改 Remote；后续仍可正常 push/fetch |
| “Sync fork” / 上游同步入口 | 存在 | 消失（不再自动/手动 sync） | 正是独立化目标；上游更新需人工从其它来源查看（个人流程不再依赖） |
| Fork Network 搜索/展示 | Fork 在部分 GitHub 搜索中默认不展示（平台通用行为，**推断**） | 成为普通独立仓库 | 可发现性可能提高（次要收益，非主要目标） |
| 可见性调整 | Fork 不能直接改为 private（需先脱离网络，这是平台限制） | 独立后可申请修改可见性（是否允许仍受平台规则约束） | 当前保持 Public 即可；本阶段不修改可见性 |
| 贡献图/归属 | 现有提交归属不变 | 文档称提交元数据保留，符合条件可计入贡献 | 无代码/历史损失 |

**净损失评估**：本仓库当前几乎不存在可损失的平台元数据（0 Issue/PR/Star/Watcher/子 Fork/Release/Tag/Wiki），脱离 Fork Network 的实际代价仅为**不可逆地失去与上游的 Fork 关联和 Sync fork 能力**；这与“独立个人维护版本、不再以追踪上游为目标”的定位一致。

---

## 6. 方案对比与推荐

| 方案 | 操作 | 优点 | 缺点/风险 | 是否需要强授权 | 建议 |
| --- | --- | --- | --- | --- | --- |
| **A. 本地 Remote 解耦 + GitHub Leave fork network** | 先删本地 `upstream`（阶段二计划）；再在 GitHub 设置页执行 Leave fork network | 平台与本地都彻底独立；Git 历史/URL 保留；当前元数据损失≈0；最符合项目定位 | GitHub 操作**不可逆**；无公开 API，需网页确认；需要对 README/CI/skills 等上游默认值做后续治理 | 是（本地改动 + GitHub 不可逆操作分别确认） | **推荐** |
| B. 仅本地 Remote 解耦，保留 GitHub Fork 关系 | 只执行 `git remote remove upstream`；GitHub 不动 | 零平台风险、可逆；本地日常工作流已只面向 origin；可随时再选 A | GitHub 仍显示 Fork / “forked from upstream”；保留 Sync fork 入口；部分 Fork 限制仍在（如不能直接改私有、搜索展示可能受限） | 是（删除本地 remote） | 可接受的过渡态；若你希望分步走，可先 B 后 A |
| C. 手动重建：bare clone → 删除 Fork → 新建同名仓库 → `git push --mirror` | 按文档 “Manually leaving the fork network” | 可得到一个全新独立仓库；可更改仓库名/所有者 | 需删除现有 GitHub 仓库（会永久丢失其 PR/配置等）；需 `--mirror` 推送（本任务禁止未授权 mirror push）；操作步骤多、易错；可能受默认分支/保护/标签影响；没有必要 | 需要额外逐项授权 | **不推荐**（当前无收益） |
| D. GitHub Support 协助脱离 / extraction | 联系 Support | 可在私有或有子 Fork 时保留 Issue/PR 历史；extraction 可迁移子 Fork | 本仓库公开且无子 Fork，适用条件不匹配；流程慢且不必要 | 是 | 不采用 |
| E. 保持现状（Fork 网络 + 本地 upstream） | 什么都不做 | 保留上游同步便利 | 与“不再追踪/合并上游”的新定位冲突；本地 continued upstream refs 增加误操作面 | — | 不推荐（除非暂缓独立化） |

### 推荐执行顺序（待授权，不在本阶段执行）

1. **确认定位与不可逆性**：你已明确“未来不再以追踪、同步或合并原始 Wenyi 主线为开发目标”；Leave fork network 与之一致，但不可撤销，需要你在执行前再次确认。
2. **本地备份（只读/新增备份文件，不改仓库业务代码）**：在仓库外创建 `git bundle create <backup>.bundle --all` 或直接保留本地克隆；记录 `git for-each-ref`、`git remote -v`、标签列表到报告附件。当前本地 `.git` 约 22.92 MB，备份成本极低。
3. **先执行阶段二的本地 Remote 解耦**（详见 `git-workflow-design.md`）：删除 `upstream` remote 及 191 个上游分支跟踪引用（标签保留策略见该文）。这是可逆步骤；如果希望更保守，也可以先做 GitHub 脱离再做本地解耦（二者独立，顺序可交换）。
4. **在 GitHub 网页手动执行 Leave fork network**：`Settings → General → Danger Zone → Leave fork network → I have read and understand these effects → 输入仓库名 Wenyi-LTSRefined → 确认`；等待仓库变为 standalone。
5. **验证（只读）**：`gh api repos/VANsMAN-BBS/Wenyi-LTSRefined` 应显示 `fork=false`、`parent=null`、`source=null`、`network_count` 不再指向原网络（按平台实际返回核对）；`gh repo view` 不再显示 fork 关系；默认分支仍为 `main`，`main` SHA 仍为 `f85d2229...`；本地 `git ls-remote origin` 正常；本地 `git fetch origin` 正常。
6. **后续治理（另立任务，不属于本次授权）**：
   - 处理第 7 节列出的代码/流程上游默认值（桌面端默认更新仓库、land skill、包 URL、README、文档站点部署判断、PyPI 发布判断等）；
   - 决定是否开启 GitHub Issues 用于技术债跟踪、是否为 `main` 启用分支保护/规则集；
   - 决定是否将仓库描述/README 改写为独立个人版本说明（保留 GPL-3.0 与上游署名）。

---

## 7. 代码/流程中与上游的遗留耦合（独立化后仍需治理）

> 本节为“审计发现”，全部为只读检查结果；本阶段**不修改**这些文件。它们不会因为 GitHub Leave fork network 而自动改变，属于后续路线图的治理项。

| 位置 | 现状（事实） | 独立化后的风险/影响（推断） | 建议（后续） |
| --- | --- | --- | --- |
| `apps/desktop/build.rs:8` | `const DEFAULT_UPDATE_REPO: &str = "BigDawnGhost/wenyi";`；第 60-70 行允许用环境变量 `WENYI_UPDATE_REPO` 覆盖；`apps/desktop/src/updates.rs:32-36` 用 `REPO` 构造 `https://github.com/{REPO}/releases/latest/download/latest.json` | 个人构建/直接 `cargo` 构建若未设置 `WENYI_UPDATE_REPO`，桌面端更新检查会指向**上游** Releases；可能把上游版本当作更新来源 | 独立后把默认值改为个人仓库或强制构建时提供；CI `desktop.yml:357` 已传 `WENYI_UPDATE_REPO: ${{ github.repository }}`，本地脚本/文档需同步 |
| `.agents/skills/land/SKILL.md:22-23, 66-69, 294, 338-345, 367, 381` | 明确写明 “This workflow applies to `BigDawnGhost/wenyi`”；PR create/view/checks/merge 命令全部带 `--repo BigDawnGhost/wenyi`；并断言预期发布远端是上游 | 这是给 coding agent 的操作指令；在个人仓库中若被调用，可能向上游创建 PR、查询上游保护/CI，或诱导把个人提交发布到上游（**高风险治理隐患**） | 个人仓库中禁用/删除该 skill，或改写为只面向 `VANsMAN-BBS/Wenyi-LTSRefined` 的个人 land 流程（需另行任务与测试）；在改写前不要把 `/land` 作为你的个人发布流程 |
| `.agents/skills/release-notes/`、`.agents/skills/land/` 其余内容 | 同为上游贡献/发布流程 skill（13 处上游仓库引用集中在 land；release-notes 详见文件） | 同上：可能按上游发布说明/模板操作 | 逐项审阅后决定保留、改写或移除 |
| `packages/core/pyproject.toml:29-30`、`packages/cli/pyproject.toml:11-12` | `[project.urls]` 的 Repository / Documentation 指向 `BigDawnGhost/wenyi` | 构建出的个人包元数据仍指向上游文档/仓库 | 发布个人包前改指向个人仓库（需确认是否还发布到 PyPI；个人包名与 PyPI 所有权另论） |
| `packages/core/README.md:32-46`、`packages/cli/README.md:24-27`、`README.md`（多处）、`docs/`（共 24 个文件、109 行含 `BigDawnGhost/wenyi`） | 下载、文档、Issue、Discord、徽章、镜像等链接均指向上游 | 用户会跳转到上游发布/Issue；个人版本说明缺位 | 作为独立化后的文档治理任务统一更新；保留 GPL 署名与上游致谢 |
| `.github/workflows/docs.yml:50,60` | 仅当 `github.repository == 'BigDawnGhost/wenyi'` 时执行部署相关步骤 | 个人仓库不会部署文档站（跳过），不会误发布到上游站点 | 若需要个人文档站，后续改为个人 Pages 配置并调整 VitePress `base`（当前为 `/wenyi/`，`docs/development/index.md:82-88`） |
| `.github/workflows/publish-pypi.yml` | `publish-core` / 发布 job 带 `github.repository == 'BigDawnGhost/wenyi'` 或依赖其上游 PyPI Trusted Publisher（`pypi-distributions` 等） | 个人仓库触发 release 时不会向 PyPI 发布上游包（保护机制）；但工作流整体仍按上游 PyPI 工程配置 | 保留作为上游同步参考或改造成个人发布流程前先做 CI 安全评估；不要在个人仓库配置上游 PyPI 凭据 |
| `apps/desktop/backend/wenyi_desktop/plugin_packages.py:19` | `REPOSITORY = "https://github.com/BigDawnGhost/wenyi-babeldoc-bridge"` | BabelDOC 外挂插件仍从上游维护的仓库下载/定位；这是第三方组件的供应链依赖，不是 Fork 关系 | 决定是否自建/镜像/锁定该插件来源；至少固定版本与校验（详见架构审计） |
| `scripts/release/desktop_updates.py:167` | `--repository` 默认值 `BigDawnGhost/wenyi` | 手动运行该脚本且未传 `--repository` 时会以/针对上游仓库生成/校验更新资产 | 后续把默认改为个人仓库或强制显式传参；发布流程使用前审查 |
| `packages/core/wenyi_core/formats/assemble/about.py`、`i18n/data/export/about.en.xhtml`、`about.zh.xhtml` | 导出电子书 About 页包含上游项目链接 | 导出产物仍标注上游出处（可能是合理署名） | 评估是否保留“基于 Wenyi”署名并加入个人版本信息 |

补充：`.github/workflows/build.yml`、`desktop.yml` 使用 `${{ github.repository }}` / `GH_REPO` 指向当前仓库（例如 `desktop.yml:357, 435, 444`），在个人仓库发布 release 时会面向个人仓库；但 updater 签名密钥（`TAURI_SIGNING_*`）、发布权限与版本标签策略仍需按个人仓库重新配置/审核，不能直接假定上游发布流程可用（事实：workflows 中引用了这些 secrets；推断：个人仓库默认没有这些 secrets）。

---

## 8. 风险清单（独立化操作相关）

| 风险 | 可能性 | 影响 | 缓解措施 |
| --- | --- | --- | --- |
| 不可逆：脱离 Fork Network 后无法重新连接 | 确定（若执行） | 中（失去上游关联/Sync fork；符合定位） | 执行前再次确认定位；记录当前元数据（本报告）；本地完整 clone 即备份；不删除本地历史 |
| 误以为本地 remote 已解耦 = GitHub 已解耦（或反之） | 中 | 中（安全误判/残留上游引用） | 两层分别执行、分别验证（见第 3 节、`git-workflow-design.md`） |
| 误信上游 Desktop 更新源（`build.rs` 默认值） | 中 | 中高（个人构建可能被上游 release 更新） | 解耦后优先处理 `DEFAULT_UPDATE_REPO`/构建环境；在完成前不要用未设置 `WENYI_UPDATE_REPO` 的构建分发个人版 |
| 误用 `/land` skill 向上游发 PR 或执行上游合并流程 | 低-中（取决于 agent 是否自动选 skill） | 高（跨仓库写操作/治理风险） | 在独立化治理中禁用/改写 `.agents/skills/land`；不要把 `/land` 作为个人流程；Agent 操作按最小授权 |
| 误把上游标签/历史推到个人仓库或误发 PyPI | 低 | 中 | 推送标签逐一手动确认；不运行 `git push --tags`；PyPI 发布 job 目前有上游仓库 guard；个人发布另行设计 |
| GitHub 页面未出现 Leave fork network（平台差异） | 低 | 低-中 | 以实际页面为准；不要退回“删除重建 + mirror push”，先停下评估或联系 Support |
| 脱离后误改可见性/分支保护/Issues 等设置 | 低 | 中 | 所有 GitHub 设置变更另行确认；本阶段不修改 |
| 许可证/署名合规 | 低 | 高（法律/合规） | 保留 `LICENSE`（GPL-3.0-only）与 `THIRD_PARTY_NOTICES.md`、上游版权与署名；个人版本继续按 GPL 分发源码；不删除 About 中的上游署名（除非有合规依据） |
| 协作元数据丢失（当前为空） | 无实际影响 | 低 | 已核实 0 Issue/PR/Star/Watcher/子 Fork/Wiki；如未来有 Issue 再评估 |
| 平台搜索/展示变化 | 低 | 低 | 独立仓库通常更易被发现；非目标，不依赖 |

---

## 9. 待授权事项（本阶段不执行）

| 编号 | 操作 | 类型 | 可逆性 | 状态 |
| --- | --- | --- | --- | --- |
| GH-1 | 创建仓库外完整 Git 备份（如 bundle） | 本地/备份 | 可逆（清理备份即可） | 待授权 |
| GH-2 | 本地 `git remote remove upstream` 及引用清理 | 本地 Git | 可逆（可重新 add/fetch） | 待授权（详见 `git-workflow-design.md`） |
| GH-3 | GitHub 设置页执行 Leave fork network | GitHub 平台 | **不可逆** | 待你明确授权并需网页确认（无公开 REST API） |
| GH-4 | 解耦后通过 API 验证元数据 | 只读 | — | 随 GH-3 后执行 |
| GH-5 | 改写上游默认更新源、land skill、包元数据、README、CI guard 等 | 代码/文档/配置修改 | 可回滚 | 另立任务，不在本阶段范围 |
| GH-6 | 开启 Issues / 分支保护 / 修改可见性 | GitHub 设置 | 多数可逆（可见性需谨慎） | 另立任务，需单独授权 |

---

## 10. 事实 / 推断 / 建议清单

**事实**

- `VANsMAN-BBS/Wenyi-LTSRefined` 当前 `fork=true`，`parent=source=BigDawnGhost/wenyi`，`visibility=public`，`size=17471` KB，`forks_count=0`，`network_count=242`，ADMIN 权限，`main` 未保护、无 rulesets、0 Issue、0 PR、0 Release、0 Star/Watcher、Wiki 仓库不存在。
- 本地仍有 `upstream` remote（pushurl=`no_push`）、191 个上游分支引用（另有 `upstream/HEAD`）、65 个已并入 `main` 的上游标签；本地 65 个标签不在 GitHub 上（GitHub tags=0）。
- GitHub 官方文档要求 Leave fork network：public、<1 GB、无 child forks；并声明不可逆、保留 Git 提交元数据、不保留 issues/PRs/wikis/stars/watchers/comments/child forks 等元数据。
- 代码/流程中硬编码上游仓库的位置见第 7 节（`apps/desktop/build.rs:8`、`.agents/skills/land/SKILL.md` 等）。

**推断**

- 按文档条件，本仓库应能通过 GitHub 设置页自助 Leave fork network；实际按钮以页面为准。
- 脱离后本仓库元数据损失接近零；主要变化是失去 Fork 关联与 Sync fork，`fork=false`。
- 若未处理 `DEFAULT_UPDATE_REPO` / land skill / 发布默认值，个人构建或 Agent 操作可能仍指向上游（风险等级中到高）。

**建议**

- 采用方案 A（本地 Remote 解耦 + GitHub Leave fork network），不做方案 C（删除重建/mirror push）。
- 执行前做仓库外备份；两层解耦分别授权、分别验证；独立化后按路线图处理第 7 节上游默认值与治理项。
- 保留 GPL-3.0 许可证与上游署名；不执行任何未经授权 GitHub 写操作。

---

## 11. 证据来源

- GitHub API（只读，2026-12-25 本地时间，`gh api` 访问）：`repos/VANsMAN-BBS/Wenyi-LTSRefined`、`.../forks`、`.../issues?state=all`、`.../pulls?state=all`、`.../branches`、`.../releases`、`.../tags`、`.../collaborators`、`.../labels`、`.../milestones`、`.../rulesets`、`.../keys`、`.../branches/main/protection`、`repos/BigDawnGhost/wenyi`。
- `git ls-remote https://github.com/VANsMAN-BBS/Wenyi-LTSRefined.wiki.git`（Repository not found）。
- GitHub 官方文档源文件：`github/docs` 仓库 `content/pull-requests/how-tos/work-with-forks/detaching-a-fork.md`（通过 `gh api repos/github/docs/contents/...` 读取，2026-12-25）。
- 本地 Git 只读检查：`git remote -v`、`git config --local --list`、`git for-each-ref`、`git tag`、`git rev-list`、`git describe`。
- 仓库文件：`apps/desktop/build.rs:8,60-70`、`apps/desktop/src/updates.rs:28-36`、`.github/workflows/desktop.yml:357,388,451-452`、`.github/workflows/docs.yml:49-60`、`.github/workflows/publish-pypi.yml`（`publish-core` job 的仓库 guard）、`.agents/skills/land/SKILL.md:22-23,66-69,294,338-345,367,381`、`scripts/release/desktop_updates.py:167`、`packages/core/pyproject.toml:29-30`、`packages/cli/pyproject.toml:11-12`、`apps/desktop/backend/wenyi_desktop/plugin_packages.py:19`。
