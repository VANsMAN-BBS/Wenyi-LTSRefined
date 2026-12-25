# R-02 用量账本幂等与 R-16 未知 usage 语义（R02_USAGE_LEDGER_IDEMPOTENCY）

> 状态：Stage 6 已实施并验证（R-02 FIXED；R-16 运行时语义 FIXED，实际计费影响 `UNKNOWN`）
> 基线：`main` @ `f85d2229`（2026-12-25）
> 证据标记：`VERIFIED`（实测/源码） / `INFERRED` / `UNKNOWN` / `CONFLICTING`

---

## 1. 根因（`VERIFIED`）

- 旧 `UsageCoordinator` 每个实例在 `__init__` 保存一份私有 `_checkpoint = source.usage_summary()`；`flush` 用 `usage_delta(current, self._checkpoint)` 计算增量并累加进持久账本，再把 `_checkpoint=current`。
- 两个 `UsageCoordinator` 共享同一 `UsageTracker`（共享 client）时，各自持有旧 checkpoint；后 flush 者会把前一个已发布的调用再次作为增量累加（Stage 5：真实 2 次调用 → calls=3、tokens=30；再次 flush → calls=4、tokens=40）。
- 旧 `UsageTracker.record(tier, None, ...)` 直接 `return`，没有记录真实调用次数，也没有表达“usage 未知”；旧 `make_usage_sample` 对存在但缺失/非法字段的 usage 对象会产出 0 值样本（伪零）而不是 `None`/部分样本。

## 2. 设计（`VERIFIED` 实现）

### 2.1 调用身份、累计水位线与幂等

- **一次 Provider 调用身份** = `(source identity, 该 source 的累计调用位置)`。每个 `UsageTracker` 实例有唯一 `identity`（UUID，`UsageTracker.identity`）；`LLMClient.usage_snapshot()` 返回 `(identity, summary)`；`UsageCoordinator` 也能从测试包装器的 `.tracker`/`.usage` 解析同一 tracker 身份，所以两个 coordinator 拿到不同 wrapper 但共享同一 tracker 时仍共享水位线。
- **持久化水位线**：账本新增可选顶层字段 `source_snapshots: {source_id: 该 source 的累计 usage 快照}`。`flush` 在状态锁内：
  1. `store.recover_usage()`（先发布任何 pending journal）；
  2. 读取 `current` 快照和累计账本 `accumulated`；
  3. `baseline = accumulated["source_snapshots"].get(source_id) or self._checkpoint`（账本已有该 source 水位线时以**账本**为准，否则以本 coordinator 初始化时的 source 快照为基线，保留“初始化前旧调用不计入”的兼容语义）；
  4. `increment = usage_delta(current, baseline)`；`increment.totals.calls == 0` 时直接返回（幂等）；
  5. 把当前 source 快照附加到增量副本（仅用于更新账本水位线；`increment` 事件载荷不含快照），合并累计账本与可选 review 账本，`prepare_usage_commit(ledgers)` 写 `usage-pending.json`；
  6. 退出状态事务后更新 `_checkpoint=current`，再开状态事务 `recover_usage()` 发布账本并记 `usage_summary`。
- **为什么能防重复**：`source_snapshots` 随累计账本一起被 journal/发布；任何重复 flush、共享 tracker 的第二 coordinator、崩溃后重放或“提交成功但确认丢失”的重试都会读到已发布的 source 快照，算出的增量 calls=0。不同 tracker 身份不同，各自增量相加，不会互相吞并。
- **账本结构兼容**：`schema_version` 保持 `3`；`source_snapshots` 为可选顶层字段（仅非空时写出），旧 v3 账本无该字段按 `{}` 读取；`validate_usage` 校验快照并拒绝嵌套快照；旧 v2 账本仍按既有逻辑升级。无 SQLite schema 变更/迁移。

### 2.2 崩溃窗口与恢复策略（`VERIFIED` 测试覆盖）

| 窗口 | 处理 |
| --- | --- |
| Provider 调用完成但尚未 flush | 调用仍在内存 tracker 中；flush 失败不会清空 tracker；后续 flush 基于已持久水位线（或初始基线）把未持久调用计入。硬进程崩溃且从未 flush 的调用仍会丢失（未引入逐调用磁盘日志，`UNKNOWN`/残余风险）。 |
| `prepare_usage_commit` 写 journal 成功，但发布/确认前崩溃 | 下次 flush 或 `recover_usage()` 发布 pending 的绝对值与 source 快照；增量基于已发布快照，不重复。 |
| 账本已发布但 coordinator 未更新内存 `_checkpoint`（或同进程异常） | 下次 flush 使用账本中的 `source_snapshots` 作为基线，不依赖旧内存 checkpoint，不重复。 |
| 发布请求成功但调用方未收到确认（模拟 `recover_usage` 发布后抛错） | 发布的事务/重试幂等；`recover_usage` 可重复调用；再次 flush 增量为 0，不重复。 |
| 多个 coordinator 同时提交（共享或独立 tracker） | `store.state_lock()` 串行化“recover→读账本→prepare”；共享 tracker 后到者 recover 前者的 pending 后看到快照，增量 0；独立 tracker 各自增量相加。 |
| 同一 coordinator 重复 flush | 水位线覆盖当前累计，增量 0，不写新 journal/事件。 |
| flush 中途 `prepare` 失败 | journal 未写入、账本未变；tracker 保留调用，重试时重新计入。 |

### 2.3 R-16：缺失/部分/异常 usage

