"""Setup-time connection checks against scripted provider answers; no network."""

import http.client
import io
import json
import urllib.error
from email.message import Message

import pytest

from codexapter.config import Config
from codexapter.connection_probe import USER_AGENT, check_connection, friendly_http_error
from codexapter.errors import ConfigError as ClaudapterError
from codexapter.retry_log import RetryLog, show_report
from codexapter.web import detect_connection, probe_urls

NATIVE = "responses"


def provider(models, endpoint):
    """An opener answering GET models by auth style and POST endpoint with one status."""
    calls = []

    def opener(request, timeout):
        style = "api_key" if request.get_header("X-api-key") else "bearer"
        calls.append((request.get_method(), request.full_url, style))
        answers = models if request.get_method() == "GET" else endpoint
        status, body = answers[style] if isinstance(answers, dict) else answers
        if status == 200:
            return _Response(200, body)
        raise urllib.error.HTTPError(
            request.full_url, status, "error", Message(), io.BytesIO(json.dumps(body).encode())
        )

    return opener, calls


class _Response(io.BytesIO):
    def __init__(self, status, body):
        super().__init__(json.dumps(body).encode())
        self.status = status


OK = (200, {"data": [{"id": "m"}]})
BAD_KEY = (401, {"error": {"message": "Invalid API key"}})
OFFICIAL_ONLY = (401, {"error": {"message": "unauthorized client detected, contact support"}})
INVALID_BODY = (400, {"error": {"message": "model field is required"}})


def test_bearer_is_used_when_it_works():
    opener, calls = provider({"bearer": OK, "api_key": BAD_KEY}, INVALID_BODY)
    result = check_connection(
        "https://p.test/v1/models",
        "https://p.test/v1/messages",
        "k",
        protocol_label="Anthropic Messages",
        opener=opener,
    )
    assert (result.auth_mode, result.models_available, result.endpoint_available, result.notes) == (
        "bearer",
        True,
        True,
        [],
    )
    assert [style for method, _, style in calls if method == "GET"] == ["bearer"]


def test_x_api_key_is_the_fallback():
    opener, _ = provider({"bearer": BAD_KEY, "api_key": OK}, {"bearer": BAD_KEY, "api_key": INVALID_BODY})
    result = check_connection(
        "https://p.test/v1/models",
        "https://p.test/v1/messages",
        "k",
        protocol_label="Anthropic Messages",
        opener=opener,
    )
    assert result.auth_mode == "api_key" and not result.key_rejected


def test_key_rejected_by_both_styles():
    # A public model list (OpenRouter's) accepts any key; the endpoint does not.
    opener, _ = provider({"bearer": OK, "api_key": OK}, BAD_KEY)
    result = check_connection(
        "https://p.test/v1/models",
        "https://p.test/v1/messages",
        "k",
        protocol_label="Anthropic Messages",
        opener=opener,
    )
    assert result.key_rejected and "rejected this API key" in result.notes[-1]


def test_official_client_only_provider():
    opener, calls = provider({"bearer": OFFICIAL_ONLY, "api_key": OFFICIAL_ONLY}, OFFICIAL_ONLY)
    result = check_connection(
        "https://p.test/v1/models",
        "https://p.test/v1/messages",
        "k",
        protocol_label="Anthropic Messages",
        opener=opener,
    )
    assert result.official_client_only and result.auth_mode is None and "official CLIs" in result.notes[0]
    assert len(calls) == 1  # Nothing else is tried.


def test_model_list_decides_when_the_endpoint_is_missing():
    opener, _ = provider({"bearer": BAD_KEY, "api_key": OK}, (404, {}))
    result = check_connection(
        "https://p.test/v1/models", "https://p.test/v1/responses", "k", protocol_label="Responses", opener=opener
    )
    assert (result.auth_mode, result.endpoint_available, result.models_available) == ("api_key", False, True)


