"""Readers: DEXPI files to the canonical model (decision records 0003 and 0008).

``read_file(path)`` is the entry point; ``READERS`` and ``select`` are the registry; ``sniff``
detects the file flavour and version.
"""

from dexpi_kg.readers.api import default_context, read_file
from dexpi_kg.readers.base import Reader
from dexpi_kg.readers.coverage import MappingCoverage, RawXmlView, coverage_of
from dexpi_kg.readers.registry import READERS, ReaderSpec, select
from dexpi_kg.readers.sniff import SourceSignature, sniff

__all__ = [
    "READERS",
    "MappingCoverage",
    "RawXmlView",
    "Reader",
    "ReaderSpec",
    "SourceSignature",
    "coverage_of",
    "default_context",
    "read_file",
    "select",
    "sniff",
]
