# Stage 5 后续阶段建议（NEXT_STAGE_RECOMMENDATIONS）

> 状态：Stage 5 最终建议（供 Stage 6+ 决策与排期；全部实施动作均需用户批准；本阶段未修改业务代码/依赖/打包/DB）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测基准）/ `INFERRED`（静态推断）/ `UNKNOWN`（未测）/ `PROPOSED`（建议/目标，不是承诺）

---

## 1. 总体结论与重写建议

1. **不建议整体重写。** Stage 4 的可行性结论在本阶段实测后仍成立：5–6 秒体感的主因已定位为局部机制——每请求 2–4 个新 SQLite 连接、每连接全库 `PRAGMA quick_check`（0.19–0.40 s/次，占响应 92–97%）且被 `.schema.lock` 串行放大；其次才是 Review 载荷/N+1（153–260 ms 级剩余）与续翻前置重建。反事实模拟显示消除重复 quick_check 后同一页面 P50 可到 47–320 ms，说明瓶颈集中、可用渐进修补获得大部分收益，无需高风险重写翻译核心与回填链路。
2. **先止血数据正确性（P0），再修性能主因（P1），再处理契约/前端/打包。** R-02（计费账本重复）与 R-01（术语假检查点）已是可复现缺陷，独立于性能批次应立即排期；性能按 B0→B1→B2 推进；Web（PG/Redis）与构建/前端验证属于环境阻塞，不应在无实测时做大规模改动。
3. **EPUB 核心裁剪按 Stage 4 D2→D3 推进**：先拆 `documents/assemble.writer` 对 `pypdf` 的急切导入，再评估把 PDF/MinerU 专属 4 个 Python 依赖与 Rust `lopdf` 变为可选/extras；Provider SDK 按产品决策可选化。**不要以当前 PYZ 占比直接承诺安装包缩小**（未重建、Rust 单 cdylib 未 feature 化）。

---

## 2. 推荐实施顺序（PROPOSED）

| 顺序 | 批次 | 内容 | 入口条件 | 退出/验收门禁 |
| ---: | --- | --- | --- | --- |
| 1 | **P0 修复（紧急）** | R-02 用量账本幂等/单写者；R-01 术语失败不写完成检查点/不返回空成功；翻转 `test_stage5_reliability_baseline.py` 对应基线断言并补回归 | 用户批准数据安全修复；无需等待性能/环境阻塞 | 真实 2 次调用账本 calls=2/tokens 守恒；429/超时/坏 JSON 等失败批次不推进检查点且可恢复重试；涉及测试全绿；三后端（可测范围）行为一致 |
| 2 | **B0 基线与 CI 固化** | 把 Stage 5 lab benchmarks/关键断言整理为可重复基线（合成/临时数据）；保留 quick_check 主导指标、页面 P50、连接计数、响应字节、账本/检查点不变量；确定性能门禁阈值（仅报告或按批准阻断） | 现有测试设施评审通过 | 基线可由 CI/本地重现；阈值与回退策略经批准；不引入大样本/真实数据/私有密钥 |
| 3 | **B1 性能止血** | PB-01 阶段 1：同一 HTTP 请求复用 `SqliteStorage`/连接；`require_project`/`get_project`/`chapter_summaries`/`project_write` 去重打开与重复 manifest 读取；`load_chapter` 复用 manifest；减少 `load_usage`/`record_timing` 冗余打开；PB-02 N+1 manifest 读取修复 | B0 基线 + 用户批准；D-S5-01 完整性策略原则确认（B1 阶段 1 不改检查策略） | 每请求连接数达约定上限（建议 1，读写分离 ≤2）；无响应字段/顺序/语义变化；契约测试 File/SQLite 全绿；连接/quick_check 计数断言；同 harness 前后对比测量（不承诺具体数值） |
| 4 | **B2 连接/完整性策略与契约** | D-S5-01 ADR：全库 `quick_check` 改为受控缓存/库身份版本/启动或低频/后台检查 + 跨请求连接复用；三后端连接生命周期、锁语义与 Unit-of-Work 统一（PD 决策）；PB-03 Review 摘要/分页与前端按需（跨 B2/B6） | B1 完成；完整性安全设计评审；API 兼容窗口批准；PG/Redis 环境到位（若涉及 Web parity） | 损坏库仍被拒绝并给可操作错误（损坏/并发/多进程写者测试）；并发 4 请求不再线性 n×；页面/端点相对 B0 达到批准阈值；旧字段/历史 run 兼容 |
| 5 | **P0/P1 数据安全续项** | R-03 锁间隙/整章回写双写者回归与长锁/CAS 方案；B-01/B-02 WAL 安全备份默认化与演练；R-05 导出清理/取消策略；R-06 Desktop workflow 并发配额 | B1/B2 设计评审；真实导出/worker 环境可用（R-05） | 双写者集成测试证明不覆盖已提交编辑；备份验收（清单+quick_check+逻辑摘要+独立恢复）；失败/取消不留残留可验证；N=1/2/4/8 workflow 压测与配额生效 |
| 6 | **B3/B4 调度、保存与术语独立化** | Desktop 全局/每存储调度配额与关停/恢复期限（B3）；大章节/增量保存模型评估（先 B0 测后决定）；术语库 M:N/独立存在按 Stage 4 B4/术语规划推进（本阶段未改） | B1/B2 稳定；术语产品决策（Stage 4 决策项） | 资源/延迟门禁；迁移/回滚；术语独立化验收；不破坏当前术语/冲突/检查点语义 |
| 7 | **B5 打包/依赖裁剪** | 先补构建环境与重建基线（wheel/CLI/sidecar/Tauri/镜像）；D2 拆 `pypdf` 急切导入；D3 PDF/Provider 依赖 extras 化与 Rust feature；解析/EPUB 体积与启动变化 | D-S5-06 工具链授权；D-S5-07 裁剪决策；PD-01/02/08 决策 | `verify_bundle`/资源/排除模块/smoke 通过；改动前后同配置真实产物对比；完整安装档 PDF/BabelDOC 回归；`import wenyi_core` 轻量与 EPUB 无 `pypdf` 急切断言 |
| 8 | **B6 前端/Web 协议** | 统一 query-key/失效/轮询注册表、WS 驱动、`chapterIssues` 补齐、Review 大列表按需/虚拟化；Web 保留时 PG/Redis 运行时与备份恢复验证 | 合规 Node/pnpm + Playwright 环境；Web 保留决策（D-04） | 浏览器/Playwright E2E 与性能指标；PG/Redis 契约/故障/`pg_dump`+`DATA_DIR` 恢复实测；Web 未验证前不标通过 |
| 9 | **B7 可观测性与收尾文档** | 心跳/队列深度/健康/锁等待/连接计数可观测性（R-20）；把有效决策并入长期开发文档；归档/更新 Stage 6 报告 | 上述批次有实现 | 故障可观察、恢复可定位；文档索引/导航/链接/验证通过；无历史 Stage 文档改写 |

