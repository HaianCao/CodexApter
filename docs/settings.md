# Optional settings

**More settings** on the provider form holds the few choices CodexApter cannot always make for you. Leave a field empty to keep the automatic behaviour.

| Setting | Meaning |
|---|---|
| **Name** | Shown in the provider list. Taken from the address when empty. The provider ID used with `-p` is made from it once, when the provider is added. |
| **API type** | *Automatic* (recommended) asks the provider what it supports, completes the address, and picks the authentication and [connection](connections.md). Or choose OpenAI Responses, OpenAI Chat Completions or Anthropic Messages yourself. |
| **Subagent model** | Shown when **API type** is OpenAI Responses. The model for Codex's [subagents](advanced.md#subagents). Empty: the same as the main model. |
| **Context window** | The model's real size in tokens, so Codex's auto-compaction starts in time. Empty: taken from the provider's model list, else Codex's default. |

Everything else is automatic. Limits, retries, reasoning compatibility and similar options are still available in the [configuration file](config-file.md#advanced-provider-settings). Values you set there are kept when you edit the provider on the page, except those the newly chosen API cannot use.
