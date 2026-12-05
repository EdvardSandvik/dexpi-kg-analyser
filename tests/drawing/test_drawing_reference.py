"""Our rendering against the two stored reference pictures (architecture decision record
0012 decision 12).

The pictures ``tests/fixtures/public/dexpi-1.3/reference-images/C02V03-VER.EX02.svg`` and
``C03V04-VER.EX02.svg`` (see ``SOURCE.md`` there) use the y axis down and drawing units times
5000. Positions are compared, not pixels:

- every placed symbol of ours has one reference group ``translate(x y) [rotate(r)] scale(sx sy)``
  at the same place, with the same rotation (the reference turns clockwise, so ``r = -angle``) and
  the same scale;
- every text of ours has one reference text with the same string, ``text-anchor`` and font size,
  and the same anchor. The reference writes the baseline, one text height below the anchor for
  ``Top``, half for ``Center`` (``geometry.baseline_drop``); the anchor is recovered by undoing that
  drop. The reference applies the drop along the y axis of the sheet even for a turned text, so
  for a turned text only the anchor is compared; for an upright text the baseline of our SVG is
  compared too.

Tolerance: :data:`TOLERANCE` reference units (0.5 units = 0.1 millimetre on a sheet in metres; the
observed differences are rounding only, below 1e-6 units).
"""

from __future__ import annotations

import math
import re

import pytest
from drawing_helpers import PUBLIC

from dexpi_kg.drawing import geometry
from dexpi_kg.drawing.model import DrawingModel
from dexpi_kg.drawing.reader import read_drawing_file
from dexpi_kg.drawing.svg import Frame, render_svg
from dexpi_kg.readers.xmlsafe import parse_document

REFERENCES = PUBLIC / "reference-images"
#: The reference pictures multiply drawing units by this factor (``SOURCE.md``).
REFERENCE_FACTOR = 5000.0
#: The largest allowed difference in reference units, for positions and font sizes.
TOLERANCE = 0.5
SVG = "{http://www.w3.org/2000/svg}"
NAMES = ("C02V03-VER.EX02", "C03V04-VER.EX02")
_TRANSFORM = re.compile(r"(translate|rotate|scale)\(([^)]*)\)")


def _numbers(text: str) -> list[float]:
    return [float(value) for value in re.split(r"[ ,]+", text.strip()) if value]


def _transform(text: str) -> dict[str, list[float]]:
    return {name: _numbers(values) for name, values in _TRANSFORM.findall(text)}


def _angle(degrees: float) -> float:
    return round(degrees, 6) % 360.0


def _close(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return math.dist(a, b) <= TOLERANCE


def _model(name: str) -> DrawingModel:
    return read_drawing_file(PUBLIC / f"{name}.xml")


def _reference(name: str) -> tuple[list[dict[str, object]], list[dict[str, list[float]]]]:
    root = parse_document(REFERENCES / f"{name}.svg").getroot()
    texts = [
        {
            "text": element.text or "",
            "anchor": element.get("text-anchor", "start"),
            "size": float(element.get("font-size", "0").removesuffix("px")),
            "transform": _transform(element.get("transform", "")),
        }
        for element in root.iter(f"{SVG}text")
    ]
    groups = [
        _transform(element.get("transform", ""))
        for element in root.iter(f"{SVG}g")
        if "translate" in element.get("transform", "")
    ]
    return texts, groups


def _reference_point(model: DrawingModel, point: tuple[float, float]) -> tuple[float, float]:
    box = model.sheet.box
    return (
        (point[0] - box.min_x) * REFERENCE_FACTOR,
        (box.max_y - point[1]) * REFERENCE_FACTOR,
    )


@pytest.mark.parametrize("name", NAMES)
def test_the_sheet_has_the_size_of_the_reference(name: str) -> None:
    model = _model(name)
    root = parse_document(REFERENCES / f"{name}.svg").getroot()
    view_box = _numbers(root.get("viewBox", ""))
    assert view_box[2] == pytest.approx(model.sheet.box.width * REFERENCE_FACTOR)
    assert view_box[3] == pytest.approx(model.sheet.box.height * REFERENCE_FACTOR)


@pytest.mark.parametrize("name", NAMES)
def test_every_symbol_is_placed_as_in_the_reference(name: str) -> None:
    model = _model(name)
    _, groups = _reference(name)
    placed = [item for item in model.items if item.placement is not None]
    assert len(placed) == len(groups)
    unused = list(groups)
    for item in placed:
        assert item.placement is not None
        where = _reference_point(model, item.placement.location)
        group = min(unused, key=lambda g: math.dist(where, (g["translate"][0], g["translate"][1])))
        unused.remove(group)
        assert _close(where, (group["translate"][0], group["translate"][1])), item.symbol
        rotation = group.get("rotate", [0.0])[0]
        assert _angle(rotation) == pytest.approx(_angle(-item.placement.angle), abs=1e-6)
        scale = group.get("scale", [1.0, 1.0])
        assert (abs(scale[0]), scale[-1]) == pytest.approx(
            (item.placement.scale_x, item.placement.scale_y)
        )
    assert unused == []


@pytest.mark.parametrize("name", NAMES)
def test_every_text_is_where_the_reference_puts_it(name: str) -> None:
    model = _model(name)
    references, _ = _reference(name)
    frame = Frame.of(model.sheet.box)
    to_reference = REFERENCE_FACTOR / frame.factor
    ours = [
        (item.primitive, item)
        for item in model.items
        if item.primitive is not None and item.primitive.kind == "text"
    ]
    assert len(ours) == len(references)
    texts = re.findall(r"<text [^>]*>[^<]*</text>", render_svg(model))
    assert len(texts) == len(ours)
    unused = list(references)
    upright = 0
    for (primitive, _), written in zip(ours, texts, strict=True):
        anchor = _reference_point(model, primitive.points[0])
        drop = primitive.height * REFERENCE_FACTOR * geometry.baseline_drop(primitive.justification)

        def recovered(reference: dict[str, object], drop: float = drop) -> tuple[float, float]:
            transform = reference["transform"]
            assert isinstance(transform, dict)
            x, y = transform["translate"][:2]
            return (x, y - drop)

        candidates = [r for r in unused if r["text"] == primitive.text]
        assert candidates, primitive.text
        match = min(candidates, key=lambda r: math.dist(anchor, recovered(r)))
        unused.remove(match)
        assert _close(anchor, recovered(match)), primitive.text
        assert match["size"] == pytest.approx(primitive.height * REFERENCE_FACTOR, abs=TOLERANCE)
        horizontal, _ = geometry.justification_parts(primitive.justification)
        assert match["anchor"] == {"Left": "start", "Center": "middle", "Right": "end"}[horizontal]
        transform = match["transform"]
        assert isinstance(transform, dict)
        assert _angle(transform.get("rotate", [0.0])[0]) == pytest.approx(
            _angle(-primitive.rotation), abs=1e-6
        )
        if primitive.rotation % 360 == 0:
            upright += 1
            x = float(re.search(r' x="([^"]+)"', written).group(1))  # type: ignore[union-attr]
            y = float(re.search(r' y="([^"]+)"', written).group(1))  # type: ignore[union-attr]
            baseline = (x * to_reference, y * to_reference)
            assert _close(baseline, tuple(transform["translate"][:2])), primitive.text
    assert unused == []
    assert upright > 0
