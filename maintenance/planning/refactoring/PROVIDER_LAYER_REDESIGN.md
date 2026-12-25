# Provider 层重构设计（Provider Layer Redesign）

> 状态：Stage 4 重构设计（仅规划；本阶段未修改业务代码/配置/依赖/未运行测试/外部服务）
> 基线：`main` @ `f85d2229`（2026-12-25）；行号为基线近似位置
> 证据标记：`VERIFIED` / `INFERRED` / `UNKNOWN` / `CONFLICTING`；所有重构/架构选项均为 `PROPOSED`（未获批准）

## 1. 范围与结论摘要

- 范围：`packages/core/wenyi_core/llm/`（`base.py`、`transport.py`、`configuration.py`、`registry.py`、`operations.py`、`routing.py`、`router.py`、`limits.py`、`retrying.py`、`usage.py`、`thinking.py`、`errors.py`、`json_parser.py`、`connection.py`、`connectivity.py`、`providers/*`）及调用方 `steps/agents/*` 的契约面。
- 结论（`INFERRED` 建议）：Provider 层总体分层清晰（通用层与 provider 模块分离、懒加载 SDK、统一重试入口），真正的问题是**接口契约太薄**（`_request` 只返回 `str`，完整性/usage/reasoning/错误分类/重试都堆在通用层或各 adapter 里）与**少量隐式耦合**（prompt 注入、JSON 解析严格度、错误文案、thinking 语义）。建议做**契约加厚 + 适配器薄化**的增量重构，而不是重写所有 provider。
- 关联：[PROVIDER_LAYER 知识库](../../knowledge/providers/PROVIDER_LAYER.md)、[REQUEST_RESPONSE_LIFECYCLE_AUDIT](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)、[TRANSLATION_CORE_RELIABILITY_AUDIT](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)、[TRANSLATION_REWRITE_FEASIBILITY](TRANSLATION_REWRITE_FEASIBILITY.md)、[ARCHITECTURE_DECISION_RECORDS](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)（ADR-S4-11）。

## 2. 现状审计（逐项，VERIFIED 机制）

### 2.1 注册、配置与校验

- `registry.py`：`ProviderSpec(kind, module, client_class, options_class, options_module)` 用 `importlib.import_module(f"wenyi_core.llm.providers.{module}")` 懒加载（`llm/registry.py:56-76`）；`PROVIDERS` 注册 `deepseek/openai/openrouter/opencode-go/openai-compatible/orcarouter/ollama/vllm/gemini/fake`（113-139）；`FUNCTION_PROVIDER` 仅 Python API 使用（143）；`provider_spec` 对未知 kind 抛 `ValueError`（146-152）。`VERIFIED`。
- `_check_options`（`registry.py:17-53`）递归禁止模型 options 中出现规范化后的保留键（`api_key/authorization/headers/cookies/model/messages/contents/system_instruction/stream/max_tokens/max_completion_tokens/max_output_tokens/response_format/response_mime_type/base_url/http_options/client_args/retry_options/max_retries/timeout` 等）；`extra_body`/`request_overrides` 作为显式透传桶允许。`VERIFIED`。
- `ProviderConfig`（`llm/configuration.py:61-100`）：`extra="allow"` 容纳 adapter 专属字段，`timeout` 默认 600、`max_retries` 默认 4、`max_concurrency`、`quota_group`、`stream=False`；`_omit_disabled_stream` 序列化时省略 `stream=False` 以稳定缓存键（74-80）；`base_url` 仅绝对 http/https 且禁止 userinfo/query/fragment（82-93）；`api_key_env` 必须是环境变量名（95-100）。`ModelConfig`（103-108）`extra="forbid"`、`max_output_tokens>0`、`options`；`RouteConfig`（127-133）`model/fallbacks/thinking`；`QuotaConfig`（136-141）；`BudgetConfig`（144-151）`max_requests/max_tokens/deadline_seconds/token_estimate_divisor`。`VERIFIED`。
- `connection_options` 由 adapter 声明（`transport.py:57`），`validate_connection` 校验 `cfg.model_extra`（`transport.py:73-79`）；`routing.resolve_model` 把 `adapter.connection_options` 的结果编入 `physical_model.connection_options`（`llm/routing.py:107-118`）。因此 connection 专属字段对校验与指纹都生效，但新增字段必须同步改 adapter 的 connection options 模型，否则被 `extra="forbid"` 拒绝。`VERIFIED`。
- **审计发现 P-01**：新增/修改 provider 需要同步的点分散在 `registry.PROVIDERS`、providers 模块的类名/Options/`validate_connection`/`output_limit`/usage 归一化、`operations.py`（若新增操作）、`connection.py`（SDK 侧默认连接）、模型列表接口与前端设置 schema。没有单一 `ProviderManifest`。`VERIFIED`（结构）；维护成本 `INFERRED`。

### 2.2 路由与指纹

