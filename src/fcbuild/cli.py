"""Command-line entry point. Subcommands are stubs until the phase that implements them."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from fcbuild import __version__

EXIT_OK = 0
EXIT_FAILURE = 1
EXIT_USAGE = 2

# Subcommand -> phase that implements it, used by the "not implemented" message.
IMPLEMENTED_IN_PHASE = {"verify": 4, "build": 4, "list": 2, "inspect": 4}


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

    subcommands.add_parser("list", help="show the variants x outputs that would be produced")

    inspect = subcommands.add_parser("inspect", help="dump objects, aliases and VarSet properties")
    inspect.add_argument("source", type=Path, help="an .FCStd file")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    arguments = parser.parse_args(argv)
    if arguments.command is None:
        parser.print_help()
        return EXIT_USAGE
    phase = IMPLEMENTED_IN_PHASE[arguments.command]
    print(f"fcbuild {arguments.command}: not implemented yet (planned for Phase {phase})",
          file=sys.stderr)
    return EXIT_FAILURE
