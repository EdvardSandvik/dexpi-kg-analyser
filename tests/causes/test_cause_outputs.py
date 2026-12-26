"""Causes in a whole run: versions, several files, the report and the command line (record 0013).

The fixtures are ``tests/fixtures/synthetic-causes/``: two sheets from one exporting tool, each as
DEXPI 1.3 (Proteus) and DEXPI 2.0.1 (DEXPI XML), written by ``cause_sheets.py``.
"""

from __future__ import annotations

import json
import random
import shutil
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from cause_sheets import FIXTURES, write_all

from dexpi_kg.api import analyse, write_outputs
from dexpi_kg.cli import main
from dexpi_kg.config import Configuration, ConfigurationError, load_configuration
from dexpi_kg.config.model import SEVERITY_ORDER, CausesConfig, OutputConfig

ROOT = Path(__file__).resolve().parents[2]
SCHEMA = json.loads(
    (ROOT / "src" / "dexpi_kg" / "schemas" / "findings.schema.json").read_text("utf-8")
)
V13, V20 = FIXTURES / "dexpi-1.3", FIXTURES / "dexpi-2.0.1"
CONFIG = Configuration(output=OutputConfig(timestamp=False))
PATTERNS = ("DEXPI-CONF-031", "DEXPI-CONF-035", "META-FAIR-002", "META-FAIR-013")


def causes_of(report: Any, rules: tuple[str, ...] = PATTERNS) -> dict[str, dict[str, Any]]:
    return {c["causeId"]: c for c in report["causes"] if c["ruleId"] in rules}


def by_rule(report: Any, rule: str) -> list[dict[str, Any]]:
    return [c for c in report["causes"] if c["ruleId"] == rule]


def test_fixtures_are_current(tmp_path: Path) -> None:
    for path in write_all(tmp_path):
        committed = FIXTURES / path.relative_to(tmp_path)
        assert committed.read_text(encoding="utf-8") == path.read_text(encoding="utf-8"), (
            f"{committed} is stale: run .venv/bin/python tests/causes/cause_sheets.py"
        )


def test_the_dexpi_xml_sheets_give_no_finding_beside_the_patterns() -> None:
    # An invalid sheet would bury the patterns under schema and class-model findings.
    found = {f["ruleId"] for f in analyse(V20, CONFIG).report["findings"]}
    assert found == {*PATTERNS, "META-FAIR-003"}


@pytest.mark.parametrize("folder", [V13, V20], ids=["dexpi-1.3", "dexpi-2.0.1"])
def test_each_pattern_of_two_sheets_is_one_cause(folder: Path) -> None:
    report = analyse(folder, CONFIG).report
    jsonschema.validate(report, SCHEMA)
    # metadata: one finding per sheet, one cause for the tool
    (metadata,) = by_rule(report, "META-FAIR-002")
    assert metadata["count"] == 2
    assert metadata["files"] == ["sheet-1.xml", "sheet-2.xml"]
    assert metadata["signature"]["origin"] == {
        "system": "Synthetic exporter",
        "vendor": "dexpi-kg-analyser tests",
        "version": "3.1",
    }
    # signal lines: the two at a supply text are one expected cause, the third is apart
    signal = by_rule(report, "DEXPI-CONF-035")
    assert sorted((c["classification"], c["count"]) for c in signal) == [
        ("expected", 4),
        ("unclassified", 2),
    ]
    expected = next(c for c in signal if c["classification"] == "expected")
    assert expected["signature"]["recognised"] == {"openEnd": "instrument-supply"}
    assert expected["classifiedBy"] == "recogniser"
    assert expected["recogniser"] == "instrument-supply"
    assert "isa-51-2009" in expected["source"]
    assert "A/S" in expected["reason"]
    assert "HS-70 psig" in expected["reason"]
    # one-ended segments: two patterns
    segments = by_rule(report, "DEXPI-CONF-031")
    assert sorted((c["signature"]["evidence"]["missingEnd"], c["count"]) for c in segments) == [
        ("end", 4),
        ("start", 2),
    ]


def test_dexpi_1_3_and_dexpi_2_0_1_give_the_same_causes() -> None:
    old, new = analyse(V13, CONFIG).report, analyse(V20, CONFIG).report
    assert causes_of(old).keys() == causes_of(new).keys()
    for identifier, cause in causes_of(old).items():
        other = causes_of(new)[identifier]
        for key in ("signature", "classification", "count", "files", "classifiedBy"):
            assert cause.get(key) == other.get(key), (identifier, key)


