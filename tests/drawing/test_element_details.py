"""What the drawing page and the side-by-side header say about the element in focus.

The descriptions come from the knowledge graph and the drawing model of public example C01V04
(and a synthetic label text for the escaping); the page script is run with Node.js against a
stand-in for the browser objects (skipped without Node.js).
"""

from __future__ import annotations

import dataclasses
import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from drawing_helpers import PUBLIC
from test_drawing_page_without_graphics import needs_node, page_data, run_script
from test_view_page import ENCODED, IRI, run_view

from dexpi_kg.api import analyse
from dexpi_kg.drawing import PageOptions, render_drawing_page
from dexpi_kg.drawing.details import (
    MAX_ATTRIBUTES,
    Describer,
    describe_nodes,
    label_texts,
    pack_attribute_names,
    readable,
    source_file,
)
from dexpi_kg.drawing.model import Box, Item, Primitive, Style
from dexpi_kg.drawing.page import build_page_data
from dexpi_kg.drawing.reader import read_drawing_file
from dexpi_kg.kg import KnowledgeGraph

C01 = PUBLIC / "C01V04-VER.EX01.xml"
Analysed = tuple[KnowledgeGraph, Mapping[str, Any]]


@pytest.fixture(scope="module")
def c01() -> Analysed:
    result = analyse(C01, environ={})
    graph = result.files[0].graph
    assert graph is not None
    return graph, result.report


@pytest.fixture(scope="module")
def data(c01: Analysed) -> dict[str, Any]:
    graph, report = c01
    return build_page_data(read_drawing_file(C01), graph, report, PageOptions())


def detail(data: Mapping[str, Any], element_id: str) -> dict[str, Any]:
    entry: dict[str, Any] = data["details"][data["ids"].index(element_id)]
    return entry


def attributes(data: Mapping[str, Any], entry: Mapping[str, Any]) -> dict[str, str]:
    return {data["attributeNames"][i]: value for i, value in entry.get("attributes", [])}


# ------------------------------------------------------------------------------- the data


def test_every_node_has_a_description(data: dict[str, Any]) -> None:
    assert len(data["details"]) == len(data["nodes"])
    assert all(entry["title"] for entry in data["details"])
    assert data["meta"]["file"] == "C01V04-VER.EX01.xml"


def test_a_nozzle_is_named_by_its_tag_its_class_and_its_equipment(data: dict[str, Any]) -> None:
    entry = detail(data, "Nozzle-1")
    assert entry["title"] == "N1 \u2014 Nozzle"
    assert entry["chain"] == "nozzle N1 of centrifugal pump P4711"
    assert entry["line"] == 4030
    assert attributes(data, entry) == {"sub tag name": "N1"}


def test_a_piping_component_names_its_segment_and_its_knowledge_graph_class(
    data: dict[str, Any],
) -> None:
    entry = detail(data, "GlobeValve-3")
    assert entry["title"] == "C1 \u2014 GlobeValve"
    assert entry["kgClass"] == "PipingComponent"
    # the chain stops at the segment the component belongs to
    assert entry["chain"] == "globe valve C1 of piping network segment S1"
    assert attributes(data, entry)["insulation thickness"] == "80 Millimetre"


def test_a_segment_names_its_system_and_its_attributes(data: dict[str, Any]) -> None:
    entry = detail(data, "PipingNetworkSegment-20")
    assert entry["title"] == "S1 \u2014 PipingNetworkSegment"
    assert entry["chain"] == "piping network segment S1 of piping network system 47130"
    shown = attributes(data, entry)
    assert shown["fluid code"] == "WKa"
    assert shown["nominal diameter representation"] == "DN 50"
    assert "more" not in entry


def test_the_example_of_the_brief(data: dict[str, Any]) -> None:
    entry = detail(data, "PlateHeatExchanger-1")
    assert entry["title"] == "H1007 \u2014 PlateHeatExchanger"
    assert entry["kgClass"] == "Equipment"
    assert "chain" not in entry  # a plant item without an owner


