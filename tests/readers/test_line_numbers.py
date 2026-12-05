"""Exact line numbers for any file length.

libxml2 2.14 reports a node that starts at line 65 535 or later one line too high in the usual
case. ``xmlsafe.node_line`` corrects that case; the readers take element lines from
the file's text instead (``tests/readers/test_element_lines.py``) and use ``node_line`` only as
the fallback. These tests use synthetic files of more than 70 000 lines.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from lxml import etree

from dexpi_kg.readers import xmlsafe

LINES = 70_002
PROBES = (2, 100, 65_533, 65_534, 65_535, 65_536, 65_537, 69_999, 70_001)


def _write_plain(path: Path) -> Path:
    """``<r>`` on line 1, ``<e n="k"/>`` on each line k from 2 to LINES - 1, ``</r>`` last."""
    body = "\n".join(f'<e n="{k}"/>' for k in range(2, LINES))
    path.write_text(f"<r>\n{body}\n</r>\n", encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def plain_tree(tmp_path_factory: pytest.TempPathFactory) -> etree._ElementTree:
    return xmlsafe.parse_document(_write_plain(tmp_path_factory.mktemp("lines") / "plain.xml"))


@pytest.mark.parametrize("line", PROBES)
def test_element_lines_are_exact_before_and_after_65535(
    plain_tree: etree._ElementTree, line: int
) -> None:
    element = plain_tree.getroot()[line - 2]
    assert element.get("n") == str(line)
    assert xmlsafe.element_line(element) == line


def test_every_element_line_is_exact(plain_tree: etree._ElementTree) -> None:
    wrong = [
        (element.get("n"), xmlsafe.element_line(element))
        for element in plain_tree.getroot()
        if xmlsafe.element_line(element) != int(element.get("n") or 0)
    ]
    assert wrong == []


def test_node_line_leaves_small_and_missing_lines_alone() -> None:
    assert xmlsafe.node_line(None) is None
    assert xmlsafe.node_line(0) is None
    assert xmlsafe.node_line(-1) is None
    assert xmlsafe.node_line(1) == 1
    assert xmlsafe.node_line(65_535) == 65_535


def test_the_offset_is_measured_not_assumed() -> None:
    assert xmlsafe._big_line_offset() in (0, 1)


def test_validation_error_lines_are_exact(plain_tree: etree._ElementTree) -> None:
    schema = etree.XMLSchema(
        etree.fromstring(
            b'<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"><xs:element name="r">'
            b'<xs:complexType><xs:sequence><xs:element name="e" maxOccurs="unbounded">'
            b'<xs:complexType><xs:attribute name="n" type="xs:int"/></xs:complexType>'
            b"</xs:element></xs:sequence></xs:complexType></xs:element></xs:schema>",
            xmlsafe.safe_parser(),
        )
    )
    root = plain_tree.getroot()
    for line in (100, 69_999):
        root[line - 2].set("n", "not-a-number")
    assert not schema.validate(plain_tree)
    assert [xmlsafe.node_line(entry.line) for entry in schema.error_log] == [100, 69_999]
    for line in (100, 69_999):
        root[line - 2].set("n", str(line))
