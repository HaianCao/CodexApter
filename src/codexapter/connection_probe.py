"""Setup-time connection checks: which auth header works and whether the endpoint exists.

Shared verbatim by the launchers. The checks never generate text,
so they cost nothing: ``GET <models>`` with the key, and ``POST <endpoint>``
with an empty JSON body (a provider that has the endpoint answers 400/422,
one that does not answers 404/405). Redirects are refused so the key never
reaches another host. Requests carry the launcher's own name, because some
providers' firewalls block Python's default User-Agent.
"""

from __future__ import annotations

import contextlib
import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from http.client import HTTPException
from typing import Any

from . import __version__

TIMEOUT_SECONDS = 10
USER_AGENT = f"{__package__}/{__version__}"
_ANTHROPIC_VERSION = "2023-06-01"
# Providers that serve official CLIs only answer other clients with this.
_OFFICIAL_CLIENT_ONLY = ("unauthorized client",)
_NO_CREDIT = re.compile(
    r"insufficient[ _](\w{1,20}[ _]){0,2}(credit|quota|balance|funds)|out of credit|额度不足|余额不足", re.IGNORECASE
)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise urllib.error.HTTPError(req.full_url, code, "redirects are not followed", headers, fp)


def uncompressed(response: Any) -> Any:
    """The answer in plain form, also when a proxy compressed it unasked."""
    try:
        from protoverta import compression
    except ImportError:  # A broken install must still open the setup page.
        return response
    return compression.uncompressed(response)


def _headers(style: str, token: str, messages: bool) -> dict[str, str]:
    """``messages`` marks a request to the Anthropic API; some providers list other models for it."""
    auth = {"x-api-key": token} if style == "api_key" else {"Authorization": f"Bearer {token}"}
    version = {"anthropic-version": _ANTHROPIC_VERSION} if messages else {}
    return {**auth, **version, "User-Agent": USER_AGENT}


def _message(raw: bytes) -> str:
    try:
        payload = json.loads(raw.decode("utf-8", "replace"))
    except (ValueError, RecursionError):
        return raw[:200].decode("utf-8", "replace")
    error = payload.get("error") if isinstance(payload, dict) else None
    text = error.get("message") if isinstance(error, dict) else error
    return text[:200].encode("utf-8", "replace").decode() if isinstance(text, str) else ""


def _no_credit(status: int | None, raw: bytes) -> bool:
    """The key is fine and its account is empty; many gateways answer 401 or 403 for that too."""
    if status not in (401, 402, 403, 429):
        return False
    try:
        text = json.dumps(json.loads(raw), ensure_ascii=False)  # Without the escapes of other scripts.
    except (ValueError, RecursionError):
        text = raw.decode("utf-8", "replace")
    return status == 402 or _NO_CREDIT.search(text) is not None


def _web_page(raw: bytes) -> bool:
    """A website answering instead of the API (an address missing its API prefix)."""
    return raw.lstrip()[:15].lower().startswith((b"<!doctype html", b"<html"))


def _blocked_by_firewall(status: int | None, raw: bytes) -> bool:
    """Cloudflare refused this program (error 1010) before the provider saw the key."""
    return status == 403 and b"error code: 1010" in raw[:200]


def _empty_list(raw: bytes) -> bool:
    """The model list was read, and has no model in it."""
    try:
        body = json.loads(raw)
    except (ValueError, RecursionError):
        return False
    return (body.get("data") if isinstance(body, dict) else body) == []


def _names_no_model(status: int | None, raw: bytes) -> bool:
    """The endpoint exists: its 404 is about the model missing from the empty request."""
    text = raw.lower()
    about_address = any(word in text for word in (b"endpoint", b"path", b"route", b"url"))
    return status == 404 and text.lstrip().startswith(b"{") and b"model" in text and not about_address


def _hidden_not_found(status: int | None, raw: bytes) -> bool:
    """Some providers answer an unknown address with another status and say so in the text."""
    text = raw[:300].lower().replace(b" ", b"_")
    return (status == 200 and b"404" in text and b"not_found" in text) or (status == 400 and b"invalid_path" in text)


def _api_switched_off(status: int | None, raw: bytes) -> bool:
    """The key is fine, but the provider does not offer this API to it."""
    if status not in (400, 403):
        return False
    try:
        error = json.loads(raw.decode("utf-8", "replace"))["error"]
        code, kind = str(error.get("code") or ""), str(error.get("type") or "")
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return False
    return code.endswith("_disabled") or (status == 403 and kind == "permission_error")


def _provider_says(raw: bytes) -> str:
    """The provider's own explanation, unless it might repeat part of a key."""
    message = "" if _web_page(raw) else " ".join(_message(raw).split())
    return f' It says: "{message}"' if message and "sk-" not in message else ""


