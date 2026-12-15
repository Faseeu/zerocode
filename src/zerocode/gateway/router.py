from ..contracts.clock import Clock
from ..contracts.errors import AllProvidersFailed, ProviderError, RateLimited
from ..contracts.llm import LLMRequest, LLMResponse
from ..contracts.provider import Provider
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
        cache: ResponseCache,
        telemetry: Telemetry,
        clock: Clock,
    ) -> None:
        self._providers = providers
        self._chain = chain
        self._quota = quota
        self._cache = cache
        self._tel = telemetry
        self._clock = clock

    def route(
        self,
        req: LLMRequest,
        only: str | None = None,
        exclude: set[str] | None = None,
    ) -> LLMResponse:
        if only is not None and only not in self._providers:
            raise ValueError(f"unknown provider: {only}")
        excluded = exclude or set()
        unknown = excluded - self._providers.keys()
        if unknown:
            raise ValueError(f"unknown provider(s): {', '.join(sorted(unknown))}")
        if only is not None and only in excluded:
            raise ValueError(f"provider {only} cannot be both selected and excluded")

        now = self._clock.now()
        cached = self._cache.get(req, provider=only)
        if cached is not None:
            self._tel.log(now, "cache_hit", cached.provider)
            return cached

        est = estimate_request(req)
        last_error: Exception | None = None
        candidates = [only] if only is not None else [name for name in self._chain if name not in excluded]
        attempted = False
        for name in rank_providers(candidates, self._quota, est, now):
            attempted = True
            try:
                response = self._providers[name].complete(req)
            except RateLimited as exc:
                now = self._clock.now()
                last_error = exc
                self._quota.mark_rate_limited(name, exc.retry_after, now)
                self._tel.log(now, "rate_limited", name)
            except ProviderError as exc:
                now = self._clock.now()
                last_error = exc
                self._tel.log(now, "failure", name)
            else:
                now = self._clock.now()
                self._quota.record_usage(name, response.tokens_used, now)
                if response.cacheable:
                    self._cache.put(req, response)
                self._tel.log(now, "success", name)
                return response

        now = self._clock.now()
        self._tel.log(now, "all_failed")
        if not attempted:
            message = "all providers blocked by quota or cooldown"
        else:
            message = f"no provider could serve the request (last error: {last_error})"
        raise AllProvidersFailed(message) from last_error
