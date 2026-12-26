"""The known-causes file and its matching (decision record 0013, decision 5)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from dexpi_kg.causes import assign_causes, load_known_causes, parse_known_causes
from dexpi_kg.causes.grouping import CauseContext
from dexpi_kg.config import ConfigurationError
from dexpi_kg.model.findings import Finding, FindingLocation

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads(
    (ROOT / "src" / "dexpi_kg" / "schemas" / "known-causes.schema.json").read_text("utf-8")
)
ORIGIN = {"system": "Exporter", "vendor": "Vendor", "version": "1"}
EXAMPLE = """
version: 1
causes:
- rule: META-FAIR-002
  evidence: {missingItems: [revisionNumber, drawingName]}
  origin: {vendor: Vendor}
  classification: defect
  reason: The exporter writes no revision number and no drawing name.
- rule: META-FAIR-002
  classification: expected
  reason: Never reached for the cause above, the first match wins.
  source: Project standard 4.2
supply_texts: [HYD/S]
"""


def metadata_finding(file: str, missing: tuple[str, ...]) -> Finding:
    return Finding(
        rule_id="META-FAIR-002",
        rule_version="1.0.0",
        title="Drawing identification items are missing from MetaData",
        message="MetaData has no value for " + ", ".join(missing) + ".",
        category="E",
        severity="minor",
        kind="best-practice",
        sources=("spec13",),
        location=FindingLocation(file=file, iri=f"https://example.org/{file}"),
        rationale="r",
        fix_hint="h",
        evidence={"missingItems": missing},
    )


def test_the_example_is_valid_against_the_schema() -> None:
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    jsonschema.validate(yaml.safe_load(EXAMPLE), SCHEMA)


def test_the_first_matching_entry_classifies_the_cause() -> None:
    known = parse_known_causes(yaml.safe_load(EXAMPLE))
    findings = [
        metadata_finding("a.xml", ("revisionNumber", "drawingName")),
        metadata_finding("b.xml", ("revisionNumber", "drawingName")),
        metadata_finding("c.xml", ("revisionNumber",)),
    ]
    origins = dict.fromkeys(("a.xml", "b.xml", "c.xml"), ORIGIN)
    assignment = assign_causes(findings, CauseContext(origins=origins, known=known))
    first, second = assignment.cause_of(findings[0]), assignment.cause_of(findings[2])
    assert assignment.cause_of(findings[1]) == first
    assert first != second
    assert assignment.causes[first].classification == "defect"
    assert assignment.causes[first].known_cause_entry == 1
    assert assignment.causes[second].classification == "expected"
    assert assignment.causes[second].source == "Project standard 4.2"
    assert assignment.causes[second].known_cause_entry == 2


def test_an_entry_by_cause_identifier_matches_only_that_cause() -> None:
    findings = [metadata_finding("a.xml", ("revisionNumber",))]
    identifier = assign_causes(findings).cause_of(findings[0])
    known = parse_known_causes(
        {
            "version": 1,
            "causes": [
                {"cause_id": identifier, "classification": "defect", "reason": "Known."},
                {"cause_id": "C-0000000000000000", "classification": "defect", "reason": "No."},
            ],
        }
    )
    cause = assign_causes(findings, CauseContext(known=known)).causes[identifier]
    assert cause.classified_by == "knownCauses"
    assert cause.known_cause_entry == 1


def test_an_entry_with_a_different_origin_does_not_match() -> None:
    known = parse_known_causes(yaml.safe_load(EXAMPLE))
    findings = [metadata_finding("a.xml", ("revisionNumber", "drawingName"))]
    other = {"a.xml": {**ORIGIN, "vendor": "Someone else"}}
    assignment = assign_causes(findings, CauseContext(origins=other, known=known))
    cause = assignment.causes[assignment.cause_of(findings[0])]
    assert cause.known_cause_entry == 2  # the first entry names another vendor


def test_without_a_match_the_cause_stays_unclassified() -> None:
    findings = [metadata_finding("a.xml", ("revisionNumber",))]
    known = parse_known_causes({"version": 1, "causes": []})
    assignment = assign_causes(findings, CauseContext(known=known))
    cause = assignment.causes[assignment.cause_of(findings[0])]
    assert cause.classification == "unclassified"
    assert cause.classified_by is None
    assert cause.reason is None


def test_the_file_is_read_with_its_hash(tmp_path: Path) -> None:
    path = tmp_path / "known.yaml"
    path.write_text(EXAMPLE, encoding="utf-8")
    known = load_known_causes(path)
    assert len(known.entries) == 2
    assert known.supply_texts == ("HYD/S",)
    assert len(known.sha256) == 64


def entry(**members: Any) -> dict[str, Any]:
    return {"version": 1, "causes": [{"rule": "X", "reason": "r", **members}]}


@pytest.mark.parametrize(
    ("data", "message"),
    [
        ([], "must be a mapping"),
        ({"version": 2}, "'version' must be 1"),
        ({"version": 1, "other": 1}, "unknown member 'other'"),
        ({"version": 1, "causes": {}}, "'causes' must be a list"),
        ({"version": 1, "supply_texts": [""]}, "'supply_texts'"),
        ({"version": 1, "causes": ["x"]}, "cause 1: must be a mapping"),
        (entry(classification="defect", colour="red"), "unknown member 'colour'"),
        (entry(classification="maybe"), "'classification' must be one of"),
        (entry(), "'classification' is required"),
        (entry(classification="expected"), "'source' is required"),
        (entry(classification="defect", cause_id="C-1"), "'cause_id' must look like"),
        (entry(classification="defect", reason=""), "'reason' must be a non-empty string"),
        (entry(classification="defect", evidence=[]), "'evidence' must be a mapping"),
        (entry(classification="defect", evidence={"a": {"b": 1}}), "'evidence.a' must be"),
        (entry(classification="defect", evidence={"a": 12.5}), "'evidence.a' is a decimal"),
        (entry(classification="defect", evidence={"a": [1, 0.5]}), "'evidence.a' is a decimal"),
        (entry(classification="defect", evidence={"a": [1, None]}), "'evidence.a' must be"),
        (entry(classification="defect", origin={"name": "x"}), "unknown member 'name'"),
        (entry(classification="defect", origin={"vendor": 1}), "'origin.vendor' must be"),
        (entry(classification="defect", recognised={"x": "y"}), "unknown member 'x'"),
        (
            {"version": 1, "causes": [{"classification": "defect", "reason": "r"}]},
            "give 'cause_id' or 'rule'",
        ),
    ],
)
def test_a_malformed_file_is_a_configuration_error(data: Any, message: str) -> None:
    with pytest.raises(ConfigurationError, match=message):
        parse_known_causes(data)


def test_an_unreadable_or_invalid_file_is_a_configuration_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="cannot read"):
        load_known_causes(tmp_path / "missing.yaml")
    broken = tmp_path / "broken.yaml"
    broken.write_text("version: [1\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match="invalid known-causes file"):
        load_known_causes(broken)


def ratio_finding(evidence: dict[str, Any]) -> Finding:
    return Finding(
        rule_id="X-001",
        rule_version="1.0.0",
        title="t",
        message="m",
        category="C",
        severity="minor",
        kind="best-practice",
        location=FindingLocation(file="a.xml"),
        rationale="r",
        fix_hint="h",
        evidence=evidence,
    )


def classified_by(known: dict[str, Any], finding: Finding) -> int | None:
    assignment = assign_causes([finding], CauseContext(known=parse_known_causes(known)))
    return assignment.causes[assignment.cause_of(finding)].known_cause_entry


def test_a_boolean_and_a_number_do_not_match() -> None:
    def known(value: Any) -> dict[str, Any]:
        return {
            "version": 1,
            "causes": [
                {"rule": "X-001", "evidence": {"flag": value}, "classification": "defect",
                 "reason": "r"}
            ],
        }  # fmt: skip

    assert classified_by(known(1), ratio_finding({"flag": True})) is None
    assert classified_by(known(True), ratio_finding({"flag": 1})) is None
    assert classified_by(known(True), ratio_finding({"flag": True})) == 1
    assert classified_by(known([1, True]), ratio_finding({"flag": (1, True)})) == 1
    assert classified_by(known([True, 1]), ratio_finding({"flag": (1, True)})) is None
    assert classified_by(known("1"), ratio_finding({"flag": 1})) is None
    assert classified_by(known([1]), ratio_finding({"flag": 1})) is None
