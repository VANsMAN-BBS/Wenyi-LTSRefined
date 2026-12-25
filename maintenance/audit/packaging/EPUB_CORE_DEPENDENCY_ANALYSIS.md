# EPUB 核心依赖分析（EPUB Core Dependency Analysis）

> 状态：Stage 5 EPUB 核心依赖分析文档（打包/依赖基线调查；未修改正式业务行为/依赖/打包配置）
> 基线：main @ f85d2229（2026-12-25）
> 证据标记：VERIFIED / INFERRED / UNKNOWN / CONFLICTING

本文用 Stage 5 的**实测导入基线**（全新子进程 `sys.modules` 增量 + 耗时，n=7）、**静态 AST 导入图**与**已安装生产包 PYZ 内容**回答三个问题：EPUB 核心路径实际需要哪些依赖；哪些依赖在导入时被非 EPUB 功能“污染”；如果按 Stage 4 的裁剪方向把 PDF/MinerU、BabelDOC、部分 Provider 或 Anki 隔离开，理论上哪些 Python/Rust 依赖可以移出默认核心、哪些不能，以及为什么“移出依赖”仍不等于“安装包变小”。总体依赖计数与证据方法见 [DEPENDENCY_BASELINE](DEPENDENCY_BASELINE.md)，包结构与构建规则见 [PACKAGING_BASELINE](PACKAGING_BASELINE.md)。

---

## 1. 结论摘要

1. **纯 EPUB 读写**（`formats/ingest/epub_reader.py`、`formats/assemble/epub_writer.py`、`formats/markup/epub_dom.py`）在实测中只急切加载 **`pydantic`（含 `pydantic_core`）、`beautifulsoup4`、`lxml`** 三个第三方 Python 顶层包，并加载仓内原生扩展 `_epub_native`；没有加载 `pypdf`、`httpx`、`openai`、`google.genai`、`tiktoken`、`latex2mathml`、`markdown_it`、`mdit_py_plugins`。[VERIFIED]
2. **当前急切导入污染**集中在 `formats/documents.py` → `formats/assemble/writer.py` → `pdf_writer.py`/`pdf_links.py` → **`pypdf`**：`import wenyi_core.formats.documents`、`import wenyi_core.formats.assemble.writer` 与 `import wenyi_core.pipeline.orchestrator` 都会立即加载 `pypdf`（并在其导入时带入 `cryptography`），耗时中位数从 `epub_reader` 的 269 ms 升至 `documents` 的 708 ms、`orchestrator` 的 1075 ms；后端/Desktop 应用导入（~1.36–1.45 s）也经 `backend → wenyi_core.pipeline` 间接带入 `pypdf`、`bs4`、`lxml`。[VERIFIED]
3. **`latex2mathml`、`markdown-it-py`、`mdit-py-plugins` 已只属于 MinerU PDF→EPUB 路径**：仅在 `formats/ingest/mineru_epub.py` 模块级导入，而 `mineru_epub` 又由 `pdf_reader.convert_pdf_to_epub()` 在函数内懒加载；所有被测导入均未在运行时加载它们。但它们仍是 `wenyi-core` 的必需依赖，并被 PyInstaller 收进生产包（PYZ 中三包合计 175,001 B 压缩字节，`latex2mathml` 另有 0.21 MiB 数据）。[VERIFIED]
4. **`openai` 与 `google-genai` 在代码层已经懒加载**：`from wenyi_core.llm.providers.openai import OpenAIClient` / `GeminiClient` 不会导入对应 SDK；它们仍是必需依赖，PyInstaller 仍收集其全部模块——生产包 PYZ 中 `openai` 2,948,759 B（18.5%）与 `google` 1,548,567 B（9.7%）是最大的两块纯 Python 代码。`openai` 被 8 个 OpenAI-compatible 适配器共用，`google-genai` 仅 Gemini 使用。[VERIFIED 代码/包内容；适配器数量按源码结构]
5. **理论可移出/可选化候选**（仍为 PROPOSED，需 PD-01/PD-02/PD-08 决定与门禁）：PDF/MinerU 专属的 `pypdf`、`latex2mathml`、`markdown-it-py`、`mdit-py-plugins`（4 个）以及 Rust `lopdf`；按 Provider 决策可选的 `openai`、`google-genai`。**前提是先完成 D2 导入解耦**（至少 `pypdf` 的急切边必须先拆），否则把 `pypdf` 移出必需依赖会让 `formats.documents`/`assemble.writer` 直接导入失败。[VERIFIED 源码/运行期路径；移出动作 PROPOSED]
6. **不能把当前 PYZ 占比当作未来节省**：本阶段没有重建任何产物；PyInstaller 收集范围、Tauri/安装器压缩、Rust 单一 cdylib 与 CLI/Desktop 各自代码路径都会影响最终大小。删除依赖声明或改懒加载而不改构建收集与 Rust feature，不会自动缩小安装包。[INFERRED / 未测量]

---

## 2. 方法与证据边界

