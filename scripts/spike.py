"""Phase 1 spike: one model + one parameter -> STEP and STL.

    uv run python scripts/spike.py tests/fixtures/sample.FCStd Spreadsheet.Width=80 Body out/
"""

from __future__ import annotations

import sys
from pathlib import Path

from fcbuild.freecad_locator import locate_freecad
from fcbuild.runner import run_job


def main() -> int:
    source, assignment, target, out_dir = sys.argv[1:5]
    path, _, value = assignment.partition("=")
    freecad = locate_freecad()
    print(f"FreeCAD {freecad.version} at {freecad.executable} (found via {freecad.source})")
    job = {
        "source": str(Path(source).resolve()),
        "params": {path: value},
        "exports": [
            {"object": target, "format": fmt, "path": str(Path(out_dir).resolve() / f"{target}.{fmt}")}
            for fmt in ("step", "stl")
        ],
    }
    outcome = run_job(freecad, job)
    if not outcome.ok:
        print(f"FAILED: {outcome.error}\n{outcome.log}")
        return 1
    print("wrote:", *outcome.result["written"], sep="\n  ")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
