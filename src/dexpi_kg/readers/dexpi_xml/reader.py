"""The DEXPI XML reader: DEXPI 2.0 and 2.0.1 files to the canonical model (FR-ING-014).

DEXPI 2.x uses its own serialisation, "DEXPI XML" (root ``Model``, generic ``Object``, ``Data``,
``Components`` and ``References`` elements, class names as values of ``type``; spec 2.0.1 section
2.1). This module runs stages 2 to 4 of decision record 0008 for such a file: hash, safe parse,
schema validation against the vendored 2.0.1 schema, and the mapping by
:class:`~dexpi_kg.readers.dexpi_xml.mapper.DexpiXmlMapper`. It changes no 1.x module (decision
record 0003, amendment of 2026-12-19, which also lists the assumptions R-01 to R-16).

**Version (R-01, R-02).** The version-family label is ``2.0`` for DEXPI 2.0 and 2.0.1. The exact
release is read from the ``Import@source`` addresses of the Core and Plant models
(``https://data.dexpi.org/models/2.0.1/Plant.xml``) and kept as ``DexpiModel.schema_version``.
A release of another family (for example ``3.0``) gives ``unsupported-version``; a further patch
level (``2.0.2``) or no recognisable import is read as ``2.0`` with a version note. A DEXPI XML
model file (classes, no ``Object``) is not a plant model and gives ``unsupported-version``.
"""

from __future__ import annotations

import re
from importlib import resources
from pathlib import Path

from lxml import etree

from dexpi_kg.model.findings import Finding
from dexpi_kg.model.provenance import DexpiVersion, DocumentProvenance
from dexpi_kg.model.read_result import ReaderContext, ReaderStatus, ReadResult, XsdResult
from dexpi_kg.readers import xsd
from dexpi_kg.readers.coverage import RawXmlView
from dexpi_kg.readers.dexpi_xml.classes import load_class_model
from dexpi_kg.readers.dexpi_xml.imports import load_imports
from dexpi_kg.readers.dexpi_xml.mapper import DexpiXmlMapper
from dexpi_kg.readers.diagnostics import (
    parse_finding,
    unsupported_version_finding,
    xsd_unavailable_finding,
)
from dexpi_kg.readers.elementlines import ElementLines, element_lines
from dexpi_kg.readers.sniff import SourceSignature
from dexpi_kg.readers.xmlsafe import (
    classify_error,
    file_sha256,
    has_document_type,
    parse_document,
)
from dexpi_kg.spec.version_family import known_version_for

READER_ID = "dexpi-xml-2"
#: The version-family label of every file this reader reads (R-01).
DEXPI_VERSION: DexpiVersion = "2.0"
#: The releases of the family that the reader knows exactly; the schema is the same for both.
KNOWN_RELEASES = ("2.0", "2.0.1")
#: The release whose schema is vendored (the 2.0 schema is byte-identical, vendor/dexpi).
SCHEMA_RELEASE = "2.0.1"
SCHEMA_FILE = "DEXPI_XML_Schema_2_0_1.xsd"
_IMPORT = re.compile(r"/models/([0-9][0-9.]*)/(?:Core|Plant)\.xml$")
_MODEL_ELEMENTS = frozenset(
    {"Package", "ConcreteClass", "AbstractClass", "ClassExtension", "Enumeration"}
)


def declared_releases(signature: SourceSignature) -> tuple[str, ...]:
    """The releases named by the Core and Plant imports, in order, each once."""
    found: list[str] = []
    for source in signature.import_sources:
        match = _IMPORT.search(source.strip())
        if match is not None and match.group(1) not in found:
            found.append(match.group(1))
    return tuple(found)


def schema_path(context: ReaderContext) -> Path:
    """The schema file: ``xsd_paths`` entry ``2.0.1`` (or ``2.0``) if configured, else the copy
    in the package (the vendored schema with its entities expanded)."""
    for name in (SCHEMA_RELEASE, DEXPI_VERSION):
        configured = context.xsd_paths.get(name)
        if configured is not None and configured.is_file():
            return configured
    return Path(str(resources.files("dexpi_kg") / "readers" / "dexpi_xml" / "data" / SCHEMA_FILE))


