"""One RDF view per graph and run, shared by the rules and the Turtle exporter.

Also the run-scoped repeats: a defect of the schema vocabulary, seen through each file's RDF view,
is reported once per run.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from rules_support import FixtureFile, configuration_for, fixture_files

from dexpi_kg.api import analyse, write_outputs
from dexpi_kg.config import Configuration, RuleOverride, RulesConfig, catalogue_rules
from dexpi_kg.export import turtle
from dexpi_kg.export.options import ExportOptions
from dexpi_kg.rules import RuleContext, RuleSet, Violation, default_rule_set, run_rules
from dexpi_kg.rules.registry import FunctionRule

COMPLETE_PLANT = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "synthetic"
    / "dexpi-1.4"
    / "complete-plant.xml"
)


def only(*rule_ids: str) -> Configuration:
    overrides = {r["id"]: RuleOverride(enabled=r["id"] in rule_ids) for r in catalogue_rules()}
    return Configuration(rules=RulesConfig(overrides=overrides))


def counting(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    calls: list[int] = []
    real = turtle._subject_groups

    def count(*args: object, **kwargs: object) -> object:
        calls.append(1)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(turtle, "_subject_groups", count)
    return calls


def test_rules_and_the_turtle_exporter_build_the_view_of_a_graph_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = counting(monkeypatch)
    # three rules on the RDF view, one more on the knowledge graph
    config = only("KG-STRUCT-019", "META-FAIR-009", "META-FAIR-012", "KG-STRUCT-009")
    result = analyse(COMPLETE_PLANT, config, environ={})
    assert calls == [1]  # three rules asked for the view; it was built once
    write_outputs(result, tmp_path / "out", reports=False)
    assert calls == [1]  # the Turtle exporter reused it
    assert result.rdf_views.builds == 1


def test_a_run_without_a_rule_on_the_rdf_view_builds_it_only_for_the_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = counting(monkeypatch)
    result = analyse(COMPLETE_PLANT, only("KG-STRUCT-009"), environ={})
    assert calls == []  # no rule asked
    write_outputs(result, tmp_path / "out", reports=False)
    assert calls == [1]


def test_the_shared_view_does_not_change_the_bytes_of_the_turtle_file(tmp_path: Path) -> None:
    # A fixed build timestamp: two runs in different seconds would otherwise differ.
    fixed = {"SOURCE_DATE_EPOCH": "1700000000"}
    shared = analyse(COMPLETE_PLANT, only("KG-STRUCT-019", "META-FAIR-012"), environ=fixed)
    fresh = analyse(COMPLETE_PLANT, only("KG-STRUCT-009"), environ=fixed)
    assert shared.rdf_views.builds == 1
    assert fresh.rdf_views.builds == 0
    write_outputs(shared, tmp_path / "shared", reports=False)
    write_outputs(fresh, tmp_path / "fresh", reports=False)
    assert (tmp_path / "shared" / "kg.ttl").read_bytes() == (
        tmp_path / "fresh" / "kg.ttl"
    ).read_bytes()
    graph = shared.files[0].graph
    assert graph is not None
    options = ExportOptions(
        base_iri=graph.schema.info.base_namespace,
        data_license=shared.configuration.export.data_license,
        include_timestamp=shared.build_timestamp is not None,
    )
    direct = turtle.serialise(graph.view(), graph.schema, options)
    assert (tmp_path / "shared" / "kg.ttl").read_text(encoding="utf-8") == direct


def test_the_view_is_not_shared_between_different_options() -> None:
    views = turtle.RdfViews()
    result = analyse(COMPLETE_PLANT, only("KG-STRUCT-009"), environ={})
    graph = result.files[0].graph
    assert graph is not None
    base = graph.schema.info.base_namespace
    with_time = ExportOptions(base_iri=base, include_timestamp=True)
    without = ExportOptions(base_iri=base, include_timestamp=False)
    first = views.groups(graph, graph.view, graph.schema, with_time)
    assert views.groups(graph, graph.view, graph.schema, with_time) is first
    assert views.groups(graph, graph.view, graph.schema, without) is not first
    assert views.builds == 2
    assert views.peek(graph, with_time) is first


# ------------------------------------------------------------------ run-scoped repeats


def schema_defect(ctx: RuleContext) -> Iterator[Violation]:
    """The same finding on every file's view: a defect of the vocabulary."""
    yield Violation(message="a term of the vocabulary is wrong", evidence={"term": "dkg:Nozzle"})


def file_defect(ctx: RuleContext) -> Iterator[Violation]:
    """A finding that differs from file to file."""
    yield Violation(message=f"a defect of {ctx.file}")


def rule_set_with(rule: FunctionRule) -> RuleSet:
    base = default_rule_set()
    return replace(base, registry=base.registry.replacing(rule))


def two_files() -> list[FixtureFile]:
    return fixture_files("KG-STRUCT-009/positive.kg.json", "KG-STRUCT-009/negative.kg.json")


def test_a_defect_of_the_vocabulary_seen_in_every_file_is_reported_once() -> None:
    config = configuration_for("KG-STRUCT-019")
    rule_set = rule_set_with(FunctionRule("KG-STRUCT-019", schema_defect))
    findings = run_rules(two_files(), config, rule_set=rule_set)
    kept = [f for f in findings if f.rule_id == "KG-STRUCT-019"]
    assert [f.location.file for f in kept] == ["KG-STRUCT-009/negative.kg.json"]  # path order


def test_findings_that_differ_between_files_are_all_kept() -> None:
    config = configuration_for("KG-STRUCT-019")
    rule_set = rule_set_with(FunctionRule("KG-STRUCT-019", file_defect))
    kept = run_rules(two_files(), config, rule_set=rule_set)
    assert len([f for f in kept if f.rule_id == "KG-STRUCT-019"]) == 2


def test_repeats_of_rules_on_other_subjects_are_kept() -> None:
    """KG-STRUCT-009 reads the knowledge graph, not the RDF view: its repeats stay."""
    config = configuration_for("KG-STRUCT-009")
    rule_set = rule_set_with(FunctionRule("KG-STRUCT-009", schema_defect))
    kept = run_rules(two_files(), config, rule_set=rule_set)
    assert len([f for f in kept if f.rule_id == "KG-STRUCT-009"]) == 2
