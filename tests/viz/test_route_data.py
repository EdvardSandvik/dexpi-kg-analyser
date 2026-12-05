"""The order evidence of a segment and the route data of a page.

``orderEvidence`` describes the file, not a finding: ``stated``, ``fileOrder``, ``unknown`` and
``contradicted`` each have a synthetic file here. The route data block is compact, sorted and
the same bytes for the same input.
"""

# ruff: noqa: PT018

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from route_helpers import (
    SCHEMA,
    Equipment,
    Plant,
    Segment,
    segment_evidence,
    standard_plant,
    view_of_plant,
)
from viz_helpers import COMPLETE_14, PUBLIC_FILES, view_of

from dexpi_kg.viz.render import embed_json
from dexpi_kg.viz.routes import build_route_data

VALUES = {"stated", "fileOrder", "unknown", "contradicted"}


def _evidence(tmp_path: Path, *segments: Segment) -> dict[str, Any]:
    plant = Plant(
        equipment=[
            Equipment("Pump-1", "P-1", ("P-1-N1",)),
            Equipment("Tank-1", "T-1", ("T-1-N1",)),
        ],
        segments=list(segments),
    )
    return segment_evidence(view_of_plant(plant, tmp_path))


def test_stated_when_both_ends_are_named_and_at_most_one_item_lies_between(tmp_path: Path) -> None:
    found = _evidence(
        tmp_path,
        Segment("none", start="P-1-N1", end="T-1-N1"),
        Segment(
            "one", items=(("V1", "GlobeValve", None),), start="P-1-N1", end="T-1-N1", system="B"
        ),
    )
    assert found == {"none": "stated", "one": "stated"}


def test_file_order_when_two_or_more_items_lie_between_the_stated_ends(tmp_path: Path) -> None:
    items = (("V1", "GlobeValve", None), ("V2", "GlobeValve", None))
    found = _evidence(tmp_path, Segment("two", items=items, start="P-1-N1", end="T-1-N1"))
    assert found == {"two": "fileOrder"}


def test_unknown_without_a_connection_or_with_an_end_missing(tmp_path: Path) -> None:
    items = (("V1", "GlobeValve", None),)
    found = _evidence(
        tmp_path,
        Segment("bare", items=items),
        Segment("start-only", items=(("V2", "GlobeValve", None),), start="P-1-N1", system="B"),
        Segment("end-only", items=(("V3", "GlobeValve", None),), end="T-1-N1", system="C"),
    )
    assert found == {"bare": "unknown", "start-only": "unknown", "end-only": "unknown"}


def test_unknown_when_an_end_does_not_resolve(tmp_path: Path) -> None:
    found = _evidence(tmp_path, Segment("dangling", start="P-1-N1", end="No-Such-Item"))
    assert found == {"dangling": "unknown"}


def test_contradicted_when_a_stated_end_lies_inside_the_segment(tmp_path: Path) -> None:
    items = (("V1", "GlobeValve", None), ("V2", "GlobeValve", None))
    found = _evidence(
        tmp_path,
        Segment("start-inside", items=items, start="V2", end="T-1-N1"),
        Segment(
            "end-inside",
            items=(("V3", "GlobeValve", None), ("V4", "GlobeValve", None)),
            start="P-1-N1",
            end="V3",
            system="B",
        ),
    )
    assert found == {"start-inside": "contradicted", "end-inside": "contradicted"}


def test_contradicted_wins_over_a_missing_end(tmp_path: Path) -> None:
    items = (("V1", "GlobeValve", None), ("V2", "GlobeValve", None))
    assert _evidence(tmp_path, Segment("s", items=items, start="V2")) == {"s": "contradicted"}


def test_every_segment_of_every_public_file_has_one_of_the_four_values() -> None:
    seen = set()
    for path in [COMPLETE_14, *PUBLIC_FILES]:
        found = segment_evidence(view_of(path))
        assert set(found.values()) <= VALUES
        seen.update(found.values())
    assert {"stated", "fileOrder", "unknown"} <= seen


