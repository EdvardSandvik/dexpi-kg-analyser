"""Tests for rules/catalogue.yaml (FR-RUL-001 to FR-RUL-012, ADR-0011).

The catalogue is the single source of truth for the analysis rules. These tests check the catalogue
as data: schema validity, ID scheme, kind and severity policy, sources, requirement coverage and
fixture declarations. Running the rules against the fixtures is tested in ``tests/rules/``.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CATALOGUE_PATH = ROOT / "rules" / "catalogue.yaml"
SCHEMA_PATH = ROOT / "rules" / "catalogue.schema.json"
SOURCES_PATH = ROOT / "docs" / "sources.md"
REQUIREMENTS_PATH = ROOT / "docs" / "requirements.md"

PREFIX = {
    "A": "DEXPI-CONF",
    "C": "KG-STRUCT",
    "D": "NAME-ID",
    "E": "META-FAIR",
}

# OOPS! importance levels (source key oops-catalogue); Minor, Important,
# Critical map one-to-one to the severities (requirements section 1 and FR-RUL-012).
OOPS_LEVEL = {
    "P02": "minor",
    "P04": "minor",
    "P05": "critical",
    "P06": "critical",
    "P08": "minor",
    "P10": "important",
    "P11": "important",
    "P13": "minor",
    "P19": "critical",
    "P20": "minor",
    "P22": "minor",
    "P24": "important",
    "P32": "minor",
    "P34": "important",
    "P35": "important",
    "P36": "minor",
    "P38": "important",
    "P39": "critical",
    "P40": "critical",
    "P41": "important",
}

# Sources that carry normative text: a `standard` rule needs at least one of them (brief 8.1).
NORMATIVE_KEYS = {
    "spec13",
    "spec14",
    "proteus-411rc1-xsd",
    "proteus-41-xsd",
    "proteus-42-xsd",
    "rdf11-concepts",
    "spec201",
    "spec201-models",
    "gl-spec-src",
}

# test list for the default tag pattern of NAME-ID-019 (FR-CFG-004).
TAGS_VALID = [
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
]
TAGS_INVALID = [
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
]


# -------------------- helpers
def _load_catalogue() -> dict[str, Any]:
    with CATALOGUE_PATH.open(encoding="utf-8") as handle:
        data = yaml.safe_load(handle)
    assert isinstance(data, dict)
    return data


def _load_schema() -> dict[str, Any]:
    with SCHEMA_PATH.open(encoding="utf-8") as handle:
        data = json.load(handle)
    assert isinstance(data, dict)
    return data


def _type_ok(value: Any, name: str) -> bool:
    if name == "string":
        return isinstance(value, str)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "null":
        return value is None
    raise AssertionError(f"unsupported type in schema: {name}")


def _validate(value: Any, schema: dict[str, Any], root: dict[str, Any], path: str) -> list[str]:
    """Validate against the subset of JSON Schema that catalogue.schema.json uses.

    Supported: $ref (local $defs), type, enum, const, required, properties, additionalProperties
    (false or a schema), items, minItems, minLength, pattern, uniqueItems. The repository does not
    declare a JSON Schema library, so the test carries this small validator; if `jsonschema` is
    installed the full validator is also run (see test_catalogue_validates_with_jsonschema).
    """
    if "$ref" in schema:
        target: Any = root
        for part in schema["$ref"].removeprefix("#/").split("/"):
            target = target[part]
        return _validate(value, target, root, path)
    errors: list[str] = []
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(value, n) for n in names):
            return [f"{path}: expected type {names}, got {type(value).__name__}"]
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: expected {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} not in {schema['enum']}")
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            errors.append(f"{path}: shorter than {schema['minLength']}")
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: {value!r} does not match {schema['pattern']}")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        if schema.get("uniqueItems"):
            dumped = [json.dumps(v, sort_keys=True) for v in value]
            if len(set(dumped)) != len(dumped):
                errors.append(f"{path}: duplicate items")
        if "items" in schema:
            for i, item in enumerate(value):
                errors.extend(_validate(item, schema["items"], root, f"{path}[{i}]"))
    if isinstance(value, dict):
        for name in schema.get("required", []):
            if name not in value:
                errors.append(f"{path}: missing required property {name!r}")
        props = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        for key, item in value.items():
            if key in props:
                errors.extend(_validate(item, props[key], root, f"{path}.{key}"))
            elif extra is False:
                errors.append(f"{path}: unexpected property {key!r}")
            elif isinstance(extra, dict):
                errors.extend(_validate(item, extra, root, f"{path}.{key}"))
    return errors


def _source_table() -> dict[str, str]:
    """Return key -> status text for every row of the tables in docs/sources.md."""
    table: dict[str, str] = {}
    for line in SOURCES_PATH.read_text(encoding="utf-8").splitlines():
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6 or cells[0] in {"Key", ""} or set(cells[0]) <= {"-"}:
            continue
        table[cells[0]] = cells[4]
    return table


def _requirement_ids() -> set[str]:
    """IDs that open a table row in docs/requirements.md."""
    found: set[str] = set()
    for line in REQUIREMENTS_PATH.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\| ((?:FR|NFR)-[A-Z]+-[A-Z0-9]+) \|", line)
        if match:
            found.add(match.group(1))
    return found


def _withdrawn_requirement_ids() -> set[str]:
    """IDs of requirement rows that the requirements document marks as withdrawn.

    Rule category B (P&ID topology) was dropped by user decision on 2026-10-08; FR-RUL-B1 to B3
    stay as rows marked withdrawn, so no rule has to cover them.
    """
    found: set[str] = set()
    for line in REQUIREMENTS_PATH.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\| ((?:FR|NFR)-[A-Z]+-[A-Z0-9]+) \|", line)
        if match and re.search(r"withdrawn", line, re.IGNORECASE):
            found.add(match.group(1))
    # FR-RUL-B1 to B3 are withdrawn even if a row is not (yet) marked so: no category B exists.
    return found | {"FR-RUL-B1", "FR-RUL-B2", "FR-RUL-B3"}


def _known_deviation_ids() -> set[str]:
    found: set[str] = set()
    for line in REQUIREMENTS_PATH.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^\| (KD-[0-9]+) \|", line)
        if match:
            found.add(match.group(1))
    return found


@pytest.fixture(scope="module")
def catalogue() -> dict[str, Any]:
    return _load_catalogue()


@pytest.fixture(scope="module")
def all_rules(catalogue: dict[str, Any]) -> list[dict[str, Any]]:
    """Every entry, including the withdrawn ones."""
    return list(catalogue["rules"])


@pytest.fixture(scope="module")
def rules(all_rules: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The active rules; a withdrawn rule has no fixtures or implementation."""
    return [r for r in all_rules if r.get("status", "active") == "active"]


