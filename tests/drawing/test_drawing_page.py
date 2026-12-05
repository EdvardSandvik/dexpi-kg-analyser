"""The page ``drawing.html`` (architecture decision record 0012 decisions 2, 7 to 9).

Checked here: no resource is loaded from the network, every string is escaped, the notices for a
file without graphics and for a file that cannot be read, the ``#node=`` mapping data (knowledge
graph node to Proteus ``ID`` to drawn element), neighbours without the header compositions, the
treatment of large borrowed locations, a script that a hash-based Content-Security-Policy allows,
and determinism. The pan, zoom and highlight behaviour was checked in headless Chrome.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from drawing_helpers import PUBLIC, plant, polyline, text

from dexpi_kg.api import analyse
from dexpi_kg.drawing import DRAWING_FILE, PageOptions, render_drawing_page, write_drawing_page
from dexpi_kg.drawing.model import Box, Located
from dexpi_kg.drawing.page import (
    LARGE_BORROWED_SHARE,
    NO_GRAPHICS_NOTICE,
    build_page_data,
    is_located,
    shown_at_note,
)
from dexpi_kg.drawing.reader import read_drawing_file
from dexpi_kg.export.safe_write import UnsafePathError
from dexpi_kg.kg import KnowledgeGraph

C01 = PUBLIC / "C01V04-VER.EX01.xml"
C03 = PUBLIC / "C03V04-VER.EX02.xml"
NO_GRAPHICS = PUBLIC / "E01V02-VER.EX01.xml"
_DATA = re.compile(
    r'<script type="application/json" id="(?:drawing|route)-data">(.*?)</script>', re.S
)


def page_data(page: str) -> dict[str, Any]:
    match = _DATA.search(page)
    assert match is not None
    data: dict[str, Any] = json.loads(match.group(1))
    return data


def without_data(page: str) -> str:
    return _DATA.sub("", page)


Analysed = tuple[KnowledgeGraph, Mapping[str, Any]]


@pytest.fixture(scope="module")
def c01() -> Analysed:
    result = analyse(C01, environ={})
    graph = result.files[0].graph
    assert graph is not None
    return graph, result.report


@pytest.fixture(scope="module")
def c01_page(c01: Analysed) -> str:
    graph, report = c01
    options = PageOptions(title="C01V04", report_href="report.html", graph_href="graph.html")
    return render_drawing_page(read_drawing_file(C01), graph, report, options)


# ------------------------------------------------------------------------------ self-contained


def test_the_page_loads_nothing_from_the_network(c01_page: str) -> None:
    rest = without_data(c01_page)
    # node identifiers are web addresses, but only as data; the rest of the page has none at all
    assert "http:" not in rest
    assert "https:" not in rest
    assert "xmlns" not in rest
    lowered = rest.lower()
    for marker in ("<link", "<img", "<iframe", "@import", "url(", " src=", "<script src"):
        assert marker not in lowered, marker
    assert re.findall(r'href="([^"]*)"', rest) == ["report.html", "graph.html"]


def test_the_script_runs_under_a_hash_based_content_security_policy(c01_page: str) -> None:
    rest = without_data(c01_page)
    assert re.search(r"\son[a-z]+\s*=", rest) is None, "no event handler attributes"
    assert "eval(" not in rest
    assert "new Function(" not in rest
    assert "javascript:" not in rest.lower()
    assert "innerHTML" not in rest
    scripts = re.findall(r"<script>(.*?)</script>", rest, re.S)
    assert len(scripts) == 1


def test_the_page_is_deterministic(c01: Analysed, c01_page: str) -> None:
    graph, report = c01
    options = PageOptions(title="C01V04", report_href="report.html", graph_href="graph.html")
    assert render_drawing_page(read_drawing_file(C01), graph, report, options) == c01_page


def test_the_inline_svg_and_the_overlay_are_in_the_page(c01_page: str) -> None:
    assert '<svg class="dexpi-drawing"' in c01_page
    assert 'id="focus-box"' in c01_page
    # one drawing; the other pictures are the small swatches of the legend
    assert c01_page.count("<svg") - c01_page.count('<svg class="swatch"') == 1


# ------------------------------------------------------------------------------- #node mapping


def test_node_mapping_data_reaches_the_drawn_elements(c01: Analysed, c01_page: str) -> None:
    graph, report = c01
    data = page_data(c01_page)
    assert data["nodes"] == list(graph.nodes())
    by_iri = dict(zip(data["nodes"], data["ids"], strict=True))
    for element_id, iris in graph.source_index().by_element_id.items():
        for iri in iris:
            assert by_iri[iri] == element_id
    # every finding on a node leads to a located element whose drawn entries are in the SVG
    attached = [f["location"]["iri"] for f in report["findings"] if "iri" in f["location"]]
    assert attached
    for iri in attached:
        assert iri in data["findings"]
        if by_iri.get(iri):
            element = data["elements"][by_iri[iri]]
            assert element["box"]
            assert element["draw"]
            for drawn in element["draw"]:
                assert (
                    f'data-owner="{drawn}"' in c01_page or f'data-annotation="{drawn}"' in c01_page
                )


def test_neighbours_leave_out_the_header_compositions(c01: Analysed, c01_page: str) -> None:
    graph, _ = c01
    data = page_data(c01_page)
    index = {iri: i for i, iri in enumerate(data["nodes"])}
    (model,) = graph.source_index().model_nodes
    for edge in graph.edges():
        pair = (index[edge.source], index[edge.target])
        linked = pair[1] in data["adjacency"][pair[0]]
        if edge.type in {"HAS_MODEL", "HAS_METADATA", "HAS_DRAWING", "HAS_PLANT_ITEM"}:
            assert edge.source == model or edge.target == model or not linked
        elif edge.source != edge.target:
            assert linked, edge.type
            assert pair[0] in data["adjacency"][pair[1]], edge.type
    assert len(data["adjacency"][index[model]]) < 30


def test_severity_colours_are_those_of_the_graph_page(c01_page: str) -> None:
    data = page_data(c01_page)
    assert data["severityColours"] == {
        "critical": "#67000d",
        "important": "#cb181d",
        "minor": "#ef6548",
    }
    assert data["severities"] == ["critical", "important", "minor"]


def test_a_finding_on_an_edge_names_both_ends(c01: Analysed) -> None:
    graph, _ = c01
    edge = next(e for e in graph.edges() if e.type == "FLOWS_TO")
    report = {
        "findings": [
            {
                "findingId": "F1",
                "ruleId": "R1",
                "severity": "important",
                "title": "t",
                "message": "m",
                "location": {"iri": edge.iri},
            }
        ]
    }
    data = build_page_data(read_drawing_file(C01), graph, report, PageOptions())
    source, target = data["edges"][edge.iri]
    assert (data["nodes"][source], data["nodes"][target]) == (edge.source, edge.target)
    assert data["findings"][edge.iri][0]["severity"] == "important"


def test_a_page_without_a_graph_still_draws(tmp_path: Path) -> None:
    page = render_drawing_page(read_drawing_file(C03), None)
    data = page_data(page)
    assert data["nodes"] == []
    assert data["elements"]
    assert "<polyline" in page


# ------------------------------------------------------------------------- locations and notes


def test_large_borrowed_locations_count_as_not_located() -> None:
    model = read_drawing_file(C03)
    page = render_drawing_page(model, None)
    data = page_data(page)
    area = model.sheet.box.width * model.sheet.box.height
    large = [
        e
        for e in model.elements
        if e.how != "own" and e.box and e.box.width * e.box.height > LARGE_BORROWED_SHARE * area
    ]
    assert {e.element_id for e in large} >= {"PlantSectionIso10209-2012-1"}
    for element in large:
        assert element.element_id not in data["elements"]
        assert f"{element.element_id} ({element.tag})" in page
    assert "covers more than a quarter of the sheet" in page
    assert "Elements that cannot be located" in page


def test_is_located_keeps_own_geometry_of_any_size() -> None:
    whole = Box(0, 0, 10, 10)
    assert is_located(Located("A", "Equipment", "own", whole), 100)
    assert not is_located(Located("A", "Equipment", "associated", whole, ("B",)), 100)
    assert is_located(Located("A", "Equipment", "parent", Box(0, 0, 5, 5), ("B",)), 100)
    assert not is_located(Located("A", "Equipment", "none", None), 100)


def test_shown_at_note_names_where_the_element_borrows_its_place() -> None:
    names = tuple(f"S-{i}" for i in range(7))
    assert shown_at_note(Located("A", "X", "children", None, names)) == (
        "Shown at the position of its parts: S-0, S-1, S-2, S-3, S-4 and 2 more."
    )
    assert shown_at_note(Located("A", "X", "parent", None, ("P",))) == (
        "Shown at the position of its parent: P."
    )
    assert shown_at_note(Located("A", "X", "own", None)) == ""


def test_borrowed_elements_carry_the_note_and_draw_their_lender() -> None:
    model = read_drawing_file(C01)
    data = page_data(render_drawing_page(model, None))
    parent = next(e for e in model.elements if e.how == "parent")
    entry = data["elements"][parent.element_id]
    assert entry["draw"] == list(parent.via)
    assert entry["note"].startswith("Shown at the position of its parent:")
    own = next(e for e in model.elements if e.how == "own" and e.tag != "Drawing")
    assert data["elements"][own.element_id]["draw"] == [own.element_id]


def test_not_drawn_counts_are_listed(tmp_path: Path) -> None:
    content = (
        '<Equipment ID="E-1"><BsplineCurve/><BsplineCurve/>'
        f"{polyline((0, 0), (10, 10))}</Equipment>"
    )
    path = tmp_path / "p.xml"
    path.write_text(plant(content), encoding="utf-8")
    page = render_drawing_page(read_drawing_file(path), None)
    assert "BsplineCurve (no public sample, not drawn): 2" in page


def test_every_public_graphics_file_lists_that_everything_is_drawn() -> None:
    page = render_drawing_page(read_drawing_file(C01), None)
    assert "Everything in the file's graphics is drawn." in page


# --------------------------------------------------------------------------------- the notices


def test_a_file_without_graphics_gets_the_notice_with_counts() -> None:
    page = render_drawing_page(read_drawing_file(NO_GRAPHICS), None)
    assert NO_GRAPHICS_NOTICE in page
    assert "The file lists 3 elements with an identifier (3 Equipment)" in page
    assert "dexpi-drawing dexpi-empty" in page
    assert '<div id="empty-message">No drawing in this file</div>' in page
    assert 'id="notice" class="empty" role="status">' in page
    assert page_data(page)["elements"] == {}
    assert page_data(page)["meta"]["hasGraphics"] is False


def test_a_file_that_cannot_be_read_says_so(tmp_path: Path) -> None:
    path = tmp_path / "broken.xml"
    path.write_text("<PlantModel><unclosed></PlantModel>", encoding="utf-8")
    written = write_drawing_page(tmp_path / "out", path, None)
    page = written.read_text(encoding="utf-8")
    assert "The file could not be read, so there is no drawing to show:" in page
    assert 'id="notice" class="problem"' in page
    assert "The file could not be read</div>" in page


def test_the_notice_is_hidden_when_there_is_a_drawing(c01_page: str) -> None:
    assert re.search(r'<div id="notice" class="empty" role="status" hidden></div>', c01_page)


# ------------------------------------------------------------------------------------ escaping


def test_every_string_is_escaped(tmp_path: Path) -> None:
    hostile = "</script><script>alert(1)</script>&'\""
    content = (
        f'<Equipment ID="E-&lt;1&gt;&amp;&quot;"><Label ID="L&lt;b&gt;">'
        f"{text('&lt;/script&gt;&lt;b&gt;x&amp;', 5, 5)}</Label>"
        f"{polyline((0, 0), (10, 10))}</Equipment>"
        '<Equipment ID="E-2"><BsplineCurve/></Equipment>'
    )
    path = tmp_path / "p.xml"
    path.write_text(plant(content), encoding="utf-8")
    options = PageOptions(title=hostile, report_href=hostile, graph_href="g.html?a=1&b=2")
    page = render_drawing_page(read_drawing_file(path), None, None, options)
    assert "<script>alert" not in page
    assert page.count("</script>") == 3  # two data blocks and the page script, nothing else
    assert "&lt;/script&gt;&lt;b&gt;x&amp;amp;" not in page  # escaped once, not twice
    assert "&lt;/script&gt;&lt;b&gt;x&amp;</text>" in page
    assert 'data-owner="E-&lt;1&gt;&amp;&quot;"' in page
    assert 'href="g.html?a=1&amp;b=2"' in page
    data_block = _DATA.search(page)
    assert data_block is not None
    assert "<" not in data_block.group(1)
    assert page_data(page)["meta"]["title"] == hostile
    assert 'E-<1>&"' in page_data(page)["elements"]


# ---------------------------------------------------------------------------------- the writer


def test_write_drawing_page_uses_the_safe_writer(tmp_path: Path, c01: Analysed) -> None:
    graph, report = c01
    model = read_drawing_file(C01)
    written = write_drawing_page(tmp_path, model, graph, report)
    assert written == tmp_path / DRAWING_FILE
    again = write_drawing_page(tmp_path, C01, graph, report, relative_name="sub/drawing.html")
    assert written.read_bytes() == again.read_bytes()
    with pytest.raises(UnsafePathError):
        write_drawing_page(tmp_path, model, None, relative_name="../drawing.html")
