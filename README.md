# ZeroCode

ZeroCode is an Agno coding agent routed through a small DSA-backed gateway, with a NiceGUI chat UI and a workspace IDE.

## What it does

- **Gateway routing:** ranks eligible providers, tracks request/token quotas, caches eligible responses, and records telemetry. The cache keys on the question itself (not the surrounding conversation context), so asking the same question again is served from cache with the same answer. There is no circuit breaker.
- **Agno coding agent:** each configured model is wrapped as a gateway provider; unavailable SDKs are skipped with a reason. Agno handles model and tool calls (capped at 15 per run), while workspace mutations and Python runs execute without approval.
- **Workspace IDE:** browse, edit, diff, save, run, and undo files in the selected workspace.
- **Offline demo:** two deterministic mock providers demonstrate failover, caching, and gateway stats without an API key or network.

The Python runner has a timeout but is **not a security sandbox**. Do not run untrusted code.

## Terminal workspace UI

For the simple Rich-based interactive terminal UI, run:

```bash
uv run zerocode-tui
```

Use `--workspace PATH` or set `ZEROCODE_WORKSPACE` to choose a workspace. Type a prompt to chat with the agent, or use `/help` for commands such as `/files`, `/open PATH`, `/new PATH`, `/write PATH`, `/run PATH.py`, `/undo PATH`, and `/redo PATH`. Agent chat needs a configured provider key; local file operations and script runs do not.

You can queue several independent agent prompts and run them one by one with `/task add PROMPT` (repeat as needed), `/tasks`, and `/task run`. Tasks show queued, running, responded, or failed status; `responded` means the agent replied, not that the requested work was verified complete. Failed and unstarted tasks remain available for a retry. This is a simple sequential queue in the terminal session, not a multi-user persistent task service. The gateway's priority request queue remains for provider scheduling; it does not provide cross-user task ownership or persistence.

## Browser UI (NiceGUI)

For the full workspace IDE and agent chat in the browser, run:

```bash
uv run zerocode-ui
```

It serves the NiceGUI app on `http://localhost:8080` and opens a browser window. Use `--workspace PATH`, `--host`, `--port`, or `--no-browser` to change the defaults; `ZEROCODE_WORKSPACE`, `ZEROCODE_HOST`, and `ZEROCODE_PORT` set the same values. The sidebar holds the model selector, the workspace file list, file creation, and gateway stats; the left pane has Editor, Diff, Output, and Timeline tabs, and the right pane is the agent chat. Editing a file in the browser keeps your unsaved text when the file changes on disk and offers **Reload from disk**. Agent prompts run through the same gateway and share the same `Workspace` as the terminal and CLI.

## Install and run

```bash
uv sync
export GROQ_API_KEY="your-groq-key"
# Optional paid model only: requires explicit opt-in and can incur charges.
# export OPENAI_API_KEY="your-openai-key"
# export ZEROCODE_ALLOW_PAID_MODELS=1
uv run pytest -q
uv run zerocode-ui
```

Direct-provider models with free tiers or trial credits are selectable when their API keys are configured. **OpenRouter has been removed from the app**; no OpenRouter account, deposit, or API key is needed. The OpenAI GPT-4.1 mini option is paid and hidden unless both its API key and explicit paid-model opt-in are set; do not enable it for a strict $0 setup. Availability and offers can change; verify them in provider dashboards.

For a strict $0 setup, do not add payment details, add funds, or enable automatic top-up. Trial-credit APIs are not permanent free tiers; usage may stop when the provider's grant is exhausted. The catalog does not automatically switch to another provider or paid model.

### Direct-provider options and agent-capable chat models

