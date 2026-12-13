# ZeroCode

ZeroCode is an Agno coding agent routed through a small DSA-backed gateway, with a Streamlit chat UI and a workspace IDE.

## What it does

- **Gateway routing:** ranks eligible providers, tracks request/token quotas, caches eligible responses, and records telemetry. There is no circuit breaker.
- **Agno coding agent:** each configured model is wrapped as a gateway provider; Agno handles model and tool calls, while workspace mutations and Python runs require approval.
- **Workspace IDE:** browse, edit, diff, save, run, and undo files in the selected workspace.
- **Offline demo:** two deterministic mock providers demonstrate failover, caching, and gateway stats without an API key or network.

The Python runner has a timeout but is **not a security sandbox**. Do not run untrusted code.

## Terminal workspace UI

For a keyboard-driven workspace UI, run:

```bash
uv run zerocode-tui
```

Use `--workspace PATH` or set `ZEROCODE_WORKSPACE` to choose a workspace. The terminal UI includes a file list, code editor, diff and timeline tabs, approval previews, and a live output pane for Python scripts. Shortcuts: `Ctrl+S` save, `Ctrl+R` run, `Ctrl+Z` undo, `Ctrl+Y` redo, `F5` refresh, and `Ctrl+Q` quit. Agent chat needs a configured provider key; file editing and local script runs do not.

## Install and run

```bash
uv sync
export GROQ_API_KEY="your-groq-key"
# Optional: enable the OpenAI model as another gateway provider.
export OPENAI_API_KEY="your-openai-key"
uv run pytest -q
uv run streamlit run src/zerocode/ui/chat.py
```

Only models with configured API keys are offered. The CLI sends one prompt through `app.build_gateway`:

```bash
uv run zerocode "Explain an LRU cache in one line"
```

Use `ZEROCODE_WORKSPACE` to select the workspace directory (defaults to `workspace`). The CLI requires a configured model API key and network access; the mock demo does not:

```bash
python scripts/demo.py
```

## DSA structures

| Structure | File | Role |
|---|---|---|
| Doubly linked list | `src/zerocode/core/doubly_linked_list.py` | LRU order and workspace undo history |
| LRU map | `src/zerocode/core/lru_map.py` | Bounded response cache |
| Sliding window | `src/zerocode/gateway/quota_tracker.py` | Request/token quota accounting |
| Priority heap | `src/zerocode/gateway/request_queue.py` | Urgent-first request scheduling |
| Provider-ranking heap | `src/zerocode/gateway/provider_selector.py` | Rank eligible providers by remaining quota |
| Ring buffer | `src/zerocode/gateway/telemetry.py` | Bounded gateway event log |
| FNV-1a hash | `src/zerocode/core/fnv_hash.py` | Implemented and tested DSA example |

See [`docs/architecture.md`](docs/architecture.md) for the current request path and component roles.
