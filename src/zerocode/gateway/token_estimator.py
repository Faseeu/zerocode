from ..contracts.llm import LLMRequest


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


def estimate_request(req: LLMRequest) -> int:
    return estimate_tokens(req.prompt) + req.max_tokens
