# Wenyi 前端架构（Web 与 Desktop 共享界面）
> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

## 1. 定位与总体边界

Wenyi 前端只有一套页面实现：`packages/ui/src` 提供页面、产品组件、路由、i18n、样式与平台契约；`apps/web/src` 和 `apps/desktop/frontend/src` 只完成宿主装配、平台适配器注册和少量桌面状态门禁。`[VERIFIED]`

- 共享代码量（静态统计，含空行/注释）：`packages/ui/src` 114 个 TS/TSX 文件、14,033 行；共享 CSS 506 行；`apps/web/src` 4 个文件、235 行；`apps/desktop/frontend/src` 28 个文件、2,438 行。
- 边界由测试固化：`packages/ui/tests/platform-boundaries.test.mjs`、`public-surface.test.mjs`、`apps/web/vite.config.ts` 的 bundle 检查禁止共享 UI 直接 import 宿主、调用 `fetch`/`new WebSocket`/`localStorage` 或把桌面代码打进 Web 包。
- 无 SSR、无服务端组件、无微前端；React DOM 仅在 `apps/web/src/main.tsx:22-30` 与 `apps/desktop/frontend/src/main.tsx:60-69` 挂载一次。

## 2. 入口与启动装配

| 宿主 | 入口 | 启动顺序 | 关键差异 |
|---|---|---|---|
| Web | `apps/web/src/main.tsx`、`apps/web/src/platform.ts` | `configurePlatform(webPlatform)` → `initTheme()` → 创建 `QueryClient` → `BrowserRouter` + `DocumentLanguage` + `App` | 无原生能力；token 存于 `localStorage("wenyi_token")`；API 走同源 `/api`、WS 走 `/ws/projects/:pid/progress`。 |
| Desktop | `apps/desktop/frontend/src/main.tsx`、`platform.ts`、`runtime.ts`、`transport.ts` | 模块加载时 `installDiagnostics()` 并安装右键菜单策略 → 构建 `QueryClient` → `bootstrap()` 注册 `desktopPlatform(queryClient)` 与 `configureQueryActivity` → `Bootstrap` 等待运行时状态 | `Bootstrap` 在 `pending`/`closing` 只显示无文本 runtime placeholder，`error` 显示错误与诊断导出按钮，`ready` 才挂载 `App` 与通知权限提示。`setAuthToken` 为空操作，token 只由原生启动注入 `window.__WENYI_DESKTOP__`。 |

共同点：`[VERIFIED]`

- `QueryClient` 默认值三处重复：`staleTime: 5_000`、`refetchOnWindowFocus: false`、`retry: 1`（Web/Desktop 入口及 `apps/web/src/sandbox-main.tsx`）。
- `initTheme()` 在 React 挂载前把保存的主题应用到 `document.documentElement`，避免首屏主题闪烁（`packages/ui/src/theme.ts:67-79`）。
- 仅开发/沙箱使用 `VITE_MOCK_PLATFORM=1` 或 `MOCK_API=1` 注入共享 mock 平台；生产构建静态裁剪 dev 分支。
- Desktop 原生状态通过 Rust 注入的全局变量与 `wenyi:desktop-*` 事件传递，由 `useRuntimeStatus` 用 `useSyncExternalStore` 订阅（`apps/desktop/frontend/src/runtime.ts:6-46`）。`[VERIFIED]`

## 3. 路由、壳与懒加载

`packages/ui/src/routes/manifest.tsx` 是路由、页面 chunk loader、侧栏导航、偏好预取和设置分区的单一来源。`[VERIFIED]`

