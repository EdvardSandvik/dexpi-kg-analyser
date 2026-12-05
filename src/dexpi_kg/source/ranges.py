"""The exact first and last line of every element of a file.

libxml2 gives an element one line only, and not its first one: ``sourceline`` is the line of the
``>`` that closes the start tag (a start tag over several lines reports its last line; measured
with lxml 6.1 and libxml2 2.14). The end tag has no line at all. Above line 65 535 the
reported line is not reliable either: libxml2 keeps a node's line in 16 bits and then derives it
from a neighbouring node, which gives the true line, one line too many, or 65 535 itself depending
on what precedes the element (:func:`dexpi_kg.readers.xmlsafe.element_line`
corrects only the most common case, "one line too many").

So the ranges come from one pass over the decoded text with a small tokenizer that knows
comments, CDATA sections, processing instructions, the document type declaration and quoted
attribute values that contain ``>``; a stack of open elements gives each end tag its element.
The start tags are met in document order, the same order in which lxml lists the elements, so the
*k*-th start tag is the *k*-th element of the tree. As a check, the numbers of elements must be
equal, every start tag must be closed, and below line 65 535 (where libxml2 is exact) the line of
each start tag's ``>`` must equal the line libxml2 reports. When the check fails, the ranges fall
back to the single line :func:`~dexpi_kg.readers.xmlsafe.element_line` gives and
:attr:`SourceRanges.exact` is false. The scanner and the check live in
:mod:`dexpi_kg.readers.elementlines`, where the readers take the line of every element from them
(the first line of its start tag), so a finding's line and the range shown here agree.

Elements are found by their ``ID`` attribute and by their canonical XPath (a positional predicate
on every step, decision record 0007, section 1), which is how findings and knowledge graph nodes
name them. The tokenizer runs only on a file that lxml parsed, so it never meets markup that is
not well formed.
"""

from __future__ import annotations

import re
from array import array
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from lxml import etree

from dexpi_kg.model.findings import FindingLocation
from dexpi_kg.readers.elementlines import (
    LIBXML2_EXACT_BELOW,
    ScannedElements,
    iter_elements,
    scan_elements,
    scan_matches,
)
from dexpi_kg.readers.xmlsafe import element_line, parse_document
from dexpi_kg.source.text import SourceText, read_source_text

__all__ = [
    "LIBXML2_EXACT_BELOW",
    "LineRange",
    "ScannedElements",
    "SourceRanges",
    "build_ranges",
    "canonical_element_xpath",
    "iter_elements",
    "read_source",
    "scan_elements",
]

_ATTRIBUTE_STEP = re.compile(r"/@[^/\[\]]+$")
_BARE_STEP = re.compile(r"^[^\[\]@()]+$")


@dataclass(frozen=True, slots=True, order=True)
class LineRange:
    """Lines ``first`` to ``last`` of a file, both counted from 1 and included."""

    first: int
    last: int

    def __post_init__(self) -> None:
        if self.first < 1 or self.last < self.first:
            raise ValueError(f"not a line range: {self.first}-{self.last}")

    def to_json(self) -> list[int]:
        """``[first, last]``."""
        return [self.first, self.last]


def canonical_element_xpath(xpath: str) -> str:
    """The XPath of the element an XPath names: a final ``@Name`` step dropped, ``[1]`` added."""
    path = _ATTRIBUTE_STEP.sub("", xpath)
    steps = path.split("/")[1:]
    return "/" + "/".join(f"{s}[1]" if _BARE_STEP.match(s) else s for s in steps)


