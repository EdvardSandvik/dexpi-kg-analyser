"""A hand-built canonical model shaped like the public example E06 plus instrumentation.

It is what a reader would produce for: a pump with a chamber and a nozzle, a heat exchanger with a
nozzle, one piping network system with one segment (pipe, valve, pipe) from the pump nozzle to the
heat-exchanger nozzle, and one process instrumentation function whose signal generating function
senses on the valve. Since schema 0.2.0 it also has signal nodes, a signal line with its own
Proteus connection from the function to the actuator, and an actuating system whose valve reference
refers to the valve. One association target, one node index and one flow index are unresolved.
"""

from __future__ import annotations

import pytest

from dexpi_kg.model import (
    ActuatingSystem,
    ActuatingSystemComponent,
    Association,
    CanonicalModel,
    Chamber,
    DexpiModel,
    DocumentProvenance,
    ElementKey,
    ElementProvenance,
    Equipment,
    GenericAttribute,
    MetaData,
    Nozzle,
    Pipe,
    PipingComponent,
    PipingNetworkSegment,
    PipingNetworkSystem,
    PipingNode,
    ProcessInstrumentationFunction,
    ProcessSignalGeneratingFunction,
    ResolvedReference,
    SegmentConnection,
    SignalConveyingFunction,
    SignalNode,
    UnresolvedReference,
)

SHA = "0" * 64


def document(version: str = "1.3") -> DocumentProvenance:
    return DocumentProvenance(
        source_file="plant/E06.xml",
        document_key="plant/E06.xml",
        sha256=SHA,
        dexpi_version=version,  # type: ignore[arg-type]
        file_format="proteusXml",
    )


