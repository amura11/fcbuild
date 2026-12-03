"""Worker: runs INSIDE FreeCADCmd. Reads the job JSON, does FreeCAD work, writes a result JSON.

Phase 1 spike: open a document, set spreadsheet aliases, recompute, export STEP and STL.
"""

from __future__ import annotations

import json
import os
import traceback
from typing import Any


def apply_spreadsheet_params(doc: Any, params: dict[str, Any]) -> None:
    for path, value in params.items():
        object_name, _, alias = path.partition(".")
        sheet = doc.getObject(object_name)
        if sheet is None:
            raise ValueError(f"object not found: {object_name}")
        cell = sheet.getCellFromAlias(alias)
        if cell is None:
            raise ValueError(f"alias not found on {object_name}: {alias}")
        sheet.set(cell, str(value))
    doc.recompute()


def check_recompute(doc: Any) -> None:
    for obj in doc.Objects:
        if "Invalid" in obj.State or "Error" in obj.State:
            raise RuntimeError(f"{obj.Name}: recompute failed (state {list(obj.State)})")


def get_target(doc: Any, name: str) -> Any:
    matches = doc.getObjectsByLabel(name) or [doc.getObject(name)]
    matches = [match for match in matches if match is not None]
    if len(matches) != 1:
        raise ValueError(f"{name!r} matched {len(matches)} objects")
    target = matches[0]
    shape = getattr(target, "Shape", None)
    if shape is None or shape.isNull() or not shape.isValid():
        raise RuntimeError(f"{name}: missing or invalid shape")
    return target


def export(target: Any, export_spec: dict[str, str], stl_options: dict[str, float]) -> None:
    path, fmt = export_spec["path"], export_spec["format"]
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if fmt == "step":
        import Import

        Import.export([target], path)
    elif fmt == "stl":
        import Mesh
        import MeshPart

        mesh = MeshPart.meshFromShape(
            Shape=target.Shape,
            LinearDeflection=stl_options.get("linear_deflection", 0.05),
            AngularDeflection=stl_options.get("angular_deflection", 0.3),
        )
        Mesh.Mesh(mesh).write(path)
    else:
        raise ValueError(f"unsupported format: {fmt}")


def run(job: dict[str, Any]) -> dict[str, Any]:
    import FreeCAD

    doc = FreeCAD.openDocument(job["source"])
    try:
        apply_spreadsheet_params(doc, job.get("params", {}))
        check_recompute(doc)
        written: list[str] = []
        for export_spec in job["exports"]:
            target = get_target(doc, export_spec["object"])
            export(target, export_spec, job.get("stl", {}))
            written.append(export_spec["path"])
        return {"ok": True, "freecad_version": ".".join(FreeCAD.Version()[:3]), "written": written}
    finally:
        FreeCAD.closeDocument(doc.Name)


def main() -> None:
    with open(os.environ["FCBUILD_JOB"]) as job_file:
        job = json.load(job_file)
    try:
        result = run(job)
    except Exception as error:  # noqa: BLE001 - report every failure to the orchestrator
        result = {"ok": False, "error": f"{type(error).__name__}: {error}",
                  "traceback": traceback.format_exc()}
    with open(job["result_path"], "w") as result_file:
        json.dump(result, result_file)


main()
