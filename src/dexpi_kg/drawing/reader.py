"""The graphics reader: Proteus graphics of a parsed tree into a :class:`DrawingModel`.

A second pass over the XML tree, separate from the plant model reader (architecture decision
record 0012, decision 5); it changes no model, knowledge graph or finding. The rules follow the
research note ``docs/research/proteus-graphics.md``:

- section 2.1: the declared unit is ignored, the file's own numbers are used;
- section 2.2: the sheet comes from ``Drawing/Extent``, else from the content;
- section 2.4: a symbol is placed by mirror (``Axis Z < 0``), ``Scale`` (default 1), rotation to
  ``Reference`` and translation to ``Location``; ``ComponentName`` is looked up by name only;
- section 2.5: only primitives inside the ``ShapeCatalogue`` are relative; every other primitive
  is absolute, and a child ``Position`` is never composed with its parent's;
- section 3 and record 0012 decision 7: each primitive belongs to the nearest plant item with an
  ``ID`` outside the catalogue; elements without geometry borrow a location.

Constructs without a public sample (``BsplineCurve``, ``CompositeCurve``, surfaces, multi-line
``String`` children) are counted as not drawn, never guessed (section 7, item 10).
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

from dexpi_kg.drawing.geometry import placed_box, primitive_box
from dexpi_kg.drawing.model import (
    Box,
    DrawingModel,
    Item,
    Located,
    Point,
    Primitive,
    Sheet,
    Style,
    Transform,
)
from dexpi_kg.readers.proteus.graphics import ANNOTATION_ELEMENTS, SURFACE_ELEMENTS
from dexpi_kg.readers.xmlsafe import classify_error, parse_document

#: The serialisations whose graphics are read (``file_format`` of the document provenance).
DRAWN_FORMATS = frozenset({"proteusXml", "dexpiXml"})
#: Primitive elements the reader draws.
LINE_TAGS = frozenset({"PolyLine", "Line", "CenterLine"})
DRAWN_TAGS = LINE_TAGS | {"Shape", "Circle", "Ellipse", "TrimmedCurve", "Text"}
#: Primitive elements without a public sample: counted, not drawn (research note section 1.1).
UNSUPPORTED_TAGS = frozenset({"BsplineCurve", "CompositeCurve"}) | (
    SURFACE_ELEMENTS - {"OuterBoundary", "InnerBoundary"}
)
#: Annotation items: they never own a primitive (``Note`` is the Proteus 4.2 addition).
ANNOTATION_TAGS = ANNOTATION_ELEMENTS | {"Note"}
#: Elements with an ``ID`` that are not plant items owning primitives.
NOT_OWNERS = ANNOTATION_TAGS | {"Node", "Drawing"}
#: The sheet used when nothing gives one: A3 landscape in millimetres (practice).
DEFAULT_SHEET = Box(0.0, 0.0, 420.0, 297.0)
#: Minimum size of a located box, as a share of the larger side of the sheet (practice).
MIN_BOX_SHARE = 0.01

# Reasons for the not-drawn counts (the page lists them as written here).
NO_POINTS = "{tag} with fewer than two points (skipped)"
MISSING_SYMBOL = "ComponentName without a catalogue entry (drawn as a cross)"
SELF_DRAWN = "symbol name not in the shape catalogue; the element's own lines and texts are drawn"
NO_CURVE = "TrimmedCurve without a Circle or Ellipse (skipped)"
MULTI_LINE = "Text with String children, multi-line text (not drawn)"
LINE_BREAK = "Text with a line break (drawn on one line)"
LITERAL_BREAK = "texts with a literal \\n instead of a line break (drawn as written)"
EMPTY_SYMBOL = (
    "symbol in the shape catalogue has no geometry (elements not drawn; a small box at the "
    "position shows them in focus)"
)
NO_STRING = "Text without a String (skipped)"
SLANT = "Text SlantAngle (slant not applied)"
HATCH = "Hatch fill (drawn as a light tint)"
UNSUPPORTED = "{tag} (no public sample, not drawn)"


def local_name(element: etree._Element) -> str:
    """The local name of an element, or ``""`` for a comment or processing instruction."""
    tag = element.tag
    if not isinstance(tag, str):
        return ""
    return etree.QName(tag).localname


def number(element: etree._Element | None, name: str, default: float = 0.0) -> float:
    """A finite floating-point attribute, or ``default`` when it is absent or not a number."""
    if element is None:
        return default
    text = element.get(name)
    if text is None:
        return default
    try:
        value = float(text)
    except ValueError:
        return default
    return value if math.isfinite(value) else default


def child(element: etree._Element, name: str) -> etree._Element | None:
    """The first child element with this local name."""
    for candidate in element:
        if local_name(candidate) == name:
            return candidate
    return None


def children(element: etree._Element, name: str) -> list[etree._Element]:
    """Every child element with this local name, in document order."""
    return [candidate for candidate in element if local_name(candidate) == name]


def colour(presentation: etree._Element | None, default: str = "#000000") -> str:
    """``#rrggbb`` from ``R``, ``G``, ``B`` in [0, 1] (research note section 2.3)."""
    if presentation is None or presentation.get("R") is None:
        return default
    parts = []
    for name in ("R", "G", "B"):
        value = min(1.0, max(0.0, number(presentation, name)))
        parts.append(round(255 * value))
    return "#{:02x}{:02x}{:02x}".format(*parts)


