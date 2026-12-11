from zerocode.core.doubly_linked_list import DoublyLinkedList


class LRUMap:
    """Fixed-capacity cache. When full, evicts the least recently used key.

    State:
        _cap    : int                  max number of keys
        _nodes  : dict                 key -> Node in _order
        _order  : DoublyLinkedList     front = most recent, back = oldest
                                       each node's value is the tuple (key, value)
    """

    def __init__(self, capacity: int) -> None:
        """Store capacity and create the empty dict and DLL.
        Raise ValueError if capacity < 1."""
        if capacity < 1:
            raise ValueError("Capacity should be >= 1")
        self._cap = capacity
        self._nodes = {}
        self._order = DoublyLinkedList()

    def __len__(self) -> int:
        """Number of keys currently stored."""
        return len(self._nodes)

    def __contains__(self, key) -> bool:
        """True if key is stored. Must NOT change recency order."""
        return key in self._nodes

    def get(self, key, default=None):
        """Miss  -> return default.
        Hit   -> mark the key as most recently used, return its value."""
        node = self._nodes.get(key)
        if node is None:
            return default

        self._order.move_to_front(node)

        return node.value[1]

    def put(self, key, value) -> None:
        """Existing key -> replace its value, mark it most recent. Size unchanged.
        New key      -> insert as most recent. If size now exceeds capacity,
                        evict the oldest entry (from BOTH _order and _nodes)."""

        node = self._nodes.get(key)
        if node is not None:
            node.value = (key, value)

            self._order.move_to_front(node)

            return

        self._nodes[key] = self._order.push_front((key, value))

        if len(self._nodes) > self._cap:
            old_key, _ = self._order.pop_back()
            del self._nodes[old_key]
