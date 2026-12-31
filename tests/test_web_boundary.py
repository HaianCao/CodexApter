"""Actual setup listener regressions; synthetic configuration and no provider IO."""

import json
import queue
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager, nullcontext
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request, urlopen

import pytest

from codexapter import web, web_http
from codexapter.config import Config, Provider
from codexapter.web_http import SetupHTTPServer
from codexapter.web_security import token_matches


@contextmanager
def listener(tmp_path, monkeypatch, providers=None):
    monkeypatch.setenv("CODEX_CA_ENV_FILE", str(tmp_path / ".env"))
    urls, servers, errors = queue.Queue(), [], []

    class Server(SetupHTTPServer):
        def __init__(self, address, handler):
            handler.header_timeout = 0.6
            handler.body_timeout = 0.3
            handler.input_timeout = 1.0
            super().__init__(address, handler, max_connections=2)
            servers.append(self)

        def handle_error(self, *_):
            errors.append("unexpected handler exception")

    config = Config(providers=providers or {}, path=tmp_path / "config.toml")
    with patch.object(web, "SetupHTTPServer", Server), patch.object(web.webbrowser, "open", side_effect=urls.put):
        worker = threading.Thread(target=lambda: web.serve(config), daemon=True)
        worker.start()
        parsed = urlsplit(urls.get(timeout=3))
        token = parse_qs(parsed.query)["token"][0]
        try:
            yield servers[0], parsed, token, errors
        finally:
            servers[0].shutdown()
            servers[0].server_close()
            worker.join(3)
        assert not worker.is_alive() and not errors


def test_non_ascii_query_and_header_are_unauthorized_not_handler_errors(tmp_path, monkeypatch):
    with listener(tmp_path, monkeypatch) as (_, url, token, _):
        for request in (
            Request(f"http://{url.netloc}/?token=" + quote("é💡")),
            Request(f"http://{url.netloc}/api/config", headers={"X-Codex-Apter-Token": "é"}),
        ):
            with pytest.raises(HTTPError) as error:
                urlopen(request, timeout=2)
            with error.value as response:
                assert response.code == 403
        with urlopen(
            Request(f"http://{url.netloc}/api/config", headers={"X-Codex-Apter-Token": token}), timeout=2
        ) as response:
            assert response.status == 200


@pytest.mark.parametrize(
    "invalid_url",
    [
        "https://example.test/api/v1/responses/",
        "https://example.test/with space",
        "https://example.test:0/v1",
        "https://example.test/v1\n",
        "\0https://example.test/v1",
    ],
)
def test_invalid_url_is_rejected_without_changing_provider_or_key(tmp_path, monkeypatch, invalid_url):
    monkeypatch.setenv("FIXTURE_TOKEN", "synthetic-original")
    with listener(tmp_path, monkeypatch) as (_, url, token, _):
        origin = f"http://{url.netloc}"
        headers = {"X-Codex-Apter-Token": token, "Content-Type": "application/json"}
        body = {
            "id": "fixture",
            "display_name": "Fixture",
            "base_url": "https://example.test/api/v1",
            "api_key": "synthetic-stored",
        }
        with urlopen(
            Request(origin + "/api/provider", data=json.dumps(body).encode(), headers=headers), timeout=3
        ) as response:
            assert response.status == 200
        config_before = (tmp_path / "config.toml").read_bytes()
        key_before = (tmp_path / ".env").read_bytes()
        body.update(base_url=invalid_url, api_key="synthetic-replacement")
        with pytest.raises(HTTPError) as error:
            urlopen(Request(origin + "/api/provider", data=json.dumps(body).encode(), headers=headers), timeout=3)
        with error.value as response:
            assert response.status == 400
            assert json.load(response)["error"]
        assert (tmp_path / "config.toml").read_bytes() == config_before
        assert (tmp_path / ".env").read_bytes() == key_before
        with urlopen(Request(origin + "/api/config", headers=headers), timeout=3) as response:
            assert json.load(response)["providers"][0]["base_url"] == "https://example.test/api/v1"


@pytest.mark.parametrize("value", ["é", "💡", "", None, b"fixture"])
def test_token_matcher_rejects_malformed_values(value):
    assert token_matches(value, "fixture") is False


def test_header_deadline_capacity_and_recovery(tmp_path, monkeypatch):
    with listener(tmp_path, monkeypatch) as (server, url, token, _):
        clients = []
        try:
            for _ in range(2):
                client = socket.create_connection(server.server_address, timeout=2)
                client.sendall(b"GET / HTTP/1.0\r\nX-Fixture:")
                clients.append(client)
            with socket.create_connection(server.server_address, timeout=2) as extra:
                extra.sendall(b"GET / HTTP/1.0\r\n\r\n")
                try:
                    assert extra.recv(4096) == b""
                except ConnectionError:
                    pass
            for client in clients:
                try:
                    assert client.recv(4096) == b""
                except ConnectionError:
                    pass
            deadline = time.monotonic() + 2
            while server._active and time.monotonic() < deadline:
                time.sleep(0.01)
            assert not server._active
            with urlopen(
                Request(f"http://{url.netloc}/api/config", headers={"X-Codex-Apter-Token": token}), timeout=2
            ) as response:
                assert response.status == 200
        finally:
            for client in clients:
                client.close()


def test_trickling_body_has_absolute_deadline(tmp_path, monkeypatch):
    with (
        listener(tmp_path, monkeypatch) as (server, url, token, _),
        socket.create_connection(server.server_address, timeout=2) as client,
    ):
        headers = f"POST /api/provider HTTP/1.0\r\nHost: {url.netloc}\r\nX-Codex-Apter-Token: {token}\r\nContent-Length: 1000\r\n\r\n".encode()
        client.sendall(headers + b"{")
        for _ in range(2):
            time.sleep(0.09)
            client.sendall(b" ")
        response = client.recv(4096)
        assert b"408" in response.split(b"\r\n", 1)[0]


