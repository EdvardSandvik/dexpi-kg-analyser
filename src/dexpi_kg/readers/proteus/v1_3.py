"""The DEXPI 1.3 profile (Proteus schema 4.1 and 4.1.1) and its reader factory."""

from __future__ import annotations

from types import MappingProxyType

from dexpi_kg.readers.proteus.core import ProteusReader
from dexpi_kg.readers.proteus.profile import COMMON_TAG_KINDS, ProteusProfile

PROFILE_1_3 = ProteusProfile(
    reader_id="proteus-1.3",
    dexpi_version="1.3",
    xsd_keys=MappingProxyType({"4.1": "4.1", "4.1.1": "4.1.1"}),
    tag_kinds=MappingProxyType(
        {
            **COMMON_TAG_KINDS,
            # Renamed to MeasuringSystem and MeasuringSystemComponent in Proteus 4.2.
            "ProcessSignalGeneratingSystem": "MeasuringSystem",
            "ProcessSignalGeneratingSystemComponent": "MeasuringSystemComponent",
        }
    ),
)


def make_reader() -> ProteusReader:
    """The reader for DEXPI 1.3 files."""
    return ProteusReader(PROFILE_1_3)
