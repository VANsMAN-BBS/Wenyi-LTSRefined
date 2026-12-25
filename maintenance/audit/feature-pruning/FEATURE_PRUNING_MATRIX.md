# 功能裁剪矩阵（FEATURE_PRUNING_MATRIX）

> 状态：Stage 4 技术规划文档（静态源码调查；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；裁剪/隔离结论均为 `PROPOSED`（未获批准）

本文件逐项评估“面向 EPUB 长篇翻译的个人版”下各功能/模块的去留与隔离方式。所有 `KEEP / REMOVE / REPLACE / ISOLATE / DEFER` 均为 **`PROPOSED`，不是批准**；`REMOVE` 只表示“有资格进入删除评审”，任何删除都必须经过用户决策、源码交叉核查、测试迁移与独立 PR。产品级边界图见 [EPUB_FOCUSED_PRODUCT_ARCHITECTURE](EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md)，依赖影响见 [DEPENDENCY_REMOVAL_IMPACT](DEPENDENCY_REMOVAL_IMPACT.md)，隔离方案见 [OPTIONAL_COMPONENT_ISOLATION](OPTIONAL_COMPONENT_ISOLATION.md)。相关并行决策采用 `ADR-S4-05`（PDF）、`ADR-S4-06`（BabelDOC）、`ADR-S4-07`（SDK）、`ADR-S4-08`（非 EPUB 格式）与 `ADR-S4-11`（Provider）编号，均为 `CONDITIONAL_PROPOSED` 或 `PROPOSED`，见 [ARCHITECTURE_DECISION_RECORDS](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)。

## 1. 分类与证据口径

| 分类 | 含义（PROPOSED） |
| --- | --- |
| **KEEP** | 属于 EPUB 聚焦核心或共享地基，保留；可做内部重构但不裁掉 |
| **REMOVE** | 删除候选：仅限无生产引用/低风险/需先迁移断言的项目；本阶段不删 |
| **REPLACE** | 保留能力但替换其边界/导入边/来源/默认值（如急切导入改懒加载、静态列表改能力清单） |
| **ISOLATE** | 保留为可选组件：不进入默认核心安装/导入/界面路径，按能力发现与独立测试门禁启用 |
| **DEFER** | 去留未决，维持现状并降低耦合；等待用户决策（PD-xx）后再定 |

- `VERIFIED`：本阶段直接读取的源码导入、manifest、配置、注册表、打包脚本行；`INFERRED`：静态推导（未运行/未构建/未复现）；`UNKNOWN`：需运行或需用户信息。行号为近似值，定位以“路径+符号”为准。
- 删除/隔离前必须同时核查四类间接使用：① `wenyi_core/__init__.py` 公开名称表（`__all__:74`、`_EXPORTS:138`）与 SDK 文档；② `llm/registry.py:113`、`llm/operations.py`、`i18n/policy/registry.py`、`pipeline/customization.py` 的注册表/动态导入；③ `packages/core/tests/test_architecture_boundaries.py` 的允许列表与架构测试；④ 打包/发布脚本（`scripts/dev/desktop_sidecar.py:27 EXCLUDED_MODULES`、`.github/workflows/build.yml:99-117` 的 `--collect-all/--collect-data`、`scripts/release/check_backend_packages.py:20 PROFILES`）。纯检索“谁 import 了模块名”不足以支撑删除。

## 2. 总览

| ID | 功能/组件 | 分类（PROPOSED） | EPUB 核心影响 | 证据 |
| --- | --- | --- | --- | --- |
| F-01 | PDF 摄取（MinerU API） | ISOLATE / DEFER | 无（独立格式分支） | `VERIFIED` 源码 + `INFERRED` 影响 |
| F-02 | PDF 导出/BabelDOC bridge/拼版 | ISOLATE / DEFER | 无（仅 `pdf` 输出与 BabelDOC 状态） | `VERIFIED` |
| F-03 | BabelDOC Desktop 插件 | ISOLATE / DEFER | 无（仅启用插件时提供 bridge） | `VERIFIED` |
| F-04 | DOCX 输入/输出 | ISOLATE / DEFER | 无（共享 Rust 工具链但不共享输出逻辑） | `VERIFIED` |
| F-05 | FB2 输入 | ISOLATE / DEFER | 无 | `VERIFIED` |
| F-06 | TXT/Markdown 输入输出 | ISOLATE / DEFER | 无 | `VERIFIED` |
| F-07 | HTML 输入输出与兼容渲染 | ISOLATE / DEFER | 间接（共享 `markup`、`html` 原生几何） | `VERIFIED` |
| F-08 | 富编辑工作区（精修/修订历史/发布） | ISOLATE / DEFER | 可选增强；不阻塞翻译→导出 | `VERIFIED` |
| F-09 | Review（全书审校） | ISOLATE | 可选质量阶段（默认值待定） | `VERIFIED` |
| F-10 | Autofix（审校修订发布） | ISOLATE | 可选；依赖 Review | `VERIFIED` |
| F-11 | Anki 牌组导出 | ISOLATE / DEFER | 无（术语库附加导出） | `VERIFIED` |
| F-12 | `wenyi_backend` 共享 HTTP 契约 | KEEP（若保留任一 GUI）/ ISOLATE Web-only 路由 | 无（Desktop 依赖它） | `VERIFIED` |
| F-13 | Web 部署栈（API/worker/PG/Redis/Arq/Compose） | ISOLATE / DEFER | 无（独立部署档） | `VERIFIED` |
| F-14 | Desktop 宿主与打包（Tauri + PyInstaller） | KEEP（若 Desktop 为主）/ DEFER | 视主界面而定 | `VERIFIED` |
| F-15 | Desktop 凭据/通知/诊断 | KEEP（凭据）/ ISOLATE（通知、诊断） | 无（宿主体验） | `VERIFIED` |
| F-16 | 共享 UI 与两套前端入口 | KEEP；死依赖 REMOVE 候选；双 i18n REPLACE | 提供人工操作界面 | `VERIFIED` |
| F-17 | CLI 命令面 | KEEP；PDF 命令条件化 REPLACE | 批处理/脚本主入口候选 | `VERIFIED` |
| F-18 | Python SDK / 公开引擎 API | KEEP | 外部编排入口（与核心同包） | `VERIFIED` |
| F-19 | Provider 适配器集合 | 抽象 KEEP；适配器 KEEP / ISOLATE | 必需能力；范围待 PD-08 | `VERIFIED` |
| F-20 | Desktop 更新器与插件分发渠道 | REPLACE / ISOLATE | 无（供应链与发布面） | `VERIFIED` |
| F-21 | 旧 Python EPUB 死模块 | REMOVE（候选） | 无（生产走 Rust） | `VERIFIED` |
| F-22 | 配置别名/旧缓存布局等兼容面 | DEFER / REPLACE | 低（旧配置/缓存可读性） | `VERIFIED` |
| F-23 | 多语言规则与任务模板（i18n） | KEEP | 高（语言能力与缓存身份） | `VERIFIED` |
| F-24 | 术语库核心（含抽取/笔记/冲突） | KEEP；独立形态待定 | 高 | `VERIFIED` |
| F-25 | 风格/摘要/理解上下文 | KEEP | 高 | `VERIFIED` |
| F-26 | 上游治理文件与默认值 | REPLACE | 无直接运行影响 | `VERIFIED` |

## 3. 逐项明细

### F-01 PDF 摄取（MinerU）

