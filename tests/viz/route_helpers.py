"""A small synthetic plant for the tests of the piping route finder (a plain module).

:func:`plant_xml` writes a DEXPI 1.3 (Proteus 4.1.1) file from a short description of equipment
items with nozzles and of piping network segments, so that every case of the route finder (a route
through components and a tee, a third equipment item in the way, no route, mixed flow direction,
every order evidence value, off page connectors) has its own small file.
"""

# ruff: noqa: E501

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from dexpi_kg.kg import GraphView, build_graph
from dexpi_kg.model import BuildInfo
from dexpi_kg.readers import default_context, read_file
from dexpi_kg.schema import load_schema

SCHEMA = load_schema()
BUILD = BuildInfo(
    analyser_version="0.0.0-test",
    schema_version=SCHEMA.version,
    config_hash="",
    build_timestamp=None,
)
_RDL = "http://sandbox.dexpi.org/rdl/"


@dataclass
class Equipment:
    id: str
    tag: str | None
    nozzles: tuple[str, ...] = ()
    kind: str = "Pump"


@dataclass
class Segment:
    """One piping network segment: ``items`` are ``(id, class, number)`` in file order."""

    id: str
    number: str | None = None
    items: tuple[tuple[str, str, str | None], ...] = ()
    start: str | None = None
    end: str | None = None
    pipe: bool = False
    dual: bool = False
    connectors: tuple[tuple[str, str, str], ...] = ()  # (id, drawing number, connector number)
    system: str = "S"
    pipeline_tag: str | None = None  # generic attribute PipelineTag (not a DEXPI attribute)
    unnamed_drawing: str | None = None  # generic attribute with an empty Name on the connector


@dataclass
class Plant:
    equipment: list[Equipment] = field(default_factory=list)
    segments: list[Segment] = field(default_factory=list)
    line_numbers: dict[str, str] = field(default_factory=dict)  # system -> line number


def _attributes(**values: str | None) -> str:
    rows = [
        f'<GenericAttribute Name="{n}AssignmentClass" AttributeURI="{_RDL}{n}AssignmentClass" '
        f'Format="string" Value="{v}"/>'
        for n, v in values.items()
        if v is not None
    ]
    if not rows:
        return ""
    return f'<GenericAttributes Set="DexpiAttributes" Number="{len(rows)}">{"".join(rows)}</GenericAttributes>'


def _equipment(item: Equipment) -> str:
    nozzles = "".join(
        f'<Nozzle ID="{n}" ComponentClass="Nozzle" '
        'ComponentClassURI="http://data.posccaesar.org/rdl/RDS415214">'
        f'<ConnectionPoints NumPoints="2"><Node ID="{n}-D"/><Node Type="process" ID="{n}-P"/>'
        f"</ConnectionPoints>{_attributes(SubTagName=n.split('-')[-1])}</Nozzle>"
        for n in item.nozzles
    )
    return (
        f'<Equipment ID="{item.id}" ComponentClass="{item.kind}" '
        'ComponentClassURI="http://data.posccaesar.org/rdl/X">'
        f"{_attributes(TagName=item.tag)}{nozzles}</Equipment>"
    )


def _segment(segment: Segment) -> str:
    parts = [_attributes(SegmentNumber=segment.number)]
    if segment.pipeline_tag is not None:
        parts[0] += (
            '<GenericAttributes Set="ExporterAttributes" Number="1">'
            f'<GenericAttribute Name="PipelineTag" Format="string" Value="{segment.pipeline_tag}"/>'
            "</GenericAttributes>"
        )
    if segment.pipe:
        parts.append('<CenterLine NumPoints="0"/>')
    for item_id, cls, number in segment.items:
        parts.append(
            f'<PipingComponent ID="{item_id}" ComponentClass="{cls}" '
            'ComponentClassURI="http://data.posccaesar.org/rdl/Y">'
            f'<ConnectionPoints FlowIn="1" FlowOut="2" NumPoints="3"><Node ID="{item_id}-D"/>'
            f'<Node Type="process" ID="{item_id}-A"/><Node Type="process" ID="{item_id}-B"/>'
            f"</ConnectionPoints>{_attributes(PipingComponentNumber=number)}</PipingComponent>"
        )
    for connector, drawing, number in segment.connectors:
        unnamed = (
            '<GenericAttributes Set="ExporterAttributes" Number="1">'
            f'<GenericAttribute Name="" Format="string" Value="{segment.unnamed_drawing}"/>'
            "</GenericAttributes>"
            if segment.unnamed_drawing
            else ""
        )
        parts.append(
            f'<PipeOffPageConnector ID="{connector}" ComponentClass="FlowOutPipeOffPageConnector" '
            f'ComponentClassURI="{_RDL}FlowOutPipeOffPageConnector">'
            f'<ConnectionPoints FlowIn="1" NumPoints="2"><Node ID="{connector}-D"/>'
            f'<Node Type="process" ID="{connector}-P"/></ConnectionPoints>'
            f"{unnamed}"
            f'<PipeOffPageConnectorReference ID="{connector}-R" '
            'ComponentClass="PipeOffPageConnectorReferenceByNumber" '
            f'ComponentClassURI="{_RDL}PipeOffPageConnectorReferenceByNumber">'
            f"{_attributes(ReferencedConnectorNumber=number, ReferencedDrawingNumber=drawing or None)}"
            "</PipeOffPageConnectorReference></PipeOffPageConnector>"
        )
    if segment.start or segment.end:
        ends = (f'FromID="{segment.start}" FromNode="1" ' if segment.start else "") + (
            f'ToID="{segment.end}" ToNode="1"' if segment.end else ""
        )
        parts.append(f"<Connection {ends.strip()}/>")
    dual = ' DualFlow="true"' if segment.dual else ""
    return (
        f'<PipingNetworkSegment ID="{segment.id}" ComponentClass="PipingNetworkSegment" '
        f'ComponentClassURI="http://data.posccaesar.org/rdl/RDS267704"{dual}>'
        f"{''.join(parts)}</PipingNetworkSegment>"
    )


