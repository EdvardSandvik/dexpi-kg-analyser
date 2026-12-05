"""Findings attach to the nodes of the file's knowledge graph (FR-REP-007).

The engine fills ``location.iri`` once, in its mapping from a violation to a finding. The acceptance
test of FR-REP-007: every ``location.iri`` of a finding resolves to a node or edge of the graph of
the finding's file. The finding identifier must not depend on the attachment.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest
from rules_support import ROOT, XSD_CACHE, xsd_cache_present

from dexpi_kg.api import analyse
from dexpi_kg.config import Configuration, RulesConfig, XsdConfig
from dexpi_kg.export.findings import base_finding_id
from dexpi_kg.kg.graph import KnowledgeGraph, SourceIndex
from dexpi_kg.model.findings import FindingLocation
from dexpi_kg.rules.mapping import _PLANT_INFORMATION, attach_to_node

FIXTURES = ROOT / "tests" / "fixtures"
FOLDERS = ("public", "synthetic", "broken", "rules")

IRI_A = "https://w3id.org/dexpi-kg/id/a"
IRI_B = "https://w3id.org/dexpi-kg/id/b"
IRI_MODEL = "https://w3id.org/dexpi-kg/id/model"


def _index() -> SourceIndex:
    return SourceIndex(
        by_element_id={"E-1": (IRI_A,), "DUP": (IRI_A, IRI_B)},
        model_nodes=(IRI_MODEL,),
        by_xpath={
            "/PlantModel[1]": (IRI_MODEL, IRI_B),
            "/PlantModel[1]/Equipment[1]": (IRI_A,),
            "/PlantModel[1]/Pipe[1]": (IRI_B,),
        },
    )


def _where(**fields: object) -> FindingLocation:
    return FindingLocation(file="x.xml", **fields)  # type: ignore[arg-type]


def test_an_element_identifier_attaches() -> None:
    assert attach_to_node(_where(element_id="E-1"), _index()).iri == IRI_A


def test_an_existing_iri_is_kept() -> None:
    location = _where(element_id="E-1", iri=IRI_B)
    assert attach_to_node(location, _index()) is location


def test_an_xpath_attaches_when_the_identifier_is_missing_or_unknown() -> None:
    assert attach_to_node(_where(xpath="/PlantModel[1]/Pipe[1]"), _index()).iri == IRI_B
    both = _where(element_id="unknown", xpath="/PlantModel[1]/Pipe[1]")
    assert attach_to_node(both, _index()).iri == IRI_B


def test_an_xpath_below_a_node_attaches_to_the_nearest_ancestor_node() -> None:
    inside = _where(xpath="/PlantModel[1]/Equipment[1]/GenericAttributes[1]/GenericAttribute[2]")
    assert attach_to_node(inside, _index()).iri == IRI_A


def test_an_ambiguous_match_attaches_nothing() -> None:
    assert attach_to_node(_where(element_id="DUP"), _index()).iri is None
    # The ancestor walk stops at the first XPath that is a node, even when it is ambiguous.
    assert attach_to_node(_where(xpath="/PlantModel[1]/Other[1]"), _index()).iri is None


def test_a_duplicated_identifier_attaches_nothing_even_when_the_xpath_is_unique() -> None:
    location = _where(element_id="DUP", xpath="/PlantModel[1]/Pipe[1]")
    assert attach_to_node(location, _index()).iri is None


def test_an_identifier_that_disagrees_with_the_xpath_attaches_nothing() -> None:
    # E-1 is the equipment; the XPath names the pipe, which is a different element.
    location = _where(element_id="E-1", xpath="/PlantModel[1]/Pipe[1]")
    assert attach_to_node(location, _index()).iri is None


def test_an_identifier_that_agrees_with_the_xpath_or_an_ancestor_of_it_attaches() -> None:
    same = _where(element_id="E-1", xpath="/PlantModel[1]/Equipment[1]")
    assert attach_to_node(same, _index()).iri == IRI_A
    inside = _where(element_id="E-1", xpath="/PlantModel[1]/Equipment[1]/GenericAttributes[1]")
    assert attach_to_node(inside, _index()).iri == IRI_A


def test_plant_information_findings_attach_to_the_model_node() -> None:
    for xpath in (
        "/PlantModel[1]/PlantInformation[1]",
        "/PlantModel[1]/PlantInformation[1]/UnitsOfMeasure[1]",
        "/PlantModel[1]/PlantInformation[2]/Foo[3]/Bar[1]",
    ):
        assert attach_to_node(_where(xpath=xpath), _index()).iri == IRI_MODEL


def test_the_plant_information_rule_is_limited_to_its_subtree_and_to_one_model_node() -> None:
    for xpath in (
        "/PlantModel[1]",
        "/PlantModel[1]/PlantInformationExtra[1]",
        "/PlantModel[1]/Other[1]/PlantInformation[1]",
    ):
        assert attach_to_node(_where(xpath=xpath), _index()).iri is None
    two = replace(_index(), model_nodes=(IRI_A, IRI_B))
    assert attach_to_node(_where(xpath="/PlantModel[1]/PlantInformation[1]"), two).iri is None
    none = replace(_index(), model_nodes=())
    assert attach_to_node(_where(xpath="/PlantModel[1]/PlantInformation[1]"), none).iri is None


def test_a_node_found_by_xpath_wins_over_the_plant_information_rule() -> None:
    index = replace(
        _index(),
        by_xpath={**_index().by_xpath, "/PlantModel[1]/PlantInformation[1]": (IRI_A,)},
    )
    inside = _where(xpath="/PlantModel[1]/PlantInformation[1]/Units[1]")
    assert attach_to_node(inside, index).iri == IRI_A


def test_a_location_without_element_identifier_or_xpath_attaches_nothing() -> None:
    assert attach_to_node(_where(line=3), _index()).iri is None
    assert attach_to_node(_where(), _index()).iri is None


def test_the_finding_identifier_does_not_depend_on_the_iri() -> None:
    from dexpi_kg.model.findings import Finding

    def finding(location: FindingLocation) -> Finding:
        return Finding.reserved(
            "parse",
            title="t",
            message="m",
            severity="minor",
            location=location,
            rationale="r",
            fix_hint="h",
            evidence={},
        )

    for fields in ({"element_id": "E-1"}, {"xpath": "/PlantModel[1]"}, {"line": 4}):
        bare = _where(**fields)
        assert base_finding_id(finding(bare)) == base_finding_id(finding(replace(bare, iri=IRI_A)))


def _nearest_node_xpath(xpath: str, index: SourceIndex) -> str | None:
    """The nearest ancestor-or-self of ``xpath`` that is the ``sourceXpath`` of a node."""
    step = xpath
    while True:
        if index.by_xpath.get(step):
            return step
        if "/" not in step.lstrip("/"):
            return None
        step = step.rpartition("/")[0]


def _is_the_right_node(location: FindingLocation, graph: KnowledgeGraph) -> bool:
    """FR-REP-007: the attached node is the element the finding names.

    Strict, so that attaching to the model node or to the parent element is caught: the node is

    1. the node whose ``sourceElementId`` is the finding's ``elementId``; or else
    2. a node of the *nearest* ancestor-or-self of the finding's XPath that is the
       ``sourceXpath`` of a node (the engine attaches only when that node is unique; a rule may
       name one of several nodes there itself, as the model rules do for ``/PlantModel[1]``); or
       else
    3. the only ``DexpiModel`` node, for an XPath in the ``PlantInformation`` subtree that has no
       node of its own below ``/PlantModel[1]`` (the one exception, user decision of 2026-10-11).

    A rule that gave its own IRI and no element identifier or XPath is taken as it is.
    """
    assert location.iri is not None
    if location.element_id is None and location.xpath is None:
        return True
    provenance = graph.provenance(location.iri)
    if location.element_id is not None and provenance.get("sourceElementId") == location.element_id:
        return True
    xpath = location.xpath
    if xpath is None:
        return False
    index = graph.source_index()
    nearest = _nearest_node_xpath(xpath, index)
    if nearest is not None and location.iri in index.by_xpath[nearest]:
        return True
    return (
        _PLANT_INFORMATION.match(xpath) is not None
        and (nearest is None or not _PLANT_INFORMATION.match(nearest))
        and index.model_nodes == (location.iri,)
    )


@pytest.mark.skipif(not xsd_cache_present(), reason="the Proteus XSD cache is missing (make xsd)")
@pytest.mark.parametrize("folder", FOLDERS)
def test_every_finding_iri_resolves_to_an_element_of_the_graph_of_its_file(folder: str) -> None:
    """FR-REP-007: each ``location.iri`` is in the knowledge graph of the finding's file."""
    configuration = Configuration(
        rules=RulesConfig(pack="full"), xsd=XsdConfig(directory=Path(XSD_CACHE))
    )
    result = analyse(FIXTURES / folder, configuration, environ={})
    graphs = {analysed.path: analysed.graph for analysed in result.files}
    attached = 0
    for finding in result.findings:
        iri = finding.location.iri
        if iri is None:
            continue
        graph = graphs.get(finding.location.file)
        assert graph is not None, finding
        assert iri in graph, (finding.rule_id, finding.location)
        if iri in graph.nodes():
            assert _is_the_right_node(finding.location, graph), (finding.rule_id, finding.location)
        attached += 1
    if folder in ("public", "synthetic", "rules"):
        assert attached > 0


@pytest.mark.skipif(not xsd_cache_present(), reason="the Proteus XSD cache is missing (make xsd)")
def test_most_findings_of_the_synthetic_complete_plant_are_attached() -> None:
    configuration = Configuration(
        rules=RulesConfig(pack="full"), xsd=XsdConfig(directory=Path(XSD_CACHE))
    )
    result = analyse(
        FIXTURES / "synthetic" / "dexpi-1.4" / "complete-plant.xml", configuration, environ={}
    )
    own = [f for f in result.findings if f.location.file != "run:"]
    assert own
    for finding in own:
        if finding.location.element_id is not None:
            assert finding.location.iri is not None, finding.rule_id
