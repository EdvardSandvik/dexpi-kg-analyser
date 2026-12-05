"""Competency-question query tests (FR-KG-010, requirements section 7, architecture section 7).

One test per competency question, named ``test_cq<NN>_...``. The fixture is the synthetic complete
plant (DEXPI 1.4). Where the plant gives an empty answer, a second case with a known fault (a broken
fixture or an edited model) shows that the query finds it. CQ-04, CQ-22 and CQ-25 are partial by
design (architecture section 7); their tests assert exactly the recorded scope. A meta-test checks
that every competency question of the requirements has a test here.
"""

from __future__ import annotations

import re
import sys
from dataclasses import replace

from kg_helpers import (
    BROKEN,
    COMPLETE_14,
    PUBLIC,
    ROOT,
    TEST_BUILD,
    by_name,
    element_ids,
    graph_of,
    model_of,
)

from dexpi_kg.kg import KnowledgeGraph, build_graph
from dexpi_kg.kg import queries as q
from dexpi_kg.model import ElementKey, ReaderContext
from dexpi_kg.readers import read_file
from dexpi_kg.schema import load_schema


def plant() -> KnowledgeGraph:
    return graph_of(COMPLETE_14)


def edited(which: str, **changes: object) -> KnowledgeGraph:
    return edited_many({which: changes})


def edited_many(edits: dict[str, dict[str, object]]) -> KnowledgeGraph:
    model = model_of(COMPLETE_14)
    entities = tuple(
        replace(e, **edits[e.key.value]) if e.key.value in edits else e for e in model.entities
    )
    return build_graph(replace(model, entities=entities), TEST_BUILD).graph


def names(graph: KnowledgeGraph, iris: tuple[str, ...]) -> list[str]:
    return element_ids(graph, iris)


def test_cq01_unconnected_nozzles() -> None:
    graph = plant()
    assert names(graph, q.cq01_unconnected_nozzles(graph)) == ["P-101-N2", "V-101-N1"]
    vessel = by_name(graph, "V-101")
    assert names(graph, q.cq01_unconnected_nozzles(graph, vessel)) == ["V-101-N1"]


def test_cq02_functions_without_process_connection() -> None:
    graph = plant()
    assert q.cq02_functions_without_process_connection(graph) == ()
    # Without both sides of the valve reference, the loop has no process connection.
    cut = edited_many(
        {
            "id:OperatedValveReference-1": {"associations": ()},
            "id:GlobeValve-1": {"associations": ()},
        }
    )
    assert names(cut, q.cq02_functions_without_process_connection(cut)) == [
        "ProcessInstrumentationFunction-1"
    ]


def test_cq03_source_of() -> None:
    graph = plant()
    source = q.cq03_source_of(graph, by_name(graph, "GlobeValve-1"))
    assert source["sourceFile"] == "synthetic/dexpi-1.4/complete-plant.xml"
    assert source["sourceElementId"] == "GlobeValve-1"
    assert source["sourceXpath"] == (
        "/PlantModel[1]/PipingNetworkSystem[1]/PipingNetworkSegment[1]/PipingComponent[1]"
    )
    assert isinstance(source["sourceLine"], int)


def test_cq04_segments_with_missing_end() -> None:
    """Partial: the knowledge graph part; the no-connection case is a model query."""
    assert q.cq04_segments_with_missing_end(plant()) == ()
    assert q.cq04_segments_without_connection(model_of(COMPLETE_14)) == ()
    one_end = graph_of(BROKEN / "connection-one-end.xml")
    missing = q.cq04_segments_with_missing_end(one_end)
    assert len(missing) == 1
    no_connection = replace(
        model_of(COMPLETE_14),
        entities=tuple(
            replace(e, connection=None) if e.key == ElementKey("id:PipingNetworkSegment-1") else e
            for e in model_of(COMPLETE_14).entities
        ),
    )
    assert q.cq04_segments_without_connection(no_connection) == ("id:PipingNetworkSegment-1",)


def test_cq05_downstream() -> None:
    graph = plant()
    result = q.cq05_downstream(graph, by_name(graph, "V-101-N2"))
    labels = [graph.label(n) for n in result.elements]
    assert labels == ["Pipe", "PipingComponent", "Nozzle"]
    assert names(graph, result.elements[1:]) == ["GlobeValve-1", "P-101-N1"]
    assert result.direction_unknown == ()
    undirected = edited("id:PipingNetworkSegment-1", connection=None)
    start = by_name(undirected, "GlobeValve-1")
    unknown = q.cq05_downstream(undirected, start)
    assert unknown.elements == ()
    assert len(unknown.direction_unknown) == 1


def test_cq06_open_line_ends() -> None:
    assert q.cq06_open_line_ends(plant()) == ()
    open_end = edited("id:PipingNetworkSegment-1", connection=None)
    found = q.cq06_open_line_ends(open_end)
    assert [open_end.label(member) for _, member in found] == ["Pipe", "PipingComponent"]


