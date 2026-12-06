from __future__ import annotations

import hashlib
import json
from pathlib import Path

from fcbuild import __version__
from fcbuild.config import load_config
from fcbuild.manifest import MANIFEST_RELATIVE_PATH, update_manifest
from fcbuild.plan import Plan, make_plan


def project(tmp_path: Path) -> tuple[Path, Plan]:
    """A config with two variants of one build and one other build; sources and outputs faked."""
    (tmp_path / "part.FCStd").write_bytes(b"source-bytes")
    (tmp_path / "fcbuild.yaml").write_text("""
version: 1
builds:
  part:
    source: part.FCStd
    variants: {a: {Box.W: 1}, b: {Box.W: 2}}
    outputs: {objects: [Box], formats: [step]}
  other:
    source: part.FCStd
    outputs: {objects: [Box], formats: [stl]}
""")
    plan = make_plan(load_config(tmp_path / "fcbuild.yaml"))
    for job in plan.jobs:
        for export in job.exports:
            export.path.parent.mkdir(parents=True, exist_ok=True)
            export.path.write_bytes(f"{job.label}:{export.format}".encode())
    return tmp_path / MANIFEST_RELATIVE_PATH, plan


def write(path: Path, tmp_path: Path, plan: Plan, labels: list[str]) -> dict[str, dict[str, dict]]:  # type: ignore[type-arg]
    built = [job for job in plan.jobs if job.label in labels]
    versions = {job.source: "1.1.4" for job in plan.jobs}
    update_manifest(path, tmp_path, plan, built, versions, __version__)
    return json.loads(path.read_text())["builds"]  # type: ignore[no-any-return]


def test_entry_contents(tmp_path: Path) -> None:
    path, plan = project(tmp_path)
    builds = write(path, tmp_path, plan, ["part:a"])
    entry = builds["part"]["a"]
    assert entry["source"] == "part.FCStd"
    assert entry["source_sha256"] == hashlib.sha256(b"source-bytes").hexdigest()
    assert entry["parameters"] == {"Box.W": 1}
    assert entry["freecad"] == "1.1.4" and entry["fcbuild"] == __version__
    (output,) = entry["outputs"]
    assert output["path"] == "build/part/a/Box.step"
    assert output["sha256"] == hashlib.sha256(b"part:a:step").hexdigest()
    assert output["bytes"] == len(b"part:a:step")


def test_partial_build_keeps_other_entries(tmp_path: Path) -> None:
    path, plan = project(tmp_path)
    write(path, tmp_path, plan, ["part:a", "part:b", "other:default"])
    builds = write(path, tmp_path, plan, ["part:a"])
    assert sorted(builds["part"]) == ["a", "b"]
    assert "other" in builds


def test_entries_for_variants_removed_from_config_are_dropped(tmp_path: Path) -> None:
    path, plan = project(tmp_path)
    write(path, tmp_path, plan, ["part:a", "part:b", "other:default"])
    document = json.loads(path.read_text())
    document["builds"]["part"]["gone"] = {"outputs": []}
    document["builds"]["removed-build"] = {"x": {"outputs": []}}
    path.write_text(json.dumps(document))
    builds = write(path, tmp_path, plan, ["part:a"])
    assert sorted(builds) == ["other", "part"]
    assert sorted(builds["part"]) == ["a", "b"]


def test_corrupt_or_foreign_manifest_is_replaced(tmp_path: Path) -> None:
    path, plan = project(tmp_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json")
    assert list(write(path, tmp_path, plan, ["part:a"])) == ["part"]
    path.write_text(json.dumps({"manifest_version": 99, "builds": {"x": {}}}))
    assert list(write(path, tmp_path, plan, ["part:a"])) == ["part"]


def test_manifest_is_deterministic_and_leaves_no_temp_file(tmp_path: Path) -> None:
    path, plan = project(tmp_path)
    write(path, tmp_path, plan, ["part:b", "part:a", "other:default"])
    first = path.read_text()
    write(path, tmp_path, plan, ["part:a", "other:default", "part:b"])
    assert path.read_text() == first
    assert [p.name for p in path.parent.iterdir() if p.is_file()] == ["manifest.json"]
