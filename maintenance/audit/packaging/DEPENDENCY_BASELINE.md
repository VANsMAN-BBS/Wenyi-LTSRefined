# 依赖基线（Dependency Baseline）

> 状态：Stage 5 依赖基线调查文档（打包/依赖基线调查；未修改正式业务行为/依赖/打包配置）
> 基线：main @ f85d2229（2026-12-25）
> 证据标记：VERIFIED / INFERRED / UNKNOWN / CONFLICTING

本文记录基线 `f85d2229`（`v1.11.0-1-gf85d2229`）的依赖计数、锁文件/清单事实、Stage 5 实验区（`lab/packaging/`，位于仓库之外）内测得的已安装环境占用与导入时依赖副作用。**没有修改任何 `pyproject.toml`、锁文件、构建脚本或业务源码，也没有安装或升级依赖**；所有测量脚本与 JSON 结果保存在 `lab/packaging/`。配套打包结构分析见 [PACKAGING_BASELINE](PACKAGING_BASELINE.md)，EPUB 核心路径分析见 [EPUB_CORE_DEPENDENCY_ANALYSIS](EPUB_CORE_DEPENDENCY_ANALYSIS.md)。

---

## 1. 方法与口径

| 维度 | 方法 | 产物（`lab/packaging/`） | 口径/限制 |
| --- | --- | --- | --- |
| Python 清单与锁 | `tomllib` 解析根与 5 个子包 `pyproject.toml`、`uv.lock`；`uv export --locked --package <pkg> --no-dev --no-emit-workspace --no-hashes` 生成各包运行时闭包（另有根 dev 组导出）；用 `packaging.markers` 按 Windows x64 + CPython 3.12.10 评估 marker | `dependency_inventory.py`、`dependency_inventory.json`、`exports/*.txt` | 运行时闭包计数分“锁闭包（忽略 marker 的全平台并集，含 workspace 包）”与“导出 pin 数”；后者另给出 win32/3.12 适用数；导出文件仅写入实验区 |
| JavaScript | `pyyaml` 解析 `pnpm-lock.yaml`，读取各 `package.json` | 同上 | 只统计声明/锁；仓库无 `node_modules`，未构建前端，无前端产物大小 |
| Rust | `tomllib` 解析根 `Cargo.lock`、`apps/desktop/Cargo.toml`、`packages/core/rust/Cargo.lock`、`packages/core/rust/Cargo.toml` | 同上 | 只统计锁与声明；本机无 `cargo`/`rustc`，未构建、未运行 `cargo tree` |
| 实验区 venv 占用 | `importlib.metadata.distributions()` + `RECORD` 文件逐项 `stat().st_size` 求和（含 `.pyc` 与 dist-info 内文件，不含 venv 自身/解释器/可编辑源码） | `measure_venv.py`、`venv_footprint.json` | **不等同于** PyInstaller 包内大小，也不等同于 wheel/压缩包大小；venv 还装入了 dev/测试工具 |
| 导入耗时/急切依赖 | 每个目标在**全新子进程**运行 7 次（`time.perf_counter` 围绕单条 import；另附一次 `-X importtime` 日志），比较 `sys.modules` 增量；实验区 venv + `PYTHONPATH` source overlay（`lab/src` 为基线 `wenyi_core` 源码 + 已安装生产包的 `_epub_native.pyd`） | `import_benchmark.py`、`_import_probe_child.py`、`import_baseline.json`、`importtime/*.log` | OS 文件缓存已热；不是 PyInstaller 冻结进程内的启动/导入测量；实验区 venv 含额外 dev/CLI 包（见 §6 的 `httpx._main` 说明） |
| 安装包内容 | 只读扫描 installed production bundle 的 CArchive/PYZ 与 `_internal` 文件表 | `pyinstaller_archive_scan.py`、`sidecar_archive.json`、`measure_bundles.py`、`bundle_baseline.json` | 见 [PACKAGING_BASELINE](PACKAGING_BASELINE.md)；PYZ 字节是单模块 zlib 压缩长度，不是磁盘安装大小 |
| 源码导入图 | `ast` 扫描 5 个 Python 包的 `import`/`from`，区分模块级、函数内懒加载与 `TYPE_CHECKING` | `static_import_scan.py`、`static_import_scan.json` | 静态解析；不执行代码，不解析字符串形式的动态导入 |

---

## 2. Python 依赖计数（VERIFIED，清单/锁静态统计）

