"""Competency-question queries over a built knowledge graph (requirements section 7, FR-KG-010).

One function per competency question (CQ), using only the read API of :class:`KnowledgeGraph`.
Where a question needs a working definition, the function's docstring states it, as architecture
section 7 asks. Every result is a tuple sorted by IRI (or by its first field), so it is
deterministic.

Partial by design (architecture section 7): CQ-04 needs the canonical model for "segment with no
connection" (:func:`cq04_segments_without_connection`); CQ-22 joins findings that live outside the
graph; CQ-25 covers only the typed association relationships.
"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

import networkx as nx

from dexpi_kg.kg.conformance import REQUIRED_PROVENANCE
from dexpi_kg.kg.graph import KnowledgeGraph, PropertyValue
from dexpi_kg.model.canonical import CanonicalModel
from dexpi_kg.model.entities import PipingNetworkSegment
from dexpi_kg.schema.naming import check_naming
from dexpi_kg.schema.types import Schema

TERMINATOR_CLASSES = frozenset({"Nozzle", "PipeOffPageConnector", "PropertyBreak"})
TYPED_ASSOCIATIONS = (
    "INCLUDES_FUNCTION",
    "HAS_LOGICAL_START",
    "HAS_LOGICAL_END",
    "HAS_SENSING_LOCATION",
    "HAS_ACTUATING_LOCATION",
    "FULFILLED_BY",
    "REFERS_TO",
)


def _targets(graph: KnowledgeGraph, iri: str, relationship: str) -> tuple[str, ...]:
    return tuple(sorted(e.target for e in graph.out_edges(iri, relationship)))


def _sources(graph: KnowledgeGraph, iri: str, relationship: str) -> tuple[str, ...]:
    return tuple(sorted(e.source for e in graph.in_edges(iri, relationship)))


def _neighbours(graph: KnowledgeGraph, iri: str, relationship: str) -> tuple[str, ...]:
    found = {
        e.target if e.source == iri else e.source for e in graph.incident_edges(iri, relationship)
    }
    return tuple(sorted(found))


# ------------------------------------------------------------------------------- CQ-01 to 10


def cq01_unconnected_nozzles(
    graph: KnowledgeGraph, equipment: str | None = None
) -> tuple[str, ...]:
    """Nozzles of one equipment (or of all) without ``CONNECTED_TO`` and without a segment end."""
    owners = (equipment,) if equipment is not None else graph.nodes("Equipment")
    found: list[str] = []
    for owner in owners:
        for nozzle in _targets(graph, owner, "HAS_NOZZLE"):
            ends = _sources(graph, nozzle, "HAS_SOURCE_ITEM") + _sources(
                graph, nozzle, "HAS_TARGET_ITEM"
            )
            if not graph.incident_edges(nozzle, "CONNECTED_TO") and not ends:
                found.append(nozzle)
    return tuple(sorted(found))


def _actuating_reaches_valve(graph: KnowledgeGraph, function: str) -> bool:
    for system in _targets(graph, function, "FULFILLED_BY"):
        for component in _targets(graph, system, "HAS_SYSTEM_COMPONENT"):
            for target in _targets(graph, component, "REFERS_TO"):
                if graph.label(target) == "PipingComponent":
                    return True
    return False


def _function_connected(graph: KnowledgeGraph, function: str) -> bool:
    label = graph.label(function)
    if label == "ProcessSignalGeneratingFunction":
        return bool(graph.out_edges(function, "HAS_SENSING_LOCATION"))
    if label == "ActuatingFunction":
        return bool(graph.out_edges(function, "HAS_ACTUATING_LOCATION")) or (
            _actuating_reaches_valve(graph, function)
        )
    return False


def cq02_functions_without_process_connection(graph: KnowledgeGraph) -> tuple[str, ...]:
    """Process instrumentation functions without a process connection.

    Working definition: a function is connected when one of its signal generating functions has a
    sensing location, or one of its actuating functions has an actuating location or reaches an
    operated valve (``FULFILLED_BY``, ``HAS_SYSTEM_COMPONENT``, ``REFERS_TO`` to a piping
    component), or one of its signal lines has a logical start or end at such a connected function.
    """
    found: list[str] = []
    for function in graph.nodes("ProcessInstrumentationFunction"):
        parts = _targets(graph, function, "HAS_SIGNAL_GENERATING_FUNCTION") + _targets(
            graph, function, "HAS_ACTUATING_FUNCTION"
        )
        lines = _targets(graph, function, "HAS_SIGNAL_CONVEYING_FUNCTION")
        ends = [
            end
            for line in lines
            for end in (
                _targets(graph, line, "HAS_LOGICAL_START")
                + _targets(graph, line, "HAS_LOGICAL_END")
            )
        ]
        if not any(_function_connected(graph, f) for f in (*parts, *ends)):
            found.append(function)
    return tuple(sorted(found))


def cq03_source_of(graph: KnowledgeGraph, iri: str) -> Mapping[str, PropertyValue]:
    """The source element of a node or edge: file, line, XPath, element ID (when known)."""
    provenance = graph.provenance(iri)
    keys = ("sourceFile", "sourceLine", "sourceXpath", "sourceElementId")
    return {k: provenance[k] for k in keys if k in provenance}


def cq04_segments_with_missing_end(graph: KnowledgeGraph) -> tuple[tuple[str, str], ...]:
    """``(segment, "start" | "end")`` for piping segments without a source or target item."""
    found: list[tuple[str, str]] = []
    for segment in graph.nodes("PipingNetworkSegment"):
        if not graph.out_edges(segment, "HAS_SOURCE_ITEM"):
            found.append((segment, "start"))
        if not graph.out_edges(segment, "HAS_TARGET_ITEM"):
            found.append((segment, "end"))
    return tuple(found)


def cq04_segments_without_connection(model: CanonicalModel) -> tuple[str, ...]:
    """Element keys of segments with no ``<Connection>`` at all (a canonical-model query)."""
    return tuple(
        sorted(s.key.value for s in model.of_type(PipingNetworkSegment) if s.connection is None)
    )


@dataclass(frozen=True, slots=True)
class Downstream:
    """Elements reachable along ``FLOWS_TO`` (by distance, then IRI) and the unknown edges met."""

    elements: tuple[str, ...]
    direction_unknown: tuple[str, ...]


def cq05_downstream(graph: KnowledgeGraph, start: str) -> Downstream:
    """Elements downstream of ``start`` along ``FLOWS_TO``.

    ``CONNECTED_TO`` edges at a reached element (or at ``start``) without a ``FLOWS_TO`` edge in
    either direction between the same two elements are reported as direction unknown.
    """
    seen = {start}
    order: list[str] = []
    unknown: set[str] = set()
    queue: deque[str] = deque([start])
    while queue:
        current = queue.popleft()
        for edge in graph.incident_edges(current, "CONNECTED_TO"):
            other = edge.target if edge.source == current else edge.source
            directed = [
                e
                for e in graph.out_edges(current, "FLOWS_TO") + graph.in_edges(current, "FLOWS_TO")
                if other in (e.source, e.target)
            ]
            if not directed:
                unknown.add(edge.iri)
        for successor in _targets(graph, current, "FLOWS_TO"):
            if successor not in seen:
                seen.add(successor)
                order.append(successor)
                queue.append(successor)
    return Downstream(tuple(order), tuple(sorted(unknown)))


def cq06_open_line_ends(graph: KnowledgeGraph) -> tuple[tuple[str, str], ...]:
    """``(segment, element)`` for line ends without a nozzle, off-page connector or property break.

    Working definition of a declared terminator: the segment declares its source or target item, or
    the open chain end is a nozzle, pipe off-page connector or property break. An open chain end is
    a member of the segment (``HAS_ITEM`` or ``HAS_PIPE``) with fewer than two ``CONNECTED_TO``
    neighbours. A segment that declares both ends has no open end.
    """
    found: list[tuple[str, str]] = []
    for segment in graph.nodes("PipingNetworkSegment"):
        declared = bool(graph.out_edges(segment, "HAS_SOURCE_ITEM")) and bool(
            graph.out_edges(segment, "HAS_TARGET_ITEM")
        )
        if declared:
            continue
        members = _targets(graph, segment, "HAS_ITEM") + _targets(graph, segment, "HAS_PIPE")
        for member in sorted(members):
            if len(_neighbours(graph, member, "CONNECTED_TO")) < 2 and (
                graph.label(member) not in TERMINATOR_CLASSES
            ):
                found.append((segment, member))
    return tuple(found)


def _identifier_property(schema: Schema, label: str) -> str | None:
    cls = schema.get_class(label)
    return cls.identifier_property if cls is not None else None


def cq07_duplicated_identifiers(
    graph: KnowledgeGraph,
) -> tuple[tuple[str, str, str, tuple[str, ...]], ...]:
    """``(sourceFile, property, value, nodes)`` for identifier values used on more than one node."""
    groups: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for iri in graph.nodes():
        prop = _identifier_property(graph.schema, graph.label(iri))
        value = graph.properties(iri).get(prop) if prop else None
        if prop and isinstance(value, str):
            groups[(str(graph.provenance(iri)["sourceFile"]), prop, value)].append(iri)
    return tuple(
        (file, prop, value, tuple(sorted(nodes)))
        for (file, prop, value), nodes in sorted(groups.items())
        if len(nodes) > 1
    )


def cq08_untagged(graph: KnowledgeGraph) -> tuple[str, ...]:
    """Equipment, piping components and instrumentation functions without their identifier."""
    found: list[str] = []
    for label in ("Equipment", "PipingComponent", "ProcessInstrumentationFunction"):
        prop = _identifier_property(graph.schema, label)
        found.extend(n for n in graph.nodes(label) if prop not in graph.properties(n))
    return tuple(sorted(found))


def cq09_sub_networks(graph: KnowledgeGraph) -> tuple[tuple[str, ...], ...]:
    """The connected components of ``processTopology``, largest first, members sorted."""
    components = nx.connected_components(graph.projection("processTopology"))
    members = [tuple(sorted(c)) for c in components]
    return tuple(sorted(members, key=lambda c: (-len(c), c)))


def cq10_equipment_without_nozzles(graph: KnowledgeGraph) -> tuple[str, ...]:
    """Equipment without an outgoing ``HAS_NOZZLE`` edge."""
    return tuple(n for n in graph.nodes("Equipment") if not graph.out_edges(n, "HAS_NOZZLE"))


# ------------------------------------------------------------------------------ CQ-11 to 20


def cq11_orphans(graph: KnowledgeGraph) -> tuple[str, ...]:
    """Nodes with no incident edge of any type."""
    return tuple(n for n in graph.nodes() if not graph.incident_edges(n))


def cq12_high_degree(graph: KnowledgeGraph, threshold: int) -> tuple[tuple[str, int], ...]:
    """``(node, degree)`` for nodes whose degree over all types is above ``threshold``."""
    result = []
    for node in graph.nodes():
        degree = len(graph.out_edges(node)) + len(graph.in_edges(node))
        if degree > threshold:
            result.append((node, degree))
    return tuple(result)


def cq13_unused_schema_terms(graph: KnowledgeGraph) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Schema classes and relationship types without an instance.

    An abstract class counts as used when one of its subclasses has an instance.
    """
    schema = graph.schema
    used_labels = {graph.label(n) for n in graph.nodes()}
    classes = tuple(
        c.name
        for c in schema.classes
        if not any(schema.is_a(label, c.name) for label in used_labels)
    )
    used_types = {e.type for e in graph.edges()}
    relationships = tuple(r.name for r in schema.relationships if r.name not in used_types)
    return classes, relationships


