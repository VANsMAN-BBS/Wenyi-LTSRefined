# 打包基线（Packaging Baseline）

> 状态：Stage 5 打包基线调查文档（打包/依赖基线调查；未修改正式业务行为/依赖/打包配置）
> 基线：main @ f85d2229（2026-12-25）
> 证据标记：VERIFIED / INFERRED / UNKNOWN / CONFLICTING

本文记录 Windows x64 桌面端已安装生产包（v1.11.0）的结构/大小分解、sidecar 启动计时、PyInstaller 收集规则对照，以及本实验环境为何无法复现 wheel/CLI/Desktop 安装包构建，并给出后续打包测量的复现口径与验收条件。**未启动 GUI、未修改或运行安装器、未改动任何已安装文件；没有构建/安装任何新产物**。依赖计数与导入副作用见 [DEPENDENCY_BASELINE](DEPENDENCY_BASELINE.md)，EPUB 核心依赖分析见 [EPUB_CORE_DEPENDENCY_ANALYSIS](EPUB_CORE_DEPENDENCY_ANALYSIS.md)。

---

## 1. 已安装 Desktop 生产包（实测基线）

### 1.1 两份已安装副本的判定

| 副本 | 版本 | 文件数 | 字节数 | MiB | 文件 mtime（UTC） | 判定 |
| --- | --- | ---: | ---: | ---: | --- | --- |
| installed production bundle | **1.11.0** | **286** | **93,266,455** | **88.95** | 2026-12-24T07:11:34Z .. 2026-12-24T11:29:55Z | **当前基线**：与 `v1.11.0` 生产版本及基线 `f85d2229`（`v1.11.0-1`）一致；`wenyi-desktop.exe` PE `FileVersion`/`ProductVersion` 均为 `1.11.0` |
| 另一份较旧 installed copy | 1.7.1 | 262 | 88,690,385 | 84.58 | 2026-11-21T09:20:14Z .. 2026-11-21T16:15:51Z | **旧版残留副本**：PE `FileVersion`/`ProductVersion` 为 `1.7.1`，时间早约一个月，`_internal` 布局更旧（如 `wenyi_core/markup/_epub_native.pyd` 而非 `wenyi_core/formats/markup/_epub_native.pyd`）；未被本阶段使用 |

- 两份副本并存的原因不能只靠文件系统证明；从版本、时间与目录结构判断，较旧副本是此前安装留下的另一份安装，而 1.11.0 才是与当前基线对应的生产包。[旧副本来源 INFERRED；版本/时间/大小 VERIFIED]
- 未读取卸载注册表项、未运行卸载器/安装器，也未改动任一目录；下文所有分解均指 **1.11.0 installed production bundle**。[VERIFIED]
- 该包为真实生产构建（非本阶段生成）；本阶段没有可用的重建产物，因此它同时是**唯一**可测量的 Desktop 打包体积基线。CLI onefile、wheel/sdist、Tauri/NSIS 安装器文件与 Web 镜像均未构建、大小 **UNKNOWN**。[VERIFIED 未构建 / UNKNOWN 大小]

### 1.2 顶层与扩展名分解（实测）

| 顶层项 | 文件数 | 字节 | MiB | 占比 | 说明 |
| --- | ---: | ---: | ---: | ---: | --- |
| `sidecar/` | 282 | 77,875,105 | 74.27 | 83.5% | `sidecar/wenyi-engine/wenyi-engine.exe`（16,515,248 B）+ `_internal/`（281 文件，61,359,857 B） |
| 根目录文件（2 个） | 2 | 15,089,448 | 14.39 | 16.2% | `wenyi-desktop.exe` 15,008,256 B + `uninstall.exe` 81,192 B |
| `licenses/` | 2 | 301,902 | 0.29 | 0.3% | `licenses/LICENSE` 35,149 B + `licenses/core/THIRD_PARTY_NOTICES.md` 266,753 B |
| **合计** | **286** | **93,266,455** | **88.95** | 100% | —— |

**全部 286 个文件按扩展名（前 10）：**

