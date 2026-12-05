# ruff: noqa: PT018
"""The synthetic 1.3 and 1.4 fixtures: kinds, version differences and determinism."""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import Any

import pytest

from conftest import ROOT, SYNTHETIC_DIRECTORY, SYNTHETIC_FILES, read_fixture, requires_xsd
from dexpi_kg.model import (
    ActuatingSystemComponent,
    Chamber,
    Drawing,
    ElementKey,
    Equipment,
    MeasuringSystem,
    MeasuringSystemComponent,
    MetaData,
    Nozzle,
    PipeOffPageConnector,
    PipingNode,
    PlantStructureItem,
    ProcessInstrumentationFunction,
    ResolvedReference,
    SignalNode,
    UnresolvedReference,
    dump_model,
    schema_class_name,
)
from dexpi_kg.readers import coverage_of

PLANT_13 = SYNTHETIC_DIRECTORY / "dexpi-1.3" / "complete-plant.xml"
PLANT_13_SCHEMA_41 = SYNTHETIC_DIRECTORY / "dexpi-1.3" / "complete-plant-schema-4.1.xml"
PLANT_14 = SYNTHETIC_DIRECTORY / "dexpi-1.4" / "complete-plant.xml"


@pytest.mark.parametrize("path", SYNTHETIC_FILES, ids=lambda p: f"{p.parent.name}-{p.stem}")
def test_synthetic_file_reads_ok_without_unresolved_references(path: Path) -> None:
    result = read_fixture(path)
    assert result.status == "ok"
    assert result.model is not None
    assert result.model.integrity_problems() == []
    assert result.model.unresolved_references() == ()
    assert {f.rule_id for f in result.findings} <= {"xsd-unavailable"}
    assert result.document is not None
    assert result.document.dexpi_version == ("1.3" if "dexpi-1.3" in path.parts else "1.4")


@requires_xsd
@pytest.mark.parametrize("path", SYNTHETIC_FILES, ids=lambda p: f"{p.parent.name}-{p.stem}")
def test_synthetic_file_is_schema_valid(path: Path) -> None:
    result = read_fixture(path)
    assert result.xsd.status == "validated"
    assert result.xsd.violations == ()


def test_schema_4_1_file_is_read_by_the_1_3_reader() -> None:
    result = read_fixture(PLANT_13_SCHEMA_41)
    assert result.reader_id == "proteus-1.3"
    assert result.model is not None
    assert result.model.dexpi_model.schema_version == "4.1"


# -------------------------------------------------------------- 1.3 versus 1.4 equal content


def test_complete_plants_have_the_same_canonical_content() -> None:
    """Apart from the version fields, 1.3 and 1.4 give the same content."""
    old = read_fixture(PLANT_13).model
    new = read_fixture(PLANT_14).model
    assert old is not None and new is not None
    assert [e.key for e in old.all_entities()] == [e.key for e in new.all_entities()]
    assert [schema_class_name(e) for e in old.all_entities()] == [
        schema_class_name(e) for e in new.all_entities()
    ]
    for left, right in zip(old.all_entities(), new.all_entities(), strict=True):
        assert _strip(left) == _strip(right), left.key


def _strip(entity: Any) -> Any:
    """The entity without provenance details that depend on the tag or version."""
    kwargs: dict[str, Any] = {}
    for item in fields(entity):
        value = getattr(entity, item.name)
        if item.name in {
            "dexpi_class",
            "dexpi_class_uri",
            "application_version",
            "schema_version",
            "provenance",
        }:
            continue
        kwargs[item.name] = _strip_value(value)
    return (type(entity).__name__, kwargs)


def _strip_value(value: Any) -> Any:
    if isinstance(value, tuple):
        return tuple(_strip_value(v) for v in value)
    if isinstance(value, (ResolvedReference, UnresolvedReference)):
        return (type(value).__name__, value.attribute, value.value, getattr(value, "target", None))
    if is_dataclass(value) and not isinstance(value, type):
        return _strip(value)
    return value


def test_version_dependent_fields_differ_as_the_readme_lists() -> None:
    old = read_fixture(PLANT_13).model
    new = read_fixture(PLANT_14).model
    assert old is not None and new is not None
    assert old.document.dexpi_version == "1.3" and new.document.dexpi_version == "1.4"
    assert old.dexpi_model.application_version == "1.3"
    assert new.dexpi_model.application_version == "1.4"
    assert old.dexpi_model.schema_version == "4.1.1" and new.dexpi_model.schema_version == "4.2"
    classes_old = {e.key.value: getattr(e, "dexpi_class", None) for e in old.entities}
    classes_new = {e.key.value: getattr(e, "dexpi_class", None) for e in new.entities}
    differing = {k for k in classes_old if classes_old[k] != classes_new[k]}
    assert differing == {"id:PlantSection-1", "id:MeasuringSystem-1", "id:MeasuringElement-1"}
    old_system = old.entity(ElementKey.for_id("MeasuringSystem-1"))
    assert isinstance(old_system, MeasuringSystem)
    assert old_system.provenance.element_type == "ProcessSignalGeneratingSystem"
    assert new.entity(ElementKey.for_id("MeasuringSystem-1")).provenance.element_type == (
        "MeasuringSystem"
    )


