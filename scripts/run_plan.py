"""Dev helper until `fcbuild build` exists (Phase 4): plan a config and run it through the worker.

    uv run python scripts/run_plan.py tests/fixtures/sample/fcbuild.yaml [build[:variant]]
"""

from __future__ import annotations

import sys
from pathlib import Path

from fcbuild.config import load_config
from fcbuild.freecad_locator import locate_freecad
from fcbuild.plan import make_plan
from fcbuild.runner import run_plan


def main() -> int:
    config = load_config(Path(sys.argv[1]))
    selector = sys.argv[2] if len(sys.argv) > 2 else None
    freecad = locate_freecad()
    print(f"FreeCAD {freecad.version} at {freecad.executable}")
    exit_code = 0
    for source in run_plan(freecad, make_plan(config, selector)):
        for variant in source.variants:
            print(f"{'ok  ' if variant.ok else 'FAIL'} {variant.label}")
            for warning in variant.warnings:
                print(f"       warning: {warning}")
            for error in variant.errors:
                print(f"       error: {error}")
            for path in variant.written:
                print(f"       wrote {path}")
            exit_code |= 0 if variant.ok else 1
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
