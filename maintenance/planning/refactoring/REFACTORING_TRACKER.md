# 重构/技术债追踪表（REFACTORING_TRACKER）

> 状态：Stage 3 规划追踪文档（**仅规划；本阶段未修改任何代码/配置/依赖；所有项为未授权/未开始**）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 权威来源：债务全文与证据见 `../../reports/stage2/technical-debt-inventory.md`；分级方案/每项细节见 `../../reports/stage2/refactoring-roadmap.md`。本表用于追踪状态，不替代证据。

## 1. 状态说明

- 所有 36 项在 Stage 3 完成时状态 = **`OPEN / NOT_STARTED`**（仅完成源码复核与知识归档，无代码改动、无 Git/GitHub 写操作）。
- 优先级沿用 Stage 2：P1 = TD-01…TD-10；P2 = TD-11…TD-29；P3 = TD-30…TD-36（TD-01 在 Web 暴露到不可信网络时升级 P0）。
- 批次（B0–B8）与依赖关系见 `reports/stage2/refactoring-roadmap.md` §5；每个批次需独立授权、独立审阅、实际验证证据留档。
- 状态枚举（后续使用）：`OPEN` → `TRIAGED` → `IN_PROGRESS` → `BLOCKED` / `DONE` / `ACCEPTED_RISK` / `WONTFIX`；本表当前全部 `OPEN / NOT_STARTED`。

## 2. 批次总览

| 批次 | 内容（详见路线图） | 涉及 TD | 前置 | 当前状态 |
| --- | --- | --- | --- | --- |
| B0 | 独立化治理：本地 Git 解耦、GitHub Leave fork network（不可逆）、个人更新源/land skill/包 URL/发布与文档流、`docs/engineering` 初始落地 | TD-06（+治理） | 你的明确授权；GitHub 操作不可逆需另行确认 | 未开始/未授权 |
| B1 | 关键回归测试基线 + Web 安全默认/脱敏 + 术语抽取 checkpoint | TD-09、TD-01、TD-28、TD-02 | 可本地隔离测试；Web 部署策略决策 | 未开始 |
| B2 | 上游耦合清理 + L1 清理包（死 EPUB 模块、配置/前端死依赖） | TD-06、TD-21、TD-34、TD-35 | B0/B1 精神；原生路径测试确认 | 未开始 |
| B3 | 备份契约、Web 删除墓碑、存储/锁/缓存局部一致性 | TD-07、TD-04、TD-11、TD-15、TD-16 | B1；真实 PG/SQLite 测试环境；产品/迁移决策 | 未开始 |
| B4 | 插件信任链、Desktop 凭据面/控制面契约、导出取消 + Desktop 并发上限 | TD-05、TD-27、TD-29、TD-13、TD-14 | B0/B1；密钥/UX 决策 | 未开始 |
| B5 | 空 target 语义、LocalBackend/适配器拆分与历史瘦身、去重/前端/运维、CI 门禁 | TD-17、TD-23、TD-19、TD-30、TD-31、TD-32、TD-33、TD-36 | B3；产品语义/发布决策 | 未开始 |
| B6 | 用量账本、`run_steps` 单锁/章节写模型、Review 恢复/锁（再拆分） | TD-03、TD-10、TD-26、TD-22(Review) | B1/B3；先复现 TD-03 | 未开始 |
| B7 | 缓存身份/JSON 策略统一、Translation/Autofix 拆分、DOCX 保真管线 | TD-24、TD-25、TD-22(Translate/Autofix)、TD-08 | B6 锁契约；prompt 字节 golden；DOCX 范围决策 | 未开始 |
| B8 | Storage 端口、原生并发/内存、跨语言契约/fuzz、服务端并发/全局状态收敛 | TD-12、TD-18、TD-20、TD-36(架构部分) | B6/B7 稳定；ADR/基准/测试时间 | 未开始 |

## 3. 逐项追踪

