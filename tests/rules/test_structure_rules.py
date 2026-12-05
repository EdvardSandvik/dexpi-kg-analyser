"""Category C rules KG-STRUCT-001 to -019: behaviour beyond the positive and negative fixtures."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from rules_support import (
    RULE_FIXTURES,
    FixtureFile,
    configuration_for,
    fixture_files,
    load_turtle_fixture,
    triples_fixture,
)

from dexpi_kg.model.findings import Finding
from dexpi_kg.rules import run_rules

SCHEMA_RULES = ("KG-STRUCT-001", "KG-STRUCT-002", "KG-STRUCT-003", "KG-STRUCT-004", "KG-STRUCT-005")


def findings_of(
    rule_id: str, files: list[FixtureFile], extra: dict[str, Any] | None = None
) -> list[Finding]:
    found = run_rules(files, configuration_for(rule_id, extra))
    assert "internal-error" not in {f.rule_id for f in found}
    return [f for f in found if f.rule_id == rule_id]


def evidence_of(finding: Finding, key: str) -> Any:
    """One evidence value, untyped for the comparisons of a test."""
    return finding.evidence[key]


def parameters(rule_id: str, **values: object) -> dict[str, Any]:
    return {"rules": {"parameters": {rule_id: values}}}


@pytest.mark.parametrize("rule_id", SCHEMA_RULES)
def test_the_packaged_schema_has_no_schema_finding(rule_id: str) -> None:
    """The schema rules are silent on the schema that ships (builder self-check)."""
    files = fixture_files("KG-STRUCT-001/negative.yaml")
    # The negative fixture adds only connected, declared terms to the packaged schema.
    assert findings_of(rule_id, files) == []


def test_several_parents_are_reported_for_the_three_known_classes() -> None:
    from rules_support import _stand_in  # the packaged schema in an empty graph

    found = findings_of("KG-STRUCT-006", [_stand_in("run-check")])
    names = sorted(f.evidence["name"] for f in found)
    assert names == ["PipeOffPageConnector", "PipingComponent", "PropertyBreak"]


def test_utilisation_above_the_minimum_ratio_is_silent_and_below_reports_the_percentage() -> None:
    files = fixture_files("KG-STRUCT-007/positive.kg.json")
    quiet = findings_of("KG-STRUCT-007", files, parameters("KG-STRUCT-007", min_ratio=0.01))
    assert quiet == []
    loud = findings_of("KG-STRUCT-007", files, parameters("KG-STRUCT-007", min_ratio=0.8))
    assert len(loud) == 1
    evidence: dict[str, Any] = dict(loud[0].evidence)
    assert int(evidence["instantiated"]) < int(evidence["total"])
    assert "Nozzle" not in list(evidence["missing"])
    assert f"{evidence['ratioPercent']} percent" in loud[0].message


def test_an_abstract_class_counts_as_instantiated_through_a_subclass() -> None:
    files = fixture_files("KG-STRUCT-007/positive.kg.json")
    found = findings_of("KG-STRUCT-007", files, parameters("KG-STRUCT-007", min_ratio=0.8))
    missing = evidence_of(found[0], "missing")
    assert "ConceptualObject" not in missing  # Equipment is below it
    assert "SourceDocument" in missing


def test_excluded_terms_leave_numerator_and_denominator() -> None:
    files = fixture_files("KG-STRUCT-008/positive.kg.json")
    everything = findings_of("KG-STRUCT-008", files, parameters("KG-STRUCT-008", min_ratio=0.8))
    fewer = findings_of(
        "KG-STRUCT-008",
        files,
        parameters(
            "KG-STRUCT-008",
            min_ratio=0.8,
            exclude_terms=["HAS_UNRESOLVED_REFERENCE", "CONNECTED_TO"],
        ),
    )
    assert evidence_of(fewer[0], "total") == evidence_of(everything[0], "total") - 1


def test_a_dangling_edge_does_not_crash_the_other_graph_rules() -> None:
    files = fixture_files("KG-STRUCT-010/positive.kg.json")
    for rule_id in (
        "KG-STRUCT-011",
        "KG-STRUCT-012",
        "KG-STRUCT-013",
        "KG-STRUCT-014",
        "KG-STRUCT-015",
        "KG-STRUCT-016",
        "KG-STRUCT-018",
    ):
        assert findings_of(rule_id, files) == []


def test_a_detached_component_is_reported_only_up_to_the_maximum_size() -> None:
    files = fixture_files("KG-STRUCT-017/positive.kg.json")
    found = findings_of("KG-STRUCT-017", files, parameters("KG-STRUCT-017", max_size=1))
    assert found == []  # the detached component has 2 nodes
    found = findings_of("KG-STRUCT-017", files, parameters("KG-STRUCT-017", max_size=7))
    assert len(found) == 1
    assert evidence_of(found[0], "size") == 2


def _ttl(tmp_path: Path, body: str) -> list[FixtureFile]:
    path = tmp_path / "view.ttl"
    path.write_text(
        "@prefix rdf: <http://www.w3.org/1999/02/22-rdf-syntax-ns#> .\n"
        "@prefix dkg: <https://w3id.org/dexpi-kg/def/> .\n"
        "@prefix id: <https://w3id.org/dexpi-kg/id/> .\n" + body,
        encoding="utf-8",
    )
    return [load_turtle_fixture(path)]


REIFIER = (
    "id:eedge1aaaaaaaaaaaaaaaaaaaa a rdf:Statement ;\n"
    "  rdf:subject id:nonea ; rdf:predicate dkg:hasNozzle ; rdf:object id:ntwoa .\n"
)


def test_a_reifier_is_exempt_only_when_its_triple_is_asserted(tmp_path: Path) -> None:
    asserted = _ttl(tmp_path, "id:nonea dkg:hasNozzle id:ntwoa .\n" + REIFIER)
    assert findings_of("KG-STRUCT-019", asserted) == []
    not_asserted = _ttl(tmp_path, REIFIER)
    found = findings_of("KG-STRUCT-019", not_asserted)
    assert len(found) == 1
    assert "not asserted" in found[0].message


def test_a_reifier_with_two_objects_is_reported(tmp_path: Path) -> None:
    body = "id:nonea dkg:hasNozzle id:ntwoa .\n" + REIFIER.replace(
        "rdf:object id:ntwoa", "rdf:object id:ntwoa, id:nthreea"
    )
    found = findings_of("KG-STRUCT-019", _ttl(tmp_path, body))
    assert len(found) == 1
    assert "exactly one" in found[0].message


def _blank_node_view(label: str, other: str) -> list[FixtureFile]:
    """The same graph with the blank nodes under the given labels (a parser picks them)."""
    ex = "<https://example.org/"
    rdf = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
    triples = (
        (f"{ex}a>", f"{ex}p>", f"_:{label}"),
        (f"_:{label}", f"{ex}q>", '"x"'),
        (f"{ex}a>", f"{ex}r>", f"_:{other}"),
        (f"_:{other}", f"{ex}q>", '"y"'),
        (f"_:{other}", f"<{rdf}type>", f"<{rdf}Statement>"),
    )
    return [triples_fixture("view.ttl", tuple(sorted(triples)))]


def test_a_blank_node_finding_does_not_depend_on_the_blank_node_label() -> None:
    from dexpi_kg.export.findings import ordered_findings

    runs = []
    for label, other in (("n1abc", "n9zzz"), ("n9zzz", "n1abc"), ("b0", "b1"), ("n77", "n00")):
        found = findings_of("KG-STRUCT-019", _blank_node_view(label, other))
        assert len(found) == 3
        for finding in found:
            assert "_:" not in finding.message
            for text in (finding.message, str(finding.evidence)):
                assert label not in text
                assert other not in text
        runs.append([(i, f.message) for i, f in ordered_findings(found)])
    assert all(run == runs[0] for run in runs)


def test_the_fixture_folder_names_all_eighteen_rules() -> None:
    folders = {p.name for p in RULE_FIXTURES.glob("KG-STRUCT-*")}
    assert len(folders - {"KG-STRUCT-009"}) == 18
