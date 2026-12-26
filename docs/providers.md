# Providers and models

Wenyi Desktop keeps model providers, connections, models and per-operation routes configurable in
**Settings → Providers** and **Settings → Models**. Supported registered provider kinds are
DeepSeek, OpenAI, OpenRouter, OpenCode Go, OpenAI-compatible, OrcaRouter, Ollama, vLLM, Gemini and
Fake (offline tests).

## Credentials

API keys can come from environment variables named by the provider's `api_key_env` or the
provider's default environment variable (for example `DEEPSEEK_API_KEY`, `OPENAI_API_KEY`,
`GEMINI_API_KEY`). A key can also be saved manually: Windows uses the system credential vault when
available; otherwise it is kept for the current session only and the UI explains that it is not
persisted. Credentials are not written in plaintext to SQLite, project files, logs or exports.

## Routing

Each operation has a primary model and optional fallback models. Retries are centralized in the
provider layer; SDK-level retries are disabled to avoid nested retry loops. Token and request
usage is recorded per project and operation.

Provider credentials and advanced connection settings remain local to the machine. Wenyi Desktop
does not include a Web server or server-side credential service.
