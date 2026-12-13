import pytest

from zerocode.core.doubly_linked_list import DoublyLinkedList


def test_push_front_and_back_keep_expected_order():
    items = DoublyLinkedList()
    items.push_back("middle")
    items.push_front("first")
    items.push_back("last")
    assert list(items) == ["first", "middle", "last"]
    assert len(items) == 3


def test_iter_and_reversed_iterate_in_opposite_directions():
    items = DoublyLinkedList()
    for value in [1, 2, 3]:
        items.push_back(value)
    assert list(items) == [1, 2, 3]
    assert list(reversed(items)) == [3, 2, 1]


def test_empty_list_iterates_both_directions():
    items = DoublyLinkedList()
    assert list(items) == []
    assert list(reversed(items)) == []


def test_pop_front_and_back_return_values_and_update_length():
    items = DoublyLinkedList()
    items.push_back("a")
    items.push_back("b")
    items.push_back("c")
    assert items.pop_front() == "a"
    assert items.pop_back() == "c"
    assert list(items) == ["b"]
    assert len(items) == 1


def test_pop_from_empty_list_raises_index_error():
    items = DoublyLinkedList()
    with pytest.raises(IndexError):
        items.pop_front()
    with pytest.raises(IndexError):
        items.pop_back()


def test_remove_head():
    items = DoublyLinkedList()
    nodes = [items.push_back(value) for value in ["a", "b", "c"]]
    items.remove(nodes[0])
    assert list(items) == ["b", "c"]
    assert len(items) == 2


def test_remove_middle():
    items = DoublyLinkedList()
    nodes = [items.push_back(value) for value in ["a", "b", "c"]]
    items.remove(nodes[1])
    assert list(items) == ["a", "c"]
    assert len(items) == 2


def test_remove_tail():
    items = DoublyLinkedList()
    nodes = [items.push_back(value) for value in ["a", "b", "c"]]
    items.remove(nodes[2])
    assert list(items) == ["a", "b"]
    assert len(items) == 2


def test_remove_only_node_leaves_empty_list():
    items = DoublyLinkedList()
    node = items.push_back("only")
    items.remove(node)
    assert list(items) == []
    assert len(items) == 0


def test_removing_same_node_twice_raises_value_error():
    items = DoublyLinkedList()
    node = items.push_back("only")
    items.remove(node)
    with pytest.raises(ValueError):
        items.remove(node)


def test_move_middle_node_to_front():
    items = DoublyLinkedList()
    nodes = [items.push_back(value) for value in ["a", "b", "c"]]
    items.move_to_front(nodes[1])
    assert list(items) == ["b", "a", "c"]
    assert len(items) == 3


def test_move_tail_node_to_front():
    items = DoublyLinkedList()
    nodes = [items.push_back(value) for value in ["a", "b", "c"]]
    items.move_to_front(nodes[2])
    assert list(items) == ["c", "a", "b"]


def test_moving_front_node_keeps_order_and_length():
    items = DoublyLinkedList()
    nodes = [items.push_back(value) for value in ["a", "b"]]
    items.move_to_front(nodes[0])
    assert list(items) == ["a", "b"]
    assert len(items) == 2


def test_moving_removed_node_raises_value_error():
    items = DoublyLinkedList()
    node = items.push_back("a")
    items.remove(node)
    with pytest.raises(ValueError):
        items.move_to_front(node)


def test_remove_and_move_reject_foreign_nodes_and_sentinels():
    first = DoublyLinkedList()
    second = DoublyLinkedList()
    node = first.push_back("owned by first")
    with pytest.raises(ValueError):
        second.remove(node)
    with pytest.raises(ValueError):
        second.move_to_front(node)
    with pytest.raises(ValueError):
        first.remove(first._head)
    with pytest.raises(ValueError):
        first.move_to_front(first._tail)
    assert list(first) == ["owned by first"]
    assert len(first) == 1
