# Wenyi Personal 精简重构策略与路线图（Refactoring Roadmap）

- 编制日期：2026-12-25（本地时间）
- 基线：`main` @ `f85d2229`；`E:\Opencode_project\Wenyi-Personal`
- 性质：**规划文档，未实施任何代码修改**；全部代码改动须按 `maintenance-system-design.md` 的独立审阅/测试流程另行授权执行
- 关联：`architecture-audit.md`（问题与风险证据）、`technical-debt-inventory.md`（TD-01…TD-36）、`git-workflow-design.md`、`github-independence-audit.md`、`maintenance-system-design.md`

## 0. 原则与分级定义

### 0.1 原则

1. **不为减少代码行数而删有用的抽象**；优先降低认知复杂度、减少重复实现、明确模块边界、提高可测试性。
2. **不为“最佳架构”引入新框架或依赖**；绝大多数重构在原技术栈内完成（必要时仅使用标准库/已有测试工具）。
3. **行为不变量优先**：只读 Review/Autofix 发布、稳定锚点/身份、用量只计一次、fail-closed 源文件校验、缓存身份版本化、GPL-3.0 署名与许可证合规。
4. **先有测试，再重构**；修复缺陷先写最小失败回归用例；行为不变重构复用现有测试，缺口先补（详见 §L1-D）。
5. **风险驱动、分批小 PR**：一次只做一类可独立审阅与回滚的改动；高风险改动（存储/迁移/发布/凭据/格式）必须独立审阅 + 维护者批准。
6. **独立化前置**：涉及个人仓库身份、更新源、发布/文档流的治理项在 M0 完成；避免在仍指向上游默认值的状态下发布个人版。

### 0.2 分级定义

| 层级 | 名称 | 范围特征 | 典型改动 | 默认风险/审批 |
| --- | --- | --- | --- | --- |
| **L1** | 安全清理与局部正确性修复 | 局部、行为明确、保持架构；含安全加固、缺陷修复、死代码清理、测试/文档/配置小修 | 鉴权 fail-closed、术语抽取失败不 checkpoint、异常脱敏、死模块移除、错误文本/配置注释修正 | 低-中；自动门禁 + 独立审阅；安全/行为改变需维护者批准 |
| **L2** | 模块级重构 | 1 个到少数模块/适配器/单个宿主；可独立迁移；对外契约尽量不变 | 墓碑化删除、插件信任链、跨语言 fixture、LocalBackend 拆分、导出清理、SQLite 时间/完整性、BabelDOC 缓存统一、CI 补齐 | 中；独立审阅 + 维护者批准；存储/数据迁移/更新路径需真实服务/打包测试 |
| **L3** | 核心业务流程重构 | 翻译/Review/Autofix/用量/发布/锁边界的流程与状态机；跨多个领域服务 | 单锁 `run_steps`、UsageCoordinator 共享 client 正确性、缓存身份版本化、JSON 策略统一、Review/Translation 服务拆分、DOCX 位置感知管线 | 中-高；先有 golden/恢复/并发测试与 ADR（如需），独立审阅 + 维护者逐项批准 |
| **L4** | 整体架构优化 | 端口/契约/原生引擎并发/跨语言 schema/服务端并发模型等长期结构 | Storage 能力端口拆分、原生 admission/流式输出、PyO3/格式契约+fuzz、接线收敛 | 高；ADR + 分阶段迁移 + 完整测试矩阵 + 人工主导 |

### 0.3 优先级与里程碑

- 优先级沿用债务清单：**P1**（高；TD-01…TD-10）、**P2**（中；TD-11…TD-29）、**P3**（低/持续；TD-30…TD-36）。若 Web 部署对不可信网络暴露，TD-01（本路线图 L1-A）升级为 **P0**。
- 里程碑（与 `maintenance-system-design.md`/`ROADMAP` 规划一致）：
  - **M0 — 独立化与治理基线**：Git 本地解耦、GitHub Leave fork network、个人更新源/land skill/发布与文档治理、`docs/engineering/` 初始文档落地（均需授权）。
  - **M1 — L1 安全清理**：本文件 L1-A…L1-E。
  - **M2 — L2 模块级重构**：L2-A…L2-J。
  - **M3 — L3 核心流程重构**：L3-A…L3-F。
  - **M4 — L4 整体架构优化**：L4-A…L4-D。
- **推荐顺序**：M0 与 L1-D（测试基线）可并行准备；M1 完成或至少完成 L1-A/L1-B/L1-C/L1-D 后再启动高风险 M2/M3；L2-D（备份契约）先于任何 `updates.py`/`backup.rs` 改造；L2-E/F（存储语义/空译文决策）先于 L3-B；L4 只在有明确收益与容量需求时启动，不做“大爆炸式重写”。

---

## 1. Level 1 — 安全清理与局部正确性修复

### L1-A　Web/安全基线收紧与持久化错误脱敏（TD-01、TD-28）

| 项 | 内容 |
| --- | --- |
| 当前问题 | ① Web API 默认 `WENYI_API_TOKEN` 为空则不挂鉴权；任务签名以空密钥做 HMAC；Compose 发布 8000 且 Redis 无密码；② 标题/审阅/修复失败路径把 `repr(error)`/`str(error)` 写入事件/审阅记录，可能落盘 provider 响应/提示词片段 |
| 证据 | TD-01：`apps/api/wenyi_api/config.py:37-41`、`packages/backend/wenyi_backend/application.py:53-70`、`workers/signing.py:26-35`、`deploy/docker-compose.yml:36-40,59-60`、`.env.example:35-36`；TD-28：`pipeline/translate/title_translation.py:338-345`、`pipeline/review/review_workflow.py:437-448`、`review_rounds.py:374-393`、`autofix_verification.py` |
| 修改目标 | 默认拒绝在无 token 下启动 Web/worker（提供显式本地开发 opt-out）；队列签名使用独立非空 secret（或与 token 一致但空值拒绝）；错误字段仅存安全摘要（类型/状态/request_id/分类），保留 resumable 分类字段；敏感开关/Compose 文档明确“未设 token 不得公开” |
| 影响模块 | `apps/api/wenyi_api/{config,queue,workers/*,adapters,main}.py`、`packages/backend/wenyi_backend/{application,workers/signing,workers/tasks}.py`、`deploy/docker-compose.yml`、`.env.example`、`docs/development/web.md`；`pipeline/translate/title_translation.py`、`pipeline/review/*`、`pipeline/autofix/*`、`llm/retrying.py` 安全摘要复用 |
| 前置条件 | L1-D 补默认无 token 启动/空签名拒绝与 sentinel 脱敏回归用例；与产品/部署确认本地开发 opt-out 变量；确认不改变既有成功路径响应 |
| 潜在风险 | 现有本地/CI 部署可能依赖无 token 行为（需迁移说明）；错误摘要变短可能降低排障信息（保留 request_id/error_id 关联）；Class.refusal 文本若被前端匹配需同步（TD-29） |
| 测试要求 | 无 token/空 token 启动拒绝或安全默认测试（HTTP 与 worker 双入口）；`verify_task` 空密钥拒绝；FakeClient 注入含哨兵 secret/响应体的异常 → `events.jsonl`/`result.json`/trace 不含哨兵且恢复分类（429/402/quota）不变；Compose 配置静态检查/文档 |
| 预期收益 | 消除默认暴露即完全失守的最高部署风险；避免 provider 返回内容/提示内容落盘；为后续安全治理建立 fail-closed 基线 |
| 优先级/层级/规模 | **P0（Web 暴露时为 P0，否则 P1）** / L1 / S–M |

### L1-B　术语抽取失败语义与检查点修复（TD-02）

| 项 | 内容 |
| --- | --- |
| 当前问题 | `GlossaryExtractor._ask_json(..., default=[])` 在 agent 默认 `raise_request_errors=False` 下吞掉 provider/解析失败返回空列表；`extract_batch_glossary` 仍写 `batch_glossary_extracted` 事件，`_translate_batch` 无条件 `run.extracted.add(batch_key)`，失败被固化为“已抽取且无术语”，续跑不重试 |
| 证据 | `steps/agents/base.py:80-83,120-218`、`steps/base.py:88-93`、`steps/agents/glossary_extractor.py:118`、`pipeline/translate/translation.py:367-402,549-583`；对照成功无术语也需正常返回 |
| 修改目标 | 抽取失败（可恢复 provider 错误/JSON 解析失败）向上传播为可恢复中断，不写完成事件/不添加批次完成键；成功且 0 术语正常 checkpoint；可区分的永久性错误记录明确失败并保留重试策略；检查点仅由成功返回产生 |
| 影响模块 | `steps/agents/{base,glossary_extractor}.py`、`steps/base.py`、`pipeline/translate/translation.py`、`pipeline/translate/glossary_notes.py`（如共用 agent 基类行为）、测试 `test_glossary*.py`、`test_translation*.py`、`test_runtime_usage.py`（时序） |
| 前置条件 | 先补失败用例固定当前错误行为；明确哪些错误属于可恢复（`is_resumable_provider_interrupt`）；核对 `GlossaryExtractor.from_config` 初始化设置 `raise_request_errors` 不会影响其它 agent（Polisher 的 default 行为是否一并整改需单独评审） |
| 潜在风险 | 以前被静默忽略的 provider 抖动将导致批次/章节显式中断/重试；需保证已完成译文不重复计费/不重复翻译；`extract_and_store` 的状态部分写入（部分术语已插入）需幂等/可恢复 |
| 测试要求 | FakeClient 在 batch/chapter 抽取调用返回 429/超时/坏 JSON：无 `batch_glossary_extracted` 事件、无 `extracted` 键、异常带可恢复分类；再次运行重新抽取；成功返回 `[]` 正常 checkpoint；术语历史对齐/notes 路径回归；用量 flush 仍只一次 |
| 预期收益 | 终止“术语永久漏抽且无感知”的质量/成本漏洞；使 provider 故障可见、可续跑 |
| 优先级/层级/规模 | **P1** / L1（最小修复；如抽公共错误策略可为 L2） / S–M |

### L1-C　上游耦合默认值与治理文件清理（TD-06）

| 项 | 内容 |
| --- | --- |
| 当前问题 | 个人版代码/流程仍默认指向上游：Desktop `DEFAULT_UPDATE_REPO` 指 `BigDawnGhost/wenyi`；`/land` skill 向上游建 PR/合并/查 checks；包元数据/README/docs/脚本默认仓库与上游发布/文档流耦合 |
| 证据 | `apps/desktop/build.rs:8,60-70`、`apps/desktop/src/updates.rs:32-36`、`.agents/skills/land/SKILL.md:22-23,66-69,294,338-345,367,381`、`scripts/release/desktop_updates.py:167`、`packages/core/pyproject.toml:29-30`、`packages/cli/pyproject.toml:11-12`、`README.md`、`docs/**`（109 行上游引用）、`.github/workflows/{docs,publish-pypi}.yml` 的仓库 guard |
| 修改目标 | 个人构建强制/默认指向 `VANsMAN-BBS/Wenyi-LTSRefined`（或通过必填构建环境，缺失即失败）；个人仓库禁用/改写 `/land` 与 `release-notes` skill 并注明不向上游写入；包 URL/文档入口/README 改为个人或标注明确个人版策略；个人发布/文档 workflow 在审计后再启用；**不得复用上游 PyPI/签名凭据** |
| 影响模块 | 桌面构建/更新链路、脚本、`.agents/skills/*`、包元数据、README/docs、`.github/workflows/*`、`docs/engineering/*` 基线文档 |
| 前置条件 | 你批准个人仓库命名/发布渠道；GitHub 独立化（Leave fork network）按 `github-independence-audit.md` 另行授权；若改 workflow，先完成 CI 安全审阅；上游 GPL 署名/许可/第三方 notices 保留 |
| 潜在风险 | 误改发布 workflow 可能阻断发布或泄露；skill 改写若不清除上游目标可能诱导 Agent 跨仓库操作；文档/包 URL 批量改动的链接漂移；不要顺带修改业务逻辑 |
| 测试要求 | 静态测试/脚本：`cargo`/`desktop` 版本与 `WENYI_UPDATE_REPO` 默认值断言为个人或必填；`grep` 上游硬编码白名单清零（保留归属/许可/第三方仓库说明）；文档链接检查（`pnpm docs:build`/`test:docs`/`git diff --check`）；workflow 干跑（不发布） |
| 预期收益 | 防止个人构建被上游更新源更新、Agent 向上游发 PR；个人发布/文档/仓库身份一致，避免供应链/GPL 合规意外 |
| 优先级/层级/规模 | **P1（应在首次个人发布前完成）** / L1+L2（部分为配置/清理） / S–M |

