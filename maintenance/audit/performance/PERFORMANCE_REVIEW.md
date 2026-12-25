# Wenyi 性能静态审查（后端 / 前端 / 原生扩展 / LLM）
> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

## 1. 范围、方法与结论边界

- 本审查**只做静态源码分析**：阅读源码、配置、测试名称/断言与工作流。**未运行 benchmark、profiler、压力测试、模型调用、数据库/Redis、打包产物或真实浏览器**，因此没有耗时、吞吐、峰值内存、RSS、CPU、token 用量或 p95 数据。`[VERIFIED]`
- 文中“可能/预计/先验”均为 `[INFERRED]`；没有证据的地方标 `[UNKNOWN]`，不虚构基线数字，也不把历史文档中的旧测量当当前结果。
- 证据层次：**事实** = 代码控制流/常量/数据结构确实存在；**影响** = 由机制推导；**实测** = 本次未做。

## 2. 优先关注的热点总表

优先级为静态判断，`P1` 最高。`实测状态` 全部为 `UNKNOWN`（除非明确引用历史文档），`机制置信` 指控制流把握程度。`[INFERRED]`

| 排名 | 热点 | 领域 | 机制置信 | 潜在影响 | 实测状态 | 证据 |
|---:|---|---|---|---|---|---|
| 1 | 原生 EPUB/DOCX/PDF 全局互斥 + 全量资源驻留内存 | Rust/Core 导出 | 高 | 并发导出串行、峰值内存随全书文本/资源倍增、多任务下吞吐低 | `UNKNOWN` | `rust/src/epub/workers.rs:7-13`；`rust/src/lib.rs:72-146`；`rust/src/epub/export.rs:991-1046, 182-275` |
| 2 | 导出快照 + 视图多层深拷贝 + Python 状态 JSON | Core 导出/存储 | 高 | 大书导出时 Python 堆内存达多份书稿；与原生侧同时存在 | `UNKNOWN` | `storage/run_store.py:525-550, 834-874`；`formats/assemble/export_view.py:74-105`；`formats/assemble/epub_native.py` |
| 3 | Desktop 工作流无全局并发上限，逐任务子进程/线程 | Desktop runtime | 高 | 多项目并跑时 CPU/内存/句柄/SQLite 连接放大；退出与恢复变慢 | `UNKNOWN` | `local_runtime.py:190-196, 242-272`；`workflow_child.py:94-149` |
| 4 | 每次 Desktop `storage_for` 新建 `SqliteStorage` 并做 `PRAGMA quick_check` | SQLite/Desktop | 高 | 列表/读取场景重复全库检查，随书库增大线性变慢 | `UNKNOWN` | `local_backend.py:357-383, 520-591`；`storage/sqlite.py:174-279` |
| 5 | Web 请求在事件循环内执行同步 DB/加锁/队列操作 | Web 后端 | 高 | 高并发下阻塞 ASGI loop、尾延迟与 pool 超时放大 | `UNKNOWN` | `job_service.py:48-69`；`routers/export.py:54-65`；`adapters.py:106, 220` |
| 6 | 前端 19 处独立轮询 + WS 失效批量触发 | 前端 | 中高 | 运行中/完成瞬间请求峰值、CPU 唤醒与渲染抖动 | `UNKNOWN` | `lib/ws.ts:40-116`；`lib/projectQuery.ts:6-49`；各 feature `refetchInterval` |
| 7 | BabelDOC 整书 extract JSON 完整缓冲并缩进落盘 | PDF ingest | 高 | 数百 MB 解码 JSON/字符串常驻内存与 GC 压力 | `UNKNOWN` | `formats/pdf_bridge/client.py:204-238`；`formats/ingest/pdf_babeldoc.py:392-435, 458-463` |
| 8 | MinerU 图片/HTML 累积于内存 + 二次 EPUB 解析 | PDF ingest | 中高 | 扫描/多图 PDF 峰值内存高；大 ZIP/重复解析 CPU 开销 | `UNKNOWN` | `formats/ingest/mineru_epub.py:506-562`（静态函数/注释）；`formats/ingest/pdf_reader.py:71-141` |
| 9 | Workspace 修订/发布历史无压缩，publications 扫描并加载全部 JSON | 编辑工作区 | 高 | 长生命周期项目历史/发布操作随版本数变慢、磁盘增长 | `UNKNOWN` | `editing/workspace.py:77-84, 154-205, 267-315`；`editing/publication.py:22-42, 283-298, 343-366` |
| 10 | LLM 重试/失败转移串行、长时等待与会话锁跨度 | LLM/任务 | 中高 | 单请求尾延迟、失败时同一任务占用长锁/worker 槽 | `UNKNOWN` | `llm/retrying.py:213-275, 408-468`；`llm/limits.py:70-171`；`routers/export.py`/`job_service.py` |
| 11 | 已存在导出目标的外部竞态/失败导出残留 | 文件系统 | 中 | 失败或取消的导出目录可长期占用磁盘；不影响正确性 | `UNKNOWN` | `execution/exporting.py:56-58, 99-107, 122-131`；`export_retention.py` |
| 12 | tiktoken 重复计数/长段分割 | Core text | 中 | 超长段落/批切分 CPU 开销与缓存未命中放大 | `UNKNOWN` | `text/tokens.py:23-37, 128-255`；用户配置 `max_tokens_per_batch` |

