"""Start Codex with a provider, directly or through the local gateway."""

from __future__ import annotations

import os
import secrets
import subprocess
from pathlib import Path
from typing import Any

from .agent_models import agent_overrides
from .catalog import cached_model_limits, cached_model_names
from .command import command_prefix, find_program, foreground_child
from .config import (
    Config,
    Provider,
    cache_path,
    config_path,
    retry_policy,
    validate_auth_mode,
    validate_base_url,
    validate_capability_settings,
    validate_client_tool_search,
    validate_model_limits,
    validate_public_reasoning,
)
from .credentials import resolve_token
from .errors import LaunchError
from .gateway_options import runtime_options, session_options, validate_gateway_limits
from .harness import cross_protocol_overrides, detect_version, exec_flags, schema_supported
from .mcp import codex_overrides, load_servers
from .model_catalog import catalog_override
from .provider_url import bypass_loopback_proxy
from .retry_log import RetryLog, show_report
from .settings_store import user_path
from .subagents import subagent_overrides
from .toml_text import toml_value

# Codex refuses to start when a custom provider uses one of its built-in IDs.
_RESERVED_PROVIDER_IDS = frozenset({"openai", "ollama", "lmstudio"})
#: Pictures and PDFs travel inside every request; Anthropic accepts 32 MB as well.
MAX_REQUEST_BYTES = 32 * 1024 * 1024


def codex_provider_id(provider_id: str) -> str:
    """The ID Codex sees; it stays the configured one unless Codex reserves it."""
    return f"{provider_id}-ca" if provider_id in _RESERVED_PROVIDER_IDS else provider_id


def _retry_idle_ms(policy) -> int:
    """Codex's stream idle timeout must outlast the retry waits."""
    waits = min(policy.max_total_seconds, policy.max_retries * policy.delay_seconds * (1 + policy.jitter))
    return int((waits + 300) * 1000)


def _described_models(config, provider, model, window, reasoning, prefix, token) -> Path | None:
    """Tell Codex about the session's models (see ``auto_catalog``)."""
    if provider.client_tool_search == "function":
        return None  # That option relies on the tool search Codex offers for unknown models.
    from .auto_catalog import automatic_catalog

    windows = {model: window}
    agent_model = provider.agent_models.get("default")
    if agent_model and agent_model != model:
        limits = cached_model_limits(config, provider, agent_model, token=token)
        windows[agent_model] = limits.get("context_window_tokens")
    return automatic_catalog(prefix, windows, reasoning)


def _check_provider(provider: Provider) -> str:
    """Refuse settings the connection cannot carry; returns the checked base URL."""
    base_url = validate_base_url(provider.base_url)
    validate_auth_mode(provider.auth_mode, provider.execution_mode)
    validate_client_tool_search(provider.client_tool_search, provider.protocol, provider.execution_mode)
    validate_public_reasoning(provider.public_reasoning, provider.protocol, provider.execution_mode)
    validate_capability_settings(
        provider.capabilities_file, provider.require_verified_capabilities, provider.execution_mode
    )
    if provider.upstream_reasoning not in ("auto", "provider_default", "disabled", "openrouter_disabled") or (
        provider.execution_mode != "gateway" and provider.upstream_reasoning not in ("auto", "provider_default")
    ):
        raise LaunchError("An explicit upstream reasoning policy requires gateway mode.")
    return base_url


def _child_environment(
    config: Config,
    provider: Provider,
    token: str | None,
    direct_url: str,
    gateway_url: str | None,
    gateway_token: str | None,
) -> tuple[dict[str, str], str, str]:
    """Codex's environment, the address it calls and the variable that holds its key."""
    if not provider.auth_secret_ref:
        raise LaunchError(f"Provider '{provider.id}' needs an API-key secret reference.")
    key_name = config.secrets[provider.auth_secret_ref].env_var
    if not key_name:
        raise LaunchError(f"Provider '{provider.id}' has no environment variable for its API key.")
    env = os.environ.copy()
    if provider.execution_mode == "gateway":
        if not gateway_url or not gateway_token:
            raise LaunchError("Gateway mode requires a running local Protoverta gateway.")
        env.pop(key_name, None)  # Only the gateway needs the provider's key.
        env["CODEX_CA_GATEWAY_TOKEN"] = gateway_token
        bypass_loopback_proxy(env)
        return env, gateway_url.rstrip("/") + "/v1", "CODEX_CA_GATEWAY_TOKEN"
    if provider.protocol != "responses" or provider.execution_mode not in {"direct", "auto"}:
        raise LaunchError(f"Provider '{provider.id}' needs gateway mode for protocol '{provider.protocol}'.")
    if token:
        env[key_name] = token
    return env, direct_url, key_name


