"""Imported extension models of DEXPI XML files (decision record 0003, amendment, R-17)."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from lxml import etree

from conftest import FIXTURES, context_for
from dexpi_kg.model import ReaderContext, ReadResult
from dexpi_kg.model.entities import Equipment, PipingComponent
from dexpi_kg.readers import read_file
from dexpi_kg.readers.dexpi_xml.classes import load_class_model
from dexpi_kg.readers.dexpi_xml.imports import known_model, load_imports, local_target
from dexpi_kg.readers.elementlines import ElementLines

FOLDER = FIXTURES / "synthetic-dexpi-2.0" / "extension"
PLANT = FOLDER / "plant.xml"
EXTENSION = FOLDER / "plant.ext.xml"
PLANT_TEXT = PLANT.read_text(encoding="utf-8")
IMPORT = '<Import prefix="X" source="plant.ext.xml"/>'


def entity(result: ReadResult, key: str) -> object:
    assert result.model is not None
    return next(e for e in result.model.entities if e.key.value == key)


@pytest.fixture(scope="module")
def plant() -> ReadResult:
    return read_file(PLANT, context_for(PLANT))


def test_extension_classes_take_the_kind_of_their_supertype(plant: ReadResult) -> None:
    assert plant.status == "ok"
    assert plant.findings == ()
    assert "X/CustomEquipment" not in plant.mapping_coverage
    custom = entity(plant, "id:Custom1")
    assert isinstance(custom, Equipment)
    assert (custom.dexpi_class, custom.tag_name) == ("CustomEquipment", "X-1")
    assert custom.dexpi_class_uri is None
    assert [k.value for k in custom.nozzles] == ["id:Nozzle3"]
    fitting = entity(plant, "id:Fitting1")  # through an abstract class of the extension
    assert isinstance(fitting, PipingComponent)
    assert fitting.dexpi_class == "CustomFitting"
    (code,) = fitting.generic_attributes
    assert (code.name, code.set_name, code.value) == ("FittingCode", "DexpiAttributes", "F7")
    assert plant.model is not None
    assert plant.model.integrity_problems() == []


def test_class_extension_properties(plant: ReadResult) -> None:
    valve = entity(plant, "id:GlobeValve1")
    assert isinstance(valve, PipingComponent)
    part = next(a for a in valve.generic_attributes if a.value == "A")
    assert (part.name, part.set_name) == ("part1", "X/GlobeValve_X")
    (association,) = valve.associations
    assert association.association_type == "X/GlobeValve_X.Neighbour"
    assert association.dexpi_attribute is None


def test_the_shared_class_model_is_not_changed(plant: ReadResult) -> None:
    assert plant.status == "ok"
    model = load_class_model()
    assert not model.has_class("X/CustomEquipment")
    assert model.extension_properties == {}
    assert model.extended({}, {}) is model


def read_variant(tmp_path: Path, source: str, *, copy: bool = True) -> ReadResult:
    folder = tmp_path / "in"
    folder.mkdir(exist_ok=True)
    if copy:
        shutil.copy(EXTENSION, folder / "plant.ext.xml")
    path = folder / "plant.xml"
    path.write_text(PLANT_TEXT.replace(IMPORT, f'<Import prefix="X" source="{source}"/>'), "utf-8")
    return read_file(path, context_for(path))


@pytest.mark.parametrize(
    ("source", "cause"),
    [
        ("absent.ext.xml", "missing"),
        ("../plant.ext.xml", "outsideFolder"),
        ("/etc/plant.ext.xml", "outsideFolder"),
        ("sub\\plant.ext.xml", "outsideFolder"),
        ("https://example.org/plant.ext.xml", "remote"),
        ("file:///etc/plant.ext.xml", "remote"),
        (".", "outsideFolder"),
    ],
)
def test_unread_import_keeps_r14_and_reports(tmp_path: Path, source: str, cause: str) -> None:
    result = read_variant(tmp_path, source)
    assert result.status == "partial"
    (finding,) = result.findings
    assert finding.rule_id == "parse"
    assert finding.severity == "important"
    assert dict(finding.evidence) == {
        "reason": "importNotRead",
        "source": source,
        "prefix": "X",
        "cause": cause,
    }
    assert finding.location.line is not None
    assert result.mapping_coverage["X/CustomEquipment"] == 1  # unmapped, as before (R-14)


def test_escape_through_a_symbolic_link(tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    shutil.copy(EXTENSION, outside / "plant.ext.xml")
    folder = tmp_path / "in"
    folder.mkdir()
    (folder / "link.ext.xml").symlink_to(outside / "plant.ext.xml")
    result = read_variant(tmp_path, "link.ext.xml", copy=False)
    assert result.findings[0].evidence["cause"] == "outsideFolder"


@pytest.mark.parametrize(
    ("content", "cause"),
    [
        ("<Model><Object", "notReadable"),
        ("<Plant/>", "notAModel"),
        (
            "<Model><Package><Package><Package/></Package></Package></Model>",
            "tooDeep",
        ),
    ],
)
def test_unreadable_import_files(tmp_path: Path, content: str, cause: str) -> None:
    folder = tmp_path / "in"
    folder.mkdir()
    (folder / "plant.ext.xml").write_text(content, encoding="utf-8")
    path = folder / "plant.xml"
    path.write_text(PLANT_TEXT, encoding="utf-8")
    result = read_file(path, context_for(path, max_depth=3 if cause == "tooDeep" else None))
    causes = [
        f.evidence.get("cause")
        for f in result.findings
        if f.evidence.get("reason") == "importNotRead"
    ]
    assert causes == [cause]


def test_size_limit_and_missing_prefix(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    folder.mkdir()
    shutil.copy(EXTENSION, folder / "plant.ext.xml")
    path = folder / "plant.xml"
    path.write_text(PLANT_TEXT, encoding="utf-8")
    limit = EXTENSION.stat().st_size - 1
    context = ReaderContext(document_key="p", source_file="p", max_file_bytes=limit)
    root = etree.parse(str(path)).getroot()
    small = load_imports(path, root, load_class_model(), context, ElementLines(None))
    assert [f.evidence["cause"] for f in small.findings] == ["tooLarge"]
    assert small.read == []
    path.write_text(PLANT_TEXT.replace(IMPORT, '<Import source="plant.ext.xml"/>'), "utf-8")
    bare = read_file(path, context_for(path))
    assert [f.evidence["cause"] for f in bare.findings] == ["noPrefix"]


def test_known_models_and_targets(tmp_path: Path) -> None:
    assert known_model("https://data.dexpi.org/models/2.0.1/Plant.xml") == "Plant"
    assert known_model(" https://data.dexpi.org/models/2.0/Core.xml") == "Core"
    assert known_model("https://data.dexpi.org/meta/1.0.0/Builtin") == "Builtin"
    assert known_model("https://example.org/models/2.0.1/Plant.xml") is None
    target, refused = local_target("a/b.xml", tmp_path)
    assert (target, refused) == ((tmp_path / "a" / "b.xml").resolve(), None)
    assert local_target("", tmp_path) == (None, "outsideFolder")
