# 外部集成与运行时依赖（EXTERNAL_INTEGRATIONS）
> 状态：Stage 3 知识库/规划文档（静态源码调查，未运行测试/外部服务；本阶段不实施方案）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`
本文只做**源码考古与边界索引**：说明 Wenyi 运行时依赖哪些"外部物"（原生扩展、外部服务、二进制分发、持久化/队列/密钥库、WebView/浏览器测试设施），以及它们如何被调用、失败时向哪里退化。
未执行任何 `cargo`/`uv`/`pnpm`/测试/网络请求；因此测试相关描述全部是"测试文件里写了什么"，不是"测试通过"。
相关阅读：
- [项目总览](../architecture/PROJECT_OVERVIEW.md)
- [模块地图](../architecture/MODULE_MAP.md)
- [前端架构](../frontend/FRONTEND_ARCHITECTURE.md)
- [技术债清单](../../reports/stage2/technical-debt-inventory.md)
- [重构路线图](../../reports/stage2/refactoring-roadmap.md)
- [maintenance/README.md](../../README.md)
---

## 0. 总览

| 集成 | 方向 | 隔离/边界 | 核心文件（近似行） | 失败策略 |
| --- | --- | --- | --- | --- |
| `_epub_native`（Rust/PyO3） | Core → 进程内原生库 | 同一进程；`py.detach` + `catch_unwind` | `packages/core/rust/src/**`、`hatch_build.py`、`formats/markup/_epub_native.pyi` | 抛 `ValueError`/`OSError`/`RuntimeError`；HTML/PDF 有输入相关的 Python/pypdf 退化，EPUB/DOCX/FB2/TXT/编辑无退化 |
| MinerU Precision API v4 | Core → HTTPS 外部服务 | 云端处理 PDF；本地只缓存派生 EPUB | `formats/ingest/mineru_api.py`、`mineru_epub.py`、`pdf_reader.py` | 全部包装为 `MinerUError`/`MinerUTimeoutError`；诊断中的异常文本被扣留 |
| BabelDOC bridge（AGPL 独立服务） | Core/Desktop → HTTP | 进程隔离；仓库不 import `babeldoc`/`pdf2zh` | `formats/pdf_bridge/*`、`formats/ingest/pdf_babeldoc.py`、`assemble/pdf_writer.py`、Desktop `babeldoc_plugin.py` | 三类 `BabeldocBridgeError`；会话丢失触发一次重读；失败保留旧产物 |
| Tauri updater / GitHub Release | Desktop Rust → GitHub | 编译期公钥 + 签名清单 | `apps/desktop/src/updates.rs`、`apps/desktop/build.rs`、`scripts/release/desktop_updates.py` | 未签名/非稳定版退化为 `Manual`/`Unconfigured` |
| BabelDOC 插件分发 | Desktop Python → GitHub Release | 独立进程、HTTPS、SHA-256 清单 | `plugin_packages.py`、`babeldoc_plugin.py`、`routers/babeldoc_plugin.py` | 校验失败不安装；更新失败回滚旧服务 |
| PostgreSQL | Web API/Worker → 数据库 | `PostgresStorage`、advisory lock | `apps/api/wenyi_api/storage_pg.py`、`db/schema.sql` | 事务回滚；缺失服务时相关集成测试 skip |
| Redis / Arq | Web API → 队列；Worker 消费 | 任务签名；每进程连接池 | `apps/api/wenyi_api/queue.py`、`packages/backend/wenyi_backend/workers/signing.py` | 入队失败上抛；池进程级常驻 |
| SQLite | CLI 术语库 / Desktop 目录库、项目库 | 本文件系统；WAL + 事务 | `storage/sqlite.py`、`storage/run_store.py`（`GlossaryStore`） | 事务/OS 锁；异常向外传播 |
| OS keyring | Desktop Python → 系统凭据库 | 仅白名单后端；否则会话内存 | `apps/desktop/backend/wenyi_desktop/local_credentials.py` | 探测失败返回 `None`，手动密钥仅存当前会话 |
| WebView（Tauri 2）+ Playwright | Desktop 宿主/前端测试 | CSP、loopback token、受信 URL | `apps/desktop/tauri.conf.json`、`src/main.rs`、`apps/*/playwright.config.ts` | 导航/新窗口拒绝；E2E 仅本地 Vite + mock/隔离后端 |

证据标记：除特别写 `INFERRED`/`UNKNOWN`/`CONFLICTING` 外，本节表格与下文带路径/行号的内容均为 `VERIFIED`（本基线静态阅读所见）。
---

## 1. 原生 Rust 扩展 `_epub_native`

### 1.1 功能与构建
- crate `wenyi-core-native` 输出 `cdylib`，库名固定为 `_epub_native`，以便 Python 按 `wenyi_core.formats.markup._epub_native` 导入（`packages/core/rust/Cargo.toml:12-15`）。
- `rust-version = "1.89"`、`edition 2021`（`Cargo.toml:4-5`）；多数字段精确锁定版本，升级通常需要改代码。
- 关键依赖（`Cargo.toml:20-38`）：`pyo3 = "=0.29.2"`，feature `abi3-py310`；`html5ever 0.39`（直接使用 tokenizer 的 `TokenSink`/`BufferQueue` API，pre-1.0）；`quick-xml =0.41.0`、`roxmltree 0.21`、`lopdf =0.47.0`、`zip =2.6.1`；`flate2`、`chardetng`、`encoding_rs`、`rayon`、`sha2`、`serde_json`（`preserve_order`）、`base64`、`percent-encoding`、`regex`、`indexmap`、`anyhow`。
- 源码布局：`epub/`：`ingest.rs`、`extract.rs`、`dom.rs`、`tokenizer.rs`、`export.rs`、`generate.rs`、`archive.rs`、`html.rs`、`links.rs`、`workers.rs`；`epub/edit/`：`inspect.rs`、`source.rs`、`patch.rs`、`navigation.rs`、`compare.rs`；`docx/`：`opc.rs`、`ingest.rs`、`properties.rs`、`export.rs`、`project.rs`；`html/`：`ingest.rs`、`paired.rs`；`pdf/`：`chunks.rs`、`inspect.rs`、`flat.rs`、`links.rs`、`geometry.rs`；顶层：`text.rs`、`fb2.rs`、`alignment.rs`、`lib.rs`。
- **安装即编译**：`packages/core/hatch_build.py` 的 `CustomBuildHook.initialize` 检查 `cargo`/`rustc`（缺失时以安装指引退出），执行 `cargo build --release --locked`，把产物复制/打包到 `wenyi_core/formats/markup/_epub_native.pyd|.abi3.so`。
- 因此 Core 不是"纯 Python 可选加速"，而是构建期硬依赖；`Cargo.lock` 随仓库提交；`test_panic_injection.py` 的探针仅在使用 Cargo feature `panic-injection` 构建时存在（`lib.rs:185-186,219-223`）。

### 1.2 Python 如何调用
- `lib.rs:170-192` 的 `#[pymodule] _epub_native` 注册函数：

