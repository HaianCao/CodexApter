# Providers

CodexApter works with any provider that offers Chat Completions, Responses or Anthropic Messages. Copy the base URL into the [setup page](setup-page.md), paste your key, and setup finds out the rest. Each name links to the page where the provider issues API keys.

## Model developers

| Provider | Base URL |
|---|---|
| [Alibaba Cloud Model Studio](https://modelstudio.console.alibabacloud.com) | `https://dashscope-intl.aliyuncs.com/compatible-mode/v1` |
| [Anthropic](https://platform.claude.com/settings/keys) | `https://api.anthropic.com/v1` |
| [DeepSeek](https://platform.deepseek.com/api_keys) | `https://api.deepseek.com/v1` |
| [Google Gemini](https://aistudio.google.com/apikey) | `https://generativelanguage.googleapis.com/v1beta/openai` |
| [MiniMax](https://platform.minimax.io) | `https://api.minimax.io/v1` |
| [Mistral AI](https://console.mistral.ai/api-keys) | `https://api.mistral.ai/v1` |
| [Moonshot AI (Kimi)](https://platform.moonshot.ai/console/api-keys) | `https://api.moonshot.ai/v1` |
| [OpenAI](https://platform.openai.com/api-keys) | `https://api.openai.com/v1` |
| [xAI](https://console.x.ai) | `https://api.x.ai/v1` |
| [Z.AI (GLM)](https://z.ai/manage-apikey/apikey-list) | `https://api.z.ai/api/paas/v4` |

## Platforms with models from many developers

| Provider | Base URL |
|---|---|
| [Cerebras](https://cloud.cerebras.ai) | `https://api.cerebras.ai/v1` |
| [DeepInfra](https://deepinfra.com/dash/keys) | `https://api.deepinfra.com/v1/openai` |
| [Fireworks AI](https://app.fireworks.ai/settings/users/api-keys) | `https://api.fireworks.ai/inference/v1` |
| [FPT AI Factory](https://marketplace.fptcloud.com) | `https://token-api.fpt.ai/v1` |
| [Groq](https://console.groq.com/keys) | `https://api.groq.com/openai/v1` |
| [Hugging Face](https://huggingface.co/settings/tokens) | `https://router.huggingface.co/v1` |
| [Novita AI](https://novita.ai/settings/key-management) | `https://api.novita.ai/openai/v1` |
| [NVIDIA NIM](https://build.nvidia.com/settings/api-keys) | `https://integrate.api.nvidia.com/v1` |
| [OpenRouter](https://openrouter.ai/keys) | `https://openrouter.ai/api/v1` |
| [SambaNova](https://cloud.sambanova.ai/apis) | `https://api.sambanova.ai/v1` |
| [Together AI](https://api.together.ai/settings/api-keys) | `https://api.together.ai/v1` |

## Other providers

Look for "OpenAI-compatible" or "Anthropic-compatible" in the provider's documentation and copy the base URL given there. It usually ends in `/v1`.

## Choosing a model

Codex reads files, edits them and runs commands by calling tools, so pick a model that supports **tool calling** and has a large context window, preferably 128,000 tokens or more. Prices, free allowances and rate limits are set by the provider; check its website before long sessions.

A free model does not make everything free: OpenRouter [charges separately for web searches](https://openrouter.ai/docs/guides/features/plugins/web-search). To keep Codex from searching the web, start it with `codex-ca run -- -c web_search=disabled`.