def test_cq07_duplicated_identifiers() -> None:
    graph = plant()
    found = [
        (prop, value, names(graph, nodes))
        for _, prop, value, nodes in q.cq07_duplicated_identifiers(graph)
    ]
    assert found == [
        ("subTagName", "N1", ["P-101-N1", "V-101-N1"]),
        ("subTagName", "N2", ["P-101-N2", "V-101-N2"]),
    ]


def test_cq08_untagged() -> None:
    assert q.cq08_untagged(plant()) == ()
    untagged = edited("id:Vessel-1", tag_name=None)
    assert names(untagged, q.cq08_untagged(untagged)) == ["Vessel-1"]


def test_cq09_sub_networks() -> None:
    graph = plant()
    components = q.cq09_sub_networks(graph)
    assert [len(c) for c in components] == [8]
    assert graph.stats().component_sizes == (8,)
    split = edited("id:PipingNetworkSegment-1", connection=None, chain=())
    assert sorted(len(c) for c in q.cq09_sub_networks(split)) == [3, 3]


def test_cq10_equipment_without_nozzles() -> None:
    assert q.cq10_equipment_without_nozzles(plant()) == ()
    tank = graph_of(PUBLIC[3])  # E01: a tank and two chambers, no nozzles
    assert len(q.cq10_equipment_without_nozzles(tank)) == 1


def test_cq11_orphans() -> None:
    assert q.cq11_orphans(plant()) == ()
    assert graph_of(COMPLETE_14).stats().isolated_nodes == 0


def test_cq12_high_degree() -> None:
    graph = plant()
    found = {graph.label(n): d for n, d in q.cq12_high_degree(graph, 6)}
    assert found == {"DexpiModel": 10, "PipingNetworkSegment": 7, "PipingComponent": 8}
    assert q.cq12_high_degree(graph, 10) == ()


def test_cq13_unused_schema_terms() -> None:
    classes, relationships = q.cq13_unused_schema_terms(plant())
    assert classes == (
        "UnresolvedReference",
        "Drawing",
        "Chamber",
        "PipeOffPageConnector",
        "PropertyBreak",
        "SignalNode",
        "ActuatingElectricalFunction",
        "PipeOffPageConnectorReference",
        "SignalOffPageConnectorReference",
    )
    assert "ConnectionNode" not in classes  # abstract, used through PipingNode
    assert "HAS_CHAMBER" in relationships
    assert "HAS_ACTUATING_ELECTRICAL_LOCATION" in relationships  # schema 0.3.0
    assert len(relationships) == 10


def test_cq14_lacking_provenance() -> None:
    assert q.cq14_lacking_provenance(plant()) == ()
    stamped = build_graph(
        model_of(COMPLETE_14), replace(TEST_BUILD, build_timestamp="2026-10-08T00:00:00Z")
    ).graph
    assert q.cq14_lacking_provenance(stamped) == ()


def test_cq15_duplicate_ids_and_dangling_references() -> None:
    graph = plant()
    assert q.cq15_duplicate_ids(graph) == ()
    assert q.cq15_dangling_references(graph) == ()
    duplicated = graph_of(BROKEN / "duplicate-ids.xml")
    found = q.cq15_duplicate_ids(duplicated)
    assert [(element_id, len(nodes)) for _, element_id, nodes in found] == [("Vessel-1", 2)]
    dangling = graph_of(BROKEN / "dangling-item-id.xml")
    assert len(q.cq15_dangling_references(dangling)) == 1


def test_cq16_identifiers_not_matching() -> None:
    graph = plant()
    found = q.cq16_identifiers_not_matching(graph, r"[A-Z]+-\d+")
    values = sorted(value for _, value in found)
    assert values == ["01", "01", "1", "HV 01", "N1", "N1", "N2", "N2"]
    assert q.cq16_identifiers_not_matching(graph, r".+") == ()


def test_cq17_missing_metadata() -> None:
    graph = plant()
    found = [
        (graph.label(n) if n.startswith("http") else n, p)
        for n, p in q.cq17_missing_metadata(graph)
    ]
    assert found == [("Drawing", ""), ("MetaData", "creationDateRepresentation")]


def test_cq18_loop_members() -> None:
    """Fully answerable for control loops since schema 0.2.0."""
    graph = plant()
    loop = by_name(graph, "InstrumentationLoopFunction-1")
    members = q.cq18_loop_members(graph, loop)
    assert names(graph, members.functions) == ["ProcessInstrumentationFunction-1"]
    assert [
        (names(graph, (line,)), names(graph, starts), names(graph, ends))
        for line, starts, ends in members.signal_lines
    ] == [
        (["SignalLineFunction-1"], ["ProcessSignalGeneratingFunction-1"], ["ActuatingFunction-1"])
    ]
    assert names(graph, members.operated_valves) == ["GlobeValve-1"]


