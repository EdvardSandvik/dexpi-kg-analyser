"""Synthetic sheets for the cause tests: the same plant as DEXPI 1.3 (Proteus) and DEXPI 2.0.1.

Each sheet holds the three patterns that decision record 0013 groups into causes:

- metadata without a revision number and a drawing name (META-FAIR-002), one finding per sheet;
- signal lines without a logical end (DEXPI-CONF-035): one whose open end lies next to the supply
  text ``A/S``, one next to ``HS-70 psig``, and one between a valve body and its actuator with no
  supply text near it (the text ``FO`` is not a supply text);
- piping segments with one end (DEXPI-CONF-031): two with only a start, one with only an end.

The two writers draw the same geometry in the coordinates of their format (Proteus y up, DEXPI XML
y down on a 100 high sheet) and use the same identifiers, without hyphens, which the DEXPI 2.0.1
schema does not admit in an ``id``. The committed copies are in ``tests/fixtures/synthetic-causes/``;
``test_fixtures_are_current`` checks that they equal what this module writes. No public or
industrial content: every name is invented.
"""

from __future__ import annotations

import sys
from pathlib import Path

DRAWINGS = Path(__file__).resolve().parents[1] / "drawing"
if str(DRAWINGS) not in sys.path:  # the DEXPI XML helpers of the drawing tests
    sys.path.insert(0, str(DRAWINGS))