| 路径 | 页面组件（`packages/ui/src/features/...`） | 说明 |
|---|---|---|
| `/` | `dashboard/Dashboard.tsx`；子路由 `/projects/new` → `project-create/CreateProject.tsx` | 项目列表；创建/续建弹窗由 `Outlet` 渲染。 |
| `/settings/:section?` | `settings/InterfaceSettingsPage.tsx` → `GlobalConfiguration.tsx` | 全局设置；`mineru`/`plugins` 兼容别名重定向到 `pdf`。 |
| `/projects/:pid` | `progress/ProgressPage.tsx` | 翻译进度与运行时/用量面板。 |
| `/projects/:pid/glossary` | `glossary/GlossaryPage.tsx` | 术语、冲突、导入/导出。 |
| `/projects/:pid/style` | `style/StylePage.tsx` | 风格/梗概/章节摘要草稿与保存。 |
| `/projects/:pid/contents` | `contents/ContentsPage.tsx` | 目录/章节标题编辑。 |
| `/projects/:pid/review` | `review/ReviewPage.tsx` | 全书 Review 运行与历史结果。 |
| `/projects/:pid/proofreading[/:ci]` | `proofreading/ProofreadingPage.tsx` | 章节列表与虚拟化精读/编辑。 |
| `/projects/:pid/settings` | `settings/SettingsPage.tsx` | 项目级配置/YAML/导出设置。 |
| `/projects/:pid/export` | `export/ExportPage.tsx` | 导出生成、历史与下载/原生保存。 |
| `/projects/:pid/events` | `events/EventsPage.tsx` | 项目事件时间线。 |
| 其他 | `<Navigate to="/" replace />` | 通配回退。 |

- **壳：** `AppLayout` 保持一个侧栏和一个 `<main data-slot="content">`；`RouteGate` 位于壳内部包裹 `<Outlet>`，路由 chunk 加载或渲染失败只替换内容区而不卸载导航（`components/layout/AppLayout.tsx:44-256`、`routes/RouteGate.tsx:76-95`）。`[VERIFIED]`
- **错误边界：** `AppErrorBoundary` 处理壳/Provider 级失败，`RouteErrorBoundary` 按 `location.pathname` 重置；两者记录 `reportRenderFailure` 并显示重新加载按钮和可选的桌面诊断导出按钮。`[VERIFIED]`
- **懒加载与预热：** manifest 中每个页面都是 `lazy()`；`Workspace` 首次挂载后 `warmPages` 在前台空闲时逐页加载，每页间隔 1s，隐藏或卸载时取消（`App.tsx:29`、`routes/warmup.ts:4-52`）；导航悬停/聚焦立即调用相同 loader（`Navigation.tsx:58-79`）。`[VERIFIED]`
- **移动门禁：** `DesktopOnly` 用 UA 正则拦截手机/平板（`routes/DesktopOnly.tsx:6-10`），属于设备检测而非能力/视口检测。`[VERIFIED]`
- **设置能力门禁：** `availableSettingsSections` 仅在宿主提供 `diagnostics`/`updates` capability 时显示对应设置分区（`manifest.tsx:127-135`）。`[VERIFIED]`

## 4. 状态管理与数据流

| 类别 | 机制 | 代表位置 | 约束/现象 |
|---|---|---|---|
| 服务端状态 | TanStack React Query | 各页面 `useQuery`/`useMutation`；静态计数约 40 个 `useQuery`、24 个 `useMutation` | 无持久化 query 缓存；query key 全部是手写字符串数组，没有集中工厂。`[VERIFIED]` |
| 局部 UI 状态 | `useState`/`useRef` + URL 查询参数 | `CreateProject` 的 `?project=`、术语 `?type=`、精读 `?segment=`、`StylePage` 把草稿放入 Query 缓存 `["analysis-draft", pid]` | 无 Redux/Zustand/Jotai。`[VERIFIED]` |
| 持久偏好 | `platform().preferences`（两个宿主均为 `localStorage`） | `wenyi.locale`、`wenyi.theme`、`wenyi.sidebarCollapsed`、`wenyi.lastProject` | `lastProject` 需在当前项目列表中存在才用于导航（`AppLayout.tsx:90-109`）。`[VERIFIED]` |
| 桌面专有状态 | 原生保存 | 缩放、通知开关/语言、窗口尺寸、更新阶段、凭证 | 不写入浏览器存储；API key 不进入 query 缓存或 `localStorage`。`[VERIFIED]` |
| 主题/i18n | 模块级外部 store + `useSyncExternalStore` | `theme.ts`、`i18n/index.ts` | 单例状态，非 React Context。`[VERIFIED]` |

