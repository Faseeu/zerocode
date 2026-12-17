# ZeroCode architecture

## Request path

The Rich terminal UI, NiceGUI browser UI, and one-shot CLI submit prompts through `app.build_gateway(workspace)`. The factory returns a `Gateway` and creates an Agno agent per configured model; all agents share the supplied `Workspace`. A model whose provider SDK cannot be imported or whose configuration is invalid is skipped with a reason, so the remaining providers and local workspace tools can still run. Each `AgnoProvider` adapts an Agno run to the gateway provider contract.

The gateway checks the response cache and quota-aware provider ranking before trying providers. Rate limits set cooldowns; other provider failures allow routing to continue. Successful responses update quota usage and telemetry, and eligible responses are cached. There is no circuit breaker.

## Core structures and algorithms

- The response cache uses a custom **LRU map** backed by a **doubly linked list**. Dictionary lookup plus node movement/eviction provide O(1) cache operations. The list rejects foreign nodes and sentinels for remove/move operations. Its key is `LLMRequest.cache_key` when the caller sets one (the raw question), falling back to the whitespace-normalized prompt; the UIs pass the question so repeated questions hit the cache even though they decorate the prompt with conversation history. Responses from runs with tool calls are never cached.
- Per-file undo/redo uses the classic **two-stack algorithm**: undo moves the active snapshot to the redo stack; redo moves it back. Each history is bounded (50 snapshots by default) to cap memory use, a new edit clears redo history, and undoing a file's first creation removes the file.
- Agent autonomous tool calls are capped at 15 per run to limit accidental looping and quota use.
- The gateway request queue is a priority heap; provider ranking orders eligible providers by quota headroom; quota tracking uses sliding time windows; telemetry uses a bounded ring buffer. Gateway enforcement currently covers configured RPM/TPM windows only; provider daily/monthly catalog limits are informational and are not enforced.
- Terminal prompt tasks are simple in-memory `Task` records, processed sequentially. Failed and unstarted tasks remain available for retry; this is not persistent or multi-user scheduling.

The gateway demo exercises failover and caching with in-process mock providers and needs no API key or network:

```bash
python scripts/demo.py
```

## Workspace safety

`Workspace` centralizes path-scoped listing, reading, searching, writing, editing, execution, and undo/redo. Writes enforce the file-size limit and Python syntax check. Python execution has a timeout but is **not a security sandbox**; do not run untrusted code.