| 扩展名 | 文件数 | 字节 | MiB | 备注 |
| --- | ---: | ---: | ---: | --- |
| `.pyd` | 41 | 37,885,704 | 36.13 | `cryptography` 9.45、`_epub_native` 6.91、`pydantic_core` 5.52、`lxml` 多个、`tiktoken` 2.34 等原生扩展 |
| `.exe` | 3 | 31,604,696 | 30.14 | `wenyi-engine.exe`、`wenyi-desktop.exe`、`uninstall.exe` |
| `.dll` | 51 | 17,151,808 | 16.36 | `python312.dll` 6.62 MiB、`libcrypto-3.dll` 4.99 MiB、`sqlite3.dll`、`ucrtbase.dll`、VC 运行库与 42 个 `api-ms-win-*` 转发 DLL 等 |
| 无扩展名 | 67 | 2,177,626 | 2.08 | 含 1.60 MiB 的 tiktoken 词表缓存文件与 dist-info 元数据等 |
| `.html` | 1 | 1,512,515 | 1.44 | `wenyi_core/_licenses/rust-std/COPYRIGHT-library.html` |
| `.zip` | 1 | 1,333,717 | 1.27 | `base_library.zip` |
| `.md` | 4 | 536,694 | 0.51 | 三方声明及其 dist-info 内副本 |
| `.txt` | 66 | 355,380 | 0.34 | Rust std 许可证文本 + dist-info/许可证文本 |
| `.json` | 36 | 276,100 | 0.26 | i18n 数据（`wenyi_core/i18n/data` 共 69 文件/263,995 B）等 |
| `.pem` | 1 | 234,354 | 0.22 | `certifi/cacert.pem` |

**最大文件（Top 15）：**

| 文件（相对 bundle 根） | 字节 | MiB | 归属/说明 |
| --- | ---: | ---: | --- |
| `sidecar/wenyi-engine/wenyi-engine.exe` | 16,515,248 | 15.75 | PyInstaller onedir 启动器 + 内嵌 PYZ（16,142,742 B）等 CArchive 条目 |
| `wenyi-desktop.exe` | 15,008,256 | 14.31 | Tauri 2 原生宿主（含前端资源与 Rust 代码） |
| `sidecar/.../_internal/cryptography/hazmat/bindings/_rust.pyd` | 9,907,712 | 9.45 | 来自 `cryptography 49.0.0` |
| `sidecar/.../_internal/wenyi_core/formats/markup/_epub_native.pyd` | 7,245,824 | 6.91 | Core Rust cdylib（`_epub_native` 原生扩展本体；同目录另有 3,529 B `.pyi` 存根） |
| `sidecar/.../_internal/python312.dll` | 6,945,272 | 6.62 | CPython 3.12 运行时 |
| `sidecar/.../_internal/pydantic_core/_pydantic_core.cp312-win_amd64.pyd` | 5,785,600 | 5.52 | `pydantic-core 2.50.5` |
| `sidecar/.../_internal/libcrypto-3.dll` | 5,231,472 | 4.99 | OpenSSL（`cryptography` 依赖） |
| `sidecar/.../_internal/lxml/etree.cp312-win_amd64.pyd` | 4,106,752 | 3.92 | `lxml 6.2.1` |
| `sidecar/.../_internal/tiktoken/_tiktoken.cp312-win_amd64.pyd` | 2,450,944 | 2.34 | `tiktoken 0.14.0` 原生扩展 |
| `sidecar/.../_internal/lxml/objectify.cp312-win_amd64.pyd` | 1,776,128 | 1.69 | `lxml` |
| `sidecar/.../_internal/tiktoken_cache/9b5ad71b...` | 1,681,126 | 1.60 | 预置 tiktoken 词表缓存（1 文件） |
| `sidecar/.../_internal/sqlite3.dll` | 1,583,608 | 1.51 | SQLite |
| `sidecar/.../_internal/wenyi_core/_licenses/rust-std/COPYRIGHT-library.html` | 1,512,515 | 1.44 | Rust 标准库许可证材料（共 13 文件/1,610,370 B） |
| `sidecar/.../_internal/ucrtbase.dll` | 1,361,448 | 1.30 | 运行库 |
| `sidecar/.../_internal/base_library.zip` | 1,333,717 | 1.27 | Python 标准库字节码包 |

### 1.3 sidecar `_internal` 与 CArchive/PYZ 内容

