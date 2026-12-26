"""The DEXPI 2.0.1 class model of the DEXPI XML reader and the tables it shares (FR-ING-014)."""

from __future__ import annotations

from collections import Counter

from dexpi_kg.model.entities import ENTITY_TYPES
from dexpi_kg.readers.common import canonical
from dexpi_kg.readers.dexpi_xml.classes import (
    ANCHOR_KINDS,
    DIRECT_PIPING_CONNECTION,
    ENGINEERING_MODEL,
    PERSISTENT_IDENTIFIER,
    TAG_KINDS,
    KindDecision,
    load_class_model,
    simple_name,
)
from dexpi_kg.readers.proteus import core
from dexpi_kg.readers.proteus.v1_3 import PROFILE_1_3
from dexpi_kg.readers.proteus.v1_4 import PROFILE_1_4

MODEL = load_class_model()


def test_the_data_file_is_the_2_0_1_model() -> None:
    assert MODEL.release == "2.0.1"
    assert len(MODEL.classes) == 342
    for name in (ENGINEERING_MODEL, PERSISTENT_IDENTIFIER, DIRECT_PIPING_CONNECTION):
        assert MODEL.has_class(name), name
    assert not MODEL.has_class(None)
    assert not MODEL.has_class("Plant/Equipment.Teleporter")


def test_anchor_kinds_name_real_classes_and_kinds() -> None:
    for qualified, kind in ANCHOR_KINDS.items():
        assert MODEL.has_class(qualified), qualified
        assert kind in ENTITY_TYPES, kind
        assert MODEL.kind_of(qualified) == KindDecision(kind, "anchor", qualified)


def test_tag_kinds_agree_with_the_proteus_profiles() -> None:
    union = {**PROFILE_1_3.tag_kinds, **PROFILE_1_4.tag_kinds}
    assert {tag: kind for tag, kind in union.items() if tag in TAG_KINDS} == dict(TAG_KINDS)
    assert set(TAG_KINDS.values()) <= set(ENTITY_TYPES)


def test_shared_tables_equal_the_proteus_copies() -> None:
    """readers/common/canonical.py repeats tables of the 1.x reader, which may not change."""
    assert canonical.NODE_OWNER_KINDS == core.NODE_OWNER_KINDS
    assert canonical.CONNECTION_KINDS == core.CONNECTION_KINDS
    assert canonical.NON_CONCEPTUAL_KINDS == core.NON_CONCEPTUAL_KINDS
    assert dict(canonical.TYPED_FIELDS) == {
        k: dict(v) for k, v in core.GENERIC_ATTRIBUTE_FIELDS.items()
    }
    assert dict(canonical.PLACEMENT) == dict(core.PLACEMENT)
    assert dict(canonical.MODEL_PLACEMENT) == dict(core.MODEL_PLACEMENT)


def test_placement() -> None:
    assert canonical.placement(None, "MetaData") == "metadata"
    assert canonical.placement(None, "Drawing") == "drawings"
    assert canonical.placement(None, "Equipment") == "plant_items"
    assert canonical.placement("Nozzle", "PipingNode") == "nodes"
    assert canonical.placement("Equipment", "Nozzle") == "nozzles"
    assert canonical.placement("PipingNetworkSegment", "Pipe") == "chain"
    assert canonical.placement("Equipment", "PipingNetworkSystem") == "contained"


def test_kind_decisions() -> None:
    bases = Counter()
    for qualified in MODEL.classes:
        decision = MODEL.kind_of(qualified)
        if decision is not None:
            assert decision.kind in ENTITY_TYPES
            bases[decision.basis] += 1
    assert bases["anchor"] == len(ANCHOR_KINDS)
    assert bases["dexpi-1.4"] > 200
    vessel = MODEL.kind_of("Plant/ProcessEquipment.Vessel")
    assert vessel == KindDecision("Equipment", "dexpi-1.4", "Vessel")
    safety = MODEL.kind_of("Plant/Instrumentation.ProcessSafetyFunction")
    assert safety is not None
    assert (safety.kind, safety.basis) == (
        "ProcessInstrumentationFunction",
        "supertype",
    )
    assert MODEL.kind_of("Core/Note") is None
    assert MODEL.kind_of("Core/Diagram.ShapeUsage") is None
    assert MODEL.kind_of("Plant/Equipment.Teleporter") is None
    assert MODEL.kind_of(DIRECT_PIPING_CONNECTION) is None  # no entity (R-07)
    assert MODEL.kind_of("Plant/ProcessEquipment.Vessel") is vessel  # cached


