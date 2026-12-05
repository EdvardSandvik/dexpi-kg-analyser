# ruff: noqa: PT018
"""Mapping details on small hand-written files: references, nodes, coverage, provenance."""

from __future__ import annotations

from pathlib import Path

import pytest

from conftest import read_body
from dexpi_kg.model import (
    Association,
    Chamber,
    ElementKey,
    Equipment,
    GenericAttribute,
    PipingNode,
    ResolvedReference,
    SignalNode,
    UnresolvedReference,
)
from dexpi_kg.readers import coverage_of

GA = "<GenericAttributes Set='DexpiAttributes' Number='1'>{}</GenericAttributes>"


def ga(name: str, value: str) -> str:
    return GA.format(f"<GenericAttribute Name='{name}' Format='string' Value='{value}'/>")


VESSEL = (
    "<Equipment ID='V1' TagName='V-1' ComponentClass='Vessel'>"
    "<Nozzle ID='N1' ComponentClass='Nozzle'>"
    "<ConnectionPoints NumPoints='3' FlowIn='1' FlowOut='2'>"
    "<Node ID='N1-0'/><Node ID='N1-1' Type='process'/><Node ID='N1-2' Type='signal'/>"
    "</ConnectionPoints>" + ga("SubTagNameAssignmentClass", "A") + "</Nozzle></Equipment>"
)


def segment(connection: str) -> str:
    return (
        "<PipingNetworkSystem ID='S1'><PipingNetworkSegment ID='G1'>"
        f"{connection}</PipingNetworkSegment></PipingNetworkSystem>"
    )


def connection_of(result):  # type: ignore[no-untyped-def]
    model = result.model
    assert model is not None
    return model.entity(ElementKey.for_id("G1")).connection


# --------------------------------------------------------------------------- nodes and flow


def test_nodes_exclude_the_owner_node_and_signal_nodes_are_typed(tmp_path: Path) -> None:
    result = read_body(tmp_path, VESSEL)
    model = result.model
    assert model is not None
    nozzle = model.entity(ElementKey.for_id("N1"))
    assert [n.value for n in nozzle.nodes] == ["id:N1-1", "id:N1-2"]  # type: ignore[attr-defined]
    first, second = (model.entity(k) for k in nozzle.nodes)  # type: ignore[attr-defined]
    assert isinstance(first, PipingNode) and first.node_index == 1
    assert isinstance(second, SignalNode) and second.node_index == 2
    assert "id:N1-0" not in model
    assert nozzle.flow_in.target.value == "id:N1-1"  # type: ignore[attr-defined]
    assert nozzle.flow_out.target.value == "id:N1-2"  # type: ignore[attr-defined]


def test_invalid_node_attributes_are_kept_verbatim(tmp_path: Path) -> None:
    body = (
        "<Nozzle ID='N'><ConnectionPoints NumPoints='2'><Node ID='a'/>"
        "<Node ID='b' Type='foo' Function='bar' Flow='baz'/></ConnectionPoints></Nozzle>"
    )
    node = read_body(tmp_path, f"<Equipment ID='E'>{body}</Equipment>").model.entity(  # type: ignore[union-attr]
        ElementKey.for_id("b")
    )
    assert isinstance(node, PipingNode)
    assert (node.node_type, node.node_function, node.node_flow) == ("foo", "bar", "baz")


def test_bad_flow_indices_are_unresolved_references(tmp_path: Path) -> None:
    body = (
        "<Equipment ID='E'><Nozzle ID='N'>"
        "<ConnectionPoints NumPoints='2' FlowIn='9' FlowOut='x'><Node ID='a'/><Node ID='b'/>"
        "</ConnectionPoints></Nozzle></Equipment>"
    )
    model = read_body(tmp_path, body).model
    assert model is not None
    nozzle = model.entity(ElementKey.for_id("N"))
    for reference, attribute in ((nozzle.flow_in, "FlowIn"), (nozzle.flow_out, "FlowOut")):  # type: ignore[attr-defined]
        assert isinstance(reference, UnresolvedReference)
        assert reference.reason == "indexOutOfRange" and reference.attribute == attribute
        assert reference.key == ElementKey(f"id:N/ConnectionPoints[1]@{attribute}")


# -------------------------------------------------------------------------------- connections


