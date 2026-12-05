"""Suppression of duplicate findings, known deviations, and the omitted-violations marker."""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import jsonschema
import pytest
from rules_support import (
    ROOT,
    FixtureFile,
    fixture_files,
    report_for_findings,
    skip_if_xsd_missing,
)

from dexpi_kg.config import Configuration, RuleOverride, RulesConfig, catalogue_rules
from dexpi_kg.export.findings import add_suppressed
from dexpi_kg.model.findings import Finding, FindingLocation
from dexpi_kg.model.read_result import XsdResult, XsdViolation
from dexpi_kg.rules import (
    Location,
    RuleContext,
    RuleSet,
    Violation,
    XsdLayer,
    apply_overlaps,
    default_rule_set,
    run_rule_engine,
    run_rules,
)
from dexpi_kg.rules.implementations.conformance import xml_schema_validity
from dexpi_kg.rules.mapping import violation_to_finding
from dexpi_kg.rules.registry import FunctionRule

SCHEMA = json.loads(
    (ROOT / "src" / "dexpi_kg" / "schemas" / "findings.schema.json").read_text(encoding="utf-8")
)
CATALOGUE = {rule["id"]: rule for rule in catalogue_rules()}


def finding(
    rule_id: str,
    *,
    file: str = "a.xml",
    line: int | None = None,
    message: str = "m",
    **evidence: Any,
) -> Finding:
    rule = CATALOGUE[rule_id]
    return violation_to_finding(
        rule,
        Violation(message=message, evidence=evidence),
        severity=rule["severity"],
        severity_overridden=False,
        location=FindingLocation(file=file, line=line),
    )


# ------------------------------------------------------------------------------ suppression


def test_a_schema_finding_at_a_duplicate_line_that_names_the_id_is_suppressed() -> None:
    owner = finding("DEXPI-CONF-011", line=7, id="V-1", lines=(7, 12), occurrences=2)
    duplicate = finding("DEXPI-CONF-001", line=12, message="Duplicate key-sequence ['V-1']")
    other = finding("DEXPI-CONF-001", line=12, message="Element 'X': not expected")
    unrelated = finding("DEXPI-CONF-001", line=40, message="Duplicate key-sequence ['V-1']")
    kept, suppressed = apply_overlaps([owner, duplicate, other, unrelated])
    assert [s.finding for s in suppressed] == [duplicate]
    assert "DEXPI-CONF-011" in suppressed[0].reason
    assert other in kept
    assert unrelated in kept
    (new_owner,) = (f for f in kept if f.rule_id == "DEXPI-CONF-011")
    assert new_owner.evidence["xsdLine"] == 12  # the engine adds the validator's line


def test_only_the_same_file_counts_and_without_the_owner_nothing_is_suppressed() -> None:
    owner = finding("DEXPI-CONF-011", line=7, id="V-1", lines=(7, 12))
    elsewhere = finding("DEXPI-CONF-001", file="b.xml", line=12, message="['V-1']")
    here = finding("DEXPI-CONF-001", line=12, message="['V-1']")
    kept, suppressed = apply_overlaps([owner, elsewhere, here])
    assert [s.finding for s in suppressed] == [here]
    assert elsewhere in kept
    kept, suppressed = apply_overlaps([elsewhere, here])
    assert suppressed == []
    assert kept == [elsewhere, here]


def xsd_rule(lines: tuple[int, ...]) -> FunctionRule:
    def check(ctx: RuleContext) -> Iterator[Violation]:
        for line in lines:
            yield Violation(
                message=f"Duplicate key-sequence ['V-1'] at {line}", location=Location(line=line)
            )

    return FunctionRule("DEXPI-CONF-001", check)


def owner_rule(*, fail: bool = False) -> FunctionRule:
    def check(ctx: RuleContext) -> Iterator[Violation]:
        if fail:
            raise RuntimeError("boom")
        yield Violation(
            message="duplicate", location=Location(line=3), evidence={"id": "V-1", "lines": [3, 5]}
        )

    return FunctionRule("DEXPI-CONF-011", check)