### L1-D　关键回归测试基线（TD-09；为 TD-03/04/07/10/11/13/14/26/27/29 等铺路）

| 项 | 内容 |
| --- | --- |
| 当前问题 | 高风险路径缺直接回归，默认本地运行会跳过 PG/Redis 测试，部分 PG 锁/删除测试只用 fake；无跨语言备份 fixture、无真实打包 WebView E2E；因此后续重构缺安全网 |
| 证据 | `packages/core/tests` 无 `review_results.py` 名称引用；`test_runtime_usage.py` 无共享 tracker/两 coordinator 交错与 prepare 后异常；无“抽取失败不 checkpoint”测试；`apps/api/tests/conftest.py:38-43` 缺 `WENYI_TEST_DATABASE_URL` 跳过；`test_storage_pg_session_lock.py`/`test_storage_pg_state_lock.py`/`test_project_deletion.py:31-45` fake；`tests.yml` E2E 仅 mock；`docs/development/desktop.md:437-448` 要求手动打包验收 |
| 修改目标 | 在改代码前为每个高风险 TD 建最小失败/保护用例；建立可重复的真实 PG/Redis 本地/CI 说明；建 Rust↔Python 备份 fixture 雏形；增加打包应用真实 WebView 冒烟（至少 nightly/发布前）；明确 skip 可见性（跳过不算通过） |
| 影响模块 | `packages/core/tests/*`、`apps/api/tests/*`、`apps/desktop/backend/tests/*`、`packages/ui/tests/*`、`apps/*/tests`、`.github/workflows/*`（后续阶段可增门禁） |
| 前置条件 | 确认可用的本地 PostgreSQL/Redis 隔离方式（容器/服务）与 CI runner 资源；不改业务逻辑；测试数据仅用临时目录/FakeClient/sentinel |
| 潜在风险 | 测试本身若写错会固化错误预期；真实服务测试需隔离避免污染；E2E 成本/flaky 需分类记录；不要用无限 rerun 掩盖产品竞态 |
| 测试要求 | 新增测试先红后绿；至少覆盖 §技术债清单 P1 项的失败场景：共享 client 双计、抽取失败不 checkpoint、删除中断、空密钥签名/鉴权、插件清单签名拒绝、备份跨语言 roundtrip；集成套件在可用服务下运行并报告结果 |
| 预期收益 | 为 M1–M3 重构提供安全网；降低“全绿但高风险路径未跑”的假象；为验收标准提供可执行证据 |
| 优先级/层级/规模 | **P1** / L1（工程/测试） / M（分多小 PR） |

### L1-E　低风险清理包：死代码、配置与前端依赖（TD-21、TD-35、TD-34）

| 项 | 内容 |
| --- | --- |
| 当前问题 | ① 4 个旧 Python EPUB 模块约 613 行无生产导入却被测试引用，误导覆盖；② 配置复杂度与双默认值/过期注释（`max_tokens_per_segment=0` 反注释）；③ 前端未用依赖（zod/react-hook-form/@hookform/resolvers/react-dropzone）、TS 5.9/7.0 双版本、i18n 双字典与格式白名单多处重复 |
| 证据 | TD-21：`formats/ingest/{epub_contexts,epub_toc}.py`、`formats/assemble/{epub_navigation,epub_presentation}.py` 无生产导入（`epub_package.py` 仍被使用）；测试 `test_assemble.py:19,2322-2397` 等引用旧模块；TD-35：`config.py:122-212,260-461` 与根 `config.yaml`、`config.py:127-129` 注释矛盾；TD-34：`packages/ui/package.json` 与源码 grep 无导入、根/`apps/*/package.json` TS 版本、`i18n/*`、`configuration.py:40`/`CreateProject.tsx:106-113`/`native_drop.rs:93` |
| 修改目标 | 迁移仍有效断言到原生/端到端测试后删除 4 个死模块；修正过期注释/为并发/预算字段加边界验证并决定单源默认 YAML；移除未用依赖/统一 TS/补 `packages/ui` typecheck/合并本地化或至少保证键与格式一致；不引入替代框架 |
| 影响模块 | `formats/**` 与对应测试、`wenyi_core/config.py`、`config.yaml`、文档参考、`packages/ui/package.json`、`apps/*/package.json`、`pnpm-lock.yaml`、`tsconfig*`、i18n 字典与格式映射 |
| 前置条件 | L1-D 的测试基线；确认旧测试哪些断言在原生路径已有等价覆盖；确认取消 `epub_package.py` 中仅被死模块调用的辅助函数；确认无外部脚本依赖旧模块/依赖（`scripts/dev/language_catalog.py`/API 类型生成可能引用格式） |
| 潜在风险 | 删除死模块可能丢失有意义的边界断言；配置边界校验可能拒绝旧持久化值（需迁移/宽容读取）；移除前端依赖前确认无动态导入/规划中用途；TS 升级可能暴露新类型错误；删除本地化键可能破坏外部插件 |
| 测试要求 | 全量 Core 测试（在可用环境）+ 架构边界测试；配置边界：0/负值/旧值读取；前端 typecheck（双端）+ build + `test:frontend-boundaries` + E2E 相关；`docs:build`/链接检查；`git diff --check` |
| 预期收益 | 减少误导代码约 600 行与陈旧配置/依赖维护成本；统一工具链减少构建差异；降低认知负担且几乎不涉风险路径 |
| 优先级/层级/规模 | **P2（死代码/TS 依赖）–P3（配置注释）** / L1 / S–M（建议拆 3–4 个小 PR，逐个独立审阅） |

---

## 2. Level 2 — 模块级重构

### L2-A　Web 项目删除墓碑化与可恢复清理（TD-04）

| 项 | 内容 |
| --- | --- |
| 当前问题 | `PostgresRepository.remove_project` 先 rmtree 项目目录再删除 catalog 行，中间无持久化 deleting 状态；中途崩溃/部分删除后项目行仍在且 `initialized=true`，但源/章节目录缺失 |
| 证据 | `apps/api/wenyi_api/adapters.py:97-130`（`shutil.rmtree` → `dal.delete_project` → commit，活动任务检查先于 rmtree）；对照 `apps/desktop/backend/wenyi_desktop/local_backend.py:773-888` 的 `.deleting` 哨兵三步 |
| 修改目标 | 新增持久 `deleting`/tombstone（PG 列或专门表，项目列表/工作流/导出准入拒绝或忽略）；删除流程：标记 → 文件清理（可重试）→ 目录行删除；启动/定期恢复清理中途 tombstone；错误信息准确区分“活动任务/删除中/文件占用” |
| 影响模块 | `apps/api/wenyi_api/{adapters,dal,db/migrations,db/schema.sql,export_retention}.py`、`packages/backend/wenyi_backend/{routers/projects,project_service,execution/*,ports/*}.py`、Desktop 对齐检查、PG 集成测试 |
| 前置条件 | L1-D 真实 PG 测试与崩溃窗口用例；迁移脚本/兼容旧行；明确删除期间各读/写 API 的 HTTP 状态（如 409/410/404）；确认不改变 Desktop 现有哨兵语义 |
| 潜在风险 | 迁移与回滚；tombstone 与并发导出/下载/工作区发布竞争；删除失败后的残留清理不能误删复用路径；用户可见错误变化；与 Desktop 行为差异需测试 |
| 测试要求 | 真实 PG 测试：标记后模拟崩溃再恢复、rmtree 部分失败再重试、删除期间列表/读取/导出/新任务拒绝、并发删除与导出准入、旧 schema 迁移；文件系统故障注入；断言无目录/行不一致残留 |
| 预期收益 | 消除半删除项目的数据/可用性损坏窗口，提供可恢复清理；PG 与 Desktop 删除语义一致 |
| 优先级/层级/规模 | **P1** / L2（触及存储/路由/迁移） / M |

### L2-B　Desktop BabelDOC 插件信任链与生命周期（TD-05）

| 项 | 内容 |
| --- | --- |
| 当前问题 | 插件清单 `desktop-plugin.json` 仅经 HTTPS 取自上游 GitHub Releases，未签名/未固定公钥，清单内 SHA-256 只能防传输损坏；下载并启动的 bridge 以用户权限执行；旧安装与下载缓存不清理 |
| 证据 | `apps/desktop/backend/wenyi_desktop/plugin_packages.py:19-20,33-35,49-64,78-113,124-161`；`babeldoc_plugin.py:77-539,325-368,438-476`；测试/local plugin 状态见 `test_*babeldoc*`（审计未逐项读） |
| 修改目标 | 采用可独立验证的发布信任（独立签名清单/固定公钥或 pins）；校验版本单调/防回滚（按策略允许紧急撤销）；失败/降级路径清晰且不破坏现有 bridge；清理不再使用的安装与缓存；把上游依赖/个人是否自托管镜像写入运维文档 |
| 影响模块 | `apps/desktop/backend/wenyi_desktop/{plugin_packages,babeldoc_plugin}.py`、`routers/babeldoc_plugin.py`、相关测试与发布脚本/文档；UI 状态（TD-29 同步） |
| 前置条件 | 明确插件发布/签名密钥管理归属（不能把私钥放仓库）；L1-A 错误码/契约方向确认；旧版本插件兼容/回滚策略；若无法控制上游仓库，采用 pins/禁用自动 latest 的保守方案 |
| 潜在风险 | 密钥丢失/轮换导致无法更新；签名校验过严阻断旧用户；清理旧安装时误删运行中目录；网络失败/离线体验；不要将 AGPL bridge 代码并入主仓（保持进程隔离） |
| 测试要求 | 单元：有效/篡改/未知密钥/旧版本/降级/超大清单；解压路径/链接/大小上限回归；下载中断/哈希不匹配；安装切换失败恢复旧服务；旧安装清理不删活跃版本；集成 fake HTTPS/mirror；打包/真实 Tauri 冒烟（与 L2-I 协调） |
| 预期收益 | 降低“上游/GitHub 供应链被攻破→桌面 RCE”的高影响风险；移除上游仓库单点控制并明确个人版更新责任 |
| 优先级/层级/规模 | **P1** / L2 / M–L |

### L2-C　Desktop 凭据回显面收敛与控制面契约（TD-27、TD-29）

