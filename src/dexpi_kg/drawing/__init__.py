"""The drawing view: our own renderer of the graphics (architecture decision record 0012).

``read_drawing`` / ``read_drawing_file`` read the graphics (Proteus, or the Diagram of a DEXPI XML
file, :mod:`dexpi_kg.drawing.dexpi_xml`) into a :class:`DrawingModel`;
``render_svg`` writes it as deterministic SVG; ``write_drawing_page`` writes the page
``drawing.html`` with pan, zoom and the highlight read from ``#node=<identifier>``;
``write_view_page`` writes ``view.html``, the drawing and the graph page side by side.
"""

from __future__ import annotations

from dexpi_kg.drawing.model import DrawingModel, Located
from dexpi_kg.drawing.page import (
    DRAWING_FILE,
    PageOptions,
    render_drawing_page,
    write_drawing_page,
)
from dexpi_kg.drawing.reader import (
    DRAWN_FORMATS,
    drawing_not_read,
    read_drawing,
    read_drawing_file,
)
from dexpi_kg.drawing.svg import Frame, render_svg
from dexpi_kg.drawing.view import VIEW_FILE, ViewOptions, render_view_page, write_view_page

__all__ = [
    "DRAWING_FILE",
    "DRAWN_FORMATS",
    "VIEW_FILE",
    "DrawingModel",
    "Frame",
    "Located",
    "PageOptions",
    "ViewOptions",
    "drawing_not_read",
    "read_drawing",
    "read_drawing_file",
    "render_drawing_page",
    "render_svg",
    "render_view_page",
    "write_drawing_page",
    "write_view_page",
]
