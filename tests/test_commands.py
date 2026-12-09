"""CLI end to end: the real commands against real FreeCAD. Skipped without FreeCAD."""

from __future__ import annotations

import json
import shutil
import textwrap
from pathlib import Path

import pytest

from fcbuild.cli import EXIT_FAILURE, EXIT_OK, EXIT_USAGE, main
from fcbuild.freecad_locator import FreeCADInstall

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE = FIXTURES / "sample.FCStd"

GOOD = f"""
version: 1
builds:
  box:
    source: {SAMPLE}
    variants:
      small: {{Spreadsheet.Width: 30}}
      large: {{Spreadsheet.Width: 80}}
    outputs: {{objects: [Body], formats: [step, stl]}}
  lid:
    source: {SAMPLE}
    outputs: {{objects: [Lid], formats: [stl]}}
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, freecad: FreeCADInstall) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "fcbuild.yaml").write_text(GOOD)
    return tmp_path


def manifest(project: Path) -> dict[str, dict[str, dict]]:  # type: ignore[type-arg]
    return json.loads((project / "build" / "manifest.json").read_text())["builds"]  # type: ignore[no-any-return]


def test_build_writes_outputs_and_manifest(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["build"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "ok    box:small  (2 file(s))" in out and "3 built, 0 failed" in out
    assert (project / "build/box/large/Body.step").stat().st_size > 0
    assert (project / "build/lid/default/Lid.stl").stat().st_size > 0
    assert sorted(manifest(project)) == ["box", "lid"]
    assert sorted(manifest(project)["box"]) == ["large", "small"]


def test_build_one_variant_only_builds_and_records_that_one(project: Path) -> None:
    assert main(["build", "box:small"]) == EXIT_OK
    assert (project / "build/box/small").is_dir()
    assert not (project / "build/box/large").exists()
    assert not (project / "build/lid").exists()
    assert list(manifest(project)) == ["box"] and list(manifest(project)["box"]) == ["small"]
    assert main(["build", "lid"]) == EXIT_OK  # a later partial build keeps earlier entries
    assert sorted(manifest(project)) == ["box", "lid"]


TIMESTAMPED_FORMATS = {"step", "iges", "3mf", "fcstd"}  # these embed the time they were written


def test_rebuild_manifest_is_stable_apart_from_timestamped_formats(project: Path) -> None:
    assert main(["build"]) == EXIT_OK
    first = manifest(project)
    assert main(["build"]) == EXIT_OK
    second = manifest(project)

    def comparable(builds: dict[str, dict[str, dict]]) -> dict[str, dict[str, dict]]:  # type: ignore[type-arg]
        text = json.dumps(builds)
        copy = json.loads(text)
        for variants in copy.values():
            for entry in variants.values():
                for output in entry["outputs"]:
                    if output["format"] in TIMESTAMPED_FORMATS:
                        output["sha256"] = output["bytes"] = None
        return copy  # type: ignore[no-any-return]

    assert comparable(first) == comparable(second)
    stl = [o for e in first["box"]["small"]["outputs"] for o in [e] if o["format"] == "stl"]
    assert stl[0]["sha256"] == next(
        o["sha256"] for o in second["box"]["small"]["outputs"] if o["format"] == "stl")


def test_failed_variant_exits_1_but_other_variants_build(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project / "fcbuild.yaml").write_text(GOOD.replace("small: {Spreadsheet.Width: 30}",
                                                       "small: {Spreadsheet.Width: 0}"))
    assert main(["build", "box"]) == EXIT_FAILURE
    out = capsys.readouterr().out
    assert "FAIL  box:small" in out and "recompute failed" in out and "ok    box:large" in out
    assert not (project / "build/box/small").exists()
    assert list(manifest(project)["box"]) == ["large"]  # only what actually built is recorded


def test_model_errors_abort_the_build_before_anything_runs(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project / "fcbuild.yaml").write_text(GOOD.replace("Spreadsheet.Width: 80", "Spreadsheet.Widht: 80"))
    assert main(["build"]) == EXIT_FAILURE
    err = capsys.readouterr().err
    assert "did you mean 'Width'" in err and "nothing was built" in err
    assert not (project / "build").exists()


def test_build_only_verifies_what_it_builds(project: Path) -> None:
    (project / "fcbuild.yaml").write_text(GOOD.replace("Spreadsheet.Width: 80", "Spreadsheet.Widht: 80"))
    assert main(["build", "lid"]) == EXIT_OK  # the broken variant belongs to another build


def test_build_unknown_target_is_a_usage_error(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["build", "boxx"]) == EXIT_USAGE
    assert "did you mean 'box'" in capsys.readouterr().err


def test_build_with_path_collision_is_a_usage_error(project: Path) -> None:
    (project / "fcbuild.yaml").write_text(GOOD.replace("outputs: {objects: [Body], formats: [step, stl]}",
                                                       "outputs: {objects: [Body], formats: [step], output_dir: x}"))
    assert main(["build"]) == EXIT_USAGE


def test_unusable_freecad_flag_is_a_usage_error(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--freecad", str(project / "nope"), "build"]) == EXIT_USAGE
    assert "--freecad points to" in capsys.readouterr().err
    assert not (project / "build").exists()


def test_verify_model_level(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["verify"]) == EXIT_OK
    assert "config OK (model level" in capsys.readouterr().out


def test_verify_reports_every_problem_and_exits_1(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project / "fcbuild.yaml").write_text(textwrap.dedent(f"""
        version: 1
        builds:
          a:
            source: {SAMPLE}
            variants: {{v: {{Spreadsheet.Widht: 1, Nope.X: 2}}}}
            outputs: {{objects: [Lidd], formats: [step]}}
    """))
    assert main(["verify"]) == EXIT_FAILURE
    err = capsys.readouterr().err
    assert err.count("error:") >= 3 and "verify failed: 3 error(s)" in err


def test_verify_schema_level_does_not_need_freecad(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", "")
    monkeypatch.setenv("FCBUILD_FREECAD", "")
    (tmp_path / "fcbuild.yaml").write_text(GOOD)
    assert main(["verify", "--level", "schema"]) == EXIT_OK


def test_verify_deep_level(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["verify", "--level", "deep"]) == EXIT_OK
    assert "deep level" in capsys.readouterr().out and not (project / "build").exists()


def test_inspect_lists_the_names_the_config_uses(
    freecad: FreeCADInstall, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["inspect", str(SAMPLE)]) == EXIT_OK
    out = capsys.readouterr().out
    for expected in ("Body", "Lid", "Spreadsheet.Width", "Spreadsheet.Double", "formula",
                     "Params.WallThickness", "Length", "Params.Count", "Integer", "--all"):
        assert expected in out
    assert "Body.Length" not in out  # only with --all


def test_inspect_all_shows_other_properties_and_bindings(
    freecad: FreeCADInstall, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["inspect", str(SAMPLE), "--all"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "Body.Width" in out and "[bound: Spreadsheet.Width]" in out


def test_inspect_flags_a_document_needing_recompute(
    freecad: FreeCADInstall, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["inspect", str(FIXTURES / "stale.FCStd")]) == EXIT_OK
    assert "[needs recompute]" in capsys.readouterr().out


def test_inspect_errors(
    freecad: FreeCADInstall, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["inspect", str(tmp_path / "missing.FCStd")]) == EXIT_USAGE
    broken = tmp_path / "broken.FCStd"
    shutil.copy(SAMPLE, broken)
    broken.write_bytes(b"garbage")
    assert main(["inspect", str(broken)]) == EXIT_FAILURE
    assert "cannot inspect" in capsys.readouterr().err