def two_rule_set(*rules: FunctionRule) -> RuleSet:
    base = default_rule_set()
    registry = base.registry
    for rule in rules:
        registry = registry.replacing(rule)
    return replace(base, registry=registry, pending=base.pending - {r.rule_id for r in rules})


def only(*rule_ids: str, disabled: tuple[str, ...] = ()) -> Configuration:
    overrides = {
        rule["id"]: RuleOverride(enabled=rule["id"] in rule_ids and rule["id"] not in disabled)
        for rule in catalogue_rules()
    }
    return Configuration(rules=RulesConfig(overrides=overrides))


@pytest.fixture
def xsd_files() -> list[FixtureFile]:
    skip_if_xsd_missing(CATALOGUE["DEXPI-CONF-001"])
    return fixture_files("DEXPI-CONF-010/negative.xml")


def test_the_engine_suppresses_counts_and_lists_the_duplicate(xsd_files: list[FixtureFile]) -> None:
    rule_set = two_rule_set(xsd_rule((3, 5, 9)), owner_rule())
    outcome = run_rule_engine(
        xsd_files, only("DEXPI-CONF-001", "DEXPI-CONF-011"), rule_set=rule_set
    )
    assert [f.location.line for f in outcome.findings if f.rule_id == "DEXPI-CONF-001"] == [9]
    assert sorted(s.finding.location.line for s in outcome.suppressed) == [3, 5]
    report = report_for_findings(outcome.findings, xsd_files, suppressed=outcome.suppressed)
    jsonschema.Draft202012Validator(SCHEMA).validate(report)
    assert report["summary"]["suppressed"] == 2
    assert report["summary"]["total"] == len(report["findings"]) == len(outcome.findings)
    assert [e["findingId"].startswith("F-") for e in report["suppressed"]] == [True, True]
    assert all(e["suppressed"]["reason"] for e in report["suppressed"])
    assert run_rules(xsd_files, only("DEXPI-CONF-001", "DEXPI-CONF-011"), rule_set=rule_set) == (
        outcome.findings
    )


@pytest.mark.parametrize("variant", ["disabled", "failing"])
def test_without_a_working_owner_the_schema_finding_stays(
    xsd_files: list[FixtureFile], variant: str
) -> None:
    rule_set = two_rule_set(xsd_rule((3, 5)), owner_rule(fail=variant == "failing"))
    config = only(
        "DEXPI-CONF-001",
        "DEXPI-CONF-011",
        disabled=("DEXPI-CONF-011",) if variant == "disabled" else (),
    )
    outcome = run_rule_engine(xsd_files, config, rule_set=rule_set)
    assert [f.location.line for f in outcome.findings if f.rule_id == "DEXPI-CONF-001"] == [3, 5]
    assert outcome.suppressed == ()


def test_an_undeclared_domain_or_range_gives_one_finding_not_two() -> None:
    """KG-STRUCT-004 owns the defect that KG-STRUCT-002 repeats."""
    files = fixture_files("KG-STRUCT-004/positive.yaml")
    both = only("KG-STRUCT-002", "KG-STRUCT-004")
    outcome = run_rule_engine(files, both)
    by_rule = {
        rule_id: [f.message for f in outcome.findings if f.rule_id == rule_id]
        for rule_id in ("KG-STRUCT-002", "KG-STRUCT-004")
    }
    assert len(by_rule["KG-STRUCT-004"]) == 2
    assert by_rule["KG-STRUCT-002"] == []
    suppressed = [s.finding for s in outcome.suppressed]
    assert sorted(f.rule_id for f in suppressed) == ["KG-STRUCT-002", "KG-STRUCT-002"]
    assert all("KG-STRUCT-004" in s.reason for s in outcome.suppressed)
    # Without the owner the duplicate stays.
    alone = run_rule_engine(files, only("KG-STRUCT-002"))
    assert len([f for f in alone.findings if f.rule_id == "KG-STRUCT-002"]) == 2
    assert alone.suppressed == ()