- **运行期实测**：`lab/packaging/import_benchmark.py` 在实验区 venv + source overlay（`lab/src` 为基线 `wenyi_core` 源码 + 已安装生产包的 `_epub_native.pyd`）中，对每个目标启动全新解释器共 7 次，记录围绕 import 语句的 `perf_counter`、`sys.modules` 增量命中的受关注第三方包与原生模块；另保存 `-X importtime` 日志（`lab/packaging/importtime/`）用于归因。[VERIFIED 实验区条件]
- **静态扫描**：`lab/packaging/static_import_scan.py` 解析 5 个 Python 包共 376 个模块（`wenyi_core` 249、`wenyi_backend` 57、`wenyi_desktop` 30、`wenyi_api` 20、`wenyi_cli` 20）的 `import`/`from`，区分模块级、函数内懒加载与 `TYPE_CHECKING`，并从指定根计算模块级传递闭包。静态闭包只含模块级边；运行期结果另含第三方包自身的传递导入（如 `bs4 → lxml`、`pypdf → cryptography`）。[VERIFIED]
- **已安装生产包**：`lab/packaging/pyinstaller_archive_scan.py` 只读解析 `wenyi-engine.exe` 内嵌 PYZ（4,247 个模块条目），并对照 `_internal` 文件清单（见 [PACKAGING_BASELINE](PACKAGING_BASELINE.md)）。[VERIFIED]
- **实验区与冻结包的差异**：实验区 venv 含 dev/CLI 包（`click`/`rich`/`pygments` 等），因此 `import httpx` 会经 `httpx._main` 带入 `click`/`rich`/`pygments`；冻结生产包 PYZ 中没有 `rich`/`pygments`/`typer`（0 模块），所以该可选 CLI 路径在生产包中会在 `click` 之后因缺包失败并被 `except ImportError` 吞掉（冻结进程内未直接测量，标为 INFERRED）。下文中凡涉及 `click`/`rich` 的运行期记录均按实验区条件阅读。[VERIFIED 包内容/源码；冻结运行期 INFERRED]

---

## 3. 关键导入实测（实验区 overlay + venv，n=7 新进程）

| 导入目标 | 耗时中位数 ms（min–max） | `sys.modules` 增量 | 受关注第三方包/原生模块（实测） |
| --- | ---: | ---: | --- |
| `import wenyi_core` | **10.0**（9.2–10.7） | +10 | 无第三方包；`wenyi_core` 包入口仅用 `__getattr__` 注册懒加载表，未导入 `_epub_native` |
| `import wenyi_core.formats.markup.epub_dom` | **132.3**（128.0–140.9） | +90 | `bs4`、`lxml`、`_epub_native` |
| `import wenyi_core.formats.ingest.epub_reader` | **269.1**（252.6–397.7） | +173 | `pydantic`、`pydantic_core`、`_epub_native`、标准库 `sqlite3` |
| `import wenyi_core.formats.assemble.epub_writer` | **394.0**（386.4–424.7） | +280 | `bs4`、`lxml`、`pydantic`、`pydantic_core`、`_epub_native`、`sqlite3` |
| `import wenyi_core.formats.ingest.segmenter` | **378.8**（365.1–395.1） | +254 | `bs4`、`lxml`、`pydantic`、`pydantic_core`、`_epub_native`、`sqlite3`；**无 `pypdf`**；`tiktoken` 懒加载 |
| `import wenyi_core.formats.assemble.writer` | **675.7**（666.4–726.9） | +513 | `pypdf`、`cryptography`、`bs4`、`lxml`、`httpx`、`pydantic`、`pydantic_core`、`_epub_native`（+实验区 `click`/`rich`/`pygments`） |
| `import wenyi_core.formats.documents` | **707.8**（680.9–779.8） | +524 | 同 `assemble.writer`；**无** `openai`/`google`/`tiktoken`/`latex2mathml`/`markdown_it`/`mdit_py_plugins` |
| `import wenyi_core.engine` | **645.1**（631.8–740.3） | +478 | `httpx`、`httpx2`、`json_repair`、`pydantic`、`pydantic_core`、`tenacity`、`yaml`；无 `pypdf`/`bs4`/`lxml`/`openai`/`google` |
| `import wenyi_core.pipeline.orchestrator` | **1075.0**（994.5–1161.4） | +721 | 上述 + `pypdf`、`cryptography`、`bs4`、`lxml`、`click`/`rich`（实验区） |
| `from wenyi_core.llm.providers.openai import OpenAIClient` | **476.3**（466.6–509.5） | +348 | `httpx`、`httpx2`、`pydantic`、`pydantic_core`、`tenacity`；**无 `openai`** |
| `from wenyi_core.llm.providers.gemini import GeminiClient` | **502.3**（483.3–538.1） | +347 | 同上；**无 `google.genai`** |
| `import wenyi_core.glossary.anki` | **263.5**（261.2–287.3） | +174 | `pydantic`、`pydantic_core`；导出器仅用标准库，无额外第三方包 |
| `import wenyi_backend.routers.glossary` | **1402.3**（1344.9–1466.7） | +941 | `fastapi`、`starlette`、`anyio`、`opentelemetry`、`pypdf`、`bs4`、`lxml`、`httpx`、`httpx2`、`json_repair`、`tenacity`、`yaml`、`cryptography`、`pydantic`（+实验区 `click`/`rich`） |
| `import wenyi_backend.application` | **1444.6**（1294.8–1514.0） | +969 | 同上并含其余路由引入项 |
| `import wenyi_desktop.main` | **1359.9**（1318.6–1428.5） | +993 | 同 `application` + `wenyi_desktop` |