### 2.1 直接声明与锁闭包

| 包（`pyproject.toml`） | 直接外部运行时依赖 | 内部 workspace 依赖 | `uv.lock` 闭包（registry / 含 workspace） | 对应 `uv export` pin 数（win32+3.12 适用） | 备注 |
| --- | ---: | --- | ---: | ---: | --- |
| `wenyi-core`（`packages/core`） | 16 | — | 44 / 45 | 44（42） | 16 项全部为必需依赖；含 `pypdf`、`latex2mathml`、`markdown-it-py`、`mdit-py-plugins` 与两个 provider SDK |
| `wenyi-cli`（`packages/cli`） | 3（`typer`、`rich`、`python-dotenv`） | `wenyi-core` | 51 / 53 | 51（49） | 3 项由 `hatch_build.py` 元数据钩子动态写入（`dynamic = ["version", "dependencies"]`），另有 `wenyi-core==<version>` |
| `wenyi-backend`（`packages/backend`） | 2（`fastapi`、`python-multipart`） | `wenyi-core` | 49 / 51 | 49（47） | 不含 PG/Redis/Arq/keyring |
| `wenyi-api`（`apps/api`） | 5（`uvicorn[standard]`、`psycopg[binary]`、`psycopg-pool`、`arq`、`redis`） | `wenyi-backend` | 65 / 68 | 65（61） | Web 部署栈专属闭包 |
| `wenyi-desktop`（`apps/desktop/backend`） | 2（`uvicorn[standard]`、`keyring`） | `wenyi-backend` | 67 / 70 | 67（59） | Desktop sidecar 的安装闭包 |
| 根 `wenyi`（虚拟 workspace） | 0 外部运行时（仅 `wenyi-cli`） | `wenyi-cli` | — | dev 组导出 41（39） | `package = false`；`dev` 组直接声明 10 项；dev 导出只覆盖 dev 组闭包 |

- `uv.lock` 共 **114** 个 package 条目 = **5** 个可编辑 workspace 包 + **1** 个虚拟根 `wenyi` + **108** 个 registry 包；共 114 个唯一名称，**0 个多版本包**（每个名称唯一版本）。
- 直接外部运行时声明去重后为 **27 个名称**；根 `dev` 组新增 9 个不重叠名称（`httpx2` 已在 core 运行时声明中），全仓直接外部声明合计 **36 个唯一名称**（含 5 条 workspace 内部边与 38 条外部声明边）。[VERIFIED]
- 全部 `pyproject.toml` 要求 `requires-python >=3.10`（`uv.lock` 同）；当前锁的运行时/开发集合按 win32 + CPython 3.12 评估时，`runtime-wenyi-desktop` 有 8 个 pin 被 marker 排除（`backports-tarfile`、`exceptiongroup`、`httpx2-jsfetch`、`importlib-metadata`、`jeepney`、`secretstorage`、`uvloop`、`zipp`），`runtime-wenyi-api` 排除 4 个（`async-timeout`、`exceptiongroup`、`httpx2-jsfetch`、`uvloop`），其余运行时导出各排除 2 个，`dev-root` 排除 2 个。[VERIFIED，按 `packaging.markers` 评估]
- Stage 5 实验区已有 `requirements-stage5.txt`：**324 行**，其中 **108 行 pin**、**216 行注释/空行**，108 个唯一名称；对应 win32 + CPython 3.12 适用 **99** 行。它与“全部 workspace 包 + dev 组”的并集一致（108 = 108 个 registry 包），**不是**运行时专用清单。[VERIFIED]

### 2.2 共享度、重叠与重复

