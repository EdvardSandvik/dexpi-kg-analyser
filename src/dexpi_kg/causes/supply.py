"""The built-in recogniser ``instrument-supply`` (decision record 0013, decision 6).

A signal line that brings an instrument its power supply (instrument air, plant air, nitrogen, gas,
electric or hydraulic power) is drawn by ISA-5.1 as a line ending at the instrument, marked with
the supply's abbreviation; its other end has no element on the P&ID (ANSI/ISA-5.1-2009,
Table 5.3.2 rows 1 to 3 and clause 5.3.3 note 1). Such a line lacks its logical start or end, so
DEXPI-CONF-035 reports it, and the report then explains the finding instead of leaving it open.

The recogniser works on the shared drawing model (:mod:`dexpi_kg.drawing.model`), which the
Proteus graphics reader and the DEXPI 2.0 Diagram reader both fill, so it behaves alike for
DEXPI 1.3, 1.4 and 2.0 files. It looks at the end points of the line's drawn polylines that are
not shared by two of them (the ends of the drawn chain) and at the supply texts of the drawing.
An end is next to a text when its distance to the text's box is at most ``2`` times the text's
height (the factor is :data:`DISTANCE_IN_TEXT_HEIGHTS`): relative to the text, because the
drawing unit of a file cannot be trusted (decision record 0012, context). A text is a supply text
when it is one of the supply abbreviations (upper-cased, with ``/`` and ``.`` removed), alone or
followed by a supply level, a number with a unit of pressure or voltage; so ``A/S``, ``AS`` and
``IA-7 barg`` are supply texts, and ``I/P``, ``AS BUILT``, ``SS 316`` and the tag ``HS-101`` are
not. The letters in an instrument's own bubble are its tag, not a supply text (``HS`` is also a
hand switch). A supply text of the user's known-causes file matches a drawn text as a whole
(:func:`text_key`), wherever it is. A text or an end that is not at a finite position, or a text
without a finite positive height, is next to nothing.

Only the end that the finding says is missing counts. The object at the line's other logical end
tells which drawn end that is: the missing end is the one away from the object, whichever way the
line was drawn (Smart P&ID exports draw some lines from their logical end to their start; decision
record 0013, decision 6). When the object has no geometry of its own, or neither drawn end is
clearly nearer to it (:data:`CLEARLY_NEARER`), the drawing order decides: the open first point of
the polylines is the start and the open last point the end. A line that lacks both ends is not
explained by a supply, because the instrument's end is missing too.

:class:`SupplyIndex` reads the supply texts and the lines of a drawing once and finds the texts
near an end in a grid, so the look-ups for all findings of a drawing take time linear in its
items (plus the texts found).

It never changes or removes a finding. Its result only enters the finding's cause signature.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, TypeAlias

if TYPE_CHECKING:  # only the types: importing the drawing package would pull in the page writers
    from dexpi_kg.drawing.model import DrawingModel, Item, Point

#: A box as ``(min_x, min_y, max_x, max_y)`` in drawing coordinates.
_Box: TypeAlias = tuple[float, float, float, float]

#: The supply abbreviations recognised by default, after :func:`supply_key`: IA, PA, NS and GS
#: (pneumatic supply), ES (electric power supply) and HS (hydraulic power supply) from
#: ANSI/ISA-5.1-2009 Table 5.3.2; AS (air supply), SS (steam) and WS (water), the forms of the
#: 1984 edition, section 6.2, p. 28 (``isa-51-1984`` in ``docs/sources.md``). The 2009 table does
#: not list these three.
BUILTIN_SUPPLY_TEXTS: tuple[str, ...] = ("AS", "ES", "GS", "HS", "IA", "NS", "PA", "SS", "WS")
#: The largest distance from a line end to a text's box, in heights of that text.
DISTANCE_IN_TEXT_HEIGHTS = 2.0
#: A drawn end is at an object when its distance to the object's box is at most this share of the
#: other end's distance.
CLEARLY_NEARER = 0.5
#: The value the recogniser puts into the signature (member ``openEnd`` of ``recognised``).
RECOGNISED_VALUE = "instrument-supply"

#: The two ends of a drawn line: ``start`` is its first point, ``end`` its last.
Side: TypeAlias = Literal["start", "end"]
#: The classes whose own texts are instrument tags (the bubble), as the drawing model names them.
TAGGED_CLASSES = frozenset({"ProcessInstrumentationFunction"})

_NUMBER = r"\d+(?:[.,]\d+)?"
#: A supply level: a number, or a range, with a unit of pressure or voltage (``70 psig``,
#: ``24 V DC``). A number without a unit is no level: ``HS-101`` is far more often a tag.
_LEVEL = (
    rf"\(?{_NUMBER}(?:\s*-\s*{_NUMBER})?\s*"
    r"(?:psi[ga]?|[mk]?bar\s?(?:[ga]|\([ga]\))?|[kM]?Pa\s?(?:[ga]|\([ga]\))?|kgf?/cm[2\u00b2]"
    r"|k?V\s?(?:AC|DC)?(?:\s*,?\s*\d+\s*Hz)?)\)?"
)
_SUPPLY_TEXT = re.compile(
    rf"(?P<name>[A-Z]+(?:[/.][A-Z]+)*)\.?(?:[\s\-]*{_LEVEL})?", re.IGNORECASE | re.ASCII
)


def supply_key(text: str) -> str:
    """The abbreviation of a text that is an abbreviation, alone or with a supply level: upper
    case, without ``/`` and ``.``; ``""`` for any other text."""
    match = _SUPPLY_TEXT.fullmatch(text.strip())
    if match is None:
        return ""
    return match.group("name").upper().replace("/", "").replace(".", "")


def text_key(text: str) -> str:
    """The comparable form of a whole text: upper case, without ``/`` and ``.``, its words joined
    by one space. A user's supply text matches a drawn text on this form."""
    return " ".join(text.upper().replace("/", "").replace(".", "").split())


