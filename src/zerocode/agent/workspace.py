from pathlib import Path

from .timeline import Timeline

MAX_FILE_BYTES = 100_000
MAX_LISTED = 200


class WorkspaceError(Exception):
    """A tool call was refused (bad path, too big, syntax error...)."""


class Workspace:
    """The only folder the agent may touch. Every write is a Timeline snapshot."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._timelines: dict[str, Timeline] = {}

    def resolve(self, rel: str) -> Path:
        p = (self.root / rel).resolve()          # follows symlinks and ".."
        if not p.is_relative_to(self.root):
            raise WorkspaceError(f"path escapes the workspace: {rel}")
        return p

    def list_files(self) -> list[str]:
        out = []
        for p in self.root.rglob("*"):
            rel = p.relative_to(self.root)
            if p.is_file() and not any(part.startswith(".") or part == "__pycache__"
                                       for part in rel.parts):
                out.append(str(rel))
        return sorted(out)[:MAX_LISTED]

    def read(self, rel: str) -> str:
        p = self.resolve(rel)
        if not p.is_file():
            raise WorkspaceError(f"no such file: {rel}")
        return p.read_text(errors="replace")

    def write(self, rel: str, content: str) -> str:
        p = self.resolve(rel)
        if p == self.root or p.is_dir():
            raise WorkspaceError(f"not a file path: {rel}")
        if len(content.encode()) > MAX_FILE_BYTES:
            raise WorkspaceError("file too large")
        if p.suffix == ".py":
            try:
                compile(content, rel, "exec")
            except SyntaxError as e:
                raise WorkspaceError(f"refused, syntax error: {e}") from e
        key = str(p.relative_to(self.root))
        tl = self._timelines.get(key)
        if tl is None:                           # first snapshot = what was there before
            tl = Timeline(p.read_text() if p.exists() else "")
            self._timelines[key] = tl
        tl.commit(content)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
        return key

    def undo(self, rel: str) -> str:
        p = self.resolve(rel)
        key = str(p.relative_to(self.root))
        tl = self._timelines.get(key)
        if tl is None or not tl.can_undo():
            raise WorkspaceError(f"nothing to undo for {rel}")
        p.write_text(tl.undo())
        return key

    def redo(self, rel: str) -> str:
        """Restore the next workspace snapshot for a file."""
        p = self.resolve(rel)
        key = str(p.relative_to(self.root))
        tl = self._timelines.get(key)
        if tl is None or not tl.can_redo():
            raise WorkspaceError(f"nothing to redo for {rel}")
        p.write_text(tl.redo())
        return key

    def timeline_info(self, rel: str) -> tuple[list[str], int]:
        """Return a file's snapshots and the index of its active snapshot."""
        p = self.resolve(rel)
        key = str(p.relative_to(self.root))
        tl = self._timelines.get(key)
        if tl is None:
            return ([p.read_text() if p.is_file() else ""], 0)

        history = tl.history()
        node = tl._list._head.next
        current_index = 0
        while node is not tl._list._tail:
            if node is tl._cursor:
                break
            current_index += 1
            node = node.next
        return history, current_index
        
