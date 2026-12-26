"""The drawing page and the side-by-side page in the outputs of ``analyse``.

``drawing.html`` and ``view.html`` are written once per input file that gives a knowledge graph,
with that file's own graph: beside its ``graph.html`` (the output folder for one graph,
``graphs/<file>/`` for several), and into ``drawings/<file>/`` with ``--combined``. ``build-kg``
writes none; ``--no-drawing`` and ``drawing = false`` in the ``[output]`` table leave them out.
``report.html`` links every finding with a node to the graph, the drawing and the side-by-side view.
Only public example files (DEXPI TrainingTestCases, CC BY 4.0) and the synthetic fixtures are used.
These runs leave the XML source page out (``--no-source``); ``test_source_outputs.py`` covers it.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import shutil
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest

from dexpi_kg.api import analyse, write_outputs
from dexpi_kg.cli import main
from dexpi_kg.config import Configuration, ConfigurationError, effective_configuration
from dexpi_kg.config.loader import parse_configuration
from dexpi_kg.config.model import OutputConfig

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
PUBLIC = FIXTURES / "public" / "dexpi-1.3"
C01 = "C01V04-VER.EX01.xml"
E09 = "E09V01-VER.EX01.xml"
PAGES = ("drawing.html", "view.html")
_LINK = re.compile(r'<a class="(graph-link|drawing-link|view-link)" href="([^"]*)">')


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)


def analyse_to(out: Path, *args: str) -> None:
    assert main(["analyse", *args, "--out", str(out), "--no-timestamp", "--no-source"]) == 0


def two_files(tmp_path: Path) -> Path:
    folder = tmp_path / "in"
    folder.mkdir()
    for name in (C01, E09):
        shutil.copy(PUBLIC / name, folder / name)
    return folder


def html_files(out: Path) -> list[str]:
    return sorted(p.relative_to(out).as_posix() for p in out.rglob("*.html"))


def page_identifiers(data: dict[str, Any]) -> set[str]:
    """The node identifiers a drawing page names: its node list and its findings' nodes."""
    return set(data["nodes"]) | {iri for iri in data["findings"] if iri not in data["edges"]}


def json_block(page: str, block: str) -> dict[str, Any]:
    match = re.search(rf'<script type="application/json" id="{block}">(.*?)</script>', page, re.S)
    assert match is not None, block
    data: dict[str, Any] = json.loads(match.group(1))
    return data


def links(out: Path) -> dict[str, list[str]]:
    """The finding links of report.html's list of findings by class, in order.

    The Causes section above the list shows each finding a second time (record 0013).
    """
    found: dict[str, list[str]] = {"graph-link": [], "drawing-link": [], "view-link": []}
    page = (out / "report.html").read_text(encoding="utf-8")
    for css_class, href in _LINK.findall(page[page.index("<table id='findings'>") :]):
        found[css_class].append(html.unescape(href))
    return found


def node_findings(out: Path) -> list[dict[str, Any]]:
    report = json.loads((out / "findings.json").read_text(encoding="utf-8"))
    return [f for f in report["findings"] if "iri" in f["location"]]


def tree_hashes(directory: Path) -> dict[str, str]:
    return {
        path.relative_to(directory).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(directory.rglob("*"))
        if path.is_file()
    }


def assert_links(out: Path, folder_of: dict[str, str]) -> None:
    """Each finding with a node links to the three pages of its file; the targets exist."""
    findings = node_findings(out)
    assert findings
    found = links(out)
    assert len(found["drawing-link"]) == len(found["view-link"]) == len(findings)
    for finding, drawing, view in zip(
        findings, found["drawing-link"], found["view-link"], strict=True
    ):
        folder = folder_of[finding["location"]["file"]]
        fragment = "#node=" + quote(finding["location"]["iri"], safe="")
        prefix = quote(folder, safe="/.") + "/" if folder else ""
        assert drawing == f"{prefix}drawing.html{fragment}"
        assert view == f"{prefix}view.html{fragment}"
        for target in (drawing, view):
            path = target.split("#", 1)[0]
            assert (out / path).is_file(), path


# ---------------------------------------------------------------------------------- layouts