# -------------------- withdrawn rules
def test_a_withdrawn_rule_has_a_reason_a_date_and_no_fixtures(
    all_rules: list[dict[str, Any]],
) -> None:
    withdrawn = [r for r in all_rules if r.get("status") == "withdrawn"]
    assert [r["id"] for r in withdrawn] == ["DEXPI-CONF-006", "KG-STRUCT-006"]
    for rule in withdrawn:
        assert len(rule["withdrawn_reason"]) >= 20, rule["id"]
        assert re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", rule["withdrawn_on"]), rule["id"]
        for fixture in rule["fixtures"].values():
            assert fixture["status"] == "withdrawn", rule["id"]
            assert not (ROOT / fixture["path"]).exists(), fixture["path"]
        assert not (ROOT / "tests" / "fixtures" / "rules" / rule["id"]).exists(), rule["id"]


def test_only_a_withdrawn_rule_has_withdrawal_fields_or_withdrawn_fixtures(
    all_rules: list[dict[str, Any]],
) -> None:
    for rule in all_rules:
        if rule.get("status", "active") == "active":
            assert "withdrawn_reason" not in rule, rule["id"]
            assert "withdrawn_on" not in rule, rule["id"]
            for fixture in rule["fixtures"].values():
                assert fixture["status"] != "withdrawn", rule["id"]


# -------------------- schema (FR-RUL-001)
def test_catalogue_validates_against_schema(catalogue: dict[str, Any]) -> None:
    schema = _load_schema()
    errors = _validate(catalogue, schema, schema, "$")
    assert not errors, "\n".join(errors[:20])


def test_catalogue_validates_with_jsonschema(catalogue: dict[str, Any]) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    schema = _load_schema()
    jsonschema.Draft202012Validator.check_schema(schema)
    jsonschema.Draft202012Validator(schema).validate(catalogue)


