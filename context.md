# ZeroCode — compact coding-agent context

Snapshot source revision: `91af0f8`. This is a context aid, not the source of truth; repository files are authoritative. The appendix embeds complete non-UI Python source and tests so an AI agent can consult only relevant sections.

## Efficient context protocol

1. Read this summary first; do not ingest the full appendix by default.
2. Inspect only the task's named files and direct dependencies, then the corresponding tests.
3. Treat repository files as current truth; this snapshot can become stale after code changes.
4. Preserve contracts and DSA implementations; make the smallest requested change, avoid new dependencies unless needed, and explain deviations.
5. Run focused tests first, then `pytest -q`; state exact commands and failures. Never claim a live provider call unless one was actually made.
6. Do not paste the entire context into a prompt. Open only the needed appendix section, or preferably read the live source file.

## Project facts

ZeroCode is a Python 3.13+ Agno coding agent behind a DSA-backed gateway. `app.build_gateway(workspace)` returns `(Gateway, agents_by_model_key)`. The CLI calls `Gateway.complete(LLMRequest(...))`; the offline `scripts/demo.py` uses only mock providers.

Request path: `main.main` → `app.build_gateway` → `Gateway.complete` → `Router.route` → `ResponseCache.get` and `estimate_request` → `rank_providers` (quota eligibility/headroom) → provider `complete` → quota and telemetry update → cache if response is cacheable. `AgnoProvider.complete` calls `Agent.run`, returns raw `RunOutput`, uses `metrics.total_tokens` when available, and disables caching for paused or tool-using runs.

Workspace safety: all paths must remain under the workspace root; Python writes are syntax checked; writes create `Timeline` snapshots; `Workspace.undo` and `Workspace.redo` move between snapshots. `run_python` captures output and enforces a timeout, but is **not a security sandbox**; never run untrusted code.

Gateway design: response cache is an LRU map backed by a doubly linked list; quotas use sliding request/token windows and rate-limit cooldowns; providers are ranked by available headroom; request queue is priority based; telemetry is bounded. There is no circuit breaker. Agno tool calls requiring confirmation must be approved or rejected, and all active requirements must be resolved before `continue_run`.

## Source map and commands

- Composition/model catalog: `src/zerocode/app.py`, `src/zerocode/model_config.py`
- Contracts: `src/zerocode/contracts/`
- DSA: `src/zerocode/core/`, `src/zerocode/gateway/`
- Agent/workspace: `src/zerocode/agent/`, `src/zerocode/adapters/`
- Tests: matching folders in `tests/`
- Offline demo: `python scripts/demo.py`; tests: `pytest -q`; CLI `zerocode "prompt"` requires a provider key and network.

## Snapshot scope

The appendix includes all Python files under `src/zerocode/` except `src/zerocode/ui/`, all tests except `tests/ui/`, `scripts/demo.py`, and `pyproject.toml`. UI source, UI tests, `.streamlit/` theme config, stylesheets, docs, lockfiles, binaries, caches, and generated outputs are deliberately omitted.

## Appendix — complete non-UI source and tests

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


class AgnoProvider:
    def __init__(self, name: str, agent) -> None:
        self.name = name
        self.agent = agent

    def complete(self, req: LLMRequest) -> LLMResponse:
        try:
            run = self.agent.run(req.prompt)
        except Exception as exc:
            if getattr(exc, "status_code", None) == 429 or type(exc).__name__ in {
                "RateLimitError", "ModelRateLimitError",
            }:
                raise RateLimited() from exc
            raise ProviderDown(str(exc)) from exc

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
"""Build the Agno coding agent with ZeroCode's guarded workspace actions."""

from agno.agent import Agent
from agno.tools import tool
from agno.tools.workspace import Workspace

from ..model_config import create_model
from .sandbox import run_python as execute_python
from .workspace import Workspace as ProjectWorkspace, WorkspaceError

INSTRUCTIONS = """You are a coding assistant working only in the supplied workspace.
Use the workspace tools to inspect files before changing them. Writes, edits, runs,
and undo actions require user approval. Run Python only with run_python. Keep
changes small, test them when useful, and report results accurately."""


