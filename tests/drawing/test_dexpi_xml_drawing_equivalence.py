"""The drawing of the DEXPI 2.0.1 reference P&ID equals the drawing of its 1.3 counterpart C01V04.

The 2.0.1 reference P&ID (``dexpi-2.0.1/reference_pid.xml``, DEXPI XML, y axis down) is the 1.3
example C01 (``dexpi-1.3/C01V04-VER.EX01.xml``, Proteus, y axis up) carried over by the DEXPI
initiative. After the coordinate transform of the 2.0 graphics reader (record 0012, amendment of
2026-12-20, G-01), both give the same drawing model, compared here primitive by primitive.

**Matching.** An entry is compared by its owner, its kind, its box, its style and its text. Owners
are matched by ID without hyphens (``PipingNetworkSegment-1`` is ``PipingNetworkSegment1``), as in
the plant model equivalence test (``tests/readers/test_dexpi_xml_equivalence.py``). A 2.0 pipe has
an id and a group of its own; in 1.3 it is a centre line of its segment without an ID, so a pipe's
primitives are compared under its segment. Piping nodes are renumbered in 2.0.1; they are matched
by owner and position among the owner's nodes (``Nozzle1/node1``). A line type is compared by its
dash pattern (Proteus ``2`` and 2.0 ``Dash`` are both [5, 7] times the width).

**Known differences** (asserted, so a change shows):

- D1: six label texts turned by 90 degrees sit 1 to 2.5 mm apart (the two ``F.C.`` fail action
  texts, the three valve numbers ``73KH12-25``, ``66KL21-80`` and one line label): the 2.0.1 file
  states other positions than the 1.3 file (``F.C.`` of ``ControlledActuator1``: 1.3
  (327, 197.5), 2.0.1 (325.5, 102) = (325.5, 195) after the flip). The texts are the same.
- D2: 1.3 lists the label, flow arrow, insulation and slope symbol elements and the signal node
  positions as elements with an ``ID``; 2.0 has no ids for them (its groups carry none), and the
  2.0 pipes, the plant model and the plant metadata have ids that 1.3 has not; the node of
  ``Nozzle19`` (``PipingNode-62``) has no counterpart in 2.0.1. Only the elements in both are
  compared: 150, of them 61 piping nodes.
- D3: the piping node of each of the two blind flanges sits 0.8 mm apart: 1.3 (281, 151.8),
  2.0.1 (281, 146) = (281, 151) after the flip (``PipingNode-27``/``PipingNode36``). The flange
  symbols themselves are at the same place.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import pytest
from lxml import etree

from dexpi_kg.drawing import read_drawing_file
from dexpi_kg.drawing.model import Box, DrawingModel, Item, Located
from dexpi_kg.drawing.svg import DASH_PATTERNS

PUBLIC = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "public"
REFERENCE_20 = PUBLIC / "dexpi-2.0.1" / "reference_pid.xml"
REFERENCE_13 = PUBLIC / "dexpi-1.3" / "C01V04-VER.EX01.xml"
#: Coordinates agree to 0.01 drawing units (the files write up to nine decimals).
TOLERANCE = 0.01
#: D1: owners of the label texts that the 2.0.1 file moved, and the largest move.
MOVED_LABELS = {
    "BallValve3": "73KH12-25",
    "BallValve5": "73KH12-25",
    "ButterflyValve1": "66KL21-80",
    "ControlledActuator1": "F.C.",
    "ControlledActuator2": "F.C.",
    "PipingNetworkSystem5": "MNc 47125 73HG12 25",
}
LARGEST_MOVE = 2.5
#: D3: the nodes of the two blind flanges.
MOVED_NODES = frozenset({"BlindFlange1/node1", "BlindFlange2/node1"})

Key = tuple[object, ...]


@pytest.fixture(scope="module")
def drawings() -> tuple[DrawingModel, DrawingModel]:
    return read_drawing_file(REFERENCE_13), read_drawing_file(REFERENCE_20)


def pipe_segments() -> dict[str, str]:
    """The segment of each 2.0 pipe (a pipe is drawn by its segment in 1.3)."""
    found: dict[str, str] = {}
    for element in etree.parse(str(REFERENCE_20)).iter("Object"):
        if (element.get("type") or "").endswith(".Pipe") and element.get("id"):
            segment = element.getparent().getparent()
            found[element.get("id") or ""] = segment.get("id") or ""
    return found


def owner(item: Item, fold: dict[str, str]) -> str:
    return fold.get(item.owner, item.owner).replace("-", "")


def rounded(box: Box | None) -> tuple[float, ...]:
    assert box is not None
    return tuple(round(v, 2) for v in (box.min_x, box.min_y, box.max_x, box.max_y))


def item_key(item: Item, fold: dict[str, str]) -> Key:
    primitive = item.primitive
    if primitive is None:  # a placed symbol: its box holds the whole placed geometry
        return (owner(item, fold), item.is_label, "symbol", rounded(item.box))
    style = primitive.style
    return (
        owner(item, fold),
        item.is_label,
        primitive.kind,
        rounded(item.box),
        style.colour,
        style.weight,
        DASH_PATTERNS.get(style.line_type, ()),
        primitive.text,
        primitive.justification if primitive.kind == "text" else "",
        round(primitive.rotation, 6) % 360,
    )


def test_both_drawings_have_the_same_sheet_and_the_same_number_of_each_kind(
    drawings: tuple[DrawingModel, DrawingModel],
) -> None:
    old, new = drawings
    assert old.sheet == new.sheet
    kinds = [
        Counter(i.primitive.kind if i.primitive else "symbol" for i in m.items) for m in (old, new)
    ]
    assert kinds[0] == kinds[1] == Counter({"text": 245, "polyline": 167, "symbol": 62})
    assert len(old.catalogue) == len(new.catalogue) == 24
    assert old.not_drawn == new.not_drawn == ()


def test_every_primitive_and_symbol_is_the_same_except_the_moved_labels(
    drawings: tuple[DrawingModel, DrawingModel],
) -> None:
    old, new = drawings
    fold = pipe_segments()
    old_keys = Counter(item_key(i, {}) for i in old.items)
    new_keys = Counter(item_key(i, fold) for i in new.items)
    assert sum((old_keys & new_keys).values()) == 474 - len(MOVED_LABELS)
    only_old, only_new = old_keys - new_keys, new_keys - old_keys
    # D1: the same texts of the same owners, at other positions
    assert sorted((k[0], k[7]) for k in only_old) == sorted(MOVED_LABELS.items())
    assert sorted((k[0], k[7]) for k in only_new) == sorted(MOVED_LABELS.items())
    for key in only_old:
        (moved,) = [k for k in only_new if k[0] == key[0]]
        shift = max(abs(a - b) for a, b in zip(key[3], moved[3], strict=True))
        assert 0 < shift <= LARGEST_MOVE


def test_every_owner_is_drawn_in_the_same_box(
    drawings: tuple[DrawingModel, DrawingModel],
) -> None:
    """The union of an owner's primitives and symbols, apart and for its labels."""
    old, new = drawings
    fold = pipe_segments()

    def boxes(model: DrawingModel, fold: dict[str, str]) -> dict[tuple[str, bool], Box]:
        found: dict[tuple[str, bool], Box] = {}
        for item in model.items:
            if item.owner and item.box is not None:
                key = (owner(item, fold), item.is_label)
                found[key] = found[key].union(item.box) if key in found else item.box
        return found

    old_boxes, new_boxes = boxes(old, {}), boxes(new, fold)
    assert set(old_boxes) == set(new_boxes)
    assert len(old_boxes) == 136
    differ = {
        key
        for key in old_boxes
        if max(
            abs(a - b)
            for a, b in zip(rounded(old_boxes[key]), rounded(new_boxes[key]), strict=True)
        )
        > TOLERANCE
    }
    assert differ == {(name, True) for name in MOVED_LABELS}  # D1


