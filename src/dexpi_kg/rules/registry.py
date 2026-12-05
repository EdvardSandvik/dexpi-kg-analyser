"""The registry: implementations by catalogue identifier, and the start-up consistency check.

Decision record 0011, sections 1 and 3. ``rules/catalogue.yaml`` fixes what a rule is; code
registers one function per identifier. At start-up the engine checks that every catalogue rule is
either implemented or listed in :data:`dexpi_kg.rules.pending.NOT_YET_IMPLEMENTED`, that nothing
is both, and that no implementation lacks a catalogue entry. A mismatch is a packaging error.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from dexpi_kg.config.catalogue import catalogue_rules
from dexpi_kg.rules.base import LAYER_ORDER, Rule, RuleEngineError, Violation
from dexpi_kg.rules.context import RuleContext
from dexpi_kg.rules.pending import NOT_YET_IMPLEMENTED

RuleFunction = Callable[[RuleContext], Iterable[Violation]]


@dataclass(frozen=True, slots=True)
class FunctionRule:
    """A plain function registered as a rule."""

    rule_id: str
    function: RuleFunction

    def check(self, ctx: RuleContext) -> Iterable[Violation]:
        """Run the function."""
        return self.function(ctx)


class Registry:
    """Rule implementations keyed by catalogue identifier."""

    def __init__(self, rules: Iterable[Rule] = ()) -> None:
        self._rules: dict[str, Rule] = {}
        for rule in rules:
            self.add(rule)

    def add(self, rule: Rule) -> None:
        """Register an implementation; a second one for the same identifier is an error."""
        if rule.rule_id in self._rules:
            raise RuleEngineError(f"{rule.rule_id} is registered twice")
        self._rules[rule.rule_id] = rule

    def register(self, rule_id: str) -> Callable[[RuleFunction], RuleFunction]:
        """Decorator that registers a function under ``rule_id`` and returns it unchanged."""

        def decorate(function: RuleFunction) -> RuleFunction:
            self.add(FunctionRule(rule_id, function))
            return function

        return decorate

    def get(self, rule_id: str) -> Rule | None:
        """The implementation of ``rule_id``, or ``None``."""
        return self._rules.get(rule_id)

    def ids(self) -> frozenset[str]:
        """The identifiers that have an implementation."""
        return frozenset(self._rules)

    def replacing(self, rule: Rule) -> Registry:
        """A copy in which ``rule`` replaces the implementation with the same identifier."""
        copy = Registry(r for rid, r in self._rules.items() if rid != rule.rule_id)
        copy.add(rule)
        return copy


#: The registry that the rule modules in :mod:`dexpi_kg.rules.implementations` fill.
DEFAULT_REGISTRY = Registry()
register = DEFAULT_REGISTRY.register


@dataclass(frozen=True, slots=True, kw_only=True)
class RuleSet:
    """The catalogue, the implementations and the explicit list of rules not yet implemented."""

    catalogue: tuple[Mapping[str, Any], ...]
    registry: Registry
    pending: frozenset[str]

    def verify(self) -> None:
        """Raise :class:`RuleEngineError` when the three do not fit together."""
        problems: list[str] = []
        ids = [rule["id"] for rule in self.catalogue]
        if len(set(ids)) != len(ids):
            problems.append("the catalogue lists an identifier twice")
        catalogue_ids = frozenset(ids)
        implemented = self.registry.ids()
        for label, unknown in (
            ("implemented but not in the catalogue", implemented - catalogue_ids),
            (
                "listed as not yet implemented but not in the catalogue",
                self.pending - catalogue_ids,
            ),
            ("both implemented and listed as not yet implemented", implemented & self.pending),
            (
                "neither implemented nor listed as not yet implemented",
                catalogue_ids - implemented - self.pending,
            ),
        ):
            if unknown:
                problems.append(f"{label}: {', '.join(sorted(unknown))}")
        for rule in self.catalogue:
            layer = rule["detection"]["layer"]
            if layer not in LAYER_ORDER:
                problems.append(f"{rule['id']} has the unknown layer {layer!r}")
            elif layer in ("xsd", "raw-xml") and rule["category"] != "A":
                problems.append(f"{rule['id']} uses layer {layer} outside category A (FR-RUL-007)")
        if problems:
            raise RuleEngineError("rule set inconsistent: " + "; ".join(problems))


def default_rule_set() -> RuleSet:
    """The catalogue with the registered implementations and the pending list."""
    importlib.import_module("dexpi_kg.rules.implementations")
    return RuleSet(
        catalogue=catalogue_rules(),
        registry=DEFAULT_REGISTRY,
        pending=frozenset(NOT_YET_IMPLEMENTED),
    )
