# ZeroCode

A small DSA reliability gateway plus an Agno coding agent with a Streamlit UI.

## What it does
- **DSA gateway:** response caching, provider ranking, quota tracking, circuit breaking, and priority scheduling.
- **Agno coding agent:** uses Agno's built-in Workspace for scoped file reads, listing, and search; writes/edits require approval. Project-specific validation, undo history, and the timeout-limited Python runner are retained.
- **Provider selection:** choose a configured provider/model in Streamlit. Add another model in `src/zerocode/model_config.py`; available choices appear when their API key is set.
- **Streamlit UI:** chat with the agent or open the Workspace IDE tab to browse, edit, diff, save, run, and undo workspace files. Manual saves/runs are explicit user actions; agent write/edit/run/undo tools request approval.

The agent uses Agno's model and tool-calling interfaces instead of a hand-written prompt parser and custom tool-call loop. Streamlit reruns the script on every interaction, so the agent and workspace are held in `st.cache_resource`.

## Run it
Install the project and set at least one model provider key:

```bash
uv sync
export GROQ_API_KEY="your-groq-key"
# Optional, to enable the OpenAI choice too:
export OPENAI_API_KEY="your-openai-key"
uv run pytest -q
uv run streamlit run src/zerocode/ui/chat.py
```

Streamlit prints the local URL, usually `http://localhost:8501`. The model selector only shows providers whose API keys are set. `ZEROCODE_MODEL` can select the initial model by its key from `model_config.py`.

The gateway can also be tried from the command line with Groq:

```bash
uv run zerocode "Explain an LRU cache in one line"
```

## DSA structures
| Structure | File | Role |
|---|---|---|
| Doubly linked list | `core/doubly_linked_list.py` | LRU order and workspace undo history |
| LRU map | `core/lru_map.py` | Bounded response cache |
| Sliding window | `gateway/quota_tracker.py` | Request/token quota accounting |
| Priority heap | `gateway/request_queue.py` | Urgent-first request scheduling |
| Provider-ranking heap | `gateway/provider_selector.py` | Rank available providers by remaining quota |
| Ring buffer | `gateway/telemetry.py` | Bounded gateway event log |
| FNV-1a hash | `core/fnv_hash.py` | Implemented and tested DSA example |

## Architecture diagrams
See [`docs/architecture.md`](docs/architecture.md) for generated PNG diagrams of the system, request lifecycle, workspace safety, and DSA gateway. Install Matplotlib and regenerate them with:

```bash
uv sync --group docs
uv run python scripts/generate_diagrams.py
```

## Project layout
- `core/` and `gateway/`: the hand-built DSA/reliability component.
- `agent/`: Agno setup, workspace boundary, undo history, and Python runner.
- `model_config.py`: one small model catalog for the UI and agent.
- `ui/chat.py`: Streamlit interface.

## Limits
- The Python runner has a timeout but is **not a security sandbox**. Do not run untrusted code.
- Provider limits in the gateway are placeholders.
- The agent needs a configured model provider and internet access to make model calls.
