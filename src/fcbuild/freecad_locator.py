"""Find a FreeCADCmd executable and read its version (orchestrator side)."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

ENV_VAR = "FCBUILD_FREECAD"
PATH_NAMES = ("FreeCADCmd", "freecadcmd")
GUI_NAMES = ("FreeCAD", "freecad", "FreeCAD.exe")  # the GUI binary, next to FreeCADCmd
KNOWN_LOCATIONS = (
    Path("/opt/freecad/usr/bin/FreeCADCmd"),
    Path("/usr/local/bin/FreeCADCmd"),
    Path("/usr/bin/FreeCADCmd"),
    Path("/Applications/FreeCAD.app/Contents/Resources/bin/FreeCADCmd"),
    Path("C:/Program Files/FreeCAD 1.0/bin/FreeCADCmd.exe"),
)


class FreeCADNotFoundError(RuntimeError):
    """No usable FreeCADCmd could be located."""


@dataclass(frozen=True)
class FreeCADInstall:
    executable: Path
    version: str
    source: str  # how it was found: "flag", "env", "path" or "known location"
    gui_executable: Path | None = None  # the GUI binary beside it, for pdf and png output


def locate_freecad(explicit: str | Path | None = None) -> FreeCADInstall:
    """Resolve FreeCADCmd: explicit flag, then FCBUILD_FREECAD, then PATH, then known paths."""
    # A path the user named explicitly (flag or env var) must work: silently using some other
    # install would be a surprise. Only the automatic search falls through.
    for source, named in (("flag", explicit), ("env", os.environ.get(ENV_VAR) or None)):
        if named is not None:
            path = Path(named)
            if not (path.is_file() and os.access(path, os.X_OK)):
                where = "--freecad" if source == "flag" else ENV_VAR
                raise FreeCADNotFoundError(f"{where} points to {path}, which is not an executable file")
            return _install(path, source)

    candidates = [("path", Path(found)) for name in PATH_NAMES if (found := shutil.which(name))]
    candidates.extend(("known location", path) for path in KNOWN_LOCATIONS)
    for source, path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return _install(path, source)
    raise FreeCADNotFoundError(
        f"FreeCADCmd not found. Use --freecad, set {ENV_VAR}, or put it on PATH."
    )


def _install(path: Path, source: str) -> FreeCADInstall:
    return FreeCADInstall(path, read_version(path), source, find_gui_executable(path))


def find_gui_executable(command_line: Path) -> Path | None:
    """The GUI FreeCAD that ships beside FreeCADCmd (looked for next to the link and its target)."""
    for directory in dict.fromkeys((command_line.parent, command_line.resolve().parent)):
        for name in GUI_NAMES:
            candidate = directory / name
            if candidate.is_file() and os.access(candidate, os.X_OK):
                return candidate
    return None


def read_version(executable: Path) -> str:
    """Return the version string such as '1.1.4' from `FreeCADCmd --version`."""
    completed = subprocess.run(
        [str(executable), "--version"], capture_output=True, text=True, timeout=60, check=False
    )
    match = re.search(r"FreeCAD\s+(\d+\.\d+(?:\.\d+)?)", completed.stdout + completed.stderr)
    if match is None:
        raise FreeCADNotFoundError(f"Could not read a version from {executable}")
    return match.group(1)
