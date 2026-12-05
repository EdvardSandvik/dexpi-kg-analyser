"""The rule engine: isolation, selection, parameters, determinism, applicability, layers."""

from __future__ import annotations

import json
import random
from collections.abc import Iterator, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any

import jsonschema
import pytest
from rules_support import (
    ROOT,
    FixtureFile,
    fixture_files,
    load_fixture,
    load_fixture_at,
    load_xml_fixture,
    report_for_findings,
)

from dexpi_kg.config import (
    Configuration,
    ConfigurationError,
    RuleOverride,
    RulesConfig,
    catalogue_rules,
)
from dexpi_kg.export.jsonio import canonical_json
from dexpi_kg.model.findings import Finding
from dexpi_kg.readers import xsd
from dexpi_kg.rules import (
    LayerUnavailableError,
    Location,
    Registry,
    RuleContext,
    RuleEngineError,
    RuleSet,
    Violation,
    default_rule_set,
    run_rules,
)
from dexpi_kg.rules.registry import FunctionRule

SCHEMA = json.loads(
    (ROOT / "src" / "dexpi_kg" / "schemas" / "findings.schema.json").read_text(encoding="utf-8")
)
MIXED = (
    "DEXPI-CONF-010/positive.xml",
    "DEXPI-CONF-010/negative.xml",
    "DEXPI-CONF-022/positive.xml",
    "KG-STRUCT-009/positive.kg.json",
)


def with_rules(*rules: FunctionRule, catalogue: tuple[Any, ...] | None = None) -> RuleSet:
    """The default rule set in which the given functions replace the implementations."""
    base = default_rule_set()
    registry = base.registry
    for rule in rules:
        registry = registry.replacing(rule)
    pending = base.pending - {rule.rule_id for rule in rules}
    return replace(base, registry=registry, catalogue=catalogue or base.catalogue, pending=pending)


def config(**rules: Any) -> Configuration:
    return Configuration(rules=RulesConfig(**rules))


def ids_of(findings: tuple[Finding, ...]) -> list[str]:
    return [f.rule_id for f in findings]


# ------------------------------------------------------------------ the reference rules


def test_default_run_on_mixed_fixtures_is_schema_valid_and_ordered() -> None:
    files = fixture_files(*MIXED)
    findings = run_rules(files)
    assert {"DEXPI-CONF-010", "DEXPI-CONF-022", "KG-STRUCT-009"} <= set(ids_of(findings))
    report = report_for_findings(findings, files)
    jsonschema.Draft202012Validator(SCHEMA).validate(report)
    assert all(f["findingId"].startswith("F-") for f in report["findings"])
    assert [f["ruleId"] for f in report["findings"]] == ids_of(findings)  # engine order = report


def test_findings_take_everything_but_the_message_from_the_catalogue() -> None:
    findings = run_rules(fixture_files("DEXPI-CONF-010/positive.xml"))
    rule = next(r for r in catalogue_rules() if r["id"] == "DEXPI-CONF-010")
    finding = next(f for f in findings if f.rule_id == "DEXPI-CONF-010")
    assert (finding.title, finding.rationale, finding.fix_hint) == (
        rule["title"],
        rule["rationale"],
        rule["fix_hint"],
    )
    assert finding.severity == rule["severity"]
    assert finding.kind == rule["kind"]
    assert finding.rule_version == rule["version"]
    assert finding.sources == tuple(s["key"] for s in rule["sources"])


# ------------------------------------------------------------------- error isolation


def failing(rule_id: str) -> FunctionRule:
    def check(ctx: RuleContext) -> Iterator[Violation]:
        yield Violation(message="partial result that must be dropped")
        raise RuntimeError("deliberate failure with secret detail")

    return FunctionRule(rule_id, check)


