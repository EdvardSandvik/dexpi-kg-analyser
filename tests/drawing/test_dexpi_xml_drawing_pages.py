"""``dexpi-kg analyse`` on a DEXPI XML file writes drawing.html and view.html with real graphics.

Record 0012, amendment of 2026-12-20: the Diagram of a DEXPI 2.0 file is read like Proteus
graphics, and the identifiers of its owners are the ids the plant reader records (G-04), so every
knowledge graph node with an id is highlighted on the drawing.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from dexpi_xml_helpers import GRAPHICS_FIXTURES

from dexpi_kg.cli import main
from dexpi_kg.drawing.page import (
    DEXPI_XML_ID_ROW,
    NO_DIAGRAM_NOTICE,
    NO_GRAPHICS_NOTICE,
    NOT_READ_NOTICE,
    PROTEUS_ID_ROW,
)

ROOT = Path(__file__).resolve().parents[2]
REFERENCE_20 = ROOT / "tests" / "fixtures" / "public" / "dexpi-2.0.1" / "reference_pid.xml"
_DATA = re.compile(r'<script type="application/json" id="drawing-data">(.*?)</script>', re.S)


def page_data(page: str) -> dict[str, Any]:
    match = _DATA.search(page)
    assert match is not None
    data: dict[str, Any] = json.loads(match.group(1))
    return data


def analyse(source: Path, out: Path) -> tuple[str, str]:
    code = main(["analyse", str(source), "--out", str(out), "--no-timestamp"])
    assert code in (0, 1)  # findings may set the exit code; never an error
    return (
        (out / "drawing.html").read_text(encoding="utf-8"),
        (out / "view.html").read_text(encoding="utf-8"),
    )


def test_the_reference_pid_gets_a_real_drawing_page(tmp_path: Path) -> None:
    drawing, view = analyse(REFERENCE_20, tmp_path / "out")
    assert 'class="dexpi-drawing"' in drawing
    assert "dexpi-empty" not in drawing
    assert NOT_READ_NOTICE.split("(")[0] not in drawing
    assert NO_GRAPHICS_NOTICE not in drawing
    assert drawing.count("data-owner=") == 350
    assert '<text class="primitive label" ' in drawing
    data = page_data(drawing)
    assert data["meta"]["hasGraphics"] is True
    assert DEXPI_XML_ID_ROW in drawing
    assert PROTEUS_ID_ROW not in drawing
    # every node with a source id is located on the drawing, and so is every finding's node
    ids = {i for i in data["ids"] if i}
    assert len(ids) == 203
    assert ids <= set(data["elements"])
    for iri in data["findings"]:
        if iri in data["nodes"]:
            assert data["ids"][data["nodes"].index(iri)] in data["elements"]
    assert data["elements"]["Tank1"]["how"] == "own"
    assert "drawing.html" in view


def test_the_graphics_fixture_highlights_its_items(tmp_path: Path) -> None:
    drawing, _view = analyse(GRAPHICS_FIXTURES / "small-pid.xml", tmp_path / "out")
    data = page_data(drawing)
    assert set(data["elements"]) == {
        "PlantModel1",
        "PipingNetworkSystem1",
        "PipingNetworkSegment1",
        "Pipe1",
        "GlobeValve1",
        "PipingNode1",
        "PipingNode2",
        "PipingNode3",
        "Tank1",
        "Nozzle1",
    }
    assert "Hatch fill (drawn as a light tint): 1" in drawing
    assert 'data-owner="GlobeValve1" data-symbol="ValveShape"' in drawing


def test_a_dexpi_xml_file_without_a_diagram_says_so(tmp_path: Path) -> None:
    source = tmp_path / "in" / "plain.xml"
    source.parent.mkdir()
    text = (GRAPHICS_FIXTURES / "small-pid.xml").read_text(encoding="utf-8")
    start = text.index('<Components property="Diagram">')
    end = text.index("</Components>", text.index("Synthetic diagram")) + len("</Components>")
    source.write_text(text[:start] + text[end:], encoding="utf-8")
    drawing, _view = analyse(source, tmp_path / "out")
    assert NO_DIAGRAM_NOTICE in drawing
    assert "dexpi-empty" in drawing