def cq14_lacking_provenance(graph: KnowledgeGraph) -> tuple[str, ...]:
    """Nodes and edges that lack a required provenance field (the timestamp only when enabled)."""
    required = list(REQUIRED_PROVENANCE)
    if graph.build_info.build_timestamp is not None:
        required.append("buildTimestamp")
    everything = (*graph.nodes(), *(e.iri for e in graph.edges()))
    return tuple(
        sorted(i for i in everything if any(k not in graph.provenance(i) for k in required))
    )


def cq15_duplicate_ids(graph: KnowledgeGraph) -> tuple[tuple[str, str, tuple[str, ...]], ...]:
    """``(sourceFile, sourceElementId, nodes)`` for element IDs on more than one node of a file."""
    groups: dict[tuple[str, str], list[str]] = defaultdict(list)
    for node in graph.nodes():
        provenance = graph.provenance(node)
        if graph.label(node) in ("SourceDocument", "UnresolvedReference"):
            continue
        if "sourceElementId" in provenance:
            key = (str(provenance["sourceFile"]), str(provenance["sourceElementId"]))
            groups[key].append(node)
    return tuple(
        (file, element_id, tuple(sorted(nodes)))
        for (file, element_id), nodes in sorted(groups.items())
        if len(nodes) > 1
    )


