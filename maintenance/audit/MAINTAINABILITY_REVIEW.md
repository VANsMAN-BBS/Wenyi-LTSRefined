# Wenyi 可维护性审查（前端 / Desktop / Core / Backend / CI）
> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

## 1. 范围与方法

- 以静态源码/配置/测试文本为依据，结合 Stage 2 审计笔记与 `maintenance/reports/stage2/technical-debt-inventory.md` 的 TD 编号（TD-01–TD-36）交叉核对。
- 本次**未执行**构建、类型检查、lint、测试、安装或服务调用；文中“规模/数量”均为静态计数（含注释、空行、测试，另有说明除外）。行号近似，随提交可能漂移。
- “事实”=`VERIFIED`；“由结构推出的成本/风险”=`INFERRED`；“未验证”=`UNKNOWN`。重复计数不可相加时显式标 `CONFLICTING`。

## 2. 应优先保留的工程强项

这些不是客套，而是直接影响后续重构安全边界的机制，应保留并以测试固定：`[VERIFIED]`

1. **显式端口/依赖注入与架构边界测试。** `wenyi_backend` 通过 `BackendContext`/`current_context` + 显式 `Repository`/`Storage`/`Telemetry` 等端口装配；`wenyi_core` 的 pipeline 有 `test_architecture_boundaries.py` 约束顶层 import、stage 允许边、agents 禁止依赖、存储不反向依赖 pipeline。Core/Backend/Desktop/Web 的边界不靠口头约定。
2. **共享前端平台契约 + 源码/构建产物双重边界检查。** `packages/ui/src/platform/contracts.ts` 把 Web/Desktop 差异收束在 capability 对象中；`platform-boundaries.test.mjs` 检查源码与 `dist`，`public-surface.test.mjs` 检查 exports；`apps/web/vite.config.ts` 对桌面代码进入 Web bundle 直接失败。
3. **内容寻址、快照与 fail-closed 的导出/发布。** `create_export_snapshot` 冻结 manifest/chapters；`ExportViewStore` 与原生导出在 anchor/source/digest 不匹配时拒绝而不是写出混合译本；workspace 修订与发布有 digest/approval 校验；native save 目标经安全准入；Desktop 更新在备份验证后才启动安装器。
4. **结构化错误与隐私约束。** 共享 API 错误 envelope（`code`/`message`/`detail`/`X-Error-ID`）、WS 终结错误复用同一解码、`IpcErrorCodes` 有 Rust↔TS 同步测试；Rust 诊断只接受固定事件枚举和字段投影，不记 payload/路径/凭证；Desktop 侧 key 不进入 SQLite/YAML/日志的主体设计清晰。
5. **可访问性与样式护栏意识。** 原生 `<dialog>` + 焦点恢复、ARIA/键盘路径、reduced-motion、px 规范、OKLCH 语义 token、生成式 token 文档与 `check:tokens`、自定义 style guardrails 都是可维护性资产。
6. **桌面安全的多层防御。** 单实例 OS 锁、stdin owner proof、`LocalBoundary` Host/Origin 检查、每次启动的随机 loopback bearer、trusted navigation allowlist、空 Tauri capability、no-symlink 目标与源文件保护、installer 路径/权限检查，均属于经过设计且值得保留的“复杂但必要”的安全面。
7. **离线优先的测试/工具链。** `FakeClient` 与临时目录驱动的 Python 测试、Playwright 的 mock API/WS、schema 离线生成与确定性测试，使大部分回归无需真实模型/外部服务；问题是覆盖缺口和门禁而非缺少测试基础设施。

## 3. 规模与复杂度度量（静态）

### 3.1 主要模块行数

