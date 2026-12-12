# ZeroCode

A small reliability layer for free LLM APIs, plus a self-healing coding assistant on top of it.
Built in Python for the CMPC-5205 Data Structures & Algorithms project.

## What it does
- **Gateway:** caching, per-provider quota tracking, circuit-breaker failover, and priority scheduling in front of an LLM API.
- **OpenAI-compatible server:** point any `openai` SDK client at `http://localhost:8000/v1` and it gets the gateway for free.
- **Healer:** `zerocode heal file.py` runs a crashing script, asks the LLM for a fix, checks the fix compiles, reruns it, and retries up to 3 times. It works on a temp copy and only writes your file with `--apply` (keeping a `.bak`).
- Chat UI: Streamlit. Agent tools: list, read, write, run and undo, confined to `workspace/`.

## Architecture
Imports point downward only: `contracts -> core -> gateway / agent -> server`.
The gateway talks to providers through a `Provider` Protocol, and the agent only knows a `Completer` Protocol. Time is injected through a `Clock`, so tests never sleep.

## Data structures and where they are used
| Structure | File | Used for |
|---|---|---|
| Doubly linked list | `core/doubly_linked_list.py` | LRU order, undo/redo timeline |
| LRU map (dict + DLL) | `core/lru_map.py` | response cache, O(1) get/put/evict |
| Sliding window (`deque`) | `gateway/quota_tracker.py` | requests/tokens per minute per provider |
| Priority queue (`heapq`) | `gateway/request_queue.py`, `provider_selector.py` | urgent-first scheduling, freest provider first |
| Ring buffer (`deque(maxlen)`) | `gateway/telemetry.py` | bounded event log |
| Timeline (DLL + cursor) | `agent/timeline.py` | every healing attempt is a snapshot, undo/redo |
| FNV-1a hash | `core/fnv_hash.py` | implemented and tested, not used yet |

Python's built-in `dict`, `deque`, `heapq` and `sorted()` (Timsort) are used as allowed by the course instructor.

## Run it
```
uv sync
export GROQ_API_KEY=<your key>
uv run pytest -q
uv run python -m zerocode ask "Explain an LRU cache in one line"
uv run python -m zerocode heal examples/buggy.py --apply
uv run uvicorn zerocode.server.app:create_app --factory --port 8000
# Streamlit chat UI
uv run streamlit run src/zerocode/ui/chat.py --server.address 0.0.0.0
```

The default Groq model and its one-time fallback are configured centrally in
`src/zerocode/model_config.py` (Qwen 3.8 primary; GPT-OSS 20B fallback). Override
these IDs with `ZEROCODE_GROQ_MODEL` and `ZEROCODE_GROQ_FALLBACK_MODEL` if needed.
Streamlit reruns the script on every interaction, so the gateway is held in
`st.cache_resource`.

## Honest limits
- The subprocess timeout is **not a security sandbox**. Only heal code you trust.
- Quota numbers in `bootstrap.py` are placeholders, not Groq's real limits.
- One provider is wired up (Groq). Adding another is one small adapter file.
- The server handles one request at a time (a lock), has no streaming and no auth. It is meant for localhost.
- The healer sends the whole file, so it suits small scripts. `compile()` only catches syntax errors, and the real check is that the rerun succeeds.
- Token counts for quota checks are a ~4 chars/token estimate.
- No benchmarks have been run, so there are no performance claims.

## Who wrote what
- **Hand-written by me:** <LRU map, quota tracker, DLL (confirm which)>
- **AI-assisted (written with an AI assistant, then run, tested and reviewed by me):** contracts, circuit breaker, router, cache, selector, queue, telemetry, Groq adapter, healer, timeline, server, CLI.
- **Not built (planned):** mark-and-sweep context cleanup, AST block splitter, dashboard, merge sort, hash table.
