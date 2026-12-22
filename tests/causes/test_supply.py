"""The recogniser ``instrument-supply`` on the shared drawing model (record 0013, decision 6)."""

from __future__ import annotations

import pytest

from dexpi_kg.causes.supply import (
    BUILTIN_SUPPLY_TEXTS,
    chain_ends,
    supply_key,
    supply_texts_at_open_ends,
)
from dexpi_kg.drawing.model import Box, DrawingModel, Item, Primitive, Sheet, Style, Transform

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
    ],
)
def test_supply_key(text: str, key: str) -> None:
    assert supply_key(text) == key


def test_the_isa_abbreviations_are_built_in_and_a_converter_is_not() -> None:
    assert {"IA", "PA", "NS", "GS", "ES", "HS", "AS"} <= KEYS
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
