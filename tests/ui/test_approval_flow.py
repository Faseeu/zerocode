import json
from pathlib import Path

from agno.models.groq import Groq
from agno.models.response import ModelResponse
from streamlit.testing.v1 import AppTest


def test_approve_button_writes_file_and_continues_run(tmp_path, monkeypatch):
    """Exercise the actual Streamlit approve click with a mocked model response."""
    output = "print('approved')\n"
    responses = iter(
        [
            ModelResponse(
                tool_calls=[
                    {
                        "id": "write-approved",
                        "type": "function",
                        "function": {
                            "name": "write_file",
                            "arguments": json.dumps({"path": "approved.py", "content": output}),
                        },
                    }
                ]
            ),
            ModelResponse(content="The file was created."),
        ]
    )
    monkeypatch.setattr(Groq, "invoke", lambda self, *args, **kwargs: next(responses))
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    monkeypatch.setenv("ZEROCODE_ALLOW_DIRECT_FREE_PROVIDERS", "1")
    monkeypatch.setenv("ZEROCODE_WORKSPACE", str(tmp_path / "workspace"))

    script = Path(__file__).resolve().parents[2] / "src/zerocode/ui/chat.py"
    app = AppTest.from_file(script, default_timeout=30).run()
    assert not app.exception

    app.chat_input[0].set_value("Create approved.py").run()
    assert not app.exception
    approve = next(button for button in app.button if button.label == "Approve")
    app.button(key=approve.key).click().run()

    assert not app.exception
    assert (tmp_path / "workspace" / "approved.py").read_text() == output
    assert app.session_state.pending_run is None
    assert app.session_state.messages[-1]["content"] == "The file was created."