- 所有目标在 7 次运行中的 `sys.modules` 命中集合一致；**没有任何被测导入在运行时加载 `tiktoken`、`latex2mathml`、`markdown_it`、`mdit_py_plugins`、`openai`、`google`/`google.genai`**。[VERIFIED 实验区]
- 归因要点：`bs4` 在导入时通过 `bs4.builder._lxml` 导入 `lxml`（`importtime` 日志可见），所以 `epub_dom`/`epub_writer`/`segmenter` 会带上 `lxml`；`pypdf` 在导入时经 `pypdf._crypt_providers` 尝试导入 `cryptography`（实验区与生产包都有 `cryptography`，日志可见）；`documents.py` 顶层 import `assemble.writer` 与 `pdf_babeldoc`/`pdf_bridge`，`writer.py` 顶层 import `pdf_writer`/`pdf_links`/`docx_writer`/`html_writer` 等，因此 EPUB 导出入口也会先走 `pypdf`。[VERIFIED]

---

## 4. EPUB 核心实际导入图

### 4.1 静态模块级闭包（`static_import_scan.json`）

| 根模块 | 首方可达模块数 | 模块级第三方依赖（静态） | 懒加载第三方依赖（仅出现在函数内） |
| --- | ---: | --- | --- |
| `wenyi_core.formats.ingest.epub_reader` | 9 | `pydantic` | — |
| `wenyi_core.formats.markup.epub_dom` | 4 | `bs4` | — |
| `wenyi_core.formats.assemble.epub_writer` | 57 | `bs4`、`pydantic` | — |
| `wenyi_core.formats.ingest.segmenter` | 32 | `bs4`、`pydantic` | `tiktoken`（经 `text/tokens.py`） |
| `wenyi_core.formats.assemble.writer` | 73 | `bs4`、`httpx`、`pydantic`、`pypdf` | — |
| `wenyi_core.formats.documents` | 84 | `bs4`、`httpx`、`pydantic`、`pypdf` | `tiktoken` |
| `wenyi_core.engine` | 92 | `httpx`、`httpx2`、`json_repair`、`pydantic`、`pydantic_core`、`tenacity`、`yaml` | `tiktoken` |
| `wenyi_core.pipeline.orchestrator` | 158 | `bs4`、`httpx`、`httpx2`、`json_repair`、`pydantic`、`pydantic_core`、`pypdf`、`tenacity`、`yaml` | `tiktoken` |
| `wenyi_core.formats.ingest.mineru_epub` | 30 | `bs4`、`latex2mathml`、`markdown_it`、`mdit_py_plugins`、`pydantic` | — |
| `wenyi_core.formats.ingest.mineru_api` | 9 | `httpx`、`pydantic`、`pypdf` | — |
| `wenyi_core.llm.providers.openai` | 13 | `httpx`、`httpx2`、`pydantic`、`pydantic_core`、`tenacity` | `openai` |
| `wenyi_core.llm.providers.gemini` | 11 | 同上 | `google`（`google.genai`） |
| `wenyi_backend.routers.glossary` | 181 | `bs4`、`fastapi`、`httpx`、`httpx2`、`json_repair`、`pydantic`、`pydantic_core`、`pypdf`、`starlette`、`tenacity`、`yaml` | `tiktoken` |
| `wenyi_backend.application` | 207 | 同上 + `anyio` | `tiktoken` |
| `wenyi_desktop.main` | 231 | 同上 | `keyring`、`tiktoken` |

> 说明：静态闭包不包含 `bs4 → lxml`、`pypdf → cryptography`、`fastapi → opentelemetry-api` 这类第三方内部传递导入；将上表与 §3 的运行时记录合并才是实际导入面。`epub_reader` 的 9 个首方模块仅为 `wenyi_core`、`errors`、`formats`、`formats.ingest.epub_reader`、`formats.markup`、`models`、`models.document`、`models.errors`、`models.glossary`。[VERIFIED]

### 4.2 源码事实（基线近似位置）