def style(element: etree._Element) -> Style:
    """The style of a primitive from its ``Presentation`` child."""
    presentation = child(element, "Presentation")
    if presentation is None:
        return Style()
    weight_text = presentation.get("LineWeight")
    weight: float | None = None
    if weight_text is not None:
        weight = number(presentation, "LineWeight", -1.0)
        if weight <= 0:
            weight = None
    return Style(
        colour=colour(presentation),
        weight=weight,
        line_type=(presentation.get("LineType") or "0").strip() or "0",
    )


@dataclass(frozen=True, slots=True)
class Position:
    """A ``Position``: location, angle of ``Reference`` (degrees) and whether ``Axis Z < 0``."""

    location: Point
    angle: float
    mirrored: bool


def position(element: etree._Element) -> Position | None:
    """The ``Position`` child of an element, or ``None``."""
    found = child(element, "Position")
    if found is None:
        return None
    location = child(found, "Location")
    axis = child(found, "Axis")
    reference = child(found, "Reference")
    rx, ry = number(reference, "X", 1.0), number(reference, "Y")
    angle = math.degrees(math.atan2(ry, rx)) if (rx or ry) else 0.0
    return Position(
        location=(number(location, "X"), number(location, "Y")),
        angle=angle % 360.0,
        mirrored=number(axis, "Z", 1.0) < 0,
    )


def coordinates(element: etree._Element) -> tuple[Point, ...]:
    """The ``Coordinate`` children as points."""
    return tuple(
        (number(point, "X"), number(point, "Y")) for point in children(element, "Coordinate")
    )


@dataclass(slots=True)
class _Reading:
    """Mutable state of one pass."""

    not_drawn: Counter[str] = field(default_factory=Counter)

    def skip(self, reason: str) -> None:
        self.not_drawn[reason] += 1


def read_primitive(element: etree._Element, reading: _Reading) -> Primitive | None:
    """One drawn primitive (``DRAWN_TAGS``), or ``None`` (counted) when it cannot be drawn."""
    tag = local_name(element)
    if tag in LINE_TAGS:
        points = coordinates(element)
        if len(points) < 2:
            reading.skip(NO_POINTS.format(tag=tag))
            return None
        return Primitive("polyline", style(element), points, source=tag)
    if tag == "Shape":
        points = coordinates(element)
        if len(points) < 2:
            reading.skip(NO_POINTS.format(tag=tag))
            return None
        return Primitive("polygon", style(element), points, filled=_filled(element, reading))
    if tag in ("Circle", "Ellipse"):
        return _curve(element, reading)
    if tag == "TrimmedCurve":
        curve = child(element, "Circle")
        if curve is None:
            curve = child(element, "Ellipse")
        if curve is None:
            reading.skip(NO_CURVE)
            return None
        base = _curve(curve, reading)
        return Primitive(
            "arc",
            base.style,
            base.points,
            radius=base.radius,
            radius2=base.radius2,
            rotation=base.rotation,
            start=number(element, "StartAngle"),
            end=number(element, "EndAngle"),
            filled=base.filled,
            source=tag,
        )
    if tag == "Text":
        return _text(element, reading)
    return None


