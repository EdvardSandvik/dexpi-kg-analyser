"""Provenance, finding and read-result records (decision records 0003, 0007, 0009 section 2)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import pytest

from conftest import build_model, document
from dexpi_kg.model import (
    BuildInfo,
    BuildTimestampError,
    ElementProvenance,
    Finding,
    FindingLocation,
    ReaderContext,
    ReadResult,
    XsdResult,
    XsdViolation,
    resolve_build_timestamp,
)


def _clock() -> datetime:
    return datetime(2026, 10, 8, 12, 30, 45, 999, tzinfo=UTC)


# ------------------------------------------------------------------------------- provenance


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"source_file": "/abs/a.xml"}, "relative"),
        ({"source_file": "C:/a.xml"}, "relative"),
        ({"source_file": "a\\b.xml"}, "relative"),
        ({"source_file": ""}, "non-empty"),
        ({"sha256": "ABC"}, "sha256"),
        ({"dexpi_version": "2.0"}, "DEXPI version"),
        ({"file_format": "xml"}, "file format"),
    ],
)
def test_document_provenance_validation(changes: dict[str, str], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        replace(document(), **changes)  # type: ignore[arg-type]


def test_element_provenance_validation() -> None:
    doc = document()
    with pytest.raises(ValueError, match="absolute"):
        ElementProvenance(document=doc, xpath="PlantModel[1]")
    with pytest.raises(ValueError, match="count from 1"):
        ElementProvenance(document=doc, xpath="/a[1]", line=0)
    with pytest.raises(ValueError, match="non-empty"):
        ElementProvenance(document=doc, xpath="/a[1]", element_id="")


def test_build_info() -> None:
    assert (
        BuildInfo(analyser_version="0.1.0", schema_version="0.1.1", config_hash="x").build_timestamp
        is None
    )
    with pytest.raises(ValueError, match="YYYY"):
        BuildInfo(
            analyser_version="0.1.0",
            schema_version="0.1.1",
            config_hash="x",
            build_timestamp="2026-10-08 12:00",
        )


def test_build_timestamp_rules() -> None:
    """Decision record 0007, section 2."""
    env = {"SOURCE_DATE_EPOCH": "1700000000"}
    assert resolve_build_timestamp(enabled=False, environ=env) is None
    assert resolve_build_timestamp(enabled=True, environ=env) == "2023-11-14T22:13:20Z"
    assert resolve_build_timestamp(enabled=True, environ={}, now=_clock) == "2026-10-08T12:30:45Z"
    assert resolve_build_timestamp(enabled=True, environ={}).endswith("Z")
    for bad in ("-1", "1.5", " 1", "", "abc", "9" * 30):
        with pytest.raises(BuildTimestampError):
            resolve_build_timestamp(enabled=True, environ={"SOURCE_DATE_EPOCH": bad})


# ---------------------------------------------------------------------------------- findings


def _parse_finding(**changes: object) -> Finding:
    values: dict[str, object] = {
        "title": "File is not well-formed",
        "message": "Premature end of data at line 3",
        "severity": "critical",
        "location": FindingLocation(file="a.xml", line=3, column=1),
        "rationale": "The file cannot be parsed.",
        "fix_hint": "Re-export the file.",
        "evidence": {"errors": ["a", "b"], "count": 2, "fatal": True},
    }
    values.update(changes)
    return Finding.reserved("parse", **values)  # type: ignore[arg-type]


def test_reserved_finding_json() -> None:
    finding = _parse_finding()
    assert finding.category == "parse"
    assert finding.kind is None
    assert finding.to_json() == {
        "ruleId": "parse",
        "ruleVersion": "1.0.0",
        "title": "File is not well-formed",
        "message": "Premature end of data at line 3",
        "category": "parse",
        "severity": "critical",
        "location": {"file": "a.xml", "line": 3, "column": 1},
        "rationale": "The file cannot be parsed.",
        "fixHint": "Re-export the file.",
        "sources": [],
        "evidence": {"count": 2, "errors": ["a", "b"], "fatal": True},
    }
    assert list(finding.evidence) == ["count", "errors", "fatal"]


def test_catalogue_finding_has_kind() -> None:
    finding = Finding(
        rule_id="DEXPI-CONF-001",
        rule_version="1.0.0",
        title="t",
        message="m",
        category="A",
        severity="minor",
        kind="standard",
        location=FindingLocation(file="run:", iri="https://w3id.org/dexpi-kg/id/nabc"),
        rationale="r",
        fix_hint="f",
        sources=("spec13",),
    )
    data = finding.to_json()
    assert data["kind"] == "standard"
    assert data["location"] == {"file": "run:", "iri": "https://w3id.org/dexpi-kg/id/nabc"}


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"category": "B"}, "category"),
        ({"severity": "high"}, "severity"),
        ({"kind": "standard"}, "kind is absent"),
        ({"category": "A"}, "kind is absent"),
        ({"category": "A", "kind": "guess"}, "unknown kind"),
        ({"category": "internal"}, "reserved rule parse"),
        ({"title": ""}, "title"),
        ({"evidence": {"x": 1.5}}, "unsupported type"),
        ({"evidence": {"x": [1.5]}}, "strings, integers"),
    ],
)
def test_finding_validation(changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        replace(_parse_finding(), **changes)


def test_reserved_finding_rejects_catalogue_ids() -> None:
    with pytest.raises(ValueError, match="not a reserved rule"):
        Finding.reserved(
            "DEXPI-CONF-001",
            title="t",
            message="m",
            severity="minor",
            location=FindingLocation(file="a.xml"),
            rationale="r",
            fix_hint="f",
        )
    with pytest.raises(ValueError, match=r"location\.file"):
        FindingLocation(file="")


# ------------------------------------------------------------------------------- read result


def test_read_result_with_model() -> None:
    model = build_model()
    result = ReadResult(
        reader_id="proteus-1.3",
        status="ok",
        document=model.document,
        model=model,
        findings=(_parse_finding(severity="minor"),),
        xsd=XsdResult(
            status="validated",
            schema_version="4.1.1",
            violations=(
                XsdViolation(line=4, path="/PlantModel", message="m", domain_code="SCHEMASV"),
            ),
        ),
        raw_xml=object(),
        mapping_coverage={"Symbol": 2, "Label": 5},
        out_of_scope_counts={"shapeCatalogue": 41},
    )
    assert list(result.mapping_coverage) == ["Label", "Symbol"]
    assert dict(result.out_of_scope_counts) == {"shapeCatalogue": 41}
    assert result.model is model


def test_read_result_defaults_and_validation() -> None:
    failed = ReadResult(reader_id=None, status="failed")
    assert failed.xsd.status == "skipped"
    assert failed.model is None
    model = build_model()
    with pytest.raises(ValueError, match="reader status"):
        ReadResult(reader_id=None, status="skipped")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="document"):
        ReadResult(reader_id="proteus-1.3", status="ok", model=model)
    catalogue = replace(_parse_finding(), rule_id="internal-error", category="internal")
    with pytest.raises(ValueError, match="may not emit"):
        ReadResult(reader_id=None, status="failed", findings=(catalogue,))
    with pytest.raises(ValueError, match="mapping_coverage counts"):
        ReadResult(reader_id=None, status="failed", mapping_coverage={"X": -1})
    with pytest.raises(ValueError, match="out_of_scope_counts counts"):
        ReadResult(reader_id=None, status="failed", out_of_scope_counts={"shapeCatalogue": -1})
    with pytest.raises(ValueError, match="XSD status"):
        XsdResult(status="maybe")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="only for a validated"):
        XsdResult(
            status="unavailable", violations=(XsdViolation(line=None, path=None, message="m"),)
        )


def test_reader_context() -> None:
    context = ReaderContext(
        document_key="a.xml",
        source_file="a.xml",
        xsd_paths={"4.2": Path("b.xsd"), "4.1.1": Path("a.xsd")},
    )
    assert list(context.xsd_paths) == ["4.1.1", "4.2"]
    assert context.max_file_bytes == 500_000_000