def test_the_property_is_in_the_schema_and_is_not_a_finding() -> None:
    prop = next(p for p in SCHEMA.properties if p.name == "orderEvidence")
    assert prop.applies_to == ("PipingNetworkSegment",)
    assert prop.required


# ------------------------------------------------------------------------------- route data


def test_route_data_holds_what_the_list_shows(tmp_path: Path) -> None:
    view = view_of_plant(standard_plant(), tmp_path)
    data = build_route_data(view, SCHEMA)
    assert sorted(data) == [
        "classes",
        "connectors",
        "links",
        "nodes",
        "nozzles",
        "prefix",
        "segments",
    ]
    nodes = [[data["prefix"] + row[0], *row[1:]] for row in data["nodes"]]
    by_tag = {row[3]: row for row in nodes if row[3]}
    assert {tag for tag in by_tag if by_tag[tag][1] == "e"} == {
        "P-101",
        "V-101",
        "T-101",
        "X-101",
        "T-102",
        "Z-101",
        "E-101",
        "W-101",
    }
    assert data["classes"][by_tag["HV 01"][2]] == "GlobeValve"
    assert sorted(data["segments"]) == [
        ["S1", "L-0101", "fileOrder", 0],
        ["S2", "L-0102", "stated", 0],
        ["S3", "L-0103", "stated", 0],
        ["S4", "L-0103", "stated", 0],
        ["S5", "L-0104", "unknown", 0],
    ]
    iris = {node.iri for node in view.nodes}
    assert {row[0] for row in nodes} <= iris
    assert len(data["nozzles"]) == 9
    # the edges are the CONNECTED_TO edges of the graph, nothing else
    assert len(data["links"]) == sum(1 for e in view.edges if e.type == "CONNECTED_TO")
    assert data["connectors"][0][1:] == ["DRW-9", "C-7", 0]


def test_direction_codes_follow_flows_to(tmp_path: Path) -> None:
    data = build_route_data(view_of_plant(standard_plant(), tmp_path), SCHEMA)
    segments = data["segments"]
    flow_by_segment = {segments[s][0]: set() for _, _, s, _ in data["links"] if s >= 0}
    for _, _, segment, flow in data["links"]:
        flow_by_segment[segments[segment][0]].add(flow)
    assert flow_by_segment["S2"] == {3}  # dual flow: both ways
    assert flow_by_segment["S1"] == {1}  # the segment's orientation
    assert flow_by_segment["S5"] == {1}


def test_unconnected_segments_have_no_direction(tmp_path: Path) -> None:
    plant = Plant(
        equipment=[Equipment("Pump-1", "P-1", ("P-1-N1",))],
        segments=[Segment("s", items=(("V1", "GlobeValve", None),))],
    )
    data = build_route_data(view_of_plant(plant, tmp_path), SCHEMA)
    assert data["links"] == []


def test_no_equipment_and_no_piping_link_gives_no_route_data() -> None:
    from dataclasses import replace

    view = view_of(COMPLETE_14)
    bare = replace(
        view,
        nodes=tuple(n for n in view.nodes if n.label != "Equipment"),
        edges=tuple(e for e in view.edges if e.type != "CONNECTED_TO"),
    )
    assert build_route_data(bare, SCHEMA) == {}


def test_the_same_graph_gives_the_same_bytes(tmp_path: Path) -> None:
    first = embed_json(build_route_data(view_of_plant(standard_plant(), tmp_path), SCHEMA))
    other = tmp_path / "other"
    other.mkdir()
    second = embed_json(build_route_data(view_of_plant(standard_plant(), other), SCHEMA))
    assert first == second
    assert "<" not in first and ">" not in first and "&" not in first
    assert json.loads(first)["prefix"].startswith("https://")


def test_route_data_stays_small_on_the_largest_public_example() -> None:
    biggest = max(PUBLIC_FILES, key=lambda p: p.stat().st_size)
    text = embed_json(build_route_data(view_of(biggest), SCHEMA))
    assert len(text) < 0.1 * biggest.stat().st_size


