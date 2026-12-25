# Stage 5 故障注入与可靠性实测报告（FAILURE_INJECTION_REPORT）

> 状态：Stage 5 故障注入/基线复现实测（实测/隔离测试；未修改正式业务行为）
> 基线：main @ f85d2229（2026-12-25）
> 证据标记：VERIFIED / INFERRED / UNKNOWN / CONFLICTING（依次表示实测、静态推断、未验证、冲突证据）

## 1. 范围与证据

- 风险定义与编号沿用 Stage 4 [`TRANSLATION_CORE_RELIABILITY_AUDIT.md`](TRANSLATION_CORE_RELIABILITY_AUDIT.md) §5（R-01…R-20）。
- 本次只对以下内容做了**实际运行验证**：
  1. R-01（术语抽取失败静默为空并写入完成检查点）与 R-02（共享 `UsageTracker` 的两个 `UsageCoordinator` 重复计费）的基线复现；
  2. R-16 的运行时事实（`UsageTracker.record(..., None, ...)` 不入账）；
  3. R-11 的 File/SQLite `state_lock` 语义差异（共享存储契约）；
  4. 10 种离线 provider 场景在 `ScriptedFakeClient` 与 `ScriptedFakeProvider` 上的行为；
  5. 测试进程内故障注入（保存前/后、提交后确认丢失、provider 返回后确认丢失、模拟导出发布）。
- 证据文件：`_wenyi_stage5_lab/fault-injection/repro_r01_r02.json`、`repro_r03_lockgap.json`、`repro_r05_export.json`、`repro_r06_runtime.json`（lab 实测）、`_wenyi_stage5_lab/logs/stage5_infra_pytest.txt` / `stage5_infra_pytest_final.txt`（69 passed）、`_wenyi_stage5_lab/contract/storage_contract_report.json`。
- 未执行项在 §6 明确标为 `UNKNOWN`；**未复现的风险不当作已确认运行时事实**。

## 2. R-01：术语抽取失败静默为空，仍记录完成检查点

### 2.1 实际复现结果（VERIFIED）

来源：`_wenyi_stage5_lab/fault-injection/repro_r01_r02.json`（FakeClient 抛 `ProviderRequestError(status_code=429, reason="rate_limited", resumable=True)`），并由 [`test_stage5_reliability_baseline.py`](../../../packages/core/tests/stage5/test_stage5_reliability_baseline.py) 的 `test_r01_*` 固化为基线特征化测试。

| 调用 | 实际结果 |
| --- | --- |
| `GlossaryExtractor.extract(...)`（429） | 返回 `[]`，**无异常**（`direct_extract_exception: null`） |
| `GlossaryExtractor.extract_and_store(glossary, ...)` | `{"inserted":0,"conflict":0,"unchanged":0,"history_matched":0,"history_aligned":0,"history_unresolved":0}`，术语库 `terms=0, open_conflicts=0` |
| `TranslationService.extract_batch_glossary(glossary, FileStorage, chapter=7, start_index=0, batch=[1 段], ...)` | 同上全 0 摘要 |
| `FileStorage.list_events(event_type="batch_glossary_extracted")` | **1 条事件**：`chapter=7, start_index=0, count=1, summary` 为全 0 |
| `FileStorage.completed_batch_glossary_keys(7)` | **`{"0:1"}`**（失败抽取被当作已完成批次检查点） |

本次新增测试还覆盖了 7 种失败场景（`rate_limit_429`、`server_error_5xx`、`timeout`、`connection_drop`、`response_lost`、`empty_response`、`invalid_json`）：`GlossaryExtractor.extract` 全部返回 `[]`，且每次 `client.calls == 1`、`client.sent_calls == 1`、`attempts[0]["request_sent"] is True`；正常响应对照测试可抽取 `Alpha → 阿尔法 (person)`。`test_r01_failed_batch_extraction_still_logs_completed_checkpoint` 固化了“失败仍写 `batch_glossary_extracted` 与检查点 `{"0:1"}`”的当前行为。

### 2.2 静态原因（VERIFIED 代码 / INFERRED 影响）

