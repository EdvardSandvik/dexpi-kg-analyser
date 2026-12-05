"""Two counts in the drawing page's "Not drawn or drawn simplified" list.

- A placed element whose shape-catalogue entry has no geometry draws nothing. It is counted, it is
  located at its placement position (so the focus marks show it), and it gets an empty box there
  that can be clicked. An element that draws itself (its own lines or texts) is drawn by those,
  with no box and no count.
- A text whose string holds the two characters backslash and n is drawn exactly as written (user
  decision 2026-10-20) and counted.

Synthetic files only.
"""

from __future__ import annotations

from pathlib import Path

from drawing_helpers import ROOT, plant, polyline, position, read, text

from dexpi_kg.drawing import render_drawing_page
from dexpi_kg.drawing.model import Box
from dexpi_kg.drawing.page import legend_section
from dexpi_kg.drawing.reader import EMPTY_SYMBOL, LINE_BREAK, LITERAL_BREAK, MIN_BOX_SHARE
from dexpi_kg.drawing.svg import render_svg

#: One catalogue entry with geometry and one without any.
CATALOGUE = (
    f'<Equipment ComponentName="ARROW">{polyline((0, 0), (1, 0))}</Equipment>'
    '<Equipment ComponentName="BLANK"><GenericAttributes/></Equipment>'
)


def _placed(element_id: str, name: str, x: float, y: float) -> str:
    return f'<Equipment ID="{element_id}" ComponentName="{name}">{position(x, y)}</Equipment>'


def _blank_plant() -> str:
    body = (
        _placed("E-1", "ARROW", 10, 10)
        + _placed("E-2", "BLANK", 40, 20)
        + _placed("E-3", "BLANK", 60, 30)
    )
    return plant(body, catalogue=CATALOGUE)


def test_a_symbol_without_geometry_is_counted(tmp_path: Path) -> None:
    model = read(tmp_path, _blank_plant())
    assert dict(model.not_drawn) == {EMPTY_SYMBOL: 2}
    page = render_drawing_page(model, None)
    assert f"{EMPTY_SYMBOL}: 2" in page
    assert "symbol in the shape catalogue has no geometry" in page


def test_an_element_with_an_empty_symbol_is_located_at_its_position(tmp_path: Path) -> None:
    model = read(tmp_path, _blank_plant())
    located = {element.element_id: element for element in model.elements}
    blank = located["E-2"]
    assert blank.how == "own"
    assert blank.box is not None
    minimum = 100 * MIN_BOX_SHARE  # the sheet is 100 by 50
    assert blank.box == Box(40 - minimum / 2, 20 - minimum / 2, 40 + minimum / 2, 20 + minimum / 2)
    item = next(item for item in model.items if item.owner == "E-2")
    assert not item.missing
    assert item.box == Box(40, 20, 40, 20)


def test_an_empty_symbol_gets_an_empty_box_that_can_be_clicked(tmp_path: Path) -> None:
    svg = render_svg(read(tmp_path, _blank_plant()))
    assert svg.count('class="symbol empty"') == 2
    blank = '<g class="symbol empty" data-owner="E-2" data-symbol="BLANK">'
    assert blank + '<rect class="empty-box"' in svg
    assert 'pointer-events="all"' in svg
    assert "transform" not in svg.split('data-owner="E-2"')[1].split("</g>")[0]
    # the symbol with geometry is drawn as before, and nothing is drawn as a cross
    assert 'class="symbol" data-owner="E-1" data-symbol="ARROW" transform="matrix(' in svg
    assert "symbol missing" not in svg


def test_an_element_that_draws_itself_gets_no_box_and_no_count(tmp_path: Path) -> None:
    body = (
        '<Equipment ID="E-1" ComponentName="BLANK">'
        + position(40, 20)
        + polyline((35, 15), (45, 25))
        + "</Equipment>"
        + '<Equipment ID="E-2" ComponentName="BLANK">'
        + position(60, 30)
        + '<Label ID="L-1" ComponentName="BLANK">'
        + position(60, 35)
        + text("E-2", 60, 35)
        + "</Label></Equipment>"
    )
    model = read(tmp_path, plant(body, catalogue=CATALOGUE))
    # E-1 draws its own line and L-1 its own text; E-2's only text belongs to its label L-1
    assert dict(model.not_drawn) == {EMPTY_SYMBOL: 1}
    assert [item.owner for item in model.items if item.symbol == "BLANK"] == ["E-2"]
    located = {element.element_id: element for element in model.elements}
    assert located["E-1"].how == "own"
    assert located["E-1"].box is not None
    assert located["E-1"].box.min_x <= 35
    svg = render_svg(model)
    assert svg.count('class="symbol empty"') == 1
    assert 'class="symbol empty" data-owner="E-2"' in svg
    assert 'class="primitive" data-owner="E-1"' in svg
    assert "symbol missing" not in svg


def test_the_legend_explains_the_empty_box() -> None:
    legend = legend_section()
    assert "Small dotted box: an element whose symbol in the shape catalogue has no geometry" in (
        legend
    )


def test_the_empty_box_is_shown_only_for_the_focus_its_neighbours_and_a_path() -> None:
    style = (ROOT / "src" / "dexpi_kg" / "drawing" / "templates" / "drawing.css").read_text(
        encoding="utf-8"
    )
    assert ".content .empty-box {\n  stroke: none;" in style
    for state in ("focus", "near", "onpath"):
        assert f".content > .{state} .empty-box {{ stroke:" in style


def test_a_literal_backslash_n_is_counted_and_drawn_as_written(tmp_path: Path) -> None:
    body = (
        '<Equipment ID="E-1">'
        + text(r"P-101\nA", 10, 10)
        + text(r"\n", 10, 20)
        + text("plain", 10, 30)
        + "</Equipment>"
    )
    model = read(tmp_path, plant(body))
    assert dict(model.not_drawn) == {LITERAL_BREAK: 2}
    texts = [item.primitive.text for item in model.items if item.primitive]
    assert texts == [r"P-101\nA", r"\n", "plain"]
    page = render_drawing_page(model, None)
    assert "texts with a literal \\n instead of a line break (drawn as written): 2" in page
    assert ">P-101\\nA</text>" in render_svg(model)


def test_a_real_line_break_is_not_counted_as_a_literal_one(tmp_path: Path) -> None:
    body = '<Equipment ID="E-1">' + text("P-101&#10;A", 10, 10) + "</Equipment>"
    model = read(tmp_path, plant(body))
    assert dict(model.not_drawn) == {LINE_BREAK: 1}