- **功能/实际责任**：`.pdf` 输入经 MinerU Precision API v4 转成派生 EPUB（200 页分块、预签名上传、轮询、Content List V2 渲染为 MathML/表格），再按 EPUB 解析并缓存 `converted.epub`。
- **源码位置**：`formats/ingest/segmenter.py:88-110`、`pdf_reader.py:53-141`、`mineru_api.py:367 extract_pdf`、`mineru_epub.py`、`config.py:209-210`（`pdf_backend="mineru"`）；Rust `rust/src/pdf/{chunks,inspect}.rs`。
- **依赖**：Python `pypdf`（`mineru_api.py:15` 顶部）、`latex2mathml`、`markdown-it-py`、`mdit-py-plugins`（`mineru_epub.py:20-22` 顶部）、`bs4`（共享）、`httpx`（共享）；Rust `lopdf`（仅 `pdf/*`）；环境 `MINERU_API_KEY`/resolver；外网 `https://mineru.net/api/v4`；缓存目录 `files/source_hash.py:23-27`。
- **EPUB 影响**：无。仅当输入为 `.pdf`；EPUB 状态、提示词、缓存身份不经过 MinerU。
- **分类**：`ISOLATE / DEFER`（PD-01）。
- **预期收益**：默认安装不再需要 PDF 解析链与凭证配置，降低外部服务/隐私面与安装依赖复杂度（收益定性，大小 `需测量`）。
- **移除风险**：`.pdf` 导入直接失败；已缓存 `mineru_epub_sha256` 项目失去重新解析路径；`documents.py`/`writer.py` 对 PDF 的导入边与 `models/document.py` 的 MinerU 常量需要同步处理。
- **替代/备选**：改为可选组件（额外安装包或 extras）+ 懒加载；未安装时在 `/capabilities` 与 CLI 帮助中不列出 `pdf`，错误信息给出安装指引，而不是 `ImportError`。
- **验收测试**：默认安装下 `load_document("x.pdf")` 与 `read`/`write` PDF 返回明确“未安装 PDF 支持”错误，且导入 `wenyi_core` 不加载 `pypdf`/`mineru_*`；安装可选组件后原有 MinerU fake 测试（`test_mineru_*`、`test_pdf_support.py`）通过；EPUB 黄金路径不变。
- **证据/置信度**：`VERIFIED`（导入/配置/源码）；收益与包体变化 `UNKNOWN`（需测量）。

### F-02 PDF 导出、BabelDOC bridge 与双语拼版

- **功能/实际责任**：BabelDOC PDF 读取（章节按书签分桶、段落元数据）、fillback 回填、双语 spread 拼版（原生优先，拒绝时 pypdf 回退）、链接重映射；缓存双布局；`PdfBridge` 作为公开 SDK 设置。
- **源码位置**：`formats/pdf_bridge/{client,connection,settings}.py`、`formats/ingest/pdf_babeldoc.py:392/410`、`formats/assemble/pdf_writer.py:84`、`pdf_links.py`；Rust `rust/src/pdf/{mod,flat,links,geometry}.rs`；`formats/documents.py:30,35-36`（导入时即加载）；`formats/assemble/writer.py:32`（导入 `pdf_writer`）。
- **依赖**：Python `httpx`（共享）、`pypdf`（`pdf_writer.py:10-11`、`pdf_links.py:8-9` 顶部；`pdf_babeldoc._pypdf` 懒加载）；Rust `lopdf`（`pdf/*`）；外部 HTTP bridge（`babeldoc_bridge_url` 默认 `http://127.0.0.1:8765`）与会话目录；无 `babeldoc`/`pdf2zh` Python 包（许可证边界）。
- **EPUB 影响**：无功能影响，但当前导入时耦合会污染 EPUB 路径（`documents.py` 是 SDK `read/write` 入口，`writer.py` 是 EPUB 导出入口）。
- **分类**：`ISOLATE / DEFER`（PD-02）；其中“去除导入时急切依赖”属 `REPLACE`。
- **预期收益**：去除非 EPUB 导入副作用；允许用户不带 PDF bridge/插件运行；降低供应链面（插件另见 F-03/F-20）。
- **移除风险**：`PdfBridge` 在公开 `__all__`/`_EXPORTS`；SDK `read/write` 对 PDF 的识别；`backend/context.py`、`workers/tasks.py`、`desktop/workflow_child.py` 引用 `BridgeResolver`/`use_bridge_connection`；TD-16 双缓存布局与 BabelDOC 项目可读性。
- **替代/备选**：保留 HTTP bridge（许可证与进程隔离要求不并入主仓）；把 `pdf_babeldoc`/`pdf_bridge` 改为按扩展名/配置懒加载；bridge 不可用时只影响 PDF 相关操作并给出可操作错误。
- **验收测试**：导入 `wenyi_core.formats.documents` 与 `formats.assemble.writer` 后 `sys.modules` 不含 `pypdf`、`pypdf.*`、`formats.pdf_bridge.*`、`formats.ingest.pdf_babeldoc`；EPUB 读写回归通过；安装可选 PDF 组件后 `test_babeldoc_bridge_client.py`、`test_pdf_bilingual*.py` 等通过；许可证检查（无 AGPL 包进入 Core 依赖）。
- **证据/置信度**：`VERIFIED`（源码/导入/manifest）；`sys.modules` 断言为 `INFERRED` 需实际运行。

### F-03 BabelDOC Desktop 插件

- **功能/实际责任**：从 GitHub Release 下载未签名清单与压缩包、SHA-256 校验、解压到随机目录、启动独立 bridge 子进程、健康检查、启停/更新/回滚；提供 loopback 连接（随机 token）。
- **源码位置**：`apps/desktop/backend/wenyi_desktop/babeldoc_plugin.py:77`、`plugin_packages.py:19-20`、`routers/babeldoc_plugin.py`；前端 `apps/desktop/frontend/src/BabeldocPlugin.tsx`；配置 `paths.py:72`。
- **依赖**：Python `httpx`、标准库 `zipfile/subprocess`、`fastapi`（路由，随 backend）；外部仓库 `https://github.com/BigDawnGhost/wenyi-babeldoc-bridge` 与 `releases/latest/download/desktop-plugin.json`；磁盘 `runtime/plugins/babeldoc/{plugin.json,downloads,installed,sessions}`（无自动清理）。
- **EPUB 影响**：无；插件未启用时默认 `babeldoc_bridge_url` 直连仍可用，仅 PDF BabelDOC 路径需要。
- **分类**：`ISOLATE / DEFER`（随 PD-02；若保留先做 TD-05 信任加固）。
- **预期收益**：去掉一项“下载即执行”的供应链面与自动更新后台复杂度；不改变 EPUB 主流程。
- **移除风险**：Desktop 中依赖默认 bridge 的 PDF BabelDOC 用户需要手动运行 bridge；`BabeldocPlugin.connection` 的前端/路由/测试需一起移除或禁用；对上游仓库的硬编码引用消失。
- **替代/备选**：保留为“可选安装/手动配置的自定义 bridge URL”；或按 TD-05 加清单签名/固定版本/防回滚后再保留。
- **验收测试**：禁用插件状态仅执行 PDF 时返回 `BabeldocBridgeError` 可操作提示；EPUB 创建/翻译/导出不触发插件下载与子进程；若保留，测试覆盖签名失败、版本回滚拒绝、旧目录清理不破坏回滚。
- **证据/置信度**：`VERIFIED`（源码/TD-05）；用户使用比例 `UNKNOWN`。

### F-04 DOCX 输入/输出

- **功能/实际责任**：读取 DOCX 段落/标题/列表/表格/图片引用与样式元数据；导出简化 DOCX（固定 `styles.xml`/Letter，图片由 Python 事后追加到正文末，不输出页眉页脚/脚注/批注/超链接）。
- **源码位置**：`formats/ingest/docx_reader.py`、`formats/assemble/docx_writer.py`、`formats/markup/docx_styles.py`、`pipeline/annotate/docx_styles.py`；Rust `rust/src/docx/{mod,opc,ingest,export,project,properties}.rs`；`formats/ingest/segmenter.py:111-113`；`formats/assemble/writer.py:175-181`。
- **依赖**：Rust `quick-xml`、`roxmltree`、`zip`、`regex`、`encoding_rs`、`percent-encoding`（Rust 侧全部为共享或 DOCX 特定）；Python 无独立 DOCX 运行时包（`python-docx` 仅在根 `pyproject.toml` dev group 用于测试夹具）。
- **EPUB 影响**：无；共享 Rust `zip/quick-xml/roxmltree` 不因删 DOCX 而移除；`pipeline/annotate` 对 DOCX 样式对齐的阶段分支可条件化。
- **分类**：`ISOLATE / DEFER`（PD-06；TD-08 保真债先记录边界）。
- **预期收益**：减少输出契约维护面（DOCX 样式/媒体后处理规则多）和误导性“DOCX 支持”预期；不减少默认 Python 依赖。
- **移除风险**：`.docx` 输入/导出失败；已保存的 DOCX 项目与样式对齐状态不可续跑；原生 `rust/src/docx/*` 不删也会变成未用死代码（需 feature 化或保留声明）；需要同步 UI 能力清单与 CLI 帮助。
- **替代/备选**：保留为可选格式适配器；或长期只保留“DOCX 输入（保留文本/标题/列表/表格）+ 简化输出”并公开限制；不建议在改进入口前删除。
- **验收测试**：若隔离：默认安装下 `.docx` 返回明确未安装/不支持错误、`/capabilities.input_formats` 不含 `docx`；安装可选组件后 `test_docx*.py`、`scripts/release/smoke_document_formats.py` 通过；EPUB 导出字节不变。
- **证据/置信度**：`VERIFIED`（源码/TD-08）；删除后用户流向 `UNKNOWN`。

