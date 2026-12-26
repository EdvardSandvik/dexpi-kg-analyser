"""Equivalence of the DEXPI 2.0.1 Reference P&ID and its DEXPI 1.3 counterpart (FR-ING-014).

The 2.0.1 reference P&ID (``dexpi-2.0.1/reference_pid.xml``) is the 1.3 example C01
(``dexpi-1.3/C01V04-VER.EX01.xml``) carried over to DEXPI 2.0.1 by the DEXPI initiative. Where the
content is the same, the two readers must give the same canonical content and the same knowledge
graph edges. The comparison is made on version-neutral labels, because the IDs differ in form:

- an ID without its hyphens (``PipingNetworkSegment-1`` is ``PipingNetworkSegment1`` in 2.0.1);
- a pipe (a 1.3 centre line without an ID) by its segment and position among the segment's pipes;
- a piping node by its owner and position (``Nozzle1/node1``): node IDs are renumbered in 2.0.1;
- the metadata, the drawing and the model as such; an instrumentation loop function by its number
  (no ID in 2.0.1); an operated valve reference by its actuating system (no ID in 2.0.1).

Known, justified differences (each is asserted below, so a change shows):

- K1: 1.3 has 39 signal nodes (``InstrumentationNodePosition``) and their 39 ``HAS_NODE`` edges;
  DEXPI 2.0 has no signal nodes (amendment, R-10).
- K2: 1.3 signal lines have a ``<Connection>`` to those nodes, which gives 6 edges each of
  ``HAS_SOURCE_ITEM``, ``HAS_SOURCE_NODE``, ``HAS_TARGET_ITEM`` and ``HAS_TARGET_NODE``; a 2.0
  signal line has only its ``Source`` and ``Target`` references, which give the same
  ``HAS_LOGICAL_START`` and ``HAS_LOGICAL_END`` edges as in 1.3 (R-10).
- K3: 1.3 states the chamber-nozzle link in both directions (9 further ``ASSOCIATED_WITH`` edges
  from the chamber); 2.0.1 has only the ``Nozzle.Chamber`` (and ``TubeBundle.Chamber``) reference.
- K4: ``dexpi_class`` is the 2.0 class name: nozzles are ``ProcessNozzle`` (and other subclasses)
  where 1.3 says ``Nozzle``; pipes, piping nodes and the metadata have a class in 2.0 and none in
  the 1.3 file (R-04).
- K5: 1.3 piping nodes carry ``Type="process"``, which 2.0 has no field for (``node_type`` None,
  R-09); 1.3 piping components and off-page connectors have ``FlowIn``/``FlowOut``, which 2.0 does
  not have (R-09).
- K6: the 1.3 drawing has ``Type="PID"``; the 2.0 diagram has no type, but its data (size,
  background colour) are generic attributes.
- K7: the 1.3 ``ComponentName`` (the symbol name, such as ``GLOBE_VALVE_SHAPE``) has no plant
  property in 2.0: the symbol is a ``ShapeUsage`` of the diagram, which is graphics (R-12), so
  ``component_name`` is None.

Everything else is equal: the entity count of every kind except the signal nodes, all tags, line
numbers and other typed fields, the node positions, and every edge of the 2.0.1 graph, including
the whole piping connectivity (``CONNECTED_TO`` and ``FLOWS_TO``), is an edge of the 1.3 graph.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Any

import pytest

from conftest import FIXTURES, context_for
from dexpi_kg.kg.builder import build_graph, make_build_info
from dexpi_kg.kg.iri import node_iri
from dexpi_kg.model.canonical import CanonicalModel
from dexpi_kg.model.entities import (
    ActuatingSystem,
    DexpiModel,
    Drawing,
    InstrumentationLoopFunction,
    MetaData,
    NodeOwnerBase,
    Pipe,
    PipingNetworkSegment,
    PipingNode,
)
from dexpi_kg.model.keys import DOCUMENT_KEY
from dexpi_kg.readers import read_file
from dexpi_kg.schema import load_schema

REFERENCE_20 = FIXTURES / "public" / "dexpi-2.0.1" / "reference_pid.xml"
REFERENCE_13 = FIXTURES / "public" / "dexpi-1.3" / "C01V04-VER.EX01.xml"

Edge = tuple[str, str, str]

#: Fields that hold keys, provenance or structure; compared through the labels and edges instead.
STRUCTURAL_FIELDS = frozenset(
    {
        "key",
        "provenance",
        "generic_attributes",
        "associations",
        "contained",
        "nodes",
        "chain",
        "connection",
        "metadata",
        "drawings",
        "plant_items",
        "nozzles",
        "chambers",
        "sub_equipment",
        "segments",
        "components",
        "connector_references",
        "actuating_functions",
        "signal_generating_functions",
        "signal_conveying_functions",
        "signal_connectors",
        "actuating_electrical_functions",
    }
)
#: K4 to K6: fields whose values differ by version (checked separately below).
VERSION_FIELDS = frozenset(
    {
        "dexpi_class",
        "dexpi_class_uri",
        "node_type",
        "flow_in",
        "flow_out",
        "drawing_type",
        "component_name",
    }
)
#: The DexpiModel is compared on its own; its header differs by format (amendment, R-03).
HEADER_FIELDS = frozenset(
    {
        "schema_version",
        "application",
        "application_version",
        "originating_system",
        "originating_system_vendor",
        "originating_system_version",
        "export_date",
        "export_time",
        "units",
        "discipline",
        "is_3d",
        "project_name",
        "company_name",
    }
)


@dataclass(frozen=True)
class Side:
    """One file's model, its labels (element key -> label) and its labelled edges."""

    model: CanonicalModel
    labels: dict[str, str]
    edges: frozenset[Edge]

    def by_key(self, key: str) -> Any:
        return next(e for e in self.model.entities if e.key.value == key)

    def entity(self, label: str) -> Any:
        by_label = {value: key for key, value in self.labels.items()}
        return self.by_key(by_label[label])