- `UsageSample` 末尾新增 `partial: bool = False`（默认值兼容旧构造与事件读取；`asdict` 事件会多出 `partial` 字段）。
- `make_usage_sample(usage)`：
  - `usage is None` → `None`；
  - 核心字段（`prompt_tokens`/`completion_tokens`/`total_tokens`）均缺失或非“非负整数” → `None`（视为无法解析的 usage）；
  - 只有部分核心字段有效 → 累计已知字段，缺失项不虚构（`total` 缺失时仍按旧规则用 `prompt+completion` 回退），`partial=True`。
- `UsageTracker.record(tier, None, stage, provider=..., model=..., labels=...)`：计入 `calls += 1`、`usage_unknown_calls += 1`，token 字段保持 0，写入相同分组槽位（by_tier/by_stage/by_provider/by_model），不丢弃该调用。
- `UsageTracker.record(..., sample)`：正常累计 token/缓存字段；`partial=True` 时计入 `usage_partial_calls += 1`。
- 账本 `totals` 与各分组新增 `usage_unknown_calls`、`usage_partial_calls`（`_USAGE_FIELDS` 扩展）。旧 v3/v2 账本缺字段按 0 处理。
- **边界**：`calls` 为已记录的 Provider 调用次数（含未知 usage）；`prompt_tokens`/`completion_tokens`/`total_tokens` 只包含已知计数；没有成本估算模块/字段，不凭空估算 token/费用。Provider 在返回响应前抛错的传输失败仍不会调用 `record`（`UNKNOWN`/未覆盖，属于 Provider 适配器调用时机问题）。

## 3. 修复前后对比（`VERIFIED`）

| 场景 | 修复前 | 修复后（测试断言） |
| --- | --- | --- |
| 两个 coordinator 共享 tracker，2 次真实调用 | calls=3、tokens=30；再次 flush calls=4、tokens=40 | 第一次 1/10，第二次 2/20，重复 flush 仍 2/20；账本 calls=2、tokens=20 |
| 两 coordinator 并发 flush（共享 tracker，2 次调用） | 可能重复/丢失 | 两线程均返回 calls=2，账本 calls=2、tokens=20；重复恢复仍 2 |
| `record(tier, None)` | calls=0、totals 0、by_tier/by_stage 空 | calls=1、`usage_unknown_calls=1`、total_tokens=0、分组槽位存在 |
| 缺失 usage 的 `complete()` | 不计入 calls | 计入 calls=1、`usage_unknown_calls=1`、tokens=0（更新了既有 `TestMissingUsage` 断言） |
| 部分核心字段 usage | 可能被当作全 0 完整样本 | 只累计已知 token，`partial=True`，`usage_partial_calls=1` |
| 全非法/缺失核心字段 usage | 0 值样本 | `make_usage_sample` 返回 `None` → unknown call |

## 4. 测试（`VERIFIED`）

`packages/core/tests/stage6/test_r02_r16_usage_ledger.py`（20 个用例，File/SQLite 参数化）覆盖：

- 单 coordinator 正常 flush 与重复 flush；
- 两个 coordinator 共享 tracker 顺序 flush / 并发 flush；
- `prepare` 失败保留未持久调用并重试；
- 发布成功但确认丢失（`recover_usage` 抛错）后幂等恢复；
- 模拟进程重启（pending journal + 新 tracker/coordinator）；
- 新 coordinator 不重复计入其初始化前的旧调用；
- 旧 v3 账本缺新字段兼容；
- File 与 SQLite 结果一致；
- R-16：None usage、部分 usage、异常/缺失 Provider usage（OpenAI/DeepSeek/Gemini normalizer 返回 None 或 partial）、不虚构 token。

相关既有测试：`test_runtime_usage.py`、`test_usage.py`、`test_cache_accounting.py`、`test_routing_resume.py`、`test_ledger_durability.py` 全部通过（见 `TEST_RESULTS.md`）；Stage 5 基线测试 `test_r02_*` / `test_r16_*` 已翻转断言。

## 5. 兼容性与剩余风险

- **持久化格式**：`usage.json`/`reviews/*/usage.json`/`usage-pending.json` 仍是 `schema_version=3`；新增可选 `source_snapshots` 与计数槽字段。旧版本读取新账本会忽略未知字段（并在再次写入时可能丢弃它们——回滚到旧版本会失去水位线/未知计数，但既有 calls/tokens 仍可用；这是前向附加字段的预期兼容边界）。新版本读取旧账本正常，新字段按 0/空处理。
- **事件载荷**：`usage_summary` 事件的 `cumulative` 会包含 `source_snapshots`（每个 source 一份累计快照）；长书/多进程恢复后账本与事件会增长（每个曾使用的 tracker 一份快照）。这是为跨 coordinator/崩溃幂等付出的体积代价；若需要控制体积，后续可改为按 source 的紧凑摘要/可裁剪水位线（`PROPOSED`，本阶段未做）。
- **测试环境注意**：本机默认 `TEMP` 目录不可写，SQLite 在大事务 spill 临时文件时出现 `SQLITE_CANTOPEN`；测试命令将 `TEMP/TMP` 指向可写实验临时目录后全部通过。这是本机环境问题，不是产品逻辑变更（正常可写 TEMP 环境不应出现）。
- **未验证**：真实 Provider 的 usage 缺失/异常/部分返回频率、真实计费是否在失败请求上发生、长稳账本体积上限，仍为 `UNKNOWN`；没有真实 Provider 调用。
