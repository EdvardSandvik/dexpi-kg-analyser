"""The rule engine: catalogue-driven rules in four layers, isolated and deterministic.

Decision record 0011. Use :func:`run_rules` to run the enabled rules over analysed files. The
package name ``dexpi_kg.rules`` also holds the packaged catalogue files (``catalogue.yaml`` and
``catalogue.schema.json``), which the wheel copies next to the code.
"""

from dexpi_kg.rules.base import (
    LayerUnavailableError,
    Location,
    Rule,
    RuleEngineError,
    Violation,
)
from dexpi_kg.rules.context import KgLayer, RawXmlAccess, RuleContext, RunMetadata, XsdLayer
from dexpi_kg.rules.engine import AnalysedFile, RuleRun, run_rule_engine, run_rules
from dexpi_kg.rules.registry import (
    DEFAULT_REGISTRY,
    Registry,
    RuleSet,
    default_rule_set,
    register,
)
from dexpi_kg.rules.suppression import SuppressedFinding, apply_overlaps

__all__ = [
    "DEFAULT_REGISTRY",
    "AnalysedFile",
    "KgLayer",
    "LayerUnavailableError",
    "Location",
    "RawXmlAccess",
    "Registry",
    "Rule",
    "RuleContext",
    "RuleEngineError",
    "RuleRun",
    "RuleSet",
    "RunMetadata",
    "SuppressedFinding",
    "Violation",
    "XsdLayer",
    "apply_overlaps",
    "default_rule_set",
    "register",
    "run_rule_engine",
    "run_rules",
]
