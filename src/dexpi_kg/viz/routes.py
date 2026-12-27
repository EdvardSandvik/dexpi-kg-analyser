"""The data and the shared script of the piping route finder.

A user picks one element on a piping connection as the start and another as the end (an equipment
item, a nozzle, an off page connector or any other piping item), in ``drawing.html`` or in
``graph.html``, and sees the piping route between them. :func:`build_route_data` makes the compact
data block both pages embed (as ``<script type="application/json" id="route-data">``), and
:func:`route_script` returns the one script that both pages use to search and to list the route
(``templates/routes.js``, placed in the same ``<script>`` element as ``navigation.js``).

The data holds only what the route list shows, taken from the knowledge graph:

- ``nodes``: ``[identifier suffix, kind, class index, tag, own segments]`` for every equipment
  item, every nozzle and every piping item that has a ``CONNECTED_TO`` edge, in identifier order.
  ``kind`` is ``e`` (equipment), ``n`` (nozzle), ``o`` (pipe off page connector) or ``i`` (any
  other piping item, pipes included). The class is the DEXPI class, else the knowledge graph
  class; the tag is the equipment tag, the nozzle sub tag or the piping component number
  (``""`` when there is none).
  The last entry, the indices into ``segments`` of the segments that hold the item (from
  ``HAS_ITEM`` and ``HAS_PIPE``), is present only for an item of a segment. The full identifier
  is ``prefix`` + suffix.
- ``links``: ``[a, b, segment, flow]`` for every ``CONNECTED_TO`` edge, with node indices. The
  segment is the index into ``segments`` of the segment that produced the edge (the edge's
  provenance names it; ``-1`` when none is found). ``flow`` is the direction known from
  ``FLOWS_TO``: ``0`` unknown, ``1`` from ``a`` to ``b``, ``2`` from ``b`` to ``a``, ``3`` both
  ways because the evidence is ``dualFlow``, ``4`` both ways for any other reason (the file's
  orientations contradict each other).
- ``segments``: ``[line tag, piping system line number, order evidence, tag source]`` of every
  segment that produced a link. The line tag is the DEXPI segment number, else the value of a
  generic attribute ``PipelineTag`` (tag source ``1``, not a DEXPI attribute), else ``""``. The
  order evidence is the knowledge graph property ``orderEvidence``.
- ``nozzles``: ``[equipment, nozzle]`` for every ``HAS_NOZZLE`` edge of an equipment item.
- ``connectors``: ``[node, target drawing, referenced connector number, drawing source]`` for the
  pipe off page connectors. The target drawing is the DEXPI referenced drawing number of the
  connector reference, else the value of a generic attribute of the connector with an empty name
  (drawing source ``1``, not a DEXPI attribute), else ``""``. The label text of the connector is
  not in the knowledge graph and so not used.

The same graph always gives the same bytes: everything is sorted, and the page writes the block
with :func:`dexpi_kg.viz.render.embed_json`. A graph with neither equipment nor a
``CONNECTED_TO`` link gives ``{}``; piping without equipment still gets its data, so that a
route can run between two piping items.
"""

from __future__ import annotations

import json
import os
from importlib import resources
from typing import Any

from dexpi_kg.export.common import clean_text
from dexpi_kg.kg import EdgeRecord, GraphView, NodeRecord
from dexpi_kg.schema import Schema

#: The tag property of the equipment, nozzle and piping component classes.
_TAG_PROPERTIES = {
    "Equipment": "tagName",
    "Nozzle": "subTagName",
    "PipingComponent": "pipingComponentNumber",
}


def _text(value: object) -> str:
    return clean_text(str(value)) if value is not None else ""


def _kind(label: str, schema: Schema) -> str:
    if schema.is_a(label, "Equipment"):
        return "e"
    if schema.is_a(label, "Nozzle"):
        return "n"
    if schema.is_a(label, "PipeOffPageConnector"):
        return "o"
    return "i"


def _tag(node: NodeRecord, schema: Schema) -> str:
    properties = dict(node.properties)
    for ancestor, name in _TAG_PROPERTIES.items():
        if schema.is_a(node.label, ancestor):
            return _text(properties.get(name, ""))
    return ""


#: The generic attribute of a segment that some exporters use for the full line tag; it is not a
#: DEXPI attribute.
PIPELINE_TAG = "PipelineTag"


def _generic(item: NodeRecord, name: str) -> str:
    """The value of the first generic attribute of ``item`` with exactly this name, or ``""``."""
    raw = dict(item.properties).get("genericAttributes")
    if not isinstance(raw, str):
        return ""
    try:
        attributes = json.loads(raw)
    except ValueError:  # pragma: no cover - the builder writes valid JSON
        return ""
    for attribute in attributes:
        if attribute.get("name") == name and attribute.get("value"):
            return _text(attribute["value"])
    return ""


def _where(item: NodeRecord | EdgeRecord) -> tuple[str, str]:
    """The file and the XPath of the source element of a node or an edge."""
    provenance = dict(item.provenance)
    return _text(provenance.get("sourceFile", "")), _text(provenance.get("sourceXpath", ""))