def test_one_file_gets_both_pages_beside_its_graph(tmp_path: Path) -> None:
    out = tmp_path / "out"
    analyse_to(out, str(PUBLIC / C01))
    assert html_files(out) == ["drawing.html", "graph.html", "report.html", "view.html"]
    assert_links(out, {C01: ""})
    assert len(links(out)["graph-link"]) == len(node_findings(out))
    view = json_block((out / "view.html").read_text(encoding="utf-8"), "view-data")
    view.pop("pages")  # the links between views: tests/cli/test_navigation_outputs.py
    assert view == {"drawing": "drawing.html", "graph": "graph.html", "hops": 2}
    drawing = (out / "drawing.html").read_text(encoding="utf-8")
    data = json_block(drawing, "drawing-data")
    assert data["meta"]["graphHref"] == "graph.html"
    assert data["meta"]["hasGraphics"] is True
    assert data["findings"]  # the findings of the file are on its drawing
    assert '<a class="report-link" href="report.html">Report</a>' in drawing


def test_several_files_get_their_pages_in_their_graph_folders(tmp_path: Path) -> None:
    out = tmp_path / "out"
    analyse_to(out, str(two_files(tmp_path)))
    expected = sorted(
        f"graphs/{name}/{page}" for name in (C01, E09) for page in (*PAGES, "graph.html")
    )
    assert html_files(out) == sorted([*expected, "report.html"])
    assert_links(out, {C01: f"graphs/{C01}", E09: f"graphs/{E09}"})
    nodes = {}
    for name in (C01, E09):
        folder = out / "graphs" / name
        view = json_block((folder / "view.html").read_text(encoding="utf-8"), "view-data")
        view.pop("pages")  # the links between views: tests/cli/test_navigation_outputs.py
        assert view == {"drawing": "drawing.html", "graph": "graph.html", "hops": 2}
        drawing = (folder / "drawing.html").read_text(encoding="utf-8")
        data = json_block(drawing, "drawing-data")
        assert data["meta"]["graphHref"] == "graph.html"
        assert '<a class="report-link" href="../../report.html">Report</a>' in drawing
        nodes[name] = page_identifiers(data)
    # each drawing has its own file's graph, not the other one's (E09 has no graphics, so its
    # page holds only the identifiers with findings)
    assert nodes[C01]
    assert nodes[E09]
    assert not nodes[C01] & nodes[E09]


def test_combined_gives_one_pair_per_file_in_drawings(tmp_path: Path) -> None:
    out = tmp_path / "out"
    analyse_to(out, str(two_files(tmp_path)), "--combined")
    expected = sorted(f"drawings/{name}/{page}" for name in (C01, E09) for page in PAGES)
    assert html_files(out) == sorted([*expected, "graph.html", "report.html"])
    assert_links(out, {C01: f"drawings/{C01}", E09: f"drawings/{E09}"})
    graph_page = (out / "graph.html").read_text(encoding="utf-8")
    combined_nodes = {n["iri"] for n in json_block(graph_page, "graph-data")["nodes"]}
    seen: set[str] = set()
    whole: set[str] = set()
    for name in (C01, E09):
        folder = out / "drawings" / name
        view = json_block((folder / "view.html").read_text(encoding="utf-8"), "view-data")
        view.pop("pages")  # the links between views: tests/cli/test_navigation_outputs.py
        assert view == {"drawing": "drawing.html", "graph": "../../graph.html", "hops": 2}
        data = json_block((folder / "drawing.html").read_text(encoding="utf-8"), "drawing-data")
        assert data["meta"]["graphHref"] == "../../graph.html"
        # the per-file graph's identifiers are those of the combined graph page
        assert page_identifiers(data) <= combined_nodes
        assert not page_identifiers(data) & seen
        seen |= page_identifiers(data)
        if name == C01:  # a file with graphics: every node of its graph
            whole = set(data["nodes"])
    # E09 has no graphics: its page holds only the nodes with findings
    assert whole < seen < combined_nodes


def test_combined_with_one_file_still_uses_the_drawings_folder(tmp_path: Path) -> None:
    out = tmp_path / "out"
    analyse_to(out, str(PUBLIC / C01), "--combined")
    assert html_files(out) == sorted(
        [f"drawings/{C01}/drawing.html", f"drawings/{C01}/view.html", "graph.html", "report.html"]
    )
    assert_links(out, {C01: f"drawings/{C01}"})