- `ResolvedRoute`（`llm/routing.py:28-53`）含 `operation/origin/profile/provider/kind/endpoint/model/options_json/max_output_tokens/provider_identity/model_identity/fingerprint/fallbacks`；`model_identity` = identity(physical_model)，`fingerprint` = identity({operation, protocol(=OperationSpec.protocol_version), inference(=physical_model)})（119-135）。`physical_model` 含 `adapter_protocol`、`options`、`max_output_tokens`、`connection_options`（107-118）。`VERIFIED`。
- `operation_route`（138-150）每次按 `config.routes[operation]` 重建并 `output_hint` 重算 `max_output_tokens`；`resolve_routes`（153-171）要求每个已注册 operation 都有路由，并对 `resumable_conversation` 操作（`review.verify`/`review.arbitrate`/`autofix.verify`）禁止 fallback；`inference_snapshot`（174-185）把主/备指纹写入缓存身份。`VERIFIED`。
- `RoutedLLMClient.complete`（`llm/router.py:142-161`）：未注册 operation 在 `custom_steps_like` 下可借用该操作路由（`origin="custom step"`，无 fallback）；否则 `require_operation` 后取固定路由。`_complete` 每次请求按 `primary.fallbacks` 重建 `model_route(... origin="explicit fallback")`（174-186）。
- **审计发现 P-02（指纹刚性）**：`fingerprint` 包含 `adapter.protocol_version`、`max_output_tokens` 与 options/connection_options。改动 adapter 的默认输出上限、thinking 映射、options 模型字段名或 `protocol_version` 都会改变指纹，从而使 precision/review/analysis/摘要等付费缓存失效（见 `COUPLING_ANALYSIS.md` 缓存身份硬编码线索）。`VERIFIED`（代码）；实际失效面 `INFERRED`。
- **审计发现 P-03（`model_names` 小泄漏）**：`model_names()` 取 `next(iter(self.routes))` 调 `model_route(..., origin="name")`；若首个 operation 的配置与其它 operation 不同（尤其 thinking/fallback 配置差异），按它解析所有模型名只用于展示 label，但属于“任一 operation 代表全部”的隐式假设（`llm/router.py:92-98`）。`VERIFIED`。

### 2.3 适配器契约与传输

- `ProviderAdapter`（`llm/transport.py:48-139`）类属性：`default_base_url/default_api_key_env/requires_api_key/requires_base_url/supports_streaming/protocol_version/connection_options/thinking_control`；`generate` 把 `request()`（内层 `with context.attempt_scope()`）交给 `_generate_with_retry` → `provider_retry(max_retries, RetryReporter, sleep, should_cancel)`（100-125）。子类必须实现 `_request(...) -> str`，可选 `list_models`、`output_limit`、`route_thinking`、`validate_credentials`、`_ensure_client`。`VERIFIED`。
- `RequestContext`（`llm/transport.py:33-45`）一次性传入 `operation/profile/max_tokens/emit/record_usage/attempt_scope/sleep/redact_diagnostic/should_cancel`。适配器不持有累计 usage。`VERIFIED`。
- `OpenAICompatibleBaseClient`（`providers/_openai_compatible.py:176-274`）：`supports_streaming=True`；`_ensure_client` 用 `openai.OpenAI(api_key or "no-key", base_url, timeout=cfg.timeout, max_retries=0)`（181-194）；`_request` 流程与流式 `assemble_stream` 已见生命周期审计；`_normalize_usage` 默认 `normalize_openai_usage`；`_json_response_fallback` 默认 None。`output_limit`（200-209）：显式 `max_output_tokens` 优先，thinking 且显式 <4096 报 `ValueError`；无显式且 thinking 且 hint 非空时 `max(hint,4096)`，否则返回 hint。`VERIFIED`。
- `OpenAICompatibleClient`（generic `openai-compatible`，`providers/openai_compatible.py:98-229`）：`protocol_version=2`；`connection_options=CompatibleConnectionOptions`（`reasoning_style` 决定 thinking 方言）；覆写 `generate` 处理 JSON 模式协商（115-179），自带 `attempt_scope`（142）与 `_generate_with_retry`（170）；`_json_modes` 缓存按 `(model, options_json)`，实例级且在连接/凭据快照内（109-113）；失败切换只在 400/422 且 body message 明确不支持 response_format 时一次（154-168,181-200）；成功且 `json.loads` 为 dict 才缓存模式（171-177）。`VERIFIED`。
- `orcarouter`/`ollama`/`vllm` 继承 `OpenAICompatibleClient` 但复用 `OpenAICompatibleOptions`（`registry.py:125-135`）；`DeepSeekClient`/`OpenAIClient`/`OpenRouterClient`/`OpenCodeGoClient` 继承 base 并覆写 `_build_request_kwargs`/`_normalize_usage`/`list_models`/`thinking_control`（Stage 3 复核；文件行数 79/60/72/85）。`VERIFIED`。
- `GeminiClient`（`providers/gemini.py:160-317`）：`supports_streaming` 默认 False；`route_thinking` 仅 `gemini-3*` 返回 `_THINKING_LEVEL`（167-170）；`validate_credentials` 支持 `cfg.api_key_env > GEMINI_API_KEY > GOOGLE_API_KEY`（139-157,172-181）；`_ensure_client` 设 `http_options.timeout=ceil(cfg.timeout*1000)` 与 `retry_options.attempts=1`（202-214）；`_request` 构造 `system_instruction`/`contents`/`response_mime_type="application/json"`/`max_output_tokens`/`temperature`/`thinking_config`/`extra_body`，调 `generate_content`，先 `record_usage(extract_gemini_usage(...))` 再做 candidates/SAFETY/BLOCK/空文本校验（233-317）。`VERIFIED`。
- `FunctionProvider` 走通用 `ProviderAdapter.generate` 重试包装（`providers/function.py`，57 行；Stage 3 复核）；`FakeProvider`/`FakeClient` 为测试路径（`providers/fake.py`）。
- **审计发现 P-04（返回类型太薄）**：`_request -> str` 迫使 finish_reason/usage/reasoning/完整性在 `_request` 内部被压缩成异常 + `record_usage` 副作用；Router 无法知道“是否拿到 usage”“是否流式/截断/空/部分”“reasoning 是否单独报告”，也无法以统一方式在成功/失败后结算或对账。`VERIFIED`（接口签名）。
- **审计发现 P-05（JSON 协商路径分叉）**：generic `OpenAICompatibleClient.generate` 复制了 `attempt_scope + _generate_with_retry` 结构来支持 JSON 格式切换（142,170），与基类 `generate` 两条控制流并存；`_json_modes` 实例级缓存的 key 不含 connection/endpoint（由 adapter 实例隔离保证），但同一 adapter 实例被跨配置共享时行为依赖构造方式（`router.adapter` 缓存按 connection 维护，`llm/router.py:63-73`）。`VERIFIED`（代码）；潜在测试盲区 `INFERRED`。

