from __future__ import annotations

from pathlib import Path

import pytest

from fcbuild import __version__
from fcbuild.cli import EXIT_FAILURE, EXIT_OK, EXIT_USAGE, main

FIXTURES = Path(__file__).parent / "fixtures"


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert __version__ in capsys.readouterr().out


def test_no_command_is_a_usage_error() -> None:
    assert main([]) == EXIT_USAGE


def test_unknown_command_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as exit_info:
        main(["frobnicate"])
    assert exit_info.value.code == EXIT_USAGE


@pytest.mark.parametrize("argv", [["build", "enclosure:small"], ["inspect", "x.FCStd"]])
def test_stub_commands_report_not_implemented(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(argv) == EXIT_FAILURE
    assert "not implemented yet" in capsys.readouterr().err


def test_list_prints_every_output(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--config", str(FIXTURES / "fcbuild.yaml"), "list"]) == EXIT_OK
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 21
    assert lines[0].startswith("enclosure:small") and lines[0].endswith("Body-small.step")


def test_list_with_target(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--config", str(FIXTURES / "fcbuild.yaml"), "list", "bracket"]) == EXIT_OK
    assert len(capsys.readouterr().out.splitlines()) == 2


def test_list_bad_target_is_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--config", str(FIXTURES / "fcbuild.yaml"), "list", "nope"]) == EXIT_USAGE
    assert "no build named" in capsys.readouterr().err


def test_list_missing_config_is_usage_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    assert main(["list"]) == EXIT_USAGE
    assert "fcbuild.yaml" in capsys.readouterr().err


def test_config_discovered_from_subdirectory(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(FIXTURES)
    assert main(["verify", "--level", "schema"]) == EXIT_OK
    assert "config OK" in capsys.readouterr().out


def test_verify_schema_failure_exits_1(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    bad = tmp_path / "fcbuild.yaml"
    bad.write_text("version: 1\nbuilds:\n  a: {source: x.FCStd, outputs: {formats: [step]}}\n")
    assert main(["--config", str(bad), "verify", "--level", "schema"]) == EXIT_FAILURE
    assert "error: builds.a.outputs" in capsys.readouterr().err


def test_verify_unparsable_yaml_exits_2(tmp_path: Path) -> None:
    bad = tmp_path / "fcbuild.yaml"
    bad.write_text("builds: [unclosed")
    assert main(["--config", str(bad), "verify", "--level", "schema"]) == EXIT_USAGE


def test_verify_model_level_is_not_implemented_yet(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--config", str(FIXTURES / "fcbuild.yaml"), "verify"]) == EXIT_FAILURE
    assert "not implemented yet" in capsys.readouterr().err
