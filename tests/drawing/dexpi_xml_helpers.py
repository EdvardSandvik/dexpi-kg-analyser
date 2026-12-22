"""Small synthetic DEXPI XML (2.0.1) files for the tests of the 2.0 graphics reader.

Each helper writes one ``Object`` of the Core Diagram package as the reference P&ID writes it
(``tests/fixtures/public/dexpi-2.0.1/reference_pid.xml``); :func:`model` wraps a conceptual model,
a diagram and a shape catalogue into a whole file. No public content.
"""

from __future__ import annotations

from pathlib import Path

from dexpi_kg.drawing.model import DrawingModel
from dexpi_kg.drawing.reader import read_drawing_file

ROOT = Path(__file__).resolve().parents[2]
GRAPHICS_FIXTURES = ROOT / "tests" / "fixtures" / "synthetic-dexpi-2.0" / "graphics"


def data(name: str, value: str) -> str:
    """A ``Data`` element with one value element."""
    return f'<Data property="{name}">{value}</Data>'


def double(value: float) -> str:
    return f"<Double>{value}</Double>"


def string(value: str) -> str:
    return f"<String>{value}</String>"


def reference(data_reference: str) -> str:
    return f'<DataReference data="{data_reference}"/>'


def point_value(x: float, y: float) -> str:
    return (
        '<AggregatedDataValue type="Core/Diagram.Point">'
        f"{data('X', double(x))}{data('Y', double(y))}</AggregatedDataValue>"
    )


def colour_value(r: int = 0, g: int = 0, b: int = 0) -> str:
    return (
        '<AggregatedDataValue type="Core/Diagram.Color">'
        f"{data('B', f'<Integer>{b}</Integer>')}{data('G', f'<Integer>{g}</Integer>')}"
        f"{data('R', f'<Integer>{r}</Integer>')}</AggregatedDataValue>"
    )


def stroke(
    width: float = 0.5, dash: str = "Solid", colour: tuple[int, int, int] = (0, 0, 0)
) -> str:
    """A ``Stroke`` data property."""
    return data(
        "Stroke",
        '<AggregatedDataValue type="Core/Diagram.Stroke">'
        f"{data('Color', colour_value(*colour))}"
        f"{data('DashStyle', reference('Core/Diagram.DashStyle.' + dash))}"
        f"{data('Width', double(width))}</AggregatedDataValue>",
    )


def obj(kind: str, body: str = "", object_id: str | None = None) -> str:
    """An ``Object`` of a class."""
    identifier = f' id="{object_id}"' if object_id else ""
    return f'<Object{identifier} type="{kind}">{body}</Object>'


def components(name: str, *objects: str) -> str:
    return f'<Components property="{name}">{"".join(objects)}</Components>'


def references(name: str, *targets: str) -> str:
    listed = " ".join(f"#{t}" for t in targets)
    return f'<References objects="{listed}" property="{name}"/>'


def polyline(*points: tuple[float, float], dash: str = "Solid", width: float = 0.5) -> str:
    """A ``PolyLine``."""
    return obj(
        "Core/Diagram.PolyLine",
        data("Points", "".join(point_value(x, y) for x, y in points)) + stroke(width, dash),
    )


def polygon(*points: tuple[float, float], fill: str = "Transparent") -> str:
    """A ``Polygon``."""
    return obj(
        "Core/Diagram.Polygon",
        data("FillStyle", reference("Core/Diagram.FillStyle." + fill))
        + data("Points", "".join(point_value(x, y) for x, y in points))
        + stroke(),
    )


def ellipse(
    cx: float, cy: float, rx: float, ry: float, rotation: float = 0, fill: str = "Transparent"
) -> str:
    """An ``Ellipse``."""
    return obj(
        "Core/Diagram.Ellipse",
        data("Center", point_value(cx, cy))
        + data("FillStyle", reference("Core/Diagram.FillStyle." + fill))
        + data("HorizontalSemiAxis", double(rx))
        + data("Rotation", double(rotation))
        + stroke()
        + data("VerticalSemiAxis", double(ry)),
    )


def arc(
    cx: float, cy: float, rx: float, ry: float, start: float, end: float, rotation: float = 0
) -> str:
    """An ``EllipseArc``."""
    return obj(
        "Core/Diagram.EllipseArc",
        data("Center", point_value(cx, cy))
        + data("EndAngle", double(end))
        + data("HorizontalSemiAxis", double(rx))
        + data("Rotation", double(rotation))
        + data("StartAngle", double(start))
        + stroke()
        + data("VerticalSemiAxis", double(ry)),
    )


def text(
    value: str,
    x: float,
    y: float,
    *,
    rotation: float = 0,
    size: float = 2.5,
    alignment: str = "LeftBottom",
    template: str = "",
) -> str:
    """A ``Text``, with an optional ``TextTemplate`` (see :func:`template`)."""
    return obj(
        "Core/Diagram.Text",
        data("Alignment", reference("Core/Diagram.TextAlignment." + alignment))
        + data("Color", colour_value())
        + data("Font", string("Calibri"))
        + data("Position", point_value(x, y))
        + data("Rotation", double(rotation))
        + data("Size", double(size))
        + (components("Template", template) if template else "")
        + data("Text", string(value)),
    )


def template(*fragments: str) -> str:
    """A ``TextTemplate`` of fragments (:func:`literal`, :func:`attribute`)."""
    return obj("Core/Diagram.TextTemplate", components("Fragments", *fragments))


def literal(value: str) -> str:
    return obj("Core/Diagram.LiteralText", data("Text", string(value)))