def test_schema_requires_a_reason_and_a_date_for_a_withdrawn_rule(
    catalogue: dict[str, Any],
) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    validator = jsonschema.Draft202012Validator(_load_schema())
    for field in ("withdrawn_reason", "withdrawn_on"):
        mutated = copy.deepcopy(catalogue)
        withdrawn = [r for r in mutated["rules"] if r.get("status") == "withdrawn"]
        assert withdrawn, "the catalogue has a withdrawn rule"
        del withdrawn[0][field]
        assert list(validator.iter_errors(mutated)), field
    mutated = copy.deepcopy(catalogue)
    mutated["rules"][0]["status"] = "withdrawn"  # an active rule turned withdrawn without a reason
    mutated["rules"][0].pop("withdrawn_reason", None)
    assert list(validator.iter_errors(mutated))


def test_schema_rejects_each_missing_rule_field(catalogue: dict[str, Any]) -> None:
    schema = _load_schema()
    required = schema["$defs"]["rule"]["required"]
    assert {"id", "title", "description", "rationale", "category", "severity", "kind"} <= set(
        required
    )
    assert {"sources", "detection", "fixtures", "fix_hint"} <= set(required)
    for field in required:
        mutated = copy.deepcopy(catalogue)
        del mutated["rules"][0][field]
        assert _validate(mutated, schema, schema, "$"), f"removing {field} was not detected"


def test_schema_rejects_bad_enum_values(catalogue: dict[str, Any]) -> None:
    schema = _load_schema()
    for field, bad in (("kind", "standardish"), ("severity", "high"), ("category", "F")):
        mutated = copy.deepcopy(catalogue)
        mutated["rules"][0][field] = bad
        assert _validate(mutated, schema, schema, "$"), f"bad {field} not detected"


# -------------------- IDs
def test_ids_unique_and_well_formed(all_rules: list[dict[str, Any]]) -> None:
    ids = [r["id"] for r in all_rules]
    assert len(ids) == len(set(ids)), "duplicate rule IDs"
    for rule in all_rules:
        prefix = PREFIX[rule["category"]]
        assert re.fullmatch(rf"{prefix}-[0-9]{{3}}", rule["id"]), rule["id"]


def test_ids_are_numbered_without_gaps(all_rules: list[dict[str, Any]]) -> None:
    """A withdrawn rule keeps its number, so identifiers are never reused."""
    for prefix in PREFIX.values():
        numbers = sorted(
            int(r["id"].rsplit("-", 1)[1]) for r in all_rules if r["id"].startswith(prefix)
        )
        assert numbers, f"no rule with prefix {prefix}"
        assert numbers == list(range(1, len(numbers) + 1)), prefix


def test_id_scheme_matches_prefix_table(catalogue: dict[str, Any]) -> None:
    assert catalogue["id_scheme"] == PREFIX


def test_every_finding_category_has_a_name(catalogue: dict[str, Any]) -> None:
    """One name per finding category, the source for report.html and docs/rules/.

    ``own`` marks the findings of a user's own rule file, which is not in the catalogue.
    """
    from dexpi_kg.model.findings import CATEGORIES

    assert set(catalogue["category_names"]) == set(CATEGORIES) - {"own"}
    assert all(name.strip() == name and name for name in catalogue["category_names"].values())


def test_every_category_has_rules(rules: list[dict[str, Any]]) -> None:
    assert {r["category"] for r in rules} == set(PREFIX)


def test_category_b_is_dropped(catalogue: dict[str, Any], rules: list[dict[str, Any]]) -> None:
    # User decision 2026-10-08: the analyser flags faults traceable in the file or the KG, it does
    # not judge P&ID design. No category B, no PID-TOPO rule, no coverage claim for FR-RUL-B1..3.
    assert set(PREFIX) == {"A", "C", "D", "E"}
    assert "B" not in catalogue["id_scheme"]
    assert not any(r["id"].startswith("PID-TOPO") or r["category"] == "B" for r in rules)
    covered = {req for r in rules for req in r["requirements"]}
    assert not covered & {"FR-RUL-B1", "FR-RUL-B2", "FR-RUL-B3"}
    assert "PID-TOPO" not in CATALOGUE_PATH.read_text(encoding="utf-8")


def test_version_labels_are_family_strings(rules: list[dict[str, Any]]) -> None:
    # A version value is exactly '1.3', '1.4' or '2.0'.
    for rule in rules:
        for version in rule["applies_to_versions"]:
            assert version in {"1.3", "1.4", "2.0"}, f"{rule['id']}: {version!r}"