def cq15_dangling_references(graph: KnowledgeGraph) -> tuple[str, ...]:
    """Unresolved references of the attributes ``FromID``, ``ToID`` and ``ItemID``."""
    wanted = {"FromID", "ToID", "ItemID"}
    return tuple(
        n
        for n in graph.nodes("UnresolvedReference")
        if graph.properties(n).get("referenceAttribute") in wanted
    )


def cq16_identifiers_not_matching(
    graph: KnowledgeGraph, pattern: str
) -> tuple[tuple[str, str], ...]:
    """``(node, value)`` for identifier values that do not fully match ``pattern``."""
    compiled = re.compile(pattern)
    found = []
    for node in graph.nodes():
        prop = _identifier_property(graph.schema, graph.label(node))
        value = graph.properties(node).get(prop) if prop else None
        if isinstance(value, str) and compiled.fullmatch(value) is None:
            found.append((node, value))
    return tuple(found)


METADATA_ITEMS: Mapping[str, tuple[str, ...]] = {
    "DexpiModel": (
        "originatingSystem",
        "originatingSystemVendor",
        "originatingSystemVersion",
        "exportDate",
        "exportTime",
    ),
    "MetaData": ("drawingNumber", "revisionNumber", "creationDateRepresentation"),
    "Drawing": ("drawingName", "drawingRevision"),
}


