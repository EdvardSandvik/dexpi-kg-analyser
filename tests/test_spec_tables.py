"""Structure tests for the DEXPI class tables.

These tests read only the YAML files. ``scripts/extract_dexpi_tables.py check`` compares the YAML
with the specification PDF and needs the PDF.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml

from dexpi_kg.spec.tables import canonical_rdl_address, same_rdl_address

SPEC_DIR = Path(__file__).resolve().parent.parent / "src" / "dexpi_kg" / "spec"
VERSIONS = ["1_3", "1_4"]
URI_RE = re.compile(r"^https?://[^ ]+$")
PAGE_RE = re.compile(r"\bp\.(\d+)")


def _load(version: str) -> dict[str, Any]:
    data = yaml.safe_load((SPEC_DIR / f"dexpi_{version}.yaml").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _association_attributes(data: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    return [
        (cname, aname, a)
        for cname, c in data["classes"].items()
        for aname, a in c.get("attributes", {}).items()
        if a.get("implementation") == "association"
    ]


@pytest.mark.parametrize("version", VERSIONS)
def test_every_class_has_a_source(version: str) -> None:
    for name, cls in _load(version)["classes"].items():
        assert cls.get("source"), name


@pytest.mark.parametrize("version", VERSIONS)
def test_every_association_attribute_has_both_types(version: str) -> None:
    entries = _association_attributes(_load(version))
    assert entries
    for cname, aname, a in entries:
        assert a.get("association_type"), f"{cname}.{aname}"
        assert a.get("opposite_association_type"), f"{cname}.{aname}"
        assert isinstance(a.get("association_type_page"), int), f"{cname}.{aname}"


def test_association_counts() -> None:
    assert len(_association_attributes(_load("1_3"))) == 38
    assert len(_association_attributes(_load("1_4"))) == 43


@pytest.mark.parametrize("version", VERSIONS)
def test_association_lookup_keyed_by_owner_and_attribute(version: str) -> None:
    """(owner class, attribute name) is unique by construction; (owner class, type) is not."""
    entries = _association_attributes(_load(version))
    by_type: dict[tuple[str, str], list[str]] = {}
    for cname, aname, a in entries:
        by_type.setdefault((cname, a["association_type"]), []).append(aname)
    assert by_type[("Vessel", "is the location of")] == ["Agitator", "ColumnSections"]


@pytest.mark.parametrize("version", VERSIONS)
def test_uris_are_well_formed_and_carry_no_page_number(version: str) -> None:
    data = _load(version)
    uris: list[tuple[str, str]] = []

    def walk(o: object, where: str, source: str) -> None:
        if isinstance(o, dict):
            src = str(o.get("source", source))
            for k, v in o.items():
                walk(v, f"{where}.{k}", src)
        elif isinstance(o, list):
            for v in o:
                walk(v, where, source)
        elif isinstance(o, str) and o.startswith(("http://", "https://")):
            uris.append((o, source))

    for key in ("classes", "enumerations", "units"):
        walk(data[key], key, "")
    assert len(uris) > 500
    for uri, _ in uris:
        assert URI_RE.match(uri), uri
    tempering = [u for u, _ in uris if "Tempering" in u]
    assert tempering == ["http://sandbox.dexpi.org/rdl/Tempering"]


@pytest.mark.parametrize("version", VERSIONS)
def test_unit_codes_and_pages(version: str) -> None:
    units = _load(version)["units"]
    assert len(units) == 17
    for name, u in units.items():
        assert isinstance(u.get("literals_page"), int), name
    by_name = {lit["name"]: lit for u in units.values() for lit in u["literals"]}
    expected = {
        "Micrometre": "4H",
        "PoundMassPerHour": "4U",
        "PoundForcePerInchSquared": "PS",
        "FootCubedPerHour": "2K",
        "FootCubedPerMinute": "2L",
    }
    for lit, code in expected.items():
        assert by_name[lit]["un_code"] == code


@pytest.mark.parametrize("version", VERSIONS)
def test_truncated_uri_is_unverified(version: str) -> None:
    lits = _load(version)["enumerations"]["SignalConveyingTypeClassification"]["literals"]
    lit = next(x for x in lits if x["name"] == "ConductedRadiationSignalConveying")
    assert lit["basis"] == "UNVERIFIED"


@pytest.mark.parametrize("version", VERSIONS)
def test_pdf_hash_recorded(version: str) -> None:
    meta = _load(version)["meta"]
    assert re.fullmatch(r"[0-9a-f]{64}", meta["source_pdf_sha256"])


@pytest.mark.parametrize("version", ["1.3", "1.4"])
def test_the_reader_and_the_rules_share_one_parse_of_the_tables(version: str) -> None:
    """One loader: the reader's index is built on the rules' parsed data."""
    from dexpi_kg.readers.proteus.spec_tables import load_spec_tables
    from dexpi_kg.spec.tables import class_tables, load_spec_data

    data = load_spec_data(version)
    assert load_spec_tables(version).classes is data["classes"]
    assert class_tables(version).classes is data["classes"]


# --- The reference data library host forms ---------------

DATA_HOST_ADDRESS = "http://data.posccaesar.org/rdl/RDS414674"


@pytest.mark.parametrize(
    ("uri", "expected"),
    [
        ("http://posccaesar.org/rdl/RDS414674", "http://data.posccaesar.org/rdl/RDS414674"),
        ("http://data.posccaesar.org/rdl/RDS414674", "http://data.posccaesar.org/rdl/RDS414674"),
        # Everything else is returned unchanged.
        ("https://posccaesar.org/rdl/RDS414674", "https://posccaesar.org/rdl/RDS414674"),
        ("http://posccaesar.org/other/RDS414674", "http://posccaesar.org/other/RDS414674"),
        ("http://sandbox.dexpi.org/rdl/Tank", "http://sandbox.dexpi.org/rdl/Tank"),
        ("", ""),
    ],
)
def test_canonical_rdl_address(uri: str, expected: str) -> None:
    assert canonical_rdl_address(uri) == expected


@pytest.mark.parametrize(
    ("first", "second", "same"),
    [
        # The short host and the data host with the same path are one address.
        ("http://posccaesar.org/rdl/RDS414674", "http://data.posccaesar.org/rdl/RDS414674", True),
        ("http://data.posccaesar.org/rdl/RDS414674", "http://posccaesar.org/rdl/RDS414674", True),
        ("http://posccaesar.org/rdl/RDS414674", "http://posccaesar.org/rdl/RDS414674", True),
        # https is a different address.
        ("https://posccaesar.org/rdl/RDS414674", DATA_HOST_ADDRESS, False),
        ("https://data.posccaesar.org/rdl/RDS414674", DATA_HOST_ADDRESS, False),
        # Another path is a different address.
        ("http://posccaesar.org/other/RDS414674", DATA_HOST_ADDRESS, False),
        # Another identifier is a different address.
        ("http://posccaesar.org/rdl/RDS414675", DATA_HOST_ADDRESS, False),
        # A missing address equals only a missing address.
        (None, None, True),
        (None, DATA_HOST_ADDRESS, False),
        ("http://posccaesar.org/rdl/RDS414674", None, False),
    ],
)
def test_same_rdl_address(first: str | None, second: str | None, same: bool) -> None:
    assert same_rdl_address(first, second) is same
