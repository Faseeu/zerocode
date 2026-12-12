from dataclasses import replace

from ..contracts.llm import LLMRequest, LLMResponse
from ..core.lru_map import LRUMap


def cache_key(req: LLMRequest) -> tuple[str, int]:
    """Whitespace-normalized prompt + max_tokens."""
    return (" ".join(req.prompt.split()), req.max_tokens)


class ResponseCache:
    def __init__(self, capacity: int = 256) -> None:
        self._map = LRUMap(capacity)
        self.hits = 0
        self.misses = 0

    def get(self, req: LLMRequest) -> LLMResponse | None:
        resp = self._map.get(cache_key(req))
        if resp is None:
            self.misses += 1
            return None
        self.hits += 1
        return replace(resp, cached=True)

    def put(self, req: LLMRequest, resp: LLMResponse) -> None:
        self._map.put(cache_key(req), resp)
