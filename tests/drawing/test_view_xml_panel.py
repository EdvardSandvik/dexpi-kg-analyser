"""The XML panel of ``view.html``.

The page markup and data: the panel and its header link only with a source page, escaping, no
event handler attributes. The panel script is run with Node.js against a small stand-in for the
browser objects (skipped without Node.js, as in ``test_view_page.py``): nothing selected, an
element with findings (its lines, its range marked, a gap in a long element), an element without
findings (its range and a link to the XML view), an identifier without lines, a selection from a
frame, and collapsing.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from dexpi_kg.drawing import ViewOptions, render_view_page

ROOT = Path(__file__).resolve().parents[2]
VIEW_SCRIPT = ROOT / "src" / "dexpi_kg" / "drawing" / "templates" / "view.js"
NODE = shutil.which("node")
PANEL: dict[str, Any] = {
    "nodes": {
        "prefix": "urn:x:",
        "keys": ["big", "e10", "plain"],
        "ranges": [100, 199, 10, 10, 50, 52],
    },
    "excerpts": [[0, 97, 139, 199, 200], [1, 7, 13]],
    "lines": [
        [*range(7, 14), *range(97, 140), 199, 200],
        [f"<line {n}/>" for n in [*range(7, 14), *range(97, 140), 199, 200]],
    ],
    "lineCount": 200,
    "problem": "",
}
OPTIONS = ViewOptions(
    title="plant.xml", report_href="report.html", source_href="source.html", source_panel=PANEL
)


def view_data(page: str) -> dict[str, Any]:
    match = re.search(r'<script type="application/json" id="view-data">(.*?)</script>', page, re.S)
    assert match is not None
    data: dict[str, Any] = json.loads(match.group(1))
    return data


def test_the_panel_is_there_only_with_a_source_page() -> None:
    page = render_view_page(OPTIONS)
    assert 'id="xml-panel"' in page
    assert '<a class="source-link" href="source.html">XML</a>' in page
    assert view_data(page)["source"] == {**PANEL, "href": "source.html"}
    plain = render_view_page(ViewOptions(title="plant.xml"))
    assert 'id="xml-panel"' not in plain
    assert "source" not in view_data(plain)
    # a link without data, or data without a link, gives no panel either
    assert 'id="xml-panel"' not in render_view_page(ViewOptions(source_href="source.html"))
    assert 'id="xml-panel"' not in render_view_page(ViewOptions(source_panel=PANEL))


def test_the_panel_markup_is_safe() -> None:
    hostile = {**PANEL, "lines": [[7], ["</script><script>alert(1)</script>"]]}
    page = render_view_page(
        ViewOptions(source_href='s"ource.html', source_panel=hostile, title="<b>")
    )
    assert "</script><script>alert(1)" not in page
    assert 'href="s&quot;ource.html"' in page
    assert not re.search(r"\son[a-z]+\s*=", page)
    assert page.count("<script>") == 1


# ---------------------------------------------------------------------------- the panel script

HARNESS = r"""
const fs = require('fs');
const [dataText, stepsText] = process.argv.slice(-2);
const listeners = {};
const queue = [];
function text(node) {
  return node.ownText + node.children.map(text).join('');
}
function make(tag, attrs) {
  const node = { tag: tag, attrs: Object.assign({}, attrs || {}), children: [], ownText: '',
    className: '', offsetTop: 0, offsetHeight: 18, scrollTop: 0, listeners: {},
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    appendChild(child) {
      this.children.push(child); child.offsetTop = this.children.length * 18; return child;
    },
    replaceChildren() { this.children = []; },
    removeChild(child) { this.children.splice(this.children.indexOf(child), 1); return child; },
    get firstChild() { return this.children[0] || null; },
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); }
  };
  Object.defineProperty(node, 'textContent', {
    get() { return text(node); },
    set(value) { node.ownText = String(value); node.children = []; }
  });
  const classes = new Set();
  node.classList = {
    toggle(name) {
      if (classes.has(name)) { classes.delete(name); return false; }
      classes.add(name); return true;
    },
    contains(name) { return classes.has(name); }
  };
  return node;
}
const frames = { drawing: make('iframe'), graph: make('iframe') };
frames.drawing.contentWindow = { frame: 'drawing' };
frames.graph.contentWindow = { frame: 'graph' };
const elements = { 'view-data': { textContent: dataText }, 'drawing-frame': frames.drawing,
  'graph-frame': frames.graph, current: make('span'), links: make('span') };
