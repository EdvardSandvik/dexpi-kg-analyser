"""Schema loader: typed loading, strictness and referential integrity (FR-KG-001)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest
import yaml

from dexpi_kg.schema import (
    Schema,
    SchemaError,
    check_integrity,
    load_schema,
    parse_schema,
    parse_schema_text,
    read_schema_text,
)
from dexpi_kg.schema.loader import class_cycles


def raw() -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(read_schema_text())
    return data


def entry(data: dict[str, Any], section: str, name: str) -> dict[str, Any]:
    found: dict[str, Any] = next(e for e in data[section] if e["name"] == name)
    return found


def test_packaged_schema_loads() -> None:
    schema = load_schema()
    assert schema is load_schema()
    assert schema.version == "0.5.0"
    assert len(schema.classes) == 34  # schema 0.3.0: ActuatingElectricalFunction
    assert sum(c.abstract for c in schema.classes) == 4
    assert len(schema.relationships) == 35
    assert len(schema.properties) == 87
    assert check_integrity(schema) == []


def test_lookups_and_hierarchy() -> None:
    schema = load_schema()
    assert schema.get_class("Nozzle") is not None
    assert schema.get_class("Valve") is None
    assert schema.ancestors("PipingComponent") == (
        "PipingNetworkSegmentItem",
        "PipingNodeOwner",
        "ConceptualObject",
    )
    assert schema.is_a("Nozzle", "ConceptualObject")
    assert not schema.is_a("DexpiModel", "ConceptualObject")
    assert schema.subclasses("ConnectionNode") == ("PipingNode", "SignalNode")
    assert [c.version for c in schema.changes] == [
        "0.5.0",
        "0.4.0",
        "0.3.1",
        "0.3.0",
        "0.2.0",
        "0.1.1",
        "0.1.0",
    ]
    assert set(schema.subclasses("PipingNodeOwner")) == {
        "Nozzle",
        "PipingComponent",
        "PipeOffPageConnector",
        "PropertyBreak",
    }
    names = [p.name for p in schema.class_properties("Nozzle")]
    assert names[0] == "subTagName"
    assert "dexpiClass" in names
    assert "sourceXpath" in names
    edge = [p.name for p in schema.relationship_properties("HAS_ITEM")]
    assert edge[0] == "order"
    assert "origin" in edge
    assert schema.relationship_properties("UNKNOWN")[0].name == "iri"
    assert schema.get_projection("flowNetwork") is not None
    assert len(list(schema.iter_named())) == 34 + 35 + 87
    fulfilled = schema.relationship_for_dexpi_attribute("ProcessSignalGeneratingFunction.Systems")
    assert fulfilled is not None
    assert fulfilled.name == "FULFILLED_BY"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("a: [", "not valid YAML"),
        ("- 1", "expected a mapping"),
        ("schema: {}\nschema: {}\n", "duplicate key"),
    ],
)
def test_bad_text(text: str, message: str) -> None:
    with pytest.raises(SchemaError, match=message):
        parse_schema_text(text)


Mutation = Callable[[dict[str, Any]], None]


def _set(section: str, name: str, key: str, value: object) -> Mutation:
    def mutate(data: dict[str, Any]) -> None:
        entry(data, section, name)[key] = value

    return mutate


def _delete(section: str, name: str, key: str) -> Mutation:
    def mutate(data: dict[str, Any]) -> None:
        del entry(data, section, name)[key]

    return mutate


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (_set("classes", "Nozzle", "colour", "red"), "unknown keys"),
        (_delete("classes", "Nozzle", "label"), "missing keys"),
        (_set("classes", "Nozzle", "abstract", "no"), "expected a boolean"),
        (_set("classes", "Nozzle", "parents", "PipingNodeOwner"), "expected a list"),
        (_set("classes", "Nozzle", "parents", [1]), "list of strings"),
        (_set("classes", "Nozzle", "label", 3), "expected a string"),
        (_set("properties", "order", "required", "sometimes"), "when-enabled"),
        (_set("relationships", "HAS_MODEL", "cardinality", {"max_out": True}), "an integer"),
        (
            _set(
                "classes",
                "Nozzle",
                "dexpi",
                {"concept": "N", "kind": "class", "version_names": [1]},
            ),
            "mapping of strings",
        ),
        (_set("classes", "Nozzle", "internal", {"why": "x"}), "unknown keys"),
    ],
)
def test_structure_errors(mutate: Mutation, message: str) -> None:
    data = raw()
    mutate(data)
    with pytest.raises(SchemaError, match=message):
        parse_schema(data)


def _problems(mutate: Mutation) -> str:
    data = raw()
    mutate(data)
    return "\n".join(check_integrity(parse_schema(data)))


def _append(section: str, value: dict[str, Any]) -> Mutation:
    def mutate(data: dict[str, Any]) -> None:
        data[section].append(value)

    return mutate


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (_set("classes", "Nozzle", "parents", ["Gadget"]), "unknown parent Gadget"),
        (
            _set("classes", "Nozzle", "properties", ["subTagName", "colour"]),
            "unknown property colour",
        ),
        (
            _set("classes", "Nozzle", "properties", ["subTagName", "tagName"]),
            "whose applies_to omits",
        ),
        (_set("classes", "Nozzle", "properties", []), "which does not list it"),
        (_set("classes", "Nozzle", "identifier_property", "tagName"), "identifier property"),
        (_set("classes", "Nozzle", "internal", {"reason": "x"}), "exactly one of dexpi"),
        (_set("classes", "ConceptualObject", "parents", ["Nozzle"]), "is its own ancestor"),
        (_set("relationships", "HAS_NOZZLE", "range", "Valve"), "unknown range Valve"),
        (
            _set("relationships", "HAS_NODE", "range_includes", ["Equipment"]),
            "is not a ConnectionNode",
        ),
        (_set("relationships", "HAS_SOURCE_ITEM", "range_includes", ["Gadget"]), "unknown class"),
        (_set("relationships", "HAS_NOZZLE", "basis", "hunch"), "unknown basis"),
        (_set("relationships", "HAS_NOZZLE", "directed", False), "must be directed"),
        (_set("relationships", "HAS_NOZZLE", "projections", ["nowhere"]), "unknown projection"),
        (
            _set("relationships", "HAS_NOZZLE", "projections", ["processTopology", "flowNetwork"]),
            "does not list the relationship",
        ),
        (_set("relationships", "HAS_NOZZLE", "projections", []), "does not list the projection"),
        (_set("relationships", "HAS_NOZZLE", "cardinality", {"max_in": 0}), "at least 1"),
        (_set("relationships", "HAS_ITEM", "properties", ["order", "colour"]), "unknown property"),
        (
            _set("relationships", "HAS_ITEM", "properties", ["order", "flowRole"]),
            "omits the relationship",
        ),
        (_set("relationships", "HAS_NOZZLE", "internal", {"reason": "x"}), "exactly one of dexpi"),
        (_set("relationships", "HAS_NOZZLE", "name", "INFERRED_NOZZLE"), "INFERRED_ prefix"),
        (_set("properties", "order", "datatype", "float"), "unknown datatype"),
        (_set("properties", "flowRole", "enumeration", "colours"), "unknown enumeration"),
        (_set("properties", "flowRole", "datatype", "integer"), "datatype string"),
        (_set("properties", "order", "applies_to", []), "applies_to is empty"),
        (
            _set("properties", "order", "applies_to", ["HAS_ITEM", "HAS_PIPE", "Gadget"]),
            "unknown Gadget",
        ),
        (_set("enumerations", "flowRole", "values", []), "has no values"),
        (_set("enumerations", "flowRole", "values", ["in", "in"]), "repeats value in"),
        (_set("hierarchies", "composition", "scope", "galaxy"), "unknown scope"),
        (_set("out_of_scope", "shapeCatalogue", "elements", []), "lists no elements"),
        (
            _append(
                "out_of_scope",
                {"name": "again", "label": "again", "elements": ["ShapeCatalogue"], "reason": "r"},
            ),
            "ShapeCatalogue is listed twice",
        ),
        (
            _append("changes", {"version": "0.2.0", "date": "d", "brief": "b", "items": []}),
            "duplicate change list version 0.2.0",
        ),
        (
            _append("datatypes", {"name": "string", "xsd": None, "neo4j": "string"}),
            "duplicate datatype name string",
        ),
        (
            _append(
                "projections",
                {"name": "odd", "label": "odd", "relationships": ["GONE"], "directed": True},
            ),
            "unknown relationship GONE",
        ),
    ],
)
def test_integrity_problems(mutate: Mutation, message: str) -> None:
    assert message in _problems(mutate)


def test_association_attribute_checks() -> None:
    def mutate(data: dict[str, Any]) -> None:
        entry(data, "relationships", "HAS_LOGICAL_END")["dexpi"]["attributes"] = [
            "SignalConveyingFunction.Source",
            "NoDot",
        ]
        entry(data, "classes", "Nozzle")["dexpi"]["attributes"] = ["Nozzle.X"]

    problems = _problems(mutate)
    assert "is also in HAS_LOGICAL_START" in problems
    assert "NoDot is not Owner.Attribute" in problems
    assert "for association relationships only" in problems


def test_load_schema_rejects_inconsistent_file(monkeypatch: pytest.MonkeyPatch) -> None:
    from dexpi_kg.schema import loader

    text = read_schema_text().replace(
        "    parents: [PipingNodeOwner]\n", "    parents: [Gadget]\n", 1
    )
    monkeypatch.setattr(loader, "read_schema_text", lambda: text)
    loader.load_schema.cache_clear()
    try:
        with pytest.raises(SchemaError, match="unknown parent Gadget"):
            loader.load_schema()
    finally:
        loader.load_schema.cache_clear()


def test_cycle_detection_and_safe_ancestors() -> None:
    data = raw()
    entry(data, "classes", "ConceptualObject")["parents"] = ["Nozzle"]
    schema: Schema = parse_schema(data)
    assert "ConceptualObject" in class_cycles(schema)
    # The ancestor walk terminates on a cycle and never lists the class itself.
    assert schema.ancestors("Nozzle") == ("PipingNodeOwner", "ConceptualObject")


def test_change_list_must_lead_with_the_schema_version() -> None:
    def mutate(data: dict[str, Any]) -> None:
        data["changes"][0]["version"] = "9.9.9"

    assert "is not the schema version 0.5.0" in _problems(mutate)


def test_change_and_out_of_scope_structure() -> None:
    data = raw()
    data["changes"][0]["author"] = "x"
    with pytest.raises(SchemaError, match="unknown keys"):
        parse_schema(data)
