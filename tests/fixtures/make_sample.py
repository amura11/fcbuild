"""Run under FreeCADCmd to generate sample.FCStd: a box whose Length is bound to a sheet alias.

    FCBUILD_OUT=tests/fixtures/sample.FCStd freecadcmd tests/fixtures/make_sample.py
"""

import os

import FreeCAD

doc = FreeCAD.newDocument("sample")
sheet = doc.addObject("Spreadsheet::Sheet", "Spreadsheet")
sheet.set("A1", "Width")
sheet.set("B1", "40")
sheet.setAlias("B1", "Width")
doc.recompute()
box = doc.addObject("Part::Box", "Box")
box.Label = "Body"
box.Width = 20
box.Height = 10
box.setExpression("Length", "Spreadsheet.Width * 1 mm")
doc.recompute()
doc.saveAs(os.environ["FCBUILD_OUT"])
