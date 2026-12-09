"""Human-readable output for problems, build results and `inspect`."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any, TextIO

from fcbuild import __version__
from fcbuild.locations import line_of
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


def _annotated(problems: Sequence[ConfigProblem], config_file: Path | None) -> list[dict[str, Any]]:
    """Each problem as a plain dict, with the config file and line it belongs to when known."""
    try:
        text = config_file.read_text(encoding="utf-8") if config_file is not None else None
    except OSError:
        text = None
    file = os.path.relpath(config_file).replace(os.sep, "/") if config_file is not None else None
    return [
        {"severity": problem.severity, "location": problem.location, "message": problem.message,
         "file": file if text is not None else None,
         "line": line_of(text, problem.location) if text is not None else None}
        for problem in problems
    ]


def format_verify_json(
    problems: Sequence[ConfigProblem], level: str, exit_code: int, freecad_version: str | None,
    config_file: Path | None,
) -> str:
    errors = sum(problem.severity == "error" for problem in problems)
    return json.dumps({
        "fcbuild": __version__, "level": level, "ok": exit_code == 0, "exit_code": exit_code,
        "freecad": freecad_version,
        "summary": {"errors": errors, "warnings": len(problems) - errors},
        "problems": _annotated(problems, config_file),
    }, indent=2)


def _escape(value: str, is_property: bool = False) -> str:
    """GitHub's workflow-command escaping (messages and `key=value` properties differ)."""
    escaped = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    return escaped.replace(":", "%3A").replace(",", "%2C") if is_property else escaped


def format_verify_github(problems: Sequence[ConfigProblem], config_file: Path | None) -> str:
    """One `::error file=...,line=...::message` line per problem; GitHub shows them inline on PRs."""
    lines: list[str] = []
    for item in _annotated(problems, config_file):
        properties = []
        if item["file"] is not None:
            properties.append(f"file={_escape(item['file'], True)}")
        if item["line"] is not None:
            properties.append(f"line={item['line']}")
        properties.append("title=" + _escape("fcbuild", True))
        command = "error" if item["severity"] == "error" else "warning"
        message = _escape(f"{item['location']}: {item['message']}")
        lines.append(f"::{command} {','.join(properties)}::{message}")
    errors = sum(problem.severity == "error" for problem in problems)
    lines.append(f"fcbuild verify: {errors} error(s), {len(problems) - errors} warning(s)")
    return "\n".join(lines)


class VerifyReporter:
    """Where `verify` sends its findings: straight to the terminal, or collected as JSON/GitHub."""

    def __init__(self, output_format: str, level: str) -> None:
        self.output_format = output_format
        self.level = level
        self.config_file: Path | None = None
        self.freecad_version: str | None = None
        self._collected: list[ConfigProblem] = []

    @property
    def machine(self) -> bool:
        return self.output_format != "human"

    def problems(self, items: Sequence[ConfigProblem]) -> None:
        if self.machine:
            self._collected.extend(items)
        else:
            print_problems(items)

    def note(self, text: str, error: bool = False) -> None:
        """A human-readable status line; machine formats carry the same facts in the problems."""
        if not self.machine:
            print(text, file=sys.stderr if error else sys.stdout)

    def finish(self, exit_code: int) -> None:
        if self.output_format == "json":
            print(format_verify_json(
                self._collected, self.level, exit_code, self.freecad_version, self.config_file))
        elif self.output_format == "github":
            print(format_verify_github(self._collected, self.config_file))
