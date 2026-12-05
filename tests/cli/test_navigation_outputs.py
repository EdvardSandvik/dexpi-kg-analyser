"""The links between the views in the outputs of ``analyse``.

Every page that shows an element or a finding offers the same set of views (Report, Graph,
Drawing, Side by side, XML; ``dexpi_kg.viz.navigation``). Each page carries the addresses of the
other views relative to itself, and a view that is switched off (``--no-drawing``,
``--no-source``) is not offered anywhere. Every address must lead to a page that was written.
"""

from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path
from typing import Any

import pytest

from dexpi_kg.cli import main

ROOT = Path(__file__).resolve().parents[2]
PUBLIC = ROOT / "tests" / "fixtures" / "public" / "dexpi-1.3"
C01 = "C01V04-VER.EX01.xml"
E09 = "E09V01-VER.EX01.xml"
ALL = {"report", "graph", "drawing", "view", "source"}


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)


def analyse_to(out: Path, *args: str) -> None:
    assert main(["analyse", *args, "--out", str(out), "--no-timestamp"]) == 0


def block(page: Path, name: str) -> dict[str, Any]:
    text = page.read_text(encoding="utf-8")
    match = re.search(rf'<script type="application/json" id="{name}">(.*?)</script>', text, re.S)
    assert match is not None, name
    data: dict[str, Any] = json.loads(match.group(1))
    return data


def report_views(out: Path) -> list[set[str]]:
    """The views each finding of report.html offers, in order of the findings."""
    text = (out / "report.html").read_text(encoding="utf-8")
    found = []
    for row in re.findall(r"<tr class='finding.*?</tr>", text, re.S):
        links = re.findall(r'<a class="([a-z]+)-link" href="([^"]*)"', row)
        for _, href in links:
            target = html.unescape(href).split("#", 1)[0]
            assert (out / target).is_file(), target
        found.append({view for view, _ in links})
    return found


def page_views(folder: Path) -> dict[str, set[str]]:
    """The views offered by the drawing, side-by-side and XML pages of one folder."""
    found: dict[str, set[str]] = {}
    for name, data_block, key in (
        ("drawing.html", "drawing-data", "meta"),
        ("view.html", "view-data", None),
        ("source.html", "source-data", "meta"),
    ):
        if not (folder / name).is_file():
            continue
        data = block(folder / name, data_block)
        pages = (data[key] if key else data)["pages"]
        for page in pages.values():
            assert (folder / page).is_file(), (name, page)
        found[name] = set(pages)
    return found


def graph_views(graph_page: Path, file: str) -> set[str]:
    """The views the node panel of graph.html offers for an element of ``file``."""
    meta = block(graph_page, "graph-data")["meta"]
    views = {"graph"} | ({"report"} if "reportHref" in meta else set())
    if file in meta.get("drawingPages", {}):
        views |= {"drawing", "view"}
        for page in meta["drawingPages"][file]:
            assert (graph_page.parent / page).is_file(), page
    if file in meta.get("sourcePages", {}):
        views.add("source")
        assert (graph_page.parent / meta["sourcePages"][file]).is_file()
    return views


def test_one_file_offers_every_view_on_every_page(tmp_path: Path) -> None:
    out = tmp_path / "out"
    analyse_to(out, str(PUBLIC / C01))
    views = report_views(out)
    findings = json.loads((out / "findings.json").read_text(encoding="utf-8"))["findings"]
    for finding, offered in zip(findings, views, strict=True):
        assert offered == (ALL if "iri" in finding["location"] else {"report"})
    assert page_views(out) == {"drawing.html": ALL, "view.html": ALL, "source.html": ALL}
    assert graph_views(out / "graph.html", C01) == ALL


def test_switched_off_views_are_not_offered(tmp_path: Path) -> None:
    out = tmp_path / "no-drawing"
    analyse_to(out, str(PUBLIC / C01), "--no-drawing")
    without = ALL - {"drawing", "view"}
    assert all(offered <= without for offered in report_views(out))
    assert page_views(out) == {"source.html": without}
    assert graph_views(out / "graph.html", C01) == without
    out = tmp_path / "no-source"
    analyse_to(out, str(PUBLIC / C01), "--no-source")
    without = ALL - {"source"}
    assert all(offered <= without for offered in report_views(out))
    assert page_views(out) == {"drawing.html": without, "view.html": without}
    assert graph_views(out / "graph.html", C01) == without


def test_the_combined_graph_links_each_element_to_its_own_files_pages(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    folder.mkdir()
    for name in (C01, E09):
        shutil.copy(PUBLIC / name, folder / name)
    out = tmp_path / "out"
    analyse_to(out, str(folder), "--combined")
    meta = block(out / "graph.html", "graph-data")["meta"]
    assert meta["drawingPages"] == {
        name: [f"drawings/{name}/drawing.html", f"drawings/{name}/view.html"] for name in (C01, E09)
    }
    for name in (C01, E09):
        assert graph_views(out / "graph.html", name) == ALL
        pages = page_views(out / "drawings" / name)
        assert pages == {"drawing.html": ALL, "view.html": ALL, "source.html": ALL}
        data = block(out / "drawings" / name / "drawing.html", "drawing-data")
        assert data["meta"]["pages"]["graph"] == "../../graph.html"
        assert data["meta"]["pages"]["report"] == "../../report.html"
    assert all(offered <= ALL for offered in report_views(out))
