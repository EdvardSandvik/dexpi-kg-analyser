"""GraphML export (decision record 0009, section 6; FR-EXP-002, FR-EXP-005).

The writer builds the XML as text with the standard library only. Key declarations come first,
sorted by identifier and declared once; then the graph-level metadata, the nodes in IRI order and
the edges in the order source, target, type and edge IRI. Every edge has an explicit identifier,
because a drawing graph is a multigraph. An undirected relationship type (``CONNECTED_TO``) is
written once in its stored orientation; the schema says that the type is undirected (NetworkX
refuses a per-edge ``directed="false"`` in a directed graph). Properties whose source value is a
list are schema properties of datatype ``json``: they are written as JSON text under their own
camelCase name.

Characters that XML 1.0 forbids are replaced by U+FFFD and counted. The count is written as the
graph-level item ``replacedCharacters`` when it is not zero.
"""

from __future__ import annotations

from pathlib import Path

from dexpi_kg.export.common import (
    ColumnKinds,
    Counter,
    metadata_items,
    prepare_graph,
    timestamp_of,
)
from dexpi_kg.export.options import ExportOptions, KgSchema
from dexpi_kg.export.safe_write import safe_write_text
from dexpi_kg.kg import GraphView

#: GraphML ``attr.type`` for each column kind.
ATTRIBUTE_TYPE = {"string": "string", "long": "long", "double": "double", "boolean": "boolean"}
NODE_LABEL_KEY = "label"
EDGE_TYPE_KEY = "type"


# One pass per string instead of a chain of replacements; the result is the same because the
# ampersand is the only character whose replacement text contains a character to replace.
_TEXT_TABLE = str.maketrans({"&": "&amp;", "<": "&lt;", ">": "&gt;", "\r": "&#13;"})
_ATTRIBUTE_TABLE = str.maketrans(
    {"&": "&amp;", "<": "&lt;", '"': "&quot;", "\n": "&#10;", "\r": "&#13;", "\t": "&#9;"}
)


def _text(value: str) -> str:
    return value.translate(_TEXT_TABLE)


def _attribute(value: str) -> str:
    return value.translate(_ATTRIBUTE_TABLE)


def _data(key: str, text: str, counter: Counter) -> str:
    return f'      <data key="{key}">{_text(counter.clean_xml(text))}</data>'


def serialise(view: GraphView, schema: KgSchema, options: ExportOptions) -> str:
    """The complete GraphML text for a graph."""
    timestamp = timestamp_of(view, options)
    prepared = prepare_graph(view, schema, timestamp)
    kinds: ColumnKinds = prepared.kinds
    counter = Counter()
    graph_items = metadata_items(view, schema, options)

    nodes = prepared.nodes
    edges = prepared.edges

    # Key declarations: (id, domain, attribute name, attribute type).
    declarations: dict[str, tuple[str, str, str]] = {}
    declarations[f"n_{NODE_LABEL_KEY}"] = ("node", NODE_LABEL_KEY, "string")
    declarations[f"e_{EDGE_TYPE_KEY}"] = ("edge", EDGE_TYPE_KEY, "string")
    for (scope, name), kind in kinds.kinds.items():
        prefix = "n" if scope == "node" else "e"
        declarations[f"{prefix}_{name}"] = (scope, name, ATTRIBUTE_TYPE[kind])
    for name in graph_items:
        declarations[f"g_{name}"] = ("graph", name, "string")

    body: list[str] = []
    graph_lines = [_data(f"g_{name}", value, counter) for name, value in graph_items.items()]

    for node, props in nodes:
        body.append(f"    <node id={_quoted(node.iri, counter)}>")
        body.append(_data(f"n_{NODE_LABEL_KEY}", node.label, counter))
        for name, value in props.items():
            body.append(_data(f"n_{name}", kinds.text("node", name, value), counter))
        body.append("    </node>")
    for edge, props in edges:
        body.append(
            f"    <edge id={_quoted(edge.iri, counter)} source={_quoted(edge.source, counter)}"
            f" target={_quoted(edge.target, counter)}>"
        )
        body.append(_data(f"e_{EDGE_TYPE_KEY}", edge.type, counter))
        for name, value in props.items():
            body.append(_data(f"e_{name}", kinds.text("edge", name, value), counter))
        body.append("    </edge>")

    if counter.replaced:
        declarations["g_replacedCharacters"] = ("graph", "replacedCharacters", "long")
        graph_lines.append(_data("g_replacedCharacters", str(counter.replaced), Counter()))

    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<graphml xmlns="http://graphml.graphdrawing.org/xmlns">',
    ]
    for key_id in sorted(declarations):
        domain, name, attr_type = declarations[key_id]
        lines.append(
            f'  <key id="{key_id}" for="{domain}" attr.name={_quoted(name, Counter())}'
            f' attr.type="{attr_type}"/>'
        )
    lines.append('  <graph id="G" edgedefault="directed">')
    lines.extend(graph_lines)
    lines.extend(body)
    lines.append("  </graph>")
    lines.append("</graphml>")
    return "\n".join(lines) + "\n"


def _quoted(value: str, counter: Counter) -> str:
    return f'"{_attribute(counter.clean_xml(value))}"'


def write(view: GraphView, schema: KgSchema, out_dir: Path, options: ExportOptions) -> list[Path]:
    """Write ``kg.graphml`` below ``out_dir`` and return the paths written."""
    return [safe_write_text(out_dir, "kg.graphml", serialise(view, schema, options))]
