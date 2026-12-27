"""Text patterns of own rules, matched in linear time (decision record 0015, decision 4).

The ``re`` module of the standard library backtracks: ``(a+)+b`` takes seconds on 27 letters and
doubles with each further letter, so a rule file from someone else could stop the analyser. This
module reads the common part of the same syntax and follows every possible reading of the text at
once (Thompson's construction), so the time grows with the length of the text and never
exponentially. Look-around, back-references and the other rarely used forms are refused with a
message. A pattern must match the whole text; upper and lower case differ.

It is our own code and not a library because a pattern library with this property (RE2) is compiled
code, which has no ready-made package for every system the analyser runs on.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TypeAlias

#: The longest pattern accepted, in characters.
MAX_PATTERN_LENGTH = 500
#: The largest number in ``{...}``, the deepest nesting of groups, and the size of the pattern once
#: its repetitions are written out.
MAX_REPEAT = 1000
MAX_NESTING = 30
MAX_SIZE = 2000
#: The steps remembered between texts; past this number the memory is emptied.
_MAX_REMEMBERED = 2000

_LAST = 0x10FFFF
Ranges: TypeAlias = tuple[tuple[int, int], ...]


class PatternError(ValueError):
    """The text is not a pattern that the analyser reads."""


# ----------------------------------------------------------------------------- the parsed pattern


@dataclass(frozen=True, slots=True)
class _Set:
    """One character out of some ranges."""

    ranges: Ranges


@dataclass(frozen=True, slots=True)
class _Edge:
    """``^`` or ``$``: the start or the end of the text."""

    start: bool


@dataclass(frozen=True, slots=True)
class _Sequence:
    items: tuple[_Node, ...]


@dataclass(frozen=True, slots=True)
class _Choice:
    items: tuple[_Node, ...]


@dataclass(frozen=True, slots=True)
class _Repeat:
    item: _Node
    least: int
    most: int | None


_Node: TypeAlias = _Set | _Edge | _Sequence | _Choice | _Repeat


def _merged(ranges: Iterable[tuple[int, int]]) -> Ranges:
    result: list[tuple[int, int]] = []
    for low, high in sorted(ranges):
        if result and low <= result[-1][1] + 1:
            result[-1] = (result[-1][0], max(high, result[-1][1]))
        else:
            result.append((low, high))
    return tuple(result)


def _all_but(ranges: Ranges) -> Ranges:
    result, position = [], 0
    for low, high in ranges:
        if low > position:
            result.append((position, low - 1))
        position = high + 1
    if position <= _LAST:
        result.append((position, _LAST))
    return tuple(result)


def _of(characters: str) -> Ranges:
    return _merged((ord(c), ord(c)) for c in characters)


_DIGIT: Ranges = ((48, 57),)
_WORD = _merged([(48, 57), (65, 90), (95, 95), (97, 122)])
_SPACE = _of(" \t\n\r\f")
_CLASSES = {
    "d": _DIGIT,
    "D": _all_but(_DIGIT),
    "w": _WORD,
    "W": _all_but(_WORD),
    "s": _SPACE,
    "S": _all_but(_SPACE),
}
_CONTROL = {"t": "\t", "n": "\n", "r": "\r"}
_COUNTS = re.compile(r"\{(\d{1,6})(?:(,)(\d{0,6}))?\}")


class _Parser:
    """Reads the pattern text; every refusal says what to write instead."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.position = 0
        self.depth = 0

    def _peek(self) -> str:
        return self.text[self.position : self.position + 1]

    def _next(self) -> str:
        character = self._peek()
        self.position += 1
        return character

    def parse(self) -> _Node:
        node = self._choice()
        if self._peek():  # only a closing bracket ends a choice early
            raise PatternError("a ) has no matching (; write \\) for the character itself")
        return node

    def _choice(self) -> _Node:
        items = [self._sequence()]
        while self._peek() == "|":
            self.position += 1
            items.append(self._sequence())
        return items[0] if len(items) == 1 else _Choice(tuple(items))

    def _sequence(self) -> _Node:
        items: list[_Node] = []
        while self._peek() not in ("", "|", ")"):
            items.append(self._repeated(self._item()))
        return _Sequence(tuple(items))

    def _repeated(self, item: _Node) -> _Node:
        sign = self._peek()
        if sign and sign in "*+?":
            self.position += 1
            least, most = {"*": (0, None), "+": (1, None), "?": (0, 1)}[sign]
        elif sign == "{":
            found = _COUNTS.match(self.text, self.position)
            if found is None:
                raise PatternError("a { must be a count such as {4} or {2,3}; write \\{ for it")
            self.position = found.end()
            least = int(found[1])
            most = least if found[2] is None else int(found[3]) if found[3] else None
            if max(least, most or 0) > MAX_REPEAT:
                raise PatternError(f"a count is larger than {MAX_REPEAT}")
            if most is not None and most < least:
                raise PatternError("a count has the larger number first")
        else:
            return item
        if isinstance(item, _Edge):
            raise PatternError("^ and $ cannot be repeated")
        if self._peek() == "?":  # "as few as possible" makes no difference to a whole match
            self.position += 1
        if self._peek() and self._peek() in "*+?{":
            raise PatternError("two repetitions follow each other; put the first in ( )")
        return _Repeat(item, least, most)

    def _item(self) -> _Node:
        character = self._next()
        if character == "(":
            return self._group()
        if character == "[":
            return _Set(self._set())
        if character == ".":
            return _Set(_all_but(_of("\n")))
        if character in "^$":
            return _Edge(start=character == "^")
        if character == "\\":
            return _Set(self._escaped())
        if character in "*+?{":
            raise PatternError(f"there is nothing before {character} to repeat")
        return _Set(_of(character))

    def _group(self) -> _Node:
        if self._peek() == "?":
            if self.text[self.position : self.position + 2] != "?:":
                raise PatternError("groups that start with (? are not supported, only (?: )")
            self.position += 2
        self.depth += 1
        if self.depth > MAX_NESTING:
            raise PatternError(f"groups are nested deeper than {MAX_NESTING}")
        node = self._choice()
        if self._next() != ")":
            raise PatternError("a ( has no matching ); write \\( for the character itself")
        self.depth -= 1
        return node

    def _escaped(self) -> Ranges:
        character = self._next()
        if not character:
            raise PatternError("it ends with a single \\")
        if character in _CLASSES:
            return _CLASSES[character]
        if character in _CONTROL:
            return _of(_CONTROL[character])
        if character.isalnum():
            raise PatternError(f"\\{character} is not supported")
        return _of(character)

    def _set(self) -> Ranges:
        negated = self._peek() == "^"
        self.position += negated
        ranges: list[tuple[int, int]] = []
        first = True
        while first or self._peek() != "]":
            low = self._set_member()
            if self._peek() == "-" and self.text[self.position + 1 : self.position + 2] != "]":
                self.position += 1
                high = self._set_member()
                if not (_single(low) and _single(high)) or high[0][0] < low[0][0]:
                    raise PatternError("a range in [ ] must go from a lower to a higher character")
                low = ((low[0][0], high[0][0]),)
            ranges.extend(low)
            first = False
        self.position += 1
        merged = _merged(ranges)
        return _all_but(merged) if negated else merged

    def _set_member(self) -> Ranges:
        character = self._next()
        if not character:
            raise PatternError("a [ has no matching ]; write \\[ for the character itself")
        if character == "[" and self._peek() == ":":
            raise PatternError("names such as [:alpha:] are not supported; write a-zA-Z")
        return self._escaped() if character == "\\" else _of(character)


