# Desktop 组件与原生宿主（Tauri / Sidecar / 安装包）
> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

## 1. 组件全景

Wenyi Desktop 由三层组成：`[VERIFIED]`

1. **Rust 原生宿主**（`apps/desktop/src`，29 个文件约 15,497 行（含空行；非空行口径约 14,619 行），其中约 5,724 行为内联单元测试）：Tauri 2 应用、WebView 生命周期、单实例、sidecar 进程管理、原生保存/拖放、更新器、诊断、通知、托盘/窗口/缩放、凭证相关 IPC。
2. **Python 本地引擎 sidecar**（`apps/desktop/backend/wenyi_desktop`）：PyInstaller 打包的 `wenyi-engine[.exe]`，在随机 `127.0.0.1` 端口上提供私有 HTTP/WS 服务；使用本地 SQLite catalog、系统密钥库/会话凭证、BabelDOC 插件和更新恢复逻辑。
3. **Desktop React 前端**（`apps/desktop/frontend/src`，28 文件/2,438 行）：共享 `@wenyi/ui` 页面 + 原生平台适配器，通过 `window.__WENYI_DESKTOP__` 与 `window.__TAURI_INTERNALS__` 连接宿主。

配置：`apps/desktop/tauri.conf.json` 定义产品名 `Wenyi Desktop`、identifier `org.wenyi.desktop`、`frontendDist: frontend/dist`、空权限 capability、CSP 与 updater `requireSignedVersion`；`tauri.bundle.conf.json` 在打包时启用 bundle 并包含 sidecar、`LICENSE`、核心第三方声明；`tauri.windows.conf.json`/`tauri.macos.conf.json` 提供平台 bundle 目标。`[VERIFIED]`

## 2. 启动与进程模型

- **启动顺序**（`apps/desktop/src/main.rs:258-573`）：解析 `--data-dir`/`--version`/`--help`（Windows 额外 `--uninstall-user-data`）→ 解析 workspace → 进入单实例 → 打开诊断 → 获取 profile lease → 安装 panic hook → 断言安装目录与数据根不重叠 → Windows AUMID/graphics 初始化 → 构建 Tauri 应用。
- `setup` 中加载通知中心，然后启动后台线程调用 `start_backend`，**与 WebView 创建并行**；WebView 先隐藏构建，加载完成后显示；托盘安装成功、启动检查更新后进入主循环（`main.rs:411-464`）。
- 监控线程每 250ms 刷新窗口可见性/最小化状态，每 8 次 tick 尝试后台失效恢复，并检测 engine 意外退出；退出时发布唯一错误并 disarm 通知（`main.rs:466-498`）。
- `CloseRequested` 在有托盘且宿主可用时隐藏窗口，否则最小化；`ExitRequested` 在已完成关闭前被拦截；显式 Quit 才进入 `begin_shutdown`。停服顺序：等待原生保存任务 → 关闭 sidecar → 冲刷诊断 → `exit(0)`（`main.rs:525-573`）。
- **数据根默认值**：Windows `%LOCALAPPDATA%\Wenyi\Desktop`；macOS `~/Library/Application Support/Wenyi/Desktop`；Linux `$XDG_DATA_HOME/wenyi/Desktop`；`--data-dir` 可覆盖。`[VERIFIED]`（`paths.rs:21-48`）

## 3. 单实例与所有权锁

| 项目 | 事实 |
|---|---|
| 主锁 | `<data-root>/locks/.desktop-instance.lock`，OS 文件锁；不删除锁文件。 |
| 发现文件 | `.desktop-instance.json`：`protocol`、`port`、`pid`、16 字节随机 `instance`；**不含 token**。 |
| 激活协议 | 第二实例连接发现端口，发送 16 字节 magic + 16 字节 instance id；返回 1 字节 `Starting/Activated/Closing/Unreachable`。 |
| owner 证明 | 32 字节随机能力值仅通过 stdin 传给 Python 子进程，用于 `NativeOwner` 校验；不落盘。 |
| 引擎锁 | Python 进程持有 `.desktop.lock` 与 profile/writer lease；Rust 在启动前非阻塞探测该锁，避免替换仍存活的 writer。 |
| 启动失败 | 第二实例在 3s 超时内无法确认激活则显示 `Unreachable`/`Closing`，不会抢占主锁或创建第二窗口。 |

证据：`apps/desktop/src/instance.rs:23-24, 134-153, 170-208, 299-360`；`apps/desktop/src/profile.rs:139-203`；Python `ownership.py`/`local_runtime.py`。`[VERIFIED]`

## 4. Sidecar 进程管理

