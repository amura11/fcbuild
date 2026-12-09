"""The job/result contract between the orchestrator and the FreeCAD worker.

Both sides import this module, so it must stay free of FreeCAD and of anything outside the
standard library. The worker may run on an older Python than the orchestrator: no 3.11-only
typing features here.

Job: one JSON file (path in FCBUILD_JOB) describing one source file and every variant to build.

Result: a JSON-lines file written as the worker goes, so a crash in the middle (OCCT segfaults
happen) still leaves the results of the variants that finished:

    {"event": "started", "protocol": 1, "freecad_version": "1.1.4"}
    {"event": "variant_start", "id": "enclosure:small"}
    {"event": "variant", "id": "enclosure:small", "ok": true, "errors": [], ...}
    {"event": "done"}
"""

from __future__ import annotations

from typing import Any, TypedDict

PROTOCOL_VERSION = 1

EVENT_STARTED = "started"
EVENT_VARIANT_START = "variant_start"
EVENT_VARIANT = "variant"
EVENT_DONE = "done"
EVENT_PROBLEM = "problem"  # verify mode: {"location", "severity", "message"}
EVENT_INSPECT = "inspect"  # inspect mode: {"document": {...}}

MODE_BUILD = "build"
MODE_VERIFY = "verify"
MODE_INSPECT = "inspect"
MODE_SMOKE = "smoke"  # `fcbuild doctor`: export a tiny built-in model in every format
EVENT_SMOKE = "smoke"  # smoke mode: {"format", "ok", "detail"}

# Formats that need FreeCAD's GUI modules (TechDraw, the 3D view), so they run in a second pass
# under a virtual display instead of in FreeCADCmd.
GUI_FORMATS = frozenset({"pdf", "png"})

CHECK_PARAMETER = "parameter"
CHECK_OBJECT = "object"
CHECK_PAGE = "page"

KIND_OBJECT = "object"
KIND_PAGE = "page"


class ExportRequest(TypedDict):
    object: str  # Label, then Name
    kind: str  # KIND_OBJECT or KIND_PAGE
    format: str
    path: str  # absolute destination
    options: dict[str, Any]
    expect_solids: int | None


class VariantRequest(TypedDict):
    id: str  # unique within the job, e.g. "enclosure:small"
    parameters: dict[str, Any]  # "Object.Property" -> value
    exports: list[ExportRequest]


class JobRequest(TypedDict):
    protocol: int
    mode: str  # MODE_BUILD
    source: str
    result_path: str
    variants: list[VariantRequest]
    dry_run: bool  # apply, recompute and validate everything, but write no files
    defer_commit: bool  # stage files and report them; the orchestrator moves them into place


class VariantResult(TypedDict):
    event: str  # EVENT_VARIANT
    id: str
    ok: bool
    errors: list[str]
    warnings: list[str]
    written: list[str]  # files now in place
    staged: list[list[str]]  # [staged path, final path] pairs awaiting the orchestrator's commit
    created_dirs: list[str]  # directories the worker made for them, parents first
    traceback: str | None


class VerifyCheck(TypedDict):
    location: str  # config location the orchestrator wants any problem reported against
    type: str  # CHECK_PARAMETER, CHECK_OBJECT or CHECK_PAGE
    subject: str  # "Object.Property" for parameters, otherwise an object name
    value: Any  # the override value (parameters only)
    needs_shape: bool  # objects only: some output needs a Shape


class VerifyRequest(TypedDict):
    protocol: int
    mode: str  # MODE_VERIFY
    source: str
    result_path: str
    document_location: str  # where to report problems with the document itself
    checks: list[VerifyCheck]


class InspectRequest(TypedDict):
    protocol: int
    mode: str  # MODE_INSPECT
    source: str
    result_path: str


class SmokeRequest(TypedDict):
    protocol: int
    mode: str  # MODE_SMOKE
    result_path: str
    directory: str  # scratch directory to write into
    formats: list[str]
