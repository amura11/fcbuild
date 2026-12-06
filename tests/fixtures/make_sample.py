"""Run under FreeCADCmd to generate sample.FCStd.

    FCBUILD_OUT=$PWD/tests/fixtures/sample.FCStd freecadcmd tests/fixtures/make_sample.py

Contents: a spreadsheet (alias Width = 40 mm; alias Double is a formula), a VarSet "Params"
(WallThickness length, Count integer, Flag bool, Note string), and two boxes: "Body" (label)
whose Length/Height are bound to Spreadsheet.Width / Params.WallThickness, and "Lid".
"""

import os

import FreeCAD

doc = FreeCAD.newDocument("sample")

sheet = doc.addObject("Spreadsheet::Sheet", "Spreadsheet")
sheet.set("A1", "Width")
sheet.set("B1", "40 mm")
sheet.setAlias("B1", "Width")
sheet.set("A2", "Double")
sheet.set("B2", "=B1 * 2")
sheet.setAlias("B2", "Double")

params = doc.addObject("App::VarSet", "Params")
params.addProperty("App::PropertyLength", "WallThickness", "Params", "Wall thickness")
params.addProperty("App::PropertyInteger", "Count", "Params", "Count")
params.addProperty("App::PropertyBool", "Flag", "Params", "Flag")
params.addProperty("App::PropertyString", "Note", "Params", "Note")
params.WallThickness = 2
params.Count = 1

body = doc.addObject("Part::Box", "Box")
body.Label = "Body"
body.Width = 20
body.setExpression("Length", "Spreadsheet.Width")
body.setExpression("Height", "Params.WallThickness * 5")

lid = doc.addObject("Part::Box", "LidBox")
lid.Label = "Lid"
lid.Width = 20
lid.setExpression("Length", "Spreadsheet.Width")
lid.setExpression("Height", "Params.WallThickness")

doc.recompute()
doc.saveAs(os.environ["FCBUILD_OUT"])
