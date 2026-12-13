# ZeroCode architecture

## Request path

The Streamlit chat and CLI both submit `LLMRequest` objects through the gateway. The CLI constructs the application with `app.build_gateway(workspace)`; the Streamlit UI uses the same factory and retains its returned agents for approval continuations. The factory creates an Agno agent for every configured model and wraps each one in `AgnoProvider`.

The gateway router first checks the response cache, then uses quota-aware provider ranking to try providers. Rate limits set a cooldown; other provider failures allow routing to continue. Successful responses update quota usage and telemetry, and cacheable responses are stored. There is no circuit breaker in this design.

Agno owns the model and tool-call loop. If a run pauses for tool approval, the UI retains the raw `RunOutput` and provider key, resolves its requirements, and resumes it with that provider's agent. The workspace toolset scopes file access to the configured root and requires approval for mutation and execution.

## Core structures

The bounded response cache uses the custom LRU map and doubly linked list. Quota tracking uses sliding time windows, provider ranking orders eligible providers by headroom, and the request queue uses a priority heap. Telemetry is kept in a bounded ring buffer. The gateway demo exercises failover and caching with two in-process mock providers and needs no API key or network:

```bash
python scripts/demo.py
```

## Workspace safety

The workspace validates paths, keeps undo history, and runs Python with a timeout. The runner is **not a security sandbox**; do not run untrusted code.
