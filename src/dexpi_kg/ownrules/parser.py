"""Read and check a rule file (decision record 0014, decisions 1, 2 and 5).

The YAML is read as text only: no value is guessed to be a number, a date or a truth value, so
``010`` stays ``010`` and ``no`` stays ``no``. Before the document is built, its size, its depth
and the number of its parts are bounded, and aliases are refused, so a small file cannot unfold
into a large one. Every problem names the line; all problems of a file are reported together.
"""

from __future__ import annotations

import hashlib
import importlib.resources
import re
from collections.abc import Callable, Mapping
from functools import partial
from pathlib import Path, PurePosixPath
from typing import TypeVar

import yaml

from dexpi_kg.config.catalogue import load_catalogue, rules_by_id
from dexpi_kg.config.loader import ConfigurationError
from dexpi_kg.config.model import SEVERITY_ORDER, RuleOverride
from dexpi_kg.ownrules.model import (
    Condition,
    Group,
    LinkTest,
    OwnRule,
    OwnRuleFile,
    PropertyTest,
    RuleTest,
    UniqueTest,
)
from dexpi_kg.ownrules.names import names, property_name, suggestion
from dexpi_kg.ownrules.patterns import PatternError, TextPattern

FILE_VERSION = "1"
MAX_FILE_BYTES = 256 * 1024
MAX_RULES = 500
MAX_DEPTH = 24
MAX_PARTS = 50_000
MAX_TEXT = 1000

_PREFIX = re.compile(r"[A-Z][A-Z0-9]{1,19}")
_RULE_PART = re.compile(r"[A-Z0-9]{1,20}")
_NUMBER = re.compile(r"[+-]?\d{1,15}(\.\d{1,15})?")
_COUNT = re.compile(r"\d{1,9}")
#: ``{TagName}`` in a message.
PLACEHOLDER = re.compile(r"\{([^{}]*)\}")
#: Placeholders that are no property: the element's name, and that of the element that holds it.
SPECIAL_PLACEHOLDERS = ("name", "owner")
_TRUE = frozenset({"true", "yes", "on"})
_FALSE = frozenset({"false", "no", "off"})
_CONDITIONS = ("property", "custom_property", "link", "unique", "all", "any", "not")
_VALUE_TESTS = ("present", "equals", "one_of", "matches", "at_least", "at_most")

T = TypeVar("T")


class OwnRulesError(ConfigurationError):
    """A rule file with mistakes. ``problems`` lists every one; the text gives the first."""

    def __init__(self, file_name: str, problems: list[str]) -> None:
        self.file_name = file_name
        self.problems = tuple(problems)
        text = f"rule file {file_name}, {problems[0]}"
        if len(problems) > 1:
            text += f" (and {len(problems) - 1} more; 'dexpi-kg rules check' lists them all)"
        super().__init__(text)


class _MistakeError(Exception):
    """One mistake, at a line."""

    def __init__(self, node: yaml.Node, message: str) -> None:
        super().__init__(message)
        self.text = f"line {_line(node)}: {message}"


def _line(node: yaml.Node) -> int:
    return int(node.start_mark.line) + 1


# ------------------------------------------------------------------------------ reading YAML


def _check_shape(text: str) -> None:
    """Refuse aliases and a document that is too deep or has too many parts.

    The event stream is read without recursion, so the check itself is safe.
    """
    depth = 0
    for parts, event in enumerate(yaml.parse(text, Loader=yaml.SafeLoader), start=1):
        line = event.start_mark.line + 1
        if isinstance(event, yaml.AliasEvent) or getattr(event, "anchor", None) is not None:
            raise ValueError(f"line {line}: anchors (&) and aliases (*) are not supported")
        if isinstance(event, yaml.CollectionStartEvent):
            depth += 1
        elif isinstance(event, yaml.CollectionEndEvent):
            depth -= 1
        if depth > MAX_DEPTH:
            raise ValueError(f"line {line}: nested deeper than {MAX_DEPTH} levels")
        if parts > MAX_PARTS:
            raise ValueError(f"line {line}: the file has more than {MAX_PARTS} parts")