| 领域 | 文件 | 行数（含空行/注释） | 说明 |
|---|---|---:|---|
| Rust Desktop | `apps/desktop/src/native_export.rs` | 2326（约 1165 行测试） | 导出计划/校验/HTTP/目标安全/保存/测试 |
| Rust Desktop | `apps/desktop/src/diagnostics.rs` | 1569 | 事件模型、投影、存储轮转、ZIP 导出、测试 |
| Rust Desktop | `apps/desktop/src/updates.rs` | 1394 | 更新模式、下载、安装、备份/恢复、测试 |
| Rust Desktop | `apps/desktop/src/notifications/mod.rs` | 1180 | 策略/worker/命令/平台分发/测试 |
| Rust Desktop | `apps/desktop/src/migration/backup.rs` | 1150 | 快照复制/校验/空间/FFI/测试 |
| Rust Desktop | `apps/desktop/src/process.rs` | 941 | sidecar 协议/生命周期/测试 |
| Rust Desktop | `apps/desktop/src/window_state.rs` | 887 | 窗口状态持久化/恢复/测试 |
| Rust Desktop | `apps/desktop/src/instance.rs` | 881 | 单实例/锁/激活协议/测试 |
| Rust Desktop | `apps/desktop/src/native_drop.rs` | 813 | 拖放 grant/上传/测试 |
| Rust Desktop | 全部 `apps/desktop/src/**/*.rs` | **15,497**（内联测试约 **5,724**） | 29 个文件；测试占比高 |
| 前端共享 UI | `packages/ui/src/**/*.ts(x)` | **14,033** | 114 个文件；CSS 506 行 |
| 前端共享 UI | `features/project-create/CreateProject.tsx` | 452 | 创建/续建/轮询/源生命周期 |
| 前端共享 UI | `features/proofreading/ParagraphEditor.tsx` | 331 | 对话框焦点/测量/三视图/mutation |
| 前端共享 UI | `features/glossary/dialogs/ImportDialog.tsx` | 315 | 导入解析/大小/预览/提交 |
| 前端共享 UI | `features/style/StylePage.tsx` | 309 | 草稿缓存/tab/保存 |
| 前端共享 UI | `components/layout/AppLayout.tsx` | 302 | 壳/偏好/项目查询/页面容器 |
| 前端共享 UI | `features/glossary/GlossaryPage.tsx` | 293 | 搜索/分页/选择/批量删/冲突/导入 |
| 前端共享 UI | `lib/ws.ts` | 288 | WS 重连/鉴权/缓存失效/竞态 |
| 前端共享 UI | `features/progress/WorkflowPanel.tsx` | 288 | 阶段推导/兼容/错误/渲染 |
| 前端共享 UI | `api/client.ts` | 268 | 52 个手写 API 方法 |
| 前端 Desktop | `apps/desktop/frontend/src/ProviderConnections.tsx` | 335 | 凭证行/连接保存/路由修复 |
| 前端 Desktop | `apps/desktop/frontend/src/i18n.ts` | 351 | 独立桌面字典/回退 |
| Python Core | `pipeline/translate/translation.py` | 690 | 章节/批次/标准/精度/发布/上下文/术语钩子 |
| Python Core | `project.py` | 625 | CLI/项目模式 SQLite 状态 |
| Python Core | `pipeline/review/review_chunks.py` | 521 | 扫描/子块/缓存/事件/恢复 |
| Python Core | `glossary/store.py` | 512 | schema/事务/快照/匹配/CRUD |
| Python Core | `steps/reviewer.py` | 505 | `Issue`/`Reviewer`/`Reviser`/`EvidenceReviewer` |
| Python Core | `config.py` | 504 | 默认 YAML、全部配置模型、policy 缓存 |
| Python Core | `editing/publication.py` | 366 | 三方合并/审批/发布/撤销 |
| Python Core | `storage/sqlite.py` | 1392 | SQLite `Storage` 全实现 |
| Python Core | `storage/run_store.py` | 878 | File `RunStore`、快照、usage 日志、发布 |
| Python Backend | `packages/backend/wenyi_backend/execution/runner.py` | 347 | 任务执行/取消/结果回写 |
| Python Backend | `packages/backend/wenyi_backend/job_service.py` | 81 | 任务启动/项目写锁/enqueue |
| Python API | `apps/api/wenyi_api/storage_pg.py` | 959 | PostgreSQL `Storage` 全实现 |
| Python API | `apps/api/wenyi_api/dal.py` | 438 | SQL 访问层 |
| Python API | `apps/api/wenyi_api/adapters.py` | 347 | 仓储/队列/租约适配 |
| Python Desktop | `apps/desktop/backend/wenyi_desktop/local_backend.py` | 1488 | SQLite catalog + repository/export/path/deletion |
| Python Desktop | `apps/desktop/backend/wenyi_desktop/local_runtime.py` | 589 | 进度缓存/导出队列/任务/恢复/关停 |
| Python Desktop | `apps/desktop/backend/wenyi_desktop/updates.py` | 859 | update guard/备份计划/恢复/清理 |
| Python Desktop | `apps/desktop/backend/wenyi_desktop/babeldoc_plugin.py` | 539 | 插件安装/启动/更新/取消 |
| Python Desktop | `apps/desktop/backend/wenyi_desktop/main.py` | 445 | app 工厂/WS relay/中间件 |
| Python Desktop | `apps/desktop/backend/wenyi_desktop/local_credentials.py` | 445 | 系统 keyring/session 凭证 |
| Core 原生 Rust | `packages/core/rust/src/epub/export.rs` | 1429（当前统计约 1477） | 模板回填/双语/导航/XML 重写 |
| Core 原生 Rust | `packages/core/rust/src/epub/ingest.rs` | 836 | EPUB ZIP/OPF/NAV/NCX/章节边界 |
| Core 原生 Rust | `packages/core/rust/src/docx/{ingest,export}.rs` | 约 705 + 666 | DOCX OPC/样式/表格/写回 |
| Core 原生 Python | `formats/assemble/html_renderer.py` | 420 | HTML 兼容渲染 |
| Core 原生 Python | `formats/ingest/pdf_babeldoc.py` | 651（当前约 747） | BabelDOC 适配/缓存/fillback |