```text
formats/ingest/epub_reader.py
  └─ _epub_native.ingest / peek                     (Rust cdylib)
  └─ models.document.Document                       (pydantic)
formats/assemble/epub_writer.py
  └─ bs4 (BeautifulSoup) → 导入期加载 lxml
  └─ files / i18n.policy / models / markup（共享层）
formats/markup/epub_dom.py
  └─ bs4 → lxml
formats/assemble/writer.py        (EPUB/HTML/DOCX/TXT/PDF 的分发 facade)
  ├─ .pdf_writer, .pdf_links → pypdf (模块级)         ← PDF 急切边（污染 EPUB 导出入口）
  ├─ .docx_writer, .html_writer, .text_writer, .epub_writer
formats/documents.py              (公开 read/write facade)
  ├─ .assemble.writer → ... → pypdf
  ├─ .ingest.segmenter → .pdf_reader（模块级；pypdf 不在 pdf_reader 模块级）
  │     └─ pdf_reader.convert_pdf_to_epub(): 函数内 import mineru_api, mineru_epub (懒加载)
  │           └─ mineru_epub.py 模块级 import latex2mathml, markdown_it, mdit_py_plugins
  └─ .ingest.pdf_babeldoc, .pdf_bridge               (BabelDOC HTTP bridge，无 AGPL 依赖)
formats/ingest/segmenter.py
  └─ .pdf_reader（模块级）, .epub_reader, .html_reader, .fb2_reader, .text_reader
llm/providers/_openai_compatible.py, opencode_go.py
  └─ 函数内 import openai                           (已懒加载)
llm/providers/gemini.py
  └─ 函数内 from google import genai / google.genai.types (已懒加载)
text/tokens.py
  └─ 函数内 import tiktoken                         (已懒加载)
wenyi_backend/routers/glossary.py
  └─ 模块级 import wenyi_core.glossary.anki         (仅标准库) + 共享 schemas/errors
```

- `formats/ingest/pdf_reader.py` 自己在模块级不导入 `pypdf`/`mineru_*`；`import wenyi_core.formats.ingest.segmenter` 的运行期结果中确实没有 `pypdf`、`latex2mathml`、`markdown_it`。[VERIFIED]
- `epub_reader` 直接调用 `_epub_native.ingest`/`peek`；`epub_dom`/`epub_writer` 的 Python 侧使用 bs4 处理 XHTML/OPF/NCX，原生 Rust 侧仍处理 EPUB 容器/解析/生成（`packages/core/rust` 单一 cdylib）。[VERIFIED 源码]

---

## 5. 依赖分类（KEEP / 已懒加载 / 可选候选 / 可避免的急切导入）

> 分类是**理论与规划**判断（PROPOSED），依据是 §3–§4 的实测与源码；“收益”列除非注明“当前实测占比”，均未测量，不能当作已实现节省。

