"""The element in focus is easy to find on the drawing; the graph's path too.

A wide outline in the focus colour on copies of the element's own primitives, a short pulse of the
dashed box when the focus changes, two lines through the element to the sheet edges that fade after
a moment, and a view that keeps its zoom and only pans to the element once an element has been
framed. Inside the side-by-side page the drawing also shows the path found in the graph pane. The
drawing script's own functions are run with Node.js against small stand-ins (skipped when Node.js
is not installed); the page markup and the style sheet are checked as text. The browser behaviour
was checked by hand.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest
from drawing_helpers import PUBLIC, ROOT

from dexpi_kg.drawing.page import render_drawing_page
from dexpi_kg.drawing.reader import read_drawing_file

TEMPLATES = ROOT / "src" / "dexpi_kg" / "drawing" / "templates"
SCRIPT = (TEMPLATES / "drawing.js").read_text(encoding="utf-8")
STYLE = (TEMPLATES / "drawing.css").read_text(encoding="utf-8")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def _function(name: str) -> str:
    match = re.search(rf"\n  function {name}\(.*?\n  \}}\n", SCRIPT, re.S)
    assert match is not None, name
    return match.group(0)


STAGE = r"""
var MARGIN = 0.15;
var sheet = { x: 0, y: 0, w: 1000, h: 800 };
var view = { x: 0, y: 0, w: 1000, h: 800 };
var framed = false;
function fitTo(x, y, w, h) { view = { x: x, y: y, w: w, h: h }; }
"""


def bring(steps: list[list[list[float]]]) -> list[dict[str, Any]]:
    """Run bringIntoView(focusBox, union) for each step and record the view and ``framed``."""
    assert NODE is not None
    program = (
        STAGE
        + _function("bringIntoView")
        + "var out = JSON.parse(process.argv[process.argv.length - 1]).map(function (s) {"
        " bringIntoView(s[0], s[1]); return { view: view, framed: framed }; });"
        " process.stdout.write(JSON.stringify(out));"
    )
    result = subprocess.run(
        [NODE, "-e", program, "--", json.dumps(steps)],
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    out: list[dict[str, Any]] = json.loads(result.stdout)
    return out


@needs_node
def test_the_first_element_is_framed_with_its_neighbours_then_the_view_only_pans() -> None:
    small = [100.0, 100.0, 110.0, 120.0]
    neighbours = [80.0, 90.0, 200.0, 160.0]
    far = [600.0, 500.0, 620.0, 520.0]
    first, second = bring([[small, neighbours], [far, far]])
    assert first["framed"] is True
    # framed with the neighbours and a margin of 15 % of the larger side plus 1 % of the sheet
    margin = 120 * 0.15 + 1000 * 0.01
    assert first["view"] == pytest.approx(
        {"x": 80 - margin, "y": 90 - margin, "w": 120 + 2 * margin, "h": 70 + 2 * margin}
    )
    # the next element is centred at the same zoom
    assert second["view"]["w"] == pytest.approx(first["view"]["w"])
    assert second["view"]["h"] == pytest.approx(first["view"]["h"])
    assert second["view"]["x"] + second["view"]["w"] / 2 == pytest.approx(610)
    assert second["view"]["y"] + second["view"]["h"] / 2 == pytest.approx(510)


@needs_node
def test_an_element_larger_than_the_view_is_fitted() -> None:
    small = [100.0, 100.0, 110.0, 120.0]
    large = [0.0, 0.0, 900.0, 700.0]
    _, after = bring([[small, small], [large, large]])
    assert after["view"]["w"] > 900
    assert after["view"]["h"] > 700


@needs_node
def test_the_focus_marks_restart_and_cross_the_whole_sheet() -> None:
    assert NODE is not None
    program = (
        STAGE
        + r"""
