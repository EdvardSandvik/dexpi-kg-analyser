"""The SVG writer: a :class:`DrawingModel` into deterministic SVG text.

Conventions (research note ``docs/research/proteus-graphics.md``):

- section 2.2: SVG has the y axis down; a drawing point (x, y) goes to
  ``((x - Min.X) * f, (Max.Y - y) * f)`` with the sheet's ``Min`` and ``Max`` and a scale-up
  factor ``f``, so the ``viewBox`` is ``0 0 width*f height*f``;
- section 2.1: ``f`` is a power of ten that makes the larger side of the sheet at least
  :data:`MIN_SHEET_SIZE` units, because some rasterisers draw tiny font sizes badly (practice);
- section 2.4: a placed symbol is one SVG group whose ``matrix`` is mirror, scale, rotation,
  translation, y flip and ``f`` in that order; its primitives stay in symbol coordinates (y up);
- section 2.3: colour as ``#rrggbb``, line weight in drawing units, round caps and joins, line
  types as dash patterns in multiples of the stroke width; the line weight inside a symbol is
  divided by the symbol's scale so that it is not scaled with the symbol (specification 1.4
  section 13.1.3 uses ``non-scaling-stroke`` for this; that would fix the width in screen pixels
  while zooming, so the division is used instead);
- section 2.5: arcs run anti-clockwise from ``StartAngle`` to ``EndAngle``; texts carry the
  horizontal half of the nine justifications as ``text-anchor`` and the vertical half as an
  explicit baseline below the anchor (one text height for ``Top``, half for ``Center``, none for
  ``Bottom``, as the stored reference pictures do; :func:`baseline_drop`), measured in the text's
  own direction, and ``TextAngle`` as a rotation around the anchor (practice). The baseline is
  written as a position, not with ``dominant-baseline``, which renderers support unevenly.

Output is deterministic: document order, numbers with at most six decimals and no exponent,
every text and attribute value escaped, no external reference and no script.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

from dexpi_kg.drawing.geometry import (
    arc_sweep,
    baseline_drop,
    ellipse_point,
    justification_parts,
)
from dexpi_kg.drawing.model import Box, DrawingModel, Item, Point, Primitive, Transform

#: The smallest larger side of the sheet in SVG units; smaller sheets are scaled up by 10^n.
MIN_SHEET_SIZE = 100.0
#: Width of a line without ``LineWeight``, as a share of the larger side of the sheet (practice).
THIN_SHARE = 0.0005
#: Size of the cross drawn for a ``ComponentName`` without catalogue entry (share of the sheet).
CROSS_SHARE = 0.005
#: Colour of that cross.
CROSS_COLOUR = "#ff00ff"
#: Fill opacity used for ``Filled="Hatch"`` (drawn as a tint, not as a hatch pattern).
HATCH_OPACITY = "0.25"
#: Fonts: Calibri as in the files, then the metric-compatible Carlito, then generic fonts.
FONT_FAMILY = "Calibri, Carlito, 'Liberation Sans', Arial, sans-serif"
SVG_NAMESPACE = "http://www.w3.org/2000/svg"

#: Proteus ``LineType`` to dash pattern in multiples of the stroke width. ``0`` solid, ``1`` dot,
#: ``2`` dash and ``4`` long dash short dash are paired with these names in the examples of
#: specification 1.4 section 13; ``2`` = [5, 7] is from specification 1.4 section 13.17.2. The
#: other patterns and the values ``3`` and ``5`` to ``7`` are UNVERIFIED (research note 2.3).
#: An unknown value is drawn solid.
DASH_PATTERNS: dict[str, tuple[float, ...]] = {
    "1": (0.5, 2.5),
    "2": (5.0, 7.0),
    "3": (10.0, 7.0),
    "4": (10.0, 4.0, 3.0, 4.0),
    "5": (3.0, 4.0),
    "6": (10.0, 4.0, 3.0, 4.0, 3.0, 4.0),
    "7": (5.0, 4.0, 2.0, 4.0),
    # DEXPI 2.0 DashStyle literals: the patterns for round line caps of specification 2.0.1
    # section 3.1.4 (DashStyle, "Appearance"), in multiples of the stroke width
    "Dot": (0.0, 2.0),
    "Dash": (5.0, 7.0),
    "LongDash": (11.0, 13.0),
    "LongDashShortDash": (11.0, 13.0, 2.0, 13.0),
    "ShortDash": (3.0, 1.5),
    "LongDashShortDashShortDash": (11.0, 13.0, 2.0, 6.0, 2.0, 13.0),
    "DashShortDash": (5.0, 7.0, 2.0, 7.0),
}
_ANCHOR = {"Left": "start", "Center": "middle", "Right": "end"}


def number(value: float) -> str:
    """A fixed, deterministic number: at most six decimals, no exponent, no ``-0``."""
    if not math.isfinite(value):
        return "0"
    text = f"{value:.6f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def escape(text: str) -> str:
    """Escape text or an attribute value for SVG and HTML (``&``, ``<``, ``>``, quotes)."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def scale_up(sheet: Box) -> float:
    """The power of ten that makes the larger side of the sheet at least ``MIN_SHEET_SIZE``."""
    size = max(sheet.width, sheet.height)
    factor = 1.0
    if size <= 0:
        return factor
    while size * factor < MIN_SHEET_SIZE and factor < 1e12:
        factor *= 10.0
    return factor


