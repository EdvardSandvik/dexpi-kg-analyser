"""The drawing model: what the graphics reader hands to the SVG writer and the page writer.

All coordinates are drawing coordinates of the file (Proteus: y axis up, angles anti-clockwise,
research note ``docs/research/proteus-graphics.md`` section 2.2), in the file's own units; the
declared unit is ignored (section 2.1). The DEXPI 2.0 graphics reader converts its y-down
coordinates into this convention (record 0012, amendment of 2026-12-20, G-01). Primitives of a
placed catalogue symbol stay in the symbol's own coordinates and carry the placement
(:class:`Placement`); every other primitive is absolute (section 2.5). The writers convert to
SVG coordinates.

The model is plain, frozen data in document order, so the same file always gives the same model.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

Point = tuple[float, float]


@dataclass(frozen=True, slots=True)
class Box:
    """An axis-aligned box in drawing coordinates (``min_x <= max_x``, ``min_y <= max_y``)."""

    min_x: float
    min_y: float
    max_x: float
    max_y: float

    @property
    def width(self) -> float:
        """The width."""
        return self.max_x - self.min_x

    @property
    def height(self) -> float:
        """The height."""
        return self.max_y - self.min_y

    def union(self, other: Box) -> Box:
        """The smallest box holding both."""
        return Box(
            min(self.min_x, other.min_x),
            min(self.min_y, other.min_y),
            max(self.max_x, other.max_x),
            max(self.max_y, other.max_y),
        )

    def grown_to(self, minimum: float) -> Box:
        """The box, widened and heightened around its centre to at least ``minimum``."""
        dx = max(0.0, minimum - self.width) / 2
        dy = max(0.0, minimum - self.height) / 2
        return Box(self.min_x - dx, self.min_y - dy, self.max_x + dx, self.max_y + dy)

    @staticmethod
    def around(points: list[Point]) -> Box:
        """The box of a non-empty list of points."""
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        return Box(min(xs), min(ys), max(xs), max(ys))


@dataclass(frozen=True, slots=True)
class Style:
    """Colour (``#rrggbb``), line weight in drawing units (``None`` = thin) and line type."""

    colour: str = "#000000"
    weight: float | None = None
    line_type: str = "0"


@dataclass(frozen=True, slots=True)
class Primitive:
    """One drawn primitive.

    ``kind`` is ``polyline`` (``PolyLine``, ``Line``, ``CenterLine``), ``polygon`` (``Shape``),
    ``circle``, ``ellipse``, ``arc`` or ``text``. ``points`` holds the coordinates of a polyline
    or polygon, the centre of a circle, ellipse or arc, or the anchor of a text. ``radius`` and
    ``radius2`` are the radius (circle, circular arc) or the primary and secondary axis (ellipse,
    elliptical arc); ``rotation`` is the angle of the curve's or text's ``Reference`` direction,
    or the ``TextAngle``, in degrees anti-clockwise. ``start`` and ``end`` are the arc angles.
    ``filled`` is ``Solid`` or ``Hatch`` or empty. A text has ``text``, ``height`` and
    ``justification``.
    """

    kind: str
    style: Style
    points: tuple[Point, ...]
    radius: float = 0.0
    radius2: float = 0.0
    rotation: float = 0.0
    start: float = 0.0
    end: float = 0.0
    filled: str = ""
    text: str = ""
    height: float = 0.0
    justification: str = "LeftBottom"
    source: str = ""  # the Proteus element name


@dataclass(frozen=True, slots=True)
class Transform:
    """The placement of a catalogue symbol (section 2.4): mirror, scale, rotate, translate."""

    location: Point
    angle: float  # degrees, anti-clockwise, from Reference
    scale_x: float = 1.0
    scale_y: float = 1.0
    mirrored: bool = False

    def apply(self, point: Point) -> Point:
        """A symbol-local point in drawing coordinates."""
        x = (-point[0] if self.mirrored else point[0]) * self.scale_x
        y = point[1] * self.scale_y
        radians = math.radians(self.angle)
        cos, sin = math.cos(radians), math.sin(radians)
        return (
            x * cos - y * sin + self.location[0],
            x * sin + y * cos + self.location[1],
        )


@dataclass(frozen=True, slots=True)
class Item:
    """One entry of the drawing in document order: a primitive or a placed symbol.

    ``owner`` is the ``ID`` of the plant item the entry belongs to (the nearest element with an
    ``ID`` outside the shape catalogue that is not an annotation item), or empty for sheet
    content such as the border. ``annotation`` is the ``ID`` of the label or annotation item the
    entry sits in, if any. A placed symbol (``placement`` set) draws the primitives of catalogue
    entry ``symbol``; ``missing`` marks a ``ComponentName`` with no catalogue entry (drawn as a
    placeholder cross; an element that has drawing primitives of its own gets no such entry, its
    primitives are drawn instead). ``box`` is the entry's bounding box in drawing coordinates.
    ``is_label`` is true inside a ``Label``. ``refers`` lists the ``ItemID``s a text names through
    ``ObjectAttributesReference`` (research note section 2.5), used to borrow a location.
    """

    owner: str
    annotation: str
    box: Box | None
    primitive: Primitive | None = None
    placement: Transform | None = None
    symbol: str = ""
    missing: bool = False
    is_label: bool = False
    refers: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class Sheet:
    """The sheet: extent, background colour, and whether the extent came from the file."""

    box: Box
    background: str = "#ffffff"
    from_extent: bool = True


@dataclass(frozen=True, slots=True)
class Located:
    """Where one element with an ``ID`` is shown.

    ``how`` is ``own`` (its own geometry), ``label``, ``children``, ``parent`` or ``associated``
    (borrowed; ``via`` names the element or elements it is shown at) or ``none`` (cannot be
    located; ``box`` is ``None``). ``tag`` is the Proteus element name.
    """

    element_id: str
    tag: str
    how: str
    box: Box | None
    via: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class DrawingModel:
    """The graphics of one file.

    ``has_graphics`` is false when the file holds neither a ``Drawing`` nor any ``Position``
    (32 of the 35 public examples, research note section 4); the page then shows an empty sheet
    and a notice. ``not_drawn`` counts what was read but not drawn, by reason, sorted.
    ``catalogue`` maps each ``ComponentName`` of the shape catalogue to its primitives in symbol
    coordinates. ``elements`` lists every element with an ``ID`` outside the catalogue, in
    document order. ``problem`` holds a reason when the file could not be read at all.
    ``not_read`` names the serialisation when the file has graphics of a kind that this view does
    not read; the page then says so instead of saying that the file has no graphics.
    ``source_format`` is the serialisation the graphics were read from: ``proteusXml``, or
    ``dexpiXml`` for the Diagram of a DEXPI 2.0 file (:mod:`dexpi_kg.drawing.dexpi_xml`, whose
    coordinates are y down: the model holds them flipped, as Proteus coordinates).
    """

    has_graphics: bool
    sheet: Sheet
    items: tuple[Item, ...] = ()
    catalogue: dict[str, tuple[Primitive, ...]] = field(default_factory=dict)
    elements: tuple[Located, ...] = ()
    not_drawn: tuple[tuple[str, int], ...] = ()
    problem: str = ""
    drawing_name: str = ""
    not_read: str = ""
    source_format: str = "proteusXml"
