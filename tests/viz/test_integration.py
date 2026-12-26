"""graph.html in the analysis output, and the links from report.html (FR-CLI-001, FR-REP-007)."""

from __future__ import annotations

import json
import re
import shutil
from pathlib import Path
from urllib.parse import unquote

import pytest
from viz_helpers import COMPLETE_14, FIXTURES, PUBLIC_FILES, ROOT, SCHEMA

from dexpi_kg.api import analyse, write_outputs
from dexpi_kg.config import (
    DEFAULT_GRAPH_NODE_LIMIT,
    Configuration,
    ConfigurationError,
    OutputConfig,
    effective_configuration,
    parse_configuration,
)
from dexpi_kg.export import UnsafePathError
from dexpi_kg.export.html_report import render_report
from dexpi_kg.viz import VizOptions, build_view_data, render_graph_html

OFF = Configuration(output=OutputConfig(timestamp=False))


def embedded(path: Path) -> dict:  # type: ignore[type-arg]
    page = path.read_text(encoding="utf-8")
    block = re.search(r'id="graph-data">(.*?)</script>', page, re.S)
    assert block
    return json.loads(block.group(1))  # type: ignore[no-any-return]


def test_a_single_graph_writes_graph_html_beside_the_reports(tmp_path: Path) -> None:
    result = analyse(COMPLETE_14, OFF)
    written = write_outputs(result, tmp_path)
    assert tmp_path / "graph.html" in written
    data = embedded(tmp_path / "graph.html")
    assert data["meta"]["reportHref"] == "report.html"
    assert len(data["findings"]) == len(result.report["findings"])
    assert len(data["nodes"]) == result.graphs[0][1].number_of_nodes()


def test_finding_iris_resolve_to_nodes_and_the_report_links_to_them(tmp_path: Path) -> None:
    """FR-REP-007 and FR-VIZ-001 on the fixtures."""
    sources = [COMPLETE_14, *sorted((FIXTURES / "public" / "dexpi-1.3").glob("P0*.xml"))]
    for index, source in enumerate(sources):
        out = tmp_path / str(index)
        result = analyse(source, OFF)
        write_outputs(result, out)
        data = embedded(out / "graph.html")
        nodes = {n["iri"] for n in data["nodes"]}
        report = (out / "report.html").read_text(encoding="utf-8")
        with_iri = [f for f in data["findings"] if "iri" in f["location"]]
        for finding in with_iri:
            assert finding["location"]["iri"] in nodes
        highlighted = {n["iri"] for n in data["nodes"] if n["findingIds"]}
        assert highlighted == {f["location"]["iri"] for f in with_iri}
        # the flat list only: the Causes view shows each finding a second time, under its cause
        flat = report[report.index("<table id='findings'>") :]
        links = re.findall(r'class="graph-link" href="graph\.html#node=([^"]+)"', flat)
        assert sorted(unquote(link) for link in links) == sorted(
            f["location"]["iri"] for f in with_iri
        )


@pytest.mark.parametrize("source", PUBLIC_FILES, ids=lambda p: p.stem)
def test_the_page_of_each_public_fixture_matches_its_graph_and_its_findings(source: Path) -> None:
    """FR-VIZ-001 as the requirement names it: the HTML is generated for each public fixture; a
    parser test finds node and edge counts equal to the knowledge graph and one highlighted node
    per finding with a node location."""
    result = analyse(source, OFF)
    graph = result.graphs[0][1]
    page = render_graph_html(
        build_view_data(graph.view(), SCHEMA, result.report, VizOptions(include_timestamp=False))
    )
    block = re.search(r'id="graph-data">(.*?)</script>', page, re.S)
    assert block
    data = json.loads(block.group(1))
    assert len(data["nodes"]) == graph.number_of_nodes()
    assert len(data["edges"]) == graph.number_of_edges()
    nodes = {n["iri"] for n in data["nodes"]}
    located = {f["location"]["iri"] for f in data["findings"] if f["location"].get("iri") in nodes}
    highlighted = {n["iri"] for n in data["nodes"] if n["findingIds"]}
    assert highlighted == located
    # every finding with a node location is listed on exactly that node
    for finding in data["findings"]:
        iri = finding["location"].get("iri")
        if iri in nodes:
            node = next(n for n in data["nodes"] if n["iri"] == iri)
            assert finding["findingId"] in node["findingIds"]


