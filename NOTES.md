# Code notes

## One sentence per requested file

- `src/zerocode/core/__init__.py` marks the core directory as an importable Python package.
- `src/zerocode/core/doubly_linked_list.py` implements a sentinel-based doubly linked list with constant-time node insertion, removal, and recency updates.
- `src/zerocode/core/fnv_hash.py` computes a deterministic 32-bit FNV-1a hash for UTF-8 text.
- `src/zerocode/core/lru_map.py` implements a bounded map whose least-recently-used entry is evicted when capacity is exceeded.
- `src/zerocode/gateway/gateway.py` composes the router, quota tracker, cache, telemetry, and request queue into the gateway interface.
- `src/zerocode/gateway/provider_selector.py` ranks quota-eligible providers by available headroom using a heap.
- `src/zerocode/gateway/quota_tracker.py` maintains rolling request and token usage windows and provider cooldowns.
- `src/zerocode/gateway/request_queue.py` provides a priority queue for requests awaiting dispatch.
- `src/zerocode/gateway/response_cache.py` stores responses by normalized prompt and token limit using the LRU map.
- `src/zerocode/gateway/router.py` selects providers, handles failures and rate limits, and records successful usage and responses.
- `src/zerocode/gateway/telemetry.py` keeps a bounded event history and event counts for gateway operations.
- `src/zerocode/gateway/token_estimator.py` estimates request token cost for quota-aware routing.
- `src/zerocode/adapters/agno_provider.py` adapts Agno agent runs into gateway responses and translates provider errors into gateway errors.

## One request through the system

For the CLI path, `main.main` parses the prompt, creates a `Workspace`, calls `app.build_gateway`, then passes an `LLMRequest` to `Gateway.complete`; `Gateway.complete` delegates to `Router.route`, which checks `ResponseCache.get`, computes an estimate with `estimate_request`, and asks `rank_providers` for quota-eligible providers. For each candidate the router calls `AgnoProvider.complete`, which invokes `Agent.run`; on success the router calls `QuotaTracker.record_usage`, caches cacheable output with `ResponseCache.put`, and records success through `Telemetry.log`, while provider errors are tried against the next candidate and rate limits additionally call `QuotaTracker.mark_rate_limited`.

## Viva questions

1. Why is an LRU cache useful here?
2. What does the doubly linked list contribute to `LRUMap`?
3. How does provider ranking account for quota?
4. What does the quota track over its time window?
5. How is a rate-limited provider treated after a 429?
6. What is the role of `AgnoProvider`?
7. When is a response not cached?
8. What does the request queue prioritize?
9. Is there a circuit breaker in the current gateway?
10. Why is the mock demo useful?

## Answers

1. It avoids repeating a provider request for an equivalent recent prompt and bounds stored responses.
2. It lets the map move recently used entries and remove the oldest entry in constant time.
3. It filters out providers that cannot accept the estimated request and orders the rest by headroom.
4. It tracks request counts and token totals over the configured rolling interval.
5. Its cooldown is set so it is excluded from routing until the retry-after period expires.
6. It maps an Agno `Agent.run` result and exceptions to the gateway provider contract.
7. Paused runs and runs that used tools are marked non-cacheable by the adapter.
8. Lower numeric priority values are dispatched before less urgent requests.
9. No; the current implementation uses quota eligibility, provider failover, and rate-limit cooldowns without a circuit-breaker component.
10. It demonstrates provider failover, response caching, and stats without credentials or network access.