def test_missing_model_list_and_wrong_protocol_are_explained():
    opener, _ = provider({"bearer": (404, {}), "api_key": (404, {})}, (404, {}))
    result = check_connection(
        "https://p.test/v1/models", "https://p.test/v1/responses", "k", protocol_label="Responses", opener=opener
    )
    assert result.models_available is False and result.endpoint_available is False
    assert any("no model list" in note for note in result.notes)
    assert any("no Responses endpoint" in note for note in result.notes)


def test_unreachable_provider_is_saved_with_a_note():
    def offline(request, timeout):
        raise urllib.error.URLError(ConnectionRefusedError())

    result = check_connection(
        "https://p.test/v1/models",
        "https://p.test/v1/messages",
        "k",
        protocol_label="Anthropic Messages",
        opener=offline,
    )
    assert result.auth_mode is None and "Could not reach" in result.notes[0]


def test_probe_urls_match_codex_and_the_gateway():
    assert probe_urls("https://openrouter.ai/api/v1", "responses") == (
        "https://openrouter.ai/api/v1/models",
        "https://openrouter.ai/api/v1/responses",
    )
    assert probe_urls("https://integrate.api.nvidia.com/v1", "chat") == (
        "https://integrate.api.nvidia.com/v1/models",
        "https://integrate.api.nvidia.com/v1/chat/completions",
    )


def test_detect_connection_moves_x_api_key_providers_to_the_gateway():
    body = {
        "id": "demo",
        "base_url": "https://p.test/v1",
        "protocol": "responses",
        "auth_mode": "auto",
        "execution_mode": "direct",
        "api_key": "k",
    }

    def probe_for(models, endpoint):
        opener, _ = provider(models, endpoint)
        return lambda *args, **kwargs: check_connection(*args, **kwargs, opener=opener)

    resolved, notes = detect_connection(
        Config(), body, probe_for({"bearer": OK, "api_key": OK}, {"bearer": INVALID_BODY, "api_key": INVALID_BODY})
    )
    assert (resolved["auth_mode"], resolved["execution_mode"], notes) == ("bearer", "direct", [])
    resolved, notes = detect_connection(
        Config(), body, probe_for({"bearer": BAD_KEY, "api_key": OK}, {"bearer": BAD_KEY, "api_key": INVALID_BODY})
    )
    assert (resolved["auth_mode"], resolved["execution_mode"]) == ("api_key", "gateway") and "x-api-key" in notes[-1]
    official = {**body, "execution_mode": "gateway"}
    resolved, _ = detect_connection(
        Config(), official, probe_for({"bearer": OFFICIAL_ONLY, "api_key": OFFICIAL_ONLY}, OFFICIAL_ONLY)
    )
    assert resolved["execution_mode"] == "direct"
    with pytest.raises(ClaudapterError, match="rejected this API key"):
        detect_connection(Config(), body, probe_for({"bearer": OK, "api_key": OK}, BAD_KEY))


def test_official_client_only_provider_gets_the_native_api_and_direct_mode():
    # A user who picks another API for such a provider (AgentRouter) would
    # otherwise stay on the gateway, which the provider rejects at run time.
    opener, _ = provider({"bearer": OFFICIAL_ONLY, "api_key": OFFICIAL_ONLY}, OFFICIAL_ONLY)
    body = {
        "id": "agentrouter",
        "base_url": "https://p.test/v1",
        "protocol": "chat",
        "auth_mode": "auto",
        "execution_mode": "gateway",
        "api_key": "k",
    }
    resolved, notes = detect_connection(
        Config(), body, lambda *args, **kwargs: check_connection(*args, **kwargs, opener=opener)
    )
    assert (resolved["protocol"], resolved["execution_mode"]) == ("responses", "direct")
    assert any("official CLIs" in note for note in notes) and "Responses" in notes[-1]


def test_a_website_at_the_address_is_not_taken_for_the_api():
    page = b"<!doctype html>\n<html><head><title>Provider</title></head></html>"

    class Page(io.BytesIO):
        status = 200

    def opener(request, timeout):
        return Page(page)

    result = check_connection(
        "https://p.test/models", "https://p.test/responses", "k", protocol_label="Responses", opener=opener
    )
    assert result.auth_mode is None and result.endpoint_available is False and result.models_available is False
    assert "web page" in result.notes[0] and "/v1" in result.notes[0]