> 行数仅用于定位体量，不代表缺陷数量；`epub/export.rs` 的当前统计与 Stage 2 笔记行数有轻微差异（文件已增长或统计口径不同）。`[CONFLICTING/VERIFIED]`

### 3.2 函数与测试规模

- Core pipeline/LLM/glossary/steps/review/i18n 范围：Stage 2 AST 统计 **936 个函数，其中 40 个 ≥75 行**；最大函数 `ReviewChunkService.review_chapter` 约 404 行（含嵌套）、`ReviewActionLoop.run` 约 255 行、`AutofixCandidateService.prepare` 约 246 行、`resolve_policy` 约 215 行、`ReviewService.run_session` 约 204 行。`[VERIFIED]`（来自 Stage 2 静态 AST 笔记；未复算）
- Python 测试静态计数：**326** 个测试目录 `.py` 文件（303 个 `test_*.py`）、**3049** 处 `def test_`（顶层 `def test_` 2448）；其中 Core 2152/175、CLI 109/14、Backend 218/45、API 198/30、Desktop backend 372/39。`[VERIFIED]`
- 前端：Web 56 个 Playwright spec 文件，Desktop 36 个；共享 Node 静态测试 9 个；静态约 40 个 `useQuery`/24 个 `useMutation` 调用点；Desktop Rust 210 个 `#[test]`、2 个 `ignore`。`[VERIFIED]`（静态计数，非执行结果）

## 4. 类型系统与接口契约

### 4.1 已有做法

- Python：Pydantic 模型 + Pyright（`pyrightconfig.json` 按域逐步覆盖）；CI 仅在 Python 3.12 运行一次 pyright；无 mypy。`[VERIFIED]`
- TypeScript：`apps/web`/`apps/desktop/frontend` `strict: true`；根和 `packages/ui` 为 TS `^5.9.3`，两个 app 为 `^7.0.2`；lock 同时解析 5.9.3 与 7.0.2。`[VERIFIED]`
  - `apps/web/tsconfig.json` 显式 `noUnusedLocals: false`、`noUnusedParameters: false`；未见 `noUncheckedIndexedAccess`/`exactOptionalPropertyTypes`。
  - `apps/web/tsconfig.tests.json`、`apps/desktop/frontend/tsconfig.tests.json` 覆盖 tests/config；`packages/ui` 无独立 typecheck 脚本，依赖宿主构建传递检查。
- Schema 生成：`scripts/contract/schema.mjs` 调用离线导出，再经 `openapi-typescript` 生成 `packages/shared-schema/src/api.d.ts`（3989 行/53 路径）与 `desktop.d.ts`（731 行/11 路径）；CI `pnpm check:schema` 对生成结果做字节比对。`[VERIFIED]`
- IPC 错误：`packages/shared-schema/src/ipc-errors.ts` 的 `IpcErrorCodes` 与 `apps/desktop/src/ipc_error.rs` 常量由 Rust 测试（`ipc_error.rs:119-203`）保持一致。`[VERIFIED]`

### 4.2 契约缺口

