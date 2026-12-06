"""Human-readable output for problems, build results and `inspect`."""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence
from typing import Any, TextIO

from fcbuild.problems import ConfigProblem
from fcbuild.runner import SourceOutcome


def print_problems(problems: Sequence[ConfigProblem], stream: TextIO | None = None) -> None:
    for problem in problems:
        print(problem, file=stream or sys.stderr)  # looked up per call so redirection works


def summarize_problems(problems: Sequence[ConfigProblem]) -> str:
    errors = sum(problem.severity == "error" for problem in problems)
    warnings = len(problems) - errors
    return f"{errors} error(s), {warnings} warning(s)"


def print_build_results(
    outcomes: Sequence[SourceOutcome], verbose: bool = False, stream: TextIO | None = None
) -> tuple[int, int]:
    """Print one block per variant. Returns (built, failed)."""
    stream = stream or sys.stdout
    built = failed = 0
    for outcome in outcomes:
        for variant in outcome.variants:
            if variant.ok:
                built += 1
                print(f"ok    {variant.label}  ({len(variant.written)} file(s))", file=stream)
            else:
                failed += 1
                print(f"FAIL  {variant.label}", file=stream)
            for warning in variant.warnings:
                print(f"      warning: {warning}", file=stream)
            for error in variant.errors:
                print(f"      error: {error}", file=stream)
            if verbose and variant.traceback:
                print(variant.traceback, file=stream)
        if verbose and not outcome.ok and outcome.log:
            print(f"--- FreeCAD output for {os.path.basename(outcome.source)} ---\n{outcome.log}",
                  file=stream)
    return built, failed


def format_inspection(document: dict[str, Any], source: str, show_all: bool = False) -> str:
    """The names `verify` will check against, written the way the config spells them."""
    objects: list[dict[str, Any]] = document["objects"]
    lines = [f"{source}  (FreeCAD {document.get('freecad_version', '?')})", ""]

    lines.append("Objects  (use in outputs: objects / pages)")
    name_width = max((len(obj["label"]) for obj in objects), default=0)
    for obj in objects:
        detail = obj["type"]
        if obj["has_shape"]:
            detail += f"  solids={obj['solids']}"
        if obj["label"] != obj["name"]:
            detail += f"  (name {obj['name']})"
        if "Touched" in obj["state"] or "Invalid" in obj["state"]:
            detail += "  [needs recompute]"
        lines.append(f"  {obj['label'].ljust(name_width)}  {detail}")

    aliases = [(obj["label"], alias) for obj in objects for alias in obj["aliases"]]
    lines += ["", "Spreadsheet aliases  (use as Sheet.Alias in variants)"]
    if aliases:
        width = max(len(f"{sheet}.{alias['alias']}") for sheet, alias in aliases)
        for sheet, alias in aliases:
            note = "  (formula: an override replaces it)" if alias["formula"] else ""
            reference = f"{sheet}.{alias['alias']}"
            lines.append(f"  {reference.ljust(width)}  {alias['value']}{note}")
    else:
        lines.append("  (none)")

    varsets = [obj for obj in objects if obj["type"] == "App::VarSet"]
    lines += ["", "VarSet properties  (use as VarSet.Property in variants)"]
    rows = [(f"{obj['label']}.{prop['name']}", prop) for obj in varsets for prop in obj["properties"]]
    lines += _property_rows(rows) or ["  (none)"]

    if show_all:
        others = [obj for obj in objects if obj["type"] != "App::VarSet"]
        rows = [(f"{obj['label']}.{prop['name']}", prop) for obj in others for prop in obj["properties"]]
        lines += ["", "Other object properties  (can be overridden unless bound to an expression)"]
        lines += _property_rows(rows) or ["  (none)"]
    else:
        lines += ["", "(use --all to list the other objects' properties)"]
    return "\n".join(lines)


def _property_rows(rows: list[tuple[str, dict[str, Any]]]) -> list[str]:
    if not rows:
        return []
    width = max(len(path) for path, _ in rows)
    type_width = max(len(prop["type"]) for _, prop in rows)
    return [
        f"  {path.ljust(width)}  {prop['type'].ljust(type_width)}  {prop['value']}"
        + (f"  [bound: {prop['bound']}]" if prop["bound"] else "")
        for path, prop in rows
    ]
