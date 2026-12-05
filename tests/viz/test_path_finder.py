"""The path finder of graph.html reacts at once.

"Path starts here" and "Path ends here" mark the node on the graph (an outline and a small label),
open the path finder, say in the node panel what is set and what to do next, and find and show the
shortest path as soon as both ends are set; "Clear" removes the marks. Inside the side-by-side page
the path is sent to the parent page, which passes it on to the drawing. The viewer's own functions
are run with Node.js against small stand-ins for the page and the graph library (skipped when
Node.js is not installed), as in ``test_pane.py``; the browser behaviour was checked by hand.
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
PAGE = (TEMPLATES / "viewer.html").read_text(encoding="utf-8")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def _function(name: str) -> str:
    match = re.search(rf"\n  function {name}\(.*?\n  \}}\n", SCRIPT, re.S)
    assert match is not None, name
    return match.group(0)


STAGE = r"""
var calls = [];
var posted = [];
function makeNode(id) {
  var classes = {};
  return { id: function () { return id; }, length: 1,
    addClass: function (c) { classes[c] = true; return this; },
    removeClass: function (c) { delete classes[c]; return this; },
    hasClass: function (c) { return !!classes[c]; },
    renderedPosition: function () { return { x: 100, y: 200 }; },
    renderedOuterHeight: function () { return 20; } };
}
var graphNodes = { a: makeNode('a'), b: makeNode('b') };
var onPath = false;
function collection(list) {
  return { length: list.length, removeClass: function (c) {
    list.forEach(function (n) { n.removeClass(c); }); return this; } };
}
var cy = {
  getElementById: function (id) { return graphNodes[id] || { length: 0 }; },
  nodes: function (selector) {
    var c = selector.slice(1);
    return collection(Object.keys(graphNodes).map(function (k) { return graphNodes[k]; })
      .filter(function (n) { return n.hasClass(c); }));
  },
  elements: function (selector) {
    if (selector === '.onpath') { return { length: onPath ? 3 : 0 }; }
    return { removeClass: function () { onPath = false; return this; } };
  },
  batch: function (fn) { fn(); }
};
var nodeById = { a: { displayName: 'P-101' }, b: { displayName: 'T-1' } };
var state = { pathFrom: null, pathTo: null, neighbourhood: null };
var PATH_COLOURS = { pathFrom: '#009E73', pathTo: '#CC79A7' };
var PATH_WORDS = { pathFrom: 'start', pathTo: 'end' };
var statusBox = { textContent: '' };
function makeElement(id) {
  return { id: id, textContent: '', className: '', hidden: false, open: false, disabled: true,
    style: {}, children: [], appendChild: function (c) { this.children.push(c); return c; },
    removeChild: function () {}, get firstChild() { return null; } };
}
var elements = {};
['path-from', 'path-to', 'path-find', 'path-section', 'path-result', 'path-steps', 'path-note']
  .forEach(function (id) { elements[id] = makeElement(id); });
