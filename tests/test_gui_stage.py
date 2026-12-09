"""pdf and png output: the GUI stage, run under a virtual display."""

from __future__ import annotations

import re
import shutil
import struct
import sys
import textwrap
import zlib
from pathlib import Path

import pytest

from fcbuild import runner
from fcbuild.cli import EXIT_OK, EXIT_USAGE, main
from fcbuild.config import load_config
from fcbuild.freecad_locator import FreeCADInstall
from fcbuild.plan import make_plan
from fcbuild.runner import VariantOutcome, _merge, run_plan

DRAWING = Path(__file__).parent / "fixtures" / "drawing.FCStd"

CONFIG = """\
version: 1
builds:
  part:
    source: drawing.FCStd
    variants:
      narrow: {Spreadsheet.Width: 30 mm}
      wide: {Spreadsheet.Width: 80 mm}
    outputs:
      - objects: [Block]
        formats: [step, png]
        png: {width: 320, height: 200}
      - pages: [Sheet1]
        formats: [pdf]
"""


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, gui_freecad: FreeCADInstall) -> Path:
    monkeypatch.chdir(tmp_path)
    shutil.copy(DRAWING, tmp_path / "drawing.FCStd")
    (tmp_path / "fcbuild.yaml").write_text(CONFIG)
    return tmp_path


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", data[16:24])  # type: ignore[no-any-return]


def page_content(path: Path) -> bytes:
    """The drawing instructions of a one-page PDF (other streams hold metadata and colour profiles)."""
    assert path.read_bytes()[:5] == b"%PDF-"
    for match in re.finditer(rb"stream\r?\n(.*?)endstream", path.read_bytes(), re.DOTALL):
        try:
            content = zlib.decompress(match.group(1))
        except zlib.error:
            continue
        if content.isascii() and b"<?xpacket" not in content:  # text instructions, not binary data
            return content
    raise AssertionError("no page content in the PDF")


def test_one_build_writes_headless_and_gui_outputs(project: Path) -> None:
    assert main(["build"]) == EXIT_OK
    for variant in ("narrow", "wide"):
        folder = project / "build/part" / variant
        assert sorted(path.name for path in folder.iterdir()) == ["Block.png", "Block.step", "Sheet1.pdf"]
        assert png_size(folder / "Block.png") == (320, 200)
    assert not list((project / "build").rglob(".fcbuild-staging-*"))


def test_the_pdf_shows_the_variant_not_the_saved_model(project: Path) -> None:
    assert main(["build"]) == EXIT_OK
    narrow = page_content(project / "build/part/narrow/Sheet1.pdf")
    wide = page_content(project / "build/part/wide/Sheet1.pdf")
    assert narrow != wide
    assert len(narrow) > 1500  # the drawn view, not just the template's frame


def test_the_png_shows_the_variant(project: Path) -> None:
    assert main(["build"]) == EXIT_OK
    assert (project / "build/part/narrow/Block.png").read_bytes() != (
        project / "build/part/wide/Block.png").read_bytes()


def test_png_options_are_applied(project: Path) -> None:
    (project / "fcbuild.yaml").write_text(CONFIG.replace(
        "png: {width: 320, height: 200}", "png: {width: 100, height: 90, view: top, background: black}"))
    assert main(["build", "part:wide"]) == EXIT_OK
    assert png_size(project / "build/part/wide/Block.png") == (100, 90)


def test_a_failed_gui_pass_leaves_the_headless_files_unwritten(
    gui_freecad: FreeCADInstall, tmp_path: Path
) -> None:
    """The step file is finished first, but its variant fails if the pdf does: nothing is kept."""
    shutil.copy(DRAWING, tmp_path / "drawing.FCStd")
    (tmp_path / "fcbuild.yaml").write_text(textwrap.dedent("""\
        version: 1
        builds:
          part:
            source: drawing.FCStd
            outputs:
              - {objects: [Block], formats: [step]}
              - {pages: [Block], formats: [pdf]}
        """))  # a box is not a TechDraw page
    plan = make_plan(load_config(tmp_path / "fcbuild.yaml"))
    (outcome,) = run_plan(gui_freecad, plan, timeout_seconds=180)
    (variant,) = outcome.variants
    assert not variant.ok and any("not a TechDraw page" in error for error in variant.errors)
    assert not (tmp_path / "build").exists()


def test_deferred_files_move_into_place_only_when_every_pass_succeeded(tmp_path: Path) -> None:
    def staged_file(name: str) -> tuple[str, str]:
        staging = tmp_path / ".fcbuild-staging-1"
        staging.mkdir(exist_ok=True)
        (staging / name).write_bytes(b"data")
        return str(staging / name), str(tmp_path / name)

    ok_headless = staged_file("a.step")
    done = _merge("b:v", [
        VariantOutcome("b:v", True, (), (), (), staged=(ok_headless,)),
        VariantOutcome("b:v", True, (), (), (), staged=(staged_file("a.pdf"),)),
    ], deferred=True)
    assert done.ok and (tmp_path / "a.step").is_file() and (tmp_path / "a.pdf").is_file()
    assert not (tmp_path / ".fcbuild-staging-1").exists()

    kept = staged_file("c.step")
    made = tmp_path / "made"
    made.mkdir()
    failed = _merge("b:w", [
        VariantOutcome("b:w", True, (), (), (), staged=(kept,), created_dirs=(str(made),)),
        VariantOutcome("b:w", False, ("pdf broke",), (), ()),
    ], deferred=True)
    assert not failed.ok and failed.errors == ("pdf broke",)
    assert not (tmp_path / "c.step").exists() and not (tmp_path / ".fcbuild-staging-1").exists()
    assert not made.exists()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="xvfb is a Linux matter")
def test_missing_xvfb_is_explained_before_anything_is_built(
    project: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    real_which = shutil.which
    monkeypatch.setattr(runner.shutil, "which",
                        lambda name, *rest, **named: None if name == "xvfb-run" else real_which(name, *rest, **named))
    assert main(["build"]) == EXIT_USAGE
    assert "install xvfb" in capsys.readouterr().err
    assert not (project / "build").exists()


def test_headless_only_builds_never_need_the_gui(
    freecad: FreeCADInstall, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (project / "fcbuild.yaml").write_text(CONFIG.replace("formats: [step, png]", "formats: [step]")
                                          .replace("png: {width: 320, height: 200}\n", "")
                                          .replace("      - pages: [Sheet1]\n        formats: [pdf]\n", ""))
    monkeypatch.setattr(runner, "gui_stage_problem", lambda install: "no display")
    monkeypatch.setattr("fcbuild.commands.gui_stage_problem", lambda install: "no display")
    assert main(["build"]) == EXIT_OK
