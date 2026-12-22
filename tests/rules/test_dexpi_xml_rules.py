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


# ------------------------------------------------------------------------------ edge cases

#: The negative fixture of DEXPI-CONF-039 is a clean plant; each case below changes it.
BASE = (ROOT / "tests/fixtures/rules/DEXPI-CONF-039/negative.xml").read_text(encoding="utf-8")
TANK = '<Object id="Tank1" type="Plant/ProcessEquipment.Tank">'
TAG = """            <Data property="TagName">
              <String>T-1</String>
            </Data>"""
CHAMBER = '<References objects="#Chamber1" property="Chamber"/>'
END = "  </Object>\n</Model>"
#: A comment, and a reference written for a data property, inside the tank.
COMMENT_AND_WRONG_KIND = (
    '\n            <!-- a comment -->\n            <References property="TagName" objects=""/>'
)
#: The quantity of NominalCapacityVolume, with its aggregated data type left open.
VOLUME = (
    '<AggregatedDataValue type="Core/PhysicalQuantities.{}">\n'
    '                <Data property="Unit">\n'
    '                  <DataReference data="Core/PhysicalQuantities.VolumeUnit'
)
IMPORTS = '  <Import prefix="Plant" source="https://data.dexpi.org/models/2.0.1/Plant.xml"/>'
#: A piping network segment of its own, appended to the system's segments.
SEGMENTS_END = """            </Components>
          </Object>
        </Components>
      </Object>
    </Components>
    <Data property="ExportDateTime">"""


def _variant(*changes: tuple[str, str]) -> str:
    text = BASE
    for old, new in changes:
        assert text.count(old) == 1, old
        text = text.replace(old, new)
    return text