@dataclass(frozen=True, slots=True)
class Frame:
    """The mapping from drawing coordinates (y up) to SVG coordinates (y down)."""

    min_x: float
    max_y: float
    factor: float
    width: float
    height: float

    @staticmethod
    def of(sheet: Box) -> Frame:
        """The frame of a sheet."""
        factor = scale_up(sheet)
        return Frame(sheet.min_x, sheet.max_y, factor, sheet.width * factor, sheet.height * factor)

    def point(self, point: Point) -> Point:
        """A drawing point in SVG coordinates."""
        return ((point[0] - self.min_x) * self.factor, (self.max_y - point[1]) * self.factor)

    def box(self, box: Box) -> Box:
        """A drawing box in SVG coordinates (still ``min <= max``)."""
        left, top = self.point((box.min_x, box.max_y))
        right, bottom = self.point((box.max_x, box.min_y))
        return Box(left, top, right, bottom)

    def matrix(self, placement: Transform) -> tuple[float, float, float, float, float, float]:
        """The SVG ``matrix(a b c d e f)`` that draws symbol coordinates at ``placement``."""
        radians = math.radians(placement.angle)
        cos, sin = math.cos(radians), math.sin(radians)
        mirror = -1.0 if placement.mirrored else 1.0
        sx, sy, f = placement.scale_x * mirror, placement.scale_y, self.factor
        e, g = self.point(placement.location)
        return (f * cos * sx, -f * sin * sx, -f * sin * sy, -f * cos * sy, e, g)


@dataclass(frozen=True, slots=True)
class _Space:
    """How to write a primitive: in the sheet (``frame`` set) or inside a symbol group."""

    frame: Frame | None
    length: float  # factor for lengths (radius, text height)
    stroke: float  # factor for line weights
    thin: float  # line weight, in drawing units, of a line without LineWeight

    def point(self, point: Point) -> Point:
        return self.frame.point(point) if self.frame else point

    @property
    def flipped(self) -> bool:
        return self.frame is not None


def _points(space: _Space, points: tuple[Point, ...]) -> str:
    return " ".join(f"{number(x)},{number(y)}" for x, y in (space.point(point) for point in points))


def _stroke(space: _Space, primitive: Primitive) -> str:
    style = primitive.style
    width = (style.weight if style.weight is not None else space.thin) * space.stroke
    parts = [f'stroke="{escape(style.colour)}" stroke-width="{number(width)}"']
    pattern = DASH_PATTERNS.get(style.line_type)
    if pattern:
        dashes = " ".join(number(share * width) for share in pattern)
        parts.append(f'stroke-dasharray="{dashes}"')
    return " ".join(parts)


