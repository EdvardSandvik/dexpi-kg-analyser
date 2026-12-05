"""Category D rules: behaviour beyond the fixture pairs.

The fixture pairs are run by ``test_rule_fixtures.py``. These tests cover the measured behaviour on
the public examples, the term table of NAME-ID-022 against what the exporter writes, the IRI
syntax check, the default tag pattern and a few edge cases that need an edited input.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from rules_support import (
    ROOT,
    FixtureFile,
    configuration_for,
    load_fixture_at,
    load_turtle_fixture,
)

from dexpi_kg.config import Configuration, RulesConfig, catalogue_rules
from dexpi_kg.export.options import ExportOptions
from dexpi_kg.export.turtle import rdf_view
from dexpi_kg.model.findings import Finding
from dexpi_kg.rules import run_rules
from dexpi_kg.rules.implementations.naming import TERM_TABLE, iri_problem

FIXTURES = ROOT / "tests" / "fixtures"
PUBLIC_FILES = sorted((FIXTURES / "public" / "dexpi-1.3").glob("*.xml"))
SYNTHETIC_FILES = sorted((FIXTURES / "synthetic").rglob("*.xml"))
CATEGORY_D = sorted(rule["id"] for rule in catalogue_rules() if rule["category"] == "D")


@cache
def analysed(path: Path) -> FixtureFile:
    return load_fixture_at(path, FIXTURES)


def run(rule_id: str, *files: FixtureFile, extra: Mapping[str, Any] | None = None) -> list[Finding]:
    findings = run_rules(list(files), configuration_for(rule_id, extra))
    assert "internal-error" not in {f.rule_id for f in findings}
    return [f for f in findings if f.rule_id == rule_id]


def turtle(tmp_path: Path, body: str) -> FixtureFile:
    path = tmp_path / "edited.ttl"
    prefixes = (
        "@prefix dkg: <https://w3id.org/dexpi-kg/def/> .\n"
        "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
        "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
        "@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .\n"
        "@prefix xsd: <http://www.w3.org/2001/XMLSchema#> .\n"
        "@prefix ex: <http://example.org/vocab#> .\n"
    )
    path.write_text(prefixes + body, encoding="utf-8")
    return load_turtle_fixture(path)


# ------------------------------------------------------------ the public examples


def test_category_d_is_complete() -> None:
    assert [f"NAME-ID-{n:03d}" for n in range(1, 24)] == CATEGORY_D


@pytest.mark.parametrize(
    "path",
    [*PUBLIC_FILES, *SYNTHETIC_FILES],
    ids=lambda p: p.relative_to(FIXTURES).as_posix(),
)
def test_category_d_on_the_examples(path: Path) -> None:
    """Only NAME-ID-019 (disabled by default, a guessed pattern) fires on well-formed files, and
    only for the two instrument identifier properties."""
    config = Configuration(rules=RulesConfig(pack="full", disable_categories=("A", "C", "E")))
    findings = [f for f in run_rules([analysed(path)], config) if f.rule_id.startswith("NAME-ID-")]
    assert {f.rule_id for f in findings} <= {"NAME-ID-019"}
    for finding in findings:
        assert finding.evidence["property"] in {
            "processInstrumentationFunctionNumber",
            "instrumentationLoopFunctionNumber",
        }


# --------------------------------------------------------- NAME-ID-022 term table guard


def test_every_foreign_term_the_exporter_writes_is_in_the_term_table() -> None:
    graph = analysed(FIXTURES / "synthetic" / "dexpi-1.4" / "complete-plant.xml").graph
    assert graph is not None
    options = ExportOptions(
        base_iri=graph.schema.info.base_namespace, data_license="CC-BY-4.0", include_timestamp=True
    )
    unknown: set[str] = set()
    for triple in rdf_view(graph.view(), graph.schema, options):
        for term in triple:
            match = re.fullmatch(r'(?:<([^>]*)>|".*"\^\^<([^>]*)>)', term)
            if match is None:
                continue
            iri = match.group(1) or match.group(2)
            for namespace, known in TERM_TABLE.items():
                if iri.startswith(namespace) and iri[len(namespace) :] not in known:
                    unknown.add(iri)
    assert unknown == set()


def test_a_namespace_without_a_term_table_is_not_judged(tmp_path: Path) -> None:
    file = turtle(tmp_path, 'dkg:Nozzle a owl:Class ;\n    ex:madeUp "x" .\n')
    configured = {
        "rules": {
            "parameters": {"NAME-ID-022": {"external_namespaces": ["http://example.org/vocab#"]}}
        }
    }
    assert run("NAME-ID-022", file, extra=configured) == []


# ------------------------------------------------------------------ NAME-ID-014 syntax


@pytest.mark.parametrize(
    "iri",
    [
        "https://w3id.org/dexpi-kg/id/nabc",
        "http://example.org/a%20b",
        "https://example.org/café?q=é#frag",
        "urn:uuid:6e8bc430-9c3a-11d9-9669-0800200c9a66",
        "mailto:someone@example.org",
        "http://[::1]/path",
    ],
)
def test_valid_iris(iri: str) -> None:
    assert iri_problem(iri) is None


@pytest.mark.parametrize(
    ("iri", "fragment"),
    [
        ("id/n1", "relative"),
        ("//example.org/a", "relative"),
        ("", "relative"),
        ("http://example.org/a b", "not allowed"),
        ("http://example.org/<a>", "not allowed"),
        ('http://example.org/"a"', "not allowed"),
        ("http://example.org/a\\b", "not allowed"),
        ("http://example.org/a%2", "percent"),
        ("http://example.org/a%zz", "percent"),
        ("http://example.org/a#b#c", "fragment"),
    ],
)
def test_invalid_iris(iri: str, fragment: str) -> None:
    problem = iri_problem(iri)
    assert problem is not None
    assert fragment in problem


# --------------------------------------------------------------- NAME-ID-019 default


@pytest.mark.parametrize(
    "tag",
    [
        "TIC-103",
        "TIC103",
        "FT 101A",
        "10-PAH-5A",
        "PDT-2001",
        "LSLL-305B",
        "FV101",
        "P-4713",
        "V15",
        "K 2750",
    ],
)
def test_default_tag_pattern_accepts_the_handoff_018_valid_tags(tag: str) -> None:
    assert re.fullmatch(_default_pattern(), tag)


@pytest.mark.parametrize(
    "tag",
    [
        "103-TIC",
        "TIC-",
        "tic-103",
        "T1C-103",
        "TIC-1O3",
        "",
        "TIC--103",
        "XYZABCD-1",
        "-101",
        "TIC-103-",
    ],
)
def test_default_tag_pattern_rejects_the_handoff_018_invalid_tags(tag: str) -> None:
    assert re.fullmatch(_default_pattern(), tag) is None


def _default_pattern() -> str:
    rule = next(r for r in catalogue_rules() if r["id"] == "NAME-ID-019")
    parameter = next(p for p in rule["parameters"] if p["name"] == "pattern")
    return str(parameter["default"])


# ------------------------------------------------------------------- edge cases


def test_name_id_017_is_silent_when_rebuild_is_off() -> None:
    positive = ROOT / "tests/fixtures/rules/NAME-ID-017/positive.kg.json"
    from rules_support import load_kg_fixture

    file = load_kg_fixture(positive)
    assert len(run("NAME-ID-017", file)) == 1
    off = {"rules": {"parameters": {"NAME-ID-017": {"rebuild": False}}}}
    assert run("NAME-ID-017", file, extra=off) == []


def test_name_id_015_fires_on_a_view_without_triples(tmp_path: Path) -> None:
    assert len(run("NAME-ID-015", turtle(tmp_path, ""))) == 1


def test_name_id_021_counts_a_typed_literal_without_language_as_untagged(tmp_path: Path) -> None:
    file = turtle(tmp_path, 'dkg:Nozzle rdfs:label "nozzle"^^xsd:string .\n')
    assert len(run("NAME-ID-021", file)) == 1


def test_name_id_023_sees_a_class_declaration_of_a_foreign_term(tmp_path: Path) -> None:
    file = turtle(tmp_path, "rdfs:label a owl:ObjectProperty .\n")
    findings = run("NAME-ID-023", file)
    assert [f.location.iri for f in findings] == ["http://www.w3.org/2000/01/rdf-schema#label"]


def test_name_id_023_allows_foreign_terms_as_predicates_and_objects(tmp_path: Path) -> None:
    file = turtle(tmp_path, "dkg:Nozzle a owl:Class ;\n    rdfs:subClassOf dkg:Equipment .\n")
    assert run("NAME-ID-023", file) == []


def test_name_id_019_tests_a_user_scope_property_as_it_is() -> None:
    """A scope property other than the function number is tested as written."""
    from rules_support import load_kg_fixture

    file = load_kg_fixture(ROOT / "tests/fixtures/rules/NAME-ID-019/negative.kg.json")
    assert run("NAME-ID-019", file) == []
    scope = {
        "rules": {
            "parameters": {
                "NAME-ID-019": {
                    "scope_properties": ["instrumentationLoopFunctionNumber"],
                    "pattern": "^[0-9]{3}$",
                }
            }
        }
    }
    findings = run("NAME-ID-019", file, extra=scope)
    assert [(f.evidence["property"], f.evidence["value"]) for f in findings] == [
        ("instrumentationLoopFunctionNumber", "4712")
    ]
