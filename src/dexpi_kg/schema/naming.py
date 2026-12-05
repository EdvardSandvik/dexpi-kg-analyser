"""Naming, label and definition checks of decision record 0006.

The regular expressions are read from the schema's ``conventions``; nothing here hard-codes them.
The same functions serve the schema test (``tests/schema``) and, later, the category D rules.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from typing import Literal

from dexpi_kg.schema.types import Conventions, Schema

NameKind = Literal["node_label", "relationship_type", "property", "rdf_class", "rdf_property"]
_ARTICLE = re.compile(r"^(?:A|An) ")


def to_rdf_name(relationship_type: str) -> str:
    """``HAS_SOURCE_ITEM`` -> ``hasSourceItem`` (decision record 0006)."""
    first, *rest = relationship_type.split("_")
    return first.lower() + "".join(word[:1].upper() + word[1:].lower() for word in rest)


def from_rdf_name(rdf_name: str) -> str:
    """``hasSourceItem`` -> ``HAS_SOURCE_ITEM``, the inverse of :func:`to_rdf_name`."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", rdf_name).upper()


def name_matches(kind: NameKind, name: str, conventions: Conventions) -> bool:
    """Whether ``name`` follows the convention for ``kind``."""
    pattern: str = getattr(conventions, kind)
    return re.fullmatch(pattern, name) is not None


def _case_duplicates(pool: Iterable[tuple[str, str]]) -> list[str]:
    seen: dict[str, str] = {}
    problems: list[str] = []
    for where, text in pool:
        folded = text.casefold()
        if folded in seen:
            problems.append(f"{where} {text!r} clashes case-insensitively with {seen[folded]}")
        else:
            seen[folded] = f"{where} {text!r}"
    return problems


def _definition_head(kind: str, label: str) -> str:
    if kind == "property":
        return f"{label} property"
    if kind == "relationship":
        return f"{label} relationship"
    return label


def check_naming(schema: Schema) -> list[str]:
    """All naming, label and definition problems of a schema (empty when it conforms)."""
    conventions = schema.conventions
    problems: list[str] = []
    for kind in ("node_label", "relationship_type", "property", "rdf_class", "rdf_property"):
        try:
            re.compile(getattr(conventions, kind))
        except re.error as exc:
            problems.append(f"conventions.{kind} is not a regular expression: {exc}")
    for kind in ("label_text", "definition"):
        try:
            re.compile(getattr(conventions, kind))
        except re.error as exc:
            problems.append(f"conventions.{kind} is not a regular expression: {exc}")
    if problems:
        return problems

    class_kinds: tuple[NameKind, ...] = ("node_label", "rdf_class")
    property_kinds: tuple[NameKind, ...] = ("property", "rdf_property")
    for cls in schema.classes:
        for kind in class_kinds:
            if not name_matches(kind, cls.name, conventions):
                problems.append(f"class {cls.name}: name does not match {kind}")
    for prop in schema.properties:
        for kind in property_kinds:
            if not name_matches(kind, prop.name, conventions):
                problems.append(f"property {prop.name}: name does not match {kind}")
    for rel in schema.relationships:
        if not name_matches("relationship_type", rel.name, conventions):
            problems.append(f"relationship {rel.name}: name does not match relationship_type")
        if not name_matches("rdf_property", rel.rdf_name, conventions):
            problems.append(f"relationship {rel.name}: rdf_name {rel.rdf_name} does not match")
        if rel.rdf_name != to_rdf_name(rel.name):
            problems.append(
                f"relationship {rel.name}: rdf_name {rel.rdf_name} is not {to_rdf_name(rel.name)}"
            )
        elif from_rdf_name(rel.rdf_name) != rel.name:
            problems.append(f"relationship {rel.name}: the mapping to rdf_name is not reversible")

    if conventions.case_insensitive_unique:
        problems.extend(
            _case_duplicates(
                [("class", c.name) for c in schema.classes]
                + [("property", p.name) for p in schema.properties]
                + [("rdf_name", r.rdf_name) for r in schema.relationships]
            )
        )
        problems.extend(_case_duplicates([("relationship", r.name) for r in schema.relationships]))

    texts = (
        [("class", c.name, c.label, c.definition) for c in schema.classes]
        + [("relationship", r.name, r.label, r.definition) for r in schema.relationships]
        + [("property", p.name, p.label, p.definition) for p in schema.properties]
    )
    for kind, name, label, definition in texts:
        if re.fullmatch(conventions.label_text, label) is None:
            problems.append(f"{kind} {name}: label {label!r} does not match label_text")
        if re.match(conventions.definition, definition) is None:
            problems.append(f"{kind} {name}: definition does not match the definition pattern")
        else:
            body = _ARTICLE.sub("", definition, count=1)
            head = _definition_head(kind, label)
            if not body.casefold().startswith(head.casefold() + " is "):
                problems.append(f"{kind} {name}: definition does not start with 'A {head} is'")
    problems.extend(_case_duplicates([(f"{k} {n} label", lab) for k, n, lab, _ in texts]))
    problems.extend(_case_duplicates([(f"{k} {n} definition", d) for k, n, _, d in texts]))
    return problems