### 2.4 提示词注入、JSON 与推理

- **P-06（Prompt 隐式变换）**：`base_request_kwargs`（`_openai_compatible.py:31-66`）在 `json_mode=True` 时修改 system 与最后一条 user 文本（追加 `"Output must be valid json."`），属于 provider 线协议层，不进入 `PolicyPlan` 指纹/模板字节（`pipeline/translate` 缓存身份仍按原始 prompt）。Gemini 改为 `response_mime_type="application/json"` + 合并 `system_instruction`（`gemini.py:69-102,250-252`）。因此**不同 provider 下模型实际看到的 system/user 字节不同**，且本地 `RequestSnapshot` 无法区分。`VERIFIED`（代码）；对 prefix cache/审计一致性的影响 `INFERRED`。
- **P-07（JSON 严格度分叉）**：`parse_json_result` 区分 `boundary_only` 与 `structural` 修复（`llm/json_parser.py:23-34,59-115`），`safe_for_complete_payload` 只有 `none/boundary_only` 为真；`parse_json_loose` 丢弃该信息直接返回修复值（118-120）。Review（`reviewer.py:146-161`、`review_fixer.py:295-308`、`review_actions.py:272-300`）与术语历史/笔记（`glossary_extractor.py:228-231`、`glossary_note.py:44-49`）使用严格安全判断；翻译/精度/通用 `Agent._complete_json_turn` 用 loose（`steps/agents/base.py:118`、`precision.py:113`、`llm/base.py:160`）。`VERIFIED`（代码）；真实修复分布 `UNKNOWN`（Q-15/Q-16）。
- **P-08（JSON reasoning 回退不一致）**：`OpenAICompatibleClient` 支持 `json_response_fallback="reasoning_content"`（仅当配置该 option，`openai_compatible.py:208-214`；base 在 `_request` 空内容时调用，`_openai_compatible.py:263-273`）；其它 OpenAI 兼容 provider（DeepSeek 等）与 Gemini 不启用该回退。`VERIFIED`（代码）。
- **P-09（thinking 语义不统一）**：OpenAI 兼容基类 `output_limit` 用 `getattr(options, "thinking", False)` 判断（`_openai_compatible.py:200-209`）；Gemini 的 options 是 `thinking_level`/`thinking_budget`（无 `thinking` 布尔），因此不触发 4096 下限，且 `route_thinking` 只对 gemini-3 生效（`gemini.py:37-53,167-170`）。`effort_control` 的 raw 字段优先逻辑意味着用户在 `extra_body` 手写 thinking 相关键时 `choices()` 返回空，配置时拒绝 `thinking=` 覆盖（`llm/thinking.py:16-29,32-45`）。`VERIFIED`（代码）；推理 token 是否占输出上限 `UNKNOWN`。
- **P-10（reasoning token 未入 usage 模型）**：`UsageSample` 字段为 `prompt_tokens/completion_tokens/total_tokens/cache_hit_tokens/cache_miss_tokens/cache_write_tokens/uncached_tokens/cache_write_5m_tokens/cache_write_1h_tokens/max_tokens`（`llm/usage.py:38-65`，Stage 3 复核），无独立 `reasoning_tokens`；`normalize_openai_usage`（`_openai_compatible.py:81-127`）不读 `completion_tokens_details.reasoning_tokens`；`extract_gemini_usage`（`gemini.py:105-136`）把 `thoughts_token_count` 并入 `completion_tokens`；DeepSeek 只读 `completion_tokens`（`deepseek.py:22-35`）。`VERIFIED`（代码）；各 provider 真实语义 `UNKNOWN`（Q-15）。
- **P-11（usage 记账时机）**：OpenAI 兼容与 Gemini 都在校验完成度/内容前调用 `record_usage`（`_openai_compatible.py:250-262`、`gemini.py:287-303`）；流式中断在记录前抛错（`_openai_compatible.py:158-167`）；`UsageTracker` 对 `sample is None` 直接返回（`usage.py` 290-329，Stage 3 复核）。`VERIFIED`（代码）；账本低估/对账影响 `INFERRED`。

