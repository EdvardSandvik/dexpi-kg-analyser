"""The plain data structure behind ``graph.html`` (decision record 0010, decision 3).

:func:`build_view_data` is a pure function: it turns the sorted :class:`~dexpi_kg.kg.GraphView` of a
knowledge graph and the findings report object (decision record 0009, section 2) into nested
dictionaries, lists, strings, numbers and booleans. The renderer and any later writer read only this
structure. Every key is a schema name or a findings-report name in camel case; no key is renamed on
the way.

The top level has exactly five keys: ``meta``, ``nodes``, ``edges``, ``findings`` and ``routes``
(the compact piping route data of :mod:`dexpi_kg.viz.routes`, which the page embeds in its own
block). A finding is attached to a node or an edge through its ``location.iri``; a finding without
one, or with one that names nothing in the graph, is listed but not drawn.

Above the node limit (requirement FR-VIZ-004) the structure holds only the nodes with findings and
their one-hop neighbours, and ``meta`` says so with the counts.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from dexpi_kg.config.model import DEFAULT_GRAPH_NODE_LIMIT
from dexpi_kg.export.common import clean_text
from dexpi_kg.kg import EdgeRecord, GraphView, NodeRecord, PropertyValue
from dexpi_kg.schema import Schema
from dexpi_kg.viz.routes import build_route_data

#: The default node limit of requirement FR-VIZ-004 (a project choice, provisional).
DEFAULT_NODE_LIMIT = DEFAULT_GRAPH_NODE_LIMIT

#: Finding fields that go into the view data (decision record 0010, decision 3); ``causeId``
#: since decision record 0013.
FINDING_FIELDS = (
    "findingId",
    "ruleId",
    "category",
    "severity",
    "kind",
    "title",
    "message",
    "causeId",
)

#: Node properties that are lifted to their own key of the node object, so not repeated.
_PROMOTED_NODE_PROPERTIES = frozenset({"displayName", "dexpiClass", "dexpiClassUri", "iri"})
#: Edge properties that are lifted to their own key of the edge object.
_PROMOTED_EDGE_PROPERTIES = frozenset({"origin", "iri"})

#: Severities from the most to the least severe (the same order as the configuration).
SEVERITY_ORDER = ("critical", "important", "minor")


@dataclass(frozen=True, slots=True, kw_only=True)
class VizOptions:
    """What the view data needs beyond the graph and the findings report.

    ``node_limit`` is the number of nodes above which the graph is filtered. ``include_timestamp``
    follows the run's switch (decision record 0007, section 2). ``file`` restricts the findings to
    those of one input file (a per-file graph); ``None`` keeps all of them (a combined graph, or a
    graph of a one-file run). ``title`` names the graph in the page. ``report_href`` is the relative
    link from the page to ``report.html``, or ``None`` when no report is written.
    ``source_pages`` pairs an input file (the nodes' ``sourceFile``) with the relative link from
    the page to that file's XML source page ``source.html``; a node of such a file then gets a
    link "show in XML" in its panel. ``drawing_pages`` pairs an input file with the
    relative links from the page to that file's drawing page ``drawing.html`` and side-by-side page
    ``view.html``; a node of such a file then offers them among the links of its panel.
    """

    node_limit: int = DEFAULT_NODE_LIMIT
    include_timestamp: bool = True
    file: str | None = None
    title: str = "Knowledge graph"
    report_href: str | None = None
    source_pages: tuple[tuple[str, str], ...] = ()
    drawing_pages: tuple[tuple[str, tuple[str, str]], ...] = ()


def _clean(value: PropertyValue) -> PropertyValue:
    """A property value that JSON and a UTF-8 file can carry (lone surrogates become U+FFFD)."""
    if isinstance(value, str):
        return clean_text(value)
    return value


def _pairs(
    pairs: Iterable[tuple[str, PropertyValue]], skip: frozenset[str] = frozenset()
) -> dict[str, PropertyValue]:
    return {name: value for name, value in pairs if name not in skip}


def _provenance(pairs: Iterable[tuple[str, PropertyValue]], timestamp: bool) -> dict[str, Any]:
    return {name: value for name, value in pairs if timestamp or name != "buildTimestamp"}


def _text(value: object) -> str:
    """Text that survives UTF-8 encoding: a lone surrogate becomes U+FFFD."""
    return clean_text(str(value))


def _finding_entry(finding: Mapping[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = {
        key: _text(finding[key]) for key in FINDING_FIELDS if key in finding and key != "kind"
    }
    if "kind" in finding:
        entry["kind"] = _text(finding["kind"])
    location = finding.get("location", {})
    entry["location"] = {
        key: (_text(value) if isinstance(value, str) else value)
        for key, value in sorted(location.items())
    }
    return entry


def _selected_findings(
    report: Mapping[str, Any], options: VizOptions, iris: Collection[str]
) -> list[dict[str, Any]]:
    """The findings of this graph: with a node or edge IRI in it, or (per file) of its file."""
    chosen: list[dict[str, Any]] = []
    for finding in report.get("findings", []):
        location = finding.get("location", {})
        iri = location.get("iri")
        if (
            options.file is None
            or (iri is not None and iri in iris)
            or (iri is None and location.get("file") == options.file)
        ):
            chosen.append(_finding_entry(finding))
    return sorted(chosen, key=lambda f: f["findingId"])


def _neighbour_selection(
    nodes: Sequence[NodeRecord], edges: Sequence[EdgeRecord], finding_nodes: set[str], limit: int
) -> tuple[set[str], str]:
    """The node IRIs kept above the limit, and a reason code for the notice.

    Nodes with findings are always kept, with the endpoints of edges that have findings. Their
    one-hop neighbours follow in IRI order until the limit is reached. When there is no finding at
    all, the nodes with most edges are kept instead (ties by IRI), so that the page is not empty.
    """
    if not finding_nodes:
        degree: dict[str, int] = {}
        for edge in edges:
            degree[edge.source] = degree.get(edge.source, 0) + 1
            degree[edge.target] = degree.get(edge.target, 0) + 1
        ranked = sorted((node.iri for node in nodes), key=lambda iri: (-degree.get(iri, 0), iri))
        return set(ranked[:limit]), "mostConnected"
    kept = set(finding_nodes)
    neighbours: set[str] = set()
    for edge in edges:
        if edge.source in finding_nodes and edge.target not in finding_nodes:
            neighbours.add(edge.target)
        elif edge.target in finding_nodes and edge.source not in finding_nodes:
            neighbours.add(edge.source)
    room = max(limit - len(kept), 0)
    kept.update(sorted(neighbours)[:room])
    return kept, "findingsAndNeighbours"


def _node_entry(node: NodeRecord, timestamp: bool) -> dict[str, Any]:
    properties = dict(node.properties)
    entry: dict[str, Any] = {
        "iri": node.iri,
        "label": node.label,
        "displayName": _clean(properties.get("displayName", node.iri)),
        "properties": {
            name: _clean(value)
            for name, value in _pairs(node.properties, _PROMOTED_NODE_PROPERTIES).items()
        },
        "provenance": _provenance(node.provenance, timestamp),
    }
    for key in ("dexpiClass", "dexpiClassUri"):
        if key in properties:
            entry[key] = _clean(properties[key])
    return entry


def _edge_entry(edge: EdgeRecord, timestamp: bool) -> dict[str, Any]:
    properties = dict(edge.properties)
    return {
        "iri": edge.iri,
        "source": edge.source,
        "target": edge.target,
        "type": edge.type,
        "directed": edge.directed,
        "origin": properties.get("origin", "declared"),
        "properties": {
            name: _clean(value)
            for name, value in _pairs(edge.properties, _PROMOTED_EDGE_PROPERTIES).items()
        },
        "provenance": _provenance(edge.provenance, timestamp),
    }


def build_view_data(
    view: GraphView,
    schema: Schema,
    report: Mapping[str, Any],
    options: VizOptions | None = None,
) -> dict[str, Any]:
    """The view data of one graph: ``{"meta", "nodes", "edges", "findings"}``.

    Nodes, edges and findings are sorted by their identifiers, so the result does not depend on
    the order of the input. ``report`` is the findings report object (a mapping with ``findings``);
    an empty mapping gives a graph without findings, as the ``build-kg`` command writes it.
    """
    opts = options if options is not None else VizOptions()
    timestamp = opts.include_timestamp and view.build_info.build_timestamp is not None
    all_nodes = sorted(view.nodes, key=lambda node: node.iri)
    all_edges = sorted(view.edges, key=lambda edge: edge.iri)
    node_iris = frozenset(node.iri for node in all_nodes)
    edge_by_iri = {edge.iri: edge for edge in all_edges}
    findings = _selected_findings(report, opts, node_iris | edge_by_iri.keys())

    attached: dict[str, list[str]] = {}
    for finding in findings:
        iri = finding["location"].get("iri")
        if iri is not None and (iri in node_iris or iri in edge_by_iri):
            attached.setdefault(iri, []).append(finding["findingId"])
    known = node_iris | edge_by_iri.keys()
    undrawn = sum(1 for f in findings if f["location"].get("iri") not in known)

    finding_nodes: set[str] = set()
    for iri in attached:
        if iri in node_iris:
            finding_nodes.add(iri)
        else:
            finding_nodes.update((edge_by_iri[iri].source, edge_by_iri[iri].target))

    total_nodes, total_edges = len(all_nodes), len(all_edges)
    filtered = total_nodes > opts.node_limit
    reason = "none"
    kept: set[str] | None = None
    if filtered:
        kept, reason = _neighbour_selection(all_nodes, all_edges, finding_nodes, opts.node_limit)
    nodes = [
        {**_node_entry(node, timestamp), "findingIds": sorted(attached.get(node.iri, ()))}
        for node in all_nodes
        if kept is None or node.iri in kept
    ]
    edges = [
        {**_edge_entry(edge, timestamp), "findingIds": sorted(attached.get(edge.iri, ()))}
        for edge in all_edges
        if kept is None or (edge.source in kept and edge.target in kept)
    ]

    meta: dict[str, Any] = {
        "analyserVersion": view.build_info.analyser_version,
        "dexpiVersions": sorted({document.dexpi_version for document in view.documents}),
        "filtered": filtered,
        "filterReason": reason,
        "findingCount": len(findings),
        "kgSchemaVersion": schema.version,
        "nodeLimit": opts.node_limit,
        "shownEdgeCount": len(edges),
        "shownNodeCount": len(nodes),
        "title": _text(opts.title),
        "totalEdgeCount": total_edges,
        "totalNodeCount": total_nodes,
        "undrawnFindingCount": undrawn,
    }
    if timestamp and view.build_info.build_timestamp is not None:
        meta["buildTimestamp"] = view.build_info.build_timestamp
    if opts.report_href is not None:
        meta["reportHref"] = opts.report_href
    if opts.source_pages:
        meta["sourcePages"] = {_text(file): _text(href) for file, href in opts.source_pages}
    if opts.drawing_pages:
        meta["drawingPages"] = {
            _text(file): [_text(drawing), _text(view)]
            for file, (drawing, view) in opts.drawing_pages
        }
    # the piping route data covers the whole graph, also above the node limit; the page
    # embeds it in its own block
    return {
        "meta": meta,
        "nodes": nodes,
        "edges": edges,
        "findings": findings,
        "routes": build_route_data(view, schema),
    }


def highlighted_node_count(data: Mapping[str, Any]) -> int:
    """The number of nodes that carry at least one finding (for tests and the page summary)."""
    return sum(1 for node in data["nodes"] if node["findingIds"])


def severity_counts(findings: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    """The findings per severity, most severe first."""
    return {s: sum(1 for f in findings if f["severity"] == s) for s in SEVERITY_ORDER}