def build_invocation(
    config: Config,
    provider: Provider,
    model: str,
    reasoning: str,
    extra: list[str],
    *,
    gateway_url: str | None = None,
    gateway_token: str | None = None,
    relay_url: str | None = None,
) -> tuple[list[str], dict[str, str]]:
    """The command line and environment that start Codex with this provider."""
    configured_base_url = _check_provider(provider)
    executable = find_program("codex")
    if not executable:
        raise LaunchError("Codex CLI was not found on PATH. Install it and verify with: codex --version")
    try:
        prefix = command_prefix(executable, "codex", "@openai/codex")
    except ValueError as exc:
        raise LaunchError(str(exc)) from None
    token = resolve_token(config, provider)
    env, base_url, env_name = _child_environment(
        config, provider, token, relay_url or configured_base_url, gateway_url, gateway_token
    )
    if relay_url:
        bypass_loopback_proxy(env)
    # These settings select the configured provider instead of Codex's own OpenAI login. They are
    # passed as a list, never through a shell.
    codex_id = codex_provider_id(provider.id)
    overrides = [
        f"model_provider={toml_value(codex_id, ensure_ascii=True)}",
        f"model_providers.{codex_id}.name={toml_value(provider.display_name, ensure_ascii=True)}",
        f"model_providers.{codex_id}.base_url={toml_value(base_url, ensure_ascii=True)}",
        f"model_providers.{codex_id}.env_key={toml_value(env_name, ensure_ascii=True)}",
        f'model_providers.{codex_id}.wire_api="responses"',
        f"model_providers.{codex_id}.requires_openai_auth=false",
        f"model_providers.{codex_id}.supports_websockets=false",
        f"model_reasoning_effort={toml_value(reasoning, ensure_ascii=True)}",
    ]
    policy = retry_policy(config)
    if policy.enabled and policy.max_retries and (relay_url or provider.execution_mode == "gateway"):
        # One retry layer: the relay or the gateway waits and resends, so
        # Codex's own quick request retries would multiply every cycle.
        overrides.append(f"model_providers.{codex_id}.request_max_retries=0")
        from protoverta.cli_notices import CODEX_STREAM_RETRIES

        # Codex shows a wait as a lost connection, so it needs one reconnect for each.
        overrides.append(f"model_providers.{codex_id}.stream_max_retries={CODEX_STREAM_RETRIES}")
        overrides.append(f"model_providers.{codex_id}.stream_idle_timeout_ms={_retry_idle_ms(policy)}")
    catalog = os.environ.get("CODEX_CA_MODEL_CATALOG")
    overrides.extend(catalog_override(catalog, model, prefix))
    window = validate_model_limits(provider.model_limits).get("context_window")
    if window is None:
        # Not set by the user: take what the provider's model list says.
        window = cached_model_limits(config, provider, model, token=token).get("context_window_tokens")
    if window is not None:
        # Codex otherwise falls back to generic metadata for unknown model IDs.
        overrides.append(f"model_context_window={window}")
    if not catalog and not any("model_catalog_json" in argument for argument in extra):
        described = _described_models(config, provider, model, window, reasoning, prefix, token)
        if described is not None:
            catalog = str(described)
            overrides.append(f"model_catalog_json={toml_value(catalog, ensure_ascii=True)}")
    if provider.execution_mode == "gateway" and schema_supported(detect_version(prefix)):
        # An inherited address of a remote model list must not receive this session's local token.
        overrides.append("features.api_key_model_discovery=false")
    try:
        overrides.extend(codex_overrides(load_servers(os.environ.get("CODEX_CA_MCP_CONFIG"))))
    except ValueError as exc:
        raise LaunchError(str(exc)) from None
    if provider.execution_mode == "gateway" and provider.protocol != "responses":
        overrides.extend(cross_protocol_overrides(prefix))
        overrides.extend(
            subagent_overrides(
                prefix,
                os.environ.get("CODEX_CA_ENABLE_SUBAGENTS"),
                catalog,
                model,
                provider.agent_models,
            )
        )
    overrides.extend(agent_overrides(prefix, provider.agent_models, model, reasoning))
    overrides, extra = exec_flags(prefix, overrides, extra)
    argv = [*prefix, *[piece for setting in overrides for piece in ("-c", setting)], "-m", model, *extra]
    if any(not isinstance(arg, str) or "\0" in arg for arg in argv):
        raise LaunchError("CLI arguments must be strings without NUL characters.")
    return argv, env


