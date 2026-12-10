"""Skip jobs whose outputs are already up to date.

A job's cache key is a hash of everything that decides what it writes: the bytes of the source
file, the variant's parameters, each export (object, format, options, expected solids, where it
goes) and the fcbuild and FreeCAD versions. The key is stored in `build/manifest.json` beside the
SHA-256 of each output, and a job is up to date when its stored key matches *and* every output
file is still on disk with the recorded hash. Deleting or editing an output therefore rebuilds it.

The key also covers every `.FCStd` the source links to, directly or through other linked files
(a shared parameters document, say): their paths and SHA-256s are part of the description. They
are found by reading the `XLink` entries in each file's `Document.xml`, without opening FreeCAD.

What the key cannot see: files that are not FreeCAD links (imported STEP files, spreadsheet
imports). If those change, use `build --no-cache`.
"""

from __future__ import annotations

import hashlib
import json
import os
import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from fcbuild.plan import Job

KEY_FIELD = "cache_key"


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def relative_posix(path: Path, base_dir: Path) -> str:
    return Path(os.path.relpath(path, base_dir)).as_posix()


def linked_documents(path: Path) -> list[Path]:
    """The `.FCStd` files `path` links to directly, resolved against its folder. Never raises."""
    try:
        with zipfile.ZipFile(path) as archive:
            root = ElementTree.fromstring(archive.read("Document.xml"))
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, ElementTree.ParseError):
        return []  # not a readable FCStd: the source hash still covers the file itself
    found: dict[Path, None] = {}
    for element in root.iter("XLink"):
        name = element.get("file")
        if name:  # an empty file means "this document"
            found[Path(os.path.normpath(path.parent / name))] = None
    return [link for link in found if link != path]


def dependency_hashes(source: Path, base_dir: Path) -> dict[str, str]:
    """SHA-256 of every `.FCStd` reachable from `source` through links (`missing` if absent)."""
    hashes: dict[str, str] = {}
    seen = {Path(os.path.normpath(source))}
    pending = [source]
    while pending:
        for link in linked_documents(pending.pop()):
            if link in seen:
                continue
            seen.add(link)
            hashes[relative_posix(link, base_dir)] = sha256_of(link) if link.is_file() else "missing"
            if link.is_file():
                pending.append(link)
    return dict(sorted(hashes.items()))


def job_key(
    job: Job, base_dir: Path, fcbuild_version: str, freecad_version: str | None,
    source_sha256: str | None = None, dependencies: Mapping[str, str] | None = None,
) -> str:
    """The cache key for one job.

    Pass `source_sha256` and `dependencies` (from `dependency_hashes`) to avoid hashing a shared
    source and its links again.
    """
    if dependencies is None:
        dependencies = dependency_hashes(job.source, base_dir)
    description = {
        "source_sha256": source_sha256 or sha256_of(job.source),
        "dependencies": dict(dependencies),
        "parameters": dict(job.parameters),
        "exports": [
            {"object": export.object_name, "kind": export.kind, "format": export.format,
             "path": relative_posix(export.path, base_dir), "options": dict(export.options),
             "expect_solids": export.expect_solids}
            for export in job.exports
        ],
        "fcbuild": fcbuild_version,
        "freecad": freecad_version,
    }
    encoded = json.dumps(description, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def is_up_to_date(entry: Mapping[str, Any] | None, key: str, job: Job, base_dir: Path) -> bool:
    """True if `entry` (from the manifest) was built with `key` and its files are intact."""
    if entry is None or entry.get(KEY_FIELD) != key:
        return False
    recorded = {output["path"]: output["sha256"] for output in entry.get("outputs", [])}
    for export in job.exports:
        expected = recorded.get(relative_posix(export.path, base_dir))
        if expected is None or not export.path.is_file() or sha256_of(export.path) != expected:
            return False
    return True


def split_by_freshness(
    jobs: list[Job], manifest_builds: Mapping[str, Mapping[str, Any]], base_dir: Path,
    fcbuild_version: str, freecad_version: str | None,
) -> tuple[list[Job], list[Job]]:
    """Split `jobs` into (to build, already up to date)."""
    source_hashes: dict[Path, str] = {}
    dependencies: dict[Path, dict[str, str]] = {}
    stale: list[Job] = []
    fresh: list[Job] = []
    for job in jobs:
        if job.source not in source_hashes:
            source_hashes[job.source] = sha256_of(job.source) if job.source.is_file() else ""
        if job.source not in dependencies:
            dependencies[job.source] = dependency_hashes(job.source, base_dir)
        key = job_key(job, base_dir, fcbuild_version, freecad_version, source_hashes[job.source],
                      dependencies[job.source])
        entry = manifest_builds.get(job.build, {}).get(job.variant)
        (fresh if is_up_to_date(entry, key, job, base_dir) else stale).append(job)
    return stale, fresh
