from ..contracts.clock import Clock, SystemClock
from ..contracts.llm import LLMRequest, LLMResponse
from ..contracts.provider import Provider
from .circuit_breaker import CircuitBreaker
from .quota_tracker import ProviderQuotaConfig, QuotaTracker
from .request_queue import RequestQueue
from .response_cache import ResponseCache
from .router import Router
from .telemetry import Telemetry


class Gateway:
    """The one object the rest of the app talks to."""

    def __init__(self, providers: list[Provider],
                 quotas: dict[str, ProviderQuotaConfig],
                 clock: Clock | None = None, cache_capacity: int = 256,
                 failure_threshold: int = 3, recovery_timeout: float = 30.0) -> None:
        self.clock = clock or SystemClock()
        self.telemetry = Telemetry()
        self.cache = ResponseCache(cache_capacity)
        self.quota = QuotaTracker(quotas)
        self.breaker = CircuitBreaker(failure_threshold, recovery_timeout)
        self._queue = RequestQueue()
        self.provider_names = [p.name for p in providers]
        self._router = Router(
            {p.name: p for p in providers}, [p.name for p in providers],
            self.quota, self.breaker, self.cache, self.telemetry, self.clock,
        )

    def complete(self, req: LLMRequest) -> LLMResponse:
        return self._router.route(req)

    def submit(self, req: LLMRequest) -> None:
        self._queue.push(req)

    def run_next(self) -> LLMResponse:
        return self._router.route(self._queue.pop())

    def pending(self) -> int:
        return len(self._queue)

    def stats(self) -> dict:
        now = self.clock.now()
        return {
            "events": {k: self.telemetry.count(k) for k in
                       ("success", "cache_hit", "failure", "rate_limited", "all_failed")},
            "cache": {"hits": self.cache.hits, "misses": self.cache.misses},
            "providers": {
                n: {"breaker": self.breaker.state(n).value,
                    "headroom": round(self.quota.headroom_ratio(n, now), 2)}
                for n in self.provider_names
            },
        }
