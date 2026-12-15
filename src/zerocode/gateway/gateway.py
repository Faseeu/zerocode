from ..contracts.clock import Clock, SystemClock
from ..contracts.llm import LLMRequest, LLMResponse
from ..contracts.provider import Provider
from .quota_tracker import ProviderQuotaConfig, QuotaTracker
from .request_queue import RequestQueue
from .response_cache import ResponseCache
from .router import Router
from .telemetry import Telemetry


class Gateway:
    """The one object the rest of the app talks to."""

    def __init__(
        self,
        providers: list[Provider],
        quotas: dict[str, ProviderQuotaConfig],
        clock: Clock | None = None,
        cache_capacity: int = 256,
    ) -> None:
        self.clock = clock or SystemClock()
        self.telemetry = Telemetry()
        self.cache = ResponseCache(cache_capacity)
        self.quota = QuotaTracker(quotas)
        self._queue = RequestQueue()
        self.provider_names = [p.name for p in providers]
        self.skipped_models: list[tuple[str, str]] = []
        self._router = Router(
            {p.name: p for p in providers}, [p.name for p in providers],
            self.quota, self.cache, self.telemetry, self.clock,
        )

    def complete(
        self,
        req: LLMRequest,
        only: str | None = None,
        exclude: set[str] | None = None,
    ) -> LLMResponse:
        return self._router.route(req, only=only, exclude=exclude)

    def submit(self, req: LLMRequest) -> None:
        self._queue.push(req)

    def run_next(self, only: str | None = None) -> LLMResponse:
        request = self._queue.peek()
        response = self._router.route(request, only=only)
        self._queue.pop()
        return response

    def pending(self) -> int:
        return len(self._queue)

    def stats(self) -> dict:
        now = self.clock.now()
        return {
            "events": {k: self.telemetry.count(k) for k in
                       ("success", "cache_hit", "failure", "rate_limited", "all_failed")},
            "cache": {"hits": self.cache.hits, "misses": self.cache.misses},
            "providers": {
                n: {"headroom": round(self.quota.headroom_ratio(n, now), 2)}
                for n in self.provider_names
            },
        }
