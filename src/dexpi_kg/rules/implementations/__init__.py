"""Rule implementations, one registered function per catalogue identifier.

Importing this package registers every implementation in
:data:`dexpi_kg.rules.registry.DEFAULT_REGISTRY`. A module may use the raw XML or the XML schema
result only for category A rules (requirement FR-RUL-007).
"""

from dexpi_kg.rules.implementations import (
    conformance,
    conformance_dexpi_xml,
    conformance_model,
    conformance_raw_xml,
    metadata,
    naming,
    structure,
)

__all__ = [
    "conformance",
    "conformance_dexpi_xml",
    "conformance_model",
    "conformance_raw_xml",
    "metadata",
    "naming",
    "structure",
]
