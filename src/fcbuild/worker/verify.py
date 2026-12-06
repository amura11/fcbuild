"""Model-level verification: check names and values against the document, change nothing."""

from __future__ import annotations

from typing import Any

from . import protocol
from .params import LookupFailure, apply_parameters, resolve_object

PAGE_TYPE_PREFIX = "TechDraw::DrawPage"


def problem(location: str, severity: str, message: str) -> dict[str, str]:
    return {"event": protocol.EVENT_PROBLEM, "location": location, "severity": severity,
            "message": message}


def check_document(doc: Any, location: str) -> list[dict[str, str]]:
    """Objects that are touched or invalid in the saved file: it was saved without a recompute."""
    stale = [obj.Label for obj in doc.Objects
             if "Touched" in obj.State or "Invalid" in obj.State or not obj.isValid()]
    if not stale:
        return []
    return [problem(location, "warning",
                     "saved with touched or errored objects (not recomputed): " + ", ".join(stale))]


def check_one(doc: Any, check: protocol.VerifyCheck) -> list[dict[str, str]]:
    location = check["location"]
    if check["type"] == protocol.CHECK_PARAMETER:
        subject = check["subject"]
        errors, warnings = apply_parameters(doc, {subject: check["value"]}, dry_run=True)
        # the location already names the parameter, so drop the repeated "Object.Property: "
        return ([problem(location, "error", message.removeprefix(subject + ": "))
                 for message in errors]
                + [problem(location, "warning", message.removeprefix(subject + ": "))
                   for message in warnings])

    try:
        obj = resolve_object(doc, check["subject"])
    except LookupFailure as failure:
        return [problem(location, "error", str(failure))]
    if check["type"] == protocol.CHECK_PAGE:
        if not obj.TypeId.startswith(PAGE_TYPE_PREFIX):
            return [problem(location, "error",
                             f"'{check['subject']}' is a {obj.TypeId}, not a TechDraw page")]
    elif check["needs_shape"]:
        shape = getattr(obj, "Shape", None)
        if shape is None:
            return [problem(location, "error", f"'{check['subject']}' ({obj.TypeId}) has no Shape")]
        if shape.isNull():
            return [problem(location, "error",
                             f"'{check['subject']}' has an empty Shape (needs a recompute?)")]
    return []