| 项 | 内容 |
| --- | --- |
| 当前问题 | ① 持 loopback token 的页面/攻击者可 `GET /desktop/credentials/{connection}/secret` 与 MinerU secret 读出手动保存的全部 API Key；token 在 `window.__WENYI_DESKTOP__` 可被 JS 读取；② Desktop 更新/插件控制路由 `include_in_schema=False`，前端手写类型/路径并匹配英文拒绝句；`update_backup_failed` 未映射，UI 显示通用失败 |
| 证据 | `wenyi_desktop/routers/credentials.py:70-79`、`routers/external_credentials.py:50-58`、`local_credentials.py:223-241,402-405`、`apps/desktop/src/main.rs:152-165,439-444`；TD-29：`updates.py:152`、`routers/babeldoc_plugin.py:10`、`desktop.d.ts` 仅 11 path、`BabeldocPlugin.tsx:37-54`、`DesktopUpdates.tsx:25-38`、`ipc-errors.ts:15`、`updates.rs:700,812` |
| 修改目标 | 凭据：默认不再向渲染层返回明文 secret，改为后端代理验证/写覆盖（或显式短期一次性确认并限域）；明确 token/证书存储与 XSS 威胁模型、CSP 依赖审核；契约：为 Desktop 控制路由生成专用 schema/TS 类型（运行时 OpenAPI 仍隐藏），用稳定错误码替代文本匹配，补齐备份失败等 UI 映射 |
| 影响模块 | `wenyi_desktop/routers/{credentials,external_credentials,babeldoc_plugin}.py`、`updates.py`、`local_credentials.py`、`schema_export.py`；`packages/shared-schema`、`scripts/contract/*`、`apps/desktop/frontend/src/{ProviderConnections,Credential*,MinerUCredential,BabeldocPlugin,DesktopUpdates,transport,ipcError}.tsx/ts`、`apps/desktop/src/main.rs`（如 token 传递调整） |
| 前置条件 | TD-29 的 schema-only app 生成方案（保留 OpenAPI 隐藏策略，更新 `test_offline_schema.py`）；凭据产品流程确认（验证 key 可用后端 `ping`，避免回显）；与 L1-A token 注入/权限加固协调；E2E mock 同步 |
| 潜在风险 | 移除 reveal 会改变现有“查看已存 key”UX；凭据注册/重命名/连通性流程需完整回归；schema 生成若把内部路由暴露给主 app 违背既有保密测试；原生英文消息变化影响其它消费者；跨进程 token/CSP 调整的安全回归 |
| 测试要求 | API：secret 路由移除/拒绝或显式授权确认；错误 Origin/缺 token/错 token 拒绝；保存/验证/重命名/删除凭据全流程；schema 快照覆盖每条前端调用路径、为 schema 测试补 hidden 路由集合；Playwright：备份失败显示专用消息、插件拒绝码显示本地化文案；Rust IPC 错误码对齐；CSP/打包 WebView 冒烟（nightly） |
| 预期收益 | 缩减凭据泄露与 XSS/供应链提权面；消除 Desktop 控制面“文案一改就坏”的契约漂移，备份等关键错误可见 |
| 优先级/层级/规模 | **P2** / L2（凭据流程部分 L3） / M |

### L2-D　Rust↔Python 升级/备份契约固化（TD-07）

| 项 | 内容 |
| --- | --- |
| 当前问题 | Rust `migration/backup.rs` 写 `MANIFEST.json`/`.upgrade-attempt.json` 与快照，Python `updates.py` 独立校验/恢复/清理并维护同一 schema 的常量/阶段；Rust 读取侧未使用；测试两侧各自合成数据，无跨语言 roundtrip 测试 |
| 证据 | `apps/desktop/src/migration/backup.rs:63-122,169-277,404-436`、`apps/desktop/src/migration/mod.rs:19-25`、`apps/desktop/backend/wenyi_desktop/updates.py:191-303,380-715,733-825`、`apps/desktop/backend/tests/test_desktop_upgrade_recovery.py:29-68`（Python 自造 snapshot） |
| 修改目标 | 固化跨语言 fixture（Rust 写真实 snapshot/manifest → Python 验证/恢复；Python 生成 backup-plan → Rust snapshot/install 消费）；共享 schema 说明/常量生成（或最小共享文档+校验器）；覆盖 schema 版本未知/旧版/损坏/部分写入/恢复中断；保留现有恢复安全边界（路径/链接/哈希/磁盘余量/阶段） |
| 影响模块 | `apps/desktop/src/migration/*`、`updates.rs`、`wenyi_desktop/updates.py`、Desktop 测试与 CI（打包/nextest/pytest 协作步骤） |
| 前置条件 | L1-D 的 CI 测试入口；确定 fixture 生成与存放位置（仓库外生成/小 fixture 提交或 CI 生成）；先补测试，不改恢复算法；与 L1-C 的个人更新源治理分开推进 |
| 潜在风险 | 改动关键恢复路径引入数据丢失/启动失败；fixture 若脱敏不完整可能暴露本地路径；跨语言版本矩阵成本；时间/磁盘空间依赖使测试不稳定（用临时目录/受控时钟/模拟空间） |
| 测试要求 | CI 一步生成 Rust snapshot → Python 校验/恢复 → 读取并核对数据/哈希；反向 Python 计划 → Rust 验证；损坏/截断/未知 schema/篡改哈希/路径穿越/链接/磁盘不足/阶段位残留全部断言拒绝或安全恢复；现有 Rust 单测、Python 单测与集成保持 |
| 预期收益 | 消除升级/回滚最关键时刻的“双实现漂移”隐患；为后续备份格式演进提供安全网；提高用户数据安全保障 |
| 优先级/层级/规模 | **P1** / L2（跨语言测试+契约固化） / M |

### L2-E　存储/锁/缓存局部一致性包（TD-11、TD-15、TD-16）

| 项 | 内容 |
| --- | --- |
| 当前问题 | ① PostgreSQL 会话锁重入仅按 adapter 实例线程本地识别，新实例同 scope 嵌套会阻塞于 `pg_advisory_lock`；存储异常/回滚语义不一致；② SQLite 每次打开新连接执行 `quick_check`，修订历史用本地偏移文本按字典序排序；③ BabelDOC 提取缓存有 `<cache>/babeldoc_extract.json` 与 `<cache>/<sha>/babeldoc_extract.json` 两布局可能冲突 |
| 证据 | TD-11：`storage_pg.py:82-130`、`locks.py:54-69`、`storage_pg.py:529-536`/`sqlite.py:1037-1042`、`run_store.py:216-245`/`sqlite.py:376-405`、`storage_pg.py:587-644`；TD-15：`sqlite.py:279,895,950,998,1243`、`local_backend.py:357-383,520-591`；TD-16：`pdf_babeldoc.py:392-435`、`formats/documents.py:209,220`、`segmenter.py:95`、`input_preparation.py:125-130` |
| 修改目标 | PG 锁：对跨实例同 scope 重入增加检测或有限等待超时→明确 `LockBusy`，补齐多后端锁/异常契约测试；SQLite：quick_check 降频/缓存并按文件身份失效，历史时间统一 UTC/排序键（兼容旧格式）；BabelDOC 缓存统一单一路径方案（源哈希+页选择+版本），旧路径只读兼容 |
| 影响模块 | `storage/{sqlite,locks,run_store,protocol}.py`、`apps/api/wenyi_api/storage_pg.py`、`apps/api/wenyi_api/export_retention.py`、`wenyi_backend/execution/*`、`apps/desktop/backend/wenyi_desktop/local_backend.py`、`formats/ingest/{pdf_babeldoc,segmenter}.py`、`formats/documents.py`、对应测试 |
| 前置条件 | L1-D 的真实 PG、SQLite 与服务测试；先确认没有调用方依赖旧 BabelDOC 缓存文件格式（保留读兼容）；清理旧 SQLite 时间戳的迁移/兼容读取方案需评估；锁超时阈值/异常映射需与 HTTP 层统一（TD-12 契约） |
| 潜在风险 | 引入锁超时可能改变长等待语义（需区分合法排队与重入死锁）；quick_check 缓存若失效检测不严可能漏损坏；历史时间排序变更需兼容旧行；BabelDOC 旧缓存变为未用、升级后首次可能重新调用/费用；PG 锁语义影响所有 API/worker |
| 测试要求 | 真实 PG：同线程跨实例嵌套锁拒绝/超时、嵌套不同 scope 顺序、并发写/导出锁；SQLite：迁移旧时间戳后顺序正确（跨偏移/夏令时）、quick_check次数减少且损坏仍能检测；BabelDOC：SDK/pipeline 同缓存根交叉使用、不同 pages 选择不覆盖、并发读写安全、旧缓存兼容读取；三存储契约矩阵回归 |
| 预期收益 | 消除潜在死锁和跨后端语义漂移；显著降低 SQLite 打开开销与时间顺序 bug；避免 BabelDOC 重复抽取/缓存踩踏（成本/可靠性） |
| 优先级/层级/规模 | **P2** / L2（锁/异常契约统一部分延伸到 L4） / M–L（建议拆 3 个小 PR：PG 锁、SQLite、BabelDOC 缓存） |

### L2-F　空/空白 target 导出语义统一（TD-17）

| 项 | 内容 |
| --- | --- |
| 当前问题 | `target is None` 表示未译、`""` 是合法已完成译文，但导出层 `_seg_text`、Rust DOCX `Segment::target`、BabelDOC `_fillback_text` 把空/空白 target 回退为源文；SDK `documents.write` 与 `editing` 允许空 target，行为不一致 |
| 证据 | `formats/assemble/writer_common.py:_seg_text`；`packages/core/rust/src/docx/project.rs:66-71`；`formats/ingest/pdf_babeldoc.py:_fillback_text`；`formats/assemble/epub_native.py`（经 `_seg_text`）；对照 `formats/documents.py:write`、`editing/models.py:TargetEdit`、`AGENTS.md` 不变量 |
| 修改目标 | 明确产品语义并统一实现：建议 `target is None` 才回退源文，**空白/空串 target 原样导出**（单语空段落/双语源对照）；如担心历史数据中误存空串，提供显式设置/迁移而非隐式回退；把规则集中为共享契约/常量并在 Python/Rust/文档一致 |
| 影响模块 | `formats/assemble/{writer_common,epub_native,html_writer,docx_writer,pdf_writer}.py`、`rust/src/docx/project.rs`、`formats/ingest/pdf_babeldoc.py`、`editing/*` 导出、`formats/documents.py`、`tests/test_{assemble,epub*,docx*,pdf*,editing}.py`、格式文档 |
| 前置条件 | 产品确认语义（会改变现有含 `""` 项目的导出结果）；L1-D 对应格式空 target 基准测试；核对双语“源文==译文跳过”逻辑（`writer_common.py:205-216`、`export.rs:148-160`、`project.rs:355-383`）以避免空串导致遗漏对照；确认 PDF/EPUB 模板回填对空段的安全处理 |
| 潜在风险 | 旧项目若曾因空 target 依赖源文回退会出现空白输出；Rust/Python 两侧不同步会产生格式输出分歧；缓存/校验摘要（`target_digest` 等）对空段行为；需要版本/迁移说明 |
| 测试要求 | 空字符串/纯空白/`None` 三态在 EPUB（模板/生成）、HTML、DOCX、TXT/MD、PDF（BabelDOC）单语/双语导出；`editing` 清空段落再导出；Rust/Python 输出一致性（已有 parity 套件扩展）；SDK `documents.write` 对照；`target_before_polish` 等字段不受影响 |
| 预期收益 | 消除“用户明确清空译文却被源文覆盖/看似未翻译”的语义混淆；统一 SDK/CLI/Web/Desktop 导出行为，减少格式间差异 |
| 优先级/层级/规模 | **P2** / L2（需产品决策） / S–M |

