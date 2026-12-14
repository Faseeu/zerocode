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
