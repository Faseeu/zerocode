"""Workspace file operations shared by the agent and both user interfaces."""

from collections.abc import Callable
from pathlib import Path

from .sandbox import RunResult
from .sandbox import run_python as execute_python
from .timeline import Timeline

MAX_FILE_BYTES = 100_000
MAX_LISTED = 200


class WorkspaceError(Exception):
    """A workspace operation could not be completed."""


class Workspace:
    """A safe, reusable interface for files, history, search, and Python runs."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self._timelines: dict[str, Timeline] = {}

    def resolve(self, relative_path: str) -> Path:
        path = (self.root / relative_path).resolve()
        if not path.is_relative_to(self.root):
            raise WorkspaceError(f"path escapes the workspace: {relative_path}")
        return path

    def list_files(self) -> list[str]:
        paths = (
            path.relative_to(self.root)
            for path in self.root.rglob("*")
            if path.is_file()
        )
        visible = [
            str(path)
            for path in paths
            if not any(
                part.startswith(".") or part == "__pycache__" for part in path.parts
            )
        ]
        return sorted(visible)[:MAX_LISTED]

    def read(self, relative_path: str) -> str:
        path = self.resolve(relative_path)
        if not path.is_file():
            raise WorkspaceError(f"no such file: {relative_path}")
        try:
            return path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            raise WorkspaceError(f"could not read {relative_path}: {exc}") from exc

    def search(self, query: str, max_results: int = 100) -> list[str]:
        """Return case-insensitive matching lines as ``path:line: text``."""
        if not query.strip():
            raise WorkspaceError("search query cannot be empty")
        if max_results <= 0:
            return []
        matches = []
        for relative_path in self.list_files():
            for number, line in enumerate(self.read(relative_path).splitlines(), 1):
                if query.casefold() in line.casefold():
                    matches.append(f"{relative_path}:{number}: {line.strip()}")
                    if len(matches) >= max_results:
                        return matches
        return matches

    def write(self, relative_path: str, content: str) -> str:
        path = self.resolve(relative_path)
        if path == self.root or path.is_dir():
            raise WorkspaceError(f"not a file path: {relative_path}")
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise WorkspaceError("file too large")
        if path.suffix == ".py":
            try:
                compile(content, relative_path, "exec")
            except SyntaxError as exc:
                raise WorkspaceError(f"refused, syntax error: {exc}") from exc

        key = str(path.relative_to(self.root))
        timeline = self._timelines.get(key)
        try:
            disk_before = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        except OSError as exc:
            raise WorkspaceError(f"could not write {relative_path}: {exc}") from exc

        if timeline is None:
            timeline = self._timelines[key] = Timeline(disk_before)
        elif disk_before != timeline.current():
            timeline.commit(disk_before)
        timeline.commit(content)
        return key

    def edit(
        self,
        relative_path: str,
        old_text: str,
        new_text: str,
        replace_all: bool = False,
    ) -> int:
        if not old_text:
            raise WorkspaceError("old text cannot be empty")
        current = self.read(relative_path)
        count = current.count(old_text)
        if not count:
            raise WorkspaceError(f"text not found in {relative_path}")
        if count > 1 and not replace_all:
            raise WorkspaceError(
                f"found {count} matches; provide unique text or set replace_all"
            )
        updated = (
            current.replace(old_text, new_text)
            if replace_all
            else current.replace(old_text, new_text, 1)
        )
        self.write(relative_path, updated)
        return count

    def run_python(
        self,
        relative_path: str,
        timeout: float = 30.0,
        on_output: Callable[[str], None] | None = None,
    ) -> RunResult:
        path = self.resolve(relative_path)
        if not path.is_file() or path.suffix != ".py":
            raise WorkspaceError(f"not a Python file in the workspace: {relative_path}")
        try:
            return execute_python(path, timeout=timeout, on_output=on_output)
        except OSError as exc:
            raise WorkspaceError(f"could not run {relative_path}: {exc}") from exc

    def undo(self, relative_path: str) -> str:
        return self._restore(relative_path, "undo")

    def redo(self, relative_path: str) -> str:
        return self._restore(relative_path, "redo")

    def _restore(self, relative_path: str, direction: str) -> str:
        path = self.resolve(relative_path)
        key = str(path.relative_to(self.root))
        timeline = self._timelines.get(key)
        if timeline is None:
            raise WorkspaceError(f"nothing to {direction} for {relative_path}")
        try:
            disk_now = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
        except OSError as exc:
            raise WorkspaceError(f"could not read {relative_path}: {exc}") from exc
        if disk_now != timeline.current():
            timeline.commit(disk_now)

        if direction == "undo":
            if not timeline.can_undo():
                raise WorkspaceError(f"nothing to undo for {relative_path}")
            snapshot = timeline.peek_undo()
        else:
            if not timeline.can_redo():
                raise WorkspaceError(f"nothing to redo for {relative_path}")
            snapshot = timeline.peek_redo()
        try:
            if snapshot is None:
                path.unlink(missing_ok=True)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(snapshot, encoding="utf-8")
        except OSError as exc:
            raise WorkspaceError(f"could not restore {relative_path}: {exc}") from exc
        if direction == "undo":
            timeline.undo()
        else:
            timeline.redo()
        return key

    def timeline_info(self, relative_path: str) -> tuple[list[str | None], int]:
        path = self.resolve(relative_path)
        key = str(path.relative_to(self.root))
        timeline = self._timelines.get(key)
        if timeline is None:
            try:
                current = path.read_text(encoding="utf-8", errors="replace") if path.is_file() else None
            except OSError as exc:
                raise WorkspaceError(f"could not read {relative_path}: {exc}") from exc
            return [current], 0
        return timeline.history(), timeline.current_index
