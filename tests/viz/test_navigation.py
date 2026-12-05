"""The one definition of the links between the views (``dexpi_kg.viz.navigation``).

Every page that shows an element or a finding offers the same set (Report, Graph, Drawing, Side by
side, XML) in the same order. The report writes it in Python; the four script pages get the same
definition through ``navigation.js``. These tests check the Python side, run the script side with
Node.js against a small stand-in for the document (skipped when Node.js is not installed) and
compare both, and check that each page carries the shared script exactly once.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from typing import Any

import pytest
from viz_helpers import ROOT, make_report, view_of

from dexpi_kg.drawing import DrawingModel, PageOptions, ViewOptions, render_view_page
from dexpi_kg.drawing.page import render_drawing_page
from dexpi_kg.drawing.reader import read_drawing_file
from dexpi_kg.schema import load_schema
from dexpi_kg.source import SourceOptions, read_source, render_source_page
from dexpi_kg.viz import VizOptions, build_view_data, render_graph_html
from dexpi_kg.viz.navigation import (
    FINDING_VIEWS,
    VIEWS,
    encode_component,
    fragment,
    links_html,
    navigation_script,
)

NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

IRI = "https://w3id.org/dexpi-kg/id/a b/c?d=1&e"
FINDING = "F-0123 4&5"
ALL_PAGES = {
    "report": "../../report.html",
    "graph": "../../graph.html",
    "drawing": "drawing.html",
    "view": "view.html",
    "source": "source.html",
}


def test_the_set_order_and_words_are_defined_once() -> None:
    assert [view[0] for view in VIEWS] == ["report", "graph", "drawing", "view", "source"]
    assert [view[1] for view in VIEWS] == ["Report", "Graph", "Drawing", "Side by side", "XML"]
    assert sorted(FINDING_VIEWS) == ["report", "source"]


def test_the_encoding_is_that_of_encode_uri_component() -> None:
    assert encode_component("a b/c?d=1&e#f") == "a%20b%2Fc%3Fd%3D1%26e%23f"
    assert encode_component("-_.!~*'()") == "-_.!~*'()"
    assert encode_component("æ—") == "%C3%A6%E2%80%94"


def test_the_fragment_rule() -> None:
    encoded = encode_component(IRI)
    assert fragment("graph", IRI) == f"#node={encoded}"
    assert fragment("graph", IRI, FINDING) == f"#node={encoded}"  # no finding in the graph
    assert (
        fragment("report", IRI, FINDING) == f"#finding={encode_component(FINDING)}&node={encoded}"
    )
    assert fragment("source", None, FINDING) == f"#finding={encode_component(FINDING)}"
    assert fragment("drawing") == ""


def hrefs(markup: str) -> list[tuple[str, str]]:
    return re.findall(r'<a class="([^"]+)" href="([^"]*)">', markup)


def test_the_links_of_an_element_leave_out_the_views_not_written() -> None:
    markup = links_html({**ALL_PAGES, "drawing": None, "view": ""}, IRI)
    assert [css for css, _ in hrefs(markup)] == ["report-link", "graph-link", "source-link"]
    assert links_html({}, IRI) == ""


def test_the_page_itself_is_text_and_a_finding_without_element_opens_where_it_can() -> None:
    markup = links_html(ALL_PAGES, IRI, current="drawing")
    assert '<span class="current drawing-link" aria-current="page">Drawing</span>' in markup
    assert "drawing.html#" not in markup
    lonely = links_html(ALL_PAGES, None, FINDING)
    assert [css for css, _ in hrefs(lonely)] == ["report-link", "source-link"]


def test_extra_text_and_escaping() -> None:
    markup = links_html({"source": 'a"b.html'}, IRI, FINDING, extra={"source": "&line=3-5"})
    ((_, href),) = hrefs(markup)
    assert href.startswith("a&quot;b.html#finding=")
    assert href.endswith("&amp;line=3-5")
    plain = links_html({"source": "source.html"}, extra={"source": "&line=3"})
    assert 'href="source.html#line=3"' in plain


# ------------------------------------------------------------------- the script, with Node.js

HARNESS = r"""
const fs = require('fs');
const input = JSON.parse(fs.readFileSync(0, 'utf8'));
function make(tag) {
  return { tag: tag, attrs: {}, children: [], className: '', textContent: '',
    setAttribute(k, v) { this.attrs[k] = String(v); },
    appendChild(c) { this.children.push(c); return c; },
    removeChild(c) { this.children.splice(this.children.indexOf(c), 1); return c; },
    get firstChild() { return this.children[0] || null; } };
}
global.window = { name: input.name };
global.document = { createElement: make };
eval(input.script);  // the harness only: the shared script, which has no eval
const out = input.cases.map(function (c) {
  const box = dexpiNavigation.build(c.pages, c.node, c.finding, c.current);
  return { fragment: dexpiNavigation.fragment(c.view, c.node, c.finding),
    links: box.children.map(function (item) {
      return [item.tag, item.className, item.attrs.href || null, item.attrs.target || null,
        item.textContent, item.attrs['aria-current'] || null];
    }) };
});
const filled = make('div');
filled.appendChild(make('old'));
dexpiNavigation.fill(filled, {}, 'x', null, 'graph');
process.stdout.write(JSON.stringify({ cases: out, emptied: filled.children.length,
  inPane: dexpiNavigation.inPane }));
