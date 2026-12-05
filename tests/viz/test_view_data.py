"""The view data of the graph page (requirements FR-VIZ-001, FR-VIZ-002, FR-VIZ-005)."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import pytest
from viz_helpers import (
    COMPLETE_14,
    PUBLIC_FILES,
    SCHEMA,
    STAMP,
    make_finding,
    make_report,
    styles_sample,
    view_of,
)

from dexpi_kg.viz import VizOptions, build_view_data
from dexpi_kg.viz.view_data import highlighted_node_count, severity_counts

NODE_KEYS = {"iri", "label", "displayName", "properties", "provenance", "findingIds"}
EDGE_KEYS = {
    "iri",
    "source",
    "target",
    "type",
    "directed",
    "origin",
    "properties",
    "provenance",
    "findingIds",
}


def test_the_top_level_has_exactly_the_keys_of_the_decision_record_and_the_routes() -> None:
    data = build_view_data(view_of(COMPLETE_14), SCHEMA, make_report([]))
    assert sorted(data) == ["edges", "findings", "meta", "nodes", "routes"]
    assert data["findings"] == []


def test_node_and_edge_objects_have_the_contract_keys() -> None:
    data = build_view_data(view_of(COMPLETE_14), SCHEMA, make_report([]))
    for node in data["nodes"]:
        assert NODE_KEYS <= set(node) <= NODE_KEYS | {"dexpiClass", "dexpiClassUri"}
    for edge in data["edges"]:
        assert set(edge) == EDGE_KEYS
    assert any("dexpiClass" in node for node in data["nodes"])


@pytest.mark.parametrize("path", PUBLIC_FILES, ids=lambda p: p.stem)
def test_counts_equal_the_knowledge_graph_for_every_public_example(path: Path) -> None:
    """FR-VIZ-001: node and edge counts of the data equal those of the graph."""
    view = view_of(path)
    data = build_view_data(view, SCHEMA, make_report([]))
    assert len(data["nodes"]) == len(view.nodes)
    assert len(data["edges"]) == len(view.edges)
    assert data["meta"]["totalNodeCount"] == data["meta"]["shownNodeCount"] == len(view.nodes)
    assert not data["meta"]["filtered"]


def test_node_data_carries_class_label_tag_provenance_and_finding_ids() -> None:
    """FR-VIZ-002: a node's embedded data holds what the panel shows."""
    view = view_of(COMPLETE_14)
    target = next(n for n in view.nodes if dict(n.properties).get("tagName"))
    report = make_report([make_finding("F-1", iri=target.iri)])
    data = build_view_data(view, SCHEMA, report)
    node = next(n for n in data["nodes"] if n["iri"] == target.iri)
    assert node["label"] == target.label
    assert node["displayName"] == dict(target.properties)["displayName"]
    assert node["properties"]["tagName"] == dict(target.properties)["tagName"]
    assert node["findingIds"] == ["F-1"]
    for name in ("sourceFile", "sourceXpath", "dexpiVersion", "analyserVersion"):
        assert name in node["provenance"]
    assert "displayName" not in node["properties"]  # lifted to its own key


def test_nodes_edges_and_findings_are_sorted_whatever_the_input_order() -> None:
    view = view_of(COMPLETE_14)
    shuffled = replace(view, nodes=view.nodes[::-1], edges=view.edges[::-1])
    findings = [
        make_finding("F-b", iri=view.nodes[0].iri),
        make_finding("F-a", iri=view.nodes[1].iri),
        make_finding("F-c"),
    ]
    forward = build_view_data(view, SCHEMA, make_report(findings))
    backward = build_view_data(shuffled, SCHEMA, make_report(findings[::-1]))
    assert forward == backward
    assert [n["iri"] for n in forward["nodes"]] == sorted(n["iri"] for n in forward["nodes"])
    assert [e["iri"] for e in forward["edges"]] == sorted(e["iri"] for e in forward["edges"])
    assert [f["findingId"] for f in forward["findings"]] == ["F-a", "F-b", "F-c"]


def test_directed_flags_follow_the_schema() -> None:
    """FR-KG-011: arrows only for directed relationship types."""
    data = build_view_data(view_of(COMPLETE_14), SCHEMA, make_report([]))
    directed = {r.name: r.directed for r in SCHEMA.relationships}
    assert {e["type"] for e in data["edges"] if not e["directed"]}  # some undirected type is used
    assert {e["type"] for e in data["edges"] if e["directed"]}
    for edge in data["edges"]:
        assert edge["directed"] is directed[edge["type"]]
        assert edge["origin"] in {"declared", "inferred"}
    assert not any(e["directed"] for e in data["edges"] if e["type"] == "CONNECTED_TO")


