"""build/manifest.json: every output with its variant, parameters and SHA-256.

Each variant also records its cache key (see cache.py), which is how `build` skips work that is
already done.

The SHA-256 of an output says exactly which bytes this build produced. It is not a promise that
a rebuild yields the same bytes: STEP, IGES, 3MF and FCStd embed the time they were written, so
only BREP, STL and OBJ hash identically from run to run.

Partial builds (`fcbuild build enclosure:small`) update only their own entries; entries for
variants that are no longer in the config are dropped.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from fcbuild.cache import KEY_FIELD, dependency_hashes, job_key, relative_posix, sha256_of
from fcbuild.plan import Job, Plan

MANIFEST_VERSION = 1
MANIFEST_RELATIVE_PATH = Path("build") / "manifest.json"  # the default; see Config.manifest_file


def _entry(
    job: Job, base_dir: Path, fcbuild_version: str, freecad_version: str | None
) -> dict[str, Any]:
    return {
        "source": relative_posix(job.source, base_dir),
        "source_sha256": sha256_of(job.source),
        "dependencies": dependency_hashes(job.source, base_dir),
        KEY_FIELD: job_key(job, base_dir, fcbuild_version, freecad_version),
        "parameters": dict(job.parameters),
        "fcbuild": fcbuild_version,
        "freecad": freecad_version,
        "outputs": [
            {"object": export.object_name, "format": export.format,
             "path": relative_posix(export.path, base_dir), "sha256": sha256_of(export.path),
             "bytes": export.path.stat().st_size}
            for export in job.exports
        ],
    }


def load_manifest(path: Path) -> dict[str, dict[str, Any]]:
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
    for build_name, variants in load_manifest(path).items():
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
    text = json.dumps(document, indent=2) + "\n"
    try:
        if path.read_text(encoding="utf-8") == text:
            return  # nothing changed (everything was up to date): leave the file alone
    except OSError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)  # never leave a half-written manifest