- [`glossary_extractor.py`](../../../packages/core/wenyi_core/steps/agents/glossary_extractor.py) 约 101–118 行：`extract()` 调用 `_ask_json(..., key="terms", default=[])`。
- [`steps/agents/base.py`](../../../packages/core/wenyi_core/steps/agents/base.py) 约 26–31、39–45、144–185 行：`_FALLBACKABLE_ERRORS` 包含 `ProviderRequestError`、`EmptyResponseError`、`TruncatedResponseError`、`JsonParseError`；`_ask_json_messages` 捕获这些异常并返回 `default`（仅记录 warning）。
- [`translation.py`](../../../packages/core/wenyi_core/pipeline/translate/translation.py) 约 549–586 行：`extract_batch_glossary` 不区分“成功抽取 0 条”与“失败回退为空”，无条件写 `batch_glossary_extracted` 事件并返回摘要，调用方据此记录已完成的术语检查点。

**测试标记**：基线特征化 / 修复后需翻转断言（当失败不再写完成检查点或不再返回全 0 时更新测试）。

## 3. R-02：两个 `UsageCoordinator` 共享同一 `UsageTracker` 时重复计费

### 3.1 实际复现结果（VERIFIED）

来源：`_wenyi_stage5_lab/fault-injection/repro_r01_r02.json` 与 [`test_stage5_reliability_baseline.py`](../../../packages/core/tests/stage5/test_stage5_reliability_baseline.py) 的 `test_r02_two_coordinators_sharing_one_tracker_double_count[file|sqlite]`。

测试步骤：创建一个 `UsageTracker`，两个 `UsageCoordinator` 都从同一 tracker 初始化（初始 checkpoint 均为 0）；第 1 次记录 7/3/10 tokens 后 `a.flush(scope="a")`；第 2 次记录后 `b.flush(scope="b")`；读账本；再 `a.flush(scope="a-final")`。

| 后端 | 步骤 | calls | prompt | completion | total |
| --- | --- | ---: | ---: | ---: | ---: |
| File / SQLite 一致 | 第 1 次记录后 `a.flush` | 1 | 7 | 3 | 10 |
| 同上 | 第 2 次记录后 `b.flush`（期望 calls=2） | **3** | 21 | 9 | 30 |
| 同上 | 此时账本 `load_usage()["totals"]` | **3** | 21 | 9 | 30 |
| 同上 | 再次 `a.flush(scope="a-final")` | **4** | 28 | 12 | 40 |
| 同上 | tracker 真实累计 `tracker.summary()["totals"]` | 2 | 14 | 6 | 20 |

- 两次真实调用被记成 3 次，重复 1 次；两个协调器各自从自己的旧 checkpoint 计算增量并合并进同一账本。`usage_summary` 事件按顺序记录 scope `["a","b","a-final"]`。
- 本次复现在 File 与 SQLite 两个后端结果一致（`expected_calls=2`、`observed_ledger_calls=3`、`duplicated=true`）。

### 3.2 静态原因（VERIFIED 代码）

- [`runtime_usage.py`](../../../packages/core/wenyi_core/pipeline/run/runtime_usage.py) 约 31–43 行：`UsageCoordinator.__init__` 把 `source.usage_summary()` 存为实例私有 `_checkpoint`。
- 同文件约 46–81 行：`flush()` 在 `self._lock` 下读取共享 source 当前值，用 `usage_delta(current, self._checkpoint)` 计算增量，再把增量合并到 `store.load_usage()` 并 `prepare_usage_commit`/`recover_usage` 发布；最后更新自己的 `_checkpoint = current`。两个协调器共享 tracker 时，后 flush 者会把先前协调器已经计入账本的历史增量再次合并。
- Stage 4 审计提到的 `pipeline/run/runtime.py` 共享客户端接线为静态推断来源（`INFERRED`，本次未改业务代码验证其装配路径）；本次直接以两个协调器共享 tracker 的单元场景复现了机制。

**测试标记**：基线特征化 / 修复后需翻转断言（共享 tracker 时账本 calls 应保持等于真实记录次数）。

## 4. R-16 运行时事实（VERIFIED）

