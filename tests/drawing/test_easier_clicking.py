"""Easier clicking in ``drawing.html``: a tolerant pick and a hover preview.

The pick's geometry (the grid, the distances and the order of the candidates) and the hover
preview are run with Node.js (skipped when it is not installed) against small stand-ins: a scene
in drawing units with a pipe, a valve on it, an instrument bubble, an equipment item and its
nozzle. The page markup and the style sheet are checked as text. The behaviour in a browser,
with the click and hover times, was checked by hand.
"""

# ruff: noqa: E501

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


def _section(start: str, end: str) -> str:
    return SCRIPT[SCRIPT.index(start) : SCRIPT.index(end)]


def _function(name: str) -> str:
    match = re.search(rf"\n  function {name}\(.*?\n  \}}\n", SCRIPT, re.S)
    assert match is not None, name
    return match.group(0)


GEOMETRY = _section(
    "  // ------------------------------------------------------------- tolerant pick: geometry",
    "  // ------------------------------------------------------------- tolerant pick: the drawing",
)
HOVER = _section(
    "  // ------------------------------------------------------------------ hover preview",
    "  // a click (or tap) selects the element it most likely means",
)
PAN = _section(
    "  // ---------------------------------------------------------------------------- pan and zoom",
    "  // ------------------------------------------------------------------------------- highlight",
)


def node(program: str) -> Any:
    assert NODE is not None
    done = subprocess.run(
        [NODE, "-e", program], capture_output=True, text=True, check=True, timeout=60
    )
    return json.loads(done.stdout)


# A scene in drawing units, seen at 10 screen pixels per unit: the pick radius of 8 pixels is
# 0.8 units and the area pad of 2 pixels 0.2 units.
SCENE = r"""
function has(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }
function shape(id, pts, closed, half, solid) {
  return { id: id, pts: pts, closed: !!closed, solid: !!solid, half: half || 0,
    box: (function () { var b = boxOf(pts); return [b[0] - (half || 0), b[1] - (half || 0), b[2] + (half || 0), b[3] + (half || 0)]; }()) };
}
function circle(cx, cy, r) { var p = []; for (var i = 0; i < 24; i += 1) { p.push(cx + r * Math.cos(i * Math.PI / 12), cy + r * Math.sin(i * Math.PI / 12)); } return p; }
var shapes = [
  // the pipe of segment S: a thin line from (0, 50) to (100, 50)
  shape('S', [0, 50, 100, 50], false, 0.05),
  // valve V on the pipe at x 40: a bow tie, drawn as an open polyline in a symbol group
  shape('V', [37, 48.5, 43, 51.5, 43, 48.5, 37, 51.5, 37, 48.5], false, 0.05),
  // instrument bubble B at (70, 30): two half circles, open, in a symbol group
  shape('B', circle(70, 30, 4).slice(0, 26), false, 0.02),
  shape('B', circle(70, 30, 4).slice(24).concat([74, 30]), false, 0.02),
  // its text: a solid box
  shape('B', [68, 29, 72, 29, 72, 31, 68, 31], true, 0, true),
  // equipment item E: a rectangle from (10, 0) to (30, 20); nozzle N on its right side
  shape('E', [10, 0, 30, 0, 30, 20, 10, 20, 10, 0], false, 0.1),
  shape('N', [30, 9, 33, 9, 33, 11, 30, 11], true, 0.05)
];
var areas = [
  { id: 'V', box: [37, 48.5, 43, 51.5] },          // the symbol group of the valve
  { id: 'B', box: [66, 26, 74, 34] },              // the symbol group of the bubble
  { id: 'B', box: [68, 29, 72, 31] },              // its text
  { id: 'E', box: [9.9, -0.1, 30.1, 20.1] },       // the symbol group of the equipment item
  { id: 'N', box: [29.95, 8.95, 33.05, 11.05] }    // the nozzle (a closed shape)
];
var index = makePickIndex(shapes, areas, 420 / 64);
function at(x, y, exact, scale) {
  var s = scale || 10;
  return choosePick(index, x, y, 8 / s, 2 / s, exact || '');
}
"""


def pick_cases(cases: list[list[Any]]) -> list[str]:
    body = (
        "var cases = " + json.dumps(cases) + ";"
        "process.stdout.write(JSON.stringify(cases.map(function (c) { return at(c[0], c[1], c[2], c[3]); })));"
    )
    out: list[str] = node(GEOMETRY + SCENE + body)
    return out


