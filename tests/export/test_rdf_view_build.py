"""Building the RDF view pauses the cyclic garbage collector and restores it."""

from __future__ import annotations

import gc
from pathlib import Path

import pytest

from dexpi_kg.api import analyse
from dexpi_kg.export import turtle
from dexpi_kg.export.options import ExportOptions

COMPLETE_PLANT = (
    Path(__file__).resolve().parents[1]
    / "fixtures"
    / "synthetic"
    / "dexpi-1.4"
    / "complete-plant.xml"
)


def _graph_and_options() -> tuple[object, ExportOptions]:
    result = analyse(COMPLETE_PLANT, environ={}, with_rules=False)
    graph = result.graphs[0][1]
    return graph, ExportOptions(base_iri=graph.schema.info.base_namespace)


@pytest.mark.parametrize("enabled", [True, False])
def test_the_collector_state_is_restored_after_the_build(enabled: bool) -> None:
    graph, options = _graph_and_options()
    seen: list[bool] = []
    original = turtle._subject_groups

    def spy(*args: object) -> object:
        seen.append(gc.isenabled())
        return original(*args)  # type: ignore[arg-type]

    before = gc.isenabled()
    (gc.enable if enabled else gc.disable)()
    try:
        turtle._subject_groups = spy  # type: ignore[assignment]
        turtle.subject_groups(graph.view(), graph.schema, options)  # type: ignore[attr-defined]
    finally:
        turtle._subject_groups = original  # type: ignore[assignment]
        state = gc.isenabled()
        (gc.enable if before else gc.disable)()
    assert seen == [False]  # paused while building
    assert state is enabled  # and put back as it was


def test_the_collector_is_restored_after_an_error() -> None:
    graph, options = _graph_and_options()
    original = turtle._subject_groups

    def failing(*args: object) -> object:
        raise RuntimeError("boom")

    gc.enable()
    try:
        turtle._subject_groups = failing  # type: ignore[assignment]
        with pytest.raises(RuntimeError):
            turtle.subject_groups(graph.view(), graph.schema, options)  # type: ignore[attr-defined]
    finally:
        turtle._subject_groups = original  # type: ignore[assignment]
    assert gc.isenabled()