- **搭建顺序：** 页面通常先用 `useProjectQuery(pid)` 获取项目状态（只在运行态轮询），再根据 `isProjectBusy` 决定章节、统计、工作流、导出等查询的 `refetchInterval`。
- **缓存写回：** mutation 成功后会显式 `setQueryData`/`invalidateQueries`；不同页面各写各的 invalidation 列表，没有统一失效层。`[VERIFIED]`
- **状态同步缺口：** query key 与失效映射缺少类型约束；`snapshotKeys`/`changedSnapshots` 与具体新查询之间可能漏项（见 §8 与 TD-31）。

## 5. 平台服务契约（Web vs Desktop）

`PlatformServices` 在 React 挂载前通过 `configurePlatform()` 注册一次，是模块级单例（`platform/runtime.ts:4-10`）。`[VERIFIED]`

| 契约部分 | 必需/可选 | Web 实现 | Desktop 实现 |
|---|---|---|---|
| `TransportServices`（`request`/`download`/`apiBase`/`setAuthToken`） | 必需 | `fetch("/api"+path)`，Bearer 来自 `localStorage`，blob 锚点下载 | 请求走 loopback HTTP；`download` 用正则把导出/术语 URL 分派到原生保存；`setAuthToken` 空操作 |
| `ProgressServices` | 必需 | 同源 WS，打开后首帧发 token | `http://127.0.0.1:<port>` WS，打开后首帧发 token；连接时轮询间隔固定 5s |
| `ActivityServices` | 必需 | 始终前台 | 订阅原生可见性事件；后台停止轮询/忽略 WS 帧，回到前台 reconcile |
| `PreferenceServices` | 必需 | `localStorage` + `storage` 事件 | 同样浏览器偏好；仅非敏感外观设置 |
| `bindSourceDrop` | 必需 | HTML5 drag/drop | 原生拖放事件转 `wenyi:native-drag`，上传时调用 `native_drop_upload` |
| `capabilities.library` | 可选 | 无 | 原生目录选择器 + 导入/位置准入 |
| `capabilities.credentials` | 可选 | 无 | 凭证字段、连接列表、刷新、保存（系统密钥库/会话） |
| `capabilities.externalCredentials.MinerU` | 可选 | 无 | MinerU key 自动保存组件 |
| `capabilities.diagnostics` | 可选 | 无 | 诊断分区、导出按钮、渲染/请求/消息失败上报 |
| `capabilities.updates` | 可选 | 无 | 更新检查/下载/安装面板 |
| `capabilities.plugins` | 可选 | 无 | BabelDOC 插件面板 |
| `capabilities.saveExport` | 可选 | 无 | 原生保存导出/术语文件 |
| `capabilities.generalSettings` | 可选 | 无 | 界面缩放、通知等桌面通用设置行 |

- 边界测试同时检查源码与构建产物；`apps/web/vite.config.ts` 在 Web bundle 出现桌面模块/原生标记时直接构建失败。`[VERIFIED]`
- capability 对象已成为事实上的原生插件 ABI，但只在编译期通过 TypeScript 检查，没有运行时版本协商。`[INFERRED]`
- 共享 UI 内的平台分支位于 `GlobalConfiguration`、`ProviderSettings`、`ProviderDialog`、`LanguageSettings`、`PdfSettings`、`MinerUSettings`、`ExportPage`、`ProjectLocationPicker` 等文件，均通过 `platform().capabilities` 访问。

## 6. API 客户端、传输、超时与错误

### 6.1 客户端与类型

- `packages/ui/src/api/client.ts` 手写 52 个方法，全部经由 `platform().request<T>()`；返回类型来自 `packages/shared-schema/src/api.d.ts` 的 generated OpenAPI 类型。`[VERIFIED]`
- `api/types.ts` 用 `Output<Name> = Required<components["schemas"][Name]>` 把 FastAPI 输出模型的默认值字段视为必填；请求体用 `Pick`/`Partial`。`[VERIFIED]`
- 部分方法仍返回宽松类型：`modelRoutes`、`checkModels` 为 `unknown`，`chapterIssues` 为 `Record<string, unknown>[]`，`updateAnalysis` 接收 `Record<string, unknown>`，`translate` 的 `strategy` 也是无结构字典。`[VERIFIED]`
- 客户端路径字符串不由 `paths` 类型校验；schema 变化只通过 `pnpm check:schema` 与手写代码同步来发现。`[VERIFIED]`

