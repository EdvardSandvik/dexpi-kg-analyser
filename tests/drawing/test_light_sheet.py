"""The "Light sheet" switch of ``drawing.html`` for files that declare a dark sheet.

Files exported from some drawing tools declare a dark sheet with bright lines meant for it. The
page draws them as declared and offers a switch to a white sheet with the light colours darkened
(keeping their hue). Checked here: which sheets count as dark, the colour table, and that a light
sheet gets no switch. The switch itself was checked in headless Chrome.
"""

from __future__ import annotations

import colorsys
from pathlib import Path

import pytest
from drawing_helpers import plant, polyline, read

from dexpi_kg.drawing import PageOptions
from dexpi_kg.drawing.page import (
    LIGHT_SHEET_LIMIT,
    build_page_data,
    has_dark_sheet,
    light_colour,
    light_colours,
    luminance,
)

DARK = '<Presentation R="0.129" G="0.157" B="0.188"/>'


def coloured(r: float, g: float, b: float) -> str:
    return f'<Presentation R="{r}" G="{g}" B="{b}" LineType="0" LineWeight="0.5"/>'


def hue(colour: str) -> float:
    red, green, blue = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    return colorsys.rgb_to_hls(red, green, blue)[0]


def dark_plant(body: str) -> str:
    return plant(body).replace('<Presentation R="1" G="1" B="1"/>', DARK, 1)


def test_luminance_of_white_and_black() -> None:
    assert luminance("#ffffff") == pytest.approx(1.0)
    assert luminance("#000000") == 0.0


@pytest.mark.parametrize("colour", ["#000000", "#0000ff", "#c80000", "#00008b"])
def test_colours_that_stand_out_on_white_are_kept(colour: str) -> None:
    assert light_colour(colour) == colour


@pytest.mark.parametrize("colour", ["#ffff00", "#00ff00", "#00ffff", "#ff7f50"])
def test_bright_colours_are_darkened_with_the_same_hue(colour: str) -> None:
    swapped = light_colour(colour)
    assert luminance(swapped) <= LIGHT_SHEET_LIMIT
    assert hue(swapped) == pytest.approx(hue(colour), abs=0.02)


@pytest.mark.parametrize("colour", ["#ffffff", "#e0e0e0"])
def test_light_greys_become_black(colour: str) -> None:
    assert light_colour(colour) == "#000000"


def test_dark_sheet_gets_the_switch_and_a_table_of_the_changed_colours(tmp_path: Path) -> None:
    body = (
        f'<Equipment ID="E-1">{polyline((1, 1), (9, 9), presentation=coloured(1, 1, 0))}'
        f"{polyline((1, 9), (9, 1), presentation=coloured(0, 0, 1))}"
        f"{polyline((5, 1), (5, 9), presentation=coloured(1, 1, 1))}</Equipment>"
    )
    model = read(tmp_path, dark_plant(body))
    assert model.sheet.background == "#212830"
    assert has_dark_sheet(model)
    table = light_colours(model)
    assert set(table) == {"#ffff00", "#ffffff"}  # blue already stands out on white
    assert table["#ffffff"] == "#000000"
    meta = build_page_data(model, None, {}, PageOptions())["meta"]
    assert meta["darkSheet"] is True
    assert meta["lightColours"] == table


def test_light_sheet_gets_no_switch(tmp_path: Path) -> None:
    line = polyline((1, 1), (9, 9), presentation=coloured(1, 1, 0))
    body = f'<Equipment ID="E-1">{line}</Equipment>'
    model = read(tmp_path, plant(body))
    assert not has_dark_sheet(model)
    meta = build_page_data(model, None, {}, PageOptions())["meta"]
    assert meta["darkSheet"] is False
    assert meta["lightColours"] == {}
