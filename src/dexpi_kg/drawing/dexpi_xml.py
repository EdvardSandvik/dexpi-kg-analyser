"""The DEXPI XML graphics reader: the Diagram of a DEXPI 2.0 file into a :class:`DrawingModel`.

A second pass over the parsed tree, separate from the plant model reader, as the Proteus graphics
reader is (architecture decision record 0012, decision 5, and its amendment of 2026-12-20, which
lists the assumptions G-01 to G-15). It gives the same drawing model, so the SVG writer, the
drawing page and the side-by-side view are unchanged. The rules (specification 2.0.1, section
3.1.4, Core Diagram package):

- G-01: 2.0 has the y axis down and angles clockwise; the drawing model has the Proteus
  convention (y up, angles anti-clockwise). A sheet point ``(x, y)`` becomes
  ``(x, MinY + MaxY - y)``, a point in a ``Shape`` becomes ``(x, -y)`` and every angle ``a``
  becomes ``-a`` (mod 360). The SVG writer flips back, so the SVG shows the 2.0 coordinates.
- G-02: a ``ShapeUsage`` places its ``Shape`` by mirror (``IsMirrored``, about the shape's
  vertical axis), scale (``ScaleX``, ``ScaleY``), rotation and translation to ``Position``, in
  this order, as a Proteus symbol is placed (research note ``docs/research/proteus-graphics.md``
  section 2.4); the specification gives no order.
- G-03: each primitive belongs to the object that the nearest enclosing ``RepresentationGroup``
  ``Represents``; the ``Diagram``'s own groups (border, title block, free texts) are sheet
  content without an owner, as the content of a Proteus ``Drawing`` is.
- G-04: the owner is the ``id`` of the represented object: the plant reader keys the object by
  that ``id`` (decision record 0003, R-11) and records it as the source element identifier, so a
  finding's element is highlighted exactly as for a Proteus file.
- G-05: primitives in a ``Label`` group (and its Plant subclasses) are label primitives; the
  objects that a ``TextTemplate`` names through ``AttributeRepresentation.Object`` are the
  objects a text refers to (the counterpart of ``ObjectAttributesReference``).
- G-06: a ``Text`` is drawn with its ``Text`` value (mandatory in 2.0.1, formatted by the
  exporting tool); the template is resolved from the named object's ``Data`` only to fill an
  empty ``Text``.
- G-07: a ``ConnectorLine`` runs from its ``Source`` node position through its ``InnerPoints`` to
  its ``Target`` node position; an end that names no node position is left out (counted).
- G-08: a node position with a reference (``PipingNodePosition.Node``) locates the object it
  references, as a Proteus ``Node`` position locates the node.
- G-09: an ``EllipseArc``'s angles are on the unit circle; they become angles on the ellipse.

- G-15: a type is read with the file's own ``Import`` prefixes, as the plant reader reads it
  (decision record 0003, R-17b): ``C/Diagram.Diagram`` is the Core class when ``C`` names Core.

The record lists G-10 to G-14 (styles, the located elements, classes, the sheet, the counts).
Everything that cannot be drawn is counted as not drawn, by reason, never guessed (record 0012,
decision 6).
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from functools import cache

from lxml import etree

from dexpi_kg.drawing.geometry import placed_box, primitive_box
from dexpi_kg.drawing.model import (
    Box,
    DrawingModel,
    Item,
    Point,
    Primitive,
    Style,
    Transform,
)
from dexpi_kg.drawing.reader import (
    EMPTY_SYMBOL,
    HATCH,
    LINE_BREAK,
    LITERAL_BREAK,
    LocatedElement,
    local_name,
    locate,
    sheet_of,
)
from dexpi_kg.readers.dexpi_xml.classes import ClassModel, load_class_model
from dexpi_kg.readers.dexpi_xml.imports import instance_prefixes, qualify_type

DIAGRAM = "Core/Diagram.Diagram"
REPRESENTATION_GROUP = "Core/Diagram.RepresentationGroup"
TYPE_GROUP = "Core/Diagram.RepresentationTypeGroup"
LABEL = "Core/Diagram.Label"
NODE_POSITION = "Core/Diagram.NodePosition"
SHAPE_USAGE = "Core/Diagram.ShapeUsage"
SHAPE_CATALOGUE = "Core/Diagram.ShapeCatalogue"
SHAPE = "Core/Diagram.Shape"
POLYLINE = "Core/Diagram.PolyLine"
POLYGON = "Core/Diagram.Polygon"
ELLIPSE = "Core/Diagram.Ellipse"
ELLIPSE_ARC = "Core/Diagram.EllipseArc"
TEXT = "Core/Diagram.Text"
CONNECTOR_LINE = "Core/Diagram.ConnectorLine"
LITERAL_TEXT = "Core/Diagram.LiteralText"
TEXT_TEMPLATE = "Core/Diagram.TextTemplate"
ATTRIBUTE_REPRESENTATION = "Core/Diagram.AttributeRepresentation"
#: The primitive classes, in the order they are tested.
PRIMITIVES = (POLYLINE, POLYGON, ELLIPSE, ELLIPSE_ARC, TEXT, CONNECTOR_LINE)
#: The classes a graphics object is classified by (the nearest one wins, in this order).
KINDS = (
    DIAGRAM,
    REPRESENTATION_GROUP,
    TYPE_GROUP,
    NODE_POSITION,
    SHAPE_USAGE,
    *PRIMITIVES,
)
#: The tag of the diagram among the located elements (it is located at the whole sheet).
DIAGRAM_TAG = "Diagram"

# Reasons for the not-drawn counts (the page lists them as written here).
FEW_POINTS = "{kind} with fewer than {least} points (skipped)"
MISSING_SHAPE = "ShapeUsage whose Shape is not in a shape catalogue (drawn as a cross)"
NO_POSITION = "{kind} without a Position (skipped)"
NO_CENTRE = "{kind} without a Center (skipped)"
BAD_POINT = "Point without an X and a Y number (left out of its line)"
CONNECTOR_END = "ConnectorLine end that names no node position (that end left out)"
UNKNOWN_CLASS = "{kind} in the diagram, not a drawable class (not drawn)"
NOT_IN_SHAPE = "{kind} inside a Shape (not drawn)"
NO_REPRESENTED = (
    "RepresentationGroup whose Represents names no object with an id (its primitives belong to "
    "the enclosing group)"
)
TEMPLATE_UNRESOLVED = (
    "Text with an empty Text value whose TextTemplate cannot be resolved from the model (skipped)"
)
TEMPLATE_FILLED = (
    "Text with an empty Text value, drawn from its TextTemplate (stored values, unit literal names)"
)
EMPTY_TEXT = "Text with an empty Text value and no TextTemplate (skipped)"
SECOND_DIAGRAM = "Diagram after the first one (not drawn)"


@cache
def _classes() -> ClassModel:
    return load_class_model()


@cache
def kind_of(type_name: str) -> str:
    """The nearest of :data:`KINDS` that ``type_name`` is, or ``""``."""
    model = _classes()
    for kind in KINDS:
        if model.is_a(type_name, kind):
            return kind
    return ""


@cache
def is_label(type_name: str) -> bool:
    """Whether a group class is ``Core/Diagram.Label`` or one of its subclasses."""
    return _classes().is_a(type_name, LABEL)


def simple_class(type_name: str) -> str:
    """``Plant/Equipment.CentrifugalPump`` -> ``CentrifugalPump``."""
    return type_name.rsplit("/", 1)[-1].rsplit(".", 1)[-1]


# ----------------------------------------------------------------------------- reading values


def _type_of(element: etree._Element, prefixes: Mapping[str, str]) -> str:
    return qualify_type(element.get("type") or "", prefixes)


def _objects(element: etree._Element) -> list[etree._Element]:
    """The ``Object`` elements in the ``Components`` children of an element, in document order."""
    found: list[etree._Element] = []
    for components in element:
        if local_name(components) != "Components":
            continue
        found.extend(o for o in components if local_name(o) == "Object")
    return found


def _data(element: etree._Element, name: str) -> etree._Element | None:
    for candidate in element:
        if local_name(candidate) == "Data" and candidate.get("property") == name:
            return candidate
    return None


def _values(data: etree._Element | None) -> list[etree._Element]:
    if data is None:
        return []
    return [value for value in data if local_name(value)]


def _number(element: etree._Element, name: str, default: float | None = 0.0) -> float | None:
    """A finite number of a ``Data`` child, or ``default``."""
    values = _values(_data(element, name))
    if not values or values[0].text is None:
        return default
    try:
        value = float(values[0].text.strip())
    except ValueError:
        return default
    return value if math.isfinite(value) else default


def _number_or(element: etree._Element, name: str, default: float) -> float:
    value = _number(element, name, default)
    return default if value is None else value


def _string(element: etree._Element, name: str) -> str | None:
    values = _values(_data(element, name))
    if not values:
        return None
    return values[0].text or ""


def _literal(element: etree._Element, name: str) -> str:
    """The literal name of a ``DataReference`` (``Core/Diagram.DashStyle.Dash`` -> ``Dash``)."""
    for value in _values(_data(element, name)):
        reference = value.get("data")
        if local_name(value) == "DataReference" and reference:
            return reference.rsplit(".", 1)[-1]
    return ""


def _boolean(element: etree._Element, name: str) -> bool:
    values = _values(_data(element, name))
    return bool(values) and (values[0].text or "").strip().lower() in ("true", "1")


def _point_of(value: etree._Element) -> Point | None:
    if local_name(value) != "AggregatedDataValue":
        return None
    x, y = _number(value, "X", None), _number(value, "Y", None)
    if x is None or y is None:
        return None
    return (x, y)


def _point(element: etree._Element, name: str) -> Point | None:
    values = _values(_data(element, name))
    return _point_of(values[0]) if values else None


def _colour_of(value: etree._Element | None, default: str) -> str:
    """``#rrggbb`` from a ``Color`` (``R``, ``G``, ``B`` in [0, 255])."""
    if value is None or local_name(value) != "AggregatedDataValue":
        return default
    parts = []
    for name in ("R", "G", "B"):
        channel = _number(value, name, None)
        if channel is None:
            return default
        parts.append(round(min(255.0, max(0.0, channel))))
    return "#{:02x}{:02x}{:02x}".format(*parts)


