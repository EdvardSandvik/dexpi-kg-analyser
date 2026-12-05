"""Version-neutral entities of the canonical model (FR-MOD-001, FR-MOD-002; decision record 0004).

One frozen, slotted dataclass per concrete class of the knowledge graph schema, named exactly like
the schema class. The abstract schema classes are type aliases (unions):
:data:`ConceptualObject`, :data:`ConnectionNode`, :data:`PipingNodeOwner` and
:data:`PipingNetworkSegmentItem`; :data:`NodeOwner` is every type that owns connection nodes.
No XML type, node index or ``<Connection>`` construct appears in the model: node indices are
resolved to node keys by the readers, and a ``<Connection>`` (of a segment or of a signal line) is
a :class:`SegmentConnection` of resolved references. Elements listed in the schema's
``out_of_scope`` section, such as the shape catalogue, are never entities.

Field names are the schema property names in snake case (``tagName`` -> ``tag_name``). Every
relationship that the source declares is a field of its owner, in document order; its origin is
``declared`` (FR-MOD-007). Inferred relationships are separate records
(:class:`InferredRelationship`).

Fields and the relationship types they become:

- ``DexpiModel.metadata``, ``drawings``, ``plant_items``: ``HAS_METADATA``, ``HAS_DRAWING``,
  ``HAS_PLANT_ITEM``;
- ``contained`` (any conceptual object): ``CONTAINS``;
- ``Equipment.nozzles``, ``chambers``, ``sub_equipment``: ``HAS_NOZZLE``, ``HAS_CHAMBER``,
  ``HAS_SUB_EQUIPMENT``;
- ``PipingNetworkSystem.segments``: ``HAS_SEGMENT``;
- ``PipingNetworkSegment.chain``: ``HAS_ITEM`` (items) and ``HAS_PIPE`` (pipes), each numbered by
  ``order`` among its own kind, and ``CONNECTED_TO`` between chain neighbours;
- ``PipingNetworkSegment.connection``: ``HAS_SOURCE_ITEM``, ``HAS_SOURCE_NODE``,
  ``HAS_TARGET_ITEM``, ``HAS_TARGET_NODE``, and the evidence for ``FLOWS_TO``;
- ``SignalConveyingFunction.connection``: the same four relationship types (no ``FLOWS_TO``);
- ``nodes`` (every node owner): ``HAS_NODE``; the owner's ``flow_in`` and ``flow_out``
  references give ``HAS_NODE.flowRole`` ``in`` and ``out`` of the referenced node;
- ``ActuatingSystem.components``, ``MeasuringSystem.components``: ``HAS_SYSTEM_COMPONENT``;
- ``PipeOffPageConnector.connector_references``, ``SignalOffPageConnector.connector_references``:
  ``HAS_CONNECTOR_REFERENCE``;
- ``ProcessInstrumentationFunction.actuating_functions``, ``signal_generating_functions``,
  ``signal_conveying_functions``, ``signal_connectors``, ``actuating_electrical_functions``:
  ``HAS_ACTUATING_FUNCTION``, ``HAS_SIGNAL_GENERATING_FUNCTION``, ``HAS_SIGNAL_CONVEYING_FUNCTION``,
  ``HAS_SIGNAL_CONNECTOR``, ``HAS_ACTUATING_ELECTRICAL_FUNCTION``;
- ``associations``: the relationship whose schema ``dexpi.attributes`` lists the association's
  ``dexpi_attribute``, else ``ASSOCIATED_WITH``;
- any :class:`UnresolvedReference` held by an entity: ``HAS_UNRESOLVED_REFERENCE``.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, fields
from typing import Any, Literal, TypeAlias, get_args

from dexpi_kg.model.keys import ElementKey
from dexpi_kg.model.provenance import DocumentProvenance, ElementProvenance
from dexpi_kg.model.references import Reference, UnresolvedReference

AssociationSide = Literal["forward", "inverse"]
"""Whether an association's holder owns the DEXPI attribute (forward) or is its value (inverse)."""
FlowRole = Literal["in", "out"]
"""A node's role from ``ConnectionPoints@FlowIn``/``@FlowOut`` (schema enumeration ``flowRole``).

The model holds the two attributes as references of the node owner (``flow_in``, ``flow_out``);
the builder turns the resolved ones into this value on ``HAS_NODE``.
"""