def test_connection_resolves_ids_and_node_indices(tmp_path: Path) -> None:
    body = VESSEL + segment("<Connection FromID='N1' FromNode='2' ToID='V1' ToNode='1'/>")
    connection = connection_of(read_body(tmp_path, body))
    assert connection.source_item.form == "id"
    assert connection.source_node.target.value == "id:N1-2"
    assert connection.source_node.value == "2"
    assert isinstance(connection.target_item, ResolvedReference)
    assert isinstance(connection.target_node, UnresolvedReference)
    assert connection.target_node.reason == "noConnectionPoints"
    assert connection.target_node.key == ElementKey("id:G1/Connection[1]@ToNode")


@pytest.mark.parametrize(
    ("attributes", "attribute", "reason"),
    [
        ("FromID='N1' FromNode='9'", "FromNode", "indexOutOfRange"),
        ("FromID='N1' FromNode='0'", "FromNode", "indexOutOfRange"),
        ("FromID='N1' FromNode='-3'", "FromNode", "indexOutOfRange"),
        ("FromID='N1' FromNode='abc'", "FromNode", "indexOutOfRange"),
        ("FromID='missing' FromNode='1'", "FromNode", "notFound"),
        ("FromNode='1'", "FromNode", "notFound"),
        ("FromID='missing'", "FromID", "notFound"),
    ],
)
def test_connection_faults_are_unresolved_references(
    tmp_path: Path, attributes: str, attribute: str, reason: str
) -> None:
    result = read_body(tmp_path, VESSEL + segment(f"<Connection {attributes}/>"))
    unresolved = [u for u in result.model.unresolved_references() if u.attribute == attribute]  # type: ignore[union-attr]
    assert [u.reason for u in unresolved] == [reason]
    assert result.model.integrity_problems() == []  # type: ignore[union-attr]


def test_tag_form_and_ambiguous_tag_form(tmp_path: Path) -> None:
    two = (
        VESSEL.replace("ID='V1'", "ID='V2'")
        .replace("ID='N1", "ID='M1")
        .replace("Node ID='N1", "Node ID='M1")
    )
    body = VESSEL + segment("<Connection FromID='V-1-A' ToID='V-1'/>")
    connection = connection_of(read_body(tmp_path, body))
    assert connection.source_item.form == "tag" and connection.source_item.target.value == "id:N1"
    assert connection.target_item.form == "tag" and connection.target_item.target.value == "id:V1"
    result = read_body(tmp_path, VESSEL + two + segment("<Connection FromID='V-1'/>"))
    (unresolved,) = result.model.unresolved_references()  # type: ignore[union-attr]
    assert unresolved.reason == "ambiguousTag"


def test_id_wins_over_the_tag_form(tmp_path: Path) -> None:
    body = VESSEL + "<Equipment ID='V-1'/>" + segment("<Connection FromID='V-1'/>")
    assert connection_of(read_body(tmp_path, body)).source_item.form == "id"


def test_only_the_first_connection_is_mapped(tmp_path: Path) -> None:
    body = VESSEL + segment("<Connection FromID='N1'/><Connection ToID='N1'/>")
    result = read_body(tmp_path, body)
    assert result.mapping_coverage == {"Connection": 1}
    assert connection_of(result).target_item is None


# ------------------------------------------------------------------------------ associations


def test_association_forms(tmp_path: Path) -> None:
    body = (
        "<Equipment ID='A'>"
        "<Association Type='is a part of' ItemID='B'/>"
        "<Association Type='is a part of' ItemID='gone'/>"
        "<Association Type='is a part of' TagName='B' Name='n'/>"
        "<Association Type='is a part of' ItemURI='http://x'/>"
        "<Association Type='is a part of' PersistentIDIdentifier='p' PersistentIDContext='c'/>"
        "<Association Type='is a part of'/></Equipment><Equipment ID='B'/>"
    )
    model = read_body(tmp_path, body).model
    assert model is not None
    associations: tuple[Association, ...] = model.entity(ElementKey.for_id("A")).associations  # type: ignore[attr-defined]
    targets = [a.target for a in associations]
    assert isinstance(targets[0], ResolvedReference) and targets[0].target.value == "id:B"
    seen = [(t.attribute, t.reason, t.value) for t in targets[1:]]  # type: ignore[union-attr]
    assert seen == [
        ("ItemID", "notFound", "gone"),
        ("TagName", "unsupportedForm", "B"),
        ("ItemURI", "unsupportedForm", "http://x"),
        ("PersistentIDIdentifier", "unsupportedForm", "p"),
        ("ItemID", "noReference", ""),
    ]
    assert targets[1].key == ElementKey("id:A/Association[2]@ItemID")  # type: ignore[union-attr]
    assert targets[5].key == ElementKey("id:A/Association[6]@ItemID")  # type: ignore[union-attr]
    assert associations[0].key == ElementKey("id:A/Association[1]")
    assert all(a.dexpi_attribute is None for a in associations)