def test_a_failing_rule_gives_one_internal_error_and_leaves_the_others_unchanged() -> None:
    files = fixture_files(*MIXED)
    baseline = run_rules(files)
    broken = run_rules(files, rule_set=with_rules(failing("DEXPI-CONF-010")))
    errors = [f for f in broken if f.rule_id == "internal-error"]
    # DEXPI-CONF-010 runs once on each of the three XML files and fails each time.
    assert len(errors) == 3
    assert {e.location.file for e in errors} == {
        "DEXPI-CONF-010/positive.xml",
        "DEXPI-CONF-010/negative.xml",
        "DEXPI-CONF-022/positive.xml",
    }
    for error in errors:
        assert error.category == "internal"
        assert error.severity == "critical"
        assert error.kind is None
        assert dict(error.evidence) == {
            "ruleId": "DEXPI-CONF-010",
            "exception": "RuntimeError",
            "layer": "raw-xml",
        }
        assert "secret" not in error.message
        assert "Traceback" not in error.message
    others = [f for f in broken if f.rule_id != "internal-error"]
    assert others == [f for f in baseline if f.rule_id != "DEXPI-CONF-010"]


def malformed(rule_id: str, make: Any) -> FunctionRule:
    return FunctionRule(rule_id, lambda ctx: [make()])


@pytest.mark.parametrize(
    "make",
    [
        lambda: Violation(message=""),
        lambda: Violation(message="m", evidence={"values": {1, 2}}),  # a set
        lambda: Violation(message="m", location=Location(file="")),
        lambda: "not a violation",
    ],
    ids=["no message", "set in evidence", "empty file", "wrong type"],
)
def test_a_malformed_violation_is_treated_as_a_rule_error(make: Any) -> None:
    files = fixture_files("DEXPI-CONF-010/positive.xml")
    findings = run_rules(files, rule_set=with_rules(malformed("DEXPI-CONF-010", make)))
    errors = [f for f in findings if f.rule_id == "internal-error"]
    assert len(errors) == 1
    assert errors[0].evidence["ruleId"] == "DEXPI-CONF-010"
    assert "DEXPI-CONF-010" not in ids_of(findings)


def test_a_rule_gets_no_layer_other_than_its_own() -> None:
    def greedy(ctx: RuleContext) -> Iterator[Violation]:
        yield Violation(message=str(ctx.raw_xml))

    files = fixture_files("KG-STRUCT-009/positive.kg.json")
    findings = run_rules(files, rule_set=with_rules(FunctionRule("KG-STRUCT-009", greedy)))
    errors = [f for f in findings if f.rule_id == "internal-error"]
    assert [e.evidence["exception"] for e in errors] == [LayerUnavailableError.__name__]


# ---------------------------------------------------------- selection and severity


def test_disabling_a_rule_removes_its_findings() -> None:
    files = fixture_files(*MIXED)
    off = config(overrides={"DEXPI-CONF-010": RuleOverride(enabled=False)})
    assert "DEXPI-CONF-010" not in ids_of(run_rules(files, off))
    assert "DEXPI-CONF-010" in ids_of(run_rules(files))


def test_category_kind_and_pack_selectors() -> None:
    """Selection follows the catalogue's category, kind and flags, whatever rules exist."""
    files = fixture_files(*MIXED)
    by_id = {rule["id"]: rule for rule in catalogue_rules()}

    def run(**selectors: Any) -> list[Finding]:
        return list(run_rules(files, config(**selectors)))

    def rules_seen(findings: list[Finding]) -> list[Mapping[str, Any]]:
        return [by_id[f.rule_id] for f in findings if f.rule_id in by_id]

    everything = rules_seen(run())
    assert {"A", "C"} <= {rule["category"] for rule in everything}  # the fixtures reach both

    no_a = rules_seen(run(disable_categories=("A",)))
    assert no_a
    assert all(rule["category"] != "A" for rule in no_a)

    no_heuristic = rules_seen(run(disable_kinds=("heuristic",)))
    assert no_heuristic
    assert all(rule["kind"] != "heuristic" for rule in no_heuristic)
    assert any(rule["kind"] == "heuristic" for rule in everything)  # KG-STRUCT-009 is one

    kg_quality = rules_seen(run(pack="kg-quality"))
    assert kg_quality
    assert all(rule["category"] in ("C", "D") and rule["enabled_by_default"] for rule in kg_quality)
    assert "KG-STRUCT-009" in {rule["id"] for rule in kg_quality}

    conformance = rules_seen(run(pack="conformance"))
    assert conformance
    assert all(rule["category"] == "A" and rule["enabled_by_default"] for rule in conformance)

    minimal = rules_seen(run(pack="minimal"))
    assert all(rule["kind"] == "standard" and rule["enabled_by_default"] for rule in minimal)

    default = {rule["id"] for rule in rules_seen(run())}
    full = {rule["id"] for rule in rules_seen(run(pack="full"))}
    assert default <= full
    assert all(by_id[rule_id]["enabled_by_default"] for rule_id in default)