def node_labels(path: Path, *, proteus: bool) -> dict[str, str]:
    """Piping node id -> ``owner/node<i>`` (1-based among the owner's nodes, 1.3 default node
    excluded), owners without hyphens."""
    labels: dict[str, str] = {}
    tree = etree.parse(str(path))
    if proteus:
        for points in tree.iter("ConnectionPoints"):
            owner_id = (points.getparent().get("ID") or "").replace("-", "")
            nodes = [n for n in points if n.tag == "Node"][1:]
            for index, node in enumerate(nodes, start=1):
                if node.get("ID") and node.get("Type") != "signal":
                    labels[node.get("ID") or ""] = f"{owner_id}/node{index}"
        return labels
    for components in tree.iter("Components"):
        if components.get("property") != "Nodes":
            continue
        owner_id = components.getparent().get("id") or ""
        for index, node in enumerate(components, start=1):
            if node.get("id"):
                labels[node.get("id") or ""] = f"{owner_id}/node{index}"
    return labels


def test_every_element_in_both_files_is_located_in_the_same_place(
    drawings: tuple[DrawingModel, DrawingModel],
) -> None:
    """Elements matched by ID without hyphens, piping nodes by owner and position.

    A segment is drawn by its own centre lines in 1.3 (``own``) and by its pipes in 2.0
    (``children``, so its box also holds the components between the pipes); segments are compared
    by their primitives in the test above, not here.
    """
    old, new = drawings
    old_nodes = node_labels(REFERENCE_13, proteus=True)
    new_nodes = node_labels(REFERENCE_20, proteus=False)

    def located(model: DrawingModel, nodes: dict[str, str]) -> dict[str, Located]:
        return {
            nodes.get(e.element_id, e.element_id.replace("-", "")): e
            for e in model.elements
            if e.tag != "PipingNetworkSegment"
        }

    old_located, new_located = located(old, old_nodes), located(new, new_nodes)
    common = sorted(set(old_located) & set(new_located))
    assert len(common) == 150
    assert len([c for c in common if "/node" in c]) == 61  # D2: all 61 piping nodes of 2.0.1
    for name in common:
        before, after = old_located[name], new_located[name]
        assert before.how == after.how, name
        assert before.box is not None
        assert after.box is not None
        if name in MOVED_LABELS or name == "ActuatingSystem2":
            # D1: located by a moved label (ActuatingSystem2: by its actuator's F.C. text)
            continue
        if name in MOVED_NODES:
            # D3: the same box, 0.8 lower on the screen (higher in the model's y-up frame)
            assert after.box.min_y - before.box.min_y == pytest.approx(-0.8), name
            continue
        assert rounded(before.box) == pytest.approx(rounded(after.box), abs=TOLERANCE), name
