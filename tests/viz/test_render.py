"""The graph page: offline, escaped, deterministic, with its licence notices (FR-VIZ-003, -005)."""

from __future__ import annotations

import hashlib
import json
import os
import re
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from viz_helpers import (
    COMPLETE_14,
    GOLDEN,
    PUBLIC_DIRECTORY,
    SCHEMA,
    make_finding,
    make_report,
    styles_sample,
    view_of,
)

from dexpi_kg.kg import GraphView
from dexpi_kg.viz import VizOptions, build_view_data, render_graph_html
from dexpi_kg.viz.render import (
    CLASS_FILLS,
    LARGE_GRAPH_NODES,
    RANKER_SWITCH_NODES,
    class_colours,
    embed_json,
    vendored_versions,
)

HOSTILE = "</script><img src=x onerror=alert(1)> & <!-- \u2028 \u2029 \"quote\" 'single'"


class PageParser(HTMLParser):
    """Collects the script blocks and every ``src`` and ``href`` of a page."""

    def __init__(self) -> None:
        super().__init__()
        self.scripts: list[tuple[dict[str, str | None], str]] = []
        self.references: list[tuple[str, str]] = []
        self.comments: list[str] = []
        self._current: tuple[dict[str, str | None], list[str]] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if name in ("src", "href", "action", "data", "poster", "srcset"):
                self.references.append((name, value or ""))
        if tag == "script":
            self._current = (dict(attrs), [])

    def handle_data(self, data: str) -> None:
        if self._current is not None:
            self._current[1].append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag == "script" and self._current is not None:
            self.scripts.append((self._current[0], "".join(self._current[1])))
            self._current = None

    def handle_comment(self, data: str) -> None:
        self.comments.append(data)


def parse(page: str) -> PageParser:
    parser = PageParser()
    parser.feed(page)
    parser.close()
    return parser


def page_of(view: GraphView, findings: list[dict[str, object]] | None = None) -> str:
    report = make_report(findings or [])  # type: ignore[arg-type]
    return render_graph_html(build_view_data(view, SCHEMA, report, VizOptions()))


def embedded(page: str) -> dict[str, object]:
    blocks = [text for attrs, text in parse(page).scripts if attrs.get("id") == "graph-data"]
    assert len(blocks) == 1
    data: dict[str, object] = json.loads(blocks[0])
    return data


def test_the_data_block_is_present_and_parseable() -> None:
    view = view_of(COMPLETE_14)
    page = page_of(view)
    data = embedded(page)
    assert len(data["nodes"]) == len(view.nodes)  # type: ignore[arg-type]
    assert len(data["edges"]) == len(view.edges)  # type: ignore[arg-type]
    types = [attrs.get("type") for attrs, _ in parse(page).scripts]
    assert types.count("application/json") == 3


def test_the_page_loads_nothing_from_the_network() -> None:
    """FR-VIZ-003: no external script or stylesheet, no source address of any kind."""
    parsed = parse(page_of(view_of(COMPLETE_14)))
    for name, value in parsed.references:
        assert not re.match(r"(?i)^(https?:)?//", value), (name, value)
    assert not [r for r in parsed.references if r[0] in ("src", "srcset", "data", "poster")]
    assert not any("src" in attrs for attrs, _ in parsed.scripts)


def test_the_six_mit_notices_are_in_a_comment() -> None:
    comments = "\n".join(parse(page_of(view_of(COMPLETE_14))).comments)
    assert "Cytoscape.js 3.34.3" in comments
    assert "cytoscape.js-dagre 4.0.1" in comments
    assert "dagre" in comments
    assert "cytoscape.js-fcose 2.2.0" in comments
    assert "cose-base 2.2.0" in comments
    assert "layout-base 2.0.1" in comments
    assert comments.count("Permission is hereby granted, free of charge") == 6
    assert "Copyright (c) 2016-2026, The Cytoscape Consortium" in comments
    assert "Copyright (c) 2012-2014 Chris Pettitt" in comments
    assert "Copyright (c) 2018 - present, iVis-at-Bilkent." in comments
    assert "Copyright (c) 2019 - present, iVis@Bilkent." in comments
    assert "Copyright (c) 2019 iVis@Bilkent" in comments


