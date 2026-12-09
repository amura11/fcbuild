"""verify --level deep: apply every variant, recompute and validate, write nothing."""

from __future__ import annotations

from pathlib import Path

import pytest

from fcbuild.cli import EXIT_FAILURE, EXIT_OK, main
from fcbuild.freecad_locator import FreeCADInstall

SAMPLE = Path(__file__).parent / "fixtures" / "sample.FCStd"


def config(width: str = "30", extra: str = "") -> str:
    return f"""
version: 1
builds:
  box:
    source: {SAMPLE}
    variants:
      small: {{Spreadsheet.Width: {width}}}
      large: {{Spreadsheet.Width: 80}}
    outputs: {{objects: [Body], formats: [step, stl]{extra}}}
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, freecad: FreeCADInstall) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_deep_catches_what_only_recomputing_reveals(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project / "fcbuild.yaml").write_text(config(width="0"))  # a legal value for the property
    assert main(["verify", "--level", "model"]) == EXIT_OK
    capsys.readouterr()
    assert main(["verify", "--level", "deep"]) == EXIT_FAILURE
    err = capsys.readouterr().err
    assert "builds.box.variants.small" in err and "recompute failed" in err
    assert "variants.large" not in err  # the healthy variant is not blamed
    assert not (project / "build").exists()  # a dry run writes nothing, not even directories


def test_deep_checks_expected_solid_counts(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project / "fcbuild.yaml").write_text(config(extra=", expect: {solids: 2}"))
    assert main(["verify", "--level", "deep"]) == EXIT_FAILURE
    assert "expected 2 solid(s), found 1" in capsys.readouterr().err


def test_deep_waits_for_model_level_errors_to_be_fixed(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project / "fcbuild.yaml").write_text(config().replace("Spreadsheet.Width: 30", "Spreadsheet.Widht: 30"))
    assert main(["verify", "--level", "deep"]) == EXIT_FAILURE
    err = capsys.readouterr().err
    assert "did you mean 'Width'" in err and "deep checks were skipped" in err


def test_deep_passes_a_good_config_and_counts_variants(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project / "fcbuild.yaml").write_text(config())
    assert main(["verify", "--level", "deep"]) == EXIT_OK
    assert "2 variant(s) recomputed and validated" in capsys.readouterr().out
