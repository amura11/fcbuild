"""Launch the FreeCAD worker and collect its results (orchestrator side).

One worker process per source file: it opens the document fresh for each variant. A worker that
crashes or times out fails its unfinished variants; it never takes this process down.
"""

from __future__ import annotations

import dataclasses
import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Mapping, Sequence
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
    staged: tuple[tuple[str, str], ...] = ()  # (staged, final) files awaiting commit
    created_dirs: tuple[str, ...] = ()  # directories made for them, removed again if discarded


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
    freecad: FreeCADInstall, plan: Plan, timeout_seconds: float = 600, dry_run: bool = False
) -> list[SourceOutcome]:
    """Run every job, one worker per source file, in plan order.

    With `dry_run` each variant is applied, recomputed and validated but nothing is written.
    """
    by_source: dict[Path, list[Job]] = {}
    for job in plan.jobs:
        by_source.setdefault(job.source, []).append(job)
    return [
        run_source(freecad, source, jobs, timeout_seconds, dry_run)
        for source, jobs in by_source.items()
    ]


def build_request(
    source: Path, jobs: Sequence[Job], result_path: Path, dry_run: bool = False,
    defer_commit: bool = False,
) -> protocol.JobRequest:
    return {
        "protocol": protocol.PROTOCOL_VERSION,
        "mode": protocol.MODE_BUILD,
        "source": str(source),
        "result_path": str(result_path),
        "dry_run": dry_run,
        "defer_commit": defer_commit,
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


@dataclass(frozen=True)
class WorkerRun:
    """The raw result of one worker process."""

    events: list[dict[str, Any]]
    log: str  # the worker's stdout + stderr, for diagnosing failures
    failure: str | None  # why it stopped early (crash, timeout), or None if it finished
    freecad_version: str | None


def gui_stage_problem(freecad: FreeCADInstall) -> str | None:
    """Why pdf and png output cannot be produced with this FreeCAD here, or None if it can."""
    if freecad.gui_executable is None:
        return ("pdf and png output need the FreeCAD GUI program beside FreeCADCmd, "
                "and none was found")
    if sys.platform.startswith("linux") and shutil.which("xvfb-run") is None:
        return "pdf and png output need a virtual display: install xvfb (xvfb-run was not found)"
    return None


def _worker_command(
    freecad: FreeCADInstall, entry_script: Path, gui: bool
) -> tuple[list[str], dict[str, str]]:
    """The command line and environment that start a worker (GUI ones under a virtual display)."""
    if not gui:
        return [str(freecad.executable), str(entry_script)], {}
    assert freecad.gui_executable is not None  # callers check gui_stage_problem first
    command = [str(freecad.gui_executable), str(entry_script)]
    if not sys.platform.startswith("linux"):
        return command, {}
    # Qt would otherwise pick up the desktop's Wayland socket instead of the virtual display.
    environment = {"QT_QPA_PLATFORM": "xcb"}
    return ["xvfb-run", "-a", "-s", "-screen 0 1280x1024x24", *command], environment


def _private_user_directories(work_dir: Path) -> dict[str, str]:
    """A throwaway home for the GUI program, so a build neither depends on nor changes the user's
    FreeCAD preferences (and a newer FreeCAD cannot stop at a first-run dialog over an older
    FreeCAD's settings). Windows keeps FreeCAD's settings elsewhere and is left alone."""
    if sys.platform.startswith("win"):
        return {}
    home = work_dir / "home"
    home.mkdir()
    return {
        "HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config"),
        "XDG_DATA_HOME": str(home / ".local" / "share"), "XDG_CACHE_HOME": str(home / ".cache"),
    }


def execute_worker(
    freecad: FreeCADInstall, request: Mapping[str, Any], timeout_seconds: float, gui: bool = False
) -> WorkerRun:
    """Run one worker with `request` (plus a result path) and read back what it reported.

    `gui` runs it in the GUI program under a virtual display, for pdf and png output.
    """
    with tempfile.TemporaryDirectory(prefix="fcbuild-") as work_dir_name:
        work_dir = Path(work_dir_name)
        result_path = work_dir / "result.jsonl"
        job_path = work_dir / "job.json"
        job_path.write_text(json.dumps({**request, "result_path": str(result_path)}),
                            encoding="utf-8")
        entry_script = _stage_worker(work_dir)

        log = ""
        failure: str | None
        command, extra_environment = _worker_command(freecad, entry_script, gui)
        environment = {**os.environ, **extra_environment}
        if gui:
            environment.pop("WAYLAND_DISPLAY", None)
            environment.update(_private_user_directories(work_dir))
        environment[JOB_ENV_VAR] = str(job_path)
        environment[WORKER_ROOT_ENV_VAR] = str(work_dir)
        try:
            completed = subprocess.run(
                command, env=environment, capture_output=True, text=True,
                timeout=timeout_seconds, check=False,
            )
            log = completed.stdout + completed.stderr
            failure = f"worker died (exit code {completed.returncode})"
        except subprocess.TimeoutExpired as expired:
            log = _decode(expired.stdout) + _decode(expired.stderr)
            failure = f"worker timed out after {timeout_seconds:g}s"

        events = _read_events(result_path)
        if any(event.get("event") == protocol.EVENT_DONE for event in events):
            failure = None
        version = next(
            (event["freecad_version"] for event in events
             if event.get("event") == protocol.EVENT_STARTED), None)
        return WorkerRun(events, log, failure, version)