- **功能职责：** 启动、等待就绪、转发协议、回收 Python 引擎；对外提供 `Backend`。`[VERIFIED]`
- **核心文件/入口：** `apps/desktop/src/process.rs` 的 `Backend::spawn`（207-278）、`wait_ready`（179-186）、`receive_protocol`（384-457）、`shutdown_with_timeout`（348-376）。
- **输入输出：** 输入为安装资源目录、workspace、owner proof、诊断与通知中心；输出为 JSON 连接信息 `{"apiBase":"http://127.0.0.1:<port>","token":"..."}`。sidecar stdin/stdout 为协议管道，stderr 直接丢弃为 `Stdio::null()`，Windows 使用 `CREATE_NO_WINDOW`。`[VERIFIED]`
- **环境与参数：** `--data-dir`、`--install-root`、`--native-startup`、`WENYI_API_TOKEN`（256-bit hex）、`WENYI_DIAGNOSTICS_PROTOCOL=1`、`WENYI_DESKTOP_VERSION`、`WENYI_DESKTOP_ENGINE_VERSION`。`[VERIFIED]`
- **协议帧：** 逐行读取并限制 `MAX_RECORD`：`WENYI_DIAGNOSTIC <json>` → 诊断 ingest；`WENYI_NOTICE <json>` → 仅就绪后通知中心；`WENYI_FAILED {"code":...}` → 类型化启动失败（`version_mismatch`/`legacy_catalog`/`upgrade_recovery_required`）；首个合法 `WENYI_READY {"protocol":1,"port":N,"pid":child}` → 连接。`ready()` 校验协议版本、端口非 0 与 exact child PID；后续未知输出丢弃。`[VERIFIED]`
- **异常处理：** 60s 启动超时；启动失败类型映射为静态用户指引；`shutdown_with_timeout(30s)` 先写 `{"command":"shutdown"}`，超时再 `kill()` 并 `wait()`；`Drop` 再次调用 shutdown。`[VERIFIED]`
- **Python 侧：** `watch_parent` 读取 stdin，收到 shutdown 或 EOF 触发 ASGI 退出，并启动 30s `os._exit(1)` watchdog（`apps/desktop/backend/wenyi_desktop/desktop.py:150-163`）；工作流子进程同样观察 owner stdin（`packages/backend/wenyi_backend/execution/process.py:213-240`）。
- **已知问题/影响：** 未使用 OS Job Object/进程组，强杀只保证直接子进程；后代依赖 pipe EOF/watchdog（TD-32 相关风险）。`[INFERRED]`
- **本机 debug 覆盖：** 仅 debug 构建允许 `WENYI_DESKTOP_PYTHON` 启动开发 Python；Windows venv 通过 `__PYVENV_LAUNCHER__` 启动 base interpreter，避免 redirector 破坏 PID 认证。`[VERIFIED]`

## 5. WebView 信任、CSP 与导航边界

| 控制 | 行为 | 证据 |
|---|---|---|
| 导航 allowlist | 仅 `tauri://localhost` 或 `http(s)://tauri.localhost`，要求无 username/password/port；其他 URL 拒绝导航，新窗口一律 `Deny`。 | `main.rs:36-45, 437-438` |
| CSP | `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' ipc: http://ipc.localhost http://127.0.0.1:* ws://127.0.0.1:*; frame-src 'none'; object-src 'none'; base-uri 'self'; form-action 'none'`。 | `apps/desktop/tauri.conf.json:17` |
| Tauri capability | 唯一 capability `web-only` 只绑定 `main` 窗口，`permissions: []`；不向页面开放插件/core 权限，仅自定义 app commands 可用。 | `tauri.conf.json:18-24` |
| 命令鉴权 | 每个 `#[tauri::command]` 检查 `window.label() == "main"` 与当前 URL 仍为 trusted；部分同时检查 `closing`/`error`。 | 各 command 入口（见 §6） |
| 生命周期注入 | Rust 通过 `initialization_script`、`on_page_load` 和 `window.eval` 注入 `__WENYI_DESKTOP__`/状态事件；只在 trusted URL 上执行。 | `main.rs:152-165, 436-444` |

**信任模型（事实）：** 页面在加载后持有 `apiBase` 与 bearer token；任何在 trusted origin 执行的脚本都能访问 loopback API 与全部 IPC。`[VERIFIED]`
**残余风险（推断）：** XSS 或前端供应链污染可读取 token（含 `/desktop/credentials/{connection}/secret` 显式 reveal 接口）并触发原生文件对话框/更新等操作；原生更新仍要求签名制品，文件写仍需用户对话框路径；CSP 禁止外部脚本但允许内联样式（TD-27）。`[INFERRED]`