def test_shutdown_closes_pending_header_clients(tmp_path, monkeypatch):
    with (
        listener(tmp_path, monkeypatch) as (server, _, _, _),
        socket.create_connection(server.server_address, timeout=2) as client,
    ):
        client.sendall(b"GET / HTTP/1.0\r\nX-Fixture:")
        server.shutdown()
        server.server_close()
        try:
            assert client.recv(4096) == b""
        except ConnectionError:
            pass


def test_setup_import_does_not_require_protoverta():
    code = """
import importlib.abc,sys
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname == 'protoverta' or fullname.startswith('protoverta.'):
            raise ImportError('optional core blocked for direct-only test')
sys.meta_path.insert(0,Block())
import codexapter.web
"""
    subprocess.run([sys.executable, "-c", code], check=True, timeout=15)


@pytest.mark.parametrize("force_decoder_error", [False, True])
def test_deep_json_returns_400_without_mutation_and_valid_post_recovers(tmp_path, monkeypatch, force_decoder_error):
    with listener(tmp_path, monkeypatch) as (_, url, token, _):
        headers = {"X-Codex-Apter-Token": token, "Content-Type": "application/json"}

        def state():
            with urlopen(Request(f"http://{url.netloc}/api/config", headers=headers), timeout=2) as response:
                return json.load(response)

        def files():
            return {
                name: (tmp_path / name).read_bytes() if (tmp_path / name).exists() else None
                for name in ("config.toml", ".env")
            }

        before, saved = state(), files()
        # Valid JSON below the body byte cap, but beyond the decoder's nesting.
        data = b'{"x":' + b"[" * 4000 + b"0" + b"]" * 4000 + b"}"
        assert len(data) < 64000
        try:
            json.loads(data)
            actual_overflow = False
        except RecursionError:
            actual_overflow = True
        # Decoder stack limits vary by OS/Python. Also inject the exception so
        # this boundary contract is exercised even where this payload parses.
        decoder = (
            patch.object(web_http.json, "loads", side_effect=RecursionError("private decoder detail"))
            if force_decoder_error
            else nullcontext()
        )
        with decoder, pytest.raises(HTTPError) as error:
            urlopen(Request(f"http://{url.netloc}/api/provider", data=data, headers=headers), timeout=2)
        with error.value as response:
            assert response.code == 400
            result = json.load(response)
            if force_decoder_error or actual_overflow:
                assert result == {"error": "JSON request nesting is too deep."}
        assert state() == before and files() == saved

        valid = {"id": "fixture", "display_name": "Fixture", "base_url": "https://example.invalid/v1"}
        with urlopen(
            Request(f"http://{url.netloc}/api/provider", data=json.dumps(valid).encode(), headers=headers), timeout=2
        ) as response:
            assert response.status == 200
        assert [provider["id"] for provider in state()["providers"]] == ["fixture"]


@pytest.mark.parametrize(
    ("method", "path", "status", "said"),
    [
        ("GET", "/api/unknown", 404, "Not found"),
        ("GET", "/api/models?provider=missing", 404, "Unknown provider"),
        ("GET", "/api/model-status?provider=demo&model=" + "m" * 513, 400, "Model ID is too long"),
        ("GET", "/assets/missing.png", 404, ""),
        ("POST", "/api/unknown", 404, "Not found"),
        ("DELETE", "/api/provider?provider=missing", 404, "Unknown provider"),
    ],
)
def test_requests_the_page_cannot_answer(tmp_path, monkeypatch, method, path, status, said):
    with listener(tmp_path, monkeypatch, {"demo": Provider("demo", "Demo", "https://example.test/v1")}) as (
        _,
        url,
        token,
        _,
    ):
        request = Request(
            f"http://{url.netloc}{path}",
            b"{}" if method == "POST" else None,
            {"X-Codex-Apter-Token": token, "Content-Type": "application/json", "Origin": f"http://{url.netloc}"},
            method=method,
        )
        with pytest.raises(HTTPError) as error:
            urlopen(request, timeout=2)
        with error.value as response:
            assert response.code == status
            assert said in response.read().decode()


def test_model_list_and_status_of_a_provider(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_CA_CACHE", str(tmp_path / "models.json"))
    with listener(tmp_path, monkeypatch, {"demo": Provider("demo", "Demo", "https://example.test/v1")}) as (
        _,
        url,
        token,
        _,
    ):
        for path, field in (("/api/models?provider=demo", "models"), ("/api/model-status?provider=demo&model=m", None)):
            request = Request(f"http://{url.netloc}{path}", headers={"X-Codex-Apter-Token": token})
            with urlopen(request, timeout=2) as response:
                answer = json.load(response)
            assert isinstance(answer, dict)
            assert field is None or answer[field] == []


def test_a_provider_that_cannot_be_removed_stays(tmp_path, monkeypatch):
    demo = Provider("demo", "Demo", "https://example.test/v1")
    with (
        listener(tmp_path, monkeypatch, {"demo": demo}) as (_, url, token, _),
        patch.object(web, "save", side_effect=PermissionError("read-only")),
    ):
        headers = {"X-Codex-Apter-Token": token, "Origin": f"http://{url.netloc}"}
        with pytest.raises(HTTPError) as error:
            urlopen(
                Request(f"http://{url.netloc}/api/provider?provider=demo", headers=headers, method="DELETE"), timeout=2
            )
        error.value.close()
        with urlopen(Request(f"http://{url.netloc}/api/config", headers=headers), timeout=2) as response:
            assert "demo" in response.read().decode()
