"""The rule documentation generator and the drift check (requirement FR-RUL-005)."""

from __future__ import annotations

import filecmp
import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest
import yaml

from dexpi_kg.rules.categories import category_label

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "gen_rule_docs.py"
COMMITTED = ROOT / "docs" / "rules"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("gen_rule_docs", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["gen_rule_docs"] = module
    spec.loader.exec_module(module)
    return module


gen = _load()


def test_committed_pages_equal_a_fresh_generation(tmp_path: Path) -> None:
    """Fails on any difference: regenerate with `python scripts/gen_rule_docs.py`."""
    assert gen.main(["--output", str(tmp_path)]) == 0
    fresh = sorted(p.name for p in tmp_path.glob("*"))
    committed = sorted(p.name for p in COMMITTED.glob("*"))
    assert committed == fresh
    mismatch, errors = filecmp.cmpfiles(tmp_path, COMMITTED, fresh, shallow=False)[1:]
    assert mismatch == []
    assert errors == []


def test_check_mode_reports_drift(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert gen.main(["--check"]) == 0
    gen.main(["--output", str(tmp_path)])
    (tmp_path / "index.md").write_text("changed\n", encoding="utf-8")
    (tmp_path / "extra.md").write_text("extra\n", encoding="utf-8")
    (tmp_path / "category-a-dexpi-conf.md").unlink()
    assert gen.main(["--output", str(tmp_path), "--check"]) == 1
    error = capsys.readouterr().err
    assert "differs: index.md" in error
    assert "unexpected: extra.md" in error
    assert "missing: category-a-dexpi-conf.md" in error


def test_writing_removes_stale_pages_and_is_repeatable(tmp_path: Path) -> None:
    (tmp_path / "stale.md").write_text("old\n", encoding="utf-8")
    gen.main(["--output", str(tmp_path)])
    first = {p.name: p.read_bytes() for p in tmp_path.glob("*")}
    gen.main(["--output", str(tmp_path)])
    assert {p.name: p.read_bytes() for p in tmp_path.glob("*")} == first
    assert "stale.md" not in first


def test_the_pages_cover_every_rule_in_sorted_order_without_assuming_letters() -> None:
    catalogue = yaml.safe_load((ROOT / "rules" / "catalogue.yaml").read_text(encoding="utf-8"))
    pages = gen.render_all(
        catalogue,
        gen.read_sources(ROOT / "docs" / "sources.md"),
        gen.read_deviations(ROOT / "docs" / "requirements.md"),
    )
    assert sorted(pages) == [
        "category-a-dexpi-conf.md",
        "category-c-kg-struct.md",
        "category-d-name-id.md",
        "category-e-meta-fair.md",
        "index.md",
    ]
    rule_ids = [r["id"] for r in catalogue["rules"] if r.get("status") != "withdrawn"]
    withdrawn = [r["id"] for r in catalogue["rules"] if r.get("status") == "withdrawn"]
    assert len(rule_ids) == len(set(rule_ids))
    assert "## Withdrawn rules" in pages["index.md"]
    assert all(f"| {rule_id} |" in pages["index.md"] for rule_id in withdrawn)
    assert all(f"## {rule_id}:" not in "".join(pages.values()) for rule_id in withdrawn)
    for rule_id in rule_ids:
        assert f"## {rule_id}:" in "".join(pages.values())
    page = pages["category-a-dexpi-conf.md"]
    positions = [
        page.index(f"## {r}:") for r in sorted(r for r in rule_ids if r.startswith("DEXPI"))
    ]
    assert positions == sorted(positions)
    assert all(f"[{rule_id}](" in pages["index.md"] for rule_id in rule_ids)


def test_every_source_key_of_the_catalogue_resolves_in_the_pages() -> None:
    text = "".join(p.read_text(encoding="utf-8") for p in COMMITTED.glob("category-*.md"))
    assert "not in docs/sources.md" not in text


def test_source_rows_and_deviations_are_parsed(tmp_path: Path) -> None:
    sources = tmp_path / "sources.md"
    sources.write_text(
        "| Key | Reference | URL | Accessed | Status | Used by |\n|---|---|---|---|---|---|\n"
        "| abc-1 | A. Author, *Title* | https://x.example | 2026-10-07 | verified | here |\n"
        "| not a row | x |\n",
        encoding="utf-8",
    )
    rows = gen.read_sources(sources)
    assert rows == {
        "abc-1": {
            "reference": "A. Author, *Title*",
            "url": "https://x.example",
            "status": "verified",
        }
    }
    section = "\n".join(gen.render_sources_section({"abc-1", "missing-1"}, rows))
    assert "| `abc-1` | A. Author, *Title* |" in section
    assert "| `missing-1` | not in docs/sources.md" in section
    assert gen.cell("a | b\nc") == "a \\| b c"


def test_category_letters_need_not_be_consecutive() -> None:
    catalogue = yaml.safe_load((ROOT / "rules" / "catalogue.yaml").read_text(encoding="utf-8"))
    catalogue["id_scheme"] = {**catalogue["id_scheme"], "F": "META-FAIR"}
    catalogue["category_names"] = {**catalogue["category_names"], "F": "metadata and FAIR"}
    for rule in catalogue["rules"]:
        if rule["category"] == "E":
            rule["category"] = "F"
    pages = gen.render_all(catalogue, {}, {})
    assert "category-f-meta-fair.md" in pages
    assert "category-e-meta-fair.md" not in pages


def test_category_names_come_from_the_catalogue() -> None:
    """The index shows each category with its name from ``category_names``."""
    catalogue = yaml.safe_load((ROOT / "rules" / "catalogue.yaml").read_text(encoding="utf-8"))
    index = gen.render_all(catalogue, {}, {})["index.md"]
    for key in ("A", "C", "D", "E"):
        assert category_label(key, catalogue) in index
    for key in ("parse", "internal"):
        assert f"`{key}` ({catalogue['category_names'][key]})" in index
    assert "A: DEXPI conformance (DEXPI-CONF)" in index
    renamed = {**catalogue, "category_names": {**catalogue["category_names"], "A": "renamed"}}
    pages = gen.render_all(renamed, {}, {})
    assert "A: renamed (DEXPI-CONF)" in pages["index.md"]
    assert pages["category-a-dexpi-conf.md"].startswith("# Category A: renamed (DEXPI-CONF)\n")
