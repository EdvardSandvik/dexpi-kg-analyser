"""Build a knowledge graph from a canonical model (decision records 0004, 0005 and 0007).

``build_graph(model, build_info)`` walks the model once, in document order, and returns a
:class:`BuildResult`: the frozen :class:`KnowledgeGraph` and the builder's findings. The builder
imports only the model and the schema, never a reader.

What becomes what (the schema file is normative):

- the document becomes a ``SourceDocument`` node, linked by ``HAS_MODEL`` to the ``DexpiModel``;
- every entity becomes a node of its schema class, with the schema properties of that class taken
  from the entity's fields; ``genericAttributes`` is canonical JSON text; ``displayName`` is the
  class's identifier property, else the source element ID, else the class label and the last six
  characters of the IRI;
- every composition field becomes its composition edge (``HAS_ITEM`` and ``HAS_PIPE`` numbered by
  ``order``, 1-based within each kind; ``HAS_NODE`` with ``flowRole`` from the owner's
  ``flow_in`` and ``flow_out``, omitted when both name the same node);
- a segment or signal line connection gives ``HAS_SOURCE_ITEM``, ``HAS_SOURCE_NODE``,
  ``HAS_TARGET_ITEM``, ``HAS_TARGET_NODE`` (``referenceForm`` on the item edges);
- segments give ``CONNECTED_TO`` along their chain and ``FLOWS_TO`` where there is direction
  evidence (``origin`` ``declared``; the type's basis is ``interpretation``), as the schema's
  ``derivation`` texts say;
- an association whose ``dexpi_attribute`` the schema lists becomes one edge of that type in the
  direction of the attribute, merged over both sides with ``declaredBy``; any other association
  is an ``ASSOCIATED_WITH`` edge with its verbatim ``associationType``;
- every unresolved reference becomes an ``UnresolvedReference`` node, linked from the entity that
  holds the reference by ``HAS_UNRESOLVED_REFERENCE``.

Two derivations of one edge (same type and endpoints) give one edge, which keeps the provenance and
properties of the first in document order (decision record 0007, section 1). Merged association
pairs keep the forward ``<Association>`` as provenance when there is one.

Faults in the input file never stop the build and never give an internal error: values are kept as
they are, unresolved references are nodes, and a typed association whose endpoints do not fit the
relationship's main domain and range falls back to ``ASSOCIATED_WITH`` (amendment of 2026-10-08 to
decision record 0004). An ``internal-error`` finding is raised only for an analyser fault: an
undefined label, type or property, a wrong datatype, a dangling key in the model, or an IRI
collision. The offending element is then left out.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

import networkx as nx

from dexpi_kg import __version__
from dexpi_kg.kg.conformance import accessor_properties, edge_problems, node_problems
from dexpi_kg.kg.graph import KnowledgeGraph, PropertyValue, make_payload
from dexpi_kg.kg.iri import edge_iri, node_iri
from dexpi_kg.kg.schema_index import index_for
from dexpi_kg.model.canonical import CanonicalModel
from dexpi_kg.model.entities import (
    ConceptualObjectBase,
    DexpiModel,
    Drawing,
    Entity,
    EntityBase,
    GenericAttribute,
    NodeOwnerBase,
    Pipe,
    PipingNetworkSegment,
    SegmentConnection,
    SignalConveyingFunction,
    composition_relationship,
    generic_attributes_json,
    schema_class_name,
)
from dexpi_kg.model.findings import Finding, FindingLocation
from dexpi_kg.model.keys import DOCUMENT_KEY, ElementKey
from dexpi_kg.model.provenance import BuildInfo, DocumentProvenance, ElementProvenance
from dexpi_kg.model.read_result import ReadResult
from dexpi_kg.model.references import Reference, ResolvedReference, UnresolvedReference
from dexpi_kg.schema.loader import load_schema
from dexpi_kg.schema.types import Schema

#: Schema property -> model field where the snake-case rule does not apply.
FIELD_NAMES: Mapping[tuple[str, str], str] = {
    ("SourceDocument", "sourceSha256"): "sha256",
    ("UnresolvedReference", "referenceAttribute"): "attribute",
    ("UnresolvedReference", "referenceValue"): "value",
    ("UnresolvedReference", "unresolvedReason"): "reason",
}
#: Properties that the builder computes instead of reading a field.
COMPUTED = frozenset({"iri", "displayName", "orderEvidence"})
DUAL_FLOW_CLASSIFICATION = "DualFlowPipingNetworkSegment"
_CAMEL = re.compile(r"(?<!^)(?=[A-Z])")


def analyser_version() -> str:
    """The analyser version: ``dexpi_kg.__version__``, the single source.

    Not the installed package metadata, which goes stale in an editable install after a version
    change and then makes one run write two different versions.
    """
    return __version__


def make_build_info(
    *, build_timestamp: str | None, config_hash: str = "", schema: Schema | None = None
) -> BuildInfo:
    """The run-level record for a build (decision record 0007, section 3)."""
    used = schema if schema is not None else load_schema()
    return BuildInfo(
        analyser_version=analyser_version(),
        schema_version=used.version,
        config_hash=config_hash,
        build_timestamp=build_timestamp,
    )


def _field_name(class_name: str, property_name: str) -> str:
    return FIELD_NAMES.get((class_name, property_name), _CAMEL.sub("_", property_name).lower())


@dataclass(frozen=True, slots=True, kw_only=True)
class BuildResult:
    """A built graph and the builder's findings (only ``internal-error``, for analyser faults)."""

    graph: KnowledgeGraph
    findings: tuple[Finding, ...] = ()


