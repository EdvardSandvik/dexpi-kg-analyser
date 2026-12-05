"""The fixture harness (decision record 0011, section 11; requirements FR-RUL-004, NFR-TEST-002).

For every catalogue rule whose fixtures are ``present``: the positive fixture fires the rule with
the count and locations of its sidecar ``<fixture>.expected.json``, and the negative fixture does
not fire it. The sidecar format is described in ``tests/fixtures/rules/README.md``.
"""

from __future__ import annotations

from typing import Any

import pytest
from rules_support import (
    ROOT,
    RULE_FIXTURES,
    compare_with_expected,
    configuration_for,
    load_fixture,
    read_sidecar,
    skip_if_xsd_missing,
)

from dexpi_kg.config import catalogue_rules
from dexpi_kg.rules import default_rule_set, run_rules

CASES = [
    pytest.param(rule, kind, id=f"{rule['id']}-{kind}")
    for rule in catalogue_rules()
    for kind in ("positive", "negative")
    if rule["fixtures"][kind]["status"] == "present"
]


@pytest.mark.parametrize(("rule", "kind"), CASES)
def test_fixture_fires_as_expected(rule: dict[str, Any], kind: str) -> None:
    skip_if_xsd_missing(rule)
    fixture = rule["fixtures"][kind]
    path = ROOT / fixture["path"]
    expected = read_sidecar(path, rule["id"])
    if kind == "negative":
        assert expected == [], f"{path.name}: a negative fixture expects no finding"
    else:
        assert expected, f"{path.name}: a positive fixture expects at least one finding"
    config = configuration_for(rule["id"], fixture.get("config"))
    findings = run_rules(load_fixture(path), config)
    compare_with_expected(rule["id"], findings, expected)
    assert not [f for f in findings if f.rule_id == "internal-error"]


def test_the_meta_test_covers_the_reference_rules() -> None:
    covered = {case.values[0]["id"] for case in CASES}
    assert covered >= {"DEXPI-CONF-001", "DEXPI-CONF-010", "DEXPI-CONF-022", "KG-STRUCT-009"}


def test_present_fixtures_belong_to_implemented_rules() -> None:
    implemented = default_rule_set().registry.ids()
    for rule in catalogue_rules():
        present = [f for f in rule["fixtures"].values() if f["status"] == "present"]
        assert not present or rule["id"] in implemented, rule["id"]


def test_every_file_in_a_fixture_folder_is_declared() -> None:
    """No orphan fixtures: each file is a declared fixture or the sidecar of one."""
    declared: set[str] = set()
    for rule in catalogue_rules():
        for fixture in rule["fixtures"].values():
            if fixture["status"] == "present":
                declared.add(fixture["path"])
                declared.add(fixture["path"] + ".expected.json")
    found = {
        path.relative_to(ROOT).as_posix()
        for path in RULE_FIXTURES.rglob("*")
        if path.is_file() and path.name != "README.md"
    }
    assert found == declared
