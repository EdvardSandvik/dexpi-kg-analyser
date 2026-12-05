"""Helpers of the rule tests: fixture loading, the sidecar format and small file stand-ins.

A plain module, imported by name (the test folders have no package files).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import networkx as nx
import pytest
import yaml

from dexpi_kg.config import (
    Configuration,
    RuleOverride,
    catalogue_rules,
    catalogue_version,
    parse_configuration,
)
from dexpi_kg.export.findings import FileRecord, build_report
from dexpi_kg.export.turtle import Triple
from dexpi_kg.kg import KnowledgeGraph, build_from_read_result, make_build_info
from dexpi_kg.kg.graph import make_payload
from dexpi_kg.model import ReadResult
from dexpi_kg.model.findings import Finding
from dexpi_kg.model.provenance import BuildInfo, DocumentProvenance, ElementProvenance
from dexpi_kg.readers import default_context, read_file
from dexpi_kg.rules import RunMetadata, SuppressedFinding
from dexpi_kg.schema import load_schema, parse_schema, read_schema_text

ROOT = Path(__file__).resolve().parents[2]
RULE_FIXTURES = ROOT / "tests" / "fixtures" / "rules"
XSD_CACHE = ROOT / ".cache" / "proteus-xsd"

#: The build timestamp of every graph that the harness builds. The configuration of a fixture run
#: has timestamps on unless a fixture says otherwise, so the graphs carry one (META-FAIR-008).
FIXTURE_TIMESTAMP = "2026-01-01T00:00:00Z"


def fixture_build_info(build_timestamp: str | None = FIXTURE_TIMESTAMP) -> BuildInfo:
    """The build information of a harness graph: a fixed timestamp, as timestamps are on."""
    return make_build_info(build_timestamp=build_timestamp, config_hash="0" * 64)


SIDECAR_KEYS = {"ruleId", "findings"}
EXPECTED_FINDING_KEYS = {
    "file",
    "line",
    "column",
    "xpath",
    "elementId",
    "iri",
    "messageContains",
    "evidence",
}
LOCATION_KEYS = ("file", "line", "column", "xpath", "elementId", "iri")


@dataclass(frozen=True, slots=True)
class FixtureFile:
    """A stand-in for ``dexpi_kg.api.FileAnalysis``: the three things the engine reads.

    ``rdf_triples`` and ``run_metadata`` are the two optional attributes that the engine reads
    with ``getattr``: the triples of a ``.ttl`` fixture and the metadata of a ``.json`` fixture.
    """

    path: str
    read: ReadResult
    graph: KnowledgeGraph | None
    rdf_triples: tuple[Triple, ...] | None = None
    run_metadata: RunMetadata | None = None


def xsd_cache_present() -> bool:
    return any(XSD_CACHE.rglob("*.xsd"))


# ------------------------------------------------------------------------------ loading


def load_kg_fixture(path: Path, *, build_timestamp: str | None = FIXTURE_TIMESTAMP) -> FixtureFile:
    """Build a knowledge graph from a ``.kg.json`` fixture (format: ``tests/fixtures/rules``).

    Nothing is checked against the schema: a fixture may describe a defective graph.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    schema = load_schema()
    document = DocumentProvenance(
        source_file=data["sourceFile"],
        document_key=data["sourceFile"],
        sha256="0" * 64,
        dexpi_version=data.get("dexpiVersion", "1.4"),
        file_format="proteusXml",
    )
    document_iri = data.get("documentIri", "https://example.org/fixture/document")
    graph: nx.MultiDiGraph[Any] = nx.MultiDiGraph()
    edge_index: dict[str, tuple[str, str]] = {}

    def provenance(entry: Mapping[str, Any]) -> ElementProvenance:
        return ElementProvenance(
            document=document,
            xpath=entry.get("xpath", "/PlantModel[1]"),
            element_id=entry.get("elementId"),
            line=entry.get("line"),
            element_type=entry.get("elementType"),
        )

    for node in data.get("nodes", []):
        graph.add_node(
            node["iri"],
            **make_payload(
                kind=node["label"],
                properties={"iri": node["iri"], **node.get("properties", {})},
                element=provenance(node),
                document=document,
                document_iri=document_iri,
            ),
        )
    for edge in data.get("edges", []):
        graph.add_edge(
            edge["source"],
            edge["target"],
            key=edge["iri"],
            **make_payload(
                kind=edge["type"],
                properties={"iri": edge["iri"], **edge.get("properties", {})},
                element=provenance(edge),
                document=document,
                document_iri=document_iri,
            ),
        )
        edge_index[edge["iri"]] = (edge["source"], edge["target"])
    knowledge_graph = KnowledgeGraph(
        schema=schema,
        build_info=fixture_build_info(build_timestamp),
        documents=(document,),
        graph=graph,
        edge_index=edge_index,
    )
    read = ReadResult(reader_id=None, status="ok", document=document)
    return FixtureFile(path=document.source_file, read=read, graph=knowledge_graph)


