"""Category A rules on the raw XML of a DEXPI XML file (DEXPI 2.0 and 2.0.1).

DEXPI XML writes every instance as a generic ``Object`` whose ``type`` names its class, with
``Data``, ``Components`` and ``References`` children named by ``property`` (specification 2.0.1,
section 2.1.2). The XML schema checks only this generic structure; which classes exist, which
properties a class has, their multiplicity and their types is the class model of the specification
(``Core.xml``, ``Plant.xml``). These rules judge a file against that class model, which the reader
gives with the parsed tree (``RawXmlAccess.class_model``): the 2.0.1 model with the classes and
class extensions of the extension models the file imports (decision record 0003, R-17 and the
amendment of 2026-12-22). They are the DEXPI XML counterparts of the Proteus rules
DEXPI-CONF-016 to -022, -024 and -034, which read the 1.x class tables and the Proteus XML:

- DEXPI-CONF-039: an ``Object`` names a concrete class of the model;
- DEXPI-CONF-040: a ``Data``, ``Components`` or ``References`` names a property of the class, of
  that kind;
- DEXPI-CONF-041: a property has as many values as its multiplicity allows;
- DEXPI-CONF-042: a ``Data`` value has a type that the property allows;
- DEXPI-CONF-043: an enumeration value is a literal of the property's enumeration;
- DEXPI-CONF-044: the unit of a physical quantity is a unit of the property's quantity;
- DEXPI-CONF-045: an identifier reference (``#id``) names an object of the file;
- DEXPI-CONF-046: a referenced or composed object has a class that the property allows;
- DEXPI-CONF-047: a piping network segment with items has a connection or an end (the heuristic
  counterpart of DEXPI-CONF-034).

What the class model does not know is never judged, so a gap of the analyser is not reported as a
fault of the file: objects of the ``Process`` model (out of scope, R-12), the classes of an
extension model that the reader could not read (it reports that with a ``parse`` finding), a
property whose type the model does not define, and what a class inherits from a model that only an
extension model imports (the reader does not follow those imports, R-17).

The catalogue applies these rules to the version ``2.0`` only, and the engine runs a raw-XML rule
of no Proteus version only on a DEXPI XML file. This module imports neither the readers nor an XML
library (``test_the_modules_of_non_conformance_rules_import_no_reader_or_xml_library``), so the
elements and the class model are typed as ``Any``; each rule walks the tree in linear time, and
the walk is shared by the rules of one file.
"""

from __future__ import annotations

import weakref
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from dexpi_kg.rules.base import EvidenceInput, Location, Violation
from dexpi_kg.rules.context import RawXmlAccess, RuleContext
from dexpi_kg.rules.registry import register

#: An XML element of the parsed tree, and the file's class model (types deliberately not imported).
XmlElement = Any
ClassModel = Any
Evidence = dict[str, EvidenceInput]

#: The models whose classes the class model holds (the Builtin model holds the primitive types).
KNOWN_MODELS = frozenset({"Core", "Plant", "Builtin"})
#: The model that is out of scope in this version (R-12): its objects are not judged.
OUT_OF_SCOPE_MODELS = frozenset({"Process"})
#: The value elements of a ``Data`` (specification 2.1.2, complex type Data) -> data type kind.
PRIMITIVE_KINDS: Mapping[str, str] = {
    "Boolean": "boolean",
    "DateTime": "dateTime",
    "Double": "double",
    "Integer": "integer",
    "String": "string",
    "Undefined": "undefined",
}
VALUE_TAGS = frozenset({*PRIMITIVE_KINDS, "DataReference", "AggregatedDataValue"})
#: The data type kinds whose values are written as ``DataReference`` (an enumeration literal, or a
#: literal of an enumeration below an abstract data type such as ``PressureUnit``).
REFERENCE_KINDS = frozenset({"enumeration", "abstract", "singleton"})
_KIND_NAMES: Mapping[str, str] = {
    "composition": "a composition property (written as Components)",
    "data": "a data property (written as Data)",
    "reference": "a reference property (written as References)",
}
_TAG_KINDS: Mapping[str, str] = {
    "Data": "data",
    "Components": "composition",
    "References": "reference",
}


def local_name(element: XmlElement) -> str:
    """The tag of an element without its namespace (``""`` for a comment)."""
    tag = element.tag
    if not isinstance(tag, str):
        return ""
    return tag.rsplit("}", 1)[-1]


def model_of(qualified: str) -> str:
    """``Plant/Piping.Pipe`` -> ``Plant``; a name without a model -> ``""``."""
    prefix, separator, _ = qualified.partition("/")
    return prefix if separator else ""


def short(qualified: str) -> str:
    """``Plant/Piping.GateValve`` -> ``GateValve`` (a message names a class or type so)."""
    return qualified.rsplit("/", 1)[-1].rsplit(".", 1)[-1]


