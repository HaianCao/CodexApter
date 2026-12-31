# Changelog

All notable changes to CodexApter are listed here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [0.5.0] - 2026-12-31

Requires Protoverta 0.6.0; the installer pins and verifies its wheel.
It completes answers with missing parts, keeps parallel tool calls apart and lets a
conversation go on after a switch to a stricter provider.

### Fixed
- With a direct connection, a provider that answers with plain JSON instead of a stream works. Codex used to ask for the same answer again and again.
- With a direct connection, a finished answer without an ID, token total or usage details is accepted. Codex used to ask up to nine times for an answer it already had.
- With a direct connection, a finished answer counts as finished when the connection then breaks, and answers that a proxy compressed unasked are read.
- Setup accepts the key of an account without credit and says that it needs credit. It used to call the key wrong and refuse to save it.
- With a direct connection, a tool call that only the last event of an answer holds is no longer lost.
- The model list and the connection check of setup work when a proxy compresses the answers.
- Settings and key files of the old codex-ai name that cannot be read are reported in one sentence instead of a Python traceback.

## [0.4.0] - 2026-12-26

Requires Protoverta 0.5.0; the installer pins and verifies its wheel.

### Added
- **Update offer.** `codex-ca` checks GitHub for a new release at start and lets you update now, later, or skip that version. `CODEX_CA_NO_UPDATE_CHECK=1` turns it off.
- **Automatic API type.** Setup finds which API a provider has, completes the address and picks the connection, without generating anything.
- **Automatic adaptation.** When a provider refuses optional parts of a request, the request is sent again without them. This works for any provider and model.
- **Works with more models.** Codex is told about the session's model. The "Model metadata not found" warning is gone, subagents start on Responses providers, and `CODEX_CA_ENABLE_SUBAGENTS=1` no longer needs a catalog of your own.
- **Visible waits.** Codex shows when a request will be sent again and why, instead of waiting silently.
- After a session, the terminal says what the provider does not support, why requests failed and what to do.
- A documentation site. The README is now a short overview.

### Changed
- Final failures say in plain words what happened and what to do. Codex no longer reconnects five times first.
- **New setup page.** It asks for a base URL and an API key, loads the models and is ready to run. Name and API type can be changed under **More settings**; about thirty other fields are gone from the page.
- Technical options are set in `config.toml` only. Existing values keep working.
- **Run Codex** remembers the chosen provider, model and effort.
- `codex-ca doctor` contacts the provider only with `--allow-live`, in Direct mode too.

### Removed
- `codex-ca migrate`, which never moved a session.

### Fixed

**Conversations**

- One picture, PDF, broken or interrupted tool call, repeated call ID or item from another provider no longer blocks the whole conversation.
- A conversation that outgrew the model's context window is compacted instead of staying stuck, in Direct mode too.
- Results of tools that ran at the same time are sent in the order of the calls. Many models mixed them up without any error.
- Work no longer stops when a model writes a tool call as text, sends an empty answer or uses a wrong tool name. `<think>` sections no longer appear in the answer.
- Requests with several pictures or a large PDF may be up to 32 MB instead of 8 MB in gateway mode.
- On Windows, models that are not OpenAI's can edit files. Codex told them to use `apply_patch`, which loses everything after the first line there; they now use PowerShell.

**Errors and waiting**

- A used-up allowance, a removed model and an unknown error that never changes are shown at once or after two retries, instead of after minutes of silent waiting.
- When a busy provider says how soon to try again, the retry follows that.
- A provider that takes a request and never answers is asked once more: after two minutes in gateway mode, four in Direct mode.
- In Direct mode, an answer that is cut off is asked for again.

**Setup and settings**

- Providers whose firewall blocks Python's default name work. This was reported as a rejected key.
- A provider that is down or paused, or lacks the chosen API, is named as such, with its own message.
- Model lists in unusual formats are read, and errors name the cause.
- An API that exists at the address but lists no models is no longer chosen when the provider has another one with models.
- Models of a provider with an Anthropic Messages API are listed completely and under their usual names.
- Adding a second provider on the same address no longer replaces the first.
- `codex-ca run -p NAME` uses that provider's own model.
- Comments and other lines of `.env` are kept, linked `.env` and `config.toml` files stay links, and files saved by Windows editors with a byte order mark are read.
- A key with a typographic quotation mark or an accented letter is refused with an explanation.
- Providers with the ID `openai`, `ollama` or `lmstudio` no longer stop Codex from starting.
- `codex-ca models list` lists the provider's models. It printed only the aliases in `config.toml`.
- `-m ALIAS` works for providers other than the default.

**Starting and installing**

- `codex-ca exec -- review` works on translated providers, and `exec` uses the options of Codex 0.180.
- Setup prints its address, for terminals that cannot open a browser.
- Notes about compatibility appear once, as one line, and a new major version of Codex no longer prevents starting. Neither does a version that cannot be read.
- An update whose download was cut off no longer stops `codex-ca`.
- Uninstalling on Linux and macOS no longer replaces a linked shell profile or removes lines that are not its own.

### Security
- In Direct mode, a redirect could send the API key to another host. Redirects are now refused.
- On Windows, a project folder with its own `codex.exe`, `node.exe` or `powershell.exe` could have that file run. The current folder is no longer searched.
- In Direct mode, a system proxy no longer receives Codex's local connection.

## [0.3.1] - 2026-11-11

Still uses Protoverta 0.4.0.