def test_a_file_without_a_graph_gets_no_drawing(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    folder.mkdir()
    shutil.copy(PUBLIC / C01, folder / C01)
    shutil.copy(FIXTURES / "broken" / "not-xml.xml", folder / "not-xml.xml")
    out = tmp_path / "out"
    assert main(["analyse", str(folder), "--out", str(out), "--no-timestamp", "--no-source"]) == 0
    # one graph: it goes straight into the output folder, and so do its drawing pages
    assert html_files(out) == ["drawing.html", "graph.html", "report.html", "view.html"]
    assert_links(out, {C01: ""})


def test_a_file_without_graphics_gets_a_drawing_page_with_the_notice(tmp_path: Path) -> None:
    out = tmp_path / "out"
    analyse_to(out, str(PUBLIC / "E01V02-VER.EX01.xml"))
    drawing = (out / "drawing.html").read_text(encoding="utf-8")
    assert "This file contains no drawing information" in drawing
    assert (out / "view.html").is_file()


# ------------------------------------------------------------------------------ switching off


def test_no_drawing_leaves_out_the_pages_and_the_links(tmp_path: Path) -> None:
    source = two_files(tmp_path)
    for extra in ([], ["--combined"]):
        out = tmp_path / ("out" + "".join(extra))
        analyse_to(out, str(source), "--no-drawing", *extra)
        assert not [p for p in html_files(out) if p.endswith(PAGES)]
        assert not (out / "drawings").exists()
        found = links(out)
        assert found["drawing-link"] == found["view-link"] == []
        assert len(found["graph-link"]) == len(node_findings(out))
        report = json.loads((out / "findings.json").read_text(encoding="utf-8"))
        assert report["configuration"]["output"]["drawing"] is False


def test_the_configuration_file_can_switch_the_drawing_off(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text("[output]\ndrawing = false\n", encoding="utf-8")
    out = tmp_path / "out"
    analyse_to(out, str(PUBLIC / C01), "--config", str(config))
    assert html_files(out) == ["graph.html", "report.html"]


def test_the_default_leaves_the_configuration_hash_unchanged() -> None:
    assert Configuration().output.drawing is True
    assert "drawing" not in effective_configuration(Configuration(), ROOT)["output"]
    off = parse_configuration({"output": {"drawing": False}}, base_directory=ROOT)
    assert off.output.drawing is False
    assert effective_configuration(off, ROOT)["output"]["drawing"] is False
    with pytest.raises(ConfigurationError, match="drawing"):
        parse_configuration({"output": {"drawing": "no"}}, base_directory=ROOT)


def test_build_kg_writes_no_drawing(tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert main(["build-kg", str(PUBLIC / C01), "--out", str(out), "--no-timestamp"]) == 0
    assert html_files(out) == ["graph.html"]


def test_the_library_can_leave_the_drawings_out(tmp_path: Path) -> None:
    result = analyse(PUBLIC / C01, Configuration(output=OutputConfig(timestamp=False)))
    written = write_outputs(result, tmp_path / "without", drawings=False)
    assert not [p for p in written if p.name in PAGES]
    written = write_outputs(result, tmp_path / "with")
    assert sorted(p.name for p in written if p.name in PAGES) == sorted(PAGES)


def test_help_documents_the_drawing_pages_and_the_option(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["analyse", "--help"])
    text = " ".join(capsys.readouterr().out.split())
    for words in ("--no-drawing", "drawing.html", "view.html", "drawings/<file>/", "side by side"):
        assert words in text, words
    with pytest.raises(SystemExit):
        main(["build-kg", "--help"])
    assert "[--no-drawing]" not in capsys.readouterr().out  # build-kg writes no drawing anyway


# ------------------------------------------------------------------- determinism and refusal


def test_repeated_runs_give_identical_bytes(tmp_path: Path) -> None:
    source = two_files(tmp_path)
    for extra in ([], ["--combined"]):
        first, second = tmp_path / "a", tmp_path / "deeper" / "b"
        for out in (first, second):
            shutil.rmtree(out, ignore_errors=True)
            analyse_to(out, str(source), *extra)
        assert tree_hashes(first) == tree_hashes(second)
        assert any(name.endswith("view.html") for name in tree_hashes(first))


def test_a_link_at_a_drawing_page_is_refused_before_the_first_write(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "view.html").symlink_to(tmp_path / "elsewhere.html")
    code = main(["analyse", str(PUBLIC / C01), "--out", str(out), "--no-timestamp"])
    assert code == 2
    assert not (out / "report.html").exists()
    assert not (tmp_path / "elsewhere.html").exists()