- `sidecar/wenyi-engine/_internal` 顶层共 **101 个条目**（28 个目录、73 个文件；其中 21 个 `.pyd`、51 个 `.dll`（含 42 个 `api-ms-win-*` 转发 DLL）与 `base_library.zip` 等）。[VERIFIED]
- `_internal` 下最大的目录（顶层目录，按整目录字节）：`cryptography` 9.45 MiB、`wenyi_core` 8.70 MiB（84 文件，其中 `_epub_native.pyd` 6.91 MiB + rust-std 许可证 1.54 MiB + i18n 数据 0.25 MiB）、`lxml` 6.74 MiB（16 文件）、`pydantic_core` 5.52 MiB、`tiktoken` 2.34 MiB、`tiktoken_cache` 1.60 MiB、`regex` 0.69 MiB、`watchfiles` 0.61 MiB、`jiter` 0.44 MiB、`wenyi_core-1.11.0.dist-info` 0.33 MiB、`yaml` 0.25 MiB、`certifi` 0.23 MiB、`latex2mathml` 0.21 MiB（2 文件）、`httptools` 0.17 MiB、`pydantic-2.14.4.dist-info` 0.15 MiB；其余为更小的扩展/元数据/数据目录。[VERIFIED]
- **纯 Python 包模块大多不在 `_internal` 目录中，而在 `wenyi-engine.exe` 内嵌的 PYZ**（PyInstaller 6 onedir 布局）。本阶段用只读的自写 CArchive/PYZ TOC 解析器扫描 `wenyi-engine.exe`（未安装 PyInstaller 库）：启动器共 14 个 CArchive 条目，其中 `PYZ.pyz` 占 16,142,742 B；PYZ 含 **4,247 个模块条目**（3,823 普通模块、412 包、12 namespace package），各模块 zlib 压缩长度合计 15,898,209 B（占 PYZ 的 98.5%，其余为 TOC/头部）。[VERIFIED，`sidecar_archive.json`]
- **PYZ 模块代码重量（按顶层包聚合的 zlib 压缩字节；不是磁盘目录大小）**：[VERIFIED]

| 顶层包 | 模块数 | 压缩字节 | 占模块压缩字节比 | 备注 |
| --- | ---: | ---: | ---: | --- |
| `openai` | 2,060 | 2,948,759 | 18.5% | 所有 provider（OpenAI-compatible 家族）使用的 SDK；代码内懒加载，但被 PyInstaller 收进 PYZ |
| `google` | 436 | 1,548,567 | 9.7% | 其中 `google.genai` 376 模块/1,256,413 B，`google.auth` 47/235,019 B，`google.oauth2` 12/57,135 B |
| `wenyi_core` | 242 | 1,210,576 | 7.6% | 对应源码 249 个模块；含 `formats.ingest.mineru_api`、`mineru_epub` |
| `setuptools` | 145 | 848,101 | 5.3% | `pkg_resources` 0 模块；CArchive 含 `pyi_rth_setuptools` 启动钩子，运行时是否实际加载 **UNKNOWN** |
| `pydantic` | 106 | 822,082 | 5.2% | 纯 Python 部分；原生核心在 `_internal/pydantic_core` |
| `pypdf` | 55 | 800,421 | 5.0% | 当前导入 `documents`/`writer`/`orchestrator` 即加载 |
| `websockets` | 48 | 281,284 | 1.8% | uvicorn[standard]/google-genai |
| `fastapi` / `anyio` / `starlette` / `uvicorn` | 43 / 35 / 23 / 41 | 247,672 / 232,233 / 114,487 / 140,007 | 1.6% / 1.5% / 0.7% / 0.9% | Desktop 本地 HTTP 栈 |
| `urllib3` / `requests` | 36 / 18 | 208,723 / 108,455 | 1.3% / 0.7% | google-genai/tiktoken 等传递依赖 |
| `wenyi_desktop` / `wenyi_backend` | 29 / 56 | 205,534 / 161,668 | 1.3% / 1.0% | 对应源码 30 / 57 个模块 |
| `click` / `httpx2` / `httpx` | 16 / 30 / 23 | 192,648 / 189,736 / 138,985 | 1.2% / 1.2% / 0.9% | `click` 见下条；`httpx._main`/`httpx2._main` 模块也在 PYZ 中 |
| `cryptography` | 54 | 163,183 | 1.0% | 原生部分另在 `_internal/cryptography` 9.45 MiB |
| `bs4` / `lxml` | 14 / 24 | 151,571 / 85,001 | 1.0% / 0.5% | 原生 lxml 另在 `_internal/lxml` 6.74 MiB |
| `markdown_it` / `mdit_py_plugins` / `latex2mathml` / `tiktoken` | 62 / 4 / 7 / 5 | 120,692 / 7,996 / 46,313 / 17,453 | 0.8% / 0.05% / 0.3% / 0.1% | PDF/MinerU 与 tokenizer；`latex2mathml` 另有数据目录 0.21 MiB；`tiktoken` 另有 `_tiktoken.pyd` 2.34 MiB + 词表 1.60 MiB |
| 其余 | —— | —— | —— | `json_repair` 21/90,328；`yaml` 17/87,673；`opentelemetry` 31/86,050；`regex` 3/84,572；`tenacity` 12/43,645；`keyring` 20/42,521；`pydantic_core` 2/41,496（原生在 `_internal`）等 |