EDGE_CASES = [
    pytest.param(
        "DEXPI-CONF-039",
        [(TANK, '<Object id="Tank1" type="Equipment/ProcessEquipment.Tank">')],
        [("unknownClass", "is not imported")],
        id="039-prefix-not-imported",
    ),
    pytest.param(
        "DEXPI-CONF-039",
        [(TANK, '<Object id="Tank1" type="Core/PhysicalQuantities.PhysicalQuantity">')],
        [("unknownClass", "a data type, not a class")],
        id="039-data-type",
    ),
    pytest.param(
        "DEXPI-CONF-039",
        [
            (IMPORTS, IMPORTS + '\n  <Import prefix="X" source="missing.ext.xml"/>'),
            (TANK, '<Object id="Tank1" type="X/Tank">'),
        ],
        [],
        id="039-unread-extension-not-judged",
    ),
    pytest.param(
        "DEXPI-CONF-040",
        [
            (IMPORTS, IMPORTS + '\n  <Import prefix="X" source="missing.ext.xml"/>'),
            (TAG, TAG + '\n            <Data property="X/Tank_X.part1"><String>a</String></Data>'),
        ],
        [],
        id="040-unread-extension-property-not-judged",
    ),
    pytest.param(
        "DEXPI-CONF-040",
        [(TAG, TAG + "\n            <!-- a comment is no property -->")],
        [],
        id="040-comment",
    ),
    pytest.param(
        "DEXPI-CONF-041",
        [
            (
                END,
                """  </Object>
  <Object id="PolyLine1" type="Core/Diagram.PolyLine">
    <Data property="Points">
      <AggregatedDataValue type="Core/Diagram.Point">
        <Data property="X"><Double>0</Double></Data>
      </AggregatedDataValue>
    </Data>
  </Object>
</Model>""",
            )
        ],
        [("missing", "'Stroke'"), ("tooFew", "1 value(s) for 'Points'"), ("missing", "'Y'")],
        id="041-too-few-and-nested",
    ),
    pytest.param(
        "DEXPI-CONF-042",
        [
            (
                "<String>T-1</String>",
                '<AggregatedDataValue type="Core/PhysicalQuantities.PhysicalQuantity">'
                "</AggregatedDataValue>",
            )
        ],
        [(None, "an aggregated value of type PhysicalQuantity")],
        id="042-aggregated-value-of-a-string",
    ),
    pytest.param(
        "DEXPI-CONF-042",
        [("<String>T-1</String>", '<DataReference data="Plant/Enumerations.X.Y"/>')],
        [(None, "holds the data reference 'Plant/Enumerations.X.Y'")],
        id="042-data-reference-for-a-string",
    ),
    pytest.param(
        "DEXPI-CONF-041",
        [
            (
                END,
                """  </Object>
  <Object id="Stream1" type="Process/Process.Stream">
    <Data property="Anything"><String>not judged</String></Data>
  </Object>
</Model>""",
            ),
            (TAG, TAG + COMMENT_AND_WRONG_KIND),
            (VOLUME.format("PhysicalQuantity"), VOLUME.format("Unknown")),
        ],
        [],
        id="041-not-judged-values-and-elements",
    ),
    pytest.param(
        "DEXPI-CONF-043",
        [
            (
                "Plant/Enumerations.OnHoldClassification.NotOnHold",
                "Process/Enumerations.OnHoldClassification.NotOnHold",
            ),
            ("<String>T-1</String>", '<DataReference data="Plant/Enumerations.X.Y"/>'),
        ],
        [],
        id="043-process-literal-and-string-property-not-judged",
    ),
    pytest.param(
        "DEXPI-CONF-045",
        [
            (
                '<Object id="Chamber1" type="Plant/ProcessEquipment.Chamber"/>',
                '<ObjectReference object="#Chamber9"/>',
            ),
            (CHAMBER, ""),
        ],
        [(None, "Components 'Chambers' refers to '#Chamber9'")],
        id="045-object-reference",
    ),
    pytest.param(
        "DEXPI-CONF-046",
        [
            (
                '<Object id="Chamber1" type="Plant/ProcessEquipment.Chamber"/>',
                '<Object id="Chamber1" type="Plant/ProcessEquipment.Chamber"/>'
                '\n              <ObjectReference object="#PipingNode1"/>'
                '\n              <ObjectReference object="#Chamber9"/>',
            )
        ],
        [(None, "refers to 'PipingNode1' (PipingNode), which is not a Chamber")],
        id="046-object-reference",
    ),
    pytest.param(
        "DEXPI-CONF-046",
        [
            (
                '<Object id="Chamber1" type="Plant/ProcessEquipment.Chamber"/>',
                '<Object id="Chamber1" type="Plant/Equipment.Chamber"/>',
            )
        ],
        [],
        id="046-target-of-unknown-class-not-judged",
    ),
    pytest.param(
        "DEXPI-CONF-047",
        [
            (
                SEGMENTS_END,
                '              <Object id="PipingNetworkSegment2" '
                'type="Plant/Piping.PipingNetworkSegment">\n'
                """                <Components property="Items">
                  <Object id="GlobeValve1" type="Plant/Piping.GlobeValve"/>
                </Components>
                <References objects="#Nozzle2" property="TargetItem"/>
              </Object>
""" + SEGMENTS_END,
            )
        ],
        [],
        id="047-segment-with-an-end",
    ),
]


@pytest.mark.parametrize(("rule", "changes", "expected"), EDGE_CASES)
def test_edge_cases(
    tmp_path: Path,
    rule: str,
    changes: list[tuple[str, str]],
    expected: list[tuple[str | None, str]],
) -> None:
    path = tmp_path / "plant.xml"
    path.write_text(_variant(*changes), encoding="utf-8")
    findings = [
        f
        for f in run_rules([load_fixture_at(path, tmp_path)], configuration_for(rule))
        if f.rule_id == rule
    ]
    assert len(findings) == len(expected), [f.message for f in findings]
    for finding, (reason, fragment) in zip(findings, expected, strict=True):
        assert fragment in finding.message
        if reason is not None:
            assert finding.evidence["reason"] == reason