def load_fixture_at(path: Path, root: Path) -> FixtureFile:
    """Read an XML file the way the pipeline does and build its knowledge graph.

    The reported file name is ``path`` relative to ``root``.
    """
    read = read_file(path, default_context(path, root))
    built = build_from_read_result(read, fixture_build_info())
    return FixtureFile(
        path=path.relative_to(root).as_posix(), read=read, graph=built.graph if built else None
    )


def load_xml_fixture(path: Path) -> FixtureFile:
    """Read a rule fixture; findings report the path relative to ``tests/fixtures/rules``."""
    return load_fixture_at(path, RULE_FIXTURES)


# The schema overlay of a ``.yaml`` fixture: which sections are lists of entries with a ``name``,
# and which are mappings that are merged key by key.
_LIST_SECTIONS = ("datatypes", "enumerations", "properties", "classes", "relationships")
_MAPPING_SECTIONS = ("schema", "conventions")
_OVERLAY_KEYS = {"comment", "dexpiVersion", "remove", "add", "replace"}
_METADATA_KEYS = {
    "comment",
    "analyserVersion",
    "schemaVersion",
    "dexpiVersions",
    "toolLicense",
    "dataLicense",
    "buildTimestamp",
    "configHash",
}


def _stand_in(
    name: str,
    *,
    schema: Any = None,
    dexpi_version: str = "1.4",
    rdf_triples: tuple[Triple, ...] | None = None,
    run_metadata: RunMetadata | None = None,
) -> FixtureFile:
    """A file with an empty knowledge graph, for fixtures that are not about a graph's content.

    The graph carries the schema under test, so that ``ctx.kg.schema`` is the fixture's schema;
    the document gives the version that decides which rules apply.
    """
    used = schema if schema is not None else load_schema()
    document = DocumentProvenance(
        source_file=name,
        document_key=name,
        sha256="0" * 64,
        dexpi_version=dexpi_version,
        file_format="proteusXml",
    )
    graph = KnowledgeGraph(
        schema=used,
        build_info=fixture_build_info(),
        documents=(document,),
        graph=nx.MultiDiGraph(),
        edge_index={},
    )
    read = ReadResult(reader_id=None, status="ok", document=document)
    return FixtureFile(
        path=name, read=read, graph=graph, rdf_triples=rdf_triples, run_metadata=run_metadata
    )


def fixture_name(path: Path) -> str:
    """The file name that findings report: relative to the fixture folder when inside it."""
    if path.is_relative_to(RULE_FIXTURES):
        return path.relative_to(RULE_FIXTURES).as_posix()
    return path.name


def mutated_schema_data(overlay: Mapping[str, Any]) -> dict[str, Any]:
    """The packaged schema as plain data with the overlay of a ``.yaml`` fixture applied.

    ``remove`` maps a list section to the names to delete, ``add`` maps it to entries to append,
    and ``replace`` maps it to entries whose keys overwrite those of the entry with the same
    ``name``; for the sections ``schema`` and ``conventions`` ``replace`` gives the keys to
    overwrite. Nothing is checked against the integrity rules: a fixture may be defective.
    """
    unknown = set(overlay) - _OVERLAY_KEYS
    assert not unknown, f"unknown overlay keys {sorted(unknown)}"
    data: dict[str, Any] = yaml.safe_load(read_schema_text())
    for section, names in (overlay.get("remove") or {}).items():
        assert section in _LIST_SECTIONS, f"remove: {section} is not a list section"
        data[section] = [e for e in data[section] if e["name"] not in names]
    for section, entries in (overlay.get("add") or {}).items():
        assert section in _LIST_SECTIONS, f"add: {section} is not a list section"
        data[section] = [*data[section], *entries]
    for section, change in (overlay.get("replace") or {}).items():
        if section in _MAPPING_SECTIONS:
            data[section] = {**data[section], **change}
            continue
        assert section in _LIST_SECTIONS, f"replace: {section} is not a section"
        by_name = {entry["name"]: entry for entry in change}
        missing = set(by_name) - {e["name"] for e in data[section]}
        assert not missing, f"replace: no {section} entry named {sorted(missing)}"
        data[section] = [
            {**entry, **by_name[entry["name"]]} if entry["name"] in by_name else entry
            for entry in data[section]
        ]
    return data


