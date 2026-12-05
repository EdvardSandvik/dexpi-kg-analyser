"""The interactive graph page ``graph.html`` (requirements FR-VIZ-001 to FR-VIZ-005).

Design origin: the interaction design of the viewer (layout switcher, edge-type toggles, search,
node information panel, path finder, neighbourhood filter, connected-only view, component
statistics, colour by class) comes from an earlier, unpublished prototype notebook, as reviewed in
``docs/research/notebook-review.md`` section 6. The notebook's licence is unknown, so its code is
not used: the viewer is written anew from that feature list and from the public documentation of
Cytoscape.js (decision record 0010, decision 7).

:func:`build_view_data` turns a knowledge graph view and the findings report into plain data;
:func:`render_graph_html` writes that data as one offline page; :func:`write` does both and saves
``graph.html``.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from dexpi_kg.export.safe_write import safe_write_text
from dexpi_kg.kg import GraphView
from dexpi_kg.schema import Schema
from dexpi_kg.viz.render import render_graph_html
from dexpi_kg.viz.view_data import DEFAULT_NODE_LIMIT, VizOptions, build_view_data

GRAPH_FILE = "graph.html"

__all__ = [
    "DEFAULT_NODE_LIMIT",
    "GRAPH_FILE",
    "VizOptions",
    "build_view_data",
    "render_graph_html",
    "write",
]


def write(
    view: GraphView,
    schema: Schema,
    out_dir: Path,
    report: Mapping[str, Any],
    options: VizOptions,
) -> list[Path]:
    """Write ``graph.html`` below ``out_dir`` and return the paths written."""
    page = render_graph_html(build_view_data(view, schema, report, options))
    return [safe_write_text(out_dir, GRAPH_FILE, page)]
