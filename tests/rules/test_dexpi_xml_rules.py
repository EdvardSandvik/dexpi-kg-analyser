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
        # The drawing fixture is clean against the 2.0.1 class model.
        ("graphics/small-pid.xml", {}),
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


# ---------------------------------------------------------------- the review of 2026-12-26

COMPLETE = SYNTHETIC / "complete-plant.xml"
SIGNAL_TARGET = '<References objects="#ActuatingFunction1" property="Target"/>'


def _prefixed(text: str) -> str:
    """The file with Core imported as ``C`` and Plant as ``P``."""
    return (
        text.replace('prefix="Core"', 'prefix="C"')
        .replace('prefix="Plant"', 'prefix="P"')
        .replace('type="Core/', 'type="C/')
        .replace('type="Plant/', 'type="P/')
        .replace('data="Core/', 'data="C/')
        .replace('data="Plant/', 'data="P/')
    )


def _summary(path: Path, config: Configuration | None = None) -> list[tuple[Any, ...]]:
    found = run_rules([load_fixture_at(path, path.parent)], config or Configuration())
    return sorted(
        (f.rule_id, f.message, f.location.line, tuple(sorted(f.evidence.items())))
        for f in found
        if f.rule_id.startswith(("DEXPI-CONF", "META-FAIR", "parse"))
    )


@pytest.mark.parametrize(
    "name", ["complete-plant.xml", "broken/unknown-type.xml", "broken/missing-reference-target.xml"]
)
def test_core_and_plant_under_other_prefixes_give_the_same_findings(
    tmp_path: Path, name: str
) -> None:
    """The 2.0 rules read types with the file's own Import prefixes (record 0003, R-17b)."""
    text = (SYNTHETIC / name).read_text(encoding="utf-8")
    standard = tmp_path / "standard" / "plant.xml"
    prefixed = tmp_path / "prefixed" / "plant.xml"
    for path, content in ((standard, text), (prefixed, _prefixed(text))):
        path.parent.mkdir()
        path.write_text(content, encoding="utf-8")
    assert 'type="P/' in prefixed.read_text(encoding="utf-8")
    assert _summary(prefixed) == _summary(standard)


def test_a_known_core_or_plant_prefix_is_judged(tmp_path: Path) -> None:
    """A prefix whose source is the Core or Plant model is not taken for an unread extension:
    an unknown class under it is reported."""
    text = _prefixed(COMPLETE.read_text(encoding="utf-8")).replace(
        'type="P/ProcessEquipment.Tank"', 'type="P/ProcessEquipment.Teleporter"'
    )
    path = tmp_path / "plant.xml"
    path.write_text(text, encoding="utf-8")
    found = [
        f
        for f in run_rules([load_fixture_at(path, tmp_path)], configuration_for("DEXPI-CONF-039"))
        if f.rule_id == "DEXPI-CONF-039"
    ]
    assert [(f.evidence["type"], f.evidence["reason"]) for f in found] == [
        ("Plant/ProcessEquipment.Teleporter", "unknownClass")
    ]


def _conf_045(tmp_path: Path, objects: str, **parameters: int) -> list[Any]:
    text = COMPLETE.read_text(encoding="utf-8").replace(
        SIGNAL_TARGET, f'<References objects="{objects}" property="Target"/>'
    )
    path = tmp_path / "plant.xml"
    path.write_text(text, encoding="utf-8")
    extra = {"rules": {"parameters": {"DEXPI-CONF-045": parameters}}} if parameters else None
    config = configuration_for("DEXPI-CONF-045", extra)
    return [
        f
        for f in run_rules([load_fixture_at(path, tmp_path)], config)
        if f.rule_id == "DEXPI-CONF-045"
    ]


def test_a_repeated_dangling_token_is_one_finding_with_a_count(tmp_path: Path) -> None:
    found = _conf_045(tmp_path, "#Gone1 #Gone2 #Gone1 #Gone1")
    assert [(f.evidence["value"], f.evidence["count"]) for f in found] == [
        ("#Gone1", 3),
        ("#Gone2", 1),
    ]
    assert "'#Gone1' (3 times)" in found[0].message


def test_the_dangling_reference_findings_per_file_are_bounded(tmp_path: Path) -> None:
    objects = " ".join(f"#Gone{n}" for n in range(5))
    found = _conf_045(tmp_path, objects, max_findings=2)
    (summary,) = [f for f in found if "findingsOmitted" in f.evidence]  # the report sorts it first
    assert sorted(str(f.evidence.get("value")) for f in found if f is not summary) == [
        "#Gone0",
        "#Gone1",
    ]
    assert dict(summary.evidence) == {
        "findingsOmitted": True,
        "omittedCount": 3,
        "maxFindings": 2,
    }
    assert summary.message.startswith("3 further dangling identifier references")
    assert len(_conf_045(tmp_path, objects)) == 5  # the default limit reports all five


