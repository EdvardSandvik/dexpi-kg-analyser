"""References between model elements, resolved or not (FR-ING-007, FR-MOD-006).

Readers resolve every reference into an element key (decision record 0003). A reference whose
target cannot be found is kept as an :class:`UnresolvedReference` record, never raised as an error;
the knowledge graph builder turns it into an ``UnresolvedReference`` node linked by
``HAS_UNRESOLVED_REFERENCE`` from the element that holds it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, TypeAlias, get_args

from dexpi_kg.model.keys import ElementKey
from dexpi_kg.model.provenance import ElementProvenance

ReferenceAttribute = Literal[
    "FromID",
    "ToID",
    "FromNode",
    "ToNode",
    "ItemID",
    "TagName",
    "Name",
    "ItemURI",
    "PersistentIDIdentifier",
    "FlowIn",
    "FlowOut",
]
"""Verbatim name of the referencing attribute (schema enumeration ``referenceAttribute``)."""

UnresolvedReason = Literal[
    "notFound",
    "indexOutOfRange",
    "noConnectionPoints",
    "ambiguousTag",
    "unsupportedForm",
    "noReference",
]
"""Why a reference is unresolved (schema enumeration ``unresolvedReason``).

- ``notFound``: no element has the referenced ID (or tag, for the tag form);
- ``indexOutOfRange``: a ``FromNode``/``ToNode`` index beyond the target's nodes, or a
  ``FlowIn``/``FlowOut`` index beyond the owner's nodes;
- ``noConnectionPoints``: a node index on a target without nodes;
- ``ambiguousTag``: a tag-form reference that matches more than one element;
- ``unsupportedForm``: an association that references by a by-name form (decision record 0008);
- ``noReference``: an association without any reference attribute (attribute ``ItemID``,
  value ``""``).
"""

ReferenceForm = Literal["id", "tag"]
"""How a segment end was referenced (schema enumeration ``referenceForm``)."""

REFERENCE_ATTRIBUTES: tuple[str, ...] = get_args(ReferenceAttribute)
UNRESOLVED_REASONS: tuple[str, ...] = get_args(UnresolvedReason)
REFERENCE_FORMS: tuple[str, ...] = get_args(ReferenceForm)

_ITEM_ATTRIBUTES = frozenset({"FromID", "ToID"})


@dataclass(frozen=True, slots=True, kw_only=True)
class ResolvedReference:
    """A reference that resolved to ``target``.

    ``value`` is the verbatim attribute value; for ``FromNode``/``ToNode`` it is the node index,
    which is kept only as provenance while ``target`` is the node's key (FR-MOD-006). ``form`` is
    required for ``FromID`` and ``ToID`` and absent otherwise. ``provenance`` points to the
    attribute (``.../Connection[1]/@FromID``).
    """

    attribute: ReferenceAttribute
    value: str
    target: ElementKey
    provenance: ElementProvenance
    form: ReferenceForm | None = None

    def __post_init__(self) -> None:
        if self.attribute not in REFERENCE_ATTRIBUTES:
            raise ValueError(f"unknown reference attribute: {self.attribute!r}")
        if (self.attribute in _ITEM_ATTRIBUTES) != (self.form is not None):
            raise ValueError("form is required for FromID and ToID and not allowed otherwise")
        if self.form is not None and self.form not in REFERENCE_FORMS:
            raise ValueError(f"unknown reference form: {self.form!r}")


@dataclass(frozen=True, slots=True, kw_only=True)
class UnresolvedReference:
    """A reference whose target the reader could not find (schema class ``UnresolvedReference``).

    ``key`` is the referencing element's key + ``@`` + attribute name (decision record 0005); for
    an association the referencing element is the ``<Association>`` element itself.
    """

    key: ElementKey
    attribute: ReferenceAttribute
    value: str
    reason: UnresolvedReason
    provenance: ElementProvenance

    def __post_init__(self) -> None:
        if self.attribute not in REFERENCE_ATTRIBUTES:
            raise ValueError(f"unknown reference attribute: {self.attribute!r}")
        if self.reason not in UNRESOLVED_REASONS:
            raise ValueError(f"unknown unresolved reason: {self.reason!r}")


Reference: TypeAlias = ResolvedReference | UnresolvedReference
