"""Command-line entry point: argument parsing and dispatch."""

from __future__ import annotations

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path

from fcbuild import __version__
from fcbuild.commands import (
    EXIT_FAILURE,
    EXIT_OK,
    EXIT_USAGE,
    run_build,
    run_doctor,
    run_init,
    run_inspect,
    run_list,
    run_self_update,
    run_verify,
)
from fcbuild.problems import ConfigError
from fcbuild.report import print_problems

__all__ = ["EXIT_FAILURE", "EXIT_OK", "EXIT_USAGE", "build_parser", "main"]

COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "list": run_list, "verify": run_verify, "build": run_build, "inspect": run_inspect,
    "init": run_init, "self-update": run_self_update, "doctor": run_doctor,
}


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
    build.add_argument("--no-cache", action="store_true",
                       help="rebuild everything, even outputs that are already up to date")
    build.add_argument("-v", "--verbose", action="store_true",
                       help="show tracebacks and FreeCAD's own output for failures")

    list_command = subcommands.add_parser(
        "list", help="show the variants x outputs that would be produced")
    list_command.add_argument("target", nargs="?", help="build or build:variant")

    inspect = subcommands.add_parser("inspect", help="dump objects, aliases and VarSet properties")
    inspect.add_argument("source", type=Path, help="an .FCStd file")
    inspect.add_argument("--all", action="store_true", help="also list other objects' properties")

    subcommands.add_parser(
        "doctor", help="find FreeCAD, print versions and run a smoke export")

    init = subcommands.add_parser("init", help="write a starter fcbuild.yaml (and CI workflow)")
    init.add_argument("--ci", choices=["github"], help="also write a starter CI workflow")
    init.add_argument("--force", action="store_true", help="overwrite files that already exist")

    update = subcommands.add_parser("self-update", help="update fcbuild to the latest release")
    update.add_argument("--version", help="install this release instead of the latest")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    arguments = parser.parse_args(argv)
    if arguments.command is None:
        parser.print_help()
        return EXIT_USAGE
    try:
        return COMMANDS[arguments.command](arguments)
    except ConfigError as error:  # bad or missing config, bad target: a usage problem
        print_problems(error.problems)
        return EXIT_USAGE