### 2.5 重试、错误分类与取消

- `retrying.py` 直接依赖 `httpx`/`httpx2` 的具体异常类（`TimeoutException/NetworkError/ProxyError/RemoteProtocolError` 与永久错误集合，约 32-50 行；Stage 3 复核）并按类名识别 SDK 异常 `APIConnectionError`/`APITimeoutError`（188-200）；`retry_reason`（213-251）与 `is_resumable_provider_interrupt`（259-275）逻辑并存；`is_resumable_provider_interrupt` 用 `str(error).lower()` 匹配 `insufficient balance`/`insufficient_quota`。`VERIFIED`。
- `llm/errors.py:describe_provider_failure`（66-99）维护独立 HTTP 状态映射表（约 37 行起：400/401/402/403/404/408/422/429 → 安全类别与固定文案，≥500 → `provider_unavailable`），不读 provider 文本；`log_fields()` 只输出 `error_category/error_message/status_code`（27-34）。`VERIFIED`。
- **P-12（分类双轨/字符串匹配）**：控制流（重试/可恢复）与展示（安全类别）两套表需人工同步；409 可重试但 `_HTTP_FAILURES` 无专门类别；余额/配额检测靠 provider 英文消息；Gemini `SAFETY/BLOCK` 抛 `RuntimeError`（`gemini.py:302-303`）、无 candidates 抛 `RuntimeError`（294-296），不属于 `WenyiError`，`Agent._is_fallbackable` 会把非 `WenyiError/ValueError` 视为可回退（`steps/agents/base.py:39-45`），可能被带默认值的任务静默吸收（如术语抽取→空列表）。`VERIFIED`（代码）；具体任务上的后果需逐任务测试。
- **P-13（取消可见性）**：`ProviderAdapter.generate` 仅在每次 attempt 入口与退避 sleep 检查 `should_cancel`（`retrying.py:427-449`、`transport.py:100-125`）；在途 SDK 调用只能等 `cfg.timeout`。`VERIFIED`（代码）；最坏取消延迟取决于真实 timeout 行为 `UNKNOWN`。

### 2.6 凭证、脱敏与探活

- `transport.ProviderAdapter.api_key()` 注入快照优先，否则 `os.environ.get(api_key_env)`（`transport.py:81-98`）；`RoutedLLMClient.__init__` 对注入凭证逐个 `validate_credential` 并构造 `CredentialRedactor`（`router.py:45-50`、`llm/credentials.py:7-22`）；`emit` 对事件字符串字段做密钥字面量替换（`router.py:206-213`）；`safe_provider_error` 仅在注入凭证时使用（`router.py:276-291`）。`VERIFIED`。
- `probe_*`（`llm/connectivity.py`）对可达 profile/connection 发最小真实请求、`max_retries=0`、timeout 取 `min(probe_timeout, connection.timeout)`、`record_usage` 为空操作、成功/可达/失败分类返回安全摘要（`_probe_all` 146-247，Stage 3 复核）；**不记账**。`VERIFIED`（代码）。

### 2.7 重复与泄漏清单

| ID | 重复/泄漏 | 位置 | 性质 |
| --- | --- | --- | --- |
| L-01 | HTTP/SDK 异常分类表双份 | `retrying.py:32-50,213-275`；`llm/errors.py:37-99` | 通用层了解传输库与 SDK 类名（按名匹配，避免 eager import） |
| L-02 | `openai` 类型在通用辅助 `assemble_stream` 内延迟导入 | `_openai_compatible.py:136-142` | 仅 provider 模块内，可接受 |
| L-03 | `google.genai.types` 在 gemini 内延迟导入 | `gemini.py:266-274` | 仅 provider 模块内 |
| L-04 | `json` 严格度策略分布在调用方 | `llm/json_parser.py`、`steps/agents/*` | 任务级差异未集中声明 |
| L-05 | JSON 指令注入逻辑在 `base_request_kwargs` | `_openai_compatible.py:31-66` | 通用层不感知但改变模型可见文本 |
| L-06 | 输出上限规则按 adapter 各自覆写 | `_openai_compatible.py:200-209`；`gemini.py`（未覆写） | 无统一 `TokenBudget` 契约 |
| L-07 | 重试控制流在 `OpenAICompatibleClient.generate` 复制一层 | `openai_compatible.py:115-179` | 与基类 `generate` 分叉 |
| L-08 | 连接构建入口分散（`connection.py:Model/connect_models`、`config`、Web/Desktop 适配层） | `llm/connection.py`、`llm/factory.py` | 新增 provider 需多处同步（P-01） |

## 3. 目标架构（PROPOSED）

### 3.1 分层与职责

