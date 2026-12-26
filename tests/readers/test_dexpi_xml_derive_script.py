"""scripts/derive_dexpi_xml_tables.py: the derived DEXPI 2.0.1 data files of the reader."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest
from lxml import etree

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "derive_dexpi_xml_tables.py"
CACHE = ROOT / ".cache" / "dexpi-2.0.1"


@pytest.fixture(scope="module")
def tool() -> ModuleType:
    spec = importlib.util.spec_from_file_location("derive_dexpi_xml_tables", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


CORE = """<Model name="Core" uri="http://example.org/Core">
  <Package name="Pkg">
    <AbstractClass name="Base">
      <Data property="MetaData/rdl_uri"><String>http://example.org/rdl/Base</String></Data>
      <DataProperty name="Label" lower="0" upper="1">
        <DataTypeReference type="Builtin/String"/>
      </DataProperty>
    </AbstractClass>
    <ConcreteClass name="Thing" superTypes="/Pkg.Base">
      <CompositionProperty name="Parts" lower="0">
        <UnionClass>
          <ClassReference type="/Pkg.Thing"/><ClassReference type="Plant/X.Y"/>
        </UnionClass>
      </CompositionProperty>
      <ReferenceProperty name="Link" lower="1" upper="1">
        <ClassReference type="/Pkg.Base"/>
      </ReferenceProperty>
    </ConcreteClass>
    <Enumeration name="Colour">
      <EnumerationLiteral name="Red">
        <Data property="MetaData/rdl_uri"><String>http://example.org/rdl/Red</String></Data>
      </EnumerationLiteral>
      <EnumerationLiteral name="Blue"/>
    </Enumeration>
  </Package>
</Model>
"""


def test_derive_classes_on_a_small_model(tool: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "Core.xml"
    path.write_text(CORE, encoding="utf-8")
    table = tool.derive_classes([path])
    assert table["meta"]["models"] == {"Core": "http://example.org/Core"}
    assert table["meta"]["source_sha256"]["Core.xml"] == tool.sha256_of(path)
    base = table["classes"]["Core/Pkg.Base"]
    assert base["abstract"] is True
    assert base["rdl_uri"] == "http://example.org/rdl/Base"
    assert base["properties"]["Label"] == {
        "kind": "data",
        "types": ["Builtin/String"],
        "lower": 0,
        "upper": 1,
    }
    thing = table["classes"]["Core/Pkg.Thing"]
    assert thing["supers"] == ["Core/Pkg.Base"]
    assert thing["properties"]["Parts"]["types"] == ["Core/Pkg.Thing", "Plant/X.Y"]
    assert thing["properties"]["Parts"]["upper"] is None
    assert thing["properties"]["Link"]["kind"] == "reference"
    assert table["enumerations"]["Core/Pkg.Colour"] == {
        "Red": "http://example.org/rdl/Red",
        "Blue": None,
    }


DATATYPES = """<Model name="Core" uri="http://example.org/Core">
  <Package name="Q">
    <AbstractDataType name="Unit"/>
    <Enumeration name="LengthUnit" superTypes="/Q.Unit">
      <EnumerationLiteral name="Metre"/>
    </Enumeration>
    <AggregatedDataType name="Quantity">
      <DataTypeParameter name="UnitType">
        <DataTypeReference type="/Q.Unit"/>
      </DataTypeParameter>
      <DataProperty name="Unit" lower="1" upper="1">
        <DataTypeReference type="/Q.Quantity.UnitType"/>
      </DataProperty>
      <DataProperty name="Value" lower="1" upper="1">
        <DataTypeReference type="Builtin/Double"/>
      </DataProperty>
    </AggregatedDataType>
    <ConcreteClass name="Rod">
      <DataProperty name="Length" lower="0" upper="1">
        <UnionDataType>
          <DataTypeReference type="Builtin/Undefined"/>
          <BoundDataType>
            <DataTypeReference type="/Q.Quantity"/>
            <DataTypeBinding parameter="/Q.Quantity.UnitType">
              <DataTypeReference type="/Q.LengthUnit"/>
            </DataTypeBinding>
          </BoundDataType>
        </UnionDataType>
      </DataProperty>
    </ConcreteClass>
  </Package>
