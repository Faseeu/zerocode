# ZeroCode — project context and production source snapshot

A portable context aid; live repository code and tests are authoritative. This file embeds production Python source only. **No test files or test code are included.** Refresh the appendix when source changes.

## Project overview

ZeroCode is a Python 3.13+ coding agent with Rich terminal, NiceGUI browser, and one-shot CLI interfaces. Agno model agents are adapters behind a gateway that routes providers, applies per-minute quotas, caches eligible responses, records telemetry, and queues prioritized requests. All agents and interfaces use the shared workspace API.

## Runtime and contracts

- `app.build_gateway(workspace)` returns a `Gateway`; each configured model agent uses the same `Workspace`.
- If a configured provider SDK cannot import or its model config is invalid (`ImportError`/`ValueError`), gateway creation skips that model and reports the reason; surviving models and local workspace functions remain usable. The terminal treats a selected model as preferred and retries other configured models after common transient 503/429 failures; `/model 0` enables automatic routing.
- `Workspace` centralizes path-scoped read/list/search/write/edit/run/undo/redo. Writes are UTF-8, Python sources are syntax-checked, and edits maintain bounded per-file history.
- Undo/redo uses two bounded stacks (50 snapshots by default); `None` is a snapshot meaning the file did not exist. A new edit clears redo history. Disk writes happen before history advancement; external disk edits are synchronized into history.
- The Rich terminal queue uses in-memory `Task` records with status/result/error and runs sequentially. A `responded` status means the agent returned a reply, not that the user’s requested work was independently verified complete; failed and unstarted tasks remain retryable. Tasks are independent prompts and do not share prior task context; the queue is not persistent or multi-user scheduling.
- Agno tool calls are limited to 15 per run. Python subprocesses have a timeout, no stdin, UTF-8 I/O, and a minimal environment that excludes parent API keys. This runner is **not a security sandbox**; never execute untrusted code.
- The NiceGUI UI supplies recent user/assistant turns explicitly as provider-independent prompt context. The Rich terminal accepts slash commands while the model picker is open. Its `list_files` agent tool tolerates an empty path argument emitted by some models. `ZEROCODE_MODEL` selects the initial model when configured; otherwise the first available model is used.
- Gateway enforcement currently covers RPM/TPM windows only. Model-catalog daily/monthly limits are informational. The offline demo uses mock providers and requires no key/network.

## DSA map

| Structure | Implementation | Purpose |
|---|---|---|
| Doubly linked list + dictionary | `core/doubly_linked_list.py`, `core/lru_map.py` | O(1) LRU recency and eviction |
| Stack | `core/stack.py` | Bounded two-stack file undo/redo |
| Priority heap | `gateway/request_queue.py` | Stable priority scheduling; queue item remains on route failure |
| Sliding windows | `gateway/quota_tracker.py` | Per-minute request/token quotas |
| Provider ranking heap | `gateway/provider_selector.py` | Select eligible providers by quota headroom |
| Ring buffer | `gateway/telemetry.py` | Bounded event history |

## Useful files and commands

Composition/models: `src/zerocode/app.py`, `src/zerocode/model_config.py`. Gateway: `src/zerocode/gateway/`. Agent/workspace/sandbox: `src/zerocode/agent/`, `src/zerocode/adapters/`. Interfaces: `src/zerocode/terminal_ui.py`, `src/zerocode/ui/`. Docs: `README.md`, `docs/architecture.md`.

```bash
uv sync
uv run pytest -q
uv run zerocode-tui --workspace ./workspace
uv run zerocode "Explain an LRU cache"
uv run zerocode-ui
python scripts/demo.py
```
## Production source appendix

All Python implementation files in `src/zerocode/` and `scripts/demo.py` are embedded below, including the Rich terminal UI. Test files are deliberately excluded.

### `src/zerocode/__init__.py`

```python
def main() -> None:
    from .__main__ import main as run

    run()
```

### `src/zerocode/__main__.py`

```python
from .main import main


if __name__ == "__main__":
    main()
```

### `src/zerocode/adapters/agno_provider.py`

```python
"""Adapter from Agno Agent runs to the gateway provider contract."""

from ..contracts.errors import ProviderDown, RateLimited
from ..contracts.llm import LLMRequest, LLMResponse


def _rate_limit_delay(exc: Exception) -> float | None:
    response = getattr(exc, "response", None)
    status = (
        getattr(exc, "status_code", None)
        or getattr(exc, "code", None)
        or getattr(response, "status_code", None)
    )
    try:
        is_rate_limit = int(status) == 429
    except (TypeError, ValueError):
        is_rate_limit = type(exc).__name__ in {
            "RateLimitError", "ModelRateLimitError", "ResourceExhausted"
        }
    if not is_rate_limit:
        return None

    headers = getattr(response, "headers", None) or getattr(exc, "headers", None) or {}
    retry_after = headers.get("Retry-After") if hasattr(headers, "get") else None
    try:
        return max(0.0, float(retry_after)) if retry_after is not None else 30.0
    except (TypeError, ValueError):
        return 30.0


class AgnoProvider:
    def __init__(self, name: str, agent) -> None:
        self.name = name
        self.agent = agent

    def complete(self, req: LLMRequest) -> LLMResponse:
        try:
            run = self.agent.run(req.prompt)
        except Exception as exc:
            retry_after = _rate_limit_delay(exc)
            if retry_after is not None:
                raise RateLimited(retry_after) from exc
            raise ProviderDown(str(exc)) from exc

        status = getattr(run, "status", None)
        status = getattr(status, "value", status)
        if str(status).lower() in {"error", "failed"}:
            message = getattr(run, "content", None) or "Agno agent run failed."
            raise ProviderDown(str(message))

        metrics = getattr(run, "metrics", None)
        tokens = getattr(metrics, "total_tokens", 0) if metrics is not None else 0
        if not tokens:
            tokens = len(req.prompt) // 4 + 20
        return LLMResponse(
            text=str(getattr(run, "content", "") or ""),
            provider=self.name,
            tokens_used=tokens,
            raw=run,
            cacheable=not (getattr(run, "is_paused", False) or bool(getattr(run, "tools", None))),
        )
```

### `src/zerocode/adapters/chaos_mock.py`

```python
import random

from ..contracts.errors import ProviderDown, RateLimited
from ..contracts.llm import LLMRequest, LLMResponse



class ChaosMockProvider:
    """Fake provider that fails on command. Seeded, so runs are reproducible."""

    def __init__(self, name: str, fail_rate: float = 0.0,
                 rate_limit_rate: float = 0.0, seed: int = 0) -> None:
        self.name = name
        self.fail_rate = fail_rate
        self.rate_limit_rate = rate_limit_rate
        self.down = False  # flip to True to simulate a full outage
        self.calls = 0
        self._rng = random.Random(seed)

    def complete(self, req: LLMRequest) -> LLMResponse:
        self.calls += 1
        if self.down:
            raise ProviderDown(self.name)
        r = self._rng.random()
        if r < self.rate_limit_rate:
            raise RateLimited(30.0)
        if r < self.rate_limit_rate + self.fail_rate:
            raise ProviderDown(self.name)

        tokens = max(1, len(req.prompt) // 4) + 20
        return LLMResponse(f"mock answer from {self.name}", self.name, tokens)
```

### `src/zerocode/agent/__init__.py`

```python

```

### `src/zerocode/agent/agent.py`

```python
"""Agno agent setup and adapters for the shared workspace tools."""

from agno.agent import Agent
from agno.tools import tool

from ..model_config import create_model
from .workspace import Workspace, WorkspaceError

INSTRUCTIONS = """You are an autonomous coding assistant working in the supplied workspace.
Use the workspace tools to inspect, create, edit, run, and undo files as needed.
Keep changes focused, test them when useful, and report results accurately."""


def workspace_tools(workspace: Workspace) -> list:
    """Expose Workspace operations to the agent without duplicating their logic."""

    @tool
    def read_file(path: str) -> str:
        """Read a workspace file. Args: path, workspace-relative file path."""
        return _workspace_call(workspace.read, path)

    @tool
    def list_files(path: str = "") -> str:
        """List visible workspace files. Omit path; it is accepted for compatibility."""
        if path.strip():
            return "Error: list_files lists the whole workspace; omit the path argument."
        files = workspace.list_files()
        return "\n".join(files) if files else "Workspace is empty."

    @tool
    def search_content(query: str) -> str:
        """Search workspace text. Args: query, case-insensitive text to find."""
        matches = _workspace_call(workspace.search, query)
        return matches if isinstance(matches, str) else "\n".join(matches) or "No matches."

    @tool
    def write_file(path: str, content: str) -> str:
        """Create or replace a workspace file."""
        result = _workspace_call(workspace.write, path, content)
        return result if result.startswith("Error:") else f"Wrote {result}."

    @tool
    def edit_file(path: str, old_text: str, new_text: str, replace_all: bool = False) -> str:
        """Replace matching text; match must be unique unless replace_all is true."""
        result = _workspace_call(workspace.edit, path, old_text, new_text, replace_all)
        return result if isinstance(result, str) else f"Edited {path} ({result} replacement(s))."

    @tool
    def run_python(path: str) -> str:
        """Run a Python file from the workspace; execution has a 10-second timeout."""
        result = _workspace_call(workspace.run_python, path)
        if isinstance(result, str):
            return result
        return ("OK\n" if result.ok else "FAILED\n") + result.output

    @tool
    def undo_file(path: str) -> str:
        """Restore the previous saved version of a workspace file."""
        result = _workspace_call(workspace.undo, path)
        return result if isinstance(result, str) and result.startswith("Error:") else f"Restored {result}."

    return [read_file, list_files, search_content, write_file, edit_file, run_python, undo_file]


def _workspace_call(function, *args):
    try:
        return function(*args)
    except WorkspaceError as exc:
        return f"Error: {exc}"


def create_agent(model_key: str, workspace: Workspace) -> Agent:
    """Build the coding agent with one shared workspace instance."""
    return Agent(
        name="ZeroCode",
        model=create_model(model_key),
        tools=workspace_tools(workspace),
        instructions=INSTRUCTIONS,
        tool_call_limit=15,  # Bound autonomous tool loops and accidental quota burn.
        markdown=True,
        retries=0,
    )
```

### `src/zerocode/agent/memory.py`

