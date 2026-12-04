from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from fcbuild.config import load_config
from fcbuild.plan import make_plan
from fcbuild.problems import ConfigError

FIXTURES = Path(__file__).parent / "fixtures"


def config_from(tmp_path: Path, text: str):  # type: ignore[no-untyped-def]
    path = tmp_path / "fcbuild.yaml"
    path.write_text(text)
    return load_config(path)


def test_design_doc_example_expands_to_expected_jobs() -> None:
    plan = make_plan(load_config(FIXTURES / "fcbuild.yaml"))
    assert [job.label for job in plan.jobs] == [
        "enclosure:small", "enclosure:large", "enclosure:large-thick",
        "enclosure-drawings:large", "bracket:default"]
    small = plan.jobs[0]
    assert len(small.exports) == 6  # 2 objects x 3 formats
    assert small.exports[0].path == FIXTURES / "build/enclosure/small/Body-small.step"
    assert small.parameters == {"Spreadsheet.Width": 80, "Params.WallThickness": 2.0}


def test_job_carries_merged_options_and_page_kind() -> None:
    plan = make_plan(load_config(FIXTURES / "fcbuild.yaml"))
    stl = next(e for e in plan.jobs[0].exports if e.format == "stl")
    assert stl.options == {"linear_deflection": 0.05, "angular_deflection": 0.3}
    page = plan.jobs[3].exports[0]
    assert (page.kind, page.format, page.path.suffix) == ("page", "pdf", ".pdf")


def test_selector_build_and_variant() -> None:
    config = load_config(FIXTURES / "fcbuild.yaml")
    assert [j.label for j in make_plan(config, "enclosure").jobs] == [
        "enclosure:small", "enclosure:large", "enclosure:large-thick"]
    assert [j.label for j in make_plan(config, "enclosure:small").jobs] == ["enclosure:small"]


@pytest.mark.parametrize("selector, expected", [
    ("enclosur", "did you mean 'enclosure'"),
    ("enclosure:smal", "did you mean 'small'"),
    ("nothing", "no build named"),
])
def test_bad_selector(selector: str, expected: str) -> None:
    with pytest.raises(ConfigError) as error:
        make_plan(load_config(FIXTURES / "fcbuild.yaml"), selector)
    assert expected in str(error.value)


def test_output_variant_filter(tmp_path: Path) -> None:
    config = config_from(tmp_path, """
version: 1
builds:
  part:
    source: p.FCStd
    variants: {a: {Box.W: 1}, b: {Box.W: 2}}
    outputs:
      - {objects: [Box], formats: [step]}
      - {objects: [Box], formats: [stl], variants: [b]}
""")
    plan = make_plan(config)
    assert [(j.variant, [e.format for e in j.exports]) for j in plan.jobs] == [
        ("a", ["step"]), ("b", ["step", "stl"])]


def test_collision_between_variants(tmp_path: Path) -> None:
    config = config_from(tmp_path, """
version: 1
builds:
  part:
    source: p.FCStd
    variants: {a: {Box.W: 1}, b: {Box.W: 2}}
    outputs: {objects: [Box], formats: [step], output_dir: out}
""")
    with pytest.raises(ConfigError) as error:
        make_plan(config)
    message = str(error.value)
    assert "part:a" in message and "part:b" in message and "Box.step" in message


def test_collision_within_one_output(tmp_path: Path) -> None:
    config = config_from(tmp_path, """
version: 1
builds:
  part:
    source: p.FCStd
    outputs: {objects: [A, B], formats: [step], filename: "same.{ext}"}
""")
    with pytest.raises(ConfigError) as error:
        make_plan(config)
    assert len(error.value.problems) == 1


def test_collision_across_builds_is_reported(tmp_path: Path) -> None:
    config = config_from(tmp_path, """
version: 1
defaults: {output_dir: out}
builds:
  one: {source: p.FCStd, outputs: {objects: [Box], formats: [step]}}
  two: {source: p.FCStd, outputs: {objects: [Box], formats: [step]}}
""")
    with pytest.raises(ConfigError):
        make_plan(config)


def test_source_placeholder_and_default_variant(tmp_path: Path) -> None:
    config = config_from(tmp_path, """
version: 1
builds:
  part:
    source: cad/widget.FCStd
    outputs: {objects: [Box], formats: [fcstd], filename: "{source}-{variant}.{ext}"}
""")
    (job,) = make_plan(config).jobs
    assert job.exports[0].path.name == "widget-default.FCStd"


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
def test_git_describe_placeholder(tmp_path: Path) -> None:
    def git(*args: str) -> None:
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    git("commit", "-q", "--allow-empty", "-m", "x")
    git("tag", "v1.2")
    text = """
version: 1
builds:
  part:
    source: p.FCStd
    outputs: {objects: [Box], formats: [step], filename: "{object}-{git_describe}.{ext}"}
"""
    (job,) = make_plan(config_from(tmp_path, text)).jobs
    assert job.exports[0].path.name == "Box-v1.2.step"


def test_git_describe_failure_is_a_problem_not_a_crash(tmp_path: Path) -> None:
    config = config_from(tmp_path, """
version: 1
builds:
  part:
    source: p.FCStd
    outputs: {objects: [Box], formats: [step], filename: "{git_describe}.{ext}"}
""")
    if shutil.which("git") is None:
        pytest.skip("git not installed")
    with pytest.raises(ConfigError) as error:
        make_plan(config)  # tmp_path is not a git repository
    assert "git_describe" in str(error.value)
