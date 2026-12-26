"""The findings report object, JSON Schema, ordering, identifiers and the HTML report."""

from __future__ import annotations

import hashlib
import html
import json
import random
from dataclasses import replace
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import jsonschema
import pytest

from dexpi_kg.api import analyse
from dexpi_kg.config import catalogue_rules
from dexpi_kg.export.findings import (
    FINDINGS_SCHEMA_VERSION,
    add_suppressed,
    base_finding_id,
    build_report,
    ordered_findings,
    per_file_rules,
)
from dexpi_kg.export.html_report import render_report
from dexpi_kg.export.jsonio import canonical_json
from dexpi_kg.model.findings import Finding, FindingLocation

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "tests" / "fixtures"
SCHEMA_PATH = ROOT / "src" / "dexpi_kg" / "schemas" / "findings.schema.json"
#: Hash of the schema file at version 1.2.0. If this fails, the output shape changed: bump the
#: schema version (FR-REP-002) and then update both constants.
SCHEMA_SNAPSHOT = ("1.3.0", "d9666824194b8eda3d7eae77bf6b07574f8f5ce58cb2f51680eef86d2a01ba64")


def make(
    rule: str = "parse",
    file: str = "a.xml",
    severity: str = "critical",
    line: int | None = None,
    xpath: str | None = None,
    element_id: str | None = None,
    iri: str | None = None,
    message: str = "m",
) -> Finding:
    return Finding.reserved(
        rule,
        title="t",
        message=message,
        severity=severity,  # type: ignore[arg-type]
        location=FindingLocation(file=file, line=line, xpath=xpath, element_id=element_id, iri=iri),
        rationale="r",
        fix_hint="f",
    )


def validator() -> jsonschema.Draft202012Validator:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema)


def report_for(path: Path) -> dict[str, object]:
    return dict(analyse(path).report)