class DexpiXmlReader:
    """The reader of DEXPI XML files (DEXPI 2.0 and 2.0.1)."""

    reader_id = READER_ID

    def read(self, path: Path, signature: SourceSignature, context: ReaderContext) -> ReadResult:
        """Stages 2 to 4 of decision record 0008 for one file; never raises on bad input."""
        file = context.source_file
        releases = declared_releases(signature)
        release, note, refused = self._release(releases, file)
        if refused is not None:
            return ReadResult(
                reader_id=READER_ID, status="unsupported-version", findings=(refused,)
            )
        try:
            sha256 = file_sha256(path)
        except OSError as error:
            failure = classify_error(error)
            return ReadResult(
                reader_id=READER_ID,
                status="failed",
                findings=(
                    parse_finding(file=file, message=failure.message, reason=failure.reason),
                ),
            )
        document = DocumentProvenance(
            source_file=file,
            document_key=context.document_key,
            sha256=sha256,
            dexpi_version=DEXPI_VERSION,
            file_format="dexpiXml",
        )
        try:
            tree = parse_document(path)
        except (etree.LxmlError, OSError, UnicodeError, MemoryError) as error:
            failure = classify_error(error)
            finding = parse_finding(
                file=file,
                message=failure.message,
                line=failure.line,
                column=failure.column,
                reason=failure.reason,
            )
            return ReadResult(
                reader_id=READER_ID, status="failed", document=document, findings=(finding,)
            )
        root = tree.getroot()
        if _is_model_file(root):
            finding = unsupported_version_finding(
                file=file,
                message=(
                    "The file is a DEXPI XML model file (it declares classes and holds no "
                    "objects), not a plant model."
                ),
                reason="dexpiXmlModelFile",
                evidence={"root": signature.root or "", "importSources": signature.import_sources},
            )
            return ReadResult(
                reader_id=READER_ID, status="unsupported-version", findings=(finding,)
            )
        findings: list[Finding] = []
        if has_document_type(tree):
            findings.append(
                parse_finding(
                    file=file,
                    message=(
                        "The file has a document type declaration. It is ignored: entities are "
                        "not resolved and no external file or address is opened."
                    ),
                    severity="minor",
                    line=1,
                    reason="documentTypeIgnored",
                )
            )
        lines = element_lines(path, tree)
        xsd_result = self._validate(tree, release, context, findings, lines)
        imports = load_imports(path, root, load_class_model(), context, lines)
        findings.extend(imports.findings)
        mapper = DexpiXmlMapper(imports.model, document, context, lines, release)
        outcome = mapper.run(root)
        findings.extend(outcome.findings)
        if not outcome.has_engineering_model:
            findings.append(
                parse_finding(
                    file=file,
                    message=(
                        "The file has no Core/EngineeringModel object at the top level, so it "
                        "holds no plant model that the reader can map."
                    ),
                    reason="noEngineeringModel",
                    line=lines.line_of(root),
                )
            )
        status: ReaderStatus = "partial" if any(f.rule_id == "parse" for f in findings) else "ok"
        view = RawXmlView(
            tree=tree, id_index=outcome.id_index, coverage=outcome.coverage, lines=lines
        )
        return ReadResult(
            reader_id=READER_ID,
            status=status,
            document=document,
            model=outcome.model,
            findings=tuple(findings),
            xsd=xsd_result,
            raw_xml=view,
            mapping_coverage=outcome.coverage.unmapped,
            out_of_scope_counts=outcome.coverage.out_of_scope,
            graphics_counts=outcome.coverage.graphics,
            version_note=_join_notes(note, lines.note),
        )

    @staticmethod
    def _release(
        releases: tuple[str, ...], file: str
    ) -> tuple[str | None, str | None, Finding | None]:
        """The release, the version note and, for a refused release, the finding."""
        if not releases:
            return (
                None,
                "No Import of the Core or Plant model names a DEXPI release; the file is read "
                "as DEXPI 2.0 and the exact release is unknown.",
                None,
            )
        known = [known_version_for(release, KNOWN_RELEASES) for release in releases]
        if any(item is None for item in known):
            refused = next(r for r, k in zip(releases, known, strict=True) if k is None)
            finding = unsupported_version_finding(
                file=file,
                message=(
                    f"The file imports the DEXPI models of release {refused!r}. This reader "
                    "reads DEXPI 2.0 and 2.0.1 (and a further patch level of one of them)."
                ),
                reason="unknownDexpiXmlRelease",
                evidence={"releases": releases},
            )
            return None, None, finding
        release = releases[-1]
        notes: list[str] = []
        if len(releases) > 1:
            notes.append(f"The imports name more than one release ({', '.join(releases)}).")
        if release not in KNOWN_RELEASES:
            notes.append(
                f"Release '{release}' is a further patch level of DEXPI 2.0. The file is read as "
                f"that family and validated against the {SCHEMA_RELEASE} schema; the exact "
                "release is unknown."
            )
        return release, " ".join(notes) or None, None

    def _validate(
        self,
        tree: etree._ElementTree,
        release: str | None,
        context: ReaderContext,
        findings: list[Finding],
        lines: ElementLines,
    ) -> XsdResult:
        declared = release or SCHEMA_RELEASE
        file = context.source_file
        compiled = xsd.compile_schema(schema_path(context))
        if isinstance(compiled, xsd.SchemaProblem):
            findings.append(
                xsd_unavailable_finding(
                    file=file,
                    schema_version=declared,
                    reason=compiled.reason,
                    detail=compiled.detail,
                )
            )
            return XsdResult(status="unavailable", schema_version=declared)
        try:
            return xsd.validate(
                tree, compiled, declared, max_violations=context.max_xsd_violations, lines=lines
            )
        except etree.LxmlError as error:  # pragma: no cover - libxml2 does not stop on valid input
            findings.append(
                xsd_unavailable_finding(
                    file=file,
                    schema_version=declared,
                    reason="validationFailed",
                    detail=f"The schema validator stopped: {error}",
                )
            )
            return XsdResult(status="unavailable", schema_version=declared)


def _is_model_file(root: etree._Element) -> bool:
    """Whether a ``Model`` declares classes and holds no object (a DEXPI XML model file)."""
    tags = {child.tag for child in root if isinstance(child.tag, str)}
    return bool(tags & _MODEL_ELEMENTS) and "Object" not in tags


def _join_notes(*notes: str | None) -> str | None:
    present = [note for note in notes if note]
    return " ".join(present) if present else None


def make_reader() -> DexpiXmlReader:
    """The DEXPI XML reader."""
    return DexpiXmlReader()
