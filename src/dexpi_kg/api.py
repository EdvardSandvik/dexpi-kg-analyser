"""The library interface: ``analyse`` runs the pipeline in memory, ``write_outputs`` writes it.

The run goes: read, build, report. Each file is independent, and nothing is written by
:func:`analyse` (requirement FR-API-003). Findings come from the readers, the builder and this
orchestration (the reserved identifiers), and from the rule engine (decision record 0011), which
runs on the per-file results after the read and build stages.

Example::

    from pathlib import Path
    from dexpi_kg.api import analyse

    result = analyse(Path("plant.xml"))
    print(result.report["summary"]["total"], result.exit_code())
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from dexpi_kg import __version__
from dexpi_kg.causes import CauseContext, KnownCauses, assign_causes, load_known_causes
from dexpi_kg.causes.supply import Side
from dexpi_kg.config import (
    Configuration,
    ConfigurationError,
    catalogue_version,
    configuration_hash,
    effective_configuration,
)
from dexpi_kg.config.model import SEVERITY_ORDER
from dexpi_kg.drawing import (
    DRAWING_FILE,
    DRAWN_FORMATS,
    VIEW_FILE,
    DrawingModel,
    PageOptions,
    ViewOptions,
    drawing_not_read,
    read_drawing,
    read_drawing_file,
    write_drawing_page,
    write_view_page,
)
from dexpi_kg.drawing.details import Describer
from dexpi_kg.export import GRAPH_EXPORTERS
from dexpi_kg.export.common import prepared_scope
from dexpi_kg.export.findings import FileRecord, build_report, severity_rank
from dexpi_kg.export.html_report import render_report
from dexpi_kg.export.jsonio import write_json
from dexpi_kg.export.options import ExportOptions
from dexpi_kg.export.safe_write import (
    check_output_path,
    prepare_output_directory,
    safe_write_text,
)
from dexpi_kg.export.turtle import RdfViews
from dexpi_kg.kg import KnowledgeGraph, combine, make_build_info
from dexpi_kg.kg.builder import build_from_read_result
from dexpi_kg.model import CanonicalModel, ReaderContext, ReadResult
from dexpi_kg.model.entities import SignalConveyingFunction
from dexpi_kg.model.findings import RUN_SCOPE_FILE, Finding, FindingLocation
from dexpi_kg.model.provenance import BuildTimestampError, resolve_build_timestamp
from dexpi_kg.model.references import ResolvedReference
from dexpi_kg.ownrules import OwnRuleFile, load_own_rules
from dexpi_kg.ownrules.evaluate import with_built_in_changes, with_own_rules
from dexpi_kg.readers import coverage_of, default_context, read_file, sniff
from dexpi_kg.readers.coverage import RawXmlView
from dexpi_kg.readers.dexpi_xml.imports import imported_model_files
from dexpi_kg.readers.xmlsafe import file_sha256
from dexpi_kg.rules import (
    RuleEngineError,
    SuppressedFinding,
    default_rule_set,
    run_rule_engine,
)
from dexpi_kg.source import (
    SOURCE_FILE,
    SourceOptions,
    SourceRanges,
    panel_data,
    read_source,
    write_source_page,
)
from dexpi_kg.viz import GRAPH_FILE, VizOptions
from dexpi_kg.viz import write as write_graph_page

__all__ = [
    "AnalysisResult",
    "FileAnalysis",
    "analyse",
    "collect_input_files",
    "write_outputs",
]

#: Exit codes (requirement FR-CLI-002, decision record 0011, section 5).
EXIT_SUCCESS, EXIT_FINDINGS, EXIT_USAGE, EXIT_INTERNAL = 0, 1, 2, 3


@dataclass(frozen=True, slots=True, kw_only=True)
class FileAnalysis:
    """Everything known about one input file."""

    path: str
    read: ReadResult
    graph: KnowledgeGraph | None
    findings: tuple[Finding, ...]
    record: FileRecord

    @property
    def model(self) -> CanonicalModel | None:
        """The canonical model, or ``None`` when the file gave none."""
        return self.read.model


@dataclass(frozen=True, slots=True, kw_only=True)
class AnalysisResult:
    """The in-memory result of a run (requirement FR-API-001).

    ``report`` is the report object that is written as ``findings.json`` and rendered as
    ``report.html``. ``combined_graph`` is set only when the configuration asks for one graph.
    ``findings`` holds the findings that count; ``suppressed`` holds those that another rule owns
    (decision record 0011, section 9) and that the report lists under ``suppressed``.
    """

    configuration: Configuration
    input_root: Path
    build_timestamp: str | None
    config_hash: str
    files: tuple[FileAnalysis, ...]
    combined_graph: KnowledgeGraph | None
    findings: tuple[Finding, ...]
    report: Mapping[str, Any] = field(compare=False)
    suppressed: tuple[SuppressedFinding, ...] = ()
    rdf_views: RdfViews = field(default_factory=RdfViews, compare=False, repr=False)

    @property
    def graphs(self) -> tuple[tuple[str, KnowledgeGraph], ...]:
        """The graphs to export as ``(file path, graph)`` pairs: one combined, or one per file."""
        if self.combined_graph is not None:
            return (("combined", self.combined_graph),)
        return tuple((f.path, f.graph) for f in self.files if f.graph is not None)

    def exit_code(self, *, apply_fail_on: bool = True) -> int:
        """3 for any ``internal-error`` finding, else 1 at or above ``--fail-on``, else 0.

        An internal error outranks findings at the threshold.
        ``apply_fail_on=False`` ignores the threshold, as the ``build-kg`` command does.
        """
        if any(f.rule_id == "internal-error" for f in self.findings):
            return EXIT_INTERNAL
        threshold = self.configuration.output.fail_on
        if (
            apply_fail_on
            and threshold is not None
            and any(
                severity_rank(f.severity) <= SEVERITY_ORDER.index(threshold) for f in self.findings
            )
        ):
            return EXIT_FINDINGS
        return EXIT_SUCCESS


def collect_input_files(path: Path) -> tuple[Path, tuple[Path, ...]]:
    """The input root and the files to analyse, in lexicographic order of relative paths.

    A file is its own input (the root is its folder); a directory gives every file below it whose
    extension is ``.xml`` in any letter case, so ``.XML`` and ``.Xml`` are found on every platform
    (requirement FR-ING-001).
    """
    if path.is_file():
        return path.resolve().parent, (path.resolve(),)
    if path.is_dir():
        root = path.resolve()
        files = [p for p in root.rglob("*") if p.suffix.lower() == ".xml" and p.is_file()]
        return root, tuple(sorted(files, key=lambda p: p.relative_to(root).as_posix()))
    raise FileNotFoundError(f"the input path does not exist: {path}")


def _internal_error(file: str, stage: str, error: Exception | str) -> Finding:
    name = error if isinstance(error, str) else type(error).__name__
    return Finding.reserved(
        "internal-error",
        title="Internal error in an analysis stage",
        message=f"The {stage} stage failed with {name}.",
        severity="critical",
        location=FindingLocation(file=file),
        rationale=(
            "An unexpected exception points to a defect of the analyser, not of the input file."
        ),
        fix_hint=(
            "Report the defect with the analyser version and, if it may be shared, the input file."
        ),
        evidence={"stage": stage, "exception": name},
    )


def _reader_defects_as_internal_errors(file: str, findings: tuple[Finding, ...]) -> list[Finding]:
    """Turn the reader's ``parse`` finding for an unexpected exception into ``internal-error``.

    A reader may emit only ``parse``, ``unsupported-version`` and ``xsd-unavailable`` (decision
    record 0008, amendment 6), so ``read_file`` reports a defect inside a reader as a ``parse``
    finding with the reason ``internalError``. The orchestration owns the reserved identifier
    ``internal-error`` and the exit code 3, so the conversion is made here.
    """
    converted: list[Finding] = []
    for finding in findings:
        if finding.rule_id == "parse" and finding.evidence.get("reason") == "internalError":
            exception = str(finding.evidence.get("exception", "an exception"))
            converted.append(_internal_error(file, "read", exception))
        else:
            converted.append(finding)
    return converted


def _coverage_json(read: ReadResult) -> dict[str, Any] | None:
    coverage = coverage_of(read)
    if coverage is None:
        return None
    return {
        **coverage.summary(),
        "outOfScopeElements": dict(coverage.out_of_scope),
        "unmappedElements": dict(coverage.unmapped),
    }


def _imported_model_analysis(
    path: Path, relative: str, root: Path, importers: tuple[Path, ...]
) -> FileAnalysis:
    """A DEXPI XML extension model that another input file imports: skipped, not an input.

    Its classes are read as part of each importing file (decision record 0003, R-17); on its own
    it holds no plant, so no reader runs on it. Its file record gets the status ``skipped``, which
    only the orchestration sets, and a note naming the importing files, instead of an
    ``unsupported-version`` finding (R-18).
    """
    names = ", ".join(repr(p.relative_to(root).as_posix()) for p in importers)
    read = ReadResult(
        reader_id=None,
        status="unsupported-version",
        version_note=(
            f"A DEXPI XML extension model imported by {names}. Its classes are read as part of "
            "that file; on its own it holds no plant, so it is not analysed."
        ),
    )
    return FileAnalysis(
        path=relative,
        read=read,
        graph=None,
        findings=(),
        record=replace(_file_record(path, relative, read), reader_status="skipped"),
    )


def _file_record(path: Path, relative: str, read: ReadResult) -> FileRecord:
    document = read.document
    sha256 = document.sha256 if document is not None else None
    size: int | None = None
    try:
        size = path.stat().st_size
        if sha256 is None:
            sha256 = file_sha256(path)
    except OSError:
        pass
    try:
        schema_version = sniff(path).schema_version
    except Exception:  # sniff never raises; this keeps the report robust (NFR-ROB-001)
        schema_version = None
    return FileRecord(
        path=relative,
        sha256=sha256,
        size_bytes=size,
        file_format=document.file_format if document is not None else "unknown",
        schema_version=schema_version,
        dexpi_version=document.dexpi_version if document is not None else None,
        reader_status=read.status,
        xsd=read.xsd.status,
        xsd_sha256=read.xsd.xsd_sha256,
        xsd_violation_count=len(read.xsd.violations),
        mapping_coverage=_coverage_json(read),
        version_note=read.version_note,
    )


def _own_rules_record(own: OwnRuleFile) -> dict[str, Any]:
    """What the effective configuration says about the rule file: enough to know which it was."""
    return {
        "file": own.file_name,
        "name": own.name,
        "sha256": own.sha256,
        "rules": [rule.id for rule in own.rules if rule.enabled],
        "builtIn": sorted(own.built_in),
    }


def analyse(
    path: Path,
    config: Configuration | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    with_rules: bool = True,
) -> AnalysisResult:
    """Analyse a file or a directory of ``*.xml`` files in memory; nothing is written.

    The enabled catalogue rules run on every file after reading and building; ``with_rules=False``
    skips that stage (the ``build-kg`` command does). Raises :class:`FileNotFoundError` for a
    missing path, :class:`ConfigurationError` for a malformed ``SOURCE_DATE_EPOCH``, an unknown
    rule or parameter in the configuration or a mistake in the user's own rule file, and
    :class:`~dexpi_kg.rules.RuleEngineError` when the catalogue and the rule implementations do not
    fit together (a packaging error, exit code 3).
    Problems in the input files never raise: they are findings, and an unexpected exception in
    the rule stage becomes one ``internal-error`` finding at ``run:``.
    """
    configuration = config if config is not None else Configuration()
    env = os.environ if environ is None else environ
    root, paths = collect_input_files(path)
    try:
        timestamp = resolve_build_timestamp(enabled=configuration.output.timestamp, environ=env)
    except BuildTimestampError as error:
        raise ConfigurationError(str(error)) from error
    known: KnownCauses | None = None
    if configuration.causes.known_causes is not None:
        known = load_known_causes(configuration.causes.known_causes)
    own: OwnRuleFile | None = None
    if configuration.rules.my_rules is not None:
        own = load_own_rules(configuration.rules.my_rules)
        configuration = with_built_in_changes(configuration, own)
    effective = effective_configuration(
        configuration,
        root,
        known_causes_sha256=known.sha256 if known is not None else None,
        own_rules=_own_rules_record(own) if own is not None else None,
    )
    config_hash = configuration_hash(effective)
    build_info = make_build_info(build_timestamp=timestamp, config_hash=config_hash)

    analyses: list[FileAnalysis] = []
    imported = imported_model_files(paths, max_file_bytes=configuration.limits.max_file_bytes)
    for file_path in paths:
        relative = file_path.relative_to(root).as_posix()
        if file_path in imported:
            importers = imported[file_path]
            analyses.append(_imported_model_analysis(file_path, relative, root, importers))
            continue
        context: ReaderContext = default_context(file_path, root)
        context = ReaderContext(
            document_key=context.document_key,
            source_file=context.source_file,
            max_file_bytes=configuration.limits.max_file_bytes,
            max_xsd_violations=configuration.limits.max_xsd_violations,
            max_depth=configuration.limits.max_depth,
            xsd_paths=configuration.xsd.paths,
            xsd_dir=configuration.xsd.directory,
        )
        findings: list[Finding] = []
        try:
            read = read_file(file_path, context)
        except Exception as error:  # reader failures become findings (FR-ING-005)
            read = ReadResult(reader_id=None, status="failed")
            findings.append(_internal_error(relative, "read", error))
        findings.extend(_reader_defects_as_internal_errors(relative, read.findings))
        graph: KnowledgeGraph | None = None
        try:
            built = build_from_read_result(read, build_info)
        except Exception as error:
            built = None
            findings.append(_internal_error(relative, "build", error))
        if built is not None:
            graph = built.graph
            findings.extend(built.findings)
        analyses.append(
            FileAnalysis(
                path=relative,
                read=read,
                graph=graph,
                findings=tuple(findings),
                record=_file_record(file_path, relative, read),
            )
        )

    all_findings: list[Finding] = [f for a in analyses for f in a.findings]
    suppressed: tuple[SuppressedFinding, ...] = ()
    rdf_views = RdfViews()
    if with_rules:
        try:
            rule_set = default_rule_set()
            if own is not None:
                rule_set = with_own_rules(rule_set, own)
            outcome = run_rule_engine(
                analyses, configuration, rule_set=rule_set, rdf_views=rdf_views
            )
            all_findings.extend(outcome.findings)
            suppressed = outcome.suppressed
        except (ConfigurationError, RuleEngineError):
            raise
        except Exception as error:  # a defect of the engine itself, not of one rule
            all_findings.append(_internal_error(RUN_SCOPE_FILE, "rules", error))
    combined: KnowledgeGraph | None = None
    graphs = [a.graph for a in analyses if a.graph is not None]
    if configuration.output.combined and graphs:
        try:
            combined = combine(graphs)
        except Exception as error:
            all_findings.append(_internal_error(RUN_SCOPE_FILE, "combine", error))
    by_path = {a.path: a for a in analyses}

    def drawing_of(file: str) -> DrawingModel | None:
        analysis = by_path.get(file)
        return None if analysis is None else _file_drawing(root, analysis)

    causes = assign_causes(
        all_findings,
        CauseContext(
            origins=_origins(analyses),
            drawing_of=drawing_of,
            known=known,
            signal_ends_of=_signal_ends_of(by_path),
        ),
    )
    report = build_report(
        tool_version=__version__,
        catalogue_version=catalogue_version(),
        build_timestamp=timestamp,
        config_hash=config_hash,
        configuration=effective,
        files=[a.record for a in analyses],
        findings=all_findings,
        suppressed=suppressed,
        causes=causes,
    )
    return AnalysisResult(
        configuration=configuration,
        input_root=root,
        build_timestamp=timestamp,
        config_hash=config_hash,
        files=tuple(analyses),
        combined_graph=combined,
        findings=tuple(all_findings),
        report=report,
        suppressed=suppressed,
        rdf_views=rdf_views,
    )


def write_outputs(
    result: AnalysisResult,
    out_dir: Path,
    *,
    reports: bool = True,
    graphs: bool = True,
    drawings: bool = True,
    sources: bool = True,
) -> list[Path]:
    """Write the outputs of ``result`` below ``out_dir`` and return the paths written.

    ``findings.json`` and ``report.html`` are written when ``reports`` is true. The knowledge
    graph exports, and the interactive page ``graph.html`` beside them, are written when
    ``graphs`` is true. A single graph (a one-file input, or the combined graph) goes straight into
    ``out_dir``; otherwise each file's graph goes into ``graphs/<relative path of the file>/``.
    The page shows the findings of its graph; without ``reports`` (the ``build-kg`` command) it
    shows none. With the combined graph one page covers all files, and every finding of a file
    in it links to that page.

    The drawing page ``drawing.html`` and the side-by-side page ``view.html`` (architecture
    decision record 0012) are written once per input file that gave a knowledge graph, each with
    that file's own graph, when ``reports``, ``graphs``, ``drawings`` and the configuration's
    ``output.drawing`` are all true (so ``build-kg``, which writes no findings, writes none). They
    go beside the file's ``graph.html``: into ``out_dir`` for a single per-file graph, into
    ``graphs/<file>/`` for several. With the combined graph they go into ``drawings/<file>/``
    for every file, even a single one, because the combined page shows all files while a drawing
    shows one, and a Proteus ``ID`` is unique only within its file; their links lead to the one
    ``graph.html`` in ``out_dir``, whose node identifiers are those of the per-file graphs.

    The XML source page ``source.html`` goes into the same folder as the file's
    drawing pages, under the same conditions with ``sources`` and the configuration's
    ``output.source`` in place of the drawing switches. It holds a full copy of the input file's
    text. With it, ``report.html`` links each finding with a line to it ("show in XML"), the graph
    page's node panel and the drawing page link to it, and ``view.html`` gets its XML panel. The
    file is read once for all of these, from the tree the reader already parsed when it kept one.

    Nothing is written outside ``out_dir``: a symbolic link inside it that leads out, at any level,
    raises :class:`UnsafePathError` before the folder behind it is created. An output path that is
    a file, or that cannot be written to, raises :class:`OutputDirectoryError`. Existing files of
    the same names are replaced; other files in ``out_dir`` stay in place.
    """
    written: list[Path] = []
    single = len(result.graphs) == 1
    drawing_folders = (
        _drawing_folders(result)
        if reports and graphs and drawings and result.configuration.output.drawing
        else {}
    )
    source_folders = (
        _drawing_folders(result)
        if reports and graphs and sources and result.configuration.output.source
        else {}
    )
    # Check every report name and graph folder before the first write, so that a refusal leaves
    # no fresh reports behind. The names of the files inside a graph folder are
    # known only to the exporters, so a link at one of those can still be refused after the
    # reports are written.
    if reports:
        check_output_path(out_dir, "findings.json", is_file=True)
        check_output_path(out_dir, "report.html", is_file=True)
    if graphs and not single:
        for name, _graph in result.graphs:
            check_output_path(out_dir, f"graphs/{name}")
    if graphs and single:
        check_output_path(out_dir, GRAPH_FILE, is_file=True)
    for folder in sorted(set(drawing_folders.values())):
        if folder:
            check_output_path(out_dir, folder)
        for name in (DRAWING_FILE, VIEW_FILE):
            check_output_path(out_dir, _join(folder, name), is_file=True)
    for folder in sorted(set(source_folders.values())):
        if folder:
            check_output_path(out_dir, folder)
        check_output_path(out_dir, _join(folder, SOURCE_FILE), is_file=True)
    sources_read = {
        analysis.path: _source_ranges(result, analysis)
        for analysis in result.files
        if analysis.path in source_folders
    }
    prepare_output_directory(out_dir)
    if reports:
        written.append(write_json(out_dir, "findings.json", result.report))
        pages = _graph_pages(result) if graphs else None
        drawing_pages = {
            file: (_join(folder, DRAWING_FILE), _join(folder, VIEW_FILE))
            for file, folder in drawing_folders.items()
        }
        written.append(
            safe_write_text(
                out_dir,
                "report.html",
                render_report(
                    result.report,
                    pages,
                    drawing_pages,
                    _source_links(result.report, source_folders, sources_read),
                    {file: _join(folder, SOURCE_FILE) for file, folder in source_folders.items()},
                    _element_titles(result),
                ),
            )
        )
    if graphs and result.graphs:
        try:
            with prepared_scope():
                written.extend(
                    _write_graphs(
                        result,
                        out_dir,
                        single,
                        reports=reports,
                        sources=source_folders,
                        drawings=drawing_folders,
                    )
                )
        finally:
            result.rdf_views.release()  # the export is done: do not keep the RDF views alive
    if drawing_folders:
        written.extend(_write_drawings(result, out_dir, drawing_folders, sources_read))
    if source_folders:
        written.extend(
            _write_sources(result, out_dir, source_folders, sources_read, set(drawing_folders))
        )
    return written


def _element_titles(result: AnalysisResult) -> dict[str, str]:
    """The readable title of each element a finding points to, by node identifier.

    The report names the element with it when it is opened at ``#node=``; the title is the one the
    drawing and side-by-side pages show, taken from the file's own graph.
    """
    graphs = {f.path: f.graph for f in result.files if f.graph is not None}
    describers: dict[str, Describer] = {}
    titles: dict[str, str] = {}
    for finding in result.report.get("findings", []):
        location = finding.get("location", {})
        iri, file = location.get("iri"), location.get("file")
        graph = graphs.get(file) if isinstance(file, str) else None
        if not isinstance(iri, str) or graph is None or iri in titles:
            continue
        describer = describers.setdefault(file, Describer(graph, None))
        if describer.known(iri):
            titles[iri] = describer.title(iri)
    return titles


def _join(folder: str, name: str) -> str:
    return f"{folder}/{name}" if folder else name


def _drawing_folders(result: AnalysisResult) -> dict[str, str]:
    """The folder (relative to the output folder, ``""`` for itself) of each file's drawing pages.

    Only files that gave a knowledge graph get drawing pages. Without the combined graph the pages
    go beside the file's ``graph.html``; with it, into ``drawings/<file>/``.
    """
    files = [f.path for f in result.files if f.graph is not None]
    if result.combined_graph is not None:
        return {name: f"drawings/{name}" for name in files}
    if len(result.graphs) == 1:
        return dict.fromkeys(files, "")
    return {name: f"graphs/{name}" for name in files}


def _signal_ends_of(
    analyses: Mapping[str, FileAnalysis],
) -> Callable[[str, str, Side], tuple[str, ...]]:
    """The look-up of the objects at a signal line's logical start or end (decision record 0013,
    decision 6), as ``ID`` values; the lines of a file are read at its first look-up."""
    ends: dict[str, dict[tuple[str, Side], tuple[str, ...]]] = {}

    def signal_ends(file: str, element_id: str, side: Side) -> tuple[str, ...]:
        if file not in ends:
            analysis = analyses.get(file)
            model = analysis.model if analysis is not None else None
            ends[file] = {} if model is None else _signal_ends(model)
        return ends[file].get((element_id, side), ())

    return signal_ends


def _signal_ends(model: CanonicalModel) -> dict[tuple[str, Side], tuple[str, ...]]:
    sides: tuple[tuple[Side, str, str], ...] = (
        ("start", "has logical start", "SignalConveyingFunction.Source"),
        ("end", "has logical end", "SignalConveyingFunction.Target"),
    )
    found: dict[tuple[str, Side], tuple[str, ...]] = {}
    for line in model.of_type(SignalConveyingFunction):
        line_id = line.provenance.element_id
        if line_id is None:
            continue
        for side, kind, attribute in sides:
            targets = (
                model.get(a.target.target)
                for a in line.associations
                if isinstance(a.target, ResolvedReference)
                and (
                    a.association_type == kind
                    or (a.dexpi_attribute == attribute and a.side == "forward")
                )
            )
            ids = (t.provenance.element_id for t in targets if t is not None)
            found[line_id, side] = tuple(i for i in ids if i is not None)
    return found


def _origins(analyses: list[FileAnalysis]) -> dict[str, dict[str, str]]:
    """The originating system of each file, from its DEXPI model header (decision record 0013).

    The canonical model holds it alike for every DEXPI version: Proteus ``PlantInformation``
    attributes and the DEXPI 2.0 ``OriginatingSystem…`` data both map to it.
    """
    origins: dict[str, dict[str, str]] = {}
    for analysis in analyses:
        model = analysis.model
        header = model.dexpi_model if model is not None else None
        if header is None:
            continue
        origins[analysis.path] = {
            key: value
            for key, value in (
                ("system", header.originating_system),
                ("vendor", header.originating_system_vendor),
                ("version", header.originating_system_version),
            )
            if value
        }
    return origins


def _drawing_model(result: AnalysisResult, analysis: FileAnalysis) -> DrawingModel:
    """The file's drawing, read from the tree the reader kept, or from the file again."""
    return _file_drawing(result.input_root, analysis)