def qualified(reference: str, prefixes: Mapping[str, str]) -> str:
    """``C/Equipment.Tank`` -> ``Core/Equipment.Tank`` when the file imports Core as ``C``: a class,
    data type or literal reference read with the file's own ``Import`` prefixes, as the reader
    reads it (decision record 0003, R-17b); a name without a mapped prefix is returned unchanged."""
    prefix, separator, rest = reference.partition("/")
    model = prefixes.get(prefix) if separator and prefix else None
    return reference if model is None or model == prefix else f"{model}/{rest}"


def _type_list(types: Sequence[str]) -> str:
    return " or ".join(short(t) for t in types) if types else "any type"


# ------------------------------------------------------------------------------ the shared walk


@dataclass(slots=True)
class _Object:
    """One ``Object`` of the file and how far the class model judges it."""

    element: XmlElement
    type_name: str
    #: The class model knows the class (the model of the type is not out of scope or unread).
    judged: bool


@dataclass(slots=True)
class _Index:
    """The objects of a file, its identifiers and its imports, built once per file."""

    model: ClassModel
    #: The file's ``Import`` prefixes -> the models they name (``RawXmlAccess.prefixes``).
    prefixes: Mapping[str, str] = field(default_factory=dict)
    objects: list[_Object] = field(default_factory=list)
    by_id: dict[str, XmlElement] = field(default_factory=dict)
    #: The models the file imports, by the name its prefix maps to (``Core`` for ``C``).
    imported: set[str] = field(default_factory=set)
    #: Models the file imports of which the class model holds no class: an extension import that
    #: the reader did not read (R-17), or a known model without classes in the table (MetaData).
    unread: set[str] = field(default_factory=set)
    #: Keyed by ``id()`` of the element; the ``_Object`` keeps the element (and so its id) alive.
    by_element: dict[int, _Object] = field(default_factory=dict)
    #: Sibling positions per parent, keyed by ``id()``. An lxml element is a proxy that may be
    #: freed and its id reused, so each entry keeps the parent and its children alive.
    paths: dict[int, tuple[XmlElement, list[XmlElement], dict[int, int]]] = field(
        default_factory=dict
    )

    def unjudged_model(self, qualified: str) -> bool:
        """Whether names of ``qualified``'s model are beyond the class model: the Process model
        (out of scope) or an extension import that the reader did not read."""
        model = model_of(qualified)
        return model in OUT_OF_SCOPE_MODELS or model in self.unread

    def object_of(self, element: XmlElement) -> _Object | None:
        return self.by_element.get(id(element))

    def qualify(self, reference: str) -> str:
        """``reference`` read with the file's own prefixes (:func:`qualified`)."""
        return qualified(reference, self.prefixes) if self.prefixes else reference


_INDEXES: weakref.WeakKeyDictionary[RawXmlAccess, _Index] = weakref.WeakKeyDictionary()


def _index(ctx: RuleContext) -> _Index | None:
    """The shared walk of the file, or ``None`` when the reader gave no class model (Proteus)."""
    raw = ctx.raw_xml
    found = _INDEXES.get(raw)
    if found is not None:
        return found
    model = raw.class_model
    if model is None:
        return None
    index = _Index(model=model, prefixes=dict(raw.prefixes))
    root = raw.xpath("/*")
    elements = list(root[0].iter()) if root else []
    known_prefixes = {model_of(name) for name in model.classes}
    for element in elements:
        name = local_name(element)
        if name == "Import" and element.getparent() is not None and element.get("prefix"):
            prefix = str(element.get("prefix"))
            # a prefix whose source is a known model (C for .../Core.xml) is read as that model
            imported = index.prefixes.get(prefix, prefix)
            index.imported.add(imported)
            if imported not in KNOWN_MODELS and imported not in known_prefixes:
                index.unread.add(imported)
    for element in elements:
        if local_name(element) != "Object":
            continue
        type_name = index.qualify(element.get("type") or "")
        item = _Object(element, type_name, bool(type_name) and not index.unjudged_model(type_name))
        index.objects.append(item)
        index.by_element[id(element)] = item
        element_id = element.get("id")
        if element_id and element_id not in index.by_id:
            index.by_id[element_id] = element
    _INDEXES[raw] = index
    return index


def _xpath(index: _Index, element: XmlElement) -> str:
    """The canonical XPath (a position on every step, record 0007), sibling positions kept."""
    steps: list[str] = []
    node = element
    while node is not None and isinstance(node.tag, str):
        parent = node.getparent()
        if parent is None:
            position = 1
        else:
            entry = index.paths.get(id(parent))
            if entry is None:
                counts: dict[str, int] = {}
                siblings = [child for child in parent if isinstance(child.tag, str)]
                positions: dict[int, int] = {}
                for sibling in siblings:
                    counts[sibling.tag] = counts.get(sibling.tag, 0) + 1
                    positions[id(sibling)] = counts[sibling.tag]
                entry = (parent, siblings, positions)
                index.paths[id(parent)] = entry
            position = entry[2][id(node)]
        steps.append(f"{local_name(node)}[{position}]")
        node = parent
    return "/" + "/".join(reversed(steps))