### F-05 FB2 输入

- **功能/实际责任**：解析 FictionBook XML（编码探测、标题/正文/二进制资源）为统一 `Document`；仅输入，无 FB2 输出。
- **源码位置**：`formats/ingest/fb2_reader.py`；Rust `rust/src/fb2.rs`；`formats/ingest/segmenter.py:85-86`；`documents.py` 的 `peek_fb2_title` 引用。
- **依赖**：Rust `roxmltree`、`encoding_rs`（与 EPUB/DOCX 共享 crate 依赖）；Python 侧标准库 + `_epub_native.parse_fb2`。
- **EPUB 影响**：无；但 FB2 的 XML/编码原生代码与 EPUB 同处一个扩展，移除 Python 适配不会缩小原生扩展。
- **分类**：`ISOLATE / DEFER`。
- **预期收益**：小幅减少格式清单与回归面；依赖面几乎不变。
- **移除风险**：`.fb2` 输入失败；`peek_fb2_title` 与 `documents.py` 的格式嗅探分支需协调；已缓存状态不可恢复。
- **替代/备选**：留在可选格式集合；或保留 Python 适配但不在默认能力清单中宣传。
- **验收测试**：能力清单与 `load_document` 行为一致；可选组件安装后 `test_fb2*` 相关测试通过；默认安装导入 `wenyi_core` 不触发格式解析。
- **证据/置信度**：`VERIFIED`（源码）；收益 `需测量`（预计很小）。

### F-06 TXT / Markdown 输入输出

- **功能/实际责任**：TXT/Markdown 解码、分段（标题/空行/段落）与导出（单语/双语、标题层级）。
- **源码位置**：`formats/ingest/text_reader.py`、`encoding.py`；`formats/assemble/text_writer.py`；Rust `rust/src/text.rs`（`parse_text`/`write_text`）；`formats/ingest/segmenter.py:83-84`；`formats/assemble/writer.py:142-166`。
- **依赖**：Python 标准库 + `_epub_native`；无额外第三方包；Markdown 渲染用 `markdown-it-py` 仅出现在 MinerU 渲染（不在 TXT/MD 输出）。
- **EPUB 影响**：无；TXT/MD 走同一 `Document`/`Segment` 契约与存储层，删除不影响 EPUB。
- **分类**：`ISOLATE / DEFER`（低成本格式，优先级低）。
- **预期收益**：减少格式面与 UI 格式选择（小）；真正收益主要是概念清晰。
- **移除风险**：低；影响 CLI/Desktop/Web 的格式列表、`_OUT_EXT`/默认格式规则与现有 TXT/MD 状态。
- **替代/备选**：默认保留为可选轻量入口；如需最小产品面，可只在 CLI 保留 TXT/MD。
- **验收测试**：能力清单驱动 UI/CLI；TXT/MD 单语/双语导出黄金用例；EPUB 输出不受影响。
- **证据/置信度**：`VERIFIED`（源码）；依赖变化 `INFERRED`（几乎为零）。

### F-07 HTML 输入输出与兼容渲染

- **功能/实际责任**：网页 HTML 摄取（原生规范子集 + BeautifulSoup 兼容路径、受保护子树、空白/属性语义）；导出 HTML/双语 HTML、资源内联；`html_*` 原生呈现/回填同样被 EPUB 内 XHTML 处理复用。
- **源码位置**：`formats/ingest/html_reader.py:165-303`（兼容路径）、`formats/assemble/html_{writer,renderer,inline,bilingual,resources,source}.py`、`formats/markup/{html,segments,anchors,annotations,epub_dom}.py`；Rust `rust/src/html.rs`、`rust/src/html/{ingest,paired}.rs`、`rust/src/epub/html.rs`。
- **依赖**：Python `beautifulsoup4`（大量共享；EPUB `epub_dom` 回退与 `markup/*` 也使用）、`lxml`（manifest 声明；本阶段在 live 代码中未见直接 `import lxml`，仅死模块 `epub_navigation.py` 用 `"xml"` parser——实际是否需要 `lxml` 为 `UNKNOWN`，删除前必须用测试/bs4 行为核实）；Rust `html5ever`（EPUB tokenizer/DOM 也依赖）。
- **EPUB 影响**：**间接且重要**：名称含 HTML 的共享标记/兼容层支撑 EPUB 注释、对象、锚点与模板导出；只能隔离“网页 HTML 输入/导出”入口，不能删除 `formats/markup/*`。
- **分类**：`ISOLATE / DEFER`（网页 HTML 功能）；共享层 `KEEP`。
- **预期收益**：缩小对外承诺的格式面；不减少 `bs4`/`html5ever` 等共享依赖。
- **移除风险**：非规范网页 HTML 将无法导出（Stage 3 C-01 已判定“现在不做”）；可能误删被 EPUB 复用的 `html_source`/`html_resources`/`markup/html.py`。
- **替代/备选**：把“网页 HTML 输入/输出”作为可选格式；共享标记层保留在核心并继续由 EPUB 测试覆盖；不以文件前缀 `html` 判断去留。
- **验收测试**：EPUB 注释/对象/锚点/模板导出黄金测试独立于 HTML 格式开关；关闭 HTML 适配后 EPUB 路径不导入 `html_reader`/`html_writer`；`test_html_*` 仅在可选组件测试中运行。
- **证据/置信度**：`VERIFIED`（源码/导入）；`lxml` 实际用途与收益 `UNKNOWN`。

### F-08 富编辑工作区（精修、修订历史、恢复/发布）

- **功能/实际责任**：内容寻址 `Book` 快照、修订追加/恢复、三方合并发布、approval digest、独立 `Epub` inspect/patch/compare/render、逐段人工编辑与历史。
- **源码位置**：`editing/{workspace,book,snapshot,operations,publication,source,epub,models,review,execution,query,mapping}.py`；`storage/workspace.py`；backend `routers/chapters.py`（`updates`/`title`）、`routers/review.py:133-188`（逐段编辑/历史）；UI `features/proofreading/*`、`features/contents/*`。
- **依赖**：`regex`（`editing/mapping.py:12`，也用于 `text/editor.py` 共享）；`_epub_native.epub::edit`（Rust `rust/src/epub/edit/*`）；Storage artifacts/锁；`editing/book.py` 引用 pipeline 定位函数（已知边界偏差）。
- **EPUB 影响**：EPUB 原生编辑原语属于 EPUB 能力；但“翻译→导出”主路径不依赖工作区。工作区是人工精修与版本恢复的可选层。
- **分类**：`ISOLATE / DEFER`（保留原生 `Epub` 与工作区代码，默认 UI 入口/维护优先级可后置）。
- **预期收益**：减少必须长期维护的持久化状态机与 UI 面；降低 TD-19（历史线性增长）、TD-12（工作区/Review 路径）风险面。**不是**靠删除编辑能力减文件。
- **移除风险**：高。人工编辑、修订历史、Review 人工改译历史、EPUB 独立编辑 SDK 都依赖；删除会破坏已有用户数据与公开 `Epub`/`BookWorkspace`。
- **替代/备选**：保留为核心可选层；原生 `Epub`/`BookWorkspace` 继续作为 SDK 公开面；本阶段只做“是否默认暴露/默认流程”决策，不做删除。
- **验收测试**：若收窄入口：EPUB 翻译→导出回归；`test_editing*`/`test_book_workspace*`/`test_review*.py` 中工作区用例按可选层运行；公开 `Epub` API 文档与签名测试仍通过。
- **证据/置信度**：`VERIFIED`（源码/路由）；默认流程取舍 `UNKNOWN`（产品）。

### F-09 Review（全书审校）

