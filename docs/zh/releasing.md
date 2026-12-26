# 发布说明与流程

Wenyi Personal 以 Windows x64 NSIS 安装包发布。不包含自动更新器，也不执行自动数据库备份。一次发布包含：

- NSIS 安装程序（`Wenyi Personal_<version>_x64-setup.exe`）；
- 校验和文件；
- 对应仓库标签与 GitHub Release 说明。

## 打标签前

1. 确认工作树只包含已评审的产品文件（不包含本地数据库、图书、凭据、构建产物、缓存或私有审计报告）。
2. 运行 Python 测试、Ruff 检查、前端 typecheck/build、边界测试、Playwright E2E 与 Rust 检查。
3. 提交已评审源码，在该提交上创建版本标签，然后使用 `pnpm desktop:build --bundles nsis` 构建安装程序。发布构建要求工作树干净且 `HEAD` 上存在精确版本标签；应用、sidecar、安装程序文件名与发布资产统一使用标签派生的版本。`v1.12.0-beta.1` 这类预发布标签会发布为 Pre-release。
4. 在干净的 Windows 用户配置中检查 `desktop_pe.py`、sidecar 验证输出与安装程序：安装、启动、导入 EPUB、使用已配置 provider 翻译、暂停/续跑、Review、导出并卸载，同时确认所选数据目录被保留。
5. 将安装程序、SHA-256 校验文件与 SBOM 发布到对应的 GitHub Release。不得用同一已发布版本标签对应不同源码构建，也不得静默覆盖已发布资产。

除非发布操作者提供签名凭据，否则发布构建未签名。手动安装升级会覆盖程序文件，同时保留程序目录之外的用户数据。
