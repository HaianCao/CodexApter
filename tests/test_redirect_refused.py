"""The direct-mode relay must never carry the API key to another host."""

import http.client
import http.server
import json
import threading
from contextlib import contextmanager

import pytest
from protoverta.error_classes import RetryPolicy

from codexapter.retry_relay import RetryRelay


@contextmanager
def server(respond):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_args):
            pass

        def _any(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            respond(self)

        do_GET = do_POST = _any

    instance = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=instance.serve_forever, daemon=True).start()
    try:
        yield instance.server_port
    finally:
        instance.shutdown()
        instance.server_close()


@pytest.mark.parametrize("status", [301, 302, 303, 307, 308])
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_relay_refuses_redirects_without_retrying(status, method):
    leaked, asked = [], []

    def other(handler):
        leaked.append(handler.headers.get("Authorization"))
        handler.send_response(200)
        handler.send_header("Content-Length", "0")
        handler.end_headers()

    with server(other) as other_port:

        def provider(handler):
            asked.append(handler.path)
            handler.send_response(status)
            handler.send_header("Location", f"http://localhost:{other_port}/elsewhere")
            handler.send_header("Content-Length", "0")
            handler.end_headers()

        policy = RetryPolicy.from_mapping({"max_retries": 3, "delay_seconds": 1})
        with server(provider) as port, RetryRelay(f"http://127.0.0.1:{port}/v1", policy, "responses") as relay:
            connection = http.client.HTTPConnection("127.0.0.1", relay.server_port, timeout=10)
            body = b"{}" if method == "POST" else None
            connection.request(method, "/v1/responses", body, {"Authorization": "Bearer synthetic"})
            response = connection.getresponse()
            message = json.loads(response.read())["error"]["message"]
            connection.close()
    assert response.status == 502
    assert "base URL" in message
    assert leaked == [] and len(asked) == 1
