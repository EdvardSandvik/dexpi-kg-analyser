"""Rules on the model and knowledge graph layers: behaviour beyond the fixture pairs.

The fixture pairs are run by ``test_rule_fixtures.py``. These tests cover the boundaries between
neighbouring rules, the cases that need an edited copy of a fixture, and the measured behaviour on
the public examples (the ``official_examples`` expectation of the catalogue).
"""

from __future__ import annotations

from collections import Counter
from functools import cache
from pathlib import Path

import pytest
from rules_support import (
    ROOT,
    RULE_FIXTURES,
    FixtureFile,
    configuration_for,
    load_fixture_at,
    load_kg_fixture,
)

from dexpi_kg.model.findings import Finding
from dexpi_kg.rules import run_rules

PUBLIC = ROOT / "tests" / "fixtures" / "public" / "dexpi-1.3"
PUBLIC_FILES = sorted(PUBLIC.glob("*.xml"))
PIPING = RULE_FIXTURES / "DEXPI-CONF-023" / "negative.xml"  # unchanged kind-piping.xml
INSTRUMENTATION = RULE_FIXTURES / "DEXPI-CONF-033" / "negative.xml"

SILENT_ON_PUBLIC_EXAMPLES = (
    "DEXPI-CONF-021",
    "DEXPI-CONF-022",
    "DEXPI-CONF-023",
    "DEXPI-CONF-024",
    "DEXPI-CONF-025",
    "DEXPI-CONF-028",
    "DEXPI-CONF-029",
    "DEXPI-CONF-030",
    "DEXPI-CONF-032",
    "DEXPI-CONF-033",
)


def edited(tmp_path: Path, source: Path, *edits: tuple[str, str]) -> FixtureFile:
    """An edited copy of a fixture, read and built the way the pipeline does."""
    text = source.read_text(encoding="utf-8")
    for old, new in edits:
        assert old in text, old
        text = text.replace(old, new, 1)
    path = tmp_path / "edited.xml"
    path.write_text(text, encoding="utf-8")
    return load_fixture_at(path, tmp_path)


def run(rule_id: str, *files: FixtureFile) -> list[Finding]:
    findings = run_rules(list(files), configuration_for(rule_id))
    assert "internal-error" not in {f.rule_id for f in findings}
    return [f for f in findings if f.rule_id == rule_id]


@cache
def public(path: Path) -> FixtureFile:
    return load_fixture_at(path, ROOT / "tests" / "fixtures")


# --------------------------------------------------------------- neighbouring rules


def test_a_tag_form_end_is_reported_by_023_and_not_by_022(tmp_path: Path) -> None:
    file = edited(tmp_path, PIPING, ('ID="V-101-N2"', 'ID="Nozzle-V101-2"'))
    assert len(run("DEXPI-CONF-023", file)) == 1
    assert run("DEXPI-CONF-022", file) == []


def test_a_dangling_item_id_is_021_and_a_by_name_association_is_030(tmp_path: Path) -> None:
    dangling = '<Association Type="is located in" ItemID="Nowhere"/>'
    by_name = '<Association Type="is located in" TagName="P-101"/>'
    anchor = '</GenericAttributes>\n    <Nozzle ID="V-101-N1"'
    file = edited(
        tmp_path,
        PIPING,
        (anchor, f'</GenericAttributes>\n    {dangling}\n    {by_name}\n    <Nozzle ID="V-101-N1"'),
    )
    assert [f.evidence["value"] for f in run("DEXPI-CONF-021", file)] == ["Nowhere"]
    assert [f.evidence["reason"] for f in run("DEXPI-CONF-030", file)] == ["unsupportedForm"]


def test_a_node_index_of_an_unknown_item_is_022_and_not_024(tmp_path: Path) -> None:
    file = edited(tmp_path, PIPING, ('FromID="V-101-N2"', 'FromID="Missing"'))
    assert len(run("DEXPI-CONF-022", file)) == 1
    assert run("DEXPI-CONF-024", file) == []


def test_node_index_zero_is_out_of_range(tmp_path: Path) -> None:
    file = edited(tmp_path, PIPING, ('FromNode="1"', 'FromNode="0"'))
    [finding] = run("DEXPI-CONF-024", file)
    assert finding.evidence["value"] == "0"
    assert finding.evidence["reason"] == "indexOutOfRange"


# ---------------------------------------------------------------------- DEXPI-CONF-031


def test_a_segment_without_a_connection_is_not_reported_by_031(tmp_path: Path) -> None:
    file = edited(
        tmp_path,
        PIPING,
        ('<Connection FromID="V-101-N2" FromNode="1" ToID="P-101-N1" ToNode="1"/>', ""),
    )
    assert run("DEXPI-CONF-031", file) == []


