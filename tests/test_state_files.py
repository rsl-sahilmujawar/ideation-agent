"""Saved files: written in one step, private where they hold the user's words, and clear errors when damaged."""

import stat

import pytest

from ideation_agent.core import state as st
from ideation_agent.core.errors import StateError


def test_a_failed_write_keeps_the_old_file_and_leaves_nothing_behind(tmp_path, monkeypatch):
    path = tmp_path / "a.md"
    path.write_text("old", encoding="utf-8")

    def fail(self, target):
        raise OSError("disk full")

    monkeypatch.setattr(type(path), "replace", fail)
    with pytest.raises(OSError, match="disk full"):
        st.write_text_atomic(path, "new")
    assert path.read_text(encoding="utf-8") == "old"
    assert [p.name for p in tmp_path.iterdir()] == ["a.md"]


def test_a_symlinked_file_is_written_through(tmp_path):
    target = tmp_path / "real.md"
    target.write_text("old", encoding="utf-8")
    link = tmp_path / "link.md"
    link.symlink_to(target)
    st.write_text_atomic(link, "new")
    assert link.is_symlink()
    assert target.read_text(encoding="utf-8") == "new"


def test_progress_is_readable_by_the_owner_only(tmp_path):
    path = tmp_path / "s.json"
    st.save_state(path, {"a": 1})
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize("content", ["{not json", "[]", '"text"'])
def test_damaged_progress_raises_an_error_that_names_the_file(tmp_path, content):
    path = tmp_path / "s.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(StateError, match=r"s\.json"):
        st.load_state(path)


def test_missing_files_are_not_errors(tmp_path):
    assert st.load_state(tmp_path / "none.json") is None
    assert st.load_history(tmp_path / "none.json") == []