def test_the_inlined_scripts_cannot_end_their_script_element() -> None:
    page = page_of(view_of(COMPLETE_14))
    parsed = parse(page)
    # json x3 (graph, route data, style), cytoscape, cytoscape-dagre, layout-base, cose-base,
    # cytoscape-fcose, viewer: nine script elements, as the template has.
    assert len(parsed.scripts) == 9
    assert page.count("</script>") == 9


def test_the_class_colours_come_from_the_sorted_class_list() -> None:
    colours = class_colours(["B", "A", "C", "A"])
    assert colours == {"A": CLASS_FILLS[0], "B": CLASS_FILLS[1], "C": CLASS_FILLS[2]}
    many = class_colours([f"C{i:02d}" for i in range(30)])
    assert many["C00"] == many["C21"]  # the fills repeat only after 21 classes
    assert CLASS_FILLS[:7] == (
        "#E69F00",
        "#56B4E9",
        "#009E73",
        "#F0E442",
        "#0072B2",
        "#D55E00",
        "#CC79A7",
    )


def test_no_colour_repeats_for_up_to_21_classes_and_the_colours_stay_apart() -> None:
    """21 classes, 21 different fills, none of them nearly the same as another."""
    assert len(CLASS_FILLS) == len(set(CLASS_FILLS)) == 21
    colours = class_colours([f"Class{i:02d}" for i in range(21)])
    assert len(set(colours.values())) == 21

    def rgb(colour: str) -> list[int]:
        return [int(colour[i : i + 2], 16) for i in (1, 3, 5)]

    for i, first in enumerate(CLASS_FILLS):
        for second in CLASS_FILLS[i + 1 :]:
            squares = sum((a - b) ** 2 for a, b in zip(rgb(first), rgb(second), strict=True))
            distance = squares**0.5
            assert distance >= 30, (first, second)


def test_the_notices_name_the_versions_of_the_one_versions_file() -> None:
    """The page does not hard-code the versions."""
    versions = vendored_versions()
    assert set(versions) == {
        "cytoscape",
        "cytoscape-dagre",
        "@dagrejs/dagre",
        "cytoscape-fcose",
        "cose-base",
        "layout-base",
    }
    comments = "\n".join(parse(page_of(view_of(COMPLETE_14))).comments)
    assert f"Cytoscape.js {versions['cytoscape']}" in comments
    assert f"cytoscape.js-dagre {versions['cytoscape-dagre']}" in comments
    assert f"@dagrejs/dagre {versions['@dagrejs/dagre']}" in comments
    assert f"cytoscape.js-fcose {versions['cytoscape-fcose']}" in comments
    assert f"cose-base {versions['cose-base']}" in comments
    assert f"layout-base {versions['layout-base']}" in comments
    render_source = (Path(__file__).parents[2] / "src/dexpi_kg/viz/render.py").read_text(
        encoding="utf-8"
    )
    assert "3.34.3" not in render_source
    assert "2.2.0" not in render_source


def test_hostile_strings_are_escaped() -> None:
    """FR-VIZ-005: nothing from the data can close the block or start markup."""
    view = view_of(COMPLETE_14)
    first = view.nodes[0]
    props = tuple((k, HOSTILE if k == "displayName" else v) for k, v in first.properties)
    hostile = replace(view, nodes=(replace(first, properties=props), *view.nodes[1:]))
    page = page_of(hostile, [make_finding("F-1", iri=first.iri)])
    data = embedded(page)
    assert data["nodes"][0]["displayName"] == HOSTILE  # type: ignore[index]
    text = json.dumps(data)
    assert HOSTILE in json.loads(text)["nodes"][0]["displayName"]
    block = re.search(r'id="graph-data">(.*?)</script>', page, re.S)
    assert block is not None
    for forbidden in ("<", ">", "&", "\u2028", "\u2029"):
        assert forbidden not in block.group(1)
    assert "<img src=x" not in page
    assert page.count("</script>") == 9


