"""Typed representation of ``kg_schema.yaml`` (the knowledge graph schema, FR-KG-001).

Every section of the file becomes a tuple of frozen records in file order; :class:`Schema` adds
lookups by name and the class-hierarchy queries that the builder and the rules need.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from typing import Literal

ALL_NODES = "allNodes"
ALL_EDGES = "allEdges"
Required = bool | Literal["when-enabled"]


@dataclass(frozen=True, slots=True, kw_only=True)
class SchemaInfo:
    """The ``schema`` header: identity, version and namespaces."""

    id: str
    title: str
    version: str
    status: str
    base_namespace: str
    term_namespace: str
    instance_namespace: str
    ontology_iri: str
    rdf_prefix: str
    label_language: str
    namespace_note: str | None = None
    adrs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class Conventions:
    """The naming rules (decision record 0006); the regular expressions are strings."""

    node_label: str
    relationship_type: str
    property: str
    rdf_class: str
    rdf_property: str
    label_text: str
    definition: str
    label_case: str | None = None
    acronyms: str | None = None
    case_insensitive_unique: bool = True
    reserved_prefix_inferred: str = "INFERRED_"
    relationship_to_rdf: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Datatype:
    """A property datatype with its XML Schema and Neo4j counterparts."""

    name: str
    xsd: str | None
    neo4j: str
    note: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Enumeration:
    """A closed list of property values."""

    name: str
    values: tuple[str, ...]
    note: str | None = None
    source: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class DexpiLink:
    """The DEXPI concept a class or relationship represents."""

    concept: str
    kind: str
    spec: tuple[str, ...] = ()
    serialisation: str | None = None
    note: str | None = None
    rdl_uri: str | None = None
    version_names: Mapping[str, str] = field(default_factory=dict, hash=False)
    attributes: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class InternalNote:
    """Why an analyser-internal term has no DEXPI counterpart."""

    reason: str


@dataclass(frozen=True, slots=True, kw_only=True)
class PropertyDef:
    """A property of nodes and/or edges."""

    name: str
    label: str
    definition: str
    datatype: str
    applies_to: tuple[str, ...]
    required: Required
    group: str
    enumeration: str | None = None
    dexpi_attribute: str | None = None
    rdf: str | None = None
    note: str | None = None
    format: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ClassDef:
    """A node class (label)."""

    name: str
    label: str
    definition: str
    abstract: bool
    parents: tuple[str, ...] = ()
    properties: tuple[str, ...] = ()
    identifier_property: str | None = None
    dexpi: DexpiLink | None = None
    internal: InternalNote | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Cardinality:
    """Maximum numbers of edges of one type per source (``max_out``) and per target (``max_in``)."""

    max_out: int | None = None
    max_in: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RelationshipDef:
    """A relationship (edge) type."""

    name: str
    rdf_name: str
    label: str
    definition: str
    domain: str
    range: str
    directed: bool
    basis: str
    domain_includes: tuple[str, ...] = ()
    range_includes: tuple[str, ...] = ()
    composition: bool = False
    cardinality: Cardinality = field(default_factory=Cardinality)
    properties: tuple[str, ...] = ()
    provenance_element: str | None = None
    projections: tuple[str, ...] = ()
    derivation: str | None = None
    dexpi: DexpiLink | None = None
    internal: InternalNote | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Hierarchy:
    """A hierarchy that must be acyclic, on the schema or on every built graph."""

    name: str
    label: str
    relation: str
    scope: str
    acyclic: bool
    max_parents: int | None = None
    note: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Projection:
    """A named subgraph over some relationship types."""

    name: str
    label: str
    relationships: tuple[str, ...]
    directed: bool
    use: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class OutOfScope:
    """Source elements that the readers skip and count instead of mapping (schema 0.2.0)."""

    name: str
    label: str
    elements: tuple[str, ...]
    reason: str
    source: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SchemaChange:
    """One entry of the schema's change list."""

    version: str
    date: str
    brief: str
    items: tuple[str, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class Schema:
    """The whole knowledge graph schema, in file order, with lookups by name."""

    info: SchemaInfo
    conventions: Conventions
    datatypes: tuple[Datatype, ...]
    enumerations: tuple[Enumeration, ...]
    properties: tuple[PropertyDef, ...]
    classes: tuple[ClassDef, ...]
    relationships: tuple[RelationshipDef, ...]
    hierarchies: tuple[Hierarchy, ...] = ()
    projections: tuple[Projection, ...] = ()
    out_of_scope: tuple[OutOfScope, ...] = ()
    changes: tuple[SchemaChange, ...] = ()

    @property
    def version(self) -> str:
        """The schema's semantic version."""
        return self.info.version

    def get_class(self, name: str) -> ClassDef | None:
        """The class named ``name``, or ``None``."""
        return next((c for c in self.classes if c.name == name), None)

    def get_relationship(self, name: str) -> RelationshipDef | None:
        """The relationship type named ``name``, or ``None``."""
        return next((r for r in self.relationships if r.name == name), None)

    def get_property(self, name: str) -> PropertyDef | None:
        """The property named ``name``, or ``None``."""
        return next((p for p in self.properties if p.name == name), None)

    def get_enumeration(self, name: str) -> Enumeration | None:
        """The enumeration named ``name``, or ``None``."""
        return next((e for e in self.enumerations if e.name == name), None)

    def get_projection(self, name: str) -> Projection | None:
        """The projection named ``name``, or ``None``."""
        return next((p for p in self.projections if p.name == name), None)

    def ancestors(self, name: str) -> tuple[str, ...]:
        """All ancestors of a class, nearest first (breadth first, parents in file order).

        Unknown parents are skipped and a cycle does not loop; the integrity check reports both.
        """
        seen: list[str] = []
        queue = list(self._parents(name))
        while queue:
            current = queue.pop(0)
            if current in seen or current == name:
                continue
            seen.append(current)
            queue.extend(self._parents(current))
        return tuple(seen)

    def _parents(self, name: str) -> tuple[str, ...]:
        found = self.get_class(name)
        return found.parents if found is not None else ()

    def is_a(self, name: str, ancestor: str) -> bool:
        """Whether class ``name`` is ``ancestor`` or one of its subclasses."""
        return name == ancestor or ancestor in self.ancestors(name)

    def subclasses(self, name: str) -> tuple[str, ...]:
        """The direct subclasses of a class, in file order."""
        return tuple(c.name for c in self.classes if name in c.parents)

    def concrete_classes(self) -> tuple[ClassDef, ...]:
        """The classes that may have instances."""
        return tuple(c for c in self.classes if not c.abstract)

    def class_properties(self, name: str) -> tuple[PropertyDef, ...]:
        """The properties of a class: its own and inherited ones, then the ``allNodes`` ones."""
        names: list[str] = []
        for class_name in (name, *self.ancestors(name)):
            found = self.get_class(class_name)
            if found is not None:
                names.extend(p for p in found.properties if p not in names)
        result = [p for n in names if (p := self.get_property(n)) is not None]
        result.extend(p for p in self.properties if ALL_NODES in p.applies_to and p not in result)
        return tuple(result)

    def relationship_properties(self, name: str) -> tuple[PropertyDef, ...]:
        """The properties of a relationship type: its own, then the ``allEdges`` ones."""
        found = self.get_relationship(name)
        own = found.properties if found is not None else ()
        result = [p for n in own if (p := self.get_property(n)) is not None]
        result.extend(p for p in self.properties if ALL_EDGES in p.applies_to and p not in result)
        return tuple(result)

    def relationship_for_dexpi_attribute(self, attribute: str) -> RelationshipDef | None:
        """The relationship that implements a DEXPI attribute (``Owner.Attribute``), if any."""
        for relationship in self.relationships:
            if relationship.dexpi is not None and attribute in relationship.dexpi.attributes:
                return relationship
        return None

    def out_of_scope_entry(self, element: str) -> OutOfScope | None:
        """The out-of-scope entry that covers a source element name, if any."""
        return next((o for o in self.out_of_scope if element in o.elements), None)

    def iter_named(self) -> Iterator[tuple[str, str]]:
        """``(kind, name)`` of every class, relationship and property, in file order."""
        for c in self.classes:
            yield "class", c.name
        for r in self.relationships:
            yield "relationship", r.name
        for p in self.properties:
            yield "property", p.name
