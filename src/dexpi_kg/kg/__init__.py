"""The knowledge graph: builder, identifiers, the read-only wrapper and its checks.

Decision records 0004 (data model), 0005 (identifiers) and 0007 (provenance). ``build_graph``
turns a canonical model into a :class:`KnowledgeGraph`; ``KnowledgeGraph.view()`` gives the sorted
``GraphView`` that exporters read.
"""

from dexpi_kg.kg.builder import (
    BuildResult,
    build_from_read_result,
    build_graph,
    combine,
    make_build_info,
)
from dexpi_kg.kg.conformance import edge_problems, graph_problems, node_problems
from dexpi_kg.kg.graph import (
    Edge,
    EdgeRecord,
    GraphStatistics,
    GraphView,
    KnowledgeGraph,
    NodeRecord,
    PropertyValue,
    Utilisation,
)
from dexpi_kg.kg.iri import edge_iri, is_minted_iri, node_iri, run_record_iri

__all__ = [
    "BuildResult",
    "Edge",
    "EdgeRecord",
    "GraphStatistics",
    "GraphView",
    "KnowledgeGraph",
    "NodeRecord",
    "PropertyValue",
    "Utilisation",
    "build_from_read_result",
    "build_graph",
    "combine",
    "edge_iri",
    "edge_problems",
    "graph_problems",
    "is_minted_iri",
    "make_build_info",
    "node_iri",
    "node_problems",
    "run_record_iri",
]
