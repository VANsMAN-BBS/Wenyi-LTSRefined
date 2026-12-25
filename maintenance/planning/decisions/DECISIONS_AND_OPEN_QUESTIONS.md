# 决策与开放问题（DECISIONS_AND_OPEN_QUESTIONS）

> 状态：Stage 3 规划文档（待你决策；本阶段不执行任何决定）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN`；证据见 `../../reports/stage2/*`、`../audit/*`、`../knowledge/*`

本文件列出需要维护者（你）决策的问题、候选选项与影响；获批后可转为 ADR / 实施授权。未标注“已决定”的均为待定。

## 1. 待决策事项清单

| ID | 决策问题 | 背景/证据 | 候选选项 | 建议/影响 | 状态 |
| --- | --- | --- | --- | --- | --- |
| D-01 | 是否执行本地 Git 解耦（`git-workflow-design.md` G0–G4） | 当前 `origin` 与 `upstream` 并存；191 个上游分支跟踪引用 + 65 个上游标签；方案未执行 | A 批准 G0 备份 → G1 `remote remove upstream` → G2 保护配置 → G4 验证；G3 保留或清理标签；B 暂缓；C 仅备份 | 可逆；使 `origin` 成为唯一远端，符合个人版定位 | 待定 |
| D-02 | 是否执行 GitHub `Leave fork network`（不可逆） | `fork=true`、parent/source=BigDawnGhost/wenyi；公开/17.1 MiB/无子 Fork 满足条件；失去 Fork 关联与 Sync fork；当前几乎无可损失元数据 | A 先本地解耦后按方案 A 网页执行；B 仅本地解耦暂缓 GitHub；C 删除重建+mirror（不推荐） | **不可逆**；文档无公开 API，需你在 GitHub 设置页确认；完成后用 API 验证 `fork=false` | 待定 |
| D-03 | 个人版的发布/文档/更新通道 | Desktop `build.rs:8` 默认更新源为上游；land skill 指向上游；`publish-pypi.yml`/`docs.yml` 有上游 guard；无个人签名密钥 | A 仅个人 GitHub Releases，自管 updater 公钥/签名；B 不发布 Desktop/仅本地构建；C 发布个人 PyPI/Pages（需额外配置） | 决定 TD-06 改造范围；禁止复用上游凭据；需设计个人签名与发布流程 | 待定 |
| D-04 | Web 部署策略与鉴权基线（TD-01） | `WENYI_API_TOKEN` 默认空则不鉴权；任务签名空密钥；Compose 发布 8000、Redis 无密码；`.env.example` token 空 | A 仅本机/可信内网使用并保持现状（记录风险）；B 默认 fail-closed（无 token 拒绝启动）+ 独立签名 secret + Compose 默认不发布/Redis 认证；C 仅本地绑定不暴露 | 若 Web 会暴露到不可信网络，TD-01 升级 P0，应选 B；个人若只用 Desktop/CLI 可暂 A 但仍建议默认安全 | 待定 |
| D-05 | 空/空白 target 的导出语义（TD-17） | `target is None`=未译、`""`=合法译文；服务器 `_seg_text`/DOCX Rust/`pdf_babeldoc._fillback_text` 将空/空白回退源文；SDK `documents.write` 与 editing 允许空 target | A 统一 `None` 才回退源文、`""` 原样导出；B 保留空值回退源文并文档化；C 增加项目级/全局开关（复杂度高） | A 与不变量最一致，但改变已有含 `""` 项目导出；需确认是否担心空白页 | 待定 |
| D-06 | DOCX 输出保真度范围（TD-08） | 原生 DOCX 导出为简化重建：图片追加文末、丢页眉页脚/脚注/批注/超链接/布局；Python 媒体后处理依赖字面 XML | A 近期文档化限制 + 加固错误/测试；B 立项 L3 改造：保留原图片/超链接/不翻译 package parts（成本 L）；C 移除 DOCX 导出/明确不支持 | 若 DOCX 是常用输出选 B；否则 A 并避免误导用户 | 待定 |
| D-07 | macOS 最低支持版本（TD-33） | Tauri `minimumSystemVersion=10.14`，而前端构建 target `safari15`/WebKitGTK 2.36；macOS 打包不在 PR CI | A 提高最低 macOS 到与 WebKit 基线一致；B 降低/兼容旧 WebKit（额外 CSS/JS 回退，不推荐）；C 暂不承诺 macOS 旧版 | 影响发布用户范围与 CI；需你按实际设备/用户决定 | 待定 |
| D-08 | 凭据“查看已存 API key”UX（TD-27） | `GET /desktop/credentials/{connection}/secret` + MinerU secret 可读出；token 在页面 JS 可读 | A 移除明文 reveal，改为后端代理验证/覆盖写入；B 保留但增加显式确认/短期凭据；C 保持现状并接受风险 | A 显著减小泄露面但改 UX；需前后端+credential store 协同 | 待定 |
| D-09 | 插件信任链（TD-05） | BabelDOC plugin 清单仅 HTTPS+清单 SHA-256，来源上游仓库；解压校验严格但发布者未签名 | A 个人固定可信版本/pin 校验与禁用自动 latest；B 自建签名 manifest/镜像；C 禁用插件，仅自带 bridge；D 接受风险 | 在无可控上游发布签名前，A/C 更安全；影响插件可用性 | 待定 |
| D-10 | GitHub Issues/分支保护是否启用 | 当前 `has_issues=false`、`main` 未保护；项目独立化后可配置 | A 独立化后启用 Issues + `main` 保护（PR/checks/禁 force push）；B 仅分支保护；C 保持现状 | 改变仓库设置需单独授权、有权限/流程影响 | 待定 |
| D-11 | Stage 3 知识库文档的提交与后续维护 | 目前 `maintenance/` 全是未跟踪文件（未 add/commit）；本阶段禁止 Git 写 | A 你审阅后授权提交为独立 docs PR/commit（仅 maintenance/）；B 继续保持未跟踪本地资料；C 拆分多个提交 | 提交与否需你明确授权；建议等 Changes/Review 面板重启验证后独立提交 | 待定 |
| D-12 | 是否成立 `docs/engineering/`（Stage 2 S1）与实施顺序 | Stage 2 `maintenance-system-design.md` 设计 7 份活文档；本次 `maintenance/knowledge` 已建立知识库 | A 先将 `maintenance/` 作为唯一维护库，按生命周期更新，不另建 `docs/engineering/`；B 将 `maintenance/knowledge` 作为来源，在 `docs/` 建立面向贡献者的 `engineering/` 索引；C 维持两份并行需防漂移 | 用户 Stage 3 指定 `maintenance/` 为唯一维护根；建议 A 直到有对外贡献需求再评估 B | 待定 |

## 2. ADR 候选（实施前应落为 ADR）

| 候选 | 主题 | 需要的输入 | 关联 |
| --- | --- | --- | --- |
| ADR-001 | 个人版独立治理：`maintenance/` 唯一维护资料根；本地/远端解耦决策 | D-01/D-02/D-11/D-12 | Stage 2 git/github 审计、Stage 3 README |
| ADR-002 | Web 鉴权/任务签名 fail-closed 与部署安全基线 | D-04 | TD-01、SECURITY_REVIEW |
| ADR-003 | 用量账本一致性模型（共享 client/持久基线/版本） | TD-03 复现结果、D-?（账本协议兼容） | TD-03、research |
| ADR-004 | 空 target 与导出回退语义 | D-05 | TD-17 |
| ADR-005 | DOCX 保真范围与实现路径 | D-06 | TD-08 |
| ADR-006 | 插件/更新信任模型与签名密钥归属 | D-03/D-09 | TD-05/07、SECURITY_REVIEW |
| ADR-007 | Storage 能力端口与路径属性退场 | TD-12/11 设计评审 | TD-12、COUPLING_ANALYSIS |
| ADR-008 | 缓存身份版本化与模型 JSON 策略 | TD-24/25 评审与失效窗口 | TD-24/25 |

> ADR 模板与流程见 `../../reports/stage2/maintenance-system-design.md` §2.4/§4；本文件仅为问题清单，不替代决策记录。

## 3. 默认暂定原则（在未决策前）

- 本阶段**不执行**任何 D-01…D-12 的具体动作；只读调查/文档已完成。
- 遇到与用户定位冲突且未获授权的操作：记录到本文件/`research`，不擅自选择。
- 任务若必须依赖未决问题，先做不依赖该决策的准备工作。
