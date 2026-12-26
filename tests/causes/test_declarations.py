"""The built-in cause declarations ``rules/causes.yaml`` (decision record 0013, decision 3)."""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

from dexpi_kg.causes.declarations import load_declarations, parse_declarations
from dexpi_kg.config import catalogue_rules
from dexpi_kg.config.catalogue import rules_by_id
from dexpi_kg.model.findings import RESERVED_RULE_IDS, Finding
from dexpi_kg.rules import run_rules

ROOT = Path(__file__).resolve().parents[2]
DECLARATIONS = ROOT / "rules" / "causes.yaml"
SCHEMA = ROOT / "rules" / "causes.schema.json"


def test_the_file_is_valid_against_its_schema() -> None:
    data = yaml.safe_load(DECLARATIONS.read_text(encoding="utf-8"))
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.validate(data, schema)


def test_every_declared_rule_is_a_catalogue_rule_or_a_reserved_identifier() -> None:
    known = set(rules_by_id()) | set(RESERVED_RULE_IDS)
    declared = load_declarations().rules
    assert declared
    assert set(declared) <= known, sorted(set(declared) - known)


def test_normalised_fields_are_signature_fields() -> None:
    for declaration in load_declarations().rules.values():
        assert declaration.signature is not None
        assert set(declaration.normalise) <= set(declaration.signature), declaration.rule
        assert set(declaration.rename.values()) <= set(declaration.signature), declaration.rule


def test_the_version_dependent_field_of_the_signal_line_rule_is_left_out() -> None:
    declaration = load_declarations().of("DEXPI-CONF-035")
    assert declaration.signature == ("missingEnds",)
    assert declaration.recognisers == ("instrument-supply",)


def test_the_built_in_recogniser_cites_a_source_and_classifies_expected() -> None:
    recogniser = load_declarations().recognisers["instrument-supply"]
    assert recogniser.classification == "expected"
    assert "isa-51-2009" in recogniser.source
    sources = (ROOT / "docs" / "sources.md").read_text(encoding="utf-8")
    assert "| isa-51-2009 |" in sources
    assert "| isa-51-1984 |" in sources


@pytest.mark.parametrize(
    ("data", "message"),
    [
        (
            {"declarations_version": "1", "declarations": [{"rule": "A"}, {"rule": "A"}]},
            "twice",
        ),
        (
            {"declarations_version": "1", "declarations": [{"rule": "A", "recognisers": ["x"]}]},
            "unknown recogniser",
        ),
        (
            {
                "declarations_version": "1",
                "recognisers": {
                    "x": {"title": "t", "classification": "maybe", "reason": "r", "source": "s"}
                },
            },
            "classification",
        ),
    ],
)
def test_a_malformed_file_is_refused(data: dict[str, object], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        parse_declarations(data)


# ------------------------------------------------------------ fields that name one element

#: Evidence fields that name one element (an identifier, an IRI of an instance, a tag, an XPath,
#: a line) or hold a free value of one element.
ELEMENT_FIELDS = frozenset(
    {
        "datasets", "drawingName", "edges", "endTouches", "endpointIri", "examples", "id",
        "item", "itemId", "itemIri", "items", "lines", "nodeIri", "nodes", "parents",
        "referenceValue", "referencedBy", "sample", "segment", "sourceXpath", "startTouches",
        "tagName", "targetElementId", "targetItemId", "value", "xpaths",
    }
)  # fmt: skip
#: Evidence fields that count or measure something of one element or one file.
COUNT_FIELDS = frozenset(
    {
        "childCount", "componentCount", "componentSizeDistribution", "connectedToLinks", "count",
        "degree", "differing", "instantiated", "invisibleElements", "itemCount", "judged",
        "labelCount", "length", "nodeCount", "number", "occurrences", "omittedCount",
        "otherElements", "plantItems", "processNodes", "ratioPercent", "selfDrawnElements",
        "size", "total", "unlinkedCount",
    }
)  # fmt: skip
#: Counts that are the pattern itself (none, or more than one), so the signature keeps them.
PATTERN_COUNTS = {
    ("DEXPI-CONF-034", "connectedToLinks"),  # a segment with no CONNECTED_TO link, or some
    ("DEXPI-CONF-038", "plantItems"),  # a model with no plant item at all
    ("NAME-ID-005", "labelCount"),  # a class with no label, or more than one
}
#: A value that is an IRI of an instance (the fixtures' base or the analyser's ``/id/`` path).
_INSTANCE_IRI = re.compile(r"^<?https?://[^>]*/(fixture|id)/")


def _element_like(value: Any, element_id: str | None) -> bool:
    items = value if isinstance(value, tuple) else (value,)
    return any(
        isinstance(item, str)
        and (item.startswith("#") or item == element_id or bool(_INSTANCE_IRI.match(item)))
        for item in items
    )


def _fixture_findings() -> Iterator[tuple[str, Finding]]:
    """The findings of every positive rule fixture, by the rule under test."""
    sys.path.insert(0, str(ROOT / "tests" / "rules"))
    from rules_support import (  # the helpers of tests/rules
        configuration_for,
        load_fixture,
        xsd_cache_present,
    )

    for rule in catalogue_rules():
        fixture = rule["fixtures"]["positive"]
        if fixture["status"] != "present":
            continue
        if rule["detection"]["layer"] == "xsd" and not xsd_cache_present():
            continue
        config = configuration_for(rule["id"], fixture.get("config"))
        for finding in run_rules(load_fixture(ROOT / fixture["path"]), config):
            if finding.rule_id == rule["id"]:
                yield rule["id"], finding


def per_element_fields() -> dict[str, set[str]]:
    """For each rule, the evidence fields of its fixture findings that name or count one element:
    a field of :data:`ELEMENT_FIELDS` or :data:`COUNT_FIELDS`, or one whose value is a ``#id``,
    the finding's element identifier or an instance IRI."""
    found: dict[str, set[str]] = {}
    for rule_id, finding in _fixture_findings():
        for key, value in finding.evidence.items():
            if (
                key in ELEMENT_FIELDS
                or key in COUNT_FIELDS
                or _element_like(value, finding.location.element_id)
            ):
                found.setdefault(rule_id, set()).add(key)
    return found


def test_every_rule_with_per_element_evidence_is_declared_without_it() -> None:
    """A rule whose evidence names or counts one element needs a declaration that leaves the
    field out; otherwise its findings would split into one cause per element."""
    declarations = load_declarations()
    fields = per_element_fields()
    assert {"DEXPI-CONF-045", "KG-STRUCT-017", "KG-STRUCT-018", "META-FAIR-003"} <= set(fields)
    undeclared = sorted(rule for rule in fields if rule not in declarations.rules)
    assert undeclared == [], f"rules without a cause declaration: {undeclared}"
    kept = sorted(
        (rule, name)
        for rule, names in fields.items()
        for name in names
        if (rule, name) not in PATTERN_COUNTS
        and name in (declarations.of(rule).signature or ())
        and name not in declarations.of(rule).rename.values()
    )
    assert kept == [], f"per-element fields in a signature: {kept}"


def test_the_detection_finds_a_field_by_its_value() -> None:
    assert _element_like("#Tank1", None)
    assert _element_like(("https://example.org/fixture/n1",), None)
    assert _element_like("P-101", "P-101")
    assert not _element_like("Plant/Equipment.Tank", "Tank1")
    assert not _element_like(3, None)
