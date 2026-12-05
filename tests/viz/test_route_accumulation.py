"""The graph pane keeps the whole route and adds what is clicked.

While a route is set, ``setNeighbourhood`` adds the neighbourhood of the clicked node to what is
shown, the new nodes are placed next to nodes that already have a place (nothing else moves), and
"Reset" returns to the route alone. Without a route the neighbourhood replaces what was shown, as
before. The viewer's own functions run in Node.js against a small stand-in for the graph library
(skipped without Node.js). The browser behaviour was checked by hand.
"""

# ruff: noqa: E501

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest
from viz_helpers import ROOT

SCRIPT = (ROOT / "src" / "dexpi_kg" / "viz" / "templates" / "viewer.js").read_text(encoding="utf-8")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def _function(name: str) -> str:
    match = re.search(rf"\n  function {name}\(.*?\n  \}}\n", SCRIPT, re.S)
    assert match is not None, name
    return match.group(0)


# A path graph r1 - r2 - r3 (the route) and a star: r2 - a - a1, a2; r3 - b - b1.
STAGE = r"""
var EDGES = [['r1','r2'],['r2','r3'],['r2','a'],['a','a1'],['a','a2'],['r3','b'],['b','b1'],['r3','m1'],['m1','m2'],['m2','far'],['far','far1'],['far','far2']];
var ids = ['r1','r2','r3','a','a1','a2','b','b1','m1','m2','far','far1','far2'];
var nodes = {};
ids.forEach(function (id, i) { nodes[id] = { id: id, hidden: false, pos: { x: 100 * i, y: 0 }, moved: 0 }; });
function collection(list) {
  return {
    length: list.length,
    forEach: function (fn) { list.forEach(fn); },
    map: function (fn) { return list.map(fn); },
    filter: function (fn) { return collection(list.filter(fn)); },
    not: function (selector) { return collection(list.filter(function (n) { return !n.hidden; })); },
    nodes: function () { return this; }
  };
}
function wrap(n) {
  return { id: function () { return n.id; }, length: 1, hidden: n.hidden,
    hasClass: function (c) { return c === 'hidden' && n.hidden; },
    addClass: function () { return this; }, removeClass: function () { return this; },
    data: function () { return 'PipingComponent'; },
    position: function (p) { if (p) { n.pos = p; n.moved += 1; } return n.pos; },
    neighborhood: function () {
      var out = [];
      EDGES.forEach(function (e) {
        if (e[0] === n.id) { out.push(wrap(nodes[e[1]])); }
        if (e[1] === n.id) { out.push(wrap(nodes[e[0]])); }
      });
      return { not: function () { return { forEach: function (fn) { out.filter(function (o) { return !nodes[o.id()].hidden; }).forEach(fn); } }; } };
    } };
}
var cy = {
  nodes: function (selector) {
    if (selector) { var chain = { addClass: function () { return chain; }, removeClass: function () { return chain; }, removeStyle: function () { return chain; }, style: function () { return chain; } }; return chain; }
    var all = ids.map(function (id) { return wrapWithHidden(nodes[id]); });
    return { forEach: function (fn) { all.forEach(fn); },
      not: function () { return { forEach: function (fn) { all.filter(function (n) { return !nodes[n.id()].hidden; }).forEach(fn); },
        filter: function (fn) { return { map: function (m) { return all.filter(function (n) { return !nodes[n.id()].hidden; }).filter(fn).map(m); } }; } }; } };
  },
  getElementById: function (id) { return nodes[id] ? wrap(nodes[id]) : { length: 0 }; },
  batch: function (fn) { fn(); },
  fit: function (eles) { fitted = eles.list.map(function (n) { return n.id(); }); },
  zoom: function () { return 0.2; }
};
var fitted = null;
var headerType = {};
function undirectedNeighbours(node) {
  var out = [];
  EDGES.forEach(function (e) {
    if (e[0] === node.id()) { out.push(wrap(nodes[e[1]])); }
    if (e[1] === node.id()) { out.push(wrap(nodes[e[0]])); }
  });
  return out;
}
function visibleElements() {
  var list = ids.filter(function (id) { return !nodes[id].hidden; }).map(function (id) { return wrap(nodes[id]); });
  return { length: list.length, list: list };
}
function refreshMarks() {}
var PANE_MARGIN = 40;
function wrapWithHidden(n) { return wrap(n); }
var nodeById = {};
ids.forEach(function (id) { nodeById[id] = { displayName: id }; });
var items = { 'neighbourhood-reset': { disabled: true }, 'neighbourhood-status': { textContent: '' } };
var document = { getElementById: function (id) { return items[id]; } };
var state = { neighbourhood: null, neighbourhoodKey: null, routeIds: null, pendingAdd: null, addAnchor: null,
  hiddenTypes: {} };
function neighbourhoodOf(root, depth) {
  var seen = {}; seen[root] = true; var frontier = [root];
  for (var level = 0; level < depth; level += 1) {
    var next = [];
    frontier.forEach(function (id) {
      EDGES.forEach(function (e) {
        [[e[0], e[1]], [e[1], e[0]]].forEach(function (p) {
          if (p[0] === id && !seen[p[1]]) { seen[p[1]] = true; next.push(p[1]); }
        });
      });
    });
    frontier = next;
  }
  return seen;
}
function applyVisibility() {
  ids.forEach(function (id) { nodes[id].hidden = !!state.neighbourhood && !state.neighbourhood[id]; });
}
var statusBox = { textContent: '' };
function runLayout() { calls.push('layout'); }
var calls = [];
function shownIds() { return ids.filter(function (id) { return !nodes[id].hidden; }); }
function at(id) { return [nodes[id].pos.x, nodes[id].pos.y]; }
function snapshot() { var o = {}; ids.forEach(function (id) { o[id] = at(id); }); return o; }
"""


