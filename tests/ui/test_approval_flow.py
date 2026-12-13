import json
from pathlib import Path

from agno.models.groq import Groq
from agno.models.response import ModelResponse
from streamlit.testing.v1 import AppTest


def test_agent_writes_file_without_approval_prompt(tmp_path, monkeypatch):
    """Workspace tool calls execute immediately; the UI never pauses for approval."""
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
    monkeypatch.setenv("ZEROCODE_WORKSPACE", str(tmp_path / "workspace"))

    script = Path(__file__).resolve().parents[2] / "src/zerocode/ui/chat.py"
    app = AppTest.from_file(script, default_timeout=30).run()
    assert not app.exception

    app.chat_input[0].set_value("Create created.py").run()
    assert not app.exception
    assert (tmp_path / "workspace" / "created.py").read_text() == output
    assert app.session_state.pending_run is None
    assert app.session_state.messages[-1]["content"] == "The file was created."
    assert not any(button.label == "Approve" for button in app.button)
