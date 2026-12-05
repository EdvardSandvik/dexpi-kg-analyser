"""The exact lines of the elements of a parsed file, from the file's own text.

libxml2 gives an element one line only, and not its first one: ``sourceline`` is the line of the
``>`` that closes the start tag (a start tag over several lines reports its last line; measured
with lxml 6.1 and libxml2 2.14). The end tag has no line at all. Above line 65 535 the
reported line is not reliable either: libxml2 keeps a node's line in 16 bits and then derives it
from a neighbouring node, which gives the true line, one line too many, or 65 535 itself depending
on what precedes the element.

So the lines come from one pass over the decoded text with a small tokenizer that knows comments,
CDATA sections, processing instructions, the document type declaration and quoted attribute values
that contain ``>``; a stack of open elements gives each end tag its element. The start tags are met
in document order, the same order in which lxml lists the elements, so the *k*-th start tag is the
*k*-th element of the tree. As a check, the numbers of elements must be equal, every start tag
must be closed, and below line 65 535 (where libxml2 is exact) the line of each start tag's ``>``
must equal the line libxml2 reports. When the check fails, the lines fall back to
:func:`~dexpi_kg.readers.xmlsafe.element_line` and :attr:`ElementLines.exact` is false.

**Convention (decision record 0008, amendment of 2026-10-19).** The line of an element is the first
line of its start tag, the line of its ``<``. That is where an editor's "go to line" should land
and where the XML source view's highlighted range begins; it does not depend on how a writer
wrapped the attributes.

The scanner and the text decoding live here, in the readers package, because the readers need
them and the XML source view (``dexpi_kg.source``) already depends on the readers; the source view
re-exports them unchanged. The tokenizer runs only on a file that lxml parsed, so it never meets
markup that is not well formed. Nothing here raises on bad input.
"""

from __future__ import annotations

import codecs
import re
from array import array
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

from dexpi_kg.readers.xmlsafe import element_line, node_line

# ----------------------------------------------------------------------------- text decoding

#: How many bytes are searched for the XML declaration.
_DECLARATION_BYTES = 512
_DECLARATION = re.compile(rb"^<\?xml[^>]*?\bencoding\s*=\s*([\"'])([A-Za-z][A-Za-z0-9._-]*)\1")
_BOMS: tuple[tuple[bytes, str, str], ...] = (
    (b"\x00\x00\xfe\xff", "", "UTF-32"),
    (b"\xff\xfe\x00\x00", "", "UTF-32"),
    (b"\xef\xbb\xbf", "utf-8", "UTF-8"),
    (b"\xff\xfe", "utf-16-le", "UTF-16"),
    (b"\xfe\xff", "utf-16-be", "UTF-16"),
)


def detect_encoding(data: bytes) -> tuple[str, str, int] | str:
    """``(Python codec, display name, bytes to skip)`` for ``data``, or a problem sentence.

    The byte order mark wins; then the byte pattern of ``<?`` in UTF-16 without a mark; then the
    ``encoding`` of the XML declaration; else UTF-8, the XML default.
    """
    for mark, codec, name in _BOMS:
        if data.startswith(mark):
            if not codec:
                return f"The file is encoded as {name}, which this view cannot show."
            return codec, name, len(mark)
    if data.startswith(b"\x00<\x00?"):
        return "utf-16-be", "UTF-16", 0
    if data.startswith(b"<\x00?\x00"):
        return "utf-16-le", "UTF-16", 0
    match = _DECLARATION.match(data[:_DECLARATION_BYTES])
    if match is None:
        return "utf-8", "UTF-8", 0
    declared = match.group(2).decode("ascii")
    try:
        info = codecs.lookup(declared)
    except LookupError:
        return f"The file declares the unknown encoding {declared!r}."
    if info.name.startswith(("utf-16", "utf-32")):
        # Declared as UTF-16 or UTF-32 but the bytes are ASCII-compatible: libxml2 reads UTF-8.
        return "utf-8", "UTF-8", 0
    return info.name, declared.upper(), 0


