"""Follow-ups of the category A rules.

Version families of DEXPI-CONF-005, the unresolved connection end of DEXPI-CONF-022 with
reason ``ambiguousTag``, the one neutral table module, and the speed measures of DEXPI-CONF-020,
-028 and -029 (counted, not timed, so that a loaded machine cannot make them fail).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from rules_support import ROOT, RULE_FIXTURES, configuration_for, load_fixture_at, load_kg_fixture

from dexpi_kg.kg.graph import KnowledgeGraph
from dexpi_kg.model.findings import Finding
from dexpi_kg.rules import run_rules
from dexpi_kg.spec.tables import class_tables
from dexpi_kg.spec.version_family import same_version_family

IMPLEMENTATIONS = ROOT / "src" / "dexpi_kg" / "rules" / "implementations"


def fixture_text(rule: str, kind: str) -> str:
    return (RULE_FIXTURES / rule / f"{kind}.xml").read_text(encoding="utf-8")


def run(rule: str, text: str, tmp_path: Path) -> list[Finding]:
    path = tmp_path / "case.xml"
    path.write_text(text, encoding="utf-8")
    findings = run_rules([load_fixture_at(path, tmp_path)], configuration_for(rule))
    assert "internal-error" not in {f.rule_id for f in findings}
    return [f for f in findings if f.rule_id == rule]


# ------------------------------------------------------------- version families


@pytest.mark.parametrize(
    ("observed", "fixed", "same"),
    [
        # ApplicationVersion in a DEXPI 1.3 file
        ("1.3", "1.3", True),
        ("1.3.1", "1.3", True),
        ("1.3.10", "1.3", True),
        ("1.3.0", "1.3", True),
        ("1.30", "1.3", False),
        ("1.3a", "1.3", False),
        ("1.4", "1.3", False),
        ("", "1.3", False),
        (" 1.3", "1.3", False),
        ("1.3.", "1.3", False),
        ("1.3.1-rc1", "1.3", False),
        # SchemaVersion values
        ("4.1", "4.1", True),
        ("4.1.1", "4.1", True),
        ("4.10", "4.1", False),
        ("4.2", "4.1", False),
        # SchemaVersion in a DEXPI 1.4 file (the specification text fixes 4.2.0)
        ("4.2", "4.2.0", True),
        ("4.2.0", "4.2.0", True),
        ("4.2.1", "4.2.0", False),  # a further level of the fixed value 4.2.0 is not 4.2.0
        ("4.2.1", "4.2", True),
        ("4.3", "4.2.0", False),
        ("4.2", "4.2", True),
        ("4.2.0", "4.2", True),
        ("4", "4.2.0", False),
        # leading zeros are no version value
        ("1.03", "1.3", False),
        ("01.3", "1.3", False),
        ("4.01", "4.1", False),
        ("1.3", "1.03", False),
        # a trailing '.0' is equal only on the observed side's extension
        ("2.5", "2.0", False),
        ("2.0", "2.0", True),
        ("2", "2.0", True),
        ("2.0.1", "2.0", True),
        ("2.0.0", "2", True),
        ("2.1", "2", True),
    ],
)
def test_same_version_family_boundary_cases(observed: str, fixed: str, same: bool) -> None:
    assert same_version_family(observed, fixed) is same


@pytest.mark.parametrize(
    ("value", "fires"),
    [("1.3", False), ("1.3.1", False), ("1.3.10", False), ("1.30", True), ("1.3a", True),
     ("1.4", True), ("", True), ("1.03", True), ("01.3", True)],
)  # fmt: skip
def test_conf_005_in_a_dexpi_1_3_file(value: str, fires: bool, tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-005", "negative").replace(
        'ApplicationVersion="1.3.1"', f'ApplicationVersion="{value}"'
    )
    assert bool(run("DEXPI-CONF-005", text, tmp_path)) is fires


@pytest.mark.parametrize(
    ("value", "fires"), [("1.4", False), ("1.4.2", False), ("1.40", True), ("1.3", True)]
)
def test_conf_005_in_a_dexpi_1_4_file(value: str, fires: bool, tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-007", "negative").replace(
        'SchemaVersion="4.1.1"', 'SchemaVersion="4.2.0"'
    )
    text = text.replace('ApplicationVersion="1.3.1"', f'ApplicationVersion="{value}"')
    assert bool(run("DEXPI-CONF-005", text, tmp_path)) is fires


def test_the_withdrawn_known_deviations_are_gone_from_the_rule_module() -> None:
    source = (IMPLEMENTATIONS / "conformance_raw_xml.py").read_text(encoding="utf-8")
    for token in ("KD-1", "KD-2", "KD-5", "knownDeviation"):
        assert token not in source, token


# ---------------------------------------------------------------------------- DEXPI-CONF-022


def test_conf_022_reports_an_ambiguous_tag_with_its_own_message(tmp_path: Path) -> None:
    findings = run("DEXPI-CONF-022", fixture_text("DEXPI-CONF-022", "positive"), tmp_path)
    by_reason = {f.evidence["reason"]: f for f in findings}
    # The positive fixture also shows targetNotModelled.
    assert set(by_reason) == {"notFound", "ambiguousTag", "targetNotModelled"}
    assert "more than one element" in by_reason["ambiguousTag"].message
    assert "more than one element" not in by_reason["notFound"].message
    assert by_reason["ambiguousTag"].evidence["attribute"] == "ToID"


def test_conf_022_an_ambiguous_tag_is_not_reported_by_021_023_or_030(tmp_path: Path) -> None:
    text = fixture_text("DEXPI-CONF-022", "positive")
    for other in ("DEXPI-CONF-021", "DEXPI-CONF-023", "DEXPI-CONF-030"):
        assert run(other, text, tmp_path) == []


# ---------------------------------------------------------------------------- one table loader


def imported_modules(path: Path) -> set[str]:
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            found.add(node.module or "")
    return found


@pytest.mark.parametrize("module", ["conformance_raw_xml.py", "conformance_model.py"])
def test_the_rule_modules_share_the_neutral_table_module(module: str) -> None:
    path = IMPLEMENTATIONS / module
    imports = imported_modules(path)
    assert "dexpi_kg.spec.tables" in imports
    assert "yaml" not in imports  # no private loader of the tables
    assert "importlib" not in imports
    assert "importlib.resources" not in imports


def test_the_neutral_table_module_imports_no_reader_and_no_xml_library() -> None:
    path = ROOT / "src" / "dexpi_kg" / "spec" / "tables.py"
    for name in imported_modules(path):
        assert not name.startswith(("dexpi_kg.readers", "lxml", "xml")), name


def test_the_class_tables_answer_like_the_class_table_file() -> None:
    tables = class_tables("1.4")
    assert tables is class_tables("1.4")  # cached
    vessel = tables.by_pair[("Vessel", "http://data.posccaesar.org/rdl/RDS414674")]
    assert vessel == frozenset({"Vessel"})
    # An inherited attribute is found through the ancestors, and the answer is remembered.
    tag = [a for a in tables.attributes_of("Vessel") if a.get("xml_name")]
    assert tag
    first = tag[0]
    found = tables.class_attribute(frozenset({"Vessel"}), first["xml_name"], first["attribute_uri"])
    assert first in found
    assert (
        tables.class_attribute(frozenset({"Vessel"}), first["xml_name"], first["attribute_uri"])
        is found
    )
    assert tables.class_attribute(frozenset({"Vessel"}), "NoSuchAttribute", "x") == ()


# ---------------------------------------------------------------------------- speed


def count_edge_calls(monkeypatch: pytest.MonkeyPatch) -> list[str | None]:
    calls: list[str | None] = []
    original = KnowledgeGraph.edges

    def counting(self: KnowledgeGraph, type: str | None = None):  # type: ignore[no-untyped-def]
        calls.append(type)
        return original(self, type)

    monkeypatch.setattr(KnowledgeGraph, "edges", counting)
    return calls


@pytest.mark.parametrize("rule", ["DEXPI-CONF-025", "DEXPI-CONF-028", "DEXPI-CONF-029"])
def test_the_graph_rules_list_the_edges_of_the_graph_once(
    rule: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``KnowledgeGraph.edges`` builds and sorts all edges on each call: a call per relationship
    type was quadratic. A rule lists the edges once per graph (the three rules share the list)."""
    file = load_kg_fixture(RULE_FIXTURES / rule / "positive.kg.json")
    calls = count_edge_calls(monkeypatch)
    findings = run_rules([file], configuration_for(rule))
    assert [f for f in findings if f.rule_id == rule]
    assert calls.count(None) <= 1
    assert [call for call in calls if call is not None] == []


def test_the_cached_xpath_equals_the_canonical_xpath(tmp_path: Path) -> None:
    from dexpi_kg.rules.context import RawXmlAccess
    from dexpi_kg.rules.implementations.conformance_raw_xml import _Paths

    text = fixture_text("DEXPI-CONF-022", "positive").replace(
        "<Equipment ", "<!-- a comment between siblings --><Equipment ", 1
    )
    path = tmp_path / "paths.xml"
    path.write_text(text, encoding="utf-8")
    view = load_fixture_at(path, tmp_path).read.raw_xml
    assert view is not None
    raw = RawXmlAccess(view)  # type: ignore[arg-type]
    paths = _Paths()
    elements = list(view.tree.iter())  # type: ignore[union-attr]
    assert len(elements) > 30
    for element in elements:
        if isinstance(element.tag, str):
            assert paths.xpath_of(element) == raw.xpath_of(element)
