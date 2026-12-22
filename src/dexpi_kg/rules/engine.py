"""The rule engine (decision record 0011).

:func:`run_rules` runs the enabled catalogue rules over analysed files and returns findings in the
deterministic order of requirement FR-REP-004. The engine owns everything that is not detection:
selection and severity from the configuration, parameters, layer order, version applicability,
isolation of rule errors and the mapping of violations to findings. It does not read files and does
not write anything.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Mapping, MutableMapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from dexpi_kg.config.effective import rule_enabled
from dexpi_kg.config.model import Configuration, ParameterValue
from dexpi_kg.export.common import TOOL_LICENSE
from dexpi_kg.export.findings import ordered_findings
from dexpi_kg.export.turtle import RdfViews, Triple
from dexpi_kg.kg.graph import KnowledgeGraph
from dexpi_kg.model.findings import RUN_SCOPE_FILE, Finding
from dexpi_kg.model.read_result import ReadResult
from dexpi_kg.readers.coverage import RawXmlView
from dexpi_kg.rules.base import LAYER_ORDER, RUN_SCOPED_SUBJECTS, Layer, Rule
from dexpi_kg.rules.context import KgLayer, RawXmlAccess, RuleContext, RunMetadata, XsdLayer
from dexpi_kg.rules.mapping import (
    SkippedLayer,
    attach_to_node,
    complete_location,
    internal_error_finding,
    layer_skipped_finding,
    violation_to_finding,
)
from dexpi_kg.rules.parameters import resolve_parameters, validate_rule_settings
from dexpi_kg.rules.registry import RuleSet, default_rule_set
from dexpi_kg.rules.suppression import SuppressedFinding, apply_overlaps
from dexpi_kg.spec.profiles import PROTEUS_VERSIONS, version_profile

__all__ = ["AnalysedFile", "RuleRun", "run_rule_engine", "run_rules"]

_LOG = logging.getLogger(__name__)

#: The layer whose rules read the serialisation itself: the parsed tree. A raw-XML rule is written
#: for one serialisation. One that applies to a Proteus version (1.3 or 1.4) reads Proteus XML and
#: never runs on a DEXPI XML file; one that applies to no Proteus version reads DEXPI XML and never
#: runs on a Proteus file. The catalogue says which versions a rule applies to; this is the second
#: guard, which holds whatever the catalogue says (decision record 0003, amendment of 2026-12-22).
#: The XML schema validation result (layer ``xsd``) is the same for both serialisations: a list of
#: violations of the file's own schema, so its rules need no such guard.
_SERIALISATION_LAYERS = frozenset({"raw-xml"})


class AnalysedFile(Protocol):
    """What the engine needs of one analysed file; ``dexpi_kg.api.FileAnalysis`` fits."""

    @property
    def path(self) -> str:
        """The path relative to the input root."""
        ...

    @property
    def read(self) -> ReadResult:
        """The result of reading the file."""
        ...

    @property
    def graph(self) -> KnowledgeGraph | None:
        """The knowledge graph of the file, or ``None`` when none was built."""
        ...


# An analysed file may also carry two optional attributes, read with ``getattr``: ``rdf_triples``
# (the triples of the file's RDF view, instead of the ones built from the graph) and
# ``run_metadata`` (a ``RunMetadata`` instead of the one derived from the graph). The fixture
# harness uses them for the ``.ttl`` and ``.json`` fixtures.


@dataclass(frozen=True, slots=True, kw_only=True)
class _Prepared:
    """An enabled, implemented rule with everything the configuration decides."""

    meta: Mapping[str, Any]
    implementation: Rule
    layer: Layer
    run_scoped: bool
    versions: frozenset[str]
    params: Mapping[str, ParameterValue]
    severity: str
    severity_overridden: bool

    @property
    def rule_id(self) -> str:
        return str(self.meta["id"])


def _prepare(rule_set: RuleSet, config: Configuration) -> list[_Prepared]:
    catalogue = {rule["id"]: rule for rule in rule_set.catalogue}
    validate_rule_settings(config, catalogue)
    prepared: list[_Prepared] = []
    for rule_id in sorted(catalogue):
        meta = catalogue[rule_id]
        implementation = rule_set.registry.get(rule_id)
        if implementation is None or not rule_enabled(meta, config):
            continue  # not yet implemented (listed as pending) or not selected
        override = config.rules.overrides.get(rule_id)
        severity = meta["severity"]
        overridden = False
        if override is not None and override.severity is not None:
            severity = override.severity
            overridden = severity != meta["severity"]  # every override is marked
        prepared.append(
            _Prepared(
                meta=meta,
                implementation=implementation,
                layer=meta["detection"]["layer"],
                run_scoped=meta["detection"]["subject"] in RUN_SCOPED_SUBJECTS,
                versions=frozenset(meta["applies_to_versions"]),
                params=resolve_parameters(meta, config),
                severity=severity,
                severity_overridden=overridden,
            )
        )
    return prepared


@dataclass(frozen=True, slots=True, kw_only=True)
class RuleRun:
    """The outcome of a rule run: the findings that stay, and those suppressed as duplicates.

    Both lists are in report order (requirement FR-REP-004). ``suppressed`` is empty unless two
    rules reported one defect (decision record 0011, section 9).
    """

    findings: tuple[Finding, ...]
    suppressed: tuple[SuppressedFinding, ...] = ()


def _execute(
    rule: _Prepared,
    ctx: RuleContext,
    graph: KnowledgeGraph | None,
    timings: MutableMapping[str, float] | None,
) -> list[Finding]:
    """Run one rule. Any exception becomes exactly one ``internal-error`` finding."""
    started = time.perf_counter()
    try:
        findings: list[Finding] = []
        for violation in rule.implementation.check(ctx):
            iri = violation.location.iri
            provenance = None
            if graph is not None and iri is not None and iri in graph:
                provenance = graph.provenance(iri)
            location = complete_location(violation.location, file=ctx.file, provenance=provenance)
            if graph is not None and location.file == ctx.file:
                location = attach_to_node(location, graph.source_index())
            findings.append(
                violation_to_finding(
                    rule.meta,
                    violation,
                    severity=rule.severity,
                    severity_overridden=rule.severity_overridden,
                    location=location,
                )
            )
        return findings
    except Exception as error:  # isolation of rule errors, requirement FR-RUL-006
        _LOG.debug("rule %s failed on %s", rule.rule_id, ctx.file, exc_info=True)
        return [internal_error_finding(rule.rule_id, rule.layer, ctx.file, error)]
    finally:
        if timings is not None:
            timings[rule.rule_id] = timings.get(rule.rule_id, 0.0) + (time.perf_counter() - started)


def _context(
    rule: _Prepared, file: str, version: str | None, config: Configuration, **views: Any
) -> RuleContext:
    return RuleContext(
        rule_id=rule.rule_id,
        layer=rule.layer,
        file=file,
        dexpi_version=version,
        params=rule.params,
        timestamps_enabled=config.output.timestamp,
        **views,
    )


def _run_metadata(
    graph: KnowledgeGraph,
    versions: Sequence[str],
    config: Configuration,
) -> RunMetadata:
    info = graph.build_info
    return RunMetadata(
        analyser_version=info.analyser_version,
        schema_version=info.schema_version,
        dexpi_versions=tuple(sorted(set(versions))),
        tool_license=TOOL_LICENSE,
        data_license=config.export.data_license,
        build_timestamp=info.build_timestamp,
        config_hash=info.config_hash,
    )


def _file_layer(
    layer: str, analysed: AnalysedFile, config: Configuration, rdf_views: RdfViews
) -> tuple[dict[str, Any] | None, str | None]:
    """The context views for a layer of one file, or ``None`` and the reason it is unavailable."""
    read = analysed.read
    if layer == "xsd":
        if read.xsd.status != "validated":
            return None, f"the XML schema validation status is {read.xsd.status}"
        return {"_xsd": XsdLayer(result=read.xsd)}, None
    if layer == "raw-xml":
        if not isinstance(read.raw_xml, RawXmlView):
            return None, "the reader kept no raw XML view"
        return {"_raw_xml": RawXmlAccess(read.raw_xml)}, None
    if layer == "model":
        if read.model is None:
            return None, "the reader produced no canonical model"
        return {"_model": read.model}, None
    graph = analysed.graph
    if graph is None:
        return None, "no knowledge graph was built"
    versions = [read.document.dexpi_version] if read.document is not None else []
    metadata = getattr(analysed, "run_metadata", None)
    kg = KgLayer(
        graph=graph,
        graphs=(graph,),
        schema=graph.schema,
        build_info=graph.build_info,
        documents=graph.documents,
        run_metadata=metadata if metadata is not None else _run_metadata(graph, versions, config),
        rdf_override=_rdf_override(analysed),
        rdf_views=rdf_views,
    )
    return {"_kg": kg}, None


def _reads_proteus(rule: _Prepared) -> bool:
    """Whether a raw-XML rule reads Proteus XML: it applies to a Proteus version."""
    return not rule.versions.isdisjoint(PROTEUS_VERSIONS)


def _rdf_override(analysed: AnalysedFile) -> tuple[Triple, ...] | None:
    triples = getattr(analysed, "rdf_triples", None)
    return None if triples is None else tuple(triples)


def _run_file(
    analysed: AnalysedFile,
    rules: Sequence[_Prepared],
    config: Configuration,
    timings: MutableMapping[str, float] | None,
    rdf_views: RdfViews,
) -> list[Finding]:
    document = analysed.read.document
    if document is None:
        return []  # the version is unknown; the reader's own findings explain why
    version = document.dexpi_version
    proteus = version_profile(version).proteus
    findings: list[Finding] = []
    skipped: list[SkippedLayer] = []
    for layer in LAYER_ORDER:
        layer_rules = [
            r
            for r in rules
            if r.layer == layer
            and not r.run_scoped
            and version in r.versions
            and (layer not in _SERIALISATION_LAYERS or _reads_proteus(r) == proteus)
        ]
        if not layer_rules:
            continue
        views, reason = _file_layer(layer, analysed, config, rdf_views)
        if views is None:
            reader_reported = layer == "xsd" and analysed.read.xsd.status == "unavailable"
            if not reader_reported:  # the reader's xsd-unavailable finding already says it
                skipped.append(
                    SkippedLayer(layer, str(reason), tuple(r.rule_id for r in layer_rules))
                )
            continue
        for rule in layer_rules:
            ctx = _context(rule, analysed.path, version, config, **views)
            findings.extend(_execute(rule, ctx, analysed.graph, timings))
    if skipped:  # one finding per file lists every skipped layer
        findings.append(layer_skipped_finding(analysed.path, skipped))
    return findings


def _run_scoped(
    files: Sequence[AnalysedFile],
    rules: Sequence[_Prepared],
    config: Configuration,
    timings: MutableMapping[str, float] | None,
    rdf_views: RdfViews,
) -> list[Finding]:
    scoped = [r for r in rules if r.run_scoped]
    if not scoped:
        return []
    graphs = tuple(f.graph for f in files if f.graph is not None)
    if not graphs:
        skipped = SkippedLayer(
            "kg", "no knowledge graph was built", tuple(r.rule_id for r in scoped)
        )
        return [layer_skipped_finding(RUN_SCOPE_FILE, [skipped])]
    versions = [f.read.document.dexpi_version for f in files if f.read.document is not None]
    supplied = next(
        (m for m in (getattr(f, "run_metadata", None) for f in files) if m is not None), None
    )
    rdf = next((t for t in (_rdf_override(f) for f in files) if t is not None), None)
    kg = KgLayer(
        graph=None,
        graphs=graphs,
        schema=graphs[0].schema,
        build_info=graphs[0].build_info,
        documents=tuple(d for g in graphs for d in g.documents),
        run_metadata=supplied
        if supplied is not None
        else _run_metadata(graphs[0], versions, config),
        rdf_override=rdf,
        rdf_views=rdf_views,
    )
    findings: list[Finding] = []
    for rule in scoped:
        if not set(versions) & rule.versions:
            continue
        ctx = _context(rule, RUN_SCOPE_FILE, None, config, _kg=kg)
        findings.extend(_execute(rule, ctx, None, timings))
    return findings


def _collapse_run_repeats(findings: list[Finding], rules: Sequence[_Prepared]) -> list[Finding]:
    """Keep the first of findings of an RDF view rule that differ only by file (amendment 2).

    Every file's RDF view repeats the vocabulary of the schema and the run's metadata, so a defect
    there would be found once per file. A finding of a rule on the RDF view that equals an earlier
    one of the same rule in message, severity, evidence and location (file apart) is dropped, in
    file order: the defect is reported once per run, at the first file that shows it.
    """
    view_rules = {r.rule_id for r in rules if r.meta["detection"]["subject"] == "rdf-view"}
    if not view_rules:
        return findings
    seen: set[tuple[str, str, str, str, str]] = set()
    kept: list[Finding] = []
    for finding in findings:
        if finding.rule_id in view_rules and finding.location.file != RUN_SCOPE_FILE:
            where = {**finding.location.to_json(), "file": ""}
            key = (
                finding.rule_id,
                finding.severity,
                finding.message,
                repr(sorted(finding.evidence.items())),
                repr(sorted(where.items())),
            )
            if key in seen:
                continue
            seen.add(key)
        kept.append(finding)
    return kept


def run_rule_engine(
    files: Sequence[AnalysedFile],
    config: Configuration | None = None,
    *,
    rule_set: RuleSet | None = None,
    timings: MutableMapping[str, float] | None = None,
    rdf_views: RdfViews | None = None,
) -> RuleRun:
    """Run the enabled rules over ``files``; findings in report order, duplicates suppressed.

    ``timings``, when given, receives the wall time in seconds per rule identifier, added up over
    all files (the benchmark reads it). ``rdf_views`` is the run's cache of RDF views: the rules
    that read the triples build them through it, and the Turtle exporter reuses what it holds, so
    a run builds the view of a graph at most once. See :func:`run_rules` for the rest.
    """
    configuration = config if config is not None else Configuration()
    chosen = rule_set if rule_set is not None else default_rule_set()
    chosen.verify()
    rules = _prepare(chosen, configuration)
    views = rdf_views if rdf_views is not None else RdfViews()
    ordered_files = sorted(files, key=lambda f: f.path)
    findings: list[Finding] = []
    for analysed in ordered_files:
        findings.extend(_run_file(analysed, rules, configuration, timings, views))
    findings = _collapse_run_repeats(findings, rules)
    findings.extend(_run_scoped(ordered_files, rules, configuration, timings, views))
    views.release_triples()
    kept, suppressed = apply_overlaps(findings)
    position = {
        id(finding): n
        for n, (_, finding) in enumerate(ordered_findings([s.finding for s in suppressed]))
    }
    return RuleRun(
        findings=tuple(finding for _, finding in ordered_findings(kept)),
        suppressed=tuple(sorted(suppressed, key=lambda item: position[id(item.finding)])),
    )


def run_rules(
    files: Sequence[AnalysedFile],
    config: Configuration | None = None,
    *,
    rule_set: RuleSet | None = None,
) -> tuple[Finding, ...]:
    """Run the enabled rules over ``files`` and return the findings in report order.

    The result does not depend on the order of ``files`` or on the registration order of the rules.
    Reserved findings raised here are ``internal-error`` (a rule failed) and ``layer-skipped``.
    Findings that another rule owns (decision record 0011, section 9) are left out; use
    :func:`run_rule_engine` to get them as well. Raises
    :class:`~dexpi_kg.rules.base.RuleEngineError` when the catalogue and the implementations do
    not fit together (a packaging error, exit code 3) and
    :class:`~dexpi_kg.config.loader.ConfigurationError` for an unknown rule or parameter.
    """
    return run_rule_engine(files, config, rule_set=rule_set).findings
