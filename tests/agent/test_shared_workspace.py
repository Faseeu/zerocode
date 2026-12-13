from zerocode.agent.workspace import Workspace, WorkspaceError


def test_search_is_case_insensitive_and_bounded(tmp_path):
    workspace = Workspace(tmp_path)
    workspace.write("example.txt", "Alpha\nbeta ALPHA\n")
    assert workspace.search("alpha") == ["example.txt:1: Alpha", "example.txt:2: beta ALPHA"]
    assert workspace.search("alpha", max_results=1) == ["example.txt:1: Alpha"]
    assert workspace.search("alpha", max_results=0) == []


def test_edit_is_unique_by_default_and_records_history(tmp_path):
    workspace = Workspace(tmp_path)
    workspace.write("example.txt", "before before")
    try:
        workspace.edit("example.txt", "before", "after")
    except WorkspaceError as exc:
        assert "2 matches" in str(exc)
    else:
        raise AssertionError("ambiguous edit should fail")

    assert workspace.edit("example.txt", "before", "after", replace_all=True) == 2
    assert workspace.read("example.txt") == "after after"
    assert workspace.undo("example.txt") == "example.txt"
    assert workspace.read("example.txt") == "before before"
    assert workspace.redo("example.txt") == "example.txt"
    assert workspace.read("example.txt") == "after after"