def test_typed_association_pairs_get_the_attribute_and_the_side(tmp_path: Path) -> None:
    body = (
        "<InstrumentationLoopFunction ID='L'>"
        "<Association Type='is a collection including' ItemID='P'/></InstrumentationLoopFunction>"
        "<ProcessInstrumentationFunction ID='P'>"
        "<Association Type='is a part of' ItemID='L'/></ProcessInstrumentationFunction>"
    )
    model = read_body(tmp_path, body).model
    assert model is not None
    forward = model.entity(ElementKey.for_id("L")).associations[0]  # type: ignore[attr-defined]
    inverse = model.entity(ElementKey.for_id("P")).associations[0]  # type: ignore[attr-defined]
    attribute = "InstrumentationLoopFunction.ProcessInstrumentationFunctions"
    assert (forward.dexpi_attribute, forward.side) == (attribute, "forward")
    assert (inverse.dexpi_attribute, inverse.side) == (attribute, "inverse")


def test_unknown_class_leaves_the_association_generic(tmp_path: Path) -> None:
    body = (
        "<Equipment ID='A' ComponentClass='NoSuchClass'>"
        "<Association Type='is located in' ItemID='B'/></Equipment><Equipment ID='B'/>"
    )
    model = read_body(tmp_path, body).model
    assert model is not None
    association = model.entity(ElementKey.for_id("A")).associations[0]  # type: ignore[attr-defined]
    assert association.dexpi_attribute is None and association.side is None


# ------------------------------------------------------------------------- identity and keys


def test_elements_without_an_id_get_position_keys(tmp_path: Path) -> None:
    body = "<Equipment ID='A'><Nozzle/><Nozzle/></Equipment><Equipment/>"
    model = read_body(tmp_path, body).model
    assert model is not None
    keys = [e.key.value for e in model.entities]
    assert keys == [
        "id:A",
        "id:A/Nozzle[1]",
        "id:A/Nozzle[2]",
        "/PlantModel[1]/Equipment[2]",
    ]
    assert model.entity(ElementKey("id:A/Nozzle[2]")).provenance.element_id is None


def test_empty_id_counts_as_no_id_and_crafted_ids_stay_unique(tmp_path: Path) -> None:
    body = "<Equipment ID=''/><Equipment ID='a'/><Equipment ID='a'/><Equipment ID='a~2'/>"
    model = read_body(tmp_path, body).model
    assert model is not None
    keys = [e.key.value for e in model.entities]
    assert keys[0] == "/PlantModel[1]/Equipment[1]"
    assert len(set(keys)) == len(keys) == 4
    assert model.integrity_problems() == []


def test_references_to_a_duplicated_id_use_the_first_element(tmp_path: Path) -> None:
    body = (
        "<Equipment ID='D'/><Equipment ID='D'/>"
        "<Equipment ID='X'><Association Type='is a part of' ItemID='D'/></Equipment>"
    )
    model = read_body(tmp_path, body).model
    assert model is not None
    target = model.entity(ElementKey.for_id("X")).associations[0].target  # type: ignore[attr-defined]
    assert target.target.value == "id:D"


# ---------------------------------------------------------------------- structure and kinds


