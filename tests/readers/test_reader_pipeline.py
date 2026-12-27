# ruff: noqa: PT018
"""Sniffing, safe parsing, schema handling, the registry and the entry point."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest
from lxml import etree

from conftest import (
    BROKEN_DIRECTORY,
    FIXTURES,
    PUBLIC_DIRECTORY,
    ROOT,
    SYNTHETIC_DIRECTORY,
    XSD_CACHE,
    context_for,
    read_body,
    read_fixture,
    requires_xsd,
    write_plant,
)
from dexpi_kg.model import ReaderContext, ReadResult
from dexpi_kg.readers import (
    READERS,
    ReaderSpec,
    default_context,
    read_file,
    select,
    sniff,
    xmlsafe,
    xsd,
)
from dexpi_kg.readers.dexpi_xml.reader import DexpiXmlReader
from dexpi_kg.readers.sniff import SourceSignature

SRC = ROOT / "src" / "dexpi_kg"
REFERENCE_2 = FIXTURES / "public" / "dexpi-2.0.1" / "reference_pid.xml"


# ------------------------------------------------------------------------------- sniffing


@pytest.mark.parametrize(
    ("path", "schema", "application"),
    [
        (PUBLIC_DIRECTORY / "E06V01-VER.EX01.xml", "4.1.1", "1.3.1"),
        (SYNTHETIC_DIRECTORY / "dexpi-1.3" / "complete-plant-schema-4.1.xml", "4.1", "1.3"),
        (SYNTHETIC_DIRECTORY / "dexpi-1.4" / "complete-plant.xml", "4.2", "1.4"),
    ],
)
def test_sniff_reads_the_header(path: Path, schema: str, application: str) -> None:
    signature = sniff(path)
    assert signature.root == "PlantModel" and signature.has_plant_information
    assert (signature.schema_version, signature.application_version) == (schema, application)
    assert signature.failure is None


def test_sniff_dexpi_xml_collects_the_import_hints() -> None:
    signature = sniff(REFERENCE_2)
    assert signature.root == "Model"
    assert all("2.0.1" in source for source in signature.import_sources)
    assert signature.import_sources


def test_sniff_missing_marker_and_foreign_root() -> None:
    marker = sniff(BROKEN_DIRECTORY / "missing-version-marker.xml")
    assert marker.root == "PlantModel" and marker.schema_version is None
    assert sniff(BROKEN_DIRECTORY / "not-proteus.xml").root == "Invoice"


@pytest.mark.parametrize("name", ["empty.xml", "binary.xml", "not-xml.xml"])
def test_sniff_never_raises_on_unreadable_files(name: str) -> None:
    signature = sniff(BROKEN_DIRECTORY / name)
    assert signature.root is None and signature.failure is not None


def test_sniff_reports_a_read_error_near_the_start_without_a_root() -> None:
    # since lxml 6.2, an error in the first piece read hides the elements before it
    signature = sniff(BROKEN_DIRECTORY / "invalid-utf8.xml")
    assert signature.root is None and signature.failure is not None
    assert signature.failure.reason == "encoding"
    assert signature.failure.line == 4


def test_sniff_keeps_a_read_error_that_hides_the_header(tmp_path: Path) -> None:
    path = tmp_path / "late-error.xml"
    path.write_bytes(b"<PlantModel><!--" + b"x" * 200_000 + b"--><A B='\xff'/></PlantModel>")
    signature = sniff(path)
    assert signature.root == "PlantModel" and signature.failure is not None
    assert signature.failure.reason == "encoding"


def test_sniff_a_missing_file(tmp_path: Path) -> None:
    signature = sniff(tmp_path / "absent.xml")
    assert signature.root is None and signature.failure is not None
    assert signature.failure.reason == "unreadable"


def test_sniff_reads_only_the_start_of_a_large_file(tmp_path: Path) -> None:
    path = write_plant(tmp_path, "<Equipment ID='a'/>" * 20_000)
    assert sniff(path).schema_version == "4.2"


# ------------------------------------------------------------------------------ safe parsing


def test_only_the_safe_module_calls_a_parser() -> None:
    """Decision record 0008, section 3: lint-by-test."""
    pattern = re.compile(r"XMLParser\(|etree\.(parse|fromstring|XML|iterparse)\(|\biterparse\(")
    offenders = [
        str(path.relative_to(ROOT))
        for path in sorted(SRC.rglob("*.py"))
        if path.name != "xmlsafe.py" and pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert offenders == []


def test_the_safe_parser_options() -> None:
    parser = xmlsafe.safe_parser()
    tree = etree.fromstring(b"<!DOCTYPE a [<!ENTITY e 'x'>]><a>&e;</a>", parser)
    assert tree.text is None  # the entity reference is not expanded


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (UnicodeDecodeError("utf-8", b"\xff", 0, 1, "bad"), "encoding"),
        (MemoryError(), "memory"),
        (PermissionError(13, "Permission denied"), "unreadable"),
        (OSError("Invalid bytes in character encoding"), "encoding"),
        (etree.LxmlError("x"), "notWellFormed"),
        (ValueError("x"), "notWellFormed"),
    ],
)
def test_error_classification(error: BaseException, reason: str) -> None:
    assert xmlsafe.classify_error(error).reason == reason


# --------------------------------------------------------------------------------- schemas


@requires_xsd
@pytest.mark.parametrize(("version", "patched"), [("4.1", False), ("4.1.1", True), ("4.2", True)])
def test_schema_compiles_with_the_in_memory_patch(version: str, patched: bool) -> None:
    path = xsd.locate_schema(version, version, ReaderContext(document_key="k", source_file="k"))
    assert path is not None
    compiled = xsd.compile_schema(path)
    assert isinstance(compiled, xsd.CompiledSchema)
    assert compiled.patched is patched
    assert hashlib.sha256(path.read_bytes()).hexdigest() == compiled.sha256
    assert xsd.compile_schema(path) is compiled  # compiled once, then cached


@requires_xsd
def test_schema_files_are_matched_by_their_fixed_version_not_by_name() -> None:
    found = {p: xsd.declared_schema_version(p) for p in sorted(XSD_CACHE.rglob("*.xsd"))}
    assert sorted(v for v in found.values() if v) == ["4.1", "4.1.1", "4.2"]


@requires_xsd
def test_each_file_is_validated_only_against_its_declared_version(tmp_path: Path) -> None:
    result = read_fixture(SYNTHETIC_DIRECTORY / "dexpi-1.4" / "complete-plant.xml")
    assert result.xsd.schema_version == "4.2" and result.xsd.violations == ()
    text = (SYNTHETIC_DIRECTORY / "dexpi-1.4" / "complete-plant.xml").read_text(encoding="utf-8")
    path = tmp_path / "plant.xml"
    path.write_text(text.replace('SchemaVersion="4.2"', 'SchemaVersion="4.2.0"'), encoding="utf-8")
    result = read_file(path, context_for(path))
    assert result.reader_id == "proteus-1.4" and result.xsd.schema_version == "4.2.0"
    # the fixed-value error on SchemaVersion is dropped for a value of the schema's own family
    # (user decision of 2026-10-12); every other error would remain
    assert result.xsd.violations == ()
    assert result.version_note is None


@requires_xsd
def test_violation_list_is_capped_with_a_summary_record(tmp_path: Path) -> None:
    body = "".join(f"<Equipment ID='e{i}' Bad='x'/>" for i in range(5))
    result = read_body(tmp_path, body, max_xsd_violations=2)
    assert len(result.xsd.violations) == 3
    assert result.xsd.violations[-1].domain_code == "OMITTED"
    assert result.xsd.violations[0].line is not None


def test_xsd_unavailable_gives_one_finding_and_the_model(
    tmp_path: Path, no_default_schemas: None
) -> None:
    result = read_body(tmp_path, "<Equipment ID='a'/>")
    assert result.status == "ok" and result.model is not None
    (finding,) = result.findings
    assert finding.rule_id == "xsd-unavailable"
    assert finding.evidence["schemaVersion"] == "4.2" and finding.evidence["reason"] == "notFound"
    assert result.xsd.status == "unavailable"


def test_a_schema_that_does_not_compile_is_unavailable(
    tmp_path: Path, no_default_schemas: None
) -> None:
    broken = tmp_path / "xsd" / "bad.xsd"
    broken.parent.mkdir()
    broken.write_text(
        '<xsd:schema xmlns:xsd="http://www.w3.org/2001/XMLSchema">'
        '<xsd:element name="PlantModel"><xsd:complexType><xsd:attribute name="SchemaVersion" '
        'fixed="4.2"/><xsd:badTag/></xsd:complexType></xsd:element></xsd:schema>',
        encoding="utf-8",
    )
    result = read_body(tmp_path, "<Equipment ID='a'/>", xsd_dir=broken.parent)
    (finding,) = result.findings
    assert finding.rule_id == "xsd-unavailable" and finding.evidence["reason"] == "compileFailed"
    assert result.model is not None


def test_a_configured_schema_path_wins(tmp_path: Path, no_default_schemas: None) -> None:
    context = ReaderContext(document_key="k", source_file="k", xsd_paths={"4.2": tmp_path / "x"})
    assert xsd.locate_schema("4.2", "4.2", context) is None  # the file does not exist
    (tmp_path / "x").write_text("<a/>", encoding="utf-8")
    assert xsd.locate_schema("4.2", "4.2", context) == tmp_path / "x"
    monkey_env = {xsd.XSD_DIR_ENVIRONMENT: str(tmp_path)}
    plain = ReaderContext(document_key="k", source_file="k")
    assert xsd.locate_schema("4.2", "4.2", plain, environ=monkey_env) is None


def test_canonical_xpath_adds_the_missing_positions() -> None:
    assert xsd.canonical_xpath("/PlantModel/Equipment[2]/Nozzle") == (
        "/PlantModel[1]/Equipment[2]/Nozzle[1]"
    )
    assert xsd.canonical_xpath("/a/b/@c") == "/a[1]/b[1]/@c"
    assert xsd.canonical_xpath(None) is None and xsd.canonical_xpath("") is None


# ---------------------------------------------------------------------------------- registry


def test_the_registry_holds_exactly_three_readers_in_order() -> None:
    assert [spec.id for spec in READERS] == ["proteus-1.3", "proteus-1.4", "dexpi-xml-2"]
    assert [spec.file_format for spec in READERS] == ["proteusXml", "proteusXml", "dexpiXml"]


@pytest.mark.parametrize(
    ("schema", "expected"),
    [
        ("4.1", "proteus-1.3"),
        ("4.1.1", "proteus-1.3"),
        ("4.2", "proteus-1.4"),
        ("4.2.0", "proteus-1.4"),
        ("4.2.1", "proteus-1.4"),  # a further patch level of a known value (decision 2026-10-12)
        ("4.1.2", "proteus-1.3"),
        ("4.1.1.3", "proteus-1.3"),
        ("4.0.1", None),
        ("4.10", None),
        ("4.3", None),
        ("4.01", None),
        ("4.2a", None),
        ("4", None),
        ("", None),
        (None, None),
    ],
)
def test_selection_by_schema_version(schema: str | None, expected: str | None) -> None:
    spec = select(SourceSignature(root="PlantModel", schema_version=schema))
    assert (spec.id if spec else None) == expected


def test_selection_by_root() -> None:
    assert select(SourceSignature(root="Model")).id == "dexpi-xml-2"  # type: ignore[union-attr]
    assert select(SourceSignature(root="Invoice")) is None
    assert select(SourceSignature(root=None)) is None


def test_the_2x_reader_reads_the_reference_pid() -> None:
    """The registered DEXPI XML reader replaces the v1 stub (FR-ING-014)."""
    result = read_file(REFERENCE_2, context_for(REFERENCE_2))
    assert result.status == "ok" and result.model is not None
    assert result.reader_id == "dexpi-xml-2"
    assert result.document is not None and result.document.dexpi_version == "2.0"


def test_a_test_only_reader_registers_without_changing_the_1x_code(tmp_path: Path) -> None:
    """FR-ING-006 and FR-ING-014: pass an extended tuple; no module changes."""
    modules = [
        *sorted((SRC / "readers" / "proteus").glob("*.py")),
        *sorted((SRC / "readers" / "dexpi_xml").glob("*.py")),
        SRC / "readers" / "registry.py",
    ]
    before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in modules}

    class TestReader:
        def read(
            self, path: Path, signature: SourceSignature, context: ReaderContext
        ) -> ReadResult:
            return ReadResult(reader_id="test-2", status="unsupported-version")

    extra = ReaderSpec(
        id="test-2",
        file_format="dexpiXml",
        accepts=lambda s: s.root == "Model",
        factory=TestReader,
    )
    registry = (extra, *READERS)
    assert select(SourceSignature(root="Model"), registry) is extra  # type: ignore[arg-type]
    result = read_file(REFERENCE_2, context_for(REFERENCE_2), registry)
    assert result.reader_id == "test-2"
    old = read_fixture(SYNTHETIC_DIRECTORY / "dexpi-1.3" / "complete-plant.xml")
    new = read_fixture(SYNTHETIC_DIRECTORY / "dexpi-1.4" / "complete-plant.xml")
    assert (old.reader_id, new.reader_id) == ("proteus-1.3", "proteus-1.4")
    after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in modules}
    assert before == after
    assert isinstance(registry[-1].factory(), DexpiXmlReader)


# --------------------------------------------------------------------------- entry point


def test_default_context_uses_the_path_relative_to_the_root() -> None:
    path = PUBLIC_DIRECTORY / "E06V01-VER.EX01.xml"
    assert default_context(path).source_file == "E06V01-VER.EX01.xml"
    assert default_context(path, FIXTURES / "public").source_file == "dexpi-1.3/E06V01-VER.EX01.xml"
    assert default_context(path, SYNTHETIC_DIRECTORY).source_file == path.name


def test_read_file_without_a_context() -> None:
    result = read_file(PUBLIC_DIRECTORY / "E06V01-VER.EX01.xml")
    assert result.status == "ok" and result.document is not None
    assert result.document.source_file == "E06V01-VER.EX01.xml"
    assert len(result.document.sha256) == 64


def test_missing_file_and_directory_are_parse_findings(tmp_path: Path) -> None:
    for path in (tmp_path / "absent.xml", tmp_path):
        result = read_file(path, ReaderContext(document_key="x", source_file="x"))
        assert result.status == "failed"
        assert result.findings[0].evidence["reason"] == "unreadable"


def test_file_size_limit(tmp_path: Path) -> None:
    path = write_plant(tmp_path, "<Equipment ID='a'/>")
    result = read_file(path, ReaderContext(document_key="x", source_file="x", max_file_bytes=10))
    assert result.status == "failed" and result.findings[0].evidence["reason"] == "tooLarge"


def test_a_reader_defect_becomes_a_finding_not_an_exception(tmp_path: Path) -> None:
    class Defective:
        def read(
            self, path: Path, signature: SourceSignature, context: ReaderContext
        ) -> ReadResult:
            raise RuntimeError("boom")

    spec = ReaderSpec("bad", "proteusXml", lambda s: True, Defective)
    path = write_plant(tmp_path, "")
    result = read_file(path, context_for(path), (spec,))
    assert result.status == "failed"
    assert result.findings[0].evidence["reason"] == "internalError"
    assert "boom" not in result.findings[0].message