def workspace_tools(workspace: ProjectWorkspace) -> list:
    """Expose Agno's read/list/search tools and ZeroCode's controlled mutations."""
    read_tools = Workspace(
        root=workspace.root,
        allowed=["read", "list", "search"],
        max_file_length=100_000,
        max_file_lines=2_000,
    )

    @tool(requires_confirmation=True)
    def write_file(path: str, content: str) -> str:
        """Create or replace a workspace file, preserving validation and undo history.

        Args:
            path: Workspace-relative file path.
            content: Complete new file contents.
        """
        try:
            saved = workspace.write(path, content)
            return f"Wrote {saved} ({len(content.encode('utf-8'))} bytes)."
        except WorkspaceError as exc:
            return f"Error: {exc}"

    @tool(requires_confirmation=True)
    def edit_file(path: str, old_str: str, new_str: str, replace_all: bool = False) -> str:
        """Replace an exact string in a workspace file.

        Args:
            path: Workspace-relative file path.
            old_str: Exact existing text to replace (must be unique unless replace_all).
            new_str: Replacement text.
            replace_all: Replace every match instead of requiring a unique match.
        """
        try:
            if not old_str:
                return "Error: old_str cannot be empty."
            before = workspace.read(path)
            matches = before.count(old_str)
            if not matches:
                return f"Error: text not found in {path}."
            if not replace_all and matches != 1:
                return f"Error: found {matches} matches in {path}; provide a unique string."
            after = before.replace(old_str, new_str) if replace_all else before.replace(old_str, new_str, 1)
            saved = workspace.write(path, after)
            return f"Edited {saved} ({matches} replacement(s))."
        except WorkspaceError as exc:
            return f"Error: {exc}"

    @tool(requires_confirmation=True)
    def run_python(path: str) -> str:
        """Run a Python file in the workspace with the timeout-limited runner.

        Args:
            path: Workspace-relative Python file to execute.
        """
        try:
            file_path = workspace.resolve(path)
            if not file_path.is_file() or file_path.suffix != ".py":
                return f"ERROR: not a Python file in the workspace: {path}"
            result = execute_python(file_path)
            return ("OK\n" if result.ok else "FAILED\n") + result.output
        except WorkspaceError as exc:
            return f"ERROR: {exc}"

    @tool(requires_confirmation=True)
    def undo_file(path: str) -> str:
        """Undo the latest workspace write or edit.

        Args:
            path: Workspace-relative file path to restore.
        """
        try:
            return f"Restored {workspace.undo(path)}."
        except WorkspaceError as exc:
            return f"ERROR: {exc}"

    return [read_tools, write_file, edit_file, run_python, undo_file]


def create_agent(model_key: str, workspace: ProjectWorkspace) -> Agent:
    """Build an Agno agent for the selected provider/model and workspace."""
    return Agent(
        name="ZeroCode",
        model=create_model(model_key),
        tools=workspace_tools(workspace),
        instructions=INSTRUCTIONS,
        markdown=True,
        retries=0,
    )
```

### `src/zerocode/agent/sandbox.py`

```python
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class RunResult:
    ok: bool
    output: str          # stdout + stderr, tail only
    timed_out: bool = False