def test_cq19_valves_on_segment() -> None:
    graph = plant()
    segment = by_name(graph, "PipingNetworkSegment-1")
    assert names(graph, q.cq19_valves_on_segment(graph, segment, {"GlobeValve", "BallValve"})) == [
        "GlobeValve-1"
    ]
    assert q.cq19_valves_on_segment(graph, segment, {"BallValve"}) == ()


def test_cq20_contradicting_flow() -> None:
    assert q.cq20_contradicting_flow(plant()) == ()
    model = model_of(COMPLETE_14)
    segment = model.entity(ElementKey("id:PipingNetworkSegment-1"))
    connection = segment.connection  # type: ignore[union-attr]
    swapped = replace(
        connection,
        source_item=connection.target_item,
        source_node=connection.target_node,
        target_item=connection.source_item,
        target_node=connection.source_node,
    )
    reverse = replace(
        segment,
        key=ElementKey("id:Reverse"),
        chain=tuple(reversed(segment.chain)),  # type: ignore[union-attr]
        connection=swapped,
    )
    both = replace(model, entities=(*model.entities, reverse))
    graph = build_graph(both, TEST_BUILD).graph
    assert len(q.cq20_contradicting_flow(graph)) == 3


def test_cq21_version_and_tool() -> None:
    rows = q.cq21_version_and_tool(plant())
    assert rows == (
        {
            "sourceFile": "synthetic/dexpi-1.4/complete-plant.xml",
            "dexpiVersion": "1.4",
            "fileFormat": "proteusXml",
            "originatingSystem": "Hand-written synthetic fixture",
            "originatingSystemVendor": "dexpi-kg-analyser tests",
            "originatingSystemVersion": "1.0",
            "schemaVersion": "4.2",
            "applicationVersion": "1.4",
        },
    )


def test_cq22_findings_for() -> None:
    """Partial: findings are not in the graph; this is the join on location.iri."""
    graph = plant()
    valve = by_name(graph, "GlobeValve-1")
    findings = [
        {"ruleId": "DEXPI-CONF-001", "severity": "minor", "location": {"file": "x", "iri": valve}},
        {"ruleId": "NAME-ID-019", "severity": "minor", "location": {"file": "x"}},
    ]
    assert q.cq22_findings_for(graph, findings, valve) == (("DEXPI-CONF-001", "minor"),)
    assert q.cq22_findings_for(graph, findings, "https://example.org/none") == ()


def test_cq23_naming_violations() -> None:
    assert q.cq23_naming_violations(load_schema()) == ()


def test_cq24_changed_iris() -> None:
    graph = plant()
    assert q.cq24_changed_iris(graph, graph_of(COMPLETE_14)) == ()
    rekeyed = read_file(
        COMPLETE_14,
        ReaderContext(
            document_key="renamed.xml", source_file="synthetic/dexpi-1.4/complete-plant.xml"
        ),
    )
    assert rekeyed.model is not None
    other = build_graph(rekeyed.model, TEST_BUILD).graph
    assert len(q.cq24_changed_iris(graph, other)) == graph.number_of_nodes()


def test_cq25_associations_without_inverse() -> None:
    """Partial: the seven typed association relationship types only."""
    assert q.cq25_associations_without_inverse(plant()) == ()
    one_sided = edited("id:GlobeValve-1", associations=())
    found = q.cq25_associations_without_inverse(one_sided)
    assert [(one_sided.edge(e).type, side) for e, side in found] == [("REFERS_TO", "forward")]


def test_cq26_bad_node_references() -> None:
    assert q.cq26_bad_node_references(plant()) == ()
    model = model_of(COMPLETE_14)
    segment = model.entity(ElementKey("id:PipingNetworkSegment-1"))
    connection = segment.connection  # type: ignore[union-attr]
    wrong = replace(
        connection,
        source_node=replace(connection.source_node, target=ElementKey("id:P-101-N2-PipingNode")),
    )
    graph = edited("id:PipingNetworkSegment-1", connection=wrong)
    assert [reason for _, reason in q.cq26_bad_node_references(graph)] == ["notOwned"]
    odd = edited("id:V-101-N2-PipingNode", node_type="signal")
    assert [reason for _, reason in q.cq26_bad_node_references(odd)] == ["notProcess"]


def test_cq27_inferred_edges() -> None:
    """None in schema 0.2.0; the builder test adds a test-only inferred type."""
    assert q.cq27_inferred_edges(plant()) == ()


def test_every_competency_question_has_a_test() -> None:
    """FR-KG-010 meta-test: the CQ list of the requirements against the tests in this module."""
    requirements = (ROOT / "docs" / "requirements.md").read_text(encoding="utf-8")
    listed = set(re.findall(r"^\| (CQ-\d\d) \|", requirements, flags=re.MULTILINE))
    module = sys.modules[__name__]
    tested = {
        f"CQ-{match.group(1)}"
        for name in dir(module)
        if (match := re.match(r"test_cq(\d\d)_", name))
    }
    assert len(listed) == 27
    assert listed == tested