@needs_node
def test_a_click_inside_an_unfilled_symbol_selects_it() -> None:
    inside_bubble, inside_valve, inside_equipment = pick_cases(
        [[70, 33, "", 10], [38, 49.6, "", 10], [20, 10, "", 10]]
    )
    assert inside_bubble == "B"  # 1 unit (10 pixels) from the outline and off the text
    assert inside_valve == "V"
    assert inside_equipment == "E"


@needs_node
def test_a_click_a_few_pixels_beside_a_thin_line_selects_its_element() -> None:
    four, seven, eleven, zoomed_out = pick_cases(
        [
            [80, 50.05 + 0.4, "", 10],  # 4 pixels beside the drawn edge of the pipe
            [80, 49.95 - 0.7, "", 10],  # 7 pixels, the other side
            [80, 50.05 + 1.1, "", 10],  # 11 pixels: too far
            [80, 50.05 + 3.5, "", 1],  # 3.5 pixels at a scale of 1 pixel per unit
        ]
    )
    assert four == "S"
    assert seven == "S"
    assert eleven == ""
    assert zoomed_out == "S"  # the radius is in screen pixels, the same at every zoom level


@needs_node
def test_a_click_on_empty_paper_selects_nothing() -> None:
    assert pick_cases([[90, 10, "", 10], [50, 35, "", 10], [5, 30, "", 10]]) == ["", "", ""]


@needs_node
def test_the_most_specific_element_wins() -> None:
    valve_on_pipe, valve_line, nozzle, nozzle_on_outline, nearest = pick_cases(
        [
            [41, 50, "S", 10],  # the pipe is under the pointer, inside the valve: the valve
            [40, 50, "S", 10],  # the crossing of the bow tie on the pipe: the valve
            [31.5, 10, "", 10],  # on the nozzle, inside the equipment item's box: the nozzle
            [
                30,
                10,
                "E",
                10,
            ],  # the equipment item's outline under the pointer at the nozzle: the nozzle
            [60, 50.5, "", 10],  # near the pipe only: the pipe
        ]
    )
    assert valve_on_pipe == "V"
    assert valve_line == "V"
    assert nozzle == "N"
    assert nozzle_on_outline == "N"
    assert nearest == "S"


@needs_node
def test_the_nearest_wins_beside_two_lines_and_ties_go_by_identifier() -> None:
    body = r"""
function has(o, k) { return Object.prototype.hasOwnProperty.call(o, k); }
function line(id, y) { return { id: id, pts: [0, y, 10, y], closed: false, solid: false, half: 0, box: [0, y, 10, y] }; }
var near = makePickIndex([line('far', 0.6), line('close', 0.3)], [], 5);
var tie = makePickIndex([line('b', 0.5), line('a', -0.5)], [], 5);
process.stdout.write(JSON.stringify([choosePick(near, 5, 0, 0.8, 0.2, ''), choosePick(tie, 5, 0, 0.8, 0.2, '')]));
"""
    assert node(GEOMETRY + body) == ["close", "a"]


@needs_node
def test_the_arcs_of_the_page_are_read_without_the_browser() -> None:
    body = r"""
var half = pathPoints('M -3 3.75 A 3.75 3.75 0 0 1 -3 -3.75');
var radii = [];
for (var i = 0; i < half.length; i += 2) { radii.push(Math.hypot(half[i] + 3, half[i + 1])); }
var whole = pathPoints('M 5 0 A 5 5 0 0 1 -5 0 A 5 5 0 0 1 5 0');
process.stdout.write(JSON.stringify({ n: half.length / 2, radii: radii, end: half.slice(-2),
  whole: whole.length / 2,
  unknown: pathPoints('M 0 0 C 1 1 2 2 3 3'), loop: pathPoints('M 0 0 L 1 1 Z 4 4') }));
"""
    out = node(_function("arcPoints") + _function("pathPoints") + body)
    assert out["n"] == 17  # the start and 16 points along the arc
    assert all(r == pytest.approx(3.75, abs=1e-9) for r in out["radii"])
    assert out["end"] == pytest.approx([-3, -3.75])
    assert out["whole"] == 33
    assert out["unknown"] is None  # any other command: the browser samples the path
    assert out["loop"] is None  # numbers after Z do not loop for ever


