"""Hypothesis mutation test (NFR-ROB-001): mutated fixtures never raise an uncaught exception.

Each run mutates the bytes of small public, synthetic and broken fixtures (flips, truncations,
deletions, insertions, duplications) and the text of their attributes, then reads the result. The
property: ``read_file`` returns a result, the result holds no internal-error finding, and a model
that exists has no integrity problem.
"""

from __future__ import annotations

import itertools
import re
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from conftest import (
    BROKEN_DIRECTORY,
    PUBLIC_DIRECTORY,
    SYNTHETIC_DIRECTORY,
    context_for,
)
from dexpi_kg.model import ReadResult
from dexpi_kg.readers import read_file

BASES = [
    SYNTHETIC_DIRECTORY / "dexpi-1.4" / "complete-plant.xml",
    SYNTHETIC_DIRECTORY / "dexpi-1.3" / "complete-plant.xml",
    SYNTHETIC_DIRECTORY / "dexpi-1.4" / "kind-piping.xml",
    PUBLIC_DIRECTORY / "E06V01-VER.EX01.xml",
    PUBLIC_DIRECTORY / "I02V01-VER.EX01.xml",
    PUBLIC_DIRECTORY / "P02V01-VER.EX01.xml",
    BROKEN_DIRECTORY / "connection-one-end.xml",
    BROKEN_DIRECTORY / "dangling-item-id.xml",
]
DATA = [path.read_bytes() for path in BASES]
ATTRIBUTE = re.compile(rb'(\w+)="([^"]*)"')
NOISE = [b"0", b"-1", b"99999", b"", b"x y", b"id", b"Nozzle-1", b"signal", b"1", b"2", b"V-101"]


def flip(data: bytes, position: int, value: int) -> bytes:
    if not data:
        return data
    index = position % len(data)
    return data[:index] + bytes([value]) + data[index + 1 :]


def truncate(data: bytes, position: int) -> bytes:
    return data[: position % (len(data) + 1)]


def delete(data: bytes, start: int, length: int) -> bytes:
    index = start % (len(data) + 1)
    return data[:index] + data[index + length :]


def insert(data: bytes, start: int, payload: bytes) -> bytes:
    index = start % (len(data) + 1)
    return data[:index] + payload + data[index:]


def duplicate(data: bytes, start: int, length: int) -> bytes:
    index = start % (len(data) + 1)
    return data[:index] + data[index : index + length] * 2 + data[index + length :]


def change_attribute(data: bytes, which: int, noise: bytes) -> bytes:
    matches = list(ATTRIBUTE.finditer(data))
    if not matches:
        return data
    match = matches[which % len(matches)]
    return data[: match.start(2)] + noise + data[match.end(2) :]


def _self_closed(lines: list[bytes]) -> list[int]:
    """Indices of lines that hold one complete, self-closed element."""
    return [i for i, line in enumerate(lines) if line.strip().endswith(b"/>")]


def drop_lines(data: bytes, start: int, count: int) -> bytes:
    lines = data.split(b"\n")
    candidates = _self_closed(lines)
    if not candidates:
        return data
    index = candidates[start % len(candidates)]
    return b"\n".join(lines[:index] + lines[index + 1 :])


def repeat_lines(data: bytes, start: int, count: int) -> bytes:
    lines = data.split(b"\n")
    candidates = _self_closed(lines)
    if not candidates:
        return data
    index = candidates[start % len(candidates)]
    return b"\n".join(lines[: index + 1] + lines[index : index + 1] * count + lines[index + 1 :])


def swap_lines(data: bytes, first: int, second: int) -> bytes:
    lines = data.split(b"\n")
    candidates = _self_closed(lines)
    if not candidates:
        return data
    a, b = candidates[first % len(candidates)], candidates[second % len(candidates)]
    lines[a], lines[b] = lines[b], lines[a]
    return b"\n".join(lines)


def reuse_value(data: bytes, target: int, source: int) -> bytes:
    """Point one attribute value at the value of another attribute (dangling or crossed refs)."""
    matches = list(ATTRIBUTE.finditer(data))
    if len(matches) < 2:
        return data
    chosen = matches[target % len(matches)]
    value = matches[source % len(matches)].group(2)
    return data[: chosen.start(2)] + value + data[chosen.end(2) :]


BYTE_KINDS = ["flip", "truncate", "delete", "insert", "duplicate"]
STRUCTURE_KINDS = ["attr", "drop", "repeat", "swap", "reuse", "reuse", "attr"]


@st.composite
def mutations(draw: st.DrawFn) -> bytes:
    """Half of the examples use byte-level mutations, half keep the XML well-formed mostly."""
    data = DATA[draw(st.integers(0, len(DATA) - 1))]
    KINDS = draw(st.sampled_from([BYTE_KINDS, STRUCTURE_KINDS, STRUCTURE_KINDS]))  # noqa: N806
    for _ in range(draw(st.integers(1, 4))):
        position = draw(st.integers(0, 10_000_000))
        kind = draw(st.sampled_from(KINDS))
        if kind == "flip":
            data = flip(data, position, draw(st.integers(0, 255)))
        elif kind == "truncate":
            data = truncate(data, position)
        elif kind == "delete":
            data = delete(data, position, draw(st.integers(1, 400)))
        elif kind == "insert":
            data = insert(data, position, draw(st.binary(min_size=1, max_size=40)))
        elif kind == "duplicate":
            data = duplicate(data, position, draw(st.integers(1, 600)))
        elif kind == "drop":
            data = drop_lines(data, position, draw(st.integers(1, 6)))
        elif kind == "repeat":
            data = repeat_lines(data, position, draw(st.integers(1, 6)))
        elif kind == "swap":
            data = swap_lines(data, position, draw(st.integers(0, 10_000_000)))
        elif kind == "reuse":
            data = reuse_value(data, position, draw(st.integers(0, 10_000_000)))
        else:
            data = change_attribute(data, position, draw(st.sampled_from(NOISE)))
    return data


@pytest.fixture(scope="module")
def work_directory(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return tmp_path_factory.mktemp("mutations")


COUNTER = itertools.count()
OUTCOMES: dict[str, int] = {}


def check(result: ReadResult) -> None:
    assert isinstance(result, ReadResult)
    for finding in result.findings:
        assert finding.evidence.get("reason") != "internalError", finding.message
    if result.model is not None:
        assert result.model.integrity_problems() == []
    OUTCOMES[result.status] = OUTCOMES.get(result.status, 0) + 1


@settings(
    max_examples=300,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.function_scoped_fixture],
    derandomize=False,
)
@given(data=mutations())
def test_mutated_fixtures_never_raise(data: bytes, work_directory: Path) -> None:
    path = work_directory / f"mutant-{next(COUNTER) % 8}.xml"
    path.write_bytes(data)
    check(read_file(path, context_for(path)))


def test_the_mutations_reach_every_outcome() -> None:
    """A guard against a mutation test that only ever hits the parse error path."""
    if not OUTCOMES:
        pytest.skip("the mutation test did not run in this session")
    assert sum(OUTCOMES.values()) >= 200
    assert OUTCOMES.get("failed", 0) > 0
    assert OUTCOMES.get("ok", 0) + OUTCOMES.get("partial", 0) > 0