| 模块 | 注册项 | 备注（正文中对应 Rust 入口） |
| --- | --- | --- |
| 顶层 | `xhtml_tokens`、`peek`、`ingest`、`export`、`render_resources`、`render_html_bodies`、`append_about`、`generate`、`parse_text`、`write_text` | `generate` 对应 Rust `generate_epub`；`parse_text`/`write_text` 在 `text.rs`；`parse_fb2`/`fb2_title`/`fb2_binaries` 在 `lib.rs:194-217` 转调 `fb2.rs` |
| `docx` | `parse_docx`、`write_docx` | `docx/mod.rs:26-75` |
| `epub::edit` | `epub_inspect`、`epub_nodes`、`epub_compare`、`epub_patch`、`epub_render` | `epub/edit/mod.rs:31-89` |
| `html` | `html_normalize_text`、`html_regions`、`html_annotate_document`、`html_backfill_plain`、`html_backfill_paired`、`html_present`、`html_inline_media` | `html.rs:332-340`、`html/ingest.rs:273-291` |
| `pdf` | `mineru_prepare_chunks`、`PdfInspection`、`PdfSpreadSource`、`pdf_spread_source`、`pdf_write_spreads` | `pdf/mod.rs:24-30`、`pdf/chunks.rs`、`pdf/inspect.rs` |

- 签名存根为手写的 `formats/markup/_epub_native.pyi`（72 行）；没有生成或一致性校验步骤。
- 调用约定：**JSON 载荷**：`ingest`、`parse_docx`、`parse_fb2`、`parse_text` 返回 JSON/Python 对象；`export`/`render_resources`/`generate`/`write_docx` 接收 Python 序列化好的 `bytes` options；`write_docx` 以 Python 迭代器逐章流式喂入 `bytes`（`docx/mod.rs:42-69`）；错误一侧由 Pydantic `Document.model_validate_json` 或 `json.loads` 复核（`formats/ingest/epub_reader.py:16-20`、`formats/edit/epub.py:58-68`）。**GIL 与 panic**：`lib.rs:39-48` 的 `guard` 用 `py.detach` 释放 GIL 后 `catch_unwind`，panic 转为 `RuntimeError("native panic: …")`；`value_error`（L20-27）将错误链中含 `std::io::Error` 的映射为 `OSError`，其余为 `ValueError`。**异常细节**：`PdfInspection`/`PdfSpreadSource` 的方法直接返回 `PyValueError`/`Option`；`parse_docx`/`write_docx` 自行 `map_err(crate::value_error)`。**decline 协议**：HTML 的 `html_annotate_document`、`html_backfill_plain`、`html_backfill_paired`、`html_present`、`html_inline_media` 返回 `None` 表示"原生不接，交给 Python"；`pdf_spread_source` 返回对象或字符串原因；`pdf_write_spreads` 返回 `None` 或原因字符串；这些都不是异常。**全局准入**：除 `html_regions`/`html_normalize_text`/`parse_text`/`write_text`/`fb2_*` 外，主要入口在调用期间持有 `workers::admit()` 的进程级 `Mutex`（`epub/workers.rs:9-13`；`lib.rs:72,87,100,118,132,145,176`；`epub/edit/mod.rs:24`）；`ordered_map` 仅在元素数 ≥ 12 时使用最多 6 线程的 rayon 池（`workers.rs:15-37`）。

### 1.3 各格式职责与退化路径

| 格式 | 原生负责 | Python 侧 | 退化/拒绝时 |
| --- | --- | --- | --- |
| EPUB 读取 | 全部（ZIP/OPF/NAV/NCX、严格↔html5ever DOM、注释/对象/上下文、章节边界） | `epub_reader.read_epub` 仅调用并校验 | 无退化；损坏/不支持即报错 |
| EPUB 导出 | 模板回填、双语快照、OPF/NAV/NCX 重写、about、生成新 EPUB | `epub_native.options` 投影状态；`publish_target` 管理临时文件 | 无退化；锚点/源文不匹配失败关闭 |
| EPUB 编辑 | `epub_inspect/nodes/compare/patch/render`（严格 roxmltree + 文本区间拼接） | `editing/source.py` 管历史、校验策略 | 无退化 |
| DOCX | 全部 XML 解析与重建 | `docx_reader.read_docx_media`、`docx_writer._write_media` 事后补媒体 | 无退化 |
| HTML | 规范子集的整文档注解、纯文本/配对回填、呈现、媒体内联 | 非规范输入走 BeautifulSoup 兼容实现（`html_reader._annotate_html_compat`、`html_renderer._render_segments_dom`） | 原生返回 `None` → Python 路径 |
| PDF（本地） | 严格页树校验、MinerU 分块、扫描页识别、书签、双语拼版与链接重映射 | pypdf 兼容实现与校验 | 原生拒绝 → pypdf（`pdf_writer._write_spreads`、`mineru_api._prepare_chunks`、`_PdfInspection._pypdf`） |
| FB2 / TXT / Markdown | 结构解析/渲染 | 编码探测（`decode_source`）与文件 IO | 无退化 |

