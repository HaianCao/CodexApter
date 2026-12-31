"""Direct-mode loopback relay that retries failed provider requests.

Shared verbatim by ClaudApter and CodexApter. In gateway mode Protoverta
retries itself (``GatewayConfig.retry_policy``); this relay is only started for
direct mode, so a request is retried at one layer only.

Failures are classified by ``protoverta.error_classes`` exactly as the gateway
does. A transient failure (rate limit, overload, server or network error, a
stream that fails before any output, a backend mismatch, an unknown error) is
resent after the policy's delay; a deterministic one (bad key, no credit,
unknown model, context overflow, content policy, invalid request) reaches the
CLI at once. Output already forwarded is never resent.

Before a wait, the CLI gets a failure it shows as a retry and sends the request
again; the relay then waits for what is left (see ``protoverta.cli_notices``).
The last failure is marked ``x-should-retry: false`` so the CLI does not retry
it on top. For a short window after giving up, further failures pass straight
through: Codex reconnects and Claude Code resends a 400 with fewer features,
and those follow-ups must not run another full cycle each.

The relay adds no credentials: the CLI's own headers go to the configured
provider origin only. Decisions are logged to ``retry.log`` (bounded) because
the CLI owns the terminal.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import re
import select
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Self
from urllib.parse import urlsplit

from protoverta.adaptation import AdaptedRequest, RequestAdapter
from protoverta.cli_notices import Answer, ClientWait, failure_answer, request_key, shows_waits, wait_answer
from protoverta.compression import uncompressed
from protoverta.core import Protocol
from protoverta.error_classes import RetryPolicy, classify, describe, error_detail, prompt_too_long
from protoverta.lenient_stream import json_answer, native_events
from protoverta.native_answer import AnswerCompleter
from protoverta.retry import RetryRun, RetryState, read_until_output, useful_to_client
from protoverta.sse import SSEEvent, SSEParser, encode_sse

from .retry_log import RetryLog

# Connection-scoped headers, plus Accept-Encoding so streams arrive
# uncompressed and can be inspected.
_HOP_BY_HOP = {
    "accept-encoding",
    "connection",
    "content-encoding",
    "content-length",
    "host",
    "keep-alive",
    "proxy-authorization",
    "proxy-connection",
    "te",
    "trailer",
    "transfer-encoding",
    "upgrade",
}
# Anthropic error types and the HTTP status the API uses for each, so a failed
# Messages stream can be answered as the error the API would have sent.
_MESSAGES_ERROR_STATUS = {
    "invalid_request_error": 400,
    "authentication_error": 401,
    "permission_error": 403,
    "not_found_error": 404,
    "request_too_large": 413,
    "rate_limit_error": 429,
    "overloaded_error": 529,
}
# Both CLIs wait about as long for a provider; the relay matches them.
UPSTREAM_TIMEOUT_SECONDS = 600
# A provider sometimes takes a request and never answers. The first time, the relay
# asks again sooner; a slow model then gets the full time.
FIRST_ANSWER_SECONDS = 240
_STREAMING = re.compile(rb'"stream"\s*:\s*true')
_CHUNK = 65536
_SILENT = "The provider accepted the request but sent no answer for {}s. Try again, or choose another model."
#: A stream that still has no output after this much is passed on as it is.
_LONGEST_START = 8 * 1024 * 1024
_LONGEST_EVENT = 64 * 1024 * 1024


def _compactable_error(
    protocol: str, status: int | None, payload: bytes | str, asked_output: int | None = None
) -> bytes | None:
    """The error in the words that make the CLI compact, or None when it is another failure.

    Providers word a full context window in many ways. Claude Code and Codex
    each recognize one, and otherwise repeat the same oversized request.
    """
    if not prompt_too_long(status, payload, asked_output):
        return None
    _, message = error_detail(payload)
    if protocol == "messages":
        if message.lower().startswith("prompt is too long") or "prompt_too_long" in message:
            return None  # Already in Claude Code's own words.
        error = {"type": "invalid_request_error", "message": f"capability_rejected: prompt_too_long {message}"}
        return json.dumps({"type": "error", "error": error}).encode()
    error = {"type": "invalid_request_error", "code": "context_length_exceeded", "message": message}
    return json.dumps({"error": error}).encode()


def _asks_for_stream(body: bytes) -> bool:
    if _STREAMING.search(body) is None:
        return False
    try:
        request = json.loads(body)
    except (ValueError, RecursionError):
        return True
    return isinstance(request, dict) and request.get("stream") is True  # Tool input may hold the word too.


def _watched_request(protocol: str, body: bytes) -> Callable[[], str] | None:
    """How to recognize the request when the CLI sends it again; None when the user does not see it."""
    try:
        request = json.loads(body)
    except (ValueError, RecursionError):
        return None
    if not isinstance(request, dict) or not shows_waits(request):
        return None
    return lambda: request_key(protocol, request)


def _reported_error(data: str | None) -> dict[str, Any]:
    """The error a provider reported inside its stream."""
    kind, message = error_detail(data) if data is not None else ("", "")
    return {"type": kind or "server_error", "message": message or "The answer ended before any content."}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse redirects: urllib would resend the API key to whatever host is named."""

    def redirect_request(self, *_args: Any) -> None:
        return None


