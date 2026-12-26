"""Text patterns of own rules, matched with RE2 (decision record 0014, decision 4).

The matching time of RE2 grows linearly with the text, whatever the pattern. The ``re`` module of
the standard library backtracks: ``(a+)+b`` takes seconds on 27 letters and doubles with each
further letter, so a rule file from someone else could stop the analyser. RE2 has no look-around
and no back-references; a pattern that uses them is refused with a message.
"""

from __future__ import annotations

import re2

#: The longest pattern accepted, in characters.
MAX_PATTERN_LENGTH = 500


class PatternError(ValueError):
    """The text is not a pattern that RE2 accepts."""


class TextPattern:
    """A compiled pattern that must match the whole text."""

    def __init__(self, text: str) -> None:
        if len(text) > MAX_PATTERN_LENGTH:
            raise PatternError(f"it is longer than {MAX_PATTERN_LENGTH} characters")
        options = re2.Options()
        options.log_errors = False
        try:
            self._compiled = re2.compile(text, options)
        except re2.error as error:
            detail = error.args[0] if error.args else "not a valid pattern"
            if isinstance(detail, bytes):
                detail = detail.decode("utf-8", errors="replace")
            raise PatternError(str(detail)) from error
        self.text = text

    def matches(self, value: str) -> bool:
        """Whether the pattern matches the whole of ``value``."""
        return self._compiled.fullmatch(value) is not None

    def __eq__(self, other: object) -> bool:
        return isinstance(other, TextPattern) and other.text == self.text

    def __hash__(self) -> int:
        return hash(self.text)
