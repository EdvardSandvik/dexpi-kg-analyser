"""The DEXPI XML reader and the graph builder stay linear in the size of a segment.

A synthetic plant has one piping network segment with ``n`` valves joined by ``n - 1`` pipes,
listed in the reverse of the chain order, and a piping network system with ``n`` references.
The mapper is timed on a large ``n`` with a generous bound (a walk that searches the connection
list at every step needs minutes there); the builder is checked by counting its model look-ups.
"""

from __future__ import annotations

import time

import pytest
from lxml import etree

from dexpi_kg.kg.builder import build_graph, make_build_info
from dexpi_kg.model import ReaderContext
from dexpi_kg.model.canonical import CanonicalModel
from dexpi_kg.model.entities import PipingNetworkSegment
from dexpi_kg.model.provenance import DocumentProvenance
from dexpi_kg.model.references import ResolvedReference
from dexpi_kg.readers.dexpi_xml.classes import load_class_model
from dexpi_kg.readers.dexpi_xml.mapper import DexpiXmlMapper

HEADER = (
    '<Model name="scaled" uri="http://example.org/scaled">'
    '<Import prefix="Core" source="https://data.dexpi.org/models/2.0.1/Core.xml"/>'
    '<Import prefix="Plant" source="https://data.dexpi.org/models/2.0.1/Plant.xml"/>'
    '<Object type="Core/EngineeringModel"><Components property="ConceptualModel">'
    '<Object id="PlantModel1" type="Plant/PlantModel"><Components property="PipingNetworkSystems">'
    '<Object id="System1" type="Plant/Piping.PipingNetworkSystem">'
)
FOOTER = "</Object></Components></Object></Components></Object></Model>"


def scaled_plant(n: int) -> etree._Element:
    """One segment: valves V0..V(n-1) and pipes P1..P(n-1), Pk from V(k-1) to Vk."""
    pipes = "".join(
        f'<Object id="P{k}" type="Plant/Piping.Pipe">'
        f'<References objects="#V{k - 1}" property="SourceItem"/>'
        f'<References objects="#V{k}" property="TargetItem"/></Object>'
        for k in range(n - 1, 0, -1)
    )
    valves = "".join(f'<Object id="V{k}" type="Plant/Piping.GlobeValve"/>' for k in range(n))
    system_references = "".join(
        f'<References objects="#V{k} #V{k}" property="Reference{k}"/>' for k in range(n)
    )
    text = (
        HEADER
        + '<Components property="Segments">'
        + '<Object id="Segment1" type="Plant/Piping.PipingNetworkSegment">'
        + f'<Components property="Connections">{pipes}</Components>'
        + f'<Components property="Items">{valves}</Components>'
        + '<References objects="#V0" property="SourceItem"/>'
        + "</Object></Components>"
        + system_references
        + FOOTER
    )
    return etree.fromstring(text.encode("utf-8"))


def mapped(n: int) -> CanonicalModel:
    document = DocumentProvenance(
        source_file="scaled.xml",
        document_key="scaled.xml",
        sha256="0" * 64,
        dexpi_version="2.0",
        file_format="dexpiXml",
    )
    context = ReaderContext(document_key="scaled.xml", source_file="scaled.xml")
    outcome = DexpiXmlMapper(load_class_model(), document, context, release="2.0.1").run(
        scaled_plant(n)
    )
    assert outcome.model is not None
    return outcome.model


def check_chain(model: CanonicalModel, n: int) -> PipingNetworkSegment:
    (segment,) = model.of_type(PipingNetworkSegment)
    expected = ["id:V0"]
    for k in range(1, n):
        expected += [f"id:P{k}", f"id:V{k}"]
    assert [key.value for key in segment.chain] == expected
    assert segment.connection is not None
    target = segment.connection.target_item
    assert target is None  # the last pipe ends at an own valve: no outer end to fill
    source = segment.connection.source_item
    assert isinstance(source, ResolvedReference)
    assert source.target.value == "id:V0"
    return segment


def test_small_segment_is_ordered() -> None:
    check_chain(mapped(5), 5)


def test_segment_ordering_and_references_are_linear() -> None:
    """20 000 valves map within a bound that a search per step (about 2 * 10^8 comparisons for
    the walk, as many for the membership tests of the chain) cannot meet."""
    n = 20_000
    started = time.perf_counter()
    model = mapped(n)
    elapsed = time.perf_counter() - started
    check_chain(model, n)
    assert elapsed < 20.0, f"mapping took {elapsed:.1f} s"


def test_chain_numbering_is_linear(monkeypatch: pytest.MonkeyPatch) -> None:
    """The builder numbers the items and pipes of a chain with a constant number of model
    look-ups per member (a search per member needs n^2)."""
    n = 1_500
    model = mapped(n)
    calls = 0
    original = CanonicalModel.get

    def counting(self: CanonicalModel, key: object) -> object:
        nonlocal calls
        calls += 1
        return original(self, key)  # type: ignore[arg-type]

    monkeypatch.setattr(CanonicalModel, "get", counting)
    graph = build_graph(model, make_build_info(build_timestamp=None)).graph
    chain_length = 2 * n - 1
    assert calls < 20 * chain_length, calls
    orders = sorted(
        graph.properties(edge.iri)["order"]  # type: ignore[arg-type]
        for edge in graph.edges("HAS_PIPE")
    )
    assert orders == list(range(1, n))