## 6. IPC 命令与前端适配器清单（22 个）

| 功能域 | Rust 命令 | 主要位置 | 前端适配器 / 组件 |
|---|---|---|---|
| 目录选择 | `native_library_choose` | `library_choose.rs:21` | `library.ts`；`ProjectLocationPicker`/`Dashboard` |
| 拖放源 | `native_drop_release`、`native_drop_upload` | `native_drop.rs:336, 347` | `nativeDrop.ts`；`SourceFilePicker`/`CreateProject` |
| 原生导出 | `native_export_save`、`native_glossary_save` | `native_export.rs:1081, 1091` | `nativeExport.ts`；`ExportPage`、`transport.download` |
| 更新 | `desktop_update_status`、`desktop_update_check`、`desktop_update_download`、`desktop_update_install` | `updates.rs:227, 462, 468, 857` | `DesktopUpdates.tsx` |
| 诊断 | `desktop_diagnostics_status`、`_record`、`_detail`、`_export`、`_cancel`、`_clear`、`_open` | `diagnostics_ui.rs:35-184` | `diagnostics.ts`、`DesktopDiagnostics.tsx` |
| 通知 | `desktop_notifications_set_locale`、`_permission`、`_enabled`、`_set_enabled` | `notifications/mod.rs:465-538` | `notifications.ts`、`DesktopNotifications.tsx` |
| 缩放 | `desktop_interface_zoom` | `interface_zoom.rs:177` | `InterfaceZoomSettings.tsx` |
| 提供商页面 | `desktop_open_provider_console` | `system_open.rs:30` | `providerConsole.ts` |

- **调用方式：** 前端直接取 `window.__TAURI_INTERNALS__.invoke`，未使用 `@tauri-apps/api` 封装；共有 8 个桌面源文件引用该内部全局，错误经 `ipcError.ts` 统一成 `{code,message}`。`[VERIFIED]`
- **主要缺口：** 命令名/参数/响应结构是 TS 与 Rust 手写对应；只有 `IpcErrorCodes` 有 Rust 单元测试保持与 TS 一致（`ipc_error.rs:119-203`）。`[VERIFIED]`

## 7. 原生导出、保存与拖放

### 7.1 `native_export` 组件卡

- **职责：** 在原生侧完成导出创建、等待、下载与原子保存；renderer 只传项目 ID/选项/导出 ID，不传目标路径或凭据。`[VERIFIED]`
- **核心入口：** `native_export_save`、`native_glossary_save` → `save_native`（`native_export.rs:1100`）→ `run_save`（959）→ `save_created_export`（1048）。
- **数据流：** `POST /desktop/projects/{pid}/exports/plan`（或按 exportId 的 plan/glossary plan）取得权威 `{filename, extension, label, request, protected_roots}` → `rfd` 原生保存对话框 → `admit`（606）校验扩展名/目标目录/是否已存在 → `POST /projects/{pid}/exports`（新导出不重试）→ 每 500ms 轮询 `/projects/{pid}/exports` 直到 `done`/terminal → 流式读取 `/desktop/projects/{pid}/exports/{id}/content` → 写同目录临时文件 → `sync_all` → 重验目录/目标 → 原子发布。
- **安全机制：** `no_symlinks` 拒绝祖先符号链接；`Target` 保存目录 `cap_std::Dir` 与 `same_file` 身份；Windows parent handle pinning；`Saves::protect` 记录源文件身份（上限 1,024）与别名，禁止覆盖源文件/受保护根；关闭时 `close_if_idle` 拒绝新保存；临时文件名随机 `.wenyi-*.tmp`，未确认存在时不覆盖已有文件。`[VERIFIED]`
- **异常处理：** 错误码来自 `ipc_error::codes`（`export_destination_invalid`、`export_transfer_interrupted`、`export_closing` 等）；失败后临时文件由 `Temporary` Drop 清理；已创建导出的不确定状态要求用户查历史后重试；原生日志只记录事件/固定字段。`[VERIFIED]`
- **已知风险：** 已存在目标的路径存在“校验后外部进程替换”的时间窗，代码注释明确不做 exchange/rollback；Windows 对已存在文件使用 rename 替换语义，只有不存在的目标走 no-replace 发布。`[VERIFIED]` 文件系统极端竞态下存在覆盖/丢失窗口（TD-24 类风险，当前无用户报告）。`[INFERRED]`

### 7.2 `native_drop` 组件卡

