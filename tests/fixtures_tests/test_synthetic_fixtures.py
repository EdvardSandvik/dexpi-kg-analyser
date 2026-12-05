"""Checks on the synthetic and broken fixtures: listed files exist, synthetic files are valid."""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from lxml import etree

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
SYNTHETIC = FIXTURES / "synthetic"
BROKEN = FIXTURES / "broken"
XSD_CACHE = Path(__file__).resolve().parents[2] / ".cache" / "proteus-xsd"
XSD_NAMESPACE = {"x": "http://www.w3.org/2001/XMLSchema"}
PARSER = etree.XMLParser(resolve_entities=False, no_network=True)

ROW_FILE = re.compile(r"^\|\s*`([^`]+)`\s*\|", re.MULTILINE)


def listed_files(folder: Path) -> list[str]:
    """File names (relative to the folder) in the first column of the README tables."""
    text = (folder / "README.md").read_text(encoding="utf-8")
    return ROW_FILE.findall(text)


def actual_files(folder: Path) -> list[str]:
    return sorted(str(path.relative_to(folder)) for path in folder.rglob("*.xml") if path.is_file())


def compile_schema(version: str) -> etree.XMLSchema:
    """Compile a cached Proteus schema with the in-memory `Symbol` patch (proteus-xsd-spike.md)."""
    files = sorted((XSD_CACHE / version).glob("*.xsd"))
    if not files:
        pytest.skip(f"Proteus {version} schema not in {XSD_CACHE}; run `make xsd`")
    document = etree.parse(str(files[0]))
    for node in document.xpath(
        "//x:element[@name='InformationFlow']//x:element[@ref='Symbol']",
        namespaces=XSD_NAMESPACE,
    ):
        node.getparent().remove(node)
    return etree.XMLSchema(document)


def header(path: Path) -> etree._Element:
    root = etree.parse(str(path), PARSER).getroot()
    info = root.find("PlantInformation")
    assert info is not None
    return info


SYNTHETIC_FILES = actual_files(SYNTHETIC)
BROKEN_FILES = actual_files(BROKEN)


@pytest.mark.parametrize("folder", [SYNTHETIC, BROKEN], ids=["synthetic", "broken"])
def test_readme_lists_exactly_the_files_present(folder: Path) -> None:
    listed = listed_files(folder)
    assert len(listed) == len(set(listed)), "a file is listed twice"
    for name in listed:
        assert (folder / name).is_file(), f"{name} is listed in README.md but missing"
    assert sorted(listed) == actual_files(folder), "README.md and the folder disagree"


def test_fixture_counts() -> None:
    assert len(SYNTHETIC_FILES) >= 12
    assert len(BROKEN_FILES) >= 13


@pytest.mark.parametrize("name", SYNTHETIC_FILES)
def test_synthetic_file_is_well_formed_and_declares_its_version(name: str) -> None:
    info = header(SYNTHETIC / name)
    if name.startswith("dexpi-1.4/"):
        assert info.get("SchemaVersion") == "4.2"
        assert info.get("ApplicationVersion") == "1.4"
    else:
        assert info.get("SchemaVersion") in {"4.1", "4.1.1"}
        assert info.get("ApplicationVersion") == "1.3"


@pytest.mark.parametrize("name", SYNTHETIC_FILES)
def test_synthetic_file_validates_against_its_schema(name: str) -> None:
    schema = compile_schema(header(SYNTHETIC / name).get("SchemaVersion", ""))
    document = etree.parse(str(SYNTHETIC / name), PARSER)
    assert schema.validate(document), [str(e) for e in schema.error_log]


@pytest.mark.parametrize("name", SYNTHETIC_FILES)
def test_synthetic_file_has_unique_ids_and_resolvable_references(name: str) -> None:
    root = etree.parse(str(SYNTHETIC / name), PARSER).getroot()
    ids = [e.get("ID") for e in root.iter() if e.get("ID") is not None]
    assert len(ids) == len(set(ids))
    known = set(ids)
    for element in root.iter("Association"):
        assert element.get("ItemID") in known
    for element in root.iter("Connection"):
        assert element.get("FromID") in known
        assert element.get("ToID") in known


