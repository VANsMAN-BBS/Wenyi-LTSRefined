# Stage 5 故障注入框架（FAULT_INJECTION_FRAMEWORK）

> 状态：Stage 5 测试-only 故障注入与基线复现（实测/隔离测试；未修改正式业务行为；默认关闭）
> 基线：main @ f85d2229（2026-12-25）
> 证据标记：VERIFIED / INFERRED / UNKNOWN / CONFLICTING（依次表示实测、静态推断、未验证、冲突证据）

## 1. 设计目标与安全边界

实现位置：[`packages/core/tests/stage5/faults.py`](../../../packages/core/tests/stage5/faults.py)。它是**测试目录内的独立模块**，产品代码不导入它，也不读取其状态。

- **默认关闭**：`FaultInjector(enabled=False)`；模块级 `DEFAULT` 同样关闭。`trigger` 在关闭时不计数、不记录、不抛错。
- **只在 pytest 进程内启用**：`FaultInjector(enabled=True)`、`enable()`、`with FaultInjector() as fx` 都会检查环境变量 `PYTEST_CURRENT_TEST`；缺失时抛 `RuntimeError("Stage 5 fault injection is only available inside pytest tests")`。
- **不产生真实外部调用**：故障只改变测试进程内的控制流/回调；provider 场景由 `fake_provider.py` 的离线脚本产生，不联网、不用密钥。
- **不写真实样例/生产数据**：所有示例只在 pytest 临时目录（`--basetemp` 指向 lab 临时目录）或合成数据上运行。

## 2. 生命周期点（`LIFECYCLE_POINTS`）

| 常量 | 点名称 | 语义 |
| --- | --- | --- |
| `PROVIDER_BEFORE` | `provider.before` | provider/LLM 调用发出前 |
| `PROVIDER_AFTER` | `provider.after` | provider 已返回结果、结果尚未被解析或保存（可模拟“确认丢失”） |
| `RESULT_PARSE` | `result.parse` | 解析/规范化模型结果期间 |
| `SAVE_BEFORE` | `save.before` | 写章节、manifest、用量或产物之前 |
| `SAVE_AFTER` | `save.after` | 状态已写入但调用方尚未看到成功 |
| `COMMIT_BEFORE` | `commit.before` | 日志/提交边界准备或发布账本之前 |
| `COMMIT_AFTER` | `commit.after` | 提交已发布后；抛出故障模拟“丢失确认” |
| `EXPORT_RENDER` | `export.render` | 导出渲染/格式生成期间 |
| `EXPORT_PUBLISH` | `export.publish` | 发布导出文件到最终目标前后 |
| `LOCK_ENTER` | `lock.enter` | 进入 run/state/assemble 锁上下文之前 |
| `LOCK_EXIT` | `lock.exit` | 离开锁上下文之后 |

## 3. API 与行为（`FaultInjector`、`FaultRule`、`intercept`、`guard`）

### 3.1 规则

- `fx.add(point, action="raise", exception=OSError, at_call=1, times=1, label="")`
  - `at_call` 为该点第几次触发（1 起）；`times` 为该规则最多生效次数；`exception` 可为异常实例、异常类或无参工厂函数。
  - `action="callback"`：调用 `exception(payload)`（或返回固定值）并作为 `trigger()` 返回值，不抛错。
- `fx.trigger(point, **payload)`：关闭时无操作；启用时记录 `{seq, point, call, payload, fired, label?, action?}` 到 `fx.events`；命中规则时抛错/回调。
- `fx.fired(point=None)`：返回已触发规则的事件列表；`fx.points()`、`fx.events`、`fx.counts` 供断言。
- `fx.reset()` 清空规则、计数和事件；`fx.disable()` 关闭。

### 3.2 两种挂接方式

```python
from tests.stage5 import faults
from tests.stage5.faults import FaultInjector, intercept

with FaultInjector() as fx:                       # 仅 pytest 进程内可启用
    intercept(monkeypatch, fx, store, "write_artifact",
              before=faults.SAVE_BEFORE, after=faults.SAVE_AFTER,
              payload_factory=lambda key, value: {"key": key})
    fx.add(faults.SAVE_BEFORE, exception=OSError("save-before"), at_call=1)
    # 调用 store.write_artifact(...) 时在写入前抛出，状态不落盘

    fx.add(faults.EXPORT_PUBLISH, exception=OSError("publish-ack-lost"), at_call=1)
    with fx.guard(faults.EXPORT_RENDER, faults.EXPORT_PUBLISH, export_id=1):
        publish_export_file()                      # 文件已发布后抛错，模拟确认丢失
```

