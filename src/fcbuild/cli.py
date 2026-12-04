"""Command-line entry point. Subcommands are stubs until the phase that implements them."""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Sequence
from pathlib import Path

from fcbuild import __version__
from fcbuild.config import Config, find_config, load_config
from fcbuild.plan import make_plan
from fcbuild.problems import ConfigError, ConfigProblem

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2

# Subcommand -> phase that implements it, used by the "not implemented" message.
IMPLEMENTED_IN_PHASE = {"build": 4, "inspect": 4}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="fcbuild", description="Declarative FreeCAD builds.")
    parser.add_argument("--version", action="version", version=f"fcbuild {__version__}")
    parser.add_argument("--config", type=Path, help="path to fcbuild.yaml (default: search upward)")
    parser.add_argument("--freecad", type=Path, help="path to FreeCADCmd")

    subcommands = parser.add_subparsers(dest="command", metavar="<command>")

    verify = subcommands.add_parser("verify", help="check the config against the models")
    verify.add_argument("--level", choices=["schema", "model", "deep"], default="model")
    verify.add_argument("--format", choices=["human", "json", "github"], default="human")

    build = subcommands.add_parser("build", help="build all outputs, or one build[:variant]")
    build.add_argument("target", nargs="?", help="build or build:variant")

    list_command = subcommands.add_parser(
        "list", help="show the variants x outputs that would be produced")
    list_command.add_argument("target", nargs="?", help="build or build:variant")

    inspect = subcommands.add_parser("inspect", help="dump objects, aliases and VarSet properties")
    inspect.add_argument("source", type=Path, help="an .FCStd file")

    return parser


def _report(problems: list[ConfigProblem]) -> None:
    for problem in problems:
        print(problem, file=sys.stderr)


def _load(arguments: argparse.Namespace) -> Config:
    return load_config(find_config(Path.cwd(), arguments.config))


def _run_list(arguments: argparse.Namespace) -> int:
    config = _load(arguments)
    _report(list(config.warnings))
    plan = make_plan(config, arguments.target)
    rows = [
        (job.label, export.object_name, export.format,
         os.path.relpath(export.path))
        for job in plan.jobs for export in job.exports
    ]
    widths = [max(len(row[column]) for row in rows) for column in range(3)] if rows else []
    for row in rows:
        print("  ".join(cell.ljust(width) for cell, width in zip(row[:3], widths, strict=True)),
              row[3])
    return EXIT_OK


def _run_verify(arguments: argparse.Namespace) -> int:
    if arguments.format != "human":
        print(f"fcbuild verify: --format {arguments.format} is not implemented yet "
              "(planned for Phase 6)", file=sys.stderr)
        return EXIT_USAGE
    try:
        config = _load(arguments)
        _report(list(config.warnings))
        make_plan(config)  # checks output path collisions across the whole config
    except ConfigError as error:
        if error.unreadable:
            raise
        _report(error.problems)
        return EXIT_FAILURE
    if arguments.level != "schema":
        print(f"fcbuild verify: schema checks passed; the '{arguments.level}' level needs "
              "FreeCAD checks that are not implemented yet (planned for Phase 4)",
              file=sys.stderr)
        return EXIT_FAILURE
    print("config OK (schema level)")
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    arguments = parser.parse_args(argv)
    if arguments.command is None:
        parser.print_help()
        return EXIT_USAGE
    try:
        if arguments.command == "list":
            return _run_list(arguments)
        if arguments.command == "verify":
            return _run_verify(arguments)
    except ConfigError as error:
        _report(error.problems)
        return EXIT_USAGE
    phase = IMPLEMENTED_IN_PHASE[arguments.command]
    print(f"fcbuild {arguments.command}: not implemented yet (planned for Phase {phase})",
          file=sys.stderr)
    return EXIT_FAILURE
