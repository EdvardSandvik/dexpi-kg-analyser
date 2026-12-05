"""Tests for scripts/extract_dexpi_tables.py on synthetic page text (no PDF needed)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "extract_dexpi_tables.py"


@pytest.fixture(scope="module")
def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("extract_dexpi_tables", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


PAGE_ODD = """DEXPI P&ID Specification 1.3

6.3.4 ParentStructure

Attribute (reference)
  Association type for the attribute ower: "is a part of"

6.3. IndustrialComplex                                                      89
"""
PAGE_EVEN = """DEXPI P&ID Specification 1.3
  Opposite association type: "is a collection including"

90                                                                  Chapter 6. Package
"""
PAGE_UNITS = """12.76. PressureAbsoluteUnit

 Name                       Symbol    UN Code   RDL Reference
 Bar                        bar       BAR       BAR
                                      http://data.posccaesar.org/rdl/RDS1
 PoundForcePerInchSquared   lbf/in2   PS        POUND FORCE
                                      http://data.posccaesar.org/rdl/RDS2
 Percent                    %         -         PERCENT

 12.76. PressureAbsoluteUnit                                               1164
"""
PAGE_URI = """http://sandbox.dexpi.org/rdl/Tempering
http://data.posccaesar.org/rdl/RDS2086
34082

7.1. Foo                                                                    11
"""


def test_printed_page(tool: ModuleType) -> None:
    assert tool.printed_page(PAGE_ODD, 0) == 89
    assert tool.printed_page(PAGE_EVEN, 0) == 90
    assert tool.printed_page("no footer", 4) == 5


def test_parse_associations_across_a_page_break(tool: ModuleType) -> None:
    found = tool.parse_associations([PAGE_ODD, PAGE_EVEN])
    assert found == {
        "6.3.4": {
            "type": "is a part of",
            "opposite": "is a collection including",
            "page": 89,
            "opposite_page": 90,
        }
    }


def test_parse_associations_errors(tool: ModuleType) -> None:
    with pytest.raises(ValueError, match="before any attribute"):
        tool.parse_associations(['  Association type for the attribute ower: "x"\n'])
    with pytest.raises(ValueError, match="no opposite"):
        tool.parse_associations(['6.3.4 A\n  Association type for the attribute ower: "x"\n'])
    with pytest.raises(ValueError, match="duplicate"):
        tool.parse_associations([PAGE_ODD + PAGE_EVEN + PAGE_ODD + PAGE_EVEN])


def test_parse_unit_tables(tool: ModuleType) -> None:
    tables = tool.parse_unit_tables([PAGE_UNITS])
    page, codes = tables["PressureAbsoluteUnit"]
    assert page == 1164
    assert codes["Bar"] == "BAR"
    assert codes["PoundForcePerInchSquared"] == "PS"
    assert codes["Percent"] == "-"


def test_apply_units(tool: ModuleType) -> None:
    lines = [
        "meta: 1\n",
        "units:\n",
        "  PressureAbsoluteUnit:\n",
        "    literals:\n",
        "    - {name: Bar, uri: 'http://x/1'}\n",
        "    source: SPEC13 12.76 p.1163\n",
        "other: 1\n",
    ]
    out = tool.apply_units(lines, {"PressureAbsoluteUnit": (1164, {"Bar": "BAR"})})
    text = "".join(out)
    assert "un_code: BAR}" in text
    assert "literals_page: 1164" in text


def test_check_uris(tool: ModuleType, capsys: pytest.CaptureFixture[str]) -> None:
    data = {
        "classes": {"A": {"component_class_uri": "http://sandbox.dexpi.org/rdl/Tempering1061"}},
        "enumerations": {"E": {"literals": [{"uri": "http://sandbox.dexpi.org/rdl/Tempering"}]}},
        "units": {"U": ["http://data.posccaesar.org/rdl/RDS208634082"]},
        "notes": ["http://ignored/"],
    }
    assert tool.check_uris(data, PAGE_URI) == 1
    assert "Tempering1061" in capsys.readouterr().out


def test_section_of(tool: ModuleType) -> None:
    assert tool.section_of("SPEC13 6.3.4 p.90") == "6.3.4"
    with pytest.raises(ValueError, match="no attribute section"):
        tool.section_of("SPEC13 6.3 p.90")


def _write_yaml(path: Path, with_types: bool) -> None:
    extra = (
        ', association_type: "is a part of", opposite_association_type: '
        '"is a collection including", association_type_page: 89, '
        "opposite_association_type_page: 90"
        if with_types
        else ""
    )
    path.write_text(
        "meta:\n  source_pdf_sha256: abc\n"
        "classes:\n  IndustrialComplex:\n    attributes:\n"
        "      ParentStructure: {category: reference, implementation: association, "
        f"source: SPEC13 6.3.4 p.89{extra}}}\n"
        "enumerations: {}\n"
        "units:\n  PressureAbsoluteUnit:\n    literals:\n"
        "    - {name: Bar, uri: 'http://data.posccaesar.org/rdl/RDS1', un_code: BAR}\n"
        "    source: SPEC13 12.76 p.1163\n    literals_page: 1164\n",
        encoding="utf-8",
    )


def test_main_check_and_apply(
    tool: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"pdf")
    monkeypatch.setattr(tool, "SPEC_DIR", tmp_path)
    monkeypatch.setattr(tool, "pdf_text_pages", lambda _p: [PAGE_ODD, PAGE_EVEN, PAGE_UNITS])
    target = tmp_path / "dexpi_1_3.yaml"
    _write_yaml(target, with_types=False)
    assert tool.main(["x", "check", "1.3", str(pdf)]) == 1
    assert tool.main(["x", "apply", "1.3", str(pdf)]) == 0
    assert tool.main(["x", "check", "1.3", str(pdf)]) == 0
    _write_yaml(target, with_types=True)
    assert tool.main(["x", "check", "1.3", str(pdf)]) == 0
    assert tool.main(["x"]) == 2
