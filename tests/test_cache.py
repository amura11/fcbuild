"""The build cache: skip jobs whose key and output files are unchanged."""

from __future__ import annotations

import json
import os
import shutil
import textwrap
from pathlib import Path

import pytest

from fcbuild.cache import is_up_to_date, job_key, split_by_freshness
from fcbuild.cli import EXIT_OK, main
from fcbuild.config import load_config
from fcbuild.freecad_locator import FreeCADInstall
from fcbuild.plan import Job, make_plan

SAMPLE = Path(__file__).parent / "fixtures" / "sample.FCStd"


def config_text(width: str = "30", deflection: str = "0.05") -> str:
    return textwrap.dedent(f"""\
        version: 1
        builds:
          box:
            source: model.FCStd
            variants:
              small: {{Spreadsheet.Width: {width}}}
              large: {{Spreadsheet.Width: 80}}
            outputs: {{objects: [Body], formats: [step, stl], stl: {{linear_deflection: {deflection}}}}}
        """)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    shutil.copy(SAMPLE, tmp_path / "model.FCStd")
    (tmp_path / "fcbuild.yaml").write_text(config_text())
    return tmp_path


def jobs_of(project: Path) -> dict[str, Job]:
    plan = make_plan(load_config(project / "fcbuild.yaml"))
    return {job.variant: job for job in plan.jobs}


def key(project: Path, variant: str = "small", fcbuild: str = "1", freecad: str | None = "1.1.4") -> str:
    return job_key(jobs_of(project)[variant], project, fcbuild, freecad)


def test_key_is_stable_and_sensitive_to_every_input(project: Path) -> None:
    original = key(project)
    assert key(project) == original
    assert key(project, "large") != original  # different parameters
    assert key(project, fcbuild="2") != original
    assert key(project, freecad="1.0.2") != original
    assert key(project, freecad=None) != original

    (project / "fcbuild.yaml").write_text(config_text(width="31"))
    assert key(project) != original  # a parameter changed
    (project / "fcbuild.yaml").write_text(config_text(deflection="0.01"))
    assert key(project) != original  # a format option changed
    (project / "fcbuild.yaml").write_text(config_text())
    assert key(project) == original

    (project / "model.FCStd").write_bytes(b"edited")
    assert key(project) != original  # the model changed


def test_key_ignores_where_the_project_lives(project: Path, tmp_path_factory: pytest.TempPathFactory) -> None:
    elsewhere = tmp_path_factory.mktemp("copy")
    shutil.copy(project / "model.FCStd", elsewhere)
    (elsewhere / "fcbuild.yaml").write_text(config_text())
    assert key(elsewhere) == key(project)  # so a CI cache restored on another machine still hits


def test_up_to_date_needs_the_files_to_be_intact(project: Path) -> None:
    job = jobs_of(project)["small"]
    job.exports[0].path.parent.mkdir(parents=True)
    for export in job.exports:
        export.path.write_bytes(b"output")
    from fcbuild.cache import sha256_of

    entry = {"cache_key": key(project), "outputs": [
        {"path": os.path.relpath(export.path, project), "sha256": sha256_of(export.path)}
        for export in job.exports]}
    assert is_up_to_date(entry, key(project), job, project)
    assert not is_up_to_date(None, key(project), job, project)
    assert not is_up_to_date({**entry, "cache_key": "old"}, key(project), job, project)
    job.exports[1].path.write_bytes(b"hand edited")
    assert not is_up_to_date(entry, key(project), job, project)
    job.exports[1].path.unlink()
    assert not is_up_to_date(entry, key(project), job, project)


def test_split_treats_entries_without_a_key_as_stale(project: Path) -> None:
    jobs = list(jobs_of(project).values())
    old_manifest = {"box": {"small": {"outputs": []}}}  # written before the cache existed
    stale, fresh = split_by_freshness(jobs, old_manifest, project, "1", "1.1.4")
    assert len(stale) == 2 and fresh == []


# --- end to end, with the real worker -------------------------------------------------------


def stamps(project: Path) -> dict[str, int]:
    return {str(path.relative_to(project)): path.stat().st_mtime_ns
            for path in sorted((project / "build").rglob("*")) if path.is_file()}


def test_second_build_does_nothing(
    freecad: FreeCADInstall, project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["build"]) == EXIT_OK
    before = stamps(project)
    capsys.readouterr()
    assert main(["build"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "skip  box:small  (up to date)" in out and "skip  box:large  (up to date)" in out
    assert "0 built, 2 up to date, 0 failed" in out
    assert stamps(project) == before


def test_only_what_changed_is_rebuilt(
    freecad: FreeCADInstall, project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["build"]) == EXIT_OK
    (project / "fcbuild.yaml").write_text(config_text(width="31"))  # touches `small` only
    capsys.readouterr()
    assert main(["build"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "ok    box:small" in out and "skip  box:large" in out and "1 built, 1 up to date" in out


def test_a_deleted_or_edited_output_is_rebuilt(
    freecad: FreeCADInstall, project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["build"]) == EXIT_OK
    (project / "build/box/small/Body.stl").unlink()
    (project / "build/box/large/Body.step").write_bytes(b"tampered")
    capsys.readouterr()
    assert main(["build"]) == EXIT_OK
    assert "ok    box:small" in capsys.readouterr().out
    assert (project / "build/box/small/Body.stl").is_file()
    assert (project / "build/box/large/Body.step").read_bytes() != b"tampered"


def test_no_cache_rebuilds_everything(
    freecad: FreeCADInstall, project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["build"]) == EXIT_OK
    capsys.readouterr()
    assert main(["build", "--no-cache"]) == EXIT_OK
    out = capsys.readouterr().out
    assert "skip" not in out and "2 built, 0 failed" in out


def test_manifest_records_the_key_and_keeps_skipped_entries(
    freecad: FreeCADInstall, project: Path
) -> None:
    assert main(["build"]) == EXIT_OK
    first = json.loads((project / "build/manifest.json").read_text())
    assert main(["build"]) == EXIT_OK  # everything skipped: entries must survive
    second = json.loads((project / "build/manifest.json").read_text())
    assert second == first
    assert first["builds"]["box"]["small"]["cache_key"] == key(project, fcbuild=_version(), freecad=freecad.version)


def _version() -> str:
    from fcbuild import __version__

    return __version__


def test_manifest_path_can_be_configured(freecad: FreeCADInstall, project: Path) -> None:
    text = (project / "fcbuild.yaml").read_text()
    (project / "fcbuild.yaml").write_text("manifest: state/fcbuild-manifest.json\n" + text)
    assert main(["build"]) == EXIT_OK
    assert (project / "state" / "fcbuild-manifest.json").is_file()
    assert not (project / "build" / "manifest.json").exists()
    assert main(["build"]) == EXIT_OK  # the cache reads it back from the new place
