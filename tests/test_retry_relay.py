"""Loopback-only tests for the direct-mode retry relay and [retry] config."""

import gzip
import http.client
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from protoverta.error_classes import RetryPolicy

from codexapter.config import Config, Provider, SecretReference, load, retry_policy, save
from codexapter.errors import ConfigError
from codexapter.launcher import build_invocation
from codexapter.retry_log import RetryLog
from codexapter.retry_relay import RetryRelay

AZURE = b'{"error":{"message":"The requested item was created under a different Azure OpenAI resource.","type":"invalid_request_error","param":"","code":null}}'
NO_CHANNEL = '{"error":{"message":"当前分组 default 下对于模型 x 无可用渠道","type":"new_api_error"}}'.encode()
BAD_KEY = b'{"error":{"message":"unauthorized client detected","type":"new_api_error"}}'


def sse(*events):
    return b"".join(f"event: {event['type']}\ndata: {json.dumps(event)}\n\n".encode() for event in events)


CREATED = {"type": "response.created", "response": {"id": "r", "status": "in_progress", "output": []}}
TEXT = {"type": "message", "id": "m", "role": "assistant", "content": []}
ADDED = {"type": "response.output_item.added", "output_index": 0, "item": TEXT}
PONG = {**TEXT, "content": [{"type": "output_text", "text": "PONG", "annotations": []}]}
DONE = {"type": "response.output_item.done", "output_index": 0, "item": PONG}
DELTA = {"type": "response.output_text.delta", "item_id": "m", "output_index": 0, "content_index": 0, "delta": "PONG"}
COMPLETED = {"type": "response.completed", "response": {"id": "r", "status": "completed", "output": []}}
FAILED = {
    "type": "response.failed",
    "response": {"id": "r", "status": "failed", "error": {"code": "server_error", "message": "backend busy"}},
}
OK_STREAM = sse(CREATED, ADDED, DELTA, DONE, COMPLETED)


class Upstream:
    def __init__(self, *replies):
        self.replies, self.requests = list(replies), []
        upstream = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                upstream.requests.append(self.path)
                reply = upstream.replies.pop(0) if len(upstream.replies) > 1 else upstream.replies[0]
                status, kind, payload, *headers = reply
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(payload)))
                for name, value in headers:
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


WATCHED = {"model": "m", "input": "hi", "stream": True, "tools": [{"type": "function", "name": "shell"}]}