> 说明：上表是**按潜在影响与证据强度**的审查排序，不代表已观测到的生产瓶颈。

## 3. LLM 请求、Token 预算、并发与重试

### 3.1 并发/配额控制（机制）

- `RequestLimits`（`packages/core/wenyi_core/llm/limits.py:33-171`）在一次调用内维护：`_active[connection]` 并发计数、`_windows[quota_group]` 的 60 秒配额窗口（RPM/TPM）、`reserved_tokens` 与 budget（最大请求/最大 token/deadline）。`attempt()` 用 `Condition` 等待，每 0.1s 轮询取消/唤醒；仅在获得许可时累加，`finally` 中释放/校正实际 token。`[VERIFIED]`
- 默认预算与并发来自 `ProviderConfig`/`QuotaConfig`/`BudgetConfig`（`llm/configuration.py`）；每 provider/模型有 `max_concurrency`，provider 级 `quota_group` 共享 RPM/TPM 窗口。`[VERIFIED]`
- 统一路由 `RoutedLLMClient._complete`（`llm/router.py`）按 primary→fallback 顺序调用，只有 `is_retryable_provider_error(error, operation)` 成立才切到下一 fallback；ProviderAdapter 内层用 `provider_retry`（tenacity）处理同一 connection 的重试。`[VERIFIED]`
- 重试分类（`llm/retrying.py:203-275`）：`x-should-retry` 头可覆盖；有状态码时 408/409/429/5xx 可重试；无状态码时仅识别超时/连接类错误；`TruncatedResponseError` 仅 synopsis 操作可重试；`is_resumable_provider_interrupt` 额外将 402/408/409/429/5xx、余额/配额消息视为可恢复中断。`[VERIFIED]`
- 退避：指数退避 + 抖动，解析 `Retry-After`/`retry-after-ms` 并封顶 30s；tenacity 的 `provider_retry` 使用 `max_retries` 默认 4（即最多 5 次尝试，具体由配置覆盖）。`[VERIFIED]`（`llm/configuration.py` 默认值、`llm/retrying.py:408-468`）

### 3.2 性能/成本影响（推断）

