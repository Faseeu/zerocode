import pytest

from zerocode.adapters.chaos_mock import ChaosMockProvider
from zerocode.contracts.clock import FakeClock
from zerocode.contracts.errors import AllProvidersFailed
from zerocode.contracts.llm import LLMRequest, LLMResponse
from zerocode.gateway.gateway import Gateway
from zerocode.gateway.quota_tracker import ProviderQuotaConfig


def make_gateway(providers, clock):
    quotas = {
        provider.name: ProviderQuotaConfig(rpm_limit=100, tpm_limit=100_000)
        for provider in providers
    }
    return Gateway(providers, quotas, clock=clock)


def test_fails_over_when_first_provider_is_down():
    clock = FakeClock()
    first = ChaosMockProvider("first")
    first.down = True
    second = ChaosMockProvider("second")
    gateway = make_gateway([first, second], clock)

    response = gateway.complete(LLMRequest("hello"))

    assert response.provider == "second"
    assert first.calls == 1
    assert second.calls == 1


def test_cache_hit_does_not_call_provider_again():
    clock = FakeClock()
    provider = ChaosMockProvider("only")
    gateway = make_gateway([provider], clock)
    request = LLMRequest("same request")

    first = gateway.complete(request)
    second = gateway.complete(request)

    assert first.cached is False
    assert second.cached is True
    assert second.text == first.text
    assert provider.calls == 1


def test_non_cacheable_response_is_not_cached():
    class NonCacheableProvider(ChaosMockProvider):
        def complete(self, request):
            self.calls += 1
            return LLMResponse("temporary", self.name, 5, cacheable=False)

    provider = NonCacheableProvider("only")
    gateway = make_gateway([provider], FakeClock())
    request = LLMRequest("do not cache")

    assert gateway.complete(request).text == "temporary"
    assert gateway.complete(request).text == "temporary"
    assert provider.calls == 2


def test_only_routes_to_requested_provider():
    clock = FakeClock()
    first = ChaosMockProvider("first")
    second = ChaosMockProvider("second")
    gateway = make_gateway([first, second], clock)

    response = gateway.complete(LLMRequest("specific provider"), only="second")

    assert response.provider == "second"
    assert first.calls == 0
    assert second.calls == 1


def test_gateway_can_exclude_failed_preferred_provider_for_fallback():
    first = ChaosMockProvider("preferred")
    second = ChaosMockProvider("backup")
    gateway = make_gateway([first, second], FakeClock())
    first.down = True

    response = gateway.complete(LLMRequest("fallback"), exclude={"preferred"})

    assert response.provider == "backup"
    assert first.calls == 0
    assert second.calls == 1


def test_rate_limit_cooldown_and_recovery():
    clock = FakeClock()
    limited = ChaosMockProvider("limited", rate_limit_rate=1.0)
    fallback = ChaosMockProvider("fallback")
    gateway = make_gateway([limited, fallback], clock)

    first = gateway.complete(LLMRequest("first request"))
    assert first.provider == "fallback"
    assert limited.calls == 1

    during_cooldown = gateway.complete(LLMRequest("during cooldown"))
    assert during_cooldown.provider == "fallback"
    assert limited.calls == 1

    clock.advance(31)
    limited.rate_limit_rate = 0.0
    after_recovery = gateway.complete(LLMRequest("after recovery"))

    assert after_recovery.provider == "limited"
    assert limited.calls == 2


def test_all_providers_failed():
    clock = FakeClock()
    first = ChaosMockProvider("first")
    second = ChaosMockProvider("second")
    first.down = True
    second.down = True
    gateway = make_gateway([first, second], clock)

    with pytest.raises(AllProvidersFailed):
        gateway.complete(LLMRequest("nothing available"))

    assert first.calls == 1
    assert second.calls == 1


def test_priority_queue_dispatches_urgent_request_first():
    class RecordingProvider(ChaosMockProvider):
        def __init__(self, name):
            super().__init__(name)
            self.prompts = []

        def complete(self, request):
            self.prompts.append(request.prompt)
            return super().complete(request)

    clock = FakeClock()
    provider = RecordingProvider("only")
    gateway = make_gateway([provider], clock)
    gateway.submit(LLMRequest("later", priority=5))
    gateway.submit(LLMRequest("urgent", priority=1))
    gateway.submit(LLMRequest("middle", priority=3))

    assert gateway.pending() == 3
    gateway.run_next()
    gateway.run_next()
    gateway.run_next()

    assert provider.prompts == ["urgent", "middle", "later"]
    assert gateway.pending() == 0


def test_provider_stats_only_report_quota_headroom():
    clock = FakeClock()
    provider = ChaosMockProvider("only")
    gateway = make_gateway([provider], clock)

    assert gateway.stats()["providers"] == {"only": {"headroom": 1.0}}


def test_unknown_provider_is_rejected_with_value_error():
    gateway = make_gateway([ChaosMockProvider("known")], FakeClock())
    with pytest.raises(ValueError, match="unknown provider: nope"):
        gateway.complete(LLMRequest("hi"), only="nope")


def test_all_quota_blocked_error_is_clear():
    provider = ChaosMockProvider("only")
    gateway = Gateway([provider], {"only": ProviderQuotaConfig(rpm_limit=1, tpm_limit=1)}, clock=FakeClock())
    with pytest.raises(AllProvidersFailed, match="all providers blocked by quota or cooldown"):
        gateway.complete(LLMRequest("too many estimated tokens"))
    assert provider.calls == 0


def test_usage_timestamp_is_read_after_slow_provider_call():
    clock = FakeClock()

    class SlowProvider(ChaosMockProvider):
        def complete(self, request):
            clock.advance(45)
            return LLMResponse("done", self.name, 2)

    gateway = make_gateway([SlowProvider("slow")], clock)
    gateway.complete(LLMRequest("slow call"))
    assert list(gateway.quota._req_times["slow"]) == [45]


def test_run_next_retains_request_on_failure_and_accepts_only():
    provider = ChaosMockProvider("only")
    provider.down = True
    gateway = make_gateway([provider], FakeClock())
    gateway.submit(LLMRequest("retry me"))
    with pytest.raises(AllProvidersFailed):
        gateway.run_next(only="only")
    assert gateway.pending() == 1

    provider.down = False
    response = gateway.run_next(only="only")
    assert response.provider == "only"
    assert gateway.pending() == 0


def test_rate_limit_cooldown_uses_time_after_provider_returns():
    clock = FakeClock()

    class SlowRateLimitedProvider(ChaosMockProvider):
        def complete(self, request):
            clock.advance(20)
            from zerocode.contracts.errors import RateLimited
            raise RateLimited(10)

    limited = SlowRateLimitedProvider("slow-limited")
    fallback = ChaosMockProvider("fallback")
    gateway = make_gateway([limited, fallback], clock)
    gateway.complete(LLMRequest("request"))

    assert gateway.quota._cooldown_until["slow-limited"] == 30


def test_repeated_question_with_new_context_serves_cached_response():
    provider = ChaosMockProvider("only")
    gateway = make_gateway([provider], FakeClock())

    first = gateway.complete(LLMRequest("New request: hi", cache_key="hi"))
    second = gateway.complete(
        LLMRequest("Conversation so far:\nuser: hi\nassistant: hey\n\nNew request: hi", cache_key="hi")
    )

    assert first.cached is False
    assert second.cached is True
    assert second.text == first.text
    assert provider.calls == 1
