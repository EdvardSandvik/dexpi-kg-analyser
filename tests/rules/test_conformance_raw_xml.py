"""Variants and official-example behaviour of the category A raw XML rules.

The fixture harness (``test_rule_fixtures.py``) runs each rule's positive and negative fixture;
these tests add the edge cases that the catalogue text names and the measured behaviour on the
public examples.
"""

from __future__ import annotations

from collections import Counter
from functools import cache
from pathlib import Path

import pytest
from rules_support import RULE_FIXTURES, configuration_for, load_fixture_at

from dexpi_kg.model.findings import Finding
from dexpi_kg.rules import run_rules

FIXTURES = RULE_FIXTURES.parent
PUBLIC = sorted((FIXTURES / "public" / "dexpi-1.3").glob("*.xml"))


def fixture_text(rule: str, kind: str) -> str:
    return (RULE_FIXTURES / rule / f"{kind}.xml").read_text(encoding="utf-8")


def run(rule: str, text: str, tmp_path: Path) -> list[Finding]:
    path = tmp_path / "case.xml"
    path.write_text(text, encoding="utf-8")
    findings = run_rules([load_fixture_at(path, tmp_path)], configuration_for(rule))
    assert "internal-error" not in {f.rule_id for f in findings}
    return [f for f in findings if f.rule_id == rule]


def mutate(rule: str, old: str, new: str, tmp_path: Path, kind: str = "negative") -> list[Finding]:
    text = fixture_text(rule, kind)
    assert old in text
    return run(rule, text.replace(old, new), tmp_path)


# ---------------------------------------------------------------------------- header rules


@pytest.mark.parametrize(
    ("schema", "application", "fires"),
    [
        ("4.1", "1.3", False),
        ("4.2.0", "1.4.2", False),
        ("4.1.1", "1.4", True),
        ("4.2", "1.3", True),
        ("4.1.1", "1.30", True),  # not a member of the 1.3.x family
        ("4.1.1", "2.0", True),
        ("4.2.1", "1.4", False),  # a further patch level of 4.2 is still DEXPI 1.4
        ("4.1.2", "1.3.1", False),
        ("4.2.1", "1.3", True),
        ("4.1.1", "1.03", True),  # leading zeros are no version value (same family as 005)
        ("4.1.1", "01.3", True),
    ],
)
def test_conf_007_pairings(schema: str, application: str, fires: bool, tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-007", "negative").replace(
        'SchemaVersion="4.1.1"', f'SchemaVersion="{schema}"'
    )
    text = text.replace('ApplicationVersion="1.3.1"', f'ApplicationVersion="{application}"')
    assert len(run("DEXPI-CONF-007", text, tmp_path)) == (1 if fires else 0)


