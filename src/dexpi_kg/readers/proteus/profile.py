"""The version profile of the Proteus reader (decision record 0003): data, not code.

There is one profile per DEXPI version. It lists the accepted ``SchemaVersion`` values with the
schema each one is validated against, and the table from Proteus element tag to the schema class
of the canonical model. A version difference that data cannot express would be a named hook of the
core; none is needed for 1.3 and 1.4.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from dexpi_kg.model.provenance import DexpiVersion
from dexpi_kg.readers.proteus.spec_tables import SpecTables, load_spec_tables
from dexpi_kg.spec.version_family import known_version_for

#: Tags whose mapping is the same in every Proteus version, tag -> schema class name.
COMMON_TAG_KINDS: Mapping[str, str] = MappingProxyType(
    {
        "MetaData": "MetaData",
        "PlantStructureItem": "PlantStructureItem",
        "Equipment": "Equipment",
        "Nozzle": "Nozzle",
        "PipingNetworkSystem": "PipingNetworkSystem",
        "PipingNetworkSegment": "PipingNetworkSegment",
        "CenterLine": "Pipe",
        "PipingComponent": "PipingComponent",
        "PipeOffPageConnector": "PipeOffPageConnector",
        "PipeOffPageConnectorReference": "PipeOffPageConnectorReference",
        "PropertyBreak": "PropertyBreak",
        "ProcessInstrumentationFunction": "ProcessInstrumentationFunction",
        "InstrumentationLoopFunction": "InstrumentationLoopFunction",
        "ProcessSignalGeneratingFunction": "ProcessSignalGeneratingFunction",
        "ActuatingFunction": "ActuatingFunction",
        # Proteus 4.1.1 and 4.2 (DEXPI 1.3 and 1.4 section 9.1).
        "ActuatingElectricalFunction": "ActuatingElectricalFunction",
        "InformationFlow": "SignalConveyingFunction",
        "SignalOffPageConnector": "SignalOffPageConnector",
        "SignalOffPageConnectorReference": "SignalOffPageConnectorReference",
        "ActuatingSystem": "ActuatingSystem",
        "ActuatingSystemComponent": "ActuatingSystemComponent",
    }
)


@dataclass(frozen=True, slots=True, kw_only=True)
class ProteusProfile:
    """Everything the shared Proteus core needs to know about one DEXPI version.

    ``xsd_keys`` maps each accepted ``SchemaVersion`` to the ``SchemaVersion`` value that the
    schema file fixes (``4.2.0`` is validated against the schema that fixes ``4.2``).
    A further patch level of a known value (``4.2.1`` for ``4.2``, ``4.1.2`` for ``4.1``) is read
    as that family and validated against the schema of the known value (user decision of
    2026-10-12); :meth:`known_version` and :meth:`xsd_key_for` resolve it.
    ``tag_kinds`` maps a Proteus element tag to the schema class of the canonical model; the
    renamed measuring system tags are the only difference between the versions.
    """

    reader_id: str
    dexpi_version: DexpiVersion
    xsd_keys: Mapping[str, str]
    tag_kinds: Mapping[str, str]
    drawing_tag: str = "Drawing"
    extra: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))

    @property
    def schema_versions(self) -> tuple[str, ...]:
        """The accepted ``SchemaVersion`` values."""
        return tuple(self.xsd_keys)

    def known_version(self, declared: str | None) -> str | None:
        """The known ``SchemaVersion`` whose family contains ``declared``, or ``None``."""
        if declared is None:
            return None
        return known_version_for(declared, self.xsd_keys)

    def xsd_key_for(self, declared: str | None) -> str | None:
        """The fixed ``SchemaVersion`` of the schema that validates ``declared``, or ``None``."""
        known = self.known_version(declared)
        return None if known is None else self.xsd_keys[known]

    def is_exact_release(self, declared: str | None) -> bool:
        """Whether ``declared`` is itself one of the accepted values (no unknown patch level)."""
        return declared is not None and declared in self.xsd_keys

    @property
    def spec(self) -> SpecTables:
        """The class tables of this version."""
        return load_spec_tables(self.dexpi_version)