def tags(name: str) -> set[str]:
    root = etree.parse(str(SYNTHETIC / name), PARSER).getroot()
    return {e.tag for e in root.iter() if isinstance(e.tag, str)}


def classes(path: str) -> set[str]:
    root = etree.parse(str(SYNTHETIC / path), PARSER).getroot()
    return {e.get("ComponentClass", "") for e in root.iter() if e.get("ComponentClass")}


def test_synthetic_dexpi_1_4_covers_every_entity_kind() -> None:
    covered: set[str] = set()
    all_classes: set[str] = set()
    for name in SYNTHETIC_FILES:
        if name.startswith("dexpi-1.4/"):
            covered |= tags(name)
            all_classes |= classes(name)
    assert {
        "MetaData",
        "PlantStructureItem",
        "Drawing",
        "Equipment",
        "Nozzle",
        "PipingNetworkSystem",
        "PipingNetworkSegment",
        "PipingComponent",
        "PropertyBreak",
        "PipeOffPageConnector",
        "CenterLine",
        "Connection",
        "ProcessInstrumentationFunction",
        "InstrumentationLoopFunction",
        "ProcessSignalGeneratingFunction",
        "ActuatingFunction",
        "InformationFlow",
        "ActuatingSystem",
        "MeasuringSystem",
        "SignalOffPageConnector",
    } <= covered
    assert {
        "Chamber",
        "AccessNozzle",
        "ProcessNozzle",
        "CustomNozzle",
        "FlowOutPipeOffPageConnector",
        "FlowInPipeOffPageConnector",
    } <= all_classes


def test_instrument_nozzle_is_written_with_its_own_uri() -> None:
    root = etree.parse(str(SYNTHETIC / "dexpi-1.4/kind-nozzle-subclasses.xml"), PARSER).getroot()
    uris = {e.get("ComponentClassURI") for e in root.iter("Nozzle")}
    assert len(uris) == 5
    assert "http://data.posccaesar.org/rdl/RDS431675630" in uris


def test_complete_plants_of_both_versions_hold_the_same_plant() -> None:
    v13 = etree.parse(str(SYNTHETIC / "dexpi-1.3/complete-plant.xml"), PARSER).getroot()
    v14 = etree.parse(str(SYNTHETIC / "dexpi-1.4/complete-plant.xml"), PARSER).getroot()
    v13_41 = etree.parse(
        str(SYNTHETIC / "dexpi-1.3/complete-plant-schema-4.1.xml"), PARSER
    ).getroot()

    def identity(root: etree._Element) -> list[tuple[str, str]]:
        return [(e.get("ID", ""), e.tag) for e in root.iter() if e.get("ID")]

    renamed = {
        "ProcessSignalGeneratingSystem": "MeasuringSystem",
        "ProcessSignalGeneratingSystemComponent": "MeasuringSystemComponent",
    }
    mapped_13 = [(i, renamed.get(t, t)) for i, t in identity(v13)]
    assert mapped_13 == identity(v14)
    assert identity(v13_41) == identity(v13)

    def values(root: etree._Element) -> list[str]:
        return [e.get("Value", "") for e in root.iter("GenericAttribute")]

    def links(root: etree._Element) -> list[tuple[str | None, ...]]:
        return [
            (e.get("Type"), e.get("ItemID"))
            if e.tag == "Association"
            else (e.get("FromID"), e.get("FromNode"), e.get("ToID"), e.get("ToNode"))
            for e in root.iter()
            if e.tag in {"Association", "Connection"}
        ]

    assert values(v13) == values(v14)
    assert links(v13) == links(v14)


# Fixtures that are not well-formed XML, or that are rejected while parsing.
PARSE_FAILURES = [
    "empty.xml",
    "truncated.xml",
    "invalid-utf8.xml",
    "binary.xml",
    "not-xml.xml",
    "entity-expansion-billion-laughs.xml",
]
# Well-formed fixtures: the declared problem is a semantic one.
WELL_FORMED = [
    "not-proteus.xml",
    "unknown-schema-version.xml",
    "unsupported-schema-version-4.0.1.xml",
    "missing-version-marker.xml",
    "dexpi-1.3-uses-1.4-class.xml",
    "duplicate-ids.xml",
    "dangling-item-id.xml",
    "connection-one-end.xml",
    "segment-two-connections.xml",
    "external-entity.xml",
    "reference-to-unmapped-elements.xml",
]


