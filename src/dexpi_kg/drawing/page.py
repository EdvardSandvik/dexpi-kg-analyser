"""The page ``drawing.html``: the drawing with pan, zoom and a highlight from ``#node=``.

Architecture decision record 0012, decisions 2, 7, 8 and 9. One self-contained page: the SVG of
:func:`~dexpi_kg.drawing.svg.render_svg` inline (without the namespace declaration, so the page
holds no web address), inline CSS, a small inline script and the page data as JSON in a
``<script type="application/json">`` block, escaped as ``graph.html`` does
(:func:`dexpi_kg.viz.render.embed_json`). The script uses no ``eval``, no ``new Function`` and no
event handler attributes, so it runs under a Content-Security-Policy that allows the inline script
by its hash. Every string the script shows goes through ``textContent``.

The fragment ``#node=<identifier>`` names a knowledge graph node (or edge) by its identifier, as
``graph.html`` reads it. The page maps the node to the Proteus ``ID`` of its source element (its
``sourceElementId``, through :meth:`KnowledgeGraph.source_index`), then to where that element is
drawn (:class:`~dexpi_kg.drawing.model.Located`). Neighbours within two steps come from the
knowledge graph; the header compositions (has model, has metadata, has drawing, has plant item)
are left out, because through the model node they would make every element a neighbour.

The same input always gives the same bytes: the data is sorted, the JSON is written with sorted
keys, numbers are written by :func:`~dexpi_kg.drawing.svg.number`.
"""

from __future__ import annotations

import colorsys
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from dexpi_kg.drawing.details import describe_nodes, pack_attribute_names, source_file
from dexpi_kg.drawing.model import DrawingModel, Located
from dexpi_kg.drawing.reader import read_drawing_file
from dexpi_kg.drawing.svg import CROSS_COLOUR, Frame, escape, number, render_svg
from dexpi_kg.export.common import clean_text
from dexpi_kg.export.safe_write import safe_write_text
from dexpi_kg.kg import KnowledgeGraph
from dexpi_kg.viz.navigation import links_html, navigation_script
from dexpi_kg.viz.render import SEVERITY_COLOURS, embed_json, force_layout_types
from dexpi_kg.viz.routes import build_route_data, route_script
from dexpi_kg.viz.view_data import FINDING_FIELDS, SEVERITY_ORDER

DRAWING_FILE = "drawing.html"

#: A borrowed location (label, children, parent, associated) whose box covers more than this share
#: of the sheet area is treated as "cannot be located": a highlight over most of the sheet shows
#: nothing (practice; on the public files it drops the plant sections of C02V03, 29 %, and C03V04,
#: 56 %, and the area of C03V04, 56 %). An element's own geometry is always kept.
LARGE_BORROWED_SHARE = 0.25
#: The colour of the element in focus when it has no finding (the accent colour of ``graph.html``).
NO_FINDING_COLOUR = "#0072B2"
#: The notice of a file without graphics (architecture decision record 0012, decision 2).
NO_GRAPHICS_NOTICE = (
    "This file contains no drawing information (no Proteus graphics). Nothing to show."
)
#: The notice of a DEXPI XML file (DEXPI 2.0) without a Diagram.
NO_DIAGRAM_NOTICE = (
    "This file contains no drawing information (no Diagram in this DEXPI XML file). Nothing to "
    "show."
)
#: The notice of a file whose graphics the view does not read (``{file_format}``: its
#: serialisation). The view reads Proteus graphics and the Diagram of DEXPI XML files.
NOT_READ_NOTICE = (
    "The drawing view reads Proteus graphics and DEXPI XML diagrams only, so the graphics of this "
    "file ({file_format}) are not shown. The knowledge graph, the findings and the graph page do "
    "not depend on them."
)
#: How many element names the "shown at the position of" note and the lists name at most.
NAMES_SHOWN = 5
#: A sheet darker than this relative luminance gets the "Light sheet" switch (practice).
DARK_SHEET_LIMIT = 0.2
#: The contrast ratio against white a colour keeps on the light sheet: 4.5 to 1, the minimum for
#: text in the Web Content Accessibility Guidelines 2.1 (success criterion 1.4.3), because most of
#: a drawing is thin lines and small text.
LIGHT_SHEET_CONTRAST = 4.5
#: The highest relative luminance with that contrast against white: (1.05 / 4.5) - 0.05.
LIGHT_SHEET_LIMIT = 1.05 / LIGHT_SHEET_CONTRAST - 0.05