def attribute(target: str, name: str, kind: str = "Value") -> str:
    return obj(
        "Core/Diagram.AttributeRepresentation",
        data("AttributeName", string(name))
        + references("Object", target)
        + data("Type", reference("Core/Diagram.AttributeRepresentationType." + kind)),
    )


def shape_usage(
    shape: str,
    x: float,
    y: float,
    *,
    rotation: float = 0,
    scale: tuple[float, float] = (1, 1),
    mirrored: bool = False,
) -> str:
    """A ``ShapeUsage`` of a shape id."""
    return obj(
        "Core/Diagram.ShapeUsage",
        data("IsMirrored", f"<Boolean>{'true' if mirrored else 'false'}</Boolean>")
        + data("Position", point_value(x, y))
        + data("Rotation", double(rotation))
        + data("ScaleX", double(scale[0]))
        + data("ScaleY", double(scale[1]))
        + references("Shape", shape),
    )


def shape(shape_id: str, *primitives: str) -> str:
    """A ``Shape`` with primitives in its own coordinates."""
    return obj(
        "Core/Diagram.Shape",
        data("Name", string(shape_id))
        + (components("Primitives", *primitives) if primitives else "")
        + data("SymbolRegistrationNumber", string(shape_id)),
        shape_id,
    )


def static(*elements: str, kind: str = "Core/Diagram.Static") -> str:
    """A representation type group (``Static`` by default) with graphical elements."""
    return obj(kind, components("Elements", *elements) if elements else "")


def group(represents: str, *groups: str, node_positions: tuple[str, ...] = ()) -> str:
    """A ``RepresentationGroup`` of an object."""
    body = components("Groups", *groups) if groups else ""
    if node_positions:
        body += components("NodePositions", *node_positions)
    return obj("Core/Diagram.RepresentationGroup", body + references("Represents", represents))


def node_position(
    x: float, y: float, node: str | None = None, position_id: str | None = None
) -> str:
    """A ``PipingNodePosition`` (with a node) or an ``InstrumentationNodePosition``."""
    if node is None:
        return obj(
            "Plant/Diagram.InstrumentationNodePosition",
            data("Position", point_value(x, y)),
            position_id,
        )
    return obj(
        "Plant/Diagram.PipingNodePosition",
        references("Node", node) + data("Position", point_value(x, y)),
        position_id,
    )


def connector(
    source: str | None, target: str | None, *inner: tuple[float, float], dash: str = "Solid"
) -> str:
    """A ``ConnectorLine`` between two node positions (by id)."""
    body = ""
    if inner:
        body += data("InnerPoints", "".join(point_value(x, y) for x, y in inner))
    if source:
        body += references("Source", source)
    body += stroke(0.5, dash)
    if target:
        body += references("Target", target)
    return obj("Core/Diagram.ConnectorLine", body)


DEFAULT_PLANT = obj(
    "Plant/ProcessEquipment.Tank",
    data("TagName", string("T1"))
    + components(
        "Nozzles",
        obj(
            "Plant/ProcessEquipment.ProcessNozzle",
            components("Nodes", obj("Plant/Piping.PipingNode", "", "PipingNode1"))
            + data("SubTagName", string("N1")),
            "Nozzle1",
        ),
    ),
    "Tank1",
)


def model(
    groups: str = "",
    *,
    shapes: str = "",
    plant: str = DEFAULT_PLANT,
    extent: tuple[float, float, float, float] | None = (0, 0, 100, 50),
    diagram: bool = True,
    background: tuple[int, int, int] = (255, 255, 255),
) -> str:
    """A whole DEXPI XML file: a plant model (``PlantModel1``), a diagram and a catalogue."""
    extent_xml = ""
    if extent is not None:
        x0, y0, x1, y1 = extent
        extent_xml = (
            data("MaxX", double(x1))
            + data("MaxY", double(y1))
            + data("MinX", double(x0))
            + data("MinY", double(y0))
        )
    diagram_xml = ""
    if diagram:
        diagram_xml = components(
            "Diagram",
            obj(
                "Core/Diagram.Diagram",
                data("BackgroundColor", colour_value(*background))
                + (components("Groups", groups) if groups else "")
                + extent_xml
                + data("Name", string("Synthetic diagram"))
                + references("Represents", "PlantModel1"),
            ),
        )
    catalogue = ""
    if shapes:
        catalogue = components(
            "ShapeCatalogues",
            obj(
                "Core/Diagram.ShapeCatalogue",
                data("Name", string("catalogue")) + components("Shapes", shapes),
            ),
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<Model name="synthetic" uri="http://example.org/synthetic">'
        '<Import prefix="Core" source="https://data.dexpi.org/models/2.0.1/Core.xml"/>'
        '<Import prefix="Plant" source="https://data.dexpi.org/models/2.0.1/Plant.xml"/>'
        '<Object type="Core/EngineeringModel">'
        + components(
            "ConceptualModel",
            obj("Plant/PlantModel", components("TaggedPlantItems", plant), "PlantModel1"),
        )
        + diagram_xml
        + data("ExportDateTime", "<DateTime>2026-12-20T10:00:00</DateTime>")
        + data("OriginatingSystemName", string("tests"))
        + data("OriginatingSystemVendorName", string("tests"))
        + data("OriginatingSystemVersion", string("1"))
        + catalogue
        + "</Object></Model>"
    )


def read(tmp_path: Path, xml: str, name: str = "synthetic.xml") -> DrawingModel:
    """Write a DEXPI XML file into ``tmp_path`` and read its drawing."""
    path = tmp_path / name
    path.write_text(xml, encoding="utf-8")
    return read_drawing_file(path)
