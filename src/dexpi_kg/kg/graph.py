"""The knowledge graph: an immutable wrapper around a NetworkX multigraph (decision record 0004).

Nodes are keyed by node IRI and edges by edge IRI. Each node stores its ``label`` (one schema
class), its ``properties`` and its provenance records; each edge stores its ``type``, its
``properties`` (``origin`` and the type's own properties) and its provenance records. The builder
is the only writer; afterwards the graph is frozen, and rules, exporters and the visualisation use
only the read API below. NetworkX stays an implementation detail:
:meth:`KnowledgeGraph.projection` is the one place that hands out a NetworkX view, as decision
record 0004 allows.

Every iteration is in IRI order, so that nothing depends on insertion or hash order (architecture
section 5).
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

import networkx as nx

from dexpi_kg.model.provenance import BuildInfo, DocumentProvenance, ElementProvenance
from dexpi_kg.schema.types import Schema

PropertyValue = str | int | bool
"""A property value: strings (also IRIs, JSON text and timestamps), integers and booleans."""


@dataclass(frozen=True, slots=True)
class Edge:
    """One edge: its IRI, relationship type and endpoints (stored orientation)."""

    iri: str
    type: str
    source: str
    target: str


@dataclass(frozen=True, slots=True, kw_only=True)
class NodeRecord:
    """A node of a :class:`GraphView`: properties and provenance as sorted name-value pairs."""

    iri: str
    label: str
    properties: tuple[tuple[str, PropertyValue], ...]
    provenance: tuple[tuple[str, PropertyValue], ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class EdgeRecord:
    """An edge of a :class:`GraphView`."""

    iri: str
    type: str
    source: str
    target: str
    directed: bool
    properties: tuple[tuple[str, PropertyValue], ...]
    provenance: tuple[tuple[str, PropertyValue], ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class GraphView:
    """A sorted, read-only snapshot of a knowledge graph for exporters and the visualisation.

    Nodes and edges are sorted by IRI, and properties and provenance by name. ``documents`` lists
    the source documents in document-key order.
    """

    schema_version: str
    build_info: BuildInfo
    documents: tuple[DocumentProvenance, ...]
    nodes: tuple[NodeRecord, ...]
    edges: tuple[EdgeRecord, ...]

    def to_json_data(self) -> dict[str, object]:
        """Plain JSON data with camel-case keys."""
        return {
            "schemaVersion": self.schema_version,
            "nodes": [
                {
                    "iri": n.iri,
                    "label": n.label,
                    "properties": dict(n.properties),
                    "provenance": dict(n.provenance),
                }
                for n in self.nodes
            ],
            "edges": [
                {
                    "iri": e.iri,
                    "type": e.type,
                    "source": e.source,
                    "target": e.target,
                    "directed": e.directed,
                    "properties": dict(e.properties),
                    "provenance": dict(e.provenance),
                }
                for e in self.edges
            ],
        }

    def stable_hash(self) -> str:
        """SHA-256 (hexadecimal) of the canonical JSON of :meth:`to_json_data`."""
        text = json.dumps(
            self.to_json_data(), sort_keys=True, separators=(",", ":"), ensure_ascii=False
        )
        return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass(frozen=True, slots=True)
class Utilisation:
    """How many schema terms of one kind have at least one instance (``used``) of ``defined``."""

    used: int
    defined: int


@dataclass(frozen=True, slots=True, kw_only=True)
class GraphStatistics:
    """Graph statistics (FR-KG-009) and schema utilisation.

    The utilisation numbers (concrete classes with an instance of their own, and relationship types
    used, over those defined) are a report statistic. The class number is not the ratio of the rule
    KG-STRUCT-007, which counts an abstract class as instantiated through a subclass and leaves
    excluded classes out (see the notes of KG-STRUCT-007).

    ``component_sizes`` are the sizes of the connected components of the ``processTopology``
    projection, largest first; ``degree_histogram`` maps a degree (over all relationship types,
    parallel edges counted) to the number of nodes with it.
    """

    node_count: int
    edge_count: int
    nodes_per_label: Mapping[str, int]
    edges_per_type: Mapping[str, int]
    component_sizes: tuple[int, ...]
    max_degree: int
    isolated_nodes: int
    degree_histogram: Mapping[int, int]
    class_utilisation: Utilisation
    relationship_utilisation: Utilisation

    def to_json_data(self) -> dict[str, object]:
        """Plain JSON data with camel-case keys and sorted maps."""
        return {
            "nodeCount": self.node_count,
            "edgeCount": self.edge_count,
            "nodesPerLabel": dict(self.nodes_per_label),
            "edgesPerType": dict(self.edges_per_type),
            "componentCount": len(self.component_sizes),
            "componentSizes": list(self.component_sizes),
            "maxDegree": self.max_degree,
            "isolatedNodes": self.isolated_nodes,
            "degreeHistogram": {str(k): v for k, v in self.degree_histogram.items()},
            "classUtilisation": {
                "used": self.class_utilisation.used,
                "defined": self.class_utilisation.defined,
            },
            "relationshipUtilisation": {
                "used": self.relationship_utilisation.used,
                "defined": self.relationship_utilisation.defined,
            },
        }


def _sorted_map(counter: Mapping[Any, int]) -> Mapping[Any, int]:
    return MappingProxyType(dict(sorted(counter.items())))


@dataclass(frozen=True, slots=True, kw_only=True)
class _Stored:
    """What the graph stores per node or edge."""

    kind: str  # label of a node, type of an edge
    properties: Mapping[str, PropertyValue]
    element: ElementProvenance
    document: DocumentProvenance
    document_iri: str


@dataclass(frozen=True, slots=True)
class SourceIndex:
    """Node IRIs by source element identifier and by source XPath (see ``source_index``)."""

    by_element_id: Mapping[str, tuple[str, ...]]
    by_xpath: Mapping[str, tuple[str, ...]]
    #: The ``DexpiModel`` nodes (normally one); the target of findings about ``PlantInformation``.
    model_nodes: tuple[str, ...] = ()


class KnowledgeGraph:
    """An immutable knowledge graph of one or more source documents."""

    def __init__(
        self,
        *,
        schema: Schema,
        build_info: BuildInfo,
        documents: tuple[DocumentProvenance, ...],
        graph: nx.MultiDiGraph[Any],
        edge_index: Mapping[str, tuple[str, str]],
    ) -> None:
        self._schema = schema
        self._build_info = build_info
        self._documents = tuple(sorted(documents, key=lambda d: d.document_key))
        self._graph = nx.freeze(graph)
        self._edge_index = MappingProxyType(dict(edge_index))
        self._projection_nodes: dict[str, frozenset[str]] = {}
        # The graph never changes: the sorted listings are worked out once, as many rules read them.
        self._sorted_nodes: tuple[str, ...] | None = None
        self._sorted_edges: tuple[Edge, ...] | None = None
        self._source_index: SourceIndex | None = None

    # ------------------------------------------------------------------------------ metadata

    @property
    def schema(self) -> Schema:
        """The schema the graph conforms to."""
        return self._schema

    @property
    def build_info(self) -> BuildInfo:
        """The run-level provenance (decision record 0007, section 3)."""
        return self._build_info

    @property
    def documents(self) -> tuple[DocumentProvenance, ...]:
        """The source documents, in document-key order."""
        return self._documents

    def number_of_nodes(self) -> int:
        """The number of nodes."""
        return int(self._graph.number_of_nodes())

    def number_of_edges(self) -> int:
        """The number of edges."""
        return len(self._edge_index)

    def __contains__(self, iri: object) -> bool:
        return iri in self._graph or iri in self._edge_index

    # ------------------------------------------------------------------------------- reading

    def _node(self, iri: str) -> _Stored:
        stored: _Stored = self._graph.nodes[iri]["data"]
        return stored

    def _edge_data(self, iri: str) -> _Stored:
        source, target = self._edge_index[iri]
        stored: _Stored = self._graph.edges[source, target, iri]["data"]
        return stored

    def nodes(self, label: str | None = None) -> tuple[str, ...]:
        """Node IRIs in IRI order, optionally of one class and its subclasses."""
        if label is None:
            if self._sorted_nodes is None:
                self._sorted_nodes = tuple(sorted(self._graph.nodes))
            return self._sorted_nodes
        return tuple(
            sorted(n for n in self._graph.nodes if self._schema.is_a(self._node(n).kind, label))
        )

    def source_index(self) -> SourceIndex:
        """The nodes by the source element identifier and by the source XPath (built once).

        Used by the rule engine to attach a finding to the node of the element it concerns
        (decision record 0011, section 9). Only nodes are listed; each value is the sorted tuple of
        the IRIs of all nodes with that identifier or XPath.
        """
        if self._source_index is None:
            by_id: dict[str, list[str]] = {}
            by_xpath: dict[str, list[str]] = {}
            models: list[str] = []
            for iri in self.nodes():
                stored = self._graph.nodes[iri].get("data")
                if stored is None:  # a node that only an edge named (a dangling edge target)
                    continue
                element = stored.element
                if stored.kind == "DexpiModel":
                    models.append(iri)
                if element.element_id is not None:
                    by_id.setdefault(element.element_id, []).append(iri)
                by_xpath.setdefault(element.xpath, []).append(iri)
            self._source_index = SourceIndex(
                by_element_id={k: tuple(v) for k, v in by_id.items()},
                by_xpath={k: tuple(v) for k, v in by_xpath.items()},
                model_nodes=tuple(models),
            )
        return self._source_index

    def label(self, iri: str) -> str:
        """The class of a node."""
        return self._node(iri).kind

    def edge(self, iri: str) -> Edge:
        """The edge with an IRI."""
        source, target = self._edge_index[iri]
        return Edge(iri, self._edge_data(iri).kind, source, target)

    def edges(self, type: str | None = None) -> tuple[Edge, ...]:
        """Edges in IRI order, optionally of one relationship type."""
        if self._sorted_edges is None:
            self._sorted_edges = tuple(self.edge(iri) for iri in sorted(self._edge_index))
        if type is None:
            return self._sorted_edges
        return tuple(e for e in self._sorted_edges if e.type == type)

    def _incident(
        self, edges: Iterator[tuple[str, str, str]], type: str | None
    ) -> tuple[Edge, ...]:
        found = [self.edge(key) for _, _, key in edges]
        return tuple(
            sorted((e for e in found if type is None or e.type == type), key=lambda e: e.iri)
        )

    def out_edges(self, iri: str, type: str | None = None) -> tuple[Edge, ...]:
        """Edges stored with ``iri`` as source, in IRI order."""
        return self._incident(self._graph.out_edges(iri, keys=True), type)

    def in_edges(self, iri: str, type: str | None = None) -> tuple[Edge, ...]:
        """Edges stored with ``iri`` as target, in IRI order."""
        return self._incident(self._graph.in_edges(iri, keys=True), type)

    def incident_edges(self, iri: str, type: str | None = None) -> tuple[Edge, ...]:
        """All edges at a node, in either orientation (for undirected types), in IRI order."""
        both = {e.iri: e for e in (*self.out_edges(iri, type), *self.in_edges(iri, type))}
        return tuple(both[k] for k in sorted(both))

    def properties(self, iri: str) -> Mapping[str, PropertyValue]:
        """The properties of a node or an edge, provenance excluded, sorted by name."""
        stored = self._node(iri) if iri in self._graph else self._edge_data(iri)
        return stored.properties

    def provenance(self, iri: str) -> Mapping[str, PropertyValue]:
        """All provenance fields of a node or an edge (decision record 0007, section 3).

        Always present: ``sourceFile``, ``sourceXpath``, ``dexpiVersion``, ``analyserVersion``,
        ``sourceDocumentLink``. Present when known: ``sourceElementId``, ``sourceLine``,
        ``sourceElementType`` and, when timestamps are enabled, ``buildTimestamp``.
        """
        stored = self._node(iri) if iri in self._graph else self._edge_data(iri)
        element, document = stored.element, stored.document
        info = self._build_info
        # Built in name order, so that no sort is needed.
        result: dict[str, PropertyValue] = {"analyserVersion": info.analyser_version}
        if info.build_timestamp is not None:
            result["buildTimestamp"] = info.build_timestamp
        result["dexpiVersion"] = document.dexpi_version
        result["sourceDocumentLink"] = stored.document_iri
        if element.element_id is not None:
            result["sourceElementId"] = element.element_id
        if element.element_type is not None:
            result["sourceElementType"] = element.element_type
        result["sourceFile"] = document.source_file
        if element.line is not None:
            result["sourceLine"] = element.line
        result["sourceXpath"] = element.xpath
        return MappingProxyType(result)

    # ---------------------------------------------------------------------------- projections

    def projection(self, name: str) -> Any:
        """A NetworkX view of a schema projection (no copy).

        The view holds the projection's relationship types and the nodes incident to at least one of
        them. A directed projection is a ``MultiDiGraph`` view; an undirected one is a
        ``MultiGraph`` view that ignores the stored orientation.
        """
        projection = self._schema.get_projection(name)
        if projection is None:
            raise KeyError(f"unknown projection {name!r}")
        types = frozenset(projection.relationships)
        graph = self._graph
        if name not in self._projection_nodes:
            incident: set[str] = set()
            for source, target, data in graph.edges(data=True):
                if data["data"].kind in types:
                    incident.update((source, target))
            self._projection_nodes[name] = frozenset(incident)
        nodes = self._projection_nodes[name]
        view = nx.subgraph_view(
            graph,
            filter_node=lambda n: n in nodes,
            filter_edge=lambda u, v, k: graph.edges[u, v, k]["data"].kind in types,
        )
        return view if projection.directed else view.to_undirected(as_view=True)

    # ----------------------------------------------------------------------------- statistics

    def stats(self) -> GraphStatistics:
        """Counts, components of ``processTopology``, degrees and schema utilisation."""
        labels = Counter(self._node(n).kind for n in self._graph.nodes)
        types = Counter(self._edge_data(e).kind for e in self._edge_index)
        topology = self.projection("processTopology")
        sizes = tuple(sorted((len(c) for c in nx.connected_components(topology)), reverse=True))
        degrees = Counter(int(d) for _, d in self._graph.degree())
        concrete = {c.name for c in self._schema.concrete_classes()}
        return GraphStatistics(
            node_count=self.number_of_nodes(),
            edge_count=self.number_of_edges(),
            nodes_per_label=_sorted_map(labels),
            edges_per_type=_sorted_map(types),
            component_sizes=sizes,
            max_degree=max(degrees, default=0),
            isolated_nodes=degrees.get(0, 0),
            degree_histogram=_sorted_map(degrees),
            class_utilisation=Utilisation(len(concrete & set(labels)), len(concrete)),
            relationship_utilisation=Utilisation(len(types), len(self._schema.relationships)),
        )

    # ---------------------------------------------------------------------------------- view

    def view(self) -> GraphView:
        """A sorted snapshot for exporters (decision record 0004, section 6)."""
        directed = {r.name: r.directed for r in self._schema.relationships}
        nodes = tuple(
            NodeRecord(
                iri=iri,
                label=self.label(iri),
                properties=tuple(sorted(self.properties(iri).items())),
                provenance=tuple(self.provenance(iri).items()),
            )
            for iri in self.nodes()
        )
        edges = tuple(
            EdgeRecord(
                iri=e.iri,
                type=e.type,
                source=e.source,
                target=e.target,
                directed=directed[e.type],
                properties=tuple(sorted(self.properties(e.iri).items())),
                provenance=tuple(self.provenance(e.iri).items()),
            )
            for e in self.edges()
        )
        return GraphView(
            schema_version=self._schema.version,
            build_info=self._build_info,
            documents=self._documents,
            nodes=nodes,
            edges=edges,
        )


def make_payload(
    *,
    kind: str,
    properties: Mapping[str, PropertyValue],
    element: ElementProvenance,
    document: DocumentProvenance,
    document_iri: str,
) -> dict[str, _Stored]:
    """The NetworkX attribute dictionary of one node or edge (used by the builder)."""
    return {
        "data": _Stored(
            kind=kind,
            properties=MappingProxyType(dict(sorted(properties.items()))),
            element=element,
            document=document,
            document_iri=document_iri,
        )
    }