补充（`VERIFIED`）：
- `formats/markup/epub_dom.py:8-15`：仅当异常是"模块缺失"（`ModuleNotFoundError.name == "wenyi_core.formats.markup._epub_native"`，即未构建的源码检出）时把 `xhtml_tokens` 设为 `None` 并用 `html.parser`；已安装扩展加载失败不会被吞。
- 不存在运行时开关可关闭原生引擎（`wenyi_core` 内检索到的 `WENYI_*` 环境变量只涉及日志/错误/请求 id）。
- 严格 tokenizer `epub/tokenizer.rs::scan`（L178-278）遇到 BOM、NUL、大写/带连字符等的标签名、未加引号属性、五类预定义实体之外的实体、非自闭合 void 标签、`script/style/textarea/...` 文本元素等即返回 `None`，由 `dom.rs` 的 html5ever 容错 tokenizer 接管；因此同一份 XHTML 可能走"严格快路径"或"容错路径"，两者产物必须一致。
- 原生导出以 `archive::rewrite`（`epub/archive.rs:100-154`）为单位：未改成员 raw-copy 后在暂存文件上复核未压缩尺寸/CRC/压缩尺寸；加密成员直接拒绝。
- DOCX 原生导出固定 `styles.xml` 与 Letter 版式（`docx/export.rs:98-123,186-252`），不输出 headers/footers/comments/footnotes/hyperlinks；图片由 Python 事后追加到 `w:sectPr` 前（`docx_writer._write_media` L126-162）。

### 1.4 相关 Python 格式库
- **BeautifulSoup + `html.parser`**：`html_reader`、`markup/html.py`、`markup/segments.py`、`markup/anchors.py`、`assemble/html_inline.py`、`html_renderer.py`、`html_resources.py` 的兼容路径；也是 `epub_dom` 的最终回退。
- **pypdf**：`ingest/pdf_babeldoc.py`（`_PdfInspection`、`_page_has_image`）用于原生 `PdfInspection` 拒绝时的扫描页/书签判定；`ingest/mineru_api.py`（`PdfReader/PdfWriter`）用于分块回退；`assemble/pdf_writer.py`（双语拼版兼容）、`assemble/pdf_links.py`（目标重映射）。原生 `lopdf 0.47` 在 `pdf/mod.rs:182-220` 以 `strict: true` 加载并主动拒绝加密、`OCProperties`、`Extensions`、`OutputIntents`、不一致页树等（详见 §3.4）。
- **latex2mathml**（`Converter`）与 **markdown-it-py + mdit_py_plugins.dollarmath**：只在 `ingest/mineru_epub.py:20-22,90-117,245-258` 使用，把 MinerU Content List V2 的 LaTeX 渲染为 MathML。失败时降级：有公式裁剪图（`crop`）时返回图片 + 可选的 `(编号)`；否则返回 `<mtext>` 原样 LaTeX，并记日志（文案 `"equation crop"`/`"LaTeX text fallback"`）。表格单元格里的 `$…$` 由 `MarkdownIt("zero") + dollarmath_plugin` 用同一转换器渲染。
- **tiktoken（`cl100k_base`）**：`text/tokens.py:23,32-49` 懒加载，用于 `count_tokens`、批次打包、长段切分与上下文窗口；切分边界属于请求/缓存身份（`tokens.py:52-64`）。
- **regex**：字素簇 `\X` 与带超时的搜索/分派（`text/editor.py:13,243`、`editing/mapping.py:12,82,149`）。
- **httpx**：MinerU（`mineru_api.py`）、BabelDOC bridge（`pdf_bridge/client.py`）、Desktop 插件下载（`plugin_packages.py`）。
---

## 2. MinerU Precision API v4

### 2.1 调用链

```text
segmenter.load_document(.pdf, pdf_backend="mineru")
  → pdf_reader.read_pdf(path, cache_dir=run.source_dir)
      ├─ 命中 <cache>/<source_sha256>/converted.epub → read_epub
      └─ 未命中 → _resolve_token(api_token, mineru_token_resolver)   # 或 MINERU_API_KEY
            → convert_pdf_to_epub → mineru_api.extract_pdf(tmpdir, 200 页/块)
                  → _prepare_chunks: native mineru_prepare_chunks / pypdf 回退
                  → MinerUApi.submit_batch: POST /file-urls/batch → PUT 预签名 URL → 轮询
                  → _download_zip → result-{i}.zip
            → mineru_epub.render_mineru_results → _write_source_epub → epub_package.write_epub
            → read_epub(converted.epub) → doc.fmt="pdf"; meta[mineru_epub_sha256]=sha256(epub)
```

- 入口：`formats/ingest/pdf_reader.py:53-68` `convert_pdf_to_epub`、`71-141` `read_pdf`；`formats/ingest/mineru_api.py:151-294` `MinerUApi`、`366-378` `extract_pdf`；`formats/ingest/mineru_epub.py:549-562` `render_mineru_results`。
- 配置：`pipeline.pdf_backend="mineru"`（默认）、`babeldoc_*` 仅属另一后端（`config.py:100-104,209-212`）。
- 管道入口：`pipeline/prepare/input_preparation.py:125-137` 把 `storage.source_dir`、`source_hash`、`mineru_token_resolver` 传入 `load_document`；凭证由宿主（CLI `.env`/Desktop keyring/内存）通过 resolver 提供，不落项目状态。

### 2.2 协议与鉴权
- 基址：`https://mineru.net/api/v4`（`mineru_api.py:20`）。
- 客户端：`MinerUApi.__init__` 建 `httpx.Client`，头 `Authorization: Bearer <token>`、`Content-Type: application/json`，超时 60s（L154-171）；创建/关闭失败都转换为 `MinerUError`（不保留异常链）。
- 建批：`POST /file-urls/batch`，体 `{"files":[{"name": ...}], "model_version": "vlm"}`（L189-198）；响应须有 `data.batch_id`、`data.file_urls`，URL 数量必须与文件数**完全一致**（L199-215）。
- 上传：对每个预签名 URL 用**无客户端**的 `httpx.request("PUT", url, content=file)`（不带 Authorization，也不设 `Content-Type`，注释说明 OSS 签名需要，L217-226）；每次重试重新打开文件句柄（`_request_with_retry` 的 `body` 工厂）。
- 轮询：`GET /extract-results/batch/{batch_id}` → `data.extract_result[]`；`_poll_results` 兼容旧响应缺少顶层 `code`（L355-363）。仅使用 `state`、`file_name`、`full_zip_url`；按上传文件名而非返回顺序重排（L256-275）；结果数不符、缺失/重名 `file_name`、某一文件 `failed` 均报 `MinerUError`。
- 超时与重试：`POLL_INTERVAL=3.0`、退避 ×1.5 上限 30s、`MAX_WAIT_PER_TASK=600` 秒（L21-23,231-280）；截止以 `time.monotonic()` 计（L234,277）。单个 HTTP 调用的瞬态失败（429、≥500、超时、传输错误）最多 3 次、线性退避 1s×attempt（L25-28,79-145）。下载为流式写文件，每次重试 seek/truncate 重头下载，`Timeout(30s, read=300s)`、跟随重定向（L282-294）。
- 鉴权/脱敏：`_private_request` ContextVar 与 logger filter 抑制 `httpx`/`httpcore` 在私有请求期间的日志（L31-58）。异常延后到 handler 之外再抛，避免异常链携带请求/响应对象（L143-145）。`_response_data` 只接受 `code==0` 与 `data` 对象，不回传上游诊断字段（L331-352）。