def _check(opener):
    return check_connection(
        "https://p.test/v1/models", "https://p.test/v1/responses", "k", protocol_label="Responses", opener=opener
    )


def test_checks_carry_the_launchers_own_name():
    # Cloudflare blocks Python's default name at several providers.
    seen = set()
    answer, _ = provider(OK, INVALID_BODY)

    def opener(request, timeout):
        seen.add(request.get_header("User-agent"))
        return answer(request, timeout)

    _check(opener)
    assert seen == {USER_AGENT} and USER_AGENT.startswith("codexapter/")


def test_a_website_firewall_is_not_reported_as_a_bad_key():
    def opener(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 403, "error", Message(), io.BytesIO(b"error code: 1010"))

    result = _check(opener)
    assert not result.key_rejected and "firewall" in result.notes[-1]
    assert "firewall" in friendly_http_error(403, b"error code: 1010")


@pytest.mark.parametrize(
    "answer",
    [
        (400, {"error": {"code": "chat_completions_disabled", "message": "use /v1/responses"}}),
        (403, {"error": {"type": "permission_error", "message": "use /v1/responses"}}),
    ],
)
def test_an_api_the_provider_switched_off_is_named_with_its_reason(answer):
    opener, _ = provider(OK, answer)
    result = _check(opener)
    assert (result.auth_mode, result.key_rejected, result.endpoint_available) == ("bearer", False, False)
    assert "Choose another provider API" in result.notes[0] and "use /v1/responses" in result.notes[0]


def test_a_paused_provider_is_reported_in_its_own_words():
    paused = (503, {"error": {"code": "service_paused", "message": "paused until next month"}})
    opener, _ = provider(paused, paused)
    result = _check(opener)
    assert not result.key_rejected and "paused until next month" in result.notes[-1]
    assert "paused until next month" in friendly_http_error(503, json.dumps(paused[1]).encode())
    echoed = json.dumps({"error": {"message": "bad key sk-abc"}}).encode()
    assert "sk-abc" not in friendly_http_error(503, echoed)


def _site(answers, rejects=()):
    """An opener for whole addresses: anything not listed is a 404."""

    def opener(request, timeout):
        status, body = answers.get(request.full_url, (404, {"detail": "Not Found"}))
        if request.full_url in rejects:
            status, body = BAD_KEY
        if status == 200:
            return _Response(200, body)
        raise urllib.error.HTTPError(
            request.full_url, status, "error", Message(), io.BytesIO(json.dumps(body).encode())
        )

    return lambda *args, **kwargs: check_connection(*args, **kwargs, opener=opener)


def _automatic(base_url, answers, **extra):
    body = {"id": "demo", "base_url": base_url, "protocol": "auto", "auth_mode": "auto", "api_key": "k", **extra}
    return detect_connection(Config(), body, _site(answers))


ALL = {f"https://p.test/v1/{path}": INVALID_BODY for path in ("messages", "chat/completions", "responses")}


def test_automatic_uses_responses_only_when_it_is_complete_or_alone():
    assert _automatic("https://p.test/v1", ALL)[0]["protocol"] == "chat"
    answers = {**ALL, "https://p.test/v1/responses/compact": (400, {"error": "Invalid path"})}
    assert _automatic("https://p.test/v1", answers)[0]["protocol"] == "chat"
    alone = {"https://p.test/v1/responses": INVALID_BODY}
    assert _automatic("https://p.test/v1", alone)[0]["protocol"] == "responses"


def test_automatic_prefers_the_api_the_cli_speaks():
    answers = {**ALL, "https://p.test/v1/responses/compact": INVALID_BODY}
    resolved, notes = _automatic("https://p.test/v1", answers, execution_mode="direct")
    assert (resolved["protocol"], resolved["execution_mode"]) == (NATIVE, "direct")
    assert "Found the" in notes[0]


