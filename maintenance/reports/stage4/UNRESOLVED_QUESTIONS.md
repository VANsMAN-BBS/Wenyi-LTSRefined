# Stage 4 未决问题与待验证事项（UNRESOLVED_QUESTIONS）

> 状态：Stage 4 最终报告（待用户决策 / 待实际测试问题清单；本阶段未修改业务代码，未运行测试/基准/外部服务/迁移）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；决策状态均为待定/`PROPOSED`
> 说明：本文件集中列出“未闭合”的问题。**任何未在此处或决策记录中批准的事项都不得当作已决定**。关联：[MASTER_REFACTORING_PLAN.md](../../planning/refactoring/MASTER_REFACTORING_PLAN.md)、[TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md)、[ARCHITECTURE_DECISION_RECORDS.md](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)、Stage 3 [DECISIONS_AND_OPEN_QUESTIONS.md](../../planning/decisions/DECISIONS_AND_OPEN_QUESTIONS.md) 与 [OPEN_QUESTIONS_AND_EXPERIMENTS.md](../../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md)

---

## 1. 必须由用户先决策（阻塞对应批次/产品方向）

| ID | 问题 | 选项/当前建议（未批准） | 影响/阻塞 | 需要的输入 |
| --- | --- | --- | --- | --- |
| U-01（PD-01 / ADR-S4-05） | 是否保留 PDF/MinerU？保留则默认启用、默认安装还是 extras/独立组件？ | 推荐：保留为可选隔离组件，不进 EPUB 最小核心；也可选择完全不支持或仅保留只读旧项目 | B5；PDF 相关依赖（`pypdf`/`latex2mathml`/`markdown-it-py`/`mdit-py-plugins`）、MinerU 凭证/网络、PDF 测试与文档 | 你的产品用途/是否仍翻译 PDF |
| U-02（PD-02 / ADR-S4-06 / D-09） | 是否继续支持 BabelDOC 与 Desktop 插件？是否允许自动跟随上游 latest？签名/固定版本策略？ | 推荐：保留为可选外部 AGPL HTTP bridge，显式启用；插件固定可信版本/签名清单加固；不得复用上游凭据 | B5；供应链安全（TD-05）、插件下载/解压/启动/更新代码、BabelDOC 缓存（TD-16）、Desktop 打包/测试 | 是否使用 BabelDOC PDF；可接受的人工安装/签名方式 |
| U-03（PD-03 / ADR-S4-07） | SDK/公开引擎 API 保留到什么程度？`Engine`/`Project`/`Model`/公开 steps 是否继续承诺？ | 推荐先冻结公开 façade 并分层，不拆包/不移路径；是否收缩由你决定 | B5；内部 `pipeline`/测试依赖公开名称、SDK 文档/示例/发布范围 | 是否有外部/个人脚本依赖 SDK |
| U-04（PD-04 / ADR-S4-12 / D-04） | Web（API/workers/PG/Redis/Arq/Compose）是否长期保留？若保留，是否采用默认 fail-closed 鉴权/队列签名/Redis 认证/CORS 收紧？ | 推荐（仅当 Web 保留）：fail-closed + 显式本地开发 opt-out；若仅本机/可信内网则书面接受风险 | B1.5、B3（Web 宿主范围）、B6；安全风险 TD-01（Web 暴露到不可信网络时升 P0）；部署/开发体验 | Web 是否对不可信网络开放；是否接受启动时无 token 拒绝 |
| U-05（PD-06 / ADR-S4-08 / D-05 / D-06） | 非 EPUB 格式（DOCX/HTML/FB2/TXT/MD）保留范围与默认装配？DOCX 保真范围（文档化限制 vs 立项改造）？空/空白 target 的导出语义（D-05）？ | 推荐：全部保留为可选隔离适配器，不动共享层；DOCX 短期文档化限制+加固错误，是否大改另批；空 target 统一语义需你确认（与 `None`/`""` 不变量相关） | B5；格式 writer 输出/现有项目导出、格式测试/DOCX/HTML 依赖与共享能力、导出 UI | 常用输入/输出格式；对空译文页的期望 |
| U-06（PD-05/08/09/10 / D-07 / D-08） | Review/Autofix 默认是否开启？Anki？Desktop 更新/通知/诊断是否保留及更新渠道？支持哪些 Provider？macOS 最低版本？凭据 reveal UX？ | 推荐：Review/Autofix/Anki 保留为可选阶段/可选导出，默认保持不变直到你决定；Provider 先保留全集仅规划懒加载/extra；更新渠道/签名与凭据 UX 需单独决策 | B3/B5/B6；默认工作流、测试基线、配置、打包/安全（TD-27/33）；macOS 兼容 | 你的主要运行模式与安全/维护偏好 |
| U-07（PD-07 / Q-P6） | 术语库共享语义：库按语言对拆分还是多语言？项目可绑定多库/本地覆盖 `replace/suppress/add`？跨库冲突优先级/裁定/是否允许并列？标题是否继续自动写入术语库？多义项/历史是否进首批？ | 推荐：方案 B + M:N link + override + 快照合并；迁移默认一项目一 legacy 库、保序；多库/覆盖只在显式开启后生效；标题入库现状保留但需你决定是否限制长度/类型 | B4（模型/迁移/UI）、B6（术语 UI）、翻译质量/成本；决定前迁移只建立兼容基础设施，不开放多库 UI | 术语维护工作流、是否跨项目复用/共享、对标题入库的容忍度 |
| U-08（D-01/D-02/D-03/D-10/D-11/D-12） | 本地 Git 解耦（G0–G4）、GitHub Leave fork network（不可逆）、发布/文档/更新源/签名归属、Issues/分支保护、Stage 4 文档提交、是否另建 `docs/engineering` | 不进入技术批次自动执行；需逐项明确授权；Leave fork network 不可逆且无公开 API 自动完成 | 治理/发布/供应链；不影响 B0 纯技术准备 | 你对个人 fork/发布渠道/仓库设置/提交方式的决定 |

