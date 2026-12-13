from dataclasses import dataclass, field


@dataclass(frozen=True)
class LLMRequest:
    prompt: str
    max_tokens: int = 256  # Gateway quota estimate only; not passed into Agno model runs.
    priority: int = 1  # lower number = more urgent


@dataclass(frozen=True)
class LLMResponse:
    text: str
    provider: str
    tokens_used: int
    cached: bool = False
    raw: object = field(default=None, compare=False, repr=False)
    cacheable: bool = True
