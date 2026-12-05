"""The text of an input file, decoded and cut into lines the way libxml2 counts them.

The file is read as bytes and decoded by its byte order mark or its XML declaration (UTF-8, UTF-16
little or big endian, ISO-8859-1 and the other encodings Python knows by the declared name). The
text is never interpreted: it is only decoded and split.

Line counting follows libxml2 (measured with lxml 6.1 and libxml2 2.14): ``\\n`` and
``\\r\\n`` end a line, a lone ``\\r`` does **not** (libxml2 normalises it to a line feed in the
content but does not advance its line counter), and neither do U+0085 or U+2028. So line *n* of
:class:`SourceText` is the line *n* that the analyser reports. A lone ``\\r`` stays in its line.

The decoding itself is shared with the readers (:mod:`dexpi_kg.readers.elementlines`). A file that
cannot be read or decoded gives a :class:`SourceText` without lines and with a ``problem`` sentence;
nothing here raises.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from dexpi_kg.readers.elementlines import decode_text, detect_encoding

__all__ = [
    "SourceText",
    "decode_source",
    "detect_encoding",
    "read_source_text",
    "split_lines",
]


@dataclass(frozen=True, slots=True)
class SourceText:
    """The lines of a file (without their line ends), its encoding, or why it cannot be shown.

    ``lines`` is empty exactly when ``problem`` is set. ``size`` is the file size in bytes.
    """

    lines: tuple[str, ...]
    encoding: str | None
    problem: str | None = None
    size: int = 0

    @property
    def line_count(self) -> int:
        """The number of lines."""
        return len(self.lines)

    def joined(self) -> str:
        """The lines joined by ``\\n``: the text with every line end written as ``\\n``."""
        return "\n".join(self.lines)


def split_lines(text: str) -> tuple[str, ...]:
    """The lines of ``text`` as libxml2 counts them: split at ``\\n``, a ``\\r`` before it dropped.

    A final line end does not open another line (as in a text editor's line count); an empty
    text has no lines.
    """
    if not text:
        return ()
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    return tuple(line[:-1] if line.endswith("\r") else line for line in lines)


def decode_source(data: bytes) -> SourceText:
    """Decode the bytes of an XML file into a :class:`SourceText` (never raises)."""
    decoded = decode_text(data)
    if decoded.problem is not None:
        return SourceText((), decoded.encoding, decoded.problem, len(data))
    lines = split_lines(decoded.text)
    if not lines:
        return SourceText((), decoded.encoding, "The file is empty.", len(data))
    return SourceText(lines, decoded.encoding, None, len(data))


def read_source_text(path: Path) -> SourceText:
    """Read and decode a file (a file that cannot be read gives a problem, never an exception)."""
    try:
        data = path.read_bytes()
    except OSError as error:
        return SourceText((), None, f"The file cannot be read: {error.strerror or error}.", 0)
    return decode_source(data)