def _run(program: str) -> Any:
    assert NODE is not None
    source = (
        STAGE
        + "".join(
            _function(name)
            for name in (
                "connectionToShown",
                "setNeighbourhood",
                "resetNeighbourhood",
                "startFromRoute",
                "placeRouteLine",
                "placeBands",
                "fitRoute",
            )
        )
        + _constants()
        + program
    )
    done = subprocess.run(
        [NODE, "-e", source], capture_output=True, text=True, check=True, timeout=60
    )
    return json.loads(done.stdout)


ROUTE = "state.routeIds = {r1: true, r2: true, r3: true}; state.neighbourhood = {r1: true, r2: true, r3: true}; applyVisibility();\n"


@needs_node
def test_clicks_add_neighbourhoods_and_keep_the_route_and_the_earlier_additions() -> None:
    out = _run(
        ROUTE
        + "setNeighbourhood('a', 1); var first = shownIds();\n"
        + "setNeighbourhood('b', 1); var second = shownIds();\n"
        + "console.log(JSON.stringify([first, second, state.pendingAdd]));"
    )
    first, second, pending = out
    assert first == ["r1", "r2", "r3", "a", "a1", "a2"]
    assert second == ["r1", "r2", "r3", "a", "a1", "a2", "b", "b1"]
    assert pending == ["b", "b1"]  # only what is new is placed


@needs_node
def test_reset_with_a_route_returns_to_the_route_alone() -> None:
    out = _run(
        ROUTE
        + "setNeighbourhood('a', 1); resetNeighbourhood();\n"
        + "console.log(JSON.stringify([shownIds(), items['neighbourhood-status'].textContent, calls]));"
    )
    shown, status, calls = out
    assert shown == ["r1", "r2", "r3"]
    assert status == "Showing the route alone."
    assert calls == ["layout"]


@needs_node
def test_without_a_route_the_neighbourhood_replaces_what_was_shown() -> None:
    out = _run(
        "setNeighbourhood('a', 1); var first = shownIds(); setNeighbourhood('b', 1);\n"
        + "console.log(JSON.stringify([first, shownIds(), state.pendingAdd]));"
    )
    first, second, pending = out
    assert first == ["r2", "a", "a1", "a2"]
    assert second == ["r3", "b", "b1"]  # replaced, as before
    assert pending is None


def test_the_route_stays_visible_and_the_rest_is_not_faded() -> None:
    show = _function("showRoute")
    assert "state.routeIds = {}" in show
    assert "state.neighbourhood[id] = true" in show  # route nodes join the shown set
    assert "addClass('dim')" not in show  # not faded
    assert "onRoute.addClass('onroute')" in show
    clear = _function("clearRouteDisplay")
    assert "removeClass('onroute')" in clear
    assert "state.routeIds = null;" in show  # "Clear route" restores replacing clicks


# ---------------------------------------------------------------------------- route as a line

