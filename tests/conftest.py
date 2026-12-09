from __future__ import annotations

import pytest

from fcbuild.freecad_locator import FreeCADInstall, FreeCADNotFoundError, locate_freecad


@pytest.fixture(scope="session")
def freecad() -> FreeCADInstall:
    """The installed FreeCADCmd; tests that need it are skipped when there is none."""
    try:
        return locate_freecad()
    except FreeCADNotFoundError:
        pytest.skip("FreeCAD not installed")


@pytest.fixture(scope="session")
def gui_freecad(freecad: FreeCADInstall) -> FreeCADInstall:
    """A FreeCAD that can run the GUI stage (pdf, png); skipped where there is no display setup."""
    from fcbuild.runner import gui_stage_problem

    problem = gui_stage_problem(freecad)
    if problem is not None:
        pytest.skip(problem)
    return freecad
