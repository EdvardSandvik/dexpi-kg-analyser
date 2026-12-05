"""The minimal, self-contained HyperText Markup Language report (decision record 0009, section 3).

It is rendered from the same report object as the findings JSON file, so the counts agree by
construction. There is no template engine, no external resource and no network load; all dynamic
text goes through :func:`html.escape`. Fully styled output is a later phase.
"""

from __future__ import annotations

import html
from collections.abc import Mapping, Sequence
from typing import Any
from urllib.parse import quote

from dexpi_kg.rules.categories import category_label

_STYLE = """
body { font-family: sans-serif; margin: 1.5rem; color: #1b1b1b; background: #ffffff; }
table { border-collapse: collapse; margin: 0.5rem 0 1.5rem; }
th, td {
  border: 1px solid #999999; padding: 0.25rem 0.5rem; text-align: left; vertical-align: top;
}
th { background: #eeeeee; }
tr.severity-critical td:first-child { border-left: 6px solid #b00020; }
tr.severity-important td:first-child { border-left: 6px solid #e08a00; }
tr.severity-minor td:first-child { border-left: 6px solid #5a7d9a; }
code { word-break: break-all; }
.muted { color: #555555; }
"""

_SCRIPT = """
function applyFilters() {
  var wanted = {};
  document.querySelectorAll('select[data-filter]').forEach(function (select) {
    wanted[select.getAttribute('data-filter')] = select.value;
  });
  document.querySelectorAll('tr.finding').forEach(function (row) {
    var show = true;
    for (var key in wanted) {
      if (wanted[key] !== '' && row.getAttribute('data-' + key) !== wanted[key]) { show = false; }
    }
    row.hidden = !show;
  });
}
document.querySelectorAll('select[data-filter]').forEach(function (select) {
  select.addEventListener('change', applyFilters);
});
"""


def _e(value: object) -> str:
    return html.escape(str(value), quote=True)


def _cells(values: Sequence[object], tag: str = "td") -> str:
    return "".join(f"<{tag}>{_e(value)}</{tag}>" for value in values)


def _counts_table(
    title: str,
    counts: Mapping[str, int],
    label: str,
    names: Mapping[str, str] | None = None,
) -> str:
    """A counts table; ``names`` gives the text shown for a key (the key itself by default)."""
    shown = names or {}
    rows = "".join(
        f"<tr>{_cells([shown.get(key, key), count])}</tr>" for key, count in counts.items()
    )
    return (
        f"<table class='counts' data-counts='{_e(title)}'><caption>{_e(title)}</caption>"
        f"<tr>{_cells([label, 'Findings'], 'th')}</tr>{rows}</table>"
    )


def _coverage_text(coverage: Mapping[str, Any] | None) -> str:
    if coverage is None:
        return "not available"
    return (
        f"mapped {coverage['mapped']}, graphics {coverage['graphics']}, "
        f"out of scope {coverage['outOfScope']}, unmapped {coverage['unmapped']}"
    )


def _file_rows(files: Sequence[Mapping[str, Any]]) -> str:
    rows = []
    for record in files:
        values = [
            record["path"],
            record["fileFormat"],
            record.get("schemaVersion", ""),
            record.get("dexpiVersion", ""),
            record["readerStatus"],
            record["xsd"],
            record["xsdViolationCount"],
            _coverage_text(record.get("mappingCoverage")),
        ]
        rows.append(f"<tr class='file'>{_cells(values)}</tr>")
        if "versionNote" in record:
            rows.append(
                "<tr class='version-note'><td colspan='8' class='muted'>"
                f"Version note for {_e(record['path'])}: {_e(record['versionNote'])}</td></tr>"
            )
    return "".join(rows)


def _evidence_text(evidence: Mapping[str, Any]) -> str:
    parts = []
    for key in sorted(evidence):
        value = evidence[key]
        text = ", ".join(str(item) for item in value) if isinstance(value, list) else str(value)
        parts.append(f"{key}: {text}")
    return "; ".join(parts)


def _location_text(location: Mapping[str, Any]) -> str:
    text = str(location["file"])
    if "line" in location:
        text += f":{location['line']}"
    if "xpath" in location:
        text += f" {location['xpath']}"
    return text


def _graph_link(finding: Mapping[str, Any], graph_pages: Mapping[str, str] | None) -> str:
    """A link to the finding's node in the graph page, or nothing (requirement FR-REP-007).

    ``graph_pages`` maps the file of a finding (``location.file``) to the relative address of the
    graph page that shows it. The viewer reads the fragment ``#node=<identifier>``.
    """
    location = finding["location"]
    page = None if graph_pages is None else graph_pages.get(location["file"])
    if page is None or "iri" not in location:
        return ""
    target = f"{quote(page, safe='/.')}#node={quote(location['iri'], safe='')}"
    return f" <a class='node-link' href='{_e(target)}'>show in graph</a>"


