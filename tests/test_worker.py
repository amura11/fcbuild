"""Integration tests: plan -> real FreeCADCmd worker. Skipped when FreeCAD is not installed."""

from __future__ import annotations

import struct
import textwrap
from pathlib import Path

import pytest

from fcbuild.config import load_config
from fcbuild.freecad_locator import FreeCADInstall, FreeCADNotFoundError, locate_freecad
from fcbuild.plan import make_plan
from fcbuild.runner import VariantOutcome, run_plan

SAMPLE = Path(__file__).parent / "fixtures" / "sample.FCStd"

Extent = tuple[float, float, float]


@pytest.fixture(scope="session")
def freecad() -> FreeCADInstall:
    try:
        return locate_freecad()
    except FreeCADNotFoundError:
        pytest.skip("FreeCAD not installed")


def run(
    freecad: FreeCADInstall, tmp_path: Path, builds: str, selector: str | None = None
) -> dict[str, VariantOutcome]:
    """Write a config with the given `builds:` body, plan it, run it, index outcomes by label."""
    (tmp_path / "fcbuild.yaml").write_text(
        "version: 1\nbuilds:\n" + textwrap.indent(textwrap.dedent(builds), "  "))
    plan = make_plan(load_config(tmp_path / "fcbuild.yaml"), selector)
    return {
        variant.label: variant
        for outcome in run_plan(freecad, plan, timeout_seconds=120)
        for variant in outcome.variants
    }


def stl_extent(path: Path) -> Extent:
    """Bounding box size of a binary STL (80-byte header, count, 50 bytes per triangle)."""
    data = path.read_bytes()
    (count,) = struct.unpack_from("<I", data, 80)
    points = [
        struct.unpack_from("<3f", data, 84 + index * 50 + 12 + vertex * 12)
        for index in range(count) for vertex in range(3)
    ]
    sizes = tuple(max(axis) - min(axis) for axis in zip(*points, strict=True))
    return sizes  # type: ignore[return-value]


def box(source: str = str(SAMPLE), extra: str = "") -> str:
    return f"""
    part:
      source: "{source}"
      {extra}
    """


def outputs(objects: str = "[Body]", formats: str = "[stl]", extra: str = "") -> str:
    return f"outputs: {{objects: {objects}, formats: {formats}{extra}}}"


def assert_no_leftovers(root: Path) -> None:
    assert list(root.rglob(".fcbuild-staging-*")) == []


# --- parameters change geometry ------------------------------------------------------------

def test_variants_change_geometry(freecad: FreeCADInstall, tmp_path: Path) -> None:
    results = run(freecad, tmp_path, f"""
        part:
          source: "{SAMPLE}"
          variants:
            small: {{Spreadsheet.Width: 30, Params.WallThickness: "1.5 mm"}}
            large: {{Spreadsheet.Width: "80 mm"}}
            large-thick: {{extends: large, Params.WallThickness: 3}}
          outputs: {{objects: [Body, Lid], formats: [stl]}}
    """)
    assert all(result.ok for result in results.values()), results
    out = tmp_path / "build" / "part"
    assert stl_extent(out / "small" / "Body.stl") == pytest.approx((30, 20, 7.5), abs=1e-3)
    assert stl_extent(out / "large" / "Body.stl") == pytest.approx((80, 20, 10), abs=1e-3)
    assert stl_extent(out / "large-thick" / "Body.stl") == pytest.approx((80, 20, 15), abs=1e-3)
    assert stl_extent(out / "large-thick" / "Lid.stl") == pytest.approx((80, 20, 3), abs=1e-3)
    assert_no_leftovers(tmp_path)


def test_no_leakage_between_variants_or_builds_sharing_a_source(
    freecad: FreeCADInstall, tmp_path: Path
) -> None:
    results = run(freecad, tmp_path, f"""
        wide:
          source: "{SAMPLE}"
          variants: {{wide: {{Spreadsheet.Width: 90}}}}
          outputs: {{objects: [Body], formats: [stl]}}
        saved:
          source: "{SAMPLE}"
          outputs: {{objects: [Body], formats: [stl]}}
    """)
    assert all(result.ok for result in results.values())
    assert stl_extent(tmp_path / "build/wide/wide/Body.stl")[0] == pytest.approx(90, abs=1e-3)
    assert stl_extent(tmp_path / "build/saved/default/Body.stl")[0] == pytest.approx(40, abs=1e-3)


def test_varset_property_types_and_units(freecad: FreeCADInstall, tmp_path: Path) -> None:
    results = run(freecad, tmp_path, f"""
        part:
          source: "{SAMPLE}"
          variants: {{v: {{Params.Count: 4, Params.Flag: true, Params.Note: hi, Params.WallThickness: "0.25 in"}}}}
          outputs: {{objects: [Lid], formats: [stl]}}
    """)
    assert results["part:v"].ok, results["part:v"].errors
    assert stl_extent(tmp_path / "build/part/v/Lid.stl")[2] == pytest.approx(6.35, abs=1e-3)


@pytest.mark.parametrize("format_name, filename", [
    ("step", "Body.step"), ("iges", "Body.iges"), ("brep", "Body.brep"), ("stl", "Body.stl"),
    ("3mf", "Body.3mf"), ("obj", "Body.obj"), ("fcstd", "Body.FCStd"),
])
def test_every_format_writes_a_file(
    freecad: FreeCADInstall, tmp_path: Path, format_name: str, filename: str
) -> None:
    results = run(freecad, tmp_path, box(extra=outputs(formats=f"[{format_name}]")))
    assert results["part:default"].ok, results["part:default"].errors
    assert (tmp_path / "build/part/default" / filename).stat().st_size > 0


