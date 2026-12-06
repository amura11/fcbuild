from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from fcbuild import __version__
from fcbuild.cli import EXIT_OK, main
from fcbuild.config import load_config
from fcbuild.scaffold import (
    ACTION,
    DEFAULT_SOURCE,
    find_source,
    github_workflow,
    pin_for_this_version,
    starter_config,
)
from fcbuild.versions import satisfies


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_init_writes_a_config_that_passes_verify(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["init"]) == EXIT_OK
    assert "wrote fcbuild.yaml" in capsys.readouterr().out
    config = load_config(project / "fcbuild.yaml")
    assert [build.name for build in config.builds] == ["main"]
    assert config.builds[0].source.name == DEFAULT_SOURCE
    assert main(["verify", "--level", "schema"]) == EXIT_OK  # includes the fcbuild pin


def test_init_points_at_an_existing_model(project: Path) -> None:
    (project / "cad").mkdir()
    (project / "cad" / "Enclosure.FCStd").write_bytes(b"x")
    (project / "cad" / "zebra.fcstd").write_bytes(b"x")
    assert find_source(project) == "cad/Enclosure.FCStd"
    main(["init"])
    assert "source: cad/Enclosure.FCStd" in (project / "fcbuild.yaml").read_text()


def test_model_in_the_project_root_wins_over_cad(project: Path) -> None:
    (project / "cad").mkdir()
    (project / "cad" / "a.FCStd").write_bytes(b"x")
    (project / "top.FCStd").write_bytes(b"x")
    assert find_source(project) == "top.FCStd"


def test_init_never_overwrites_without_force(project: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (project / "fcbuild.yaml").write_text("mine\n")
    assert main(["init"]) == EXIT_OK
    assert (project / "fcbuild.yaml").read_text() == "mine\n"
    assert "left fcbuild.yaml alone" in capsys.readouterr().out
    assert main(["init", "--force"]) == EXIT_OK
    assert (project / "fcbuild.yaml").read_text().startswith("# yaml-language-server")


def test_init_ci_github_writes_the_workflow(project: Path) -> None:
    assert main(["init", "--ci", "github"]) == EXIT_OK
    workflow = yaml.safe_load((project / ".github/workflows/fcbuild.yml").read_text())
    assert workflow["name"] == "fcbuild"
    triggers = workflow[True]  # YAML 1.1 reads the key `on` as the boolean True
    assert set(triggers) == {"push", "pull_request", "release"}
    steps = workflow["jobs"]["build"]["steps"]
    uses = [step["uses"] for step in steps]
    assert uses[0].startswith("actions/checkout@")
    assert uses.count(ACTION) == 2
    assert [step["with"]["command"] for step in steps if step["uses"] == ACTION] == ["verify", "build"]
    assert "softprops/action-gh-release" in uses[-1]


def test_init_without_ci_writes_no_workflow(project: Path) -> None:
    main(["init"])
    assert not (project / ".github").exists()


def test_the_pin_covers_this_release_series() -> None:
    assert satisfies(__version__, pin_for_this_version())
    assert pin_for_this_version().startswith(">=") and ",<" in pin_for_this_version()


def test_starter_config_is_valid_yaml_with_comments_only_for_examples() -> None:
    data = yaml.safe_load(starter_config("cad/x.FCStd"))
    assert data["builds"]["main"]["source"] == "cad/x.FCStd"
    assert "variants" not in data["builds"]["main"]  # the variants example is commented out
    assert github_workflow().count(ACTION) == 2