- `intercept(monkeypatch, fx, target, name, before=..., after=..., payload_factory=...)` 用 `monkeypatch.setattr` 包装目标方法；`after` 抛错发生在原方法完成后，因此**原方法的副作用已生效**。
- `fx.guard(enter, exit=None, **payload)` 是上下文管理器：进入时触发 `enter`，正常退出前触发 `exit`；若 `enter` 抛错则主体不执行；若 `exit` 抛错则主体已完成。
- 没有测试显式安装包装器时，业务代码完全不知道这些点存在；框架不会自动挂钩所有真实生命周期函数（见 §5）。

## 4. 与 Stage 4 风险 R-01…R-20 的映射

风险定义来自 [`TRANSLATION_CORE_RELIABILITY_AUDIT.md`](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md) §5。`STAGE4_RISK_POINTS` 仅列出可映射的生命周期点；“Stage 5 实际状态”只陈述本次实际执行的内容，未执行项不当作已确认运行时事实。

| 风险 | 可注入/观察点 | Stage 5 实际状态（2026-12-25） |
| --- | --- | --- |
| R-01 术语抽取失败静默为空仍记检查点 | `provider.before`、`provider.after`、`result.parse` | **已复现（基线特征化）**：`ScriptedFakeClient` 驱动真实 `GlossaryExtractor`/`TranslationService.extract_batch_glossary`，7 种失败场景返回 `[]` 并记录 `batch_glossary_extracted`；见 `test_r01_*` |
| R-02 共享 tracker 重复计费 / 崩溃窗口丢增量 | `commit.before`、`commit.after`、`provider.after` | **已复现（基线特征化）**：共享 `UsageTracker` 的两个 `UsageCoordinator` 在 File/SQLite 上 calls 1→3→4；`commit.after` 丢失确认的章节保存重试幂等已用 `intercept` 验证（见 R-03 行） |
| R-03 `run_steps` 锁间隙 / 整章回写覆盖并发编辑 | `save.before`、`save.after`、`lock.enter`、`lock.exit` | **部分验证**：`save.before` 阻止写入、`save.after` 已写但调用方见错、`commit.after` 章节+manifest 已提交；**未**构造真实并发双写者复现锁间隙（UNKNOWN） |
| R-04 取消/暂停不能中断在途 HTTP | `provider.before`、`provider.after`、`lock.exit` | 未复现；FakeProvider 仅有 `delay` 场景（0.03–0.05s）验证延迟路径，不含取消/暂停执行器（UNKNOWN） |
| R-05 导出取消非抢占 + 私有目录不清理 | `export.render`、`export.publish` | **仅框架语义**：用临时导出目标文件验证 `export.render` 前抛错不产生文件、`export.publish` 后抛错文件已存在；未接入真实导出渲染/Desktop worker（真实清理行为 UNKNOWN） |
| R-06 Desktop workflow 无全局并发上限 | `lock.enter`、`lock.exit`、`provider.before` | 未复现；无多项目/资源峰值压测（UNKNOWN） |
| R-07 Review 恢复选择旧的不匹配失败轮 | `result.parse`、`save.before` | 未复现；需构造多 Review 目录组合（UNKNOWN） |
| R-08 恢复把崩溃/孤儿 job 标为 interrupted 的延迟/误判 | 无直接点 | 未执行，需 PG/Redis worker 隔离环境（UNKNOWN） |
| R-09 PG session advisory lock 跨实例同线程重入自阻塞 | 无直接点 | 未执行；无 PostgreSQL 服务（UNKNOWN） |
| R-10 Web 项目删除先删文件后删行 | 无直接点 | 未执行；需要隔离 PG 与文件系统注入（UNKNOWN） |
| R-11 File `state_lock` 嵌套无回滚，与 SQLite/PG 语义不同 | `lock.enter`、`lock.exit`、`commit.before` | **已复现 File/SQLite 差异**：共享契约 `state_lock_nested_rollback` 显示 SQLite 内层失败回滚、外层失败全回滚；File 内层/外层写入均持久化；PG 未测 |
| R-12 空/空白 target 导出侧回退源文不一致 | `result.parse`、`export.render` | 未复现真实导出；仅存储契约验证空串 `target=""` 在章节存取中保留（UNKNOWN 导出行为） |
| R-13 Precision 多调用恢复/发布边界 | `commit.before`、`commit.after`、`save.after` | 未复现 Precision 管线；无阶段故障矩阵（UNKNOWN） |
| R-14 Desktop 子进程共享客户端/取消监控边界 | `provider.before`、`provider.after`、`lock.exit` | 未复现；无 Desktop 子进程/暂停注入（UNKNOWN） |
| R-15 连通性探活不记账 | 无直接点 | 未测试；FakeProvider 不模拟探活计费（UNKNOWN） |
| R-16 失败/无 usage 响应不入账导致低估 | `provider.before`、`provider.after` | **已复现运行时事实**：`UsageTracker.record("cheap", None, ...)` 不增加 calls/tokens、不建立 `by_stage` 槽（`test_r16_missing_usage_sample_is_not_counted`）；provider 是否实际计费仍 UNKNOWN |
| R-17 File 普通 JSON 写入依赖 rename 持久性（无目录 fsync） | `save.before`、`save.after`、`commit.before` | 未复现掉电/断电；未做文件系统 fsync 注入（UNKNOWN，仅静态审阅） |
| R-18 失败/异常文本可能经事件落盘（脱敏不一致） | `provider.after`、`result.parse` | 未复现真实 provider 错误文本泄漏；Fake 场景只携带安全分类字段（UNKNOWN） |
| R-19 前端 `chapterIssues` 失效映射/轮询 | 无直接点 | 未覆盖前端/E2E（UNKNOWN） |
| R-20 长任务可观测性不足 | 无直接点 | 未覆盖指标/健康端点（UNKNOWN） |

