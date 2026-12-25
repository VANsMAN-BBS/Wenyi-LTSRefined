# 开放问题与待验证实验（OPEN_QUESTIONS_AND_EXPERIMENTS）

> 状态：Stage 3 研究笔记（**UNKNOWN/待验证；本阶段未运行任何实验/测试/外部服务**）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 规则：这里记录尚未通过只读源码确认的事实与验证方法；未经验证的结论不得写成 `VERIFIED`。任何需要真实模型/外部服务/可能产生费用或数据变化的实验，未经用户授权不得执行。

## 1. 高优先级验证项（与 TD 关联）

| ID | 假设/未确认点 | 当前证据状态 | 最小验证方法（未来获授权） | 风险/成本 | 关联 |
| --- | --- | --- | --- | --- | --- |
| Q-01 | 两个活跃 `UsageCoordinator` 共享同一 `UsageTracker` 交替 flush 会重复计入用量；或 `prepare_usage_commit` 后异常窗口会重放 | `INFERRED`（代码路径推导；现有测试未覆盖） | 纯离线单元测试：Fake/内存 `UsageSource` 实现 `usage_summary`，两个 coordinator 共享同一 source，交错 `record`/`flush`；分别覆盖各异常注入点；File/SQLite 临时目录 + 可选隔离 PG | 低（无外部调用）；需要先写测试，不改业务代码前可在临时分支/副本 | TD-03 |
| Q-02 | 术语抽取 provider 失败（429/超时/坏 JSON）经 `_ask_json(default=[])` 静默为 `[]` 且批次完成键仍记录；续跑不再重试 | `INFERRED/代码路径明确` | FakeClient 在 `glossary.extract` 返回可重试错误；运行最小翻译批次 fixture（临时目录），检查 `events.jsonl`/`batch_glossary_extracted`/`extracted`/术语库；不调用真实模型 | 低（离线） | TD-02 |
| Q-03 | Web 删除在 rmtree 部分完成后崩溃/失败，PG 行仍存在且 `initialized=true`，项目损坏 | `INFERRED`（代码顺序；无真实 PG 崩溃测试） | 隔离 PG + 临时 DATA_DIR：Monkeypatch/故障注入令 rmtree 中途抛错或进程终止，重启/重试删除，检查列表/读取/导出行为；需真实 PG 环境 | 中（测试数据库/文件系统，不可用生产数据） | TD-04 |
| Q-04 | PostgreSQL 会话 advisory lock 在跨 `PostgresStorage` 实例同线程重入会自阻塞；现有路径是否可达 | `INFERRED`；审计未找到当前可达路径 | 隔离 PG：adapter A 取 `lock()`，同线程 adapter B 尝试同 scope（设超时/取消以避免挂死）；再扫描所有生产调用点确认是否存在嵌套 | 中（需要真实 PG/超时控制） | TD-11、TD-04 |
| Q-05 | `Orchestrator.run_steps` translate→review/assemble 之间锁释放窗口可导致另一写者（API/CLI/编辑）进入或覆盖 | 部分 `VERIFIED`（锁释放代码事实）；影响 `INFERRED` | 内存/File fake storage 统计锁计数与临界区；并发线程启动第二 runner/编辑请求（注意 API 常规编辑受 project_write 阻塞）；实际用户可见并发需集成测试 | 中（测试环境；注意不产生真实数据） | TD-10 |
| Q-06 | 空 target 导出回退源文在实际各格式 writer 的端到端效果 | 代码事实 `VERIFIED`（`_seg_text`/`project.rs`/`_fillback_text`）；格式级组合 `INFERRED` | 构造临时书状态（空串、空白、None 三态）导出 EPUB/HTML/DOCX/TXT/PDF，检查文本/语言侧；需 DOCX/PDF 查看工具；不改代码 | 低-中（临时文件；PDF BabelDOC 需 fake bridge/不调用外部） | TD-17 |
| Q-07 | SQLite 修订历史时间戳按本地偏移文本排序在不同时区/DST 下错序 | `INFERRED`（代码事实 + 推断） | SQLite 临时 DB 直接调用保存/读取接口注入不同 `created_at` 文本（如 `+09:00` vs `+00:00` 且跨日边界），检查 `load_segment_history` 顺序；不触真实数据 | 低（纯本地 SQLite 临时文件） | TD-15 |
| Q-08 | SQLite 每次新连接 `PRAGMA quick_check` 的耗时/项目列表放大倍率 | `INFERRED`（代码每次 `_open_connection` 调用；无测量） | 合成不同大小/页数 state.sqlite3 基准：打开/列表/读取耗时与 quick_check 次数；无生产数据 | 低（临时合成库） | TD-15 |
| Q-09 | BabelDOC 提取缓存双路径在同一 `source/` 下互相覆盖/不能复用 | `INFERRED`（代码两布局 + 调用点明确） | 隔离测试目录 + Fake Babeldoc bridge HTTP server（不连真实 BabelDOC）：pipeline `read_pdf_babeldoc` 与 SDK `_once` 交叉读写同 cache；不同 pages 并发/顺序读取断言 | 低-中（需要 fake server/fixture PDF） | TD-16 |
| Q-10 | 原生 `ADMISSION: Mutex` 串行化所有格式操作；EPUB 导出整书内存峰值 | 机制 `VERIFIED`（代码）；性能/内存 `UNKNOWN` | 合成多章多图 EPUB，跑并发/单任务导出，测量 RSS/CPU/墙钟；仅临时目录/合成文件；不涉真实书籍 | 中（可能大内存；需要隔离机器/资源限额） | TD-18 |
| Q-11 | DOCX 导出图片位置/页眉页脚/脚注/超链接丢失与 `_write_media` 字面 XML 依赖 | 代码事实 `VERIFIED`；Word/LibreOffice 表现 `INFERRED` | 生成/授权最小 DOCX fixture（行内图/表格图/页眉/超链接等），导出后用 LibreOffice headless 转换并解包比对 XML；不打开私有书籍；需办公套件或测试库 | 中（fixture 生成/办公工具；无外部 API） | TD-08 |
| Q-12 | Rust 写升级备份/Python 恢复的真实 roundtrip 与未来 schema 漂移 | `INFERRED`；无跨语言 fixture | 隔离临时数据根：Rust 生成 snapshot → Python 校验/恢复 → 回读验证；反向 Python backup-plan → Rust snapshot；需要受控的 Desktop backend 测试环境 | 中（不触碰真实 Desktop 数据根；需构建 Rust/运行 Python） | TD-07 |
| Q-13 | 前端 `chapterIssues` 在项目完成/恢复时不在失效表导致陈旧视图 | `INFERRED`（代码缺失映射） | 现有 E2E mock 框架下：完成/恢复事件触发后观察 `chapterIssues` 请求/显示；需运行 Playwright/Vite（测试环境） | 低-中（前端测试环境） | TD-31 |
| Q-14 | 真实打包 Tauri/WebView 更新/备份/原生保存/托盘/通知的端到端可靠性 | **UNKNOWN**（现有 E2E mock Tauri/HTTP；文档要求手动打包验收） | 在隔离 Windows 用户/临时数据根上构建并启动未签名/测试构建：一次 IPC 往返、关闭、单实例、更新备份/恢复演练；需要打包构建、桌面交互 | 高（构建重、GUI、证书/签名环境；需人工参与） | TD-32、TD-07、TD-27 |
| Q-15 | 模型/Reasoning 输出预算：`max_tokens` 是否与思考 token 共享上限、各 provider 实际行为 | 代码部分 `VERIFIED`（限额/字段在配置/请求/usage 中如何映射）；各供应商运行时语义 `UNKNOWN` | 先只读阅读各 provider SDK/协议文档（不改代码/不调用真实模型）；如需实测需获得明确授权并控制费用，当前禁止发起真实模型请求 | 真实调用=费用/外部风险，禁止未经授权 | TD-25、PROVIDER_LAYER 相关 |
| Q-16 | LLM 命中/拦截/流式异常时 usage 是否缺失或截断；JSON 修复行为实际分布 | 代码路径部分 `VERIFIED`；实际统计 `UNKNOWN`（无真实调用/无日志） | 使用已有离线 fake 响应/测试记录能验证的代码路径；真实 provider 统计需要用户提供已发生日志或单独授权实验 | 中-高（真实调用费用/隐私） | TD-24、PROVIDER_LAYER |
| Q-17 | `review_results.py` 等投影逻辑在真实混合失败/恢复序列下的分支行为 | 缺直接测试引用；分支代码 `VERIFIED` 但运行结果 `UNKNOWN` | 在临时交付/运行目录使用 FakeClient，覆盖 completed/partial/failed/interrupted、问题归一化/去重/排序；需先写用例（不改产品代码的测试分支/副本） | 低（离线） | TD-09、TD-26 |
| Q-18 | 插件清单/升级通道在当前上游仓库实际发布状态与签名能力 | `UNKNOWN`（本阶段禁止外部调用/未检查网络）；源码仅见 unsigned manifest URL | 只读浏览上游发布（若未来允许网络）；当前记录为待查；不能假设有计划/可签名 | 低（只读网络） | TD-05 |