def test_fcstd_export_bakes_the_variant_in(freecad: FreeCADInstall, tmp_path: Path) -> None:
    first = run(freecad, tmp_path, f"""
        baked:
          source: "{SAMPLE}"
          variants: {{v: {{Spreadsheet.Width: 55}}}}
          outputs: {{objects: [Body], formats: [fcstd]}}
    """)
    assert first["baked:v"].ok
    again = tmp_path / "again"
    again.mkdir()
    second = run(freecad, again, f"""
        reread:
          source: "{tmp_path / 'build/baked/v/Body.FCStd'}"
          outputs: {{objects: [Body], formats: [stl]}}
    """)
    assert stl_extent(tmp_path / "again/build/reread/default/Body.stl")[0] == pytest.approx(55, abs=1e-3)
    assert second["reread:default"].ok


# --- failing loudly ------------------------------------------------------------------------

def test_broken_variant_fails_and_writes_nothing_but_others_still_build(
    freecad: FreeCADInstall, tmp_path: Path
) -> None:
    results = run(freecad, tmp_path, f"""
        part:
          source: "{SAMPLE}"
          variants: {{good: {{Spreadsheet.Width: 60}}, broken: {{Spreadsheet.Width: 0}}}}
          outputs: {{objects: [Body, Lid], formats: [step, stl]}}
    """)
    assert results["part:good"].ok
    broken = results["part:broken"]
    assert not broken.ok
    assert any("recompute failed" in error and "Body" in error for error in broken.errors)
    assert not (tmp_path / "build/part/broken").exists()
    assert len(list((tmp_path / "build/part/good").iterdir())) == 4
    assert_no_leftovers(tmp_path)


def test_all_parameter_problems_are_reported_together(
    freecad: FreeCADInstall, tmp_path: Path
) -> None:
    results = run(freecad, tmp_path, f"""
        part:
          source: "{SAMPLE}"
          variants:
            bad:
              Spreadsheet.Widht: 1
              Nothing.Here: 1
              Params.WallThicknes: 1
              Body.Length: 5
              Params.WallThickness: "15 deg"
              Params.Count: 2.5
          outputs: {{objects: [Body], formats: [stl]}}
    """)
    errors = results["part:bad"].errors
    assert len(errors) == 6
    joined = "\n".join(errors)
    assert "did you mean 'Width'" in joined
    assert "no object 'Nothing'" in joined
    assert "did you mean 'WallThickness'" in joined
    assert "bound to the expression" in joined
    assert "ArithmeticError" in joined or "Unit" in joined
    assert "TypeError" in joined
    assert not (tmp_path / "build").exists()


def test_formula_alias_override_warns(freecad: FreeCADInstall, tmp_path: Path) -> None:
    results = run(freecad, tmp_path, f"""
        part:
          source: "{SAMPLE}"
          variants: {{v: {{Spreadsheet.Double: 10}}}}
          outputs: {{objects: [Body], formats: [stl]}}
    """)
    assert results["part:v"].ok
    assert any("formula" in warning for warning in results["part:v"].warnings)


def test_unit_constant_alias_does_not_warn(freecad: FreeCADInstall, tmp_path: Path) -> None:
    results = run(freecad, tmp_path, f"""
        part:
          source: "{SAMPLE}"
          variants: {{v: {{Spreadsheet.Width: 50}}}}
          outputs: {{objects: [Body], formats: [stl]}}
    """)
    assert results["part:v"].warnings == ()  # Width holds "=40 mm", a plain value


def test_solid_count_expectation(freecad: FreeCADInstall, tmp_path: Path) -> None:
    ok = run(freecad, tmp_path, box(extra=outputs(extra=", expect: {solids: 1}")))
    assert ok["part:default"].ok
    (tmp_path / "bad").mkdir()
    bad = run(freecad, tmp_path / "bad", box(extra=outputs(extra=", expect: {solids: 2}")))
    assert any("expected 2 solid(s), found 1" in e for e in bad["part:default"].errors)
    assert not (tmp_path / "bad" / "build").exists()


def test_object_without_shape_is_rejected(freecad: FreeCADInstall, tmp_path: Path) -> None:
    results = run(freecad, tmp_path, box(extra=outputs(objects="[Spreadsheet, Missing]")))
    errors = results["part:default"].errors
    assert any("Spreadsheet: has no shape" in error for error in errors)
    assert any("no object 'Missing'" in error for error in errors)
    assert not (tmp_path / "build").exists()


def test_page_exports_are_not_available_yet(freecad: FreeCADInstall, tmp_path: Path) -> None:
    results = run(freecad, tmp_path, box(extra="outputs: {pages: [Page], formats: [pdf]}"))
    assert any("not implemented" in error for error in results["part:default"].errors)


def test_unopenable_source_fails_that_variant(freecad: FreeCADInstall, tmp_path: Path) -> None:
    (tmp_path / "garbage.FCStd").write_bytes(b"not a zip")
    results = run(freecad, tmp_path, box(str(tmp_path / "garbage.FCStd"), outputs()))
    assert not results["part:default"].ok
    assert results["part:default"].errors


def test_existing_output_is_kept_when_a_rebuild_fails(freecad: FreeCADInstall, tmp_path: Path) -> None:
    variants = "variants: {v: {Spreadsheet.Width: %s}}"
    config = lambda width: box(extra=variants % width + "\n      " + outputs())
    assert run(freecad, tmp_path, config(70))["part:v"].ok
    target = tmp_path / "build/part/v/Body.stl"
    before = target.read_bytes()
    assert not run(freecad, tmp_path, config(0))["part:v"].ok
    assert target.read_bytes() == before