```python
"""Short-term chat memory and the prompt builder."""

from collections import deque


class ConversationMemory:
    """Remember the last few messages. A full deque drops its oldest item."""

    def __init__(self, max_messages: int = 7, max_chars: int = 500) -> None:
        self._messages = deque(maxlen=max_messages)  # oldest on the left
        self._max_chars = max_chars  # cut long messages

    def add(self, role: str, text: str) -> None:
        self._messages.append((role, text[: self._max_chars]))

    def clear(self) -> None:
        self._messages.clear()

    def __len__(self) -> int:
        return len(self._messages)

    def __iter__(self):
        return iter(self._messages)


class PromptBuilder:
    """Turn the user's text plus context and memory into one prompt string."""

    def __init__(self, memory: ConversationMemory, max_files: int = 30) -> None:
        self.memory = memory
        self.max_files = max_files

    def build(self, user_text: str, files=(), selected_file: str | None = None) -> str:
        parts = []
        if files:
            line = "Workspace files: " + ", ".join(files[: self.max_files])
            if len(files) > self.max_files:
                line += f" (+{len(files) - self.max_files} more)"
            parts.append(line)
        if selected_file:
            parts.append(f"File open in the editor: {selected_file}")
        if len(self.memory) > 0:
            history = "\n".join(f"{role}: {text}" for role, text in self.memory)
            parts.append("Conversation so far:\n" + history)
        if not parts:
            return user_text
        parts.append(f"New request: {user_text}")
        return "\n\n".join(parts)
```

### `src/zerocode/agent/sandbox.py`

```python
"""Timeout-limited Python process runner (not a security sandbox)."""

import os
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class RunResult:
    ok: bool
    output: str
    timed_out: bool = False


def _child_environment() -> dict[str, str]:
    """Pass only execution essentials; never leak provider credentials to scripts."""
    names = ("PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "PATHEXT")
    env = {name: os.environ[name] for name in names if name in os.environ}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _tail(text: str) -> str:
    return text[-3000:]


def run_python(
    script: Path,
    timeout: float = 30.0,
    on_output: Callable[[str], None] | None = None,
) -> RunResult:
    """Run a script with a timeout and optional line-by-line output delivery.

    This is NOT a security sandbox: only run code you trust.
    """
    command = [sys.executable, *( ["-u"] if on_output is not None else []), str(script)]
    common = {
        "cwd": script.parent,
        "stdin": subprocess.DEVNULL,
        "env": _child_environment(),
    }
    if on_output is None:
        try:
            process = subprocess.run(
                command,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                **common,
            )
        except subprocess.TimeoutExpired as exc:
            partial = exc.stdout or ""
            if isinstance(partial, bytes):
                partial = partial.decode("utf-8", errors="replace")
            return RunResult(False, _tail(partial), True)
        return RunResult(process.returncode == 0, _tail(process.stdout or ""))

    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        **common,
    )
    output: list[str] = []

    def collect_output() -> None:
        assert process.stdout is not None
        for line in process.stdout:
            output.append(line)
            on_output(line.rstrip("\n"))

    reader = threading.Thread(target=collect_output, daemon=True)
    reader.start()
    timed_out = False
    try:
        process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        timed_out = True
        process.kill()
        process.wait()
    reader.join(timeout=1)

    result_text = _tail("".join(output))
    if timed_out:
        result_text += f"\ntimed out after {timeout}s"
    return RunResult(process.returncode == 0 and not timed_out, result_text, timed_out)
```

### `src/zerocode/agent/task.py`

```python
"""Small in-memory task record for sequential terminal prompt runs."""

from dataclasses import dataclass
from enum import StrEnum


class TaskStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    RESPONDED = "responded"
    FAILED = "failed"


@dataclass(slots=True)
class Task:
    id: int
    prompt: str
    status: TaskStatus = TaskStatus.QUEUED
    result: str | None = None
    error: str | None = None
```

### `src/zerocode/agent/timeline.py`

```python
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
```

### `src/zerocode/agent/workspace.py`

```python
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
```

### `src/zerocode/app.py`

```python
"""Application composition without importing either UI framework."""

from .adapters.agno_provider import AgnoProvider
from .agent.agent import create_agent
from .agent.workspace import Workspace
from .gateway.gateway import Gateway
from .gateway.quota_tracker import ProviderQuotaConfig
from .model_config import available_models


def build_gateway(workspace: Workspace) -> Gateway:
    """Build the gateway and give its agents the shared workspace."""
    providers = []
    quotas = {}
    skipped_models: list[tuple[str, str]] = []
    for option in available_models():
        try:
            agent = create_agent(option.key, workspace)
        except (ImportError, ValueError) as exc:
            skipped_models.append((option.label, str(exc)))
            continue
        providers.append(AgnoProvider(option.key, agent))
        quotas[option.key] = ProviderQuotaConfig(
            rpm_limit=option.rpm_limit,
            tpm_limit=option.tpm_limit,
        )
    gateway = Gateway(providers, quotas)
    gateway.skipped_models = skipped_models
    return gateway
```

### `src/zerocode/contracts/clock.py`

```python
import time
from typing import Protocol


class Clock(Protocol):
    def now(self) -> float: ...


class SystemClock:
    def now(self) -> float:
        return time.monotonic()


class FakeClock:
    def __init__(self, start: float = 0.0) -> None:
        self._t = start

    def now(self) -> float:
        return self._t

    def advance(self, seconds: float) -> None:
        self._t += seconds
```

### `src/zerocode/contracts/errors.py`

```python
class ProviderError(Exception):
    """A single provider failed."""


class RateLimited(ProviderError):
    def __init__(self, retry_after: float = 30.0) -> None:
        super().__init__(f"rate limited, retry after {retry_after}s")
        self.retry_after = retry_after


class ProviderDown(ProviderError):
    pass


class AllProvidersFailed(Exception):
    """Every provider in the chain failed or was blocked."""
```

### `src/zerocode/contracts/llm.py`

```python
from dataclasses import dataclass, field


@dataclass(frozen=True)
class LLMRequest:
    prompt: str
    max_tokens: int = 256  # Gateway quota estimate only; not passed into Agno model runs.
    priority: int = 1  # lower number = more urgent


@dataclass(frozen=True)
class LLMResponse:
    text: str
    provider: str
    tokens_used: int
    cached: bool = False
    raw: object = field(default=None, compare=False, repr=False)
    cacheable: bool = True
```

### `src/zerocode/contracts/provider.py`

```python
from typing import Protocol

from .llm import LLMRequest, LLMResponse


class Provider(Protocol):
    name: str

    def complete(self, req: LLMRequest) -> LLMResponse: ...
```

### `src/zerocode/core/__init__.py`

```python

```

### `src/zerocode/core/doubly_linked_list.py`

```python
class Node:
    __slots__ = ("next", "prev", "value", "owner")

    def __init__(self, value=None):
        self.value = value
        self.prev = None
        self.next = None
        self.owner = None


class DoublyLinkedList:
    def __init__(self):
        self._head = Node()  # sentinel
        self._tail = Node()  # sentinel
        self._head.owner = self._tail.owner = self
        self._head.next = self._tail
        self._tail.prev = self._head
        self._size = 0

    def __len__(self):
        return self._size

    def _insert_between(self, prev: Node, nxt: Node, value) -> Node:
        """Create a node holding value between prev and nxt. Return it. _size += 1."""
        n = Node(value)
        n.owner = self
        n.prev = prev
        n.next = nxt
        prev.next = n
        nxt.prev = n
        self._size += 1
        return n

    def push_front(self, value) -> Node:  # returns the node so callers can keep it

        return self._insert_between(self._head, self._head.next, value)

    def push_back(self, value) -> Node:

        return self._insert_between(self._tail.prev, self._tail, value)

    def remove(self, node: Node) -> None:
        """Unlink node in O(1). _size -= 1.
        Afterwards set node.prev = node.next = None.
        If node.prev is None (already removed), raise ValueError."""

        if node.owner is not self or node in (self._head, self._tail):
            raise ValueError("node does not belong to this list")
        self._unlink(node)
        node.prev = node.next = node.owner = None
        self._size -= 1

    def pop_front(self):

        if self._size == 0:
            raise IndexError("Pop from empty list")
        n = self._head.next
        self.remove(n)

        return n.value

        # remove and return the value. Empty -> IndexError

    def pop_back(self):

        if self._size == 0:
            raise IndexError("Pop from empty list")
        n = self._tail.prev
        self.remove(n)

        return n.value

    def move_to_front(self, node: Node) -> None:
        """Move an existing node to the front without creating a new one."""
        if node.owner is not self or node in (self._head, self._tail):
            raise ValueError("node does not belong to this list")
        if node.prev is self._head:  # already at the front
            return
        # unlink
        self._unlink(node)

        first = self._head.next
        node.next = first
        node.prev = self._head
        first.prev = node
        self._head.next = node

    def __iter__(self):
        n = self._head.next
        while n is not self._tail:
            yield n.value

            n = n.next

        # yield values front -> back

    def __reversed__(
        self,
    ):  # yield values back -> front (this tests your prev pointers)
        n = self._tail.prev
        while n is not self._head:
            yield n.value

            n = n.prev

    def _unlink(self, node):
        node.prev.next = node.next
        node.next.prev = node.prev
```

### `src/zerocode/core/fnv_hash.py`

```python
FNV_OFFSET_32 = 0x811C9DC5
FNV_PRIME_32 = 0x01000193
MASK_32 = 0xFFFFFFFF


def fnv1a_32(text: str) -> int:
    """Stable 32-bit FNV-1a hash of text (UTF-8). Same input -> same output, every run."""
    h = FNV_OFFSET_32
    for byte in text.encode("utf"):
        h ^= byte
        h = (h * FNV_PRIME_32) & MASK_32

    return h
```

### `src/zerocode/core/lru_map.py`

```python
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
```

### `src/zerocode/core/stack.py`

```python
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
```

### `src/zerocode/gateway/gateway.py`

```python
from ..contracts.clock import Clock, SystemClock
from ..contracts.llm import LLMRequest, LLMResponse
from ..contracts.provider import Provider
from .quota_tracker import ProviderQuotaConfig, QuotaTracker
from .request_queue import RequestQueue
from .response_cache import ResponseCache
from .router import Router
from .telemetry import Telemetry


class Gateway:
    """The one object the rest of the app talks to."""

    def __init__(
        self,
        providers: list[Provider],
        quotas: dict[str, ProviderQuotaConfig],
        clock: Clock | None = None,
        cache_capacity: int = 256,
    ) -> None:
        self.clock = clock or SystemClock()
        self.telemetry = Telemetry()
        self.cache = ResponseCache(cache_capacity)
        self.quota = QuotaTracker(quotas)
        self._queue = RequestQueue()
        self.provider_names = [p.name for p in providers]
        self.skipped_models: list[tuple[str, str]] = []
        self._router = Router(
            {p.name: p for p in providers}, [p.name for p in providers],
            self.quota, self.cache, self.telemetry, self.clock,
        )

    def complete(
        self,
        req: LLMRequest,
        only: str | None = None,
        exclude: set[str] | None = None,
    ) -> LLMResponse:
        return self._router.route(req, only=only, exclude=exclude)

    def submit(self, req: LLMRequest) -> None:
        self._queue.push(req)

    def run_next(self, only: str | None = None) -> LLMResponse:
        request = self._queue.peek()
        response = self._router.route(request, only=only)
        self._queue.pop()
        return response

    def pending(self) -> int:
        return len(self._queue)

    def stats(self) -> dict:
        now = self.clock.now()
        return {
            "events": {k: self.telemetry.count(k) for k in
                       ("success", "cache_hit", "failure", "rate_limited", "all_failed")},
            "cache": {"hits": self.cache.hits, "misses": self.cache.misses},
            "providers": {
                n: {"headroom": round(self.quota.headroom_ratio(n, now), 2)}
                for n in self.provider_names
            },
        }
```

