# Stage 2 执行摘要（EXECUTIVE SUMMARY）

- 项目：**Wenyi Personal**（独立个人维护版本；上游 `BigDawnGhost/wenyi`；个人 Fork `VANsMAN-BBS/Wenyi-LTSRefined`）
- 本地仓库：`E:\Opencode_project\Wenyi-Personal`，基线 `main` @ `f85d2229c37d711279e8842bca492f32453d5e64`（工作区干净）
- 完成日期：2026-12-25（本地时间）
- **Stage 2 最终状态：`PASS_WITH_REVIEW`**
  - 全部 7 份审计/规划交付物已完成；
  - 未修改任何业务代码、配置、`.gitignore` 或提交历史；未执行任何 Git 写操作、GitHub 写操作或仓库解耦；
  - 多个高风险问题与不可逆操作（GitHub Leave fork network 等）**等待你的审阅与明确授权**；本轮未运行任何测试/构建/外部服务。

---

## 1. 交付物清单（`reports/stage2_independent_maintenance/`）

| # | 文件 | 内容 | 本项状态 |
| --- | --- | --- | --- |
| 1 | [github-independence-audit.md](./github-independence-audit.md) | GitHub Fork Network 审计：元数据、Leave fork network 条件、损失评估、方案对比；区分“本地 Remote 解耦”与“GitHub Fork Network 解耦”；列出代码/流程中的上游遗留耦合与风险 | **PASS_WITH_REVIEW**（方案已出，操作待授权） |
| 2 | [git-workflow-design.md](./git-workflow-design.md) | 本地 Git 独立化方案：精确操作、预期影响、回滚、验证清单；分支/命名/合并策略；版本 Tag 规则；全部**未执行** | **PASS_WITH_REVIEW**（待授权执行） |
| 3 | [architecture-audit.md](./architecture-audit.md) | 全量代码结构审计：A 技术栈与结构、B 核心业务架构、C 技术债务摘要、D 架构风险（含证据索引） | **PASS_WITH_REVIEW**（静态审计，未运行测试） |
| 4 | [technical-debt-inventory.md](./technical-debt-inventory.md) | 技术债务清单 TD-01…TD-36：证据、影响、层级、优先级、工作量、验收标准 | **PASS_WITH_REVIEW**（36 项 Open，待排期） |
| 5 | [maintenance-system-design.md](./maintenance-system-design.md) | 长期维护体系：`docs/engineering/` 7 份文档设计 + 审计/债务/Git/Commit/发布/Agent 隔离/测试/独立审阅流程 | **PASS**（设计完成，待落地） |
| 6 | [refactoring-roadmap.md](./refactoring-roadmap.md) | L1–L4 精简重构策略：每项含当前问题/证据/目标/影响模块/前置条件/风险/测试/收益/优先级；依赖关系与 B0–B8 批次、不做清单 | **PASS_WITH_REVIEW**（规划，未实施） |
| 7 | `EXECUTIVE_SUMMARY.md`（本文件） | 总览、高风险发现、决策请求、验证限制 | **PASS** |

---

## 2. 最重要的结论（供决策）

### 2.1 GitHub 独立化（不执行操作；详见报告 1）