def _compose(raw: bytes) -> yaml.Node:
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError(f"line 1: the file is larger than {MAX_FILE_BYTES // 1024} kB")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError("line 1: the file is not UTF-8 text") from error
    try:
        _check_shape(text)
        node: yaml.Node | None = yaml.compose(text, Loader=yaml.SafeLoader)
    except yaml.MarkedYAMLError as error:
        line = error.problem_mark.line + 1 if error.problem_mark is not None else 1
        problem = error.problem or error.context or "not readable"
        raise ValueError(f"line {line}: not valid YAML: {problem}") from error
    except yaml.YAMLError as error:
        raise ValueError(f"line 1: not valid YAML: {' '.join(str(error).split())}") from error
    if node is None:
        raise ValueError("line 1: the file is empty")
    return node


Members = dict[str, yaml.Node]


def _mapping(node: yaml.Node, what: str, allowed: tuple[str, ...] | None = None) -> Members:
    if not isinstance(node, yaml.MappingNode):
        raise _MistakeError(node, f"{what} must be 'key: value' lines")
    members: Members = {}
    for key, value in node.value:
        if not isinstance(key, yaml.ScalarNode):
            raise _MistakeError(key, f"{what} has a key that is not a word")
        if allowed is not None and key.value not in allowed:
            hint = suggestion(key.value, allowed) or f" (allowed: {', '.join(allowed)})"
            raise _MistakeError(key, f"unknown key '{key.value}' in {what}{hint}")
        if key.value in members:
            raise _MistakeError(key, f"'{key.value}' is given twice in {what}")
        members[key.value] = value
    return members


def _items(node: yaml.Node, what: str) -> list[yaml.Node]:
    if not isinstance(node, yaml.SequenceNode):
        raise _MistakeError(node, f"{what} must be a list")
    if not node.value:
        raise _MistakeError(node, f"{what} must not be empty")
    return list(node.value)


def _text(node: yaml.Node, what: str) -> str:
    if not isinstance(node, yaml.ScalarNode):
        raise _MistakeError(node, f"{what} must be a text; put it in quotes if it holds {{ or [")
    value = str(node.value)
    if not value.strip():
        raise _MistakeError(node, f"{what} must not be empty")
    if len(value) > MAX_TEXT:
        raise _MistakeError(node, f"{what} is longer than {MAX_TEXT} characters")
    return value


def _sentence(node: yaml.Node, what: str) -> str:
    return " ".join(_text(node, what).split())


def _flag(node: yaml.Node, what: str) -> bool:
    value = _text(node, what).lower()
    if value in _TRUE:
        return True
    if value in _FALSE:
        return False
    raise _MistakeError(node, f"{what} must be true or false")


def _number(node: yaml.Node, what: str) -> float:
    value = _text(node, what)
    if not _NUMBER.fullmatch(value):
        raise _MistakeError(node, f"{what} must be a number such as 50 or 2.5, not '{value}'")
    return float(value)


def _count(node: yaml.Node, what: str) -> int:
    value = _text(node, what)
    if not _COUNT.fullmatch(value):
        raise _MistakeError(node, f"{what} must be a whole number, not '{value}'")
    return int(value)


def _severity(node: yaml.Node) -> str:
    value = _text(node, "'severity'")
    if value not in SEVERITY_ORDER:
        raise _MistakeError(node, f"'severity' must be one of {', '.join(SEVERITY_ORDER)}")
    return value


# ------------------------------------------------------------------------------------ names


def _known(node: yaml.Node, value: str, what: str, known: Mapping[str, object]) -> str:
    if value not in known:
        raise _MistakeError(node, f"unknown {what} '{value}'{suggestion(value, known)}")
    return value


def _class(node: yaml.Node, what: str) -> str:
    return _known(node, _text(node, what), "class", names().classes)


def _property(node: yaml.Node, what: str) -> str:
    return _known(node, property_name(_text(node, what)), "property", names().properties)


