# LLM 请求/响应生命周期审计（Request/Response Lifecycle Audit）

> 状态：Stage 4 生命周期审计（静态源码调查；本阶段未修改业务代码/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有重构/架构选项均为 `PROPOSED`（未获批准）

## 1. 范围与边界

- 审计对象：`packages/core/wenyi_core/llm/` 全部通用层（`base.py`、`transport.py`、`router.py`、`routing.py`、`limits.py`、`retrying.py`、`usage.py`、`thinking.py`、`errors.py`、`json_parser.py`、`configuration.py`、`registry.py`、`operations.py`、`connection.py`、`connectivity.py`、`providers/*`），以及调用方 `steps/agents/base.py`、`steps/agents/translator.py`、`pipeline/run/runtime_usage.py` 与执行外壳 `packages/backend/wenyi_backend/execution/runner.py`。
- 不在范围：真实供应商运行时行为（本阶段禁止网络与真实调用，全部 `UNKNOWN`）；提示词语义质量；MinerU/BabelDOC 生命周期。
- 背景：[PROVIDER_LAYER](../../knowledge/providers/PROVIDER_LAYER.md)、[TRANSLATION_PIPELINE](../../knowledge/translation/TRANSLATION_PIPELINE.md) §A5；重构方案见 [PROVIDER_LAYER_REDESIGN](../../planning/refactoring/PROVIDER_LAYER_REDESIGN.md)，测试策略见 [TESTING_AND_BENCHMARK_STRATEGY](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)。

## 2. 当前生命周期（逐步，VERIFIED）

### 2.1 入口与路由冻结

1. 调用方：`Agent._complete_json_turn` 统一调用 `client.complete(messages, operation=..., json_mode=True, max_tokens=...)`，再用 `parse_json_loose` 解析（`steps/agents/base.py:104-118`）；`LLMClient.complete_json` 同样 `complete(json_mode=True)` + `parse_json_loose`（`llm/base.py:151-160`）。翻译/精度/术语等经 `RoutedLLMClient.complete`（`llm/router.py:142-161`）；自定义步骤在 `custom_steps_like` 下可借用 `translation.body` 路由（150-158）。
2. `RoutedLLMClient.__init__` 拷贝 `LLMConfig`、固定 `resolve_routes(self.config)`、构造 `RequestLimits(config)`、建 `CredentialRedactor`（`llm/router.py:30-54`）。路由解析在 `llm/routing.py:resolve_model`（79-135）把 `kind/endpoint/model/options/connection_options/max_output_tokens` 编成 `fingerprint` 与 `model_identity`（身份包含输出上限与 thinking 覆盖）；`resolve_routes` 禁止 `resumable_conversation` 操作配 fallback（153-171）。
3. `_complete`（`llm/router.py:163-292`）为每次逻辑调用生成 `call_id=uuid4().hex`，按 `primary` + `primary.fallbacks` 构建本轮 `routes`；每次进入路由先 `self.limits.check()`（取消/截止时间），再发出 `llm_request_scheduled`，元数据含 `call_id/operation/stage/profile/connection/provider/model/inference_fingerprint/max_output_tokens/adapter_protocol`（187-215）。

### 2.2 预算预留（attempt）

4. `attempt_scope()`（`llm/router.py:235-249`）先 `_validate_token_reservation(route)`（配置 `budget.max_tokens` 或 `tokens_per_minute` 时要求 `max_output_tokens` 非空，294-302），再用 `len(json.dumps(messages, ensure_ascii=False).encode("utf-8")) / token_estimate_divisor + 256 + max_output_tokens` 估算（默认 divisor=2.0，约 239-241），进入 `self.limits.attempt(route.provider, estimate, emit)`。
5. `RequestLimits.attempt`（`llm/limits.py:69-172`）在 `Condition` 下依次检查：估算超过 TPM 直接 `RequestStopped`；`budget.max_requests` 上限；`budget.max_tokens` 预留上限（有活跃请求时等待，否则 `token_budget` 停止）；连接 `max_concurrency`；`quota_group` 的 60s 滑动窗口 RPM/TPM。通过后 `requests += 1`、`reserved_tokens += estimate`、`_active[connection] += 1`、入窗口；等待只在原因变化时发 `llm_request_waiting`，事件在锁外发。
6. **重要细节（本次复核）**：`attempt_scope` 在每个重试 attempt 中都会再次进入 `limits.attempt`，因此 `budget.max_requests` 统计的是**传输尝试次数**（含重试/格式切换），不只是逻辑调用数；`requests` 从不递减。`VERIFIED`（`llm/router.py:235-249`、`llm/transport.py:100-125`、`llm/limits.py:124-131,162-172`）。失败的 attempt 若未拿到 usage，`finally` 释放预留 token；正常结束时 `reservation.actual_tokens` 把预留调成实际 `total_tokens`（`llm/router.py:218-220`、`llm/limits.py:163-171`）。