- **尾延迟由最慢的 serial fallback + 每次退避主导。** 一个请求在单 connection 上多次重试失败后才切换 fallback；对自动翻译大批次意味着长尾与持锁时间放大。`[INFERRED]`
- **配额等待是 head-of-line 阻塞。** 同 quota group 的任务在 `RequestLimits.attempt` 上等待；若一批 worker 同时被限流，等待时间不会释放上层工作流锁/子进程资源。`[INFERRED]`
- **成本记录与预算不是同一来源。** 预算基于 `RequestLimits` 估算/实际 usage；账本由 `UsageCoordinator` 单独 flush。预算控制不会因账本滞后而实时收紧，重试/截断响应都可能形成已计费调用。`[INFERRED]`
- **Provider 通用 JSON 后缀不在 prompt 缓存身份内。** `llm/providers/_openai_compatible.py::base_request_kwargs` 在 JSON 模式给首尾消息追加 `Output must be valid json.`，属于模型可见 prompt 的通用变换；前缀缓存失效更多来自模板/术语/历史消息字节变化，而不是该后缀本身（每次请求相同附加规则）。但供应商侧前缀缓存命中依赖 `PolicyPlan` 排序与 JSON 序列化稳定性。`[INFERRED]`
- **测量建议：** 记录每个 operation 的 attempt 数、retry wait、fallback 次数、queue wait（`llm_request_waiting` 当前只在 reason 变化时发事件，可扩展计数）、input/output/usage；用 FakeClient/注入延迟做固定分布压测，不调用真实模型。`[INFERRED]`

## 4. 前端性能

### 4.1 数据获取/刷新

- **19 处 `refetchInterval`**：页面级 `useProjectQuery` 2.5–3s、progress/stats 2.5–5s、review 3–4s、exports 2s、events 5s、glossary 搜索/分页无轮询、Desktop 连接健康 WS 时把项目轮询提升到 5s。`[VERIFIED]`
- WS 收到 `state`/`final` 或重连/快照差异时，`flush(true)` 遍历 `all` 列表逐 key `invalidateQueries` 并 refetch；普通事件 500ms 合并。一次完成可能触发 project、chapters、workflow、stats、review-runs、review-run、events、chapterUpdates 多个请求并发。`[VERIFIED]`
- 后台时停止轮询和 WS 处理；Desktop 回前台由 `activity.reconcileQueries` 对所有 active queries 执行 invalidate/refetch；凭证与 `chapterWindow` 被排除。`[VERIFIED]`
- **推断：** 在“长书翻译完成/多标签页/低配机器”场景，完成瞬间和回前台瞬间是请求峰值与主线程抖动来源；`chapterIssues` 不在统一失效映射可能导致额外轮询滞后或额外手动刷新。`[INFERRED]`
- **可验证方法：** 用现有 `PLAYWRIGHT_PERF=1` mock fixture，在 `page.on("request")` 统计完成事件后 2s 内请求数、React commit 数与 longtask；在真实 API 上只做同一脚本的录制回放，不与 mock 数字混用。`[UNKNOWN]`

### 4.2 渲染与 DOM

- **已有优化（事实）：** 精读页 65,000 段落场景下仍只挂载可视行（`useVirtualizer` + overscan 6 + `ParagraphRow` memo），pinned 选区端点额外保留；章节窗口 32 行，滚动邻近窗口预取；未变化轮询不触发未变行 render（由 `proofreading-performance.ts` 断言设计）。`[VERIFIED]`
- **大列表：** `EventsPage` 直接把全部事件 `events.map` 渲染为 `<details>`；`Dashboard` 全量项目卡；`ExportPage` 只显示最近 5 条（`.slice(0, 5)`）；`Glossary` 服务端分页。`EventsPage` 长事件流无窗口化是明显潜在热点。`[VERIFIED]`
- **图表：** `UsageChart`/`RunTimeChart` 为手写 SVG/条形渲染（features/progress），依赖 stats 轮询结果；每次查询更新会重算图表数据。未见 memo/拆分热点证据，静态无法判断规模上限。`[INFERRED]`
- **编辑器：** `ParagraphEditor` 在文字变化和尺寸变化时用 `ResizeObserver` + rAF 重算 textarea 高度，读 `scrollHeight` 会触发同步布局；只在编辑单段时活跃，通常成本可接受。`[INFERRED]`
- **第三方开销：** `NotificationToaster` 持续观察侧栏宽度并注入 `<style>`，每次布局变化触发 React state；长期看是小额常驻成本，且与 Sonner DOM 结构耦合。`[VERIFIED]`