@dataclass(frozen=True, slots=True)
class DecodedText:
    """The decoded text of a file without its byte order mark, or why it cannot be decoded."""

    text: str
    encoding: str | None
    problem: str | None = None


def decode_text(data: bytes) -> DecodedText:
    """Decode the bytes of an XML file (never raises); line ends are left as they are."""
    detected = detect_encoding(data)
    if isinstance(detected, str):
        return DecodedText("", None, detected)
    codec, name, skip = detected
    try:
        text = data[skip:].decode(codec)
    except UnicodeDecodeError as error:
        offset = skip + error.start
        return DecodedText(
            "", name, f"The file cannot be decoded as {name}: invalid bytes at byte {offset}."
        )
    return DecodedText(text.removeprefix("﻿"), name)


# ------------------------------------------------------------------------------- the scanner

_QUOTED = r"\"[^\"]*+\"|'[^']*+'"
#: One markup construct. Text between constructs holds no ``<`` in a well-formed file.
_MARKUP = re.compile(
    r"<!--.*?-->"
    r"|<!\[CDATA\[.*?\]\]>"
    r"|<\?.*?\?>"
    rf"|<!(?:[^\[>\"']++|{_QUOTED}|\[(?:<!--.*?-->|[^\]\"']++|{_QUOTED})*+\])*+>"
    r"|</[^>]*+>"
    rf"|<(?:[^>\"']++|{_QUOTED})*+>",
    re.DOTALL,
)
_ATTRIBUTE_STEP = re.compile(r"/@[^/\[\]]+$")
#: libxml2 reports exact element lines below this line (see the module notes).
LIBXML2_EXACT_BELOW = 65_535


@dataclass(frozen=True, slots=True)
class ScannedElements:
    """The elements of a text in document order: first line, line of the start tag's ``>``, last.

    ``balanced`` is false when an end tag had no open element or an element was never closed.
    """

    first: array[int]
    tag_end: array[int]
    last: array[int]
    balanced: bool = True


def scan_elements(text: str) -> ScannedElements:
    """Scan the text of a well-formed file for element lines.

    Only ``\\n`` advances the line count, as in libxml2: a ``\\r\\n`` counts once and a lone
    ``\\r`` does not count.
    """
    first: array[int] = array("l")
    tag_end: array[int] = array("l")
    last: array[int] = array("l")
    stack: list[int] = []
    balanced = True
    count = text.count
    line = 1
    position = 0
    for match in _MARKUP.finditer(text):
        start = match.start()
        line += count("\n", position, start)
        position = start
        kind = text[start + 1]
        if kind in "!?":
            continue
        closing = match.end() - 1
        closing_line = line + count("\n", start, closing)
        if kind == "/":
            if stack:
                last[stack.pop()] = closing_line
            else:
                balanced = False
            continue
        first.append(line)
        tag_end.append(closing_line)
        if text[closing - 1] == "/":
            last.append(closing_line)
        else:
            last.append(0)
            stack.append(len(first) - 1)
    if stack:
        balanced = False
        for index in stack:
            last[index] = first[index]
    return ScannedElements(first, tag_end, last, balanced)


def iter_elements(root: etree._Element) -> Iterator[tuple[etree._Element, str]]:
    """Every element below and including ``root`` in document order, with its canonical XPath."""
    pending: list[tuple[etree._Element, str]] = [(root, f"/{etree.QName(root).text}[1]")]
    while pending:
        element, path = pending.pop()
        yield element, path
        positions: dict[str, int] = {}
        children: list[tuple[etree._Element, str]] = []
        for child in element:
            tag = child.tag
            if not isinstance(tag, str):  # comment, processing instruction, entity reference
                continue
            position = positions.get(tag, 0) + 1
            positions[tag] = position
            children.append((child, f"{path}/{tag}[{position}]"))
        pending.extend(reversed(children))