```mermaid
flowchart TB
    subgraph App["调用方（不变）"]
        AG["steps/agents & pipeline<br/>只用 LLMClient.complete / complete_json"]
    end
    subgraph Facade["稳定门面（兼容现有 API）"]
        CLIENT["LLMClient / RoutedLLMClient<br/>complete, complete_json, usage, events, cancel"]
        POLICY["RequestPolicy<br/>json_policy, max_output_tokens, deadline, cancel_token"]
    end
    subgraph Core["Provider Core（通用，不认识任何 SDK）"]
        PLAN["RoutePlanner + TokenBudget<br/>capabilities → 输出上限/reasoning 预留"]
        WIRE["WireTransformChain<br/>(JSON 指令等, 版本化, 产出 prompt_digest)"]
        EXEC["InvocationExecutor<br/>单层重试/fallback/limits/取消/usage 结算"]
        NORM["ResponseNormalizer<br/>finish_reason → completeness<br/>visible/reasoning 文本<br/>usage 提取适配"]
        ERR["ErrorClassifier<br/>统一 ErrorCategory + retryable/resumable/safe_message"]
        USAGE["UsageSink / AttemptRecord<br/>(outbox + call_id 幂等)"]
    end
    subgraph Adapters["薄适配器（每 provider 一个模块）"]
        OA["OpenAI-compatible Transport<br/>(_invoke 单次)"]
        GEM["Gemini Transport<br/>(_invoke 单次)"]
        FUN["Function/Fake Transport"]
        NEW["新 provider Transport"]
    end
    SDK["openai / google-genai / HTTP"]

    AG --> CLIENT --> POLICY --> PLAN --> WIRE --> EXEC
    EXEC -->|"单次 attempt (带剩余超时/取消令牌)"| OA
    EXEC --> GEM
    EXEC --> FUN
    EXEC --> NEW
    OA --> SDK
    GEM --> SDK
    OA -.->|"RawResponse"| NORM
    GEM -.->|"RawResponse"| NORM
    FUN -.-> NORM
    NORM --> ERR
    NORM --> USAGE
    ERR --> EXEC
    EXEC -->|"Completion / 分类异常"| CLIENT
    PLAN -.->|"capabilities 声明"| OA
    PLAN -.-> GEM
```

### 3.2 新契约（PROPOSED；命名示意，不是现存 API）

1. **ProviderManifest（注册表单一来源）**：`kind`、`transport_factory`、`options_model`、`connection_options_model`、`capabilities()`、`presets()`、`default_credentials_policy`。`PROVIDERS` 由这些 manifest 生成；`_check_options` 的保留键表仍由通用层统一持有；provider 不再各自决定保留键。
2. **ProviderCapabilities**（静态/按模型解析，二者可合并为 `route_capabilities`）：`json_modes`（`none|json_object|json_schema`）、`response_mime_json`、`streaming`、`reasoning_control`（levels/映射、raw 字段）、`reasoning_token_accounting`（`separate|included_in_completion|unknown`）、`output_limit_policy`（`shared_with_reasoning: bool|unknown`、显式下限）、`usage_fields`（是否报告 cache/reasoning）、`supports_list_models`、`supports_probe`。`UNKNOWN` 是合法值，不允许用猜测填充。
3. **TokenBudget**：`plan(route_capabilities, messages, max_output_hint, explicit_limit) -> {output_limit, reasoning_reserve, estimated_input_tokens, estimation_basis("bytes_divisor")}`；把现在分散在 `output_limit` 与 `RequestLimits` 估算中的规则集中到一处，并记录 `estimation_basis` 到事件。
4. **SingleAttemptTransport（新 adapter 基类）**：唯一抽象方法 `invoke(plan: WireRequest, ctx: TransportContext) -> RawResponse`；**不做重试、不记账、不解析错误文本**；`WireRequest` 为已渲染的最终 wire payload（含 `messages` 或 provider 等价结构、`max_output_tokens`、`json_mode`、`stream`、options、`timeout_s`、`prompt_digest`、`transform_ids`）。`RawResponse`：`text`（可见文本，可为空）、`finish_reason`（统一枚举 `stop|length|content_blocked|tool_call|other|missing`）、`reasoning_text?`、`usage_raw`、`request_id?`、`streamed: bool`、`interrupted: bool`、`meta`（provider 需传递但不外泄的字段）。
5. **ResponseNormalizer**：由 transport 给出 `UsageExtractor`（每个 provider 一个纯函数）与 `finish_reason` 映射，生成 `NormalizedResponse{text, completeness, reasoning_present, usage: UsageSample(+可选 reasoning_tokens), usage_reported: bool}`；OpenAI 兼容与 Gemini 的差异只留在这里。
6. **ErrorClassifier**：`ErrorCategory` 枚举（`auth|permission|not_found|invalid_request|rate_limited|quota_or_balance|timeout|connection|server|truncated|empty|content_blocked|malformed_usage|invalid_json|conflict|unknown`）；每类定义 `retryable`、`resumable`、`counts_against_attempt_budget`、`safe_message`。计数/重试/事件/安全投影全部由该类派生，删除 `retrying` 与 `errors` 两套表的漂移。
7. **RetryPolicy**（数据驱动）：`max_attempts`、可重试集合（来自 ErrorCategory，支持 `Retry-After` 上限）、`cancellable_sleep`、退避策略、是否允许 fallback。仍然只有 `InvocationExecutor` 一层重试循环，adapter 内部不重试；`OpenAICompatibleClient` 的 JSON 格式协商改为 executor 的一种 `WireNegotiation` 钩子（最多一次、不改变其余语义）。
8. **Cancellation**：`CancelToken`（线程安全事件 + deadline）传给 transport；`InvocationExecutor` 在 attempt 前、退避中、响应后、commit 前检查；transport 将 `timeout_s` 设为 `min(cfg.timeout, remaining_deadline)` 并在支持时注册 SDK 级中断（若 SDK 不提供则记录 `cancel_latency_bound=timeout_s`）。`CancelToken` 与 `RequestLimits.cancelled` 合并为同一对象或明确适配。
9. **Usage/AttemptRecord 提交**：executor 在每次 attempt 结束产生不可变 `AttemptRecord`（含 `call_id/attempt/route指纹/usage_reported/usage/error_category/completeness`），先写 `UsageSink`（实现可先是内存 + 每批 outbox，最终为 ADR-S4-01/13 的幂等账本）；`record` 回调保留给兼容层，内部从 AttemptRecord 派生。
10. **WireTransform**：显式、有 id/版本的链（例如 `openai-json-instruction@1`、`gemini-system-merge@1`），在 `InvocationExecutor` 之前把 `MessageBundle` 转换为最终 wire payload；`prompt_digest` 记录最终字节摘要。默认 transform 必须与当前 `base_request_kwargs`/`convert_messages_to_gemini` **逐字节一致**。

