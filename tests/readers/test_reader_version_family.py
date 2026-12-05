"""The schema version family in reading and validation (user decisions of 2026-10-12).

A ``SchemaVersion`` of the same family as the schema's fixed value gives no schema finding; a
further patch level of a known version is read as that family and carries a note in the file's
entry of the report (not a finding); a value that is no release of a known version is
``unsupported-version``.
"""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from conftest import (
    SYNTHETIC_DIRECTORY,
    context_for,
    read_fixture,
    requires_xsd,
)
from dexpi_kg.api import analyse
from dexpi_kg.export.html_report import render_report
from dexpi_kg.model.findings import Finding
from dexpi_kg.readers import read_file
from dexpi_kg.spec.version_family import known_version_for, same_version_family

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads(
    (ROOT / "src" / "dexpi_kg" / "schemas" / "findings.schema.json").read_text(encoding="utf-8")
)
PLANT_14 = SYNTHETIC_DIRECTORY / "dexpi-1.4" / "complete-plant.xml"
PLANT_13 = SYNTHETIC_DIRECTORY / "dexpi-1.3" / "complete-plant.xml"


def plant_with(tmp_path: Path, source: Path, old: str, new: str, extra: str = "") -> Path:
    text = source.read_text(encoding="utf-8")
    assert old in text
    text = text.replace(old, new)
    if extra:
        text = text.replace("</PlantModel>", extra + "</PlantModel>")
    path = tmp_path / "plant.xml"
    path.write_text(text, encoding="utf-8")
    return path


def schema_findings(path: Path) -> list[Finding]:
    result = analyse(path)
    return [f for f in result.findings if f.rule_id == "DEXPI-CONF-001"]


# ------------------------------------------------------------------- the one family definition


@pytest.mark.parametrize(
    ("observed", "fixed", "same"),
    [
        ("1.03", "1.3", False),
        ("01.3", "1.3", False),
        ("4.01", "4.1", False),
        ("2.5", "2.0", False),
        ("4.2", "4.2.0", True),
        ("4.2.0", "4.2", True),
        ("4.2.1", "4.2", True),
        ("1.30", "1.3", False),
        ("4.10", "4.1", False),
        ("", "4.1", False),
    ],
)
def test_the_family_function(observed: str, fixed: str, same: bool) -> None:
    assert same_version_family(observed, fixed) is same


def test_the_longest_known_version_wins() -> None:
    known = ["4.1", "4.1.1"]
    assert known_version_for("4.1.1", known) == "4.1.1"
    assert known_version_for("4.1.1.3", known) == "4.1.1"
    assert known_version_for("4.1.2", known) == "4.1"
    assert known_version_for("4.2.1", known) is None


# ------------------------------------------------------------------------- validation


@requires_xsd
def test_a_4_2_0_file_gets_no_schema_finding(tmp_path: Path) -> None:
    path = plant_with(tmp_path, PLANT_14, 'SchemaVersion="4.2"', 'SchemaVersion="4.2.0"')
    assert schema_findings(path) == []
    assert read_file(path, context_for(path)).version_note is None


@requires_xsd
def test_a_further_patch_level_gets_no_schema_finding_but_a_note(tmp_path: Path) -> None:
    path = plant_with(tmp_path, PLANT_14, 'SchemaVersion="4.2"', 'SchemaVersion="4.2.1"')
    assert schema_findings(path) == []


@requires_xsd
def test_every_other_schema_error_still_counts(tmp_path: Path) -> None:
    path = plant_with(
        tmp_path,
        PLANT_14,
        'SchemaVersion="4.2"',
        'SchemaVersion="4.2.0"',
        extra="<Equipment ID='zz' Bad='x'/>",
    )
    findings = schema_findings(path)
    assert findings
    assert all("SchemaVersion" not in f.message for f in findings)
    result = read_file(path, context_for(path))
    assert result.xsd.violations
    assert all(v.domain_code != "SCHEMAV_CVC_AU" for v in result.xsd.violations)


@requires_xsd
@pytest.mark.parametrize("value", ["4.3", "4.10", "4.01"])
def test_a_value_that_is_no_release_of_a_known_version_is_unsupported(
    tmp_path: Path, value: str
) -> None:
    path = plant_with(tmp_path, PLANT_14, 'SchemaVersion="4.2"', f'SchemaVersion="{value}"')
    result = read_file(path, context_for(path))
    assert result.status == "unsupported-version"
    assert result.model is None
    (finding,) = result.findings
    assert finding.rule_id == "unsupported-version"
    assert finding.evidence["reason"] == "unknownSchemaVersion"
    assert finding.evidence["schemaVersion"] == value


# --------------------------------------------------------------------------- reading


@requires_xsd
@pytest.mark.parametrize(
    ("source", "old", "new", "reader", "known", "dexpi"),
    [
        (PLANT_14, "4.2", "4.2.1", "proteus-1.4", "4.2", "1.4"),
        (PLANT_13, "4.1.1", "4.1.2", "proteus-1.3", "4.1", "1.3"),
    ],
)
def test_a_further_patch_level_is_read_as_its_family(
    tmp_path: Path, source: Path, old: str, new: str, reader: str, known: str, dexpi: str
) -> None:
    path = plant_with(tmp_path, source, f'SchemaVersion="{old}"', f'SchemaVersion="{new}"')
    result = read_file(path, context_for(path))
    assert result.reader_id == reader
    assert result.status == "ok"
    assert result.model is not None
    assert result.document is not None
    assert result.document.dexpi_version == dexpi
    assert result.xsd.status == "validated"
    assert result.xsd.violations == ()
    assert result.version_note is not None
    assert f"'{new}'" in result.version_note
    assert f"'{known}'" in result.version_note
    assert "exact release is unknown" in result.version_note
    assert result.findings == ()  # a note, not a finding


@requires_xsd
def test_the_note_is_in_the_file_entry_of_both_reports(tmp_path: Path) -> None:
    path = plant_with(tmp_path, PLANT_14, 'SchemaVersion="4.2"', 'SchemaVersion="4.2.1"')
    result = analyse(path)
    jsonschema.Draft202012Validator(SCHEMA).validate(result.report)
    (record,) = result.report["files"]
    assert "exact release is unknown" in record["versionNote"]
    assert record["schemaVersion"] == "4.2.1"
    assert not [f for f in result.findings if "4.2.1" in f.message]
    html = render_report(result.report)
    assert "Version note for" in html
    assert "exact release is unknown" in html


def test_an_exact_release_has_no_note() -> None:
    result = read_fixture(PLANT_14)
    assert result.version_note is None
    report = analyse(PLANT_14).report
    assert all("versionNote" not in record for record in report["files"])
