"""The built-in recogniser ``instrument-supply`` (decision record 0013, decision 6).

A signal line that brings an instrument its power supply (instrument air, plant air, nitrogen, gas,
electric or hydraulic power) is drawn by ISA-5.1 as a line ending at the instrument, marked with
the supply's abbreviation; its other end has no element on the P&ID (ANSI/ISA-5.1-2009,
Table 5.3.2 rows 1 to 3 and clause 5.3.3 note 1). Such a line has no logical start or end, so
DEXPI-CONF-035 reports it, and the report then explains the finding instead of leaving it open.

The recogniser works on the shared drawing model (:mod:`dexpi_kg.drawing.model`), which the
Proteus graphics reader and the DEXPI 2.0 Diagram reader both fill, so it behaves alike for
DEXPI 1.3, 1.4 and 2.0 files. It looks at the end points of the line's drawn polylines that are
not shared by two of them (the ends of the drawn chain) and at every text of the drawing. An end
is next to a text when its distance to the text's box is at most ``2`` times the text's height
(the factor is :data:`DISTANCE_IN_TEXT_HEIGHTS`): relative to the text, because the drawing unit of
a file cannot be trusted (decision record 0012, context). A text is a supply text when its first
word, upper-cased, with ``/`` and ``.`` removed, is one of the supply abbreviations; so ``A/S``,
``AS`` and ``IA-7 barg`` are supply texts and ``I/P`` is not.

It never changes or removes a finding. Its result only enters the finding's cause signature.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Iterator
from typing import TYPE_CHECKING, TypeAlias

if TYPE_CHECKING:  # only the types: importing the drawing package would pull in the page writers
    from dexpi_kg.drawing.model import DrawingModel, Item, Point

#: A box as ``(min_x, min_y, max_x, max_y)`` in drawing coordinates.
_Box: TypeAlias = tuple[float, float, float, float]

#: The supply abbreviations recognised by default, after :func:`supply_key`: IA, PA, NS and GS
#: (pneumatic supply), ES (electric power supply) and HS (hydraulic power supply) from
#: ANSI/ISA-5.1-2009 Table 5.3.2; AS (air supply), SS (steam) and WS (water), the forms of the
#: 1984 edition (``isa-51-1984`` in ``docs/sources.md``, status partial).
BUILTIN_SUPPLY_TEXTS: tuple[str, ...] = ("AS", "ES", "GS", "HS", "IA", "NS", "PA", "SS", "WS")
#: The largest distance from a line end to a text's box, in heights of that text.
DISTANCE_IN_TEXT_HEIGHTS = 2.0
#: The value the recogniser puts into the signature (member ``openEnd`` of ``recognised``).
RECOGNISED_VALUE = "instrument-supply"

_FIRST_WORD = re.compile(r"[^\s\-]+")


def supply_key(text: str) -> str:
    """The comparable form of a text: its first word, upper case, without ``/`` and ``.``."""
    match = _FIRST_WORD.search(text.strip())
    if match is None:
        return ""
    return match.group(0).upper().replace("/", "").replace(".", "")


def _polylines(drawing: DrawingModel, element_id: str) -> Iterator[tuple[Point, ...]]:
    for item in drawing.items:
        if item.owner != element_id:
            continue
        if item.primitive is not None and item.primitive.kind == "polyline":
            if item.placement is None:
                yield item.primitive.points
            else:
                yield tuple(item.placement.apply(p) for p in item.primitive.points)


def chain_ends(lines: Iterable[tuple[Point, ...]]) -> list[Point]:
    """The end points that only one polyline has: the open ends of the drawn chain."""
    counts: dict[tuple[float, float], int] = {}
    order: list[tuple[float, float]] = []
    for points in lines:
        if len(points) < 2:
            continue
        for end in (points[0], points[-1]):
            key = (round(end[0], 6), round(end[1], 6))
            if key not in counts:
                order.append(key)
            counts[key] = counts.get(key, 0) + 1
    return [key for key in order if counts[key] == 1]


def _texts(drawing: DrawingModel) -> Iterator[tuple[str, _Box, float]]:
    """Every drawn text as ``(text, box, height)`` in drawing coordinates."""
    for item in drawing.items:
        yield from _item_texts(drawing, item)


def _item_texts(drawing: DrawingModel, item: Item) -> Iterator[tuple[str, _Box, float]]:
    primitive = item.primitive
    if primitive is not None and primitive.kind == "text" and primitive.text.strip():
        if item.placement is None and item.box is not None:
            box = item.box
            yield primitive.text, (box.min_x, box.min_y, box.max_x, box.max_y), primitive.height
        elif item.placement is not None:
            anchor = item.placement.apply(primitive.points[0])
            height = primitive.height * abs(item.placement.scale_y)
            yield primitive.text, (anchor[0], anchor[1], anchor[0], anchor[1]), height
    if item.placement is not None and item.symbol:
        for entry in drawing.catalogue.get(item.symbol, ()):
            if entry.kind == "text" and entry.text.strip() and entry.points:
                anchor = item.placement.apply(entry.points[0])
                height = entry.height * abs(item.placement.scale_y)
                yield entry.text, (anchor[0], anchor[1], anchor[0], anchor[1]), height


def _distance(point: Point, box: _Box) -> float:
    min_x, min_y, max_x, max_y = box
    dx = max(min_x - point[0], 0.0, point[0] - max_x)
    dy = max(min_y - point[1], 0.0, point[1] - max_y)
    return math.hypot(dx, dy)


def supply_texts_at_open_ends(
    drawing: DrawingModel, element_id: str, keys: frozenset[str]
) -> tuple[str, ...]:
    """The supply texts next to an open end of the element's drawn line, sorted and unique.

    ``keys`` are supply abbreviations in the form of :func:`supply_key`. The result is empty when
    the element has no drawn polyline or no supply text is near an end.
    """
    ends = chain_ends(_polylines(drawing, element_id))
    if not ends:
        return ()
    found: set[str] = set()
    for text, box, height in _texts(drawing):
        if supply_key(text) not in keys or height <= 0:
            continue
        limit = DISTANCE_IN_TEXT_HEIGHTS * height
        if any(_distance(end, box) <= limit for end in ends):
            found.add(" ".join(text.split()))
    return tuple(sorted(found))
