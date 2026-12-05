"""The library interface: ``analyse`` in memory and ``write_outputs`` (FR-API-001 to FR-API-003)."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest

import dexpi_kg.api as api
from dexpi_kg.api import analyse, collect_input_files, write_outputs
from dexpi_kg.config import Configuration, ConfigurationError, OutputConfig
from dexpi_kg.export.options import ExportOptions
from dexpi_kg.readers.proteus.core import ProteusMapper

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tests" / "fixtures"
COMPLETE_PLANT = FIXTURES / "synthetic" / "dexpi-1.4" / "complete-plant.xml"


def test_public_names() -> None:
    assert sorted(api.__all__) == [
        "AnalysisResult",
        "FileAnalysis",
        "analyse",
        "collect_input_files",
        "write_outputs",
    ]


def test_analyse_is_in_memory_and_gives_model_graph_and_findings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    before = sorted(tmp_path.rglob("*"))
    result = analyse(COMPLETE_PLANT, environ={})
    assert sorted(tmp_path.rglob("*")) == before  # nothing written
    (analysis,) = result.files
    assert analysis.model is not None
    assert analysis.graph is not None
    assert analysis.graph.number_of_nodes() > 0
    assert result.combined_graph is None
    assert result.graphs == (("complete-plant.xml", analysis.graph),)
    assert result.build_timestamp is not None
    assert result.report["files"][0]["dexpiVersion"] == "1.4"
    assert result.exit_code() == 0


def test_directory_input_is_sorted_and_recursive(tmp_path: Path) -> None:
    for name in ("b/z.xml", "a/y.xml", "a.xml", "c/ignored.txt"):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(COMPLETE_PLANT, target) if name.endswith(".xml") else target.write_text("x")
    root, files = collect_input_files(tmp_path)
    assert root == tmp_path.resolve()
    assert [p.relative_to(root).as_posix() for p in files] == ["a.xml", "a/y.xml", "b/z.xml"]
    result = analyse(tmp_path, environ={})
    assert [f.path for f in result.files] == ["a.xml", "a/y.xml", "b/z.xml"]
    keys = {f.read.document.document_key for f in result.files if f.read.document}
    assert keys == {"a.xml", "a/y.xml", "b/z.xml"}


def test_directory_input_takes_xml_in_any_letter_case(tmp_path: Path) -> None:
    """Review 073, M2 point 3: `.XML` and `.Xml` are analysed, in the same sorted order."""
    for name in ("b/UPPER.XML", "a/Mixed.Xml", "a.xml", "c/not-xml.xmlx", "d/xml"):
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(COMPLETE_PLANT, target)
    (tmp_path / "e.XML").mkdir()  # a folder with the extension is not an input file
    root, files = collect_input_files(tmp_path)
    expected = ["a.xml", "a/Mixed.Xml", "b/UPPER.XML"]
    assert [p.relative_to(root).as_posix() for p in files] == expected
    result = analyse(tmp_path, environ={})
    assert [f.path for f in result.files] == expected
    assert all(f.graph is not None for f in result.files)


def test_missing_input_path_raises_file_not_found(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        analyse(tmp_path / "absent.xml")


def test_malformed_epoch_is_a_configuration_error() -> None:
    with pytest.raises(ConfigurationError, match="SOURCE_DATE_EPOCH"):
        analyse(COMPLETE_PLANT, environ={"SOURCE_DATE_EPOCH": "yesterday"})
    # Ignored when timestamps are off.
    off = Configuration(output=OutputConfig(timestamp=False))
    assert (
        analyse(COMPLETE_PLANT, off, environ={"SOURCE_DATE_EPOCH": "yesterday"}).build_timestamp
        is None
    )


def test_combined_graph_is_the_union_of_the_file_graphs() -> None:
    config = Configuration(output=OutputConfig(combined=True))
    result = analyse(FIXTURES / "synthetic" / "dexpi-1.4", config, environ={})
    graphs = [f.graph for f in result.files if f.graph is not None]
    assert result.combined_graph is not None
    assert result.combined_graph.number_of_nodes() == sum(g.number_of_nodes() for g in graphs)
    assert result.graphs == (("combined", result.combined_graph),)


def test_a_failing_combine_becomes_an_internal_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(_graphs: object) -> object:
        raise ValueError("clash")

    monkeypatch.setattr(api, "combine", explode)
    config = Configuration(output=OutputConfig(combined=True))
    result = analyse(COMPLETE_PLANT, config, environ={})
    (finding,) = (f for f in result.findings if f.rule_id == "internal-error")
    assert finding.location.file == "run:"
    assert result.exit_code() == 3
    assert result.combined_graph is None


def test_a_failing_read_stage_becomes_an_internal_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def explode(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("boom")

    monkeypatch.setattr(api, "read_file", explode)
    result = analyse(COMPLETE_PLANT, environ={})
    (finding,) = (f for f in result.findings if f.rule_id == "internal-error")
    assert finding.evidence["stage"] == "read"
    assert result.files[0].record.reader_status == "failed"
    assert result.files[0].graph is None


def test_a_defect_inside_the_reader_is_an_internal_error_with_exit_code_3(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The exception is raised inside the real reader, not in ``read_file``."""

    def explode(*_args: object, **_kwargs: object) -> object:
        raise KeyError("boom")

    monkeypatch.setattr(ProteusMapper, "run", explode)
    result = analyse(COMPLETE_PLANT, environ={})
    (finding,) = (f for f in result.findings if f.rule_id == "internal-error")
    assert finding.rule_id == "internal-error"
    assert finding.category == "internal"
    assert finding.evidence == {"stage": "read", "exception": "KeyError"}
    assert finding.location.file == "complete-plant.xml"
    assert "boom" not in finding.message
    assert result.files[0].record.reader_status == "failed"
    assert result.exit_code() == 3