"""


def run_script(cases: list[dict[str, Any]], name: str = "") -> dict[str, Any]:
    assert NODE is not None
    payload = {"script": navigation_script(), "cases": cases, "name": name}
    result = subprocess.run(
        [NODE, "-e", HARNESS],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
        timeout=60,
    )
    out: dict[str, Any] = json.loads(result.stdout)
    return out


CASES: list[dict[str, Any]] = [
    {"pages": ALL_PAGES, "node": IRI, "finding": None, "current": "graph", "view": "graph"},
    {"pages": ALL_PAGES, "node": IRI, "finding": FINDING, "current": "drawing", "view": "report"},
    {"pages": ALL_PAGES, "node": None, "finding": FINDING, "current": "source", "view": "source"},
    {"pages": {"graph": "graph.html"}, "node": None, "finding": None, "current": None, "view": "x"},
    {
        "pages": {**ALL_PAGES, "view": None},
        "node": "é",
        "finding": None,
        "current": "view",
        "view": "drawing",
    },
]


def python_links(case: dict[str, Any]) -> list[list[Any]]:
    """The Python side of a case, in the shape the script side gives."""
    markup = links_html(case["pages"], case["node"], case["finding"], current=case["current"])
    found = []
    for match in re.finditer(
        r'<(a|span) class="([^"]+)"(?: href="([^"]*)")?[^>]*>([^<]*)</', markup
    ):
        tag, css, href, words = match.groups()
        if css == "views":
            continue
        found.append(
            [
                tag,
                css,
                None if href is None else href.replace("&amp;", "&"),
                None,
                words,
                "page" if tag == "span" else None,
            ]
        )
    return found


@needs_node
def test_the_script_gives_the_same_links_and_fragments_as_python() -> None:
    out = run_script(CASES)
    assert out["inPane"] is False
    assert out["emptied"] == 0  # nothing offered: the container is emptied
    for case, shown in zip(CASES, out["cases"], strict=True):
        assert shown["fragment"] == fragment(case["view"], case["node"], case["finding"])
        assert shown["links"] == python_links(case), case


@needs_node
def test_inside_a_pane_every_link_leaves_it_and_the_page_itself_is_a_link() -> None:
    out = run_script(CASES[:1], name="dexpi-kg-view-graph")
    assert out["inPane"] is True
    links = out["cases"][0]["links"]
    assert [link[0] for link in links] == ["a"] * 5
    assert all(link[3] == "_parent" for link in links)
    assert links[1][2] == "../../graph.html#node=" + encode_component(IRI)


# ------------------------------------------------------------------- every page carries it


def page_script(page: str) -> str:
    scripts = re.findall(r"<script>\n?(.*?)\n?</script>", page, re.S)
    return str(scripts[-1])


def test_each_script_page_carries_the_shared_script_once() -> None:
    c01 = ROOT / "tests" / "fixtures" / "public" / "dexpi-1.3" / "C01V04-VER.EX01.xml"
    shared = navigation_script()
    assert "%%" not in shared
    views = json.dumps([list(view) for view in VIEWS], separators=(",", ":"))
    assert f"var VIEWS = {views};" in shared
    model: DrawingModel = read_drawing_file(c01)
    pages = {
        "drawing": render_drawing_page(model, None, {}, PageOptions(report_href="report.html")),
        "view": render_view_page(ViewOptions()),
        "source": render_source_page(read_source(c01), None, SourceOptions()),
    }
    for name, page in pages.items():
        script = page_script(page)
        assert script.startswith(shared), name
        assert script.count("var dexpiNavigation") == 1, name
    view = view_of(c01)
    graph = render_graph_html(build_view_data(view, load_schema(), make_report([]), VizOptions()))
    script = page_script(graph)
    assert script.startswith(shared)
    assert script.count("var dexpiNavigation") == 1