function sourceLink() {
  const box = elements.links.children[0];
  const found = box ? box.children.find((c) => c.className === 'source-link') : null;
  return found ? found.getAttribute('href') : null;
}
['xml-panel', 'xml-where', 'xml-note', 'xml-lines', 'xml-open', 'xml-body', 'xml-toggle']
  .forEach((id) => { elements[id] = make(id === 'xml-open' ? 'a' : 'div'); });
let hash = '';
global.window = {
  name: '',
  location: {
    get hash() { return hash; },
    set hash(value) {
      const next = value === '' ? '' : '#' + String(value).replace(/^#/, '');
      if (next !== hash) { hash = next; queue.push('hashchange'); }
    }
  },
  addEventListener(type, fn) { (listeners[type] = listeners[type] || []).push(fn); }
};
global.document = {
  getElementById(id) { return elements[id]; },
  querySelectorAll(selector) { throw new Error('unexpected selector ' + selector); },
  createElement(tag) { return make(tag); },
  createTextNode(value) { const node = make('#text'); node.ownText = String(value); return node; },
  body: make('body')
};
function fire(type, event) { (listeners[type] || []).forEach((fn) => fn(event || {})); }
function flush() { while (queue.length) { fire(queue.shift()); } }
function snapshot() {
  const note = elements['xml-note'];
  const noteLink = note.children.find((c) => c.tag === 'a');
  return {
    where: elements['xml-where'].textContent,
    note: note.textContent,
    noteLink: noteLink ? noteLink.getAttribute('href') : null,
    open: elements['xml-open'].getAttribute('href'),
    openText: elements['xml-open'].textContent,
    sourceLink: sourceLink(),
    rows: elements['xml-lines'].children.map((row) => row.className === 'gap'
      ? ['gap', row.textContent]
      : [row.children[0].textContent, row.children[1].textContent, row.className]),
    collapsed: elements['xml-panel'].classList.contains('collapsed'),
    toggle: elements['xml-toggle'].textContent,
    expanded: elements['xml-toggle'].getAttribute('aria-expanded')
  };
}
const steps = JSON.parse(stepsText);
const out = [];
eval(fs.readFileSync(0, 'utf8'));  // the harness only: the page's own script, which has no eval
flush();
out.push(snapshot());
steps.forEach((step) => {
  if ('hash' in step) { window.location.hash = step.hash; }
  if ('from' in step) {
    fire('message', { source: frames[step.from].contentWindow, data: step.data });
  }
  if ('click' in step) { (elements[step.click].listeners.click || []).forEach((fn) => fn({})); }
  flush();
  out.push(snapshot());
});
process.stdout.write(JSON.stringify(out));
"""

needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def run_panel(steps: list[dict[str, Any]], panel: dict[str, Any] = PANEL) -> list[dict[str, Any]]:
    assert NODE is not None
    page = render_view_page(ViewOptions(source_href="source.html", source_panel=panel))
    data = re.search(r'<script type="application/json" id="view-data">(.*?)</script>', page, re.S)
    script = re.search(r"<script>\n(.*?)\n</script>", page, re.S)
    assert data is not None
    assert script is not None
    result = subprocess.run(
        [NODE, "-e", HARNESS, "--", data.group(1), json.dumps(steps)],
        input=script.group(1),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    snapshots: list[dict[str, Any]] = json.loads(result.stdout)
    return snapshots


@needs_node
def test_nothing_selected_links_to_the_whole_file() -> None:
    (first,) = run_panel([])
    assert first["where"] == "No element selected"
    assert first["open"] == "source.html"
    assert first["openText"] == "open the whole file"
    assert "Select an element" in first["note"]
    assert first["rows"] == []


@needs_node
def test_an_element_with_findings_shows_its_lines() -> None:
    _, shown = run_panel([{"hash": "node=urn%3Ax%3Ae10"}])
    assert shown["where"] == "Element at line 10"
    assert shown["open"] == "source.html#node=urn%3Ax%3Ae10"
    assert shown["openText"] == "open the whole file at this line"
    assert shown["note"] == ""
    assert [row[0] for row in shown["rows"]] == [str(n) for n in range(7, 14)]
    assert [row[0] for row in shown["rows"] if row[2] == "row in"] == ["10"]
    assert shown["rows"][3][1] == "<line 10/>"
    assert shown["sourceLink"] == "source.html#node=urn%3Ax%3Ae10"


@needs_node
def test_a_long_element_shows_a_gap() -> None:
    _, shown = run_panel([{"hash": "node=urn%3Ax%3Abig"}])
    assert shown["where"] == "Element at lines 100 to 199"
    numbers = [row[0] for row in shown["rows"]]
    assert numbers[:4] == ["97", "98", "99", "100"]
    gap = numbers.index("gap")
    assert numbers[gap - 1] == "139"
    assert numbers[gap + 1 :] == ["199", "200"]
    assert "Lines 140 to 198 of the element are left out" in shown["rows"][gap][1]
    assert [row[2] for row in shown["rows"] if row[0] in ("99", "100", "199", "200")] == [
        "row",
        "row in",
        "row in",
        "row",
    ]


@needs_node
def test_an_element_without_findings_shows_its_range_and_a_link() -> None:
    _, shown = run_panel([{"hash": "node=urn%3Ax%3Aplain"}])
    assert shown["where"] == "Element at lines 50 to 52"
    assert shown["rows"] == []
    assert "only for elements with findings" in shown["note"]
    assert "Open lines 50 to 52 in the XML view" in shown["note"]
    assert shown["noteLink"] == "source.html#node=urn%3Ax%3Aplain"


@needs_node
def test_an_identifier_without_lines() -> None:
    for fragment in ("node=urn%3Ax%3Aunknown", "node=other%3Abig", "node=urn%3Ax%3A"):
        _, shown = run_panel([{"hash": fragment}])
        assert shown["where"] == "This element has no lines of its own in the file", fragment
        assert shown["rows"] == []


@needs_node
def test_the_panel_follows_a_selection_from_either_frame() -> None:
    message = {"type": "dexpi-kg-select", "node": "urn:x:e10"}
    for frame in ("drawing", "graph"):
        _, shown = run_panel([{"from": frame, "data": message}])
        assert shown["where"] == "Element at line 10", frame


@needs_node
def test_the_panel_collapses_and_opens_again() -> None:
    _, closed, opened = run_panel([{"click": "xml-toggle"}, {"click": "xml-toggle"}])
    assert closed["collapsed"] is True
    assert closed["toggle"] == "Show XML"
    assert closed["expanded"] == "false"
    assert opened["collapsed"] is False
    assert opened["toggle"] == "Hide XML"
    assert opened["expanded"] == "true"


@needs_node
def test_a_problem_with_the_file_is_shown() -> None:
    panel = {
        **PANEL,
        "problem": "The file could not be decoded.",
        "nodes": {"prefix": "", "keys": [], "ranges": []},
    }
    first, shown = run_panel([{"hash": "node=urn%3Ax%3Ae10"}], panel)
    assert first["note"] == "The file could not be decoded."
    assert shown["note"] == "The file could not be decoded."
