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
```

Common provider keys:

| Key | Meaning |
|---|---|
| `base_url` | Provider API address. |
| `protocol` | `responses`, `chat` or `messages`. |
| `execution_mode` | `gateway` or `direct` ([Connections](connections.md)). |
| `auth_mode` | `bearer` or `api_key` (`x-api-key` header, gateway only). Setup's *Automatic* choice is saved as one of these. |
| `model_limits` | Context window for the model, when the provider reports none or a wrong one: `{ context_window = 131072 }`. |

## Advanced provider settings

Most people never need these. The setup page does not show them, but keeps them when you edit a provider. They apply to gateway connections.

| Key | Meaning |
|---|---|
| `upstream_reasoning` | `"auto"` (default), `"provider_default"`, `"disabled"` or `"openrouter_disabled"`. Disabling is a request; some models ignore or reject it. |
| `agent_models` | `{ policy = "selected" }` (what setup saves), `"inherit"` to keep your own Codex settings, or `"custom"` with `default` and `effort`. |
| `gateway_max_output_tokens` | *Messages providers.* Output limit used when Codex sends none (default 16384). |
| `client_tool_search` | `"reject"` (default) or `"function"`: emulate Codex's tool search on Chat and Messages routes. |
| `public_reasoning` | `true` keeps a Chat provider's unsigned `reasoning_content` separate from the answer. |
| `messages_system_models` | *Messages providers.* Exact model IDs that accept system messages in the middle of a conversation. |
| `model_discovery` | `{ enabled = false }` if the provider has no model list. |
| `capabilities_file` | A local JSON registry of recorded model capabilities. Unsupported features are blocked before any API call. Relative paths start at the configuration folder. |
| `require_verified_capabilities` | `true` also blocks models without a record. |

### Gateway limits

`gateway_limits = { timeout = 600 }`

| Key | Limit | Default |
|---|---|---|
| `timeout` | Socket I/O timeout (seconds) | 300 |
| `total_timeout` | Total request deadline (seconds) | 3600 |
| `progress_timeout` | No-content-progress timeout (seconds) | 300 |
| `max_concurrent_requests` | Concurrent requests | 16 |
| `max_stream_bytes` | Total stream bytes | 33554432 (32 MiB) |
| `max_stream_items` | Stream items | 1024 |
| `max_tool_argument_bytes` | Tool argument bytes | 8388608 (8 MiB) |

### Gateway runtime

`gateway_runtime = { retry_attempts = 2 }`

| Key | Meaning |
|---|---|
| `retry_attempts` | HTTP attempts, 1 to 4 (1 disables). Retries only explicit temporary rejections before a response. Separate from [automatic retry](retries.md). |
| `retry_max_wait` | Longest single wait, in seconds. |
| `shared_admission_db` | Absolute path of a database shared by every session, and both launchers, on the same account. |
| `shared_requests`, `shared_window`, `shared_concurrency` | Requests per window (in seconds) and concurrent requests across those sessions. |
| `context_preflight` | `"estimate"` or `"reject_estimate"`: check the request size against the context window before sending. |
| `token_count_mode` | `"estimate"` or `"native"`: how the token count endpoint answers. |
| `prompt_caching` | `"ephemeral"`, for providers certified for it. |
| `openrouter_provider` | Pin one OpenRouter upstream; disables OpenRouter's fallback. |
| `diagnostics_dir` | Folder for per-session [diagnostics](advanced.md#diagnostics), without prompts or keys. |
| `provider_profiles_file` | A Protoverta provider profile file with recorded provider behaviour. |
| `catalog_policy_file` | Which model-list metadata to trust. |
| `require_verified_routes`, `require_current_evidence`, `evidence_max_age_days` | Only allow routes with recorded [`doctor`](commands.md#checking-a-provider-doctor) evidence, of the current version, no older than this. |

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
| `CODEX_CA_NO_UPDATE_CHECK` | `1` turns off the [update check](install.md#updates). |
| `HTTPS_PROXY`, `NO_PROXY` | Reach providers through a proxy. |
