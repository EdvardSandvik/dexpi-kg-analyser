"""Reader findings with the reserved rule identifiers (decision record 0009, section 2).

A reader emits exactly three identifiers: ``parse``, ``unsupported-version`` and
``xsd-unavailable``. The texts of title, rationale and fix hint are fixed here, so that the report
stays the same for the same defect. The ``evidence`` of a finding carries the machine-readable
details.
"""

from __future__ import annotations

from collections.abc import Mapping

from dexpi_kg.model.findings import EvidenceValue, Finding, FindingLocation, Severity


def parse_finding(
    *,
    file: str,
    message: str,
    severity: Severity = "critical",
    line: int | None = None,
    column: int | None = None,
    xpath: str | None = None,
    element_id: str | None = None,
    reason: str,
    evidence: Mapping[str, EvidenceValue] | None = None,
) -> Finding:
    """A ``parse`` finding: the file or an element of it could not be read as expected."""
    details: dict[str, EvidenceValue] = {"reason": reason}
    if evidence:
        details.update(evidence)
    return Finding.reserved(
        "parse",
        title="File or element could not be read",
        message=message,
        severity=severity,
        location=FindingLocation(
            file=file, line=line, column=column, xpath=xpath, element_id=element_id
        ),
        rationale=(
            "The reader could not turn the file, or part of it, into the canonical model, so "
            "everything that depends on the missing part cannot be analysed."
        ),
        fix_hint="Repair the file, for example by exporting it again from the source tool.",
        evidence=details,
    )


def unsupported_version_finding(
    *,
    file: str,
    message: str,
    reason: str,
    evidence: Mapping[str, EvidenceValue] | None = None,
) -> Finding:
    """An ``unsupported-version`` finding: no registered reader accepts the file."""
    details: dict[str, EvidenceValue] = {"reason": reason}
    if evidence:
        details.update(evidence)
    return Finding.reserved(
        "unsupported-version",
        title="No reader accepts this file",
        message=message,
        severity="critical",
        location=FindingLocation(file=file),
        rationale=(
            "The root element and the declared schema version select the reader. No registered "
            "reader accepts this combination, so no model was built and no rule ran on the file."
        ),
        fix_hint=(
            "Export the file as DEXPI 1.3 (Proteus schema 4.1 or 4.1.1) or DEXPI 1.4 "
            "(Proteus schema 4.2)."
        ),
        evidence=details,
    )


def xsd_unavailable_finding(
    *, file: str, schema_version: str, reason: str, detail: str | None = None
) -> Finding:
    """An ``xsd-unavailable`` finding: the schema file for the declared version cannot be used."""
    evidence: dict[str, EvidenceValue] = {"schemaVersion": schema_version, "reason": reason}
    message = f"No usable XML schema file for SchemaVersion {schema_version!r} ({reason})."
    if detail:
        evidence["detail"] = detail
        message = f"{message} {detail}"
    return Finding.reserved(
        "xsd-unavailable",
        title="XML schema file unavailable",
        message=message,
        severity="minor",
        location=FindingLocation(file=file),
        rationale=(
            "The file is validated only against the schema of its declared version. Without that "
            "schema file the schema layer of the rules cannot run for this file; the other layers "
            "still run."
        ),
        fix_hint=(
            "Fetch the Proteus schema files with 'make xsd' or point the configuration to a "
            "directory that holds them."
        ),
        evidence=evidence,
    )