### 2.3 分块、渲染与缓存
- 分块：`MAX_PAGES = 200`。`_prepare_chunks`（`mineru_api.py:304-325`）先调用 `_epub_native.mineru_prepare_chunks(source, tmpdir, 200)`（`rust/src/pdf/chunks.rs:51-79`）。原生严格页树只复制页面级白名单键（`Contents/Resources/MediaBox/Rotate/CropBox/TrimBox/ArtBox/BleedBox/UserUnit/Group` 及可继承的 `MediaBox/CropBox/Resources/Rotate`）；遇到 `Annots` 等其它页面键、对象图超限或非本地页属性即返回 `None`。Python 再用 pypdf 逐页 clone 写出；分块文件位于 `TemporaryDirectory("mineru-chunks-")`，随 `extract_pdf` 退出清理（L366-378）。
- Content List V2 渲染（`mineru_epub.py`）：每个 ZIP 必须恰含一个 `*_content_list_v2.json`（L472-480）；`_render_document` 逐页逐块。`_render_block`（L311-365）支持 `title/image/chart/table/paragraph/page_footnote/equation_interline/list/index/code/algorithm`；**其它类型抛 `ValueError` 使整次转换失败**。`PAGE_FURNITURE`（页眉/页脚/页码/边栏等）跳过（L76,375-376）。`_table_html` 白名单清洗 HTML 标签/属性（L212-259）；`_mathml` 失败回退（L90-117）。`_format_math_paragraphs` 在拉丁/数字与行内 MathML 间补空格（L420-438）；`_build_toc` 由 `h1..h6` 生成层级 TOC（L441-466）。多块输出给 id/href 加 `chunk-{n}-` 前缀（L495-500）；图片扩展名仅 `.gif/.jpeg/.jpg/.png`（L37-42,152-153），路径必须留在解包成员目录内（L120-141）。无可读文本时报 `MinerUError` 并提示扫描件/OCR（L519-526）。
- 输出：`epub_package.write_epub(... split_nested_toc=True)` → 原生 `generate`；随后作为普通 EPUB 再解析。`mineru_epub.convert_json`（L565-576）提供单 ZIP/JSON 转换入口（CLI `commands/workflows.py:45-48` 引用）。
- 缓存：派生 EPUB 路径由 `files/source_hash.pdf_cache_epub_path` 定义为 `<cache_dir>/<source_sha256>/converted.epub`（`files/source_hash.py:23-27`）。导出时 MinerU 项目的模板源不是 PDF，而是该缓存（`assemble/writer.py:133-136`）；`cached_epub_source`（`source_hash.py:30-41`）校验摘要，缺失/被改则要求恢复缓存或重新导入。派生 EPUB 损坏时 `read_pdf` 不会自动重跑服务，只记录被扣留文本的帧栈并抛 `MinerUError`（`pdf_reader.py:87-106`）。

### 2.4 异常、限制与测试状态
- 异常：`models/errors.py` 的 `MinerUError(IngestError)`、`MinerUTimeoutError(MinerUError)`。
- 固定文案/映射：凭证缺失/解析失败、空响应、HTTP 失败、轮询超时、结果错配、盘满（`ENOSPC` → 明确提示，`pdf_reader.py:60-68`）都有对应消息；`MinerUError` 原样透传，其它异常统一改写为通用 `MinerUError` 且 `from None`；日志只保留异常帧、不保留异常自身文本（可能含凭证/签名 URL/源文本，`pdf_reader.py:21-34`）。
- 限制：单任务默认 600s 上限；`model_version="vlm"`、服务名、轮询/下载协议均硬编码；语言只写入派生 EPUB 元数据而不传给服务；扫描件需服务端可读或失败提示；未知块类型/图片格式直接失败；无取消接口（关闭临时目录即结束本地等待）。
- 测试（只读计数，未执行）：`test_mineru_client.py`（22 个 `def test_*`，覆盖重试分类、流式下载、响应校验等）；`test_mineru_chunks.py`（4）、`test_mineru_credentials.py`（8）、`test_mineru_epub.py`（12）。**没有对真实 MinerU 服务的联网测试**（按 `AGENTS.md` 约束使用 fake/临时目录）。
---

## 3. BabelDOC AGPL HTTP bridge

### 3.1 隔离与许可证边界
- `formats/pdf_bridge/__init__.py:1-4` 明示"绝不导入 `babeldoc`/`pdf2zh`，只走 HTTP"；`AGENTS.md` 也要求主仓不给 CLI/Core 增加 AGPL Python 依赖。
- `babeldoc` 本体在独立仓库/进程运行；本仓库只包含 HTTP 客户端、状态映射和 Desktop 插件生命周期。
- 宿主注入连接：`formats/pdf_bridge/connection.py` 的 `use_bridge_connection` 通过 ContextVar 让 Desktop 在 HTTP 边界解析临时端口/bearer token（`BridgeConnection(url, headers, trust_env)`）；持久化的 manifest 只保留逻辑 URL（`babeldoc_bridge_url`）。

### 3.2 客户端协议（`formats/pdf_bridge/client.py`）
- 构造：`BabeldocBridgeClient(base_url, timeout=600.0, max_attempts=3)`（L135-149）。

| 操作 | HTTP | 关键输入 | 关键输出/状态 |
| --- | --- | --- | --- |
| `health()` | `GET {url}/health` | `min(30, timeout)` 超时 | 2xx JSON（能力列表等）；失败按可重试性包装 |
| `extract(pdf_path, pages=None)` | `POST {url}/extract`，multipart `file` + 可选 `pages` | PDF 文件 | `session_id`、`paragraphs.paragraphs[]`（整包 `response.json()` 读入内存） |
| `fillback(session_id, translations, out_path, annotations=None, rows=None)` | `POST {url}/fillback`，JSON | `session_id/translations[/annotations][/rows]` | 流式写入 `publish_target(out_path)` 临时文件并原子替换；响应头 `X-Wenyi-PDF-Annotation-Stats` 仅日志 |