- **职责：** 把 OS 拖入文件变为短暂、可消费的能力句柄；不把任意文件系统路径直接暴露为写权限。`[VERIFIED]`
- **入口：** `main.rs` 的 `WindowEvent::DragDrop` → `native_drop::event`（407）→ `wenyi:native-drag` CustomEvent；前端 `nativeDrop.ts:33-75` 计算是否在 drop zone 内并调用 `native_drop_upload(handle, project)`。
- **Grant 机制：** 最多 2 个 grant，TTL 15 分钟；`Grant::new` 要求扩展名属于 `epub|fb2|txt|text|md|markdown|html|htm|pdf|docx`、常规文件、大小 > 0，并用 `open_regular`（Unix `O_NOFOLLOW|O_NONBLOCK`，Windows `FILE_FLAG_OPEN_REPARSE_POINT`）打开；记录 `same_file::Handle`、大小/mtime/ctime 指纹。`[VERIFIED]`
- **上传：** `native_drop_upload` 取出 grant 并再次校验；`SourceReader` 在每块读取前后重验身份/指纹，流式 multipart 到 loopback `/projects`，超时 1 小时，响应上限 1 MiB；先向 `Saves` 登记源路径防导出覆盖；全局 `begin_upload` 保证同时只有一个上传；错误码覆盖不支持格式、空文件、过多文件、上传忙、引擎不可用等。`[VERIFIED]`
- **撤销：** `native_drop_release` 立即移除 grant；窗口级微任务释放未被 drop zone 接收的 source。`[VERIFIED]`
- **已知问题：** 扩展名允许列表在 Rust、后端 `input_formats`、前端扩展名映射三处维护；当前一致，但新增格式易漏改（TD-34）。`[VERIFIED]`

## 8. 更新、备份与恢复

### 8.1 Rust `Updates` 组件卡

- **模式：** `Automatic` 仅当非 debug、编译期 updater 公钥非空、当前版本为稳定 SemVer，且平台为 Windows x64 已注册 per-user 安装、macOS arm64/x64 或 Linux x64 AppImage；其余为 `Manual` 或 `Unconfigured`（`updates.rs:106-120, 181-210`）。`[VERIFIED]`
- **检查/下载：** 自动模式使用 Tauri updater，固定同仓库 `latest.json` 地址并校验下载 URL 前缀为 `/{repo}/releases/download/`；手动模式请求 GitHub API，禁止重定向、30s 超时、响应上限 1 MiB、过滤 draft/prerelease，仅接受稳定版本；下载字节保存在内存 `Arc<Vec<u8>>`，不落地缓存。`[VERIFIED]`
- **安装闸门（`updates.rs:736-856`）：**
  1. 校验准备状态与 connection；获取 `profile.exclusive()` lease。
  2. `Saves::close_if_idle()` 拒绝仍有原生保存；关闭 admission 并 `disarm` 通知；通知前端 closing。
  3. 调 Python `POST /desktop/updates/prepare` 与 `POST /desktop/updates/backup-plan`。
  4. 停止并确认 sidecar 退出；验证 writer quiescence。
  5. `install_prepared`：先创建并验证快照（`migration::snapshot_sources` + `arm_upgrade`），再调用 `update.install(bytes)`；**备份失败不会进入安装器**。
  6. 失败路径 `recover` 尝试启动旧引擎、重新开放 `Saves`/通知并发布新连接；成功路径标记 closed 并 `app.restart()`。
- **快照格式（`migration/backup.rs`）：** 对权威源（catalog、WAL/SHM/journal、项目目录、外部库项目源）做字节复制排除 `.lock`；拒绝链接/特殊文件/非本人文件；检查空间并用 1.1 倍余量；写 `MANIFEST.json`（schema 2，含 `files` 逐文件 SHA-256、`sources` 源映射）与 `.upgrade-attempt.json`（schema 1，`snapshot`、`target_version`、`manifest_sha256`、phase `prepared`）；`verify` 重新校验。`[VERIFIED]`
- **Python 恢复（`apps/desktop/backend/wenyi_desktop/updates.py`）：** 启动时检查 attempt marker/manifest/源文件身份与 SQLite `quick_check`；阶段 `prepared → quarantining → publishing`；`finish_upgrade_startup` 在成功启动后消费 attempt；显式 `--recover-upgrade` 离线恢复；`prune_backups` 保留策略。`[VERIFIED]`
- **缺口（TD-07/TD-29）：** Rust 写 manifest、Python 读 manifest 是两套独立实现，当前没有跨语言 fixture/interop 测试把 Rust 实际写出的快照交给 Python 恢复；`MANIFEST.json` 与 `backup-plan` JSON 未由 OpenAPI/共享 schema 生成；`/desktop/updates/*` 因 `include_in_schema=False` 不在 `desktop.d.ts`。`[VERIFIED]`
- **前端映射缺口：** `DesktopUpdates.SUCCESS_LABELS` 只映射 `update_busy`/`update_unavailable`/`update_check_failed`/`update_install_failed`，`update_backup_failed` 会落到通用 `install_failed` 文案；`Status["error"]` 联合也缺 `backup_failed`。`[VERIFIED]`（TD-29）
- **发布签名：** updater 签名与 OS 代码签名/公证分离；稳定发布由 `scripts/release/desktop_updates.py` 校验 `.sig` 与 key id 并最后上传 `latest.json`；当前 CI 未执行 Windows/macOS OS 签名或 macOS notarization。`[VERIFIED]`

