"""Exact element lines from the file's text, for any file length.

Above line 65 535 libxml2's ``sourceline`` is right, one line too high or stuck at 65 535,
depending on what precedes the element (measured with lxml 6.1 and libxml2 2.14). The readers take
every element line from the scanner of :mod:`dexpi_kg.readers.elementlines` instead: the line of an
element is the first line of its start tag. Synthetic files only.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from lxml import etree

from dexpi_kg.api import analyse
from dexpi_kg.readers import elementlines, xmlsafe, xsd
from dexpi_kg.readers.coverage import RawXmlView
from dexpi_kg.readers.elementlines import FALLBACK_NOTE, ElementLines, element_lines
from dexpi_kg.rules.context import RawXmlAccess
from dexpi_kg.source.ranges import read_source

PAD = 69_000
#: Each target element with the chunk of lines that holds it; its start tag begins on the line
#: of the chunk that contains ``ID="name"``.
CHUNKS: dict[str, list[str]] = {
    # libxml2 is right: text precedes the element in its parent.
    "right": ['<p>t<x ID="right"/></p>'],
    # libxml2 is one line too high: the usual case, an element on its own line.
    "high": ['<x ID="high"/>'],
    # libxml2 is stuck at 65 535: the parent's start tag has no text before the child.
    "stuck": ['<p><x ID="stuck"/></p>'],
    # A start tag over three lines, with a ``>`` inside an attribute value.
    "multi": ['<x ID="multi"', ' a="1>2"', "/>"],
    # A multi-line element with content: its range ends at its end tag.
    "multi-range": ['<p ID="multi-range"', ">", '<x ID="inner"/>', "</p>"],
}
#: How libxml2 reports each case today (``sourceline`` minus the true first line), or ``None``
#: for "stuck at 65 535".
LIBXML2_OFFSET: dict[str, int | None] = {"right": 0, "high": 1, "stuck": None, "multi": 3}

SCHEMA = (
    b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">'
    b'<xs:complexType name="any" mixed="true"><xs:sequence>'
    b'<xs:any minOccurs="0" maxOccurs="unbounded"/></xs:sequence>'
    b'<xs:anyAttribute processContents="skip"/></xs:complexType>'
    b'<xs:element name="r" type="any"/><xs:element name="e" type="any"/>'
    b'<xs:element name="p" type="any"/><xs:element name="m" type="any"/>'
    b'<xs:element name="x"><xs:complexType><xs:attribute name="ID" type="xs:int"/>'
    b'<xs:attribute name="a" type="xs:string"/></xs:complexType></xs:element></xs:schema>'
)


def _write_long(path: Path) -> dict[str, tuple[int, int]]:
    """A file of more than 70 000 lines; the first and last line of every target element."""
    lines = ["<r>", '<m ID="low"', ' b="x"', ">", "</m>"]
    expected: dict[str, tuple[int, int]] = {"low": (2, 5)}
    lines += ["<e/>"] * (PAD - len(lines))
    for name, chunk in CHUNKS.items():
        start = len(lines) + 1
        lines += chunk
        expected[name] = (start, len(lines))
    expected["inner"] = (expected["multi-range"][0] + 2,) * 2
    lines += ["<e/>"] * 1_200 + ["</r>"]
    assert len(lines) > 70_000
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return expected


@pytest.fixture(scope="module")
def long_file(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, tuple[int, int]]]:
    path = tmp_path_factory.mktemp("element-lines") / "long.xml"
    return path, _write_long(path)


def _by_id(tree: etree._ElementTree, name: str) -> etree._Element:
    (element,) = tree.getroot().xpath(f'//*[@ID="{name}"]')
    assert isinstance(element, etree._Element)
    return element


def test_libxml2_has_the_three_cases_above_65535(
    long_file: tuple[Path, dict[str, tuple[int, int]]],
) -> None:
    """Why the lines come from the text. If this fails, libxml2 changed: re-measure."""
    path, expected = long_file
    tree = xmlsafe.parse_document(path)
    reported = {name: _by_id(tree, name).sourceline for name in LIBXML2_OFFSET}
    wanted = {
        name: 65_535 if offset is None else expected[name][0] + offset
        for name, offset in LIBXML2_OFFSET.items()
    }
    assert reported == wanted
    # The older line correction is right only in the usual case.
    assert xmlsafe.element_line(_by_id(tree, "high")) == expected["high"][0]
    assert xmlsafe.element_line(_by_id(tree, "right")) == expected["right"][0] - 1
    assert xmlsafe.element_line(_by_id(tree, "stuck")) == 65_535


def test_element_lines_are_the_first_line_of_the_start_tag(
    long_file: tuple[Path, dict[str, tuple[int, int]]],
) -> None:
    path, expected = long_file
    tree = xmlsafe.parse_document(path)
    lines = element_lines(path, tree)
    assert lines.exact
    assert lines.note is None
    for name, (first, last) in expected.items():
        element = _by_id(tree, name)
        assert lines.line_of(element) == first, name
        assert lines.range_of(element) == (first, last), name
    # Every element, not only the targets: the padding lines hold one element each.
    root = tree.getroot()
    assert lines.line_of(root) == 1
    assert lines.line_of(root[1]) == 6
    assert lines.line_of(root[-1]) == PAD + sum(map(len, CHUNKS.values())) + 1_200


def test_finding_line_xpath_range_and_source_view_agree(
    long_file: tuple[Path, dict[str, tuple[int, int]]],
) -> None:
    """The rules' line, the line of the element's XPath and the XML source view's range."""
    path, expected = long_file
    tree = xmlsafe.parse_document(path)
    lines = element_lines(path, tree)
    raw = RawXmlAccess(RawXmlView(tree=tree, id_index={}, coverage=None, lines=lines))  # type: ignore[arg-type]
    ranges = read_source(path, tree)
    assert ranges.exact
    for name, (first, last) in expected.items():
        element = _by_id(tree, name)
        xpath = raw.xpath_of(element)
        assert raw.line_of(element) == first, name
        assert lines.line_of_xpath(xpath) == first, name
        assert lines.line_of_xpath(f"{xpath}/@ID") == first, name
        shown = ranges.range_of_xpath(xpath)
        assert shown is not None
        assert (shown.first, shown.last) == (first, last), name
        assert ranges.range_of_location({"xpath": xpath, "line": first}) == shown, name


