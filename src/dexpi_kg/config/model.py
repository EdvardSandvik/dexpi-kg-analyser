"""The configuration record and its defaults (decision record 0011, section 4).

The record is immutable. Keys in the Tom's Obvious Minimal Language (TOML) file use snake case, as
decision record 0011 shows them; the effective configuration written to the findings file uses camel
case (decision record 0006).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeAlias

ParameterValue: TypeAlias = bool | int | float | str | tuple[str, ...] | None

#: Rule packs (decision record 0011, section 4): named selectors over category and kind.
PACKS: tuple[str, ...] = ("default", "conformance", "kg-quality", "minimal", "full")
#: Rule categories a user may disable (the reserved categories are not rules).
RULE_CATEGORIES: tuple[str, ...] = ("A", "C", "D", "E")
#: The kinds of catalogue rules a user may disable. Own rules (decision record 0014) have the kind
#: ``own``; they are switched off in their rule file.
RULE_KINDS: tuple[str, ...] = ("standard", "best-practice", "heuristic")
#: Severities from the most to the least severe; the index is the severity rank.
SEVERITY_ORDER: tuple[str, ...] = ("critical", "important", "minor")


#: Default of ``output.graph_node_limit`` (requirement FR-VIZ-004; a project choice, provisional).
DEFAULT_GRAPH_NODE_LIMIT = 5_000


@dataclass(frozen=True, slots=True, kw_only=True)
class RuleOverride:
    """A per-rule override: switch a rule on or off, or change its severity."""

    enabled: bool | None = None
    severity: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class RulesConfig:
    """Rule selection: pack, disabled categories and kinds, overrides and parameters.

    ``my_rules`` is the user's own rule file (decision record 0014), absolute once loaded.
    """

    pack: str = "default"
    disable_categories: tuple[str, ...] = ()
    disable_kinds: tuple[str, ...] = ()
    overrides: dict[str, RuleOverride] = field(default_factory=dict)
    parameters: dict[str, dict[str, ParameterValue]] = field(default_factory=dict)
    my_rules: Path | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class XsdConfig:
    """Where to find the Proteus XML schema definition files (all paths absolute once loaded)."""

    directory: Path | None = None
    paths: dict[str, Path] = field(default_factory=dict)


@dataclass(frozen=True, slots=True, kw_only=True)
class LimitsConfig:
    """Reader limits (requirement NFR-ROB-002); the defaults equal those of the reader context."""

    max_file_bytes: int = 500_000_000
    max_xsd_violations: int = 1000
    max_depth: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class OutputConfig:
    """Output behaviour: timestamp, one combined graph, the failure threshold and the node limit.

    ``graph_node_limit`` is the number of nodes above which ``graph.html`` shows only the nodes
    with findings and their one-hop neighbours (requirement FR-VIZ-004). ``drawing`` writes the
    drawing page ``drawing.html`` and the side-by-side page ``view.html`` of every analysed file
    (architecture decision record 0012; ``--no-drawing`` turns it off). ``source`` writes the XML
    source page ``source.html`` of every analysed file, a full copy of the file's text
    (``--no-source`` turns it off).
    """

    timestamp: bool = True
    combined: bool = False
    fail_on: str | None = None
    graph_node_limit: int = DEFAULT_GRAPH_NODE_LIMIT
    drawing: bool = True
    source: bool = True


@dataclass(frozen=True, slots=True, kw_only=True)
class ExportConfig:
    """Export metadata: the licence of the data, written only when it is set (record 0009)."""

    data_license: str | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class CausesConfig:
    """Cause grouping (decision record 0013): the user's known-causes file, absolute once loaded."""

    known_causes: Path | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class Configuration:
    """The effective configuration of one run."""

    rules: RulesConfig = field(default_factory=RulesConfig)
    xsd: XsdConfig = field(default_factory=XsdConfig)
    limits: LimitsConfig = field(default_factory=LimitsConfig)
    output: OutputConfig = field(default_factory=OutputConfig)
    export: ExportConfig = field(default_factory=ExportConfig)
    causes: CausesConfig = field(default_factory=CausesConfig)