### 6.2 HTTP 语义

`packages/ui/src/lib/http.ts` 提供：`[VERIFIED]`

- `ApiError`：保留 `status`、`code`、`detail`；`decodeResponse` 兼容 `{detail}` 与 `{code, message, detail}` 两种后端错误 envelope。
- 超时预算：GET/HEAD 30s、写请求 120s、下载 600s；`withTimeout` 优先 `AbortSignal.any`/`AbortSignal.timeout`，对旧 Safari/WebKit 手写 `AbortController` 组合。
- 客户端超时转换为 `ApiError(status=0, code="request_timeout")`；调用者主动取消保持取消语义。
- `requestHeaders` 自动设置 `Authorization: Bearer`，对非 FormData 请求补 `Content-Type: application/json`。
- 桌面 `transport.ts` 在错误信息追加 `[X-Error-ID]`，同时保留 `ApiError` 字段；并发起无负载的 `reportDiagnostic("frontend_request_failed")`。

### 6.3 错误展示

- 通用 `ErrorNotice`、`errorMessage(error, t)` 与 mutation 内联错误/`toast.error` 并存；共享未知 code 映射在 `lib/error-codes.ts`。
- 不完全一致之处：部分 mutation 只 toast、部分只内联；`BabeldocPlugin.tsx:37-54` 用英文拒绝句字符串匹配后端错误；`DesktopUpdates.tsx:25-30` 未映射 `update_backup_failed`；原生侧还有大量英文用户消息，需要按错误 code 本地化。`[VERIFIED]`
- 无全局错误上报服务；桌面诊断仅接收固定事件名，不带异常对象或用户文本（`apps/desktop/frontend/src/diagnostics.ts`）。`[VERIFIED]`

## 7. 进度 WebSocket、轮询与前后台同步

入口：`packages/ui/src/lib/ws.ts` 的 `useProjectProgress(pid)`，`ProgressPage` 与 `ReviewPage` 各自使用。`[VERIFIED]`

1. 宿主按 `platform().connectProgress(pid)` 创建 WebSocket；`onopen` 调用 `authenticateProgress` 发送 JSON `{token}`（浏览器 WS 不能直接自定义 Authorization 头）。`[VERIFIED]`
2. 失败重连：指数退避 500ms → 5s；`onclose` 重置消息与 failure；60s watchdog 关闭无消息连接。`[VERIFIED]`
3. 帧处理：忽略 `heartbeat`；首个 `snapshot` 只在 `project.id == pid` 且未收过时参与一致性比较，不把部分快照写回完整项目缓存；完成后端刷新时不覆盖更新的 HTTP 结果。`[VERIFIED]`
4. 失效策略：`changedSnapshots(kind)` 映射 `translation`/`batch` → `chapters,stats`；`chapter` → `project,chapters,stats`；`review` → `workflow,review-runs,review-run`；`term` → `terms,conflicts`；`log` → `events`；其他默认 `workflow`。非强制事件 500ms 合并，`state`/`final`/`error`/重连强制刷新。`[VERIFIED]`
5. 前后台：宿主 `activity` 为后台时忽略 WS 事件和定时刷新并清空待失效 key；回前台由 `useProjectQuery`/`activity.reconcileQueries` 重新读取。Desktop 额外把 `focusManager` 接到原生可见性，并排除凭证查询与 `chapterWindow`（`apps/desktop/frontend/src/activity.ts`）。`[VERIFIED]`
6. 轮询：静态有 19 处 `refetchInterval`，典型值 1.5s/2s/3s/4s/5s/30s；`useProjectQuery` 只在项目处于 `ACTIVE_STATUSES` 时轮询，busy→idle 时使 `snapshotKeys` 内的活动查询失效并重取。`[VERIFIED]`

