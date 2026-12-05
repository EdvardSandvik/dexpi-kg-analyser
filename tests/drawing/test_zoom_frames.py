"""Pan and zoom of ``drawing.html`` change the view at most once per animation frame.

The pan and zoom part of the drawing script is run with Node.js (skipped when it is not installed)
against a stand-in for the SVG element and ``requestAnimationFrame``: several wheel events or
drags between two frames give one ``viewBox`` update, and the final view is the one the earlier
script reached by applying each event at once (computed here from the same screen matrix). The
style sheet and the dark stage are checked as text. The frame times were measured by hand.
"""

# ruff: noqa: E501

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest
from drawing_helpers import ROOT

TEMPLATES = ROOT / "src" / "dexpi_kg" / "drawing" / "templates"
SCRIPT = (TEMPLATES / "drawing.js").read_text(encoding="utf-8")
STYLE = (TEMPLATES / "drawing.css").read_text(encoding="utf-8")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def _pan_and_zoom() -> str:
    start = SCRIPT.index(
        "  // ---------------------------------------------------------------------------- pan and zoom"
    )
    end = SCRIPT.index(
        "  // ------------------------------------------------------------------------------- highlight"
    )
    return SCRIPT[start:end]


STAND_IN = r"""
var MIN_VIEW = 0.02;
var sheet = { x: 0, y: 0, w: 420, h: 297 };
var view = { x: 0, y: 0, w: 420, h: 297 };
var framed = false;
var RECT = { left: 10, top: 20, width: 800, height: 500 };
var sets = [], frames = [], listeners = {}, picked = 0;
var svg = {
  setAttribute: function (name, value) { if (name === 'viewBox') { sets.push(value); } },
  addEventListener: function (name, f) { listeners[name] = f; },
  getBoundingClientRect: function () { return RECT; },
  setPointerCapture: function () {},
  classList: { add: function () {}, remove: function () {} }
};
var window = { requestAnimationFrame: function (f) { frames.push(f); } };
function pick() { picked += 1; }
function runFrames() { var now = frames; frames = []; now.forEach(function (f) { f(0); }); }
function wheel(x, y, dy) {
  listeners.wheel({ preventDefault: function () {}, deltaMode: 0, deltaY: dy, clientX: x, clientY: y });
}
function pointer(type, x, y) {
  listeners[type]({ type: type, button: 0, pointerId: 7, clientX: x, clientY: y, target: null });
}
// the earlier script: each event at once, the point read through the screen matrix of the
// current view (the viewBox fitted and centred into the element)
var ref = { x: 0, y: 0, w: 420, h: 297 };
function refMatrix() {
  var s = Math.min(RECT.width / ref.w, RECT.height / ref.h);
  return { s: s, e: RECT.left + (RECT.width - ref.w * s) / 2 - ref.x * s, f: RECT.top + (RECT.height - ref.h * s) / 2 - ref.y * s };
}
function refWheel(x, y, dy) {
  var m = refMatrix(), p = { x: (x - m.e) / m.s, y: (y - m.f) / m.s };
  var factor = Math.exp(Math.max(-1, Math.min(1, dy * 0.002)));
  var smallest = 420 * MIN_VIEW, largest = 420 * 20, size = Math.max(ref.w, ref.h) * factor;
  if (size < smallest) { factor = smallest / Math.max(ref.w, ref.h); }
  if (size > largest) { factor = largest / Math.max(ref.w, ref.h); }
  ref.x = p.x - (p.x - ref.x) * factor; ref.y = p.y - (p.y - ref.y) * factor; ref.w *= factor; ref.h *= factor;
}
function refPan(dx, dy) { var m = refMatrix(); ref.x -= dx / m.s; ref.y -= dy / m.s; }
"""


def run(body: str) -> Any:
    assert NODE is not None
    program = STAND_IN + _pan_and_zoom() + body
    done = subprocess.run(
        [NODE, "-e", program], capture_output=True, text=True, check=True, timeout=60
    )
    return json.loads(done.stdout)