- **现状事实**：`VANsMAN-BBS/Wenyi-LTSRefined` 仍是原 Fork Network 成员（`fork=true`，parent/source=`BigDawnGhost/wenyi`，`network_count=242`）；`public`；大小 `17,471 KB`（约 17.1 MiB）；`forks_count=0`（无子 Fork）；你具有 ADMIN 权限；`main` 未保护；0 Issue/PR/Release/GitHub tag/Star/Watcher；Wiki 仓库不存在；10 个默认标签、无 Milestone。本地有 65 个上游标签、`upstream` remote 和 191 个上游分支跟踪引用（另 `upstream/HEAD`）。
- **Leave fork network 条件**：按 GitHub 官方文档（`github/docs` 的 `detaching-a-fork.md`）：公开、<1 GB、无 child forks → **全部满足**。管理员权限亦满足。实际按钮以网页为准；官方文档未提供 REST API 入口。
- **影响**：文档称保留全部 Git 提交元数据，不保留 issues/PRs/wikis/stars/watchers/comments/child forks 等；本仓库当前这些数据几乎全为 0，实际损失接近零，主要变化是变成独立仓库并失去 “Sync fork”/上游关联，**不可逆、不能重新加入 Fork Network**。
- **推荐方案 A**：先做可逆的本地 Remote 解耦，再在 GitHub 设置页执行 Leave fork network；**不建议**方案 C（删除 Fork、新建仓库、mirror push）。两层解耦互不替代，均需分别授权。
- **独立化后仍需另立任务治理的上游默认耦合**：
  - `apps/desktop/build.rs:8` 默认更新源为 `BigDawnGhost/wenyi`（未设 `WENYI_UPDATE_REPO` 的个人构建可能检查上游更新）；
  - `.agents/skills/land/SKILL.md` 硬编码向上游创建/合并 PR（对 Agent 为高风险治理隐患）；
  - `packages/*/pyproject.toml` 的 Repository URL、README/docs 大量上游链接、`.github/workflows/{docs,publish-pypi}.yml` 的上游 guard；上游发布 secrets/PyPI 不可复用。

### 2.2 本地 Git 独立化（规划完成；未执行）

- 计划：G0 快照/仓库外 bundle 备份 → G1 `git remote remove upstream`（移除 3 个 `remote.upstream.*` 配置 + 192 条 `refs/remotes/upstream` 引用，其中 HEAD + 191 分支）→ G2 `pull.ff only`/`remote.pushDefault=origin`/`fetch.prune=true` 等保护 → G3 建议保留 65 个上游标签作为历史溯源（不推送到 origin；清理需单独授权）→ G4 只读验证。
- 影响：`main`（`f85d2229`，1655 提交）、工作区和标签不变；24 个仅通过其它上游分支/tag 可达的提交从引用不可达（对象保留、不执行 gc）；GitHub 侧 Fork 关系不变。
- 分支策略：`main` 为长期稳定主线；短期分支前缀 `feature/`、`fix/`、`refactor/`、`experiment/`；默认 squash 合并；不自动追踪/合并上游；个人首个发布标签建议 **`v2.0.0`**（与现有 `hatch-vcs`/`release_version.py` 兼容：`vMAJOR.MINOR.PATCH` / `aN|bN|rcN`，禁止移动/删除已发布标签、禁止 `git push --tags`/`--mirror`/force）。

### 2.3 代码结构与架构审计（详见报告 3、4）

- **技术栈**：Python 3.10+（Core/CLI/Backend/API/Desktop backend；FastAPI、PostgreSQL/Redis/Arq、SQLite/keyring）、Rust（Tauri 2 桌面宿主 + PyO3 `_epub_native` 原生格式引擎）、React 19/TypeScript/Vite/TanStack Query/Tailwind（共享 UI + Web/Desktop hosts）。
- **规模**：1,404 个跟踪文件；Core 非测试源码 249 文件/40,332 行，Backend/API/Desktop backend/CLI 127 文件/15,964 行，Python 测试 326 文件/73,618 行；Rust Core native 36 文件/13,156 行、Desktop host 29 文件/14,619 行；共享 UI 114 文件/13,634 行；**静态计数** 3,049 个 `def test_*`（未运行）。
- **架构强项（应保留）**：薄 `Orchestrator` façade + 架构边界测试；Review 影子状态与显式 Autofix 发布索引；内容寻址的编辑工作区与 approval digest；`manifest.json` 最后提交 + 章发布日志；两阶段用量账本设计（正常协调器路径）；离线 `FakeClient` 测试与多浏览器 E2E；显式平台端口/上下文与严格 loopback/CSP/原生保存边界；无 TODO/FIXME、无真实密钥。
- **技术债**：登记 **36 项**（P1 高 10 项、P2 中 19 项、P3 低 7 项；0 项确认的默认路径 P0；TD-01 在 Web 暴露时升为 P0）。死代码：4 个旧 Python EPUB 模块约 613 行无生产导入却被测试引用。
- **最大单元**：`LocalBackend` 约 1,402 行、`SqliteStorage` 1,290 行、`PostgresStorage` 913 行、`RunStore` 764 行、`TranslationService` 644/575 行、`review_chunks.review_chapter` 404 行、`ReviewActionLoop.run` 255 行；Rust `native_export.rs` 2,230 行、`diagnostics.rs` 1,510 行、`updates.rs` 1,334 行；前端 `CreateProject.tsx` 449 行。