_MARKER = re.compile(r"%%([A-Z_]+)%%")
_COLOUR = re.compile(r"#[0-9a-f]{6}")
_BORROWED_PHRASE = {
    "label": "its label",
    "children": "its parts",
    "parent": "its parent",
    "associated": "the items associated with it",
}


@dataclass(frozen=True, slots=True, kw_only=True)
class PageOptions:
    """What the page needs beyond the drawing, the graph and the findings.

    ``title`` names the page; ``report_href`` and ``graph_href`` are relative links to
    ``report.html`` and ``graph.html`` (the graph link carries the same fragment), or ``None``.
    ``source_href`` is the relative link to the file's XML source page ``source.html``, or ``None``
    when it is not written; the header link and the element's "show in XML" link then carry the
    fragment of the element in focus. ``view_href`` is the relative link to the side-by-side page
    ``view.html``, or ``None``. The header, every element in focus and every finding offer the links
    to the same element in the other views (:mod:`dexpi_kg.viz.navigation`).
    """

    title: str = "Drawing"
    report_href: str | None = None
    graph_href: str | None = None
    source_href: str | None = None
    view_href: str | None = None


def _pages(options: PageOptions) -> dict[str, str]:
    """The view pages relative to the drawing page; the views not written are left out."""
    pages = {
        "report": options.report_href,
        "graph": options.graph_href,
        "drawing": DRAWING_FILE,
        "view": options.view_href,
        "source": options.source_href,
    }
    return {key: _text(value) for key, value in pages.items() if value}


def _text(value: object) -> str:
    return clean_text(str(value))


def _html(text: str) -> str:
    return escape(clean_text(text))


def _asset(name: str) -> str:
    return (resources.files("dexpi_kg.drawing") / "templates" / name).read_text(encoding="utf-8")


def is_located(located: Located, sheet_area: float) -> bool:
    """Whether the page can show the element: it has a box, and a borrowed box is not too large."""
    if located.box is None:
        return False
    if located.how == "own" or sheet_area <= 0:
        return True
    return located.box.width * located.box.height <= LARGE_BORROWED_SHARE * sheet_area


def _names(names: Sequence[str]) -> str:
    shown = ", ".join(names[:NAMES_SHOWN])
    rest = len(names) - NAMES_SHOWN
    return f"{shown} and {rest} more" if rest > 0 else shown


def shown_at_note(located: Located) -> str:
    """The "shown at the position of …" note of a borrowed location, or ``""``."""
    if located.how not in _BORROWED_PHRASE:
        return ""
    return f"Shown at the position of {_BORROWED_PHRASE[located.how]}: {_names(located.via)}."


def luminance(colour: str) -> float:
    """The relative luminance of ``#rrggbb`` (Web Content Accessibility Guidelines 2.1)."""

    def channel(part: str) -> float:
        value = int(part, 16) / 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    red, green, blue = (channel(colour[i : i + 2]) for i in (1, 3, 5))
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _hex(red: float, green: float, blue: float) -> str:
    return "#{:02x}{:02x}{:02x}".format(*(round(255 * value) for value in (red, green, blue)))


def light_colour(colour: str) -> str:
    """``colour`` as drawn on a white sheet: unchanged when it already stands out against white
    (contrast ratio at least :data:`LIGHT_SHEET_CONTRAST`), black when it is nearly grey, and
    otherwise the same hue and saturation made darker until it stands out."""
    if luminance(colour) <= LIGHT_SHEET_LIMIT:
        return colour
    red, green, blue = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    hue, lightness, saturation = colorsys.rgb_to_hls(red, green, blue)
    if saturation < 0.15:
        return "#000000"
    steps = round(lightness * 100)
    for step in range(steps, -1, -1):
        darker = _hex(*colorsys.hls_to_rgb(hue, step / 100, saturation))
        if luminance(darker) <= LIGHT_SHEET_LIMIT:
            return darker
    return "#000000"