---

## 2. 需要用户批准的技术路线与参数

| ID | 待确认项 | 当前建议（PROPOSED） | 阻塞/需要的证据 |
| --- | --- | --- | --- |
| U-09（ADR-S4-01） | 是否接受 Route B；是否允许未来按门禁评估 G 重写 | Route B 有界重构；G 仅 T-1…T-6 触发+独立预算/批准 | B1–B7 全部进入实施前；G0–G4 基线需先完成 |
| U-10（ADR-S4-02/13） | 是否接受统一 Job 状态词/lease/epoch/fencing/取消意图；初值参数（lease TTL、心跳 5–10s、`grace_seconds`、恢复延迟、Desktop 全局/每存储并发上限、队列上限） | 方向：宿主内分阶段替换内核；参数由 B0/B3 实测后定值并写入配置/ADR | B3；需真实/隔离 PG/SQLite 与 Desktop 压测；状态词/API 兼容窗口 |
| U-11（ADR-S4-03/04 / Q-P7） | 是否确认不换数据库引擎；是否接受 Storage 能力端口/UoW/路径退场分阶段；CLI/File 是否长期保留/是否迁 SQLite | 建议：不换引擎，保留三后端分工；CLI File 轻量保留；端口化分阶段并保留兼容 façade | B2/B3/B4 实施前；Q-DB 基准；Desktop catalog 升级/回滚窗口 |
| U-12（ADR-S4-11 / Q-15/Q-16） | Provider 支持范围/可选 extra；推理/可见输出 token 预算语义；连通性探活是否计费/记账；JSON 修复严格度是否统一；`adapter_protocol`/指纹是否升级 | 保留接口/指纹/wire 字节，先契约/测试/双跑；探活显式不记账但提示；JSON 策略按 operation 表驱动待你确认 | B3；需只读 SDK 文档 + Fake 响应；真实模型调用需另授权/预算；缓存失效影响 |
| U-13（ADR-S4-14） | 基准指标/阈值/容差、是否阻断 CI、隔离 PG/Redis/打包/WebView 测试的频率与资源 | 先报告后门禁；阈值由 B0 基线数据决定；不把 mock E2E 当真实 WebView | B0/B7；需用户接受 CI 资源与时间 |

---

## 3. 待实际测试/运行时数据验证（不能由静态源码确认）

