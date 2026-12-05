"""Memoised schema lookups for the builder and the conformance check.

``Schema`` looks classes, relationships and inherited properties up by scanning tuples, which is
cheap once but is repeated for every node and edge of a large plant (tens of millions of equality
comparisons at 50 000 plant items). ``SchemaIndex`` computes each answer once per schema and
returns exactly what the ``Schema`` method returns, so the output does not change.
"""

from __future__ import annotations

from dexpi_kg.schema.types import ClassDef, PropertyDef, RelationshipDef, Schema

__all__ = ["SchemaIndex", "index_for"]


class SchemaIndex:
    """Cached answers of the ``Schema`` lookups used per node and per edge."""

    __slots__ = (
        "_class_properties",
        "_classes",
        "_is_a",
        "_properties",
        "_relationship_properties",
        "_relationships",
        "allowed_for_class",
        "allowed_for_relationship",
        "schema",
    )

    def __init__(self, schema: Schema) -> None:
        self.schema = schema
        self._classes: dict[str, ClassDef | None] = {}
        self._relationships: dict[str, RelationshipDef | None] = {}
        self._class_properties: dict[str, tuple[PropertyDef, ...]] = {}
        self._relationship_properties: dict[str, tuple[PropertyDef, ...]] = {}
        self._properties: dict[str, PropertyDef | None] = {}
        self._is_a: dict[tuple[str, str], bool] = {}
        self.allowed_for_class: dict[str, dict[str, PropertyDef]] = {}
        self.allowed_for_relationship: dict[str, dict[str, PropertyDef]] = {}

    def get_class(self, name: str) -> ClassDef | None:
        if name not in self._classes:
            self._classes[name] = self.schema.get_class(name)
        return self._classes[name]

    def get_relationship(self, name: str) -> RelationshipDef | None:
        if name not in self._relationships:
            self._relationships[name] = self.schema.get_relationship(name)
        return self._relationships[name]

    def get_property(self, name: str) -> PropertyDef | None:
        if name not in self._properties:
            self._properties[name] = self.schema.get_property(name)
        return self._properties[name]

    def class_properties(self, name: str) -> tuple[PropertyDef, ...]:
        found = self._class_properties.get(name)
        if found is None:
            found = self._class_properties[name] = self.schema.class_properties(name)
        return found

    def relationship_properties(self, name: str) -> tuple[PropertyDef, ...]:
        found = self._relationship_properties.get(name)
        if found is None:
            found = self._relationship_properties[name] = self.schema.relationship_properties(name)
        return found

    def is_a(self, name: str, ancestor: str) -> bool:
        key = (name, ancestor)
        if key not in self._is_a:
            self._is_a[key] = self.schema.is_a(name, ancestor)
        return self._is_a[key]

    def class_property_map(self, name: str) -> dict[str, PropertyDef]:
        found = self.allowed_for_class.get(name)
        if found is None:
            found = self.allowed_for_class[name] = {p.name: p for p in self.class_properties(name)}
        return found

    def relationship_property_map(self, name: str) -> dict[str, PropertyDef]:
        found = self.allowed_for_relationship.get(name)
        if found is None:
            found = self.allowed_for_relationship[name] = {
                p.name: p for p in self.relationship_properties(name)
            }
        return found


_INDEXES: dict[int, SchemaIndex] = {}


def index_for(schema: Schema) -> SchemaIndex:
    """The index of ``schema`` (one per schema object; it keeps the schema alive)."""
    found = _INDEXES.get(id(schema))
    if found is None or found.schema is not schema:
        found = _INDEXES[id(schema)] = SchemaIndex(schema)
    return found
