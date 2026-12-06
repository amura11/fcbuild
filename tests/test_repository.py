"""Guards for files that cannot be run in this environment (Docker, GitHub Actions).

They cannot prove a workflow works, but they catch the usual rot: two files that must agree
(FreeCAD versions, image tags, file names) drifting apart.
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml

from fcbuild import __version__
from fcbuild.cli import EXIT_OK, main
from fcbuild.config import load_config
from fcbuild.freecad_locator import FreeCADInstall
from fcbuild.scaffold import ACTION, SCHEMA_URL

ROOT = Path(__file__).resolve().parent.parent


def workflow(name: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((ROOT / ".github" / "workflows" / name).read_text())
    return data


def matrix(job: dict[str, Any]) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = job["strategy"]["matrix"]["include"]
    return entries


def test_ci_and_release_test_the_same_freecad_releases() -> None:
    ci = {(e["freecad"], e["appimage"]) for e in matrix(workflow("ci.yml")["jobs"]["freecad"])}
    docker = {(e["freecad"], e["appimage"]) for e in matrix(workflow("release.yml")["jobs"]["docker"])}
    assert ci == docker


def test_dockerfile_defaults_match_the_default_image() -> None:
    text = (ROOT / "Dockerfile").read_text()
    version = re.search(r"^ARG FREECAD_VERSION=(\S+)", text, re.MULTILINE)
    appimage = re.search(r"^ARG FREECAD_APPIMAGE=(\S+)", text, re.MULTILINE)
    assert version and appimage
    default = next(e for e in matrix(workflow("release.yml")["jobs"]["docker"]) if e["default"])
    assert (version.group(1), appimage.group(1)) == (default["freecad"], default["appimage"])
    assert version.group(1) in appimage.group(1)


def test_dockerfile_installs_what_the_release_builds() -> None:
    text = (ROOT / "Dockerfile").read_text()
    assert "COPY dist/fcbuild.pyz" in text and "ENTRYPOINT [\"fcbuild\"]" in text
    assert "sha256sum -c" in text  # the AppImage is verified, not trusted
    assert (ROOT / ".dockerignore").read_text().splitlines() == ["*", "!dist/fcbuild.pyz"]


def test_image_tags_agree_between_release_workflow_and_action() -> None:
    action = yaml.safe_load((ROOT / "action" / "action.yml").read_text())
    run_step = action["runs"]["steps"][0]["run"]
    assert 'ghcr.io/amura11/fcbuild:${INPUT_VERSION}-freecad${INPUT_FREECAD}' in run_step
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert '${version}-freecad${SERIES}' in release and 'latest-freecad${SERIES}' in release
    assert action["inputs"]["fcbuild-version"]["default"] == "latest"
    series = {e["series"] for e in matrix(workflow("release.yml")["jobs"]["docker"])}
    assert action["inputs"]["freecad"]["default"] in series


def test_action_inputs_are_all_used_and_wired_through_the_environment() -> None:
    action = yaml.safe_load((ROOT / "action" / "action.yml").read_text())
    text = (ROOT / "action" / "action.yml").read_text()
    for name in action["inputs"]:
        assert f"inputs.{name}" in text, f"input {name} is never used"
    run_step = action["runs"]["steps"][0]["run"]
    assert "${{" not in run_step, "inputs must reach the script through env, not interpolation"


def test_starter_workflow_calls_the_action_this_repo_ships() -> None:
    assert ACTION == "amura11/fcbuild-action@v0"
    action = yaml.safe_load((ROOT / "action" / "action.yml").read_text())
    from fcbuild.scaffold import github_workflow

    series = {e["series"] for e in matrix(workflow("release.yml")["jobs"]["docker"])}
    steps = yaml.safe_load(github_workflow())["jobs"]["build"]["steps"]
    for step in steps:
        if step["uses"] == ACTION:
            assert set(step["with"]) <= set(action["inputs"])
            assert step["with"].get("freecad", action["inputs"]["freecad"]["default"]) in series


def test_release_urls_in_install_script_match_the_asset_names_it_publishes() -> None:
    install = (ROOT / "install.sh").read_text()
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert 'ASSET="fcbuild.pyz"' in install and "dist/fcbuild.pyz" in release
    assert "SHA256SUMS" in install and "dist/SHA256SUMS" in release
    assert '"$RELEASES_URL/latest/download"' in install
    assert '"$RELEASES_URL/download/v$VERSION"' in install  # tags are v<version>
    assert 'tags: ["v*"]' in release


def test_release_workflow_checks_the_tag_against_the_package_version() -> None:
    release = (ROOT / ".github" / "workflows" / "release.yml").read_text()
    assert "__version__" in release and "GITHUB_REF_NAME" in release
    pattern = re.compile(r'__version__ = "([^"]+)"')
    assert pattern.search((ROOT / "src" / "fcbuild" / "__init__.py").read_text())


def test_workflows_pin_actions_to_major_versions() -> None:
    for name in ("ci.yml", "release.yml"):
        for line in (ROOT / ".github" / "workflows" / name).read_text().splitlines():
            if "uses:" in line:
                assert re.search(r"@(v\d+|release/v\d+)\s*$", line), f"{name}: unpinned: {line.strip()}"


def test_schema_url_points_at_a_real_file() -> None:
    assert SCHEMA_URL.endswith("src/fcbuild/fcbuild.schema.json")
    assert (ROOT / "src" / "fcbuild" / "fcbuild.schema.json").is_file()


def test_taskfile_tasks_run_commands_that_exist() -> None:
    tasks = yaml.safe_load((ROOT / "Taskfile.yml").read_text())["tasks"]
    scripts = {c.split("scripts/")[1].split()[0] for t in tasks.values()
               for c in t.get("cmds", []) if isinstance(c, str) and "scripts/" in c}
    assert all((ROOT / "scripts" / name).is_file() for name in scripts)


def test_package_version_is_defined_once() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text()
    assert 'dynamic = ["version"]' in pyproject and not re.search(r'^version = ', pyproject, re.MULTILINE)
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)


# --- the example project -------------------------------------------------------------------

EXAMPLE = ROOT / "examples" / "sample"


def test_example_config_is_valid() -> None:
    config = load_config(EXAMPLE / "fcbuild.yaml")
    assert [variant.name for variant in config.builds[0].variants] == ["small", "large", "large-thick"]
    assert config.builds[0].source.is_file()


def test_example_verifies_and_builds(
    freecad: FreeCADInstall, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "sample"
    shutil.copytree(EXAMPLE, project)  # build in a copy so the repo stays clean
    monkeypatch.chdir(project)
    assert main(["verify"]) == EXIT_OK
    assert main(["build"]) == EXIT_OK
    assert len(list((project / "build" / "enclosure").rglob("*.*"))) == 18  # 3 x 2 x 3
    assert (project / "build" / "manifest.json").is_file()