def test_a_connection_without_any_item_is_not_reported_by_031(tmp_path: Path) -> None:
    file = edited(
        tmp_path,
        PIPING,
        (
            '<Connection FromID="V-101-N2" FromNode="1" ToID="P-101-N1" ToNode="1"/>',
            "<Connection/>",
        ),
    )
    assert run("DEXPI-CONF-031", file) == []


# ---------------------------------------------------------------------- DEXPI-CONF-032


def test_an_empty_tag_name_is_ignored_by_032(tmp_path: Path) -> None:
    file = edited(
        tmp_path, PIPING, ('Value="V-101"/>', 'Value=""/>'), ('Value="P-101"/>', 'Value=""/>')
    )
    assert run("DEXPI-CONF-032", file) == []


def test_three_equal_tags_give_one_observation(tmp_path: Path) -> None:
    file = edited(tmp_path, PIPING, ('Value="P-101"/>', 'Value="V-101"/>'))
    [finding] = run("DEXPI-CONF-032", file)
    assert finding.evidence["count"] == 2


# ---------------------------------------------------------------------- DEXPI-CONF-033


def test_the_inverse_is_checked_in_both_directions(tmp_path: Path) -> None:
    """Dropping the forward association instead of the inverse one is also reported."""
    file = edited(
        tmp_path,
        INSTRUMENTATION,
        (
            '    <Association Type="is a collection including" '
            'ItemID="ProcessInstrumentationFunction-1"/>\n',
            "",
        ),
    )
    [finding] = run("DEXPI-CONF-033", file)
    assert finding.evidence["associationType"] == "is a part of"
    assert finding.evidence["expectedInverseType"] == "is a collection including"


# ---------------------------------------------------------------------- DEXPI-CONF-025


def test_a_signal_typed_piping_node_from_xml_is_reported_by_025(tmp_path: Path) -> None:
    file = edited(
        tmp_path,
        PIPING,
        (
            '<Node Type="process" ID="V-101-N2-PipingNode"/>',
            '<Node Type="signal" ID="V-101-N2-PipingNode"/>',
        ),
    )
    [finding] = run("DEXPI-CONF-025", file)
    assert finding.evidence["nodeType"] == "signal"
    assert finding.evidence["relationship"] == "HAS_SOURCE_NODE"


def test_the_kg_fixtures_use_the_dexpi_version_label() -> None:
    for name in ("DEXPI-CONF-028", "DEXPI-CONF-029"):
        loaded = load_kg_fixture(RULE_FIXTURES / name / "positive.kg.json")
        assert loaded.read.document is not None
        assert loaded.read.document.dexpi_version == "1.4"


# ----------------------------------------------- class ranges from the tables

MOUNT = (
    '  <Equipment ID="Mount-1" ComponentClass="Mount" '
    'ComponentClassURI="http://sandbox.dexpi.org/rdl/Mount">\n'
    '    <Association Type="is the location of" ItemID="ProcessSignalGeneratingFunction-1"/>\n'
    "  </Equipment>\n"
)


def test_a_mount_as_sensing_location_in_a_dexpi_1_4_file_is_not_reported_by_028(
    tmp_path: Path,
) -> None:
    """Regression for M1: the 1.4 class table allows Mount as a SensingLocation."""
    file = edited(
        tmp_path,
        INSTRUMENTATION,
        ("  <MeasuringSystem ID=", MOUNT + "  <MeasuringSystem ID="),
        (
            '      <Association Type="is fulfilled by" ItemID="MeasuringSystem-1"/>',
            '      <Association Type="is located in" ItemID="Mount-1"/>\n'
            '      <Association Type="is fulfilled by" ItemID="MeasuringSystem-1"/>',
        ),
    )
    assert file.graph is not None
    assert any(e.type == "HAS_SENSING_LOCATION" for e in file.graph.edges())
    assert run("DEXPI-CONF-028", file) == []


def test_the_tables_allow_actuating_electrical_function_as_a_signal_target() -> None:
    """Latent case m12: the class is a SignalConveyingFunctionTarget in both tables."""
    from dexpi_kg.spec.tables import class_tables

    for version in ("1.3", "1.4"):
        entry = class_tables(version).classes["ActuatingElectricalFunction"]
        assert "SignalConveyingFunctionTarget" in entry["ancestors"], version


# ------------------------------------------------------------ official examples (catalogue)


@pytest.mark.parametrize("path", PUBLIC_FILES, ids=lambda p: p.name)
def test_rules_expected_silent_stay_silent_on_the_public_examples(path: Path) -> None:
    file = public(path)
    for rule_id in SILENT_ON_PUBLIC_EXAMPLES:
        assert run(rule_id, file) == [], rule_id


def test_031_fires_on_ten_connections_of_the_public_examples() -> None:
    per_file = Counter(
        {path.name: len(run("DEXPI-CONF-031", public(path))) for path in PUBLIC_FILES}
    )
    assert sum(per_file.values()) == 10