| 依赖/组 | 声明位置 | EPUB 路径实际用途与证据 | 当前加载时机 | 分类 | 说明与理论收益边界 |
| --- | --- | --- | --- | --- | --- |
| `pydantic`（+`pydantic-core`、`annotated-types`、`typing-inspection`、`typing-extensions`） | `wenyi-core` 必需 | `models.document.Document`/`Chapter`/`Segment` 校验与 JSON 解析；`epub_reader` 实测急切加载 | 急切（EPUB 读取即需要） | **KEEP** | 共享数据契约，不可移除 |
| `beautifulsoup4`（+`soupsieve`、`typing-extensions`） | `wenyi-core` 必需 | `epub_dom`、`epub_writer`、`markup/*`、`html_*` 的 DOM 解析/改写；`epub_writer`/`epub_dom` 实测加载 | 急切（EPUB DOM/写入） | **KEEP** | 共享标记层；仅删 HTML 功能不能去掉 |
| `lxml` | `wenyi-core` 必需（`!=6.2.0`） | 源码无任何直接 `import lxml`；但 `bs4.builder._lxml` 在导入 `bs4` 时急切导入它（`importtime` 证据）；生产包 `_internal/lxml` 6.74 MiB | 急切（经 `bs4`，安装时） | **KEEP（暂）** | 不能当作“未使用依赖”删除；它是 bs4 的 XML 解析后端，manifest 注释明确涉及命名空间行为。移除会改变解析器回退并需 EPUB 黄金夹具验证（未做）；Stage 4 的“必要性 UNKNOWN”已澄清为“被 bs4 实际导入” |
| `_epub_native`（Rust cdylib；`packages/core/rust` 116 个 Cargo.lock 包） | 仓内原生构建，不是 wheel 依赖 | `epub_reader` 调用 `ingest`/`peek`，`epub_writer`/`epub_dom` 的 Python 侧配合标记/容器；`epub_reader` 等实测加载 | 急切（EPUB 模块导入） | **KEEP** | 核心不可替代；Rust 依赖中 `html5ever`、`quick-xml`、`roxmltree`、`zip`、`flate2`、`chardetng`、`encoding_rs`、`pyo3`、`serde`、`sha2`、`regex`、`rayon`、`indexmap`、`base64`、`percent-encoding`、`anyhow` 为 EPUB/共享路径使用；**`lopdf` 为 PDF 专属可选候选**，但需 Cargo feature + `hatch_build.py`/`.pyi` 同步并重建验证，当前单 cdylib 不会因删 Python PDF 代码而缩小 |
| `pyyaml`、`regex`、`httpx`、`httpx2`、`tenacity`、`json-repair` | `wenyi-core` 必需 | `config.py`（yaml）、`text/editor.py` 与 `editing/mapping.py`（regex）、`llm/retrying.py`（httpx+httpx2+tenacity）、`llm/json_parser.py`（json_repair）；`engine`/`orchestrator` 实测急切加载除 `regex` 外的全部（`regex` 为文本编辑/映射源码使用，不在本次导入目标中） | 翻译/配置/重试路径急切；非纯 EPUB 容器读写所需 | **KEEP（翻译核心共享）** | 属“EPUB 翻译引擎”而非“EPUB 文件 IO”；把 `httpx` 与 `httpx2` 合并或去掉一个需要改 `llm/retrying.py` 的传输/错误分类，未在本次范围 |
| `tiktoken`（`_tiktoken.pyd` 2.34 MiB + 词表缓存 1.60 MiB） | `wenyi-core` 必需 | `text/tokens.py` 函数内导入，用于 token 计数/分片；实测所有导入目标均不加载 | **已懒加载** | **KEEP** | 保留；已被代码级懒加载，但仍是必需依赖与安装包固定资源（词表/原生扩展） |
| `openai` | `wenyi-core` 必需 | OpenAI-compatible 家族（OpenAI、DeepSeek、OpenRouter、OpenCode Go、OrcaRouter、Ollama、vLLM、OpenAI-compatible 等）共用；`_openai_compatible.py`/`opencode_go.py` 函数内导入；实测不加载 | **已懒加载** | **可选候选（PD-08）** | 只在决定移除/拆分整个 OpenAI-compatible 适配器族并改传输层时才能移出必需依赖；当前 PYZ 2,948,759 B（18.5% 模块压缩字节，实测当前构成，不是节省值） |
| `google-genai`（+`google-auth`、`cryptography` 等） | `wenyi-core` 必需 | 仅 `llm/providers/gemini.py` 使用，函数内导入 `google.genai`；实测不加载 | **已懒加载** | **可选候选（PD-08）** | 若 Gemini 适配器不做默认必需能力，可移入可选 extra；但 `google-auth` 带出的 `cryptography` 可能仍被 pypdf 等其他路径需要，不能把整条传递链都算作收益；PYZ 中 `google` 1,548,567 B（9.7%，其中 `google.genai` 1,256,413 B） |
| `pypdf` | `wenyi-core` 必需 | `pdf_writer.py`/`pdf_links.py`/`mineru_api.py` 模块级导入（MinerU 分块/合并），`pdf_babeldoc.py` 函数内回退；**EPUB 读写模块本身不需要**，但 `documents`/`writer`/`orchestrator` 会因 `writer.py` 急切加载它 | **急切（可避免的污染边）** | **可选候选（PDF extra）+ 必须先做 D2 懒加载** | `formats.documents`/`assemble.writer` 当前因 `writer.py → pdf_writer → pypdf` 才需要它；D2 后在默认安装无 PDF 时仍须能导入/导出 EPUB；PYZ 800,421 B（55 模块，5.0% 模块压缩字节）+ 导入期 `cryptography` 副作用 |
| `latex2mathml`、`markdown-it-py`、`mdit-py-plugins` | `wenyi-core` 必需 | 仅 `formats/ingest/mineru_epub.py` 模块级导入；`pdf_reader.convert_pdf_to_epub()` 函数内懒加载 `mineru_epub`；实测不加载 | **已懒加载（在 MinerU 路径内）** | **可选候选（PDF extra）** | 仅 PDF/MinerU 服务产物渲染使用；当前 manifest 仍为必需、PyInstaller 仍收集（三包 PYZ 合计 175,001 B；`latex2mathml` 数据 0.21 MiB 在 `_internal/latex2mathml`；`--collect-data latex2mathml` 仍会带入数据） |
| `fastapi`、`starlette`、`python-multipart`、`uvicorn[standard]`、`keyring`（及 `opentelemetry-api` 等传递项） | `wenyi-backend` / `wenyi-desktop` 声明 | 本地 HTTP 服务与 Desktop 凭据；`backend.application`/`desktop.main` 实测急切加载 `fastapi`/`starlette`/`anyio`/`opentelemetry`；`keyring` 在 `local_credentials.py` 懒加载 | 后端/Desktop 必需；Web 与 Desktop 共享 backend | **KEEP（若保留 Desktop/Web）** | 不在 `wenyi-core` 依赖中；Desktop sidecar 生产包包含；不要把“裁剪 Web”误解为可删 `wenyi_backend` |
| `psycopg`、`psycopg-binary`、`psycopg-pool`、`redis`、`arq`、`hiredis` | `wenyi-api`（Web 专属） | 仅 Web API/worker 队列/持久化 | 不进入 Desktop sidecar（`EXCLUDED_MODULES` 排除 `psycopg`、`psycopg_pool`、`arq`、`redis`；实测 `_internal` 与 PYZ 均不存在；`hiredis` 亦不存在） | **Web 独立档（现状已隔离）** | 对 Desktop/CLI 产物无体积收益；保留或停维由 PD-04 决定，收益在维护面/CI/安全面 |
| `typer`、`rich`（+`shellingham`、`pygments`） | `wenyi-cli` 元数据钩子 | 仅 CLI 输出/命令装配；Desktop sidecar 排除 `wenyi_cli`，实测 PYZ 中 `typer`=0、`rich`=0、`pygments`=0（`click` 另有 16 模块，来自 uvicorn/httpx 可选 CLI）；`python-dotenv` 另有 5 模块，来自 `uvicorn[standard]` 等依赖 | CLI 路径急切 | **CLI 专属（Desktop 已排除）** | CLI onefile（未构建）仍会包含；`rich` 在实验区会经 `httpx._main` 出现在导入快照中，但冻结包缺 `rich`/`pygments` 使其不生效 |
| Anki 导出（`glossary/anki.py`） | 无第三方包 | 仅标准库 `sqlite3`/`zipfile`/临时文件；`glossary.anki` 实测 263.5 ms，只加载 pydantic/pydantic_core；`routers/glossary.py` 顶层导入它 | 已随 glossary 路由急切导入 | **可选隔离（无包可移）** | 隔离收益是模块加载清晰度与路由边界，不是 Python 包体积；无“移除 Anki 省包”的收益 |
| `pytest`、`ruff`、`pyright`、`pre-commit`、`python-docx`、`hatchling` 等 | 根 `dev` 组 | 开发/测试/打包工具；不进生产依赖闭包 | 不进入生产包 | **DEV（不随产品发布）** | Desktop 生产包 PYZ/`_internal` 已核验不含 `pytest`/`ruff`/`pyright`/`hatchling`/`docx` |
| `setuptools`（+`_distutils_hack`）、`click`、`httpx._main`/`httpx2._main` | 未在应用 manifest 直接声明 | 生产包 PYZ 中 `setuptools` 145 模块/848,101 B（5.3%）、`click` 16 模块/192,648 B；`_main` 模块 2 个 | 运行时是否加载未测（`setuptools` 有 `pyi_rth_setuptools` 钩子；`httpx._main` 因缺 rich/pygments 预期失败） | **打包器带入的观察项（非业务依赖）** | 属 PyInstaller 收集/运行时钩子层面，不是可通过改 `pyproject.toml` 直接“删除”的依赖；是否可安全收窄需重建并运行 smoke 验证，收益 UNKNOWN |

