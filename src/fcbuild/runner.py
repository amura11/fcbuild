"""Launch the FreeCAD worker and collect its results (orchestrator side).

One worker process per source file: it opens the document fresh for each variant. A worker that
crashes or times out fails its unfinished variants; it never takes this process down.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from fcbuild.freecad_locator import FreeCADInstall
from fcbuild.plan import Job, Plan
from fcbuild.worker import protocol

JOB_ENV_VAR = "FCBUILD_JOB"
WORKER_ROOT_ENV_VAR = "FCBUILD_WORKER_ROOT"
WORKER_PACKAGE_NAME = "fcbuild_worker"  # what the worker package is called once staged


@dataclass(frozen=True)
class VariantOutcome:
    label: str  # "build:variant"
    ok: bool
    errors: tuple[str, ...]
    warnings: tuple[str, ...]
    written: tuple[Path, ...]
    traceback: str | None = None


@dataclass(frozen=True)
class SourceOutcome:
    source: Path
    variants: tuple[VariantOutcome, ...]  # in job order
    freecad_version: str | None
    log: str  # the worker's stdout + stderr, for diagnosing failures

    @property
    def ok(self) -> bool:
        return all(variant.ok for variant in self.variants)


def run_plan(
    freecad: FreeCADInstall, plan: Plan, timeout_seconds: float = 600
) -> list[SourceOutcome]:
    """Run every job, one worker per source file, in plan order."""
    by_source: dict[Path, list[Job]] = {}
    for job in plan.jobs:
        by_source.setdefault(job.source, []).append(job)
    return [
        run_source(freecad, source, jobs, timeout_seconds) for source, jobs in by_source.items()
    ]


def build_request(source: Path, jobs: Sequence[Job], result_path: Path) -> protocol.JobRequest:
    return {
        "protocol": protocol.PROTOCOL_VERSION,
        "source": str(source),
        "result_path": str(result_path),
        "variants": [
            {
                "id": job.label,
                "parameters": dict(job.parameters),
                "exports": [
                    {
                        "object": export.object_name,
                        "kind": export.kind,
                        "format": export.format,
                        "path": str(export.path),
                        "options": dict(export.options),
                        "expect_solids": export.expect_solids,
                    }
                    for export in job.exports
                ],
            }
            for job in jobs
        ],
    }


def run_source(
    freecad: FreeCADInstall, source: Path, jobs: Sequence[Job], timeout_seconds: float = 600
) -> SourceOutcome:
    with tempfile.TemporaryDirectory(prefix="fcbuild-") as work_dir_name:
        work_dir = Path(work_dir_name)
        result_path = work_dir / "result.jsonl"
        job_path = work_dir / "job.json"
        job_path.write_text(json.dumps(build_request(source, jobs, result_path)), encoding="utf-8")
        entry_script = _stage_worker(work_dir)

        failure: str | None = None
        log = ""
        try:
            completed = subprocess.run(
                [str(freecad.executable), str(entry_script)],
                env={**os.environ, JOB_ENV_VAR: str(job_path), WORKER_ROOT_ENV_VAR: str(work_dir)},
                capture_output=True, text=True, timeout=timeout_seconds, check=False,
            )
            log = completed.stdout + completed.stderr
            failure = f"worker died (exit code {completed.returncode})"
        except subprocess.TimeoutExpired as expired:
            log = _decode(expired.stdout) + _decode(expired.stderr)
            failure = f"worker timed out after {timeout_seconds:g}s"

        events = _read_events(result_path)
        done = any(event.get("event") == protocol.EVENT_DONE for event in events)
        version = next(
            (event["freecad_version"] for event in events
             if event.get("event") == protocol.EVENT_STARTED), None)
        return SourceOutcome(
            source=source,
            variants=tuple(_outcomes(jobs, events, None if done else failure)),
            freecad_version=version,
            log=log,
        )


def _stage_worker(work_dir: Path) -> Path:
    """Copy the worker package out of fcbuild (it may be inside a zipapp) and return main.py."""
    package_dir = work_dir / WORKER_PACKAGE_NAME
    package_dir.mkdir()
    for entry in resources.files("fcbuild.worker").iterdir():
        if entry.name.endswith(".py"):
            (package_dir / entry.name).write_text(entry.read_text(encoding="utf-8"), encoding="utf-8")
    return package_dir / "main.py"


def _decode(output: str | bytes | None) -> str:
    if output is None:
        return ""
    return output if isinstance(output, str) else output.decode(errors="replace")


def _read_events(result_path: Path) -> list[dict[str, Any]]:
    if not result_path.is_file():
        return []
    events: list[dict[str, Any]] = []
    for line in result_path.read_text(encoding="utf-8").splitlines():
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            break  # a crash can cut the last line short
    return events


def _outcomes(
    jobs: Sequence[Job], events: list[dict[str, Any]], failure: str | None
) -> list[VariantOutcome]:
    finished = {e["id"]: e for e in events if e.get("event") == protocol.EVENT_VARIANT}
    started = [e["id"] for e in events if e.get("event") == protocol.EVENT_VARIANT_START]
    in_flight = next((label for label in started if label not in finished), None)
    outcomes: list[VariantOutcome] = []
    for job in jobs:
        result = finished.get(job.label)
        if result is not None:
            outcomes.append(VariantOutcome(
                label=job.label, ok=bool(result["ok"]), errors=tuple(result["errors"]),
                warnings=tuple(result["warnings"]),
                written=tuple(Path(path) for path in result["written"]),
                traceback=result.get("traceback")))
            continue
        if job.label == in_flight:
            reason = f"{failure or 'worker stopped'} while building this variant"
        elif in_flight is not None:
            reason = f"not run: {failure or 'worker stopped'} while building {in_flight}"
        else:
            reason = failure or "worker produced no result"
        outcomes.append(VariantOutcome(job.label, False, (reason,), (), ()))
    return outcomes