1. **Desktop 控制路由被有意隐藏。** `apps/desktop/backend/wenyi_desktop/updates.py:152` 与 `routers/babeldoc_plugin.py:10` 设置 `include_in_schema=False`，因此生成的 `desktop.d.ts` 不含 `/desktop/updates/*` 与 `/desktop/plugins/babeldoc*`；`DesktopUpdates` 与 `BabeldocPlugin` 手写 Status/路径/错误映射，更新协议（`apply/backup-plan` JSON）也是 Rust↔Python 手写对应（TD-29）。`[VERIFIED]`
2. **TS 输出类型过于乐观。** `api/types.ts` 用 `Required<...>` 强制 FastAPI 输出模型所有字段必选；TS 层只断言，不运行时校验响应。某些方法仍返回 `unknown`/`Record<string, unknown>`；配置文件/事件 payload 在页面里用 `as Record<string, unknown>`、`as ExportFormat[]` 等断言。`[VERIFIED]`
3. **22 个 Tauri 命令无生成式契约。** 前端 8 个文件各自读取 `window.__TAURI_INTERNALS__` 并声明参数形状；`__WENYI_DESKTOP__`/`window.eval` 脚本字段名也是跨语言字符串约定。`[VERIFIED]`
4. **Rust↔Python 原生边界靠手写 stub/JSON。** `packages/core/wenyi_core/formats/markup/_epub_native.pyi` 手维护；导出/DOCX/编辑 payload 字段白名单跨语言手写；无自动 stub 同步检查（TD-20）。`[VERIFIED]`
5. **双 TypeScript 版本与无统一 typecheck 入口。** 不同包可能使用不同 TS 编译器（5.9 vs 7.0），编辑器/CI 覆盖范围可能不一致；`packages/ui` 单独 typecheck 缺失（TD-34）。`[VERIFIED]`
6. **运行时验证缺失。** `zod`、`react-hook-form`、`@hookform/resolvers`、`react-dropzone` 声明在 `packages/ui/package.json:24,37-42`，但当前前端源码未发现 import；未利用 `zod` 对 API/IPC 响应做运行时解析（TD-34）。`[VERIFIED]`

## 5. 重复逻辑与漂移面

| ID/领域 | 重复/耦合事实 | 风险 | 相关 TD |
|---|---|---|---|
| 更新与备份 | Rust `migration/backup.rs` 写 `MANIFEST.json`/`.upgrade-attempt.json` 并校验；Python `wenyi_desktop/updates.py` 独立解析/校验/恢复/清理，Rust 的 `Snapshot::load` 未使用。 | 升级后第一次启动依赖两套实现字段、阶段、哈希、空间校验一致；无跨语言 fixture 测试。 | TD-07 |
| Desktop 控制 API | 路由隐藏 + 手写状态类型；`BabeldocPlugin` 匹配英文拒绝句，`update_backup_failed` 未映射到 UI 状态。 | 后端错误文案/字段变化静默漂移，更新备份失败显示为普通安装失败。 | TD-29 |
| 前端查询缓存 | 19 处轮询；WS `changedSnapshots`；`snapshotKeys`；Desktop `reconcileQueries`；页面局部失效列表；`chapterIssues` 漏出统一映射。 | 项目完成/回前台出现陈旧或额外请求；改 query key 需要全仓搜索。 | TD-31 |
| 存储实现 | `FileStorage/RunStore`、`SqliteStorage`、`PostgresStorage` 各自实现初始化、usage journal、章节保存/历史、导出快照/保留；`LocalBackend` 与 `dal.py`/`adapters.py`/`export_retention.py` 各自实现 job/export/delete 语义。 | 一个后端修复（如 queued export 去重、删除 tombstone）常需另两个适配器跟进；异常类型/锁语义不一致。 | TD-11/12/15/23 |
| Usage/Review 工作流 | `UsageCoordinator` 的 journal 逻辑跨三存储；`review_rounds` 与 `autofix_verification` 的 fixer job 准备逻辑近似重复；`ReviewService` skip/resume 与 `ReviewRunStore.find_resumable` 双套判断。 | 账本重复/漏记风险；review 缓存行为在修改指纹/恢复策略时易分叉。 | TD-03/09/26/30 |
| LLM 输出解析 | Translator/Polisher/Analyzer/Extractor 用 loose `parse_json_loose`；review/fixer/agent-loop/history 用 strict `safe_for_complete_payload`；`_openai_compatible.base_request_kwargs` 追加 JSON 指令不进 prompt policy 身份。 | 同类模型输出在不同任务接受标准不一致；提示/缓存身份与实际模型可见文本存在缺口。 | TD-24 |
| 格式/原生 | Python `markup/annotations.py`、`segments.py` 与 Rust `epub/extract.rs` 等双套 note/annotation/属性/锚点规则；HTML/PDF/EPUB 兼容渲染与原生渲染并存；约 800 行旧 Python EPUB 模块无生产 import 仅被测试引用。 | 修改锚点/标注/序列化需跨语言同步，旧测试可能不再覆盖真实路径。 | TD-20/21 |
| i18n/文案 | 共享 `catalog.ts` 与 Desktop `i18n.ts` 两套字典；Rust 通知按 `locale == "zh-CN"` 手写；Rust/Python 用户错误文本多为英文；Desktop `translateDesktop` 无数值格式化。 | 增加语言/改文案跨 4 处实现，易漏翻或回退英文。 | TD-34 |
| 输入格式/依赖 | 后端 `input_formats`、`CreateProject.tsx` 扩展名映射、Rust `native_drop.rs:93` 三处允许列表；Core 与 Backend 双 `Cargo`/`pyproject` 构建配置。 | 新增格式需三处修改；配置/构建手工同步。 | TD-33/34 |

