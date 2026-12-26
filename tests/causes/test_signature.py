"""Cause signatures and identifiers (decision record 0013, decisions 1, 2 and 4)."""

from __future__ import annotations

import hashlib
import json

from dexpi_kg.causes.declarations import Declaration, load_declarations
from dexpi_kg.causes.signature import build_signature, canonical_text, cause_id
from dexpi_kg.model.findings import Finding, FindingLocation

ORIGIN = {"system": "Exporter", "vendor": "Vendor", "version": "2.11.0"}


def finding(
    rule: str = "DEXPI-CONF-031",
    *,
    file: str = "a.xml",
    element: str = "S-1",
    evidence: dict[str, object] | None = None,
    version: str = "1.1.0",
) -> Finding:
    return Finding(
        rule_id=rule,
        rule_version=version,
        title="Connection has only one end",
        message=f"Segment {element} has one end.",
        category="A",
        severity="minor",
        kind="heuristic",
        location=FindingLocation(file=file, element_id=element),
        rationale="r",
        fix_hint="h",
        evidence=evidence
        if evidence is not None
        else {"missingEnd": "ToID", "presentEnd": "FromID", "value": "Nozzle-1"},
    )


def test_the_signature_has_four_members_and_the_declared_evidence_only() -> None:
    declaration = load_declarations().of("DEXPI-CONF-031")
    signature = build_signature(finding(), declaration, ORIGIN)
    assert signature == {
        "ruleId": "DEXPI-CONF-031",
        "origin": ORIGIN,
        "evidence": {"missingEnd": "end", "presentEnd": "start"},
        "recognised": {},
    }


def test_proteus_and_dexpi_xml_values_are_normalised_to_one_value() -> None:
    declaration = load_declarations().of("DEXPI-CONF-031")
    proteus = finding(evidence={"missingEnd": "ToID", "presentEnd": "FromID", "value": "N-1"})
    dexpi_xml = finding(
        evidence={"missingEnd": "TargetItem", "presentEnd": "SourceItem", "value": "#N-9"}
    )
    assert build_signature(proteus, declaration, ORIGIN) == build_signature(
        dexpi_xml, declaration, ORIGIN
    )


def test_a_list_value_is_normalised_element_by_element() -> None:
    declaration = Declaration(
        rule="X", signature=("ends",), normalise={"ends": {"FromID": "start"}}
    )
    signature = build_signature(finding(evidence={"ends": ("FromID", "other")}), declaration, {})
    assert signature["evidence"] == {"ends": ["start", "other"]}


def test_an_undeclared_rule_uses_all_its_evidence_fields() -> None:
    declaration = load_declarations().of("NOT-DECLARED-001")
    assert declaration.signature is None
    signature = build_signature(
        finding("NOT-DECLARED-001", evidence={"b": 2, "a": "x", "c": True}), declaration, {}
    )
    assert list(signature["evidence"]) == ["a", "b", "c"]


def test_a_declared_field_that_is_absent_is_left_out() -> None:
    declaration = load_declarations().of("DEXPI-CONF-031")
    signature = build_signature(finding(evidence={"missingEnd": "ToID"}), declaration, {})
    assert signature["evidence"] == {"missingEnd": "end"}


def test_empty_origin_values_are_left_out() -> None:
    declaration = load_declarations().of("META-FAIR-001")
    signature = build_signature(
        finding("META-FAIR-001", evidence={"drawingName": "Sheet 1"}),
        declaration,
        {"system": "Tool", "vendor": "", "version": "1"},
    )
    assert signature["origin"] == {"system": "Tool", "version": "1"}
    assert signature["evidence"] == {}


def test_the_identifier_is_the_hash_of_the_canonical_json() -> None:
    signature = {
        "ruleId": "META-FAIR-002",
        "origin": {"system": "Exporter", "version": "1"},
        "evidence": {"missingItems": ["revisionNumber", "drawingName"]},
        "recognised": {},
    }
    text = (
        '{"evidence":{"missingItems":["revisionNumber","drawingName"]},'
        '"origin":{"system":"Exporter","version":"1"},"recognised":{},"ruleId":"META-FAIR-002"}'
    )
    assert canonical_text(signature) == text
    expected = "C-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    assert cause_id(signature) == expected
    # pinned: a change of the definition must be a deliberate, recorded change (record 0013)
    assert expected == "C-a38506a638527cca"
    assert cause_id(json.loads(json.dumps(signature))) == expected


def test_the_identifier_does_not_depend_on_file_element_or_rule_version() -> None:
    declaration = load_declarations().of("DEXPI-CONF-031")
    one = build_signature(finding(file="a.xml", element="S-1"), declaration, ORIGIN)
    other = build_signature(
        finding(file="sub/b.xml", element="S-77", version="9.0.0"), declaration, ORIGIN
    )
    assert cause_id(one) == cause_id(other)


def test_the_identifier_depends_on_rule_pattern_origin_and_recognition() -> None:
    declaration = load_declarations().of("DEXPI-CONF-031")
    base = build_signature(finding(), declaration, ORIGIN)
    variants = [
        build_signature(finding(evidence={"missingEnd": "FromID"}), declaration, ORIGIN),
        build_signature(finding(), declaration, {**ORIGIN, "version": "2.12.0"}),
        build_signature(finding(), declaration, ORIGIN, {"openEnd": "instrument-supply"}),
        {**base, "ruleId": "DEXPI-CONF-034"},
    ]
    identifiers = {cause_id(base), *(cause_id(v) for v in variants)}
    assert len(identifiers) == 5


def test_the_identifier_has_a_fixed_form_and_non_ascii_text_is_kept() -> None:
    signature = build_signature(
        finding("NOT-DECLARED-002", evidence={"name": "Ventil Ø50"}),
        load_declarations().of("NOT-DECLARED-002"),
        {"vendor": "Müller"},
    )
    assert "Ø50" in canonical_text(signature)
    assert "Müller" in canonical_text(signature)
    identifier = cause_id(signature)
    assert identifier.startswith("C-")
    assert len(identifier) == 18
    assert int(identifier[2:], 16) >= 0


def test_a_renamed_field_fills_the_signature_field_in_both_serialisations() -> None:
    """DEXPI-CONF-030 names the reference by its attribute in Proteus and by its property in
    DEXPI XML; both fill the one field ``reference``, and the value of the reference is left out."""
    declaration = load_declarations().of("DEXPI-CONF-030")
    proteus = finding(
        "DEXPI-CONF-030",
        evidence={"reason": "unsupportedForm", "referenceAttribute": "Name", "referenceValue": "A"},
    )
    dexpi_xml = finding(
        "DEXPI-CONF-030",
        evidence={"reason": "unsupportedForm", "property": "Name", "referenceValue": "Plant/B"},
    )
    signature = build_signature(proteus, declaration, ORIGIN)
    assert signature["evidence"] == {"reason": "unsupportedForm", "reference": "Name"}
    assert build_signature(dexpi_xml, declaration, ORIGIN) == signature
    empty = finding("DEXPI-CONF-030", evidence={"reason": "noReference"})
    assert build_signature(empty, declaration, ORIGIN)["evidence"] == {"reason": "noReference"}


def test_a_rename_is_applied_before_normalise() -> None:
    declaration = Declaration(
        rule="X",
        signature=("end",),
        rename={"attribute": "end", "property": "end"},
        normalise={"end": {"FromID": "start", "SourceItem": "start"}},
    )
    for evidence in ({"attribute": "FromID"}, {"property": "SourceItem"}):
        signature = build_signature(finding(evidence=evidence), declaration, {})
        assert signature["evidence"] == {"end": "start"}