def log_hint(run: WorkerRun) -> str:
    """When a worker produced nothing at all, FreeCAD's own last words are the best clue."""
    if run.events:
        return ""
    lines = [line.strip() for line in run.log.splitlines() if line.strip()]
    tail = " | ".join(lines[-3:])
    return f" (no output from the worker; FreeCAD said: {tail[-300:]})" if tail else ""


def _only(jobs: Sequence[Job], gui: bool) -> list[Job]:
    """Each job reduced to its gui (or headless) exports; jobs left with none are dropped."""
    reduced = [
        dataclasses.replace(job, exports=tuple(
            export for export in job.exports if (export.format in protocol.GUI_FORMATS) == gui))
        for job in jobs
    ]
    return [job for job in reduced if job.exports]


def run_source(
    freecad: FreeCADInstall, source: Path, jobs: Sequence[Job], timeout_seconds: float = 600,
    dry_run: bool = False,
) -> SourceOutcome:
    """Build every job of one source: a headless pass, then (if needed) a GUI pass.

    A variant that needs both passes is only moved into place once both succeeded, so a failed
    pdf never leaves its step file behind.
    """
    headless_jobs = list(jobs) if dry_run else _only(jobs, gui=False)
    gui_jobs = [] if dry_run else _only(jobs, gui=True)
    defer = bool(gui_jobs)  # the orchestrator commits, once it knows how both passes went

    outcomes: dict[str, list[VariantOutcome]] = {job.label: [] for job in jobs}
    logs: list[str] = []
    version: str | None = None

    if headless_jobs:
        run = execute_worker(
            freecad, build_request(source, headless_jobs, Path(), dry_run, defer), timeout_seconds)
        logs.append(run.log)
        version = run.freecad_version
        for outcome in _outcomes(headless_jobs, run.events, run.failure and run.failure + log_hint(run)):
            outcomes[outcome.label].append(outcome)

    healthy = {label for label, parts in outcomes.items() if all(part.ok for part in parts)}
    gui_jobs = [job for job in gui_jobs if job.label in healthy]  # no point rendering a failure
    if gui_jobs:
        problem = gui_stage_problem(freecad)
        if problem is not None:
            for job in gui_jobs:
                outcomes[job.label].append(VariantOutcome(job.label, False, (problem,), (), ()))
        else:
            run = execute_worker(
                freecad, build_request(source, gui_jobs, Path(), dry_run, defer), timeout_seconds,
                gui=True)
            logs.append(run.log)
            version = version or run.freecad_version
            for outcome in _outcomes(gui_jobs, run.events, run.failure and run.failure + log_hint(run)):
                outcomes[outcome.label].append(outcome)

    merged = [_merge(job.label, outcomes[job.label], defer) for job in jobs]
    return SourceOutcome(
        source=source, variants=tuple(merged), freecad_version=version, log="\n".join(logs))


def _merge(label: str, parts: list[VariantOutcome], deferred: bool) -> VariantOutcome:
    """Combine a variant's per-pass outcomes; commit or discard its staged files if deferred."""
    ok = all(part.ok for part in parts)
    errors = [error for part in parts for error in part.errors]
    staged = [pair for part in parts for pair in part.staged]
    written = [path for part in parts for path in part.written]
    created = [directory for part in parts for directory in part.created_dirs]
    if deferred and ok:
        try:
            written = _commit(staged)
        except OSError as error:
            ok = False
            errors.append(f"could not move the finished files into place: {error}")
            _discard(staged, created)
    elif deferred:
        _discard(staged, created)
    return VariantOutcome(
        label=label, ok=ok, errors=tuple(errors),
        warnings=tuple(warning for part in parts for warning in part.warnings),
        written=tuple(written), traceback=next((p.traceback for p in parts if p.traceback), None))


def _commit(staged: Sequence[tuple[str, str]]) -> list[Path]:
    for staged_path, final_path in staged:
        os.replace(staged_path, final_path)
    _remove_empty_staging_dirs(staged)
    return [Path(final_path) for _, final_path in staged]