- 组合观察：`openai` + `google` 合计 4,497,326 B（28.3% 的 PY 模块压缩字节）；`pypdf` + `latex2mathml` + `markdown_it` + `mdit_py_plugins` 合计 975,422 B（6.1%）。这是**当前 PYZ 内部构成**的实测，不是删除依赖后的安装包节省值；安装器压缩、其他文件与平台差异均未测。[VERIFIED 当前值 / UNKNOWN 未来节省]
- **排除项核验**：`EXCLUDED_MODULES = ("wenyi_api","wenyi_cli","psycopg","psycopg_pool","arq","redis")` 在 `_internal` 顶层目录/文件与 PYZ 模块表中**全部不存在**；PYZ 中也没有 `hiredis`、`psycopg_binary`、`babeldoc`、`mineru` 外部包、`ebooklib`、`pdf2zh`、`pytest`、`ruff`、`pyright`、`hatchling`、`rich`、`typer`、`pygments`。核心内部模块 `wenyi_core.formats.ingest.mineru_api` 与 `...mineru_epub` 存在（它们是 Core 代码，运行调用外部 MinerU API）。[VERIFIED]
- **`httpx._main`/`httpx2._main` 细节**：PYZ 含 `httpx._main` 与 `httpx2._main`（它们导入 `click`、`pygments`、`rich`），但 `rich`/`pygments`/`typer` 在 PYZ 为 0 个模块、`_internal` 不存在，`click` 有 16 个模块。冻结运行期导入 `httpx` 时大概率是：先加载 `click`，随后因缺 `pygments`/`rich` 触发 `ImportError` 被 `httpx/__init__.py` 吞掉；因此 `click` 可能是“启动后被带入但功能未使用”的模块。该运行期行为未在冻结进程里直接测量，标为 INFERRED。[INFERRED]
- **随包资源与元数据**：[VERIFIED]
  - `_epub_native.pyd` 7,245,824 B（`wenyi_core/formats/markup/`）与 `_epub_native.pyi` 3,529 B；
  - `tiktoken_cache/9b5ad71b2ce5302211f9c61530b329a4922fc6a4` 1,681,126 B（1 文件）；
  - `wenyi_core/_licenses/rust-std/` 13 文件 1,610,370 B（含 `COPYRIGHT-library.html` 与 12 个许可证 `.txt`）；
  - `wenyi_core/i18n/data/` 69 文件 263,995 B；
  - bundle 根 `licenses/` 2 文件 301,902 B（GPL-3.0 `LICENSE` 与 `THIRD_PARTY_NOTICES.md`，后者与 `wenyi_core-1.11.0.dist-info/licenses/` 内副本同大小）；
  - 12 个 `.dist-info`：`click 8.4.2`、`cryptography 49.0.0`、`httpcore2 2.14.0`、`httpx2 2.14.0`、`keyring 25.7.0`、`latex2mathml 3.81.1`、`opentelemetry-api 1.45.2`、`pydantic 2.14.4`、`websockets 16.1`、`wenyi_backend 1.11.0`、`wenyi_core 1.11.0`、`wenyi_desktop 1.11.0`；其中 11 个带 `licenses/` 子目录（仅 `latex2mathml` 无）；
  - `wenyi-desktop.exe` PE `FileVersion`/`ProductVersion` 为 `1.11.0`；`wenyi-engine.exe` 无 PE 版本资源（版本来自 dist-info 元数据与握手）；CArchive cookie 的 `pyvers=312`，PYZ pyc magic 为 `cb0d0d0a`（Python 3.12），bundle 内为 `python312.dll`。PyInstaller 具体版本未记录在包内；构建脚本固定 `pyinstaller==6.19.0`（[INFERRED] 生产包由该固定版本构建）。

