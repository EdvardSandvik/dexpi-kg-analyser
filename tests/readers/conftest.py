"""Shared helpers for the reader tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from dexpi_kg.model import ReaderContext, ReadResult
from dexpi_kg.readers import read_file, xsd

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
PUBLIC_DIRECTORY = FIXTURES / "public" / "dexpi-1.3"
SYNTHETIC_DIRECTORY = FIXTURES / "synthetic"
BROKEN_DIRECTORY = FIXTURES / "broken"
XSD_CACHE = ROOT / ".cache" / "proteus-xsd"
GOLDEN_DIRECTORY = Path(__file__).parent / "golden"

PUBLIC_FILES = sorted(PUBLIC_DIRECTORY.glob("*.xml"))
SYNTHETIC_FILES = sorted(SYNTHETIC_DIRECTORY.rglob("*.xml"))
BROKEN_FILES = sorted(BROKEN_DIRECTORY.glob("*.xml"))

HEADER_14 = (
    '<PlantInformation Application="Dexpi" ApplicationVersion="1.4" Date="2026-10-08" '
    'Discipline="PID" Is3D="no" OriginatingSystem="test" SchemaVersion="4.2" '
    'Time="12:00:00" Units="mm"><UnitsOfMeasure/></PlantInformation>'
)
HEADER_13 = HEADER_14.replace('"1.4"', '"1.3"').replace('"4.2"', '"4.1.1"')

requires_xsd = pytest.mark.skipif(
    not any(XSD_CACHE.rglob("*.xsd")),
    reason=f"Proteus schemas not in {XSD_CACHE}; run `make xsd`",
)


def context_for(path: Path, **overrides: object) -> ReaderContext:
    """A context whose source file is the path relative to ``tests/fixtures`` when possible."""
    try:
        relative = path.relative_to(FIXTURES).as_posix()
    except ValueError:
        relative = path.name
    return ReaderContext(document_key=relative, source_file=relative, **overrides)  # type: ignore[arg-type]


def read_fixture(path: Path, **overrides: object) -> ReadResult:
    """Read a fixture with a stable source file name."""
    return read_file(path, context_for(path, **overrides))


def write_plant(
    directory: Path, body: str, *, version: str = "1.4", name: str = "plant.xml", head: str = ""
) -> Path:
    """Write a small Proteus file with a valid header and ``body`` as content."""
    header = HEADER_14 if version == "1.4" else HEADER_13
    path = directory / name
    path.write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n{head}<PlantModel>\n{header}\n{body}\n'
        "</PlantModel>\n",
        encoding="utf-8",
    )
    return path


def read_body(
    directory: Path, body: str, *, version: str = "1.4", **overrides: object
) -> ReadResult:
    """Read a small file built by :func:`write_plant`."""
    path = write_plant(directory, body, version=version)
    return read_file(path, context_for(path, **overrides))


@pytest.fixture
def no_default_schemas(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the schema locator ignore the default cache directories."""
    monkeypatch.setattr(xsd, "_default_directories", lambda: [])
    monkeypatch.delenv(xsd.XSD_DIR_ENVIRONMENT, raising=False)
