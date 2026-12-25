"""Bounded setup HTTP transport using only the Python standard library."""

import contextlib
import io
import json
import math
import socket
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from . import __version__
from .errors import ConfigError
from .web_security import local_request, token_matches

_IMAGES = ("black", "white", "black_icon", "white_icon")
_PAGE_POLICY = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self'; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)


class _InputDeadline(io.RawIOBase):
    def __init__(self, raw, connection, deadline):
        self.raw, self.connection, self.deadline = raw, connection, deadline

    def readable(self):
        return True

    def remaining(self):
        seconds = self.deadline - time.monotonic()
        if seconds <= 0:
            raise TimeoutError("Setup input deadline exceeded")
        return seconds

    def readinto(self, buffer):
        self.connection.settimeout(self.remaining())
        count = self.raw.readinto(buffer)
        self.remaining()
        return count

    def close(self):
        try:
            self.raw.close()
        finally:
            super().close()


class SetupRequestHandler(BaseHTTPRequestHandler):
    header_timeout = 10.0
    body_timeout = 15.0
    input_timeout = 30.0

    def setup(self):
        super().setup()
        for value in (self.header_timeout, self.body_timeout, self.input_timeout):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError("Setup input timeouts must be finite positive numbers")
        now = time.monotonic()
        self._input_end = now + self.input_timeout
        self.rfile.close()
        self._deadline_input = _InputDeadline(
            self.connection.makefile("rb", buffering=0),
            self.connection,
            min(self._input_end, now + self.header_timeout),
        )
        self.rfile = io.BufferedReader(self._deadline_input)

    def parse_request(self):
        valid = super().parse_request()
        if valid:
            self._deadline_input.remaining()
            self._deadline_input.deadline = min(self._input_end, time.monotonic() + self.body_timeout)
        return valid

    def handle(self):
        try:
            super().handle()
        except (ConnectionError, TimeoutError):
            # Incomplete/closed clients need no traceback or response fabrication.
            return

    def end_headers(self):
        self.connection.settimeout(2.0)
        super().end_headers()


class SettingsHandler(SetupRequestHandler):
    """Serves the page, its images and JSON to the browser this run opened.

    Each launcher adds its API and sets the values below.
    """

    page = ""
    brand = ""
    token = ""
    token_header = ""
    port = 0

    def log_message(self, *_args):
        """Keep request lines, which hold the session token, out of the terminal."""

    def _authorized(self) -> bool:
        return local_request(self.headers, self.port) and token_matches(
            self.headers.get(self.token_header, ""), self.token
        )

    def _reply(self, status: int, content: bytes, headers: dict[str, str]) -> None:
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def _json(self, value: dict, status: int = HTTPStatus.OK) -> None:
        content = json.dumps(value, ensure_ascii=False).encode("utf-8")
        self._reply(status, content, {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"})

    def _error(self, message: object, status: int = HTTPStatus.BAD_REQUEST) -> None:
        self._json({"error": str(message)}, status)

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 64_000:
                raise ConfigError("Request body is empty or too large.")
            value = json.loads(self.rfile.read(length))
        except RecursionError:
            raise ConfigError("JSON request nesting is too deep.") from None
        except ValueError as exc:
            raise ConfigError("Invalid JSON request.") from exc
        if not isinstance(value, dict):
            raise ConfigError("Request body must be a JSON object.")
        return value

    def do_GET(self) -> None:
        if not local_request(self.headers, self.port):
            self._error("Setup is local-only.", HTTPStatus.FORBIDDEN)
            return
        parsed = urlsplit(self.path)
        query = {name: values[0] for name, values in parse_qs(parsed.query).items()}
        if parsed.path == "/" and token_matches(query.get("token", ""), self.token):
            self._send_page()
        elif parsed.path in {f"/assets/{self.brand}_{name}.png" for name in _IMAGES}:
            self._send_image(parsed.path.rsplit("/", 1)[-1])
        elif parsed.path == "/" or not self._authorized():
            self._error("Unauthorized", HTTPStatus.FORBIDDEN)
        else:
            self._get(parsed.path, query)

    def _get(self, path: str, query: dict[str, str]) -> None:
        """Answer an authorized API request."""
        raise NotImplementedError

    def _send_page(self) -> None:
        self._reply(
            HTTPStatus.OK,
            self.page.replace("__SESSION_TOKEN__", self.token).encode("utf-8"),
            {
                "Content-Type": "text/html; charset=utf-8",
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": _PAGE_POLICY,
                "X-Frame-Options": "DENY",
            },
        )

    def _send_image(self, name: str) -> None:
        installed = Path(__file__).with_name("assets") / name
        image = installed if installed.is_file() else Path(__file__).resolve().parents[2] / "assets" / name
        if not image.is_file():
            self._error("Brand asset not found.", HTTPStatus.NOT_FOUND)
            return
        # A closed tab can cancel an image that is on its way.
        with contextlib.suppress(BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self._reply(
                HTTPStatus.OK,
                image.read_bytes(),
                {"Content-Type": "image/png", "Cache-Control": "public, max-age=3600"},
            )


class SetupHTTPServer(ThreadingHTTPServer):
    """Bound even unauthenticated connections; close pending clients on exit."""

    daemon_threads = True

    def __init__(self, address, handler, *, max_connections=16):
        if type(max_connections) is not int or max_connections < 1:
            raise ValueError("Setup connection limit must be a positive integer")
        self._slots = threading.BoundedSemaphore(max_connections)
        self._active = set()
        self._active_lock = threading.Lock()
        super().__init__(address, handler)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        with self._active_lock:
            self._active.add(request)
        try:
            super().process_request(request, client_address)
        except BaseException:
            with self._active_lock:
                self._active.discard(request)
            self._slots.release()
            self.shutdown_request(request)
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            with self._active_lock:
                self._active.discard(request)
            self._slots.release()

    def server_close(self):
        super().server_close()
        with self._active_lock:
            clients = tuple(self._active)
        for connection in clients:
            with contextlib.suppress(OSError):
                connection.shutdown(socket.SHUT_RDWR)


def render_page(template: Path, name: str, cli: str, app: dict[str, object]) -> str:
    """The shared setup page for one launcher; the session token is filled in per run."""
    page = template.read_text(encoding="utf-8")
    values = {"NAME": name, "CLI": cli, "VERSION": __version__, "APP": json.dumps(app)}
    for key, value in values.items():
        page = page.replace(f"__{key}__", value)
    return page