| ID / 组 | 假设或未知 | 所需验证（未来获授权） | 关联 |
| --- | --- | --- | --- |
| Q-01 / Q-02 / Q-05 / Q-17 | 共享 tracker 两协调器双计；术语抽取失败被静默 `[]` 并写完成检查点；`run_steps` 锁间隙/整章覆盖可达性；Review 恢复选择/投影；`review_results.py` 分支 | FakeClient/内存存储故障注入、锁计数、双写者并发、Review 多目录组合；不改业务代码前先在临时分支/副本写测试 | TD-03/02/10/26；B1/B3 |
| Q-03 / Q-04 / Q-07 / Q-08 / Q-09 | Web 删除部分 `rmtree` 后崩溃；PG session 锁跨实例同线程重入/超时；SQLite 时区/DST 历史排序；`quick_check` 耗时/放大；BabelDOC 双缓存布局互覆盖 | 隔离 PostgreSQL 16 + Redis 7 集成、临时 SQLite 合成库、Fake BabelDOC HTTP server；不能触碰生产/私有数据 | TD-04/11/15/16；B2 |
| Q-06 / Q-10 / Q-11 / Q-12 / Q-14 | 空/空白 target 各格式导出；原生 `ADMISSION` 互斥/EPUB 内存峰值；DOCX 保真/媒体/页眉页脚/超链接；Rust↔Python 备份快照 roundtrip；真实打包 Desktop/WebView 更新/备份/原生保存/托盘/通知 | 合成格式语料 + Writer/LibreOffice/Word 检查、隔离机器压测、临时数据根打包 smoke、跨语言 fixture；打包构建/真实 WebView 需单独授权 | TD-17/18/08/07/32；B0/B2/B3/B5/B6 |
| Q-13 / Q-17 / Q-18 | 前端 `chapterIssues` 陈旧/轮询峰值；Review 投影/恢复；上游插件发布/签名能力现状 | Playwright mock API/WS + 前端性能基准；只读上游发布/文档核对（如允许网络） | TD-31/26/05；B6/B5 |
| Q-15 / Q-16 | 真实 provider `max_tokens` 是否含推理 token、usage 字段/缺失/流式截断/安全拦截/JSON 修复分布 | 先只读 SDK/协议文档与 Fake 响应；真实调用需明确授权、预算、隐私隔离；不得擅自调用付费模型 | TD-24/25；B3 |
| Q-DB-01…Q-DB-15 | SQLite 每连接 `quick_check` 成本；Desktop 无限并发 × 连接/资源；PG 连接池过小/同步阻塞；`start_job` 持 `project_write` 跨入队；整章 JSON 写放大；用量两阶段锁开销；PG session 锁不可取消/重入；锁/事务竞争死锁；多进程迁移/重建串行；WAL+`synchronous=FULL` 延迟；PG 术语 `q` 搜索全行扫；三后端语义漂移；导出清理/锁竞争；长 workflow 专用 PG 连接 | 按 [DATABASE_BLOCKING_AND_ACCESS_AUDIT.md](../../audit/database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md) §8–§9 测量计划：合成库/临时数据根/隔离 PG·Redis；记录环境指纹、p50/p95、等待/错误码/busy/连接峰值等；无数据前不得当已证实 | 全部为 `Q-DB` 编号；B2/B3；[TESTING_AND_BENCHMARK_STRATEGY.md](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md) |
| U-14 | 现有测试实际通过率/跳过清单（Stage 3 静态计数 3,049 Python 测试函数等不代表运行结果）；PG/Redis 集成默认跳过；Playwright/打包/E2E 真实覆盖 | 隔离环境实际运行并记录命令/环境/通过/失败/跳过；PG 集成必须真实执行而非跳过；浏览器/打包需资源批准 | B0 前置 G0；TD-09/32 |
| U-15 | 依赖移除后的打包体积/启动/内存收益（CLI PyInstaller/Desktop sidecar/Web Docker/前端 bundle）；`lxml` 实际必要性等 | 构建最小档/完整档/各 extras 对比产物、导入、启动、包体；无构建前不得宣称减重；必要时只读 import 图复核 | B0.8 D0 / B5；[DEPENDENCY_REMOVAL_IMPACT.md](../../audit/feature-pruning/DEPENDENCY_REMOVAL_IMPACT.md) §6 |

---

## 4. 术语库迁移/生命周期待定细节（B4 前需冻结）

