"""Exporters: the knowledge graph in Turtle, GraphML and Neo4j import format (decision record 0009).

Every graph exporter module exposes ``write(view, schema, out_dir, options) -> list[Path]``.
:data:`GRAPH_EXPORTERS` lists them by name in a fixed order, so that a command-line option can
select them and adding one does not change the others.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from dexpi_kg.export import graphml, neo4j, turtle
from dexpi_kg.export.options import ExportOptions, KgSchema
from dexpi_kg.export.safe_write import (
    OutputDirectoryError,
    UnsafePathError,
    check_output_directory,
    check_output_path,
    prepare_output_directory,
    safe_write_text,
)

GRAPH_EXPORTERS: tuple[tuple[str, Callable[..., list[Path]]], ...] = (
    ("turtle", turtle.write),
    ("graphml", graphml.write),
    ("neo4j", neo4j.write),
)

__all__: list[Any] = [
    "GRAPH_EXPORTERS",
    "ExportOptions",
    "KgSchema",
    "OutputDirectoryError",
    "UnsafePathError",
    "check_output_directory",
    "check_output_path",
    "prepare_output_directory",
    "safe_write_text",
]
