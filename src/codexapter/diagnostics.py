"""The live checks behind ``codex-ca doctor``."""

from __future__ import annotations

import json
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.request import Request

from .catalog import _open, fetch_models
from .config import Config, Provider
from .connection_probe import USER_AGENT
from .credentials import resolve_token
from .errors import AdapterError


def probe_responses(config: Config, provider: Provider, model: str, *, timeout: float = 20.0) -> str:
    """Send one small, non-streaming text request; this does not test tools or SSE."""
    if provider.protocol != "responses":
        return f"SKIP: configured protocol is '{provider.protocol}', not Responses."
    try:
        token = resolve_token(config, provider)
    except (AdapterError, OSError) as exc:
        return f"SKIP: credentials unavailable ({exc})."

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "User-Agent": USER_AGENT,
    }
    if token:
        headers["x-api-key" if provider.auth_mode == "api_key" else "Authorization"] = (
            token if provider.auth_mode == "api_key" else f"Bearer {token}"
        )
    body = json.dumps(
        {"model": model, "input": "Reply with exactly: pong", "stream": False, "max_output_tokens": 16}
    ).encode("utf-8")
    request = Request(f"{provider.base_url.rstrip('/')}/responses", data=body, headers=headers, method="POST")
    try:
        with _open(request, timeout=timeout) as response:
            raw = response.read(65537)
            if len(raw) > 65536:
                return "FAIL: probe response exceeded its size limit."
            payload = json.loads(raw.decode("utf-8"))
    except HTTPError as exc:
        exc.close()
        return f"FAIL: HTTP {exc.code} from /responses."
    except (OSError, HTTPException) as exc:
        return f"FAIL: {type(exc).__name__}."
    except (ValueError, RecursionError):
        return "FAIL: endpoint did not return valid JSON."
    if not isinstance(payload, dict) or not isinstance(payload.get("output"), list):
        return "FAIL: HTTP success, but response is not a Responses object (missing output list)."
    return "OK: the provider answered."


def doctor(config: Config, provider: Provider, model: str, *, allow_live: bool = False) -> list[tuple[str, str]]:
    rows: list[tuple[str, str]] = [("Config schema", "OK"), ("Model", model)]
    try:
        resolve_token(config, provider)
        rows.append(("Credentials", "OK"))
    except (AdapterError, OSError) as exc:
        rows.append(("Credentials", f"FAIL: {exc}"))
    if not allow_live:
        rows.append(("Provider", "Not contacted. Add --allow-live to send test requests, which may cost money."))
        return rows
    if provider.discovery.enabled:
        try:
            models = fetch_models(config, provider)
            rows.append(("Model discovery", f"OK ({len(models)} models)"))
        except (AdapterError, OSError) as exc:
            rows.append(("Model discovery", f"WARN: {exc}"))
    else:
        rows.append(("Model discovery", "Unavailable (manual model IDs allowed)"))
    rows.append(("Test request", probe_responses(config, provider, model)))
    return rows
