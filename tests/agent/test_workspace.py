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
