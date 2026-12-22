"""The XML source page in the outputs of ``analyse``.

``source.html`` goes beside the file's drawing pages (the output folder for one graph,
``graphs/<file>/`` for several, ``drawings/<file>/`` with ``--combined``). ``report.html`` links
each finding with lines to it ("show in XML"), the drawing page and the graph page's node panel
link to it, and ``view.html`` gets the XML panel. ``--no-source`` and ``source = false`` leave all
of that out. Only public example files (DEXPI TrainingTestCases, CC BY 4.0) and synthetic fixtures.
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

import dexpi_kg.source.ranges as source_ranges
from dexpi_kg.api import analyse, write_outputs
from dexpi_kg.cli import main
from dexpi_kg.config import Configuration, ConfigurationError, effective_configuration
from dexpi_kg.config.loader import parse_configuration
from dexpi_kg.config.model import OutputConfig
from dexpi_kg.source import read_source

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
PUBLIC = FIXTURES / "public" / "dexpi-1.3"
C01 = "C01V04-VER.EX01.xml"
E09 = "E09V01-VER.EX01.xml"
_SOURCE_LINK = re.compile(r'<a class="source-link" href="([^"]*)">XML</a>')


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)


def analyse_to(out: Path, *args: str) -> None:
    assert main(["analyse", *args, "--out", str(out), "--no-timestamp"]) == 0


def two_files(tmp_path: Path) -> Path:
    folder = tmp_path / "in"
    folder.mkdir()
    for name in (C01, E09):
        shutil.copy(PUBLIC / name, folder / name)
    return folder


def html_files(out: Path) -> list[str]:
    return sorted(p.relative_to(out).as_posix() for p in out.rglob("*.html"))


def json_block(page: str, block: str) -> dict[str, Any]:
    match = re.search(rf'<script type="application/json" id="{block}">(.*?)</script>', page, re.S)
    assert match is not None, block
    data: dict[str, Any] = json.loads(match.group(1))
    return data


def source_links(out: Path) -> list[str]:
    report = (out / "report.html").read_text(encoding="utf-8")
    flat = report[report.index("<table id='findings'>") :]  # not the Causes section (record 0013)
    return [html.unescape(href) for href in _SOURCE_LINK.findall(flat)]


def assert_source_links(out: Path, folder_of: dict[str, str], inputs: Path) -> None:
    """Every finding with lines links to them on its file's source page, which exists."""
    report = json.loads((out / "findings.json").read_text(encoding="utf-8"))
    expected = []
    for finding in report["findings"]:
        location = finding["location"]
        if location["file"] not in folder_of:
            continue
        found = read_source(inputs / location["file"]).range_of_location(location)
        if found is None and "iri" not in location:
            continue
        folder = folder_of[location["file"]]
        page = quote(folder, safe="/.") + "/source.html" if folder else "source.html"
        # the finding, its element and (when known) its lines
        target = f"{page}#finding={quote(finding['findingId'], safe='')}"
        if "iri" in location:
            target += f"&node={quote(location['iri'], safe='')}"
        if found is not None:
            lines = str(found.first) if found.first == found.last else f"{found.first}-{found.last}"
            target += f"&line={lines}"
        expected.append(target)
    assert expected
    assert source_links(out) == expected
    for link in expected:
        assert (out / link.split("#", 1)[0]).is_file()


def view_source(page: Path) -> dict[str, Any] | None:
    data = json_block(page.read_text(encoding="utf-8"), "view-data")
    source: dict[str, Any] | None = data.get("source")
    return source


# ---------------------------------------------------------------------------------- layouts


