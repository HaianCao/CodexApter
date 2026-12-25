<div align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/CodexApter_black.png">
    <img src="assets/CodexApter_white.png" width="224" alt="CodexApter logo">
  </picture>
  <p><strong>Use Codex with the model provider you choose.</strong></p>
  <p>Paste a base URL and an API key, pick a model, and run. CodexApter never modifies the official Codex CLI.</p>
  <p>
    <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/license-MIT-5a4fcf?style=flat-square"></a>
    <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab?style=flat-square&logo=python&logoColor=white">
    <img alt="Windows, Linux and macOS" src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-0078d4?style=flat-square">
    <a href="https://github.com/HaianCao/CodexApter/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/HaianCao/CodexApter/ci.yml?branch=main&style=flat-square&label=tests"></a>
    <a href="https://haiancao.github.io/CodexApter/"><img alt="Documentation" src="https://img.shields.io/badge/docs-online-5a4fcf?style=flat-square"></a>
  </p>
  <p><a href="https://haiancao.github.io/CodexApter/"><strong>Documentation</strong></a> &middot; <a href="https://haiancao.github.io/CodexApter/quickstart.html">Quick start</a> &middot; <a href="https://haiancao.github.io/CodexApter/setup-page.html">Setup page</a> &middot; <a href="https://haiancao.github.io/CodexApter/troubleshooting.html">Troubleshooting</a></p>
</div>

---

Codex speaks the Responses API. CodexApter connects it to any provider that offers Responses, Chat Completions or Anthropic Messages; other APIs are translated on your computer by the local [Protoverta](https://github.com/HaianCao/Protoverta) gateway. Keys stay on your computer.

## Install

**Windows** (PowerShell):

```powershell
& ([scriptblock]::Create((irm "https://raw.githubusercontent.com/HaianCao/CodexApter/main/scripts/install.ps1")))
```

**Linux / macOS**:

```bash
curl -fsSL https://raw.githubusercontent.com/HaianCao/CodexApter/main/scripts/install.sh | bash
```

Requires Python 3.11+ (Windows can install it for you). The official Codex CLI is installed if missing. No administrator rights or `sudo`.

## Update

`codex-ca` tells you at start when a new version is out and asks whether to update. You can also run the **same install command again**. Your providers and API keys are kept, and the new version is checked before it replaces the current one, so a failed update leaves `codex-ca` working.

## Uninstall

**Windows** (PowerShell):

```powershell
& ([scriptblock]::Create((irm "https://raw.githubusercontent.com/HaianCao/CodexApter/main/scripts/uninstall.ps1")))
```

**Linux / macOS**:

```bash
curl -fsSL https://raw.githubusercontent.com/HaianCao/CodexApter/main/scripts/uninstall.sh | bash
```

This removes CodexApter and its `PATH` entries, not the official Codex CLI. Your settings and keys are kept unless you choose to delete them (Windows asks; on Linux/macOS add `-s -- --delete-data` after `bash`). Options: [Installation](https://haiancao.github.io/CodexApter/install.html).

## Use

1. Open a **new** terminal and run `codex-ca`. The setup page opens in your browser.
2. Paste your provider's base URL and API key, and select **Save provider**. Base URLs of OpenAI, Anthropic, Google Gemini, DeepSeek, OpenRouter, NVIDIA NIM, Groq and others: [Providers](https://haiancao.github.io/CodexApter/providers.html).
3. Pick a model and select **Run Codex**.

<p align="center"><img src="docs/images/setup-page.png" width="640" alt="CodexApter setup page"></p>

Next time, `codex-ca` starts with your saved provider and model:

```bash
codex-ca                                # launch with saved defaults
codex-ca setup                          # change provider or model
codex-ca run -p PROVIDER -m MODEL_ID    # another provider/model for one run
codex-ca exec -p PROVIDER -m MODEL_ID -- "Explain this repository"
codex-ca providers list
codex-ca models list -p PROVIDER
```

## Documentation

| | |
|---|---|
| [Setup page](https://haiancao.github.io/CodexApter/setup-page.html) | Every field, model and effort |
| [Providers](https://haiancao.github.io/CodexApter/providers.html) | Base URLs of well-known providers, choosing a model |
| [Optional settings](https://haiancao.github.io/CodexApter/settings.html) | Everything under **More settings** |
| [Commands](https://haiancao.github.io/CodexApter/commands.html) | All `codex-ca` commands and `doctor` checks |
| [How it connects](https://haiancao.github.io/CodexApter/connections.html) | What setup does for you, what is adapted automatically |
| [Automatic retry](https://haiancao.github.io/CodexApter/retries.html) | What is retried and how to change it |
| [Configuration file](https://haiancao.github.io/CodexApter/config-file.html) | `config.toml`, API keys, environment variables |
| [Troubleshooting](https://haiancao.github.io/CodexApter/troubleshooting.html) | Common errors and fixes |
| [Privacy and security](https://haiancao.github.io/CodexApter/security.html) | Where keys live and what runs locally |

## For contributors

```bash
python -m pip install -e ".[test]"
python -m pytest
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [Advanced](https://haiancao.github.io/CodexApter/advanced.html#for-contributors).

## License

CodexApter is licensed under the [MIT License](LICENSE).