- 108 个 registry 包中：**80** 个出现在至少一个运行时闭包，**28** 个只属于 dev/构建/测试工具闭包（`pytest`、`ruff`、`pyright`、`pre-commit`、`hatchling`、`hatch-vcs`、`python-docx` 等）。[VERIFIED]
- 运行时共享度（registry 包，按 5 个运行时根 `wenyi-core/cli/backend/api/desktop` 计）：**44** 个被全部 5 个根闭包共享；1 个出现在 4 个根（`annotated-doc`）；6 个出现在 3 个根（`fastapi`、`starlette`、`python-multipart`、`python-dotenv`、`opentelemetry-api`、`colorama`）；5 个出现在 2 个根（`uvicorn`、`click`、`httptools`、`watchfiles`、`uvloop`）；24 个只出现在 1 个根（Web 的 `psycopg`/`psycopg-binary`/`psycopg-pool`/`arq`/`redis`/`hiredis`/`pyjwt`/`tzdata` 等；CLI 的 `typer`/`rich`/`pygments`/`shellingham`；Desktop 的 `keyring`/`jaraco-*`/`pywin32-ctypes`/`secretstorage` 等）。[VERIFIED]
- 被最多父包引用的 registry 包（`uv.lock` 依赖边计数，含可选/额外依赖边）：`typing-extensions` 23、`anyio` 7、`packaging` 5、`idna` 4、`pydantic` 4、`tomli` 4、`certifi`/`colorama`/`h11`/`markdown-it-py`/`pyyaml`/`requests` 各 3。[VERIFIED]
- 并存/重叠点（非重复版本）：`httpx`（0.29.0，`wenyi-core` 与 `google-genai` 使用）与 `httpx2`（2.14.0，`wenyi-core`、`openai` 使用）两套 HTTP 传输栈同时存在；`httpx`/`httpx2` 各自带 `httpcore`/`httpcore2`。`opentelemetry-api` 由 `fastapi` 带入；`cryptography` 由 `google-auth` 直接依赖（同时可被 `pypdf` 导入期使用）；`requests` 由 `google-genai` 与 `tiktoken` 带入。[VERIFIED，来自 `uv.lock` 边]

### 2.3 关键锁定版本（VERIFIED，`uv.lock`；与生产包 dist-info 对照见 §7）

| 领域 | 包与锁定版本 |
| --- | --- |
| Provider / LLM | `openai 3.60.0`、`google-genai 2.33.0`、`google-auth 2.56.2`、`httpx 0.29.0`、`httpx2 2.14.0`、`httpcore 1.0.9`、`httpcore2 2.14.0`、`tenacity 9.1.4`、`json-repair 0.64.9`、`websockets 16.1` |
| 数据/模型 | `pydantic 2.14.4`、`pydantic-core 2.50.5`、`pyyaml 6.0.4`、`regex 2026.9.10`、`tiktoken 0.14.0` |
| EPUB/PDF/HTML | `beautifulsoup4 4.15.0`、`lxml 6.2.1`、`pypdf 7.2.0`、`latex2mathml 3.81.1`、`markdown-it-py 4.3.0`、`mdit-py-plugins 0.7.0`、`soupsieve 2.8.4` |
| Backend/Desktop | `fastapi 0.162.5`、`starlette 1.3.1`、`uvicorn 0.51.0`、`python-multipart 0.0.32`、`keyring 25.7.0`、`cryptography 49.0.0`、`opentelemetry-api 1.45.2`、`click 8.4.2` |
| Web 专属 | `psycopg 3.3.4`、`psycopg-binary 3.3.4`、`psycopg-pool 3.3.3`、`redis 5.3.1`、`arq 0.28.0`、`hiredis`（经 `redis[hiredis]`） |
| Dev/构建 | `pytest 9.2.0`、`pytest-xdist 3.8.0`、`pytest-rerunfailures 16.7`、`ruff 0.17.6`、`pyright 1.1.414`、`pre-commit 4.6.2`、`python-docx 1.2.0`、`hatchling 1.32.4`、`hatch-vcs 0.5.0`、`tomli 2.5.0`、`setuptools 84.0.0` |

---

## 3. JavaScript 依赖计数（VERIFIED，清单/锁静态统计）

| 清单/位置 | 运行时 `dependencies` | `devDependencies` | 备注 |
| --- | ---: | ---: | --- |
| 根 `package.json`（`.`） | 0 | 5 | `@tauri-apps/cli`、`github-slugger`、`openapi-typescript`、`typescript`、`vitepress`；无根运行时依赖 |
| `apps/desktop/frontend` | 11（含 2 个 workspace 链接） | 11 | 运行时含 React 19、TanStack Query、react-router-dom、react-markdown、remark-gfm、mdast-util-to-string、sonner 等；2 个链接为 `@wenyi/shared-schema`、`@wenyi/ui` |
| `apps/web` | 6（含 1 个 workspace 链接） | 10 | 运行时含 `@wenyi/ui` 链接 |
| `packages/ui` | 19（含 1 个 workspace 链接） | 4 | 含共享页面/Radix/TanStack Virtual 等；workspace 链接为 `@wenyi/shared-schema` |
| `packages/shared-schema` | 0 | 0 | 仅生成类型的包 |

