"""Integration tests for the Phase 1 spike. Skipped when FreeCAD is not installed."""

from __future__ import annotations

import struct
from pathlib import Path

import pytest

from fcbuild.freecad_locator import FreeCADInstall, FreeCADNotFoundError, locate_freecad
from fcbuild.runner import run_job

SAMPLE = Path(__file__).parent / "fixtures" / "sample.FCStd"


@pytest.fixture(scope="session")
def freecad() -> FreeCADInstall:
    try:
        return locate_freecad()
    except FreeCADNotFoundError:
        pytest.skip("FreeCAD not installed")


def stl_x_extent(path: Path) -> float:
    """X extent of a binary STL (80-byte header, uint32 count, 50 bytes per triangle)."""
    data = path.read_bytes()
    (triangle_count,) = struct.unpack_from("<I", data, 80)
    xs: list[float] = []
    for index in range(triangle_count):
        floats = struct.unpack_from("<12f", data, 84 + index * 50)
        xs.extend(floats[3 + 0 : 12 : 3])  # skip normal; x of each of the 3 vertices
    return max(xs) - min(xs)


def make_job(out_dir: Path, width: str, target: str = "Body") -> dict[str, object]:
    return {
        "source": str(SAMPLE),
        "params": {"Spreadsheet.Width": width},
        "exports": [
            {"object": target, "format": fmt, "path": str(out_dir / f"{target}.{fmt}")}
            for fmt in ("step", "stl")
        ],
    }


def test_override_changes_geometry(freecad: FreeCADInstall, tmp_path: Path) -> None:
    outcome = run_job(freecad, make_job(tmp_path, "80"))
    assert outcome.ok, outcome.error
    assert (tmp_path / "Body.step").stat().st_size > 0
    assert stl_x_extent(tmp_path / "Body.stl") == pytest.approx(80.0)


def test_unknown_alias_fails_and_writes_nothing(freecad: FreeCADInstall, tmp_path: Path) -> None:
    job = make_job(tmp_path, "80")
    job["params"] = {"Spreadsheet.Nope": "1"}
    outcome = run_job(freecad, job)
    assert not outcome.ok
    assert "alias not found" in (outcome.error or "")
    assert list(tmp_path.iterdir()) == []


def test_unknown_object_fails(freecad: FreeCADInstall, tmp_path: Path) -> None:
    outcome = run_job(freecad, make_job(tmp_path, "80", target="Missing"))
    assert not outcome.ok


def test_worker_crash_is_contained(freecad: FreeCADInstall, tmp_path: Path) -> None:
    job = make_job(tmp_path, "80")
    job["source"] = str(tmp_path / "garbage.FCStd")
    (tmp_path / "garbage.FCStd").write_bytes(b"not a zip")
    outcome = run_job(freecad, job)
    assert not outcome.ok