def has_dark_sheet(model: DrawingModel) -> bool:
    """Whether the file declares a dark sheet, so that the page offers the "Light sheet" switch."""
    return model.has_graphics and luminance(model.sheet.background) < DARK_SHEET_LIMIT


def light_colours(model: DrawingModel) -> dict[str, str]:
    """The colours to swap for the "Light sheet" switch, or ``{}`` when the sheet is already light.

    Files exported from some drawing tools declare a dark sheet and
    bright lines meant for it; on a white sheet those lines would be nearly invisible. Only the
    colours that change are listed.
    """
    if not has_dark_sheet(model):
        return {}
    used = {item.primitive.style.colour for item in model.items if item.primitive is not None}
    used.update(p.style.colour for entry in model.catalogue.values() for p in entry)
    swaps = {c: light_colour(c) for c in sorted(used) if _COLOUR.fullmatch(c)}
    return {c: swapped for c, swapped in swaps.items() if swapped != c}


def _finding_entry(finding: Mapping[str, Any]) -> dict[str, Any]:
    return {key: _text(finding[key]) for key in FINDING_FIELDS if key in finding}


def _element_data(model: DrawingModel) -> tuple[dict[str, Any], list[Located]]:
    """The located elements in SVG coordinates, and the elements that cannot be located."""
    frame = Frame.of(model.sheet.box)
    area = model.sheet.box.width * model.sheet.box.height
    located: dict[str, Any] = {}
    unlocated: list[Located] = []
    for element in model.elements:
        if not model.has_graphics or not is_located(element, area):
            unlocated.append(element)
            continue
        assert element.box is not None
        box = frame.box(element.box)
        located[element.element_id] = {
            "tag": _text(element.tag),
            "how": element.how,
            "box": [number(box.min_x), number(box.min_y), number(box.width), number(box.height)],
            "draw": [_text(v) for v in (element.via if element.how != "own" else ())]
            or [_text(element.element_id)],
            "note": _text(shown_at_note(element)),
        }
    return located, unlocated


def _graph_data(
    graph: KnowledgeGraph | None,
    report: Mapping[str, Any],
    model: DrawingModel | None = None,
    *,
    compact: bool = False,
) -> dict[str, Any]:
    """Nodes, their Proteus ``ID``, the adjacency without header edges, the findings and the
    description of each node (``details``, :mod:`dexpi_kg.drawing.details`).

    ``compact`` (a model without graphics): nothing can be drawn or highlighted, so
    only what the side panel shows is kept (see :func:`_compact`).
    """
    if graph is None:
        return {
            "nodes": [],
            "ids": [],
            "adjacency": [],
            "edges": {},
            "findings": {},
            "details": [],
            "attributeNames": [],
        }
    nodes = list(graph.nodes())
    index = {iri: i for i, iri in enumerate(nodes)}
    ids = [""] * len(nodes)
    by_element_id = {} if compact else graph.source_index().by_element_id  # nothing drawn: none
    for element_id, iris in sorted(by_element_id.items()):
        for iri in iris:
            if iri in index:
                ids[index[iri]] = _text(element_id)
    header = set(force_layout_types(graph.schema)["header"])
    neighbours: list[set[int]] = [set() for _ in nodes]
    edge_ends: dict[str, list[int]] = {}
    for edge in graph.edges():
        if edge.source not in index or edge.target not in index:
            continue
        source, target = index[edge.source], index[edge.target]
        edge_ends[edge.iri] = [source, target]
        if edge.type in header or source == target:
            continue
        neighbours[source].add(target)
        neighbours[target].add(source)
    findings: dict[str, list[dict[str, Any]]] = {}
    used_edges: dict[str, list[int]] = {}
    for finding in report.get("findings", []):
        iri = finding.get("location", {}).get("iri")
        if iri in index or iri in edge_ends:
            findings.setdefault(_text(iri), []).append(_finding_entry(finding))
            if iri in edge_ends:
                used_edges[_text(iri)] = edge_ends[iri]
    for entries in findings.values():
        entries.sort(key=lambda f: f.get("findingId", ""))
    if compact:
        return _compact(graph, model, nodes, used_edges, findings)
    details = describe_nodes(graph, model, nodes)
    return {
        "nodes": [_text(iri) for iri in nodes],
        "ids": ids,
        "adjacency": [sorted(n) for n in neighbours],
        "edges": used_edges,
        "findings": findings,
        "details": details,
        "attributeNames": pack_attribute_names(details),
        "pipes": _pipes(graph, index, ids),
    }