### 2.4 需要优先关注的架构/安全风险（最影响安全、数据、成本）

| ID | 风险 | 证据（节选） | 状态 |
| --- | --- | --- | --- |
| TD-01 | Web 默认鉴权/队列签名 fail-open；Compose 暴露 8000、Redis 无密码 | `apps/api/wenyi_api/config.py:37-41`、`wenyi_backend/application.py:53-70`、`workers/signing.py:26-35`、`deploy/docker-compose.yml:36-40,59-60` | 事实；**Web 暴露时 P0** |
| TD-02 | 术语抽取失败被吞为 `[]` 且仍写完成事件/检查点 → 永久漏抽不重试 | `steps/agents/base.py:80-83,120-218`、`steps/base.py:88-93`、`glossary_extractor.py:118`、`translation.py:367-402,549-583` | 事实/推断后果 |
| TD-03 | 共享 LLM client 两活跃 `UsageCoordinator` 交替 flush 可重复计费；prepare→checkpoint 异常窗口可重放 | `pipeline/run/runtime_usage.py:31-81`、`pipeline/workflow.py:138-147`、`test_runtime_usage.py` 未覆盖共享 tracker | 逻辑推断，需先补测试确认 |
| TD-04 | Web 删除先 rmtree 后删 PG 行、无持久墓碑 → 崩溃/部分删除造成“已初始化项目”缺文件 | `apps/api/wenyi_api/adapters.py:97-130`；对比 Desktop `local_backend.py:773-888` | 事实 |
| TD-05 | BabelDOC 插件清单仅 HTTPS+清单内 SHA-256（无签名/固定公钥，来源上游仓库），下载即启动可执行 bridge | `wenyi_desktop/plugin_packages.py:19-20,33-35,49-64,78-113`、`babeldoc_plugin.py:325-368,438-476` | 事实；供应链高影响 |
| TD-06 | 上游默认更新源/land skill/包 URL/文档/workflow guard 的遗留耦合 | `apps/desktop/build.rs:8`、`.agents/skills/land/SKILL.md`、`packages/*/pyproject.toml`、`.github/workflows/*` | 事实；独立化必须治理 |
| TD-07 | Rust 写升级备份/Python 独立校验恢复，无跨语言 fixture 测试；字段漂移可致升级后启动/恢复失败 | `apps/desktop/src/migration/backup.rs`、`wenyi_desktop/updates.py:191-303,380-715`、`migration/mod.rs:19-25` | 事实；数据安全单点 |
| TD-10 | `Orchestrator.run_steps` 在 translate 后释放书锁再获取；长驻内存整章回写有覆盖风险 | `pipeline/orchestrator.py:232-348`、`translation.py:432-444`、`autofix_publish.py:47-88`；API 常规编辑经 `project_write` 被拒 | 事实（锁间隙）+ 条件性风险 |
| TD-27 | Desktop 凭据 reveal 接口可读出全部手动保存 API Key；token 在渲染进程 JS 可读 | `wenyi_desktop/routers/credentials.py:70-79`、`external_credentials.py:50-58`、`local_credentials.py:223-241`、`apps/desktop/src/main.rs:152-165` | 事实；中-高（威胁模型相关） |
| TD-11 | PG 会话锁跨 adapter 实例同线程重入会阻塞 `pg_advisory_lock`；锁/异常/回滚语义各后端不一致 | `storage_pg.py:82-130,529-536`、`locks.py:54-69`、`run_store.py:216-245`、`sqlite.py:376-405` | 事实（潜在；未找到当前可达路径） |
| TD-18 | 原生 `ADMISSION` 进程级互斥串行化全部 EPUB/DOCX/PDF/编辑；EPUB 导出整书入内存；工作区 publication 历史线性增长 | `rust/src/epub/workers.rs:9-37`、`epub/export.rs:1006-1046`、`editing/publication.py:22-42,283-366`、`workspace.py:77-84,267-315` | 事实（模式）；性能未实测 |
| TD-13/14 | Desktop 工作流并发无上限；导出取消不可抢占（shield）且失败导出目录不清理 | `local_runtime.py:242-272`、`execution/exporting.py:122-131,56-58,99-107` | 事实 |
| TD-15/16/17 | SQLite 每连接 `quick_check`/本地偏移文本时间戳；BabelDOC 提取缓存双布局；空 target 导出回退源文，与 `None`/`""` 语义冲突 | `sqlite.py:279,895,950,998`；`pdf_babeldoc.py:392-435` vs `documents.py:209,220`/`segmenter.py:95`；`writer_common.py:_seg_text`、`docx/project.rs:66-71`、`_fillback_text` | 事实（时间错序/影响为推断） |
| TD-08 | DOCX 导出保真度受限：图片全部追加到文末、丢失页眉页脚/脚注/批注/超链接/原图位置，媒体后处理依赖字面 XML | `formats/assemble/docx_writer.py:114-187`、`rust/src/docx/{ingest,export,project}.rs` | 事实（产品保真度风险） |
| TD-24/25 | 模型 JSON 修复 loose/strict 不一致；缓存身份手工拼装且硬编码 `"ja"`/`"full"` 等；provider 通用层 JSON 后缀未纳入身份 | `llm/json_parser.py`、`steps/agents/base.py`、`reviewer/review_fixer/review_actions/translator/title`；`precision.py:192-207`、`review_workflow.py:62-125`；`llm/providers/_openai_compatible.py:38-58` | 事实；缓存漂移为推断 |
| TD-26 | Review 恢复可能选到更旧 failed review（`find_resumable` 不检查更新不匹配项）；`ReviewRunStore` 锁/round 为实例级 | `review_workflow.py:191-244`、`review/run_store.py:187-194,406-441,38-41,72-80` | 事实/推断 |
| TD-29/31/32 | Desktop 控制面路由隐藏于 schema、前端手写类型/匹配英文拒绝句、备份错误未映射；前端 `chapterIssues` 失于失效映射；无 JS lint/Rustfmt/Clippy、无真实打包 WebView E2E、打包 path-filter 缺口 | `updates.py:152`、`babeldoc_plugin.py:10`、`BabeldocPlugin.tsx:37-54`、`DesktopUpdates.tsx:25-38`、`projectQuery.ts:6-11`、`ChapterProofreading.tsx:93-99`、`tests.yml:388`、`desktop.yml` | 事实/推断（陈旧/覆盖率影响） |