def neutral_labels(model: CanonicalModel) -> dict[str, str]:
    """Version-neutral labels of the entities (see the module docstring)."""
    labels: dict[str, str] = {}
    for entity in model.all_entities():
        key = entity.key.value
        if isinstance(entity, DexpiModel):
            labels[key] = "MODEL"
        elif isinstance(entity, Drawing):
            labels[key] = "DRAWING"
        elif isinstance(entity, MetaData):
            labels[key] = "METADATA"
        elif isinstance(entity, InstrumentationLoopFunction):
            labels[key] = f"ILF:{entity.instrumentation_loop_function_number}"
        elif getattr(entity, "dexpi_class", None) == "OperatedValveReference":
            continue
        elif entity.provenance.element_id:
            labels[key] = entity.provenance.element_id.replace("-", "")
    for system in model.of_type(ActuatingSystem):
        for component in system.components:
            if getattr(model.get(component), "dexpi_class", None) == "OperatedValveReference":
                labels[component.value] = f"{labels[system.key.value]}/OperatedValveReference"
    for segment in model.of_type(PipingNetworkSegment):
        pipes = [key for key in segment.chain if isinstance(model.get(key), Pipe)]
        for index, pipe in enumerate(pipes, start=1):
            labels[pipe.value] = f"{labels[segment.key.value]}/pipe{index}"
    for owner in model.entities:
        if isinstance(owner, NodeOwnerBase):
            for index, node in enumerate(owner.nodes, start=1):
                if isinstance(model.get(node), PipingNode):
                    labels[node.value] = f"{labels[owner.key.value]}/node{index}"
    return labels


def side(path: Path) -> Side:
    result = read_file(path, context_for(path))
    assert result.status == "ok"
    assert result.model is not None
    model = result.model
    graph = build_graph(model, make_build_info(build_timestamp=None)).graph
    base = load_schema().info.base_namespace
    labels = neutral_labels(model)
    by_iri = {node_iri(base, model.document.document_key, k): v for k, v in labels.items()}
    by_iri[node_iri(base, model.document.document_key, DOCUMENT_KEY.value)] = "DOCUMENT"
    unlabelled = {
        node_iri(base, model.document.document_key, e.key.value): f"?{e.key.value}"
        for e in model.all_entities()
    }
    edges = frozenset(
        (
            edge.type,
            by_iri.get(edge.source) or unlabelled.get(edge.source, edge.source),
            by_iri.get(edge.target) or unlabelled.get(edge.target, edge.target),
        )
        for edge in graph.edges()
    )
    return Side(model=model, labels=labels, edges=edges)


@pytest.fixture(scope="module")
def v13() -> Side:
    return side(REFERENCE_13)


@pytest.fixture(scope="module")
def v20() -> Side:
    return side(REFERENCE_20)


def is_signal_node(label: str) -> bool:
    return label.startswith("InstrumentationNodePosition")


def test_every_entity_has_a_label(v13: Side, v20: Side) -> None:
    for item in (v13, v20):
        assert not [e.key for e in item.model.all_entities() if e.key.value not in item.labels]


def test_same_entities_except_the_signal_nodes(v13: Side, v20: Side) -> None:
    only_13 = set(v13.labels.values()) - set(v20.labels.values())
    only_20 = set(v20.labels.values()) - set(v13.labels.values())
    assert only_20 == set()
    assert len(only_13) == 39
    assert all(is_signal_node(label) for label in only_13)
    kinds_13 = Counter(type(e).__name__ for e in v13.model.entities)
    kinds_20 = Counter(type(e).__name__ for e in v20.model.entities)
    assert kinds_13.pop("SignalNode") == 39
    assert kinds_13 == kinds_20