- 直接声明合计 **36 条运行时**（其中 4 条为 workspace 链接，32 条外部）与 **30 条 dev** 依赖声明；`pnpm-lock.yaml`（lockfileVersion 9.0）含 **5 个 importer**、**518 个 package key**、**518 个 snapshot**、**512 个唯一包名**。[VERIFIED]
- 多版本包名 **6** 个（各 2 个版本）：`@rolldown/pluginutils`（1.0.0-rc.3 / 1.1.1）、`@types/unist`（2.0.11 / 3.0.3）、`glob-parent`（5.1.2 / 6.0.2）、`picomatch`（2.3.2 / 4.0.7）、`typescript`（5.9.3 / 7.0.2）、`vite`（5.4.21 / 8.4.0）。[VERIFIED]
- 仓库没有 `node_modules`，未安装/构建前端；JS 安装体积与前端构建产物大小 **UNKNOWN**。Stage 5 环境中的 `node` 为 v24.22.1，而 `package.json` 的 engines 要求 `^26.13.0`；未运行前端构建。[VERIFIED 工具版本]

---

## 4. Rust 依赖计数（VERIFIED，锁文件静态统计；未构建）

| 锁文件 / crate | 总 package 数 | workspace 成员 | registry 包 | 唯一名称 | 多版本名称（额外版本数） | 从 workspace 成员可达 | Cargo.toml 直接声明 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 根 `Cargo.lock` / `wenyi-desktop`（Tauri 宿主） | 550 | 1（`wenyi-desktop 0.0.0`） | 549 | 504 | **38**（46 个额外版本） | 550/550 | 12 `dependencies` + 2 `build-dependencies` + 平台条件 16 条（`cfg(unix)` 1、linux 3、macos 5、windows 5、not-windows 2） |
| `packages/core/rust/Cargo.lock` / `wenyi-core-native`（`_epub_native` cdylib） | 116 | 1（`wenyi-core-native 0.0.0`） | 115 | 115 | **1**（`syn` 2.0.119 / 3.0.10；额外 1） | 116/116 | 18 `dependencies` + 1 `build-dependencies` |

- `wenyi-desktop` 锁内直接依赖名为 27 个（含 `tauri-build` 构建依赖，以及跨平台条件合并后的 `reqwest`、`tauri-plugin-updater` 等）；`Cargo.toml` 的 30 条声明中 `reqwest` 与 `tauri-plugin-updater` 各在 Windows 与 not-windows 目标下声明一次。[VERIFIED]
- 多版本较多的 crate 示例：`base64`（0.21.7 / 0.22.1 / 0.23.1）、`getrandom`（0.2.17 / 0.3.4 / 0.4.3）、`jni`（0.21.1 / 0.22.4）、`indexmap`（1.9.3 / 2.14.2）、`hashbrown`（0.12.3 / 0.17.1）。完整 38 个名称见 `lab/packaging/dependency_inventory.json`。[VERIFIED]
- `wenyi-core-native` 直接依赖：`anyhow`、`base64`、`chardetng`、`encoding_rs`、`flate2`、`html5ever`、`indexmap`、`lopdf`（=0.47.0）、`percent-encoding`、`pyo3`（=0.29.2，abi3-py310）、`quick-xml`（=0.41.0）、`rayon`、`regex`、`roxmltree`、`serde`、`serde_json`、`sha2`、`zip`（=2.6.1）以及构建依赖 `pyo3-build-config`。[VERIFIED]
- 本机 `cargo`/`rustc` 不在 PATH（见 [PACKAGING_BASELINE](PACKAGING_BASELINE.md) §4），没有 Rust 产物大小或编译时间测量。[VERIFIED 缺失]

---

## 5. Stage 5 实验区 venv 的已安装包占用（实测，仅磁盘 RECORD 字节）

> 这是**实验区 venv**（含 dev/测试/构建工具、可编辑 workspace 包与 `PYTHONPATH` overlay）的实测，不是 wheel、不是 PyInstaller sidecar、不是安装器大小。

- 共 **104** 个 distribution；`RECORD` 列出的文件字节合计 **151,723,479 B = 144.70 MiB**（文件存在性逐项检查；缺失/未列出的路径不计）。5 个 workspace 包在 venv 中为可编辑/链接安装，`RECORD` 文件字节为 0，源码经 `lab/src` overlay 与仓库路径解析，未计入该总量。[VERIFIED]

