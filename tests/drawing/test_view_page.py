"""The side-by-side page ``view.html`` (architecture decision record 0012).

Checked here: the page loads nothing from the network, its script runs under a hash-based
Content-Security-Policy, every string is escaped, the output is deterministic, and the fragment
handling: the script is run with Node.js (when it is installed) against a small stand-in for the
browser objects it uses, so that the addresses given to the two frames, the header links and the
answer to a selection message from either frame are checked without a browser. The behaviour in a
real browser was checked by hand. The drawing page's own message is checked here too.
"""

from __future__ import annotations

import dataclasses
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from drawing_helpers import ROOT

from dexpi_kg.drawing import VIEW_FILE, ViewOptions, render_view_page, write_view_page
from dexpi_kg.export.safe_write import UnsafePathError

TEMPLATES = ROOT / "src" / "dexpi_kg" / "drawing" / "templates"
VIEW_SCRIPT = TEMPLATES / "view.js"
NODE = shutil.which("node")
_DATA = re.compile(r'<script type="application/json" id="view-data">(.*?)</script>', re.S)

OPTIONS = ViewOptions(
    title="plant.xml",
    drawing_href="drawing.html",
    graph_href="../../graph.html",
    report_href="../../report.html",
)


def view_data(page: str) -> dict[str, Any]:
    match = _DATA.search(page)
    assert match is not None
    data: dict[str, Any] = json.loads(match.group(1))
    return data


@pytest.fixture(scope="module")
def page() -> str:
    return render_view_page(OPTIONS)


# ------------------------------------------------------------------------------ self-contained


def test_the_page_loads_nothing_from_the_network(page: str) -> None:
    rest = _DATA.sub("", page)
    assert "http:" not in rest
    assert "https:" not in rest
    lowered = rest.lower()
    for marker in ("<link", "<img", "@import", "url(", " src=", "<script src"):
        assert marker not in lowered, marker
    # the two frames get their address from the script, from the page data
    assert lowered.count("<iframe") == 2
    hrefs = re.findall(r'href="([^"]*)"', rest)
    assert set(hrefs) == {"../../report.html", "drawing.html", "../../graph.html"}


def test_the_script_runs_under_a_hash_based_content_security_policy(page: str) -> None:
    rest = _DATA.sub("", page)
    assert re.search(r"\son[a-z]+\s*=", rest) is None, "no event handler attributes"
    assert "eval(" not in rest
    assert "new Function(" not in rest
    assert "javascript:" not in rest.lower()
    assert "innerHTML" not in rest
    assert "setTimeout(" not in rest
    assert len(re.findall(r"<script>(.*?)</script>", rest, re.S)) == 1


PAGES = {
    "report": "../../report.html",
    "graph": "../../graph.html",
    "drawing": "drawing.html",
    "view": "view.html",
}


def test_the_page_data_names_the_pages_and_the_neighbourhood(page: str) -> None:
    assert view_data(page) == {
        "drawing": "drawing.html",
        "graph": "../../graph.html",
        "hops": 2,
        "pages": PAGES,
    }


def test_the_drawing_takes_about_sixty_percent_of_the_width(page: str) -> None:
    assert "#drawing-pane { flex: 0 0 60%;" in page
    assert page.index('id="drawing-frame"') < page.index('id="graph-frame"')


def test_the_header_offers_the_shared_links_to_every_other_view(page: str) -> None:
    """The same set as every page (dexpi_kg.viz.navigation), this page as text."""
    header = page[page.index('<header id="top">') : page.index("</header>")]
    assert (
        '<span id="links"><span class="views">'
        '<a class="report-link" href="../../report.html">Report</a> '
        '<a class="graph-link" href="../../graph.html">Graph</a> '
        '<a class="drawing-link" href="drawing.html">Drawing</a> '
        '<span class="current view-link" aria-current="page">Side by side</span>'
        "</span></span>"
    ) in header


def test_without_a_report_there_is_no_report_link() -> None:
    page = render_view_page(ViewOptions(title="x"))
    header = page[page.index('<header id="top">') : page.index("</header>")]
    assert "report-link" not in header
    assert view_data(page) == {
        "drawing": "drawing.html",
        "graph": "graph.html",
        "hops": 2,
        "pages": {"drawing": "drawing.html", "graph": "graph.html", "view": "view.html"},
    }


def test_the_page_is_deterministic(page: str) -> None:
    assert render_view_page(OPTIONS) == page


def test_titles_and_links_are_escaped() -> None:
    hostile = '<script>alert("x")</script>&"'
    page = render_view_page(
        ViewOptions(title=hostile, drawing_href=hostile, graph_href=hostile, report_href=hostile)
    )
    assert "<script>alert" not in page
    assert page.count("<script") == 2  # the data block and the one script
    data_text = _DATA.search(page)
    assert data_text is not None
    assert "<" not in data_text.group(1)
    assert view_data(page)["drawing"] == hostile


