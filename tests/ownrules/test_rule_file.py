"""Reading and checking a rule file: every mistake is named with its line, and limits hold."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from dexpi_kg.config import ConfigurationError
from dexpi_kg.ownrules import OwnRulesError, load_own_rules, parse_own_rules
from dexpi_kg.ownrules.model import Group, LinkTest, PropertyTest, UniqueTest
from dexpi_kg.ownrules.parser import MAX_FILE_BYTES, MAX_RULES
from dexpi_kg.ownrules.patterns import PatternError, TextPattern

HEAD = "version: 1\nprefix: ACME\nrules:\n"


def rule(require: str = "{property: TagName, present: true}", **more: str) -> str:
    fields = {"id": "ACME-001", "title": "T", "for_each": "Pump", "require": require}
    fields |= {"message": "'m'"} | more
    lines = [f"{key}: {value}" for key, value in fields.items()]
    return "- " + "\n  ".join(lines) + "\n"


def problems(text: str | bytes) -> tuple[str, ...]:
    raw = text if isinstance(text, bytes) else text.encode()
    with pytest.raises(OwnRulesError) as caught:
        parse_own_rules(raw, "f.yaml")
    return caught.value.problems


def parse_one(text: str):  # type: ignore[no-untyped-def]
    return parse_own_rules((HEAD + text).encode(), "f.yaml").rules[0]


def test_a_rule_is_read_with_its_defaults() -> None:
    read = parse_one(rule())
    assert (read.id, read.for_each, read.severity, read.enabled) == (
        "ACME-001",
        ("Pump",),
        "minor",
        True,
    )
    assert read.require == PropertyTest(name="TagName", present=True)
    assert read.line == 4


def test_scalars_keep_their_spelling() -> None:
    read = parse_one(rule("{property: TagName, one_of: [010, no, 1.50, 2026-12-26]}"))
    assert read.require.one_of == ("010", "no", "1.50", "2026-12-26")


def test_conditions_are_read() -> None:
    read = parse_one(
        rule("{any: [{not: {link: HAS_NOZZLE}}, {link: CONNECTED_TO, direction: in,"
             " to: OperatedValve, at_most: 2}]}")
    )  # fmt: skip
    assert read.require == Group(
        mode="any",
        items=(
            Group(mode="not", items=(LinkTest(link="HAS_NOZZLE", at_least=1),)),
            LinkTest(link="CONNECTED_TO", direction="in", to="OperatedValve", at_most=2),
        ),
    )
    assert parse_one(rule("{unique: TagName}")).require == UniqueTest(name="TagName")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", "line 1: the file is empty"),
        ("- a", "line 1: the file must be 'key: value' lines"),
        ("version: 2\nbuilt_in: {}", "line 1: 'version' must be 1"),
        ("prefix: ACME\nbuilt_in: {}", "must start with 'version: 1'"),
        ("version: 1", "needs 'rules' or 'built_in'"),
        ("version: 1\nrules:\n" + rule(), "needs a 'prefix'"),
        ("version: 1\nprefix: acme\nrules:\n" + rule(), "line 2: 'prefix' must be"),
        ("version: 1\nprefix: DEXPI\nrules:\n" + rule(), "belongs to the built-in rules"),
        ("version: 1\nrulez: []", "unknown key 'rulez' in the file, did you mean 'rules'?"),
        ("version: 1\nversion: 1", "'version' is given twice"),
        ("version: [1", "not valid YAML"),
        (b"\xff\xfe", "not UTF-8"),
        ("version: 1\nbuilt_in: {NAME-ID-01: {enabled: no}}", "did you mean 'NAME-ID-0"),
        ("version: 1\nbuilt_in: {NAME-ID-001: {}}", "needs 'enabled' or 'severity'"),
        ("version: 1\nbuilt_in: {NAME-ID-001: {parameters: {}}}", "unknown key 'parameters'"),
        (HEAD + "- {id: ACME-001}", "line 4: the rule needs 'title'"),
        (HEAD + rule(id="OTHER-001"), "line 4: 'id' must look like ACME-001"),
        (HEAD + rule() + rule(), "line 9: ACME-001 is also used at line 4"),
        (HEAD + rule(for_each="Pmp"), "line 6: unknown class 'Pmp', did you mean 'Pump'?"),
        (HEAD + rule(severity="high"), "'severity' must be one of critical, important, minor"),
        (HEAD + rule(enabled="maybe"), "'enabled' must be true or false"),
        (HEAD + rule(message="'{TagNam}'"), "'{TagNam}', did you mean 'TagName'?"),
        (HEAD + rule("{property: TagNme, present: true}"), "line 7: unknown property 'TagNme'"),
        (HEAD + rule("{property: TagName}"), "needs one of present, equals"),
        (HEAD + rule("{property: TagName, equals: a, matches: b}"), "needs one of present"),
        (HEAD + rule("{property: TagName, at_least: 5 m}"), "must be a number such as 50"),
        (HEAD + rule("{property: TagName, at_least: 5, at_most: 2}"), "nothing can pass"),
        (HEAD + rule("{property: TagName, matches: '(?=a)'}"), "'matches' is not a pattern"),
        (HEAD + rule("{link: CONECTED_TO}"), "did you mean 'CONNECTED_TO'?"),
        (HEAD + rule("{link: CONNECTED_TO, direction: up}"), "must be out, in or any"),
        (HEAD + rule("{link: CONNECTED_TO, at_least: -1}"), "must be a whole number"),
        (HEAD + rule("{property: TagName, link: HAS_NOZZLE}"), "needs exactly one of"),
        (HEAD + rule("{any: []}"), "'any' must not be empty"),
        (HEAD + rule("{any: [{unique: TagName}]}"), "'unique' must stand alone"),
        (HEAD + rule(tests="[{file: ../a.xml, findings: 0}]"), "in the folder of the rule file"),
        (HEAD + rule(tests="[{file: /a.xml, findings: 0}]"), "in the folder of the rule file"),
        (HEAD + rule(tests="[{file: a.txt, findings: 0}]"), "ending in .xml"),
        (HEAD + rule(tests="[{file: a.xml}]"), "a test needs 'findings'"),
    ],
)
def test_a_mistake_is_named(text: str | bytes, expected: str) -> None:
    assert any(expected in problem for problem in problems(text)), problems(text)


def test_all_mistakes_are_listed_and_the_error_is_one_line() -> None:
    text = HEAD + rule(for_each="Pmp") + rule(id="ACME-002", severity="high")
    assert len(problems(text)) == 2
    with pytest.raises(ConfigurationError, match=r"line 6: .* \(and 1 more; ") as caught:
        parse_own_rules(text.encode(), "f.yaml")
    assert "\n" not in str(caught.value)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a: &x [1]\nb: *x", "anchors (&) and aliases (*)"),
        ("a: " + "[" * 5000 + "]" * 5000, "nested deeper"),
        ("a: [" + "1," * 60_000 + "]", "more than 50000 parts"),
        ("#" * (MAX_FILE_BYTES + 1), "larger than 256 kB"),
        (HEAD + "- {}\n" * (MAX_RULES + 1), "more than 500 rules"),
    ],
)
def test_limits(text: str, expected: str) -> None:
    started = time.monotonic()
    assert expected in problems(text)[0]
    assert time.monotonic() - started < 10


def test_yaml_tags_construct_nothing() -> None:
    read = parse_one(rule(title="!!python/object/apply:os.system ['x']", id="ACME-001").replace(
        "['x']", "x"))  # fmt: skip
    assert read.title == "x"


def test_a_missing_file_is_a_configuration_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="cannot read the rule file"):
        load_own_rules(tmp_path / "none.yaml")


def test_patterns_match_the_whole_text_in_linear_time() -> None:
    assert TextPattern("^P[0-9]{4}$").matches("P4711")
    assert not TextPattern("P[0-9]{4}").matches("P4711A")
    started = time.monotonic()
    assert not TextPattern("(a+)+b").matches("a" * 5000)
    assert time.monotonic() - started < 1
    with pytest.raises(PatternError, match="longer than"):
        TextPattern("a" * 501)