- **功能/实际责任**：翻译完成后按轮次/块扫描全书（影子 target overlay）、证据工具、冲突仲裁、fixer 建议，输出 `reviews/<id>/result.json`/事件/用量；不直接改正式译文。
- **源码位置**：`pipeline/review/{review_workflow,review_rounds,review_chunks,review_checkpoint,review_results}.py`；`review/*`（`models,evidence,run_store,conflicts,contracts,presentation`）；`steps/agents/review_*.py`；`config.py:157-206`；UI `features/review/*`；backend `routers/review.py`。
- **依赖**：内部步骤/LLM 路由（模型调用）；`review_output_retries`、`review_concurrency`、`review_agent_*` 等配置；`review_*` 任务模板；Storage artifacts；无额外第三方包；`ReviewRunStore` 使用文件路径/`FileArtifacts` 默认（TD-12）。
- **EPUB 影响**：翻译与导出不依赖 Review；但默认 `review: true`（`config.py:157`）使常规流程多出模型调用与 UI 页面。
- **分类**：`ISOLATE`（保留；默认开关与入口由 PD-05 决定）。
- **预期收益**：若默认关闭/模块化，可降低默认模型成本与流程时长（成本节省 `需测量`）、减少必须维护的 UI/任务状态；不影响翻译正确性。
- **移除风险**：高：TD-26 恢复语义、Review 结果/历史项目、`--no-review`/`review` 命令、`review_output_retries` 等配置与模板缓存身份；删除有数据兼容问题。
- **替代/备选**：保留为可选质量阶段（配置/安装/UI 层隔离）；不改 Review 算法、影子状态与发布不变量。
- **验收测试**：关闭 Review 时翻译→导出路径不加载 Review 模块、不请求 review operation；开启时原 Review 测试通过；旧 Review 产物/历史仍可读。
- **证据/置信度**：`VERIFIED`（源码/配置）；成本与用户价值 `UNKNOWN`。

### F-10 Autofix（审校修订发布）

- **功能/实际责任**：在 Review 结果基础上生成/验证修复候选，先写 `autofix/index.json`（before/target hash），再逐章校验后写正式 `target`；可恢复；不改 manifest/术语库。
- **源码位置**：`pipeline/autofix/{review_autofix,autofix_candidates,autofix_plan,autofix_verification,autofix_publish}.py`；`review/autofix_models.py`；`config.py:207`（`review_autofix` 默认 `true`）；backend `routers/review.py:35-38`；UI Review 页面。
- **依赖**：Review 影子结果与证据、`GlossaryStore`（只读术语快照）、LLM 路由、Storage artifacts、`autofix.*` 任务模板；无额外第三方包。
- **EPUB 影响**：无直接依赖；默认开启会改写正式 target（用户可见行为）。
- **分类**：`ISOLATE`（随 Review；不删除发布索引与恢复不变量）。
- **预期收益**：可单独关闭默认写回，降低意外覆盖正式译文的面；减少 UI/配置分支。
- **移除风险**：高：已发布 autofix 索引/恢复记录；与 Review 共用 fixer/证据代码（TD-30 重复）；删除会让既有 Review 建议无法发布。
- **替代/备选**：保持独立阶段；默认关闭需 PD-05；与 Review 一起作为可选组件启用。
- **验收测试**：`review_autofix=false` 时正式 target 不被修改、仍产出建议；开启时 `test_review_autofix*`/`test_autofix*` 通过；中断恢复不重复写回。
- **证据/置信度**：`VERIFIED`（源码/配置）。

### F-11 Anki 牌组导出

- **功能/实际责任**：把术语库导出为自包含 `.apkg`（旧 schema-11 兼容，sqlite3 + zip 标准库）。
- **源码位置**：`glossary/anki.py:208 export_anki_glossary`；`packages/backend/wenyi_backend/routers/glossary.py:14,189-205`；UI `features/glossary/GlossaryActions.tsx:74`；CLI 未暴露。
- **依赖**：Python 标准库（`sqlite3`、`zipfile`、`tempfile`）；`routers/glossary.py` 在顶部导入（后端导入时即加载 `anki.py`）；无第三方包。
- **EPUB 影响**：无；术语库核心不依赖 Anki。
- **分类**：`ISOLATE / DEFER`（PD-09）。
- **预期收益**：移除一个导出端点/格式的维护面；依赖收益几乎为零。
- **移除风险**：低–中：使用 `.apkg` 的用户/自动化调用会 404；无持久状态；需保持术语导出 JSON 等其余接口。
- **替代/备选**：保留导出但把 `anki` 改为路由内懒加载并暴露 capability；或明确移出个人版。
- **验收测试**：若隔离：不导入 `glossary.anki` 时术语接口正常，调用 Anki 导出返回明确“未启用”；保留则 `.apkg` 解包结构测试继续通过。
- **证据/置信度**：`VERIFIED`（源码）；用户使用 `UNKNOWN`。

### F-12 `wenyi_backend` 共享 HTTP 契约

- **功能/实际责任**：共享 FastAPI 应用装配、路由、schema、任务用例、执行编排、worker 协议；同时被 Web（PG 适配）与 Desktop（SQLite 适配）使用。
- **源码位置**：`packages/backend/wenyi_backend/{application,context,errors,security,job_service,project_service,export_plan,routers/*,execution/*,workers/*}`；Windows 桌面同样依赖。
- **依赖**：`wenyi-core`、`fastapi>=0.115`、`python-multipart>=0.0.9`（`packages/backend/pyproject.toml:10-16`）；无 PG/Redis/keyring 导入（边界测试）。`python-multipart` 仅上传表单路由使用。
- **EPUB 影响**：若 Desktop 保留，则它仍是本地 API 层；删除会破坏 Desktop。与 Web 部署无关的“本地必需路由”（项目创建/上传/任务/章节/术语/导出）应保留。
- **分类**：`KEEP`（若保留 GUI）；Web-only 路由（metrics/全局设置/远端项目语义）`ISOLATE` 视 PD-04。
- **预期收益**：不裁剪该层（裁剪收益低、风险高）；可减少 Web-only 路由与依赖的暴露面（如按路由条件化 multipart）。
- **移除风险**：高：Desktop sidecar 依赖 `wenyi-backend`；共享契约漂移（`shared-schema`、Desktop hidden routes TD-29）。
- **替代/备选**：不拆包；通过平台端口/可选路由组合隔离 Web 专属能力（见 `OPTIONAL_COMPONENT_ISOLATION.md`）。
- **验收测试**：`packages/backend/tests/test_backend_boundaries.py`；Desktop backend 测试；`contract` CI job（OpenAPI 快照/TS 生成一致）。
- **证据/置信度**：`VERIFIED`（源码/manifest）。

### F-13 Web 部署栈（API、workers、PG、Redis、Arq、Compose）

- **功能/实际责任**：远端自托管服务：FastAPI API、Arq workflow/export workers、PostgreSQL 存储（14 表/迁移）、Redis 队列/遥测、导出保留清理、Docker/Compose/nginx 部署。
- **源码位置**：`apps/api/wenyi_api/{main,adapters,dal,storage_pg,queue,workers/*,db/*,export_retention,segment_history,telemetry,metrics}.py`；`packages/backend/wenyi_backend/workers/*`、`execution/process.py`；`deploy/docker-compose*.yml`、`docker/*`。
- **依赖**：`uvicorn[standard]`、`psycopg[binary]`、`psycopg-pool`、`arq`、`redis`（`apps/api/pyproject.toml:9-16`）；服务镜像 `postgres:16`、`redis:7-alpine`、Docker/nginx；环境 `DATABASE_URL`、`REDIS_URL`、`WENYI_API_TOKEN`；`DATA_DIR` 卷。Desktop sidecar 明确排除它们（`desktop_sidecar.py:27`）。
- **EPUB 影响**：无；CLI/Desktop 不依赖 PG/Redis/Arq。Web UI 的 EPUB 操作也走同一核心，只是状态适配不同。
- **分类**：`ISOLATE / DEFER`（PD-04；若不做远端可整体停维护，但不影响核心依赖）。
- **预期收益**：若确认不需要远端：停维 API/PG/Redis/Arq/Compose/CI 集成任务，减少安全暴露面（TD-01/04/11/14/36 等主要集中在 Web）与依赖升级面；对默认 CLI/Desktop 安装体积无影响（这些包不在其安装集，`check_backend_packages.py` PROFILES 已按 profile 隔离）。
- **移除风险**：中：会失去远程/多设备/浏览器访问；`apps/api` 与 `wenyi_backend` 的测试/CI/迁移历史与文档需归档；共享 backend 不可误删。
- **替代/备选**：保留为独立可选部署档（workspace 包 + Docker profile），核心默认不安装/不启动；或经 PD-04 决定后归档。
- **验收测试**：`check_backend_packages.py` 的 `cli`/`desktop`/`shared` profile 不安装 `wenyi_api/psycopg/arq/redis` 且导入冒烟通过；`web` profile 保留 PG/Redis 集成测试（缺服务跳过须如实记录）；Compose 配置默认不再公开暴露（TD-01 若仍保留）。
- **证据/置信度**：`VERIFIED`（manifest/脚本/compose）。

