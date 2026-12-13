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
    assert history == [None, "print('one')\n", "print('two')\n", "print('three')\n"]
    assert current_index == 2


def test_workspace_redo_without_next_snapshot_fails(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    workspace.write("main.py", "print('one')\n")

    with pytest.raises(WorkspaceError, match="nothing to redo"):
        workspace.redo("main.py")


def test_failed_nested_write_does_not_create_or_advance_timeline(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    workspace.write("file.txt", "parent is a file")

    with pytest.raises(WorkspaceError, match="could not write"):
        workspace.write("file.txt/child.txt", "unreachable")

    assert "file.txt/child.txt" not in workspace._timelines
    assert workspace.timeline_info("file.txt/child.txt") == ([None], 0)


def test_write_records_external_disk_change_before_next_snapshot(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    workspace.write("notes.txt", "A")
    (workspace.root / "notes.txt").write_text("external", encoding="utf-8")

    workspace.write("notes.txt", "B")
    workspace.undo("notes.txt")

    assert workspace.read("notes.txt") == "external"


def test_workspace_reads_and_writes_utf8(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    text = "café — 你好"
    workspace.write("unicode.txt", text)
    assert workspace.read("unicode.txt") == text


def test_undo_of_first_write_removes_new_file_and_redo_restores_it(tmp_path):
    workspace = Workspace(tmp_path / "workspace")
    workspace.write("new.txt", "created")

    workspace.undo("new.txt")
    assert not (workspace.root / "new.txt").exists()
    assert workspace.timeline_info("new.txt")[0] == [None, "created"]

    workspace.redo("new.txt")
    assert workspace.read("new.txt") == "created"
