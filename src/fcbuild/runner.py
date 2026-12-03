"""Launch the FreeCAD worker for one job and collect its result (orchestrator side)."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from fcbuild.freecad_locator import FreeCADInstall

JOB_ENV_VAR = "FCBUILD_JOB"


@dataclass(frozen=True)
class WorkerOutcome:
    """What came back from one worker process."""

    ok: bool
    error: str | None
    result: dict[str, Any] = field(default_factory=dict)
    returncode: int = 0
    log: str = ""


def run_job(
    freecad: FreeCADInstall, job: dict[str, Any], timeout_seconds: float = 600
) -> WorkerOutcome:
    """Run one job in a fresh FreeCADCmd process.

    The job path travels in FCBUILD_JOB (FreeCADCmd argument passing is awkward). A worker that
    crashes or times out yields a failed outcome; it never takes this process down.
    """
    with tempfile.TemporaryDirectory(prefix="fcbuild-") as work_dir_name:
        work_dir = Path(work_dir_name)
        job_path = work_dir / "job.json"
        result_path = work_dir / "result.json"
        job_path.write_text(json.dumps({**job, "result_path": str(result_path)}))

        worker_script = resources.files("fcbuild.worker").joinpath("main.py")
        with resources.as_file(worker_script) as script_path:
            try:
                completed = subprocess.run(
                    [str(freecad.executable), str(script_path)],
                    env={**os.environ, JOB_ENV_VAR: str(job_path)},
                    capture_output=True,
                    text=True,
                    timeout=timeout_seconds,
                    check=False,
                )
            except subprocess.TimeoutExpired:
                return WorkerOutcome(False, f"worker timed out after {timeout_seconds}s")

        log = completed.stdout + completed.stderr
        if not result_path.is_file():
            return WorkerOutcome(
                False,
                f"worker died without a result (exit code {completed.returncode})",
                returncode=completed.returncode,
                log=log,
            )
        result: dict[str, Any] = json.loads(result_path.read_text())
        return WorkerOutcome(
            ok=bool(result.get("ok")),
            error=result.get("error"),
            result=result,
            returncode=completed.returncode,
            log=log,
        )