### `src/zerocode/gateway/provider_selector.py`

```python
import heapq

from .quota_tracker import QuotaTracker


def rank_providers(
    chain: list[str],
    quota: QuotaTracker,
    est_tokens: int,
    now: float,
) -> list[str]:
    heap: list[tuple[float, int, str]] = []
    for order, name in enumerate(chain):
        if not quota.can_send(name, est_tokens, now):
            continue

        heapq.heappush(heap, (-quota.headroom_ratio(name, now), order, name))
    return [heapq.heappop(heap)[2] for _ in range(len(heap))]
```

### `src/zerocode/gateway/quota_tracker.py`

```python
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderQuotaConfig:
    rpm_limit: int  # max requests per window
    tpm_limit: int  # max tokens per window
    window_sec: float = 60.0

    def __post_init__(self) -> None:
        if self.rpm_limit <= 0 or self.tpm_limit <= 0:
            raise ValueError("rpm_limit and tpm_limit must be positive")
        if self.window_sec <= 0:
            raise ValueError("window_sec must be positive")


class QuotaTracker:
    def __init__(self, configs: dict[str, ProviderQuotaConfig]) -> None:
        self._cfg = configs
        self._req_times: dict[str, deque[float]] = {p: deque() for p in configs}
        self._tok_events: dict[str, deque[tuple[float, int]]] = {
            p: deque() for p in configs
        }
        self._tok_totals: dict[str, int] = {p: 0 for p in configs}
        self._cooldown_until: dict[str, float] = {p: 0.0 for p in configs}

    def _evict_old(self, provider: str, now: float) -> None:
        """Drop everything older than the window from BOTH deques.
        cutoff = now - window_sec. Pop from the LEFT while timestamp <= cutoff.
        For each popped token event, subtract its tokens from _tok_totals."""

        cfg = self._cfg[provider]
        cutoff = now - cfg.window_sec
        reqs = self._req_times[provider]
        toks = self._tok_events[provider]

        while reqs and reqs[0] <= cutoff:
            reqs.popleft()

        while toks and toks[0][0] <= cutoff:
            _, n = toks.popleft()  # _  = time, n = tokens
            self._tok_totals[provider] = self._tok_totals[provider] - n

    def can_send(self, provider: str, estimated_tokens: int, now: float) -> bool:
        """False if in cooldown (now < cooldown_until).
        Otherwise evict, then False if requests + 1 > rpm_limit
        or tokens + estimated_tokens > tpm_limit. Else True.
        Must NOT record anything."""
        if now < self._cooldown_until[provider]:
            return False

        self._evict_old(provider, now)
        reqs = self._req_times[provider]
        cfg = self._cfg[provider]
        used_toks = self._tok_totals[provider]
        if len(reqs) + 1 > cfg.rpm_limit:
            return False

        if used_toks + estimated_tokens > cfg.tpm_limit:
            return False

        return True



    def record_usage(self, provider: str, tokens: int, now: float) -> None:
        """Evict, then append now to _req_times, (now, tokens) to _tok_events,
        and add tokens to _tok_totals."""
        p = provider
        self._evict_old(provider, now)
        self._req_times[p].append(now)
        self._tok_events[p].append((now, tokens))
        self._tok_totals[provider] += tokens

    def mark_rate_limited(
        self, provider: str, retry_after_sec: float, now: float
    ) -> None:
        """Provider sent a 429. Block it until now + retry_after_sec."""
        self._cooldown_until[provider] = now + retry_after_sec

    def headroom_ratio(self, provider: str, now: float) -> float:
        """0.0 if in cooldown. Otherwise evict, then
        min(1 - req_used/rpm_limit, 1 - tok_used/tpm_limit), clamped to [0, 1].
        1.0 = totally free, 0.0 = full. The provider selector will use this."""
        if now < self._cooldown_until[provider]:
            return 0.0
        self._evict_old(provider, now)
        reqs_used = len(self._req_times[provider])
        cfg = self._cfg[provider]
        toks_used = self._tok_totals[provider]

        ratio =min(1.0,1 - reqs_used/cfg.rpm_limit, 1 - toks_used/cfg.tpm_limit)
        return max(0.0, ratio)
```

### `src/zerocode/gateway/request_queue.py`

```python
import heapq
import itertools

from ..contracts.llm import LLMRequest


class RequestQueue:


    def __init__(self) -> None:
        self._heap: list[tuple[int, int, LLMRequest]] = []
        self._counter = itertools.count()

    def push(self, req: LLMRequest) -> None:
        heapq.heappush(self._heap, (req.priority, next(self._counter), req))

    def peek(self) -> LLMRequest:
        if not self._heap:
            raise IndexError("queue is empty")
        return self._heap[0][2]

    def pop(self) -> LLMRequest:
        if not self._heap:
            raise IndexError("queue is empty")
        return heapq.heappop(self._heap)[2]

    def __len__(self) -> int:
        return len(self._heap)
```

### `src/zerocode/gateway/response_cache.py`

```python
from dataclasses import replace

from ..contracts.llm import LLMRequest, LLMResponse
from ..core.lru_map import LRUMap


def cache_key(req: LLMRequest) -> str:
    """Whitespace-normalized prompt (Agno does not receive max_tokens)."""
    return " ".join(req.prompt.split())


class ResponseCache:
    def __init__(self, capacity: int = 256) -> None:
        self._map = LRUMap(capacity)
        self.hits = 0
        self.misses = 0

    def get(self, req: LLMRequest, provider: str | None = None) -> LLMResponse | None:
        resp = self._map.get(cache_key(req))
        if resp is None or (provider is not None and resp.provider != provider):
            self.misses += 1
            return None
        self.hits += 1
        return replace(resp, cached=True)

    def put(self, req: LLMRequest, resp: LLMResponse) -> None:
        self._map.put(cache_key(req), resp)
```

### `src/zerocode/gateway/router.py`

```python
from ..contracts.clock import Clock
from ..contracts.errors import AllProvidersFailed, ProviderError, RateLimited
from ..contracts.llm import LLMRequest, LLMResponse
from ..contracts.provider import Provider
from .provider_selector import rank_providers
from .quota_tracker import QuotaTracker
from .response_cache import ResponseCache
from .telemetry import Telemetry
from .token_estimator import estimate_request


class Router:
    def __init__(
        self,
        providers: dict[str, Provider],
        chain: list[str],
        quota: QuotaTracker,
        cache: ResponseCache,
        telemetry: Telemetry,
        clock: Clock,
    ) -> None:
        self._providers = providers
        self._chain = chain
        self._quota = quota
        self._cache = cache
        self._tel = telemetry
        self._clock = clock

    def route(
        self,
        req: LLMRequest,
        only: str | None = None,
        exclude: set[str] | None = None,
    ) -> LLMResponse:
        if only is not None and only not in self._providers:
            raise ValueError(f"unknown provider: {only}")
        excluded = exclude or set()
        unknown = excluded - self._providers.keys()
        if unknown:
            raise ValueError(f"unknown provider(s): {', '.join(sorted(unknown))}")
        if only is not None and only in excluded:
            raise ValueError(f"provider {only} cannot be both selected and excluded")

        now = self._clock.now()
        cached = self._cache.get(req, provider=only)
        if cached is not None:
            self._tel.log(now, "cache_hit", cached.provider)
            return cached

        est = estimate_request(req)
        last_error: Exception | None = None
        candidates = [only] if only is not None else [name for name in self._chain if name not in excluded]
        attempted = False
        for name in rank_providers(candidates, self._quota, est, now):
            attempted = True
            try:
                response = self._providers[name].complete(req)
            except RateLimited as exc:
                now = self._clock.now()
                last_error = exc
                self._quota.mark_rate_limited(name, exc.retry_after, now)
                self._tel.log(now, "rate_limited", name)
            except ProviderError as exc:
                now = self._clock.now()
                last_error = exc
                self._tel.log(now, "failure", name)
            else:
                now = self._clock.now()
                self._quota.record_usage(name, response.tokens_used, now)
                if response.cacheable:
                    self._cache.put(req, response)
                self._tel.log(now, "success", name)
                return response

        now = self._clock.now()
        self._tel.log(now, "all_failed")
        if not attempted:
            message = "all providers blocked by quota or cooldown"
        else:
            message = f"no provider could serve the request (last error: {last_error})"
        raise AllProvidersFailed(message) from last_error
```

### `src/zerocode/gateway/telemetry.py`

```python
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Event:
    t: float
    kind: str       # cache_hit | success | failure | rate_limited | all_failed
    provider: str = ""


class Telemetry:
    def __init__(self, max_events: int = 1000) -> None:
        self.events: deque[Event] = deque(maxlen=max_events)  # old events fall off
        self._counts: dict[str, int] = {}

    def log(self, t: float, kind: str, provider: str = "") -> None:
        self.events.append(Event(t, kind, provider))
        self._counts[kind] = self._counts.get(kind, 0) + 1

    def count(self, kind: str) -> int:
        return self._counts.get(kind, 0)
```

### `src/zerocode/gateway/token_estimator.py`

```python
from ..contracts.llm import LLMRequest


def estimate_tokens(text: str) -> int:
    """Rough heuristic: ~4 characters per token. Not exact."""
    return max(1, len(text) // 4)


def estimate_request(req: LLMRequest) -> int:
    return estimate_tokens(req.prompt) + req.max_tokens
```

### `src/zerocode/main.py`

```python
"""Command-line entry point for ZeroCode."""

import argparse
import os
from pathlib import Path

from .agent.workspace import Workspace
from .app import build_gateway
from .contracts.errors import AllProvidersFailed
from .contracts.llm import LLMRequest
from .model_config import available_models, default_model_key, provider_setup_message


def main() -> None:
    parser = argparse.ArgumentParser(prog="zerocode")
    parser.add_argument("prompt", help="send a prompt through the ZeroCode gateway")
    args = parser.parse_args()

    workspace = Workspace(Path(os.environ.get("ZEROCODE_WORKSPACE", "workspace")).resolve())
    gateway = build_gateway(workspace)
    for label, reason in gateway.skipped_models:
        print(f"Skipped {label}: {reason}")
    if not gateway.provider_names:
        print(provider_setup_message())
        raise SystemExit(1)
    selected = default_model_key(available_models())
    if selected not in gateway.provider_names:
        selected = ""
    try:
        response = gateway.complete(LLMRequest(args.prompt, max_tokens=300), only=selected or None)
    except AllProvidersFailed as exc:
        print(f"Request failed: {exc}")
        raise SystemExit(1) from exc
    print(f"[{response.provider}] {response.text}")


if __name__ == "__main__":
    main()
```

