"""Bounded per-file undo/redo history implemented with two stacks."""

from ..core.stack import Stack

DEFAULT_MAX_SNAPSHOTS = 50
Snapshot = str | None  # None means the file did not exist at that point.


class Timeline:
    """Keep recent snapshots and support undo, redo, and branch-on-new-edit."""

    def __init__(self, initial: Snapshot, max_snapshots: int = DEFAULT_MAX_SNAPSHOTS) -> None:
        if max_snapshots < 2:
            raise ValueError("max_snapshots must be at least 2")
        self._undo: Stack[Snapshot] = Stack(max_snapshots)
        self._redo: Stack[Snapshot] = Stack(max_snapshots)
        self._undo.push(initial)

    def current(self) -> Snapshot:
        return self._undo.peek()

    @property
    def current_index(self) -> int:
        return len(self._undo) - 1

    def can_undo(self) -> bool:
        return len(self._undo) > 1

    def can_redo(self) -> bool:
        return bool(self._redo)

    def peek_undo(self) -> Snapshot:
        if not self.can_undo():
            raise IndexError("nothing to undo")
        return self._undo.peek_below_top()

    def peek_redo(self) -> Snapshot:
        return self._redo.peek()

    def undo(self) -> Snapshot:
        if self.can_undo():
            self._redo.push(self._undo.pop())
        return self.current()

    def redo(self) -> Snapshot:
        if self.can_redo():
            self._undo.push(self._redo.pop())
        return self.current()

    def commit(self, snapshot: Snapshot) -> None:
        if snapshot == self.current():
            return
        self._redo.clear()
        self._undo.push(snapshot)

    def history(self) -> list[Snapshot]:
        """Return available snapshots from oldest to newest, including redo states."""
        return self._undo.values() + list(reversed(self._redo.values()))
