"""One small class per output format behind a common Exporter interface."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any

DEFAULT_LINEAR_DEFLECTION = 0.05  # mm
DEFAULT_ANGULAR_DEFLECTION = 0.3  # radians
DEFAULT_IMAGE_WIDTH = 1024  # px
DEFAULT_IMAGE_HEIGHT = 768  # px
DEFAULT_VIEW = "isometric"
DEFAULT_BACKGROUND = "white"
VIEW_TIMEOUT_SECONDS = 60.0
PAINT_SETTLE_SECONDS = 1.0
VIEWS = {
    "isometric": "viewIsometric", "front": "viewFront", "rear": "viewRear", "top": "viewTop",
    "bottom": "viewBottom", "left": "viewLeft", "right": "viewRight",
}
BACKGROUNDS = {"white": "White", "black": "Black", "transparent": "Transparent", "current": "Current"}


class UnsupportedFormat(Exception):
    """The format cannot be produced by this worker."""


class Exporter(ABC):
    format: str
    needs_shape = True  # False: exports the whole document and ignores the target's shape

    @abstractmethod
    def write(self, doc: Any, target: Any, path: str, options: Mapping[str, Any]) -> None:
        """Write `target` to `path`. The extension of `path` is already the right one."""


class StepExporter(Exporter):
    format = "step"

    def write(self, doc: Any, target: Any, path: str, options: Mapping[str, Any]) -> None:
        import Import

        Import.export([target], path)


class IgesExporter(StepExporter):
    format = "iges"  # Import.export picks the writer from the extension


class BrepExporter(Exporter):
    format = "brep"

    def write(self, doc: Any, target: Any, path: str, options: Mapping[str, Any]) -> None:
        target.Shape.exportBrep(path)


class MeshExporter(Exporter):
    """Tessellate with the configured deflections (never the user's preferences), then write."""

    def write(self, doc: Any, target: Any, path: str, options: Mapping[str, Any]) -> None:
        import MeshPart

        mesh = MeshPart.meshFromShape(
            Shape=target.Shape,
            LinearDeflection=options.get("linear_deflection", DEFAULT_LINEAR_DEFLECTION),
            AngularDeflection=options.get("angular_deflection", DEFAULT_ANGULAR_DEFLECTION),
        )
        if mesh.CountFacets == 0:
            raise ValueError("tessellation produced no facets")
        mesh.write(path)


class StlExporter(MeshExporter):
    format = "stl"


class ThreeMfExporter(MeshExporter):
    format = "3mf"


class ObjExporter(MeshExporter):
    format = "obj"


class FcstdExporter(Exporter):
    format = "fcstd"
    needs_shape = False

    def write(self, doc: Any, target: Any, path: str, options: Mapping[str, Any]) -> None:
        doc.saveCopy(path)  # the recomputed document, variant baked in; leaves doc untouched


def _require_gui(format_name: str) -> None:
    import FreeCAD

    if not FreeCAD.GuiUp:
        raise UnsupportedFormat(f"'{format_name}' needs the GUI stage (FreeCAD with a display)")


def _pump_gui(seconds: float) -> None:
    import time

    import FreeCADGui

    end = time.monotonic() + seconds
    while time.monotonic() < end:
        FreeCADGui.updateGui()
        time.sleep(0.02)


def _part_views(page: Any) -> list[Any]:
    return [view for view in page.Views if hasattr(view, "getVisibleEdges")]


def _wait_for_geometry(page: Any) -> None:
    """Let Qt run until every part view on `page` has worked out its geometry (or give up)."""
    import time

    import FreeCADGui

    views = _part_views(page)
    deadline = time.monotonic() + VIEW_TIMEOUT_SECONDS
    while True:
        FreeCADGui.updateGui()
        pending = [view.Label for view in views if not view.getVisibleEdges()]
        if not pending:
            return
        if time.monotonic() > deadline:
            raise RuntimeError(
                f"TechDraw did not draw {', '.join(pending)} within {VIEW_TIMEOUT_SECONDS:g}s")
        time.sleep(0.05)


class PdfExporter(Exporter):
    """A TechDraw page, exactly as FreeCAD's own "Export PDF" writes it."""

    format = "pdf"
    needs_shape = False  # the target is a page, not a shape

    def write(self, doc: Any, target: Any, path: str, options: Mapping[str, Any]) -> None:
        _require_gui(self.format)
        import TechDrawGui

        # A page that was never shown exports blank: opening its view makes TechDraw draw it,
        # and it works out each view's geometry on a background thread, so wait for that.
        target.ViewObject.doubleClicked()
        _wait_for_geometry(target)
        _pump_gui(PAINT_SETTLE_SECONDS)
        # FreeCAD 1.0's first export of a page leaves the views' lines out; the next one has
        # them, once the views have been asked to paint. Do a throwaway export to get there.
        warmup = path + ".warmup"
        TechDrawGui.exportPageAsPdf(target, warmup)
        if os.path.exists(warmup):
            os.remove(warmup)
        for view in _part_views(target):
            view.requestPaint()
        _pump_gui(PAINT_SETTLE_SECONDS)
        TechDrawGui.exportPageAsPdf(target, path)


def _three_d_view(gui_doc: Any) -> Any:
    """The document's 3D view. Some FreeCADs make a TechDraw page the active window instead."""
    view = gui_doc.ActiveView
    if hasattr(view, "viewIsometric") and hasattr(view, "saveImage"):
        return view
    return gui_doc.createView("Gui::View3DInventor")


class PngExporter(Exporter):
    """Render the target alone in the 3D view and save the picture."""

    format = "png"

    def write(self, doc: Any, target: Any, path: str, options: Mapping[str, Any]) -> None:
        _require_gui(self.format)
        import FreeCADGui

        FreeCADGui.setActiveDocument(doc.Name)
        gui_doc = FreeCADGui.getDocument(doc.Name)
        # Show the target alone. Other exports of this variant share the document, so put
        # everything back afterwards (a hidden TechDraw page would export blank).
        shaped = [
            candidate for candidate in doc.Objects
            if hasattr(candidate, "Shape")
            and hasattr(getattr(candidate, "ViewObject", None), "Visibility")
        ]
        before = [candidate.ViewObject.Visibility for candidate in shaped]
        try:
            for candidate in shaped:
                candidate.ViewObject.Visibility = candidate.Name == target.Name
            view = _three_d_view(gui_doc)
            getattr(view, VIEWS[options.get("view", DEFAULT_VIEW)])()
            FreeCADGui.updateGui()
            FreeCADGui.SendMsgToActiveView("ViewFit")
            view.saveImage(
                path, options.get("width", DEFAULT_IMAGE_WIDTH),
                options.get("height", DEFAULT_IMAGE_HEIGHT),
                BACKGROUNDS[options.get("background", DEFAULT_BACKGROUND)],
            )
        finally:
            for candidate, visible in zip(shaped, before, strict=True):
                candidate.ViewObject.Visibility = visible


_EXPORTERS: dict[str, Exporter] = {
    exporter.format: exporter
    for exporter in (
        StepExporter(), IgesExporter(), BrepExporter(), StlExporter(), ThreeMfExporter(),
        ObjExporter(), FcstdExporter(), PdfExporter(), PngExporter(),
    )
}


def get_exporter(format_name: str) -> Exporter:
    """The exporter for a format. GUI formats are returned too; they refuse to write without a GUI."""
    exporter = _EXPORTERS.get(format_name)
    if exporter is None:
        raise UnsupportedFormat(f"unknown format '{format_name}'")
    return exporter


def check_written(path: str) -> None:
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        raise ValueError("exporter produced no output")
