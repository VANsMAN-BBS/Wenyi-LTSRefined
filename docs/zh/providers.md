# Provider 与模型

Wenyi Personal 可在 **设置 → Provider** 与 **设置 → 模型** 中配置模型 provider、连接、模型及逐操作路由。支持注册的 provider 类型包括 DeepSeek、OpenAI、OpenRouter、OpenCode Go、OpenAI-compatible、OrcaRouter、Ollama、vLLM、Gemini 与 Fake（离线测试）。

## 凭据

API Key 可来自 provider 的 `api_key_env` 命名的环境变量或默认环境变量（例如 `DEEPSEEK_API_KEY`、`OPENAI_API_KEY`、`GEMINI_API_KEY`）。也可手动保存密钥：Windows 在可用时使用系统凭据库；否则仅在当前会话保留，界面会说明不会持久化。凭据不会以明文写入 SQLite、项目文件、日志或导出文件。

## 路由

每个操作包含主模型与可选回退模型。重试集中在 provider 层；SDK 内置重试被关闭，避免嵌套重试循环。token 与请求用量按项目与操作记录。

分层超时、重试/退避、可选 SSE 流式传输、任务与请求并发许可及 Provider 请求追踪统一由 **设置 → 高级设置 → 请求与并发策略** 控制（参见配置参考中的 `llm.request_policy`），Provider 级覆盖保持可选。任务准入时冻结其有效策略快照；请求诊断可在项目事件日志中查看，不保存提示词、凭据或 Authorization 请求头。

Provider 凭据与高级连接设置仅保存在本机。Wenyi Personal 不包含 Web 服务器或服务端凭据服务。
