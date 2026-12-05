"""The public DEXPI 1.3 examples: the three graphics files render, the others are empty.

Counts from the research note ``docs/research/proteus-graphics.md`` section 1.1.
"""

from __future__ import annotations

import pytest
from drawing_helpers import GRAPHICS_FILES, PUBLIC

from dexpi_kg.drawing.reader import read_drawing_file
from dexpi_kg.drawing.svg import render_svg

PLACED = {"C01V04-VER.EX01.xml": 62, "C02V03-VER.EX02.xml": 32, "C03V04-VER.EX02.xml": 15}
CATALOGUE = {"C01V04-VER.EX01.xml": 24, "C02V03-VER.EX02.xml": 14, "C03V04-VER.EX02.xml": 13}
ALL_FILES = sorted(path.name for path in PUBLIC.glob("*.xml"))


def test_the_public_set_is_there() -> None:
    assert len(ALL_FILES) == 35
    assert set(GRAPHICS_FILES) <= set(ALL_FILES)


@pytest.mark.parametrize("name", GRAPHICS_FILES)
def test_graphics_file_renders_and_is_deterministic(name: str) -> None:
    path = PUBLIC / name
    first, second = read_drawing_file(path), read_drawing_file(path)
    assert first == second
    assert first.has_graphics
    assert not first.problem
    assert first.sheet.from_extent
    assert sum(1 for item in first.items if item.placement) == PLACED[name]
    assert not any(item.missing for item in first.items)
    assert len(first.catalogue) == CATALOGUE[name]
    assert first.not_drawn == ()
    svg = render_svg(first)
    assert svg == render_svg(second)
    assert svg.count('<g class="symbol') == PLACED[name]
    assert "<script" not in svg
    assert "href" not in svg


@pytest.mark.parametrize("name", GRAPHICS_FILES)
def test_inline_svg_carries_no_web_address(name: str) -> None:
    svg = render_svg(read_drawing_file(PUBLIC / name), standalone=False)
    assert "http" not in svg
    assert 'xmlns="http://www.w3.org/2000/svg"' in render_svg(read_drawing_file(PUBLIC / name))


@pytest.mark.parametrize("name", [n for n in ALL_FILES if n not in GRAPHICS_FILES])
def test_files_without_graphics_give_an_empty_sheet(name: str) -> None:
    model = read_drawing_file(PUBLIC / name)
    assert not model.has_graphics
    assert not model.problem
    assert model.items == ()
    assert model.catalogue == {}
    assert model.elements, "the elements are still listed"
    assert "dexpi-empty" in render_svg(model)


def test_mirrored_safety_valve_is_placed_mirrored() -> None:
    model = read_drawing_file(PUBLIC / "C01V04-VER.EX01.xml")
    mirrored = [item for item in model.items if item.placement and item.placement.mirrored]
    assert len(mirrored) == 1
    placement = mirrored[0].placement
    assert placement is not None
    assert placement.location == (269.0, 203.0)