### L2-G　导出取消协作与 Desktop 工作流并发上限（TD-13、TD-14）

| 项 | 内容 |
| --- | --- |
| 当前问题 | ① `exporting.run` 用 `asyncio.shield`：取消/超时必须等完整渲染+发布后才释放 worker，长 PDF 占用槽位；失败/取消的私有 `<exports>/<export_id>/` 输出目录无自动清理；② Desktop `LocalRuntime.enqueue` 对每个非导出任务直接 `create_task`，无全局工作流并发上限/背压，每任务新线程或子进程+DB 池+SQLite quick_check |
| 证据 | `packages/backend/wenyi_backend/execution/exporting.py:122-131`、`:56-58,99-107`、`apps/api/wenyi_api/export_retention.py`、`local_backend.py:1311-1395`；`apps/desktop/backend/wenyi_desktop/local_runtime.py:242-272,538-571`、`workflow_child.py:94-149` |
| 修改目标 | 导出：定义取消/超时协作（渲染内部检查取消点、可安全丢弃临时输出；PDF/BabelDOC 外部调用支持中断/隔离进程）、终态失败/取消/陈旧目录的持久清理 sweep（不碰活跃/已发布/租阅文件）；Desktop：全局工作流并发信号量/等待队列（默认保守、可配置）+ 状态/排队反馈 + 有界关闭期限与测试 |
| 影响模块 | `wenyi_backend/execution/{exporting,runner,process}.py`、`packages/backend/wenyi_backend/routers/export.py`、`apps/api/wenyi_api/{workers,adapters,export_retention}.py`、`wenyi_desktop/{local_runtime,local_backend,main}.py`、导出相关前端状态；相关测试/CI |
| 前置条件 | L1-D 的取消/失败/清理与并发测试；明确 Desktop 期望并发数/内存预算（默认可能是 1–2）；清理 sweep 需与 export-history/lease 锁顺序定义；PDF 外部 bridge 取消策略需与格式负责人确认；不改变已成功导出产物与历史保留上限 |
| 潜在风险 | 取消协作改动可能截断正在写入的文件（必须临时文件+原子发布）；清理可能误删活跃渲染/正在下载文件；限制并发改变 UX（任务排队/舍入错误）；Desktop 关闭等待/强制杀子进程的清理需避免孤儿；任务状态/重试语义变化 |
| 测试要求 | 渲染中取消/超时在协作点快速停止且不发布半成品；失败/取消/崩溃后残留目录被安全清理；活动渲染不被 sweep 删除；并发准入/排队/公平/关闭超时；真实/模拟长渲染与 Arq timeout；Desktop 多项目并发饱和与恢复；租约下载中清理跳过 |
| 预期收益 | 释放 worker 槽位、避免磁盘慢性泄漏；Desktop 在大量项目/任务下保持响应与可预测内存；关停更可控 |
| 优先级/层级/规模 | **P2** / L2（导出取消涉及外部渲染协作，部分 L3） / M |

### L2-H　LocalBackend/存储适配器拆分与工作区历史瘦身（TD-23、TD-19）

| 项 | 内容 |
| --- | --- |
| 当前问题 | ① `LocalBackend`（~1,402 行）混合 repository/Storage 工厂/路径准入/删除/导出保留/进度/凭据辅助，且与 Web `dal.py`/`adapters.py` 逻辑分叉（如导出 admission 去重仅 PG 有）；`SqliteStorage`（1,290 行）与 `PostgresStorage`（913 行）实现巨大协议；② 工作区 publication 每条记录保存 before/after 整本/段落图片，`_records` 读取全部 publication JSON，历史随修订/发布线性膨胀 |
| 证据 | TD-23：`apps/desktop/backend/wenyi_desktop/local_backend.py:87,773-888,1311-1453`、`storage/sqlite.py:103-1392`、`apps/api/wenyi_api/storage_pg.py:47-959`、`storage/run_store.py:183-833`、`review/run_store.py:17-485`、`apps/api/wenyi_api/{dal,adapters,export_retention,segment_history}.py`；TD-19：`editing/publication.py:22-42,283-366`、`editing/workspace.py:77-84,154-180,188-205,267-315` |
| 修改目标 | 先按职责拆 `LocalBackend` 为协作组件（项目目录库、任务/导出服务、路径准入/删除、导出发布/保留、进度落盘）而保持公共方法/路由不变；对齐 Web/Desktop 的导出 admission 等语义（共享 ports/纯逻辑）；SQLite/PG 适配器按能力拆分并抽公共纯逻辑。工作区：publication 大对象改为内容寻址引用/去重（复用 `snapshot.save_object`），记录只存引用；增加缓存索引与保留/压缩策略，保持旧记录可读 |
| 影响模块 | `apps/desktop/backend/wenyi_desktop/{local_backend,local_runtime,config_rebuild}.py`、`wenyi_core/storage/{sqlite,run_store,workspace,artifacts}.py`、`apps/api/wenyi_api/{storage_pg,dal,adapters,export_retention,segment_history}.py`、`editing/{publication,workspace,snapshot}.py`、相应测试与架构边界 |
| 前置条件 | L1-D 测试基线（尤其真实 PG/Desktop 回归）；TD-11 锁/异常语义先定义；TD-19 需先分析旧 publication JSON 兼容性与性能基线；一次只拆一个协作边界，保留原公开 API；不在本项引入新存储/框架 |
| 潜在风险 | 拆类导致导入/调用路径变化影响 tests/外部；Web 与 Desktop 语义对齐可能改变现有行为（如排队导出去重）；SQLite/PG 大改隐藏锁/事务边界回归；publication schema 变化需兼容旧记录/恢复/undo；缓存失效不全会读旧数据 |
| 测试要求 | 现有 `test_local_backend.py`/`test_local_runtime.py`/`test_storage_pg_*`/`test_sqlite_storage.py`/`test_workspace_publication.py`/`test_editing.py` 全回归；新增 parity 用例（同一操作 Web/Desktop 语义一致）；多 publication 性能/内存基准与 undo/恢复等价；旧 publication JSON 可读；架构边界测试更新（只减不增） |
| 预期收益 | 降低两大平台持久化/运行器的认知与修改成本；减少分叉 bug；显著降低长期工作区延迟与磁盘增长 |
| 优先级/层级/规模 | **P2** / L2（结构拆分为主，共享端口部分属 L4） / L（分 4–6 个小 PR） |

### L2-I　CI/打包覆盖与构建可靠性（TD-32、TD-33）

| 项 | 内容 |
| --- | --- |
| 当前问题 | ① 无 JS/TS lint/format、Rustfmt/Clippy；Playwright cache key `1.63.0` 与实际 `1.65.1` 不一致；PR 仅改 Core/backend 时跳过 Desktop sidecar/PyInstaller/installer 打包；无真实打包 WebView/OS 自动化验收；E2E `retries:1` 与集成 `--reruns 1` 可能掩盖 flake；macOS 打包仅发布时；② `build.rs` 依赖 `git ls-files` 与 `uv`，非封闭构建；macOS `minimumSystemVersion 10.14` 与前端 Safari 15.4/WebKitGTK 2.36 基线冲突 |
| 证据 | TD-32：`.github/workflows/tests.yml:248,388`、`desktop.yml:19-38,82-106` 等 path filter/tier、`apps/web/playwright.config.ts:57-58`、无 ESLint/Biome/rustfmt/clippy 配置、`docs/development/desktop.md:437-448`；TD-33：`apps/desktop/build.rs:20-25,32-37,90-106`、`scripts/dev/desktop.mjs:55-122`、`apps/desktop/tauri.conf.json:31`、`apps/web/vite.config.ts:94-96`、`apps/desktop/frontend/vite.config.ts:14-16` |
| 修改目标 | 增量加入 lint/format/Rustfmt/Clippy（先基线 allowlist 不阻断再收紧）；修 cache key；为 Core/backend 变更加 sidecar 打包 smoke/nightly；增加 Windows/Linux 打包应用真实 WebView 冒烟（macOS 发布前）；分离/记录 flake 重试，不将其计为一次通过；记录/升级 macOS 最低版本与前端基线一致；评估把版本输入/`git ls-files` 从普通构建解耦（保留发布身份校验） |
| 影响模块 | `.github/workflows/*.yml`、`justfile`、`package.json`/各 pyproject/tsconfig/Cargo 配置、`apps/desktop/build.rs`、`scripts/dev/*`/release 脚本、docs、测试/CI 缓存 |
| 前置条件 | 需要维护者确认 macOS 最低支持版本（产品决策）与是否接受新增工具链门禁；评估 CI 时间/成本；不改变发布版本身份语义（见 `release_version.py` 约束）；与 L2-D/L1-C 发布治理分开审阅 |
| 潜在风险 | 首次引入 lint/Rustfmt 产生大 diff/大量告警；新打包含测试增加 runner 时间/flake；`build.rs` 解耦若不慎会让 dev 构建误标版本；提高最低 macOS 会流失旧用户；真实 WebView 自动化在 CI 环境不稳定需隔离 nightly/发布门禁 |
| 测试要求 | 局部验证 CI 配置（lint baseline、cache key、path filters 变更后用样例 PR/act 或分支试跑）；Rustfmt/Clippy 在固定工具链下运行；sidecar smoke 在 Core 改动 PR 触发；打包应用在 Windows/Linux nightly 启动+一个 IPC+关闭无残留；macOS 最低版本真机/WKWebView 验证；`build.rs` 无 git/无 uv 归档构建测试（若决定支持） |
| 预期收益 | 提前发现打包/跨语言隐藏依赖/风格回归；flake 可见；构建可复现性提高；减少“发布时才发现”问题 |
| 优先级/层级/规模 | **P2（TD-32 CI 缺口）/ P3（TD-33 构建/兼容）** / L2（工具链/CI 工程） / M（分多阶段） |

### L2-J　去重与前端/运维小修包（TD-30、TD-31、TD-36）