var markLabelBox = makeElement('mark-labels');
var document = { getElementById: function (id) { return elements[id] || null; } };
var window = { parent: { postMessage: function (m, o) { posted.push([m, o]); } } };
function el(tag, attributes) {
  var e = makeElement(tag);
  e.textContent = attributes.text || '';
  e.className = attributes['class'] || '';
  return e;
}
function clear() {}
function findPath() {
  calls.push('find ' + state.pathFrom + ' ' + state.pathTo);
  elements['path-result'].textContent = 'Shortest path: 3 nodes, 2 edges.';
  onPath = true;
}
"""


def run(body: str) -> Any:
    assert NODE is not None
    program = (
        STAGE
        + "".join(
            _function(name)
            for name in (
                "pathNote",
                "showPathNote",
                "markPathEnds",
                "updatePathLabels",
                "setPathEnd",
                "announcePath",
                "clearPath",
                "clearPathEnds",
            )
        )
        + "var pathLabels = {};\n"
        + "var out = (function () {"
        + body
        + "}());\nprocess.stdout.write(JSON.stringify(out));"
    )
    result = subprocess.run(
        [NODE, "-e", program], capture_output=True, text=True, check=True, timeout=60
    )
    return json.loads(result.stdout)


@needs_node
def test_a_start_is_marked_and_the_panel_says_what_to_do_next() -> None:
    out = run(
        """
        setPathEnd('pathFrom', 'a');
        return { open: elements['path-section'].open, from: elements['path-from'].textContent,
          fromClass: elements['path-from'].className, find: elements['path-find'].disabled,
          start: graphNodes.a.hasClass('pathstart'), note: elements['path-note'].textContent,
          status: statusBox.textContent, calls: calls,
          labels: markLabelBox.children.map(function (l) {
            return [l.textContent, l.style.background, l.hidden]; }) };
        """
    )
    assert out["open"] is True
    assert out["from"] == "P-101"
    assert out["fromClass"] == ""  # no longer greyed as "not set"
    assert out["find"] is True  # still disabled: only one end
    assert out["start"] is True
    assert out["note"] == 'Path start: P-101. Now select another node and press "Path ends here".'
    assert out["status"] == "Path start: P-101"
    assert out["calls"] == []
    assert out["labels"] == [["start", "#009E73", False]]


@needs_node
def test_both_ends_find_and_show_the_path_at_once() -> None:
    out = run(
        """
        setPathEnd('pathTo', 'b');
        var before = elements['path-note'].textContent;
        setPathEnd('pathFrom', 'a');
        return { before: before, calls: calls, note: elements['path-note'].textContent,
          find: elements['path-find'].disabled, end: graphNodes.b.hasClass('pathend'),
          labels: markLabelBox.children.map(function (l) { return l.textContent; }) };
        """
    )
    assert out["before"] == 'Path end: T-1. Now select another node and press "Path starts here".'
    assert out["calls"] == ["find a b"]
    assert out["find"] is False  # the button stays, for "follow direction"
    assert out["end"] is True
    assert out["note"] == (
        'Path from P-101 to T-1. Shortest path: 3 nodes, 2 edges. "Clear" in the path finder '
        "removes it."
    )
    assert out["labels"] == ["end", "start"]


@needs_node
def test_clear_removes_the_marks_the_path_and_tells_the_drawing() -> None:
    out = run(
        """
        setPathEnd('pathFrom', 'a');
        setPathEnd('pathTo', 'b');
        clearPathEnds();
        return { from: elements['path-from'].textContent, cls: elements['path-from'].className,
          start: graphNodes.a.hasClass('pathstart'), end: graphNodes.b.hasClass('pathend'),
          note: elements['path-note'].hidden, find: elements['path-find'].disabled,
          labels: markLabelBox.children.map(function (l) { return l.hidden; }), posted: posted,
          status: statusBox.textContent };
        """
    )
    assert out["from"] == "not set"
    assert out["cls"] == "muted"
    assert out["start"] is False
    assert out["end"] is False
    assert out["note"] is True
    assert out["find"] is True
    assert out["labels"] == [True, True]
    assert out["posted"] == [[{"type": "dexpi-kg-path", "nodes": []}, "*"]]
    assert out["status"] == "Path cleared"


def test_the_path_is_found_and_sent_from_the_one_search() -> None:
    find = _function("findPath")
    assert "announcePath(nodeIds);" in find
    assert "showPathNote();" in find
    assert "cy.stop(true);" in find  # a pending centring must not undo the fit
    assert "state.neighbourhood ?" in find  # says why a path may be missing in a neighbourhood
    assert "document.getElementById('path-clear').addEventListener('click', clearPathEnds);" in (
        SCRIPT
    )
    assert "pathNote()" in _function("pathButtons")


def test_the_marks_have_their_own_style_and_the_section_an_identifier() -> None:
    assert "{ selector: 'node.pathstart', style: { 'outline-width': 5," in SCRIPT
    assert "{ selector: 'node.pathend', style: { 'outline-width': 5," in SCRIPT
    assert ".path-label {" in STYLE
    assert '<details id="path-section">' in PAGE


SEARCH_STAGE = r"""
function makeNode(id) {
  return { id: function () { return id; }, hasClass: function () { return false; },
    connectedEdges: function () {
      var mine = edges.filter(function (e) { return e.s === id || e.t === id; });
      return { not: function () { return { forEach: function (fn) { mine.forEach(fn); } }; } };
    } };
}
var nodes = {};
['a', 'm', 'x', 'y', 'b'].forEach(function (id) { nodes[id] = makeNode(id); });
// a and b hang from the model node m by header relationships; the plant path is a - x - y - b
var edges = [
  ['e1', 'm', 'a', 'hasPlantItem'], ['e2', 'm', 'b', 'hasPlantItem'],
  ['e3', 'a', 'x', 'hasNozzle'], ['e4', 'x', 'y', 'isConnectedTo'],
  ['e5', 'y', 'b', 'isConnectedTo']
].map(function (row) {
  return { id: function () { return row[0]; }, s: row[1], t: row[2],
    source: function () { return nodes[row[1]]; }, target: function () { return nodes[row[2]]; },
    data: function (key) { return key === 'type' ? row[3] : true; } };
});
var headerType = { hasModel: true, hasMetaData: true, hasDrawing: true, hasPlantItem: true };
var marked = [];
function collect(list) {
  return { union: function (item) { return collect(list.concat([item])); },
    removeClass: function () { return this; },
    addClass: function () { marked = list.map(function (i) { return i.id(); }); return this; } };
}
var cy = {
  getElementById: function (id) {
    return nodes[id] || edges.filter(function (e) { return e.id() === id; })[0];
  },
  elements: function () { return { addClass: function () {} }; },
  collection: function () { return collect([]); },
  stop: function () {}, fit: function () {}
};
var follow = false;
var elements = {};
['path-result', 'path-steps'].forEach(function (id) {
  elements[id] = { textContent: '', appendChild: function () {} };
});
elements['path-directed'] = { get checked() { return follow; } };
var document = { getElementById: function (id) { return elements[id]; } };
var nodeById = { a: { displayName: 'a' }, m: { displayName: 'model' }, x: { displayName: 'x' },
  y: { displayName: 'y' }, b: { displayName: 'b' } };
