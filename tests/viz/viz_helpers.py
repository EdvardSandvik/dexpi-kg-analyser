"""Shared helpers of the visualisation tests (a plain module, imported by name)."""

from __future__ import annotations

import functools
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

from dexpi_kg.kg import GraphView, build_graph
from dexpi_kg.model import BuildInfo
from dexpi_kg.readers import default_context, read_file
from dexpi_kg.schema import Schema, load_schema

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
GOLDEN = Path(__file__).parent / "golden"
COMPLETE_13 = FIXTURES / "synthetic" / "dexpi-1.3" / "complete-plant.xml"
COMPLETE_14 = FIXTURES / "synthetic" / "dexpi-1.4" / "complete-plant.xml"
PUBLIC_DIRECTORY = FIXTURES / "public" / "dexpi-1.3"
PUBLIC_FILES = sorted(PUBLIC_DIRECTORY.glob("*.xml"))
SCHEMA: Schema = load_schema()
STAMP = "2026-10-08T12:00:00Z"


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


def make_finding(
    finding_id: str,
    *,
    iri: str | None = None,
    severity: str = "minor",
    kind: str | None = "standard",
    rule_id: str = "RULE-001",
    file: str = "plant.xml",
) -> dict[str, Any]:
    """A finding in the shape of ``findings.json`` (only the fields the viewer reads)."""
    location: dict[str, Any] = {"file": file}
    if iri is not None:
        location["iri"] = iri
    finding: dict[str, Any] = {
        "findingId": finding_id,
        "ruleId": rule_id,
        "category": "A",
        "severity": severity,
        "title": f"title {finding_id}",
        "message": f"message {finding_id}",
        "location": location,
    }
    if kind is not None:
        finding["kind"] = kind
    return finding


def make_report(findings: Sequence[dict[str, Any]]) -> dict[str, Any]:
    return {"findings": list(findings)}


def styles_sample() -> tuple[GraphView, list[dict[str, Any]]]:
    """A small plant that shows every style of the page once.

    The synthetic complete plant, with one edge marked as inferred (dashed line), and findings of
    every severity on nodes: a critical one, an important one, a minor one, a minor heuristic one,
    and a node with both a critical and an important finding (the worst wins).
    """
    view = view_of(COMPLETE_14)
    edges = list(view.edges)
    edges[0] = replace(
        edges[0],
        properties=tuple(
            sorted(
                [(k, v) for k, v in edges[0].properties if k != "origin"] + [("origin", "inferred")]
            )
        ),
    )
    first_of_class = {n.label: n for n in sorted(view.nodes, key=lambda n: n.iri)}
    nodes = [first_of_class[label] for label in sorted(first_of_class)][:5]
    findings = [
        make_finding("F-1", iri=nodes[0].iri, severity="critical"),
        make_finding("F-2", iri=nodes[1].iri, severity="important"),
        make_finding("F-3", iri=nodes[2].iri, severity="minor"),
        make_finding("F-4", iri=nodes[3].iri, severity="minor", kind="heuristic"),
        make_finding("F-5", iri=nodes[4].iri, severity="critical"),
        make_finding("F-6", iri=nodes[4].iri, severity="important"),
    ]
    return replace(view, edges=tuple(edges)), findings