> 批次编号沿用 [MASTER_REFACTORING_PLAN.md](../../planning/refactoring/MASTER_REFACTORING_PLAN.md) 与 [REFACTORING_BATCHES.md](../../planning/implementation-roadmap/REFACTORING_BATCHES.md)；本表只排定 Stage 5 证据支持的优先级与门禁。

---

## 3. 最高优先级 Top 5 性能优化（`PROPOSED`，目标值待实现后实测）

1. **PB-01 / B-06：消除每请求重复连接与全库 `quick_check`** —— 同请求复用 `SqliteStorage`/连接；`require_project` 用 catalog-only 或复用已读 manifest；`project_write`/`chapter_summaries` 不重复打开；完整性检查改为受控缓存/库身份/启动或低频验证（**不得直接删除**）。目标：普通读 API 从 0.44–1.27 s 降至业务/序列化下限（what-if 模拟页面 P50 47–320 ms 是上界参考，非承诺），并发不再 4× 线性排队。验收：连接/quick_check 次数断言、损坏库拒绝测试、并发/多进程写者测试、B0 同 harness 复测。
2. **PB-02：消除 Review 投影 N+1 manifest 读取** —— `review_items`/`location` 一次加载 manifest 或批量加载章节，`load_chapter` 复用已读 manifest；目标把 19–53 次 manifest 读取降为常数（≤1）。验收：SQL/manifest 计数断言 + 跨后端输出等价（忽略字段顺序）+ 历史 run/evidence 语义回归。
3. **PB-03：Review API 载荷瘦身与前端按需加载** —— `/review/runs` 仅摘要（不附完整 result/autofix records）；`/review/runs/{rid}` 的 items 分页/按需，去重 `result` 与 `items` 字段；前端虚拟列表/按需详情。目标首屏载荷降一个数量级（需实测），浏览器解析/渲染指标改善。验收：兼容窗口/旧客户端、所有 issue/evidence 可访问、Playwright/性能指标、契约生成检查。
4. **PB-04：续翻/启动路径去重与策略/摘要前置优化** —— 入队复用一次 storage/已读项目；worker 共享/受控连接；`ensure_understanding`/`ensure_chapter_digests` 在策略未变且缓存有效时跳过全量重建，tiktoken 编码惰性/缓存复用，`load_usage`/`record_timing` 减少打开。目标：入队 API <0.1–0.2 s（去除 3–4 次 quick_check 后）、core 首请求前降到百毫秒级（目标，需实测）；严格保持策略指纹/缓存身份/恢复与计费正确。
5. **PB-05：前端统一失效/轮询与查询瀑布优化** —— query-key 工厂 + 单一“事件→失效/轮询”注册表；WS 首帧/游标补齐替代重复轮询；补齐 `chapterIssues`；高成本页减少首屏并发/延迟非关键数据；大列表分页/虚拟化。验收：活动任务/完成/恢复/重连 Playwright 场景的请求峰值与交互延迟、`chapterIssues` 回归、Web/Desktop 两端 typecheck/build 与边界测试。

> 注意：PB-03/PB-05 的浏览器端收益在 Stage 5 属 `INFERRED/UNKNOWN`；B0 必须建立真实浏览器与冷缓存基线后才能签署浏览器侧目标。