def _file_drawing(root: Path, analysis: FileAnalysis) -> DrawingModel:
    """The file's drawing, read from the tree the reader kept, or from the file again.

    Proteus graphics and the Diagram of a DEXPI XML file (DEXPI 2.0) are read; a file of any other
    serialisation gets an empty drawing that says its graphics are not read.
    """
    document = analysis.read.document
    if document is not None and document.file_format not in DRAWN_FORMATS:
        return drawing_not_read(document.file_format)
    raw = analysis.read.raw_xml
    if isinstance(raw, RawXmlView):
        return read_drawing(raw.tree)
    return read_drawing_file(root / analysis.path)


def _source_ranges(result: AnalysisResult, analysis: FileAnalysis) -> SourceRanges:
    """The file's text and element line ranges, from the tree the reader kept if there is one."""
    raw = analysis.read.raw_xml
    tree = raw.tree if isinstance(raw, RawXmlView) else None
    return read_source(result.input_root / analysis.path, tree)


def _source_links(
    report: Mapping[str, Any],
    folders: Mapping[str, str],
    sources: Mapping[str, SourceRanges],
) -> dict[str, tuple[str, int, int]]:
    """For each finding with lines in a file with a source page: that page and the lines."""
    links: dict[str, tuple[str, int, int]] = {}
    for finding in report.get("findings", []):
        location = finding.get("location", {})
        file = location.get("file")
        if file not in sources:
            continue
        found = sources[file].range_of_location(location)
        if found is not None:
            links[finding["findingId"]] = (
                _join(folders[file], SOURCE_FILE),
                found.first,
                found.last,
            )
    return links