### 2.3 传输、重试与适配器

7. `ProviderAdapter.generate`（`llm/transport.py:100-125`）：`request()` 在自身内部 `with context.attempt_scope(): return self._request(...)`；`_generate_with_retry` 构造 `RetryReporter(provider, profile, stage, max_attempts=max_retries+1, emit, redact)` 并调用 `provider_retry(max_retries, reporter, sleep=context.sleep, should_cancel=context.should_cancel)`。默认 `ProviderConfig.max_retries=4`（`llm/configuration.py:69` 附近）→ 单连接最多 5 次尝试。`VERIFIED`。
8. `provider_retry`（`llm/retrying.py:408-468`）：tenacity `stop_after_attempt(max(1,max_retries+1))`；`retry` 谓词为 `is_retryable_provider_error(error, operation=reporter.stage)`；`before_sleep=reporter.before_sleep` 发 `llm_retry_wait` 并写 warning 日志；`retry_error_callback=exhausted` 在非 `RequestStopped` 时发 `llm_retry_exhausted` 并按原异常重抛（保留异常链供上层判断）；`wrapped` 在每次尝试入口检查 `should_cancel()`，取消抛 `RequestCancelled`；自定义 `sleep` 为 `cancellable_sleep`（按 ≤0.1s 切片、每片检查取消，`llm/retrying.py:427-438`）。等待时长优先 `retry-after-ms`/`retry-after`（HTTP date 也支持）并封顶 30s，否则 `wait_random_exponential(multiplier=1,max=30)`（278-309）。`VERIFIED`。
9. **重试分类**（`retry_reason`，`llm/retrying.py:213-251`）：`ProviderRequestError` 直接用 `error.reason`（其中 `TruncatedResponseError` 只对 `synopsis.chapter`/`synopsis.book` 返回 `truncated_response`，其他操作不重试）；否则 `x-should-retry` 覆盖；有 HTTP 状态时 `{408,409,429}` 或 ≥500 可重试，其余不可重试；无状态时沿 `__cause__/__context__` 链：`TruncatedResponseError` 仅摘要操作重试、`EmptyResponseError` 可重试、永久传输错误（`InvalidURL`/`LocalProtocolError`/`UnsupportedProtocol`/`SSLCertVerificationError`，httpx 与 httpx2）不重试、超时（`TimeoutError`/httpx/httpx2 超时/SDK 类名 `APITimeoutError`）→ `timeout`、连接类（`ConnectionError`/httpx/httpx2/`APIConnectionError`）→ `connection`，其余不重试。`is_resumable_provider_interrupt`（259-275）另把 402/408/409/429/5xx 与消息中含 `insufficient balance`/`insufficient_quota` 视为可恢复中断（仅用于记录 interrupted 状态，不是重试条件）。`VERIFIED`。
10. **OpenAI 兼容适配器**（`llm/providers/_openai_compatible.py`）：
    - `_ensure_client` 懒建 `openai.OpenAI(api_key=..., base_url=..., timeout=cfg.timeout, max_retries=0)`（181-194），SDK 内置重试关闭。
    - `_request`（230-274）：`_build_request_kwargs` → 可选 `response_format` → 若 `cfg.stream` 覆盖 `stream=True, stream_options={"include_usage": True}` → `chat.completions.create` → 流式则 `assemble_stream` → **先 `context.record_usage(normalize_openai_usage(...))`（250-252）** → 读取 `choices[0].message.content` → `finish_reason=="length"` 抛 `TruncatedResponseError`（257-262）→ 内容为空时若 `json_mode` 且配置了 `json_response_fallback="reasoning_content"` 则校验其为合法 JSON 后作为文本（263-273），否则 `EmptyResponseError`。
    - `base_request_kwargs`（31-66）在 `json_mode=True` 时复制 messages，给首条 system（无则插入）追加 `"Output must be valid json."`，且最后一条 user 内容不含 `"json"`（大小写不敏感）时再追加同一句；默认 `response_format={"type":"json_object"}`。该文本变换发生在 provider 线协议层，不进入 `PolicyPlan` 指纹与模板字节。`VERIFIED`。
    - `OpenAICompatibleClient.generate`（`llm/providers/openai_compatible.py:115-179`，仅 generic `openai-compatible` 使用）：`json_mode=True` 时先试 `json_object`，捕获 400/422 且 body message 明确不支持 `response_format` 时**在本次调用内切换一次**到 `json_schema`（或反向），尝试入口自建 `attempt_scope`（不持缓存锁）；成功解析为 JSON 对象则把模式缓存在 `_json_modes[(model, options_json)]`（实例级，按连接/凭据快照隔离）；失败恢复 `json_response_fallback`（208-214）。`VERIFIED`。