def _fill(primitive: Primitive) -> str:
    if primitive.filled == "Solid":
        return f' fill="{escape(primitive.style.colour)}"'
    if primitive.filled == "Hatch":
        return f' fill="{escape(primitive.style.colour)}" fill-opacity="{HATCH_OPACITY}"'
    return ""


def _rotation(space: _Space, degrees: float) -> float:
    """An anti-clockwise drawing angle as an SVG rotation in the space."""
    return -degrees if space.flipped else degrees


def primitive_svg(primitive: Primitive, space: _Space, attributes: str = "") -> str:
    """One primitive as one SVG element."""
    kind = primitive.kind
    if kind == "text":
        return _text(primitive, space, attributes)
    stroke = _stroke(space, primitive)
    fill = _fill(primitive)
    if kind in ("polyline", "polygon"):
        tag = "polygon" if kind == "polygon" else "polyline"
        points = _points(space, primitive.points)
        return f'<{tag}{attributes} points="{points}" {stroke}{fill}/>'
    cx, cy = space.point(primitive.points[0])
    rx = primitive.radius * space.length
    ry = (primitive.radius2 or primitive.radius) * space.length
    if kind == "circle":
        return (
            f'<circle{attributes} cx="{number(cx)}" cy="{number(cy)}" r="{number(rx)}" '
            f"{stroke}{fill}/>"
        )
    rotation = _rotation(space, primitive.rotation)
    if kind == "ellipse":
        turn = (
            f' transform="rotate({number(rotation)} {number(cx)} {number(cy)})"'
            if rotation % 360
            else ""
        )
        return (
            f'<ellipse{attributes} cx="{number(cx)}" cy="{number(cy)}" rx="{number(rx)}" '
            f'ry="{number(ry)}"{turn} {stroke}{fill}/>'
        )
    # arc: anti-clockwise in drawing coordinates; SVG sweep flag 1 is anti-clockwise in a y-up
    # space (inside a symbol group) and clockwise once the y axis is flipped (in the sheet).
    sweep = arc_sweep(primitive.start, primitive.end)
    flag = 0 if space.flipped else 1
    steps = [primitive.start, primitive.start + sweep]
    if sweep >= 360.0:
        steps = [primitive.start, primitive.start + 180.0, primitive.start + 360.0]
    start = space.point(ellipse_point(primitive, steps[0]))
    path = [f"M {number(start[0])} {number(start[1])}"]
    for before, after in itertools.pairwise(steps):
        end = space.point(ellipse_point(primitive, after))
        large = 1 if after - before > 180.0 else 0
        path.append(
            f"A {number(rx)} {number(ry)} {number(rotation)} {large} {flag} "
            f"{number(end[0])} {number(end[1])}"
        )
    return f'<path{attributes} d="{" ".join(path)}" {stroke}{fill}/>'


def _text(primitive: Primitive, space: _Space, attributes: str) -> str:
    horizontal, _ = justification_parts(primitive.justification)
    size = primitive.height * space.length
    drop = size * baseline_drop(primitive.justification)
    x, y = space.point(primitive.points[0])
    common = (
        f'font-size="{number(size)}" fill="{escape(primitive.style.colour)}" '
        f'text-anchor="{_ANCHOR[horizontal]}"'
    )
    if space.flipped:
        # the baseline lies ``drop`` below the anchor in the text's own direction: rotate around
        # the anchor, so the drop turns with the text
        turn = (
            f' transform="rotate({number(-primitive.rotation)} {number(x)} {number(y)})"'
            if primitive.rotation % 360
            else ""
        )
        position = f'x="{number(x)}" y="{number(y + drop)}"'
    else:
        # inside a y-up symbol group: move to the anchor, rotate, then flip the glyphs upright
        turn = (
            f' transform="translate({number(x)} {number(y)}) '
            f'rotate({number(primitive.rotation)}) scale(1 -1)"'
        )
        position = f'x="0" y="{number(drop)}"'
    return f"<text{attributes} {position}{turn} {common}>{escape(primitive.text)}</text>"