def _owner_id(element: XmlElement) -> str | None:
    """The ``id`` of the element if it is an object, else of the nearest object around it."""
    node = element
    while node is not None and isinstance(node.tag, str):
        if local_name(node) == "Object" and node.get("id"):
            return str(node.get("id"))
        node = node.getparent()
    return None


def _location(ctx: RuleContext, index: _Index, element: XmlElement) -> Location:
    return Location(
        line=ctx.raw_xml.line_of(element),
        xpath=_xpath(index, element),
        element_id=_owner_id(element),
    )


def _describe(element: XmlElement) -> str:
    """How a message names an object: ``'Tank1' (Tank)`` or ``a Tank``."""
    type_name = element.get("type") or "Object"
    element_id = element.get("id")
    if element_id:
        return f"'{element_id}' ({short(type_name)})"
    return f"an object of type {short(type_name)}"


def _children(element: XmlElement) -> Iterator[XmlElement]:
    return (child for child in element if isinstance(child.tag, str))


# ------------------------------------------------------------------------------ properties


@dataclass(frozen=True, slots=True)
class _Lookup:
    """A property as the class model knows it, or why it is not judged."""

    prop: Any = None
    #: The property is beyond the class model (of an extension that was not read, or perhaps
    #: inherited from a supertype that was not read); not judged.
    skipped: bool = False


def _class_property(index: _Index, type_name: str, written: str) -> _Lookup:
    """The property ``written`` of class ``type_name``: a plain name is a property of the class
    or a supertype; a qualified name (``P13/AngleValve_P13.part1``) a class extension property."""
    model = index.model
    if model_of(written):
        written = index.qualify(written)
        if index.unjudged_model(written):
            return _Lookup(skipped=True)
        prop = model.extension_property(type_name, written)
    else:
        prop = model.properties(type_name).get(written)
    # a class with an unread supertype may inherit the property from it
    return _Lookup(prop=prop, skipped=prop is None and not model.is_complete(type_name))


def _object_properties(
    index: _Index, item: _Object
) -> Iterator[tuple[XmlElement, str, str, _Lookup]]:
    """Each ``Data``, ``Components`` and ``References`` child of a judged object of a known class:
    the element, its kind, the property name as written and the lookup."""
    if not item.judged or not index.model.has_class(item.type_name):
        return
    for child in _children(item.element):
        kind = _TAG_KINDS.get(local_name(child))
        if kind is None:
            continue
        written = child.get("property") or ""
        yield child, kind, written, _class_property(index, item.type_name, written)


# ------------------------------------------------------------------------------ DEXPI-CONF-039


