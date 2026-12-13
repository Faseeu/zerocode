from zerocode.agent.agent import create_agent, workspace_tools
from zerocode.agent.workspace import Workspace
from zerocode.model_config import MODEL_OPTIONS, available_models, default_model_key


def test_confirmed_agno_write_executes_and_is_recorded(tmp_path, monkeypatch):
    import json

    from agno.models.groq import Groq
    from agno.models.response import ModelResponse

    content = "print('approved')\n"
    responses = iter(
        [
            ModelResponse(tool_calls=[{
                "id": "write-approved", "type": "function",
                "function": {"name": "write_file", "arguments": json.dumps({"path": "approved.py", "content": content})},
            }]),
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
    builtin_functions = tools[0].functions
    custom_functions = {item.name: item for item in tools[1:]}
    assert set(builtin_functions) == {"read_file", "list_files", "search_content"}
    assert set(custom_functions) == {"write_file", "edit_file", "run_python", "undo_file"}
    assert tools[0].root == workspace.root
    assert all(item.requires_confirmation for item in tools[1:])
    content = "print('hello from agno tools')\n"
    assert "Wrote hello.py" in custom_functions["write_file"].entrypoint("hello.py", content)
    assert "Edited hello.py" in custom_functions["edit_file"].entrypoint("hello.py", "hello", "hi")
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
    assert "escapes the workspace" in custom_functions["write_file"].entrypoint("../outside.py", "print('no')")


def test_model_picker_only_shows_direct_free_providers_and_models(monkeypatch):
    for name in (
        "GROQ_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY",
        "NVIDIA_API_KEY",
        "COHERE_TRIAL_API_KEY", "ZAI_API_KEY", "SAMBANOVA_API_KEY", "FREEINFERENCE_API_KEY", "DEEPSEEK_API_KEY",
        "ZEROCODE_ALLOW_PAID_MODELS", "ZEROCODE_ALLOW_CUSTOM_OPENAI_ENDPOINT",
    ):
        monkeypatch.delenv(name, raising=False)
    assert available_models() == ()

    monkeypatch.setenv("GROQ_API_KEY", "groq-test")
    groq = available_models()
    assert {option.model_id for option in groq} == {
        "openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b",
    }
    assert default_model_key() == "groq-gpt-oss-120b"
    assert all(option.rpm_limit == 30 and option.rpd_limit == 1000 for option in groq)

    monkeypatch.setenv("GEMINI_API_KEY", "google-test")
    assert "gemini-3.8-flash" in {option.key for option in available_models()}
    monkeypatch.setenv("ZAI_API_KEY", "zai-test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-test")
    monkeypatch.setenv("NVIDIA_API_KEY", "nvidia-test")
    monkeypatch.setenv("COHERE_TRIAL_API_KEY", "cohere-trial-test")
    monkeypatch.setenv("OPENROUTER_API_KEY", "ignored; OpenRouter is unsupported")
    monkeypatch.setenv("OPENAI_API_KEY", "paid-key-must-stay-hidden")
    models = available_models()
    assert not any(option.key.startswith("openrouter") for option in models)
    assert not any(option.key.startswith("openai") for option in models)
    assert "zai-glm-4.7-flash" in {option.key for option in models}
    assert "deepseek-flash" in {option.key for option in models}
    assert "nvidia-glm-5-3-flash" in {option.key for option in models}
    assert "cohere-north-mini-code" in {option.key for option in models}
    assert not any(option.key.startswith("cloudflare-") for option in models)
    monkeypatch.setenv("FREEINFERENCE_API_KEY", "freeinference-test")
    models = available_models()
    assert "freeinference-glm-5-3-flash" in {option.key for option in models}
    assert "freeinference-deepseek-v4-flash" in {option.key for option in models}
    assert all(option.model_id != "glm-5.3-flash" for option in models if option.key.startswith("zai-"))
    assert len(MODEL_OPTIONS) == 29


def test_native_provider_models_construct_with_their_agno_adapters(monkeypatch):
    from zerocode.model_config import create_model

    for key, env in (
        ("gemini-3.8-flash", "GEMINI_API_KEY"),
        ("groq-gpt-oss-120b", "GROQ_API_KEY"),
        ("deepseek-flash", "DEEPSEEK_API_KEY"),
    ):
        monkeypatch.setenv(env, "test-key")
        model = create_model(key)
        assert model.id == next(option.model_id for option in MODEL_OPTIONS if option.key == key)


def test_agent_can_be_built_without_making_a_provider_call(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    agent = create_agent("groq-qwen", Workspace(tmp_path / "workspace"))
    assert agent.name == "ZeroCode"
    assert len(agent.tools) == 5