def cq17_missing_metadata(graph: KnowledgeGraph) -> tuple[tuple[str, str], ...]:
    """``(node or class, property)`` for missing drawing and plant metadata.

    A missing ``MetaData`` or ``Drawing`` node is reported as ``(class name, "")``.
    """
    found: list[tuple[str, str]] = []
    for label, items in METADATA_ITEMS.items():
        nodes = graph.nodes(label)
        if not nodes:
            found.append((label, ""))
        for node in nodes:
            found.extend((node, item) for item in items if item not in graph.properties(node))
    return tuple(sorted(found))


@dataclass(frozen=True, slots=True)
class LoopMembers:
    """The functions of a loop, their signal lines with logical ends, and the operated valves."""

    functions: tuple[str, ...]
    signal_lines: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...]
    operated_valves: tuple[str, ...]


def cq18_loop_members(graph: KnowledgeGraph, loop: str) -> LoopMembers:
    """The instrumentation functions of loop ``loop`` and how signals link them."""
    functions = _targets(graph, loop, "INCLUDES_FUNCTION")
    lines = []
    valves: set[str] = set()
    for function in functions:
        for line in _targets(graph, function, "HAS_SIGNAL_CONVEYING_FUNCTION"):
            lines.append(
                (
                    line,
                    _targets(graph, line, "HAS_LOGICAL_START"),
                    _targets(graph, line, "HAS_LOGICAL_END"),
                )
            )
        for actuating in _targets(graph, function, "HAS_ACTUATING_FUNCTION"):
            for system in _targets(graph, actuating, "FULFILLED_BY"):
                for component in _targets(graph, system, "HAS_SYSTEM_COMPONENT"):
                    valves.update(_targets(graph, component, "REFERS_TO"))
    return LoopMembers(functions, tuple(sorted(lines)), tuple(sorted(valves)))


def cq19_valves_on_segment(
    graph: KnowledgeGraph, segment: str, valve_classes: Iterable[str]
) -> tuple[str, ...]:
    """Piping components of a segment whose ``dexpiClass`` is a valve class, by ``order``.

    The valve classes come from the class tables (the subclasses of ``Valve``); the caller passes
    them, because the knowledge graph package does not read the tables.
    """
    wanted = set(valve_classes)
    items = [
        (graph.properties(e.iri)["order"], e.target)
        for e in graph.out_edges(segment, "HAS_ITEM")
        if graph.properties(e.target).get("dexpiClass") in wanted
    ]
    return tuple(target for _, target in sorted(items))


def cq20_contradicting_flow(graph: KnowledgeGraph) -> tuple[tuple[str, str], ...]:
    """Pairs of opposite ``FLOWS_TO`` edges read from segment orientation.

    Working definition: two elements with ``FLOWS_TO`` in both directions, where at least one of the
    two edges has the evidence ``segmentOrientation`` (two dual-flow edges are not a contradiction).
    """
    found = []
    for edge in graph.edges("FLOWS_TO"):
        back = [e for e in graph.out_edges(edge.target, "FLOWS_TO") if e.target == edge.source]
        for other in back:
            evidence = {
                graph.properties(edge.iri)["directionEvidence"],
                graph.properties(other.iri)["directionEvidence"],
            }
            if "segmentOrientation" in evidence and edge.iri < other.iri:
                found.append((edge.iri, other.iri))
    return tuple(found)


# ------------------------------------------------------------------------------ CQ-21 to 27


