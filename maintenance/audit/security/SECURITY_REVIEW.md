# 安全评审（静态）

> 状态：Stage 3 知识库文档（静态源码调查，未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`

范围：Web API/Worker、共享后端、Desktop Python 后端、核心外联（LLM/MinerU/BabelDOC/更新/插件）、前端与桌面信任边界、部署默认值。方法：只读源码 + 复核 Stage 2 技术债 TD-01/05/06/27/28/29/32 + 复核同伴审计线索。**未运行渗透测试、未连接任何外部服务、未打印任何真实密钥**；以下“风险”均为静态判断，利用条件与影响标为 `INFERRED` 除非代码可直接证明。

状态定义：**已缓解（mitigated）**＝代码中有明确防护且未发现绕过；**部分（partial）**＝有防护但存在覆盖缺口或依赖部署；**风险（risk）**＝防护缺失/设计取舍明确暴露；**缺口（gap）**＝控制不存在或未实现。

## 1. 发现总表

| ID | 主题 | 状态 | 关联 TD | 关键证据 |
| --- | --- | --- | --- | --- |
| S-01 | Web 认证/队列签名默认 fail-open | 部分（默认部署为风险） | TD-01 | `apps/api/wenyi_api/config.py:37-41`；`application.py:53-70`；`workers/signing.py:26-35`；`deploy/docker-compose.yml:36-40,59-60` |
| S-02 | Desktop 临时 token / loopback 边界 / Host-Origin / CSP / IPC 信任 | 已缓解（残余：渲染进程即信任锚） | TD-27 关联 | `desktop.py:26-32,124-146`；`main.py:436-445`；`tauri.conf.json:17`；同伴前端审计 §2.5 |
| S-03 | 凭据存储、读取与 reveal 路由 | 部分（reveal 为设计暴露面） | TD-27 | `local_credentials.py:46-75,223-241,273-334,402-405`；`routers/credentials.py:70-79`；`routers/external_credentials.py:50-58` |
| S-04 | 上传/落盘/路径校验、归档解包与项目导入 | 已缓解（小缺口见 S-14/S-16） | — | `source_upload.py:17-32,70-116`；`plugin_packages.py:124-161`；`project_import.py:138-207`；`updates.py:211-227` |
| S-05 | SSRF 与外联 URL | 部分 | 新 SEC-N2 | `formats/pdf_bridge/settings.py:26-27`；`mineru_api.py`；`plugin_packages.py:19-20,33-35`；Rust 更新器 |
| S-06 | 命令执行与子进程 | 已缓解（插件可执行文件例外，见 S-07） | TD-05 | `execution/process.py:65-72`；`babeldoc_plugin.py:388,438-476`；`workflow_child.py:105-114` |
| S-07 | 插件供应链（未签名清单） | 风险 | TD-05 | `plugin_packages.py:19-20,49-64,78-113`；`babeldoc_plugin.py:325-368,438-476` |
| S-08 | Provider 错误/数据泄漏到日志、事件与记录 | 部分 | TD-28 | `runner.py:228-234,295-296`；`title_translation.py:343`；`review_workflow.py:421,447`；`llm/credentials.py` |
| S-09 | 前端 XSS / CSP / 依赖与桌面 IPC 滥用 | 部分 | TD-27, TD-29 | `apps/desktop/tauri.conf.json:17`；同伴前端审计 §2.5、§3.3 |
| S-10 | CORS | 部分（默认 `*`） | TD-01 | `application.py:72-82`；`apps/api/wenyi_api/main.py:49`；`desktop.py:26-32` |
| S-11 | 敏感数据落盘、备份与环境暴露 | 部分 | TD-27 | `local_credentials.py`；`docker-compose.yml`（共享 `env_file`）；`docs/guide/web.md` |
| S-12 | Desktop 控制面契约缺口（hidden schema、手写类型/字符串匹配） | 风险（完整性/可用性，非直接注入） | TD-29 | `updates.py:149-153`；`routers/babeldoc_plugin.py:7-12`；`packages/shared-schema/src/desktop.d.ts` |
| S-13 | CI/CD 与发布门禁缺口 | 风险 | TD-32, TD-06 | `.github/workflows/*`；`apps/desktop/build.rs:8`；`.agents/skills/land/SKILL.md` |
| S-14 | 库位置准入不解析符号链接/联接点 | 风险（本地，低-中） | 审计 S4 | `library_location.py:88-125`（`admit` 仅 `abspath`/拼写比较） |
| S-15 | Desktop `ORIGINS` 在打包版仍含 Vite 开发源 | 部分（低） | — | `desktop.py:26-32`；`main.py:417` |
| S-16 | Web 删除/导出路径边界与孤儿文件 | 部分 | TD-04 | `adapters.py:97-130`；`exporting.py:56-58` |

## 2. 认证与令牌模型（S-01、S-02、S-10）

### 2.1 Web（TD-01 复核）

- **代码事实**：`Settings.api_token = _env("WENYI_API_TOKEN","") or None`，`require_token` 默认 true（`config.py:37-41`）。仅当 `api_token and require_token` 时注册 `TokenMiddleware`，对除 `/health`、`/ws/` 外全部路径校验 `Authorization: Bearer`，`hmac.compare_digest` 比较字节，失败 `{"detail":"invalid api token"}` 401（`application.py:53-70`）。`/metrics` 受保护；`/health` 未鉴权且 DB 故障仍 200（`routers/health.py`）。未设置 `api_token` 时 **HTTP 无任何认证**。无用户/角色/项目级 ACL，持 token 即全权（`docs/development/web.md:118`）。
- **队列签名**：`sign_task` 密钥 `(secret or "").encode()`（`workers/signing.py:34`）；token 为空时 HMAC 键为空串，任何能向 Redis 写任务的人都可伪造有效签名。`queue.enqueue` 用 `settings.api_token` 作 secret；worker 用 `ctx["backend"].api_token` 校验（`workers/tasks.py:20-22`）。
- **部署默认**：Compose `api` 发布 `8000:8000`；`redis` 无密码；`.env.example` 留空 `WENYI_API_TOKEN` 且 `WENYI_CORS_ORIGINS=*`（`deploy/docker-compose.yml`、`.env.example:35-36`）。文档（`docs/guide/web.md` “Authentication, CORS, and TLS”）明确承认这些默认值不是公开服务策略，要求自设 token、显式 CORS、反代 TLS、网络隔离、开发端口叠加文件不得用于公网。
- **影响（`INFERRED`，条件为端口 8000 可被不可信网络访问且未设 token）**：任意人可创建项目、消耗模型额度、读取/删除书籍与设置、触发导出；若 Redis 亦暴露，可伪造/注入 Arq 任务（空键 HMAC 不提供真实性）。
- **状态**：`require_token` 解析 fail-closed（仅显式 `0/false/no/off` 关闭）且 `hmac` 比较正确（`VERIFIED`）；但“未配置 token 即不鉴权”使**默认部署为风险**。本次未发现绕过 `TokenMiddleware` 的 HTTP 路径（`/health` 与 `/ws/` 为有意豁免；CORS 预检因中间件顺序在 token 前处理，`INFERRED`，仅返回 CORS 头不回数据）。
- **WebSocket**：先 accept，10 秒内等首帧 JSON `{"token":...}`；仅当配置 token 且 `require_token` 时校验；再校验项目存在（`repository.get_project`），失败 close 1008（`routers/ws.py:15-33`）。未配置 token 时任何能连到 WS 端口的人均可订阅任意存在项目；配置后 token 经 WS 帧（非 URL/头）传输，降低反代访问日志泄露概率。项目不存在与 token 错误均 1008，不区分原因。
- **验证/复现需求**：在隔离 compose 中不设 token 启动，验证匿名 `POST /projects`、`POST /projects/{pid}/translation` 与伪造 `run_export` 任务；检查设置 `WENYI_REQUIRE_TOKEN=fals`（拼写错误）仍强制鉴权（已有单元测试覆盖解析，未运行）。**未验证**生产部署实际配置。

### 2.2 Desktop（loopback、Host/Origin、CSP、token）

- **代码事实**：Rust 父进程每次启动生成 256-bit 随机 hex token，经环境变量 `WENYI_API_TOKEN` 传给 sidecar（`apps/desktop/src/process.rs:207-258`），就绪后把 `{apiBase, token}` 注入 WebView 的 `window.__WENYI_DESKTOP__`（`main.rs:49-84,152-165`）；`desktop.main` 在 token 缺失时直接 `parser.error`（`desktop.py:294-295`）。共享 `TokenMiddleware` 对 HTTP 生效；`desktop_only` 依赖（`routers/credentials.py:17-27`）要求 token 非空且常量时间相等，若带 `Origin` 必须属于 `ORIGINS`。WS 仍为首帧 token。
- **边界**：`LocalBoundary`（`desktop.py:124-147`）要求请求恰有一个 `Host` 且为 `127.0.0.1:<port>` 或 `localhost:<port>`；若有 `Origin` 必须恰有一个且在 `ORIGINS`（`tauri://localhost`、`http(s)://tauri.localhost`、`http://localhost:5173`、`http://127.0.0.1:5173`）；WebSocket 强制带允许的 `Origin`；不满足 HTTP 返回 403、WS close 1008。`LocalBoundary` 在 uvicorn 服务器最外层（`desktop.py:197-204`）。
- **更新/写闸门**：`UpdateAdmissionMiddleware`（`updates.py:120-146`）对非控制写请求先校验 token（先于闸门，保持 401 优先级）再检查 `guard.closed`；6 条控制路径依赖 `desktop_only`。`DiagnosticsMiddleware` 用 `ORIGINS` 限制可上报源。
- **CSP 与 WebView**：`tauri.conf.json:17`：`default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self' ipc: http://ipc.localhost http://127.0.0.1:* ws://127.0.0.1:*; frame-src 'none'; object-src 'none'; base-uri 'self'; form-action 'none'`；主窗口无 Tauri capability 权限（`:18-24`）；导航仅允许 `tauri://localhost` 与 `http(s)://tauri.localhost`（无 userinfo/port），新窗口全部拒绝（`main.rs:36-45,437-438`）；外链仅经固定 provider allowlist 由系统打开。22 个 IPC 命令均检查 `window.label()=="main"` 与受信 URL（同伴审计 §2.4）。
- **残余风险（`INFERRED`）**：渲染进程是信任锚——任何 XSS 或恶意前端依赖可读取 `window.__WENYI_DESKTOP__.token`，调用 loopback API（含凭据 reveal）与 IPC 命令；原生保存/选择仍依赖系统对话框与用户确认，更新只装签名制品。`ORIGINS` 在生产也接受本地 5173 源（见 S-15）；无 Job Object/进程组树杀，依赖管道 EOF 与看门狗（可靠性见 `STABILITY_REVIEW.md`）。未发现可绕过 `LocalBoundary` Host 校验的路径（单 Host 头严格要求）。
- **状态**：边界控制整体 **已缓解**；渲染进程信任与开发源残留为 **部分**。

### 2.3 CORS（S-10）

- Web 默认 `["*"]`（`WENYI_CORS_ORIGINS` 未设或字面量 `*`），此时 `allow_credentials=False`；显式源列表时 `allow_credentials=True`、`allow_methods/headers=["*"]`、`expose_headers=["Content-Disposition"]`（`application.py:72-82`、`main.py:49`）。Desktop 显式列出 `ORIGINS` 并允许凭据。
- **评估**：CORS 不是认证；`*` 使任意网页可发起不带凭据的跨域读取（API 以 Bearer 头鉴权，非 cookie，故 CSRF 面小；但若 token 为空则任意源可读写）。WebSocket 不做 Origin 白名单（`docs/development/web.md:118` 明示 CORS 不适用于 WS），WS 安全依赖首帧 token。状态 **部分**，取决于部署是否收敛 `WENYI_CORS_ORIGINS`。

## 3. 凭据：存储、读取与 reveal（S-03，TD-27 复核）

- **存储**：`CredentialStore` 仅在目录库表 `desktop_credentials`/`desktop_external_credentials` 保存 `mode/reference/storage/revision`，密钥由 OS vault（仅允许 `keyring.backends.Windows/macOS/SecretService/kwallet`，`local_credentials.py:46-75`）或进程内 `_session` 持有；无 vault 时 `auto` 回退 session 并明确返回 `storage="session"`，`system` 拒绝（`:273-308`）。`prepare` 把慢 vault 写放在事务外，`commit_change` 在调用方事务内 CAS 旧引用，`abort`/`finish` 删除新/旧密钥（`:310-323,346-357`）。`build_local_client` 在构造客户端时冻结凭据快照（`:441-445`）；workflow 子进程的会话快照仅经私有 stdin 管道传递（`workflow_child.py:115-123` + `process.py:109`），不进命令行参数、SQLite、YAML、日志或诊断（设计如此，`VERIFIED` 代码路径）。`MinerU` 凭据单独校验字符集（`:157-163`）。
- **读取**：`resolve` 按 `mode` 返回环境变量或 manual 密钥；`manual_secret` 仅返回 manual 存储的值，环境值永不揭示（`:398-405`）；`_mineru_snapshot`/`manual_mineru_secret` 用 revision 稳定快照最多重试 3 次。
- **HTTP 面**：`GET /desktop/credentials` 返回 `mode/storage/available/environment/system_storage_available/requires_key`（不含密文）；`PUT /desktop/credentials/{connection}` 接收 `SecretStr`、手动解析请求体避免 FastAPI 校验错误回显密钥（`routers/credentials.py:92-98`），在 `run_in_threadpool` 中执行，失败映射 409/422/503 且不回显异常文本；`GET /desktop/credentials/{connection}/secret` 设置 `Cache-Control: no-store` 并返回 manual 密钥（`:70-79`）；`GET /desktop/external-credentials/mineru/secret` 同理（`external_credentials.py:50-58`）。这些路由均受 `desktop_only`（token + Origin）保护，但**任何持 loopback token 者（含渲染进程内任意脚本）均可读取全部手动保存的 provider/MinerU 密钥**。
- **Web**：无手动凭据面；`/settings/models/ping/draft` 与 `/models/list` 在 Web（`connection_credential is None`）拒绝请求体携带 `api_key`，要求使用服务端环境变量，且手动解析 JSON 避免默认校验回显（`routers/settings.py:108-155` 附近）；错误信息转为固定文案或 `ApiError`。
- **影响（`INFERRED`）**：loopback token 泄露（XSS、恶意依赖、同机进程读取渲染内存/环境）→ 所有已存 API Key 泄露，可被用于盗刷模型额度；`localStorage("wenyi_token")` 仅 Web 使用，Desktop token 不落盘。状态 **部分**（存储与日志控制良好；reveal 是明确的威胁模型取舍，TD-27 仍开放）。
- **验证需求**：确认打包 WebView 中 CSP 是否阻断所有内联脚本注入路径；测试 `manual_secret` 在 `mode=environment` 时返回 `None`；测试 vault 不可用时会话密钥在进程退出/关停后清除；检查 OS keyring 在目标平台（尤其无 SecretService 的 Linux 桌面）实际选型。本次均未运行。

## 4. 文件上传、路径校验、归档解包与导入（S-04、S-14、S-16）

### 4.1 上传与落盘

- **白名单与大小**：`source_upload._FORMATS` 仅 10 个扩展；`save_source` 先看声明大小再流式计数，超过 `512 MiB` 抛 413 `source_too_large`；`open("xb")` 排他创建、UUID 文件名（不使用用户文件名作路径，仅 `Path(filename).name` 作标题）、边写边算 SHA-256、空文件 422、异常删除半成品（`source_upload.py:70-116`）。上传目录由 `paths.project_dir(pid)` 或 Desktop 已准入目录决定，**不接受客户端提供的落盘路径**。`pid` 在 Web `project_dir` 用 `[A-Za-z0-9_-]+` 正则校验（`adapters.py:89-92`），Desktop 用 `paths.project_id`。
- **替换源**：仅未初始化项目；在 `project_write` 内先写新文件、在 `state_lock` 删预览/解析缓存、再发布目录库引用；旧 `source-*` 不删除（孤儿/磁盘占用，非安全漏洞）。
- **格式解析即不可信输入边界**：EPUB/DOCX/HTML/FB2/TXT/PDF 解析均按不可信文件处理；原始 ZIP 解包发生在原生 Rust 读取器内（只读解析、不回写原归档），输出写到受控目录。评审中未发现把用户文件名拼入输出路径的代码；DOCX 部件 128 MiB 上限、表格网格 ≤1,000,000 单元、EPUB 2M 节点限制等属于解析层 DoS 缓解（同伴格式审计）。`native_export`：Rust 先经引擎 `/plan` 得到权威文件名/扩展名，校验受保护根、拒绝符号链接目标/祖先、保留 `cap-std`/`same_file` 身份，写同目录随机 `.wenyi-<hex>.tmp`、校验长度、fsync、重校验后无覆盖发布；既有目标可在原生对话框选定后替换，但校验后被其他进程替换目标的 TOCTOU 窗口在代码注释中承认（同伴审计 §2.6）。`_Saves` 在导出写入期间阻止更新安装。
- **Desktop 拖放**：`native_drop` 只接收常规文件（拒绝符号链接/重解析点、大小>0、扩展名白名单 10 项），签发最多 2 个、15 分钟过期的句柄；渲染进程只拿到不透明句柄；上传由 Rust 带 token 流式转发给引擎并前后复核身份/盖章（同伴审计 §2.6）。这避免了渲染进程直接指定本地文件路径。

### 4.2 归档解包（插件）

`plugin_packages.unpack`（`plugin_packages.py:124-161`）逐项拒绝：空名、`orig_filename != filename`（NUL/反斜线归一化异常）、绝对路径、`str(PurePosixPath(name)) != name`、任一分量为空/`.`/`..`/含 `:`/含 `\`/以 `.` 或空格结尾、条目类型非 `0/REG/DIR`（链接与特殊文件）、大小写折叠后重复；总量 >100,000 项或声明解压 >6 GiB 拒绝；仅用 `open("xb")` 写普通文件并按可执行位设 0644/0755。archive 本体限制 ≤2 GiB，下载前后按清单 SHA-256 校验（`download:78-113`）。**未发现 zip-slip/符号链接逃逸路径（`VERIFIED` 代码逻辑；Windows/POSIX 变体未实测）**。残余：清单本身未签名（S-07），校验以清单为根。

### 4.3 项目导入与升级恢复

- `project_import`（`project_import.py:138-207`）：拒绝链接目录、`rglob("*")` 任一链接项、带 `.deleting` 标记、marker `schema_version` 非当前（2）、缺失/非法项目 id；`scan_project` 只读打开 `state.sqlite3`（校验文件类型），交叉核对 manifest/preview/initializing 的 `source_sha256` 与唯一匹配的 `source-*` 实际哈希；`_adopt_directory` 先全树哈希 → `copytree(symlinks=True)` 到 `<dest>.importing` → 复算哈希（再次拒绝链接）→ `rename` 为正式目录；随后建目录库行、重写 marker、回读成功后才 `rmtree` 用户选中原目录。中间失败清理 staging；已存在 `.importing` 拒绝（需人工检查）。导入目标经 `LocalBackend.create_project` 再走库位置/目录规则。
- `updates._owned`（`updates.py:211-227`）拒绝链接/特殊文件/硬链接（`st_nlink!=1`）/非当前用户（POSIX），恢复与备份路径按 MANIFEST 校验文件集合、SHA-256、项目命名 `projects/(0|[1-9][0-9]*)`；`backup_plan` 只返回 `catalog.sqlite3` 与各项目目录，不返回整个数据根（避免把备份目标自身打进去）。
- **S-14 新发现（风险，本地低-中）**：`library_location.admit`（`library_location.py:88-125`）只用 `Path(os.path.abspath(...))` 与拼写分量比较，注释明确“never resolved on disk”；不检查已存在路径分量是否为符号链接/Windows 联接点。用户/本地攻击者若在某允许目录内预置指向 workspace、runtime、安装目录或系统目录的符号链接，`admit` 的“与自有根不重叠”检查可按拼写通过；随后新建项目写入真实目标。前提是本地已能创建链接并诱导用户选择该目录或经 `location` 参数指定；Desktop 端 `--native-startup` 与目录库创建仍会写 marker 等，但缺少链接拒绝。Web 无库位置概念。**建议**：对已存在分量 `resolve()`/`is_link` 检查并拒绝，保留不存在目标的分量拼写判断；补 Windows junction 测试。
- **S-16（部分）**：Web `remove_project` 仅检查项目目录本身 `is_symlink()` 与 `resolve().parent == DATA_DIR`，随后 `rmtree`；`DATA_DIR` 根若本身是链接由解析处理（`root = Path(data_dir).resolve()`，`directory` 未 resolve 而是 `is_symlink()` 检查后 `directory.resolve().parent`，等价于允许目标落在真实根内）；导出发布校验 `export_path` 包含关系，Desktop HTML 资产目录也做包含检查。未发现任意路径删除，崩溃一致性另见可靠性文档（TD-04）。

## 5. SSRF 与外联 URL（S-05）

| 外联 | 校验/限制 | 状态 |
| --- | --- | --- |
| BabelDOC bridge（`pipeline.babeldoc_bridge_url`，默认 `http://127.0.0.1:8765`） | `PdfBridge` 仅要求 URL 以 `http://` 或 `https://` 开头（`formats/pdf_bridge/settings.py:26-27`）；`BabeldocPlugin.connection(url)` 对非默认 URL 直接返回自定义 `BridgeConnection`（`babeldoc_plugin.py:170-179`）；`settings` 另校验超时与页段语法。无主机白名单、无 loopback 限制、无重定向策略说明 | **部分/风险（SEC-N2）** |
| MinerU（`https://mineru.net/api/v4`，`mineru_api.py:20-29`） | API base 硬编码 HTTPS；上传用服务端返回的预签名 URL（PUT 不带 Authorization）；下载 `full_zip_url` 并跟随重定向（`_download_zip`）；`_private_request` ContextVar + 日志过滤器在私有请求期间抑制 httpx/httpcore URL/头日志；异常不含 HTTP 响应对象链；token 仅未命中缓存时解析，错误消息泛化（`from None`） | **已缓解**（信任 mineru.net 返回的 URL；可加出站主机/协议约束为加固建议） |
| LLM provider `base_url` | 管理员/持有 token 者通过设置编辑；Web 草稿 ping/list 要求服务端环境变量 key；无出站地址白名单 | 管理员能力，**部分** |
| 插件清单与资产 | `REPOSITORY` 固定 `https://github.com/BigDawnGhost/wenyi-babeldoc-bridge`；清单 URL 为 latest release `desktop-plugin.json`；httpx 事件钩子 `require_https` 对每个请求（含重定向）强制 HTTPS；清单 ≤256 KiB；资产 URL 由固定仓库/版本/名称拼出，名称正则 `[A-Za-z0-9._-]+\.zip` | **已缓解**（但信任根为上游 GitHub 仓库/TLS + 未签名清单，见 S-07） |
| 桌面更新器 | 自动更新：Tauri updater，`https://github.com/<repo>/releases/latest/download/latest.json`，要求制品 URL 以同一仓库为前缀，仅稳定版比较；手动检查：GitHub API、禁重定向、30s 超时、响应 ≤1 MiB；下载的已验签字节只驻留内存 | **已缓解**（前提为 `WENYI_UPDATE_REPO` 与内嵌公钥正确；默认仓库仍为上游，TD-06） |
| Desktop 本地 bridge 健康检查 | `httpx.AsyncClient(trust_env=False, timeout=10)` + 随机 bearer token（`babeldoc_plugin.py:468-473`） | **已缓解**（绕过系统代理） |
| 原生打开外部地址 | 仅接受 provider 名称并查固定 allowlist，不接收 URL；导航锁定 tauri 源 | **已缓解** |

**SEC-N2 说明**：`babeldoc_bridge_url` 属于项目/全局 `pipeline` 配置，可被任意持有 API token 的用户（Web 单 token 模型下即管理员）设为任意 http(s) 主机；核心 PDF bridge 客户端会把原文/译文与（默认桥接的）bearer 头发往该地址。若未来引入多用户/受限 token 或允许不可信项目配置导入，这构成 SSRF 与书籍内容外泄通道；当前威胁模型下主要是“管理员可配置外联”的固有能力，故标为部分/风险并需在加固时限制 scheme+host（默认仅 loopback，自定义需显式开启）。

## 6. SQL 注入与事务边界

- **参数化检查（`VERIFIED` 静态扫描）**：`dal.py`、`storage_pg.py`、`export_retention.py`、`local_backend.py`、`local_credentials.py` 的 SQL 值均用 `%s`/`?` 绑定；字符串拼接仅用于：f-string 拼常量列名（`dal._JOB_COLUMNS`、`storage_pg._TERM_COLS`）、`psycopg.sql.Identifier` 白名单（`storage_pg.py:190,590,599`）、`WHERE` 片段由内部条件拼装（`storage_pg.py:831,843`，占位符仍绑定值）、`local_backend._get/_put/_list` 的表名参数只由类内字面量调用、排序列常量。未发现把 HTTP 参数/文件名/查询串直接插入 SQL 的路径。`Storage` 协议层同样以绑定参数实现（SQLite `?`）。**结论**：未发现 SQL 注入（`VERIFIED` 限于上述文件；未做全仓库 taint 分析，标 `UNKNOWN` 于未读模块）。
- **事务边界**：PG 状态写用 `state_lock`（advisory xact + savepoint），长锁用独立连接 session advisory 且执行前 `commit()`；导出发布在单事务内更新 job/export/tombstone；设置保存与项目配置同步在同一事务；Desktop 目录库每调用短连接 `BEGIN IMMEDIATE`，慢 vault I/O 在事务外。注意点而非注入：`PostgresStorage` 部分直接方法（`_save_field`/`write_artifact`/`delete_artifact`）未自行取 `state_lock`，依赖调用方持锁；File `state_lock` 无回滚；Web 项目删除跨文件系统+DB 非原子（TD-04）。
- **认证/授权边界**：`require_project` 仅校验存在，不校验归属（无归属概念）；项目间隔离依赖单一 token。

## 7. 命令执行与子进程

- **Web/Desktop 引擎**：workflow 隔离通过 `asyncio.create_subprocess_exec`，参数为固定解释器 + 模块名（Web `sys.executable -m wenyi_api.workers.workflow_child`；Desktop `sys.executable -m wenyi_desktop --workflow-child` 或直接冻结的 sidecar 可执行文件），不使用 shell；工作目录、环境由代码构造（Desktop 仅覆盖 `__PYVENV_LAUNCHER__`），stdin 传入请求 JSON，stdout 私有协议，stderr 在 Desktop 被丢弃（`process.py:65-72`、`workflow_child.py:105-114`、`desktop.py:248-254`）。`run_child` 输出帧限制 <1 MiB（`process.py:27,232-237`）。Web 子进程命令来自系统 Python 可执行路径，不接收用户命令。
- **BabelDOC bridge**：`_spawn` 执行从 GitHub 发布包解压出的二进制，参数固定，随机 bearer token 经环境变量 `WENYI_BABELDOC_TOKEN` 传入（`babeldoc_plugin.py:388,438-476`）；默认 bridge 仅在插件启用且已连接时可用，自定义 URL 不启动本地进程。该可执行文件运行于用户权限，信任根见 S-07。
- **原生打开**：Rust `system_open.rs` 仅接受 provider 名称并映射固定地址，经 `explorer/open/xdg-open` 打开；不接受任意 URL。未在受审 Python/TS 中发现 `shell=True`、`os.system` 或动态命令拼接（除上述固定 spawn）；`rg` 结果仅三处 `create_subprocess_exec`（`process.py:65`、`babeldoc_plugin.py:388`、Rust 侧）。

## 8. 插件供应链（S-07，TD-05 复核）

- **事实**：插件清单与资产来源为 `https://github.com/BigDawnGhost/wenyi-babeldoc-bridge`（`plugin_packages.py:19-20`，仍指向上游/外部仓库）；清单 `desktop-plugin.json` 仅经 HTTPS 获取，包含 runtime/models 的 `sha256`、`size` 与版本（`:49-64`），资产下载后校验哈希/大小再解压；清单**无签名、无固定公钥、无发布者 pin**。`babeldoc_plugin._install` 校验后解压，`_start` 执行并等待就绪（`babeldoc_plugin.py:325-368,438-476`）。旧安装与下载缓存不自动清理。
- **影响（`INFERRED`）**：控制该仓库发布权限、GitHub 账号/Release 或可信 TLS 链的攻击者可发布新清单+归档，在用户启用/更新插件时以用户权限执行任意代码；不受本地 token、CSP、更新签名或 OS 代码签名保护。插件默认需用户启用，属“用户主动安装”模型；文档/代码未展示吊销或版本回滚策略。
- **缓解现状**：HTTPS 强制（含重定向）、清单/归档大小与哈希、严格解包、独立进程、随机 token、默认不随安装包分发。**状态：风险（接受或待治理）**。
- **验证需求**：补清单签名/固定公钥校验的单元与负向测试；伪造镜像 HTTPS 场景下的拒绝；禁用插件后旧安装的完整性与启动最小权限；轮换/撤销流程。

## 9. Provider 错误与数据泄漏（S-08，TD-28 复核）

- **已实现的脱敏/抑制**：`CredentialRedactor`（`wenyi_core/llm/credentials.py`）将整个调用快照中的密钥字符串替换为 `[redacted]`，`RoutedLLMClient` 与 `retrying.py` 在发出事件参数前应用（`router.py:50,210`、`retrying.py:342`）；MinerU 私有请求期间日志过滤器抑制 URL/头，失败消息不回显上游响应体；`source_upload`/插件/更新恢复错误消息多为固定文案；`health` 不回显驱动异常；Settings 草稿校验避免回显密钥；`events` 路由在读取时仅剔除 `traceback` 字段（`routers/events.py:25-32`）。
- **仍存在的泄漏面（TD-28）**：
  1. `runner.execute` 在通用 `BaseException` 分支把 `error=str(error)` 写入 `pipeline_error` 事件（`runner.py:228-234`），并随 `/projects/{pid}/events`（只过滤 `traceback`）与 WebSocket `error` 事件（`publish_outcome` → `publish_error(message=str(failed))`，`runner.py:295-296`）暴露给任何持 token 的客户端；`code` 固定但 `message` 为原始异常文本。Provider 的 HTTP 错误正文、请求 ID、部分提示/响应片段可能出现在其中。
  2. `pipeline/translate/title_translation.py:343` 以 `error=repr(error)` 记录；`review_workflow.py:421,447` 把 `str(error)` 写入中断/失败结果；`review_rounds.py:380,390`、`autofix_verification.py:260` 把 fixer/verifier 异常消息写入记录；这些记录可由 review 运行详情/状态接口读取（接口投影见 `routers/review.py`，未逐字段审计）。
  3. `RequestLimits` 的事件 `emit`、`router` 事件参数已脱敏密钥字面量，但 `CredentialRedactor` 只替换“凭据原值”，不识别提示词/书稿内容；若上游错误回显请求正文，仍会落事件/日志。
  4. 文本日志（`log.exception("Pipeline task failed...")`）包含原始异常与堆栈，进入服务日志/Desktop 诊断？Desktop 诊断通过 `failure_attributes` 白名单投影异常属性（不写原始消息，`diagnostics.py:287+`），但服务 stderr 日志仍含原始文本，受日志访问控制保护。
- **状态：部分**。建议：事件/API 只暴露稳定 `code` + 通用消息，原始文本仅进受控日志；对 provider 错误做长度截断与模式脱敏；补“错误文本不落事件/响应”的回归测试（构造含伪密钥/provider body 的异常，断言 `GET /events`、WS 帧、review 结果均不含）。

## 10. 前端 XSS/CSP/依赖与桌面契约（S-09、S-12）

- **Web**：无 CSP 响应头配置（由部署反代决定）；token 存 `localStorage("wenyi_token")`（`apps/web/src/platform.ts:9-10,88-104`），任意同源 XSS/第三方脚本可读取并调用全部 API；共享 UI 为 React 19 默认转义，未发现 `dangerouslySetInnerHTML` 的系统性使用（同伴前端审计未报）；Markdown/预览渲染范围未逐组件复核（`UNKNOWN`）。错误显示用 `lib/error-codes.ts` 映射并保留服务端 detail 为文本（React 文本节点）。
- **Desktop**：CSP 见 2.2；`style-src 'unsafe-inline'` 为 Radix/内联样式所需；`connect-src` 允许任意 `127.0.0.1:*`/`ws://127.0.0.1:*` 端口（本机其他服务可被页面连接，但页面脚本仅 `'self'`）；Tauri 主窗口无 capability 权限，原生能力收敛在 22 个自研命令并逐命令校验窗口 label/URL。渲染进程依赖供应链（npm）一旦被投毒即等价于 token 泄露与 IPC 滥用（见 2.2 残余风险）。
- **契约缺口（TD-29，S-12）**：`updates.py` 与 `routers/babeldoc_plugin.py` 的 `include_in_schema=False` 使 `/desktop/updates/*` 与 `/desktop/plugins/babeldoc*` 不在 `desktop.d.ts`（仅 11 个 Desktop path 生成）；`DesktopUpdates.tsx`/`BabeldocPlugin.tsx` 手写状态类型并匹配英文拒绝句；备份错误未映射为稳定 code；更新内部协议 `prepare/backup-plan` JSON 仅靠手写常量在 Rust 与 Python 间对齐（无生成类型/运行时校验）。安全影响：拒绝原因/错误码错配可能导致 UI 误判（例如把“仍有关闭中的任务”当作未知失败），以及未来 schema 漂移未被 CI 捕获；不直接产生注入。**状态：风险**。建议把控制路由纳入契约（或独立内部 schema）并以 code 而非英文句子匹配。
- **前端依赖与工具缺口（TD-32 关联）**：无 JS/TS lint/format 门禁、无 `pnpm audit`/依赖锁定审计步骤记录；Playwright 缓存版本与 lock 版本曾不一致（同伴审计）；E2E 使用 mock API/WS，不覆盖真实认证/存储/队列。属工程风险而非漏洞。

## 11. 更新完整性、发布与 CI（S-13，TD-06/TD-32 复核）

- **更新签名**：`tauri.conf.json` 设 `requireSignedVersion: true`，构建期注入 `WENYI_UPDATER_PUBLIC_KEY`（`main.rs:359-362`、`build.rs:47-53`）；`desktop_update_install` 先快照后安装，失败重起旧引擎并映射错误码。Rust `Snapshot` 校验与 Python 恢复校验为双实现、无跨语言 fixture 测试（TD-07，可靠性文档详述）；签名私钥/口令在仓库外，未在仓库或本文出现。
- **OS 代码签名**：当前**不做** Windows/macOS 签名/公证（`docs/development/releasing.md`），用户面临 SmartScreen/Gatekeeper 警告；更新包完整性只由 Tauri 签名保护。
- **上游耦合（TD-06）**：`apps/desktop/build.rs:8` 默认更新源 `BigDawnGhost/wenyi`（未设 `WENYI_UPDATE_REPO` 的个人构建会检查上游更新）；`.agents/skills/land/SKILL.md` 硬编码向上游创建/合并 PR；各 `pyproject.toml` 的 Repository/Documentation URL、README/docs、`.github/workflows/{docs,publish-pypi}.yml` 的上游仓库 guard（发布到 PyPI/Pages 仅当 `BigDawnGhost/wenyi`）仍指向上游；BabelDOC 插件默认源亦在上游账号下。独立维护前必须治理，否则存在“更新/发布指向非自有仓库”的供应链与治理风险（`VERIFIED` 配置事实；实际 fork 是否启用 Actions/Secrets 为 `UNKNOWN`）。
- **CI 门禁缺口（TD-32）**：无 Rustfmt/Clippy、无 JS lint/format、无真实打包 WebView 自动冒烟、Core-only 门禁不覆盖 Desktop 打包、E2E `retries:1`/pytest `--reruns 1` 可能掩盖 flake、macOS 安装器仅 release 构建；`pytest` 集成用例默认跳过（缺 `WENYI_TEST_*`），本地/审计运行不能当作安全回归证据。`WENYI_TEST_DATABASE_URL`/`WENYI_TEST_REDIS_URL` 仅限隔离测试服务。
- **依赖投毒面**：Python 依赖由 `uv.lock` 锁定、Node 由 `pnpm-lock.yaml` 锁定；Docker 构建允许 `UV_DEFAULT_INDEX`/`NPM_REGISTRY`/`DEBIAN_MIRROR` 覆盖为镜像源（由构建者控制）。`cargo` 依赖为宽 SemVer 由根 `Cargo.lock` 固定（同伴审计）。未执行 `pip-audit`/`pnpm audit`/`cargo audit`（`UNKNOWN`）。

## 12. 敏感数据持久化与隐私（S-11）

- **凭据**：Desktop 密钥不入 SQLite/YAML/JSON/localStorage/诊断（设计并经代码路径复核）；会话密钥在 `shutdown` 清除、子进程仅经私有管道获得。Web 仅环境变量。风险点：`.env` 文件由 operator 持有（Compose `env_file` 注入全部后端容器，包括不需要模型 key 的 export worker）；Desktop token 在进程环境（sidecar）与渲染 JS 内存；原生父进程 `stderr=null` 避免任意输出入终端日志。
- **数据根**：Desktop `--data-dir` 拥目录库、项目、设置、日志、锁、运行时与备份；外部库目录由用户选择并记录在目录库。备份/诊断导出可能包含书稿内容与设置，经原生保存对话框由用户选择目标；诊断日志内容受字段白名单约束、HMAC 盐随机生成不落盘（`diagnostics.py`），无书稿/密钥/路径/URL。
- **日志**：Web JSON 日志进入 stdout/stderr 由部署收集；含请求路径、run/project id 与异常文本（见 S-08）；`docs/guide/web.md` 未声称日志已全量脱敏。备份要求同时备份 PG 与 `data` 卷并保护目录权限（`umask 077`），属于运维责任。
- **隐私建议验证**：抓取一次含失败 provider 调用的完整事件/WS/日志样本，确认无密钥字面量（应被 redactor 替换）但也确认是否含提示词/响应文本；检查 Desktop 诊断导出包中是否出现书稿片段（按代码白名单应为否，未实测）。

## 12.1 威胁模型与加固优先级建议（不执行，仅供排期）

- **信任边界**：(1) 网络边界（公网→反代→API 8000）：唯一控制是可选静态 Bearer token、CORS 与部署网络；无多用户/项目 ACL。(2) 浏览器源（Web）：`localStorage` token、无 CSP 头（依赖部署）；XSS=全权。(3) WebView 源（Desktop）：打包 CSP、受信导航、无 Tauri capability、自研 IPC 命令逐条校验；渲染脚本仍可读 loopback token。(4) 本机文件/进程：Desktop 数据根、外部项目库、OS vault、Python sidecar、workflow 子进程、下载的 BabelDOC bridge 与原生更新器。(5) 外部服务：LLM provider、MinerU、自选/默认 BabelDOC bridge、GitHub Releases（插件与更新）、PyPI/npm/crates 依赖源。(6) 不可信内容：用户上传的 EPUB/DOCX/PDF/HTML/FB2/TXT（不含 MOBI）、模型输出 JSON、远端清单/更新元数据。
- **P0（对外部署前必须）**：设置强随机 `WENYI_API_TOKEN`、Redis 密码/网络隔离、不直接暴露 8000、显式 `WENYI_CORS_ORIGINS`、反代 TLS；或按 TD-01 修复建议让非开发启动在缺少 token/签名密钥时 fail-closed。
- **P1（独立维护/发布前）**：治理 TD-06（更新仓库、land skill、包 URL、workflow 仓库 guard、插件默认源）并确保发布密钥/公钥归自有仓库；为插件清单增加签名或固定公钥/版本 pin 与撤销策略（TD-05）；限制 `babeldoc_bridge_url` 主机（默认仅 loopback，自定义需显式开关）；把 `pipeline_error`/WS/标题/Review/Autofix 错误文本收敛为稳定 code + 通用消息（TD-28）；发布 os 代码签名/公证计划。
- **P2（加固与治理）**：Desktop 打包版移除开发 `ORIGINS`（或仅 debug 启用）；`library_location` 链接/junction 拒绝（S-14）；Desktop 控制路由纳入 schema/生成类型并以 code 匹配（TD-29）；CI 增加 JS/Rust lint、真实打包 WebView 冒烟与依赖审计（TD-32）；Compose 按服务最小化环境变量，不把全部模型 key 注入 export worker；Web 响应加 CSP/安全头（由反代或应用负责）；Web 静态 token 逐步迁移到短时/会话型凭据（需产品支持）。
- **需要动态验证的清单（本次均未执行）**：匿名部署下的写操作与任务伪造；带 token 的越权路径审计；WS 首帧超时/错误 token/不存在项目的关闭行为；Desktop Host/Origin 伪造（DNS rebinding 模拟）；恶意 EPUB/DOCX/PDF/HTML 样本（zip 炸弹、路径穿越、超大 XML、外链资源）在 native 解析/导出/插件解包下的行为；恶意插件归档与清单替换；LLM/MinerU 错误响应含密钥片段时的日志/事件/UI 检查；符号链接/junction 库位置绕过；反代配置下 `/api`、`/ws`、`/metrics` 的可达性。

## 12.2 已确认的强控制（应保留）

- 共享 HTTP 层：`hmac.compare_digest` 字节比较（含非 ASCII token 的 500 规避）、常量时间 WS 校验、`PoolTimeout` 503 而非 500、请求 ID/错误 ID 关联、不向未鉴权 `/health` 回显驱动异常。
- Desktop：每次启动 256-bit 随机 token、仅经环境变量传入子进程并通过 JS 注入渲染层且不落盘；`LocalBoundary` 严格单 Host + Origin 白名单 + WS 强制 Origin；打包 CSP 无内联脚本、无 Tauri capability、导航/新窗口受限、IPC 命令逐条校验窗口 label 与 URL；外链只收 provider 名不接收 URL；`trust_env=False` 的健康检查；`stderr=null` 避免终端日志污染。
- 凭据：目录库只存 `mode/reference/storage/revision`；vault 后端白名单；慢 vault I/O 在目录库事务外；提交失败 `abort` 清理、提交成功 `finish` 删旧；revision 稳定快照重试；`manual_secret` 永不返回环境值；`Cache-Control: no-store`；草稿模型测试拒绝请求体携带密钥并要求服务端环境变量，避免校验错误回显；`CredentialRedactor` 对整份调用快照做字面量脱敏。
- 文件/归档：UUID 落盘名、排他创建、512 MiB 双检大小、解析/导出来源哈希前后复核、导出输出目录包含校验、Desktop 原生导出拒绝链接/保留文件身份/无覆盖随机临时名发布；插件归档严格条目/类型/大小/重复校验并先校验哈希；项目导入拒绝链接与删除标记、全树哈希双重校验、复制到 `.importing` 后 rename、最后才删原目录；升级恢复 `_owned` 拒绝链接/特殊文件/硬链接/他人属主并复算 SHA-256；`library_location` 拒绝卷根/主目录/系统目录/自有根/安装目录重叠。
- 更新：编译期公钥+`requireSignedVersion`、自动更新限制仓库前缀与稳定版、手动检查禁重定向且响应 ≤1 MiB、下载字节仅在内存、先快照后安装、启动门只认 `prepared`、仅离线显式恢复、备份保留限额与回收站删除。
- 解析/日志：MinerU 私有请求日志过滤器、错误链剔除 HTTP 响应对象、固定 API base 与预签名上传不带 Authorization；原生解析器对输入设节点/部件/表格上限；Desktop 诊断字段白名单 + 随机 HMAC 盐 + 有界存储；CORS 仅在显式源列表时允许凭据。

## 13. 与 Stage 2 TD 的对照结论

| TD | 复核结果 | 说明 |
| --- | --- | --- |
| TD-01 | **仍开放（最高部署风险）** | 代码确认 token 空=不鉴权、空键 HMAC、compose 发布 8000/无密码 Redis、`.env.example` 留空；`require_token` 解析与常量时间比较正确，但默认 fail-open 未变。 |
| TD-05 | **仍开放** | 清单 HTTPS+哈希、无签名/固定公钥，来源上游仓库；解包校验严格但信任根未变。 |
| TD-06 | **仍开放** | `build.rs` 默认更新仓库、land skill、包 URL、workflow 仓库 guard、插件默认源均指向 `BigDawnGhost`。 |
| TD-27 | **仍开放（设计取舍）** | reveal 路由可读全部手动密钥、token JS 可读；存储与日志脱敏良好，未见越权新路径。 |
| TD-28 | **仍开放（部分）** | 密钥字面量脱敏已接入 router/retrying，但 `pipeline_error`/WS error/title/review/autofix 记录仍写原始 `str(error)`/`repr(error)`；事件读取只滤 `traceback`。 |
| TD-29 | **仍开放** | 控制路由 hidden schema、前端手写类型与英文拒绝句匹配、内部协议无生成类型。 |
| TD-32 | **仍开放** | CI 缺 lint/format/真实 WebView 冒烟；retries/reruns 掩盖 flake；发布/打包门禁路径过滤。 |

## 14. 事实/推断/未知

- **事实（VERIFIED）**：`TokenMiddleware` 条件与路径豁免、`hmac` 字节比较；WS 首帧 10s 鉴权；Desktop `LocalBoundary` Host/Origin 规则、`ORIGINS` 五个值、`desktop_only` 逻辑、CSP 文本、无 capability 权限；`CredentialStore` 只存引用、vault 白名单、`prepare/commit/abort/finish` 事务外 I/O、`manual_secret` 只回 manual、`Cache-Control: no-store`；上传白名单/512 MiB/`open("xb")`/UUID 名；插件 `unpack` 拒绝规则与清单校验；项目导入链接拒绝/哈希校验/`copytree`+rename+最后删原目录；`updates._owned` 链接/属主/nlink 检查；SQL 参数化与 `sql.Identifier` 用法；三处 `create_subprocess_exec` 无 shell；`mineru_api` 私有请求日志抑制与固定 API base；更新器 HTTPS 前缀/签名校验与无 OS 签名；`library_location.admit` 不解析链接；`events` 路由仅剔除 `traceback`；compose/env 默认值与共享 `env_file`。
- **推断（INFERRED）**：TD-01 在公网暴露时的可利用性与影响；插件/更新仓库被控后的用户级代码执行；渲染进程 XSS 导致 token 与全部手动密钥泄露的链路（依赖 CSP/依赖是否被突破）；BabelDOC 自定义 URL 在受限 token 场景下的 SSRF/外泄；`library_location` 符号链接别名绕过；错误文本中可能含 provider 响应/提示片段。
- **未知（UNKNOWN）**：未运行任何动态测试/渗透；未逐组件审计前端渲染是否存在 `innerHTML` 注入点；未审计所有 provider 适配器的异常构造与日志语句；未验证各 OS keyring 后端、Windows 重解析点/联接点行为、macOS/Linux 路径规则；未检查真实部署的 token、CORS、TLS 与网络隔离；`cargo`/`npm`/PyPI 依赖漏洞状态未扫描；未读取任何真实 `.env` 或凭据。