- `fillback` 前的能力门控（L252-279）：`annotation-best-effort-v1`、`protected-objects-v1`、`protected-object-omission-v1`、`toc-rows-v1`，不满足即报错要求升级并重启 bridge。
- 重试与错误映射：`_send_with_retry`（L151-180）默认 3 次，指数退避 0.5s 起、上限 8s；可重试状态 `{408,409,429}` 与 ≥500；终态协议/SSL 错误不重试（`_TERMINAL_PROTOCOL_TYPES` L31-36）。`extract` 设 `replay_safe=False`：只对可确认未发送的 `ConnectError/ConnectTimeout/PoolTimeout` 重试（L117-127）。`_error_preview` 只读前 500 字符（L42-53）。`_session_is_lost`（L76-82）把 `410`、`404 "session not found"`、`500 "session restore failed"`（兼容 ≤0.3.0 bridge）映射为 `BabeldocSessionLostError`。错误类：`BabeldocBridgeError(IngestError)`、`BabeldocBridgeUnavailableError(retryable=True)`、`BabeldocSessionLostError`（L56-74）。

### 3.3 读取、回填与缓存（`formats/ingest/pdf_babeldoc.py`）
- 读取入口：`read_pdf_babeldoc`（L392-407，管道路径，`cache_dir` 为 run 的 `source/`）；`read_pdf_babeldoc_once`（L410-435，SDK 路径，`cache_dir` 为 `<cache>/source`）。
- 流程：
  1. `_PdfInspection`（L135-190，原生 `PdfInspection` 优先、pypdf 兜底）；
  2. `_extract`（L438-455）先 `is_image_only(pages)`，扫描页直接报错并提示用 MinerU/OCR（L442-447），再 `client.extract`，校验 `session_id` 与非空 `paragraphs`；
  3. `_document`（L474-514）按 PDF 书签前两层（`_chapter_starts_from_outline` L216-225）分桶成分段；
  4. 段落元数据保留 `babeldoc_id`、`layout_label`、`page`、`para_index`、`pdf_annotations`（L349-389）；`rows` 形式的条目按显式行区间切成多个段并写 `babeldoc_row{index,count}`（L306-346）；
  5. Document meta：`babeldoc=True`、`babeldoc_session_id`、`babeldoc_bridge_url`、`babeldoc_pages`、`pdf_export="babeldoc"`（L506-513）。
- **缓存双布局（`VERIFIED` 问题）**：

| 入口 | 写入路径 | 内容/校验 |
| --- | --- | --- |
| `read_pdf_babeldoc` | `<cache_dir>/babeldoc_extract.json`（L405-406,458-463） | `{"pages": pages, "extract": payload}`；不区分 PDF 哈希，`pages` 只在该文件内比较 |
| `read_pdf_babeldoc_once` | `<cache_dir>/<source_sha256>/babeldoc_extract.json`（L426-435） | 同结构；按源哈希分目录，读取前校验 PDF 前后哈希一致 |

- SDK 的 `documents._load` 会把 `cache` 拼成 `<cache>/source`（`formats/documents.py:206-218`），与 pipeline 的 `storage.source_dir` 指向同一目录体系，因此不同 pages 选择或不同入口可能互相覆盖/重复调用外部服务（TD-16；本阶段未运行复现）。
- 回填投影（`pdf_babeldoc.py:528-747`）：`_fillback_groups` 按 `babeldoc_id` 重组并校验行完整性；`_fillback_text` 对空白/缺失 target 回退源文（仅导出时，不写回状态）；`rows_from_store`/`_row_ranges` 校验拼接文本与发送映射一致；`_annotations`/`_segment_annotations` 把 placements 绑定到 `target_digest`（SHA-256 UTF-8），受保护对象缺失时在导出副本中标记 `omitted_protected_objects` 并记录警告；`fillback_from_store` 一次读取产出 `(session_id, bridge_url, translations, options)`（L680-691）。
- 失败路径（中继）：`assemble/pdf_writer.py:94-134` 在双语导出时要求原 PDF 的 `source_sha256` 等于 manifest 记录；在 `publish_target` 内先 fillback 再拼版，异常统一包装为 `BabeldocBridgeError`；`documents.write` 捕获 `BabeldocSessionLostError` 后以 `renew=True` 重新读取并比较段落（`_paragraphs`），不同则要求用户重新导入（`formats/documents.py:154-164`）；会话身份保存在 manifest，需要 bridge 进程及其 session 目录在读取与导出之间保持可用。

### 3.4 双语 PDF 拼版：原生与 pypdf 回退
- `pdf_writer._assemble_pdf`（L84-135）：单语直接 `client.fillback(...)` 到 `out_path`；双语在临时文件中先得到译文 PDF，再由 `_epub_native.pdf_spread_source(data)`（`rust/src/pdf/mod.rs:46-51`）尝试原生拼版；原生 `pdf_write_spreads` → `write_spreads` → `compose`（L67-172）逐对生成"原页+译页"的横向 spread：复制对象图（`CopyObjects` L279-360）、重排资源名并裁剪（`pdf/flat.rs:21-89,92-192`）、重映射链接与命名目标（`pdf/links.rs`）、新建目录；原生返回原因字符串时 Python 用 pypdf `_write_spreads`（L38-81）+ `pdf_links.merge_page_with_links`（L78-141）完成同样工作；原生被拒原因只写 debug 日志（L127），调用方不会看到"用了兼容写入器"的提示。
- 原生拼版主动拒绝（因此走 pypdf）的典型条件：加密 PDF；catalog 含 `OCProperties`/`Extensions`/`OutputIntents`；页树不一致或 `Count` 不符；页面透明组（`/Group`）、软蒙版、Type3 字体、非设备色彩空间；带掩码图像/依赖其它对象的 XObject、可选内容标记、不支持的资源类别；未知页面属性、超过深度/尺寸限制的图形状态、`/FitR` 之外的异常目标等（`pdf/mod.rs:182-220`、`pdf/flat.rs:92-192`）。
- pypdf 对页数不匹配、非法页面尺寸会抛 `BabeldocBridgeError`。
- 测试（只读计数）：`test_pdf_annotations.py` 17、`test_babeldoc_context.py` 15、`test_pdf_bridge_retry.py` 17、`test_babeldoc_bridge_client.py` 12；`test_pdf_support.py` 18、`test_pdf_export_defaults.py` 12、`test_pdf_bilingual.py` 11、`test_pdf_babeldoc_inspection.py` 9、`test_pdf_bilingual_parity.py` 7、`test_pdf_toc_rows.py` 6、`test_pdf_babeldoc_streaming.py` 5、`test_babeldoc_fillback.py` 1、`test_pdf_list_rows.py` 1。均基于 fake bridge/临时文件；**没有真实 bridge 进程/真实 AGPL 包的集成测试**。