# ------------------------------------------------------------------------------- conditions


def _condition(node: yaml.Node, what: str, *, top: bool = False) -> Condition:
    members = _mapping(node, what)
    kinds = [key for key in _CONDITIONS if key in members]
    if len(kinds) != 1:
        raise _MistakeError(
            node, f"{what} needs exactly one of {', '.join(_CONDITIONS)} (use 'all' to combine)"
        )
    kind = kinds[0]
    if kind in ("all", "any"):
        _mapping(node, what, (kind,))
        items = _items(members[kind], f"'{kind}'")
        return Group(mode=kind, items=tuple(_condition(i, f"'{kind}'") for i in items))
    if kind == "not":
        _mapping(node, what, (kind,))
        return Group(mode=kind, items=(_condition(members[kind], "'not'"),))
    if kind == "unique":
        if not top:
            raise _MistakeError(node, "'unique' must stand alone in 'require'")
        _mapping(node, what, (kind,))
        return UniqueTest(name=_property(members[kind], "'unique'"))
    if kind == "link":
        return _link_test(node, members)
    return _property_test(node, members, kind)


def _link_test(node: yaml.Node, members: Members) -> LinkTest:
    _mapping(node, "a link test", ("link", "direction", "to", "at_least", "at_most"))
    direction = _text(members["direction"], "'direction'") if "direction" in members else "out"
    if direction not in ("out", "in", "any"):
        raise _MistakeError(members["direction"], "'direction' must be out, in or any")
    low = _count(members["at_least"], "'at_least'") if "at_least" in members else None
    high = _count(members["at_most"], "'at_most'") if "at_most" in members else None
    if low is None and high is None:
        low = 1
    _check_range(node, low, high)
    link = _text(members["link"], "'link'")
    return LinkTest(
        link=_known(members["link"], link, "link", names().links),
        direction=direction,
        to=_class(members["to"], "'to'") if "to" in members else None,
        at_least=low,
        at_most=high,
    )


def _check_range(node: yaml.Node, low: float | None, high: float | None) -> None:
    if low is not None and high is not None and low > high:
        raise _MistakeError(node, "'at_least' is larger than 'at_most', so nothing can pass")


def _property_test(node: yaml.Node, members: Members, kind: str) -> PropertyTest:
    _mapping(node, "a property test", (kind, *_VALUE_TESTS))
    custom = kind == "custom_property"
    name = _text(members[kind], f"'{kind}'") if custom else _property(members[kind], "'property'")
    given = [key for key in _VALUE_TESTS if key in members]
    if not given or (len(given) > 1 and set(given) != {"at_least", "at_most"}):
        raise _MistakeError(
            node,
            f"the test of '{name}' needs one of {', '.join(_VALUE_TESTS)} "
            "(at_least and at_most may stand together)",
        )
    test = members[given[0]]
    if given[0] == "present":
        return PropertyTest(name=name, custom=custom, present=_flag(test, "'present'"))
    if given[0] == "equals":
        return PropertyTest(name=name, custom=custom, one_of=(_text(test, "'equals'"),))
    if given[0] == "one_of":
        values = tuple(_text(item, "a value of 'one_of'") for item in _items(test, "'one_of'"))
        return PropertyTest(name=name, custom=custom, one_of=values)
    if given[0] == "matches":
        try:
            pattern = TextPattern(_text(test, "'matches'"))
        except PatternError as error:
            raise _MistakeError(
                test, f"'matches' is not a pattern the analyser reads: {error}"
            ) from None
        return PropertyTest(name=name, custom=custom, pattern=pattern)
    low = _number(members["at_least"], "'at_least'") if "at_least" in members else None
    high = _number(members["at_most"], "'at_most'") if "at_most" in members else None
    _check_range(node, low, high)
    return PropertyTest(name=name, custom=custom, at_least=low, at_most=high)


