"""The shared route search and route list (``routes.js``).

The script is run with Node.js (skipped when it is not installed) on the route data of small
synthetic files: a route through components and a tee, a route through a third equipment item,
no route, mixed flow direction, the nearest of two equal routes, every order evidence value in the
list, and the rules of the script (textContent only, no eval).
"""

# ruff: noqa: E501, PT018

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest
from route_helpers import (
    SCHEMA,
    Equipment,
    Plant,
    Segment,
    standard_plant,
    view_of_plant,
)
from viz_helpers import ROOT

from dexpi_kg.viz.routes import build_route_data

SCRIPT = (ROOT / "src" / "dexpi_kg" / "viz" / "templates" / "routes.js").read_text(encoding="utf-8")
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")

STUB = r"""
function make(tag) {
  return { tag: tag, children: [], textContent: '', className: '', listeners: {},
    appendChild: function (c) { this.children.push(c); return c; },
    removeChild: function (c) { this.children.splice(this.children.indexOf(c), 1); },
    insertBefore: function (c) { this.children.unshift(c); return c; },
    setAttribute: function () {}, addEventListener: function (n, f) { this.listeners[n] = f; },
    get firstChild() { return this.children[0] || null; } };
}
var document = { createElement: make };
function text(node) {
  return [node.textContent].concat(node.children.map(text)).filter(Boolean).join('\n');
}
"""


def run(data: dict[str, Any], body: str) -> Any:
    script = (
        SCRIPT
        + STUB
        + f"var data = {json.dumps(data)};\nvar routes = dexpiRoutes.create(data);\n"
        + "function iri(tag) { return routes.byTag[tag]; }\n"
        + body
    )
    assert NODE is not None
    done = subprocess.run([NODE, "-e", script], check=True, capture_output=True, text=True)
    return json.loads(done.stdout)


def with_tags(data: dict[str, Any]) -> str:
    """Prelude that maps the tag of an equipment item (or a piping item) to its identifier."""
    return (
        "routes.byTag = {};\n"
        "data.nodes.forEach(function (row) { if (row[3]) { routes.byTag[row[3]] = data.prefix + row[0]; } });\n"
    )


def search(
    tmp_path: Path, plant: Plant, pairs: list[tuple[str, str]], extra: str = ""
) -> list[Any]:
    data = build_route_data(view_of_plant(plant, tmp_path), SCHEMA)
    body = (
        with_tags(data)
        + "var out = [];\n"
        + "".join(
            f"out.push(summary(routes.find(iri('{a}'), iri('{b}'))));\n" for a, b in pairs
        ).replace("summary(", "SUMMARY(")
        + extra
        + "process.stdout.write(JSON.stringify(out));"
    )
    body = (
        r"""
function SUMMARY(r) {
  var box = make('div');
  routes.render(r, box);
  var o = { ok: r.ok, reason: r.reason, text: text(box) };
  if (r.ok) {
    o.names = routes.iris(r).map(function (i) { return routes.name(i); });
    o.groups = r.groups.map(function (g) { return { segment: g.segment, entries: g.entries }; });
    o.flows = r.flowCounts; o.evidence = r.evidenceCounts; o.several = r.several;
    o.flowSummary = routes.flowSummary(r);
  }
  return o;
}
"""
        + body
    )
    return run(data, body)  # type: ignore[no-any-return]


PAIRS = [
    ("P-101", "V-101"),
    ("V-101", "P-101"),
    ("P-101", "T-101"),
    ("V-101", "T-101"),
    ("P-101", "T-102"),
    ("P-101", "Z-101"),
    ("P-101", "E-101"),
    ("P-101", "W-101"),
    ("P-101", "P-101"),
]


@pytest.fixture(scope="module")
def found(tmp_path_factory: pytest.TempPathFactory) -> list[Any]:
    if NODE is None:
        pytest.skip("Node.js is not installed")
    return search(tmp_path_factory.mktemp("routes"), standard_plant(), PAIRS)


@needs_node
def test_a_route_runs_through_components_and_a_tee_in_route_order(found: list[Any]) -> None:
    route = found[0]
    assert route["ok"]
    assert route["names"] == [
        "Pump P-101",
        "Nozzle N2",
        "GlobeValve HV 01",
        "Tee (untagged)",
        "Nozzle N1",
        "Vessel V-101",
    ]
    lines = route["text"].split("\n")
    assert lines.index("Start: Pump P-101") < lines.index("GlobeValve HV 01 — with the flow")
    assert lines.index("Tee (untagged) — with the flow") < lines.index("End: Vessel V-101")
    assert "Route from Pump P-101 to Vessel V-101: 3 steps in 1 segment." in lines
    assert "Segment 1 of 1, line tag S1" in lines
    assert "This is the shortest route found; longer routes may exist." in lines
    assert any(x.startswith("A route covers one file") for x in lines)


@needs_node
def test_the_same_route_read_backwards_goes_against_the_flow(found: list[Any]) -> None:
    route = found[1]
    assert route["ok"]
    assert route["names"][0] == "Vessel V-101" and route["names"][-1] == "Pump P-101"
    assert route["flows"] == [0, 0, 3, 0, 0]
    assert "against the route" in route["flowSummary"]


@needs_node
def test_a_branch_at_a_tee_gives_mixed_direction(found: list[Any]) -> None:
    route = found[2]
    assert route["ok"]
    assert route["names"][-2:] == ["Nozzle N1", "Tank T-101"]
    assert route["flows"] == [
        0,
        2,
        0,
        1,
        0,
    ]  # counts by code: unknown, with, against, dual, contradictory
    assert route["flowSummary"].startswith("Flow is mixed along the route")
    assert "2 steps with the flow" in route["flowSummary"]
    assert "1 step both ways" in route["flowSummary"]
    assert route["evidence"] == {"fileOrder": 1, "stated": 1}
    assert (
        "Order evidence of the 2 segments on the route: 1 stated by the file, 1 taken from the file order."
        in route["text"]
    )
    assert route["groups"][-1]["entries"] == []  # the last segment holds no component