**Top 15 最大 distribution：**

| 排名 | 包 | 版本 | MiB | 说明 |
| ---: | --- | --- | ---: | --- |
| 1 | `ruff` | 0.17.6 | 26.15 | dev 工具二进制 |
| 2 | `pyright` | 1.1.414 | 19.47 | dev 类型检查器（5,447 文件） |
| 3 | `psycopg-binary` | 3.3.4 | 13.54 | Web 专属（`psycopg[binary]`） |
| 4 | `cryptography` | 49.0.0 | 9.98 | Google Auth / pypdf 等使用 |
| 5 | `openai` | 3.60.0 | 9.31 | Provider SDK（运行时懒加载） |
| 6 | `lxml` | 6.2.1 | 8.70 | bs4 XML/HTML 解析后端 |
| 7 | `pydantic_core` | 2.50.5 | 5.87 | pydantic 原生核心 |
| 8 | `google-genai` | 2.33.0 | 5.59 | Gemini Provider SDK（运行时懒加载） |
| 9 | `virtualenv` | 21.7.10 | 5.51 | dev 工具（pre-commit） |
| 10 | `Pygments` | 2.20.0 | 4.35 | 经 `httpx._main`/rich 间接使用 |
| 11 | `setuptools` | 84.0.0 | 2.65 | 构建工具链 |
| 12 | `tiktoken` | 0.14.0 | 2.39 | 原生扩展 + 代码（词表缓存另计，见打包基线） |
| 13 | `pydantic` | 2.14.4 | 1.90 | 模型/JSON 校验 |
| 14 | `pypdf` | 7.2.0 | 1.76 | PDF 读写 |
| 15 | `python-docx` | 1.2.0 | 1.48 | 仅 dev 测试夹具 |

**关键运行时依赖单项（MiB，RECORD 字节）：**

| 包 | MiB | 包 | MiB | 包 | MiB |
| --- | ---: | --- | ---: | --- | ---: |
| `openai` | 9.307 | `google-genai` | 5.595 | `google-auth` | 0.874 |
| `pydantic` + `pydantic_core` | 1.899 + 5.870 | `httpx` / `httpx2` | 0.326 / 0.436 | `httpcore` / `httpcore2` | 0.275 / 0.291 |
| `pypdf` | 1.765 | `latex2mathml` | 0.392 | `markdown-it-py` + `mdit-py-plugins` + `mdurl` | 0.291 + 0.179 + 0.022 |
| `beautifulsoup4` | 0.388 | `lxml` | 8.697 | `tiktoken` | 2.390 |
| `fastapi` | 0.901 | `starlette` | 0.245 | `uvicorn` | 0.273 |
| `psycopg` + `psycopg-binary` + `psycopg-pool` | 0.698 + 13.536 + 0.123 | `redis` / `arq` | 1.109 / 0.123 | `keyring` | 0.143 |
| `cryptography` | 9.981 | `PyYAML` | 0.455 | `regex` | 1.142 |
| `json_repair` | 0.239 | `tenacity` | 0.083 | `websockets` | 0.682 |
| `requests` / `urllib3` | 0.224 / 0.413 | `opentelemetry-api` | 0.188 | `cffi` / `jiter` | 0.585 / 0.477 |
| `pytest` | 1.470 | `python-docx` | 1.480 | `hatchling` / `hatch-vcs` | 0.330 / 0.017 |

- 结论：venv 中最重的包主要是 dev 工具（`ruff`、`pyright`）和 Web 专属 `psycopg-binary`；但它们**不会**进入 Desktop sidecar 包。venv 大小不能与安装包大小直接比较。[INFERRED，与 [PACKAGING_BASELINE](PACKAGING_BASELINE.md) 的 `_internal` 清单对照]

---

## 6. 导入耗时与急切依赖基线（实测，实验区 overlay + venv，n=7 新进程）

- 单次 `import` 的 `perf_counter` 耗时（ms，7 次新进程；min / median / max）与 `sys.modules` 增量中命中的受关注第三方顶层包（不含标准库；`wenyi_core` 自身除外）。所有运行均成功，`watch` 集合在 7 次运行间完全一致。[VERIFIED，实验区条件]
- **所有被测导入均未在导入时加载**：`tiktoken`、`latex2mathml`、`markdown_it`、`mdit_py_plugins`、`openai`、`google`/`google.genai`。[VERIFIED，实验区 overlay]

