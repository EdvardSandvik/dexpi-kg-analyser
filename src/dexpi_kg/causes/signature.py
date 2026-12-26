"""The cause signature of a finding and its identifier (decision record 0013, decisions 1 and 4).

A signature is a JSON object with exactly four members:

- ``ruleId``: the finding's rule;
- ``origin``: the originating system of the finding's file, from the DEXPI model header
  (``system``, ``vendor``, ``version``; an absent value is left out, and a finding at ``run:`` or
  in a file without a model has ``{}``);
- ``evidence``: the evidence fields the rule's declaration lists (all of them for an undeclared
  rule), after the declaration's ``rename`` (an evidence field named otherwise in the other
  serialisation fills the signature field it names), each value mapped by the declaration's
  ``normalise`` table, element by element for a list;
- ``recognised``: what a recogniser found about the finding, such as
  ``{"openEnd": "instrument-supply"}``; ``{}`` when nothing was recognised.

How ``causeId`` is computed
---------------------------
``C-`` followed by the first 16 hexadecimal characters of the SHA-256 digest of the UTF-8 text of
the signature written as canonical JSON: keys sorted, no whitespace (separators ``,`` and ``:``),
non-ASCII characters written as they are. Nothing else enters the hash: not the file path, not the
DEXPI version, not the rule version, not a finding identifier and not the position in the report.
The same pattern from the same originating system therefore has the same identifier in every run,
in every file and in DEXPI 1.3, 1.4 and 2.0 files alike.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from typing import Any, TypeAlias

from dexpi_kg.causes.declarations import Declaration
from dexpi_kg.model.findings import EvidenceValue, Finding

Signature: TypeAlias = dict[str, Any]


def _normalised(value: EvidenceValue, table: Mapping[str, str]) -> Any:
    if isinstance(value, tuple):
        return [_normalised(item, table) for item in value]
    if isinstance(value, str):
        return table.get(value, value)
    return value


def evidence_signature(finding: Finding, declaration: Declaration) -> dict[str, Any]:
    """The evidence part of the signature: the declared fields, renamed and normalised."""
    evidence: dict[str, EvidenceValue] = {}
    for key in sorted(finding.evidence):
        evidence.setdefault(declaration.rename.get(key, key), finding.evidence[key])
    names = declaration.signature
    chosen = sorted(evidence) if names is None else list(names)
    result: dict[str, Any] = {}
    for name in chosen:
        if name in evidence:
            result[name] = _normalised(evidence[name], declaration.normalise.get(name, {}))
    return result


def build_signature(
    finding: Finding,
    declaration: Declaration,
    origin: Mapping[str, str],
    recognised: Mapping[str, str] | None = None,
) -> Signature:
    """The signature of ``finding``; see the module documentation."""
    return {
        "ruleId": finding.rule_id,
        "origin": {key: origin[key] for key in sorted(origin) if origin[key]},
        "evidence": evidence_signature(finding, declaration),
        "recognised": dict(sorted((recognised or {}).items())),
    }


def canonical_text(signature: Signature) -> str:
    """The canonical JSON text the identifier is hashed over."""
    return json.dumps(signature, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def cause_id(signature: Signature) -> str:
    """``C-`` and the first 16 hexadecimal characters of the SHA-256 of the canonical text."""
    digest = hashlib.sha256(canonical_text(signature).encode("utf-8")).hexdigest()
    return "C-" + digest[:16]