</Model>
"""


def test_derive_data_types_and_bindings(tool: ModuleType, tmp_path: Path) -> None:
    path = tmp_path / "Core.xml"
    path.write_text(DATATYPES, encoding="utf-8")
    table = tool.derive_classes([path])
    datatypes = table["datatypes"]
    assert datatypes["Builtin/Double"] == {"kind": "double", "supers": []}
    assert set(tool.BUILTIN_TYPES) <= set(datatypes)
    assert datatypes["Core/Q.Unit"] == {"kind": "abstract", "supers": []}
    assert datatypes["Core/Q.LengthUnit"] == {"kind": "enumeration", "supers": ["Core/Q.Unit"]}
    quantity = datatypes["Core/Q.Quantity"]
    assert quantity["kind"] == "aggregated"
    assert quantity["parameters"] == {"Core/Q.Quantity.UnitType": ["Core/Q.Unit"]}
    assert quantity["properties"]["Unit"]["types"] == ["Core/Q.Quantity.UnitType"]
    assert quantity["properties"]["Value"]["lower"] == 1
    length = table["classes"]["Core/Q.Rod"]["properties"]["Length"]
    assert length["types"] == ["Builtin/Undefined", "Core/Q.Quantity"]
    assert length["bindings"] == {"Core/Q.Quantity.UnitType": ["Core/Q.LengthUnit"]}
    assert table["enumerations"]["Core/Q.LengthUnit"] == {"Metre": None}


def test_expand_internal_entities(tool: ModuleType) -> None:
    text = (
        '<?xml version="1.0"?>\n<!DOCTYPE schema [\n<!ENTITY a "x">\n<!ENTITY b "&a;y">\n]>\n'
        '<schema pattern="&b;&lt;"/>'
    )
    assert (
        tool.expand_internal_entities(text) == '<?xml version="1.0"?>\n<schema pattern="xy&lt;"/>'
    )
    assert tool.expand_internal_entities("<schema/>") == "<schema/>"
    with pytest.raises(ValueError, match="undeclared"):
        tool.expand_internal_entities('<!DOCTYPE s [\n<!ENTITY a "&c;">\n]><s/>')
    with pytest.raises(ValueError, match="terminate"):
        tool.expand_internal_entities('<!DOCTYPE s [\n<!ENTITY a "x&a;">\n]><s/>')


def test_the_committed_schema_copy_is_the_expanded_vendored_schema(tool: ModuleType) -> None:
    vendored = tool.VENDORED_XSD.read_text(encoding="utf-8")
    assert tool.sha256_of(tool.VENDORED_XSD) == tool.XSD_SHA256
    assert tool.XSD_FILE.read_text(encoding="utf-8") == tool.expand_internal_entities(vendored)
    assert "<!DOCTYPE" not in tool.XSD_FILE.read_text(encoding="utf-8")
    etree.XMLSchema(etree.parse(str(tool.XSD_FILE)))  # compiles without entity expansion


def test_the_committed_class_table_names_its_sources(tool: ModuleType) -> None:
    table = json.loads(tool.CLASSES_FILE.read_text(encoding="utf-8"))
    assert table["meta"]["source_sha256"] == dict(tool.MODEL_SHA256)
    assert table["meta"]["dexpi_version"] == "2.0.1"


def test_missing_inputs_exit_2(
    tool: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert tool.main(["--models", str(tmp_path)]) == 2
    assert "missing input file" in capsys.readouterr().err


def test_hash_mismatch_exits_2(
    tool: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for name in tool.MODEL_SHA256:
        (tmp_path / name).write_text(CORE, encoding="utf-8")
    assert tool.main(["--models", str(tmp_path)]) == 2
    assert "differs from the pinned" in capsys.readouterr().err


def test_write_and_check(
    tool: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    models = tmp_path / "models"
    models.mkdir()
    hashes = {}
    for name in tool.MODEL_SHA256:
        path = models / name
        path.write_text(CORE.replace("Core", name.removesuffix(".xml")), encoding="utf-8")
        hashes[name] = tool.sha256_of(path)
    out = tmp_path / "out"
    monkeypatch.setattr(tool, "MODEL_SHA256", hashes)
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    monkeypatch.setattr(tool, "CLASSES_FILE", out / "classes.json")
    monkeypatch.setattr(tool, "XSD_FILE", out / "schema.xsd")
    assert tool.main(["--models", str(models), "--check"]) == 1
    assert "differs: out/classes.json" in capsys.readouterr().err
    assert tool.main(["--models", str(models)]) == 0
    assert "wrote out/schema.xsd" in capsys.readouterr().out
    assert tool.main(["--models", str(models), "--check"]) == 0


@pytest.mark.skipif(not (CACHE / "Plant.xml").is_file(), reason=f"model files not in {CACHE}")
def test_committed_files_are_up_to_date(tool: ModuleType) -> None:
    assert tool.main(["--models", str(CACHE), "--check"]) == 0