BANDS = r"""
var EDGES = [['r1','r2'],['r2','r3'],['r3','r4'],['a','r1'],['a','r2'],['b','r3'],['c','r3'],['d','r3'],
  ['b','b1'],['b','b2'],['b1','b3'],['e','r4'],['seg2','r4'],['seg2','r3']];
var ids = ['r1','r2','r3','r4','a','b','c','d','b1','b2','b3','e','seg2','z'];
var CLS = { a: 'PipingNetworkSegment', seg2: 'PipingNetworkSystem' };
var nodes = {};
ids.forEach(function (id) { nodes[id] = { id: id, hidden: false, pos: { x: 0, y: 0 } }; });
function wrap(n) {
  return { id: function () { return n.id; }, length: 1,
    data: function (key) { return key === 'cls' ? (CLS[n.id] || 'PipingComponent') : null; },
    position: function (p) { if (p) { n.pos = { x: p.x, y: p.y }; } return n.pos; },
    neighborhood: function () {
      var out = [];
      EDGES.forEach(function (e) {
        if (e[0] === n.id) { out.push(wrap(nodes[e[1]])); }
        if (e[1] === n.id) { out.push(wrap(nodes[e[0]])); }
      });
      return { not: function () { return { forEach: function (fn) { out.filter(function (o) { return !nodes[o.id()].hidden; }).forEach(fn); } }; } };
    } };
}
var cy = { getElementById: function (id) { return nodes[id] ? wrap(nodes[id]) : { length: 0 }; },
  batch: function (fn) { fn(); } };
var state = { routeOrder: ['r1', 'r2', 'r3', 'r4'], levels: null, sides: null, rows: null };
var order = ['r1', 'r2', 'r3', 'r4'];
function at(id) { return [nodes[id].pos.x, nodes[id].pos.y]; }
function snapshot() { var o = {}; ids.forEach(function (id) { o[id] = at(id); }); return o; }
"""


def _bands(program: str) -> Any:
    assert NODE is not None
    source = (
        BANDS
        + "".join(_function(name) for name in ("placeRouteLine",))
        + _constants()
        + _function("placeBands")
        + program
    )
    done = subprocess.run(
        [NODE, "-e", source], capture_output=True, text=True, check=True, timeout=60
    )
    return json.loads(done.stdout)


def _constants() -> str:
    lines = [
        line
        for line in SCRIPT.splitlines()
        if re.match(
            r"  var (ROUTE_SPACING|BAND_START|BAND_STEP|SLOT|MAX_SHIFT|OUTER_LEVEL|ABOVE_CLASS) =",
            line,
        )
    ]
    assert len(lines) == 7
    return "\n".join(lines) + "\n"


FULL = "placeRouteLine(order); placeBands(['a','b','c','d','b1','b2','b3','e','seg2','z'], true, order);\n"


@needs_node
def test_the_route_lies_on_one_line_in_route_order_so_its_edges_cannot_cross() -> None:
    xs = _bands(FULL + "console.log(JSON.stringify(order.map(at)));")
    assert [p[1] for p in xs] == [0, 0, 0, 0]
    assert [p[0] for p in xs] == sorted(p[0] for p in xs)
    assert len({p[0] for p in xs}) == 4
    assert [p[0] for p in xs] == [0, 100, 200, 300]  # evenly spaced, start on the left


@needs_node
def test_no_other_node_lies_on_the_line_or_between_two_route_nodes() -> None:
    placed = _bands(FULL + "console.log(JSON.stringify(snapshot()));")
    for node, (_, y) in placed.items():
        if node.startswith("r") and len(node) == 2 and node[1].isdigit():
            continue
        assert y != 0, node
        assert abs(y) >= 90  # first row is a band away from the line


@needs_node
def test_nodes_sit_next_to_what_they_hang_on_in_bands_that_grow_outward() -> None:
    placed = _bands(FULL + "console.log(JSON.stringify(snapshot()));")
    assert placed["a"][1] < 0  # a segment above, in the middle of the two route nodes it joins
    assert 0 <= placed["a"][0] <= 100
    assert placed["seg2"][1] < 0
    assert abs(placed["seg2"][0] - 250) <= 160  # above the middle of r3 and r4
    for name in ("b", "c", "d", "e"):
        assert placed[name][1] > 0  # others below
    assert abs(placed["b"][0] - 200) <= 5 * 80  # near r3
    assert placed["b1"][1] > placed["b"][1]  # one more step, farther out
    assert placed["b3"][1] > placed["b1"][1]
    assert placed["b1"][1] > 0  # on the side of what they hang on
    assert placed["b2"][1] > 0
    assert placed["z"][1] > placed["b3"][1]  # joined to nothing: the outer band, farthest out


@needs_node
def test_no_two_nodes_overlap() -> None:
    placed = _bands(FULL + "console.log(JSON.stringify(snapshot()));")
    spots = list(placed.values())
    for i, one in enumerate(spots):
        for other in spots[i + 1 :]:
            assert abs(one[0] - other[0]) >= 80 or abs(one[1] - other[1]) >= 60


