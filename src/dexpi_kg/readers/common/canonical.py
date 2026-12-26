"""Where canonical entities go and which DEXPI attributes fill their typed fields.

These tables describe the canonical model (FR-MOD-001), not a serialisation, so every reader
family places an entity of a kind under an owner of a kind in the same composition field, and
fills the same typed fields from the same DEXPI attribute names. The DEXPI XML reader uses them.
The Proteus core (``readers/proteus/core.py``) keeps its own copy, because no 1.x module may
change when a 2.x reader is added (FR-ING-014, decision record 0003); a test checks that the two
are equal, so the copies cannot drift apart.
"""

from __future__ import annotations

from collections.abc import Mapping
from types import MappingProxyType

#: Kinds that own connection nodes (the types with ``nodes`` in the model).
NODE_OWNER_KINDS = frozenset(
    {
        "Nozzle",
        "PipingComponent",
        "PipeOffPageConnector",
        "PropertyBreak",
        "ProcessInstrumentationFunction",
        "ActuatingSystemComponent",
        "MeasuringSystemComponent",
    }
)
#: Kinds whose entity has a ``connection`` (resolved segment or signal-line ends).
CONNECTION_KINDS = frozenset({"PipingNetworkSegment", "SignalConveyingFunction"})
#: Kinds that are not conceptual objects (no associations, no DEXPI class).
NON_CONCEPTUAL_KINDS = frozenset({"Drawing"})
#: Kinds of connection nodes.
NODE_KINDS = frozenset({"PipingNode", "SignalNode"})

#: Kind -> {model field -> DEXPI attribute names that carry it, first match wins}.
TYPED_FIELDS: Mapping[str, Mapping[str, tuple[str, ...]]] = MappingProxyType(
    {
        "MetaData": {
            "drawing_number": ("DrawingNumber",),
            "drawing_name": ("DrawingName",),
            "revision_number": ("RevisionNumber",),
            "creation_date_representation": ("CreationDateRepresentation",),
            "last_modification_date_representation": ("LastModificationDateRepresentation",),
            "approval_date_representation": ("ApprovalDateRepresentation",),
            "project_name": ("ProjectName",),
            "project_number": ("ProjectNumber",),
        },
        "Equipment": {
            "tag_name": ("TagName",),
            "tag_name_prefix": ("TagNamePrefix",),
            "tag_name_sequence_number": ("TagNameSequenceNumber",),
            "tag_name_suffix": ("TagNameSuffix",),
        },
        "Nozzle": {"sub_tag_name": ("SubTagName",)},
        "ActuatingSystemComponent": {"sub_tag_name": ("SubTagName",)},
        "MeasuringSystemComponent": {"sub_tag_name": ("SubTagName",)},
        "PipingNetworkSystem": {
            "line_number": ("LineNumber",),
            "fluid_code": ("FluidCode",),
            "piping_class_code": ("PipingClassCode",),
        },
        "PipingNetworkSegment": {
            "segment_number": ("SegmentNumber",),
            "fluid_code": ("FluidCode",),
            "piping_class_code": ("PipingClassCode",),
            "flow_direction": ("FlowDirection",),
        },
        "PipingComponent": {
            "piping_component_number": ("PipingComponentNumber",),
            "fluid_code": ("FluidCode",),
        },
        "ProcessInstrumentationFunction": {
            "process_instrumentation_function_number": ("ProcessInstrumentationFunctionNumber",),
            "process_instrumentation_function_category": (
                "ProcessInstrumentationFunctionCategory",
            ),
            "process_instrumentation_functions": ("ProcessInstrumentationFunctions",),
        },
        "InstrumentationLoopFunction": {
            "instrumentation_loop_function_number": ("InstrumentationLoopFunctionNumber",)
        },
        "ProcessSignalGeneratingFunction": {
            "process_signal_generating_function_number": ("ProcessSignalGeneratingFunctionNumber",)
        },
        "ActuatingFunction": {"actuating_function_number": ("ActuatingFunctionNumber",)},
        "ActuatingElectricalFunction": {
            "actuating_electrical_function_number": ("ActuatingElectricalFunctionNumber",)
        },
        "ActuatingSystem": {"actuating_system_number": ("ActuatingSystemNumber",)},
        "MeasuringSystem": {
            "measuring_system_number": (
                "MeasuringSystemNumber",
                "ProcessSignalGeneratingSystemNumber",
            )
        },
        "PipeOffPageConnectorReference": {
            "referenced_connector_number": ("ReferencedConnectorNumber",),
            "referenced_drawing_number": ("ReferencedDrawingNumber",),
        },
        "SignalOffPageConnectorReference": {
            "referenced_connector_number": ("ReferencedConnectorNumber",),
            "referenced_drawing_number": ("ReferencedDrawingNumber",),
        },
    }
)

#: (parent kind, child kind) -> the composition field of the parent that holds the child; any
#: other pair goes to ``contained``.
PLACEMENT: Mapping[tuple[str, str], str] = MappingProxyType(
    {
        ("Equipment", "Nozzle"): "nozzles",
        ("Equipment", "Chamber"): "chambers",
        ("Equipment", "Equipment"): "sub_equipment",
        ("PipingNetworkSystem", "PipingNetworkSegment"): "segments",
        ("PipingNetworkSegment", "Pipe"): "chain",
        ("PipingNetworkSegment", "PipingComponent"): "chain",
        ("PipingNetworkSegment", "PipeOffPageConnector"): "chain",
        ("PipingNetworkSegment", "PropertyBreak"): "chain",
        ("ProcessInstrumentationFunction", "ActuatingFunction"): "actuating_functions",
        ("ProcessInstrumentationFunction", "ProcessSignalGeneratingFunction"): (
            "signal_generating_functions"
        ),
        ("ProcessInstrumentationFunction", "SignalConveyingFunction"): (
            "signal_conveying_functions"
        ),
        ("ProcessInstrumentationFunction", "SignalOffPageConnector"): "signal_connectors",
        ("ProcessInstrumentationFunction", "ActuatingElectricalFunction"): (
            "actuating_electrical_functions"
        ),
        ("ActuatingSystem", "ActuatingSystemComponent"): "components",
        ("MeasuringSystem", "MeasuringSystemComponent"): "components",
        ("PipeOffPageConnector", "PipeOffPageConnectorReference"): "connector_references",
        ("SignalOffPageConnector", "SignalOffPageConnectorReference"): "connector_references",
    }
)
#: Model-level composition fields of the ``DexpiModel`` by child kind; any other is a plant item.
MODEL_PLACEMENT: Mapping[str, str] = MappingProxyType(
    {"MetaData": "metadata", "Drawing": "drawings"}
)


def placement(owner_kind: str | None, child_kind: str) -> str:
    """The composition field that holds a child of ``child_kind`` (owner ``None``: the model)."""
    if owner_kind is None:
        return MODEL_PLACEMENT.get(child_kind, "plant_items")
    if child_kind in NODE_KINDS and owner_kind in NODE_OWNER_KINDS:
        return "nodes"
    return PLACEMENT.get((owner_kind, child_kind), "contained")
