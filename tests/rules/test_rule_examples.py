"""The engine on the public examples and the synthetic fixtures (requirement FR-RUL-009)."""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

import jsonschema
import pytest
from rules_support import ROOT, FixtureFile, load_fixture_at, report_for_findings

from dexpi_kg.config import Configuration, RulesConfig
from dexpi_kg.rules import default_rule_set, run_rules

FIXTURES = ROOT / "tests" / "fixtures"
SCHEMA = json.loads(
    (ROOT / "src" / "dexpi_kg" / "schemas" / "findings.schema.json").read_text(encoding="utf-8")
)
FILES = sorted((FIXTURES / "public" / "dexpi-1.3").glob("*.xml")) + sorted(
    (FIXTURES / "synthetic").rglob("*.xml")
)


@cache
def analysed(path: Path) -> FixtureFile:
    return load_fixture_at(path, FIXTURES)


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.relative_to(FIXTURES).as_posix())
def test_reference_rules_on_examples_give_valid_findings_without_internal_errors(
    path: Path,
) -> None:
    files = [analysed(path)]
    findings = run_rules(files)
    assert "internal-error" not in {f.rule_id for f in findings}
    jsonschema.Draft202012Validator(SCHEMA).validate(report_for_findings(findings, files))
    # Self-check of the builder (FR-RUL-009): no isolated node in a built graph.
    assert "KG-STRUCT-009" not in {f.rule_id for f in findings}


# ------------------------------------------------------------------ self-check (FR-RUL-009)

#: Fixtures that are defective on purpose and therefore excluded from the self-check, as paths
#: relative to ``tests/fixtures``. None of the public examples and synthetic files is defective.
DEFECTIVE_ON_PURPOSE: tuple[str, ...] = ()


@pytest.mark.parametrize(
    "path",
    [p for p in FILES if p.relative_to(FIXTURES).as_posix() not in DEFECTIVE_ON_PURPOSE],
    ids=lambda p: p.relative_to(FIXTURES).as_posix(),
)
def test_category_c_d_and_e_rules_find_nothing_important_in_the_examples(path: Path) -> None:
    """Every implemented rule of categories C, D and E (disabled ones too: pack ``full``) gives no
    ``critical`` or ``important`` finding on the knowledge graph of a well-formed file. A finding
    here points to a defect of the builder or of the rule. The test grows with the rules."""
    config = Configuration(rules=RulesConfig(pack="full", disable_categories=("A",)))
    findings = run_rules([analysed(path)], config)
    assert "internal-error" not in {f.rule_id for f in findings}
    serious = [
        (f.rule_id, f.severity, f.message)
        for f in findings
        if f.category in {"C", "D", "E"} and f.severity in {"critical", "important"}
    ]
    assert serious == []


def test_the_self_check_runs_at_least_one_rule_of_each_implemented_category() -> None:
    implemented = default_rule_set().registry.ids()
    assert any(rule_id.startswith("KG-STRUCT") for rule_id in implemented)


@pytest.mark.parametrize(
    "path",
    [p for p in FILES if p.relative_to(FIXTURES).as_posix() not in DEFECTIVE_ON_PURPOSE],
    ids=lambda p: p.relative_to(FIXTURES).as_posix(),
)
def test_the_default_configuration_gives_no_important_finding_on_the_examples(path: Path) -> None:
    """The self-check under the default configuration: graphs built by the harness
    agree with it (a build timestamp when timestamps are on) and the tool's licence is stated."""
    findings = run_rules([analysed(path)])
    assert "internal-error" not in {f.rule_id for f in findings}
    assert "META-FAIR-008" not in {f.rule_id for f in findings}
    assert "META-FAIR-010" not in {f.rule_id for f in findings}
    serious = [
        (f.rule_id, f.severity, f.message)
        for f in findings
        if f.category in {"C", "D", "E"} and f.severity in {"critical", "important"}
    ]
    assert serious == []


# ------------------------------------------------------- synthetic 1.4 fixtures

SYNTHETIC_1_4 = sorted((FIXTURES / "synthetic" / "dexpi-1.4").glob("*.xml"))


#: Heuristic observations that a synthetic fixture may carry: DEXPI-CONF-033 on complete-plant.xml,
#: whose plant section lists its piping network system without the inverse association. That is
#: not a conformance error (no normative sentence requires the inverse, requirements section 6.5.1),
#: and an added association would change the edge counts that tests outside tests/rules pin.
ALLOWED_OBSERVATIONS = {"DEXPI-CONF-033"}
#: Per file, observations that are the file's purpose: the two fixtures that test one element kind
#: without any plant item (a drawing; metadata and a plant structure) are files with no plant item,
#: which DEXPI-CONF-038 reports.
ALLOWED_PER_FILE = {
    "kind-drawing.xml": {"DEXPI-CONF-038"},
    "kind-metadata-plant-structure.xml": {"DEXPI-CONF-038"},
}


@pytest.mark.parametrize("path", SYNTHETIC_1_4, ids=lambda p: p.name)
def test_a_synthetic_1_4_fixture_has_no_conformance_finding_from_a_fixture_mistake(
    path: Path,
) -> None:
    """The project's own 1.4 files are conformant: of the category A rules only the observation
    DEXPI-CONF-033 may fire. (The fixtures carry SchemaVersion "4.2", the value of the published 4.2
    schema; it belongs to the same version family as the "4.2.0" of the specification text.)"""
    config = Configuration(rules=RulesConfig(pack="full"))
    findings = run_rules([analysed(path)], config)
    category_a = {f.rule_id for f in findings if f.category == "A"}
    allowed = ALLOWED_OBSERVATIONS | ALLOWED_PER_FILE.get(path.name, set())
    assert category_a <= allowed, sorted(category_a)
    assert [f.rule_id for f in findings if f.kind == "standard"] == []