## 6. 配置、构建与依赖复杂度

- **PipelineConfig**（`packages/core/wenyi_core/config.py`，504 行）静态有约 35 个字段，混合翻译质量、成本/并发、PDF 后端、术语 note worker、prescan、review loop/autofix、格式输出等；部分并发字段无 `ge` 上/下界约束，只在调用点 `max(1, ...)`。默认 YAML 同时存在于 `config.py:_DEFAULT_CONFIG_YAML` 与仓库根 `config.yaml`，没有静态同步测试（TD-35）。`[VERIFIED]`
- **Config 私有状态：** `_language_plans`、`_prompt_genre`、`_prompt_overrides`、`_show_reading` 不参与 pydantic dump，重建 `Config` 时需显式重新应用；`PipelineRuntime` 持有独立 `llm_config` 副本；修改配置字段时容易在 prompt 缓存身份与路由身份间漂移。`[VERIFIED]`
- **桌面构建：** `apps/desktop/build.rs` 依赖 `git ls-files`/Git metadata；缺环境版本时调用 `uv run hatch-vcs`；`scripts/dev/desktop.mjs` 依赖 uv/PyInstaller/Tauri CLI；CI cache warm 与打包步骤需要人工保持参数一致。直接 `cargo` 构建在无 Git/无 uv 的源码归档中不可用（TD-33）。`[VERIFIED]`
- **依赖面：** Tauri 2 + updater 插件、Windows native-tls/schannel + WinRT、非 Windows rustls、`cap-std`、`rfd`、`zip`、PyO3 0.29.2、lopdf 0.47 等精确 pin，以及 React/Vite/Tailwind/Radix/Sonner/Playwright；`build.rs`/sidecar 需要 Rust+Python+Node+PyInstaller 多工具链。升级任一关键依赖都需要跨语言验证（TD-20/32/33）。`[VERIFIED]`
- **兼容层：** `settingsSectionAliases`、`progress.stage.reviewRound1`、旧 `pdf_engine`/`punctuation_normalize` 配置清理、旧 SQLite 历史/`user_version`、Desktop 旧格式拒绝与升级恢复、`retired terminology_context` 等兼容路径较多但有文档/测试。主要成本是审查每个新功能都需要判断是否影响旧数据（TD-17/34/35）。`[VERIFIED]`

## 7. 错误处理与可观测性

- **双 envelope：** 共享 API 同时存在 `ApiError`（`code/message`）与 FastAPI `HTTPException`（`detail`），许多路由仍抛裸 `HTTPException` 或只用字符串 detail；前端 `error-codes.ts` 兼容两种，但后端错误码体系不一致（TD-29/错误统一项）。`[VERIFIED]`
- **存储异常不一致：** 缺失章节/manifest 在 PG 可能抛 `KeyError`，SQLite/File 抛 `FileNotFoundError`/`ValueError`；`FileStorage` 的 `state_lock` 无 savepoint 回滚，PG/SQLite 有；共享调用方需兼容差异（TD-11）。`[VERIFIED]`
- **静默回退与安全摘要的张力：** `Agent._ask_json` 在 provider 错误且提供 default 时返回默认值（如 glossary 提取 `[]` 可被记为完成，TD-02）；另一方面 provider 异常可能带用户/响应片段，部分路径原始 `repr(error)`/`str(error)` 进入事件/JSON（TD-28）。`ReviewProviderError` 安全摘要路径未能覆盖所有调用方。`[VERIFIED]`
- **原生/前端错误映射：** `IpcErrorCodes` 有同步测试是可维护的亮点，但 UI 映射不全（`update_backup_failed`）、`BabeldocPlugin` 依赖英文串匹配、Rust 用户消息不可本地化；需要统一“稳定 code + 本地化展示 + 安全 detail”三层。`[VERIFIED]`
- **日志/诊断：** Desktop Rust 诊断对隐私和容量有强约束；Web/Python 侧更多依赖普通 logging 与事件 JSONL，缺乏统一的请求内关联（`X-Request-ID` 仅在 HTTP/部分日志中），排障需跨 sidecar/前端拼接。`[INFERRED]`

