"""Canonical model: keys, references, integrity and the deterministic dump (FR-MOD-001 to -004)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest

from conftest import build_model, document
from dexpi_kg.model import (
    ActuatingSystemComponent,
    Association,
    CanonicalModel,
    Chamber,
    DexpiModel,
    ElementKey,
    ElementProvenance,
    Equipment,
    GenericAttribute,
    InferredRelationship,
    MeasuringSystem,
    MeasuringSystemComponent,
    Nozzle,
    Pipe,
    PipeOffPageConnector,
    PipeOffPageConnectorReference,
    PipingNetworkSegment,
    ResolvedReference,
    SegmentConnection,
    SignalConveyingFunction,
    SignalNode,
    SignalOffPageConnector,
    SignalOffPageConnectorReference,
    UnresolvedReference,
    composition_relationship,
    dump_model,
    generic_attributes_json,
    schema_class_name,
)
from dexpi_kg.model.dump import camel_case, to_json_value
from dexpi_kg.model.entities import composition_fields

GOLDEN = Path(__file__).parent / "golden" / "synthetic_model.json"
SRC = Path(__file__).resolve().parents[2] / "src"


# ------------------------------------------------------------------------------------- keys


def test_element_key_forms() -> None:
    assert ElementKey.for_id("Nozzle-3").value == "id:Nozzle-3"
    assert ElementKey.for_id("Nozzle-3", 2).value == "id:Nozzle-3~2"
    root = ElementKey.for_root("PlantModel")
    assert str(root) == "/PlantModel[1]"
    assert root.child("Drawing", 1).value == "/PlantModel[1]/Drawing[1]"
    seg = ElementKey.for_id("Seg-1")
    assert seg.attribute("FromID").value == "id:Seg-1@FromID"
    assert seg.attribute("ItemID", 2).value == "id:Seg-1@ItemID#2"
    assert seg.is_id_key
    assert not root.is_id_key
    assert sorted([ElementKey("b"), ElementKey("a")]) == [ElementKey("a"), ElementKey("b")]


@pytest.mark.parametrize(
    "call",
    [
        lambda: ElementKey(""),
        lambda: ElementKey.for_id(""),
        lambda: ElementKey.for_id("a", 0),
        lambda: ElementKey.for_root("a/b"),
        lambda: ElementKey("x").child("Node", 0),
        lambda: ElementKey("x").attribute("ItemID", 0),
        lambda: ElementKey("x").attribute(""),
    ],
)
def test_element_key_rejects_bad_input(call: object) -> None:
    with pytest.raises(ValueError):  # noqa: PT011
        call()  # type: ignore[operator]


# ----------------------------------------------------------------------------------- model


def test_model_is_consistent(model: CanonicalModel) -> None:
    assert model.integrity_problems() == []
    assert len(model) == len(model.entities) + 1
    assert ElementKey.for_id("Pump-1") in model
    assert isinstance(model.entity(ElementKey.for_id("Pump-1")), Equipment)
    assert model.get(ElementKey("missing")) is None
    with pytest.raises(KeyError):
        model.entity(ElementKey("missing"))


def test_keys_are_stable_across_builds() -> None:
    """FR-MOD-003: building twice gives the same keys."""
    first = [e.key for e in build_model().all_entities()]
    second = [e.key for e in build_model().all_entities()]
    assert first == second
    assert build_model() == build_model()


def test_of_type_and_unions(model: CanonicalModel) -> None:
    assert [e.key.value for e in model.of_type(Nozzle)] == ["id:Nozzle-1", "id:Nozzle-2"]
    assert len(model.of_type(Pipe)) == 2
    assert len(model.of_type(DexpiModel)) == 1


def test_references_and_unresolved(model: CanonicalModel) -> None:
    references = list(model.references())
    assert len(references) == 13
    unresolved = model.unresolved_references()
    assert [u.attribute for u in unresolved] == ["FlowIn", "ToNode", "ItemID"]
    assert [u.reason for u in unresolved] == ["indexOutOfRange", "indexOutOfRange", "notFound"]
    assert unresolved[0].key.value == "id:Nozzle-2/ConnectionPoints[1]@FlowIn"
    assert unresolved[1].key.value == "id:Seg-1/Connection[1]@ToNode"


def test_duplicate_key_raises() -> None:
    model = build_model()
    with pytest.raises(ValueError, match="duplicate element key"):
        CanonicalModel(
            document=model.document,
            dexpi_model=model.dexpi_model,
            entities=(*model.entities, model.entities[1]),
        )


def test_integrity_problems_are_reported() -> None:
    model = build_model()
    other_doc = replace(document(), source_file="other.xml")
    pump = model.entity(ElementKey.for_id("Pump-1"))
    assert isinstance(pump, Equipment)
    broken_pump = replace(pump, nozzles=(*pump.nozzles, ElementKey("id:ghost")))
    stray = Chamber(
        key=ElementKey.for_id("Stray"),
        provenance=ElementProvenance(document=other_doc, xpath="/PlantModel[1]/Equipment[9]"),
    )
    shared = replace(
        model.dexpi_model,
        plant_items=(*model.dexpi_model.plant_items, ElementKey.for_id("Valve-1")),
    )
    seg = model.entity(ElementKey.for_id("Seg-1"))
    assert isinstance(seg, PipingNetworkSegment)
    assert seg.connection is not None
    dangling = ResolvedReference(
        attribute="FromID",
        value="Nope",
        target=ElementKey.for_id("Nope"),
        form="tag",
        provenance=seg.connection.provenance,
    )
    broken_seg = replace(seg, connection=replace(seg.connection, source_item=dangling))
    inferred = InferredRelationship(
        relationship_type="INFERRED_NEAR",
        source=ElementKey.for_id("Pump-1"),
        target=ElementKey.for_id("ghost2"),
        derivation_method="proximity",
        confidence_per_mille=750,
        provenance=pump.provenance,
    )
    entities = tuple(
        broken_pump if e.key == pump.key else broken_seg if e.key == seg.key else e
        for e in model.entities
    )
    broken = CanonicalModel(
        document=model.document,
        dexpi_model=shared,
        entities=(*entities, stray),
        inferred_relationships=(inferred,),
    )
    problems = "\n".join(broken.integrity_problems())
    assert "names a missing entity id:ghost" in problems
    assert "id:Valve-1 is composed by both" in problems
    assert "id:Stray has provenance from another document" in problems
    assert "references a missing entity id:Nope" in problems
    assert "inferred INFERRED_NEAR names a missing entity id:ghost2" in problems


# ------------------------------------------------------------------------------- relations


def test_composition_relationships(model: CanonicalModel) -> None:
    found = {
        (type(owner).__name__, name, composition_relationship(owner, name, child))
        for owner, name, child, _ in model.compositions()
        if child is not None
    }
    assert ("DexpiModel", "plant_items", "HAS_PLANT_ITEM") in found
    assert ("Equipment", "nozzles", "HAS_NOZZLE") in found
    assert ("Nozzle", "nodes", "HAS_NODE") in found
    assert ("PipingNetworkSegment", "chain", "HAS_PIPE") in found
    assert ("PipingNetworkSegment", "chain", "HAS_ITEM") in found
    assert ("ActuatingSystem", "components", "HAS_SYSTEM_COMPONENT") in found
    assert ("ProcessInstrumentationFunction", "nodes", "HAS_NODE") in found
    assert ("ActuatingSystemComponent", "nodes", "HAS_NODE") in found
    pump = model.entity(ElementKey.for_id("Pump-1"))
    chamber = model.entity(ElementKey.for_id("Chamber-1"))
    assert composition_relationship(pump, "contained", chamber) == "CONTAINS"
    with pytest.raises(ValueError, match="not a composition field"):
        composition_relationship(pump, "tag_name", chamber)
    assert dict(composition_fields(chamber)) == {}


def test_generic_attributes_json() -> None:
    attributes = (
        GenericAttribute(set_name="DexpiAttributes", name="A", value="1", units="mm"),
        GenericAttribute(name="B", value=None, type_name="t", type_uri="u", language="en"),
    )
    text = generic_attributes_json(attributes)
    assert json.loads(text) == [
        {"set": "DexpiAttributes", "name": "A", "value": "1", "units": "mm"},
        {"name": "B", "value": None, "type": "t", "typeUri": "u", "language": "en"},
    ]
    assert " " not in text


def test_record_validation() -> None:
    doc = document()
    prov = ElementProvenance(document=doc, xpath="/a[1]")
    with pytest.raises(ValueError, match="form is required"):
        ResolvedReference(attribute="FromID", value="x", target=ElementKey("x"), provenance=prov)
    with pytest.raises(ValueError, match="form is required"):
        ResolvedReference(
            attribute="ItemID", value="x", target=ElementKey("x"), form="id", provenance=prov
        )
    with pytest.raises(ValueError, match="unknown reference attribute"):
        ResolvedReference(attribute="Foo", value="x", target=ElementKey("x"), provenance=prov)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="unknown reference form"):
        ResolvedReference(
            attribute="ToID",
            value="x",
            target=ElementKey("x"),
            form="xml",
            provenance=prov,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="unknown unresolved reason"):
        UnresolvedReference(
            key=ElementKey("k"),
            attribute="ItemID",
            value="",
            reason="gone",
            provenance=prov,  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="unknown reference attribute"):
        UnresolvedReference(
            key=ElementKey("k"),
            attribute="Foo",
            value="",
            reason="notFound",
            provenance=prov,  # type: ignore[arg-type]
        )
    target = UnresolvedReference(
        key=ElementKey("k"), attribute="ItemID", value="", reason="noReference", provenance=prov
    )
    with pytest.raises(ValueError, match="set together"):
        Association(
            key=ElementKey("a"),
            provenance=prov,
            association_type="t",
            target=target,
            side="forward",
        )
    with pytest.raises(ValueError, match="unknown association side"):
        Association(
            key=ElementKey("a"),
            provenance=prov,
            association_type="t",
            target=target,
            dexpi_attribute="A.B",
            side="sideways",  # type: ignore[arg-type]
        )
    for kwargs in (
        {"relationship_type": "NEAR"},
        {"confidence_per_mille": 1001},
        {"derivation_method": ""},
    ):
        base: dict[str, object] = {
            "relationship_type": "INFERRED_NEAR",
            "source": ElementKey("a"),
            "target": ElementKey("b"),
            "derivation_method": "m",
            "confidence_per_mille": 500,
            "provenance": prov,
        }
        base.update(kwargs)
        with pytest.raises(ValueError):  # noqa: PT011
            InferredRelationship(**base)  # type: ignore[arg-type]
    connection = SegmentConnection(provenance=prov)
    assert list(connection.references()) == []


def test_schema_class_name() -> None:
    assert schema_class_name(document()) == "SourceDocument"
    assert (
        schema_class_name(
            Pipe(key=ElementKey("p"), provenance=build_model().dexpi_model.provenance)
        )
        == "Pipe"
    )


def test_versions_give_equal_structure() -> None:
    """FR-MOD-001: same content from 1.3 and 1.4 differs only in the version values."""
    old, new = build_model("1.3"), build_model("1.4")
    assert [type(e) for e in old.all_entities()] == [type(e) for e in new.all_entities()]
    assert [e.key for e in old.all_entities()] == [e.key for e in new.all_entities()]
    assert old.document.dexpi_version == "1.3"
    assert new.document.dexpi_version == "1.4"


# ------------------------------------------------------------------------------------ dump


def test_dump_matches_golden(model: CanonicalModel) -> None:
    """FR-MOD-004: byte-identical to the stored golden file."""
    text = dump_model(model)
    if os.environ.get("DEXPI_KG_UPDATE_GOLDEN") == "1":  # pragma: no cover - maintenance
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(text, encoding="utf-8", newline="\n")
    assert text == GOLDEN.read_text(encoding="utf-8")


def test_dump_is_deterministic_across_hash_seeds() -> None:
    script = (
        "import sys; sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[2]);"
        "from conftest import build_model; from dexpi_kg.model import dump_model;"
        "sys.stdout.write(dump_model(build_model()))"
    )
    outputs = set()
    for seed in ("0", "1", "12345"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        result = subprocess.run(
            [sys.executable, "-c", script, str(Path(__file__).parent), str(SRC)],
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )
        outputs.add(result.stdout)
    assert len(outputs) == 1
    assert " at 0x" not in outputs.pop()


def test_dump_content(model: CanonicalModel) -> None:
    data = json.loads(dump_model(model))
    assert data["document"]["kind"] == "DocumentProvenance"
    assert data["dexpiModel"]["kind"] == "DexpiModel"
    pump = data["entities"][1]
    assert pump["kind"] == "Equipment"
    assert pump["tagName"] == "P-101"
    assert pump["provenance"] == {
        "xpath": "/PlantModel[1]/Equipment[1]",
        "elementId": "Pump-1",
        "line": 10,
        "elementType": "Equipment",
    }
    segment = next(e for e in data["entities"] if e["kind"] == "PipingNetworkSegment")
    assert segment["connection"]["sourceNode"]["target"] == "id:Nozzle-1-node1"
    assert camel_case("dexpi_class_uri") == "dexpiClassUri"
    assert to_json_value({"a": (1, None)}) == {"a": [1, None]}
    with pytest.raises(TypeError):
        to_json_value(1.5)


def test_model_package_imports_no_xml_library() -> None:
    """FR-MOD-001: nothing outside the readers imports an XML library."""
    for package in ("model", "schema"):
        for path in (SRC / "dexpi_kg" / package).glob("*.py"):
            text = path.read_text(encoding="utf-8")
            for forbidden in ("import lxml", "from lxml", "import xml", "from xml"):
                assert forbidden not in text, f"{path.name} contains {forbidden!r}"


def test_schema_0_2_0_constructs() -> None:
    """Signal nodes, signal-line connections, system components and connector references."""
    model = build_model()
    signal_nodes = model.of_type(SignalNode)
    assert [n.key.value for n in signal_nodes] == ["id:PIF-1-signal1", "id:Actuator-1-signal1"]
    line = model.entity(ElementKey.for_id("SCF-1"))
    assert isinstance(line, SignalConveyingFunction)
    assert line.connection is not None
    assert [r.attribute for r in line.connection.references()] == [
        "FromID",
        "FromNode",
        "ToID",
        "ToNode",
    ]
    nozzle = model.entity(ElementKey.for_id("Nozzle-1"))
    assert isinstance(nozzle, Nozzle)
    assert [r.attribute for r in nozzle.flow_references()] == ["FlowOut"]
    assert len(model.of_type(ActuatingSystemComponent)) == 2

    doc_prov = model.dexpi_model.provenance
    connector = PipeOffPageConnector(
        key=ElementKey.for_id("OPC-1"),
        provenance=doc_prov,
        connector_references=(ElementKey.for_id("OPC-1-ref"),),
    )
    reference = PipeOffPageConnectorReference(
        key=ElementKey.for_id("OPC-1-ref"),
        provenance=doc_prov,
        referenced_connector_number="1",
        referenced_drawing_number="D-002",
    )
    assert composition_relationship(connector, "connector_references", reference) == (
        "HAS_CONNECTOR_REFERENCE"
    )
    signal_connector = SignalOffPageConnector(key=ElementKey("s"), provenance=doc_prov)
    signal_reference = SignalOffPageConnectorReference(key=ElementKey("r"), provenance=doc_prov)
    assert composition_relationship(signal_connector, "connector_references", signal_reference) == (
        "HAS_CONNECTOR_REFERENCE"
    )
    system = MeasuringSystem(key=ElementKey("m"), provenance=doc_prov)
    part = MeasuringSystemComponent(key=ElementKey("t"), provenance=doc_prov, sub_tag_name="TT")
    assert composition_relationship(system, "components", part) == "HAS_SYSTEM_COMPONENT"
