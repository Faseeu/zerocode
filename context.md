# ZeroCode project context

ZeroCode is an Agno coding agent routed through a DSA-backed gateway, with a Streamlit chat UI and a workspace IDE. Both the CLI and Streamlit compose providers through `src/zerocode/app.py`; the CLI accepts one prompt, and the offline `scripts/demo.py` demonstrates failover and cache behavior without external services.

The gateway currently provides provider ranking, quota windows and cooldowns, response caching, a priority request queue, and bounded telemetry; it has no circuit breaker. Agno agents are the gateway providers, and the Streamlit UI retains the provider's agent for paused-run approval continuations.

The Python execution feature is timeout-limited but **not a security sandbox**. Do not run untrusted code.

See `README.md` for setup and DSA structures, `docs/architecture.md` for the request path, and `NOTES.md` for per-file summaries and viva questions.