## 8. 测试与 CI 可维护性

- 测试数量大且静态计数高（见 §3.2），Core/Backend/API/Desktop 各有独立套件；共享 UI E2E 通过 `registerTests()` 被 Web/Desktop spec 复用，减少重复。`[VERIFIED]`
- **缺口（交叉 TD-09/TD-32）：**
  - PG/Redis 相关集成在缺服务环境自动 skip；覆盖锁竞争/删除崩溃/恢复的测试部分使用 fake（`test_project_deletion.py`、`test_storage_pg_*`）。
  - 未发现 JS lint/format、Rustfmt/Clippy、`packages/ui` 独立 typecheck；TS 选项关闭未使用检查。
  - Playwright 缓存键落后包版本；CI `retries: 1` 与集成 `--reruns 1` 可让 flaky 用例通过；真实打包 WebView/OS 无自动化验收。
  - 仅 Core/backend 变更不触发 Desktop full 打包；macOS 打包只在非 PR 矩阵；nightly 不跑 Desktop 打包。
  - 静态测试计数口径不同（3049 vs 2448；skip/xfail 31 vs 旧报告 17），说明指标采集没有单一工具化入口，需在 CI/文档中统一。`[CONFLICTING]`
- **Stage 2 TD 对应：** `TD-09`（关键路径自动化缺口：真实 PG/Redis、删除/恢复/用量、打包 WebView）、`TD-32`（CI/工具门禁和调度缺口）、`TD-29`（Desktop 契约缺口）、`TD-31`（缓存失效）、`TD-07`（Rust↔Python 备份契约）、`TD-33`（构建/macOS 基线）。

## 9. 可维护性改进建议（按优先级，未实施）

| 优先级 | 建议 | 关联 TD | 预期收益 / 主要风险 |
|---|---|---|---|
| P1 | **关键路径真实环境测试 + 跨语言备份联调**：在隔离 PG/Redis/临时 Desktop 数据根上固定锁竞争、删除崩溃窗口、恢复、用量、更新 admission 用例；加入 Rust 写快照 → Python 校验/恢复的 fixture 对测；把必需测试从静默 skip 改为显式服务缺失失败（至少 CI 强制 job）。 | TD-07/09 | 把最高数据/成本风险从“靠审阅与单测”提升为 CI 可见；需要服务隔离/运行成本，可能暴露既有缺陷。 |
| P1 | **统一 Desktop 契约与错误码**：生成或显式 schema 覆盖 `/desktop/updates/*`、`/desktop/plugins/babeldoc*`；给 plugin refusal/update backup 稳定错误码；移除英文句子匹配；把更新/插件状态类型纳入生成。 | TD-29 | 消除最特权边界的手写契约；风险是 OpenAPI 暴露范围/旧响应兼容，需 schema-only 方案并保持运行时 `include_in_schema=False`。 |
| P2 | **建立前端 query key / 失效映射单一注册表，并补 chapterIssues 等漏项**；把轮询策略/WS event→keys/前台重取做成表并生成类型或测试覆盖。 | TD-31 | 降低跨页面失效漂移和调试成本；风险是改变轮询节奏，需要 E2E 覆盖 busy/idle/前后台。 |
| P2 | **统一错误/本地化边界**：共享与 Desktop 字典合并或由同一类型化模块导出；原生错误只传稳定 code + 安全兜底；为所有原生文案提供本地化或明确英文策略。 | TD-28/29/34 | 减少 4 处文案漂移、提升 i18n 完整性；迁移风险在旧客户端兼容，可分阶段支持。 |
| P2 | **质量门禁渐进化**：引入 JS lint/format、Rustfmt/Clippy（先 allowlist 后强制）、统一 TS 版本与 `packages/ui` typecheck、修正 Playwright cache key、消除静默 skip 与 flaky 掩盖；把 Core/backend PR 的 sidecar smoke 和定期 macOS 打包纳入 CI。 | TD-32/33/34 | 早发现可维护性退化；初期会产生大量 lint 基线差异与 CI 成本，需要分批。 |
| P3 | **拆分高复杂度组件与函数**：前端 `CreateProject`/`ParagraphEditor`/`ProviderConnections`/`AppLayout`/`ImportDialog`；Core `translation.py`、`review_chunks.py`、`review_rounds.py`/`autofix_verification.py`（先统一 fixer job）、`glossary/store.py`、`config.py`；Rust `native_export.rs`/`diagnostics.rs`/`updates.rs`。 | TD-22/23/30/35 | 降低单文件认知负担与合并冲突；大范围机械改动风险高，应行为保持并依赖现有测试/golden。 |
| P3 | **收敛存储协议与异常语义**：拆分 wide `Storage`、去掉 `run_dir/reviews_dir` 路径性质、统一 File/SQLite/PG 缺失异常与锁/回滚语义、缓存 SQLite 完整性检查结果。 | TD-11/12/15/23 | 降低三后端漂移与后续替换/优化成本；触及所有持久化路径与迁移，必须逐后端验证。 |
| P3 | **消除确认的重复/死代码**：旧 Python EPUB 模块与测试迁移到原生回归；统一 DOCX/EPUB/PDF 的“空白 vs 未翻译”规则（`None` vs `""`）；统一 JSON 修复策略与 prompt/缓存身份常量；删除未使用依赖与 stale `eslint-disable`/`"review"` key。 | TD-08/17/20/21/24/25/34 | 减少行为分叉和误导性测试；风险在旧项目数据/缓存兼容，需版本化迁移或明确降级。 |
| P3 | **构建可复现性**：去掉 `build.rs` 对 Git/uv 的强制依赖或提供显式版本输入文件/校验；固定/记录生成工具（PyInstaller、Tauri CLI、hatch-vcs），为无 Git 源码包与离线构建提供可重复验证。 | TD-33 | 改善审计与离线构建；风险是版本身份错误，需要保留 Git 发布路径并加校验测试。 |
| P4 | **统一兼容清理与文档校验**：集中旧 `legacy` 别名/配置迁移；为 `snapshotKeys`/事件/配置字段构建单源清单；自动生成/校验测试计数与仓库导航，避免 `CONFLICTING` 口径。 | TD-15/17/34/35 | 降低长尾维护成本；低风险，但需确认外部脚本/用户配置依赖。 |

