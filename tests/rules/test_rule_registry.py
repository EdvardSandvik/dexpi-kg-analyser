"""The registry, the start-up consistency check and the list of pending rules."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from dexpi_kg.config import catalogue_rules
from dexpi_kg.rules import Registry, RuleEngineError, default_rule_set
from dexpi_kg.rules.pending import NOT_YET_IMPLEMENTED
from dexpi_kg.rules.registry import FunctionRule, RuleSet

REFERENCE_RULES = {"DEXPI-CONF-001", "DEXPI-CONF-010", "DEXPI-CONF-022", "KG-STRUCT-009"}


def noop(rule_id: str) -> FunctionRule:
    return FunctionRule(rule_id, lambda ctx: iter(()))


def throwaway_registry(rule_set: RuleSet, *, leave_out: str | None = None) -> Registry:
    """A registry of do-nothing rules for every catalogue rule except ``leave_out``."""
    return Registry(noop(str(rule["id"])) for rule in rule_set.catalogue if rule["id"] != leave_out)


def throwaway_rule_set() -> RuleSet:
    """The catalogue with a throwaway registry that implements every rule: nothing is pending.

    The tests of the start-up check change this set, so they do not depend on how many real rules
    exist (the real list of pending rules is empty).
    """
    catalogue = default_rule_set().catalogue
    rule_set = RuleSet(catalogue=catalogue, registry=Registry(), pending=frozenset())
    return replace(rule_set, registry=throwaway_registry(rule_set))


def test_the_default_rule_set_is_consistent() -> None:
    rule_set = default_rule_set()
    rule_set.verify()
    catalogue_ids = {rule["id"] for rule in catalogue_rules()}
    assert rule_set.registry.ids() >= REFERENCE_RULES  # later briefs add rules
    assert rule_set.registry.ids() | set(NOT_YET_IMPLEMENTED) == catalogue_ids
    assert rule_set.registry.ids().isdisjoint(NOT_YET_IMPLEMENTED)


def test_the_pending_list_follows_the_catalogue_order_without_duplicates() -> None:
    pending = set(NOT_YET_IMPLEMENTED)
    in_catalogue_order = [r["id"] for r in catalogue_rules() if r["id"] in pending]
    assert list(NOT_YET_IMPLEMENTED) == in_catalogue_order
    implemented = default_rule_set().registry.ids()
    assert len(NOT_YET_IMPLEMENTED) == len(catalogue_rules()) - len(implemented)


def test_a_registered_function_is_returned_unchanged() -> None:
    registry = Registry()

    @registry.register("DEXPI-CONF-010")
    def check(ctx: Any) -> Any:
        return iter(())

    assert registry.get("DEXPI-CONF-010") is not None
    assert callable(check)


def test_a_second_registration_is_refused() -> None:
    registry = Registry([noop("DEXPI-CONF-010")])
    with pytest.raises(RuleEngineError, match="registered twice"):
        registry.add(noop("DEXPI-CONF-010"))


@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        (
            lambda rs: replace(rs, registry=throwaway_registry(rs, leave_out="NAME-ID-001")),
            "neither implemented",
        ),
        (lambda rs: replace(rs, pending=rs.pending | {"DEXPI-CONF-010"}), "both implemented"),
        (lambda rs: replace(rs, pending=rs.pending | {"NO-SUCH-001"}), "not in the catalogue"),
        (
            lambda rs: replace(rs, registry=rs.registry.replacing(noop("NO-SUCH-001"))),
            "implemented but not in the catalogue",
        ),
    ],
    ids=["forgotten", "both", "unknown pending", "unknown implementation"],
)
def test_an_inconsistent_rule_set_is_a_packaging_error(change: Any, fragment: str) -> None:
    with pytest.raises(RuleEngineError, match=fragment):
        change(throwaway_rule_set()).verify()


def test_the_throwaway_rule_set_is_consistent() -> None:
    throwaway_rule_set().verify()


def test_a_duplicate_catalogue_identifier_is_refused() -> None:
    rule_set = default_rule_set()
    doubled = replace(rule_set, catalogue=(*rule_set.catalogue, rule_set.catalogue[0]))
    with pytest.raises(RuleEngineError, match="twice"):
        doubled.verify()


def test_phase_four_gate_every_catalogue_rule_is_implemented() -> None:
    assert NOT_YET_IMPLEMENTED == ()
    assert default_rule_set().registry.ids() == {rule["id"] for rule in catalogue_rules()}
