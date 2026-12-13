from pathlib import Path

from streamlit.testing.v1 import AppTest


def _app_script() -> Path:
    return Path(__file__).resolve().parents[2] / "src/zerocode/ui/chat.py"


def test_external_file_change_does_not_overwrite_unsaved_editor_text(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    file_path = workspace / "notes.txt"
    file_path.write_text("original", encoding="utf-8")
    monkeypatch.setenv("ZEROCODE_WORKSPACE", str(workspace))

    app = AppTest.from_file(_app_script(), default_timeout=30).run()
    editor_key = "workspace_editor:notes.txt"
    app.text_area(key=editor_key).set_value("unsaved edit").run()
    file_path.write_text("external update", encoding="utf-8")

    app.run()

    assert app.session_state[editor_key] == "unsaved edit"
    assert any("changed on disk" in warning.value for warning in app.warning)
    reload_button = next(button for button in app.button if button.label == "Reload from disk")
    reload_button.click().run()
    assert app.session_state[editor_key] == "external update"


def test_streamlit_catches_workspace_run_errors(tmp_path, monkeypatch):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "script.py").write_text("print('ok')\n", encoding="utf-8")
    monkeypatch.setenv("ZEROCODE_WORKSPACE", str(workspace))

    from zerocode.agent.workspace import WorkspaceError

    monkeypatch.setattr(
        "zerocode.agent.workspace.Workspace.run_python",
        lambda *args, **kwargs: (_ for _ in ()).throw(WorkspaceError("cannot run")),
    )
    app = AppTest.from_file(_app_script(), default_timeout=30).run()
    run_button = next(button for button in app.button if button.label == "▶ Run Python")
    run_button.click().run()

    assert any("cannot run" in error.value for error in app.error)