def tested_properties(condition: Condition | None) -> tuple[tuple[str, bool], ...]:
    """The properties a condition reads, as ``(name, custom)``, in file order."""
    if condition is None or isinstance(condition, LinkTest):
        return ()
    if isinstance(condition, Group):
        found = [p for item in condition.items for p in tested_properties(item)]
        return tuple(dict.fromkeys(found))
    return ((condition.name, condition.custom),)


# ------------------------------------------------------------------------------------ rules

_RULE_KEYS = (
    "id",
    "title",
    "severity",
    "for_each",
    "when",
    "require",
    "message",
    "why",
    "fix",
    "source",
    "enabled",
    "tests",
)


def _tests(node: yaml.Node) -> tuple[RuleTest, ...]:
    tests = []
    for item in _items(node, "'tests'"):
        members = _mapping(item, "a test", ("file", "findings"))
        for key in ("file", "findings"):
            if key not in members:
                raise _MistakeError(item, f"a test needs '{key}'")
        file = _text(members["file"], "'file'")
        path = PurePosixPath(file)
        if path.is_absolute() or ".." in path.parts or "\\" in file or ":" in file:
            raise _MistakeError(
                members["file"], "'file' must name a drawing in the folder of the rule file"
            )
        if path.suffix.lower() != ".xml":
            raise _MistakeError(members["file"], "'file' must name a DEXPI file ending in .xml")
        tests.append(RuleTest(file=file, findings=_count(members["findings"], "'findings'")))
    return tuple(tests)


def _message(node: yaml.Node, custom: frozenset[str]) -> str:
    message = _sentence(node, "'message'")
    for found in PLACEHOLDER.findall(message):
        if found in SPECIAL_PLACEHOLDERS or found in custom:
            continue
        if property_name(found) not in names().properties:
            hint = suggestion(found, (*names().properties, *SPECIAL_PLACEHOLDERS))
            raise _MistakeError(node, f"'message' has the unknown property '{{{found}}}'{hint}")
    return message


def _rule(node: yaml.Node, prefix: str) -> OwnRule:
    members = _mapping(node, "a rule", _RULE_KEYS)
    for key in ("id", "title", "for_each", "require", "message"):
        if key not in members:
            raise _MistakeError(node, f"the rule needs '{key}'")
    rule_id = _text(members["id"], "'id'")
    head, _, tail = rule_id.partition("-")
    if head != prefix or not _RULE_PART.fullmatch(tail):
        raise _MistakeError(members["id"], f"'id' must look like {prefix}-001, not '{rule_id}'")
    target = members["for_each"]
    classes = (
        tuple(_class(item, "'for_each'") for item in _items(target, "'for_each'"))
        if isinstance(target, yaml.SequenceNode)
        else (_class(target, "'for_each'"),)
    )
    require = _condition(members["require"], "'require'", top=True)
    when = _condition(members["when"], "'when'") if "when" in members else None
    custom = frozenset(
        name
        for name, is_custom in (*tested_properties(when), *tested_properties(require))
        if is_custom
    )

    def optional(key: str, read: Callable[[yaml.Node], T], default: T) -> T:
        return read(members[key]) if key in members else default

    def sentence(key: str) -> str | None:
        return _sentence(members[key], f"'{key}'") if key in members else None

    return OwnRule(
        id=rule_id,
        title=_sentence(members["title"], "'title'"),
        message=_message(members["message"], custom),
        for_each=classes,
        require=require,
        when=when,
        severity=optional("severity", _severity, "minor"),
        why=sentence("why"),
        fix=sentence("fix"),
        source=sentence("source"),
        enabled=optional("enabled", lambda n: _flag(n, "'enabled'"), True),
        tests=optional("tests", _tests, ()),
        line=_line(node),
    )


def _prefix(node: yaml.Node) -> str:
    value = _text(node, "'prefix'")
    if not _PREFIX.fullmatch(value):
        raise _MistakeError(
            node, "'prefix' must be 2 to 20 capital letters and digits, such as ACME"
        )
    reserved = {str(p).split("-")[0] for p in load_catalogue()["id_scheme"].values()} | {"PID"}
    if value in reserved:
        raise _MistakeError(
            node, f"'prefix' {value} belongs to the built-in rules; choose your own"
        )
    return value


