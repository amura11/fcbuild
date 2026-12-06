"""`fcbuild self-update`: update a script install, or say how to update the other kinds."""

from __future__ import annotations

import os
import subprocess
import tempfile
from dataclasses import dataclass
from enum import Enum
from importlib import resources
from pathlib import Path, PurePath

import fcbuild


class InstallMethod(Enum):
    SCRIPT = "install script"  # ~/.local/share/fcbuild/<version>/fcbuild.pyz, managed by install.sh
    STANDALONE = "standalone zipapp"  # a fcbuild.pyz somewhere else (e.g. baked into an image)
    UV_TOOL = "uv tool"
    PIPX = "pipx"
    PIP = "pip"
    SOURCE = "source checkout"


@dataclass(frozen=True)
class Detection:
    method: InstallMethod
    advice: str  # what to do instead, for the methods we do not update ourselves


def data_dir() -> Path:
    """Where install.sh puts versions (it honours XDG_DATA_HOME)."""
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "fcbuild"


def detect_install_method(module_file: str | None = None) -> Detection:
    """Work out how this copy of fcbuild was installed from where its code lives."""
    location = module_file if module_file is not None else fcbuild.__file__
    path = PurePath(location)
    parts = path.parts

    archive = _zip_archive_of(path)
    if archive is not None:
        try:
            archive.resolve().relative_to(data_dir().resolve())  # follows the ~/.local/bin symlink
        except ValueError:
            return Detection(InstallMethod.STANDALONE, (
                "this fcbuild.pyz was not installed by install.sh, so it cannot update itself; "
                "replace the file, or pull a newer image if it came from one"))
        return Detection(InstallMethod.SCRIPT, "")
    if "uv" in parts and "tools" in parts:
        return Detection(InstallMethod.UV_TOOL, "uv tool upgrade fcbuild")
    if "pipx" in parts and "venvs" in parts:
        return Detection(InstallMethod.PIPX, "pipx upgrade fcbuild")
    if "site-packages" in parts or "dist-packages" in parts:
        return Detection(InstallMethod.PIP, "pip install --upgrade fcbuild")
    return Detection(InstallMethod.SOURCE, "this is a source checkout: git pull, then uv sync")


def _zip_archive_of(module_path: PurePath) -> Path | None:
    """The zipapp a module was imported from: its path runs *through* a file, not a directory.

    Checking the disk matters because the symlink ~/.local/bin/fcbuild has no `.pyz` in its name.
    Paths that do not exist (as in unit tests) fall back to looking for a `.pyz` component.
    """
    candidate = Path(module_path)
    if candidate.exists():
        return None  # a real file on disk: an ordinary install, not something inside an archive
    for ancestor in candidate.parents:
        if ancestor.is_file():
            return ancestor
    for index, part in enumerate(module_path.parts):
        if part.endswith(".pyz"):
            return Path(*module_path.parts[: index + 1])
    return None


def run_installer(version: str | None) -> int:
    """Run the installer that was packaged into this release (install.sh)."""
    script = resources.files("fcbuild").joinpath("_install.sh").read_text(encoding="utf-8")
    with tempfile.TemporaryDirectory(prefix="fcbuild-update-") as directory:
        path = Path(directory) / "install.sh"
        path.write_text(script, encoding="utf-8")
        arguments = ["sh", str(path)] + (["--version", version] if version else [])
        return subprocess.run(arguments, check=False).returncode
