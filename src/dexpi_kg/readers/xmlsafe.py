"""The one safe XML entry point of the analyser (decision record 0008, sections 1 and 3).

Every parse in ``src/dexpi_kg`` goes through this module; a test fails when another module calls
an lxml parsing function. The parser never resolves entities, never loads a document type
definition and never opens a network connection (FR-ING-010, NFR-SEC-001).
"""

from __future__ import annotations

import functools
import hashlib
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

_CHUNK = 1 << 20


def safe_parser() -> etree.XMLParser:
    """A new parser with the safe options of decision record 0008, section 3."""
    return etree.XMLParser(
        resolve_entities=False,
        no_network=True,
        load_dtd=False,
        dtd_validation=False,
        huge_tree=False,
        remove_blank_text=False,
        remove_comments=False,
    )


@dataclass(frozen=True, slots=True)
class ParseFailure:
    """Why a file could not be parsed: a classification, a message and a position."""

    reason: str
    message: str
    line: int | None = None
    column: int | None = None


def classify_error(error: BaseException) -> ParseFailure:
    """Convert an lxml, operating system or encoding error into a :class:`ParseFailure`."""
    if isinstance(error, etree.XMLSyntaxError):
        line, column = _position(error)
        text = str(error.msg) if getattr(error, "msg", None) else str(error)
        lowered = text.lower()
        if "document is empty" in lowered or "no element found" in lowered:
            return ParseFailure(
                "empty", "The file is empty: no XML element was found.", line, column
            )
        elif "amplification" in lowered or ("entity" in lowered and "loop" in lowered):
            reason = "entityExpansion"
        elif "depth" in lowered and "exceed" in lowered:
            reason = "depthExceeded"
        elif "utf-8" in lowered or "encoding" in lowered:
            reason = "encoding"
        else:
            reason = "notWellFormed"
        return ParseFailure(reason, text, line, column)
    if isinstance(error, UnicodeError):
        return ParseFailure("encoding", f"Invalid character encoding: {error}")
    if isinstance(error, etree.LxmlError):
        return ParseFailure("notWellFormed", str(error))
    if isinstance(error, MemoryError):
        return ParseFailure("memory", "The file is too large to parse in the available memory.")
    if isinstance(error, OSError):
        text = str(error)
        if "character encoding" in text.lower() or "invalid bytes" in text.lower():
            return ParseFailure("encoding", "Invalid bytes in the character encoding.")
        return ParseFailure("unreadable", f"The file cannot be read: {error.strerror or text}")
    return ParseFailure("notWellFormed", f"{type(error).__name__}: {error}")


def _position(error: etree.XMLSyntaxError) -> tuple[int | None, int | None]:
    position = getattr(error, "position", None)
    if isinstance(position, tuple) and len(position) == 2:
        line, column = position
        return (int(line) if line else None, int(column) if column else None)
    line = getattr(error, "lineno", None)
    return (int(line) if line else None, None)


#: libxml2 keeps a node's line in 16 bits; from line 65 535 on it falls back to another count.
_BIG_LINE = 65_535


@functools.cache
def _big_line_offset() -> int:
    """How many lines too high libxml2 reports a node from line 65 535 on (0 when it is exact).

    libxml2 2.14 (with lxml 6.1) reports every node that starts at line 65 535 or later one line
    too high. The offset is measured once on a synthetic document with this parser,
    so the correction disappears by itself with a libxml2 that counts right.
    """
    lines = _BIG_LINE + 4
    text = b"<r>\n" + b"<e/>\n" * (lines - 2) + b"</r>"
    root = etree.fromstring(text, safe_parser())
    last = root[-1]  # starts at line lines - 1
    reported = last.sourceline or 0
    return max(0, reported - (lines - 1))


def node_line(line: int | None) -> int | None:
    """The true line of a node line that libxml2 reported (``sourceline``, a validation error).

    Every line of an element or of a schema validation error goes through here, so that reported
    lines are exact for any file length. A reported line above 65 535 is lowered by the measured
    offset; a missing or non-positive line gives ``None``.
    """
    if not line or line <= 0:
        return None
    if line > _BIG_LINE:
        return line - _big_line_offset()
    return line


