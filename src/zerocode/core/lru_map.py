from zerocode.core.doubly_linked_list import DoublyLinkedList


class LRUMap:
    def __init__(self, capacity: int) -> None:
        if capacity < 1:
            raise ValueError("Capacity should be >= 1")
        self._cap = capacity
        self._nodes = {}
        self._order = DoublyLinkedList()

    def __len__(self) -> int:
        return len(self._nodes)

    def __contains__(self, key) -> bool:
        return key in self._nodes

    def get(self, key, default=None):
        node = self._nodes.get(key)
        if node is None:
            return default

        self._order.move_to_front(node)

        return node.value[1]

    def put(self, key, value) -> None:
        node = self._nodes.get(key)
        if node is not None:
            node.value = (key, value)

            self._order.move_to_front(node)

            return

        self._nodes[key] = self._order.push_front((key, value))

        if len(self._nodes) > self._cap:
            old_key, _ = self._order.pop_back()
            del self._nodes[old_key]