`test_r16_missing_usage_sample_is_not_counted`：`UsageTracker.record("cheap", None, "synthetic.failure")` 后再记录一次有效 `UsageSample(prompt=5, completion=2, total=7, cache_hit=0)`，结果 `totals.calls == 1`、`totals.total_tokens == 7`，`by_stage` 中不存在 `synthetic.failure`。与 [`llm/usage.py`](../../../packages/core/wenyi_core/llm/usage.py) 约 298–309 行 `if sample is None: return` 一致。**provider 在无 usage 返回/失败请求时是否实际计费为 `UNKNOWN`**（需要真实计费数据，本次不调用真实服务）。

## 5. 离线 Provider 场景与故障注入实测（VERIFIED）

### 5.1 FakeClient / FakeProvider 场景结果

实现：[`fake_provider.py`](../../../packages/core/tests/stage5/fake_provider.py)；测试：`test_scripted_fake_client_scenarios_record_attempts`、`test_scripted_provider_*`。

| 场景 | `ScriptedFakeClient`（直接调用） | `ScriptedFakeProvider`（走真实 `provider_retry`） |
| --- | --- | --- |
| `normal` | 返回 `"[]"`（json_mode）；发送 1 / 收到 1 | 成功返回 `"[]"`；发送 1 / 收到 1 |
| `delay` | sleep 0.03 s 后返回；实测耗时 ≥ 0.025 s | sleep 0.03 s 后成功；attempt outcome `delayed_response` |
| `timeout` | 抛 `ProviderRequestError(reason="timeout")` | 单次失败 `ProviderRequestError`；`max_retries=1` 时重试 1 次成功后成功 |
| `connection_drop` | 抛 `ProviderRequestError(reason="connection")` | 同上，单次失败，重试后成功 |
| `response_lost`（请求已发出、响应丢失） | 抛 `ProviderRequestError(reason="connection")`，`sent_calls=1`、`received_responses=0` | 同上；发送计数 1、收到 0；重试后成功（发送 2/收到 1） |
| `rate_limit_429` | 抛 `ProviderRequestError(status=429, reason="rate_limited")` | 单次失败；重试后成功；两次 429 且 `max_retries=1` 时记录 1 次 `llm_retry_wait`、1 次 `llm_retry_exhausted`，发送 2/收到 0 |
| `server_error_5xx` | 抛 `ProviderRequestError(status=503)` | 单次失败；重试后成功 |
| `empty_response` | 返回 `""`（解析层将判空失败） | 抛 `EmptyResponseError`；重试后成功（发送 2/收到 1） |
| `truncated_response` | 抛 `ProviderRequestError(reason=None)` | 抛 `TruncatedResponseError`，**不重试**（`max_retries=2` 仍只发送 1 次、无 sleep） |
| `invalid_json` | 返回固定非法文本 `@@@ not valid json @@@` | 原样返回该文本（adapter 层不报错；调用方解析失败） |

- 重试测试中 6 种瞬态场景重试一次均成功：`sent_calls=2`、`received_responses=1`、`log["sleeps"]` 长度 1、事件含 `llm_retry_wait`（ProviderAdapter 直接调用不会发出 Router 层的 `llm_request_completed`，该事件只在 `RoutedLLMClient._complete` 中产生）。
- 全部为本地字符串/异常，无网络、无 API key、无真实外部服务。

### 5.2 故障注入实测（合成状态）

测试：`test_fault_injector_is_off_by_default`、`test_fault_injector_requires_pytest_process`、`test_fault_injector_rules_recording_and_guards`、`test_fault_intercept_save_commit_and_provider_lifecycle[file|sqlite]`。

