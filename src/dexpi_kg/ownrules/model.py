"""The parsed rule file. Every record is immutable and already checked by the parser."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import TypeAlias

from dexpi_kg.config.model import RuleOverride
from dexpi_kg.ownrules.patterns import TextPattern

#: The category and the kind of every finding of an own rule. No catalogue rule has them, so a
#: finding of an own rule is never mistaken for a fault that DEXPI itself defines.
OWN_CATEGORY = "own"
OWN_KIND = "own"


@dataclass(frozen=True, slots=True, kw_only=True)
class PropertyTest:
    """A test of one property. ``custom``: an attribute the drawing tool adds, found by its exact
    name. Exactly one kind of test is set; ``at_least`` and ``at_most`` go together."""

    name: str
    custom: bool = False
    present: bool | None = None
    one_of: tuple[str, ...] = ()
    pattern: TextPattern | None = None
    at_least: float | None = None
    at_most: float | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class LinkTest:
    """A test of how many elements are linked to the element."""

    link: str
    direction: str = "out"
    to: str | None = None
    at_least: int | None = None
    at_most: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class UniqueTest:
    """No other element the rule looks at has the same value of the property."""

    name: str
    custom: bool = False


@dataclass(frozen=True, slots=True, kw_only=True)
class Group:
    """``all``, ``any`` or ``not`` of other conditions (``not`` has one)."""

    mode: str
    items: tuple[Condition, ...]


Condition: TypeAlias = PropertyTest | LinkTest | UniqueTest | Group


@dataclass(frozen=True, slots=True, kw_only=True)
class RuleTest:
    """A rule's own test: the number of findings it must give on a drawing beside the file."""

    file: str
    findings: int


@dataclass(frozen=True, slots=True, kw_only=True)
class OwnRule:
    """One rule of the file; ``line`` is where it starts."""

    id: str
    title: str
    message: str
    for_each: tuple[str, ...]
    require: Condition
    severity: str = "minor"
    when: Condition | None = None
    why: str | None = None
    fix: str | None = None
    source: str | None = None
    enabled: bool = True
    tests: tuple[RuleTest, ...] = ()
    line: int = 1


@dataclass(frozen=True, slots=True, kw_only=True)
class OwnRuleFile:
    """A whole rule file, with the SHA-256 of its bytes (its fingerprint in the report)."""

    file_name: str
    name: str
    prefix: str | None = None
    rules: tuple[OwnRule, ...] = ()
    built_in: Mapping[str, RuleOverride] = field(default_factory=dict)
    sha256: str = ""
