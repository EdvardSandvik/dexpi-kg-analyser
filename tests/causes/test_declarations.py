"""The built-in cause declarations ``rules/causes.yaml`` (decision record 0013, decision 3)."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
import yaml

from dexpi_kg.causes.declarations import load_declarations, parse_declarations
from dexpi_kg.config.catalogue import rules_by_id
from dexpi_kg.model.findings import RESERVED_RULE_IDS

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