def _colour(element: etree._Element, name: str, default: str = "#000000") -> str:
    values = _values(_data(element, name))
    return _colour_of(values[0] if values else None, default)


def _references(element: etree._Element, name: str) -> list[str]:
    """The ids a ``References`` child with this property names, in order (``#`` removed)."""
    found: list[str] = []
    for reference in element:
        if local_name(reference) != "References" or reference.get("property") != name:
            continue
        for token in (reference.get("objects") or "").split():
            if token.startswith("#") and len(token) > 1:
                found.append(token[1:])
    return found


def _all_references(element: etree._Element) -> list[str]:
    found: list[str] = []
    for reference in element:
        if local_name(reference) != "References":
            continue
        for token in (reference.get("objects") or "").split():
            target = token[1:] if token.startswith("#") else ""
            if target and target not in found:
                found.append(target)
    return found


# ----------------------------------------------------------------------------- the pass


@dataclass(slots=True)
class _Pass:
    """The state of one pass over a DEXPI XML tree."""

    by_id: dict[str, etree._Element]
    flip: float  # MinY + MaxY: a sheet y becomes flip - y (G-01)
    prefixes: Mapping[str, str]  # the file's Import prefixes -> the model names (G-15)
    not_drawn: Counter[str] = field(default_factory=Counter)
    shapes: dict[str, tuple[Primitive, ...]] = field(default_factory=dict)
    node_positions: dict[str, Point] = field(default_factory=dict)
    node_locations: dict[str, Point] = field(default_factory=dict)
    items: list[Item] = field(default_factory=list)

    def skip(self, reason: str) -> None:
        self.not_drawn[reason] += 1

    def type_of(self, element: etree._Element) -> str:
        """The class name of an object in the reader's terms (G-15), or ``""``."""
        return _type_of(element, self.prefixes)

    def sheet_point(self, point: Point) -> Point:
        return (point[0], self.flip - point[1])

    # ----------------------------------------------------------------- primitives

    def stroke(self, element: etree._Element) -> Style:
        values = _values(_data(element, "Stroke"))
        stroke = values[0] if values else None
        if stroke is None or local_name(stroke) != "AggregatedDataValue":
            return Style()
        width = _number(stroke, "Width", None)
        dash = _literal(stroke, "DashStyle")
        return Style(
            colour=_colour(stroke, "Color"),
            weight=width if width is not None and width > 0 else None,
            line_type="0" if dash in ("", "Solid") else dash,
        )

    def points(self, element: etree._Element, name: str) -> list[Point]:
        """The points of a data property; a point without two numbers is left out (counted)."""
        values = _values(_data(element, name))
        found = [p for value in values if (p := _point_of(value)) is not None]
        for _missing in range(len(values) - len(found)):
            self.skip(BAD_POINT)
        return found

    def filled(self, element: etree._Element) -> str:
        fill = _literal(element, "FillStyle")
        if fill == "Hatch":
            self.skip(HATCH)
        return fill if fill in ("Solid", "Hatch") else ""

    def primitive(
        self, element: etree._Element, kind: str, local: bool
    ) -> tuple[Primitive | None, tuple[str, ...]]:
        """One primitive and the ids its text refers to; ``None`` (counted) when not drawable."""
        to_model: Callable[[Point], Point] = _local_point if local else self.sheet_point
        name = simple_class(kind)
        if kind in (POLYLINE, POLYGON, CONNECTOR_LINE):
            if kind == CONNECTOR_LINE:
                if local:
                    self.skip(NOT_IN_SHAPE.format(kind=name))
                    return None, ()
                points = self.connector_points(element)
            else:
                points = self.points(element, "Points")
            least = 3 if kind == POLYGON else 2
            if len(points) < least:
                self.skip(FEW_POINTS.format(kind=name, least=least))
                return None, ()
            model_points = tuple(to_model(p) for p in points)
            if kind == POLYGON:
                return Primitive(
                    "polygon",
                    self.stroke(element),
                    model_points,
                    filled=self.filled(element),
                    source=name,
                ), ()
            return Primitive("polyline", self.stroke(element), model_points, source=name), ()
        if kind in (ELLIPSE, ELLIPSE_ARC):
            centre = _point(element, "Center")
            if centre is None:
                self.skip(NO_CENTRE.format(kind=name))
                return None, ()
            rx = abs(_number_or(element, "HorizontalSemiAxis", 0.0))
            ry = abs(_number_or(element, "VerticalSemiAxis", 0.0))
            rotation = (-_number_or(element, "Rotation", 0.0)) % 360.0
            if kind == ELLIPSE:
                return Primitive(
                    "circle" if rx == ry else "ellipse",
                    self.stroke(element),
                    (to_model(centre),),
                    radius=rx,
                    radius2=ry,
                    rotation=0.0 if rx == ry else rotation,
                    filled=self.filled(element),
                    source=name,
                ), ()
            # the arc runs clockwise (y down) from StartAngle to EndAngle, both measured on the
            # unit circle; in the model it runs anti-clockwise from -EndAngle to -StartAngle, as
            # angles on the ellipse (specification 2.0.1, EllipseArc)
            start = _ellipse_angle(-_number_or(element, "EndAngle", 0.0), rx, ry)
            end = _ellipse_angle(-_number_or(element, "StartAngle", 0.0), rx, ry)
            return Primitive(
                "arc",
                self.stroke(element),
                (to_model(centre),),
                radius=rx,
                radius2=ry,
                rotation=rotation,
                start=start,
                end=end,
                source=name,
            ), ()
        # Text
        return self.text(element, to_model)

    def text(
        self, element: etree._Element, to_model: Callable[[Point], Point]
    ) -> tuple[Primitive | None, tuple[str, ...]]:
        position = _point(element, "Position")
        if position is None:
            self.skip(NO_POSITION.format(kind="Text"))
            return None, ()
        string = _string(element, "Text") or ""
        template, refers = self.template(element, resolve=not string)
        if not string:
            if template:
                self.skip(TEMPLATE_FILLED)
                string = template
            else:
                if template == "" or not self.templates(element):
                    self.skip(EMPTY_TEXT)
                return None, refers
        if "\n" in string or "\r" in string:
            self.skip(LINE_BREAK)
            string = " ".join(string.split())
        if "\\n" in string:
            self.skip(LITERAL_BREAK)
        anchor = to_model(position)
        return Primitive(
            "text",
            Style(colour=_colour(element, "Color")),
            (anchor,),
            rotation=(-_number_or(element, "Rotation", 0.0)) % 360.0,
            text=string,
            height=abs(_number_or(element, "Size", 0.0)),
            justification=_literal(element, "Alignment") or "LeftBottom",
            source="Text",
        ), refers

    def templates(self, element: etree._Element) -> list[etree._Element]:
        """The ``TextTemplate`` objects of a ``Text``."""
        return [o for o in _objects(element) if _classes().is_a(self.type_of(o), TEXT_TEMPLATE)]

    def template(
        self, element: etree._Element, *, resolve: bool
    ) -> tuple[str | None, tuple[str, ...]]:
        """The ids the attribute representations of a ``TextTemplate`` name, in order, once each,
        and, with ``resolve``, the text the template gives (``None`` when there is no template or
        a part cannot be resolved, counted). The Text value is drawn when it has one (G-06): it is
        the text the exporting tool formatted (``100 °C``), where the template gives the stored
        value and the unit literal (``100.0 DegreeCelsius``)."""
        templates = self.templates(element)
        if not templates:
            return None, ()
        parts: list[str] = []
        refers: list[str] = []
        resolved = True
        for fragment in _objects(templates[0]):
            kind = self.type_of(fragment)
            if _classes().is_a(kind, LITERAL_TEXT):
                parts.append(_string(fragment, "Text") or "")
            elif _classes().is_a(kind, ATTRIBUTE_REPRESENTATION):
                targets = _references(fragment, "Object")
                for target in targets:
                    if target not in refers:
                        refers.append(target)
                value = self.attribute(fragment, targets)
                if value is None:
                    resolved = False
                else:
                    parts.append(value)
            else:
                resolved = False
        if not resolve:
            return None, tuple(refers)
        if not resolved:
            self.skip(TEMPLATE_UNRESOLVED)
            return None, tuple(refers)
        return "".join(parts), tuple(refers)

    def attribute(self, fragment: etree._Element, targets: list[str]) -> str | None:
        """The text of one ``AttributeRepresentation``: the value, units or both of the named
        ``Data`` of the object it names; ``None`` when the object or the data is missing."""
        name = _string(fragment, "AttributeName")
        if not name or not targets or targets[0] not in self.by_id:
            return None
        data = _data(self.by_id[targets[0]], name)
        if data is None:
            return None
        value, units = _data_text(data)
        shown = _literal(fragment, "Type") or "Value"
        if shown == "Units":
            return units
        if shown == "ValueAndUnits":
            return f"{value} {units}".strip()
        return value

    def connector_points(self, element: etree._Element) -> list[Point]:
        points: list[Point] = []
        for end, inner in (("Source", False), ("", True), ("Target", False)):
            if inner:
                points.extend(self.points(element, "InnerPoints"))
                continue
            names = _references(element, end)
            if not names:
                continue
            found = self.node_positions.get(names[0])
            if found is None:
                self.skip(CONNECTOR_END)
            else:
                points.append(found)
        return points

    # ----------------------------------------------------------------- catalogue

    def read_shapes(self, catalogue: etree._Element) -> None:
        for shape in _objects(catalogue):
            shape_id = shape.get("id")
            if not shape_id or not _classes().is_a(self.type_of(shape), SHAPE):
                continue
            if shape_id in self.shapes:
                continue
            primitives: list[Primitive] = []
            for element in _objects(shape):
                kind = kind_of(self.type_of(element))
                if kind not in PRIMITIVES:
                    self.skip(NOT_IN_SHAPE.format(kind=simple_class(element.get("type") or "")))
                    continue
                primitive, _refers = self.primitive(element, kind, local=True)
                if primitive is not None:
                    primitives.append(primitive)
            self.shapes[shape_id] = tuple(primitives)

    # ----------------------------------------------------------------- the diagram

    def collect_node_positions(self, diagram: etree._Element) -> None:
        for element in diagram.iter():
            if local_name(element) != "Object":
                continue
            if kind_of(self.type_of(element)) != NODE_POSITION:
                continue
            position = _point(element, "Position")
            if position is None:
                continue
            node_id = element.get("id")
            if node_id:
                self.node_positions.setdefault(node_id, position)
            for target in _all_references(element):
                self.node_locations.setdefault(target, self.sheet_point(position))

    def group(self, element: etree._Element, owner: str, top: bool) -> None:
        """A ``RepresentationGroup`` (or the ``Diagram``, ``top``) and everything inside it."""
        if not top:
            represented = _references(element, "Represents")
            if represented and represented[0] in self.by_id:
                owner = represented[0]
            else:
                self.skip(NO_REPRESENTED)
        for below in _objects(element):
            kind = kind_of(self.type_of(below))
            if kind == REPRESENTATION_GROUP:
                self.group(below, owner, top=False)
            elif kind == TYPE_GROUP:
                self.type_group(below, owner)
            elif kind == NODE_POSITION:
                continue  # read by collect_node_positions
            else:
                self.skip(UNKNOWN_CLASS.format(kind=simple_class(below.get("type") or "Object")))

    def type_group(self, element: etree._Element, owner: str) -> None:
        label = is_label(self.type_of(element))
        for below in _objects(element):
            kind = kind_of(self.type_of(below))
            if kind == SHAPE_USAGE:
                self.shape_usage(below, owner, label)
            elif kind in PRIMITIVES:
                primitive, refers = self.primitive(below, kind, local=False)
                if primitive is not None:
                    self.items.append(
                        Item(
                            owner,
                            "",
                            primitive_box(primitive),
                            primitive=primitive,
                            is_label=label,
                            refers=refers,
                        )
                    )
            else:
                self.skip(UNKNOWN_CLASS.format(kind=simple_class(below.get("type") or "Object")))

    def shape_usage(self, element: etree._Element, owner: str, label: bool) -> None:
        position = _point(element, "Position")
        if position is None:
            self.skip(NO_POSITION.format(kind="ShapeUsage"))
            return
        placement = Transform(
            location=self.sheet_point(position),
            angle=(-_number_or(element, "Rotation", 0.0)) % 360.0,
            scale_x=_number_or(element, "ScaleX", 1.0),
            scale_y=_number_or(element, "ScaleY", 1.0),
            mirrored=_boolean(element, "IsMirrored"),
        )
        names = _references(element, "Shape")
        shape_id = names[0] if names else ""
        symbol = self.shapes.get(shape_id)
        if symbol is None:
            self.skip(MISSING_SHAPE)
            self.items.append(
                Item(
                    owner,
                    "",
                    Box(*placement.location, *placement.location),
                    placement=placement,
                    symbol=shape_id,
                    missing=True,
                    is_label=label,
                )
            )
            return
        drawn = placed_box(symbol, placement)
        if drawn is None:
            self.skip(EMPTY_SYMBOL)
            drawn = Box(*placement.location, *placement.location)
        self.items.append(
            Item(owner, "", drawn, placement=placement, symbol=shape_id, is_label=label)
        )


