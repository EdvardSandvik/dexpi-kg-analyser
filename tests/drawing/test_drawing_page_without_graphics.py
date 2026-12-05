"""``drawing.html`` of a file without Proteus graphics holds only what its panel shows.

Nothing can be drawn or highlighted, so the page data keeps only the findings (keyed by node or
edge identifier, with the fields the panel shows), the two ends of each edge with findings, no
adjacency and no Proteus ``ID`` values. ``#node=`` still works: the script (run with Node.js
against a stand-in for the browser objects, skipped without Node.js) names the element, says the
file has no drawing information and lists the element's findings. Pages with graphics keep the
full data.
"""

from __future__ import annotations

import dataclasses
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import quote

import pytest
from drawing_helpers import PUBLIC, ROOT

from dexpi_kg.api import analyse
from dexpi_kg.drawing import PageOptions, render_drawing_page
from dexpi_kg.drawing.page import PANEL_FIELDS, build_page_data
from dexpi_kg.drawing.reader import read_drawing_file
from dexpi_kg.kg import KnowledgeGraph

C01 = PUBLIC / "C01V04-VER.EX01.xml"
NO_GRAPHICS = PUBLIC / "E01V02-VER.EX01.xml"
SCRIPT = ROOT / "src" / "dexpi_kg" / "drawing" / "templates" / "drawing.js"
#: The page script starts with the shared links between the views.
SCRIPT_START = "/* Links between the views"
NODE = shutil.which("node")
_DATA = re.compile(
    r'<script type="application/json" id="(?:drawing|route)-data">(.*?)</script>', re.S
)

Analysed = tuple[KnowledgeGraph, Mapping[str, Any]]


def page_data(page: str) -> dict[str, Any]:
    match = _DATA.search(page)
    assert match is not None
    data: dict[str, Any] = json.loads(match.group(1))
    return data


def analysed(path: Path) -> Analysed:
    result = analyse(path, environ={})
    graph = result.files[0].graph
    assert graph is not None
    return graph, result.report


@pytest.fixture(scope="module")
def empty() -> Analysed:
    return analysed(NO_GRAPHICS)


@pytest.fixture(scope="module")
def c01() -> Analysed:
    return analysed(C01)


def edge_report(graph: KnowledgeGraph) -> tuple[str, dict[str, Any]]:
    edge = next(e for e in graph.edges() if e.type == "FLOWS_TO")
    finding = {
        "findingId": "F1",
        "ruleId": "R1",
        "category": "A",
        "kind": "standard",
        "severity": "important",
        "title": "t",
        "message": "m",
        "location": {"iri": edge.iri},
    }
    return edge.iri, {"findings": [finding]}


# ---------------------------------------------------------------------------------- page data


def test_the_page_holds_only_the_findings_and_no_graph(empty: Analysed) -> None:
    graph, report = empty
    data = build_page_data(read_drawing_file(NO_GRAPHICS), graph, report, PageOptions())
    assert data["meta"]["hasGraphics"] is False
    assert (data["nodes"], data["ids"], data["adjacency"], data["edges"]) == ([], [], [], {})
    with_node = [f for f in report["findings"] if f.get("location", {}).get("iri")]
    assert with_node
    assert set(data["findings"]) == {f["location"]["iri"] for f in with_node}
    assert set(data["findings"]) <= set(graph.nodes())
    for entries in data["findings"].values():
        for entry in entries:
            assert set(entry) <= set(PANEL_FIELDS)
            assert {"findingId", "severity", "ruleId", "title", "message"} <= set(entry)


def test_an_edge_finding_keeps_both_ends_without_graphics(c01: Analysed) -> None:
    graph, _ = c01
    iri, report = edge_report(graph)
    model = dataclasses.replace(read_drawing_file(C01), has_graphics=False)
    data = build_page_data(model, graph, report, PageOptions())
    edge = next(e for e in graph.edges() if e.iri == iri)
    assert sorted(data["nodes"]) == sorted({edge.source, edge.target})
    assert data["adjacency"] == [[] for _ in data["nodes"]]
    source, target = data["edges"][iri]
    assert (data["nodes"][source], data["nodes"][target]) == (edge.source, edge.target)
    assert data["findings"] == {
        iri: [
            {
                "findingId": "F1",
                "message": "m",
                "ruleId": "R1",
                "severity": "important",
                "title": "t",
            }
        ]
    }


def test_a_page_with_graphics_keeps_the_whole_graph(c01: Analysed) -> None:
    graph, report = c01
    data = build_page_data(read_drawing_file(C01), graph, report, PageOptions())
    assert data["nodes"] == list(graph.nodes())
    assert len(data["ids"]) == len(data["adjacency"]) == len(data["nodes"])
    entry = next(iter(data["findings"].values()))[0]
    assert "findingId" in entry


def _generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "gen_bench_plant", ROOT / "scripts" / "gen_bench_plant.py"
    )
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["gen_bench_plant"] = module
    spec.loader.exec_module(module)
    return module


def test_a_large_file_without_graphics_gives_a_small_page(tmp_path: Path) -> None:
    """The benchmark plant has no graphics; the page grows with the findings, not the graph."""
    path = _generator().write_plant(tmp_path / "plant.xml", 1500, seed=1)
    graph, report = analysed(path)
    model = read_drawing_file(path)
    assert not model.has_graphics
    page = render_drawing_page(model, graph, report)
    data = page_data(page)
    assert data["nodes"] == []
    full = sum(len(iri) for iri in graph.nodes())
    size = len(_DATA.search(page).group(1))  # type: ignore[union-attr]
    # the elements with findings are described too, which follows the findings
    described = len(json.dumps(data["details"])) + len(json.dumps(data["attributeNames"]))
    assert set(data["details"]) == set(data["findings"])
    assert size - described < full / 2
    # what is left is the findings and the descriptions of their elements
    findings = json.dumps(data["findings"])
    assert len(findings) + described > 0.9 * size