### F-14 Desktop 宿主与打包（Tauri Rust + Python sidecar）

- **功能/实际责任**：Tauri 2 原生窗口/托盘/单实例/安全 IPC、随机 loopback token、Python sidecar 启动（`WENYI_READY` 协议）、原生导出/拖放/窗口状态、PyInstaller onedir 打包、NSIS/DMG/AppImage 发布。
- **源码位置**：`apps/desktop/src/{main,process,instance,native_export,native_drop,window_state,...}.rs`、`apps/desktop/Cargo.toml`、`apps/desktop/tauri.conf.json`、`build.rs`；`apps/desktop/backend/wenyi_desktop/{desktop,main,local_backend,local_runtime,workflow_child}.py`；`scripts/dev/desktop_sidecar.py`；`.github/workflows/desktop.yml`。
- **依赖**：Rust `tauri 2`（tray-icon）、`reqwest 0.13`、`tauri-plugin-updater`、`cap-std/cap-fs-ext`、`rfd`、`semver`、`chrono`、`zip`、`sha2`、`same-file`、`windows-sys/windows/winreg`（Windows）、`objc2*/objc2-web-kit/objc2-user-notifications`（macOS）、`gtk/webkit2gtk/dbus`（Linux）；Python `uvicorn`、`wenyi-backend`、`keyring`；构建期 PyInstaller；前端 React 栈（见 F-16）。默认更新/插件源为上游（见 F-20）。
- **EPUB 影响**：若选 Desktop 为主界面，是 EPUB 项目的首要人工入口；否则可延后。
- **分类**：`KEEP`（若 PD-04 选 Desktop 为主）/ `DEFER`；不因“文件多”裁剪。
- **预期收益**：若不选 Desktop：可去掉 Tauri/PyInstaller/平台 FFI 的高维护面（体积/启动/平台兼容风险），但失去本地桌面 UX；这项收益仅在产品决策后成立。
- **移除风险**：高：单实例/文件锁/原生保存/CSP/WebView 兼容(CONFLICTING TD-33)、升级备份恢复（TD-07）、sidecar 打包校验（`verify_bundle`）。
- **替代/备选**：保留 Desktop 但把通知/更新/插件分阶段剥离（F-15/F-20）；或若 CLI 为主，Desktop 转为独立可选 app 不进入默认发布链。
- **验收测试**：若保持：离线 `desktop_sidecar.py` smoke（版本握手/诊断/TXT parse/关闭）与前端 typecheck/build/E2E；若停维：CLI 安装/打包 profile 独立通过，不再引用 Desktop 资产。
- **证据/置信度**：`VERIFIED`（manifest/脚本/源码）；平台实际打包与性能 `UNKNOWN`（未运行）。

### F-15 Desktop 凭据、通知与诊断

- **功能/实际责任**：`CredentialStore`（白名单 keyring 后端 + 会话内存回退、手动密钥三阶段提交、secret reveal 路由）；系统通知/提示；内容白名单诊断日志与导出。
- **源码位置**：`apps/desktop/backend/wenyi_desktop/local_credentials.py:46-133,223-241`、`routers/{credentials,external_credentials}.py`；`diagnostics.py`、`notices.py`；Rust `apps/desktop/src/{diagnostics,notifications/*}.rs`。
- **依赖**：Python `keyring>=25`；OS 凭据库（Windows Credential Manager/macOS Keychain/Secret Service）；Rust 平台通知 FFI（`windows` WinRT、`objc2-user-notifications`、Linux dbus）；Tauri/前端 `apps/desktop/frontend/src/{credentials,diagnostics,notifications,mineruCredentials}.ts`。
- **EPUB 影响**：凭据是 Desktop 配置 Provider 的必要宿主能力；通知/诊断非必需。
- **分类**：凭据 `KEEP`（仅 Desktop）；通知/诊断 `ISOLATE`；reveal 路由建议 `REPLACE/REMOVE` 候选（TD-27）。
- **预期收益**：去掉通知/诊断可减少平台 FFI 与前端提示状态机；收紧凭据回显可减小密钥暴露面。
- **移除风险**：通知/诊断低（只影响宿主提示与支持）；凭据高（无 keyring 时只能会话内存，重启丢失手动密钥）；reveal 删除需调整凭据表单 UX。
- **替代/备选**：通知可退化为应用内提示；诊断保留内容白名单本地日志；凭据改为“只写不回显 + 后端连通性测试”。
- **验收测试**：凭据：`test_desktop_credentials*`、无 token/错误 Origin/日志无明文哨兵；通知关闭不影响任务完成状态；诊断导出不含密钥/源文。
- **证据/置信度**：`VERIFIED`（源码/依赖）；平台行为未运行 `UNKNOWN`。

### F-16 共享 UI 与 Web/Desktop 两套前端入口

- **功能/实际责任**：`packages/ui` 提供全部页面/组件/路由/查询/WS/平台契约/i18n；`apps/web` 与 `apps/desktop/frontend` 仅提供平台适配与入口；`shared-schema` 提供离线生成的 API/Desktop TS 类型。
- **源码位置**：`packages/ui/src/**`（`App.tsx`、`routes/manifest.tsx`、`platform/contracts.ts`、`api/client.ts`、`features/*`）；`apps/web/src/{main,platform}.tsx`；`apps/desktop/frontend/src/*`（含独立 `i18n.ts`）；`packages/shared-schema/src/*`。
- **依赖**：React 19.3、react-router-dom 7、TanStack Query 5/Virtual、Radix（dialog/popper/select）、Tailwind 3、Sonner、`diff`、`lucide-react`、`clsx`、`tailwind-merge`、`class-variance-authority`；Desktop 另用 `react-markdown`、`remark-gfm`、`mdast-util-to-string`；**未使用**：`zod`、`react-hook-form`、`@hookform/resolvers`、`react-dropzone`（`packages/ui/package.json:24,37,38,42`；`packages/ui/src` 导入数为 0）；构建 Vite 8/Playwright 1.65/TS 5.9.3（根/UI）与 TS 7.0.2（apps）双版本。
- **EPUB 影响**：GUI 入口；若保留任一 GUI 则共享 UI 必须保留（合并/拆分两套入口会触碰平台边界与安全测试）。
- **分类**：共享 UI `KEEP`；四个未用依赖 `REMOVE`（候选，R-02）；重复 i18n/格式白名单 `REPLACE`（先统一来源再删旧副本）。
- **预期收益**：删除未用依赖可减少安装/锁文件/供应链面（体量 `需测量`）；统一 TS 版本可减少工具链分歧（R-03）；不影响 EPUB 行为。
- **移除风险**：未用依赖低（需确认 `.mjs`/测试/动态 import 后）；合并两套 UI 或移动 i18n 中–高（Desktop `i18n.ts` 含 `diagnostics.*`/`babeldoc.*` 专属文案，且打包裁剪不同）。
- **替代/备选**：先做未用依赖清理与 i18n key 一致性测试；是否保留 Web UI 跟随 PD-04（若不保留，删除 `apps/web` 入口及 E2E，而非拆共享 UI）。
- **验收测试**：`pnpm install --frozen-lockfile`、两端 `typecheck`/`build`、`pnpm test:frontend-boundaries`、各端受影响 Playwright；依赖删除后全仓再检索引用；`pnpm check:schema`。
- **证据/置信度**：`VERIFIED`（manifest/检索）；包体变化 `需测量`。

### F-17 CLI 命令面