def build_model(version: str = "1.3") -> CanonicalModel:
    doc = document(version)
    root = ElementKey.for_root("PlantModel")

    def prov(
        xpath: str, element_id: str | None = None, line: int | None = None
    ) -> ElementProvenance:
        return ElementProvenance(
            document=doc,
            xpath=xpath,
            element_id=element_id,
            line=line,
            element_type=xpath.rsplit("/", 1)[-1].split("[")[0],
        )

    k = ElementKey.for_id
    pump_x = "/PlantModel[1]/Equipment[1]"
    hx_x = "/PlantModel[1]/Equipment[2]"
    sys_x = "/PlantModel[1]/PipingNetworkSystem[1]"
    seg_x = f"{sys_x}/PipingNetworkSegment[1]"
    pif_x = "/PlantModel[1]/ProcessInstrumentationFunction[1]"
    as_x = "/PlantModel[1]/ActuatingSystem[1]"

    entities = (
        MetaData(
            key=root.child("MetaData", 1),
            provenance=prov("/PlantModel[1]/MetaData[1]", line=5),
            drawing_number="D-001",
        ),
        Equipment(
            key=k("Pump-1"),
            provenance=prov(pump_x, "Pump-1", 10),
            dexpi_class="CentrifugalPump",
            dexpi_class_uri="http://data.posccaesar.org/rdl/RDS416834",
            tag_name="P-101",
            generic_attributes=(
                GenericAttribute(
                    set_name="DexpiAttributes",
                    name="TagNameAssignmentClass",
                    value="P-101",
                    format="string",
                ),
                GenericAttribute(set_name="DexpiAttributes", name="NominalPower", value=None),
            ),
            nozzles=(k("Nozzle-1"),),
            chambers=(k("Chamber-1"),),
        ),
        Chamber(key=k("Chamber-1"), provenance=prov(f"{pump_x}/Equipment[1]", "Chamber-1")),
        Nozzle(
            key=k("Nozzle-1"),
            provenance=prov(f"{pump_x}/Nozzle[1]", "Nozzle-1"),
            sub_tag_name="N1",
            nodes=(k("Nozzle-1-node1"),),
            flow_out=ResolvedReference(
                attribute="FlowOut",
                value="1",
                target=k("Nozzle-1-node1"),
                provenance=prov(f"{pump_x}/Nozzle[1]/ConnectionPoints[1]/@FlowOut"),
            ),
        ),
        PipingNode(
            key=k("Nozzle-1-node1"),
            provenance=prov(f"{pump_x}/Nozzle[1]/ConnectionPoints[1]/Node[2]", "Nozzle-1-node1"),
            node_index=1,
            node_type="process",
        ),
        Equipment(
            key=k("HX-1"),
            provenance=prov(hx_x, "HX-1"),
            dexpi_class="PlateHeatExchanger",
            nozzles=(k("Nozzle-2"),),
        ),
        Nozzle(
            key=k("Nozzle-2"),
            provenance=prov(f"{hx_x}/Nozzle[1]", "Nozzle-2"),
            nodes=(k("Nozzle-2-node1"),),
            flow_in=UnresolvedReference(
                key=k("Nozzle-2").child("ConnectionPoints", 1).attribute("FlowIn"),
                attribute="FlowIn",
                value="7",
                reason="indexOutOfRange",
                provenance=prov(f"{hx_x}/Nozzle[1]/ConnectionPoints[1]/@FlowIn"),
            ),
        ),
        PipingNode(
            key=k("Nozzle-2-node1"),
            provenance=prov(f"{hx_x}/Nozzle[1]/ConnectionPoints[1]/Node[2]", "Nozzle-2-node1"),
            node_index=1,
            node_type="process",
        ),
        PipingNetworkSystem(
            key=k("PNS-1"),
            provenance=prov(sys_x, "PNS-1"),
            line_number="L-1",
            segments=(k("Seg-1"),),
        ),
        PipingNetworkSegment(
            key=k("Seg-1"),
            provenance=prov(seg_x, "Seg-1"),
            dual_flow=False,
            chain=(
                k("Seg-1").child("CenterLine", 1),
                k("Valve-1"),
                k("Seg-1").child("CenterLine", 2),
            ),
            connection=SegmentConnection(
                provenance=prov(f"{seg_x}/Connection[1]"),
                source_item=ResolvedReference(
                    attribute="FromID",
                    value="Nozzle-1",
                    target=k("Nozzle-1"),
                    form="id",
                    provenance=prov(f"{seg_x}/Connection[1]/@FromID"),
                ),
                source_node=ResolvedReference(
                    attribute="FromNode",
                    value="1",
                    target=k("Nozzle-1-node1"),
                    provenance=prov(f"{seg_x}/Connection[1]/@FromNode"),
                ),
                target_item=ResolvedReference(
                    attribute="ToID",
                    value="Nozzle-2",
                    target=k("Nozzle-2"),
                    form="id",
                    provenance=prov(f"{seg_x}/Connection[1]/@ToID"),
                ),
                target_node=UnresolvedReference(
                    key=k("Seg-1").child("Connection", 1).attribute("ToNode"),
                    attribute="ToNode",
                    value="99",
                    reason="indexOutOfRange",
                    provenance=prov(f"{seg_x}/Connection[1]/@ToNode"),
                ),
            ),
        ),
        Pipe(key=k("Seg-1").child("CenterLine", 1), provenance=prov(f"{seg_x}/CenterLine[1]")),
        PipingComponent(
            key=k("Valve-1"),
            provenance=prov(f"{seg_x}/PipingComponent[1]", "Valve-1"),
            dexpi_class="GlobeValve",
            piping_component_number="V-1",
        ),
        Pipe(key=k("Seg-1").child("CenterLine", 2), provenance=prov(f"{seg_x}/CenterLine[2]")),
        ProcessInstrumentationFunction(
            key=k("PIF-1"),
            provenance=prov(pif_x, "PIF-1"),
            process_instrumentation_function_number="101",
            signal_generating_functions=(k("PSGF-1"),),
            signal_conveying_functions=(k("SCF-1"),),
            nodes=(k("PIF-1-signal1"),),
        ),
        SignalNode(
            key=k("PIF-1-signal1"),
            provenance=prov(f"{pif_x}/ConnectionPoints[1]/Node[2]", "PIF-1-signal1"),
            node_index=1,
            node_type="signal",
        ),
        ProcessSignalGeneratingFunction(
            key=k("PSGF-1"),
            provenance=prov(f"{pif_x}/ProcessSignalGeneratingFunction[1]", "PSGF-1"),
            associations=(
                Association(
                    key=k("PSGF-1").child("Association", 1),
                    provenance=prov(f"{pif_x}/ProcessSignalGeneratingFunction[1]/Association[1]"),
                    association_type="is located in",
                    target=ResolvedReference(
                        attribute="ItemID",
                        value="Valve-1",
                        target=k("Valve-1"),
                        provenance=prov(
                            f"{pif_x}/ProcessSignalGeneratingFunction[1]/Association[1]/@ItemID"
                        ),
                    ),
                    dexpi_attribute="ProcessSignalGeneratingFunction.SensingLocation",
                    side="forward",
                ),
                Association(
                    key=k("PSGF-1").child("Association", 2),
                    provenance=prov(f"{pif_x}/ProcessSignalGeneratingFunction[1]/Association[2]"),
                    association_type="is fulfilled by",
                    target=UnresolvedReference(
                        key=k("PSGF-1").child("Association", 2).attribute("ItemID"),
                        attribute="ItemID",
                        value="MS-9",
                        reason="notFound",
                        provenance=prov(
                            f"{pif_x}/ProcessSignalGeneratingFunction[1]/Association[2]/@ItemID"
                        ),
                    ),
                ),
            ),
        ),
        SignalConveyingFunction(
            key=k("SCF-1"),
            provenance=prov(f"{pif_x}/InformationFlow[1]", "SCF-1"),
            dexpi_class="SignalLineFunction",
            connection=SegmentConnection(
                provenance=prov(f"{pif_x}/InformationFlow[1]/Connection[1]"),
                source_item=ResolvedReference(
                    attribute="FromID",
                    value="PIF-1",
                    target=k("PIF-1"),
                    form="id",
                    provenance=prov(f"{pif_x}/InformationFlow[1]/Connection[1]/@FromID"),
                ),
                source_node=ResolvedReference(
                    attribute="FromNode",
                    value="1",
                    target=k("PIF-1-signal1"),
                    provenance=prov(f"{pif_x}/InformationFlow[1]/Connection[1]/@FromNode"),
                ),
                target_item=ResolvedReference(
                    attribute="ToID",
                    value="Actuator-1",
                    target=k("Actuator-1"),
                    form="id",
                    provenance=prov(f"{pif_x}/InformationFlow[1]/Connection[1]/@ToID"),
                ),
                target_node=ResolvedReference(
                    attribute="ToNode",
                    value="1",
                    target=k("Actuator-1-signal1"),
                    provenance=prov(f"{pif_x}/InformationFlow[1]/Connection[1]/@ToNode"),
                ),
            ),
        ),
        ActuatingSystem(
            key=k("AS-1"),
            provenance=prov(as_x, "AS-1"),
            components=(k("Actuator-1"), k("ValveRef-1")),
        ),
        ActuatingSystemComponent(
            key=k("Actuator-1"),
            provenance=prov(f"{as_x}/ActuatingSystemComponent[1]", "Actuator-1"),
            dexpi_class="ControlledActuator",
            nodes=(k("Actuator-1-signal1"),),
        ),
        SignalNode(
            key=k("Actuator-1-signal1"),
            provenance=prov(
                f"{as_x}/ActuatingSystemComponent[1]/ConnectionPoints[1]/Node[2]",
                "Actuator-1-signal1",
            ),
            node_index=1,
            node_type="signal",
        ),
        ActuatingSystemComponent(
            key=k("ValveRef-1"),
            provenance=prov(f"{as_x}/ActuatingSystemComponent[2]", "ValveRef-1"),
            dexpi_class="OperatedValveReference",
            associations=(
                Association(
                    key=k("ValveRef-1").child("Association", 1),
                    provenance=prov(f"{as_x}/ActuatingSystemComponent[2]/Association[1]"),
                    association_type="refers to",
                    target=ResolvedReference(
                        attribute="ItemID",
                        value="Valve-1",
                        target=k("Valve-1"),
                        provenance=prov(
                            f"{as_x}/ActuatingSystemComponent[2]/Association[1]/@ItemID"
                        ),
                    ),
                    dexpi_attribute="OperatedValveReference.Valve",
                    side="forward",
                ),
            ),
        ),
    )
    dexpi_model = DexpiModel(
        key=root,
        provenance=prov("/PlantModel[1]", line=2),
        application="Dexpi",
        application_version="1.3.1" if version == "1.3" else "1.4",
        schema_version="4.1.1" if version == "1.3" else "4.2",
        is3d="no",
        metadata=(root.child("MetaData", 1),),
        plant_items=(k("Pump-1"), k("HX-1"), k("PNS-1"), k("PIF-1"), k("AS-1")),
    )
    return CanonicalModel(document=doc, dexpi_model=dexpi_model, entities=entities)


@pytest.fixture
def model() -> CanonicalModel:
    return build_model()
