"""Decoding and line splitting of the XML source view.

The lines must be the lines libxml2 counts, so that a line the analyser reports is the line the
page shows: each case is checked against the parser's own line numbers. Synthetic files only.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from dexpi_kg.readers import xmlsafe
from dexpi_kg.source.text import decode_source, detect_encoding, read_source_text, split_lines

DECLARATION = '<?xml version="1.0" encoding="{}"?>\n'


def _lines_of_elements(path: Path) -> dict[str, int]:
    root = xmlsafe.parse_document(path).getroot()
    return {str(e.get("n")): xmlsafe.element_line(e) or 0 for e in root.iter() if e.get("n")}


@pytest.mark.parametrize(
    ("encoded", "encoding"),
    [
        ((DECLARATION.format("UTF-8") + "<r>æ\n<a/></r>").encode(), "UTF-8"),
        (("<r>æ\n<a/></r>").encode("utf-8-sig"), "UTF-8"),
        (("<r>æ\n<a/></r>").encode(), "UTF-8"),
        ((DECLARATION.format("UTF-16") + "<r>æ\n<a/></r>").encode("utf-16-le"), "UTF-16"),
        (
            b"\xff\xfe" + (DECLARATION.format("UTF-16") + "<r>æ\n<a/></r>").encode("utf-16-le"),
            "UTF-16",
        ),
        (
            b"\xfe\xff" + (DECLARATION.format("UTF-16") + "<r>æ\n<a/></r>").encode("utf-16-be"),
            "UTF-16",
        ),
        ((DECLARATION.format("UTF-16") + "<r>æ\n<a/></r>").encode("utf-16-be"), "UTF-16"),
        ((DECLARATION.format("ISO-8859-1") + "<r>æ\n<a/></r>").encode("latin-1"), "ISO-8859-1"),
        ((DECLARATION.format("windows-1252") + "<r>æ€\n<a/></r>").encode("cp1252"), "WINDOWS-1252"),
    ],
)
def test_the_encodings_are_decoded(encoded: bytes, encoding: str) -> None:
    text = decode_source(encoded)
    assert text.problem is None
    assert text.encoding == encoding
    assert text.lines[-2].endswith("æ") or text.lines[-2].endswith("æ€")
    assert text.lines[-1] == "<a/></r>"
    assert not text.lines[0].startswith("﻿")
    assert text.size == len(encoded)


def test_a_declaration_of_utf16_over_ascii_bytes_is_read_as_utf8() -> None:
    encoded = (DECLARATION.format("UTF-16") + "<r>æ</r>").encode("utf-8")
    assert decode_source(encoded).encoding == "UTF-8"


@pytest.mark.parametrize(
    ("encoded", "problem"),
    [
        (b"\xef\xbb\xbf<r>\xff</r>", "cannot be decoded as UTF-8: invalid bytes at byte 6"),
        (b"<r>\xc3</r>", "cannot be decoded as UTF-8"),
        (DECLARATION.format("x-unknown-9").encode() + b"<r/>", "unknown encoding 'x-unknown-9'"),
        (b"\xff\xfe\x00\x00<\x00\x00\x00", "UTF-32"),
        (b"", "The file is empty."),
        (b"\xef\xbb\xbf", "The file is empty."),
    ],
)
def test_a_file_that_cannot_be_shown_gives_a_problem(encoded: bytes, problem: str) -> None:
    text = decode_source(encoded)
    assert text.lines == ()
    assert text.problem is not None
    assert problem in text.problem


def test_an_unreadable_file_gives_a_problem(tmp_path: Path) -> None:
    text = read_source_text(tmp_path)  # a folder cannot be read as a file
    assert text.lines == ()
    assert text.problem is not None
    assert text.problem.startswith("The file cannot be read")
    missing = read_source_text(tmp_path / "missing.xml")
    assert missing.problem is not None
    assert missing.encoding is None


def test_detect_encoding_skips_the_byte_order_mark() -> None:
    assert detect_encoding(b"\xef\xbb\xbf<r/>") == ("utf-8", "UTF-8", 3)
    assert detect_encoding(b"\xff\xfe<\x00") == ("utf-16-le", "UTF-16", 2)
    assert detect_encoding(b"<\x00?\x00") == ("utf-16-le", "UTF-16", 0)
    assert detect_encoding(b"<r/>") == ("utf-8", "UTF-8", 0)


def test_split_lines_counts_like_libxml2() -> None:
    assert split_lines("") == ()
    assert split_lines("a") == ("a",)
    assert split_lines("a\n") == ("a",)
    assert split_lines("a\n\n") == ("a", "")
    assert split_lines("a\r\nb\rc\nd") == ("a", "b\rc", "d")
    assert split_lines("a\u2028b\x85c\x0bd\x0ce") == ("a\u2028b\x85c\x0bd\x0ce",)


@pytest.mark.parametrize("ending", ["\n", "\r\n"])
def test_the_lines_are_the_lines_libxml2_reports(tmp_path: Path, ending: str) -> None:
    """Mixed line ends, a lone carriage return and U+2028: the parser and the text agree."""
    body = ending.join(
        [
            "<r>",
            '<e n="1"/>',
            '<e n="2"/>\r<e n="3"/>',  # a lone carriage return does not end a line
            '<e n="4"/>\u2028<e n="5"/>',
            '<e\n n="6"/>',
            "</r>",
        ]
    )
    path = tmp_path / "endings.xml"
    path.write_bytes(body.encode("utf-8"))
    text = read_source_text(path)
    for name, line in _lines_of_elements(path).items():
        assert f'n="{name}"' in text.lines[line - 1], (name, line)
    assert text.joined().count("\n") == text.line_count - 1


def test_iso_8859_1_lines_agree_with_the_parser(tmp_path: Path) -> None:
    path = tmp_path / "latin.xml"
    path.write_bytes(
        (DECLARATION.format("ISO-8859-1") + '<r>\nø\n<e n="1" v="å"/>\n</r>\n').encode("latin-1")
    )
    text = read_source_text(path)
    assert _lines_of_elements(path) == {"1": 4}
    assert text.lines[3] == '<e n="1" v="å"/>'
