import heapq

from .quota_tracker import QuotaTracker


def rank_providers(
    chain: list[str],
    quota: QuotaTracker,
    est_tokens: int,
    now: float,
) -> list[str]:
    heap: list[tuple[float, int, str]] = []
    for order, name in enumerate(chain):
        if not quota.can_send(name, est_tokens, now):
            continue

        heapq.heappush(heap, (-quota.headroom_ratio(name, now), order, name))
    return [heapq.heappop(heap)[2] for _ in range(len(heap))]