@needs_node
def test_wheel_events_in_one_frame_give_one_view_update_and_the_same_final_view() -> None:
    out = run(
        r"""
var events = [[300, 200, -40], [320, 210, -60], [310, 260, -25], [500, 300, 30]];
events.forEach(function (e) { wheel(e[0], e[1], e[2]); refWheel(e[0], e[1], e[2]); });
var before = sets.length, asked = frames.length;
runFrames();
process.stdout.write(JSON.stringify({ before: before, asked: asked, after: sets.length,
  view: view, ref: ref, box: sets[sets.length - 1] }));
"""
    )
    assert out["before"] == 0  # nothing is set while the events arrive
    assert out["asked"] == 1  # one frame is asked for, not one per event
    assert out["after"] == 1  # one viewBox update for four wheel events
    for key in ("x", "y", "w", "h"):
        assert out["view"][key] == pytest.approx(out["ref"][key], rel=1e-12, abs=1e-9)
    shown = [float(v) for v in out["box"].split(" ")]
    assert shown == [out["view"][k] for k in ("x", "y", "w", "h")]


@needs_node
def test_drags_and_wheel_steps_of_one_frame_keep_their_order_and_the_limits() -> None:
    out = run(
        r"""
pointer('pointerdown', 100, 100);
pointer('pointermove', 102, 101);        // below the drag threshold: no change
pointer('pointermove', 130, 120); refPan(30, 20);
wheel(400, 250, -80); refWheel(400, 250, -80);
pointer('pointermove', 150, 90); refPan(20, -30);
pointer('pointermove', 160, 95); refPan(10, 5);
runFrames();
var oneFrame = sets.length;
pointer('pointerup', 160, 95);
// many steps in: the view stops at the smallest size, as before
for (var k = 0; k < 60; k += 1) { wheel(410, 270, -500); refWheel(410, 270, -500); }
runFrames();
process.stdout.write(JSON.stringify({ oneFrame: oneFrame, sets: sets.length, picked: picked, view: view, ref: ref }));
"""
    )
    assert out["oneFrame"] == 1
    assert out["sets"] == 2
    assert out["picked"] == 0  # a drag is not a click
    for key in ("x", "y", "w", "h"):
        assert out["view"][key] == pytest.approx(out["ref"][key], rel=1e-12, abs=1e-9)
    assert max(out["view"]["w"], out["view"]["h"]) == pytest.approx(420 * 0.02)


@needs_node
def test_a_click_still_selects_and_fitting_the_view_applies_what_is_queued_first() -> None:
    out = run(
        r"""
pointer('pointerdown', 100, 100);
pointer('pointerup', 101, 100);
var clicks = picked;
wheel(300, 200, -100);
fitTo(5, 6, 70, 50);
var afterFit = { sets: sets.length, view: { x: view.x, y: view.y, w: view.w, h: view.h } };
runFrames();
process.stdout.write(JSON.stringify({ clicks: clicks, afterFit: afterFit, sets: sets.length, view: view }));
"""
    )
    assert out["clicks"] == 1
    assert out["afterFit"]["sets"] == 1
    assert out["afterFit"]["view"] == {"x": 5, "y": 6, "w": 70, "h": 50}
    # the queued wheel step was applied before the fit, so the frame changes nothing
    assert out["sets"] == 1
    assert out["view"] == {"x": 5, "y": 6, "w": 70, "h": 50}


def test_the_halo_groups_have_no_group_opacity() -> None:
    for group in ("#near-halo", "#focus-halo", "#path-halo"):
        assert not re.search(rf"{group}\s*\{{[^}}]*(?<![-\w])opacity\s*:", STYLE), group
        rules = re.findall(rf"\n{group} \*\s*\{{([^}}]*)\}}", STYLE)
        assert any("stroke-opacity" in rule for rule in rules), group


def test_a_dark_sheet_gives_the_stage_the_sheet_colour() -> None:
    assert "function darkStage(dark)" in SCRIPT
    assert "document.getElementById('stage').style.backgroundColor = colour;" in SCRIPT
    # set at load for a dark sheet and switched with the light sheet button
    assert "darkStage(true);" in SCRIPT
    assert "darkStage(!light);" in SCRIPT
    assert "getScreenCTM" not in _pan_and_zoom()