def document_elements(root: etree._Element) -> list[etree._Element]:
    """Every element below and including ``root`` in document order (no comments or the like)."""
    return list(root.iter(etree.Element))


def scan_matches(scanned: ScannedElements, elements: Sequence[etree._Element]) -> bool:
    """Whether the scan and the tree agree (the check of the module notes)."""
    if not scanned.balanced or len(scanned.first) != len(elements):
        return False
    return all(
        element.sourceline == end
        for element, end in zip(elements, scanned.tag_end, strict=True)
        if end < LIBXML2_EXACT_BELOW
    )


# ------------------------------------------------------------------------- lines of a tree

#: The note of a file whose element lines fell back to the parser's lines.
FALLBACK_NOTE = (
    "The element lines of this file could not be taken from its text, so they are the XML "
    "parser's: the line that ends each start tag, and above line 65 535 possibly one line off."
)


class ElementLines:
    """The exact lines of the elements of one parsed tree (build it with :func:`element_lines`).

    ``exact`` is false when the scan of the text did not match the tree; every line then comes
    from :func:`~dexpi_kg.readers.xmlsafe.element_line`, as in older versions, and :attr:`note`
    says so.
    """

    __slots__ = ("_by_xpath", "_first", "_index", "_last", "_root", "exact")

    def __init__(
        self,
        root: etree._Element | None,
        elements: Sequence[etree._Element] = (),
        scanned: ScannedElements | None = None,
    ) -> None:
        self._root = root
        self.exact = scanned is not None
        self._first: array[int] = scanned.first if scanned is not None else array("l")
        self._last: array[int] = scanned.last if scanned is not None else array("l")
        self._index: dict[etree._Element, int] = (
            {element: index for index, element in enumerate(elements)} if self.exact else {}
        )
        self._by_xpath: dict[str, int] | None = None

    @property
    def note(self) -> str | None:
        """A sentence for the file's entry of the report when the lines fell back, else ``None``."""
        return None if self.exact else FALLBACK_NOTE

    def line_of(self, element: etree._Element) -> int | None:
        """The first line of the element's start tag (the parser's line on fallback)."""
        index = self._index.get(element)
        if index is None:
            return element_line(element)
        return self._first[index]

    def range_of(self, element: etree._Element) -> tuple[int, int] | None:
        """The first and last line of the element, or ``None`` on fallback."""
        index = self._index.get(element)
        if index is None:
            return None
        return self._first[index], self._last[index]

    def line_of_xpath(self, xpath: str | None, reported: int | None = None) -> int | None:
        """The line of the element a canonical XPath names (``[n]`` on every step).

        Used for the lines of schema validation errors, which carry the XPath of their element (a
        final ``@Name`` step names the element that holds the attribute).
        When the XPath names no element, or on fallback, the line ``reported`` by libxml2 goes
        through :func:`~dexpi_kg.readers.xmlsafe.node_line`.
        """
        if self.exact and xpath and self._root is not None:
            xpath = _ATTRIBUTE_STEP.sub("", xpath)
            if self._by_xpath is None:
                self._by_xpath = {
                    path: index for index, (_, path) in enumerate(iter_elements(self._root))
                }
            index = self._by_xpath.get(xpath)
            if index is not None:
                return self._first[index]
        return node_line(reported)


def element_lines(path: Path, tree: etree._ElementTree) -> ElementLines:
    """The lines of the elements of ``tree``, parsed from the file ``path`` (never raises)."""
    root = tree.getroot()
    try:
        data = path.read_bytes()
    except OSError:
        return ElementLines(root)
    decoded = decode_text(data)
    if decoded.problem is not None:
        return ElementLines(root)
    scanned = scan_elements(decoded.text.replace("\r\n", "\n"))
    elements = document_elements(root)
    if not scan_matches(scanned, elements):
        return ElementLines(root)
    return ElementLines(root, elements, scanned)