## 9. 诊断组件

- **Rust 核心：** `diagnostics.rs`（1,569 行）定义固定 `Event` 枚举、`Source` 白名单、`attributes()` 字段投影、单写入线程 + 有界队列（4,096；INFO/DEBUG 更低水位）、单文件 10 MiB/总量 200 MiB 限制、7 天保留、前端每分钟最多 60 条、20 MiB ZIP 打包上限、`.owner.lock` 单写者与 `.session-active` 非正常退出标记；目录不可写时退化到有界内存缓冲。`[VERIFIED]`
- **IPC：** `diagnostics_ui.rs` 的 7 个命令分别提供状态、记录固定事件、开关 30 分钟详细日志、导出 ZIP、取消导出、清空（原生确认框）、打开日志目录。导出沿用 `native_export::save_diagnostics` 的原生保存与目标保护管线。`[VERIFIED]`
- **前端：** `installDiagnostics()` 在模块导入时注册 `error`/`unhandledrejection` 监听并上报固定事件名；`reportDiagnostic` 每个事件 1s 限流；不传异常对象、URL、书目文本。`DesktopDiagnostics` 页面在 `detailSeconds > 0` 时每秒刷新状态。`[VERIFIED]`
- **异常：** 日志写入失败只标记 `degraded` 并保留内存记录，不阻止启动；`diagnostics::record` 对未知来源事件直接丢弃。`[VERIFIED]`
- **已知问题：** 诊断面板的部分原生对话框/错误说明是英文硬编码；`diagnostics_ui::startup_failure` 在窗口创建前用 `rfd::MessageDialog`。`[VERIFIED]`

## 10. 通知组件

- **职责与入口：** `notifications::Center`（`notifications/mod.rs:294-446`）管理启用偏好、locale、通知投递与去重/限频；Python sidecar 通过 `WENYI_NOTICE` 帧提交任务完成/失败/超时/引擎停止等通知。
- **运行机制：** 独立 worker 线程顺序处理 `Notice`、`EngineStopped`、`Locale`、`Success` 命令；仅 engine 就绪后 `is_ready` 的 notice 才进入；去重键 `run:<run_id>` 保留 10 分钟（上限 512）；全局限频 5 次/窗口；sink 不可用/权限拒绝时尝试 attention fallback（闪烁/Dock bounce）；成功通知可单独关闭。
- **平台实现：** Windows 使用 WinRT Toast + AUMID + 图标注册；macOS 使用 `UNUserNotificationCenter` 与 delegate；Linux 走 Freedesktop D-Bus 通知；偏好保存在工作区 `notifications.json`，读取失败默认关闭。
- **权限：** `desktop_notifications_permission(request=true)` 只在用户显式点击“允许通知”时触发；macOS 查询/请求授权，其余平台返回 `not_required`。
- **已知问题/边界：** 通知标题正文在 Rust 中按 `locale == "zh-CN"` 手写分支，未复用共享 i18n 资源；Linux D-Bus 的 ignored 测试需要隔离 `dbus-run-session`，当前 workflow 未发现自动化调用。`[VERIFIED]`

## 11. 托盘、后台、窗口状态与缩放

- **托盘/后台（`background.rs`）：** 3 项菜单 Show Wenyi / Export diagnostic report（Ctrl/Cmd+Shift+D）/ Quit；Linux 通过 D-Bus 检查 StatusNotifierWatcher 与图标所属 PID，无可用 tray host 时关闭按钮改为最小化而非隐藏。`[VERIFIED]`
- **前台/后台：** 后台状态布尔值通过 `window.__WENYI_DESKTOP_BACKGROUND__` 与 `wenyi:desktop-visibility` 推给前端；前端停止 WS 渲染、轮询与 idle 预热，回前台时通过 Desktop `activity.ts` 对 active queries 统一 invalidate/refetch。`[VERIFIED]`
- **窗口状态（`window_state.rs`，887 行）：** 按数据根持久化普通 bounds、最大化、全屏；恢复时约束在工作区内；最小逻辑宽度 `MIN_WIDTH` 保持内容可用。`[VERIFIED]`
- **界面缩放（`interface_zoom.rs`）：** 80/90/100/110/125% 预设，Ctrl/Cmd+0 复位；各平台调用 WKWebView pageZoom/WebView2/GTK 缩放并持久化；失败保留旧值并回滚/提示。`[VERIFIED]`
- **右键菜单：** 前端仅对文本输入/可编辑区域保留原生编辑菜单，其余屏蔽浏览器菜单，让 React 自定义段落菜单可用。`[VERIFIED]`

