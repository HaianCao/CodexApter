"""Catalog header contracts over real loopback HTTP, no provider credentials."""

import importlib
import json
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import pytest

PACKAGE = "codexapter"
catalog = importlib.import_module(PACKAGE + ".catalog")
configuration = importlib.import_module(PACKAGE + ".config")
CODEX = PACKAGE == "codexapter"
VERSION = "2023-06-01"


@contextmanager
def provider_server(protocol, auth, paginated):
    observed = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            headers = {name.lower(): value for name, value in self.headers.items()}
            observed.append((self.path, headers))
            valid = headers.get("anthropic-version") == (VERSION if protocol == "messages" else None)
            valid &= headers.get("authorization") == ("Bearer synthetic-key" if auth == "bearer" else None)
            valid &= headers.get("x-api-key") == ("synthetic-key" if auth == "api_key" else None)
            valid &= urlsplit(self.path).path == "/custom/v1/models"
            page = parse_qs(urlsplit(self.path).query).get("after_id", [None])[0]
            body = {"data": [{"id": "model-b" if page is None else "model-a", "display_name": "Readable"}]}
            if paginated:
                body.update(has_more=page is None, last_id="model-b" if page is None else "model-a")
            encoded = json.dumps(body if valid else {"error": "fixture header contract mismatch"}).encode()
            self.send_response(200 if valid else 400)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    worker = threading.Thread(target=server.serve_forever)
    worker.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/custom/v1", observed
    finally:
        server.shutdown()
        server.server_close()
        worker.join(3)
        assert not worker.is_alive()


CASES = [
    (protocol, "gateway", auth) for protocol in ("messages", "chat", "responses") for auth in ("bearer", "api_key")
]
CASES += [
    ("responses" if CODEX else "messages", "direct", auth) for auth in (["bearer"] if CODEX else ["bearer", "api_key"])
]


@pytest.mark.parametrize("protocol,mode,auth", CASES)
def test_selected_protocol_version_and_auth_reach_every_catalog_page(tmp_path, monkeypatch, protocol, mode, auth):
    if mode == "gateway":
        pytest.importorskip("protoverta.discovery")
    prefix = "CODEX_CA" if CODEX else "CLAUDE_CA"
    monkeypatch.setenv(prefix + "_ENV_FILE", str(tmp_path / "unused.env"))
    monkeypatch.setenv(prefix + "_CACHE", str(tmp_path / "cache.json"))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    # Both auth modes are independent of protocol; no key lookup is needed.
    with provider_server(protocol, auth, paginated=protocol == "messages") as (base, observed):
        wire = {"messages": "messages", "chat": "chat", "responses": "responses"}[protocol] if CODEX else protocol
        provider = configuration.Provider(
            "fixture", "Fixture", base, protocol=wire, execution_mode=mode, auth_mode=auth
        )
        if CODEX:
            provider.discovery.enabled = True
        config = configuration.Config(providers={"fixture": provider}, path=tmp_path / "config.toml")
        secret_lookup = "resolve_token" if CODEX else "get_token"
        monkeypatch.setattr(catalog, secret_lookup, lambda *a, **kw: pytest.fail("explicit credential must be reused"))
        entries = []
        result = catalog.fetch_models(config, provider, token="synthetic-key", cache_sink=entries.append)
    identifiers = result if CODEX else [item["id"] for item in result]
    assert sorted(identifiers) == (["model-a", "model-b"] if protocol == "messages" else ["model-b"])
    if protocol == "messages":  # This provider, like Anthropic, refuses the list without a version.
        assert "anthropic-version" not in observed.pop(0)[1]
    assert len(observed) == (2 if protocol == "messages" else 1)
    if protocol == "messages":
        assert parse_qs(urlsplit(observed[1][0]).query)["after_id"] == ["model-b"]
    assert len(entries) == 1
    if CODEX:
        assert entries[0]["identity"].get("anthropic_version") == (VERSION if protocol == "messages" else None)
    assert "synthetic-key" not in json.dumps(entries)
    assert "anthropic-version" not in json.dumps(entries)  # Credentials/headers are not catalog data.


def test_codex_messages_cache_rejects_missing_or_changed_version_policy(tmp_path, monkeypatch):
    config = configuration.Config(path=tmp_path / "config.toml")
    provider = configuration.Provider(
        "fixture", "Fixture", "https://example.invalid/v1", protocol="messages", execution_mode="gateway"
    )
    monkeypatch.setattr(catalog, "resolve_token", lambda *a, **kw: "synthetic-key")
    current = catalog._identity(provider, config, token="synthetic-key")
    old = {key: value for key, value in current.items() if key != "anthropic_version"}
    cache = tmp_path / "cache.json"

    def save(identity):
        catalog.store_catalog(provider.id, {"identity": identity, "models": ["m"], "fetched_at": time.time()}, cache)

    save(old)
    assert catalog.cached_models(provider, cache, config=config) == ([], True)
    save(current)
    assert catalog.cached_models(provider, cache, config=config) == (["m"], False)
    monkeypatch.setattr(catalog, "_MESSAGES_API_VERSION", "2099-01-01")
    assert catalog.cached_models(provider, cache, config=config) == ([], True)


def test_models_keep_their_usual_names_when_the_provider_has_two_lists(tmp_path, monkeypatch):
    monkeypatch.setenv(("CODEX_CA" if CODEX else "CLAUDE_CA") + "_ENV_FILE", str(tmp_path / "unused.env"))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            names = ["anthropic/lab/a[1m]"] if self.headers.get("anthropic-version") else ["lab/a", "lab/b"]
            encoded = json.dumps({"data": [{"id": name} for name in names]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        provider = configuration.Provider(
            "fixture",
            "Fixture",
            f"http://127.0.0.1:{server.server_port}/v1",
            protocol="anthropic_messages" if CODEX else "messages",
            execution_mode="gateway",
        )
        if CODEX:
            provider.discovery.enabled = True
        config = configuration.Config(providers={"fixture": provider}, path=tmp_path / "config.toml")
        result = catalog.fetch_models(config, provider, token="synthetic-key", cache_sink=lambda entry: None)
    finally:
        server.shutdown()
        server.server_close()
    assert (result if CODEX else [item["id"] for item in result]) == ["lab/a", "lab/b"]