def call(url, body=None):
    request = urllib.request.Request(
        url + "/responses",
        data=json.dumps(body or {"model": "m", "input": "hi"}).encode(),
        headers={"Authorization": "Bearer key"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, response.read(), response.headers
    except urllib.error.HTTPError as error:
        return error.code, error.read(), error.headers


class RelayTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.log_path = Path(directory.name) / "retry.log"

    def relay(self, upstream, **policy):
        relay = RetryRelay(
            upstream.url,
            RetryPolicy(**{"delay_seconds": 0, "jitter": 0, **policy}),
            "responses",
            RetryLog(self.log_path),
        )
        relay.__enter__()
        self.addCleanup(relay.__exit__, None, None, None)
        self.addCleanup(upstream.close)
        return relay.base_url

    def log(self):
        return self.log_path.read_text(encoding="utf-8") if self.log_path.exists() else ""

    def test_a_whole_json_answer_reaches_codex_as_a_stream(self):
        message = {
            "type": "message",
            "id": "i",
            "role": "assistant",
            "content": [{"type": "output_text", "text": "PONG"}],
        }
        answer = {"id": "r", "object": "response", "status": "completed", "output": [message]}
        busy = {"error": {"message": "backend busy", "type": "server_error"}}
        upstream = Upstream(
            (200, "application/json", json.dumps(busy).encode()),
            (200, "application/json; charset=utf-8", json.dumps(answer).encode()),
        )
        status, body, headers = call(self.relay(upstream), WATCHED)
        self.assertEqual((status, headers["Content-Type"]), (200, "text/event-stream"))
        self.assertIn(b"event: response.output_item.done", body)
        self.assertIn(b"event: response.completed", body)
        self.assertEqual(len(upstream.requests), 2)
        self.assertIn("backend busy", self.log())

    def test_json_is_left_alone_when_no_stream_was_asked_for(self):
        payload = b'{"object":"response","output":[]}'
        upstream = Upstream((200, "application/json", payload))
        self.assertEqual(call(self.relay(upstream))[:2], (200, payload))

    def test_a_cut_json_answer_is_asked_for_again(self):
        upstream = Upstream((200, "application/json", b'{"output": ['), (200, "text/event-stream", OK_STREAM))
        self.assertEqual(call(self.relay(upstream), WATCHED)[:2], (200, OK_STREAM))

    def test_a_stream_with_the_wrong_content_type_is_passed_on(self):
        upstream = Upstream((200, "application/json", OK_STREAM))
        self.assertEqual(call(self.relay(upstream), WATCHED)[:2], (200, OK_STREAM))

    def test_a_whole_answer_arrives_however_the_connection_ends(self):
        """A proxy may compress answers unasked, or close without the end of the chunks."""
        cut = b"%x\r\n%s\r\n" % (len(OK_STREAM), OK_STREAM)
        for name, value, payload in (
            ("Content-Encoding", "gzip", gzip.compress(OK_STREAM)),
            ("Transfer-Encoding", "chunked", cut),
        ):
            with self.subTest(header=name):
                upstream = Upstream((200, "text/event-stream", payload, (name, value)))
                self.assertEqual(call(self.relay(upstream), WATCHED)[1], OK_STREAM)

    def test_an_answer_gets_the_parts_codex_needs(self):
        """Codex takes a final response without them for a lost connection and asks again."""
        usage = {"input_tokens": 5, "output_tokens": 3, "input_tokens_details": {}}
        final = {"type": "response.completed", "response": {"output": [], "usage": usage}}
        upstream = Upstream((200, "text/event-stream", sse(CREATED, DELTA, final)))
        _, body, _ = call(self.relay(upstream), WATCHED)
        self.assertTrue(body.startswith(sse(CREATED, ADDED, DELTA, DONE)))
        response = json.loads(body.rpartition(b"data: ")[2])["response"]
        self.assertEqual((response["id"], response["status"]), ("r", "completed"))
        self.assertEqual(response["usage"]["total_tokens"], 8)
        self.assertEqual(response["usage"]["input_tokens_details"], {"cached_tokens": 0})

    def test_a_whole_json_answer_arrives_complete_however_long(self):
        text = "Xin chào " * 40_000
        upstream = Upstream(
            (
                200,
                "application/json",
                json.dumps(
                    {
                        "id": "r",
                        "object": "response",
                        "status": "completed",
                        "output": [
                            {
                                "type": "message",
                                "id": "i",
                                "role": "assistant",
                                "status": "completed",
                                "content": [{"type": "output_text", "text": text, "annotations": []}],
                            }
                        ],
                        "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
                    }
                ).encode(),
            )
        )
        body = call(self.relay(upstream), WATCHED)[1]
        events = [json.loads(line[6:]) for line in body.decode().splitlines() if line.startswith("data: ")]
        self.assertIn(text, "".join(json.dumps(event, ensure_ascii=False) for event in events))
        self.assertEqual(events[-1]["type"], "response.completed")

    def test_a_json_answer_stays_json_when_no_stream_was_asked_for(self):
        answer = json.dumps(
            {
                "id": "r",
                "object": "response",
                "status": "completed",
                "output": [
                    {
                        "type": "message",
                        "id": "i",
                        "role": "assistant",
                        "status": "completed",
                        "content": [{"type": "output_text", "text": "PONG", "annotations": []}],
                    }
                ],
                "usage": {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2},
            }
        ).encode()
        upstream = Upstream((200, "application/json", answer))
        status, body, headers = call(self.relay(upstream), {"model": "m", "input": "hi"})
        self.assertEqual((status, body, headers["Content-Type"]), (200, answer, "application/json"))

    def test_a_request_sent_in_chunks_arrives_whole(self):
        upstream = Upstream((200, "text/event-stream", OK_STREAM))
        relay = self.relay(upstream)
        connection = http.client.HTTPConnection("127.0.0.1", urlsplit(relay).port, timeout=10)
        self.addCleanup(connection.close)
        path = urlsplit(relay).path + "/responses"
        pieces = [b'{"model":"m",', b'"stream":true}']
        connection.request("POST", path, iter(pieces), {"Transfer-Encoding": "chunked"}, encode_chunked=True)
        self.assertEqual(connection.getresponse().read(), OK_STREAM)
        self.assertEqual(len(upstream.requests), 1)

    def test_a_cli_that_gives_up_ends_the_retries(self):
        upstream = Upstream((503, "application/json", b'{"error":{"message":"overloaded"}}'))
        relay = self.relay(upstream, delay_seconds=30)
        connection = http.client.HTTPConnection("127.0.0.1", urlsplit(relay).port, timeout=10)
        connection.request("POST", urlsplit(relay).path + "/responses", b'{"model":"m","stream":true}')
        deadline = time.monotonic() + 5
        while "retry 1" not in self.log() and time.monotonic() < deadline:
            time.sleep(0.02)
        connection.close()
        while "cancelled" not in self.log() and time.monotonic() < deadline:
            time.sleep(0.02)
        self.assertIn("the CLI cancelled the request", self.log())
        self.assertEqual(len(upstream.requests), 1)

    def test_the_blank_line_after_the_last_event_may_be_missing(self):
        upstream = Upstream((200, "text/event-stream", OK_STREAM[:-1]))
        self.assertEqual(call(self.relay(upstream), WATCHED)[1], OK_STREAM)

    def test_azure_backend_mismatch_and_no_channel_are_retried(self):
        upstream = Upstream(
            (400, "application/json", AZURE),
            (503, "application/json", NO_CHANNEL),
            (200, "text/event-stream", OK_STREAM),
        )
        self.assertEqual(call(self.relay(upstream))[:2], (200, OK_STREAM))
        self.assertEqual(upstream.requests, ["/v1/responses"] * 3)
        self.assertIn("backend_mismatch (HTTP 400)", self.log())
        self.assertIn("overloaded (HTTP 503)", self.log())

    def test_bad_key_is_not_retried(self):
        upstream = Upstream((401, "application/json", BAD_KEY), (200, "text/event-stream", OK_STREAM))
        status, _, headers = call(self.relay(upstream))
        self.assertEqual((status, len(upstream.requests)), (401, 1))
        self.assertEqual(headers.get("x-should-retry"), "false")

    def test_failed_stream_before_output_is_retried_then_forwarded_when_exhausted(self):
        upstream = Upstream((200, "text/event-stream", sse(CREATED, FAILED)), (200, "text/event-stream", OK_STREAM))
        self.assertEqual(call(self.relay(upstream))[:2], (200, OK_STREAM))
        failed = sse(CREATED, FAILED)
        upstream = Upstream((200, "text/event-stream", failed))
        status, body, headers = call(self.relay(upstream, max_retries=1))
        self.assertEqual((status, json.loads(body)["error"]["message"]), (502, "backend busy"))
        self.assertEqual(headers.get("x-should-retry"), "false")
        self.assertEqual(len(upstream.requests), 2)

    def test_codex_is_told_about_a_wait_and_the_next_request_continues_it(self):
        upstream = Upstream(
            (503, "application/json", b'{"error":{"message":"no capacity"}}'), (200, "text/event-stream", OK_STREAM)
        )
        url = self.relay(upstream, delay_seconds=3)
        status, body, _ = call(url, WATCHED)
        failure = json.loads(body.decode().strip().rsplit("data: ", 1)[1])["response"]["error"]
        self.assertEqual((status, failure["code"]), (200, "server_error"))
        self.assertIn("The model is busy (HTTP 503): no capacity. Next try in 3s (1 of 10).", failure["message"])
        self.assertEqual(len(upstream.requests), 1)
        started = time.monotonic()
        again = {**WATCHED, "client_metadata": {"attempt": "2"}}
        self.assertEqual(call(url, again)[:2], (200, OK_STREAM))
        self.assertGreater(time.monotonic() - started, 2)
        self.assertIn("succeeded after 1 retries", self.log())

    def test_a_final_failure_tells_codex_what_to_do(self):
        for reply in ((401, "application/json", BAD_KEY), (200, "text/event-stream", sse(CREATED, FAILED))):
            with self.subTest(reply=reply[0]):
                status, body, _ = call(self.relay(Upstream(reply), max_retries=0), WATCHED)
                self.assertEqual(status, 200)
                self.assertIn(b'"code": "invalid_prompt"', body)
                self.assertIn(b"in setup" if reply[0] == 401 else b"backend busy", body)

    def test_codex_reconnects_after_giving_up_pass_straight_through(self):
        upstream = Upstream((503, "application/json", NO_CHANNEL))
        url = self.relay(upstream, max_retries=1)
        self.assertEqual(call(url)[0], 503)
        self.assertEqual(call(url)[0], 503)
        self.assertEqual(len(upstream.requests), 3)


class RetryConfigTests(unittest.TestCase):
    def test_0_1_x_table_round_trips_and_defaults_are_not_written(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            save(Config(path=path))
            self.assertNotIn("[retry]", path.read_text(encoding="utf-8"))
            self.assertEqual(retry_policy(load(path)), RetryPolicy())
            path.write_text(
                "schema_version = 1\n\n[retry]\nenabled = true\nmax_retries = 3\ndelay_seconds = 5\nskip_status = [401, 403]\n",
                encoding="utf-8",
            )
            save(load(path))
            self.assertEqual(
                load(path).retry, {"enabled": True, "max_retries": 3, "delay_seconds": 5, "skip_status": [401, 403]}
            )

    def test_invalid_values_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            for table in ("max_retries = -1", "delay_seconds = 3601", 'no_retry_classes = ["nope"]', "surprise = 1"):
                path.write_text(f"schema_version = 1\n\n[retry]\n{table}\n", encoding="utf-8")
                with self.subTest(table=table), self.assertRaises(ConfigError):
                    load(path)

    def test_config_still_loads_when_the_core_is_missing(self):
        # The setup page must open to repair a broken install; launching says how.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.toml"
            path.write_text("schema_version = 1\n\n[retry]\nmax_retries = 3\n", encoding="utf-8")
            with patch("codexapter.config.RetryPolicy", None):
                config = load(path)
                with self.assertRaisesRegex(ConfigError, "installer"):
                    retry_policy(config)

    def test_codex_points_at_the_relay_with_one_retry_layer(self):
        provider = Provider("demo", "Demo", "https://example.test/v1", auth_secret_ref="demo-key")
        config = Config(
            providers={"demo": provider}, secrets={"demo-key": SecretReference("demo-key", env_var="DEMO_KEY")}
        )
        with (
            patch("codexapter.command.shutil.which", return_value="codex.exe"),
            patch.dict("os.environ", {"DEMO_KEY": "secret"}),
        ):
            relayed, _ = build_invocation(config, provider, "m", "medium", [], relay_url="http://127.0.0.1:5000/v1")
            plain, _ = build_invocation(config, provider, "m", "medium", [])
        self.assertIn('model_providers.demo.base_url="http://127.0.0.1:5000/v1"', relayed)
        self.assertIn("model_providers.demo.request_max_retries=0", relayed)
        self.assertIn("model_providers.demo.stream_idle_timeout_ms=1020000", relayed)  # 10 x 60 s x 1.2 + 300 s.
        self.assertNotIn("model_providers.demo.request_max_retries=0", plain)


if __name__ == "__main__":
    unittest.main()
