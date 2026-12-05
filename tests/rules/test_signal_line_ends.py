"""Ends of signal lines in DEXPI-CONF-028 and DEXPI-CONF-022 (later change).

The specification defines ``Connection@FromID`` and ``@ToID`` for a piping network segment only
(DEXPI 1.3 sections 8.54.26 and 8.54.28). A signal line's specified ends are its logical start and
end, ``SignalConveyingFunction.Source`` and ``.Target`` (sections 9.26.6 and 9.26.7), of type
``SignalConveyingFunctionSource`` and ``SignalConveyingFunctionTarget`` (sections 9.27, 9.28). User
decision of 2026-10-13: the class at either end of a signal line's drawn ``<Connection>`` is not
judged, an identifier there must still resolve, and the logical ends are checked against the class
tables. Piping network segment ends are checked as before. Every fixture here is synthetic.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import pytest
from rules_support import configuration_for, load_fixture_at

from dexpi_kg.model.findings import Finding
from dexpi_kg.rules import run_rules
from dexpi_kg.rules.implementations.conformance_model import logical_end_classes

SANDBOX = "http://sandbox.dexpi.org/rdl/"


def _element(tag: str, ident: str, component_class: str, body: str = "") -> str:
    uri = f"{SANDBOX}{component_class}"
    return (
        f'<{tag} ID="{ident}" ComponentClass="{component_class}" ComponentClassURI="{uri}">'
        f"{body}</{tag}>"
    )


#: Elements under the plant model: equipment with a nozzle, an actuating system, a drawing symbol,
#: a Proteus ProcessInstrument with connection points and a 1.4 class (Note).
_PLANT_ITEMS = (
    _element("Equipment", "Vessel-1", "Vessel", _element("Nozzle", "Nozzle-1", "Nozzle"))
    + _element(
        "ActuatingSystem",
        "ActuatingSystem-1",
        "ActuatingSystem",
        _element("ActuatingSystemComponent", "ControlledActuator-1", "ControlledActuator"),
    )
    + '<SignalConnectorSymbol ID="Symbol-1"/>'
    + '<ProcessInstrument ID="Instrument-1" ComponentClass="Transmitter"><ConnectionPoints'
    ' NumPoints="2"><Node ID="Instrument-1-Node-0"/><Node Type="process" ID="Instrument-1-Node-1"/>'
    "</ConnectionPoints></ProcessInstrument>" + _element("Note", "Note-1", "Note")
)

#: The instrumentation functions and signal off-page connectors under the process
#: instrumentation function PIF-1.
_FUNCTION_ITEMS = (
    _element("ActuatingFunction", "ActuatingFunction-1", "ActuatingFunction")
    + _element(
        "ActuatingElectricalFunction",
        "ActuatingElectricalFunction-1",
        "ActuatingElectricalFunction",
    )
    + _element(
        "ProcessSignalGeneratingFunction",
        "ProcessSignalGeneratingFunction-1",
        "ProcessSignalGeneratingFunction",
    )
    + _element("SignalOffPageConnector", "FlowIn-1", "FlowInSignalOffPageConnector")
    + _element("SignalOffPageConnector", "FlowOut-1", "FlowOutSignalOffPageConnector")
)


def _connection(start: str | None, end: str | None) -> str:
    attributes = "".join(
        f' {name}="{value}"'
        for name, value in (("FromID", start), ("ToID", end))
        if value is not None
    )
    return f"<Connection{attributes}/>"


def _plant(
    lines: Sequence[tuple[str | None, str | None]] = (),
    logical: Sequence[tuple[str | None, str | None]] = (),
    segment_ends: Sequence[tuple[str, str]] = (),
) -> str:
    """A DEXPI 1.3 file.

    ``lines``: signal lines with a drawn connection (FromID, ToID; ``None`` leaves it out);
    ``logical``: signal lines with a logical start and end (associations); ``segment_ends``:
    piping network segments with a connection.
    """
    flows = "".join(
        _element("InformationFlow", f"Line-{i}", "SignalLineFunction", _connection(start, end))
        for i, (start, end) in enumerate(lines, start=1)
    )
    flows += "".join(
        _element(
            "InformationFlow",
            f"Logical-{i}",
            "SignalLineFunction",
            (f'<Association Type="has logical start" ItemID="{start}"/>' if start else "")
            + (f'<Association Type="has logical end" ItemID="{end}"/>' if end else ""),
        )
        for i, (start, end) in enumerate(logical, start=1)
    )
    segments = "".join(
        _element(
            "PipingNetworkSegment", f"Segment-{i}", "PipingNetworkSegment", _connection(start, end)
        )
        for i, (start, end) in enumerate(segment_ends, start=1)
    )
    valve = _element("PipingComponent", "Valve-1", "GlobeValve")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<PlantModel>'
        '<PlantInformation Application="Dexpi" ApplicationVersion="1.3" Date="2026-10-13" '
        'Discipline="PID" Is3D="no" OriginatingSystem="Hand-written synthetic fixture" '
        'OriginatingSystemVendor="dexpi-kg-analyser tests" OriginatingSystemVersion="1.0" '
        'SchemaVersion="4.1.1" Time="12:00:00" Units="mm"><UnitsOfMeasure/></PlantInformation>'
        + _PLANT_ITEMS
        + _element(
            "ProcessInstrumentationFunction",
            "PIF-1",
            "ProcessInstrumentationFunction",
            _FUNCTION_ITEMS + flows,
        )
        + _element(
            "PipingNetworkSystem",
            "System-1",
            "PipingNetworkSystem",
            _element("PipingNetworkSegment", "Pipe-1", "PipingNetworkSegment", valve) + segments,
        )
        + "</PlantModel>\n"
    )


def _findings(tmp_path: Path, rule: str, text: str) -> list[Finding]:
    path = tmp_path / "plant.xml"
    path.write_text(text, encoding="utf-8")
    findings = run_rules([load_fixture_at(path, tmp_path)], configuration_for(rule))
    assert "internal-error" not in {f.rule_id for f in findings}
    return [f for f in findings if f.rule_id == rule]


def _on(findings: list[Finding], *relationships: str) -> list[Finding]:
    """The DEXPI-CONF-028 findings on the given relationship types (a segment also gives
    CONNECTED_TO and FLOWS_TO edges, which the rule checks too)."""
    return [f for f in findings if f.evidence.get("relationship") in relationships]


#: Elements a signal line may be drawn to without a finding: mapped items of any class (a valve,
#: equipment, a nozzle, a controlled actuator, the signal classes) and existing elements that the
#: reader does not map (a drawing symbol, a ProcessInstrument, a connection point, a 1.4 class).
DRAWN_TO = [
    "Valve-1",
    "Vessel-1",
    "Nozzle-1",
    "Pipe-1",
    "ControlledActuator-1",
    "PIF-1",
    "ActuatingFunction-1",
    "FlowIn-1",
    "FlowOut-1",
    "Symbol-1",
    "Instrument-1",
    "Instrument-1-Node-1",
    "Note-1",
]


@pytest.mark.parametrize("element", DRAWN_TO)
def test_a_signal_line_drawn_to_an_existing_element_gives_no_finding(
    tmp_path: Path, element: str
) -> None:
    text = _plant(lines=[(element, "PIF-1"), ("PIF-1", element)])
    assert _findings(tmp_path, "DEXPI-CONF-028", text) == []
    assert _findings(tmp_path, "DEXPI-CONF-022", text) == []


def test_a_signal_line_connection_must_still_resolve(tmp_path: Path) -> None:
    """An absent or empty identifier stays notFound and is reported."""
    findings = _findings(
        tmp_path, "DEXPI-CONF-022", _plant(lines=[("Missing-1", "PIF-1"), ("PIF-1", "")])
    )
    assert sorted(f.evidence["reason"] for f in findings) == ["notFound", "notFound"]
    assert all("matches no XML ID" in f.message for f in findings)


def test_a_segment_keeps_the_brief_076_and_segment_list_checks(tmp_path: Path) -> None:
    text = _plant(
        segment_ends=[("Nozzle-1", "FlowOut-1"), ("Symbol-1", "Nozzle-1"), ("Nozzle-1", "Note-1")]
    )
    conf_028 = _on(_findings(tmp_path, "DEXPI-CONF-028", text), "HAS_TARGET_ITEM")
    assert [f.evidence["class"] for f in conf_028] == ["FlowOutSignalOffPageConnector"]
    assert "Nozzle" in str(conf_028[0].evidence["allowed"])
    conf_022 = _findings(tmp_path, "DEXPI-CONF-022", text)
    assert sorted(str(f.evidence["targetElement"]) for f in conf_022) == [
        "Note",
        "SignalConnectorSymbol",
    ]


@pytest.mark.parametrize(
    ("start", "end"),
    [
        ("ActuatingFunction-1", "ActuatingElectricalFunction-1"),
        ("FlowIn-1", "ActuatingFunction-1"),
        ("PIF-1", "FlowOut-1"),
        ("ProcessSignalGeneratingFunction-1", "PIF-1"),
    ],
)
def test_logical_ends_of_the_class_tables_give_no_finding(
    tmp_path: Path, start: str, end: str
) -> None:
    findings = _findings(tmp_path, "DEXPI-CONF-028", _plant(logical=[(start, end)]))
    assert findings == []


def test_a_logical_end_outside_the_class_tables_is_no_typed_edge(tmp_path: Path) -> None:
    """The reader types a logical-end association only when the class tables allow the target; any
    other one is an ASSOCIATED_WITH edge, so DEXPI-CONF-028 sees no HAS_LOGICAL_START or
    HAS_LOGICAL_END edge to judge. The class check on such edges is covered by the packaged
    DEXPI-CONF-028 fixtures (a flow-out signal off-page connector as logical start)."""
    path = tmp_path / "plant.xml"
    path.write_text(_plant(logical=[("FlowOut-1", "FlowIn-1")]), encoding="utf-8")
    graph = load_fixture_at(path, tmp_path).graph
    assert graph is not None
    types = {edge.type for edge in graph.edges()}
    assert "ASSOCIATED_WITH" in types
    assert not types & {"HAS_LOGICAL_START", "HAS_LOGICAL_END"}


def test_the_logical_end_lists_come_from_the_class_tables() -> None:
    for version in ("1.3", "1.4"):
        starts, _ = logical_end_classes("HAS_LOGICAL_START", version)
        ends, _ = logical_end_classes("HAS_LOGICAL_END", version)
        assert set(starts) == {
            "SignalConveyingFunctionSource",
            "ActuatingFunction",
            "FlowInSignalOffPageConnector",
            "ProcessInstrumentationFunction",
            "ProcessSignalGeneratingFunction",
        }
        assert set(ends) == {
            "SignalConveyingFunctionTarget",
            "ActuatingElectricalFunction",
            "ActuatingFunction",
            "FlowOutSignalOffPageConnector",
            "ProcessInstrumentationFunction",
        }
