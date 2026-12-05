"""The catalogue rules that have no implementation yet.

A rule that is in the catalogue but not implemented yet is listed here; its implementation deletes
the matching line. The engine refuses to start when a catalogue rule is neither
implemented nor listed (and when a rule is both), so this list cannot hide a forgotten rule. The
test ``tests/rules/test_rule_registry.py`` checks the list against the catalogue.
"""

from __future__ import annotations

NOT_YET_IMPLEMENTED: tuple[str, ...] = ()