def element_line(element: etree._Element) -> int | None:
    """The exact line at which libxml2 places an element (see :func:`node_line`)."""
    return node_line(element.sourceline)


def parse_document(path: Path) -> etree._ElementTree:
    """Parse a whole file into a tree; raises the errors that :func:`classify_error` handles."""
    return etree.parse(str(path), safe_parser())


def has_document_type(tree: etree._ElementTree) -> bool:
    """Whether the document carries a document type declaration (which is ignored)."""
    info = tree.docinfo
    return bool(info.doctype) or info.internalDTD is not None or info.externalDTD is not None


def parse_schema_document(path: Path) -> etree._ElementTree:
    """Parse an XML Schema Definition file with the safe parser."""
    return etree.parse(str(path), safe_parser())


_SCHEMA_REFERENCE_TAGS = frozenset({"import", "include", "redefine"})
_XSD_NAMESPACE_URI = "http://www.w3.org/2001/XMLSchema"


def schema_reference_problem(path: Path) -> str | None:
    """Why a schema may not be compiled because of its ``import``, ``include`` or ``redefine``.

    lxml gives no resolver hook for these references, so libxml2 would open them itself, even
    outside the schema's folder. Every reference must be a relative file name that stays inside the
    folder of the schema file, after symbolic links are resolved; a web address or an absolute
    name is refused (NFR-SEC-001). The referenced files are checked in turn. A schema document with
    a document type declaration is refused too: libxml2 expands the entities of an included schema
    even though the safe parser does not. Returns ``None`` when
    all references are acceptable, else one sentence naming the first refused reference.
    """
    root = path.resolve().parent
    pending = [path.resolve()]
    seen: set[Path] = set()
    while pending:
        current = pending.pop()
        if current in seen:
            continue
        seen.add(current)
        try:
            document = etree.parse(str(current), safe_parser())
        except (etree.LxmlError, OSError):
            continue  # an unreadable file is reported by the compile step
        if has_document_type(document):
            return (
                f"{current.name} has a document type declaration, which is refused "
                "(an included schema could expand an external entity)"
            )
        for element in document.iter():
            tag = element.tag
            if not isinstance(tag, str):
                continue
            qualified = etree.QName(tag)
            if (
                qualified.namespace != _XSD_NAMESPACE_URI
                or qualified.localname not in _SCHEMA_REFERENCE_TAGS
            ):
                continue
            location = element.get("schemaLocation")
            if location is None:
                continue
            if "://" in location or location.startswith(("/", "\\")) or ":" in location[:3]:
                return f"{qualified.localname} of {location!r} is refused: only relative file names"
            target = (current.parent / location).resolve()
            if target != root and root not in target.parents:
                return (
                    f"{qualified.localname} of {location!r} is refused: "
                    "it leaves the folder of the schema file"
                )
            pending.append(target)
    return None


def iter_start_elements(
    path: Path, *, limit: int
) -> tuple[list[tuple[str, dict[str, str], int]], ParseFailure | None]:
    """The first ``limit`` start elements of a file, read as a stream (never the whole file).

    Each item is ``(local name, attributes, depth)`` with the root at depth 1; no element object
    escapes, so the partial tree is released when the stream closes. A read error ends the stream
    and is returned next to the elements read before it; this function does not raise.
    """
    found: list[tuple[str, dict[str, str], int]] = []
    try:
        stream = etree.iterparse(
            str(path),
            events=("start",),
            resolve_entities=False,
            no_network=True,
            load_dtd=False,
            huge_tree=False,
        )
        for _event, element in stream:
            tag = element.tag
            if not isinstance(tag, str):
                continue
            depth = 1 + sum(1 for _ in element.iterancestors())
            found.append((etree.QName(tag).localname, dict(element.attrib), depth))
            if len(found) >= limit:
                break
    except (etree.LxmlError, OSError, UnicodeError, MemoryError) as error:
        return found, classify_error(error)
    return found, None


def file_sha256(path: Path) -> str:
    """The lower-case hexadecimal SHA-256 digest of a file's bytes, read in chunks."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()