11. **Gemini 适配器**（`llm/providers/gemini.py`）：`supports_streaming` 保持默认 `False`（`transport.py:55`，Gemini 类未覆写）；`_ensure_client` 用 `genai.Client(api_key=..., http_options={"timeout": ceil(cfg.timeout*1000), "retry_options": {"attempts": 1}, ["base_url": cfg.base_url]})`（183-215）；`_request`（233-317）把 system 合并为 `system_instruction`（`convert_messages_to_gemini` 69-102）、`json_mode` 设 `response_mime_type="application/json"`、`max_output_tokens=context.max_tokens`、按 options 设 `thinking_config`、调 `generate_content`，**先 `context.record_usage(extract_gemini_usage(...))`（287-291）** 再校验：无 candidates 抛 `RuntimeError`；`MAX_TOKENS` → `TruncatedResponseError`；`SAFETY`/`BLOCK` → `RuntimeError`；空文本 → `EmptyResponseError`（293-316）。`extract_gemini_usage`（105-136）把 `candidates_token_count + thoughts_token_count` 都计入 `completion_tokens`，`cache_hit=cached_content_token_count`，`cache_write=0`。`VERIFIED`。
12. **FunctionProvider**（`llm/providers/function.py`）：调用 `function(messages, model.model)`，返回 `str|Reply`，转 `Reply` 后以 `input+output` 调 `context.record_usage`，空文本抛 `EmptyResponseError`；异常类名属于连接/超时的转为 `ConnectionError` 以纳入重试（Stage 3 复核，57 行文件）。`VERIFIED`（结构）。

### 2.4 流式路径（仅 OpenAI 兼容）

- 开关只有 `ProviderConfig.stream`（默认 False）；`validate_connection` 对 `supports_streaming=False` 的 provider 拒绝 `stream=True`（`llm/transport.py:73-79`）。`VERIFIED`。
- `assemble_stream`（`_openai_compatible.py:130-173`）：若响应 `content-type` 为 JSON（网关忽略 stream）则一次性读取；否则迭代 chunks：保留最近非空 `usage`、记录 `finish_reason`、累加 `delta.content` 与 `delta.reasoning_content`。`APIConnectionError` 原样抛出；`APIError` 在已开始生成且无状态码时转 `InterruptedStreamError`；循环结束若 `finish_reason is None` 抛 `InterruptedStreamError`（可重试）；否则拼成 `SimpleNamespace` 形状交给 `_request` 后续的 usage 归一化/截断/空内容检查。`VERIFIED`。
- 关键结果：**流式失败（中断/无 finish_reason）时 `assemble_stream` 抛错在 `record_usage` 之前，已消耗 token 不会进入 usage tracker**；成功时 usage 取最后/累计的 chunk（149-150）。`VERIFIED` 代码；对账本影响 `INFERRED`。
- 不支持 streaming 的 provider（Gemini 等）没有 SSE 事件解析；前端/后端也没有向用户展示 token 流（进度只到批次/阶段级）。`VERIFIED`（代码无此路径）；是否存在第三方网关层面的流式能力 `UNKNOWN`。

### 2.5 记账与返回

