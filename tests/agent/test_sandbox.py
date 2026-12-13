import threading
import time

from zerocode.agent.sandbox import run_python


def test_streaming_runner_reports_output_before_process_exits(tmp_path):
    script = tmp_path / "stream.py"
    script.write_text("import time\nprint('first')\ntime.sleep(1)\nprint('second')\n")
    received = []
    first_line = threading.Event()
    result_box = []

    def collect(line):
        received.append(line)
        if line == "first":
            first_line.set()

    worker = threading.Thread(
        target=lambda: result_box.append(run_python(script, on_output=collect)),
        daemon=True,
    )
    started = time.monotonic()
    worker.start()
    assert first_line.wait(timeout=0.7)
    assert time.monotonic() - started < 0.9
    worker.join(timeout=2)

    result = result_box[0]
    assert result.ok
    assert not result.timed_out
    assert received == ["first", "second"]
    assert "first\nsecond" in result.output


def test_streaming_runner_preserves_output_and_timeout(tmp_path):
    script = tmp_path / "slow.py"
    script.write_text("import time\nprint('started', flush=True)\ntime.sleep(2)\n")
    received = []

    result = run_python(script, timeout=0.2, on_output=received.append)

    assert not result.ok
    assert result.timed_out
    assert received == ["started"]
    assert "timed out" in result.output


def test_child_has_no_parent_api_keys_and_stdin_is_closed(tmp_path, monkeypatch):
    script = tmp_path / "environment.py"
    script.write_text(
        "import os\n"
        "print(os.environ.get('GROQ_API_KEY'))\n"
        "try: input()\n"
        "except EOFError: print('stdin closed')\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("GROQ_API_KEY", "secret-parent-key")

    result = run_python(script)

    assert result.ok
    assert result.output.splitlines() == ["None", "stdin closed"]


def test_non_streaming_timeout_keeps_partial_output(tmp_path):
    script = tmp_path / "timeout.py"
    script.write_text("import time\nprint('before timeout', flush=True)\ntime.sleep(2)\n", encoding="utf-8")

    result = run_python(script, timeout=0.2)

    assert result.timed_out
    assert "before timeout" in result.output
