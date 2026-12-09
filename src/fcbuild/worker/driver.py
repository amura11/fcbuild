"""Worker driver: runs INSIDE FreeCADCmd. Reads the job, builds each variant, reports results.

The document is reopened fresh for every variant so overrides never leak between variants.
"""

from __future__ import annotations

import json
import os
import sys
import traceback
from typing import Any, TextIO

from . import introspect, protocol, verify
from .exporters import UnsupportedFormat, check_written, get_exporter
from .params import LookupFailure, apply_parameters, recompute_errors, resolve_object
from .staging import StagedWrites

PAGE_TYPE = "TechDraw::DrawPage"


def _failure(variant_id: str, errors: list[str], warnings: list[str],
             detail: str | None = None) -> protocol.VariantResult:
    return {"event": protocol.EVENT_VARIANT, "id": variant_id, "ok": False, "errors": errors,
            "warnings": warnings, "written": [], "staged": [], "created_dirs": [],
            "traceback": detail}


def _resolve_targets(doc: Any, exports: list[protocol.ExportRequest]) -> tuple[list[Any], list[str]]:
    """Find each export's object and check its shape. Returns (targets, errors), index-aligned."""
    targets: list[Any] = []
    errors: list[str] = []
    for export in exports:
        name = export["object"]
        try:
            target = resolve_object(doc, name)
        except LookupFailure as failure:
            targets.append(None)
            errors.append(f"{name}: {failure}")
            continue
        targets.append(target)
        if export["kind"] == protocol.KIND_PAGE and target.TypeId != PAGE_TYPE:
            errors.append(f"{name}: is a {target.TypeId}, not a TechDraw page")
            continue
        try:
            exporter = get_exporter(export["format"])
        except UnsupportedFormat as unsupported:
            errors.append(f"{name}: {unsupported}")
            continue
        if not exporter.needs_shape:
            continue
        shape = getattr(target, "Shape", None)
        if shape is None or shape.isNull():
            errors.append(f"{name}: has no shape to export as {export['format']}")
        elif not shape.isValid():
            errors.append(f"{name}: shape is invalid (isValid() is False)")
        else:
            expected = export["expect_solids"]
            if expected is not None and len(shape.Solids) != expected:
                errors.append(f"{name}: expected {expected} solid(s), found {len(shape.Solids)}")
    return targets, errors


def process_variant(
    source: str, variant: protocol.VariantRequest, dry_run: bool = False,
    defer_commit: bool = False,
) -> protocol.VariantResult:
    """Build one variant. `dry_run` validates everything but writes nothing; `defer_commit`
    stages the files and reports them instead of moving them into place."""
    import FreeCAD

    variant_id = variant["id"]
    warnings: list[str] = []
    doc = None
    try:
        doc = FreeCAD.openDocument(source)

        errors, warnings = apply_parameters(doc, variant["parameters"])
        if errors:
            return _failure(variant_id, errors, warnings)

        errors = recompute_errors(doc)
        if errors:
            return _failure(variant_id, ["recompute failed: " + error for error in errors], warnings)

        targets, errors = _resolve_targets(doc, variant["exports"])
        if errors:
            return _failure(variant_id, errors, warnings)

        if dry_run:
            return {"event": protocol.EVENT_VARIANT, "id": variant_id, "ok": True, "errors": [],
                    "warnings": warnings, "written": [], "staged": [], "created_dirs": [],
                    "traceback": None}

        written: list[str] = []
        pending: list[list[str]] = []
        created: list[str] = []
        with StagedWrites() as staged:
            for export, target in zip(variant["exports"], targets, strict=True):
                destination = staged.stage_path(export["path"])
                try:
                    get_exporter(export["format"]).write(doc, target, destination, export["options"])
                    check_written(destination)
                except Exception as error:  # noqa: BLE001 - OCCT and Mesh raise many types
                    message = f"{export['object']}: {export['format']} export failed: {error}"
                    return _failure(variant_id, [message], warnings, traceback.format_exc())
            if defer_commit:
                created = staged.created_dirs
                pending = [[staged_path, final] for staged_path, final in staged.release()]
            else:
                staged.commit()
                written = [export["path"] for export in variant["exports"]]
        return {"event": protocol.EVENT_VARIANT, "id": variant_id, "ok": True, "errors": [],
                "warnings": warnings, "written": written, "staged": pending, "created_dirs": created,
                "traceback": None}
    except Exception as error:  # noqa: BLE001 - never let one variant take down the worker
        return _failure(variant_id, [f"{type(error).__name__}: {error}"], warnings,
                        traceback.format_exc())
    finally:
        if doc is not None:
            FreeCAD.closeDocument(doc.Name)


def _emit(sink: TextIO, event: dict[str, Any]) -> None:
    sink.write(json.dumps(event) + "\n")
    sink.flush()  # a later crash must not lose what is already done


