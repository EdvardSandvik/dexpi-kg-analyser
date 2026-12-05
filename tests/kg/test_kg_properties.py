"""Property tests of the knowledge graph builder (NFR-TEST-002).

Hypothesis generates small Proteus files with the benchmark generator (`scripts/gen_bench_plant.py`,
random size and seed) and damages some of them in ways that real files are damaged: an association
or a connection is deleted, or points at an identifier that does not exist. The builder must then
still hold these invariants:

- determinism: building twice, and building a copy whose top-level items are in another order,
  gives the same nodes and edges and the same exports;
- no dangling edges: both ends of every edge are nodes of the graph;
- every node is typed: its label is a concrete class of the knowledge graph schema, and every edge
  type is a relationship of the schema;
- full provenance (FR-KG-004): every node and edge carries the required provenance fields;
- every edge has an origin, ``declared`` or ``inferred`` (FR-KG-011);
- the graph conforms to the schema as a whole (``graph_problems``), and the builder reports no
  ``internal-error`` finding.

The run is bounded: 40 examples per property (``MAX_EXAMPLES``), each of at most 140 plant items.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from lxml import etree

from dexpi_kg.export import GRAPH_EXPORTERS, ExportOptions
from dexpi_kg.kg import KnowledgeGraph, build_graph
from dexpi_kg.kg.conformance import REQUIRED_PROVENANCE, graph_problems
from dexpi_kg.model import BuildInfo
from dexpi_kg.readers import default_context, read_file
from dexpi_kg.schema import load_schema

MAX_EXAMPLES = 40
SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "gen_bench_plant.py"
SCHEMA = load_schema()
BUILD = BuildInfo(
    analyser_version="0.0.0-test",
    schema_version=SCHEMA.version,
    config_hash="",
    build_timestamp=None,
)
PROPERTY_SETTINGS = settings(
    max_examples=MAX_EXAMPLES,
    deadline=None,
    suppress_health_check=[HealthCheck.function_scoped_fixture, HealthCheck.too_slow],
)


def _load_generator() -> object:
    spec = importlib.util.spec_from_file_location("gen_bench_plant_for_properties", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["gen_bench_plant_for_properties"] = module
    spec.loader.exec_module(module)
    return module


generator = _load_generator()


def plant_text(elements: int, seed: int) -> str:
    return "".join(generator.generate_text(elements, seed))  # type: ignore[attr-defined]


@st.composite
def damaged_plants(draw: st.DrawFn) -> str:
    """A generated plant with some associations and connections deleted or redirected."""
    elements = draw(st.integers(min_value=1, max_value=140))
    seed = draw(st.integers(min_value=0, max_value=10_000))
    lines = plant_text(elements, seed).splitlines()
    fragile = [
        i for i, line in enumerate(lines) if "<Association " in line or "<Connection " in line
    ]
    if fragile:
        picks = draw(st.lists(st.sampled_from(fragile), max_size=6, unique=True))
        for index in picks:
            if draw(st.booleans()):
                lines[index] = ""
            else:
                lines[index] = (
                    lines[index]
                    .replace('ItemID="', 'ItemID="Missing-')
                    .replace('ToID="', 'ToID="Missing-')
                )
    return "\n".join(lines) + "\n"


def reordered(text: str, order: list[int]) -> str:
    """The same file with the top-level items after ``PlantInformation`` in another order."""
    root = etree.fromstring(text.encode("utf-8"), etree.XMLParser(remove_comments=True))
    head = [child for child in root if child.tag == "PlantInformation"]
    body = [child for child in root if child.tag != "PlantInformation"]
    keyed = sorted(range(len(body)), key=lambda i: order[i % len(order)] * 1000 + i)
    for child in list(root):
        root.remove(child)
    for child in head:
        root.append(child)
    for i in keyed:
        root.append(body[i])
    return etree.tostring(root, encoding="unicode")


def build(tmp_path: Path, text: str, name: str = "plant.xml") -> KnowledgeGraph:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8", newline="\n")
    result = read_file(path, default_context(path, tmp_path))
    assert result.model is not None
    built = build_graph(result.model, BUILD)
    assert [f.rule_id for f in built.findings] == []
    return built.graph


def identity(
    graph: KnowledgeGraph,
) -> tuple[frozenset[tuple[str, ...]], frozenset[tuple[str, ...]]]:
    """Nodes as ``(IRI, label)`` and edges as ``(IRI, type, source, target)``."""
    nodes = frozenset((iri, graph.label(iri)) for iri in graph.nodes())
    edges = frozenset((e.iri, e.type, e.source, e.target) for e in graph.edges())
    return nodes, edges


def exports(graph: KnowledgeGraph, folder: Path) -> dict[str, str]:
    view = graph.view()
    options = ExportOptions(include_timestamp=False)
    for _name, write in GRAPH_EXPORTERS:
        write(view, SCHEMA, folder, options)
    return {
        p.relative_to(folder).as_posix(): p.read_text(encoding="utf-8")
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


@PROPERTY_SETTINGS
@given(text=damaged_plants())
def test_building_twice_gives_the_same_graph_and_exports(
    text: str, tmp_path_factory: pytest.TempPathFactory
) -> None:
    first_dir, second_dir = tmp_path_factory.mktemp("first"), tmp_path_factory.mktemp("second")
    first, second = build(first_dir, text), build(second_dir, text)
    assert identity(first) == identity(second)
    assert first.view().stable_hash() == second.view().stable_hash()
    assert exports(first, first_dir / "out") == exports(second, second_dir / "out")


@PROPERTY_SETTINGS
@given(
    elements=st.integers(min_value=1, max_value=140),
    seed=st.integers(min_value=0, max_value=10_000),
    order=st.lists(st.integers(min_value=0, max_value=50), min_size=1, max_size=8),
)
def test_the_order_of_top_level_items_does_not_change_nodes_or_edges(
    elements: int, seed: int, order: list[int], tmp_path_factory: pytest.TempPathFactory
) -> None:
    text = plant_text(elements, seed)
    straight = build(tmp_path_factory.mktemp("straight"), text)
    shuffled = build(tmp_path_factory.mktemp("shuffled"), reordered(text, order))
    assert identity(straight) == identity(shuffled)


@PROPERTY_SETTINGS
@given(text=damaged_plants())
def test_every_edge_has_both_ends_and_everything_is_typed(
    text: str, tmp_path_factory: pytest.TempPathFactory
) -> None:
    graph = build(tmp_path_factory.mktemp("typed"), text)
    nodes = set(graph.nodes())
    for edge in graph.edges():
        assert edge.source in nodes, edge
        assert edge.target in nodes, edge
        assert SCHEMA.get_relationship(edge.type) is not None, edge
    for iri in nodes:
        definition = SCHEMA.get_class(graph.label(iri))
        assert definition is not None, iri
        assert not definition.abstract, iri
    assert graph_problems(graph) == []


@PROPERTY_SETTINGS
@given(text=damaged_plants())
def test_every_node_and_edge_has_provenance_and_every_edge_an_origin(
    text: str, tmp_path_factory: pytest.TempPathFactory
) -> None:
    graph = build(tmp_path_factory.mktemp("provenance"), text)
    for iri in graph.nodes():
        provenance = graph.provenance(iri)
        assert all(name in provenance for name in REQUIRED_PROVENANCE), iri
    for edge in graph.edges():
        provenance = graph.provenance(edge.iri)
        assert all(name in provenance for name in REQUIRED_PROVENANCE), edge
        assert graph.properties(edge.iri).get("origin") in {"declared", "inferred"}, edge