def _pipes(graph: KnowledgeGraph, index: Mapping[str, int], ids: Sequence[str]) -> list[list[Any]]:
    """``[pipe node index, Proteus ID of its segment]``: a pipe is drawn as the centre line of the
    segment that holds it (it has no ``ID`` of its own)."""
    pairs = []
    for edge in graph.edges():
        if edge.type != "HAS_PIPE" or edge.source not in index or edge.target not in index:
            continue
        segment_id = ids[index[edge.source]]
        if segment_id and not ids[index[edge.target]]:
            pairs.append([index[edge.target], segment_id])
    return sorted(pairs)


#: The finding fields the side panel shows; a page without graphics keeps only these.
PANEL_FIELDS = ("findingId", "severity", "ruleId", "title", "message")


def _compact(
    graph: KnowledgeGraph,
    model: DrawingModel | None,
    nodes: Sequence[str],
    used_edges: Mapping[str, list[int]],
    findings: Mapping[str, list[dict[str, Any]]],
) -> dict[str, Any]:
    """The graph data of a page without graphics: only what the side panel can show.

    The findings are keyed by node or edge identifier, so the node list holds only the two ends
    of each edge with findings (whose findings the panel adds), there are no Proteus ``ID`` values
    (nothing is drawn) and every finding keeps only :data:`PANEL_FIELDS`. The descriptions
    (``details``) are keyed by node identifier, for the nodes with findings and the ends of the
    edges with findings, and carry the Proteus ``ID`` themselves.
    """
    keep = sorted({i for ends in used_edges.values() for i in ends})
    new_index = {old: new for new, old in enumerate(keep)}
    described = sorted({nodes[i] for i in keep} | (set(findings) & set(nodes)))
    details = describe_nodes(graph, model, described, with_id=True)
    return {
        "attributeNames": pack_attribute_names(details),
        "details": dict(zip((_text(iri) for iri in described), details, strict=True)),
        "nodes": [_text(nodes[i]) for i in keep],
        "ids": [],
        "adjacency": [[] for _ in keep],
        "edges": {iri: [new_index[i] for i in ends] for iri, ends in used_edges.items()},
        "findings": {
            iri: [{k: f[k] for k in PANEL_FIELDS if k in f} for f in entries]
            for iri, entries in findings.items()
        },
    }


def build_page_data(
    model: DrawingModel,
    graph: KnowledgeGraph | None,
    report: Mapping[str, Any],
    options: PageOptions,
) -> dict[str, Any]:
    """The JSON data the page script reads (sorted, plain data)."""
    located, _ = _element_data(model)
    frame = Frame.of(model.sheet.box)
    return {
        "meta": {
            "title": _text(options.title),
            "hasGraphics": model.has_graphics,
            "problem": _text(model.problem),
            "sheet": [number(frame.width), number(frame.height)],
            "graphHref": _text(options.graph_href or ""),
            "sourceHref": _text(options.source_href or ""),
            "pages": _pages(options),
            "file": source_file(graph),
            "darkSheet": has_dark_sheet(model),
            "lightColours": light_colours(model),
        },
        "elements": located,
        "severities": list(SEVERITY_ORDER),
        "severityColours": {k: v.lower() for k, v in SEVERITY_COLOURS.items()},
        "noFindingColour": NO_FINDING_COLOUR.lower(),
        **_graph_data(graph, report, model, compact=not model.has_graphics),
    }


