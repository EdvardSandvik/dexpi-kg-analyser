"""The rules on DEXPI XML files (DEXPI 2.0 and 2.0.1; catalogue 1.13.0).

The catalogue fixtures of DEXPI-CONF-039 to -047 are DEXPI XML files and run in
``test_rule_fixtures.py``. The rules that apply to 1.x and 2.0 alike keep 1.x catalogue fixtures,
so their DEXPI XML fixtures are here: ``tests/fixtures/synthetic-dexpi-2.0/rules/<rule>/`` holds a
positive and a negative file with sidecars of the same format. The DEXPI 2.0.1 reference P&ID
and the reader's synthetic 2.0 files are checked for the findings the rules give on them.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from rules_support import (
    ROOT,
    compare_with_expected,
    configuration_for,
    load_fixture_at,
    read_sidecar,
)

from dexpi_kg.config import Configuration, catalogue_rules
from dexpi_kg.readers.coverage import MappingCoverage, RawXmlView
from dexpi_kg.rules import run_rules
from dexpi_kg.rules.context import RawXmlAccess
from dexpi_kg.rules.implementations import conformance_dexpi_xml as dexpi_xml

SYNTHETIC = ROOT / "tests" / "fixtures" / "synthetic-dexpi-2.0"
RULE_FOLDER = SYNTHETIC / "rules"
REFERENCE_PID = ROOT / "tests" / "fixtures" / "public" / "dexpi-2.0.1" / "reference_pid.xml"
#: The rules that read DEXPI XML only.
DEXPI_XML_RULES = sorted(r["id"] for r in catalogue_rules() if r["applies_to_versions"] == ["2.0"])

ADAPTED = sorted(path.name for path in RULE_FOLDER.iterdir() if path.is_dir())
CASES = [
    pytest.param(rule, kind, id=f"{rule}-{kind}")
    for rule in ADAPTED
    for kind in ("positive", "negative")
]


def test_the_adapted_rules_have_dexpi_xml_fixtures() -> None:
    # Every rule that applies to 1.x and 2.0 and reads the serialisation (xsd, raw-xml) or was
    # adapted for 2.0 in catalogue 1.13.0 has a DEXPI XML fixture pair here.
    assert ADAPTED == ["DEXPI-CONF-001", "DEXPI-CONF-030", "META-FAIR-003"]
    rules = {r["id"]: r for r in catalogue_rules()}
    for rule in ADAPTED:
        assert "2.0" in rules[rule]["applies_to_versions"], rule
        files = sorted(p.name for p in (RULE_FOLDER / rule).iterdir())
        assert files == [
            "negative.xml",
            "negative.xml.expected.json",
            "positive.xml",
            "positive.xml.expected.json",
        ]


@pytest.mark.parametrize(("rule", "kind"), CASES)
def test_dexpi_xml_fixture_fires_as_expected(rule: str, kind: str) -> None:
    path = RULE_FOLDER / rule / f"{kind}.xml"
    expected = read_sidecar(path, rule)
    assert (expected == []) == (kind == "negative")
    file = load_fixture_at(path, path.parent)
    assert file.read.document is not None
    assert file.read.document.dexpi_version == "2.0"
    findings = run_rules([file], configuration_for(rule))
    compare_with_expected(rule, findings, expected)
    assert not [f for f in findings if f.rule_id in {"internal-error", "layer-skipped"}]


def _findings(path: Path, root: Path) -> list[Any]:
    return list(run_rules([load_fixture_at(path, root)], Configuration()))


def test_the_reference_pid_gives_no_finding_of_the_new_and_adapted_rules() -> None:
    found = _findings(REFERENCE_PID, REFERENCE_PID.parent)
    new = {*DEXPI_XML_RULES, *ADAPTED}
    assert not [f for f in found if f.rule_id in new]
    assert not [f for f in found if f.rule_id in {"internal-error", "layer-skipped"}]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        # Their PlantMetaData has no CreationDateRepresentation (as it has no DrawingNumber,
        # META-FAIR-002).
        ("complete-plant.xml", {"META-FAIR-003": 1}),
        ("extension/plant.xml", {"META-FAIR-003": 1}),
        ("patch-release.xml", {"META-FAIR-003": 1}),
        ("broken/missing-reference-target.xml", {"DEXPI-CONF-045": 2, "META-FAIR-003": 1}),
        ("broken/unknown-type.xml", {"DEXPI-CONF-039": 1, "META-FAIR-003": 1}),
        ("broken/duplicate-id.xml", {"DEXPI-CONF-001": 1, "META-FAIR-003": 1}),
        # The fixture of PR #1's drawing tests names its nozzles 'Plant/Equipment.ProcessNozzle';
        # the 2.0.1 class is 'Plant/ProcessEquipment.ProcessNozzle'.
        ("graphics/small-pid.xml", {"DEXPI-CONF-039": 1}),
    ],
)
def test_the_reader_fixtures_give_the_documented_findings(
    name: str, expected: dict[str, int]
) -> None:
    found = _findings(SYNTHETIC / name, SYNTHETIC)
    counts: dict[str, int] = {}
    for finding in found:
        if finding.rule_id in {*DEXPI_XML_RULES, *ADAPTED}:
            counts[finding.rule_id] = counts.get(finding.rule_id, 0) + 1
    assert counts == expected


def test_the_dexpi_xml_rules_are_silent_without_a_class_model() -> None:
    # A raw-XML view without a class model (a Proteus file) gives the DEXPI XML rules nothing to
    # judge; the engine does not run them there, and a direct call yields nothing either.
    from lxml import etree

    tree = etree.ElementTree(etree.fromstring(b"<Model/>"))
    view = RawXmlView(tree=tree, id_index={}, coverage=MappingCoverage(mapped={}, unmapped={}))
    access = RawXmlAccess(view)
    assert access.class_model is None

    class _Context:
        raw_xml = access

    for rule in (
        dexpi_xml.object_class_is_concrete,
        dexpi_xml.identifier_reference_resolves,
        dexpi_xml.segment_without_connection_and_ends,
    ):
        assert list(rule(_Context())) == []  # type: ignore[arg-type]


def test_names_and_kinds() -> None:
    assert dexpi_xml.model_of("Plant/Piping.Pipe") == "Plant"
    assert dexpi_xml.model_of("Pipe") == ""
    assert dexpi_xml.short("Plant/Piping.GateValve") == "GateValve"
    assert dexpi_xml.short("Plant/PlantModel") == "PlantModel"