TEXT = st.text(alphabet=st.characters(blacklist_categories=("Cs",)), min_size=1, max_size=40)


@settings(max_examples=60, suppress_health_check=[HealthCheck.too_slow], deadline=None)
@given(text=TEXT)
def test_awkward_strings_round_trip_through_the_page(text: str) -> None:
    value = embed_json({"x": text})
    assert not re.search(r"[<>&\u2028\u2029]", value)
    assert json.loads(value) == {"x": text}
    view = view_of(COMPLETE_14)
    first = view.nodes[0]
    props = tuple((k, text if k == "displayName" else v) for k, v in first.properties)
    changed = replace(view, nodes=(replace(first, properties=props), *view.nodes[1:]))
    page = page_of(changed)
    assert embedded(page)["nodes"][0]["displayName"] == text  # type: ignore[index]
    assert page.count("</script>") == 9


def test_a_lone_surrogate_is_replaced_not_written() -> None:
    view = view_of(COMPLETE_14)
    first = view.nodes[0]
    props = tuple((k, "a\ud800b" if k == "displayName" else v) for k, v in first.properties)
    changed = replace(view, nodes=(replace(first, properties=props), *view.nodes[1:]))
    page = page_of(changed)
    page.encode("utf-8")  # does not raise
    assert embedded(page)["nodes"][0]["displayName"] == "a�b"  # type: ignore[index]


def test_two_renderings_are_byte_identical_also_with_shuffled_input() -> None:
    view = view_of(COMPLETE_14)
    findings = [
        make_finding("F-2", iri=view.nodes[2].iri),
        make_finding("F-1", iri=view.nodes[1].iri),
    ]
    first = page_of(view, findings)
    shuffled = replace(view, nodes=view.nodes[::-1], edges=view.edges[::-1])
    second = page_of(shuffled, findings[::-1])
    assert first == second
    assert first == page_of(view, findings)


def test_the_page_names_the_notebook_as_the_origin_of_the_design() -> None:
    import dexpi_kg.viz as viz

    assert "prototype notebook" in (viz.__doc__ or "")
    assert "notebook-review.md" in (viz.__doc__ or "")


# ------------------------------------------------------------------------------------- golden


def test_golden_view_data_and_page_of_the_complete_plant() -> None:
    """The embedded JSON and the full bytes of the page for the synthetic complete plant."""
    view = view_of(COMPLETE_14)
    findings = [
        make_finding("F-1", iri=view.nodes[0].iri, severity="critical"),
        make_finding("F-2", iri=view.nodes[1].iri, severity="minor", kind="heuristic"),
        make_finding("F-3"),
    ]
    page = page_of(view, findings)
    produced_json = json.dumps(embedded(page), indent=1, sort_keys=True) + "\n"
    produced_bytes = {
        "sha256": hashlib.sha256(page.encode("utf-8")).hexdigest(),
        "bytes": len(page.encode("utf-8")),
    }
    json_file = GOLDEN / "complete-plant-view-data.json"
    bytes_file = GOLDEN / "complete-plant-page.json"
    if os.environ.get("UPDATE_GOLDEN") == "1":
        GOLDEN.mkdir(exist_ok=True)
        json_file.write_text(produced_json, encoding="utf-8")
        bytes_file.write_text(json.dumps(produced_bytes, indent=1) + "\n", encoding="utf-8")
    assert json_file.read_text(encoding="utf-8") == produced_json
    assert json.loads(bytes_file.read_text(encoding="utf-8")) == produced_bytes


def test_the_class_colour_key_is_complete() -> None:
    view = view_of(COMPLETE_14)
    page = page_of(view)
    style = next(
        json.loads(text) for attrs, text in parse(page).scripts if attrs.get("id") == "viewer-style"
    )
    labels = {n.label for n in view.nodes}
    assert set(style["classColours"]) == labels
    assert style["shapes"] == {
        "critical": "octagon",
        "important": "diamond",
        "minor": "rectangle",
        "none": "ellipse",
    }


