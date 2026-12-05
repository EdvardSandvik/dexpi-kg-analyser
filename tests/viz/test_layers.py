"""The visualisation reads the graph only through the view, as the exporters do."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src" / "dexpi_kg" / "viz"
ALLOWED_FROM_KG = {"GraphView", "NodeRecord", "EdgeRecord", "PropertyValue"}


@pytest.mark.parametrize("path", sorted(SRC.glob("*.py")), ids=lambda p: p.name)
def test_viz_modules_use_only_the_view_and_no_network_library(path: Path) -> None:
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            assert not module.startswith("dexpi_kg.readers"), module
            assert not module.startswith("dexpi_kg.model"), module
            if module == "dexpi_kg.kg":
                assert {a.name for a in node.names} <= ALLOWED_FROM_KG
        names = (
            [a.name for a in node.names] if isinstance(node, ast.Import | ast.ImportFrom) else []
        )
        for name in [*names, getattr(node, "module", "") or ""]:
            assert name.split(".")[0] not in {"networkx", "urllib", "socket", "http", "requests"}