---

## 6. 理论最小依赖集与差距

### 6.1 纯 EPUB 文件读写（无翻译、无 PDF、无 Web/CLI）

- **直接第三方 Python 依赖（理论最小）**：`pydantic`、`beautifulsoup4`、`lxml`（3 个）；另需仓内原生 `_epub_native`（随 `wenyi-core` 构建，不是 PyPI 依赖）。[VERIFIED 依据静态闭包 + 运行期 `sys.modules`：`epub_reader`/`epub_dom`/`epub_writer` 的实际导入]
- 传递 Python 依赖（据 `uv.lock` 边）：`pydantic-core`、`annotated-types`、`typing-inspection`、`typing-extensions`；`soupsieve`（`beautifulsoup4` 依赖，另带 `typing-extensions`）。具体可安装集合的闭包大小未单独构建测量。[VERIFIED 锁边；集合大小未测]
- 可选：若只读不写，`bs4`/`lxml` 只在 `epub_dom`/`epub_writer` 一侧需要；`epub_reader` 本身仅需 `pydantic` + `_epub_native`。但任何“EPUB 翻译→导出”都经过 writer，因此按核心产品口径仍把 `bs4`/`lxml` 视为 KEEP。[VERIFIED]

### 6.2 EPUB 翻译引擎（读写 + 翻译流水线 + 至少一个 Provider）

- 在上述 3 个基础上增加：`pyyaml`、`regex`、`httpx`、`httpx2`、`tenacity`、`json-repair`、`tiktoken`（**7 个**；其中 `tiktoken` 代码级懒加载，`regex` 用于文本编辑/映射，`pyyaml` 用于配置，`httpx`/`httpx2`/`tenacity`/`json_repair` 用于 LLM 重试与 JSON 修复），以及**至少一个** Provider SDK：`openai`（覆盖 OpenAI-compatible 适配器族）或 `google-genai`（Gemini）。[VERIFIED 声明与源码依赖；最小可选组合为理论]
- 与当前 `wenyi-core` 的 16 个必需依赖对照：3（纯 EPUB）+ 7（共享翻译）+ 2（Provider SDK：`openai`、`google-genai`）+ 4（PDF/MinerU 专属：`pypdf`、`latex2mathml`、`markdown-it-py`、`mdit-py-plugins`）= 16。[VERIFIED 清单分解]
- **差距**：如果 PD-01 决定 PDF/MinerU 为可选且 PD-08 收敛 Provider，则理论上默认依赖可从 16 降到 10 + 按需 Provider SDK（即 `3 + 7 + N`，`N` 为保留的默认 SDK 数，0–2 取决于是否把全部 Provider SDK 都设为 extra）。这是**依赖声明层面的理论差异**，不是安装包实测节省。[PROPOSED；未测量节省]

