"""Owners, boxes and borrowing (architecture decision record 0012 decision 7, research note 3)."""

from __future__ import annotations

from pathlib import Path

import pytest
from drawing_helpers import plant, polyline, position, read, text

from dexpi_kg.drawing.model import Box, DrawingModel, Located
from dexpi_kg.drawing.reader import DEFAULT_SHEET, MIN_BOX_SHARE

ARROW = f'<Equipment ComponentName="ARROW">{polyline((0, 0), (10, 0))}</Equipment>'


def located(model: DrawingModel) -> dict[str, Located]:
    return {element.element_id: element for element in model.elements}


def test_primitives_belong_to_the_nearest_plant_item(tmp_path: Path) -> None:
    body = (
        f'<Equipment ID="E-1" ComponentName="ARROW">{position(10, 10)}'
        f'<Label ID="L-1">{text("T", 1, 1)}</Label>'
        f'<Nozzle ID="N-1">{polyline((0, 0), (1, 1))}</Nozzle></Equipment>'
    )
    border = f"<DrawingBorder>{polyline((0, 0), (100, 0))}</DrawingBorder>"
    model = read(tmp_path, plant(body, catalogue=ARROW, drawing=border))
    owners = [(i.owner, i.annotation, i.is_label) for i in model.items]
    assert owners == [("", "", False), ("E-1", "", False), ("E-1", "L-1", True), ("N-1", "", False)]


def test_annotation_items_count_with_their_segment(tmp_path: Path) -> None:
    body = (
        f'<PipingNetworkSegment ID="S-1">{polyline((0, 0), (20, 0), tag="CenterLine")}'
        f'<PipeFlowArrow ID="A-1" ComponentName="ARROW">{position(20, 10)}</PipeFlowArrow>'
        "</PipingNetworkSegment>"
    )
    model = read(tmp_path, plant(body, catalogue=ARROW))
    where = located(model)
    assert model.items[1].owner == "S-1"
    assert model.items[1].annotation == "A-1"
    assert where["S-1"].how == "own"
    assert where["S-1"].box == Box(0, 0, 30, 10)
    assert where["A-1"].how == "own"
    assert where["A-1"].box == Box(20, 9.5, 30, 10.5)


def test_own_box_is_grown_to_the_minimum_size(tmp_path: Path) -> None:
    model = read(tmp_path, plant(f'<Equipment ID="E-1">{polyline((5, 5), (5, 5.2))}</Equipment>'))
    box = located(model)["E-1"].box
    assert box is not None
    minimum = 100 * MIN_BOX_SHARE
    assert box.width == pytest.approx(minimum)
    assert box.height == pytest.approx(minimum)
    assert (box.min_x + box.max_x) / 2 == pytest.approx(5)


def test_node_with_a_position_is_located_at_it(tmp_path: Path) -> None:
    body = (
        '<Nozzle ID="N-1"><ConnectionPoints NumPoints="2"><Node ID="N-1-0"/>'
        f'<Node ID="N-1-1">{position(40, 30)}</Node></ConnectionPoints></Nozzle>'
    )
    where = located(read(tmp_path, plant(body)))
    assert where["N-1-1"].how == "own"
    assert where["N-1-1"].box == Box(39.5, 29.5, 40.5, 30.5)
    assert where["N-1"].how == "children"
    assert where["N-1"].via == ("N-1-1",)
    assert where["N-1-0"].how == "parent"
    assert where["N-1-0"].via == ("N-1",)


def test_element_without_geometry_borrows_from_its_label(tmp_path: Path) -> None:
    label = f'<Label ID="L-1">{polyline((10, 10), (20, 12))}</Label>'
    body = f'<PipingNetworkSystem ID="P-1">{label}</PipingNetworkSystem>'
    where = located(read(tmp_path, plant(body)))
    assert where["P-1"].how == "label"
    assert where["P-1"].via == ("L-1",)
    assert where["P-1"].box == Box(10, 10, 20, 12)