def test_an_element_without_tag_is_described_by_its_class_and_owner(
    data: dict[str, Any],
) -> None:
    entry = detail(data, "PipingNode-60")
    assert entry["title"] == "PipingNode without tag or name"
    assert entry["chain"] == "piping node of nozzle N6 of tank T4750"


def test_at_most_ten_attributes_and_the_rest_counted(data: dict[str, Any]) -> None:
    entry = detail(data, "MetaData-1")
    assert len(entry["attributes"]) == MAX_ATTRIBUTES
    assert entry["more"] == 36
    assert all(len(e.get("attributes", [])) <= MAX_ATTRIBUTES for e in data["details"])
    assert data["attributeNames"] == sorted(set(data["attributeNames"]))


def test_readable_names() -> None:
    assert readable("PlateHeatExchanger") == "plate heat exchanger"
    assert readable("FluidCodeAssignmentClass") == "fluid code"
    assert readable("NominalDiameterRepresentationAssignmentClass") == (
        "nominal diameter representation"
    )
    assert readable("DN") == "DN"
    assert readable("Class") == "class"
    assert readable("ARROW_SHAPE") == "ARROW SHAPE"


def test_a_page_without_a_graph_has_no_descriptions(tmp_path: Path) -> None:
    built = build_page_data(read_drawing_file(C01), None, {}, PageOptions())
    assert (built["details"], built["attributeNames"], built["meta"]["file"]) == ([], [], "")
    assert source_file(None) == ""


def test_a_page_without_graphics_keys_the_descriptions_by_node_with_the_id(
    c01: Analysed,
) -> None:
    graph, report = c01
    model = dataclasses.replace(read_drawing_file(C01), has_graphics=False)
    built = build_page_data(model, graph, report, PageOptions())
    assert built["details"]
    assert set(built["details"]) == set(built["findings"]) & set(graph.nodes())
    for iri, entry in built["details"].items():
        assert entry.get("id") == graph.provenance(iri).get("sourceElementId")
    assert any("id" in entry for entry in built["details"].values())


def test_pack_attribute_names_shares_each_name_once() -> None:
    entries: list[dict[str, Any]] = [
        {"attributes": [["b", "1"], ["a", "2"]]},
        {"title": "t"},
        {"attributes": [["b", "3"]]},
    ]
    assert pack_attribute_names(entries) == ["a", "b"]
    assert entries[0]["attributes"] == [[1, "1"], [0, "2"]]
    assert entries[2]["attributes"] == [[1, "3"]]


# ---------------------------------------------------------------- label text and escaping

HOSTILE = '</script><img src=x onerror="alert(1)"> & \u2028'


def labelled_model(element_id: str) -> Any:
    """C01V04 with one more text that names ``element_id`` through a reference."""
    model = read_drawing_file(C01)
    text = Primitive("text", Style(), ((10.0, 10.0),), text=HOSTILE, height=2.0)
    extra = Item("", "", Box(10, 10, 12, 12), primitive=text, refers=(element_id,))
    return dataclasses.replace(model, items=(*model.items, extra))


def test_a_label_text_names_an_element_without_tag(c01: Analysed) -> None:
    graph, _ = c01
    model = labelled_model("PipingNode-60")
    assert label_texts(model)["PipingNode-60"] == " ".join(HOSTILE.split())
    iri = graph.source_index().by_element_id["PipingNode-60"][0]
    (entry,) = describe_nodes(graph, model, [iri])
    assert entry["title"] == " ".join(HOSTILE.split()) + " \u2014 PipingNode"
    assert label_texts(None) == {}


def test_texts_are_escaped_in_the_page(c01: Analysed) -> None:
    graph, report = c01
    page = render_drawing_page(labelled_model("PipingNode-60"), graph, report)
    block = page[page.index('id="drawing-data">') : page.index("</script>", page.index("drawing"))]
    assert "<img" not in block
    assert "\\u003c/script\\u003e" in block
    data = page_data(page)
    assert any(entry["title"].startswith("</script>") for entry in data["details"])


