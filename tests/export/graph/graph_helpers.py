"""Shared helpers of the knowledge graph exporter tests (a plain module, imported by name)."""

from __future__ import annotations

import functools
from dataclasses import replace
from pathlib import Path

from dexpi_kg.export import GRAPH_EXPORTERS, ExportOptions
from dexpi_kg.kg import GraphView, build_graph
from dexpi_kg.model import BuildInfo
from dexpi_kg.readers import default_context, read_file
from dexpi_kg.schema import Schema, load_schema

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "tests" / "fixtures"
GOLDEN = Path(__file__).parent / "golden"
COMPLETE_13 = FIXTURES / "synthetic" / "dexpi-1.3" / "complete-plant.xml"
COMPLETE_14 = FIXTURES / "synthetic" / "dexpi-1.4" / "complete-plant.xml"
PUBLIC_A = FIXTURES / "public" / "dexpi-1.3" / "P03V01-VER.EX01.xml"
PUBLIC_B = FIXTURES / "public" / "dexpi-1.3" / "E04V01-VER.EX01.xml"
LARGEST_PUBLIC = FIXTURES / "public" / "dexpi-1.3" / "C01V04-VER.EX01.xml"
GOLDEN_CASES = {
    "complete-plant-1.3": COMPLETE_13,
    "complete-plant-1.4": COMPLETE_14,
    "public-P03V01": PUBLIC_A,
    "public-E04V01": PUBLIC_B,
}
STAMP = "2026-10-08T12:00:00Z"
SCHEMA: Schema = load_schema()


def build_info(timestamp: str | None) -> BuildInfo:
    return BuildInfo(
        analyser_version="0.0.0-test",
        schema_version=SCHEMA.version,
        config_hash="",
        build_timestamp=timestamp,
    )


@functools.cache
def view_of(path: Path, timestamp: str | None = None) -> GraphView:
    result = read_file(path, default_context(path, FIXTURES))
    assert result.model is not None, path
    return build_graph(result.model, build_info(timestamp)).graph.view()


def options(*, timestamp: bool = False, data_license: str | None = None) -> ExportOptions:
    return ExportOptions(include_timestamp=timestamp, data_license=data_license)


def export_all(view: GraphView, out_dir: Path, opts: ExportOptions) -> dict[str, list[Path]]:
    return {name: write(view, SCHEMA, out_dir, opts) for name, write in GRAPH_EXPORTERS}


def with_display_name(view: GraphView, text: str) -> GraphView:
    """A copy of ``view`` in which the first node has another display name."""
    first = view.nodes[0]
    props = tuple((k, text if k == "displayName" else v) for k, v in first.properties)
    return replace(view, nodes=(replace(first, properties=props), *view.nodes[1:]))
