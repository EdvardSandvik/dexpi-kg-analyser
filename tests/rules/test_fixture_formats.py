"""The fixture formats ``.yaml``, ``.ttl`` and ``.json`` and the RDF view.

Each format has a self-test with a throwaway rule that replaces a catalogue rule's implementation;
the fixture files are written to a temporary folder, so the fixture folder holds only catalogue
fixtures.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from rules_support import (
    RULE_FIXTURES,
    FixtureFile,
    configuration_for,
    load_fixture,
    mutated_schema_data,
)

from dexpi_kg.config import catalogue_rules
from dexpi_kg.export import turtle as turtle_module
from dexpi_kg.rules import (
    LayerUnavailableError,
    Location,
    RuleContext,
    RuleSet,
    Violation,
    default_rule_set,
    run_rules,
)
from dexpi_kg.rules import context as context_module
from dexpi_kg.rules.registry import FunctionRule
from dexpi_kg.schema import read_schema_text


def rule_set_with(rule: FunctionRule) -> RuleSet:
    base = default_rule_set()
    return replace(
        base,
        registry=base.registry.replacing(rule),
        pending=base.pending - {rule.rule_id},
    )


def run_one(rule: FunctionRule, files: list[FixtureFile]) -> list[tuple[str, str]]:
    findings = run_rules(files, configuration_for(rule.rule_id), rule_set=rule_set_with(rule))
    assert not [f for f in findings if f.rule_id == "internal-error"]
    return [(f.location.file, f.message) for f in findings if f.rule_id == rule.rule_id]


# ------------------------------------------------------------------------------------ .yaml


def shouting_labels(ctx: RuleContext) -> Iterator[Violation]:
    for cls in ctx.kg.schema.classes:
        if "LOUD" in cls.label:
            yield Violation(message=f"label of {cls.name} is {cls.label!r}")


SCHEMA_RULE = FunctionRule("NAME-ID-001", shouting_labels)


def test_a_yaml_overlay_replaces_an_entry_of_the_packaged_schema(tmp_path: Path) -> None:
    positive = tmp_path / "positive.yaml"
    positive.write_text(
        "comment: one label in capitals\nreplace:\n  classes:\n"
        "    - {name: Equipment, label: LOUD equipment}\n",
        encoding="utf-8",
    )
    negative = tmp_path / "negative.yaml"
    negative.write_text("comment: the packaged schema\n", encoding="utf-8")
    assert run_one(SCHEMA_RULE, load_fixture(positive)) == [
        ("run:", "label of Equipment is 'LOUD equipment'")
    ]
    assert run_one(SCHEMA_RULE, load_fixture(negative)) == []


def test_a_yaml_overlay_can_add_remove_and_merge_sections() -> None:
    data = mutated_schema_data(
        {
            "remove": {"classes": ["Equipment"]},
            "add": {"classes": [{"name": "Extra", "label": "extra"}]},
            "replace": {"schema": {"rdf_prefix": "zz"}},
        }
    )
    names = [c["name"] for c in data["classes"]]
    assert "Equipment" not in names
    assert names[-1] == "Extra"
    assert data["schema"]["rdf_prefix"] == "zz"
    assert data["schema"]["id"] == "dexpi-kg"  # other keys stay


def test_a_complete_yaml_schema_is_used_as_it_is(tmp_path: Path) -> None:
    path = tmp_path / "complete.yaml"
    path.write_text(read_schema_text(), encoding="utf-8")
    assert run_one(SCHEMA_RULE, load_fixture(path)) == []


@pytest.mark.parametrize(
    "overlay",
    ["bogus: 1\n", "remove:\n  schema: [x]\n", "replace:\n  classes:\n    - {name: NoSuchClass}\n"],
)
def test_a_malformed_yaml_overlay_fails_loudly(tmp_path: Path, overlay: str) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text(overlay, encoding="utf-8")
    with pytest.raises(AssertionError):
        load_fixture(path)


# ------------------------------------------------------------------------------------- .ttl

TURTLE = """\
@prefix ex: <http://example.org/> .
@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .
ex:a ex:p "bad" .
ex:a ex:q "7"^^xsd:integer .
ex:b ex:p "fine"@en .
"""


def bad_literals(ctx: RuleContext) -> Iterator[Violation]:
    for subject, _predicate, obj in ctx.kg.rdf_triples:
        if obj == '"bad"':
            yield Violation(message=f"{subject} has the bad literal", location=Location())


def test_a_turtle_fixture_gives_the_rule_its_triples_in_n_triples_form(tmp_path: Path) -> None:
    path = tmp_path / "positive.ttl"
    path.write_text(TURTLE, encoding="utf-8")
    (file,) = load_fixture(path)
    assert file.rdf_triples is not None
    assert len(file.rdf_triples) == 3
    assert (
        "<http://example.org/a>",
        "<http://example.org/q>",
        '"7"^^<http://www.w3.org/2001/XMLSchema#integer>',
    ) in file.rdf_triples
    assert ("<http://example.org/b>", "<http://example.org/p>", '"fine"@en') in file.rdf_triples
    rule = FunctionRule("KG-STRUCT-019", bad_literals)
    assert run_one(rule, [file]) == [("positive.ttl", "<http://example.org/a> has the bad literal")]
    path.write_text(TURTLE.replace('"bad"', '"good"'), encoding="utf-8")
    assert run_one(rule, load_fixture(path)) == []


# ------------------------------------------------------------------------------------ .json


def missing_licence(ctx: RuleContext) -> Iterator[Violation]:
    if ctx.kg.run.data_license is None:
        yield Violation(message="no licence")
    if not ctx.kg.run.analyser_version:
        yield Violation(message="no analyser version")


def test_a_metadata_fixture_overrides_the_run_metadata(tmp_path: Path) -> None:
    rule = FunctionRule("META-FAIR-010", missing_licence)
    positive = tmp_path / "positive.json"
    positive.write_text(json.dumps({"dataLicense": None, "analyserVersion": ""}), encoding="utf-8")
    negative = tmp_path / "negative.json"
    negative.write_text(json.dumps({"comment": "complete defaults"}), encoding="utf-8")
    assert [m for _, m in run_one(rule, load_fixture(positive))] == [
        "no licence",
        "no analyser version",
    ]
    assert run_one(rule, load_fixture(negative)) == []


def test_unknown_metadata_keys_and_unknown_suffixes_are_refused(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text('{"licence": "x"}', encoding="utf-8")
    with pytest.raises(AssertionError):
        load_fixture(bad)
    with pytest.raises(NotImplementedError, match="not supported"):
        load_fixture(tmp_path / "thing.csv")


def test_run_metadata_comes_from_the_graph_and_the_configuration() -> None:
    seen: list[context_module.RunMetadata] = []

    def record(ctx: RuleContext) -> Iterator[Violation]:
        seen.append(ctx.kg.run)
        return iter(())

    rule = FunctionRule("META-FAIR-010", record)
    config = configuration_for("META-FAIR-010", {"export": {"data_license": "CC0-1.0"}})
    files = load_fixture(RULE_FIXTURES / "KG-STRUCT-009" / "negative.kg.json")
    run_rules(files, config, rule_set=rule_set_with(rule))
    (metadata,) = seen
    assert metadata.data_license == "CC0-1.0"
    assert metadata.dexpi_versions == ("1.4",)
    assert metadata.analyser_version


# ---------------------------------------------------------------------------- the RDF view


def test_the_rdf_view_is_built_lazily_once_and_only_when_asked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[int] = []
    real = turtle_module.subject_groups

    def counting(*args: object, **kwargs: object) -> object:
        calls.append(1)
        return real(*args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(turtle_module, "subject_groups", counting)
    files = load_fixture(RULE_FIXTURES / "KG-STRUCT-009" / "negative.kg.json")

    def quiet(ctx: RuleContext) -> Iterator[Violation]:
        return iter(())

    run_one(FunctionRule("KG-STRUCT-009", quiet), files)
    assert calls == []  # no rule asked

    def twice(ctx: RuleContext) -> Iterator[Violation]:
        first, second = ctx.kg.rdf_triples, ctx.kg.rdf_triples
        assert first is second
        yield Violation(message=f"{len(first)} triples")

    messages = run_one(FunctionRule("KG-STRUCT-009", twice), files)
    assert calls == [1]  # built once for two reads
    assert int(messages[0][1].split()[0]) > 0


def test_a_run_scoped_rule_reads_the_rdf_view_of_each_graph() -> None:
    def per_graph(ctx: RuleContext) -> Iterator[Violation]:
        with pytest.raises(LayerUnavailableError):
            _ = ctx.kg.rdf_triples  # there is no single graph
        for graph in ctx.kg.graphs:
            yield Violation(message=f"{len(ctx.kg.rdf_triples_of(graph))}")

    files = load_fixture(RULE_FIXTURES / "KG-STRUCT-009" / "negative.kg.json")
    assert len(run_one(FunctionRule("NAME-ID-001", per_graph), files)) == 1


def test_the_context_offers_the_schema_to_every_kg_rule() -> None:
    def names(ctx: RuleContext) -> Iterator[Violation]:
        yield Violation(message=ctx.kg.schema.info.id)

    files = load_fixture(RULE_FIXTURES / "KG-STRUCT-009" / "negative.kg.json")
    assert run_one(FunctionRule("KG-STRUCT-009", names), files)[0][1] == "dexpi-kg"


def test_every_subject_of_the_catalogue_has_a_fixture_format() -> None:
    suffixes = {
        "source-file": ".xml",
        "model": ".xml",
        "kg-instance": ".kg.json",
        "kg-schema": ".yaml",
        "rdf-view": ".ttl",
        "run-metadata": ".json",
    }
    subjects = {rule["detection"]["subject"] for rule in catalogue_rules()}
    assert subjects <= set(suffixes)


def test_the_attribute_shortcut_of_the_raw_xml_helper_equals_the_xpath_result() -> None:
    from dexpi_kg.rules.context import RawXmlAccess

    (file,) = load_fixture(RULE_FIXTURES / "DEXPI-CONF-010" / "negative.xml")
    view = file.read.raw_xml
    access = RawXmlAccess(view)  # type: ignore[arg-type]
    assert access.xpath("//*[@ID]") == tuple(view.tree.xpath("//*[@ID]"))  # type: ignore[union-attr]
    assert access.with_attribute("ID") == access.xpath("//*[@ID]")
    assert access.xpath("//*[@NoSuchAttribute]") == ()