---

## 2. PyInstaller 构建规则与实测对照（静态审计）

### 2.1 Desktop sidecar（`scripts/dev/desktop_sidecar.py`；`desktop.yml` 调用）

1. 在临时隔离 venv 中执行 `uv sync --locked --package wenyi-desktop --no-dev --no-editable --reinstall-package wenyi-core/backend/desktop`，并安装固定 `pyinstaller==6.19.0`；构建前先断言 6 个 `EXCLUDED_MODULES` 不可导入，并预热 tiktoken 词表到临时 `TIKTOKEN_CACHE_DIR`。[VERIFIED 脚本]
2. PyInstaller 参数：`--onedir --name wenyi-engine`；`--copy-metadata wenyi-core/wenyi-backend/wenyi-desktop`；`--collect-data wenyi_core`；`--collect-data latex2mathml`；`--collect-submodules wenyi_core.llm.providers`、`wenyi_core.steps`、`uvicorn`、`tiktoken_ext`、`keyring.backends`；`--add-data <cache>;tiktoken_cache`；对 6 个排除模块传 `--exclude-module`；入口 `scripts/dev/desktop_entry.py`。[VERIFIED 脚本]
3. `verify_bundle` 断言：`_internal` 存在；`tiktoken_cache` 有非空文件；`wenyi_core/i18n/data` 全部文件存在；`wenyi_core/formats/markup/_epub_native.*` 存在；rust-std `COPYRIGHT-library.html` 存在；3 个 workspace 包的 `*.dist-info/METADATA` 版本正确且 `licenses/` 内 `LICENSE`（Core 另加 `THIRD_PARTY_NOTICES.md`）与仓库根文件逐字节一致；6 个排除模块及其 dist-info 不存在。随后 smoke test 覆盖：真实启动 + 版本握手、`WENYI_READY`/`/health`、合成 TXT 上传→后台解析预览、stdin shutdown、启动失败/版本不匹配协议路径。[VERIFIED 脚本]
4. **实测对照 1.11.0 包**：上述资源、dist-info 与排除项全部符合；此外包内还实际含有 `openai`、`google.genai`、`pypdf`、`latex2mathml`、`markdown_it`、`mdit_py_plugins` 等 Core 运行时依赖对应的 PYZ 模块。这些包不是逐个 `--collect-all` 显式列出的，而是 PyInstaller 模块图从 `wenyi_core`/`wenyi_desktop` 的静态字节码（含函数体内的懒加载 `import`）自动跟进并收集的；`latex2mathml` 因 `--collect-data` 额外带入数据。也就是说，**代码里的懒加载只减少运行期加载，不阻止 PyInstaller 收集**。[VERIFIED 对照；收集归因 INFERRED]
5. 值得关注的额外项：`setuptools`（145 模块/848 KB）与 `_internal/setuptools` 数据、`click`（16 模块）来自分析/运行时钩子而非显式业务依赖；是否影响启动未测（`tiktoken_ext` 注册会使用 `importlib.metadata`/entry points，`pyi_rth_setuptools` 钩子存在；运行时加载情况 UNKNOWN）。[VERIFIED 包内存在 / UNKNOWN 运行期加载]

### 2.2 CLI onefile（`.github/workflows/build.yml`，本阶段未构建）

- PyInstaller 参数（`--name wenyi --onefile --clean --noconfirm`）：`--collect-all bs4 lxml openai pydantic yaml wenyi_core tiktoken tiktoken_ext google.genai`、`--collect-data latex2mathml`、`--collect-data wenyi_core.i18n`、`--copy-metadata wenyi-core wenyi-cli`，入口 `scripts/dev/cli_entry.py`；之后用 `CArchiveReader` 断言内嵌 `_epub_native.*`、`--help`/`--version` 输出、`languages` 与 `check_mineru_cli.py` 冒烟、PE/架构校验、打 ZIP 与校验和。[VERIFIED 脚本]
- 注意：CLI 构建安装 `pyinstaller` **未固定版本**（与 sidecar 固定 6.19.0 不同）；依赖变化时 `--collect-all` 列表需要人工同步，否则可能出现收集范围与 manifest 漂移。[VERIFIED 脚本差异 / 漂移风险 INFERRED]
- 本阶段没有 CLI 可执行文件、ZIP、wheel 或 sdist 产物，因此 CLI onefile 大小与启动 **UNKNOWN**；不得从 sidecar 大小外推。[UNKNOWN]