| 注入点 | 实际观察 |
| --- | --- |
| 默认/非 pytest | 未启用 injector 不记录、不触发；删除 `PYTEST_CURRENT_TEST` 后 `FaultInjector(enabled=True)`/`enable()` 抛 `RuntimeError`，保持 disabled |
| `save.before` on `store.write_artifact` | 抛出 `OSError("save-before")` 后 `read_artifact("custom/fault.json") is None`：未写入 |
| `save.after` on `store.write_artifact` | 抛出 `OSError("save-after")` 后 `read_artifact(...) == {"v": 2}`：数据已写入但调用方见错 |
| `commit.after` on `store.save_chapter_with_status` | 抛 `OSError("ack-lost")` 后章节 target 与 manifest 状态 `done` 均已提交；再次执行同一调用成功且状态不变（幂等重试） |
| `provider.after` on `ScriptedFakeClient.complete` | 抛 `OSError("provider-ack-lost")` 后 `client.calls == 1`、`client.received_responses == 1`（请求已发出并收到响应），下一次调用正常返回 `"[]"` |
| `export.render` 前置注入（模拟目标文件） | 抛 `OSError("render-before")` 后目标文件不存在 |
| `export.publish` 后置注入（模拟目标文件） | 抛 `OSError("publish-ack-lost")` 后目标文件已存在且内容为 `"complete"` |

这些是**测试注入下的行为**：证明框架可用及对应存储/客户端边界的失败语义，不等于真实导出渲染器、真实 Desktop worker 或真实 provider 已全部验证。

### 5.3 补充端到端故障复现（主实验，lab 隔离）

以下三个复现脚本位于 `_wenyi_stage5_lab/fault-injection/`，不修改业务代码、不调用真实模型/网络：

| 风险 | 复现脚本 → 结果 | 实测结果（VERIFIED） | 结论边界 |
| --- | --- | --- | --- |
| R-03 `run_steps` 跨步锁间隙 | `repro_r03_lockgap.py` → `repro_r03_lockgap.json`、`logs/repro_r03.txt` | 在合成 TXT 上运行 `Orchestrator.run_steps(source, {"translate","assemble"})`，用测试期 `FileStorage.lock` 包装记录到 4 次锁获取：主线程 translate 锁 265.15 ms → 并发短锁写者 80.33 ms → 主线程下一阶段锁 158.51 ms → 主线程末段锁 46.09 ms；主锁之间间隙 1.17 ms，写者在间隙中成功进入并完成 80.33 ms 持锁 | **锁间隙真实存在，短锁写者可在 translate 与后续阶段之间进入**；未断言/未构造“整章回写覆盖该写者修改”的数据结果（真实覆盖影响仍 `UNKNOWN`，静态机制见 §6） |
| R-05 导出失败/取消清理 | `repro_r05_export.py` → `repro_r05_export.json`、`logs/repro_r05_export.txt` | 使用 `ExportDependencies` + 模拟 `exports` 存储与 `render`：① `render` 创建私有输出 `exports/p1/1/partial.epub` 后抛 `RuntimeError` → 记录 `claim`+`fail`，**私有文件残留**（`private_output_left_behind=true`）；② `render` 睡眠 600 ms，调用方在 100 ms 时取消 → 任务在取消后 **493.4 ms** 才以 `CancelledError` 结束，且 `publish` 仍被调用（`published_after_cancel=true`） | 证明失败目录未清理、取消被 `shield` 等待渲染完成且仍发布；使用的是模拟 render/exports（未运行真实导出器/Desktop worker、未真实写已发布目录），真实 worker 清理路径 `UNKNOWN` |
| R-06 Desktop workflow 并发上限 | `repro_r06_runtime.py` → `repro_r06_runtime.json` | 在 `LocalRuntime.enqueue` 上用测试期构造（`FakeBackend`、伪造 `_run_job` 每次 sleep 0.3 s）连续 enqueue 10 个翻译任务：80 ms 后 `active=10`、`_workflows` 存活 10 个、`max_concurrent_workflows_observed=10`，`enqueue` 未配置并发上限 | 证实当前 `LocalRuntime` 对每次 enqueue 直接创建任务、无全局上限；未测真实 CPU/内存/数据库压力与多项目资源耗尽，压测影响 `UNKNOWN` |

## 6. 其他 Stage 4 风险的实际检查状态

