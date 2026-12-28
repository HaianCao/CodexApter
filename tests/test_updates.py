"""The update offer: when it asks, what it runs, and that it never blocks a launch."""

import io
import json
import os
import subprocess
import threading
import time
from http.client import IncompleteRead
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from codexapter import updates

APP = updates.App("DemoApter", "demo-ca", "DEMO_NO_UPDATE_CHECK", "-SkipDemoInstall")
OLD, NEW = "a" * 32, "b" * 32


class Terminal(io.StringIO):
    def isatty(self):
        return True


@pytest.fixture
def installed(tmp_path, monkeypatch):
    """An installed copy at 1.0.0 in a terminal, with 1.1.0 published."""
    root = tmp_path / "demo-ca"
    for name in (OLD, NEW):
        python = root / "environments" / name / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        python.parent.mkdir(parents=True)
        python.touch()
    (root / "current.txt").write_text(OLD + "\n", encoding="utf-8")
    monkeypatch.delenv(APP.opt_out, raising=False)
    # Not the real sys: pytest replaces its streams between fixture and test.
    fake = SimpleNamespace(prefix=str(root / "environments" / OLD), stdin=Terminal(), stderr=Terminal())
    monkeypatch.setattr(updates, "sys", fake)
    monkeypatch.setattr(updates, "__version__", "1.0.0")
    monkeypatch.setattr(updates, "latest_version", lambda app: "1.1.0")
    return root


def answer(monkeypatch, text):
    monkeypatch.setattr(updates.sys, "stdin", Terminal(text))


def offer(tmp_path, **options):
    return updates.offer_update(APP, tmp_path / "cache", ["run"], **{"ask": True, **options})


@pytest.mark.parametrize("text", ["\n", "2\n", "", "what\n2\n"])
def test_not_now_continues_and_asks_again_next_time(installed, tmp_path, monkeypatch, text):
    for _ in range(2):
        answer(monkeypatch, text)
        updates.sys.stderr = Terminal()
        assert offer(tmp_path) is None
        assert "DemoApter 1.1.0 is available (you have 1.0.0)" in updates.sys.stderr.getvalue()


def test_a_skipped_version_stays_quiet_until_a_newer_one(installed, tmp_path, monkeypatch):
    answer(monkeypatch, "3\n")
    assert offer(tmp_path) is None
    updates.sys.stderr = Terminal()
    assert offer(tmp_path) is None
    assert not updates.sys.stderr.getvalue()
    monkeypatch.setattr(updates, "latest_version", lambda app: "1.10.0")
    answer(monkeypatch, "\n")
    offer(tmp_path)
    assert "1.10.0 is available" in updates.sys.stderr.getvalue()


def test_update_runs_the_new_copy_with_the_same_arguments(installed, tmp_path, monkeypatch):
    calls = []

    def run(command, **options):
        calls.append((command, options))
        if len(calls) == 1:
            (installed / "current.txt").write_text(NEW, encoding="utf-8")
        return subprocess.CompletedProcess(command, 0 if len(calls) == 1 else 7)

    monkeypatch.setattr(updates, "_download_installer", lambda app, version, folder: ["installer", version])
    monkeypatch.setattr(updates.subprocess, "run", run)
    answer(monkeypatch, "1\n")
    assert offer(tmp_path) == 7
    assert calls[0][0] == ["installer", "1.1.0"]
    command, options = calls[1]
    assert NEW in command[0] and command[1:] == ["-I", "-m", "codexapter.cli", "run"]
    assert options["env"][APP.opt_out] == "1"


@pytest.mark.parametrize("problem", ["exit_code", "not_switched", "offline", "cut_off"])
def test_a_failed_update_keeps_the_current_copy(installed, tmp_path, monkeypatch, problem):
    def download(app, version, folder):
        if problem == "offline":
            raise OSError("no network")
        if problem == "cut_off":
            raise IncompleteRead(b"#")
        return ["installer"]

    monkeypatch.setattr(updates, "_download_installer", download)
    monkeypatch.setattr(
        updates.subprocess,
        "run",
        lambda command, **options: subprocess.CompletedProcess(command, int(problem == "exit_code")),
    )
    answer(monkeypatch, "1\n")
    assert offer(tmp_path) is None
    assert "Continuing with DemoApter 1.0.0" in updates.sys.stderr.getvalue()


def test_scripts_are_never_asked(installed, tmp_path, monkeypatch):
    answer(monkeypatch, "1\n")
    assert offer(tmp_path, ask=False) is None
    assert updates.sys.stderr.getvalue().startswith("DemoApter 1.1.0 is available. Run demo-ca")
    monkeypatch.setattr(updates.sys, "stdin", io.StringIO("1\n"))
    assert offer(tmp_path) is None