## 2. 源码调查覆盖盲区（`UNKNOWN`，非缺陷断言）

- 未逐行阅读全部约 10 万行源码；`pipeline/` 个别服务（如 `customization.py`、`translation` 某些分支细节）、`i18n/data` 全部 69 个模板文本、`packages/ui/src/features` 全部组件、Rust 全部 FFI/安全细节、`packages/backend` 所有路由的组合路径未 100% 审阅；覆盖列表与缺口见 `../reports/stage3/SOURCE_COVERAGE.md`、`INVESTIGATION_GAPS.md`。
- 未运行任何测试/构建/服务/真实模型/商家 API；所有运行时性能/恢复/竞态结论需按 Q 表验证。

## 3. 实验执行前提（未来）

1. 获得用户对具体实验/环境的明确授权（尤其真实 PG/Redis、打包 Desktop、真实模型）。
2. 仅用临时目录/临时数据库/合成数据/Fake 服务；隔离生产数据与凭据；不调用真实模型 API（除非单独批准并明确预算）。
3. 先在测试副本/分支编写最小复现用例并记录实际命令/环境/结果；失败或未执行的验证不得写成通过。
4. 将结果写回 `research/`（若仍不确定）或 `knowledge/`/`audit/`（验证后），更新 TD 状态与证据。

## 4. 事实 / 推断 / 未知

- **事实**：本阶段没有执行任何 Q 表实验/测试/外部调用；Q-01…Q-18 为待验证问题清单。
- **推断**：Q 表列出的影响方向来自源码控制流与 Stage 2 审计；需实验确认可达性/严重度。
- **未知**：真实模型/真实服务/真实 WebView/实际部署环境行为、上游插件发布签名能力、生产负载特征。
