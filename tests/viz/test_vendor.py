"""The vendored JavaScript: every file licensed and hashed (NFR-LIC-001, NFR-LIC-002)."""

from __future__ import annotations

import hashlib
import json
import re
from importlib import resources
from pathlib import Path

import pytest
from viz_helpers import ROOT

VENDOR = ROOT / "src" / "dexpi_kg" / "viz" / "vendor"
LOCK = ROOT / "scripts" / "viz_vendor.lock.json"
LICENSES = (ROOT / "docs" / "licenses.md").read_text(encoding="utf-8")
ROW = re.compile(
    r"^\| `(?P<path>src/dexpi_kg/viz/vendor/[^`]+)` \|.*`(?P<sha>[0-9a-f]{64})` \|$", re.M
)


def vendored_files() -> list[Path]:
    return sorted(p for p in VENDOR.iterdir() if p.is_file() and p.name != "versions.json")


def test_the_vendor_folder_is_not_empty() -> None:
    names = {p.name for p in vendored_files()}
    assert {
        "cytoscape.min.js",
        "cytoscape-dagre.min.js",
        "cytoscape-fcose.js",
        "cose-base.js",
        "layout-base.js",
    } <= names
    assert {n for n in names if n.endswith("LICENSE")} == {
        "cytoscape.LICENSE",
        "cytoscape-dagre.LICENSE",
        "dagre.LICENSE",
        "cytoscape-fcose.LICENSE",
        "cose-base.LICENSE",
        "layout-base.LICENSE",
    }


@pytest.mark.parametrize("path", vendored_files(), ids=lambda p: p.name)
def test_every_vendored_file_has_a_licence_row_with_a_matching_hash(path: Path) -> None:
    rows = {m["path"]: m["sha"] for m in ROW.finditer(LICENSES)}
    relative = path.relative_to(ROOT).as_posix()
    assert relative in rows, f"{relative} has no row in docs/licenses.md (Vendored assets)"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == rows[relative]


def test_every_licence_row_names_an_existing_file() -> None:
    for match in ROW.finditer(LICENSES):
        assert (ROOT / match["path"]).is_file(), match["path"]


def test_the_lock_file_agrees_with_the_files_and_the_licence_table() -> None:
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    locked: dict[str, str] = {}
    for package in lock["packages"]:
        assert package["licence"] == "MIT"
        assert package["integrity"].startswith("sha512-")
        assert package["tarball"].startswith("https://registry.npmjs.org/")
        for entry in package["files"]:
            locked[entry["target"]] = entry["sha256"]
    assert sorted(locked) == [p.name for p in vendored_files()]
    for path in vendored_files():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == locked[path.name]
    for package in lock["packages"]:
        assert f"| {package['name']} | {package['version']} |" in LICENSES


def test_each_licence_text_is_the_mit_licence() -> None:
    for path in vendored_files():
        if path.name.endswith("LICENSE"):
            text = path.read_text(encoding="utf-8")
            assert "Permission is hereby granted, free of charge" in text
            assert "Copyright" in text


def test_the_vendored_files_are_small() -> None:
    assert sum(p.stat().st_size for p in vendored_files()) < 1_000_000


def test_the_assets_load_through_the_package_resources() -> None:
    base = resources.files("dexpi_kg.viz")
    for name in (
        "vendor/cytoscape.min.js",
        "vendor/cytoscape-dagre.min.js",
        "vendor/cytoscape-fcose.js",
        "vendor/cose-base.js",
        "vendor/layout-base.js",
        "templates/viewer.html",
        "templates/viewer.css",
        "templates/viewer.js",
    ):
        assert (base / name).read_text(encoding="utf-8")


def test_the_decision_record_was_amended_for_the_dagre_build() -> None:
    record = (ROOT / "docs" / "adr" / "0010-visualisation-library.md").read_text(encoding="utf-8")
    assert "Amendment 1" in record
    assert "built-in copy" in record


def test_the_decision_record_was_amended_for_the_force_directed_view() -> None:
    record = (ROOT / "docs" / "adr" / "0010-visualisation-library.md").read_text(encoding="utf-8")
    assert "Amendment 3" in record
    for name in ("cytoscape-fcose", "cose-base", "layout-base"):
        assert name in record


def test_the_versions_file_agrees_with_the_lock_file_and_the_licence_table() -> None:
    """The page reads the versions from one place, and that place is right."""
    from dexpi_kg.viz.render import vendored_versions

    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    assert vendored_versions() == {p["name"]: p["version"] for p in lock["packages"]}
    for name, version in vendored_versions().items():
        assert f"| {name} | {version} |" in LICENSES