@needs_node
def test_a_route_passes_through_a_third_equipment_item(found: list[Any]) -> None:
    route = found[4]
    assert route["ok"]
    # iris() holds the equipment item in its place, between the nozzles it is passed by
    assert route["names"] == [
        "Pump P-101",
        "Nozzle N1",
        "Nozzle N1",
        "HeatExchanger X-101",
        "Nozzle N2",
        "Nozzle N1",
        "Tank T-102",
    ]
    lines = route["text"].split("\n")
    assert (
        "Route from Pump P-101 to Tank T-102: 4 steps in 2 segments, through 1 equipment item."
        in lines
    )
    entry = "Passes through equipment item HeatExchanger X-101 (in by Nozzle N1, out by Nozzle N2)"
    assert lines.index("Segment 1 of 2, line tag S3") < lines.index(entry)
    assert lines.index(entry) < lines.index("Segment 2 of 2, line tag S4")
    # the pass takes the place of the sentence between the two segments
    assert not any(x.startswith("The route passes from segment") for x in lines)
    assert route["flows"][0] == 2  # into and out of the equipment item: flow unknown


@needs_node
def test_no_nozzle_with_a_piping_connection_is_said_plainly(found: list[Any]) -> None:
    for index, name in ((5, "Pump Z-101"), (6, "Pump E-101")):
        assert found[index]["reason"] == "noNozzle"
        assert f"{name} has no nozzle with a piping connection" in found[index]["text"]


@needs_node
def test_no_route_lists_the_off_page_connectors_of_each_end(found: list[Any]) -> None:
    result = found[7]
    assert result["reason"] == "noConnection"
    assert "there is no piping connection between Pump P-101 and Pump W-101" in result["text"]
    assert "Off page connectors reachable from Pump W-101" in result["text"]
    assert (
        "in segment S5, piping system line number L-0104, target drawing DRW-9, connector C-7"
        in result["text"]
    )
    assert "reachable from Pump P-101" not in result["text"]  # none reachable from the start


@needs_node
def test_same_ends_are_refused(found: list[Any]) -> None:
    assert found[8]["reason"] == "sameEnd"


@needs_node
def test_a_piping_route_is_preferred_over_a_shorter_route_through_equipment(
    tmp_path: Path,
) -> None:
    plant = standard_plant()
    # the main line P-101 to V-101 gets three more valves: 6 steps in the piping, against the
    # 4 steps of a short cut through X-101 (in, into the equipment item, out of it, on)
    main = plant.segments[0]
    plant.segments[0] = Segment(
        main.id,
        main.number,
        items=(
            ("Valve-1", "GlobeValve", "HV 01"),
            ("Valve-2", "GlobeValve", "HV 02"),
            ("Valve-3", "GlobeValve", "HV 03"),
            ("Valve-4", "GlobeValve", "HV 04"),
            ("Tee-1", "Tee", None),
        ),
        start=main.start,
        end=main.end,
    )
    plant.segments.append(Segment("Seg-s2", "S7", start="X-101-N2", end="V-101-N1", system="E"))
    out = search(tmp_path, plant, [("P-101", "V-101"), ("HV 01", "V-101")])
    assert out[0]["ok"]
    assert "HeatExchanger X-101" not in out[0]["names"]
    assert "Route from Pump P-101 to Vessel V-101: 6 steps in 1 segment." in out[0]["text"]
    assert "Passes through" not in out[0]["text"]
    assert out[1]["ok"] and "HeatExchanger X-101" not in out[1]["names"]


@needs_node
def test_of_two_routes_of_one_length_the_lowest_identifier_wins_and_it_is_said(
    tmp_path: Path,
) -> None:
    plant = Plant(
        equipment=[
            Equipment("Pump-1", "P-1", ("P-1-N1", "P-1-N2")),
            Equipment("Tank-1", "T-1", ("T-1-N1", "T-1-N2"), kind="Tank"),
        ],
        segments=[
            Segment("a", "A", (("Va", "GlobeValve", "VA"),), "P-1-N1", "T-1-N1", system="A"),
            Segment("b", "B", (("Vb", "GlobeValve", "VB"),), "P-1-N2", "T-1-N2", system="B"),
        ],
    )
    data = build_route_data(view_of_plant(plant, tmp_path), SCHEMA)
    body = (
        with_tags(data)
        + "var r = routes.find(iri('P-1'), iri('T-1'));\n"
        + "var box = make('div'); routes.render(r, box);\n"
        + "process.stdout.write(JSON.stringify({ several: r.several, iris: routes.iris(r), text: text(box),"
        + " vA: iri('VA'), vB: iri('VB') }));"
    )
    out = run(data, body)
    chosen = "vA" if out["vA"] < out["vB"] else "vB"
    # the nozzles have the same sub tags, so the lowest start nozzle identifier decides
    assert out["several"]
    assert out["iris"][2] == out[chosen]
    assert "shortest of several routes with the same number of steps" in out["text"]


