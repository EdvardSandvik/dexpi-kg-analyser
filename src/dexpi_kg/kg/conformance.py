"""Schema conformance of nodes, edges and whole graphs (FR-KG-001, FR-KG-004, FR-KG-011).

The builder runs :func:`node_problems` and :func:`edge_problems` before it adds an element, and
refuses anything they report: an undefined label, type or property, a value of the wrong datatype,
or an endpoint outside the relationship's main domain or range. These are analyser faults
(architecture section 4). An enumeration value is **not** checked: a value outside the schema
enumeration comes from the input file and is kept as it is (amendment of 2026-10-08 to decision
record 0004); the rules report it.

:func:`graph_problems` checks a built graph as a whole, adding required properties, complete
provenance and the form of every minted IRI. The tests require it to be empty on every fixture.
"""

from __future__ import annotations

from collections.abc import Mapping

from dexpi_kg.kg.graph import KnowledgeGraph, PropertyValue
from dexpi_kg.kg.iri import is_minted_iri
from dexpi_kg.kg.schema_index import index_for
from dexpi_kg.schema.types import ALL_EDGES, ALL_NODES, PropertyDef, Schema

REQUIRED_PROVENANCE = (
    "sourceFile",
    "sourceXpath",
    "dexpiVersion",
    "analyserVersion",
    "sourceDocumentLink",
)


def accessor_properties(schema: Schema) -> frozenset[str]:
    """Provenance properties of every node and edge, served by ``KnowledgeGraph.provenance``.

    They are never stored as element properties (decision record 0007, section 3).
    """
    return frozenset(
        p.name
        for p in schema.properties
        if p.group == "provenance" and (ALL_NODES in p.applies_to or ALL_EDGES in p.applies_to)
    )


_ACCESSORS: dict[int, tuple[Schema, frozenset[str]]] = {}


def _accessor_for(schema: Schema) -> frozenset[str]:
    """``accessor_properties`` computed once per schema object."""
    cached = _ACCESSORS.get(id(schema))
    if cached is None or cached[0] is not schema:
        cached = _ACCESSORS[id(schema)] = (schema, accessor_properties(schema))
    return cached[1]


def _datatype_ok(prop: PropertyDef, value: PropertyValue) -> bool:
    if prop.datatype == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if prop.datatype == "boolean":
        return isinstance(value, bool)
    if prop.datatype == "decimal":
        return isinstance(value, int) and not isinstance(value, bool)
    return isinstance(value, str)


def _value_problems(
    allowed: Mapping[str, PropertyDef],
    properties: Mapping[str, PropertyValue],
    where: str,
    accessor: frozenset[str],
) -> list[str]:
    problems: list[str] = []
    for name, value in properties.items():
        prop = allowed.get(name)
        if prop is None:
            problems.append(f"{where}: property {name} is not defined for it")
        elif name in accessor:
            problems.append(f"{where}: provenance property {name} stored as a property")
        elif not _datatype_ok(prop, value):
            problems.append(f"{where}: {name} has a value of the wrong datatype {prop.datatype}")
    return problems


def node_problems(schema: Schema, label: str, properties: Mapping[str, PropertyValue]) -> list[str]:
    """Problems of one node before it is added: label, property names and datatypes."""
    index = index_for(schema)
    cls = index.get_class(label)
    if cls is None:
        return [f"node label {label} is not a schema class"]
    if cls.abstract:
        return [f"node label {label} is an abstract class"]
    return _value_problems(
        index.class_property_map(label), properties, f"{label} node", _accessor_for(schema)
    )


def edge_problems(
    schema: Schema,
    relationship_type: str,
    source_label: str,
    target_label: str,
    properties: Mapping[str, PropertyValue],
) -> list[str]:
    """Problems of one edge before it is added: type, main domain and range, properties."""
    index = index_for(schema)
    relationship = index.get_relationship(relationship_type)
    if relationship is None:
        return [f"edge type {relationship_type} is not a schema relationship"]
    problems: list[str] = []
    if not index.is_a(source_label, relationship.domain):
        problems.append(
            f"{relationship_type}: source {source_label} is not a {relationship.domain}"
        )
    if not index.is_a(target_label, relationship.range):
        problems.append(f"{relationship_type}: target {target_label} is not a {relationship.range}")
    problems.extend(
        _value_problems(
            index.relationship_property_map(relationship_type),
            properties,
            f"{relationship_type} edge",
            _accessor_for(schema),
        )
    )
    return problems


def graph_problems(graph: KnowledgeGraph) -> list[str]:
    """All conformance problems of a built graph (empty when it conforms)."""
    schema = graph.schema
    base = schema.info.base_namespace
    accessor = _accessor_for(schema)
    index = index_for(schema)
    problems: list[str] = []
    for iri in graph.nodes():
        label = graph.label(iri)
        properties = graph.properties(iri)
        problems.extend(f"{iri}: {p}" for p in node_problems(schema, label, properties))
        for prop in index.class_properties(label):
            if prop.required is True and prop.name not in accessor and prop.name not in properties:
                problems.append(f"{iri}: required property {prop.name} missing on {label}")
        problems.extend(_provenance_problems(graph, iri))
        if not is_minted_iri(iri, base) or not iri.rsplit("/", 1)[1].startswith("n"):
            problems.append(f"{iri}: not a minted node IRI")
    for edge in graph.edges():
        properties = graph.properties(edge.iri)
        problems.extend(
            f"{edge.iri}: {p}"
            for p in edge_problems(
                schema, edge.type, graph.label(edge.source), graph.label(edge.target), properties
            )
        )
        for prop in index.relationship_properties(edge.type):
            if prop.required is True and prop.name not in accessor and prop.name not in properties:
                problems.append(f"{edge.iri}: required property {prop.name} missing")
        problems.extend(_provenance_problems(graph, edge.iri))
        if not is_minted_iri(edge.iri, base) or not edge.iri.rsplit("/", 1)[1].startswith("e"):
            problems.append(f"{edge.iri}: not a minted edge IRI")
    return problems


def _provenance_problems(graph: KnowledgeGraph, iri: str) -> list[str]:
    provenance = graph.provenance(iri)
    missing = [name for name in REQUIRED_PROVENANCE if name not in provenance]
    if graph.build_info.build_timestamp is not None and "buildTimestamp" not in provenance:
        missing.append("buildTimestamp")
    return [f"{iri}: provenance field {name} missing" for name in missing]
