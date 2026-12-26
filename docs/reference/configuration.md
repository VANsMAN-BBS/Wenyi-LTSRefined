# Configuration

Wenyi Desktop reads project configuration from its SQLite state and shared application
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

Additional options and defaults are listed in the default template shipped with Wenyi Desktop.
