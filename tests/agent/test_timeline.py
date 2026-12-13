import pytest

from zerocode.agent.timeline import Timeline


def test_timeline_undo_redo_and_new_commit_discards_redo_branch():
    timeline = Timeline("initial")
    timeline.commit("one")
    timeline.commit("two")
    assert timeline.undo() == "one"
    assert timeline.redo() == "two"
    assert timeline.undo() == "one"
    timeline.commit("branch")
    assert timeline.history() == ["initial", "one", "branch"]
    assert not timeline.can_redo()


def test_timeline_ignores_duplicate_snapshot_and_caps_history():
    timeline = Timeline("zero", max_snapshots=3)
    timeline.commit("zero")
    assert timeline.history() == ["zero"]
    for value in ("one", "two", "three"):
        timeline.commit(value)
    assert timeline.history() == ["one", "two", "three"]
    assert timeline.current_index == 2
    assert timeline.undo() == "two"
    assert timeline.redo() == "three"


def test_timeline_requires_room_for_initial_and_current_snapshot():
    with pytest.raises(ValueError):
        Timeline("initial", max_snapshots=1)
