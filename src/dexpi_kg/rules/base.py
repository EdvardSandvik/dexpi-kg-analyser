"""The vocabulary of a rule: its interface, what it reports and the layer names.

Decision record 0011, section 2. A rule never sets severity, kind, sources or rationale: it yields
:class:`Violation` objects, and the engine adds everything that comes from the catalogue and the
effective configuration.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal, Protocol, TypeAlias, get_args, runtime_checkable

if TYPE_CHECKING:
    from dexpi_kg.rules.context import RuleContext

Layer = Literal["xsd", "raw-xml", "model", "kg"]
#: The layers in the order in which they run for one file (decision record 0011, section 3).
LAYER_ORDER: tuple[str, ...] = get_args(Layer)

#: Subjects that are run-scoped: the rule runs once per analysis, after the per-file stages.
RUN_SCOPED_SUBJECTS: frozenset[str] = frozenset({"kg-schema", "run-metadata"})

EvidenceScalar: TypeAlias = str | int | bool
EvidenceInput: TypeAlias = EvidenceScalar | Sequence[EvidenceScalar]


class RuleEngineError(Exception):
    """A packaging or set-up error of the rule engine (exit code 3)."""


class LayerUnavailableError(RuleEngineError):
    """A rule asked its context for a layer that the engine did not give it."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Location:
    """Where a violation is. Every field is optional: the engine fills what it can.

    ``file`` is left empty by a rule in nearly all cases; the engine then uses the file under
    analysis (or ``run:`` for a run-scoped rule). For a knowledge graph violation a rule names
    only ``iri``; the engine takes file, line, XPath and element identifier from the provenance
    of that node or edge.
    """

    file: str | None = None
    line: int | None = None
    column: int | None = None
    xpath: str | None = None
    element_id: str | None = None
    iri: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Violation:
    """One defect found by a rule.

    ``message`` is instance-specific and names the specification value and the observed value
    where relevant. ``evidence`` holds strings, integers, booleans or sequences of them.
    """

    message: str
    location: Location = field(default_factory=Location)
    evidence: Mapping[str, EvidenceInput] = field(
        default_factory=lambda: MappingProxyType({}), hash=False
    )


@runtime_checkable
class Rule(Protocol):
    """An implementation registered under a catalogue identifier."""

    @property
    def rule_id(self) -> str:
        """The catalogue identifier the implementation is registered under."""
        ...

    def check(self, ctx: RuleContext) -> Iterable[Violation]:
        """Yield the violations found in the context. Must not mutate the context."""
        ...