def _discard(staged: Sequence[tuple[str, str]], created_dirs: Sequence[str]) -> None:
    for staged_path, _ in staged:
        try:
            os.remove(staged_path)
        except OSError:
            pass
    _remove_empty_staging_dirs(staged)
    for directory in reversed(created_dirs):  # a failed variant leaves no empty folders either
        try:
            os.rmdir(directory)
        except OSError:
            pass


def _remove_empty_staging_dirs(staged: Sequence[tuple[str, str]]) -> None:
    for directory in {os.path.dirname(staged_path) for staged_path, _ in staged}:
        try:
            os.rmdir(directory)
        except OSError:
            pass


@dataclass(frozen=True)
class WorkerProblem:
    location: str
    severity: str
    message: str


def verify_source(
    freecad: FreeCADInstall, source: Path, document_location: str,
    checks: list[protocol.VerifyCheck], timeout_seconds: float = 300,
) -> tuple[list[WorkerProblem], WorkerRun]:
    """Run model-level checks against one source. Problems come back keyed by config location."""
    request: protocol.VerifyRequest = {
        "protocol": protocol.PROTOCOL_VERSION, "mode": protocol.MODE_VERIFY,
        "source": str(source), "result_path": "", "document_location": document_location,
        "checks": checks,
    }
    run = execute_worker(freecad, request, timeout_seconds)
    problems = [
        WorkerProblem(event["location"], event["severity"], event["message"])
        for event in run.events if event.get("event") == protocol.EVENT_PROBLEM
    ]
    if run.failure:
        problems.append(WorkerProblem(
            document_location, "error", f"checking this file: {run.failure}{log_hint(run)}"))
    return problems, run


@dataclass(frozen=True)
class SmokeResult:
    format: str
    status: str  # "ok", "fail" or "skip"
    detail: str


def smoke_test(
    freecad: FreeCADInstall, formats: Sequence[str], gui: bool = False, timeout_seconds: float = 300
) -> tuple[list[SmokeResult], str | None]:
    """Export a built-in box in each format. Returns (one result per format, why it stopped early)."""
    with tempfile.TemporaryDirectory(prefix="fcbuild-smoke-") as directory:
        request: protocol.SmokeRequest = {
            "protocol": protocol.PROTOCOL_VERSION, "mode": protocol.MODE_SMOKE,
            "result_path": "", "directory": directory, "formats": list(formats),
        }
        run = execute_worker(freecad, request, timeout_seconds, gui=gui)
    results = [
        SmokeResult(event["format"], event["status"], event["detail"])
        for event in run.events if event.get("event") == protocol.EVENT_SMOKE
    ]
    for name in formats:
        if not any(result.format == name for result in results):
            reason = (run.failure or "no result") + log_hint(run)
            results.append(SmokeResult(name, "fail", reason))
    return results, run.failure


def inspect_source(
    freecad: FreeCADInstall, source: Path, timeout_seconds: float = 300
) -> tuple[dict[str, Any] | None, str]:
    """Describe a document. Returns (description or None, error text)."""
    request: protocol.InspectRequest = {
        "protocol": protocol.PROTOCOL_VERSION, "mode": protocol.MODE_INSPECT,
        "source": str(source), "result_path": "",
    }
    run = execute_worker(freecad, request, timeout_seconds)
    for event in run.events:
        if event.get("event") == protocol.EVENT_INSPECT:
            document: dict[str, Any] = event["document"]
            document["freecad_version"] = run.freecad_version
            return document, ""
    reasons = [e["message"] for e in run.events if e.get("event") == protocol.EVENT_PROBLEM]
    return None, "; ".join(reasons) or (run.failure or "worker produced no description") + log_hint(run)


def _stage_worker(work_dir: Path) -> Path:
    """Copy the worker package out of fcbuild (it may be inside a zipapp); return the entry script."""
    package_dir = work_dir / WORKER_PACKAGE_NAME
    package_dir.mkdir()
    for entry in resources.files("fcbuild.worker").iterdir():
        if entry.name.endswith(".py"):
            (package_dir / entry.name).write_text(entry.read_text(encoding="utf-8"), encoding="utf-8")
    return package_dir / "worker_entry.py"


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
                traceback=result.get("traceback"),
                staged=tuple((pair[0], pair[1]) for pair in result.get("staged", [])),
                created_dirs=tuple(result.get("created_dirs", []))))
            continue
        if job.label == in_flight:
            reason = f"{failure or 'worker stopped'} while building this variant"
        elif in_flight is not None:
            reason = f"not run: {failure or 'worker stopped'} while building {in_flight}"
        else:
            reason = failure or "worker produced no result"
        outcomes.append(VariantOutcome(job.label, False, (reason,), (), ()))
    return outcomes