### 2.3 Tauri/NSIS 安装器（`desktop.yml` + `scripts/dev/desktop.mjs` + `tauri.bundle.conf.json`，未构建）

- 流程：解析 Git 版本 → `pnpm -C apps/desktop/frontend build` → `desktop_sidecar.py`（sidecar）→ Tauri CLI `build`（叠加 `tauri.bundle.conf.json`：`bundle.active=true`，资源含 `LICENSE`、Core `THIRD_PARTY_NOTICES.md`、整个 `sidecar/wenyi-engine/`）→ `package_release.py desktop` 收集 NSIS/AppImage/deb/rpm/dmg 资产与 checksums；可选 updater 签名需稳定版本与密钥三元组。[VERIFIED 脚本]
- 实测的 installed production bundle 是**安装后的目录**（88.95 MiB），不是压缩后的 NSIS 安装器文件；安装器文件大小、安装/卸载行为、签名状态在本阶段均 **UNKNOWN**（未定位安装器文件，也未执行安装/卸载）。

---

## 3. Sidecar 启动计时（实测，只读/实验区临时目录）

| 测量 | n | min ms | median ms | mean ms | max ms | 说明 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| `wenyi-engine.exe --help`（每次新进程） | 7 | 503.54 | **545.28** | 551.52 | 613.42 | 全部退出码 0；包含 PyInstaller onedir 启动、冻结模块初始化与 `--help` 路径（`desktop_entry.py` → `wenyi_desktop.__main__` → argparse） |
| 完整 sidecar：`--data-dir <lab temp>` → `WENYI_READY`（`/health` 前） | 5 | 1569.24 | **1608.90** | 1627.69 | 1754.82 | 全部 5 次收到 `WENYI_READY`（protocol=1），`/health` 均返回 HTTP 200；全部以退出码 0 结束 |
| 完整 sidecar：进程启动到 shutdown 后退出（总时长） | 5 | 1988.07 | **2010.68** | 2037.42 | 2124.98 | 通过 stdin 发送 `{"command":"shutdown"}` 正常退出；`WENYI_DIAGNOSTIC` 的 `engine_bootstrap` 出现在 495–536 ms |

- 运行条件：实验区临时 `--data-dir`/`HOME`/`APPDATA`/`LOCALAPPDATA` profile 目录；`WENYI_API_TOKEN` 随机、`WENYI_DIAGNOSTICS_PROTOCOL=1`、`WENYI_DESKTOP_ENGINE_VERSION=1.11.0`；`HTTP_PROXY`/`HTTPS_PROXY`/`ALL_PROXY` 指向拒绝端口、`NO_PROXY=127.0.0.1,localhost`；stderr 丢弃；仅访问回环 `/health`；没有触发任何 LLM/MinerU/BabelDOC 调用。测量后确认无残留测试 sidecar 进程；`wenyi-desktop.exe` **未启动**（仅记录其文件大小 15,008,256 B）。[VERIFIED]
- 解读：`--help` 中位数 ~0.55 s 可作为“PyInstaller onedir 启动 + argparse 路径”的代理；完整 sidecar 到可服务约 1.61 s，其中从 `engine_bootstrap` 到 `READY` 约 1.05–1.23 s，包含 uvicorn/FastAPI 导入、SQLite 目录库初始化、本地 runtime 启动等。该数字**不包含** Tauri 宿主启动、WebView 创建、前端加载或真实项目翻译时间。[VERIFIED 计时；组成归因 INFERRED]
- 限制：同一台 Windows 11 x64 机器、顺序运行、OS 文件缓存已热；首次运行略慢（`--help` 613.42 ms；server READY 1618.18 ms，总 2062.80 ms）；不是冷启动/重启后的安装包首启基线，也不是多平台基线。[VERIFIED 条件]

---

## 4. 本环境无法复现的构建（构建基线阻塞记录）

`build_environment.py` 的只读探测结果（`lab/packaging/build_environment.json`）：[VERIFIED]