### 3.3 请求流程（PROPOSED 序列）

```mermaid
sequenceDiagram
    autonumber
    participant C as 调用方(Agent/Pipeline)
    participant R as Router/Facade
    participant P as RoutePlanner+TokenBudget
    participant X as InvocationExecutor
    participant L as RequestLimits/CancelToken
    participant T as Transport(adapter)
    participant N as Normalizer+UsageExtractor
    participant E as ErrorClassifier
    participant S as UsageSink(outbox)

    C->>R: complete(messages, operation, RequestPolicy)
    R->>P: plan(route, messages, policy)
    P-->>R: WireRequest + budget + capabilities
    loop 每个 route/attempt（统一循环）
        X->>L: attempt(connection, estimate) 或等待/停止
        X->>T: invoke(WireRequest, TransportContext(remaining_timeout, CancelToken))
        T-->>X: RawResponse 或原始异常
        X->>N: normalize(RawResponse)
        N-->>X: NormalizedResponse + usage_reported
        X->>E: classify(raw error 或 incomplete reason)
        E-->>X: ErrorCategory(retryable,resumable,safe)
        X->>S: AttemptRecord (无论成功/失败/取消)
        alt 完成
            X-->>R: Completion{text, completeness, json_meta, usage_committed}
        else 可重试且未耗尽
            X->>L: wait_for_retry(delay, CancelToken)
        else 允许 fallback
            X->>P: 下一 route
        else 终止
            X-->>R: 分类异常(取消/预算停止仍为 BaseException)
        end
    end
    R-->>C: 文本或分类异常
```

### 3.4 配置与校验（PROPOSED）

- 新增 `ProviderManifest.validate_connection_extra()`/`capabilities_for(model)`；`LLMConfig.validate_graph` 继续调用 `provider.validate_connection` 与模型 options 校验，新增“能力/选项一致性校验”（如 `stream=True` 要求 streaming 能力；thinking 选项要求在 capabilities 的 `reasoning_control` 内；`max_output_tokens` 与 reasoning 共享上限为 `UNKNOWN` 时要求显式值 ≥ provider 下限并记录 `assumption` 字段）。
- 凭证策略保持“配置只存环境变量名或 Desktop 凭据引用”；`api_key()` 读取规则不变；`validate_credential` 仍拒绝控制字符；`CredentialRedactor` 覆盖 AttemptRecord 事件字段，安全错误从 ErrorClassifier 的 `safe_message` 生成，不再从 SDK 文本裁剪。
- 连通性探活统一走 `SingleAttemptTransport` + `InvocationExecutor(max_attempts=1, retries=off, usage_sink=null)`；在返回结果中显式 `billed_to_ledger=false`，产品可选择是否提醒/记账（PROPOSED，需决策）。

## 4. 与现有指纹/缓存身份的兼容（PROPOSED，关键约束）

