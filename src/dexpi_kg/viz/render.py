"""Render the view data as one self-contained, offline HTML page (decision record 0010).

The page inlines the vendored Cytoscape.js, the dagre layout extension and the fcose layout
extension with its two base libraries (layout-base and cose-base) from ``vendor/``, and the viewer
from ``templates/``; it loads nothing from the network (requirement FR-VIZ-003). The view
data is embedded as JSON in a ``<script type="application/json">`` block with ``<``, ``>``, ``&``,
U+2028 and U+2029 escaped, so no string from the data can end the block or start markup
(requirement FR-VIZ-005). The page itself writes every text through ``textContent``.

The same view data always gives the same bytes: the data is sorted by the caller, the JSON is
written with sorted keys, and the colours come from a fixed palette applied to the sorted list of
the classes in the data.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from importlib import resources
from typing import Any

from dexpi_kg.schema import Schema, load_schema
from dexpi_kg.viz.navigation import navigation_script
from dexpi_kg.viz.routes import route_script
from dexpi_kg.viz.view_data import SEVERITY_ORDER

#: The Okabe-Ito palette, which is distinguishable under the common forms of colour blindness
#: (M. Okabe and K. Ito, "Color Universal Design", 2008), without black. The second round is the
#: same colours mixed 45 per cent with white and the third round mixed 35 per cent with black, so
#: that no colour repeats for up to 21 classes.
OKABE_ITO = (
    "#E69F00",  # orange
    "#56B4E9",  # sky blue
    "#009E73",  # bluish green
    "#F0E442",  # yellow
    "#0072B2",  # blue
    "#D55E00",  # vermillion
    "#CC79A7",  # reddish purple
)


def _tint(colour: str, share: float = 0.45) -> str:
    channels = [int(colour[i : i + 2], 16) for i in (1, 3, 5)]
    mixed = [round(c + (255 - c) * share) for c in channels]
    return "#" + "".join(f"{c:02X}" for c in mixed)


def _shade(colour: str, share: float = 0.35) -> str:
    channels = [int(colour[i : i + 2], 16) for i in (1, 3, 5)]
    mixed = [round(c * (1 - share)) for c in channels]
    return "#" + "".join(f"{c:02X}" for c in mixed)


#: Twenty-one fills: the palette, its tints, then its shades. A graph with more than 21 classes
#: repeats them in order (the colour key and the selection panel always name the class).
CLASS_FILLS = OKABE_ITO + tuple(_tint(c) for c in OKABE_ITO) + tuple(_shade(c) for c in OKABE_ITO)

#: The graph has "many" nodes above this number of visible nodes: the page shows a hint to zoom,
#: search, or show only the nodes with findings.
LARGE_GRAPH_NODES = 100

#: The layered layout uses the ``network-simplex`` ranker up to this number of visible nodes and the
#: much faster, a little less compact ``longest-path`` ranker above it.
RANKER_SWITCH_NODES = 1500

#: Severity is drawn by a border colour and a node shape, never by colour alone. The colours are
#: one dark-to-light red ramp (sequential scheme); the shapes get more angular with severity.
SEVERITY_COLOURS = {"critical": "#67000D", "important": "#CB181D", "minor": "#EF6548"}
SEVERITY_SHAPES = {
    "critical": "octagon",
    "important": "diamond",
    "minor": "rectangle",
    "none": "ellipse",
}

#: The class whose subclasses are the plant objects. A composition relationship whose owner (domain)
#: is one of them ties a part to its owner in the clustered view; the other compositions (from the
#: source document and the model to the model, metadata, drawing and plant items) are the header
#: level.
PLANT_OBJECT_ROOT = "ConceptualObject"

_MARKER = re.compile(r"%%([A-Z_]+)%%")


def force_layout_types(schema: Schema) -> dict[str, list[str]]:
    """The relationship types that the clustered (force directed) view treats in a special way.

    ``partOf`` lists every composition relationship type of the schema whose owner is a plant object
    (contains, has nozzle, has segment, has item, has node and the others): in the force layout they
    are short, stiff springs, so that every part settles close to its owner. ``header`` lists the
    other composition types (has model, has metadata, has drawing, has plant item): they are drawn,
    but they do not take part in the force layout, because they would tie every cluster to the model
    node. Both lists are sorted and come from the schema, not from the graph.
    """
    part_of: list[str] = []
    header: list[str] = []
    for relationship in schema.relationships:
        if not relationship.composition:
            continue
        if schema.is_a(relationship.domain, PLANT_OBJECT_ROOT):
            part_of.append(relationship.name)
        else:
            header.append(relationship.name)
    return {"partOf": sorted(part_of), "header": sorted(header)}


def class_colours(labels: list[str]) -> dict[str, str]:
    """Fill colours by class: the sorted distinct class names take the fills in order."""
    distinct = sorted(set(labels))
    return {name: CLASS_FILLS[i % len(CLASS_FILLS)] for i, name in enumerate(distinct)}


def embed_json(value: object) -> str:
    """JSON text that is safe inside a ``<script type="application/json">`` block.

    ``ensure_ascii`` turns every non-ASCII character (including U+2028 and U+2029 and lone
    surrogates) into a ``\\u`` escape; ``<``, ``>`` and ``&`` are escaped too, so the text can
    contain neither ``</script>`` nor ``<!--``.
    """
    text = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


def _asset(name: str) -> str:
    return (resources.files("dexpi_kg.viz") / name).read_text(encoding="utf-8")


def _html_escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def vendored_versions() -> dict[str, str]:
    """The versions of the vendored packages, from ``vendor/versions.json`` (one place).

    ``scripts/viz_vendor.lock.json`` pins the same versions; a test checks that they agree.
    """
    versions: dict[str, str] = json.loads(_asset("vendor/versions.json"))
    return versions


def _notices() -> str:
    """The MIT notices as one HTML comment (the licence requires the notice to be kept)."""
    versions = vendored_versions()
    parts = [
        "Third-party software inlined in this page (all under the MIT licence):",
        f"Cytoscape.js {versions['cytoscape']} (https://js.cytoscape.org)",
        _asset("vendor/cytoscape.LICENSE").strip(),
        f"cytoscape.js-dagre {versions['cytoscape-dagre']} "
        "(https://github.com/cytoscape/cytoscape.js-dagre)",
        _asset("vendor/cytoscape-dagre.LICENSE").strip(),
        f"dagre (@dagrejs/dagre {versions['@dagrejs/dagre']}, built into cytoscape.js-dagre) "
        "(https://github.com/dagrejs/dagre)",
        _asset("vendor/dagre.LICENSE").strip(),
        f"cytoscape.js-fcose {versions['cytoscape-fcose']} "
        "(https://github.com/iVis-at-Bilkent/cytoscape.js-fcose)",
        _asset("vendor/cytoscape-fcose.LICENSE").strip(),
        f"cose-base {versions['cose-base']} (https://github.com/iVis-at-Bilkent/cose-base)",
        _asset("vendor/cose-base.LICENSE").strip(),
        f"layout-base {versions['layout-base']} (https://github.com/iVis-at-Bilkent/layout-base)",
        _asset("vendor/layout-base.LICENSE").strip(),
    ]
    body = "\n\n".join(parts).replace("--", "- -")
    return f"<!--\n{body}\n-->"


def _notice(meta: Mapping[str, Any]) -> str:
    """The visible text of the filtered-view notice, written by the server so it needs no script."""
    if not meta["filtered"]:
        return ""
    if meta["filterReason"] == "mostConnected":
        reason = (
            "There are no findings"
            if meta["findingCount"] == 0
            else "No finding is attached to a node"
        )
        what = f"{reason}, so the {meta['shownNodeCount']} nodes with most connections are shown"
    else:
        what = "Only the nodes with findings and their direct neighbours are shown"
    return (
        f"Filtered view: {what} ({meta['shownNodeCount']} of {meta['totalNodeCount']} nodes, "
        f"{meta['shownEdgeCount']} of {meta['totalEdgeCount']} edges), because the graph has more "
        f"than {meta['nodeLimit']} nodes. The limit is soft: nodes with findings are always kept, "
        "so the view can hold more nodes than the limit. To see everything, raise "
        "graph_node_limit in the [output] table of the configuration file."
    )


def _hint(meta: Mapping[str, Any], *, with_button: bool = True) -> str:
    """The visible hint of a large graph (it opens on the full graph, so it says how to explore).

    ``with_button`` is false when the button "Show only nodes with findings" is left out; the text
    then does not offer that filter.
    """
    if not with_button:
        return (
            f"This graph has {meta['shownNodeCount']} nodes. Zoom with the mouse wheel or search "
            "by name or tag."
        )
    return (
        f"This graph has {meta['shownNodeCount']} nodes. Zoom with the mouse wheel, search by "
        "name or tag, or show only the nodes with findings and their neighbours."
    )


def _carries_a_finding(data: Mapping[str, Any]) -> bool:
    """Whether a node or an edge of the page data has a finding attached.

    The filter "Show only nodes with findings" keeps the nodes with findings and the end nodes of
    the edges with findings, with their neighbours; without either it would hide every node.
    """
    return any(item["findingIds"] for item in (*data["nodes"], *data["edges"]))


def bars(data: Mapping[str, Any]) -> dict[str, Any]:
    """The two bars above the graph: their texts, which is shown, whether the hint has its button.

    A page whose data is already filtered (requirement FR-VIZ-004) shows one bar,
    the notice, with the hint text added and no button (the data is already the nodes with findings
    and their neighbours, or there is no node with a finding). A large page that is not filtered
    shows the hint bar; its button "Show only nodes with findings" is left out when no node or edge
    of the page carries a finding, because the filter would then hide every node. A page with at
    most ``LARGE_GRAPH_NODES`` nodes has no hint.
    """
    meta = data["meta"]
    large = meta["shownNodeCount"] > LARGE_GRAPH_NODES
    filtered = bool(meta["filtered"])
    notice = _notice(meta)
    if large and filtered:
        # the notice already gives the node counts, so only the advice is added
        return {
            "notice": f"{notice} Zoom with the mouse wheel or search by name or tag.",
            "hint": _hint(meta, with_button=False),
            "hintShown": False,
            "button": False,
        }
    with_button = not large or _carries_a_finding(data)
    return {
        "notice": notice,
        "hint": _hint(meta, with_button=with_button),
        "hintShown": large,
        "button": with_button,
    }


def render_graph_html(data: Mapping[str, Any]) -> str:
    """The complete ``graph.html`` text for view data built by ``build_view_data``."""
    routes = data.get("routes", {})
    data = {key: value for key, value in data.items() if key != "routes"}
    labels = [node["label"] for node in data["nodes"]]
    style = {
        "classColours": class_colours(labels),
        "severities": list(SEVERITY_ORDER),
        "severityColours": SEVERITY_COLOURS,
        "shapes": SEVERITY_SHAPES,
        "rankerSwitchNodes": RANKER_SWITCH_NODES,
        "forceTypes": force_layout_types(load_schema()),
    }
    shown = bars(data)
    values = {
        "TITLE": _html_escape(f"Graph: {data['meta']['title']}"),
        "STYLE": _asset("templates/viewer.css"),
        "NOTICES": _notices(),
        "NOTICE": _html_escape(shown["notice"]),
        "HINT": _html_escape(shown["hint"]),
        "HINT_HIDDEN": "" if shown["hintShown"] else " hidden",
        "HINT_BUTTON_HIDDEN": "" if shown["button"] else " hidden",
        "NOTICE_HIDDEN": "" if data["meta"]["filtered"] else " hidden",
        "DATA": embed_json(data),
        "ROUTES": embed_json(routes),
        "STYLEDATA": embed_json(style),
        "CYTOSCAPE": _asset("vendor/cytoscape.min.js"),
        "CYTOSCAPE_DAGRE": _asset("vendor/cytoscape-dagre.min.js"),
        "LAYOUT_BASE": _asset("vendor/layout-base.js"),
        "COSE_BASE": _asset("vendor/cose-base.js"),
        "CYTOSCAPE_FCOSE": _asset("vendor/cytoscape-fcose.js"),
        "VIEWER": navigation_script() + route_script() + _asset("templates/viewer.js"),
    }
    template = _asset("templates/viewer.html")
    return _MARKER.sub(lambda match: values[match.group(1)], template)
