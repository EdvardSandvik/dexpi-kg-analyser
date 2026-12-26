"""The recogniser ``instrument-supply`` on the shared drawing model (record 0013, decision 6)."""

from __future__ import annotations

import math
import random
from collections.abc import Iterator
from dataclasses import replace

import pytest

from dexpi_kg.causes import assign_causes, supply
from dexpi_kg.causes.grouping import CauseContext
from dexpi_kg.causes.supply import (
    BUILTIN_SUPPLY_TEXTS,
    DISTANCE_IN_TEXT_HEIGHTS,
    SupplyIndex,
    SupplyKeys,
    chain_ends,
    supply_key,
    supply_texts_at_open_ends,
    text_key,
)
from dexpi_kg.drawing.model import (
    Box,
    DrawingModel,
    Item,
    Located,
    Primitive,
    Sheet,
    Style,
    Transform,
)
from dexpi_kg.model.findings import Finding, FindingLocation

KEYS = frozenset(BUILTIN_SUPPLY_TEXTS)


def line(owner: str, *points: tuple[float, float]) -> Item:
    return Item(
        owner=owner,
        annotation="",
        box=Box.around(list(points)),
        primitive=Primitive("polyline", Style(), points),
    )


def label(value: str, x: float, y: float, height: float = 2.5) -> Item:
    return Item(
        owner="",
        annotation="",
        box=Box(x, y, x + height * len(value) * 0.6, y + height),
        primitive=Primitive("text", Style(), ((x, y),), text=value, height=height),
    )


def drawing(
    *items: Item, catalogue: dict[str, tuple[Primitive, ...]] | None = None
) -> DrawingModel:
    return DrawingModel(
        has_graphics=True,
        sheet=Sheet(Box(0, 0, 200, 100)),
        items=items,
        catalogue=catalogue or {},
    )


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("A/S", "AS"),
        ("AS", "AS"),
        ("  i.a. ", "IA"),
        ("IA-7 barg", "IA"),
        ("HS 70 psig", "HS"),
        ("I/P", "IP"),
        ("HYD/S", "HYDS"),
        ("", ""),
        # the examples of the standard and the usual spellings of a level
        ("PA-70 kPa", "PA"),
        ("NS-150 PSIG", "NS"),
        ("IA 3.5-7 bar(g)", "IA"),
        ("AS (7 barg)", "AS"),
        ("ES 24 V DC", "ES"),
        ("ES-230VAC 50 Hz", "ES"),
        # a tag, a material, a note: the first word is not enough
        ("HS-101", ""),
        ("WS-12", ""),
        ("AS-100", ""),
        ("SS 316", ""),
        ("SS 316 L", ""),
        ("AS BUILT", ""),
        ("PA HIGH", ""),
        ("70 psig", ""),
    ],
)
def test_supply_key(text: str, key: str) -> None:
    assert supply_key(text) == key


def test_the_isa_abbreviations_are_built_in_and_a_converter_is_not() -> None:
    assert {"IA", "PA", "NS", "GS", "ES", "HS", "AS", "SS", "WS"} == KEYS
    assert "IP" not in KEYS


def test_chain_ends_leave_out_shared_points() -> None:
    ends = chain_ends([((0, 0), (10, 0)), ((10, 0), (10, 10)), ((5, 5),)])
    assert ends == [(0.0, 0.0), (10.0, 10.0)]


def test_a_supply_text_next_to_an_open_end_is_found() -> None:
    model = drawing(line("SL-1", (0, 0), (20, 0)), label("A/S", 21, -1))
    assert supply_texts_at_open_ends(model, "SL-1", KEYS) == ("A/S",)


def test_a_text_farther_than_two_text_heights_is_not() -> None:
    model = drawing(line("SL-1", (0, 0), (20, 0)), label("A/S", 25.1, 0))
    assert supply_texts_at_open_ends(model, "SL-1", KEYS) == ()
    near = drawing(line("SL-1", (0, 0), (20, 0)), label("A/S", 24.9, 0))
    assert supply_texts_at_open_ends(near, "SL-1", KEYS) == ("A/S",)


