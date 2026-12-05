"""Helpers shared by the graph exporters: value typing, text cleaning and the metadata items.

Decision record 0009 fixes the determinism rules and the metadata items; this module holds the
parts that Turtle, GraphML and Neo4j write alike, so that the three formats cannot drift apart.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field

from dexpi_kg.export.options import ExportOptions
from dexpi_kg.kg import EdgeRecord, GraphView, NodeRecord, PropertyValue
from dexpi_kg.schema import Schema

TOOL_NAME = "dexpi-kg-analyser"
TOOL_LICENSE = "Apache-2.0"
SPDX_PREFIX = "https://spdx.org/licenses/"
TOOL_LICENSE_IRI = f"{SPDX_PREFIX}{TOOL_LICENSE}"

#: The provenance fields written on each element in Turtle; the others are written once.
ELEMENT_PROVENANCE = ("sourceElementId", "sourceElementType", "sourceLine", "sourceXpath")

ILLEGAL_XML = re.compile("[^\x09\x0a\x0d\x20-퟿-�\U00010000-\U0010ffff]")
_SURROGATE = re.compile("[\ud800-\udfff]")
_SURROGATE_OR_NUL = re.compile("[\x00\ud800-\udfff]")
REPLACEMENT = "�"

Kind = str
"""A column kind: ``string``, ``long``, ``double`` or ``boolean``."""
_KIND_OF_DATATYPE = {
    "string": "string",
    "integer": "long",
    "decimal": "double",
    "boolean": "boolean",
    "dateTime": "string",
    "iri": "string",
    "json": "string",
}


@dataclass(slots=True)
class Counter:
    """Counts the characters that an exporter had to replace (reported, never silent)."""

    replaced: int = 0

    def clean_xml(self, text: str) -> str:
        """Replace characters that are illegal in XML 1.0 by U+FFFD."""
        cleaned, count = ILLEGAL_XML.subn(REPLACEMENT, text)
        self.replaced += count
        return cleaned

    def clean_csv(self, text: str) -> str:
        """Replace NUL and lone surrogates (not representable in a UTF-8 CSV file)."""
        cleaned, count = _SURROGATE_OR_NUL.subn(REPLACEMENT, text)
        self.replaced += count
        return cleaned


def clean_text(text: str) -> str:
    """Replace lone surrogates, which UTF-8 cannot encode, by U+FFFD."""
    return _SURROGATE.sub(REPLACEMENT, text)


def timestamp_of(view: GraphView, options: ExportOptions) -> str | None:
    """The one ``buildTimestamp`` of the run, or ``None`` when timestamps are switched off."""
    if not options.include_timestamp:
        return None
    return view.build_info.build_timestamp


def decimal_text(per_mille: int) -> str:
    """An integer per mille as a decimal with exactly three fractional digits."""
    sign = "-" if per_mille < 0 else ""
    whole, fraction = divmod(abs(per_mille), 1000)
    return f"{sign}{whole}.{fraction:03d}"


def dexpi_versions(view: GraphView) -> list[str]:
    """The DEXPI version labels of the source documents, sorted and unique."""
    return sorted({d.dexpi_version for d in view.documents})


def dexpi_versions_json(view: GraphView) -> str:
    """The DEXPI version labels as a JSON array text."""
    return json.dumps(dexpi_versions(view), separators=(",", ":"))


def element_provenance(
    provenance: Iterable[tuple[str, PropertyValue]], timestamp: str | None
) -> dict[str, PropertyValue]:
    """The provenance of an element, with the timestamp governed by the run's switch."""
    result = dict(provenance)
    if timestamp is None:
        result.pop("buildTimestamp", None)
    return result


def metadata_items(view: GraphView, schema: Schema, options: ExportOptions) -> dict[str, str]:
    """Export-level metadata under the GraphML key names of decision record 0009, section 6."""
    items = {
        "analyserVersion": view.build_info.analyser_version,
        "dexpiVersions": dexpi_versions_json(view),
        "kgSchemaVersion": schema.version,
        "toolLicense": TOOL_LICENSE,
    }
    if options.data_license is not None:
        items["dataLicense"] = options.data_license
    stamp = timestamp_of(view, options)
    if stamp is not None:
        items["buildTimestamp"] = stamp
    return dict(sorted(items.items()))


