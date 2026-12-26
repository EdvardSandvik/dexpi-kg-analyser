"""Golden SVGs of the three public Proteus graphics files and of the DEXPI 2.0.1 reference P&ID
(record 0012 decision 12 and its amendment of 2026-12-20).

The SVG of each file must be byte-identical to the stored golden file, so it is the same across
runs, processes and machines. After a deliberate change of the writer, regenerate with
``UPDATE_GOLDEN=1 .venv/bin/pytest tests/drawing/test_drawing_golden.py`` and look at the
difference before keeping it.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from drawing_helpers import GRAPHICS_FILES, PUBLIC

from dexpi_kg.drawing import read_drawing_file, render_svg

GOLDEN = Path(__file__).parent / "golden"
#: The DEXPI 2.0.1 reference P&ID (DEXPI XML), the 2.0 counterpart of C01V04.
REFERENCE_20 = PUBLIC.parent / "dexpi-2.0.1" / "reference_pid.xml"


@pytest.mark.parametrize(
    "path", [*(PUBLIC / name for name in GRAPHICS_FILES), REFERENCE_20], ids=lambda p: p.name
)
def test_svg_matches_the_golden_file(path: Path) -> None:
    svg = render_svg(read_drawing_file(path)).encode("utf-8")
    golden = GOLDEN / (path.stem + ".svg")
    if os.environ.get("UPDATE_GOLDEN") == "1":
        GOLDEN.mkdir(exist_ok=True)
        golden.write_bytes(svg)
    assert golden.exists(), f"missing golden file {golden.name}; run with UPDATE_GOLDEN=1"
    assert svg == golden.read_bytes()