def test_hierarchy_properties_and_uris() -> None:
    assert MODEL.is_abstract("Plant/Piping.PipingNetworkSegmentItem") or MODEL.is_abstract(
        "Core/ConceptualObject"
    )
    ancestors = MODEL.ancestors("Plant/Piping.GlobeValve")
    assert ancestors[0] == "Plant/Piping.GlobeValve"
    assert "Plant/Piping.OperatedValve" in ancestors
    assert MODEL.is_a("Plant/Piping.GlobeValve", "Plant/Piping.OperatedValve")
    assert not MODEL.is_a(None, "Plant/Piping.OperatedValve")
    assert MODEL.ancestors("Plant/Equipment.Teleporter") == ("Plant/Equipment.Teleporter",)
    tank = MODEL.properties("Plant/ProcessEquipment.Tank")
    assert tank["TagName"].kind == "data"
    assert tank["Nozzles"].kind == "composition"
    assert tank["Nozzles"].declaring_class != "Plant/ProcessEquipment.Tank"  # inherited
    assert MODEL.properties("Plant/Equipment.Teleporter") == {}
    assert (
        MODEL.class_uri("Plant/ProcessEquipment.Tank") == "http://data.posccaesar.org/rdl/RDS445139"
    )
    assert MODEL.class_uri("Plant/Equipment.Teleporter") is None
    assert MODEL.literal_uri("Plant/Enumerations.FailActionClassification.FailClose")
    assert MODEL.literal_uri("Plant/Enumerations.FailActionClassification.Nothing") is None
    assert simple_name("Plant/Piping.GlobeValve") == "GlobeValve"
    assert simple_name("Plant/PlantModel") == "PlantModel"


def test_data_types_and_bindings() -> None:
    # The data types of the class model (amendment of 2026-12-22): kinds, supertypes, the
    # properties and parameters of aggregated data types, and the bindings of a property.
    assert MODEL.datatype_kind("Builtin/String") == "string"
    assert MODEL.datatype_kind("Builtin/AnyURI") == "string"
    assert MODEL.datatype_kind("Core/PhysicalQuantities.PhysicalQuantity") == "aggregated"
    assert MODEL.datatype_kind("Core/PhysicalQuantities.LengthUnit") == "enumeration"
    assert MODEL.datatype_kind("Plant/Equipment.Teleporter") is None
    gauge = "Core/PhysicalQuantities.PressureGaugeUnit"
    assert MODEL.datatype_is_a(gauge, "Core/PhysicalQuantities.PressureUnit")
    assert MODEL.datatype_is_a(gauge, "Core/PhysicalQuantities.PhysicalQuantityUnit")
    assert not MODEL.datatype_is_a(gauge, "Core/PhysicalQuantities.LengthUnit")
    assert MODEL.datatype_ancestors("Plant/Equipment.Teleporter") == ("Plant/Equipment.Teleporter",)
    quantity = "Core/PhysicalQuantities.PhysicalQuantity"
    parts = MODEL.datatype_properties(quantity)
    assert set(parts) == {"Unit", "Value"}
    assert parts["Value"].types == ("Builtin/Double",)
    assert (parts["Unit"].lower, parts["Unit"].upper) == (1, 1)
    assert MODEL.datatype_parameters(quantity) == {
        f"{quantity}.UnitType": ("Core/PhysicalQuantities.PhysicalQuantityUnit",)
    }
    assert MODEL.datatype_properties("Builtin/String") == {}
    length = MODEL.properties("Plant/ProcessEquipment.Tank")["CylinderLength"]
    assert dict(length.bindings) == {
        f"{quantity}.UnitType": ("Core/PhysicalQuantities.LengthUnit",)
    }
    assert MODEL.properties("Plant/ProcessEquipment.Tank")["TagName"].bindings == ()
