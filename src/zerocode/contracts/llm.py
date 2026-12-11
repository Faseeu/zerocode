from dataclasses import dataclass


@dataclass(frozen=True)
class LLMRequest:
    prompt: str
    max_tokens: int = 256
    priority: int = 1  # lower number = more urgent


@dataclass(frozen=True)
class LLMResponse:
    text: str
    provider: str
    tokens_used: int
    cached: bool = False
