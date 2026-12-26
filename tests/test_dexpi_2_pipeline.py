"""A DEXPI 2.0 document (label ``2.0``, DEXPI XML) through the whole pipeline after the reader.

The model is built here from the model classes, as the DEXPI 2.0 reader would give it: version
``2.0``, file format ``dexpiXml``, 2.0 class names, references resolved by identifier, no graphics.
It does not use the reader. The tests cover the knowledge graph, which rules run on 2.0 and what
they say (the audit in ``rules/README.md``), the guard that keeps the Proteus layers off a DEXPI XML
file, every exporter, the findings JSON against its schema, the HTML report and the drawing pages.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from lxml import etree

from dexpi_kg import api
from dexpi_kg.config import Configuration, catalogue_rules
from dexpi_kg.drawing import DRAWN_FORMATS, drawing_not_read, render_drawing_page
from dexpi_kg.drawing.page import NO_DIAGRAM_NOTICE, NOT_READ_NOTICE, notice_text
from dexpi_kg.export import GRAPH_EXPORTERS
from dexpi_kg.kg import build_from_read_result, make_build_info
from dexpi_kg.model import (
    Association,
    CanonicalModel,
    DexpiModel,
    DocumentProvenance,
    ElementKey,
    ElementProvenance,
    Equipment,
    MetaData,
    Nozzle,
    PipingNetworkSegment,
    PipingNetworkSystem,
    PipingNode,
    ProcessInstrumentationFunction,
    ReadResult,
    ResolvedReference,
    SegmentConnection,
    SignalConveyingFunction,
)
from dexpi_kg.model.read_result import XsdResult, XsdViolation
from dexpi_kg.readers.coverage import MappingCoverage, RawXmlView
from dexpi_kg.rules import run_rule_engine
from dexpi_kg.rules.registry import default_rule_set
from dexpi_kg.spec.profiles import (
    PROTEUS_VERSIONS,
    TABLE_VERSIONS,
    has_class_tables,
    table_versions,
    version_profile,
)

ROOT = Path(__file__).resolve().parents[1]
FINDINGS_SCHEMA = json.loads(
    (ROOT / "src" / "dexpi_kg" / "schemas" / "findings.schema.json").read_text(encoding="utf-8")
)
FILE = "plant/converted.xml"
#: A few lines of DEXPI XML, so that the file the pipeline sees exists (the reader is replaced).
DEXPI_XML = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Model name="Test" uri="http://example.org/test">\n'
    '  <Object id="EngineeringModel1" type="Core/EngineeringModel"/>\n'
    "</Model>\n"
)


def _document() -> DocumentProvenance:
    return DocumentProvenance(
        source_file=FILE,
        document_key=FILE,
        sha256="0" * 64,
        dexpi_version="2.0",
        file_format="dexpiXml",
    )


def build_model_2_0() -> CanonicalModel:
    """Two equipment with the same tag, two segments (one with one end, one whose target node
    belongs to the wrong item), a process safety function and a signal line with a source only."""
    doc = _document()
    root = ElementKey.for_root("Model")
    k = ElementKey.for_id

    def prov(
        xpath: str, element_id: str | None = None, line: int | None = None
    ) -> ElementProvenance:
        return ElementProvenance(
            document=doc, xpath=xpath, element_id=element_id, line=line, element_type="Object"
        )

    def ref(attribute: Any, value: str, xpath: str) -> ResolvedReference:
        return ResolvedReference(
            attribute=attribute,
            value=value,
            target=k(value),
            form="id" if attribute in ("FromID", "ToID") else None,
            provenance=prov(xpath),
        )

    plant = "/Model[1]/Object[1]/Components[1]/Object[1]"
    entities = (
        MetaData(
            key=k("PlantMetaData1"),
            provenance=prov(f"{plant}/Components[1]/Object[1]", "PlantMetaData1", 5),
            dexpi_class="PlantMetaData",
            drawing_number="D-001",
            drawing_name="Separation",
            revision_number="A",
        ),
        Equipment(
            key=k("Tank1"),
            provenance=prov(f"{plant}/Components[2]/Object[1]", "Tank1", 10),
            dexpi_class="Tank",
            tag_name="T-1",
            persistent_identifier="Tank1",
            nozzles=(k("Nozzle1"),),
        ),
        Nozzle(
            key=k("Nozzle1"),
            provenance=prov(f"{plant}/Components[2]/Object[1]/Components[1]/Object[1]", "Nozzle1"),
            dexpi_class="ProcessNozzle",
            nodes=(k("Nozzle1Node1"),),
        ),
        PipingNode(
            key=k("Nozzle1Node1"),
            provenance=prov(f"{plant}/Components[2]/Object[1]/Components[1]/Object[1]/N[1]"),
            dexpi_class="PipingNode",
        ),
        Equipment(
            key=k("Vessel1"),
            provenance=prov(f"{plant}/Components[2]/Object[2]", "Vessel1", 20),
            dexpi_class="Vessel",
            tag_name="T-1",
            nozzles=(k("Nozzle2"),),
        ),
        Nozzle(
            key=k("Nozzle2"),
            provenance=prov(f"{plant}/Components[2]/Object[2]/Components[1]/Object[1]", "Nozzle2"),
            dexpi_class="ProcessNozzle",
            nodes=(k("Nozzle2Node1"),),
        ),
        PipingNode(
            key=k("Nozzle2Node1"),
            provenance=prov(f"{plant}/Components[2]/Object[2]/Components[1]/Object[1]/N[1]"),
            dexpi_class="PipingNode",
        ),
        PipingNetworkSystem(
            key=k("System1"),
            provenance=prov(f"{plant}/Components[3]/Object[1]", "System1"),
            dexpi_class="PipingNetworkSystem",
            segments=(k("Segment1"), k("Segment2")),
        ),
        PipingNetworkSegment(
            key=k("Segment1"),
            provenance=prov(f"{plant}/Components[3]/Object[1]/Components[1]/Object[1]", "Segment1"),
            dexpi_class="PipingNetworkSegment",
            connection=SegmentConnection(
                provenance=prov(f"{plant}/Components[3]/Object[1]/Components[1]/Object[1]"),
                source_item=ref("FromID", "Nozzle1", "/Model[1]/S1/@SourceItem"),
                source_node=ref("FromNode", "Nozzle1Node1", "/Model[1]/S1/@SourceNode"),
                target_item=ref("ToID", "Nozzle2", "/Model[1]/S1/@TargetItem"),
                # the node of the other nozzle: DEXPI-CONF-025 reports the ownership
                target_node=ref("ToNode", "Nozzle1Node1", "/Model[1]/S1/@TargetNode"),
            ),
        ),
        PipingNetworkSegment(
            key=k("Segment2"),
            provenance=prov(f"{plant}/Components[3]/Object[1]/Components[1]/Object[2]", "Segment2"),
            dexpi_class="PipingNetworkSegment",
            connection=SegmentConnection(
                provenance=prov(f"{plant}/Components[3]/Object[1]/Components[1]/Object[2]"),
                source_item=ref("FromID", "Nozzle2", "/Model[1]/S2/@SourceItem"),
            ),
        ),
        ProcessInstrumentationFunction(
            key=k("Function1"),
            provenance=prov(f"{plant}/Components[4]/Object[1]", "Function1"),
            dexpi_class="ProcessSafetyFunction",
            process_instrumentation_function_number="101",
            signal_conveying_functions=(k("SignalLine1"),),
        ),
        SignalConveyingFunction(
            key=k("SignalLine1"),
            provenance=prov(
                f"{plant}/Components[4]/Object[1]/Components[1]/Object[1]", "SignalLine1"
            ),
            dexpi_class="SignalLineFunction",
            associations=(
                Association(  # a 2.0 reference Source: no association type of its own
                    key=k("SignalLine1").child("References", 1),
                    provenance=prov("/Model[1]/L1/References[1]"),
                    association_type="Source",
                    target=ref("ItemID", "Function1", "/Model[1]/L1/References[1]/@objects"),
                    dexpi_attribute="SignalConveyingFunction.Source",
                    side="forward",
                ),
            ),
        ),
    )
    dexpi_model = DexpiModel(
        key=root,
        provenance=prov("/Model[1]/Object[1]", "EngineeringModel1", 3),
        originating_system="Model Broker",
        originating_system_version="2.11.0",
        export_date="2026-01-01",
        export_time="10:00:00",
        metadata=(k("PlantMetaData1"),),
        plant_items=(k("Tank1"), k("Vessel1"), k("System1"), k("Function1")),
    )
    return CanonicalModel(document=doc, dexpi_model=dexpi_model, entities=entities)


def read_result_2_0(**changes: Any) -> ReadResult:
    model = build_model_2_0()
    result = ReadResult(reader_id="dexpi-xml-2", status="ok", document=model.document, model=model)
    return replace(result, **changes) if changes else result


class _File:
    """What the rule engine needs of an analysed file."""

    def __init__(self, read: ReadResult) -> None:
        self.path = FILE
        self.read = read
        built = build_from_read_result(
            read, make_build_info(build_timestamp=None, config_hash="0" * 64)
        )
        assert built is not None
        self.graph = built.graph


# ------------------------------------------------------------------------------ profiles


def test_the_version_profiles() -> None:
    assert TABLE_VERSIONS == PROTEUS_VERSIONS == ("1.3", "1.4")
    assert table_versions("1.3") == ("1.3", "1.4")
    assert table_versions("1.4") == ("1.4", "1.3")
    assert table_versions("2.0") == ("1.4", "1.3")
    assert table_versions(None) == ("1.3", "1.4")
    assert not has_class_tables("2.0")
    assert has_class_tables("1.4")
    profile = version_profile("2.0")
    assert not profile.proteus
    assert not profile.connection_node_types
    assert profile.table_class_name("ProcessSafetyFunction") == "ProcessInstrumentationFunction"
    assert profile.table_class_name("Tank") == "Tank"
    assert profile.connection_end_terms == ("SourceItem", "TargetItem")
    assert version_profile("9.9") == version_profile(None)
    assert version_profile("1.3").proteus


# ------------------------------------------------------------------------------ graph


def test_the_graph_of_a_2_0_document_says_its_version() -> None:
    graph = _File(read_result_2_0()).graph
    assert {d.dexpi_version for d in graph.documents} == {"2.0"}
    classes = sorted(
        str(graph.properties(iri).get("dexpiClass")) for iri in graph.nodes("Equipment")
    )
    assert classes == ["Tank", "Vessel"]
    assert graph.provenance(next(iter(graph.nodes("Equipment"))))["dexpiVersion"] == "2.0"
    assert graph.nodes("Drawing") == ()


# ------------------------------------------------------------------------------ rules


def _findings(read: ReadResult, config: Configuration | None = None) -> dict[str, list[Any]]:
    run = run_rule_engine([_File(read)], config)
    found: dict[str, list[Any]] = {}
    for finding in run.findings:
        found.setdefault(finding.rule_id, []).append(finding)
    return found


def _raw_view_2_0() -> RawXmlView:
    """The raw-XML view that the DEXPI XML reader gives with the model of ``read_result_2_0``."""
    from dexpi_kg.readers.dexpi_xml.classes import load_class_model

    tree = etree.ElementTree(etree.fromstring(DEXPI_XML.split("\n", 1)[1].encode()))
    return RawXmlView(
        tree=tree,
        id_index={},
        coverage=MappingCoverage(mapped={}, unmapped={}),
        class_model=load_class_model(),
    )


def test_only_the_audited_rules_run_on_a_2_0_file() -> None:
    applies = {r["id"] for r in catalogue_rules() if "2.0" in r["applies_to_versions"]}
    read = read_result_2_0(
        raw_xml=_raw_view_2_0(), xsd=XsdResult(status="validated", schema_version="2.0.1")
    )
    found = _findings(read)
    assert "internal-error" not in found
    assert "layer-skipped" not in found
    assert set(found) - {"layer-skipped"} <= applies
    assert not any(rule.startswith("DEXPI-CONF-0") and rule not in applies for rule in found)


def test_the_2_0_rule_messages_use_the_2_0_terms() -> None:
    found = _findings(read_result_2_0())
    (one_end,) = found["DEXPI-CONF-031"]
    assert one_end.message == "The segment 'Segment2' has SourceItem 'Nozzle2' but no TargetItem."
    assert one_end.evidence["missingEnd"] == "TargetItem"
    (open_end,) = found["DEXPI-CONF-035"]
    assert "no logical end" in open_end.message
    assert "logical start" not in open_end.message
    (duplicate,) = found["DEXPI-CONF-032"]
    assert duplicate.evidence["tagName"] == "T-1"
    vendor = [
        f for f in found["META-FAIR-005"] if f.evidence["property"] == "originatingSystemVendor"
    ]
    assert vendor
    assert vendor[0].message.startswith(
        "EngineeringModel has no OriginatingSystemVendorName attribute"
    )


def test_dexpi_conf_025_checks_only_the_node_owner_in_2_0() -> None:
    found = _findings(read_result_2_0())
    messages = [f.message for f in found["DEXPI-CONF-025"]]
    assert messages == [
        "The node addressed by HAS_TARGET_NODE is not a node (HAS_NODE) of the item addressed by "
        "HAS_TARGET_ITEM."
    ]  # no 'has no Type' finding: a 2.0 node has no Type


def test_dexpi_conf_028_reads_the_1_4_tables_for_2_0_classes() -> None:
    found = _findings(read_result_2_0())
    assert "DEXPI-CONF-028" not in found  # ProcessSafetyFunction is a valid logical start


def test_the_proteus_rules_never_run_on_dexpi_xml_even_if_the_catalogue_said_so() -> None:
    # The raw-xml rules of Proteus XML do not run on a DEXPI XML file even when the catalogue lists
    # '2.0' for them; the xsd layer does (the 2.0 reader validates, decision record 0003, amendment
    # of 2026-12-22), and reports the reader's violations under DEXPI-CONF-001.
    tree = etree.ElementTree(etree.fromstring(DEXPI_XML.split("\n", 1)[1].encode()))
    raw = RawXmlView(tree=tree, id_index={}, coverage=MappingCoverage(mapped={}, unmapped={}))
    read = read_result_2_0(
        raw_xml=raw,
        xsd=XsdResult(
            status="validated", violations=(XsdViolation(line=1, path="/Model", message="bad"),)
        ),
    )
    base = default_rule_set()
    proteus_raw = {
        rule["id"]
        for rule in base.catalogue
        if rule["detection"]["layer"] == "raw-xml" and "2.0" not in rule["applies_to_versions"]
    }
    widened = tuple(
        {**rule, "applies_to_versions": ["1.3", "1.4", "2.0"]}
        if rule["id"] in proteus_raw
        else rule
        for rule in base.catalogue
    )
    run = run_rule_engine([_File(read)], rule_set=replace(base, catalogue=widened))
    assert not [f for f in run.findings if f.rule_id in proteus_raw]
    assert [f.message for f in run.findings if f.rule_id == "DEXPI-CONF-001"] == ["bad"]
    assert not [f for f in run.findings if f.rule_id in {"layer-skipped", "internal-error"}]


def test_the_dexpi_xml_rules_never_run_on_proteus_xml_even_if_the_catalogue_said_so() -> None:
    from dexpi_kg.readers import default_context, read_file

    path = ROOT / "tests/fixtures/rules/DEXPI-CONF-020/positive.xml"
    proteus = _File(read_file(path, default_context(path, path.parent)))
    base = default_rule_set()
    dexpi_xml = {r["id"] for r in base.catalogue if r["applies_to_versions"] == ["2.0"]}
    assert dexpi_xml
    widened = tuple(
        {**rule, "applies_to_versions": ["1.3", "1.4", "2.0"]} if rule["id"] in dexpi_xml else rule
        for rule in base.catalogue
    )
    run = run_rule_engine([proteus], rule_set=replace(base, catalogue=widened))
    assert proteus.read.document is not None
    assert proteus.read.document.dexpi_version in {"1.3", "1.4"}
    assert not [f for f in run.findings if f.rule_id in dexpi_xml]
    assert not [f for f in run.findings if f.rule_id in {"layer-skipped", "internal-error"}]


def test_a_version_without_tables_never_reads_a_table_file() -> None:
    from dexpi_kg.rules.implementations.conformance_model import logical_end_classes

    shown, accepted = logical_end_classes("HAS_LOGICAL_START", "2.0")
    shown_14, _ = logical_end_classes("HAS_LOGICAL_START", "1.4")
    assert shown == shown_14
    assert "ProcessInstrumentationFunction" in accepted


# ------------------------------------------------------------------------------ whole pipeline


@pytest.fixture
def analysed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> api.AnalysisResult:
    source = tmp_path / "in" / FILE
    source.parent.mkdir(parents=True)
    source.write_text(DEXPI_XML, encoding="utf-8")

    def fake_read(path: Path, context: Any) -> ReadResult:
        return read_result_2_0()

    monkeypatch.setattr(api, "read_file", fake_read)
    return api.analyse(tmp_path / "in", environ={})


def test_the_findings_json_of_a_2_0_file_validates(analysed: api.AnalysisResult) -> None:
    report = json.loads(json.dumps(analysed.report))
    jsonschema.Draft202012Validator(FINDINGS_SCHEMA).validate(report)
    assert report["dexpiVersions"] == ["2.0"]
    (record,) = report["files"]
    assert record["dexpiVersion"] == "2.0"
    assert record["fileFormat"] == "dexpiXml"
    assert analysed.exit_code(apply_fail_on=False) == 0  # no internal error


def test_every_output_of_a_2_0_file_is_written(
    analysed: api.AnalysisResult, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    written = {p.relative_to(out).as_posix() for p in api.write_outputs(analysed, out)}
    for name in ("findings.json", "report.html", "graph.html", "drawing.html", "view.html"):
        assert name in written, name
    exporters = {name for name, _write in GRAPH_EXPORTERS}
    assert exporters == {"graphml", "turtle", "neo4j"}
    assert any(n.endswith(".graphml") for n in written)
    assert any(n.endswith(".ttl") for n in written)
    assert any(n.startswith("neo4j/") for n in written)
    turtle = next(out / n for n in written if n.endswith(".ttl")).read_text(encoding="utf-8")
    assert '"2.0"' in turtle
    report_html = (out / "report.html").read_text(encoding="utf-8")
    assert "DEXPI versions found: 2.0." in report_html
    drawing_html = (out / "drawing.html").read_text(encoding="utf-8")
    # the file has no Diagram: its drawing is read (record 0012, amendment 2026-12-20) and empty
    assert NO_DIAGRAM_NOTICE in drawing_html
    assert "No drawing in this file" in drawing_html
    manifest = json.loads((out / "neo4j" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["dexpiVersions"] == ["2.0"]


def test_the_drawing_of_a_file_of_another_serialisation_is_not_read() -> None:
    """Both serialisations of the pipeline are drawn; any other one would get this page."""
    assert {"proteusXml", "dexpiXml"} == DRAWN_FORMATS
    model = drawing_not_read("otherXml")
    assert not model.has_graphics
    assert model.not_read == "otherXml"
    assert notice_text(model) == NOT_READ_NOTICE.format(file_format="otherXml")
    graph = _File(read_result_2_0()).graph
    page = render_drawing_page(model, graph, {"findings": []})
    assert "The graphics of this file are not read, so nothing is drawn." in page
