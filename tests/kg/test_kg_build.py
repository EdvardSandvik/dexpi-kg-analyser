"""Knowledge graph builder: conformance, provenance, determinism and golden summaries.

FR-KG-001 (schema conformance), FR-KG-002 (deterministic identifiers), FR-KG-004 (provenance),
FR-KG-009 (statistics), FR-KG-011 (origin), NFR-DET-001; decision records 0004, 0005 and 0007.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

import networkx as nx
import pytest
from kg_helpers import (
    BROKEN,
    COMPLETE_13,
    COMPLETE_14,
    FIXTURES,
    PUBLIC,
    ROOT,
    SYNTHETIC,
    TEST_BUILD,
    built,
    by_name,
    graph_of,
    model_of,
    read,
    relative,
)

from dexpi_kg.kg import (
    build_from_read_result,
    build_graph,
    combine,
    edge_problems,
    graph_problems,
    make_build_info,
    node_problems,
)
from dexpi_kg.model import (
    Association,
    ElementKey,
    Equipment,
    InferredRelationship,
    PipingComponent,
    PipingNetworkSegment,
    PipingNode,
    ReadResult,
    ResolvedReference,
)
from dexpi_kg.schema import load_schema

GOLDEN = Path(__file__).parent / "golden" / "graph_summary.json"
ALL_FIXTURES = [*PUBLIC, *SYNTHETIC]


def summary(path: Path) -> dict[str, object]:
    graph = graph_of(path)
    stats = graph.stats()
    return {
        "nodes": stats.node_count,
        "edges": stats.edge_count,
        "nodesPerLabel": dict(stats.nodes_per_label),
        "edgesPerType": dict(stats.edges_per_type),
        "componentSizes": list(stats.component_sizes),
        "hash": graph.view().stable_hash(),
    }


# ------------------------------------------------------------------------------ conformance


@pytest.mark.parametrize("path", ALL_FIXTURES, ids=relative)
def test_every_fixture_builds_conformant(path: Path) -> None:
    """FR-KG-001, FR-KG-004, FR-KG-011: no builder finding, no conformance problem."""
    result = built(path)
    assert result.findings == ()
    assert graph_problems(result.graph) == []
    for edge in result.graph.edges():
        assert result.graph.properties(edge.iri)["origin"] == "declared"


@pytest.mark.parametrize("path", sorted(BROKEN.glob("*.xml")), ids=lambda p: p.name)
def test_broken_fixtures_never_give_internal_errors(path: Path) -> None:
    """Input faults are not analyser faults (amendment to decision record 0004)."""
    result = build_from_read_result(read(path), TEST_BUILD)
    if result is None:
        assert read(path).model is None
        return
    assert result.findings == ()
    assert graph_problems(result.graph) == []


def test_every_model_entity_becomes_a_node() -> None:
    for path in ALL_FIXTURES:
        model = model_of(path)
        graph = graph_of(path)
        unresolved = len(model.unresolved_references())
        assert graph.number_of_nodes() == len(model) + 1 + unresolved, path


def test_golden_summaries() -> None:
    """Node and edge counts per class and type, and a stable hash of the sorted graph."""
    current = {relative(p): summary(p) for p in ALL_FIXTURES}
    totals = {
        "publicNodes": sum(int(current[relative(p)]["nodes"]) for p in PUBLIC),  # type: ignore[call-overload]
        "publicEdges": sum(int(current[relative(p)]["edges"]) for p in PUBLIC),  # type: ignore[call-overload]
    }
    data = {"totals": totals, "files": current}
    text = json.dumps(data, sort_keys=True, indent=2) + "\n"
    if os.environ.get("DEXPI_KG_UPDATE_GOLDEN") == "1":  # pragma: no cover - maintenance
        GOLDEN.write_text(text, encoding="utf-8", newline="\n")
    assert text == GOLDEN.read_text(encoding="utf-8")


# ------------------------------------------------------------------------------ provenance


def test_provenance_fields() -> None:
    """Decision record 0007: the fields of every node and edge, from the shared records."""
    graph = graph_of(COMPLETE_14)
    nozzle = by_name(graph, "V-101-N2")
    provenance = graph.provenance(nozzle)
    assert provenance["sourceFile"] == "synthetic/dexpi-1.4/complete-plant.xml"
    assert provenance["sourceElementId"] == "V-101-N2"
    assert provenance["sourceXpath"] == "/PlantModel[1]/Equipment[1]/Nozzle[2]"
    assert provenance["sourceElementType"] == "Nozzle"
    assert provenance["dexpiVersion"] == "1.4"
    assert provenance["analyserVersion"] == "0.0.0-test"
    assert isinstance(provenance["sourceLine"], int)
    assert "buildTimestamp" not in provenance
    document = graph.nodes("SourceDocument")[0]
    assert provenance["sourceDocumentLink"] == document
    item = graph.out_edges(by_name(graph, "PipingNetworkSegment-1"), "HAS_SOURCE_ITEM")[0]
    assert graph.provenance(item.iri)["sourceXpath"].endswith("/Connection[1]/@FromID")  # type: ignore[union-attr]


def test_build_timestamp_when_enabled() -> None:
    info = make_build_info(build_timestamp="2026-10-08T12:00:00Z")
    graph = build_graph(model_of(COMPLETE_14), info).graph
    assert info.analyser_version
    assert info.schema_version == load_schema().version
    for iri in (*graph.nodes(), *(e.iri for e in graph.edges())):
        assert graph.provenance(iri)["buildTimestamp"] == "2026-10-08T12:00:00Z"
    assert graph_problems(graph) == []


# ------------------------------------------------------------------------------ determinism


def test_two_builds_are_identical() -> None:
    model = model_of(COMPLETE_14)
    assert (
        build_graph(model, TEST_BUILD).graph.view() == build_graph(model, TEST_BUILD).graph.view()
    )


def test_hashes_do_not_depend_on_the_hash_seed() -> None:
    """FR-KG-002, NFR-DET-001: same IRIs and same graph under different hash seeds."""
    script = (
        "import sys; sys.path.insert(0, sys.argv[1]);"
        "from pathlib import Path; from kg_helpers import graph_of;"
        "print(graph_of(Path(sys.argv[2])).view().stable_hash())"
    )
    hashes = set()
    for seed in ("0", "7", "4242"):
        result = subprocess.run(
            [sys.executable, "-c", script, str(Path(__file__).parent), str(PUBLIC[0])],
            capture_output=True,
            text=True,
            check=True,
            env={**os.environ, "PYTHONHASHSEED": seed},
            cwd=ROOT,
        )
        hashes.add(result.stdout.strip())
    assert hashes == {graph_of(PUBLIC[0]).view().stable_hash()}


def test_iris_do_not_depend_on_the_directory(tmp_path: Path) -> None:
    """FR-KG-002: a copy elsewhere with the same document key gives the same IRIs."""
    from dexpi_kg.model import ReaderContext
    from dexpi_kg.readers import read_file

    copy = tmp_path / "elsewhere" / "complete-plant.xml"
    copy.parent.mkdir()
    copy.write_bytes(COMPLETE_14.read_bytes())
    key = relative(COMPLETE_14)
    moved = read_file(copy, ReaderContext(document_key=key, source_file=key))
    graph = build_from_read_result(moved, TEST_BUILD)
    assert graph is not None
    assert graph.graph.nodes() == graph_of(COMPLETE_14).nodes()


def test_versions_give_identical_graphs() -> None:
    """The 1.3 and 1.4 complete plants differ only in version properties and version names."""
    differences = {
        "dexpiVersion",
        "applicationVersion",
        "schemaVersion",
        "sourceFile",
        "sourceDocumentLink",
        "sourceLine",
        "sourceSha256",
        "documentKey",
        "dexpiClass",
        "dexpiClassUri",
        "sourceElementType",
        "displayName",
        "iri",
        "genericAttributes",
    }

    def shape(path: Path) -> tuple[object, ...]:
        graph = graph_of(path)
        nodes = sorted(
            (
                graph.label(n),
                str(graph.provenance(n)["sourceXpath"])
                .replace("MeasuringSystem", "X")
                .replace("ProcessSignalGeneratingSystem", "X"),
                tuple(
                    sorted((k, v) for k, v in graph.properties(n).items() if k not in differences)
                ),
            )
            for n in graph.nodes()
        )
        edges = sorted(
            (
                e.type,
                graph.label(e.source),
                graph.label(e.target),
                tuple(
                    sorted(
                        (k, v) for k, v in graph.properties(e.iri).items() if k not in differences
                    )
                ),
            )
            for e in graph.edges()
        )
        return tuple(nodes), tuple(edges)

    assert shape(COMPLETE_13) == shape(COMPLETE_14)
    assert (
        graph_of(COMPLETE_13).stats().nodes_per_label
        == graph_of(COMPLETE_14).stats().nodes_per_label
    )


# ------------------------------------------------------------------------------ derivations


def test_complete_plant_edges() -> None:
    graph = graph_of(COMPLETE_14)
    segment = by_name(graph, "PipingNetworkSegment-1")
    valve = by_name(graph, "GlobeValve-1")
    item = graph.out_edges(segment, "HAS_ITEM")[0]
    assert item.target == valve
    assert graph.properties(item.iri)["order"] == 1
    roles = {
        graph.provenance(e.target)["sourceElementId"]: graph.properties(e.iri).get("flowRole")
        for e in graph.out_edges(valve, "HAS_NODE")
    }
    assert roles == {"GlobeValve-1-PipingNode-1": "in", "GlobeValve-1-PipingNode-2": "out"}
    assert len(graph.edges("CONNECTED_TO")) == 3
    flows = graph.edges("FLOWS_TO")
    assert len(flows) == 3
    assert {graph.properties(e.iri)["directionEvidence"] for e in flows} == {"segmentOrientation"}
    for relationship in ("FULFILLED_BY", "HAS_LOGICAL_START", "REFERS_TO", "INCLUDES_FUNCTION"):
        for edge in graph.edges(relationship):
            assert graph.properties(edge.iri)["declaredBy"] == "both"
    associated = graph.edges("ASSOCIATED_WITH")
    assert len(associated) == 1
    assert graph.properties(associated[0].iri)["associationType"] == "is a collection including"
    assert graph.properties(by_name(graph, "V-101"))["tagName"] == "V-101"
    assert "genericAttributes" in graph.properties(by_name(graph, "V-101"))


def _replace_entity(model, which: str, **changes):  # type: ignore[no-untyped-def]
    entities = tuple(
        replace(e, **changes) if e.key == ElementKey(which) else e for e in model.entities
    )
    return replace(model, entities=entities)


def test_invalid_enumeration_value_is_kept() -> None:
    """An input fault is kept as written (amendment to decision record 0004)."""
    model = _replace_entity(model_of(COMPLETE_14), "id:V-101-N1-PipingNode", node_type="foo")
    result = build_graph(model, TEST_BUILD)
    assert result.findings == ()
    node = by_name(result.graph, "V-101-N1-PipingNode")
    assert result.graph.properties(node)["nodeType"] == "foo"


def test_same_flow_node_omits_flow_role() -> None:
    model = model_of(COMPLETE_14)
    valve = model.entity(ElementKey("id:GlobeValve-1"))
    assert isinstance(valve, PipingComponent)
    assert valve.flow_in is not None
    changed = _replace_entity(model, "id:GlobeValve-1", flow_out=valve.flow_in)
    graph = build_graph(changed, TEST_BUILD).graph
    roles = [
        graph.properties(e.iri).get("flowRole")
        for e in graph.out_edges(by_name(graph, "GlobeValve-1"), "HAS_NODE")
    ]
    assert roles == [None, None]


def test_dual_flow_gives_both_directions() -> None:
    changed = _replace_entity(model_of(COMPLETE_14), "id:PipingNetworkSegment-1", dual_flow=True)
    graph = build_graph(changed, TEST_BUILD).graph
    flows = graph.edges("FLOWS_TO")
    assert len(flows) == 6
    assert {graph.properties(e.iri)["directionEvidence"] for e in flows} == {"dualFlow"}


def test_segment_without_connection_has_no_flow() -> None:
    changed = _replace_entity(model_of(COMPLETE_14), "id:PipingNetworkSegment-1", connection=None)
    graph = build_graph(changed, TEST_BUILD).graph
    assert graph.edges("FLOWS_TO") == ()
    assert len(graph.edges("CONNECTED_TO")) == 1


def test_typed_association_outside_the_range_falls_back() -> None:
    """A typed association whose endpoints do not fit becomes ASSOCIATED_WITH, not an error."""
    model = model_of(COMPLETE_14)
    vessel = model.entity(ElementKey("id:Vessel-1"))
    assert isinstance(vessel, Equipment)
    odd = Association(
        key=vessel.key.child("Association", 1),
        provenance=vessel.provenance,
        association_type="is located in",
        target=ResolvedReference(
            attribute="ItemID",
            value="Pump-1",
            target=ElementKey("id:Pump-1"),
            provenance=vessel.provenance,
        ),
        dexpi_attribute="ActuatingFunction.ActuatingLocation",
        side="forward",
    )
    changed = _replace_entity(model, "id:Vessel-1", associations=(odd,))
    result = build_graph(changed, TEST_BUILD)
    assert result.findings == ()
    assert result.graph.edges("HAS_ACTUATING_LOCATION") == ()
    assert len(result.graph.edges("ASSOCIATED_WITH")) == 2


def test_unresolved_references_become_nodes() -> None:
    graph = graph_of(BROKEN / "dangling-item-id.xml")
    records = graph.nodes("UnresolvedReference")
    assert len(records) == 1
    properties = graph.properties(records[0])
    assert properties["referenceAttribute"] == "ItemID"
    assert properties["unresolvedReason"] == "notFound"
    link = graph.in_edges(records[0], "HAS_UNRESOLVED_REFERENCE")
    assert len(link) == 1
    assert graph.label(link[0].source) == "Equipment"


def test_analyser_faults_give_internal_errors() -> None:
    """FR-KG-001: undefined or dangling content is refused with an internal-error finding."""
    model = model_of(COMPLETE_14)
    ghost = _replace_entity(model, "id:Vessel-1", nozzles=(ElementKey("id:ghost"),))
    result = build_graph(ghost, TEST_BUILD)
    assert [f.rule_id for f in result.findings] == ["internal-error"]
    assert "missing entity id:ghost" in result.findings[0].message
    assert result.findings[0].category == "internal"

    node = model.entity(ElementKey("id:V-101-N1-PipingNode"))
    assert isinstance(node, PipingNode)
    inferred = InferredRelationship(
        relationship_type="INFERRED_NEAR",
        source=ElementKey("id:Vessel-1"),
        target=ElementKey("id:Pump-1"),
        derivation_method="proximity",
        confidence_per_mille=500,
        provenance=node.provenance,
    )
    unknown = build_graph(replace(model, inferred_relationships=(inferred,)), TEST_BUILD)
    assert "is not in the schema" in unknown.findings[0].message

    with pytest.raises(ValueError, match="duplicate element key"):
        replace(model, entities=(*model.entities, model.dexpi_model))

    clash = _replace_entity(model, "id:Vessel-1", key=ElementKey("document"))
    clashed = build_graph(clash, TEST_BUILD)
    assert any("built twice" in f.message for f in clashed.findings)


def test_node_and_edge_checks() -> None:
    schema = load_schema()
    assert node_problems(schema, "Valve", {}) == ["node label Valve is not a schema class"]
    assert "abstract" in node_problems(schema, "ConceptualObject", {})[0]
    assert "not defined" in node_problems(schema, "Nozzle", {"colour": "red"})[0]
    assert "wrong datatype" in node_problems(schema, "PipingNode", {"nodeIndex": "1"})[0]
    assert "wrong datatype" in node_problems(schema, "PipingNetworkSegment", {"dualFlow": "yes"})[0]
    assert "stored as a property" in node_problems(schema, "Nozzle", {"sourceFile": "a"})[0]
    assert edge_problems(schema, "HAS_GADGET", "Nozzle", "Nozzle", {}) == [
        "edge type HAS_GADGET is not a schema relationship"
    ]
    problems = edge_problems(schema, "HAS_NOZZLE", "Pipe", "Equipment", {"order": 1})
    assert len(problems) == 3
    assert node_problems(schema, "PipingNode", {"nodeIndex": True}) != []


def test_inferred_relationships_with_a_schema_type() -> None:
    """FR-MOD-007: a test-only inferring component gives filterable inferred edges."""
    from dexpi_kg.kg.queries import cq27_inferred_edges
    from dexpi_kg.schema.types import RelationshipDef

    schema = load_schema()
    near = RelationshipDef(
        name="INFERRED_NEAR",
        rdf_name="inferredNear",
        label="inferred near",
        definition="An inferred near relationship is a test relationship that links two items.",
        domain="ConceptualObject",
        range="ConceptualObject",
        directed=False,
        basis="heuristic",
    )
    extended = replace(schema, relationships=(*schema.relationships, near))
    model = model_of(COMPLETE_14)
    vessel = model.entity(ElementKey("id:Vessel-1"))
    inferred = InferredRelationship(
        relationship_type="INFERRED_NEAR",
        source=ElementKey("id:Vessel-1"),
        target=ElementKey("id:Pump-1"),
        derivation_method="proximity",
        confidence_per_mille=750,
        provenance=vessel.provenance,
    )
    result = build_graph(replace(model, inferred_relationships=(inferred,)), TEST_BUILD, extended)
    assert result.findings == ()
    edges = cq27_inferred_edges(result.graph)
    assert len(edges) == 1
    properties = result.graph.properties(edges[0])
    assert properties["confidence"] == 750
    assert properties["derivationMethod"] == "proximity"


# --------------------------------------------------------------------------- the read API


def test_read_api_and_immutability() -> None:
    graph = graph_of(COMPLETE_14)
    assert len(graph.nodes("PipingNodeOwner")) == 5
    assert len(graph.nodes("ConceptualObject")) == graph.number_of_nodes() - 2
    nozzle = by_name(graph, "V-101-N1")
    assert nozzle in graph
    assert "nowhere" not in graph
    assert graph.label(nozzle) == "Nozzle"
    edge = graph.in_edges(nozzle, "HAS_NOZZLE")[0]
    assert graph.edge(edge.iri) == edge
    assert graph.out_edges(edge.source)
    assert graph.properties(edge.iri)["iri"] == edge.iri
    assert graph.documents[0].dexpi_version == "1.4"
    assert graph.build_info is TEST_BUILD
    with pytest.raises(nx.NetworkXError):
        graph._graph.add_node("x")
    with pytest.raises(KeyError):
        graph.projection("nothing")


def test_projections() -> None:
    graph = graph_of(COMPLETE_14)
    topology = graph.projection("processTopology")
    assert not topology.is_directed()
    assert topology.number_of_nodes() == 8
    flow = graph.projection("flowNetwork")
    assert flow.is_directed()
    assert flow.number_of_edges() == 3
    instrumentation = graph.projection("instrumentation")
    assert instrumentation.number_of_edges() == 13
    assert graph.projection("pipingConnectivity").number_of_edges() == 3


def test_statistics() -> None:
    """FR-KG-009 and the utilisation figures of KG-STRUCT-007 and -008."""
    stats = graph_of(COMPLETE_14).stats()
    data = stats.to_json_data()
    assert data["nodeCount"] == 31
    assert data["edgeCount"] == 47
    assert data["componentSizes"] == [8]
    assert data["isolatedNodes"] == 0
    assert data["classUtilisation"] == {"used": 21, "defined": 29}
    assert data["relationshipUtilisation"] == {"used": 25, "defined": 33}
    assert sum(stats.degree_histogram.values()) == 31


def test_combined_graph_has_no_collisions() -> None:
    """FR-KG-008: the same IDs in two documents never share an IRI."""
    from dexpi_kg.model import ReaderContext
    from dexpi_kg.readers import read_file

    other = read_file(COMPLETE_14, ReaderContext(document_key="copy.xml", source_file="copy.xml"))
    second = build_from_read_result(other, TEST_BUILD)
    assert second is not None
    first = graph_of(COMPLETE_14)
    union = combine([first, second.graph])
    assert union.number_of_nodes() == 2 * first.number_of_nodes()
    assert union.number_of_edges() == 2 * first.number_of_edges()
    assert [d.document_key for d in union.documents] == ["copy.xml", relative(COMPLETE_14)]
    assert union.stats().component_sizes == (8, 8)
    with pytest.raises(ValueError, match="at least one"):
        combine([])
    with pytest.raises(ValueError, match="occurs in two graphs"):
        combine([first, first])
    other_build = build_graph(model_of(COMPLETE_14), replace(TEST_BUILD, config_hash="x")).graph
    with pytest.raises(ValueError, match="share the schema"):
        combine([first, other_build])


def test_build_from_failed_read_result() -> None:
    assert build_from_read_result(ReadResult(reader_id=None, status="failed"), TEST_BUILD) is None


def test_graphics_counts_in_the_read_result() -> None:
    result = read(PUBLIC[0])
    assert sum(result.graphics_counts.values()) == 3357
    assert result.graphics_counts["Position"] > 0


def test_timing_of_the_largest_public_example(capsys: pytest.CaptureFixture[str]) -> None:
    """A timing note, not a benchmark: building the largest public example stays well under 5 s."""
    largest = max(PUBLIC, key=lambda p: p.stat().st_size)
    model = model_of(largest)
    started = time.perf_counter()
    graph = build_graph(model, TEST_BUILD).graph
    seconds = time.perf_counter() - started
    with capsys.disabled():
        print(
            f"\n[timing] {largest.name}: {graph.number_of_nodes()} nodes, "
            f"{graph.number_of_edges()} edges built in {seconds:.3f} s"
        )
    assert seconds < 5


def test_segments_keep_their_one_connection() -> None:
    """The synthetic fixtures have one connection per segment (commit f1d9ac2)."""
    for path in SYNTHETIC:
        for segment in model_of(path).of_type(PipingNetworkSegment):
            assert segment.connection is None or segment.connection.source_item is not None
    assert (FIXTURES / "broken" / "segment-two-connections.xml").exists()