def test_every_broken_fixture_is_classified() -> None:
    assert sorted(PARSE_FAILURES + WELL_FORMED) == BROKEN_FILES


@pytest.mark.parametrize("name", PARSE_FAILURES)
def test_unparsable_fixtures_fail_to_parse(name: str) -> None:
    with pytest.raises((etree.XMLSyntaxError, OSError)):
        etree.parse(str(BROKEN / name), PARSER)


def test_unparsable_fixtures_have_the_documented_shape() -> None:
    assert (BROKEN / "empty.xml").stat().st_size == 0
    with pytest.raises(UnicodeDecodeError):
        (BROKEN / "invalid-utf8.xml").read_bytes().decode("utf-8")
    assert b"\x00" in (BROKEN / "binary.xml").read_bytes()
    assert not (BROKEN / "truncated.xml").read_text(encoding="utf-8").rstrip().endswith(">")


@pytest.mark.parametrize("name", WELL_FORMED)
def test_semantic_fixtures_parse_without_resolving_entities(name: str) -> None:
    etree.parse(str(BROKEN / name), PARSER)


def test_entity_fixtures_declare_entities() -> None:
    laughs = (BROKEN / "entity-expansion-billion-laughs.xml").read_text(encoding="utf-8")
    assert "<!DOCTYPE" in laughs
    assert len(re.findall(r"<!ENTITY lol\d", laughs)) == 10
    external = (BROKEN / "external-entity.xml").read_text(encoding="utf-8")
    assert re.search(r'<!ENTITY xxe SYSTEM "file:///nonexistent/', external)


def test_semantic_fixtures_show_their_defect() -> None:
    def root(name: str) -> etree._Element:
        return etree.parse(str(BROKEN / name), PARSER).getroot()

    assert root("not-proteus.xml").tag == "Invoice"
    assert header(BROKEN / "unknown-schema-version.xml").get("SchemaVersion") == "9.9"
    assert header(BROKEN / "unsupported-schema-version-4.0.1.xml").get("SchemaVersion") == "4.0.1"
    missing = header(BROKEN / "missing-version-marker.xml")
    assert missing.get("SchemaVersion") is None
    assert missing.get("ApplicationVersion") is None

    mixed = root("dexpi-1.3-uses-1.4-class.xml")
    assert header(BROKEN / "dexpi-1.3-uses-1.4-class.xml").get("ApplicationVersion") == "1.3"
    assert mixed.find("Equipment/Nozzle").get("ComponentClass") == "ProcessNozzle"  # type: ignore[union-attr]
    assert mixed.find("MeasuringSystem") is not None

    duplicated = [e.get("ID") for e in root("duplicate-ids.xml").iter() if e.get("ID")]
    assert len(duplicated) != len(set(duplicated))

    dangling = root("dangling-item-id.xml")
    ids = {e.get("ID") for e in dangling.iter() if e.get("ID")}
    assert [
        a.get("ItemID") for a in dangling.iter("Association") if a.get("ItemID") not in ids
    ] == ["Missing-1"]

    connection = root("connection-one-end.xml").find(".//Connection")
    assert connection is not None
    assert connection.get("FromID") == "V-101-N1"
    assert connection.get("ToID") is None


# Expected result of validating each well-formed broken fixture against the schema named by its
# own SchemaVersion (None: no schema is selected, so nothing to validate against).
XSD_EXPECTATION = {
    "dexpi-1.3-uses-1.4-class.xml": False,
    "duplicate-ids.xml": False,
    "dangling-item-id.xml": True,
    "connection-one-end.xml": True,
    "reference-to-unmapped-elements.xml": False,
}


@pytest.mark.parametrize(("name", "expected"), sorted(XSD_EXPECTATION.items()))
def test_semantic_fixtures_have_the_documented_schema_validity(name: str, expected: bool) -> None:
    schema = compile_schema(header(BROKEN / name).get("SchemaVersion", ""))
    document = etree.parse(str(BROKEN / name), PARSER)
    assert schema.validate(document) is expected
