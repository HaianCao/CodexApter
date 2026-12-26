# Automatic retry

When a provider fails with a temporary error, CodexApter waits and sends the same request again, so you only see an error when it keeps failing. In gateway mode Protoverta retries; in direct mode the local relay does. Each request is retried at one place only.

| Retried by default | Shown at once |
|---|---|
| rate limits, overloaded or unavailable providers, server errors, network failures, streams that fail before any output, backend mismatches, unrecognised errors | rejected key, no credit, unknown model, context too long, content policy, invalid request |

- Output that already reached Codex is never sent again.
- Defaults: up to **10 retries**, about **60 s** apart (± 20 %), **30 minutes** at most. If the provider names a time, that is used instead; a short one doubles with each retry, up to 60 s.
- While it waits, Codex shows "Reconnecting…" with the reason and the time until the next try. Side requests, such as naming the conversation, wait silently.
- An unrecognised error that does not change is shown after 2 retries.
- If a provider takes a request and sends nothing at all, the request is sent once more: after two minutes in gateway mode, four in Direct mode.
- Press **Esc** in Codex to cancel; the wait stops too.
- Every decision, with the provider's error message, is written to `retry.log` in the cache folder (`%LOCALAPPDATA%\codexapter` or `~/.cache/codexapter`), kept under about 1 MB.

## Changing the behaviour

Add a `[retry]` table to `config.toml` (see [Configuration file](config-file.md)). Every key is optional:

```toml
[retry]
enabled = true             # false: no retries
max_retries = 10           # 0-100
delay_seconds = 60         # 0-3600
jitter = 0.2               # fraction of the delay
max_total_seconds = 1800   # stop waiting after this long
retry_classes = []         # add classes, e.g. ["model_not_found"]
no_retry_classes = []      # remove classes, e.g. ["network"]
```

| Class | Retried by default |
|---|---|
| `rate_limit`, `overloaded`, `server`, `network`, `stream_interrupted`, `backend_mismatch`, `unknown` | yes |
| `auth`, `billing`, `model_not_found`, `context_length`, `content_policy`, `invalid_request` | no |

:::{note}
A `network` retry resends a request whose generation may already have started, which some providers bill. Add `network` to `no_retry_classes` if that matters to you.
:::
