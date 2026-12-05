"""The rule engine inside ``analyse`` and the command line."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

import dexpi_kg.api as api
from dexpi_kg.api import analyse
from dexpi_kg.cli import main
from dexpi_kg.config import (
    Configuration,
    ConfigurationError,
    RuleOverride,
    RulesConfig,
    catalogue_rules,
)
from dexpi_kg.rules import RuleEngineError, default_rule_set

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
COMPLETE_PLANT = FIXTURES / "synthetic" / "dexpi-1.4" / "complete-plant.xml"
SCHEMA = json.loads(
    (ROOT / "src" / "dexpi_kg" / "schemas" / "findings.schema.json").read_text(encoding="utf-8")
)
XSD_CACHE = ROOT / ".cache" / "proteus-xsd"
requires_xsd = pytest.mark.skipif(not any(XSD_CACHE.rglob("*.xsd")), reason="run `make xsd`")


@pytest.fixture(autouse=True)
def clean_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)


def run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, str]:
    code = main(argv)
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_analyse_includes_the_findings_of_the_catalogue_rules() -> None:
    result = analyse(FIXTURES / "rules" / "DEXPI-CONF-010" / "positive.xml", environ={})
    assert "DEXPI-CONF-010" in {f.rule_id for f in result.findings}
    assert {f["ruleId"] for f in result.report["findings"]} == {f.rule_id for f in result.findings}
    jsonschema.Draft202012Validator(SCHEMA).validate(result.report)


def test_rules_only_set_the_exit_code_through_fail_on(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    positive = str(FIXTURES / "rules" / "DEXPI-CONF-010" / "positive.xml")
    out = str(tmp_path / "out")
    assert run(["analyse", positive, "--out", out], capsys)[0] == 0
    assert run(["analyse", positive, "--out", out, "--fail-on", "important"], capsys)[0] == 1


def test_build_kg_does_not_run_the_rules(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("the rule stage must not run")

    monkeypatch.setattr(api, "run_rule_engine", boom)
    monkeypatch.setattr(api, "GRAPH_EXPORTERS", ())
    assert run(["build-kg", str(COMPLETE_PLANT), "--out", str(tmp_path / "o")], capsys)[0] == 0


def test_a_rule_pack_selects_the_rules() -> None:
    config = Configuration(rules=RulesConfig(pack="conformance"))
    result = analyse(FIXTURES / "rules" / "KG-STRUCT-009" / "positive.kg.json", config, environ={})
    assert all(f.category != "C" for f in result.findings)


def test_an_unknown_rule_in_the_configuration_is_a_configuration_error() -> None:
    config = Configuration(rules=RulesConfig(overrides={"NOPE-1": RuleOverride(enabled=True)}))
    with pytest.raises(ConfigurationError, match="NOPE-1"):
        analyse(COMPLETE_PLANT, config, environ={})


def test_a_packaging_error_is_exit_code_3(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_args: object, **_kwargs: object) -> object:
        raise RuleEngineError("rule set inconsistent: test")

    monkeypatch.setattr(api, "run_rule_engine", broken)
    with pytest.raises(RuleEngineError):
        analyse(COMPLETE_PLANT, environ={})
    code, _, err = run(["analyse", str(COMPLETE_PLANT), "--out", str(tmp_path / "o")], capsys)
    assert code == 3
    assert "rule set inconsistent" in err
    assert "Traceback" not in err


def test_an_unexpected_engine_exception_becomes_one_internal_error_at_run(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("engine defect")

    monkeypatch.setattr(api, "run_rule_engine", broken)
    result = analyse(COMPLETE_PLANT, environ={})
    (error,) = (f for f in result.findings if f.rule_id == "internal-error")
    assert error.location.file == "run:"
    assert dict(error.evidence) == {"exception": "RuntimeError", "stage": "rules"}
    assert result.exit_code() == 3


@requires_xsd
def test_a_duplicate_id_is_reported_once_and_the_schema_finding_is_listed_as_suppressed() -> None:
    result = analyse(FIXTURES / "rules" / "DEXPI-CONF-011" / "positive.xml", environ={})
    assert len(result.suppressed) >= 1
    assert result.report["summary"]["suppressed"] == len(result.suppressed)
    assert len(result.report["suppressed"]) == len(result.suppressed)
    assert all(f["ruleId"] == "DEXPI-CONF-001" for f in result.report["suppressed"])
    assert all(
        f.rule_id != "DEXPI-CONF-001" or "Duplicate" not in f.message for f in result.findings
    )
    owner = next(f for f in result.findings if f.rule_id == "DEXPI-CONF-011")
    assert "xsdLine" in owner.evidence
    jsonschema.Draft202012Validator(SCHEMA).validate(result.report)


def test_rules_list_has_an_implemented_column(capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(["rules", "list"], capsys)
    assert code == 0
    lines = out.strip().splitlines()
    header = lines[0].split("\t")
    assert header[:6] == ["id", "category", "kind", "severity", "selected", "implemented"]
    rows = [line.split("\t") for line in lines[1:-1]]
    assert len(rows) == len(catalogue_rules())
    implemented = default_rule_set().registry.ids()
    assert {row[0] for row in rows if row[5] == "yes"} == implemented
    assert {row[5] for row in rows} <= {"yes", "no"}
    assert f"{len(implemented)} implemented" in lines[-1]


def test_rules_list_selection_and_implementation_are_independent_columns(
    capsys: pytest.CaptureFixture[str],
) -> None:
    _, out, _ = run(["rules", "list", "--rules", "conformance"], capsys)
    rows = [line.split("\t") for line in out.strip().splitlines()[1:-1]]
    not_selected = [row for row in rows if row[4] == "no"]
    assert not_selected  # category A only
    assert any(row[5] == "yes" for row in not_selected)  # implemented, but not selected
