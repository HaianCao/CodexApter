# Installation

## Requirements

| | Windows 10/11 | Linux | macOS |
|---|---|---|---|
| Python | 3.11+ (the installer can install it with `winget`) | 3.11+ with `venv` | 3.11+ |
| Codex | installed automatically if missing | installed with its official installer if missing | same as Linux |
| Rights | your user account only | no `sudo` | no `sudo` |

On Debian/Ubuntu: `sudo apt install python3 python3-venv`. On macOS: `brew install python@3.13`.

## Install or update


::::{tab-set}
:sync-group: os

:::{tab-item} Windows
:sync: windows

In **PowerShell**:

```powershell
& ([scriptblock]::Create((irm "https://raw.githubusercontent.com/HaianCao/CodexApter/main/scripts/install.ps1")))
```

:::

:::{tab-item} Linux / macOS
:sync: unix

In a terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/HaianCao/CodexApter/main/scripts/install.sh | bash
```

:::
::::

Run the **same command again to update**. Your providers and API keys are kept. The new version is prepared and checked before it is switched on, so a failed download leaves the current version working.

The installer also installs a pinned [Protoverta](https://haiancao.github.io/Protoverta/) gateway release and verifies its SHA-256 before installing it.

After installing, **open a new terminal** and run `codex-ca`.

### Updates

When you start `codex-ca` in a terminal, it asks GitHub for the newest release. If there is one, you choose:

1. **Update now** runs that release's installer, then starts the new version.
2. **Not now** continues with the current version and asks again next time.
3. **Skip this version** stays quiet until a newer one appears.

If an update fails, the current version keeps working. Without a connection the check gives up within two seconds and is not repeated for an hour. Commands used in scripts, such as `codex-ca exec`, never ask. Set `CODEX_CA_NO_UPDATE_CHECK=1` to turn the check off. The first release with this check is the one after 0.3.1; update to it with the command above.

## Installer options

::::{tab-set}
:sync-group: os

:::{tab-item} Windows
:sync: windows

Download `scripts/install.ps1` and pass options to it, for example `.\install.ps1 -NonInteractive`.

| Option | Effect |
|---|---|
| `-NonInteractive` | Never prompt; use defaults. |
| `-SkipCodexInstall` | Do not install the official Codex CLI. |
| `-NoPathChanges` | Do not edit your user `PATH`. |
| `-ProtovertaWheel PATH` | Install a local Protoverta wheel instead of the pinned release (testing only). |
| `-SourceBranch NAME` | Install from another branch (default `main`). |

:::

:::{tab-item} Linux / macOS
:sync: unix

Pass options after `bash -s --`:

```bash
curl -fsSL https://raw.githubusercontent.com/HaianCao/CodexApter/main/scripts/install.sh | bash -s -- --non-interactive
```

| Option | Effect |
|---|---|
| `--non-interactive` | Never prompt; use defaults. |
| `--skip-cli-install` | Do not install the official Codex CLI. |
| `--no-path-changes` | Do not add `~/.local/bin` to your shell profile. |
| `--protoverta-wheel PATH` | Install a local Protoverta wheel instead of the pinned release (testing only). |
| `--source-branch NAME` | Install from another branch (default `main`). |

:::
::::

## Where things are stored

| What | Windows | Linux / macOS |
|---|---|---|
| Program | `%LOCALAPPDATA%\codexapter` | `~/.local/share/codex-ca` and `~/.local/bin/codex-ca` |
| Settings (`config.toml`) | `%APPDATA%\codexapter` | `~/.config/codexapter` |
| API keys (`.env`) | next to `config.toml` | next to `config.toml` |
| Model cache, `retry.log` | `%LOCALAPPDATA%\codexapter` | `~/.cache/codexapter` |

On Linux and macOS, `$XDG_DATA_HOME`, `$XDG_CONFIG_HOME` and `$XDG_CACHE_HOME` are respected. You can move individual files with environment variables; see [Configuration file](config-file.md).

## Uninstall

::::{tab-set}
:sync-group: os

:::{tab-item} Windows
:sync: windows

```powershell
& ([scriptblock]::Create((irm "https://raw.githubusercontent.com/HaianCao/CodexApter/main/scripts/uninstall.ps1")))
```

It removes CodexApter and its `PATH` entries, **not** the official Codex CLI. Separate prompts let you reset CodexApter's environment variables and delete your settings, keys and cache (type `DELETE`). Nothing is deleted unless you confirm it. Options: `-ResetEnvironment`, `-DeleteData`, `-NonInteractive`, `-NoPathChanges`.

:::

:::{tab-item} Linux / macOS
:sync: unix

```bash
curl -fsSL https://raw.githubusercontent.com/HaianCao/CodexApter/main/scripts/uninstall.sh | bash
```

It removes `codex-ca`, its program files and the `PATH` lines the installer added, **not** the official Codex CLI. Settings, keys and cache are kept; to delete them too:

```bash
curl -fsSL https://raw.githubusercontent.com/HaianCao/CodexApter/main/scripts/uninstall.sh | bash -s -- --delete-data
```

:::
::::

Custom paths set through environment variables are never deleted.
