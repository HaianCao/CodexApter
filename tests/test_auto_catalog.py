"""Codex learns about the provider's model without the user writing a catalog."""

import json
import sys

import pytest

from codexapter import auto_catalog
from codexapter.model_catalog import load_catalog, validate_native_entry

PROMPT = "You are a coding agent. " + "x" * 50
FAKE_CODEX = """
import json, re, sys, urllib.request, urllib.error
base = re.search(r'base_url="([^"]+)"', " ".join(sys.argv)).group(1)
body = {"model": "m", "input": [{"role": "developer", "content": [{"type": "input_text", "text": %r}]}]}
try:
    urllib.request.urlopen(urllib.request.Request(base + "/responses", json.dumps(body).encode()))
except urllib.error.HTTPError:
    pass
"""


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(auto_catalog, "cache_path", lambda: tmp_path / "cache.json")
    monkeypatch.setattr(auto_catalog, "detect_version", lambda _: (0, 180, 0))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("CODEX_CA_AUTO_CATALOG", raising=False)
    return tmp_path


def fake_codex(folder, text=PROMPT):
    script = folder / "codex.py"
    script.write_text(FAKE_CODEX % text, encoding="utf-8")
    return [sys.executable, str(script)]


def test_catalog_uses_the_installed_codex_instructions_and_asks_once(folder, monkeypatch):
    path = auto_catalog.automatic_catalog(fake_codex(folder), {"vendor/m": 200000, "vendor/child": None}, "low")
    _, entry = load_catalog(str(path), "vendor/m")
    validate_native_entry(entry)
    assert entry["base_instructions"] == auto_catalog.adapt_to_system(PROMPT) and entry["context_window"] == 200000
    assert load_catalog(str(path), "vendor/child")[1]["context_window"] == 272000
    monkeypatch.setattr(auto_catalog, "_probe", lambda _: pytest.fail("asked twice"))
    assert auto_catalog.automatic_catalog(["codex"], {"vendor/m": 200000, "vendor/child": None}, "low") == path


@pytest.mark.parametrize("effort,default", [("low", "low"), ("xhigh", "xhigh"), ("default", "medium")])
def test_the_requested_effort_is_supported(effort, default):
    entry = auto_catalog.model_entry("m", PROMPT, None, effort)
    validate_native_entry(entry)
    assert entry["default_reasoning_level"] == default


def test_codex_is_left_unchanged_when_the_catalog_cannot_or_must_not_be_written(folder, monkeypatch):
    windows = {"m": None}
    assert auto_catalog.automatic_catalog([str(folder / "missing")], windows, "low") is None
    assert auto_catalog.automatic_catalog(fake_codex(folder, "Something else"), windows, "low") is None
    command = fake_codex(folder)
    monkeypatch.setenv("CODEX_CA_AUTO_CATALOG", "0")
    assert auto_catalog.automatic_catalog(command, windows, "low") is None
    monkeypatch.delenv("CODEX_CA_AUTO_CATALOG")
    (folder / "home").mkdir()
    (folder / "home" / "config.toml").write_text('model_catalog_json = "mine.json"\n', encoding="utf-8")
    assert auto_catalog.automatic_catalog(command, windows, "low") is None
    (folder / "home" / "config.toml").unlink()
    monkeypatch.setattr(auto_catalog, "detect_version", lambda _: (0, 165, 0))
    assert auto_catalog.automatic_catalog(command, windows, "low") is None


def test_only_the_leading_instructions_are_taken():
    message = {"role": "developer", "content": [{"type": "input_text", "text": "Sandbox rules"}]}
    assert auto_catalog._instructions({"input": [message]}) is None
    assert auto_catalog._instructions({"instructions": PROMPT, "input": []}) == PROMPT
    assert auto_catalog._instructions([]) is None


def test_catalog_file_is_plain_json(folder):
    path = auto_catalog.automatic_catalog(fake_codex(folder), {"m": None}, "low")
    assert [entry["slug"] for entry in json.loads(path.read_text(encoding="utf-8"))["models"]] == ["m"]


def test_only_windows_replaces_the_advice_that_cannot_work_there():
    advice = "- Use the `apply_patch` tool to edit files (NEVER try `applypatch`): {...}"
    text = f"You are Codex.\n\n- First.\n{advice}\n- Last."
    assert auto_catalog.adapt_to_system(text, windows=False) == text
    adapted = auto_catalog.adapt_to_system(text, windows=True)
    assert advice not in adapted and "- First.\n- Do not use `apply_patch`" in adapted and adapted.endswith("\n- Last.")
    assert "Set-Content" in auto_catalog.adapt_to_system("You are Codex.", windows=True)