### 6.3 为什么理论移除不等于安装包缩小

1. **必须先 D2 解耦**：当前 `import wenyi_core.formats.documents`/`assemble.writer` 依赖 `pypdf` 存在（`writer.py` 顶层导入 `pdf_writer`/`pdf_links`），直接把它从 `pyproject.toml` 移走会在导入阶段 `ModuleNotFoundError`；`import wenyi_core` 与 `epub_reader` 单独导入不受影响（实测 10 ms/269 ms）。[VERIFIED]
2. **PyInstaller 收集不只看 manifest，也跟进函数内导入**：`openai`（函数内 import）、`google.genai`（函数内 import）、`mineru_epub`（函数内 import 的 `mineru_api`/`mineru_epub`）都被收进当前生产包 PYZ；CLI 还显式 `--collect-all` 多个包、sidecar 显式 `--collect-data latex2mathml`。因此 D3 移出 extra 后必须同步修改 `scripts/dev/desktop_sidecar.py`、`.github/workflows/build.yml`（如仍保留 CLI 全功能）、`check_backend_packages.py` 的 profile 断言与 `verify_bundle`。[VERIFIED 脚本/包对照]
3. **Rust 是单一 cdylib**：`wenyi-core-native` 116 个 Cargo.lock 包编译成一个 `_epub_native.pyd`（实测 7,245,824 B）；删除 `lopdf` 或 PDF 相关 Rust 代码只有配合 Cargo features 与构建钩子才可能改变二进制，且 `html5ever` 等仍被 EPUB/HTML 共享；未重建前不能给出 `_epub_native` 体积变化。[VERIFIED 结构；体积变化 UNKNOWN]
4. **当前实测占比只是现状**：PYZ 中 `openai`+`google` 28.3%、`pypdf`+`latex2mathml`+`markdown_it`+`mdit_py_plugins` 6.1% 的“模块压缩字节”占比，不能直接换算成安装器或磁盘目录节省——`cryptography`（`_internal` 9.45 MiB）还受 `google-auth` 等依赖牵制，`lxml`（6.74 MiB）与 `bs4` 仍为 KEEP，Tauri 宿主/安装器压缩也未测。[VERIFIED 当前值；未来节省 UNKNOWN]

---

## 7. 与 Stage 4 裁剪/隔离矩阵的关系

- **验证了 [OPTIONAL_COMPONENT_ISOLATION](../feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md) 的现状判断**：
  - P2/P3（`formats.documents`、`assemble.writer`、`segmenter` 的急切/半急切导入）：`documents`/`writer` 确实在导入时加载 `pypdf`（及 `cryptography`、`bs4`、`lxml`）；`segmenter` 导入 `pdf_reader`，但 `mineru_*` 已在其函数内懒加载，且运行期没有加载 `pypdf`/`latex2mathml`/`markdown_it`——即 “`segmenter` 急切” 的实际污染是 `bs4`+`lxml`+`pydantic`，不是 MinerU 包。[VERIFIED]
  - P5（`wenyi_backend` 一次性挂载路由）与 `routers/glossary` 顶层导入 `anki`：实测 `routers.glossary` 导入耗时 1402 ms、+941 模块，并带入 `pypdf`/`bs4`/`lxml`/`fastapi`/`starlette`/`opentelemetry` 等；`anki` 自身只用标准库。[VERIFIED]
  - P7（sidecar 显式 collect 与排除项）与 P8（CLI `--collect-all`）：sidecar 排除 6 个 Web/CLI 模块并在生产包中核验为 0；`--collect-data latex2mathml` 的数据与实际 PYZ 中的 `latex2mathml`/`markdown_it`/`mdit_py_plugins`/`openai`/`google` 模块证明“可选组件在代码层懒加载但仍在包内”。[VERIFIED]
- **澄清了 [DEPENDENCY_REMOVAL_IMPACT](../feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md) §10 的待测/未知项**：
  - `lxml` “在 live 代码中的真实用途”：源码无直接导入，但 `bs4` 导入时加载它，且生产包带 6.74 MiB 的 `_internal/lxml`；不是死依赖。（VERIFIED；已在 [DEPENDENCY_BASELINE](DEPENDENCY_BASELINE.md) §7 记录为 CONFLICTING 澄清）
  - `markdown-it-py`/`mdit-py-plugins` 是否仅 MinerU 使用：静态扫描确认只出现在 `mineru_epub.py`（另有 `latex2mathml` 同处），运行期未加载；测试/文档不构成运行时使用。[VERIFIED]
  - “PyInstaller 对函数内懒加载模块的收集边界”：当前生产包**确实收集了** `openai`、`google.genai`、`mineru_epub` 及其依赖；这是观察值，不等于未来重建必然相同，但说明仅靠懒加载不能缩小当前包。[VERIFIED 当前包]
  - lock 传递闭包：已由 [DEPENDENCY_BASELINE](DEPENDENCY_BASELINE.md) 给出（Python 114 条、JS 518、Rust 550+116）。[VERIFIED]
