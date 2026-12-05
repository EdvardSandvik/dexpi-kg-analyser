"""Bounding boxes of primitives (research note ``docs/research/proteus-graphics.md`` section 3).

Boxes are computed from the geometry, because no plant item in the public examples carries an
``Extent``. A text box is estimated from its height and the number of characters, at 0.6 times the
height per character (practice, research note section 3, ``UNVERIFIED`` for Calibri).
"""

from __future__ import annotations

import math

from dexpi_kg.drawing.model import Box, Point, Primitive, Transform

#: Average character width of a text, as a share of the text height (practice, UNVERIFIED).
CHARACTER_WIDTH = 0.6
#: Points sampled along an arc to bound it.
ARC_SAMPLES = 32

#: Horizontal and vertical share of the text box to the left of and below the anchor, by the
#: two halves of the justification (Proteus 4.1.1 schema, ``Text@Justification``).
_HORIZONTAL = {"Left": 0.0, "Center": 0.5, "Right": 1.0}
_VERTICAL = {"Bottom": 0.0, "Center": 0.5, "Top": 1.0}


def justification_parts(justification: str) -> tuple[str, str]:
    """``("Left" | "Center" | "Right", "Top" | "Center" | "Bottom")``; unknown gives the default."""
    for horizontal in ("Left", "Center", "Right"):
        if justification.startswith(horizontal):
            vertical = justification[len(horizontal) :]
            if vertical in _VERTICAL:
                return horizontal, vertical
    return "Left", "Bottom"


def baseline_drop(justification: str) -> float:
    """How far the baseline of a text lies below its anchor, as a share of the text height.

    ``Top`` 1, ``Center`` 0.5, ``Bottom`` 0: the text box is taken as one text height above the
    baseline, as in :func:`text_corners`. This is the rule the two stored reference pictures follow
    for every unrotated text (``tests/fixtures/public/dexpi-1.3/reference-images/``, practice).
    """
    return _VERTICAL[justification_parts(justification)[1]]


def rotate(point: Point, centre: Point, degrees: float) -> Point:
    """``point`` turned anti-clockwise by ``degrees`` around ``centre`` (y axis up)."""
    if degrees == 0:
        return point
    radians = math.radians(degrees)
    cos, sin = math.cos(radians), math.sin(radians)
    dx, dy = point[0] - centre[0], point[1] - centre[1]
    return (centre[0] + dx * cos - dy * sin, centre[1] + dx * sin + dy * cos)


def ellipse_point(primitive: Primitive, angle: float) -> Point:
    """The point of a circle or ellipse at an angle (degrees, anti-clockwise from ``Reference``).

    For an ellipse the angle is the real (polar) angle from the centre, as Proteus counts the arc
    angles "with respect to the underlying ellipse" (specification 1.4 section 13.21.3).
    """
    centre = primitive.points[0]
    a, b = primitive.radius, primitive.radius2 or primitive.radius
    t = math.radians(angle)
    if a == b:
        distance = a
    else:
        denominator = math.hypot(b * math.cos(t), a * math.sin(t))
        distance = a * b / denominator if denominator else 0.0
    local = (centre[0] + distance * math.cos(t), centre[1] + distance * math.sin(t))
    return rotate(local, centre, primitive.rotation)


def arc_sweep(start: float, end: float) -> float:
    """The anti-clockwise sweep from ``start`` to ``end`` in degrees, in (0, 360]."""
    sweep = (end - start) % 360.0
    return 360.0 if sweep == 0 else sweep


def text_corners(primitive: Primitive) -> list[Point]:
    """The four corners of the estimated box of a text, in the coordinates of its anchor."""
    x, y = primitive.points[0]
    width = CHARACTER_WIDTH * primitive.height * max(len(primitive.text), 1)
    horizontal, vertical = justification_parts(primitive.justification)
    left = x - _HORIZONTAL[horizontal] * width
    bottom = y - _VERTICAL[vertical] * primitive.height
    corners = [
        (left, bottom),
        (left + width, bottom),
        (left + width, bottom + primitive.height),
        (left, bottom + primitive.height),
    ]
    return [rotate(corner, (x, y), primitive.rotation) for corner in corners]


def primitive_points(primitive: Primitive) -> list[Point]:
    """Points whose box bounds the primitive (corners, samples)."""
    kind = primitive.kind
    if kind in ("polyline", "polygon"):
        return list(primitive.points)
    if kind == "text":
        return text_corners(primitive)
    if kind == "arc":
        sweep = arc_sweep(primitive.start, primitive.end)
        return [
            ellipse_point(primitive, primitive.start + sweep * i / ARC_SAMPLES)
            for i in range(ARC_SAMPLES + 1)
        ]
    # circle or ellipse: the corners of its exact axis-aligned box (a box that still holds the
    # curve when a symbol placement turns or stretches it)
    cx, cy = primitive.points[0]
    a, b = primitive.radius, primitive.radius2 or primitive.radius
    t = math.radians(primitive.rotation)
    half_x = math.hypot(a * math.cos(t), b * math.sin(t))
    half_y = math.hypot(a * math.sin(t), b * math.cos(t))
    return [
        (cx - half_x, cy - half_y),
        (cx + half_x, cy - half_y),
        (cx + half_x, cy + half_y),
        (cx - half_x, cy + half_y),
    ]


def primitive_box(primitive: Primitive) -> Box:
    """The box of a primitive in its own coordinates."""
    return Box.around(primitive_points(primitive))


def placed_box(primitives: tuple[Primitive, ...], placement: Transform) -> Box | None:
    """The box of a catalogue symbol placed by ``placement``, or ``None`` when it is empty."""
    points: list[Point] = []
    for primitive in primitives:
        points.extend(placement.apply(point) for point in primitive_points(primitive))
    return Box.around(points) if points else None
