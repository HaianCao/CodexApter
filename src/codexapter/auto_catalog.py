"""Describe the provider's model to Codex, which otherwise knows only its own.

For an unknown model Codex warns about missing metadata at every start and
refuses to start subagents. The entry written here repeats the neutral tool
profile Codex applies to unknown models and claims nothing about the provider's
model beyond the context window the provider reports.

Codex requires the entry to carry its base instructions but does not print the
ones it uses for unknown models. The installed Codex is therefore asked once per
version: it sends a request to a loopback server, with an empty home directory
and no credentials, and the text is cached. Any failure leaves Codex as it was.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from .config import cache_path
from .harness import _ESSENTIAL, describe, detect_version, schema_supported
from .provider_url import bypass_loopback_proxy

PROBE_SECONDS = 20
_PROBE_MODEL = "codexapter-probe"
_LIMIT = 1024 * 1024
# What Codex assumes for an unknown model. Without a window it never compacts.
_DEFAULT_WINDOW = 272_000
_EFFORTS = ("low", "medium", "high")
_PATCH_ADVICE = re.compile(r"^- Use the `apply_patch` tool to edit files.*$", re.MULTILINE)
# Codex offers unknown models apply_patch as a shell command. On Windows that is
# a batch file, which loses everything after the first line of the patch.
_WINDOWS_ADVICE = (
    "- Do not use `apply_patch`: on this Windows computer it cannot receive a patch of more than one line. "
    "Edit files with PowerShell. Write a whole file by piping a single-quoted here-string to "
    "`Set-Content -Encoding utf8 PATH`. Change part of a file with "
    "`(Get-Content -Raw -Encoding utf8 PATH).Replace('old', 'new') | Set-Content -Encoding utf8 -NoNewline PATH`, "
    "then check the result."
)


def _instructions(request: object) -> str | None:
    """The base instructions in a Codex request: a field, or the first developer message."""
    if not isinstance(request, dict):
        return None
    if isinstance(request.get("instructions"), str) and request["instructions"].strip():
        return request["instructions"]
    items = request.get("input")
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict) or item.get("role") != "developer" or not isinstance(item.get("content"), list):
            continue
        text = "".join(
            block["text"] for block in item["content"] if isinstance(block, dict) and isinstance(block.get("text"), str)
        )
        return text if text.startswith("You are ") else None
    return None


def _probe(prefix: list[str]) -> str | None:
    captured: list[bytes] = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            if 0 < length <= _LIMIT:
                captured.append(self.rfile.read(length))
            answer = b'{"error":{"type":"invalid_request_error","message":"probe finished"}}'
            self.send_response(400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(answer)))
            self.end_headers()
            self.wfile.write(answer)

        def log_message(self, format: str, *args: Any) -> None:
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            with tempfile.TemporaryDirectory(prefix="codex-ca-prompt-", ignore_cleanup_errors=True) as directory:
                env = {key: value for key, value in os.environ.items() if key.upper() in _ESSENTIAL}
                for key in ("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "CODEX_HOME"):
                    env[key] = directory
                env["CODEX_CA_PROBE_KEY"] = "unused"
                bypass_loopback_proxy(env)
                settings = (
                    'model_provider="probe"',
                    'model_providers.probe.name="probe"',
                    f'model_providers.probe.base_url="http://127.0.0.1:{server.server_port}/v1"',
                    'model_providers.probe.env_key="CODEX_CA_PROBE_KEY"',
                    'model_providers.probe.wire_api="responses"',
                    "model_providers.probe.request_max_retries=0",
                )
                arguments = [part for setting in settings for part in ("-c", setting)]
                subprocess.run(
                    [*prefix, *arguments, "-m", _PROBE_MODEL, "exec", "--skip-git-repo-check", "--ephemeral", "hi"],
                    env=env,
                    cwd=directory,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=PROBE_SECONDS,
                    check=False,
                )
        finally:
            server.shutdown()
    return _instructions(json.loads(captured[0])) if captured else None


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as target:
            target.write(text)
        os.replace(temporary, path)
    except OSError:
        Path(temporary).unlink(missing_ok=True)
        raise


def default_instructions(prefix: list[str], version: tuple[int, int, int], folder: Path) -> str | None:
    """Codex's own instructions for unknown models; probed once per Codex version."""
    cached = folder / f"instructions-{describe(version)}.txt"
    try:
        text = cached.read_text(encoding="utf-8")
        if text.strip():
            return text
    except (OSError, UnicodeError):
        pass
    found = _probe(prefix)
    if found:
        _write(cached, found)
    return found


def adapt_to_system(instructions: str, *, windows: bool = os.name == "nt") -> str:
    """Replace advice that cannot work on Windows; other systems keep Codex's text."""
    if not windows:
        return instructions
    text, replaced = _PATCH_ADVICE.subn(lambda _: _WINDOWS_ADVICE, instructions)
    return text if replaced else f"{instructions.rstrip()}\n\n{_WINDOWS_ADVICE}\n"


def model_entry(model: str, instructions: str, window: int | None, effort: str) -> dict[str, Any]:
    efforts = (*_EFFORTS, effort) if effort in ("minimal", "xhigh", "max") else _EFFORTS
    window = window or _DEFAULT_WINDOW
    return {
        "slug": model,
        "display_name": model,
        "description": "Model of the selected provider.",
        "default_reasoning_level": effort if effort in efforts else "medium",
        "supported_reasoning_levels": [{"effort": level, "description": level} for level in efforts],
        "shell_type": "unified_exec",
        "visibility": "list",
        "supported_in_api": True,
        "priority": 1,
        "support_verbosity": False,
        "truncation_policy": {"mode": "tokens", "limit": 10000},
        "experimental_supported_tools": [],
        "input_modalities": ["text", "image"],
        "supports_search_tool": False,
        "base_instructions": instructions,
        "context_window": window,
        "max_context_window": window,
    }


def _user_catalog() -> bool:
    """Whether the user's own Codex settings already name a catalog."""
    try:
        home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
        return (
            re.search(r"^\s*model_catalog_json\s*=", (home / "config.toml").read_text("utf-8"), re.MULTILINE)
            is not None
        )
    except (OSError, UnicodeError, RuntimeError):  # RuntimeError: no home directory.
        return False


def automatic_catalog(prefix: list[str], windows: dict[str, int | None], effort: str) -> Path | None:
    """Write the catalog for these models, or return None to leave Codex unchanged."""
    if os.environ.get("CODEX_CA_AUTO_CATALOG") == "0" or _user_catalog():
        return None
    version = detect_version(prefix)
    if not schema_supported(version):
        return None
    try:
        folder = cache_path().parent / "codex-models"
        instructions = default_instructions(prefix, version, folder)
        if not instructions:
            return None
        instructions = adapt_to_system(instructions)
        entries = [model_entry(model, instructions, window, effort) for model, window in windows.items()]
        text = json.dumps({"models": entries}, ensure_ascii=False)
        path = folder / f"models-{hashlib.sha256(text.encode()).hexdigest()[:16]}.json"
        if not path.is_file():
            _write(path, text)
        return path
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        return None
