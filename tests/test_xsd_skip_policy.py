"""A test that needs the Proteus XML schema cache fails, not skips, when it is missing (m4)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

TESTS = Path(__file__).resolve().parent
SAMPLE = """
import pytest

def test_needs_the_schemas():
    pytest.skip("Proteus schemas not in .cache; run `make xsd`")

def test_other_skips_stay_skips():
    pytest.skip("symbolic links are not available")
"""


def _run(tmp_path: Path, allow: str | None) -> subprocess.CompletedProcess[str]:
    (tmp_path / "conftest.py").write_text((TESTS / "conftest.py").read_text(encoding="utf-8"))
    (tmp_path / "test_sample.py").write_text(SAMPLE)
    env = {k: v for k, v in os.environ.items() if k != "ALLOW_MISSING_XSD"}
    if allow is not None:
        env["ALLOW_MISSING_XSD"] = allow
    return subprocess.run(
        [sys.executable, "-m", "pytest", "-o", "addopts=", "-p", "no:cacheprovider", "-rs", "-q"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def test_a_skip_for_the_missing_schema_cache_fails_by_default(tmp_path: Path) -> None:
    done = _run(tmp_path, None)
    assert done.returncode == 1
    assert "1 failed, 1 skipped" in done.stdout
    assert "ALLOW_MISSING_XSD=1" in done.stdout


@pytest.mark.parametrize("value", ["1", "yes"])
def test_the_opt_out_keeps_the_skip_visible(tmp_path: Path, value: str) -> None:
    done = _run(tmp_path, value)
    assert done.returncode == 0
    assert "2 skipped" in done.stdout
    assert "run `make xsd`" in done.stdout  # -rs lists the reason
