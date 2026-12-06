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
    source: str
    result_path: str
    variants: list[VariantRequest]


class VariantResult(TypedDict):
    event: str  # EVENT_VARIANT
    id: str
    ok: bool
    errors: list[str]
    warnings: list[str]
    written: list[str]
    traceback: str | None