def test_the_neighbourhood_is_checked() -> None:
    for hops in (0, 9, -1):
        with pytest.raises(ValueError, match="hops"):
            render_view_page(ViewOptions(hops=hops))
    assert view_data(render_view_page(ViewOptions(hops=3)))["hops"] == 3


def test_the_safe_writer_is_used(tmp_path: Path) -> None:
    path = write_view_page(tmp_path, OPTIONS, relative_name="sub/" + VIEW_FILE)
    assert path == tmp_path / "sub" / "view.html"
    assert path.read_text(encoding="utf-8") == render_view_page(OPTIONS)
    with pytest.raises(UnsafePathError):
        write_view_page(tmp_path, OPTIONS, relative_name="../view.html")


# ------------------------------------------------------------------------- fragment handling

#: A stand-in for the browser objects view.js uses. Steps: {"hash": text} sets the address
#: fragment and fires "hashchange" when it changed; {"from": "drawing" | "graph" | "other",
#: "data": value} delivers a message from that window. A snapshot is taken after each step.
HARNESS = r"""
const fs = require('fs');
const [dataText, stepsText] = process.argv.slice(-2);
const listeners = {};
const queue = [];
const posted = [];
function node(attrs) {
  return { attrs: Object.assign({}, attrs || {}), textContent: '', className: '', children: [],
    listeners: {},
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    appendChild(child) { this.children.push(child); return child; },
    removeChild(child) { this.children.splice(this.children.indexOf(child), 1); return child; },
    get firstChild() { return this.children[0] || null; },
    addEventListener(type, fn) { (this.listeners[type] = this.listeners[type] || []).push(fn); } };
}
const frames = { drawing: node(), graph: node() };
frames.drawing.contentWindow = { frame: 'drawing',
  postMessage(message, origin) { posted.push([message, origin]); } };
frames.graph.contentWindow = { frame: 'graph', postMessage() { throw new Error('not here'); } };
const elements = { 'view-data': { textContent: dataText }, 'drawing-frame': frames.drawing,
  'graph-frame': frames.graph, current: node(), links: node() };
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
  createElement(tag) { const n = node(); n.tag = tag; return n; },
  body: node()
};
function fire(type, event) { (listeners[type] || []).forEach((fn) => fn(event || {})); }
function flush() { while (queue.length) { fire(queue.shift()); } }
function link(css) {
  const box = elements.links.children[0];
  const found = box ? box.children.find((c) => c.className.split(' ').indexOf(css) >= 0) : null;
  return found ? (found.tag === 'a' ? found.getAttribute('href') : 'current') : null;
}
function snapshot() {
  return { hash: hash, drawing: frames.drawing.getAttribute('src'),
    graph: frames.graph.getAttribute('src'), drawingLink: link('drawing-link'),
    graphLink: link('graph-link'), reportLink: link('report-link'), viewLink: link('view-link'),
    sourceLink: link('source-link'),
    current: elements.current.textContent, ready: document.body.getAttribute('data-ready'),
    posted: posted.slice() };
}
const steps = JSON.parse(stepsText);
const out = [];
if (steps.length && 'initial' in steps[0]) { hash = steps.shift().initial; }
eval(fs.readFileSync(0, 'utf8'));  // the harness only: the page's own script, which has no eval
flush();
out.push(snapshot());
steps.forEach((step) => {
  if ('hash' in step) { window.location.hash = step.hash; }
  if ('from' in step) {
    const source = step.from === 'other' ? { frame: 'other' } : frames[step.from].contentWindow;
    fire('message', { source: source, data: step.data });
  }
  if ('load' in step) { (frames.drawing.listeners.load || []).forEach((fn) => fn({})); }
  flush();
  out.push(snapshot());
});
process.stdout.write(JSON.stringify(out));
"""


def page_script(page: str) -> str:
    """The one inline script of a page: the shared links (navigation.js) and the page script."""
    scripts = re.findall(r"<script>\n(.*?)\n</script>", _DATA.sub("", page), re.S)
    assert len(scripts) == 1
    return str(scripts[0])


needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def run_view(
    steps: list[dict[str, Any]], hops: int = 2, options: ViewOptions = OPTIONS
) -> list[dict[str, Any]]:
    assert NODE is not None
    page = render_view_page(dataclasses.replace(options, hops=hops))
    data = _DATA.search(page)
    assert data is not None
    result = subprocess.run(
        [NODE, "-e", HARNESS, "--", data.group(1), json.dumps(steps)],
        input=page_script(page),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    snapshots: list[dict[str, Any]] = json.loads(result.stdout)
    return snapshots


IRI = "https://w3id.org/dexpi-kg/id/a b/c"
ENCODED = "https%3A%2F%2Fw3id.org%2Fdexpi-kg%2Fid%2Fa%20b%2Fc"
OTHER = "https://w3id.org/dexpi-kg/id/other"
OTHER_ENCODED = "https%3A%2F%2Fw3id.org%2Fdexpi-kg%2Fid%2Fother"


@needs_node
def test_without_a_fragment_both_frames_open_their_page_plainly() -> None:
    (first,) = run_view([])
    assert first["drawing"] == "drawing.html"
    assert first["graph"] == "../../graph.html"
    assert first["current"] == "Nothing selected"
    assert first["ready"] == "true"
    assert first["drawingLink"] == "drawing.html"
    assert first["reportLink"] == "../../report.html"
    assert first["viewLink"] == "current"
    assert first["sourceLink"] is None  # no source page: not offered


@needs_node
def test_the_fragment_opens_both_frames_at_the_element_and_the_graph_with_its_neighbourhood() -> (
    None
):
    (first,) = run_view([{"initial": f"#node={ENCODED}"}], hops=3)
    assert first["drawing"] == f"drawing.html#node={ENCODED}"
    assert first["graph"] == f"../../graph.html#node={ENCODED}&hops=3"
    assert first["drawingLink"] == f"drawing.html#node={ENCODED}"
    assert first["graphLink"] == f"../../graph.html#node={ENCODED}"  # the plain page: no hops
    assert first["reportLink"] == f"../../report.html#node={ENCODED}"
    assert first["current"] == f"Element: {IRI}"


@needs_node
def test_a_selection_in_the_drawing_updates_the_graph_and_leaves_the_drawing_alone() -> None:
    first, after = run_view(
        [
            {"initial": f"#node={ENCODED}"},
            {"from": "drawing", "data": {"type": "dexpi-kg-select", "node": OTHER}},
        ]
    )
    assert after["hash"] == f"#node={OTHER_ENCODED}"
    assert after["graph"] == f"../../graph.html#node={OTHER_ENCODED}&hops=2"
    # the drawing already shows the element it reported: its frame is not navigated again
    assert after["drawing"] == first["drawing"]
    assert after["drawingLink"] == f"drawing.html#node={OTHER_ENCODED}"
    assert after["current"] == f"Element: {OTHER}"


@needs_node
def test_a_selection_in_the_graph_moves_only_the_drawing() -> None:
    """The graph pane is not re-filtered or re-arranged around its own selection (no jumping);
    only the drawing follows. A later selection in the drawing moves the graph again, even back to
    the element the graph frame was last sent to (the fragment is then spelt in the other order,
    since the same fragment would not fire hashchange in the frame).
    """
    first, after, back, again = run_view(
        [
            {"initial": f"#node={ENCODED}"},
            {"from": "graph", "data": {"type": "dexpi-kg-select", "node": OTHER}},
            {"from": "drawing", "data": {"type": "dexpi-kg-select", "node": IRI}},
            {"from": "drawing", "data": {"type": "dexpi-kg-select", "node": OTHER}},
        ]
    )
    assert after["hash"] == f"#node={OTHER_ENCODED}"
    assert after["drawing"] == f"drawing.html#node={OTHER_ENCODED}"
    assert after["graph"] == first["graph"]  # the graph frame is not navigated
    assert after["graphLink"] == f"../../graph.html#node={OTHER_ENCODED}"
    assert after["current"] == f"Element: {OTHER}"
    assert back["hash"] == f"#node={ENCODED}"
    assert back["graph"] == f"../../graph.html#hops=2&node={ENCODED}"
    assert back["drawing"] == after["drawing"]  # the drawing reported it: left alone
    assert again["graph"] == f"../../graph.html#node={OTHER_ENCODED}&hops=2"


@needs_node
def test_a_new_fragment_after_a_graph_selection_moves_the_graph_again() -> None:
    first, _, after = run_view(
        [
            {"initial": f"#node={ENCODED}"},
            {"from": "graph", "data": {"type": "dexpi-kg-select", "node": OTHER}},
            {"hash": f"node={ENCODED}"},
        ]
    )
    assert after["graph"] == f"../../graph.html#hops=2&node={ENCODED}"
    assert after["graph"] != first["graph"]
    assert after["drawing"] == f"drawing.html#node={ENCODED}"


def test_the_frames_are_named_so_the_panes_open_their_header_links_in_place_of_the_view() -> None:
    page = render_view_page(OPTIONS)
    assert 'name="dexpi-kg-view-drawing"' in page
    assert 'name="dexpi-kg-view-graph"' in page
    # the links between the views leave a pane: navigation.js sets the target
    shared = (ROOT / "src" / "dexpi_kg" / "viz" / "templates" / "navigation.js").read_text(
        encoding="utf-8"
    )
    assert "var IN_PANE = /^dexpi-kg-view-/.test(window.name || '');" in shared
    assert "if (IN_PANE) { item.setAttribute('target', '_parent'); }" in shared
    viewer = (ROOT / "src" / "dexpi_kg" / "viz" / "templates" / "viewer.js").read_text(
        encoding="utf-8"
    )
    assert (
        "if (/^dexpi-kg-view-/.test(window.name)) { link.setAttribute('target', '_parent'); }"
        in (viewer)
    )


@needs_node
def test_a_new_fragment_updates_both_frames() -> None:
    _, after = run_view([{"initial": ""}, {"hash": f"node={ENCODED}"}])
    assert after["drawing"] == f"drawing.html#node={ENCODED}"
    assert after["graph"] == f"../../graph.html#node={ENCODED}&hops=2"


@needs_node
def test_other_messages_are_ignored() -> None:
    steps: list[dict[str, Any]] = [
        {"initial": f"#node={ENCODED}"},
        {"from": "other", "data": {"type": "dexpi-kg-select", "node": OTHER}},
        {"from": "drawing", "data": {"type": "something-else", "node": OTHER}},
        {"from": "graph", "data": {"type": "dexpi-kg-select", "node": 7}},
        {"from": "graph", "data": {"type": "dexpi-kg-select", "node": ""}},
        {"from": "graph", "data": "dexpi-kg-select"},
        {"from": "graph", "data": None},
        {"from": "graph", "data": {"type": "dexpi-kg-select", "node": IRI}},  # already shown
    ]
    snapshots = run_view(steps)
    assert all(s == snapshots[0] for s in snapshots[1:])


def test_the_drawing_page_announces_a_selection_to_the_side_by_side_page() -> None:
    script = (TEMPLATES / "drawing.js").read_text(encoding="utf-8")
    assert "window.parent.postMessage({ type: 'dexpi-kg-select', node: iri }, '*');" in script
    assert "window.parent !== window" in script
    # only a click announces; a fragment read on load or on hashchange does not
    pick = script[script.index("function pick(") : script.index("function hashNode(")]
    assert "announce(iri);" in pick
    assert script.count("announce(") == 2  # the definition and the click


def test_the_view_script_checks_where_a_message_comes_from() -> None:
    script = VIEW_SCRIPT.read_text(encoding="utf-8")
    assert "event.source === frames[name].contentWindow" in script
    assert "message.type !== 'dexpi-kg-select'" in script
    # the page itself sends only the graph's path on to the drawing frame
    assert script.count("postMessage(") == 1
    assert "target.postMessage({ type: 'dexpi-kg-path', nodes: path }, '*');" in script
    assert "if (from === 'graph' && message && typeof message === 'object' &&" in script


@needs_node
def test_the_path_of_the_graph_pane_is_passed_on_to_the_drawing() -> None:
    """Only from the graph frame, only strings, and again when the drawing loads."""
    steps: list[dict[str, Any]] = [
        {"initial": f"#node={ENCODED}"},
        {"from": "graph", "data": {"type": "dexpi-kg-path", "nodes": [IRI, 7, "", OTHER]}},
        {"from": "drawing", "data": {"type": "dexpi-kg-path", "nodes": ["x"]}},
        {"from": "other", "data": {"type": "dexpi-kg-path", "nodes": ["x"]}},
        {"load": True},
        {"from": "graph", "data": {"type": "dexpi-kg-path", "nodes": []}},
    ]
    first, path, drawing, other, loaded, cleared = run_view(steps)
    message = {"type": "dexpi-kg-path", "nodes": [IRI, OTHER]}
    assert first["posted"] == []
    assert path["posted"] == [[message, "*"]]
    assert drawing["posted"] == other["posted"] == path["posted"]
    assert loaded["posted"] == [[message, "*"], [message, "*"]]
    assert cleared["posted"][-1] == [{"type": "dexpi-kg-path", "nodes": []}, "*"]
    # a path does not change the element in focus
    assert cleared["hash"] == first["hash"]
    assert cleared["drawing"] == first["drawing"]


@needs_node
def test_the_header_links_follow_the_element_and_offer_the_source_page() -> None:
    options = dataclasses.replace(OPTIONS, source_href="source.html", source_panel=None)
    first, after = run_view([{"initial": ""}, {"hash": f"node={ENCODED}"}], options=options)
    assert first["sourceLink"] == "source.html"
    assert after["sourceLink"] == f"source.html#node={ENCODED}"
    assert after["viewLink"] == "current"