def _local_point(point: Point) -> Point:
    """A point of a ``Shape`` in symbol coordinates (y up, G-01)."""
    return (point[0], -point[1])


def _ellipse_angle(unit_angle: float, rx: float, ry: float) -> float:
    """An angle on the unit circle as the angle on the ellipse (specification 2.0.1, EllipseArc:
    ``atan2(ry sin t, rx cos t) mod 360``), in degrees."""
    t = math.radians(unit_angle)
    if rx == ry:
        return unit_angle % 360.0
    return math.degrees(math.atan2(ry * math.sin(t), rx * math.cos(t))) % 360.0


def _data_text(data: etree._Element) -> tuple[str, str]:
    """The value and the units of a ``Data`` element as text."""
    values = _values(data)
    if not values:
        return "", ""
    value = values[0]
    tag = local_name(value)
    if tag == "DataReference":
        return (value.get("data") or "").rsplit(".", 1)[-1], ""
    if tag == "AggregatedDataValue":
        kind = value.get("type") or ""
        if kind.endswith("PhysicalQuantity"):
            inner = _data(value, "Value")
            number, _ = _data_text(inner) if inner is not None else ("", "")
            return number, _literal(value, "Unit")
        if kind.endswith("MultiLanguageString"):
            for single in _values(_data(value, "SingleLanguageStrings")):
                text = _string(single, "Value")
                if text is not None:
                    return text, ""
        return "", ""
    if tag == "Undefined":
        return "", ""
    return value.text or "", ""


