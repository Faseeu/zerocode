import re
import uuid
from collections.abc import Iterator
from dataclasses import dataclass

from ..contracts.errors import AllProvidersFailed
from ..contracts.llm import LLMRequest
from .healer import Completer
from .sandbox import run_python
from .workspace import Workspace, WorkspaceError

HISTORY_CHARS = 5000     # only the tail of the transcript is re-sent
OBS_CHARS = 1500

SYSTEM = """You are a coding agent working inside a project folder.
Each turn reply with exactly ONE tool call, in this format:

TOOL: <name>
PATH: <relative path>

<content, only for write_file and finish>
Tools:
- list_files : list the files in the project (no PATH)
- read_file  : read PATH
- write_file : create or overwrite PATH with the fenced content
- run_python : run PATH and see its output
- undo_file  : restore PATH to its previous version
- finish     : end the task; the fenced block is your message to the user (no PATH)

Rules: one tool per reply, nothing outside the format, relative paths only.
Run your code to check it before you finish."""

_TOOL = re.compile(r"^TOOL:\s*(\w+)", re.M)
_PATH = re.compile(r"^PATH:\s*(.+?)\s*$", re.M)
_FENCE = re.compile(r"```[\w+-]*\n(.*?)```", re.S)


@dataclass(frozen=True)
class ToolCall:
    name: str
    path: str = ""
    body: str = ""


@dataclass(frozen=True)
class Event:
    kind: str          # tool | result | final | error
    text: str
    detail: str = ""


def parse(reply: str) -> ToolCall | None:
    m = _TOOL.search(reply)
    if not m:
        return None
    p, f = _PATH.search(reply), _FENCE.search(reply)
    return ToolCall(m.group(1), p.group(1) if p else "", f.group(1) if f else "")


class CodingAgent:
    def __init__(self, llm: Completer, workspace: Workspace, max_steps: int = 8) -> None:
        self._llm = llm
        self._ws = workspace
        self._max = max_steps

    def run(self, task: str) -> Iterator[Event]:
        nonce = uuid.uuid4().hex[:6]     # keeps a bad cached reply from being replayed
        transcript = ""
        for step in range(1, self._max + 1):
            prompt = (f"{SYSTEM}\n\nRUN {nonce}\nTASK: {task}\n"
                      f"{transcript[-HISTORY_CHARS:]}\nYour next tool call:")
            try:
                reply = self._llm.complete(LLMRequest(prompt, max_tokens=800)).text
            except AllProvidersFailed as e:
                yield Event("error", str(e))
                return
            call = parse(reply)
            if call is None:
                yield Event("error", "the model did not reply with a tool call")
                transcript += f"\n[step {step}] unparseable reply. Use the TOOL: format.\n"
                continue
            if call.name == "finish":
                yield Event("final", call.body.strip() or "done")
                return
            yield Event("tool", f"{call.name} {call.path}".strip(),
                        call.body if call.name == "write_file" else "")
            try:
                obs = self._execute(call)
            except WorkspaceError as e:
                obs = f"ERROR: {e}"
            yield Event("result", obs[:OBS_CHARS])
            transcript += f"\n[step {step}] {call.name} {call.path}\nRESULT: {obs[:OBS_CHARS]}\n"
        yield Event("error", f"stopped after {self._max} steps without finishing")

    def _execute(self, c: ToolCall) -> str:
        ws = self._ws
        if c.name == "list_files":
            return "\n".join(ws.list_files()) or "(empty project)"
        if c.name == "read_file":
            return ws.read(c.path)
        if c.name == "write_file":
            return f"wrote {ws.write(c.path, c.body)} ({len(c.body)} chars)"
        if c.name == "undo_file":
            return f"restored the previous version of {ws.undo(c.path)}"
        if c.name == "run_python":
            p = ws.resolve(c.path)
            if not p.is_file():
                raise WorkspaceError(f"no such file: {c.path}")
            r = run_python(p)
            return ("OK\n" if r.ok else "FAILED\n") + r.output
        raise WorkspaceError(f"unknown tool: {c.name}")
