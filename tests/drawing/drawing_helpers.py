"""Small synthetic Proteus files for the drawing tests (no public content)."""

from __future__ import annotations

import re
from pathlib import Path

from dexpi_kg.drawing.model import DrawingModel
from dexpi_kg.drawing.reader import read_drawing_file

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "tests" / "fixtures" / "public" / "dexpi-1.3"
GRAPHICS_FILES = ("C01V04-VER.EX01.xml", "C02V03-VER.EX02.xml", "C03V04-VER.EX02.xml")

BLACK = '<Presentation R="0" G="0" B="0" LineType="0" LineWeight="0.5"/>'


def position(x: float, y: float, rx: float = 1, ry: float = 0, z: float = 1) -> str:
    """A ``Position`` element."""
    return (
        f'<Position><Location X="{x}" Y="{y}" Z="0"/><Axis X="0" Y="0" Z="{z}"/>'
        f'<Reference X="{rx}" Y="{ry}" Z="0"/></Position>'
    )


def polyline(*points: tuple[float, float], tag: str = "PolyLine", presentation: str = BLACK) -> str:
    """A ``PolyLine`` (or ``CenterLine``/``Line``) element."""
    coordinates = "".join(f'<Coordinate X="{x}" Y="{y}"/>' for x, y in points)
    return f'<{tag} NumPoints="{len(points)}">{presentation}{coordinates}</{tag}>'


def text(
    string: str,
    x: float,
    y: float,
    *,
    justification: str | None = None,
    angle: float | None = None,
    height: float = 2,
    extra: str = "",
) -> str:
    """A ``Text`` element."""
    attributes = f'Font="Calibri" Height="{height}" Width="0" String="{string}"'
    if justification is not None:
        attributes += f' Justification="{justification}"'
    if angle is not None:
        attributes += f' TextAngle="{angle}"'
    return f'<Text {attributes}><Presentation R="0" G="0" B="0"/>{position(x, y)}{extra}</Text>'


def plant(
    body: str,
    *,
    catalogue: str = "",
    drawing: str = "",
    extent: tuple[float, float, float, float] | None = (0, 0, 100, 50),
) -> str:
    """A whole Proteus file: plant items, an optional drawing and an optional catalogue."""
    extent_xml = ""
    if extent is not None:
        x0, y0, x1, y1 = extent
        extent_xml = f'<Extent><Min X="{x0}" Y="{y0}"/><Max X="{x1}" Y="{y1}"/></Extent>'
    drawing_xml = (
        f'<Drawing Name="Synthetic" Type="PID"><Presentation R="1" G="1" B="1"/>'
        f"{extent_xml}{drawing}</Drawing>"
        if extent is not None or drawing
        else ""
    )
    catalogue_xml = f'<ShapeCatalogue Name="c">{catalogue}</ShapeCatalogue>' if catalogue else ""
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<PlantModel>'
        '<PlantInformation SchemaVersion="4.1.1" Units="mm" Application="Test"/>'
        f"{drawing_xml}{catalogue_xml}{body}</PlantModel>"
    )


def read(tmp_path: Path, xml: str, name: str = "synthetic.xml") -> DrawingModel:
    """Write a file into ``tmp_path`` and read its drawing."""
    path = tmp_path / name
    path.write_text(xml, encoding="utf-8")
    return read_drawing_file(path)


def numbers(text: str) -> list[float]:
    """Every number in a string, in order."""
    return [float(n) for n in re.findall(r"-?\d+(?:\.\d+)?", text)]
