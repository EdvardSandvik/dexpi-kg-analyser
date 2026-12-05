# ruff: noqa: PT018
"""Profiles, the graphics list and the spec tables used by the reader."""

from __future__ import annotations

import pytest
from lxml import etree

from conftest import XSD_CACHE, requires_xsd
from dexpi_kg.model import ENTITY_TYPES
from dexpi_kg.readers.proteus.associations import resolve_attribute
from dexpi_kg.readers.proteus.graphics import (
    CONTEXT_GRAPHICS,
    GRAPHICS_ELEMENTS,
    is_graphics,
)
from dexpi_kg.readers.proteus.profile import COMMON_TAG_KINDS
from dexpi_kg.readers.proteus.spec_tables import load_spec_tables
from dexpi_kg.readers.proteus.v1_3 import PROFILE_1_3
from dexpi_kg.readers.proteus.v1_4 import PROFILE_1_4

#: Mapped tags that the class tables do not list. CenterLine is a Pipe, an interface without an
#: XML tag in the tables. The 1.3 tables name the signal off-page connector tags
#: InformationFlowOffPageConnector and InformationFlowOffPageConnectorReference, which the 4.1 and
#: 4.1.1 schemas do not contain; the schema tags are accepted.
SPEC_TAG_EXCEPTIONS = {
    "1.3": {"CenterLine", "SignalOffPageConnector", "SignalOffPageConnectorReference"},
    "1.4": {"CenterLine"},
}
XSD_NAMESPACE = {"x": "http://www.w3.org/2001/XMLSchema"}


def schema_element_names() -> set[str]:
    names: set[str] = set()
    for path in XSD_CACHE.rglob("*.xsd"):
        document = etree.parse(str(path))
        names |= {
            e.get("name") for e in document.xpath("//x:element[@name]", namespaces=XSD_NAMESPACE)
        }
    return names


@requires_xsd
def test_every_graphics_name_is_declared_in_a_proteus_schema() -> None:
    assert schema_element_names() >= GRAPHICS_ELEMENTS


def test_graphics_and_plant_tags_do_not_overlap() -> None:
    for profile in (PROFILE_1_3, PROFILE_1_4):
        assert not GRAPHICS_ELEMENTS & set(profile.tag_kinds)
    assert ("InformationFlow", "CenterLine") in CONTEXT_GRAPHICS
    assert is_graphics("Label", None) and not is_graphics("CenterLine", "PipingNetworkSegment")
    assert is_graphics("CenterLine", "InformationFlow")


@pytest.mark.parametrize("profile", [PROFILE_1_3, PROFILE_1_4], ids=lambda p: p.reader_id)
def test_every_mapped_tag_is_in_the_class_tables_and_the_model(profile) -> None:  # type: ignore[no-untyped-def]
    spec = profile.spec
    for tag, kind in profile.tag_kinds.items():
        assert kind in ENTITY_TYPES, kind
        tags_in_spec = {entry.get("xml_tag") for entry in spec.classes.values()}
        assert tag in tags_in_spec or tag in SPEC_TAG_EXCEPTIONS[profile.dexpi_version], tag


def test_profiles_differ_only_in_the_measuring_system_tags() -> None:
    only_13 = set(PROFILE_1_3.tag_kinds) - set(PROFILE_1_4.tag_kinds)
    only_14 = set(PROFILE_1_4.tag_kinds) - set(PROFILE_1_3.tag_kinds)
    assert only_13 == {"ProcessSignalGeneratingSystem", "ProcessSignalGeneratingSystemComponent"}
    assert only_14 == {"MeasuringSystem", "MeasuringSystemComponent"}
    assert set(COMMON_TAG_KINDS) <= set(PROFILE_1_3.tag_kinds) & set(PROFILE_1_4.tag_kinds)
    assert PROFILE_1_3.schema_versions == ("4.1", "4.1.1")
    assert PROFILE_1_4.schema_versions == ("4.2", "4.2.0")
    assert PROFILE_1_4.xsd_keys["4.2.0"] == "4.2"
    assert PROFILE_1_4.xsd_key_for("4.2.1") == "4.2"
    assert PROFILE_1_3.xsd_key_for("4.1.2") == "4.1"
    assert PROFILE_1_3.xsd_key_for("4.1.1.3") == "4.1.1"
    assert PROFILE_1_3.xsd_key_for("4.2.1") is None and PROFILE_1_3.xsd_key_for(None) is None
    assert PROFILE_1_4.is_exact_release("4.2.0") and not PROFILE_1_4.is_exact_release("4.2.1")


def test_spec_tables_class_lookup_and_ancestry() -> None:
    spec = load_spec_tables("1.4")
    assert spec.version == "1.4"
    assert spec.class_for_component_class("Chamber") == "Chamber"
    assert spec.class_for_component_class("Vessel") == "Vessel"
    assert spec.class_for_component_class(None) is None
    assert spec.class_for_component_class("NoSuchClass") is None
    assert spec.is_a("Nozzle", "PipingNodeOwner") and spec.is_a("Nozzle", "Nozzle")
    assert not spec.is_a(None, "Nozzle") and not spec.is_a("Nozzle", "Vessel")
    assert spec.xml_tags("Nozzle") == "Nozzle" and spec.xml_tags("Nope") is None
    assert "TagNameAssignmentClass" in spec.generic_attribute_names("TagName")
    assert "FooAssignmentClass" in spec.generic_attribute_names("Foo")
    assert spec.has_class("Vessel") and not spec.has_class(None)


def test_association_attribute_lookup() -> None:
    spec = load_spec_tables("1.3")
    attributes = {a.qualified_name for a in spec.association_attributes("Nozzle")}
    assert "Nozzle.Chamber" in attributes
    found = resolve_attribute(spec, "is located in", "Nozzle", "Chamber")
    assert found is not None and found.attribute.qualified_name == "Nozzle.Chamber"
    inverse = resolve_attribute(spec, "is the location of", "Chamber", "Nozzle")
    assert inverse is not None and inverse.side == "inverse"
    assert resolve_attribute(spec, "is located in", "Vessel", None) is None  # ambiguous or none
    assert resolve_attribute(spec, "is located in", None, None) is None
    assert resolve_attribute(spec, "no such type", "Nozzle", "Chamber") is None
