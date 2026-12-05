"""Access to the rule catalogue (``rules/catalogue.yaml``).

The wheel carries the catalogue as package data (``dexpi_kg/rules/``). In a source checkout it is
read from the ``rules`` folder at the repository root.
"""

from __future__ import annotations

import importlib.resources
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

_SOURCE_TREE_CATALOGUE = Path(__file__).resolve().parents[3] / "rules" / "catalogue.yaml"


@lru_cache(maxsize=1)
def load_catalogue() -> Mapping[str, Any]:
    """The parsed catalogue. Treat the result as read-only."""
    packaged = importlib.resources.files("dexpi_kg") / "rules" / "catalogue.yaml"
    if packaged.is_file():
        text = packaged.read_text(encoding="utf-8")
    else:
        text = _SOURCE_TREE_CATALOGUE.read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError("the rule catalogue is not a mapping")
    return data


def catalogue_version() -> str:
    """The ``catalogue_version`` field of the catalogue."""
    return str(load_catalogue()["catalogue_version"])


def is_withdrawn(rule: Mapping[str, Any]) -> bool:
    """Whether a catalogue entry is a withdrawn rule (kept for traceability, never run)."""
    return bool(rule.get("status", "active") == "withdrawn")


def catalogue_rules() -> tuple[Mapping[str, Any], ...]:
    """The active rules in catalogue order. Withdrawn rules are not part of it."""
    return tuple(rule for rule in load_catalogue()["rules"] if not is_withdrawn(rule))


def withdrawn_rules() -> tuple[Mapping[str, Any], ...]:
    """The withdrawn rules in catalogue order."""
    return tuple(rule for rule in load_catalogue()["rules"] if is_withdrawn(rule))


def rules_by_id() -> Mapping[str, Mapping[str, Any]]:
    """The rules keyed by their identifier."""
    return {rule["id"]: rule for rule in catalogue_rules()}