def _filled(element: etree._Element, reading: _Reading) -> str:
    filled = element.get("Filled") or ""
    if filled == "Hatch":
        reading.skip(HATCH)
    return filled if filled in ("Solid", "Hatch") else ""


def _curve(element: etree._Element, reading: _Reading) -> Primitive:
    tag = local_name(element)
    placed = position(element)
    centre = placed.location if placed else (0.0, 0.0)
    angle = placed.angle if placed else 0.0
    if tag == "Circle":
        radius = abs(number(element, "Radius"))
        radius2 = radius
        kind = "circle"
    else:
        radius = abs(number(element, "PrimaryAxis"))
        radius2 = abs(number(element, "SecondaryAxis"))
        kind = "ellipse"
    return Primitive(
        kind,
        style(element),
        (centre,),
        radius=radius,
        radius2=radius2,
        rotation=angle,
        filled=_filled(element, reading),
        source=tag,
    )


def _text(element: etree._Element, reading: _Reading) -> Primitive | None:
    string = element.get("String")
    if string is None:
        reading.skip(MULTI_LINE if children(element, "String") else NO_STRING)
        return None
    if "\n" in string or "\r" in string:
        reading.skip(LINE_BREAK)
        string = " ".join(string.split())
    if "\\n" in string:
        # the two characters backslash and n: shown exactly as written (user decision 2026-10-20)
        reading.skip(LITERAL_BREAK)
    if number(element, "SlantAngle"):
        reading.skip(SLANT)
    placed = position(element)
    presentation = child(element, "Presentation")
    return Primitive(
        "text",
        Style(colour=colour(presentation)),
        (placed.location if placed else (0.0, 0.0),),
        rotation=number(element, "TextAngle") % 360.0,
        text=string,
        height=abs(number(element, "Height")),
        justification=element.get("Justification") or "LeftBottom",
        source="Text",
    )


def text_references(element: etree._Element) -> tuple[str, ...]:
    """The ``ItemID``s a text names through ``ObjectAttributesReference``, in order, once each."""
    found: list[str] = []
    for reference in element.iter():
        if local_name(reference) == "ObjectAttributesReference":
            item = reference.get("ItemID")
            if item and item not in found:
                found.append(item)
    return tuple(found)


def read_catalogue(root: etree._Element, reading: _Reading) -> dict[str, tuple[Primitive, ...]]:
    """The shape catalogue by ``ComponentName``.

    Every primitive below an entry is in the entry's own coordinates, nested ones included. The
    first entry with a given name wins (names are unique in practice, section 2.4).
    """
    catalogue: dict[str, tuple[Primitive, ...]] = {}
    for shapes in root.iter():
        if local_name(shapes) != "ShapeCatalogue":
            continue
        for entry in shapes:
            name = entry.get("ComponentName") if local_name(entry) else None
            if not name or name in catalogue:
                continue
            primitives: list[Primitive] = []
            _collect(entry, primitives, reading)
            catalogue[name] = tuple(primitives)
    return catalogue


def _collect(element: etree._Element, into: list[Primitive], reading: _Reading) -> None:
    for below in element:
        tag = local_name(below)
        if tag in DRAWN_TAGS:
            primitive = read_primitive(below, reading)
            if primitive is not None:
                into.append(primitive)
        elif tag in UNSUPPORTED_TAGS:
            reading.skip(UNSUPPORTED.format(tag=tag))
        elif tag:
            _collect(below, into, reading)


def has_own_primitives(element: etree._Element) -> bool:
    """Whether an element draws itself: a drawable primitive below it that is its own.

    A primitive is the element's own when it is reached without passing through another element
    with an ``ID`` or a ``ComponentName`` (those are drawn for themselves, such as the nozzles of an
    equipment or a nested label). A primitive that cannot be drawn (a ``Text`` without ``String``,
    a line with fewer than two points) does not count. Used so that an element whose
    ``ComponentName`` has no catalogue entry but which carries its own lines and texts (for
    example a ``Label``) is drawn by those, without the placeholder cross, and that an
    element whose catalogue entry has no geometry but which draws itself is neither counted as
    invisible nor given the small box. Rule DEXPI-CONF-037 uses this same test through
    ``RawXmlAccess.draws_itself``.
    """
    scratch = _Reading()
    for below in element:
        tag = local_name(below)
        if not tag or tag == "ShapeCatalogue":
            continue
        if tag in DRAWN_TAGS:
            if read_primitive(below, scratch) is not None:
                return True
        elif tag not in UNSUPPORTED_TAGS and tag != "Position":
            if below.get("ID") or below.get("ComponentName"):
                continue
            if has_own_primitives(below):
                return True
    return False


