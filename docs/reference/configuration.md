# Configuration

Wenyi Personal reads project configuration from its SQLite state and shared application
settings. Provider API keys are never written into project files.

<a id="one-model"></a>
## One explicit model for every operation

The example below registers one OpenAI-compatible connection and uses it for every model
operation. The desktop keeps credentials outside project files; set `LOCAL_LLM_API_KEY` in the
environment or store it in the provider settings.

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

Additional options and defaults are listed in the default template shipped with Wenyi Personal.

## Global request policy

Configure request behavior once in **Settings → Advanced → Request & concurrency policy**. The
basic view covers streaming, total timeout, task concurrency, retry limit, backoff and stream
fallback; advanced controls separate connection, first-byte, first-token, stream-idle,
total-request and task timeouts, request permits, and per-error retry gates.

The JSON/YAML key is `llm.request_policy`:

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

Precedence is global policy → optional per-connection overrides → frozen job snapshot.
Provider overrides can set `providers.<id>.policy` (nested `timeouts`, `concurrency`, `retry`,
`streaming`) or the legacy connection fields `timeout`, `max_retries`, `max_concurrency` and
`stream`. New and resumed tasks use the policy snapshot captured when the task was admitted.
Layered timeouts cannot exceed `total_request_seconds`, and `task_seconds` cannot be shorter
than `total_request_seconds`; invalid values are rejected without overwriting saved settings.
The task timeout also stops an active provider request and prevents further requests after the
deadline. `Retry-After` waits are capped at 30 seconds and remain bounded by the task timeout.
Authentication and context-limit errors are never retried; truncated output is not blindly
re-requested.
