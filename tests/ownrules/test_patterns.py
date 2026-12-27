"""The pattern matcher of own rules: the same answers as ``re``, in linear time."""

from __future__ import annotations

import random
import re
import time

import pytest

from dexpi_kg.ownrules.patterns import PatternError, TextPattern

TEXTS = ["", "a", "b", "ab", "aab", "abab", "P4711", "P471", "p4711", "P4711A", "a-b", "a.b", "[x]"]
TEXTS += ["a\nb", "DN 50", "80HB13", "é", "a_1", "\\", "^", "]", "-", "aaaa", "\t"]


@pytest.mark.parametrize(
    "pattern",
    [
        *("", "a", "a*", "a+b", "a?b", "(ab)+", "(?:ab){2}", "a{2,}", "a{0,2}b?", "a|b|", "(a|b)*"),
        *("^P[0-9]{4}$", r"P\d{3,4}", "[^a]", "[^a-z]+", "[]x[]+", "[a-]+", r"[\d.]+HB\d+", "a.b"),
        *(r"a\.b", r"\w+", r"\W", r"\S+\s\S+", "a$|^b", "a^b", "a$b", "(^a|b$)+", "()*", "(a*)*"),
        *("(a*)+b", "(a|ab)(b|)", "a+?b", r"\[x\]", r"\t", r"[\]\\^-]", "é", "($|a)*", "(^)a"),
    ],
)
def test_it_agrees_with_the_standard_library(pattern: str) -> None:
    ours, theirs = TextPattern(pattern), re.compile(pattern, re.ASCII)
    for text in TEXTS:
        assert ours.matches(text) == (theirs.fullmatch(text) is not None), (pattern, text)


def _random_pattern(source: random.Random, depth: int = 0) -> str:
    kind = source.randrange(8 if depth < 3 else 3)
    if kind < 3:
        return source.choice(["a", "b", ".", "[ab]", "[^a]", "[a-c]", r"\w", "^", "$"])
    if kind < 5:
        return "".join(_random_pattern(source, depth + 1) for _ in range(source.randrange(1, 4)))
    if kind == 5:
        return f"({_random_pattern(source, depth + 1)}|{_random_pattern(source, depth + 1)})"
    repeat = source.choice(["*", "+", "?", "{2}", "{1,2}", "{0,1}"])
    return f"({_random_pattern(source, depth + 1)}){repeat}"


def test_it_agrees_with_the_standard_library_on_random_patterns() -> None:
    source = random.Random(20261226)
    texts = ["".join(source.choice("abc") for _ in range(n % 7)) for n in range(40)]
    for _ in range(1500):
        pattern = _random_pattern(source)
        ours, theirs = TextPattern(pattern), re.compile(pattern, re.ASCII)
        for text in texts:
            assert ours.matches(text) == (theirs.fullmatch(text) is not None), (pattern, text)


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("(a", "no matching )"),
        ("a)", "no matching ("),
        ("[a", "no matching ]"),
        ("*a", "nothing before * to repeat"),
        ("a**", "two repetitions"),
        ("a++", "two repetitions"),
        ("^*", "cannot be repeated"),
        ("a{x}", "must be a count"),
        ("a{3,2}", "larger number first"),
        ("a{1001}", "larger than 1000"),
        ("[z-a]", "from a lower to a higher"),
        (r"[\d-z]", "from a lower to a higher"),
        ("[[:alpha:]]", "not supported"),
        ("(?=a)", "not supported"),
        ("(?i)a", "not supported"),
        (r"(a)\1", "not supported"),
        (r"\bP", "not supported"),
        ("a\\", "ends with a single"),
        ("a" * 501, "longer than 500"),
        ("(" * 31 + ")" * 31, "nested deeper than 30"),
        ("((a{1000}){1000}){1000}", "too large"),
        ("((()" + "{1000}" + "){1000}){1000}", "too large"),
    ],
)
def test_a_pattern_it_does_not_read_is_refused(pattern: str, expected: str) -> None:
    started = time.monotonic()
    with pytest.raises(PatternError, match=re.escape(expected)):
        TextPattern(pattern)
    assert time.monotonic() - started < 1


@pytest.mark.parametrize(
    "pattern", ["(a+)+b", "(a*)*b", "(a|a)*b", "(a|aa)+b", ".*.*.*.*b", "(a?){30}a{30}b"]
)
def test_patterns_that_stop_a_backtracking_matcher_are_quick(pattern: str) -> None:
    compiled = TextPattern(pattern)
    started = time.monotonic()
    assert not compiled.matches("a" * 5000)
    assert compiled.matches("a" * 60 + "b")
    assert time.monotonic() - started < 1


def test_the_largest_pattern_stays_bounded() -> None:
    compiled = TextPattern("(a|b)*a(a|b){350}")
    source = random.Random(1)
    text = "".join(source.choice("ab") for _ in range(2000))
    started = time.monotonic()
    assert compiled.matches(text) == (text[-351] == "a")
    assert time.monotonic() - started < 10