13. `context.record_usage(sample)` → `RoutedLLMClient._complete` 内 `record(sample)`（`llm/router.py:218-233`）：若 `sample is not None` 则设 `active_reservation.actual_tokens = sample.total_tokens`；无论 sample 是否为 None 都调 `self.usage.record("direct", sample, operation, provider=provider_identity, model=model_identity, labels=...)`；`UsageTracker.record` 在 `sample is None` 时直接 return（不增 calls），有 sample 时累加四组 `by_tier/by_stage/by_provider/by_model`，并记录 `*_reported_calls` 存在性计数（`llm/usage.py:UsageTracker` 290-329，Stage 3 复核）。`llm_usage` 事件仅在 sample 非 None 时发（`router.py:232-233`）。`VERIFIED`。
14. 成功返回：`emit("llm_request_completed")` 后把 adapter 的文本返回给调用方（`router.py:286-288`）。此时 **usage 仍在内存 tracker**，尚未进入项目账本；账本由 `UsageCoordinator.flush` 在批次/章节/准备/审阅轮次等 checkpoint 显式提交（`pipeline/run/runtime_usage.py:46-81`，调用点如 `pipeline/translate/translation.py:147,153,314`）。`VERIFIED`。
15. 失败路径：`except Exception` 发 `llm_request_failed`（含 `error_type` 与 `describe_provider_failure(error).log_fields()`，即 `error_category/error_message/可选 status_code`，`llm/router.py:270-275`）；若已是最后路由或 `not is_retryable_provider_error(error, operation=operation)` → 有注入凭证时抛 `safe_provider_error`（只保留稳定分类/状态/可重试性，`retrying.py:114-129`），否则原样 raise；否则发 `llm_model_failover(next_profile=...)` 并切下一个 fallback（276-291）。`RequestStopped/RequestCancelled` 继承 `BaseException`，不进入该 `except Exception`，直接穿透到调用方/执行外壳。`VERIFIED`。
16. 结果解析层（调用方）：翻译 agent 在 `Translator._call_batch` 用 `_complete_json_turn` 后校验 `translations` 数组/长度/非空，把 `TruncatedResponseError`/`JsonParseError`/结构错误统一转 `AlignmentError`（`steps/agents/translator.py:169-188`）；`draft_batch` 对 `AlignmentError` 重试 `align_retry_limit+1` 次（默认 3 次批级尝试），仍失败则逐段 `_translate_one` 兜底（286-333）。`VERIFIED`。
17. JSON 严格度（本次复核）：`parse_json_result` 先严格 `json.loads`，失败再用 `json_repair.repair_json(skip_json_loads=True)`，并把修复分为 `boundary_only`（可证明未合成内容：补一个根闭合符、去多余尾随闭合符、Markdown json 代码围栏内为严格 JSON）与 `structural`（其它修复）；`safe_for_complete_payload` 仅在 `none/boundary_only` 为真（`llm/json_parser.py:23-34,59-115`）。**使用差异**：Review 的 `reviewer.py:146-161`、`review_fixer.py:295-308`、`review_actions.py:272-300` 与 `glossary_extractor.py:228-231`（历史对齐）、`glossary_note.py:44-49` 会拒绝 `structural` 修复；而 `parse_json_loose` 直接返回修复值，被 `Agent._complete_json_turn`（翻译/润色/精度等，`steps/agents/base.py:118`）、`LLMClient.complete_json`、`precision.py:113` 使用，因此同一模型输出在翻译/精度与 Review 的接受标准不同。`VERIFIED`（代码）；实际触发率 `UNKNOWN`（Q-16）。

### 2.6 当前生命周期时序图

```mermaid
sequenceDiagram
    autonumber
    participant Agent as Agent / 调用方
    participant Client as RoutedLLMClient
    participant Limits as RequestLimits
    participant Adapter as ProviderAdapter
    participant Retry as provider_retry / RetryReporter
    participant SDK as OpenAI/Gemini SDK
    participant Model as 外部模型服务(未实测)
    participant Tracker as UsageTracker(内存)
    participant Ledger as UsageCoordinator/Storage

    Agent->>Client: complete(messages, operation, json_mode, max_tokens)
    Client->>Client: routes = primary + fallbacks; call_id; emit scheduled
    loop for route in routes (fallback 顺序)
        Client->>Client: limits.check(); attempt_scope 定义
        Adapter->>Retry: _generate_with_retry(request)
        loop attempt = 1..max_retries+1
            Retry->>Retry: should_cancel()? -> RequestCancelled
            Retry->>Limits: attempt(connection, estimate)
            Limits-->>Retry: Reservation 或等待/RequestStopped
            Retry->>SDK: _request(...) (timeout=cfg.timeout, max_retries=0)
            SDK->>Model: HTTP/SDK 调用
            Model-->>SDK: 响应/流
            SDK-->>Retry: 文本 / 异常
            alt 成功得到 usage 的响应
                Retry->>Tracker: record_usage(sample) (可能先于截断/空内容判定)
                Tracker-->>Retry: llm_usage 事件
            end
            alt 可重试错误
                Retry->>Retry: before_sleep 事件 + 退避(<=30s, 取消感知)
            else 不可重试或耗尽
                Retry-->>Adapter: 抛出最后异常
            end
        end
        alt 成功
            Client->>Client: emit completed; 返回文本
        else 可重试且还有 fallback
            Client->>Client: emit failed + model_failover; 下一 route
        else 终止
            Client-->>Agent: 原异常或 safe_provider_error
        end
    end
    Agent->>Agent: parse_json_loose / 协议校验 / AlignmentError 重试
    Note over Agent,Ledger: usage 只在内存；到批次/章节/审阅校验点才显式 flush
    Agent->>Ledger: UsageCoordinator.flush -> pending -> recover/publish
    Ledger-->>Agent: cumulative ledger + usage_summary 事件
```

