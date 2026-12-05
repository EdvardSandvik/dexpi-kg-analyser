"""Detection of the file flavour and the declared version (decision record 0008, stage 1).

The sniffer reads a file as a stream and stops after the first few start elements, so it never
loads a whole file. It never raises: an unreadable file yields a signature with a ``failure``.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from dexpi_kg.readers.xmlsafe import ParseFailure, iter_start_elements

#: How many start elements the sniffer reads at most.
SNIFF_ELEMENT_LIMIT = 200
PROTEUS_ROOT = "PlantModel"
DEXPI_XML_ROOT = "Model"


@dataclass(frozen=True, slots=True)
class SourceSignature:
    """What the first elements of a file say about it.

    ``root`` is the local name of the root element. For a Proteus file, ``schema_version`` and
    ``application_version`` are the attributes of ``PlantInformation`` (``None`` when absent) and
    ``has_plant_information`` says whether that element follows the root. For a root named
    ``Model`` (DEXPI 2.x), ``import_sources`` holds the ``source`` attribute of each ``Import``
    child, a heuristic hint only. ``failure`` is set when no root element could be read, or when
    a read error stopped the stream before the header of a Proteus file was found.
    """

    root: str | None = None
    schema_version: str | None = None
    application_version: str | None = None
    has_plant_information: bool = False
    import_sources: tuple[str, ...] = ()
    failure: ParseFailure | None = None


def sniff(path: Path) -> SourceSignature:
    """Read the root element and the header attributes of a file; never raises."""
    try:
        elements, failure = iter_start_elements(path, limit=SNIFF_ELEMENT_LIMIT)
    except Exception as error:  # a guard of last resort: sniffing must never raise
        return SourceSignature(
            failure=ParseFailure("notWellFormed", f"{type(error).__name__}: {error}")
        )
    if not elements:
        return SourceSignature(
            failure=failure or ParseFailure("empty", "The file holds no XML element.")
        )
    root = elements[0][0]
    if root == PROTEUS_ROOT:
        for name, attributes, depth in elements[1:]:
            if depth == 2:
                if name == "PlantInformation":
                    return SourceSignature(
                        root=root,
                        schema_version=attributes.get("SchemaVersion"),
                        application_version=attributes.get("ApplicationVersion"),
                        has_plant_information=True,
                    )
                break
        return SourceSignature(root=root, failure=failure)
    if root == DEXPI_XML_ROOT:
        sources = tuple(
            attributes["source"]
            for name, attributes, depth in elements[1:]
            if depth == 2 and name == "Import" and "source" in attributes
        )
        return SourceSignature(root=root, import_sources=sources)
    return SourceSignature(root=root)