| 导入目标（新进程内单条语句） | 耗时 ms：min / median / max | 新增模块数 | 急切加载的受关注包（`sys.modules` 增量） |
| --- | --- | ---: | --- |
| 基线 `pass` | 0.9 / **1.0** / 1.9 | 0 | — |
| `import wenyi_core` | 9.2 / **10.0** / 10.7 | 10 | `wenyi_core`（包入口为懒加载 `__getattr__`，无第三方包） |
| `import wenyi_core.formats.ingest.epub_reader` | 252.6 / **269.1** / 397.7 | 173 | `pydantic`、`pydantic_core`、`sqlite3`、`wenyi_core`；加载原生 `_epub_native` |
| `import wenyi_core.formats.markup.epub_dom` | 128.0 / **132.3** / 140.9 | 90 | `bs4`、`lxml`、`wenyi_core`；加载 `_epub_native` |
| `import wenyi_core.formats.assemble.epub_writer` | 386.4 / **394.0** / 424.7 | 280 | `bs4`、`lxml`、`pydantic`、`pydantic_core`、`sqlite3`、`wenyi_core` |
| `import wenyi_core.formats.ingest.segmenter` | 365.1 / **378.8** / 395.1 | 254 | `bs4`、`lxml`、`pydantic`、`pydantic_core`、`sqlite3`、`wenyi_core`；`tiktoken` 保持懒加载 |
| `import wenyi_core.formats.assemble.writer` | 666.4 / **675.7** / 726.9 | 513 | 同上 + `pypdf`、`cryptography`、`httpx`（以及实验区特有的 `click`/`rich`/`pygments`） |
| `import wenyi_core.formats.documents` | 680.9 / **707.8** / 779.8 | 524 | 同 `assemble.writer`；**不含** `openai`/`google`/`tiktoken`/`latex2mathml`/`markdown_it` |
| `import wenyi_core.engine` | 631.8 / **645.1** / 740.3 | 478 | `httpx`、`httpx2`、`json_repair`、`pydantic`、`pydantic_core`、`tenacity`、`yaml`、`click`、`rich`；无 `pypdf`/`bs4`/`lxml` |
| `from wenyi_core.llm.providers.openai import OpenAIClient` | 466.6 / **476.3** / 509.5 | 348 | `httpx`、`httpx2`、`pydantic`、`pydantic_core`、`tenacity`；**无 `openai`** |
| `from wenyi_core.llm.providers.gemini import GeminiClient` | 483.3 / **502.3** / 538.1 | 347 | 同上；**无 `google.genai`** |
| `import wenyi_core.pipeline.orchestrator` | 994.5 / **1075.0** / 1161.4 | 721 | `httpx`、`httpx2`、`json_repair`、`pydantic`、`pydantic_core`、`tenacity`、`yaml`、`pypdf`、`bs4`、`lxml`、`cryptography`、`click`、`rich` |
| `import wenyi_core.glossary.anki` | 261.2 / **263.5** / 287.3 | 174 | `pydantic`、`pydantic_core`、`sqlite3`；Anki 导出器仅标准库，无额外第三方包 |
| `import wenyi_backend.routers.glossary` | 1344.9 / **1402.3** / 1466.7 | 941 | `fastapi`、`starlette`、`anyio`、`opentelemetry`、`pypdf`、`bs4`、`lxml`、`httpx`、`httpx2`、`json_repair`、`tenacity`、`yaml`、`cryptography`、`pydantic`、`click`、`rich` |
| `import wenyi_backend.application` | 1294.8 / **1444.6** / 1514.0 | 969 | 同 glossary 路由，另含其余路由引入的依赖 |
| `import wenyi_desktop.main` | 1318.6 / **1359.9** / 1428.5 | 993 | 同 `backend.application` + `wenyi_desktop` |

**归因与注意事项（必须与上表一起读）：**