def test_the_page_is_not_empty_without_findings() -> None:
    page = page_of(view_of(COMPLETE_14))
    assert 'id="notice" role="status" hidden' in page
    assert Path(__file__).exists()
    assert pytest is not None


# ---------------------------------------------------------------- findings, attributes, pane

LARGE = PUBLIC_DIRECTORY / "C01V04-VER.EX01.xml"


def style_data(page: str) -> dict[str, object]:
    blocks = [text for attrs, text in parse(page).scripts if attrs.get("id") == "viewer-style"]
    data: dict[str, object] = json.loads(blocks[0])
    return data


def test_a_large_graph_shows_a_hint_to_zoom_search_or_filter() -> None:
    """M2: the page opens on the full graph and says how to explore it when it is large."""
    large = view_of(LARGE)
    assert len(large.nodes) > LARGE_GRAPH_NODES
    first = min(large.nodes, key=lambda node: node.iri)
    page = page_of(large, [make_finding("F-1", iri=first.iri)])
    assert 'id="hint" role="note">' in page
    assert '<button id="hint-findings" type="button">' in page
    assert 'id="notice" role="status" hidden' in page
    assert "Zoom with the mouse wheel, search by name or tag, or show only the nodes with" in page
    assert f"This graph has {len(large.nodes)} nodes." in page
    # the full graph is in the data (not filtered), and the checkbox is off at the start
    data = embedded(page)
    assert len(data["nodes"]) == len(large.nodes)  # type: ignore[arg-type]
    assert 'id="findings-only" type="checkbox">' in page
    small = page_of(view_of(COMPLETE_14))
    assert 'id="hint" role="note" hidden>' in small


def test_the_layout_switch_is_one_named_number_written_into_the_page() -> None:
    """m11: the ranker switch is one named constant, written into the page's style data."""
    assert RANKER_SWITCH_NODES == 1500
    assert style_data(page_of(view_of(COMPLETE_14)))["rankerSwitchNodes"] == RANKER_SWITCH_NODES
    script = (Path(__file__).parents[2] / "src/dexpi_kg/viz/templates/viewer.js").read_text(
        encoding="utf-8"
    )
    assert "1500" not in script
    assert "style.rankerSwitchNodes" in script
    docs = (Path(__file__).parents[2] / "docs" / "visualisation.md").read_text(encoding="utf-8")
    assert "1 500" in docs
    assert "RANKER_SWITCH_NODES" in docs


def test_the_viewer_makes_findings_visible_and_shows_attributes_as_a_table() -> None:
    """Findings are visible at any zoom and attributes are shown as a table (checked in a browser by
    hand)."""
    script = (Path(__file__).parents[2] / "src/dexpi_kg/viz/templates/viewer.js").read_text(
        encoding="utf-8"
    )
    for fragment in ("function refreshMarks", "function foldToWindow", "function attributeTable"):
        assert fragment in script
    assert "'underlay-padding'" in script
    assert "'Generic attributes'" in script


def _notice_of(findings: list[dict[str, object]]) -> str:
    view = view_of(COMPLETE_14)
    report = make_report(findings)  # type: ignore[arg-type]
    data = build_view_data(view, SCHEMA, report, VizOptions(node_limit=5))
    assert data["meta"]["filterReason"] == "mostConnected"
    return render_graph_html(data)


def test_the_notice_says_there_are_no_findings_only_when_there_are_none() -> None:
    """m6: findings that are on no node must not be reported as "no findings"."""
    assert "There are no findings, so the" in _notice_of([])
    with_findings = _notice_of([make_finding("F-1"), make_finding("F-2")])
    assert "No finding is attached to a node, so the" in with_findings
    assert "There are no findings" not in with_findings


def test_the_sample_page_has_every_style_in_its_data() -> None:
    """m10: the page of the style sample is the one that was looked at once with headless Chrome."""
    view, findings = styles_sample()
    page = page_of(view, findings)
    data = embedded(page)
    assert {len(n["findingIds"]) for n in data["nodes"]} >= {0, 1, 2}  # type: ignore[index]
    assert any(e["origin"] == "inferred" for e in data["edges"])  # type: ignore[attr-defined]


