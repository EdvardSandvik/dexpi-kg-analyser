"""The XML source view: the input file's text, its element line ranges, ``source.html``.

``read_source`` reads a file once into :class:`SourceRanges` (the decoded lines and the exact first
and last line of every element, found by ``ID`` or canonical XPath); ``write_source_page`` writes
``source.html``; ``excerpt`` gives the lines of one element for the panel of ``view.html``;
``node_ranges`` maps knowledge graph node identifiers to line ranges.
"""

from __future__ import annotations

from dexpi_kg.source.page import (
    SOURCE_FILE,
    Excerpt,
    SourceOptions,
    excerpt,
    node_ranges,
    panel_data,
    render_source_page,
    write_source_page,
)
from dexpi_kg.source.ranges import LineRange, SourceRanges, build_ranges, read_source
from dexpi_kg.source.text import SourceText, decode_source, read_source_text

__all__ = [
    "SOURCE_FILE",
    "Excerpt",
    "LineRange",
    "SourceOptions",
    "SourceRanges",
    "SourceText",
    "build_ranges",
    "decode_source",
    "excerpt",
    "node_ranges",
    "panel_data",
    "read_source",
    "read_source_text",
    "render_source_page",
    "write_source_page",
]
