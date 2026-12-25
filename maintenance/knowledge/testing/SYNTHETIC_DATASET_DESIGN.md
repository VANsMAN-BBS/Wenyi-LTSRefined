# Stage 5 合成数据集设计（SYNTHETIC_DATASET_DESIGN）

> 状态：Stage 5 合成数据集设计与实测（实测/隔离测试；未修改正式业务行为；仅含生成文本）
> 基线：main @ f85d2229（2026-12-25）
> 证据标记：VERIFIED / INFERRED / UNKNOWN / CONFLICTING（依次表示实测、静态推断、未验证、冲突证据）

## 1. 目标与边界

- 为可靠性、存储契约、备份恢复和后续故障注入提供**可重复、参数化、完全离线**的书籍状态。
- 生成器位于 [`packages/core/tests/stage5/synthetic.py`](../../../packages/core/tests/stage5/synthetic.py)，只通过公开 `Document`/`Chapter`/`Segment`/`GlossaryTerm` 模型与 `FileStorage`/`SqliteStorage` 接口写入状态，不使用真实书籍文本、私有样例、网络、真实 LLM 或原生 EPUB 扩展。
- 合成数据目录与报告只写入实验目录 `_wenyi_stage5_lab/synthetic/`（仓库外），仓库内仅保留测试代码。
- `VERIFIED` 表示本次在 lab 中实际运行并记录；`INFERRED` 表示根据源码静态阅读得出；`UNKNOWN` 表示未实测。

## 2. 生成器设计

### 2.1 参数与配置（`SyntheticParams`、`PROFILES`）

| 参数 | 含义 | small | medium | large |
| --- | --- | ---: | ---: | ---: |
| `chapters` | 章节数 | 10 | 100 | 50 |
| `segments_per_chapter` | 每章段落数 | 100 | 300 | 500 |
| 总段落数 | `chapters * segments_per_chapter` | 1,000 | 30,000 | 25,000 |
| `seed` | 随机种子 | 20261225 | 20261226 | 20261227 |
| `term_count` | 术语条数 | 20 | 60 | 80 |
| `conflict_count` | 冲突候选数 | 6 | 15 | 20 |
| `resolved_conflicts` | 已人工解决的冲突数 | 2 | 5 | 6 |
| `open_conflicts` | 未解决冲突数 | 4 | 10 | 14 |
| `events_per_chapter` | 每章事件数（另加首尾各 1 条全局事件） | 2 | 2 | 2 |
| 总事件数 | `2 + chapters * events_per_chapter` | 22 | 202 | 102 |
| `review_runs` / `review_artifacts_per_run` | Review 运行数与每次运行的额外产物数 | 2 / 2 | 3 / 3 | 3 / 3 |
| `usage_calls` / `usage_total_tokens` | 每章 1 次、每次 15 token | 10 / 150 | 100 / 1,500 | 50 / 750 |

- `--profile custom` 可任意调整 `chapters` 与 `segments_per_chapter`，因此规模可持续调大；`large` 是 **50×500** 的调整档，不宣称已生成 500×500（250,000 段）或 100×500 目标。
- `SyntheticParams.__post_init__` 校验名称、正数、冲突不超过术语数等约束。

### 2.2 生成流程（`build_document`、`generate_project`）

1. 使用固定伪词表（`_SOURCE_WORDS` 24 个自造英文音节词、`_TARGET_SYLLABLES` 16 个音节）与 `random.Random(seed)` 生成文本：
   - 源段形如 `S{chapter:03d}P{segment:04d} <6–11 个伪词>`；
   - 目标段形如 `T{chapter:03d}P{segment:04d} <拼接音节>`；不含任何真实书籍句子、专名或标题。
