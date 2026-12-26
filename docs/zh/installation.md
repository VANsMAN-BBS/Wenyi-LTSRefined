# 安装

Wenyi Personal 以 Windows x64 NSIS 安装包发布。用户机器无需安装 Python、Node.js、Docker、PostgreSQL、Redis 或后台服务。

Wenyi Personal 使用独立的产品身份（`Wenyi Personal`、`org.wenyi.personal`）、安装/卸载注册、快捷方式与数据根目录（`%LOCALAPPDATA%\WenyiPersonal\Desktop`）。它可以与已有的上游 Wenyi / Wenyi Desktop 安装共存；两个产品不会覆盖或删除彼此的程序文件、注册表项、快捷方式或用户数据。

1. 从 [GitHub Releases](https://github.com/VANsMAN-BBS/Wenyi-LTSRefined/releases) 下载最新的 `Wenyi Personal_<version>_x64-setup.exe`。
2. 运行安装程序。如不希望安装到默认的当前用户目录 `%LOCALAPPDATA%\Programs\Wenyi Personal`，可选择程序目录。
3. 可选：使用 `--data-dir "D:\Wenyi Data"` 启动已安装应用，将项目、日志与设置放在默认位置之外。数据目录独立于程序目录。
4. 启动 Wenyi Personal 并选择 `.epub` 文件创建项目。

安装包包含 Python 引擎 sidecar、原生 EPUB 扩展、tiktoken 词表和许可证声明。Wenyi Personal 需要 Microsoft Edge WebView2 Runtime；缺失时安装程序会运行 bootstrapper。

Wenyi Personal 不包含自动更新器。升级时请手动运行较新的安装包。