### `src/zerocode/model_config.py`

```python
"""Direct-provider chat model catalog.

OpenRouter is intentionally not included. Entries use provider API keys and
listed model IDs. Trial-credit entries are explicitly marked; they are not
permanent free tiers. Quotas and account grants can vary by provider/account.
"""

from dataclasses import dataclass
import importlib
import inspect
import os


@dataclass(frozen=True)
class ModelOption:
    key: str
    label: str
    module: str
    class_name: str
    model_id: str
    api_key_env: str
    base_url: str | None = None
    extra_env: tuple[str, ...] = ()
    rpm_limit: int = 20
    tpm_limit: int = 12_000
    # Provider-published daily/monthly limits are descriptive only. The gateway
    # currently enforces only the RPM/TPM sliding-window limits above.
    rpd_limit: int | None = None
    tpd_limit: int | None = None
    monthly_limit: int | None = None
    quota_note: str = "Check the provider console for account-specific limits."
    free_models_note: str = ""
    paid_opt_in: bool = False


# Catalog is for chat models that can serve as ZeroCode agents, not embeddings,
# image/audio generation, moderation-only, or reranking models.
MODEL_OPTIONS = (
    # Groq free Developer plan; models/rates are per provider's free-tier docs.
    ModelOption("groq-gpt-oss-120b", "Groq · GPT-OSS 120B · free", "agno.models.groq", "Groq",
                "openai/gpt-oss-120b", "GROQ_API_KEY", rpm_limit=30, tpm_limit=8_000,
                rpd_limit=1_000, tpd_limit=200_000,
                quota_note="Free plan: 30 RPM, 1,000 RPD, 8K TPM, 200K TPD (organization-level).",
                free_models_note="openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b"),
    ModelOption("groq-gpt-oss-20b", "Groq · GPT-OSS 20B · free", "agno.models.groq", "Groq",
                "openai/gpt-oss-20b", "GROQ_API_KEY", rpm_limit=30, tpm_limit=8_000,
                rpd_limit=1_000, tpd_limit=200_000,
                quota_note="Free plan: 30 RPM, 1,000 RPD, 8K TPM, 200K TPD (organization-level).",
                free_models_note="openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b"),
    ModelOption("groq-qwen", "Groq · Qwen 3.8 27B · free", "agno.models.groq", "Groq",
                "qwen/qwen3.8-27b", "GROQ_API_KEY", rpm_limit=30, tpm_limit=8_000,
                rpd_limit=1_000, tpd_limit=200_000,
                quota_note="Free plan: 30 RPM, 1,000 RPD, 8K TPM, 200K TPD (organization-level).",
                free_models_note="openai/gpt-oss-120b, openai/gpt-oss-20b, qwen/qwen3.8-27b"),

    # Google AI Studio free tier using Agno's native Gemini adapter.
    ModelOption("gemini-4-hydrogen", "Google AI Studio · Gemini 4 Hydrogen · free", "agno.models.google", "Gemini",
                "gemini-4-hydrogen", "GEMINI_API_KEY",
                quota_note="Google AI Studio free tier; per-project limits shown in AI Studio. Free-tier data may be used to improve Google products.",
                free_models_note="gemini-4-hydrogen is free on the Standard free tier; check project-specific limits in AI Studio."),
    ModelOption("gemini-3.8-flash", "Google AI Studio · Gemini 3.8 Flash · free", "agno.models.google", "Gemini",
                "gemini-3.8-flash", "GEMINI_API_KEY",
                quota_note="Google AI Studio free tier; per-project limits shown in AI Studio. Free-tier data may be used to improve Google products.",
                free_models_note="gemini-3.8-flash is free on the Standard free tier; check project-specific limits in AI Studio."),
    ModelOption("gemini-3.6-flash", "Google AI Studio · Gemini 3.6 Flash · free", "agno.models.google", "Gemini",
                "gemini-3.6-flash", "GEMINI_API_KEY",
                quota_note="Google AI Studio free tier; per-project limits shown in AI Studio. Free-tier data may be used to improve Google products.",
                free_models_note="gemini-3.6-flash is free on the Standard free tier; check project-specific limits in AI Studio."),
    ModelOption("gemini-3.5-flash-lite", "Google AI Studio · Gemini 3.5 Flash-Lite · free", "agno.models.google", "Gemini",
                "gemini-3.5-flash-lite", "GEMINI_API_KEY",
                quota_note="Google AI Studio free tier; per-project limits shown in AI Studio. Free-tier data may be used to improve Google products.",
                free_models_note="gemini-3.5-flash-lite is free on the Standard free tier; check project-specific limits in AI Studio."),
    ModelOption("gemini-3.1-flash-lite", "Google AI Studio · Gemini 3.1 Flash-Lite · free", "agno.models.google", "Gemini",
                "gemini-3.1-flash-lite", "GEMINI_API_KEY",
                quota_note="Google AI Studio free tier; per-project limits shown in AI Studio. Free-tier data may be used to improve Google products.",
                free_models_note="gemini-3.1-flash-lite is free on the Standard free tier; check project-specific limits in AI Studio."),

    # Z.ai lists these Flash API models at $0. No native Z.ai model adapter is
    # provided by Agno, so these use its OpenAI-compatible chat adapter.
    ModelOption("zai-glm-4.7-flash", "Z.ai · GLM-4.7-Flash · free", "agno.models.openai", "OpenAIChat",
                "glm-4.7-flash", "ZAI_API_KEY", "https://api.z.ai/api/paas/v4",
                quota_note="No numeric free-tier request/token cap is published; check Z.ai console.",
                free_models_note="glm-4.7-flash, glm-4.5-flash, glm-4.6v-flash"),
    ModelOption("zai-glm-4.5-flash", "Z.ai · GLM-4.5-Flash · free", "agno.models.openai", "OpenAIChat",
                "glm-4.5-flash", "ZAI_API_KEY", "https://api.z.ai/api/paas/v4",
                quota_note="No numeric free-tier request/token cap is published; check Z.ai console.",
                free_models_note="glm-4.7-flash, glm-4.5-flash, glm-4.6v-flash"),
    ModelOption("zai-glm-4.6v-flash", "Z.ai · GLM-4.6V-Flash · free", "agno.models.openai", "OpenAIChat",
                "glm-4.6v-flash", "ZAI_API_KEY", "https://api.z.ai/api/paas/v4",
                quota_note="No numeric free-tier request/token cap is published; check Z.ai console.",
                free_models_note="glm-4.7-flash, glm-4.5-flash, glm-4.6v-flash"),

    # NVIDIA Build API free endpoint/trial. NVIDIA does not publish fixed caps.
    ModelOption("nvidia-glm-5-3-flash", "NVIDIA NIM · GLM-5.3-Flash · free endpoint", "agno.models.openai", "OpenAIChat",
                "z-ai/glm-5-3-flash", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Free endpoints change; catalog includes Z.ai GLM-5.3-Flash, NVIDIA Nemotron 3.5 Super, and Nemotron 3.5 Bolt E4B among other modalities."),
    ModelOption("nvidia-nemotron-3-5-super", "NVIDIA NIM · Nemotron 3.5 Super · free endpoint", "agno.models.openai", "OpenAIChat",
                "nvidia/nemotron-3.5-super-vl-120b-a12b", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Free endpoints change; catalog includes Z.ai GLM-5.3-Flash, NVIDIA Nemotron 3.5 Super, and Nemotron 3.5 Bolt E4B among other modalities."),
    ModelOption("nvidia-nemotron-3-5-bolt", "NVIDIA NIM · Nemotron 3.5 Bolt E4B · free endpoint", "agno.models.openai", "OpenAIChat",
                "nvidia/nemotron-3.5-bolt-e4b", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),
    ModelOption("nvidia-minimax-m3-1-flash", "NVIDIA NIM · MiniMax M3.1 Flash · free endpoint", "agno.models.openai", "OpenAIChat",
                "minimaxai/minimax-m3.1-flash", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),
    ModelOption("nvidia-step-5-preview", "NVIDIA NIM · Step 5 Preview · free endpoint", "agno.models.openai", "OpenAIChat",
                "stepfun-ai/step-5-preview", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),
    ModelOption("nvidia-inkling-2-small", "NVIDIA NIM · Inkling 2 Small · free endpoint", "agno.models.openai", "OpenAIChat",
                "thinkingmachines/inkling-2-small", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),
    ModelOption("nvidia-nemotron-3-5-lightning", "NVIDIA NIM · Nemotron 3.5 Lightning · free endpoint", "agno.models.openai", "OpenAIChat",
                "nvidia/nemotron-3.5-lightning-30b-a3b", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),
    ModelOption("nvidia-nemotron-3-ultra", "NVIDIA NIM · Nemotron 3 Ultra · free endpoint", "agno.models.openai", "OpenAIChat",
                "nvidia/nemotron-3-ultra-550b-a55b", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),
    ModelOption("nvidia-inkling-2-mini", "NVIDIA NIM · Inkling 2 Mini · free endpoint", "agno.models.openai", "OpenAIChat",
                "thinkingmachines/inkling-2-mini", "NVIDIA_API_KEY", "https://integrate.api.nvidia.com/v1",
                quota_note="Free endpoint / developer trial; fixed rate limits are not published and may vary.",
                free_models_note="Current chat/agent Free Endpoints include GLM-5.3-Flash, Nemotron 3.5 Super VL, Nemotron 3.5 Bolt E4B, Nemotron 3.5 Lightning, Nemotron 3 Ultra, MiniMax M3.1 Flash, Step 5 Preview, and Inkling 2 Small."),

    # Cohere trial keys are $0 and no-card; 1,000 monthly calls, 20 chat RPM.
    ModelOption("cohere-north-mini-code", "Cohere · North Mini Code · free trial", "agno.models.openai", "OpenAIChat",
                "north-mini-code-1.0", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-a-plus", "Cohere · Command A+ · free trial", "agno.models.openai", "OpenAIChat",
                "command-a-plus-05-2026", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-a", "Cohere · Command A · free trial", "agno.models.openai", "OpenAIChat",
                "command-a-03-2025", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-r-plus", "Cohere · Command R+ · free trial", "agno.models.openai", "OpenAIChat",
                "command-r-plus-08-2024", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-r", "Cohere · Command R · free trial", "agno.models.openai", "OpenAIChat",
                "command-r-08-2024", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-r7b", "Cohere · Command R7B · free trial", "agno.models.openai", "OpenAIChat",
                "command-r7b-12-2024", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-a-reasoning", "Cohere · Command A Reasoning · free trial", "agno.models.openai", "OpenAIChat",
                "command-a-reasoning-08-2025", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-a-translate", "Cohere · Command A Translate · free trial", "agno.models.openai", "OpenAIChat",
                "command-a-translate-08-2025", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),
    ModelOption("cohere-command-a-vision", "Cohere · Command A Vision · free trial", "agno.models.openai", "OpenAIChat",
                "command-a-vision-07-2025", "COHERE_TRIAL_API_KEY", "https://api.cohere.ai/compatibility/v1",
                rpm_limit=20, monthly_limit=1_000,
                quota_note="Trial key: 20 chat RPM and 1,000 API calls/month total. Evaluation only; not for commercial use.",
                free_models_note="Trial-key chat models: North Mini Code, Command A+, Command A Reasoning, Command A Translate, Command A Vision, Command A, Command R+, Command R, Command R7B."),

    # DeepSeek native Agno adapter. Signup grants are promotional and not
    # guaranteed; API calls are paid when no grant is available/after it runs out.
    ModelOption("deepseek-flash", "DeepSeek · V4.1 Flash · signup credit if granted", "agno.models.deepseek", "DeepSeek",
                "deepseek-flash", "DEEPSEEK_API_KEY",
                quota_note="PAID unless a promotional grant is visible in your account. DeepSeek is prepaid/pay-per-token; grants are not guaranteed. Explicitly opt in with ZEROCODE_ALLOW_PAID_MODELS=1 only after checking balance and disabling auto top-up.",
                free_models_note="deepseek-flash is not a permanent free tier. Signup credits are account-specific and not guaranteed.",
                paid_opt_in=True),

    # FreeInference (Harvard SEAS / MadSys Lab): no payment or card; quota
    # renews daily and is adjusted dynamically. Intended for research/education.
    ModelOption("freeinference-glm-5-3-flash", "FreeInference · GLM-5.3-Flash · free", "agno.models.openai", "OpenAIChat",
                "glm-5.3-flash", "FREEINFERENCE_API_KEY", "https://freeinference.org/v1",
                quota_note="Requires provider account/key approval; approval is not immediate/guaranteed. Free for research/education; no card or credit purchase. Account quota is dynamic, resets daily at 00:00 UTC; HTTP 429 when exhausted.",
                free_models_note="Free: glm-5.3-flash, deepseek-v4-flash, qwen3.6-35b; confirm availability for your key via GET /v1/models."),
    ModelOption("freeinference-deepseek-v4-flash", "FreeInference · DeepSeek V4 Flash · free", "agno.models.openai", "OpenAIChat",
                "deepseek-v4-flash", "FREEINFERENCE_API_KEY", "https://freeinference.org/v1",
                quota_note="Requires provider account/key approval; approval is not immediate/guaranteed. Free for research/education; no card or credit purchase. Account quota is dynamic, resets daily at 00:00 UTC; HTTP 429 when exhausted.",
                free_models_note="Free: glm-5.3-flash, deepseek-v4-flash, qwen3.6-35b; confirm availability for your key via GET /v1/models."),


    ModelOption("openai-mini", "OpenAI · GPT-4.1 mini (paid)", "agno.models.openai", "OpenAIChat",
                "gpt-4.1-mini", "OPENAI_API_KEY", paid_opt_in=True),
)


def _configured(option: ModelOption) -> bool:
    if option.paid_opt_in and os.environ.get("ZEROCODE_ALLOW_PAID_MODELS") != "1":
        return False
    return bool(os.environ.get(option.api_key_env)) and all(
        os.environ.get(name) for name in option.extra_env
    )


def available_models() -> tuple[ModelOption, ...]:
    """Only offer models whose provider credentials are configured."""
    return tuple(option for option in MODEL_OPTIONS if _configured(option))


def provider_setup_message() -> str:
    """Explain the configured credential choices and the paid-model opt-in."""
    key_names = sorted({option.api_key_env for option in MODEL_OPTIONS})
    message = "Set at least one provider API key: " + ", ".join(key_names) + "."
    if any(option.paid_opt_in for option in MODEL_OPTIONS):
        message += " Paid models additionally require ZEROCODE_ALLOW_PAID_MODELS=1."
    return message


def default_model_key(options: tuple[ModelOption, ...] | None = None) -> str:
    choices = options if options is not None else available_models()
    requested = os.environ.get("ZEROCODE_MODEL")
    if requested and any(option.key == requested for option in choices):
        return requested
    return choices[0].key if choices else ""


def create_model(model_key: str):
    option = next((item for item in MODEL_OPTIONS if item.key == model_key), None)
    if option is None:
        raise ValueError(f"Unknown model selection: {model_key}")
    if not _configured(option):
        required = ", ".join((option.api_key_env, *option.extra_env))
        raise ValueError(f"Set {required} to use {option.label}.")
    model_class = getattr(importlib.import_module(option.module), option.class_name)
    parameters = {
        "id": option.model_id,
        "api_key": os.environ[option.api_key_env],
        "max_retries": 0,
        "retry_with_guidance": False,
        "retries": 0,
    }
    if option.base_url:
        parameters["base_url"] = option.base_url
    # Native provider adapters expose different constructor options. Pass only
    # the parameters supported by the selected Agno model class.
    signature = inspect.signature(model_class)
    if not any(parameter.kind is inspect.Parameter.VAR_KEYWORD for parameter in signature.parameters.values()):
        parameters = {key: value for key, value in parameters.items() if key in signature.parameters}
    return model_class(**parameters)
```