### 3.5 Desktop 对 bridge 的使用
- `BabeldocPlugin.connection(url)`（`babeldoc_plugin.py:170-179`）：自定义 URL 直接返回 `BridgeConnection(url)`；默认 `http://127.0.0.1:8765` 仅当插件已启用且子进程就绪（`_connection` 非空）才返回，否则报 `BabeldocBridgeError` 提示在设置中启用插件。
- 插件分发与供应链见 §4.2。
---

## 4. 更新与插件分发（Tauri updater / GitHub Release）

### 4.1 Desktop 更新（`apps/desktop/src/updates.rs`、`build.rs`、`scripts/release/desktop_updates.py`）
- **仓库来源**：`build.rs:8` 默认 `DEFAULT_UPDATE_REPO = "BigDawnGhost/wenyi"`，可用 `WENYI_UPDATE_REPO` 覆盖；构建时校验 `owner/repo` 并注入 `WENYI_UPDATE_REPO` 环境变量（L10-69，`rerun-if-env-changed`）；`updates.rs:32` 用 `env!("WENYI_UPDATE_REPO")` 得到 `REPO`，`manifest_url()` = `https://github.com/{REPO}/releases/latest/download/latest.json`（L35-37），`release_api_url()` 同仓库（L40-42）；**个人 fork 若未显式设置该变量，会查询/信任上游仓库的更新源**（`VERIFIED`；见 [github 独立化审计](../../reports/stage2/github-independence-audit.md) 与 TD-06）。
- **模式**：`mode()`（L110-119）在 debug 构建、公钥为空或版本非稳定 SemVer 时为 `Unconfigured`；否则 Windows x86_64、macOS aarch64/x86_64 为 `Automatic`，Linux x86_64 AppImage 为 `Automatic`，其余 `Manual`；Windows 上仅当当前 exe 是 HKCU（当前用户）注册安装时才允许 `Automatic`，否则降为 `Manual`（L193-198）。
- **Tauri 集成**：`main.rs:359-360` 以编译期公钥 `WENYI_UPDATER_PUBLIC_KEY` 安装 `tauri_plugin_updater::Builder`；`tauri.conf.json:9-10` 的 `pubkey` 为空；`updates.rs:325-454` 在 `Automatic` 下用 Tauri updater 检查并限定可信下载 URL 必须位于同一 `REPO` 下；`Manual` 下走 GitHub API（仅稳定、非 draft、非 prerelease，无重定向、30s、1 MiB 响应上限）；`updates.rs:100-101` 注释明确已验签字节只留在内存（`bytes: Option<Arc<Vec<u8>>>`），不落盘。
- **签名与发布**：`scripts/release/desktop_updates.py` 的 `signature()`（L47-78）校验 `.sig` 格式、全局签名长度 64、密钥 ID 与 `WENYI_UPDATER_PUBLIC_KEY` 一致；`collect()`（L101-123）复制安装包及 `.sig` 且拒绝覆盖既有签名；`manifest()`（L126-156）要求 tag 归一化后等于版本且 `--repository` 为 `owner/repo`（`main()` 的 `--repository` 默认值仍是 `"BigDawnGhost/wenyi"`，L167），再写出 `{"version", "platforms": {target: {signature, url}}, "notes"?}` 到 `latest.json`；`.github/workflows/desktop.yml:204-210,351-357,386-391,447-456` 在存在 secrets/公钥变量时收集并上传 `latest.json`，并把 `WENYI_UPDATE_REPO` 设为 `${{ github.repository }}`；缺失签名时只发布手动安装包并输出 notice。
- **安装闸门**：`desktop_update_install`（`updates.rs:532-735`，本阶段未逐行通读）先请求引擎 `prepare`/`backup-plan`，停止并确认引擎 writer 静默；Rust `migration/backup.rs` 对目录库、WAL/SHM/journal 与项目目录做逐字节快照并写 `MANIFEST.json`/`.upgrade-attempt.json`，验证快照后才调用 Tauri `update.install(bytes)`；启动恢复由 Python `updates.py`（`check_upgrade_startup`、`finish_upgrade_startup` 等）完成；`migration/mod.rs:19-25` 说明 `Snapshot::load`/`verify` 在当前构建中无调用者，仅为下一版本首启读取而编译并 `#[allow(unused_imports)]`。

