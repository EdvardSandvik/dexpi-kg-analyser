"""The DEXPI 2.x reader: a registered stub (FR-ING-014).

DEXPI 2.x uses a different serialisation ("DEXPI XML", root ``Model``). Version 1 of the analyser
only detects it and reports ``unsupported-version``. A real 2.x reader replaces this module and
adds no change to the 1.x code.
"""

from __future__ import annotations

from pathlib import Path

from dexpi_kg.model.read_result import ReaderContext, ReadResult
from dexpi_kg.readers.diagnostics import unsupported_version_finding
from dexpi_kg.readers.sniff import SourceSignature

READER_ID = "dexpi-xml-2"


class DexpiXmlStub:
    """Returns an ``unsupported-version`` finding for every file it is given."""

    reader_id = READER_ID

    def read(self, path: Path, signature: SourceSignature, context: ReaderContext) -> ReadResult:
        """Report that DEXPI 2.x is not read in this version; no model is built."""
        hint = tuple(signature.import_sources)
        finding = unsupported_version_finding(
            file=context.source_file,
            message=(
                "The file is DEXPI XML (root element Model, DEXPI 2.x). This version of the "
                "analyser reads DEXPI 1.3 and 1.4 only."
            ),
            reason="dexpiXml2NotImplemented",
            evidence={"root": signature.root or "", "importSources": hint},
        )
        return ReadResult(reader_id=READER_ID, status="unsupported-version", findings=(finding,))


def make_reader() -> DexpiXmlStub:
    """The stub reader."""
    return DexpiXmlStub()
