"""The page ``view.html``: the drawing and the knowledge graph of one file side by side.

Architecture decision record 0012, decisions 4, 8 and 9. The page holds two frames: on the left
(about 60 % of the width) ``drawing.html`` and on the right ``graph.html``, both opened at the
page's own fragment ``#node=<identifier>``. The graph frame gets ``#node=<identifier>&hops=<n>``,
so that ``graph.html`` centres on the element and shows only its neighbourhood within ``n`` steps.
A selection in either frame is sent to this page as a message (``window.postMessage``), and the
page then updates both frames through its fragment.

The page is self-contained (inline CSS, one inline script, the page data as JSON in a
``<script type="application/json">`` block); it loads nothing from the network and uses no
``eval``, no ``new Function`` and no event handler attributes, so it runs under the local server's
Content-Security-Policy (inline scripts allowed by hash only). The same options always give the
same bytes.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any

from dexpi_kg.drawing.svg import escape
from dexpi_kg.export.common import clean_text
from dexpi_kg.export.safe_write import safe_write_text
from dexpi_kg.viz.navigation import links_html, navigation_script
from dexpi_kg.viz.render import embed_json

VIEW_FILE = "view.html"
#: The neighbourhood the graph frame shows around the element (steps in the knowledge graph); the
#: same two steps as the neighbours drawn in black on the drawing.
DEFAULT_HOPS = 2

_MARKER = re.compile(r"%%([A-Z_]+)%%")


@dataclass(frozen=True, slots=True, kw_only=True)
class ViewOptions:
    """Where the two pages and the report are, relative to ``view.html``, and the page title.

    ``report_href`` is ``None`` when there is no report to link to. ``source_href`` is the link to
    the file's XML source page ``source.html`` and ``source_panel`` the data of the XML panel
    under the two panes (:func:`dexpi_kg.source.panel_data`); without them the page
    has no XML panel.
    """

    title: str = "Drawing and knowledge graph"
    drawing_href: str = "drawing.html"
    graph_href: str = "graph.html"
    report_href: str | None = None
    hops: int = DEFAULT_HOPS
    source_href: str | None = None
    source_panel: Mapping[str, Any] | None = field(default=None, compare=False, hash=False)


def _html(text: str) -> str:
    return escape(clean_text(text))


def _asset(name: str) -> str:
    return (resources.files("dexpi_kg.drawing") / "templates" / name).read_text(encoding="utf-8")


def render_view_page(options: ViewOptions | None = None) -> str:
    """The complete ``view.html`` text."""
    opts = options if options is not None else ViewOptions()
    if not 1 <= opts.hops <= 8:
        raise ValueError(f"hops must be between 1 and 8, not {opts.hops}")
    # the links to the element in focus in the other views (dexpi_kg.viz.navigation)
    pages = {
        key: clean_text(value)
        for key, value in (
            ("report", opts.report_href),
            ("graph", opts.graph_href),
            ("drawing", opts.drawing_href),
            ("view", VIEW_FILE),
            ("source", opts.source_href),
        )
        if value
    }
    data: dict[str, Any] = {
        "drawing": clean_text(opts.drawing_href),
        "graph": clean_text(opts.graph_href),
        "hops": opts.hops,
        "pages": pages,
    }
    panel = ""
    if opts.source_href is not None and opts.source_panel is not None:
        data["source"] = {**opts.source_panel, "href": clean_text(opts.source_href)}
        panel = _asset("view-xml.html")
    values = {
        "TITLE": _html(f"Side by side: {opts.title}"),
        "HEADING": _html(opts.title),
        "LINKS": links_html(pages, current="view"),
        "XML_PANEL": panel,
        "STYLE": _asset("view.css"),
        "DATA": embed_json(data),
        "SCRIPT": navigation_script() + _asset("view.js"),
    }
    return _MARKER.sub(lambda match: values[match.group(1)], _asset("view.html"))


def write_view_page(
    out_dir: Path, options: ViewOptions | None = None, *, relative_name: str = VIEW_FILE
) -> Path:
    """Write ``view.html`` below ``out_dir`` with the safe writer and return its path."""
    return safe_write_text(out_dir, relative_name, render_view_page(options))