def test_element_named_by_a_text_borrows_that_text(tmp_path: Path) -> None:
    bound = (
        "<TextStringFormatSpecification>"
        '<ObjectAttributesReference ItemID="C-1"/></TextStringFormatSpecification>'
    )
    body = (
        f'<Equipment ID="E-1">{polyline((0, 0), (40, 40))}'
        f'<Label ID="L-1">{text("chamber", 10, 10, extra=bound)}</Label>'
        '<Equipment ID="C-1"/></Equipment>'
    )
    where = located(read(tmp_path, plant(body)))
    assert where["C-1"].how == "label"
    assert where["C-1"].via == ("L-1",)


def test_element_without_geometry_borrows_from_its_children(tmp_path: Path) -> None:
    body = (
        '<PipingNetworkSystem ID="P-1">'
        f'<PipingNetworkSegment ID="S-1">{polyline((0, 0), (20, 0), tag="CenterLine")}'
        "</PipingNetworkSegment>"
        f'<PipingNetworkSegment ID="S-2">{polyline((20, 0), (20, 30), tag="CenterLine")}'
        "</PipingNetworkSegment>"
        '<PipingNetworkSegment ID="S-3"/>'
        "</PipingNetworkSystem>"
    )
    where = located(read(tmp_path, plant(body)))
    assert where["P-1"].how == "children"
    assert where["P-1"].via == ("S-1", "S-2")
    assert where["P-1"].box == Box(0, 0, 20, 30)
    assert where["S-3"].how == "parent"
    assert where["S-3"].via == ("P-1",)


def test_element_without_geometry_borrows_from_its_parent(tmp_path: Path) -> None:
    inner = '<Equipment ID="E-1-1"><Equipment ID="E-1-1-1"/></Equipment>'
    body = f'<Equipment ID="E-1">{polyline((0, 0), (30, 20))}{inner}</Equipment>'
    where = located(read(tmp_path, plant(body)))
    assert where["E-1-1"].how == "parent"
    assert where["E-1-1"].via == ("E-1",)
    assert where["E-1-1-1"].how == "parent"
    assert where["E-1-1-1"].via == ("E-1",)
    assert where["E-1-1"].box == Box(0, 0, 30, 20)


def test_element_without_geometry_borrows_from_associated_elements(tmp_path: Path) -> None:
    body = (
        f'<ProcessInstrumentationFunction ID="F-1">{polyline((5, 5), (15, 15))}'
        "</ProcessInstrumentationFunction>"
        '<InstrumentationLoopFunction ID="Loop-1">'
        '<Association Type="is a collection including" ItemID="F-1"/>'
        '<Association Type="x" ItemID="Missing-1"/></InstrumentationLoopFunction>'
    )
    where = located(read(tmp_path, plant(body)))
    assert where["Loop-1"].how == "associated"
    assert where["Loop-1"].via == ("F-1",)


def test_element_that_cannot_be_located_is_listed(tmp_path: Path) -> None:
    model = read(tmp_path, plant('<Equipment ID="E-9"/>'))
    assert located(model)["E-9"] == Located("E-9", "Equipment", "none", None)


def test_catalogue_entries_are_not_elements(tmp_path: Path) -> None:
    catalogue = (
        f'<Equipment ID="Shape-1" ComponentName="ARROW">{polyline((0, 0), (1, 0))}</Equipment>'
    )
    model = read(tmp_path, plant('<Equipment ID="E-1"/>', catalogue=catalogue))
    assert [e.element_id for e in model.elements] == ["E-1"]


def test_file_without_graphics_gives_an_empty_model(tmp_path: Path) -> None:
    body = (
        '<Equipment ID="E-1"><Nozzle ID="N-1"/></Equipment>'
        '<PipingNetworkSegment ID="S-1"><CenterLine NumPoints="0"/></PipingNetworkSegment>'
    )
    model = read(tmp_path, plant(body, extent=None))
    assert not model.has_graphics
    assert model.items == ()
    assert model.sheet.box == DEFAULT_SHEET
    assert not model.sheet.from_extent
    assert {e.how for e in model.elements} == {"none"}
    assert [e.element_id for e in model.elements] == ["E-1", "N-1", "S-1"]
    assert sum(count for _, count in model.not_drawn) == 1


def test_a_file_that_cannot_be_parsed_states_the_problem(tmp_path: Path) -> None:
    model = read(tmp_path, "<PlantModel><Equipment></PlantModel>")
    assert model.problem
    assert not model.has_graphics
    assert model.items == ()
