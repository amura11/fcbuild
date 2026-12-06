"""Pure-Python worker pieces, tested without FreeCAD."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from fcbuild.worker.params import LookupFailure, resolve_object
from fcbuild.worker.staging import StagedWrites


class FakeDocument:
    def __init__(self, *objects: tuple[str, str]) -> None:  # (Name, Label)
        self.Objects = [SimpleNamespace(Name=name, Label=label) for name, label in objects]

    def getObjectsByLabel(self, label: str) -> list[Any]:
        return [obj for obj in self.Objects if obj.Label == label]

    def getObject(self, name: str) -> Any:
        return next((obj for obj in self.Objects if obj.Name == name), None)


def test_label_matches_before_name() -> None:
    doc = FakeDocument(("Body", "Lid"), ("Lid", "Something"))
    assert resolve_object(doc, "Lid").Name == "Body"  # label 'Lid' wins over Name 'Lid'


def test_falls_back_to_internal_name() -> None:
    doc = FakeDocument(("Box", "Body"))
    assert resolve_object(doc, "Box").Label == "Body"


def test_ambiguous_label_is_an_error() -> None:
    doc = FakeDocument(("A", "Same"), ("B", "Same"))
    with pytest.raises(LookupFailure, match="ambiguous.*A, B"):
        resolve_object(doc, "Same")


def test_missing_object_suggests_closest() -> None:
    doc = FakeDocument(("Box", "Body"))
    with pytest.raises(LookupFailure, match="did you mean 'Body'"):
        resolve_object(doc, "Bdy")


def test_staged_writes_commit_moves_files_into_place(tmp_path: Path) -> None:
    final = tmp_path / "out" / "deep" / "a.step"
    with StagedWrites() as writes:
        staged = Path(writes.stage_path(str(final)))
        assert staged.name == "a.step" and staged.parent != final.parent
        staged.write_text("data")
        assert not final.exists()
        writes.commit()
    assert final.read_text() == "data"
    assert [path.name for path in final.parent.iterdir()] == ["a.step"]


def test_staged_writes_discard_leaves_nothing_behind(tmp_path: Path) -> None:
    with StagedWrites() as writes:
        Path(writes.stage_path(str(tmp_path / "new" / "sub" / "a.step"))).write_text("x")
        Path(writes.stage_path(str(tmp_path / "other" / "b.stl"))).write_text("y")
    assert list(tmp_path.iterdir()) == []  # staged files and the directories we created are gone


def test_staged_writes_discard_keeps_preexisting_files(tmp_path: Path) -> None:
    existing = tmp_path / "a.step"
    existing.write_text("old")
    with StagedWrites() as writes:
        Path(writes.stage_path(str(existing))).write_text("new")
    assert existing.read_text() == "old"
    assert [path.name for path in tmp_path.iterdir()] == ["a.step"]