def placement_of(element: etree._Element) -> Transform | None:
    """The placement of an element with a ``ComponentName`` and a ``Position`` child."""
    placed = position(element)
    if placed is None:
        return None
    scale = child(element, "Scale")
    return Transform(
        location=placed.location,
        angle=placed.angle,
        scale_x=number(scale, "X", 1.0),
        scale_y=number(scale, "Y", 1.0),
        mirrored=placed.mirrored,
    )


@dataclass(slots=True)
class LocatedElement:
    """An element with an identifier (outside the catalogue), as a graphics reader met it."""

    element_id: str
    tag: str
    parent: str  # the ID of the nearest ancestor with an ID, or ""
    associations: tuple[str, ...]
    node_location: Point | None = None


@dataclass(slots=True)
class _Walk:
    """The walk over the tree outside the catalogue."""

    catalogue: dict[str, tuple[Primitive, ...]]
    reading: _Reading
    items: list[Item] = field(default_factory=list)
    elements: list[LocatedElement] = field(default_factory=list)
    positions: int = 0
    drawing: etree._Element | None = None

    def visit(
        self,
        element: etree._Element,
        owner: str,
        annotation: str,
        is_label: bool,
        parent: str,
    ) -> None:
        tag = local_name(element)
        if not tag or tag == "ShapeCatalogue":
            return
        if tag in DRAWN_TAGS:
            # the centre line of a segment may carry an ID of its own (it is then a pipe node of
            # its own): it is the owner of its drawing and is located
            line_id = element.get("ID") or ""
            parent_element = element.getparent()
            if (
                tag == "CenterLine"
                and line_id
                and parent_element is not None
                and local_name(parent_element) == "PipingNetworkSegment"
            ):
                owner = line_id
                self.elements.append(LocatedElement(line_id, tag, parent, (), None))
            primitive = read_primitive(element, self.reading)
            if child(element, "Position") is not None:
                self.positions += 1
            if primitive is not None:
                refers = text_references(element) if tag == "Text" else ()
                box = primitive_box(primitive)
                self.items.append(
                    Item(
                        owner,
                        annotation,
                        box,
                        primitive=primitive,
                        is_label=is_label,
                        refers=refers,
                    )
                )
            return
        if tag in UNSUPPORTED_TAGS:
            self.reading.skip(UNSUPPORTED.format(tag=tag))
            return
        if tag == "Position":
            self.positions += 1
            return
        if tag == "Drawing" and self.drawing is None:
            self.drawing = element
        element_id = element.get("ID") or ""
        if tag == "Label":
            is_label = True
        if tag in ANNOTATION_TAGS:
            annotation = element_id or annotation
        elif element_id and tag not in NOT_OWNERS:
            owner = element_id
        if element_id:
            placed = position(element) if tag == "Node" else None
            self.elements.append(
                LocatedElement(
                    element_id,
                    tag,
                    parent,
                    tuple(
                        target
                        for association in children(element, "Association")
                        if (target := association.get("ItemID"))
                    ),
                    placed.location if placed else None,
                )
            )
            parent = element_id
        name = element.get("ComponentName")
        if name:
            placement = placement_of(element)
            if placement is not None:
                symbol = self.catalogue.get(name)
                if symbol is None and has_own_primitives(element):
                    self.reading.skip(SELF_DRAWN)
                elif symbol is None:
                    self.reading.skip(MISSING_SYMBOL)
                    box = Box(*placement.location, *placement.location)
                    self.items.append(
                        Item(
                            owner,
                            annotation,
                            box,
                            placement=placement,
                            symbol=name,
                            missing=True,
                            is_label=is_label,
                        )
                    )
                else:
                    drawn = placed_box(symbol, placement)
                    # an entry without geometry while the element draws itself: its own
                    # primitives are drawn and locate it; no box and no count
                    if drawn is not None or not has_own_primitives(element):
                        if drawn is None:
                            # an entry without geometry draws nothing; its position still
                            # locates the element
                            self.reading.skip(EMPTY_SYMBOL)
                            drawn = Box(*placement.location, *placement.location)
                        self.items.append(
                            Item(
                                owner,
                                annotation,
                                drawn,
                                placement=placement,
                                symbol=name,
                                is_label=is_label,
                            )
                        )
        for below in element:
            self.visit(below, owner, annotation, is_label, parent)