def test_one_file_gets_its_source_page_beside_the_drawing(tmp_path: Path) -> None:
    out = tmp_path / "out"
    analyse_to(out, str(PUBLIC / C01))
    assert html_files(out) == [
        "drawing.html",
        "graph.html",
        "report.html",
        "source.html",
        "view.html",
    ]
    assert_source_links(out, {C01: ""}, PUBLIC)
    page = json_block((out / "source.html").read_text(encoding="utf-8"), "source-data")
    assert page["meta"]["reportHref"] == "report.html"
    assert page["meta"]["viewHref"] == "view.html"
    assert page["meta"]["drawingHref"] == "drawing.html"
    assert page["meta"]["graphHref"] == "graph.html"
    assert page["meta"]["exact"] is True
    assert page["findings"]
    drawing = (out / "drawing.html").read_text(encoding="utf-8")
    assert json_block(drawing, "drawing-data")["meta"]["sourceHref"] == "source.html"
    assert '<a class="source-link" href="source.html">XML</a>' in drawing
    graph = json_block((out / "graph.html").read_text(encoding="utf-8"), "graph-data")
    assert graph["meta"]["sourcePages"] == {C01: "source.html"}
    view_page = (out / "view.html").read_text(encoding="utf-8")
    assert 'id="xml-panel"' in view_page
    assert '<a class="source-link" href="source.html">XML</a>' in view_page
    source = view_source(out / "view.html")
    assert source is not None
    assert source["href"] == "source.html"
    assert source["excerpts"]


def test_several_files_get_their_source_pages_in_their_graph_folders(tmp_path: Path) -> None:
    inputs = two_files(tmp_path)
    out = tmp_path / "out"
    analyse_to(out, str(inputs))
    for name in (C01, E09):
        folder = out / "graphs" / name
        assert (folder / "source.html").is_file()
        graph = json_block((folder / "graph.html").read_text(encoding="utf-8"), "graph-data")
        assert graph["meta"]["sourcePages"] == {name: "source.html"}
        page = json_block((folder / "source.html").read_text(encoding="utf-8"), "source-data")
        assert page["meta"]["reportHref"] == "../../report.html"
        assert page["meta"]["graphHref"] == "graph.html"
    assert_source_links(out, {C01: f"graphs/{C01}", E09: f"graphs/{E09}"}, inputs)


def test_combined_puts_the_source_pages_into_drawings(tmp_path: Path) -> None:
    inputs = two_files(tmp_path)
    out = tmp_path / "out"
    analyse_to(out, str(inputs), "--combined")
    graph = json_block((out / "graph.html").read_text(encoding="utf-8"), "graph-data")
    assert graph["meta"]["sourcePages"] == {
        C01: f"drawings/{C01}/source.html",
        E09: f"drawings/{E09}/source.html",
    }
    for name in (C01, E09):
        page = json_block(
            (out / "drawings" / name / "source.html").read_text(encoding="utf-8"), "source-data"
        )
        assert page["meta"]["graphHref"] == "../../graph.html"
        assert page["meta"]["reportHref"] == "../../report.html"
        assert page["meta"]["viewHref"] == "view.html"
    assert_source_links(out, {C01: f"drawings/{C01}", E09: f"drawings/{E09}"}, inputs)


def test_without_the_drawing_the_source_page_stays(tmp_path: Path) -> None:
    out = tmp_path / "out"
    analyse_to(out, str(PUBLIC / C01), "--no-drawing")
    assert html_files(out) == ["graph.html", "report.html", "source.html"]
    page = json_block((out / "source.html").read_text(encoding="utf-8"), "source-data")
    assert page["meta"]["viewHref"] is None
    assert page["meta"]["drawingHref"] is None
    assert_source_links(out, {C01: ""}, PUBLIC)


# ------------------------------------------------------------------------------ switching off