## 12. 凭证、系统密钥库与 reveal 接口

- **Rust/前端：** `ProviderConnections`、`DesktopCredential`、`MinerUCredential` 通过 HTTP 访问 `/desktop/credentials*` 与 `/desktop/external-credentials/mineru*`；`ProviderDialog` 支持“先验证 key → 保存配置 → 保存凭证”的两段流程，失败时保留草稿并提供重试。保存期间 `updateSafety` 记录 pending 字段并阻止更新安装。`[VERIFIED]`
- **Python：** `CredentialStore` 在系统 keyring 可用时把密文凭据写入系统密钥库，catalog SQLite 只保存 mode/reference/storage；无系统密钥库时 `auto` 降级为 session-only 内存，并在 UI 显示“仅本次会话”警告。`[VERIFIED]`
- **Reveal：** `GET /desktop/credentials/{connection}/secret` 与 MinerU `/secret` 返回手动保存的 key 供前端掩码显示/眼睛揭示；环境变量 key 不会经该接口返回。`[VERIFIED]`
- **安全边界：** 凭证通过 bearer token 鉴权且路由限定 Desktop-only；但 token 在 trusted WebView 中可读，XSS/前端依赖被污染时可调用 reveal 接口读取用户手动保存的 key（TD-27）。`[INFERRED]`
- **已知问题：** 保存流程不是配置保存与钥匙串写入的单一原子事务；失败可能留下“连接已注册但尚无 key”的可恢复中间状态；Rust/TS 的凭证错误文案大多为英文/独立映射。`[VERIFIED]`

## 13. BabelDOC 插件组件

- **定位：** 外部 AGPL 插件进程，经 loopback HTTP 与本地引擎通信，不进入主 Python 依赖图；主进程不 import `babeldoc`/`pdf2zh`。`[VERIFIED]`
- **生命周期：** `BabeldocPlugin`（`apps/desktop/backend/wenyi_desktop/babeldoc_plugin.py`）管理安装、启动、停止、更新与取消。运行时位于 `<data-root>/runtime/plugins/babeldoc/installed/<32hex>`；安装包和模型包从固定 GitHub release manifest 下载，校验 SHA-256，解包限制路径穿越/链接/大小/条目数，写入新随机目录；启动子进程带随机 bearer token，等待带 PID/端口的 ready JSON 并请求 `/health`。
- **更新：** 下载新版本期间旧服务继续运行；取得更新 guard 后切换，启动新版本失败则恢复旧版本；更新/安装期间旧版本目录暂不删除。
- **状态：** 前端 `BabeldocPlugin.tsx` 轮询状态（运行中每秒、稳定状态每 30s），提供启用/禁用/取消/检查更新/更新按钮与确认对话框；错误展示部分依赖对英文拒绝句的匹配。
- **信任风险：** manifest 仅通过 HTTPS 获取，格式/哈希由 manifest 自身给出，没有独立的 manifest 签名或固定公钥校验；仓库/release/TLS 链被攻破时可能下载并执行被替换的 bridge（TD-05）。`[INFERRED]`
- **UI 测试：** `apps/desktop/frontend/tests/babeldoc-plugin.spec.ts` 等通过 mock `__TAURI_INTERNALS__` 和 HTTP 路由覆盖正常/拒绝/更新流程；未启动真实插件进程。`[VERIFIED]`

## 14. Desktop 前端适配层与 Web 差异