def test_pipes_are_not_judged_for_the_order_evidence(tmp_path: Path) -> None:
    """A centre line next to two items does not make a third element."""
    items = (("V1", "GlobeValve", None), ("V2", "GlobeValve", None))
    found = _evidence(
        tmp_path,
        Segment("pipe-and-one", items=items[:1], pipe=True, start="P-1-N1", end="T-1-N1"),
        Segment("pipe-and-two", items=items, pipe=True, start="P-1-N1", end="T-1-N1", system="B"),
        Segment("pipe-only", pipe=True, start="P-1-N1", end="T-1-N1", system="C"),
    )
    assert found == {
        "pipe-and-one": "stated",
        "pipe-and-two": "fileOrder",
        "pipe-only": "stated",
    }


def _rows(tmp_path: Path, *segments: Segment) -> dict[str, Any]:
    plant = Plant(
        equipment=[
            Equipment("Pump-1", "P-1", ("P-1-N1",)),
            Equipment("Tank-1", "T-1", ("T-1-N1",)),
        ],
        segments=list(segments),
    )
    return build_route_data(view_of_plant(plant, tmp_path), SCHEMA)


def test_line_tag_is_the_segment_number_then_the_pipeline_tag_attribute(tmp_path: Path) -> None:
    def seg(name: str, number: str | None, tag: str | None, system: str) -> Segment:
        item = ((f"V{name}", "GlobeValve", None),)
        return Segment(name, number, item, "P-1-N1", "T-1-N1", pipeline_tag=tag, system=system)

    data = _rows(
        tmp_path,
        seg("a", "S1", "8-WS-1", "A"),
        seg("b", None, "8-WS-2", "B"),
        seg("c", None, None, "C"),
    )
    rows = sorted(data["segments"])
    # the DEXPI number first (the attribute is ignored), then the attribute (flagged), then nothing
    assert rows == [["", "", "stated", 0], ["8-WS-2", "", "stated", 1], ["S1", "", "stated", 0]]


def test_target_drawing_is_dexpi_first_then_the_unnamed_attribute_then_none(tmp_path: Path) -> None:
    data = _rows(
        tmp_path,
        Segment(
            "a", "S1", start="P-1-N1", connectors=(("Off-A", "DRW-1", "1"),), unnamed_drawing="X-9"
        ),
        Segment(
            "b",
            "S2",
            start="T-1-N1",
            connectors=(("Off-B", "", "2"),),
            unnamed_drawing="DRW-2",
            system="B",
        ),
        Segment("c", "S3", start="P-1-N1", connectors=(("Off-C", "", "3"),), system="C"),
    )
    rows = sorted(data["connectors"], key=lambda r: r[2])
    assert [r[1:] for r in rows] == [["DRW-1", "1", 0], ["DRW-2", "2", 1], ["", "3", 0]]


def test_stated_ends_that_are_the_first_and_last_items_are_stated(tmp_path: Path) -> None:
    items = (("V1", "GlobeValve", None), ("V2", "GlobeValve", None))
    others = (("W1", "GlobeValve", None), ("W2", "GlobeValve", None), ("W3", "GlobeValve", None))
    found = _evidence(
        tmp_path,
        Segment("two", items=items, start="V1", end="V2"),
        Segment("three", items=others, start="W1", end="W3", system="B"),  # one between them
    )
    assert found == {"two": "stated", "three": "stated"}