function mark() {
  var classes = {}, attrs = {};
  return { attrs: attrs, classes: classes,
    setAttribute: function (k, v) { attrs[k] = String(v); },
    getBoundingClientRect: function () { return {}; },
    classList: { add: function (c) { classes[c] = true; },
      remove: function (c) { delete classes[c]; } } };
}
var box = mark(), crossH = mark(), crossV = mark();
"""
        + _function("markFocus")
        + "markFocus([100, 200, 140, 260]);"
        " process.stdout.write(JSON.stringify("
        "[box.classes, crossH.attrs, crossV.attrs, crossH.classes]));"
    )
    result = subprocess.run(
        [NODE, "-e", program], capture_output=True, text=True, check=True, timeout=60
    )
    box, horizontal, vertical, classes = json.loads(result.stdout)
    assert box == {"pulse": True}
    assert horizontal == {
        "x1": "0",
        "x2": "1000",
        "y1": "230",
        "y2": "230",
        "visibility": "visible",
    }
    assert vertical == {"y1": "0", "y2": "800", "x1": "120", "x2": "120", "visibility": "visible"}
    assert classes == {"shown": True}


def test_the_outline_copies_drop_identifiers_and_take_no_clicks() -> None:
    outline = _function("outline")
    assert "list.slice(0, HALO_LIMIT)" in outline
    assert "node.localName === 'text'" in outline  # no stroke on text
    assert "['data-owner', 'data-annotation', 'id', 'class']" in outline
    assert "#focus-halo, #near-halo, #path-halo { pointer-events: none; }" in STYLE
    assert "svg.dimmed" not in STYLE  # no fading
    assert "svg.pathing" not in STYLE
    assert "opacity: 0.18" not in STYLE
    assert "vector-effect: non-scaling-stroke;" in STYLE
    clear = _function("clearHighlight")
    assert "box.classList.remove('pulse');" in clear
    assert "while (halo.firstChild) { halo.removeChild(halo.firstChild); }" in clear


def test_the_animations_are_short_and_respect_reduced_motion() -> None:
    assert "#focus-box.pulse { animation: focus-pulse 0.5s ease-in-out 3; }" in STYLE
    assert ".overlay line.cross.shown { animation: cross-fade 3.5s ease-in forwards; }" in STYLE
    reduced = STYLE[STYLE.index("@media (prefers-reduced-motion: reduce)") :]
    assert "animation: none" in reduced


def test_the_overlay_holds_the_outline_the_lines_and_the_box() -> None:
    page = render_drawing_page(read_drawing_file(PUBLIC / "C01V04-VER.EX01.xml"), None)
    overlay = page[page.index('<g class="overlay">') :]
    overlay = overlay[: overlay.index("</svg>")]
    order = [
        overlay.index(f'id="{name}"')
        for name in ("path-halo", "focus-halo", "cross-h", "cross-v", "focus-box")
    ]
    assert order == sorted(order)


def test_the_drawing_takes_the_path_only_from_the_side_by_side_page() -> None:
    listener = SCRIPT[SCRIPT.index("window.addEventListener('message'") :]
    listener = listener[: listener.index("});") + 3]
    assert "event.source !== window.parent || window.parent === window" in listener
    assert "message.type === 'dexpi-kg-path' && Array.isArray(message.nodes)" in listener
    assert "typeof n === 'string' && n" in listener
    show = _function("showPath")
    assert "pathing" not in show
    assert "dimmed" not in SCRIPT
    assert "framed = true;" in show
    assert ".content > .onpath, .content > .onpath * { stroke: #e69f00; }" in STYLE


def test_the_halo_of_the_neighbours_lies_under_the_drawing_and_keeps_their_colours() -> None:
    page = render_drawing_page(read_drawing_file(PUBLIC / "C01V04-VER.EX01.xml"), None)
    assert page.index('id="near-halo"') < page.index('<g class="content"')
    assert "stroke: #000000;" not in STYLE.split("#focus-box")[0].split("the highlight")[1]
    assert "#near-halo * { stroke: #56b4e9 !important;" in STYLE
    assert "are drawn in black" not in SCRIPT


def test_only_the_drawing_of_a_node_itself_is_highlighted() -> None:
    body = _function("nodeEntries")
    assert "OWN_PLACE[element.how]" in body
    assert "pipeSegment" in body  # a pipe is drawn as the centre line of its segment
    assert "OWN_PLACE = { own: true, label: true, children: true }" in SCRIPT
