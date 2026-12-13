import pytest

from zerocode.agent.workspace import Workspace, WorkspaceError


def test_workspace_write_read_list_and_undo(tmp_path):
    workspace = Workspace(tmp_path / "workspace")

    assert workspace.list_files() == []
    assert workspace.write("nested/example.py", "print('first')\n") == "nested/example.py"
    assert workspace.read("nested/example.py") == "print('first')\n"
    assert workspace.list_files() == ["nested/example.py"]

    workspace.write("nested/example.py", "print('second')\n")
    workspace.undo("nested/example.py")
    assert workspace.read("nested/example.py") == "print('first')\n"


def test_workspace_rejects_paths_outside_root(tmp_path):
    workspace = Workspace(tmp_path / "workspace")

    with pytest.raises(WorkspaceError, match="escapes the workspace"):
        workspace.write("../outside.py", "print('no')")


def test_workspace_rejects_python_syntax_errors(tmp_path):
    workspace = Workspace(tmp_path / "workspace")

    with pytest.raises(WorkspaceError, match="syntax error"):
        workspace.write("broken.py", "def no():\n  return )\n")


def test_workspace_undo_without_prior_write_fails(tmp_path):
    workspace = Workspace(tmp_path / "workspace")

    with pytest.raises(WorkspaceError, match="nothing to undo"):
        workspace.undo("missing.py")


def test_workspace_redo_restores_next_snapshot(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    workspace.write("main.py", "print('first')\n")
    workspace.write("main.py", "print('second')\n")

    workspace.undo("main.py")
    workspace.redo("main.py")

    assert workspace.read("main.py") == "print('second')\n"


def test_timeline_info_reports_history_and_current_position(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    workspace.write("main.py", "print('one')\n")
    workspace.write("main.py", "print('two')\n")
    workspace.write("main.py", "print('three')\n")

    workspace.undo("main.py")

    history, current_index = workspace.timeline_info("main.py")
    assert history == ["", "print('one')\n", "print('two')\n", "print('three')\n"]
    assert current_index == 2


def test_workspace_redo_without_next_snapshot_fails(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    workspace.write("main.py", "print('one')\n")

    with pytest.raises(WorkspaceError, match="nothing to redo"):
        workspace.redo("main.py")
