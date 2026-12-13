from zerocode.contracts.llm import LLMRequest, LLMResponse
from zerocode.gateway.response_cache import ResponseCache

RESP = LLMResponse("hi", "p", 10)


def test_miss_then_hit():
    c = ResponseCache()
    req = LLMRequest("hello world")
    assert c.get(req) is None
    c.put(req, RESP)
    got = c.get(req)
    assert got is not None and got.text == "hi" and got.cached is True
    assert (c.hits, c.misses) == (1, 1)


def test_whitespace_is_normalized():
    c = ResponseCache()
    c.put(LLMRequest("hello   world\n"), RESP)
    assert c.get(LLMRequest("hello world")) is not None


def test_max_tokens_does_not_split_cache_when_not_passed_to_provider():
    c = ResponseCache()
    c.put(LLMRequest("hi", max_tokens=100), RESP)
    assert c.get(LLMRequest("hi", max_tokens=200)) is not None


def test_provider_mismatch_is_counted_as_cache_miss():
    c = ResponseCache()
    c.put(LLMRequest("hi"), LLMResponse("hi", "A", 1))
    assert c.get(LLMRequest("hi"), provider="B") is None
    assert (c.hits, c.misses) == (0, 1)
    assert c.get(LLMRequest("hi"), provider="A") is not None
    assert (c.hits, c.misses) == (1, 1)


def test_evicts_when_full():
    c = ResponseCache(capacity=1)
    c.put(LLMRequest("a"), RESP)
    c.put(LLMRequest("b"), RESP)
    assert c.get(LLMRequest("a")) is None
