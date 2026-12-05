"""Read access to the class tables of the DEXPI specification (``spec/dexpi_1_3.yaml`` and
``spec/dexpi_1_4.yaml``), as loaded by ``spec/tables.py``.

The reader uses the tables for three things: the concrete DEXPI class of an element (from its
``ComponentClass``), the names of the generic attributes that carry a DEXPI data attribute, and
the association-type map of decision record 0003 (keyed by owner class and attribute name).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from dexpi_kg.spec.tables import load_spec_data


@dataclass(frozen=True, slots=True)
class AssociationAttribute:
    """One association attribute of a class table.

    ``declaring_class`` is the class whose table lists the attribute, ``forward_type`` is the
    ``Association@Type`` that the owner writes, ``inverse_type`` the one that the referenced
    element writes, and ``target_type`` the class that the attribute's value must be.
    """

    declaring_class: str
    name: str
    forward_type: str
    inverse_type: str | None
    target_type: str

    @property
    def qualified_name(self) -> str:
        """``DeclaringClass.AttributeName``, the form used in the schema and in the model."""
        return f"{self.declaring_class}.{self.name}"


class SpecTables:
    """The class tables of one DEXPI version, indexed for the reader."""

    def __init__(self, data: Mapping[str, Any]) -> None:
        self.version: str = str(data["meta"]["dexpi_version"])
        self.classes: Mapping[str, Mapping[str, Any]] = data["classes"]
        self.header: Mapping[str, Any] = data["header"]
        self._by_component_class: dict[str, str] = {}
        for name, entry in self.classes.items():
            component_class = entry.get("component_class")
            if component_class and (
                component_class not in self._by_component_class or component_class == name
            ):
                self._by_component_class[component_class] = name
        self._ancestors: dict[str, frozenset[str]] = {
            name: frozenset(entry.get("ancestors", ())) | {name}
            for name, entry in self.classes.items()
        }
        self._generic_names: dict[str, set[str]] = {}
        self._associations: dict[str, list[AssociationAttribute]] = {}
        self._inverse: dict[str, list[AssociationAttribute]] = {}
        for name, entry in self.classes.items():
            for attribute_name, attribute in entry.get("attributes", {}).items():
                implementation = str(attribute.get("implementation") or "")
                if implementation.startswith("generic_attribute") and attribute.get("xml_name"):
                    self._generic_names.setdefault(attribute_name, set()).add(
                        str(attribute["xml_name"])
                    )
                if implementation == "association" and attribute.get("association_type"):
                    item = AssociationAttribute(
                        declaring_class=name,
                        name=attribute_name,
                        forward_type=str(attribute["association_type"]),
                        inverse_type=attribute.get("opposite_association_type"),
                        target_type=str(attribute.get("type") or ""),
                    )
                    self._associations.setdefault(name, []).append(item)

    def class_for_component_class(self, component_class: str | None) -> str | None:
        """The table class that a ``ComponentClass`` value names, or ``None`` if unknown."""
        if not component_class:
            return None
        return self._by_component_class.get(component_class)

    def has_class(self, name: str | None) -> bool:
        """Whether ``name`` is a class of the table."""
        return name is not None and name in self.classes

    def is_a(self, class_name: str | None, other: str) -> bool:
        """Whether ``class_name`` is ``other`` or inherits from it (per the table)."""
        return class_name is not None and other in self._ancestors.get(class_name, ())

    def xml_tags(self, class_name: str) -> str | None:
        """The XML tag of a class, as the table states it."""
        entry = self.classes.get(class_name)
        return None if entry is None else entry.get("xml_tag")

    def generic_attribute_names(self, attribute: str) -> frozenset[str]:
        """The generic attribute names that may carry the DEXPI data attribute ``attribute``.

        These are the ``xml_name`` values of every class table entry with that attribute name, plus
        the conventional ``<Attribute>AssignmentClass`` form.
        """
        names = set(self._generic_names.get(attribute, ()))
        names.add(f"{attribute}AssignmentClass")
        return frozenset(names)

    def association_attributes(self, class_name: str) -> tuple[AssociationAttribute, ...]:
        """The association attributes of a class, own first, then inherited, in table order."""
        result: list[AssociationAttribute] = []
        seen: set[str] = set()
        inherited = self._ancestors.get(class_name, frozenset()) - {class_name}
        for ancestor in [class_name, *sorted(inherited)]:
            for item in self._associations.get(ancestor, ()):
                if item.qualified_name not in seen:
                    seen.add(item.qualified_name)
                    result.append(item)
        return tuple(result)


@lru_cache(maxsize=4)
def load_spec_tables(version: str) -> SpecTables:
    """Index the class tables of ``version`` (``1.3`` or ``1.4``) for the reader; cached.

    The file is parsed once per process by :func:`dexpi_kg.spec.tables.load_spec_data`, which the
    rules share.
    """
    return SpecTables(load_spec_data(version))