# ------------------------------------------------------------------- the script, with Node.js

_HARNESS = r"""
const fs = require('fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
const byId = {};
function element(id) {
  const classes = new Set();
  const el = {
    id: id, textContent: '', hidden: false, className: '', style: { setProperty() {} },
    children: [], attributes: {},
    classList: { add(c) { classes.add(c); }, remove(c) { classes.delete(c); },
      contains(c) { return classes.has(c); } },
    setAttribute(k, v) { this.attributes[k] = String(v); },
    getAttribute(k) { return k in this.attributes ? this.attributes[k] : null; },
    addEventListener() {}, appendChild(child) { this.children.push(child); return child; },
    removeChild(child) { this.children.splice(this.children.indexOf(child), 1); return child; },
    get firstChild() { return this.children[0] || null; },
    getBoundingClientRect() { return { left: 0, top: 0, width: 0, height: 0 }; },
    querySelectorAll() { return []; },
  };
  return el;
}
function get(id) { if (!(id in byId)) { byId[id] = element(id); } return byId[id]; }
byId['drawing-data'] = element('drawing-data');
byId['drawing-data'].textContent = input.data;
const listeners = {};
global.window = {
  name: '', parent: null, location: { hash: input.hash },
  addEventListener(type, fn) { listeners[type] = fn; },
};
window.parent = window;
global.document = {
  getElementById: get,
  querySelector() { return get('svg'); },
  querySelectorAll() { return []; },
  documentElement: element('html'),
  body: element('body'),
  createElement(tag) { return element(tag); },
  createTextNode(text) { return { textContent: text, children: [] }; },
};
eval(input.script);  // the page's own script: navigation.js and drawing.js
function text(node) {
  return (node.textContent || '') + node.children.map(text).join('');
}
function links(node) {
  const found = [];
  (function walk(n) {
    if (n.attributes && n.attributes.href !== undefined) {
      found.push([n.className, n.attributes.href]);
    }
    (n.children || []).forEach(walk);
  }(node));
  return found;
}
console.log(JSON.stringify({
  name: get('focus-name').textContent,
  elements: text(get('focus-elements')),
  note: get('focus-note').textContent,
  detailHidden: get('focus-detail').hidden,
  findings: get('findings').children.map(text),
  none: get('findings-none').hidden ? '' : get('findings-none').textContent,
  graphLink: (links(get('links')).find((l) => l[0] === 'graph-link') || [null, null])[1],
  headerLinks: links(get('links')),
  elementLinks: links(get('focus-elements')),
  findingLinks: links(get('findings')),
}));
"""

needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


def run_script(page: str, hash_: str) -> dict[str, Any]:
    assert NODE is not None
    match = _DATA.search(page)
    assert match is not None
    script = page[page.rindex("<script>\n") + len("<script>\n") : page.rindex("</script>")]
    assert script.startswith(SCRIPT_START)
    assert SCRIPT.read_text(encoding="utf-8") in script
    payload = {"data": match.group(1), "hash": hash_, "script": script}
    result = subprocess.run(
        [NODE, "-e", _HARNESS],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    out: dict[str, Any] = json.loads(result.stdout)
    return out


@needs_node
def test_the_fragment_names_the_element_and_lists_its_findings(empty: Analysed) -> None:
    graph, report = empty
    page = render_drawing_page(
        read_drawing_file(NO_GRAPHICS), graph, report, PageOptions(graph_href="graph.html")
    )
    iri = next(iter(page_data(page)["findings"]))
    shown = run_script(page, "#node=" + quote(iri, safe=""))
    # named by its description, not its identifier, which is still listed
    assert shown["name"] == page_data(page)["details"][iri]["title"]
    assert iri in shown["elements"]
    assert shown["note"] == (
        "This file contains no drawing information, so the element cannot be shown on a drawing."
    )
    assert shown["detailHidden"] is False
    assert len(shown["findings"]) == 1
    assert "META-FAIR-001" in shown["findings"][0]
    assert shown["graphLink"] == "graph.html#node=" + quote(iri, safe="")


@needs_node
def test_a_node_without_findings_says_so(empty: Analysed) -> None:
    graph, report = empty
    page = render_drawing_page(read_drawing_file(NO_GRAPHICS), graph, report)
    other = next(n for n in graph.nodes() if n not in page_data(page)["findings"])
    for iri in (other, "constructor"):
        shown = run_script(page, "#node=" + quote(iri, safe=""))
        assert shown["name"] == iri
        assert "no drawing information" in shown["note"]
        assert shown["findings"] == []
        assert shown["none"] == "This element has no findings."


@needs_node
def test_an_edge_lists_its_own_findings_and_those_of_its_ends(c01: Analysed) -> None:
    graph, _ = c01
    iri, report = edge_report(graph)
    edge = next(e for e in graph.edges() if e.iri == iri)
    report["findings"].append(
        {
            "findingId": "F2",
            "ruleId": "R2",
            "severity": "minor",
            "title": "end",
            "message": "",
            "location": {"iri": edge.source},
        }
    )
    model = dataclasses.replace(read_drawing_file(C01), has_graphics=False)
    page = render_drawing_page(model, graph, report)
    shown = run_script(page, "#node=" + quote(iri, safe=""))
    assert [f.split(" ")[1] for f in shown["findings"]] == ["R1", "R2"]