def _elements(root: etree._Element, skipped: set[etree._Element]) -> list[LocatedElement]:
    """Every object with an id outside the diagram and the shape catalogues, in document order,
    with the nearest ancestor with an id, the ids it references and its node position.

    The conceptual model itself (``PlantModel``) is no parent: its box is the whole content, and
    the Proteus root ``PlantModel`` has no ``ID`` either, so a top-level object without geometry
    borrows from the objects it references, as in a Proteus file (G-11)."""
    found: list[LocatedElement] = []

    def visit(element: etree._Element, parent: str) -> None:
        for below in element:
            if not local_name(below) or below in skipped:
                continue
            if local_name(below) != "Object":
                visit(below, parent)
                continue
            element_id = below.get("id") or ""
            here = parent
            if element_id:
                found.append(
                    LocatedElement(
                        element_id,
                        simple_class(below.get("type") or "Object"),
                        parent,
                        tuple(_all_references(below)),
                    )
                )
                container = below.getparent()
                is_model = container is not None and container.get("property") == "ConceptualModel"
                here = parent if is_model else element_id
            visit(below, here)

    visit(root, "")
    return found


def read_dexpi_xml_drawing(root: etree._Element) -> DrawingModel:
    """The drawing model of a parsed DEXPI XML tree (root ``Model``)."""
    prefixes = instance_prefixes(root)
    by_id: dict[str, etree._Element] = {}
    diagrams: list[etree._Element] = []
    catalogues: list[etree._Element] = []
    for element in root.iter():
        if local_name(element) != "Object":
            continue
        element_id = element.get("id")
        if element_id:
            by_id.setdefault(element_id, element)
        kind = _type_of(element, prefixes)
        if _classes().is_a(kind, DIAGRAM):
            diagrams.append(element)
        elif _classes().is_a(kind, SHAPE_CATALOGUE):
            catalogues.append(element)
    diagram = diagrams[0] if diagrams else None
    extent = _extent(diagram) if diagram is not None else None
    flip = (extent.min_y + extent.max_y) if extent is not None else 0.0
    reading = _Pass(by_id, flip, prefixes)
    for catalogue in catalogues:
        reading.read_shapes(catalogue)
    for _extra in diagrams[1:]:
        reading.skip(SECOND_DIAGRAM)
    skipped = set(diagrams) | set(catalogues)
    elements = _elements(root, skipped)
    if diagram is not None:
        reading.collect_node_positions(diagram)
        reading.group(diagram, "", top=True)
        diagram_id = diagram.get("id")
        if diagram_id:
            elements.insert(0, LocatedElement(diagram_id, DIAGRAM_TAG, "", ()))
    elements = [
        LocatedElement(
            e.element_id, e.tag, e.parent, e.associations, reading.node_locations.get(e.element_id)
        )
        for e in elements
    ]
    background = _colour(diagram, "BackgroundColor", "#ffffff") if diagram is not None else ""
    sheet = sheet_of(extent, background or "#ffffff", reading.items)
    return DrawingModel(
        has_graphics=diagram is not None,
        sheet=sheet,
        items=tuple(reading.items),
        catalogue=reading.shapes,
        elements=locate(
            elements,
            reading.items,
            sheet,
            sheet_tags=frozenset({DIAGRAM_TAG}),
            # G-03: the diagram represents the whole model, which is shown at the whole sheet
            sheet_ids=frozenset(_references(diagram, "Represents") if diagram is not None else ()),
        ),
        not_drawn=tuple(sorted(reading.not_drawn.items())),
        drawing_name=(_string(diagram, "Name") or "") if diagram is not None else "",
        source_format="dexpiXml",
    )


def _extent(diagram: etree._Element) -> Box | None:
    values = [_number(diagram, name, None) for name in ("MinX", "MinY", "MaxX", "MaxY")]
    if any(v is None for v in values):
        return None
    min_x, min_y, max_x, max_y = (float(v) for v in values if v is not None)
    box = Box(min_x, min_y, max_x, max_y)
    return box if box.width > 0 and box.height > 0 else None
