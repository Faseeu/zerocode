from types import SimpleNamespace

import pytest

from zerocode.adapters.agno_provider import AgnoProvider
from zerocode.contracts.errors import ProviderDown, RateLimited
from zerocode.contracts.llm import LLMRequest


class FakeAgent:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def run(self, prompt):
        if self.error:
            raise self.error
        return self.result


def test_success_maps_content_tokens_and_raw_run():
    run = SimpleNamespace(content="answer", metrics=SimpleNamespace(total_tokens=42), tools=[], is_paused=False)
    response = AgnoProvider("agno", FakeAgent(run)).complete(LLMRequest("question"))
    assert response.text == "answer"
    assert response.tokens_used == 42
    assert response.raw is run
    assert response.cacheable


def test_rate_limit_maps_to_rate_limited():
    class RateLimitError(Exception):
        status_code = 429

    with pytest.raises(RateLimited):
        AgnoProvider("agno", FakeAgent(error=RateLimitError())).complete(LLMRequest("question"))


def test_other_exception_maps_to_provider_down():
    with pytest.raises(ProviderDown):
        AgnoProvider("agno", FakeAgent(error=RuntimeError("offline"))).complete(LLMRequest("question"))


def test_paused_run_is_not_cacheable():
    run = SimpleNamespace(content="waiting", metrics=None, tools=[], is_paused=True)
    response = AgnoProvider("agno", FakeAgent(run)).complete(LLMRequest("question"))
    assert response.tokens_used == len("question") // 4 + 20
    assert response.cacheable is False


def test_agno_error_run_is_provider_down_not_cacheable():
    run = SimpleNamespace(
        content="simulated model failure",
        status=SimpleNamespace(value="ERROR"),
        metrics=None,
        tools=[],
        is_paused=False,
    )

    with pytest.raises(ProviderDown, match="simulated model failure"):
        AgnoProvider("agno", FakeAgent(run)).complete(LLMRequest("question"))


def test_rate_limit_detects_google_code_and_retry_after_header():
    class GoogleResourceExhausted(Exception):
        code = 429

        def __init__(self):
            self.response = SimpleNamespace(headers={"Retry-After": "12"})

    with pytest.raises(RateLimited) as captured:
        AgnoProvider("agno", FakeAgent(error=GoogleResourceExhausted())).complete(LLMRequest("question"))
    assert captured.value.retry_after == 12
