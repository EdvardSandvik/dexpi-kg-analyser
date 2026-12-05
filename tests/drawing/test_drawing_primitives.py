"""Each primitive on a small synthetic file: what the reader reads and what the SVG writer writes.

Sheet ``0..100`` by ``0..50``, so a drawing point (x, y) is SVG (x, 50 - y) (research note
``docs/research/proteus-graphics.md`` section 2.2).
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from drawing_helpers import BLACK, numbers, plant, polyline, position, read, text

from dexpi_kg.drawing import geometry
from dexpi_kg.drawing.model import Primitive, Style
from dexpi_kg.drawing.reader import HATCH, MULTI_LINE, NO_POINTS, SLANT, UNSUPPORTED
from dexpi_kg.drawing.svg import escape, number, render_svg


def drawn(tmp_path: Path, body: str) -> tuple[list[Primitive], str]:
    model = read(tmp_path, plant(f'<Equipment ID="E-1">{body}</Equipment>'))
    primitives = [item.primitive for item in model.items if item.primitive is not None]
    return primitives, render_svg(model)


def content_lines(svg: str) -> list[str]:
    lines = svg.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith('<g class="content"'))
    return lines[start + 1 : -2]


def test_polyline_is_absolute_with_the_y_axis_flipped(tmp_path: Path) -> None:
    primitives, svg = drawn(tmp_path, polyline((10, 20), (30, 40)))
    assert primitives[0].points == ((10.0, 20.0), (30.0, 40.0))
    (line,) = content_lines(svg)
    assert 'points="10,30 30,10"' in line
    assert 'stroke="#000000" stroke-width="0.5"' in line
    assert 'data-owner="E-1"' in line


def test_colour_is_rounded_from_r_g_b(tmp_path: Path) -> None:
    olive = '<Presentation R="0.50196" G="0.50196" B="0" LineType="0" LineWeight="0.5"/>'
    _, svg = drawn(tmp_path, polyline((0, 0), (1, 1), presentation=olive))
    assert 'stroke="#808000"' in svg


def test_line_type_two_is_dashed_in_multiples_of_the_width(tmp_path: Path) -> None:
    dashed = '<Presentation R="0" G="0" B="1" LineType="2" LineWeight="0.5"/>'
    _, svg = drawn(tmp_path, polyline((0, 0), (10, 0), presentation=dashed))
    assert 'stroke-dasharray="2.5 3.5"' in svg


def test_a_line_without_weight_gets_a_thin_default(tmp_path: Path) -> None:
    _, svg = drawn(
        tmp_path, polyline((0, 0), (10, 0), presentation='<Presentation R="0" G="0" B="0"/>')
    )
    assert 'stroke-width="0.05"' in svg  # 100 * 0.0005


def test_line_and_center_line_are_polylines(tmp_path: Path) -> None:
    primitives, svg = drawn(
        tmp_path,
        polyline((0, 0), (5, 5), tag="Line") + polyline((1, 1), (2, 2), (3, 1), tag="CenterLine"),
    )
    assert [p.kind for p in primitives] == ["polyline", "polyline"]
    assert [p.source for p in primitives] == ["Line", "CenterLine"]
    assert svg.count("<polyline") == 2


@pytest.mark.parametrize("points", [(), ((1.0, 1.0),)])
def test_center_line_with_fewer_than_two_points_is_skipped_and_counted(
    tmp_path: Path, points: tuple[tuple[float, float], ...]
) -> None:
    model = read(
        tmp_path,
        plant(
            f'<PipingNetworkSegment ID="S-1">{polyline(*points, tag="CenterLine")}'
            "</PipingNetworkSegment>"
        ),
    )
    assert model.items == ()
    assert dict(model.not_drawn) == {NO_POINTS.format(tag="CenterLine"): 1}


@pytest.mark.parametrize(
    ("filled", "expected"),
    [("", 'fill="'), ("Solid", 'fill="#000000"'), ("Hatch", 'fill-opacity="0.25"')],
)
def test_shape_is_a_closed_polygon_filled_as_stated(
    tmp_path: Path, filled: str, expected: str
) -> None:
    attribute = f' Filled="{filled}"' if filled else ""
    shape = (
        f'<Shape NumPoints="4"{attribute}>{BLACK}'
        '<Coordinate X="0" Y="0"/><Coordinate X="10" Y="0"/>'
        '<Coordinate X="0" Y="10"/><Coordinate X="0" Y="0"/></Shape>'
    )
    model = read(tmp_path, plant(f'<Equipment ID="E-1">{shape}</Equipment>'))
    (line,) = content_lines(render_svg(model))
    assert line.startswith("<polygon")
    assert 'points="0,50 10,50 0,40 0,50"' in line
    if filled:
        assert expected in line
    else:
        assert "fill=" not in line
    assert dict(model.not_drawn) == ({HATCH: 1} if filled == "Hatch" else {})


def test_circle_centre_radius_and_fill(tmp_path: Path) -> None:
    circle = f'<Circle Radius="5" Filled="Solid">{BLACK}{position(20, 10)}</Circle>'
    primitives, svg = drawn(tmp_path, circle)
    assert primitives[0].kind == "circle"
    assert primitives[0].radius == 5
    (line,) = content_lines(svg)
    assert 'cx="20" cy="40" r="5"' in line
    assert 'fill="#000000"' in line


def test_ellipse_axes_follow_the_reference_direction(tmp_path: Path) -> None:
    cos, sin = math.cos(math.radians(30)), math.sin(math.radians(30))
    ellipse = (
        f'<Ellipse PrimaryAxis="8" SecondaryAxis="3">{BLACK}{position(50, 25, cos, sin)}</Ellipse>'
    )
    primitives, svg = drawn(tmp_path, ellipse)
    assert primitives[0].rotation == pytest.approx(30)
    (line,) = content_lines(svg)
    assert 'cx="50" cy="25" rx="8" ry="3" transform="rotate(-30 50 25)"' in line
    box = geometry.primitive_box(primitives[0])
    assert box.max_x - 50 == pytest.approx(math.hypot(8 * cos, 3 * sin), rel=0.02)


def arc_xml(
    start: float, end: float, *, curve: str = "Circle", reference: tuple[float, float] = (1, 0)
) -> str:
    size = 'Radius="10"' if curve == "Circle" else 'PrimaryAxis="10" SecondaryAxis="5"'
    inner = f"<{curve} {size}>{BLACK}{position(50, 25, *reference)}</{curve}>"
    return f'<TrimmedCurve StartAngle="{start}" EndAngle="{end}">{inner}</TrimmedCurve>'


def test_arc_runs_anti_clockwise_from_start_to_end(tmp_path: Path) -> None:
    primitives, svg = drawn(tmp_path, arc_xml(0, 90))
    assert (primitives[0].kind, primitives[0].start, primitives[0].end) == ("arc", 0, 90)
    (line,) = content_lines(svg)
    # from (60, 25) to (50, 35) in the drawing; in SVG (60, 25) to (50, 15), drawn clockwise
    # on screen (sweep flag 0 because the y axis is flipped), small arc
    assert 'd="M 60 25 A 10 10 0 0 0 50 15"' in line


def test_arc_across_zero_and_large_arc_flag(tmp_path: Path) -> None:
    _, svg = drawn(tmp_path, arc_xml(350, 80) + arc_xml(0, 270))
    first, second = content_lines(svg)
    assert " 0 0 0 " in first  # 90 degrees: small arc
    assert " 0 1 0 " in second  # 270 degrees: large arc


def test_arc_with_equal_angles_is_a_full_circle_in_two_halves(tmp_path: Path) -> None:
    _, svg = drawn(tmp_path, arc_xml(45, 45))
    (line,) = content_lines(svg)
    assert line.count(" A ") == 2


def test_arc_angles_count_from_the_reference_direction(tmp_path: Path) -> None:
    primitives, svg = drawn(tmp_path, arc_xml(0, 90, reference=(0, 1)))
    assert primitives[0].rotation == pytest.approx(90)
    (line,) = content_lines(svg)
    start = numbers(line.split('d="M ')[1])[:2]
    assert start == pytest.approx([50, 15])  # the arc starts at the top, (50, 35) in the drawing


def test_elliptical_arc_bounds_and_path(tmp_path: Path) -> None:
    primitives, svg = drawn(tmp_path, arc_xml(0, 180, curve="Ellipse"))
    box = geometry.primitive_box(primitives[0])
    assert (box.min_x, box.max_x) == pytest.approx((40, 60))
    assert box.max_y == pytest.approx(30)
    assert "A 10 5 0 0 0" in svg


def test_arc_sweep() -> None:
    assert geometry.arc_sweep(0, 90) == 90
    assert geometry.arc_sweep(350, 80) == 90
    assert geometry.arc_sweep(90, 0) == 270
    assert geometry.arc_sweep(10, 10) == 360


def test_trimmed_curve_without_a_curve_is_skipped(tmp_path: Path) -> None:
    model = read(
        tmp_path,
        plant('<Equipment ID="E-1"><TrimmedCurve StartAngle="0" EndAngle="1"/></Equipment>'),
    )
    assert model.items == ()
    assert model.not_drawn[0][1] == 1


#: Justification, ``text-anchor`` and the SVG y of the baseline for an anchor at SVG y 30 and a
#: text height of 2: one height below the anchor for Top, half for Center, none for Bottom (the
#: rule of the stored reference pictures, ``test_drawing_reference.py``).
JUSTIFICATIONS = [
    ("LeftTop", "start", "32"),
    ("LeftCenter", "start", "31"),
    ("LeftBottom", "start", "30"),
    ("CenterTop", "middle", "32"),
    ("CenterCenter", "middle", "31"),
    ("CenterBottom", "middle", "30"),
    ("RightTop", "end", "32"),
    ("RightCenter", "end", "31"),
    ("RightBottom", "end", "30"),
]


@pytest.mark.parametrize(("justification", "anchor", "baseline"), JUSTIFICATIONS)
def test_each_text_justification(
    tmp_path: Path, justification: str, anchor: str, baseline: str
) -> None:
    primitives, svg = drawn(tmp_path, text("AB", 10, 20, justification=justification))
    (line,) = content_lines(svg)
    assert f'text-anchor="{anchor}"' in line
    assert "dominant-baseline" not in line
    assert f'x="10" y="{baseline}"' in line
    assert 'font-size="2"' in line
    # the estimated box puts the anchor at the named point of the box
    box = geometry.primitive_box(primitives[0])
    horizontal, vertical = geometry.justification_parts(justification)
    x = {"Left": box.min_x, "Center": (box.min_x + box.max_x) / 2, "Right": box.max_x}[horizontal]
    y = {"Bottom": box.min_y, "Center": (box.min_y + box.max_y) / 2, "Top": box.max_y}[vertical]
    assert (x, y) == pytest.approx((10, 20))
    assert box.width == pytest.approx(2 * 0.6 * 2)
    # and the baseline is the bottom of that box
    assert float(baseline) == pytest.approx(30 + (20 - box.min_y))


@pytest.mark.parametrize("justification", [None, "Middle", ""])
def test_missing_or_unknown_justification_is_left_bottom(
    tmp_path: Path, justification: str | None
) -> None:
    _, svg = drawn(tmp_path, text("A", 10, 20, justification=justification))
    assert 'x="10" y="30"' in svg
    assert 'text-anchor="start"' in svg


def test_text_angle_rotates_anti_clockwise_around_the_anchor(tmp_path: Path) -> None:
    primitives, svg = drawn(tmp_path, text("ABCD", 10, 20, angle=90))
    assert 'transform="rotate(-90 10 30)"' in svg
    box = geometry.primitive_box(primitives[0])
    # a horizontal text turned by 90 degrees runs upwards from the anchor
    assert (box.min_y, box.max_y) == pytest.approx((20, 20 + 4 * 0.6 * 2))
    assert box.max_x == pytest.approx(10)


def test_the_baseline_drop_turns_with_the_text(tmp_path: Path) -> None:
    # the drop is written before the rotation around the anchor, so it is measured across the text
    _, svg = drawn(tmp_path, text("ABCD", 10, 20, angle=90, justification="CenterCenter"))
    assert 'x="10" y="31" transform="rotate(-90 10 30)"' in svg


def test_text_and_attributes_are_escaped(tmp_path: Path) -> None:
    model = read(
        tmp_path,
        plant(f'<Equipment ID="E&amp;&quot;1">{text("a&lt;b&gt;&amp;&quot;c", 1, 1)}</Equipment>'),
    )
    svg = render_svg(model)
    assert ">a&lt;b&gt;&amp;&quot;c</text>" in svg
    assert 'data-owner="E&amp;&quot;1"' in svg
    assert escape("'") == "&#39;"


def test_text_bound_to_attributes_prints_string_and_keeps_item_ids(tmp_path: Path) -> None:
    bound = (
        "<TextStringFormatSpecification>"
        '<ObjectAttributesReference ItemID="P-1" DependantAttribute="x"/>'
        '<ObjectAttributesReference ItemID="P-2" DependantAttribute="y"/>'
        '<ObjectAttributesReference ItemID="P-1" DependantAttribute="z"/>'
        "</TextStringFormatSpecification>"
    )
    model = read(
        tmp_path, plant(f'<Equipment ID="E-1">{text("T1", 1, 1, extra=bound)}</Equipment>')
    )
    (item,) = model.items
    assert item.refers == ("P-1", "P-2")
    assert ">T1</text>" in render_svg(model)


def test_multi_line_text_and_slant_are_counted(tmp_path: Path) -> None:
    multi = (
        '<Text Font="Calibri" Height="2" Width="0"><Presentation R="0" G="0" B="0"/>'
        f"{position(1, 1)}<String>a</String></Text>"
    )
    slanted = text("S", 1, 1).replace('Width="0"', 'Width="0" SlantAngle="15"')
    model = read(tmp_path, plant(f'<Equipment ID="E-1">{multi}{slanted}</Equipment>'))
    assert len(model.items) == 1
    assert dict(model.not_drawn) == {MULTI_LINE: 1, SLANT: 1}


@pytest.mark.parametrize("tag", ["BsplineCurve", "CompositeCurve", "Plane"])
def test_constructs_without_a_public_sample_are_counted_not_drawn(tmp_path: Path, tag: str) -> None:
    model = read(tmp_path, plant(f'<Equipment ID="E-1"><{tag}/></Equipment>'))
    assert model.items == ()
    assert dict(model.not_drawn) == {UNSUPPORTED.format(tag=tag): 1}


def test_bad_numbers_fall_back_instead_of_failing(tmp_path: Path) -> None:
    bad = (
        '<PolyLine NumPoints="2"><Presentation R="x" G="0" B="0" LineWeight="nan"/>'
        '<Coordinate X="a" Y="1"/><Coordinate X="2" Y="inf"/></PolyLine>'
    )
    primitives, svg = drawn(tmp_path, bad)
    assert primitives[0].points == ((0.0, 1.0), (2.0, 0.0))
    assert primitives[0].style == Style(colour="#000000", weight=None, line_type="0")
    assert "nan" not in svg
    assert "inf" not in svg


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0.0, "0"),
        (-0.0000001, "0"),
        (1.5, "1.5"),
        (1e-7, "0"),
        (0.000123, "0.000123"),
        (1e9, "1000000000"),
        (math.nan, "0"),
    ],
)
def test_number_format_is_fixed(value: float, expected: str) -> None:
    assert number(value) == expected