@pytest.mark.parametrize(
    "entered", ["https://p.test", "https://p.test/", "https://p.test/v1", "https://p.test/v1/chat/completions"]
)
def test_automatic_finds_the_only_api_and_its_address(entered):
    answers = {"https://p.test/v1/chat/completions": INVALID_BODY}
    resolved, _ = _automatic(entered, answers, execution_mode="direct")
    assert (resolved["base_url"], resolved["protocol"]) == ("https://p.test/v1", "chat")
    assert (resolved["auth_mode"], resolved["execution_mode"]) == ("bearer", "gateway")


def test_a_404_about_the_model_still_means_the_api_exists():
    answers = {"https://p.test/v1/chat/completions": (404, {"error": "Model not found"})}
    assert _automatic("https://p.test/v1", answers)[0]["protocol"] == "chat"


def test_a_404_that_lists_the_known_endpoints_is_not_an_api():
    message = "Unknown endpoint. This API serves /v1/chat/completions and /v1/models"
    answers = {
        "https://p.test/v1/responses": (404, {"error": {"message": message}}),
        "https://p.test/v1/messages": (404, {"error": {"message": message}}),
        "https://p.test/v1/chat/completions": INVALID_BODY,
    }
    assert _automatic("https://p.test/v1", answers)[0]["protocol"] == "chat"


def test_success_that_says_not_found_and_redirects_are_not_an_api():
    hidden = (200, {"code": 500, "msg": "404 NOT_FOUND", "success": False})
    answers = {f"https://p.test/{path}": hidden for path in ("chat/completions", "responses", "messages")}
    answers["https://p.test/v1/responses"] = (301, {})
    answers["https://p.test/v1/chat/completions"] = INVALID_BODY
    resolved, _ = _automatic("https://p.test", answers)
    assert (resolved["base_url"], resolved["protocol"]) == ("https://p.test/v1", "chat")


def test_automatic_reports_what_it_could_not_find():
    resolved, notes = _automatic("https://p.test/v1", {})
    assert resolved["protocol"] == NATIVE and "No supported API was found" in notes[0]
    resolved, notes = _automatic("https://p.test/v1", {}, api_key="")
    assert resolved["protocol"] == NATIVE and "Without an API key" in notes[0]
    with pytest.raises(ClaudapterError, match="rejected this API key"):
        _automatic("https://p.test/v1", {url: BAD_KEY for url in ALL})


def test_automatic_keeps_official_client_only_providers_on_direct():
    resolved, _ = _automatic("https://p.test/v1", {url: OFFICIAL_ONLY for url in ALL}, execution_mode="gateway")
    assert (resolved["protocol"], resolved["execution_mode"]) == (NATIVE, "direct")


def test_session_report_names_what_was_left_out_and_what_to_do(tmp_path, capsys):
    log = RetryLog(tmp_path / "retry.log")
    show_report(log)
    show_report(None)
    assert capsys.readouterr().err == ""
    log("adapted: the provider refused a request (Bad); it accepted it without cache hints, tool options")
    log("adapted: the provider does not accept cache hints; left out from now on")
    log("POST /v1/messages: not retried: billing (HTTP 429): Daily limit reached")
    show_report(log)
    printed = capsys.readouterr()
    assert printed.out == ""
    assert "does not support: cache hints." in printed.err
    assert "Daily limit reached" in printed.err and "no credit or free requests left" in printed.err


def test_the_report_names_pictures_the_model_did_not_see(tmp_path, capsys):
    log = RetryLog(tmp_path / "retry.log")
    log("adapted: the provider fails on pictures and files at the moment; left out for 10 minutes")
    show_report(log)
    printed = capsys.readouterr().err
    assert "the model answered without seeing it" in printed and "optional features" not in printed


