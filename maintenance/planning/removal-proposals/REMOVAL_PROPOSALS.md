# 裁剪候选评估（REMOVAL_PROPOSALS）
> 状态：Stage 3 知识库/规划文档（静态源码调查，未运行测试/外部服务；本阶段不实施方案）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`
本文对应 Investigation I 的"裁剪"方向：**只列候选与评估，不执行删除/修改**。
原则：
- 不为减少行数删掉有用的抽象或 fail-closed 层；
- 不引入新框架；
- 清理必须让测试更诚实、边界更清楚，而不是把风险藏起来；
- 所有"值得实施"都指后续独立任务获批后执行。
本阶段未运行 `pytest`/`cargo`/`pnpm`/`git` 写命令；成本为 S/M/L 粗估（S≈0.5 天内、M≈1–3 天、L≈一周以上，仅作排序参考，不是工期承诺）。
相关文档：
- [外部集成](../../knowledge/components/EXTERNAL_INTEGRATIONS.md)
- [模块地图](../../knowledge/architecture/MODULE_MAP.md)
- [项目总览](../../knowledge/architecture/PROJECT_OVERVIEW.md)
- [前端架构](../../knowledge/frontend/FRONTEND_ARCHITECTURE.md)
- [技术债清单](../../reports/stage2/technical-debt-inventory.md)
- [重构路线图](../../reports/stage2/refactoring-roadmap.md)
- [GitHub 独立化审计](../../reports/stage2/github-independence-audit.md)
- [maintenance/README.md](../../README.md)
---

## 0. 结论速览

| ID | 候选 | 类别 | 优先级 | 成本 | 是否值得实施 |
| --- | --- | --- | --- | --- | --- |
| R-01 | 删除 4 个无生产引用的旧 Python EPUB 模块并迁移/删除其专属测试 | 安全清理 | P1 | S–M | **值得**（先补原生路径断言） |
| R-02 | 移除 `packages/ui` 中未使用的前端依赖（`zod`/`react-hook-form`/`@hookform/resolvers`/`react-dropzone`） | 安全清理 | P1 | S | **值得**（需一次完整前端安装/类型检查/构建验证） |
| R-03 | 合并前端 TypeScript 双主版本（5.9.3 与 7.0.2） | 安全清理/收敛 | P2 | S–M | **有条件值得**（须先解决工具链兼容） |
| R-04 | 删除或改写上游绑定的 `/land`、`release-notes` skill | 治理清理 | P1 | S | **值得（经维护者确认）** |
| R-05 | 处理上游仓库 guard 的发布/文档工作流 | 治理清理 | P2 | S | **有条件值得**（改为显式个人策略，勿裸删） |
| R-06 | 更新源默认值（`WENYI_UPDATE_REPO` 缺省指向上游） | 治理清理 | P1 | S | **值得（与 R-05 同一决策）** |
| C-01 | 旧 Python HTML 兼容实现（非规范 HTML 路径） | 条件性保留 | P3 | M–L | **现在不做**；原生未全覆盖前不可删 |
| C-02 | pypdf 回退（分块、检查、双语拼版、链接重映射） | 条件性保留 | P3 | M–L | **现在不做**；属于必要 long-tail 兜底 |
| C-03 | `epub_dom` 的 BeautifulSoup 回退 | 条件性保留 | P3 | S | **不做**；体量小且是源码检出可用性保障 |
| C-04 | 退役配置别名 `terminology_context` 与 `set_experimental_prompt_genre` | 条件性保留 | P3 | S | **暂缓**；须先定旧配置/旧调用方的淘汰策略 |
| C-05 | Desktop `migration` 中当前无调用者的读取半部（`Snapshot::load`/`verify`） | 条件性保留 | P3 | S | **不做**；为下一版本首启读取而保留 |
| C-06 | 旧 BabelDOC 缓存布局 `<cache>/babeldoc_extract.json` | 条件性保留 | P2 | S–M | **统一布局后再删**（先兼容读、再停写） |
| C-07 | BabelDOC 插件旧安装目录、`downloads/`、`sessions/` 的清理 | 增量治理 | P2 | S–M | **值得做"加清理"**，不是删功能 |
| C-08 | 重复 i18n 字典、格式白名单等多处维护 | 条件性收敛 | P3 | S–M | **有条件值得**；先统一来源再删旧副本 |
| C-09 | "TT / 其它历史遗留路径" | 未证实 | — | — | **无可执行候选**（`UNKNOWN`） |

**明确不建议**为了 LOC 删除：
- 旧 HTML 兼容渲染器；
- pypdf 回退与原生拒绝层；
- 锚点/源文一致性校验（fail-closed）；
- `migration` 读取半部；
- `_epub_native.pyi` 声明；
- 归档式导出/编辑的历史校验代码。
这些即使行数多，也承担正确性或兼容性职责。本文把它们放在"C 类（条件性/需替换）"而不是简单删除清单。
---

## 1. 安全清理候选（证据明确、行为面小）

### R-01 旧 Python EPUB 辅助模块与陈旧测试
**现有实现**
- `packages/core/wenyi_core/formats/ingest/epub_contexts.py`（约 178 行）
- `formats/ingest/epub_toc.py`（约 179 行）
- `formats/assemble/epub_navigation.py`（约 169 行）
- `formats/assemble/epub_presentation.py`（约 87 行）
- 合计约 613 行；另有 `formats/ingest/epub_package.py`（约 106 行，OPF/容器读取辅助，仅被旧代码使用）。
**当前问题/证据（`VERIFIED`）**
- 在本阶段对 `packages/core/wenyi_core`、`packages/cli`、`packages/backend`、`apps` 的 Python 文件全文检索中，上述四个模块与 `ingest/epub_package.py` 均**没有生产导入**。
- 唯一命中的生产文件是 `epub_navigation.py:9` 导入 `ingest.epub_toc`——而 `epub_navigation.py` 自身也无人导入。
- 测试引用（共 17 处、6 个文件）：

| 测试文件 | 命中数 | 说明 |
| --- | ---: | --- |
| `test_assemble.py` | 5 | L19、2322、2371、2383、2397（`_rewrite_html_document`/`_rewrite_toc`/`_is_nav`） |
| `test_epub_concurrency.py` | 2 | L177 等 |
| `test_export_guards.py` | 1 | L19 |
| `test_ingest.py` | 7 | L15-18 导入 `epub_contexts`、`epub_package`、`epub_toc` 辅助函数 |
| `test_object_contexts.py` | 1 | L11 |
| `test_epub_objects.py` | 1 | L13 |

- 真实生产路径使用 Rust：EPUB 注解上下文由 `rust/src/epub/ingest.rs` 的 `contexts` 计算；呈现与 TOC/OPF 重写由 `rust/src/epub/export.rs` 的 `rewrite_xml`/`rewrite_nav`/`present` 完成；HTML 呈现由 `html_present` 完成。
- 旧 Python 实现与原生规则可能已漂移，却持续给出"这一路径有测试覆盖"的错觉（Stage 2 TD-21）。
- 不要混淆：`formats/assemble/epub_package.py`（`write_epub`）是**活代码**，被 `epub_writer.py` 与 `mineru_epub.py` 导入；`formats/ingest/epub_package.py` 才是死代码。
**目标/建议动作**
1. 盘点上述测试中仍有效的断言（OPF/NCX 命名空间保持、垂直书写覆盖 CSS、bilingual CSS 注入、TOC 标题按原 href 精确替换、`epub_contexts` 对片段索引/自链接/note 提升规则等），逐条改写为针对**原生导出/编辑**的端到端断言，或确认已由 `test_epub_native.py`、`test_epub_objects.py`、`test_epub_package.py` 覆盖；
2. 删除只测旧内部函数的用例与导入；
3. 删除 5 个旧模块（4 个 + `ingest/epub_package.py`），并确认 `test_architecture_boundaries.py` 的豁免/引用清单只减不增。
**涉及模块**：`formats/ingest/{epub_contexts.py,epub_toc.py,epub_package.py}`、`formats/assemble/{epub_navigation.py,epub_presentation.py}`、上述 6 个测试文件。
**依赖条件**：无代码依赖；需要能运行 Core 测试的环境；先完成断言盘点。
**风险**：若某条旧规则只在原生路径缺失（例如极端命名空间/畸形 OPF 的序列化兼容），删除后才发现回归；因此"先迁移断言、后删模块"。低风险、可单 PR 回滚。
**开发/验证成本**：S–M（含测试改写）；验证需 Core 相关测试 + `test_architecture_boundaries.py` + Ruff check/format。
**优先级 / 是否值得实施**：P1 / **值得**。这是最低风险、最高"测试诚实度"收益的裁剪。
---

### R-02 未使用的前端依赖
**现有实现**
- `packages/ui/package.json` 声明：`"@hookform/resolvers": "^7.0.9"`（L24）；`"react-dropzone": "^14.2.0"`（L37）；`"react-hook-form": "^7.92.0"`（L38）；`"zod": "^3.23.0"`（L42）
**当前问题/证据（`VERIFIED` 静态检索）**
- 在 `packages/ui/src`、`apps/web/src`、`apps/desktop/frontend/src` 的 `.ts/.tsx` 中检索来自 `zod|react-hook-form|@hookform/resolvers|react-dropzone` 的 import：**0 命中**。
- 这些包会进入安装体积、锁文件与依赖升级/供应链面；也可能让维护者误以为存在 schema 校验或表单库约定（Stage 2 TD-34）。
**目标/建议动作**
- 确认无近期规划用途后，从 `packages/ui/package.json` 移除四项并更新 `pnpm-lock.yaml`；
- 清理因它们产生的间接依赖（如适用）。
**涉及模块**：`packages/ui/package.json`、`pnpm-lock.yaml`（由包管理器生成）。若 `apps/*` 其它包从未声明，无需改动。
**依赖条件**：需要可运行 `pnpm install`、`pnpm -C apps/web` 与 `pnpm -C apps/desktop/frontend` 的 typecheck/build/边界测试的环境；本阶段未运行。
**风险**：低；唯一风险是存在本次静态检索未覆盖的引用（未检索 `.js/.mjs`、测试文件或动态 `import()`，`UNKNOWN`），删除前全仓再检索一次即可。
**成本 / 优先级 / 是否值得实施**：S / P1（低风险、快收益）/ **值得**。
---

### R-03 前端 TypeScript 双主版本
**现有实现**
- 根 `package.json:31` 与 `packages/ui/package.json:48`：`typescript: ^5.9.3`；
- `apps/web/package.json:32` 与 `apps/desktop/frontend/package.json:37`：`typescript: ^7.0.2`。
- 以上为声明事实；实际安装结果与 pnpm 解析以 lock/环境为准（`UNKNOWN`）。
**当前问题/理由**
- 同一 monorepo 同时解析两套编译器主版本，类型行为、构建产物或 IDE 诊断可能不一致；
- 共享 UI 在根/包侧 5.x 检查，在 app 侧 7.x 构建（Stage 2 TD-34）。
**目标/建议动作**
- 先确认 7.0.2 的引入原因（是否需要其新特性/性能）与 5.9.3 的必要性；
- 选择单一版本并统一根与各包声明；
- 验证 `test:frontend-boundaries`、两端 typecheck/build、共享 UI 类型检查。
- 这属于"收敛"而非纯删除。
**涉及模块**：根与三个子包的 `package.json`、`pnpm-lock.yaml`、CI 的 typecheck job。
**依赖条件**：可运行 pnpm 工具链；确认桌面/Web 的 Vite 插件与 tsconfig 对目标版本兼容。
**风险**：中（版本切换可能暴露类型错误或构建差异）；不涉及运行时。
**成本 / 优先级 / 是否值得实施**：S–M / P2 / **有条件值得**；若升级/降级导致大量无关修复，可拆成独立任务延后。
---

### R-04 上游绑定的 `/land` 与 `release-notes` skill
**现有实现**
- `.agents/skills/land/SKILL.md`：第 22-23 行写 "This workflow applies to `BigDawnGhost/wenyi`"，要求 `origin` 为 `https://github.com/BigDawnGhost/wenyi.git`；Stage 2 读取到第 66-69、294、338-345、367、381 行附近硬编码上游 PR/checks/merge 目标；本次抽检了 L16-28、L39、L52。
- `.agents/skills/release-notes/SKILL.md`：与发布说明生成配套；本次抽检其 L16-42 为通用约束，是否仍有上游特定步骤 `UNKNOWN`（未通读）。
**当前问题/证据**
- 个人版唯一远端不是上游时，`/land` 可能向 `BigDawnGhost/wenyi` 发 PR/合并或按错误校验等待；
- Stage 2 将其列为 P1 治理风险（TD-06）。
**目标/建议动作**
- 由维护者确认个人版是否还需要这两个 skill；
- 不需要则删除；
- 需要则把仓库/远端/合并门禁改写为个人仓库并去掉上游地址（不能仅改一行 URL 而保留上游 checks）；
- 同步检查 `AGENTS.md`/`.agents` 中的引用。
**涉及模块**：`.agents/skills/land/**`、`.agents/skills/release-notes/**`（如改写/删除）、`.agents` 下相关索引文件。
**依赖条件**：维护者决策（治理类，非技术验证）；不涉及业务代码与测试。
**风险**：低–中（若还有 agent 依赖该 skill 的自动化流程，需同步替换操作方式）。
**成本 / 优先级 / 是否值得实施**：S / P1 / **值得（经确认后）**。
---

### R-05 上游仓库 guard 的发布/文档工作流
**现有实现**
- `.github/workflows/publish-pypi.yml:250,272`：以 `github.repository == 'BigDawnGhost/wenyi'` 作为发布 job 条件；
- `.github/workflows/docs.yml:50,60`：以同一条件限制文档部署；
- `scripts/release/desktop_updates.py:167`：`--repository` 默认值仍为 `BigDawnGhost/wenyi`；
- `apps/desktop/build.rs:8`：`DEFAULT_UPDATE_REPO` 同为上游（另见 R-06）。
**当前问题/证据**
- 在个人仓库中这些 guard 使 job 永不执行，属"死门禁"；
- 同时保留了上游身份文本，容易误判发布范围或误用上游凭据；
- `desktop_updates.py` 的默认值在未传 `--repository` 时会把 `latest.json` 的下载 URL 指向上游（工作流实际传了 `--repository "$GH_REPO"`，见 `desktop.yml:451-454`，但本地手工执行仍可能踩到）。
**目标/建议动作**
- 不要"裸删"发布工作流；
- 改为显式的个人发布策略：禁用/删除 PyPI 发布 job、改文档部署条件为个人仓库或关闭、将 `desktop_updates.py` 的默认值改为必填参数或从环境读取；
- 同步 `docs/development/releasing.md` 与 [github 独立化审计](../../reports/stage2/github-independence-audit.md) §7。
**涉及模块**：`.github/workflows/*.yml`、`scripts/release/desktop_updates.py`、`apps/desktop/build.rs`。
**依赖条件**：维护者的发布/GitHub 策略；需要知道个人仓库名与是否使用签名 secrets。
**风险**：改动 CI 条件可导致意外发布或文档不部署；必须逐 workflow 审阅。
**成本 / 优先级 / 是否值得实施**：S / P2 / **有条件值得**（先决策，后改动）。
---

### R-06 更新源默认值
**现有实现（`VERIFIED`）**
- `apps/desktop/build.rs:8`：`const DEFAULT_UPDATE_REPO: &str = "BigDawnGhost/wenyi"`；
- `build.rs:60-69`：未设置 `WENYI_UPDATE_REPO` 时使用默认值并注入 `cargo:rustc-env`；
- `apps/desktop/src/updates.rs:32-37`：用编译期 `REPO` 构造 `latest.json` 地址与可信 URL 前缀（并发布 GitHub API 地址）。
**判断**
- 严格说这是"改默认值/强制配置"，不是删除；
- 安全价值高：个人构建不应默认信任上游更新源（TD-06）；
- 建议与 R-05 一并由维护者决定：要么默认指向个人仓库；要么无该环境变量时让构建/更新进入 `Unconfigured`（需改 `build.rs` + 测试）。
- **不在本阶段实施**。
**成本 / 风险 / 优先级**：S / 中（影响发布链）/ P1（如按个人版定位），实施前需发布流程评审。
---

## 2. 条件性候选 / 替换前不可移除

### C-01 旧 Python HTML 兼容路径
**现有实现**
- `html_reader._annotate_html_compat`（`formats/ingest/html_reader.py:165-303`）与 `html_reader._extract_chapter`；
- `formats/assemble/html_renderer.py` 的 `_render_segments_dom`（L255-420）、`html_inline.py`（`_annotation_restorations`、`_replace_block_content` 等）、`html_bilingual.py`（`_bilingual_source_markup` 等）；
- 原生 `html_annotate_document`、`html_backfill_plain`、`html_backfill_paired` 只接"规范子集"（`rust/src/html/ingest.rs:71-133`、`html.rs:94-108`、`html/paired.rs:112-258`）。
**为什么现在不能删（`VERIFIED`）**
- 真实网页 HTML 常含内联事件属性、非小写标签、未加引号属性、混合 `<head>`、模板/表单、非规范实体等，原生会返回 `None`；此时兼容路径是**唯一**可工作的实现。
- 乱序/属性顺序、空白折叠、保护子树（`html_is_protected`）等语义同样只在 Python 侧完整实现。
- 删除会把当前可导出的 HTML 变成失败。
**何时可缩减**：只有当原生覆盖范围扩大到与 Python 一致的语料，且有 `test_html_native.py`/`test_html_paired_native.py`/`test_html_translation.py`/`test_html_source_backfill.py` 之外的差分/黄金测试证明输出等价时，才能逐个下降为更窄的回退。
**判断**：**现在不做**；把它当作受契约保护的能力，而不是死代码。

### C-02 pypdf 回退路径
**现有实现**
- `pdf_babeldoc._PdfInspection._pypdf`（L135-190）：原生预检失败时懒加载；
- `pdf_writer._write_spreads`（L38-81）与 `pdf_links.merge_page_with_links`（L78-141）：原生拼版拒绝时使用；
- `mineru_api._prepare_chunks`（L304-325）：原生 `mineru_prepare_chunks` 返回 `None` 时用 `PdfReader/PdfWriter`。
**为什么保留（`VERIFIED`）**
- 原生 `pdf::Input`（`rust/src/pdf/mod.rs:182-220`）与 `pdf/flat.rs:92-192` 明确拒绝加密、`OCProperties`、`Extensions`、`OutputIntents`、透明组、Type3 字体、非设备色彩空间、不支持的资源类别等；
- 这些 PDF 在真实书库中常见。
**判断**：不可盲删。可以做的：
- 把"用了兼容写入器"从 debug 日志提升为可观察告警（见 [扩展提案](../feature-proposals/EXTENSION_PROPOSALS.md)）；
- 逐步为原生拒绝清单补最小 fixture，形成"哪些必须走 pypdf"的清单；
- 只有清单为空且有真实语料验证时才谈移除。

### C-03 `epub_dom` 的 `html.parser` 回退
**现有实现**
- `formats/markup/epub_dom.py:8-39` 仅在导入 `_epub_native` 抛 `ModuleNotFoundError` 且缺失名等于该模块（未构建的源码检出）时把 `xhtml_tokens` 置 `None`，改用 `BeautifulSoup(markup, "html.parser")`；
- 已安装但加载失败会重新抛出。
**判断**：体量很小、为未编译源码树提供可用性；生产路径几乎不触发。**保留**，无需列入裁剪。

### C-04 退役配置字段/别名
**现有实现**
- `PipelineConfig.retire_terminology_context`（`config.py:145-155`）：输入含 `pipeline.terminology_context` 时，`false` 静默删除，其它值报错提示改用 `glossary_note_workers`；
- `Config.set_experimental_prompt_genre`（`config.py:316-318`）：`set_prompt_genre` 的别名；
- 两者都有测试：`test_terminology_policy.py:15-17` 断言 `False` 可接受、`True` 拒绝；`test_glossary_note_loop.py:282` 用 `terminology_context: True` 期望报错；
- `set_experimental_prompt_genre` 是否还被调用（仓库内）未检索到生产调用，`UNKNOWN`。
**当前问题**
- 别名让"已移除的配置名"继续作为兼容表面存在；
- 直接删除会让仍保存旧 YAML 的项目从"`false` 可加载"变为未知字段报错（`PipelineConfig` 对 `extra` 的默认行为需确认，`UNKNOWN`），也可能破坏 SDK 调用方。
**建议**：**暂缓**。
- 先定义兼容窗口（例如：加载旧配置时警告并丢弃 `false`，在若干版本后的破坏性版本移除解析器与别名）；
- 确认持久化的 `config`/`configuration_backups` 中是否还有该字段（`UNKNOWN`，本阶段未扫描用户数据）。
- 优先级 P3、成本 S。

### C-05 Desktop `migration` 的读取半部
**现有实现**
- `apps/desktop/src/migration/mod.rs:11-25`：`snapshot_sources` 写快照；`Snapshot::load`/`verify`/`Entry` 仅有测试调用；
- 注释说明"当前构建没有调用者；调用者是下一版本首启"，并用 `#[allow(unused_imports)]` 保留编译；
- 测试确实使用 `Snapshot::load`（`migration/backup.rs:996,1002,1071`）。
**判断**
- 这不是死代码，而是**跨版本契约**（写入方与读取方可以是不同二进制）。
- 删除会移除以测试保护的下一版本读取接口。
- **不做删除**；若未来 Python 侧永久接管恢复且确认不再有 Rust 读取需求，再经 ADR 评审。

### C-06 旧 BabelDOC 提取缓存布局
**现有实现（`VERIFIED`）**
- `read_pdf_babeldoc` 写 `<cache_dir>/babeldoc_extract.json`（`pdf_babeldoc.py:405-406`）；
- `read_pdf_babeldoc_once` 写 `<cache_dir>/<source_sha256>/babeldoc_extract.json`（L426-435）；
- 前者不按源码哈希/pages 分区；后者带 pages 比较（`_saved_extract` L466-471）。
**判断**
- 旧布局的路径相关代码**不能先删**，因为 pipeline 的 `segmenter.load_document` 仍调用 `read_pdf_babeldoc`，会产生该路径上的缓存；
- SDK 的 `documents._load` 会把缓存根拼成 `<cache>/source`，两类入口可能共享目录。
- 正确顺序：
  1. 统一到按 `source_sha256`+pages 分区的单一布局；
  2. 先"双读单写"：兼容读旧路径、只写新路径；
  3. 若干版本后再删除旧读取分支。
- 与 [外部集成](../../knowledge/components/EXTERNAL_INTEGRATIONS.md) §3.3、TD-16 对应。

### C-07 旧插件安装/下载缓存/会话目录清理
**现有实现**
- `babeldoc_plugin._install`（L325-368）每次安装生成新的随机 32-hex 目录 `installed/<id>`；
- `downloads/<sha>.zip` 复用缓存；
- `_update` 成功后只切换 `plugin.json` 指针，未见删除旧 `installed/<旧 id>` 或旧下载 ZIP 的代码；
- `sessions/` 传给子进程 `--data-dir`（L446-447）；
- 唯一的 unlink 是下载临时 `.part`（`plugin_packages.py:113`）。
**当前问题**
- 这是"缺少清理"而非"存在废弃代码"；
- 旧版本、模型归档与 PDF 会话会累积（`INFERRED`，未测量）；
- 不能删除"当前/回滚所需"安装——更新失败时 `_update` 的 `settle()` 依赖 `previous` 安装目录仍存在（L296-299）。
**建议动作（条件性，非本阶段）**
- 在"成功提交一段时间后 + 非当前/非回滚目标 + 超出 N 个版本"的规则下清理旧 `installed/` 与 `downloads/`；
- 为 `sessions/` 设上限或由用户显式清理（会话删除意味着已解析 PDF 需重新 extract，须提示）；
- 清理不能破坏更新失败回滚。成本 S–M；优先级 P2；**值得做"加清理"**。

### C-08 重复 i18n 字典、格式白名单
**现有实现（`VERIFIED` 静态）**
- 共享 UI：`packages/ui/src/i18n/locales/en.ts`（715 行）与 `zh-CN.ts`（693 行），`catalog.ts` 组合；
- Desktop 另有 `apps/desktop/frontend/src/i18n.ts`（含 `diagnostics.*`、`babeldoc.*` 等 Desktop 专属文案）；
- 格式清单：后端 `packages/backend/wenyi_backend/routers/configuration.py:40-41` 的 `input_formats`/`output_formats`；Desktop 原生拖放 `apps/desktop/src/native_drop.rs:93` 硬编码扩展名白名单；`packages/ui/src/features/project-create/CreateProject.tsx:106-113,337` 从 `caps?.input_formats` 派生扩展名，并非第三份硬编码清单（对 Stage 2 表述的修正）。
**判断**
- Desktop 字典与共享字典是否完全重复、是否需要合并属于产品/架构取舍；合并可能让 Desktop 引入不必要文案或破坏打包剪裁。
- 格式白名单至少应让 Rust 与后端共享同一来源，或由后端下发后校验（原生拖放是安全准入，不能只信渲染进程）。
- **建议先"统一来源/键一致性测试"，再删旧副本**；现在列为条件性、P3。

### C-09 关于 "TT / 其它遗留代码"
- 本阶段在仓库内检索未发现独立的 "TT" 模块、目录或约定（`UNKNOWN`）；
- `packages/core/wenyi_core` 中 `precision`/`three_draft` 是仍在使用的翻译策略，不是死代码；
- `formats/ingest/epub_package.py` 与 `formats/assemble/epub_package.py` 的同名混淆已在 R-01 说明；
- 没有证据支持的"遗留路径"不列为删除候选，以免误删活代码。
---

## 3. 建议的推进顺序（若获批，不在本阶段执行）
1. **R-01**（先迁移/补原生路径断言，再删旧模块）→ 运行 Core 相关测试 + `test_architecture_boundaries.py`；这是后续任何 EPUB 重构的前提。
2. **R-02**（移未用前端依赖）→ 完整 `pnpm install --frozen-lockfile`、两端 typecheck/build、`test:frontend-boundaries`。
3. **R-04 / R-06 / R-05**（治理与更新源）→ 由维护者确认个人仓库与发布策略后分小 PR 做，先 R-06/R-04 再 workflow 条件；不触碰上游凭据。
4. **C-06 / C-07 / C-08**（缓存统一、旧插件清理、来源统一）→ 单独排期，先写兼容/回滚用例。
5. **C-01 / C-02** 不做"删除"型计划，只在扩展提案中讨论逐步缩减拒绝清单。
每个清理 PR 的完成条件：
- 删除后仍有等价的、针对**真实生产路径**的测试断言；
- 没有通过跳过测试来"变绿"；
- 相关 TD 条目更新状态；
- 未运行的环境写明未验证项。
---

## 4. 事实 / 推断 / 未验证
**事实（本阶段源码/文件检索直接可见）**
- 四个旧 EPUB 模块与 `formats/ingest/epub_package.py` 无生产导入，只被列出的 6 个测试文件引用；`epub_navigation.py:9` 是唯一的模块间导入（且该模块本身是死代码）；`formats/assemble/epub_package.py` 是活代码。
- `packages/ui/package.json` 声明但源码零导入的四个前端包（`zod`、`react-hook-form`、`@hookform/resolvers`、`react-dropzone`）。
- TypeScript 5.9.3 与 7.0.2 的声明差异。
- i18n 两套字典与 715/693 行的文件规模。
- 格式白名单在后端与 Rust 的硬编码位置；UI 由 `caps?.input_formats` 派生。
- `/land` skill 内含 `BigDawnGhost/wenyi` 与上游远端校验文本；发布/文档工作流的上游 guard；`desktop_updates.py` 与 `build.rs` 的上游默认仓库。
- `retire_terminology_context` 与 `set_experimental_prompt_genre` 的存在及现有测试断言。
- `migration/mod.rs` 的 `Snapshot::load` 仅测试调用。
- BabelDOC 缓存双布局；插件安装/下载/会话目录没有清理调用。
- pypdf/HTML 兼容路径被真实生产分支引用。
- `test_panic_injection.py` 存在但依赖 Cargo feature `panic-injection`。
**推断（`INFERRED`，未运行）**
- 删除旧测试后可能发现个别断言（命名空间序列化、垂直书写 CSS）在原生路径没有等价覆盖——所以 R-01 先迁移断言。
- 未使用前端依赖确实不被打包器引用（基于 `.ts/.tsx` 静态检索）；未检查所有非 TS 资源与生成产物。
- TypeScript 双版本可能造成类型/构建差异，但也可能被 pnpm 去重为单实例（未查看 lock 解析结果，`UNKNOWN`）。
- 插件旧安装/下载/会话会造成磁盘增长（规模未测量）；缓存双布局在 SDK 与 pipeline 共用 `source/` 时可能互相覆盖或导致重复调用外部服务（未复现）。
**未验证（`UNKNOWN`）**
- 任何测试/构建/包管理器/安装器命令均未运行；"删除后无回归"需在实施 PR 中实际验证。
- 旧配置字段在真实用户配置/数据库备份中的存在情况未扫描。
- `set_experimental_prompt_genre` 的外部 SDK 调用方未知。
- `release-notes` skill 是否含上游特定步骤未通读；`/land` 的完整行号引用来自 Stage 2 报告，本阶段仅抽检。
- "TT" 具体所指未在仓库中找到对应物。
- 插件二进制、Tauri updater 实际签名/安装行为未运行验证。
