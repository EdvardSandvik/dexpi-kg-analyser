"""From a violation to a finding, and the reserved findings the engine itself raises.

Decision record 0011, sections 5 and 9. Severity, kind, sources, rationale, title and fix hint come
from the catalogue and the effective configuration, never from the rule.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Any, cast

from dexpi_kg.kg.graph import SourceIndex
from dexpi_kg.model.findings import Finding, FindingLocation, Severity
from dexpi_kg.rules.base import Location, Violation

#: Provenance fields of a node or edge that fill a location (decision record 0011, section 9).
_PROVENANCE_FIELDS = {
    "sourceFile": "file",
    "sourceLine": "line",
    "sourceXpath": "xpath",
    "sourceElementId": "element_id",
}


#: The evidence key that marks a finding as a known deviation of the official examples
#: (decision record 0011, section 9). A rule sets it when the observed value is the one a row of
#: the catalogue's ``known_deviations`` describes; the engine checks the row is listed.
KNOWN_DEVIATION_KEY = "knownDeviation"


def complete_location(
    location: Location,
    *,
    file: str,
    provenance: Mapping[str, str | int | bool] | None,
) -> FindingLocation:
    """Fill the gaps of a rule's location.

    A field that the rule set stays as it is. Missing fields are taken from the provenance of the
    node or edge named by ``location.iri`` when ``provenance`` is given; the file falls back to
    ``file``.
    """
    values: dict[str, Any] = {
        "file": location.file,
        "line": location.line,
        "column": location.column,
        "xpath": location.xpath,
        "element_id": location.element_id,
        "iri": location.iri,
    }
    if provenance is not None:
        for source, target in _PROVENANCE_FIELDS.items():
            if values[target] is None and source in provenance:
                values[target] = provenance[source]
    if values["file"] is None:
        values["file"] = file
    return FindingLocation(**values)


#: The XPath of the ``PlantInformation`` header and everything below it (DEXPI 1.3 and 1.4 root).
_PLANT_INFORMATION = re.compile(r"^/PlantModel\[1\]/PlantInformation\[\d+\](/|$)")


def _ancestors_or_self(xpath: str) -> Iterator[str]:
    """The XPath and its ancestors, nearest first, down to the root step."""
    while True:
        yield xpath
        if "/" not in xpath.lstrip("/"):
            return
        xpath = xpath.rpartition("/")[0]


def attach_to_node(location: FindingLocation, index: SourceIndex) -> FindingLocation:
    """Fill ``location.iri`` with the node of the element the finding concerns (FR-REP-007).

    A location that already has an IRI is returned as it is. Otherwise, in this order:

    1. The node whose provenance ``sourceElementId`` equals ``location.element_id``. The match must
       be unique, and it must agree with the location's XPath: the node's ``sourceXpath`` is the
       XPath or one of its ancestors (a finding about a part of an element belongs to the element).
       A duplicated identifier, or an identifier whose node is elsewhere than the XPath says,
       attaches nothing.
    2. Failing that (no identifier, or one that names no node), the node whose ``sourceXpath``
       equals ``location.xpath``; failing that, the one of the nearest ancestor XPath that is the
       XPath of a node. The ancestor step is well defined because a finding about a part of an
       element (a generic attribute, which the graph stores as a property of the owning node, or an
       element the schema does not know) belongs to the element that contains it. The match must
       be unique, and the walk stops at the first XPath that is a node, unique or not, so a finding
       about the file as a whole is never attached to a distant ancestor (``/PlantModel[1]`` is the
       XPath of two nodes).
    3. Failing that, a finding whose XPath lies in the ``PlantInformation`` subtree is attached to
       the file's ``DexpiModel`` node, if the file has exactly one. The header is a part of the
       model that the graph holds as properties of that node (user decision of 2026-10-11).

    Only the IRI changes; the finding identifier does not depend on it when an element identifier,
    an XPath or a line is present (decision record 0009, amendment of 2026-10-08).
    """
    if location.iri is not None:
        return location
    xpath = location.xpath
    if location.element_id is not None:
        owners = index.by_element_id.get(location.element_id, ())
        if len(owners) > 1:
            return location
        if len(owners) == 1:
            if xpath is None or any(
                owners[0] in index.by_xpath.get(step, ()) for step in _ancestors_or_self(xpath)
            ):
                return replace(location, iri=owners[0])
            return location
    if xpath is None:
        return location
    for step in _ancestors_or_self(xpath):
        candidates = index.by_xpath.get(step, ())
        if candidates:
            if len(candidates) == 1:
                return replace(location, iri=candidates[0])
            break
    if _PLANT_INFORMATION.match(xpath) and len(index.model_nodes) == 1:
        return replace(location, iri=index.model_nodes[0])
    return location


def violation_to_finding(
    rule: Mapping[str, Any],
    violation: Violation,
    *,
    severity: str,
    severity_overridden: bool,
    location: FindingLocation,
) -> Finding:
    """The finding for one violation of a catalogue rule."""
    if not isinstance(violation, Violation):
        raise TypeError(f"{rule['id']} yielded {type(violation).__name__}, not a Violation")
    evidence: dict[str, object] = dict(violation.evidence)
    deviation = evidence.get(KNOWN_DEVIATION_KEY)
    if deviation is not None and deviation not in rule.get("known_deviations", []):
        raise ValueError(
            f"{rule['id']} reported the known deviation {deviation!r}, which its catalogue entry "
            f"does not list (it lists {list(rule.get('known_deviations', []))})"
        )
    if severity_overridden:
        evidence["severityOverridden"] = True
    return Finding(
        rule_id=rule["id"],
        rule_version=rule["version"],
        title=rule["title"],
        message=violation.message,
        category=rule["category"],
        severity=cast(Severity, severity),
        kind=rule["kind"],
        location=location,
        rationale=rule["rationale"],
        fix_hint=rule["fix_hint"],
        sources=tuple(source["key"] for source in rule.get("sources", [])),
        evidence=cast("Mapping[str, Any]", evidence),
    )


def internal_error_finding(rule_id: str, layer: str, file: str, exception: Exception) -> Finding:
    """The one ``internal-error`` finding for a rule that raised (requirement FR-RUL-006).

    The message carries no traceback; the traceback goes to the debug log.
    """
    name = type(exception).__name__
    return Finding.reserved(
        "internal-error",
        title="Internal error in a rule",
        message=f"The rule {rule_id} failed with {name}.",
        severity="critical",
        location=FindingLocation(file=file),
        rationale="An unexpected exception in a rule points to a defect of the analyser, not of "
        "the input file. The other rules were still run.",
        fix_hint="Report the defect with the analyser version and, if it may be shared, the "
        "input file.",
        evidence={"ruleId": rule_id, "exception": name, "layer": layer},
    )


@dataclass(frozen=True, slots=True)
class SkippedLayer:
    """A layer that did not run for a file: its name, why, and the rules that did not run."""

    layer: str
    reason: str
    rules: tuple[str, ...]


def _join(names: Sequence[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def layer_skipped_finding(file: str, skipped: Sequence[SkippedLayer]) -> Finding:
    """The one ``layer-skipped`` finding of a file; it lists every layer that did not run.

    One finding per file, not one per layer. Its evidence has ``layers`` (the layer names in running
    order), ``reason`` (one sentence per layer) and ``skippedRules`` (the identifiers of the rules
    that did not run).
    """
    layers = tuple(item.layer for item in skipped)
    rules = tuple(sorted(rule for item in skipped for rule in item.rules))
    count = len(rules)
    plural = "layers were" if len(layers) > 1 else "layer was"
    reasons = "; ".join(f"{item.layer}: {item.reason}" for item in skipped)
    return Finding.reserved(
        "layer-skipped",
        title="Analysis layer skipped",
        message=f"The {_join(layers)} {plural} skipped ({reasons}); {count} enabled "
        f"{'rule' if count == 1 else 'rules'} did not run.",
        severity="minor",
        location=FindingLocation(file=file),
        rationale="A layer can only be analysed when the earlier stages produced its input. "
        "The rules of the other layers were still run where their input exists.",
        fix_hint="Fix the problem reported by the reader for this file, or supply the missing "
        "input, for example the XML schema definition files.",
        evidence={"layers": layers, "reason": reasons, "skippedRules": rules},
    )
