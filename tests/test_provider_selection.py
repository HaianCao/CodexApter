"""Which provider and model a command line selects, and the ID Codex is given."""

import pytest

from codexapter.config import Config, Defaults, ModelAlias, Provider
from codexapter.errors import ConfigError
from codexapter.launcher import codex_provider_id


def config(default_model="model-a", b_model="model-b"):
    return Config(
        defaults=Defaults(provider="a", model=default_model),
        providers={
            "a": Provider("a", "A", "https://a.invalid/v1"),
            "b": Provider("b", "B", "https://b.invalid/v1", default_model=b_model),
        },
        models={"fast": ModelAlias("fast", "b", "model-b-fast")},
    )


@pytest.mark.parametrize(
    "arguments,expected",
    [
        ((None, None), ("a", "model-a")),
        (("b", None), ("b", "model-b")),
        ((None, "fast"), ("b", "model-b-fast")),
        (("b", "fast"), ("b", "model-b-fast")),
        (("b", "typed"), ("b", "typed")),
    ],
)
def test_selection(arguments, expected):
    provider, model, _ = config().resolve(*arguments, None)
    assert (provider.id, model) == expected


def test_default_alias_names_its_own_provider():
    selected = config(default_model="fast")
    assert selected.resolve(None, None, None)[:2] == (selected.providers["b"], "model-b-fast")
    with pytest.raises(ConfigError, match="No model selected for A"):
        selected.resolve("a", None, None)


def test_another_providers_model_is_never_guessed():
    with pytest.raises(ConfigError, match="No model selected for B"):
        config(b_model=None).resolve("b", None, None)
    with pytest.raises(ConfigError, match="belongs to provider"):
        config().resolve("a", "fast", None)


@pytest.mark.parametrize("name,seen", [("openai", "openai-ca"), ("ollama", "ollama-ca"), ("openrouter", "openrouter")])
def test_ids_codex_reserves_are_renamed_for_codex_only(name, seen):
    assert codex_provider_id(name) == seen
