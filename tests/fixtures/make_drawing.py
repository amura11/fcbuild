"""Run under FreeCADCmd to generate drawing.FCStd (use the oldest supported FreeCAD, 1.0.x:
files open in newer versions, not older ones).

    FCBUILD_OUT=$PWD/tests/fixtures/drawing.FCStd freecadcmd tests/fixtures/make_drawing.py

Contents: a spreadsheet (alias Width = 40 mm), a box "Block" whose Length is bound to
Spreadsheet.Width, and a TechDraw page "Sheet1" with a front view of the block, for the
GUI-stage tests (pdf and png).
"""

import os

import FreeCAD
import TechDraw  # noqa: F401 - registers the TechDraw object types

doc = FreeCAD.newDocument("drawing")

sheet = doc.addObject("Spreadsheet::Sheet", "Spreadsheet")
sheet.set("A1", "Width")
sheet.set("B1", "40 mm")
sheet.setAlias("B1", "Width")

block = doc.addObject("Part::Box", "Block")
block.Width = 20
block.Height = 10
block.setExpression("Length", "Spreadsheet.Width")

templates = os.path.join(FreeCAD.getResourceDir(), "Mod", "TechDraw", "Templates")
template = doc.addObject("TechDraw::DrawSVGTemplate", "Template")
template.Template = os.path.join(templates, "Default_Template_A4_Landscape.svg")
page = doc.addObject("TechDraw::DrawPage", "Sheet1")
page.Template = template

view = doc.addObject("TechDraw::DrawViewPart", "FrontView")
page.addView(view)
view.Source = [block]
view.Direction = FreeCAD.Vector(0, -1, 0)
view.Scale = 2.0

doc.recompute()
output = os.environ["FCBUILD_OUT"]
if os.path.exists(output):
    os.remove(output)  # saveAs would leave a .FCBak beside it
doc.saveAs(output)