## 3. 契约缺口清单（C-01 … C-14）

| ID | 缺口 | 证据（路径·符号·约行） | 置信 | 影响/说明 |
| --- | --- | --- | --- | --- |
| C-01 | usage 记账与持久化分离，存在“provider 已成功但账本未落盘”窗口 | `llm/router.py:record` 218-233；`pipeline/run/runtime_usage.py:flush` 46-81；`pipeline/translate/translation.py:314` | VERIFIED 代码 / INFERRED 影响 | 进程在模型返回后、下一次 flush 前硬崩溃 → 已计费 token 漏记；flush 频率决定窗口大小 |
| C-02 | 重试/多 fallback/JSON 模式切换每次都可能产生新计费；无 provider 侧幂等键 | `retrying.py:provider_retry` 408-468；`router.py:270-291`；`openai_compatible.py:generate` 154-170 | VERIFIED 代码 | 至少靠协议拿到的 usage 记录每次 attempt；超时/中断但已生成的调用可能无 usage（C-04） |
| C-03 | 推理/思考 token 与可见输出预算未建模 | `_openai_compatible.py:output_limit` 200-209；`gemini.py:extract_gemini_usage` 105-136；`usage.py:UsageSample` 38-65（无 reasoning 字段） | UNKNOWN（供应商语义） | 仅 Gemini 把 thoughts 并入 completion_tokens；OpenAI 兼容不读 `completion_tokens_details`；`max_tokens` 是否包含 reasoning 因模型而异；thinking 时输出上限经验下限 4096 |
| C-04 | 流式中断/传输失败/无 usage 响应不计账 | `_openai_compatible.py:assemble_stream` 158-167（抛错早于 record_usage）；`gemini.py:281-291`（异常时未到记账）；`usage.py:UsageTracker.record`（None 直接 return） | VERIFIED 代码 / 频次 UNKNOWN | 账本低估；真实分布需日志/授权实验（Q-16） |
| C-05 | `safe_provider_error` 只在注入凭证时启用；非注入模式原异常继续传播 | `router.py:276-291`；`retrying.py:114-129` | VERIFIED 代码 | CLI 纯环境变量路径上层看到的是 SDK 异常对象，任务层事件/日志可能记录 `str(error)`（TD-28 关联） |
| C-06 | 重试分类有两套维护面（控制流 vs 安全文案） | `retrying.py:retry_reason` 213-251、`is_resumable_provider_interrupt` 259-275；`llm/errors.py:describe_provider_failure`（Stage 3 复核） | VERIFIED 代码 | 例如 409 可重试但安全类别表无专门项；余额不足靠英文字符串匹配，措辞变化会失效 |
| C-07 | JSON 严格度不统一（loose repair 在翻译/精度被接受，Review 拒绝 structural） | `llm/json_parser.py:91-120`；`steps/agents/base.py:118`；`steps/agents/reviewer.py:146-161`；`steps/agents/translator.py:178-188` | VERIFIED 代码 | 同一输出不同任务的接受标准不同；翻译接受 repair 后仍可能因数量/空串失败 |
| C-08 | Provider 层隐式修改 prompt（JSON 指令注入）不进入 `PolicyPlan` 指纹 | `_openai_compatible.py:base_request_kwargs` 31-66；`i18n/policy/models.py:task_fingerprint`（Stage 3） | VERIFIED 代码 / INFERRED 影响 | 实际模型可见字节随 provider 类型/ json_mode 改变，但本地缓存身份不变；Gemini 并入 system_instruction，文本也不同 |
| C-09 | 取消是协作式，不能中断在途 HTTP/流 | `transport.py:100-125`；`retrying.py:427-449`；`_openai_compatible.py:247` | VERIFIED 代码 | 用户暂停后需等 SDK 超时或响应返回；取消期间已发请求可能继续计费 |
| C-10 | `budget.max_requests` 按传输尝试计数而非逻辑调用 | `router.py:235-249`；`limits.py:attempt` 124-131；`transport.py:generate` 100-125 | VERIFIED 代码 | 与上层“请求预算”直觉可能不一致；需在文档/配置说明中明确或重构 |
| C-11 | Gemini 无流式；流式支持仅 OpenAI 兼容族 | `transport.py:55,73-79`；`_openai_compatible.py:179`；`gemini.py:160-170` | VERIFIED 代码 | 能力差异未在统一 `capabilities` 中声明，配置校验靠 `supports_streaming` |
| C-12 | 部分 provider 错误类型未归一到统一异常（如 Gemini SAFETY 为 `RuntimeError`） | `gemini.py:294-303` | VERIFIED 代码 / INFERRED 后果 | `Agent._is_fallbackable` 对非 `WenyiError/ValueError` 返回 True，带默认值的 agent 会把安全拦截当可回退（如术语抽取→空）；具体分支需逐任务确认 |
| C-13 | 探活会产生真实 provider 调用但不入账 | `llm/connectivity.py:_probe_all` 146-247；`router.py:probe_profiles` 100-111 | VERIFIED（Stage 3 复核） | 费用/配额与账本不一致；需产品确认是否接受 |
| C-14 | 无请求级持久事件/审计 id 串联 provider 调用与本地 checkpoint | `router.py:187`（`call_id` 仅内存/事件）；`precision_records.py` 单独一套 | VERIFIED 代码 | 跨日志关联依赖 `run_id`/时间戳/批次事件；排障成本高 |

