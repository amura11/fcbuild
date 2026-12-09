"""verify --format json and --format github."""

from __future__ import annotations

import json
import textwrap
from pathlib import Path

import pytest

from fcbuild.cli import EXIT_FAILURE, EXIT_OK, EXIT_USAGE, main
from fcbuild.freecad_locator import FreeCADInstall
from fcbuild.problems import ConfigProblem
from fcbuild.report import format_verify_github

SAMPLE = Path(__file__).parent / "fixtures" / "sample.FCStd"


def write_config(directory: Path, body: str) -> Path:
    path = directory / "fcbuild.yaml"
    path.write_text(textwrap.dedent(body))
    return path


@pytest.fixture
def bad_filter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A config that fails at the schema level: an output filter names a variant that is missing."""
    monkeypatch.chdir(tmp_path)
    return write_config(tmp_path, f"""\
        version: 1
        builds:
          box:
            source: {SAMPLE}
            variants:
              small: {{Spreadsheet.Width: 30}}
            outputs:
              objects: [Body]
              formats: [step]
              variants: [smal]
        """)


def test_json_describes_a_failure(bad_filter: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["verify", "--level", "schema", "--format", "json"]) == EXIT_FAILURE
    captured = capsys.readouterr()
    report = json.loads(captured.out)
    assert captured.err == ""  # a machine format keeps the human text off the terminal
    assert report["ok"] is False and report["exit_code"] == EXIT_FAILURE
    assert report["summary"] == {"errors": 1, "warnings": 0}
    (problem,) = report["problems"]
    assert problem["severity"] == "error" and "did you mean 'small'" in problem["message"]
    assert problem["file"] == "fcbuild.yaml" and problem["line"] == 10  # the `variants:` filter


def test_json_for_a_clean_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                 capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)
    write_config(tmp_path, f"""\
        version: 1
        builds:
          box: {{source: {SAMPLE}, outputs: {{objects: [Body], formats: [step]}}}}
        """)
    assert main(["verify", "--level", "schema", "--format", "json"]) == EXIT_OK
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is True and report["problems"] == [] and report["level"] == "schema"


def test_github_annotations(bad_filter: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["verify", "--level", "schema", "--format", "github"]) == EXIT_FAILURE
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("::error file=fcbuild.yaml,line=10,title=fcbuild::builds.box.outputs.variants")
    assert lines[-1] == "fcbuild verify: 1 error(s), 0 warning(s)"


def test_github_escapes_what_would_break_a_command() -> None:
    problem = ConfigProblem("warning", "builds.x", "50% done\nsecond line")
    first, _summary = format_verify_github([problem], None).splitlines()
    assert first == "::warning title=fcbuild::builds.x: 50%25 done%0Asecond line"


def test_unreadable_config_is_still_reported_in_the_requested_format(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    write_config(tmp_path, "version: 1\nbuilds: [unclosed\n")
    assert main(["verify", "--format", "json"]) == EXIT_USAGE
    report = json.loads(capsys.readouterr().out)
    assert report["ok"] is False and report["exit_code"] == EXIT_USAGE and report["problems"]


def test_missing_config_in_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["--config", str(tmp_path / "nope.yaml"), "verify", "--format", "json"]) == EXIT_USAGE
    assert json.loads(capsys.readouterr().out)["problems"][0]["file"] is None


def test_model_problems_point_at_the_parameter_line(
    freecad: FreeCADInstall, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    write_config(tmp_path, f"""\
        version: 1
        builds:
          box:
            source: {SAMPLE}
            variants:
              small:
                Spreadsheet.Widht: 30
            outputs: {{objects: [Body], formats: [step]}}
        """)
    assert main(["verify", "--format", "github"]) == EXIT_FAILURE
    out = capsys.readouterr().out
    assert "::error file=fcbuild.yaml,line=7,title=fcbuild::" in out and "did you mean" in out
    assert main(["verify", "--format", "json"]) == EXIT_FAILURE
    report = json.loads(capsys.readouterr().out)
    assert report["freecad"] == freecad.version and report["problems"][0]["line"] == 7
