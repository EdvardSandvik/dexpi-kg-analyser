"""Instance identifiers (decision record 0005; FR-KG-002, FR-KG-003, FR-KG-008)."""

from __future__ import annotations

import base64
import hashlib
import re

import pytest
from kg_helpers import ALL_FIXTURES_FOR_IRIS, COMPLETE_14, graph_of

from dexpi_kg.kg import edge_iri, is_minted_iri, node_iri, run_record_iri
from dexpi_kg.schema import load_schema

BASE = "https://w3id.org/dexpi-kg/"
VERSION_SEGMENT = re.compile(r"^v\d+(\.\d+)*$", re.IGNORECASE)
EXTENSION = re.compile(r"\.(xml|ttl|rdf|json|graphml|csv)$", re.IGNORECASE)


def iri_segment_problems(iri: str) -> list[str]:
    """The FR-KG-003 check on one IRI."""
    if not iri.startswith(BASE):
        return [f"{iri} is outside the namespace"]
    problems = []
    for segment in iri[len(BASE) :].split("/"):
        if VERSION_SEGMENT.match(segment):
            problems.append(f"{iri}: version segment {segment}")
        if EXTENSION.search(segment):
            problems.append(f"{iri}: file extension in {segment}")
    return problems


def test_node_iri_follows_the_derivation() -> None:
    expected = hashlib.sha256(b"dexpi-kg-id-1\x1fnode\x1fa.xml\x1fid:N1").digest()
    local = base64.b32encode(expected).decode()[:26].lower()
    assert node_iri(BASE, "a.xml", "id:N1") == f"{BASE}id/n{local}"
    assert is_minted_iri(node_iri(BASE, "a.xml", "id:N1"), BASE)


def test_edge_iris() -> None:
    forward = edge_iri(BASE, "a.xml", "HAS_NOZZLE", "id:E", "id:N")
    assert forward != edge_iri(BASE, "a.xml", "HAS_NOZZLE", "id:N", "id:E")
    assert edge_iri(BASE, "a.xml", "CONNECTED_TO", "id:A", "id:B", directed=False) == edge_iri(
        BASE, "a.xml", "CONNECTED_TO", "id:B", "id:A", directed=False
    )
    plain = edge_iri(BASE, "a.xml", "ASSOCIATED_WITH", "id:A", "id:B")
    assert plain != edge_iri(
        BASE, "a.xml", "ASSOCIATED_WITH", "id:A", "id:B", discriminator="id:A/Association[1]"
    )
    assert forward.rsplit("/", 1)[1].startswith("e")
    assert is_minted_iri(forward, BASE)


def test_run_records_are_order_independent() -> None:
    assert run_record_iri(BASE, "dataset", ["b.xml", "a.xml"]) == run_record_iri(
        BASE, "dataset", ["a.xml", "b.xml"]
    )
    assert run_record_iri(BASE, "dataset", ["a.xml"]) != run_record_iri(BASE, "build", ["a.xml"])


@pytest.mark.parametrize(
    ("iri", "minted"),
    [
        (f"{BASE}id/n" + "a" * 26, True),
        (f"{BASE}id/x" + "a" * 26, False),
        (f"{BASE}id/n" + "a" * 25, False),
        (f"{BASE}id/n" + "A" * 26, False),
        ("https://example.org/id/n" + "a" * 26, False),
    ],
)
def test_minted_iri_form(iri: str, minted: bool) -> None:
    assert is_minted_iri(iri, BASE) is minted


def test_segment_checker_itself() -> None:
    """FR-KG-003: the checker rejects version and extension segments, not hash look-alikes."""
    assert iri_segment_problems(f"{BASE}id/na3v9f" + "a" * 20) == []
    assert iri_segment_problems(f"{BASE}v1/id/n") != []
    assert iri_segment_problems(f"{BASE}id/V2.1") != []
    assert iri_segment_problems(f"{BASE}id/plant.XML") != []
    assert iri_segment_problems("https://example.org/x") != []


@pytest.mark.parametrize("path", ALL_FIXTURES_FOR_IRIS, ids=lambda p: p.name)
def test_every_iri_passes_the_policy(path: object) -> None:
    """FR-KG-003 on every node and edge IRI of the fixtures."""
    graph = graph_of(path)  # type: ignore[arg-type]
    assert load_schema().info.base_namespace == BASE
    iris = (*graph.nodes(), *(e.iri for e in graph.edges()))
    for iri in iris:
        assert iri_segment_problems(iri) == []
        assert is_minted_iri(iri, BASE)


def test_ids_and_tags_are_properties_not_identity() -> None:
    """FR-KG-003: the source ID is a property and never part of the IRI."""
    graph = graph_of(COMPLETE_14)
    for node in graph.nodes():
        element_id = graph.provenance(node).get("sourceElementId")
        if element_id is not None:
            assert str(element_id) not in node


def test_tag_change_keeps_iris_and_id_change_changes_one() -> None:
    """FR-KG-003: a tag edit keeps every IRI; an ID edit changes one node and its edges."""
    from dataclasses import replace

    from kg_helpers import TEST_BUILD, model_of

    from dexpi_kg.kg import build_graph
    from dexpi_kg.model import ElementKey

    model = model_of(COMPLETE_14)
    original = build_graph(model, TEST_BUILD).graph

    retagged = replace(
        model,
        entities=tuple(
            replace(e, tag_name="V-999") if e.key == ElementKey("id:Vessel-1") else e
            for e in model.entities
        ),
    )
    graph = build_graph(retagged, TEST_BUILD).graph
    assert graph.nodes() == original.nodes()
    assert [e.iri for e in graph.edges()] == [e.iri for e in original.edges()]

    old, new = ElementKey("id:MetaData-1"), ElementKey("id:MetaData-2")
    renamed = replace(
        model,
        dexpi_model=replace(model.dexpi_model, metadata=(new,)),
        entities=tuple(replace(e, key=new) if e.key == old else e for e in model.entities),
    )
    changed = build_graph(renamed, TEST_BUILD).graph
    assert len(set(changed.nodes()) ^ set(original.nodes())) == 2
    changed_edges = {e.iri for e in changed.edges()} ^ {e.iri for e in original.edges()}
    assert len(changed_edges) == 2  # the one HAS_METADATA edge, old and new