@dataclass(slots=True)
class _AssociationEdge:
    relationship: str
    source: ElementKey
    target: ElementKey
    sides: set[str] = field(default_factory=set)
    provenance: ElementProvenance | None = None
    forward_seen: bool = False


class _Builder:
    def __init__(self, model: CanonicalModel, build_info: BuildInfo, schema: Schema) -> None:
        self.model = model
        self.schema = schema
        self.index = index_for(schema)
        self.build_info = build_info
        self.document = model.document
        self.base = schema.info.base_namespace
        self.graph: Any = nx.MultiDiGraph()
        self.edge_index: dict[str, tuple[str, str]] = {}
        self.edge_owner: dict[str, tuple[str, str, str, str]] = {}
        self.node_keys: dict[str, str] = {}
        self.node_iris: dict[str, str] = {}
        self.labels: dict[str, str] = {}
        self.findings: list[Finding] = []
        self.document_iri = self.node(DOCUMENT_KEY)
        self.associations: dict[tuple[str, ElementKey, ElementKey], _AssociationEdge] = {}
        self.accessor = accessor_properties(schema)
        self._chain_positions: dict[
            ElementKey, tuple[dict[ElementKey, int], dict[ElementKey, int]]
        ] = {}

    # -------------------------------------------------------------------------- helpers

    def node(self, key: ElementKey) -> str:
        found = self.node_iris.get(key.value)
        if found is None:
            found = self.node_iris[key.value] = node_iri(
                self.base, self.document.document_key, key.value
            )
        return found

    def internal_error(self, message: str, provenance: ElementProvenance | None) -> None:
        self.findings.append(
            Finding.reserved(
                "internal-error",
                title="Knowledge graph builder invariant violated",
                message=message,
                severity="critical",
                location=FindingLocation(
                    file=self.document.source_file,
                    xpath=provenance.xpath if provenance else None,
                    element_id=provenance.element_id if provenance else None,
                ),
                rationale="The builder refused an element that the schema does not allow; this "
                "indicates a defect in the analyser, not in the input file.",
                fix_hint="Report the defect with the input file; the element is missing from the "
                "knowledge graph.",
                evidence={"stage": "build"},
            )
        )

    def add_node(
        self,
        key: ElementKey,
        label: str,
        properties: dict[str, PropertyValue],
        provenance: ElementProvenance,
    ) -> None:
        iri = self.node(key)
        if iri in self.node_keys:
            if self.node_keys[iri] != key.value:
                self.internal_error(
                    f"IRI collision between keys {self.node_keys[iri]} and {key.value}", provenance
                )
            else:
                self.internal_error(f"element key {key.value} built twice", provenance)
            return
        problems = node_problems(self.schema, label, properties)
        if problems:
            self.internal_error("; ".join(problems), provenance)
            return
        self.node_keys[iri] = key.value
        self.labels[iri] = label
        self.graph.add_node(
            iri,
            **make_payload(
                kind=label,
                properties={"iri": iri, **properties},
                element=provenance,
                document=self.document,
                document_iri=self.document_iri,
            ),
        )

    def add_edge(
        self,
        relationship: str,
        source: ElementKey,
        target: ElementKey,
        provenance: ElementProvenance,
        properties: Mapping[str, PropertyValue] | None = None,
        discriminator: str | None = None,
    ) -> None:
        definition = self.index.get_relationship(relationship)
        directed = definition.directed if definition is not None else True
        iri = edge_iri(
            self.base,
            self.document.document_key,
            relationship,
            source.value,
            target.value,
            directed=directed,
            discriminator=discriminator,
        )
        ends = (
            (source.value, target.value)
            if directed
            else tuple(sorted((source.value, target.value)))
        )
        identity = (relationship, ends[0], ends[1], discriminator or "")
        if iri in self.edge_owner:
            if self.edge_owner[iri] != identity:
                self.internal_error(f"edge IRI collision for {relationship}", provenance)
            return  # a later derivation of an existing edge adds nothing (first wins)
        source_iri, target_iri = self.node(source), self.node(target)
        if source_iri not in self.labels or target_iri not in self.labels:
            self.internal_error(
                f"{relationship} edge {source.value} to {target.value} names a missing node",
                provenance,
            )
            return
        values: dict[str, PropertyValue] = {"iri": iri, "origin": "declared"}
        values.update(properties or {})
        problems = edge_problems(
            self.schema, relationship, self.labels[source_iri], self.labels[target_iri], values
        )
        if problems:
            self.internal_error("; ".join(problems), provenance)
            return
        self.edge_owner[iri] = identity
        self.edge_index[iri] = (source_iri, target_iri)
        self.graph.add_edge(
            source_iri,
            target_iri,
            key=iri,
            **make_payload(
                kind=relationship,
                properties=values,
                element=provenance,
                document=self.document,
                document_iri=self.document_iri,
            ),
        )

    # --------------------------------------------------------------------------- nodes

    def entity_properties(self, entity: Entity, label: str) -> dict[str, PropertyValue]:
        properties: dict[str, PropertyValue] = {}
        for prop in self.index.class_properties(label):
            if prop.name in COMPUTED or prop.name in self.accessor:
                continue
            name = _field_name(label, prop.name)
            if not hasattr(entity, name):
                self.internal_error(
                    f"{label} has no model field {name} for property {prop.name}",
                    entity.provenance,
                )
                continue
            value = getattr(entity, name)
            if prop.datatype == "json":
                value = self.json_value(value)
            if value is not None:
                properties[prop.name] = value
        return properties

    @staticmethod
    def json_value(value: object) -> str | None:
        if isinstance(value, tuple) and all(isinstance(v, GenericAttribute) for v in value):
            return generic_attributes_json(value) if value else None
        return None  # pragma: no cover - only generic attributes are JSON in schema 0.2.0

    def display_name(
        self,
        label: str,
        key: ElementKey,
        properties: Mapping[str, PropertyValue],
        element_id: str | None,
    ) -> str:
        cls = self.index.get_class(label)
        identifier = cls.identifier_property if cls is not None else None
        if identifier is not None and isinstance(properties.get(identifier), str):
            return str(properties[identifier])
        if element_id:
            return element_id
        class_label = cls.label if cls is not None else label
        return f"{class_label} {self.node(key)[-6:]}"

    def add_entity(self, entity: Entity) -> None:
        label = schema_class_name(entity)
        properties = self.entity_properties(entity, label)
        if isinstance(entity, PipingNetworkSegment):
            properties["orderEvidence"] = order_evidence(entity, self.model)
        properties["displayName"] = self.display_name(
            label, entity.key, properties, entity.provenance.element_id
        )
        self.add_node(entity.key, label, properties, entity.provenance)

    def add_document(self) -> None:
        doc = self.document
        properties: dict[str, PropertyValue] = {
            "documentKey": doc.document_key,
            "sourceSha256": doc.sha256,
            "fileFormat": doc.file_format,
            "displayName": doc.source_file,
        }
        self.add_node(DOCUMENT_KEY, "SourceDocument", properties, self.model.dexpi_model.provenance)

    def add_unresolved(self, record: UnresolvedReference) -> None:
        properties: dict[str, PropertyValue] = {
            "referenceAttribute": record.attribute,
            "referenceValue": record.value,
            "unresolvedReason": record.reason,
        }
        for name, value in (
            ("targetElement", record.target_element),
            ("targetKind", record.target_kind),
            ("targetDexpiClass", record.target_dexpi_class),
        ):
            if value is not None:
                properties[name] = value
        properties["displayName"] = self.display_name(
            "UnresolvedReference", record.key, properties, None
        )
        self.add_node(record.key, "UnresolvedReference", properties, record.provenance)

    # --------------------------------------------------------------------------- edges

    def add_compositions(self) -> None:
        for owner, name, child, key in self.model.compositions():
            if child is None:
                self.internal_error(
                    f"{owner.key.value}.{name} names a missing entity {key.value}",
                    owner.provenance,
                )
                continue
            relationship = composition_relationship(owner, name, child)
            properties: dict[str, PropertyValue] = {}
            if relationship in ("HAS_ITEM", "HAS_PIPE") and isinstance(owner, PipingNetworkSegment):
                properties["order"] = self.chain_positions(owner)[relationship == "HAS_PIPE"][key]
            if relationship == "HAS_NODE" and isinstance(owner, NodeOwnerBase):
                role = self.flow_role(owner, key)
                if role is not None:
                    properties["flowRole"] = role
            self.add_edge(relationship, owner.key, key, child.provenance, properties)

    def chain_positions(
        self, segment: PipingNetworkSegment
    ) -> tuple[dict[ElementKey, int], dict[ElementKey, int]]:
        """The 1-based place of each chain member among the items (``[False]``) and among the
        pipes (``[True]``) of the segment; the first place of a member listed twice. Computed once
        per segment, so that numbering the chain is linear in its length."""
        found = self._chain_positions.get(segment.key)
        if found is None:
            items: dict[ElementKey, int] = {}
            pipes: dict[ElementKey, int] = {}
            for member in segment.chain:
                same_kind = pipes if isinstance(self.model.get(member), Pipe) else items
                same_kind.setdefault(member, len(same_kind) + 1)
            found = (items, pipes)
            self._chain_positions[segment.key] = found
        return found

    @staticmethod
    def flow_role(owner: NodeOwnerBase, node: ElementKey) -> str | None:
        is_in = isinstance(owner.flow_in, ResolvedReference) and owner.flow_in.target == node
        is_out = isinstance(owner.flow_out, ResolvedReference) and owner.flow_out.target == node
        if is_in and not is_out:
            return "in"
        if is_out and not is_in:
            return "out"
        return None

    def add_reference(
        self, holder: EntityBase, relationship: str, reference: Reference | None
    ) -> None:
        if reference is None:
            return
        if isinstance(reference, UnresolvedReference):
            self.add_unresolved_link(holder, reference)
            return
        properties: dict[str, PropertyValue] = {}
        if reference.form is not None:
            properties["referenceForm"] = reference.form
        self.add_edge(relationship, holder.key, reference.target, reference.provenance, properties)

    def add_unresolved_link(self, holder: EntityBase, record: UnresolvedReference) -> None:
        self.add_unresolved(record)
        self.add_edge("HAS_UNRESOLVED_REFERENCE", holder.key, record.key, record.provenance)

    def add_connection(self, holder: EntityBase, connection: SegmentConnection | None) -> None:
        if connection is None:
            return
        self.add_reference(holder, "HAS_SOURCE_ITEM", connection.source_item)
        self.add_reference(holder, "HAS_SOURCE_NODE", connection.source_node)
        self.add_reference(holder, "HAS_TARGET_ITEM", connection.target_item)
        self.add_reference(holder, "HAS_TARGET_NODE", connection.target_node)

    def add_topology(self, segment: PipingNetworkSegment) -> None:
        chain = list(segment.chain)
        connection = segment.connection
        source = connection.source_item if connection is not None else None
        target = connection.target_item if connection is not None else None
        if isinstance(source, ResolvedReference) and (not chain or source.target != chain[0]):
            chain.insert(0, source.target)
        if isinstance(target, ResolvedReference) and (not chain or target.target != chain[-1]):
            chain.append(target.target)
        pairs = [(a, b) for a, b in pairwise(chain) if a != b]
        for a, b in pairs:
            self.add_edge("CONNECTED_TO", a, b, segment.provenance)
        dual = segment.dual_flow is True or segment.flow_direction == DUAL_FLOW_CLASSIFICATION
        declared = connection is not None and (source is not None or target is not None)
        for a, b in pairs:
            if dual:
                evidence = {"directionEvidence": "dualFlow"}
                self.add_edge("FLOWS_TO", a, b, segment.provenance, evidence)
                self.add_edge("FLOWS_TO", b, a, segment.provenance, evidence)
            elif declared and connection is not None:
                evidence = {"directionEvidence": "segmentOrientation"}
                self.add_edge("FLOWS_TO", a, b, connection.provenance, evidence)

    def collect_associations(self, holder: ConceptualObjectBase) -> None:
        for association in holder.associations:
            target = association.target
            if isinstance(target, UnresolvedReference):
                self.add_unresolved_link(holder, target)
                continue
            relationship = (
                self.schema.relationship_for_dexpi_attribute(association.dexpi_attribute)
                if association.dexpi_attribute is not None
                else None
            )
            if relationship is not None and association.side is not None:
                source, end = (
                    (holder.key, target.target)
                    if association.side == "forward"
                    else (target.target, holder.key)
                )
                if self.fits(relationship.name, source, end):
                    item = self.associations.setdefault(
                        (relationship.name, source, end),
                        _AssociationEdge(relationship.name, source, end),
                    )
                    item.sides.add(association.side)
                    forward = association.side == "forward"
                    if item.provenance is None or (forward and not item.forward_seen):
                        item.provenance = association.provenance
                    item.forward_seen = item.forward_seen or forward
                    continue
            self.add_edge(
                "ASSOCIATED_WITH",
                holder.key,
                target.target,
                association.provenance,
                {"associationType": association.association_type},
                discriminator=association.key.value,
            )

    def fits(self, relationship: str, source: ElementKey, target: ElementKey) -> bool:
        definition = self.index.get_relationship(relationship)
        source_label = self.labels.get(self.node(source))
        target_label = self.labels.get(self.node(target))
        if definition is None or source_label is None or target_label is None:
            return False
        return self.index.is_a(source_label, definition.domain) and self.index.is_a(
            target_label, definition.range
        )

    def emit_associations(self) -> None:
        for item in self.associations.values():
            declared_by = "both" if len(item.sides) == 2 else next(iter(item.sides))
            assert item.provenance is not None
            self.add_edge(
                item.relationship,
                item.source,
                item.target,
                item.provenance,
                {"declaredBy": declared_by},
            )

    # ---------------------------------------------------------------------------- build

    def run(self) -> BuildResult:
        model = self.model
        self.add_document()
        for entity in model.all_entities():
            self.add_entity(entity)
        self.add_edge(
            "HAS_MODEL", DOCUMENT_KEY, model.dexpi_model.key, model.dexpi_model.provenance
        )
        self.add_compositions()
        for entity in model.all_entities():
            if isinstance(entity, (DexpiModel, Drawing)):
                continue
            if isinstance(entity, (PipingNetworkSegment, SignalConveyingFunction)):
                self.add_connection(entity, entity.connection)
            if isinstance(entity, NodeOwnerBase):
                for reference in entity.flow_references():
                    if isinstance(reference, UnresolvedReference):
                        self.add_unresolved_link(entity, reference)
            self.collect_associations(entity)
        for segment in model.of_type(PipingNetworkSegment):
            self.add_topology(segment)
        self.emit_associations()
        for inferred in model.inferred_relationships:
            if self.index.get_relationship(inferred.relationship_type) is None:
                self.internal_error(
                    f"inferred relationship type {inferred.relationship_type} is not in the schema",
                    inferred.provenance,
                )
                continue
            self.add_edge(
                inferred.relationship_type,
                inferred.source,
                inferred.target,
                inferred.provenance,
                {
                    "origin": "inferred",
                    "derivationMethod": inferred.derivation_method,
                    "confidence": inferred.confidence_per_mille,
                },
            )
        graph = KnowledgeGraph(
            schema=self.schema,
            build_info=self.build_info,
            documents=(self.document,),
            graph=self.graph,
            edge_index=self.edge_index,
        )
        return BuildResult(graph=graph, findings=tuple(self.findings))


