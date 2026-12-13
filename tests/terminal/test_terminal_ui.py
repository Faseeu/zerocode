import asyncio
from types import SimpleNamespace

from textual.widgets import Button, Input, RichLog, TextArea, TabbedContent

from zerocode.contracts.llm import LLMResponse
from zerocode.terminal_ui import ZeroCodeApp


def test_terminal_ui_saves_file_streams_output_and_creates_file(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    (tmp_path / "main.py").write_text("print('from terminal')\n")
    app = ZeroCodeApp(tmp_path)

    async def exercise():
        async with app.run_test(size=(150, 45)) as pilot:
            await pilot.pause()
            assert app.selected_file == "main.py"
            editor = app.query_one("#code-editor", TextArea)
            editor.load_text("print('saved from terminal')\n")
            await pilot.click("#save")
            assert (tmp_path / "main.py").read_text() == "print('saved from terminal')\n"

            await pilot.click("#run")
            await pilot.pause(0.5)
            output = "\n".join(str(line) for line in app.query_one("#output-log", RichLog).lines)
            assert "saved from terminal" in output
            assert app.query_one("#work-tabs", TabbedContent).active == "tab-output"

            app.query_one("#new-file-path", Input).value = "notes/new.txt"
            app.create_file()
            await pilot.pause()
            assert (tmp_path / "notes/new.txt").read_text() == ""
            assert app.selected_file == "notes/new.txt"

    asyncio.run(exercise())


def test_terminal_approval_confirms_and_continues(tmp_path, monkeypatch):
    content = "print('approved in terminal')\n"
    requirement = SimpleNamespace(
        tool_execution=SimpleNamespace(
            tool_name="write_file",
            tool_args={"path": "new.py", "content": content},
        ),
        confirmed=False,
    )

    class PendingRun:
        run_id = "run-1"
        is_paused = True
        content = "Waiting for approval"
        tools = []
        requirements = [requirement]

        @property
        def active_requirements(self):
            return [] if requirement.confirmed else [requirement]

    class FakeAgent:
        def continue_run(self, run_response, requirements):
            assert requirement.confirmed
            (tmp_path / "new.py").write_text(content)
            return SimpleNamespace(is_paused=False, content="File created.", tools=[], metrics=None)

    class FakeGateway:
        def complete(self, request, only=None):
            return LLMResponse("Waiting", "mock", 10, raw=PendingRun())

    monkeypatch.setattr("zerocode.terminal_ui.available_models", lambda: (SimpleNamespace(key="mock", label="Mock"),))
    monkeypatch.setattr(
        "zerocode.terminal_ui.build_gateway",
        lambda workspace: (FakeGateway(), {"mock": FakeAgent()}),
    )
    requirement.confirm = lambda: setattr(requirement, "confirmed", True)
    app = ZeroCodeApp(tmp_path)

    async def exercise():
        async with app.run_test(size=(150, 45)) as pilot:
            app.selected_provider = "mock"
            app._send_prompt("Create new.py")
            await pilot.pause(0.3)
            approve = app.query_one("#approve", Button)
            assert not approve.disabled
            await pilot.click("#approve")
            await pilot.pause(0.3)
            assert (tmp_path / "new.py").read_text() == content
            agent_log = "\n".join(str(line) for line in app.query_one("#agent-log", RichLog).lines)
            assert "File created." in agent_log
            assert app.pending_run is None

    asyncio.run(exercise())