def test_an_explicit_enable_beats_a_disabled_category() -> None:
    files = fixture_files("DEXPI-CONF-010/positive.xml")
    on = config(disable_categories=("A",), overrides={"DEXPI-CONF-010": RuleOverride(enabled=True)})
    assert ids_of(run_rules(files, on)).count("DEXPI-CONF-010") == 2


def test_a_severity_override_changes_the_severity_only() -> None:
    files = fixture_files("DEXPI-CONF-010/positive.xml")
    plain = [f for f in run_rules(files) if f.rule_id == "DEXPI-CONF-010"]
    raised = config(overrides={"DEXPI-CONF-010": RuleOverride(severity="critical")})
    changed = [f for f in run_rules(files, raised) if f.rule_id == "DEXPI-CONF-010"]
    assert {f.severity for f in plain} == {"important"}
    assert {f.severity for f in changed} == {"critical"}
    assert all(f.evidence["severityOverridden"] is True for f in changed)  # Q4: every override
    assert all("severityOverridden" not in f.evidence for f in plain)
    assert [f.kind for f in changed] == [f.kind for f in plain]


def test_raising_a_heuristic_above_minor_is_recorded_in_the_evidence() -> None:
    files = fixture_files("KG-STRUCT-009/positive.kg.json")
    raised = config(overrides={"KG-STRUCT-009": RuleOverride(severity="important")})
    findings = [f for f in run_rules(files, raised) if f.rule_id == "KG-STRUCT-009"]
    assert findings
    assert all(f.severity == "important" and f.kind == "heuristic" for f in findings)
    assert all(f.evidence["severityOverridden"] is True for f in findings)
    lowered = config(overrides={"KG-STRUCT-009": RuleOverride(severity="minor")})
    same = [f for f in run_rules(files, lowered) if f.rule_id == "KG-STRUCT-009"]
    assert all("severityOverridden" not in f.evidence for f in same)


def test_unknown_rule_in_the_configuration_is_a_configuration_error() -> None:
    files = fixture_files("DEXPI-CONF-010/negative.xml")
    with pytest.raises(ConfigurationError, match="NOPE-001"):
        run_rules(files, config(overrides={"NOPE-001": RuleOverride(enabled=True)}))


# ----------------------------------------------------------------------- parameters


def parameter_rule_set(seen: list[Any]) -> RuleSet:
    """KG-STRUCT-018 (two parameters) replaced by a function that records its parameters."""

    def check(ctx: RuleContext) -> Iterator[Violation]:
        seen.append(dict(ctx.params))
        return iter(())

    return with_rules(FunctionRule("KG-STRUCT-018", check))


def test_parameters_have_defaults_and_overrides() -> None:
    files = fixture_files("KG-STRUCT-009/negative.kg.json")
    seen: list[Any] = []
    run_rules(files, config(), rule_set=parameter_rule_set(seen))
    assert seen == [{"max_degree": 25, "excluded_classes": ("DexpiModel", "SourceDocument")}]
    seen.clear()
    chosen = config(parameters={"KG-STRUCT-018": {"max_degree": 40}})
    run_rules(files, chosen, rule_set=parameter_rule_set(seen))
    assert seen[0]["max_degree"] == 40
    assert seen[0]["excluded_classes"] == ("DexpiModel", "SourceDocument")


