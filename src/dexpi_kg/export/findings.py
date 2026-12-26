"""The findings report object and its JSON form (decision record 0009, section 2).

``build_report`` assembles the one report object from which both the findings JSON file and the
HyperText Markup Language (HTML) report are rendered, so their counts agree by construction.

How ``findingId`` is computed (amendment of 2026-10-08 to decision record 0009)
------------------------------------------------------------------------------
The identifier is ``F-`` followed by the first 16 hexadecimal characters of the SHA-256 digest
of the UTF-8 text ``ruleId NUL file NUL field NUL value``, where ``NUL`` is the character U+0000,
``file`` is ``location.file`` (a path relative to the input root, or ``run:``), ``field`` is the
name of the first location field that is present among ``elementId``, ``xpath``, ``line`` and
``iri``, in that order, and ``value`` is that field's text (a line number in decimal). When none
of the four is present, ``field`` is ``message`` and ``value`` is the message, except for a rule
whose catalogue ``detection.emission`` is ``per-file`` (at most one finding per file, amendment of
2026-10-12): then ``field`` is ``emission`` and ``value`` is ``per-file``, so the identifier
depends on the rule and the file only and not on the problems the message lists. Naming the field
keeps a line number from colliding with an element identifier of the same text. No absolute path,
clock value or position in the report enters the hash. Identifiers that are equal within one
report receive the
suffix ``.2``, ``.3`` and so on, in the sorted order of the findings.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import TYPE_CHECKING, Any

from dexpi_kg.causes.grouping import CauseAssignment, assign_causes, causes_json
from dexpi_kg.config.catalogue import catalogue_rules
from dexpi_kg.config.model import SEVERITY_ORDER
from dexpi_kg.model.findings import CATEGORIES, KINDS, RUN_SCOPE_FILE, Finding

if TYPE_CHECKING:  # the rules package imports this module, so the import is for types only
    from dexpi_kg.rules.suppression import SuppressedFinding

#: Version of the findings JSON Schema (``schemas/findings.schema.json``).
FINDINGS_SCHEMA_VERSION = "1.5.0"
TOOL_NAME = "dexpi-kg-analyser"


@dataclass(frozen=True, slots=True, kw_only=True)
class FileRecord:
    """The per-file entry of the findings JSON (``files[]``)."""

    path: str
    sha256: str | None
    size_bytes: int | None
    file_format: str
    schema_version: str | None
    dexpi_version: str | None
    reader_status: str
    xsd: str
    xsd_sha256: str | None
    xsd_violation_count: int
    mapping_coverage: Mapping[str, Any] | None
    version_note: str | None = None

    def to_json(self) -> dict[str, Any]:
        """The ``files[]`` object; absent values are omitted."""
        result: dict[str, Any] = {
            "path": self.path,
            "fileFormat": self.file_format,
            "readerStatus": self.reader_status,
            "xsd": self.xsd,
            "xsdViolationCount": self.xsd_violation_count,
        }
        for key, value in (
            ("sha256", self.sha256),
            ("sizeBytes", self.size_bytes),
            ("schemaVersion", self.schema_version),
            ("dexpiVersion", self.dexpi_version),
            ("xsdSha256", self.xsd_sha256),
            ("mappingCoverage", self.mapping_coverage),
            ("versionNote", self.version_note),
        ):
            if value is not None:
                result[key] = value
        return result


def severity_rank(severity: str) -> int:
    """0 for ``critical``, 1 for ``important``, 2 for ``minor``."""
    return SEVERITY_ORDER.index(severity)


@lru_cache(maxsize=1)
def per_file_rules() -> frozenset[str]:
    """The rules whose catalogue ``detection.emission`` is ``per-file``."""
    return frozenset(
        str(rule["id"]) for rule in catalogue_rules() if rule["detection"]["emission"] == "per-file"
    )


def base_finding_id(finding: Finding) -> str:
    """The identifier before tie-break suffixes; see the module docstring."""
    location = finding.location
    if location.element_id is not None:
        field_name, value = "elementId", location.element_id
    elif location.xpath is not None:
        field_name, value = "xpath", location.xpath
    elif location.line is not None:
        field_name, value = "line", str(location.line)
    elif location.iri is not None:
        field_name, value = "iri", location.iri
    elif finding.rule_id in per_file_rules():
        field_name, value = "emission", "per-file"
    else:
        field_name, value = "message", finding.message
    text = "\0".join((finding.rule_id, location.file, field_name, value))
    return "F-" + hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _evidence_text(finding: Finding) -> str:
    return json.dumps(finding.to_json()["evidence"], sort_keys=True, ensure_ascii=False)


def ordered_findings(findings: Sequence[Finding]) -> list[tuple[str, Finding]]:
    """Findings with their identifiers, in the order of requirement FR-REP-004.

    The order is: file (``run:`` after all files), severity rank, rule identifier, line, XPath,
    ``findingId``; the message and the evidence text only break remaining ties, so the result does
    not depend on the input order.
    """
    keyed = sorted(
        ((base_finding_id(f), f) for f in findings),
        key=lambda item: (
            item[1].location.file == RUN_SCOPE_FILE,
            item[1].location.file,
            severity_rank(item[1].severity),
            item[1].rule_id,
            item[1].location.line or 0,
            item[1].location.xpath or "",
            item[0],
            item[1].message,
            _evidence_text(item[1]),
        ),
    )
    seen: Counter[str] = Counter()
    result: list[tuple[str, Finding]] = []
    for base, finding in keyed:
        seen[base] += 1
        result.append((base if seen[base] == 1 else f"{base}.{seen[base]}", finding))
    return result


def summarise(findings: Sequence[Finding]) -> dict[str, Any]:
    """Counts by severity, category and kind.

    Every key is always present, except ``own``: it is there only when own rules gave findings, so
    the report of a run without a rule file is the same as before (decision record 0015).
    """
    by_severity: Counter[str] = Counter(f.severity for f in findings)
    by_category: Counter[str] = Counter(f.category for f in findings)
    by_kind: Counter[str] = Counter(f.kind for f in findings if f.kind is not None)
    return {
        "total": len(findings),
        "bySeverity": {key: by_severity[key] for key in SEVERITY_ORDER},
        "byCategory": {k: by_category[k] for k in CATEGORIES if k != "own" or by_category[k]},
        "byKind": {k: by_kind[k] for k in KINDS if k != "own" or by_kind[k]},
        "suppressed": 0,
    }


def add_suppressed(report: dict[str, Any], suppressed: Sequence[SuppressedFinding]) -> None:
    """Add the suppressed findings to a report built from the kept findings, in place.

    Sets ``report["suppressed"]`` (each entry is a finding with its ``findingId`` and a
    ``suppressed`` object with the reason) and ``report["summary"]["suppressed"]``. Nothing changes
    when ``suppressed`` is empty.
    """
    if not suppressed:
        return
    reasons = {id(item.finding): item.reason for item in suppressed}
    ordered = ordered_findings([item.finding for item in suppressed])
    report["suppressed"] = [
        {
            "findingId": finding_id,
            **finding.to_json(),
            "suppressed": {"reason": reasons[id(finding)]},
        }
        for finding_id, finding in ordered
    ]
    report["summary"]["suppressed"] = len(suppressed)


def build_report(
    *,
    tool_version: str,
    catalogue_version: str,
    build_timestamp: str | None,
    config_hash: str,
    configuration: Mapping[str, Any],
    files: Sequence[FileRecord],
    findings: Sequence[Finding],
    suppressed: Sequence[SuppressedFinding] = (),
    causes: CauseAssignment | None = None,
) -> dict[str, Any]:
    """The report object that is written as ``findings.json`` and rendered as ``report.html``.

    ``findings`` are the kept findings; ``suppressed`` are those that another rule owns (decision
    record 0011, section 9), listed under ``suppressed`` and counted in ``summary.suppressed``.
    ``causes`` gives each kept finding its cause (decision record 0013); without it the causes are
    grouped from the findings alone (no originating system, no drawing, no known-causes file).
    Each kept finding gets its ``causeId`` and the report its ``causes`` section; suppressed
    findings belong to no cause.
    """
    ordered = ordered_findings(findings)
    assignment = causes if causes is not None else assign_causes(findings)
    records = sorted(files, key=lambda record: record.path)
    versions = sorted({r.dexpi_version for r in records if r.dexpi_version is not None})
    report: dict[str, Any] = {
        "schemaVersion": FINDINGS_SCHEMA_VERSION,
        "tool": {
            "name": TOOL_NAME,
            "version": tool_version,
            "catalogueVersion": catalogue_version,
        },
        "configHash": config_hash,
        "configuration": dict(configuration),
        "dexpiVersions": versions,
        "files": [record.to_json() for record in records],
        "summary": summarise([finding for _, finding in ordered]),
        "findings": [
            {"findingId": fid, **finding.to_json(), "causeId": assignment.cause_of(finding)}
            for fid, finding in ordered
        ],
        "causes": causes_json(ordered, assignment),
        "suppressed": [],
    }
    if build_timestamp is not None:
        report["buildTimestamp"] = build_timestamp
    add_suppressed(report, suppressed)
    return report