- **Desktop 入口：** `apps/desktop/frontend/src/main.tsx` 先 `installDiagnostics()`、安装 contextmenu 过滤，创建 QueryClient，再异步 `bootstrap()`；`Bootstrap` 消费 `runtimeStatus()`，`ready` 后才渲染共享 `App`。`[VERIFIED]`
- **Platform 适配器：** `platform.ts:38-92` 组装 `request`/`download`、WS、拖放、原生保存、库选择、诊断、更新、插件、凭证、MinerU、通用设置（缩放/通知）等 capability，并懒加载较重的 `ProviderConnections`/`DesktopCredential`/`DesktopUpdates`/`BabeldocPlugin`/`MinerUCredential`。`[VERIFIED]`
- **运行时配置：** `runtime.ts` 从 `window.__WENYI_DESKTOP__` 取 `apiBase`/`token`；`transport.ts` 为请求追加 bearer；`activity.ts` 接入 React Query `focusManager`；未就绪时 `desktopConfig()` 抛错。`[VERIFIED]`
- **与 Web 的差异：** Desktop 无 Vite dev server 依赖（始终加载构建产物）；不读取 `localStorage` token；后端不在同源反代后而是独立 loopback 端口；拖放/保存/更新/诊断/凭证/插件等只在 Desktop 出现，Web 构建通过 bundle 检查保证不含原生代码。`[VERIFIED]`

## 15. 构建、安装与卸载

- **构建：** `scripts/dev/desktop.mjs` 解析版本（hatch-vcs/Git tag），dev 模式解析工作区 Python 并运行 `cargo run --locked`；build 模式运行 `desktop_sidecar.py`（PyInstaller onedir，含 Python 包与原生扩展）再调用 Tauri CLI，传入版本/签名配置与 `tauri.bundle.conf.json`。
- **Rust 构建依赖：** `build.rs` 需要 `git ls-files` 与 Git metadata；缺版本环境变量时调用 `uv run hatch-vcs`；写入 `WENYI_UPDATE_REPO`、版本和 `TAURI_CONFIG`；Windows 嵌入 longPathAware 与 Common-Controls v6 manifest（`build.rs:20-95, 139-155`）。
- **Windows 安装器：** NSIS 配置 per-user/machine 两种安装模式、WebView2 检查/嵌入 bootstrapper、升级/降级策略、路径安全检查与 `installer.nsh` hooks；`--uninstall-user-data` 在锁检查通过后按项目/全部清理本地数据。CI 在 Windows full tier 运行安装/升级/卸载 smoke（`scripts/dev/desktop_installer_smoke.py`）。
- **已知缺口：** CI PR 仅 Linux+Windows，且在仅改 `packages/core`/`packages/backend`/`apps/api` 时不会触发完整打包 tier；macOS 打包首次在 release/manual 验证；OS 代码签名/notarization 未做；`build.rs` 让无 Git 源码归档直接构建困难（TD-32/TD-33）。`[VERIFIED]`

## 16. 关键配置、输入输出与失败模式速查

### 16.1 配置与常量

| 组件 | 配置/常量 | 默认值或取值 | 影响 |
|---|---|---|---|
| 数据根 | `paths::workspace` / `default_workspace` | 平台默认目录或 `--data-dir`；禁止与安装目录重叠、禁止指向 home 根 | 决定 catalog、项目、备份、日志、sidecar 写入位置 |
| 安装布局 | `assert_layout` | 安装目录与数据根必须不相交 | 阻止卸载/更新清理触达程序文件 |
| 单实例 | `WAKE_TIMEOUT`/`SOCKET_TIMEOUT` | 3s / 250ms | 第二实例激活与 stale endpoint 判定 |
| Sidecar 就绪 | `wait_ready` 超时 | 60s | 超时视为启动失败并放弃 child |
| Sidecar 关闭 | `shutdown_with_timeout` / Python watchdog | 30s / 30s | 优雅退出宽限；超时强杀与 `os._exit(1)` |
| 原生拖放 | `TTL`/`MAX_GRANTS` | 15 分钟 / 2 个 | 控制临时文件句柄容量与过期 |
| 原生导出 | `CHUNK`/`MAX_SOURCE_IDENTITIES`/`MAX_SOURCE_ALIASES` | 64 KiB / 1024 / 4096 | 流式复制块与源文件保护上限 |
| 导出轮询 | 导出状态查询间隔 | 500ms | 长时间导出会持续 loopback HTTP 查询 |
| 诊断 | `MAX_RECORD`/队列/文件/总量/保留/打包 | 16 KiB / 4096（普通队列更小） / 10 MiB / 200 MiB / 7 天 / 20 MiB | 防日志打满磁盘与内存；超出即丢弃并计数 |
| 前端诊断限流 | 固定事件 | 60 次/分钟；相同事件 1s 去重 | 前端错误风暴不会淹没原生日志 |
| 通知 | `DEDUPE`/`DEDUPE_LIMIT`/`RATE_LIMIT` | 10 分钟 / 512 / 5 次每窗口 | 去重并限制通知/注意力轰炸 |
| 窗口 | `DEFAULT_WIDTH/HEIGHT`、`MIN_WIDTH/HEIGHT` | 来自 `window_state` 常量 | 初次窗口大小与最小可用工作区 |
| 界面缩放 | 预设 | 80/90/100/110/125% | 原生缩放持久化；Ctrl/Cmd+0 复位 |
| WebView | CSP、`web-only` capability、`minimumSystemVersion` | 无插件权限；macOS 基线声明 10.14 | 脚本仅 self + 内联样式；旧 macOS 与前端 Safari 15.4 目标存在版本不一致（TD-33） |
| 更新 | `WENYI_UPDATE_REPO`、`requireSignedVersion`、updater 公钥 | 构建时注入（`build.rs` 默认仓库可被环境覆盖） | 更新源校验与签名信任根 |
| 安装器 | Windows NSIS 模式/路径检查、WebView2 bootstrapper | 用户/机器两种作用域 | 安装路径安全与卸载清理 |