def test_typed_fields_are_equal(v13: Side, v20: Side) -> None:
    """Tags, line numbers, fluid codes, numbers and node positions (K4 to K7 excepted)."""
    differences: Counter[tuple[str, str]] = Counter()
    compared = 0
    for key, label in v20.labels.items():
        if label == "MODEL":
            continue
        new = v20.by_key(key)
        old = v13.entity(label)
        assert type(old) is type(new), label
        for item in fields(new):
            if item.name in STRUCTURAL_FIELDS | VERSION_FIELDS:
                continue
            value = getattr(new, item.name)
            compared += value is not None
            if getattr(old, item.name) != value:
                differences[(type(new).__name__, item.name)] += 1
    assert compared > 200  # values present in both files and equal
    assert differences == Counter()


def test_version_field_differences_are_the_known_ones(v13: Side, v20: Side) -> None:
    differences: Counter[tuple[str, str]] = Counter()
    for key, label in v20.labels.items():
        if label == "MODEL":
            continue
        new = v20.by_key(key)
        old = v13.entity(label)
        for name in (
            "dexpi_class",
            "node_type",
            "flow_in",
            "flow_out",
            "drawing_type",
            "component_name",
        ):
            if hasattr(new, name) and getattr(old, name) != getattr(new, name):
                differences[(type(new).__name__, name)] += 1
    assert differences == Counter(
        {
            ("PipingNode", "dexpi_class"): 62,  # K4
            ("Pipe", "dexpi_class"): 29,  # K4
            ("Nozzle", "dexpi_class"): 19,  # K4
            ("MetaData", "dexpi_class"): 1,  # K4
            ("PipingNode", "node_type"): 62,  # K5
            ("PipingComponent", "flow_in"): 19,  # K5
            ("PipingComponent", "flow_out"): 8,  # K5
            ("PipeOffPageConnector", "flow_in"): 1,  # K5
            ("PipeOffPageConnector", "flow_out"): 1,  # K5
            ("Drawing", "drawing_type"): 1,  # K6
            ("Nozzle", "component_name"): 19,  # K7
            ("PipingComponent", "component_name"): 19,  # K7
            ("Equipment", "component_name"): 5,  # K7
            ("ProcessInstrumentationFunction", "component_name"): 4,  # K7
            ("ActuatingSystemComponent", "component_name"): 3,  # K7
            ("PipeOffPageConnector", "component_name"): 2,  # K7
        }
    )


def test_piping_connectivity_is_identical(v13: Side, v20: Side) -> None:
    for relationship in ("CONNECTED_TO", "FLOWS_TO", "HAS_ITEM", "HAS_PIPE", "HAS_SEGMENT"):
        old = {e for e in v13.edges if e[0] == relationship}
        new = {e for e in v20.edges if e[0] == relationship}
        assert old == new, relationship
        assert new, relationship
    assert len({e for e in v20.edges if e[0] == "CONNECTED_TO"}) == 56


def test_piping_ends_and_nodes_are_identical(v13: Side, v20: Side) -> None:
    for relationship in (
        "HAS_SOURCE_ITEM",
        "HAS_SOURCE_NODE",
        "HAS_TARGET_ITEM",
        "HAS_TARGET_NODE",
    ):
        old = {e for e in v13.edges if e[0] == relationship}
        new = {e for e in v20.edges if e[0] == relationship}
        assert new < old, relationship
        extra = old - new  # K2: the 1.3 signal-line connections
        assert len(extra) == 6, relationship
        assert all(
            source.startswith(("MeasuringLine", "SignalConveying")) for _, source, _ in extra
        )
    old_nodes = {e for e in v13.edges if e[0] == "HAS_NODE"}
    new_nodes = {e for e in v20.edges if e[0] == "HAS_NODE"}
    assert new_nodes == {e for e in old_nodes if not is_signal_node(e[2])}  # K1
    assert len(new_nodes) == 62


def test_every_2_0_edge_is_a_1_3_edge(v13: Side, v20: Side) -> None:
    assert not [e for e in v20.edges if "?" in e[1] + e[2]]
    assert v20.edges <= v13.edges
    extra = v13.edges - v20.edges
    by_type = Counter(e[0] for e in extra)
    assert by_type == Counter(
        {
            "HAS_NODE": 39,  # K1
            "HAS_SOURCE_ITEM": 6,  # K2
            "HAS_SOURCE_NODE": 6,
            "HAS_TARGET_ITEM": 6,
            "HAS_TARGET_NODE": 6,
            "ASSOCIATED_WITH": 9,  # K3
        }
    )
    assert all(e[1].startswith("Chamber") for e in extra if e[0] == "ASSOCIATED_WITH")