def test_containment_relationship_types_are_directed_from_owner_to_part() -> None:
    """FR-KG-011 (amended 2026-10-11): containment is directed owner to part; only associations
    without a defined direction (``CONNECTED_TO``) are undirected, and the view data says so."""
    containment = [r for r in SCHEMA.relationships if r.composition]
    assert len(containment) >= 10
    assert all(r.directed for r in containment), [r.name for r in containment if not r.directed]
    assert {r.name for r in SCHEMA.relationships if not r.directed} == {"CONNECTED_TO"}
    by_name = {r.name: r for r in containment}
    view = view_of(COMPLETE_14)
    labels = {n.iri: n.label for n in view.nodes}
    data = build_view_data(view, SCHEMA, make_report([]))
    seen: set[str] = set()
    for edge in data["edges"]:
        relationship = by_name.get(edge["type"])
        if relationship is None:
            continue
        seen.add(edge["type"])
        assert edge["directed"] is True
        # owner to part: the edge starts at the owner (the domain) and ends at the part (the range)
        assert SCHEMA.is_a(labels[edge["source"]], relationship.domain), edge["type"]
        assert SCHEMA.is_a(labels[edge["target"]], relationship.range), edge["type"]
    assert len(seen) >= 5
    assert all(e["directed"] is False for e in data["edges"] if e["type"] == "CONNECTED_TO")


def test_every_style_of_the_page_has_data_to_show() -> None:
    """A fixture with an inferred edge and findings of every severity."""
    view, findings = styles_sample()
    data = build_view_data(view, SCHEMA, make_report(findings))
    assert [e["origin"] for e in data["edges"]].count("inferred") == 1
    worst = {n["iri"]: n["findingIds"] for n in data["nodes"] if n["findingIds"]}
    assert len(worst) == 5
    assert severity_counts(data["findings"]) == {"critical": 2, "important": 2, "minor": 2}
    assert [f["kind"] for f in data["findings"]].count("heuristic") == 1


def test_findings_attach_through_the_location_iri() -> None:
    """FR-VIZ-001: one highlighted node per finding with a node location."""
    view = view_of(COMPLETE_14)
    node_a, node_b, node_c = (n.iri for n in view.nodes[:3])
    edge = view.edges[0]
    report = make_report(
        [
            make_finding("F-1", iri=node_a, severity="critical"),
            make_finding("F-2", iri=node_a, severity="minor"),
            make_finding("F-3", iri=node_b, kind="heuristic"),
            make_finding("F-4", iri=edge.iri),
            make_finding("F-5"),  # no location iri: listed, not drawn
            make_finding("F-6", iri="https://example.org/unknown"),  # names nothing: not drawn
        ]
    )
    data = build_view_data(view, SCHEMA, report)
    by_iri = {n["iri"]: n for n in data["nodes"]}
    assert by_iri[node_a]["findingIds"] == ["F-1", "F-2"]
    assert by_iri[node_b]["findingIds"] == ["F-3"]
    assert by_iri[node_c]["findingIds"] == []
    assert next(e for e in data["edges"] if e["iri"] == edge.iri)["findingIds"] == ["F-4"]
    assert highlighted_node_count(data) == 2
    assert len(data["findings"]) == 6
    assert data["meta"]["findingCount"] == 6
    assert data["meta"]["undrawnFindingCount"] == 2
    assert severity_counts(data["findings"]) == {"critical": 1, "important": 0, "minor": 5}


def test_a_per_file_graph_lists_only_its_files_findings() -> None:
    view = view_of(COMPLETE_14)
    iri = view.nodes[0].iri
    report = make_report(
        [
            make_finding("F-1", iri=iri, file="a.xml"),
            make_finding("F-2", file="a.xml"),
            make_finding("F-3", file="b.xml"),
            make_finding("F-4", iri="https://example.org/elsewhere", file="b.xml"),
        ]
    )
    one_file = build_view_data(view, SCHEMA, report, VizOptions(file="a.xml"))
    assert [f["findingId"] for f in one_file["findings"]] == ["F-1", "F-2"]
    everything = build_view_data(view, SCHEMA, report, VizOptions())
    assert len(everything["findings"]) == 4


def test_the_timestamp_follows_the_switch() -> None:
    stamped = view_of(COMPLETE_14, STAMP)
    on = build_view_data(stamped, SCHEMA, make_report([]), VizOptions(include_timestamp=True))
    off = build_view_data(stamped, SCHEMA, make_report([]), VizOptions(include_timestamp=False))
    assert on["meta"]["buildTimestamp"] == STAMP
    assert "buildTimestamp" not in off["meta"]
    assert all("buildTimestamp" in n["provenance"] for n in on["nodes"])
    assert not any("buildTimestamp" in n["provenance"] for n in off["nodes"])
    assert "buildTimestamp" not in build_view_data(view_of(COMPLETE_14), SCHEMA, {})["meta"]


def test_meta_names_the_versions_and_the_report_link() -> None:
    data = build_view_data(
        view_of(COMPLETE_14), SCHEMA, {}, VizOptions(title="plant.xml", report_href="report.html")
    )
    meta = data["meta"]
    assert meta["kgSchemaVersion"] == SCHEMA.version
    assert meta["dexpiVersions"] == ["1.4"]
    assert meta["title"] == "plant.xml"
    assert meta["reportHref"] == "report.html"
    assert meta["nodeLimit"] == 5000


def test_the_data_is_plain_json() -> None:
    report = make_report([make_finding("F-1", iri=view_of(COMPLETE_14).nodes[0].iri)])
    data = build_view_data(view_of(COMPLETE_14), SCHEMA, report)
    assert json.loads(json.dumps(data, sort_keys=True)) == data