@pytest.mark.parametrize(
    ("parameters", "fragment"),
    [
        ({"KG-STRUCT-018": {"max_degree": "many"}}, "must be an integer"),
        ({"KG-STRUCT-018": {"no_such": 1}}, "unknown setting"),
        ({"KG-STRUCT-018": {"excluded_classes": "DexpiModel"}}, "list of strings"),
        ({"NAME-ID-019": {"pattern": "("}}, "regular expression"),
        ({"NO-SUCH-001": {"x": 1}}, "unknown rule identifier"),
    ],
)
def test_bad_parameters_are_configuration_errors(
    parameters: dict[str, dict[str, Any]], fragment: str
) -> None:
    files = fixture_files("KG-STRUCT-009/negative.kg.json")
    with pytest.raises(ConfigurationError, match=fragment):
        run_rules(files, config(parameters=parameters), rule_set=parameter_rule_set([]))


# ------------------------------------------------------------------------ determinism


def findings_json(findings: tuple[Finding, ...], files: list[FixtureFile]) -> str:
    return canonical_json(report_for_findings(findings, files))


def test_shuffled_file_order_and_rule_order_give_identical_findings_json() -> None:
    files = fixture_files(*MIXED)
    base = default_rule_set()
    expected = findings_json(run_rules(files), files)
    generator = random.Random(46)
    for _ in range(5):
        shuffled_files = list(files)
        generator.shuffle(shuffled_files)
        rules = [base.registry.get(rule_id) for rule_id in sorted(base.registry.ids())]
        generator.shuffle(rules)
        catalogue = list(base.catalogue)
        generator.shuffle(catalogue)
        shuffled = replace(
            base,
            registry=Registry(rule for rule in rules if rule is not None),
            catalogue=tuple(catalogue),
        )
        result = run_rules(shuffled_files, rule_set=shuffled)
        assert findings_json(result, shuffled_files) == expected


# ------------------------------------------------------------ version applicability


def only_in(rule_id: str, versions: list[str]) -> tuple[Any, ...]:
    catalogue = []
    for rule in default_rule_set().catalogue:
        if rule["id"] == rule_id:
            rule = {**rule, "applies_to_versions": versions}
        catalogue.append(rule)
    return tuple(catalogue)


def drawing_file(tmp_path: Path, version: str) -> FixtureFile:
    source = (ROOT / "tests/fixtures/rules/DEXPI-CONF-010/positive.xml").read_text(encoding="utf-8")
    if version == "1.3":
        source = source.replace('ApplicationVersion="1.4"', 'ApplicationVersion="1.3"')
        source = source.replace('SchemaVersion="4.2"', 'SchemaVersion="4.1.1"')
    path = tmp_path / "rules-fixtures" / f"drawing-{version}.xml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(source, encoding="utf-8")
    return load_xml_fixture_at(path)


def load_xml_fixture_at(path: Path) -> FixtureFile:
    return load_fixture_at(path, path.parent)


def test_applies_to_versions_is_respected(tmp_path: Path) -> None:
    only_13 = with_rules(catalogue=only_in("DEXPI-CONF-010", ["1.3"]))
    for version, fires in (("1.3", True), ("1.4", False)):
        files = [drawing_file(tmp_path, version)]
        assert files[0].read.document is not None
        assert files[0].read.document.dexpi_version == version
        found = "DEXPI-CONF-010" in ids_of(run_rules(files, rule_set=only_13))
        assert found is fires


# ------------------------------------------------------------------- layers and scopes


def test_layers_without_input_give_one_layer_skipped_finding_per_file() -> None:
    files = fixture_files("KG-STRUCT-009/positive.kg.json")  # a graph, no model, no raw XML
    findings = run_rules(files)
    skipped = [f for f in findings if f.rule_id == "layer-skipped"]
    assert len(skipped) == 1  # one finding for all skipped layers
    finding = skipped[0]
    assert finding.evidence["layers"] == ("xsd", "raw-xml", "model")
    assert "DEXPI-CONF-022" in finding.evidence["skippedRules"]
    assert all(layer in finding.message for layer in ("xsd", "raw-xml", "model"))
    assert finding.severity == "minor"
    assert finding.category == "internal"
    assert finding.kind is None
    assert finding.location.file == "KG-STRUCT-009/positive.kg.json"
    assert "KG-STRUCT-009" in ids_of(findings)