## 5. Web/API 后端与数据库

### 5.1 连接池与同步阻塞

- `PostgresRepository.start()` 打开 `psycopg_pool.ConnectionPool`（默认 `min_size=1, max_size=16`，可通过 `DB_POOL_MAX_SIZE` 配置），启动迁移与 settings rebuild。`[VERIFIED]`
- FastAPI 采用同步 `def` 路由 + Starlette threadpool；同时一些 `async def` 入口直接调用同步 DB/锁方法：`job_service.start_job` 在 async 流程内调用 `project_write`、`admit_job`、`enqueue`；`routers/export.enqueue_export` 在 `await to_thread` 取 snapshot 后同步 `admit_export`/`fail_export_admission`；项目创建/上传也有同步调用。`[VERIFIED]`
- `PoolTimeout` 只被映射到 HTTP 503 + `Retry-After: 5`；若池耗尽发生在 async 事件循环线程，阻塞的是全实例而非单个请求线程。`[INFERRED]`
- 锁跨度：`job_service.start_job` 在 `project_write` 锁内 `await enqueue(...)`，Redis 慢/超时会扩大项目写锁持有时间；导出 admission 使用 export-history 锁，可与 workflow 并行。`[VERIFIED]`
- **测量建议：** 以 `asyncio` loop lag probe、每个 HTTP 请求 pool wait/acquire 时间、锁等待时间、Queued/Active 请求数为指标；使用隔离 PG/Redis 做 1/4/16/64 并发请求基线。`[UNKNOWN]`

### 5.2 启动、迁移、配置重建与查询

- 每个 Web API/worker 进程启动都执行迁移与 `rebuild_saved_settings`（在 advisory lock 下）；每个项目设置重建会生成 `configuration_backups` 修订记录。启动风暴（同时扩 worker）可能串行等待同一 advisory lock。`[VERIFIED]`（`apps/api/wenyi_api/adapters.py`、`config_rebuild.py`）
- 项目列表/读取在 Desktop 上会遍历项目并逐个打开/校验 SQLite；Web 是单次 SQL 查询。`[UNKNOWN]` 需要实测列表耗时。
- 用量 flush 使用两个独立 `state_lock` 事务（prepare journal → recover/publish），期间释放锁；这是为了隔离失败，但增加一次额外事务/锁往返。`[VERIFIED]`（`pipeline/run/runtime_usage.py:41-81`）
- **健康检查** `/health` 在 DB 故障时仍返回 HTTP 200 `{status:"ok",db:"unavailable"}`（`routers/health.py`），自动扩缩/探针无法依据状态码摘除病态实例。`[VERIFIED]`

## 6. 文件、内存与存储热点

### 6.1 导出快照与原生导出

- `RunStore.create_export_snapshot` 在 `state_lock` 下读取 manifest 与全部章节，`ExportSnapshotStore` 再 `deepcopy` 一份；`ExportViewStore.load_chapter` 返回深拷贝并缓存；原生 EPUB 导出先把所有替换资源读入、解析 DOM、访问/批处理，再保存全部渲染字符串（`epub/export.rs:991-1046`）。`[VERIFIED]`
- Python 生成 `Options` 时包含每个 segment 的 `source`/`target` 等字段并以 JSON 传给 Rust，因此一份书在导出峰值时至少存在：存储加载副本、快照副本、视图缓存、Python JSON 字符串、Rust 解析后的结构/DOM/输出字符串。`[VERIFIED]` 具体峰值未测。`[UNKNOWN]`
- Rust `workers::admit` 是进程级 `Mutex<()>`，覆盖所有 native EPUB/DOCX/PDF 读写/编辑入口；一次原生调用期间其他请求排队，rayon 只在单次调用内部并行。`[VERIFIED]`
- DOCX 导出是流式逐章 JSON，但 Python 读回完整 `.docx` 再二次写入媒体，带来一次额外 ZIP 全量读写与内存/临时空间；请求的数据流受原生写死模板限制。`[INFERRED]`

