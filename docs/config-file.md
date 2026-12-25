# Configuration file

The setup page writes everything for you. Edit the file by hand only for options the page does not show, such as [`[retry]`](retries.md).

| File | Windows | Linux / macOS |
|---|---|---|
| Settings | `%APPDATA%\codexapter\config.toml` | `~/.config/codexapter/config.toml` |
| API keys | `.env` next to `config.toml` | `.env` next to `config.toml` |

Check the file after editing:

```bash
codex-ca config validate
```

## Example

```toml
schema_version = 1

[defaults]
provider = "openrouter"
model = "MODEL_ID"
reasoning_effort = "medium"

[retry]
max_retries = 5

[providers.openrouter]
display_name = "OpenRouter"
base_url = "https://openrouter.ai/api/v1"
protocol = "responses"         # responses, chat or messages
execution_mode = "gateway"     # or "direct"
auth_mode = "bearer"           # or "api_key" (x-api-key header)
upstream_reasoning = "auto"
```

Common provider keys:

| Key | Meaning |
|---|---|
| `base_url` | Provider API address. |
| `protocol` | `responses`, `chat` or `messages`. |
| `execution_mode` | `gateway` or `direct` ([Connections](connections.md)). |
| `auth_mode` | `bearer` or `api_key` (`x-api-key` header, gateway only). Setup's *Automatic* choice is saved as one of these. |
| `upstream_reasoning` | `auto`, `provider_default`, `disabled`, `openrouter_disabled`. |
| `model_limits` | Context window for the model. |
| `gateway_limits`, `gateway_runtime` | The gateway settings from [Optional settings](settings.md). |
| `capabilities_file`, `require_verified_capabilities` | [Model compatibility checks](settings.md#model-compatibility-checks). |

## API keys

Keys are saved as `PROVIDER_ID_TOKEN=...` in the `.env` file, in plain text. Protect it and never commit or share it. A key in the file wins over an environment variable with the same name; the environment variable is used only when the file has no value. Provider IDs must give distinct variable names (`a-b` and `a_b` both become `A_B_TOKEN`).

## Environment variables

| Variable | Effect |
|---|---|
| `CODEX_CA_CONFIG` | Path of `config.toml`. |
| `CODEX_CA_CACHE` | Path of the model cache file. |
| `CODEX_CA_ENV_FILE` | Path of the `.env` key file. |
| `CODEX_CA_MCP_CONFIG` | MCP servers for one launch ([Advanced](advanced.md#mcp-servers)). |
| `CODEX_CA_MODEL_CATALOG` | Custom Codex model catalog ([Advanced](advanced.md#custom-model-catalog)). |
| `CODEX_CA_AUTO_CATALOG` | `0` stops CodexApter from describing the session's model to Codex ([Advanced](advanced.md#custom-model-catalog)). |
| `CODEX_CA_ENABLE_SUBAGENTS` | `1` enables one foreground subagent on translated routes ([Advanced](advanced.md#subagents)). |
| `HTTPS_PROXY`, `NO_PROXY` | Reach providers through a proxy. |
