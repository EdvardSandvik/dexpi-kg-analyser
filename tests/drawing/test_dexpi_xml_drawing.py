"""The DEXPI XML (2.0/2.0.1) graphics reader, one construct at a time (record 0012, amendment
2026-12-20, G-01 to G-15).

Each test writes a small synthetic file with :mod:`dexpi_xml_helpers` and checks the drawing model
or its SVG. The SVG of a 2.0 file shows the file's own coordinates (y down), because the reader
flips them into the model's y-up convention and the SVG writer flips them back (G-01).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from dexpi_xml_helpers import (
    GRAPHICS_FIXTURES,
    arc,
    attribute,
    connector,
    ellipse,
    group,
    literal,
    model,
    node_position,
    obj,
    point_value,
    polygon,
    polyline,
    read,
    shape,
    shape_usage,
    static,
    template,
    text,
)
from lxml import etree

from dexpi_kg.drawing import dexpi_xml as reader
from dexpi_kg.drawing import read_drawing, render_svg
from dexpi_kg.drawing.model import DrawingModel, Item, Primitive
from dexpi_kg.drawing.page import NO_DIAGRAM_NOTICE, notice_text
from dexpi_kg.drawing.reader import EMPTY_SYMBOL, HATCH, LINE_BREAK, LITERAL_BREAK
from dexpi_kg.drawing.svg import Frame

ROOT = Path(__file__).resolve().parents[2]
XSD = ROOT / "vendor" / "dexpi" / "dexpi-2.0.1" / "DEXPI_XML_Schema.xsd"
SMALL_PID = GRAPHICS_FIXTURES / "small-pid.xml"


def primitives(drawing: DrawingModel) -> list[Primitive]:
    return [item.primitive for item in drawing.items if item.primitive is not None]


def only(drawing: DrawingModel) -> Item:
    (item,) = drawing.items
    return item


def svg_point(drawing: DrawingModel, point: tuple[float, float]) -> tuple[float, float]:
    """A model point in the SVG, in drawing units (the frame's scale-up divided out)."""
    frame = Frame.of(drawing.sheet.box)
    x, y = frame.point(point)
    return (round(x / frame.factor, 6), round(y / frame.factor, 6))


def counts(drawing: DrawingModel) -> dict[str, int]:
    return dict(drawing.not_drawn)


# ------------------------------------------------------------------------- sheet and dispatch


def test_the_sheet_comes_from_the_diagram(tmp_path: Path) -> None:
    drawing = read(tmp_path, model(extent=(10, 5, 430, 302), background=(0, 0, 51)))
    assert drawing.has_graphics
    assert drawing.source_format == "dexpiXml"
    assert drawing.sheet.from_extent
    assert (drawing.sheet.box.min_x, drawing.sheet.box.min_y) == (10, 5)
    assert (drawing.sheet.box.max_x, drawing.sheet.box.max_y) == (430, 302)
    assert drawing.sheet.background == "#000033"
    assert drawing.drawing_name == "Synthetic diagram"
    assert drawing.items == ()
    assert drawing.not_drawn == ()


def test_a_diagram_without_an_extent_gets_a_sheet_around_its_content(tmp_path: Path) -> None:
    drawing = read(tmp_path, model(static(polyline((0, 0), (40, 20))), extent=None))
    assert drawing.has_graphics
    assert not drawing.sheet.from_extent
    box = drawing.sheet.box
    assert box.min_x < 0
    assert box.max_x > 40


def test_a_file_without_a_diagram_has_no_graphics_but_lists_its_elements(tmp_path: Path) -> None:
    drawing = read(tmp_path, model(diagram=False))
    assert not drawing.has_graphics
    assert [e.element_id for e in drawing.elements] == [
        "PlantModel1",
        "Tank1",
        "Nozzle1",
        "PipingNode1",
    ]
    assert all(e.how == "none" for e in drawing.elements)
    assert notice_text(drawing).startswith(NO_DIAGRAM_NOTICE)
    assert "4 elements with an identifier" in notice_text(drawing)


def test_read_drawing_dispatches_on_the_root_element(tmp_path: Path) -> None:
    xml = model(static(polyline((0, 0), (10, 10))))
    root = etree.fromstring(xml.split("\n", 1)[1].encode())
    from_tree = read_drawing(etree.ElementTree(root))
    from_file = read(tmp_path, xml)
    assert from_tree == from_file
    assert from_tree.source_format == "dexpiXml"


# ------------------------------------------------------------------------- coordinates (G-01)


def test_a_polyline_is_flipped_into_the_model_and_back_in_the_svg(tmp_path: Path) -> None:
    drawing = read(tmp_path, model(static(polyline((10, 5), (30, 45)))))
    line = primitives(drawing)[0]
    assert line.kind == "polyline"
    assert line.points == ((10, 45), (30, 5))  # y' = MinY + MaxY - y = 50 - y
    assert [svg_point(drawing, p) for p in line.points] == [(10, 5), (30, 45)]
    assert '<polyline class="primitive" points="10,5 30,45"' in render_svg(drawing)


def test_a_polygon_keeps_its_fill(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(
            static(
                polygon((0, 0), (10, 0), (10, 10), fill="Solid"),
                polygon((0, 0), (10, 0), (10, 10), fill="Hatch"),
                polygon((0, 0), (10, 0), (10, 10)),
            )
        ),
    )
    assert [p.filled for p in primitives(drawing)] == ["Solid", "Hatch", ""]
    assert all(p.kind == "polygon" for p in primitives(drawing))
    assert counts(drawing) == {HATCH: 1}


def test_lines_and_polygons_with_too_few_points_are_counted(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(static(polyline((1, 1)), polygon((0, 0), (1, 1)), polyline((0, 0), (1, 1)))),
    )
    assert len(drawing.items) == 1
    assert counts(drawing) == {
        "PolyLine with fewer than 2 points (skipped)": 1,
        "Polygon with fewer than 3 points (skipped)": 1,
    }


def test_stroke_colour_width_and_dash_style(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(
            static(
                polyline((0, 0), (10, 0), dash="Dash", width=0.35),
                polyline((0, 0), (10, 0), dash="Solid", width=0),
            )
        ),
    )
    dashed, thin = primitives(drawing)
    assert dashed.style.line_type == "Dash"
    assert dashed.style.weight == pytest.approx(0.35)
    assert thin.style.line_type == "0"
    assert thin.style.weight is None  # a width of 0 is drawn thin
    svg = render_svg(drawing)
    # Dash is [5, 7] times the width (specification 2.0.1, DashStyle, round line caps)
    assert 'stroke-width="0.35" stroke-dasharray="1.75 2.45"' in svg


@pytest.mark.parametrize(
    ("dash", "pattern"),
    [
        ("Dot", (0.0, 2.0)),
        ("LongDash", (11.0, 13.0)),
        ("ShortDash", (3.0, 1.5)),
        ("DashShortDash", (5.0, 7.0, 2.0, 7.0)),
        ("LongDashShortDash", (11.0, 13.0, 2.0, 13.0)),
        ("LongDashShortDashShortDash", (11.0, 13.0, 2.0, 6.0, 2.0, 13.0)),
    ],
)
def test_every_dash_style_has_the_specification_pattern(
    tmp_path: Path, dash: str, pattern: tuple[float, ...]
) -> None:
    drawing = read(tmp_path, model(static(polyline((0, 0), (10, 0), dash=dash, width=1))))
    found = re.search(r'stroke-dasharray="([^"]+)"', render_svg(drawing))
    assert found is not None
    assert tuple(float(n) for n in found.group(1).split()) == pattern


def test_an_ellipse_turns_clockwise_in_the_file_and_anticlockwise_in_the_model(
    tmp_path: Path,
) -> None:
    drawing = read(
        tmp_path, model(static(ellipse(20, 10, 6, 3, rotation=30), ellipse(40, 10, 4, 4)))
    )
    oval, circle = primitives(drawing)
    assert oval.kind == "ellipse"
    assert oval.points == ((20, 40),)
    assert (oval.radius, oval.radius2, oval.rotation) == (6, 3, 330)
    assert circle.kind == "circle"
    assert (circle.radius, circle.rotation) == (4, 0)
    # -330 degrees in the SVG (y down) is 30 degrees clockwise on the screen, as in the file
    assert 'transform="rotate(-330 20 10)"' in render_svg(drawing)


def test_an_arc_runs_clockwise_from_start_to_end_as_the_file_says(tmp_path: Path) -> None:
    # a circle of radius 3 at (50, 25): clockwise (y down) from 0 degrees (53, 25) to 90 (50, 28)
    drawing = read(tmp_path, model(static(arc(50, 25, 3, 3, 0, 90))))
    curve = primitives(drawing)[0]
    assert curve.kind == "arc"
    assert (curve.start, curve.end) == (270, 0)  # anti-clockwise from -90 to 0 in the model
    path = re.search(r'<path class="primitive" d="([^"]+)"', render_svg(drawing))
    assert path is not None
    assert path.group(1) == "M 50 28 A 3 3 0 0 0 53 25"  # the same quarter, drawn back to front


def test_the_angles_of_an_elliptical_arc_are_measured_on_the_unit_circle(tmp_path: Path) -> None:
    # specification 2.0.1, EllipseArc: the end point of angle t is (rx cos t, ry sin t)
    drawing = read(tmp_path, model(static(arc(10, 20, 110, 50, 288, 20, rotation=35))))
    curve = primitives(drawing)[0]
    path = re.search(r'd="M ([-\d.]+) ([-\d.]+) A [^"]* ([-\d.]+) ([-\d.]+)"', render_svg(drawing))
    assert path is not None
    start_x, start_y, end_x, end_y = (float(v) for v in path.groups())
    # the specification's worked example: start (65.1197, 0.5439), end (84.8639, 93.2967); the
    # model draws the arc from the end to the start, anti-clockwise
    assert (start_x, start_y) == pytest.approx((84.8639, 93.2967), abs=1e-3)
    assert (end_x, end_y) == pytest.approx((65.1197, 0.5439), abs=1e-3)
    assert curve.rotation == 325


# ------------------------------------------------------------------------- texts (G-05, G-06)


def test_a_text_keeps_its_size_alignment_and_turns_anticlockwise_in_the_model(
    tmp_path: Path,
) -> None:
    drawing = read(
        tmp_path,
        model(static(text("P-101", 30, 20, rotation=270, size=3.5, alignment="CenterTop"))),
    )
    label = primitives(drawing)[0]
    assert (label.text, label.height, label.justification) == ("P-101", 3.5, "CenterTop")
    assert label.points == ((30, 30),)
    assert label.rotation == 90
    assert 'transform="rotate(-90 30 20)"' in render_svg(drawing)


def test_the_text_value_is_drawn_and_the_template_names_the_objects(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(
            group(
                "Tank1",
                static(
                    text(
                        "N1 / T1",
                        10,
                        10,
                        template=template(
                            attribute("Nozzle1", "SubTagName"),
                            literal(" / "),
                            attribute("Tank1", "TagName"),
                        ),
                    ),
                    kind="Plant/Diagram.EquipmentTagNameLabel",
                ),
            )
        ),
    )
    item = only(drawing)
    assert item.primitive is not None
    assert item.primitive.text == "N1 / T1"
    assert item.owner == "Tank1"
    assert item.is_label
    assert item.refers == ("Nozzle1", "Tank1")
    assert drawing.not_drawn == ()


def test_an_empty_text_is_built_from_its_template(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(
            static(
                text("", 10, 10, template=template(literal("Tag "), attribute("Tank1", "TagName")))
            )
        ),
    )
    assert primitives(drawing)[0].text == "Tag T1"
    assert counts(drawing) == {reader.TEMPLATE_FILLED: 1}


def test_an_empty_text_whose_template_cannot_be_resolved_is_skipped(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(
            static(
                text("", 10, 10, template=template(attribute("Tank1", "NoSuchData"))),
                text("", 10, 10, template=template(attribute("Missing1", "TagName"))),
                text("", 10, 10),
            )
        ),
    )
    assert drawing.items == ()
    assert counts(drawing) == {reader.TEMPLATE_UNRESOLVED: 2, reader.EMPTY_TEXT: 1}


@pytest.mark.parametrize(
    ("data", "kind", "expected"),
    [
        ("<String>abc</String>", "Value", "abc"),
        ('<DataReference data="Plant/Enumerations.Some.Literal"/>', "Value", "Literal"),
        ("<Undefined/>", "Value", ""),
        (
            '<AggregatedDataValue type="Core/PhysicalQuantities.PhysicalQuantity">'
            '<Data property="Unit"><DataReference data="Core/PhysicalQuantities.LengthUnit.Metre"/>'
            '</Data><Data property="Value"><Double>4.5</Double></Data></AggregatedDataValue>',
            "ValueAndUnits",
            "4.5 Metre",
        ),
        (
            '<AggregatedDataValue type="Core/PhysicalQuantities.PhysicalQuantity">'
            '<Data property="Unit"><DataReference data="Core/PhysicalQuantities.LengthUnit.Metre"/>'
            '</Data><Data property="Value"><Double>4.5</Double></Data></AggregatedDataValue>',
            "Units",
            "Metre",
        ),
        (
            '<AggregatedDataValue type="Core/DataTypes.MultiLanguageString">'
            '<Data property="SingleLanguageStrings">'
            '<AggregatedDataValue type="Core/DataTypes.SingleLanguageString">'
            '<Data property="Language"><String>en</String></Data>'
            '<Data property="Value"><String>tank</String></Data></AggregatedDataValue>'
            "</Data></AggregatedDataValue>",
            "Value",
            "tank",
        ),
        ('<AggregatedDataValue type="Other.Thing"/>', "Value", ""),
    ],
)
def test_template_values_of_every_data_form(
    tmp_path: Path, data: str, kind: str, expected: str
) -> None:
    plant = obj(
        "Plant/ProcessEquipment.Tank",
        f'<Data property="Description">{data}</Data>',
        "Tank1",
    )
    drawing = read(
        tmp_path,
        model(
            static(
                text(
                    "",
                    0,
                    0,
                    template=template(
                        literal("["), attribute("Tank1", "Description", kind), literal("]")
                    ),
                )
            ),
            plant=plant,
        ),
    )
    assert primitives(drawing)[0].text == f"[{expected}]"


def test_line_breaks_in_a_text_are_counted_as_for_proteus(tmp_path: Path) -> None:
    drawing = read(tmp_path, model(static(text("a&#10;b", 0, 0), text("c\\nd", 0, 0))))
    assert [p.text for p in primitives(drawing)] == ["a b", "c\\nd"]
    assert counts(drawing) == {LINE_BREAK: 1, LITERAL_BREAK: 1}


# ------------------------------------------------------------------------- symbols (G-02)


SQUARE = shape("Square", polyline((0, 0), (5, 0)))


@pytest.mark.parametrize(
    ("usage", "expected"),
    [
        (shape_usage("Square", 20, 20), (25, 20)),
        (shape_usage("Square", 20, 20, rotation=90), (20, 25)),  # clockwise on the screen
        (shape_usage("Square", 20, 20, mirrored=True), (15, 20)),
        (shape_usage("Square", 20, 20, scale=(2, 1)), (30, 20)),
        (shape_usage("Square", 20, 20, rotation=90, mirrored=True), (20, 15)),
    ],
)
def test_a_shape_usage_places_its_shape(
    tmp_path: Path, usage: str, expected: tuple[float, float]
) -> None:
    drawing = read(tmp_path, model(static(usage), shapes=SQUARE))
    item = only(drawing)
    assert item.placement is not None
    assert item.symbol == "Square"
    local_end = drawing.catalogue["Square"][0].points[1]
    assert svg_point(drawing, item.placement.apply(local_end)) == pytest.approx(expected)
    assert svg_point(drawing, item.placement.apply((0.0, 0.0))) == pytest.approx((20, 20))


def test_a_point_in_a_shape_has_its_y_axis_flipped(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(
            static(shape_usage("S", 20, 20)),
            shapes=shape("S", polyline((0, 0), (0, 5)), text("x", 1, 2, rotation=90)),
        ),
    )
    line, label = drawing.catalogue["S"]
    assert line.points == ((0, 0), (0, -5))
    assert label.points == ((1, -2),)
    assert label.rotation == 270
    item = only(drawing)
    assert item.placement is not None
    assert svg_point(drawing, item.placement.apply(line.points[1])) == (20, 25)


def test_a_shape_usage_whose_shape_is_missing_is_a_cross(tmp_path: Path) -> None:
    drawing = read(tmp_path, model(static(shape_usage("Nothing", 20, 20)), shapes=SQUARE))
    item = only(drawing)
    assert item.missing
    assert item.symbol == "Nothing"
    assert counts(drawing) == {reader.MISSING_SHAPE: 1}
    assert 'class="symbol missing"' in render_svg(drawing)


def test_a_shape_without_primitives_draws_nothing_but_locates(tmp_path: Path) -> None:
    drawing = read(
        tmp_path, model(group("Tank1", static(shape_usage("Empty", 20, 20))), shapes=shape("Empty"))
    )
    item = only(drawing)
    assert item.box is not None
    assert item.box.min_x == item.box.max_x == 20
    assert counts(drawing) == {EMPTY_SYMBOL: 1}
    tank = next(e for e in drawing.elements if e.element_id == "Tank1")
    assert tank.how == "own"


def test_constructs_a_shape_cannot_hold_are_counted(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(
            static(shape_usage("S", 0, 0)),
            shapes=shape("S", connector(None, None, (0, 0), (1, 1)), shape_usage("T", 0, 0)),
        ),
    )
    assert counts(drawing) == {
        "ConnectorLine inside a Shape (not drawn)": 1,
        "ShapeUsage inside a Shape (not drawn)": 1,
        EMPTY_SYMBOL: 1,
    }


# ------------------------------------------------------------------------- connectors (G-07)


def test_a_connector_line_runs_from_its_source_through_its_inner_points_to_its_target(
    tmp_path: Path,
) -> None:
    drawing = read(
        tmp_path,
        model(
            group(
                "Tank1",
                static(connector("NP1", "NP2", (20, 5), (20, 15))),
                node_positions=(node_position(10, 5, position_id="NP1"),),
            )
            + group("Nozzle1", node_positions=(node_position(30, 15, position_id="NP2"),))
        ),
    )
    line = primitives(drawing)[0]
    assert [svg_point(drawing, p) for p in line.points] == [(10, 5), (20, 5), (20, 15), (30, 15)]
    assert line.source == "ConnectorLine"
    assert drawing.not_drawn == ()


def test_a_connector_end_without_a_node_position_is_left_out(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(
            static(connector("NP1", "Nowhere", (20, 5)), connector(None, "Nowhere")),
            shapes="",
        ).replace("</Model>", "</Model>"),
    )
    assert drawing.items == ()  # NP1 does not exist either: one inner point is not a line
    assert counts(drawing) == {
        reader.CONNECTOR_END: 3,
        "ConnectorLine with fewer than 2 points (skipped)": 2,
    }


# ------------------------------------------------------------------------- owners (G-03, G-04)


def test_each_primitive_belongs_to_the_object_its_nearest_group_represents(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(
            static(text("title", 0, 0))
            + group(
                "Tank1",
                static(polyline((0, 0), (1, 1))),
                group("Nozzle1", static(polyline((2, 2), (3, 3)))),
                static(text("T1", 5, 5), kind="Plant/Diagram.EquipmentTagNameLabel"),
            )
        ),
    )
    assert [(i.owner, i.is_label) for i in drawing.items] == [
        ("", False),
        ("Tank1", False),
        ("Nozzle1", False),
        ("Tank1", True),
    ]
    svg = render_svg(drawing)
    assert 'data-owner="Nozzle1"' in svg
    assert 'class="primitive label" data-owner="Tank1"' in svg


def test_a_group_that_represents_no_known_object_keeps_the_enclosing_owner(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(group("Tank1", group("Unknown9", static(polyline((0, 0), (1, 1)))))),
    )
    assert only(drawing).owner == "Tank1"
    assert counts(drawing) == {reader.NO_REPRESENTED: 1}


def test_classes_that_are_not_drawn_are_counted(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(obj("Core/Note") + static(obj("Core/Diagram.TextTemplate"), obj("Plant/Teleporter"))),
    )
    assert drawing.items == ()
    assert counts(drawing) == {
        "Note in the diagram, not a drawable class (not drawn)": 1,
        "TextTemplate in the diagram, not a drawable class (not drawn)": 1,
        "Teleporter in the diagram, not a drawable class (not drawn)": 1,
    }


def test_a_second_diagram_is_counted(tmp_path: Path) -> None:
    xml = model(static(polyline((0, 0), (1, 1))))
    start = xml.index('<Components property="Diagram">')
    end = xml.index("</Components>", xml.index("Synthetic diagram")) + len("</Components>")
    xml = xml[:end] + xml[start:end] + xml[end:]
    drawing = read(tmp_path, xml)
    assert len(drawing.items) == 1
    assert counts(drawing) == {reader.SECOND_DIAGRAM: 1}


# ------------------------------------------------------------------------- locating (G-08)


def test_a_piping_node_is_located_at_its_node_position(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(
            group(
                "Tank1",
                static(polyline((0, 0), (10, 10))),
                group("PipingNode1", node_positions=(node_position(40, 10, "PipingNode1"),)),
            )
        ),
    )
    located = {e.element_id: e for e in drawing.elements}
    node = located["PipingNode1"]
    assert node.how == "own"
    assert node.box is not None
    centre = ((node.box.min_x + node.box.max_x) / 2, (node.box.min_y + node.box.max_y) / 2)
    assert svg_point(drawing, centre) == pytest.approx((40, 10))
    assert located["Tank1"].how == "own"
    assert located["Nozzle1"].how == "children"
    # G-03: the plant model, which the diagram represents, is shown at the whole sheet
    assert located["PlantModel1"].how == "own"
    assert located["PlantModel1"].box == drawing.sheet.box
    assert node.tag == "PipingNode"
    assert located["Nozzle1"].tag == "ProcessNozzle"


def test_an_element_named_only_by_a_label_text_is_located_by_it(tmp_path: Path) -> None:
    drawing = read(
        tmp_path,
        model(static(text("N1", 10, 10, template=template(attribute("Nozzle1", "SubTagName"))))),
    )
    nozzle = next(e for e in drawing.elements if e.element_id == "Nozzle1")
    assert nozzle.how == "label"
    node = next(e for e in drawing.elements if e.element_id == "PipingNode1")
    assert node.how == "parent"


def test_a_diagram_with_an_id_is_located_at_the_whole_sheet(tmp_path: Path) -> None:
    xml = model().replace(
        '<Object type="Core/Diagram.Diagram">', '<Object id="Diagram1" type="Core/Diagram.Diagram">'
    )
    drawing = read(tmp_path, xml)
    diagram = drawing.elements[0]
    assert (diagram.element_id, diagram.tag, diagram.how) == ("Diagram1", "Diagram", "own")
    assert diagram.box == drawing.sheet.box


# ------------------------------------------------------------------------- the fixture file


def test_the_graphics_fixture_is_valid_dexpi_xml() -> None:
    schema = etree.XMLSchema(etree.parse(str(XSD)))
    assert schema.validate(etree.parse(str(SMALL_PID)))


def test_the_graphics_fixture_is_drawn_whole() -> None:
    drawing = read_drawing(etree.parse(str(SMALL_PID)))
    assert dict(drawing.not_drawn) == {HATCH: 1, reader.TEMPLATE_FILLED: 1}
    assert sorted(drawing.catalogue) == ["EmptyShape", "NozzleShape", "TankShape", "ValveShape"]
    located = {e.element_id: e.how for e in drawing.elements}
    assert located == {
        "PlantModel1": "own",
        "PipingNetworkSystem1": "label",
        "PipingNetworkSegment1": "own",
        "Pipe1": "own",
        "GlobeValve1": "own",
        "PipingNode2": "own",
        "PipingNode3": "own",
        "Tank1": "own",
        "Nozzle1": "own",
        "PipingNode1": "own",
    }
    texts = [p.text for p in primitives(drawing) if p.kind == "text"]
    assert texts == ["Synthetic P&ID", "T1", "MNb L-1", "V1"]


def test_the_graphics_are_read_with_the_import_prefixes_of_the_file() -> None:
    """Core and Plant imported as ``C`` and ``P`` give the drawing of the standard prefixes
    (G-15), not an empty sheet with the notice that the file has no Diagram."""
    source = SMALL_PID.read_text(encoding="utf-8")
    renamed = source
    for name, prefix in (("Core", "C"), ("Plant", "P")):
        renamed = (
            renamed.replace(f'prefix="{name}"', f'prefix="{prefix}"')
            .replace(f'type="{name}/', f'type="{prefix}/')
            .replace(f'data="{name}/', f'data="{prefix}/')
        )
    assert 'type="Core/' not in renamed
    assert 'type="C/Diagram.Diagram"' in renamed
    drawing = read_drawing(etree.ElementTree(etree.fromstring(renamed.encode("utf-8"))))
    assert drawing.has_graphics
    assert drawing == read_drawing(etree.parse(str(SMALL_PID)))


def test_malformed_values_are_counted_or_defaulted_never_guessed(tmp_path: Path) -> None:
    no_number = (
        '<Object type="Core/Diagram.PolyLine"><Data property="Points">'
        f"{point_value(0, 0)}"
        '<AggregatedDataValue type="Core/Diagram.Point"><Data property="X"><Double>x</Double>'
        '</Data><Data property="Y"><Double>1</Double></Data></AggregatedDataValue>'
        f"{point_value(5, 5)}</Data></Object>"
    )
    half_colour = (
        '<Object type="Core/Diagram.Text"><Data property="Color">'
        '<AggregatedDataValue type="Core/Diagram.Color"><Data property="R"><Integer>9</Integer>'
        '</Data></AggregatedDataValue></Data><Data property="Position">'
        f'{point_value(1, 1)}</Data><Data property="Text"><String>t</String></Data></Object>'
    )
    drawing = read(
        tmp_path,
        model(
            static(
                no_number,
                half_colour,
                obj("Core/Diagram.Ellipse"),
                obj("Core/Diagram.Text"),
                obj("Core/Diagram.ShapeUsage"),
                text(
                    "", 0, 0, template=template(obj("Core/Diagram.LiteralText"), obj("Core/Note"))
                ),
            )
        ),
    )
    line, label = primitives(drawing)
    assert line.points == ((0, 50), (5, 45))  # the point without a number is left out, counted
    assert line.style.colour == "#000000"  # no Stroke: the default style
    assert label.style.colour == "#000000"  # a colour without G and B: the default
    assert label.justification == "LeftBottom"
    assert counts(drawing) == {
        "Ellipse without a Center (skipped)": 1,
        "Text without a Position (skipped)": 1,
        "ShapeUsage without a Position (skipped)": 1,
        reader.TEMPLATE_UNRESOLVED: 1,
        reader.BAD_POINT: 1,
    }
