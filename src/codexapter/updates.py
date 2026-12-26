"""Offer a newer release when the launcher starts.

Only copies made by the project's installer are updated: they live in
``<root>/environments/<id>``, with the active id in ``<root>/current.txt``.
Nothing about the user is sent, and no failure here may stop a launch.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener

from . import __version__

CHECK_SECONDS = 2.0
RETRY_AFTER = 3600.0
MAX_SCRIPT_BYTES = 1_000_000


@dataclass(frozen=True)
class App:
    """What differs between the launchers."""

    name: str  # Also the GitHub repository name.
    command: str
    opt_out: str  # Environment variable that turns the check off.
    skip_cli_option: str  # install.ps1 switch that leaves the official CLI alone.


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args):
        return None


def _number(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def install_root() -> Path | None:
    """The installer's folder when this process runs its active environment."""
    prefix = Path(sys.prefix)
    root = prefix.parent.parent
    if prefix.parent.name != "environments" or _active(root) != prefix.name:
        return None
    return root


def _active(root: Path) -> str:
    try:
        name = (root / "current.txt").read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        return ""
    return name if re.fullmatch(r"[0-9a-f]{32}", name) else ""


def latest_version(app: App) -> str | None:
    """Read the newest release from GitHub's redirect, which has no API quota."""
    url = f"https://github.com/HaianCao/{app.name}/releases/latest"
    request = Request(url, method="HEAD", headers={"User-Agent": f"{app.name}/{__version__}"})
    try:
        with build_opener(_NoRedirect).open(request, timeout=CHECK_SECONDS):
            return None
    except HTTPError as exc:
        with exc:
            target = exc.headers.get("Location", "") if exc.code in {301, 302, 303, 307, 308} else ""
    except Exception:  # noqa: BLE001 - offline, proxy, TLS: a check never stops a launch.
        return None
    match = re.fullmatch(rf"https://github\.com/HaianCao/{app.name}/releases/tag/v(\d+\.\d+\.\d+)", target)
    return match[1] if match else None


def _within_deadline(app: App) -> str | None:
    # A name lookup ignores socket timeouts, so the wait itself is bounded.
    found: list[str | None] = []
    worker = threading.Thread(target=lambda: found.append(latest_version(app)), daemon=True)
    worker.start()
    worker.join(CHECK_SECONDS)
    return found[0] if found else None


def _read_state(path: Path) -> dict:
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    return state if isinstance(state, dict) else {}


def _write_state(path: Path, state: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state), encoding="utf-8")
    except OSError:
        pass  # The question is only asked again next time.


def newer_version(app: App, state_file: Path) -> str | None:
    """The release to offer, or None. A failed check is not repeated for an hour."""
    state = _read_state(state_file)
    failed = state.get("failed_at")
    if isinstance(failed, int | float) and 0 <= time.time() - failed < RETRY_AFTER:
        return None
    version = _within_deadline(app)
    if version is None:
        _write_state(state_file, {**state, "failed_at": time.time()})
        return None
    if "failed_at" in state:
        _write_state(state_file, {key: value for key, value in state.items() if key != "failed_at"})
    if _number(version) <= _number(__version__) or version == state.get("skipped"):
        return None
    return version


def _say(text: str) -> None:
    print(text, file=sys.stderr, flush=True)


def _ask(app: App, version: str) -> str:
    _say(
        f"\n{app.name} {version} is available (you have {__version__}).\n"
        f"What is new: https://github.com/HaianCao/{app.name}/releases/tag/v{version}\n"
        "  1. Update now\n"
        "  2. Not now\n"
        "  3. Skip this version"
    )
    while True:
        print("Choose 1, 2 or 3 [2]: ", end="", file=sys.stderr, flush=True)
        line = sys.stdin.readline()
        answer = line.strip()
        if not line or answer in {"", "2"}:
            return "later"
        if answer in {"1", "3"}:
            return "update" if answer == "1" else "skip"


def _powershell() -> str:
    """The system's own copy: a bare name would first be looked up in the current folder."""
    folder = Path(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0")
    return str(folder / "powershell.exe")


def _download_installer(app: App, version: str, folder: Path) -> list[str]:
    script = "install.ps1" if os.name == "nt" else "install.sh"
    url = f"https://raw.githubusercontent.com/HaianCao/{app.name}/v{version}/scripts/{script}"
    request = Request(url, headers={"User-Agent": f"{app.name}/{__version__}"})
    with build_opener(_NoRedirect).open(request, timeout=30) as response:
        content = response.read(MAX_SCRIPT_BYTES + 1)
    if len(content) > MAX_SCRIPT_BYTES:
        raise OSError("the installer is larger than expected")
    path = folder / script
    path.write_bytes(content)
    # The command is already on PATH and the official CLI updates itself.
    if os.name == "nt":
        options = ["-NonInteractive", "-NoPathChanges", app.skip_cli_option]
        return [_powershell(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(path), *options]
    return ["bash", str(path), "--non-interactive", "--no-path-changes", "--skip-cli-install"]


def install(app: App, version: str, root: Path) -> Path | None:
    """Run that release's own installer. Returns the new Python, or None on failure."""
    before = _active(root)
    try:
        with tempfile.TemporaryDirectory(prefix="update-", ignore_cleanup_errors=True) as folder:
            command = _download_installer(app, version, Path(folder))
            _say(f"Updating to {version}. This takes about a minute.")
            done = subprocess.run(
                command,
                cwd=folder,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
    except (OSError, HTTPException) as exc:
        _say(f"The update could not be downloaded or started: {exc}")
        return None
    after = _active(root)
    python = root / "environments" / after / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if done.returncode == 0 and after not in {"", before} and python.is_file():
        return python
    _say("\n".join((done.stdout or "").splitlines()[-15:]))
    return None


def offer_update(app: App, cache_folder: Path, argv: list[str], *, ask: bool) -> int | None:
    """Offer a newer release. Returns an exit code when the new version ran instead."""
    if os.environ.get(app.opt_out) or not sys.stderr or not sys.stderr.isatty():
        return None
    root = install_root()
    if root is None:
        return None
    state_file = cache_folder / "update.json"
    version = newer_version(app, state_file)
    if version is None:
        return None
    if not ask or not sys.stdin or not sys.stdin.isatty():
        _say(f"{app.name} {version} is available. Run {app.command} to update.")
        return None
    answer = _ask(app, version)
    if answer == "skip":
        _write_state(state_file, {"skipped": version})
    if answer != "update":
        return None
    python = install(app, version, root)
    if python is None:
        _say(f"The update did not finish. Continuing with {app.name} {__version__}.")
        return None
    _say(f"{app.name} {version} is installed.\n")
    # Ask only once, even if the new copy reports an unexpected version.
    env = {**os.environ, app.opt_out: "1"}
    return subprocess.run([str(python), "-I", "-m", f"{__package__}.cli", *argv], env=env, check=False).returncode