@needs_node
def test_additions_take_free_places_outward_and_move_nothing() -> None:
    out = _bands(
        "placeRouteLine(order); placeBands(['a','b','c'], true, order);\n"
        "var before = snapshot(); delete before.d; delete before.b1; delete before.b2; delete before.b3; delete before.e; delete before.seg2; delete before.z;\n"
        "placeBands(['d','b1','b2','b3','e','seg2','z'], false, order);\n"
        "var after = snapshot(); console.log(JSON.stringify([before, after]));"
    )
    before, after = out
    for name, spot in before.items():
        assert after[name] == spot  # the route and the nodes already placed did not move
    spots = list(after.values())
    for i, one in enumerate(spots):
        for other in spots[i + 1 :]:
            assert abs(one[0] - other[0]) >= 80 or abs(one[1] - other[1]) >= 60
    assert after["d"][1] > 0  # a crowded slot sends the node on, not onto the line
    assert after["d"] != after["c"]


def test_the_route_layout_is_used_only_with_a_route_and_clear_route_leaves_it() -> None:
    layout = _function("runLayout")
    assert "if (state.routeIds && routeShown().length) { routeLayout(); return; }" in layout
    assert "state.lineActive = false;" in layout
    leave = _function("leaveRouteLine")
    assert "if (was) { runLayout(); }" in leave
    assert "leaveRouteLine(wasLine)" in _function("showRoute")
    reset = _function("resetNeighbourhood")
    assert "runLayout();" in reset
    assert "MIN_ROUTE_ZOOM" not in SCRIPT  # no lower limit: the whole route is always in view


@needs_node
def test_a_click_off_the_route_adds_its_connection_and_neighbours_and_the_route_stays_in_view() -> (
    None
):
    out = _run(
        ROUTE
        + "state.routeOrder = ['r1', 'r2', 'r3']; var order = state.routeOrder; placeRouteLine(order);\n"
        + "var before = snapshot();\n"
        + "setNeighbourhood('far', 2);\n"
        + "var added = state.pendingAdd.slice(); placeBands(added, false, order); fitRoute();\n"
        + "var shown = shownIds(); var reached = { r1: true }; var queue = ['r1'];\n"
        + "for (var c = 0; c < queue.length; c += 1) { EDGES.forEach(function (e) { [[e[0], e[1]], [e[1], e[0]]].forEach(function (p) {\n"
        + "  if (p[0] === queue[c] && shown.indexOf(p[1]) >= 0 && !reached[p[1]]) { reached[p[1]] = true; queue.push(p[1]); } }); }); }\n"
        + "var moved = Object.keys(before).filter(function (id) { return shown.indexOf(id) >= 0 && JSON.stringify(before[id]) !== JSON.stringify(at(id)); });\n"
        + "console.log(JSON.stringify([added.sort(), shown, Object.keys(reached).sort(), fitted, moved, added.map(function (id) { return at(id)[1]; })]));"
    )
    added, shown, reached, fitted, moved, ys = out
    # the element, its shortest connection to the route (m2, m1) and its direct neighbours, not two steps
    assert added == ["far", "far1", "far2", "m1", "m2"]
    assert sorted(shown) == sorted(["r1", "r2", "r3", *added])
    assert sorted(reached) == sorted(
        shown
    )  # every added node has a path to the route through shown nodes
    assert set(fitted) == set(shown)  # the view is fitted to the route and everything added
    assert not [m for m in moved if m in ("r1", "r2", "r3")]  # the route did not move
    assert all(y != 0 for y in ys)  # none on the line


@needs_node
def test_setting_a_route_drops_the_neighbourhood_of_the_click_made_before_it() -> None:
    out = _run(
        "setNeighbourhood('a', 2); var before = shownIds();\n"
        + "state.routeIds = {r1: true, r2: true, r3: true}; startFromRoute();\n"
        + "console.log(JSON.stringify([before, shownIds(), state.neighbourhoodKey, items['neighbourhood-status'].textContent]));"
    )
    before, after, key, status = out
    assert "a" in before  # the click before the route
    assert "a1" in before
    assert after == ["r1", "r2", "r3"]  # the route alone
    assert key is None
    assert status == "Showing the route alone."


def test_a_newly_set_route_starts_from_the_route_alone_but_a_repeated_one_keeps_additions() -> None:
    show = _function("showRoute")
    assert "var fresh = !state.lineActive || state.routeOrder.join" in show
    assert "if (fresh && (state.neighbourhood || IN_PANE)) {" in show
    assert "startFromRoute();" in show
    assert (
        "} else if (state.neighbourhood) {" in show
    )  # not fresh: route nodes join, additions stay
