import heapq
import itertools

from ..contracts.llm import LLMRequest


class RequestQueue:


    def __init__(self) -> None:
        self._heap: list[tuple[int, int, LLMRequest]] = []
        self._counter = itertools.count()

    def push(self, req: LLMRequest) -> None:
        heapq.heappush(self._heap, (req.priority, next(self._counter), req))

    def peek(self) -> LLMRequest:
        if not self._heap:
            raise IndexError("queue is empty")
        return self._heap[0][2]

    def pop(self) -> LLMRequest:
        if not self._heap:
            raise IndexError("queue is empty")
        return heapq.heappop(self._heap)[2]

    def __len__(self) -> int:
        return len(self._heap)
