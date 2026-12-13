import asyncio
from types import SimpleNamespace

from textual.widgets import Input, RichLog, TextArea, TabbedContent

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


def test_terminal_agent_run_completes_without_approval(tmp_path, monkeypatch):
    class FakeGateway:
        def complete(self, request, only=None):
            completed = SimpleNamespace(
                is_paused=False,
                content="Finished without confirmation.",
                tools=[],
                metrics=None,
            )
            return LLMResponse("Finished", "mock", 10, raw=completed)

    monkeypatch.setattr("zerocode.terminal_ui.available_models", lambda: (SimpleNamespace(key="mock", label="Mock"),))
    monkeypatch.setattr(
        "zerocode.terminal_ui.build_gateway",
        lambda workspace: (FakeGateway(), {"mock": object()}),
    )
    app = ZeroCodeApp(tmp_path)

    async def exercise():
        async with app.run_test(size=(150, 45)) as pilot:
            app.selected_provider = "mock"
            app._send_prompt("Do the work")
            await pilot.pause(0.3)
            agent_log = "\n".join(str(line) for line in app.query_one("#agent-log", RichLog).lines)
            assert "Finished without confirmation." in agent_log
            assert app.pending_run is None
            assert not app.query_one("#approval-card").display

    asyncio.run(exercise())
