"""The built-in recogniser ``instrument-supply`` (decision record 0013, decision 6).

A signal line that brings an instrument its power supply (instrument air, plant air, nitrogen, gas,
electric or hydraulic power) is drawn by ISA-5.1 as a line ending at the instrument, marked with
the supply's abbreviation; its other end has no element on the P&ID (ANSI/ISA-5.1-2009,
Table 5.3.2 rows 1 to 3 and clause 5.3.3 note 1). Such a line has no logical start or end, so
DEXPI-CONF-035 reports it, and the report then explains the finding instead of leaving it open.

The recogniser works on the shared drawing model (:mod:`dexpi_kg.drawing.model`), which the
Proteus graphics reader and the DEXPI 2.0 Diagram reader both fill, so it behaves alike for
DEXPI 1.3, 1.4 and 2.0 files. It looks at the end points of the line's drawn polylines that are
not shared by two of them (the ends of the drawn chain) and at the supply texts of the drawing.
An end is next to a text when its distance to the text's box is at most ``2`` times the text's
height (the factor is :data:`DISTANCE_IN_TEXT_HEIGHTS`): relative to the text, because the
drawing unit of a file cannot be trusted (decision record 0012, context). A text is a supply text
when its first word, upper-cased, with ``/`` and ``.`` removed, is one of the supply
abbreviations; so ``A/S``, ``AS`` and ``IA-7 barg`` are supply texts and ``I/P`` is not. A supply
text of the user's known-causes file matches a drawn text as a whole (:func:`text_key`), not by
its first word. A text or an end that is not at a finite position, or a text without a finite
positive height, is next to nothing.

:class:`SupplyIndex` reads the supply texts and the lines of a drawing once and finds the texts
near an end in a grid, so the look-ups for all findings of a drawing take time linear in its
items (plus the texts found).

It never changes or removes a finding. Its result only enters the finding's cause signature.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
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


def text_key(text: str) -> str:
    """The comparable form of a whole text: upper case, without ``/`` and ``.``, its words joined
    by one space. A user's supply text matches a drawn text on this form."""
    return " ".join(text.upper().replace("/", "").replace(".", "").split())


@dataclass(frozen=True, slots=True)
class SupplyKeys:
    """What makes a text a supply text: its first word (:func:`supply_key`) is one of ``words``
    (the built-in abbreviations), or the whole text (:func:`text_key`) is one of ``texts`` (the
    user's ``supply_texts``)."""

    words: frozenset[str] = frozenset()
    texts: frozenset[str] = frozenset()

    def matches(self, text: str) -> bool:
        """Whether ``text`` is a supply text."""
        return supply_key(text) in self.words or text_key(text) in self.texts


def _polylines_by_owner(drawing: DrawingModel) -> dict[str, list[tuple[Point, ...]]]:
    """Every drawn polyline of the drawing, by its owner, placed in drawing coordinates."""
    found: dict[str, list[tuple[Point, ...]]] = {}
    for item in drawing.items:
        if item.primitive is None or item.primitive.kind != "polyline":
            continue
        points = item.primitive.points
        if item.placement is not None:
            points = tuple(item.placement.apply(p) for p in points)
        found.setdefault(item.owner, []).append(points)
    return found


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


def _finite(*values: float) -> bool:
    return all(math.isfinite(value) for value in values)


class SupplyIndex:
    """The supply texts and the drawn lines of one drawing, read once, for the look-ups of all its
    findings.

    Each supply text is entered into a square grid whose cell is at least as large as the text's
    box widened by its largest distance (:data:`DISTANCE_IN_TEXT_HEIGHTS` times its height), so a
    text lies in at most four cells. The grids have cells of ``base * 2**level``, where ``base`` is
    the median widened size; a text goes to the finest grid its widened box fits. An open end is
    compared only with the texts of the cell it lies in, in each grid that holds a text.
    """

    def __init__(self, drawing: DrawingModel, keys: SupplyKeys) -> None:
        self._lines = _polylines_by_owner(drawing)
        texts: list[tuple[str, _Box, float]] = []
        for text, box, height in _texts(drawing):
            limit = DISTANCE_IN_TEXT_HEIGHTS * height
            if height > 0 and _finite(*box, limit) and keys.matches(text):
                texts.append((" ".join(text.split()), box, limit))
        self._texts = texts
        sizes = sorted(_widened_size(box, limit) for _, box, limit in texts)
        median = sizes[len(sizes) // 2] if sizes else 1.0
        self._base = median if median > 0 and math.isfinite(median) else 1.0
        self._grids: dict[int, dict[tuple[int, int], list[int]]] = {}
        for index, (_, box, limit) in enumerate(texts):
            size = _widened_size(box, limit)
            level = max(0, math.ceil(math.log2(size / self._base))) if size > self._base else 0
            cell = self._base * 2.0**level
            if not math.isfinite(cell):
                continue  # wider than any float grid: it is next to nothing
            grid = self._grids.setdefault(level, {})
            x0, y0 = math.floor((box[0] - limit) / cell), math.floor((box[1] - limit) / cell)
            x1, y1 = math.floor((box[2] + limit) / cell), math.floor((box[3] + limit) / cell)
            for x in range(x0, x1 + 1):
                for y in range(y0, y1 + 1):
                    grid.setdefault((x, y), []).append(index)

    def texts_at_open_ends(self, element_id: str) -> tuple[str, ...]:
        """The supply texts next to an open end of the element's drawn line, sorted and unique."""
        found: set[str] = set()
        for end in chain_ends(self._lines.get(element_id, ())):
            if not _finite(*end):
                continue
            for level, grid in self._grids.items():
                cell = self._base * 2.0**level
                key = (math.floor(end[0] / cell), math.floor(end[1] / cell))
                for index in grid.get(key, ()):
                    text, box, limit = self._texts[index]
                    if text not in found and _distance(end, box) <= limit:
                        found.add(text)
        return tuple(sorted(found))


def _widened_size(box: _Box, limit: float) -> float:
    return max(box[2] - box[0], box[3] - box[1]) + 2 * limit


def supply_texts_at_open_ends(
    drawing: DrawingModel, element_id: str, keys: SupplyKeys | frozenset[str]
) -> tuple[str, ...]:
    """The supply texts next to an open end of the element's drawn line, sorted and unique.

    ``keys`` are :class:`SupplyKeys`, or first-word abbreviations in the form of
    :func:`supply_key`. The result is empty when the element has no drawn polyline or no supply
    text is near an end. For many look-ups on one drawing, build one :class:`SupplyIndex`.
    """
    chosen = keys if isinstance(keys, SupplyKeys) else SupplyKeys(words=frozenset(keys))
    return SupplyIndex(drawing, chosen).texts_at_open_ends(element_id)