### 6.2 PDF 外部后端

- **BabelDOC：** `extract` 把整个响应 JSON 缓存在内存；落盘用 `json.dumps(..., indent=2)`，源注释提到可能“数百 MB 解码 JSON”；`fillback` 为整书逐段构造 payload，一次 HTTP 请求发送。`[VERIFIED]` 峰值内存/耗时取决于书规模，`[UNKNOWN]`。
- **BabelDOC 缓存双路径：** `read_pdf_babeldoc` 写 `<cache>/babeldoc_extract.json`，`read_pdf_babeldoc_once` 写 `<cache>/<digest>/babeldoc_extract.json`；共享 `source/` 缓存目录时可能互相覆盖或重复提取（TD-16）。`[VERIFIED]`
- **MinerU：** 服务按 200 页分块、异步轮询；下载结果 ZIP 到临时目录，渲染时 lazily 打开 bundle，但「图片累积在内存」源注释明确说明；输出 EPUB 后由 `read_epub` 再解析，重复 CPU/IO。`[VERIFIED]`（`mineru_epub.py:549-562` 及注释）
- 外部服务等待默认：MinerU 轮询等待上限 600s、上传/状态 HTTP 超时，BabelDOC extract 默认 600s；等待期间占用任务槽/用户感知延迟。`[VERIFIED]`

### 6.3 工作区/发布历史

- `Workspace` 的修订与 publication 用 JSON artifact 存储；每次 publication 的 `images` 可包含整章多段 before/after 内容；`_records` 读取全部 publication JSON，`_head` 列出全部 artifact key，`_history`/`_view` 重放稀疏操作并读取相关对象。`[VERIFIED]`（`editing/publication.py:22-42, 283-298`；`editing/workspace.py:77-84, 154-205`）
- 未见 compaction/retention 策略；长会话中 `Workspaces._records`/章节缓存会在内存增长。`[VERIFIED]` 影响推断为历史越长越慢、占磁盘/内存越大（TD-19）。`[INFERRED]`

### 6.4 SQLite

- `SqliteStorage._open_connection` 对新连接执行 `PRAGMA quick_check`（关键健康检查无缓存）；`LocalBackend.storage_for` 每次构造新 `SqliteStorage`，因此列表/读取/发布等反复触发检查。`[VERIFIED]`
- WAL + `synchronous=FULL` + 读写锁语义优先持久性，写入延迟必然高于 relaxed 模式；`BEGIN IMMEDIATE` 串行写。`[VERIFIED]`
- 历史时间戳在 SQLite 中使用本地时区 offset 的 ISO 文本并做字典序排序，跨时区/夏令时可能造成顺序偏差（正确性风险 TD-15，也间接影响时间范围查询/索引使用）。`[VERIFIED]`
- `LocalBackend.get_project`/`list_projects` 会打开每个项目 store（需要实际测量确认多少次 `quick_check`/查询）；预期项目数越多，列表延迟越明显。`[INFERRED]`

## 7. 外部/边界进程与打包

- Desktop 每次工作流运行使用一个专属线程（in-process 测试模式）或独立子进程（打包模式），子进程各自打开 SQLite/HTTP 资源；没有 semaphore/最大并发，多个项目可同时生成多个引擎子进程。`[VERIFIED]`
- 导出 worker 的取消是 **非抢占** 的：`asyncio.shield` + 等待 render/publish 完成；失败/取消的渲染不会清理 `<exports>/<id>/` 私有目录（只有已发布历史文件参与 retention 清理），长期运行会累积磁盘占用。`[VERIFIED]`（TD-14）
- 打包/启动成本：`build.rs` 每次编译需 Git 文件枚举、版本解析（必要时调用 uv/hatch-vcs），sidecar 由 PyInstaller 生成；CI 冷构建分别编译 test/release 两套 Rust profile。开发反馈与首次安装体积会受影响；用户启动成本主要在 sidecar 进程拉起与 SQLite/配置初始化，未测启动时延。`[INFERRED]`

