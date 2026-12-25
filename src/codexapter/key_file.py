"""The ``.env`` file with the API keys, which people also edit by hand."""

from __future__ import annotations

import json
import re
from collections.abc import Collection
from pathlib import Path

from .errors import ConfigError
from .settings_store import atomic_bytes

_ENTRY = re.compile(r"(?:export\s+)?([^\s=#][^=]*?)\s*=\s*(.*)")


def _lines(path: Path) -> list[str]:
    try:
        # Editors on Windows may put a byte order mark in front.
        return path.read_text(encoding="utf-8-sig").rstrip("\n").split("\n")
    except FileNotFoundError:
        return []
    except UnicodeError as exc:
        raise ConfigError(f"The API key file is not UTF-8 text: {path}. Save it as UTF-8 in your editor.") from exc
    except OSError as exc:
        raise ConfigError(f"Cannot read the API key file {path}: {exc.strerror}.") from exc


def _entry(line: str) -> tuple[str, str] | None:
    """The name and value on this line; None for comments and anything else."""
    found = _ENTRY.fullmatch(line.strip())
    if found is None:
        return None
    name, value = found.groups()
    if value.startswith('"'):
        try:
            decoded = json.loads(value)
        except ValueError:
            return name, value
        return name, decoded if isinstance(decoded, str) else value
    if len(value) >= 2 and value[0] == value[-1] == "'":
        value = value[1:-1]
    return name, value


def checked_key(value: object) -> str:
    """The key without surrounding spaces, if it can be sent in an HTTP header."""
    if not isinstance(value, str) or not value.strip() or any(ord(char) < 32 or ord(char) == 127 for char in value):
        raise ConfigError("API key cannot be empty or contain control characters.")
    if not value.strip().isascii():
        raise ConfigError("The API key contains a letter or quotation mark that keys never have. Copy it again.")
    return value.strip()


def read_keys(path: Path) -> dict[str, str]:
    return dict(entry for line in _lines(path) if (entry := _entry(line)) is not None)


def _write(path: Path, names: Collection[str], new: list[str]) -> None:
    """Put ``new`` in place of these keys; comments and other keys stay as they are."""
    lines = _lines(path)
    places = [index for index, line in enumerate(lines) if (_entry(line) or ("",))[0] in names]
    first = places[0] if places else len(lines)
    kept = [line for index, line in enumerate(lines) if index not in places]
    lines = [*kept[:first], *new, *kept[first:]]
    if any(line.strip() for line in lines):
        atomic_bytes(path, "".join(f"{line}\n" for line in lines).encode("utf-8"))
    else:
        path.unlink(missing_ok=True)


def save_key(path: Path, name: str, value: str, *, old_names: Collection[str] = ()) -> None:
    _write(path, {name, *old_names}, [f"{name}={json.dumps(value, ensure_ascii=False)}"])


def delete_keys(path: Path, names: Collection[str]) -> None:
    if path.exists():
        _write(path, names, [])