2. 每章计算 `source_digest = sha256(该章源文换行拼接)`，写入 `Chapter.meta["source_digest"]`；整份 `Document` 的 `content_sha256` 由 `content_sha256()` 对逻辑内容（标题、语言、章节、段落、anchor）做规范化 JSON 后求 SHA-256，不包含宿主绝对路径。
3. 将全部源段写入合成 `source.txt`，以其字节 SHA-256 作为 `source_sha256`。
4. 按后端创建存储（`SqliteStorage` 或 `FileStorage`），在 `store.lock()` 内：
   - `begin_initialization(source_digest)` → `init_from_document(document)` → 全部章节 `status="done"` → `save_manifest` → `ensure_source_identity`；
   - 术语：先插入 `term_count` 条 `SyntheticTermNNNN → SynthTargetNNNN`，对前 `conflict_count` 条再 upsert 候选 `SynthAltNNNN` 触发 `conflict`，对前 `resolved_conflicts` 条 `resolve_term(..., SynthFinalNNNN)` 并 `mark_conflicts_resolved`；
   - 事件：`synthetic_run_started`、每章 1 条 `batch_glossary_extracted(chapter=ci, start_index=0, count=segments_per_chapter)` 加 `events_per_chapter-1` 条 `synthetic_progress`、末尾 `synthetic_run_finished`；
   - 用量：每章记录 1 次 `UsageSample(prompt=10, completion=5, total=15)`，保存 `usage.json` 与分析占位；
   - Review 产物：`reviews/review-synthetic-NNN/result.json`、`usage.json`、`rounds/1/initial/chNNNN.json`，并向 `events.jsonl` 追加开始/完成记录；
   - 最后通过公开读取接口逐项校验计数，并运行 `full_integrity_report(store)`；若出现任何完整性发现则生成失败。

### 2.3 可重复性与完整性校验（`content_sha256`、`full_integrity_report`）

生成结束前断言：manifest 的 `source_sha256` 与源文件一致、章节数与状态为 `done`、`pending_chapters()==[]`、`stats()=={terms, open_conflicts}`、`load_latest_review_result()` 为最后一次 Review、事件数等于 `expected_event_count`、`completed_batch_glossary_keys(0)=={"0:<segments_per_chapter>"}`、完整性检查 0 发现。

## 3. 实际生成记录（VERIFIED）

以下数字来自本次在 lab 中实际执行的 6 次生成（`python -m tests.stage5.synthetic --profile <p> --backend <b> --out <lab>/synthetic --replace`），报告文件为 `_wenyi_stage5_lab/synthetic/{small,medium,large}_{sqlite,file}.json`，汇总为 `_wenyi_stage5_lab/synthetic/summary.json`。耗时为该机器单次运行的 `total_ms`，仅作参考。

| 档位 / 后端 | 章节×段落 | 状态 DB/文件字节 | 生成根目录文件数 / 总字节 | 生成耗时 ms | 完整性发现 |
| --- | --- | ---: | ---: | ---: | ---: |
| small / sqlite | 10×100 = 1,000 | `state.sqlite3` 540,672 | 4 / 611,577 | 228.128 | 0 |
| small / file | 10×100 = 1,000 | 章节与状态文件合计（最大 `source.txt` 70,653） | 29 / 471,241 | 390.766 | 0 |
| medium / sqlite | 100×300 = 30,000 | `state.sqlite3` 13,066,240 | 4 / 15,183,415 | 1,850.908 | 0 |
| medium / file | 100×300 = 30,000 | 章节与状态文件合计（最大 `source.txt` 2,116,923） | 127 / 13,118,004 | 2,470.614 | 0 |
| large / sqlite | 50×500 = 25,000 | `state.sqlite3` 10,870,784 | 4 / 12,632,789 | 1,466.039 | 0 |
| large / file | 50×500 = 25,000 | 章节与状态文件合计（最大 `source.txt` 1,761,753） | 77 / 10,916,239 | 1,800.621 | 0 |

说明：

- sqlite 生成根的 4 个文件为 `source.txt`、`run/state.sqlite3` 以及锁文件 `run/.run.lock`、`run/.schema.lock`；`non_lock_files=2`。file 后端除 `source.txt` 外，`run/` 下为 `manifest.json`、`usage.json`、`events.jsonl`、`analysis.json`、`chapters/ch*.json`、`reviews/...` 与若干锁文件。
- 同一档位在 file 与 sqlite 后端生成的 `content_sha256`、`source_sha256` 与全部计数完全一致（`summary.json` 中三项比较均为 `true`）：
  - small：`content_sha256` 前 16 位 `e04bfae0c546ae25`，`source_sha256` 前 16 位 `ebf2fee7ddb14515`；
  - medium：`fcc5da55d64560de` / `b03092ad1928348c`；
  - large：`d16406e8b19aa3ae` / `cf506bc43913b0e4`。
- 同一参数重复生成（跨后端、跨目录）哈希一致；更换 `seed` 后 `content_sha256` 改变（见测试 `test_synthetic_content_is_reproducible_across_backends_and_seed`）。
- 单测只在临时目录生成小型状态（3×6 及 `small` 级别），medium/large 仅由 lab CLI 运行，不纳入常规单测耗时。

## 4. 真实样例统计特征摘要（来自 lab 清单，不含私有文本）