| 风险 | 实际检查 | 状态 |
| --- | --- | --- |
| R-03 锁间隙/覆盖并发编辑 | §5.2 单线程 `save.before/after`/`commit.after`；§5.3 真实 `run_steps` 文件存储锁跟踪观察到锁间隙（1.17 ms）且并发短锁写者可进入（80.3 ms） | 锁间隙 **VERIFIED**；实际整章回写覆盖已提交编辑 **UNKNOWN**（未构造双写者数据覆盖） |
| R-04 取消/暂停不中断 HTTP | 未运行取消/暂停执行器；FakeProvider `delay` 只证明延迟路径 | **UNKNOWN** |
| R-05 导出取消/清理 | §5.2 模拟守卫；§5.3 `ExportDependencies` + 模拟 render/exports 实测失败残留私有文件、取消等待渲染完成并仍发布 | 失败清理/取消语义 **VERIFIED（模拟 render/exports）**；真实导出器/worker 清理 **UNKNOWN** |
| R-06 Desktop workflow 并发上限 | §5.3 `LocalRuntime.enqueue` 10 次 → 10 个并发活动 workflow（测试期伪造 `_run_job`） | 无全局上限 **VERIFIED（enqueue 语义）**；真实多项目资源耗尽压力 **UNKNOWN** |
| R-07 Review 恢复选旧轮 | 未复现 | **UNKNOWN** |
| R-08 崩溃/孤儿 job 恢复延迟 | 未运行（需 PG/Redis worker） | **UNKNOWN** |
| R-09 PG advisory lock 重入自阻塞 | 未运行 PG | **UNKNOWN** |
| R-10 Web 删除项目顺序 | 未运行 PG/文件系统注入 | **UNKNOWN** |
| R-11 File `state_lock` 无回滚差异 | 共享契约实测 File 持久化 vs SQLite 回滚；PG 未测 | File/SQLite **VERIFIED**；PG **UNKNOWN** |
| R-12 空白 target 导出回退 | 仅验证存储保留 `target=""`；未运行导出一致性 | **UNKNOWN** |
| R-13 Precision 恢复/发布边界 | 未复现 | **UNKNOWN** |
| R-14 Desktop 子进程取消监控 | 未运行 | **UNKNOWN** |
| R-15 探活不记账 | 未运行真实探活；无计费数据 | **UNKNOWN** |
| R-16 无 usage 不入账 | `record(None)` 跳过 calls/tokens 已实测；实际计费未知 | 运行时事实 **VERIFIED**；计费影响 **UNKNOWN** |
| R-17 rename 无目录 fsync | 未做掉电/文件系统注入 | **UNKNOWN** |
| R-18 错误文本事件泄漏 | 未注入真实 provider 原始错误文本；Fake 仅含安全分类字段 | **UNKNOWN** |
| R-19 前端失效映射/轮询 | 未运行前端/E2E | **UNKNOWN** |
| R-20 可观测性不足 | 未运行指标/健康端点 | **UNKNOWN** |

## 7. 结论与使用注意

1. **已确认并固化的基线缺陷**：R-01（7 种失败场景静默为空 + 检查点推进）、R-02（File/SQLite 共享 tracker 重复计费）、R-16（缺失 usage 不计 calls）。这些测试按“基线特征化 / 修复后翻转断言”标注，不应在未修复产品代码时放宽或删除断言。
2. **已确认的契约差异**：R-11（File `state_lock` 无回滚）与正式产物写入/事件行形状差异，详见 [STORAGE_CONTRACT_TEST_REPORT.md](../database/STORAGE_CONTRACT_TEST_REPORT.md)。
3. **未复现项不作为运行时结论**：R-03～R-10、R-12～R-15、R-17～R-20 的多数结论仍来自 Stage 4 静态审计或未执行；需在具备隔离 PG/Redis、Desktop 运行时与真实导出环境后再补实测。
4. 故障注入框架默认关闭且仅限 pytest 进程，详见 [FAULT_INJECTION_FRAMEWORK.md](../../knowledge/testing/FAULT_INJECTION_FRAMEWORK.md)。

## 8. 相关文档

- [TEST_INFRASTRUCTURE_DESIGN.md](../../knowledge/testing/TEST_INFRASTRUCTURE_DESIGN.md)
- [FAULT_INJECTION_FRAMEWORK.md](../../knowledge/testing/FAULT_INJECTION_FRAMEWORK.md)
- [STORAGE_CONTRACT_TEST_REPORT.md](../database/STORAGE_CONTRACT_TEST_REPORT.md)
- [DATA_INTEGRITY_AUDIT.md](DATA_INTEGRITY_AUDIT.md)