## 8. 建议的测量与验证计划（不伪造结果）

1. **先建基线再优化：** 给 CLI/Web/Desktop 各定义小型（≤5 万词、无图）、中型（约 20 万词、多图 EPUB）、压力型（>200 页 PDF/多章）固定夹具；记录 wall time、峰值 RSS、磁盘写入、CPU、DB pool 等待、锁等待、LLM 重试/usage（不调用真实模型）。`[UNKNOWN]`
2. **原生 EPUB/DOCX/PDF：** 在独立进程测 `read`/`export`/`edit` 的峰值 RSS 与耗时，分别 running 1/2/4 并发，验证 `workers::admit` 排队曲线；同时测 `ExportSnapshotStore` 前后的内存差。`[UNKNOWN]`
3. **Desktop 列表与 runtime：** 准备 10/100/1000 项目 catalog，测 `list_projects`/`get_project`/打开详情与工作流并发的 SQLite 锁等待、`quick_check` 次数/耗时；验证全局并发限制前后的资源曲线。`[UNKNOWN]`
4. **Web API：** 在隔离 PG/Redis 环境压测 `/projects` 列表/详情、启动任务、导出 admission，采集 ASGI loop lag、pool timeout 计数、项目写锁持有时间；比较将同步 DB 操作移到线程池前后。`[UNKNOWN]`
5. **前端：** 用现有 mock fixture 测量完成事件/回前台后 5s 内的请求数、长任务数、React commit 数；再在真实 API 和打包 WebView 上复测，分开报告 mock、Chromium、WebKit 三组数据。`[UNKNOWN]`
6. **LLM 重试/配额：** 只用 FakeClient 注入可重试/不可重试/慢响应，测 attempt 数、等待时间、fallback 与 usage 记账；核对 `x-should-retry`/Retry-After 上限导致的长尾。`[UNKNOWN]`

## 9. 分领域热点卡（证据 → 机制 → 影响 → 验证）

### 9.1 EPUB/PDF/DOCX 导出峰值内存

- **证据链：** `RunStore.create_export_snapshot` 在锁内读取所有章节（`storage/run_store.py:525-550`）；`ExportSnapshotStore.__init__` 对 manifest 与每章 `deepcopy`/`model_copy(deep=True)`（`:852-874`）；`ExportViewStore.load_chapter` 再次向调用者交付深拷贝并缓存转换后的章节（`formats/assemble/export_view.py:74-105`）；`epub_writer._assemble_epub` 把每段 source/target 组进 Python `Options`/JSON 后调原生；`epub/export.rs` 的 `resource_pages`/`prepare` 先读所有待改资源、解析 DOM 并收集 `Page`，随后才做 ZIP 重写。`[VERIFIED]`
- **机制：** 同一本书在导出峰值至少同时存在于：存储读取对象、快照对象、视图缓存、Python `Options` 对象与序列化 JSON 字符串、Rust 反序列化 `Options`、各资源 DOM/渲染输出字符串。原生入口还持有 `workers::admit` 全局锁，使同进程其他格式操作必须等待。`[VERIFIED]`
- **可能影响：** 数十万字+图片/多 XHTML 的 EPUB 峰值内存随书大小与资源数近似线性叠加；更大风险来自同时存在多份 book copy 与字符串，而非单个 DOM。并发导出在单进程内基本被串行化（原生调用期间），但多个 API/worker 进程可各自持有锁。`[INFERRED]`
- **验证：** 大型合成 EPUB（多章、多内嵌图、长段落）分别测 Python 侧 `tracemalloc` 峰值、Rust `getrusage`/allocator 报表与总进程 RSS；在 `create_export_snapshot` 前后设采样点；比较单本/两本并发。`[UNKNOWN]`