@pytest.mark.parametrize(
    ("objects", "rules"),
    [
        ("#Gone1", {"DEXPI-CONF-045": 1}),  # a dangling end: DEXPI-CONF-045 only
        ("", {"DEXPI-CONF-035": 1}),  # an end without a reference: DEXPI-CONF-035
    ],
)
def test_a_dangling_signal_line_end_is_reported_once(
    tmp_path: Path, objects: str, rules: dict[str, int]
) -> None:
    text = COMPLETE.read_text(encoding="utf-8").replace(
        SIGNAL_TARGET, f'<References objects="{objects}" property="Target"/>'
    )
    path = tmp_path / "plant.xml"
    path.write_text(text, encoding="utf-8")
    counts: dict[str, int] = {}
    for finding in run_rules([load_fixture_at(path, tmp_path)], Configuration()):
        if finding.rule_id in ("DEXPI-CONF-035", "DEXPI-CONF-045"):
            counts[finding.rule_id] = counts.get(finding.rule_id, 0) + 1
    assert counts == rules


# ------------------------------------------------------- the 2.0.0 release and chained extensions


def _judged(tmp_path: Path, text: str, **models: str) -> list[tuple[str, str]]:
    """The DEXPI XML findings (rule, reason) of a file with extension models beside it."""
    path = tmp_path / "in" / "plant.xml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    for name, content in models.items():
        (path.parent / f"{name}.xml").write_text(content, encoding="utf-8")
    found = run_rules([load_fixture_at(path, path.parent)], Configuration())
    return [
        (f.rule_id, str(f.evidence.get("reason", "")))
        for f in found
        if f.rule_id in DEXPI_XML_RULES
    ]


SEGMENT = '<Object id="PipingNetworkSegment1" type="Plant/Piping.PipingNetworkSegment">'
INCLINATION = (
    '<Data property="Inclination">'
    '<AggregatedDataValue type="Core/PhysicalQuantities.PhysicalQuantity"><Data property="Unit">'
    '<DataReference data="Core/PhysicalQuantities.{unit}"/></Data><Data property="Value">'
    "<Double>2</Double></Data></AggregatedDataValue></Data>"
)


@pytest.mark.parametrize(
    ("release", "unit", "expected"),
    [
        ("2.0.0", "PercentageUnit.Percent", []),
        ("2.0", "PercentageUnit.Percent", []),
        ("2.0.1", "RatioUnit.Percent", []),
        # 2.0.1 renamed the enumeration, so its old name is wrong there
        ("2.0.1", "PercentageUnit.Percent", [("DEXPI-CONF-044", "unknownEnumeration")]),
        ("2.0.0", "PercentageUnit.Fraction", [("DEXPI-CONF-044", "unknownLiteral")]),
        ("2.0.0", "LengthUnit.Metre", [("DEXPI-CONF-044", "otherEnumeration")]),
    ],
)
def test_a_percentage_is_judged_by_the_release_of_the_file(
    tmp_path: Path, release: str, unit: str, expected: list[tuple[str, str]]
) -> None:
    text = COMPLETE.read_text(encoding="utf-8").replace("/models/2.0.1/", f"/models/{release}/")
    assert text.count(SEGMENT) == 1
    text = text.replace(SEGMENT, SEGMENT + INCLINATION.format(unit=unit))
    assert _judged(tmp_path, text) == expected


EXTENDED = (SYNTHETIC / "extension" / "plant.xml").read_text(encoding="utf-8")
EXTENSION = (SYNTHETIC / "extension" / "plant.ext.xml").read_text(encoding="utf-8")
CUSTOM_SUPER = 'superTypes="P/ProcessEquipment.ProcessEquipment"'


def test_a_class_with_a_supertype_that_was_not_read_is_not_judged_by_it(tmp_path: Path) -> None:
    """The reader does not follow the imports of an extension model (record 0003, R-17, R-24)."""
    assert EXTENSION.count(CUSTOM_SUPER) == 1
    chained = EXTENSION.replace(CUSTOM_SUPER, 'superTypes="B/Base"').replace(
        '<Import prefix="C"', '<Import prefix="B" source="base.xml"/>\n  <Import prefix="C"'
    )
    assert _judged(tmp_path, EXTENDED, **{"plant.ext": chained}) == []
    # with a known supertype that is no plant item, the same object is reported
    wrong = EXTENSION.replace(CUSTOM_SUPER, 'superTypes="P/Piping.PipingNode"')
    rules = {rule for rule, _ in _judged(tmp_path, EXTENDED, **{"plant.ext": wrong})}
    assert rules >= {"DEXPI-CONF-040", "DEXPI-CONF-046"}
