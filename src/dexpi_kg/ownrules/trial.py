"""Try a rule file on drawings (``dexpi-kg rules check``, the Rules page of ``dexpi-kg serve``).

A trial says for every rule how many elements it looked at and which failed. "Looked at 0" and "no
element has this property" are the usual signs of a rule that is valid but does not do what its
author meant, so both are said in words.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from dexpi_kg.api import analyse
from dexpi_kg.ownrules.evaluate import MAX_FINDINGS, ElementReader, describe, failing, looked_at
from dexpi_kg.ownrules.model import OwnRule, OwnRuleFile
from dexpi_kg.ownrules.parser import tested_properties

#: The messages a trial shows per rule.
MAX_SHOWN = 20


@dataclass(frozen=True, slots=True, kw_only=True)
class RuleTrial:
    """What one rule did on one drawing. ``shown`` holds the first findings with their lines."""

    rule: OwnRule
    looked_at: int
    findings: int
    shown: tuple[tuple[str, int | None], ...] = ()
    notes: tuple[str, ...] = ()

    def to_json(self) -> dict[str, Any]:
        """Plain JSON data for the Rules page."""
        return {
            "id": self.rule.id,
            "title": self.rule.title,
            "severity": self.rule.severity,
            "enabled": self.rule.enabled,
            "lookedAt": self.looked_at,
            "findings": self.findings,
            "shown": [{"message": message, "line": line} for message, line in self.shown],
            "notes": list(self.notes),
        }


@dataclass(frozen=True, slots=True, kw_only=True)
class DrawingTrial:
    """The rules of a file on one drawing, or the reason why the drawing could not be read."""

    file: str
    rules: tuple[RuleTrial, ...] = ()
    problem: str | None = None

    def to_json(self) -> dict[str, Any]:
        """Plain JSON data for the Rules page."""
        result: dict[str, Any] = {"file": self.file, "rules": [r.to_json() for r in self.rules]}
        if self.problem is not None:
            result["problem"] = self.problem
        return result


@dataclass(frozen=True, slots=True, kw_only=True)
class TestResult:
    """The outcome of one ``tests`` entry; ``found`` is ``None`` when the drawing was not read."""

    rule_id: str
    file: str
    expected: int
    found: int | None
    problem: str | None = None

    @property
    def passed(self) -> bool:
        """Whether the rule gave the expected number of findings."""
        return self.found == self.expected


def _notes(reader: ElementReader, rule: OwnRule, looked: Sequence[str]) -> list[str]:
    notes = [] if rule.enabled else ["the rule is switched off in the file"]
    members = reader.elements(rule.for_each)
    if not members:
        return [*notes, f"the drawing has no {' or '.join(rule.for_each)}"]
    if not looked:
        notes.append(f"'when' holds for none of the {len(members)} elements")
    # The properties of 'when' are looked for in all elements, those of 'require' in the ones left.
    for condition, elements in ((rule.when, members), (rule.require, looked)):
        for name, custom in tested_properties(condition):
            if elements and all(reader.value(i, name, custom=custom) is None for i in elements):
                notes.append(f"none of these elements has the property {name}")
    return list(dict.fromkeys(notes))


def _try_rule(reader: ElementReader, rule: OwnRule) -> RuleTrial:
    looked = looked_at(reader, rule)
    found = failing(reader, rule, looked)
    notes = _notes(reader, rule, looked)
    if len(found) > MAX_FINDINGS:
        notes.append(f"a report lists the first {MAX_FINDINGS} findings of a rule per file")
    shown = []
    for iri in found[:MAX_SHOWN]:
        line = reader.graph.provenance(iri).get("sourceLine")
        shown.append((describe(reader, iri, rule), int(line) if line is not None else None))
    return RuleTrial(
        rule=rule,
        looked_at=len(looked),
        findings=len(found),
        shown=tuple(sorted(shown, key=lambda item: item[1] or 0)),
        notes=tuple(notes),
    )


def try_on(rules: Sequence[OwnRule], path: Path) -> DrawingTrial:
    """Run ``rules`` on the drawing at ``path``; also those that the file switches off.

    Raises :class:`FileNotFoundError` when there is no such file. Nothing is written.
    """
    if not path.is_file():
        raise FileNotFoundError(f"no such drawing: {path}")
    result = analyse(path, with_rules=False)
    graph = result.files[0].graph
    if graph is None:
        reasons = [finding.message for finding in result.files[0].findings]
        reason = reasons[0] if reasons else "it gave no knowledge graph"
        return DrawingTrial(file=path.name, problem=f"the drawing could not be read: {reason}")
    reader = ElementReader(graph)
    return DrawingTrial(file=path.name, rules=tuple(_try_rule(reader, rule) for rule in rules))


def run_tests(own: OwnRuleFile, folder: Path) -> list[TestResult]:
    """Run the ``tests`` of every rule; the drawings are looked for in ``folder`` only."""
    by_file: dict[str, list[tuple[OwnRule, int]]] = {}
    for rule in own.rules:
        for test in rule.tests:
            by_file.setdefault(test.file, []).append((rule, test.findings))
    results: list[TestResult] = []
    root = folder.resolve()
    for file, wanted in by_file.items():
        path = (root / file).resolve()
        problem: str | None = None
        found: dict[str, int] = {}
        if not path.is_relative_to(root):
            problem = "the drawing is outside the folder of the rule file"
        elif not path.is_file():
            problem = "there is no such drawing beside the rule file"
        else:
            trial = try_on([rule for rule, _ in wanted], path)
            problem = trial.problem
            found = {r.rule.id: r.findings for r in trial.rules}
        results.extend(
            TestResult(
                rule_id=rule.id,
                file=file,
                expected=expected,
                found=found.get(rule.id),
                problem=problem,
            )
            for rule, expected in wanted
        )
    return results