### 9.2 BabelDOC / MinerU 的批处理内存与往返

- **BabelDOC：** extract 是单个同步 HTTP 请求，响应完整读入 JSON（`formats/pdf_bridge/client.py`），随后以 `indent=2` 写缓存并整体重读；`_releasing_paragraphs` 只缓解后续章节构造的一份占用。fillback 为整书 translations/annotations/rows 构造大 JSON 并流式写临时文件后 POST，客户端内存仍保留整个 Python 结构。`[VERIFIED]`
- **MinerU：** 按 200 页分块上传/轮询；结果 ZIP 不整体解压，但 `render_mineru_results` 会构造并累积渲染出的章节/图片数据，输出 EPUB 后又由 native EPUB ingest 重新 ZIP 读取和解析。图片大小与数量对内存/磁盘的共同压力取决于服务输出，不能只以页数估算。`[UNKNOWN]`
- **验证：** 用伪桥接/伪 ZIP 大小梯度（例如仅图片图/多页表格/公式）在独立进程测 `read_pdf`、`extract`、`fillback` 的 RSS 曲线与临时目录峰值；用 mock HTTP 确保可重复。`[UNKNOWN]`

### 9.3 数据库/锁对尾部延迟的放大

- **项目写锁跨网络等待：** `start_job` 持有 `project_write` 进入 `await enqueue(...)`；Redis 不健康或事件循环 busy 时，其他写项目请求收到 409/等待，项目级而非全局但会阻塞单项目交互。`[VERIFIED]`
- **导入/导出/保存队列：** export admission 是独立 export-history 锁且允许与 workflow 并行；但发布、历史清理、打开/下载 lease 都参与 export-history 协调，频繁导出/下载可与 publish 竞争同一项目锁。`[VERIFIED]`（`export_retention.py`、`local_backend.py:1311-1453`）
- **长事务/重启：** PG 启动为每个迁移/重建 settings 建立 advisory lock；多副本/worker 同时冷启动会排队；`rebuild_saved_settings` 每次启动运行，对配置行有写/备份可能产生争用。`[VERIFIED]`
- **验证：** 采集锁等待直方图（project write、export history、state）与 pool wait；在隔离 PG/Redis 上用 1/2 worker、并发启动和混合读写测 p50/p95/p99；区分 HTTP 503（PoolTimeout）与 409（project busy）。`[UNKNOWN]`

### 9.4 前端交互的响应性

| 场景 | 机制 | 观察指标建议 |
|---|---|---|
| 首次打开精读页 | manifest/prepare 分支后 `VirtualChapter` 首屏只渲染少量行，32 段窗口初始 HTTP；字体/主题加载 | 首屏 visible、chapterWindow 次数、longtask、React commits（现有 perf 测试同口径） |
| 运行中轮询 | project/chapters/stats/workflow 等独立间隔叠加；每 3s `/updates` 增量请求；WS 正常时仍保留 local fallback | 每个 request 的 URL 计数、network bytes、主线程 idle 占比 |
| 完成/失败瞬间 | WS 强制 flush 触发所有 snapshot key；同时 polling 收尾；图表/表格重算 | 完成事件后 2s 请求峰值、React commit 数、INP/longtask |
| 回前台 | Desktop `reconcileQueries` 对所有 active 查询 invalidate + refetch；`useProjectQuery` 也会对快照重取 | 回前台 3s 内请求数、重复请求数、cache miss（无数据）比例 |
| 大事件列表 | `EventsPage` 全部 `events.map` 渲染 `<details>`，无窗口化；payload 展开时呈现结构化 JSON | 事件数 100/1000/5000 时首次渲染时间、DOM 节点数、内存 |
| 导航 chunk 预热 | 首屏后 1s 顺序 warm 每个页面，前台空闲时 | 首屏可交互时间、后台网络吞吐、路由首次点击等待 |
| 段落编辑 | 保存时整章/窗口刷新与 revision 校验；焦点恢复 | 保存→可继续编辑延迟、请求数、失焦/回焦次数 |