_FIREWALL = (
    "The provider's website firewall blocked this program (Cloudflare error 1010), so the key could not be checked."
)


def friendly_http_error(status: int, raw: bytes = b"") -> str:
    """One actionable sentence for a provider's HTTP error on setup or model refresh."""
    message = _message(raw).lower()
    if status in (401, 403) and any(marker in message for marker in _OFFICIAL_CLIENT_ONLY):
        return "This provider only accepts its official CLIs, so the model list cannot be read here. Enter the model ID yourself."
    if _blocked_by_firewall(status, raw):
        return _FIREWALL + " Enter the model ID yourself."
    if _api_switched_off(status, raw):
        return f"The provider refused this request (HTTP {status}).{_provider_says(raw)}"
    if _no_credit(status, raw):
        return f"The provider reports no credit or quota left (HTTP {status}). Top up the account, then try again."
    if status in (401, 403):
        return f"The provider rejected the API key (HTTP {status}). Edit the provider and paste a valid key."
    if "billing" in message:
        return f"The provider reports no credit or quota left (HTTP {status}). Top up the account, then try again."
    if status == 404:
        return "This provider has no model list at this address (HTTP 404). Enter the model ID yourself, or check the base URL."
    if 300 <= status < 400:
        return f"The provider redirected this address (HTTP {status}). Check the base URL; your key was not forwarded."
    if status == 429:
        return "The provider is rate limiting requests (HTTP 429). Try again in a moment."
    if status >= 500:
        return f"The provider had a server error (HTTP {status}). Try again later.{_provider_says(raw)}"
    return f"The provider answered HTTP {status}."


UNREACHABLE = "Could not reach the provider. Check the base URL and your network."
UNREADABLE_MODEL_LIST = (
    "This address did not return a readable model list. Check the base URL (it usually ends with /v1), "
    "or enter the model ID yourself."
)


@dataclass
class ProbeResult:
    """What setup learned about a provider; ``auth_mode`` is None when unknown."""

    auth_mode: str | None = None
    key_rejected: bool = False
    official_client_only: bool = False
    models_available: bool | None = None
    lists_no_models: bool = False
    endpoint_available: bool | None = None
    notes: list[str] = field(default_factory=list)

    def reject_key(self) -> None:
        self.key_rejected = True
        self.notes.append(
            "The provider rejected this API key (both Bearer and x-api-key). Check that the key is correct and active."
        )


class _Check:
    """The requests of one connection check and what their answers showed."""

    def __init__(self, token: str, open_url: Callable[..., Any], messages: bool) -> None:
        self.token = token
        self.messages = messages
        self.open_url = open_url
        self.result = ProbeResult()
        self.web_page = self.firewall = self.no_credit = False
        self.explanation = ""

    def request(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None = None
    ) -> tuple[int | None, bytes]:
        try:
            request = urllib.request.Request(url, data=body, headers=headers, method=method)
            with uncompressed(self.open_url(request, timeout=TIMEOUT_SECONDS)) as response:
                return response.status, response.read(4096)
        except urllib.error.HTTPError as error:
            raw = b""
            with error, contextlib.suppress(OSError, HTTPException):
                raw = uncompressed(error).read(4096) if error.fp is not None else b""
            return error.code, raw
        except (urllib.error.URLError, OSError, ValueError, HTTPException):
            return None, b""

    def official_only(self, raw: bytes) -> bool:
        if not any(marker in _message(raw).lower() for marker in _OFFICIAL_CLIENT_ONLY):
            return False
        self.result.official_client_only = True
        self.result.notes.append(
            "This provider only accepts its official CLIs, so the model list cannot be read here and the local gateway cannot be used. "
            "The connection was set to Direct; enter the model ID yourself."
        )
        return True

    def attempt(
        self, method: str, url: str, extra: dict[str, str], body: bytes | None
    ) -> tuple[str | None, int | None, int]:
        """Bearer first, then x-api-key: (accepted style, last status, rejections)."""
        rejected, status = 0, None
        for style in ("bearer", "api_key"):
            status, raw = self.request(method, url, {**_headers(style, self.token, self.messages), **extra}, body)
            if _web_page(raw):
                self.web_page = True
                return None, 404, rejected
            if _blocked_by_firewall(status, raw):
                self.firewall = True
                return None, status, 0
            if method == "POST" and _api_switched_off(status, raw):
                self.explanation = _provider_says(raw)
                return None, 405, 0
            if _hidden_not_found(status, raw) or (method == "POST" and status is not None and 300 <= status < 400):
                return None, 404, rejected
            if method == "POST" and _names_no_model(status, raw):
                status = 400  # What other providers answer to an empty request.
            if status is not None and status >= 500:
                self.explanation = _provider_says(raw)
            if _no_credit(status, raw):
                if not self.no_credit:
                    self.result.notes.append(
                        "The key works, but its account has no credit left. Top it up before you start."
                    )
                self.no_credit = True
                return style, status, rejected
            if status in (401, 403):
                if self.official_only(raw):
                    return None, status, 0
                rejected += 1
                continue
            return (
                (style if status is not None and status not in (404, 405) and status < 500 else None),
                status,
                rejected,
            )
        return None, status, rejected