### 16.2 输入 → 输出 → 异常检查表

| 流程 | 输入（信任边界外） | 输出/副作用 | 失败响应 |
|---|---|---|---|
| `native_library_choose` | 无路径输入；仅窗口上下文 | 目录选择结果（绝对路径或 `None`） | `library_unavailable`/`library_engine_unavailable`/`library_path_invalid` |
| `native_drop_upload` | `handle` + `project` JSON | 上传到本地引擎后的项目详情 JSON | grant 过期/格式不支持/忙/响应非法/引擎不可用等稳定 code |
| `native_export_save` | `projectId`、`options`、可选 `exportId` | 保存到用户确认路径后的 `{path}` 或 `None` | 导出计划/目标/传输/关闭/引擎不可用等稳定 code；错误可带 export id 以便重试 |
| `desktop_update_*` | 无路径/URL 参数；窗口上下文 | 更新阶段快照、下载字节、安装触发并重启 | `update_busy`/`update_unavailable`/`update_check_failed`/`update_backup_failed`/`update_install_failed` |
| `desktop_diagnostics_*` | 固定枚举、`Range`、布尔开关 | 状态、ZIP 保存路径、日志目录打开、清空 | 忙/不可信窗口/不可用/中断/采集失败 |
| `desktop_notifications_*` | locale 字符串、布尔偏好、是否请求权限 | 权限状态/启用状态 | 不可信窗口/不可用/设置不可用 |
| `desktop_interface_zoom` | 可选 `percent`（`Option<u8>`） | 当前缩放百分比或 `None`（平台不支持） | 不可信窗口/非法百分比/保存或应用失败 |
| `desktop_open_provider_console` | provider 字符串 | 用系统浏览器打开固定 HTTPS 地址 | 白名单外或启动失败时报错 |

### 16.3 运维/测试观测点与限制

- 原生错误 ID/诊断日志与 updater/导出状态均可在设置页面看到；`X-Error-ID` 只进入桌面请求错误消息，不自动持久化请求内容。`[VERIFIED]`
- 当前没有对 `desktop_update_*` 安装全流程（下载→备份→调用签名安装器→重启→恢复旧引擎失败场景）的真实自动化；Rust 测试多以闭包/受控 Update 替身模拟安装器。`[VERIFIED]`
- 没有真实 OS keyring 后端、系统通知/D-Bus、真实 NSIS 升级或 macOS notarization 的运行时报告；对应测试需要对应平台/凭据环境。`[UNKNOWN]`
- 备份恢复有 Python 侧较完整测试（`test_desktop_upgrade_recovery.py` 等），但恢复与 `Storage` 的锁顺序、外部库拒绝、多版本兼容仍需真实升级演练验证。`[UNKNOWN]`

## 17. 事实 / 推断 / 未知

- **事实（`VERIFIED`）：** 进程拓扑、22 个 Tauri 命令、单实例文件锁与 stdin proof、sidecar 协议帧和超时、CSP/导航限制、原生导出/拖放安全校验、更新闸门与备份 manifest、诊断限额与白名单、通知去重/限频、凭证不落 SQLite、BabelDOC 安装/启动流程、构建/打包脚本和 CI 打包 tier 均见对应源码/配置。
- **推断（`INFERRED`）：** 强杀后的后代存活风险；XSS 下凭证 reveal 与 IPC 的可利用面；BabelDOC manifest 信任链被仓库/TLS 攻破时的代码执行影响；已存在目标在极端并发文件替换下的覆盖窗口。
- **未知（`UNKNOWN`）：** 未运行安装包、真实 Tauri WebView、真实系统通知/托盘、真实更新重启或 keyring 后端，因此 OS 级行为、性能、CSP 实际违规、备份恢复成功率和平台差异均未实测；未验证所有旧版本升级路径与真实签名发布资产。