@pytest.mark.parametrize("reason", ["opt_out", "piped", "not_installed", "current", "older"])
def test_no_offer(installed, tmp_path, monkeypatch, reason):
    if reason == "opt_out":
        monkeypatch.setenv(APP.opt_out, "1")
    elif reason == "piped":
        monkeypatch.setattr(updates.sys, "stderr", io.StringIO())
    elif reason == "not_installed":
        monkeypatch.setattr(updates.sys, "prefix", str(tmp_path / "venv"))
    else:
        monkeypatch.setattr(updates, "latest_version", lambda app: "1.0.0" if reason == "current" else "0.9.9")
    answer(monkeypatch, "1\n")
    assert offer(tmp_path) is None
    assert updates.sys.stderr.getvalue() == ""


def test_a_failed_check_is_fast_and_not_repeated_for_an_hour(installed, tmp_path, monkeypatch):
    calls = []

    def slow(app):
        calls.append(app)
        time.sleep(1)

    monkeypatch.setattr(updates, "CHECK_SECONDS", 0.05)
    monkeypatch.setattr(updates, "latest_version", slow)
    started = time.monotonic()
    assert offer(tmp_path) is None and offer(tmp_path) is None
    assert time.monotonic() - started < 0.9 and len(calls) == 1
    state = tmp_path / "cache" / "update.json"
    state.write_text(json.dumps({"failed_at": time.time() - updates.RETRY_AFTER - 1}), encoding="utf-8")
    offer(tmp_path)
    assert len(calls) == 2


@pytest.mark.parametrize("content", ["", "[]", "{", '{"failed_at": "x", "skipped": 3}'])
def test_a_damaged_state_file_is_ignored(installed, tmp_path, monkeypatch, content):
    state = tmp_path / "cache" / "update.json"
    state.parent.mkdir()
    state.write_text(content, encoding="utf-8")
    assert updates.newer_version(APP, state) == "1.1.0"


@pytest.mark.parametrize(
    ("status", "location", "expected"),
    [
        (302, "https://github.com/HaianCao/DemoApter/releases/tag/v1.2.3", "1.2.3"),
        (302, "https://github.com/HaianCao/DemoApter/releases", None),
        (302, "https://github.com/HaianCao/DemoApter/releases/tag/v1.2.3-rc1", None),
        (302, "https://evil.example/HaianCao/DemoApter/releases/tag/v1.2.3", None),
        (200, "", None),
        (503, "", None),
    ],
)
def test_the_version_comes_only_from_the_expected_redirect(monkeypatch, status, location, expected):
    seen = {}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def do_HEAD(self):
            seen.update(self.headers)
            self.send_response(status)
            if location:
                self.send_header("Location", location)
            self.end_headers()

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    real = updates.Request
    monkeypatch.setattr(
        updates, "Request", lambda url, **options: real(f"http://127.0.0.1:{server.server_port}/", **options)
    )
    try:
        assert updates.latest_version(APP) == expected
    finally:
        server.shutdown()
        server.server_close()
    assert seen["User-Agent"] == f"DemoApter/{updates.__version__}"


class _Response:
    def __init__(self, content):
        self.content = content

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self, size):
        return self.content[:size]


@pytest.mark.parametrize("system", ["nt", "posix"])
def test_the_installer_of_the_release_itself_is_downloaded(tmp_path, monkeypatch, system):
    asked = []

    class Opener:
        def open(self, request, timeout):
            asked.append(request.full_url)
            return _Response(b"script")

    monkeypatch.setattr(updates, "build_opener", lambda *_: Opener())
    # Only this module sees the other system; pathlib would refuse to work.
    monkeypatch.setattr(updates, "os", SimpleNamespace(name=system, environ={"SystemRoot": str(tmp_path)}))
    command = updates._download_installer(APP, "1.2.3", tmp_path)
    script = "install.ps1" if system == "nt" else "install.sh"
    assert asked == [f"https://raw.githubusercontent.com/HaianCao/DemoApter/v1.2.3/scripts/{script}"]
    assert (tmp_path / script).read_bytes() == b"script"
    assert str(tmp_path / script) in command
    assert command[0].endswith("powershell.exe" if system == "nt" else "bash")
    assert {"-NoPathChanges", "--no-path-changes"} & set(command)


def test_an_oversized_installer_is_refused(tmp_path, monkeypatch):
    class Opener:
        def open(self, request, timeout):
            return _Response(b"x" * (updates.MAX_SCRIPT_BYTES + 1))

    monkeypatch.setattr(updates, "build_opener", lambda *_: Opener())
    with pytest.raises(OSError, match="larger than expected"):
        updates._download_installer(APP, "1.2.3", tmp_path)
    assert not list(tmp_path.iterdir())
