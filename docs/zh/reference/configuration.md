# 配置

Wenyi Desktop 从 SQLite 状态与共享应用设置读取项目配置。Provider API Key 从不写入项目文件。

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

其他选项和默认值列在 Wenyi Desktop 随附的默认模板中。
