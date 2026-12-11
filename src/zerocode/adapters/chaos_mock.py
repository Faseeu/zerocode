import random

from ..contracts.errors import ProviderDown, RateLimited
from ..contracts.llm import LLMRequest, LLMResponse



class ChaosMockProvider:
    """Fake provider that fails on command. Seeded, so runs are reproducible."""

    def __init__(self, name: str, fail_rate: float = 0.0,
                 rate_limit_rate: float = 0.0, seed: int = 0) -> None:
        self.name = name
        self.fail_rate = fail_rate
        self.rate_limit_rate = rate_limit_rate
        self.down = False  # flip to True to simulate a full outage
        self.calls = 0
        self._rng = random.Random(seed)

    def complete(self, req: LLMRequest) -> LLMResponse:
        self.calls += 1
        if self.down:
            raise ProviderDown(self.name)
        r = self._rng.random()
        if r < self.rate_limit_rate:
            raise RateLimited(30.0)
        if r < self.rate_limit_rate + self.fail_rate:
            raise ProviderDown(self.name)

        tokens = max(1, len(req.prompt) // 4) + 20
        return LLMResponse(f"mock answer from {self.name}", self.name, tokens)