def _run_build(request: protocol.JobRequest, sink: TextIO) -> None:
    for variant in request["variants"]:
        _emit(sink, {"event": protocol.EVENT_VARIANT_START, "id": variant["id"]})
        _emit(sink, dict(process_variant(
            request["source"], variant, request.get("dry_run", False),
            request.get("defer_commit", False))))


def _run_verify(request: protocol.VerifyRequest, sink: TextIO) -> None:
    import FreeCAD

    try:
        doc = FreeCAD.openDocument(request["source"])
    except Exception as error:  # noqa: BLE001 - the file is the problem, report it
        _emit(sink, verify.problem(request["document_location"], "error",
                                   f"cannot open: {type(error).__name__}: {error}"))
        return
    try:
        for problem in verify.check_document(doc, request["document_location"]):
            _emit(sink, problem)
        for check in request["checks"]:
            for problem in verify.check_one(doc, check):
                _emit(sink, problem)
    finally:
        FreeCAD.closeDocument(doc.Name)  # never saved, so nothing on disk changes


def _run_inspect(request: protocol.InspectRequest, sink: TextIO) -> None:
    import FreeCAD

    doc = FreeCAD.openDocument(request["source"])
    try:
        _emit(sink, {"event": protocol.EVENT_INSPECT, "document": introspect.describe_document(doc)})
    finally:
        FreeCAD.closeDocument(doc.Name)


class _SkipFormat(Exception):
    """This FreeCAD cannot demonstrate the format (not a failure of the install)."""


def _smoke_page(doc: Any, box: Any) -> Any:
    import glob

    import FreeCAD

    templates = sorted(glob.glob(
        os.path.join(FreeCAD.getResourceDir(), "Mod", "TechDraw", "Templates", "*.svg")))
    if not templates:
        raise _SkipFormat("this FreeCAD ships no TechDraw template")
    template = doc.addObject("TechDraw::DrawSVGTemplate", "SmokeTemplate")
    template.Template = templates[0]
    page = doc.addObject("TechDraw::DrawPage", "SmokePage")
    page.Template = template
    view = doc.addObject("TechDraw::DrawViewPart", "SmokeView")
    page.addView(view)
    view.Source = [box]
    doc.recompute()
    return page


def _run_smoke(request: protocol.SmokeRequest, sink: TextIO) -> None:
    """Export a built-in box in each format, to show the install can do what builds need."""
    import FreeCAD

    doc = FreeCAD.newDocument("smoke")
    try:
        box = doc.addObject("Part::Box", "SmokeBox")
        doc.recompute()
        for format_name in request["formats"]:
            path = os.path.join(request["directory"], f"smoke.{format_name}")
            event: dict[str, Any] = {"event": protocol.EVENT_SMOKE, "format": format_name}
            try:
                target = _smoke_page(doc, box) if format_name == "pdf" else box
                get_exporter(format_name).write(doc, target, path, {})
                check_written(path)
                event.update(status="ok", detail=f"{os.path.getsize(path)} bytes")
            except _SkipFormat as skipped:
                event.update(status="skip", detail=str(skipped))
            except Exception as error:  # noqa: BLE001 - report what this install cannot do
                event.update(status="fail", detail=f"{type(error).__name__}: {error}")
            _emit(sink, event)
    finally:
        FreeCAD.closeDocument(doc.Name)


def main() -> None:
    import FreeCAD

    with open(os.environ["FCBUILD_JOB"], encoding="utf-8") as job_file:
        request: dict[str, Any] = json.load(job_file)
    with open(request["result_path"], "w", encoding="utf-8") as sink:
        _emit(sink, {"event": protocol.EVENT_STARTED, "protocol": protocol.PROTOCOL_VERSION,
                     "freecad_version": ".".join(FreeCAD.Version()[:3])})
        try:
            mode = request.get("mode", protocol.MODE_BUILD)
            if mode == protocol.MODE_BUILD:
                _run_build(request, sink)  # type: ignore[arg-type]
            elif mode == protocol.MODE_VERIFY:
                _run_verify(request, sink)  # type: ignore[arg-type]
            elif mode == protocol.MODE_INSPECT:
                _run_inspect(request, sink)  # type: ignore[arg-type]
            elif mode == protocol.MODE_SMOKE:
                _run_smoke(request, sink)  # type: ignore[arg-type]
            else:
                _emit(sink, verify.problem("worker", "error", f"unknown mode '{mode}'"))
        except Exception as error:  # noqa: BLE001 - report instead of dying silently
            _emit(sink, {**verify.problem("worker", "error", f"{type(error).__name__}: {error}"),
                         "traceback": traceback.format_exc()})
        _emit(sink, {"event": protocol.EVENT_DONE})
    if FreeCAD.GuiUp:  # the GUI would otherwise sit in its event loop forever
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)
