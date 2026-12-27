"""The names an own rule may use: classes, properties and links.

They come from the knowledge graph schema and from the DEXPI 1.3 and 1.4 class tables, so a rule
file holds the words of the specification and works on 1.3, 1.4 and 2.0 files alike. A property is
written as DEXPI writes it (``TagName``), whatever the serialisation calls it
(``TagNameAssignmentClass`` in Proteus XML).
"""

from __future__ import annotations

import difflib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache

from dexpi_kg.schema import Schema, load_schema
from dexpi_kg.spec.tables import load_spec_data

_VERSIONS = ("1.4", "1.3")
#: Schema properties that are no facts of the drawing (the provenance of a node, its identifier)
#: or that hold the raw attribute list, which the DEXPI property names read.
_HIDDEN_GROUPS = frozenset({"provenance", "edge"})
_HIDDEN_PROPERTIES = frozenset({"iri", "displayName", "genericAttributes"})


@dataclass(frozen=True, slots=True, kw_only=True)
class Names:
    """The vocabulary: each name with a short text for the guide and the name search.

    ``properties`` maps a property to the names under which a generic attribute may carry it.
    """

    classes: Mapping[str, str]
    properties: Mapping[str, frozenset[str]]
    links: Mapping[str, str]


def graph_name(name: str) -> str:
    """The name of a property in the knowledge graph: ``TagName`` -> ``tagName``."""
    return name[:1].lower() + name[1:]


def property_name(name: str) -> str:
    """The name as a rule file shows it: ``tagName`` -> ``TagName``."""
    return name[:1].upper() + name[1:]


def _first_sentence(text: str) -> str:
    return " ".join(text.split()).split(". ")[0].rstrip(".")


def _class_names(schema: Schema) -> dict[str, str]:
    found = {c.name: _first_sentence(c.definition) for c in schema.classes}
    for version in _VERSIONS:
        for name, entry in load_spec_data(version)["classes"].items():
            package = entry.get("package")
            found.setdefault(name, f"DEXPI class ({package})" if package else "DEXPI class")
    return dict(sorted(found.items()))


def _property_names(schema: Schema) -> dict[str, frozenset[str]]:
    found: dict[str, set[str]] = {}
    for prop in schema.properties:
        if prop.group in _HIDDEN_GROUPS or prop.name in _HIDDEN_PROPERTIES:
            continue
        found.setdefault(property_name(prop.name), set())
    for version in _VERSIONS:
        for entry in load_spec_data(version)["classes"].values():
            for name, attribute in entry.get("attributes", {}).items():
                if not str(attribute.get("implementation")).startswith("generic_attribute"):
                    continue
                xml_names = found.setdefault(property_name(name), set())
                if attribute.get("xml_name"):
                    xml_names.add(str(attribute["xml_name"]))
    return {
        name: frozenset({name, f"{name}AssignmentClass", f"{name}Specialization", *aliases})
        for name, aliases in sorted(found.items())
    }


@cache
def names() -> Names:
    """The vocabulary, built once per process."""
    schema = load_schema()
    return Names(
        classes=_class_names(schema),
        properties=_property_names(schema),
        links={r.name: _first_sentence(r.definition) for r in schema.relationships},
    )


@cache
def owning_links() -> frozenset[str]:
    """The links by which one element holds another (a pump its nozzles)."""
    return frozenset(r.name for r in load_schema().relationships if r.composition)


@cache
def is_class(dexpi_class: str | None, label: str, wanted: str) -> bool:
    """Whether an element of a DEXPI class and graph class is a ``wanted`` or a kind of it."""
    if wanted in (dexpi_class, label) or load_schema().is_a(label, wanted):
        return True
    return dexpi_class is not None and any(
        wanted in load_spec_data(version)["classes"].get(dexpi_class, {}).get("ancestors", ())
        for version in _VERSIONS
    )


def suggestion(name: str, known: Iterable[str]) -> str:
    """``, did you mean 'TagName'?``, or nothing when no known name is close."""
    by_lower = {k.lower(): k for k in known}
    close = difflib.get_close_matches(name.lower(), list(by_lower), n=1, cutoff=0.6)
    return f", did you mean '{by_lower[close[0]]}'?" if close else ""
