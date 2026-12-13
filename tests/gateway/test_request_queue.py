import pytest

from zerocode.contracts.llm import LLMRequest
from zerocode.gateway.request_queue import RequestQueue


def test_priority_order():
    q = RequestQueue()
    q.push(LLMRequest("low", priority=5))
    q.push(LLMRequest("urgent", priority=1))
    assert q.pop().prompt == "urgent"
    assert q.pop().prompt == "low"


def test_equal_priority_is_fifo():
    q = RequestQueue()
    for name in ["first", "second", "third"]:
        q.push(LLMRequest(name, priority=1))
    assert [q.pop().prompt for _ in range(3)] == ["first", "second", "third"]


def test_empty_pop_raises():
    with pytest.raises(IndexError):
        RequestQueue().pop()


def test_peek_returns_next_without_removing_it():
    queue = RequestQueue()
    request = LLMRequest("peek me")
    queue.push(request)
    assert queue.peek() is request
    assert len(queue) == 1
    assert queue.pop() is request
