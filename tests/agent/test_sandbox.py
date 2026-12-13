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
