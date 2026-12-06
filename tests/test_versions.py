from __future__ import annotations

from pathlib import Path

import pytest

from fcbuild import __version__
from fcbuild.cli import EXIT_FAILURE, EXIT_OK, EXIT_USAGE, main
from fcbuild.config import load_config
from fcbuild.problems import ConfigError
from fcbuild.verify import check_requires
from fcbuild.versions import check_spec, parse_version, satisfies


@pytest.mark.parametrize("text, expected", [
    ("1.1.4", (1, 1, 4)), ("v0.3", (0, 3)), ("1.0.0rc1", (1, 0, 0)), ("26.3", (26, 3)),
    ("0.0.1.dev2", (0, 0, 1)),
])
def test_parse_version(text: str, expected: tuple[int, ...]) -> None:
    assert parse_version(text) == expected


def test_parse_version_rejects_garbage() -> None:
    with pytest.raises(ValueError):
        parse_version("latest")


@pytest.mark.parametrize("version, spec, expected", [
    ("0.3.1", ">=0.3,<0.4", True),
    ("0.4.0", ">=0.3,<0.4", False),
    ("0.2.9", ">=0.3,<0.4", False),
    ("1.1.4", ">=1.0,<1.2", True),
    ("1.2.0", ">=1.0,<1.2", False),
    ("1.0", ">=1.0.0", True),  # missing parts count as zero
    ("1.0.0", "==1.0", True),
    ("1.0.1", "==1.0", False),
    ("1.1.4", "==1.1.*", True),
    ("1.2.0", "==1.1.*", False),
    ("1.1.4", "!=1.1.*", False),
    ("1.1.4", "!=1.1.3", True),
    ("26.3", ">=1.0", True),
    ("0.0.1", ">0.0.1", False),
    ("0.0.1", "<=0.0.1", True),
    ("0.3.0rc1", ">=0.3", True),  # pre-release suffixes are ignored
])
def test_satisfies(version: str, spec: str, expected: bool) -> None:
    assert satisfies(version, spec) is expected


@pytest.mark.parametrize("spec", ["", ">=", "1.0", ">=1.0,", "~=1.0", ">=1.x", ">=1.*", "latest"])
def test_malformed_specs(spec: str) -> None:
    assert check_spec(spec) is not None
    with pytest.raises(ValueError):
        satisfies("1.0", spec)


def config_with(tmp_path: Path, requires: str) -> Path:
    path = tmp_path / "fcbuild.yaml"
    path.write_text(f"""
version: 1
requires: {requires}
builds:
  part: {{source: p.FCStd, outputs: {{objects: [Box], formats: [step]}}}}
""")
    return path


def test_malformed_pin_is_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as error:
        load_config(config_with(tmp_path, "{fcbuild: '~=0.3'}"))
    assert error.value.problems[0].location == "requires.fcbuild"


def test_pins_are_compared_with_the_running_tools(tmp_path: Path) -> None:
    config = load_config(config_with(tmp_path, "{fcbuild: '>=99', freecad: '>=1.0,<1.2'}"))
    problems = check_requires(config, "1.5.0")
    assert [p.location for p in problems] == ["requires.fcbuild", "requires.freecad"]
    assert f"{__version__} is in use" in problems[0].message
    assert check_requires(config, None)[0].location == "requires.fcbuild"  # freecad unknown yet
    ok = load_config(config_with(tmp_path, f"{{fcbuild: '>={__version__}', freecad: '>=1.0'}}"))
    assert check_requires(ok, "1.1.4") == []


def test_verify_schema_level_fails_on_fcbuild_pin(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    config_with(tmp_path, "{fcbuild: '>=99'}")
    assert main(["verify", "--level", "schema"]) == EXIT_FAILURE
    assert "requires.fcbuild" in capsys.readouterr().err
    config_with(tmp_path, f"{{fcbuild: '>={__version__}'}}")
    assert main(["verify", "--level", "schema"]) == EXIT_OK


def test_build_refuses_a_freecad_outside_the_pin(
    freecad: object, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    config_with(tmp_path, "{freecad: '<1.0'}")
    assert main(["build"]) == EXIT_FAILURE
    assert "requires freecad <1.0" in capsys.readouterr().err
    assert not (tmp_path / "build").exists()


def test_list_ignores_pins(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    config_with(tmp_path, "{fcbuild: '>=99'}")
    assert main(["list"]) == EXIT_OK


def test_unknown_pin_key_is_a_schema_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigError):
        load_config(config_with(tmp_path, "{python: '>=3.10'}"))
    assert main(["--config", str(tmp_path / "fcbuild.yaml"), "list"]) == EXIT_USAGE