### 4.2 BabelDOC 插件（`apps/desktop/backend/wenyi_desktop/plugin_packages.py`、`babeldoc_plugin.py`、`routers/babeldoc_plugin.py`）
- **范围与目录**：插件在 `<data-root>/runtime/plugins/babeldoc`（`paths.py:72`）下维护 `plugin.json`、`downloads/<sha256>.zip`、`installed/<32 位 hex>/`、`sessions/`。
- **清单与下载**（`plugin_packages.py:19-113`）：`REPOSITORY=https://github.com/BigDawnGhost/wenyi-babeldoc-bridge`，`MANIFEST_URL=.../releases/latest/download/desktop-plugin.json`（L19-20）；`require_https` 作为 httpx 请求事件钩子强制所有请求（含重定向）为 HTTPS（L33-35）；`read_manifest` 流式读 ≤ 256 KiB 后 `validate_manifest`：protocol==1、稳定 SemVer、按平台选 `runtime` 与 `models`、资源名 `[A-Za-z0-9._-]+\.zip`、`sha256` 64 位小写 hex、`size` 0<size≤2 GiB（L49-75）；`download` 复用已存在且尺寸+摘要匹配的缓存文件，否则流式写 `.part`，边写边校验"不超过声明尺寸"，结束时再核对总数与 SHA-256 后 `os.replace`（L78-113）；`unpack`（L124-161）拒绝 >100k 条目或解压总量 >6 GiB、绝对路径、`..`、反斜杠/冒号/结尾点或空格、大小写折叠重复名、非普通文件/目录条目，逐文件 `open("xb")` 写出。
- **安装/切换**（`babeldoc_plugin.py:325-368`）：在当前 `installed/.staging-*` 中解包 `runtime` 与 `cache`，校验 `runtime/<executable_name>` 存在，分配随机 32-hex `identity` 并 `rename` 到 `installed/<identity>`；随后 `_run`/`_update` 启动新进程并 `_select_installation`（写 `plugin.json`，L370-377）；**旧版本安装目录和 `downloads/` 缓存不会自动清理**（检索 `rmtree/unlink/cleanup` 仅见 `.part` 的 unlink，`plugin_packages.py:113`；`babeldoc_plugin.py:352` 注释说明已完成的版本不会被失败安装删除）；`_load` 只接受已落盘的 32-hex 子目录且非符号链接（L101-123）。
- **启动/就绪**（L438-476）：以随机 32 字节 token 启动 `installed/<id>/runtime/<exe> --data-dir <root>/sessions --cache-dir <install>/cache`；环境变量由 `child_environment` 白名单过滤（只继承 PATH/SYSTEMROOT/TEMP 等基础变量并设置 `WENYI_BABELDOC_TOKEN`，不传播 provider 密钥或 frozen-host 加载器变量，L33-54）；从 stdout 读一行 JSON，要求 `protocol==1`、`pid==child.pid`、`0<port<65536`；再以 `trust_env=False` 访问 `/health` 且 `ok is True`；最后构造 `BridgeConnection(http://127.0.0.1:<port>, Authorization: Bearer <token>, trust_env=False)`（L466-476）；`readline` 超时 180s；`stderr=DEVNULL`，Windows 使用 `CREATE_NO_WINDOW`（L386-401）。
- **生命周期/更新**：`enable/disable`（L190-210）、`check_update/_check_update`（L212-237）；`update/_update`（L239-323）在 `guard.prepare(allow_plugin_activity=True)` 后才停止旧服务并切换，失败时 `settle()` 重启旧安装；`_watch` 监听子进程意外退出并置 `error/start_failed`（L478-491）；`_stop_child` 先关 stdin、10s 内等退出、否则 kill（L493-515）；`_stop_service` 取消 watcher 并停止子进程（L527-534）；`stop()` 在应用关闭/禁用时清理（L536-539）；HTTP 路由前缀 `/desktop/plugins/babeldoc`，`include_in_schema=False`（`routers/babeldoc_plugin.py:6-11`），提供 `GET ""`、`POST /enable`、`/check-update`、`/update`、`/cancel-update`、`/disable`（`disable` 同样走 `guard.prepare/cancel`）。
- **信任缺口**（`VERIFIED` 事实 + `INFERRED` 风险）：资源完整性只依赖**未签名的清单**（HTTPS + 清单内 SHA-256）；没有固定公钥/清单签名/防回滚（`version_key` 只比较版本，不拒绝低于当前版本的清单或降级重装）；若上游仓库/Release 或 TLS 信任链被攻破，已启用或执行更新的 Desktop 会以当前用户权限运行下载的二进制（Stage 2 TD-05）；`installed/<旧 id>`、`downloads/*.zip` 与 `sessions/` 无配额/清理策略（长期增长，`INFERRED`）；`plugin_packages.py` 的 `REPOSITORY` 与插件标识均硬编码上游仓库，个人 fork 无配置项覆盖；安装/更新状态与错误码由 `BabeldocPlugin` 自行维护，前端 `BabeldocPlugin.tsx` 只能按字符串匹配拒绝文案（Stage 2 TD-29；本次未读前端文件，`INFERRED`）；插件平台支持表仅 `windows-x86_64/linux-x86_64/macos-x86_64/macos-aarch64`（L38-46）。
---

## 5. 持久化、队列、密钥库、WebView 与浏览器
- **PostgreSQL（Web API/Worker）**：`apps/api/wenyi_api/config.py:27-49` 从环境读 `DATABASE_URL`（默认 `postgresql://wenyi:wenyi@localhost:5432/wenyi`）与 `REDIS_URL`；`apps/api/wenyi_api/storage_pg.py:47` 的 `PostgresStorage` 用会话级 advisory lock（长流程/导出/拼装）与事务级 advisory lock（状态）；`db/schema.sql` 定义 `projects/chapters/segments/segment_revisions/glossary/term_conflicts/events/jobs/exports/...`，外键级联；集成测试需 `WENYI_TEST_DATABASE_URL`，无服务时 skip（Stage 2 后端审计；未运行）。
- **Redis / Arq（队列）**：`apps/api/wenyi_api/queue.py` 用 `arq.create_pool(RedisSettings.from_dsn(redis_url))`，进程级 `_pools` 字典按 URL 复用（无显式关闭）；`enqueue` 给任务参数附加 HMAC 签名字段（`wenyi_backend.workers.signing.sign_task`，worker 侧验签）；两个队列：`wenyi:workflows` 与 `wenyi:exports`（`run_export` 进导出队列）；Stage 2 记录空 secret 可签名（TD-01 范围）与池不关闭（TD-36），此处只索引。
- **SQLite**：Core 的 `storage/sqlite.py` 是 Desktop 项目适配器（每项目一个 `state.sqlite3`，WAL、`synchronous=FULL`、事务内 `SAVEPOINT`；打开连接执行 `PRAGMA quick_check`）；CLI 的 `FileStorage` 用文件 JSON + 惰性 `GlossaryStore` SQLite 术语库；Desktop 另有目录库（项目/任务/导出/设置/凭据记录）；本阶段未修改/未运行。
- **OS keyring（Desktop）**：`local_credentials.system_keyring()`（`local_credentials.py:46-75`）只接受 `keyring.backends.macOS/Windows/SecretService/kwallet`（支持 chainer 内嵌）且 `priority>0`，探测异常只记 debug 并返回 `None`；`CredentialStore`（L78-133）在目录库保存元数据，`vault` 不可用时手动密钥退回进程内 `_session`（不落盘）；Desktop 后端通过 loopback token 保护的 `GET /desktop/credentials/{connection}/secret` 回显手动密钥（`routers/credentials.py:66-79`；Stage 2 TD-27 提示该接口扩大了凭据暴露面）。
- **WebView（Tauri 2）**：`apps/desktop/Cargo.toml:15-61` 使用 `tauri 2`（tray-icon）、`tauri-plugin-updater 2`、`cap-std 4`、`rfd`、Windows `native-tls`/WinRT、macOS `objc2-web-kit`、Linux `gtk/webkit2gtk`；`tauri.conf.json` 固定 CSP（`script-src 'self'`，`connect-src` 含 `127.0.0.1:*` 与 `ws://127.0.0.1:*`，`frame-src 'none'`）、`frontendDist: frontend/dist`、`minimumSystemVersion: 10.14`、`bundle.active=false`（打包由 `tauri.bundle.conf.json` 覆盖）；`main.rs:437-438` 只允许受信 URL 导航并拒绝新窗口；loopback token 在就绪后注入页面（`main.rs:71`）；前端目标为 Safari 15.4/WebKitGTK 2.36 而 `minimumSystemVersion` 为 10.14，构成已知基线冲突（Stage 2 TD-33；`CONFLICTING`，未验证实际 WebView 行为）。
- **Playwright**：Web（`apps/web/playwright.config.ts`，端口 4173）与 Desktop 前端（`apps/desktop/frontend/playwright.config.ts`，端口 4174）各自启动本地 Vite；CI 下 `retries: 1`、本地 0，`workers` 可被 `PLAYWRIGHT_WORKERS` 覆盖；E2E 用 mock/隔离后端，不触发真实模型、MinerU 或 bridge（静态读取配置；未执行）。
---