def _extent(drawing: etree._Element | None) -> Box | None:
    if drawing is None:
        return None
    extent = child(drawing, "Extent")
    if extent is None:
        return None
    low, high = child(extent, "Min"), child(extent, "Max")
    if low is None or high is None:
        return None
    box = Box(number(low, "X"), number(low, "Y"), number(high, "X"), number(high, "Y"))
    return box if box.width > 0 and box.height > 0 else None


def _sheet(drawing: etree._Element | None, items: list[Item]) -> Sheet:
    background = "#ffffff"
    if drawing is not None:
        background = colour(child(drawing, "Presentation"), "#ffffff")
    return sheet_of(_extent(drawing), background, items)


def sheet_of(extent: Box | None, background: str, items: list[Item]) -> Sheet:
    """The sheet: the extent from the file, else the content with a margin, else A3."""
    if extent is not None:
        return Sheet(extent, background, True)
    boxes = [item.box for item in items if item.box is not None]
    if boxes:
        content = boxes[0]
        for box in boxes[1:]:
            content = content.union(box)
        size = max(content.width, content.height) or 1.0
        content = content.grown_to(size * 0.05)
        margin = size * 0.02
        return Sheet(
            Box(
                content.min_x - margin,
                content.min_y - margin,
                content.max_x + margin,
                content.max_y + margin,
            ),
            background,
            False,
        )
    return Sheet(DEFAULT_SHEET, background, False)


def _union_of(boxes: list[Box]) -> Box:
    """The union of a non-empty list of boxes."""
    result = boxes[0]
    for box in boxes[1:]:
        result = result.union(box)
    return result


def _union(boxes: list[Box]) -> Box | None:
    if not boxes:
        return None
    result = boxes[0]
    for box in boxes[1:]:
        result = result.union(box)
    return result


#: A location: how, box and the elements it is shown at.
_Found = tuple[str, Box, tuple[str, ...]]


def locate(
    elements: list[LocatedElement],
    items: list[Item],
    sheet: Sheet,
    sheet_tags: frozenset[str] = frozenset({"Drawing"}),
    sheet_ids: frozenset[str] = frozenset(),
) -> tuple[Located, ...]:
    """Where each element is shown (record 0012 decision 7, research note section 3).

    In this order: its own geometry (its symbol, centre lines and other primitives outside
    labels, or a node position), its labels (``label``: primitives in a ``Label`` below it and
    texts that name it by ``ItemID``), its descendants (``children``), the nearest ancestor that
    has a location (``parent``), the elements it names in an ``Association`` (``associated``);
    else ``none``. Every box is grown to a minimum size. An element whose tag is one of
    ``sheet_tags`` (the Proteus ``Drawing``, the DEXPI XML ``Diagram``) or whose identifier is one
    of ``sheet_ids`` (the object a DEXPI XML ``Diagram`` represents) is shown at the whole sheet.
    """
    own: dict[str, list[Box]] = {}
    label: dict[str, list[Box]] = {}
    label_via: dict[str, list[str]] = {}
    for item in items:
        if item.box is None:
            continue
        if item.annotation:
            own.setdefault(item.annotation, []).append(item.box)
        if item.owner and not item.is_label:
            own.setdefault(item.owner, []).append(item.box)
        named = list(item.refers)
        if item.owner and item.is_label and item.owner not in named:
            named.append(item.owner)
        for target in named:
            label.setdefault(target, []).append(item.box)
            names = label_via.setdefault(target, [])
            if item.annotation and item.annotation not in names:
                names.append(item.annotation)
    minimum = max(sheet.box.width, sheet.box.height) * MIN_BOX_SHARE

    direct: dict[str, _Found] = {}
    for element in elements:
        key = element.element_id
        if element.tag in sheet_tags or key in sheet_ids:
            direct[key] = ("own", sheet.box, ())
        elif key in own:
            direct[key] = ("own", _union_of(own[key]), ())
        elif element.node_location is not None:
            direct[key] = ("own", Box(*element.node_location, *element.node_location), ())
        elif key in label:
            direct[key] = ("label", _union_of(label[key]), tuple(label_via.get(key, [])))
    descendants: dict[str, list[str]] = {}
    parents = {element.element_id: element.parent for element in elements}
    for element in elements:
        ancestor = element.parent
        seen: set[str] = set()
        while ancestor and ancestor not in seen:
            seen.add(ancestor)
            descendants.setdefault(ancestor, []).append(element.element_id)
            ancestor = parents.get(ancestor, "")

    cache: dict[str, _Found | None] = {}

    def found(key: str) -> _Found | None:
        """The own, label or children location of an element, without borrowing upwards."""
        if key not in cache:
            answer: _Found | None = direct.get(key)
            if answer is None:
                located = [d for d in descendants.get(key, []) if d in direct]
                union = _union([direct[d][1] for d in located])
                if union is not None:
                    answer = ("children", union, tuple(located))
            cache[key] = answer
        return cache[key]

    result: list[Located] = []
    for element in elements:
        key = element.element_id
        location = found(key)
        ancestor = element.parent
        visited: set[str] = set()
        while location is None and ancestor and ancestor not in visited:
            visited.add(ancestor)
            above = found(ancestor)
            if above is not None:
                location = ("parent", above[1], (ancestor,))
            ancestor = parents.get(ancestor, "")
        if location is None:
            targets = [(t, f) for t in element.associations if (f := found(t)) is not None]
            box = _union([f[1] for _t, f in targets])
            if box is not None:
                location = ("associated", box, tuple(t for t, _f in targets))
        if location is None:
            result.append(Located(key, element.tag, "none", None))
            continue
        how, box, via = location
        result.append(Located(key, element.tag, how, box.grown_to(minimum), via))
    return tuple(result)


