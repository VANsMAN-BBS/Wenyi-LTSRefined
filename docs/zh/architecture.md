# 架构

Wenyi Personal 是自包含的 Windows 桌面应用。Tauri 壳在私有回环端口启动内置 Python sidecar，并管理其生命周期。WebView 前端通过该本地 HTTP API 与原生 IPC 命令与 sidecar 通信，不需要外部守护进程。

```text
apps/desktop/frontend  ──HTTP/IPC──>  apps/desktop/src (Tauri/Rust)
                                             │
                                             ▼
                                  wenyi_desktop sidecar
                                  (catalog + loopback API)
                                             │
                                             ▼
                 wenyi_backend contracts/services ──> wenyi_core
                                             │
                                             ▼
                              EPUB engine, Review, glossary,
                              SQLite state, project locks
```

## 数据归属

- 应用目录：`catalog.sqlite3` 保存项目注册、位置、任务、导出和全局设置。凭据只保存引用和模式，从不保存明文密钥。
- 项目状态：每个项目拥有 `state.sqlite3`，保存章节、Review 产物、用量、事件与固定术语快照。项目写入者持有 OS 文件锁；不同项目使用独立锁，可并发运行。
- 共享术语库：`glossary/catalog.sqlite3` 独立保存术语库与项目链接，不受项目删除影响。
- 文件系统：原始 EPUB 副本与导出文件位于项目目录；数据根目录与安装目录分离。

## 可靠性

SQLite 状态使用 WAL、短事务、完整性保护与原子产物写入。任务在准入时固定术语快照；续跑复用该快照，并把任务新抽取的术语保存在独立 overlay 中。Review 读取一致快照，生成精简列表响应；Autofix 仅通过可恢复索引发布修改。强制终止进程会释放 OS 锁并回滚未提交事务，同时保留已提交译文。

## 产品范围

仅支持 EPUB。仓库有意不包含 CLI、Web API/服务端、PostgreSQL、Redis/Arq、Docker、公开 SDK 发布、Linux/macOS 桌面包、独立非 EPUB 导入器/导出器、Anki 导出、自动更新与自动备份。由 EPUB 内部标记、CSS、图片与版式回填共享的 HTML 渲染模块继续保留。
