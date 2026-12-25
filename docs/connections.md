# How CodexApter connects

Codex only speaks the **OpenAI Responses** API. CodexApter lets it use a provider in one of two ways:

```text
Gateway:  Codex ──Responses──▶ Protoverta (127.0.0.1) ──Responses / Chat / Messages──▶ provider
Direct:   Codex ──Responses──▶ local retry relay (127.0.0.1) ──▶ provider
```

| | Local gateway (default) | Direct |
|---|---|---|
| Path | Codex → Protoverta on your computer → provider | Codex → provider (through a small retry relay) |
| Provider APIs | Responses, Chat Completions or Anthropic Messages (translated) | Responses only |
| Extras | Retries by error class, stream checks, keep-alives, clear errors, `x-api-key` providers | Retries |
| Choose when | Almost always | The provider accepts only the official client (for example AgentRouter); chosen automatically |

Setup chooses the mode for you. To change it, set `execution_mode = "gateway"` or `"direct"` for the provider in the [configuration file](config-file.md). Your API key stays on your computer in both modes: in gateway mode, Codex only gets a temporary local token.

## What is translated

When the provider speaks another API than Responses, Protoverta converts each request and response on your computer:

- text, streaming, user images (URL or base64) and function tools, including several tool calls;
- reasoning: public reasoning is kept where the target API can represent it and omitted otherwise; it is never shown as answer text or given a fake signature;
- token usage, corrected with the provider's real counts at the end.

Not translated: hosted tools (web search and similar), audio/video, provider-owned file IDs, reasoning summaries, and hidden reasoning history between APIs. For translated sessions, the launcher turns off web search, multi-agent execution and reasoning summaries in Codex. Messages providers get a 16384-token output limit when Codex sends none.

Unsupported requests fail with a clear error instead of being silently changed. Details for every route: [Protoverta documentation](https://haiancao.github.io/Protoverta/).

## Model limits

Codex is given the model's context window (`model_context_window`) so auto-compaction matches the real model. It comes from the provider's model list when reported (OpenRouter and TokenHarbor do; NVIDIA NIM does not). A value set under **More settings** always wins.

## Tested providers

OpenRouter, NVIDIA NIM, TokenHarbor and AgentRouter are tested with live checks. Their known limits and recommended settings: [provider compatibility](https://github.com/HaianCao/Protoverta/blob/main/docs/compatibility/providers.md).

## Automatic adaptation

Every provider supports a different part of the API it copies. You do not need to know which part:

1. When a provider refuses a request as invalid, the request is sent again at once with only its essential parts: the conversation, the tools and their results.
2. If that works, the optional parts are tried again one at a time in later requests. Only what this model refuses stays out.
3. When the session ends, one line in the terminal says what was left out. Every step is in `retry.log`.

Optional parts are, for example, cache hints, reasoning settings, detailed tool schemas and beta features. Pictures and grouped tools such as MCP servers are left out only as a last resort, and a note in the conversation tells the model that a picture is missing. An output limit above the provider's maximum, or above the room left beside the conversation, is lowered to fit.

This cannot help when a key is refused, an allowance is used up, a model is overloaded, or a model is too weak for Codex. Those errors are reported with what to do about them. In **Direct** mode, adaptation needs [automatic retry](retries.md) to be on, which is the default.