def _finding_row(finding: Mapping[str, Any], graph_pages: Mapping[str, str] | None = None) -> str:
    kind = finding.get("kind", "")
    sources = ", ".join(finding["sources"])
    detail = (
        f"<div><strong>Rationale.</strong> {_e(finding['rationale'])}</div>"
        f"<div><strong>Fix hint.</strong> {_e(finding['fixHint'])}</div>"
        f"<div class='muted'>Sources: {_e(sources) if sources else 'none'}</div>"
    )
    evidence = _evidence_text(finding["evidence"])
    if evidence:
        detail += f"<div class='muted'>Evidence: {_e(evidence)}</div>"
    return (
        f"<tr class='finding severity-{_e(finding['severity'])}' "
        f"data-severity='{_e(finding['severity'])}' data-category='{_e(finding['category'])}' "
        f"data-kind='{_e(kind)}'>"
        f"<td>{_e(finding['severity'])}</td><td>{_e(finding['category'])}</td><td>{_e(kind)}</td>"
        f"<td><code>{_e(finding['ruleId'])}</code></td>"
        f"<td><code>{_e(_location_text(finding['location']))}</code>"
        f"{_graph_link(finding, graph_pages)}</td>"
        f"<td>{_e(finding['message'])}{detail}</td>"
        f"<td><code>{_e(finding['findingId'])}</code></td></tr>"
    )


def _filter(
    name: str, label: str, options: Sequence[str], names: Mapping[str, str] | None = None
) -> str:
    """A filter menu; the value of an option is the key, the text is ``names[key]`` or the key."""
    shown = names or {}
    items = "".join(f"<option value='{_e(o)}'>{_e(shown.get(o, o))}</option>" for o in options)
    return (
        f"<label>{_e(label)} <select data-filter='{_e(name)}'>"
        f"<option value=''>all</option>{items}</select></label> "
    )


def render_report(report: Mapping[str, Any], graph_pages: Mapping[str, str] | None = None) -> str:
    """The report page for a report object built by ``build_report``.

    ``graph_pages`` maps an input file path (and ``run:`` for findings that belong to no file) to
    the relative address of the graph page that shows its graph; a finding with a node identifier
    then links to that node. Without it the report has no links to the graph.
    """
    summary = report["summary"]
    tool = report["tool"]
    # The category names come from the rule catalogue, the source docs/rules/ uses.
    categories = {key: category_label(key) for key in summary["byCategory"]}
    header = [
        f"<p>Tool {_e(tool['name'])} {_e(tool['version'])}; rule catalogue "
        f"{_e(tool['catalogueVersion'])}; findings schema {_e(report['schemaVersion'])}.</p>",
        f"<p>DEXPI versions found: {_e(', '.join(report['dexpiVersions']) or 'none')}.</p>",
        f"<p class='muted'>Configuration hash <code>{_e(report['configHash'])}</code>.</p>",
    ]
    if "buildTimestamp" in report:
        header.insert(1, f"<p>Build timestamp: {_e(report['buildTimestamp'])}.</p>")
    findings = report["findings"]
    if findings:
        findings_html = (
            "<p>"
            + _filter("severity", "Severity", list(summary["bySeverity"]))
            + _filter("category", "Category", list(summary["byCategory"]), categories)
            + _filter("kind", "Kind", list(summary["byKind"]))
            + "</p><table id='findings'><tr>"
            + _cells(
                [
                    "Severity",
                    "Category",
                    "Kind",
                    "Rule",
                    "Location",
                    "Message",
                    "Finding identifier",
                ],
                "th",
            )
            + "</tr>"
            + "".join(_finding_row(f, graph_pages) for f in findings)
            + "</table>"
        )
    else:
        findings_html = "<p>No findings.</p>"
    files_header = _cells(
        [
            "File",
            "Format",
            "Schema version",
            "DEXPI version",
            "Reader status",
            "Schema validation",
            "Schema violations",
            "Mapping coverage (elements)",
        ],
        "th",
    )
    return (
        "<!DOCTYPE html>\n<html lang='en'><head><meta charset='utf-8'>"
        "<title>DEXPI knowledge graph analysis report</title>"
        f"<style>{_STYLE}</style></head><body>\n"
        "<h1>DEXPI knowledge graph analysis report</h1>\n"
        + "\n".join(header)
        + f"\n<h2>Summary</h2><p>Total findings: <span id='total'>{summary['total']}</span>.</p>\n"
        + _counts_table("By severity", summary["bySeverity"], "Severity")
        + _counts_table("By category", summary["byCategory"], "Category", categories)
        + _counts_table("By kind", summary["byKind"], "Kind")
        + f"\n<h2>Files</h2><table id='files'><tr>{files_header}</tr>"
        + _file_rows(report["files"])
        + "</table>\n<h2>Findings</h2>\n"
        + findings_html
        + f"\n<script>{_SCRIPT}</script>\n</body></html>\n"
    )
