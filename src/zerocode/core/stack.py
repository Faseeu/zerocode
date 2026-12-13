"""Small LIFO stack used by workspace undo and redo history."""

from typing import Generic, TypeVar

T = TypeVar("T")


class Stack(Generic[T]):
    """List-backed stack with optional oldest-item eviction at a fixed limit."""

    def __init__(self, max_size: int | None = None) -> None:
        if max_size is not None and max_size < 1:
            raise ValueError("max_size must be at least 1")
        self._items: list[T] = []
        self.max_size = max_size

    def __len__(self) -> int:
        return len(self._items)

    def __bool__(self) -> bool:
        return bool(self._items)

    def push(self, item: T) -> None:
        self._items.append(item)
        if self.max_size is not None and len(self._items) > self.max_size:
            del self._items[0]

    def pop(self) -> T:
        if not self._items:
            raise IndexError("pop from empty stack")
        return self._items.pop()

    def peek(self) -> T:
        if not self._items:
            raise IndexError("peek from empty stack")
        return self._items[-1]

    def peek_below_top(self) -> T:
        if len(self._items) < 2:
            raise IndexError("stack has fewer than two items")
        return self._items[-2]

    def clear(self) -> None:
        self._items.clear()

    def values(self) -> list[T]:
        """Return a copy in bottom-to-top order."""
        return self._items.copy()
