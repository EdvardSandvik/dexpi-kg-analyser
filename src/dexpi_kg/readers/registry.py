"""The reader registry (decision record 0003).

``READERS`` is an ordered, fixed tuple; ``select`` returns the first entry that accepts a file's
signature. There is no mutable registration: a test that needs another reader passes an extended
tuple to :func:`select`, which changes no module (FR-ING-006, FR-ING-014).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from dexpi_kg.model.provenance import FileFormat
from dexpi_kg.readers.base import Reader
from dexpi_kg.readers.dexpi_xml import reader as dexpi_xml
from dexpi_kg.readers.proteus import v1_3, v1_4
from dexpi_kg.readers.proteus.profile import ProteusProfile
from dexpi_kg.readers.sniff import DEXPI_XML_ROOT, PROTEUS_ROOT, SourceSignature


@dataclass(frozen=True, slots=True)
class ReaderSpec:
    """One registry entry: an identifier, a file format, an acceptance test and a factory."""

    id: str
    file_format: FileFormat
    accepts: Callable[[SourceSignature], bool]
    factory: Callable[[], Reader]


def _proteus_accepts(profile: ProteusProfile) -> Callable[[SourceSignature], bool]:
    """A Proteus file whose ``SchemaVersion`` is in the family of a value the profile knows."""

    def accepts(signature: SourceSignature) -> bool:
        return (
            signature.root == PROTEUS_ROOT
            and profile.known_version(signature.schema_version) is not None
        )

    return accepts


def _dexpi_xml_accepts(signature: SourceSignature) -> bool:
    return signature.root == DEXPI_XML_ROOT


READERS: tuple[ReaderSpec, ...] = (
    ReaderSpec(
        id=v1_3.PROFILE_1_3.reader_id,
        file_format="proteusXml",
        accepts=_proteus_accepts(v1_3.PROFILE_1_3),
        factory=v1_3.make_reader,
    ),
    ReaderSpec(
        id=v1_4.PROFILE_1_4.reader_id,
        file_format="proteusXml",
        accepts=_proteus_accepts(v1_4.PROFILE_1_4),
        factory=v1_4.make_reader,
    ),
    ReaderSpec(
        id=dexpi_xml.READER_ID,
        file_format="dexpiXml",
        accepts=_dexpi_xml_accepts,
        factory=dexpi_xml.make_reader,
    ),
)


def select(
    signature: SourceSignature, readers: tuple[ReaderSpec, ...] = READERS
) -> ReaderSpec | None:
    """The first reader that accepts the signature, or ``None``."""
    for spec in readers:
        if spec.accepts(signature):
            return spec
    return None