def _completed(completer: AnswerCompleter, events: list[SSEEvent]) -> bytes:
    """The bytes of ``events`` with the fields the CLI requires."""
    return b"".join(
        encode_sse(ready.event, ready.data, id=ready.id) for event in events for ready in completer.feed(event)
    )


class _ClientGone(Exception):
    """The CLI closed the connection (the user cancelled the turn)."""


def _allow_pauses(response: Any) -> None:
    """Give a stream that has started the full time between two pieces."""
    with contextlib.suppress(AttributeError, OSError):
        response.fp.raw._sock.settimeout(UPSTREAM_TIMEOUT_SECONDS)


class RetryRelay(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, upstream: str, policy: RetryPolicy, protocol: str, log: RetryLog | None = None) -> None:
        if protocol not in ("messages", "responses"):
            raise ValueError("relay protocol must be messages or responses")
        parts = urlsplit(upstream)
        self.origin = f"{parts.scheme}://{parts.netloc}"
        self.prefix = parts.path.rstrip("/")
        self.policy = policy
        self.protocol = protocol
        self.log = log or (lambda message: None)
        self.state = RetryState()
        self.adapter = RequestAdapter(protocol, self.log)
        self.opener = urllib.request.build_opener(_NoRedirect())
        super().__init__(("127.0.0.1", 0), _Handler)

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.server_port}{self.prefix}"

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Never print a traceback: the CLI owns the terminal."""
        error = sys.exc_info()[1]
        if not isinstance(error, OSError):  # Those only say that the CLI hung up.
            self.log(f"relay error ({type(error).__name__}: {error})")

    def __enter__(self) -> Self:
        self._thread = threading.Thread(target=self.serve_forever, name="adapter-retry-relay", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.shutdown()
        self.server_close()
        self._thread.join(timeout=5)


class _Handler(BaseHTTPRequestHandler):
    server: RetryRelay
    #: Whether the CLI waits for a stream of events, in which a failure can be reported.
    _streaming = False
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def do_GET(self) -> None:
        self._relay()

    def do_POST(self) -> None:
        self._relay()

    def do_DELETE(self) -> None:
        self._relay()

    def _body(self) -> bytes:
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            body = bytearray()
            while True:
                size = int(self.rfile.readline().split(b";", 1)[0].strip() or b"0", 16)
                if size == 0:
                    while self.rfile.readline() not in (b"\r\n", b"\n", b""):
                        pass
                    return bytes(body)
                body += self.rfile.read(size)
                self.rfile.readline()
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(length) if length else b""

    def _wait(self, seconds: float) -> None:
        deadline = time.monotonic() + seconds
        while (remaining := deadline - time.monotonic()) > 0:
            readable, _, _ = select.select([self.connection], [], [], min(remaining, 1.0))
            if readable:
                try:
                    if not self.connection.recv(1, socket.MSG_PEEK):
                        raise _ClientGone
                except OSError as exc:
                    raise _ClientGone from exc
                time.sleep(min(remaining, 1.0))

    def _relay(self) -> None:
        self.close_connection = True
        path = urlsplit(self.path).path
        where = f"{self.command} {path}"
        try:
            body = self._body()
        except ValueError:
            self._send(400, {"Content-Type": "application/json"}, b'{"error":{"message":"Malformed request body"}}')
            return
        log = self.server.log
        protocol, state = self.server.protocol, self.server.state
        generation = self.command == "POST" and path.endswith(f"/{protocol}")
        self._streaming = generation and _asks_for_stream(body)
        key = _watched_request(protocol, body) if self._streaming else None
        run = RetryRun(
            self.server.policy,
            state,
            lambda message: log(f"{where}: {message}"),
            self._wait,
            client=protocol,
            key=key,
            earlier=state.come_back(key) if key is not None else None,
        )
        adapted = run.adapted or (self.server.adapter.start(body) if generation else None)
        run.adapted = adapted
        early = self._streaming and not run.retries
        try:
            run.finish_wait()
            while self._attempt(run, body, adapted, FIRST_ANSWER_SECONDS if early else UPSTREAM_TIMEOUT_SECONDS):
                early = early and not run.retries
        except ClientWait as wait:
            self._answer(wait_answer(protocol, wait))
        except _ClientGone:
            run.note("the CLI cancelled the request; retries stopped")
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _attempt(self, run: RetryRun, body: bytes, adapted: AdaptedRequest | None, limit: float) -> bool:
        """Send the request once and answer the CLI; True to send it again instead."""
        server = self.server
        request = urllib.request.Request(
            server.origin + self.path,
            data=body if self.command != "GET" else None,
            headers={name: value for name, value in self.headers.items() if name.lower() not in _HOP_BY_HOP},
            method=self.command,
        )
        if adapted is not None:
            adapted.apply_to(request)
        # A provider that had the full time and stayed silent is not asked again.
        may_ask_again = limit < UPSTREAM_TIMEOUT_SECONDS
        payload = b""
        try:
            response = uncompressed(server.opener.open(request, timeout=limit))
            content_type = response.headers.get("Content-Type", "").lower()
            # Some providers ignore the wish for a stream and send the whole answer as JSON.
            whole = self._streaming and "json" in content_type
            streaming = whole or "text/event-stream" in content_type
            if not streaming:
                with response:
                    payload = response.read()
        except urllib.error.HTTPError as error:
            return self._refused(run, adapted, error)
        except (urllib.error.URLError, OSError, http.client.HTTPException) as error:
            silent = isinstance(getattr(error, "reason", error), TimeoutError)
            reason = f"network ({f'no answer for {limit}s' if silent else type(error).__name__})"
            if (may_ask_again or not silent) and run.again("network", reason, at_once=silent):
                return True
            run.give_up(reason)
            if silent:
                self._send_error(_SILENT.format(limit), "upstream_timeout")
            else:
                self._send_error(f"Provider unreachable after {run.retries} retries: {error}", "upstream_transport")
            return False
        if not streaming:
            self._accepted(run, adapted)
            self._send(response.status, response.headers, payload)
            return False
        with response:
            silent = False
            data: str | None
            try:
                prefix, verdict, data = read_until_output(
                    lambda: response.read1(_CHUNK), server.protocol, _LONGEST_START
                )
            except (OSError, http.client.HTTPException) as error:
                silent = isinstance(error, TimeoutError)
                prefix, verdict, data = b"", "ended", None
            if verdict == "ok":
                _allow_pauses(response)
                self._accepted(run, adapted)
                if whole and prefix.lstrip().startswith(b"{"):
                    self._send_as_stream(response, prefix)
                else:
                    self._stream(response, prefix)
                return False
            response.close()  # Not held open while waiting for the next attempt.
            if data is not None and adapted is not None and adapted.refused(None, data):
                return True
            if data is not None:
                error_class = classify(None, data, stream_before_output=True)
                reason = describe(error_class, None, data)
            else:
                error_class = "stream_interrupted"
                detail = f"no answer for {limit}s" if silent else "stream ended before output"
                reason = f"stream_interrupted ({detail})"
            if (may_ask_again or not silent) and run.again(error_class, reason, at_once=silent):
                return True
            run.give_up(reason)
            if silent:
                self._send_error(_SILENT.format(limit), "upstream_timeout")
            else:
                self._final_stream_failure(prefix, data)
            return False

    def _refused(self, run: RetryRun, adapted: AdaptedRequest | None, error: urllib.error.HTTPError) -> bool:
        """Handle an HTTP error status; True to send the request again."""
        payload = b""
        with error, contextlib.suppress(OSError, http.client.HTTPException):
            payload = uncompressed(error).read()
        if 300 <= error.code < 400:
            run.give_up(f"redirect refused (HTTP {error.code})")
            self._send_error(
                f"The provider redirected this request (HTTP {error.code}). "
                "The API key was not forwarded; check the base URL.",
                "redirected",
            )
            return False
        if adapted is not None and adapted.refused(error.code, payload):
            return True
        error_class = classify(error.code, payload)
        reason = describe(error_class, error.code, payload)
        if run.again(error_class, reason, status=error.code, headers=error.headers):
            return True
        run.give_up(reason)
        asked = adapted.asked_output if adapted is not None else None
        compactable = _compactable_error(self.server.protocol, error.code, payload, asked)
        if compactable is not None:
            self._send(400, {"Content-Type": "application/json"}, compactable, final=True)
        else:
            self._send(error.code, error.headers, payload, final=True)
        return False

    @staticmethod
    def _accepted(run: RetryRun, adapted: AdaptedRequest | None) -> None:
        if adapted is not None:
            adapted.accepted()
        run.succeeded()

    def _final_stream_failure(self, prefix: bytes, data: str | None) -> None:
        """Answer a stream without output; ``data`` is the provider's error event, if it sent one."""
        compactable = _compactable_error(self.server.protocol, None, data) if data is not None else None
        if compactable is not None:
            self._send(400, {"Content-Type": "application/json"}, compactable, final=True)
            return
        if self.server.protocol == "responses":
            failed = json.dumps({"error": _reported_error(data)}).encode()
            self._send(502, {"Content-Type": "application/json"}, failed, final=True)
            return
        # A Messages client expects an HTTP error for a failure before output.
        try:
            detail = json.loads(data).get("error") if data is not None else None
        except (ValueError, AttributeError, RecursionError):
            detail = None
        if not isinstance(detail, dict):
            detail = {"type": "api_error", "message": "Provider stream ended before any content"}
        status = _MESSAGES_ERROR_STATUS.get(str(detail.get("type")), 500 if data is not None else 502)
        self._send(
            status,
            {"Content-Type": "application/json"},
            json.dumps({"type": "error", "error": detail}).encode(),
            final=True,
        )

    def _send_error(self, message: str, code: str) -> None:
        body = {"type": "error", "error": {"type": "api_error", "message": message, "code": code}}
        self._send(502, {"Content-Type": "application/json"}, json.dumps(body).encode(), final=True)

    def _headers(self, headers: Any, final: bool) -> None:
        for name, value in headers.items():
            if name.lower() in _HOP_BY_HOP:
                continue
            if final and (name.lower() == "x-should-retry" or not useful_to_client(name, value)):
                continue
            self.send_header(name, value)
        if final:
            self.send_header("x-should-retry", "false")

    def _answer(self, answer: Answer) -> None:
        self._send(answer.status, {"Content-Type": answer.content_type, **answer.headers}, answer.body)

    def _send(self, status: int, headers: Any, payload: bytes, *, final: bool = False) -> None:
        if final and self._streaming and (answer := failure_answer(self.server.protocol, status, payload)):
            self._answer(answer)
            return
        self.send_response(status)
        self._headers(headers, final)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(payload)

    def _send_as_stream(self, response: http.client.HTTPResponse, prefix: bytes) -> None:
        """Send a whole JSON answer as the stream the CLI asked for."""
        payload = prefix
        headers: Any = response.headers
        with contextlib.suppress(OSError, http.client.HTTPException):
            payload += response.read()
        # A malformed answer is passed on as it is.
        with contextlib.suppress(ValueError, TypeError, KeyError, AttributeError):
            events = native_events(json_answer(payload), Protocol(self.server.protocol))
            payload = _completed(AnswerCompleter(self.server.protocol), events)
            headers = {"Content-Type": "text/event-stream"}
        self._send(response.status, headers, payload)

    def _stream(self, response: http.client.HTTPResponse, prefix: bytes) -> None:
        self.send_response(response.status)
        self._headers(response.headers, final=False)
        self.send_header("Connection", "close")
        self.end_headers()
        parser = SSEParser(max_event_chars=_LONGEST_EVENT, errors="replace")
        completer = AnswerCompleter(self.server.protocol)
        chunk = prefix

        def read() -> bytes:
            with contextlib.suppress(OSError, http.client.HTTPException):
                return response.read1(_CHUNK)
            return b""  # Of an answer that is cut here, the CLI sees no end and reports it.

        with contextlib.suppress(OSError, ValueError):  # The CLI is gone, or an event is too long.
            while chunk:
                events = _completed(completer, parser.feed(chunk))
                if events or chunk.lstrip().startswith(b":"):
                    self.wfile.write(events or b": keepalive\n\n")
                    self.wfile.flush()
                chunk = read()
            for event in parser.feed(b"\n\n"):  # The last blank line may be missing.
                with contextlib.suppress(ValueError):
                    json.loads(event.data)  # Half an event is not sent.
                    self.wfile.write(_completed(completer, [event]))
            self.wfile.write(b"".join(encode_sse(event.event, event.data) for event in completer.finish()))
