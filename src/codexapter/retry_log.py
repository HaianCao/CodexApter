"""Bounded retry decision log shared by the gateway and the direct-mode relay.

Shared verbatim by ClaudApter and CodexApter. It has no Protoverta dependency
so a session can always record why a request was or was not retried.
"""

from __future__ import annotations

import re
import sys
import threading
import time
from pathlib import Path

LOG_LIMIT_BYTES = 1_000_000


#: What to do about each error class of ``protoverta.error_classes``.
_ADVICE = {
    "rate_limit": "Too many requests: wait a little, or choose another model.",
    "overloaded": "The model is busy: try again later, or choose another model.",
    "server": "The problem is on the provider's side: try again later, or choose another model.",
    "network": "Check your internet connection and the provider's base URL.",
    "stream_interrupted": "The provider stopped in the middle of an answer: try again, or choose another model.",
    "auth": "The provider refused the API key or this kind of connection: check the key in setup. "
    "If the key is right, the provider does not allow this program: choose another one.",
    "billing": "The account has no credit or free requests left: top up, wait for the reset, or choose another provider.",
    "model_not_found": "The provider does not have this model: run setup and choose another one.",
    "context_length": "The conversation is too long for this model: compact it, or start a new session.",
    "invalid_request": "The provider refused the request even without optional features: choose another model or API type.",
}


_NO_PICTURES = (
    "The provider could not read a picture or file, so the model answered without seeing it. "
    "Send it again later, or choose a model that reads pictures."
)


class RetryLog:
    """Append-only decision log, rotated to ``.1`` past ``LOG_LIMIT_BYTES``."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._left_out: list[str] = []
        self._adapted = False
        self._pictures: str | None = None
        self._failures = 0
        self._last_failure = ""

    def report(self) -> list[str]:
        """What the user should know after the session, in plain words."""
        lines = []
        if self._left_out:
            lines.append(f"This provider does not support: {', '.join(self._left_out)}. The session continued without.")
        elif self._adapted and self._pictures is None:
            lines.append("This provider refused some optional features. The session continued without them.")
        if self._pictures is not None:
            lines.append(self._pictures)
        if self._failures:
            count = "1 request" if self._failures == 1 else f"{self._failures} requests"
            kind = self._last_failure.split(" ", 1)[0]
            lines.append(f"The provider did not complete {count}. Last reason: {self._last_failure}")
            if kind in _ADVICE:
                lines.append(_ADVICE[kind])
        if lines:
            lines.append(f"Details: {self.path}")
        return lines

    def _remember(self, message: str) -> None:
        if message.startswith("adapted: "):
            self._adapted = True
            if "pictures and files" in message:
                self._pictures = _NO_PICTURES
            elif found := re.search(r"does not accept (.+); left out", message):
                self._left_out.append(found[1])
        elif found := re.search(r"(?:not retried|gave up after \d+ retries): (.+)", message):
            self._failures += 1
            self._last_failure = found[1]

    def __call__(self, message: str) -> None:
        line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n"
        with self._lock:
            self._remember(message)
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.exists() and self.path.stat().st_size > LOG_LIMIT_BYTES:
                    self.path.replace(self.path.with_name(self.path.name + ".1"))
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(line)
            except OSError:
                pass  # Diagnostics never fail a session.


def show_report(log: object) -> None:
    """Print the session report below the CLI's own output."""
    if isinstance(log, RetryLog):
        for line in log.report():
            print(f"{__package__}: {line}", file=sys.stderr)