def test_conf_007_is_silent_when_the_application_version_is_absent(tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-007", "negative").replace('ApplicationVersion="1.3.1" ', "")
    assert run("DEXPI-CONF-007", text, tmp_path) == []


def test_conf_004_and_005_do_not_overlap(tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-004", "positive")
    assert run("DEXPI-CONF-005", text, tmp_path) == []


@pytest.mark.parametrize(
    ("date", "time", "expected"),
    [
        ("2026-10-09", "00:00:00", 0),
        ("2026-10-09", "24:00:00", 0),
        ("2026-10-09", "12:00:00+02:00", 1),
        ("2026-10-09Z", "12:00:00", 1),
        ("2026-1-9", "12:00:00", 1),
        ("2024-02-29", "12:00:00", 0),
        ("2025-02-29", "12:00:00", 1),
        ("2026-10-09", "12:60:00", 1),
        ("2026-10-09", "noon", 1),
        ("2026-10-09", "12:00", 1),
    ],
)
def test_conf_008_date_and_time_forms(date: str, time: str, expected: int, tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-008", "negative")
    text = text.replace('Date="2026-10-09"', f'Date="{date}"').replace(
        'Time="20:30:49.613611"', f'Time="{time}"'
    )
    assert len(run("DEXPI-CONF-008", text, tmp_path)) == expected


# ---------------------------------------------------------------------------- identifiers


def test_conf_011_reports_one_finding_per_value_naming_all_elements(tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-011", "positive").replace(
        "</PlantModel>",
        '  <Equipment ID="Vessel-1" ComponentClass="Vessel" '
        'ComponentClassURI="http://data.posccaesar.org/rdl/RDS414674"/>\n</PlantModel>',
    )
    findings = run("DEXPI-CONF-011", text, tmp_path)
    assert len(findings) == 1
    assert findings[0].evidence["occurrences"] == 3
    assert len(findings[0].evidence["lines"]) == 3  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("identifier", "valid"),
    [
        ("_a", True),
        ("a.b-c_d9", True),
        ("Ärger", True),
        ("9a", False),
        ("-a", False),
        ("a b", False),
        ("a:b", False),
        ("", False),
        (".a", False),
    ],
)
def test_conf_012_ncnames(identifier: str, valid: bool, tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-012", "negative").replace("_Vessel.1-a", identifier)
    assert (run("DEXPI-CONF-012", text, tmp_path) == []) is valid


# ---------------------------------------------------------------------------- generic attributes


def test_conf_013_a_non_numeric_number_is_reported(tmp_path: Path) -> None:
    assert len(mutate("DEXPI-CONF-013", 'Number="1"', 'Number="one"', tmp_path)) == 1


def test_conf_013_a_missing_number_is_left_to_the_schema(tmp_path: Path) -> None:
    assert mutate("DEXPI-CONF-013", ' Number="1"', "", tmp_path) == []


def test_conf_015_a_numeric_attribute_without_value_needs_no_units(tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-015", "negative")
    assert run("DEXPI-CONF-015", text, tmp_path) == []
    findings = run("DEXPI-CONF-015", fixture_text("DEXPI-CONF-015", "positive"), tmp_path)
    assert findings[0].evidence["missing"] == ("UnitsURI",)


# ---------------------------------------------------------------------------- class tables


def test_conf_016_and_017_exempt_shapes_of_a_shape_catalogue(tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-016", "negative")
    assert run("DEXPI-CONF-016", text, tmp_path) == []
    assert run("DEXPI-CONF-017", text, tmp_path) == []


def as_1_3(text: str) -> str:
    return text.replace('SchemaVersion="4.2.0"', 'SchemaVersion="4.1.1"').replace(
        'ApplicationVersion="1.4"', 'ApplicationVersion="1.3.1"'
    )


PLANT_SECTION_1_4 = (
    '  <PlantStructureItem ID="PS-1" ComponentClass="PlantSectionIso10209-2012" '
    'ComponentClassURI="http://sandbox.dexpi.org/rdl/PlantSectionIso10209-2012"/>\n</PlantModel>'
)
PLANT_SECTION_1_3 = (
    '  <PlantStructureItem ID="PS-1" ComponentClass="PlantSectionIso102092012" '
    'ComponentClassURI="http://sandbox.dexpi.org/rdl/PlantSectionIso102092012"/>\n</PlantModel>'
)


def test_conf_017_accepts_a_pair_of_the_other_dexpi_version(tmp_path: Path) -> None:
    """User decision 2026-10-10: the 1.4 spelling in a 1.3 file, and the 1.3 spelling in 1.4."""
    negative = fixture_text("DEXPI-CONF-017", "negative")
    in_1_3 = as_1_3(negative).replace("</PlantModel>", PLANT_SECTION_1_4)
    assert run("DEXPI-CONF-017", in_1_3, tmp_path) == []
    in_1_4 = negative.replace("</PlantModel>", PLANT_SECTION_1_3)
    assert run("DEXPI-CONF-017", in_1_4, tmp_path) == []


def test_conf_017_reports_a_pair_that_is_in_neither_table(tmp_path: Path) -> None:
    unknown = PLANT_SECTION_1_4.replace("Iso10209-2012", "Iso10209-1999")
    for text in (
        fixture_text("DEXPI-CONF-017", "negative").replace("</PlantModel>", unknown),
        as_1_3(fixture_text("DEXPI-CONF-017", "negative")).replace("</PlantModel>", unknown),
    ):
        [finding] = run("DEXPI-CONF-017", text, tmp_path)
        assert "in neither the DEXPI" in finding.message


def test_conf_017_checks_the_tag_against_the_table_that_has_the_pair(tmp_path: Path) -> None:
    text = as_1_3(fixture_text("DEXPI-CONF-017", "negative")).replace(
        "</PlantModel>", PLANT_SECTION_1_4.replace("PlantStructureItem", "Equipment")
    )
    [finding] = run("DEXPI-CONF-017", text, tmp_path)
    assert "DEXPI 1.4 class table maps to the tag <PlantStructureItem>" in finding.message


def test_conf_017_accepts_the_schema_tag_of_the_1_3_signal_off_page_connector(
    tmp_path: Path,
) -> None:
    text = (
        fixture_text("DEXPI-CONF-017", "negative")
        .replace('SchemaVersion="4.2.0"', 'SchemaVersion="4.1.1"')
        .replace('ApplicationVersion="1.4"', 'ApplicationVersion="1.3.1"')
        .replace(
            "</PlantModel>",
            '  <SignalOffPageConnector ID="S-1" ComponentClass="FlowInSignalOffPageConnector" '
            'ComponentClassURI="http://sandbox.dexpi.org/rdl/FlowInSignalOffPageConnector"/>\n'
            "</PlantModel>",
        )
    )
    assert run("DEXPI-CONF-017", text, tmp_path) == []


def test_conf_017_exempts_the_unconfirmed_instrument_nozzle_row(tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-017", "negative").replace(
        "</PlantModel>",
        '  <Nozzle ID="N2" ComponentClass="ProcessNozzle" '
        'ComponentClassURI="http://data.posccaesar.org/rdl/RDS431675630"/>\n</PlantModel>',
    )
    assert run("DEXPI-CONF-017", text, tmp_path) == []


def test_conf_018_requires_the_value_uri_when_a_value_is_given(tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-018", "negative").replace(
        ' ValueURI="http://data.posccaesar.org/rdl/RDS4316590816"', ""
    )
    findings = run("DEXPI-CONF-018", text, tmp_path)
    assert len(findings) == 1
    assert "no ValueURI" in findings[0].message


def test_conf_019_a_missing_units_uri_belongs_to_conf_015(tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-019", "negative").replace(
        ' UnitsURI="http://data.posccaesar.org/rdl/RDS1357874"', ""
    )
    assert run("DEXPI-CONF-019", text, tmp_path) == []


def test_finding_lines_are_exact_after_line_65535(tmp_path: Path) -> None:
    """A finding on line 70 005 says 70 005 (libxml2 2.14 reports one more)."""
    text = fixture_text("DEXPI-CONF-017", "positive")
    head, tail = text.split("  </PlantInformation>\n", 1)
    padding = "<!-- padding -->\n" * 69_996
    padded = head + "  </PlantInformation>\n" + padding + tail
    lines = {f.location.xpath: f.location.line for f in run("DEXPI-CONF-017", padded, tmp_path)}
    shift = 69_996
    assert lines["/PlantModel[1]/Equipment[1]"] == 7 + shift
    assert lines["/PlantModel[1]/PipingComponent[1]"] == 11 + shift


def test_conf_020_ignores_elements_that_are_not_classes_of_the_table(tmp_path: Path) -> None:
    unknown = 'ComponentClass="NoSuchClass" ComponentClassURI="http://example.org/NoSuchClass"'
    text = (
        fixture_text("DEXPI-CONF-020", "positive")
        .replace(
            'ComponentClass="Vessel" ComponentClassURI="http://data.posccaesar.org/rdl/RDS414674"',
            unknown,
        )
        .replace(
            'ComponentClass="PipingNetworkSegment" '
            'ComponentClassURI="http://data.posccaesar.org/rdl/RDS267704"',
            unknown,
        )
    )
    assert run("DEXPI-CONF-020", text, tmp_path) == []


def test_conf_020_accepts_an_attribute_of_the_other_dexpi_version(tmp_path: Path) -> None:
    """The 1.3 and 1.4 spellings of Vessel.NominalCapacity(Volume) differ in name and URI."""
    spelling_1_3 = ("NominalCapacityVolume", "http://sandbox.dexpi.org/rdl/NominalCapacityVolume")
    spelling_1_4 = (
        "NominalCapacity(Volume)",
        "http://sandbox.dexpi.org/rdl/NominalCapacity(Volume)",
    )
    base = fixture_text("DEXPI-CONF-020", "negative")
    anchor = '      <GenericAttribute Name="TagNameAssignmentClass"'
    for name, uri in (spelling_1_3, spelling_1_4):
        attribute = (
            f'      <GenericAttribute Name="{name}" AttributeURI="{uri}" '
            'Format="string" Value="7"/>\n'
        )
        for text in (base, as_1_3(base)):
            assert run("DEXPI-CONF-020", text.replace(anchor, attribute + anchor), tmp_path) == []


def test_conf_020_reports_an_attribute_that_neither_version_defines(tmp_path: Path) -> None:
    anchor = '      <GenericAttribute Name="TagNameAssignmentClass"'
    attribute = (
        '      <GenericAttribute Name="NominalCapacityLitres" '
        'AttributeURI="http://sandbox.dexpi.org/rdl/NominalCapacityLitres" '
        'Format="string" Value="7"/>\n'
    )
    base = fixture_text("DEXPI-CONF-020", "negative")
    for text in (base, as_1_3(base)):
        [finding] = run("DEXPI-CONF-020", text.replace(anchor, attribute + anchor), tmp_path)
        assert "other DEXPI version" in finding.message


# ---------------------------------------------------------------------------- piping


def test_conf_026_a_segment_item_resets_the_check_and_other_children_are_ignored(
    tmp_path: Path,
) -> None:
    text = fixture_text("DEXPI-CONF-026", "negative")
    assert run("DEXPI-CONF-026", text, tmp_path) == []
    three = fixture_text("DEXPI-CONF-026", "positive").replace(
        '<CenterLine NumPoints="0"/>\n    </PipingNetworkSegment>',
        '<CenterLine NumPoints="0"/>\n      <CenterLine NumPoints="0"/>\n'
        "    </PipingNetworkSegment>",
    )
    assert len(run("DEXPI-CONF-026", three, tmp_path)) == 2


def test_conf_027_ignores_unresolved_items_and_single_process_nodes(tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-027", "positive").replace(
        'FromID="GlobeValve-1"', 'FromID="Nowhere"'
    )
    assert run("DEXPI-CONF-027", text, tmp_path) == []
    single = fixture_text("DEXPI-CONF-027", "positive").replace(
        '<Node Type="process" ID="GV-Out"/>', '<Node ID="GV-Out"/>'
    )
    assert run("DEXPI-CONF-027", single, tmp_path) == []


# ---------------------------------------------------------------------------- official examples

RULES = [
    f"DEXPI-CONF-{n:03d}"
    for n in (2, 3, 4, 5, 6, 7, 8, 9, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 26, 27)
]
#: Findings of each rule over the 35 public examples, measured with this implementation.
#: Rules not listed are silent. DEXPI-CONF-005 and -006 are silent (a patch level of
#: the fixed version is not a violation: 1.3.1 and 4.1.1 in all 35 files).
#: DEXPI-CONF-017 and -020 are silent (they accept the other version's identifiers).
MEASURED: dict[str, int] = {}


@cache
def examples_counts() -> Counter[str]:
    counts: Counter[str] = Counter()
    for path in PUBLIC:
        findings = run_rules([load_fixture_at(path, FIXTURES)])
        assert "internal-error" not in {f.rule_id for f in findings}
        counts.update(f.rule_id for f in findings if f.rule_id in RULES)
    return counts


def test_public_examples_count_per_rule() -> None:
    counts = examples_counts()
    assert {rule: counts[rule] for rule in RULES if counts[rule]} == MEASURED