> 说明：TD-01…TD-10 为 P1，其余多为 P2/P3；完整条目（含验收标准、影响模块、前置条件、规模）见 `technical-debt-inventory.md` 与 `refactoring-roadmap.md` 对应卡片。

### 2.5 维护体系与重构路线（规划完成）

- `maintenance-system-design.md` 设计了 `docs/engineering/` 七份活文档（`ARCHITECTURE.md`、`MODULE_MAP.md`、`DATA_FLOW.md`、`DESIGN_DECISIONS.md`、`TECH_DEBT.md`、`TEST_STRATEGY.md`、`ROADMAP.md`），以及代码审计、技术债追踪、分支/Commit/发布规范、Agent 工作区隔离、自动化测试/回归、独立代码审阅流程（含风险分级批准与 PR 模板）。**尚未创建 `docs/engineering/` 文件**。
- `refactoring-roadmap.md` 将 TDs 组织为：
  - **L1 安全清理/局部修复**：5 张卡（安全/脱敏、术语抽取 checkpoint、上游耦合治理、回归测试基线、死代码/配置/前端依赖清理）；
  - **L2 模块级重构**：10 张卡（Web 删除墓碑、插件信任链、凭据面/控制面契约、备份契约、存储/缓存一致性、空 target 语义、取消/并发、LocalBackend/适配器拆分与历史瘦身、CI/构建、去重/前端/运维小修）；
  - **L3 核心流程重构**：6 张卡（用量账本、单锁 `run_steps`/章节写模型、缓存身份与 JSON 策略统一、Review 恢复/锁/拆分、Translation/Autofix 拆分、DOCX 保真管线）；
  - **L4 整体架构**：4 张卡（Storage 能力端口拆分、原生并发/内存、跨语言契约与 fuzz/语料、服务端并发/全局状态收敛）。
  - 建议批次 **B0–B8**（B0 独立化治理 → B1 测试基线+安全/术语 → … → B8 L4），每项需你授权后另行实施；本阶段未执行。

