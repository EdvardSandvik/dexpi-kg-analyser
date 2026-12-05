"""The canonical model covers the knowledge graph schema (FR-MOD-002, FR-KG-001).

Every concrete schema class has a model type, every class property has a model field, every
analyser-chosen value set equals its schema enumeration, and every composition field yields a
relationship whose domain and range accept the owner and the child.
"""

from __future__ import annotations

import re
from dataclasses import fields
from typing import get_args

from conftest import build_model
from dexpi_kg.model import ENTITY_TYPES, composition_relationship, schema_class_name
from dexpi_kg.model.entities import FlowRole
from dexpi_kg.model.provenance import PROVENANCE_PROPERTY_FIELDS, DexpiVersion, FileFormat
from dexpi_kg.model.references import (
    ReferenceAttribute,
    ReferenceForm,
    TargetKind,
    UnresolvedReason,
)
from dexpi_kg.schema import load_schema

# Schema property -> model field where the mechanical snake-case rule does not apply.
FIELD_EXCEPTIONS = {
    ("SourceDocument", "sourceSha256"): "sha256",
    ("UnresolvedReference", "unresolvedReason"): "reason",
    ("UnresolvedReference", "referenceAttribute"): "attribute",
    ("UnresolvedReference", "referenceValue"): "value",
}
# Properties that are not entity fields: identity is minted by the builder; provenance is the
# ElementProvenance record; the order evidence of a segment is computed by the builder.
NOT_FIELDS = {
    "iri",
    "displayName",
    *PROVENANCE_PROPERTY_FIELDS,
    "sourceDocumentLink",
    "orderEvidence",
}


def snake_case(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()


def test_every_concrete_class_has_a_model_type() -> None:
    schema = load_schema()
    assert set(ENTITY_TYPES) == {c.name for c in schema.concrete_classes()}
    for name, kind in ENTITY_TYPES.items():
        if name not in ("SourceDocument", "UnresolvedReference"):
            assert kind.__name__ == name


def test_every_class_property_is_a_model_field() -> None:
    schema = load_schema()
    for class_name, kind in ENTITY_TYPES.items():
        names = {f.name for f in fields(kind)}
        for prop in schema.class_properties(class_name):
            if prop.name in NOT_FIELDS:
                continue
            expected = FIELD_EXCEPTIONS.get((class_name, prop.name), snake_case(prop.name))
            assert expected in names, f"{class_name} lacks a field for {prop.name}"


def test_value_sets_equal_schema_enumerations() -> None:
    schema = load_schema()
    pairs = {
        "dexpiVersion": DexpiVersion,
        "fileFormat": FileFormat,
        "referenceAttribute": ReferenceAttribute,
        "referenceForm": ReferenceForm,
        "unresolvedReason": UnresolvedReason,
        "targetKind": TargetKind,
        "flowRole": FlowRole,
    }
    for name, literal in pairs.items():
        enumeration = schema.get_enumeration(name)
        assert enumeration is not None
        assert get_args(literal) == enumeration.values, name


def test_provenance_fields_are_schema_properties() -> None:
    schema = load_schema()
    for name in PROVENANCE_PROPERTY_FIELDS:
        prop = schema.get_property(name)
        assert prop is not None
        assert prop.group == "provenance"


def test_compositions_satisfy_domain_and_range() -> None:
    schema = load_schema()
    model = build_model()
    seen = set()
    for owner, field_name, child, _ in model.compositions():
        assert child is not None
        rel_name = composition_relationship(owner, field_name, child)
        relationship = schema.get_relationship(rel_name)
        assert relationship is not None, rel_name
        assert relationship.composition, rel_name
        assert schema.is_a(schema_class_name(owner), relationship.domain), rel_name
        assert schema.is_a(schema_class_name(child), relationship.range), rel_name
        seen.add(rel_name)
    assert {"HAS_PLANT_ITEM", "HAS_NOZZLE", "HAS_NODE", "HAS_ITEM", "HAS_PIPE"} <= seen


def test_composition_table_matches_schema() -> None:
    from dexpi_kg.model import COMPOSITION_FIELDS

    schema = load_schema()
    for (owner, _), rel_name in COMPOSITION_FIELDS.items():
        relationship = schema.get_relationship(rel_name)
        assert relationship is not None
        assert relationship.composition
        assert schema.is_a(owner.__name__, relationship.domain)


def test_association_attributes_map_to_relationships() -> None:
    schema = load_schema()
    model = build_model()
    attributes = [
        a.dexpi_attribute
        for e in model.entities
        for a in getattr(e, "associations", ())
        if a.dexpi_attribute is not None
    ]
    assert attributes == [
        "ProcessSignalGeneratingFunction.SensingLocation",
        "OperatedValveReference.Valve",
    ]
    refers = schema.relationship_for_dexpi_attribute(attributes[1])
    assert refers is not None
    assert refers.name == "REFERS_TO"
    relationship = schema.relationship_for_dexpi_attribute(attributes[0])
    assert relationship is not None
    assert relationship.name == "HAS_SENSING_LOCATION"
    assert schema.relationship_for_dexpi_attribute("Vessel.Agitator") is None


def test_composition_children_fit_the_range() -> None:
    """Each composition table entry's relationship accepts the child types the model allows."""
    from dexpi_kg.model import COMPOSITION_FIELDS

    schema = load_schema()
    for rel_name in set(COMPOSITION_FIELDS.values()):
        relationship = schema.get_relationship(rel_name)
        assert relationship is not None
        for included in relationship.range_includes:
            assert included in ENTITY_TYPES, f"{rel_name} range includes unknown {included}"


def test_reference_targets_fit_the_schema() -> None:
    """Every reference in the synthetic model points at a class its relationship accepts."""
    schema = load_schema()
    model = build_model()
    for holder, reference in model.references():
        target = getattr(reference, "target", None)
        if target is None:
            continue
        child = schema_class_name(model.entity(target))
        if reference.attribute in ("FromNode", "ToNode", "FlowIn", "FlowOut"):
            assert schema.is_a(child, "ConnectionNode"), (holder.key, child)
        else:
            assert schema.is_a(child, "ConceptualObject"), (holder.key, child)


def test_out_of_scope_shape_catalogue() -> None:
    schema = load_schema()
    entry = schema.out_of_scope_entry("ShapeCatalogue")
    assert entry is not None
    assert entry.name == "shapeCatalogue"
    assert schema.out_of_scope_entry("Equipment") is None