1. `formats.documents`、`formats.assemble.writer` 与 `pipeline.orchestrator` 在导入期加载 `pypdf` 与 `cryptography`：`documents.py` 顶层导入 `assemble.writer`，`writer.py` 顶层导入 `pdf_writer`/`pdf_links`，二者顶层 `from pypdf ...`；`pypdf` 自身在导入时尝试导入 `cryptography`（`pypdf._crypt_providers`）。`bs4` 在导入时加载 `lxml`（`bs4.builder._lxml`）。这些均有 `-X importtime` 日志与源码行双重证据。[VERIFIED]
2. `httpx` 0.29.0 的 `__init__.py` 会 `try: from ._main import main except ImportError`，而 `_main` 顶层导入 `click`、`pygments`、`rich`。实验区 venv 装有这些包，所以导入 `httpx` 时 `click`/`rich`/`pygments` 也被加载；**冻结的 Desktop sidecar 生产包 PYZ 中 `rich=0`、`pygments=0`、`typer=0`，但 `click` 有 16 个模块**（见 [PACKAGING_BASELINE](PACKAGING_BASELINE.md)），因此生产环境该可选 CLI 路径会在导入 `click` 之后因缺少 `rich`/`pygments` 失败并被 `except ImportError` 吞掉。冻结进程中的 `sys.modules` 未直接测量；上表的 `click`/`rich` 组合是实验区 venv 现象，不能原样套用到安装包。[VERIFIED 源文件/包内容；冻结运行期 `click` 加载为 INFERRED]
3. `latex2mathml`、`markdown-it-py`、`mdit-py-plugins` 只在 `wenyi_core/formats/ingest/mineru_epub.py` 模块级导入，而 `mineru_epub` 由 `pdf_reader.convert_pdf_to_epub` 在函数内懒加载；`tiktoken` 由 `text/tokens.py` 在函数内懒加载；`openai` 由 `_openai_compatible.py`/`opencode_go.py` 函数内懒加载；`google.genai` 由 `gemini.py` 函数内懒加载。因此它们没有出现在上表任何被测导入的 `sys.modules` 增量中。[VERIFIED，源码 + 运行期 `sys.modules`]
4. `wenyi_backend.routers.glossary` 导入链经 `routers.dependencies → source_view → wenyi_core.pipeline`（包入口 `__init__` 导入 `Orchestrator`）→ `pipeline.orchestrator → ... → finalize.finalization → run.selection → formats.documents → assemble.writer → pdf_writer` 把 `pypdf`、`bs4`、`lxml` 等一并带入；这是后端/Desktop 启动导入占用偏高（~1.4 s）的主要来源之一。[VERIFIED，静态最短路径 + 运行期 `sys.modules`]
5. 计时含新解释器启动后的模块加载，OS 文件缓存已热；`-X importtime` 的 `self/cumulative` 行保存在 `lab/packaging/importtime/`。实验区 Python 3.12.10 的 venv 启动有 `sitecustomize`/`_virtualenv` 额外开销（`formats.documents` 的单次 importtime 日志显示 `site` 累计约 22 ms），上表围绕 import 语句计时不包含该启动阶段。冻结包启动计时见 [PACKAGING_BASELINE](PACKAGING_BASELINE.md) §3。

---

## 7. 版本对照与审计说明

- **生产包与锁版本对照**：installed production bundle（v1.11.0）`_internal` 中 12 个 `.dist-info` 记录的版本与当前 `uv.lock` 全部一致（`click 8.4.2`、`cryptography 49.0.0`、`httpcore2 2.14.0`、`httpx2 2.14.0`、`keyring 25.7.0`、`latex2mathml 3.81.1`、`opentelemetry-api 1.45.2`、`pydantic 2.14.4`、`websockets 16.1`，以及 `wenyi-core/backend/desktop 1.11.0`）。其余未带 dist-info 的包只能通过 PYZ 模块与文件存在性确认，版本一致性为 INFERRED。[VERIFIED / INFERRED]
- **基线关系**：仓库 HEAD 为 `f85d2229`（`v1.11.0-1-gf85d2229`，比 `v1.11.0` 多 1 个提交）；生产包为 v1.11.0；未发现锁文件版本与生产包元数据冲突。`uv.lock` 中 workspace 包为可编辑 `version = None`，由 VCS 动态生成。[VERIFIED]
- **约束注意**：`lxml>=5.0,!=6.2.0`（避开 6.2.0 的 BeautifulSoup 命名空间回归；当前锁 6.2.1）；`mdit-py-plugins>=0.7,<0.8`、`markdown-it-py>=4,<5`、`latex2mathml>=3.81.1,<4` 均锁在范围内；`pypdf>=6.14.2` 实际 7.2.0。Python 锁中无重复版本；Rust/JS 存在多版本（见 §3、§4）。[VERIFIED]
- **审计范围限制**：未运行 `pip-audit`/OSV/`cargo audit`/网络漏洞数据库查询，未做许可证全文审计（只确认包内 `licenses/`、`THIRD_PARTY_NOTICES.md`、Rust std 许可证存在性）；因此**不声明任何 CVE/许可证结论**。[UNKNOWN]
- **Stage 4 文档待测项的状态**：[DEPENDENCY_REMOVAL_IMPACT](../feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md) 中列为“需测量”的 sidecar 大小/启动、导入副作用、Python 锁传递闭包已在本阶段测得；CLI onefile、wheel/sdist、Tauri 安装器、Web 镜像、前端构建产物仍 **UNKNOWN/未构建**（原因见 [PACKAGING_BASELINE](PACKAGING_BASELINE.md)）。注意 [DEPENDENCY_REMOVAL_IMPACT](../feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md) 中“live 代码未直接导入 `lxml`”的表述只对“直接导入”成立：`bs4` 导入时会加载 `lxml`（见 §6 与 [EPUB_CORE_DEPENDENCY_ANALYSIS](EPUB_CORE_DEPENDENCY_ANALYSIS.md)），不能把 `lxml` 当作未使用依赖。[CONFLICTING → 已由实测澄清]