| 项 | 内容 |
| --- | --- |
| 当前问题 | ① Review 轮次与 Autofix 验证各有一份近乎相同的 fixer job 准备（上下文 4 邻域/术语/trace 缓存/resumable/失败记录）；② 前端查询失效/轮询是隐式跨文件协议，`chapterIssues` 不在 `snapshotKeys`/WS 映射，留有过期 `"review"` key，19 处轮询字面量；③ `/health` 恒 200；`queue._pools` 不关闭；`Settings()` 模块导入求值；剩余 ambient `current_context()` 调用；`DesktopSettings.guard(exclusive=False)` 仍取写事务；async 路由内同步 DB 调用阻塞事件循环；`storage.locks._HELD_LOCKS` 无显式锁 |
| 证据 | TD-30：`pipeline/review/review_rounds.py:281-398` vs `pipeline/autofix/autofix_verification.py:50-283`；TD-31：`packages/ui/src/lib/{projectQuery,ws}.ts`、`ChapterProofreading.tsx:93-99`、`ContentsPage.tsx:124-128`；TD-36：`routers/health.py:12-25`、`apps/api/wenyi_api/queue.py:13-29`、`config.py:26-55`、`wenyi_backend/routers/dependencies.py:16`、`source_upload.py:55-67`、`model_registry.py:36`、`wenyi_desktop/settings.py:35-38`、`storage/locks.py:65-82`、`job_service.py:48-69`/`routers/export.py:58-65` |
| 修改目标 | 抽 `FixerJobRunner` 参数化 operation/trace 前缀/digest（保持缓存文件/ID 兼容）；前端建类型化 query key 工厂与单一事件→失效/轮询策略表，修复 `chapterIssues`/清残留 key；健康检查拆分 liveness/readiness；App 关闭时关闭 Redis pool；Settings 工厂化；把剩余 ambient 读取改显式传入；`settings.guard` 只读路径用读事务；同步 DB 调用移出事件循环；`_HELD_LOCKS` 加锁或换并发安全实现 |
| 影响模块 | `pipeline/review/review_rounds.py`、`pipeline/autofix/autofix_verification.py`；`packages/ui/src/lib/*` 与各 feature；`apps/api/wenyi_api/{routers/health,queue,config,main,adapters}.py`、`packages/backend/wenyi_backend/{routers/*,job_service,source_upload,model_registry,execution/*}.py`、`apps/desktop/backend/wenyi_desktop/{settings,local_backend,local_runtime}.py`、`storage/locks.py` |
| 前置条件 | TD-30：现有 fixer trace 文件/恢复测试；TD-31：前端 E2E/边界测试，与缓存协议兼容迁移；TD-36：明确 HTTP 健康语义与部署探针、删除/关闭生命周期顺序、线程池容量评估；与 TD-11/TD-12 锁契约协调 |
| 潜在风险 | TD-30 细微差异（trace 前缀/issue fallback/reference digest）若合并失当会改变恢复/缓存命中；TD-31 失效表漏键或过度失效（性能）；health 行为改变影响探针；`guard` 改读事务可能遇到调用方在”读 guard”中写（需审计）；移出事件循环若引入并发事务顺序变化；pool 关闭顺序 |
| 测试要求 | TD-30：两调用点参数化 trace/缓存/恢复/进度等价；TD-31：事件→key 表驱动测试、`chapterIssues` 完成后刷新、E2E 前后台/完成/恢复场景、无额外空闲请求；TD-36：无 token/DB 不可用时 readiness 状态、连接池关闭、health 生命周期、Settings 工厂读取环境、移除 ambient 后单测无 context 也可跑、无效 worker 线程提交并发场景、异步路由并发准入不阻塞心跳；设置/凭据路由并发读写不出现误报 busy |
| 预期收益 | 减少 fixer 逻辑分叉；前端数据新鲜度可预期、失效规则可审计；运行时可观测/生命周期更稳、事件循环不再被同步 DB 阻塞、ambient 状态与伪全局问题下降 |
| 优先级/层级/规模 | **P2（TD-30/31/36 的异步阻塞与 health）/ P3（其余）** / L2（ambient/端口部分可延伸 L4） / M（拆多个独立小 PR） |

---

## 3. Level 3 — 核心业务流程重构

### L3-A　用量账本协调器共享 client 正确性（TD-03）

| 项 | 内容 |
| --- | --- |
| 当前问题 | `UsageCoordinator.flush` 以实例内存 `_checkpoint` 对共享 `LLMClient.usage_summary()` 做增量再累加持久账本；两个长期存活 coordinator 共享同一 UsageTracker 交替 flush 时，后 flush 的陈旧 checkpoint 会把前一个已发布的增量再次计入；文件后端 `prepare_usage_commit` 成功后到 `_checkpoint=current` 更新之间异常也可重放 |
| 证据 | `pipeline/run/runtime_usage.py:31-81`（构造快照、recover、delta、prepare、两级 state_lock、更新 checkpoint）；`pipeline/run/runtime.py:52-55` 与 `pipeline/workflow.py:138-147`（新 coordinator/client 关系）；`tests/test_runtime_usage.py:39-66,163-216`（未覆盖共享 tracker 两 coordinator 与 prepare 后异常）；`storage/run_store.py:722-768`、`sqlite.py:1156-1193`、`storage_pg.py:686-722` |
| 修改目标 | 让账本身份/增量与持久账本基线绑定而非仅依赖新 coordinator 的内存 checkpoint（例如客户端按 coordinator/epoch 记录序列、或用持久 ledger 的 last-published 作为基准）；或强制/共享每 client 唯一 coordinator；任何异常中断后可幂等恢复且不重复计入；保留当前“只在 flush 时推进/按调用累计”语义与多后端事务模型 |
| 影响模块 | `pipeline/run/runtime_usage.py`、`pipeline/run/runtime.py`、`pipeline/workflow.py`、`llm/base.py`/`llm/usage.py`（跟踪器/epoch 辅助，如需）、`storage/{protocol,run_store,sqlite}.py`、`apps/api/wenyi_api/storage_pg.py`、`pipeline/review/review_workflow.py`/`review_autofix.py` 的 flush 调用、`tests/test_runtime_usage.py`/`test_file_storage.py`/`test_sqlite_storage.py`/`test_storage_pg_integration.py` |
| 前置条件 | L1-D 先补“共享 tracker 两 coordinator 交错”“prepare 后异常”“崩溃后重放”失败测试；明确是否公共 SDK 支持共享 client 多 runtime（若是必须修；若契约禁止应在 API 层断言）；设计账本 schema/版本兼容（旧 `usage-pending.json`/`usage.json` 可读） |
| 潜在风险 | 改动用量 journal 协议若迁移失误可能丢失已发生用量（比双计更糟）；PG/SQLite/File 三后端事务/锁语义不同；对已有并发 flush 测试的假设变化；review/autofix 分别记 review 与书账本路径需要一致；客户端并发新增记录时的原子增量可能改变接口 |
| 测试要求 | 新增共享 tracker 两 coordinator 双顺序交错 flush（不双计、不丢失）；同 client 多线程并发 record+flush；prepare 成功→异常→恢复的每一中断点；File/SQLite 真实写+PG 集成（有服务）；旧 journal/账本升级；review + book 双账本；与现有 `test_runtime_usage.py` 全回归 |
| 预期收益 | 修正确认的计费/成本统计重复风险（条件性高影响）；巩固“用量账本只合并一次”不变量；为未来会话并行/共享 client 提供可靠基础 |
| 优先级/层级/规模 | **P1** / L3 / M |

### L3-B　`run_steps` 单书锁边界与章节写入模型（TD-10）

| 项 | 内容 |
| --- | --- |
| 当前问题 | `Orchestrator.run_steps` 对 `translate+review+assemble` 先调用 `self.run()`（其内部 prepare→加锁→翻译→释放），随后再 `with store.lock()` 执行 review/assemble；阶段间窗口可被另一写者进入。翻译/autofix 在内存中持有整章对象并整体 `save_chapter`，若未来调用方仅持 `state_lock` 改其它段，会被整章回写覆盖（当前 Web 手工编辑经 `project_write` 会在活动锁期间 409 拒绝，风险主要集中在阶段间隙/新调用者） |
| 证据 | `pipeline/orchestrator.py:232-348`（`run_steps`→`run`→`_finish_steps_locked`）；`pipeline/translate/translation.py:243-316,432-444`；`pipeline/autofix/autofix_publish.py:47-88`；`packages/backend/wenyi_backend/{project_service.py:40-53,execution/runner.py:191}`、`routers/review.py:133-158`、`routers/chapters.py:232+`；`storage/{run_store,sqlite,protocol}.py` 的 `save_chapter` |
| 修改目标 | 提供实体上的单锁流水线：把阶段内部实现改为 unlocked 版本，`run_steps` 全程持一次 `store.lock()`；保留 `run()`/`run_review()`/`run_assemble()` 单阶段锁语义与外部 API；为章节写入增加显式的冲突/合并模型（按段保存或 CAS 版本），至少在 autofix/translation 整章写前校验未覆盖状态；文档化调用者必须持书锁与 API 路由锁语义 |
| 影响模块 | `pipeline/orchestrator.py`、`pipeline/{translate/translation,autofix/autofix_publish,autofix/review_autofix,review/review_workflow}.py`、`storage/{protocol,run_store,sqlite}.py`、`apps/api/wenyi_api/storage_pg.py`、`wenyi_backend/execution/runner.py`、`routers/{review,chapters}.py`、测试 `test_orchestrator_contract.py`、`test_review_autofix.py`、`test_workspace_publication.py` 等 |
| 前置条件 | L1-D 锁计数/并发写失败测试；明确锁持有时间增长（整段 review/autofix 可能长）对 UI/取消/超时的影响；确认所有内部服务无再入 `store.lock()`（否则自锁/重入问题）；决定章节级 CAS/合并是否纳入本项或拆出 |
| 潜在风险 | 单锁时间变长增加其它请求 409/排队；改造内部函数时遗漏某阶段锁/双重锁；章节级 CAS 触及所有写者（Web、Desktop、CLI、editing 发布）与历史/版本字段；取消/恢复期间锁释放语义变化；与 `run_assemble` 快照导出路径混淆 |
| 测试要求 | orchestrator 契约测试断言 translate/review/assemble 在单一 `store.lock` 作用域内执行；fake storage 统计锁深度；并发第二 runner/编辑请求在阶段间被拒或不产生覆盖；autofix/translation 在模拟并发人工编辑下不丢其他段（按决定：拒绝或合并）；单阶段 API 行为、恢复、锁异常传播回归 |
| 预期收益 | 消除多阶段调用的阶段间隙竞态；使章节写入的并发契约清晰可测试，为后续共享存储/自动修复发布提供安全保障 |
| 优先级/层级/规模 | **P2** / L3 / M |

### L3-C　缓存身份版本化与 LLM 输出协议统一（TD-24、TD-25）

| 项 | 内容 |
| --- | --- |
| 当前问题 | ① 多个派生缓存各自手工拼哈希并带零散版本号，缓存身份硬编码 `"ja"`/`"full"`/`incremental_note_view=1` 等字面量，与渲染实际条件（`glossary/rendering.py:29`、`review/evidence.py:251`）可能漂移；② 模型 JSON 输出修复策略不一致：reviewer/fixer/action loop/history 用 strict+safe，翻译/润色/分析/标题/术语抽取用 loose，可能接受结构损坏响应；③ provider 通用层 `_openai_compatible.base_request_kwargs` 在 JSON 模式追加提示指令，游离于 `PolicyPlan`/提示身份之外 |
| 证据 | `pipeline/translate/precision.py:192-207`、`pipeline/review/review_workflow.py:62-125`、`pipeline/prepare/preparation.py:250-266`、`prepare/book_understanding.py:92-104,162-166`、`steps/agents/glossary_extractor.py:195-203`、`i18n/policy/models.py:140-203`；`llm/json_parser.py:23-35,91-116`、`llm/base.py:151-160`、`steps/agents/base.py:104-118`、`reviewer.py:145-174`、`review_fixer.py:294-310`、`review_actions.py:263-303`、`translator.py:152-177`、`title_translator.py:34`；`llm/providers/_openai_compatible.py:38-58` |
| 修改目标 | 抽 `CacheIdentity`/`GlossaryIdentity` 助手，由配置/策略派生 reading/note/review 模式与版本号；所有派生键集中注册/文档化，语义变化走显式版本升级与迁移；统一模型 JSON 解析入口，按任务声明允许的 `repair_kind`（建议产品/审阅关键任务拒绝 structural）；把 provider 固定 JSON 前缀纳入统一请求身份/测试，或在架构文档中明确其不参与本地缓存身份的边界并固定测试 |
| 影响模块 | `i18n/policy/{models,resolver,overrides}.py`、`glossary/rendering.py`、`review/evidence.py`、`steps/agents/{base,glossary_extractor,reviewer,review_fixer,review_actions,translator}.py`、`llm/{json_parser,base,providers/_openai_compatible}.py`、上述缓存调用点；测试 `test_prompt_cache_prefix.py`、`test_review_*.py`、`test_translator.py`、`test_title_translation.py`、`test_glossary_agents.py`、`test_llm_json_modes.py`、`test_precision_*` |
| 前置条件 | 先建立/确认每个派生缓存的版本测试与提示字节 golden（至少核心模板）；确定是否允许“有意使旧缓存失效”的发布窗口与公告；确认各任务 JSON 修复接受策略的产品决策；模型/策略/字段序列化字符串保持兼容（AGENTS 约束：除非有意改变语义，重构前后请求逐字节一致）；可结合 L1-D 的 prompt byte golden |
| 潜在风险 | 统一哈希版本会使用户现有 analysis/digest/synopsis/precision/review 缓存全部失效并重新调用模型（成本/耗时）；严格 JSON 校验可能让以前“修复后可用”的 provider 响应失败增多；provider 提示纳入身份可能使当前缓存全部变化；改动 `PolicyPlan` 逻辑影响所有任务 |
| 测试要求 | 各任务缓存身份：同输入稳定、源语言/notes/reading/策略变化→变化、schema 版本写入/旧版可识别或明确失效；模板+tool 描述+JSON 后缀的提示字节 golden；坏 JSON 分级用例（截断/多尾/结构破坏）逐任务断言接受/拒绝行为；review 恢复/推理快照回归；评估对 token 用量与失败率影响（不动真实模型时说明限制） |
| 预期收益 | 缓存行为可审计、可版本化迁移，防止误用不匹配的审阅/译文草稿；审阅/修复质量与安全标准统一；模型可见请求身份一致 |
| 优先级/层级/规模 | **P2** / L3（需协调的语义决策） / M–L（拆缓存身份/JSON 策略/prompt 身份 3 个子 PR） |

