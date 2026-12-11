import pytest

from zerocode.adapters.chaos_mock import ChaosMockProvider
from zerocode.contracts.errors import ProviderDown, RateLimited
from zerocode.contracts.llm import LLMRequest

REQ = LLMRequest(prompt="hello world")


def test_healthy_provider_answers():
    p = ChaosMockProvider("m")
    r = p.complete(REQ)
    assert r.provider == "m" and r.tokens_used > 0


def test_down_switch_raises():
    p = ChaosMockProvider("m")
    p.down = True
    with pytest.raises(ProviderDown):
        p.complete(REQ)


def test_always_rate_limited():
    p = ChaosMockProvider("m", rate_limit_rate=1.0)
    with pytest.raises(RateLimited):
        p.complete(REQ)


def test_same_seed_same_failures():
    def run(seed):
        p = ChaosMockProvider("m", fail_rate=0.5, seed=seed)
        out = []
        for _ in range(20):
            try:
                p.complete(REQ)
                out.append(True)
            except ProviderDown:
                out.append(False)
        return out

    assert run(1) == run(1)