- **功能/实际责任**：本地 CLI（`wenyi`）：`translate`、`prepare`、`review`、`assemble`、`parse`、`mineru-epub`、`glossary list/conflicts/resolve`、`models list/explain/check/ping/migrate-usage`、`status`/`inspect-run`/`language-policy`/`languages`/`info`；`.env` 仅补缺（`env_file.py` 由 `commands/context.py` 调用，不是独立命令）。
- **源码位置**：`packages/cli/wenyi_cli/{main,cli,env_file,model_commands}.py`、`commands/{bootstrap,workflows,inspection,glossary,progress,validation,run_report,machine_output,presentation,context,error_pointer,logging_config}.py`；PyInstaller 构建 `.github/workflows/build.yml:99-117`。
- **依赖**：`typer>=0.12`、`rich>=13.7`、`python-dotenv>=1.0`（`packages/cli/pyproject.toml` 元数据钩子）；`wenyi-core` 全部依赖；CLI 二进制显式 `--collect-all bs4/lxml/openai/pydantic/yaml/wenyi_core/tiktoken/google.genai/latex2mathml`。
- **EPUB 影响**：CLI 是 EPUB 批处理/无头主入口候选；`translate`/`assemble` 对 EPUB 完整可用（`assemble` 默认输出 EPUB 对 EPUB 输入）。
- **分类**：`KEEP`；命令条件化（PDF/MinerU 相关命令仅在可选组件安装时出现）属 `REPLACE`。
- **预期收益**：保留核心外壳；条件化后可减少误用 PDF 命令与巨型单文件打包的依赖收集（体积 `需测量`）。
- **移除风险**：删 CLI 会移除本地无头工作流与机器可读输出/测试入口（`test_cli*.py`、`test_model_commands.py` 直接驱动领域）；不建议。
- **替代/备选**：保留命令名与输出契约；用能力发现隐藏/禁用不可用格式；不改现有命令行为（提示词/缓存身份不变）。
- **验收测试**：受影响 CLI 测试 + `build.yml` PyInstaller smoke（`--help`、`--version`、`languages`）；help 中 PDF 命令随组件有无一致；`git diff --check` 等工程检查按仓库规范另行执行。
- **证据/置信度**：`VERIFIED`（源码/manifest/workflow）。

### F-18 Python SDK / 公开引擎 API

- **功能/实际责任**：`import wenyi_core as wy` 的公开面：`Engine`、`Project`、`BookWorkflow`、`read/write`、公开步骤（Translator/Polisher/Reviewer/Analyst/TermExtractor/PrecisionTranslator/Aligner 等）、`Unit/RichText/Editor`、`Epub`、`BookWorkspace`、`PdfBridge`；`BookWorkflow` 构造新 `Orchestrator` 跑内置流程；`Project` 独立 SQLite 持久化。
- **源码位置**：`wenyi_core/__init__.py:74 __all__`、`:138 _EXPORTS`；`engine.py:68`、`project.py:156`、`pipeline/workflow.py:49`、`formats/documents.py`、`editing/epub.py:97`、`pipeline/orchestrator.py:33`；文档 `docs/sdk/*`。
- **依赖**：与 `wenyi-core` 同一发行包（无独立 SDK 包/依赖）；`__init__` 懒加载；`documents.py` 导入 PDF/BabelDOC 模块（见 F-02/F-07/F-01）会把至少 `pypdf` 拉入 SDK 进程。
- **EPUB 影响**：SDK 是核心直接暴露；`read/write` 的 EPUB 路径与 `BookWorkflow` 均依赖核心；裁剪不会减少包数，只会缩小公开契约。
- **分类**：`KEEP`（PD-03）。
- **预期收益**：保持对外自动化能力与文档/签名测试资产；不因“experimental”表述随意删名（会导致外部调用方破坏）。
- **移除风险**：高：移除 `__all__` 名称、`PdfBridge`、`Epub` 或 `BookWorkflow` 会破坏用户脚本与 `test_engine_docs.py` 示例；若 SDK 仅内部使用需先给弃用窗口。
- **替代/备选**：保留 façade；可选组件通过运行时能力报错而非删除公开符号；若要收缩 PDF SDK 面，先经 PD-03 并发布弃用说明。
- **验收测试**：`test_engine_*`、`test_engine_docs.py`、`test_public_surface*`（若存在）、`import wenyi_core` 惰性冒烟（不加载解析器/provider SDK）；默认安装导入 `wenyi_core.formats.documents` 的副作用清单作为验收证据。
- **证据/置信度**：`VERIFIED`（源码/文档）；外部调用方 `UNKNOWN`。

### F-19 Provider 适配器集合

- **功能/实际责任**：`LLMClient`/`ProviderAdapter` + `RoutedLLMClient`，按 operation 路由、primary/fallback、limits/retry/usage/JSON 解析；注册 kind：`deepseek`、`openai`、`openrouter`、`opencode-go`、`openai-compatible`、`orcarouter`、`ollama`、`vllm`、`gemini`、`fake`；SDK 专用 `function`。
- **源码位置**：`llm/registry.py:113-143`（`ProviderSpec` 懒 `importlib.import_module`）；`llm/providers/{deepseek,openai,openrouter,opencode_go,openai_compatible,orcarouter,ollama,vllm,gemini,fake,function,_openai_compatible}.py`；`llm/{base,transport,configuration,operations,routing,router,retrying,limits,usage,json_parser,connection}.py`。
- **依赖**：Python `openai>=1.40`（`_openai_compatible.py:136-137,184`、`opencode_go.py:75` 懒加载）、`google-genai>=2.13`（`gemini.py:188,267` 懒加载）、`httpx`+`httpx2`（`retrying.py:14-15` 异常分类）、`tenacity`、`json-repair`（`json_parser.py:9`）、`pydantic`、`regex`、`tiktoken`（共享）；各 provider 的环境变量/用户凭证与端点；`function` 仅 Python 调用方提供。
- **EPUB 影响**：长文翻译必需；与格式无关。每个模型的提示词/路由指纹会进入缓存身份，删改适配器需考虑旧项目路由可解析性。
- **分类**：抽象层/路由/limits/retry/usage `KEEP`；适配器集合按“必要”决定（PD-08）；单个适配器 `KEEP/ISOLATE`，不因“非 EPUB”删除。
- **预期收益**：若收敛适配器：减少配置 UI、凭证说明、SDK 依赖（例如只保留 OpenAI-compatible 时可评估 `google-genai` 变可选）与测试面（收益 `需测量`）；抽象收益来自不绑死单一 SDK。
- **移除风险**：中：已保存 `config.yaml`/项目中 `models`/`routes` 引用被删 kind 会导致配置校验失败（需保留“未知 provider”清晰错误/迁移提示）；删除 `fake` 会破坏大量离线测试；`function` 是 SDK 能力。
- **替代/备选**：保留 `openai-compatible` 作为通用兜底；把非常用官方适配器改为可选 extras/按需加载；不改路由/重试/usage 语义。
- **验收测试**：`test_llm_*`、`test_routing_*`、`test_provider_*`、`test_usage.py`；注册表与 `/capabilities.providers` 一致；默认安装导入 `wenyi_core` 不导入 `openai`/`google.genai`；禁用适配器的旧配置返回可操作错误而非 `ImportError`。
- **证据/置信度**：`VERIFIED`（源码/manifest）；用户实际使用哪些 provider `UNKNOWN`。

### F-20 Desktop 更新器与插件分发渠道

- **功能/实际责任**：Tauri updater 检查/下载/验签/安装（先由 Python/Rust 做数据备份与恢复）；更新清单 `latest.json` 生成；插件 manifest 下载与自动跟随 `latest`。
- **源码位置**：`apps/desktop/src/{updates.rs,build.rs:8,60-69}`、`migration/backup.rs`；`apps/desktop/backend/wenyi_desktop/{updates.py,babeldoc_plugin.py,plugin_packages.py:19-20}`；`scripts/release/desktop_updates.py:167`；`.github/workflows/desktop.yml`。
- **依赖**：Rust `tauri-plugin-updater` + `reqwest` + `semver` + `sha2` + `zip`；Tauri 签名公钥（`WENYI_UPDATER_PUBLIC_KEY`）；GitHub Releases/API；当前默认仓库 `BigDawnGhost/wenyi` 与 `BigDawnGhost/wenyi-babeldoc-bridge`（上游）。
- **EPUB 影响**：无运行功能影响；属于发布/供应链边界。
- **分类**：`REPLACE`（个人仓库/签名/固定版本与防回滚；先做 TD-05/06 决策）；更新器本体 `ISOLATE`（可选手动安装）。
- **预期收益**：消除“默认信任上游更新源/未签名插件”的治理与供应链风险（TD-05/06）；不以移除更新功能为目标。
- **移除风险**：更新器删除会失去自动升级与升级备份恢复链；插件渠道若无替代，BabelDOC 用户需手动部署 bridge；跨语言备份契约（TD-07）仍需测试。
- **替代/备选**：个人 GitHub Release + 签名清单/固定公钥；无更新渠道时退化为 `Manual`/`Unconfigured` 明确提示；插件固定版本哈希或停用自动跟随（D-09）。
- **验收测试**：模拟未签名/过期/回滚 manifest 均拒绝；更新前备份→失败恢复→重试的跨语言 fixture；无 `WENYI_UPDATE_REPO` 时不再默认上游；`test_desktop_upgrade_recovery.py` 与 plugin 测试通过。
- **证据/置信度**：`VERIFIED`（源码/工作流）；真实签名/发布行为未运行 `UNKNOWN`。

