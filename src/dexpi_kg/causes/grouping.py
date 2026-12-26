"""Group findings into causes after the rules have run (decision record 0013).

:func:`assign_causes` gives every finding its cause: it builds the finding's signature
(:mod:`dexpi_kg.causes.signature`), runs the recognisers its rule declares, and classifies each
distinct signature: first by the user's known-causes file, then by a built-in recogniser, else
``unclassified``. :func:`causes_json` turns the result into the ``causes`` section of the findings
report. Nothing here changes, removes or reorders a finding; a cause only explains and ranks the
findings it holds.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from dexpi_kg.causes.declarations import Declaration, Declarations, load_declarations
from dexpi_kg.causes.known import KnownCauses
from dexpi_kg.causes.signature import Signature, build_signature, cause_id
from dexpi_kg.causes.supply import (
    BUILTIN_SUPPLY_TEXTS,
    RECOGNISED_VALUE,
    Side,
    SupplyIndex,
    SupplyKeys,
    text_key,
)
from dexpi_kg.config.model import SEVERITY_ORDER
from dexpi_kg.model.findings import RUN_SCOPE_FILE, Finding

if TYPE_CHECKING:  # the drawing package pulls in the page writers; only its type is needed here
    from dexpi_kg.drawing.model import DrawingModel

#: Rank of a classification in the report: what needs work first, what is explained last.
CLASSIFICATION_ORDER: tuple[str, ...] = ("defect", "unclassified", "expected")


@dataclass(frozen=True, slots=True, kw_only=True)
class CauseContext:
    """What the grouping may look at beyond the findings.

    ``origins`` maps a file (``location.file``) to its originating system (``system``, ``vendor``,
    ``version``). ``drawing_of`` returns the drawing model of a file, or ``None``; it is called at
    most once per file, and only for files with a finding whose rule declares a recogniser.
    ``known`` is the user's known-causes file. ``signal_ends_of`` returns the ``ID`` of the objects
    at the logical start or end of a signal line, given its file, its ``ID`` and the side.
    """

    origins: Mapping[str, Mapping[str, str]] = field(default_factory=dict)
    drawing_of: Callable[[str], DrawingModel | None] | None = None
    known: KnownCauses | None = None
    signal_ends_of: Callable[[str, str, Side], Sequence[str]] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Cause:
    """One cause: its signature and how it is classified."""

    cause_id: str
    signature: Signature = field(compare=False)
    classification: str = "unclassified"
    classified_by: str | None = None  # "knownCauses" or "recogniser"
    reason: str | None = None
    source: str | None = None
    known_cause_entry: int | None = None
    recogniser: str | None = None
    recognised_texts: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, kw_only=True)
class CauseAssignment:
    """The cause of each finding and the causes by identifier."""

    of: Mapping[Finding, str]
    causes: Mapping[str, Cause]

    def cause_of(self, finding: Finding) -> str:
        """The identifier of the finding's cause."""
        return self.of[finding]


#: The missing end that DEXPI-CONF-035 names -> the end of the drawn line.
_SIDES: Mapping[str, Side] = {"logical start": "start", "logical end": "end"}


class _Recognising:
    """The recognisers' state for one run: the drawings read so far, the supply index of each
    (built once per drawing) and the supply keys."""

    def __init__(self, context: CauseContext) -> None:
        self.context = context
        self.drawings: dict[str, DrawingModel | None] = {}
        self.indexes: dict[str, SupplyIndex] = {}
        extra = context.known.supply_texts if context.known is not None else ()
        self.supply_keys = SupplyKeys(
            words=frozenset(BUILTIN_SUPPLY_TEXTS),
            texts=frozenset(key for key in (text_key(t) for t in extra) if key),
        )

    def drawing(self, file: str) -> DrawingModel | None:
        if self.context.drawing_of is None or file == RUN_SCOPE_FILE:
            return None
        if file not in self.drawings:
            try:
                self.drawings[file] = self.context.drawing_of(file)
            except Exception:  # a drawing that cannot be read recognises nothing
                self.drawings[file] = None
        return self.drawings[file]

    def instrument_supply(self, finding: Finding) -> tuple[str, ...]:
        """The supply texts at the end that the finding says is missing. A line that lacks both
        ends is not explained: a supply line still names its instrument."""
        element = finding.location.element_id
        missing = finding.evidence.get("missingEnds")
        if element is None or not isinstance(missing, tuple) or len(missing) != 1:
            return ()
        side = _SIDES.get(str(missing[0]))
        if side is None:
            return ()
        drawing = self.drawing(finding.location.file)
        if drawing is None or not drawing.has_graphics:
            return ()
        index = self.indexes.get(finding.location.file)
        if index is None:
            index = self.indexes[finding.location.file] = SupplyIndex(drawing, self.supply_keys)
        present: Sequence[str] = ()
        if self.context.signal_ends_of is not None:
            other: Side = "end" if side == "start" else "start"
            present = self.context.signal_ends_of(finding.location.file, element, other)
        return index.texts_at_open_ends(element, side, present)