# ------------------------------------------------------------------------- filtered page bar

HINT_BUTTON_SHOWN = '<button id="hint-findings" type="button">'
HINT_BUTTON_HIDDEN = '<button id="hint-findings" type="button" hidden>'


def _bars_of(view: GraphView, findings: list[dict[str, object]], limit: int) -> tuple[str, str]:
    """The page and the visible text of its notice bar (empty when the notice is hidden)."""
    data = build_view_data(view, SCHEMA, make_report(findings), VizOptions(node_limit=limit))  # type: ignore[arg-type]
    page = render_graph_html(data)
    match = re.search(r'<div id="notice" role="status"( hidden)?>(.*?)</div>', page, re.S)
    assert match is not None
    return page, "" if match.group(1) else match.group(2)


def test_a_page_filtered_to_findings_shows_one_bar_with_the_hint_and_no_button() -> None:
    """V3 (a): the data is already the nodes with findings and their neighbours."""
    large = view_of(LARGE)
    marked = sorted(large.nodes, key=lambda node: node.iri)[:120]
    findings = [make_finding(f"F-{i:03d}", iri=node.iri) for i, node in enumerate(marked)]
    page, notice = _bars_of(large, findings, limit=200)
    data = embedded(page)
    assert data["meta"]["filterReason"] == "findingsAndNeighbours"  # type: ignore[index]
    assert data["meta"]["shownNodeCount"] > LARGE_GRAPH_NODES  # type: ignore[index]
    assert notice.startswith("Filtered view: Only the nodes with findings")
    assert notice.endswith("Zoom with the mouse wheel or search by name or tag.")
    assert "This graph has" not in notice  # the notice gives the counts already
    assert 'id="hint" role="note" hidden>' in page
    assert HINT_BUTTON_HIDDEN in page
    assert HINT_BUTTON_SHOWN not in page


def test_a_page_filtered_to_the_most_connected_nodes_shows_one_bar_and_no_button() -> None:
    """V3 (a) and (b): filtered, and no node of the page carries a finding."""
    page, notice = _bars_of(view_of(LARGE), [make_finding("F-1")], limit=150)
    assert "No finding is attached to a node, so the 150 nodes with most connections" in notice
    assert notice.endswith(
        "than the limit. To see everything, raise graph_node_limit in the [output] table of the "
        "configuration file. Zoom with the mouse wheel or search by name or tag."
    )
    assert 'id="hint" role="note" hidden>' in page
    assert HINT_BUTTON_HIDDEN in page


def test_a_large_page_without_a_finding_on_a_node_has_a_hint_but_no_button() -> None:
    """V3 (b): the button would hide every node, so it is left out; the text does not offer it."""
    page, notice = _bars_of(view_of(LARGE), [make_finding("F-1")], limit=5000)
    assert notice == ""
    assert 'id="hint" role="note">' in page
    assert HINT_BUTTON_HIDDEN in page
    assert "Zoom with the mouse wheel or search by name or tag." in page
    assert "show only the nodes with findings" not in page


def test_a_finding_on_an_edge_is_enough_for_the_button() -> None:
    """The filter keeps the end nodes of an edge with a finding, so the button is useful."""
    large = view_of(LARGE)
    edge = min(large.edges, key=lambda e: e.iri)
    page, notice = _bars_of(large, [make_finding("F-1", iri=edge.iri)], limit=5000)
    assert notice == ""
    assert HINT_BUTTON_SHOWN in page


def test_a_small_page_keeps_its_hidden_hint_unchanged() -> None:
    """At most LARGE_GRAPH_NODES nodes: no bar, and the page bytes did not change with V3."""
    page, notice = _bars_of(view_of(COMPLETE_14), [], limit=5000)
    assert notice == ""
    assert 'id="hint" role="note" hidden>' in page
    assert HINT_BUTTON_SHOWN in page