### F-21 旧 Python EPUB 辅助模块

- **功能/实际责任**：已被 Rust 原生路径取代的旧上下文/OPF-NAV-NCX 重写/演示辅助函数；生产不调用。
- **源码位置**：`formats/ingest/{epub_contexts,epub_toc,epub_package}.py`、`formats/assemble/{epub_navigation,epub_presentation}.py`（5 个文件；本阶段物理行合计约 826；Stage 3 非空行口径为 4 个主模块约 613 行 + `ingest/epub_package.py` 约 106 行）；测试引用 6 个文件（`test_assemble.py`、`test_epub_concurrency.py`、`test_export_guards.py`、`test_ingest.py`、`test_object_contexts.py`、`test_epub_objects.py`）；**勿混淆** `formats/assemble/epub_package.py`（活代码，被 `epub_writer.py:14`、`mineru_epub.py:24` 使用）。
- **依赖**：`bs4`（共享，删它不减少依赖）；无第三方专用包；仅自身互相导入（`epub_navigation.py:9`）。
- **EPUB 影响**：无生产影响；删除的收益是测试诚实度（避免误以为旧 Python 路径被覆盖）。
- **分类**：`REMOVE`（候选；R-01/TD-21，先迁移仍有效断言到原生路径）。
- **预期收益**：移除 5 个无生产引用的旧模块（物理行约 826，Stage 3 非空行口径约 719）及 6 个测试文件的错误覆盖信号消失；无依赖/体积可测收益。
- **移除风险**：低–中：可能有个别旧规则（命名空间保留、垂直书写 CSS、TOC 精确替换）只在旧测试中被断言而原生路径缺测试；删测试前未迁移会丢失覆盖。
- **替代/备选**：先把断言改写为 `_epub_native`/端到端 EPUB 测试，再删 5 个模块与专属用例；不动 `test_architecture_boundaries.py` 边界，只减少豁免。
- **验收测试**：迁移后的原生 EPUB 测试通过；`rg` 无生产/测试导入；`packages/core/tests/test_architecture_boundaries.py` 通过；EPUB 导入/导出/对象/并发回归通过。
- **证据/置信度**：`VERIFIED`（源码检索/Stage 3 R-01）。

### F-22 配置别名、旧缓存布局等兼容面

- **功能/实际责任**：`PipelineConfig.retire_terminology_context`（`config.py:145-155`）把旧 `pipeline.terminology_context=false` 静默删除、`true` 报错指向 `glossary_note_workers`；`Config.set_experimental_prompt_genre`（`config.py:316-318`）为旧别名；BabelDOC 旧缓存 `<cache>/babeldoc_extract.json`（`pdf_babeldoc.py:405`）与按源哈希布局（`:426-435`）并存；根 `config.yaml` 与 `config.py` `_DEFAULT_CONFIG_YAML` 双份。
- **源码位置**：`config.py:101-102,145-155,209-210,316-318`；`formats/ingest/pdf_babeldoc.py:392-435`；根 `config.yaml`；测试 `test_terminology_policy.py:15-17`、`test_glossary_note_loop.py:282`。
- **依赖**：无第三方包；影响旧 YAML/已保存配置备份/缓存文件可读性。
- **EPUB 影响**：低；但配置兼容影响旧项目加载，缓存布局影响 SDK 与 pipeline 共享 `source/` 时是否重复调用 BabelDOC（TD-16）。
- **分类**：`DEFER / REPLACE`（C-04/C-06：先兼容窗口/双读单写，后移除）。
- **预期收益**：减少兼容分支与缓存歧义；需要迁移窗口，短期无安装收益。
- **移除风险**：中：直接删会让旧配置加载报未知字段/旧 SDK 调用失败；旧缓存不再可读；必须确认持久化配置/数据库备份里是否仍有旧字段（`UNKNOWN`）。
- **替代/备选**：定义弃用版本窗口，加载旧配置时警告并丢弃；BabelDOC 先“双读单写”→ 新版只读 → 若干版本后删旧读分支；`config.yaml` 与默认模板用测试断言一致或标明示例性质。
- **验收测试**：旧配置 fixture（`terminology_context:false`、旧 genre 别名）可加载并产生弃用警告/错误文案正确；BabelDOC 新旧缓存交叉读取测试；`test_config.py`、`test_terminology_policy.py`。
- **证据/置信度**：`VERIFIED`（源码/R-04/C-06）；真实用户旧配置分布 `UNKNOWN`。

### F-23 多语言规则与任务模板（i18n）

- **功能/实际责任**：语言代码/名称目录、源-目标语言对规则、17 个语言 profile、32 个任务提示词模板、共享契约片段、`PolicyPlan` 指纹与覆盖（genre/prompt overrides）。
- **源码位置**：`i18n/data/{tasks,languages,catalog,genres,pairs,shared,export}`；`i18n/{prompts,resources,languages,genres,policy/{models,resolver,overrides,registry,tasks}}.py`；`resources.py:7` 使用 `importlib.resources.files`；`i18n/policy/registry.py`。
- **依赖**：`importlib.resources`（数据随 wheel/sdist 打包；PyInstaller `--collect-data wenyi_core` 与 `verify_bundle` 校验每个文件）；`pydantic`；无外部依赖。
- **EPUB 影响**：高：所有翻译/润色/审阅提示词与缓存身份都依赖模板与策略解析；硬编码 `"ja"`/`"full"` 散落在 `pipeline/translate/precision.py`、`pipeline/review/review_workflow.py`（TD-25）。
- **分类**：`KEEP`（不裁剪多语言/模板，不以“个人版只用少数语言”为由删数据；若要精简需单独产品决策与缓存迁移）。
- **预期收益**：裁剪收益不存在（它也是 EPUB 核心能力）；建议做的是来源收敛与缓存身份版本化，而非删除。
- **移除风险**：高：删模板/语言会使旧项目无法重建提示词/缓存身份，改变请求字节；破坏 `test_i18n.py`、提示词缓存前缀测试与多语言可用性。
- **替代/备选**：保留全部；未来若要减语言，按“可下载语言包/额外数据资源”隔离，默认核心仍含主要语言；不得改现有提示词字节。
- **验收测试**：`test_i18n.py`、`test_prompt_cache_prefix.py`、`test_metadata_language.py`；`verify_bundle` 校验资源文件列表；新增语言仅追加不改既有模板。
- **证据/置信度**：`VERIFIED`（源码/计数 32/17）。

### F-24 术语库核心（含抽取、笔记、冲突）

