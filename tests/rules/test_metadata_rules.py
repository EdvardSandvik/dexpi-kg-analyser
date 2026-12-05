"""Behaviour of the category E rules beyond their fixture pairs."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from rules_support import ROOT, configuration_for, load_fixture, load_kg_fixture

from dexpi_kg.config import ConfigurationError
from dexpi_kg.rules import run_rules

FIXTURES = ROOT / "tests" / "fixtures" / "rules"


def _run(rule_id: str, fixture: str, extra: dict[str, Any] | None = None) -> list[Any]:
    config = configuration_for(rule_id, extra)
    findings = run_rules(load_fixture(FIXTURES / rule_id / fixture), config)
    return [f for f in findings if f.rule_id == rule_id]


def _edited(tmp_path: Path, rule_id: str, fixture: str, edit: dict[str, Any]) -> Path:
    data = json.loads((FIXTURES / rule_id / fixture).read_text(encoding="utf-8"))
    data.update(edit)
    path = tmp_path / fixture
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def _run_path(rule_id: str, path: Path, extra: dict[str, Any] | None = None) -> list[Any]:
    findings = run_rules(load_fixture(path), configuration_for(rule_id, extra))
    return [f for f in findings if f.rule_id == rule_id]


def test_provenance_rule_is_silent_on_harness_graphs_that_carry_the_configured_timestamp() -> None:
    # The harness builds its graphs with a timestamp, as the configuration enables timestamps.
    assert _run("META-FAIR-008", "negative.kg.json", {"output": {"timestamp": True}}) == []


def test_provenance_rule_reports_the_missing_build_timestamp_when_timestamps_are_enabled() -> None:
    path = FIXTURES / "META-FAIR-008" / "negative.kg.json"
    files = [load_kg_fixture(path, build_timestamp=None)]  # a graph that disagrees with the config
    findings = run_rules(files, configuration_for("META-FAIR-008", {"output": {"timestamp": True}}))
    findings = [f for f in findings if f.rule_id == "META-FAIR-008"]
    assert len(findings) == 3
    assert all(f.evidence["missingProperties"] == ("buildTimestamp",) for f in findings)


def test_provenance_rule_ignores_the_build_timestamp_when_timestamps_are_disabled() -> None:
    path = FIXTURES / "META-FAIR-008" / "negative.kg.json"
    files = [load_kg_fixture(path, build_timestamp=None)]
    off = configuration_for("META-FAIR-008", {"output": {"timestamp": False}})
    assert [f for f in run_rules(files, off) if f.rule_id == "META-FAIR-008"] == []


def test_future_export_date_cannot_fire_without_a_reference_time() -> None:
    # No parameter and no build timestamp in the graph: the rule is skipped, wall clock unused.
    path = FIXTURES / "META-FAIR-006" / "positive.kg.json"
    files = [load_kg_fixture(path, build_timestamp=None)]
    findings = run_rules(files, configuration_for("META-FAIR-006"))
    assert [f for f in findings if f.rule_id == "META-FAIR-006"] == []


def test_future_export_date_falls_back_to_the_build_timestamp() -> None:
    # The harness timestamp is 2026-01-01; the positive fixture exports in 2030.
    assert len(_run("META-FAIR-006", "positive.kg.json")) == 1
    assert _run("META-FAIR-006", "negative.kg.json") == []


@pytest.mark.parametrize("bad", ["yesterday", "2030-13-45", ""])
def test_an_invalid_reference_time_is_a_configuration_error(bad: str) -> None:
    with pytest.raises(ConfigurationError, match="reference_time"):
        configuration_for(
            "META-FAIR-006", {"rules": {"parameters": {"META-FAIR-006": {"reference_time": bad}}}}
        )


def test_an_invalid_reference_time_is_refused_by_the_engine_too() -> None:
    config = configuration_for("META-FAIR-006")
    bad = replace(
        config,
        rules=replace(config.rules, parameters={"META-FAIR-006": {"reference_time": "yesterday"}}),
    )
    with pytest.raises(ConfigurationError, match="reference_time"):
        run_rules(load_fixture(FIXTURES / "META-FAIR-006" / "positive.kg.json"), bad)


def test_the_licence_rule_checks_the_tool_licence_and_a_configured_data_licence(
    tmp_path: Path,
) -> None:
    def run(edit: dict[str, Any]) -> list[Any]:
        return _run_path("META-FAIR-010", _edited(tmp_path, "META-FAIR-010", "negative.json", edit))

    assert run({}) == []  # default: the tool licence is stated, no data licence is configured
    assert run({"dataLicense": "CC-BY-4.0"}) == []
    assert [f.evidence["missingItem"] for f in run({"toolLicense": ""})] == ["toolLicense"]
    assert [f.evidence["missingItem"] for f in run({"dataLicense": " "})] == ["dataLicense"]
    both = run({"toolLicense": "", "dataLicense": ""})
    assert sorted(f.evidence["missingItem"] for f in both) == ["dataLicense", "toolLicense"]


def test_the_default_run_metadata_carries_the_tool_licence_and_is_silent_for_the_rule() -> None:
    files = load_fixture(FIXTURES / "KG-STRUCT-009" / "negative.kg.json")
    findings = run_rules(files, configuration_for("META-FAIR-010"))
    assert [f for f in findings if f.rule_id == "META-FAIR-010"] == []


def test_a_system_name_without_vendor_and_version_is_the_known_deviation_kd_6(
    tmp_path: Path,
) -> None:
    path = _edited(tmp_path, "META-FAIR-005", "positive.kg.json", {})
    data = json.loads(path.read_text(encoding="utf-8"))
    for node in data["nodes"]:
        if node["label"] == "DexpiModel":
            node["properties"] = {"originatingSystem": "DEXPI Test Case"}
    path.write_text(json.dumps(data), encoding="utf-8")
    findings = _run_path("META-FAIR-005", path)
    assert [f.evidence["property"] for f in findings] == [
        "originatingSystemVendor",
        "originatingSystemVersion",
    ]
    assert {f.evidence["knownDeviation"] for f in findings} == {"KD-6"}
    # the packaged positive fixture names no system: an ordinary gap, no known deviation
    assert all(
        "knownDeviation" not in f.evidence for f in _run("META-FAIR-005", "positive.kg.json")
    )


def test_future_export_date_uses_the_parameter_and_the_time_of_day() -> None:
    config = {
        "rules": {"parameters": {"META-FAIR-006": {"reference_time": "2030-06-01T12:00:01Z"}}}
    }
    assert _run("META-FAIR-006", "positive.kg.json", config) == []
    config = {
        "rules": {"parameters": {"META-FAIR-006": {"reference_time": "2030-06-01T11:59:59Z"}}}
    }
    assert len(_run("META-FAIR-006", "positive.kg.json", config)) == 1


def test_drawing_identification_items_are_a_parameter() -> None:
    config = {"rules": {"parameters": {"META-FAIR-002": {"required_items": ["drawingNumber"]}}}}
    assert _run("META-FAIR-002", "positive.kg.json", config) == []
    config = {"rules": {"parameters": {"META-FAIR-002": {"required_items": ["projectName"]}}}}
    assert len(_run("META-FAIR-002", "positive.kg.json", config)) == 1


@pytest.mark.parametrize(
    ("text", "fires"),
    [
        ("2021-03-12", False),
        ("2021-03-12T10:15:00Z", False),
        ("2021-03-12T10:15:00+01:00", False),
        ("12/03/2021", True),
        ("", True),
    ],
)
def test_creation_date_parse(tmp_path: Path, text: str, fires: bool) -> None:
    data = json.loads((FIXTURES / "META-FAIR-003" / "positive.kg.json").read_text(encoding="utf-8"))
    for node in data["nodes"]:
        if node["label"] == "MetaData":
            node["properties"]["creationDateRepresentation"] = text
    path = tmp_path / "META-FAIR-003" / "variant.kg.json"
    path.parent.mkdir()
    path.write_text(json.dumps(data), encoding="utf-8")
    assert bool(_run_path("META-FAIR-003", path)) is fires


def test_metadata_rules_do_not_fire_without_a_metadata_node() -> None:
    for rule_id in ("META-FAIR-002", "META-FAIR-003"):
        assert _run(rule_id, "positive.kg.json") != []
    # META-FAIR-001's positive fixture has no MetaData node: the dependent rules stay silent.
    config = configuration_for("META-FAIR-002")
    findings = run_rules(load_fixture(FIXTURES / "META-FAIR-001" / "positive.kg.json"), config)
    assert [f for f in findings if f.rule_id == "META-FAIR-002"] == []


def test_version_metadata_rule_reports_one_finding_per_missing_item() -> None:
    findings = _run("META-FAIR-011", "positive.json")
    assert [f.evidence["missingItem"] for f in findings] == ["analyserVersion", "dexpiVersions"]


def test_dataset_description_expects_dates_only_while_timestamps_are_enabled() -> None:
    off = {"output": {"timestamp": False}}
    findings = _run("META-FAIR-013", "positive.ttl", off)
    assert [f.evidence["missingItems"] for f in findings] == [("description", "creator")]


def _dataset_variant(folder: Path, drop: tuple[str, ...]) -> Path:
    """The negative META-FAIR-013 fixture without the given ``dcterms`` lines, as a ``.ttl`` file
    with the same file name (``variant.ttl``) wherever ``folder`` is."""
    lines = (FIXTURES / "META-FAIR-013" / "negative.ttl").read_text(encoding="utf-8").splitlines()
    kept = [line for line in lines if not any(f"dcterms:{name} " in line for name in drop)]
    text = "\n".join(kept).rstrip(" ;.\n") + " .\n"
    path = folder / "META-FAIR-013" / "variant.ttl"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_dataset_description_with_exactly_one_missing_item_gives_one_finding(
    tmp_path: Path,
) -> None:
    findings = _run_path("META-FAIR-013", _dataset_variant(tmp_path, ("description",)))
    assert len(findings) == 1
    assert findings[0].evidence["missingItems"] == ("description",)
    assert findings[0].message == (
        "The dataset declaration is incomplete: the dataset <https://w3id.org/dexpi-kg/id/dataset> "
        "has no description (dcterms:description)."
    )


def test_dataset_description_lists_the_missing_items_in_a_fixed_order(tmp_path: Path) -> None:
    # The dcterms lines of the fixture are removed in the reverse order of the message.
    findings = _run_path(
        "META-FAIR-013", _dataset_variant(tmp_path, ("issued", "creator", "description"))
    )
    assert len(findings) == 1
    message = findings[0].message
    positions = [
        message.index(f"no {label} (")
        for label in ("description", "creator or publisher", "issued or modified date")
    ]
    assert positions == sorted(positions)
    assert findings[0].evidence["missingItems"] == ("description", "creator", "issued")


def test_dataset_description_finding_identifier_does_not_depend_on_the_missing_items(
    tmp_path: Path,
) -> None:
    from dexpi_kg.export.findings import base_finding_id

    identifiers = set()
    for number, drop in enumerate((("description",), ("creator",), ("description", "issued"))):
        findings = _run_path("META-FAIR-013", _dataset_variant(tmp_path / str(number), drop))
        assert len(findings) == 1
        assert findings[0].location.to_json() == {"file": "variant.ttl"}
        identifiers.add(base_finding_id(findings[0]))
    assert len(identifiers) == 1


def test_generating_activity_expects_start_time_only_while_timestamps_are_enabled(
    tmp_path: Path,
) -> None:
    text = (FIXTURES / "META-FAIR-009" / "negative.ttl").read_text(encoding="utf-8")
    path = tmp_path / "META-FAIR-009" / "no_start.ttl"
    path.parent.mkdir()
    path.write_text(
        "\n".join(line for line in text.splitlines() if "startedAtTime" not in line).replace(
            "prov:wasAssociatedWith id:agent ;", "prov:wasAssociatedWith id:agent .\n#"
        ),
        encoding="utf-8",
    )
    assert len(_run_path("META-FAIR-009", path)) == 1
    assert _run_path("META-FAIR-009", path, {"output": {"timestamp": False}}) == []


def test_no_metadata_message_without_a_drawing_name(tmp_path: Path) -> None:
    """The message says the metadata may be elsewhere; no drawing name, no guess."""
    data = json.loads((FIXTURES / "META-FAIR-001" / "positive.kg.json").read_text("utf-8"))
    edit = {
        "nodes": [n for n in data["nodes"] if n["label"] != "Drawing"],
        "edges": [e for e in data["edges"] if e["type"] != "HAS_DRAWING"],
    }
    findings = _run_path(
        "META-FAIR-001", _edited(tmp_path, "META-FAIR-001", "positive.kg.json", edit)
    )
    assert len(findings) == 1
    assert "may be elsewhere in the file" in findings[0].message
    assert "probably the drawing number" not in findings[0].message
    assert dict(findings[0].evidence) == {}