def test_the_raw_xml_rules_read_one_serialisation(rules: list[dict[str, Any]]) -> None:
    # A raw-xml rule reads either Proteus XML (1.3, 1.4) or DEXPI XML (2.0), never both: the engine
    # runs it only on files of its serialisation (decision record 0003, amendment of 2026-12-22).
    for rule in rules:
        if rule["detection"]["layer"] == "raw-xml":
            versions = set(rule["applies_to_versions"])
            assert versions in ({"1.3", "1.4"}, {"2.0"}), rule["id"]


def test_every_active_rule_applies_to_both_proteus_versions(rules: list[dict[str, Any]]) -> None:
    # Except the rules for DEXPI XML only, which read the 2.0 serialisation.
    for rule in rules:
        if set(rule["applies_to_versions"]) == {"2.0"}:
            assert rule["detection"]["layer"] == "raw-xml", rule["id"]
            continue
        assert {"1.3", "1.4"} <= set(rule["applies_to_versions"]), rule["id"]


#: The rules for DEXPI XML only (catalogue 1.13.0, rules/README.md "DEXPI 2.0").
DEXPI_XML_RULES = {f"DEXPI-CONF-{n:03d}" for n in range(39, 48)}


def test_the_dexpi_2_rule_set_is_the_audited_one(rules: list[dict[str, Any]]) -> None:
    # rules/README.md, "DEXPI 2.0": the rules that apply to a 2.0 file. A change needs the audit.
    model_rules = {"001", "025", "028", "029", "030", "031", "032", "035", "038"}
    expected = (
        {f"DEXPI-CONF-{n}" for n in model_rules}
        | DEXPI_XML_RULES
        | {
            r["id"]
            for r in rules
            if r["category"] in {"C", "D", "E"}
            and r.get("status", "active") == "active"
            and r["id"] != "META-FAIR-004"
        }
    )
    found = {
        r["id"]
        for r in rules
        if "2.0" in r["applies_to_versions"] and r.get("status", "active") == "active"
    }
    assert found == expected
    assert len(found) == 71
    only_2 = {r["id"] for r in rules if set(r["applies_to_versions"]) == {"2.0"}}
    assert only_2 == DEXPI_XML_RULES


# -------------------- kinds and sources
def test_standard_and_best_practice_have_sources(rules: list[dict[str, Any]]) -> None:
    for rule in rules:
        if rule["kind"] in {"standard", "best-practice"}:
            assert rule["sources"], f"{rule['id']} ({rule['kind']}) has no source"


def test_standard_rules_have_normative_locator_and_verified_sources(
    rules: list[dict[str, Any]],
) -> None:
    table = _source_table()
    for rule in rules:
        if rule["kind"] != "standard":
            continue
        keys = {s["key"] for s in rule["sources"]}
        assert keys & NORMATIVE_KEYS, f"{rule['id']}: standard rule without a normative source"
        for source in rule["sources"]:
            assert "UNVERIFIED" not in source["locator"], rule["id"]
            status = table.get(source["key"], "")
            assert not status.startswith("UNVERIFIED"), (
                f"{rule['id']} cites UNVERIFIED source {source['key']}"
            )


def test_source_keys_resolve_in_sources_or_pending_list(
    catalogue: dict[str, Any], rules: list[dict[str, Any]]
) -> None:
    known = set(_source_table())
    pending = {p["key"] for p in catalogue["pending_sources"]}
    used = {s["key"] for r in rules for s in r["sources"]}
    unknown = used - known - pending
    assert not unknown, f"source keys in neither docs/sources.md nor pending_sources: {unknown}"


def test_pending_sources_are_used_and_not_yet_merged(
    catalogue: dict[str, Any], rules: list[dict[str, Any]]
) -> None:
    used = {s["key"] for r in rules for s in r["sources"]}
    pending = {p["key"] for p in catalogue["pending_sources"]}
    assert not pending - used, f"pending_sources not used by any rule: {pending - used}"
    assert not pending & set(_source_table()), "merged keys must be removed from pending_sources"


def test_every_source_key_exists_in_sources_md(
    catalogue: dict[str, Any], rules: list[dict[str, Any]]
) -> None:
    # pending_sources lists keys that are proposed but not yet in docs/sources.md; it is empty.
    if catalogue["pending_sources"]:
        pytest.xfail("keys in pending_sources are not yet merged into docs/sources.md")
    known = set(_source_table())
    used = {s["key"] for r in rules for s in r["sources"]}
    assert used <= known, f"missing from docs/sources.md: {sorted(used - known)}"