def _write_sources(
    result: AnalysisResult,
    out_dir: Path,
    folders: Mapping[str, str],
    sources: Mapping[str, SourceRanges],
    with_drawing: set[str],
) -> list[Path]:
    """Write ``source.html`` of every file in ``folders``."""
    written: list[Path] = []
    combined = result.combined_graph is not None
    for analysis in result.files:
        folder = folders.get(analysis.path)
        if folder is None or analysis.graph is None:
            continue
        up = "../" * (len(folder.split("/")) if folder else 0)
        drawn = analysis.path in with_drawing
        options = SourceOptions(
            title=analysis.path,
            file_key=analysis.path,
            report_href=up + "report.html",
            view_href=VIEW_FILE if drawn else None,
            drawing_href=DRAWING_FILE if drawn else None,
            graph_href=up + GRAPH_FILE if combined else GRAPH_FILE,
        )
        written.append(
            write_source_page(
                out_dir,
                result.input_root / analysis.path,
                sources[analysis.path],
                result.report,
                options,
                graph=analysis.graph,
                relative_name=_join(folder, SOURCE_FILE),
            )
        )
    return written


def _write_drawings(
    result: AnalysisResult,
    out_dir: Path,
    folders: Mapping[str, str],
    sources: Mapping[str, SourceRanges] | None = None,
) -> list[Path]:
    """Write ``drawing.html`` and ``view.html`` of every file in ``folders``.

    A file in ``sources`` also has ``source.html`` in the same folder: the drawing page links to
    it and the side-by-side page gets the XML panel.
    """
    sources = sources or {}
    written: list[Path] = []
    combined = result.combined_graph is not None
    for analysis in result.files:
        folder = folders.get(analysis.path)
        if folder is None or analysis.graph is None:
            continue
        up = "../" * (len(folder.split("/")) if folder else 0)
        graph_href = up + GRAPH_FILE if combined else GRAPH_FILE
        report_href = up + "report.html"
        source = sources.get(analysis.path)
        source_href = SOURCE_FILE if source is not None else None
        written.append(
            write_drawing_page(
                out_dir,
                _drawing_model(result, analysis),
                analysis.graph,
                result.report,
                options=PageOptions(
                    title=analysis.path,
                    report_href=report_href,
                    graph_href=graph_href,
                    source_href=source_href,
                    view_href=VIEW_FILE,
                ),
                relative_name=_join(folder, DRAWING_FILE),
            )
        )
        written.append(
            write_view_page(
                out_dir,
                ViewOptions(
                    title=analysis.path,
                    drawing_href=DRAWING_FILE,
                    graph_href=graph_href,
                    report_href=report_href,
                    source_href=source_href,
                    source_panel=(
                        None
                        if source is None
                        else panel_data(
                            source, analysis.graph, result.report, file_key=analysis.path
                        )
                    ),
                ),
                relative_name=_join(folder, VIEW_FILE),
            )
        )
    return written