---

## 8. 限制与复现入口

- 实验区 venv 与冻结生产包不是同一集合：venv 有 dev 工具（`ruff`/`pyright`/`pytest`/`python-docx` 等）和 CLI 包，冻结包不含；反之冻结包包含 tier-2 原生扩展与 PYZ 压缩代码。**两者的大小、导入耗时与 `sys.modules` 结果都不可直接互相替代**。[VERIFIED]
- 导入计时只反映本机（Windows 11 x64、CPython 3.12.10、文件缓存已热）的冷进程-热缓存条件；未测量冻结进程内 Python 级 `sys.modules`、常驻内存或完整翻译运行耗时。[UNKNOWN]
- `uv export` 仅用于生成实验区临时闭包文件，未改动仓库；marker 评估使用 `packaging` 库而非 uv 解析器，具体平台适用数以导出文件与 marker 为准（与导出 pin 行数分别列出）。[VERIFIED]
- 复现脚本/结果：`measure_bundles.py`→`bundle_baseline.json`、`pyinstaller_archive_scan.py`→`sidecar_archive.json`、`dependency_inventory.py`→`dependency_inventory.json`、`measure_venv.py`→`venv_footprint.json`、`import_benchmark.py`→`import_baseline.json`、`measure_sidecar.py`→`sidecar_startup.json`、`static_import_scan.py`→`static_import_scan.json`、`build_environment.py`→`build_environment.json`（均在 `lab/packaging/`，不在仓库内）。

---

## 9. 交叉引用

- 同组 Stage 5 文档：[PACKAGING_BASELINE](PACKAGING_BASELINE.md)、[EPUB_CORE_DEPENDENCY_ANALYSIS](EPUB_CORE_DEPENDENCY_ANALYSIS.md)
- Stage 4 依赖与隔离规划：[DEPENDENCY_REMOVAL_IMPACT](../feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md)、[OPTIONAL_COMPONENT_ISOLATION](../feature-pruning/OPTIONAL_COMPONENT_ISOLATION.md)、[EPUB_FOCUSED_PRODUCT_ARCHITECTURE](../feature-pruning/EPUB_FOCUSED_PRODUCT_ARCHITECTURE.md)、[FEATURE_PRUNING_MATRIX](../feature-pruning/FEATURE_PRUNING_MATRIX.md)
- Stage 3 工程事实：[DEVELOPMENT_AND_DEPLOYMENT](../../knowledge/engineering/DEVELOPMENT_AND_DEPLOYMENT.md)、[TESTING_AND_CI](../../knowledge/engineering/TESTING_AND_CI.md)、[DESKTOP_COMPONENTS](../../knowledge/components/DESKTOP_COMPONENTS.md)、[EXTERNAL_INTEGRATIONS](../../knowledge/components/EXTERNAL_INTEGRATIONS.md)
- 审计入口：[MAINTAINABILITY_REVIEW](../MAINTAINABILITY_REVIEW.md)、[STABILITY_REVIEW](../STABILITY_REVIEW.md)、[COUPLING_ANALYSIS](../dependency-analysis/COUPLING_ANALYSIS.md)