def test_heuristics_are_disabled_or_minor(rules: list[dict[str, Any]]) -> None:
    for rule in rules:
        if rule["kind"] == "heuristic":
            assert (not rule["enabled_by_default"]) or rule["severity"] == "minor", rule["id"]


def test_heuristic_is_never_labelled_standard(rules: list[dict[str, Any]]) -> None:
    for rule in rules:
        if rule["kind"] == "standard":
            blob = " ".join([rule["title"], rule["description"], rule["rationale"]]).lower()
            assert "heuristic reading" not in blob, rule["id"]
            assert "practice only" not in blob, rule["id"]


def test_oops_default_severity_follows_pitfall_level(rules: list[dict[str, Any]]) -> None:
    for rule in rules:
        pitfalls = rule.get("oops_pitfalls", [])
        cited = {
            m
            for s in rule["sources"]
            if s["key"] == "oops-catalogue"
            for m in re.findall(r"\bP[0-9]{2}\b", s["locator"])
        }
        assert set(pitfalls) == cited, f"{rule['id']}: oops_pitfalls differ from the cited pitfalls"
        for pitfall in pitfalls:
            assert pitfall in OOPS_LEVEL, f"{rule['id']}: unknown pitfall {pitfall}"
        if rule["kind"] in {"standard", "best-practice"} and pitfalls:
            levels = {OOPS_LEVEL[p] for p in pitfalls}
            assert levels == {rule["severity"]}, (
                f"{rule['id']}: severity {rule['severity']} differs from OOPS! level(s) {levels}"
            )


# -------------------- layers (FR-RUL-007)
def test_only_category_a_uses_xsd_or_raw_xml(rules: list[dict[str, Any]]) -> None:
    for rule in rules:
        layer = rule["detection"]["layer"]
        if layer in {"xsd", "raw-xml"}:
            assert rule["category"] == "A", f"{rule['id']} uses layer {layer}"


def test_layer_is_consistent_with_subject_and_method(rules: list[dict[str, Any]]) -> None:
    for rule in rules:
        det = rule["detection"]
        if det["layer"] == "xsd":
            assert det["method"] == "xsd", rule["id"]
        if det["method"] == "xsd":
            assert det["layer"] == "xsd", rule["id"]
        if det["layer"] == "raw-xml":
            assert det["subject"] == "source-file", rule["id"]
        if det["subject"] in {"kg-instance", "kg-schema", "rdf-view", "run-metadata"}:
            assert det["layer"] in {"kg", "model"}, rule["id"]
        if det["subject"] == "kg-schema":
            assert det["layer"] == "kg", rule["id"]


# -------------------- requirements coverage
def test_requirements_referenced_by_rules_exist(rules: list[dict[str, Any]]) -> None:
    ids = _requirement_ids()
    for rule in rules:
        for req in rule["requirements"]:
            assert req in ids, f"{rule['id']} cites unknown requirement {req}"


def test_every_fr_rul_requirement_is_covered(
    catalogue: dict[str, Any], rules: list[dict[str, Any]]
) -> None:
    withdrawn = _withdrawn_requirement_ids()
    fr_rul = {r for r in _requirement_ids() if r.startswith("FR-RUL-")} - withdrawn
    assert fr_rul, "no FR-RUL rows found in docs/requirements.md"
    by_rule = {req for rule in rules for req in rule["requirements"]}
    cross = set(catalogue["cross_cutting_requirements"])
    missing = fr_rul - by_rule - cross
    assert not missing, f"FR-RUL requirements without a rule or a cross-cutting entry: {missing}"


def test_category_requirements_are_covered_by_rules(rules: list[dict[str, Any]]) -> None:
    category_reqs = {
        r
        for r in _requirement_ids() - _withdrawn_requirement_ids()
        if re.fullmatch(r"FR-RUL-[A-E][0-9]", r)
    }
    by_rule = {req for rule in rules for req in rule["requirements"]}
    assert category_reqs <= by_rule, f"no rule for {sorted(category_reqs - by_rule)}"


def test_cross_cutting_entries_cover_the_engine_requirements(catalogue: dict[str, Any]) -> None:
    expected = {f"FR-RUL-{n:03d}" for n in range(1, 13)}
    assert set(catalogue["cross_cutting_requirements"]) == expected


def test_category_a1_has_enough_standard_rules(rules: list[dict[str, Any]]) -> None:
    a1 = [r for r in rules if "FR-RUL-A1" in r["requirements"] and r["kind"] == "standard"]
    assert len(a1) >= 5