### `src/zerocode/terminal_ui.py`

```python
"""Simple Rich-based interactive workspace and agent terminal interface."""

import argparse
import os
from collections.abc import Callable
from pathlib import Path

from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .agent.memory import ConversationMemory, PromptBuilder
from .agent.task import Task, TaskStatus
from .agent.workspace import Workspace, WorkspaceError
from .app import build_gateway
from .contracts.llm import LLMRequest, LLMResponse
from .model_config import available_models, default_model_key, provider_setup_message


def _is_transient_provider_error(error: Exception) -> bool:
    """Only retry against another model for common temporary provider limits/outages."""
    chain: list[str] = []
    current: BaseException | None = error
    while current is not None:
        chain.append(str(current).lower())
        current = current.__cause__ or current.__context__
    message = " ".join(chain)
    transient_markers = (
        "503", "unavailable", "429", "rate limit", "rate limited",
        "temporarily unavailable",
    )
    return any(marker in message for marker in transient_markers)


class RichTerminal:
    """Command loop for workspace operations, agent chat, and sequential tasks."""

    def __init__(
        self,
        workspace_root: Path,
        *,
        console: Console | None = None,
        input_fn: Callable[[str], str] = input,
    ) -> None:
        self.console = console or Console()
        self.input = input_fn
        self.workspace = Workspace(workspace_root)
        self.gateway = build_gateway(self.workspace)
        self.models = tuple(option for option in available_models() if option.key in self.gateway.provider_names)
        initial_model = default_model_key(self.models)
        self.provider: str | None = initial_model if initial_model in self.gateway.provider_names else None
        self.tasks: list[Task] = []
        self._next_task_id = 1
        self.last_agent_error: str | None = None
        self.memory = ConversationMemory()
        self.prompt_builder = PromptBuilder(self.memory)

    def run(self) -> None:
        self.console.print(Panel.fit(
            "[bold cyan]ZeroCode[/bold cyan] · workspace agent\n"
            "Type a prompt to chat, or [bold]/help[/bold] for workspace and task commands.",
            border_style="cyan",
        ))
        for label, reason in self.gateway.skipped_models:
            self.console.print(Text(f"Skipped {label}: {reason}", style="yellow"))
        if not self.gateway.provider_names:
            self.console.print(Text(provider_setup_message() + " Local workspace commands remain available.", style="yellow"))
        while True:
            try:
                command = self.input("zerocode> ").strip()
            except (EOFError, KeyboardInterrupt):
                self.console.print("Goodbye.")
                return
            if not command:
                continue
            if not self.execute(command):
                return

    def execute(self, command: str) -> bool:
        """Execute a slash command or send ordinary text as an agent prompt."""
        name, _, argument = command.partition(" ")
        argument = argument.strip()
        if not name.startswith("/"):
            self.ask_agent(command)
            return True
        actions = {
            "/help": self.show_help,
            "/files": self.list_files,
            "/open": lambda: self.show_file(argument),
            "/new": lambda: self.new_file(argument),
            "/write": lambda: self.write_file(argument),
            "/run": lambda: self.run_file(argument),
            "/undo": lambda: self.restore_file(argument, redo=False),
            "/redo": lambda: self.restore_file(argument, redo=True),
            "/model": self.choose_model,
            "/clear": self.clear_memory,
            "/task": lambda: self.task_command(argument),
            "/tasks": self.list_tasks,
            "/quit": lambda: False,
            "/exit": lambda: False,
        }
        action = actions.get(name.lower())
        if action is None:
            message = Text("Unknown command: ", style="yellow")
            message.append(name)
            message.append(". Try /help.")
            self.console.print(message)
            return True
        result = action()
        return result if isinstance(result, bool) else True

    def show_help(self) -> None:
        table = Table(title="Commands", show_header=True, header_style="bold cyan")
        table.add_column("Command", style="bold")
        table.add_column("What it does")
        for command, description in (
            ("/files", "List workspace files"),
            ("/open PATH", "Display a file"),
            ("/new PATH", "Create an empty file"),
            ("/write PATH", "Replace a file's contents; finish with a line containing .done"),
            ("/run PATH.py", "Run a workspace Python file"),
            ("/undo PATH · /redo PATH", "Restore file history"),
            ("/model", "Choose an available model, or use automatic routing"),
            ("/clear", "Clear short-term chat memory"),
            ("/task add PROMPT", "Queue a task; repeat to add more"),
            ("/tasks", "Show queued tasks"),
            ("/task run", "Run queued tasks sequentially"),
            ("/task clear", "Clear queued tasks"),
            ("/quit", "Exit"),
        ):
            table.add_row(command, description)
        self.console.print(table)
        self.console.print("Any text that is not a slash command is sent to the agent.")

    def list_files(self) -> None:
        files = self.workspace.list_files()
        if not files:
            self.console.print("[dim]Workspace is empty.[/]")
            return
        table = Table(title="Workspace files", show_header=False)
        for path in files:
            table.add_row(Text(path))
        self.console.print(table)

    def show_file(self, path: str) -> None:
        try:
            content = self.workspace.read(path)
        except WorkspaceError as exc:
            self.console.print(Text(str(exc), style="red"))
            return
        self.console.print(Panel(Text(content or "(empty file)"), title=Text(path), border_style="blue"))

    def new_file(self, path: str) -> None:
        if not path:
            self.console.print("Usage: /new PATH")
            return
        try:
            target = self.workspace.resolve(path)
            if target.exists():
                self.console.print(Text(f"Already exists: {path}", style="yellow"))
                return
            self.workspace.write(path, "")
            self.console.print(Text(f"Created {path}", style="green"))
        except WorkspaceError as exc:
            self.console.print(Text(str(exc), style="red"))

    def write_file(self, path: str) -> None:
        if not path:
            self.console.print("Usage: /write PATH")
            return
        self.console.print("Enter file content; finish with a line containing .done")
        lines = []
        while True:
            try:
                line = self.input("")
            except (EOFError, KeyboardInterrupt):
                self.console.print("[yellow]Write cancelled.[/]")
                return
            if line == ".done":
                break
            lines.append(line)
        try:
            self.workspace.write(path, "\n".join(lines) + ("\n" if lines else ""))
            self.console.print(Text(f"Saved {path}", style="green"))
        except WorkspaceError as exc:
            self.console.print(Text(str(exc), style="red"))

    def run_file(self, path: str) -> None:
        if not path:
            self.console.print("Usage: /run PATH.py")
            return
        try:
            result = self.workspace.run_python(
                path,
                on_output=lambda line: self.console.print(Text(line)),
            )
        except WorkspaceError as exc:
            self.console.print(Text(str(exc), style="red"))
            return
        if result.timed_out:
            self.console.print("[yellow]Process timed out.[/]")
        elif result.ok:
            self.console.print("[green]Process finished.[/]")
        else:
            self.console.print("[red]Process failed.[/]")

    def restore_file(self, path: str, *, redo: bool) -> None:
        if not path:
            self.console.print("Usage: /redo PATH" if redo else "Usage: /undo PATH")
            return
        try:
            restored = self.workspace.redo(path) if redo else self.workspace.undo(path)
            self.console.print(Text(f"{'Redid' if redo else 'Undid'} {restored}", style="green"))
        except WorkspaceError as exc:
            self.console.print(Text(str(exc), style="yellow"))

    def choose_model(self) -> bool | None:
        if not self.models:
            self.console.print("[yellow]No models available; configure a provider API key first.[/]")
            return
        table = Table(title="Available models")
        table.add_column("#", style="bold")
        table.add_column("Model")
        for index, model in enumerate(self.models, 1):
            table.add_row(str(index), model.label)
        self.console.print(table)
        self.console.print("Enter a number, or 0 for automatic routing.")
        try:
            choice = self.input("model> ").strip()
            if choice.startswith("/"):
                self.console.print("[dim]Model selection cancelled.[/]")
                return self.execute(choice)
            index = int(choice)
            if not 0 <= index <= len(self.models):
                self.console.print("[yellow]Selection out of range.[/]")
                return
            self.provider = self.models[index - 1].key if index else None
            self.console.print("[green]Model selection updated.[/]")
        except (ValueError, EOFError, KeyboardInterrupt):
            self.console.print("[yellow]Enter a model number, or use a slash command to cancel.[/]")

    def clear_memory(self) -> None:
        self.memory.clear()
        self.console.print("[green]Chat memory cleared.[/]")

    def task_command(self, argument: str) -> bool | None:
        operation, _, prompt = argument.partition(" ")
        operation, prompt = operation.lower(), prompt.strip()
        if operation == "add" and prompt:
            task = Task(self._next_task_id, prompt)
            self._next_task_id += 1
            self.tasks.append(task)
            self.console.print(f"[green]Queued task #{task.id}.[/]")
        elif operation == "run":
            self.run_tasks()
        elif operation == "clear":
            count = len(self.tasks)
            self.tasks.clear()
            self.console.print(f"Cleared {count} queued task(s).")
        else:
            self.console.print("Usage: /task add PROMPT | /task run | /task clear")
        return None

    def list_tasks(self) -> None:
        if not self.tasks:
            self.console.print("[dim]No queued tasks.[/]")
            return
        table = Table(title="Tasks")
        table.add_column("ID", style="bold")
        table.add_column("Status")
        table.add_column("Prompt")
        for task in self.tasks:
            table.add_row(str(task.id), task.status.value, Text(task.prompt))
        self.console.print(table)

    def run_tasks(self) -> None:
        runnable = [
            task for task in self.tasks
            if task.status in (TaskStatus.QUEUED, TaskStatus.FAILED)
        ]
        if not runnable:
            self.console.print("[dim]No queued or failed tasks to run.[/]")
            return
        for index, task in enumerate(runnable, 1):
            self.console.print(Panel(Text(task.prompt), title=Text(f"Task {index}/{len(runnable)} · #{task.id}"), border_style="cyan"))
            task.status = TaskStatus.RUNNING
            task.error = None
            # Do not mix one queued task's context into the next task's prompt.
            response = self.ask_agent(task.prompt, include_history=False)
            if response is None:
                task.status = TaskStatus.FAILED
                task.error = self.last_agent_error
                remaining = sum(item.status == TaskStatus.QUEUED for item in self.tasks)
                self.console.print(Text(f"Task #{task.id} failed; {remaining} task(s) remain queued.", style="yellow"))
                break
            task.status = TaskStatus.RESPONDED
            task.result = response.text
            self.console.print(Text(
                f"Task #{task.id} received a response; review it to confirm the task is done.",
                style="green",
            ))

    def ask_agent(self, prompt: str, include_history: bool = True) -> LLMResponse | None:
        self.last_agent_error = None
        if not self.gateway.provider_names:
            self.last_agent_error = "Configure a provider API key before sending prompts."
            self.console.print(Text(self.last_agent_error, style="yellow"))
            return None
        try:
            builder = self.prompt_builder
            if not include_history:
                builder = PromptBuilder(ConversationMemory())
            built_prompt = builder.build(prompt, files=self.workspace.list_files())
            request = LLMRequest(built_prompt)
            try:
                response = self.gateway.complete(request, only=self.provider)
            except Exception as selected_error:
                if (
                    self.provider is None
                    or len(self.gateway.provider_names) < 2
                    or not _is_transient_provider_error(selected_error)
                ):
                    raise
                self.console.print(Text(
                    f"{self.provider} is temporarily unavailable; trying other configured models.",
                    style="yellow",
                ))
                try:
                    response = self.gateway.complete(request, exclude={self.provider})
                except Exception as fallback_error:
                    raise fallback_error from selected_error
        except Exception as exc:
            self.last_agent_error = str(exc)
            self.console.print(Panel(Text(self.last_agent_error), title="Agent error", border_style="red"))
            return None
        self.memory.add("user", prompt)
        self.memory.add("assistant", response.text)
        self.console.print(Panel(Markdown(response.text or "(The agent returned no text.)"), title=Text(f"{response.provider} · {response.tokens_used} tokens"), border_style="green"))
        if response.raw is not None:
            for call in getattr(response.raw, "tools", None) or []:
                name = getattr(call, "tool_name", "tool")
                result = getattr(call, "result", None)
                message = Text("tool ", style="cyan")
                message.append(str(name))
                if result:
                    message.append(f" → {result}")
                self.console.print(message)
        return response


def main() -> None:
    parser = argparse.ArgumentParser(prog="zerocode-tui", description="Rich interactive terminal workspace and agent")
    parser.add_argument("--workspace", default=os.environ.get("ZEROCODE_WORKSPACE", "workspace"), help="workspace directory (defaults to ZEROCODE_WORKSPACE or ./workspace)")
    args = parser.parse_args()
    RichTerminal(Path(args.workspace).resolve()).run()


if __name__ == "__main__":
    main()
```

