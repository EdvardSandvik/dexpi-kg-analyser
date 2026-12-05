"""The reader interface (decision record 0003)."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from dexpi_kg.model.read_result import ReaderContext, ReadResult
from dexpi_kg.readers.sniff import SourceSignature


class Reader(Protocol):
    """A reader turns one file into a :class:`ReadResult` and never raises on bad input."""

    def read(self, path: Path, signature: SourceSignature, context: ReaderContext) -> ReadResult:
        """Read ``path``; ``signature`` is what the sniffer found in it."""
        ...
