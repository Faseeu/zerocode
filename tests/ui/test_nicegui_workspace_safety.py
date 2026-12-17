import asyncio
import json
import os
from types import SimpleNamespace

from nicegui.testing.user_simulation import user_simulation

from zerocode.agent.workspace import WorkspaceError
from zerocode.contracts.llm import LLMResponse
from zerocode.ui.nicegui_app import RUNTIMES, ZeroCodeUi


def run_ui(scenario, workspace):
    RUNTIMES.clear()
    os.environ["ZEROCODE_WORKSPACE"] = str(workspace)
    try:
        asyncio.run(scenario())
    finally:
        RUNTIMES.clear()


def test_external_file_change_does_not_overwrite_unsaved_editor_text(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    notes = workspace / "notes.txt"
    notes.write_text("original", encoding="utf-8")

    async def scenario():
        async with user_simulation(root=ZeroCodeUi) as user:
            await user.open("/")
            editor = next(iter(user.find(marker="editor").elements))
            assert editor.value == "original"
            editor.value = "unsaved edit"
            notes.write_text("external update", encoding="utf-8")
            await user.should_see("changed on disk", retries=20)
            assert next(iter(user.find(marker="editor").elements)).value == "unsaved edit"
            user.find(marker="reload-from-disk").click()
            await user.should_not_see("changed on disk", retries=20)
            assert next(iter(user.find(marker="editor").elements)).value == "external update"

    run_ui(scenario, workspace)


def test_editor_save_writes_workspace_file(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    notes = workspace / "notes.txt"
    notes.write_text("original", encoding="utf-8")

    async def scenario():
        async with user_simulation(root=ZeroCodeUi) as user:
            await user.open("/")
            editor = next(iter(user.find(marker="editor").elements))
            editor.value = "saved from editor"
            await asyncio.sleep(0.05)
            user.find(marker="save-file").click()
            await asyncio.sleep(0.05)
            assert notes.read_text(encoding="utf-8") == "saved from editor"
            assert "Saved notes.txt" in user.notify.messages

    run_ui(scenario, workspace)


def test_ui_catches_workspace_run_errors(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "script.py").write_text("print('ok')\n", encoding="utf-8")
    monkeypatch.setattr(
        "zerocode.agent.workspace.Workspace.run_python",
        lambda *args, **kwargs: (_ for _ in ()).throw(WorkspaceError("cannot run")),
    )

    async def scenario():
        async with user_simulation(root=ZeroCodeUi) as user:
            await user.open("/")
            await user.should_see("script.py")
            user.find(marker="run-selected-file").click()
            await user.should_see("cannot run", retries=20)

    run_ui(scenario, workspace)


def test_agent_prompt_uses_gateway_and_writes_workspace_file(tmp_path, monkeypatch):
    from agno.models.groq import Groq
    from agno.models.response import ModelResponse

    output = "print('written autonomously')\n"
    responses = iter(
        [
            ModelResponse(
                tool_calls=[
                    {
                        "id": "write-direct",
                        "type": "function",
                        "function": {
                            "name": "write_file",
                            "arguments": json.dumps({"path": "created.py", "content": output}),
                        },
                    }
                ]
            ),
            ModelResponse(content="The file was created."),
        ]
    )
    monkeypatch.setattr(Groq, "invoke", lambda self, *args, **kwargs: next(responses))
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    workspace = tmp_path / "workspace"

    async def scenario():
        async with user_simulation(root=ZeroCodeUi) as user:
            await user.open("/")
            prompt = next(iter(user.find(marker="prompt-input").elements))
            prompt.value = "Create created.py"
            user.find(marker="send-prompt").click()
            await user.should_see("The file was created.", retries=20)
            assert (workspace / "created.py").read_text(encoding="utf-8") == output
            await user.should_not_see("Approve")

    run_ui(scenario, workspace)


def test_model_selector_and_clear_chat(tmp_path, monkeypatch):
    class FakeGateway:
        provider_names = ["mock"]
        skipped_models = []

        def __init__(self):
            self.calls = []

        def complete(self, request, only=None):
            self.calls.append((request.prompt, only))
            run = SimpleNamespace(content="Done.", tools=[])
            return LLMResponse("Done.", "mock", 9, raw=run)

        def stats(self):
            return {
                "events": {},
                "cache": {"hits": 0, "misses": 0},
                "providers": {"mock": {"headroom": 1.0}},
            }

    gateway = FakeGateway()
    models = (SimpleNamespace(key="mock", label="Mock"),)
    monkeypatch.setattr("zerocode.ui.nicegui_app.available_models", lambda: models)
    monkeypatch.setattr("zerocode.ui.nicegui_app.build_gateway", lambda workspace: gateway)
    monkeypatch.setattr("zerocode.ui.nicegui_app.default_model_key", lambda options: "mock")
    workspace = tmp_path / "workspace"

    async def scenario():
        async with user_simulation(root=ZeroCodeUi) as user:
            await user.open("/")
            await user.should_see("Mock")
            prompt = next(iter(user.find(marker="prompt-input").elements))
            prompt.value = "Say done"
            user.find(marker="send-prompt").click()
            await user.should_see("Done.", retries=20)
            assert gateway.calls and gateway.calls[0][1] == "mock"
            await user.should_see("served by mock")
            user.find(marker="clear-chat").click()
            await user.should_see("Describe a change, ask a question, or request a test run.", retries=20)

    run_ui(scenario, workspace)


def test_create_file_diff_run_and_timeline_undo_redo(tmp_path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    async def scenario():
        async with user_simulation(root=ZeroCodeUi) as user:
            await user.open("/")
            await user.should_see("No workspace files yet.")
            path_input = next(iter(user.find(marker="new-file-path").elements))
            path_input.value = "hello.py"
            content_input = next(iter(user.find(marker="new-file-content").elements))
            content_input.value = "print('hi there')\n"
            user.find(marker="create-file").click()
            await user.should_see("hello.py", retries=20)
            assert (workspace / "hello.py").read_text(encoding="utf-8") == "print('hi there')\n"
            await user.should_see("hi there")

            user.find("Output").click()
            await user.should_see("Run selected file")
            user.find(marker="run-selected-file").click()
            await user.should_see("Process finished successfully", retries=20)
            await user.should_see("hi there", retries=10)

            user.find("Editor").click()
            editor = next(iter(user.find(marker="editor").elements))
            editor.value = "print('changed')\n"
            await asyncio.sleep(0.05)
            user.find("Diff").click()
            await user.should_see("+print('changed')", retries=20)
            assert not next(iter(user.find(marker="run-selected-file").elements)).enabled

            user.find("Editor").click()
            user.find(marker="save-file").click()
            await asyncio.sleep(0.05)
            assert (workspace / "hello.py").read_text(encoding="utf-8") == "print('changed')\n"
            user.find("Timeline").click()
            await user.should_see("Undo")
            user.find(marker="undo-file").click()
            await asyncio.sleep(0.05)
            assert (workspace / "hello.py").read_text(encoding="utf-8") == "print('hi there')\n"
            user.find(marker="redo-file").click()
            await asyncio.sleep(0.05)
            assert (workspace / "hello.py").read_text(encoding="utf-8") == "print('changed')\n"

    run_ui(scenario, workspace)


def test_enter_key_sends_prompt(tmp_path, monkeypatch):
    class FakeGateway:
        provider_names = ["mock"]
        skipped_models = []

        def complete(self, request, only=None):
            run = SimpleNamespace(content="Enter worked.", tools=[])
            return LLMResponse("Enter worked.", "mock", 3, raw=run)

        def stats(self):
            return {
                "events": {},
                "cache": {"hits": 0, "misses": 0},
                "providers": {"mock": {"headroom": 1.0}},
            }

    models = (SimpleNamespace(key="mock", label="Mock"),)
    monkeypatch.setattr("zerocode.ui.nicegui_app.available_models", lambda: models)
    monkeypatch.setattr("zerocode.ui.nicegui_app.build_gateway", lambda workspace: FakeGateway())
    monkeypatch.setattr("zerocode.ui.nicegui_app.default_model_key", lambda options: "mock")
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    async def scenario():
        async with user_simulation(root=ZeroCodeUi) as user:
            await user.open("/")
            prompt = next(iter(user.find(marker="prompt-input").elements))
            prompt.value = "hello"
            user.find(marker="prompt-input").trigger("keydown.enter")
            await user.should_see("Enter worked.", retries=20)

    run_ui(scenario, workspace)


def test_repeated_question_is_served_from_gateway_cache(tmp_path, monkeypatch):
    from zerocode.adapters.chaos_mock import ChaosMockProvider
    from zerocode.gateway.gateway import Gateway
    from zerocode.gateway.quota_tracker import ProviderQuotaConfig

    provider = ChaosMockProvider("mock")
    gateway = Gateway(
        [provider],
        {"mock": ProviderQuotaConfig(rpm_limit=100, tpm_limit=100_000)},
    )
    models = (SimpleNamespace(key="mock", label="Mock"),)
    monkeypatch.setattr("zerocode.ui.nicegui_app.available_models", lambda: models)
    monkeypatch.setattr("zerocode.ui.nicegui_app.build_gateway", lambda workspace: gateway)
    monkeypatch.setattr("zerocode.ui.nicegui_app.default_model_key", lambda options: "mock")
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    async def scenario():
        async with user_simulation(root=ZeroCodeUi) as user:
            await user.open("/")
            prompt = next(iter(user.find(marker="prompt-input").elements))
            prompt.value = "hi"
            user.find(marker="send-prompt").click()
            await user.should_see("mock answer from mock", retries=20)
            await user.should_see("cache hit: no", retries=20)
            assert provider.calls == 1

            prompt = next(iter(user.find(marker="prompt-input").elements))
            prompt.value = "hi"
            user.find(marker="send-prompt").click()
            await user.should_see("cache hit: yes", retries=20)
            assert provider.calls == 1

    run_ui(scenario, workspace)
