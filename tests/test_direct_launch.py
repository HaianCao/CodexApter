"""A direct launch from start to end: the settings, the retry relay and the command that starts Codex."""

import json
import subprocess
import urllib.request
from unittest.mock import patch

import pytest
from test_retry_relay import OK_STREAM, Upstream

from codexapter import launcher
from codexapter.config import Config, Provider, SecretReference
from codexapter.errors import LaunchError

BUSY = (503, "application/json", b'{"error":{"message":"overloaded"}}')


@pytest.fixture
def start(tmp_path, monkeypatch):
    """Launch with a stand-in for the CLI that sends one request to the address it was given."""
    monkeypatch.setenv("CODEX_CA_CACHE", str(tmp_path / "cache" / "models.json"))
    monkeypatch.setenv("DEMO_TOKEN", "fixture")
    seen = {}

    def run(upstream, *, retry=None, answer=7):
        provider = Provider("demo", "Demo", upstream.url, auth_secret_ref="demo")
        config = Config(
            providers={"demo": provider},
            secrets={"demo": SecretReference("demo", env_var="DEMO_TOKEN")},
            path=tmp_path / "config.toml",
            retry={"delay_seconds": 0, "jitter": 0} if retry is None else retry,
        )

        def cli(argv, **options):
            if "--version" in argv:
                return subprocess.CompletedProcess(argv, 0, stdout="codex-cli 0.166.0", stderr="")
            seen.update(argv=argv, env=options["env"])
            if isinstance(answer, Exception):
                raise answer
            seen["base"] = base = next(json.loads(item.partition("=")[2]) for item in argv if ".base_url=" in item)
            request = urllib.request.Request(base + "/responses", b'{"model":"m","stream":true}', method="POST")
            request.add_header("Authorization", "Bearer fixture")
            with urllib.request.urlopen(request, timeout=10) as response:
                seen["answer"] = response.read()
            return subprocess.CompletedProcess(argv, answer)

        with (
            patch("codexapter.command.shutil.which", return_value="codex.exe"),
            patch.object(launcher.subprocess, "run", side_effect=cli),
        ):
            return launcher.launch(config, provider, "m", "medium", [])

    return run, seen


def test_a_direct_launch_retries_and_returns_the_exit_code(start, tmp_path, capsys):
    run, seen = start
    upstream = Upstream(BUSY, (200, "text/event-stream", OK_STREAM))
    try:
        assert run(upstream) == 7
    finally:
        upstream.close()
    assert seen["answer"].replace(b": keepalive\n\n", b"") == OK_STREAM
    assert len(upstream.requests) == 2
    assert not seen["base"].startswith(upstream.url)
    assert "HTTP 503" in (tmp_path / "cache" / "retry.log").read_text(encoding="utf-8")


def test_without_retries_the_cli_talks_to_the_provider_itself(start, tmp_path):
    run, seen = start
    upstream = Upstream((200, "text/event-stream", OK_STREAM))
    try:
        assert run(upstream, retry={"max_retries": 0}) == 7
    finally:
        upstream.close()
    assert upstream.url.startswith(seen["base"]) or seen["base"].startswith(upstream.url)
    assert not (tmp_path / "cache" / "retry.log").exists()


def test_a_cli_that_cannot_be_started_is_reported(start):
    run, _ = start
    upstream = Upstream((200, "text/event-stream", OK_STREAM))
    try:
        with pytest.raises(LaunchError, match="Could not start Codex"):
            run(upstream, answer=PermissionError("denied"))
    finally:
        upstream.close()
