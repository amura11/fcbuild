"""Run under FreeCADCmd to generate stale.FCStd: sample.FCStd edited but saved without recompute.

    SRC=$PWD/tests/fixtures/sample.FCStd OUT=$PWD/tests/fixtures/stale.FCStd \
        freecadcmd tests/fixtures/make_stale.py
"""

import os

import FreeCAD

doc = FreeCAD.openDocument(os.environ["SRC"])
doc.getObject("Spreadsheet").set("B1", "55 mm")  # no recompute: the sheet stays "Touched"
doc.saveAs(os.environ["OUT"])
