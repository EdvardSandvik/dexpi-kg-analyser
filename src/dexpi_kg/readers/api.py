"""``read_file``: the one entry point that turns a path into a :class:`ReadResult`.

It runs the guards (stage 0), sniffs the file (stage 1), selects a reader and lets it run stages 2
to 4 (decision record 0008). It never raises on bad input: every failure becomes a finding with a
reserved rule identifier. An unexpected exception inside a reader becomes a ``parse`` finding with
the evidence ``internalError`` so that the run continues (NFR-ROB-001).
"""

from __future__ import annotations

from pathlib import Path

from dexpi_kg.model.read_result import ReaderContext, ReadResult
from dexpi_kg.readers.diagnostics import parse_finding, unsupported_version_finding
from dexpi_kg.readers.registry import READERS, ReaderSpec, select
from dexpi_kg.readers.sniff import PROTEUS_ROOT, SourceSignature, sniff
from dexpi_kg.readers.xmlsafe import classify_error


def default_context(path: Path, root: Path | None = None) -> ReaderContext:
    """A context for ``path``: the source file is relative to ``root`` (default: its folder)."""
    base = root if root is not None else path.parent
    try:
        relative = path.resolve().relative_to(base.resolve()).as_posix()
    except ValueError:
        relative = path.name
    return ReaderContext(document_key=relative, source_file=relative)


def read_file(
    path: Path,
    context: ReaderContext | None = None,
    readers: tuple[ReaderSpec, ...] = READERS,
) -> ReadResult:
    """Read one file; see the module docstring."""
    ctx = context if context is not None else default_context(path)
    file = ctx.source_file
    guard = _guard(path, ctx)
    if guard is not None:
        return guard
    signature = sniff(path)
    if signature.root is None or signature.failure is not None:
        failure = signature.failure or classify_error(ValueError("no root element"))
        return ReadResult(
            reader_id=None,
            status="failed",
            findings=(
                parse_finding(
                    file=file,
                    message=failure.message,
                    line=failure.line,
                    column=failure.column,
                    reason=failure.reason,
                ),
            ),
        )
    spec = select(signature, readers)
    if spec is None:
        return _unsupported(file, signature)
    try:
        return spec.factory().read(path, signature, ctx)
    except Exception as error:  # reader defect: keep the run going (NFR-ROB-001)
        return ReadResult(
            reader_id=spec.id,
            status="failed",
            findings=(
                parse_finding(
                    file=file,
                    message=f"The reader failed unexpectedly: {type(error).__name__}.",
                    reason="internalError",
                    evidence={"exception": type(error).__name__},
                ),
            ),
        )


def _guard(path: Path, ctx: ReaderContext) -> ReadResult | None:
    file = ctx.source_file
    try:
        if not path.is_file():
            message, reason = "The path is not a readable regular file.", "unreadable"
        elif path.stat().st_size > ctx.max_file_bytes:
            message = f"The file is larger than the limit of {ctx.max_file_bytes} bytes."
            reason = "tooLarge"
        else:
            return None
    except OSError as error:
        message, reason = f"The file cannot be read: {error.strerror or error}", "unreadable"
    return ReadResult(
        reader_id=None,
        status="failed",
        findings=(parse_finding(file=file, message=message, reason=reason),),
    )


def _unsupported(file: str, signature: SourceSignature) -> ReadResult:
    if signature.root == PROTEUS_ROOT:
        if signature.schema_version is None:
            reason = "missingVersionMarker"
            message = (
                "The file is a Proteus plant model but PlantInformation has no SchemaVersion "
                "(or has no PlantInformation), so the DEXPI version is unknown."
            )
        else:
            reason = "unknownSchemaVersion"
            message = (
                f"SchemaVersion {signature.schema_version!r} is not read. Supported: 4.1 and "
                "4.1.1 (DEXPI 1.3), 4.2 and 4.2.0 (DEXPI 1.4), and a further patch level of one "
                "of these (for example 4.2.1)."
            )
    else:
        reason = "notDexpi"
        message = f"The root element {signature.root!r} is not a DEXPI root (PlantModel or Model)."
    evidence = {"root": signature.root or ""}
    if signature.schema_version is not None:
        evidence["schemaVersion"] = signature.schema_version
    if signature.application_version is not None:
        evidence["applicationVersion"] = signature.application_version
    finding = unsupported_version_finding(
        file=file, message=message, reason=reason, evidence=evidence
    )
    return ReadResult(reader_id=None, status="unsupported-version", findings=(finding,))