@register("DEXPI-CONF-039")
def object_class_is_concrete(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``raw-xml`` (DEXPI XML): an ``Object`` whose type is no class, or an abstract one."""
    index = _index(ctx)
    if index is None:
        return
    model = index.model
    for item in index.objects:
        if not item.judged:
            continue
        type_name = item.type_name
        evidence: Evidence = {"type": type_name}
        if not model.has_class(type_name):
            prefix = model_of(type_name)
            if prefix and prefix not in index.imported:
                detail = f"its model prefix '{prefix}' is not imported by the file"
            elif type_name in model.datatypes:
                detail = "it is a data type, not a class"
            else:
                detail = "the model it names has no class of that name"
            evidence["reason"] = "unknownClass"
            yield Violation(
                message=(
                    f"The Object type '{type_name}' is not a class of the DEXPI 2.0.1 class "
                    f"model or of an imported extension model: {detail}."
                ),
                location=_location(ctx, index, item.element),
                evidence=evidence,
            )
        elif model.is_abstract(type_name):
            evidence["reason"] = "abstractClass"
            yield Violation(
                message=(
                    f"The Object type '{type_name}' is an abstract class, which has no instances; "
                    "an object names one of its concrete subclasses."
                ),
                location=_location(ctx, index, item.element),
                evidence=evidence,
            )


# ------------------------------------------------------------------------------ DEXPI-CONF-040


@register("DEXPI-CONF-040")
def property_defined_for_class(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``raw-xml`` (DEXPI XML): a property the class does not have, or of another kind.

    The children of an ``Object`` are checked against its class (with the inherited properties and
    the class extensions of imported extension models); the ``Data`` of an aggregated value against
    the aggregated data type.
    """
    index = _index(ctx)
    if index is None:
        return
    for item in index.objects:
        for child, kind, written, lookup in _object_properties(index, item):
            if lookup.skipped:
                continue
            problem = _property_problem(lookup.prop, kind, written, short(item.type_name))
            if problem is not None:
                message, evidence = problem
                evidence["class"] = item.type_name
                yield Violation(
                    message=f"{_describe(item.element)}: {message}",
                    location=_location(ctx, index, child),
                    evidence=evidence,
                )
    for data, aggregate in _aggregated_data(index):
        written = data.get("property") or ""
        prop = index.model.datatype_properties(aggregate).get(written)
        problem = _property_problem(prop, "data", written, short(aggregate))
        if problem is not None:
            message, evidence = problem
            evidence["dataType"] = aggregate
            yield Violation(
                message=f"An aggregated value of type {short(aggregate)}: {message}",
                location=_location(ctx, index, data),
                evidence=evidence,
            )


def _property_problem(
    prop: Any, kind: str, written: str, owner: str
) -> tuple[str, Evidence] | None:
    tag = {"data": "Data", "composition": "Components", "reference": "References"}[kind]
    if prop is None:
        return (
            f"{tag} names the property '{written}', which {owner} does not have.",
            {"property": written, "element": tag, "reason": "unknownProperty"},
        )
    if prop.kind != kind:
        return (
            f"{tag} names the property '{written}', which {owner} declares as "
            f"{_KIND_NAMES.get(prop.kind, prop.kind)}.",
            {"property": written, "element": tag, "reason": "wrongKind", "declaredKind": prop.kind},
        )
    return None


def _aggregated_data(index: _Index) -> Iterator[tuple[XmlElement, str]]:
    """Every ``Data`` inside an ``AggregatedDataValue`` of a judged object, with the known
    aggregated data type of the value."""
    for item in index.objects:
        if not item.judged:
            continue
        for child in _children(item.element):
            if local_name(child) == "Data":
                yield from _nested_data(index, child)


def _nested_data(index: _Index, data: XmlElement) -> Iterator[tuple[XmlElement, str]]:
    for value in _children(data):
        if local_name(value) != "AggregatedDataValue":
            continue
        aggregate = index.qualify(value.get("type") or "")
        if index.model.datatype_kind(aggregate) != "aggregated":
            continue
        for inner in _children(value):
            if local_name(inner) == "Data":
                yield inner, aggregate
                yield from _nested_data(index, inner)


# ------------------------------------------------------------------------------ DEXPI-CONF-041


@register("DEXPI-CONF-041")
def property_multiplicity(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``raw-xml`` (DEXPI XML): a property with fewer or more values than it allows.

    The number of values is the number of value elements of the property's ``Data`` elements, of
    the objects in its ``Components`` and of the identifiers in its ``References``, summed when
    the property is written more than once. ``Undefined`` is a value (the null value of a type
    that admits it). An aggregated value is checked against the properties of its data type.
    """
    index = _index(ctx)
    if index is None:
        return
    model = index.model
    for item in index.objects:
        if not item.judged or not model.has_class(item.type_name):
            continue
        counts: dict[str, int] = {}
        first: dict[str, XmlElement] = {}
        for child, kind, written, lookup in _object_properties(index, item):
            if lookup.prop is None or lookup.prop.kind != kind:
                continue
            counts[written] = counts.get(written, 0) + _value_count(child, kind)
            first.setdefault(written, child)
        declared = dict(model.properties(item.type_name))
        declared.update(
            {
                name: model.extension_property(item.type_name, name)
                for name in first
                if model_of(name)
            }
        )
        yield from _multiplicity(
            ctx, index, item.element, short(item.type_name), declared, counts, first
        )
    for item in index.objects:
        if not item.judged:
            continue
        for child in _children(item.element):
            if local_name(child) != "Data":
                continue
            for value in _aggregated_values(index, child):
                aggregate = index.qualify(value.get("type") or "")
                counts = {}
                first = {}
                for inner in _children(value):
                    if local_name(inner) == "Data":
                        written = inner.get("property") or ""
                        counts[written] = counts.get(written, 0) + _value_count(inner, "data")
                        first.setdefault(written, inner)
                yield from _multiplicity(
                    ctx,
                    index,
                    value,
                    f"aggregated value of type {short(aggregate)}",
                    model.datatype_properties(aggregate),
                    counts,
                    first,
                )


def _aggregated_values(index: _Index, data: XmlElement) -> Iterator[XmlElement]:
    """The aggregated values of known type in a ``Data``, nested ones included."""
    for value in _children(data):
        if local_name(value) != "AggregatedDataValue":
            continue
        if index.model.datatype_kind(index.qualify(value.get("type") or "")) != "aggregated":
            continue
        yield value
        for inner in _children(value):
            if local_name(inner) == "Data":
                yield from _aggregated_values(index, inner)


def _value_count(element: XmlElement, kind: str) -> int:
    if kind == "reference":
        return len((element.get("objects") or "").split())
    if kind == "composition":
        return sum(
            1 for child in _children(element) if local_name(child) in ("Object", "ObjectReference")
        )
    return sum(1 for child in _children(element) if local_name(child) in VALUE_TAGS)


def _multiplicity(
    ctx: RuleContext,
    index: _Index,
    owner: XmlElement,
    owner_name: str,
    declared: Mapping[str, Any],
    counts: Mapping[str, int],
    first: Mapping[str, XmlElement],
) -> Iterator[Violation]:
    for name in sorted(declared):
        prop = declared[name]
        if prop is None:
            continue
        count = counts.get(name, 0)
        upper = prop.upper
        if count >= prop.lower and (upper is None or count <= upper):
            continue
        bounds = f"{prop.lower}..{'*' if upper is None else upper}"
        evidence: Evidence = {
            "property": name,
            "count": count,
            "lower": prop.lower,
            "multiplicity": bounds,
        }
        if upper is not None:
            evidence["upper"] = upper
        where = owner if count == 0 else first[name]
        subject = _describe(owner) if local_name(owner) == "Object" else f"An {owner_name}"
        if count == 0:
            message = (
                f"{subject} has no value for '{name}', which {short(owner_name)} requires "
                f"(multiplicity {bounds})."
            )
            evidence["reason"] = "missing"
        elif count < prop.lower:
            message = f"{subject} has {count} value(s) for '{name}'; the multiplicity is {bounds}."
            evidence["reason"] = "tooFew"
        else:
            message = f"{subject} has {count} values for '{name}'; the multiplicity is {bounds}."
            evidence["reason"] = "tooMany"
        yield Violation(message=message, location=_location(ctx, index, where), evidence=evidence)


# ------------------------------------------------------------------------------ data values


@dataclass(frozen=True, slots=True)
class _Value:
    """One value element of a ``Data``, with the types its property admits."""

    owner: XmlElement
    data: XmlElement
    value: XmlElement
    property_name: str
    #: The declared types of the property (union members), parameters resolved.
    types: tuple[str, ...]
    #: Whether the types are those of a type parameter (the unit type of a physical quantity).
    from_parameter: bool


def _values(index: _Index) -> Iterator[_Value]:
    """Every value of a ``Data`` of a known data property of a judged object, nested values of
    aggregated data types included; values whose admitted types the model does not define are
    left out."""
    for item in index.objects:
        for child, kind, written, lookup in _object_properties(index, item):
            prop = lookup.prop
            if kind != "data" or prop is None or prop.kind != "data":
                continue
            bindings = dict(prop.bindings)
            yield from _data_values(index, item.element, child, written, prop.types, bindings, {})


def _data_values(
    index: _Index,
    owner: XmlElement,
    data: XmlElement,
    written: str,
    types: Sequence[str],
    bindings: Mapping[str, Sequence[str]],
    parameters: Mapping[str, Sequence[str]],
) -> Iterator[_Value]:
    model = index.model
    resolved: list[str] = []
    from_parameter = False
    for name in types:
        if name in bindings:
            resolved.extend(bindings[name])
            from_parameter = True
        elif name in parameters:
            resolved.extend(parameters[name])
            from_parameter = True
        else:
            resolved.append(name)
    if not resolved or any(model.datatype_kind(name) is None for name in resolved):
        return  # a type that the class model does not define (for example of an extension)
    for value in _children(data):
        tag = local_name(value)
        if tag not in VALUE_TAGS:
            continue
        yield _Value(owner, data, value, written, tuple(resolved), from_parameter)
        if tag != "AggregatedDataValue":
            continue
        aggregate = index.qualify(value.get("type") or "")
        if model.datatype_kind(aggregate) != "aggregated":
            continue
        inner_properties = model.datatype_properties(aggregate)
        inner_parameters = dict(model.datatype_parameters(aggregate))
        for inner in _children(value):
            if local_name(inner) != "Data":
                continue
            inner_name = inner.get("property") or ""
            prop = inner_properties.get(inner_name)
            if prop is None:
                continue
            yield from _data_values(
                index, owner, inner, inner_name, prop.types, bindings, inner_parameters
            )


def _literal(model: ClassModel, reference: str) -> tuple[str, str] | None:
    """``Core/PhysicalQuantities.LengthUnit.Metre`` -> (enumeration, literal) when the
    enumeration exists in the model; ``None`` otherwise."""
    enumeration, separator, literal = reference.rpartition(".")
    if not separator or enumeration not in model.enumerations:
        return None
    return enumeration, literal


def _fits(index: _Index, value: XmlElement, types: Sequence[str]) -> bool:
    """Whether the value element is of a kind that one of the admitted types takes."""
    model = index.model
    tag = local_name(value)
    kinds = {name: model.datatype_kind(name) for name in types}
    if tag in PRIMITIVE_KINDS:
        return PRIMITIVE_KINDS[tag] in kinds.values()
    if tag == "DataReference":
        return any(kind in REFERENCE_KINDS for kind in kinds.values())
    aggregate = index.qualify(value.get("type") or "")
    return any(
        kind in ("aggregated", "abstract") and model.datatype_is_a(aggregate, name)
        for name, kind in kinds.items()
    )


def _value_kind(value: XmlElement) -> str:
    tag = local_name(value)
    if tag == "AggregatedDataValue":
        return f"an aggregated value of type {short(value.get('type') or '?')}"
    if tag == "DataReference":
        return f"the data reference '{value.get('data') or ''}'"
    if tag == "Undefined":
        return "the null value Undefined"
    article = "an" if tag[:1] in "AEIOU" else "a"
    return f"{article} {tag} value"


# ------------------------------------------------------------------------------ DEXPI-CONF-042


@register("DEXPI-CONF-042")
def data_value_type(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``raw-xml`` (DEXPI XML): a ``Data`` value of a kind that the property's type does not
    take, for example a ``String`` where a ``PhysicalQuantity`` is required, or ``Undefined`` for a
    property that does not admit the null value."""
    index = _index(ctx)
    if index is None:
        return
    for item in _values(index):
        value = item.value
        if _fits(index, value, item.types):
            continue
        tag = local_name(value)
        evidence: Evidence = {
            "property": item.property_name,
            "valueElement": tag,
            "admittedTypes": list(item.types),
        }
        if tag == "AggregatedDataValue":
            evidence["valueType"] = index.qualify(value.get("type") or "")
        yield Violation(
            message=(
                f"{_describe(item.owner)}: the Data '{item.property_name}' holds "
                f"{_value_kind(value)}; the property's type is {_type_list(item.types)}."
            ),
            location=_location(ctx, index, value),
            evidence=evidence,
        )


# ------------------------------------------------------------------------------ DEXPI-CONF-043


@register("DEXPI-CONF-043")
def enumeration_literal_valid(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``raw-xml`` (DEXPI XML): a ``DataReference`` of an enumeration-typed property that
    names no literal of the property's enumeration. Units are DEXPI-CONF-044."""
    index = _index(ctx)
    if index is None:
        return
    model = index.model
    for item in _values(index):
        if item.from_parameter or local_name(item.value) != "DataReference":
            continue
        enumerations = [t for t in item.types if model.datatype_kind(t) in REFERENCE_KINDS]
        if not enumerations:
            continue  # the value is of the wrong kind: DEXPI-CONF-042
        problem = _literal_problem(index, index.qualify(item.value.get("data") or ""), enumerations)
        if problem is None:
            continue
        detail, evidence = problem
        evidence["property"] = item.property_name
        yield Violation(
            message=(
                f"{_describe(item.owner)}: the Data '{item.property_name}' refers to "
                f"'{item.value.get('data') or ''}', {detail} {_type_list(enumerations)}."
            ),
            location=_location(ctx, index, item.value),
            evidence=evidence,
        )


def _literal_problem(
    index: _Index, reference: str, admitted: Sequence[str]
) -> tuple[str, Evidence] | None:
    """Why ``reference`` is not a literal of an admitted enumeration, or ``None`` when it is (or
    when it lies beyond the class model)."""
    model = index.model
    if index.unjudged_model(reference):
        return None
    evidence: Evidence = {"value": reference, "admittedTypes": list(admitted)}
    found = _literal(model, reference)
    if found is None:
        evidence["reason"] = "unknownEnumeration"
        return (
            "which names no enumeration of the class model; the property takes a literal of",
            evidence,
        )
    enumeration, literal = found
    if literal not in model.enumerations[enumeration]:
        evidence["reason"] = "unknownLiteral"
        evidence["enumeration"] = enumeration
        return (
            f"but {short(enumeration)} has no literal '{literal}'; the property takes a literal of",
            evidence,
        )
    if not any(model.datatype_is_a(enumeration, name) for name in admitted):
        evidence["reason"] = "otherEnumeration"
        evidence["enumeration"] = enumeration
        return (
            f"a literal of {short(enumeration)}; the property takes a literal of",
            evidence,
        )
    return None


# ------------------------------------------------------------------------------ DEXPI-CONF-044


@register("DEXPI-CONF-044")
def physical_quantity_unit_valid(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``raw-xml`` (DEXPI XML): the ``Unit`` of a physical quantity that is not a unit of
    the quantity the property binds (``CylinderLength`` takes a ``LengthUnit``)."""
    index = _index(ctx)
    if index is None:
        return
    for item in _values(index):
        if not item.from_parameter or local_name(item.value) != "DataReference":
            continue
        problem = _literal_problem(index, index.qualify(item.value.get("data") or ""), item.types)
        if problem is None:
            continue
        detail, evidence = problem
        evidence["property"] = item.property_name
        quantity = _quantity_property(item)
        if quantity:
            evidence["quantityProperty"] = quantity
        named = f"the Data '{quantity}'" if quantity else "a physical quantity"
        yield Violation(
            message=(
                f"{_describe(item.owner)}: the unit of {named} is "
                f"'{item.value.get('data') or ''}', {detail.replace('literal', 'unit')} "
                f"{_type_list(item.types)}."
            ),
            location=_location(ctx, index, item.value),
            evidence=evidence,
        )


def _quantity_property(item: _Value) -> str:
    """The property of the object whose physical quantity holds this unit."""
    node = item.data
    name = ""
    while node is not None and node is not item.owner:
        if local_name(node) == "Data":
            name = node.get("property") or name
        node = node.getparent()
    return name


# ------------------------------------------------------------------------------ references


def _reference_tokens(index: _Index) -> Iterator[tuple[XmlElement, str, str]]:
    """Every reference token held by an object of the file: the element, the property and the
    token, for each token of a ``References@objects`` and the ``object`` of an
    ``ObjectReference`` in a ``Components``. Tokens in the name form are yielded too; the caller
    judges only the identifier form (``#id``). ``DataReference@data`` names a literal, not an
    object, and is not read here."""
    for item in index.objects:
        for child in _children(item.element):
            tag = local_name(child)
            if tag == "References":
                for token in (child.get("objects") or "").split():
                    yield child, child.get("property") or "", token
            elif tag == "Components":
                for part in _children(child):
                    if local_name(part) == "ObjectReference":
                        yield part, child.get("property") or "", part.get("object") or ""


# ------------------------------------------------------------------------------ DEXPI-CONF-045


@register("DEXPI-CONF-045")
def identifier_reference_resolves(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``raw-xml`` (DEXPI XML): a ``#id`` reference that names no object of the file.

    An IDREF is a reference to an ``id`` in the same file (specification 2.1.2), so it can only
    name an object of that file; the imported models hold classes, not objects. A reference in the
    name form (``Prefix/Name``) is not an IDREF and is not judged here (DEXPI-CONF-030 reports the
    ones the reader met).

    One finding per element and dangling token: the same token written again in one
    ``References`` is counted (evidence ``count``), not reported again. At most ``max_findings``
    findings per file; one more finding then counts the dangling references left out
    (evidence ``findingsOmitted``, ``omittedCount``, ``maxFindings``), as DEXPI-CONF-001 counts
    the schema violations past its limit.
    """
    index = _index(ctx)
    if index is None:
        return
    limit = int(str(ctx.params["max_findings"]))
    reported = 0
    omitted = 0
    for element, prop, counts in _dangling_tokens(index):
        for token, count in counts.items():
            if reported >= limit:
                omitted += 1
                continue
            reported += 1
            holder = element.getparent()
            if local_name(element) == "ObjectReference" and holder is not None:
                holder = holder.getparent()
            written = (
                f"References '{prop}'"
                if local_name(element) == "References"
                else f"an ObjectReference in Components '{prop}'"
            )
            times = f" ({count} times)" if count > 1 else ""
            yield Violation(
                message=(
                    f"{_describe(holder)}: {written} refers to '{token}'{times}, but no object of "
                    f"the file has the id '{token[1:]}'."
                ),
                location=_location(ctx, index, element),
                evidence={
                    "property": prop,
                    "value": token,
                    "element": local_name(element),
                    "count": count,
                },
            )
    if omitted:
        yield Violation(
            message=(
                f"{omitted} further dangling identifier references were left out of this report: "
                f"the limit max_findings ({limit}) was reached."
            ),
            evidence={"findingsOmitted": True, "omittedCount": omitted, "maxFindings": limit},
        )


def _dangling_tokens(index: _Index) -> Iterator[tuple[XmlElement, str, dict[str, int]]]:
    """Per element of :func:`_reference_tokens`: its property and its dangling ``#id`` tokens,
    each once in the order first written, with the number of times it is written."""
    current: XmlElement | None = None
    current_prop = ""
    counts: dict[str, int] = {}
    for element, prop, token in _reference_tokens(index):
        if element is not current:
            if current is not None and counts:
                yield current, current_prop, counts
            current, current_prop, counts = element, prop, {}
        if token.startswith("#") and token[1:] not in index.by_id:
            counts[token] = counts.get(token, 0) + 1
    if current is not None and counts:
        yield current, current_prop, counts


# ------------------------------------------------------------------------------ DEXPI-CONF-046


@register("DEXPI-CONF-046")
def referenced_class_allowed(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``raw-xml`` (DEXPI XML): a referenced or composed object whose class is not the type
    of the property, nor a subclass of it.

    For ``References`` and ``ObjectReference``, the object the identifier names; for
    ``Components``, each object inside. An object of a class that the class model does not know
    (DEXPI-CONF-039), of a class with a supertype that was not read, or of the Process model or an
    unread extension, is not judged, and neither is a property whose types the model does not
    define.
    """
    index = _index(ctx)
    if index is None:
        return
    model = index.model
    for item in index.objects:
        for child, kind, written, lookup in _object_properties(index, item):
            prop = lookup.prop
            if kind == "data" or prop is None or prop.kind != kind or not prop.types:
                continue
            if not all(model.has_class(t) for t in prop.types):
                continue
            for element, target in _targets(index, child, kind):
                target_item = index.object_of(target)
                if target_item is None or not target_item.judged:
                    continue
                target_type = target_item.type_name
                if not model.has_class(target_type):
                    continue
                if any(model.is_a(target_type, t) for t in prop.types):
                    continue
                if not model.is_complete(target_type):
                    continue  # it may be one of the types through a supertype that was not read
                how = "refers to" if kind == "reference" or element is not target else "holds"
                yield Violation(
                    message=(
                        f"{_describe(item.element)}: {local_name(child)} '{written}' {how} "
                        f"{_describe(target)}, which is not a {_type_list(prop.types)}."
                    ),
                    location=_location(ctx, index, element),
                    evidence={
                        "property": written,
                        "class": item.type_name,
                        "targetClass": target_type,
                        "admittedTypes": list(prop.types),
                        **({"value": f"#{target.get('id')}"} if element is not target else {}),
                    },
                )


def _targets(
    index: _Index, element: XmlElement, kind: str
) -> Iterator[tuple[XmlElement, XmlElement]]:
    """The objects a property element names: (the element to report, the object)."""
    if kind == "reference":
        for token in (element.get("objects") or "").split():
            target = index.by_id.get(token[1:]) if token.startswith("#") else None
            if target is not None:
                yield element, target
        return
    for part in _children(element):
        tag = local_name(part)
        if tag == "Object":
            yield part, part
        elif tag == "ObjectReference":
            token = part.get("object") or ""
            target = index.by_id.get(token[1:]) if token.startswith("#") else None
            if target is not None:
                yield part, target


# ------------------------------------------------------------------------------ DEXPI-CONF-047

#: The class of a piping network segment, and its properties that place its items in the piping.
PIPING_NETWORK_SEGMENT = "Plant/Piping.PipingNetworkSegment"
_SEGMENT_ENDS = ("SourceItem", "TargetItem")


def _property_children(element: XmlElement, tag: str, name: str) -> Iterator[XmlElement]:
    return (
        child
        for child in _children(element)
        if local_name(child) == tag and child.get("property") == name
    )


@register("DEXPI-CONF-047")
def segment_without_connection_and_ends(ctx: RuleContext) -> Iterator[Violation]:
    """A segment holds items but has no connection and no end (a catch-all container).

    The DEXPI XML counterpart of DEXPI-CONF-034: the pipes of a 2.0 segment are its
    ``Connections`` (``Pipe`` or ``DirectPipingConnection``, which take the place of the Proteus
    ``CenterLine``), and its ends are its ``SourceItem`` and ``TargetItem`` (the Proteus
    ``Connection@FromID`` and ``@ToID``). A segment with at least one item in ``Items``, no
    connection and no end does not say where its items sit in the piping. Heuristic, as its
    Proteus counterpart.
    """
    index = _index(ctx)
    if index is None:
        return
    for item in index.objects:
        if not item.judged or not index.model.is_a(item.type_name, PIPING_NETWORK_SEGMENT):
            continue
        segment = item.element
        items = [
            part
            for components in _property_children(segment, "Components", "Items")
            for part in _children(components)
            if local_name(part) == "Object"
        ]
        if not items:
            continue
        if any(
            local_name(part) in {"Object", "ObjectReference"}
            for components in _property_children(segment, "Components", "Connections")
            for part in _children(components)
        ):
            continue
        if any(
            (references.get("objects") or "").strip()
            for name in _SEGMENT_ENDS
            for references in _property_children(segment, "References", name)
        ):
            continue
        count = len(items)
        noun = "piping item" if count == 1 else "piping items"
        placed = "the item is" if count == 1 else "its items are"
        yield Violation(
            message=(
                f"The piping network segment {_describe(segment)} holds {count} {noun} but has no "
                "connection (Connections: no Pipe and no DirectPipingConnection) and no end "
                f"(SourceItem, TargetItem), so {placed} not placed in any pipe; the file does "
                f"not say where in the piping {'it sits' if count == 1 else 'they sit'}."
            ),
            location=_location(ctx, index, segment),
            evidence={
                "segment": segment.get("id") or "",
                "itemCount": count,
            },
        )