var state = { pathFrom: 'a', pathTo: 'b', neighbourhood: null };
var statusBox = { textContent: '' };
function clearPath() {}
function dropRoute() {}
function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many); }
function el() { return { addEventListener: function () {} }; }
function focusNode() {}
function queueMarkLabels() {}
function showPathNote() {}
function announcePath() {}
"""


@needs_node
def test_the_search_leaves_out_the_header_relationships() -> None:
    assert NODE is not None
    program = (
        SEARCH_STAGE
        + _function("findPath")
        + "findPath(); var first = marked.slice(), text = elements['path-result'].textContent;"
        + "edges = edges.filter(function (e) { return e.id() !== 'e4'; }); marked = [];"
        + "findPath();"
        + "process.stdout.write(JSON.stringify({ first: first, text: text, second: marked,"
        + " none: elements['path-result'].textContent }));"
    )
    result = subprocess.run(
        [NODE, "-e", program], capture_output=True, text=True, check=True, timeout=60
    )
    out = json.loads(result.stdout)
    # the longer plant path, not the two steps through the model node
    assert out["first"] == ["a", "x", "y", "b", "e5", "e4", "e3"]
    assert out["text"] == "Shortest path: 4 nodes, 3 edges."
    assert out["second"] == []  # the model node alone joins them: no path
    assert out["none"] == (
        "No path between these nodes in the visible graph (the header relationships, such as has "
        "model, are not followed)."
    )


def test_the_panel_says_the_header_relationships_are_not_followed() -> None:
    assert "if (headerType[edge.data('type')]) { return; }" in _function("findPath")
    assert "The header relationships (has model, has" in PAGE