数据来源：`_wenyi_stage5_lab/inventory/original_manifest.json`、`sample_schema_inventory.json`、`sample_content_profile.json`、`alias_map.json`（均只保存统计/哈希/结构化字段，不引用正文）。真实样例只读校验见 [`DATA_INTEGRITY_AUDIT.md`](../../audit/reliability/DATA_INTEGRITY_AUDIT.md)。

### 4.1 文件与数据库规模

| 项目别名 | pid（目录前缀） | `state.sqlite3` 字节 | `artifacts` 行 | `artifact_records` 行 | 章节统计行 | 术语行 | `term_conflicts` 行 |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| P1 | `0c0de7d6defe4470` | 57,233,408 | 1,063 | 6,898 | 60 | 2,183 | 142 |
| P2 | `104d9c541b4342e4` | 94,420,992 | 7,369 | 36,574 | 55 | 4,731 | 90 |
| P3 | `98b43d653fbd4144` | 84,840,448 | 1,042 | 7,144 | 17 | 4,053 | 169 |

- `original_manifest.json` 共 37 个文件、301,110,236 字节：P1/P2/P3 各 9 个文件（5 个 `.lock`、1 个 `project.json`、2 个 `.epub`、1 个 `state.sqlite3`），另含 `sanple/` 10 个文件（`.zip`/`.exe`/`.rar`，54,084,042 字节）。
- 三个样例的 `state.sqlite3` 均无 `-wal`/`-shm` 伴随文件（清单 `wal_present=false`、`shm_present=false`），`user_version=3`；`journal_mode=wal`（实际复制副本可写连接观测；早期 `immutable=1` 只读探测显示的 `delete` 是该只读视图的现象，不是真实模式；见 [DATABASE_QUERY_AND_LOCK_PROFILE](../../audit/database/DATABASE_QUERY_AND_LOCK_PROFILE.md) §1.1）。

### 4.2 内容统计与工程含义

- 章节/段落：`chapter_statistics` 行数为 60/55/17；清单中各章 `word_count` 合计 2,881/3,169/4,634，单章最大 137/197/740。Reader 投影行数为 29 章/1,374 段、12 章/728 段、12 章/4,487 段（三份样例的 reader 投影均只覆盖部分章节，属真实样例的历史状态）。
- 术语与冲突：术语 2,183/4,731/4,053 条；状态 `conflict` 78/83/110 条；`term_conflicts` 总行 142/90/169，未解决（`open_conflicts`）分别 142/90/167（P3 有 2 条已解决）。
- 段落修订：`segment_revisions` 共 5,306/5,195/7,853 条，按类型为 translation 2,881/3,169/4,634、polish 2,089/1,948/2,964、update 329/71/238、manual 7/7/17。
- 事件与产物：`events.jsonl` 记录 5,961/36,050/6,278 条；Review 运行事件 937/524/866 条；`reviews/review-*` 前缀产物 758/547/853 个，字符总量约 31.4M/41.2M/48.5M；单条 `events.jsonl` 最大字符 13,812/12,819/13,856。
- 对合成设计的启示（INFERRED）：真实状态以 SQLite 单文件承载大量 JSON 产物与 Review 历史；因此合成档位保留多章节、事件、术语冲突与 Review 产物，但**不追求**复刻真实 2k–4.7k 术语、3.6 万事件记录或 30–48M 字符 Review 产物规模。合成数据适合验证契约、完整性、备份与故障注入机制，不足以评估真实大书的存储/渲染性能。

## 5. 限制与后续

- 合成文本是无语言意义的伪词串，不能用于翻译质量、提示词质量或语言检测评估（UNKNOWN，不在 Stage 5 范围）。
- 生成器每次需指定新的/空目录，避免把旧数据误当本次生成结果；CLI `--replace` 只删除 `--out` 下同名目标目录。
- 未对 PG/Redis 合成状态做任何验证，见 [`TEST_INFRASTRUCTURE_DESIGN.md`](TEST_INFRASTRUCTURE_DESIGN.md) 与 [`STORAGE_CONTRACT_TEST_REPORT.md`](../../audit/database/STORAGE_CONTRACT_TEST_REPORT.md)。

## 6. 相关文档

- [TEST_INFRASTRUCTURE_DESIGN.md](TEST_INFRASTRUCTURE_DESIGN.md)
- [FAULT_INJECTION_FRAMEWORK.md](FAULT_INJECTION_FRAMEWORK.md)
- [PERFORMANCE_BENCHMARK_FRAMEWORK.md](PERFORMANCE_BENCHMARK_FRAMEWORK.md)
- [DATA_INTEGRITY_AUDIT.md](../../audit/reliability/DATA_INTEGRITY_AUDIT.md)
