# ruff: noqa: PT018
"""The 35 public DEXPI 1.3.1 examples and the synthetic fixtures (FR-ING-012, FR-MOD-004)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from conftest import (
    GOLDEN_DIRECTORY,
    PUBLIC_FILES,
    SYNTHETIC_FILES,
    read_fixture,
    requires_xsd,
)
from dexpi_kg.model import dump_model
from dexpi_kg.readers import coverage_of

UPDATE = os.environ.get("DEXPI_KG_UPDATE_GOLDEN") == "1"
GOLDEN_FILES = [*PUBLIC_FILES, *SYNTHETIC_FILES]


def golden_path(path: Path) -> Path:
    group = "public" if "public" in path.parts else "synthetic"
    return GOLDEN_DIRECTORY / group / f"{path.parent.name}__{path.stem}.json"


def test_there_are_35_public_examples() -> None:
    assert len(PUBLIC_FILES) == 35


@pytest.mark.parametrize("path", PUBLIC_FILES, ids=lambda p: p.stem)
def test_public_example_reads_ok(path: Path) -> None:
    result = read_fixture(path)
    assert result.status == "ok"
    assert result.reader_id == "proteus-1.3"
    assert result.document is not None
    assert result.document.dexpi_version == "1.3"
    assert result.model is not None
    # Without the schema files the only finding is "xsd-unavailable"; with them there is none.
    assert {f.rule_id for f in result.findings} <= {"xsd-unavailable"}
    assert result.model.integrity_problems() == []
    assert result.model.unresolved_references() == ()
    coverage = coverage_of(result)
    assert coverage is not None
    assert dict(coverage.unmapped) == {}


@requires_xsd
@pytest.mark.parametrize("path", PUBLIC_FILES, ids=lambda p: p.stem)
def test_public_example_has_no_schema_violation(path: Path) -> None:
    result = read_fixture(path)
    assert result.xsd.status == "validated"
    assert result.xsd.schema_version == "4.1.1"
    assert result.xsd.violations == ()
    assert result.findings == ()


@pytest.mark.parametrize("path", GOLDEN_FILES, ids=lambda p: f"{p.parent.name}-{p.stem}")
def test_canonical_model_matches_golden(path: Path) -> None:
    """FR-MOD-004: the canonical model is byte-identical to the stored golden file."""
    result = read_fixture(path)
    assert result.model is not None
    text = dump_model(result.model)
    golden = golden_path(path)
    if UPDATE:  # pragma: no cover - maintenance
        golden.parent.mkdir(parents=True, exist_ok=True)
        golden.write_text(text, encoding="utf-8", newline="\n")
    assert text == golden.read_text(encoding="utf-8")


def summary_of(path: Path) -> dict[str, object]:
    result = read_fixture(path)
    assert result.model is not None
    coverage = coverage_of(result)
    assert coverage is not None
    return {
        "file": result.document.source_file if result.document else path.name,
        "status": result.status,
        "entities": len(result.model),
        "unresolvedReferences": len(result.model.unresolved_references()),
        **coverage.summary(),
        "unmapped": dict(coverage.unmapped),
    }


def test_coverage_summary_matches_golden() -> None:
    """Per-file counts: mapped, graphics, out of scope and unmapped elements."""
    summary = [summary_of(path) for path in PUBLIC_FILES]
    text = json.dumps(summary, indent=2, sort_keys=True) + "\n"
    golden = GOLDEN_DIRECTORY / "coverage_summary.json"
    if UPDATE:  # pragma: no cover - maintenance
        golden.write_text(text, encoding="utf-8", newline="\n")
    assert text == golden.read_text(encoding="utf-8")


@pytest.mark.parametrize("path", PUBLIC_FILES, ids=lambda p: p.stem)
def test_every_element_is_in_exactly_one_bucket(path: Path) -> None:
    result = read_fixture(path)
    coverage = coverage_of(result)
    assert coverage is not None
    view = result.raw_xml
    assert view is not None
    count = sum(1 for e in view.tree.getroot().iter() if isinstance(e.tag, str))  # type: ignore[attr-defined]
    assert coverage.total == count
    assert dict(result.out_of_scope_counts) == dict(coverage.out_of_scope)
    assert dict(result.mapping_coverage) == dict(coverage.unmapped)


@pytest.mark.parametrize("path", PUBLIC_FILES, ids=lambda p: p.stem)
def test_provenance_points_back_to_the_source_element(path: Path) -> None:
    """FR-ING-008: file, line, XPath and ID of every entity locate its source element."""
    result = read_fixture(path)
    assert result.model is not None and result.raw_xml is not None
    tree = result.raw_xml.tree  # type: ignore[attr-defined]
    for entity in result.model.all_entities():
        provenance = entity.provenance
        found = tree.xpath(provenance.xpath)
        assert len(found) == 1, provenance.xpath
        element = found[0]
        assert element.sourceline == provenance.line
        assert element.get("ID") == provenance.element_id
        assert provenance.element_type == element.tag
        assert provenance.document.source_file.endswith(path.name)


def test_public_example_counts_for_the_handoff() -> None:
    """The recorded totals; fails when the mapping changes."""
    totals = {"mapped": 0, "graphics": 0, "outOfScope": 0, "unmapped": 0}
    for path in PUBLIC_FILES:
        coverage = coverage_of(read_fixture(path))
        assert coverage is not None
        for name, value in coverage.summary().items():
            totals[name] += value
    assert totals == {"mapped": 3615, "graphics": 4812, "outOfScope": 833, "unmapped": 0}


def test_entities_are_in_document_order() -> None:
    result = read_fixture(PUBLIC_FILES[0])
    assert result.model is not None
    lines = [e.provenance.line or 0 for e in result.model.entities]
    assert lines == sorted(lines)
