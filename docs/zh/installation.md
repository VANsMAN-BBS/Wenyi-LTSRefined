# 安装

Wenyi Desktop 以 Windows x64 NSIS 安装包发布。用户机器无需安装 Python、Node.js、Docker、PostgreSQL、Redis 或后台服务。

1. 从 [GitHub Releases](https://github.com/VANsMAN-BBS/Wenyi-LTSRefined/releases) 下载最新的 `Wenyi Desktop_<version>_x64-setup.exe`。
2. 运行安装程序。如不希望安装到默认的当前用户目录 `%LOCALAPPDATA%\Programs\Wenyi Desktop`，可选择程序目录。
3. 可选：使用 `--data-dir "D:\Wenyi Data"` 启动已安装应用，将项目、日志与设置放在默认位置之外。数据目录独立于程序目录。
4. 启动 Wenyi Desktop 并选择 `.epub` 文件创建项目。

安装包包含 Python 引擎 sidecar、原生 EPUB 扩展、tiktoken 词表和许可证声明。Wenyi Desktop 需要 Microsoft Edge WebView2 Runtime；缺失时安装程序会运行 bootstrapper。

Wenyi Desktop 不包含自动更新器。升级时请手动运行较新的安装包。
