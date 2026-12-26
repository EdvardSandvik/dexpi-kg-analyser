"""The built-in cause declarations (``rules/causes.yaml``, decision record 0013).

A declaration says which evidence fields of a rule's findings form the cause signature, how
serialisation-specific values are mapped to one version-neutral value, and which recognisers
look at the findings of the rule. The wheel carries the file as package data
(``dexpi_kg/rules/causes.yaml``); in a source checkout it is read from the ``rules`` folder at the
repository root, as the rule catalogue is.
"""

from __future__ import annotations

import importlib.resources
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

_SOURCE_TREE_FILE = Path(__file__).resolve().parents[3] / "rules" / "causes.yaml"

#: The classifications of a cause.
CLASSIFICATIONS: tuple[str, ...] = ("defect", "expected", "unclassified")


@dataclass(frozen=True, slots=True, kw_only=True)
class RecogniserInfo:
    """A built-in recogniser: what it calls the situation, its classification and its source."""

    name: str
    title: str
    classification: str
    reason: str
    source: str


@dataclass(frozen=True, slots=True, kw_only=True)
class Declaration:
    """The cause declaration of one rule.

    ``signature`` is ``None`` when the rule is not declared: all its evidence fields are used.
    ``rename`` gives an evidence field the name of the signature field it fills (a field named
    otherwise in the other serialisation); ``signature`` and ``normalise`` use the new names.
    """

    rule: str
    signature: tuple[str, ...] | None = None
    normalise: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    rename: Mapping[str, str] = field(default_factory=dict)
    recognisers: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class Declarations:
    """All built-in declarations and recognisers."""

    version: str
    recognisers: Mapping[str, RecogniserInfo]
    rules: Mapping[str, Declaration]

    def of(self, rule_id: str) -> Declaration:
        """The declaration of a rule; an undeclared rule uses all its evidence fields."""
        return self.rules.get(rule_id) or Declaration(rule=rule_id)


def _text() -> str:
    packaged = importlib.resources.files("dexpi_kg") / "rules" / "causes.yaml"
    if packaged.is_file():
        return packaged.read_text(encoding="utf-8")
    return _SOURCE_TREE_FILE.read_text(encoding="utf-8")


def parse_declarations(data: Mapping[str, Any]) -> Declarations:
    """Check and convert the parsed file; a malformed file raises :class:`ValueError`."""
    recognisers: dict[str, RecogniserInfo] = {}
    for name, entry in sorted(dict(data.get("recognisers") or {}).items()):
        if entry["classification"] not in CLASSIFICATIONS:
            raise ValueError(f"recogniser {name}: unknown classification")
        recognisers[name] = RecogniserInfo(
            name=name,
            title=str(entry["title"]),
            classification=str(entry["classification"]),
            reason=" ".join(str(entry["reason"]).split()),
            source=str(entry["source"]),
        )
    rules: dict[str, Declaration] = {}
    for entry in data.get("declarations") or []:
        rule = str(entry["rule"])
        if rule in rules:
            raise ValueError(f"rule {rule} is declared twice")
        named = tuple(str(name) for name in entry.get("recognisers", ()))
        for name in named:
            if name not in recognisers:
                raise ValueError(f"rule {rule} names the unknown recogniser {name}")
        signature = entry.get("signature")
        rules[rule] = Declaration(
            rule=rule,
            signature=None if signature is None else tuple(sorted(str(s) for s in signature)),
            normalise={
                str(key): {str(k): str(v) for k, v in values.items()}
                for key, values in dict(entry.get("normalise") or {}).items()
            },
            rename={str(k): str(v) for k, v in dict(entry.get("rename") or {}).items()},
            recognisers=named,
        )
    return Declarations(
        version=str(data["declarations_version"]), recognisers=recognisers, rules=rules
    )


@lru_cache(maxsize=1)
def load_declarations() -> Declarations:
    """The parsed built-in declarations. Treat the result as read-only."""
    data = yaml.safe_load(_text())
    if not isinstance(data, dict):
        raise ValueError("the cause declarations are not a mapping")
    return parse_declarations(data)