@needs_node
def test_each_order_evidence_value_is_counted_and_explained_once(tmp_path: Path) -> None:
    plant = Plant(
        equipment=[
            Equipment("Pump-1", "P-1", ("P-1-N1", "P-1-N2")),
            Equipment("Tank-1", "T-1", ("T-1-N1",), kind="Tank"),
            Equipment("Tank-2", "T-2", ("T-2-N1",), kind="Tank"),
        ],
        segments=[
            # unknown, then stated: P-1 to T-1
            Segment("u", "U", (("Vu", "GlobeValve", "VU"),), start="P-1-N1", system="U"),
            Segment("s", "St", (), start="Vu", end="T-1-N1", system="S"),
            # stated, then contradicted: P-1 to T-2
            Segment("a", "A", (), start="P-1-N2", end="X1", system="A"),
            Segment(
                "c",
                "C",
                (("X1", "GlobeValve", "X1"), ("X2", "GlobeValve", "X2")),
                start="X2",
                end="T-2-N1",
                system="C",
            ),
        ],
    )
    data = build_route_data(view_of_plant(plant, tmp_path), SCHEMA)
    body = (
        with_tags(data)
        + "var out = {};\n"
        + "[['P-1', 'T-1'], ['P-1', 'T-2']].forEach(function (pair) {\n"
        + "  var r = routes.find(iri(pair[0]), iri(pair[1]));\n"
        + "  var box = make('div'); routes.render(r, box);\n"
        + "  out[pair[1]] = { ok: r.ok, text: text(box), counts: r.evidenceCounts };\n"
        + "});\n"
        + "process.stdout.write(JSON.stringify(out));"
    )
    out = run(data, body)
    first, second = out["T-1"], out["T-2"]
    assert first["ok"] and second["ok"]
    assert first["counts"] == {"unknown": 1, "stated": 1}
    assert second["counts"] == {"stated": 1, "contradicted": 1}
    assert (
        "Order evidence of the 2 segments on the route: 1 stated by the file, 1 not reliable."
        in second["text"]
    )
    # no sentence under each segment; one sentence in "About this route" explains the words
    for text in (first["text"], second["text"]):
        assert "Order taken from the order of the elements" not in text
        assert "Order unknown:" not in text and "Order stated by the file" not in text
        assert (
            text.count("The order evidence of a segment says how the order of its items is known")
            == 1
        )
        for word in ("stated by the file", "taken from the file order", "unknown", "not reliable"):
            assert f"\u201c{word}\u201d" in text


@needs_node
def test_a_page_without_route_data_offers_no_route() -> None:
    out = run(
        {},
        "process.stdout.write(JSON.stringify({ a: routes.available, e: routes.isEquipment('x') }));",
    )
    assert out == {"a": False, "e": False}


def test_the_script_writes_only_through_text_content() -> None:
    for forbidden in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "eval(",
        "new Function",
        "document.write",
    ):
        assert forbidden not in SCRIPT
    assert " onclick" not in SCRIPT


def _run_on(tmp_path: Path, plant: Plant, a: str, b: str) -> str:
    data = build_route_data(view_of_plant(plant, tmp_path), SCHEMA)
    body = (
        with_tags(data)
        + f"var r = routes.find(iri('{a}'), iri('{b}')); var box = make('div'); routes.render(r, box);\n"
        + "process.stdout.write(JSON.stringify(text(box)));"
    )
    return run(data, body)  # type: ignore[no-any-return]


@needs_node
def test_the_segment_head_gives_the_line_tag_only(tmp_path: Path) -> None:
    def plant(number: str | None, tag: str | None) -> Plant:
        return Plant(
            equipment=[Equipment("Pump-1", "P-1", ("P-1-N1",)), Equipment("T", "T-1", ("T-1-N1",))],
            segments=[
                Segment("a", number, pipe=True, start="P-1-N1", end="T-1-N1", pipeline_tag=tag)
            ],
            line_numbers={"S": "L-1"},
        )

    for number, tag, expected, absent in (
        ("S1", "8-WS-1", "Segment 1 of 1, line tag S1", "PipelineTag"),
        (None, "8-WS-1", "Segment 1 of 1, line tag 8-WS-1", "PipelineTag"),
        (None, None, "Segment 1 of 1", "line tag"),
    ):
        folder = tmp_path / f"{number}-{tag}"
        folder.mkdir()
        text = _run_on(folder, plant(number, tag), "P-1", "T-1")
        assert expected in text.split("\n")
        assert absent not in text
        assert "piping system line number" not in text and "order evidence:" not in text
        # a pipe is listed, with one note about its place
        assert "Pipe (untagged)" in text
        assert text.count("The place of the pipe pieces between components follows") == 1


@needs_node
def test_the_off_page_list_labels_its_source_and_never_says_not_stated(tmp_path: Path) -> None:
    def plant(drawing: str, unnamed: str | None) -> Plant:
        return Plant(
            equipment=[Equipment("Pump-2", "W-1", ("W-1-N1",)), Equipment("T", "T-1", ("T-1-N1",))],
            segments=[
                Segment(
                    "s",
                    None,
                    start="W-1-N1",
                    connectors=(("Off-1", drawing, "C-7"),),
                    unnamed_drawing=unnamed,
                )
            ],
        )

    cases = (
        ("DRW-9", "X", "target drawing DRW-9, connector C-7"),
        (
            "",
            "DRW-P-002",
            "target drawing DRW-P-002 (from a generic attribute with an empty name, not a DEXPI attribute)",
        ),
        ("", None, "target drawing not in a DEXPI attribute"),
    )
    for i, (drawing, unnamed, expected) in enumerate(cases):
        folder = tmp_path / str(i)
        folder.mkdir()
        text = _run_on(folder, plant(drawing, unnamed), "W-1", "T-1")
        assert expected in text
        assert "not stated" not in text
        assert "(no segment number)" not in text
        assert "in segment, piping" not in text  # no segment number: the words are left out


@needs_node
def test_a_dual_flow_step_says_dual_flow_in_the_list(found: list[Any]) -> None:
    text = found[2]["text"]
    assert (
        "Nozzle N1 \u2014 both ways (dual flow)" in text
    )  # the last step runs over the dual flow segment
    assert "direction contradictory" not in text


def _contradicted_plant() -> Plant:
    """Pump to tank over a contradicted segment: the stated start V2 lies inside its items."""
    return Plant(
        equipment=[Equipment("Pump-1", "P-1", ("P-1-N1",)), Equipment("T", "T-1", ("T-1-N1",))],
        segments=[
            Segment("c0", "S0", start="P-1-N1", end="V1", system="A"),
            Segment(
                "c1",
                "S1",
                items=(("V1", "GlobeValve", "HV1"), ("V2", "GlobeValve", "HV2")),
                start="V2",
                end="T-1-N1",
                system="B",
            ),
        ],
    )