def check_connection(
    models_url: str, endpoint_url: str, token: str, *, protocol_label: str, opener=None
) -> ProbeResult:
    """Find the auth header the provider accepts and whether the endpoint exists.

    The endpoint itself checks the key: some model lists (OpenRouter's) are
    public and accept any key. ``POST {}`` answers 400/422 for a valid key and
    401/403 for a rejected one, without generating anything.
    """
    open_url = opener or urllib.request.build_opener(_NoRedirect).open
    check = _Check(token, open_url, endpoint_url.endswith("/messages"))
    result = check.result
    style, status, rejected = check.attempt("POST", endpoint_url, {"Content-Type": "application/json"}, b"{}")
    if result.official_client_only:
        return result
    if status is None:
        result.notes.append(
            "Could not reach the provider to check the key. Check the base URL and your network; the settings were saved."
        )
        return result
    if check.firewall:
        result.notes.append(_FIREWALL + " The settings were saved.")
        return result
    if status >= 500:
        result.notes.append(
            f"The provider is not working right now (HTTP {status}), so the key could not be checked. The settings were saved.{check.explanation}"
        )
        return result
    if rejected == 2:
        result.reject_key()
        return result
    if status in (404, 405):
        result.endpoint_available = False
        result.notes.append(
            f"This address answered with a web page, not the {protocol_label} API. Check the base URL; it usually ends with /v1."
            if check.web_page
            else f"This provider does not offer the {protocol_label} API to your key. Choose another provider API.{check.explanation}"
            if check.explanation
            else f"This provider has no {protocol_label} endpoint at this address. Check the base URL or choose another protocol."
        )
    elif style is not None:
        result.endpoint_available, result.auth_mode = True, style
    models_style = result.auth_mode
    if models_style is None:
        # No endpoint to check the key against: the model list decides.
        models_style, status, rejected = check.attempt("GET", models_url, {}, None)
        if result.official_client_only:
            return result
        if rejected == 2:
            result.reject_key()
            return result
        result.auth_mode = models_style
    else:
        status, raw = check.request("GET", models_url, _headers(models_style, token, check.messages))
        if _web_page(raw):
            status = 404
    if status == 200:
        result.models_available = True
        if result.endpoint_available and _empty_list(raw):
            result.lists_no_models = True
            result.notes.append(
                f"This provider lists no models for the {protocol_label} API. If a model is not found, choose another provider API."
            )
    elif status in (404, 405):
        result.models_available = False
        result.notes.append("This provider has no model list. Enter the model ID yourself.")
    return result


def _address_guesses(base_url: str) -> list[str]:
    """The address as entered (without an endpoint), then with the usual API prefixes."""
    base = base_url.strip().rstrip("/")
    for suffix in ("/chat/completions", "/responses", "/messages", "/models"):
        base = base.removesuffix(suffix)
    if re.search(r"/v\d+$", base):
        return [base]
    return [base, base + "/v1", base + "/api/v1"]


def find_api(
    base_url: str,
    token: str,
    labels: dict[str, str],
    probe_urls: Callable[[str, str], tuple[str, str]],
    probe: Callable[..., ProbeResult] = check_connection,
) -> tuple[str, str | None, ProbeResult]:
    """Find which API a provider offers: ``(base URL, protocol or None, what was learned)``.

    ``labels`` lists the protocols, best first. Only when nothing answers at the
    address as entered are the usual prefixes tried. Never generates text.
    """
    guesses = _address_guesses(base_url)
    usual = guesses[min(1, len(guesses) - 1)]  # With /v1, unless the address has a version.
    learned: list[ProbeResult] = []
    for base in guesses:

        def check(protocol: str, base: str = base) -> ProbeResult:
            return probe(*probe_urls(base, protocol), token, protocol_label=labels[protocol])

        with ThreadPoolExecutor(len(labels)) as pool:
            results = dict(zip(labels, pool.map(check, labels), strict=True))
        available = [(protocol, result) for protocol, result in results.items() if result.endpoint_available]
        if available:
            # An API without models may exist at the address and still serve none of them.
            protocol, result = next((item for item in available if not item[1].lists_no_models), available[0])
            return base, protocol, result
        # A refused key, a busy provider or no network: another address would not help.
        for result in results.values():
            if result.endpoint_available is None:
                return usual, None, result
        learned.extend(results.values())
    first = learned[0]
    advice = "Check the base URL in the provider's documentation; it usually ends with /v1."
    first.notes = [f"No supported API was found at this address. {advice}"]
    return usual, None, first
