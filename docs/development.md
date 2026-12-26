# Development

For people who work on CodexApter itself. [CONTRIBUTING.md](https://github.com/HaianCao/CodexApter/blob/main/CONTRIBUTING.md) has the setup, the checks and the rules for pull requests.

## Trying the installer safely

- `-NoPathChanges` / `--no-path-changes` leaves your `PATH` alone. Also point `APPDATA` and `LOCALAPPDATA` (or `HOME`) to a temporary folder.
- `-ProtovertaWheel PATH` / `--protoverta-wheel PATH` installs a Protoverta build that is not released yet.

## How the Windows installer works

Everything is in `%LOCALAPPDATA%\Programs\codex-ca`:

```text
bin/codex-ca.exe      starts the current version; PATH points here
bin/launcher.json       format and checksum of the starter
current.txt             ID of the current version
environments/<ID>/      one Python environment per installed version
install.lock            prevents two installers at the same time
```

1. The installer creates a new environment and installs CodexApter and Protoverta into it. Existing environments are never changed.
2. It checks the result with `pip check` and by starting the program.
3. Only then does it replace `current.txt`, in one step.

If anything fails before the last step, the old version stays in use. Sessions that are running keep the version they started with, so old environments are kept until you uninstall.

To go back to an earlier version by hand, load `scripts/install-environment.ps1`, take the lock with `Open-AdapterInstallLock ROOT` and call `Set-AdapterCurrentEnvironment ROOT ID`. Settings are not changed.

## Versions of Codex CLI

At start, CodexApter runs `codex --version` to choose settings that this version understands.

| Version | Behaviour |
|---|---|
| 0.166.0, 0.167.0 and 0.180.0 | Tested |
| Newer | Same settings, with a note in the terminal |
| Older than 0.166.0, or unknown | Starts with basic settings and a note. A model set for subagents is refused |

For a provider that speaks another API, CodexApter turns off what cannot be translated: web search, reasoning summaries and Codex's own subagents.

The list of tested versions is in `src/codexapter/harness.py`.
