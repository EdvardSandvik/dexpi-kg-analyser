"""The finding record, following the field contract of decision record 0009, section 2.

Readers produce findings with the reserved rule IDs ``parse``, ``unsupported-version`` and
``xsd-unavailable``; the engine and the rules use the same record. ``findingId`` and ``suppressed``
are not fields here: the reporter assigns them when it assembles a report, because the identifier
needs the whole report to break ties.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Literal, TypeAlias, get_args

Category = Literal["A", "C", "D", "E", "own", "parse", "internal"]
Severity = Literal["critical", "important", "minor"]
Kind = Literal["standard", "best-practice", "heuristic", "own"]
EvidenceScalar: TypeAlias = str | int | bool
EvidenceValue: TypeAlias = EvidenceScalar | tuple[EvidenceScalar, ...]

CATEGORIES: tuple[str, ...] = get_args(Category)
SEVERITIES: tuple[str, ...] = get_args(Severity)
KINDS: tuple[str, ...] = get_args(Kind)

#: Reserved rule IDs (decision record 0009, section 2) -> their category.
RESERVED_RULE_IDS: Mapping[str, Category] = MappingProxyType(
    {
        "parse": "parse",
        "unsupported-version": "parse",
        "xsd-unavailable": "parse",
        "internal-error": "internal",
        "layer-skipped": "internal",
    }
)
#: Rule IDs that a reader may emit.
READER_RULE_IDS: tuple[str, ...] = ("parse", "unsupported-version", "xsd-unavailable")
#: Version of the reserved rules, fixed in code.
RESERVED_RULE_VERSION = "1.0.0"
#: ``location.file`` of a finding that belongs to no input file.
RUN_SCOPE_FILE = "run:"


@dataclass(frozen=True, slots=True, kw_only=True)
class FindingLocation:
    """Where a finding points: a file (relative path or ``run:``) and optional details."""

    file: str
    line: int | None = None
    column: int | None = None
    xpath: str | None = None
    element_id: str | None = None
    iri: str | None = None

    def __post_init__(self) -> None:
        if not self.file:
            raise ValueError("location.file must be non-empty")

    def to_json(self) -> dict[str, str | int]:
        """The ``location`` object with absent fields omitted."""
        result: dict[str, str | int] = {"file": self.file}
        for key, value in (
            ("line", self.line),
            ("column", self.column),
            ("xpath", self.xpath),
            ("elementId", self.element_id),
            ("iri", self.iri),
        ):
            if value is not None:
                result[key] = value
        return result


def _freeze_evidence(evidence: Mapping[str, object]) -> Mapping[str, EvidenceValue]:
    frozen: dict[str, EvidenceValue] = {}
    for key in sorted(evidence):
        value = evidence[key]
        if isinstance(value, (list, tuple)):
            items = tuple(value)
            if not all(isinstance(item, (str, int, bool)) for item in items):
                raise ValueError(f"evidence {key!r} must hold strings, integers or booleans")
            frozen[key] = items
        elif isinstance(value, (str, int, bool)):
            frozen[key] = value
        else:
            raise ValueError(f"evidence {key!r} has an unsupported type {type(value).__name__}")
    return MappingProxyType(frozen)


@dataclass(frozen=True, slots=True, kw_only=True)
class Finding:
    """One finding; ``kind`` is absent exactly for the categories ``parse`` and ``internal``."""

    rule_id: str
    rule_version: str
    title: str
    message: str
    category: Category
    severity: Severity
    location: FindingLocation
    rationale: str
    fix_hint: str
    kind: Kind | None = None
    sources: tuple[str, ...] = ()
    evidence: Mapping[str, EvidenceValue] = field(
        default_factory=lambda: MappingProxyType({}), hash=False
    )

    def __post_init__(self) -> None:
        if self.category not in CATEGORIES:
            raise ValueError(f"unknown category: {self.category!r}")
        if self.severity not in SEVERITIES:
            raise ValueError(f"unknown severity: {self.severity!r}")
        reserved = self.category in ("parse", "internal")
        if reserved != (self.kind is None):
            raise ValueError("kind is absent exactly for the categories parse and internal")
        if self.kind is not None and self.kind not in KINDS:
            raise ValueError(f"unknown kind: {self.kind!r}")
        if self.rule_id in RESERVED_RULE_IDS and RESERVED_RULE_IDS[self.rule_id] != self.category:
            expected = RESERVED_RULE_IDS[self.rule_id]
            raise ValueError(f"reserved rule {self.rule_id} has category {expected}")
        for name in ("rule_id", "rule_version", "title", "message", "rationale", "fix_hint"):
            if not getattr(self, name):
                raise ValueError(f"{name} must be non-empty")
        object.__setattr__(self, "evidence", _freeze_evidence(self.evidence))

    @classmethod
    def reserved(
        cls,
        rule_id: str,
        *,
        title: str,
        message: str,
        severity: Severity,
        location: FindingLocation,
        rationale: str,
        fix_hint: str,
        evidence: Mapping[str, EvidenceValue] | None = None,
    ) -> Finding:
        """A finding with a reserved rule ID; category and version come from the reserved table."""
        if rule_id not in RESERVED_RULE_IDS:
            raise ValueError(f"not a reserved rule ID: {rule_id!r}")
        return cls(
            rule_id=rule_id,
            rule_version=RESERVED_RULE_VERSION,
            title=title,
            message=message,
            category=RESERVED_RULE_IDS[rule_id],
            severity=severity,
            location=location,
            rationale=rationale,
            fix_hint=fix_hint,
            evidence=evidence if evidence is not None else {},
        )

    def to_json(self) -> dict[str, object]:
        """The finding object of the findings JSON, without ``findingId`` and ``suppressed``."""
        result: dict[str, object] = {
            "ruleId": self.rule_id,
            "ruleVersion": self.rule_version,
            "title": self.title,
            "message": self.message,
            "category": self.category,
            "severity": self.severity,
            "location": self.location.to_json(),
            "rationale": self.rationale,
            "fixHint": self.fix_hint,
            "sources": list(self.sources),
            "evidence": {
                key: list(value) if isinstance(value, tuple) else value
                for key, value in self.evidence.items()
            },
        }
        if self.kind is not None:
            result["kind"] = self.kind
        return result
