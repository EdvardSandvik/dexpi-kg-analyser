"""Category A rules on the model and knowledge graph layers.

Model layer rules read the canonical model of one file: the reader's unresolved-reference records
(DEXPI-CONF-021 to -024 and -030; DEXPI-CONF-021 and -022 also read the class tables and the
schema's endpoint lists for a reference to an element that the reader does not map),
the resolved reference forms, and the connections, tags and associations of the entities
(DEXPI-CONF-031 to -033). Knowledge graph layer rules read the graph (DEXPI-CONF-025, -028 and
-029). No module here reads the XML tree or imports a reader.

DEXPI-CONF-030 to -033 are heuristics: the catalogue labels them, and the engine sets their kind
and severity; a rule here never does.
"""

from __future__ import annotations

import functools
import weakref
from collections import defaultdict
from collections.abc import Iterator, Mapping

from dexpi_kg.kg.graph import Edge, KnowledgeGraph
from dexpi_kg.model.entities import (
    Association,
    DexpiModel,
    Drawing,
    Entity,
    Equipment,
    MetaData,
    PipingNetworkSegment,
    PlantStructureItem,
    SegmentConnection,
    SignalConveyingFunction,
)
from dexpi_kg.model.references import Reference, ResolvedReference, UnresolvedReference
from dexpi_kg.rules.base import EvidenceInput, Location, Violation
from dexpi_kg.rules.context import RuleContext
from dexpi_kg.rules.registry import register
from dexpi_kg.schema import load_schema
from dexpi_kg.schema.types import RelationshipDef
from dexpi_kg.spec.profiles import (
    TABLE_VERSIONS,
    has_class_tables,
    table_versions,
    version_profile,
)
from dexpi_kg.spec.tables import class_tables

# ------------------------------------------------------------------------------ shared helpers


def _unresolved(
    ctx: RuleContext, attributes: tuple[str, ...], reasons: tuple[str, ...]
) -> Iterator[tuple[Entity, UnresolvedReference]]:
    """The unresolved-reference records with one of the attributes and reasons, with the holder."""
    for holder, reference in ctx.model.references():
        if (
            isinstance(reference, UnresolvedReference)
            and reference.attribute in attributes
            and reference.reason in reasons
        ):
            yield holder, reference


def _describe(entity: Entity) -> str:
    """A short name of an element for a message: its XML identifier, else its XPath."""
    provenance = entity.provenance
    if provenance.element_id:
        return f"'{provenance.element_id}'"
    return provenance.xpath


def _location(holder: Entity, reference: Reference) -> Location:
    return Location(
        line=reference.provenance.line,
        xpath=reference.provenance.xpath,
        element_id=holder.provenance.element_id,
    )


# ------------------------------------------------- references to elements the reader does not map

#: How a message names an element that is in the file but not a DEXPI object of the plant.
_NOT_A_DEXPI_OBJECT: Mapping[str, str] = {
    "graphics": "a drawing (graphics) element, not a DEXPI object",
    "connectionPoint": "a connection point of an item, not a DEXPI object",
    "outOfScope": "inside a part of the file that holds no plant data (such as the shape "
    "catalogue), not a DEXPI object of the plant",
    "proteus": "not a DEXPI class",
}


def _article(word: str) -> str:
    return "an" if word[:1].lower() in "aeiou" else "a"


def _target_evidence(record: UnresolvedReference) -> dict[str, EvidenceInput]:
    """The evidence keys that describe a ``targetNotModelled`` record's target."""
    evidence: dict[str, EvidenceInput] = {"reason": record.reason}
    if record.target_element is not None:
        evidence["targetElement"] = record.target_element
    if record.target_kind is not None:
        evidence["targetKind"] = record.target_kind
    if record.target_dexpi_class is not None:
        evidence["targetDexpiClass"] = record.target_dexpi_class
    return evidence


def _target_phrase(record: UnresolvedReference) -> str:
    """``a SignalConnectorSymbol element, a drawing (graphics) element, not a DEXPI object``."""
    element = record.target_element or "unknown"
    kind = record.target_kind or "proteus"
    what = _NOT_A_DEXPI_OBJECT.get(kind, "not a DEXPI class")
    named = f"{_article(element)} {element} element"
    if kind == "connectionPoint":
        return f"{_article(element)} {element} of a ConnectionPoints element, {what}"
    if kind == "outOfScope":
        return f"{named} {what}"
    if kind == "proteus":
        return f"{named}, which is {what}"
    return f"{named}, {what}"


def _dexpi_candidates(version: str | None, record: UnresolvedReference) -> frozenset[str]:
    """The DEXPI classes (with their ancestors) that the target element may implement.

    The class the reader identified, else every class whose XML tag is the element's tag; each
    with its ancestors from the class tables of the file's version first and the other version
    second (as DEXPI-CONF-028 does).
    """
    found: set[str] = set()
    for table_version in table_versions(version):
        tables = class_tables(table_version)
        if record.target_dexpi_class is not None:
            names = [version_profile(version).table_class_name(record.target_dexpi_class)]
        else:
            names = [
                name for name, tags in tables.accepted_tags.items() if record.target_element in tags
            ]
        for name in names:
            entry = tables.classes.get(name)
            if entry is not None:
                found.update((name, *entry.get("ancestors", ())))
        if found:
            break
    return frozenset(found)