### 9.5 资源使用反模式检查（静态清单）

- **已确认存在：** 逐条轮询叠加、快照+深拷贝、整书 JSON 缓冲、全局互斥、每次连接 `quick_check`、无界 workflow、未清理失败导出目录、无压缩历史。`[VERIFIED]`
- **未发现或未确证：** 前端没有发现全量轮询所有项目详情的全局定时器（Dashboard 只轮询项目列表，项目详情仅在路由/选中项按需查询）；术语表为服务端分页，事件页是明显例外；未看到为每个单元格创建 WebSocket；LLM 重试在分类为不可重试时不会自动切 fallback 或重发（见 `llm/router.py`/`retrying.py` 条件）。这些是静态观察，不排除其他热点。`[VERIFIED]` / 影响 `[UNKNOWN]`
- **观察：** `tiktoken` 的 `get_encoding("cl100k_base")` 只 `lru_cache(maxsize=1)` 初始化一次，但 `count_tokens` 的调用在切块/预算/长段拆分时可能重复计算同一文本，尤其二分切分 O(log n) 次；当前无计数缓存。`[VERIFIED]`（`text/tokens.py:23-37, 128-255`）

### 9.6 建议的测量顺序与停止条件

1. 先测“无外部服务”的前端 mock 与 Python 本地导出峰值，复现成本低且可直接定位深拷贝/全局互斥/快照开销。`[UNKNOWN]`
2. 再测隔离 PostgreSQL/Redis 下的 Web admission、export 排队与 SQLite 项目列表；只有服务级数据才能支持 pool/lock 调优。`[UNKNOWN]`
3. 最后在打包 Desktop（真实 WebView + 安装包）复测精读滚动/请求峰值、更新安装与真实文件对话框；未取得真实数据前不将 mock 指标写成用户承诺。`[UNKNOWN]`

## 10. 测量产出格式与不混淆原则

1. 每次测量记录：commit、OS/CPU/内存、数据夹具摘要（章节数、词数、图片数）、冷/热缓存、并发数、迭代次数、p50/p95/max、峰值 RSS、磁盘写入、错误/重试计数。`[UNKNOWN]`
2. 历史文档中的实测数字（如旧精读基线）只在其注明环境有效；不能拿来作为当前代码或真实 WebView 的验收门槛。`[VERIFIED]`
3. 将“单元/合成/mock WebView/真实服务”四类结果分开报告；本审查只提供静态热点与测量计划，未产出性能数字。`[VERIFIED]`

## 11. 事实 / 推断 / 未知

- **事实（`VERIFIED`）：** §3–§7 中引用的常量、数据结构、锁、内存中全量缓冲、事务边界、轮询/WS 机制、轮询点数量、SQLite `quick_check`、工作流无界并发、导出非抢占/失败目录不清理、publication 无压缩、`workers::admit` 全局互斥、LLM 重试/配额结构均直接来自源码。
- **推断（`INFERRED`）：** 各项对真实延迟/峰值内存/吞吐的影响排序与严重度；并发场景下的锁竞争和 GC 抖动；外部 BabelDOC/MinerU 真实负载的内存峰值。未执行任何 benchmark，不声称绝对数值或已发生的 OOM/超时事故。
- **未知（`UNKNOWN`）：** 所有具体性能数字（耗时、RSS、吞吐、请求峰值、CPU）、真实 WebView 渲染性能、PG pool 实际饱和阈值、各操作系统文件系统行为、长时间运行历史累积速度；以及优化后收益。相关旧测量文档中的数字仅代表历史环境，不是本次验证结果。