def load_yaml_fixture(path: Path) -> FixtureFile:
    """A mutated knowledge graph schema (format: ``tests/fixtures/rules/README.md``).

    A file with a top-level ``schema`` key is a complete schema; any other file is an overlay on
    the packaged schema (``mutated_schema_data``).
    """
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert isinstance(document, dict), f"{path.name}: expected a mapping"
    if "schema" in document:
        data, version = document, "1.4"
    else:
        data, version = mutated_schema_data(document), document.get("dexpiVersion", "1.4")
    return _stand_in(
        fixture_name(path),
        schema=parse_schema(data),
        dexpi_version=str(version),
    )


def n_triples_term(term: Any) -> str:
    """A term in the N-Triples form that ``rdf_view`` yields (``<iri>``, ``"text"``, ...)."""
    return str(term.n3())


def triples_fixture(name: str, triples: tuple[Triple, ...]) -> FixtureFile:
    """A file that carries the given triples as its RDF view (for triples built by hand)."""
    return _stand_in(name, rdf_triples=triples)


def load_turtle_fixture(path: Path) -> FixtureFile:
    """A Turtle file, as the triples of the RDF view (format: ``tests/fixtures/rules/README.md``).

    The file is parsed with ``rdflib``, a development dependency. The triples are sorted by
    subject, predicate and object (the exporter's order puts ``rdf:type`` first, which this
    does not imitate), so a rule on the RDF view must not depend on the order.
    """
    import rdflib

    parsed = rdflib.Graph()
    parsed.parse(path, format="turtle")
    triples = tuple(
        sorted((n_triples_term(s), n_triples_term(p), n_triples_term(o)) for s, p, o in parsed)
    )
    return _stand_in(fixture_name(path), rdf_triples=triples)


def load_metadata_fixture(path: Path) -> FixtureFile:
    """Run metadata as JSON (format: ``tests/fixtures/rules/README.md``).

    A key that is absent gets a complete, valid default; a text that is missing is the empty
    string and a missing licence or timestamp is ``null``.
    """
    data = json.loads(path.read_text(encoding="utf-8"))
    unknown = set(data) - _METADATA_KEYS
    assert not unknown, f"{path.name}: unknown keys {sorted(unknown)}"
    defaults: dict[str, Any] = {
        "analyserVersion": "0.1.0",
        "schemaVersion": load_schema().version,
        "dexpiVersions": ["1.4"],
        "toolLicense": "Apache-2.0",
        "dataLicense": "CC-BY-4.0",
        "buildTimestamp": None,
        "configHash": "0" * 64,
    }
    values = {**defaults, **{k: v for k, v in data.items() if k != "comment"}}
    metadata = RunMetadata(
        analyser_version=values["analyserVersion"],
        schema_version=values["schemaVersion"],
        dexpi_versions=tuple(values["dexpiVersions"]),
        tool_license=values["toolLicense"],
        data_license=values["dataLicense"],
        build_timestamp=values["buildTimestamp"],
        config_hash=values["configHash"],
    )
    version = metadata.dexpi_versions[0] if metadata.dexpi_versions else "1.4"
    return _stand_in(fixture_name(path), dexpi_version=version, run_metadata=metadata)


def load_fixture(path: Path) -> list[FixtureFile]:
    """The analysed files for one fixture, by file name suffix (record 0011, section 11)."""
    name = path.name
    if name.endswith(".kg.json"):
        return [load_kg_fixture(path)]
    if name.endswith(".xml"):
        return [load_xml_fixture(path)]
    if name.endswith(".yaml"):
        return [load_yaml_fixture(path)]
    if name.endswith(".ttl"):
        return [load_turtle_fixture(path)]
    if name.endswith(".json"):
        return [load_metadata_fixture(path)]
    raise NotImplementedError(
        f"the fixture format of {name} is not supported (supported: .xml, .kg.json, .yaml, "
        ".ttl, .json); add a loader to tests/rules/rules_support.py and describe it in "
        "tests/fixtures/rules/README.md"
    )


