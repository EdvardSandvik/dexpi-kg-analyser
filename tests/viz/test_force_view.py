"""The clustered (force directed) view of graph.html.

The layout itself runs in the browser and was judged on headless Chrome screenshots.
These tests cover what can be checked without a browser: which relationship types pull a part to its
owner, the layout menu, and the seeded start positions. The start positions are computed by the
viewer's own functions, run with Node.js when it is installed (the tests are skipped otherwise).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess

import pytest
from test_render import page_of, parse, style_data
from viz_helpers import COMPLETE_14, ROOT, SCHEMA, view_of

from dexpi_kg.viz.render import force_layout_types

SCRIPT = (ROOT / "src" / "dexpi_kg" / "viz" / "templates" / "viewer.js").read_text(encoding="utf-8")
NODE = shutil.which("node")

PART_OF = [
    "CONTAINS",
    "HAS_ACTUATING_ELECTRICAL_FUNCTION",
    "HAS_ACTUATING_FUNCTION",
    "HAS_CHAMBER",
    "HAS_CONNECTOR_REFERENCE",
    "HAS_ITEM",
    "HAS_NODE",
    "HAS_NOZZLE",
    "HAS_PIPE",
    "HAS_SEGMENT",
    "HAS_SIGNAL_CONNECTOR",
    "HAS_SIGNAL_CONVEYING_FUNCTION",
    "HAS_SIGNAL_GENERATING_FUNCTION",
    "HAS_SUB_EQUIPMENT",
    "HAS_SYSTEM_COMPONENT",
]
HEADER = ["HAS_DRAWING", "HAS_METADATA", "HAS_MODEL", "HAS_PLANT_ITEM"]


def test_the_part_of_relationships_are_the_compositions_of_plant_objects() -> None:
    types = force_layout_types(SCHEMA)
    assert types == {"partOf": PART_OF, "header": HEADER}
    compositions = sorted(r.name for r in SCHEMA.relationships if r.composition)
    assert sorted(types["partOf"] + types["header"]) == compositions


def test_the_page_carries_the_relationship_lists_in_its_style_data() -> None:
    style = style_data(page_of(view_of(COMPLETE_14)))
    assert style["forceTypes"] == {"partOf": PART_OF, "header": HEADER}


def test_the_layout_menu_has_the_clustered_view_first_and_the_layered_view_only() -> None:
    page = page_of(view_of(COMPLETE_14))
    menu = re.search(r'<select id="layout">(.*?)</select>', page, re.S)
    assert menu is not None
    options = re.findall(r'<option value="([a-z]+)">([^<]+)</option>', menu.group(1))
    assert options == [
        ("force", "Clustered (force directed)"),  # the default (user decision of 2026-10-12)
        ("dagre", "Layered (dagre, left to right)"),
    ]
    for gone in ("breadthfirst", "concentric", "circle", "grid", "cose"):
        assert f'value="{gone}"' not in page
    assert parse(page).scripts  # the page still parses


def test_the_force_layout_is_seeded_and_never_randomised() -> None:
    assert "randomize: true" not in SCRIPT
    assert SCRIPT.count("randomize: false") >= 1
    assert "Math.random = seededGenerator(FORCE_SEED + 1);" in SCRIPT
    assert "Math.random = original;" in SCRIPT
    # The address fragment selects the view (and still selects a node).
    assert "hashValue('layout')" in SCRIPT
    assert "hashValue('node')" in SCRIPT


def _function(name: str) -> str:
    match = re.search(rf"\n  function {name}\(.*?\n  \}}\n", SCRIPT, re.S)
    assert match is not None, name
    return match.group(0)


def _run(program: str) -> object:
    assert NODE is not None
    source = _function("seededGenerator") + _function("seededStart") + program
    result = subprocess.run(
        [NODE, "-e", source], capture_output=True, text=True, check=True, timeout=60
    )
    return json.loads(result.stdout)


IDS = ["owner", "part-1", "part-2", "part-3", "part-of-part", "alone", "cycle-a", "cycle-b"]
EDGES = [
    {"id": "e1", "source": "owner", "target": "part-1"},
    {"id": "e2", "source": "owner", "target": "part-2"},
    {"id": "e3", "source": "owner", "target": "part-3"},
    {"id": "e4", "source": "part-1", "target": "part-of-part"},
    {"id": "e5", "source": "cycle-a", "target": "cycle-b"},
    {"id": "e6", "source": "cycle-b", "target": "cycle-a"},
]


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_the_seeded_start_does_not_depend_on_the_input_order() -> None:
    program = (
        f"var ids = {json.dumps(IDS)}; var edges = {json.dumps(EDGES)};"
        "console.log(JSON.stringify({"
        " first: seededStart(ids, edges, 20261012),"
        " again: seededStart(ids, edges, 20261012),"
        " shuffled: seededStart(ids.slice().reverse(), edges.slice().reverse(), 20261012),"
        " other: seededStart(ids, edges, 7) }));"
    )
    result = _run(program)
    assert isinstance(result, dict)
    assert result["first"] == result["again"] == result["shuffled"]
    assert result["first"] != result["other"]
    assert sorted(result["first"]) == sorted(IDS)
    for position in result["first"].values():
        assert set(position) == {"x", "y"}
        assert all(isinstance(value, int) for value in position.values())


@pytest.mark.skipif(NODE is None, reason="Node.js is not installed")
def test_a_part_starts_next_to_the_top_owner_of_its_cluster() -> None:
    program = (
        f"var ids = {json.dumps(IDS)}; var edges = {json.dumps(EDGES)};"
        "console.log(JSON.stringify(seededStart(ids, edges, 20261012)));"
    )
    positions = _run(program)
    assert isinstance(positions, dict)
    owner = positions["owner"]
    # The cluster of "owner" has five members, so a part starts within 12 * sqrt(5) of it
    # (plus rounding).
    for part in ("part-1", "part-2", "part-3", "part-of-part"):
        distance = (
            (positions[part]["x"] - owner["x"]) ** 2 + (positions[part]["y"] - owner["y"]) ** 2
        ) ** 0.5
        assert distance <= 12 * 5**0.5 + 1, part
    # A cycle of owners does not hang the walk, and both members get a position.
    assert "cycle-a" in positions
    assert "cycle-b" in positions


def test_the_viewer_documents_where_the_design_comes_from() -> None:
    assert "default view of the prototype notebook" in SCRIPT
    assert "decision record 0010, decision 7" in SCRIPT
