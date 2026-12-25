# R-01 术语抽取失败与检查点修复（R01_GLOSSARY_CHECKPOINT_FIX）

> 状态：Stage 6 已实施并验证（R-01 FIXED）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测/源码） / `INFERRED` / `UNKNOWN` / `CONFLICTING`

---

## 1. 根因（`VERIFIED`）

- `packages/core/wenyi_core/steps/agents/glossary_extractor.py` 的 `GlossaryExtractor.extract` 原先调用 `_ask_json(..., key="terms", default=[])`。`Agent._ask_json_messages` 把 `ProviderRequestError`、`EmptyResponseError`、`TruncatedResponseError`、`JsonParseError` 以及非 `WenyiError/ValueError` 的异常捕获后返回 `default=[]`，导致 429/5xx/超时/连接断/响应丢失/空响应/非法 JSON 都被伪装为“成功但没有术语”。
- `GlossaryExtractor.dict_items` 对非数组或包含非对象项的 `terms` 仅记录 warning 并返回 `[]`，同样把结构非法当空成功。
- `TranslationService.extract_batch_glossary` 在 `extract_and_store` 返回后无条件 `store.log_event("batch_glossary_extracted", ...)`；该事件就是 `completed_batch_glossary_keys` 的完成检查点，所以失败批次被推进为已完成，续跑跳过该批次。

## 2. 修复前行为（Stage 5 复现，`VERIFIED`）

`fault-injection/repro_r01_r02.json`：`FakeClient` 对 `glossary.extract` 抛 `ProviderRequestError(429)` 时：

- `GlossaryExtractor.extract(...) == []`、`direct_extract_exception == null`；
- `extract_and_store` 返回全 0 摘要；
- `extract_batch_glossary` 返回全 0 摘要并写 1 条 `batch_glossary_extracted`，`completed_batch_glossary_keys(7)=={"0:1"}`。

## 3. 修复内容（`VERIFIED` 源码）

| 文件 | 变更 |
| --- | --- |
| `packages/core/wenyi_core/steps/agents/glossary_extractor.py` | 新增 `GlossaryExtractionError(WenyiError)`（默认 `code="glossary_extraction_invalid_response"`）；`extract` 改为直接 `self.client.complete(..., operation="glossary.extract", json_mode=True)` 后调用严格解析 `_parse_terms`，不再使用 `default=[]` 吞错。 |
| 同文件 `_parse_terms` | 用 `parse_json_result`：`repair_kind=="structural"` 抛 `GlossaryExtractionError(code="glossary_extraction_unconfirmed")`；根为对象时缺失 `terms`（非空对象）、`terms` 非数组、数组含非对象项抛 `glossary_extraction_invalid_response`；根为数组时按项校验；`[]`、`{"terms": []}` 与向后兼容的空对象 `{}` 是成功空结果。Provider/解析异常原样传播（`ProviderRequestError` / `EmptyResponseError` / `TruncatedResponseError` / `JsonParseError`）。 |
| `packages/core/wenyi_core/steps/terms.py` | 公共 SDK `TermExtractor.extract` 保留可选积木的 best-effort 兼容：只把 `GlossaryExtractionError`/`ProviderRequestError`/`EmptyResponseError`/`TruncatedResponseError`/`JsonParseError` 降级为 `[]` 并 warning；`ConnectionError` 等传输错误仍传播（保持 `test_failed_requests_raise_instead_of_returning_the_old_text` 语义）。工作流路径走 `GlossaryExtractor.extract_and_store`，不受该兼容回退影响。 |
| `packages/core/wenyi_core/pipeline/translate/translation.py` | 无需改动事件顺序：`extract_and_store` 成功返回后才 `store.log_event("batch_glossary_extracted", ...)`；异常自然中断 `_translate_batch` / `_resume_batch` / `_finish_chapter`，不写检查点。 |

**持久化顺序**：有效抽取结果 → `extract_and_store` 逐条 `upsert_term` → 全部成功 → `batch_glossary_extracted` 事件（检查点）。`upsert_term` 对相同 source/target 幂等（`unchanged`），所以“术语已写入、检查点事件失败”的重试不会重复或破坏术语。

