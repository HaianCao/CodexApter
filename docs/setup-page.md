# The setup page

The setup page is a small web page that runs on your own computer (`127.0.0.1`). It opens automatically the first time you run `codex-ca`; open it again any time with:

```bash
codex-ca setup
```

The page has two steps, top to bottom.

```{image} images/setup-page.png
:alt: The CodexApter setup page
:class: la-shot
```

## 1 · Provider

When no provider is saved yet, the form is already open. Later, choose the active provider from the list, or use **＋ Add**, **Edit selected** and **Delete selected**.

| Field | What to enter |
|---|---|
| **Base URL** | The provider's API address, such as `https://provider.example/v1`. A missing `/v1` or an added endpoint such as `/chat/completions` is corrected when **Provider API** is *Automatic*. |
| **API key** | Paste only the key, without `Bearer `. When editing, leave it empty to keep the saved key. |
| **Provider API** | Leave it on *Automatic*: setup asks the provider which APIs it has. Responses is used when the provider supports all of it, otherwise Chat Completions, which carries all of Codex's tools. You can also choose one yourself. |

Select **Save provider**. Setup then:

- derives the provider's name and ID from the address (a second provider on the same address gets its own name, such as *OpenRouter 2*);
- checks the key with a free request (nothing is generated), and tells you if the key is rejected or the address has no such API;
- picks the authentication (`Authorization: Bearer` or `x-api-key`) and the [connection mode](connections.md) automatically.

You can change any of these under **More settings (optional)**; see [Optional settings](settings.md). Most people never need to open it.

### Tested providers

You only need the address and your key. These are the settings each provider was tested with:

| Provider | Base URL | Provider API | Connection |
|---|---|---|---|
| OpenRouter | `https://openrouter.ai/api/v1` | Responses | Local gateway |
| NVIDIA NIM | `https://integrate.api.nvidia.com/v1` | Chat Completions | Local gateway |
| TokenHarbor | `https://tokenharbor.ai/v1` | Chat Completions | Local gateway |
| AgentRouter | `https://agentrouter.org/v1` | Responses | Direct (official client only) |
| ChatflowsAI | `https://ai.chatflowsai.com/v1` | Responses | Direct (no capacity when last checked) |
| OmniAI | `https://sub.omniai.cc/v1` | Responses | Direct (no capacity when last checked) |

AgentRouter accepts only its official CLIs, so it always runs **Direct** and its model list cannot be read: type the model ID yourself. Which models work depends on your key's group (`gpt-6.3-astra` for `core1`). TokenHarbor's free models need your consent to data sharing on its website first. Any other provider with a compatible API works too.

## 2 · Model

| Control | What it does |
|---|---|
| **Model ID** | Start typing to search the provider's model list, or type an exact model ID. |
| **↻ Refresh models** | Reload the model list from the provider (this also happens each time you open the page or switch provider). |
| **Reasoning effort** | How hard the model thinks: `low`, `medium` or `high`, when the model supports it. |
| **Save as default** | Save provider, model and effort for future `codex-ca` launches. |
| **Run Codex** | Close the page and start Codex in the terminal with this selection, for this session only. |

The model's context window is taken from the provider's model list when it reports them (OpenRouter and TokenHarbor do; NVIDIA NIM does not). Set it yourself under **More settings** if needed.

## Other things on the page

- **Dark mode** toggle in the top-right corner.
- **Last session diagnostics** at the bottom shows the report of the previous session (no prompts or keys) once you have set a diagnostics directory.
- The page uses a one-time access token and stops when you run Codex or close it with `Ctrl+C` in the terminal.