**已知漂移点：** `["chapterIssues", pid, ci]` 在 `ChapterProofreading.tsx:93-99` 拉取，但不在 `snapshotKeys`（`projectQuery.ts:6-11`）或 WS 默认映射中；项目结束瞬间该查询可能保持旧值直到自身轮询/重新挂载。`[INFERRED]`（TD-31）

## 8. 组件系统、样式与主题

- **基础组件：** `packages/ui/src/components/ui` 提供 Button、Card、Dialog、Select、Input/Textarea、标签、进度条、数据展示、Disclosure 等；Radix 仅用于 Dialog/Popper/Select 等交互原语，`class-variance-authority` 用于 Button/Badge 变体，`clsx`/`tailwind-merge` 合并类名。`[VERIFIED]`
- **通知：** `lib/toast.ts` 封装 Sonner，成功 1s、失败 10s；`NotificationToaster` 挂到 `document.body`，用 `ResizeObserver` 跟随侧栏宽度居中，并注入运行时 `<style>` 覆盖 Sonner 退场动画与临时移除 `tabindex` 以保留文本选择。`[VERIFIED]`
- **设计令牌：** CSS 变量位于 `packages/ui/src/index.css`（506 行），使用 OKLCH 语义色、阴影海拔、动效时长/曲线，`.dark` 整体翻转；尺寸约定统一为 px（`tailwind.preset.js` 重定义 spacing/fontSize）。`[VERIFIED]`
- **文档联动：** `scripts/style/tokens.mjs` 从 CSS + preset 生成中英文 `design-tokens.md`，`pnpm check:tokens` 在 CI 校验过期。`[VERIFIED]`
- **样式护栏：** `style-guardrails.test.mjs` 禁止原始 Tailwind 色板、`transition-all`、hover/focus 改布局、固定内联布局值、模板字符串拼接 className。`[VERIFIED]`
- **主题：** `theme.ts` 支持 light/dark/system，`matchMedia` 监听系统切换；只保存枚举值，不保存派生色。`[VERIFIED]`

## 9. 国际化与无障碍

- **共享 i18n：** `i18n/catalog.ts` 内置 `en` 与 `zh-CN` 两套类型化字典（715/693 行），`Messages` 约束 key 对齐；`createTranslator` 支持英文回退、`{name}` 插值，数值用 `Intl.NumberFormat(locale)`。无 ICU 复数规则。`[VERIFIED]`
- **Desktop i18n：** `apps/desktop/frontend/src/i18n.ts`（351 行）是独立字典 + fallback chain，`translateDesktop` 不使用 `Intl.NumberFormat`；Rust 通知展示另有一套按 `locale == "zh-CN"` 分支的字符串（`apps/desktop/src/notifications/mod.rs:608-675`）。`[VERIFIED]`
- **文档语言：** `DocumentLanguage` 在 locale 变化时设置 `<html lang>` 与 `document.title`。`[VERIFIED]`
- **无障碍实践：** 语义 landmarks、ARIA label/role、原生 `<dialog>`、焦点返回、`aria-busy`、键盘 Tab/菜单、reduced-motion；核心对话框与选择器具备键盘测试。`[VERIFIED]`
- **残留问题：** 移动端门禁依赖 UA；部分 feature 仍使用裸 `<button>`/`<input>`/`<select>`（静态检索约 87/25/18 处，多数是样式化选择控件）；Sonner DOM 修补对第三方版本敏感。`[INFERRED]`

## 10. 关键功能组件速览

### 10.1 项目创建/续建：`CreateProject.tsx`

- 职责：项目名称、源/目标语言、`prompt_genre`、`translation_mode`（`standard` / `three_draft_synthesis`）、`glossary_notes`、PDF 解析后端、源位置选择、源文件选择、准备阶段开关；`?project=<pid>` 模式同时承担中断项目的继续/启动。
- 数据流：`capabilities` → 扩展名集合；`project/create` mutation 提交 multipart JSON + file，成功后 `setQueryData(["project", id])` 并 invalidate `["projects"]`；已有项目模式轮询 project/preview/config。
- 资源生命周期：源码使用 `SourceCapability` 时，上传失败/卸载只释放一次；上传期间延迟释放；`sourceConsumed` 提示重新选择。
- 风险/债务：单组件 452 行，混合创建表单、续建轮询、上传生命周期与焦点/布局；扩展名映射与后端/Rust 重复（TD-34）；`CreateProject` 内部直接控制 PDF 后端字符串联合。`[VERIFIED]`