# The hover preview with stand-ins: the drawing, the overlay group, the label and the frame queue.
HOVER_STAND_IN = r"""
var HALO_LIMIT = 400, drag = null, frames = [], listeners = {}, sent = 0, hash = '#node=x';
var data = { nodes: ['iri-S', 'iri-V'] };
var nodeOfId = { S: 0, V: 1 };
function list() { var kids = []; return { kids: kids, get firstChild() { return kids[0] || null; },
  appendChild: function (c) { kids.push(c); }, removeChild: function (c) { kids.splice(kids.indexOf(c), 1); } }; }
var classes = {};
var svg = { namespaceURI: 'svg', addEventListener: function (name, f) { listeners[name] = f; },
  getBoundingClientRect: function () { return { left: 0, top: 0, width: 800, height: 600 }; },
  classList: { add: function (c) { classes[c] = true; }, remove: function (c) { delete classes[c]; } } };
var hoverHalo = list(), label = { hidden: true, textContent: '', style: {} };
var untouched = { appendChild: function () { throw new Error('a halo was changed'); } };
var halo = untouched, nearHalo = untouched, pathHalo = untouched, routeMarks = untouched;
var document = {
  getElementById: function (id) { return id === 'hover-halo' ? hoverHalo : id === 'hover-label' ? label : null; },
  createElementNS: function (ns, name) { var a = {}; return { name: name, setAttribute: function (k, v) { a[k] = v; }, attrs: a }; }
};
var window = { requestAnimationFrame: function (f) { frames.push(f); },
  parent: { postMessage: function () { sent += 1; } }, location: { get hash() { return hash; }, set hash(v) { hash = v; } } };
// the pick: the left half of the drawing is the pipe S, the valve V around (500, 300), the rest paper
function pickAt(x, y) { return x < 400 ? 'S' : (Math.abs(x - 500) < 20 && Math.abs(y - 300) < 20 ? 'V' : ''); }
function pickShapes(id) { return id === 'S' ? [{ pts: [0, 50, 100, 50], closed: false }] : [{ pts: [1, 2, 3, 4, 5, 6], closed: true }, { pts: [0, 0, 1, 1], closed: false }]; }
function target(iri, i) { return { iri: iri, i: i }; }
function titleOf(t) { return t.iri === 'iri-S' ? 'S1 — PipingNetworkSegment' : 'C4 — BallValve'; }
function move(x, y, type) { listeners.pointermove({ pointerType: type || 'mouse', clientX: x, clientY: y, target: null }); }
function runFrames() { var now = frames; frames = []; now.forEach(function (f) { f(0); }); }
function state() { return { label: label.hidden ? null : label.textContent, outline: hoverHalo.kids.length,
  kinds: hoverHalo.kids.map(function (k) { return k.name; }), pickable: !!classes.pickable,
  frames: frames.length, sent: sent, hash: hash, style: Object.assign({}, label.style) }; }
"""


def hover(body: str) -> Any:
    return node(HOVER_STAND_IN + HOVER + body)


@needs_node
def test_the_hover_shows_the_outline_and_the_name_without_side_effects() -> None:
    out = hover(
        r"""
var steps = [];
move(100, 100); move(120, 110); move(130, 120);  // three moves before a frame
steps.push(state());
runFrames(); steps.push(state());
move(505, 300); runFrames(); steps.push(state());
move(700, 500); runFrames(); steps.push(state());
process.stdout.write(JSON.stringify(steps));
"""
    )
    queued, pipe, valve, paper = out
    assert queued["frames"] == 1  # at most one update per frame
    assert queued["label"] is None  # nothing before the frame
    assert queued["outline"] == 0
    assert pipe["label"] == "S1 — PipingNetworkSegment"
    assert pipe["outline"] == 1
    assert pipe["kinds"] == ["polyline"]
    assert pipe["pickable"] is True
    assert pipe["style"]["left"] == "144px"  # beside the pointer, in the left half
    assert valve["label"] == "C4 — BallValve"
    assert valve["kinds"] == ["polygon", "polyline"]
    assert valve["style"]["right"] == "305px"  # right half: to the left of the pointer
    assert valve["style"]["left"] == ""
    assert paper["label"] is None
    assert paper["outline"] == 0
    assert paper["pickable"] is False
    for step in out:
        assert step["sent"] == 0  # no message to view.html
        assert step["hash"] == "#node=x"  # the focus is unchanged


