"""Model-level verify against real documents. Skipped when FreeCAD is not installed."""

from __future__ import annotations

import hashlib
import textwrap
from pathlib import Path

import pytest

from fcbuild.config import load_config
from fcbuild.freecad_locator import FreeCADInstall
from fcbuild.problems import ConfigProblem
from fcbuild.verify import _checks_for, verify_models

FIXTURES = Path(__file__).parent / "fixtures"
SAMPLE = FIXTURES / "sample.FCStd"
STALE = FIXTURES / "stale.FCStd"


def verify(
    freecad: FreeCADInstall, tmp_path: Path, builds: str, selector: str | None = None
) -> list[ConfigProblem]:
    path = tmp_path / "fcbuild.yaml"
    path.write_text("version: 1\nbuilds:\n" + textwrap.indent(textwrap.dedent(builds), "  "))
    return verify_models(freecad, load_config(path), selector)


def messages(problems: list[ConfigProblem]) -> list[str]:
    return [f"{p.severity} {p.location}: {p.message}" for p in problems]


def test_valid_config_has_no_problems(freecad: FreeCADInstall, tmp_path: Path) -> None:
    problems = verify(freecad, tmp_path, f"""
        part:
          source: {SAMPLE}
          variants: {{v: {{Spreadsheet.Width: "80 mm", Params.WallThickness: 3, Params.Count: 2}}}}
          outputs: {{objects: [Body, Lid], formats: [step, fcstd]}}
    """)
    assert problems == []


def test_verify_does_not_modify_the_source(freecad: FreeCADInstall, tmp_path: Path) -> None:
    before = hashlib.sha256(SAMPLE.read_bytes()).hexdigest()
    verify(freecad, tmp_path, f"""
        part:
          source: {SAMPLE}
          variants: {{v: {{Spreadsheet.Width: 80, Params.WallThickness: 9}}}}
          outputs: {{objects: [Body], formats: [step]}}
    """)
    assert hashlib.sha256(SAMPLE.read_bytes()).hexdigest() == before
    assert list(FIXTURES.glob("*.FCBak")) == []


@pytest.mark.parametrize("parameter, expected", [
    ("Spreadsheet.Widht: 1", "did you mean 'Width'"),
    ("Nothing.Width: 1", "no object 'Nothing'"),
    ("Params.WallThicknes: 1", "did you mean 'WallThickness'"),
    ("Body.Length: 5", "bound to the expression 'Spreadsheet.Width'"),
    ("Body.Height: 5", "bound to the expression"),
    ("Params.WallThickness: '15 deg'", "Unit"),
    ("Params.Count: 1.5", "TypeError"),
    ("Params.Count: abc", "TypeError"),
    ("Params.WallThickness: 'lots'", "Error"),
])
def test_parameter_errors(
    freecad: FreeCADInstall, tmp_path: Path, parameter: str, expected: str
) -> None:
    problems = verify(freecad, tmp_path, f"""
        part:
          source: {SAMPLE}
          variants: {{v: {{{parameter}}}}}
          outputs: {{objects: [Body], formats: [step]}}
    """)
    assert [p.severity for p in problems] == ["error"], messages(problems)
    assert expected in problems[0].message
    assert problems[0].location.startswith("builds.part.variants.v.")


def test_overriding_a_formula_alias_is_only_a_warning(
    freecad: FreeCADInstall, tmp_path: Path
) -> None:
    problems = verify(freecad, tmp_path, f"""
        part:
          source: {SAMPLE}
          variants: {{v: {{Spreadsheet.Double: 5}}}}
          outputs: {{objects: [Body], formats: [step]}}
    """)
    assert [p.severity for p in problems] == ["warning"]
    assert "formula" in problems[0].message


def test_output_object_problems(freecad: FreeCADInstall, tmp_path: Path) -> None:
    problems = verify(freecad, tmp_path, f"""
        part:
          source: {SAMPLE}
          outputs:
            - {{objects: [Lidd], formats: [step]}}
            - {{objects: [Spreadsheet], formats: [stl]}}
            - {{objects: [Spreadsheet], formats: [fcstd]}}
            - {{pages: [Body], formats: [pdf]}}
    """)
    found = {p.location: p.message for p in problems}
    assert "did you mean 'Lid'" in found["builds.part.outputs[0].objects"]
    assert "no Shape" in found["builds.part.outputs[1].objects"]
    assert "builds.part.outputs[2].objects" not in found  # fcstd saves the whole document
    assert "not a TechDraw page" in found["builds.part.outputs[3].pages"]


def test_missing_source_is_reported_per_build_without_launching_freecad(
    freecad: FreeCADInstall, tmp_path: Path
) -> None:
    problems = verify(freecad, tmp_path, """
        a: {source: nope.FCStd, outputs: {objects: [X], formats: [step]}}
        b: {source: nope.FCStd, outputs: {objects: [X], formats: [step]}}
    """)
    assert [p.location for p in problems] == ["builds.a.source", "builds.b.source"]
    assert all("file not found" in p.message for p in problems)


def test_unopenable_source(freecad: FreeCADInstall, tmp_path: Path) -> None:
    (tmp_path / "bad.FCStd").write_bytes(b"not a zip")
    problems = verify(freecad, tmp_path, """
        part: {source: bad.FCStd, outputs: {objects: [X], formats: [step]}}
    """)
    assert [p.location for p in problems] == ["builds.part.source"]
    assert "cannot open" in problems[0].message


def test_document_saved_without_recompute_warns(freecad: FreeCADInstall, tmp_path: Path) -> None:
    problems = verify(freecad, tmp_path, f"""
        part: {{source: {STALE}, outputs: {{objects: [Body], formats: [step]}}}}
    """)
    assert [p.severity for p in problems] == ["warning"]
    assert "Spreadsheet" in problems[0].message and "not recomputed" in problems[0].message


def test_selector_limits_what_is_checked(freecad: FreeCADInstall, tmp_path: Path) -> None:
    builds = f"""
        good: {{source: {SAMPLE}, outputs: {{objects: [Body], formats: [step]}}}}
        bad: {{source: {SAMPLE}, outputs: {{objects: [Nope], formats: [step]}}}}
        picky:
          source: {SAMPLE}
          variants: {{ok: {{Spreadsheet.Width: 5}}, broken: {{Spreadsheet.Widht: 5}}}}
          outputs: {{objects: [Body], formats: [step]}}
    """
    assert verify(freecad, tmp_path, builds, "good") == []
    assert len(verify(freecad, tmp_path, builds, "bad")) == 1
    assert verify(freecad, tmp_path, builds, "picky:ok") == []
    assert len(verify(freecad, tmp_path, builds, "picky:broken")) == 1
    assert len(verify(freecad, tmp_path, builds)) == 2


def test_inherited_overrides_are_checked_once(tmp_path: Path) -> None:
    path = tmp_path / "fcbuild.yaml"
    path.write_text(f"""
version: 1
builds:
  part:
    source: {SAMPLE}
    variants:
      a: {{Spreadsheet.Width: 80}}
      b: {{extends: a, Params.Count: 2}}
      c: {{extends: a, Spreadsheet.Width: 90}}
    outputs: {{objects: [Body], formats: [step]}}
""")
    build = load_config(path).builds[0]
    parameter_checks = [c for c in _checks_for(build, None) if c["type"] == "parameter"]
    assert [(c["location"], c["value"]) for c in parameter_checks] == [
        ("builds.part.variants.a.Spreadsheet.Width", 80),
        ("builds.part.variants.b.Params.Count", 2),
        ("builds.part.variants.c.Spreadsheet.Width", 90),
    ]