@needs_node
def test_the_panel_shows_the_description_as_text(c01: Analysed) -> None:
    graph, report = c01
    page = render_drawing_page(
        labelled_model("PipingNode-60"), graph, report, PageOptions(graph_href="graph.html")
    )
    iri = graph.source_index().by_element_id["PipingNode-60"][0]
    shown = run_script(page, "#node=" + quote(iri, safe=""))
    assert shown["name"] == " ".join(HOSTILE.split()) + " \u2014 PipingNode"
    for part in (
        " of nozzle N6 of tank T4750",
        "Proteus IDPipingNode-60",
        "FileC01V04-VER.EX01.xml, line 5110",
        "Node" + iri,
        "Attributes",
    ):
        assert part in shown["elements"]


@needs_node
def test_the_panel_of_a_plant_item_with_many_attributes(c01: Analysed) -> None:
    graph, report = c01
    page = render_drawing_page(read_drawing_file(C01), graph, report)
    iri = graph.source_index().by_element_id["MetaData-1"][0]
    shown = run_script(page, "#node=" + quote(iri, safe=""))
    assert "36 more in the XML." in shown["elements"]


@needs_node
def test_an_unknown_identifier_is_named_as_it_is(c01: Analysed) -> None:
    graph, report = c01
    page = render_drawing_page(read_drawing_file(C01), graph, report)
    shown = run_script(page, "#node=nothing-here")
    assert shown["name"] == "nothing-here"
    assert "Proteus IDnone" in shown["elements"]


def test_a_node_without_data_is_described_plainly(c01: Analysed) -> None:
    graph, _ = c01
    describer = Describer(graph, None)
    assert describer.describe("not-a-node") == {
        "title": "Element named only by a reference (no data in the file)"
    }


# ---------------------------------------------------------------------------- the legend


def test_the_legend_explains_every_mark_and_is_collapsed(c01: Analysed) -> None:
    graph, report = c01
    page = render_drawing_page(read_drawing_file(C01), graph, report)
    start = page.index("<details id='legend'>")
    legend = page[start : page.index("</details>", start)]
    for words in (
        "Magenta cross",
        "Dashed box",
        "Coloured drawing",
        "Black drawing",
        "Faded drawing",
        "critical",
        "important",
        "minor",
        "no finding",
    ):
        assert words in legend
    assert "#ff00ff" in legend
    assert "<details id='legend' open" not in page


# ----------------------------------------------------------------- the side-by-side header


@needs_node
def test_the_header_names_the_element_described_by_the_drawing() -> None:
    describe = {
        "type": "dexpi-kg-describe",
        "node": IRI,
        "title": "N1 \u2014 Nozzle",
        "detail": "nozzle N1 of centrifugal pump P4711 \u00b7 ID Nozzle-1, line 4030",
    }
    first, after, stale, other = run_view(
        [
            {"initial": f"#node={ENCODED}"},
            {"from": "drawing", "data": describe},
            {"from": "drawing", "data": {**describe, "node": "older", "title": "old"}},
            {"from": "graph", "data": {**describe, "title": "from the graph"}},
        ]
    )
    assert first["current"] == f"Element: {IRI}"
    expected = (
        "Element: N1 \u2014 Nozzle \u00b7 nozzle N1 of centrifugal pump P4711 \u00b7 "
        "ID Nozzle-1, line 4030"
    )
    assert after["current"] == expected
    assert stale["current"] == expected  # a description of an earlier element is ignored
    assert other["current"] == expected  # only the drawing frame describes
    assert after["hash"] == first["hash"]


def test_the_drawing_page_describes_its_focus_to_the_side_by_side_page() -> None:
    script = (
        Path(__file__).resolve().parents[2] / "src/dexpi_kg/drawing/templates/drawing.js"
    ).read_text(encoding="utf-8")
    assert "type: 'dexpi-kg-describe'" in script
    assert "innerHTML" not in script


def test_descriptions_are_plain_json(data: dict[str, Any]) -> None:
    json.dumps(data["details"])
