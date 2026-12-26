"""The known-causes file: the user's classification of causes (decision record 0013, decision 5).

The file is YAML, described by ``src/dexpi_kg/schemas/known-causes.schema.json`` and checked here
(the schema library is not a runtime dependency); every problem is a
:class:`~dexpi_kg.config.ConfigurationError` that names the entry, so the command-line tool exits
with code 2. Example::

    version: 1
    causes:
    - rule: META-FAIR-002
      evidence: {missingItems: [revisionNumber, drawingName]}
      origin: {vendor: Example Software}
      classification: defect
      reason: The export tool writes no revision number and no drawing name.
    - cause_id: C-0123456789abcdef
      classification: expected
      reason: Instrument air is supplied from a header that is not drawn.
      source: Project drawing standard, section 4.2
    supply_texts: [HYD/S, HYD/R]

An entry matches a cause when every member it gives agrees with the cause: ``cause_id`` with the
identifier, ``rule`` with the signature's ``ruleId``, and each member of ``evidence``, ``origin``
and ``recognised`` with the member of the same name in the signature (exact values of the same
type: ``true`` does not match ``1`` and ``"1"`` does not match ``1``; a list is compared as a
list, item by item). An evidence value is a string, an integer, a boolean or a list of these, as
in the findings; a decimal number is refused with a clear message, because no finding holds one
(a ratio such as ``ratioPercent`` is a string in ``findings.json``). An entry must give
``cause_id`` or ``rule``. The first matching entry in file order classifies the cause; it wins
over a built-in recogniser. ``expected`` needs a ``source``. ``supply_texts`` adds texts to those
the recogniser ``instrument-supply`` takes for an instrument supply; a drawn text matches one as a
whole, upper case, without ``/`` and ``.`` and with its words separated by one space (``HYD/S``
matches ``hyd/s`` but not ``HYD/S 5 bar``).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from dexpi_kg.config.loader import ConfigurationError

#: The version of the known-causes file format this analyser reads.
KNOWN_CAUSES_VERSION = 1
#: Classifications a user may give.
USER_CLASSIFICATIONS: tuple[str, ...] = ("defect", "expected", "unclassified")
_CAUSE_ID = re.compile(r"^C-[0-9a-f]{16}$")
_ENTRY_KEYS = {
    "cause_id",
    "rule",
    "evidence",
    "origin",
    "recognised",
    "classification",
    "reason",
    "source",
}
_ORIGIN_KEYS = {"system", "vendor", "version"}


@dataclass(frozen=True, slots=True, kw_only=True)
class KnownCause:
    """One entry of the file; ``index`` is its position, counted from 1."""

    index: int
    classification: str
    reason: str
    source: str | None = None
    cause_id: str | None = None
    rule: str | None = None
    evidence: Mapping[str, Any] = field(default_factory=dict)
    origin: Mapping[str, str] = field(default_factory=dict)
    recognised: Mapping[str, str] = field(default_factory=dict)

    def matches(self, cause_id: str, signature: Mapping[str, Any]) -> bool:
        """Whether every member the entry gives agrees with the cause."""
        if self.cause_id is not None and self.cause_id != cause_id:
            return False
        if self.rule is not None and self.rule != signature["ruleId"]:
            return False
        for part, wanted in (
            ("evidence", self.evidence),
            ("origin", self.origin),
            ("recognised", self.recognised),
        ):
            given = signature[part]
            for key, value in wanted.items():
                if key not in given or not same_value(given[key], value):
                    return False
        return True


def same_value(given: Any, wanted: Any) -> bool:
    """Whether a signature value equals an entry's value: of the same type (a boolean is not an
    integer, a string is not a number), a list item by item."""
    if isinstance(given, (list, tuple)) or isinstance(wanted, (list, tuple)):
        return (
            isinstance(given, (list, tuple))
            and isinstance(wanted, (list, tuple))
            and len(given) == len(wanted)
            and all(same_value(a, b) for a, b in zip(given, wanted, strict=True))
        )
    return type(given) is type(wanted) and bool(given == wanted)


@dataclass(frozen=True, slots=True, kw_only=True)
class KnownCauses:
    """The parsed file and the SHA-256 of its bytes (it enters the configuration hash)."""

    entries: tuple[KnownCause, ...] = ()
    supply_texts: tuple[str, ...] = ()
    sha256: str = ""

    def first_match(self, cause_id: str, signature: Mapping[str, Any]) -> KnownCause | None:
        """The first entry in file order that matches the cause, or ``None``."""
        for entry in self.entries:
            if entry.matches(cause_id, signature):
                return entry
        return None


def _fail(where: str, message: str) -> ConfigurationError:
    return ConfigurationError(f"known-causes file, {where}: {message}")


def _text(entry: Mapping[str, Any], key: str, where: str, *, required: bool) -> str | None:
    value = entry.get(key)
    if value is None:
        if required:
            raise _fail(where, f"'{key}' is required")
        return None
    if not isinstance(value, str) or not value.strip():
        raise _fail(where, f"'{key}' must be a non-empty string")
    return " ".join(value.split())


def _scalar(value: Any) -> bool:
    return isinstance(value, (str, int, bool))


def _has_decimal(value: Any) -> bool:
    items = value if isinstance(value, list) else [value]
    return any(isinstance(item, float) for item in items)


def _scalar_or_list(value: Any) -> bool:
    if _scalar(value):
        return True
    return isinstance(value, list) and all(_scalar(item) for item in value)


def _members(
    entry: Mapping[str, Any], key: str, where: str, allowed: set[str] | None = None
) -> dict[str, Any]:
    value = entry.get(key, {})
    if not isinstance(value, dict):
        raise _fail(where, f"'{key}' must be a mapping")
    for name, item in value.items():
        if not isinstance(name, str) or (allowed is not None and name not in allowed):
            names = ", ".join(sorted(allowed or ()))
            raise _fail(where, f"'{key}' has the unknown member {name!r} (allowed: {names})")
        if allowed is None and _has_decimal(item):
            raise _fail(
                where,
                f"'{key}.{name}' is a decimal number, which no finding's evidence holds; write "
                "the value as findings.json gives it (a ratio is a string, for example '12.5')",
            )
        if not _scalar_or_list(item) or (allowed is not None and not isinstance(item, str)):
            raise _fail(where, f"'{key}.{name}' must be a string, integer, boolean or a list")
    return dict(value)


def _entry(raw: Any, index: int) -> KnownCause:
    where = f"cause {index}"
    if not isinstance(raw, dict):
        raise _fail(where, "must be a mapping")
    for key in raw:
        if key not in _ENTRY_KEYS:
            allowed = ", ".join(sorted(_ENTRY_KEYS))
            raise _fail(where, f"unknown member {key!r} (allowed: {allowed})")
    cause_id = _text(raw, "cause_id", where, required=False)
    if cause_id is not None and not _CAUSE_ID.match(cause_id):
        raise _fail(where, f"'cause_id' must look like C-0123456789abcdef, not {cause_id!r}")
    rule = _text(raw, "rule", where, required=False)
    if cause_id is None and rule is None:
        raise _fail(where, "give 'cause_id' or 'rule'")
    classification = _text(raw, "classification", where, required=True)
    if classification not in USER_CLASSIFICATIONS:
        raise _fail(where, f"'classification' must be one of {', '.join(USER_CLASSIFICATIONS)}")
    reason = _text(raw, "reason", where, required=True)
    source = _text(raw, "source", where, required=classification == "expected")
    assert classification is not None  # checked as required above
    assert reason is not None
    return KnownCause(
        index=index,
        classification=classification,
        reason=reason,
        source=source,
        cause_id=cause_id,
        rule=rule,
        evidence=_members(raw, "evidence", where),
        origin=_members(raw, "origin", where, _ORIGIN_KEYS),
        recognised=_members(raw, "recognised", where, {"openEnd"}),
    )


def parse_known_causes(data: Any, *, sha256: str = "") -> KnownCauses:
    """Check the parsed YAML data of a known-causes file."""
    if not isinstance(data, dict):
        raise _fail("top level", "must be a mapping with 'version' and 'causes'")
    for key in data:
        if key not in {"version", "causes", "supply_texts"}:
            raise _fail("top level", f"unknown member {key!r}")
    if data.get("version") != KNOWN_CAUSES_VERSION:
        raise _fail("top level", f"'version' must be {KNOWN_CAUSES_VERSION}")
    causes = data.get("causes", [])
    if not isinstance(causes, list):
        raise _fail("top level", "'causes' must be a list")
    texts = data.get("supply_texts", [])
    if not isinstance(texts, list) or not all(isinstance(t, str) and t.strip() for t in texts):
        raise _fail("top level", "'supply_texts' must be a list of non-empty strings")
    return KnownCauses(
        entries=tuple(_entry(raw, index) for index, raw in enumerate(causes, start=1)),
        supply_texts=tuple(sorted({" ".join(t.split()) for t in texts})),
        sha256=sha256,
    )


def load_known_causes(path: Path) -> KnownCauses:
    """Read and check the known-causes file at ``path``."""
    try:
        raw = path.read_bytes()
    except OSError as error:
        raise ConfigurationError(
            f"cannot read the known-causes file {path}: {error.strerror or error}"
        ) from error
    try:
        data = yaml.safe_load(raw.decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as error:
        raise ConfigurationError(f"invalid known-causes file {path}: {error}") from error
    return parse_known_causes(data, sha256=hashlib.sha256(raw).hexdigest())