### 10.2 精读与段落编辑

- `ProofreadingPage`：章节列表、搜索/状态筛选；路由有 `:ci` 时渲染 `ChapterProofreading`。`[VERIFIED]`
- `VirtualChapter`：`@tanstack/react-virtual` 仅渲染可视行 + overscan 6 + pinned 选区端点；`ParagraphRow` 用 `memo`；`ParagraphActions` 是独立稳定动作组件；单元格通过 `useReaderSelection` 处理跨段选择/复制。`[VERIFIED]`
- `useChapterWindows`：固定 32 段窗口；先请求当前可见窗口，再预取前后相邻窗口；`staleTime: Infinity`、`gcTime: 0`；每 3s 向 `/chapters/:ci/updates` 发送当前已知 `(index, revision)`，只对 revision 匹配的行应用补丁。`[VERIFIED]`
- `ParagraphEditor`：原生 `<dialog>.showModal()`，自动聚焦编辑框并返回原焦点；`ResizeObserver` + rAF 做 textarea 高度自适应；三个 ARIA tab（edit/history/precision）；`save` mutation 带 `expectedTarget` 乐观并发校验，保存后刷新 project/chapters/history；显示陈旧冲突提示与“加载最新”。`[VERIFIED]`
- 债务：`ParagraphEditor` 331 行同时处理焦点、测量、tab 键盘逻辑、历史/精度草稿与 mutation；精读缓存契约依赖 revision 语义与 `state_lock` 服务端一致性，属于高耦合高测试成本区（TD-31）。`[INFERRED]`

### 10.3 术语表与导入

- `GlossaryPage`（293 行）：250ms 防抖搜索、`?type=` 过滤、每页固定 `PAGE_SIZE`、分页边界纠正、选择集合、单条删除与 `Promise.allSettled` 批量删除（部分成功保留失败项）、冲突列表、导入/导出弹窗。`[VERIFIED]`
- 导入解析：`features/glossary/import.ts` 手写 RFC 风格 CSV 解析（引号、双引号、换行、BOM、表头名映射、未闭合引号报错）；`api/glossary-import.ts` 负责 5 MiB UTF-8 请求体上限。`[VERIFIED]`
- 债务：`ImportDialog.tsx` 315 行同时含解析、大小校验、预览与提交；分页和过滤状态分布在 URL、local state、防抖 state 与分页对象中。`[VERIFIED]`

### 10.4 导出、Review、设置

- `ExportPage`（273 行）：读取项目 `output_formats`、全局/项目导出偏好、选择格式/单双语版式；调用 `capabilities.saveExport` 走原生保存，否则 `api.createExport` + 历史表下载；历史表固定只显示最近 5 条。原生保存期间显示不确定进度条；错误统一 `ErrorNotice`。`[VERIFIED]`
- `ReviewPage`（247 行）：并行查询 chapters/review-runs/workflow/review-run，并按 `useProjectProgress` 的实时帧推导阶段；可选择历史 review；`review.mutate` 启动新 Review。技术细节用 `<details>` + JSON 原文展示。`[VERIFIED]`
- `Settings`：`GlobalConfiguration` 读取 `["globalConfig"]` 与 `["capabilities"]`；`useConfigurationEditor` 把表单变更写成 YAML，使用 mutation scope 串行提交并以 revision 防冲突；`ProviderSettings`/`ProviderDialog` 根据宿主是否提供 `credentials` capability 决定原生连接列表还是普通列表。`[VERIFIED]`
- `ProjectSettings` 与全局设置复用 `ModelSelection`/`WorkflowSettings`/`ExportSettings`，通过 `onField` 修改草稿并提交。`[VERIFIED]`