## 6. 关键调用链速查

```text
EPUB 导入:  read_epub → _epub_native.ingest → Document(JSON) → Pydantic
EPUB 导出:  BookExport.write → assemble → epub_native.options(JSON) → _epub_native.export → publish_target
HTML 兼容:  _annotate_html ─(None)─► _annotate_html_compat → html_translation_targets(html_regions)
            _render_segments_html ─(None)─► _render_segments_dom → _replace_block_content
PDF MinerU: read_pdf → extract_pdf → MinerUApi → mineru_epub → write_epub(generate) → read_epub → 缓存 converted.epub
PDF 双语:   _assemble_pdf → fillback_from_store → client.fillback(publish_target)
            → pdf_spread_source → pdf_write_spreads(native) 或 Some(reason) → pypdf _write_spreads
Desktop 更新: desktop_update_* → updates.rs → 引擎 prepare/backup-plan → migration::snapshot_sources
            → Tauri updater install(签名校验) → 下次启动 Python check/finish_upgrade_startup
Desktop 插件: enable/update → _install(read_manifest/download/unpack) → guard.prepare
            → _stop_service → _start(exec) → /health → _select_installation → /fillback(默认 URL 走插件连接)
```

---

## 7. 务实边界、已知问题与未验证假设
**已核实（`VERIFIED`，源码直接可见）**
- 原生扩展是构建期必需；没有运行时关闭开关；EPUB/DOCX/FB2/TXT/编辑没有 Python 回退；HTML/PDF 的回退是按输入或"decline"触发的整段替代实现。
- 原生调用在主要入口持全局 `Mutex`；`PdfInspection` 等长操作会释放 GIL 但独占准入；`export.rs` 将全部被改写的资源读入/渲染在内存后统一重写 ZIP。
- MinerU 协议与限制：`MINERU_API_KEY`/resolver、`model_version="vlm"`、200 页分块、600s 默认等待、3 次瞬态重试、脱敏日志；派生 EPUB 只按源哈希缓存，不自动修复。
- BabelDOC bridge 只走 HTTP；会话身份在 manifest 中；缓存存在两种布局；双语拼版原生失败静默回落 pypdf 且仅 debug 日志。
- 更新与插件默认仓库均为 `BigDawnGhost` 上游；updater 产物有 Tauri 签名校验，而插件清单只有 HTTPS + SHA-256、无签名/固定公钥/防回滚；旧插件安装、下载缓存和 sessions 不自动清理。
- OS keyring 仅白名单后端，失败退化为会话内存；凭据 reveal 路由存在且有 token 校验。
**推断（`INFERRED`，未运行复现）**
- 全局互斥 + 全量内存驻留会使同进程并发导出/导入串行化并放大峰值内存（TD-18）。
- 旧插件目录、`downloads/*.zip`、`sessions/` 长期增长占用磁盘；具体规模取决于用户更新次数（`UNKNOWN`）。
- 更新与插件对上游仓库的默认依赖，使个人构建在未设 `WENYI_UPDATE_REPO`、无自定义清单源时仍信任上游；如上游账号/发布链被攻破，可导致代码在用户权限下执行（TD-05/TD-06）。
- pypdf/BeautifulSoup 兼容路径与原生路径的输出可能在少数边界（属性顺序、空白折叠、异常徽标）不完全一致；现有 `test_pdf_bilingual_parity.py`、`test_html_paired_native.py` 等只是示例性断言，本阶段未执行或穷举。
**未知/未验证（`UNKNOWN`）**
- 真实 MinerU v4 服务、真实 BabelDOC bridge 各版本的能力头/错误文案是否与客户端假设一致。
- 真实 Tauri updater 在无签名 secrets 的个人仓库构建下的行为（仅静态读取工作流条件）。
- 本机 Rust toolchain/链接器能否一次构建成功；`cargo`/`cargo test`、`pytest`、`pnpm` 均未执行。
- 插件二进制自身的沙箱/权限模型（独立仓库，未审计）；`sessions/` 的大小上限与清理责任未在本仓库代码中体现。
**原则建议**：把这些依赖当作**有明确失败契约的边界**维护：MinerU 的协议/Content List 版本、bridge 的 URL/能力头/会话语义、updater 清单格式、插件清单字段都是兼容性表面；升级任何一方都需要同步更新对应客户端校验与 fake 测试（不调用真实服务）。所有"未运行"的结论在实施前应以最小 fake 用例确认。
---

## 8. 交叉引用
- [项目总览](../architecture/PROJECT_OVERVIEW.md)
- [模块地图](../architecture/MODULE_MAP.md)
- [前端架构](../frontend/FRONTEND_ARCHITECTURE.md)
- [Stage 2 架构审计](../../reports/stage2/architecture-audit.md)
- [技术债清单](../../reports/stage2/technical-debt-inventory.md)
- [GitHub 独立化审计](../../reports/stage2/github-independence-audit.md)
- [移除提案](../../planning/removal-proposals/REMOVAL_PROPOSALS.md)
- [扩展提案](../../planning/feature-proposals/EXTENSION_PROPOSALS.md)
- 维护资料库约定：[maintenance/README.md](../../README.md)