| 工具/条件 | 本环境状态 | 阻塞的产物 |
| --- | --- | --- |
| `cargo` / `rustc` / `rustup` | **不在 PATH（缺失）** | `wenyi-core` wheel/sdist（`packages/core/hatch_build.py` 强制调用 `cargo build --release --locked` 并读取 `rustc --print sysroot` 收集 Rust std 许可证）；Desktop sidecar（依赖 `wenyi-core` 安装 + 编译原生扩展）；Tauri 宿主 |
| `PyInstaller` | 实验区 venv 未安装（`find_spec` 为假），PATH 也无 | CLI onefile、sidecar onedir 重建；安装它需要外部下载，本阶段不做 |
| Docker daemon | 客户端存在但 daemon 不可达（命名管道连接失败） | Web API/worker 镜像、compose 相关构建 |
| `makensis` | 不在 PATH | Windows NSIS 安装器直接构建（通常由 Tauri 自带工具链完成，未验证） |
| Node / pnpm | Node v24.22.1（低于 `engines.node ^26.13.0`）；`pnpm` 版本探测失败（shim 调用错误） | 前端 `typecheck`/`build` 未运行；Tauri 前端资源未重建 |
| 仓库构建产物目录 | `dist/`、`release-assets/`、`apps/desktop/sidecar/`、`.venv/`、`node_modules/`、`apps/desktop/frontend/dist/`、`target/`、`packages/core/rust/target/` 均**不存在** | 无任何本阶段新产物可用于对比 |
| lab 可用的替代工具 | `uv 0.11.28`、`git 2.56.0`、Python 3.12.10（实验区 venv，含 hatchling/hatch-vcs/pytest 等）；`uv export --locked` 可离线解析锁文件 | 仅足以做锁文件/清单分析、运行导入基准与读取已安装包，不能完成发布构建 |

- 结论：`wenyi-core`/`wenyi-cli` wheel 与 sdist、CLI onefile、Desktop sidecar onedir、Tauri/NSIS 安装器、Docker 镜像在本阶段**均未构建**；不给出任何未经测量的产物大小、启动或节省百分比。已安装的 v1.11.0 installed production bundle 是唯一有效的 Windows Desktop 打包实测基线。[VERIFIED]
- 复现构建所需（据工作流与构建钩子，UNVERIFIED in this environment）：Rust 1.89+ stable（`rustup`）、Python 3.12、`uv`、PyInstaller 6.19.0（sidecar；CLI 未固定）、Node 26.13+/pnpm 9.15.9、平台 Tauri 依赖（Windows MSVC/WebView2 构建环境；Linux WebKitGTK 等；macOS Xcode）、Docker daemon（镜像）以及 release 签名/Git tag 条件（更新器签名仅稳定版且可选）。[VERIFIED 文档/脚本要求]

---

## 5. 后续打包测量的复现口径与验收条件

### 5.1 测量流程（建议，待获得构建授权后执行）

1. 在干净隔离目录（实验区）按基线 commit/tag 检出；固定工具版本（至少 Python 3.12 + `uv` + PyInstaller 6.19.0；Rust 1.89+；Node/pnpm 按 `engines`），确认 `git status` 干净、版本解析为预期 tag/commit。
2. 只构建目标产物：`wenyi-core`/`wenyi-cli` wheel+sdist（或 `publish-pypi.yml` 同构步骤）、CLI onefile（`build.yml` 同构）、Desktop sidecar（`desktop_sidecar.py` 同构，含 `verify_bundle` 与 smoke）、Tauri 安装器（`desktop.yml` full tier 同构；仅生成的安装包文件可测），Web 镜像（Docker 可用时）。
3. 对每个产物记录：文件/目录数、总字节、按顶层/扩展名/包的分解、最大文件、SHA-256、版本元数据、构建工具版本、构建时间；对 Desktop 额外记录 `_internal` 清单、CArchive/PYZ 模块数/顶层聚合、排除模块核验、许可证/资源逐字节校验、`--help` 与 sidecar 到 `READY` 的 n≥5 计时。
4. 同时保存“不依赖重建”的基线：`import_benchmark.py`（或等价注入式 `sys.modules` 断言）在本仓库环境重复，业务源码变更前后对比要区分实验区 venv 与冻结包。所有结果放仓库外实验区；不把构建产物、缓存或测试输出写进仓库。[方法与验收目标为 PROPOSED]

### 5.2 未来改动的验收条件（PROPOSED）