def test_chamber_is_a_nested_equipment_with_that_class(tmp_path: Path) -> None:
    body = (
        "<Equipment ID='E' ComponentClass='Vessel'>"
        "<Equipment ID='C' ComponentClass='Chamber'/><Equipment ID='S' ComponentClass='Agitator'/>"
        "</Equipment><Equipment ID='T' ComponentClass='Chamber'/>"
    )
    model = read_body(tmp_path, body).model
    assert model is not None
    outer = model.entity(ElementKey.for_id("E"))
    assert isinstance(outer, Equipment)
    assert [k.value for k in outer.chambers] == ["id:C"]
    assert [k.value for k in outer.sub_equipment] == ["id:S"]
    assert isinstance(model.entity(ElementKey.for_id("C")), Chamber)
    assert type(model.entity(ElementKey.for_id("T"))) is Equipment  # top level: no chamber


def test_nozzle_is_detected_by_tag_not_by_class(tmp_path: Path) -> None:
    body = (
        "<Equipment ID='E'><Nozzle ID='A' ComponentClass='ProcessNozzle'/><Nozzle ID='B'/>"
        "</Equipment>"
    )
    model = read_body(tmp_path, body, version="1.3").model
    assert model is not None
    first, second = (model.entity(ElementKey.for_id(i)) for i in "AB")
    assert type(first).__name__ == type(second).__name__ == "Nozzle"
    assert first.dexpi_class == "ProcessNozzle" and second.dexpi_class is None  # type: ignore[attr-defined]


def test_unplaceable_children_go_to_contained(tmp_path: Path) -> None:
    body = (
        "<PipingNetworkSystem ID='S'><PipingComponent ID='P'><PipingComponent ID='Q'/>"
        "</PipingComponent></PipingNetworkSystem>"
    )
    model = read_body(tmp_path, body).model
    assert model is not None
    assert [k.value for k in model.entity(ElementKey.for_id("S")).contained] == ["id:P"]  # type: ignore[attr-defined]
    assert [k.value for k in model.entity(ElementKey.for_id("P")).contained] == ["id:Q"]  # type: ignore[attr-defined]


def test_segment_chain_keeps_pipes_and_items_in_document_order(tmp_path: Path) -> None:
    body = segment(
        "<CenterLine NumPoints='0'/><PipingComponent ID='P'/><CenterLine NumPoints='0'/>"
        "<PropertyBreak ID='B'/><PipeOffPageConnector ID='O'/>"
    )
    model = read_body(tmp_path, body).model
    assert model is not None
    chain = [k.value for k in model.entity(ElementKey.for_id("G1")).chain]  # type: ignore[attr-defined]
    assert chain[0].endswith("CenterLine[1]") and chain[2].endswith("CenterLine[2]")
    assert [chain[1], chain[3], chain[4]] == ["id:P", "id:B", "id:O"]


def test_signal_line_geometry_is_graphics_but_a_segment_center_line_is_a_pipe(
    tmp_path: Path,
) -> None:
    body = (
        "<ProcessInstrumentationFunction ID='F'><InformationFlow ID='I'><CenterLine NumPoints='0'/>"
        "</InformationFlow></ProcessInstrumentationFunction>"
        + segment("<CenterLine NumPoints='0'/>")
    )
    result = read_body(tmp_path, body)
    coverage = coverage_of(result)
    assert coverage is not None
    assert coverage.graphics == {"CenterLine": 1}
    assert coverage.mapped["CenterLine"] == 1


def test_generic_attributes_are_kept_losslessly_and_mapped_to_fields(tmp_path: Path) -> None:
    body = (
        "<Equipment ID='E'><GenericAttributes Set='DexpiCustomAttributes' Number='2'>"
        "<GenericAttribute Name='TagNameAssignmentClass' Value='custom'/>"
        "</GenericAttributes>"
        "<GenericAttributes Set='DexpiAttributes' Number='2'>"
        "<GenericAttribute Name='TagNameAssignmentClass' Format='string' Value='V-9' "
        "AttributeURI='u' Language='en' Type='t' TypeURI='tu'/>"
        "<GenericAttribute Name='Pressure' Format='double' Value='4.5' Units='Bar' UnitsURI='bu' "
        "ValueURI='vu'/>"
        "<GenericAttribute Name='Null'/></GenericAttributes></Equipment>"
    )
    model = read_body(tmp_path, body).model
    assert model is not None
    equipment = model.entity(ElementKey.for_id("E"))
    assert equipment.tag_name == "V-9"  # type: ignore[attr-defined]
    attributes: tuple[GenericAttribute, ...] = equipment.generic_attributes  # type: ignore[attr-defined]
    assert [a.name for a in attributes] == [
        "TagNameAssignmentClass",
        "TagNameAssignmentClass",
        "Pressure",
        "Null",
    ]
    assert attributes[0].set_name == "DexpiCustomAttributes"
    full = attributes[1]
    assert (full.value, full.format, full.attribute_uri, full.language) == (
        "V-9",
        "string",
        "u",
        "en",
    )
    assert (full.type_name, full.type_uri) == ("t", "tu")
    pressure = attributes[2]
    assert (pressure.units, pressure.units_uri, pressure.value_uri) == ("Bar", "bu", "vu")
    assert attributes[3].value is None  # the DEXPI null: Value omitted