### Added
- Linux and macOS support: `scripts/install.sh` / `scripts/uninstall.sh` install
  codex-ca for the current user (no sudo) with the same pinned, hash-verified
  Protoverta wheel as Windows, and keep the previous environment on update.
  Settings follow `$XDG_CONFIG_HOME` / `$XDG_CACHE_HOME`. CI runs the tests and
  the install lifecycle on Ubuntu and macOS.

### Fixed
- A provider that accepts only the official Codex (AgentRouter) is now saved with
  the Responses API and Direct mode whatever API was chosen; before, choosing another
  API left it on the local gateway and every request failed with
  `401 unauthorized client detected`.
- Setup no longer mistakes a provider's website for its API (an address
  missing `/v1`): it says so instead of reporting the key as accepted.

## [0.3.0] - 2026-11-11

Requires Protoverta 0.4.0; the installer pins and verifies its wheel.

### Changed
- Gateway model discovery skips catalog entries the provider reports with
  invalid data instead of failing, and says how many it skipped. Malformed
  token limits are dropped rather than retried without limits.
- Error messages and setup hints no longer mention a "preview" core.
- README: setup page screenshot and a connection diagram.
- Base URL rules and the loopback proxy bypass live in one module shared
  verbatim with the other launcher (checked for drift in CI).
- Type-checked with mypy in CI; the deadline transport keeps its own TLS
  context instead of reading a private `urllib` attribute.

### Removed
- Fallbacks for Protoverta builds older than the pinned version.

## [0.2.0] - 2026-11-10

Merges the gateway preview into `main`.

### Added
- Setup needs only the base URL, the API key and the API the provider speaks.
  The name and ID come from the address, authentication is detected (Bearer,
  or `x-api-key` when the provider needs it) and the key is checked without
  generating anything. Rejected keys, missing endpoints, providers without a
  model list and providers that accept only official CLIs are explained.
- Running `codex-ca` with no provider opens setup.
- Automatic retry by error class (rate limit, overloaded, server, network,
  stream interrupted, backend mismatch, unknown), configurable in `[retry]`:
  Protoverta retries in gateway mode, a local relay in direct mode.
  Deterministic errors (rejected key, no credit, unknown model, context too
  long, content policy, invalid request) are shown at once. Decisions are
  logged to a bounded `retry.log`.
- AgentRouter preset (direct, official-client only).
- Troubleshooting and "How CodexApter connects" sections in the README.

### Changed
- The local Protoverta gateway (0.3.0) is installed with every install and
  is the default for new providers; providers saved by 0.1 keep their mode.
  The installer verifies the gateway wheel's SHA-256 before installing it.
  `-WithGateway` is still accepted and changes nothing.
- Provider errors on model refresh are shown as one actionable sentence.
- The CLI version probe waits up to 15 s (a cold first start of the native CLI
  could exceed 3 s and silently disable version-gated features).
- The import package is `codexapter` (was `codex_adapter`), matching the
  distribution name. The `codex-ca` command is unchanged.

### Security
- The setup page cannot be framed (`frame-ancestors 'none'`, `X-Frame-Options: DENY`).

## Gateway preview (0.2.0a1, 0.2.0a2)

### Added
- Setup page presets for tested providers (OpenRouter, NVIDIA NIM, TokenHarbor and AgentRouter): the address,
  protocol and connection mode are filled in, so a new user only pastes an API
  key. The provider ID is derived from the display name.
- Model limits are taken automatically from the selected model's maximums when
  the provider reports them in its model list (context window); values set on the
  provider still win. The setup page shows the limits a session will use.
- Optional local Protoverta gateway: Chat Completions and Messages providers, pinned to Protoverta 0.3.0a11.
- Automatic reasoning policy that works with providers whose reasoning cannot
  be turned off (reasoning a route cannot carry is dropped, never invented).
- Model limits in setup (context window; Messages output limit, default 16384).
- Session-scoped auxiliary and child-model policies, verified subagent subset,
  route checks (`codex-ca doctor`), session diagnostics and capability registries.
- README badges, Protoverta links, package metadata, contributor guide and
  issue templates.

### Changed
- Runs newer Codex releases with verified settings and a warning instead of
  failing; verified on Codex CLI 0.166.0 and 0.167.0.
- Ctrl+C in non-interactive runs is left to Codex, so it can shut down
  cleanly.
- CI tests Python 3.11, 3.13 and 3.14; GitHub Actions use Node 24 releases.

### Fixed
- Adding a provider in the setup page saved a 4096-token Messages output limit
  instead of the 16384 default.
- The setup page script is syntax-checked in tests (a syntax error disables the
  whole page).
- Saved configurations containing a DEL character (U+007F) could no longer be
  loaded.
- Provider model catalogs nested deeper than 64 levels are rejected on every
  Python version (Python 3.14 no longer raised RecursionError for them).
- Setup and discovery boundaries: invalid API prefixes, stale cache writes,
  deeply nested setup requests, credential collisions and proxy handling for
  the local gateway.
- Saved keys take precedence over stale environment variables; protocol names are
  `chat`, `messages` and `responses` (legacy names still load).

## Stable launcher (`main`)

### 0.1.1 - 2026-11-09
- Failed provider requests are retried through a local relay (up to 10 times,
  60 s apart, configurable in `[retry]`).

See the [commit history of `main`](https://github.com/HaianCao/CodexApter/commits/main).
