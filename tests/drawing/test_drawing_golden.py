"""Golden SVGs of the three public graphics files (record 0012 decision 12).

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


@pytest.mark.parametrize("name", GRAPHICS_FILES)
def test_svg_matches_the_golden_file(name: str) -> None:
    svg = render_svg(read_drawing_file(PUBLIC / name)).encode("utf-8")
    golden = GOLDEN / (Path(name).stem + ".svg")
    if os.environ.get("UPDATE_GOLDEN") == "1":
        GOLDEN.mkdir(exist_ok=True)
        golden.write_bytes(svg)
    assert golden.exists(), f"missing golden file {golden.name}; run with UPDATE_GOLDEN=1"
    assert svg == golden.read_bytes()
