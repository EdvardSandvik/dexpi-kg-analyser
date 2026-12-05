"""``report.html`` opened on an element or a finding, and its links to the other views.

``#node=<identifier>`` shows only that element's findings, with a line "Showing the n findings of
<element title>; show all"; ``#finding=<finding identifier>`` marks one finding and scrolls to it.
Each finding offers the shared set of links (``dexpi_kg.viz.navigation``) for the views that are
written. The page script is run with Node.js against a small stand-in for the document, with the
rows of a rendered report (skipped when Node.js is not installed).
"""

from __future__ import annotations

import html
import json
import re
import shutil
import subprocess
from typing import Any

import pytest

from dexpi_kg.export.html_report import _SCRIPT, render_report

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

A = "https://w3id.org/dexpi-kg/id/a b"
B = "https://w3id.org/dexpi-kg/id/b"


def finding(identifier: str, iri: str | None, line: int | None = 3) -> dict[str, Any]:
    location: dict[str, Any] = {"file": "plant.xml"}
    if iri is not None:
        location["iri"] = iri
    if line is not None:
        location["line"] = line
    return {
        "findingId": identifier,
        "ruleId": "R-" + identifier,
        "severity": "minor",
        "category": "A",
        "kind": "heuristic",
        "message": "m",
        "rationale": "r",
        "fixHint": "f",
        "sources": [],
        "evidence": {},
        "location": location,
    }


REPORT: dict[str, Any] = {
    "schemaVersion": "1",
    "tool": {"name": "t", "version": "1", "catalogueVersion": "1"},
    "dexpiVersions": [],
    "configHash": "h",
    "summary": {"total": 4, "bySeverity": {"minor": 4}, "byCategory": {"A": 4}, "byKind": {}},
    "files": [],
    "findings": [
        finding("F1", A),
        finding("F2", B),
        finding("F3", A, None),
        finding("F4", None, None),
    ],
}
TITLES = {A: "P-101 — CentrifugalPump"}


def rendered(**pages: Any) -> str:
    return render_report(REPORT, element_titles=TITLES, **pages)


def rows(page: str) -> list[dict[str, str]]:
    found = []
    for match in re.finditer(r"<tr class='finding[^>]*>", page):
        attributes = dict(re.findall(r"data-([a-z]+)='([^']*)'", match.group(0)))
        found.append({key: html.unescape(value) for key, value in attributes.items()})
    return found


def test_each_row_names_its_finding_its_element_and_the_element_title() -> None:
    found = rows(rendered())
    assert [(r["finding"], r["node"], r["title"]) for r in found] == [
        ("F1", A, TITLES[A]),
        ("F2", B, B),  # no title: named by its identifier
        ("F3", A, TITLES[A]),
        ("F4", "", ""),
    ]
    assert found[0]["rule"] == "R-F1"


def test_the_links_follow_the_views_that_are_written() -> None:
    plain = rendered()
    assert 'class="views"' not in plain  # no other view: no links at all
    page = rendered(
        graph_pages={"plant.xml": "graph.html"},
        drawing_pages={"plant.xml": ("drawing.html", "view.html")},
        source_links={"F1": ("source.html", 3, 5)},
        source_pages={"plant.xml": "source.html"},
    )
    sets = [
        re.findall(r'<a class="([a-z]+)-link" href="([^"]*)"', block)
        for block in re.findall(r'<span class="views">(.*?)</span>', page)
    ]
    assert [[view for view, _ in links] for links in sets] == [
        ["report", "graph", "drawing", "view", "source"],
        ["report", "graph", "drawing", "view", "source"],
        ["report", "graph", "drawing", "view", "source"],
        ["report"],  # a finding without an element and without lines
    ]
    first = dict(sets[0])
    assert (
        first["report"]
        == "report.html#finding=F1&amp;node=https%3A%2F%2Fw3id.org%2Fdexpi-kg%2Fid%2Fa%20b"
    )
    assert first["graph"] == "graph.html#node=https%3A%2F%2Fw3id.org%2Fdexpi-kg%2Fid%2Fa%20b"
    assert first["source"].endswith("&amp;line=3-5")
    assert "line=" not in dict(sets[1])["source"]  # no lines known: the element only
    without = rendered(graph_pages={"plant.xml": "graph.html"})
    assert "drawing-link" not in without
    assert "view-link" not in without
    assert "source-link" not in without


# ------------------------------------------------------------------- the script, with Node.js