def notice_text(model: DrawingModel) -> str:
    """The notice above the drawing: unreadable file, no graphics (with counts), or nothing."""
    if model.problem:
        return f"The file could not be read, so there is no drawing to show: {model.problem}"
    if model.not_read:
        return NOT_READ_NOTICE.format(file_format=model.not_read)
    if model.has_graphics:
        return ""
    no_graphics = NO_DIAGRAM_NOTICE if model.source_format == "dexpiXml" else NO_GRAPHICS_NOTICE
    counts = Counter(element.tag for element in model.elements)
    if not counts:
        return f"{no_graphics} The file lists no element with an identifier."
    listed = ", ".join(
        f"{n} {tag}" for tag, n in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    )
    return (
        f"{no_graphics} The file lists {len(model.elements)} elements with an identifier "
        f"({listed}); none of them can be shown on a drawing."
    )


def _list_items(lines: Sequence[str]) -> str:
    return "".join(f"<li>{_html(line)}</li>" for line in lines)


def _unlocated_section(model: DrawingModel, unlocated: Sequence[Located]) -> str:
    if not model.has_graphics:
        return ""
    if not unlocated:
        return "<p class='muted'>Every element with an identifier can be located.</p>"
    lines = [
        f"{element.element_id} ({element.tag})"
        + (
            ""
            if element.box is None
            else ": its borrowed position covers more than a quarter of the sheet"
        )
        for element in unlocated
    ]
    return (
        f"<details><summary>Elements that cannot be located ({len(unlocated)})</summary>"
        "<p class='muted'>Selecting one of these shows the whole sheet.</p>"
        f"<ul id='unlocated'>{_list_items(lines)}</ul></details>"
    )


def _not_drawn_section(model: DrawingModel) -> str:
    if not model.not_drawn:
        if model.problem:
            return "<p class='muted'>The file could not be read, so nothing is drawn.</p>"
        if model.not_read:
            return (
                "<p class='muted'>The graphics of this file are not read, so nothing is drawn.</p>"
            )
        if not model.has_graphics:
            return "<p class='muted'>The file has no graphics, so nothing is drawn.</p>"
        return "<p class='muted'>Everything in the file's graphics is drawn.</p>"
    lines = [f"{reason}: {count}" for reason, count in model.not_drawn]
    return (
        f"<details open><summary>Not drawn or drawn simplified ({len(lines)})</summary>"
        f"<ul id='not-drawn'>{_list_items(lines)}</ul></details>"
    )


def _swatch(body: str) -> str:
    """A small inline picture for the legend (HTML-inline SVG, no namespace, no web address)."""
    return (
        '<svg class="swatch" viewBox="0 0 24 14" width="24" height="14" aria-hidden="true">'
        f"{body}</svg>"
    )


def _sample(colour: str, opacity: str = "1") -> str:
    return _swatch(
        f'<path d="M2 11 L9 3 L15 9 L22 3" fill="none" stroke="{colour}" stroke-width="1.6" '
        f'opacity="{opacity}"/>'
    )


