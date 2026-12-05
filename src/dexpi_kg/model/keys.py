"""Element keys: the stable, source-derived identity of every model element.

Architecture decision record 0005, section 3, defines the key forms. A key never depends on Python
object identity (FR-MOD-003); together with the document key it is the only input of the opaque
instance identifiers that the knowledge graph builder mints.

| Element | Key |
|---|---|
| element with an ID, first occurrence | ``id:`` + ID |
| k-th further occurrence of a duplicated ID (k = 2, 3, ...) | ``id:`` + ID + ``~`` + k |
| element without an ID | parent key + ``/`` + tag + ``[n]``, n = 1-based among same-tag siblings |
| root element | ``/PlantModel[1]`` (or ``/Model[1]``) |
| source document | the constant ``document`` |
| unresolved reference | referencing element key + ``@`` + attribute (+ ``#k``, k-th list item) |
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True, order=True)
class ElementKey:
    """The key of one source element, unique within one source document."""

    value: str

    def __post_init__(self) -> None:
        if not isinstance(self.value, str) or not self.value:
            raise ValueError("an element key must be a non-empty string")

    def __str__(self) -> str:
        return self.value

    @classmethod
    def for_id(cls, element_id: str, occurrence: int = 1) -> ElementKey:
        """Key of an element with an ID; ``occurrence`` is k for the k-th element with that ID."""
        if not element_id:
            raise ValueError("an element ID must be non-empty")
        if occurrence < 1:
            raise ValueError("the occurrence of an ID counts from 1")
        if occurrence == 1:
            return cls(f"id:{element_id}")
        return cls(f"id:{element_id}~{occurrence}")

    @classmethod
    def for_root(cls, tag: str) -> ElementKey:
        """Key of the root element, for example ``/PlantModel[1]``."""
        _check_tag(tag)
        return cls(f"/{tag}[1]")

    def child(self, tag: str, position: int) -> ElementKey:
        """Key of a child element without an ID, at ``position`` among its same-tag siblings."""
        _check_tag(tag)
        if position < 1:
            raise ValueError("the position of a child counts from 1")
        return ElementKey(f"{self.value}/{tag}[{position}]")

    def attribute(self, name: str, item: int | None = None) -> ElementKey:
        """Key of an unresolved reference held in attribute ``name`` of this element."""
        _check_tag(name)
        if item is None:
            return ElementKey(f"{self.value}@{name}")
        if item < 1:
            raise ValueError("the item of a reference list counts from 1")
        return ElementKey(f"{self.value}@{name}#{item}")

    @property
    def is_id_key(self) -> bool:
        """Whether the key was derived from an element ID."""
        return self.value.startswith("id:")


def _check_tag(tag: str) -> None:
    if not tag or any(ch in tag for ch in "/[]@#~"):
        raise ValueError(f"not a usable element or attribute name: {tag!r}")


#: Key of the source document record (architecture decision record 0005, section 3).
DOCUMENT_KEY = ElementKey("document")
#: Keys of the run-level records of the Resource Description Framework export.
DATASET_KEY = ElementKey("dataset")
BUILD_KEY = ElementKey("build")
AGENT_KEY = ElementKey("agent")