- **完整性**：`verify_bundle` 与 `check_wheel_resources.py`、`check_backend_packages.py` 全部通过；`_epub_native.*`、i18n 数据、tiktoken 词表、rust-std 许可证、LICENSE/THIRD_PARTY_NOTICES 与仓库文件一致；6 个 `EXCLUDED_MODULES` 在 `_internal` 与 PYZ 中为 0。
- **功能 smoke**：冻结 sidecar 在临时数据根下离线启动、版本握手成功、`/health` 返回 200；EPUB 合成夹具“导入 → Fake/本地确定性步骤 → 导出”路径可运行（不调用真实 LLM/MinerU/BabelDOC）；版本不匹配/无 token/无写权限等失败路径仍按协议返回且无残留进程。
- **依赖/导入不变量**：`import wenyi_core` 仍保持轻量；EPUB 路径导入若按 Stage 4 D2/I2 改为懒加载，需断言 `sys.modules` 无 `pypdf`/`latex2mathml`/`markdown_it`/`mineru_api`/`mineru_epub`/`pdf_bridge` 等（具体名单以批准的设计为准）；同时保留完整安装档的 PDF/BabelDOC 回归测试。
- **体积对比规则**：报告“改动前 vs 改动后”必须来自同一构建配置下重建的真实产物（同一平台/工具链/压缩设置）；至少给出总字节、文件数、`_internal` 顶层分解与 PYZ 顶层聚合的变化；禁止把 lab venv 字节、PYZ 压缩字节或单个文件大小直接当作安装器节省。Rust 单一 cdylib 在未做 Cargo feature 化前，删除 Python 适配代码**不会**缩小 `_epub_native.pyd` 的 7.25 MB 体积。
- **可追溯性**：每份基线注明构建 commit/tag、工具版本、测量脚本与结果 JSON；不写入绝对本机路径、密钥或私有样本内容。

---

## 6. 限制与证据边界

- 实测范围仅限：当前 Windows x64 已安装生产包（v1.11.0）的静态文件/归档内容，以及本机实验区热缓存条件下 sidecar 的启动计时（n=7 / n=5）。**未测量**：GUI 启动、WebView 首屏、安装/升级/卸载、真实任务吞吐/内存、CLI/ wheel/ Tauri 安装器/ Docker 镜像大小，以及任何其他平台。
- 旧副本 v1.7.1 仅用于版本/时间/大小对照，未做深入分析，也未判断其卸载注册表/磁盘清理状态。
- CArchive/PYZ 解析器为自写只读解析（无 PyInstaller 依赖），已用真实文件验证 TOC 结构、模块数与资源条目；未反汇编/反编译模块内容。PYZ 压缩字节为单模块 zlib 压缩量，不等于安装器磁盘占用，也不代表删除后一定等量减少。
- 未安装 `pip-audit`/漏洞扫描或签名校验；许可内容只核对文件存在与字节一致（未做法务解释）。
- 所有结果保存在 `lab/packaging/`（`bundle_baseline.json`、`sidecar_archive.json`、`sidecar_startup.json`、`build_environment.json`、`import_baseline.json` 等），脚本可只读重跑；不改动仓库 manifest/锁文件/构建配置。

---

## 7. 交叉引用

- 同组 Stage 5 文档：[DEPENDENCY_BASELINE](DEPENDENCY_BASELINE.md)、[EPUB_CORE_DEPENDENCY_ANALYSIS](EPUB_CORE_DEPENDENCY_ANALYSIS.md)
- Stage 4 依赖/隔离/架构规划：[DEPENDENCY_REMOVAL_IMPACT](../feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md)、[OPTIONAL_COMPONENT_ISOLATION](../feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md)、[EPUB_FOCUSED_PRODUCT_ARCHITECTURE](../feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md)、[FEATURE_PRUNING_MATRIX](../feature-pruning/FEATURE_PRUNING_MATRIX.md)、[STAGE4_EXECUTIVE_SUMMARY](../../reports/stage4/STAGE4_EXECUTIVE_SUMMARY.md)
- Stage 3 工程事实：[DEVELOPMENT_AND_DEPLOYMENT](../../knowledge/engineering/DEVELOPMENT_AND_DEPLOYMENT.md)、[TESTING_AND_CI](../../knowledge/engineering/TESTING_AND_CI.md)、[DESKTOP_COMPONENTS](../../knowledge/components/DESKTOP_COMPONENTS.md)
- 审计入口：[MAINTAINABILITY_REVIEW](../MAINTAINABILITY_REVIEW.md)、[STABILITY_REVIEW](../STABILITY_REVIEW.md)
