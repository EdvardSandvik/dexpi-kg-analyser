"""The wheel must carry the data files, and they must load through importlib.resources."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = [
    "dexpi_kg/spec/dexpi_1_3.yaml",
    "dexpi_kg/spec/dexpi_1_4.yaml",
    "dexpi_kg/schema/kg_schema.yaml",
    "dexpi_kg/rules/catalogue.yaml",
    "dexpi_kg/rules/catalogue.schema.json",
    "dexpi_kg/rules/causes.yaml",
    "dexpi_kg/rules/causes.schema.json",
]
LOAD_SNIPPET = """
import importlib.resources as r, json, yaml
base = r.files("dexpi_kg")
for name in ("spec/dexpi_1_3.yaml", "spec/dexpi_1_4.yaml", "schema/kg_schema.yaml",
             "rules/catalogue.yaml", "rules/causes.yaml"):
    assert isinstance(yaml.safe_load((base / name).read_text(encoding="utf-8")), dict), name
assert isinstance(json.loads((base / "rules/catalogue.schema.json").read_text("utf-8")), dict)
print("loaded")
"""


def test_build_configuration_includes_catalogue_files() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    include = config["tool"]["hatch"]["build"]["targets"]["wheel"]["force-include"]
    assert include["rules/catalogue.yaml"] == "dexpi_kg/rules/catalogue.yaml"
    assert include["rules/catalogue.schema.json"] == "dexpi_kg/rules/catalogue.schema.json"
    assert include["rules/causes.yaml"] == "dexpi_kg/rules/causes.yaml"
    assert include["rules/causes.schema.json"] == "dexpi_kg/rules/causes.schema.json"


def test_description_names_the_checked_areas_and_excludes_topology() -> None:
    config = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    description = config["project"]["description"]
    assert "does not check topology" in description


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv is needed to build the wheel")
def test_built_wheel_contains_and_loads_data_files(tmp_path: Path) -> None:
    build = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path), str(ROOT)],
        capture_output=True,
        text=True,
        check=False,
    )
    if build.returncode != 0:  # e.g. no network to fetch the build backend
        pytest.skip(f"wheel build unavailable: {build.stderr[-200:]}")
    wheel = next(tmp_path.glob("*.whl"))
    unpacked = tmp_path / "unpacked"
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        archive.extractall(unpacked)
    for expected in EXPECTED:
        assert expected in names
    run = subprocess.run(
        [sys.executable, "-c", LOAD_SNIPPET],
        capture_output=True,
        text=True,
        check=False,
        cwd=tmp_path,
        env={"PYTHONPATH": str(unpacked), "PATH": ""},
    )
    assert run.returncode == 0, run.stderr
    assert "loaded" in run.stdout