def _single(ranges: Ranges) -> bool:
    return len(ranges) == 1 and ranges[0][0] == ranges[0][1]


# ------------------------------------------------------------------------------------- matching

_States: TypeAlias = frozenset[int]


@dataclass(slots=True)
class _State:
    """A point in the pattern: it reads a character (``ranges``), waits for the start or the end of
    the text (``edge``), or only leads on. ``to`` are the points after it."""

    to: tuple[int, ...]
    ranges: Ranges | None = None
    edge: _Edge | None = None


class TextPattern:
    """A pattern that must match the whole text."""

    def __init__(self, text: str) -> None:
        if len(text) > MAX_PATTERN_LENGTH:
            raise PatternError(f"it is longer than {MAX_PATTERN_LENGTH} characters")
        self.text = text
        self._size = 0
        self._states = [_State(to=())]  # state 0: the pattern has matched
        self._entry = frozenset({self._add(_Parser(text).parse(), 0)})
        self._remembered: dict[tuple[_States, str, bool], _States] = {}

    def _new(self, state: _State) -> int:
        self._states.append(state)
        return len(self._states) - 1

    def _add(self, node: _Node, then: int) -> int:
        """Add the states of ``node``, which lead to ``then``; returns the first of them."""
        self._size += 1  # counts empty groups too, so that repeating them is bounded as well
        if self._size > MAX_SIZE:
            raise PatternError("its repetitions make it too large; use smaller counts")
        if isinstance(node, _Set):
            return self._new(_State(to=(then,), ranges=node.ranges))
        if isinstance(node, _Edge):
            return self._new(_State(to=(then,), edge=node))
        if isinstance(node, _Sequence):
            for item in reversed(node.items):
                then = self._add(item, then)
            return then
        if isinstance(node, _Choice):
            return self._new(_State(to=tuple(self._add(item, then) for item in node.items)))
        if node.most is None:
            loop = self._new(_State(to=()))
            self._states[loop].to = (self._add(node.item, loop), then)
            entry = loop
        else:
            entry = then
            for _ in range(node.most - node.least):
                entry = self._new(_State(to=(self._add(node.item, entry), then)))
        for _ in range(node.least):
            entry = self._add(node.item, entry)
        return entry

    def _reached(self, states: _States, *, at_start: bool, at_end: bool) -> set[int]:
        """``states`` and every state they lead to without reading a character."""
        seen, waiting = set(states), list(states)
        while waiting:
            state = self._states[waiting.pop()]
            if state.ranges is not None:
                continue
            if state.edge is not None and not (at_start if state.edge.start else at_end):
                continue
            for target in state.to:
                if target not in seen:
                    seen.add(target)
                    waiting.append(target)
        return seen

    def _step(self, states: _States, character: str, *, at_start: bool) -> _States:
        """The states after reading ``character``."""
        key = (states, character, at_start)
        known = self._remembered.get(key)
        if known is not None:
            return known
        code = ord(character)
        after = frozenset(
            state.to[0]
            for state in map(
                self._states.__getitem__, self._reached(states, at_start=at_start, at_end=False)
            )
            if state.ranges is not None and any(low <= code <= high for low, high in state.ranges)
        )
        if len(self._remembered) >= _MAX_REMEMBERED:
            self._remembered.clear()
        self._remembered[key] = after
        return after

    def matches(self, value: str) -> bool:
        """Whether the pattern matches the whole of ``value``."""
        states = self._entry
        for position, character in enumerate(value):
            states = self._step(states, character, at_start=position == 0)
            if not states:
                return False
        return 0 in self._reached(states, at_start=not value, at_end=True)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, TextPattern) and other.text == self.text

    def __hash__(self) -> int:
        return hash(self.text)
