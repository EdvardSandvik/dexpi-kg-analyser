"""What a reader receives and returns (decision record 0003; stages of decision record 0008)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Literal, get_args

from dexpi_kg.model.canonical import CanonicalModel
from dexpi_kg.model.findings import READER_RULE_IDS, Finding
from dexpi_kg.model.provenance import DocumentProvenance

ReaderStatus = Literal["ok", "partial", "failed", "unsupported-version"]
"""Per-file reader status of the findings JSON (``skipped`` is set by the orchestration)."""
XsdStatus = Literal["validated", "unavailable", "skipped"]

READER_STATUSES: tuple[str, ...] = get_args(ReaderStatus)
XSD_STATUSES: tuple[str, ...] = get_args(XsdStatus)


@dataclass(frozen=True, slots=True, kw_only=True)
class ReaderContext:
    """The reader-relevant part of the effective configuration.

    Limits are provisional defaults (NFR-ROB-002, decision record 0008); ``max_depth`` ``None``
    means the parser's own limit. ``xsd_paths`` maps a ``SchemaVersion`` to a schema file.

    Three limits of the DEXPI XML reader are not settings of the configuration file (decision
    record 0003, amendment, R-17a and R-08b); they keep their defaults unless a caller sets them:
    ``max_extension_imports``, the extension models read per file; ``max_import_bytes``, their
    total size in bytes; ``max_unresolved_references``, the unresolved-reference records kept
    per file (one finding counts the rest).
    """

    document_key: str
    source_file: str
    max_file_bytes: int = 500_000_000
    max_xsd_violations: int = 1000
    max_depth: int | None = None
    max_extension_imports: int = 16
    max_import_bytes: int = 100_000_000
    max_unresolved_references: int = 10_000
    xsd_paths: Mapping[str, Path] = field(default_factory=lambda: MappingProxyType({}), hash=False)
    xsd_dir: Path | None = None

    def __post_init__(self) -> None:
        paths = dict(sorted(self.xsd_paths.items()))
        object.__setattr__(self, "xsd_paths", MappingProxyType(paths))


@dataclass(frozen=True, slots=True, kw_only=True)
class XsdViolation:
    """One raw schema-validation error (decision record 0008, stage 3)."""

    line: int | None
    path: str | None
    message: str
    domain_code: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class XsdResult:
    """Outcome of schema validation; the violations become findings in rule category A."""

    status: XsdStatus
    violations: tuple[XsdViolation, ...] = ()
    schema_version: str | None = None
    xsd_sha256: str | None = None

    def __post_init__(self) -> None:
        if self.status not in XSD_STATUSES:
            raise ValueError(f"unknown XSD status: {self.status!r}")
        if self.status != "validated" and self.violations:
            raise ValueError("violations exist only for a validated file")


@dataclass(frozen=True, slots=True, kw_only=True)
class ReadResult:
    """The result of reading one file.

    ``model`` is ``None`` when no model could be built; ``document`` is ``None`` when no DEXPI
    version was detected. ``raw_xml`` is the opaque raw-XML view for the category A rules; the model
    package does not know its type (FR-MOD-001). ``mapping_coverage`` counts unmapped element names
    (FR-ING-011). ``out_of_scope_counts`` counts, per entry name of the schema's ``out_of_scope``
    section (for example ``shapeCatalogue``), the skipped elements: each out-of-scope element and
    all its descendants. Skipped elements are not counted in ``mapping_coverage``.
    ``graphics_counts`` counts the graphics elements per element name; graphics are
    neither mapped nor unmapped. ``version_note`` is set when the declared ``SchemaVersion`` is a
    further patch level of a known one (for example 4.2.1): the file is read as that family and the
    exact release is unknown. It is a note in the file's entry of the report, not a finding.
    """

    reader_id: str | None
    status: ReaderStatus
    document: DocumentProvenance | None = None
    model: CanonicalModel | None = None
    findings: tuple[Finding, ...] = ()
    xsd: XsdResult = field(default_factory=lambda: XsdResult(status="skipped"))
    raw_xml: object | None = field(default=None, compare=False, hash=False)
    mapping_coverage: Mapping[str, int] = field(
        default_factory=lambda: MappingProxyType({}), hash=False
    )
    out_of_scope_counts: Mapping[str, int] = field(
        default_factory=lambda: MappingProxyType({}), hash=False
    )
    graphics_counts: Mapping[str, int] = field(
        default_factory=lambda: MappingProxyType({}), hash=False
    )
    version_note: str | None = None

    def __post_init__(self) -> None:
        if self.status not in READER_STATUSES:
            raise ValueError(f"unknown reader status: {self.status!r}")
        if self.model is not None and self.model.document != self.document:
            raise ValueError("the model's document must be the result's document")
        for finding in self.findings:
            if finding.rule_id not in READER_RULE_IDS:
                raise ValueError(f"a reader may not emit rule {finding.rule_id!r}")
        for name in ("mapping_coverage", "out_of_scope_counts", "graphics_counts"):
            counts: Mapping[str, int] = getattr(self, name)
            if any(count < 0 for count in counts.values()):
                raise ValueError(f"{name} counts must not be negative")
            object.__setattr__(self, name, MappingProxyType(dict(sorted(counts.items()))))