def test_a_stated_end_that_is_a_pipe_is_not_a_contradiction(tmp_path: Path) -> None:
    """The model is changed so that the source item of a segment is its own centre line."""
    from dataclasses import replace

    from route_helpers import BUILD, plant_xml

    from dexpi_kg.kg import build_graph
    from dexpi_kg.model import Pipe, PipingNetworkSegment, ResolvedReference
    from dexpi_kg.readers import default_context, read_file

    plant = Plant(
        equipment=[
            Equipment("Pump-1", "P-1", ("P-1-N1",)),
            Equipment("Tank-1", "T-1", ("T-1-N1",)),
        ],
        segments=[
            Segment(
                "s", items=(("V1", "GlobeValve", None),), pipe=True, start="P-1-N1", end="T-1-N1"
            )
        ],
    )
    path = tmp_path / "p.xml"
    path.write_text(plant_xml(plant), encoding="utf-8")
    model = read_file(path, default_context(path, tmp_path)).model
    assert model is not None
    segment = next(iter(model.of_type(PipingNetworkSegment)))
    pipe = next(key for key in segment.chain if isinstance(model.get(key), Pipe))
    assert segment.connection is not None
    assert isinstance(segment.connection.source_item, ResolvedReference)
    source = replace(segment.connection.source_item, target=pipe)
    changed = replace(segment, connection=replace(segment.connection, source_item=source))
    entities = tuple(changed if e.key == segment.key else e for e in model.entities)
    graph = build_graph(replace(model, entities=entities), BUILD).graph
    (node,) = graph.nodes("PipingNetworkSegment")
    assert graph.properties(node)["orderEvidence"] == "stated"


def test_the_direction_code_tells_dual_flow_from_contradictory_orientations(tmp_path: Path) -> None:
    items = (("V1", "GlobeValve", None), ("V2", "GlobeValve", None))
    plant = Plant(
        equipment=[
            Equipment("Pump-1", "P-1", ("P-1-N1",)),
            Equipment("Tank-1", "T-1", ("T-1-N1",)),
        ],
        segments=[
            Segment(
                "dual", "D", items=items[:1], start="P-1-N1", end="T-1-N1", dual=True, system="A"
            ),
            Segment("bad", "B", items=items, start="V2", end="T-1-N1", system="B"),
        ],
    )
    data = build_route_data(view_of_plant(plant, tmp_path), SCHEMA)
    by_segment: dict[str, set[int]] = {}
    for _, _, segment, flow in data["links"]:
        by_segment.setdefault(data["segments"][segment][0], set()).add(flow)
    assert by_segment["D"] == {3}  # dual flow, said by the file
    assert by_segment["B"] == {1, 4}  # V2 to the tank is oriented; V1 and V2 contradict each other


def test_a_pipe_before_a_stated_end_stays_stated_but_its_link_is_contradictory(
    tmp_path: Path,
) -> None:
    """The unsupported chain link is not limited to contradicted segments."""
    plant = Plant(
        equipment=[
            Equipment("Pump-1", "P-1", ("P-1-N1",)),
            Equipment("Tank-1", "T-1", ("T-1-N1",)),
        ],
        segments=[
            Segment("s0", "S0", start="P-1-N1", end="V1", system="A"),
            Segment(
                "s", "S", items=(("V1", "GlobeValve", None),), pipe=True, start="V1", end="T-1-N1"
            ),
        ],
    )
    view = view_of_plant(plant, tmp_path)
    assert segment_evidence(view)["s"] == "stated"
    data = build_route_data(view, SCHEMA)
    assert 4 in {flow for _, _, _, flow in data["links"]}


def test_every_item_lists_the_segment_it_belongs_to(tmp_path: Path) -> None:
    plant = Plant(
        equipment=[
            Equipment("Pump-1", "P-1", ("P-1-N1",)),
            Equipment("Tank-1", "T-1", ("T-1-N1",)),
        ],
        segments=[
            Segment("s2", "S2", start="P-1-N1", end="V1", system="A"),
            Segment(
                "s1",
                "S1",
                items=(("V1", "GlobeValve", "HV1"),),
                start="V1",
                end="T-1-N1",
                system="B",
            ),
        ],
    )
    data = build_route_data(view_of_plant(plant, tmp_path), SCHEMA)
    valve = next(row for row in data["nodes"] if row[3] == "HV1")
    assert [data["segments"][i][0] for i in valve[4]] == ["S1"]
    nozzle = next(row for row in data["nodes"] if row[1] == "n")
    assert len(nozzle) == 4  # a nozzle belongs to no segment
