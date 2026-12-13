import pytest

from zerocode.core.stack import Stack


def test_stack_is_lifo_and_reports_empty_operations():
    stack = Stack[int]()
    stack.push(1)
    stack.push(2)
    assert stack.peek() == 2
    assert stack.pop() == 2
    assert stack.pop() == 1
    with pytest.raises(IndexError):
        stack.pop()
    with pytest.raises(IndexError):
        stack.peek()


def test_bounded_stack_discards_oldest_item():
    stack = Stack[int](max_size=2)
    for value in (1, 2, 3):
        stack.push(value)
    assert stack.values() == [2, 3]


def test_stack_rejects_invalid_capacity():
    with pytest.raises(ValueError):
        Stack(max_size=0)
