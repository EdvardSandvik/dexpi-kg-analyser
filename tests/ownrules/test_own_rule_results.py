"""What own rules find on real drawings, and how the findings are marked."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from dexpi_kg.api import AnalysisResult, analyse
from dexpi_kg.config import load_configuration
from dexpi_kg.config.model import Configuration, RulesConfig
from dexpi_kg.ownrules import evaluate as evaluate_module
from dexpi_kg.ownrules import parse_own_rules, starter_text
from dexpi_kg.ownrules.trial import DrawingTrial, run_tests, try_on

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
C01 = FIXTURES / "public" / "dexpi-1.3" / "C01V04-VER.EX01.xml"
REFERENCE_2_0 = FIXTURES / "public" / "dexpi-2.0.1" / "reference_pid.xml"


def own_file(*rules: str, top: str = "") -> bytes:
    text = "version: 1\nprefix: ACME\n" + top + ("rules:\n" if rules else "")
    for number, body in enumerate(rules, start=1):
        text += f"- {{id: ACME-{number}, title: T{number}, message: '{{name}}', {body}}}\n"
    return text.encode()


def trial(*rules: str, drawing: Path = C01) -> DrawingTrial:
    return try_on(parse_own_rules(own_file(*rules), "f.yaml").rules, drawing)


def counts(*rules: str, drawing: Path = C01) -> list[tuple[int, int]]:
    return [(r.looked_at, r.findings) for r in trial(*rules, drawing=drawing).rules]


def run(tmp_path: Path, raw: bytes, config: Configuration | None = None) -> AnalysisResult:
    path = tmp_path / "f.yaml"
    path.write_bytes(raw)
    return analyse(C01, config or Configuration(rules=RulesConfig(my_rules=path)))


def test_the_starter_file_works_on_a_public_drawing() -> None:
    rules = parse_own_rules(starter_text().encode(), "my-rules.yaml").rules
    result = try_on(rules, C01)
    assert [(r.looked_at, r.findings) for r in result.rules] == [(2, 0), (19, 2), (19, 0)]
    assert [message for message, _ in result.rules[1].shown] == [
        "Nozzle N3 on T4750 is not connected to anything.",
        "Nozzle N8 on T4750 is not connected to anything.",
    ]


def test_the_same_rules_give_the_same_result_on_dexpi_2_0() -> None:
    rules = parse_own_rules(starter_text().encode(), "my-rules.yaml").rules
    found = try_on(rules, REFERENCE_2_0).rules
    assert [(r.looked_at, r.findings) for r in found] == [(2, 0), (19, 2), (19, 0)]


def test_the_examples_of_the_guide_are_valid_and_run() -> None:
    guide = (ROOT / "docs" / "own-rules.md").read_text(encoding="utf-8")
    blocks = [b for b in re.findall(r"```yaml\n(.*?)```", guide, re.S) if "version: 1" in b]
    assert len(blocks) == 3
    files = [parse_own_rules(block.encode(), "guide.yaml") for block in blocks]
    demo = try_on(files[1].rules, C01)
    assert demo.problem is None
    found = {r.rule.id: (r.looked_at, r.findings) for r in demo.rules}
    assert found["DEMO-001"] == (19, 2)
    assert found["DEMO-002"] == (3, 3)


def test_property_tests() -> None:
    tag = "for_each: Pump, require: {property: TagName, "
    assert counts(
        tag + "present: true}",
        tag + "present: false}",
        tag + "equals: P4711}",
        tag + "one_of: [P4711, P4712]}",
        tag + "at_least: 1}",  # a tag is no number
        "for_each: Pump, require: {property: InsulationType, equals: x}",  # missing: fails
    ) == [(2, 0), (2, 2), (2, 1), (2, 0), (2, 2), (2, 2)]


def test_numbers_and_when() -> None:
    size = "property: NominalDiameterNumericalValueRepresentation"
    result = counts(
        f"for_each: PipingNetworkSegment, when: {{{size}, at_least: 80}}, "
        f"require: {{{size}, at_least: 80}}",
        f"for_each: PipingNetworkSegment, when: {{{size}, at_least: 80}}, "
        f"require: {{{size}, at_most: 79.5}}",
    )
    assert result[0][1] == 0
    assert result[0][0] == result[1][0] == result[1][1] > 0


def test_links_not_and_unique() -> None:
    result = trial(
        "for_each: Equipment, require: {link: HAS_NOZZLE, to: Nozzle}",
        "for_each: Equipment, require: {not: {link: HAS_NOZZLE}}",
        "for_each: Equipment, require: {link: HAS_NOZZLE, to: Pump, at_most: 0}",
        "for_each: Nozzle, require: {unique: SubTagName}",
        "for_each: Pump, require: {unique: TagName}",
    ).rules
    assert result[0].findings + result[1].findings == result[0].looked_at
    assert result[2].findings == 0
    assert result[3].findings > 1  # every vessel numbers its nozzles from N1
    assert result[4].findings == 0


def test_a_custom_property_is_found_by_its_exact_name() -> None:
    result = counts(
        "for_each: Pump, require: {custom_property: TagNameAssignmentClass, present: true}",
        "for_each: Pump, require: {custom_property: NoSuchAttribute, present: true}",
    )
    assert result[1] == (2, 2)


def test_notes_explain_a_rule_that_does_nothing() -> None:
    notes = [
        r.notes
        for r in trial(
            "for_each: Centrifuge, require: {property: TagName, present: true}",
            "for_each: Pump, when: {property: TagName, equals: x}, require: {link: HAS_NOZZLE}",
            "for_each: Pump, enabled: no, require: {property: InsulationType, present: true}",
        ).rules
    ]
    assert notes[0] == ("the drawing has no Centrifuge",)
    assert notes[1] == ("'when' holds for none of the 2 elements",)
    assert notes[2] == (
        "the rule is switched off in the file",
        "none of these elements has the property InsulationType",
    )


def test_a_drawing_that_cannot_be_read_is_a_problem() -> None:
    result = trial("for_each: Pump, require: {link: HAS_NOZZLE}",
                   drawing=FIXTURES / "broken" / "not-xml.xml")  # fmt: skip
    assert result.rules == ()
    assert "could not be read" in (result.problem or "")


def test_findings_are_marked_own_and_form_one_cause_per_rule(tmp_path: Path) -> None:
    result = run(tmp_path, own_file("for_each: Pump, require: {property: TagName, equals: x}"))
    own = [f for f in result.report["findings"] if f["category"] == "own"]
    assert [f["message"] for f in own] == ["P4711", "P4712"]
    assert {f["kind"] for f in own} == {"own"}
    assert {f["evidence"]["ruleFile"] for f in own} == {"f.yaml"}
    assert all("not a requirement of DEXPI" in f["rationale"] for f in own)
    assert len({f["causeId"] for f in own}) == 1
    assert result.report["summary"]["byCategory"]["own"] == 2
    record = result.report["configuration"]["rules"]["ownRules"]
    assert record["file"] == "f.yaml"
    assert record["rules"] == ["ACME-1"]


def test_without_a_rule_file_nothing_mentions_own_rules() -> None:
    report = analyse(C01).report
    assert "own" not in report["summary"]["byCategory"]
    assert "own" not in report["summary"]["byKind"]
    assert "ownRules" not in report["configuration"]["rules"]


def test_a_rule_can_be_switched_off_and_a_pack_does_not_matter(tmp_path: Path) -> None:
    body = "for_each: Pump, require: {property: TagName, equals: x}"
    path = tmp_path / "f.yaml"
    path.write_bytes(own_file(body, body + ", enabled: false"))
    config = Configuration(rules=RulesConfig(pack="minimal", my_rules=path))
    ids = [f.rule_id for f in analyse(C01, config).findings if f.category == "own"]
    assert ids == ["ACME-1", "ACME-1"]


def test_built_in_changes_apply_below_the_configuration_file(tmp_path: Path) -> None:
    before = [f.rule_id for f in analyse(C01).findings]
    first, second = sorted(set(before))[:2]
    (tmp_path / "f.yaml").write_text(
        f"version: 1\nbuilt_in: {{{first}: {{enabled: no}}, {second}: {{severity: critical}}}}\n"
    )
    toml = tmp_path / "c.toml"
    toml.write_text('[rules]\nmy_rules = "f.yaml"\n')
    result = analyse(C01, load_configuration(toml))
    assert first not in {f.rule_id for f in result.findings}
    assert {f.severity for f in result.findings if f.rule_id == second} == {"critical"}
    toml.write_text(f'[rules]\nmy_rules = "f.yaml"\n[rules.overrides.{first}]\nenabled = true\n')
    assert first in {f.rule_id for f in analyse(C01, load_configuration(toml)).findings}


def test_the_findings_of_one_rule_are_bounded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(evaluate_module, "MAX_FINDINGS", 1)
    raw = own_file("for_each: Pump, require: {property: TagName, equals: x}")
    own = [f.message for f in run(tmp_path, raw).findings if f.category == "own"]
    assert sorted(own) == ["1 more findings of this rule are left out.", "P4711"]


def test_tests_in_the_file(tmp_path: Path) -> None:
    (tmp_path / "a.xml").write_bytes(C01.read_bytes())
    (tmp_path / "out.xml").symlink_to(C01)
    tests = ", ".join(
        f"{{file: {name}, findings: {n}}}"
        for name, n in (("a.xml", 2), ("a.xml", 1), ("none.xml", 0), ("out.xml", 2))
    )
    raw = own_file(f"for_each: Pump, require: {{property: TagName, equals: x}}, tests: [{tests}]")
    results = run_tests(parse_own_rules(raw, "f.yaml"), tmp_path)
    assert [r.passed for r in results] == [True, False, False, False]
    assert "no such drawing" in (results[2].problem or "")
    assert "outside the folder" in (results[3].problem or "")