def test_no_source_leaves_out_the_page_and_every_link_to_it(tmp_path: Path) -> None:
    for extra in ([], ["--combined"]):
        out = tmp_path / ("out" + "".join(extra))
        analyse_to(out, str(PUBLIC / C01), "--no-source", *extra)
        assert not [p for p in html_files(out) if p.endswith("source.html")]
        assert source_links(out) == []
        assert "source.html" not in (out / "report.html").read_text(encoding="utf-8")
        graph = json_block((out / "graph.html").read_text(encoding="utf-8"), "graph-data")
        assert "sourcePages" not in graph["meta"]
        folder = out / "drawings" / C01 if extra else out
        drawing = (folder / "drawing.html").read_text(encoding="utf-8")
        assert json_block(drawing, "drawing-data")["meta"]["sourceHref"] == ""
        assert 'class="source-link"' not in drawing
        assert view_source(folder / "view.html") is None
        assert 'id="xml-panel"' not in (folder / "view.html").read_text(encoding="utf-8")
        report = json.loads((out / "findings.json").read_text(encoding="utf-8"))
        assert report["configuration"]["output"]["source"] is False


def test_the_configuration_file_can_switch_the_source_off(tmp_path: Path) -> None:
    config = tmp_path / "config.toml"
    config.write_text("[output]\nsource = false\n", encoding="utf-8")
    out = tmp_path / "out"
    analyse_to(out, str(PUBLIC / C01), "--config", str(config))
    assert html_files(out) == ["drawing.html", "graph.html", "report.html", "view.html"]
    assert view_source(out / "view.html") is None


def test_the_default_leaves_the_configuration_hash_unchanged() -> None:
    assert Configuration().output.source is True
    assert "source" not in effective_configuration(Configuration(), ROOT)["output"]
    off = parse_configuration({"output": {"source": False}}, base_directory=ROOT)
    assert off.output.source is False
    assert effective_configuration(off, ROOT)["output"]["source"] is False
    with pytest.raises(ConfigurationError, match="source"):
        parse_configuration({"output": {"source": "no"}}, base_directory=ROOT)


def test_build_kg_writes_no_source_page(tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert main(["build-kg", str(PUBLIC / C01), "--out", str(out), "--no-timestamp"]) == 0
    assert html_files(out) == ["graph.html"]


def test_the_library_can_leave_the_source_out(tmp_path: Path) -> None:
    result = analyse(PUBLIC / C01, Configuration(output=OutputConfig(timestamp=False)))
    written = write_outputs(result, tmp_path / "without", sources=False)
    assert "source.html" not in {p.name for p in written}
    written = write_outputs(result, tmp_path / "with")
    assert "source.html" in {p.name for p in written}


def test_help_documents_the_source_page_and_the_option(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit):
        main(["analyse", "--help"])
    text = " ".join(capsys.readouterr().out.split())
    for words in ("--no-source", "source.html", "show in XML", "source = false"):
        assert words in text, words


# --------------------------------------------------------------- reading once, determinism


def test_the_reader_tree_is_reused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the file was parsed a second time")

    result = analyse(PUBLIC / C01, Configuration(output=OutputConfig(timestamp=False)))
    monkeypatch.setattr(source_ranges, "parse_document", refuse)
    write_outputs(result, tmp_path / "out")
    page = (tmp_path / "out" / "source.html").read_text(encoding="utf-8")
    assert json_block(page, "source-data")["meta"]["parsed"] is True


def test_repeated_runs_give_identical_bytes(tmp_path: Path) -> None:
    inputs = two_files(tmp_path)
    for extra in ([], ["--combined"]):
        hashes = []
        for out in (tmp_path / "a", tmp_path / "deeper" / "b"):
            shutil.rmtree(out, ignore_errors=True)
            analyse_to(out, str(inputs), *extra)
            hashes.append(
                {
                    p.relative_to(out).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in sorted(out.rglob("*"))
                    if p.is_file()
                }
            )
        assert hashes[0] == hashes[1]
        assert any(name.endswith("source.html") for name in hashes[0])


def test_a_link_at_the_source_page_is_refused_before_the_first_write(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "source.html").symlink_to(tmp_path / "elsewhere.html")
    code = main(["analyse", str(PUBLIC / C01), "--out", str(out), "--no-timestamp"])
    assert code == 2
    assert not (out / "report.html").exists()
    assert not (tmp_path / "elsewhere.html").exists()