### `src/zerocode/ui/nicegui_app.py`

```python
import argparse
import difflib
import json
import os
from pathlib import Path

from nicegui import run, ui

from zerocode.agent.memory import ConversationMemory, PromptBuilder
from zerocode.agent.workspace import Workspace, WorkspaceError
from zerocode.app import build_gateway
from zerocode.contracts.llm import LLMRequest
from zerocode.model_config import available_models, default_model_key, provider_setup_message

STYLE_PATH = Path(__file__).with_name("style.css")
RUNTIMES: dict[str, tuple[Workspace, object]] = {}
_STYLE_REGISTERED = False

LANGUAGES = {
    ".py": "Python",
    ".js": "JavaScript",
    ".ts": "TypeScript",
    ".json": "JSON",
    ".md": "Markdown",
    ".css": "CSS",
    ".html": "HTML",
    ".sql": "SQL",
    ".yaml": "YAML",
    ".yml": "YAML",
    ".xml": "XML",
    ".toml": "TOML",
    ".sh": "Shell",
}


def workspace_root() -> str:
    return str(Path(os.environ.get("ZEROCODE_WORKSPACE", "workspace")).resolve())


def get_runtime(root: str) -> tuple[Workspace, object]:
    runtime = RUNTIMES.get(root)
    if runtime is None:
        workspace = Workspace(Path(root))
        gateway = build_gateway(workspace)
        runtime = RUNTIMES[root] = (workspace, gateway)
    return runtime


def language_for(path: str) -> str | None:
    return LANGUAGES.get(Path(path).suffix.lower())


def ensure_shared_style() -> None:
    global _STYLE_REGISTERED
    if _STYLE_REGISTERED or not STYLE_PATH.exists():
        return
    ui.add_css(STYLE_PATH, shared=True)
    _STYLE_REGISTERED = True


def summarize_tools(response_run) -> list[dict]:
    records = []
    for tool_run in getattr(response_run, "tools", None) or []:
        records.append(
            {
                "name": getattr(tool_run, "tool_name", "tool"),
                "args": getattr(tool_run, "tool_args", {}) or {},
                "result": getattr(tool_run, "result", ""),
            }
        )
    return records


class ZeroCodeUi:
    def __init__(self) -> None:
        self.root = workspace_root()
        self.workspace, self.gateway = get_runtime(self.root)
        self.models = tuple(
            option for option in available_models() if option.key in self.gateway.provider_names
        )
        self.model_options = {"": "Auto"}
        self.model_options.update({option.key: option.label for option in self.models})
        initial_model = default_model_key(self.models)
        self.selected_model = initial_model if initial_model in self.gateway.provider_names else ""

        self.messages: list[dict] = []
        self.memory = ConversationMemory()
        self.prompt_builder = PromptBuilder(self.memory)
        self.last_process_result: dict | None = None
        self.last_run_result: dict | None = None

        self.files: list[str] = []
        self.selected_file: str | None = None
        self.editor_texts: dict[str, str] = {}
        self.loaded_texts: dict[str, str] = {}
        self.external_changes: set[str] = set()
        self.active_tab = "editor"
        self.stats_snapshot = ""

        self.editor = None
        self.save_button = None
        self.unsaved_label = None
        self.run_button = None
        self.prompt_input = None
        self.send_button = None
        self.working_spinner = None
        self.chat_scroll = None
        self.busy = False
        self.running = False

        self.files = self.workspace.list_files()
        self.selected_file = self.files[0] if self.files else None
        if self.selected_file is not None:
            self.sync_file_state(self.selected_file)

        self.build()
        ui.timer(0.5, self.poll)

    def build(self) -> None:
        ui.dark_mode(True)
        ui.colors(primary="#5eead4", secondary="#38bdf8", dark="#0f172a", dark_page="#020617")
        ensure_shared_style()

        with ui.header(elevated=True).classes("items-center justify-between px-4 py-2 bg-slate-950/90 backdrop-blur border-b border-slate-800"):
            with ui.row().classes("items-center gap-2"):
                ui.icon("bolt").classes("text-2xl text-teal-300")
                ui.label("ZeroCode").classes("text-lg font-semibold tracking-tight")
                ui.label("workspace agent").classes("text-xs text-slate-400")
            ui.label(f"workspace · {self.root}").classes("text-xs font-mono text-slate-400")

        self.build_drawer()

        with ui.splitter(value=58).classes("w-full").style("height: calc(100vh - 64px)") as splitter:
            with splitter.before:
                self.workspace_panel()
            with splitter.after:
                self.build_chat()

    def build_drawer(self) -> None:
        with ui.left_drawer(value=True, bordered=True).classes("w-80"):
            with ui.row().classes("w-full items-center justify-between"):
                ui.label("Model").classes("text-[10px] uppercase tracking-wider text-slate-400")
                ui.button("Clear chat", icon="delete_sweep", on_click=self.clear_chat).props(
                    "flat dense no-caps size=sm"
                ).mark("clear-chat")
            ui.select(
                self.model_options,
                value=self.selected_model,
                on_change=self.handle_model_change,
            ).props("dense outlined").classes("w-full").mark("model-select")

            for label, reason in getattr(self.gateway, "skipped_models", []):
                ui.label(f"Skipped {label}: {reason}").classes("text-xs text-amber-400")
            if not self.gateway.provider_names:
                ui.label(provider_setup_message()).classes("text-xs text-amber-400")

            ui.separator()
            ui.label("Files").classes("text-sm font-semibold")
            self.file_list()

            with ui.expansion("Create a file", icon="note_add").classes("w-full"):
                new_path = ui.input("Workspace-relative path").props("dense outlined").classes("w-full").mark("new-file-path")
                new_content = ui.textarea("Initial content").props("dense outlined input-style='min-height: 6rem'").classes("w-full").mark("new-file-content")
                ui.button(
                    "Create file",
                    on_click=lambda: self.create_file(new_path, new_content),
                ).props("dense no-caps").mark("create-file")

            with ui.expansion("Gateway", icon="monitor_heart").classes("w-full"):
                self.gateway_panel()

    @ui.refreshable_method
    def file_list(self) -> None:
        if not self.files:
            ui.label("No workspace files yet.").classes("text-xs text-slate-500")
            return
        for path in self.files:
            active = path == self.selected_file
            button = ui.button(
                path,
                on_click=lambda p=path: self.select_file(p),
            ).props("flat dense no-caps align=left").classes("w-full font-mono text-xs")
            if active:
                button.classes("text-teal-300 bg-teal-500/10")
            else:
                button.classes("text-slate-300")
            button.mark("file-option")

    @ui.refreshable_method
    def gateway_panel(self) -> None:
        stats = self.gateway.stats()
        self.stats_snapshot = json.dumps(stats, sort_keys=True)
        with ui.row().classes("w-full gap-6"):
            with ui.column().classes("gap-0"):
                ui.label(str(stats["cache"]["hits"])).classes("text-xl font-semibold")
                ui.label("Cache hits").classes("text-[10px] uppercase text-slate-500")
            with ui.column().classes("gap-0"):
                ui.label(str(stats["cache"]["misses"])).classes("text-xl font-semibold")
                ui.label("Cache misses").classes("text-[10px] uppercase text-slate-500")
        for provider, values in stats["providers"].items():
            ratio = max(0.0, min(1.0, float(values["headroom"])))
            with ui.column().classes("w-full gap-1"):
                ui.label(provider).classes("text-xs font-mono")
                ui.linear_progress(
                    value=ratio,
                    show_value=False,
                    color="primary" if ratio > 0.25 else "warning",
                ).classes("w-full")
                ui.label(f"{ratio:.0%} headroom").classes("text-[10px] text-slate-500")

    @ui.refreshable_method
    def workspace_panel(self) -> None:
        self.save_button = None
        self.unsaved_label = None
        self.run_button = None
        with ui.tabs(
            value=self.active_tab,
            on_change=lambda event: setattr(self, "active_tab", event.value),
        ).classes("w-full") as tabs:
            ui.tab("editor", label="Editor", icon="edit")
            ui.tab("diff", label="Diff", icon="difference")
            ui.tab("output", label="Output", icon="terminal")
            ui.tab("timeline", label="Timeline", icon="history")
        with ui.tab_panels(tabs, value=self.active_tab).classes("w-full").style(
            "height: calc(100vh - 150px)"
        ):
            with ui.tab_panel("editor"):
                self.editor_panel()
            with ui.tab_panel("diff"):
                self.diff_panel()
            with ui.tab_panel("output"):
                self.output_panel()
            with ui.tab_panel("timeline"):
                self.timeline_panel()

    def editor_panel(self) -> None:
        selected = self.selected_file
        if selected is None:
            ui.label("Choose a file from the sidebar, or create one there.").classes(
                "text-sm text-slate-400"
            )
            return
        with ui.row().classes("w-full items-center justify-between"):
            ui.label(selected).classes("text-xs font-mono text-slate-400")
            with ui.row().classes("items-center gap-3"):
                self.unsaved_label = ui.label("").classes("text-xs text-amber-400")
                self.save_button = ui.button(
                    "Save file", icon="save", on_click=self.save_selected
                ).props("dense no-caps unelevated").mark("save-file")
        if selected in self.external_changes:
            with ui.row().classes(
                "w-full items-center justify-between rounded border border-amber-500/40 bg-amber-500/10 p-2"
            ):
                ui.label("This file changed on disk. Your unsaved edits are preserved.").classes(
                    "text-xs text-amber-300"
                )
                ui.button("Reload from disk", on_click=self.reload_selected).props(
                    "dense no-caps color=amber-7"
                ).mark("reload-from-disk")
        content = self.editor_texts.get(selected, "")
        self.editor = ui.codemirror(
            content,
            language=language_for(selected),
            theme="basicDark",
            on_change=self.handle_editor_change,
        ).classes("w-full").style("height: 58vh").mark("editor")
        self.update_editor_controls()

    @ui.refreshable_method
    def diff_panel(self) -> None:
        path = self.selected_file
        if path is None:
            ui.label("No file selected.").classes("text-sm text-slate-400")
            return
        disk = self.read_disk(path)
        editor_text = self.editor_texts.get(path, disk)
        if editor_text == disk:
            ui.label("No unsaved changes.").classes("text-sm text-slate-400")
            return
        diff = difflib.unified_diff(
            disk.splitlines(),
            editor_text.splitlines(),
            fromfile=f"{path} (disk)",
            tofile=f"{path} (editor)",
            lineterm="",
        )
        ui.code("\n".join(diff), language="diff").classes("w-full").style(
            "max-height: 58vh; overflow: auto"
        )

    @ui.refreshable_method
    def output_panel(self) -> None:
        path = self.selected_file
        ui.label("Run selected file").classes("text-sm font-semibold")
        ui.label("Python files run with the workspace's existing timeout-limited runner.").classes(
            "text-xs text-slate-500"
        )
        can_run = path is not None and path.endswith(".py") and not self.is_unsaved(path)
        self.run_button = ui.button(
            "▶ Run Python", on_click=self.run_selected_file
        ).props("dense no-caps").mark("run-selected-file")
        self.run_button.set_enabled(can_run)

        result = self.last_process_result
        if result:
            ui.label(f"Process · {result['path']}").classes("text-sm font-semibold")
            if result["timed_out"]:
                ui.label("Process timed out.").classes("text-xs text-amber-400")
            elif result["ok"]:
                ui.label("Process finished successfully.").classes("text-xs text-emerald-400")
            else:
                ui.label("Process exited with an error.").classes("text-xs text-red-400")
            ui.code(result["output"] or "(no output)", language="text").classes("w-full").style(
                "max-height: 30vh; overflow: auto"
            )

        last_run = self.last_run_result
        if last_run:
            ui.separator()
            ui.label("Latest agent run").classes("text-sm font-semibold")
            ui.label(
                f"served by {last_run['provider']} · {last_run['tokens']} tokens · "
                f"cache hit: {'yes' if last_run['cached'] else 'no'}"
            ).classes("text-xs text-slate-500")
            ui.markdown(last_run["text"]).classes("w-full text-sm")
            self.render_tool_steps(last_run["tools"])

    def timeline_panel(self) -> None:
        selected = self.selected_file
        if selected is None:
            ui.label("No file selected.").classes("text-sm text-slate-400")
            return
        history, current_index = self.workspace.timeline_info(selected)
        ui.label(f"{len(history)} snapshots · current {current_index + 1} of {len(history)}").classes(
            "text-xs text-slate-500"
        )
        with ui.row().classes("gap-2"):
            undo = ui.button(
                "Undo", icon="undo", on_click=lambda: self.restore_selected("undo")
            ).props("dense no-caps").mark("undo-file")
            undo.set_enabled(current_index > 0)
            redo = ui.button(
                "Redo", icon="redo", on_click=lambda: self.restore_selected("redo")
            ).props("dense no-caps").mark("redo-file")
            redo.set_enabled(current_index < len(history) - 1)
        for index, snapshot in enumerate(history):
            marker = " · current" if index == current_index else ""
            preview = "(file did not exist)" if snapshot is None else snapshot or "(empty file)"
            with ui.expansion(f"Snapshot {index + 1}{marker}", value=index == current_index).classes(
                "w-full"
            ):
                ui.code(preview, language=language_for(selected) or "text").classes("w-full").style(
                    "max-height: 16rem; overflow: auto"
                )

    def render_tool_steps(self, tools: list[dict]) -> None:
        for tool_run in tools:
            with ui.expansion(f"Tool · {tool_run['name']}", icon="build").classes("w-full"):
                ui.label("Arguments").classes("text-[10px] uppercase text-slate-500")
                ui.code(
                    json.dumps(tool_run["args"], indent=2, default=str), language="json"
                ).classes("w-full").style("max-height: 12rem; overflow: auto")
                if tool_run["result"]:
                    ui.label("Result").classes("text-[10px] uppercase text-slate-500")
                    ui.code(str(tool_run["result"]), language="text").classes("w-full").style(
                        "max-height: 16rem; overflow: auto"
                    )
            if tool_run["name"] == "run_python" and "timed out" in str(tool_run["result"]).lower():
                ui.label(str(tool_run["result"])).classes("text-xs text-amber-400")

    def build_chat(self) -> None:
        with ui.column().classes("w-full h-full gap-3 p-2"):
            ui.label("Agent").classes("text-sm font-semibold")
            with ui.scroll_area() as self.chat_scroll:
                self.chat_scroll.classes("w-full chat-scroll").style("height: calc(100vh - 220px)")
                self.chat_history()
            with ui.row().classes("w-full items-center gap-2"):
                self.prompt_input = ui.input(
                    placeholder="Ask ZeroCode to inspect or change your workspace…"
                ).props("dense outlined").classes("flex-1").mark("prompt-input")
                self.prompt_input.on("keydown.enter", self.send_prompt)
                self.send_button = ui.button(
                    "Send", icon="send", on_click=self.send_prompt
                ).props("dense no-caps unelevated").mark("send-prompt")
                self.working_spinner = ui.spinner(size="1.5rem", color="primary")
                self.working_spinner.set_visibility(False)
            if not self.models:
                self.prompt_input.set_enabled(False)
                self.send_button.set_enabled(False)

    @ui.refreshable_method
    def chat_history(self) -> None:
        if not self.messages:
            ui.label("Describe a change, ask a question, or request a test run.").classes(
                "text-sm text-slate-400"
            )
            return
        for message in self.messages:
            sent = message["role"] == "user"
            with ui.chat_message(name="You" if sent else "ZeroCode", sent=sent).classes("w-full"):
                ui.markdown(message["content"]).classes("w-full text-sm")
                if not sent and "provider" in message:
                    ui.label(
                        f"served by {message.get('provider', 'unknown')} · "
                        f"{message.get('tokens', 0)} tokens · "
                        f"cache hit: {'yes' if message.get('cached') else 'no'}"
                    ).classes("text-[10px] text-slate-500")
                    self.render_tool_steps(message.get("tools", []))

    def refresh_chat(self) -> None:
        self.chat_history.refresh()
        if self.chat_scroll is not None:
            self.chat_scroll.scroll_to(percent=100.0, duration=0.1)

    def handle_model_change(self, event) -> None:
        self.selected_model = event.value or ""

    def handle_editor_change(self, event) -> None:
        if self.selected_file is None:
            return
        self.editor_texts[self.selected_file] = event.value or ""
        self.update_editor_controls()
        self.diff_panel.refresh()

    def read_disk(self, path: str) -> str:
        try:
            return self.workspace.read(path)
        except WorkspaceError:
            return ""

    def is_unsaved(self, path: str) -> bool:
        return self.editor_texts.get(path, self.read_disk(path)) != self.read_disk(path)

    def update_editor_controls(self) -> None:
        path = self.selected_file
        if path is None:
            return
        unsaved = self.is_unsaved(path)
        if self.save_button is not None:
            self.save_button.set_enabled(unsaved)
        if self.unsaved_label is not None:
            self.unsaved_label.set_text("Unsaved changes" if unsaved else "")
        if self.run_button is not None:
            self.run_button.set_enabled(path.endswith(".py") and not unsaved)

    def sync_file_state(self, path: str) -> bool:
        disk = self.read_disk(path)
        loaded = self.loaded_texts.get(path)
        if path not in self.editor_texts or loaded is None:
            self.editor_texts[path] = disk
            self.loaded_texts[path] = disk
            self.external_changes.discard(path)
            return True
        if disk == loaded:
            if path in self.external_changes:
                self.external_changes.discard(path)
                return True
            return False
        if self.editor_texts[path] == loaded:
            self.editor_texts[path] = disk
            self.loaded_texts[path] = disk
            self.external_changes.discard(path)
            return True
        if path not in self.external_changes:
            self.external_changes.add(path)
            return True
        return False

    def sync_file_list(self) -> bool:
        files = self.workspace.list_files()
        if files == self.files:
            return False
        previous = self.selected_file
        self.files = files
        if self.selected_file not in files:
            self.selected_file = files[0] if files else None
        if self.selected_file is not None and self.selected_file != previous:
            self.sync_file_state(self.selected_file)
        return True

    def poll(self) -> None:
        changed = self.sync_file_list()
        if self.selected_file is not None and self.sync_file_state(self.selected_file):
            changed = True
        if changed:
            self.file_list.refresh()
            self.workspace_panel.refresh()
        snapshot = json.dumps(self.gateway.stats(), sort_keys=True)
        if snapshot != self.stats_snapshot:
            self.gateway_panel.refresh()

    def select_file(self, path: str) -> None:
        if path == self.selected_file:
            return
        self.selected_file = path
        self.sync_file_state(path)
        self.file_list.refresh()
        self.workspace_panel.refresh()

    def create_file(self, path_input, content_input) -> None:
        try:
            path = (path_input.value or "").strip()
            if not path:
                raise WorkspaceError("enter a workspace-relative path")
            if self.workspace.resolve(path).exists():
                raise WorkspaceError(f"file already exists: {path}")
            created = self.workspace.write(path, content_input.value or "")
        except WorkspaceError as exc:
            ui.notify(str(exc), type="negative")
            return
        path_input.value = ""
        content_input.value = ""
        self.selected_file = created
        self.sync_file_state(created)
        self.files = self.workspace.list_files()
        self.file_list.refresh()
        self.workspace_panel.refresh()

    def save_selected(self) -> None:
        path = self.selected_file
        if path is None:
            return
        content = self.editor_texts.get(path, "")
        try:
            self.workspace.write(path, content)
        except WorkspaceError as exc:
            ui.notify(str(exc), type="negative")
            return
        self.loaded_texts[path] = content
        self.external_changes.discard(path)
        self.workspace_panel.refresh()
        ui.notify(f"Saved {path}", type="positive")

    def reload_selected(self) -> None:
        path = self.selected_file
        if path is None:
            return
        content = self.read_disk(path)
        self.editor_texts[path] = content
        self.loaded_texts[path] = content
        self.external_changes.discard(path)
        self.workspace_panel.refresh()

    def restore_selected(self, direction: str) -> None:
        path = self.selected_file
        if path is None:
            return
        try:
            restored = (
                self.workspace.redo(path) if direction == "redo" else self.workspace.undo(path)
            )
        except WorkspaceError as exc:
            ui.notify(str(exc), type="negative")
            return
        content = self.read_disk(path)
        self.editor_texts[path] = content
        self.loaded_texts[path] = content
        self.external_changes.discard(path)
        self.workspace_panel.refresh()
        ui.notify(f"{'Redid' if direction == 'redo' else 'Undid'} {restored}", type="positive")

    async def run_selected_file(self) -> None:
        path = self.selected_file
        if path is None or self.running:
            return
        if not path.endswith(".py") or self.is_unsaved(path):
            return
        self.running = True
        if self.run_button is not None:
            self.run_button.set_enabled(False)
        try:
            result = await run.io_bound(self.workspace.run_python, path)
        except WorkspaceError as exc:
            ui.notify(str(exc), type="negative")
            self.running = False
            if self.run_button is not None:
                self.run_button.set_enabled(True)
            return
        self.running = False
        self.last_process_result = {
            "path": path,
            "ok": result.ok,
            "output": result.output,
            "timed_out": result.timed_out,
        }
        self.output_panel.refresh()
        self.update_editor_controls()

    def clear_chat(self) -> None:
        self.messages.clear()
        self.memory.clear()
        self.refresh_chat()

    def save_run(
        self,
        response_run,
        provider: str,
        tokens: int,
        cached: bool,
        response_text: str | None = None,
    ) -> None:
        tools = summarize_tools(response_run)
        text = response_text or getattr(response_run, "content", None) or "(The agent returned no text.)"
        self.last_run_result = {
            "text": text,
            "provider": provider,
            "tokens": tokens,
            "cached": cached,
            "tools": tools,
        }
        self.messages.append(
            {
                "role": "assistant",
                "content": text,
                "provider": provider,
                "tokens": tokens,
                "cached": cached,
                "tools": tools,
            }
        )

    async def send_prompt(self) -> None:
        if self.busy:
            return
        prompt = (self.prompt_input.value or "").strip()
        if not prompt:
            return
        if not self.gateway.provider_names:
            self.messages.append(
                {"role": "assistant", "content": "Configure a provider API key before sending prompts."}
            )
            self.refresh_chat()
            return
        self.busy = True
        self.prompt_input.value = ""
        self.prompt_input.set_enabled(False)
        self.send_button.set_enabled(False)
        self.working_spinner.set_visibility(True)
        self.messages.append({"role": "user", "content": prompt})
        self.refresh_chat()
        try:
            built_prompt = self.prompt_builder.build(
                prompt,
                files=self.workspace.list_files(),
                selected_file=self.selected_file,
            )
            request = LLMRequest(built_prompt)
            response = await run.io_bound(
                self.gateway.complete, request, only=self.selected_model or None
            )
        except Exception as exc:
            self.messages.append({"role": "assistant", "content": f"Agent request failed: {exc}"})
            self.refresh_chat()
        else:
            self.memory.add("user", prompt)
            self.memory.add("assistant", response.text)
            self.save_run(
                response.raw,
                response.provider,
                response.tokens_used,
                response.cached,
                response.text,
            )
            self.refresh_chat()
            self.sync_file_list()
            if self.selected_file is not None:
                self.sync_file_state(self.selected_file)
            self.file_list.refresh()
            self.workspace_panel.refresh()
            self.gateway_panel.refresh()
        finally:
            self.busy = False
            self.working_spinner.set_visibility(False)
            enabled = bool(self.models)
            self.prompt_input.set_enabled(enabled)
            self.send_button.set_enabled(enabled)


def build_page() -> None:
    ZeroCodeUi()


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="zerocode-ui", description="ZeroCode workspace and agent interface"
    )
    parser.add_argument(
        "--workspace",
        default=os.environ.get("ZEROCODE_WORKSPACE", "workspace"),
        help="workspace directory (defaults to ZEROCODE_WORKSPACE or ./workspace)",
    )
    parser.add_argument("--host", default=os.environ.get("ZEROCODE_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("ZEROCODE_PORT", "8080")))
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser window")
    args = parser.parse_args()
    os.environ["ZEROCODE_WORKSPACE"] = str(Path(args.workspace).resolve())
    ui.run(
        build_page,
        host=args.host,
        port=args.port,
        title="ZeroCode",
        dark=True,
        reload=False,
        show=not args.no_browser,
    )


if __name__ == "__main__":
    main()
```

### `scripts/demo.py`

```python
"""Run the gateway with deterministic in-process mock providers."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from zerocode.adapters.chaos_mock import ChaosMockProvider
from zerocode.contracts.llm import LLMRequest
from zerocode.gateway.gateway import Gateway
from zerocode.gateway.quota_tracker import ProviderQuotaConfig


def main() -> None:
    first = ChaosMockProvider("mock-first")
    first.down = True
    second = ChaosMockProvider("mock-second")
    providers = [first, second]
    quotas = {
        provider.name: ProviderQuotaConfig(rpm_limit=20, tpm_limit=12_000)
        for provider in providers
    }
    gateway = Gateway(providers, quotas)
    prompts = [
        "Explain an LRU cache briefly.",
        "What does a sliding window track?",
        "Describe a priority queue.",
        "How does provider ranking work?",
        "What is a cache hit?",
        "Explain an LRU cache briefly.",
    ]

    for prompt in prompts:
        response = gateway.complete(LLMRequest(prompt))
        print(f"{prompt} -> served by {response.provider}; cached={response.cached}")
        print(f"stats={gateway.stats()}")


if __name__ == "__main__":
    main()
```
