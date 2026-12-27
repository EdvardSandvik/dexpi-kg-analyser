"""The page ``source.html`` and the excerpts of the ``view.html`` panel.

One self-contained page: the text of the input file with line numbers, opened at
``#node=<identifier>`` (the lines of the knowledge graph node's source element, from its start tag
to its end tag), ``#line=<n>`` or ``#line=<n>-<m>``. Only the lines in view are put into the
document (a virtual list), so a file of hundreds of thousands of lines opens fast. The text is
embedded once, as one JSON string in a ``<script type="application/json">`` block; the page data
(the node ranges, the findings, the links) is a second block. The script uses no ``eval``, no
``new Function`` and no event handler attributes, so it runs under a Content-Security-Policy that
allows the inline script by its hash; every text the script shows goes through ``textContent``.
Nothing is loaded from the network.

The same input always gives the same bytes: the JSON is written with sorted keys and the findings
and nodes are sorted.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from dexpi_kg.drawing.details import Describer
from dexpi_kg.export.common import clean_text
from dexpi_kg.export.safe_write import safe_write_text
from dexpi_kg.kg import KnowledgeGraph
from dexpi_kg.model.findings import RUN_SCOPE_FILE
from dexpi_kg.source.ranges import LineRange, SourceRanges, read_source
from dexpi_kg.viz.navigation import links_html, navigation_script
from dexpi_kg.viz.render import SEVERITY_COLOURS, embed_json
from dexpi_kg.viz.view_data import SEVERITY_ORDER

SOURCE_FILE = "source.html"
#: The finding fields the page shows.
FINDING_FIELDS = ("findingId", "ruleId", "severity", "title", "message")
#: Excerpt defaults for the ``view.html`` panel: lines of the element shown before a gap, and the
#: characters of a line shown before it is cut.
EXCERPT_LIMIT = 40
EXCERPT_WIDTH = 400

_MARKER = re.compile(r"%%([A-Z_]+)%%")


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceOptions:
    """What the page needs beyond the text, the ranges and the findings.

    ``title`` names the page (normally the input file name). ``file_key`` is the ``location.file``
    of this file's findings in the report; ``None`` takes every finding except the run-level
    ones. The four links are relative links to the other pages of the same file, or ``None``; with
    this page they form the links to the element in focus in every view
    (:mod:`dexpi_kg.viz.navigation`), which carry its ``#node=``.
    """

    title: str = "XML source"
    file_key: str | None = None
    report_href: str | None = None
    view_href: str | None = None
    drawing_href: str | None = None
    graph_href: str | None = None


def _html(text: str) -> str:
    return (
        clean_text(text)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _asset(name: str) -> str:
    return (resources.files("dexpi_kg.source") / "templates" / name).read_text(encoding="utf-8")


def embed_text(text: str) -> str:
    """``text`` as a JSON string that is safe inside a ``<script type="application/json">`` block.

    The block ends only at ``</script``, and ``<!--`` changes how the block is read, so ``</`` is
    written ``<\\/`` and ``<!`` is written ``\\u003c!`` (both are JSON escapes of the same
    characters). Nothing else is escaped beyond JSON, so the page stays close to the file size;
    the page is UTF-8.
    """
    encoded = json.dumps(clean_text(text), ensure_ascii=False)
    return encoded.replace("</", "<\\/").replace("<!", "\\u003c!")


def node_ranges(ranges: SourceRanges, graph: KnowledgeGraph | None) -> dict[str, LineRange]:
    """The range of the source element of each knowledge graph node, by node identifier.

    A node is found by its source XPath (an attribute step names its element), else by its source
    element ``ID``. Nodes without a range are left out.
    """
    if graph is None or not ranges.parsed:
        return {}
    index = graph.source_index()
    found: dict[str, LineRange] = {}
    for xpath, iris in index.by_xpath.items():
        line_range = ranges.range_of_xpath(xpath)
        if line_range is not None:
            for iri in iris:
                found[iri] = line_range
    for element_id, iris in index.by_element_id.items():
        missing = [iri for iri in iris if iri not in found]
        line_range = ranges.range_of_id(element_id) if missing else None
        if line_range is not None:
            for iri in missing:
                found[iri] = line_range
    return found


def _pages(options: SourceOptions) -> dict[str, str]:
    """The view pages relative to the source page; the views not written are left out."""
    pages = {
        "report": options.report_href,
        "graph": options.graph_href,
        "drawing": options.drawing_href,
        "view": options.view_href,
        "source": SOURCE_FILE,
    }
    return {key: clean_text(value) for key, value in pages.items() if value}


def node_titles(graph: KnowledgeGraph | None, keys: Iterable[str]) -> dict[str, Any]:
    """The readable title of each node (via :class:`~dexpi_kg.drawing.details.Describer`).

    ``names`` holds each distinct title once and ``index`` one entry per node of ``keys`` (in that
    order): the position of its title in ``names``, or ``-1`` for a node without data of its own
    (the page then names it by its identifier).
    """
    if graph is None:
        return {"names": [], "index": []}
    describer = Describer(graph, None)
    names: dict[str, int] = {}
    index: list[int] = []
    for iri in keys:
        if not describer.known(iri):
            index.append(-1)
            continue
        title = clean_text(describer.title(iri))
        index.append(names.setdefault(title, len(names)))
    return {"names": list(names), "index": index}


def _compact_nodes(nodes: Mapping[str, LineRange]) -> dict[str, Any]:
    """The node ranges as ``prefix``, sorted ``keys`` (identifiers without it) and ``ranges``."""
    names = sorted(nodes)
    # the leading characters the identifiers share, not whole path parts (commonpath)
    prefix = os.path.commonprefix(names) if len(names) > 1 else ""  # noqa: RUF071
    flat: list[int] = []
    for name in names:
        flat.extend(nodes[name].to_json())
    return {
        "prefix": clean_text(prefix),
        "keys": [clean_text(name[len(prefix) :]) for name in names],
        "ranges": flat,
    }


def _findings_of(
    report: Mapping[str, Any] | Iterable[Mapping[str, Any]] | None, file_key: str | None
) -> list[Mapping[str, Any]]:
    if report is None:
        return []
    items = report.get("findings", []) if isinstance(report, Mapping) else report
    chosen = []
    for finding in items:
        file = finding.get("location", {}).get("file")
        if (file == file_key) if file_key is not None else (file != RUN_SCOPE_FILE):
            chosen.append(finding)
    return chosen


def finding_entries(
    ranges: SourceRanges, findings: Iterable[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """The findings that point to lines of the file, with their range, sorted by line."""
    rank = {severity: i for i, severity in enumerate(SEVERITY_ORDER)}
    entries: list[dict[str, Any]] = []
    for finding in findings:
        line_range = ranges.range_of_location(finding.get("location", {}))
        if line_range is None:
            continue
        entry: dict[str, Any] = {
            key: clean_text(str(finding[key])) for key in FINDING_FIELDS if key in finding
        }
        entry["first"], entry["last"] = line_range.first, line_range.last
        iri = finding.get("location", {}).get("iri")
        if isinstance(iri, str) and iri:
            entry["node"] = clean_text(iri)
        entries.append(entry)
    entries.sort(
        key=lambda e: (
            e["first"],
            rank.get(e.get("severity", ""), len(rank)),
            e.get("ruleId", ""),
            e.get("findingId", ""),
        )
    )
    return entries


def build_page_data(
    ranges: SourceRanges,
    findings: Iterable[Mapping[str, Any]],
    nodes: Mapping[str, LineRange],
    options: SourceOptions,
    graph: KnowledgeGraph | None = None,
) -> dict[str, Any]:
    """The page data (everything but the text)."""
    text = ranges.text
    return {
        "meta": {
            "title": clean_text(options.title),
            "encoding": text.encoding or "",
            "problem": clean_text(text.problem or ""),
            "lineCount": text.line_count,
            "parsed": ranges.parsed,
            "exact": ranges.exact,
            "reportHref": options.report_href,
            "viewHref": options.view_href,
            "drawingHref": options.drawing_href,
            "graphHref": options.graph_href,
            "pages": _pages(options),
        },
        "severityColours": dict(SEVERITY_COLOURS),
        "nodes": _compact_nodes(nodes),
        "titles": node_titles(graph, sorted(nodes)),
        "findings": finding_entries(ranges, findings),
    }


def _notice(ranges: SourceRanges) -> tuple[str, str]:
    text = ranges.text
    if text.problem is not None:
        return text.problem, "problem"
    if not ranges.parsed:
        return (
            "The file could not be parsed as XML: its text is shown, but elements cannot be "
            "found by #node=, only lines by #line=.",
            "empty",
        )
    if not ranges.exact:
        return (
            "The element ranges could not be worked out exactly: an element is shown on the one "
            "line the XML parser reports for it.",
            "empty",
        )
    return "", "empty"


def render_source_page(
    ranges: SourceRanges,
    report: Mapping[str, Any] | Iterable[Mapping[str, Any]] | None = None,
    options: SourceOptions | None = None,
    *,
    graph: KnowledgeGraph | None = None,
) -> str:
    """The complete ``source.html`` text."""
    opts = options if options is not None else SourceOptions()
    nodes = node_ranges(ranges, graph)
    data = build_page_data(ranges, _findings_of(report, opts.file_key), nodes, opts, graph)
    notice, notice_class = _notice(ranges)
    values = {
        "TITLE": _html(f"XML source: {opts.title}"),
        "HEADING": _html(opts.title),
        "LINKS": links_html(_pages(opts), current="source"),
        "STYLE": _asset("source.css"),
        "NOTICE": _html(notice),
        "NOTICE_HIDDEN": "" if notice else " hidden",
        "NOTICE_CLASS": notice_class,
        "DATA": embed_json(data),
        "TEXT": embed_text(ranges.text.joined()),
        "SCRIPT": navigation_script() + _asset("source.js"),
    }
    return _MARKER.sub(lambda match: values[match.group(1)], _asset("source.html"))


def write_source_page(
    out_dir: Path,
    file: Path,
    ranges: SourceRanges | None = None,
    findings: Mapping[str, Any] | Iterable[Mapping[str, Any]] | None = None,
    options: SourceOptions | None = None,
    *,
    graph: KnowledgeGraph | None = None,
    relative_name: str = SOURCE_FILE,
) -> Path:
    """Write ``source.html`` below ``out_dir`` with the safe writer and return its path.

    ``file`` is the input file; it is read only when ``ranges`` is ``None`` (pass the ranges of
    :func:`~dexpi_kg.source.ranges.read_source` to read it once for this page and the panel
    excerpts). ``findings`` is the findings report object (a mapping with ``findings``) or a list
    of finding objects of the report. ``graph`` is the knowledge graph of the same file, for the
    ``#node=`` mapping (``None`` gives a page that opens at ``#line=`` only). A file that cannot
    be read gives the page with a message, never an exception.
    """
    source = ranges if ranges is not None else read_source(file)
    page = render_source_page(source, findings, options, graph=graph)
    return safe_write_text(out_dir, relative_name, page)


# ----------------------------------------------------------------------------------- excerpts


@dataclass(frozen=True, slots=True)
class Excerpt:
    """The lines of an element with some context, for the ``view.html`` panel.

    ``element`` is the element's range; ``lines`` are ``(line number, text)`` pairs in order;
    ``gap`` is the range of the element's lines left out between them (a long element shows its
    first lines and its last line), or ``None``. A text longer than the width is cut and ends in
    an ellipsis; ``cut`` counts those lines.
    """

    element: LineRange
    lines: tuple[tuple[int, str], ...]
    gap: LineRange | None = None
    cut: int = 0

    def to_json(self) -> dict[str, Any]:
        """``{"first", "last", "lines": [[number, text], …], "gap": [first, last] or null}``."""
        return {
            "first": self.element.first,
            "last": self.element.last,
            "lines": [[number, clean_text(text)] for number, text in self.lines],
            "gap": None if self.gap is None else self.gap.to_json(),
        }


def excerpt(
    ranges: SourceRanges,
    node: LineRange | str,
    context: int = 3,
    *,
    limit: int = EXCERPT_LIMIT,
    width: int = EXCERPT_WIDTH,
) -> Excerpt | None:
    """The lines of an element and ``context`` lines around it, from the text already read.

    ``node`` is a line range (for example from :func:`node_ranges`), a canonical XPath (it starts
    with ``/``) or an element ``ID``. An element longer than ``limit`` lines shows its first
    ``limit`` lines, a gap, and its last line. Returns ``None`` when the element has no range.
    """
    if isinstance(node, LineRange):
        element: LineRange | None = node
    elif node.startswith("/"):
        element = ranges.range_of_xpath(node)
    else:
        element = ranges.range_of_id(node)
    count = ranges.text.line_count
    if element is None or element.last > count:
        return None
    context = max(0, context)
    limit = max(1, limit)
    start = max(1, element.first - context)
    stop = min(count, element.last + context)
    numbers: list[int]
    gap: LineRange | None = None
    if element.last - element.first + 1 > limit + 1:
        head_end = element.first + limit - 1
        gap = LineRange(head_end + 1, element.last - 1)
        numbers = [*range(start, head_end + 1), *range(element.last, stop + 1)]
    else:
        numbers = list(range(start, stop + 1))
    lines: list[tuple[int, str]] = []
    cut = 0
    for number in numbers:
        text = ranges.text.lines[number - 1]
        if len(text) > width:
            text = text[:width] + "…"
            cut += 1
        lines.append((number, text))
    return Excerpt(element, tuple(lines), gap, cut)


# ------------------------------------------------------------------------- the view.html panel


def _runs(numbers: Iterable[int]) -> list[int]:
    """Consecutive line numbers as flat ``[first, last, first, last, …]`` runs."""
    flat: list[int] = []
    for number in numbers:
        if flat and flat[-1] == number - 1:
            flat[-1] = number
        else:
            flat.extend((number, number))
    return flat


def panel_data(
    ranges: SourceRanges,
    graph: KnowledgeGraph | None,
    report: Mapping[str, Any] | Iterable[Mapping[str, Any]] | None,
    *,
    file_key: str | None = None,
    context: int = 3,
) -> dict[str, Any]:
    """The data of the XML panel of ``view.html``.

    ``nodes`` holds the line range of every knowledge graph node of the file (compact, as in
    ``source.html``), and of every other identifier a finding of the file points to (an edge, for
    example) by the finding's location. ``excerpts`` holds, only for the identifiers with findings,
    ``[index into nodes.keys, first, last, first, last, …]``: the runs of lines the panel shows
    (the element and ``context`` lines around it; a long element its first lines and its last
    line). ``lines`` holds each of those lines once, as ``[[numbers…], [texts…]]``, with long
    lines cut as :func:`excerpt` cuts them. Other identifiers get their range only, and the panel
    links to ``source.html``; that keeps the page small for files with many elements.
    """
    nodes = dict(node_ranges(ranges, graph))
    chosen = _findings_of(report, file_key)
    with_findings: set[str] = set()
    for finding in chosen:
        iri = finding.get("location", {}).get("iri")
        if not isinstance(iri, str) or not iri:
            continue
        if iri not in nodes:
            found = ranges.range_of_location(finding.get("location", {}))
            if found is None:
                continue
            nodes[iri] = found
        with_findings.add(iri)
    compact = _compact_nodes(nodes)
    index = {name: i for i, name in enumerate(sorted(nodes))}
    excerpts: list[list[int]] = []
    lines: dict[int, str] = {}
    for iri in sorted(with_findings):
        shown = excerpt(ranges, nodes[iri], context)
        if shown is None:
            continue
        for number, text in shown.lines:
            lines[number] = text
        excerpts.append([index[iri], *_runs(number for number, _ in shown.lines)])
    numbers = sorted(lines)
    return {
        "nodes": compact,
        "excerpts": excerpts,
        "lines": [numbers, [clean_text(lines[n]) for n in numbers]],
        "lineCount": ranges.text.line_count,
        "problem": clean_text(ranges.text.problem or ""),
    }
