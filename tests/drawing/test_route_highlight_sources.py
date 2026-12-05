"""What of the drawing belongs to a node.

A pipe whose ``CenterLine`` carries its own ``ID`` is drawn under that identifier; labels and
annotation items nested in a piping component carry the component as owner, but the script lights
only the component's own geometry (``ownDrawn`` in ``drawing.js``). The browser behaviour was
checked by hand.
"""

from __future__ import annotations

from pathlib import Path

from drawing_helpers import plant, polyline, read

from dexpi_kg.drawing import PageOptions, render_drawing_page
from dexpi_kg.drawing.svg import render_svg

SCRIPT = (
    Path(__file__).resolve().parents[2] / "src/dexpi_kg/drawing/templates/drawing.js"
).read_text(encoding="utf-8")


def _segment(centre_attributes: str) -> str:
    line = polyline((10, 10), (60, 10), tag="CenterLine")
    line = line.replace("<CenterLine ", f"<CenterLine {centre_attributes} ", 1)
    return (
        '<PipingNetworkSystem ID="Sys"><PipingNetworkSegment ID="Seg-1">'
        f"{line}"
        '<PipingComponent ID="Valve-1" ComponentClass="GlobeValve">'
        f"{polyline((30, 8), (30, 12), tag='Line')}"
        f"<Label>{polyline((30, 20), (34, 20), tag='Line')}</Label>"
        '<ScopeBubble ID="Bubble-1">'
        f"{polyline((40, 20), (44, 20), tag='Line')}</ScopeBubble>"
        "</PipingComponent></PipingNetworkSegment></PipingNetworkSystem>"
    )


def test_a_centre_line_with_an_id_is_drawn_and_located_under_that_id(tmp_path: Path) -> None:
    model = read(tmp_path, plant(_segment('ID="CL-1"')))
    owners = {item.owner for item in model.items}
    assert "CL-1" in owners
    located = {e.element_id: e.how for e in model.elements}
    assert located["CL-1"] == "own"
    svg = render_svg(model, standalone=False)
    assert 'data-owner="CL-1"' in svg


def test_a_centre_line_without_an_id_stays_with_its_segment(tmp_path: Path) -> None:
    model = read(tmp_path, plant(_segment("")))
    assert "Seg-1" in {item.owner for item in model.items}


def test_labels_and_nested_annotation_items_are_not_the_components_own_drawing(
    tmp_path: Path,
) -> None:
    model = read(tmp_path, plant(_segment("")))
    svg = render_svg(model, standalone=False)
    assert 'class="primitive label" data-owner="Valve-1"' in svg  # the label of the component
    assert 'data-owner="Valve-1" data-annotation="Bubble-1"' in svg  # the nested bubble
    assert "ownDrawn" in SCRIPT
    assert "!el.classList.contains('label')" in SCRIPT
    page = render_drawing_page(model, None, {}, PageOptions())
    assert "ownDrawn" in page
