"""The committed ``docs/kg-schema.md`` equals the generated text (FR-KG-007)."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from dexpi_kg.schema import load_schema
from dexpi_kg.schema.docgen import is_current, main, render_markdown

ROOT = Path(__file__).resolve().parents[2]
COMMITTED = ROOT / "docs" / "kg-schema.md"


def test_committed_documentation_is_current() -> None:
    """The continuous-integration diff check: regenerate with python -m dexpi_kg.schema.docgen."""
    assert COMMITTED.read_text(encoding="utf-8") == render_markdown(load_schema())


def test_a_schema_change_makes_the_documentation_stale() -> None:
    schema = load_schema()
    changed = replace(schema, info=replace(schema.info, version="9.9.9"))
    assert is_current(COMMITTED, schema)
    assert not is_current(COMMITTED, changed)


def test_rendering_is_deterministic_and_complete() -> None:
    schema = load_schema()
    text = render_markdown(schema)
    assert text == render_markdown(schema)
    for cls in schema.classes:
        assert f"### {cls.label} (`{cls.name}`)" in text
    for rel in schema.relationships:
        assert f"### {rel.label} (`{rel.name}`)" in text
    for prop in schema.properties:
        assert f"### {prop.label} (`{prop.name}`)" in text
    assert text.endswith("\n")
    assert not text.endswith("\n\n")
    assert "| `dexpiClass` | DEXPI class | string | no | inherited from ConceptualObject |" in text


def test_main_writes_and_checks(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    output = tmp_path / "kg-schema.md"
    assert main(["--check", "--output", str(output)]) == 1
    assert "stale" in capsys.readouterr().err
    assert main(["--output", str(output)]) == 0
    assert main(["--check", "--output", str(output)]) == 0
    output.write_text(output.read_text(encoding="utf-8") + "edit\n", encoding="utf-8")
    assert main(["--check", "--output", str(output)]) == 1


def test_element_names_are_escaped() -> None:
    """Element names such as <ShapeCatalogue> would vanish as HTML tags in rendered Markdown."""
    text = render_markdown(load_schema())
    assert "&lt;ShapeCatalogue>" in text
    assert "<ShapeCatalogue>" not in text
    assert "## Change list" in text
    assert "### 0.2.0 (2026-10-08, brief 035)" in text
