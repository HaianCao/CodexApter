"""Some proxies compress every answer, although the launcher asks for plain ones."""

import gzip
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from codexapter.catalog import fetch_models
from codexapter.config import Config, Discovery, Provider
from codexapter.connection_probe import check_connection
from codexapter.errors import DiscoveryError


class _Handler(BaseHTTPRequestHandler):
    def _answer(self, status, body):
        content = gzip.compress(json.dumps(body).encode())
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self):
        self._answer(self.server.status, self.server.body)

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self._answer(403, {"error": {"message": "unauthorized client"}})

    def log_message(self, *_args):
        pass


@pytest.fixture
def server():
    with ThreadingHTTPServer(("127.0.0.1", 0), _Handler) as running:
        running.status, running.body = 200, {"data": [{"id": "model-a"}]}
        threading.Thread(target=running.serve_forever, daemon=True).start()
        yield running
        running.shutdown()


@pytest.mark.parametrize("mode", ["direct", "gateway"])
def test_a_compressed_model_list_is_read(server, tmp_path, mode):
    provider = Provider(
        "p", "P", f"http://127.0.0.1:{server.server_port}/v1", execution_mode=mode, discovery=Discovery(enabled=True)
    )
    config = Config(providers={"p": provider}, path=tmp_path / "config.toml")
    entries = []
    fetch_models(config, provider, token="key", cache_sink=entries.append)
    assert "model-a" in json.dumps(entries)
    server.status, server.body = 402, {"error": {"message": "no money"}}
    with pytest.raises(DiscoveryError, match="no credit"):
        fetch_models(config, provider, token="key", cache_sink=entries.append)


def test_a_compressed_refusal_is_understood(server):
    base = f"http://127.0.0.1:{server.server_port}/v1"
    assert check_connection(
        f"{base}/models", f"{base}/chat/completions", "key", protocol_label="Chat"
    ).official_client_only
