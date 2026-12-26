"""The DEXPI XML reader on the official DEXPI 2.0.1 Reference P&ID (FR-ING-014).

``tests/fixtures/public/dexpi-2.0.1/reference_pid.xml`` is the reference P&ID of the 2.0.1
specification; its DEXPI 1.3 counterpart is ``dexpi-1.3/C01V04-VER.EX01.xml`` (see
``test_dexpi_xml_equivalence.py``).
"""

from __future__ import annotations

from collections import Counter

import pytest

from conftest import FIXTURES, context_for
from dexpi_kg.model import ReadResult
from dexpi_kg.model.entities import (
    DexpiModel,
    Drawing,
    Equipment,
    MetaData,
    Nozzle,
    PipingNetworkSegment,
    PipingNetworkSystem,
    PipingNode,
)
from dexpi_kg.readers import read_file
from dexpi_kg.readers.coverage import RawXmlView

REFERENCE = FIXTURES / "public" / "dexpi-2.0.1" / "reference_pid.xml"

EXPECTED_KINDS = {
    "PipingNode": 62,
    "Pipe": 29,
    "PipingNetworkSegment": 23,
    "PipingComponent": 19,
    "Nozzle": 19,
    "PipingNetworkSystem": 11,
    "Equipment": 8,
    "Chamber": 8,
    "ActuatingSystemComponent": 6,
    "SignalConveyingFunction": 6,
    "InstrumentationLoopFunction": 4,
    "ProcessInstrumentationFunction": 4,
    "ActuatingSystem": 3,
    "ProcessSignalGeneratingFunction": 3,
    "ActuatingFunction": 3,
    "PipeOffPageConnector": 2,
    "MetaData": 1,
    "Drawing": 1,
}


@pytest.fixture(scope="module")
def result() -> ReadResult:
    return read_file(REFERENCE, context_for(REFERENCE))


def test_reads_ok_and_validates(result: ReadResult) -> None:
    assert result.reader_id == "dexpi-xml-2"
    assert result.status == "ok"
    assert result.findings == ()
    assert result.xsd is not None
    assert result.xsd.status == "validated"
    assert result.xsd.schema_version == "2.0.1"
    assert result.version_note is None
    document = result.document
    assert document is not None
    assert (document.dexpi_version, document.file_format) == ("2.0", "dexpiXml")


def test_model_is_complete_and_consistent(result: ReadResult) -> None:
    model = result.model
    assert model is not None
    assert model.integrity_problems() == []
    assert model.unresolved_references() == ()
    assert dict(Counter(type(e).__name__ for e in model.entities)) == EXPECTED_KINDS


def test_header_from_the_engineering_model(result: ReadResult) -> None:
    assert result.model is not None
    header: DexpiModel = result.model.dexpi_model
    assert header.key.value == "/Model[1]"
    assert header.schema_version == "2.0.1"  # R-02: the exact release
    assert (header.export_date, header.export_time) == ("2026-09-30", "09:00:00")
    assert header.originating_system == "P&ID Toolbox"
    assert header.application is None
    assert header.application_version is None


def test_typed_fields_and_classes(result: ReadResult) -> None:
    model = result.model
    assert model is not None
    tags = sorted(e.tag_name for e in model.of_type(Equipment) if e.tag_name)
    assert "P4711" in tags
    assert "T4750" in tags
    lines = {s.line_number for s in model.of_type(PipingNetworkSystem)}
    assert "47121" in lines
    nozzle_classes = Counter(n.dexpi_class for n in model.of_type(Nozzle))
    assert set(nozzle_classes) <= {"ProcessNozzle", "AccessNozzle", "InstrumentNozzle"}
    assert all(n.dexpi_class_uri for n in model.of_type(Nozzle))
    (metadata,) = model.of_type(MetaData)
    assert metadata.dexpi_class == "PlantMetaData"
    (drawing,) = model.of_type(Drawing)
    assert drawing.drawing_name == "DEXPI Example C01"
    assert all(node.node_index in (1, 2, 3) for node in model.of_type(PipingNode))


def test_every_segment_has_a_resolved_connection(result: ReadResult) -> None:
    model = result.model
    assert model is not None
    for segment in model.of_type(PipingNetworkSegment):
        assert segment.chain, segment.key
        connection = segment.connection
        assert connection is not None
        ends = (connection.source_item, connection.target_item)
        assert any(end is not None for end in ends), segment.key


def test_graphics_and_out_of_scope_are_counted(result: ReadResult) -> None:
    assert sum(result.graphics_counts.values()) > 10_000
    assert result.out_of_scope_counts == {"shapeCatalogue": 2394}
    assert dict(result.mapping_coverage) == {}


def test_raw_view_indexes_the_ids(result: ReadResult) -> None:
    view = result.raw_xml
    assert isinstance(view, RawXmlView)
    assert view.id_index["PlantModel1"][0].get("type") == "Plant/PlantModel"
    assert view.coverage.total > 0
