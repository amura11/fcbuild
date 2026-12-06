"""build/manifest.json: every output with its variant, parameters and SHA-256.

The SHA-256 of an output says exactly which bytes this build produced. It is not a promise that
a rebuild yields the same bytes: STEP, IGES, 3MF and FCStd embed the time they were written, so
only BREP, STL and OBJ hash identically from run to run.

Partial builds (`fcbuild build enclosure:small`) update only their own entries; entries for
variants that are no longer in the config are dropped.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from fcbuild.plan import Job, Plan

MANIFEST_VERSION = 1
MANIFEST_RELATIVE_PATH = Path("build") / "manifest.json"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _relative(path: Path, base_dir: Path) -> str:
    return Path(os.path.relpath(path, base_dir)).as_posix()


def _entry(
    job: Job, base_dir: Path, fcbuild_version: str, freecad_version: str | None
) -> dict[str, Any]:
    return {
        "source": _relative(job.source, base_dir),
        "source_sha256": sha256_of(job.source),
        "parameters": dict(job.parameters),
        "fcbuild": fcbuild_version,
        "freecad": freecad_version,
        "outputs": [
            {"object": export.object_name, "format": export.format,
             "path": _relative(export.path, base_dir), "sha256": sha256_of(export.path),
             "bytes": export.path.stat().st_size}
            for export in job.exports
        ],
    }


def _load_existing(path: Path) -> dict[str, dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("manifest_version") == MANIFEST_VERSION:
            builds: dict[str, dict[str, Any]] = data["builds"]
            return builds
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    return {}


def update_manifest(
    path: Path, base_dir: Path, full_plan: Plan, built: list[Job],
    freecad_versions: Mapping[Path, str | None], fcbuild_version: str,
) -> None:
    """Record `built` (jobs whose files are on disk) and keep other still-planned entries."""
    current = {(job.build, job.variant) for job in full_plan.jobs}
    builds: dict[str, dict[str, Any]] = {}
    for build_name, variants in _load_existing(path).items():
        for variant_name, entry in variants.items():
            if (build_name, variant_name) in current:
                builds.setdefault(build_name, {})[variant_name] = entry
    for job in built:
        builds.setdefault(job.build, {})[job.variant] = _entry(
            job, base_dir, fcbuild_version, freecad_versions.get(job.source))

    document = {
        "manifest_version": MANIFEST_VERSION,
        "builds": {name: dict(sorted(variants.items())) for name, variants in sorted(builds.items())},
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)  # never leave a half-written manifest