def cq21_version_and_tool(graph: KnowledgeGraph) -> tuple[Mapping[str, PropertyValue], ...]:
    """Per source document: version, file format and the generating tool."""
    result = []
    for document in graph.nodes("SourceDocument"):
        row: dict[str, PropertyValue] = {
            "sourceFile": graph.provenance(document)["sourceFile"],
            "dexpiVersion": graph.provenance(document)["dexpiVersion"],
            "fileFormat": graph.properties(document)["fileFormat"],
        }
        for model in _targets(graph, document, "HAS_MODEL"):
            properties = graph.properties(model)
            for name in (
                "originatingSystem",
                "originatingSystemVendor",
                "originatingSystemVersion",
                "schemaVersion",
                "applicationVersion",
            ):
                if name in properties:
                    row[name] = properties[name]
        result.append(row)
    return tuple(result)


def cq22_findings_for(
    graph: KnowledgeGraph, findings: Sequence[Mapping[str, object]], iri: str
) -> tuple[tuple[str, str], ...]:
    """``(ruleId, severity)`` of the findings whose ``location.iri`` is ``iri`` (partial: a join).

    Findings are not part of the graph (requirements OQ-3); this joins the findings JSON objects of
    decision record 0009 on the IRI of a node or edge of ``graph``.
    """
    if iri not in graph:
        return ()
    result = []
    for finding in findings:
        location = finding.get("location")
        if isinstance(location, Mapping) and location.get("iri") == iri:
            result.append((str(finding.get("ruleId")), str(finding.get("severity"))))
    return tuple(sorted(result))


def cq23_naming_violations(schema: Schema) -> tuple[str, ...]:
    """Names, labels and definitions of the schema that break the conventions."""
    return tuple(check_naming(schema))


def cq24_changed_iris(
    first: KnowledgeGraph, second: KnowledgeGraph
) -> tuple[tuple[str, str, str, str], ...]:
    """``(sourceFile, sourceXpath, first IRI, second IRI)`` where two builds disagree."""

    def by_source(graph: KnowledgeGraph) -> dict[tuple[str, str, str], str]:
        return {
            (
                str(graph.provenance(n)["sourceFile"]),
                str(graph.provenance(n)["sourceXpath"]),
                graph.label(n),
            ): n
            for n in graph.nodes()
        }

    left, right = by_source(first), by_source(second)
    return tuple(
        (key[0], key[1], left[key], right[key])
        for key in sorted(left.keys() & right.keys())
        if left[key] != right[key]
    )


def cq25_associations_without_inverse(graph: KnowledgeGraph) -> tuple[tuple[str, str], ...]:
    """``(edge, declaredBy)`` for typed association edges declared on one side only (partial)."""
    found = []
    for relationship in TYPED_ASSOCIATIONS:
        for edge in graph.edges(relationship):
            declared = graph.properties(edge.iri).get("declaredBy")
            if declared in ("forward", "inverse"):
                found.append((edge.iri, str(declared)))
    return tuple(sorted(found))


def cq26_bad_node_references(graph: KnowledgeGraph) -> tuple[tuple[str, str], ...]:
    """``(segment or record, reason)`` for segment ends whose node is not a fitting process node.

    Reasons: ``signalNode`` (the node is a signal node), ``notProcess`` (``nodeType`` is not
    ``process``), ``notOwned`` (the node is not owned by the segment's item at that end), and
    ``unresolved`` (an unresolved ``FromNode``, ``ToNode``, ``FlowIn`` or ``FlowOut``).
    """
    found: list[tuple[str, str]] = []
    for segment in graph.nodes("PipingNetworkSegment"):
        for node_type, item_type in (
            ("HAS_SOURCE_NODE", "HAS_SOURCE_ITEM"),
            ("HAS_TARGET_NODE", "HAS_TARGET_ITEM"),
        ):
            items = set(_targets(graph, segment, item_type))
            for node in _targets(graph, segment, node_type):
                if graph.label(node) == "SignalNode":
                    found.append((segment, "signalNode"))
                elif graph.properties(node).get("nodeType") != "process":
                    found.append((segment, "notProcess"))
                if not items & set(_sources(graph, node, "HAS_NODE")):
                    found.append((segment, "notOwned"))
    for record in graph.nodes("UnresolvedReference"):
        attribute = graph.properties(record).get("referenceAttribute")
        if attribute in ("FromNode", "ToNode", "FlowIn", "FlowOut"):
            found.append((record, "unresolved"))
    return tuple(sorted(found))


def cq27_inferred_edges(graph: KnowledgeGraph) -> tuple[str, ...]:
    """Edges whose ``origin`` is ``inferred``."""
    return tuple(e.iri for e in graph.edges() if graph.properties(e.iri)["origin"] == "inferred")
