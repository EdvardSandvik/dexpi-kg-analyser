"""The data of the XML panel of ``view.html``.

Every node of the file has its line range; only the identifiers with findings have their lines
(the element with three lines of context, a long element its head and its last line); each line
is held once; other files' findings and findings without a node are left out.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from dexpi_kg.api import analyse
from dexpi_kg.source import excerpt, node_ranges, panel_data, read_source

ROOT = Path(__file__).resolve().parents[2]
C01 = ROOT / "tests" / "fixtures" / "public" / "dexpi-1.3" / "C01V04-VER.EX01.xml"


@pytest.fixture
def numbered(tmp_path: Path) -> Path:
    """Line k holds ``<e ID="ek"/>`` for k from 2 to 99; element ``big`` spans lines 100 to 199."""
    lines = ["<r>"] + [f'<e ID="e{k}"/>' for k in range(2, 100)]
    lines += ['<big ID="big">'] + [f'<i n="{k}"/>' for k in range(101, 199)] + ["</big>"]
    lines += ["</r>"]
    path = tmp_path / "numbered.xml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def finding(iri: str | None, file: str = "numbered.xml", **location: Any) -> dict[str, Any]:
    where: dict[str, Any] = {"file": file, **location}
    if iri is not None:
        where["iri"] = iri
    return {"findingId": f"f-{iri}-{file}", "ruleId": "R", "severity": "minor", "location": where}


def lookup(data: dict[str, Any], iri: str) -> tuple[int, list[int]]:
    nodes = data["nodes"]
    index = nodes["keys"].index(iri[len(nodes["prefix"]) :])
    return index, nodes["ranges"][2 * index : 2 * index + 2]


def test_only_identifiers_with_findings_get_their_lines(numbered: Path) -> None:
    ranges = read_source(numbered)
    report = {
        "findings": [
            finding("urn:x:e10", elementId="e10"),
            finding("urn:x:e11", elementId="e11"),  # overlaps the context of e10: lines once
            finding("urn:x:big", xpath="/r[1]/big[1]"),
            finding(None, elementId="e50"),  # no node: nothing for the panel
            finding("urn:x:e60", file="other.xml", elementId="e60"),  # another file
            finding("urn:x:nowhere", elementId="missing"),  # no range
        ]
    }
    data = panel_data(ranges, None, report, file_key="numbered.xml")
    assert data["nodes"]["prefix"] == "urn:x:"
    assert data["nodes"]["keys"] == ["big", "e10", "e11"]
    assert lookup(data, "urn:x:e10") == (1, [10, 10])
    assert lookup(data, "urn:x:big") == (0, [100, 199])
    excerpts = {entry[0]: entry[1:] for entry in data["excerpts"]}
    assert excerpts == {0: [97, 139, 199, 200], 1: [7, 13], 2: [8, 14]}
    numbers, texts = data["lines"]
    assert numbers == sorted(set(numbers))
    assert numbers == [*range(7, 15), *range(97, 140), 199, 200]
    assert texts[numbers.index(10)] == '<e ID="e10"/>'
    assert data["lineCount"] == 200
    assert data["problem"] == ""


def test_the_runs_match_the_excerpt(numbered: Path) -> None:
    ranges = read_source(numbered)
    data = panel_data(ranges, None, [finding("urn:x:big", elementId="big")], file_key=None)
    shown = excerpt(ranges, "big")
    assert shown is not None
    runs = data["excerpts"][0][1:]
    numbers = [n for a, b in zip(runs[::2], runs[1::2], strict=True) for n in range(a, b + 1)]
    assert numbers == [number for number, _ in shown.lines]


def test_an_unreadable_file_gives_an_empty_panel_with_the_problem(tmp_path: Path) -> None:
    path = tmp_path / "empty.xml"
    path.write_bytes(b"")
    data = panel_data(read_source(path), None, [finding("urn:x:a", elementId="a")])
    assert data["nodes"]["keys"] == []
    assert data["excerpts"] == []
    assert data["problem"]


def test_a_public_example_has_every_node_and_the_lines_of_its_findings() -> None:
    result = analyse(C01, environ={})
    graph = result.files[0].graph
    assert graph is not None
    ranges = read_source(C01)
    data = panel_data(ranges, graph, result.report, file_key=C01.name)
    every = node_ranges(ranges, graph)
    assert len(data["nodes"]["keys"]) >= len(every)
    with_findings = {
        f["location"]["iri"] for f in result.report["findings"] if "iri" in f["location"]
    }
    assert len(data["excerpts"]) == len(with_findings)
    prefix, keys = data["nodes"]["prefix"], data["nodes"]["keys"]
    assert {prefix + keys[entry[0]] for entry in data["excerpts"]} == with_findings
    assert data == panel_data(ranges, graph, result.report, file_key=C01.name)  # deterministic
