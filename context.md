# ZeroCode — agent context

This is a concise orientation note, not a source of truth. Repository code, tests, and current documentation take precedence. Update this file when major architecture or workflow changes land.

## Current project

ZeroCode is a Python 3.13+ coding agent with a Streamlit chat UI and a simple Rich-based interactive terminal UI. An Agno agent is wrapped by a DSA-backed gateway. The gateway routes requests across configured provider/model agents, tracks quotas, caches eligible responses, and records telemetry.

## Key behavior

- `app.build_gateway(workspace)` returns a `Gateway` and gives each configured model agent the same shared `Workspace` instance.
- Workspace reads, listing, search, writes, edits, Python execution, and undo/redo are centralized in `src/zerocode/agent/workspace.py`.
- Agent workspace actions run without approval prompts. Keep file scope, size/syntax validation, and Python execution timeout intact.
- The Python runner is timeout-limited but **is not a security sandbox**. Do not run untrusted code.
- `zerocode-tui` uses Rich and standard input/output, not Textual. It supports `/files`, `/open`, `/new`, `/write`, `/run`, `/undo`, `/redo`, `/model`, and sequential prompt task commands: `/task add PROMPT`, `/tasks`, `/task run`, `/task clear`.
- The terminal task list is in-memory and session-local; it is not a persistent or multi-user task system. The gateway's priority queue schedules provider requests; it does not provide multi-user task ownership or durable task storage.
- `zerocode "prompt"` remains a one-shot CLI. The Streamlit application is under `src/zerocode/ui/chat.py`.

## Important paths

- Composition and model catalog: `src/zerocode/app.py`, `src/zerocode/model_config.py`
- Gateway and DSA structures: `src/zerocode/gateway/`, `src/zerocode/core/`
- Agent and workspace: `src/zerocode/agent/`, `src/zerocode/adapters/`
- Rich terminal interface: `src/zerocode/terminal_ui.py`
- Streamlit UI: `src/zerocode/ui/`
- Tests: matching directories under `tests/`
- User-facing setup and provider notes: `README.md`

## Commands

```bash
uv sync
uv run pytest -q
uv run zerocode-tui --workspace ./workspace
uv run streamlit run src/zerocode/ui/chat.py
python scripts/demo.py
```

The coding agent requires a configured provider API key and internet access. The offline demo uses mock providers. Do not assume provider eligibility, quota, free access, or account credit beyond what current provider documentation says.

## DSA map

| Structure | Implementation | Purpose |
|---|---|---|
| Doubly linked list | `src/zerocode/core/doubly_linked_list.py` | LRU order and workspace undo history |
| LRU map | `src/zerocode/core/lru_map.py` | Bounded response cache |
| Sliding window | `src/zerocode/gateway/quota_tracker.py` | Request/token quota tracking |
| Priority heap | `src/zerocode/gateway/request_queue.py` | Urgent-first provider request scheduling |
| Provider ranking | `src/zerocode/gateway/provider_selector.py` | Rank eligible providers by quota headroom |