def test_persistent_id_and_component_name(tmp_path: Path) -> None:
    body = (
        "<Equipment ID='E' ComponentName='shape' ComponentClassURI='http://x/y'>"
        "<PersistentID Identifier='guid-1' Context='ctx'/><PersistentID Identifier='guid-2'/>"
        "</Equipment>"
    )
    result = read_body(tmp_path, body)
    equipment = result.model.entity(ElementKey.for_id("E"))  # type: ignore[union-attr]
    assert (equipment.persistent_identifier, equipment.persistent_identifier_context) == (
        "guid-1",
        "ctx",
    )
    assert equipment.component_name == "shape" and equipment.dexpi_class_uri == "http://x/y"  # type: ignore[attr-defined]
    assert result.mapping_coverage == {"PersistentID": 1}


def test_header_and_drawing_and_metadata(tmp_path: Path) -> None:
    body = (
        "<MetaData ID='M'>" + ga("DrawingNumberAssignmentClass", "D-1") + "</MetaData>"
        "<Drawing Name='Sheet' Type='PID' Revision='B' Title='T'><Presentation Layer='x'/>"
        + GA.format("<GenericAttribute Name='Extra' Value='1'/>")
        + "</Drawing>"
    )
    result = read_body(tmp_path, body)
    model = result.model
    assert model is not None
    header = model.dexpi_model
    assert (header.application, header.schema_version, header.units) == ("Dexpi", "4.2", "mm")
    assert (header.discipline, header.is3d, header.export_date) == ("PID", "no", "2026-10-08")
    drawing = model.entity(ElementKey("/PlantModel[1]/Drawing[1]"))
    assert (drawing.drawing_name, drawing.drawing_type) == ("Sheet", "PID")  # type: ignore[attr-defined]
    assert (drawing.drawing_revision, drawing.drawing_title) == ("B", "T")  # type: ignore[attr-defined]
    assert drawing.generic_attributes[0].name == "Extra"  # type: ignore[attr-defined]
    assert [k.value for k in header.drawings] == ["/PlantModel[1]/Drawing[1]"]
    assert [k.value for k in header.metadata] == ["id:M"]
    assert model.entity(ElementKey.for_id("M")).drawing_number == "D-1"  # type: ignore[attr-defined]


def test_dual_flow_is_a_boolean(tmp_path: Path) -> None:
    body = (
        "<PipingNetworkSystem ID='S'><PipingNetworkSegment ID='A' DualFlow='true'/>"
        "<PipingNetworkSegment ID='B' DualFlow='0'/><PipingNetworkSegment ID='C' DualFlow='?'/>"
        "<PipingNetworkSegment ID='D'/></PipingNetworkSystem>"
    )
    model = read_body(tmp_path, body).model
    assert model is not None
    values = [model.entity(ElementKey.for_id(i)).dual_flow for i in "ABCD"]  # type: ignore[attr-defined]
    assert values == [True, False, None, None]


# ---------------------------------------------------------------------------- coverage


def test_unknown_elements_are_counted_per_name(tmp_path: Path) -> None:
    """FR-ING-011: two unknown element types give a summary listing both with their counts."""
    body = "<PlantArea ID='a'/><PlantArea ID='b'/><Component ID='c'><Weight/></Component>"
    result = read_body(tmp_path, body)
    assert dict(result.mapping_coverage) == {"Component": 1, "PlantArea": 2, "Weight": 1}


