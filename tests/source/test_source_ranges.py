"""Exact element line ranges for the XML source view.

Synthetic files only: start tags over several lines, self-closing tags, comments, CDATA sections,
processing instructions and a document type declaration that contain markup, attribute values
with ``>``, and files longer than 65 535 lines, where libxml2's own line numbers are not reliable.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from dexpi_kg.model.findings import FindingLocation
from dexpi_kg.readers import xmlsafe
from dexpi_kg.source.ranges import (
    LineRange,
    build_ranges,
    canonical_element_xpath,
    read_source,
    scan_elements,
)
from dexpi_kg.source.text import read_source_text

TRICKY = """<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE r [
<!ENTITY e "x>y">
<!-- <c ID="no-doctype"/> ] -->
]>
<r ID="R">
<a ID="A"
 x="1>2" y='a/>&gt;'
>
<!-- <b ID="no-comment"/> </a> -->
<![CDATA[ </a> <b ID="no-cdata"/> ]]>
<?pi <b ID="no-pi"/> </a> ?>
</a
>
<b ID="B"
/>
<c ID="C"><d ID="D">text</d><d ID="D2"/></c>
<ns:n xmlns:ns="urn:x" ID="N">
</ns:n>
</r>
"""

EXPECTED = {
    "R": LineRange(6, 20),
    "A": LineRange(7, 14),
    "B": LineRange(15, 16),
    "C": LineRange(17, 17),
    "D": LineRange(17, 17),
    "D2": LineRange(17, 17),
    "N": LineRange(18, 19),
}


@pytest.fixture
def tricky(tmp_path: Path) -> Path:
    path = tmp_path / "tricky.xml"
    path.write_text(TRICKY, encoding="utf-8")
    return path


def test_ranges_of_tricky_markup(tricky: Path) -> None:
    ranges = read_source(tricky)
    assert ranges.parsed
    assert ranges.exact
    assert ranges.element_count == 7
    assert ranges.element_ids() == tuple(sorted(EXPECTED))
    assert {i: ranges.range_of_id(i) for i in EXPECTED} == EXPECTED
    assert ranges.range_of_id("no-comment") is None


def test_ranges_by_xpath(tricky: Path) -> None:
    ranges = read_source(tricky)
    assert ranges.range_of_xpath("/r[1]/a[1]") == EXPECTED["A"]
    assert ranges.range_of_xpath("/r[1]/a[1]/@x") == EXPECTED["A"]
    assert ranges.range_of_xpath("/r/c/d[2]") == EXPECTED["D2"]
    assert ranges.range_of_xpath("/r[1]/{urn:x}n[1]") == EXPECTED["N"]
    assert ranges.range_of_xpath("/r[1]/missing[1]") is None
    assert ranges.range_of_xpath("r[1]") is None


def test_a_multi_line_start_tag_starts_at_its_first_line(tricky: Path) -> None:
    """libxml2 places the element at the line of the ``>``; the range starts at the ``<``."""
    tree = xmlsafe.parse_document(tricky)
    a = tree.getroot()[0]
    assert xmlsafe.element_line(a) == 9
    assert read_source(tricky).range_of_id("A") == LineRange(7, 14)


def test_range_of_location_prefers_xpath_then_id_then_line(tricky: Path) -> None:
    ranges = read_source(tricky)
    both = {"file": "f", "xpath": "/r[1]/b[1]", "elementId": "A", "line": 3}
    assert ranges.range_of_location(both) == EXPECTED["B"]
    assert ranges.range_of_location({"elementId": "A", "line": 3}) == EXPECTED["A"]
    assert ranges.range_of_location({"xpath": "/r[1]/x[1]", "elementId": "A"}) == EXPECTED["A"]
    assert ranges.range_of_location({"elementId": "missing", "line": 3}) == LineRange(3, 3)
    assert ranges.range_of_location({"line": 999}) is None
    assert ranges.range_of_location({}) is None
    location = FindingLocation(file="f", element_id="C", line=1)
    assert ranges.range_of_location(location) == EXPECTED["C"]


def test_canonical_element_xpath() -> None:
    assert canonical_element_xpath("/a/b[2]/c/@ID") == "/a[1]/b[2]/c[1]"
    assert canonical_element_xpath("/a[1]") == "/a[1]"


def test_a_file_that_cannot_be_parsed_keeps_its_text(tmp_path: Path) -> None:
    path = tmp_path / "broken.xml"
    path.write_text('<r>\n<a ID="A">\n</r>\n', encoding="utf-8")
    ranges = read_source(path)
    assert not ranges.parsed
    assert not ranges.exact
    assert ranges.text.line_count == 3
    assert ranges.range_of_id("A") is None
    assert ranges.range_of_location({"line": 2}) == LineRange(2, 2)


def test_a_file_that_cannot_be_decoded_has_no_ranges(tmp_path: Path) -> None:
    path = tmp_path / "bad.xml"
    path.write_bytes(b"<r>\xc3</r>")
    ranges = read_source(path)
    assert ranges.text.problem is not None
    assert not ranges.parsed


def test_a_tree_that_does_not_match_the_text_falls_back(tmp_path: Path, tricky: Path) -> None:
    other = tmp_path / "other.xml"
    other.write_text('<r ID="R">\n<a ID="A"/>\n</r>\n', encoding="utf-8")
    ranges = build_ranges(read_source_text(tricky), xmlsafe.parse_document(other))
    assert ranges.parsed
    assert not ranges.exact
    assert ranges.range_of_id("A") == LineRange(2, 2)  # the line libxml2 reports, alone


def test_the_tree_passed_in_is_used(tricky: Path) -> None:
    tree = xmlsafe.parse_document(tricky)
    assert read_source(tricky, tree).range_of_id("B") == EXPECTED["B"]


def test_scan_elements_marks_unbalanced_text() -> None:
    assert not scan_elements("<r><a></r></a></b>").balanced
    unclosed = scan_elements("<r>\n<a>\n")
    assert not unclosed.balanced
    assert list(unclosed.last) == [1, 2]
    assert scan_elements("<r>\n<a/>\n</r>").balanced


def test_line_range_validation() -> None:
    with pytest.raises(ValueError, match="not a line range"):
        LineRange(0, 1)
    with pytest.raises(ValueError, match="not a line range"):
        LineRange(5, 4)
    assert LineRange(2, 3).to_json() == [2, 3]


# ------------------------------------------------------------------------- above line 65 535

PAD = 65_520


def _long_file(path: Path) -> dict[str, LineRange]:
    """Varied markup from line 65 521 to past line 65 560, where libxml2's lines go wrong."""
    expected: dict[str, LineRange] = {}
    lines = ["<r>"] + [f'<e ID="pad{k}"/>' for k in range(2, PAD + 1)]

    def add(name: str, chunk: list[str]) -> None:
        start = len(lines) + 1
        lines.extend(chunk)
        expected[name] = LineRange(start, len(lines))

    for round_ in range(3):
        add(f"multi{round_}", [f'<m ID="multi{round_}"', ' a="x>y"', ">", "<k/>", "</m>"])
        add(f"self{round_}", [f'<s ID="self{round_}"', "/>"])
        lines.append("<!-- <x/> -->")
        add(f"after-comment{round_}", [f'<c ID="after-comment{round_}"><k/></c>'])
        add(f"nested{round_}", [f'<n ID="nested{round_}"><o><p/></o>', "</n>"])
        lines.append("<![CDATA[</n>]]>")
        add(f"one-line{round_}", [f'<o ID="one-line{round_}"/>'])
    lines.append("</r>")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return expected


def test_exact_ranges_above_line_65535(tmp_path: Path) -> None:
    path = tmp_path / "long.xml"
    expected = _long_file(path)
    ranges = read_source(path)
    assert ranges.exact
    assert (
        min(r.first for r in expected.values()) <= 65_535 < max(r.last for r in expected.values())
    )
    assert {name: ranges.range_of_id(name) for name in expected} == expected
    assert ranges.range_of_id("pad100") == LineRange(100, 100)
    assert ranges.range_of_xpath("/r[1]") == LineRange(1, ranges.text.line_count)


def test_libxml2_lines_above_65535_are_unreliable(tmp_path: Path) -> None:
    """Why the ranges come from the text: the parser's line differs from the true one there."""
    path = tmp_path / "long.xml"
    expected = _long_file(path)
    tree = xmlsafe.parse_document(path)
    wrong = [
        name
        for element in tree.getroot()
        if (name := str(element.get("ID"))) in expected
        and expected[name].last >= 65_535
        and xmlsafe.element_line(element) not in (expected[name].first, expected[name].last)
    ]
    assert wrong  # if this fails, libxml2 became exact: the check in build_ranges can be tightened