| Provider / key | Free models exposed in ZeroCode | Published free limit and caveat |
|---|---|---|
| [Groq](https://console.groq.com/docs/openai) · `GROQ_API_KEY` | `openai/gpt-oss-120b`, `openai/gpt-oss-20b`, `qwen/qwen3.8-27b` | Per model on free Developer plan: 30 RPM, 1,000 RPD, 8K TPM, 200K TPD (organization-level). Other listed speech/moderation models are not chat agents. [Limits](https://console.groq.com/docs/rate-limits) · [model list](https://console.groq.com/docs/models) |
| [Google AI Studio](https://ai.google.dev/gemini-api/docs/openai) · `GEMINI_API_KEY` | `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.6-flash`, `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite` (Agno native Gemini adapter) | Free input/output on the Standard free tier; RPM/RPD vary by model and project and are shown in AI Studio. Free-tier prompts may be used to improve Google products. [Pricing and current free models](https://ai.google.dev/gemini-api/docs/pricing) |
| [DeepSeek](https://api-docs.deepseek.com/quick_start/pricing/) · `DEEPSEEK_API_KEY` | `deepseek-flash` (Agno native DeepSeek adapter; hidden unless explicitly opted in) | Paid/pay-per-token unless a promotional grant is visible on your account. Grants are not guaranteed. Requires `ZEROCODE_ALLOW_PAID_MODELS=1`; check balance and disable auto top-up first. |
| [Z.ai](https://docs.z.ai/guides/overview/pricing) · `ZAI_API_KEY` | `glm-4.7-flash`, `glm-4.5-flash`, `glm-4.6v-flash` | These specific models are listed at $0. Numeric free RPM/RPD is not published publicly; check the Z.ai console. **GLM-5.3-Flash is paid on Z.ai**, so it is not configured with that provider. |
| [NVIDIA NIM](https://build.nvidia.com/models) · `NVIDIA_API_KEY` | `z-ai/glm-5-3-flash`, `nvidia/nemotron-3.5-super-vl-120b-a12b`, `nvidia/nemotron-3.5-bolt-e4b`, `nvidia/nemotron-3.5-lightning-30b-a3b`, `nvidia/nemotron-3-ultra-550b-a55b`, `minimaxai/minimax-m3.1-flash`, `stepfun-ai/step-5-preview`, `thinkingmachines/inkling-2-small`, `thinkingmachines/inkling-2-mini` | NVIDIA lists these as Free Endpoints on its OpenAI-compatible API. Fixed caps are not published; access is a developer trial with terms and possible throttling. Trial inputs may be logged/used to improve NVIDIA services. |
| [Cohere](https://docs.cohere.com/docs/compatibility-api) · `COHERE_TRIAL_API_KEY` | `north-mini-code-1.0`, `command-a-plus-05-2026`, `command-a-reasoning-08-2025`, `command-a-translate-08-2025`, `command-a-vision-07-2025`, `command-a-03-2025`, `command-r-plus-08-2024`, `command-r-08-2024`, `command-r7b-12-2024` | Trial key: 20 chat RPM and 1,000 API calls/month shared across endpoints. Evaluation only, not commercial use; data may be used for improvement. [Official limits](https://docs.cohere.com/docs/rate-limits) |
| [FreeInference](https://freeinference.org/) · `FREEINFERENCE_API_KEY` | `glm-5.3-flash`, `deepseek-v4-flash`, `qwen3.6-35b` | No card or credit purchase; account/key approval required and may be pending. Free daily quota dynamically adjusts and resets at 00:00 UTC. For open-source, research, and education use; check `/v1/models` for models available to your approved key. |

The list is all agent-capable free chat models added from the cited provider catalogs, not embeddings or image/audio-only models. NVIDIA and Z.ai do not publish numeric free limits; their configs record that rather than invent a cap. Some providers were intentionally omitted where free access requires a deposit/payment method or vendor docs conflict. Mistral's free plan does not include API usage ([limits](https://docs.mistral.ai/admin/billing-usage/usage-limits)); SambaNova's free-tier docs conflict with its plan/credit setup, so it is not included.

FreeInference access requires provider approval, which may take time and is not guaranteed. Google and DeepSeek use Agno native model adapters. Groq already uses Agno native Groq. Z.ai currently uses Agno’s OpenAI-compatible adapter because Agno does not provide a Z.ai-specific native adapter. For DeepSeek, check whether a promotional grant is present and disable auto top-up; the API otherwise bills per token. To use a provider, set its API key. For a hard $0 budget, do **not** add a payment method, enable billing, or upgrade. Google, NVIDIA, and Cohere have trial data/privacy terms; review their official pages before sending private code.

Only models with configured API keys are offered. The CLI sends one prompt through `app.build_gateway`:

```bash
uv run zerocode "Explain an LRU cache in one line"
```

Use `ZEROCODE_WORKSPACE` to select the workspace directory (defaults to `workspace`). Set `ZEROCODE_MODEL` to a configured model key to choose the initial model in the CLI and terminal/browser interfaces; otherwise the first available model is selected. The CLI requires a configured model API key and network access; the mock demo does not:

```bash
python scripts/demo.py
```

## DSA structures

| Structure | File | Role |
|---|---|---|
| Doubly linked list | `src/zerocode/core/doubly_linked_list.py` | O(1) recency moves and eviction order inside the LRU cache |
| Stack | `src/zerocode/core/stack.py` | Bounded LIFO snapshots for workspace undo and redo |
| LRU map | `src/zerocode/core/lru_map.py` | Bounded response cache |
| Sliding window | `src/zerocode/gateway/quota_tracker.py` | Request/token quota accounting |
| Priority heap | `src/zerocode/gateway/request_queue.py` | Urgent-first request scheduling |
| Provider-ranking heap | `src/zerocode/gateway/provider_selector.py` | Rank eligible providers by remaining quota |
| Ring buffer | `src/zerocode/gateway/telemetry.py` | Bounded gateway event log |

Daily and monthly provider limits shown in the model catalog are informational only; the gateway currently enforces only its configured per-minute request/token limits.

See [`docs/architecture.md`](docs/architecture.md) for the current request path and component roles.