HARNESS = r"""
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const listeners = {};
const scrolled = [];
function element(name) {
  const classes = new Set();
  const node = { name: name, attrs: {}, children: [], ownText: '', hidden: false, listeners: {},
    classList: { add(c) { classes.add(c); }, remove(c) { classes.delete(c); },
      contains(c) { return classes.has(c); } },
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    appendChild(c) { this.children.push(c); return c; },
    addEventListener(t, fn) { this.listeners[t] = fn; },
    scrollIntoView() { scrolled.push(this.name); } };
  Object.defineProperty(node, 'textContent', {
    get() { return this.ownText + this.children.map((c) => c.textContent).join(''); },
    set(v) { this.ownText = String(v); this.children = []; } });
  return node;
}
const rows = input.rows.map(function (r) {
  const row = element(r.finding);
  Object.keys(r).forEach(function (k) { row.attrs['data-' + k] = r[k]; });
  return row;
});
const line = element('focus-line');
line.hidden = true;
let hash = input.hash;
global.window = {
  location: { get hash() { return hash; }, set hash(v) { hash = v ? '#' + v : ''; },
    pathname: '/report.html', search: '' },
  history: { pushState() { hash = ''; } },
  addEventListener(t, fn) { listeners[t] = fn; }
};
global.document = {
  title: 'report',
  getElementById(id) { return id === 'focus-line' ? line : null; },
  querySelectorAll(selector) { return selector === 'tr.finding' ? rows : []; },
  createElement(tag) { return element(tag); },
  createTextNode(text) { const n = element('#text'); n.textContent = text; return n; }
};
function snapshot() {
  return { line: line.hidden ? null : line.textContent,
    shown: rows.filter((r) => !r.hidden).map((r) => r.name),
    marked: rows.filter((r) => r.classList.contains('marked')).map((r) => r.name),
    scrolled: scrolled.splice(0) };
}
eval(input.script);  // the harness only: the report's script, which has no eval
const out = [snapshot()];
input.steps.forEach(function (step) {
  if (step === 'show all') {
    const all = line.children.find((c) => c.name === 'a');
    all.listeners.click({ preventDefault() {} });
  } else {
    hash = step; listeners.hashchange();
  }
  out.push(snapshot());
});
process.stdout.write(JSON.stringify(out));
"""


def run(hash_: str, steps: list[str] | None = None) -> list[dict[str, Any]]:
    assert NODE is not None
    payload = {"rows": rows(rendered()), "script": _SCRIPT, "hash": hash_, "steps": steps or []}
    result = subprocess.run(
        [NODE, "-e", HARNESS],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    out: list[dict[str, Any]] = json.loads(result.stdout)
    return out


ENCODED_A = "https%3A%2F%2Fw3id.org%2Fdexpi-kg%2Fid%2Fa%20b"


@needs_node
def test_without_a_fragment_every_finding_is_shown() -> None:
    (first,) = run("")
    assert first == {"line": None, "shown": ["F1", "F2", "F3", "F4"], "marked": [], "scrolled": []}


@needs_node
def test_a_node_fragment_shows_only_that_elements_findings_and_show_all_undoes_it() -> None:
    first, after = run(f"#node={ENCODED_A}", ["show all"])
    assert first["shown"] == ["F1", "F3"]
    assert first["line"] == f"Showing the 2 findings of {TITLES[A]}; show all."
    assert first["scrolled"] == ["F1"]
    assert after == {"line": None, "shown": ["F1", "F2", "F3", "F4"], "marked": [], "scrolled": []}


@needs_node
def test_an_element_without_findings_says_so() -> None:
    (first,) = run("#node=urn%3Anothing")
    assert first["shown"] == []
    assert first["line"] == "No findings of urn:nothing; show all."
    assert first["scrolled"] == ["focus-line"]


@needs_node
def test_a_finding_fragment_marks_one_finding_and_scrolls_to_it() -> None:
    first, other, gone = run(f"#finding=F3&node={ENCODED_A}", ["#finding=F2", "#finding=nope"])
    assert first["marked"] == ["F3"]
    assert first["shown"] == ["F1", "F2", "F3", "F4"]  # marked, not filtered
    assert first["scrolled"] == ["F3"]
    assert first["line"] == f"Marked: finding F3 (R-F3) of {TITLES[A]}."
    assert other["marked"] == ["F2"]
    assert gone["marked"] == []
    assert gone["line"] is None