def _owner_attributes(item: Item, kind: str) -> str:
    parts = [f' class="{kind}{" label" if item.is_label else ""}"']
    if item.owner:
        parts.append(f' data-owner="{escape(item.owner)}"')
    if item.annotation:
        parts.append(f' data-annotation="{escape(item.annotation)}"')
    return "".join(parts)


def item_svg(item: Item, model: DrawingModel, frame: Frame) -> str:
    """One entry of the drawing: a primitive, a placed symbol group or a placeholder cross.

    A placed symbol whose catalogue entry has no geometry draws nothing; it gets an empty box of
    the cross's size at its position (``empty-box``, no stroke until the element is in focus, a
    neighbour or on a path), so that it can be clicked and shown.
    """
    size = max(model.sheet.box.width, model.sheet.box.height)
    thin = size * THIN_SHARE
    if item.primitive is not None:
        space = _Space(frame, frame.factor, frame.factor, thin)
        return primitive_svg(item.primitive, space, _owner_attributes(item, "primitive"))
    placement = item.placement
    if placement is None:
        return ""
    kind = "symbol missing" if item.missing else "symbol"
    attributes = _owner_attributes(item, kind) + f' data-symbol="{escape(item.symbol)}"'
    if item.missing:
        cx, cy = frame.point(placement.location)
        half = size * CROSS_SHARE * frame.factor
        width = number(thin * frame.factor * 2)
        lines = "".join(
            f'<line x1="{number(cx + a)}" y1="{number(cy + b)}" x2="{number(cx - a)}" '
            f'y2="{number(cy - b)}"/>'
            for a, b in ((half, half), (half, -half))
        )
        return f'<g{attributes} stroke="{CROSS_COLOUR}" stroke-width="{width}">{lines}</g>'
    if not model.catalogue.get(item.symbol):
        cx, cy = frame.point(placement.location)
        half = size * CROSS_SHARE * frame.factor
        return (
            f'<g{_owner_attributes(item, "symbol empty")} data-symbol="{escape(item.symbol)}">'
            f'<rect class="empty-box" x="{number(cx - half)}" y="{number(cy - half)}" '
            f'width="{number(2 * half)}" height="{number(2 * half)}" pointer-events="all"/></g>'
        )
    a, b, c, d, e, f = frame.matrix(placement)
    area = abs(placement.scale_x * placement.scale_y)
    compensation = 1.0 / math.sqrt(area) if area > 0 else 1.0
    space = _Space(None, 1.0, compensation, thin)
    inner = "".join(primitive_svg(p, space) for p in model.catalogue.get(item.symbol, ()))
    matrix = " ".join(number(value) for value in (a, b, c, d, e, f))
    return f'<g{attributes} transform="matrix({matrix})">{inner}</g>'


def render_svg(model: DrawingModel, *, standalone: bool = True) -> str:
    """The SVG of a drawing model.

    ``standalone`` adds the SVG namespace declaration needed for an ``.svg`` file; leave it out
    for SVG inlined in an HTML page, which then carries no web address at all.
    """
    frame = Frame.of(model.sheet.box)
    namespace = f' xmlns="{SVG_NAMESPACE}"' if standalone else ""
    width, height = number(frame.width), number(frame.height)
    classes = "dexpi-drawing" if model.has_graphics else "dexpi-drawing dexpi-empty"
    lines = [
        f'<svg{namespace} class="{classes}" '
        f'viewBox="0 0 {width} {height}" width="{width}" height="{height}" '
        f'data-scale="{number(frame.factor)}">',
        f'<rect class="sheet" x="0" y="0" width="{width}" height="{height}" '
        f'fill="{escape(model.sheet.background)}"/>',
        f'<g class="content" fill="none" stroke-linecap="round" stroke-linejoin="round" '
        f'font-family="{escape(FONT_FAMILY)}">',
    ]
    lines.extend(svg for item in model.items if (svg := item_svg(item, model, frame)))
    lines.append("</g>")
    lines.append("</svg>")
    return "\n".join(lines) + "\n"
