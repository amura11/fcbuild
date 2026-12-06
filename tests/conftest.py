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