## 4. 提议的加固生命周期（PROPOSED，未获批准）

### 4.1 契约对象

- **CallEnvelope**：`call_id`、`run_id`、`operation`、`route_fingerprint`、`idempotency_key`（由 `run_id + chapter + batch + stage + attempt_group` 派生，仅用于本地去重/对账，不假设 provider 支持幂等）、`json_policy`（`strict | repair_boundary | repair_structural` 显式选择）、`max_output_tokens`、`deadline`、`cancel_token`、`prompt_digest`（含 provider 层变换后的最终线上字节摘要）。
- **AttemptRecord**：`attempt_index`、`route`、`reservation_estimate`、`started_at`、`finished_at`、`finish_reason`、`completeness`（`complete | truncated | interrupted | empty | malformed`）、`usage`（含可选 `reasoning_tokens`/`reasoning_reported` 标志，保持 v3 兼容）、`error_category`、`provider_request_id`、`retryable`、`cancel_requested_at`。
- **Completion**：`text`、`attempts[]`、`winning_route`、`json_meta`（`repair_kind/value` 等）、`usage_committed` 标志；调用方不再直接拿到未分类异常作为唯一控制流。
- **错误分类**：单一定义表驱动 `ProviderError{category, retryable, resumable, status, safe_message, provider}`；安全投影与重试/可恢复判定均由同一 `category` 派生，取消/预算停止保持 `BaseException` 控制流。

### 4.2 状态机（PROPOSED）

```mermaid
stateDiagram-v2
    [*] --> VALIDATED: CallEnvelope 校验(配置/路由/json_policy)
    VALIDATED --> ROUTED: 选主路由 + fallback 列表
    ROUTED --> PERMIT_WAIT: limits.attempt(预留)
    PERMIT_WAIT --> CANCELLED: cancel_token / deadline
    PERMIT_WAIT --> BUDGET_STOPPED: request/token budget 耗尽
    PERMIT_WAIT --> IN_FLIGHT: 获得许可
    IN_FLIGHT --> RESPONSE: 收到完整响应/流 finish_reason
    IN_FLIGHT --> CANCELLED: 取消(在途不可抢占,等待 SDK timeout)
    IN_FLIGHT --> RETRY_WAIT: 可重试错误(超时/连接/429/5xx)
    IN_FLIGHT --> FAILED: 不可重试(400/401/截断等)
    IN_FLIGHT --> RECONCILE: 结果未知(中断/无 finish_reason)
    RESPONSE --> VALIDATED_OUTPUT: finish_reason 非 length 且内容非空
    RESPONSE --> TRUNCATED: finish_reason=length/MAX_TOKENS
    RESPONSE --> RECONCILE: 内容为空(usage 已到账)
    RECONCILE --> RETRY_WAIT: 中断/无 usage(策略允许)
    RECONCILE --> FAILED: 不可恢复或次数耗尽
    TRUNCATED --> RETRY_WAIT: 仅摘要类操作允许
    TRUNCATED --> FAILED: 其他操作(交调用方拆小)
    RETRY_WAIT --> PERMIT_WAIT: 退避结束且未取消
    RETRY_WAIT --> CANCELLED: cancel_token
    RETRY_WAIT --> FAILED: 尝试耗尽
    FAILED --> FALLBACK: 仍有 fallback 且错误可重试
    FALLBACK --> ROUTED
    VALIDATED_OUTPUT --> COMMITTED: 调用方协议校验通过并保存
    VALIDATED_OUTPUT --> FAILED: 调用方协议校验失败(AlignmentError)
    COMMITTED --> USAGE_COMMITTED: 账本提交(请求级 outbox/事务)
    USAGE_COMMITTED --> [*]
    CANCELLED --> [*]
    BUDGET_STOPPED --> [*]
    FAILED --> [*]
```