@pytest.mark.parametrize("answer", [http.client.BadStatusLine("x"), http.client.IncompleteRead(b"")])
def test_an_unreadable_answer_counts_as_unreachable(answer):
    def opener(request, timeout):
        raise answer

    models_url, endpoint_url = "https://p.test/v1/models", "https://p.test/v1/x"
    result = check_connection(models_url, endpoint_url, "fake", protocol_label="X", opener=opener)
    assert result.auth_mode is None
    assert "Could not reach the provider" in result.notes[0]


@pytest.mark.parametrize("raw", [b"[" * 4096, b"null", b'{"error":{"code":5,"type":[],"message":{}}}', b"\xff"])
@pytest.mark.parametrize("status", [200, 204, 307, 400, 403, 404, 418, 503])
def test_no_answer_can_break_the_check(raw, status):
    def opener(request, timeout):
        response = _Response(status, None)
        response.read = lambda size: raw
        return response

    result = check_connection("https://p.test/models", "https://p.test/x", "k", protocol_label="API", opener=opener)
    assert all(isinstance(note, str) for note in result.notes)
    assert friendly_http_error(status, raw)


def test_half_an_emoji_in_a_provider_message_can_be_shown():
    message = friendly_http_error(503, b'{"error":{"message":"busy \\ud83d"}}')
    assert "busy ?" in message


def test_automatic_skips_an_api_that_lists_no_models():
    empty = {"data": [], "has_more": False}

    def opener(request, timeout):
        messages = request.get_header("Anthropic-version") is not None
        if request.get_method() == "GET":
            return _Response(200, empty if messages else OK[1])
        raise urllib.error.HTTPError(request.full_url, 400, "error", Message(), io.BytesIO(b"{}"))

    def probe(*args, **kwargs):
        return check_connection(*args, **kwargs, opener=opener)

    body = {"id": "demo", "base_url": "https://p.test/v1", "protocol": "auto", "auth_mode": "auto", "api_key": "k"}
    resolved, notes = detect_connection(Config(), body, probe)
    assert resolved["protocol"] not in ("messages", "anthropic_messages")
    assert not any("lists no models" in note for note in notes)
    # When the user chose that API, the page says why models may not be found.
    result = probe("https://p.test/v1/models", "https://p.test/v1/messages", "k", protocol_label="Messages")
    assert result.lists_no_models and "choose another provider API" in result.notes[0]


@pytest.mark.parametrize(
    ("status", "message", "said"),
    [
        (401, "unauthorized client detected", "only accepts its official CLIs"),
        (401, "bad key", "rejected the API key"),
        (402, "", "no credit or quota left"),
        (403, "Insufficient balance", "no credit or quota left"),
        (429, "insufficient quota", "no credit or quota left"),
        (429, "slow down", "rate limiting"),
        (404, "", "no model list"),
        (307, "", "was not forwarded"),
        (503, "maintenance", "maintenance"),
        (418, "", "HTTP 418"),
    ],
)
def test_every_refusal_says_what_to_do(status, message, said):
    assert said in friendly_http_error(status, json.dumps({"error": {"message": message}}).encode())


@pytest.mark.parametrize(
    "error",
    [
        {"message": "Insufficient balance"},
        {"message": "the quota is used up", "code": "insufficient_user_quota"},
        {"message": "用户额度不足, 剩余额度: 0"},
    ],
)
@pytest.mark.parametrize("status", [401, 402, 403])
def test_an_empty_account_is_not_a_bad_key(status, error):
    answer = (status, {"error": error})
    opener, _ = provider(answer, answer)
    result = check_connection(
        "https://p.test/v1/models", "https://p.test/v1/chat/completions", "k", protocol_label="Chat", opener=opener
    )
    assert (result.key_rejected, result.auth_mode, result.endpoint_available) == (False, "bearer", True)
    assert [note for note in result.notes if "no credit left" in note] == result.notes


def test_a_key_refused_only_by_the_model_list_is_a_bad_key():
    opener, _ = provider(BAD_KEY, (404, {"error": {"message": "no such page"}}))
    result = check_connection(
        "https://p.test/v1/models", "https://p.test/v1/chat/completions", "k", protocol_label="Chat", opener=opener
    )
    assert result.key_rejected
