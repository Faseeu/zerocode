from zerocode.agent.agent import create_agent, workspace_tools
from zerocode.agent.workspace import Workspace
from zerocode.model_config import available_models, default_model_key


def test_confirmed_agno_write_executes_and_is_recorded(tmp_path, monkeypatch):
    import json

    from agno.models.groq import Groq
    from agno.models.response import ModelResponse

    content = "print('approved')\n"
    responses = iter(
        [
            ModelResponse(
                tool_calls=[
                    {
                        "id": "write-approved",
                        "type": "function",
                        "function": {
                            "name": "write_file",
                            "arguments": json.dumps({"path": "approved.py", "content": content}),
                        },
                    }
                ]
            ),
            ModelResponse(content="Done."),
        ]
    )
    monkeypatch.setattr(Groq, "invoke", lambda self, *args, **kwargs: next(responses))
    monkeypatch.setenv("GROQ_API_KEY", "test-key")

    workspace = Workspace(tmp_path / "workspace")
    agent = create_agent("groq-qwen", workspace)
    paused = agent.run("Create approved.py")
    assert paused.is_paused
    assert len(paused.active_requirements) == 1
    paused.active_requirements[0].confirm()

    completed = agent.continue_run(run_response=paused)

    assert completed.content == "Done."
    assert workspace.read("approved.py") == content
    assert completed.tools[0].confirmed is True
    assert "Wrote approved.py" in completed.tools[0].result


def test_builtin_workspace_and_project_tools_keep_guarded_actions(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    tools = workspace_tools(workspace)
    builtin = tools[0]
    builtin_functions = builtin.functions
    custom_functions = {item.name: item for item in tools[1:]}

    assert set(builtin_functions) == {"read_file", "list_files", "search_content"}
    assert set(custom_functions) == {"write_file", "edit_file", "run_python", "undo_file"}
    assert builtin.root == workspace.root
    assert all(item.requires_confirmation for item in tools[1:])

    # Agno owns inspection; ZeroCode owns validated mutations and history.
    content = "print('hello from agno tools')\n"
    assert "Wrote hello.py" in custom_functions["write_file"].entrypoint(
        "hello.py", content
    )
    assert "Edited hello.py" in custom_functions["edit_file"].entrypoint(
        "hello.py", "hello", "hi"
    )
    assert workspace.read("hello.py") == "print('hi from agno tools')\n"
    assert "Restored hello.py" in custom_functions["undo_file"].entrypoint("hello.py")
    assert workspace.read("hello.py") == content
    assert "Restored hello.py" in custom_functions["undo_file"].entrypoint("hello.py")
    assert workspace.read("hello.py") == ""


def test_builtin_workspace_path_scope_and_custom_python_runner(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    tools = workspace_tools(workspace)
    builtin_functions = tools[0].functions
    custom_functions = {tool.name: tool for tool in tools[1:]}

    assert "escapes" in builtin_functions["read_file"].entrypoint("../outside.py").lower()
    assert "escapes the workspace" in custom_functions["run_python"].entrypoint("../outside.py")
    assert "escapes the workspace" in custom_functions["write_file"].entrypoint(
        "../outside.py", "print('no')"
    )


def test_model_picker_only_shows_providers_with_keys(monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert available_models() == ()

    monkeypatch.setenv("GROQ_API_KEY", "test-groq")
    assert [option.key for option in available_models()] == ["groq-qwen", "groq-gpt-oss"]
    assert default_model_key() == "groq-qwen"

    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    assert [option.key for option in available_models()] == [
        "groq-qwen", "groq-gpt-oss", "openai-mini"
    ]


def test_agent_can_be_built_without_making_a_provider_call(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    agent = create_agent("groq-qwen", Workspace(tmp_path / "workspace"))
    assert agent.name == "ZeroCode"
    assert len(agent.tools) == 5
