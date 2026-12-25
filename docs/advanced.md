# Advanced

## MCP servers

External stdio MCP servers can be selected for one launch with `CODEX_CA_MCP_CONFIG`, pointing to a JSON file:

```json
{
  "mcpServers": {
    "files": {
      "command": "C:/tools/mcp-files.exe",
      "args": ["--root", "."],
      "env_vars": ["FILES_TOKEN"]
    }
  }
}
```

`command` must be an absolute path. Keys stay in the named environment variables. No global MCP registration is changed.

## Subagents

On native Responses routes, Codex uses its own agent settings. On translated routes, one foreground subagent can be enabled for the current shell:

```powershell
$env:CODEX_CA_ENABLE_SUBAGENTS = '1'
```

This needs Codex CLI **0.166.0** or newer and the `agent_models` policy [`selected` or `custom`](config-file.md#advanced-provider-settings). With your own [custom model catalog](#custom-model-catalog), every parent/child model needs an entry with `supports_search_tool = false`. A custom child's effort must be in its `supported_reasoning_levels`. At most one child thread is open at a time; gateway mode rejects `resume_agent` for a different child model (use `send_input` or start a new child). This is tested with local fixtures, not with every provider.

## Custom model catalog

Codex knows only OpenAI's models. For any other model it warns about missing metadata and cannot start subagents, so CodexApter describes the session's model to it: Codex's own default instructions and tool profile, plus the context window the provider reports. On Windows the advice to edit files with `apply_patch` is replaced by PowerShell commands, because Codex's `apply_patch` command loses all but the first line of a patch there. The first launch after a Codex update takes about two seconds longer, while CodexApter reads those instructions from the installed Codex on this computer. Set `CODEX_CA_AUTO_CATALOG=0` to turn this off. A `model_catalog_json` in your own Codex settings is never replaced.

`CODEX_CA_MODEL_CATALOG` selects a Codex model catalog file you provide, matching the Codex CLI 0.166.0 `ModelInfo` schema and the exact model ID. Structure and version are checked; capabilities are not guessed.

## Diagnostics

Set [`diagnostics_dir`](config-file.md#gateway-runtime) to record per-session diagnostics. Diagnostics never include prompts or keys; reopen setup and open **Recorded sessions** to view the last report. For route checks against the real provider, see [`doctor`](commands.md#checking-a-provider-doctor).

## Connection details

Setup picks one of two ways to reach the provider:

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

### What is translated

When the provider speaks another API than Responses, Protoverta converts each request and response on your computer:

- text, streaming, user images (URL or base64) and function tools, including several tool calls;
- reasoning: public reasoning is kept where the target API can represent it and omitted otherwise; it is never shown as answer text or given a fake signature;
- token usage, corrected with the provider's real counts at the end.

Not translated: hosted tools (web search and similar), audio/video, provider-owned file IDs, reasoning summaries, and hidden reasoning history between APIs. For translated sessions, the launcher turns off web search, multi-agent execution and reasoning summaries in Codex. Messages providers get a 16384-token output limit when Codex sends none.

Unsupported requests fail with a clear error instead of being silently changed. Details for every route: [Protoverta documentation](https://haiancao.github.io/Protoverta/).

### Model limits

Codex is given the model's context window (`model_context_window`) so auto-compaction matches the real model. It comes from the provider's model list when reported (OpenRouter and TokenHarbor do; NVIDIA NIM does not). A value set under **More settings** always wins.

### What adaptation leaves out

1. When a provider refuses a request as invalid, the request is sent again at once with only its essential parts: the conversation, the tools and their results.
2. If that works, the optional parts are tried again one at a time in later requests. Only what this model refuses stays out.
3. When the session ends, one line in the terminal says what was left out. Every step is in `retry.log`.

Optional parts are, for example, cache hints, reasoning settings, detailed tool schemas and beta features. Pictures and grouped tools such as MCP servers are left out only as a last resort, and a note in the conversation tells the model that a picture is missing. An output limit above the provider's maximum, or above the room left beside the conversation, is lowered to fit.

This cannot help when a key is refused, an allowance is used up, a model is overloaded, or a model is too weak for Codex. Those errors are reported with what to do about them. In **Direct** mode, adaptation needs [automatic retry](retries.md) to be on, which is the default.

## For contributors

```bash
python -m pip install -e ".[test]"
python -m pytest
```

To build this documentation locally:

```bash
python -m pip install -r docs/requirements.txt
python -m sphinx -W -b html docs docs/_build/html
```

- Test an unpublished Protoverta build with `-ProtovertaWheel PATH` / `--protoverta-wheel PATH`.
- Installer smoke tests can pass `-NoPathChanges` / `--no-path-changes`; also redirect `APPDATA` and `LOCALAPPDATA` (or `HOME`) in a disposable shell, because the flag alone does not isolate data paths.
- Details of the Windows installer: [Windows installation](windows-installation.md). Client version policies: [Harness compatibility](harness-compatibility.md).
