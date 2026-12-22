"""Every catalogue rule has a positive and a negative fixture (FR-RUL-004).

``test_rule_fixtures.py`` builds its cases from the fixtures with status ``present``, so a rule set
back to ``planned`` with its files deleted would pass there. This test reads the catalogue and fails
for any rule that lacks either fixture, whatever the status says.
"""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from rules_support import ROOT

ALL_ENTRIES: list[dict[str, Any]] = yaml.safe_load(
    (ROOT / "rules" / "catalogue.yaml").read_text(encoding="utf-8")
)["rules"]
#: The active rules; a withdrawn rule has no fixtures.
CATALOGUE = [rule for rule in ALL_ENTRIES if rule.get("status", "active") == "active"]


@pytest.mark.parametrize("rule", CATALOGUE, ids=lambda rule: rule["id"])
@pytest.mark.parametrize("polarity", ["positive", "negative"])
def test_the_rule_has_the_fixture_with_status_present_and_a_file_on_disk(
    rule: dict[str, Any], polarity: str
) -> None:
    fixture = rule["fixtures"][polarity]
    assert fixture["status"] == "present", f"{rule['id']} {polarity}: status {fixture['status']}"
    path = ROOT / fixture["path"]
    assert path.is_file(), f"{rule['id']} {polarity}: {fixture['path']} does not exist"
    assert path.stat().st_size > 0, f"{rule['id']} {polarity}: {fixture['path']} is empty"
    assert path.with_name(path.name + ".expected.json").is_file(), (
        f"{rule['id']} {polarity}: the sidecar of {fixture['path']} does not exist"
    )


def test_the_catalogue_has_100_active_rules_and_2_withdrawn() -> None:
    assert len(CATALOGUE) == 100
    assert len(ALL_ENTRIES) - len(CATALOGUE) == 2