@dataclass(frozen=True, slots=True)
class SupplyKeys:
    """What makes a text a supply text: its abbreviation (:func:`supply_key`) is one of ``words``
    (the built-in abbreviations), or the whole text (:func:`text_key`) is one of ``texts`` (the
    user's ``supply_texts``)."""

    words: frozenset[str] = frozenset()
    texts: frozenset[str] = frozenset()

    def matches(self, text: str, *, tag: bool = False) -> bool:
        """Whether ``text`` is a supply text. A ``tag``, a text of an instrument's own bubble,
        is one only when the user lists it."""
        return (not tag and supply_key(text) in self.words) or text_key(text) in self.texts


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


def chain_ends(lines: Iterable[tuple[Point, ...]], side: Side | None = None) -> list[Point]:
    """The end points that only one polyline has: the open ends of the drawn chain; with ``side``
    only those that are the first point (``start``) or the last point (``end``) of a polyline."""
    counts: dict[tuple[float, float], int] = {}
    sides: dict[tuple[float, float], Side] = {}
    for points in lines:
        if len(points) < 2:
            continue
        ends: tuple[tuple[Side, Point], ...] = (("start", points[0]), ("end", points[-1]))
        for name, end in ends:
            key = (round(end[0], 6), round(end[1], 6))
            sides.setdefault(key, name)
            counts[key] = counts.get(key, 0) + 1
    return [
        key for key, name in sides.items() if counts[key] == 1 and (side is None or side == name)
    ]


def _texts(drawing: DrawingModel) -> Iterator[tuple[str, _Box, float, bool]]:
    """Every drawn text as ``(text, box, height, tag)`` in drawing coordinates; ``tag`` says
    whether it is a text of an instrument's own bubble."""
    tagged = {e.element_id for e in drawing.elements if e.tag in TAGGED_CLASSES}
    for item in drawing.items:
        for text, box, height in _item_texts(drawing, item):
            yield text, box, height, item.owner in tagged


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
        self._boxes: dict[str, _Box] = {
            e.element_id: (e.box.min_x, e.box.min_y, e.box.max_x, e.box.max_y)
            for e in drawing.elements
            if e.how == "own" and e.box is not None
        }
        texts: list[tuple[str, _Box, float]] = []
        for text, box, height, tag in _texts(drawing):
            limit = DISTANCE_IN_TEXT_HEIGHTS * height
            if height > 0 and _finite(*box, limit) and keys.matches(text, tag=tag):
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

    def _missing_ends(self, element_id: str, side: Side, present: Sequence[str]) -> list[Point]:
        """The drawn ends at the logical end ``side``, which has no object: the end away from the
        objects ``present`` at the other logical end, else the end that the drawing order gives."""
        lines = self._lines.get(element_id, ())
        ends = chain_ends(lines)
        boxes = [self._boxes[name] for name in present if name in self._boxes]
        if len(ends) == 2 and boxes and all(_finite(*end) for end in ends):
            first, last = (min(_distance(end, box) for box in boxes) for end in ends)
            if first != last and min(first, last) <= CLEARLY_NEARER * max(first, last):
                return [ends[1] if first < last else ends[0]]
        return chain_ends(lines, side)

    def texts_at_open_ends(
        self, element_id: str, side: Side | None = None, present: Sequence[str] = ()
    ) -> tuple[str, ...]:
        """The supply texts next to an open end of the element's drawn line, sorted and unique.

        ``side`` limits them to the logical start or end, the one without an object; ``present``
        names the objects at the other one, which tell the two drawn ends apart."""
        if side is None:
            ends = chain_ends(self._lines.get(element_id, ()))
        else:
            ends = self._missing_ends(element_id, side, present)
        found: set[str] = set()
        for end in ends:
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

    ``keys`` are :class:`SupplyKeys`, or abbreviations in the form of
    :func:`supply_key`. The result is empty when the element has no drawn polyline or no supply
    text is near an end. For many look-ups on one drawing, build one :class:`SupplyIndex`.
    """
    chosen = keys if isinstance(keys, SupplyKeys) else SupplyKeys(words=frozenset(keys))
    return SupplyIndex(drawing, chosen).texts_at_open_ends(element_id)