def order_evidence(segment: PipingNetworkSegment, model: CanonicalModel) -> str:
    """How far the file states the order of the items inside a segment.

    Only piping items that are not pipes (centre lines) are judged: the place of a pipe piece
    between components follows the file order and is said so in the route list.
    ``stated``: the connection names a resolved source item and a resolved target item, and at
    most one such item of the segment's own chain is neither of them. ``fileOrder``: both ends are
    stated, and two or more such items lie between them, so their order rests on the order of the
    elements in the file. ``unknown``: no connection, or a source item or target item that is
    missing or unresolved. ``contradicted``: a stated end is an item of the segment's own chain,
    but not at the matching end of it; this is tested first, on each end that is stated and
    resolved.
    """
    connection = segment.connection
    source = connection.source_item if connection is not None else None
    target = connection.target_item if connection is not None else None
    own = [key for key in segment.chain if not isinstance(model.get(key), Pipe)]
    start = source.target if isinstance(source, ResolvedReference) else None
    end = target.target if isinstance(target, ResolvedReference) else None
    if (start is not None and start in own and own[0] != start) or (
        end is not None and end in own and own[-1] != end
    ):
        return "contradicted"
    if start is None or end is None:
        return "unknown"
    between = sum(1 for key in own if key != start and key != end)
    return "stated" if between <= 1 else "fileOrder"


