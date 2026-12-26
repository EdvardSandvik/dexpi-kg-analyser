"""The ``dexpi-kg`` command end to end on the DEXPI 2.0.1 Reference P&ID (FR-ING-014)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from conftest import FIXTURES
from dexpi_kg.cli import main

REFERENCE = FIXTURES / "public" / "dexpi-2.0.1" / "reference_pid.xml"


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)


def test_analyse_reads_and_exports_the_reference_pid(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    code = main(["analyse", str(REFERENCE), "--out", str(out), "--no-timestamp"])
    assert code == 0, capsys.readouterr().err
    for name in ("findings.json", "report.html", "kg.ttl", "kg.graphml", "graph.html"):
        assert (out / name).is_file(), name
    assert (out / "neo4j").is_dir()
    report = json.loads((out / "findings.json").read_text(encoding="utf-8"))
    assert report["dexpiVersions"] == ["2.0"]
    (entry,) = report["files"]
    assert (entry["dexpiVersion"], entry["fileFormat"]) == ("2.0", "dexpiXml")
    assert (entry["readerStatus"], entry["xsd"], entry["xsdViolationCount"]) == (
        "ok",
        "validated",
        0,
    )
    coverage = entry["mappingCoverage"]
    assert coverage["unmapped"] == 0
    assert coverage["graphics"] > 0
    assert coverage["outOfScopeElements"] == {"shapeCatalogue": 2394}
    assert not [f for f in report["findings"] if f["severity"] == "critical"]
    turtle = (out / "kg.ttl").read_text(encoding="utf-8")
    assert "CONNECTED_TO" in turtle or "connectedTo" in turtle


def test_build_kg_on_the_reference_pid(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    out = tmp_path / "kg"
    assert main(["build-kg", str(REFERENCE), "--out", str(out), "--no-timestamp"]) == 0
    assert (out / "kg.ttl").is_file()
    capsys.readouterr()
