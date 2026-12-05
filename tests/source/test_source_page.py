"""The page ``source.html`` and the panel excerpts.

Checked here: nothing is loaded from the network, the text is embedded once and comes back
unchanged (also hostile text), every other string is escaped, one inline script without ``eval``
or event handler attributes, the ``#node=`` mapping from knowledge graph nodes to line ranges, the
findings with their ranges, the notices, determinism and the excerpts. The virtual list, the
highlight and the speed were checked in headless Chrome.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from dexpi_kg.api import analyse
from dexpi_kg.export.safe_write import UnsafePathError
from dexpi_kg.kg import KnowledgeGraph
from dexpi_kg.source import (
    SOURCE_FILE,
    LineRange,
    SourceOptions,
    excerpt,
    node_ranges,
    read_source,
    render_source_page,
    write_source_page,
)
from dexpi_kg.source.page import embed_text

ROOT = Path(__file__).resolve().parents[2]
C01 = ROOT / "tests" / "fixtures" / "public" / "dexpi-1.3" / "C01V04-VER.EX01.xml"
_DATA = re.compile(r'<script type="application/json" id="source-data">(.*?)</script>', re.S)
_TEXT = re.compile(r'<script type="application/json" id="source-text">(.*?)</script>', re.S)
HOSTILE = (
    '<r ID="R" a="&lt;/script&gt;">\n'
    "<!-- </script><script>alert(1)</script> <!- -->\n"
    '<x ID="X"><![CDATA[</SCRIPT> <!--<script> \\u003c ]]>&amp;\u2028æ€\U0001f600</x>\n'
    "</r>\n"
)


def page_data(page: str) -> dict[str, Any]:
    match = _DATA.search(page)
    assert match is not None
    data: dict[str, Any] = json.loads(match.group(1))
    return data


def page_text(page: str) -> str:
    match = _TEXT.search(page)
    assert match is not None
    text: str = json.loads(match.group(1))
    return text


@pytest.fixture(scope="module")
def c01() -> tuple[KnowledgeGraph, Mapping[str, Any]]:
    result = analyse(C01, environ={})
    graph = result.files[0].graph
    assert graph is not None
    return graph, result.report


@pytest.fixture
def hostile(tmp_path: Path) -> Path:
    path = tmp_path / "hostile.xml"
    path.write_text(HOSTILE, encoding="utf-8")
    return path


def test_the_text_comes_back_unchanged_and_cannot_end_the_block(hostile: Path) -> None:
    ranges = read_source(hostile)
    page = render_source_page(ranges)
    assert page_text(page) == HOSTILE.removesuffix("\n")
    assert page.count("</script") == 3  # the closing tags of the three blocks
    assert "<!--" not in page
    assert read_source(hostile).exact


def without_data(page: str) -> str:
    """The page without its two JSON blocks."""
    return _TEXT.sub("", _DATA.sub("", page))


def test_embed_text_escapes_only_what_the_block_needs() -> None:
    assert embed_text("a</b><!--c-->\\</") == '"a<\\/b>\\u003c!--c-->\\\\<\\/"'
    assert json.loads(embed_text("a</b><!--c-->\\</")) == "a</b><!--c-->\\</"


def test_the_page_loads_nothing_and_runs_one_safe_script(hostile: Path) -> None:
    page = render_source_page(
        read_source(hostile),
        options=SourceOptions(title='x"<y>', report_href="report.html?a=1&b=2"),
    )
    assert "http://" not in page
    assert "https://" not in page
    assert not re.search(r"\s(src|srcset|action|formaction)=", page)
    assert not re.search(r"<[^>]*\son[a-z]+\s*=", page, re.I)
    assert without_data(page).lower().count("<script") == 1
    scripts = re.findall(r"<script>(.*?)</script>", without_data(page), re.S)
    assert len(scripts) == 1
    assert not re.search(r"\beval\s*\(|new\s+Function\s*\(|setTimeout\s*\(\s*['\"]", scripts[0])
    assert "innerHTML" not in scripts[0]
    assert "<title>XML source: x&quot;&lt;y&gt;</title>" in page
    assert 'href="report.html?a=1&amp;b=2"' in page


def test_node_ranges_cover_every_node_of_a_public_example(
    c01: tuple[KnowledgeGraph, Mapping[str, Any]],
) -> None:
    graph, _ = c01
    ranges = read_source(C01)
    assert ranges.exact
    nodes = node_ranges(ranges, graph)
    assert set(nodes) == set(graph.nodes())
    for iri, line_range in nodes.items():
        line = graph.provenance(iri).get("sourceLine")
        if isinstance(line, int):
            assert line_range.first <= line <= line_range.last, iri
    assert node_ranges(ranges, None) == {}


def test_the_page_of_a_public_example(
    tmp_path: Path, c01: tuple[KnowledgeGraph, Mapping[str, Any]]
) -> None:
    graph, report = c01
    ranges = read_source(C01)
    options = SourceOptions(
        title=C01.name,
        file_key=C01.name,
        report_href="report.html",
        view_href="view.html",
        drawing_href="drawing.html",
        graph_href="graph.html",
    )
    path = write_source_page(tmp_path / "out", C01, ranges, report, options, graph=graph)
    assert path == tmp_path / "out" / SOURCE_FILE
    page = path.read_text(encoding="utf-8")
    data = page_data(page)
    assert data["meta"]["lineCount"] == ranges.text.line_count
    assert data["meta"]["exact"] is True
    assert data["meta"]["problem"] == ""
    assert page_text(page) == C01.read_text(encoding="utf-8").removesuffix("\n").replace(
        "\r\n", "\n"
    )
    nodes = data["nodes"]
    assert len(nodes["keys"]) == graph.number_of_nodes()
    assert len(nodes["ranges"]) == 2 * len(nodes["keys"])
    first_node = nodes["prefix"] + nodes["keys"][0]
    assert first_node in graph
    findings = data["findings"]
    with_lines = [
        f for f in report["findings"] if ranges.range_of_location(f["location"]) is not None
    ]
    assert len(findings) == len(with_lines) > 0
    assert [f["first"] for f in findings] == sorted(f["first"] for f in findings)
    assert all(1 <= f["first"] <= f["last"] <= ranges.text.line_count for f in findings)
    assert set(findings[0]) - {"node"} == {
        "findingId",
        "ruleId",
        "severity",
        "title",
        "message",
        "first",
        "last",
    }
    # the element of a finding, for its links to the other views
    assert all(f["node"] in graph for f in findings if "node" in f)
    assert any("node" in f for f in findings)
    header = page[page.index('<header id="top">') : page.index("</header>")]
    for css in ("report-link", "view-link", "drawing-link", "graph-link"):
        assert f'class="{css}"' in header
    assert '<span class="current source-link" aria-current="page">XML</span>' in header


def test_the_page_is_deterministic(c01: tuple[KnowledgeGraph, Mapping[str, Any]]) -> None:
    graph, report = c01
    first = render_source_page(read_source(C01), report, graph=graph)
    assert first == render_source_page(read_source(C01), report, graph=graph)


def test_findings_are_filtered_by_file(hostile: Path) -> None:
    findings = [
        {
            "findingId": "F-1",
            "ruleId": "r",
            "severity": "minor",
            "title": "t",
            "message": "m",
            "location": {"file": "hostile.xml", "elementId": "X"},
        },
        {
            "findingId": "F-2",
            "ruleId": "r",
            "severity": "critical",
            "title": "<b>",
            "message": "m",
            "location": {"file": "other.xml", "line": 1},
        },
        {
            "findingId": "F-3",
            "ruleId": "r",
            "severity": "minor",
            "title": "t",
            "message": "m",
            "location": {"file": "run:"},
        },
        {
            "findingId": "F-4",
            "ruleId": "r",
            "severity": "minor",
            "title": "t",
            "message": "m",
            "location": {"file": "hostile.xml", "line": 99},
        },
    ]
    ranges = read_source(hostile)
    own = page_data(render_source_page(ranges, findings, SourceOptions(file_key="hostile.xml")))
    assert [(f["findingId"], f["first"], f["last"]) for f in own["findings"]] == [("F-1", 3, 3)]
    every = page_data(render_source_page(ranges, {"findings": findings}))
    assert [f["findingId"] for f in every["findings"]] == ["F-2", "F-1"]
    assert page_data(render_source_page(ranges, None))["findings"] == []


@pytest.mark.parametrize(
    ("content", "notice"),
    [
        (b"<r>\xc3</r>", "cannot be decoded as UTF-8"),
        (b"<r>\n<a>\n</r>\n", "could not be parsed as XML"),
        (b"", "The file is empty."),
    ],
)
def test_the_notices(tmp_path: Path, content: bytes, notice: str) -> None:
    path = tmp_path / "f.xml"
    path.write_bytes(content)
    page = write_source_page(tmp_path / "out", path).read_text(encoding="utf-8")
    assert notice in page
    assert '<div id="notice" class="' in page
    assert "hidden>" not in page.split('id="notice"')[1][:80]


def test_an_exact_page_has_no_notice(hostile: Path) -> None:
    page = render_source_page(read_source(hostile))
    assert re.search(r'<div id="notice" class="empty" role="status" hidden></div>', page)


def test_the_page_refuses_to_leave_the_output_folder(tmp_path: Path, hostile: Path) -> None:
    with pytest.raises(UnsafePathError):
        write_source_page(tmp_path, hostile, relative_name="../source.html")


# ----------------------------------------------------------------------------------- excerpts


@pytest.fixture
def numbered(tmp_path: Path) -> Path:
    """Line k holds ``<e ID="k"/>`` for k from 2 to 99; element ``big`` spans lines 100 to 199."""
    lines = ["<r>"] + [f'<e ID="e{k}"/>' for k in range(2, 100)]
    lines += ['<big ID="big">'] + [f'<i n="{k}"/>' for k in range(101, 199)] + ["</big>"]
    lines += ['<w ID="wide" v="' + "x" * 600 + '"/>', "</r>"]
    path = tmp_path / "numbered.xml"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_an_excerpt_has_context_and_is_clipped_at_the_file_ends(numbered: Path) -> None:
    ranges = read_source(numbered)
    middle = excerpt(ranges, "e50")
    assert middle is not None
    assert middle.element == LineRange(50, 50)
    assert [n for n, _ in middle.lines] == [47, 48, 49, 50, 51, 52, 53]
    assert middle.lines[3] == (50, '<e ID="e50"/>')
    assert middle.gap is None
    assert middle.cut == 0
    start = excerpt(ranges, "/r[1]/e[1]", context=5)
    assert start is not None
    assert start.lines[0][0] == 1
    end = excerpt(ranges, "wide", context=10)
    assert end is not None
    assert end.lines[-1][0] == ranges.text.line_count
    assert excerpt(ranges, "e50", context=-2) is not None


def test_a_long_element_shows_its_head_a_gap_and_its_end(numbered: Path) -> None:
    ranges = read_source(numbered)
    big = excerpt(ranges, "big", context=2, limit=10)
    assert big is not None
    assert big.element == LineRange(100, 199)
    assert big.gap == LineRange(110, 198)
    numbers = [n for n, _ in big.lines]
    assert numbers == [98, 99, *range(100, 110), 199, 200, 201]
    assert big.to_json()["gap"] == [110, 198]
    assert big.to_json()["lines"][0] == [98, '<e ID="e98"/>']


def test_long_lines_are_cut(numbered: Path) -> None:
    ranges = read_source(numbered)
    wide = excerpt(ranges, "wide", context=0, width=50)
    assert wide is not None
    assert wide.cut == 1
    assert wide.lines[0][1].endswith("…")
    assert len(wide.lines[0][1]) == 51


def test_an_excerpt_by_range_or_of_nothing(numbered: Path) -> None:
    ranges = read_source(numbered)
    assert excerpt(ranges, LineRange(3, 4), context=0) is not None
    assert excerpt(ranges, LineRange(3, 10_000)) is None
    assert excerpt(ranges, "missing") is None
    assert excerpt(ranges, "/r[1]/missing[1]") is None
