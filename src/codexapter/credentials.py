"""API keys, kept in a ``.env`` file next to ``config.toml``."""

from __future__ import annotations

import os
from pathlib import Path

from .config import Config, Provider, config_path
from .errors import CredentialError
from .key_file import checked_key, delete_keys, read_keys, save_key
from .settings_store import user_path


def env_file_path(config: Config | None = None) -> Path:
    configured = config.env_file if config else None
    override = os.environ.get("CODEX_CA_ENV_FILE")
    if override:
        return user_path(override)
    if configured:
        return user_path(configured)
    stable_config_path = config.path if config and config.path else config_path()
    return user_path(stable_config_path).parent / ".env"


def resolve_token(config: Config, provider: Provider, *, required: bool = True) -> str | None:
    if not provider.auth_secret_ref:
        return None
    reference = config.secrets.get(provider.auth_secret_ref)
    if not reference or not reference.env_var:
        raise CredentialError(f"Provider '{provider.id}' has an invalid secret reference.")
    # A key saved through setup must win over a stale shell/system variable of
    # the same name; the environment remains the fallback, as in ClaudApter.
    value = read_keys(env_file_path(config)).get(reference.env_var) or os.environ.get(reference.env_var)
    if not value and required:
        raise CredentialError(
            f"No API key is saved for {provider.display_name}. Run codex-ca setup and paste it, "
            f"or set the environment variable {reference.env_var}."
        )
    return checked_key(value) if value else value


def store_token(env_var: str, token: str, path: Path | None = None, *, config: Config | None = None) -> None:
    """Store a token in the adapter .env file beside the config, never in TOML or logs."""
    if not token:
        return
    token = checked_key(token)
    save_key(path or env_file_path(config), env_var, token)
    os.environ[env_var] = token


def remove_token(env_var: str, path: Path | None = None, *, config: Config | None = None) -> None:
    """Remove one API key from the configured dotenv file and current process."""
    delete_keys(path or env_file_path(config), {env_var})
    os.environ.pop(env_var, None)