def test_schema_error_lines_are_exact(
    long_file: tuple[Path, dict[str, tuple[int, int]]],
) -> None:
    path, expected = long_file
    tree = xmlsafe.parse_document(path)
    lines = element_lines(path, tree)
    schema = etree.XMLSchema(etree.fromstring(SCHEMA, xmlsafe.safe_parser()))
    assert not schema.validate(tree)
    found = {
        re.search(r"'(\w[\w-]*)' is not a valid value", entry.message).group(1): (  # type: ignore[union-attr]
            lines.line_of_xpath(xsd.canonical_xpath(entry.path), entry.line)
        )
        for entry in schema.error_log
    }
    assert found == {
        name: expected[name][0] for name in ("right", "high", "stuck", "multi", "inner")
    }


def test_unknown_xpath_keeps_the_reported_line(
    long_file: tuple[Path, dict[str, tuple[int, int]]],
) -> None:
    path, _ = long_file
    lines = element_lines(path, xmlsafe.parse_document(path))
    assert lines.line_of_xpath("/r[1]/nothing[1]", 42) == 42
    assert lines.line_of_xpath(None, 70_000) == xmlsafe.node_line(70_000)
    assert lines.line_of_xpath("/r[1]/nothing[1]") is None


def test_multi_line_start_tags_below_65535(tmp_path: Path) -> None:
    path = tmp_path / "short.xml"
    path.write_text('<r>\n<a ID="a"\n b="1"\n>\n<c ID="c"\n/>\n</a>\n</r>\n', encoding="utf-8")
    tree = xmlsafe.parse_document(path)
    lines = element_lines(path, tree)
    assert lines.exact
    assert _by_id(tree, "a").sourceline == 4  # libxml2: the line of the closing ``>``
    assert lines.line_of(_by_id(tree, "a")) == 2
    assert lines.range_of(_by_id(tree, "a")) == (2, 7)
    assert lines.line_of(_by_id(tree, "c")) == 5


def test_carriage_returns_count_as_libxml2_counts_them(tmp_path: Path) -> None:
    path = tmp_path / "crlf.xml"
    path.write_bytes(b'<r>\r\n<a ID="a"/>\r<b ID="b"/>\r\n</r>\r\n')
    tree = xmlsafe.parse_document(path)
    lines = element_lines(path, tree)
    assert lines.exact
    assert [lines.line_of(_by_id(tree, n)) for n in "ab"] == [2, 2]


