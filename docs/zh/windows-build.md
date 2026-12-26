# Windows x64 构建

唯一构建入口会依次构建 Desktop 前端、隔离 Python sidecar、Rust Tauri 二进制与 NSIS 安装程序：

```powershell
pnpm desktop:build --bundles nsis
```

`scripts/dev/desktop.mjs` 从标签/Git/hatch-vcs 解析版本，构建前端，在隔离的临时 `uv` 环境中运行 `scripts/dev/desktop_sidecar.py`，验证 sidecar 包与协议冒烟测试，然后调用 Tauri CLI。安装程序构建会拒绝脏工作树或没有精确标签的提交，避免同一版本标识对应不同源码。Tauri 会将 NSIS 缓存到 `target/.tauri`，因为 `apps/desktop/tauri.bundle.conf.json` 启用了 `useLocalToolsDir`。

输出：

```text
target/release/wenyi-desktop.exe
target/release/bundle/nsis/Wenyi Personal_<version>_x64-setup.exe
apps/desktop/sidecar/wenyi-engine/   (暂存的 sidecar 资源；构建产物)
```

Sidecar 构建通过 `packages/core/hatch_build.py` 编译 `packages/core/rust`，并在隔离构建环境中安装 PyInstaller。打包后的引擎包含原生 EPUB 扩展、第三方声明、许可证文件与 tiktoken 词表，不包含 PostgreSQL、Redis、CLI 或 Web API 包。

如果构建机在 `.scratch/cargo/bin` 与 `.scratch/rustup/toolchains` 下有工作区本地 Rust 工具链，`scripts/dev/desktop.mjs` 会直接使用，而不修改调用者的全局 Rust 设置。也支持普通用户级 `rustup` 安装。

## 可选验证

```powershell
uv run --no-project python scripts/dev/desktop_pe.py target/release/wenyi-desktop.exe
uv run --no-project python scripts/dev/desktop_installer_smoke.py
```

安装器冒烟脚本会在可丢弃的 Windows 用户配置中测试隔离安装位置、用户数据保留与卸载行为。
