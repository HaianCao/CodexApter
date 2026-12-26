# Contributing to CodexApter

Thanks for helping. CodexApter starts Codex CLI with the provider you choose,
directly or through the [Protoverta](https://github.com/HaianCao/Protoverta)
gateway.

## Development setup

Windows, Linux or macOS, with Python 3.11 or newer.

```powershell
python -m pip install -e ".[test]"
python -m pytest
python -m ruff check src tests scripts
python -m ruff format --check src tests scripts
python -m mypy
```

Gateway tests need the pinned Protoverta release:
`python -m pip install -e ".[test,gateway]"`.

Documentation is built with Sphinx; warnings are errors:

```powershell
python -m pip install -r docs/requirements.txt
python -m sphinx -W -b html docs docs/_build/html
```

## Pull requests

- Add tests for new behaviour. Tests must not call real providers or read your
  real configuration; redirect `APPDATA` and `LOCALAPPDATA` for installer
  checks.
- Never commit API keys or `.env` files.
- Fourteen modules are shared verbatim with the other launcher (CodexApter and
  ClaudApter). Change both copies together; Protoverta's
  `scripts/check_launcher_sync.py` checks them.
- Protocol conversion belongs in Protoverta, not in the launcher.
- Update `CHANGELOG.md` under "Unreleased", and the same page in the
  documentation of both launchers.
- How the installer works and which CLI versions are supported:
  [Development](docs/development.md).