def test_a_missing_schema_file_is_reported_once_by_the_reader_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(xsd, "_default_directories", lambda: [])
    monkeypatch.delenv(xsd.XSD_DIR_ENVIRONMENT, raising=False)
    files = [load_xml_fixture(ROOT / "tests/fixtures/rules/DEXPI-CONF-010/negative.xml")]
    findings = run_rules(files)
    assert files[0].read.xsd.status == "unavailable"
    assert "layer-skipped" not in ids_of(findings)
    assert "DEXPI-CONF-001" not in ids_of(findings)


def test_a_file_without_a_version_runs_no_per_file_rule() -> None:
    """No rule that reads a file runs on it; only run-scoped rules can speak (at ``run:``)."""
    broken = load_xml_fixture_at(ROOT / "tests/fixtures/broken/not-xml.xml")
    assert broken.read.document is None
    for finding in run_rules([broken]):
        assert finding.location.file == "run:", finding.rule_id


def scoped_set(seen: list[tuple[str, int]]) -> RuleSet:
    """NAME-ID-001 (subject kg-schema, run-scoped) replaced by a recording function."""

    def check(ctx: RuleContext) -> Iterator[Violation]:
        seen.append((ctx.file, len(ctx.kg.graphs)))
        yield Violation(message="schema finding")

    return with_rules(FunctionRule("NAME-ID-001", check))


def test_a_run_scoped_rule_runs_once_after_the_files() -> None:
    files = fixture_files("KG-STRUCT-009/positive.kg.json", "KG-STRUCT-009/negative.kg.json")
    seen: list[tuple[str, int]] = []
    findings = run_rules(files, rule_set=scoped_set(seen))
    assert seen == [("run:", 2)]
    scoped = [f for f in findings if f.rule_id == "NAME-ID-001"]
    assert [f.location.file for f in scoped] == ["run:"]
    assert findings[-1].rule_id == "NAME-ID-001"  # run-scoped findings sort last


def test_a_run_scoped_rule_without_any_graph_is_reported_as_skipped() -> None:
    seen: list[tuple[str, int]] = []
    broken = load_xml_fixture_at(ROOT / "tests/fixtures/broken/not-xml.xml")
    findings = run_rules([broken], rule_set=scoped_set(seen))
    assert seen == []
    assert [(f.rule_id, f.location.file) for f in findings] == [("layer-skipped", "run:")]


# --------------------------------------------------------------------- layer policy


def test_the_xsd_and_raw_xml_layers_are_refused_outside_category_a() -> None:
    catalogue = []
    for rule in default_rule_set().catalogue:
        if rule["id"] == "KG-STRUCT-009":
            rule = {**rule, "detection": {**rule["detection"], "layer": "raw-xml"}}
        catalogue.append(rule)
    with pytest.raises(RuleEngineError, match="FR-RUL-007"):
        run_rules([], rule_set=replace(default_rule_set(), catalogue=tuple(catalogue)))


def test_the_modules_of_non_conformance_rules_import_no_reader_or_xml_library() -> None:
    import ast

    folder = ROOT / "src" / "dexpi_kg" / "rules" / "implementations"
    for path in sorted(folder.glob("*.py")):
        if path.name in ("conformance.py", "__init__.py"):
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = (
                [a.name for a in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""]
                if isinstance(node, ast.ImportFrom)
                else []
            )
            for name in names:
                assert not name.startswith(("dexpi_kg.readers", "lxml", "xml")), (path.name, name)


def test_load_fixture_reports_unsupported_formats() -> None:
    with pytest.raises(NotImplementedError, match="not supported"):
        load_fixture(Path("x/positive.csv"))
