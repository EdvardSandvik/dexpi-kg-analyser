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
    "targetNotModelled",
    "notANode",
]
"""Why a reference is unresolved (schema enumeration ``unresolvedReason``).

- ``notFound``: no element of the file has the referenced XML ID and, for ``FromID`` and ``ToID``,
  no element has it as its tag (the tag form); an empty value is always ``notFound``;
- ``indexOutOfRange``: a ``FromNode``/``ToNode`` index beyond the target's nodes, or a
  ``FlowIn``/``FlowOut`` index beyond the owner's nodes;
- ``noConnectionPoints``: a node index on a target without nodes;
- ``ambiguousTag``: a tag-form reference that matches more than one element;
- ``unsupportedForm``: an association that references by a by-name form (decision record 0008);
- ``noReference``: an association without any reference attribute (attribute ``ItemID``,
  value ``""``);
- ``targetNotModelled``: the value is the XML ID of an element of the file that the reader does
  not map to the model (a drawing element, a connection point ``Node``, a plain Proteus element, a
  DEXPI class the reader does not map, or an element in an out-of-scope part such as the shape
  catalogue). The record names the element (``target_element``), its kind (``target_kind``) and,
  when the class tables identify it, its DEXPI class (``target_dexpi_class``). A ``FromNode`` or
  ``ToNode`` index whose item is such an element has this reason too, with the item's details.
  Added on 2026-10-13: DEXPI 1.3 section 3.5 makes these attributes XML identifier
  references, and an identifier that exists in the file is not "not found";
- ``notANode``: a ``FromNode``/``ToNode`` end of a DEXPI XML file (``SourceNode``,
  ``TargetNode``) names an object that the reader maps, but not as a piping node (schema 0.5.0).
"""

TargetKind = Literal["dexpiClass", "connectionPoint", "graphics", "outOfScope", "proteus"]
"""What a ``targetNotModelled`` reference points to (schema enumeration ``targetKind``).

- ``dexpiClass``: an element whose tag is the XML tag of a class of the DEXPI class tables (of
  either supported version) that the reader does not map;
- ``connectionPoint``: a ``Node`` of a ``ConnectionPoints`` element that is not a node entity (the
  first node, or a node of an element that is not a node owner);
- ``graphics``: a Proteus drawing element (``readers/proteus/graphics.py``);
- ``outOfScope``: an element inside an out-of-scope part of the file (schema ``out_of_scope``);
- ``proteus``: any other element, for example the Proteus ``ProcessInstrument``, which is not a
  DEXPI class.
"""

ReferenceForm = Literal["id", "tag"]
"""How a segment end was referenced (schema enumeration ``referenceForm``)."""

REFERENCE_ATTRIBUTES: tuple[str, ...] = get_args(ReferenceAttribute)
UNRESOLVED_REASONS: tuple[str, ...] = get_args(UnresolvedReason)
REFERENCE_FORMS: tuple[str, ...] = get_args(ReferenceForm)
TARGET_KINDS: tuple[str, ...] = get_args(TargetKind)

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

    ``target_element``, ``target_kind`` and ``target_dexpi_class`` describe the element that the
    value names when the reason is ``targetNotModelled``; they are ``None`` for every other reason
    (``target_dexpi_class`` may also be ``None`` for that reason, when the class tables do not
    identify one class).
    """

    key: ElementKey
    attribute: ReferenceAttribute
    value: str
    reason: UnresolvedReason
    provenance: ElementProvenance
    target_element: str | None = None
    target_kind: TargetKind | None = None
    target_dexpi_class: str | None = None

    def __post_init__(self) -> None:
        if self.attribute not in REFERENCE_ATTRIBUTES:
            raise ValueError(f"unknown reference attribute: {self.attribute!r}")
        if self.reason not in UNRESOLVED_REASONS:
            raise ValueError(f"unknown unresolved reason: {self.reason!r}")
        described = self.reason == "targetNotModelled"
        if described != (self.target_element is not None and self.target_kind is not None):
            raise ValueError(
                "target_element and target_kind are required for targetNotModelled "
                "and not allowed otherwise"
            )
        if not described and self.target_dexpi_class is not None:
            raise ValueError("target_dexpi_class is only allowed for targetNotModelled")
        if self.target_kind is not None and self.target_kind not in TARGET_KINDS:
            raise ValueError(f"unknown target kind: {self.target_kind!r}")


Reference: TypeAlias = ResolvedReference | UnresolvedReference