def test_a_mixed_run_groups_both_versions_into_one_cause(tmp_path: Path) -> None:
    mixed = tmp_path / "mixed"
    shutil.copytree(FIXTURES, mixed)
    report = analyse(mixed, CONFIG).report
    assert report["dexpiVersions"] == ["1.3", "2.0"]
    (expected,) = [
        c for c in by_rule(report, "DEXPI-CONF-035") if c["classification"] != "unclassified"
    ]
    assert expected["count"] == 8
    assert expected["files"] == [
        "dexpi-1.3/sheet-1.xml",
        "dexpi-1.3/sheet-2.xml",
        "dexpi-2.0.1/sheet-1.xml",
        "dexpi-2.0.1/sheet-2.xml",
    ]
    (metadata,) = by_rule(report, "META-FAIR-002")
    assert metadata["count"] == 4


def test_every_finding_belongs_to_exactly_one_cause_and_no_finding_is_lost() -> None:
    report = analyse(FIXTURES, CONFIG).report
    members = [fid for cause in report["causes"] for fid in cause["findingIds"]]
    assert sorted(members) == sorted(f["findingId"] for f in report["findings"])
    assert len(members) == len(set(members))
    causes = {c["causeId"]: c for c in report["causes"]}
    for finding in report["findings"]:
        assert finding["findingId"] in causes[finding["causeId"]]["findingIds"]
    assert sum(c["count"] for c in report["causes"]) == report["summary"]["total"]


def test_causes_are_ranked_defect_unclassified_expected() -> None:
    report = analyse(FIXTURES, CONFIG).report
    order = [c["classification"] for c in report["causes"]]
    ranks = [("defect", "unclassified", "expected").index(item) for item in order]
    assert ranks == sorted(ranks)
    # Within one classification the causes follow severity, then count (most first).
    for classification in ("defect", "unclassified", "expected"):
        keys = [
            (SEVERITY_ORDER.index(c["severity"]), -c["count"])
            for c in report["causes"]
            if c["classification"] == classification
        ]
        assert keys == sorted(keys)


def test_the_causes_do_not_depend_on_the_file_order(tmp_path: Path) -> None:
    reports = []
    for seed in (1, 2):
        folder = tmp_path / str(seed)
        names = sorted(FIXTURES.rglob("*.xml"))
        random.Random(seed).shuffle(names)
        for path in names:
            target = folder / path.relative_to(FIXTURES)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
        reports.append(analyse(folder, CONFIG).report)
    assert reports[0]["causes"] == reports[1]["causes"]


def known_causes_file(tmp_path: Path) -> Path:
    path = tmp_path / "known-causes.yaml"
    path.write_text(
        "version: 1\n"
        "causes:\n"
        "- rule: META-FAIR-002\n"
        "  evidence: {missingItems: [revisionNumber, drawingName]}\n"
        "  classification: defect\n"
        "  reason: The exporter writes no revision number and no drawing name.\n"
        "- rule: DEXPI-CONF-035\n"
        "  recognised: {openEnd: instrument-supply}\n"
        "  classification: expected\n"
        "  reason: Supplies are drawn as open lines.\n"
        "  source: Project drawing standard, section 4\n",
        encoding="utf-8",
    )
    return path


def test_the_known_causes_file_classifies_and_ranks_but_removes_nothing(tmp_path: Path) -> None:
    plain = analyse(V20, CONFIG).report
    config = Configuration(
        output=OutputConfig(timestamp=False),
        causes=CausesConfig(known_causes=known_causes_file(tmp_path)),
    )
    classified = analyse(V20, config).report
    jsonschema.validate(classified, SCHEMA)
    assert [f["findingId"] for f in classified["findings"]] == [
        f["findingId"] for f in plain["findings"]
    ]
    assert classified["summary"] == plain["summary"]
    first = classified["causes"][0]
    assert first["ruleId"] == "META-FAIR-002"
    assert first["classification"] == "defect"
    assert first["knownCauseEntry"] == 1
    supply = next(c for c in classified["causes"] if c["signature"]["recognised"])
    assert supply["classifiedBy"] == "knownCauses"  # the user's entry wins over the recogniser
    assert supply["source"] == "Project drawing standard, section 4"
    assert classified["configuration"]["causes"]["knownCauses"] == "<external>"
    assert len(classified["configuration"]["causes"]["knownCausesSha256"]) == 64
    assert classified["configHash"] != plain["configHash"]
    assert "causes" not in plain["configuration"]


