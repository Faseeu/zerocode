from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderQuotaConfig:
    rpm_limit: int  # max requests per window
    tpm_limit: int  # max tokens per window
    window_sec: float = 60.0

    def __post_init__(self) -> None:
        if self.rpm_limit <= 0 or self.tpm_limit <= 0:
            raise ValueError("rpm_limit and tpm_limit must be positive")
        if self.window_sec <= 0:
            raise ValueError("window_sec must be positive")


class QuotaTracker:
    def __init__(self, configs: dict[str, ProviderQuotaConfig]) -> None:
        self._cfg = configs
        self._req_times: dict[str, deque[float]] = {p: deque() for p in configs}
        self._tok_events: dict[str, deque[tuple[float, int]]] = {
            p: deque() for p in configs
        }
        self._tok_totals: dict[str, int] = {p: 0 for p in configs}
        self._cooldown_until: dict[str, float] = {p: 0.0 for p in configs}

    def _evict_old(self, provider: str, now: float) -> None:
        cfg = self._cfg[provider]
        cutoff = now - cfg.window_sec
        reqs = self._req_times[provider]
        toks = self._tok_events[provider]

        while reqs and reqs[0] <= cutoff:
            reqs.popleft()

        while toks and toks[0][0] <= cutoff:
            _, n = toks.popleft()  # _  = time, n = tokens
            self._tok_totals[provider] = self._tok_totals[provider] - n

    def can_send(self, provider: str, estimated_tokens: int, now: float) -> bool:
        if now < self._cooldown_until[provider]:
            return False

        self._evict_old(provider, now)
        reqs = self._req_times[provider]
        cfg = self._cfg[provider]
        used_toks = self._tok_totals[provider]
        if len(reqs) + 1 > cfg.rpm_limit:
            return False

        if used_toks + estimated_tokens > cfg.tpm_limit:
            return False

        return True



    def record_usage(self, provider: str, tokens: int, now: float) -> None:
        p = provider
        self._evict_old(provider, now)
        self._req_times[p].append(now)
        self._tok_events[p].append((now, tokens))
        self._tok_totals[provider] += tokens

    def mark_rate_limited(
        self, provider: str, retry_after_sec: float, now: float
    ) -> None:
        self._cooldown_until[provider] = now + retry_after_sec

    def headroom_ratio(self, provider: str, now: float) -> float:
        if now < self._cooldown_until[provider]:
            return 0.0
        self._evict_old(provider, now)
        reqs_used = len(self._req_times[provider])
        cfg = self._cfg[provider]
        toks_used = self._tok_totals[provider]

        ratio =min(1.0,1 - reqs_used/cfg.rpm_limit, 1 - toks_used/cfg.tpm_limit)
        return max(0.0, ratio)