def test_complete_plant_content() -> None:
    model = read_fixture(PLANT_14).model
    assert model is not None
    kinds = {schema_class_name(e) for e in model.entities}
    assert kinds >= {
        "MetaData",
        "PlantStructureItem",
        "Equipment",
        "Nozzle",
        "PipingNode",
        "PipingNetworkSystem",
        "PipingNetworkSegment",
        "Pipe",
        "PipingComponent",
        "ActuatingSystem",
        "ActuatingSystemComponent",
        "MeasuringSystem",
        "MeasuringSystemComponent",
        "InstrumentationLoopFunction",
        "ProcessInstrumentationFunction",
        "ProcessSignalGeneratingFunction",
        "ActuatingFunction",
        "SignalConveyingFunction",
        "SignalOffPageConnector",
    }
    valve = model.entity(ElementKey.for_id("GlobeValve-1"))
    assert [n.value for n in valve.nodes] == [  # type: ignore[attr-defined]
        "id:GlobeValve-1-PipingNode-1",
        "id:GlobeValve-1-PipingNode-2",
    ]
    assert valve.flow_in.target.value == "id:GlobeValve-1-PipingNode-1"  # type: ignore[attr-defined]
    assert valve.flow_out.value == "2"  # type: ignore[attr-defined]
    nozzle = model.entity(ElementKey.for_id("V-101-N1"))
    assert isinstance(nozzle, Nozzle) and nozzle.sub_tag_name == "N1"
    vessel = model.entity(ElementKey.for_id("Vessel-1"))
    assert isinstance(vessel, Equipment) and vessel.tag_name == "V-101"
    node = model.entity(ElementKey.for_id("V-101-N1-PipingNode"))
    assert isinstance(node, PipingNode) and node.node_index == 1 and node.node_type == "process"
    reference = model.entity(ElementKey.for_id("OperatedValveReference-1"))
    assert isinstance(reference, ActuatingSystemComponent)
    association = reference.associations[0]
    assert association.dexpi_attribute == "OperatedValveReference.Valve"
    assert association.side == "forward"
    component = model.entity(ElementKey.for_id("MeasuringElement-1"))
    assert isinstance(component, MeasuringSystemComponent)


def test_second_connection_of_a_segment_is_counted_as_unmapped() -> None:
    """A segment has at most one connection (0..1); a second one is counted as unmapped."""
    result = read_fixture(ROOT / "tests" / "fixtures" / "broken" / "segment-two-connections.xml")
    coverage = coverage_of(result)
    assert coverage is not None
    assert dict(coverage.unmapped) == {"Connection": 1}
    model = result.model
    assert model is not None
    segment = model.entity(ElementKey.for_id("PipingNetworkSegment-1"))
    connection = segment.connection  # type: ignore[attr-defined]
    assert connection.source_item.target.value == "id:V-101-N2"
    assert connection.source_node.target.value == "id:V-101-N2-PipingNode"
    assert connection.source_item.form == "id"


# ------------------------------------------------------------------------- kind files


def _entities(name: str, kind: type[Any]) -> list[Any]:
    path = SYNTHETIC_DIRECTORY / "dexpi-1.4" / f"{name}.xml"
    model = read_fixture(path).model
    assert model is not None
    return [e for e in model.entities if isinstance(e, kind)]


def test_kind_chamber_nested_equipment_becomes_chamber() -> None:
    assert _entities("kind-equipment-chamber", Chamber)
    equipment = _entities("kind-equipment-chamber", Equipment)
    assert any(e.chambers for e in equipment)


def test_kind_drawing_metadata_and_plant_structure() -> None:
    assert len(_entities("kind-drawing", Drawing)) == 1
    assert _entities("kind-metadata-plant-structure", MetaData)
    assert _entities("kind-metadata-plant-structure", PlantStructureItem)


def test_kind_nozzle_subclasses_are_all_nozzles() -> None:
    nozzles = _entities("kind-nozzle-subclasses", Nozzle)
    assert len(nozzles) == 5
    assert {n.dexpi_class for n in nozzles} >= {"Nozzle", "ProcessNozzle"}


def test_kind_piping_has_off_page_connectors_with_nodes() -> None:
    connectors = _entities("kind-piping", PipeOffPageConnector)
    assert connectors and all(c.nodes for c in connectors)


def test_kind_instrumentation_signal_nodes() -> None:
    path = SYNTHETIC_DIRECTORY / "dexpi-1.4" / "kind-instrumentation.xml"
    model = read_fixture(path).model
    assert model is not None
    assert model.of_type(ProcessInstrumentationFunction)
    assert not model.of_type(SignalNode)


# --------------------------------------------------------------------------- determinism


@pytest.mark.parametrize("path", [PLANT_13, PLANT_14], ids=["1.3", "1.4"])
def test_two_reads_give_byte_identical_dumps(path: Path) -> None:
    first = read_fixture(path).model
    second = read_fixture(path).model
    assert first is not None and second is not None
    assert dump_model(first) == dump_model(second)


def test_dump_is_identical_across_hash_seeds() -> None:
    script = (
        "import sys; from pathlib import Path;"
        "sys.path.insert(0, sys.argv[1]); sys.path.insert(0, sys.argv[2]);"
        "from conftest import read_fixture; from dexpi_kg.model import dump_model;"
        "sys.stdout.write(dump_model(read_fixture(Path(sys.argv[3])).model))"
    )
    outputs = set()
    for seed in ("0", "1", "4711"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        done = subprocess.run(
            [
                sys.executable,
                "-c",
                script,
                str(Path(__file__).parent),
                str(ROOT / "src"),
                str(PLANT_14),
            ],
            capture_output=True,
            text=True,
            env=env,
            check=True,
        )
        outputs.add(done.stdout)
    assert len(outputs) == 1
