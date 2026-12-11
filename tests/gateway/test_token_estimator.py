from zerocode.contracts.llm import LLMRequest
from zerocode.gateway.token_estimator import estimate_request, estimate_tokens


def test_estimate_tokens():
    assert estimate_tokens("") == 1
    assert estimate_tokens("a" * 40) == 10


def test_estimate_request_includes_max_tokens():
    req = LLMRequest(prompt="a" * 40, max_tokens=100)
    assert estimate_request(req) == 110

    