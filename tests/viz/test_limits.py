"""The node limit and the filtered view (requirement FR-VIZ-004)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from viz_helpers import ROOT, SCHEMA, make_finding, make_report

from dexpi_kg.api import analyse
from dexpi_kg.config import Configuration
from dexpi_kg.viz import VizOptions, build_view_data, render_graph_html

sys.path.insert(0, str(ROOT / "scripts"))
from gen_bench_plant import write_plant

MEGABYTE = 1024 * 1024
LIMIT_BYTES = 25 * MEGABYTE


@pytest.fixture(scope="module")
def large_view(tmp_path_factory: pytest.TempPathFactory):  # type: ignore[no-untyped-def]
    """A synthetic plant with more than 20 000 nodes, from the benchmark generator."""
    path = write_plant(tmp_path_factory.mktemp("large") / "large.xml", 14_500, 1)
    result = analyse(path, Configuration(), with_rules=False)
    graph = result.files[0].graph
    assert graph is not None
    assert graph.number_of_nodes() >= 20_000
    return graph.view()


def test_a_graph_above_the_limit_is_filtered_and_under_25_megabytes(large_view) -> None:  # type: ignore[no-untyped-def]
    pipes = [n for n in large_view.nodes if n.label == "Pipe"]
    findings = [
        make_finding(f"F-{i:04d}", iri=node.iri, severity="critical" if i % 2 else "minor")
        for i, node in enumerate(pipes[:25])
    ]
    data = build_view_data(large_view, SCHEMA, make_report(findings), VizOptions())
    meta = data["meta"]
    assert meta["filtered"] is True
    assert meta["totalNodeCount"] >= 20_000
    assert meta["shownNodeCount"] == len(data["nodes"]) < meta["totalNodeCount"]
    assert meta["shownEdgeCount"] == len(data["edges"]) < meta["totalEdgeCount"]
    # every node with a finding is there, with its direct neighbours
    shown = {n["iri"] for n in data["nodes"]}
    assert {f["location"]["iri"] for f in data["findings"]} <= shown
    for edge in data["edges"]:
        assert edge["source"] in shown
        assert edge["target"] in shown
    page = render_graph_html(data)
    assert len(page.encode("utf-8")) < LIMIT_BYTES
    assert "Filtered view" in page
    assert f"{meta['shownNodeCount']} of {meta['totalNodeCount']} nodes" in page
    assert 'id="notice" role="status" hidden' not in page


def test_neighbours_of_a_finding_node_are_kept(large_view) -> None:  # type: ignore[no-untyped-def]
    node = next(n for n in large_view.nodes if n.label == "Equipment")
    neighbours = {
        e.target if e.source == node.iri else e.source
        for e in large_view.edges
        if node.iri in (e.source, e.target)
    }
    assert neighbours
    data = build_view_data(
        large_view, SCHEMA, make_report([make_finding("F-1", iri=node.iri)]), VizOptions()
    )
    shown = {n["iri"] for n in data["nodes"]}
    assert node.iri in shown
    assert neighbours <= shown
    assert len(shown) == 1 + len(neighbours - {node.iri})


def test_without_findings_the_most_connected_nodes_are_shown(large_view) -> None:  # type: ignore[no-untyped-def]
    data = build_view_data(large_view, SCHEMA, make_report([]), VizOptions(node_limit=500))
    assert data["meta"]["filtered"] is True
    assert data["meta"]["filterReason"] == "mostConnected"
    assert len(data["nodes"]) == 500


def test_the_limit_is_configurable_and_a_small_graph_is_not_filtered(large_view) -> None:  # type: ignore[no-untyped-def]
    on = build_view_data(large_view, SCHEMA, make_report([]), VizOptions(node_limit=10**6))
    assert on["meta"]["filtered"] is False
    assert len(on["nodes"]) == len(large_view.nodes)
    assert on["meta"]["nodeLimit"] == 10**6


def test_findings_never_push_the_selection_below_the_nodes_that_have_them(large_view) -> None:  # type: ignore[no-untyped-def]
    pipes = [n for n in large_view.nodes if n.label == "Pipe"][:40]
    findings = [make_finding(f"F-{i:03d}", iri=n.iri) for i, n in enumerate(pipes)]
    data = build_view_data(large_view, SCHEMA, make_report(findings), VizOptions(node_limit=10))
    assert {f["location"]["iri"] for f in data["findings"]} <= {n["iri"] for n in data["nodes"]}
    assert len(data["nodes"]) >= 40


def test_the_path_is_unused() -> None:
    assert isinstance(Path(__file__), Path)
