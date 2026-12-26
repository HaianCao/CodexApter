"""A used-up allowance may name a wait of hours; the CLI must not sleep that long in silence."""

import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from protoverta.error_classes import RetryPolicy

from codexapter.retry_relay import RetryRelay

MESSAGE = "You've used this period's free allowance."


@pytest.mark.parametrize("wait,seen", [("3600", None), ("20", "20")])
def test_only_a_short_wait_reaches_the_cli(wait, seen):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            body = json.dumps({"error": {"message": MESSAGE}}).encode()
            self.send_response(429)
            self.send_header("Retry-After", wait)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
    try:
        with RetryRelay(f"http://127.0.0.1:{server.server_port}/v1", RetryPolicy(), "responses") as relay:
            request = urllib.request.Request(
                f"{relay.base_url}/responses",
                json.dumps({"model": "m"}).encode(),
                {"Content-Type": "application/json"},
            )
            with pytest.raises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(request, timeout=10)
            with caught.value as error:
                assert error.code == 429 and MESSAGE in error.read().decode()
                assert error.headers.get("Retry-After") == seen
    finally:
        server.shutdown()
        server.server_close()
