from zerocode.agent.agent import create_agent, workspace_tools
from zerocode.agent.workspace import Workspace
from zerocode.model_config import MODEL_OPTIONS, available_models, default_model_key


def test_agent_executes_workspace_mutations_without_confirmation(tmp_path, monkeypatch):
    import json

    from agno.models.groq import Groq
    from agno.models.response import ModelResponse

    content = "print('autonomous')\n"
    responses = iter([
        ModelResponse(tool_calls=[{
            "id": "write-direct", "type": "function",
            "function": {"name": "write_file", "arguments": json.dumps({"path": "created.py", "content": content})},
        }]),
        ModelResponse(content="Created it."),
    ])
    monkeypatch.setattr(Groq, "invoke", lambda self, *args, **kwargs: next(responses))
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    workspace = Workspace(tmp_path / "workspace")
    agent = create_agent("groq-qwen", workspace)
    result = agent.run("Create created.py")
    assert not result.is_paused
    assert workspace.read("created.py") == content
    assert result.content == "Created it."


def test_agent_tools_delegate_workspace_operations(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    tools = {item.name: item for item in workspace_tools(workspace)}
    assert set(tools) == {
        "read_file", "list_files", "search_content", "write_file",
        "edit_file", "run_python", "undo_file",
    }
    assert tools["list_files"].entrypoint() == "Workspace is empty."
    assert tools["list_files"].entrypoint("") == "Workspace is empty."
    assert "omit the path" in tools["list_files"].entrypoint("workspace")

    content = "print('hello from shared workspace')\n"
    assert "Wrote hello.py" in tools["write_file"].entrypoint("hello.py", content)
    assert "hello.py" in tools["list_files"].entrypoint()
    assert "hello from shared workspace" in tools["read_file"].entrypoint("hello.py")
    assert "hello.py:1" in tools["search_content"].entrypoint("shared workspace")
    assert "Edited hello.py" in tools["edit_file"].entrypoint("hello.py", "hello", "hi")
    assert workspace.read("hello.py") == "print('hi from shared workspace')\n"
    assert "Restored hello.py" in tools["undo_file"].entrypoint("hello.py")
    assert workspace.read("hello.py") == content


def test_agent_workspace_tools_keep_path_boundary(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    tools = {item.name: item for item in workspace_tools(workspace)}
    assert "escapes the workspace" in tools["read_file"].entrypoint("../outside.py")
    assert "escapes the workspace" in tools["write_file"].entrypoint("../outside.py", "print('no')")
    assert "escapes the workspace" in tools["run_python"].entrypoint("../outside.py")


def test_model_picker_only_shows_direct_free_providers_and_models(monkeypatch):
    for name in (
        "GROQ_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY", "OPENROUTER_API_KEY",
        "NVIDIA_API_KEY",
        "COHERE_TRIAL_API_KEY", "ZAI_API_KEY", "SAMBANOVA_API_KEY", "FREEINFERENCE_API_KEY", "DEEPSEEK_API_KEY",
        "ZEROCODE_ALLOW_PAID_MODELS",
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
    gemini_keys = {option.key for option in available_models()}
    assert {
        "gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.6-flash",
        "gemini-3.5-flash-lite", "gemini-3.1-flash-lite",
    } <= gemini_keys
    monkeypatch.setenv("ZAI_API_KEY", "zai-test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "deepseek-test")
    assert "deepseek-flash" not in {option.key for option in available_models()}
    monkeypatch.setenv("ZEROCODE_ALLOW_PAID_MODELS", "1")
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
    assert len(MODEL_OPTIONS) == 33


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
    assert agent.tool_call_limit == 15
    assert len(agent.tools) == 7


def test_provider_setup_message_lists_all_key_choices_and_paid_opt_in():
    from zerocode.model_config import provider_setup_message

    message = provider_setup_message()
    assert "GROQ_API_KEY" in message
    assert "GEMINI_API_KEY" in message
    assert "DEEPSEEK_API_KEY" in message
    assert "OPENAI_API_KEY" in message
    assert "ZEROCODE_ALLOW_PAID_MODELS=1" in message