### 4.3 显式契约（建议草案）

1. **重试与预算**：保持 provider 内重试 + 路由 fallback 两层，但明确“每次尝试都消耗一次尝试预算/请求预算”；`budget.max_requests` 语义在配置文档与事件字段中写明（或新增 `max_attempts` 与 `max_logical_calls` 分离）。在 `RequestLimits` 中提供 `reservation.settled_by`（actual/usage_missing/failed）供对账。
2. **usage 提交顺序（关键）**：每次 attempt 结束（无论成功/失败）先把 `AttemptRecord` 写成本地持久 outbox（或至少在 checkpoint 前与译文同一事务/同一原子日志），再做路由/调用方决策；账本提交必须“先记录尝试、后发布累计”。`UsageCoordinator` 从“内存 tracker 增量 + 内存 checkpoint”改为“持久水位线（watermark）+ 幂等事件 id”模型：重复 flush 只合并未见过的 `call_id`（`PROPOSED`，见 ADR-S4-01/13）。
3. **幂等**：译文保存沿用现有内容身份（plan/binding/fingerprint）；计费对账以 `call_id` 唯一；恢复重放不重复累加同一 `call_id`。本地不使用 provider 幂等键，不假设外部支持。
4. **取消点**：在 `PERMIT_WAIT`、`RETRY_WAIT`（0.1s 切片）、`IN_FLIGHT` 入口、`VALIDATED_OUTPUT → COMMITTED` 之前检查 `cancel_token`；文档明确“在途 HTTP 不可抢占，最坏等 SDK timeout”；为 Desktop 子进程 supervisor 提供“先优雅取消等待 N 秒再 kill”的配置（当前直接 kill）。
5. **输出完整性**：`finish_reason` 统一映射为 `completeness`；截断永不当成完整答案（现状已做）；空内容与流中断都进入 `RECONCILE`，保留已到达的 usage；`json_policy` 由任务显式声明（翻译/Review 可分别选择），`repair_kind` 与 `safe_for_complete_payload` 写入结果元数据与事件。
6. **Provider 变换显式化**：把 `base_request_kwargs` 的 JSON 指令注入提升为 `WireTransform`（记录 `transform_id`/版本/最终 `prompt_digest`），默认行为与现状**逐字节一致**；缓存身份同时纳入 `transform_id` 与 `route_fingerprint`（需 ADR 与旧缓存兼容策略）。
7. **可观测字段**（每次调用/尝试事件至少包含）：`call_id`、`run_id`、`operation`、`attempt`、`route_profile`、`provider`、`model`、`inference_fingerprint`、`prompt_digest`、`json_policy`、`estimated_tokens`、`reserved_tokens`、`queue_wait_seconds`、`retry_wait_seconds`、`finish_reason`、`completeness`、`usage_reported`（布尔）、`prompt_tokens/completion_tokens/total_tokens/cache_*`、`reasoning_reported`（布尔；`UNKNOWN` 时显式标记）、`error_category`、`retryable`、`resumable`、`provider_request_id`、`cancel_requested`、`settlement`。
8. **错误契约**：`Gemini SAFETY/BLOCK`、`no candidates` 等归入 `content_blocked`/`empty_response` 等统一类别；agent 默认值只在明确策略允许的错误类别上生效（例如术语抽取不得吸收 `content_blocked`/`auth`/`quota`，只能吸收明确的空结果）。

## 5. 实验与验证清单（未执行；需授权后按隔离环境进行）

