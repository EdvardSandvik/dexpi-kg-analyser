"""The graph page inside a pane of the side-by-side page view.html.

In a frame named ``dexpi-kg-view-...`` the graph fills the pane, the controls start collapsed, the
large-graph hint is one short line (or left out when the pane shows a neighbourhood), and the
neighbourhood named in the address fragment is fitted to the pane with a margin instead of zooming
in on the selected node. The stand-alone graph.html keeps its behaviour. The page was judged on a
headless Chrome screenshot (``docs/images/view-C01V04.png``); these tests run the
viewer's own functions with Node.js against small stand-ins for the page and the graph library (they
are skipped when Node.js is not installed), and check the style sheet.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest
from viz_helpers import ROOT

TEMPLATES = ROOT / "src" / "dexpi_kg" / "viz" / "templates"
SCRIPT = (TEMPLATES / "viewer.js").read_text(encoding="utf-8")
STYLE = (TEMPLATES / "viewer.css").read_text(encoding="utf-8")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def _function(name: str) -> str:
    match = re.search(rf"\n  function {name}\(.*?\n  \}}\n", SCRIPT, re.S)
    assert match is not None, name
    return match.group(0)


# Stand-ins: a graph library that records fits and centring, and a page with the controls' parts,
# the hint and the notice.
STAGE = r"""
var calls = [];
function element(id) {
  return { id: id, hidden: false, selected: false, length: 1,
    hasClass: function () { return this.hidden; }, select: function () { this.selected = true; } };
}
var target = element('n1');
var cy = {
  getElementById: function (id) { return id === 'n1' ? target : { length: 0 }; },
  elements: function () { return { unselect: function () {} }; },
  animate: function (options) { calls.push('centre'); },
  fit: function (eles, margin) { calls.push('fit ' + margin); },
  zoom: function () { return 0.5; }
};
function visibleElements() { return { length: 9 }; }
function refreshMarks() { calls.push('marks'); }
function showSelection() { calls.push('show'); }
var statusBox = { textContent: '' };
var fragmentNode = 'n1';
function hashTarget() { return fragmentNode; }
function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }
var parts = [{ open: true }, { open: true }, { open: true }];
var items = {
  notice: { textContent: 'A long notice about the node limit.', title: '' },
  hint: { hidden: false },
  'hint-text': { textContent: 'This graph has 253 nodes. Zoom with the mouse wheel, ...' },
  'hint-findings': { hidden: false }
};
var classes = [];
var document = {
  body: { classList: { add: function (name) { classes.push(name); } } },
  getElementById: function (id) { return items[id] || null; },
  querySelectorAll: function (selector) { return selector === '#controls details' ? parts : []; }
};
var data = { nodes: new Array(253) };
var PANE_MARGIN = 40;
"""


def _run(in_pane: bool, neighbourhood: bool, program: str) -> Any:
    assert NODE is not None
    shown = "{n1: true}" if neighbourhood else "null"
    source = (
        STAGE
        + f"var IN_PANE = {json.dumps(in_pane)};\n"
        + f"var state = {{ quiet: false, neighbourhood: {shown} }};\n"
        + "".join(
            _function(name)
            for name in (
                "focusNode",
                "paneFitsNeighbourhood",
                "fitPane",
                "selectFromHash",
                "setUpPane",
                "hidePaneHintForNeighbourhood",
            )
        )
        + program
    )
    result = subprocess.run(
        [NODE, "-e", source], capture_output=True, text=True, check=True, timeout=60
    )
    return json.loads(result.stdout)


@needs_node
def test_in_a_pane_the_neighbourhood_is_fitted_with_a_margin_not_zoomed_in_on_the_node() -> None:
    result = _run(
        True, True, "selectFromHash(); console.log(JSON.stringify([calls, target.selected]));"
    )
    calls, selected = result
    assert selected
    assert "centre" not in calls
    # fitted, then fitted again once the marks follow the new zoom, as after a layout
    assert calls == ["show", "fit 40", "marks", "fit 40", "marks"]


@needs_node
def test_the_stand_alone_page_still_centres_the_node() -> None:
    calls = _run(False, True, "selectFromHash(); console.log(JSON.stringify(calls));")
    assert calls == ["centre", "show"]


@needs_node
def test_in_a_pane_without_a_neighbourhood_the_node_is_centred() -> None:
    calls = _run(True, False, "selectFromHash(); console.log(JSON.stringify(calls));")
    assert calls == ["centre", "show"]


@needs_node
def test_in_a_pane_the_controls_start_collapsed_and_the_hint_is_one_short_line() -> None:
    result = _run(
        True,
        False,
        "setUpPane(); hidePaneHintForNeighbourhood(); console.log(JSON.stringify("
        "[classes, parts.map(function (p) { return p.open; }), items['hint-text'].textContent, "
        "items['hint-findings'].hidden, items.hint.hidden, items.notice.title]));",
    )
    classes, opened, hint, button_hidden, hint_hidden, notice_title = result
    assert classes == ["in-pane"]
    assert opened == [False, False, False]
    assert hint == "Large graph: 253 nodes. Search and filters are in the controls."
    assert button_hidden
    assert not hint_hidden
    # the notice is cut to one line in the pane; its full text stays in the tooltip
    assert notice_title == "A long notice about the node limit."


@needs_node
def test_in_a_pane_showing_a_neighbourhood_the_hint_is_left_out() -> None:
    hidden = _run(
        True,
        True,
        "setUpPane(); hidePaneHintForNeighbourhood();"
        " console.log(JSON.stringify(items.hint.hidden));",
    )
    assert hidden is True


@needs_node
def test_the_stand_alone_page_keeps_its_hint() -> None:
    hidden = _run(
        False,
        True,
        "hidePaneHintForNeighbourhood(); console.log(JSON.stringify(items.hint.hidden));",
    )
    assert hidden is False


def test_the_pane_set_up_runs_only_in_a_pane_of_view_html() -> None:
    assert "var IN_PANE = /^dexpi-kg-view-/.test(window.name);" in SCRIPT
    assert "if (IN_PANE) { setUpPane(); }" in SCRIPT


def test_the_pane_style_applies_only_to_the_in_pane_body() -> None:
    # every rule added for the pane is scoped to body.in-pane, so graph.html alone is unchanged
    pane_rules = [line for line in STYLE.splitlines() if "in-pane" in line]
    assert pane_rules
    assert all("body.in-pane" in line for line in pane_rules if "{" in line)
    assert re.search(r"body\.in-pane #stage \{[^}]*height: 100%", STYLE)
    assert re.search(
        r"body\.in-pane #notice, body\.in-pane #hint \{\n[^}]*white-space: nowrap", STYLE
    )
