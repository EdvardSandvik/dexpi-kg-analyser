"""One definition of 'the same version family' (user decisions of 2026-10-11 and 2026-10-12).

DEXPI-CONF-005 (``ApplicationVersion``), DEXPI-CONF-007 (the pairing of the two header versions),
the choice of a reader and the schema validation of ``SchemaVersion`` all compare a version value
with the value that the specification or the schema fixes. They all use :func:`same_version_family`.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

#: Dot-separated levels, each ``0`` or a number without leading zeros ('1.03', '01.3' and '4.01'
#: are no version values).
_VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*))*")


def is_version_value(value: str) -> bool:
    """Whether ``value`` is dot-separated numeric levels without leading zeros."""
    return _VERSION.fullmatch(value) is not None


def same_version_family(observed: str, fixed: str) -> bool:
    """Whether ``observed`` is the version ``fixed`` or a release of it.

    The levels are compared as digit strings. The fixed value must be a prefix of the observed value
    by whole levels, so '1.3', '1.3.1' and '1.3.10' belong to '1.3', but '1.30', '1.3a' and '1.4' do
    not. Trailing ``.0`` levels count as equal only on the observed side's extension: a fixed
    '4.2.0' is also met by the shorter '4.2', and a fixed '4.2' by '4.2.0', but a fixed '2.0' does
    not accept '2.5'. A value that is not numeric levels without leading zeros (including the empty
    string) belongs to no family.
    """
    if not is_version_value(observed) or not is_version_value(fixed):
        return False
    seen = observed.split(".")
    base = fixed.split(".")
    if seen[: len(base)] == base:
        return True
    return len(seen) < len(base) and seen == base[: len(seen)] and set(base[len(seen) :]) == {"0"}


def known_version_for(observed: str, known: Iterable[str]) -> str | None:
    """The known version value whose family contains ``observed``; the longest match wins.

    An exact match is returned first. Among prefix matches the one with the most levels is chosen
    (so '4.1.1.2' goes with '4.1.1' and not with '4.1'). Ties cannot occur for distinct values
    unless they only differ by trailing zero levels; the first in iteration order is taken.
    """
    best: str | None = None
    best_levels = -1
    for candidate in known:
        if observed == candidate:
            return candidate
        if same_version_family(observed, candidate) and candidate.count(".") > best_levels:
            best, best_levels = candidate, candidate.count(".")
    return best