def legend_section() -> str:
    """The legend of the marks the page can show (collapsed)."""
    cross = _swatch(
        f'<g stroke="{CROSS_COLOUR}" stroke-width="1.6"><line x1="7" y1="2" x2="17" y2="12"/>'
        '<line x1="7" y1="12" x2="17" y2="2"/></g>'
    )
    box = _swatch(
        f'<rect x="2" y="2" width="20" height="10" fill="none" stroke="{NO_FINDING_COLOUR}" '
        'stroke-width="1.6" stroke-dasharray="3 2"/>'
    )
    severities = "".join(
        f"<li>{_sample(SEVERITY_COLOURS[name].lower())} {name}</li>" for name in SEVERITY_ORDER
    )
    rows = [
        (
            cross,
            "Magenta cross: a symbol whose name is not in the file's shape catalogue, on an "
            "element that has no lines or texts of its own. It marks where the symbol is placed. "
            "An element with lines or texts of its own is drawn by those, without a cross.",
        ),
        (
            _swatch(
                '<rect x="7" y="2" width="10" height="10" fill="none" stroke="#000000" '
                'stroke-width="1.2" stroke-dasharray="2 1.5"/>'
            ),
            "Small dotted box: an element whose symbol in the shape catalogue has no geometry, so "
            "nothing is drawn for it. The box sits where the symbol is placed; it is invisible "
            "until the element is in focus, a neighbour or on a path, but it can be clicked. Such "
            'elements are counted under "Not drawn or drawn simplified".',
        ),
        (
            box,
            "Dashed box: around the element in focus, in the colour of its most severe finding. "
            "It pulses briefly when the focus changes, and two dashed lines through it to the "
            "edges of the sheet show where it is, then fade.",
        ),
        (
            _swatch(
                '<path d="M2 11 L9 3 L15 9 L22 3" fill="none" '
                f'stroke="{NO_FINDING_COLOUR.lower()}" stroke-width="5" opacity="0.4"/>'
            ),
            "Wide outline: the lines and texts of the element in focus, so that it can be found at "
            "any zoom.",
        ),
        (
            _sample(NO_FINDING_COLOUR.lower()),
            "Coloured drawing: the element in focus, in the colour of its most severe finding, or "
            "blue when it has none.",
        ),
        (
            _sample("#56b4e9", "0.5"),
            "Sky blue halo (while an element is in focus): behind its neighbours within two steps "
            "in the knowledge graph, which keep their own colours.",
        ),
        (
            _sample("#e69f00"),
            "Amber drawing: the elements of the shortest path found by the path finder of the "
            "graph pane (side-by-side view), or the piping route between two elements on a piping "
            'connection set with "Route starts here" and "Route ends here" (the start is outlined '
            "in bluish green and the end in reddish purple, each with its word). The list of the "
            "route is in the panel on the right.",
        ),
        (
            _sample("#000000"),
            "Bold drawing: what is highlighted (the element in focus, its neighbours, a path or a "
            "route) has a wide halo at every zoom level, the focus widest, then the path and the "
            "route (amber, with the centre lines of its pipes), then the neighbours; the rest of "
            "the sheet keeps its normal look. Without a focus the "
            "drawing is shown in the file's own colours. A file that declares a dark sheet gets "
            'a "Light sheet" button: it draws the sheet white and darkens the colours that would '
            'be hard to see on white (keeping their hue); "File colours" switches back.',
        ),
    ]
    items = "".join(f"<li>{picture} {_html(text)}</li>" for picture, text in rows)
    return (
        "<details id='legend'><summary>What the marks mean</summary>"
        f"<ul class='legend'>{items}</ul>"
        "<p class='muted'>Severity colours of the element in focus and its box:</p>"
        f"<ul class='legend'>{severities}<li>{_sample(NO_FINDING_COLOUR.lower())} no finding</li>"
        "</ul></details>"
    )


def _route_data(model: DrawingModel, graph: KnowledgeGraph | None) -> dict[str, Any]:
    """The piping route data of the page; none without a graph or without graphics."""
    if graph is None or not model.has_graphics:
        return {}
    return build_route_data(graph.view(), graph.schema)


#: The identifier row of the element panel, as the page script writes it for a Proteus file.
PROTEUS_ID_ROW = "rows.push(['Proteus ID', t.id || 'none']);"
#: The same row for a DEXPI XML file, whose identifiers are the ids of its objects.
DEXPI_XML_ID_ROW = "rows.push(['DEXPI XML id', t.id || 'none']);"