def build_route_data(view: GraphView, schema: Schema) -> dict[str, Any]:
    """The route data of a knowledge graph view (see the module text); ``{}`` if none."""
    nodes = {node.iri: node for node in view.nodes}
    equipment = {iri for iri, node in nodes.items() if schema.is_a(node.label, "Equipment")}
    if not equipment and not any(e.type == "CONNECTED_TO" for e in view.edges):
        return {}
    nozzle_links = [
        (e.source, e.target)
        for e in view.edges
        if e.type == "HAS_NOZZLE" and e.source in equipment and e.target in nodes
    ]
    connected = [e for e in view.edges if e.type == "CONNECTED_TO"]
    flows = {
        (e.source, e.target): dict(e.properties).get("directionEvidence")
        for e in view.edges
        if e.type == "FLOWS_TO"
    }

    used = set(equipment)
    used.update(nozzle for _, nozzle in nozzle_links)
    for edge in connected:
        used.update((edge.source, edge.target))
    order = sorted(used)
    index = {iri: i for i, iri in enumerate(order)}

    # the segment of an edge: the segment element named by the edge's provenance
    segment_of: dict[tuple[str, str], str] = {}
    system_line: dict[str, str] = {}
    for node in view.nodes:
        if node.label == "PipingNetworkSegment":
            segment_of[_where(node)] = node.iri
    for edge in view.edges:
        if edge.type == "HAS_SEGMENT" and edge.source in nodes:
            system_line[edge.target] = _text(dict(nodes[edge.source].properties).get("lineNumber"))
    segment_rows: dict[str, tuple[str, str, str, int]] = {}
    for iri in segment_of.values():
        properties = dict(nodes[iri].properties)
        number = _text(properties.get("segmentNumber"))
        from_attribute = 0
        if not number:
            number = _generic(nodes[iri], PIPELINE_TAG)
            from_attribute = 1 if number else 0
        segment_rows[iri] = (
            number,
            system_line.get(iri, ""),
            _text(properties.get("orderEvidence", "unknown")),
            from_attribute,
        )

    links: list[tuple[int, int, str | None, int]] = []
    for edge in connected:
        forward = (edge.source, edge.target) in flows
        backward = (edge.target, edge.source) in flows
        if forward and backward:
            # both ways: dual flow only when the file says so, else contradictory directions
            dual = (
                flows[(edge.source, edge.target)] == flows[(edge.target, edge.source)] == "dualFlow"
            )
            code = 3 if dual else 4
        else:
            code = 1 if forward else 2 if backward else 0
        links.append(
            (
                index[edge.source],
                index[edge.target],
                segment_of.get(_where(edge)),
                code,
            )
        )
    # the segment(s) each piping item belongs to (HAS_ITEM and HAS_PIPE)
    own_segments: dict[str, set[str]] = {}
    for edge in view.edges:
        if edge.type in ("HAS_ITEM", "HAS_PIPE") and edge.source in segment_rows:
            own_segments.setdefault(edge.target, set()).add(edge.source)
    used_segments = sorted(
        {s for _, _, s, _ in links if s is not None}
        | {s for iri in order for s in own_segments.get(iri, ())}
    )
    segment_index = {iri: i for i, iri in enumerate(used_segments)}

    classes = sorted(
        {_text(dict(nodes[iri].properties).get("dexpiClass") or nodes[iri].label) for iri in order}
    )
    class_index = {name: i for i, name in enumerate(classes)}
    # the leading characters the identifiers share, not whole path parts (commonpath)
    prefix = os.path.commonprefix(order)  # noqa: RUF071
    prefix = prefix[: prefix.rfind("/") + 1] if "/" in prefix else ""
    rows: list[list[Any]] = []
    for iri in order:
        node = nodes[iri]
        name = _text(dict(node.properties).get("dexpiClass") or node.label)
        row: list[Any] = [
            iri[len(prefix) :],
            _kind(node.label, schema),
            class_index[name],
            _tag(node, schema),
        ]
        mine = sorted(segment_index[s] for s in own_segments.get(iri, ()))
        if mine:
            row.append(mine)
        rows.append(row)

    references = {e.source: e.target for e in view.edges if e.type == "HAS_CONNECTOR_REFERENCE"}
    connectors = []
    for iri in order:
        if _kind(nodes[iri].label, schema) != "o":
            continue
        reference = dict(nodes[references[iri]].properties) if iri in references else {}
        drawing = _text(reference.get("referencedDrawingNumber"))
        source = 0
        if not drawing:
            drawing = _generic(nodes[iri], "")
            source = 1 if drawing else 0
        connectors.append(
            [
                index[iri],
                drawing,
                _text(reference.get("referencedConnectorNumber")),
                source,
            ]
        )

    return {
        "classes": classes,
        "connectors": connectors,
        "links": sorted(
            [a, b, -1 if s is None else segment_index[s], flow] for a, b, s, flow in links
        ),
        "nodes": rows,
        "nozzles": sorted([index[e], index[n]] for e, n in nozzle_links),
        "prefix": prefix,
        "segments": [list(segment_rows[iri]) for iri in used_segments],
    }


def route_script() -> str:
    """The shared route search and route list script (``templates/routes.js``)."""
    return (resources.files("dexpi_kg.viz") / "templates" / "routes.js").read_text(encoding="utf-8")