def test_an_internal_error_outranks_findings_at_or_above_fail_on(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Decision Q5: when both apply, the exit code is 3, not 1."""
    config = Configuration(output=OutputConfig(fail_on="minor"))
    broken_input = FIXTURES / "broken" / "empty.xml"
    alone = analyse(broken_input, config, environ={})
    # the file has no graph, so the run-scoped rules say they were skipped (layer-skipped at run:)
    assert [f.rule_id for f in alone.findings] == ["parse", "layer-skipped"]
    assert alone.exit_code() == 1  # a finding at the threshold alone gives 1

    def explode(*_args: object, **_kwargs: object) -> object:
        raise KeyError("boom")

    monkeypatch.setattr(api, "build_from_read_result", explode)
    both = analyse(FIXTURES / "broken", config, environ={})
    assert {f.rule_id for f in both.findings} >= {"internal-error", "parse"}
    assert both.exit_code() == 3


def test_write_outputs_can_skip_reports_or_graphs(tmp_path: Path) -> None:
    result = analyse(COMPLETE_PLANT, Configuration(output=OutputConfig(timestamp=False)))
    only_reports = write_outputs(result, tmp_path / "reports", graphs=False)
    assert sorted(p.name for p in only_reports) == ["findings.json", "report.html"]
    only_graphs = write_outputs(result, tmp_path / "graphs", reports=False)
    assert "findings.json" not in {p.name for p in only_graphs}
    assert "kg.ttl" in {p.name for p in only_graphs}


def test_files_without_a_graph_write_only_reports(tmp_path: Path) -> None:
    result = analyse(FIXTURES / "broken" / "empty.xml", environ={})
    written = write_outputs(result, tmp_path)
    assert sorted(p.name for p in written) == ["findings.json", "report.html"]
    assert result.files[0].record.sha256 is not None
    assert result.files[0].record.file_format == "unknown"


def test_write_outputs_releases_the_prepared_graphs_and_the_rdf_views(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No export cache outlives ``write_outputs``."""
    import gc
    import weakref

    from dexpi_kg.export import graphml, neo4j

    prepared_refs: list[weakref.ref[object]] = []
    for module in (graphml, neo4j):
        original = module.prepare_graph

        def recording(*args: Any, _original: Any = original) -> Any:
            prepared = _original(*args)
            prepared_refs.append(weakref.ref(prepared))
            return prepared

        monkeypatch.setattr(module, "prepare_graph", recording)

    result = analyse(COMPLETE_PLANT, Configuration(output=OutputConfig(timestamp=False)))
    assert result.rdf_views.builds == 1
    write_outputs(result, tmp_path)
    gc.collect()
    assert len(prepared_refs) == 2
    assert all(ref() is None for ref in prepared_refs)  # the exporters shared one, then dropped it
    assert result.rdf_views.peek(result.graphs[0][1], _options_of(result)) is None
    # the result stays usable: a second export builds the views again
    write_outputs(result, tmp_path / "again", reports=False)
    assert (tmp_path / "again" / "kg.ttl").read_bytes() == (tmp_path / "kg.ttl").read_bytes()


def _options_of(result: api.AnalysisResult) -> ExportOptions:
    return ExportOptions(
        base_iri=result.graphs[0][1].schema.info.base_namespace,
        data_license=result.configuration.export.data_license,
        include_timestamp=result.build_timestamp is not None,
    )


def test_prepare_graph_keeps_nothing_outside_a_scope() -> None:
    import gc
    import weakref

    from dexpi_kg.export.common import prepare_graph, prepared_scope

    result = analyse(COMPLETE_PLANT, Configuration(output=OutputConfig(timestamp=False)))
    graph = result.graphs[0][1]
    view = graph.view()
    alone = prepare_graph(view, graph.schema, None)
    assert prepare_graph(view, graph.schema, None) is not alone  # nothing is shared outside a scope
    with prepared_scope():
        first = prepare_graph(view, graph.schema, None)
        assert prepare_graph(view, graph.schema, None) is first
        reference = weakref.ref(first)
        del first
        assert reference() is not None  # the scope keeps it
    gc.collect()
    assert reference() is None  # and releases it at the end
