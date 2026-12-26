"""Causes: findings that share one origin, grouped after the rules have run (decision record 0013).

Many findings often have one cause, such as an export tool that writes no revision on any sheet.
A cause groups them by a signature (the rule, the originating system of the file, the evidence
fields that describe the pattern, and what a recogniser found), carries a stable identifier hashed
from it, and a classification: ``defect``, ``expected`` (with a reason and a source) or
``unclassified``. Causes never change, remove or hide a finding.
"""

from __future__ import annotations

from dexpi_kg.causes.declarations import CLASSIFICATIONS, Declarations, load_declarations
from dexpi_kg.causes.grouping import (
    Cause,
    CauseAssignment,
    CauseContext,
    assign_causes,
    causes_json,
)
from dexpi_kg.causes.known import KnownCauses, load_known_causes, parse_known_causes
from dexpi_kg.causes.signature import build_signature, cause_id

__all__ = [
    "CLASSIFICATIONS",
    "Cause",
    "CauseAssignment",
    "CauseContext",
    "Declarations",
    "KnownCauses",
    "assign_causes",
    "build_signature",
    "cause_id",
    "causes_json",
    "load_declarations",
    "load_known_causes",
    "parse_known_causes",
]
