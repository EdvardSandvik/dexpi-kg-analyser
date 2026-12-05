"""Naming conventions of decision record 0006, read from the schema's own ``conventions``.

The schema test asserts that every class, relationship and property name matches its regular
expression, that names, labels and definitions are unique case-insensitively, that ``rdf_name`` is
the mechanical mapping of the relationship type, and that every label and definition has the
required form. Unit tests feed the checker known-good and known-bad names.
"""

from __future__ import annotations

from dataclasses import replace

import pytest

from dexpi_kg.schema import check_naming, from_rdf_name, load_schema, name_matches, to_rdf_name
from dexpi_kg.schema.naming import NameKind


def test_schema_follows_the_conventions() -> None:
    assert check_naming(load_schema()) == []


@pytest.mark.parametrize(
    ("kind", "name", "expected"),
    [
        ("node_label", "DexpiModel", True),
        ("node_label", "PipeOffPageConnector", True),
        ("node_label", "DEXPIModel", False),
        ("node_label", "dexpiModel", False),
        ("node_label", "Dexpi_Model", False),
        ("rdf_class", "SourceDocument", True),
        ("relationship_type", "HAS_NOZZLE", True),
        ("relationship_type", "has_nozzle", False),
        ("relationship_type", "HasNozzle", False),
        ("relationship_type", "HAS__NOZZLE", False),
        ("property", "sourceXpath", True),
        ("property", "is3d", True),
        ("property", "sourceSha256", True),
        ("property", "sourceXPath", False),
        ("property", "dexpiClassURI", False),
        ("property", "SourceFile", False),
        ("property", "source_file", False),
        ("rdf_property", "hasNozzle", True),
        ("rdf_property", "has_nozzle", False),
    ],
)
def test_name_checker(kind: NameKind, name: str, expected: bool) -> None:
    assert name_matches(kind, name, load_schema().conventions) is expected


@pytest.mark.parametrize(
    ("relationship_type", "rdf_name"),
    [
        ("HAS_SOURCE_ITEM", "hasSourceItem"),
        ("CONNECTED_TO", "connectedTo"),
        ("CONTAINS", "contains"),
        ("HAS_SUB_EQUIPMENT", "hasSubEquipment"),
    ],
)
def test_rdf_name_mapping_is_reversible(relationship_type: str, rdf_name: str) -> None:
    assert to_rdf_name(relationship_type) == rdf_name
    assert from_rdf_name(rdf_name) == relationship_type


def test_every_relationship_rdf_name_is_the_mapping() -> None:
    for relationship in load_schema().relationships:
        assert relationship.rdf_name == to_rdf_name(relationship.name)


def _with_class(**changes: object) -> list[str]:
    schema = load_schema()
    nozzle = schema.get_class("Nozzle")
    assert nozzle is not None
    classes = tuple(replace(c, **changes) if c is nozzle else c for c in schema.classes)
    return check_naming(replace(schema, classes=classes))


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"name": "NOZZLE"}, "does not match node_label"),
        ({"name": "Chamber"}, "clashes case-insensitively"),
        ({"name": "subTagNamE".capitalize()}, "clashes case-insensitively"),
        ({"label": "Nozzle_thing"}, "does not match label_text"),
        ({"label": "chamber"}, "label 'chamber' clashes"),
        ({"definition": "Nozzles are piping node owners."}, "definition pattern"),
        ({"definition": "A spout is a piping node owner that leaks."}, "does not start with"),
    ],
)
def test_naming_problems_are_found(changes: dict[str, object], message: str) -> None:
    assert message in "\n".join(_with_class(**changes))


def test_relationship_and_property_problems() -> None:
    schema = load_schema()
    has_item = schema.get_relationship("HAS_ITEM")
    order = schema.get_property("order")
    assert has_item is not None
    assert order is not None
    relationships = tuple(
        replace(r, rdf_name="hasitem") if r is has_item else r for r in schema.relationships
    )
    properties = tuple(replace(p, name="Order") if p is order else p for p in schema.properties)
    problems = "\n".join(
        check_naming(replace(schema, relationships=relationships, properties=properties))
    )
    assert "rdf_name hasitem is not hasItem" in problems
    assert "property Order: name does not match property" in problems

    bad_rdf = tuple(
        replace(r, rdf_name="has_item") if r is has_item else r for r in schema.relationships
    )
    assert "does not match" in "\n".join(check_naming(replace(schema, relationships=bad_rdf)))

    acronym = tuple(
        replace(r, name="HAS_XITEM", rdf_name="hasXitem") if r is has_item else r
        for r in schema.relationships
    )
    assert check_naming(replace(schema, relationships=acronym)) == []

    lossy = tuple(
        replace(r, name="HAS_3D", rdf_name="has3d") if r is has_item else r
        for r in schema.relationships
    )
    assert "not reversible" in "\n".join(check_naming(replace(schema, relationships=lossy)))


def test_bad_regular_expression_is_reported() -> None:
    schema = load_schema()
    broken = replace(schema, conventions=replace(schema.conventions, property="(", definition="["))
    problems = check_naming(broken)
    assert any("conventions.property" in p for p in problems)
    assert any("conventions.definition" in p for p in problems)


def test_uniqueness_can_be_switched_off() -> None:
    schema = load_schema()
    lax = replace(schema, conventions=replace(schema.conventions, case_insensitive_unique=False))
    nozzle = schema.get_class("Nozzle")
    classes = tuple(replace(c, name="Chamber") if c is nozzle else c for c in lax.classes)
    problems = check_naming(replace(lax, classes=classes))
    assert not any(p.startswith("class 'Chamber' clashes") for p in problems)
    assert not any("class 'Chamber'" in p for p in problems)