## 11. 查询键、刷新与写回对照（补充）

下表是从源码静态抽取的常用 query key/写回关系，用于定位跨页面缓存耦合；行号为近似位置。`[VERIFIED]`

| 查询键 | 查询函数/页面 | 刷新策略 | 常见写回/失效来源 |
|---|---|---|---|
| `["projects"]` | `api.listProjects`；`Dashboard`、`AppLayout` | 任意项目 busy 时每 5s | 创建成功 invalidate；删除 success invalidate；导入 success invalidate；Desktop 回前台 reconcile |
| `["project", pid]` | `useProjectQuery`（`lib/projectQuery.ts:14-49`） | busy 时默认 2.5–3s；`ProgressPage` 用 `progressInterval(connected, 2500)` | WS `state/final/error/chapter/snapshot`；段落保存；标题保存；Desktop 回前台 |
| `["config", pid]` | `api.getConfig`；`SettingsPage`、`ExportPage`、`CreateProject` | 无内置轮询，mutation 后更新/失效 | `saveConfig` 成功直接 `setQueryData`；`GlobalConfiguration` 保存时失效 `["config", ...]` 等 |
| `["capabilities"]` | `api.capabilities`；创建页、提供商设置 | 默认 stale 5s | 创建成功后 invalidate `["projects"]`（不直接改 capabilities） |
| `["preview", pid]` | `CreateProject` | 无 preview 且 busy 时 1.5s | 项目从 busy 变 idle 且已有 fmt 时 invalidate |
| `["chapters", pid]` | 多个页面分别声明 | busy 时 3s（部分页面 4s） | 段编辑、标题、contents、WS `chapter/parse/prepare/batch` |
| `["stats", pid]` | `ProgressPage` | busy 时 `progressInterval(connected, 5000)` | WS `stats`/`batch`/`state`；回前台 reconcile |
| `["workflow", pid]` | `WorkflowPanel`、`ReviewPage` | busy 时 `progressInterval(connected, 2500)` 或 3s | WS 默认/未知 kind；review 启动；项目动作 |
| `["review-runs", pid]`、`["review-run", pid, rid]` | `ReviewPage` | busy 时 3s | WS `review`；启动 Review；history 选择切换 |
| `["terms", pid, search, type, page]` | `GlossaryPage` | 不轮询 | 增删改术语、批量删除、导入成功失效所有同 pid terms |
| `["conflicts", pid]` | `GlossaryPage` | 不轮询 | 解决冲突/增删改术语后失效 |
| `["exports", pid]` | `ExportPage` | 有 pending/queued/running 时 2s | 创建导出/原生保存后 invalidate |
| `["events", pid]` | `EventsPage` | busy 时 5s | WS `log`；标题保存；页面其他失效 |
| `["chapterIssues", pid, ci]` | `ChapterProofreading` | busy 时 3s | **不在** `snapshotKeys`/WS 默认映射中 |
| `["chapterWindow", pid, ci, sourceOnly, offset]` | `useChapterWindows` | 不轮询，靠 `chapterUpdates` | Desktop 回前台 reconcile 明确排除该 key；由滚动/挂载重新读 |
| `["segmentHistory", pid, ci, seg]` | `ParagraphEditor` | 历史视图且 busy 时 3s | 段保存后失效 |
| `["precisionDrafts", pid, ci, seg, ...]` | `PrecisionDrafts` | 依赖参数指纹，非 uniform 轮询 | 精度草稿生成/保存后 invalidate/refetch |
| `["analysis", pid]` | `StylePage` | 不轮询 | 保存分析/摘要成功更新或失效；草稿存于 `["analysis-draft", pid]` |
| `["analysis-draft", pid]` | `StylePage` 会话草稿（`skipToken`） | 不请求；`gcTime: Infinity` | 通过 `setQueryData` 保留未保存字段 |

**补充观察：**