| TD | 优先级 | 层级 | 路线图卡片 | 批次 | 依赖/前置 | 状态 | 跟踪说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| TD-01 | P1（Web 暴露时 P0） | L1 | L1-A | B1 | 确定 Web 是否对外；认证/签名默认策略 | OPEN | 未运行无 token/空签名测试；Compose 仍为现状 |
| TD-02 | P1 | L1 | L1-B | B1 | 先写失败回归；核对 notes/polisher 共用 agent 行为 | OPEN | 代码路径已复核；未复现 |
| TD-03 | P1 | L3 | L3-A | B6 | L1-D 共享 tracker 失败测试；账本协议兼容 | OPEN | 逻辑推断，未复现（见 research） |
| TD-04 | P1 | L2 | L2-A | B3 | 真实 PG 测试；迁移设计 | OPEN | 现状 rmtree→PG 删除 |
| TD-05 | P1 | L2 | L2-B | B4 | 插件发布/签名密钥归属；不能把私钥入仓 | OPEN | 未更改上游依赖/默认 URL |
| TD-06 | P1 | L1 | L1-C | B0/B2 | 你的仓库/发布/文档目标；GitHub 独立化另行授权 | OPEN | 未执行 remote 解耦/Leave fork network/默认值改写 |
| TD-07 | P1 | L2 | L2-D | B3 | 生成跨语言 fixture 的 CI/测试环境 | OPEN | 未写测试；未改备份恢复 |
| TD-08 | P1（按 DOCX 输出重要性） | L3 | L3-F | B7（文档化/加固可提前 L1/L2） | 产品保真范围；LibreOffice/Word 验收 | OPEN | 现状限制记录在知识库；未改 DOCX |
| TD-09 | P1 | L1 | L1-D | B1 | 可用隔离测试/服务；测试设计 | OPEN | Stage 3 仅静态盘点，未运行测试 |
| TD-10 | P2 | L3 | L3-B | B6 | 测试基线；锁时长/取消评估 | OPEN | 未改锁与章节保存 |
| TD-11 | P2 | L2（+L4） | L2-E（存储/锁/缓存一致性） | B3 | 真实 PG/SQLite 服务；锁超时语义 | OPEN | 潜在，未找到当前可达路径 |
| TD-12 | P2（价值高、依赖多） | L4 | L4-A | B8 | 端口测试、L3-D/L3-E、ADR | OPEN | 未改 Storage/ReviewRunStore |
| TD-13 | P2 | L2 | L2-G | B4 | Desktop 并发/内存预期 | OPEN | 未改 LocalRuntime |
| TD-14 | P2 | L2 | L2-G | B4 | 取消点设计；租约/锁顺序 | OPEN | 未改 exporting/retention |
| TD-15 | P2 | L2 | L2-E | B3 | SQLite 旧时间戳兼容/迁移；quick_check 策略 | OPEN | 未改 SQLite |
| TD-16 | P2 | L2 | L2-E | B3 | 旧 BabelDOC 缓存读取兼容 | OPEN | 未改缓存布局 |
| TD-17 | P2 | L2 | L2-F | B5 | **你确认**空 target 产品语义 | OPEN | 未改导出行为 |
| TD-18 | P2 | L4 | L4-B | B8 | 性能/内存基线；Rust 契约测试 | OPEN | 未改原生引擎 |
| TD-19 | P2 | L2/L3 | L2-H | B5 | publication 旧数据兼容/性能基线 | OPEN | 未改工作区/发布 |
| TD-20 | P2 | L4 | L4-C | B8 | allowed 开发依赖/CI 预算；先固定行为 | OPEN | 未加 fuzz/schema |
| TD-21 | P2 | L1 | L1-E | B2 | 迁移仍有效断言到原生测试 | OPEN | 4 个死模块仍在原位；未删除 |
| TD-22 | P2 | L3 | L3-D（Review）+ L3-E（Translate/Autofix） | B6/B7 | golden/字节/恢复测试；L3-B/A 契约 | OPEN | 未改源代码结构 |
| TD-23 | P2 | L2 | L2-H | B5 | L2-E 锁/异常契约；测试回归 | OPEN | 未拆 LocalBackend/SQLite/PG |
| TD-24 | P2 | L3 | L3-C | B7 | 任务级修复等级产品决策；测试 | OPEN | 未统一 JSON 解析/提示注入 |
| TD-25 | P2 | L3 | L3-C | B7 | 确认缓存失效窗口；版本升级方案 | OPEN | 未改缓存身份/常量 |
| TD-26 | P2 | L3 | L3-D | B6 | 恢复策略决策；并发锁测试 | OPEN | 未改 review 恢复 |
| TD-27 | P2 | L2 | L2-C | B4 | 凭据 UX/代理验证方案；安全审阅 | OPEN | 未移除/改动 reveal 路由 |
| TD-28 | P2 | L1 | L1-A | B1 | 安全摘要字段/不破坏重试分类 | OPEN | 未改日志/事件 |
| TD-29 | P2 | L2 | L2-C | B4 | schema-only app 生成方案；前后端同步 | OPEN | 未改路由/schema |
| TD-30 | P3（个别 P2） | L2 | L2-J | B5 | fixer trace/恢复兼容测试 | OPEN | 未重构重复逻辑 |
| TD-31 | P3 | L2 | L2-J | B5 | query keys/WS 失效表设计 + E2E | OPEN | 未改前端 |
| TD-32 | P2（异步阻塞部分）/P3 | L2 | L2-J | B5 | 前端 E2E/CI 资源 | OPEN | 未改 CI/前端 |
| TD-33 | P3 | L2 | L2-I | B5 | **你确认** macOS 最低支持版本；CI 时间 | OPEN | 未改构建/兼容配置 |
| TD-34 | P3 | L1 | L1-E | B2 | 确认无规划用途/双端构建回归 | OPEN | 未移除依赖/升级 TS |
| TD-35 | P3 | L1（小修） | L1-E | B2 | 旧配置值兼容验证 | OPEN | 未改配置/文档 default |
| TD-36 | P3 | L2/L4 | L2-J + L4-D | B5/B8 | 生命周期/池/线程池设计；ADR（架构部分） | OPEN | 未改健康检查/队列/上下文等 |
| （治理） | — | — | B0/`maintenance-system-design` S1–S5 | B0 | 你的批准 | OPEN | Stage 3 已落本知识库；`docs/engineering/` 尚未创建 |

> 说明：路线图卡片编号（L1-A…L4-D）详见 `reports/stage2/refactoring-roadmap.md`；本表个别前置/批次归属与路线图逐卡内容一致。所有“OPEN”均不等于“已决定修复”；任何实施都需要你批准具体批次与范围。

## 4. 状态更新规则（后续）

- 每次实施 PR 必须：引用本表 TD ID；完成“验收标准”后更新状态/验证证据链接（实际运行结果）；未完成的推断转为 `research` 记录。
- 事故/新审计新增债务：更新 `technical-debt-inventory.md` 风格的新条目（或后续正式 TECH_DEBT）并同步本表。
- Stage 2 文档/content 保持历史快照不改写；当前状态以本表+后续 ADR/PR 为准。

## 5. 事实 / 推断 / 未知

**事实**：Stage 3 基线时无任何 TD 修复代码提交，所有项未开始；路线图/债务内容来自 `reports/stage2/*` 原文件（已 SHA-256 归档一致）。

**推断/未知**：各项状态后续依赖你的批准与实际验证；当前 36 项全部 OPEN，无实施中条目。
