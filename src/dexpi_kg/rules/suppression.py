"""Findings that two rules report for one defect (decision record 0011, section 9).

DEXPI-CONF-011 (duplicate ``@ID``) reports a defect that the XML schema validator also reports as
an identity-constraint error under DEXPI-CONF-001. When both rules ran for a file, DEXPI-CONF-011
owns the defect: it names the source lines of the duplicate in its evidence key ``lines`` (and the
value in ``id``); the DEXPI-CONF-001 finding at one of those lines is suppressed, the engine adds
the validator's line to the owner as ``xsdLine``, and the suppressed finding is listed in the
``suppressed`` array of the findings report and counted in ``summary.suppressed``. If
DEXPI-CONF-011 is disabled or fails, it gives no finding and the DEXPI-CONF-001 finding stays.

KG-STRUCT-004 (a relationship type without a declared domain or range) owns the defect that
KG-STRUCT-002 reports once more for each undeclared domain or range name of the same relationship
type; the KG-STRUCT-002 finding is suppressed and listed. One undeclared domain or range therefore
gives one finding. Both findings are run-scoped, so they are matched by the name
of the relationship type in their evidence and not by a source line.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from dexpi_kg.model.findings import Finding

__all__ = ["OVERLAPS", "Overlap", "SuppressedFinding", "apply_overlaps"]

#: The evidence key by which the owning rule names the line the suppressed finding reports.
LINE_KEY = "xsdLine"
#: The evidence keys of the owning rule: the lines of the defect, and the identifier value.
LINES_KEY = "lines"
ID_KEY = "id"


@dataclass(frozen=True, slots=True)
class Overlap:
    """``owner`` keeps its finding; the ``duplicate`` rule's finding at the same line goes."""

    owner: str
    duplicate: str
    reason: str
    #: Decides, for a finding of the owning rule and one of the duplicate rule in the same file,
    #: whether they report the same defect. ``None`` means the source-line matching described in the
    #: module text (DEXPI-CONF-011 and -001).
    same_defect: Callable[[Finding, Finding], bool] | None = None


def _same_relationship_type(owner: Finding, duplicate: Finding) -> bool:
    """KG-STRUCT-004 and KG-STRUCT-002 name the same relationship type and role."""
    name = owner.evidence.get("name")
    return (
        isinstance(name, str)
        and duplicate.evidence.get("kind") == "class"
        and duplicate.evidence.get("field") in ("domain", "range")
        and duplicate.evidence.get("owner") == f"The relationship type {name}"
    )


OVERLAPS: tuple[Overlap, ...] = (
    Overlap(
        owner="DEXPI-CONF-011",
        duplicate="DEXPI-CONF-001",
        reason=(
            "The XML schema validator reports the same duplicate identifier at the same line; "
            "DEXPI-CONF-011 reports it with the identifier value."
        ),
    ),
    Overlap(
        owner="KG-STRUCT-004",
        duplicate="KG-STRUCT-002",
        reason=(
            "KG-STRUCT-004 reports the relationship type whose domain or range is missing or "
            "undeclared; KG-STRUCT-002 names the same undeclared class."
        ),
        same_defect=_same_relationship_type,
    ),
)


@dataclass(frozen=True, slots=True)
class SuppressedFinding:
    """A finding that is listed under ``suppressed`` in the report, and why."""

    finding: Finding
    reason: str


def _owner_lines(finding: Finding) -> tuple[int, ...]:
    lines = finding.evidence.get(LINES_KEY)
    if isinstance(lines, int):
        return (lines,)
    if isinstance(lines, tuple):
        return tuple(line for line in lines if isinstance(line, int))
    return ()


def apply_overlaps(
    findings: Sequence[Finding], overlaps: Sequence[Overlap] = OVERLAPS
) -> tuple[list[Finding], list[SuppressedFinding]]:
    """Split ``findings`` into those kept and those suppressed by an owning rule's finding.

    A finding of the owning rule names the source lines of the defect in the integer evidence
    ``lines`` and, optionally, the identifier value in ``id``. A finding of the duplicate rule in
    the same file, at one of those lines, and (when ``id`` is given) whose message mentions the
    identifier value, is suppressed. The owner's finding then gets the evidence ``xsdLine``, the
    line of the first finding suppressed for it.
    """
    kept = list(findings)
    suppressed: list[SuppressedFinding] = []
    for overlap in overlaps:
        for owner in [f for f in kept if f.rule_id == overlap.owner]:
            if overlap.same_defect is not None:
                same = overlap.same_defect
                for match in [
                    f
                    for f in kept
                    if f.rule_id == overlap.duplicate
                    and f.location.file == owner.location.file
                    and same(owner, f)
                ]:
                    kept.remove(match)
                    suppressed.append(SuppressedFinding(match, overlap.reason))
                continue
            lines = _owner_lines(owner)
            value = owner.evidence.get(ID_KEY)
            matches = [
                f
                for f in kept
                if f.rule_id == overlap.duplicate
                and f.location.file == owner.location.file
                and f.location.line in lines
                and (not isinstance(value, str) or value in f.message)
            ]
            if not matches:
                continue
            for match in matches:
                kept.remove(match)
                suppressed.append(SuppressedFinding(match, overlap.reason))
            first = min(m.location.line for m in matches if m.location.line is not None)
            evidence = {**owner.evidence, LINE_KEY: first}
            kept[kept.index(owner)] = replace(owner, evidence=evidence)
    return kept, suppressed
