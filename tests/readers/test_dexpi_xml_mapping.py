"""The mapping branches of the DEXPI XML reader on hand-written DEXPI 2.0.1 files (FR-ING-014).

The fixtures are in ``tests/fixtures/synthetic-dexpi-2.0/`` (listed in its README.md); small
variants are built in a temporary folder from ``complete-plant.xml`` by text replacement.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from conftest import FIXTURES, context_for
from dexpi_kg.model import ReaderContext, ReadResult
from dexpi_kg.model.entities import (
    ActuatingFunction,
    ActuatingSystem,
    ActuatingSystemComponent,
    Chamber,
    Drawing,
    Equipment,
    InstrumentationLoopFunction,
    MetaData,
    Nozzle,
    Pipe,
    PipeOffPageConnector,
    PipeOffPageConnectorReference,
    PipingComponent,
    PipingNetworkSegment,
    PipingNetworkSystem,
    PipingNode,
    PlantStructureItem,
    ProcessInstrumentationFunction,
    PropertyBreak,
    SignalConveyingFunction,
    SignalOffPageConnector,
)
from dexpi_kg.model.references import ResolvedReference, UnresolvedReference
from dexpi_kg.readers import read_file
from dexpi_kg.readers.dexpi_xml import reader as dexpi_xml
from dexpi_kg.readers.dexpi_xml.reader import declared_releases, schema_path
from dexpi_kg.readers.sniff import SourceSignature

SYNTHETIC = FIXTURES / "synthetic-dexpi-2.0"
BROKEN = SYNTHETIC / "broken"
COMPLETE = SYNTHETIC / "complete-plant.xml"
COMPLETE_TEXT = COMPLETE.read_text(encoding="utf-8")
#: Text that follows a reference, to pick the reference of one object in complete-plant.xml.
PIPE_END = "                  </Object>"
PIPE1_NEXT = (
    '                    <References objects="#PipingNode1" property="SourceNode"/>\n'
    '                    <References objects="#GlobeValve1" property="TargetItem"/>'
)
SEGMENT1_ENDS = (
    '<References objects="#Nozzle1" property="SourceItem"/>',
    '                <References objects="#PipingNode1" property="SourceNode"/>',
    '                <References objects="#Nozzle2" property="TargetItem"/>',
    '                <References objects="#PipingNode2" property="TargetNode"/>',
    "              </Object>",
)


def read(path: Path, **overrides: object) -> ReadResult:
    return read_file(path, context_for(path, **overrides))


@pytest.fixture(scope="module")
def complete() -> ReadResult:
    return read(COMPLETE)


@pytest.fixture
def variant(tmp_path: Path) -> Callable[..., ReadResult]:
    """Read ``complete-plant.xml`` after the given (old, new) replacements."""

    def make(*replacements: tuple[str, str], **overrides: object) -> ReadResult:
        text = COMPLETE_TEXT
        for old, new in replacements:
            assert old in text, old
            text = text.replace(old, new)
        path = tmp_path / "variant.xml"
        path.write_text(text, encoding="utf-8")
        return read(path, **overrides)

    return make


def one(result: ReadResult, kind: type, key: str) -> object:
    assert result.model is not None
    found = result.model.get(next(e.key for e in result.model.of_type(kind) if e.key.value == key))
    assert found is not None
    return found


# ------------------------------------------------------------------------- the complete plant


def test_complete_plant_reads_cleanly(complete: ReadResult) -> None:
    assert complete.status == "ok"
    assert complete.findings == ()
    assert complete.xsd is not None
    assert complete.xsd.status == "validated"
    model = complete.model
    assert model is not None
    assert model.integrity_problems() == []
    assert model.unresolved_references() == ()


def test_header_and_model_level(complete: ReadResult) -> None:
    assert complete.model is not None
    header = complete.model.dexpi_model
    assert header.schema_version == "2.0.1"
    assert (header.export_date, header.export_time) == ("2026-12-19", "10:30:00")
    assert header.originating_system == "hand-written"
    assert header.originating_system_vendor == "dexpi-kg-analyser tests"
    assert header.originating_system_version == "1"
    assert [k.value for k in header.metadata] == ["id:PlantMetaData1"]
    assert [k.value for k in header.drawings] == ["/Model[1]/Object[1]/Components[2]/Object[1]"]
    assert len(header.plant_items) == 8


def test_metadata_and_drawing(complete: ReadResult) -> None:
    metadata = one(complete, MetaData, "id:PlantMetaData1")
    assert isinstance(metadata, MetaData)
    assert (metadata.drawing_number, metadata.drawing_name) == ("SYN-001", "Synthetic plant")
    approval = [a for a in metadata.generic_attributes if a.name == "ApprovalDescription"]
    assert [(a.value, a.language) for a in approval] == [("approved", "en"), ("genehmigt", "de")]
    revision = next(a for a in metadata.generic_attributes if a.name == "RevisionNumber")
    assert revision.value is None  # <Undefined/>
    sheets = next(a for a in metadata.generic_attributes if a.name == "TotalNumberOfSheets")
    assert (sheets.value, sheets.format) == ("1", "integer")
    assert complete.model is not None
    (drawing,) = complete.model.of_type(Drawing)
    assert drawing.drawing_name == "Synthetic plant"
    names = {a.name for a in drawing.generic_attributes}
    assert {"MaxX", "BackgroundColor.R"} <= names  # an aggregated value is flattened (R-06)


def test_equipment_typed_fields_quantities_and_identifiers(complete: ReadResult) -> None:
    tank = one(complete, Equipment, "id:Tank1")
    assert isinstance(tank, Equipment)
    assert (tank.dexpi_class, tank.tag_name, tank.tag_name_prefix) == ("Tank", "T4750", "T")
    assert tank.dexpi_class_uri == "http://data.posccaesar.org/rdl/RDS445139"
    assert tank.persistent_identifier == "T-0001"
    assert tank.persistent_identifier_context == "urn:example:plant"
    volume = next(a for a in tank.generic_attributes if a.name == "NominalCapacityVolume")
    assert (volume.value, volume.units, volume.format) == ("26.0", "MetreCubed", "double")
    assert volume.set_name == "DexpiAttributes"
    assert [k.value for k in tank.chambers] == ["id:Chamber1"]
    assert [k.value for k in tank.nozzles] == ["id:Nozzle1"]
    pump = one(complete, Equipment, "id:Pump1")
    assert isinstance(pump, Equipment)
    assert [k.value for k in pump.sub_equipment] == ["id:Impeller1"]
    assert isinstance(one(complete, Chamber, "id:Chamber1"), Chamber)
    # the second persistent identifier has no field: it is unmapped, not dropped
    assert complete.mapping_coverage["Core/PersistentIdentifier"] == 1


def test_nozzle_nodes_and_chamber_reference(complete: ReadResult) -> None:
    nozzle = one(complete, Nozzle, "id:Nozzle1")
    assert isinstance(nozzle, Nozzle)
    assert (nozzle.dexpi_class, nozzle.sub_tag_name) == ("ProcessNozzle", "N1")
    assert [k.value for k in nozzle.nodes] == ["id:PipingNode1"]
    (association,) = nozzle.associations
    assert association.association_type == "Chamber"
    assert association.dexpi_attribute == "Nozzle.Chamber"
    assert association.side == "forward"
    assert isinstance(association.target, ResolvedReference)
    assert association.target.target.value == "id:Chamber1"
    node = one(complete, PipingNode, "id:PipingNode1")
    assert isinstance(node, PipingNode)
    assert (node.node_index, node.node_type, node.node_flow) == (1, None, None)


def test_segment_chain_is_ordered_by_the_connections(complete: ReadResult) -> None:
    segment = one(complete, PipingNetworkSegment, "id:PipingNetworkSegment1")
    assert isinstance(segment, PipingNetworkSegment)
    # document order is Pipe2, Pipe1 (connections) and PropertyBreak1, GlobeValve1 (items)
    assert [k.value for k in segment.chain] == [
        "id:Pipe1",
        "id:GlobeValve1",
        "id:PropertyBreak1",
        "id:Pipe2",
    ]
    assert segment.flow_direction == "DualFlowPipingNetworkSegment"
    assert segment.segment_number == "S1"
    connection = segment.connection
    assert connection is not None
    ends = (
        connection.source_item,
        connection.source_node,
        connection.target_item,
        connection.target_node,
    )
    assert all(isinstance(end, ResolvedReference) for end in ends)
    assert [end.attribute for end in ends if end is not None] == [
        "FromID",
        "FromNode",
        "ToID",
        "ToNode",
    ]
    assert [end.target.value for end in ends if isinstance(end, ResolvedReference)] == [
        "id:Nozzle1",
        "id:PipingNode1",
        "id:Nozzle2",
        "id:PipingNode2",
    ]
    assert segment.associations == ()  # resolved pipe and direct-connection ends are consumed
    pipe = one(complete, Pipe, "id:Pipe1")
    assert isinstance(pipe, Pipe)
    assert pipe.associations == ()


def test_segment_without_source_end(complete: ReadResult) -> None:
    segment = one(complete, PipingNetworkSegment, "id:PipingNetworkSegment2")
    assert isinstance(segment, PipingNetworkSegment)
    assert [k.value for k in segment.chain] == ["id:Pipe3", "id:FlowOutPipeOffPageConnector1"]
    assert segment.connection is not None
    assert segment.connection.source_item is None
    assert segment.connection.source_node is None


def test_piping_items_and_off_page_connector(complete: ReadResult) -> None:
    valve = one(complete, PipingComponent, "id:GlobeValve1")
    assert isinstance(valve, PipingComponent)
    assert (valve.dexpi_class, valve.piping_component_number) == ("GlobeValve", "V1")
    assert [one(complete, PipingNode, k.value).node_index for k in valve.nodes] == [1, 2]  # type: ignore[attr-defined]
    assert isinstance(one(complete, PropertyBreak, "id:PropertyBreak1"), PropertyBreak)
    connector = one(complete, PipeOffPageConnector, "id:FlowOutPipeOffPageConnector1")
    assert isinstance(connector, PipeOffPageConnector)
    (reference_key,) = connector.connector_references
    assert reference_key.value == "id:FlowOutPipeOffPageConnector1/Components[1]/Object[1]"
    reference = one(complete, PipeOffPageConnectorReference, reference_key.value)
    assert isinstance(reference, PipeOffPageConnectorReference)
    assert reference.referenced_connector_number == "OPC-7"
    assert reference.referenced_drawing_number == "SYN-002"
    system = one(complete, PipingNetworkSystem, "id:PipingNetworkSystem1")
    assert isinstance(system, PipingNetworkSystem)
    assert (system.line_number, system.fluid_code) == ("47121", "MNb")


def test_instrumentation(complete: ReadResult) -> None:
    function = one(complete, ProcessInstrumentationFunction, "id:ProcessInstrumentationFunction1")
    assert isinstance(function, ProcessInstrumentationFunction)
    assert function.process_instrumentation_function_number == "4711.01"
    assert [k.value for k in function.signal_conveying_functions] == [
        "id:MeasuringLineFunction1",
        "id:SignalLineFunction1",
    ]
    assert isinstance(
        one(complete, SignalOffPageConnector, "id:FlowOutSignalOffPageConnector1"),
        SignalOffPageConnector,
    )
    line = one(complete, SignalConveyingFunction, "id:SignalLineFunction1")
    assert isinstance(line, SignalConveyingFunction)
    assert line.connection is None  # R-10: no signal nodes in 2.0
    assert [(a.association_type, a.dexpi_attribute) for a in line.associations] == [
        ("Source", "SignalConveyingFunction.Source"),
        ("Target", "SignalConveyingFunction.Target"),
    ]
    actuating = one(complete, ActuatingFunction, "id:ActuatingFunction1")
    assert isinstance(actuating, ActuatingFunction)
    assert {a.dexpi_attribute for a in actuating.associations} == {
        "ActuatingFunction.ActuatingLocation",
        "ActuatingFunction.Systems",
    }
    assert complete.model is not None
    (loop,) = complete.model.of_type(InstrumentationLoopFunction)
    assert loop.key.value == "/Model[1]/Object[1]/Components[1]/Object[1]/Components[7]/Object[1]"
    assert loop.instrumentation_loop_function_number == "4711"
    system = one(complete, ActuatingSystem, "id:ActuatingSystem1")
    assert isinstance(system, ActuatingSystem)
    assert system.actuating_system_number == "FV4711"
    (valve_reference,) = [
        c
        for c in complete.model.of_type(ActuatingSystemComponent)
        if c.dexpi_class == "OperatedValveReference"
    ]
    assert valve_reference.key.value == "id:ActuatingSystem1/Components[2]/Object[1]"
    assert valve_reference.associations[0].dexpi_attribute == "OperatedValveReference.Valve"
    actuator = one(complete, ActuatingSystemComponent, "id:ControlledActuator1")
    fail = next(a for a in actuator.generic_attributes if a.name == "FailAction")  # type: ignore[attr-defined]
    assert fail.value == "FailClose"
    assert fail.type_name == "Plant/Enumerations.FailActionClassification"
    assert isinstance(one(complete, PlantStructureItem, "id:PlantSection1"), PlantStructureItem)


def test_coverage_buckets(complete: ReadResult) -> None:
    assert complete.out_of_scope_counts == {"shapeCatalogue": 4}
    assert complete.graphics_counts == {
        "Components": 1,
        "Core/Diagram.Border": 1,
        "References": 1,
    }
    assert complete.mapping_coverage["Core/Note"] == 1  # no canonical kind (R-14)


# ----------------------------------------------------------------------------- variants


def test_process_model_is_out_of_scope(variant: Callable[..., ReadResult]) -> None:
    result = variant(
        (
            '<Components property="Diagram">',
            '<Components property="ConceptualModel"><Object type="Process/Process.ProcessModel">'
            '<Data property="Label"><String>p</String></Data></Object></Components>'
            '<Components property="Diagram">',
        )
    )
    assert result.status == "ok"
    assert result.out_of_scope_counts["processModel"] == 3  # the object, its Data and String


def test_object_reference_and_multi_token_references(variant: Callable[..., ReadResult]) -> None:
    result = variant(
        (
            '<Object id="Note1" type="Core/Note"/>',
            '<Object id="Note1" type="Core/Note"/><ObjectReference object="#Tank1"/>',
        ),
        (
            '<References objects="#ProcessInstrumentationFunction1" '
            'property="ProcessInstrumentationFunctions"/>',
            '<References objects="#ProcessInstrumentationFunction1 #Missing1" '
            'property="ProcessInstrumentationFunctions"/>',
        ),
    )
    assert result.mapping_coverage["ObjectReference"] == 1
    assert result.model is not None
    (loop,) = result.model.of_type(InstrumentationLoopFunction)
    keys = [a.key.value for a in loop.associations]
    assert [k.rsplit("/", 1)[-1] for k in keys] == ["objects[1]", "objects[2]"]
    assert isinstance(loop.associations[1].target, UnresolvedReference)
    assert loop.associations[1].target.reason == "notFound"


def test_reference_forms_that_do_not_resolve(variant: Callable[..., ReadResult]) -> None:
    result = variant(
        (
            '<References objects="#Chamber1" property="Chamber"/>',
            '<References objects="Chamber1" property="Chamber"/>',
        ),
        (
            '<References objects="#GlobeValve1" property="Valve"/>',
            '<References objects="#Border1" property="Valve"/>',
        ),
        (
            '<References objects="#PipingNode2" property="TargetNode"/>\n' + PIPE_END,
            '<References objects="#Nozzle2" property="TargetNode"/>\n' + PIPE_END,
        ),
        (
            '<References objects="#PropertyBreak1" property="TargetItem"/>',
            '<References objects="" property="TargetItem"/>',
        ),
    )
    assert result.status == "ok"
    assert result.model is not None
    by_value = {u.value: u for u in result.model.unresolved_references()}
    assert by_value["Chamber1"].reason == "unsupportedForm"
    assert by_value["Chamber1"].attribute == "Name"
    assert by_value["Border1"].reason == "targetNotModelled"
    assert by_value["Border1"].target_kind == "graphics"
    assert by_value["Nozzle2"].reason == "notFound"  # a node end must name a node
    assert by_value["Nozzle2"].attribute == "ToNode"
    assert by_value[""].reason == "noReference"


def test_reference_to_out_of_scope_and_known_unmapped_classes(
    variant: Callable[..., ReadResult],
) -> None:
    result = variant(
        (
            '<Components property="Diagram">',
            '<Components property="ConceptualModel"><Object id="Proc1" '
            'type="Process/Process.ProcessModel"/></Components><Components property="Diagram">',
        ),
        (
            '<References objects="#GlobeValve1" property="Valve"/>',
            '<References objects="#Proc1" property="Valve"/>',
        ),
        (
            '<References objects="#Chamber1" property="Chamber"/>',
            '<References objects="#Note1" property="Chamber"/>',
        ),
    )
    assert result.model is not None
    by_value = {u.value: u for u in result.model.unresolved_references()}
    assert by_value["Proc1"].target_kind == "outOfScope"
    assert (by_value["Note1"].target_kind, by_value["Note1"].target_dexpi_class) == (
        "dexpiClass",
        "Note",
    )


def test_a_reference_of_the_wrong_class_has_no_dexpi_attribute(
    variant: Callable[..., ReadResult],
) -> None:
    result = variant(
        (
            '<References objects="#Chamber1" property="Chamber"/>',
            '<References objects="#Tank1" property="Chamber"/>',
        ),
    )
    nozzle = one(result, Nozzle, "id:Nozzle1")
    (association,) = nozzle.associations  # type: ignore[attr-defined]
    assert isinstance(association.target, ResolvedReference)
    assert (association.dexpi_attribute, association.side) == (None, None)


def test_an_unresolved_pipe_end_becomes_an_association(variant: Callable[..., ReadResult]) -> None:
    result = variant(
        (
            '<References objects="#Nozzle1" property="SourceItem"/>\n' + PIPE1_NEXT,
            '<References objects="#Nobody" property="SourceItem"/>\n' + PIPE1_NEXT,
        ),
    )
    pipe = one(result, Pipe, "id:Pipe1")
    (association,) = pipe.associations  # type: ignore[attr-defined]
    assert association.association_type == "SourceItem"
    assert association.dexpi_attribute is None
    assert isinstance(association.target, UnresolvedReference)
    assert association.target.attribute == "FromID"
    segment = one(result, PipingNetworkSegment, "id:PipingNetworkSegment1")
    assert len(segment.chain) == 4  # type: ignore[attr-defined]


def test_unresolved_direct_connection_end_goes_to_the_segment(
    variant: Callable[..., ReadResult],
) -> None:
    result = variant(
        (
            '<References objects="#PipingNode5" property="TargetNode"/>',
            '<References objects="#Gone" property="TargetNode"/>',
        ),
    )
    segment = one(result, PipingNetworkSegment, "id:PipingNetworkSegment1")
    (association,) = segment.associations  # type: ignore[attr-defined]
    assert association.association_type == "TargetNode"
    assert isinstance(association.target, UnresolvedReference)


def test_segment_without_any_end_starts_at_the_first_open_connection(
    variant: Callable[..., ReadResult],
) -> None:
    result = variant(
        ("\n".join(SEGMENT1_ENDS), "</Object>"),
    )
    segment = one(result, PipingNetworkSegment, "id:PipingNetworkSegment1")
    assert segment.connection is None  # type: ignore[attr-defined]
    assert [k.value for k in segment.chain] == [  # type: ignore[attr-defined]
        "id:Pipe1",
        "id:GlobeValve1",
        "id:PropertyBreak1",
        "id:Pipe2",
    ]


def test_header_without_time_and_other_engineering_data(variant: Callable[..., ReadResult]) -> None:
    result = variant(
        ("<DateTime>2026-12-19T10:30:00</DateTime>", "<DateTime>2026-12-19</DateTime>"),
        (
            '<Data property="OriginatingSystemName">',
            '<Data property="Other"><String>x</String></Data>'
            '<Data property="OriginatingSystemName">',
        ),
    )
    assert result.model is not None
    header = result.model.dexpi_model
    assert (header.export_date, header.export_time) == ("2026-12-19", None)
    assert result.mapping_coverage["Data"] == 3


def test_depth_limit(variant: Callable[..., ReadResult]) -> None:
    result = variant(max_depth=6)
    assert result.status == "partial"
    assert [f.evidence.get("reason") for f in result.findings if f.rule_id == "parse"] == [
        "depthExceeded"
    ]


def test_document_type_is_ignored(variant: Callable[..., ReadResult]) -> None:
    result = variant(("<Model name=", "<!DOCTYPE Model>\n<Model name="))
    assert result.status == "partial"
    assert [f.evidence.get("reason") for f in result.findings] == ["documentTypeIgnored"]


def test_schema_violation_is_reported(variant: Callable[..., ReadResult]) -> None:
    result = variant(
        (
            '<Object id="Note1" type="Core/Note"/>',
            '<Object id="Note1" type="Core/Note"><Bogus/></Object>',
        )
    )
    assert result.xsd is not None
    assert result.xsd.status == "validated"
    assert result.xsd.violations
    assert result.mapping_coverage["Bogus"] == 1


def test_configured_and_missing_schema(tmp_path: Path, variant: Callable[..., ReadResult]) -> None:
    empty = tmp_path / "empty.xsd"
    empty.write_text("not a schema", encoding="utf-8")
    result = variant(xsd_paths={"2.0.1": empty})
    assert result.xsd is not None
    assert result.xsd.status == "unavailable"
    assert [f.rule_id for f in result.findings] == ["xsd-unavailable"]
    context = ReaderContext(document_key="x", source_file="x", xsd_paths={"2.0": empty})
    assert schema_path(context) == empty
    default = ReaderContext(document_key="x", source_file="x")
    assert schema_path(default).name == "DEXPI_XML_Schema_2_0_1.xsd"


# ----------------------------------------------------------------------- version detection


def signature(*sources: str) -> SourceSignature:
    return SourceSignature(root="Model", import_sources=sources)


def test_declared_releases() -> None:
    assert declared_releases(signature()) == ()
    assert declared_releases(
        signature(
            "https://data.dexpi.org/models/2.0.1/Core.xml",
            "https://data.dexpi.org/models/2.0.1/Plant.xml",
            "https://example.org/Other.xml",
        )
    ) == ("2.0.1",)


def test_patch_release_and_missing_imports(variant: Callable[..., ReadResult]) -> None:
    patch = read(SYNTHETIC / "patch-release.xml")
    assert patch.status == "ok"
    assert patch.model is not None
    assert patch.model.dexpi_model.schema_version == "2.0.7"
    assert patch.version_note is not None
    assert "2.0.7" in patch.version_note
    bare = variant(
        ('  <Import prefix="Core" source="https://data.dexpi.org/models/2.0.1/Core.xml"/>\n', ""),
        ('  <Import prefix="Plant" source="https://data.dexpi.org/models/2.0.1/Plant.xml"/>\n', ""),
    )
    assert bare.status == "ok"
    assert bare.model is not None
    assert bare.model.dexpi_model.schema_version is None
    assert bare.version_note is not None
    assert "No Import" in bare.version_note
    mixed = variant(("/models/2.0.1/Plant.xml", "/models/2.0/Plant.xml"))
    assert mixed.version_note is not None
    assert "more than one release" in mixed.version_note


def test_release_decision_without_a_file() -> None:
    release, note, refused = dexpi_xml.DexpiXmlReader._release(("2.0",), "f.xml")
    assert (release, note, refused) == ("2.0", None, None)


# --------------------------------------------------------------------------- broken input


@pytest.mark.parametrize(
    ("name", "status", "rules"),
    [
        ("missing-reference-target.xml", "ok", []),
        ("duplicate-id.xml", "ok", []),
        ("unknown-type.xml", "ok", []),
        ("not-well-formed.xml", "failed", ["parse"]),
        ("no-engineering-model.xml", "partial", ["parse"]),
        ("unknown-release.xml", "unsupported-version", ["unsupported-version"]),
    ],
)
def test_broken_files_never_raise(name: str, status: str, rules: list[str]) -> None:
    result = read(BROKEN / name)
    assert result.reader_id == "dexpi-xml-2"
    assert result.status == status
    assert [f.rule_id for f in result.findings] == rules
    if result.model is not None:
        assert result.model.integrity_problems() == []


def test_missing_reference_target_gives_unresolved_records() -> None:
    result = read(BROKEN / "missing-reference-target.xml")
    assert result.model is not None
    unresolved = {(u.attribute, u.value, u.reason) for u in result.model.unresolved_references()}
    assert unresolved == {
        ("ItemID", "Chamber9", "notFound"),
        ("ToNode", "PipingNode99", "notFound"),
    }


def test_duplicate_id_gives_a_second_key() -> None:
    result = read(BROKEN / "duplicate-id.xml")
    assert result.model is not None
    keys = [e.key.value for e in result.model.of_type(Equipment)]
    assert keys == ["id:Tank1", "id:Tank1~2", "id:Impeller1"]
    view = result.raw_xml
    assert view is not None
    assert len(view.id_index["Tank1"]) == 2


def test_unknown_type_is_unmapped_and_its_referrer_unresolved() -> None:
    result = read(BROKEN / "unknown-type.xml")
    assert result.mapping_coverage["Plant/Equipment.Teleporter"] == 1
    assert result.model is not None
    (record,) = result.model.unresolved_references()
    assert (record.value, record.reason) == ("Thing1", "targetNotModelled")
    assert (record.target_element, record.target_kind) == ("Plant/Equipment.Teleporter", "proteus")


def test_not_well_formed_reports_the_line() -> None:
    result = read(BROKEN / "not-well-formed.xml")
    assert result.model is None
    assert result.document is not None
    assert result.document.dexpi_version == "2.0"
    (finding,) = result.findings
    assert finding.location.line is not None


def test_no_engineering_model() -> None:
    result = read(BROKEN / "no-engineering-model.xml")
    assert result.model is not None
    assert result.model.entities == ()
    assert result.findings[0].evidence["reason"] == "noEngineeringModel"


def test_model_file_is_refused() -> None:
    result = read(SYNTHETIC / "model-file.xml")
    assert result.status == "unsupported-version"
    assert result.findings[0].evidence["reason"] == "dexpiXmlModelFile"


def test_unknown_release_names_the_release() -> None:
    result = read(BROKEN / "unknown-release.xml")
    (finding,) = result.findings
    assert finding.evidence["reason"] == "unknownDexpiXmlRelease"
    assert finding.location.file == "synthetic-dexpi-2.0/broken/unknown-release.xml"


def test_unreadable_file(tmp_path: Path) -> None:
    folder = tmp_path / "folder.xml"
    folder.mkdir()
    reader = dexpi_xml.make_reader()
    context = ReaderContext(document_key="folder.xml", source_file="folder.xml")
    result = reader.read(folder, signature("https://data.dexpi.org/models/2.0.1/Core.xml"), context)
    assert result.status == "failed"
    assert [f.rule_id for f in result.findings] == ["parse"]


def test_a_pipe_with_an_open_source_starts_the_chain(variant: Callable[..., ReadResult]) -> None:
    """Without a segment source, the pipe that starts nowhere comes first (R-07)."""
    result = variant(
        ("\n".join(SEGMENT1_ENDS), "</Object>"),
        (
            '<References objects="#Nozzle1" property="SourceItem"/>\n' + PIPE1_NEXT,
            '<References objects="#GlobeValve1" property="TargetItem"/>',
        ),
    )
    segment = one(result, PipingNetworkSegment, "id:PipingNetworkSegment1")
    assert [k.value for k in segment.chain] == [  # type: ignore[attr-defined]
        "id:Pipe1",
        "id:GlobeValve1",
        "id:PropertyBreak1",
        "id:Pipe2",
    ]
