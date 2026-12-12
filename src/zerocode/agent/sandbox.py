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