## 10. 分层可维护性评分与检查清单（审查判断）

### 10.1 分层画像

评分是审查者的相对判断（非实测），用于确定治理顺序；每项都标出依据与未知。`[INFERRED]`

| 维度 | 相对状态 | 主要依据 | 主要缺口/未知 |
|---|---|---|---|
| Core 领域边界 | 较强 | `test_architecture_boundaries.py` 精确约束 import；领域服务拆分清晰；FakeClient 离线测试充足 | 大函数/大模块集中；`ReviewRunStore` 路径泄漏；pipeline 阶段锁边界（TD-10/22/26） |
| 存储适配器一致性 | 中等偏弱 | File/SQLite/Postgres 三套实现均有合约测试；usage/publication 设计细致 | 语义/异常/锁/事务边界不一致；`Storage` 协议过宽；`quick_check` 成本（TD-11/12/15/23） |
| 后端/API 边界 | 中等 | 显式 `BackendContext` 与分层应用工厂；Web/Desktop 分离 | 双 envelope；async 内同步 DB/跨 await 持锁；缺失认证默认值风险在 TD-01（安全，不在本次修正范围） |
| Desktop Rust host | 中等偏强（安全设计） | 单实例、owner proof、CSP、目标安全、诊断白名单、更新备份闸门均有清晰代码与测试 | 大模块/测试同文件；`build.rs` Git/uv 依赖；真实 WebView/OS 流程未自动化；隐藏控制路由（TD-29/32/33） |
| 前端共享层 | 较强（边界）/偏弱（离散协调） | capability 注入与源码/bundle 边界测试非常具体；样式/i18n 体系完整 | Query key/失效分散；大组件；双 i18n；运行时 schema 缺失；TS 双版本/死依赖（TD-31/34） |
| Schema/类型 | 部分强 | OpenAPI 离线生成 + CI 字节检查 + Rust IPC error code 同步测试 | 隐藏 Desktop 路由手写；无 generated client/runtime validator；Rust↔Python 原生 stub 手维护（TD-29/20） |
| 测试/CI 门禁 | 数量强/门禁不完整 | 3049 个静态 `def test_`、210 个 Rust 测试、三浏览器 E2E、多平台打包矩阵 | 无 lint/fmt/clippy；服务测试默认 skip；真实 WebView/打包不测；重试与路径过滤掩盖问题（TD-09/32） |
| 文档/知识 | 强（本仓库主动维护） | Stage 2 审计、TD 清单、路线图、开发文档与运行约束齐全 | 部分计数/行号/旧基线漂移；需像代码一样校验与归档，避免与实现冲突 |