@needs_node
def test_a_contradictory_direction_is_not_called_dual_flow_and_the_link_is_warned_about(
    tmp_path: Path,
) -> None:
    data = build_route_data(view_of_plant(_contradicted_plant(), tmp_path), SCHEMA)
    body = (
        with_tags(data)
        + "var r = routes.find(iri('P-1'), iri('T-1')); var box = make('div'); routes.render(r, box);\n"
        + "process.stdout.write(JSON.stringify({ ok: r.ok, flows: r.flowCounts, steps: r.contradictedSteps,"
        + " text: text(box), summary: routes.flowSummary(r) }));"
    )
    out = run(data, body)
    assert out["ok"]
    assert out["flows"][3] == 0 and out["flows"][4] == 1  # one contradictory step, no dual flow
    assert "1 step direction contradictory in the file" in out["summary"]
    assert "both ways (dual flow)" not in out["text"]
    assert "GlobeValve HV2 \u2014 direction contradictory in the file" in out["text"]
    assert out["steps"] == 2
    assert "This route uses a link the file does not support" in out["text"]
    assert "(2 steps marked.)" in out["text"]
    assert out["text"].count("MARKED: this step uses a link of a contradicted segment") == 2


@needs_node
def test_a_route_without_a_contradicted_segment_has_no_warning(found: list[Any]) -> None:
    assert "link the file does not support" not in found[0]["text"]
    assert "MARKED" not in found[0]["text"]