## 4. 修复后行为（`VERIFIED` 测试）

新增 `packages/core/tests/stage6/test_r01_glossary_checkpoint.py`（21 个用例）覆盖：

1. **7 类失败**（`rate_limit_429`、`server_error_5xx`、`timeout`、`connection_drop`、`response_lost`、`empty_response`、`invalid_json`）：`extract` 抛明确异常；真实 `extract_batch_glossary` 抛异常；术语统计 0、事件 0、检查点 `set()`。
2. **合法空结果**：`[]`、`{"terms": []}`、`{}` 返回 `[]`，`extract_batch_glossary` 写 1 条事件并推进 `{"0:1"}`。
3. **合法非空结果**：先持久化术语（`inserted=1`），再写检查点事件，摘要与术语库一致。
4. **非法结构**：`{"terms": 3}`、`{"terms": ["not-an-object"]}`、`{"no_terms": []}`、`"3"`、`"\"terms\""` 抛 `GlossaryExtractionError`；缺少括号的结构修复 JSON 抛 `code="glossary_extraction_unconfirmed"`。
5. **术语持久化失败**：`GlossaryStore.upsert_term` 抛 `OSError` → 无事件/无检查点；恢复后重试成功写入 1 条术语、1 条事件、检查点。
6. **检查点写入失败**：`store.log_event` 抛 `OSError` → 术语已写入（1 条）但无事件/无检查点；重试返回 `unchanged=1`、术语仍 1 条、事件 1 条、检查点推进。
7. **失败后续跑不跳过、成功后续跑不重做**：真实 `Orchestrator`/`TranslationService.translate_chapter` 在翻译目标已保存后首次术语抽取 429 抛错（章节仍 pending、无 batch 检查点）；新进程续跑只重跑术语抽取/章节收尾，不再次调用 `translation.body`，最终章节 done、检查点 `{"0:1"}`；已完成章节的 `load_translation_inputs(...).targets == []`，不重复处理已完成批次。
8. **SDK 兼容**：`TermExtractor.extract` 对不可用回复仍返回 `[]`，不破坏公开 SDK 行为。

**Stage 5 基线测试翻转**：`packages/core/tests/stage5/test_stage5_reliability_baseline.py` 中 R-01 两个基线特征化测试已按 Stage 5 文档“修复后翻转断言”的约定改为断言失败传播/不写检查点（见 `REGRESSION_AND_COMPATIBILITY_REPORT.md`）。Stage 5 其余测试与全部 Stage 5 文档未改写。

## 5. 兼容性与剩余风险

- **错误类型**：新增 `GlossaryExtractionError`（`WenyiError` 子类）；调用方若捕获 `WenyiError` 或 `Exception` 均能看到，错误消息不包含模型原始文本/凭据。`ProviderRequestError` 等原异常类型保留。
- **`{}` 兼容**：模型返回空对象被当作成功空结果（与旧 `_ask_json` 行为兼容，也保证既有文档示例 `return "{}"` 的工作流通过）；非空对象缺 `terms` 仍是显式失败。如果产品希望空对象也视为非法，可在后续版本调整并同步测试/兼容说明。
- **公共 SDK 回退**：`TermExtractor.extract` 仍会把分类抽取/解析错误转为 `[]`（可选积木语义）；若 SDK 调用方需要严格失败，应直接使用 `GlossaryExtractor.extract`/`extract_and_store` 或后续增加 opt-in strict 参数（本阶段未改公开签名）。
- **未验证**：真实 Provider 的错误分类/重试/限流行为仍为 `UNKNOWN`（仅 Fake）；`chapter_glossary_extracted` 章节级抽取失败时同样会阻止 `chapter_done` 并在续跑重试（代码路径一致，已有测试覆盖 batch 级与续跑；章节级单测未单列，`INFERRED` 由同一 `extract_and_store` 路径保证）。