ASSOCIATION_SIDES: tuple[str, ...] = get_args(AssociationSide)
FLOW_ROLES: tuple[str, ...] = get_args(FlowRole)


@dataclass(frozen=True, slots=True, kw_only=True)
class GenericAttribute:
    """One Proteus ``GenericAttribute``, kept losslessly (FR-ING-009).

    ``None`` means the XML attribute was absent; for ``value`` it is the DEXPI null (``Value``
    omitted). ``set_name`` is the ``Set`` of the enclosing ``GenericAttributes`` element.
    """

    name: str | None = None
    value: str | None = None
    set_name: str | None = None
    value_uri: str | None = None
    units: str | None = None
    units_uri: str | None = None
    format: str | None = None
    attribute_uri: str | None = None
    language: str | None = None
    type_name: str | None = None
    type_uri: str | None = None

    def to_json_object(self) -> dict[str, str | None]:
        """The object of the ``genericAttributes`` property (keys from the schema's note)."""
        result: dict[str, str | None] = {"value": self.value}
        for key, field_value in (
            ("set", self.set_name),
            ("name", self.name),
            ("valueUri", self.value_uri),
            ("units", self.units),
            ("unitsUri", self.units_uri),
            ("format", self.format),
            ("attributeUri", self.attribute_uri),
            ("language", self.language),
            ("type", self.type_name),
            ("typeUri", self.type_uri),
        ):
            if field_value is not None:
                result[key] = field_value
        return result


