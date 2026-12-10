"""Run under FreeCADCmd to generate linked_part.FCStd and its shared parameters.FCStd.

    FCBUILD_OUT=$PWD/tests/fixtures freecadcmd tests/fixtures/make_linked.py

parameters.FCStd holds a spreadsheet (alias Width). linked_part.FCStd sits beside it, with a box
whose Length is the expression `parameters#Params.Width`, and an App::Link to the sheet, so the
part stores two XLink entries pointing at "parameters.FCStd".
"""

import os

import FreeCAD

out = os.environ["FCBUILD_OUT"]

shared = FreeCAD.newDocument("parameters")
sheet = shared.addObject("Spreadsheet::Sheet", "Params")
sheet.set("A1", "Width")
sheet.set("B1", "40 mm")
sheet.setAlias("B1", "Width")
shared.recompute()
shared.saveAs(os.path.join(out, "parameters.FCStd"))

part = FreeCAD.newDocument("linked_part")
part.saveAs(os.path.join(out, "linked_part.FCStd"))  # saved first: links are stored relative to it
box = part.addObject("Part::Box", "Box")
box.setExpression("Length", "parameters#Params.Width")
part.addObject("App::Link", "Link").setLink(shared.Params)
part.recompute()
part.save()
