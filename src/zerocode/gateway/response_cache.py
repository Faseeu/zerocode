from dataclasses import replace

from ..contracts.llm import LLMRequest, LLMResponse
from ..core.lru_map import LRUMap


def cache_key(req: LLMRequest) -> str:
    """Whitespace-normalized prompt (Agno does not receive max_tokens)."""
    return " ".join(req.prompt.split())


class ResponseCache:
    def __init__(self, capacity: int = 256) -> None:
        self._map = LRUMap(capacity)
        self.hits = 0
        self.misses = 0

    def get(self, req: LLMRequest, provider: str | None = None) -> LLMResponse | None:
        resp = self._map.get(cache_key(req))
        if resp is None or (provider is not None and resp.provider != provider):
            self.misses += 1
            return None
        self.hits += 1
        return replace(resp, cached=True)

    def put(self, req: LLMRequest, resp: LLMResponse) -> None:
        self._map.put(cache_key(req), resp)
