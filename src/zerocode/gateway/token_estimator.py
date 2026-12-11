from ..contracts.llm import LLMRequest


def estimate_tokens(text: str) -> int:
    """Rough heuristic: ~4 characters per token. Not exact."""
    return max(1, len(text) // 4)


def estimate_request(req: LLMRequest) -> int:
    return estimate_tokens(req.prompt) + req.max_tokens
