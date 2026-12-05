"""References to elements that are in the file but that the reader does not map.

A later change justified by the DEXPI 1.3 specification, section 3.5 (references are XML
identifiers) and sections 8.54.26 and 8.54.28 (``FromID`` and ``ToID`` are the XML identifier of the
source and target item). An identifier that exists in the file is never "not found": the reader
records the reason ``targetNotModelled`` with the element, and DEXPI-CONF-021 and -022 report it
with a message that names the element. Every fixture here is synthetic.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from rules_support import ROOT, configuration_for, load_fixture_at

from dexpi_kg.model.findings import Finding
from dexpi_kg.model.references import UnresolvedReference
from dexpi_kg.rules import run_rules

BROKEN = ROOT / "tests" / "fixtures" / "broken"
FIXTURE = BROKEN / "reference-to-unmapped-elements.xml"


def findings_of(rule: str, path: Path, root: Path) -> list[Finding]:
    findings = run_rules([load_fixture_at(path, root)], configuration_for(rule))
    assert "internal-error" not in {f.rule_id for f in findings}
    return [f for f in findings if f.rule_id == rule]


def records() -> dict[tuple[str, str], UnresolvedReference]:
    """The unresolved-reference records of the fixture, by (XPath of the attribute, attribute)."""
    model = load_fixture_at(FIXTURE, BROKEN).read.model
    assert model is not None
    return {
        (r.provenance.xpath, r.attribute): r
        for _, r in model.references()
        if isinstance(r, UnresolvedReference)
    }


PIF = "/PlantModel[1]/ProcessInstrumentationFunction[1]"
AEF = f"{PIF}/ActuatingElectricalFunction[1]"
SEGMENT = "/PlantModel[1]/PipingNetworkSystem[1]/PipingNetworkSegment[{}]/Connection[1]/@{}"

# (XPath, attribute) -> (reason, target element, target kind, target DEXPI class)
EXPECTED_RECORDS = {
    (f"{PIF}/Association[1]/@ItemID", "ItemID"): (
        "targetNotModelled",
        "SignalConnectorSymbol",
        "graphics",
        None,
    ),
    (f"{PIF}/Association[2]/@ItemID", "ItemID"): (
        "targetNotModelled",
        "ProcessInstrument",
        "proteus",
        None,
    ),
    (f"{PIF}/Association[3]/@ItemID", "ItemID"): (
        "targetNotModelled",
        "Node",
        "connectionPoint",
        None,
    ),
    (f"{PIF}/Association[4]/@ItemID", "ItemID"): (
        "targetNotModelled",
        "Equipment",
        "outOfScope",
        None,
    ),
    (f"{PIF}/Association[5]/@ItemID", "ItemID"): (
        "targetNotModelled",
        "Note",
        "dexpiClass",
        "Note",
    ),
    (f"{PIF}/Association[6]/@ItemID", "ItemID"): ("notFound", None, None, None),
    (f"{AEF}/Association[2]/@ItemID", "ItemID"): (
        "targetNotModelled",
        "ActuatingElectricalSystem",
        "dexpiClass",
        "ActuatingElectricalSystem",
    ),
    (SEGMENT.format(1, "FromID"), "FromID"): (
        "targetNotModelled",
        "ProcessInstrument",
        "proteus",
        None,
    ),
    (SEGMENT.format(1, "ToID"), "ToID"): ("targetNotModelled", "Node", "connectionPoint", None),
    (SEGMENT.format(2, "FromID"), "FromID"): (
        "targetNotModelled",
        "SignalConnectorSymbol",
        "graphics",
        None,
    ),
    (SEGMENT.format(2, "ToID"), "ToID"): (
        "targetNotModelled",
        "ActuatingElectricalSystem",
        "dexpiClass",
        "ActuatingElectricalSystem",
    ),
    (SEGMENT.format(3, "FromID"), "FromID"): ("notFound", None, None, None),
    (SEGMENT.format(3, "ToID"), "ToID"): ("targetNotModelled", "Note", "dexpiClass", "Note"),
    (SEGMENT.format(4, "FromID"), "FromID"): ("notFound", None, None, None),
    (SEGMENT.format(4, "ToID"), "ToID"): ("targetNotModelled", "Equipment", "outOfScope", None),
}


# ---------------------------------------------------------------------------------- reader


def test_the_reader_tells_unmapped_targets_from_missing_ones() -> None:
    found = {
        key: (r.reason, r.target_element, r.target_kind, r.target_dexpi_class)
        for key, r in records().items()
    }
    assert found == EXPECTED_RECORDS


def test_an_empty_value_is_not_found() -> None:
    record = records()[(SEGMENT.format(3, "FromID"), "FromID")]
    assert record.value == ""
    assert record.reason == "notFound"


def test_the_target_fields_are_only_set_for_target_not_modelled() -> None:
    with pytest.raises(ValueError, match="targetNotModelled"):
        UnresolvedReference(
            key=next(iter(records().values())).key,
            attribute="ItemID",
            value="x",
            reason="notFound",
            provenance=next(iter(records().values())).provenance,
            target_element="Node",
            target_kind="connectionPoint",
        )


def test_the_xml_id_wins_over_the_tag_form(tmp_path: Path) -> None:
    """A value that is the ID of an unmapped element and the tag of an item names the element."""
    text = FIXTURE.read_text(encoding="utf-8").replace(
        'Value="V-101"', 'Value="SignalConnectorSymbol-1"'
    )
    path = tmp_path / "case.xml"
    path.write_text(text, encoding="utf-8")
    model = load_fixture_at(path, tmp_path).read.model
    assert model is not None
    record = next(
        r for _, r in model.references() if r.provenance.xpath == SEGMENT.format(2, "FromID")
    )
    assert isinstance(record, UnresolvedReference)
    assert record.reason == "targetNotModelled"


def test_the_knowledge_graph_keeps_the_target_details() -> None:
    graph = load_fixture_at(FIXTURE, BROKEN).graph
    assert graph is not None
    kinds = sorted(
        str(graph.properties(n).get("targetKind"))
        for n in graph.nodes("UnresolvedReference")
        if graph.properties(n)["unresolvedReason"] == "targetNotModelled"
    )
    assert kinds == sorted(
        str(kind) for reason, _, kind, _ in EXPECTED_RECORDS.values() if reason != "notFound"
    )
    for node in graph.nodes("UnresolvedReference"):
        properties = graph.properties(node)
        if properties["unresolvedReason"] == "notFound":
            assert "targetElement" not in properties


# ------------------------------------------------------------------- ActuatingElectricalFunction


@pytest.mark.parametrize(
    ("schema_version", "application_version"), [("4.1.1", "1.3"), ("4.2", "1.4")]
)
def test_actuating_electrical_function_is_a_node_with_its_relationships(
    schema_version: str, application_version: str, tmp_path: Path
) -> None:
    text = FIXTURE.read_text(encoding="utf-8").replace(
        'ApplicationVersion="1.3"', f'ApplicationVersion="{application_version}"'
    )
    text = text.replace('SchemaVersion="4.1.1"', f'SchemaVersion="{schema_version}"')
    path = tmp_path / "case.xml"
    path.write_text(text, encoding="utf-8")
    graph = load_fixture_at(path, tmp_path).graph
    assert graph is not None
    (function,) = graph.nodes("ActuatingElectricalFunction")
    assert graph.properties(function)["actuatingElectricalFunctionNumber"] == "M-01"
    assert graph.properties(function)["dexpiClass"] == "ActuatingElectricalFunction"
    (owner,) = graph.nodes("ProcessInstrumentationFunction")
    assert [e.target for e in graph.out_edges(owner, "HAS_ACTUATING_ELECTRICAL_FUNCTION")] == [
        function
    ]
    (location,) = graph.out_edges(function, "HAS_ACTUATING_ELECTRICAL_LOCATION")
    assert graph.label(location.target) == "Nozzle"
    (line,) = graph.nodes("SignalConveyingFunction")
    assert [e.target for e in graph.out_edges(line, "HAS_LOGICAL_END")] == [function]


def test_a_reference_to_actuating_electrical_function_resolves() -> None:
    """No unresolved record names the function any more."""
    assert all(r.value != "ActuatingElectricalFunction-1" for r in records().values())


def test_the_other_rules_accept_actuating_electrical_function() -> None:
    for rule in ("DEXPI-CONF-028", "DEXPI-CONF-017", "DEXPI-CONF-020"):
        assert findings_of(rule, FIXTURE, BROKEN) == [], rule


# ------------------------------------------------------------------------- DEXPI-CONF-021


def test_conf_021_names_the_element_and_never_says_missing() -> None:
    findings = findings_of("DEXPI-CONF-021", FIXTURE, BROKEN)
    by_value = {str(f.evidence["value"]): f for f in findings}
    assert set(by_value) == {
        "SignalConnectorSymbol-1",
        "ProcessInstrument-1",
        "V-101-N1-DefaultNode",
        "Template-Vessel",
        "Missing-1",
    }
    assert "matches no element ID" in by_value["Missing-1"].message
    for value, finding in by_value.items():
        if value == "Missing-1":
            assert "reason" not in finding.evidence  # the 1.0.0 evidence is unchanged
            continue
        assert "matches no" not in finding.message, value
        assert str(finding.evidence["targetElement"]) in finding.message
        assert finding.evidence["reason"] == "targetNotModelled"
        assert finding.severity == "important"
    assert "SignalConnectorSymbol element, a drawing" in by_value["SignalConnectorSymbol-1"].message
    assert "ProcessInstrument element, which is not a DEXPI class" in (
        by_value["ProcessInstrument-1"].message
    )


def test_conf_021_does_not_report_an_unmapped_dexpi_class() -> None:
    """``Note`` (DEXPI 1.4) and ``ActuatingElectricalSystem`` are gaps of the analyser."""
    values = {str(f.evidence["value"]) for f in findings_of("DEXPI-CONF-021", FIXTURE, BROKEN)}
    assert "Note-1" not in values
    assert "ActuatingElectricalSystem-1" not in values


# ------------------------------------------------------------------------- DEXPI-CONF-022


def test_conf_022_names_the_element_and_never_says_missing() -> None:
    findings = findings_of("DEXPI-CONF-022", FIXTURE, BROKEN)
    by_place = {(f.location.xpath, str(f.evidence["value"])): f for f in findings}
    assert len(by_place) == len(findings) == 8
    for (xpath, value), finding in by_place.items():
        reason = finding.evidence["reason"]
        if value in ("", "Missing-2"):
            assert reason == "notFound"
            assert "matches no XML ID" in finding.message
        else:
            assert reason == "targetNotModelled", xpath
            assert "matches no" not in finding.message
            assert str(finding.evidence["targetElement"]) in finding.message
    messages = {str(f.evidence["value"]): f.message for f in findings}
    assert "gives the node in ToNode" in messages["V-101-N1-DefaultNode"]
    assert (
        "(DEXPI class Note), which is not a class that a connection may end at"
        in (messages["Note-1"])
    )
    assert "drawing (graphics) element" in messages["SignalConnectorSymbol-1"]


def test_conf_022_does_not_report_an_allowed_dexpi_class_the_reader_does_not_map(
    tmp_path: Path,
) -> None:
    """A valve inside a ProcessInstrument is not mapped; a piping component may end a segment."""
    text = FIXTURE.read_text(encoding="utf-8").replace(
        "</ConnectionPoints>\n  </ProcessInstrument>",
        "</ConnectionPoints>\n"
        '    <PipingComponent ID="Hidden-Valve" ComponentClass="GlobeValve" '
        'ComponentClassURI="http://data.posccaesar.org/rdl/RDS416204"/>\n'
        "  </ProcessInstrument>",
    )
    text = text.replace('ToID="Template-Vessel"', 'ToID="Hidden-Valve"')
    path = tmp_path / "case.xml"
    path.write_text(text, encoding="utf-8")
    model = load_fixture_at(path, tmp_path).read.model
    assert model is not None
    record = next(
        r for _, r in model.references() if r.provenance.xpath == SEGMENT.format(4, "ToID")
    )
    assert isinstance(record, UnresolvedReference)
    assert (record.reason, record.target_kind, record.target_dexpi_class) == (
        "targetNotModelled",
        "dexpiClass",
        "GlobeValve",
    )
    values = {str(f.evidence["value"]) for f in findings_of("DEXPI-CONF-022", path, tmp_path)}
    assert "Hidden-Valve" not in values


def test_conf_022_and_027_agree_on_a_connection_to_an_unmapped_element() -> None:
    """DEXPI-CONF-027 finds the ProcessInstrument with two process nodes; DEXPI-CONF-022 no longer
    says that its ID matches nothing."""
    (omitted,) = findings_of("DEXPI-CONF-027", FIXTURE, BROKEN)
    assert omitted.evidence["itemId"] == "ProcessInstrument-1"
    connection = omitted.location.xpath
    assert connection is not None
    (end,) = [
        f
        for f in findings_of("DEXPI-CONF-022", FIXTURE, BROKEN)
        if f.location.xpath == f"{connection}/@FromID"
    ]
    assert end.evidence["reason"] == "targetNotModelled"
    assert end.evidence["targetElement"] == "ProcessInstrument"
    assert "matches no" not in end.message
    assert "ProcessInstrument-1" in end.message


def test_a_node_index_of_an_unmapped_item_has_the_same_reason(tmp_path: Path) -> None:
    text = FIXTURE.read_text(encoding="utf-8").replace(
        '<Connection FromID="ProcessInstrument-1"',
        '<Connection FromNode="2" FromID="ProcessInstrument-1"',
    )
    path = tmp_path / "case.xml"
    path.write_text(text, encoding="utf-8")
    model = load_fixture_at(path, tmp_path).read.model
    assert model is not None
    record = next(
        r for _, r in model.references() if r.provenance.xpath == SEGMENT.format(1, "FromNode")
    )
    assert isinstance(record, UnresolvedReference)
    assert (record.reason, record.target_element) == ("targetNotModelled", "ProcessInstrument")
    assert findings_of("DEXPI-CONF-024", path, tmp_path) == []
