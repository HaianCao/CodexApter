# Commands

`codex-ca` works from any folder after installation. `-p` takes a **provider ID** (see `codex-ca providers list`), `-m` an exact **model ID**.

| Command | What it does |
|---|---|
| `codex-ca` | Start Codex with the saved provider, model and effort. Opens setup the first time. |
| `codex-ca setup` | Open the setup page. |
| `codex-ca run [-p ID] [-m MODEL] [--reasoning LEVEL] [-- ARGS]` | Start Codex with another provider/model for this run. |
| `codex-ca exec [-p ID] [-m MODEL] -- "PROMPT"` | Run `codex exec` non-interactively. |
| `codex-ca resume [-p ID] [-m MODEL] -- --last` | Resume a Codex session (arguments go to `codex resume`). |
| `codex-ca providers list` | List saved providers. |
| `codex-ca models list -p ID` | List the provider's models. |
| `codex-ca config validate` | Check the configuration file. |
| `codex-ca doctor -p ID -m MODEL` | Check a provider and model; see below. |
| `codex-ca migrate --from SESSION_ID [--scope recent\|all\|summary] -p ID -m MODEL` | Plan moving a session to another provider. |
| `codex-ca --config PATH ...` | Use another configuration file. |

Everything after `--` is passed to Codex unchanged, for example:

```bash
codex-ca exec -p openrouter -m MODEL_ID -- --json "Explain this repository"
```

## Checking a provider: `doctor`

```bash
codex-ca doctor -p PROVIDER -m MODEL
```

Without `--allow-live`, `doctor` checks your configuration and makes no provider requests. With it, it sends small real requests, which **may cost money**:

```bash
codex-ca doctor -p PROVIDER -m MODEL --allow-live --check text --check streaming --report report.json
```

| Option | Meaning |
|---|---|
| `--allow-live` | Allow bounded provider requests. |
| `--check NAME` | Repeatable: `text`, `streaming`, `tools`, `streaming_tools`, `tool_result`, `history_replay`. |
| `--report FILE` | Write the passed checks to a new JSON file. |

Run `codex-ca --help` or `codex-ca COMMAND --help` for the full list of options.