def test_schema_snapshot_and_version() -> None:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    assert "Version " + FINDINGS_SCHEMA_VERSION in schema["description"]
    digest = hashlib.sha256(
        json.dumps(schema, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    expected_version, expected_digest = SCHEMA_SNAPSHOT
    assert expected_version == FINDINGS_SCHEMA_VERSION
    if expected_digest:
        assert digest == expected_digest, "schema changed: bump the version and the snapshot"


@pytest.mark.parametrize("name", ["broken", "public", "synthetic"])
def test_reports_validate_against_the_schema(name: str) -> None:
    report = report_for(FIXTURES / name)
    validator().validate(report)
    assert report["schemaVersion"] == FINDINGS_SCHEMA_VERSION


def test_schema_rejects_bad_reports() -> None:
    report = report_for(FIXTURES / "broken")
    check = validator()
    for mutate in (
        lambda r: r.pop("configHash"),
        lambda r: r.update(extra=1),
        lambda r: r["findings"][0].pop("fixHint"),
        lambda r: r["findings"][0].update(kind="standard"),  # reserved findings have no kind
        lambda r: r["findings"][0].update(severity="huge"),
        lambda r: r["findings"][0]["location"].pop("file"),
        lambda r: r["files"][0].update(readerStatus="great"),
    ):
        broken = json.loads(json.dumps(report))
        mutate(broken)
        assert list(check.iter_errors(broken)), mutate


def test_catalogue_finding_needs_kind_and_sources() -> None:
    check = validator()
    report = report_for(FIXTURES / "broken")
    finding = dict(report["findings"][0])  # type: ignore[index]
    finding.update(category="A", ruleId="DEXPI-CONF-001")
    report["findings"] = [finding]
    assert list(check.iter_errors(report))  # no kind
    finding.update(kind="standard")
    assert list(check.iter_errors(report))  # standard needs sources
    finding.update(sources=["spec13"])
    assert not list(check.iter_errors(report))
    finding.update(kind="heuristic", sources=[])
    assert not list(check.iter_errors(report))


def test_suppressed_findings_use_the_same_object() -> None:
    report = report_for(FIXTURES / "broken")
    finding = dict(report["findings"][0])  # type: ignore[index]
    report["suppressed"] = [{**finding, "suppressed": {"reason": "known deviation"}}]
    validator().validate(report)
    report["suppressed"] = [finding]
    assert list(validator().iter_errors(report))


def test_expected_reserved_findings_on_the_broken_directory() -> None:
    report = report_for(FIXTURES / "broken")
    by_file = {}
    for finding in report["findings"]:  # type: ignore[attr-defined]
        by_file.setdefault(finding["location"]["file"], []).append(finding["ruleId"])
    assert by_file["empty.xml"] == ["parse"]
    assert by_file["not-proteus.xml"] == ["unsupported-version"]
    assert by_file["unknown-schema-version.xml"] == ["unsupported-version"]
    assert "internal-error" not in {r for rules in by_file.values() for r in rules}
    # the category `internal` now holds `layer-skipped` findings (rule engine, one per file)
    internal = {f["ruleId"] for f in report["findings"] if f["category"] == "internal"}  # type: ignore[attr-defined]
    assert internal <= {"layer-skipped"}
    statuses = {f["path"]: f["readerStatus"] for f in report["files"]}  # type: ignore[attr-defined]
    assert statuses["truncated.xml"] == "failed"
    assert statuses["duplicate-ids.xml"] == "ok"
    assert statuses["external-entity.xml"] == "partial"


def test_public_examples_have_only_the_expected_findings() -> None:
    report = report_for(FIXTURES / "public")
    rules = {(f["location"]["file"], f["ruleId"]) for f in report["findings"]}  # type: ignore[attr-defined]
    # The DEXPI 2.0.1 reference file is read by the DEXPI 2.0 reader; the 1.3 examples read cleanly.
    assert not [r for f, r in rules if r in {"unsupported-version", "internal-error"}]
    reference = {r for f, r in rules if f == "dexpi-2.0.1/reference_pid.xml"}
    applies = {r["id"] for r in catalogue_rules() if "2.0" in r["applies_to_versions"]}
    assert reference <= applies  # only the rules of the DEXPI 2.0 audit (rules/README.md)
    reserved = {"unsupported-version", "xsd-unavailable"}
    catalogue_ids = {rule["id"] for rule in catalogue_rules()}
    assert {r for _, r in rules} <= reserved | catalogue_ids  # reserved findings and rule findings
    critical = [f for f in report["findings"] if f["severity"] == "critical"]  # type: ignore[attr-defined]
    assert not [f for f in critical if f["ruleId"] in catalogue_ids]
    assert report["dexpiVersions"] == ["1.3", "2.0"]
    files = report["files"]
    assert len(files) == 36  # type: ignore[arg-type]
    assert [f["path"] for f in files] == sorted(f["path"] for f in files)  # type: ignore[attr-defined]


def test_coverage_in_files_entries() -> None:
    report = report_for(FIXTURES / "public" / "dexpi-1.3")
    by_path = {f["path"]: f for f in report["files"]}  # type: ignore[attr-defined]
    c01 = by_path["C01V04-VER.EX01.xml"]["mappingCoverage"]
    assert c01["graphics"] > 0
    assert c01["outOfScope"] > 0
    assert c01["outOfScopeElements"]["shapeCatalogue"] > 0
    assert c01["unmapped"] == 0
    assert c01["unmappedElements"] == {}


def test_order_does_not_depend_on_input_order() -> None:
    findings = [
        make(file="b.xml", severity="minor", line=3),
        make(file="b.xml", severity="critical", line=9),
        make(file="a.xml", severity="minor", line=1),
        make(file="run:", severity="critical"),
        make(file="a.xml", severity="critical", line=5, xpath="/x[1]"),
        make(file="a.xml", severity="critical", line=5, xpath="/a[1]"),
        make(file="a.xml", severity="critical", line=5, xpath="/a[1]", message="other"),
    ]
    expected = ordered_findings(findings)
    for seed in range(5):
        shuffled = findings[:]
        random.Random(seed).shuffle(shuffled)
        assert ordered_findings(shuffled) == expected
    files = [f.location.file for _, f in expected]
    assert files == ["a.xml"] * 4 + ["b.xml"] * 2 + ["run:"]
    a_findings = [f for _, f in expected if f.location.file == "a.xml"]
    assert [f.severity for f in a_findings] == ["critical"] * 3 + ["minor"]
    assert [f.location.xpath for f in a_findings[:3]] == ["/a[1]", "/a[1]", "/x[1]"]


def test_finding_ids_are_stable_and_ties_get_suffixes() -> None:
    first = make(line=4)
    assert base_finding_id(first) == base_finding_id(make(line=4, message="different"))
    assert base_finding_id(first) != base_finding_id(make(line=5))
    assert base_finding_id(make(line=4)) != base_finding_id(make(element_id="4"))
    assert base_finding_id(make(message="x")) != base_finding_id(make(message="y"))
    assert base_finding_id(make(file="a.xml", line=1)) != base_finding_id(
        make(file="b.xml", line=1)
    )
    # Priority: elementId, xpath, line, iri.
    assert base_finding_id(make(element_id="E", line=1)) == base_finding_id(make(element_id="E"))
    assert base_finding_id(make(xpath="/a", line=1)) == base_finding_id(make(xpath="/a"))
    assert base_finding_id(make(iri="i", line=1)) == base_finding_id(make(line=1))
    assert base_finding_id(make(iri="i")) != base_finding_id(make(iri="j"))
    ids = [i for i, _ in ordered_findings([make(line=4, message="a"), make(line=4, message="b")])]
    assert ids[1] == ids[0] + ".2"
    assert base_finding_id(first).startswith("F-")
    assert len(base_finding_id(first)) == 18
    # Hand-checked value of the documented input.
    text = "\0".join(("parse", "a.xml", "line", "4"))
    assert base_finding_id(first) == "F-" + hashlib.sha256(text.encode()).hexdigest()[:16]


def _catalogue_finding(rule: str, message: str) -> Finding:
    return Finding(
        rule_id=rule,
        rule_version="1.0.0",
        title="t",
        message=message,
        category="E",
        severity="minor",
        location=FindingLocation(file="a.xml"),
        rationale="r",
        fix_hint="f",
        kind="best-practice",
    )


def test_a_per_file_rule_without_location_gets_an_identifier_from_rule_and_file_only() -> None:
    """Amendment of 2026-10-12 to record 0009: emission ``per-file`` (META-FAIR-013)."""
    assert per_file_rules() == {
        rule["id"] for rule in catalogue_rules() if rule["detection"]["emission"] == "per-file"
    }
    assert "META-FAIR-013" in per_file_rules()
    one = _catalogue_finding("META-FAIR-013", "no description")
    two = _catalogue_finding("META-FAIR-013", "no description, no creator or publisher")
    assert base_finding_id(one) == base_finding_id(two)
    text = "\0".join(("META-FAIR-013", "a.xml", "emission", "per-file"))
    assert base_finding_id(one) == "F-" + hashlib.sha256(text.encode()).hexdigest()[:16]
    # Any other rule without location detail keeps the message in its identifier.
    assert "META-FAIR-009" not in per_file_rules()
    assert base_finding_id(_catalogue_finding("META-FAIR-009", "a")) != base_finding_id(
        _catalogue_finding("META-FAIR-009", "b")
    )
    # A location detail still wins over the per-file rule.
    located = replace(one, location=FindingLocation(file="a.xml", line=3))
    assert base_finding_id(located) == base_finding_id(
        replace(two, location=FindingLocation(file="a.xml", line=3))
    )
    assert base_finding_id(located) != base_finding_id(one)


def test_the_schema_description_states_the_per_file_identifier() -> None:
    """Findings schema 1.2.0: the published definition names the per-file case."""
    description = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))["description"]
    assert "'emission' with the value 'per-file'" in description
    assert "detection.emission is 'per-file'" in description