@dataclass(slots=True)
class ColumnKinds:
    """The kind of each property, by scope (``node`` or ``edge``) and name.

    The kind comes from the schema datatype. A property whose observed values do not fit the
    schema kind (an input fault kept verbatim) falls back to ``string``; a property unknown to the
    schema takes the kind of its values.
    """

    schema: Schema
    kinds: dict[tuple[str, str], Kind] = field(default_factory=dict)
    _declared_cache: dict[str, Kind | None] = field(default_factory=dict)
    _fitted: dict[tuple[str, Kind], Kind] = field(default_factory=dict)

    def _declared(self, name: str) -> Kind | None:
        if name not in self._declared_cache:
            prop = self.schema.get_property(name)
            self._declared_cache[name] = (
                None if prop is None else _KIND_OF_DATATYPE.get(prop.datatype, "string")
            )
        return self._declared_cache[name]

    def observe(self, scope: str, name: str, value: PropertyValue) -> None:
        """Take one value into account."""
        key = (scope, name)
        actual = _kind_of_value(value)
        fit_key = (name, actual)
        fitted = self._fitted.get(fit_key)
        if fitted is None:
            fitted = self._fitted[fit_key] = self._fit(name, value)
        current = self.kinds.get(key)
        if current is None:
            self.kinds[key] = fitted
        elif current != fitted:
            self.kinds[key] = "string"

    def _fit(self, name: str, value: PropertyValue) -> Kind:
        declared = self._declared(name)
        actual = _kind_of_value(value)
        if declared is None:
            return actual
        if declared == actual or (declared == "double" and actual == "long"):
            return declared
        return "string"

    def kind(self, scope: str, name: str) -> Kind:
        """The kind of a property in a scope."""
        return self.kinds.get((scope, name), "string")

    def text(self, scope: str, name: str, value: PropertyValue) -> str:
        """The text of a value in the format of its column kind."""
        kind = self.kind(scope, name)
        if kind == "boolean":
            return "true" if value else "false"
        if kind == "double" and isinstance(value, int) and name == "confidence":
            return decimal_text(value)
        return str(value)


def _kind_of_value(value: PropertyValue) -> Kind:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "long"
    return "string"


def node_properties(node: NodeRecord, timestamp: str | None) -> dict[str, PropertyValue]:
    """All properties of a node, provenance included, by name."""
    merged: dict[str, PropertyValue] = dict(node.properties)
    merged.update(element_provenance(node.provenance, timestamp))
    return dict(sorted(merged.items()))


def edge_properties(edge: EdgeRecord, timestamp: str | None) -> dict[str, PropertyValue]:
    """All properties of an edge, provenance included, by name."""
    merged: dict[str, PropertyValue] = dict(edge.properties)
    merged.update(element_provenance(edge.provenance, timestamp))
    return dict(sorted(merged.items()))


def column_kinds(view: GraphView, schema: Schema, timestamp: str | None) -> ColumnKinds:
    """Scan the whole view once and fix the kind of every node and edge property."""
    kinds = ColumnKinds(schema)
    for node in view.nodes:
        for name, value in node_properties(node, timestamp).items():
            kinds.observe("node", name, value)
    for edge in view.edges:
        for name, value in edge_properties(edge, timestamp).items():
            kinds.observe("edge", name, value)
    return kinds


def sorted_edges(view: GraphView) -> list[EdgeRecord]:
    """Edges in the order of decision record 0009: source, target, type, edge IRI."""
    return sorted(view.edges, key=lambda e: (e.source, e.target, e.type, e.iri))


@dataclass(slots=True, weakref_slot=True)
class PreparedGraph:
    """What the property exporters (GraphML and Neo4j) both need from one view.

    ``nodes`` are in the order of ``view.nodes`` and ``edges`` in :func:`sorted_edges` order, each
    with its property dictionary (provenance included); ``kinds`` is the column kinds scanned over
    all of them.
    """

    view: GraphView
    schema: Schema
    timestamp: str | None
    kinds: ColumnKinds
    nodes: list[tuple[NodeRecord, dict[str, PropertyValue]]]
    edges: list[tuple[EdgeRecord, dict[str, PropertyValue]]]


#: The one-slot cache of the exports of the running scope; ``None`` outside :func:`prepared_scope`.
#: A context variable, so that threads and asynchronous tasks do not share a slot.
_PREPARED: ContextVar[list[PreparedGraph] | None] = ContextVar("dexpi_kg_prepared", default=None)


@contextmanager
def prepared_scope() -> Iterator[None]:
    """Let the exporters inside the block share one :class:`PreparedGraph` per graph.

    The slot is emptied when the block ends, so that no prepared graph (every node's and edge's
    property dictionaries) outlives the export that needed it. Outside a scope
    :func:`prepare_graph` computes its result afresh and keeps nothing.
    """
    token = _PREPARED.set([])
    try:
        yield
    finally:
        _PREPARED.reset(token)


def prepare_graph(view: GraphView, schema: Schema, timestamp: str | None) -> PreparedGraph:
    """The prepared form of ``view``, computed once and shared by the exporters of one scope.

    Inside :func:`prepared_scope` the last result is kept, so the second exporter reuses the scan
    of the first (measured at 50 000 plant items). The view is immutable, so a result
    for the same view, schema and timestamp is always the same.
    """
    slot = _PREPARED.get()
    if slot:
        held = slot[0]
        if held.view is view and held.schema is schema and held.timestamp == timestamp:
            return held
        slot.clear()
    nodes = [(n, node_properties(n, timestamp)) for n in view.nodes]
    edges = [(e, edge_properties(e, timestamp)) for e in sorted_edges(view)]
    kinds = ColumnKinds(schema)
    for _, props in nodes:
        for name, value in props.items():
            kinds.observe("node", name, value)
    for _, props in edges:
        for name, value in props.items():
            kinds.observe("edge", name, value)
    prepared = PreparedGraph(view, schema, timestamp, kinds, nodes, edges)
    if slot is not None:
        slot.append(prepared)
    return prepared