@pytest.mark.parametrize("problem", ["changed", "unreadable", "undecodable"])
def test_fallback_to_the_parser_lines(tmp_path: Path, problem: str) -> None:
    path = tmp_path / "file.xml"
    path.write_text('<r>\n<a ID="a"\n/>\n</r>\n', encoding="utf-8")
    tree = xmlsafe.parse_document(path)
    if problem == "changed":
        path.write_text('<r>\n<a ID="a"/>\n<b/>\n</r>\n', encoding="utf-8")
    elif problem == "unreadable":
        path.unlink()
    else:
        path.write_bytes(b"\x00\x00\xfe\xff")
    lines = element_lines(path, tree)
    assert not lines.exact
    assert lines.note == FALLBACK_NOTE
    element = _by_id(tree, "a")
    assert lines.line_of(element) == xmlsafe.element_line(element) == 3
    assert lines.range_of(element) is None
    assert lines.line_of_xpath("/r[1]/a[1]", 3) == 3


def test_a_view_without_lines_uses_the_parser_lines(tmp_path: Path) -> None:
    path = tmp_path / "file.xml"
    path.write_text('<r>\n<a ID="a"\n/>\n</r>\n', encoding="utf-8")
    tree = xmlsafe.parse_document(path)
    raw = RawXmlAccess(RawXmlView(tree=tree, id_index={}, coverage=None))  # type: ignore[arg-type]
    assert raw.line_of(_by_id(tree, "a")) == 3
    assert ElementLines(None).line_of(_by_id(tree, "a")) == 3


# ------------------------------------------------------------------ through the whole analyser

EXAMPLE = Path(__file__).parents[1] / "fixtures" / "public" / "dexpi-1.3" / "C01V04-VER.EX01.xml"
INSERTED = 70_000


@pytest.fixture(scope="module")
def padded_example(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path, int]:
    """The public example, and the same with 70 000 empty lines after the root's start tag.

    The end tag of each piping network segment is moved up to its last child, so that libxml2
    has no text after that child to take a line from: there its line is far off.
    """
    folder = tmp_path_factory.mktemp("padded")
    text = re.sub(r"(<[^>]*/>)\s*(</PipingNetworkSegment>)", r"\1\2", EXAMPLE.read_text("utf-8"))
    match = re.search(r"<PlantModel\b[^>]*>", text)
    assert match is not None
    (folder / "as-is").mkdir()
    (folder / "padded").mkdir()
    original = folder / "as-is" / EXAMPLE.name
    padded = folder / "padded" / EXAMPLE.name
    original.write_text(text, encoding="utf-8")
    padded.write_text(text[: match.end()] + "\n" * INSERTED + text[match.end() :], "utf-8")
    return original, padded, text[: match.end()].count("\n") + 1


def test_finding_lines_of_a_long_file_are_exact(padded_example: tuple[Path, Path, int]) -> None:
    original, padded, root_line = padded_example
    before = analyse(original).findings
    after = analyse(padded).findings
    assert [(f.rule_id, f.location.xpath, f.message) for f in after] == [
        (f.rule_id, f.location.xpath, f.message) for f in before
    ]
    moved = [
        None
        if f.location.line is None
        else f.location.line + (INSERTED if f.location.line > root_line else 0)
        for f in before
    ]
    assert [f.location.line for f in after] == moved
    assert any(line and line > 65_535 for line in moved)
    # The parser's corrected line (used in older versions) is wrong for some of these findings.
    tree = xmlsafe.parse_document(padded)
    parser_lines = [
        xmlsafe.element_line(tree.xpath(f.location.xpath)[0]) for f in after if f.location.xpath
    ]
    assert parser_lines != [f.location.line for f in after if f.location.xpath]
    ranges = read_source(padded)
    for finding in after:
        if finding.location.xpath and finding.location.line:
            shown = ranges.range_of_location(finding.location)
            assert shown is not None
            assert shown.first == finding.location.line


def test_the_report_has_no_fallback_note(padded_example: tuple[Path, Path, int]) -> None:
    _, padded, _ = padded_example
    assert [f.record.version_note for f in analyse(padded).files] == [None]


def test_the_reader_notes_a_fallback(
    padded_example: tuple[Path, Path, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    original, _, _ = padded_example
    from dexpi_kg.readers.proteus import core

    monkeypatch.setattr(core, "element_lines", lambda path, tree: ElementLines(tree.getroot()))
    result = analyse(original)
    assert [f.record.version_note for f in result.files] == [FALLBACK_NOTE]
    assert len(result.findings) == len(analyse(original.parent).findings)


def test_scan_matches_rejects_a_different_tree() -> None:
    scanned = elementlines.scan_elements("<r>\n<a/>\n</r>")
    tree = etree.fromstring(b"<r><a/><b/></r>")
    assert not elementlines.scan_matches(scanned, list(tree.iter(etree.Element)))
    unbalanced = elementlines.scan_elements("<r>\n<a>\n</r>")
    assert not unbalanced.balanced
