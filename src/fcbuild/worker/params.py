"""Resolve `Object.Property` references and apply variant parameters to a document."""

from __future__ import annotations

import difflib
from typing import Any

SHEET_TYPE = "Spreadsheet::Sheet"


class LookupFailure(Exception):
    """A name in the config does not resolve to exactly one thing in the document."""


def _suggest(name: str, choices: list[str]) -> str:
    matches = difflib.get_close_matches(name, choices, n=1)
    return f"; did you mean '{matches[0]}'?" if matches else ""


def resolve_object(doc: Any, reference: str) -> Any:
    """Match by Label first, then internal Name. More than one Label match is ambiguous."""
    by_label = list(doc.getObjectsByLabel(reference))
    if len(by_label) > 1:
        names = ", ".join(sorted(obj.Name for obj in by_label))
        raise LookupFailure(f"'{reference}' is ambiguous: {len(by_label)} objects have that label ({names})")
    if by_label:
        return by_label[0]
    by_name = doc.getObject(reference)
    if by_name is None:
        known = [obj.Label for obj in doc.Objects] + [obj.Name for obj in doc.Objects]
        raise LookupFailure(f"no object '{reference}'{_suggest(reference, known)}")
    return by_name


def _is_constant_quantity(text: str) -> bool:
    import FreeCAD

    try:
        FreeCAD.Units.Quantity(text)
    except Exception:  # noqa: BLE001 - any parse failure means "not a plain value"
        return False
    return True


def _set_spreadsheet_alias(
    sheet: Any, path: str, alias: str, value: Any, warnings: list[str], dry_run: bool
) -> None:
    cell = sheet.getCellFromAlias(alias)
    if cell is None:
        known = sorted(sheet.getAlias(used) for used in sheet.getUsedCells() if sheet.getAlias(used))
        raise LookupFailure(
            f"spreadsheet '{sheet.Label}' has no alias '{alias}'{_suggest(alias, known)}"
        )
    existing = sheet.getContents(cell)
    if existing.startswith("=") and not _is_constant_quantity(existing[1:]):
        warnings.append(f"{path}: alias holds the formula '{existing}', which this override replaces")
    if not dry_run:
        sheet.set(cell, ("1" if value else "0") if isinstance(value, bool) else str(value))


def _set_property(obj: Any, path: str, name: str, value: Any, dry_run: bool) -> None:
    import FreeCAD

    if name not in obj.PropertiesList:
        raise LookupFailure(
            f"'{obj.Label}' has no property '{name}'{_suggest(name, list(obj.PropertiesList))}"
        )
    for bound_path, expression in obj.ExpressionEngine:
        if bound_path == name or bound_path.startswith(name + "."):
            raise ValueError(
                f"{path} is bound to the expression '{expression}', so an override would be "
                "overwritten on recompute"
            )
    original = getattr(obj, name)
    if isinstance(original, FreeCAD.Units.Quantity) and isinstance(value, str):
        value = FreeCAD.Units.Quantity(value)  # "80 mm", "15 deg" go through FreeCAD's parser
    setattr(obj, name, value)
    if dry_run:  # the assignment was only a type/unit check: put the old value back
        try:
            setattr(obj, name, original)
        except Exception:  # noqa: BLE001, S110 - the document is discarded unsaved anyway
            pass


def apply_parameters(
    doc: Any, parameters: dict[str, Any], dry_run: bool = False
) -> tuple[list[str], list[str]]:
    """Apply every parameter, collecting all problems rather than stopping at the first.

    With `dry_run` nothing is changed (properties are set and restored, cells are not touched):
    it only checks that each override would be accepted. Returns (errors, warnings). The caller
    recomputes afterwards.
    """
    errors: list[str] = []
    warnings: list[str] = []
    for path, value in parameters.items():
        reference, _, name = path.partition(".")
        try:
            obj = resolve_object(doc, reference)
            if obj.TypeId == SHEET_TYPE:
                _set_spreadsheet_alias(obj, path, name, value, warnings, dry_run)
            else:
                _set_property(obj, path, name, value, dry_run)
        except LookupFailure as failure:
            errors.append(f"{path}: {failure}")
        except Exception as error:  # noqa: BLE001 - FreeCAD raises TypeError, ArithmeticError, ...
            errors.append(f"{path} = {value!r}: {type(error).__name__}: {error}")
    return errors, warnings


def recompute_errors(doc: Any) -> list[str]:
    """Force a full recompute and describe every object that is not valid afterwards."""
    doc.recompute(None, True)
    problems: list[str] = []
    for obj in doc.Objects:
        state = list(obj.State)
        if not obj.isValid() or "Invalid" in state or "Error" in state:
            problems.append(f"{obj.Label} ({obj.Name}): {obj.getStatusString()}")
    return problems
