from zerocode.gateway.provider_selector import rank_providers
from zerocode.gateway.quota_tracker import ProviderQuotaConfig, QuotaTracker


def make_quota(rpm=10, tpm=1000):
    config = ProviderQuotaConfig(rpm, tpm)
    return QuotaTracker({"a": config, "b": config})


def test_ties_keep_chain_order():
    quota = make_quota()
    assert rank_providers(["a", "b"], quota, 10, now=0) == ["a", "b"]


def test_more_headroom_goes_first():
    quota = make_quota()
    quota.record_usage("a", 500, now=0)
    assert rank_providers(["a", "b"], quota, 10, now=1) == ["b", "a"]


def test_rate_limited_provider_is_skipped_during_cooldown():
    quota = make_quota()
    quota.mark_rate_limited("a", retry_after_sec=30, now=0)
    assert rank_providers(["a", "b"], quota, 10, now=1) == ["b"]


def test_full_quota_is_skipped():
    quota = make_quota(rpm=1)
    quota.record_usage("a", 1, now=0)
    assert rank_providers(["a", "b"], quota, 10, now=1) == ["b"]