def plant_xml(plant: Plant) -> str:
    systems: dict[str, list[Segment]] = {}
    for segment in plant.segments:
        systems.setdefault(segment.system, []).append(segment)
    body = "".join(_equipment(e) for e in plant.equipment)
    for name, segments in sorted(systems.items()):
        body += (
            f'<PipingNetworkSystem ID="System-{name}" ComponentClass="PipingNetworkSystem" '
            'ComponentClassURI="http://data.posccaesar.org/rdl/RDS270359">'
            f"{_attributes(LineNumber=plant.line_numbers.get(name))}"
            f"{''.join(_segment(s) for s in segments)}</PipingNetworkSystem>"
        )
    return (
        '<?xml version="1.0" encoding="UTF-8"?><PlantModel>'
        '<PlantInformation Application="Dexpi" ApplicationVersion="1.3" Date="2026-11-06" '
        'Discipline="PID" Is3D="no" OriginatingSystem="Synthetic" OriginatingSystemVendor="tests" '
        'OriginatingSystemVersion="1" SchemaVersion="4.1.1" Time="12:00:00" Units="mm">'
        f"<UnitsOfMeasure/></PlantInformation>{body}</PlantModel>"
    )


def view_of_plant(plant: Plant, directory: Path, name: str = "plant.xml") -> GraphView:
    path = directory / name
    path.write_text(plant_xml(plant), encoding="utf-8")
    result = read_file(path, default_context(path, directory))
    assert result.model is not None
    return build_graph(result.model, BUILD).graph.view()


def segment_evidence(view: GraphView) -> dict[str, Any]:
    """The ``orderEvidence`` of every segment node, by its source element identifier."""
    found = {}
    for node in view.nodes:
        if node.label == "PipingNetworkSegment":
            found[dict(node.provenance)["sourceElementId"]] = dict(node.properties)["orderEvidence"]
    return found


def standard_plant() -> Plant:
    """Pump P-101 to vessel V-101 through a valve and a tee; a branch from the tee to tank T-101.

    ``X-101`` sits between ``P-101`` and ``T-102`` only, ``Z-101`` has a nozzle that is not
    connected, ``E-101`` has no nozzle, and ``W-101`` ends in an off page connector.
    """
    return Plant(
        equipment=[
            Equipment("Pump-1", "P-101", ("P-101-N1", "P-101-N2")),
            Equipment("Vessel-1", "V-101", ("V-101-N1",), kind="Vessel"),
            Equipment("Tank-1", "T-101", ("T-101-N1",), kind="Tank"),
            Equipment("Exch-1", "X-101", ("X-101-N1", "X-101-N2"), kind="HeatExchanger"),
            Equipment("Tank-2", "T-102", ("T-102-N1",), kind="Tank"),
            Equipment("Zero-1", "Z-101", ("Z-101-N1",)),
            Equipment("Empty-1", "E-101", ()),
            Equipment("Pump-2", "W-101", ("W-101-N1",)),
        ],
        segments=[
            Segment(
                "Seg-main",
                "S1",
                items=(("Valve-1", "GlobeValve", "HV 01"), ("Tee-1", "Tee", None)),
                start="P-101-N2",
                end="V-101-N1",
            ),
            Segment("Seg-branch", "S2", start="Tee-1", end="T-101-N1", dual=True, system="B"),
            Segment("Seg-x1", "S3", start="P-101-N1", end="X-101-N1", system="C"),
            Segment("Seg-x2", "S4", start="X-101-N2", end="T-102-N1", system="C"),
            Segment(
                "Seg-off",
                "S5",
                start="W-101-N1",
                connectors=(("Off-1", "DRW-9", "C-7"),),
                system="D",
            ),
        ],
        line_numbers={"S": "L-0101", "B": "L-0102", "C": "L-0103", "D": "L-0104"},
    )
