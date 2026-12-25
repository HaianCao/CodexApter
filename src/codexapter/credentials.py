"""API keys, kept in a ``.env`` file next to ``config.toml``."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .config import Config, Provider, config_path
from .errors import CredentialError
from .settings_store import atomic_bytes

_ENTRY = re.compile(r"(?:export\s+)?([^\s=#][^=]*?)\s*=\s*(.*)")


def env_file_path(config: Config | None = None) -> Path:
    configured = config.env_file if config else None
    override = os.environ.get("CODEX_CA_ENV_FILE")
    if override:
        return Path(override).expanduser()
    if configured:
        return configured.expanduser()
    stable_config_path = config.path if config and config.path else config_path()
    return stable_config_path.expanduser().parent / ".env"


def resolve_token(config: Config, provider: Provider, *, required: bool = True) -> str | None:
    if not provider.auth_secret_ref:
        return None
    reference = config.secrets.get(provider.auth_secret_ref)
    if not reference or not reference.env_var:
        raise CredentialError(f"Provider '{provider.id}' has an invalid secret reference.")
    # A key saved through setup must win over a stale shell/system variable of
    # the same name; the environment remains the fallback, as in ClaudApter.
    value = _read_dotenv(env_file_path(config)).get(reference.env_var) or os.environ.get(reference.env_var)
    if not value and required:
        raise CredentialError(f"Missing credential '{reference.env_var}' for provider '{provider.id}'.")
    return value


def _lines(path: Path) -> list[str]:
    try:
        # Editors on Windows may put a byte order mark in front.
        return path.read_text(encoding="utf-8-sig").rstrip("\n").split("\n")
    except FileNotFoundError:
        return []
    except UnicodeError as exc:
        raise CredentialError(f"The API key file is not UTF-8 text: {path}. Save it as UTF-8 in your editor.") from exc
    except OSError as exc:
        raise CredentialError(f"Cannot read the API key file {path}: {exc.strerror}.") from exc


def _entry(line: str) -> tuple[str, str] | None:
    """The name and value on this line; None for comments and anything else."""
    found = _ENTRY.fullmatch(line.strip())
    if found is None:
        return None
    name, value = found.groups()
    if value.startswith('"'):
        try:
            decoded = json.loads(value)
        except json.JSONDecodeError:
            return name, value
        return name, decoded if isinstance(decoded, str) else value
    if len(value) >= 2 and value[0] == value[-1] == "'":
        value = value[1:-1]
    return name, value


def _read_dotenv(path: Path) -> dict[str, str]:
    return dict(entry for line in _lines(path) if (entry := _entry(line)) is not None)


def _replace_entry(path: Path, env_var: str, new: list[str]) -> list[str]:
    """The file's lines with ``new`` in place of this key; comments and other keys stay as they are."""
    lines = _lines(path)
    places = [index for index, line in enumerate(lines) if (_entry(line) or ("",))[0] == env_var]
    first = places[0] if places else len(lines)
    kept = [line for index, line in enumerate(lines) if index not in places]
    return [*kept[:first], *new, *kept[first:]]


def _write(path: Path, lines: list[str]) -> None:
    atomic_bytes(path, "".join(f"{line}\n" for line in lines).encode("utf-8"))


def store_token(env_var: str, token: str, path: Path | None = None, *, config: Config | None = None) -> None:
    """Store a token in the adapter .env file beside the config, never in TOML or logs."""
    if not token:
        return
    if "\n" in token or "\r" in token or "\0" in token:
        raise CredentialError("API key must be a single line.")
    target = path or env_file_path(config)
    _write(target, _replace_entry(target, env_var, [f"{env_var}={json.dumps(token, ensure_ascii=False)}"]))
    os.environ[env_var] = token


def remove_token(env_var: str, path: Path | None = None, *, config: Config | None = None) -> None:
    """Remove one API key from the configured dotenv file and current process."""
    target = path or env_file_path(config)
    if target.exists():
        lines = _replace_entry(target, env_var, [])
        if any(line.strip() for line in lines):
            _write(target, lines)
        else:
            target.unlink()
    os.environ.pop(env_var, None)