@needs_node
def test_a_junction_component_is_listed_under_its_own_segment(tmp_path: Path) -> None:
    """Segment S2 ends on valve V1, which is an item of the next segment S1."""
    plant = Plant(
        equipment=[Equipment("Pump-1", "P-1", ("P-1-N1",)), Equipment("T", "T-1", ("T-1-N1",))],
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
    body = (
        with_tags(data)
        + "var r = routes.find(iri('P-1'), iri('T-1')); var box = make('div'); routes.render(r, box);\n"
        + "process.stdout.write(JSON.stringify({ groups: r.groups.map(function (g) {"
        + " return { n: g.entries.length, own: g.entries.map(function (e) { return e.node; }) }; }),"
        + " text: text(box) }));"
    )
    out = run(data, body)
    assert [g["n"] for g in out["groups"]] == [0, 1]  # the valve opens the group of its own segment
    lines = out["text"].split("\n")
    assert lines.index("The route passes from segment 1 into segment 2.") < lines.index(
        "GlobeValve HV1 \u2014 with the flow"
    )
    assert "The route passes this segment without a component of its own." in lines
    assert "No component between the nozzles" not in out["text"]


@needs_node
def test_only_equipment_with_a_connected_nozzle_can_be_a_route_end(tmp_path: Path) -> None:
    data = build_route_data(view_of_plant(standard_plant(), tmp_path), SCHEMA)
    body = (
        with_tags(data)
        + "var out = {}; ['P-101', 'Z-101', 'E-101', 'HV 01'].forEach(function (t) {"
        + " out[t] = [routes.isEquipment(iri(t)), routes.canRoute(iri(t))]; });"
        + " out.note = routes.noRouteNote; process.stdout.write(JSON.stringify(out));"
    )
    out = run(data, body)
    assert out["P-101"] == [True, True]
    assert out["Z-101"] == [True, False]  # a nozzle without a piping connection
    assert out["E-101"] == [True, False]  # no nozzle at all
    assert out["HV 01"] == [False, True]  # any piping item can be an end
    assert (
        out["note"]
        == "No route possible: this equipment item has no nozzle with a piping connection."
    )


def test_both_pages_show_buttons_only_where_a_route_is_possible() -> None:
    for page in ("drawing/templates/drawing.js", "viz/templates/viewer.js"):
        text = (ROOT / "src" / "dexpi_kg" / page).read_text(encoding="utf-8")
        assert "routes.canRoute(" in text
        assert "routes.noteFor(" in text  # the note is for an element that cannot


def _same_tag_plant(tag_by_number: bool) -> Plant:
    """Three consecutive segments with one line tag and one line number.

    S-a holds A1 and ends on X1, an item of segment S-d that is not on the route; S-b holds nothing
    and ends on C1, an item of S-c.
    """

    def segment(
        name: str, items: tuple[tuple[str, str, str | None], ...], start: str, end: str | None
    ) -> Segment:
        return Segment(
            name,
            "8-WS-1" if tag_by_number else None,
            items,
            start,
            end,
            pipeline_tag=None if tag_by_number else "8-WS-1",
        )

    return Plant(
        equipment=[Equipment("Pump-1", "P-1", ("P-1-N1",)), Equipment("T", "T-1", ("T-1-N1",))],
        segments=[
            segment("a", (("A1", "GlobeValve", "HA"),), "P-1-N1", "X1"),
            segment("d", (("X1", "Tee", "TX"),), "X1", None),
            segment("b", (), "X1", "C1"),
            segment("c", (("C1", "GlobeValve", "HC"),), "C1", "T-1-N1"),
        ],
        line_numbers={"S": "L-1"},
    )


@needs_node
@pytest.mark.parametrize("by_number", [True, False])
def test_segments_with_one_line_tag_can_be_told_apart(tmp_path: Path, by_number: bool) -> None:
    text = _run_on(tmp_path, _same_tag_plant(by_number), "P-1", "T-1")
    lines = text.split("\n")
    heads = [x for x in lines if x.startswith("Segment ")]
    assert heads == [
        "Segment 1 of 3, line tag 8-WS-1",
        "Segment 2 of 3, line tag 8-WS-1",
        "Segment 3 of 3, line tag 8-WS-1",
    ]  # the full tag stays
    passes = [x for x in lines if x.startswith("The route passes from")]
    assert passes == [
        "The route passes from segment 1 into segment 2 (same line tag).",
        "The route passes from segment 2 into segment 3 (same line tag).",
    ]
    assert all("8-WS-1" not in x for x in passes)  # no repeated tag that says nothing
    # the junction items sit under their own segment; the one of a segment off the route says so
    assert any(
        x.startswith("Tee TX") and x.endswith("an item of a segment not on this route")
        for x in lines
    )
    assert not any("an item of segment 8-WS-1" in x for x in lines)
    assert lines.index("GlobeValve HC — with the flow") > lines.index(heads[2])


@needs_node
def test_a_component_of_two_route_segments_names_the_other_by_its_number() -> None:
    data = {
        "classes": ["Nozzle", "Pump", "GlobeValve"],
        "connectors": [],
        "links": [[1, 2, 0, 1], [2, 3, 1, 1]],
        "nodes": [
            ["e1", "e", 1, "P"],
            ["n1", "n", 0, "N1"],
            ["i1", "i", 2, "V", [0, 1]],
            ["n2", "n", 0, "N2"],
            ["e2", "e", 1, "Q"],
        ],
        "nozzles": [[0, 1], [4, 3]],
        "prefix": "x/",
        "segments": [["T", "L", "stated", 0], ["T", "L", "stated", 0]],
    }
    body = (
        "var r = routes.find('x/e1', 'x/e2'); var box = make('div'); routes.render(r, box);\n"
        "process.stdout.write(JSON.stringify(text(box)));"
    )
    text = run(data, body)
    assert "GlobeValve V — with the flow — also an item of segment 2 of the route" in text


# --------------------------------------------------------------- route ends on any piping item


def ends_plant() -> Plant:
    """Three valves in one segment, a tee with a branch that holds a valve, a lone valve and a connector."""
    return Plant(
        equipment=[
            Equipment("Pump-1", "P-101", ("P-101-NA", "P-101-NB")),
            Equipment("Vessel-1", "V-101", ("V-101-NV",), kind="Vessel"),
            Equipment("Tank-1", "T-101", ("T-101-NT",), kind="Tank"),
            Equipment("Exch-1", "X-101", ("X-101-NX", "X-101-NY"), kind="HeatExchanger"),
            Equipment("Tank-2", "T-102", ("T-102-NZ",), kind="Tank"),
            Equipment("Pump-2", "W-101", ("W-101-NW",)),
        ],
        segments=[
            Segment(
                "Seg-main",
                "S1",
                items=(
                    ("Valve-1", "GlobeValve", "HV 01"),
                    ("Valve-2", "GlobeValve", "HV 02"),
                    ("Valve-3", "GlobeValve", "HV 03"),
                    ("Tee-1", "Tee", "TE 01"),
                ),
                start="P-101-NA",
                end="V-101-NV",
            ),
            Segment(
                "Seg-branch",
                "S2",
                items=(("Valve-9", "GlobeValve", "HV 09"),),
                start="Tee-1",
                end="T-101-NT",
                system="B",
            ),
            Segment("Seg-x1", "S3", start="P-101-NB", end="X-101-NX", system="C"),
            Segment("Seg-x2", "S4", start="X-101-NY", end="T-102-NZ", system="C"),
            Segment(
                "Seg-off",
                "S5",
                start="W-101-NW",
                connectors=(("Off-1", "DRW-9", "C-7"),),
                system="D",
            ),
            Segment("Seg-lone", "S6", items=(("Valve-77", "GlobeValve", "HV 77"),), system="E"),
        ],
        line_numbers={"S": "L-0101", "B": "L-0102", "C": "L-0103", "D": "L-0104", "E": "L-0105"},
    )


END_PAIRS = [
    ("HV 01", "HV 03"),  # 0 two valves in one segment
    ("HV 02", "V-101"),  # 1 valve to equipment
    ("TE 01", "HV 09"),  # 2 tee to a component of another branch
    ("NA", "V-101"),  # 3 a nozzle end
    ("W-101", "@connector"),  # 4 an off page connector end
    ("HV 01", "T-102"),  # 5 blocked by a third equipment item
    ("HV 01", "HV 01"),  # 6 same element
    ("NA", "P-101"),  # 7 a nozzle on its own equipment end
    ("P-101", "NA"),  # 8 the other way round
    ("@connector", "HV 77"),  # 9 no connection
    ("NA", "NB"),  # 10 two nozzles of one equipment item, no piping between them
]


@pytest.fixture(scope="module")
def ends(tmp_path_factory: pytest.TempPathFactory) -> list[Any]:
    if NODE is None:
        pytest.skip("Node.js is not installed")
    extra = ""
    plant = ends_plant()
    data = build_route_data(view_of_plant(plant, tmp_path_factory.mktemp("ends")), SCHEMA)
    connector = data["prefix"] + next(
        r[0] for r in data["nodes"] if data["classes"][r[2]].endswith("OffPageConnector")
    )
    body = (
        with_tags(data)
        + f"routes.byTag['@connector'] = {json.dumps(connector)};\n"
        + "var out = [];\n"
        + "".join(
            f"out.push(SUMMARY(routes.find(iri('{a}'), iri('{b}'))));\n" for a, b in END_PAIRS
        )
        + extra
        + "process.stdout.write(JSON.stringify(out));"
    )
    return summary_wrapped(data, body)  # type: ignore[no-any-return]


def summary_wrapped(data: dict[str, Any], body: str) -> Any:
    prelude = r"""
function SUMMARY(r) {
  var box = make('div');
  routes.render(r, box);
  var o = { ok: r.ok, reason: r.reason, text: text(box) };
  if (r.ok) {
    o.names = routes.iris(r).map(function (i) { return routes.name(i); });
    o.groups = r.groups.map(function (g) { return g.entries.map(function (e) { return e.word || ''; }); });
  }
  return o;
}
"""
    return run(data, prelude + body)


@needs_node
def test_a_route_between_two_valves_is_listed_inside_one_segment(ends: list[Any]) -> None:
    route = ends[0]
    assert route["ok"]
    assert route["names"] == ["GlobeValve HV 01", "GlobeValve HV 02", "GlobeValve HV 03"]
    lines = route["text"].split("\n")
    assert "Route from GlobeValve HV 01 to GlobeValve HV 03: 2 steps in 1 segment." in lines
    heading = next(i for i, x in enumerate(lines) if x.startswith("Segment 1 of 1"))
    start = lines.index("Start: GlobeValve HV 01")
    end = next(i for i, x in enumerate(lines) if x.startswith("End: GlobeValve HV 03"))
    middle = next(i for i, x in enumerate(lines) if x.startswith("GlobeValve HV 02"))
    assert heading < start < middle < end
    assert not any("Pump" in x or "Nozzle" in x for x in lines)
    assert route["groups"] == [["Start: ", "", "End: "]]


@needs_node
def test_a_valve_to_an_equipment_item_ends_with_the_nozzle_and_the_equipment(
    ends: list[Any],
) -> None:
    route = ends[1]
    assert route["ok"]
    assert route["names"] == [
        "GlobeValve HV 02",
        "GlobeValve HV 03",
        "Tee TE 01",
        "Nozzle NV",
        "Vessel V-101",
    ]
    lines = route["text"].split("\n")
    assert lines.index("Start: GlobeValve HV 02") > next(
        i for i, x in enumerate(lines) if x.startswith("Segment 1 of 1")
    )
    assert lines[lines.index("About this route") - 1] == "End: Vessel V-101"
    assert not any(x.startswith("Start: Pump") for x in lines)


@needs_node
def test_a_tee_to_a_component_of_another_branch(ends: list[Any]) -> None:
    route = ends[2]
    assert route["ok"]
    assert route["names"] == ["Tee TE 01", "GlobeValve HV 09"]
    lines = route["text"].split("\n")
    # the tee belongs to the main segment, not to the segment of the link to the valve: it opens
    # a group of its own, with that segment's heading, and is not "an item of a segment not on this route"
    assert route["groups"] == [["Start: "], ["End: "]]
    assert "Segment 1 of 2, line tag S1" in route["text"].split("\n")
    assert "The route passes from segment 1 into segment 2." in lines
    assert not any("not on this route" in x for x in lines)
    assert any(x.startswith("End: GlobeValve HV 09") for x in lines)


@needs_node
def test_a_nozzle_can_be_an_end_and_the_route_starts_at_the_nozzle(ends: list[Any]) -> None:
    route = ends[3]
    assert route["ok"]
    assert route["names"][:2] == ["Nozzle NA", "GlobeValve HV 01"]
    assert route["names"][-2:] == ["Nozzle NV", "Vessel V-101"]
    lines = route["text"].split("\n")
    assert "Start: Nozzle NA of Pump P-101" in lines and "Start: Pump P-101" not in lines
    assert (
        "Route from Nozzle NA of Pump P-101 to Vessel V-101: 5 steps in 1 segment." in lines
        or any(x.startswith("Route from Nozzle NA of Pump P-101 to Vessel V-101") for x in lines)
    )


@needs_node
def test_an_off_page_connector_can_be_an_end(ends: list[Any]) -> None:
    route = ends[4]
    assert route["ok"]
    assert route["names"][-1].startswith("FlowOutPipeOffPageConnector")
    lines = route["text"].split("\n")
    assert "Start: Pump W-101" in lines
    assert any(x.startswith("End: FlowOutPipeOffPageConnector") for x in lines)
    assert route["groups"][-1][-1] == "End: "  # inside the segment


@needs_node
def test_a_component_end_passes_through_two_equipment_items(ends: list[Any]) -> None:
    route = ends[5]
    assert route["ok"]
    assert route["names"] == [
        "GlobeValve HV 01",
        "Nozzle NA",
        "Pump P-101",
        "Nozzle NB",
        "Nozzle NX",
        "HeatExchanger X-101",
        "Nozzle NY",
        "Nozzle NZ",
        "Tank T-102",
    ]
    lines = route["text"].split("\n")
    assert (
        "Route from GlobeValve HV 01 to Tank T-102: 7 steps in 3 segments, through 2 equipment items."
        in lines
    )
    for entry in (
        "Passes through equipment item Pump P-101 (in by Nozzle NA, out by Nozzle NB)",
        "Passes through equipment item HeatExchanger X-101 (in by Nozzle NX, out by Nozzle NY)",
    ):
        assert entry in lines


@needs_node
def test_the_same_element_and_a_nozzle_on_its_own_equipment_are_refused_plainly(
    ends: list[Any],
) -> None:
    assert ends[6]["reason"] == "sameEnd"
    assert "The start and the end are the same element." in ends[6]["text"]
    for index in (7, 8):
        assert ends[index]["reason"] == "onEnd"
        assert (
            "Nozzle NA is a nozzle of Pump P-101, so one end lies on the other."
            in ends[index]["text"]
        )


@needs_node
def test_a_connector_and_an_unconnected_valve_give_no_route_with_the_reason(
    ends: list[Any],
) -> None:
    # HV 77 has no piping connection, so it is not an end at all
    assert ends[9]["reason"] == "notEnd"
    # two nozzles of one equipment item without piping between them: the route passes through it
    assert ends[10]["ok"]
    assert ends[10]["names"] == ["Nozzle NA", "Pump P-101", "Nozzle NB"]
    assert "Order evidence of the 0 segments" not in ends[10]["text"]


@needs_node
def test_the_note_on_an_element_that_cannot_be_an_end(tmp_path: Path) -> None:
    plant = ends_plant()
    plant.equipment.append(Equipment("Empty-1", "E-101", ()))
    data = build_route_data(view_of_plant(plant, tmp_path), SCHEMA)
    body = (
        with_tags(data)
        + "var out = {}; ['P-101', 'E-101', 'HV 01', 'NA', 'HV 77'].forEach(function (t) {"
        + " out[t] = [routes.canRoute(iri(t)), routes.noteFor(iri(t))]; });"
        + " out.instrument = routes.noteFor('https://w3id.org/dexpi-kg/id/instrument-1');"
        + " out.valid = ['HV 01', 'NA', 'P-101'].map(function (t) { return routes.canRoute(iri(t)); });"
        + " process.stdout.write(JSON.stringify(out));"
    )
    out = run(data, body)
    note = "No route possible: this element is not on a piping connection in this file."
    assert out["P-101"] == [True, ""]
    assert out["HV 01"] == [True, ""] and out["NA"] == [True, ""]
    assert out["E-101"] == [
        False,
        "No route possible: this equipment item has no nozzle with a piping connection.",
    ]
    assert out["instrument"] == note  # an element that is not in the route data
    assert out["HV 77"] == [False, note]  # a piping item without a link is not in the route data


@needs_node
def test_piping_without_equipment_still_has_route_data_and_routes(tmp_path: Path) -> None:
    plant = Plant(
        equipment=[],
        segments=[
            Segment(
                "Seg-1",
                "S1",
                items=(
                    ("Valve-1", "GlobeValve", "HV 01"),
                    ("Valve-2", "GlobeValve", "HV 02"),
                    ("Valve-3", "GlobeValve", "HV 03"),
                ),
            ),
            Segment("Seg-lone", "S2", items=(("Valve-9", "GlobeValve", "HV 09"),), system="B"),
        ],
    )
    data = build_route_data(view_of_plant(plant, tmp_path), SCHEMA)
    assert data["nodes"] and data["links"]
    out = search(
        tmp_path,
        plant,
        [("HV 01", "HV 03")],
        extra="out.push(['HV 01', 'HV 09'].map(function (t) { return [routes.canRoute(iri(t)), routes.noteFor(iri(t))]; }));\n",
    )
    assert out[0]["ok"]
    assert out[0]["names"] == ["GlobeValve HV 01", "GlobeValve HV 02", "GlobeValve HV 03"]
    assert out[1][0] == [True, ""]
    assert out[1][1][0] is False  # a valve without a link is not on a piping connection


def test_a_graph_without_equipment_and_without_links_has_no_route_data(tmp_path: Path) -> None:
    plant = Plant(segments=[Segment("Seg-lone", "S2", items=(("Valve-9", "GlobeValve", "HV 09"),))])
    assert build_route_data(view_of_plant(plant, tmp_path), SCHEMA) == {}


@needs_node
def test_a_nozzle_end_may_pass_through_its_own_equipment_item(tmp_path: Path) -> None:
    # the main line starts at NA; NB leaves the pump towards X-101, so NB reaches HV 01 through P-101
    out = search(tmp_path, ends_plant(), [("NB", "HV 01"), ("HV 01", "NB")])
    assert out[0]["ok"] and out[1]["ok"]
    assert out[0]["names"] == ["Nozzle NB", "Pump P-101", "Nozzle NA", "GlobeValve HV 01"]
    assert out[1]["names"] == list(reversed(out[0]["names"]))
    lines = out[0]["text"].split("\n")
    assert lines[:3] == [
        "Route from Nozzle NB of Pump P-101 to GlobeValve HV 01: 3 steps in 1 segment, through 1 equipment item.",
        "Start: Nozzle NB of Pump P-101",
        "Passes through equipment item Pump P-101 (in by Nozzle NB, out by Nozzle NA)",
    ]
    assert "End: Nozzle NB of Pump P-101 \u2014 flow unknown" in out[1]["text"].split("\n")


@needs_node
def test_a_nozzle_end_is_named_with_its_equipment_item_and_other_names_stay(
    tmp_path: Path,
) -> None:
    out = search(tmp_path, ends_plant(), [("NA", "HV 03"), ("W-101", "@x")])
    text = out[0]["text"]
    assert "Route from Nozzle NA of Pump P-101 to GlobeValve HV 03: 3 steps in 1 segment." in text
    assert "Start: Nozzle NA of Pump P-101" in text.split("\n")
    assert "GlobeValve HV 01" in text and "Nozzle NA of GlobeValve" not in text


@needs_node
def test_a_pipe_is_an_end_two_neighbours_are_one_step_and_an_end_may_have_no_segment(
    tmp_path: Path,
) -> None:
    plant = Plant(
        equipment=[
            Equipment("Pump-1", "P-101", ("P-101-NA",)),
            Equipment("Vessel-1", "V-101", ("V-101-NV",), kind="Vessel"),
        ],
        segments=[
            Segment(
                "Seg-main",
                "S1",
                items=(("Valve-1", "GlobeValve", "HV 01"), ("Valve-2", "GlobeValve", "HV 02")),
                start="P-101-NA",
                end="V-101-NV",
                pipe=True,
            )
        ],
    )
    data = build_route_data(view_of_plant(plant, tmp_path), SCHEMA)
    pipe = next(r for r in data["nodes"] if data["classes"][r[2]] == "Pipe")
    body = (
        with_tags(data)
        + f"routes.byTag['@pipe'] = {json.dumps(data['prefix'] + pipe[0])};\n"
        + "var out = [SUMMARY(routes.find(iri('@pipe'), iri('HV 02'))), SUMMARY(routes.find(iri('HV 01'), iri('HV 02')))];\n"
        + "process.stdout.write(JSON.stringify(out));"
    )
    out = summary_wrapped(data, body)
    assert out[0]["ok"] and out[0]["names"][0] == "Pipe (untagged)"
    lines = out[0]["text"].split("\n")
    heading = next(i for i, x in enumerate(lines) if x.startswith("Segment 1 of 1"))
    assert heading < lines.index("Start: Pipe (untagged)")
    assert out[1]["ok"]
    assert "Route from GlobeValve HV 01 to GlobeValve HV 02: 1 step in 1 segment." in out[1]["text"]
    assert out[1]["groups"] == [["Start: ", "End: "]]
    # an end whose link names no segment: the heading says "not identified"
    nameless = {
        "classes": ["GlobeValve"],
        "nodes": [["a", "i", 0, "HV 1"], ["b", "i", 0, "HV 2"]],
        "links": [[0, 1, -1, 0]],
        "segments": [],
        "nozzles": [],
        "connectors": [],
        "prefix": "p/",
    }
    body = (
        "var r = routes.find('p/a', 'p/b'); var box = make('div'); routes.render(r, box);"
        " process.stdout.write(JSON.stringify(text(box)));"
    )
    shown = run(nameless, body)
    assert "Segment 1 of 1: not identified" in shown
    assert "Start: GlobeValve HV 1" in shown and "End: GlobeValve HV 2" in shown


# ------------------------------------------------------------------- routes through equipment


@needs_node
def test_the_route_list_is_short_and_the_comments_sit_in_a_closed_details_below_it(
    tmp_path: Path,
) -> None:
    plant = standard_plant()
    plant.segments[0].pipeline_tag = "8-WS-1"
    plant.segments[0].number = None
    data = build_route_data(view_of_plant(plant, tmp_path), SCHEMA)
    body = (
        with_tags(data)
        + r"""
var selected = [];
function find(tag) { for (var k = 0; k < box.children.length; k += 1) { if (box.children[k].tag === tag) { return box.children[k]; } } return null; }
function buttons(n, out) { if (n.tag === 'button') { out.push(n); } n.children.forEach(function (c) { buttons(c, out); }); return out; }
var box = make('div');
var r = routes.find(iri('P-101'), iri('V-101'));
routes.render(r, box, function (i) { selected.push(i); });
var first = { tags: box.children.map(function (c) { return c.tag; }), text: text(box),
  details: text(find('details')), open: find('details').open, cls: find('details').className,
  summary: find('details').children[0].tag + ':' + find('details').children[0].textContent };
find('details').open = true;
routes.render(r, box, function (i) { selected.push(i); });
var again = find('details').open;
routes.render(routes.find(iri('P-101'), iri('T-101')), box);
var other = find('details').open;
routes.render(r, box);
var back = find('details').open;
var through = routes.find(iri('P-101'), iri('T-102'));
routes.render(through, box, function (i) { selected.push(i); });
var pass = buttons(box, []).filter(function (b) { return b.textContent.indexOf('Passes through') === 0; });
pass[0].listeners.click();
process.stdout.write(JSON.stringify({ first: first, again: again, other: other, back: back,
  passClass: pass[0].className, selected: selected, x: iri('X-101'), passes: pass.length }));
"""
    )
    out = run(data, body)
    first = out["first"]
    # the head line, the list, then "About this route", closed
    assert first["tags"] == ["p", "ol", "details"]
    assert first["open"] is False and first["cls"] == "route-about"
    assert first["summary"] == "summary:About this route"
    for removed in (
        "(from the generic attribute PipelineTag, not a DEXPI attribute)",
        "piping system line number",
        "order evidence:",
        "Order taken from the order of the elements in the file.",
    ):
        assert removed not in first["text"]
    assert "Segment 1 of 1, line tag 8-WS-1" in first["text"].split("\n")
    for comment in (
        "This is the shortest route found; longer routes may exist.",
        "Order evidence of the 1 segment on the route: 1 taken from the file order.",
        "The order evidence of a segment says how the order of its items is known",
        "Flow: with the route, from the start to the end, on every step.",
        "A route covers one file: it cannot continue on another drawing.",
    ):
        assert comment in first["details"]
    assert "passes through 1 equipment item" not in first["details"]
    # the same route rendered again keeps the details open; a new route starts closed
    assert out["again"] is True
    assert out["other"] is False
    assert out["back"] is False
    # the pass is an entry that selects the equipment item
    assert out["passes"] == 1
    assert out["passClass"] == "route-entry route-through"
    assert out["selected"] == [out["x"]]


def test_the_failure_for_a_route_through_equipment_is_gone() -> None:
    assert "throughEquipment" not in SCRIPT
    assert "would have to pass through" not in SCRIPT
    assert "EVIDENCE_SENTENCES" not in SCRIPT


@needs_node
def test_a_route_from_an_equipment_item_follows_the_flow_out_of_it() -> None:
    """Tank T4750 of C01V04: only nozzle N2 has flow out of the tank (segment S1, to C1); N1, N5
    and N6 have flow into it. A route from the tank leaves it by N2 and keeps to the flow, and a
    route to an item upstream of the tank goes against the flow only because no other route
    exists, and says so."""
    from dexpi_kg.api import analyse

    graph = (
        analyse(
            ROOT / "tests" / "fixtures" / "public" / "dexpi-1.3" / "C01V04-VER.EX01.xml", environ={}
        )
        .files[0]
        .graph
    )
    assert graph is not None
    data = build_route_data(graph.view(), graph.schema)
    body = (
        with_tags(data)
        + r"""
var out = [];
[['T4750', 'P4712'], ['P4712', 'T4750'], ['T4750', 'H1008'], ['T4750', 'H1007']].forEach(function (p) {
  var r = routes.find(iri(p[0]), iri(p[1]));
  var box = make('div'); routes.render(r, box);
  out.push({ names: routes.iris(r).map(function (i) { return routes.name(i); }), flows: r.flowCounts, text: text(box) });
});
process.stdout.write(JSON.stringify(out));
"""
    )
    out = run(data, body)
    down, up, through, upstream = out
    assert down["names"][:2] == ["Tank T4750", "Nozzle N2"]
    assert "ButterflyValve C1" in down["names"]
    assert down["flows"][2] == 0 and down["flows"][1] == 10
    assert up["flows"][2] == 0
    assert through["names"][1] == "Nozzle N2" and through["flows"][2] == 0
    assert "ReciprocatingPump P4712" in through["names"]
    assert "No route along the flow joins the two ends" not in down["text"]
    # H1007 only feeds the tank: no route along the flow exists, so the route goes against it
    assert upstream["flows"][1] == 0 and upstream["flows"][2] > 0
    assert "No route along the flow joins the two ends" in upstream["text"]