def _automatic_reasoning(upstream) -> tuple[str, bool, str | None]:
    """Resolve ``auto`` with the core's route policy.

    Returns (upstream_reasoning, public_reasoning, reasoning_output or None).
    """
    from protoverta.automatic_reasoning import automatic_route_reasoning

    policy, public_text, output = automatic_route_reasoning("responses", upstream.value)
    return policy, public_text, None if output == "reject" else output


def _gateway(config: Config, provider: Provider, model: str | None = None):
    try:
        from protoverta.core import Protocol
        from protoverta.server import GatewayConfig, gateway_session
    except ImportError as exc:
        raise LaunchError(
            "Gateway mode needs a compatible Protoverta build installed in this Python environment."
        ) from exc
    upstream = {"responses": Protocol.RESPONSES, "chat": Protocol.CHAT, "messages": Protocol.MESSAGES}.get(
        provider.protocol
    )
    if upstream is None:
        raise LaunchError(f"Unsupported upstream protocol: {provider.protocol}")
    token = resolve_token(config, provider)
    if not token:
        raise LaunchError(f"No API key is saved for {provider.display_name}. Run codex-ca setup and paste it.")
    try:
        registry_options: dict[str, Any] = {
            "max_body_bytes": MAX_REQUEST_BYTES,
            "adapt_requests": True,
            "cli_notices": True,
        }
        if model is not None:
            from protoverta.model_snapshot import ModelSnapshot, SnapshotModel

            from .agent_models import validate_agent_models

            policy = validate_agent_models(provider.agent_models)
            identifiers = (model,) + ((policy["default"],) if policy.get("policy") == "custom" else ())
            names = cached_model_names(config, provider, identifiers, token=token)
            registry_options["model_snapshot"] = ModelSnapshot(
                provider.base_url,
                upstream,
                tuple(SnapshotModel(mid, names.get(mid, mid)) for mid in dict.fromkeys(identifiers)),
            )
        if provider.agent_models.get("policy") == "custom" and provider.agent_models.get("default") != model:
            registry_options["codex_model_safe_resume"] = True
        registry_options.update(
            runtime_options(provider.gateway_runtime, provider.execution_mode, config.path or config_path())
        )
        policy = retry_policy(config)
        registry_options["retry_log"] = RetryLog(cache_path().parent / "retry.log")
        if policy.enabled and policy.max_retries:
            registry_options["retry_policy"] = policy
        if (
            validate_client_tool_search(provider.client_tool_search, provider.protocol, provider.execution_mode)
            == "function"
        ):
            registry_options["client_tool_search"] = "function"
        registry_options.update(validate_gateway_limits(provider.gateway_limits, provider.execution_mode))
        if validate_public_reasoning(provider.public_reasoning, provider.protocol, provider.execution_mode):
            registry_options["public_reasoning"] = True
        reasoning_policy = provider.upstream_reasoning
        if reasoning_policy == "auto":
            reasoning_policy, public_text, reasoning_output = _automatic_reasoning(upstream)
            if reasoning_output is not None:
                registry_options["reasoning_output"] = reasoning_output
            registry_options["public_reasoning"] = public_text
        capabilities_file, required = validate_capability_settings(
            provider.capabilities_file, provider.require_verified_capabilities, provider.execution_mode
        )
        if capabilities_file:
            from protoverta.capabilities import CapabilityRegistry

            path = user_path(capabilities_file)
            if not path.is_absolute():
                path = (config.path or config_path()).resolve().parent / path
            registry_options.update(capabilities=CapabilityRegistry.load(path), require_verified_capabilities=required)
        gateway = GatewayConfig(
            upstream,
            provider.base_url,
            token,
            secrets.token_urlsafe(32),
            "x-api-key" if validate_auth_mode(provider.auth_mode, provider.execution_mode) == "api_key" else "bearer",
            client_profile="codex" if upstream != Protocol.RESPONSES else "strict",
            default_max_output_tokens=provider.gateway_max_output_tokens,
            upstream_reasoning=reasoning_policy,
            namespace_tools="flatten" if upstream != Protocol.RESPONSES else "reject",
            messages_system_models=tuple(provider.messages_system_models),
            **registry_options,
        )
    except (ImportError, OSError, TypeError, ValueError) as exc:
        raise LaunchError(f"Cannot start the local gateway for {provider.display_name}: {exc}") from exc
    return gateway, gateway_session


