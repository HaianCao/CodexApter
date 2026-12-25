# Troubleshooting

| What you see | What to do |
|---|---|
| `codex-ca` is not found after installing | Open a **new** terminal so the updated `PATH` is used. |
| "The provider rejected this API key" when saving | Paste the key again (without `Bearer `); check that it is active and has credit. |
| "This provider only accepts its official CLIs" | Expected for AgentRouter: it runs Direct and has no readable model list; type the model ID. |
| `401 Unauthorized: unauthorized client detected` when running | The provider accepts only the official Codex, which must reach it **directly** with Responses. Edit the provider and save it again: setup picks Responses and Direct. |
| `503` with "当前分组 … 无可用渠道" | Your key's group cannot use this model at this provider. Choose a model listed for that group, or create a key in another group. |
| `403 Please confirm free-model data sharing` | TokenHarbor wants your consent on its website before its free models work. The key is fine. |
| "The provider is not working right now" when saving | The provider is down or paused. Its own message follows; try again later. |
| "Unsupported Responses tools type 'web_search'" | The provider accepts only function tools (NVIDIA NIM). Edit the provider and set **Provider API** to *Automatic* or Chat Completions. |
| "No model list" / the model list is empty | Type the exact model ID from the provider's website. |
| "No supported API was found at this address", "This provider has no … endpoint" or "answered with a web page" | Check the base URL in the provider's documentation (it usually ends in `/v1`) and set **Provider API** to *Automatic*. |
| "This provider does not support: …" after a session | Nothing to do. The provider refused optional parts of the requests, so they were left out ([Automatic adaptation](connections.md#automatic-adaptation)). |
| "The provider did not complete … requests" after a session | The line below it says what to do. The full list is in `retry.log`. |
| Requests fail after a long wait | Open `retry.log` in the cache folder to see the provider's error for each attempt ([Automatic retry](retries.md)). |
| "Protoverta component is missing or broken" | Run the installer command again; it repairs the installation and keeps your settings. |
| Behind a company proxy | Set `HTTPS_PROXY` (and `NO_PROXY` for local addresses); the local gateway is reached directly. |
| A provider needs custom headers or query parameters (for example Azure `api-version`) | Not supported yet; use an OpenAI- or Anthropic-compatible endpoint for that provider. |

Still stuck? Run `codex-ca doctor -p PROVIDER -m MODEL` and [open an issue](https://github.com/HaianCao/CodexApter/issues) with its output (never include your key).
