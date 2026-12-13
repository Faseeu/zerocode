import pytest

from zerocode.gateway.quota_tracker import ProviderQuotaConfig, QuotaTracker


def make(rpm=2, tpm=100):
    return QuotaTracker({"p": ProviderQuotaConfig(rpm_limit=rpm, tpm_limit=tpm)})


def test_token_limit():
    q = make()
    q.record_usage("p", 60, now=0)
    assert not q.can_send("p", 50, now=10)   # 60 + 50 > 100
    assert q.can_send("p", 40, now=10)       # 60 + 40 == 100, allowed


def test_request_limit():
    q = make(rpm=2, tpm=10_000)
    q.record_usage("p", 1, now=0)
    q.record_usage("p", 1, now=1)
    assert not q.can_send("p", 1, now=2)


def test_window_slides():
    q = make()
    q.record_usage("p", 60, now=0)
    assert not q.can_send("p", 50, now=59)   # still inside the window
    assert q.can_send("p", 100, now=61)      # event expired, tokens freed


def test_can_send_does_not_record():
    q = make(rpm=1)
    for _ in range(5):
        assert q.can_send("p", 1, now=0)


def test_rate_limited_cooldown():
    q = make()
    q.mark_rate_limited("p", retry_after_sec=30, now=10)
    assert not q.can_send("p", 1, now=25)
    assert q.can_send("p", 1, now=40)


def test_headroom_fresh_and_used():
    q = make(rpm=10, tpm=100)
    assert q.headroom_ratio("p", now=0) == pytest.approx(1.0)
    q.record_usage("p", 50, now=0)           # req 1/10 -> 0.9, tok 50/100 -> 0.5
    assert q.headroom_ratio("p", now=1) == pytest.approx(0.5)


def test_headroom_zero_in_cooldown():
    q = make()
    q.mark_rate_limited("p", 30, now=0)
    assert q.headroom_ratio("p", now=5) == 0.0


def test_quota_config_rejects_non_positive_limits():
    with pytest.raises(ValueError):
        ProviderQuotaConfig(rpm_limit=0, tpm_limit=1)
    with pytest.raises(ValueError):
        ProviderQuotaConfig(rpm_limit=1, tpm_limit=0)
    with pytest.raises(ValueError):
        ProviderQuotaConfig(rpm_limit=1, tpm_limit=1, window_sec=0)