def test_the_distance_scales_with_the_text_so_the_unit_does_not_matter() -> None:
    metres = drawing(line("SL-1", (0, 0), (0.02, 0)), label("A/S", 0.0249, 0, height=0.0025))
    assert supply_texts_at_open_ends(metres, "SL-1", KEYS) == ("A/S",)


def test_a_text_that_is_not_a_supply_text_is_ignored() -> None:
    model = drawing(line("SL-1", (0, 0), (20, 0)), label("FO", 21, 0), label("I/P", 21, 1))
    assert supply_texts_at_open_ends(model, "SL-1", KEYS) == ()


@pytest.mark.parametrize("value", ["HS-101", "SS 316", "AS BUILT"])
def test_a_text_that_only_begins_like_a_supply_is_ignored(value: str) -> None:
    model = drawing(line("SL-1", (0, 0), (20, 0)), label(value, 21, 0))
    assert supply_texts_at_open_ends(model, "SL-1", KEYS) == ()


def test_the_letters_in_an_instrument_bubble_are_a_tag() -> None:
    bubble = replace(label("HS", 21, 0), owner="PIF-1")
    items = (line("SL-1", (0, 0), (20, 0)), bubble)
    located = Located("PIF-1", "ProcessInstrumentationFunction", "own", bubble.box)
    model = replace(drawing(*items), elements=(located,))
    assert supply_texts_at_open_ends(model, "SL-1", KEYS) == ()
    listed = SupplyKeys(words=KEYS, texts=frozenset({text_key("HS")}))
    assert supply_texts_at_open_ends(model, "SL-1", listed) == ("HS",)
    # the same text on the line itself is a supply text
    own = replace(model, items=(items[0], replace(bubble, owner="SL-1")))
    assert supply_texts_at_open_ends(own, "SL-1", KEYS) == ("HS",)


def test_the_two_ends_of_a_line_are_told_apart() -> None:
    lines = [((0, 0), (10, 0)), ((10, 0), (10, 10))]
    assert chain_ends(lines, "start") == [(0.0, 0.0)]
    assert chain_ends(lines, "end") == [(10.0, 10.0)]


@pytest.mark.parametrize(
    ("missing", "at_start", "recognised"),
    [
        (("logical end",), False, True),
        (("logical start",), True, True),
        (("logical end",), True, False),  # the supply text is at the connected end
        (("logical start",), False, False),
        (("logical start", "logical end"), False, False),  # the instrument is missing too
        ((), False, False),
    ],
)
def test_only_the_missing_end_is_explained_by_a_supply(
    missing: tuple[str, ...], at_start: bool, recognised: bool
) -> None:
    model = drawing(line("SL-1", (50, 0), (90, 0)), label("IA", 45 if at_start else 91, 0))
    finding = _signal_finding("SL-1", missing)
    assignment = assign_causes([finding], CauseContext(drawing_of=lambda _file: model))
    cause = assignment.causes[assignment.cause_of(finding)]
    assert cause.classification == ("expected" if recognised else "unclassified")


def _with_objects(model: DrawingModel, **boxes: Box) -> DrawingModel:
    located = tuple(
        Located(name, "ProcessInstrumentationFunction", "own", box) for name, box in boxes.items()
    )
    return replace(model, elements=located)


@pytest.mark.parametrize("backwards", [False, True])
@pytest.mark.parametrize("missing", ["logical end", "logical start"])
@pytest.mark.parametrize("text_at_instrument", [False, True])
def test_the_connected_instrument_tells_the_missing_end_whichever_way_the_line_is_drawn(
    backwards: bool, missing: str, text_at_instrument: bool
) -> None:
    points = ((50.0, 0.0), (70.0, 0.0), (90.0, 0.0))
    model = _with_objects(
        drawing(
            line("SL-1", *(reversed(points) if backwards else points)),
            label("IA", 45 if text_at_instrument else 91, 0),
        ),
        PIF=Box(40, -5, 50, 5),
    )
    asked = []

    def signal_ends_of(file: str, element: str, side: supply.Side) -> tuple[str, ...]:
        asked.append((file, element, side))
        return ("PIF",)

    finding = _signal_finding("SL-1", (missing,))
    context = CauseContext(drawing_of=lambda _file: model, signal_ends_of=signal_ends_of)
    assignment = assign_causes([finding], context)
    cause = assignment.causes[assignment.cause_of(finding)]
    assert cause.classification == ("unclassified" if text_at_instrument else "expected")
    assert asked == [("a.xml", "SL-1", "start" if missing == "logical end" else "end")]