def test_the_other_undeclared_names_of_a_relationship_type_are_still_reported_by_002() -> None:
    owner = finding("KG-STRUCT-004", name="R", domain="X", range="Y")
    domain = finding(
        "KG-STRUCT-002", kind="class", name="X", owner="The relationship type R", field="domain"
    )
    includes = finding(
        "KG-STRUCT-002",
        kind="class",
        name="X",
        owner="The relationship type R",
        field="range_includes",
    )
    other = finding(
        "KG-STRUCT-002", kind="class", name="X", owner="The relationship type S", field="range"
    )
    kept, suppressed = apply_overlaps([owner, domain, includes, other])
    assert [s.finding for s in suppressed] == [domain]
    assert includes in kept
    assert other in kept


def test_a_report_without_suppression_is_unchanged() -> None:
    report: dict[str, Any] = {"summary": {"suppressed": 0}, "suppressed": []}
    add_suppressed(report, [])
    assert report == {"summary": {"suppressed": 0}, "suppressed": []}


# -------------------------------------------------------------------------- known deviation


def deviation_rule(rule_id: str, value: str) -> FunctionRule:
    def check(ctx: RuleContext) -> Iterator[Violation]:
        yield Violation(message="x", evidence={"knownDeviation": value})

    return FunctionRule(rule_id, check)


def test_a_listed_known_deviation_is_kept_in_the_evidence() -> None:
    files = fixture_files("DEXPI-CONF-010/negative.xml")
    assert CATALOGUE["DEXPI-CONF-015"]["known_deviations"] == ["KD-4"]
    rule_set = two_rule_set(deviation_rule("DEXPI-CONF-015", "KD-4"))
    findings = run_rules(files, only("DEXPI-CONF-015"), rule_set=rule_set)
    assert [f.evidence["knownDeviation"] for f in findings if f.rule_id == "DEXPI-CONF-015"] == [
        "KD-4"
    ]


@pytest.mark.parametrize(
    ("rule_id", "value"), [("DEXPI-CONF-015", "KD-9"), ("DEXPI-CONF-005", "KD-2")]
)
def test_an_unlisted_known_deviation_is_a_rule_error(rule_id: str, value: str) -> None:
    files = fixture_files("DEXPI-CONF-010/negative.xml")
    findings = run_rules(
        files, only(rule_id), rule_set=two_rule_set(deviation_rule(rule_id, value))
    )
    assert [f.rule_id for f in findings] == ["internal-error"]


# ------------------------------------------------------------------ the omitted marker (Q3)


def context_for(*violations: XsdViolation) -> RuleContext:
    result = XsdResult(status="validated", violations=violations, schema_version="4.2")
    return RuleContext(
        rule_id="DEXPI-CONF-001",
        layer="xsd",
        file="a.xml",
        dexpi_version="1.4",
        params={},
        timestamps_enabled=False,
        _xsd=XsdLayer(result=result),
    )


def test_the_omitted_marker_says_how_many_and_which_limit() -> None:
    marker = XsdViolation(
        line=None,
        path=None,
        message="25 further schema violations were omitted (limit 10).",
        domain_code="OMITTED",
    )
    (violation,) = xml_schema_validity(context_for(marker))
    assert "25 further" in violation.message
    assert "maxXsdViolations (10)" in violation.message
    assert dict(violation.evidence) == {
        "schemaVersion": "4.2",
        "violationsOmitted": True,
        "omittedCount": 25,
        "maxXsdViolations": 10,
    }


def test_the_omitted_marker_without_numbers_still_names_the_limit() -> None:
    marker = XsdViolation(line=None, path=None, message="more", domain_code="OMITTED")
    (violation,) = xml_schema_validity(context_for(marker))
    assert "maxXsdViolations" in violation.message
    assert violation.evidence["violationsOmitted"] is True
    assert "omittedCount" not in violation.evidence


def test_an_ordinary_violation_is_unchanged_and_not_marked() -> None:
    plain = XsdViolation(line=4, path="/a[1]", message="bad", domain_code="SCHEMAV_X")
    (violation,) = xml_schema_validity(context_for(plain))
    assert violation.message == "bad"
    assert "violationsOmitted" not in violation.evidence
