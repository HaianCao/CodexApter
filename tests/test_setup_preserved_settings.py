"""Settings the page does not show survive an edit, or are dropped when the new API cannot carry them."""

import json
import queue
import re
import threading
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from codexapter.config import Config, Provider, load
from codexapter.web import _APP, serve


@pytest.fixture
def save(tmp_path):
    """Start setup with one provider and return a function that posts an edit."""
    provider = Provider("demo", "Demo", "https://one.test/v1", protocol="messages", execution_mode="gateway")
    provider.auth_mode = "api_key"
    provider.gateway_runtime = {"retry_attempts": 2}
    provider.gateway_limits = {"timeout": 60}
    provider.capabilities_file = "checks.json"
    provider.upstream_reasoning = "disabled"
    config = Config(providers={"demo": provider}, path=tmp_path / "config.toml")
    opened = queue.Queue()
    with patch("codexapter.web.webbrowser.open", side_effect=opened.put):
        thread = threading.Thread(target=serve, args=(config,), daemon=True)
        thread.start()
        url = opened.get(timeout=5)
    page = urlopen(url, timeout=5).read().decode()
    token = re.search(r"const SESSION_TOKEN = '([^']+)'", page)[1]

    def post(**changes):
        body = {"id": "demo", "display_name": "Demo", "base_url": "https://one.test/v1", **changes}
        request = Request(
            url.split("?")[0] + "api/provider",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", _APP["header"]: token},
        )
        with urlopen(request, timeout=5):
            return load(config.path).providers["demo"]

    return post


def test_an_edit_keeps_hidden_settings(save):
    saved = save(display_name="Renamed", protocol="messages", model_limits={"context_window": 9000})
    assert (saved.display_name, saved.auth_mode, saved.execution_mode) == ("Renamed", "api_key", "gateway")
    assert saved.gateway_runtime == {"retry_attempts": 2} and saved.gateway_limits == {"timeout": 60}
    assert (saved.capabilities_file, saved.upstream_reasoning) == ("checks.json", "disabled")


@pytest.mark.parametrize("protocol", ["chat", "responses", "messages"])
def test_every_api_change_can_be_saved(save, protocol):
    saved = save(protocol=protocol)
    assert (saved.protocol, saved.execution_mode) == (protocol, "gateway")
    assert saved.gateway_runtime == {"retry_attempts": 2}


def test_a_direct_connection_drops_gateway_settings(save):
    saved = save(protocol=_APP["native"], execution_mode="direct", auth_mode="bearer")
    assert saved.execution_mode == "direct"
    assert not saved.gateway_runtime and not saved.gateway_limits and not saved.capabilities_file
    assert saved.upstream_reasoning == "auto"


def test_settings_of_one_api_do_not_block_another(save):
    assert save(protocol="messages", messages_system_models=["m"], client_tool_search="function").messages_system_models
    saved = save(protocol="chat", public_reasoning=True, upstream_reasoning="provider_default")
    assert not saved.messages_system_models and saved.public_reasoning and saved.client_tool_search == "function"
    saved = save(protocol="responses")
    assert not saved.public_reasoning and saved.client_tool_search == "reject"


def test_a_broken_key_reference_gets_an_answer(tmp_path):
    provider = Provider("demo", "Demo", "https://one.test/v1", auth_secret_ref="missing")
    config = Config(providers={"demo": provider}, path=tmp_path / "config.toml")
    opened = queue.Queue()
    with patch("codexapter.web.webbrowser.open", side_effect=opened.put):
        threading.Thread(target=serve, args=(config,), daemon=True).start()
        url = opened.get(timeout=5)
    token = url.split("token=")[1]
    request = Request(url.split("?")[0] + "api/models?provider=demo", headers={_APP["header"]: token})
    with pytest.raises(HTTPError) as refused:
        urlopen(request, timeout=5)
    assert refused.value.code == 400
    assert "invalid secret reference" in refused.value.read().decode()