def test_the_report_stays_self_contained() -> None:
    result = analyse(COMPLETE_14, OFF)
    page = render_report(result.report, {"complete-plant.xml": "graph.html"})
    assert not re.search(r"(?i)(src|href)=['\"]?https?:", page)
    assert "<script src" not in page
    assert "graph-link" in page
    assert "graph-link" not in render_report(result.report)


def test_several_graphs_write_a_page_per_file_and_link_to_it(tmp_path: Path) -> None:
    source = tmp_path / "in"
    (source / "sub").mkdir(parents=True)
    shutil.copy(COMPLETE_14, source / "a.xml")
    shutil.copy(COMPLETE_14, source / "sub" / "b.xml")
    result = analyse(source, OFF)
    out = tmp_path / "out"
    write_outputs(result, out)
    assert not (out / "graph.html").exists()
    page = out / "graphs" / "sub" / "b.xml" / "graph.html"
    assert embedded(page)["meta"]["reportHref"] == "../../../report.html"
    assert (
        embedded(out / "graphs" / "a.xml" / "graph.html")["meta"]["reportHref"]
        == "../../report.html"
    )
    report = (out / "report.html").read_text(encoding="utf-8")
    assert 'href="graphs/sub/b.xml/graph.html#node=' in report
    for file in ("a.xml", "sub/b.xml"):
        data = embedded(out / "graphs" / file / "graph.html")
        assert all(f["location"]["file"] == file for f in data["findings"])


def test_the_combined_graph_gets_one_page_with_every_findings(tmp_path: Path) -> None:
    source = tmp_path / "in"
    source.mkdir()
    shutil.copy(COMPLETE_14, source / "a.xml")
    shutil.copy(COMPLETE_14, source / "b.xml")
    config = Configuration(output=OutputConfig(timestamp=False, combined=True))
    result = analyse(source, config)
    write_outputs(result, tmp_path / "out")
    data = embedded(tmp_path / "out" / "graph.html")
    assert len(data["findings"]) == len(result.report["findings"])
    assert "combined graph" in data["meta"]["title"]


def test_build_kg_writes_the_page_without_findings(tmp_path: Path) -> None:
    result = analyse(COMPLETE_14, OFF, with_rules=False)
    write_outputs(result, tmp_path, reports=False)
    data = embedded(tmp_path / "graph.html")
    assert data["findings"] == []
    assert "reportHref" not in data["meta"]
    assert not (tmp_path / "report.html").exists()


def test_without_graphs_there_is_no_page_and_no_link(tmp_path: Path) -> None:
    write_outputs(analyse(COMPLETE_14, OFF), tmp_path, graphs=False)
    assert not (tmp_path / "graph.html").exists()
    assert "graph-link" not in (tmp_path / "report.html").read_text(encoding="utf-8")


def test_a_symbolic_link_at_graph_html_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (tmp_path / "target.html").write_text("keep")
    (out / "graph.html").symlink_to(tmp_path / "target.html")
    with pytest.raises(UnsafePathError):
        write_outputs(analyse(COMPLETE_14, OFF), out)
    assert (tmp_path / "target.html").read_text() == "keep"
    assert not (out / "report.html").exists()


def test_the_node_limit_setting() -> None:
    assert Configuration().output.graph_node_limit == DEFAULT_GRAPH_NODE_LIMIT == 5000
    config = parse_configuration({"output": {"graph_node_limit": 120}}, base_directory=ROOT)
    assert config.output.graph_node_limit == 120
    assert effective_configuration(config, ROOT)["output"]["graphNodeLimit"] == 120
    assert "graphNodeLimit" not in effective_configuration(Configuration(), ROOT)["output"]
    for bad in (0, -1, "many", True):
        with pytest.raises(ConfigurationError, match="graph_node_limit"):
            parse_configuration({"output": {"graph_node_limit": bad}}, base_directory=ROOT)


def test_a_low_limit_filters_the_written_page(tmp_path: Path) -> None:
    config = Configuration(output=OutputConfig(timestamp=False, graph_node_limit=5))
    write_outputs(analyse(COMPLETE_14, config), tmp_path)
    meta = embedded(tmp_path / "graph.html")["meta"]
    assert meta["filtered"] is True
    assert meta["nodeLimit"] == 5
    assert "Filtered view" in (tmp_path / "graph.html").read_text(encoding="utf-8")