def _verify_capabilities(gateway, model: str, reasoning: str) -> None:
    registry = getattr(gateway, "capabilities", None)
    if registry is None:
        return
    features = {"text", "streaming"}
    # public_reasoning only allows reasoning in the answer and does not ask for it, so it needs no
    # check of its own. The route evidence below still includes the setting.
    if gateway.upstream_reasoning == "provider_default":
        features.add("reasoning_effort")
    try:
        report = registry.assess(gateway.upstream_base_url, gateway.upstream_protocol, model, features)
        report.require(verified=gateway.require_verified_capabilities)
        from protoverta.capabilities import route_policies
        from protoverta.evidence_identity import evidence_options

        registry.assess_route(
            gateway.upstream_base_url,
            gateway.upstream_protocol,
            model,
            features,
            source_protocol="responses",
            streaming=True,
            client_profile=gateway.client_profile,
            policies=route_policies(gateway),
            **evidence_options(gateway),
        ).require(
            verified=gateway.require_verified_routes
            or gateway.require_current_evidence
            or gateway.evidence_max_age_days is not None
        )
    except ValueError as exc:
        raise LaunchError(f"Model compatibility check failed: {exc}") from exc


def preflight(config: Config, provider: Provider, model: str, reasoning: str) -> None:
    """Validate launch prerequisites without opening a listener or CLI process."""
    if provider.execution_mode == "gateway":
        gateway, _ = _gateway(config, provider, model)
        _verify_capabilities(gateway, model, reasoning)
        build_invocation(
            config, provider, model, reasoning, [], gateway_url="http://127.0.0.1:0", gateway_token="preflight"
        )
    else:
        build_invocation(config, provider, model, reasoning, [])


def launch(config: Config, provider: Provider, model: str, reasoning: str, extra: list[str]) -> int:
    try:
        if provider.execution_mode == "gateway":
            gateway, gateway_session = _gateway(config, provider, model)
            _verify_capabilities(gateway, model, reasoning)
            with (
                session_options(config.path or config_path(), provider) as observer_options,
                gateway_session(gateway, **observer_options) as origin,
            ):
                argv, env = build_invocation(
                    config, provider, model, reasoning, extra, gateway_url=origin, gateway_token=gateway.inbound_token
                )
                with foreground_child():
                    code = subprocess.run(argv, cwd=Path.cwd(), env=env, check=False).returncode
            show_report(getattr(gateway, "retry_log", None))
            return code
        policy = retry_policy(config)
        if not policy.enabled or not policy.max_retries:
            argv, env = build_invocation(config, provider, model, reasoning, extra)
            with foreground_child():
                return subprocess.run(argv, cwd=Path.cwd(), env=env, check=False).returncode
        from .retry_relay import RetryRelay

        log = RetryLog(cache_path().parent / "retry.log")
        with RetryRelay(validate_base_url(provider.base_url), policy, "responses", log) as relay:
            argv, env = build_invocation(config, provider, model, reasoning, extra, relay_url=relay.base_url)
            with foreground_child():
                code = subprocess.run(argv, cwd=Path.cwd(), env=env, check=False).returncode
        show_report(log)
        return code
    except OSError as exc:
        raise LaunchError(f"Could not start Codex: {exc}") from exc
