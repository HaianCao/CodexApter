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

This needs Codex CLI **0.166.0** or newer (verified on 0.166.0 and 0.167.0), the **Agent model policy** set to *Use selected model* or *Custom models*, and an entry for every parent/child model in a [custom model catalog](#custom-model-catalog) with `supports_search_tool = false`. A custom child's effort must be in its `supported_reasoning_levels`. At most one child thread is open at a time; gateway mode rejects `resume_agent` for a different child model (use `send_input` or start a new child). This is tested with local fixtures, not with every provider.

## Custom model catalog

`CODEX_CA_MODEL_CATALOG` selects a Codex model catalog file you provide, matching the Codex CLI 0.166.0 `ModelInfo` schema and the exact model ID. Structure and version are checked; capabilities are not guessed.

## Diagnostics

Set **Local diagnostics directory** under [More settings → Provider profiles, shared quota and retries](settings.md#provider-profiles-shared-quota-and-retries) to record per-session diagnostics. Diagnostics never include prompts or keys; reopen setup and select **Last session diagnostics** to view the last report. For route checks against the real provider, see [`doctor`](commands.md#checking-a-provider-doctor).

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