def page_script(model: DrawingModel) -> str:
    """The page script; for a DEXPI XML file the panel names the identifier "DEXPI XML id".

    The label is replaced in the script text rather than passed in the page data, so that the page
    of a Proteus file stays byte-identical (record 0012, amendment of 2026-12-20).
    """
    script = _asset("drawing.js")
    if model.source_format != "dexpiXml":
        return script
    if PROTEUS_ID_ROW not in script:  # pragma: no cover - guarded by the tests
        raise ValueError("drawing.js no longer writes the Proteus ID row")
    return script.replace(PROTEUS_ID_ROW, DEXPI_XML_ID_ROW)


def render_drawing_page(
    model: DrawingModel,
    graph: KnowledgeGraph | None,
    report: Mapping[str, Any] | None = None,
    options: PageOptions | None = None,
) -> str:
    """The complete ``drawing.html`` text."""
    opts = options if options is not None else PageOptions()
    data = build_page_data(model, graph, report or {}, opts)
    _, unlocated = _element_data(model)
    svg = render_svg(model, standalone=False)
    # the marks of the element in focus: a wide outline on its own primitives (copies
    # filled in by the script), the dashed box, and two lines through it to the sheet edges; below
    # them the light outline of the element under the mouse pointer
    overlay = (
        '<g class="overlay"><g id="hover-halo"></g><g id="path-halo"></g><g id="focus-halo"></g>'
        '<g id="route-marks"></g>'
        '<line id="cross-h" class="cross" x1="0" y1="0" x2="0" y2="0" visibility="hidden"/>'
        '<line id="cross-v" class="cross" x1="0" y1="0" x2="0" y2="0" visibility="hidden"/>'
        '<rect id="focus-box" x="0" y="0" width="0" height="0" '
        'fill="none" vector-effect="non-scaling-stroke" visibility="hidden"/></g>\n'
    )
    # the halo of the neighbours lies under the drawing, so that their own colours stay
    svg = svg.replace('<g class="content"', '<g id="near-halo"></g><g class="content"', 1)
    svg = svg.removesuffix("</svg>\n") + overlay + "</svg>"
    notice = notice_text(model)
    values = {
        "TITLE": _html(f"Drawing: {opts.title}"),
        "HEADING": _html(opts.title),
        "LINKS": links_html(_pages(opts), current="drawing"),
        "STYLE": _asset("drawing.css"),
        "NOTICE": _html(notice),
        "NOTICE_HIDDEN": "" if notice else " hidden",
        "NOTICE_CLASS": "problem" if model.problem else "empty",
        "UNLOCATED": _unlocated_section(model, unlocated),
        "NOT_DRAWN": _not_drawn_section(model),
        "LEGEND": legend_section(),
        "SVG": svg,
        "EMPTY": (
            ""
            if model.has_graphics
            else '<div id="empty-message">'
            + (
                "The file could not be read"
                if model.problem
                else "The drawing of this file is not read"
                if model.not_read
                else "No drawing in this file"
            )
            + "</div>"
        ),
        "DATA": embed_json(data),
        "ROUTES": embed_json(_route_data(model, graph)),
        "SCRIPT": navigation_script() + route_script() + page_script(model),
    }
    return _MARKER.sub(lambda match: values[match.group(1)], _asset("drawing.html"))


def write_drawing_page(
    out_dir: Path,
    drawing: DrawingModel | Path,
    graph: KnowledgeGraph | None,
    report: Mapping[str, Any] | None = None,
    *,
    options: PageOptions | None = None,
    relative_name: str = DRAWING_FILE,
) -> Path:
    """Write ``drawing.html`` below ``out_dir`` with the safe writer and return its path.

    ``drawing`` is a drawing model or the path of the DEXPI file to read it from (a file that
    cannot be read gives the page with a message, never an exception). ``graph`` is the knowledge
    graph of the same file (``None`` gives a page without neighbours and without the ``#node=``
    mapping); ``report`` is the findings report object (a mapping with ``findings``), as for
    ``graph.html``.
    """
    model = drawing if isinstance(drawing, DrawingModel) else read_drawing_file(drawing)
    page = render_drawing_page(model, graph, report, options)
    return safe_write_text(out_dir, relative_name, page)