1. **阶段 1 不改指纹输入**：`ResolvedRoute.fingerprint` 继续由 `{operation, OperationSpec.protocol_version, physical_model{provider{kinds, endpoint}, model, adapter_protocol, options, max_output_tokens, connection_options}}` 计算（`routing.py:107-135`），字段顺序/规范化不变；任何新字段若参与指纹必须走 ADR-S4-01/14 的缓存版本方案并提供双读/失效说明。
2. **字节级兼容**：`WireTransform` 默认实现必须产生与当前 `base_request_kwargs`/`convert_messages_to_gemini` 完全相同的 wire 文本与参数；golden 测试逐字节对比（包含 `json_mode=True/False`、有/无 system、user 已含 "json" 等分支）。
3. **adapter_protocol 升级策略**：现有 `protocol_version`（base=1、`OpenAICompatibleClient=2`，OperationSpec 的 `translation.body=2`、`polish.body=2`、review 相关=3 等，`llm/operations.py:83-152`）只在行为语义变化时递增。计划：先以**新增 capability 字段 + 保持 protocol_version 不变**接入，等新 executor 全量替换且行为差异被有意接受时再单独评估递增与缓存失效（分 ADR）。
4. **JSON 策略与缓存**：`json_policy` 只影响调用方校验/修复接受度与 `WireTransform` 选择。若某 provider 此前默认注入 JSON 指令，迁移后默认 transform 必须仍是同一指令，否则实际提示词变化 → 缓存失效。把 `transform_ids` 记录到事件/AttemptRecord 而不立即加入 `PolicyPlan` 指纹；后续若加入，作为独立 cache identity 版本（TD-25 关联任务级决策）。
5. **双跑**：新 executor 与旧 `RoutedLLMClient` 并存（`provider_core_v2` 开关），同一 fake/记录夹具双跑对比：wire payload、usage 归一化结果、错误分类、attempt 次数、事件序列；差异为零才推进到真实 provider（真实调用仍需单独授权）。

## 5. 新增 Provider 检查清单（PROPOSED）

1. **Manifest**：在 `providers/<name>.py` 定义 Options（Pydantic，`extra="forbid"` 或显式透传字段）、ConnectionOptions（如有专属连接字段）、`CAPABILITIES`、`preset_model`（可选）与 `Transport`（实现 `invoke`、`UsageExtractor`、`finish_reason` 映射、`validate_connection`、`validate_credentials` 所需的环境变量解析）。
2. **注册**：只改 `llm/registry.py` 的 `PROVIDERS`（或 manifest 列表），不要再加第二份 kind 映射；确认 `provider_spec`/`preset`/`validate_graph` 能懒加载到类。
3. **配置校验**：为 `validate_connection`/`validate_model` 写反例（保留键、非法 URL、thinking 与 raw 字段冲突、stream 能力不匹配、凭证缺失）；确认模型 options 不绕过 `_check_options`。
4. **路由/指纹**：确认 `resolve_model` 生成的 `physical_model` 字段符合预期（options 序列化可 JSON、connection_options 稳定）；跑路由/缓存身份回归测试；不要在 options 中放时间戳/随机值。
5. **请求构造**：golden 测试固定 wire payload（含 json_mode、max_output_tokens、thinking 覆盖、extra_body 合并）；确认默认不注入 provider 不支持字段。
6. **响应归一化**：`finish_reason` 映射表（长度截断→`length`、安全拦截→`content_blocked`、缺失→`missing`）、reasoning 文本处理、usage 字段存在性（缺字段返回 None 而非 0）、`UsageExtractor` 表驱动测试。
7. **错误分类**：为 400/401/402/403/404/408/409/422/429/5xx、超时、连接、SDK 特有异常各提供 fixture，断言 `ErrorCategory`/`retryable`/`resumable`/安全消息，不依赖英文消息（除非列入显式兼容规则并测试）。
8. **重试/取消**：确认没有 SDK 内置重试（`max_retries=0`/`attempts=1`）；用 Fake 时钟测试 attempt 上限、退避、`Retry-After` 上限 30s、取消令牌在 attempt 前/退避中/等待配额时生效。
9. **账单/事件**：确认每次 attempt 生成 `AttemptRecord`；截断/空/安全拦截仍保留已到账 usage；失败无 usage 时显式 `usage_reported=false`；不把密钥写入事件。
10. **平台接线**：设置页模型列表/探活（`probe_profiles`/草稿探测）、Web/Desktop/CLI 默认配置模板（`config.yaml` 与 `_DEFAULT_CONFIG_YAML`）、文档（`docs/` 配置参考，如适用）与测试一并更新；`operation` 若需新增，同步 `OPERATIONS`、`operation_names`、`i18n` 策略校验与前端 schema。
11. **测试**：最小 fixture 套件（fake transport 无网络）+ 可选真实环境冒烟（需授权与预算）；加入 provider contract 测试矩阵，任何新增 provider 自动被矩阵枚举。

## 6. 测试与验证方案（PROPOSED）

| 测试层 | 内容 | 现有资产/需新增 |
| --- | --- | --- |
| 纯函数单测 | `normalize_openai_usage`/`normalize_deepseek_usage`/`extract_gemini_usage`、`retry_reason`、`safe_provider_error`、`parse_json_result`、`base_request_kwargs` | 现有 `test_usage.py`、`test_llm_retrying.py`、`test_provider_errors.py`、`test_llm_json_modes.py`、`test_llm_gemini.py`（未运行）；需补表驱动全分支 |
| Fake Transport/Executor | attempt 计数、Retry-After、取消、fallback、JSON 协商、usage 结算顺序、死信/超时 | 新增（基于 `FakeClient`/`FakeProvider` 思路，替换 `_request` 为 `invoke`） |
| 流式 fixture | 正常 finish、缺 finish_reason、mid-stream APIError、JSON 响应降级、usage 在首/末 chunk | 扩展 `test_llm_streaming.py` |
| 字节 golden | 各 provider `WireRequest` 与基线逐字节一致（含 JSON 指令/系统合并） | 新增 golden 文件（合成输入） |
| 缓存身份回归 | `inference_snapshot`/precision binding/review metadata 在迁移前后 hash 不变 | 现有 `test_llm_routing.py`、`test_precision_pipeline.py` 等扩展 |
| 安全 | 凭证不进入事件/错误/safe message；redaction 覆盖新字段 | 扩展 `test_llm_safe_errors.py` |
| 真实 provider | 仅只读 SDK/文档核对 → 受控授权调用 | 当前禁止（Q-15/Q-16） |

