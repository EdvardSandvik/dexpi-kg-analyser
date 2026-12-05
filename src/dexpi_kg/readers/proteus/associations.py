"""The association-type map (decision record 0003, "Association-type map").

An ``<Association Type="...">`` becomes a typed relationship when it implements exactly one
attribute of the class tables. The map is keyed by (owner class, attribute name); both the
``Type`` that the owner writes (forward) and the ``Type`` that the referenced element writes
(inverse) are taken from the tables (``association_type`` and ``opposite_association_type``).
"""

from __future__ import annotations

from dataclasses import dataclass

from dexpi_kg.model.entities import AssociationSide
from dexpi_kg.readers.proteus.spec_tables import AssociationAttribute, SpecTables


@dataclass(frozen=True, slots=True)
class ResolvedAttribute:
    """The attribute an association implements and the side the holder is on."""

    attribute: AssociationAttribute
    side: AssociationSide


def resolve_attribute(
    spec: SpecTables,
    association_type: str,
    holder_class: str | None,
    target_class: str | None,
) -> ResolvedAttribute | None:
    """Find the one attribute that an association implements, or ``None``.

    Forward candidates are attributes of the holder's class (with inherited ones) whose forward
    type equals ``association_type`` and whose target type the target's class satisfies. Inverse
    candidates are attributes of the target's class whose opposite type equals ``association_type``
    and whose target type the holder's class satisfies. A class that is unknown does not filter.
    Exactly one forward candidate wins; with none, exactly one inverse candidate wins; anything
    else is ambiguous or unknown, and the association stays a generic ``ASSOCIATED_WITH`` edge
    (never resolved by guesswork).
    """
    forward: list[AssociationAttribute] = []
    if holder_class is not None and spec.has_class(holder_class):
        for item in spec.association_attributes(holder_class):
            if item.forward_type == association_type and (
                target_class is None or spec.is_a(target_class, item.target_type)
            ):
                forward.append(item)
    if len(forward) == 1:
        return ResolvedAttribute(forward[0], "forward")
    if forward:
        return None
    inverse: list[AssociationAttribute] = []
    if target_class is not None and spec.has_class(target_class):
        for item in spec.association_attributes(target_class):
            if item.inverse_type == association_type and (
                holder_class is None or spec.is_a(holder_class, item.target_type)
            ):
                inverse.append(item)
    if len(inverse) == 1:
        return ResolvedAttribute(inverse[0], "inverse")
    return None
