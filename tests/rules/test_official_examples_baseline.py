"""The expected-count baseline on the 35 official examples and the policies on it.

FR-RUL-011: the baseline `tests/rules/baseline/official_examples.json` is recomputed and any
difference fails. FR-RUL-010: findings of `standard` rules carry a known deviation, `best-practice`
and `heuristic` rules give nothing `critical`, and the catalogue expectation of every rule agrees
with the measurement. FR-RUL-009: the analyser's own graphs raise nothing `critical` or `important`
from the categories C, D and E.

The measurement is the pipeline run of `scripts/baseline_official_examples.py` (pack ``full``,
default parameters, timestamps on). It needs the Proteus XSD cache (`make xsd`).
"""

from __future__ import annotations

import json
import sys
from functools import cache
from typing import Any

import pytest
import yaml
from rules_support import ROOT, xsd_cache_present

sys.path.insert(0, str(ROOT / "scripts"))
import baseline_official_examples as baseline_script

RUN_KEY = baseline_script.RUN_KEY

pytestmark = pytest.mark.skipif(
    not xsd_cache_present(), reason="the Proteus XSD cache is missing (make xsd)"
)


@cache
def _result() -> Any:
    return baseline_script.run_examples()


@cache
def _measured() -> dict[str, Any]:
    return baseline_script.measure(_result())


def test_the_baseline_equals_a_fresh_measurement() -> None:
    stored = baseline_script.BASELINE.read_text(encoding="utf-8")
    fresh = baseline_script.render(_measured())
    assert stored == fresh, (
        "The findings of the rules on the 35 official examples differ from "
        "tests/rules/baseline/official_examples.json. A change must be reviewed (FR-RUL-011): "
        "decide whether the new counts are right (a rule or the reader changed on purpose) or a "
        "regression, then regenerate with `make baseline` (or `.venv/bin/python "
        "scripts/baseline_official_examples.py --write`) and update the official_examples "
        "entries of rules/catalogue.yaml."
    )


def test_the_baseline_covers_all_catalogue_rules_and_all_examples() -> None:
    catalogue = yaml.safe_load((ROOT / "rules" / "catalogue.yaml").read_text(encoding="utf-8"))
    ids = {rule["id"] for rule in catalogue["rules"] if rule.get("status") != "withdrawn"}
    stored = json.loads(baseline_script.BASELINE.read_text(encoding="utf-8"))
    assert set(stored["rules"]) == ids
    assert stored["files"] == 35


def test_the_catalogue_expectation_of_every_rule_agrees_with_the_baseline() -> None:
    """FR-RUL-010 (d) and (e): "fires" exactly when the measurement finds something."""
    catalogue = yaml.safe_load((ROOT / "rules" / "catalogue.yaml").read_text(encoding="utf-8"))
    stored = json.loads(baseline_script.BASELINE.read_text(encoding="utf-8"))
    for rule in catalogue["rules"]:
        if rule.get("status") == "withdrawn":
            continue
        row = stored["rules"][rule["id"]]
        expectation = rule["official_examples"]
        assert expectation["expectation"] == ("fires" if row["findings"] else "silent"), rule["id"]
        assert (
            f"{row['findings']} findings in {row['files']} of 35 files" in expectation["basis"]
        ), rule["id"]
        if not rule["enabled_by_default"]:
            assert "disabled by default" in expectation["basis"], rule["id"]


def test_every_standard_finding_has_a_known_deviation() -> None:
    """FR-RUL-010 (1): an unlisted `standard` finding fails until a row of requirements 6.5.1
    exists with a citation, or the rule is corrected. There is no allow list."""
    unlisted = sorted(
        {
            f.rule_id
            for f in _result().findings
            if f.kind == "standard" and "knownDeviation" not in f.evidence
        }
    )
    assert unlisted == [], (
        f"standard findings without a known deviation from {unlisted}: add a row to requirements "
        "6.5.1 (with a citation) or correct the rule"
    )


def test_the_baseline_counts_every_example_and_rule_and_any_cell_change_fails() -> None:
    """FR-RUL-011: the stored counts per official example and rule equal a fresh measurement,
    cell by cell, and add up to the per-rule totals. The message names the changed cells."""
    stored = json.loads(baseline_script.BASELINE.read_text(encoding="utf-8"))["rules"]
    fresh = _measured()["rules"]
    changed = [
        (
            rule_id,
            name,
            stored[rule_id]["byFile"].get(name, 0),
            fresh[rule_id]["byFile"].get(name, 0),
        )
        for rule_id in sorted(stored)
        for name in sorted(set(stored[rule_id]["byFile"]) | set(fresh[rule_id]["byFile"]))
        if stored[rule_id]["byFile"].get(name, 0) != fresh[rule_id]["byFile"].get(name, 0)
    ]
    assert changed == [], f"cells (rule, example, stored, measured) differ: {changed}"
    for rule_id, row in stored.items():
        assert sum(row["byFile"].values()) == row["findings"], rule_id
        assert len(row["byFile"]) == row["files"] or RUN_KEY in row["byFile"], rule_id


def test_a_known_deviation_names_a_row_of_the_catalogue_and_has_severity_minor() -> None:
    """FR-RUL-010 (4): a finding with a known deviation is `minor`; every set key is listed."""
    catalogue = yaml.safe_load((ROOT / "rules" / "catalogue.yaml").read_text(encoding="utf-8"))
    listed = {kd for rule in catalogue["rules"] for kd in rule["known_deviations"]}
    for finding in _result().findings:
        key = finding.evidence.get("knownDeviation")
        if key is not None:
            assert key in listed, (finding.rule_id, key)
            assert finding.severity == "minor", (finding.rule_id, key)


def test_no_critical_finding_comes_from_a_best_practice_or_heuristic_rule() -> None:
    """FR-RUL-010 (c) over every rule, including those disabled by default."""
    critical = [
        (f.rule_id, f.location.file, f.message)
        for f in _result().findings
        if f.kind in {"best-practice", "heuristic"} and f.severity == "critical"
    ]
    assert critical == []


def test_standard_rules_are_not_disabled_because_they_fire() -> None:
    stored = json.loads(baseline_script.BASELINE.read_text(encoding="utf-8"))
    for rule_id, row in stored["rules"].items():
        if row["kind"] == "standard":
            assert row["enabledByDefault"] is True, rule_id


def test_the_pipeline_run_has_no_internal_error_and_no_reader_finding() -> None:
    reserved = [f.rule_id for f in _result().findings if f.category in {"parse", "internal"}]
    assert reserved == []


def test_self_check_the_analysers_own_graphs_raise_nothing_important_from_categories_c_d_e() -> (
    None
):
    """FR-RUL-009 on the real pipeline: 0 findings of severity `critical` or `important`."""
    serious = [
        (f.rule_id, f.location.file, f.severity, f.message)
        for f in _result().findings
        if f.category in {"C", "D", "E"} and f.severity in {"critical", "important"}
    ]
    assert serious == []