- 同一资源（如 `["chapters", pid]`）在多个组件中自定义 `refetchInterval`，没有共享 query 配置；各页面复制的 busy 判断和间隔值是潜在漂移点。`[VERIFIED]`
- Query 缓存中被当作“本地临时状态”使用（`analysis-draft`、token 测试/草稿），刷新语义依赖 `initialData`/`setQueryData`/`staleTime`，不是纯服务端缓存；重构时需区分真实服务端状态和 UI 草稿。`[INFERRED]`
- 页面的网络错误通常由 `ErrorNotice` 显示在内容区；若错误属于前台全局刷新/WS，可能只进入 Desktop 诊断而不出现 toast。`[VERIFIED]`

### 11.1 交互与无障碍检查面（补充）

- 键盘：Tab 列表、Escape 关闭、焦点返回（dialog opener 记录在本地 ref）、菜单 roving focus、ARIA `aria-expanded`/`aria-controls` 在导航、下拉、折叠区均有使用。`[VERIFIED]`
- 焦点回归：`CreateProject`、`ParagraphEditor`、`Dashboard` 删除确认框、`NotificationToaster` 的关闭按钮与文本选择都有专门处理；但多处依赖 `document.activeElement` 与手工 `focus()`，在 WebView/缩放组合下仍需人工验证。`[INFERRED]`
- 读屏语义：状态变化使用 `role="status"`，错误使用 `role="alert"`，进度条有 `aria-label`；部分纯图标按钮通过 `aria-label` 提供名称，装饰 SVG 使用 `aria-hidden`。`[VERIFIED]`
- 对比度/缩放：token 系统支持 80–125% 界面缩放与窄窗口重排；颜色使用 OKLCH 语义变量，暗色主题由 `.dark` 覆盖。真实对比度和缩放重叠效果未做自动化测量。`[UNKNOWN]`

## 12. 已确认的架构性缺口

1. **Query key/失效策略分散。** 19 个轮询点、WebSocket 映射、`snapshotKeys` 和页面局部 invalidate 列表需要手工同步（TD-31）。`[VERIFIED]`
2. **运行期无 schema 校验。** generated TS 类型只在编译期生效；`decodeResponse<T>` 直接断言 `T`，后端字段变化可能以 `undefined` 进入组件。`[VERIFIED]`
3. **共享/桌面双 i18n 与双错误词汇表。** 新增语言或修改 native 文案需跨 TS/Rust/Python 同步；桌面字典缺少数值本地化。`[VERIFIED]`
4. **原生能力契约未版本化。** capability 对象由宿主和共享 UI 同版本构建保证，缺少运行时协商；适合当前单仓库发布，但不利于插件化/独立升级。`[INFERRED]`
5. **大组件与子功能耦合。** `CreateProject`、`ParagraphEditor`、`ProviderConnections`、`ImportDialog` 等混合渲染、焦点、网络与持久化状态，单元测试难以隔离（TD-34/前端大组件）。`[VERIFIED]`
6. **真实 WebView 行为未由前端 E2E 覆盖。** Playwright 在 Chromium/WebKit 中以 mock 平台与 API 运行，真实 Tauri/WKWebView/WebKitGTK 行为仍需人工或专门冒烟（TD-32）。`[VERIFIED]`

## 13. 事实 / 推断 / 未知

- **事实（`VERIFIED`）：** 共享 UI/宿主边界、路由 manifest、Query 默认值、平台 capability 组成、Web 与 Desktop 适配器差异、HTTP 超时与错误 envelope、WS 首帧鉴权与 60s watchdog、19 处 `refetchInterval`、虚拟化章节窗口、两套 i18n 字典、CSS token 与 style guardrails 均直接来自所列文件。
- **推断（`INFERRED`）：** 失效映射遗漏导致短暂陈旧数据的具体频率；批量 WS 失效引起的瞬时请求峰值；capability 未来升级的兼容风险；桌面 WebView 与 Chromium 的渲染/性能差异。
- **未知（`UNKNOWN`）：** 未运行任何构建、类型检查、单测或 E2E，因此页面真实渲染性能、辅助技术实际表现、生产 API 响应缺失字段时的表现均未观测；未验证历史浏览器版本对 CSS（OKLCH/dvh）与 JS API 的实际支持边界。