### L3-D　Review 恢复策略、记录锁与核心流程拆分（TD-26、TD-22 的 Review 部分）

| 项 | 内容 |
| --- | --- |
| 当前问题 | ① `ReviewService._open_session` 只在最新 completed/eligible 时跳过，否则 `find_resumable` 可能恢复更早的 failed/interrupted 匹配 review，不检查更新但不匹配的 review；`failed` 可恢复且 chunk 缓存可能遮蔽失败路径；`ReviewRunStore` 锁为实例级、`_active_round` 为实例属性，多实例/多线程写同一 review 无共享协调（当前依赖外层书锁）；② Review 核心方法过大：`ReviewChunkService.review_chapter` 404 行（嵌套 `review_once` 256 行）、`ReviewActionLoop.run` 255 行、`ReviewRoundService.propose_review_patches` 223 行、`ReviewService.run_session` 204 行、`ReviewConflictArbiter.arbitrate` 174 行、`ReviewFixer.propose` 165 行等 |
| 证据 | `pipeline/review/review_workflow.py:191-244,246-449`、`review/run_store.py:17-45,65-80,187-194,406-441,455-485`、`pipeline/autofix/review_autofix.py:55-87`、`tests/test_review_*.py`；度量见 `architecture-audit.md` §0.3/C.1、`technical-debt-inventory.md` TD-22/TD-26 |
| 修改目标 | 明确恢复契约（仅最新 review 可恢复 / 旧 review 需显式指定或记录抑制原因；`failed` 状态分类可恢复 vs 终止；缓存命中不得掩盖已修复路径）；为 review 目录提供共享锁（进程级 registry 或 storage 锁）；把 round 作为显式上下文/参数；将 `review_chapter` 拆为 chunk scanner/adaptive planner/trace/event buffer 组件，`ReviewActionLoop.run` 拆 replay/turn/evidence/finalize，保持事件顺序/缓存 ID/输出 JSON 字节一致 |
| 影响模块 | `pipeline/review/{review_workflow,review_chunks,review_rounds,review_results,review_checkpoint}.py`、`steps/agents/{review_actions,review_loop,review_fixer,review_arbiter,reviewer}.py`、`review/{run_store,session,evidence}.py`、`pipeline/autofix/review_autofix.py`、`test_review_*`、`test_orchestrator_review.py`、`test_review_autofix.py` |
| 前置条件 | L1-D 增加混合 review 状态/缓存遮蔽/双实例并发/trace 恢复测试；先固定事件顺序、issue id、冲突分组、trace 文件路径/内容的 golden 或不变量测试；确认外层书锁覆盖所有生产入口（与 L3-B 协调）；不改变 review 只读/autofix 显式发布不变量 |
| 潜在风险 | 拆函数时缓存 ID、事件排序（`order_buffered_events`）、issue key 归一化、trace replay/版本任何偏差都会破坏恢复或重复模型调用；恢复策略改变可能让用户重新跑旧 review（成本）或阻止预期续跑；增加锁可能带来死锁/等待（需锁顺序文档） |
| 测试要求 | 现有 Review 套件全回归；新增：多个 review 目录（最新 completed/不匹配/更旧 failed）恢复选择矩阵、failed 原因分类、缓存 chunk 遮蔽场景、两个 ReviewRunStore 实例并发事件/快照、worker `log_event` 在 round 结束时归属、轮次/仲裁/fixer 顺序、golden trace/事件序列；拆分前后输出/缓存键逐字节对比 |
| 预期收益 | Review 恢复可预测、少浪费/不漏审；多实例并发安全边界清晰；大幅降低 400 行级函数的修改风险与审查负担 |
| 优先级/层级/规模 | **P2** / L3 / M–L（先做恢复策略/锁，再做拆分，分多个 PR） |

### L3-E　Translation/Autofix 核心编排拆分与恢复一致性（TD-22 的翻译/Autofix 部分）

| 项 | 内容 |
| --- | --- |
| 当前问题 | `TranslationService`（644 行）同时承担章节批次计划、标准/三稿执行、保存/对齐/术语抽取/标题/上下文；`_translate_batch/_resume_batch/_finish_chapter` 共享 `_ChapterRun` 大量可变字段；Precision save/recover、Autofix 候选/验证/发布之间跨阶段协作；拆分需求与 `run_steps` 单锁、usage 协调相互影响 |
| 证据 | `pipeline/translate/translation.py:104-157,243-316,367-402,432-444,462-583,585-651`、`translation_batch.py`、`pipeline/translate/precision.py:147-465`、`pipeline/autofix/{review_autofix,autofix_candidates,autofix_plan,autofix_publish,autofix_verification}.py`、`pipeline/annotate/*`、度量见 §0.3/C.1；`[推断]` 恢复组合风险见 `architecture-audit.md` D.6 |
| 修改目标 | 在保持请求/提示/缓存/检查点语义不变的前提下，将翻译章流程拆为显式协作者（输入/批次规划、上下文提供、标准 vs precision 执行、保存与对齐钩子、章节收尾/标题/术语抽取）；把 autofix 候选/验证/发布接口界限与可恢复计划收敛（与 L2-J 的 fixer 去重衔接）；为并发写入提供明确保存契约（依赖 L3-B 决定）；补充纯逻辑单测与状态机测试，减少共享可变 `_ChapterRun` 字段 |
| 影响模块 | `pipeline/translate/{translation,translation_batch,precision,precision_records,glossary_notes,title_translation}.py`、`pipeline/autofix/*`、`pipeline/annotate/*`、`steps/agents/{translator,polisher,glossary_extractor}.py`（仅接口不变前提）、大量 Core 测试 |
| 前置条件 | L3-A/B 的用量/锁模型确定；L1-D 的失败/恢复/用量测试；先建“请求逐字节 golden”（translator/polisher 的 system/user 消息）与批次/检查点/事件键兼容测试；明确哪些内部结构可以公共化（`__init__` 导出/架构测试允许列表只减不增）；避免一次性大重写 |
| 潜在风险 | 翻译是最核心路径，任何顺序/提示/批次边界/检查点变化都会改变缓存身份、请求数、成本与输出质量；拆出接口可能突破公共导出/架构边界；`run.step` 惰性/共享客户端/并发调用行为微妙；局部重构很容易超过“行为不变”范围 |
| 测试要求 | 现有 `test_translator.py`、`test_translation*.py`、`test_precision_*`、`test_orchestrator*`、`test_runtime_usage.py`、`test_review_autofix.py`、`test_workspace_publication.py` 全回归；逐字节 prompt/缓存键 golden；批次/断点续跑/异常/取消与事件顺序；拆分前后对相同 fixture 的章节 JSON/用量/事件完全一致；性能/内存基准（避免退化） |
| 预期收益 | 降低翻译/自动修复核心服务的认知复杂度与变更风险；使 checkpoint/恢复/并发写契约可单测；为后续存储与并行优化提供清晰接缝（不改变外部行为/成本） |
| 优先级/层级/规模 | **P2** / L3 / L（按子步骤拆 4–6 个 PR，每个独立审阅） |

### L3-F　DOCX 保真度与位置感知媒体管线（TD-08）

| 项 | 内容 |
| --- | --- |
| 当前问题 | 原生 DOCX writer 仅输出简化结构（固定样式/Letter section，不含 headers/footers/comments/footnotes/hyperlinks），Python 后处理再把所有图片追加到文末并依赖字面 XML 片段；原图片位置/题注关系丢失；`_write_media` 对输出 XML 结构变化会 `KeyError` 或静默不插；这可能是已知产品限制但需明示并改进 |
| 证据 | `formats/assemble/docx_writer.py:24-46,57-76,79-111,114-187`、`formats/ingest/docx_reader.py:50-126`、`rust/src/docx/{ingest,export,project,mod}.rs`（ingest 不保留 drawing 位置；project/export 固定样式）、`test_docx.py`/`test_docx_native.py`/`test_docx_bilingual.py`、`docs/reference/formats.md`（需核对当前说明） |
| 修改目标 | 分期：① 文档化精确保真边界 + 把 `_write_media` 改为结构校验/类型化错误，杜绝静默；② 原生 ingest 记录源图片/绘图在段落中的位置（或对象），export 按位置生成 drawing/关系，保留题注邻近关系；③ 无损复制无需翻译的 package parts（headers/footers/theme/fonts 等），维持 OPC rels/content-types 校验；评估保留超链接/脚注的范围与测试 |
| 影响模块 | `formats/assemble/docx_writer.py`、`formats/ingest/docx_reader.py`、`formats/documents.py`（DOCX 输出路径）、`rust/src/docx/{ingest,export,opc,project}.rs`、`rust/src` 注册/测试、格式文档 `docs/reference/formats.md`、Core 测试与真实 Word/LibreOffice 互操作检查 |
| 前置条件 | 产品决策 DOCX 支持的保真范围（是否必须保留原始 Word 版式/页眉/超链接）；先完成 L1-D 测试与真实 DOCX 样本/生成 fixture；兼容旧保存状态（无新图片 meta 时回退按现有位置策略，确保旧项目仍可导出）；确认 XML/OPC 安全约束（ZIP bomb/rels 目标/外部链接）与样式对齐 |
| 潜在风险 | OOXML 复杂且 Word/LibreOffice 渲染差异大，可能破坏现有文本/样式/表格；改 ingest meta 影响段来源/ID/缓存身份与旧状态（需版本字段/兼容读取）；图片位置重排可能改变双语段落顺序；不能引入重量级 DOCX 新依赖；测试 fixture 版权/体积敏感（生成最小 fixture） |
| 测试要求 | 生成最小 DOCX fixture：行内图片、表格图片、多个图片/题注、headers/footers、超链接、脚注/批注；新旧保存状态导出；用 LibreOffice headless + 解包 XML 校验（文字/关系/内容类型/位置/文档完整性），必要时人工 Word 验收；确认未损坏文本/列表/样式回归；安全回归（外链/路径/压缩炸弹；输出 ZIP 无重复成员） |
| 预期收益 | DOCX 输出从“丢版式/图全移文末”提升为位置可保持、可预期；减少用户对核心输出格式的信任损失；消除字面 XML 后处理脆弱性 |
| 优先级/层级/规模 | **P1（若 DOCX 是主要输出格式）/ P2** / L3（位置感知媒体需原生引擎配合，规模 L） |