@dataclass(slots=True)
class SourceRanges:
    """The text of one file and the line range of each of its elements.

    Build it with :func:`read_source` (or :func:`build_ranges` for a text and a tree already in
    hand). ``parsed`` is false when the file could not be parsed: then only line locations can be
    shown. ``exact`` is false when the ranges fell back to the single line libxml2 reports.
    """

    text: SourceText
    parsed: bool = False
    exact: bool = False
    _first: array[int] = field(default_factory=lambda: array("l"))
    _last: array[int] = field(default_factory=lambda: array("l"))
    _by_id: dict[str, int] = field(default_factory=dict)
    _by_xpath: dict[str, int] = field(default_factory=dict)

    @property
    def element_count(self) -> int:
        """The number of elements with a range."""
        return len(self._first)

    def element_range(self, index: int) -> LineRange:
        """The range of the element at ``index`` in document order."""
        return LineRange(self._first[index], self._last[index])

    def element_ids(self) -> tuple[str, ...]:
        """The ``ID`` values that have a range, sorted."""
        return tuple(sorted(self._by_id))

    def range_of_id(self, element_id: str) -> LineRange | None:
        """The range of the first element with this ``ID``, or ``None``."""
        index = self._by_id.get(element_id)
        return None if index is None else self.element_range(index)

    def range_of_xpath(self, xpath: str) -> LineRange | None:
        """The range of the element an XPath names (an attribute step names its element)."""
        if not xpath.startswith("/"):
            return None
        index = self._by_xpath.get(xpath)
        if index is None:
            index = self._by_xpath.get(canonical_element_xpath(xpath))
        return None if index is None else self.element_range(index)

    def range_of_line(self, line: int | None) -> LineRange | None:
        """The one-line range of a line of the file, or ``None`` for a line it does not have."""
        if line is None or not 1 <= line <= self.text.line_count:
            return None
        return LineRange(line, line)

    def range_of_location(self, location: FindingLocation | Mapping[str, Any]) -> LineRange | None:
        """The range a finding location points to: its XPath, else its ``ID``, else its line.

        ``location`` is a :class:`FindingLocation` or the ``location`` object of the findings
        report (``xpath``, ``elementId``, ``line``).
        """
        if isinstance(location, FindingLocation):
            xpath, element_id, line = location.xpath, location.element_id, location.line
        else:
            xpath, element_id, line = (
                location.get("xpath"),
                location.get("elementId"),
                location.get("line"),
            )
        if isinstance(xpath, str):
            found = self.range_of_xpath(xpath)
            if found is not None:
                return found
        if isinstance(element_id, str):
            found = self.range_of_id(element_id)
            if found is not None:
                return found
        return self.range_of_line(line if isinstance(line, int) else None)


def build_ranges(text: SourceText, tree: etree._ElementTree | None) -> SourceRanges:
    """The ranges of the elements of ``tree``, whose file has the text ``text``."""
    result = SourceRanges(text)
    if text.problem is not None or tree is None:
        return result
    result.parsed = True
    elements = list(iter_elements(tree.getroot()))
    scanned = scan_elements(text.joined())
    exact = scan_matches(scanned, [element for element, _ in elements])
    if exact:
        result._first, result._last = scanned.first, scanned.last
    else:
        lines = [element_line(element) or 1 for element, _ in elements]
        result._first, result._last = array("l", lines), array("l", lines)
    result.exact = exact
    for index, (element, xpath) in enumerate(elements):
        result._by_xpath[xpath] = index
        element_id = element.get("ID")
        if element_id:
            result._by_id.setdefault(element_id, index)
    return result


def read_source(path: Path, tree: etree._ElementTree | None = None) -> SourceRanges:
    """Read a file and the ranges of its elements (never raises).

    ``tree`` is the file already parsed with :func:`dexpi_kg.readers.xmlsafe.parse_document`, so
    that it is not parsed twice; without it the file is parsed here. A file that cannot be parsed
    still gives its text, without element ranges.
    """
    text = read_source_text(path)
    if text.problem is not None:
        return SourceRanges(text)
    if tree is None:
        try:
            tree = parse_document(path)
        except (etree.LxmlError, OSError, UnicodeError, MemoryError, ValueError):
            tree = None
    return build_ranges(text, tree)
