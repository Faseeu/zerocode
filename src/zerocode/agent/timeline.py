"""Bounded per-file undo/redo history implemented with two stacks."""

from ..core.stack import Stack

DEFAULT_MAX_SNAPSHOTS = 50


class Timeline:
    """Keep recent snapshots and support undo, redo, and branch-on-new-edit."""

    def __init__(self, initial: str, max_snapshots: int = DEFAULT_MAX_SNAPSHOTS) -> None:
        if max_snapshots < 2:
            raise ValueError("max_snapshots must be at least 2")
        self._undo: Stack[str] = Stack(max_snapshots)
        self._redo: Stack[str] = Stack(max_snapshots)
        self._undo.push(initial)

    def current(self) -> str:
        return self._undo.peek()

    @property
    def current_index(self) -> int:
        return len(self._undo) - 1

    def can_undo(self) -> bool:
        return len(self._undo) > 1

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> str:
        if self.can_undo():
            self._redo.push(self._undo.pop())
        return self.current()

    def redo(self) -> str:
        if self.can_redo():
            self._undo.push(self._redo.pop())
        return self.current()

    def commit(self, snapshot: str) -> None:
        if snapshot == self.current():
            return
        self._redo.clear()
        self._undo.push(snapshot)

    def history(self) -> list[str]:
        """Return available snapshots from oldest to newest, including redo states."""
        return self._undo.values() + list(reversed(self._redo.values()))