---

## 4. Level 4 — 整体架构优化

### L4-A　Storage 能力端口拆分与路径属性退场（TD-12）

| 项 | 内容 |
| --- | --- |
| 当前问题 | `Storage` 协议约 50 个方法横跨运行身份、章节、事件、用量、术语、锁、ABI；并暴露 `run_dir/source_dir/reviews_dir` 路径属性作为已知兼容缺口；`ReviewRunStore` 默认 `FileArtifacts` 并大量使用绝对 OS 路径；非文件存储后端（Web PG）需模拟目录布局，测试注入难以证明无路径访问 |
| 证据 | `packages/core/wenyi_core/storage/protocol.py:5-11,36-98`、`review/run_store.py:17-69,82-86,208-240,287,307,323-335,401,455-485`、`pipeline/review/review_workflow.py:201-203`、`pipeline/autofix/review_autofix.py:62-66`、`storage/file.py`、`test_architecture_boundaries.py:724-733`（`FILE_STORAGE_PATH_GAPS` 允许列表）及多处 `run_dir/source_dir/reviews_dir` 消费点 |
| 修改目标 | 将宽协议按能力拆为窄端口（Artifact/Blob、ChapterStore、UsageLedger、GlossaryStore、RunIdentity、Lock/Transaction、ReviewArtifacts）并保留一个组合外观供调用方；为 review 目录提供 storage 原生 API（list/read/write by review id/relative key）；用运行身份/句柄替代路径属性；移除 `FileArtifacts` 默认，改由 CLI/宿主在组合根显式注入；逐步让 `FILE_STORAGE_PATH_GAPS` 只减不增直至消失 |
| 影响模块 | `packages/core/wenyi_core/storage/*`、`wenyi_core/pipeline/**` 所有使用 Storage 的服务、`wenyi_core/editing/*`、`apps/api/wenyi_api/{storage_pg,adapters,export_retention,telemetry}.py`、`apps/desktop/backend/wenyi_desktop/{local_backend,local_runtime,updates}.py`、`packages/cli/wenyi_cli/**`、`review/*`、全部存储注入/架构测试 |
| 前置条件 | 大量前置：TD-11 锁/异常契约、TD-19 publication 存储调整、L3-D review 恢复策略与 ReviewRunStore 锁；先写端口合规测试（非文件 fake 捕获所有访问）；逐调用点迁移；需要 ADR（建议 ADR-个人版架构-存储端口）与分阶段计划；不在一个 PR 内切换全部后端 |
| 潜在风险 | 影响面最大：CLI/Web/Desktop/SDK/测试全部存储路径；旧运行目录/Review artifact 兼容；拆分过程中双重实现/临时适配层长期残留；测试 mock 需重写；错误语义/锁语义/性能可能退化；可能引入大量 boilerplate（避免为拆分而拆分） |
| 测试要求 | 每阶段端口合规矩阵：File/SQLite/PostgreSQL（真实集成）跑共享 contract suite；非文件 fake（内存）ArtifactStorage 跑 review/autofix 全流程证明无 OS 路径访问；旧数据目录/旧 review key 兼容读取；并发/事务/锁/用量 journal 回归；性能基线（SQLite/PG 读写路径）不退化；架构边界豁免只减不增 |
| 预期收益 | 明确模块边界、可替换存储、可测试性大幅提升；消除双轨路径/artifact key 漏洞；为未来更强后端（独立 DB/对象存储）和并发扩展铺路 |
| 优先级/层级/规模 | **P2（价值高但依赖多；建议 M4 末期或作为独立大项目）** / L4 / L（跨多 PR、需 ADR/专项审计） |

### L4-B　原生引擎并发与内存架构演进（TD-18）

| 项 | 内容 |
| --- | --- |
| 当前问题 | 单进程内所有原生文档操作通过全局 `ADMISSION` Mutex 串行（`admit()` 覆盖整个调用），rayon 并行只发生在单次调用内部（items≥12，≤6 线程）；EPUB 导出 `prepare`/`resource_pages` 一次性读取全部资源、构建 DOM 并生成全部 XHTML 输出；Python 状态/JSON 与 Rust 输出并存导致峰值内存高 |
| 证据 | `packages/core/rust/src/epub/workers.rs:9-37`、`rust/src/lib.rs`（所有 pyfunction 先 `admit()`，如 72/87/100/118/132/145/176；`epub/edit/mod.rs:24`）、`rust/src/epub/export.rs:182-275,1006-1046`、`formats/assemble/epub_native.py:35-188`、`storage/run_store.py:525-550,852-874`、`test_epub_concurrency.py` |
| 修改目标 | 以测量为依据优化：将全局 Mutex 改为有界并发信号量（默认受限可配置）或分阶段 admission，并明确存在理由（内存上限）；将 EPUB 导出改为按资源/章节的分阶段释放与流式/临时文件输出（至少两遍：ID/link map 第一遍，渲染第二遍并流式写 ZIP），HTML images 同理；减少 Python `Options` JSON 与重复深拷贝（与快照设计协调）；增加大书内存/耗时基准与准入指标 |
| 影响模块 | `packages/core/rust/src/{epub,html,docx,pdf}/*`、`packages/core/rust/src/lib.rs`、`formats/assemble/{epub_native,html_*,writer,export_view}.py`、`storage/run_store.py`、`formats/documents.py`（写入路径）；性能/并发测试与发布打包（PyO3/Rust 构建） |
| 前置条件 | 性能/内存基线测量（大合成 EPUB/多图、并发导出）；确认 `ADMISSION` 是否承担峰值内存保护职责（注释称 bounded pool；实证/设计文档）；L4-C 契约/回归测试先覆盖输出字节；若改动 Rust 构建依赖/API 需同步 `.pyi` 与打包烟测；不可改变现有输出顺序/字节（除明确批准的格式修复） |
| 潜在风险 | 原生引擎最关键/最难测：并发导致内存峰值、线程安全、rayon 重入、GIL 处理、Python 对象生命周期；流式写入与原子发布/失败清理需严格；变化可能影响确定性输出/测试 golden；性能优化收益需实测；一旦回归影响所有格式导出 |
| 测试要求 | 现有 `test_epub_native.py`/`test_epub_concurrency.py`/`test_epub_objects.py`/`test_html_paired_native.py` 等输出字节回归；新增并发/大书峰值 RSS/耗时基准（可控 CI runner/记录趋势）；取消/异常中断临时文件清理；顺序/确定性重复运行一致；`cargo nextest` + Python 全套；`panic-injection` 边界 |
| 预期收益 | 提升同进程多书并发吞吐与大书导出内存上限，降低 OOM 风险；为个人版长期大量翻译任务提供可持续性能基础（收益需基准验证） |
| 优先级/层级/规模 | **P2** / L4 / L（以基准驱动，非紧急；可先做低风险内存释放/测量，再改 admission） |

### L4-C　跨语言格式契约与 fuzz/golden 语料库（TD-20）

| 项 | 内容 |
| --- | --- |
| 当前问题 | 原生扩展由手写 PyO3 注册与手写 `.pyi`、自定 JSON payload 连接 Python/Rust（`Document`、export `Options`、DOCX header/chapter、TOC/edit plan、inspect report 等）；字段靠双端口手工对应；严格解析/编辑校验（EPUB tokenizer、实体 mask、OPC rels、PDF 对象图/CopyObjects、spread validate）无系统 fuzz/property 测试，只有示例测试与少量内嵌单测；`panic-injection` 测试仅 feature 下执行 |
| 证据 | `packages/core/rust/src/lib.rs:170-192`、`formats/markup/_epub_native.pyi`、`formats/documents.py:232-560`（payload 选项/段字段）、`formats/assemble/docx_writer.py:24-46,79-111`、`rust/src/docx/{mod,project}.rs`、`rust/src/epub/{tokenizer,dom,archive,edit/source}.rs`、`rust/src/docx/opc.rs`、`rust/src/pdf/{mod,flat,inspect}.rs`、`test_panic_injection.py`、`rust/src/alignment.rs`/`html.rs`/`edit/source.rs` 内嵌测试 |
| 修改目标 | 为 PyO3 JSON payload/编辑计划建 schema（可由 pydantic/serde 生成 JSON Schema 或至少共享字段表 + 校验器）并做 `.pyi` 与注册函数一致性测试；建最小 fuzz/property 语料：strict tokenizer ↔ html5ever fallback 输出等价/差异边界、`mask_entities` 往返、DOCX OPC 关系解析/路径穿越/重复成员、PDF 页树/对象图复制拒绝条件、EPUB 编辑 patch/validate 自检；将语料/短时 fuzz 纳入 nightly/定期 CI，不阻塞普通 PR 的长时间运行 |
| 影响模块 | `packages/core/rust/src/**`、`formats/markup/_epub_native.pyi`、`formats/documents.py`、`formats/assemble/*`、`formats/edit/*`、`tests/` 与 CI；可能新增开发依赖（仅测试/开发，需批准） |
| 前置条件 | 先固定现有行为（golden 输出与错误类型/消息），再引入 fuzz；确认允许的开发依赖/CI 时间预算；L1-D 测试基础与 L2-D/L2-E 契约先稳定；schema 工具不得进入运行时依赖（评估标准库/现有 pydantic 可用部分） |
| 潜在风险 | fuzz 会发现大量已知/未知拒绝/panic 情况需 triage（可能暴露真实 bug，先停止发布并修复）；property 测试编写成本；跨语言生成工具链增加维护；schema 强制可能拒绝现有遗留 payload/旧状态；Rust panic 捕获边界/`unwrap` 失败需处理 |
| 测试要求 | `.pyi`/注册函数名与签名一致性静态测试；样本 JSON payload roundtrip/字段漂移检测；fuzz 语料回归库（每次发现 crash/安全拒绝缺失都固化最小用例）；从文件加载的恶意样本路径/zip/实体/编码测试；`cargo test`+Python 集成；输出/错误类型 golden；针对 panic-injection feature 的构建测试（若保留） |
| 预期收益 | 明显降低跨语言契约漂移与恶意文件解析风险；为未来格式/编辑器演进建立可验证安全基础；把一次性手工验证转为可重复语料库 |
| 优先级/层级/规模 | **P2** / L4 / M–L（契约与语料可分两阶段；不阻塞 M1–M3） |

### L4-D　服务端并发与全局状态的架构收敛（TD-36 的架构部分、TD-11/25/26 残余）