| ID | 待确认点 | 当前设计/建议 | 失败/风险与需要的数据 |
| --- | --- | --- | --- |
| U-16 | 默认库划分：一项目一 legacy 库，还是按语言对/合并库？`--consolidate` 何时可用 | 默认每项目一个 `legacy_migration` 库+link（`priority=100`、`follow`）保序；合并仅显式可选 | 合并可能产生跨库冲突/质量与缓存影响；需你确认共享策略（U-07） |
| U-17 | `follow` 与 `pinned` 默认策略/默认优先级；项目覆盖规则默认值；跨库冲突裁定默认行为 | 迁移期默认 `follow` + 锁快照 cutover；多库绑定显式开启；冲突保留不丢弃、高优先级主行；需用户确认默认与展示 | 运行中任务 pin 语义、更新可见性、翻译一致性与成本 |
| U-18 | 删除项目/库/解绑/术语的保留期与硬删策略；快照/审计保留时长；孤儿 link/pin 清理 | 项目删除只删 link/override/pin，库/快照/审计保留；库有 link 默认拒绝删除，`force` 解绑并归档；软删/墓碑；硬删需显式批准+保留期满 | 用户对“长期资产”保留/隐私删除期望；备份恢复顺序（先 catalog 含快照，再项目含 pin） |
| U-19 | `glossary.backend` 三态开关与切换窗口：shadow 时长/样本量（建议 7 天且≥3 个真实任务）、Bake 期长度、旧表最终清理 Gate 4 条件；回退责任人 | 具体时长/数量待你定；cutover 前必须实现并演练 `export_project_views_to_legacy`；未实现不切换；Gate 4 后另行授权清理旧表 | 迁移期间用户操作窗口/冻结任务；真实项目数量/规模（不读取私有数据，需你提供概况） |
| U-20 | 统一跨入口人工编辑语义（File 无 `update_term` vs SQLite/PG 覆盖/冲突迁移）、导入计数、冲突解决单事务 API 是否一起改；现有冲突/别名/notes 数据中异常行比例 | 计划以 B4 新服务统一语义并保留 legacy 读；迁移会阻断/报告空 target、非法 JSON、未知 status；需用户确认是否允许修正数据或仅报告 | 需脱敏的旧数据统计/试运行报告（Gate 1）；可能影响现有编辑行为/提示输出 |
| U-21 | 是否启用多义项（sense）展示/编辑、术语历史审计 UI、标题自动入库限制/过滤、Anki/外部导入导出范围 | 模型/接口已为扩展留位；首批是否纳入取决于你的优先级；标题过滤/长度限制属于语义变化需批准 | 产品范围/UI 复杂度；改变提示顺序/内容会影响缓存与质量 |

---

## 5. 已知边界/非阻塞说明（不是缺陷结论）

- Stage 4 未逐行复审全部约 10 万行；Rust 原生 FFI/几何/平台细节、所有 UI 组件/页面、全部 router/DTO 字段、所有模板/语言文件仍为 Stage 3 覆盖边界（见 [INVESTIGATION_GAPS.md](../stage3/INVESTIGATION_GAPS.md)、[SOURCE_COVERAGE.md](../stage3/SOURCE_COVERAGE.md)）。本轮关键源码断言已按需复核，行号为基线近似。
- 所有性能/内存/耗时/体积数字均未测；Mermaid 图仅人工语法核对，未用渲染器/浏览器在真实渲染环境验证；OpenCode 面板验证与文档校验见 [VALIDATION_REPORT.md](VALIDATION_REPORT.md)。
- Stage 4 文档中引用的测试文件/套件均仅静态存在证据，**不代表已通过或覆盖充分**；未来实际运行前不得写“测试通过”。

---

## 6. 事实 / 推断 / 未知

- **事实（`VERIFIED`）**：上述问题在 Stage 4 文档中均为未决/待验证状态；Stage 4 零代码/数据/Git 写操作、零测试/基准/迁移执行；所有决定均未获批准。
- **推断（`INFERRED`）**：各问题的优先级/对批次影响/风险大小来自静态结构；需实际测试与用户决策修正。
- **未知（`UNKNOWN`）**：§3 全部运行时数值/行为、§1/§2/§4 用户选择与部分现有数据结构异常比例。
