# Troubleshooting

| What you see | What to do |
|---|---|
| `codex-ca` is not found after installing | Open a **new** terminal so the updated `PATH` is used. |
| "The provider rejected this API key" when saving | Paste the key again (without `Bearer `); check that it is active and has credit. |
| "This provider only accepts its official CLIs" | Expected for AgentRouter: it runs Direct and has no readable model list; type the model ID. |
| `401 Unauthorized: unauthorized client detected` when running | The provider accepts only the official Codex, which must reach it **directly** with Responses. Edit the provider and save it again (or use the AgentRouter preset): setup picks Responses and Direct. |
| "No model list" / the model list is empty | Type the exact model ID from the provider's website. |
| "This provider has no … endpoint at this address" or "answered with a web page" | Check the base URL (usually ends in `/v1`) and the **Provider API** field. |
| Requests fail after a long wait | Open `retry.log` in the cache folder to see the provider's error for each attempt ([Automatic retry](retries.md)). |
| "Protoverta component is missing or broken" | Run the installer command again; it repairs the installation and keeps your settings. |
| Behind a company proxy | Set `HTTPS_PROXY` (and `NO_PROXY` for local addresses); the local gateway is reached directly. |
| A provider needs custom headers or query parameters (for example Azure `api-version`) | Not supported yet; use an OpenAI- or Anthropic-compatible endpoint for that provider. |

Still stuck? Run `codex-ca doctor -p PROVIDER -m MODEL` and [open an issue](https://github.com/HaianCao/CodexApter/issues) with its output (never include your key).