# ------------------------------------------------------------------------------ DEXPI-CONF-021


@register("DEXPI-CONF-021")
def association_item_id_resolves(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``model``: Association@ItemID that names no DEXPI object of the file.

    ``notFound``: the value matches no XML ID of the file. ``targetNotModelled``: the
    value is the XML ID of an element that is not a DEXPI object (a drawing element, a connection
    point, a plain Proteus element or a template in the shape catalogue); every reference attribute
    of the class tables has a DEXPI class as its type, so such an element cannot be its value
    (specification 1.3 section 3.5). An element whose tag is the XML tag of a DEXPI class that the
    reader does not map is not reported: that is a gap of the analyser, not of the file.
    """
    for holder, record in _unresolved(ctx, ("ItemID",), ("notFound", "targetNotModelled")):
        if record.reason == "targetNotModelled":
            if record.target_kind == "dexpiClass":
                continue
            yield Violation(
                message=(
                    f"Association@ItemID '{record.value}' on {_describe(holder)} refers to "
                    f"{_target_phrase(record)}, so it cannot be the value of a DEXPI reference "
                    "attribute."
                ),
                location=_location(holder, record),
                evidence={
                    "attribute": record.attribute,
                    "value": record.value,
                    **_target_evidence(record),
                },
            )
            continue
        yield Violation(
            message=(
                f"Association@ItemID '{record.value}' on {_describe(holder)} matches no element "
                "ID in the file."
            ),
            location=_location(holder, record),
            evidence={"attribute": record.attribute, "value": record.value},
        )


# ------------------------------------------------------------------------------ DEXPI-CONF-022


@register("DEXPI-CONF-022")
def connection_ends_resolve(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``model``: Connection@FromID and @ToID that name no item, or name several by tag.

    Three reasons are reported, each with its own message: ``notFound`` (no XML ID and no tag-form
    reference matches), ``ambiguousTag`` (the tag form matches more than one element, so the
    connection end cannot be resolved) and ``targetNotModelled`` (the value is the XML
    ID of an element that the reader does not map). The last is reported when the element is not
    a DEXPI object (drawing element, connection point, plain Proteus element, shape catalogue
    template) or is of a DEXPI class that may not be that end of a connection; the classes allowed
    are the ones DEXPI-CONF-028 allows for ``HAS_SOURCE_ITEM`` and ``HAS_TARGET_ITEM``. An element
    of a DEXPI class that may be the end is not reported: the reader's gap, not the file's.

    The ``<Connection>`` of a signal line (the holder is a ``SignalConveyingFunction``) is not
    defined by the specification, which gives ``FromID`` and ``ToID`` to a piping network segment
    only (spec13 8.54.26, 8.54.28); a signal line's specified ends are its logical start and end.
    So on a signal line only ``notFound`` and ``ambiguousTag`` are reported: an identifier of an
    existing element is never a finding there, whatever the element (user decision of 2026-10-13).
    """
    for holder, record in _unresolved(
        ctx, ("FromID", "ToID"), ("notFound", "ambiguousTag", "targetNotModelled")
    ):
        evidence: dict[str, EvidenceInput] = {
            "attribute": record.attribute,
            "value": record.value,
            "reason": record.reason,
        }
        if record.reason == "targetNotModelled":
            if isinstance(holder, SignalConveyingFunction):
                continue
            end = "start" if record.attribute == "FromID" else "end"
            if record.target_kind == "dexpiClass":
                allowed = _connection_end_classes(record.attribute)
                classes = _dexpi_candidates(ctx.dexpi_version, record)
                if not classes.isdisjoint(frozenset(allowed[0]) | allowed[1]):
                    continue
                shown = record.target_dexpi_class or record.target_element
                message = (
                    f"Connection@{record.attribute} '{record.value}' refers to "
                    f"{_article(record.target_element or '')} {record.target_element} element "
                    f"(DEXPI class {shown}), which is not a class that a connection may {end} at: "
                    f"{', '.join(allowed[0])}."
                )
            elif record.target_kind == "connectionPoint":
                node = "FromNode" if record.attribute == "FromID" else "ToNode"
                message = (
                    f"Connection@{record.attribute} '{record.value}' refers to a "
                    f"{record.target_element} of a ConnectionPoints element, not to an item; a "
                    f"connection names the item that owns the node and gives the node in {node}."
                )
            else:
                message = (
                    f"Connection@{record.attribute} '{record.value}' refers to "
                    f"{_target_phrase(record)}, so it is not an item that a connection may "
                    f"{end} at."
                )
            evidence.update(_target_evidence(record))
            yield Violation(
                message=message,
                location=Location(
                    line=record.provenance.line,
                    xpath=record.provenance.xpath,
                    element_id=record.provenance.element_id,
                ),
                evidence=evidence,
            )
            continue
        if record.reason == "ambiguousTag":
            message = (
                f"Connection@{record.attribute} '{record.value}' matches no XML ID and is the tag "
                "of more than one element, so it cannot be resolved."
            )
        else:
            message = (
                f"Connection@{record.attribute} '{record.value}' matches no XML ID and no "
                "tag-form reference in the file."
            )
        yield Violation(
            message=message,
            location=Location(
                line=record.provenance.line,
                xpath=record.provenance.xpath,
                element_id=record.provenance.element_id,
            ),
            evidence=evidence,
        )


def _connection_end_classes(attribute: str) -> tuple[tuple[str, ...], frozenset[str]]:
    """The classes allowed at a piping network segment's connection end: the schema list, and the
    class-table types.

    ``FromID`` is the end of ``HAS_SOURCE_ITEM`` and ``ToID`` of ``HAS_TARGET_ITEM``; the answer is
    the relationship's ``range_includes`` (shown in messages) and the types of the class-table
    attributes it implements, exactly what DEXPI-CONF-028 accepts for the edge's target. A signal
    line's connection ends are not judged by class.
    """
    name = "HAS_SOURCE_ITEM" if attribute == "FromID" else "HAS_TARGET_ITEM"
    relationship = load_schema().get_relationship(name)
    assert relationship is not None
    _, table_types = _table_classes_of(relationship)
    return relationship.range_includes, table_types


# ------------------------------------------------------------------------------ DEXPI-CONF-023


@register("DEXPI-CONF-023")
def connection_ends_are_xml_ids(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``model``: a FromID or ToID that resolved only in the tag form."""
    for holder, reference in ctx.model.references():
        if (
            isinstance(reference, ResolvedReference)
            and reference.attribute in ("FromID", "ToID")
            and reference.form == "tag"
        ):
            target = ctx.model.get(reference.target)
            target_id = target.provenance.element_id if target is not None else None
            evidence: dict[str, EvidenceInput] = {
                "attribute": reference.attribute,
                "value": reference.value,
            }
            if target_id:
                evidence["targetElementId"] = target_id
            hint = f" (the element with ID '{target_id}')" if target_id else ""
            yield Violation(
                message=(
                    f"Connection@{reference.attribute} '{reference.value}' is a tag-form "
                    f"reference{hint}, not the XML ID of the item."
                ),
                location=_location(holder, reference),
                evidence=evidence,
            )


# ------------------------------------------------------------------------------ DEXPI-CONF-024


@register("DEXPI-CONF-024")
def node_index_valid(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``model``: a FromNode or ToNode index outside the nodes of the referenced item.

    Only piping network segments are checked: a signal line's ends are its logical start and end,
    and its drawn Connection is not judged (user decision of 2026-10-17).
    """
    for holder, record in _unresolved(
        ctx, ("FromNode", "ToNode"), ("indexOutOfRange", "noConnectionPoints")
    ):
        if isinstance(holder, SignalConveyingFunction):
            continue
        item_attribute = "FromID" if record.attribute == "FromNode" else "ToID"
        item = _connection_item(holder, item_attribute)
        item_name = f"'{item.value}'" if item is not None else "the referenced item"
        evidence: dict[str, EvidenceInput] = {
            "attribute": record.attribute,
            "value": record.value,
            "reason": record.reason,
        }
        if item is not None:
            evidence["item"] = item.value
        if record.reason == "noConnectionPoints":
            detail = f"{item_name} has no ConnectionPoints"
        else:
            count = _node_count(ctx, item)
            detail = f"{item_name} has no node with that index"
            if count is not None:
                detail = f"{item_name} has {count} node(s), numbered 1 to {count}"
                evidence["nodeCount"] = count
        yield Violation(
            message=f"Connection@{record.attribute} index {record.value}: {detail}.",
            location=_location(holder, record),
            evidence=evidence,
        )


def _connection_item(holder: Entity, attribute: str) -> Reference | None:
    connection = getattr(holder, "connection", None)
    if not isinstance(connection, SegmentConnection):
        return None
    return connection.source_item if attribute == "FromID" else connection.target_item


def _node_count(ctx: RuleContext, item: Reference | None) -> int | None:
    if not isinstance(item, ResolvedReference):
        return None
    target = ctx.model.get(item.target)
    nodes = getattr(target, "nodes", None)
    return len(nodes) if nodes is not None else None


# ------------------------------------------------------------------------------ DEXPI-CONF-030


@register("DEXPI-CONF-030")
def association_not_resolved(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``model``: an Association that the analyser could not resolve (not a dangling ID).

    In a DEXPI XML file (version profile not Proteus) the records are ``References`` tokens in the
    name form, on any reference property including the four ends of a segment or a piping
    connection, and the message names the property.
    """
    proteus = version_profile(ctx.dexpi_version).proteus
    attributes = _ALL_REFERENCE_ATTRIBUTES if proteus else _DEXPI_XML_REFERENCE_ATTRIBUTES
    for holder, record in _unresolved(ctx, attributes, ("unsupportedForm", "noReference")):
        if not proteus:
            yield _dexpi_xml_unresolved(holder, record)
            continue
        evidence: dict[str, EvidenceInput] = {"reason": record.reason}
        if record.reason == "unsupportedForm":
            evidence["referenceAttribute"] = record.attribute
            evidence["referenceValue"] = record.value
            message = (
                f"The Association on {_describe(holder)} references by {record.attribute} "
                f"'{record.value}', a form this analyser does not resolve."
            )
        else:
            message = (
                f"The Association on {_describe(holder)} has no ItemID and no other reference "
                "attribute."
            )
        yield Violation(message=message, location=_location(holder, record), evidence=evidence)


_ALL_REFERENCE_ATTRIBUTES = ("ItemID", "TagName", "Name", "ItemURI", "PersistentIDIdentifier")
#: The attributes under which the DEXPI XML reader keeps a reference (R-08): ``Name`` for a name
#: form token of a reference property, the 1.x connection attributes for the ends of a connection.
_DEXPI_XML_REFERENCE_ATTRIBUTES = ("ItemID", "Name", "FromID", "ToID", "FromNode", "ToNode")
_DEXPI_XML_END_NAMES = {
    "FromID": "SourceItem",
    "ToID": "TargetItem",
    "FromNode": "SourceNode",
    "ToNode": "TargetNode",
}


def _dexpi_xml_unresolved(holder: Entity, record: UnresolvedReference) -> Violation:
    """The DEXPI-CONF-030 violation of a DEXPI XML reference: a token in the name form, or an
    empty ``objects``."""
    prop = _DEXPI_XML_END_NAMES.get(record.attribute)
    if prop is None:
        associations: tuple[Association, ...] = getattr(holder, "associations", ())
        prop = next((a.association_type for a in associations if a.target is record), None)
    named = f"The References '{prop}'" if prop else "A References"
    evidence: dict[str, EvidenceInput] = {"reason": record.reason}
    if prop:
        evidence["property"] = prop
    if record.reason == "unsupportedForm":
        evidence["referenceValue"] = record.value
        message = (
            f"{named} of {_describe(holder)} names its target in the name form "
            f"'{record.value}', not by an identifier ('#id'); this analyser resolves only "
            "identifiers."
        )
    else:
        message = f"{named} of {_describe(holder)} names no object."
    return Violation(message=message, location=_location(holder, record), evidence=evidence)


# ------------------------------------------------------------------------------ DEXPI-CONF-031


@register("DEXPI-CONF-031")
def connection_with_one_end(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``model``: a segment Connection with a FromID but no ToID, or the reverse.

    Heuristic observation (the specification allows the case). The message names the ends as the
    file does: ``FromID`` and ``ToID`` in Proteus, ``SourceItem`` and ``TargetItem`` in DEXPI XML
    (the version profile).
    """
    profile = version_profile(ctx.dexpi_version)
    source_term, target_term = profile.connection_end_terms
    holder = "The Connection of segment" if profile.proteus else "The segment"
    for segment in ctx.model.of_type(PipingNetworkSegment):
        connection = segment.connection
        if connection is None:
            continue
        has_source = connection.source_item is not None
        has_target = connection.target_item is not None
        if has_source == has_target:
            continue
        present, missing = (source_term, target_term) if has_source else (target_term, source_term)
        present_ref = connection.source_item if has_source else connection.target_item
        assert present_ref is not None
        yield Violation(
            message=(
                f"{holder} {_describe(segment)} has {present} "
                f"'{present_ref.value}' but no {missing}."
            ),
            location=Location(
                line=connection.provenance.line,
                xpath=connection.provenance.xpath,
                element_id=segment.provenance.element_id,
            ),
            evidence={"missingEnd": missing, "presentEnd": present, "value": present_ref.value},
        )


# ------------------------------------------------------------------------------ DEXPI-CONF-035

_LOGICAL_ENDS = (
    ("has logical start", "SignalConveyingFunction.Source", "logical start"),
    ("has logical end", "SignalConveyingFunction.Target", "logical end"),
)
#: The DEXPI XML property of each logical end, and the reasons of an unresolved reference that
#: another rule reports: a ``#id`` that names no object (DEXPI-CONF-045) and a name-form reference
#: (DEXPI-CONF-030).
_DEXPI_XML_ENDS = {"logical start": "Source", "logical end": "Target"}
_REPORTED_ELSEWHERE = frozenset({"notFound", "unsupportedForm"})


@register("DEXPI-CONF-035")
def signal_line_with_open_end(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``model``: a signal line without a logical start or without a logical end.

    Heuristic observation: Source and Target have multiplicity 0..1 (spec13 9.26.6, 9.26.7). The
    drawn Connection does not count as an end, because the specification gives a signal line its
    ends only as associations (9.26 to 9.28; user decision of 2026-10-13). An end is present when
    the line holds an association of the end's type or one that the reader resolved to the
    reference attribute ``Source`` or ``Target`` with the line as its owner (the form of a DEXPI 2.0
    reference, which has no association type of its own).

    In a DEXPI 2.0 file an end whose ``Source`` or ``Target`` reference is written but names no
    object of the file (``#id``, DEXPI-CONF-045) or is in the name form (DEXPI-CONF-030) is
    present: those rules report the reference, so this rule does not report it a second time.
    """
    for line in ctx.model.of_type(SignalConveyingFunction):
        types = {association.association_type for association in line.associations}
        owned = {
            association.dexpi_attribute
            for association in line.associations
            if association.side == "forward"
        }
        dangling = (
            {
                association.association_type
                for association in line.associations
                if isinstance(association.target, UnresolvedReference)
                and association.target.reason in _REPORTED_ELSEWHERE
            }
            if ctx.dexpi_version == "2.0"
            else set()
        )
        missing = [
            name
            for kind, attribute, name in _LOGICAL_ENDS
            if kind not in types
            and attribute not in owned
            and _DEXPI_XML_ENDS[name] not in dangling
        ]
        if not missing:
            continue
        drawn = line.connection is not None and (
            line.connection.source_item is not None or line.connection.target_item is not None
        )
        yield Violation(
            message=(
                f"The signal line {_describe(line)} has no "
                + " and no ".join(missing)
                + (
                    " association; its drawn Connection does not count as an end."
                    if drawn
                    else " association."
                )
            ),
            location=Location(
                line=line.provenance.line,
                xpath=line.provenance.xpath,
                element_id=line.provenance.element_id,
            ),
            evidence={"missingEnds": missing, "drawnConnection": drawn},
        )


# ------------------------------------------------------------------------------ DEXPI-CONF-038

#: The entities of the model that are not plant items: the model itself, the drawing, the
#: metadata and the plant breakdown structure. Every other entity (equipment, nozzles, piping,
#: instrumentation, their nodes and pipes) belongs to a plant item.
_NOT_PLANT_ITEMS = (DexpiModel, Drawing, MetaData, PlantStructureItem)


@register("DEXPI-CONF-038")
def file_without_plant_items(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``model``: the model holds no plant item at all (decision of 2026-10-20).

    Heuristic observation, one per file: no element of the file is read as equipment, piping,
    instrumentation or another DEXPI class of the plant; only the model, its drawing, metadata or
    plant structure are there.
    """
    model = ctx.model
    if any(not isinstance(entity, _NOT_PLANT_ITEMS) for entity in model.entities):
        return
    present = sorted({type(entity).__name__ for entity in model.entities})
    provenance = model.dexpi_model.provenance
    yield Violation(
        message=(
            "The file holds no plant item: no equipment, piping, instrumentation or other element "
            "of a DEXPI class of the plant, so the knowledge graph describes no plant."
            + (f" It holds only: {', '.join(present)}." if present else "")
        ),
        location=Location(
            line=provenance.line, xpath=provenance.xpath, element_id=provenance.element_id
        ),
        evidence={"plantItems": 0, "otherElements": len(model.entities), "otherClasses": present},
    )


# ------------------------------------------------------------------------------ DEXPI-CONF-032


@register("DEXPI-CONF-032")
def duplicate_tag_name(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``model``: the same non-empty TagName on two or more tagged plant items.

    Heuristic observation. The tagged plant items of the model are the ``Equipment`` entities
    (the only entity type with a ``tag_name``).
    """
    groups: dict[str, list[Equipment]] = defaultdict(list)
    for equipment in ctx.model.of_type(Equipment):
        if equipment.tag_name:
            groups[equipment.tag_name].append(equipment)
    for tag_name, items in groups.items():  # first occurrence order, i.e. document order
        if len(items) < 2:
            continue
        names = [item.provenance.element_id or item.provenance.xpath for item in items]
        first = items[0]
        yield Violation(
            message=(
                f"The tag name '{tag_name}' occurs on {len(items)} plant items: "
                + ", ".join(names)
                + "."
            ),
            location=Location(
                line=first.provenance.line,
                xpath=first.provenance.xpath,
                element_id=first.provenance.element_id,
            ),
            evidence={"tagName": tag_name, "count": len(items), "items": names},
        )


# ------------------------------------------------------------------------------ DEXPI-CONF-033


def _opposite_type(version: str, qualified_attribute: str, side: str) -> str | None:
    """The Association type that the other element writes, from the class tables, or ``None``."""
    declaring, _, name = qualified_attribute.partition(".")
    entry = class_tables(version).classes.get(declaring, {}).get("attributes", {}).get(name)
    if entry is None:
        return None
    forward = entry.get("association_type")
    inverse = entry.get("opposite_association_type")
    if not forward or not inverse:
        return None
    return str(inverse) if side == "forward" else str(forward)


@register("DEXPI-CONF-033")
def association_has_inverse(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``model``: a resolved Association whose target lacks the opposite Association.

    Heuristic observation. The pair of types comes from the class tables, keyed by the attribute
    that the reader resolved the association to (owner class and attribute name, disambiguated by
    the target's class). An association whose attribute the reader could not resolve, or whose
    attribute has no opposite type, is not checked.
    """
    version = ctx.dexpi_version
    if not has_class_tables(version):
        return  # no tables of this family; DEXPI 2.0 writes a reference on one side only
    assert version is not None
    for holder in ctx.model.all_entities():
        for association in getattr(holder, "associations", ()):
            violation = _missing_inverse(ctx, version, holder, association)
            if violation is not None:
                yield violation


def _missing_inverse(
    ctx: RuleContext, version: str, holder: Entity, association: Association
) -> Violation | None:
    target = association.target
    if (
        not isinstance(target, ResolvedReference)
        or association.dexpi_attribute is None
        or association.side is None
    ):
        return None
    expected = _opposite_type(version, association.dexpi_attribute, association.side)
    if expected is None:
        return None
    other = ctx.model.get(target.target)
    if other is None:
        return None
    for candidate in getattr(other, "associations", ()):
        back = candidate.target
        if (
            candidate.association_type == expected
            and isinstance(back, ResolvedReference)
            and back.target == holder.key
        ):
            return None
    return Violation(
        message=(
            f"The association '{association.association_type}' from {_describe(holder)} to "
            f"{_describe(other)} has no inverse association '{expected}' on the target."
        ),
        location=Location(
            line=association.provenance.line,
            xpath=association.provenance.xpath,
            element_id=holder.provenance.element_id,
        ),
        evidence={
            "associationType": association.association_type,
            "expectedInverseType": expected,
            "attribute": association.dexpi_attribute,
            "targetItemId": target.value,
        },
    )


# ------------------------------------------------------------------------------ knowledge graph

_EDGES_BY_TYPE: weakref.WeakKeyDictionary[KnowledgeGraph, Mapping[str, tuple[Edge, ...]]] = (
    weakref.WeakKeyDictionary()
)


def _edges_by_type(graph: KnowledgeGraph) -> Mapping[str, tuple[Edge, ...]]:
    """The edges of the graph grouped by relationship type, each group in IRI order; cached.

    ``KnowledgeGraph.edges(type)`` builds and sorts every edge of the graph on each call, so a rule
    that asks for one type after another is quadratic in the number of edges. This groups once per
    graph (and the three rules that read edges share it).
    """
    grouped = _EDGES_BY_TYPE.get(graph)
    if grouped is None:
        lists: dict[str, list[Edge]] = defaultdict(list)
        for edge in graph.edges():
            lists[edge.type].append(edge)
        grouped = {name: tuple(edges) for name, edges in lists.items()}
        _EDGES_BY_TYPE[graph] = grouped
    return grouped


# ------------------------------------------------------------------------------ DEXPI-CONF-025


@register("DEXPI-CONF-025")
def connection_node_is_process(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: the node of a piping connection end is a process node of the end's item.

    Applies to the ``HAS_SOURCE_NODE`` and ``HAS_TARGET_NODE`` edges of a ``PipingNetworkSegment``
    (the signal lines that the schema also allows end on signal nodes by design). Also reports a
    node that the segment's source or target item does not own (``HAS_NODE``). A family whose nodes
    carry no ``Type`` (DEXPI 2.0 has piping nodes only, so the version profile says so) is checked
    for the ownership only.
    """
    graph = ctx.kg.graph
    if graph is None:
        return
    node_types = version_profile(ctx.dexpi_version).connection_node_types
    for node_type, item_type in (
        ("HAS_SOURCE_NODE", "HAS_SOURCE_ITEM"),
        ("HAS_TARGET_NODE", "HAS_TARGET_ITEM"),
    ):
        for edge in _edges_by_type(graph).get(node_type, ()):
            segment = edge.source
            if graph.label(segment) != "PipingNetworkSegment":
                continue
            properties = graph.properties(edge.target)
            node_kind = properties.get("nodeType")
            if node_types and node_kind != "process":
                shown = f"'{node_kind}'" if node_kind is not None else "no Type"
                yield Violation(
                    message=(
                        f"The node addressed by {node_type} has {shown}; a piping connection "
                        "attaches to a node of Type 'process'."
                    ),
                    location=Location(iri=edge.iri),
                    evidence={
                        "relationship": node_type,
                        "nodeIri": edge.target,
                        **({"nodeType": str(node_kind)} if node_kind is not None else {}),
                    },
                )
            for item_edge in graph.out_edges(segment, item_type):
                owned = any(
                    e.target == edge.target for e in graph.out_edges(item_edge.target, "HAS_NODE")
                )
                if not owned:
                    yield Violation(
                        message=(
                            f"The node addressed by {node_type} is not a node (HAS_NODE) of the "
                            f"item addressed by {item_type}."
                        ),
                        location=Location(iri=edge.iri),
                        evidence={
                            "relationship": node_type,
                            "nodeIri": edge.target,
                            "itemIri": item_edge.target,
                        },
                    )


# ------------------------------------------------------------------------------ DEXPI-CONF-028


def _endpoint_classes(
    ctx: RuleContext, cache: dict[tuple[str, object], frozenset[str]], iri: str
) -> frozenset[str]:
    """The classes an endpoint counts as.

    The endpoint's DEXPI class together with its ancestors in the class tables, and its schema label
    together with the label's ancestors. The table of the file's version is tried first and the
    table of the other DEXPI version second, so that a class of the neighbouring version (for
    example ``Mount``, which exists from 1.4) is still understood in a file of the other version, as
    DEXPI-CONF-017 and -020 accept (user decision of 2026-10-10). A family without tables of its
    own (DEXPI 2.0) reads the tables its version profile names, a class the tables lack under the
    class it specialises (``dexpi_kg.spec.profiles``). The label is needed because the
    schema lists name schema classes that the class tables lack (``ActuatingSystemComponent``,
    ``PipingNode``). The answer depends only on the pair (label, DEXPI class), so it is remembered
    in ``cache`` for the run of the rule.
    """
    graph = ctx.kg.graph
    assert graph is not None
    label = graph.label(iri)
    dexpi_class = graph.properties(iri).get("dexpiClass")
    key = (label, dexpi_class)
    classes = cache.get(key)
    if classes is None:
        found = {label, *ctx.kg.schema.ancestors(label)}
        if isinstance(dexpi_class, str):
            profile = version_profile(ctx.dexpi_version)
            table_class = profile.table_class_name(dexpi_class)
            for version in profile.class_tables:
                table = class_tables(version).classes.get(table_class)
                if table is not None:
                    found.update((dexpi_class, table_class, *table.get("ancestors", ())))
                    break
        classes = frozenset(found)
        cache[key] = classes
    return classes


def _table_classes_of(relationship: RelationshipDef) -> tuple[frozenset[str], frozenset[str]]:
    """The classes the DEXPI class tables allow at the two ends of a reference relationship.

    For every reference attribute that the relationship implements (``dexpi.attributes``, written
    ``OwnerClass.AttributeName``): the owner class for the domain and the attribute's type for the
    range, from the tables of both versions. An endpoint that is a subclass of the type (for
    example ``Mount`` of ``SensingLocation``, 1.4 only; ``ActuatingElectricalFunction`` of
    ``SignalConveyingFunctionTarget``) then counts as allowed even if the schema list names a
    schema class only. The schema list stays the stricter statement for
    labels the tables do not know.
    """
    owners: set[str] = set()
    types: set[str] = set()
    attributes = relationship.dexpi.attributes if relationship.dexpi is not None else ()
    for attribute in attributes:
        owner, _, name = attribute.partition(".")
        owners.add(owner)
        for version in TABLE_VERSIONS:
            entry = class_tables(version).classes.get(owner, {}).get("attributes", {}).get(name)
            if entry is not None and isinstance(entry.get("type"), str):
                types.add(entry["type"])
    return frozenset(owners), frozenset(types)


#: The connection-end relationships, which a signal line's drawn ``<Connection>`` also gives. The
#: specification defines ``FromID`` and ``ToID`` for a piping network segment only (spec13 8.54.26,
#: p. 854, and 8.54.28, p. 856), so the class at either end of a signal line's connection is not
#: judged (user decision of 2026-10-13).
_CONNECTION_ENDS = ("HAS_SOURCE_ITEM", "HAS_TARGET_ITEM")

#: The schema label of the owner of a signal line's ``<Connection>``.
_SIGNAL_LINE_OWNER = "SignalConveyingFunction"

#: The logical-end relationships of a signal line with the reference attribute of
#: ``SignalConveyingFunction`` that they implement: ``Source`` (spec13 9.26.6, p. 1001; spec14
#: 9.27.6) and ``Target`` (spec13 9.26.7, p. 1002; spec14 9.27.7).
_LOGICAL_END_ATTRIBUTE = {"HAS_LOGICAL_START": "Source", "HAS_LOGICAL_END": "Target"}


@functools.cache
def _logical_end_classes_of(relationship: str, version: str) -> tuple[str, ...]:
    """The type of ``SignalConveyingFunction.Source`` or ``.Target`` in one DEXPI version, with its
    direct subclasses (spec13 9.27, p. 1003, and 9.28, p. 1004; spec14 9.28 and 9.29)."""
    tables = class_tables(version)
    end_type = tables.classes["SignalConveyingFunction"]["attributes"][
        _LOGICAL_END_ATTRIBUTE[relationship]
    ]["type"]
    return tuple(sorted({end_type, *tables.classes[end_type].get("subclasses", ())}))


def logical_end_classes(
    relationship: str, dexpi_version: str | None
) -> tuple[tuple[str, ...], frozenset[str]]:
    """The classes allowed at the logical start (``HAS_LOGICAL_START``) or end of a signal line.

    Read from the class tables, not from the schema list: the schema names the label
    ``SignalOffPageConnector`` for both kinds, but only the flow-in kind is a
    ``SignalConveyingFunctionSource`` and only the flow-out kind a
    ``SignalConveyingFunctionTarget``.
    The first part is the list of the file's version (both versions when it is unknown), shown in
    messages; the second is what is accepted, the lists of both versions, as for the other lists of
    DEXPI-CONF-028 (user decision of 2026-10-10). An endpoint matches through its DEXPI class and
    that class's class-table ancestors.
    """
    shown: set[str] = set()
    # The file's own tables, or the closest ones for a family without tables (2.0).
    listed = TABLE_VERSIONS if dexpi_version is None else table_versions(dexpi_version)[:1]
    for version in listed:
        shown.update(_logical_end_classes_of(relationship, version))
    accepted = frozenset(
        name
        for version in TABLE_VERSIONS
        for name in _logical_end_classes_of(relationship, version)
    )
    return tuple(sorted(shown)), accepted


@register("DEXPI-CONF-028")
def reference_class_allowed(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: the endpoints of an edge are of a class that the schema lists for its type.

    Reads ``domain_includes`` and ``range_includes`` of the relationship type; a type without
    either list is skipped. The classes of an endpoint are its ``dexpiClass`` with the ancestors of
    the class tables, and its schema label with that label's ancestors. A class is also allowed if
    the class tables allow it for a reference attribute that the relationship implements (the
    attribute's type or owner class, including subclasses), in either version.

    User decision of 2026-10-13: a ``HAS_SOURCE_ITEM`` or ``HAS_TARGET_ITEM`` edge of a
    signal line (a ``SignalConveyingFunction``) is not judged, because the specification defines a
    ``<Connection>`` for a piping network segment only; a segment's edges are checked as before.
    The targets of ``HAS_LOGICAL_START`` and ``HAS_LOGICAL_END``, a signal line's specified ends,
    are checked against the class tables (:func:`logical_end_classes`).
    """
    graph = ctx.kg.graph
    if graph is None:
        return
    schema = ctx.kg.schema
    cache: dict[tuple[str, object], frozenset[str]] = {}
    edges_of = _edges_by_type(graph)
    for relationship in schema.relationships:
        if not (relationship.domain_includes or relationship.range_includes):
            continue
        table_owners, table_types = _table_classes_of(relationship)
        if relationship.name in _LOGICAL_END_ATTRIBUTE:
            range_shown, range_accepted = logical_end_classes(relationship.name, ctx.dexpi_version)
        else:
            range_shown = relationship.range_includes
            range_accepted = frozenset(relationship.range_includes) | table_types
        for edge in edges_of.get(relationship.name, ()):
            if relationship.name in _CONNECTION_ENDS and schema.is_a(
                graph.label(edge.source), _SIGNAL_LINE_OWNER
            ):
                continue
            for end, iri, allowed, accepted in (
                (
                    "source",
                    edge.source,
                    relationship.domain_includes,
                    frozenset(relationship.domain_includes) | table_owners,
                ),
                ("target", edge.target, range_shown, range_accepted),
            ):
                if not allowed:
                    continue
                classes = _endpoint_classes(ctx, cache, iri)
                if classes.isdisjoint(accepted):
                    shown = graph.properties(iri).get("dexpiClass", graph.label(iri))
                    yield Violation(
                        message=(
                            f"The {end} of a {relationship.name} edge is of class {shown}, "
                            f"which is not one of: {', '.join(allowed)}."
                        ),
                        location=Location(iri=edge.iri),
                        evidence={
                            "relationship": relationship.name,
                            "endpoint": end,
                            "endpointIri": iri,
                            "class": str(shown),
                            "allowed": list(allowed),
                        },
                    )


# ------------------------------------------------------------------------------ DEXPI-CONF-029


@register("DEXPI-CONF-029")
def single_valued_reference(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: no node has more edges of a type than its ``max_out`` or ``max_in``."""
    graph = ctx.kg.graph
    if graph is None:
        return
    for relationship in ctx.kg.schema.relationships:
        bounds = relationship.cardinality
        if bounds.max_out is None and bounds.max_in is None:
            continue
        outgoing: dict[str, list[str]] = defaultdict(list)
        incoming: dict[str, list[str]] = defaultdict(list)
        for edge in _edges_by_type(graph).get(relationship.name, ()):
            outgoing[edge.source].append(edge.iri)
            incoming[edge.target].append(edge.iri)
        for direction, bound, found in (
            ("outgoing", bounds.max_out, outgoing),
            ("incoming", bounds.max_in, incoming),
        ):
            if bound is None:
                continue
            for iri in sorted(found):
                edges = found[iri]
                if len(edges) > bound:
                    yield Violation(
                        message=(
                            f"The node has {len(edges)} {direction} {relationship.name} edges; "
                            f"at most {bound} is allowed."
                        ),
                        location=Location(iri=iri),
                        evidence={
                            "relationship": relationship.name,
                            "direction": direction,
                            "count": len(edges),
                            "maximum": bound,
                            "edges": edges,
                        },
                    )