def read_drawing(tree: etree._ElementTree | etree._Element) -> DrawingModel:
    """The drawing model of a parsed tree (parse it with ``readers/xmlsafe.py``).

    A Proteus tree is read here; a DEXPI XML tree (root ``Model``, DEXPI 2.0 and 2.0.1) by
    :func:`dexpi_kg.drawing.dexpi_xml.read_dexpi_xml_drawing`.
    """
    root = tree.getroot() if isinstance(tree, etree._ElementTree) else tree
    if local_name(root) == "Model":
        from dexpi_kg.drawing.dexpi_xml import read_dexpi_xml_drawing

        return read_dexpi_xml_drawing(root)
    reading = _Reading()
    catalogue = read_catalogue(root, reading)
    walk = _Walk(catalogue, reading)
    walk.visit(root, "", "", False, "")
    sheet = _sheet(walk.drawing, walk.items)
    has_graphics = walk.drawing is not None or walk.positions > 0 or bool(walk.items)
    return DrawingModel(
        has_graphics=has_graphics,
        sheet=sheet,
        items=tuple(walk.items),
        catalogue=catalogue,
        elements=locate(walk.elements, walk.items, sheet),
        not_drawn=tuple(sorted(reading.not_drawn.items())),
        drawing_name=(walk.drawing.get("Name") or "") if walk.drawing is not None else "",
    )


def drawing_not_read(file_format: str) -> DrawingModel:
    """The drawing model of a file whose graphics this view does not read (DEXPI XML).

    The graphics reader knows the Proteus graphics only; a DEXPI XML file (DEXPI 2.0) keeps its
    drawing in the Diagram package, which is not read in this version. The page shows an empty
    sheet and says why.
    """
    return DrawingModel(
        has_graphics=False,
        sheet=Sheet(DEFAULT_SHEET, "#ffffff", False),
        not_read=file_format,
    )


def read_drawing_file(path: Path) -> DrawingModel:
    """Parse a file with the safe parser and read its drawing; a failure is in ``problem``."""
    try:
        tree = parse_document(path)
    except Exception as error:  # every parse failure becomes a stated problem, never a crash
        failure = classify_error(error)
        return DrawingModel(
            has_graphics=False,
            sheet=Sheet(DEFAULT_SHEET, "#ffffff", False),
            problem=failure.message,
        )
    return read_drawing(tree)