def configuration_for(rule_id: str, extra: Mapping[str, Any] | None = None) -> Configuration:
    """The configuration of a fixture run: only the rule under test is on, plus the fixture's
    settings. Switching the others off keeps stand-in files (a graph without a model) from
    producing ``layer-skipped`` findings for rules that are not under test.
    """
    base = parse_configuration(dict(extra or {}), base_directory=ROOT)
    existing = base.rules.overrides.get(rule_id, RuleOverride())
    overrides = {
        other["id"]: RuleOverride(enabled=False)
        for other in catalogue_rules()
        if other["id"] != rule_id
    }
    overrides[rule_id] = replace(existing, enabled=True)
    return replace(base, rules=replace(base.rules, overrides=overrides))


# ------------------------------------------------------------------------------- sidecar


def sidecar_path(fixture: Path) -> Path:
    return fixture.with_name(fixture.name + ".expected.json")


def read_sidecar(fixture: Path, rule_id: str) -> list[dict[str, Any]]:
    """The expected findings of a fixture; the sidecar is validated strictly."""
    path = sidecar_path(fixture)
    assert path.is_file(), f"missing sidecar {path.relative_to(ROOT)}"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) == SIDECAR_KEYS, f"{path.name}: keys must be {sorted(SIDECAR_KEYS)}"
    assert data["ruleId"] == rule_id, f"{path.name}: ruleId must be {rule_id}"
    findings = data["findings"]
    assert isinstance(findings, list)
    for entry in findings:
        unknown = set(entry) - EXPECTED_FINDING_KEYS
        assert not unknown, f"{path.name}: unknown keys {sorted(unknown)}"
    return list(findings)


def location_json(finding: Finding) -> dict[str, Any]:
    return finding.location.to_json()


def compare_with_expected(
    rule_id: str, findings: Sequence[Finding], expected: Sequence[Mapping[str, Any]]
) -> None:
    """Assert count, locations, message fragments and evidence, in the engine's finding order."""
    actual = [f for f in findings if f.rule_id == rule_id]
    assert len(actual) == len(expected), (
        f"{rule_id}: expected {len(expected)} findings, got {len(actual)}: "
        + "; ".join(f"{location_json(f)} {f.message}" for f in actual)
    )
    for position, (finding, want) in enumerate(zip(actual, expected, strict=True), start=1):
        where = f"{rule_id} finding {position}"
        got = location_json(finding)
        for key in LOCATION_KEYS:
            if key in want:
                assert got.get(key) == want[key], f"{where}: location {key}"
        if "messageContains" in want:
            assert want["messageContains"] in finding.message, f"{where}: message"
        for key, value in want.get("evidence", {}).items():
            have = finding.evidence.get(key)
            assert (list(have) if isinstance(have, tuple) else have) == value, (
                f"{where}: evidence {key}"
            )


def skip_if_xsd_missing(rule: Mapping[str, Any]) -> None:
    """Skip an XML-schema-layer fixture test when the schema cache is empty, with the reason."""
    if rule["detection"]["layer"] == "xsd" and not xsd_cache_present():
        pytest.skip(f"Proteus schemas not in {XSD_CACHE}; run `make xsd`")


# --------------------------------------------------------------------------- engine tests


def fixture_files(*relative: str) -> list[FixtureFile]:
    """The analysed files of several rule fixtures, given as ``<rule>/<fixture file>``."""
    files: list[FixtureFile] = []
    for name in relative:
        files.extend(load_fixture(RULE_FIXTURES / name))
    return files


def report_for_findings(
    findings: Sequence[Finding],
    files: Sequence[FixtureFile],
    suppressed: Sequence[SuppressedFinding] = (),
) -> dict[str, Any]:
    """The findings report (as the findings JSON) for engine output."""
    records = [
        FileRecord(
            path=f.path,
            sha256=None,
            size_bytes=None,
            file_format="proteusXml",
            schema_version=None,
            dexpi_version=f.read.document.dexpi_version if f.read.document else None,
            reader_status=f.read.status,
            xsd=f.read.xsd.status,
            xsd_sha256=None,
            xsd_violation_count=len(f.read.xsd.violations),
            mapping_coverage=None,
        )
        for f in files
    ]
    return build_report(
        tool_version="0.0.0-test",
        catalogue_version=catalogue_version(),
        build_timestamp=None,
        config_hash="0" * 64,
        configuration={},
        files=records,
        findings=findings,
        suppressed=suppressed,
    )