## 7. 分阶段落地与回滚（PROPOSED）

| 阶段 | 变更 | 开关/兼容 | 回滚 |
| --- | --- | --- | --- |
| Q0 | 契约文档 + 测试矩阵补齐（不改业务行为） | 无 | 无 |
| Q1 | 引入 `ProviderCapabilities`/`ErrorClassifier`/`WireTransform` 作为**旁路**：现网路径照旧，新模块被现有测试对照 | 仅新增代码；`provider_core_v2=False` | 删除旁路模块即可 |
| Q2 | 适配器改 `SingleAttemptTransport`（先 fake + 一个低风险 provider，如 `openai-compatible`/`function`），旧 adapter 通过兼容壳继续作为 `ProviderAdapter` 暴露 | 混合模式：按 kind 白名单启用 | 从白名单移除即回旧路径 |
| Q3 | `InvocationExecutor` 接管重试/限额/取消/AttemptRecord；`RoutedLLMClient` 内部委托，对外 `LLMClient` API 与事件名保持兼容（新增字段只增不改） | 特性开关；保持 `fingerprint` 输入与 wire 字节不变 | 开关回旧 executor；旧事件名持续发出 |
| Q4 | 全 provider 迁移 + 淘汰旧 `_generate_with_retry` 分支；再评估是否递增 `adapter_protocol` 与加入新指纹字段 | 需 ADR-S4-11 与 ADR-S4-01/14 的缓存失效评估 | 单个 provider 可回退到兼容壳（保留一个版本窗口） |

- 与账本/调度联动：AttemptRecord 的落盘幂等（`call_id`）与调度顺序见 [TASK_SCHEDULING_REDESIGN](TASK_SCHEDULING_REDESIGN.md) 与 ADR-S4-01/13；批次划分见 [REFACTORING_BATCHES](../implementation-roadmap/REFACTORING_BATCHES.md)（Stage 4：B2 存储端口/并发 + B3 Provider 契约与调度内核 + B7 兼容清理），风险控制见 [RISK_AND_ROLLBACK_PLAN](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)，基准/验收见 [TESTING_AND_BENCHMARK_STRATEGY](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)。

## 8. 事实 / 推断 / 未知

- **事实（VERIFIED）**：§2 的注册/配置/路由/指纹/适配器/JSON/usage/重试/错误/凭证/探活机制与行号均来自基线源码复核；包含 `_request -> str` 薄契约、`base_request_kwargs` 的消息修改、`OpenAICompatibleClient.generate` 的独立重试结构、`parse_json_result` 与 `parse_json_loose` 的使用面差异、`attempt_scope` 在每次尝试内、`output_limit` 的 4096 规则与 Gemini 不覆写、`UsageSample` 无 reasoning 字段、`is_resumable_provider_interrupt` 的字符串匹配、`_json_modes` 缓存与 `model_names()` 假设。
- **推断（INFERRED）**：契约加厚后维护成本下降、错误分类漂移减少、JSON 严格度统一对翻译质量/失败率的影响（需质量评估）、缓存身份不变时迁移成本可控。
- **未知（UNKNOWN）**：真实供应商的异常/usage/reasoning/流式行为与计费语义；新增 capability 后各 provider 的真实取值；golden 字节对比在真实 provider 上的等价性（只保证本地构造的请求体一致）；Rust/前端对 provider 列表的依赖细节沿用 Stage 3 覆盖边界。

## 9. 关联文档

- [PROVIDER_LAYER 知识库](../../knowledge/providers/PROVIDER_LAYER.md)
- [REQUEST_RESPONSE_LIFECYCLE_AUDIT](../../audit/reliability/REQUEST_RESPONSE_LIFECYCLE_AUDIT.md)
- [TRANSLATION_CORE_RELIABILITY_AUDIT](../../audit/reliability/TRANSLATION_CORE_RELIABILITY_AUDIT.md)
- [TASK_SCHEDULING_REDESIGN](TASK_SCHEDULING_REDESIGN.md)、[TRANSLATION_REWRITE_FEASIBILITY](TRANSLATION_REWRITE_FEASIBILITY.md)、[MASTER_REFACTORING_PLAN](MASTER_REFACTORING_PLAN.md)
- [ARCHITECTURE_DECISION_RECORDS](../architecture-decisions/ARCHITECTURE_DECISION_RECORDS.md)、[TARGET_ARCHITECTURE](../../knowledge/architecture/TARGET_ARCHITECTURE.md)
- [REFACTORING_BATCHES](../implementation-roadmap/REFACTORING_BATCHES.md)、[RISK_AND_ROLLBACK_PLAN](../implementation-roadmap/RISK_AND_ROLLBACK_PLAN.md)、[TESTING_AND_BENCHMARK_STRATEGY](../implementation-roadmap/TESTING_AND_BENCHMARK_STRATEGY.md)