## 5. 实际注入使用示例（来自通过的测试）

1. **写入前失败**（`test_fault_intercept_save_commit_and_provider_lifecycle`，File/SQLite 参数化）：在 `store.write_artifact` 的 `save.before` 抛 `OSError("save-before")`，断言 `read_artifact("custom/fault.json") is None`，说明测试可在真实存储边界上验证“失败不落盘”。
2. **写入后确认丢失**：同一测试在 `save.after` 抛 `OSError("save-after")`，断言 `read_artifact` 返回已写入的 `{"v": 2}`；说明调用方收到异常时数据可能已存在（重试需幂等）。
3. **提交后确认丢失**：拦截 `save_chapter_with_status` 的 `commit.before`/`commit.after`，在 `commit.after` 抛错；断言章节 target 与 manifest `done` 均已提交，随后重试同一调用成功且状态不变。
4. **Provider 响应后确认丢失**：拦截 `ScriptedFakeClient.complete` 的 `provider.before`/`provider.after`；`provider.after` 抛错时 `client.calls == 1`、`received_responses == 1`，即请求已发出并收到响应，随后下一次调用正常。
5. **导出守卫语义**（模拟目标文件，不是真实导出器）：`export.render` 抛错时目标文件不存在；`export.publish` 抛错时目标文件内容已是 `"complete"`。

上述结果均来自 `pytest` 实际运行（69 passed，日志 `_wenyi_stage5_lab/logs/stage5_infra_pytest.txt`）；它们证明框架与对应存储/客户端边界的行为，**不等于**已经复现或排除表中标为 UNKNOWN 的 Stage 4 风险。

## 6. 限制

- 未实现对任意产品函数的自动探针；每个注入点由测试用 `intercept`/`guard` 显式包裹，导出、解析、Review、Precision、Desktop 执行器等真实调用点尚未全面接入。
- 不支持跨进程/子进程故障注入、磁盘满、掉电、文件系统错误等系统级故障（`UNKNOWN`）。
- 规则按调用次数精确匹配（`at_call`），测试之间需使用新 injector 或 `reset()`，避免计数串扰。

## 7. 相关文档

- [TEST_INFRASTRUCTURE_DESIGN.md](TEST_INFRASTRUCTURE_DESIGN.md)
- [FAILURE_INJECTION_REPORT.md](../../audit/reliability/FAILURE_INJECTION_REPORT.md)
- [DATA_INTEGRITY_AUDIT.md](../../audit/reliability/DATA_INTEGRITY_AUDIT.md)
- [`faults.py`](../../../packages/core/tests/stage5/faults.py)