| 项 | 内容 |
| --- | --- |
| 当前问题 | `wenyi_backend` 同时存在显式端口与 ambient `current_context()`（`routers/dependencies.py`、`source_upload.fields()`、`model_registry`）；`apps/api/wenyi_api/config.py` 在导入时读取环境；`queue._pools` 不关闭；异步路由内调用同步 DB/准入（`job_service.start_job`/`enqueue_export`）可能阻塞事件循环；`storage/locks._HELD_LOCKS` 是进程全局无锁 map；部分服务（review store、round 变量、`PipelineRuntime.llm_config` 双快照）仍有进程/实例作用域耦合；健康检查不反映 DB 状态 |
| 证据 | `packages/backend/wenyi_backend/{context.py:180,application.py,routers/dependencies.py:16,source_upload.py:55-67,model_registry.py:24-47,job_service.py:48-69,workers/*}.py`、`apps/api/wenyi_api/{config.py:26-55,queue.py:13-29,routers/health.py:12-25,routers/export.py:58-65,adapters.py}`、`storage/locks.py:65-82`、`review/run_store.py:38-80`、`pipeline/run/runtime.py:52-55`；架构边界测试 `packages/backend/tests/test_backend_boundaries.py` |
| 修改目标 | 收敛为纯组合根 + 显式端口：启动时创建 Settings 并传入应用上下文，取消模块导入副作用；App lifespan 管理并关闭 Redis/DB pools；将依赖 HTTP 处理器的同步准入/DB 操作移入 `to_thread`/异步适配并测量 pool/threadpool 比例；`/health` 区分 liveness/readiness（DB/Redis 失败状态）；消除剩余 ambient 查找（`source_upload.fields`、`model_registry` 等改返回值/显式参数）；对全局锁登记 `_HELD_LOCKS` 加锁或换并发安全结构；移除 review store/round/pipeline runtime 的隐式状态（与 L3-D/L4-A 协同）；形成一页“线程/锁/request 上下文”图并纳入架构测试 |
| 影响模块 | `packages/backend/wenyi_backend/{context,application,job_service,workers/*,routers/*}.py`、`apps/api/wenyi_api/{main,config,queue,adapters,storage_pg}.py`、`apps/desktop/backend/wenyi_desktop/{local_runtime,main,settings}.py`、`packages/core/wenyi_core/{storage/locks.py,pipeline/run/runtime.py,review/run_store.py}`、架构测试与 route/集成测试 |
| 前置条件 | ADR（服务端并发/上下文模型）；L2-J 的局部修复与 L3-D 的 review 边界；L1-D 真实 PG/Redis 测试；明确各部署（Docker Compose、Desktop）的生命周期与 probe 约定；不要一次性移除所有 context（属显式请求/任务桥接，需保留窄桥并同步线程）；基准/负载测试工具或可控并发测试 |
| 潜在风险 | 全仓库级生命周期/异步改造最容易引入启动/关闭时序 bug、连接泄露、deadlock/线程饥饿；`ContextVar` 复制语义（raw thread 不自动继承）若迁移不当会丢上下文；health 状态改变影响编排器重启；pool 尺寸/线程池配置影响并发与内存；需严格分阶段 |
| 测试要求 | 生命周期：启动→请求→关闭后无遗留任务/连接/pool；health readiness 在 DB/Redis 故障时状态正确且有界延迟；并发负载下事件循环心跳/请求延迟/503 率基准；每个 worker/线程回调上下文身份与取消/关闭测试；无 ambient 单元测试（直接构造服务即可运行）；`test_backend_boundaries.py` 扩展验证禁止新增导入/ambient；真实 PG/Redis 集成（隔离）；全量 API/Desktop 回归 |
| 预期收益 | 事件循环不被同步 DB 阻塞、服务可观测/可优雅关闭；全局可变状态与隐式上下文大幅减少，长期可维护性与可测试性提升；为多 worker/并发执行优化解除结构性障碍 |
| 优先级/层级/规模 | **P2/P3（分阶段，最后推进）** / L4 / L（建议作为独立架构项目，先做 health/queue/Settings/异步 offload 小项） |

---

## 5. 依赖关系与实施批次建议

### 5.1 依赖关系（简图）

```text
M0 独立化治理（GitHub/Git/GH 默认值、发布/文档流、land skill）
  └─(仅发布前必须) L1-C 上游耦合清理

M1（L1）
  L1-D 测试基线 ──┬─> L1-A 安全/脱敏
                  ├─> L1-B 术语抽取 checkpoint
                  ├─> L2-A 删除墓碑化
                  ├─> L2-D 备份契约
                  ├─> L3-A 用量账本
                  └─> L3-D 恢复策略/拆分
  L1-E 清理包（与 L1-D 可并行准备）
  └─> 为 L4-A（storage 契约测试）与 L2-H 拆分减少噪声

M2（L2）
  L2-A Web 删除（依赖 L1-D）
  L2-B 插件信任链（依赖错误码/发布治理 L1-A/L1-C、L2-C 的约定）
  L2-C 凭据面/控制面契约（前后端+共享 schema）
  L2-D 备份契约（先测后改）
  L2-E 存储/缓存一致性（依赖 L1-D；锁/异常契约供 L2-H/L4-A）
  L2-F 空 target 语义（产品确认；多格式测试）
  L2-G 取消/并发（依赖 L1-D；影响 Desktop/导出）
  L2-H LocalBackend/存储适配器拆分与 publication 瘦身（依赖 L2-E/L1-D）
  L2-I CI/打包/构建（独立、并行；macOS 最低版本需决策）
  L2-J 去重/前端/运维小修（独立；TD-30 可先于 L3-E）

M3（L3）
  L3-A 用量账本（L1-D 测试 + 设计确认；与 L3-B/E 协调）
  L3-B 单锁 run_steps / 章节写入模型（L2-E/L2-J 锁契约 + L1-D）
  L3-C 缓存身份/JSON 策略统一（先 golden/字节测试；评审产品接受度）
  L3-D Review 恢复/锁/拆分（先恢复决策；L3-B 锁边界）
  L3-E Translation/Autofix 拆分（L3-A/B/D 契约稳定后；逐 PR）
  L3-F DOCX 保真度（先格式测试与产品范围；可与 M2 并行第一步文档化）

M4（L4）
  L4-A Storage 端口拆分（依赖 L2-E/H、L3-D/E；需 ADR，最后/独立项目）
  L4-B 原生引擎并发/内存（先基准 + 输出回归，独立于 L4-A）
  L4-C 跨语言契约/fuzz（可与 L4-B 并行；先固定行为）
  L4-D 服务端并发/上下文收敛（依赖 L4-A/L3-D 的边界与 ADR；分小步）
```

### 5.2 建议实施批次（每个批次独立 PR + 验证 + 你批准）

| 批次 | 内容 | 依赖/前置 | 建议验证 |
| --- | --- | --- | --- |
| **B0** | M0 独立化治理：本地 Git 解耦（若已授权）、GitHub Leave fork network（二次确认）；`docs/engineering/` 初建；上游默认更新源/land skill/发布文档流治理 | 你的授权；GitHub 不可逆操作单独确认 | 只读验证清单、文档构建、静态检查、个人构建/CI 干跑 |
| **B1** | L1-D 回归测试基线（测试 PR，不动业务） + L1-A 安全/脱敏 + L1-B 术语抽取 checkpoint | 无（需隔离 PG/Redis 测试环境） | 新增失败→通过测试；全套离线/相关集成；独立审阅 |
| **B2** | L1-C 上游耦合清理 + L1-E 清理包（死 EPUB 模块/配置/前端依赖，分小 PR） | B0（文档/发布流策略）；原生路径测试覆盖确认 | 相关单测/架构/前端构建/文档 |
| **B3** | L2-D 备份契约 + L2-A Web 删除墓碑化 + L2-E 存储/缓存一致性 | B1 测试基线；真实 PG/Redis；产品/迁移决策 | 跨语言 fixture、PG 集成、SQLite/缓存回归 |
| **B4** | L2-B 插件信任链 + L2-C 凭据面/控制面契约 + L2-G 取消/并发 | B0/B1；密钥管理/产品 UX 决策；schema 生成改造 | 安全/负向测试、schema 快照、Playwright/E2E、打包冒烟 |
| **B5** | L2-F 空 target 语义 + L2-H LocalBackend/publication 拆分 + L2-J 去重/前端/运维；L2-I CI 门禁（渐进） | B3；产品语义确认；L2-E 契约 | 各格式空 target 矩阵、存储/工作区回归、边界测试、CI 试跑 |
| **B6** | L3-A 用量账本 + L3-B 单锁边界 + L3-D Review 恢复/锁（先两小项，后拆分） | B1/B3；设计确认；共享 tracker 失败用例 | 并发/崩溃/恢复/锁计数/真实 PG 集成；golden trace |
| **B7** | L3-C 缓存身份/JSON 策略 + L3-E 翻译/Autofix 拆分 + L3-F DOCX 位置感知 | B6 锁契约；提示字节 golden；产品文档范围 | prompt 字节/缓存键 golden、全量 Core/格式回归、真实 DOCX/LibreOffice 验证 |
| **B8** | L4-C 契约/fuzz + L4-B 原生并发/内存 + L4-D 服务端收敛 + L4-A Storage 端口拆分（按 ADR 分阶段） | B6/B7 稳定；基准/ADR；充足测试时间 | 契约/fuzz、基准/内存、并发/生命周期、全后端 contract suite；每阶段独立审阅 |

> 注：B0 与 B1 可并行准备，但 B0 的不可逆 GitHub 操作与任何 Git 写操作仍需你单独授权；本路线图不构成执行授权。实际顺序可按你的优先级调整，但不应跳过前置测试或把高/中/低层改动混入同一大 PR。

### 5.3 明确不做 / 反模式清单

- 不为减少 LOC 删除仍被使用的抽象/薄 façade（`Orchestrator`、`Storage` 端口本身、`PolicyPlan`、内容寻址工作区机制等）；拆分只为更清晰职责与测试边界。
- 不为了“统一”引入 Redux/Zustand/新 i18n/新 ORM/新队列/新测试框架/新语言；不把 AGPL BabelDOC 代码并入主仓；不新增重量级依赖实现简单协议（按原栈）。
- 不重写历史、不改写已发布标签、不做未授权 Git 大范围 `gc/prune`；不在本阶段/重构 PR 中顺手修改无关业务逻辑、样式或文档语气。
- 不在没有真实 PG/Redis/打包/格式验证的 CI 条件下宣称高风险修复“已验证”；未执行的测试在交付中如实说明。
- 不把尚未确认的产品语义（空 target、DOCX 保真范围、macOS 最低版本、是否启用 Web 鉴权/部署）擅自定为实现默认；这些需 ADR/产品确认。

---

## 6. 事实 / 推断 / 建议

**事实**：上述“当前问题/证据/影响模块”引用的文件、符号、行号、度量、死代码无导入、空 target 回退、`ADMISSION` 全局互斥、Rust/Python 缓存双布局、`run_steps` 锁间隙、备份契约无跨语言 fixture、前端查询失效遗漏等均为本次只读代码/配置/测试静态审计发现（详见 `architecture-audit.md` 与 `technical-debt-inventory.md`）；本次未运行测试/构建/服务，因此无通过/失败或故障复现声明。

**推断（待验证）**：TD-03 共享 UsageTracker 双计、TD-10 阶段间隙并发覆盖、TD-11 跨实例 PG 锁可达路径、TD-13/18 资源/内存峰值、TD-14 取消后残留的长期磁盘影响、TD-15 时区排序错序、TD-26 多实例锁竞争、前端 `chapterIssues` 陈旧等为静态推理/条件性风险；各条目已标注，需按 L1-D 先写复现测试确认后再修复/重构。

**建议**：按 §5 批次推进：先 B0（独立化治理，均待授权）+ B1（安全/正确性/测试基线）；B3 的备份与删除优先；再逐步 B4–B8。每一批次独立 PR、独立审阅、实际验证结果留档；M4/L4 仅在基准与明确需求/ADR 支持下启动。完成本阶段后停止，等待你批准下一步。