def test_graphics_are_a_separate_bucket(tmp_path: Path) -> None:
    body = (
        "<Equipment ID='E'><Presentation Layer='x'/><Position><Location><Coordinate/></Location>"
        "</Position><Label><Text><String/></Text></Label><Description/></Equipment>"
    )
    coverage = coverage_of(read_body(tmp_path, body))
    assert coverage is not None
    assert coverage.graphics == {
        "Coordinate": 1,
        "Label": 1,
        "Location": 1,
        "Position": 1,
        "Presentation": 1,
        "String": 1,
        "Text": 1,
    }
    assert coverage.unmapped == {"Description": 1}


def test_shape_catalogue_is_skipped_and_counted(tmp_path: Path) -> None:
    body = (
        "<ShapeCatalogue Name='s'><Equipment ID='T'><Nozzle ID='TN'><ConnectionPoints "
        "NumPoints='1'><Node ID='TNN'/></ConnectionPoints></Nozzle></Equipment></ShapeCatalogue>"
        "<Equipment ID='real'/>"
    )
    result = read_body(tmp_path, body)
    assert result.out_of_scope_counts == {"shapeCatalogue": 5}
    assert result.model is not None
    assert [e.key.value for e in result.model.entities] == ["id:real"]
    assert result.mapping_coverage == {}
    assert "TN" not in result.raw_xml.id_index  # type: ignore[attr-defined]


def test_elements_inside_unmapped_elements_are_not_mapped(tmp_path: Path) -> None:
    body = "<PlantArea ID='a'><Equipment ID='hidden'/></PlantArea><Equipment ID='shown'/>"
    result = read_body(tmp_path, body)
    assert result.model is not None
    assert [e.key.value for e in result.model.entities] == ["id:shown"]
    assert result.mapping_coverage == {"Equipment": 1, "PlantArea": 1}


def test_1_4_only_tags_are_unmapped_in_1_3_and_the_reverse(tmp_path: Path) -> None:
    system = "<{0} ID='M'><{0}Component ID='C'/></{0}>"
    new = read_body(tmp_path, system.format("MeasuringSystem"), version="1.3")
    assert new.mapping_coverage == {"MeasuringSystem": 1, "MeasuringSystemComponent": 1}
    old = read_body(tmp_path, system.format("ProcessSignalGeneratingSystem"), version="1.4")
    assert old.mapping_coverage == {
        "ProcessSignalGeneratingSystem": 1,
        "ProcessSignalGeneratingSystemComponent": 1,
    }
    ok = read_body(tmp_path, system.format("ProcessSignalGeneratingSystem"), version="1.3")
    assert ok.mapping_coverage == {}
    assert type(ok.model.entity(ElementKey.for_id("M"))).__name__ == "MeasuringSystem"  # type: ignore[union-attr]


def test_connection_points_on_other_owners_are_unmapped(tmp_path: Path) -> None:
    body = (
        "<Equipment ID='E'><ConnectionPoints NumPoints='1'><Node ID='n'/></ConnectionPoints>"
        "</Equipment>"
    )
    assert read_body(tmp_path, body).mapping_coverage == {"ConnectionPoints": 1, "Node": 1}


def test_depth_limit_gives_one_finding_and_stops_mapping_below(tmp_path: Path) -> None:
    body = "<Equipment ID='a'>" * 8 + "</Equipment>" * 8
    result = read_body(tmp_path, body, max_depth=4)
    assert result.status == "partial"
    (finding,) = (f for f in result.findings if f.rule_id == "parse")
    assert finding.evidence["reason"] == "depthExceeded" and finding.severity == "important"
    assert (
        result.model is not None and len(result.model) == 4
    )  # root header + a..: 3 levels + model
    assert result.model.integrity_problems() == []


def test_unusual_but_well_formed_input_never_raises(tmp_path: Path) -> None:
    body = (
        "<Equipment ID='E'><Nozzle><ConnectionPoints/><ConnectionPoints/></Nozzle>"
        "<Association/><GenericAttributes/><GenericAttribute/></Equipment>"
        "<PipingNetworkSystem><PipingNetworkSegment><Connection/></PipingNetworkSegment>"
        "</PipingNetworkSystem><!-- a comment --><?pi data?>"
    )
    result = read_body(tmp_path, body)
    assert result.status in {"ok", "partial"} and result.model is not None
    assert result.model.integrity_problems() == []