### 10.2 维护性检查清单（供后续 PR 使用）

- **新增/修改 API：** 是否同时跑 `pnpm gen:schema` 与 `pnpm check:schema`？新路由是否应进入生成契约？响应字段是否可能缺失而触发 TS `Required` 假象？前端是否用运行时校验/容错？`[VERIFIED]`
- **新增 capability/IPC：** 是否更新 `platform/contracts.ts`、两个宿主的 platform 实现、Desktop 适配器与测试 mock？命令是否检查 trusted window？失败 code 是否加入 `IpcErrorCodes` 与前端映射？`[VERIFIED]`
- **修改 query key/事件：** 是否同时更新 `changedSnapshots`、`snapshotKeys`、Desktop `activity` reconcile、页面失效点？是否补 busy→idle、前后台切换、断线重连场景？`[VERIFIED]`
- **修改 Core 状态/缓存身份：** 是否影响 prompt/task/glossary/usage 指纹？是否提供版本号/迁移或明确缓存全失效？是否补 FakeClient 成功 + 可重试/不可重试失败 + 中断恢复测试？`[VERIFIED]`
- **修改存储/锁/备份：** 是否在 File/SQLite/Postgres 三套合约与真实 PG/Redis 集成上验证？Rust 与 Python 的 manifest/attempt 字段是否仍一致？是否增加生存期/隔离测试？`[VERIFIED]`
- **修改 i18n/文案：** 是否同时更新共享 en/zh、Desktop 字典与 Rust/Python 原生提示？是否保留稳定错误 code 而不把展示文案当作协议？`[VERIFIED]`
- **修改构建/打包：** 是否在无 Git/无 uv 场景、Core 变更、macOS 与 CI 缓存键/路径过滤上验证？是否更新 MSRV/升级记录？`[VERIFIED]`
- **修改格式/原生：** 是否更新原生测试、`.pyi`/JSON payload 字段、HTML/EPUB 兼容分支说明与锚点/空白 target 语义？是否运行对应 core/rust 测试与格式黄金样例？`[VERIFIED]`

### 10.3 待确认的开放问题

1. `build.rs` 的 Git/uv 依赖是发布流水线有意要求，还是应为源码归档/离线贡献者提供降级？需要维护者确认（TD-33）。`[UNKNOWN]`
2. `review_results` 投影与 `review_chunks` 等模块是否应直接单测而非仅通过 orchestration 覆盖；当前测试是否间接覆盖所有缓存/恢复分支未验证（TD-09）。`[UNKNOWN]`
3. macOS `minimumSystemVersion: 10.14` 是否有用户支持承诺；若提升到满足 Safari 15.4 的系统版本，是否需要迁移/发布说明（TD-33）。`[UNKNOWN]`
4. 未使用依赖是否预留给进行中的表单/验证功能；删除前需确认所有权（TD-34）。`[UNKNOWN]`
5. Desktop 的 `ProviderConnections`/`ProviderDialog` 两步注册+凭证保存是否接受“中间可恢复”状态作为长期设计；如果要原子化，需要后端提供合并事务/补偿协议（当前无）。`[INFERRED]`

## 11. 事实 / 推断 / 未知

- **事实（`VERIFIED`）：** §2 的安全/测试/隐私/边界机制；§3 的文件行数和静态计数；§4 的类型/TS/schema/隐藏路由/未使用依赖；§5 的重复实现清单；§6 的配置/构建依赖与兼容层；§7 的双 envelope、异常与错误映射缺口；§8 的测试/CI 缺口，均直接来自所列源码、配置、工作流或 Stage 2 静态统计文件。
- **推断（`INFERRED`）：** 这些债务在未来功能迭代中引发缺陷的概率与成本排序；拆分大文件/合并字典/统一存储协议的实际收益；测试/CI 改进后的 flake 与 lead time 变化。没有运行基准、维护历史统计或缺陷关联数据，不能量化“故障率”或“节省工时”。
- **未知（`UNKNOWN`）：** 当前测试真实通过率与 flaky 率、覆盖率数值、类型检查/lint 当前违例数、依赖升级的兼容性、各平台打包成功率、真实用户配置中 legacy 字段的使用比例；本次也未读取或验证 `packages/core/wenyi_core/storage/workspace.py`、全部 `i18n/policy/*`、全部 LLM provider 实现与完整 CLI/文档细节。相关领域的结论需在对应任务中补充运行证据与更广代码审阅。
