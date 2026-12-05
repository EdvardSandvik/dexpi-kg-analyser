"""The layer boundaries of the architecture, enforced by reading the imports.

Readers know only the model; the knowledge graph builder never imports readers; exporters read
a knowledge graph only through ``GraphView`` and the records it hands out.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "dexpi_kg"

#: What ``dexpi_kg.export`` may take from ``dexpi_kg.kg``: the read-only view and its records.
EXPORT_MAY_IMPORT_FROM_KG = {
    "GraphView",
    "NodeRecord",
    "EdgeRecord",
    "PropertyValue",
    "run_record_iri",
}
#: The only model module the exporters read: the finding objects of the findings report.
EXPORT_MAY_IMPORT_FROM_MODEL = {"dexpi_kg.model.findings"}


def imports_of(path: Path) -> list[tuple[str, str | None]]:
    """Every import in a file, anywhere in it, as ``(module, imported name or None)``."""
    found: list[tuple[str, str | None]] = []
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.extend((alias.name, None) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{path}: use absolute imports"
            found.extend((node.module or "", alias.name) for alias in node.names)
    return found


def files_of(package: str) -> list[Path]:
    return sorted((SRC / package).rglob("*.py"))


def is_within(module: str, package: str) -> bool:
    return module == package or module.startswith(package + ".")


def test_the_scan_finds_the_packages() -> None:
    for package in ("kg", "export", "readers"):
        assert len(files_of(package)) > 3, package


@pytest.mark.parametrize("path", files_of("kg"), ids=lambda p: p.relative_to(SRC).as_posix())
def test_the_knowledge_graph_builder_never_imports_readers(path: Path) -> None:
    for module, name in imports_of(path):
        assert not is_within(module, "dexpi_kg.readers"), (path.name, module)
        assert not (module == "dexpi_kg" and name == "readers"), path.name


@pytest.mark.parametrize("path", files_of("readers"), ids=lambda p: p.relative_to(SRC).as_posix())
def test_readers_never_import_the_knowledge_graph_or_the_exporters(path: Path) -> None:
    for module, name in imports_of(path):
        for forbidden in ("dexpi_kg.kg", "dexpi_kg.export"):
            assert not is_within(module, forbidden), (path.name, module)
        assert not (module == "dexpi_kg" and name in {"kg", "export"}), path.name
        assert module.split(".")[0] != "networkx", path.name


@pytest.mark.parametrize("path", files_of("export"), ids=lambda p: p.relative_to(SRC).as_posix())
def test_exporters_see_the_graph_only_through_the_view(path: Path) -> None:
    for module, name in imports_of(path):
        assert not is_within(module, "dexpi_kg.readers"), (path.name, module)
        assert module.split(".")[0] != "networkx", (path.name, module)
        if module == "dexpi_kg.kg":
            assert name in EXPORT_MAY_IMPORT_FROM_KG, (path.name, name)
        else:
            assert not is_within(module, "dexpi_kg.kg"), (path.name, module)
        if is_within(module, "dexpi_kg.model"):
            assert module in EXPORT_MAY_IMPORT_FROM_MODEL, (path.name, module)


def test_the_boundary_scan_detects_a_violation(tmp_path: Path) -> None:
    sample = tmp_path / "bad.py"
    sample.write_text("from dexpi_kg.readers import read_file\nimport networkx\n", encoding="utf-8")
    modules = {module for module, _ in imports_of(sample)}
    assert "dexpi_kg.readers" in modules
    assert "networkx" in modules
