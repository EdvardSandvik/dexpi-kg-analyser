"""Knowledge graph exporters: Turtle, GraphML and Neo4j (decision records 0009, 0007).

FR-EXP-001 to FR-EXP-005 and FR-EXP-007, FR-KG-004, NFR-DET-001.
"""

from __future__ import annotations

import csv
import json
import os
import re
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import networkx as nx
import pytest
import rdflib
from graph_helpers import (
    COMPLETE_13,
    COMPLETE_14,
    GOLDEN,
    GOLDEN_CASES,
    LARGEST_PUBLIC,
    PUBLIC_A,
    ROOT,
    SCHEMA,
    STAMP,
    export_all,
    options,
    view_of,
    with_display_name,
)
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st
from rdflib.namespace import PROV, RDF

from dexpi_kg.export import (
    GRAPH_EXPORTERS,
    ExportOptions,
    OutputDirectoryError,
    UnsafePathError,
    check_output_directory,
    common,
    graphml,
    neo4j,
    prepare_output_directory,
    safe_write_text,
    turtle,
)
from dexpi_kg.export.turtle import is_valid_iri, rdf_view

FIXTURES_UNDER_TEST = [COMPLETE_13, COMPLETE_14, PUBLIC_A]
DKG = "https://w3id.org/dexpi-kg/def/"
ID = "https://w3id.org/dexpi-kg/id/"
EXTERNAL = (
    "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "http://www.w3.org/2000/01/rdf-schema#",
    "http://www.w3.org/2002/07/owl#",
    "http://www.w3.org/2001/XMLSchema#",
    "http://www.w3.org/ns/dcat#",
    "http://purl.org/dc/terms/",
    "http://www.w3.org/ns/prov#",
    "http://www.w3.org/2004/02/skos/core#",
    "https://spdx.org/licenses/",
)
HEADER = re.compile(
    r"^(iri:ID\(dataset\),:LABEL|:START_ID\(dataset\),:END_ID\(dataset\),:TYPE)"
    r"(,[a-z][A-Za-z0-9]*:(string|long|double|boolean))*$"
)


def read_turtle(path: Path) -> rdflib.Graph:
    graph = rdflib.Graph()
    graph.parse(path, format="turtle")
    return graph