def build_graph(
    model: CanonicalModel, build_info: BuildInfo, schema: Schema | None = None
) -> BuildResult:
    """Build the knowledge graph of one canonical model."""
    return _Builder(model, build_info, schema if schema is not None else load_schema()).run()


def build_from_read_result(
    result: ReadResult, build_info: BuildInfo, schema: Schema | None = None
) -> BuildResult | None:
    """Build the graph of a read result, or ``None`` when the reader produced no model."""
    if result.model is None:
        return None
    return build_graph(result.model, build_info, schema)


def combine(graphs: Iterable[KnowledgeGraph]) -> KnowledgeGraph:
    """The union of per-file graphs (one graph per run, FR-KG-008).

    Graphs of different documents share no IRI, because the document key is part of every IRI.
    All graphs must have the same schema and build record; an IRI present in two graphs is an
    analyser fault and raises :class:`ValueError`.
    """
    parts = list(graphs)
    if not parts:
        raise ValueError("combine needs at least one graph")
    first = parts[0]
    union: Any = nx.MultiDiGraph()
    edge_index: dict[str, tuple[str, str]] = {}
    documents: list[DocumentProvenance] = []
    for part in parts:
        if part.schema is not first.schema or part.build_info != first.build_info:
            raise ValueError("graphs of one run must share the schema and the build record")
        inner = part._graph
        for iri, data in inner.nodes(data=True):
            if iri in union:
                raise ValueError(f"node IRI {iri} occurs in two graphs")
            union.add_node(iri, **data)
        for source, target, key, data in inner.edges(keys=True, data=True):
            if key in edge_index:
                raise ValueError(f"edge IRI {key} occurs in two graphs")
            union.add_edge(source, target, key=key, **data)
            edge_index[key] = (source, target)
        documents.extend(part.documents)
    return KnowledgeGraph(
        schema=first.schema,
        build_info=first.build_info,
        documents=tuple(documents),
        graph=union,
        edge_index=edge_index,
    )