def generic_attributes_json(attributes: tuple[GenericAttribute, ...]) -> str:
    """Canonical JSON text of the ``genericAttributes`` property (schema datatype ``json``)."""
    return json.dumps(
        [attribute.to_json_object() for attribute in attributes],
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class Association:
    """One ``<Association>`` held by an element.

    ``association_type`` is the verbatim ``Type``. ``dexpi_attribute`` is the DEXPI reference
    attribute (``OwnerClass.AttributeName``, from the class tables) that the reader resolved the
    association to through the association-type map of decision record 0003, and ``side`` says
    whether the holder is the attribute's owner (``forward``) or its value (``inverse``). Both are
    ``None`` when no unique attribute was found; the association then becomes ``ASSOCIATED_WITH``.
    """

    key: ElementKey
    provenance: ElementProvenance
    association_type: str
    target: Reference
    dexpi_attribute: str | None = None
    side: AssociationSide | None = None

    def __post_init__(self) -> None:
        if (self.dexpi_attribute is None) != (self.side is None):
            raise ValueError("dexpi_attribute and side are set together or not at all")
        if self.side is not None and self.side not in ASSOCIATION_SIDES:
            raise ValueError(f"unknown association side: {self.side!r}")


@dataclass(frozen=True, slots=True, kw_only=True)
class SegmentConnection:
    """The resolved ends of a segment or signal line (a Proteus ``<Connection>``); not a node."""

    provenance: ElementProvenance
    source_item: Reference | None = None
    source_node: Reference | None = None
    target_item: Reference | None = None
    target_node: Reference | None = None

    def references(self) -> Iterator[Reference]:
        """The present references: source item, source node, target item, target node."""
        for reference in (self.source_item, self.source_node, self.target_item, self.target_node):
            if reference is not None:
                yield reference


# --------------------------------------------------------------------------------------- bases


@dataclass(frozen=True, slots=True, kw_only=True)
class EntityBase:
    """Fields of every entity: its element key and its provenance."""

    key: ElementKey
    provenance: ElementProvenance


@dataclass(frozen=True, slots=True, kw_only=True)
class ConceptualObjectBase(EntityBase):
    """Fields of every conceptual object (schema class ``ConceptualObject``)."""

    dexpi_class: str | None = None
    dexpi_class_uri: str | None = None
    component_name: str | None = None
    persistent_identifier: str | None = None
    persistent_identifier_context: str | None = None
    generic_attributes: tuple[GenericAttribute, ...] = ()
    associations: tuple[Association, ...] = ()
    contained: tuple[ElementKey, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class NodeOwnerBase(ConceptualObjectBase):
    """Fields of every element with Proteus ``ConnectionPoints``.

    ``nodes`` holds the connection nodes except the owner node at index 0, in document order
    (``PipingNode`` or ``SignalNode`` entities). ``flow_in`` and ``flow_out`` are the
    ``ConnectionPoints@FlowIn``/``@FlowOut`` indices resolved to a node key (reference attributes
    ``FlowIn``, ``FlowOut``); a bad index is an :class:`UnresolvedReference`.
    """

    nodes: tuple[ElementKey, ...] = ()
    flow_in: Reference | None = None
    flow_out: Reference | None = None

    def flow_references(self) -> Iterator[Reference]:
        """The present flow references: ``flow_in``, then ``flow_out``."""
        for reference in (self.flow_in, self.flow_out):
            if reference is not None:
                yield reference


# ------------------------------------------------------------------------------ header entities


@dataclass(frozen=True, slots=True, kw_only=True)
class DexpiModel(EntityBase):
    """The DEXPI model of one document with its export header (``PlantInformation``)."""

    application: str | None = None
    application_version: str | None = None
    schema_version: str | None = None
    originating_system: str | None = None
    originating_system_vendor: str | None = None
    originating_system_version: str | None = None
    export_date: str | None = None
    export_time: str | None = None
    units: str | None = None
    discipline: str | None = None
    is3d: str | None = None
    project_name: str | None = None
    project_code: str | None = None
    company_name: str | None = None
    metadata: tuple[ElementKey, ...] = ()
    drawings: tuple[ElementKey, ...] = ()
    plant_items: tuple[ElementKey, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class Drawing(EntityBase):
    """The drawing (Proteus ``<Drawing>``)."""

    drawing_name: str | None = None
    drawing_type: str | None = None
    drawing_revision: str | None = None
    drawing_title: str | None = None
    generic_attributes: tuple[GenericAttribute, ...] = ()


# --------------------------------------------------------------------------- conceptual objects


@dataclass(frozen=True, slots=True, kw_only=True)
class MetaData(ConceptualObjectBase):
    """Administrative data of the model (Proteus ``<MetaData>``)."""

    drawing_number: str | None = None
    drawing_name: str | None = None
    revision_number: str | None = None
    creation_date_representation: str | None = None
    last_modification_date_representation: str | None = None
    approval_date_representation: str | None = None
    project_name: str | None = None
    project_number: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PlantStructureItem(ConceptualObjectBase):
    """A level of the plant breakdown structure."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Equipment(ConceptualObjectBase):
    """A Proteus ``<Equipment>`` that is not a chamber."""

    tag_name: str | None = None
    tag_name_prefix: str | None = None
    tag_name_sequence_number: str | None = None
    tag_name_suffix: str | None = None
    nozzles: tuple[ElementKey, ...] = ()
    chambers: tuple[ElementKey, ...] = ()
    sub_equipment: tuple[ElementKey, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class Chamber(ConceptualObjectBase):
    """A nested ``<Equipment>`` with the DEXPI class ``Chamber``."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Nozzle(NodeOwnerBase):
    """A Proteus ``<Nozzle>``."""

    sub_tag_name: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PipingNetworkSystem(ConceptualObjectBase):
    """A piping network system with its segments."""

    line_number: str | None = None
    fluid_code: str | None = None
    piping_class_code: str | None = None
    segments: tuple[ElementKey, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class PipingNetworkSegment(ConceptualObjectBase):
    """A piping network segment.

    ``chain`` holds the segment's own pipes (``<CenterLine>``) and items in document order; the
    source and target items of ``connection`` are not part of it.
    """

    segment_number: str | None = None
    fluid_code: str | None = None
    piping_class_code: str | None = None
    flow_direction: str | None = None
    dual_flow: bool | None = None
    chain: tuple[ElementKey, ...] = ()
    connection: SegmentConnection | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PipingComponent(NodeOwnerBase):
    """An inline piping component (valve, reducer, tee, ...)."""

    piping_component_number: str | None = None
    fluid_code: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PipeOffPageConnector(NodeOwnerBase):
    """A pipe off-page connector."""

    connector_references: tuple[ElementKey, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class PipeOffPageConnectorReference(ConceptualObjectBase):
    """The reference of a pipe off-page connector to its counterpart on another drawing."""

    referenced_connector_number: str | None = None
    referenced_drawing_number: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PropertyBreak(NodeOwnerBase):
    """A property break."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Pipe(ConceptualObjectBase):
    """A pipe (Proteus ``<CenterLine>`` child of a segment)."""


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectionNodeBase(ConceptualObjectBase):
    """Fields of every connection node (schema class ``ConnectionNode``).

    ``node_index`` is the zero-based position, kept as provenance; ``node_type``,
    ``node_function`` and ``node_flow`` are the verbatim Proteus values, so that invalid values can
    be reported.
    """

    node_index: int | None = None
    node_type: str | None = None
    node_function: str | None = None
    node_flow: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class PipingNode(ConnectionNodeBase):
    """A ``ConnectionPoints/Node`` other than index 0 whose ``Type`` is not ``signal``."""


@dataclass(frozen=True, slots=True, kw_only=True)
class SignalNode(ConnectionNodeBase):
    """A ``ConnectionPoints/Node`` other than index 0 whose ``Type`` is ``signal``."""


@dataclass(frozen=True, slots=True, kw_only=True)
class ProcessInstrumentationFunction(NodeOwnerBase):
    """A process instrumentation function with its parts."""

    process_instrumentation_function_number: str | None = None
    process_instrumentation_function_category: str | None = None
    process_instrumentation_functions: str | None = None
    actuating_functions: tuple[ElementKey, ...] = ()
    signal_generating_functions: tuple[ElementKey, ...] = ()
    signal_conveying_functions: tuple[ElementKey, ...] = ()
    signal_connectors: tuple[ElementKey, ...] = ()
    actuating_electrical_functions: tuple[ElementKey, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class InstrumentationLoopFunction(ConceptualObjectBase):
    """An instrumentation loop function."""

    instrumentation_loop_function_number: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ProcessSignalGeneratingFunction(ConceptualObjectBase):
    """A process signal generating function."""

    process_signal_generating_function_number: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ActuatingFunction(ConceptualObjectBase):
    """An actuating function."""

    actuating_function_number: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ActuatingElectricalFunction(ConceptualObjectBase):
    """An actuating electrical function, such as a motor or heater (DEXPI 1.3 and 1.4, 9.1)."""

    actuating_electrical_function_number: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SignalConveyingFunction(ConceptualObjectBase):
    """A signal conveying function (Proteus ``<InformationFlow>``).

    ``connection`` is the signal line's own Proteus ``<Connection>``, when present; its logical
    start and end are associations.
    """

    connection: SegmentConnection | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class SignalOffPageConnector(ConceptualObjectBase):
    """A signal off-page connector."""

    connector_references: tuple[ElementKey, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class SignalOffPageConnectorReference(ConceptualObjectBase):
    """The reference of a signal off-page connector to its counterpart on another drawing."""

    referenced_connector_number: str | None = None
    referenced_drawing_number: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ActuatingSystem(ConceptualObjectBase):
    """An actuating system."""

    actuating_system_number: str | None = None
    components: tuple[ElementKey, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class ActuatingSystemComponent(NodeOwnerBase):
    """A Proteus ``<ActuatingSystemComponent>``: actuator, positioner or valve reference."""

    sub_tag_name: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class MeasuringSystem(ConceptualObjectBase):
    """A measuring system (1.3: ``ProcessSignalGeneratingSystem``; 1.4: ``MeasuringSystem``)."""

    measuring_system_number: str | None = None
    components: tuple[ElementKey, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class MeasuringSystemComponent(NodeOwnerBase):
    """A component of a measuring system (1.3: ``ProcessSignalGeneratingSystemComponent``)."""

    sub_tag_name: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class InferredRelationship:
    """A relationship derived by the analyser, not declared in the source (FR-MOD-007).

    Its type must start with ``INFERRED_`` (decision record 0004, section 4); the confidence is
    held as an integer per mille (0 to 1000) and written with three fractional digits.
    """

    relationship_type: str
    source: ElementKey
    target: ElementKey
    derivation_method: str
    confidence_per_mille: int
    provenance: ElementProvenance

    def __post_init__(self) -> None:
        if not self.relationship_type.startswith("INFERRED_"):
            raise ValueError("an inferred relationship type must start with INFERRED_")
        if not 0 <= self.confidence_per_mille <= 1000:
            raise ValueError("confidence_per_mille must be between 0 and 1000")
        if not self.derivation_method:
            raise ValueError("derivation_method must be non-empty")


# ----------------------------------------------------------------------------------- unions

PipingNodeOwner: TypeAlias = Nozzle | PipingComponent | PipeOffPageConnector | PropertyBreak
NodeOwner: TypeAlias = (
    PipingNodeOwner
    | ProcessInstrumentationFunction
    | ActuatingSystemComponent
    | MeasuringSystemComponent
)
ConnectionNode: TypeAlias = PipingNode | SignalNode
PipingNetworkSegmentItem: TypeAlias = PipingComponent | PipeOffPageConnector | PropertyBreak
ConceptualObject: TypeAlias = (
    MetaData
    | PlantStructureItem
    | Equipment
    | Chamber
    | Nozzle
    | PipingNetworkSystem
    | PipingNetworkSegment
    | PipingComponent
    | PipeOffPageConnector
    | PipeOffPageConnectorReference
    | PropertyBreak
    | Pipe
    | PipingNode
    | SignalNode
    | ProcessInstrumentationFunction
    | InstrumentationLoopFunction
    | ProcessSignalGeneratingFunction
    | ActuatingFunction
    | ActuatingElectricalFunction
    | SignalConveyingFunction
    | SignalOffPageConnector
    | SignalOffPageConnectorReference
    | ActuatingSystem
    | ActuatingSystemComponent
    | MeasuringSystem
    | MeasuringSystemComponent
)
Entity: TypeAlias = DexpiModel | Drawing | ConceptualObject

#: Schema class name -> model type, for every concrete class of the schema.
ENTITY_TYPES: Mapping[str, type[Any]] = {
    "SourceDocument": DocumentProvenance,
    "UnresolvedReference": UnresolvedReference,
    "DexpiModel": DexpiModel,
    "Drawing": Drawing,
    "MetaData": MetaData,
    "PlantStructureItem": PlantStructureItem,
    "Equipment": Equipment,
    "Chamber": Chamber,
    "Nozzle": Nozzle,
    "PipingNetworkSystem": PipingNetworkSystem,
    "PipingNetworkSegment": PipingNetworkSegment,
    "PipingComponent": PipingComponent,
    "PipeOffPageConnector": PipeOffPageConnector,
    "PropertyBreak": PropertyBreak,
    "Pipe": Pipe,
    "PipingNode": PipingNode,
    "SignalNode": SignalNode,
    "ProcessInstrumentationFunction": ProcessInstrumentationFunction,
    "InstrumentationLoopFunction": InstrumentationLoopFunction,
    "ProcessSignalGeneratingFunction": ProcessSignalGeneratingFunction,
    "ActuatingFunction": ActuatingFunction,
    "ActuatingElectricalFunction": ActuatingElectricalFunction,
    "SignalConveyingFunction": SignalConveyingFunction,
    "SignalOffPageConnector": SignalOffPageConnector,
    "ActuatingSystem": ActuatingSystem,
    "MeasuringSystem": MeasuringSystem,
    "ActuatingSystemComponent": ActuatingSystemComponent,
    "MeasuringSystemComponent": MeasuringSystemComponent,
    "PipeOffPageConnectorReference": PipeOffPageConnectorReference,
    "SignalOffPageConnectorReference": SignalOffPageConnectorReference,
}

#: (owner type, field) -> relationship type of a composition field; the chain is separate.
COMPOSITION_FIELDS: Mapping[tuple[type[Any], str], str] = {
    (DexpiModel, "metadata"): "HAS_METADATA",
    (DexpiModel, "drawings"): "HAS_DRAWING",
    (DexpiModel, "plant_items"): "HAS_PLANT_ITEM",
    (Equipment, "nozzles"): "HAS_NOZZLE",
    (Equipment, "chambers"): "HAS_CHAMBER",
    (Equipment, "sub_equipment"): "HAS_SUB_EQUIPMENT",
    (PipingNetworkSystem, "segments"): "HAS_SEGMENT",
    (ProcessInstrumentationFunction, "actuating_functions"): "HAS_ACTUATING_FUNCTION",
    (ProcessInstrumentationFunction, "signal_generating_functions"): (
        "HAS_SIGNAL_GENERATING_FUNCTION"
    ),
    (ProcessInstrumentationFunction, "signal_conveying_functions"): (
        "HAS_SIGNAL_CONVEYING_FUNCTION"
    ),
    (ProcessInstrumentationFunction, "signal_connectors"): "HAS_SIGNAL_CONNECTOR",
    (ProcessInstrumentationFunction, "actuating_electrical_functions"): (
        "HAS_ACTUATING_ELECTRICAL_FUNCTION"
    ),
    (ActuatingSystem, "components"): "HAS_SYSTEM_COMPONENT",
    (MeasuringSystem, "components"): "HAS_SYSTEM_COMPONENT",
    (PipeOffPageConnector, "connector_references"): "HAS_CONNECTOR_REFERENCE",
    (SignalOffPageConnector, "connector_references"): "HAS_CONNECTOR_REFERENCE",
}


def schema_class_name(entity: object) -> str:
    """The schema class name of a model record."""
    if isinstance(entity, DocumentProvenance):
        return "SourceDocument"
    return type(entity).__name__


def composition_relationship(owner: Entity, field_name: str, child: Entity) -> str:
    """The relationship type that the composition ``owner.field_name -> child`` becomes."""
    if field_name == "contained":
        return "CONTAINS"
    if field_name == "nodes":
        return "HAS_NODE"
    if isinstance(owner, PipingNetworkSegment) and field_name == "chain":
        return "HAS_PIPE" if isinstance(child, Pipe) else "HAS_ITEM"
    try:
        return COMPOSITION_FIELDS[(type(owner), field_name)]
    except KeyError:
        name = f"{type(owner).__name__}.{field_name}"
        raise ValueError(f"{name} is not a composition field") from None


def composition_fields(entity: Entity) -> Iterator[tuple[str, tuple[ElementKey, ...]]]:
    """The composition fields of an entity (every field holding a tuple of element keys)."""
    for item in fields(entity):
        value = getattr(entity, item.name)
        if isinstance(value, tuple) and value and all(isinstance(v, ElementKey) for v in value):
            yield item.name, value


def entity_references(entity: Entity) -> Iterator[Reference]:
    """Every reference that an entity holds, in a fixed order.

    The order is: association targets, then the ends of a segment or signal line connection, then
    ``flow_in`` and ``flow_out``.
    """
    if isinstance(entity, (DexpiModel, Drawing)):
        return
    for association in entity.associations:
        yield association.target
    if (
        isinstance(entity, (PipingNetworkSegment, SignalConveyingFunction))
        and entity.connection is not None
    ):
        yield from entity.connection.references()
    if isinstance(entity, NodeOwnerBase):
        yield from entity.flow_references()
