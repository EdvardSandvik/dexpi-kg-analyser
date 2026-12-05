# ruff: noqa: PT018
"""The broken fixtures: each gives the finding its README expects, and never a traceback."""

from __future__ import annotations

import socket
from pathlib import Path

import pytest

from conftest import BROKEN_DIRECTORY, BROKEN_FILES, context_for, read_fixture, requires_xsd
from dexpi_kg.model import ElementKey, ReadResult
from dexpi_kg.readers import read_file


def rule_ids(result: ReadResult) -> list[str]:
    return [f.rule_id for f in result.findings]


def only(result: ReadResult, rule_id: str) -> list:  # type: ignore[type-arg]
    return [f for f in result.findings if f.rule_id == rule_id]


def broken(name: str, **overrides: object) -> ReadResult:
    return read_fixture(BROKEN_DIRECTORY / name, **overrides)


@pytest.mark.parametrize("path", BROKEN_FILES, ids=lambda p: p.stem)
def test_no_broken_file_raises(path: Path) -> None:
    result = read_fixture(path)
    assert isinstance(result, ReadResult)
    for finding in result.findings:
        assert finding.location.file == f"broken/{path.name}"


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("empty.xml", "empty"),
        ("not-xml.xml", "notWellFormed"),
        ("binary.xml", "notWellFormed"),
        ("truncated.xml", "notWellFormed"),
        ("invalid-utf8.xml", "encoding"),
        ("entity-expansion-billion-laughs.xml", "entityExpansion"),
    ],
)
def test_unreadable_files_give_one_parse_finding_and_no_model(name: str, reason: str) -> None:
    result = broken(name)
    assert result.status == "failed"
    assert result.model is None
    assert rule_ids(result) == ["parse"]
    assert result.findings[0].evidence["reason"] == reason
    assert result.xsd.status == "skipped"


def test_truncated_file_reports_the_line_and_column_of_the_cut() -> None:
    finding = broken("truncated.xml").findings[0]
    assert finding.location.line == 11
    assert finding.location.column is not None


def test_truncated_file_still_reports_the_detected_version() -> None:
    result = broken("truncated.xml")
    assert result.document is not None and result.document.dexpi_version == "1.4"


def test_not_proteus_is_not_dexpi() -> None:
    result = broken("not-proteus.xml")
    assert result.status == "unsupported-version"
    assert result.model is None and result.document is None
    assert rule_ids(result) == ["unsupported-version"]
    assert result.findings[0].evidence["reason"] == "notDexpi"


@pytest.mark.parametrize(
    ("name", "reason", "version"),
    [
        ("unknown-schema-version.xml", "unknownSchemaVersion", "9.9"),
        ("unsupported-schema-version-4.0.1.xml", "unknownSchemaVersion", "4.0.1"),
    ],
)
def test_unsupported_schema_versions(name: str, reason: str, version: str) -> None:
    result = broken(name)
    assert result.status == "unsupported-version"
    assert rule_ids(result) == ["unsupported-version"]
    evidence = result.findings[0].evidence
    assert evidence["reason"] == reason and evidence["schemaVersion"] == version


def test_missing_version_marker_gives_unknown_version_and_a_finding() -> None:
    result = broken("missing-version-marker.xml")
    assert result.status == "unsupported-version"
    assert result.document is None
    assert result.findings[0].evidence["reason"] == "missingVersionMarker"


@requires_xsd
def test_missing_version_marker_is_a_schema_matter_for_the_rules_only() -> None:
    assert broken("missing-version-marker.xml").xsd.status == "skipped"


def test_version_inconsistency_is_read_and_left_to_the_rules() -> None:
    """A 1.3 file with 1.4 content: read by the 1.3 reader; 1.4-only tags are unmapped."""
    result = broken("dexpi-1.3-uses-1.4-class.xml")
    assert result.status == "ok" and result.reader_id == "proteus-1.3"
    assert result.model is not None
    assert result.mapping_coverage["MeasuringSystem"] == 1
    nozzles = [e for e in result.model.entities if type(e).__name__ == "Nozzle"]
    assert nozzles and nozzles[0].dexpi_class == "ProcessNozzle"  # type: ignore[attr-defined]


@requires_xsd
def test_version_inconsistency_has_one_schema_violation() -> None:
    result = broken("dexpi-1.3-uses-1.4-class.xml")
    assert [v.path for v in result.xsd.violations] == ["/PlantModel[1]/MeasuringSystem[1]"]
    assert result.xsd.violations[0].line == 21


def test_duplicate_ids_get_distinct_keys() -> None:
    result = broken("duplicate-ids.xml")
    assert result.status == "ok" and result.model is not None
    keys = [e.key.value for e in result.model.entities if e.key.value.startswith("id:Vessel-1")]
    assert keys == ["id:Vessel-1", "id:Vessel-1~2"]
    assert result.model.integrity_problems() == []
    assert result.raw_xml is not None
    assert len(result.raw_xml.id_index["Vessel-1"]) == 2  # type: ignore[attr-defined]


@requires_xsd
def test_duplicate_ids_are_a_schema_violation() -> None:
    result = broken("duplicate-ids.xml")
    assert len(result.xsd.violations) == 1
    assert "Vessel-1" in result.xsd.violations[0].message


def test_dangling_item_id_is_an_unresolved_reference_record() -> None:
    result = broken("dangling-item-id.xml")
    assert result.status == "ok" and result.model is not None
    (unresolved,) = result.model.unresolved_references()
    assert unresolved.attribute == "ItemID" and unresolved.value == "Missing-1"
    assert unresolved.reason == "notFound"
    assert unresolved.key == ElementKey("id:Vessel-1/Association[1]@ItemID")
    assert unresolved.provenance.xpath.endswith("/Association[1]/@ItemID")
    assert result.findings == () or rule_ids(result) == ["xsd-unavailable"]


def test_connection_with_one_end_keeps_the_present_end() -> None:
    result = broken("connection-one-end.xml")
    assert result.status == "ok" and result.model is not None
    segments = [e for e in result.model.entities if type(e).__name__ == "PipingNetworkSegment"]
    connection = segments[0].connection  # type: ignore[attr-defined]
    assert connection.source_item is not None and connection.source_node is not None
    assert connection.target_item is None and connection.target_node is None
    assert result.model.unresolved_references() == ()


def test_external_entity_is_not_resolved_and_no_network_is_used(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def refuse(*args: object, **kwargs: object) -> None:
        raise AssertionError("a network socket was opened")

    monkeypatch.setattr(socket, "socket", refuse)
    result = broken("external-entity.xml")
    assert result.model is not None
    assert result.status == "partial"
    (finding,) = only(result, "parse")
    assert finding.severity == "minor"
    assert finding.evidence["reason"] == "documentTypeIgnored"
    assert "marker" not in finding.message


def test_billion_laughs_stops_without_expanding() -> None:
    result = broken("entity-expansion-billion-laughs.xml")
    assert result.findings[0].location.line == 1


def test_directory_of_broken_files_does_not_stop_the_run() -> None:
    results = [read_file(p, context_for(p)) for p in BROKEN_FILES]
    assert len(results) == len(BROKEN_FILES)
    assert {r.status for r in results} == {"ok", "partial", "failed", "unsupported-version"}