@pytest.mark.parametrize("folder", [V13, V20], ids=["1.3", "2.0.1"])
@pytest.mark.parametrize("text", ["HS-101", "SS 316", "AS BUILT"])
def test_an_open_line_next_to_a_tag_or_a_note_is_not_expected(
    tmp_path: Path, folder: Path, text: str
) -> None:
    """The defect stays among the causes to look at, in both serialisations."""
    sheet = (folder / "sheet-1.xml").read_text(encoding="utf-8")
    assert "HS-70 psig" in sheet
    (tmp_path / "sheet-1.xml").write_text(sheet.replace("HS-70 psig", text), encoding="utf-8")
    signal = by_rule(analyse(tmp_path, CONFIG).report, "DEXPI-CONF-035")
    assert sorted((c["classification"], c["count"]) for c in signal) == [
        ("expected", 1),
        ("unclassified", 2),
    ]


@pytest.mark.parametrize("backwards", [False, True])
def test_a_supply_line_is_recognised_whichever_way_it_is_drawn(
    tmp_path: Path, backwards: bool
) -> None:
    text = (V13 / "sheet-1.xml").read_text(encoding="utf-8")
    drawn = '<Coordinate X="40.0" Y="60.0" Z="0"/><Coordinate X="60.0" Y="60.0" Z="0"/>'
    assert text.count(drawn) == 1
    if backwards:
        points = drawn.replace("/><", "/>|<").split("|")
        text = text.replace(drawn, "".join(reversed(points)))
    bubble = (
        '<Circle Radius="5"><Presentation LineType="0" LineWeight="0.25" R="0" G="0" B="0"/>'
        '<Extent><Min X="30" Y="55" Z="0"/><Max X="40" Y="65" Z="0"/></Extent>'
        '<Position><Location X="35" Y="60" Z="0"/><Axis X="0" Y="0" Z="1"/>'
        '<Reference X="1" Y="0" Z="0"/></Position></Circle>'
    )
    start = text.index(">", text.index('<ProcessInstrumentationFunction ID="PIF_1"')) + 1
    (tmp_path / "sheet-1.xml").write_text(text[:start] + bubble + text[start:], encoding="utf-8")
    causes = by_rule(analyse(tmp_path, CONFIG).report, "DEXPI-CONF-035")
    assert {c["classification"]: c["count"] for c in causes} == {"expected": 2, "unclassified": 1}


