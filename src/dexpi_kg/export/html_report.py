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
from dexpi_kg.viz.navigation import links_html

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
.views { display: inline-flex; flex-wrap: wrap; gap: 0.1rem 0.7rem; margin-left: 0.4rem; }
tr.marked td { background: #fff3c4; }
#focus-line { padding: 0.3rem 0.6rem; background: #eef5fb; border-left: 4px solid #0072b2; }
#focus-line[hidden] { display: none; }
details.cause { border: 1px solid #999999; margin: 0.4rem 0; padding: 0.3rem 0.6rem; }
details.cause > summary { cursor: pointer; }
.badge { display: inline-block; padding: 0 0.4rem; border-radius: 0.6rem; font-size: 0.85em; }
.badge-defect { background: #b00020; color: #ffffff; }
.badge-expected { background: #2e7d32; color: #ffffff; }
.badge-unclassified { background: #dddddd; color: #1b1b1b; }
.cause-count { font-weight: bold; margin-right: 0.3rem; }
ul.members { margin: 0.3rem 0; }
"""

_SCRIPT = """
// #node=<identifier> shows only the findings of that element; #finding=<finding identifier>
// marks one finding and scrolls to it. Texts are written with textContent.
var nodeFilter = null;
function hashValues() {
  var values = {};
  window.location.hash.replace(/^#/, '').split('&').forEach(function (part) {
    var at = part.indexOf('=');
    if (at <= 0) { return; }
    try {
      values[part.slice(0, at)] = decodeURIComponent(part.slice(at + 1));
    } catch (e) { /* ignored */ }
  });
  return values;
}
function findingRows() {
  return Array.prototype.slice.call(document.querySelectorAll('tr.finding'));
}
function causeBlocks() {
  return Array.prototype.slice.call(document.querySelectorAll('details.cause'));
}
function applyFilters() {
  var wanted = {};
  document.querySelectorAll('select[data-filter]').forEach(function (select) {
    wanted[select.getAttribute('data-filter')] = select.value;
  });
  findingRows().forEach(function (row) {
    var show = nodeFilter === null || row.getAttribute('data-node') === nodeFilter;
    for (var key in wanted) {
      if (wanted[key] !== '' && row.getAttribute('data-' + key) !== wanted[key]) { show = false; }
    }
    row.hidden = !show;
  });
}
function showAll() {
  try {
    var address = window.location.pathname + window.location.search;
    window.history.pushState(null, document.title, address);
  } catch (e) {
    window.location.hash = '';
  }
  fromHash();
}
function fromHash() {
  var values = hashValues();
  var line = document.getElementById('focus-line');
  var rows = findingRows();
  var target = null;
  nodeFilter = null;
  rows.forEach(function (row) { row.classList.remove('marked'); });
  if (line) { line.textContent = ''; line.hidden = true; }
  if (values.cause !== undefined) {
    causeBlocks().forEach(function (block) {
      if (!target && block.getAttribute('data-cause') === values.cause) { target = block; }
    });
    if (target) { target.open = true; }
  } else if (values.finding !== undefined) {
    rows.forEach(function (row) {
      if (!target && row.getAttribute('data-finding') === values.finding) { target = row; }
    });
    if (target && line) {
      target.classList.add('marked');
      var of = target.getAttribute('data-title');
      line.textContent = 'Marked: finding ' + values.finding + ' (' +
        target.getAttribute('data-rule') + ')' + (of ? ' of ' + of : '') + '.';
      line.hidden = false;
    }
  } else if (values.node !== undefined && values.node !== '') {
    nodeFilter = values.node;
    var own = rows.filter(function (row) { return row.getAttribute('data-node') === nodeFilter; });
    target = own[0] || null;
    var title = (target && target.getAttribute('data-title')) || nodeFilter;
    if (line) {
      line.appendChild(document.createTextNode(own.length
        ? 'Showing the ' + own.length + (own.length === 1 ? ' finding' : ' findings') +
          ' of ' + title + '; '
        : 'No findings of ' + title + '; '));
      var all = document.createElement('a');
      all.setAttribute('href', '#');
      all.id = 'show-all';
      all.textContent = 'show all';
      all.addEventListener('click', function (event) { event.preventDefault(); showAll(); });
      line.appendChild(all);
      line.appendChild(document.createTextNode('.'));
      line.hidden = false;
    }
  }
  applyFilters();
  if (target) { target.scrollIntoView({ block: 'center' }); }
  else if (nodeFilter !== null && line) { line.scrollIntoView({ block: 'center' }); }
}
document.querySelectorAll('select[data-filter]').forEach(function (select) {
  select.addEventListener('change', applyFilters);
});
window.addEventListener('hashchange', fromHash);
fromHash();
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


def _view_links(
    finding: Mapping[str, Any],
    graph_pages: Mapping[str, str] | None,
    drawing_pages: Mapping[str, tuple[str, str]] | None = None,
    source_links: Mapping[str, tuple[str, int, int]] | None = None,
    source_pages: Mapping[str, str] | None = None,
) -> str:
    """The links of a finding to the same finding and element in every view.

    The set, the order, the words and the fragments come from :mod:`dexpi_kg.viz.navigation`
    (Report, Graph, Drawing, Side by side, XML). ``graph_pages`` maps the file of a finding
    (``location.file``) to the relative address of the graph page that shows it (requirement
    FR-REP-007); ``drawing_pages`` maps it to the addresses of its drawing page and its
    side-by-side page; ``source_pages`` to its XML source page. ``source_links`` maps a finding
    identifier to the XML source page of its file and the finding's first and last line, which
    the XML link then also carries (``&line=<first>-<last>``). The graph, drawing and side-by-side
    links open on the finding's element (``#node=``) and are offered only when it has one; the
    report link (``#finding=``) marks the finding on this page. A view that is not written is not
    offered.
    """
    location = finding["location"]
    file = location.get("file")
    iri = location.get("iri") if isinstance(location.get("iri"), str) else None
    pages: dict[str, str | None] = {"report": "report.html"}
    pages["graph"] = None if graph_pages is None else graph_pages.get(file)
    pair = None if drawing_pages is None else drawing_pages.get(file)
    if pair is not None:
        pages["drawing"], pages["view"] = pair
    # without lines the XML view can open only on the finding's element
    pages["source"] = None if source_pages is None or iri is None else source_pages.get(file)
    extra: dict[str, str] = {}
    entry = None if source_links is None else source_links.get(finding["findingId"])
    if entry is not None:
        page, first, last = entry
        pages["source"] = page
        extra["source"] = "&line=" + (f"{first}" if first == last else f"{first}-{last}")
    encoded = {key: quote(page, safe="/.") for key, page in pages.items() if page}
    if set(encoded) == {"report"}:
        return ""  # no other view is written: a link to this page alone is left out
    return " " + links_html(encoded, iri, finding["findingId"], extra=extra)


def _finding_row(
    finding: Mapping[str, Any],
    graph_pages: Mapping[str, str] | None = None,
    drawing_pages: Mapping[str, tuple[str, str]] | None = None,
    source_links: Mapping[str, tuple[str, int, int]] | None = None,
    source_pages: Mapping[str, str] | None = None,
    element_titles: Mapping[str, str] | None = None,
) -> str:
    kind = finding.get("kind", "")
    location = finding["location"]
    iri = location.get("iri") if isinstance(location.get("iri"), str) else ""
    title = (element_titles or {}).get(iri) or str(location.get("elementId") or iri)
    sources = ", ".join(finding["sources"])
    detail = (
        f"<div><strong>Rationale.</strong> {_e(finding['rationale'])}</div>"
        f"<div><strong>Fix hint.</strong> {_e(finding['fixHint'])}</div>"
        f"<div class='muted'>Sources: {_e(sources) if sources else 'none'}</div>"
    )
    evidence = _evidence_text(finding["evidence"])
    if evidence:
        detail += f"<div class='muted'>Evidence: {_e(evidence)}</div>"
    if "causeId" in finding:
        detail += (
            f"<div class='muted'>Cause: <code class='cause-ref'>{_e(finding['causeId'])}</code>"
            "</div>"
        )
    return (
        f"<tr class='finding severity-{_e(finding['severity'])}' "
        f"data-severity='{_e(finding['severity'])}' data-category='{_e(finding['category'])}' "
        f"data-kind='{_e(kind)}' data-finding='{_e(finding['findingId'])}' "
        f"data-rule='{_e(finding['ruleId'])}' data-node='{_e(iri)}' data-title='{_e(title)}'>"
        f"<td>{_e(finding['severity'])}</td><td>{_e(finding['category'])}</td><td>{_e(kind)}</td>"
        f"<td><code>{_e(finding['ruleId'])}</code></td>"
        f"<td><code>{_e(_location_text(finding['location']))}</code>"
        f"{_view_links(finding, graph_pages, drawing_pages, source_links, source_pages)}</td>"
        f"<td>{_e(finding['message'])}{detail}</td>"
        f"<td><code>{_e(finding['findingId'])}</code></td></tr>"
    )


_CLASSIFICATION_WORDS = {
    "defect": "defect",
    "expected": "expected",
    "unclassified": "unclassified",
}


def _cause_block(
    cause: Mapping[str, Any],
    findings: Mapping[str, Mapping[str, Any]],
    graph_pages: Mapping[str, str] | None,
    drawing_pages: Mapping[str, tuple[str, str]] | None,
    source_links: Mapping[str, tuple[str, int, int]] | None,
    source_pages: Mapping[str, str] | None,
) -> str:
    """One cause: count, classification badge and explanation; its findings when expanded."""
    classification = str(cause["classification"])
    detail = []
    if "reason" in cause:
        by = {"knownCauses": "the known-causes file", "recogniser": "a built-in recogniser"}.get(
            str(cause.get("classifiedBy", "")), ""
        )
        where = f" (classified by {by})" if by else ""
        detail.append(f"<div><strong>Reason{_e(where)}.</strong> {_e(cause['reason'])}</div>")
    if "source" in cause:
        detail.append(f"<div class='muted'>Source: {_e(cause['source'])}</div>")
    detail.append(
        f"<div class='muted'>Cause identifier <code>{_e(cause['causeId'])}</code>; "
        f"files: {_e(', '.join(cause['files']))}.</div>"
    )
    members = []
    for finding_id in cause["findingIds"]:
        finding = findings[finding_id]
        links = _view_links(finding, graph_pages, drawing_pages, source_links, source_pages)
        members.append(
            f"<li class='member' data-finding='{_e(finding_id)}'>"
            f"<code>{_e(_location_text(finding['location']))}</code>{links} "
            f"{_e(finding['message'])}</li>"
        )
    return (
        f"<details class='cause classification-{_e(classification)}' "
        f"data-cause='{_e(cause['causeId'])}' data-classification='{_e(classification)}' "
        f"data-rule='{_e(cause['ruleId'])}' data-count='{_e(cause['count'])}'>"
        f"<summary><span class='cause-count'>{_e(cause['count'])}</span>"
        f"<span class='badge badge-{_e(classification)}'>"
        f"{_e(_CLASSIFICATION_WORDS.get(classification, classification))}</span> "
        f"{_e(cause['explanation'])}</summary>"
        + "".join(detail)
        + f"<ul class='members'>{''.join(members)}</ul></details>"
    )


def _causes_html(
    report: Mapping[str, Any],
    graph_pages: Mapping[str, str] | None,
    drawing_pages: Mapping[str, tuple[str, str]] | None,
    source_links: Mapping[str, tuple[str, int, int]] | None,
    source_pages: Mapping[str, str] | None,
) -> str:
    """The Causes view: every cause, in the report's order, before the flat list of findings."""
    causes = report.get("causes", [])
    if not causes:
        return "<p>No causes: there are no findings.</p>"
    counts = dict.fromkeys(_CLASSIFICATION_WORDS, 0)
    for cause in causes:
        counts[cause["classification"]] = counts.get(cause["classification"], 0) + 1
    findings = {f["findingId"]: f for f in report["findings"]}
    intro = (
        f"<p id='causes-summary'>{len(causes)} {'cause' if len(causes) == 1 else 'causes'} "
        f"for {len(report['findings'])} findings: {counts['defect']} defect, "
        f"{counts['unclassified']} unclassified, {counts['expected']} expected. A cause groups "
        "the findings of one rule with the same pattern from the same exporting tool; it "
        "explains and ranks them and hides none (every finding is also in the list below).</p>"
    )
    return intro + "".join(
        _cause_block(cause, findings, graph_pages, drawing_pages, source_links, source_pages)
        for cause in causes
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


def _own_rules_html(report: Mapping[str, Any]) -> str:
    """Which rule file of the user took part in the run (decision record 0014), if any."""
    own = report.get("configuration", {}).get("rules", {}).get("ownRules")
    if not own:
        return ""
    changed = ", ".join(own["builtIn"])
    return (
        "\n<h2 id='own-rules'>Own rules</h2>"
        f"<p>This run also used the rule file <b>{_e(own['file'])}</b> ({_e(own['name'])}) with "
        f"{len(own['rules'])} own rule(s). Their findings have the category <b>own</b>: they "
        "say what the author of that file wants, not what DEXPI requires.</p>"
        + (f"<p>The file also changes these built-in rules: {_e(changed)}.</p>" if changed else "")
        + f"<p class='muted'>Fingerprint of the file (SHA-256) "
        f"<code>{_e(own['sha256'])}</code>.</p>"
    )


def render_report(
    report: Mapping[str, Any],
    graph_pages: Mapping[str, str] | None = None,
    drawing_pages: Mapping[str, tuple[str, str]] | None = None,
    source_links: Mapping[str, tuple[str, int, int]] | None = None,
    source_pages: Mapping[str, str] | None = None,
    element_titles: Mapping[str, str] | None = None,
) -> str:
    """The report page for a report object built by ``build_report``.

    ``graph_pages`` maps an input file path (and ``run:`` for findings that belong to no file) to
    the relative address of the graph page that shows its graph; a finding with a node identifier
    then links to that node. Without it the report has no links to the graph. ``drawing_pages``
    maps an input file path to the relative addresses of its drawing page (``drawing.html``) and
    its side-by-side page (``view.html``); a finding of that file with a node identifier then also
    links to "show in drawing" and "show side by side". ``source_links`` maps a finding
    identifier to the XML source page of its file and the finding's first and last line; that
    finding then links to "XML" with those lines. ``source_pages`` maps an input file path to
    its XML source page; a finding of that file with a node identifier but no lines still links
    to "XML" on its element. Every finding offers the same links as the other pages
    (:mod:`dexpi_kg.viz.navigation`). ``element_titles`` maps a node identifier to the
    element's readable title, which the page names when it is opened at ``#node=<identifier>``
    (it then shows only that element's findings) or at ``#finding=<finding identifier>`` (it then
    marks that finding); without a title the element is named by its ``ID`` or identifier.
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
            + "</p><p id='focus-line' role='status' hidden></p><table id='findings'><tr>"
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
            + "".join(
                _finding_row(
                    f, graph_pages, drawing_pages, source_links, source_pages, element_titles
                )
                for f in findings
            )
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
        + _own_rules_html(report)
        + "\n<h2 id='causes'>Causes</h2>\n"
        + _causes_html(report, graph_pages, drawing_pages, source_links, source_pages)
        + f"\n<h2>Files</h2><table id='files'><tr>{files_header}</tr>"
        + _file_rows(report["files"])
        + "</table>\n<h2>Findings</h2>\n"
        + findings_html
        + f"\n<script>{_SCRIPT}</script>\n</body></html>\n"
    )