# -------------------- fixtures (FR-RUL-004)
def test_every_rule_declares_positive_and_negative_fixtures(rules: list[dict[str, Any]]) -> None:
    for rule in rules:
        fixtures = rule["fixtures"]
        pos, neg = fixtures["positive"], fixtures["negative"]
        prefix = f"tests/fixtures/rules/{rule['id']}/"
        assert pos["path"].startswith(prefix), rule["id"]
        assert neg["path"].startswith(prefix), rule["id"]
        assert pos["path"] != neg["path"], rule["id"]
        for fixture in (pos, neg):
            if fixture["status"] == "present":
                assert (ROOT / fixture["path"]).is_file(), fixture["path"]


def test_planned_fixtures_are_not_claimed_present(rules: list[dict[str, Any]]) -> None:
    for rule in rules:
        for fixture in rule["fixtures"].values():
            exists = (ROOT / fixture["path"]).is_file()
            assert (fixture["status"] == "present") == exists, fixture["path"]


# -------------------- known deviations (FR-RUL-010)
def test_known_deviation_references_exist(rules: list[dict[str, Any]]) -> None:
    kd_ids = _known_deviation_ids()
    for rule in rules:
        for kd in rule["known_deviations"]:
            assert kd in kd_ids, f"{rule['id']} cites unknown {kd}"


def test_the_version_value_rules_are_standard_and_minor_without_known_deviations(
    rules: list[dict[str, Any]],
) -> None:
    # KD-1, KD-2 and KD-5 were withdrawn by the user decision of 2026-10-11.
    by_id = {r["id"]: r for r in rules}
    assert not {"KD-1", "KD-2", "KD-5"} & {kd for r in rules for kd in r["known_deviations"]}
    for rule_id in ("DEXPI-CONF-005",):
        rule = by_id[rule_id]
        assert rule["kind"] == "standard", rule_id
        assert rule["severity"] == "minor", rule_id
        assert rule["enabled_by_default"] is True, rule_id


def test_standard_rules_are_not_disabled(rules: list[dict[str, Any]]) -> None:
    # FR-RUL-010 (a) and (3): a standard rule is not disabled because examples trigger it.
    for rule in rules:
        if rule["kind"] == "standard":
            assert rule["enabled_by_default"] is True, rule["id"]


def test_measured_expectations_have_a_basis(rules: list[dict[str, Any]]) -> None:
    for rule in rules:
        expectation = rule["official_examples"]
        assert expectation["basis"].strip(), rule["id"]
        # Every rule was measured: none is "unmeasured", and the basis gives the count.
        assert expectation["expectation"] in {"fires", "silent"}, rule["id"]
        assert re.search(
            r"measured by (brief "
            r"(056 on 2026-10-10|067 on 2026-10-11|071 on 2026-10-12|078 on 2026-10-17"
            r"|079 on 2026-10-18|092 on 2026-10-20)|catalogue 1\.13\.0 on 2026-12-22): "
            r"\d+ findings in \d+ of 35 files",
            expectation["basis"],
        ), rule["id"]


# -------------------- parameters
def test_parameter_names_unique_and_regex_defaults_compile(rules: list[dict[str, Any]]) -> None:
    for rule in rules:
        names = [p["name"] for p in rule["parameters"]]
        assert len(names) == len(set(names)), rule["id"]
        for param in rule["parameters"]:
            if param["type"] == "regex":
                re.compile(param["default"])


def test_default_tag_pattern_matches_the_documented_examples(rules: list[dict[str, Any]]) -> None:
    rule = next(r for r in rules if r["id"] == "NAME-ID-019")
    pattern = next(p["default"] for p in rule["parameters"] if p["name"] == "pattern")
    compiled = re.compile(pattern)
    assert all(compiled.fullmatch(t) for t in TAGS_VALID)
    assert not any(compiled.fullmatch(t) for t in TAGS_INVALID)
    assert rule["kind"] == "heuristic"


def test_iri_policy_regexes_follow_fr_kg_003(rules: list[dict[str, Any]]) -> None:
    by_id = {r["id"]: r for r in rules}
    version = re.compile(next(p["default"] for p in by_id["NAME-ID-013"]["parameters"]))
    ext = re.compile(next(p["default"] for p in by_id["NAME-ID-012"]["parameters"]))
    assert version.search("v1")
    assert version.search("V2.1")
    assert not version.search("a3v9f")
    assert ext.search("model.xml")
    assert ext.search("graph.TTL")
    assert not ext.search("n3xmlq")