---

## 3. 本次未执行 / 未验证事项（明确边界）

| 类别 | 状态 |
| --- | --- |
| 业务代码/配置/`.gitignore` 修改 | **未修改**；工作区保持干净 |
| 本地 Git 变更（`git remote remove upstream`、配置保护、标签删除等） | **未执行**（见 `git-workflow-design.md` G0–G4 待批） |
| GitHub 操作（Leave fork network、改可见性、建/删仓库、mirror push 等） | **未执行**；Leave fork network 不可逆且需网页确认/单独授权 |
| 测试/构建/lint/类型检查 | **未运行**；所有测试数量为静态文件/AST 计数，不代表通过 |
| 真实 PostgreSQL/Redis/Arq 集成 | **未连接**；默认本地测试会跳过，审计仅读代码/测试 |
| 真实模型（LLM）、MinerU、BabelDOC bridge | **未调用**；相关失败/质量结论基于代码路径/推断 |
| 打包后的 Tauri/WebView/安装器/通知/更新恢复 | **未启动/未测试**；仅静态审计，文档要求手动打包验收 |
| 上游/第三方服务行为、性能/内存基准、安全渗透 | **未执行**；性能、时序、时区错序等标注为推断/待实测 |
| `docs/engineering/` 落地、PR 模板/CI/脚本变更 | **未执行**（维护体系设计完成，待批准实施） |

---

## 4. 状态判定与待你决策事项

### 4.1 状态分解（允许值：PASS / PASS_WITH_REVIEW / BLOCKED）

| 领域 | 状态 | 原因 |
| --- | --- | --- |
| GitHub 仓库独立化审计与方案 | **PASS_WITH_REVIEW** | 元数据/条件/损失/方案完成；Leave fork network 未授权、不可逆，需确认 |
| 本地 Git 独立化方案 | **PASS_WITH_REVIEW** | 操作/影响/回滚/规则明确；未执行写操作 |
| 全量代码结构审计 | **PASS_WITH_REVIEW** | 分层/核心流程/技术债/风险有代码证据；未运行测试/基准，存在待验证推断 |
| 技术债务清单 | **PASS_WITH_REVIEW** | 36 项登记完成；全部 Open，待排期 |
| 长期维护体系设计 | **PASS** | `docs/engineering/` 7 文档与审计/债务/Git/Commit/发布/Agent 隔离/测试回归/独立审阅流程设计完成；待落地 |
| 分级重构策略 | **PASS_WITH_REVIEW** | L1–L4 卡片/批次/测试/风险完整；未实施代码改动 |
| **Stage 2 总体** | **`PASS_WITH_REVIEW`** | 规划与审计交付完整；高风险修复、GitHub 不可逆操作与代码重构等待你审阅/授权；无未说明的阻塞项 |