def test_user_supply_texts_extend_the_recogniser(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    folder.mkdir()
    text = (V20 / "sheet-1.xml").read_text(encoding="utf-8").replace("FO", "HYD/S")
    (folder / "sheet-1.xml").write_text(text, encoding="utf-8")
    plain = analyse(folder, CONFIG).report
    assert {c["classification"] for c in by_rule(plain, "DEXPI-CONF-035")} == {
        "expected",
        "unclassified",
    }
    known = tmp_path / "known.yaml"
    known.write_text("version: 1\nsupply_texts: [HYD/S]\n", encoding="utf-8")
    config = Configuration(
        output=OutputConfig(timestamp=False), causes=CausesConfig(known_causes=known)
    )
    (cause,) = by_rule(analyse(folder, config).report, "DEXPI-CONF-035")
    assert cause["count"] == 3
    assert "HYD/S" in cause["reason"]


class _Causes(HTMLParser):
    """The headings in order, and the cause blocks with their member findings."""

    def __init__(self) -> None:
        super().__init__()
        self.headings: list[str] = []
        self.causes: list[dict[str, str]] = []
        self.members: dict[str, list[str]] = {}
        self.member_links: list[str] = []
        self._heading = False
        self._current = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {key: value or "" for key, value in attrs}
        if tag == "h2":
            self._heading = True
        if tag == "details" and "cause" in values.get("class", ""):
            self.causes.append(values)
            self._current = values["data-cause"]
            self.members[self._current] = []
        if tag == "li" and values.get("class") == "member":
            self.members[self._current].append(values["data-finding"])
        if tag == "a" and self._current and values.get("class") == "drawing-link":
            self.member_links.append(values["href"])

    def handle_endtag(self, tag: str) -> None:
        if tag == "details":
            self._current = ""

    def handle_data(self, data: str) -> None:
        if self._heading:
            self.headings.append(data)
            self._heading = False


def test_the_report_shows_the_causes_first_with_their_findings(tmp_path: Path) -> None:
    result = analyse(V20, CONFIG)
    write_outputs(result, tmp_path / "out")
    page = (tmp_path / "out" / "report.html").read_text(encoding="utf-8")
    parser = _Causes()
    parser.feed(page)
    assert parser.headings[:3] == ["Summary", "Causes", "Files"]
    assert parser.headings.index("Causes") < parser.headings.index("Findings")
    report = result.report
    assert [c["data-cause"] for c in parser.causes] == [c["causeId"] for c in report["causes"]]
    for cause in report["causes"]:
        assert parser.members[cause["causeId"]] == cause["findingIds"]
    assert {c["data-classification"] for c in parser.causes} == {"expected", "unclassified"}
    assert "badge-expected" in page
    assert parser.member_links  # "show in drawing" from inside a cause
    assert all(link.startswith("graphs/") for link in parser.member_links)
    assert page.count("<tr class='finding") == report["summary"]["total"]  # flat list kept
    assert "Cause: <code class='cause-ref'>" in page


def test_a_report_without_findings_says_there_are_no_causes(tmp_path: Path) -> None:
    source = ROOT / "tests" / "fixtures" / "public" / "dexpi-2.0.1" / "reference_pid.xml"
    result = analyse(source, CONFIG, with_rules=False)  # the reader finds nothing in this file
    assert result.report["causes"] == []
    write_outputs(result, tmp_path, graphs=False)
    assert "No causes: there are no findings." in (tmp_path / "report.html").read_text("utf-8")


def test_the_command_line_takes_a_known_causes_file(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    known = known_causes_file(tmp_path)
    out = tmp_path / "out"
    code = main(
        [
            "analyse",
            str(V20),
            "--out",
            str(out),
            "--no-timestamp",
            "--no-drawing",
            "--no-source",
            "--known-causes",
            str(known),
        ]
    )
    assert code == 0
    report = json.loads((out / "findings.json").read_text(encoding="utf-8"))
    assert report["causes"][0]["classification"] == "defect"
    capsys.readouterr()


def test_a_broken_known_causes_file_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    broken = tmp_path / "known.yaml"
    broken.write_text("version: 1\ncauses: [{rule: X, classification: maybe, reason: r}]\n")
    code = main(["analyse", str(V20), "--out", str(tmp_path / "o"), "--known-causes", str(broken)])
    assert code == 2
    assert "cause 1" in capsys.readouterr().err


def test_the_configuration_file_names_the_known_causes_file(tmp_path: Path) -> None:
    known = known_causes_file(tmp_path)
    config_file = tmp_path / "dexpi-kg.toml"
    config_file.write_text('[causes]\nknown_causes = "known-causes.yaml"\n', encoding="utf-8")
    assert load_configuration(config_file).causes.known_causes == known.resolve()
    config_file.write_text("[causes]\nother = 1\n", encoding="utf-8")
    with pytest.raises(ConfigurationError, match=r"causes\.other"):
        load_configuration(config_file)


def test_the_public_reference_pid_gives_the_same_causes_in_dexpi_1_3_and_2_0_1(
    tmp_path: Path,
) -> None:
    """C01V04 (DEXPI 1.3) and reference_pid.xml (its DEXPI 2.0.1 counterpart) in one run."""
    public = ROOT / "tests" / "fixtures" / "public"
    for source in (
        public / "dexpi-1.3" / "C01V04-VER.EX01.xml",
        public / "dexpi-2.0.1" / "reference_pid.xml",
    ):
        shutil.copyfile(source, tmp_path / source.name)
    report = analyse(tmp_path, CONFIG).report
    assert report["dexpiVersions"] == ["1.3", "2.0"]
    shared = [c for c in report["causes"] if len(c["files"]) == 2]
    assert sorted((c["ruleId"], c["count"]) for c in shared) == [
        ("DEXPI-CONF-031", 4),
        ("DEXPI-CONF-031", 4),
        ("META-FAIR-013", 2),
    ]
