"""Neutral read access to the DEXPI class tables, for the rules.

The class, enumeration, unit and header tables of the two supported DEXPI versions are data files in
this package (``dexpi_1_3.yaml`` and ``dexpi_1_4.yaml``). This module loads a table once and indexes
it for the conformance rules (decision record 0011). It imports neither the readers nor an XML
library, so that every rule module and the reader may use it. The reader builds its own index on
:func:`load_spec_data` (``readers.proteus.spec_tables``), so the files are parsed once per process.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping
from functools import cache
from importlib import resources
from typing import Any

import yaml

#: Tags the DEXPI 1.3 table gives some classes although the Proteus schema has other elements
#: (``xml_tag_in_xsd: false``, "Removed in 1.4"): the schema's tag is accepted as well.
_XSD_TAG_OF_TABLE_TAG_1_3: Mapping[str, str] = {
    "InformationFlowOffPageConnector": "SignalOffPageConnector",
    "InformationFlowOffPageConnectorReference": "SignalOffPageConnectorReference",
}

#: Graphics tags (chapter 13 classes and presentation elements): never class-mapped.
GRAPHICS_TAGS: frozenset[str] = frozenset(
    {
        "Label",
        "Symbol",
        "Shape",
        "ShapeCatalogue",
        "Circle",
        "CircleArc",
        "Ellipse",
        "EllipseArc",
        "PolyLine",
        "Polygon",
        "PipeFlowArrow",
        "Line",
        "Text",
        "Drawing",
        "Presentation",
        "Extent",
    }
)


#: The two host forms of one address of the reference data library (RDL) of POSC Caesar: the short
#: host ``posccaesar.org`` and the host ``data.posccaesar.org`` with the same path (user decision of
#: 2026-10-17). Only these two prefixes are treated as one; ``https``, another path or
#: another identifier is still a different address.
_RDL_SHORT_HOST = "http://posccaesar.org/rdl/"
_RDL_DATA_HOST = "http://data.posccaesar.org/rdl/"


def canonical_rdl_address(uri: str) -> str:
    """The address with the short host form of the reference data library written as the data host.

    ``http://posccaesar.org/rdl/RDS…`` becomes ``http://data.posccaesar.org/rdl/RDS…``; every other
    string is returned unchanged. The one shared comparison of class, attribute, value and unit
    addresses (DEXPI-CONF-017, -018, -019 and -020, through :class:`ClassTables`).
    """
    if uri.startswith(_RDL_SHORT_HOST):
        return _RDL_DATA_HOST + uri[len(_RDL_SHORT_HOST) :]
    return uri


def same_rdl_address(first: str | None, second: str | None) -> bool:
    """Whether two addresses are equal once the reference data library host forms are made one."""
    if first is None or second is None:
        return first is second
    return canonical_rdl_address(first) == canonical_rdl_address(second)


@cache
def load_spec_data(version: str) -> Mapping[str, Any]:
    """The whole table file of ``version`` (``1.3`` or ``1.4``) as plain data; cached."""
    file_name = "dexpi_" + version.replace(".", "_") + ".yaml"
    text = (resources.files("dexpi_kg") / "spec" / file_name).read_text(encoding="utf-8")
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)  # the C loader is much faster
    data: Mapping[str, Any] = yaml.load(text, Loader=loader)
    return data


class ClassTables:
    """The tables of one DEXPI version, indexed for the rules (build with :func:`class_tables`)."""

    def __init__(self, version: str, data: Mapping[str, Any]) -> None:
        self.version = version
        self.data = data
        self.classes: Mapping[str, Mapping[str, Any]] = data["classes"]
        pairs: dict[tuple[str, str], set[str]] = defaultdict(set)
        names: dict[str, set[str]] = defaultdict(set)
        accepted: dict[str, set[str]] = defaultdict(set)
        mapped: set[str] = set()
        for class_name, entry in self.classes.items():
            component_class = entry.get("component_class")
            uri = entry.get("component_class_uri")
            if component_class:
                names[component_class].add(class_name)
                if uri:
                    pairs[(component_class, canonical_rdl_address(uri))].add(class_name)
            tag = entry.get("xml_tag")
            if not tag or entry.get("component_class_uri_requirement") == "not_applicable":
                continue
            tags = {tag}
            if entry.get("xml_tag_in_xsd") is False and version == "1.3":
                xsd_tag = _XSD_TAG_OF_TABLE_TAG_1_3.get(tag)
                if xsd_tag is not None:
                    tags.add(xsd_tag)
            mapped |= tags
            accepted[class_name] = tags
        self.by_pair: Mapping[tuple[str, str], frozenset[str]] = {
            key: frozenset(value) for key, value in pairs.items()
        }
        self.by_component_class: Mapping[str, frozenset[str]] = {
            key: frozenset(value) for key, value in names.items()
        }
        #: The XML tags of class-mapped elements (graphics tags excluded).
        self.mapped_tags: frozenset[str] = frozenset(mapped) - GRAPHICS_TAGS
        #: The tags a class may appear under (the table's tag and, in 1.3, the schema's tag).
        self.accepted_tags: Mapping[str, frozenset[str]] = {
            key: frozenset(value) for key, value in accepted.items()
        }
        self._attribute_index: dict[str, Mapping[tuple[Any, Any], tuple[Mapping[str, Any], ...]]]
        self._attribute_index = {}
        self._lookups: dict[tuple[frozenset[str], str, str], tuple[Mapping[str, Any], ...]] = {}

    def header_value(self, attribute: str) -> str:
        """The value the specification fixes for ``PlantInformation@attribute``."""
        return str(self.data["header"]["plant_information"][attribute]["value"])

    def xsd_schema_version(self) -> str | None:
        """The ``SchemaVersion`` that the published Proteus schema of this version fixes."""
        fixed = self.data["header"].get("xsd_schema_version_fixed", {})
        values = [str(entry["value"]) for entry in fixed.values()]
        return values[-1] if values else None

    def candidates(self, component_class: str | None, uri: str | None) -> frozenset[str]:
        """The classes that a ``ComponentClass`` (and, when given, its URI) names; may be empty."""
        if not component_class:
            return frozenset()
        if uri:
            return self.pair(component_class, uri)
        return self.by_component_class.get(component_class, frozenset())

    def pair(self, component_class: str, uri: str) -> frozenset[str]:
        """The classes of a (ComponentClass, ComponentClassURI) pair; the address compared by
        :func:`canonical_rdl_address`."""
        return self.by_pair.get((component_class, canonical_rdl_address(uri)), frozenset())

    def attributes_of(self, class_name: str) -> list[Mapping[str, Any]]:
        """The attributes of a class and of its ancestors (own first)."""
        entry = self.classes[class_name]
        result: list[Mapping[str, Any]] = []
        for name in [class_name, *entry.get("ancestors", ())]:
            result.extend(self.classes.get(name, {}).get("attributes", {}).values())
        return result

    def _index_of(self, class_name: str) -> Mapping[tuple[Any, Any], tuple[Mapping[str, Any], ...]]:
        index = self._attribute_index.get(class_name)
        if index is None:
            grouped: dict[tuple[Any, Any], list[Mapping[str, Any]]] = defaultdict(list)
            for attribute in self.attributes_of(class_name):
                address = attribute.get("attribute_uri")
                if isinstance(address, str):
                    address = canonical_rdl_address(address)
                grouped[(attribute.get("xml_name"), address)].append(attribute)
            index = {key: tuple(value) for key, value in grouped.items()}
            self._attribute_index[class_name] = index
        return index

    def attribute_by_model_name(
        self, class_names: frozenset[str], name: str
    ) -> tuple[Mapping[str, Any], ...]:
        """The attributes of the classes (and their ancestors) whose information-model name is
        ``name`` and that have a Proteus name (``xml_name``) different from it."""
        found: list[Mapping[str, Any]] = []
        for class_name in sorted(class_names):
            entry = self.classes.get(class_name, {})
            for owner in [class_name, *entry.get("ancestors", ())]:
                attribute = self.classes.get(owner, {}).get("attributes", {}).get(name)
                if attribute and attribute.get("xml_name") and attribute["xml_name"] != name:
                    found.append(attribute)
        return tuple(found)

    def graphics_attribute(self, name: str, uri: str) -> tuple[str, ...]:
        """The graphics classes (``graphics`` block) with an attribute of this Proteus name and URI.

        Only the few graphics attributes for which the tables record a Proteus name (``xml_name``)
        can match; today that is ``Shape.SymbolRegistrationNumber`` of DEXPI 1.4.
        """
        address = canonical_rdl_address(uri)
        return tuple(
            class_name
            for class_name, entry in sorted(self.data.get("graphics", {}).items())
            for attribute in entry.get("attributes", {}).values()
            if attribute.get("xml_name") == name
            and canonical_rdl_address(str(attribute.get("attribute_uri", ""))) == address
        )

    def class_attribute(
        self, class_names: frozenset[str], name: str, uri: str
    ) -> tuple[Mapping[str, Any], ...]:
        """The attributes with ``xml_name`` and ``attribute_uri`` equal to name and URI.

        Searches each class and its ancestors (classes in sorted order, own attributes first). The
        answer is remembered, so that a plant with many equal attributes asks the tables once.
        """
        key = (class_names, name, canonical_rdl_address(uri))
        found = self._lookups.get(key)
        if found is None:
            collected: list[Mapping[str, Any]] = []
            for class_name in sorted(class_names):
                collected.extend(self._index_of(class_name).get(key[1:], ()))
            found = tuple(collected)
            self._lookups[key] = found
        return found


@cache
def class_tables(version: str) -> ClassTables:
    """The indexed tables of ``version`` (``1.3`` or ``1.4``); cached."""
    return ClassTables(version, load_spec_data(version))