- **功能/实际责任**：SQLite `GlossaryStore`（`glossary`/`term_conflicts` 表、NFKC/别名/前缀匹配、ruby 处理、只读快照）、每批术语抽取与章末对齐、`glossary_note_workers` 笔记、`glossary_history` 操作、注入 `BatchPlan`；PG 侧 `glossary`/`term_conflicts` 表与 UI/CLI 管理。
- **源码位置**：`glossary/{store,notes,rendering,resolver,anki}.py`；`models/glossary.py`；`pipeline/translate/translation.py:367-402,549-583`（抽取/检查点）、`glossary_notes.py`；`steps/agents/{glossary_extractor,glossary_note}.py`；`apps/api/wenyi_api/db/schema.sql:84-115`；CLI `commands/glossary.py`；UI `features/glossary/*`。
- **依赖**：Python 标准库 `sqlite3`、`pydantic`；PostgreSQL（仅 Web）；LLM 路由（抽取/对齐/笔记）；无向量库、无通用 TM（Stage 3 结论）。
- **EPUB 影响**：高：长文一致性的关键；但“独立术语库”（跨项目复用/独立生命周期）当前不存在，需要规划而非删除。
- **分类**：`KEEP`；独立化/历史/冲突增强为 `REPLACE/EXTEND`（PD-07，见 [GLOSSARY_CURRENT_ARCHITECTURE_AUDIT](../glossary/GLOSSARY_CURRENT_ARCHITECTURE_AUDIT.md)）。
- **预期收益**：保留核心；抽取失败检查点（TD-02）与缓存身份（TD-25）应在重构中修复，不应裁剪。
- **移除风险**：极高：会破坏 `BatchPlan` 提示词、缓存指纹、导出术语与 UI/CLI；已存术语库/冲突不可替代。
- **替代/备选**：不删除；将术语存储/操作从项目状态中抽象出可复用契约（若 PD-07 选全局库则增加同步，而非移除项目库）。
- **验收测试**：`test_glossary*.py`（含抽取失败不 checkpoint 的新回归）、`test_runtime_usage.py` 相关、EPUB 提示词缓存前缀测试；独立术语库若实施则加跨项目隔离与缓存身份测试。
- **证据/置信度**：`VERIFIED`（源码/Stage 3 知识库）。

### F-25 风格指南、摘要与书籍理解上下文

- **功能/实际责任**：风格 guide、章节 digest、synopsis、genre/语言规则组合、预扫缓存与 `PolicyPlan`/`BookCustomization`；为长文翻译提供一致性与缓存身份。
- **源码位置**：`pipeline/prepare/{book_understanding,preparation,input_preparation}.py`；`i18n/genres.py`、`i18n/policy/*`；`pipeline/customization.py`；`steps/agents/{analyzer,synopsis}.py`；UI `features/style/*`、`Settings` 中策略配置。
- **依赖**：`i18n/data/{genres,pairs,shared}`、`tiktoken`（token 预算）、LLM 路由（分析/synopsis 操作）、Storage artifact/cache；无额外第三方包。
- **EPUB 影响**：高：翻译准备阶段与请求内容依赖它；不能以“可选增强”删掉默认预扫/摘要（它们参与提示词与缓存）。
- **分类**：`KEEP`。
- **预期收益**：无裁剪收益；可做缓存身份登记（E-04/TD-25）与版本化而非简化掉。
- **移除风险**：极高：改变请求内容/缓存指纹；影响 EPUB 长文一致性和 `test_preparation.py`、`test_orchestrator*`。
- **替代/备选**：保留；若未来要省成本，只提供显式关闭的配置/策略，不改默认提示词字节。
- **验收测试**：`test_preparation.py`、`test_orchestrator*.py`、提示词/缓存身份黄金测试；预扫/摘要缓存命中与失效测试。
- **证据/置信度**：`VERIFIED`（源码/Stage 3 知识库）。

### F-26 上游治理文件与默认值

- **功能/实际责任**：`.agents/skills/{land,release-notes}` 写死上游仓库/PR 流程；`.github/workflows/{publish-pypi,docs}.yml` 以上游仓库为条件；`apps/desktop/build.rs:8` 与 `scripts/release/desktop_updates.py:167` 默认更新仓库为上游；`plugin_packages.py:19` 指向上游 bridge 仓库。
- **源码位置**：`.agents/skills/*/SKILL.md`、`.github/workflows/*.yml`、`apps/desktop/build.rs`、`scripts/release/desktop_updates.py`、`apps/desktop/backend/wenyi_desktop/plugin_packages.py`；上游包 URL：`packages/core/pyproject.toml:29-30`、`packages/cli/pyproject.toml:11-12`。
- **依赖**：无运行时依赖；牵涉 GitHub 凭据/发布 secrets（不读取内容）。
- **EPUB 影响**：无直接运行影响；影响个人版发布与更新安全（TD-06）。
- **分类**：`REPLACE`（R-04/R-05/R-06；先经 D-03/D-09 决策）。
- **预期收益**：消除误用上游仓库/凭据与未签名更新源风险；明确个人发布渠道。
- **移除风险**：低–中：改 workflow 条件可能误停发布或文档部署；需逐文件审阅与 dry-run（不调用真实发布）。
- **替代/备选**：默认改为必填/个人仓库环境变量；不需要的 skill 删除，需要则改写为个人仓库流程；文档站部署改为个人条件或禁用。
- **验收测试**：静态检查不存在默认 `BigDawnGhost/wenyi` 更新/插件源（除显式配置）；工作流条件与发布策略一致；无 secret 时不进入发布 job。
- **证据/置信度**：`VERIFIED`（源码/workflow）；个人仓库设置现状 `UNKNOWN`（本阶段未访问 GitHub）。

## 4. 间接/动态使用核查要点（删除前必做）

1. **公开名称表**：`wenyi_core/__init__.py:74,138` 列出 `PdfBridge`、`Epub`、`BookWorkspace`、`BookExport` 等；删模块前先查是否被公开并核对 `docs/sdk/reference/*`。
2. **注册表**：`llm/registry.py:113`（provider kind 字符串）、`i18n/policy/registry.py`（`OperationSpec`）、`llm/operations.py`（operation 列表）；新增/移除 provider 或 operation 必须同步配置校验、`/capabilities` 与测试。
3. **急切导入链（最重要）**：`formats/documents.py:30,35-36` → `pdf_babeldoc`/`pdf_bridge`；`formats/assemble/writer.py:32` → `pdf_writer` → `pypdf`；`formats/ingest/segmenter.py:18` → `pdf_reader`；`packages/backend/wenyi_backend/routers/glossary.py:14` → `glossary.anki`。仅“删函数”不能移除依赖，必须先改导入边。
4. **打包清单**：CLI PyInstaller（`.github/workflows/build.yml:103-111`）显式收集 `bs4/lxml/openai/pydantic/yaml/wenyi_core/tiktoken/tiktoken_ext/google.genai/latex2mathml`；Desktop sidecar（`desktop_sidecar.py` 的 `--collect-data latex2mathml`、`--collect-submodules wenyi_core.llm.providers`/`steps`、`EXCLUDED_MODULES`）；`check_backend_packages.py` 的 profile 断言（含 `ebooklib` 不存在断言）。
5. **边界测试**：`packages/core/tests/test_architecture_boundaries.py`（`PIPELINE_FORMAT_IMPORTS`、`STAGE_IMPORTS`、`AGENT_PIPELINE_EXEMPTIONS`）、`packages/backend/tests/test_backend_boundaries.py`、`packages/ui/tests/platform-boundaries.test.mjs`；任何隔离不得靠放宽这些测试实现。
6. **数据/缓存身份**：配置字段、提示词模板、`PolicyPlan`、review 结果、术语快照、BabelDOC/MinerU 缓存路径；涉及这些的“简化”均按 `REPLACE` 处理并保留兼容读取或显式版本升级。

## 5. 事实 / 推断 / 未知

- **事实（VERIFIED，静态）**：§3 各卡片的路径、符号、manifest 依赖、注册表 kind（10 个 `PROVIDERS` + `function`）、格式列表（backend `/capabilities` 的 7 输入/6 输出）、四个未用前端依赖、旧 EPUB 模块 5 文件（物理行约 826，Stage 3 非空行口径 4 主模块约 613 行 + `ingest/epub_package.py` 约 106 行）、CLI PyInstaller 收集项、Desktop sidecar 排除项、BabelDOC 仅 HTTP 且无 AGPL 依赖，均来自当前基线文件读取与检索。
- **推断（INFERRED，未运行）**：各分类的收益/风险大小、隔离后导入副作用的 `sys.modules` 结果、删除未用依赖后的包体变化；均未构建/未测量。
- **未知（UNKNOWN）**：用户对 PDF/BabelDOC/Web/Desktop/DOCX/Review 的真实使用分布；`lxml` 在 live 代码中的实际必要性；打包器对函数内懒加载模块的包含边界；外部调用方对 SDK 名称的依赖；删除/隔离对真实 EPUB 语料的输出等价性（需在获授权后跑测试/黄金语料）。
- **冲突/需注意（CONFLICTING）**：Stage 3 `MODULE_MAP.md` 对 `ingest/epub_package.py` 的死代码判断成立，但同名的 `assemble/epub_package.py` 是活代码；`docs/sdk` 的 experimental 表述与“SDK 是否稳定公开契约”尚未统一；`/capabilities` 静态格式清单与实际安装依赖无关，隔离后必须改为动态能力来源。
