"""One small class per output format behind a common Exporter interface."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from collections.abc import Mapping
from typing import Any

DEFAULT_LINEAR_DEFLECTION = 0.05  # mm
DEFAULT_ANGULAR_DEFLECTION = 0.3  # radians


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


_EXPORTERS: dict[str, Exporter] = {
    exporter.format: exporter
    for exporter in (
        StepExporter(), IgesExporter(), BrepExporter(), StlExporter(), ThreeMfExporter(),
        ObjExporter(), FcstdExporter(),
    )
}
GUI_FORMATS = frozenset({"pdf", "png"})


def get_exporter(format_name: str) -> Exporter:
    if format_name in GUI_FORMATS:
        raise UnsupportedFormat(f"'{format_name}' needs the GUI stage, which is not implemented yet")
    exporter = _EXPORTERS.get(format_name)
    if exporter is None:
        raise UnsupportedFormat(f"unknown format '{format_name}'")
    return exporter


def check_written(path: str) -> None:
    if not os.path.isfile(path) or os.path.getsize(path) == 0:
        raise ValueError("exporter produced no output")