@needs_node
def test_drag_wheel_leave_and_touch_hide_the_preview() -> None:
    out = hover(
        r"""
function shown() { move(100, 100); runFrames(); return state().label !== null; }
var result = {};
result.before = shown();
drag = { moved: true }; move(110, 100); result.dragging = state(); runFrames(); result.dragFrame = state(); drag = null;
shown(); listeners.wheel({}); result.wheel = state(); runFrames(); result.wheelFrame = state();
shown(); listeners.pointerleave({}); result.leave = state();
shown(); move(100, 100, 'touch'); result.touch = state(); runFrames(); result.touchFrame = state();
drag = { moved: false }; result.pressed = shown(); drag = null;
process.stdout.write(JSON.stringify(result));
"""
    )
    assert out["before"] is True
    for name in ("dragging", "dragFrame", "wheel", "wheelFrame", "leave", "touch", "touchFrame"):
        assert out[name]["label"] is None, name
        assert out[name]["outline"] == 0, name
        assert out[name]["pickable"] is False, name
        assert out[name]["sent"] == 0, name
    assert out["pressed"] is True  # pressed but not yet dragging: the preview stays


@needs_node
def test_a_tap_or_a_click_hands_the_pointer_position_to_the_pick() -> None:
    stand_in = r"""
var MIN_VIEW = 0.02, sheet = { x: 0, y: 0, w: 420, h: 297 }, view = { x: 0, y: 0, w: 420, h: 297 }, framed = false;
var listeners = {}, picked = [];
var svg = { setAttribute: function () {}, addEventListener: function (name, f) { listeners[name] = f; },
  getBoundingClientRect: function () { return { left: 0, top: 0, width: 800, height: 500 }; },
  setPointerCapture: function () {}, classList: { add: function () {}, remove: function () {} } };
var window = { requestAnimationFrame: function () {} };
function pick(event) { picked.push([event.pointerType, event.clientX, event.clientY]); }
function pointer(type, x, y, kind) { listeners[type]({ type: type, button: 0, pointerId: 3, pointerType: kind, clientX: x, clientY: y, target: null }); }
"""
    body = r"""
pointer('pointerdown', 100, 100, 'touch'); pointer('pointerup', 102, 101, 'touch');
pointer('pointerdown', 200, 150, 'mouse'); pointer('pointermove', 260, 150, 'mouse'); pointer('pointerup', 260, 150, 'mouse');
process.stdout.write(JSON.stringify(picked));
"""
    assert node(stand_in + PAN + body) == [["touch", 102, 101]]  # the drag selects nothing


def test_the_pick_uses_screen_pixels_and_reads_the_place_before_any_change() -> None:
    pick_at = _function("pickAt")
    assert "PICK_RADIUS / place.scale" in pick_at
    assert "AREA_PAD / place.scale" in pick_at
    assert "var PICK_RADIUS = 8;" in SCRIPT
    show = _function("showHover")
    # one read of the drawing's place per frame, before the outline is changed
    assert show.count("getBoundingClientRect") == 1
    assert show.index("getBoundingClientRect") < show.index("drawHoverOutline")
    assert "textContent = titleOf(" in show
    # the pick index is built without a layout read per shape
    build = _function("currentPickIndex")
    assert "getScreenCTM" not in build
    assert "consolidate" not in SCRIPT  # it would rewrite the transform attributes


def test_the_hover_marks_are_in_the_overlay_and_lighter_than_the_neighbours_halo() -> None:
    page = render_drawing_page(read_drawing_file(PUBLIC / "C01V04-VER.EX01.xml"), None)
    overlay = page[page.index('<g class="overlay">') :]
    assert overlay.index('id="hover-halo"') < overlay.index('id="path-halo"')
    assert '<div id="hover-label" hidden></div>' in page
    assert "#hover-halo { pointer-events: none; }" in STYLE
    rule = re.search(r"\n#hover-halo \*\s*\{([^}]*)\}", STYLE)
    assert rule is not None
    width = float(re.search(r"stroke-width:\s*([\d.]+)px", rule.group(1)).group(1))  # type: ignore[union-attr]
    opacity = float(re.search(r"stroke-opacity:\s*([\d.]+)", rule.group(1)).group(1))  # type: ignore[union-attr]
    assert width < 6  # the neighbours' halo: 6 pixels, 0.5
    assert opacity < 0.5
    assert not re.search(r"#hover-halo\s*\{[^}]*(?<![-\w])opacity\s*:", STYLE)
    assert "#hover-label { pointer-events: none;" not in STYLE  # one rule, below
    assert "pointer-events: none;" in STYLE[STYLE.index("#hover-label {") :]
    # the pointer cursor over a selectable element; the drag hand wins while dragging
    assert STYLE.index("svg.dexpi-drawing.pickable { cursor: pointer; }") < STYLE.index(
        "svg.dexpi-drawing.dragging { cursor: grabbing; }"
    )
