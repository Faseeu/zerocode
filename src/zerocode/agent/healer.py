import re
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from ..contracts.llm import LLMRequest, LLMResponse
from .sandbox import run_python

from .timeline import Timeline
class Completer(Protocol):
    """The agent only knows this. Gateway satisfies it."""
    def complete(self, req: LLMRequest) -> LLMResponse: ...


@dataclass(frozen=True)
class HealResult:
    fixed: bool
    code: str       # best version of the file
    attempts: int   # LLM calls made
    output: str     # last run output
    timeline: Timeline


def extract_code(text: str) -> str:
    m = re.search(r"```(?:python)?\s*\n(.*?)```", text, re.DOTALL)
    return (m.group(1) if m else text).strip() + "\n"


def _prompt(code: str, error: str, attempt: int) -> str:
    # 'attempt' makes each prompt unique, so the gateway cache never replays a bad answer
    return (f"(attempt {attempt}) This Python file crashes.\n\n"
            f"--- file ---\n{code}\n--- error ---\n{error}\n\n"
            "Return the full corrected file in ONE ```python block. No explanation.")


def heal(target: Path, completer: Completer, max_attempts: int = 3,
         timeout: float = 10.0) -> HealResult:
    code = target.read_text()
    timeline = Timeline(code)
    with tempfile.TemporaryDirectory() as d:
        work = Path(d) / target.name
        work.write_text(code)
        res = run_python(work, timeout)
        attempts = 0
        while not res.ok and attempts < max_attempts:
            attempts += 1
            reply = completer.complete(
                LLMRequest(_prompt(code, res.output, attempts), max_tokens=1000))
            new = extract_code(reply.text)
            try:
                compile(new, target.name, "exec")   # reject broken patches: keep old code
            except SyntaxError:
                continue
            code = new
            timeline.commit(code)        # <- new line
            work.write_text(code)
            res = run_python(work, timeout)
        return HealResult(res.ok, code, attempts, res.output, timeline)
