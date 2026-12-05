"""``source.html`` names the element in focus and links it to the other views.

Opened from a finding (``#finding=``) or at ``#node=``, the page names the element by its readable
title, not by its identifier; after a click on a line inside another element it offers
"use this element". The titles are embedded once each, with an index per node. The script's own
functions are run with Node.js (skipped when it is not installed); the browser behaviour was
checked by hand.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from dexpi_kg.api import analyse
from dexpi_kg.config import load_configuration
from dexpi_kg.drawing.details import Describer
from dexpi_kg.kg import KnowledgeGraph
from dexpi_kg.source import SourceOptions, read_source, render_source_page
from dexpi_kg.source.page import node_titles

ROOT = Path(__file__).resolve().parents[2]
C01 = ROOT / "tests" / "fixtures" / "public" / "dexpi-1.3" / "C01V04-VER.EX01.xml"
SCRIPT = (ROOT / "src" / "dexpi_kg" / "source" / "templates" / "source.js").read_text(
    encoding="utf-8"
)
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(NODE is None, reason="Node.js is not installed")


@pytest.fixture(scope="module")
def c01() -> tuple[KnowledgeGraph, Mapping[str, Any]]:
    result = analyse(C01, load_configuration(None))
    graph = result.files[0].graph
    assert graph is not None
    return graph, result.report


def page_data(page: str) -> dict[str, Any]:
    match = re.search(
        r'<script type="application/json" id="source-data">(.*?)</script>', page, re.S
    )
    assert match is not None
    data: dict[str, Any] = json.loads(match.group(1))
    return data


def test_every_node_with_lines_has_its_title_once(
    c01: tuple[KnowledgeGraph, Mapping[str, Any]],
) -> None:
    graph, report = c01
    data = page_data(render_source_page(read_source(C01), report, graph=graph))
    keys = [data["nodes"]["prefix"] + key for key in data["nodes"]["keys"]]
    titles = data["titles"]
    assert len(titles["index"]) == len(keys)
    assert len(set(titles["names"])) == len(titles["names"])  # each title once
    describer = Describer(graph, None)
    for key, index in zip(keys, titles["index"], strict=True):
        expected = describer.title(key) if describer.known(key) else None
        assert (titles["names"][index] if index >= 0 else None) == expected
    assert "S1 — PipingNetworkSegment" in titles["names"]


def test_without_a_graph_there_are_no_titles() -> None:
    assert node_titles(None, ["a"]) == {"names": [], "index": []}
    data = page_data(render_source_page(read_source(C01), None, SourceOptions()))
    assert data["titles"] == {"names": [], "index": []}
    assert data["meta"]["pages"] == {"source": "source.html"}


STAGE = r"""
var nodes = { prefix: 'urn:x:', keys: ['outer', 'inner', 'sibling', 'untitled'],
  ranges: [10, 50, 20, 30, 40, 45, 60, 61] };
var nodeIndex = new Map();
nodes.keys.forEach(function (key, i) { nodeIndex.set(key, i); });
var titles = { names: ['P-1 — Pump', 'N1 — Nozzle', 'L1 — Label'], index: [0, 1, 2, -1] };
"""


@needs_node
def test_the_title_and_the_innermost_element_of_a_line() -> None:
    assert NODE is not None
    functions = "".join(
        re.search(rf"\n  function {name}\(.*?\n  \}}\n", SCRIPT, re.S).group(0)  # type: ignore[union-attr]
        for name in ("indexOfNode", "nodeRange", "titleOf", "elementAt")
    )
    program = (
        STAGE + functions + "process.stdout.write(JSON.stringify({"
        "titles: ['urn:x:outer', 'urn:x:inner', 'urn:x:untitled', 'urn:y:other'].map(titleOf),"
        "at: [9, 10, 25, 35, 42, 60, 99].map(elementAt),"
        "range: nodeRange('urn:x:inner') }));"
    )
    result = subprocess.run(
        [NODE, "-e", program], capture_output=True, text=True, check=True, timeout=60
    )
    out = json.loads(result.stdout)
    assert out["titles"] == ["P-1 — Pump", "N1 — Nozzle", "urn:x:untitled", "urn:y:other"]
    assert out["at"] == [
        None,
        "urn:x:outer",
        "urn:x:inner",
        "urn:x:outer",
        "urn:x:sibling",
        "urn:x:untitled",
        None,
    ]
    assert out["range"] == {"first": 20, "last": 30}


def test_the_focus_line_names_the_element_and_offers_another() -> None:
    from_hash = SCRIPT[SCRIPT.index("  function fromHash(") :]
    from_hash = from_hash[: from_hash.index("\n  }\n")]
    assert "'Finding ' + finding.ruleId + ' (' + finding.severity + ')' + where" in from_hash
    assert "show(range, titleOf(node), node, true);" in from_hash
    assert "Finding at node" not in SCRIPT
    assert "Element of node" not in SCRIPT
    assert "'use this element'" in SCRIPT
    # lines chosen on the page keep the element in focus, so the links stay on it
    assert SCRIPT.count("goToLines(") == 4  # the definition and its three uses
