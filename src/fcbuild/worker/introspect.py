"""Describe a document for `fcbuild inspect`: the exact names the config can refer to."""

from __future__ import annotations

import json
from typing import Any

from .params import SHEET_TYPE, _is_constant_quantity

VARSET_TYPE = "App::VarSet"
SKIPPED_PROPERTIES = frozenset({"Label", "Label2", "Visibility", "ExpressionEngine", "Proxy"})


def _plain(value: Any) -> Any:
    """A JSON-safe rendering of a property value, or None if it is not a simple value."""
    import FreeCAD

    if isinstance(value, FreeCAD.Units.Quantity):
        return value.UserString
    if isinstance(value, bool | int | float | str):
        return value
    return None


def _short_type(type_id: str) -> str:
    return type_id.removeprefix("App::Property")


def _properties(obj: Any) -> list[dict[str, Any]]:
    bound = {path: expression for path, expression in obj.ExpressionEngine}
    found: list[dict[str, Any]] = []
    for name in obj.PropertiesList:
        modes = obj.getEditorMode(name)
        if name in SKIPPED_PROPERTIES or "ReadOnly" in modes or "Hidden" in modes:
            continue
        value = _plain(getattr(obj, name))
        if value is None:
            continue
        found.append({"name": name, "type": _short_type(obj.getTypeIdOfProperty(name)),
                      "value": value, "bound": bound.get(name)})
    return found


def _aliases(sheet: Any) -> list[dict[str, Any]]:
    aliases: list[dict[str, Any]] = []
    for cell in sheet.getUsedCells():
        alias = sheet.getAlias(cell)
        if not alias:
            continue
        contents = sheet.getContents(cell)
        try:
            shown = str(sheet.get(cell))
        except Exception:  # noqa: BLE001 - error cells have no value
            shown = "(error)"
        formula = contents.startswith("=") and not _is_constant_quantity(contents[1:])
        aliases.append({"alias": alias, "cell": cell, "value": shown, "contents": contents,
                        "formula": formula})
    return aliases


def describe_document(doc: Any) -> dict[str, Any]:
    objects: list[dict[str, Any]] = []
    for obj in doc.Objects:
        entry: dict[str, Any] = {
            "name": obj.Name, "label": obj.Label, "type": obj.TypeId,
            "state": list(obj.State), "has_shape": False, "solids": None,
            "aliases": [], "properties": [],
        }
        shape = getattr(obj, "Shape", None)
        if shape is not None and not shape.isNull():
            entry["has_shape"] = True
            entry["solids"] = len(shape.Solids)
        if obj.TypeId == SHEET_TYPE:
            entry["aliases"] = _aliases(obj)
        else:
            entry["properties"] = _properties(obj)
        json.dumps(entry)  # fail here, in the worker, if anything is not serialisable
        objects.append(entry)
    return {"objects": objects}