| ID | 假设 | 最小离线/fake 方法 | 需要的环境 | 关联 |
| --- | --- | --- | --- | --- |
| E-01 | 429/5xx 在 provider_retry 下按 `max_retries+1` 次尝试，fallback 只在耗尽后发生 | Fake adapter 抛可重试异常，记录 attempt 次数与事件顺序 | 纯离线 | Q-16、[TESTING_AND_BENCHMARK_STRATEGY](../../planning/implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md) |
| E-02 | 重试每次消耗 `budget.max_requests` | FakeClient/`RequestLimits` 单测 `requests` 计数 | 纯离线 | C-10 |
| E-03 | 流式中断时不记录 usage；成功流只在 `finish_reason` 到达后记账 | 构造 chunk 序列/截断流 fixture | 纯离线 | C-04、`test_llm_streaming.py` 扩展 |
| E-04 | Gemini thoughts 计入 completion；OpenAI 兼容不含独立 reasoning 字段 | 现有 `extract_gemini_usage`/`normalize_openai_usage` 单测输入 | 纯离线 | C-03 |
| E-05 | `repair_kind=structural` 在翻译被接受、在 Review 被拒绝 | `parse_json_result` + 各 agent 单测 | 纯离线 | C-07 |
| E-06 | 取消在途请求的最坏响应时间由 SDK timeout 决定 | 注入慢 adapter + cancel 事件，测从 cancel 到返回的时间 | 纯离线（fake 延迟） | C-09、R-04 |
| E-07 | 共享 tracker 两 coordinator 交错 flush 会重复 | 两个 `UsageCoordinator` 共享 fake `UsageSource` | 纯离线 | C-01、Q-01 |
| E-08 | 真实模型的截断/空/JSON 修复/usage 分布与 reasoning 预算 | 读取已有日志或经单独授权的受控调用；当前禁止 | 真实 provider（需单独授权与预算） | Q-15/Q-16 |
| E-09 | provider 层 JSON 指令导致实际 prompt 与本地指纹不一致 | 对比 `base_request_kwargs` 输出与 `PolicyPlan` 指纹；golden fixture | 纯离线 | C-08 |
| E-10 | 探活调用次数与计费影响 | 仅统计调用路径/配置；真实计费需授权 | 离线 + 授权 | C-13 |

## 6. 事实 / 推断 / 未知

- **事实（VERIFIED）**：§2 全部步骤的路径/符号/行为来自基线源码复核，尤其：`attempt_scope` 位于每次尝试内；`requests` 每次 attempt 递增；`record_usage` 在 finish_reason/空检查之前调用（OpenAI 兼容与 Gemini 都是）；流式中断在 usage 归一化前抛出；`parse_json_loose` 与 `safe_for_complete_payload` 的使用面差异；`base_request_kwargs` 对消息的注入；`provider_retry` 的计数、取消与退避；`RequestLimits` 的预留/结算规则；`RoutedLLMClient` 的 fallback 条件与安全错误投影。
- **推断（INFERRED）**：上述缺口对真实计费、延迟、失败率与用户体验的影响；共享 tracker 重复计费可达性；Gemini `RuntimeError` 在带默认值 agent 中的静默回退路径；provider 层 prompt 变换对 prefix cache 的影响方向。
- **未知（UNKNOWN）**：各供应商真实异常类型/消息、usage 字段完整性与 reasoning token 语义、`max_tokens` 是否含推理、流式 chunk 的 usage 行为、真实 JSON 修复分布、探活真实计费（全部未调用真实服务）。

## 7. 关联文档

- [TRANSLATION_CORE_RELIABILITY_AUDIT](../reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)
- [DATABASE_BLOCKING_AND_ACCESS_AUDIT](../database/DATABASE_BLOCKING_AND_ACCESS_AUDIT.md)
- [PROVIDER_LAYER_REDESIGN](../../planning/refactoring/PROVIDER_LAYER_REDESIGN.md)
- [TASK_SCHEDULING_REDESIGN](../../planning/refactoring/TASK_SCHEDULING_REDESIGN.md)
- [TARGET_ARCHITECTURE](../../knowledge/architecture/TARGET_ARCHITECTURE.md)、[ARCHITECTURE_DECISION_RECORDS](../../planning/architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)
- [OPEN_QUESTIONS_AND_EXPERIMENTS](../../research/OPEN_QUESTIONS_AND_EXPERIMENTS.md)、[PROVIDER_LAYER](../../knowledge/providers/PROVIDER_LAYER.md)
