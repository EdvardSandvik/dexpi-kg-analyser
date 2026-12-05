"""The canonical model of one source document (decision records 0003 and 0004)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import TypeVar

from dexpi_kg.model.entities import (
    DexpiModel,
    Entity,
    InferredRelationship,
    composition_fields,
    entity_references,
)
from dexpi_kg.model.keys import ElementKey
from dexpi_kg.model.provenance import DocumentProvenance
from dexpi_kg.model.references import Reference, ResolvedReference, UnresolvedReference

_T = TypeVar("_T")


@dataclass(frozen=True, slots=True, kw_only=True)
class CanonicalModel:
    """All entities read from one document.

    ``entities`` holds every entity except ``dexpi_model``, in document order (the order of the
    reader's walk), which is what the JSON dump and the builder iterate. Keys are unique; a
    duplicate key is a reader defect and raises :class:`ValueError`.
    """

    document: DocumentProvenance
    dexpi_model: DexpiModel
    entities: tuple[Entity, ...] = ()
    inferred_relationships: tuple[InferredRelationship, ...] = ()
    _index: dict[ElementKey, Entity] = field(init=False, repr=False, compare=False, hash=False)

    def __post_init__(self) -> None:
        index: dict[ElementKey, Entity] = {self.dexpi_model.key: self.dexpi_model}
        for entity in self.entities:
            if entity.key in index:
                raise ValueError(f"duplicate element key in the model: {entity.key}")
            index[entity.key] = entity
        object.__setattr__(self, "_index", index)

    def __len__(self) -> int:
        return len(self._index)

    def __contains__(self, key: object) -> bool:
        return key in self._index

    def get(self, key: ElementKey) -> Entity | None:
        """The entity with ``key``, or ``None``."""
        return self._index.get(key)

    def entity(self, key: ElementKey) -> Entity:
        """The entity with ``key``; raises :class:`KeyError` when there is none."""
        return self._index[key]

    def all_entities(self) -> Iterator[Entity]:
        """The DEXPI model, then every other entity in document order."""
        yield self.dexpi_model
        yield from self.entities

    def of_type(self, kind: type[_T]) -> tuple[_T, ...]:
        """The entities of one type (or union of types), in document order."""
        return tuple(e for e in self.all_entities() if isinstance(e, kind))

    def references(self) -> Iterator[tuple[Entity, Reference]]:
        """Every reference with the entity that holds it, in document order."""
        for entity in self.all_entities():
            for reference in entity_references(entity):
                yield entity, reference

    def unresolved_references(self) -> tuple[UnresolvedReference, ...]:
        """Every unresolved reference record, in document order."""
        return tuple(r for _, r in self.references() if isinstance(r, UnresolvedReference))

    def compositions(self) -> Iterator[tuple[Entity, str, Entity | None, ElementKey]]:
        """Every composition ``(owner, field, child or None if missing, child key)``."""
        for owner in self.all_entities():
            for name, keys in composition_fields(owner):
                for key in keys:
                    yield owner, name, self._index.get(key), key

    def integrity_problems(self) -> list[str]:
        """Reader defects: dangling keys, shared children, foreign documents, missing targets."""
        problems: list[str] = []
        parents: dict[ElementKey, ElementKey] = {}
        for owner, name, child, key in self.compositions():
            if child is None:
                problems.append(f"{owner.key}.{name} names a missing entity {key}")
            if key in parents:
                problems.append(f"{key} is composed by both {parents[key]} and {owner.key}")
            parents[key] = owner.key
        for entity in self.all_entities():
            if entity.provenance.document != self.document:
                problems.append(f"{entity.key} has provenance from another document")
        for holder, reference in self.references():
            if isinstance(reference, ResolvedReference) and reference.target not in self._index:
                problems.append(f"{holder.key} references a missing entity {reference.target}")
        for relationship in self.inferred_relationships:
            for key in (relationship.source, relationship.target):
                if key not in self._index:
                    kind = relationship.relationship_type
                    problems.append(f"inferred {kind} names a missing entity {key}")
        return problems