def read_csv(path: Path) -> list[list[str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        return list(csv.reader(stream))


# ------------------------------------------------------------------------------------- Turtle


@pytest.mark.parametrize("fixture", FIXTURES_UNDER_TEST, ids=lambda p: p.stem)
def test_turtle_parses_and_triple_count_matches_view(fixture: Path, tmp_path: Path) -> None:
    view = view_of(fixture)
    (path,) = turtle.write(view, SCHEMA, tmp_path, options())
    graph = read_turtle(path)
    assert len(graph) == len(list(rdf_view(view, SCHEMA, options())))
    nodes = {n.iri for n in view.nodes}
    typed = {str(s) for s in graph.subjects(RDF.type, None)}
    assert nodes <= typed
    asserted = sum(
        1 for e in view.edges if (rdflib.URIRef(e.source), None, rdflib.URIRef(e.target)) in graph
    )
    assert asserted >= len(view.edges)
    reifiers = set(graph.subjects(RDF.type, RDF.Statement))
    assert {str(r) for r in reifiers} == {e.iri for e in view.edges}


def test_turtle_prefix_block_and_order(tmp_path: Path) -> None:
    (path,) = turtle.write(view_of(COMPLETE_14), SCHEMA, tmp_path, options())
    text = path.read_text(encoding="utf-8")
    prefixes = re.findall(r"^@prefix (\w+):", text, flags=re.M)
    assert prefixes == ["rdf", "rdfs", "owl", "xsd", "dcat", "dcterms", "prov", "skos", "dkg", "id"]
    subjects = [(s, p, o) for s, p, o in rdf_view(view_of(COMPLETE_14), SCHEMA, options())]
    order = [s for i, (s, _, _) in enumerate(subjects) if i == 0 or subjects[i - 1][0] != s]
    assert order == sorted(order)
    assert text.endswith("\n")
    assert "\r" not in text


def test_turtle_metadata_records(tmp_path: Path) -> None:
    view = view_of(COMPLETE_14, STAMP)
    (path,) = turtle.write(
        view, SCHEMA, tmp_path, options(timestamp=True, data_license="CC-BY-4.0")
    )
    graph = read_turtle(path)
    dataset = next(graph.subjects(RDF.type, rdflib.URIRef("http://www.w3.org/ns/dcat#Dataset")))
    licenses = {
        str(o) for o in graph.objects(dataset, rdflib.URIRef("http://purl.org/dc/terms/license"))
    }
    assert licenses == {"https://spdx.org/licenses/CC-BY-4.0"}
    builds = list(graph.subjects(RDF.type, PROV.Activity))
    assert len(builds) == 1
    assert [o.toPython() for o in graph.objects(builds[0], PROV.startedAtTime)] == [
        datetime(2026, 10, 8, 12, 0, 0, tzinfo=UTC)
    ]
    ontology = rdflib.URIRef(DKG)
    versions = [
        str(o)
        for o in graph.objects(ontology, rdflib.URIRef("http://www.w3.org/2002/07/owl#versionInfo"))
    ]
    assert versions == [SCHEMA.version]


def test_turtle_no_data_license_unless_configured(tmp_path: Path) -> None:
    (path,) = turtle.write(view_of(COMPLETE_14), SCHEMA, tmp_path, options())
    graph = read_turtle(path)
    dataset = next(graph.subjects(RDF.type, rdflib.URIRef("http://www.w3.org/ns/dcat#Dataset")))
    assert list(graph.objects(dataset, rdflib.URIRef("http://purl.org/dc/terms/license"))) == []


@pytest.mark.parametrize("fixture", FIXTURES_UNDER_TEST, ids=lambda p: p.stem)
def test_turtle_provenance_reachable_for_every_element(fixture: Path, tmp_path: Path) -> None:
    view = view_of(fixture, STAMP)
    (path,) = turtle.write(view, SCHEMA, tmp_path, options(timestamp=True))
    graph = read_turtle(path)
    term = lambda name: rdflib.URIRef(DKG + name)  # noqa: E731
    for record in (*view.nodes, *view.edges):
        subject = rdflib.URIRef(record.iri)
        expected = dict(record.provenance)
        for name in ("sourceXpath", "sourceElementId", "sourceElementType", "sourceLine"):
            found = [o.toPython() for o in graph.objects(subject, term(name))]
            assert found == ([expected[name]] if name in expected else []), (record.iri, name)
        (document,) = graph.objects(subject, term("sourceDocumentLink"))
        assert str(document) == expected["sourceDocumentLink"]
        assert [o.toPython() for o in graph.objects(document, term("sourceFile"))] == [
            expected["sourceFile"]
        ]
        assert [o.toPython() for o in graph.objects(document, term("dexpiVersion"))] == [
            expected["dexpiVersion"]
        ]
        (build,) = graph.objects(subject, PROV.wasGeneratedBy)
        assert [o.toPython() for o in graph.objects(build, PROV.startedAtTime)]
        (agent,) = graph.objects(build, PROV.wasAssociatedWith)
        assert [o.toPython() for o in graph.objects(agent, term("analyserVersion"))] == [
            expected["analyserVersion"]
        ]


@pytest.mark.parametrize("fixture", FIXTURES_UNDER_TEST, ids=lambda p: p.stem)
def test_every_iri_is_valid_and_in_a_declared_namespace(fixture: Path) -> None:
    view = view_of(fixture)
    for subject, predicate, obj in rdf_view(view, SCHEMA, options()):
        for term in (subject, predicate):
            iri = term[1:-1]
            assert is_valid_iri(iri), iri
            assert iri.startswith((DKG, ID, *EXTERNAL)) or iri == DKG, iri
        if obj.startswith("<"):
            assert is_valid_iri(obj[1:-1]), obj
            if "dexpi-kg" in obj:
                assert obj[1:-1].startswith((DKG, ID))
        else:
            datatype = re.search(r"\^\^<([^>]*)>$", obj)
            if datatype:
                assert datatype.group(1).startswith(EXTERNAL[3])


def test_invalid_iri_value_becomes_plain_literal() -> None:
    view = view_of(COMPLETE_14)
    node = next(n for n in view.nodes if any(k == "dexpiClassUri" for k, _ in n.properties))
    props = tuple((k, "not an iri" if k == "dexpiClassUri" else v) for k, v in node.properties)
    from dataclasses import replace

    changed = replace(
        view, nodes=tuple(replace(n, properties=props) if n is node else n for n in view.nodes)
    )
    triples = [t for t in rdf_view(changed, SCHEMA, options()) if t[0] == f"<{node.iri}>"]
    assert any(t[1] == f"<{DKG}dexpiClassUri>" and t[2] == '"not an iri"' for t in triples)


def test_confidence_is_written_with_three_decimals() -> None:
    from dataclasses import replace

    view = view_of(COMPLETE_14)
    edge = view.edges[0]
    changed = replace(
        view,
        edges=(
            replace(
                edge,
                properties=(*edge.properties, ("confidence", 750), ("derivationMethod", "test")),
            ),
            *view.edges[1:],
        ),
    )
    triples = list(rdf_view(changed, SCHEMA, options()))
    assert f"<{DKG}confidence>" in {p for _, p, _ in triples}
    assert (
        f"<{edge.iri}>",
        f"<{DKG}confidence>",
        '"0.750"^^<http://www.w3.org/2001/XMLSchema#decimal>',
    ) in triples
    assert common.decimal_text(5) == "0.005"
    assert common.decimal_text(1000) == "1.000"
    assert common.decimal_text(-250) == "-0.250"


# ------------------------------------------------------------------------------------ GraphML


@pytest.mark.parametrize("fixture", FIXTURES_UNDER_TEST, ids=lambda p: p.stem)
def test_graphml_loads_with_matching_counts_and_provenance(fixture: Path, tmp_path: Path) -> None:
    view = view_of(fixture, STAMP)
    (path,) = graphml.write(view, SCHEMA, tmp_path, options(timestamp=True))
    graph = nx.read_graphml(path)
    assert graph.number_of_nodes() == len(view.nodes)
    assert graph.number_of_edges() == len(view.edges)
    assert graph.graph["toolLicense"] == "Apache-2.0"
    assert graph.graph["kgSchemaVersion"] == SCHEMA.version
    assert json.loads(graph.graph["dexpiVersions"]) == common.dexpi_versions(view)
    assert graph.graph["buildTimestamp"] == STAMP
    for node in view.nodes:
        data = graph.nodes[node.iri]
        assert data["label"] == node.label
        for name, value in (*node.properties, *node.provenance):
            assert data[name] == value, (node.iri, name)
    by_id = {}
    for source, target, _key, data in graph.edges(keys=True, data=True):
        by_id[data["iri"]] = (source, target, data)
    assert set(by_id) == {e.iri for e in view.edges}
    for edge in view.edges:
        source, target, data = by_id[edge.iri]
        assert (source, target) == (edge.source, edge.target)
        assert data["type"] == edge.type
        for name, value in (*edge.properties, *edge.provenance):
            assert data[name] == value, (edge.iri, name)


def test_graphml_keys_are_declared_once_and_sorted(tmp_path: Path) -> None:
    (path,) = graphml.write(view_of(COMPLETE_14), SCHEMA, tmp_path, options())
    ids = re.findall(r'<key id="([^"]+)"', path.read_text(encoding="utf-8"))
    assert ids == sorted(ids)
    assert len(ids) == len(set(ids))
    text = path.read_text(encoding="utf-8")
    assert 'attr.name="genericAttributes"' in text
    assert "_json" not in text
    assert 'attr.name="sourceLine"' in text
    assert 'attr.type="long"' in text
    assert "directed=" not in text.replace('edgedefault="directed"', "")
    assert 'attr.name="buildTimestamp"' not in text


def test_graphml_replaces_illegal_xml_characters(tmp_path: Path) -> None:
    view = with_display_name(view_of(COMPLETE_14), "a\x00b\x0cc\ud7ffd\r\ne")
    (path,) = graphml.write(view, SCHEMA, tmp_path, options())
    graph = nx.read_graphml(path)
    assert graph.nodes[view.nodes[0].iri]["displayName"] == "a\ufffdb\ufffdc\ud7ffd\r\ne"
    text = path.read_text(encoding="utf-8")
    assert '<data key="g_replacedCharacters">2</data>' in text


# -------------------------------------------------------------------------------------- Neo4j


@pytest.mark.parametrize("fixture", FIXTURES_UNDER_TEST, ids=lambda p: p.stem)
def test_neo4j_csv_headers_counts_and_provenance(fixture: Path, tmp_path: Path) -> None:
    view = view_of(fixture, STAMP)
    paths = neo4j.write(view, SCHEMA, tmp_path, options(timestamp=True, data_license="CC0-1.0"))
    folder = tmp_path / "neo4j"
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["nodeCount"] == len(view.nodes)
    assert manifest["relationshipCount"] == len(view.edges)
    assert manifest["buildTimestamp"] == STAMP
    assert manifest["dataLicense"] == "CC0-1.0"
    assert manifest["toolLicense"] == "Apache-2.0"
    assert manifest["kgSchemaVersion"] == SCHEMA.version
    assert manifest["dexpiVersions"] == common.dexpi_versions(view)
    node_rows: dict[str, dict[str, str]] = {}
    edge_rows: list[dict[str, str]] = []
    for entry in manifest["files"]:
        rows = read_csv(folder / entry["path"])
        header, body = rows[0], rows[1:]
        assert HEADER.match(",".join(header)), header
        assert len(body) == entry["rows"]
        assert all(len(r) == len(header) for r in body)
        records = [dict(zip(header, r, strict=True)) for r in body]
        if entry["kind"] == "nodes":
            assert all(r[":LABEL"] == entry["label"] for r in records)
            for r in records:
                node_rows[r["iri:ID(dataset)"]] = r
        else:
            assert all(r[":TYPE"] == entry["type"] for r in records)
            edge_rows.extend(records)
    assert len(node_rows) == len(view.nodes)
    assert len(edge_rows) == len(view.edges)
    types = {"string": str, "long": int, "boolean": lambda s: s == "true", "double": float}
    for node in view.nodes:
        row = node_rows[node.iri]
        for name, value in (*node.properties, *node.provenance):
            if name == "iri":
                continue
            column = next(c for c in row if c.startswith(f"{name}:"))
            assert types[column.split(":")[1]](row[column]) == value, (node.iri, name)
    edges = {r[next(c for c in r if c.startswith("iri:"))]: r for r in edge_rows}
    for edge in view.edges:
        row = edges[edge.iri]
        assert (row[":START_ID(dataset)"], row[":END_ID(dataset)"], row[":TYPE"]) == (
            edge.source,
            edge.target,
            edge.type,
        )
        for name, value in edge.provenance:
            column = next(c for c in row if c.startswith(f"{name}:"))
            assert types[column.split(":")[1]](row[column]) == value
    names = [p.name for p in paths]
    assert names[-3:] == ["import.sh", "README.txt", "manifest.json"]
    script = (folder / "import.sh").read_text(encoding="utf-8")
    assert "neo4j-admin database import full" in script
    assert script.count("--nodes=") == sum(e["kind"] == "nodes" for e in manifest["files"])


@pytest.mark.skipif(sys.platform == "win32", reason="import.sh needs a POSIX shell")
def test_neo4j_import_script_writes_its_report_outside_the_export_folder(tmp_path: Path) -> None:
    """The Neo4j user may lack write access to the export folder (seen on Neo4j 5.26.35)."""
    neo4j.write(view_of(COMPLETE_14), SCHEMA, tmp_path, options())
    folder = tmp_path / "neo4j"
    before = sorted(p.name for p in folder.iterdir())
    binaries = tmp_path / "bin"
    binaries.mkdir()
    fake = binaries / "neo4j-admin"
    fake.write_text('#!/bin/sh\nprintf "%s\\n" "$@"\n', encoding="utf-8")
    fake.chmod(0o755)
    reports = tmp_path / "temporary files"
    reports.mkdir()
    env = {**os.environ, "PATH": f"{binaries}{os.pathsep}{os.environ['PATH']}"}
    env["TMPDIR"] = str(reports)
    done = subprocess.run(
        ["sh", str(folder / "import.sh"), "plant"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    arguments = done.stdout.splitlines()
    assert arguments[1:5] == ["database", "import", "full", "plant"]
    report = next(a for a in arguments if a.startswith("--report-file=")).partition("=")[2]
    assert Path(report).parent == reports
    assert arguments[0] == f"Import report: {report}"
    assert sorted(p.name for p in folder.iterdir()) == before


def test_neo4j_quotes_and_special_characters_round_trip(tmp_path: Path) -> None:
    text = 'say "hi",\nnew line\r\nand\ttab, \u2028 \x00'
    view = with_display_name(view_of(COMPLETE_14), text)
    neo4j.write(view, SCHEMA, tmp_path, options())
    label = view.nodes[0].label
    rows = read_csv(tmp_path / "neo4j" / f"nodes_{label}.csv")
    header = rows[0]
    column = header.index("displayName:string")
    first = next(r for r in rows[1:] if r[0] == view.nodes[0].iri)
    assert first[column] == text.replace("\x00", "\ufffd")
    manifest = json.loads((tmp_path / "neo4j" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["replacedCharacters"] == 1


# ------------------------------------------------------------------------- timestamp and runs


@pytest.mark.parametrize("fixture", [COMPLETE_14, PUBLIC_A], ids=lambda p: p.stem)
def test_no_timestamp_anywhere_when_switched_off(fixture: Path, tmp_path: Path) -> None:
    view = view_of(fixture, STAMP)  # the view carries a timestamp; the option removes it
    export_all(view, tmp_path, options(timestamp=False))
    for path in sorted(p for p in tmp_path.rglob("*") if p.is_file()):
        content = path.read_text(encoding="utf-8")
        assert STAMP not in content, path
        assert "buildTimestamp" not in content, path
        assert "startedAtTime" not in content, path


def test_timestamp_written_everywhere_when_on(tmp_path: Path) -> None:
    view = view_of(COMPLETE_14, STAMP)
    export_all(view, tmp_path, options(timestamp=True))
    assert f'"{STAMP}"^^xsd:dateTime' in (tmp_path / "kg.ttl").read_text(encoding="utf-8")
    text = (tmp_path / "kg.graphml").read_text(encoding="utf-8")
    assert text.count(f">{STAMP}<") == len(view.nodes) + len(view.edges) + 1
    assert text.count("buildTimestamp") >= 1
    header = (tmp_path / "neo4j" / "nodes_Nozzle.csv").read_text(encoding="utf-8").splitlines()[0]
    assert "buildTimestamp:string" in header


def test_two_runs_are_byte_identical(tmp_path: Path) -> None:
    for fixture in (COMPLETE_14, PUBLIC_A):
        first, second = tmp_path / "a", tmp_path / "b"
        export_all(view_of(fixture), first, options())
        export_all(view_of(fixture), second, options())
        files = sorted(p.relative_to(first) for p in first.rglob("*") if p.is_file())
        assert files == sorted(p.relative_to(second) for p in second.rglob("*") if p.is_file())
        for name in files:
            assert (first / name).read_bytes() == (second / name).read_bytes()


def test_output_does_not_depend_on_hash_seed(tmp_path: Path) -> None:
    code = (
        "import sys, hashlib, tempfile; sys.path.insert(0, sys.argv[1]);"
        "from pathlib import Path; from graph_helpers import *;"
        "d = Path(tempfile.mkdtemp()); export_all(view_of(COMPLETE_14), d, options());"
        "h = hashlib.sha256();"
        "[h.update(p.read_bytes()) for p in sorted(d.rglob('*')) if p.is_file()];"
        "print(h.hexdigest())"
    )
    digests = set()
    for seed in ("0", "1234"):
        env = {**os.environ, "PYTHONHASHSEED": seed}
        done = subprocess.run(
            [sys.executable, "-c", code, str(Path(__file__).parent)],
            capture_output=True,
            text=True,
            env=env,
            check=True,
            cwd=ROOT,
        )
        digests.add(done.stdout.strip())
    assert len(digests) == 1


def test_exporters_registered_in_fixed_order() -> None:
    assert [name for name, _ in GRAPH_EXPORTERS] == ["turtle", "graphml", "neo4j"]


def test_options_namespaces() -> None:
    opts = ExportOptions(base_iri="https://example.org/x")
    assert opts.term_namespace == "https://example.org/x/def/"
    assert opts.instance_namespace == "https://example.org/x/id/"


# ---------------------------------------------------------------------------------- safe write


def test_safe_write_text_writes_utf8_with_newlines(tmp_path: Path) -> None:
    path = safe_write_text(tmp_path, "sub/dir/a.txt", "caf\u00e9\nline\r")
    assert path == tmp_path / "sub" / "dir" / "a.txt"
    assert path.read_bytes() == "caf\u00e9\nline\r".encode()
    safe_write_text(tmp_path, "sub/dir/a.txt", "again")
    assert path.read_text(encoding="utf-8") == "again"
    assert [p.name for p in path.parent.iterdir()] == ["a.txt"]


@pytest.mark.parametrize(
    "name", ["../x", "a/../../x", "/etc/x", "", "..", "a\\b", "C:/x", "a\x00b", "."]
)
def test_safe_write_text_refuses_unsafe_names(tmp_path: Path, name: str) -> None:
    with pytest.raises(UnsafePathError):
        safe_write_text(tmp_path / "out", name, "x")
    assert not any(tmp_path.parent.glob("x"))


def test_safe_write_text_refuses_symlink_escape(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    out = tmp_path / "out"
    out.mkdir()
    (out / "link").symlink_to(outside, target_is_directory=True)
    with pytest.raises(UnsafePathError):
        safe_write_text(out, "link/x.txt", "x")
    (out / "file").symlink_to(outside / "target.txt")
    with pytest.raises(UnsafePathError):
        safe_write_text(out, "file", "x")
    assert list(outside.iterdir()) == []


# ------------------------------------------------------------------------------------ awkward

TEXT = st.text(
    alphabet=st.characters(blacklist_categories=("Cs",)), min_size=1, max_size=40
).filter(lambda s: s.strip() == s and "\x00" not in s)


@settings(
    max_examples=60, suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None
)
@given(text=TEXT)
def test_awkward_strings_round_trip_in_every_format(
    text: str, tmp_path_factory: pytest.TempPathFactory
) -> None:
    out = tmp_path_factory.mktemp("awkward")
    view = with_display_name(view_of(COMPLETE_14), text)
    export_all(view, out, options())
    iri = view.nodes[0].iri
    graph = read_turtle(out / "kg.ttl")
    labels = [str(o) for o in graph.objects(rdflib.URIRef(iri), rdflib.RDFS.label)]
    assert labels == [text]
    xml_text = common.Counter().clean_xml(text)
    loaded = nx.read_graphml(out / "kg.graphml")
    assert loaded.nodes[iri]["displayName"] == xml_text
    label = view.nodes[0].label
    rows = read_csv(out / "neo4j" / f"nodes_{label}.csv")
    column = rows[0].index("displayName:string")
    assert next(r for r in rows[1:] if r[0] == iri)[column] == text


# ------------------------------------------------------------------------------------- golden


def _golden_files(view_path: Path, out: Path) -> dict[str, bytes]:
    export_all(view_of(view_path), out, options())
    return {
        p.relative_to(out).as_posix(): p.read_bytes() for p in sorted(out.rglob("*")) if p.is_file()
    }


@pytest.mark.parametrize("case", sorted(GOLDEN_CASES))
def test_golden_outputs(case: str, tmp_path: Path) -> None:
    produced = _golden_files(GOLDEN_CASES[case], tmp_path)
    folder = GOLDEN / case
    if os.environ.get("UPDATE_GOLDEN") == "1":
        for name, data in produced.items():
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
    expected = {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }
    assert sorted(produced) == sorted(expected)
    for name in produced:
        assert produced[name] == expected[name], f"{case}/{name} differs (UPDATE_GOLDEN=1 to renew)"


def test_largest_public_example_exports(tmp_path: Path) -> None:
    view = view_of(LARGEST_PUBLIC)
    export_all(view, tmp_path, options())
    sizes = {
        p.relative_to(tmp_path).as_posix(): p.stat().st_size
        for p in tmp_path.rglob("*")
        if p.is_file()
    }
    assert sizes["kg.ttl"] > 0
    assert sizes["kg.graphml"] > 0


def test_safe_write_checks_containment_before_creating_any_folder(tmp_path: Path) -> None:
    """Nothing is created behind a symbolic link that leaves the folder."""
    out = tmp_path / "out"
    outside = tmp_path / "outside"
    out.mkdir()
    outside.mkdir()
    try:
        (out / "link").symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("symbolic links are not available")
    with pytest.raises(UnsafePathError):
        safe_write_text(out, "link/new/deeper/x.txt", "x")
    with pytest.raises(UnsafePathError):
        prepare_output_directory(out, "link/new")
    assert list(outside.rglob("*")) == []


def test_prepare_output_directory_refuses_a_file(tmp_path: Path) -> None:
    target = tmp_path / "file"
    target.write_text("x", encoding="utf-8")
    with pytest.raises(OutputDirectoryError):
        prepare_output_directory(target)
    with pytest.raises(OutputDirectoryError):
        check_output_directory(target / "sub")
