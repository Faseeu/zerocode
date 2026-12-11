from zerocode.gateway.circuit_breaker import CircuitBreaker, State


def test_trips_after_threshold():
    cb = CircuitBreaker(failure_threshold=3, recovery_timeout=30)
    for _ in range(2):
        cb.record_failure("p", now=0)
    assert cb.can_execute("p", now=1)
    cb.record_failure("p", now=1)
    assert cb.state("p") is State.OPEN
    assert not cb.can_execute("p", now=2)


def test_half_open_probe_succeeds():
    cb = CircuitBreaker(failure_threshold=1, recovery_timeout=30)
    cb.record_failure("p", now=0)
    assert not cb.can_execute("p", now=10)
    assert cb.can_execute("p", now=30)
    assert cb.state("p") is State.HALF_OPEN
    cb.record_success("p")
    assert cb.state("p") is State.CLOSED


def test_half_open_probe_fails_reopens():
    cb = CircuitBreaker(failure_threshold=1, recovery_timeout=30)
    cb.record_failure("p", now=0)
    assert cb.can_execute("p", now=30)
    cb.record_failure("p", now=30)
    assert cb.state("p") is State.OPEN
    assert not cb.can_execute("p", now=40)
    assert cb.can_execute("p", now=60)
    