def assign_causes(
    findings: Sequence[Finding],
    context: CauseContext | None = None,
    declarations: Declarations | None = None,
) -> CauseAssignment:
    """Give every finding its cause; see the module documentation."""
    context = context if context is not None else CauseContext()
    declared = declarations if declarations is not None else load_declarations()
    recognising = _Recognising(context)
    of: dict[Finding, str] = {}
    signatures: dict[str, Signature] = {}
    recognisers: dict[str, str] = {}
    texts: dict[str, set[str]] = {}
    for finding in findings:
        if finding in of:
            continue
        # The evidence of an own rule holds the values of each element, so it is left out of the
        # signature: the findings of one own rule are one cause (decision record 0014).
        declaration = (
            Declaration(rule=finding.rule_id, signature=())
            if finding.category == "own"
            else declared.of(finding.rule_id)
        )
        recognised: dict[str, str] = {}
        found_by: str | None = None
        found: tuple[str, ...] = ()
        if "instrument-supply" in declaration.recognisers:
            found = recognising.instrument_supply(finding)
            if found:
                recognised["openEnd"] = RECOGNISED_VALUE
                found_by = "instrument-supply"
        origin = context.origins.get(finding.location.file, {})
        signature = build_signature(finding, declaration, origin, recognised)
        identifier = cause_id(signature)
        of[finding] = identifier
        signatures.setdefault(identifier, signature)
        if found_by is not None:
            recognisers[identifier] = found_by
            texts.setdefault(identifier, set()).update(found)
    causes = {
        identifier: _classified(
            identifier,
            signature,
            context.known,
            declared,
            recognisers.get(identifier),
            tuple(sorted(texts.get(identifier, ()))),
        )
        for identifier, signature in signatures.items()
    }
    return CauseAssignment(of=of, causes=causes)


def _classified(
    identifier: str,
    signature: Signature,
    known: KnownCauses | None,
    declarations: Declarations,
    recogniser: str | None,
    recognised_texts: tuple[str, ...],
) -> Cause:
    entry = known.first_match(identifier, signature) if known is not None else None
    base = Cause(
        cause_id=identifier,
        signature=signature,
        recogniser=recogniser,
        recognised_texts=recognised_texts,
    )
    if entry is not None:
        return Cause(
            cause_id=identifier,
            signature=signature,
            classification=entry.classification,
            classified_by="knownCauses",
            reason=entry.reason,
            source=entry.source,
            known_cause_entry=entry.index,
            recogniser=recogniser,
            recognised_texts=recognised_texts,
        )
    if recogniser is not None:
        info = declarations.recognisers[recogniser]
        reason = info.reason
        if recognised_texts:
            reason += " Supply texts found: " + ", ".join(recognised_texts) + "."
        return Cause(
            cause_id=identifier,
            signature=signature,
            classification=info.classification,
            classified_by="recogniser",
            reason=reason,
            source=info.source,
            recogniser=recogniser,
            recognised_texts=recognised_texts,
        )
    return base


def _value_text(value: Any) -> str:
    if isinstance(value, list):
        return "[" + ", ".join(str(item) for item in value) + "]"
    return str(value).lower() if isinstance(value, bool) else str(value)


def explanation(signature: Mapping[str, Any], title: str, count: int, files: Sequence[str]) -> str:
    """A sentence that says what the cause's findings have in common, built from the signature."""
    noun = "finding" if count == 1 else "findings"
    places = "1 file" if len(files) == 1 else f"{len(files)} files"
    text = f"{count} {noun} of {signature['ruleId']} ({title}) in {places}"
    evidence = signature["evidence"]
    if evidence:
        text += (
            (" (all with " if count > 1 else " (with ")
            + "; ".join(f"{key} = {_value_text(evidence[key])}" for key in sorted(evidence))
            + ")"
        )
    origin = signature["origin"]
    if origin:
        named = " ".join(origin[key] for key in ("system", "version") if key in origin)
        if "vendor" in origin:
            named = f"{named} ({origin['vendor']})" if named else origin["vendor"]
        text += f", exported by {named}"
    if signature["recognised"].get("openEnd") == RECOGNISED_VALUE:
        text += ", each with an open end next to an instrument supply text"
    return text + "."


def causes_json(
    ordered: Sequence[tuple[str, Finding]], assignment: CauseAssignment
) -> list[dict[str, Any]]:
    """The ``causes`` section: one object per cause, in the order of the report.

    The order is: classification (``defect``, ``unclassified``, ``expected``), the most severe
    member's severity, the number of findings (most first), the rule, then ``causeId``.
    Member findings keep the order of the findings list.
    """
    members: dict[str, list[tuple[str, Finding]]] = {}
    for finding_id, finding in ordered:
        members.setdefault(assignment.cause_of(finding), []).append((finding_id, finding))
    result: list[dict[str, Any]] = []
    for identifier, items in members.items():
        cause = assignment.causes[identifier]
        files = sorted(
            {f.location.file for _, f in items}, key=lambda name: (name == RUN_SCOPE_FILE, name)
        )
        severity = min((f.severity for _, f in items), key=SEVERITY_ORDER.index)
        title = items[0][1].title
        entry: dict[str, Any] = {
            "causeId": identifier,
            "ruleId": cause.signature["ruleId"],
            "title": title,
            "signature": cause.signature,
            "classification": cause.classification,
            "explanation": explanation(cause.signature, title, len(items), files),
            "severity": severity,
            "count": len(items),
            "files": files,
            "findingIds": [finding_id for finding_id, _ in items],
        }
        for key, value in (
            ("classifiedBy", cause.classified_by),
            ("reason", cause.reason),
            ("source", cause.source),
            ("knownCauseEntry", cause.known_cause_entry),
            ("recogniser", cause.recogniser),
        ):
            if value is not None:
                entry[key] = value
        result.append(entry)
    result.sort(
        key=lambda c: (
            CLASSIFICATION_ORDER.index(c["classification"]),
            SEVERITY_ORDER.index(c["severity"]),
            -c["count"],
            c["ruleId"],
            c["causeId"],
        )
    )
    return result