def _built_in(key: str, node: yaml.Node) -> RuleOverride:
    known = rules_by_id()
    if key not in known:
        raise _MistakeError(node, f"unknown built-in rule '{key}'{suggestion(key, known)}")
    members = _mapping(node, f"'{key}'", ("enabled", "severity"))
    if not members:
        raise _MistakeError(node, f"'{key}' needs 'enabled' or 'severity'")
    return RuleOverride(
        enabled=_flag(members["enabled"], "'enabled'") if "enabled" in members else None,
        severity=_severity(members["severity"]) if "severity" in members else None,
    )


def parse_own_rules(raw: bytes, file_name: str) -> OwnRuleFile:
    """Check the bytes of a rule file; raises :class:`OwnRulesError` with every problem."""
    problems: list[str] = []

    def attempt(read: Callable[[], T]) -> T | None:
        try:
            return read()
        except _MistakeError as problem:
            problems.append(problem.text)
            return None

    try:
        root = _compose(raw)
    except ValueError as error:
        raise OwnRulesError(file_name, [str(error)]) from error
    top = attempt(
        lambda: _mapping(root, "the file", ("version", "prefix", "name", "rules", "built_in"))
    )
    if top is None:
        raise OwnRulesError(file_name, problems)
    version = top.get("version")
    if version is None or not isinstance(version, yaml.ScalarNode):
        problems.append(f"line {_line(root)}: the file must start with 'version: {FILE_VERSION}'")
    elif version.value != FILE_VERSION:
        problems.append(f"line {_line(version)}: 'version' must be {FILE_VERSION}")
    name = attempt(lambda: _sentence(top["name"], "'name'")) if "name" in top else file_name
    prefix = attempt(lambda: _prefix(top["prefix"])) if "prefix" in top else None

    rules: list[OwnRule] = []
    if "rules" in top:
        nodes = attempt(lambda: _items(top["rules"], "'rules'")) or []
        if "prefix" not in top:
            problems.append(f"line {_line(root)}: a file with rules needs a 'prefix'")
        if len(nodes) > MAX_RULES:
            problems.append(f"line {_line(top['rules'])}: more than {MAX_RULES} rules")
            nodes = []
        seen: dict[str, int] = {}
        for node in nodes:
            if prefix is None:  # already reported; the identifiers cannot be checked
                break
            rule = attempt(partial(_rule, node, prefix))
            if rule is None:
                continue
            if rule.id in seen:
                problems.append(f"line {rule.line}: {rule.id} is also used at line {seen[rule.id]}")
            seen.setdefault(rule.id, rule.line)
            rules.append(rule)
    built_in: dict[str, RuleOverride] = {}
    if "built_in" in top:
        entries = attempt(lambda: _mapping(top["built_in"], "'built_in'")) or {}
        for key, node in entries.items():
            override = attempt(partial(_built_in, key, node))
            if override is not None:
                built_in[key] = override
    if "rules" not in top and "built_in" not in top:
        problems.append(f"line {_line(root)}: the file needs 'rules' or 'built_in'")
    if problems:
        raise OwnRulesError(file_name, problems)
    return OwnRuleFile(
        file_name=file_name,
        name=name or file_name,
        prefix=prefix,
        rules=tuple(rules),
        built_in=dict(sorted(built_in.items())),
        sha256=hashlib.sha256(raw).hexdigest(),
    )


def load_own_rules(path: Path) -> OwnRuleFile:
    """Read and check the rule file at ``path``."""
    try:
        with path.open("rb") as source:
            raw = source.read(MAX_FILE_BYTES + 1)
    except OSError as error:
        raise ConfigurationError(
            f"cannot read the rule file {path}: {error.strerror or error}"
        ) from error
    return parse_own_rules(raw, path.name)


def starter_text() -> str:
    """The commented starter file that the Rules page offers for download."""
    source = importlib.resources.files("dexpi_kg") / "ownrules" / "starter.yaml"
    return source.read_text(encoding="utf-8")
