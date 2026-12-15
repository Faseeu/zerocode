from io import StringIO
from types import SimpleNamespace

from rich.console import Console

from zerocode.contracts.llm import LLMResponse
from zerocode.terminal_ui import RichTerminal


def test_rich_terminal_file_commands_and_python_execution(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    output = StringIO()
    app = RichTerminal(tmp_path, console=Console(file=output, force_terminal=False))
    app.execute("/new main.py")
    (tmp_path / "main.py").write_text("print('from rich terminal')\n")
    app.execute("/files")
    app.execute("/run main.py")
    assert "main.py" in output.getvalue()
    assert "from rich terminal" in output.getvalue()
    assert "Process finished" in output.getvalue()


def test_rich_terminal_queues_and_runs_multiple_tasks_in_order(tmp_path, monkeypatch):
    class FakeGateway:
        provider_names = ("mock",)

        def __init__(self):
            self.prompts = []

        def complete(self, request, only=None):
            self.prompts.append(request.prompt)
            run = SimpleNamespace(tools=[])
            return LLMResponse(f"Done: {request.prompt}", "mock", 5, raw=run)

    gateway = FakeGateway()
    monkeypatch.setattr("zerocode.terminal_ui.available_models", lambda: (SimpleNamespace(key="mock", label="Mock"),))
    monkeypatch.setattr("zerocode.terminal_ui.build_gateway", lambda workspace: gateway)
    output = StringIO()
    app = RichTerminal(tmp_path, console=Console(file=output, force_terminal=False))

    app.execute("/task add first task")
    app.execute("/task add second task")
    app.execute("/tasks")
    app.execute("/task run")

    assert gateway.prompts == ["first task", "second task"]
    assert [task.status.value for task in app.tasks] == ["responded", "responded"]
    assert [task.result for task in app.tasks] == ["Done: first task", "Done: second task"]
    assert "Task 1/2" in output.getvalue()
    assert "Task 2/2" in output.getvalue()


def test_failed_task_and_unfinished_tasks_remain_retryable(tmp_path, monkeypatch):
    class FakeGateway:
        provider_names = ("mock",)
        calls = 0

        def complete(self, request, only=None):
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("temporary failure")
            return LLMResponse(f"Done: {request.prompt}", "mock", 5)

    gateway = FakeGateway()
    monkeypatch.setattr("zerocode.terminal_ui.available_models", lambda: (SimpleNamespace(key="mock", label="Mock"),))
    monkeypatch.setattr("zerocode.terminal_ui.build_gateway", lambda workspace: gateway)
    app = RichTerminal(tmp_path, console=Console(file=StringIO(), force_terminal=False))
    app.execute("/task add first")
    app.execute("/task add second")

    app.execute("/task run")
    assert [task.status.value for task in app.tasks] == ["failed", "queued"]
    assert app.tasks[0].error == "temporary failure"

    app.execute("/task run")
    assert [task.status.value for task in app.tasks] == ["responded", "responded"]
    assert gateway.calls == 3


def test_model_prompt_accepts_quit_command(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "zerocode.terminal_ui.available_models",
        lambda: (SimpleNamespace(key="mock", label="Mock"),),
    )
    app = RichTerminal(
        tmp_path,
        console=Console(file=StringIO(), force_terminal=False),
        input_fn=lambda _: "/quit",
    )

    assert app.execute("/model") is False


def test_selected_model_failure_falls_back_to_another_provider(tmp_path, monkeypatch):
    class FakeGateway:
        provider_names = ("selected", "backup")

        def complete(self, request, only=None, exclude=None):
            if only == "selected":
                raise RuntimeError("temporary 503")
            assert exclude == {"selected"}
            return LLMResponse("Answered by backup", "backup", 5)

    monkeypatch.setattr(
        "zerocode.terminal_ui.available_models",
        lambda: (
            SimpleNamespace(key="selected", label="Selected"),
            SimpleNamespace(key="backup", label="Backup"),
        ),
    )
    monkeypatch.setattr("zerocode.terminal_ui.build_gateway", lambda workspace: FakeGateway())
    output = StringIO()
    app = RichTerminal(tmp_path, console=Console(file=output, force_terminal=False))

    response = app.ask_agent("hello")

    assert response is not None and response.provider == "backup"
    assert "trying other configured models" in output.getvalue()


def test_run_file_handles_failed_runresult_without_returncode(tmp_path, monkeypatch):
    from zerocode.agent.sandbox import RunResult

    output = StringIO()
    app = RichTerminal(tmp_path, console=Console(file=output, force_terminal=False))
    (tmp_path / "broken.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
    monkeypatch.setattr(app.workspace, "run_python", lambda *args, **kwargs: RunResult(False, ""))

    app.run_file("broken.py")
    assert "Process failed." in output.getvalue()


def test_open_displays_rich_markup_characters_literally(tmp_path, monkeypatch):
    output = StringIO()
    app = RichTerminal(tmp_path, console=Console(file=output, force_terminal=False))
    (tmp_path / "literal.txt").write_text("do not parse [/], [red] or [bold]", encoding="utf-8")

    app.execute("/open literal.txt")

    rendered = output.getvalue()
    assert "[/]" in rendered
    assert "[red]" in rendered
    assert "[bold]" in rendered