def test_the_drawing_order_decides_when_the_instrument_does_not_tell_the_ends_apart() -> None:
    items = (line("SL-1", (50, 0), (90, 0)), label("IA", 91, 0))
    keys = SupplyKeys(words=KEYS)
    for elements in (
        (),  # the instrument has no geometry
        (Located("PIF", "ActuatingFunction", "parent", Box(88, -5, 92, 5)),),  # a borrowed place
        (Located("PIF", "ProcessInstrumentationFunction", "own", Box(40, -5, 95, 5)),),  # both
        (Located("PIF", "ProcessInstrumentationFunction", "own", Box(72, 9, 75, 12)),),  # neither
    ):
        index = SupplyIndex(replace(drawing(*items), elements=elements), keys)
        assert index.texts_at_open_ends("SL-1", "end", ("PIF",)) == ("IA",)
        assert index.texts_at_open_ends("SL-1", "start", ("PIF",)) == ()


def test_another_element_line_and_a_missing_line_find_nothing() -> None:
    model = drawing(line("SL-2", (0, 0), (20, 0)), label("A/S", 21, 0))
    assert supply_texts_at_open_ends(model, "SL-1", KEYS) == ()


def test_user_texts_extend_the_keys() -> None:
    model = drawing(line("SL-1", (0, 0), (20, 0)), label("HYD/S", 21, 0))
    assert supply_texts_at_open_ends(model, "SL-1", KEYS) == ()
    assert supply_texts_at_open_ends(model, "SL-1", KEYS | {"HYDS"}) == ("HYD/S",)


def test_texts_and_lines_of_placed_symbols_are_transformed() -> None:
    placement = Transform(location=(100, 50), angle=0)
    placed_line = Item(
        owner="SL-1",
        annotation="",
        box=None,
        primitive=Primitive("polyline", Style(), ((0, 0), (10, 0))),
        placement=placement,
    )
    symbol = Item(owner="", annotation="", box=None, placement=placement, symbol="SUPPLY")
    catalogue = {"SUPPLY": (Primitive("text", Style(), ((11, 0),), text="IA", height=2.5),)}
    model = drawing(placed_line, symbol, catalogue=catalogue)
    assert supply_texts_at_open_ends(model, "SL-1", KEYS) == ("IA",)
    placed_text = Item(
        owner="",
        annotation="",
        box=None,
        primitive=Primitive("text", Style(), ((11, 1),), text="NS-150 psig", height=2.5),
        placement=placement,
    )
    other = drawing(placed_line, placed_text)
    assert supply_texts_at_open_ends(other, "SL-1", KEYS) == ("NS-150 psig",)


# ------------------------------------------------------------------- user texts and the grid


def test_a_user_supply_text_matches_a_drawn_text_as_a_whole() -> None:
    keys = SupplyKeys(words=KEYS, texts=frozenset({text_key("HYD/S"), text_key("Air  set 2")}))
    for drawn, found in (
        ("hyd/s", True),
        ("HYD/S 5 bar", False),  # the first word alone does not match a user text
        ("AIR SET 2", True),
        ("Air", False),
        ("IA 7 barg", True),  # a built-in abbreviation takes a level
    ):
        model = drawing(line("SL-1", (0, 0), (20, 0)), label(drawn, 21, 0))
        assert bool(supply_texts_at_open_ends(model, "SL-1", keys)) is found, drawn


