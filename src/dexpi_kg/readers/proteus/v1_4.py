"""The DEXPI 1.4 profile (Proteus schema 4.2) and its reader factory."""

from __future__ import annotations

from types import MappingProxyType

from dexpi_kg.readers.proteus.core import ProteusReader
from dexpi_kg.readers.proteus.profile import COMMON_TAG_KINDS, ProteusProfile

PROFILE_1_4 = ProteusProfile(
    reader_id="proteus-1.4",
    dexpi_version="1.4",
    # The 1.4 specification text says 4.2.0; the published 4.2 schema fixes 4.2 (the same version
    # family, user decision of 2026-10-11). Both are accepted and validated against the 4.2 schema.
    xsd_keys=MappingProxyType({"4.2": "4.2", "4.2.0": "4.2"}),
    tag_kinds=MappingProxyType(
        {
            **COMMON_TAG_KINDS,
            "MeasuringSystem": "MeasuringSystem",
            "MeasuringSystemComponent": "MeasuringSystemComponent",
        }
    ),
)


def make_reader() -> ProteusReader:
    """The reader for DEXPI 1.4 files."""
    return ProteusReader(PROFILE_1_4)