from dexpi_xml_helpers import (  # noqa: E402
    colour_value,
    components,
    data,
    group,
    obj,
    polyline,
    references,
    static,
    string,
    text,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures" / "synthetic-causes"
ORIGIN = ("Synthetic exporter", "dexpi-kg-analyser tests", "3.1")

#: ``(signal line, start point, end point, text near the open end or "", text position)`` in
#: Proteus coordinates (y up); the open end is the end point.
SIGNAL_LINES: tuple[tuple[str, tuple[float, float], tuple[float, float], str], ...] = (
    ("SignalLine_1", (40.0, 60.0), (60.0, 60.0), "A/S"),
    ("SignalLine_2", (40.0, 40.0), (60.0, 40.0), "HS-70 psig"),
    ("SignalLine_3", (40.0, 20.0), (60.0, 20.0), "FO"),
)
#: ``(segment, start item or "", end item or "", start point, end point)``.
SEGMENTS: tuple[tuple[str, str, str, tuple[float, float], tuple[float, float]], ...] = (
    ("Segment_1", "Nozzle_1", "", (100.0, 80.0), (130.0, 80.0)),
    ("Segment_2", "Nozzle_2", "", (100.0, 70.0), (130.0, 70.0)),
    ("Segment_3", "", "Nozzle_3", (100.0, 60.0), (130.0, 60.0)),
)
SHEET_HEIGHT = 100.0
TEXT_HEIGHT = 2.5


def _text_position(end: tuple[float, float]) -> tuple[float, float]:
    """Just beyond the open end, as a drawing tool places a supply text."""
    return (end[0] + 1.0, end[1] - 1.0)


# ------------------------------------------------------------------------------ DEXPI 1.3 (Proteus)

_RDL = "http://sandbox.dexpi.org/rdl/"
#: The class URIs the public DEXPI 1.3 examples use for these classes.
_URIS = {
    "Nozzle": "http://data.posccaesar.org/rdl/RDS415214",
    "PipingNetworkSegment": "http://data.posccaesar.org/rdl/RDS267704",
    "PipingNetworkSystem": "http://data.posccaesar.org/rdl/RDS270359",
    "Tank": "http://data.posccaesar.org/rdl/RDS445139",
}


def _cls(name: str) -> str:
    return f'ComponentClass="{name}" ComponentClassURI="{_URIS.get(name, _RDL + name)}"'


def _centre_line(start: tuple[float, float], end: tuple[float, float]) -> str:
    return (
        '<CenterLine NumPoints="2"><Presentation LineType="0" LineWeight="0.25" R="0" G="0" B="0"/>'
        f'<Coordinate X="{start[0]}" Y="{start[1]}" Z="0"/>'
        f'<Coordinate X="{end[0]}" Y="{end[1]}" Z="0"/></CenterLine>'
    )


def _proteus_text(value: str, at: tuple[float, float]) -> str:
    return (
        f'<Text String="{value}" Font="Arial" Height="{TEXT_HEIGHT}" Width="0" '
        'Justification="LeftBottom"><Presentation LineType="0" LineWeight="0" R="0" G="0" B="0"/>'
        f'<Position><Location X="{at[0]}" Y="{at[1]}" Z="0"/><Axis X="0" Y="0" Z="1"/>'
        '<Reference X="1" Y="0" Z="0"/></Position></Text>'
    )


def proteus_sheet(number: int) -> str:
    """Sheet ``number`` as a DEXPI 1.3 Proteus file."""
    system, vendor, version = ORIGIN
    nozzles = "".join(f'<Nozzle ID="Nozzle_{n}" {_cls("Nozzle")}/>' for n in (1, 2, 3))
    segments = "".join(
        f'<PipingNetworkSegment ID="{name}" {_cls("PipingNetworkSegment")}>'
        + _centre_line(start_point, end_point)
        + "<Connection"
        + (f' FromID="{start}"' if start else "")
        + (f' ToID="{end}"' if end else "")
        + "/></PipingNetworkSegment>"
        for name, start, end, start_point, end_point in SEGMENTS
    )
    lines = "".join(
        f'<InformationFlow ID="{name}" {_cls("SignalLineFunction")}>'
        '<Association Type="has logical start" ItemID="PIF_1"/>'
        + f'<Label ID="{name}-Label" {_cls("Label")}>'
        + _proteus_text(label, _text_position(end))
        + "</Label>"
        + _centre_line(start, end)
        + "</InformationFlow>"
        for name, start, end, label in SIGNAL_LINES
    )
    inverse = "".join(
        f'<Association Type="is logical start of" ItemID="{name}"/>' for name, *_ in SIGNAL_LINES
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f"<!-- Synthetic DEXPI 1.3 sheet {number} for the cause tests "
        "(tests/causes/cause_sheets.py). -->\n"
        "<PlantModel>"
        '<PlantInformation Application="Dexpi" ApplicationVersion="1.3" Date="2026-12-22" '
        f'Discipline="PID" Is3D="no" OriginatingSystem="{system}" '
        f'OriginatingSystemVendor="{vendor}" OriginatingSystemVersion="{version}" '
        'SchemaVersion="4.1.1" Time="12:00:00" Units="mm"><UnitsOfMeasure/></PlantInformation>'
        f'<MetaData ID="MetaData-1" {_cls("MetaData")}>'
        '<GenericAttributes Set="DexpiAttributes" Number="1">'
        '<GenericAttribute Name="DrawingNumberAssignmentClass" '
        f'AttributeURI="{_RDL}DrawingNumberAssignmentClass" Format="string" '
        f'Value="SYN-{number:03d}"/></GenericAttributes></MetaData>'
        f'<Drawing Name="SYN-{number:03d}" Type="PID">'
        '<Presentation LineType="0" LineWeight="0" R="1" G="1" B="1"/>'
        f'<Extent><Min X="0" Y="0" Z="0"/><Max X="200" Y="{SHEET_HEIGHT}" Z="0"/></Extent>'
        "</Drawing>"
        f'<Equipment ID="Tank_1" {_cls("Tank")}>{nozzles}</Equipment>'
        f'<PipingNetworkSystem ID="PipingSystem_1" {_cls("PipingNetworkSystem")}>'
        f"{segments}</PipingNetworkSystem>"
        f'<ProcessInstrumentationFunction ID="PIF_1" {_cls("ProcessInstrumentationFunction")}>'
        f"{inverse}{lines}</ProcessInstrumentationFunction>"
        "</PlantModel>\n"
    )


# ----------------------------------------------------------------------------- DEXPI 2.0.1 (XML)


def _down(point: tuple[float, float]) -> tuple[float, float]:
    """A Proteus point (y up) in DEXPI XML coordinates (y down)."""
    return (point[0], SHEET_HEIGHT - point[1])


def dexpi_xml_sheet(number: int) -> str:
    """Sheet ``number`` as a DEXPI 2.0.1 DEXPI XML file."""
    system, vendor, version = ORIGIN
    nozzles = components(
        "Nozzles",
        *(
            obj(
                "Plant/ProcessEquipment.ProcessNozzle",
                components("Nodes", obj("Plant/Piping.PipingNode", "", f"Node_{n}")),
                f"Nozzle_{n}",
            )
            for n in (1, 2, 3)
        ),
    )
    tank = obj("Plant/ProcessEquipment.Tank", nozzles + data("TagName", string("T1")), "Tank_1")
    segments = components(
        "Segments",
        *(
            obj(
                "Plant/Piping.PipingNetworkSegment",
                (references("SourceItem", start) if start else "")
                + (references("TargetItem", end) if end else ""),
                name,
            )
            for name, start, end, _, _ in SEGMENTS
        ),
    )
    system_xml = obj("Plant/Piping.PipingNetworkSystem", segments, "PipingSystem_1")
    lines = components(
        "SignalConveyingFunctions",
        *(
            obj("Plant/Instrumentation.SignalLineFunction", references("Source", "PIF_1"), name)
            for name, *_ in SIGNAL_LINES
        ),
    )
    pif = obj("Plant/Instrumentation.ProcessInstrumentationFunction", lines, "PIF_1")
    metadata = components(
        "MetaData",
        obj(
            "Plant/Diagram.PlantMetaData",
            data("DrawingNumber", string(f"SYN-{number:03d}")),
            "PlantMetaData_1",
        ),
    )
    plant = obj(
        "Plant/PlantModel",
        metadata
        + components("PipingNetworkSystems", system_xml)
        + components("ProcessInstrumentationFunctions", pif)
        + components("TaggedPlantItems", tank),
        "PlantModel1",
    )
    groups = "".join(
        group(name, static(polyline(_down(start_point), _down(end_point))))
        for name, _, _, start_point, end_point in SEGMENTS
    ) + "".join(
        group(
            name,
            static(polyline(_down(start), _down(end)), text(label, *_down(_text_position(end)))),
        )
        for name, start, end, label in SIGNAL_LINES
    )
    diagram = components(
        "Diagram",
        obj(
            "Core/Diagram.Diagram",
            data("BackgroundColor", colour_value(255, 255, 255))
            + components("Groups", groups)
            + data("MaxX", "<Double>200</Double>")
            + data("MaxY", f"<Double>{SHEET_HEIGHT}</Double>")
            + data("MinX", "<Double>0</Double>")
            + data("MinY", "<Double>0</Double>")
            + data("Name", string(f"SYN-{number:03d}"))
            + references("Represents", "PlantModel1"),
        ),
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f"<!-- Synthetic DEXPI 2.0.1 sheet {number} for the cause tests "
        "(tests/causes/cause_sheets.py). -->\n"
        f'<Model name="synthetic_causes_{number}" uri="http://example.org/synthetic-causes">'
        '<Import prefix="Core" source="https://data.dexpi.org/models/2.0.1/Core.xml"/>'
        '<Import prefix="Plant" source="https://data.dexpi.org/models/2.0.1/Plant.xml"/>'
        '<Object type="Core/EngineeringModel">'
        + components("ConceptualModel", plant)
        + diagram
        + data("ExportDateTime", "<DateTime>2026-12-22T12:00:00</DateTime>")
        + data("OriginatingSystemName", string(system))
        + data("OriginatingSystemVendorName", string(vendor))
        + data("OriginatingSystemVersion", string(version))
        + "</Object></Model>\n"
    )


def write_all(folder: Path) -> list[Path]:
    """Write sheets 1 and 2 in both versions below ``folder``; return the paths."""
    written = []
    for number in (1, 2):
        for sub, name, content in (
            ("dexpi-1.3", f"sheet-{number}.xml", proteus_sheet(number)),
            ("dexpi-2.0.1", f"sheet-{number}.xml", dexpi_xml_sheet(number)),
        ):
            path = folder / sub / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            written.append(path)
    return written


if __name__ == "__main__":  # pragma: no cover - maintenance: regenerate the committed copies
    for path in write_all(FIXTURES):
        print(path.relative_to(ROOT))
