"""Placing catalogue symbols and setting up the sheet (research note sections 2.1 to 2.5)."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from drawing_helpers import BLACK, numbers, plant, polyline, position, read, text

from dexpi_kg.drawing.geometry import placed_box
from dexpi_kg.drawing.model import Box, Primitive, Style, Transform
from dexpi_kg.drawing.reader import MISSING_SYMBOL, SELF_DRAWN
from dexpi_kg.drawing.svg import Frame, render_svg, scale_up

ARROW = f'<Equipment ComponentName="ARROW">{polyline((0, 0), (1, 0))}</Equipment>'


def placed(
    location: tuple[float, float] = (10, 20),
    *,
    reference: tuple[float, float] = (1, 0),
    axis_z: float = 1,
    scale: str = "",
    name: str = "ARROW",
    tag: str = "Equipment",
    extra: str = "",
) -> str:
    return (
        f'<{tag} ID="E-1" ComponentName="{name}">{position(*location, *reference, axis_z)}'
        f"{scale}{extra}</{tag}>"
    )


def svg_matrix(svg: str) -> list[float]:
    return numbers(svg.split('transform="matrix(')[1].split(")")[0])


def apply_matrix(matrix: list[float], point: tuple[float, float]) -> tuple[float, float]:
    a, b, c, d, e, f = matrix
    x, y = point
    return (a * x + c * y + e, b * x + d * y + f)


def test_placement_is_read_from_position_scale_and_axis(tmp_path: Path) -> None:
    model = read(
        tmp_path,
        plant(
            placed(reference=(0, 1), axis_z=-1, scale='<Scale X="0.8" Y="0.4"/>'),
            catalogue=ARROW,
        ),
    )
    (item,) = model.items
    assert item.placement == Transform((10.0, 20.0), 90.0, 0.8, 0.4, True)
    assert item.symbol == "ARROW"
    assert not item.missing
    assert item.owner == "E-1"


def test_scale_defaults_to_one(tmp_path: Path) -> None:
    model = read(tmp_path, plant(placed(), catalogue=ARROW))
    assert model.items[0].placement == Transform((10.0, 20.0), 0.0)


TRANSFORMS = [
    Transform((10, 20), 0),
    Transform((10, 20), 90, 2, 1),
    Transform((5, 5), 270, 0.8, 0.4),
    Transform((30, 40), 33, 1.5, 1.7),
    Transform((10, 20), 0, 1, 1, mirrored=True),
    Transform((10, 20), 180, 0.4, 0.4, mirrored=True),
]


@pytest.mark.parametrize("transform", TRANSFORMS)
@pytest.mark.parametrize("sheet", [Box(0, 0, 100, 50), Box(0, 0, 0.42, 0.297), Box(-5, 3, 60, 70)])
def test_svg_matrix_equals_mirror_scale_rotate_translate_then_flip(
    transform: Transform, sheet: Box
) -> None:
    frame = Frame.of(sheet)
    matrix = list(frame.matrix(transform))
    for point in [(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (-2.5, 3.0)]:
        expected = frame.point(transform.apply(point))
        assert apply_matrix(matrix, point) == pytest.approx(expected)


def test_mirror_negates_local_x_before_rotation() -> None:
    mirrored = Transform((0, 0), 90, mirrored=True)
    assert mirrored.apply((1, 0)) == pytest.approx((0, -1))
    assert mirrored.apply((0, 1)) == pytest.approx((-1, 0))


def test_non_uniform_scale_is_applied_before_rotation() -> None:
    nozzle = Transform((0, 0), 90, 0.8, 0.4)
    assert nozzle.apply((1, 0)) == pytest.approx((0, 0.8))
    assert nozzle.apply((0, 1)) == pytest.approx((-0.4, 0))


def test_symbol_group_matrix_in_the_svg(tmp_path: Path) -> None:
    model = read(
        tmp_path, plant(placed(reference=(0, 1), scale='<Scale X="2" Y="1"/>'), catalogue=ARROW)
    )
    svg = render_svg(model)
    assert 'transform="matrix(0 -2 -1 0 10 30)"' in svg
    # the symbol's end point (1, 0) lands at (10, 22) in the drawing, (10, 28) in SVG
    assert apply_matrix(svg_matrix(svg), (1, 0)) == pytest.approx((10, 28))
    assert '<polyline points="0,0 1,0"' in svg  # primitives stay in symbol coordinates


def test_mirrored_symbol_in_the_svg(tmp_path: Path) -> None:
    model = read(tmp_path, plant(placed(axis_z=-1), catalogue=ARROW))
    assert apply_matrix(svg_matrix(render_svg(model)), (1, 0)) == pytest.approx((9, 30))


def test_line_weight_is_not_scaled_with_the_symbol(tmp_path: Path) -> None:
    model = read(tmp_path, plant(placed(scale='<Scale X="2" Y="2"/>'), catalogue=ARROW))
    assert 'stroke-width="0.25"' in render_svg(model)  # 0.5 / 2, drawn 0.5 wide


def test_zero_scale_does_not_fail(tmp_path: Path) -> None:
    model = read(tmp_path, plant(placed(scale='<Scale X="0" Y="0"/>'), catalogue=ARROW))
    svg = render_svg(model)
    assert 'transform="matrix(0 0 0 0 10 30)"' in svg
    assert 'stroke-width="0.5"' in svg


def test_children_of_a_placed_item_are_absolute(tmp_path: Path) -> None:
    label = f'<Label ID="L-1">{text("P1", 12, 25)}{polyline((0, 0), (5, 5))}</Label>'
    model = read(tmp_path, plant(placed(location=(50, 25), extra=label), catalogue=ARROW))
    svg = render_svg(model)
    assert 'x="12" y="25"' in svg  # not moved by the parent's (50, 25)
    assert 'points="0,50 5,45"' in svg


def test_nested_catalogue_primitives_are_part_of_the_symbol(tmp_path: Path) -> None:
    entry = (
        f'<Equipment ComponentName="NESTED">{polyline((0, 0), (1, 0))}'
        f'<Nozzle><PolyLine NumPoints="2">{BLACK}'
        '<Coordinate X="0" Y="0"/><Coordinate X="0" Y="2"/></PolyLine>'
        f"<Label>{polyline((0, 2), (1, 2))}</Label></Nozzle></Equipment>"
    )
    model = read(tmp_path, plant(placed(name="NESTED"), catalogue=entry))
    assert len(model.catalogue["NESTED"]) == 3
    assert len(model.items) == 1  # catalogue primitives are never drawn on their own
    assert render_svg(model).count("<polyline") == 3


def test_catalogue_text_is_turned_upright_inside_the_symbol(tmp_path: Path) -> None:
    entry = f'<Symbol ComponentName="TAGGED">{text("X", 1, 2, angle=90)}</Symbol>'
    model = read(tmp_path, plant(placed(name="TAGGED"), catalogue=entry))
    assert 'x="0" y="0" transform="translate(1 2) rotate(90) scale(1 -1)"' in render_svg(model)


def test_lookup_is_by_component_name_only(tmp_path: Path) -> None:
    model = read(tmp_path, plant(placed(tag="Label"), catalogue=ARROW))
    (item,) = model.items
    assert not item.missing
    assert item.is_label
    assert item.annotation == "E-1"


def test_unknown_component_name_draws_a_counted_cross(tmp_path: Path) -> None:
    model = read(tmp_path, plant(placed(name="NOPE"), catalogue=ARROW))
    (item,) = model.items
    assert item.missing
    assert item.box == Box(10, 20, 10, 20)
    assert dict(model.not_drawn) == {MISSING_SYMBOL: 1}
    svg = render_svg(model)
    assert 'class="symbol missing"' in svg
    assert svg.count("<line ") == 2


def test_unknown_component_name_with_own_lines_and_texts_draws_those_without_a_cross(
    tmp_path: Path,
) -> None:
    # a label whose symbol name is not in the catalogue but which draws itself
    label = (
        f'<Equipment ID="E-1"><Label ID="L-1" ComponentName="NOPE">{position(10, 20)}'
        f"{polyline((10, 20), (30, 20), tag='Line')}{text('P-101', 12, 22)}</Label></Equipment>"
    )
    model = read(tmp_path, plant(label, catalogue=ARROW))
    assert not any(item.missing for item in model.items)
    assert [item.primitive.kind for item in model.items if item.primitive] == ["polyline", "text"]
    assert dict(model.not_drawn) == {SELF_DRAWN: 1}
    svg = render_svg(model)
    assert "symbol missing" not in svg
    assert "<line " not in svg
    assert ">P-101</text>" in svg


def test_only_primitives_of_the_element_itself_avoid_the_cross(tmp_path: Path) -> None:
    # the nozzle below draws itself; the vessel with the unknown name still gets its cross
    vessel = (
        f'<Equipment ID="E-1" ComponentName="NOPE">{position(10, 20)}'
        f'<Nozzle ID="N-1">{polyline((0, 0), (1, 1))}</Nozzle>'
        '<Text Height="2"/></Equipment>'
    )
    model = read(tmp_path, plant(vessel, catalogue=ARROW))
    assert [item.missing for item in model.items] == [True, False]
    assert dict(model.not_drawn) == {MISSING_SYMBOL: 1, "Text without a String (skipped)": 1}


def test_element_with_component_name_but_no_position_is_not_placed(tmp_path: Path) -> None:
    model = read(tmp_path, plant('<Equipment ID="E-1" ComponentName="ARROW"/>', catalogue=ARROW))
    assert model.items == ()


def test_placed_box_of_a_turned_and_stretched_symbol() -> None:
    line = Primitive("polyline", Style(), ((0.0, 0.0), (2.0, 1.0)))
    box = placed_box((line,), Transform((10, 20), 90, 2, 3))
    assert box is not None
    assert (box.min_x, box.min_y, box.max_x, box.max_y) == pytest.approx((7, 20, 10, 24))
    assert placed_box((), Transform((0, 0), 0)) is None


def test_placed_circle_box_holds_the_curve() -> None:
    circle = Primitive("circle", Style(), ((0.0, 0.0),), radius=1.0, radius2=1.0)
    box = placed_box((circle,), Transform((0, 0), 45, 2, 1))
    assert box is not None
    for degrees in range(0, 360, 5):
        t = math.radians(degrees)
        x, y = Transform((0, 0), 45, 2, 1).apply((math.cos(t), math.sin(t)))
        assert box.min_x - 1e-9 <= x <= box.max_x + 1e-9
        assert box.min_y - 1e-9 <= y <= box.max_y + 1e-9


def test_sheet_comes_from_the_extent_and_the_background(tmp_path: Path) -> None:
    model = read(tmp_path, plant("", extent=(0, 0, 420, 297)))
    assert model.sheet.box == Box(0, 0, 420, 297)
    assert model.sheet.from_extent
    assert model.sheet.background == "#ffffff"
    assert model.has_graphics
    assert 'viewBox="0 0 420 297"' in render_svg(model)


def test_tiny_sheets_are_scaled_up_by_a_power_of_ten(tmp_path: Path) -> None:
    model = read(
        tmp_path,
        plant(
            f'<Equipment ID="E-1">{polyline((0.1, 0.1), (0.2, 0.2))}</Equipment>',
            extent=(0, 0, 0.42, 0.297),
        ),
    )
    assert scale_up(model.sheet.box) == 1000
    svg = render_svg(model)
    assert 'viewBox="0 0 420 297"' in svg
    assert 'data-scale="1000"' in svg
    assert 'points="100,197 200,97"' in svg
    assert scale_up(Box(0, 0, 420, 297)) == 1
    assert scale_up(Box(0, 0, 0, 0)) == 1


def test_sheet_without_extent_falls_back_to_the_content(tmp_path: Path) -> None:
    model = read(
        tmp_path,
        plant(f'<Equipment ID="E-1">{polyline((10, 10), (30, 20))}</Equipment>', extent=None),
    )
    assert not model.sheet.from_extent
    box = model.sheet.box
    assert box.min_x < 10
    assert box.min_y < 10
    assert box.max_x > 30
    assert box.max_y > 20


def test_declared_units_are_ignored(tmp_path: Path) -> None:
    xml = plant(f'<Equipment ID="E-1">{polyline((1, 1), (2, 2))}</Equipment>')
    in_metres = xml.replace('Units="mm"', 'Units="m"')
    assert render_svg(read(tmp_path, xml, "a.xml")) == render_svg(
        read(tmp_path, in_metres, "b.xml")
    )


def test_catalogue_text_baseline_drops_below_the_anchor_inside_the_symbol(tmp_path: Path) -> None:
    entry = f'<Symbol ComponentName="TAGGED">{text("X", 1, 2, justification="LeftTop")}</Symbol>'
    model = read(tmp_path, plant(placed(name="TAGGED"), catalogue=entry))
    assert 'x="0" y="2" transform="translate(1 2) rotate(0) scale(1 -1)"' in render_svg(model)
