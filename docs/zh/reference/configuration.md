# 配置

Wenyi Personal 从 SQLite 状态与共享应用设置读取项目配置。Provider API Key 从不写入项目文件。

<a id="one-model"></a>
## 为所有操作指定一个显式模型

下面的示例注册一个 OpenAI-compatible 连接并将其用于全部模型操作。桌面应用将凭据保存在项目文件之外；请在环境中设置 `LOCAL_LLM_API_KEY`，或在 provider 设置中保存它。

```yaml
llm:
  providers:
    local:
      kind: openai
      base_url: https://api.example.invalid/v1
      api_key_env: LOCAL_LLM_API_KEY
  models:
    local/YOUR_MODEL: {}
  routes:
    language.detect: {model: local/YOUR_MODEL}
    analysis.style: {model: local/YOUR_MODEL}
    synopsis.chapter: {model: local/YOUR_MODEL}
    synopsis.book: {model: local/YOUR_MODEL}
    translation.body: {model: local/YOUR_MODEL}
    translation.title: {model: local/YOUR_MODEL}
    polish.body: {model: local/YOUR_MODEL}
    glossary.extract: {model: local/YOUR_MODEL}
    glossary.align_history: {model: local/YOUR_MODEL}
    glossary.note: {model: local/YOUR_MODEL}
    annotation.align: {model: local/YOUR_MODEL}
    review.scan: {model: local/YOUR_MODEL}
    review.verify: {model: local/YOUR_MODEL}
    review.arbitrate: {model: local/YOUR_MODEL}
    review.fix: {model: local/YOUR_MODEL}
    autofix.verify: {model: local/YOUR_MODEL}
    autofix.fix: {model: local/YOUR_MODEL}
```

其他选项和默认值列在 Wenyi Personal 随附的默认模板中。

## 全局请求策略

在 **设置 → 高级设置 → 请求与并发策略** 中集中配置请求行为。基础模式包含流式响应、总请求超时、任务并发、重试次数、自动退避与流式回退；高级模式分别控制连接、首字节、首 Token、流式空闲、总请求与任务超时，请求并发许可及按错误类型重试开关。

对应的 YAML/JSON 键为 `llm.request_policy`：

```yaml
llm:
  request_policy:
    streaming: {enabled: false, fallback_to_non_stream: true}
    timeouts:
      connect_seconds: 20
      first_byte_seconds: 600
      first_token_seconds: 300
      stream_idle_seconds: 180
      total_request_seconds: 600
      task_seconds: 3600
    concurrency:
      translation_tasks: 4
      review_tasks: 2
      autofix_tasks: 1
      project_requests: 4
      global_requests: 8
      provider_requests: 4
      model_requests: null
    retry:
      max_retries: 4
      backoff_enabled: true
      initial_backoff_seconds: 1
      backoff_multiplier: 2
      max_backoff_seconds: 30
      jitter: true
      respect_retry_after: true
      retry_connection_errors: true
      retry_timeout_errors: true
      retry_rate_limits: true
      retry_server_errors: true
      retry_empty_responses: true
```

优先级为：全局策略 → 可选连接级覆盖 → 任务启动时冻结的快照。Provider 覆盖可设置 `providers.<id>.policy`（包含 `timeouts`、`concurrency`、`retry`、`streaming`），或继续使用旧的连接字段 `timeout`、`max_retries`、`max_concurrency`、`stream`。新任务与恢复任务继续使用任务准入时保存的策略快照。分层超时不得超过 `total_request_seconds`，`task_seconds` 不得短于 `total_request_seconds`；非法配置会被拒绝且不会覆盖已保存设置。任务超时到期时会停止在途 Provider 请求，并阻止之后继续发起请求；`Retry-After` 的等待最多 30 秒，且仍受任务超时约束。认证与上下文超限错误绝不自动重试；输出截断不会盲目重发原请求。
