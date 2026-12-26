"""DEXPI XML ``Data`` to generic-attribute records (FR-ING-009; decision record 0003, R-05, R-06).

A ``<Data property="P">`` holds one or more values: a scalar (``String``, ``Integer``,
``Double``, ``Boolean``, ``DateTime``), ``Undefined`` (the DEXPI null), a ``DataReference`` to an
enumeration literal, or an ``AggregatedDataValue`` (a physical quantity, a multi-language string
or another aggregated type). Each value becomes one :class:`GenericAttribute`, so that nothing is
lost; the typed model fields are filled from these records afterwards, as the Proteus reader
fills them from its generic attributes.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping

from lxml import etree

from dexpi_kg.model.entities import GenericAttribute
from dexpi_kg.readers.dexpi_xml.classes import ClassModel, Property
from dexpi_kg.readers.dexpi_xml.imports import qualify_type

#: Value element -> the ``format`` of the record (the XML Schema datatype of the element).
SCALAR_FORMATS = {
    "String": "string",
    "Integer": "integer",
    "Double": "double",
    "Boolean": "boolean",
    "DateTime": "dateTime",
}
PHYSICAL_QUANTITY = "Core/PhysicalQuantities.PhysicalQuantity"
MULTI_LANGUAGE_STRING = "Core/DataTypes.MultiLanguageString"
SINGLE_LANGUAGE_STRING = "Core/DataTypes.SingleLanguageString"
#: The ``set_name`` of a value of a property that the class model defines for the class (R-05).
DEXPI_SET = "DexpiAttributes"
_MAX_NESTING = 16


def children(element: etree._Element) -> list[etree._Element]:
    """The element children (comments and processing instructions left out)."""
    return [child for child in element if isinstance(child.tag, str)]


def literal_name(reference: str) -> str:
    """``Plant/Enumerations.X.Literal`` -> ``Literal``."""
    return reference.rsplit(".", 1)[-1]


def _sub_data(element: etree._Element, name: str) -> etree._Element | None:
    for child in children(element):
        if child.tag == "Data" and child.get("property") == name:
            return child
    return None


def _scalar(data: etree._Element | None) -> tuple[str | None, str | None]:
    """The first value of a nested ``Data`` as (text, data reference)."""
    if data is None:
        return None, None
    for value in children(data):
        if value.tag in SCALAR_FORMATS:
            return value.text or "", None
        if value.tag == "DataReference":
            return None, value.get("data")
        if value.tag == "Undefined":
            return None, None
    return None, None


def _qualified(reference: str | None, prefixes: Mapping[str, str]) -> str | None:
    """A class or literal reference with its prefix read as the model it names (R-17b)."""
    return None if reference is None else qualify_type(reference, prefixes)


def _make(base: dict[str, str | None], **values: str | None) -> GenericAttribute:
    """A record of ``base`` with ``values`` on top (a value in ``values`` wins)."""
    return GenericAttribute(**{**base, **values})


def generic_attributes(
    data: etree._Element,
    prop: Property | None,
    model: ClassModel,
    prefixes: Mapping[str, str] | None = None,
) -> list[GenericAttribute]:
    """The records of one ``Data`` element; ``prop`` is the class model's property, if any.

    ``prefixes`` maps the file's Import prefixes to the model names (``Core``, ``Plant``), so
    that a ``DataReference`` or ``AggregatedDataValue`` written with another prefix is read as
    the standard one (R-17b)."""
    name = data.get("property")
    set_name = DEXPI_SET if prop is not None and prop.kind == "data" else None
    if prop is not None and prop.extension:
        # R-17: an extension property is named as declared, in the set of its extension
        name, set_name = prop.name, prop.declaring_class
    base = {
        "name": name,
        "set_name": set_name,
        "attribute_uri": prop.rdl_uri if prop is not None else None,
    }
    return list(_records(data, str(name or ""), base, model, 0, prefixes or {}))


def _records(
    data: etree._Element,
    name: str,
    base: dict[str, str | None],
    model: ClassModel,
    depth: int,
    prefixes: Mapping[str, str],
) -> Iterator[GenericAttribute]:
    for value in children(data):
        tag = value.tag
        if tag in SCALAR_FORMATS:
            yield _make(base, value=value.text or "", format=SCALAR_FORMATS[tag])
        elif tag == "Undefined":
            yield _make(base)
        elif tag == "DataReference":
            reference = _qualified(value.get("data") or "", prefixes) or ""
            enumeration = reference.rpartition(".")[0] or None
            yield _make(
                base,
                value=literal_name(reference) if reference else None,
                value_uri=model.literal_uri(reference),
                type_name=enumeration,
            )
        elif tag == "AggregatedDataValue":
            yield from _aggregated(value, name, base, model, depth, prefixes)


def _aggregated(
    value: etree._Element,
    name: str,
    base: dict[str, str | None],
    model: ClassModel,
    depth: int,
    prefixes: Mapping[str, str],
) -> Iterator[GenericAttribute]:
    kind = _qualified(value.get("type"), prefixes)
    if kind == PHYSICAL_QUANTITY:
        number, _ = _scalar(_sub_data(value, "Value"))
        _, unit = _scalar(_sub_data(value, "Unit"))
        unit = _qualified(unit, prefixes)
        yield _make(
            base,
            value=number,
            format="double" if number is not None else None,
            units=literal_name(unit) if unit else None,
            units_uri=model.literal_uri(unit) if unit else None,
            type_name=kind,
        )
        return
    if kind == MULTI_LANGUAGE_STRING:
        strings = _sub_data(value, "SingleLanguageStrings")
        for item in children(strings) if strings is not None else ():
            if item.tag == "AggregatedDataValue":
                yield from _aggregated(item, name, base, model, depth + 1, prefixes)
        return
    if kind == SINGLE_LANGUAGE_STRING:
        text, _ = _scalar(_sub_data(value, "Value"))
        language, _ = _scalar(_sub_data(value, "Language"))
        yield _make(base, value=text, format="string", language=language, type_name=kind)
        return
    if depth >= _MAX_NESTING:
        return
    # Any other aggregated type: one record per nested value, named ``Property.Member``.
    for member in children(value):
        if member.tag == "Data":
            member_name = f"{name}.{member.get('property')}"
            nested = {**base, "name": member_name, "type_name": kind}
            yield from _records(member, member_name, nested, model, depth + 1, prefixes)
