from ..contracts.clock import Clock
from ..contracts.errors import AllProvidersFailed, ProviderError, RateLimited
from ..contracts.llm import LLMRequest, LLMResponse
from ..contracts.provider import Provider
from .circuit_breaker import CircuitBreaker
from .provider_selector import rank_providers
from .quota_tracker import QuotaTracker
from .response_cache import ResponseCache
from .telemetry import Telemetry
from .token_estimator import estimate_request


class Router:
    def __init__(
        self,
        providers: dict[str, Provider],
        chain: list[str],
        quota: QuotaTracker,
        breaker: CircuitBreaker,
        cache: ResponseCache,
        telemetry: Telemetry,
        clock: Clock,
    ) -> None:
        self._providers = providers
        self._chain = chain
        self._quota = quota
        self._breaker = breaker
        self._cache = cache
        self._tel = telemetry
        self._clock = clock

    def route(self, req: LLMRequest) -> LLMResponse:
        now = self._clock.now()

        cached = self._cache.get(req)
        if cached is not None:
            self._tel.log(now, "cache_hit", cached.provider)
            return cached

        est = estimate_request(req)
        last_error: Exception | None = None
        for name in rank_providers(self._chain, self._quota, self._breaker, est, now):
            try:
                resp = self._providers[name].complete(req)
            except RateLimited as e:
                last_error = e
                self._quota.mark_rate_limited(name, e.retry_after, now)
                self._tel.log(now, "rate_limited", name)
            except ProviderError as e:
                last_error = e
                self._breaker.record_failure(name, now)
                self._tel.log(now, "failure", name)
            else:
                self._breaker.record_success(name)
                self._quota.record_usage(name, resp.tokens_used, now)
                self._cache.put(req, resp)
                self._tel.log(now, "success", name)
                return resp

        self._tel.log(now, "all_failed")
        raise AllProvidersFailed(
            f"no provider could serve the request (last error: {last_error})"
        ) from last_error
