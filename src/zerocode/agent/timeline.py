from ..core.doubly_linked_list import DoublyLinkedList


class Timeline:
    """Per-file snapshots with undo, redo, and branch-on-new-edit behavior."""
    def __init__(self, initial: str) -> None:
        self._list = DoublyLinkedList()
        self._cursor = self._list.push_back(initial)

    def current(self) -> str:
        return self._cursor.value

    @property
    def current_index(self) -> int:
        index = 0
        node = self._list._head.next
        while node is not self._list._tail and node is not self._cursor:
            index += 1
            node = node.next
        return index

    def can_undo(self) -> bool:
        return self._cursor.prev is not self._list._head

    def can_redo(self) -> bool:
        return self._cursor.next is not self._list._tail

    def undo(self) -> str:
        if self.can_undo():
            self._cursor = self._cursor.prev
        return self.current()

    def redo(self) -> str:
        if self.can_redo():
            self._cursor = self._cursor.next
        return self.current()

    def commit(self, snapshot: str) -> None:
        while self.can_redo():
            self._list.remove(self._cursor.next)   # delete the redo branch
        self._cursor = self._list.push_back(snapshot)  # append, move cursor

    def history(self) -> list[str]:
        out = []
        node = self._list._head.next                 # first real node
        while node is not self._list._tail:
            out.append(node.value)
            node = node.next
        return out
