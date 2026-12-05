"""The piping route finder in the pages.

Both ``drawing.html`` and ``graph.html`` embed the same route data block and the one shared script
(``routes.js``); the drawing offers "Route starts here", "Route ends here" and "Clear route", and
the side-by-side page passes the two ends of a route from one pane to the other. The browser
behaviour was checked by hand.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import pytest
from drawing_helpers import PUBLIC

from dexpi_kg.api import analyse
from dexpi_kg.drawing import PageOptions, render_drawing_page
from dexpi_kg.drawing.reader import read_drawing_file
from dexpi_kg.kg import KnowledgeGraph
from dexpi_kg.schema import load_schema
from dexpi_kg.viz import VizOptions, build_view_data, render_graph_html
from dexpi_kg.viz.render import embed_json
from dexpi_kg.viz.routes import build_route_data

C01 = PUBLIC / "C01V04-VER.EX01.xml"
TEMPLATES = Path(__file__).resolve().parents[2] / "src" / "dexpi_kg"
_ROUTES = re.compile(r'<script type="application/json" id="route-data">(.*?)</script>', re.S)


@pytest.fixture(scope="module")
def c01() -> tuple[KnowledgeGraph, dict[str, Any]]:
    result = analyse(C01, environ={})
    graph = result.files[0].graph
    assert graph is not None
    return graph, result.report


def block(page: str) -> str:
    match = _ROUTES.search(page)
    assert match is not None
    return match.group(1)


def test_both_pages_embed_the_same_route_data(c01: tuple[KnowledgeGraph, dict[str, Any]]) -> None:
    graph, report = c01
    expected = embed_json(build_route_data(graph.view(), graph.schema))
    drawing = render_drawing_page(read_drawing_file(C01), graph, report, PageOptions())
    graph_page = render_graph_html(
        build_view_data(graph.view(), load_schema(), report, VizOptions())
    )
    assert block(drawing) == expected == block(graph_page)
    assert json.loads(expected)["nozzles"]
    assert render_drawing_page(read_drawing_file(C01), graph, report, PageOptions()) == drawing


def test_the_graph_data_block_does_not_repeat_the_route_data(
    c01: tuple[KnowledgeGraph, dict[str, Any]],
) -> None:
    graph, report = c01
    page = render_graph_html(build_view_data(graph.view(), load_schema(), report, VizOptions()))
    assert page.count('"prefix":') == 1


def test_the_drawing_offers_the_route_buttons_and_explains_the_amber_line(
    c01: tuple[KnowledgeGraph, dict[str, Any]],
) -> None:
    graph, report = c01
    page = render_drawing_page(read_drawing_file(C01), graph, report, PageOptions())
    for words in ("Route starts here", "Route ends here", "Clear route", 'id="route-panel"'):
        assert words in page
    assert "the piping route between two elements on a piping connection" in page  # the legend
    assert 'id="route-marks"' in page
    assert page.count("dexpiRoutes") >= 2  # defined once, used by the page script
    assert "http:" not in page.replace("http://data.posccaesar.org", "").split("drawing-data")[0]


def test_a_page_without_a_graph_has_empty_route_data() -> None:
    page = render_drawing_page(read_drawing_file(C01), None)
    assert block(page) == "{}"


def test_the_side_by_side_page_passes_a_route_on_with_the_same_checks() -> None:
    script = (TEMPLATES / "drawing" / "templates" / "view.js").read_text(encoding="utf-8")
    assert "message.type === 'dexpi-kg-route'" in script
    assert "name !== from" in script  # not back to the pane that sent it
    assert "typeof ends.from === 'string'" in script
    # the same sending-frame check as for a selection: the sender is one of the two frames
    assert "event.source === frames[name].contentWindow" in script
    for page in (
        TEMPLATES / "drawing" / "templates" / "drawing.js",
        TEMPLATES / "viz" / "templates" / "viewer.js",
    ):
        text = page.read_text(encoding="utf-8")
        assert (
            "message.type !== 'dexpi-kg-route'" in text
            or "message.type === 'dexpi-kg-route'" in text
        )
        assert "event.source !== window.parent" in text


def test_both_panes_accept_every_possible_route_end_and_nothing_else() -> None:
    """The message check uses canRoute (any node on a piping connection)."""
    for page in (
        TEMPLATES / "drawing" / "templates" / "drawing.js",
        TEMPLATES / "viz" / "templates" / "viewer.js",
    ):
        text = page.read_text(encoding="utf-8")
        assert "routes.canRoute(message.from)" in text
        assert "routes.canRoute(message.to)" in text
        assert "isEquipment" not in text
        assert "routes.noteFor(" in text  # the note on an element that cannot be an end


def test_a_pipe_is_drawn_as_the_centre_line_of_its_segment(
    c01: tuple[KnowledgeGraph, dict[str, Any]],
) -> None:
    """A pipe has no Proteus ID, so the page data names the segment that draws it."""
    graph, report = c01
    page = render_drawing_page(read_drawing_file(C01), graph, report, PageOptions())
    match = re.search(
        r'<script type="application/json" id="drawing-data">(.*?)</script>', page, re.S
    )
    assert match is not None
    data = json.loads(match.group(1))
    assert data["pipes"]
    for pipe, segment_id in data["pipes"]:
        assert data["ids"][pipe] == ""  # no Proteus ID of its own
        assert segment_id in data["ids"]  # the segment's ID
