from dataclasses import dataclass
from enum import Enum


class State(Enum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass
class _Entry:
    state: State = State.CLOSED
    failures: int = 0
    opened_at: float = 0.0


class CircuitBreaker:
    def __init__(
        self, failure_threshold: int = 3, recovery_timeout: float = 30.0
    ) -> None:
        self._threshold = failure_threshold
        self._timeout = recovery_timeout
        self._entries: dict[str, _Entry] = {}

    def _entry(self, provider: str) -> _Entry:
        return self._entries.setdefault(provider, _Entry())

    def state(self, provider: str) -> State:
        return self._entry(provider).state

    def record_success(self, provider: str) -> None:
        e = self._entry(provider)
        e.state = State.CLOSED
        e.failures = 0

    def record_failure(self, provider: str, now: float) -> None:
        e = self._entry(provider)
        e.failures += 1
        if e.state is State.HALF_OPEN or e.failures >= self._threshold:
            e.state = State.OPEN
            e.opened_at = now

    def can_execute(self, provider: str, now: float) -> bool:
        e = self._entry(provider)
        if e.state is State.OPEN:
            if now - e.opened_at >= self._timeout:
                e.state = State.HALF_OPEN
                return True
            return False
        return True