def test_timestamp_and_versions_in_the_report() -> None:
    kwargs: dict[str, Any] = {
        "tool_version": "1",
        "catalogue_version": "2",
        "config_hash": "0" * 64,
        "configuration": {},
        "files": [],
        "findings": [],
    }
    without = build_report(build_timestamp=None, **kwargs)  # type: ignore[arg-type]
    assert "buildTimestamp" not in without
    with_ts = build_report(build_timestamp="2026-01-01T00:00:00Z", **kwargs)  # type: ignore[arg-type]
    assert with_ts["buildTimestamp"] == "2026-01-01T00:00:00Z"
    validator().validate(with_ts)


def test_canonical_json_rules() -> None:
    text = canonical_json({"b": "é", "a": [1, {"d": 1, "c": 2}]})
    assert text.endswith("}\n")
    assert not text.endswith("\n\n")
    assert text.index('"a"') < text.index('"b"')
    assert "é" in text
    assert "\r" not in text
    with pytest.raises(ValueError, match="Out of range"):
        canonical_json({"x": float("nan")})


class _Counter(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.finding_rows = 0
        self.severity: dict[str, int] = {}
        self.total = ""
        self._in_total = False
        self.urls: list[str] = []
        self.scripts = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        classes = (attributes.get("class") or "").split()
        if tag == "tr" and "finding" in classes:
            self.finding_rows += 1
            key = attributes.get("data-severity") or ""
            self.severity[key] = self.severity.get(key, 0) + 1
        if tag == "span" and attributes.get("id") == "total":
            self._in_total = True
        if tag == "script":
            self.scripts += 1
        for name in ("src", "href"):
            if attributes.get(name):
                self.urls.append(attributes[name] or "")
        if tag == "link":
            self.urls.append("link")

    def handle_data(self, data: str) -> None:
        if self._in_total:
            self.total += data
            self._in_total = False


@pytest.mark.parametrize("name", ["broken", "synthetic"])
def test_html_counts_equal_the_json_counts(name: str) -> None:
    report = report_for(FIXTURES / name)
    page = render_report(report)
    parser = _Counter()
    parser.feed(page)
    summary = report["summary"]
    assert parser.finding_rows == summary["total"] == len(report["findings"])  # type: ignore[index, arg-type]
    for severity, count in summary["bySeverity"].items():  # type: ignore[index, attr-defined]
        assert parser.severity.get(severity, 0) == count
    assert int(parser.total) == summary["total"]  # type: ignore[index]
    assert parser.urls == []  # no external resource and no links
    # a message may quote a URI from the file as text; only markup may not load anything
    assert not any(tag in page for tag in ("<link", "<img", "<iframe", "src=", "href="))
    assert parser.scripts == 1


def test_html_escapes_dynamic_text_and_marks_empty_reports() -> None:
    bad = make(message="<script>alert('x')</script> & \"q\"", file="<b>.xml", line=1)
    report = build_report(
        tool_version="1",
        catalogue_version="2",
        build_timestamp=None,
        config_hash="0" * 64,
        configuration={},
        files=[],
        findings=[bad],
    )
    page = render_report(report)
    assert "<script>alert" not in page
    assert "&lt;script&gt;alert" in page
    assert "&lt;b&gt;.xml" in page
    empty = build_report(
        tool_version="1",
        catalogue_version="2",
        build_timestamp="2026-01-01T00:00:00Z",
        config_hash="0" * 64,
        configuration={},
        files=[],
        findings=[],
    )
    assert "No findings." in render_report(empty)
    assert "2026-01-01T00:00:00Z" in render_report(empty)
    assert "Build timestamp" not in page


def _report_with(findings: list[Finding]) -> dict[str, Any]:
    return build_report(
        tool_version="1",
        catalogue_version="2",
        build_timestamp=None,
        config_hash="0" * 64,
        configuration={},
        files=[],
        findings=findings,
    )


def test_html_shows_the_category_names_of_the_catalogue() -> None:
    """The counts table and the filter show the name next to the letter."""
    from dexpi_kg.config.catalogue import load_catalogue
    from dexpi_kg.rules.categories import category_label

    page = render_report(_report_with([_catalogue_finding("META-FAIR-013", "m"), make()]))
    names = load_catalogue()["category_names"]
    for key in ("A", "C", "D", "E", "parse", "internal"):
        assert names[key] in category_label(key)
        assert f"<td>{html.escape(category_label(key))}</td>" in page  # the counts table
        assert f"<option value='{key}'>{html.escape(category_label(key))}</option>" in page
    assert "<td>A: DEXPI conformance (DEXPI-CONF)</td>" in page
    assert "<option value='E'>E: metadata and FAIR (META-FAIR)</option>" in page
    assert "<td>parse: reading the file</td>" in page
    # The rows keep the key, which the filter compares with the option value.
    assert "data-category='E'" in page
    assert "data-category='parse'" in page


def test_html_escapes_the_category_names(monkeypatch: pytest.MonkeyPatch) -> None:
    import dexpi_kg.export.html_report as html_report

    monkeypatch.setattr(html_report, "category_label", lambda key: f"{key} <b>'x'</b> & \"q\"")
    page = render_report(_report_with([make()]))
    assert "<b>'x'</b>" not in page
    assert "parse &lt;b&gt;&#x27;x&#x27;&lt;/b&gt; &amp; &quot;q&quot;" in page
    assert page.count("&lt;b&gt;") == 2 * 6  # the counts table and the filter, six categories


def test_report_and_json_agree_on_a_clean_file_and_have_no_absolute_paths() -> None:
    path = FIXTURES / "synthetic" / "dexpi-1.4" / "complete-plant.xml"
    report = report_for(path)
    text = canonical_json(report) + render_report(report)
    assert str(ROOT) not in text
    assert str(Path.home()) not in text
    assert report["files"][0]["path"] == "complete-plant.xml"  # type: ignore[index]


def test_build_report_lists_and_counts_suppressed_findings() -> None:
    """The report builder itself takes the suppressed findings."""
    from dexpi_kg.rules.suppression import SuppressedFinding

    kept = make(rule="parse", line=9)
    gone = make(rule="layer-skipped", line=3)
    kwargs: dict[str, Any] = {
        "tool_version": "1",
        "catalogue_version": "2",
        "build_timestamp": None,
        "config_hash": "0" * 64,
        "configuration": {},
        "files": [],
        "findings": [kept],
    }
    report = build_report(suppressed=[SuppressedFinding(gone, "owned by DEXPI-CONF-011")], **kwargs)
    assert report["summary"]["suppressed"] == 1
    assert report["summary"]["total"] == 1
    (entry,) = report["suppressed"]
    assert entry["suppressed"] == {"reason": "owned by DEXPI-CONF-011"}
    assert entry["findingId"].startswith("F-")
    validator().validate(report)
    # the post-processing function gives the same report
    other = build_report(**kwargs)
    add_suppressed(other, [SuppressedFinding(gone, "owned by DEXPI-CONF-011")])
    assert other == report
    assert build_report(**kwargs)["suppressed"] == []
