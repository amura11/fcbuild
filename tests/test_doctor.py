"""fcbuild doctor."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

import pytest

from fcbuild import runner
from fcbuild.cli import EXIT_FAILURE, EXIT_OK, main
from fcbuild.freecad_locator import FreeCADInstall


def test_doctor_proves_the_install_can_export(
    freecad: FreeCADInstall, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["doctor"]) == EXIT_OK
    out = capsys.readouterr().out
    assert f"freecad        {freecad.version}" in out
    for name in ("step", "iges", "brep", "stl", "3mf", "obj", "fcstd"):
        assert f"ok    export {name}" in out
    assert "everything fcbuild needs works" in out


def test_doctor_checks_the_pins_of_the_config_it_finds(
    freecad: FreeCADInstall, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "fcbuild.yaml").write_text(
        'version: 1\nrequires: {freecad: ">=99"}\n'
        "builds: {b: {source: m.FCStd, outputs: {objects: [X], formats: [step]}}}\n")
    assert main(["doctor"]) == EXIT_FAILURE
    assert "FAIL  requires" in capsys.readouterr().out


def test_doctor_without_freecad_fails_clearly(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["--freecad", str(tmp_path / "missing"), "doctor"]) == EXIT_FAILURE
    assert "FAIL  freecad" in capsys.readouterr().out


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="xvfb is a Linux matter")
def test_doctor_only_warns_when_the_gui_stage_is_unavailable(
    freecad: FreeCADInstall, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    real_which = shutil.which
    monkeypatch.setattr(runner.shutil, "which",
                        lambda name, *rest, **named: None if name == "xvfb-run" else real_which(name, *rest, **named))
    assert main(["doctor"]) == EXIT_OK  # headless builds do not need it
    assert "warn  gui stage" in capsys.readouterr().out