---

## 4. 最高优先级 Top 5 数据安全修复（`PROPOSED`，与性能并行/优先）

1. **R-02（P0）**：账本幂等/单写者；翻转共享 tracker 双计回归，补两阶段 usage 崩溃窗口注入，保证 calls/tokens 守恒。
2. **R-01（P0）**：区分成功空结果与调用失败；失败不写 `batch_glossary_extracted`/检查点；固定“抽取成功→术语 upsert→检查点事件”顺序；失败批次可重试，恢复时重抽。
3. **R-03（P1）**：双写者集成测试固定锁间隙/整章回写行为；贯穿书级锁或章节 revision/CAS，禁止静默覆盖已提交人工编辑；保留 Autofix before/hash 校验。
4. **B-01/B-02（P1/P2）**：运行中仅允许 SQLite 在线备份或停写关库；文件复制包含 `-wal/-shm/-journal`；备份产出 SHA-256 清单+`quick_check`+逻辑摘要+独立目录恢复演练；更新快照/UI/文档/CLI 禁止只复制 `state.sqlite3`。
5. **R-10 + Web 验证（P1/P2）**：Web 删除改为可回滚墓碑/重命名后删行并做失败注入；在隔离 PG/Redis 上补契约、锁/池、`pg_dump`+`DATA_DIR` 成对恢复与 Redis 丢失恢复；验证通过前 Web 数据安全保持“未验证”。

---

## 5. 解除阻塞所需的最小环境/授权清单

| 阻塞 | 所需最小条件 | 可解锁的验证 |
| --- | --- | --- |
| B-S5-01 PG | 可丢弃隔离 PostgreSQL（本地服务或明确授权的 Docker 测试容器）+ `WENYI_TEST_DATABASE_URL` | 契约 hook、迁移、锁/重入、连接池/同步 DB 调用、`pg_dump -Fc`+`DATA_DIR` 恢复、R-08/R-09/R-10/R-13 |
| B-S5-02 Redis | 隔离 Redis + `WENYI_TEST_REDIS_URL` | Arq 入队/重试/进度/缓存/TTL 降级/AOF 恢复 |
| B-S5-03 构建 | Rust 1.89+、Python 3.12、uv、PyInstaller 6.19.0（CLI 固定版本）、Node 26.13+/pnpm 9.15.9、Tauri 平台依赖、Docker daemon、`makensis` | core wheel/sdist、CLI onefile、Desktop sidecar 重建、Tauri/NSIS 安装器、Web 镜像；真实体积/启动对比与 D2/D3 验收 |
| B-S5-04 前端/渲染 | 合规 Node/pnpm + Playwright Chromium/WebView 环境；真实桌面/浏览器剖析 | typecheck/build/E2E、React/WebView/WS 体感与 `chapterIssues` |
| B-S5-05 外部集成 | 用户明确授权、独立测试账号/限额、脱敏与账单核对流程 | 真实 Provider SDK/网络/重试/计费、MinerU/BabelDOC/真实导出清理 |

---

## 6. 验收与测量原则（后续批次）

- **先基线后改动**：每个批次先在 B0 同 harness/同环境测量，再实现、再复测；报告“改动前 vs 改动后”必须同配置、同数据规模、同缓存条件；禁止把 quick_check-bypass 模拟值或 PYZ 压缩占比当作已实现收益。
- **三后端契约优先**：任何存储/连接/锁改动运行 `test_storage_injection.py`、`test_locks_contract.py`、`test_sqlite_storage.py`、`test_file_storage.py`、`test_backend_boundaries.py` 与 Stage 5 契约/备份测试；涉及 Web 时在隔离 PG/Redis 上补跑，缺服务跳过必须明示且不计通过。
- **损坏检测不可回退**：性能批次必须保留 `database_corrupt` 行为与错误提示；任何缓存/跳过策略都要有损坏、并发写者、多进程、WAL/备份恢复测试。
- **锁定/预算不变量**：续翻/锁/检查点/usage 改动必须覆盖中断恢复、策略变更与未变、共享 client/tracker、崩溃窗口、幂等重试、账本守恒。
- **文档与代码同步**：有效决策并入长期开发文档（`docs/development/*` 等）而非只留在 Stage 报告；Stage 2–5 历史审计文档保留只读。

---

## 7. 事实 / 推断 / 未知

- **事实（`VERIFIED`）**：性能主因与次级 N+1/载荷/续翻前置的实测结果；P0/P1 数据安全复现项；环境阻塞；原始样例未变；不重写判断基于“瓶颈集中且局部可修”的实测证据。
- **推断（`INFERRED`）**：B1/B2 后大部分页面等待将显著下降，但真实收益需实现后按同 harness + 真实浏览器/冷缓存复测；PB-03/PB-05 的浏览器收益与 D2/D3 的最终体积收益需相应环境测量；R-03 覆盖风险在实际并发使用中可能发生但未实测。
- **未知（`UNKNOWN`）**：改写/预算目标数值、未解除阻塞的全部验证项、真实 Provider/解析/导出行为与计费、Web/PG/Redis 锁与恢复、大章节/并发写/掉电行为。
