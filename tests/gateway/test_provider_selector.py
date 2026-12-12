from zerocode.gateway.circuit_breaker import CircuitBreaker
from zerocode.gateway.provider_selector import rank_providers
from zerocode.gateway.quota_tracker import ProviderQuotaConfig, QuotaTracker


def setup(rpm=10, tpm=1000):
    cfg = ProviderQuotaConfig(rpm, tpm)
    q = QuotaTracker({"a": cfg, "b": cfg})
    cb = CircuitBreaker(failure_threshold=1, recovery_timeout=30)
    return q, cb


def test_ties_keep_chain_order():
    q, cb = setup()
    assert rank_providers(["a", "b"], q, cb, 10, now=0) == ["a", "b"]


def test_more_headroom_goes_first():
    q, cb = setup()
    q.record_usage("a", 500, now=0)
    assert rank_providers(["a", "b"], q, cb, 10, now=1) == ["b", "a"]


def test_open_breaker_is_skipped():
    q, cb = setup()
    cb.record_failure("a", now=0)
    assert rank_providers(["a", "b"], q, cb, 10, now=1) == ["b"]


def test_full_quota_is_skipped():
    q, cb = setup(rpm=1)
    q.record_usage("a", 1, now=0)
    assert rank_providers(["a", "b"], q, cb, 10, now=1) == ["b"]
