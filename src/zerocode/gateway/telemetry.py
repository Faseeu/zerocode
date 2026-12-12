import math
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    t: float
    kind: str       # cache_hit | success | failure | rate_limited | all_failed
    provider: str = ""


class Telemetry:
    def __init__(self, max_events: int = 1000) -> None:
        self.events: deque[Event] = deque(maxlen=max_events)  # old events fall off
        self._counts: dict[str, int] = {}

    def log(self, t: float, kind: str, provider: str = "") -> None:
        self.events.append(Event(t, kind, provider))
        self._counts[kind] = self._counts.get(kind, 0) + 1

    def count(self, kind: str) -> int:
        return self._counts.get(kind, 0)


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile, p in [0, 100]."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)  # prototype: swap for your merge sort later
    k = math.ceil(p / 100 * len(ordered)) - 1
    return ordered[max(0, min(k, len(ordered) - 1))]