> 不是 `BLOCKED`：审计/规划没有无法继续的阻塞。  
> 不是 `PASS`：尚未执行授权动作，且关键代码风险与部分结论需运行验证/你决策（若为了 PASS 跳过审核或未执行验证会失真）。

### 4.2 等待你确认/授权的决策清单

1. **GitHub 独立化**：是否批准方案 A（先本地 Remote 解耦，再 GitHub 网页 Leave fork network，不可逆）；是否先做仓库外 `git bundle` 备份。
2. **本地 Git 解耦**：是否批准 `git-workflow-design.md` 的 G0–G4（G1 移除 `upstream`；G2 防合并配置；G3 保留/清理上游标签；G4 验证）；是否立即执行还是先仅备份/查看。
3. **M0 治理**：是否授权改写/禁用 `.agents/skills/land`（及 release-notes）、`DEFAULT_UPDATE_REPO`/构建必填更新源、包 URL/README/docs、workflow 守卫；先做哪些、目标发布仓库/文档策略（是否发布个人 PyPI/Pages/GitHub Releases）。
4. **Stage 3 落地**：是否授权创建 `docs/engineering/` 7 份活文档与 PR 模板/审阅流程（`maintenance-system-design.md` S1/S2）。
5. **重构启动**：是否按 `refactoring-roadmap.md` B1 开始（先 L1-D 回归测试基线 + TD-01/02），以及是否允许本地安装/运行测试与隔离 PG/Redis。
6. **产品/语义决策**（阻塞相应条目）：
   - 空/空白 target 是否按 `None` 才回退源文、`""` 原样导出（TD-17）；
   - DOCX 输出保真度（是否必须保留图片位置/页眉页脚/超链接，或明确接受简化重建并文档化，TD-08）；
   - macOS 最低支持版本（当前 `10.14` vs Safari 15.4/WebKitGTK 2.36 前端基线，TD-33）；
   - Web 部署是否启用鉴权/是否仅本地使用（决定 TD-01 紧急度）；
   - 是否开启 GitHub Issues / `main` 分支保护用于后续债务与发布管理。

---

## 5. 建议的下一步

1. 先阅读本文件 + `github-independence-audit.md` 与 `refactoring-roadmap.md` 的 §0/§5，确认目标与优先级。
2. 批准并执行低风险前置：**B0 中可逆部分**（仓库外备份、本地 Git Remote 解耦；若确认）与 **B1（L1-D 测试基线 + L1-A 安全默认失败收紧 + L1-B 术语抽取 checkpoint）**；对 GitHub `Leave fork network` 再次确认后单独执行。
3. 在测试基线可用后，按 B3（备份契约、Web 删除墓碑、存储/缓存一致性）→ B4（插件信任链、凭据面、取消/并发）→ B5–B7 → B8 推进；任何一步都保持“独立审阅 + 验证证据 + 不修改授权外内容”。
4. 维护文档（`docs/engineering/`）与本次报告分离：本次报告是**某时点证据快照**；后续结论变化写入活文档并在 ADR/TD 更新。
5. 本阶段完成后已停止；等待你的下一阶段指令（创建文档、执行 Git/GitHub 操作、启动某批次重构或仅继续审计其他领域）。

---

## 6. 引用与复核入口

- 报告目录：`E:\Opencode_project\reports\stage2_independent_maintenance\`（7 个文件）
- 本阶段只读证据来源：仓库源码/配置/测试静态检查；GitHub API/`gh`（只读）；`github/docs` 原文 `content/pull-requests/how-tos/work-with-forks/detaching-a-fork.md`；本地 `git` 只读查询（`remote -v`、`for-each-ref`、`tag`、`rev-list`、`describe` 等）。
- 关键事实索引：`architecture-audit.md` §F；债务逐条证据：`technical-debt-inventory.md`；每项重构的测试要求/风险：`refactoring-roadmap.md`；GitHub 解耦细节：`github-independence-audit.md` §7–§11；Git 方案与迁移验证：`git-workflow-design.md`；维护体系/文档维护触发：`maintenance-system-design.md` §2/§4。