- **与 D0/D2/D3 行动顺序的关系**：[DEPENDENCY_REMOVAL_IMPACT](../feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md) §7 的 D0 基线中“sidecar 体积/启动、导入副作用、Python/Rust/JS 锁计数”已有本阶段数值（wheel/CLI onefile/Tauri 安装器/Web 镜像仍缺）；D2 仍是 D3 的前置条件；D3（extras）必须同步打包/CI/profile 检查，并需在获批后重建产物才能对比 D0；D4 删除/feature 化 Rust 尚无产物验证。**本阶段没有执行 D2/D3/D4 的任何改动**。[PROPOSED]
- **与产品决策的关系**：PDF/MinerU（PD-01）决定 4 个 PDF Python 依赖与 Rust `lopdf` 的去留；BabelDOC（PD-02）虽无专属 Python 包，但其 `pdf_writer`/`pdf_links` 共用 `pypdf`，且 `pdf_bridge` 复用 `httpx`；Provider 集合（PD-08）决定 `openai`/`google-genai` 能否成为 extra；Web 去留（PD-04）对 Desktop 包体影响≈0（已隔离）；Anki（PD-09）无第三方包收益；`lxml` 与 `bs4` 的保留取决于 PD-06 能否保证共享标记层的 EPUB 回归，而不是简单“删 HTML”。这些关联与 [EPUB_FOCUSED_PRODUCT_ARCHITECTURE](../feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md) §7、[FEATURE_PRUNING_MATRIX](../feature-pruning/FEATURE_PRUNING_MATRIX.md) 的 PD 表一致；是否更新 Stage 4 文档由对应维护流程决定，本阶段不改写它们。[PROPOSED]

---

## 8. 未验证与后续验证建议

- **未在冻结 sidecar 进程内测量 `sys.modules`**：§3 的 `click`/`rich`/`pygments`、`setuptools` 是否在启动后实际留在 `sys.modules`，以及 `httpx._main` 失败路径对启动耗时的影响，均为 INFERRED/UNKNOWN；需在冻结包中加最小化探针或诊断事件（不改业务行为）确认。
- **未重建任何产物**：D2/D3 之后的最小依赖安装、sidecar/CLI 重建后的文件数与 PYZ 变化均未测量；需按 [PACKAGING_BASELINE](PACKAGING_BASELINE.md) §5 的验收条件，在干净环境构建默认档与完整档并对比。
- **未验证移除 `lxml` 后的行为**：bs4 将回退到 `html.parser`；是否会破坏 EPUB XHTML 命名空间/序列化黄金输出未知；当前 manifest 注释有历史回归，故保持 KEEP。
- **未验证 Rust `lopdf` feature 化的编译矩阵与 `.pyi`/注册表一致性**；无 Rust 工具链，不能给出 cdylib 大小变化。
- **未验证 Provider 收敛后的真实用户影响**（各 provider 使用分布未知）与 CLI onefile 的第三方包精确清单；`git` 历史/发行说明中无本阶段可用的用户分布数据。
- 复现入口：`lab/packaging/import_benchmark.py`（→`import_baseline.json`、`importtime/*.log`）、`static_import_scan.py`（→`static_import_scan.json`）、`pyinstaller_archive_scan.py`（→`sidecar_archive.json`）、`measure_venv.py`（→`venv_footprint.json`）、`measure_bundles.py`（→`bundle_baseline.json`）。

---

## 9. 交叉引用

- 同组 Stage 5 文档：[DEPENDENCY_BASELINE](DEPENDENCY_BASELINE.md)、[PACKAGING_BASELINE](PACKAGING_BASELINE.md)
- Stage 4 规划：[EPUB_FOCUSED_PRODUCT_ARCHITECTURE](../feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md)、[FEATURE_PRUNING_MATRIX](../feature-pruning/FEATURE_PRUNING_MATRIX.md)、[DEPENDENCY_REMOVAL_IMPACT](../feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md)、[OPTIONAL_COMPONENT_ISOLATION](../feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md)
- Stage 3 事实基线：[EXTERNAL_INTEGRATIONS](../../knowledge/components/EXTERNAL_INTEGRATIONS.md)、[DESKTOP_COMPONENTS](../../knowledge/components/DESKTOP_COMPONENTS.md)、[DEVELOPMENT_AND_DEPLOYMENT](../../knowledge/engineering/DEVELOPMENT_AND_DEPLOYMENT.md)、[TESTING_AND_CI](../../knowledge/engineering/TESTING_AND_CI.md)
- 审计入口：[MAINTAINABILITY_REVIEW](../MAINTAINABILITY_REVIEW.md)、[STABILITY_REVIEW](../STABILITY_REVIEW.md)、[COUPLING_ANALYSIS](../dependency-analysis/COUPLING_ANALYSIS.md)
