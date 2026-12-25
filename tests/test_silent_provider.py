"""Direct mode: a provider may take a request and never answer."""

import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from protoverta.error_classes import RetryPolicy

from codexapter import retry_relay

EVENT = {"type": "response.output_text.delta", "delta": "hello"}


@pytest.mark.parametrize("stream,pause,requests", [(True, 0, 2), (True, 0.8, 2), (False, 0, 1)])
def test_a_silent_provider_is_asked_again(monkeypatch, stream, pause, requests):
    monkeypatch.setattr(retry_relay, "FIRST_ANSWER_SECONDS", 0.4)
    monkeypatch.setattr(retry_relay, "UPSTREAM_TIMEOUT_SECONDS", 5)
    seen, closing = [], threading.Event()

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(1)
            if len(seen) == 1:
                closing.wait(2 if stream else 0.8)
                if stream:
                    return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            wire = f"event: {EVENT['type']}\ndata: {json.dumps(EVENT)}\n\n".encode()
            self.wfile.write(wire)
            self.wfile.flush()
            closing.wait(pause)
            self.wfile.write(wire)

    provider = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    provider.daemon_threads = True
    threading.Thread(target=provider.serve_forever, args=(0.01,), daemon=True).start()
    try:
        policy = RetryPolicy(delay_seconds=30, jitter=0)
        with retry_relay.RetryRelay(f"http://127.0.0.1:{provider.server_port}/v1", policy, "responses") as relay:
            body = json.dumps({"model": "m", "stream": stream}).encode()
            request = urllib.request.Request(f"{relay.base_url}/responses", body, {"Content-Type": "application/json"})
            with urllib.request.urlopen(request, timeout=10) as answer:
                assert answer.read().count(b"hello") == 2
    finally:
        closing.set()
        provider.shutdown()
        provider.server_close()
    assert len(seen) == requests


@pytest.mark.parametrize("headers", [False, True])
def test_a_provider_that_stays_silent_is_reported_after_the_second_time(monkeypatch, headers):
    monkeypatch.setattr(retry_relay, "FIRST_ANSWER_SECONDS", 0.3)
    monkeypatch.setattr(retry_relay, "UPSTREAM_TIMEOUT_SECONDS", 0.6)
    seen, log, closing = [], [], threading.Event()

    class Provider(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            seen.append(1)
            if headers:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                self.wfile.flush()
            closing.wait(5)

    provider = ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    provider.daemon_threads = True
    threading.Thread(target=provider.serve_forever, args=(0.01,), daemon=True).start()
    started = time.perf_counter()
    try:
        policy = RetryPolicy(delay_seconds=30, jitter=0)
        url = f"http://127.0.0.1:{provider.server_port}/v1"
        with retry_relay.RetryRelay(url, policy, "responses", log.append) as relay:
            request = urllib.request.Request(f"{relay.base_url}/responses", b'{"stream":true}')
            with pytest.raises(urllib.error.HTTPError) as error:
                urllib.request.urlopen(request, timeout=10)
            error.value.close()
    finally:
        closing.set()
        provider.shutdown()
        provider.server_close()
    assert len(seen) == 2 and time.perf_counter() - started < 5
    assert "no answer for 0.3s" in log[0] and "gave up after 1 retries" in log[-1]