def _graph_pages(result: AnalysisResult) -> dict[str, str]:
    """Where each input file's graph page is, relative to ``report.html`` (requirement FR-REP-007).

    One graph (a one-file input, or the combined graph) is ``graph.html`` in the output folder and
    shows the findings of every file; several graphs are ``graphs/<file>/graph.html``. A finding
    that belongs to no file (``run:``) links to the page only when there is a single page.
    """
    single = len(result.graphs) == 1
    if single:
        pages = {f.path: GRAPH_FILE for f in result.files if f.graph is not None}
        pages[RUN_SCOPE_FILE] = GRAPH_FILE
        if result.combined_graph is not None:
            pages.update({f.path: GRAPH_FILE for f in result.files})
        return pages
    return {name: f"graphs/{name}/{GRAPH_FILE}" for name, _graph in result.graphs}


def _write_graphs(
    result: AnalysisResult,
    out_dir: Path,
    single: bool,
    *,
    reports: bool,
    sources: Mapping[str, str] | None = None,
    drawings: Mapping[str, str] | None = None,
) -> list[Path]:
    """Write the knowledge graph exports and the graph page of every graph of ``result``."""
    written: list[Path] = []
    options = ExportOptions(
        base_iri=result.graphs[0][1].schema.info.base_namespace,
        data_license=result.configuration.export.data_license,
        include_timestamp=result.build_timestamp is not None,
    )
    combined = result.combined_graph is not None
    for name, graph in result.graphs:
        target = out_dir if single else prepare_output_directory(out_dir, f"graphs/{name}")
        view = graph.view()
        for exporter, write in GRAPH_EXPORTERS:
            if exporter == "turtle":  # reuse the subject groups the rules already built
                groups = result.rdf_views.peek(graph, options)
                written.extend(write(view, graph.schema, target, options, groups))
            else:
                written.extend(write(view, graph.schema, target, options))
        depth = 0 if single else len(name.split("/")) + 1
        page_options = VizOptions(
            node_limit=result.configuration.output.graph_node_limit,
            include_timestamp=result.build_timestamp is not None,
            file=None if combined else name,
            title=f"combined graph of {len(result.files)} file(s)" if combined else name,
            report_href="../" * depth + "report.html" if reports else None,
        )
        # the source page of each file of this graph, relative to the graph page: the same
        # folder for a per-file graph, drawings/<file>/ below the combined page
        source_pages = tuple(
            (file, _join(folder, SOURCE_FILE) if combined else SOURCE_FILE)
            for file, folder in sorted((sources or {}).items())
            if combined or file == name
        )
        # the drawing and side-by-side pages of each file of this graph, in the same way
        drawing_pages = tuple(
            (
                file,
                (
                    _join(folder, DRAWING_FILE) if combined else DRAWING_FILE,
                    _join(folder, VIEW_FILE) if combined else VIEW_FILE,
                ),
            )
            for file, folder in sorted((drawings or {}).items())
            if combined or file == name
        )
        page_options = replace(page_options, source_pages=source_pages, drawing_pages=drawing_pages)
        report = result.report if reports else {}
        written.extend(write_graph_page(view, graph.schema, target, report, page_options))
    return written
