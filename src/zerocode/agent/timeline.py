from ..core.doubly_linked_list import DoublyLinkedList


class Timeline:
    def __init__(self, initial: str) -> None:
        self._list = DoublyLinkedList()
        self._cursor = self._list.push_back(initial)   # push_back returns the node
    def current(self) -> str:
        return self._cursor.value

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
