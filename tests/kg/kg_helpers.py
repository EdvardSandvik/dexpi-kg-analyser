"""Shared helpers of the knowledge graph tests (a plain module, imported by name)."""

from __future__ import annotations

import functools
from pathlib import Path

from dexpi_kg.kg import BuildResult, KnowledgeGraph, build_graph
from dexpi_kg.model import BuildInfo, CanonicalModel, ReadResult
from dexpi_kg.readers import default_context, read_file
from dexpi_kg.schema import load_schema

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
PUBLIC = sorted((FIXTURES / "public" / "dexpi-1.3").glob("*.xml"))
SYNTHETIC = sorted((FIXTURES / "synthetic").rglob("*.xml"))
COMPLETE_14 = FIXTURES / "synthetic" / "dexpi-1.4" / "complete-plant.xml"
COMPLETE_13 = FIXTURES / "synthetic" / "dexpi-1.3" / "complete-plant.xml"
BROKEN = FIXTURES / "broken"

#: A fixed build record, so that golden hashes do not change with the package version.
TEST_BUILD = BuildInfo(
    analyser_version="0.0.0-test",
    schema_version=load_schema().version,
    config_hash="",
    build_timestamp=None,
)


def relative(path: Path) -> str:
    return path.relative_to(FIXTURES).as_posix()


@functools.cache
def read(path: Path) -> ReadResult:
    return read_file(path, default_context(path, FIXTURES))


def model_of(path: Path) -> CanonicalModel:
    model = read(path).model
    assert model is not None, path
    return model


@functools.cache
def built(path: Path) -> BuildResult:
    return build_graph(model_of(path), TEST_BUILD)


def graph_of(path: Path) -> KnowledgeGraph:
    return built(path).graph


def by_name(graph: KnowledgeGraph, name: str) -> str:
    """The one node whose display name or source element ID is ``name``."""
    found = [
        n
        for n in graph.nodes()
        if graph.properties(n)["displayName"] == name
        or graph.provenance(n).get("sourceElementId") == name
    ]
    assert len(found) == 1, (name, found)
    return found[0]


def element_ids(graph: KnowledgeGraph, iris: tuple[str, ...]) -> list[str]:
    """Source element IDs (else display names) of nodes, sorted, for readable assertions."""
    names = []
    for iri in iris:
        provenance = graph.provenance(iri)
        names.append(str(provenance.get("sourceElementId", graph.properties(iri)["displayName"])))
    return sorted(names)


ALL_FIXTURES_FOR_IRIS = [*PUBLIC, *SYNTHETIC]
