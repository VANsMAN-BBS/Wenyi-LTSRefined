# 测试

所有自动化测试均为离线确定性测试，使用 `FakeClient` 与临时目录，不需要 API Key、PostgreSQL、Redis、Docker 或网络访问。

## Python

在仓库根目录运行：

```powershell
uv sync --locked --all-packages --group dev
uv run --no-sync pytest -q -n auto
```

覆盖范围包括 EPUB 导入/导出与原生标记、翻译批次与续跑、注释对齐、Review/Autofix、术语库与任务固定项、SQLite 存储与项目锁、Desktop 目录/凭据/路径、本地 HTTP 路由与前端契约 schema。

部分测试通过仅用于测试的适配器从短文本构造合成项目测试数据；生产解析器仅接受 EPUB。新测试应使用 `apps/desktop/backend/tests` 中的 EPUB 测试夹具或直接创建 EPUB。

## 前端

```powershell
pnpm -C apps/desktop/frontend typecheck
pnpm -C apps/desktop/frontend build
pnpm -C apps/desktop/frontend typecheck:tests
pnpm test:frontend-boundaries
cd apps/desktop/frontend
pnpm test:e2e
```

如果默认 Playwright 浏览器缓存不可写，请在运行 Playwright 前将 `PLAYWRIGHT_BROWSERS_PATH` 设置为检出目录或实验室目录中的可写缓存。

## 打包检查

```powershell
pnpm desktop:build --bundles nsis
uv run --no-project python scripts/dev/desktop_pe.py target/release/wenyi-desktop.exe
```

Sidecar 构建自身会验证元数据、许可证、原生扩展、握手、离线 EPUB 解析/预览、关闭与启动失败路径。发布前还应将安装程序安装到可丢弃的 Windows 用户配置中执行端到端验证。
