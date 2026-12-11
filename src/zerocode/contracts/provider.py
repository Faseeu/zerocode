from typing import Protocol

from .llm import LLMRequest, LLMResponse


class Provider(Protocol):
    name: str

    def complete(self, req: LLMRequest) -> LLMResponse: ...
