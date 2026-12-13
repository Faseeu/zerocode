import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


@dataclass(frozen=True)
class RunResult:
    ok: bool
    output: str          # stdout + stderr, tail only
    timed_out: bool = False


def run_python(
    script: Path,
    timeout: float = 10.0,
    on_output: Callable[[str], None] | None = None,
) -> RunResult:
    """Run a script with a timeout; optionally deliver each output line as it arrives.

    This is NOT a security sandbox: only run code you trust.
    """
    if on_output is None:
        try:
            p = subprocess.run(
                [sys.executable, str(script)],
                cwd=script.parent,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return RunResult(False, f"timed out after {timeout}s", True)
        return RunResult(p.returncode == 0, (p.stdout + p.stderr)[-3000:])

    process = subprocess.Popen(
        [sys.executable, "-u", str(script)],
        cwd=script.parent,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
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

    result_text = "".join(output)[-3000:]
    if timed_out:
        result_text += f"\ntimed out after {timeout}s"
    return RunResult(process.returncode == 0 and not timed_out, result_text, timed_out)
