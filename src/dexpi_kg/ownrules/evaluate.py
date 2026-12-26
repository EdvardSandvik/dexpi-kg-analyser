"""Run own rules on a knowledge graph, as rules of the engine (decision record 0015, decision 3).

:func:`with_own_rules` adds the rules of a file to a rule set. The engine then treats them like any
other rule: it isolates their errors, completes the locations and orders the findings.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any

from dexpi_kg.config.model import Configuration, RuleOverride
from dexpi_kg.kg.graph import KnowledgeGraph
from dexpi_kg.ownrules.model import (
    OWN_CATEGORY,
    OWN_KIND,
    Condition,
    LinkTest,
    OwnRule,
    OwnRuleFile,
    PropertyTest,
    UniqueTest,
)
from dexpi_kg.ownrules.names import graph_name, is_class, names, owning_links, property_name
from dexpi_kg.ownrules.parser import PLACEHOLDER, tested_properties
from dexpi_kg.rules.base import Location, Violation
from dexpi_kg.rules.context import RuleContext
from dexpi_kg.rules.registry import FunctionRule, Registry, RuleSet

#: The findings one rule may give on one file; one more finding says how many are left out.
MAX_FINDINGS = 1000
#: The longest value shown in a message, in characters.
MAX_VALUE = 200
NO_VALUE = "(none)"

_NUMBER = re.compile(r"[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d{1,3})?")
_DEFAULT_FIX = "Correct the element in the drawing tool and export the file again."


class ElementReader:
    """Reads the elements of one graph with the names of a rule file."""

    def __init__(self, graph: KnowledgeGraph) -> None:
        self.graph = graph
        self._by_kind: dict[tuple[str | None, str], list[str]] = {}
        for iri in graph.nodes():
            self._by_kind.setdefault(self._kind(iri), []).append(iri)
        self._generic: dict[str, Mapping[str, tuple[tuple[str, bool], ...]]] = {}

    def _kind(self, iri: str) -> tuple[str | None, str]:
        dexpi_class = self.graph.properties(iri).get("dexpiClass")
        return (None if dexpi_class is None else str(dexpi_class), self.graph.label(iri))

    def elements(self, classes: Iterable[str]) -> list[str]:
        """The elements of any of ``classes`` and of the classes below them, in IRI order."""
        wanted = tuple(classes)
        return sorted(
            iri
            for kind, members in self._by_kind.items()
            if any(is_class(*kind, name) for name in wanted)
            for iri in members
        )

    def _generic_values(self, iri: str) -> Mapping[str, tuple[tuple[str, bool], ...]]:
        """The generic attributes of an element: name -> (value, whether DEXPI defines it)."""
        if iri not in self._generic:
            found: dict[str, tuple[tuple[str, bool], ...]] = {}
            text = self.graph.properties(iri).get("genericAttributes")
            for item in json.loads(str(text)) if text else ():
                value = item.get("value")
                if value is None or not str(value).strip():
                    continue
                entry = (str(value), item.get("set") == "DexpiAttributes")
                found[item["name"]] = (*found.get(item["name"], ()), entry)
            self._generic[iri] = found
        return self._generic[iri]

    def value(self, iri: str, name: str, *, custom: bool = False) -> str | None:
        """The value of a property as text, or ``None`` when it is missing or empty."""
        generic = self._generic_values(iri)
        if custom:
            return next((value for value, _ in generic.get(name, ())), None)
        value = self.graph.properties(iri).get(graph_name(name))
        if value is not None:
            text = str(value).lower() if isinstance(value, bool) else str(value)
            if text.strip():
                return text
        for alias in sorted(names().properties[name]):
            for text, standard in generic.get(alias, ()):
                if standard:
                    return text
        return None

    def linked(self, iri: str, test: LinkTest) -> int:
        """The number of different elements that a link test counts."""
        found: set[str] = set()
        if test.direction in ("out", "any"):
            found.update(e.target for e in self.graph.out_edges(iri, test.link))
        if test.direction in ("in", "any"):
            found.update(e.source for e in self.graph.in_edges(iri, test.link))
        if test.to is None:
            return len(found)
        return sum(1 for other in found if is_class(*self._kind(other), test.to))

    def owner(self, iri: str) -> str:
        """The name of the element that holds this one, for example the vessel of a nozzle."""
        for edge in self.graph.in_edges(iri):
            if edge.type in owning_links() and self.graph.label(edge.source) != "DexpiModel":
                return self.name(edge.source)
        return NO_VALUE

    def name(self, iri: str) -> str:
        """The display name of an element."""
        return str(self.graph.properties(iri).get("displayName") or NO_VALUE)


def _as_number(text: str) -> float | None:
    return float(text) if len(text) < 100 and _NUMBER.fullmatch(text.strip()) else None


def _value_passes(value: str | None, test: PropertyTest) -> bool:
    if test.present is not None:
        return (value is not None) == test.present
    if value is None:
        return False
    if test.pattern is not None:
        return test.pattern.matches(value)
    if test.one_of:
        return value in test.one_of
    number = _as_number(value)
    return (
        number is not None
        and (test.at_least is None or number >= test.at_least)
        and (test.at_most is None or number <= test.at_most)
    )


def passes(reader: ElementReader, iri: str, condition: Condition) -> bool:
    """Whether an element meets a condition (``unique`` looks at all elements: see below)."""
    if isinstance(condition, PropertyTest):
        value = reader.value(iri, condition.name, custom=condition.custom)
        return _value_passes(value, condition)
    if isinstance(condition, LinkTest):
        count = reader.linked(iri, condition)
        return count >= (condition.at_least or 0) and (
            condition.at_most is None or count <= condition.at_most
        )
    if isinstance(condition, UniqueTest):
        raise TypeError("'unique' compares elements and cannot be tested on one")
    if condition.mode == "not":
        return not passes(reader, iri, condition.items[0])
    combine = all if condition.mode == "all" else any
    return combine(passes(reader, iri, item) for item in condition.items)


def looked_at(reader: ElementReader, rule: OwnRule) -> list[str]:
    """The elements a rule judges: those of its classes for which ``when`` holds."""
    found = reader.elements(rule.for_each)
    if rule.when is None:
        return found
    return [iri for iri in found if passes(reader, iri, rule.when)]


def failing(reader: ElementReader, rule: OwnRule, elements: Iterable[str]) -> list[str]:
    """The elements among ``elements`` that do not meet ``require``."""
    if not isinstance(rule.require, UniqueTest):
        return [iri for iri in elements if not passes(reader, iri, rule.require)]
    by_value: dict[str, list[str]] = {}
    for iri in elements:
        value = reader.value(iri, rule.require.name, custom=rule.require.custom)
        if value is not None:  # a missing value is not a duplicate; use 'present' to require it
            by_value.setdefault(value, []).append(iri)
    return sorted(iri for shared in by_value.values() if len(shared) > 1 for iri in shared)


def _shown(value: str | None) -> str:
    text = NO_VALUE if value is None else " ".join(value.split())
    return text if len(text) <= MAX_VALUE else text[: MAX_VALUE - 1] + "…"


def _read_by(rule: OwnRule) -> tuple[tuple[str, bool], ...]:
    """The properties a rule tests, as ``(name, custom)``."""
    both = (*tested_properties(rule.when), *tested_properties(rule.require))
    return tuple(dict.fromkeys(both))


def describe(reader: ElementReader, iri: str, rule: OwnRule) -> str:
    """The message of ``rule`` for one element, with the placeholders filled in."""
    custom = {name for name, is_custom in _read_by(rule) if is_custom}

    def fill(found: re.Match[str]) -> str:
        name = found.group(1)
        if name == "name":
            return _shown(reader.name(iri))
        if name == "owner":
            return _shown(reader.owner(iri))
        if name in custom:
            return _shown(reader.value(iri, name, custom=True))
        return _shown(reader.value(iri, property_name(name)))

    return PLACEHOLDER.sub(fill, rule.message)


def _implementation(rule: OwnRule, file_name: str, readers: _Readers) -> FunctionRule:
    read = _read_by(rule)

    def check(ctx: RuleContext) -> Iterable[Violation]:
        graph = ctx.kg.graph
        if graph is None:
            return
        reader = readers.of(graph)
        found = failing(reader, rule, looked_at(reader, rule))
        for iri in found[:MAX_FINDINGS]:
            evidence: dict[str, str] = {"ruleFile": file_name}
            for name, is_custom in read:
                evidence[name] = _shown(reader.value(iri, name, custom=is_custom))
            yield Violation(
                message=describe(reader, iri, rule),
                location=Location(iri=iri),
                evidence=evidence,
            )
        if len(found) > MAX_FINDINGS:
            yield Violation(
                message=f"{len(found) - MAX_FINDINGS} more findings of this rule are left out.",
                evidence={"ruleFile": file_name, "leftOut": len(found) - MAX_FINDINGS},
            )

    return FunctionRule(rule.id, check)


class _Readers:
    """The reader of the graph in use: the rules of a file run one after the other on it."""

    def __init__(self) -> None:
        self._current: ElementReader | None = None

    def of(self, graph: KnowledgeGraph) -> ElementReader:
        if self._current is None or self._current.graph is not graph:
            self._current = ElementReader(graph)
        return self._current


def catalogue_entry(rule: OwnRule, own: OwnRuleFile) -> dict[str, Any]:
    """The rule in the form of a catalogue entry, which the engine and the findings read."""
    origin = f"Own rule from {own.file_name}, not a requirement of DEXPI."
    return {
        "id": rule.id,
        "version": "1.0.0",
        "title": rule.title,
        "category": OWN_CATEGORY,
        "kind": OWN_KIND,
        "severity": rule.severity,
        "enabled_by_default": rule.enabled,
        "applies_to_versions": ["1.3", "1.4", "2.0"],
        "detection": {"layer": "kg", "subject": "kg", "emission": "per-violation"},
        "parameters": [],
        "known_deviations": [],
        "sources": [{"key": rule.source}] if rule.source else [],
        "rationale": f"{rule.why} ({origin})" if rule.why else origin,
        "fix_hint": rule.fix or _DEFAULT_FIX,
    }


def with_own_rules(base: RuleSet, own: OwnRuleFile) -> RuleSet:
    """``base`` with the rules of ``own`` added; ``base`` is not changed."""
    readers = _Readers()
    built_in = (base.registry.get(rule_id) for rule_id in sorted(base.registry.ids()))
    registry = Registry(rule for rule in built_in if rule is not None)
    for rule in own.rules:
        registry.add(_implementation(rule, own.file_name, readers))
    return RuleSet(
        catalogue=(*base.catalogue, *(catalogue_entry(rule, own) for rule in own.rules)),
        registry=registry,
        pending=base.pending,
    )


def with_built_in_changes(config: Configuration, own: OwnRuleFile) -> Configuration:
    """The changes to built-in rules of a rule file, below those of the configuration itself."""
    overrides = dict(config.rules.overrides)
    for rule_id, change in own.built_in.items():
        given = overrides.get(rule_id, RuleOverride())
        overrides[rule_id] = RuleOverride(
            enabled=given.enabled if given.enabled is not None else change.enabled,
            severity=given.severity if given.severity is not None else change.severity,
        )
    return replace(config, rules=replace(config.rules, overrides=overrides))
