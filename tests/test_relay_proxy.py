"""A system proxy must not capture the CLI's connection to the loopback relay."""

import pytest

from codexapter import launcher
from codexapter.config import Config, Provider, SecretReference


@pytest.mark.parametrize("relay", [None, "http://127.0.0.1:8765/v1"])
def test_relay_is_reached_without_the_proxy(monkeypatch, tmp_path, relay):
    monkeypatch.setattr("codexapter.command.shutil.which", lambda _: "codex.exe")
    monkeypatch.setenv("CODEX_CA_ENV_FILE", str(tmp_path / ".env"))
    monkeypatch.setenv("P_TOKEN", "synthetic")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.test:8080")
    monkeypatch.setenv("NO_PROXY", "internal.test")
    provider = Provider("openai", "P", "https://p.invalid/v1", auth_secret_ref="s")
    config = Config(
        providers={"openai": provider}, secrets={"s": SecretReference("s", env_var="P_TOKEN")}, path=tmp_path / "c.toml"
    )
    argv, env = launcher.build_invocation(config, provider, "m", "medium", [], relay_url=relay)
    assert ("127.0.0.1" in env["NO_PROXY"].split(",")) is (relay is not None)
    assert "internal.test" in env["NO_PROXY"] and env["HTTPS_PROXY"] == "http://proxy.test:8080"
    # Codex reserves "openai", so every setting must use the renamed ID.
    assert 'model_provider="openai-ca"' in argv
    assert not any("model_providers.openai." in value for value in argv)
