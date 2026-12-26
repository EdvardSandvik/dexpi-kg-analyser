"""Provenance records (architecture decision record 0007, sections 1 to 3).

Every element carries an :class:`ElementProvenance`, which points to the one shared
:class:`DocumentProvenance` of its input file. The run-level :class:`BuildInfo` is held once by the
knowledge graph. The mapping from these fields to the schema's provenance properties is
:data:`PROVENANCE_PROPERTY_FIELDS`.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, get_args

DexpiVersion = Literal["1.3", "1.4", "2.0"]
"""DEXPI version-family label (schema enumeration ``dexpiVersion``, decision record 0003).

``2.0`` is the DEXPI XML family; it covers DEXPI 2.0 and 2.0.1, as ``1.3`` covers 1.3 and 1.3.1.
"""
FileFormat = Literal["proteusXml", "dexpiXml", "unknown"]
"""Serialisation family (schema enumeration ``fileFormat``)."""

DEXPI_VERSIONS: tuple[str, ...] = get_args(DexpiVersion)
FILE_FORMATS: tuple[str, ...] = get_args(FileFormat)

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_WINDOWS_DRIVE = re.compile(r"^[A-Za-z]:")
_TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_EPOCH = re.compile(r"^[0-9]+$")


@dataclass(frozen=True, slots=True, kw_only=True)
class DocumentProvenance:
    """The document-level provenance of one input file; also the source document record.

    ``source_file`` is the path relative to the input root with ``/`` separators (never absolute,
    for determinism); ``document_key`` is the key from which all identifiers of the document are
    derived (decision record 0005, section 2); ``sha256`` is the lower-case hexadecimal digest of
    the file's bytes.
    """

    source_file: str
    document_key: str
    sha256: str
    dexpi_version: DexpiVersion
    file_format: FileFormat

    def __post_init__(self) -> None:
        if not self.source_file or not self.document_key:
            raise ValueError("source_file and document_key must be non-empty")
        if (
            self.source_file.startswith("/")
            or "\\" in self.source_file
            or _WINDOWS_DRIVE.match(self.source_file)
        ):
            raise ValueError(f"source_file must be relative: {self.source_file!r}")
        if not _SHA256.match(self.sha256):
            raise ValueError("sha256 must be 64 lower-case hexadecimal characters")
        if self.dexpi_version not in DEXPI_VERSIONS:
            raise ValueError(f"unknown DEXPI version label: {self.dexpi_version!r}")
        if self.file_format not in FILE_FORMATS:
            raise ValueError(f"unknown file format: {self.file_format!r}")


SourceDocument = DocumentProvenance
"""The schema class ``SourceDocument`` is represented by the document provenance record."""


@dataclass(frozen=True, slots=True, kw_only=True)
class ElementProvenance:
    """The element-level provenance of one model element or one reference.

    ``xpath`` is the canonical absolute XPath with a positional predicate on every step, ending in
    an ``@Name`` step for an attribute (decision record 0007, section 1); ``line`` is the start line
    of the source element when the parser gives one; ``element_type`` is the element name.
    """

    document: DocumentProvenance
    xpath: str
    element_id: str | None = None
    line: int | None = None
    element_type: str | None = None

    def __post_init__(self) -> None:
        if not self.xpath.startswith("/"):
            raise ValueError(f"xpath must be absolute: {self.xpath!r}")
        if self.line is not None and self.line < 1:
            raise ValueError("line numbers count from 1")
        if self.element_id == "":
            raise ValueError("element_id must be None or non-empty")


@dataclass(frozen=True, slots=True, kw_only=True)
class BuildInfo:
    """Run-level provenance, held once per run (decision record 0007, section 3)."""

    analyser_version: str
    schema_version: str
    config_hash: str
    build_timestamp: str | None = None

    def __post_init__(self) -> None:
        if self.build_timestamp is not None and not _TIMESTAMP.match(self.build_timestamp):
            raise ValueError("build_timestamp must have the form YYYY-MM-DDThh:mm:ssZ")


#: Schema provenance property name -> (record, field). ``document`` is the DocumentProvenance,
#: ``element`` the ElementProvenance and ``build`` the BuildInfo.
PROVENANCE_PROPERTY_FIELDS: Mapping[str, tuple[str, str]] = {
    "sourceFile": ("document", "source_file"),
    "dexpiVersion": ("document", "dexpi_version"),
    "sourceElementId": ("element", "element_id"),
    "sourceXpath": ("element", "xpath"),
    "sourceLine": ("element", "line"),
    "sourceElementType": ("element", "element_type"),
    "analyserVersion": ("build", "analyser_version"),
    "buildTimestamp": ("build", "build_timestamp"),
}


class BuildTimestampError(ValueError):
    """A malformed ``SOURCE_DATE_EPOCH``: a configuration error (exit code 2)."""


def resolve_build_timestamp(
    *,
    enabled: bool,
    environ: Mapping[str, str],
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> str | None:
    """Return the one build timestamp of a run (decision record 0007, section 2).

    ``None`` when timestamps are disabled. Otherwise ``SOURCE_DATE_EPOCH`` when it is set (an ASCII
    integer number of seconds, not negative), else the clock truncated to whole seconds, as UTC in
    the form ``YYYY-MM-DDThh:mm:ssZ``.
    """
    if not enabled:
        return None
    raw = environ.get("SOURCE_DATE_EPOCH")
    if raw is not None:
        if not _EPOCH.match(raw):
            raise BuildTimestampError(f"SOURCE_DATE_EPOCH is not a non-negative integer: {raw!r}")
        try:
            moment = datetime.fromtimestamp(int(raw), tz=UTC)
        except (OverflowError, OSError, ValueError) as exc:
            raise BuildTimestampError(f"SOURCE_DATE_EPOCH is out of range: {raw!r}") from exc
    else:
        moment = now().astimezone(UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")