def run_python(script: Path, timeout: float = 10.0) -> RunResult:
    """Run a script in a subprocess with a timeout.
    NOT a security sandbox: only run code you trust."""
    try:
        p = subprocess.run([sys.executable, str(script)], cwd=script.parent,
                           capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return RunResult(False, f"timed out after {timeout}s", True)
    return RunResult(p.returncode == 0, (p.stdout + p.stderr)[-3000:])
```

### `src/zerocode/agent/timeline.py`

```python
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
```

### `src/zerocode/agent/workspace.py`

```python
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
```

### `src/zerocode/app.py`

```python
"""Application composition without importing the UI framework."""

from .agent.workspace import Workspace
from .gateway.gateway import Gateway
from .gateway.quota_tracker import ProviderQuotaConfig
from .model_config import available_models
from .agent.agent import create_agent
from .adapters.agno_provider import AgnoProvider


def build_gateway(workspace: Workspace):
    """Build a gateway and the agents needed for approvals and paused runs."""
    agents = {}
    providers = []
    quotas = {}
    for option in available_models():
        agent = create_agent(option.key, workspace)
        agents[option.key] = agent
        providers.append(AgnoProvider(option.key, agent))
        quotas[option.key] = ProviderQuotaConfig(rpm_limit=20, tpm_limit=12000)
    return Gateway(providers, quotas), agents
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
    max_tokens: int = 256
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
    __slots__ = ("next", "prev", "value")

    def __init__(self, value=None):
        self.value = value
        self.prev = None
        self.next = None


class DoublyLinkedList:
    def __init__(self):
        self._head = Node()  # sentinel
        self._tail = Node()  # sentinel
        self._head.next = self._tail
        self._tail.prev = self._head
        self._size = 0

    def __len__(self):
        return self._size

    def _insert_between(self, prev: Node, nxt: Node, value) -> Node:
        """Create a node holding value between prev and nxt. Return it. _size += 1."""
        n = Node(value)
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

        if node.prev is None or node.next is None:
            raise ValueError("There is an error with node given.")
        self._unlink(node)

        node.prev = node.next = None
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
        if node.prev is None or node.next is None:
            raise ValueError("node is not in the list")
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
        self._router = Router(
            {p.name: p for p in providers}, [p.name for p in providers],
            self.quota, self.cache, self.telemetry, self.clock,
        )

    def complete(self, req: LLMRequest, only: str | None = None) -> LLMResponse:
        return self._router.route(req, only=only)

    def submit(self, req: LLMRequest) -> None:
        self._queue.push(req)

    def run_next(self) -> LLMResponse:
        return self._router.route(self._queue.pop())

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


def cache_key(req: LLMRequest) -> tuple[str, int]:
    """Whitespace-normalized prompt + max_tokens."""
    return (" ".join(req.prompt.split()), req.max_tokens)


class ResponseCache:
    def __init__(self, capacity: int = 256) -> None:
        self._map = LRUMap(capacity)
        self.hits = 0
        self.misses = 0

    def get(self, req: LLMRequest) -> LLMResponse | None:
        resp = self._map.get(cache_key(req))
        if resp is None:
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

    def route(self, req: LLMRequest, only: str | None = None) -> LLMResponse:
        now = self._clock.now()

        cached = self._cache.get(req)
        if cached is not None and (only is None or cached.provider == only):
            self._tel.log(now, "cache_hit", cached.provider)
            return cached

        est = estimate_request(req)
        last_error: Exception | None = None
        candidates = [only] if only is not None else self._chain
        for name in rank_providers(candidates, self._quota, est, now):
            try:
                resp = self._providers[name].complete(req)
            except RateLimited as e:
                last_error = e
                self._quota.mark_rate_limited(name, e.retry_after, now)
                self._tel.log(now, "rate_limited", name)
            except ProviderError as e:
                last_error = e
                self._tel.log(now, "failure", name)
            else:
                self._quota.record_usage(name, resp.tokens_used, now)
                if resp.cacheable:
                    self._cache.put(req, resp)
                self._tel.log(now, "success", name)
                return resp

        self._tel.log(now, "all_failed")
        raise AllProvidersFailed(
            f"no provider could serve the request (last error: {last_error})"
        ) from last_error
```

### `src/zerocode/gateway/telemetry.py`

```python
import math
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


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile, p in [0, 100]."""
    if not values:
        raise ValueError("no values")
    ordered = sorted(values)  # prototype: swap for your merge sort later
    k = math.ceil(p / 100 * len(ordered)) - 1
    return ordered[max(0, min(k, len(ordered) - 1))]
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
from .contracts.llm import LLMRequest


def main() -> None:
    parser = argparse.ArgumentParser(prog="zerocode")
    parser.add_argument("prompt", help="send a prompt through the ZeroCode gateway")
    args = parser.parse_args()

    workspace = Workspace(Path(os.environ.get("ZEROCODE_WORKSPACE", "workspace")).resolve())
    gateway, _agents = build_gateway(workspace)
    if not gateway.provider_names:
        raise SystemExit("Set GROQ_API_KEY or OPENAI_API_KEY to configure a model.")
    response = gateway.complete(LLMRequest(args.prompt, max_tokens=300))
    print(f"[{response.provider}] {response.text}")


if __name__ == "__main__":
    main()
```

### `src/zerocode/model_config.py`

```python
"""Small model catalog used by the Streamlit picker and Agno agent.

Add a model by adding one ModelOption. New provider SDKs can be declared as
optional dependencies alongside the provider's model class in Agno.
"""

from dataclasses import dataclass
import importlib
import os


@dataclass(frozen=True)
class ModelOption:
    key: str
    label: str
    module: str
    class_name: str
    model_id: str
    api_key_env: str


MODEL_OPTIONS = (
    ModelOption(
        "groq-qwen", "Groq · Qwen 3.8 27B", "agno.models.groq", "Groq",
        "qwen/qwen3.8-27b", "GROQ_API_KEY",
    ),
    ModelOption(
        "groq-gpt-oss", "Groq · GPT-OSS 20B", "agno.models.groq", "Groq",
        "openai/gpt-oss-20b", "GROQ_API_KEY",
    ),
    ModelOption(
        "openai-mini", "OpenAI · GPT-4.1 mini", "agno.models.openai", "OpenAIChat",
        "gpt-4.1-mini", "OPENAI_API_KEY",
    ),
)


def available_models() -> tuple[ModelOption, ...]:
    """Only offer models whose provider credentials are configured."""
    return tuple(option for option in MODEL_OPTIONS if os.environ.get(option.api_key_env))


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
    if not os.environ.get(option.api_key_env):
        raise ValueError(f"Set {option.api_key_env} to use {option.label}.")
    model_class = getattr(importlib.import_module(option.module), option.class_name)
    model = model_class(
        id=option.model_id,
        api_key=os.environ[option.api_key_env],
        max_retries=0,
        retry_with_guidance=False,
        retries=0,
    )
    return model
```

### `tests/adapters/test_agno_provider.py`

```python
from types import SimpleNamespace

import pytest

from zerocode.adapters.agno_provider import AgnoProvider
from zerocode.contracts.errors import ProviderDown, RateLimited
from zerocode.contracts.llm import LLMRequest


class FakeAgent:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error

    def run(self, prompt):
        if self.error:
            raise self.error
        return self.result


def test_success_maps_content_tokens_and_raw_run():
    run = SimpleNamespace(content="answer", metrics=SimpleNamespace(total_tokens=42), tools=[], is_paused=False)
    response = AgnoProvider("agno", FakeAgent(run)).complete(LLMRequest("question"))
    assert response.text == "answer"
    assert response.tokens_used == 42
    assert response.raw is run
    assert response.cacheable


def test_rate_limit_maps_to_rate_limited():
    class RateLimitError(Exception):
        status_code = 429

    with pytest.raises(RateLimited):
        AgnoProvider("agno", FakeAgent(error=RateLimitError())).complete(LLMRequest("question"))


def test_other_exception_maps_to_provider_down():
    with pytest.raises(ProviderDown):
        AgnoProvider("agno", FakeAgent(error=RuntimeError("offline"))).complete(LLMRequest("question"))


def test_paused_run_is_not_cacheable():
    run = SimpleNamespace(content="waiting", metrics=None, tools=[], is_paused=True)
    response = AgnoProvider("agno", FakeAgent(run)).complete(LLMRequest("question"))
    assert response.tokens_used == len("question") // 4 + 20
    assert response.cacheable is False
```

### `tests/adapters/test_chaos_mock.py`

```python
import pytest

from zerocode.adapters.chaos_mock import ChaosMockProvider
from zerocode.contracts.errors import ProviderDown, RateLimited
from zerocode.contracts.llm import LLMRequest

REQ = LLMRequest(prompt="hello world")


def test_healthy_provider_answers():
    p = ChaosMockProvider("m")
    r = p.complete(REQ)
    assert r.provider == "m" and r.tokens_used > 0


def test_down_switch_raises():
    p = ChaosMockProvider("m")
    p.down = True
    with pytest.raises(ProviderDown):
        p.complete(REQ)


def test_always_rate_limited():
    p = ChaosMockProvider("m", rate_limit_rate=1.0)
    with pytest.raises(RateLimited):
        p.complete(REQ)


def test_same_seed_same_failures():
    def run(seed):
        p = ChaosMockProvider("m", fail_rate=0.5, seed=seed)
        out = []
        for _ in range(20):
            try:
                p.complete(REQ)
                out.append(True)
            except ProviderDown:
                out.append(False)
        return out

    assert run(1) == run(1)
```

### `tests/agent/test_agent.py`

```python
from zerocode.agent.agent import create_agent, workspace_tools
from zerocode.agent.workspace import Workspace
from zerocode.model_config import available_models, default_model_key


def test_confirmed_agno_write_executes_and_is_recorded(tmp_path, monkeypatch):
    import json

    from agno.models.groq import Groq
    from agno.models.response import ModelResponse

    content = "print('approved')\n"
    responses = iter(
        [
            ModelResponse(
                tool_calls=[
                    {
                        "id": "write-approved",
                        "type": "function",
                        "function": {
                            "name": "write_file",
                            "arguments": json.dumps({"path": "approved.py", "content": content}),
                        },
                    }
                ]
            ),
            ModelResponse(content="Done."),
        ]
    )
    monkeypatch.setattr(Groq, "invoke", lambda self, *args, **kwargs: next(responses))
    monkeypatch.setenv("GROQ_API_KEY", "test-key")

    workspace = Workspace(tmp_path / "workspace")
    agent = create_agent("groq-qwen", workspace)
    paused = agent.run("Create approved.py")
    assert paused.is_paused
    assert len(paused.active_requirements) == 1
    paused.active_requirements[0].confirm()

    completed = agent.continue_run(run_response=paused)

    assert completed.content == "Done."
    assert workspace.read("approved.py") == content
    assert completed.tools[0].confirmed is True
    assert "Wrote approved.py" in completed.tools[0].result


def test_builtin_workspace_and_project_tools_keep_guarded_actions(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    tools = workspace_tools(workspace)
    builtin = tools[0]
    builtin_functions = builtin.functions
    custom_functions = {item.name: item for item in tools[1:]}

    assert set(builtin_functions) == {"read_file", "list_files", "search_content"}
    assert set(custom_functions) == {"write_file", "edit_file", "run_python", "undo_file"}
    assert builtin.root == workspace.root
    assert all(item.requires_confirmation for item in tools[1:])

    # Agno owns inspection; ZeroCode owns validated mutations and history.
    content = "print('hello from agno tools')\n"
    assert "Wrote hello.py" in custom_functions["write_file"].entrypoint(
        "hello.py", content
    )
    assert "Edited hello.py" in custom_functions["edit_file"].entrypoint(
        "hello.py", "hello", "hi"
    )
    assert workspace.read("hello.py") == "print('hi from agno tools')\n"
    assert "Restored hello.py" in custom_functions["undo_file"].entrypoint("hello.py")
    assert workspace.read("hello.py") == content
    assert "Restored hello.py" in custom_functions["undo_file"].entrypoint("hello.py")
    assert workspace.read("hello.py") == ""


def test_builtin_workspace_path_scope_and_custom_python_runner(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    tools = workspace_tools(workspace)
    builtin_functions = tools[0].functions
    custom_functions = {tool.name: tool for tool in tools[1:]}

    assert "escapes" in builtin_functions["read_file"].entrypoint("../outside.py").lower()
    assert "escapes the workspace" in custom_functions["run_python"].entrypoint("../outside.py")
    assert "escapes the workspace" in custom_functions["write_file"].entrypoint(
        "../outside.py", "print('no')"
    )


def test_model_picker_only_shows_providers_with_keys(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert available_models() == ()

    monkeypatch.setenv("GROQ_API_KEY", "test-groq")
    assert [option.key for option in available_models()] == ["groq-qwen", "groq-gpt-oss"]
    assert default_model_key() == "groq-qwen"

    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    assert [option.key for option in available_models()] == [
        "groq-qwen", "groq-gpt-oss", "openai-mini"
    ]


def test_agent_can_be_built_without_making_a_provider_call(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    agent = create_agent("groq-qwen", Workspace(tmp_path / "workspace"))
    assert agent.name == "ZeroCode"
    assert len(agent.tools) == 5
```

### `tests/agent/test_workspace.py`

```python
import pytest

from zerocode.agent.workspace import Workspace, WorkspaceError


def test_workspace_write_read_list_and_undo(tmp_path):
    workspace = Workspace(tmp_path / "workspace")

    assert workspace.list_files() == []
    assert workspace.write("nested/example.py", "print('first')\n") == "nested/example.py"
    assert workspace.read("nested/example.py") == "print('first')\n"
    assert workspace.list_files() == ["nested/example.py"]

    workspace.write("nested/example.py", "print('second')\n")
    workspace.undo("nested/example.py")
    assert workspace.read("nested/example.py") == "print('first')\n"


def test_workspace_rejects_paths_outside_root(tmp_path):
    workspace = Workspace(tmp_path / "workspace")

    with pytest.raises(WorkspaceError, match="escapes the workspace"):
        workspace.write("../outside.py", "print('no')")


def test_workspace_rejects_python_syntax_errors(tmp_path):
    workspace = Workspace(tmp_path / "workspace")

    with pytest.raises(WorkspaceError, match="syntax error"):
        workspace.write("broken.py", "def no():\n  return )\n")


def test_workspace_undo_without_prior_write_fails(tmp_path):
    workspace = Workspace(tmp_path / "workspace")

    with pytest.raises(WorkspaceError, match="nothing to undo"):
        workspace.undo("missing.py")


def test_workspace_redo_restores_next_snapshot(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    workspace.write("main.py", "print('first')\n")
    workspace.write("main.py", "print('second')\n")

    workspace.undo("main.py")
    workspace.redo("main.py")

    assert workspace.read("main.py") == "print('second')\n"


def test_timeline_info_reports_history_and_current_position(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    workspace.write("main.py", "print('one')\n")
    workspace.write("main.py", "print('two')\n")
    workspace.write("main.py", "print('three')\n")

    workspace.undo("main.py")

    history, current_index = workspace.timeline_info("main.py")
    assert history == ["", "print('one')\n", "print('two')\n", "print('three')\n"]
    assert current_index == 2


def test_workspace_redo_without_next_snapshot_fails(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    workspace.write("main.py", "print('one')\n")

    with pytest.raises(WorkspaceError, match="nothing to redo"):
        workspace.redo("main.py")
```

### `tests/core/test_doubly_linked_list.py`

```python
import pytest

from zerocode.core.doubly_linked_list import DoublyLinkedList


def test_push_front_and_back_keep_expected_order():
    items = DoublyLinkedList()
    items.push_back("middle")
    items.push_front("first")
    items.push_back("last")
    assert list(items) == ["first", "middle", "last"]
    assert len(items) == 3


def test_iter_and_reversed_iterate_in_opposite_directions():
    items = DoublyLinkedList()
    for value in [1, 2, 3]:
        items.push_back(value)
    assert list(items) == [1, 2, 3]
    assert list(reversed(items)) == [3, 2, 1]


def test_empty_list_iterates_both_directions():
    items = DoublyLinkedList()
    assert list(items) == []
    assert list(reversed(items)) == []


def test_pop_front_and_back_return_values_and_update_length():
    items = DoublyLinkedList()
    items.push_back("a")
    items.push_back("b")
    items.push_back("c")
    assert items.pop_front() == "a"
    assert items.pop_back() == "c"
    assert list(items) == ["b"]
    assert len(items) == 1


def test_pop_from_empty_list_raises_index_error():
    items = DoublyLinkedList()
    with pytest.raises(IndexError):
        items.pop_front()
    with pytest.raises(IndexError):
        items.pop_back()


def test_remove_head():
    items = DoublyLinkedList()
    nodes = [items.push_back(value) for value in ["a", "b", "c"]]
    items.remove(nodes[0])
    assert list(items) == ["b", "c"]
    assert len(items) == 2


def test_remove_middle():
    items = DoublyLinkedList()
    nodes = [items.push_back(value) for value in ["a", "b", "c"]]
    items.remove(nodes[1])
    assert list(items) == ["a", "c"]
    assert len(items) == 2


def test_remove_tail():
    items = DoublyLinkedList()
    nodes = [items.push_back(value) for value in ["a", "b", "c"]]
    items.remove(nodes[2])
    assert list(items) == ["a", "b"]
    assert len(items) == 2


def test_remove_only_node_leaves_empty_list():
    items = DoublyLinkedList()
    node = items.push_back("only")
    items.remove(node)
    assert list(items) == []
    assert len(items) == 0


def test_removing_same_node_twice_raises_value_error():
    items = DoublyLinkedList()
    node = items.push_back("only")
    items.remove(node)
    with pytest.raises(ValueError):
        items.remove(node)


def test_move_middle_node_to_front():
    items = DoublyLinkedList()
    nodes = [items.push_back(value) for value in ["a", "b", "c"]]
    items.move_to_front(nodes[1])
    assert list(items) == ["b", "a", "c"]
    assert len(items) == 3


def test_move_tail_node_to_front():
    items = DoublyLinkedList()
    nodes = [items.push_back(value) for value in ["a", "b", "c"]]
    items.move_to_front(nodes[2])
    assert list(items) == ["c", "a", "b"]


def test_moving_front_node_keeps_order_and_length():
    items = DoublyLinkedList()
    nodes = [items.push_back(value) for value in ["a", "b"]]
    items.move_to_front(nodes[0])
    assert list(items) == ["a", "b"]
    assert len(items) == 2


def test_moving_removed_node_raises_value_error():
    items = DoublyLinkedList()
    node = items.push_back("a")
    items.remove(node)
    with pytest.raises(ValueError):
        items.move_to_front(node)
```

### `tests/core/test_fnv_hash.py`

```python
from zerocode.core.fnv_hash import fnv1a_32


def test_known_vectors():
    # Published FNV-1a 32-bit reference values
    assert fnv1a_32("") == 0x811C9DC5
    assert fnv1a_32("a") == 0xE40C292C
    assert fnv1a_32("foobar") == 0xBF9CF968


def test_deterministic_and_in_range():
    for s in ["abc", "def foo(x):", "ممتاز", "🙂"]:
        h = fnv1a_32(s)
        assert h == fnv1a_32(s)
        assert 0 <= h <= 0xFFFFFFFF


def test_unicode_is_hashed_as_utf8_bytes():
    assert fnv1a_32("é") != fnv1a_32("e")


def test_reasonable_spread_over_buckets():
    m = 61                                   # prime bucket count
    counts = [0] * m
    n = 10_000
    for i in range(n):
        counts[fnv1a_32(f"key{i}") % m] += 1
    assert max(counts) < 3 * (n / m)         # loose bound: no bucket hoards keys
```

### `tests/core/test_lru_map.py`

```python
import random
from collections import OrderedDict

import pytest

from zerocode.core.lru_map import LRUMap


def test_capacity_must_be_positive():
    with pytest.raises(ValueError):
        LRUMap(0)
    with pytest.raises(ValueError):
        LRUMap(-3)


def test_empty_map():
    cache = LRUMap(2)
    assert len(cache) == 0
    assert "a" not in cache


def test_put_get_and_membership():
    cache = LRUMap(3)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1
    assert cache.get("b") == 2
    assert len(cache) == 2
    assert "a" in cache


def test_miss_returns_default():
    cache = LRUMap(2)
    assert cache.get("x") is None
    assert cache.get("x", 9) == 9


def test_none_value_is_a_hit():
    cache = LRUMap(2)
    cache.put("a", None)
    assert cache.get("a", "MISS") is None
    assert "a" in cache


def test_update_replaces_value_without_growing_and_refreshes_recency():
    cache = LRUMap(2)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("a", 99)
    assert len(cache) == 2
    assert cache.get("a") == 99
    cache.put("c", 3)
    assert "b" not in cache


def test_get_refreshes_recency_before_eviction():
    cache = LRUMap(2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert cache.get("a") == 1
    cache.put("c", 3)
    assert "b" not in cache
    assert cache.get("a") == 1
    assert cache.get("c") == 3


def test_contains_does_not_refresh_recency():
    cache = LRUMap(2)
    cache.put("a", 1)
    cache.put("b", 2)
    assert "a" in cache
    cache.put("c", 3)
    assert "a" not in cache


def test_capacity_one():
    cache = LRUMap(1)
    cache.put("a", 1)
    cache.put("b", 2)
    assert "a" not in cache
    assert cache.get("b") == 2
    assert len(cache) == 1


def test_evicted_key_can_be_reinserted():
    cache = LRUMap(1)
    cache.put("a", 1)
    cache.put("b", 2)
    cache.put("a", 3)
    assert cache.get("a") == 3
    assert "b" not in cache
    assert len(cache) == 1


def test_random_operations_match_ordered_dict():
    rng = random.Random(0)
    capacity = 5
    cache = LRUMap(capacity)
    reference = OrderedDict()

    for _ in range(3000):
        key = rng.randrange(12)
        if rng.random() < 0.5:
            value = rng.randrange(1000)
            cache.put(key, value)
            if key in reference:
                reference.move_to_end(key)
            reference[key] = value
            if len(reference) > capacity:
                reference.popitem(last=False)
        else:
            result = cache.get(key, "MISS")
            if key in reference:
                reference.move_to_end(key)
                assert result == reference[key]
            else:
                assert result == "MISS"

        assert len(cache) == len(reference)
        for candidate in range(12):
            assert (candidate in cache) == (candidate in reference)
```

### `tests/gateway/test_provider_selector.py`

```python
from zerocode.gateway.provider_selector import rank_providers
from zerocode.gateway.quota_tracker import ProviderQuotaConfig, QuotaTracker


def make_quota(rpm=10, tpm=1000):
    config = ProviderQuotaConfig(rpm, tpm)
    return QuotaTracker({"a": config, "b": config})


def test_ties_keep_chain_order():
    quota = make_quota()
    assert rank_providers(["a", "b"], quota, 10, now=0) == ["a", "b"]


def test_more_headroom_goes_first():
    quota = make_quota()
    quota.record_usage("a", 500, now=0)
    assert rank_providers(["a", "b"], quota, 10, now=1) == ["b", "a"]


def test_rate_limited_provider_is_skipped_during_cooldown():
    quota = make_quota()
    quota.mark_rate_limited("a", retry_after_sec=30, now=0)
    assert rank_providers(["a", "b"], quota, 10, now=1) == ["b"]


def test_full_quota_is_skipped():
    quota = make_quota(rpm=1)
    quota.record_usage("a", 1, now=0)
    assert rank_providers(["a", "b"], quota, 10, now=1) == ["b"]
```

### `tests/gateway/test_quota_tracker.py`

```python
import pytest

from zerocode.gateway.quota_tracker import ProviderQuotaConfig, QuotaTracker


def make(rpm=2, tpm=100):
    return QuotaTracker({"p": ProviderQuotaConfig(rpm_limit=rpm, tpm_limit=tpm)})


def test_token_limit():
    q = make()
    q.record_usage("p", 60, now=0)
    assert not q.can_send("p", 50, now=10)   # 60 + 50 > 100
    assert q.can_send("p", 40, now=10)       # 60 + 40 == 100, allowed


def test_request_limit():
    q = make(rpm=2, tpm=10_000)
    q.record_usage("p", 1, now=0)
    q.record_usage("p", 1, now=1)
    assert not q.can_send("p", 1, now=2)


def test_window_slides():
    q = make()
    q.record_usage("p", 60, now=0)
    assert not q.can_send("p", 50, now=59)   # still inside the window
    assert q.can_send("p", 100, now=61)      # event expired, tokens freed


def test_can_send_does_not_record():
    q = make(rpm=1)
    for _ in range(5):
        assert q.can_send("p", 1, now=0)


def test_rate_limited_cooldown():
    q = make()
    q.mark_rate_limited("p", retry_after_sec=30, now=10)
    assert not q.can_send("p", 1, now=25)
    assert q.can_send("p", 1, now=40)


def test_headroom_fresh_and_used():
    q = make(rpm=10, tpm=100)
    assert q.headroom_ratio("p", now=0) == pytest.approx(1.0)
    q.record_usage("p", 50, now=0)           # req 1/10 -> 0.9, tok 50/100 -> 0.5
    assert q.headroom_ratio("p", now=1) == pytest.approx(0.5)


def test_headroom_zero_in_cooldown():
    q = make()
    q.mark_rate_limited("p", 30, now=0)
    assert q.headroom_ratio("p", now=5) == 0.0
```

### `tests/gateway/test_request_queue.py`

```python
import pytest

from zerocode.contracts.llm import LLMRequest
from zerocode.gateway.request_queue import RequestQueue


def test_priority_order():
    q = RequestQueue()
    q.push(LLMRequest("low", priority=5))
    q.push(LLMRequest("urgent", priority=1))
    assert q.pop().prompt == "urgent"
    assert q.pop().prompt == "low"


def test_equal_priority_is_fifo():
    q = RequestQueue()
    for name in ["first", "second", "third"]:
        q.push(LLMRequest(name, priority=1))
    assert [q.pop().prompt for _ in range(3)] == ["first", "second", "third"]


def test_empty_pop_raises():
    with pytest.raises(IndexError):
        RequestQueue().pop()
```

### `tests/gateway/test_response_cache.py`

```python
from zerocode.contracts.llm import LLMRequest, LLMResponse
from zerocode.gateway.response_cache import ResponseCache

RESP = LLMResponse("hi", "p", 10)


def test_miss_then_hit():
    c = ResponseCache()
    req = LLMRequest("hello world")
    assert c.get(req) is None
    c.put(req, RESP)
    got = c.get(req)
    assert got is not None and got.text == "hi" and got.cached is True
    assert (c.hits, c.misses) == (1, 1)


def test_whitespace_is_normalized():
    c = ResponseCache()
    c.put(LLMRequest("hello   world\n"), RESP)
    assert c.get(LLMRequest("hello world")) is not None


def test_different_max_tokens_is_a_different_key():
    c = ResponseCache()
    c.put(LLMRequest("hi", max_tokens=100), RESP)
    assert c.get(LLMRequest("hi", max_tokens=200)) is None


def test_evicts_when_full():
    c = ResponseCache(capacity=1)
    c.put(LLMRequest("a"), RESP)
    c.put(LLMRequest("b"), RESP)
    assert c.get(LLMRequest("a")) is None
```

### `tests/gateway/test_router.py`

```python
import pytest

from zerocode.adapters.chaos_mock import ChaosMockProvider
from zerocode.contracts.clock import FakeClock
from zerocode.contracts.errors import AllProvidersFailed
from zerocode.contracts.llm import LLMRequest, LLMResponse
from zerocode.gateway.gateway import Gateway
from zerocode.gateway.quota_tracker import ProviderQuotaConfig


def make_gateway(providers, clock):
    quotas = {
        provider.name: ProviderQuotaConfig(rpm_limit=100, tpm_limit=100_000)
        for provider in providers
    }
    return Gateway(providers, quotas, clock=clock)


def test_fails_over_when_first_provider_is_down():
    clock = FakeClock()
    first = ChaosMockProvider("first")
    first.down = True
    second = ChaosMockProvider("second")
    gateway = make_gateway([first, second], clock)

    response = gateway.complete(LLMRequest("hello"))

    assert response.provider == "second"
    assert first.calls == 1
    assert second.calls == 1


def test_cache_hit_does_not_call_provider_again():
    clock = FakeClock()
    provider = ChaosMockProvider("only")
    gateway = make_gateway([provider], clock)
    request = LLMRequest("same request")

    first = gateway.complete(request)
    second = gateway.complete(request)

    assert first.cached is False
    assert second.cached is True
    assert second.text == first.text
    assert provider.calls == 1


def test_non_cacheable_response_is_not_cached():
    class NonCacheableProvider(ChaosMockProvider):
        def complete(self, request):
            self.calls += 1
            return LLMResponse("temporary", self.name, 5, cacheable=False)

    provider = NonCacheableProvider("only")
    gateway = make_gateway([provider], FakeClock())
    request = LLMRequest("do not cache")

    assert gateway.complete(request).text == "temporary"
    assert gateway.complete(request).text == "temporary"
    assert provider.calls == 2


def test_only_routes_to_requested_provider():
    clock = FakeClock()
    first = ChaosMockProvider("first")
    second = ChaosMockProvider("second")
    gateway = make_gateway([first, second], clock)

    response = gateway.complete(LLMRequest("specific provider"), only="second")

    assert response.provider == "second"
    assert first.calls == 0
    assert second.calls == 1


def test_rate_limit_cooldown_and_recovery():
    clock = FakeClock()
    limited = ChaosMockProvider("limited", rate_limit_rate=1.0)
    fallback = ChaosMockProvider("fallback")
    gateway = make_gateway([limited, fallback], clock)

    first = gateway.complete(LLMRequest("first request"))
    assert first.provider == "fallback"
    assert limited.calls == 1

    during_cooldown = gateway.complete(LLMRequest("during cooldown"))
    assert during_cooldown.provider == "fallback"
    assert limited.calls == 1

    clock.advance(31)
    limited.rate_limit_rate = 0.0
    after_recovery = gateway.complete(LLMRequest("after recovery"))

    assert after_recovery.provider == "limited"
    assert limited.calls == 2


def test_all_providers_failed():
    clock = FakeClock()
    first = ChaosMockProvider("first")
    second = ChaosMockProvider("second")
    first.down = True
    second.down = True
    gateway = make_gateway([first, second], clock)

    with pytest.raises(AllProvidersFailed):
        gateway.complete(LLMRequest("nothing available"))

    assert first.calls == 1
    assert second.calls == 1


def test_priority_queue_dispatches_urgent_request_first():
    class RecordingProvider(ChaosMockProvider):
        def __init__(self, name):
            super().__init__(name)
            self.prompts = []

        def complete(self, request):
            self.prompts.append(request.prompt)
            return super().complete(request)

    clock = FakeClock()
    provider = RecordingProvider("only")
    gateway = make_gateway([provider], clock)
    gateway.submit(LLMRequest("later", priority=5))
    gateway.submit(LLMRequest("urgent", priority=1))
    gateway.submit(LLMRequest("middle", priority=3))

    assert gateway.pending() == 3
    gateway.run_next()
    gateway.run_next()
    gateway.run_next()

    assert provider.prompts == ["urgent", "middle", "later"]
    assert gateway.pending() == 0


def test_provider_stats_only_report_quota_headroom():
    clock = FakeClock()
    provider = ChaosMockProvider("only")
    gateway = make_gateway([provider], clock)

    assert gateway.stats()["providers"] == {"only": {"headroom": 1.0}}
```

### `tests/gateway/test_token_estimator.py`

```python
from zerocode.contracts.llm import LLMRequest
from zerocode.gateway.token_estimator import estimate_request, estimate_tokens


def test_estimate_tokens():
    assert estimate_tokens("") == 1
    assert estimate_tokens("a" * 40) == 10


def test_estimate_request_includes_max_tokens():
    req = LLMRequest(prompt="a" * 40, max_tokens=100)
    assert estimate_request(req) == 110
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

### `pyproject.toml`

```toml
[project]
name = "zerocode"
version = "0.1.0"
description = "Add your description here"
readme = "README.md"
authors = [
    { name = "Faseeu", email = "faseuu92@gmail.com" }
]
requires-python = ">=3.13"
dependencies = [
    "agno[groq]>=3.3.3",
    "openai>=3.68.0",
    "streamlit>=1.68.0",
]

[project.scripts]
zerocode = "zerocode:main"

[build-system]
requires = ["uv_build>=0.11.21,<0.12.0"]
build-backend = "uv_build"

[dependency-groups]
dev = [
    "pytest>=9.2.0",
]

[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
```