def _brute_force(model: DrawingModel, element: str, keys: SupplyKeys) -> tuple[str, ...]:
    """The recogniser without its index: every supply text against every open end."""
    lines = [
        item.primitive.points
        for item in model.items
        if item.owner == element and item.primitive and item.primitive.kind == "polyline"
    ]
    found = set()
    for end in chain_ends(lines):
        for item in model.items:
            p = item.primitive
            if p is None or p.kind != "text" or item.box is None or not keys.matches(p.text):
                continue
            box = item.box
            dx = max(box.min_x - end[0], 0.0, end[0] - box.max_x)
            dy = max(box.min_y - end[1], 0.0, end[1] - box.max_y)
            if math.hypot(dx, dy) <= DISTANCE_IN_TEXT_HEIGHTS * p.height:
                found.add(" ".join(p.text.split()))
    return tuple(sorted(found))


@pytest.mark.parametrize("seed", range(8))
def test_the_index_finds_what_a_comparison_with_every_text_finds(seed: int) -> None:
    rng = random.Random(seed)
    items: list[Item] = []
    for n in range(40):
        x, y = rng.uniform(0, 200), rng.uniform(0, 100)
        items.append(line(f"SL-{n % 12}", (x, y), (x + rng.uniform(-20, 20), y)))
    for _ in range(60):
        height = rng.choice((0.5, 2.5, 2.5, 4.0, 30.0))
        text = rng.choice(("IA", "A/S", "NS 7 bar", "I/P", "FT 101"))
        items.append(label(text, rng.uniform(0, 200), rng.uniform(0, 100), height))
    model = drawing(*items)
    keys = SupplyKeys(words=KEYS)
    index = SupplyIndex(model, keys)
    for n in range(12):
        assert index.texts_at_open_ends(f"SL-{n}") == _brute_force(model, f"SL-{n}", keys)


def test_texts_and_ends_without_a_finite_position_are_next_to_nothing() -> None:
    model = drawing(
        line("SL-1", (0, 0), (20, 0)),
        line("SL-2", (math.inf, 0), (20, 50)),
        label("IA", 21, 0, height=math.inf),
        label("AS", math.nan, 0),
        label("NS", 21, 50),
    )
    assert supply_texts_at_open_ends(model, "SL-1", KEYS) == ()
    assert supply_texts_at_open_ends(model, "SL-2", KEYS) == ("NS",)


class _CountingItems(tuple[Item, ...]):
    """The items of a drawing, counting how often they are read."""

    reads = 0

    def __iter__(self) -> Iterator[Item]:
        type(self).reads += 1
        return super().__iter__()


def _signal_finding(element: str, missing: tuple[str, ...] = ("logical end",)) -> Finding:
    return Finding(
        rule_id="DEXPI-CONF-035",
        rule_version="1.2.0",
        title="Signal line has no logical end",
        message="m",
        category="A",
        severity="minor",
        kind="heuristic",
        location=FindingLocation(file="a.xml", element_id=element),
        rationale="r",
        fix_hint="h",
        evidence={"missingEnds": missing},
    )


def test_a_drawing_is_read_once_for_all_its_findings() -> None:
    """The supply texts and lines of a drawing are collected once, and each end is compared with
    the texts near it only, so the work grows linearly with the drawing."""
    lines = 400
    items: list[Item] = []
    for n in range(lines):
        items.append(line(f"SL-{n}", (10.0 * n, 0), (10.0 * n, 5)))
        items.append(label("IA", 10.0 * n, 6))
    model = DrawingModel(
        has_graphics=True,
        sheet=Sheet(Box(0, 0, 10.0 * lines, 100)),
        items=_CountingItems(items),
    )
    findings = [_signal_finding(f"SL-{n}") for n in range(lines)]
    calls = 0
    real = supply._distance

    def counting(point: tuple[float, float], box: tuple[float, float, float, float]) -> float:
        nonlocal calls
        calls += 1
        return real(point, box)

    _CountingItems.reads = 0
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(supply, "_distance", counting)
        assignment = assign_causes(findings, CauseContext(drawing_of=lambda _file: model))
    causes = {assignment.cause_of(f) for f in findings}
    assert len(causes) == 1
    assert assignment.causes[causes.pop()].recognised_texts == ("IA",)
    assert _CountingItems.reads <= 4  # the comparison with every text read them once per finding
    assert calls <= 4 * 2 * lines  # and made lines * lines * 2 distance comparisons
