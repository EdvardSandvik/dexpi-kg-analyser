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
from dexpi_kg.readers.dexpi_xml import imports as imports_module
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


# ------------------------------------------------------------ R-18: imported models as inputs


def _folder_with(tmp_path: Path, plant_text: str = PLANT_TEXT) -> Path:
    folder = tmp_path / "in"
    folder.mkdir()
    (folder / "plant.xml").write_text(plant_text, encoding="utf-8")
    shutil.copy(EXTENSION, folder / "plant.ext.xml")
    return folder


def test_an_imported_model_file_is_found_with_its_importer(tmp_path: Path) -> None:
    from dexpi_kg.readers.dexpi_xml.imports import imported_model_files

    folder = _folder_with(tmp_path)
    paths = [folder / "plant.ext.xml", folder / "plant.xml"]
    found = imported_model_files(paths, max_file_bytes=10_000_000)
    assert found == {folder / "plant.ext.xml": (folder / "plant.xml",)}


def test_a_model_file_that_no_input_imports_is_not_skipped(tmp_path: Path) -> None:
    from dexpi_kg.readers.dexpi_xml.imports import imported_model_files

    folder = _folder_with(tmp_path, PLANT_TEXT.replace(IMPORT, ""))
    paths = [folder / "plant.ext.xml", folder / "plant.xml"]
    assert imported_model_files(paths, max_file_bytes=10_000_000) == {}


@pytest.mark.parametrize(
    "source",
    [
        "https://example.org/plant.ext.xml",
        "../in/plant.ext.xml/../../plant.ext.xml",
        "/plant.ext.xml",
    ],
)
def test_only_a_local_import_inside_the_folder_counts(tmp_path: Path, source: str) -> None:
    from dexpi_kg.readers.dexpi_xml.imports import imported_model_files

    other = f'<Import prefix="X" source="{source}"/>'
    folder = _folder_with(tmp_path, PLANT_TEXT.replace(IMPORT, other))
    paths = [folder / "plant.ext.xml", folder / "plant.xml"]
    assert imported_model_files(paths, max_file_bytes=10_000_000) == {}


def test_an_imported_plant_file_is_not_taken_for_a_model(tmp_path: Path) -> None:
    from dexpi_kg.readers.dexpi_xml.imports import imported_model_files

    folder = _folder_with(tmp_path)
    (folder / "plant.ext.xml").write_text(PLANT_TEXT.replace(IMPORT, ""), encoding="utf-8")
    paths = [folder / "plant.ext.xml", folder / "plant.xml"]
    assert imported_model_files(paths, max_file_bytes=10_000_000) == {}


def test_a_model_file_over_the_size_limit_is_not_skipped(tmp_path: Path) -> None:
    from dexpi_kg.readers.dexpi_xml.imports import imported_model_files

    folder = _folder_with(tmp_path)
    paths = [folder / "plant.ext.xml", folder / "plant.xml"]
    assert imported_model_files(paths, max_file_bytes=10) == {}


def test_analyse_skips_the_imported_model_without_a_finding(tmp_path: Path) -> None:
    from dexpi_kg.api import analyse

    folder = _folder_with(tmp_path)
    result = analyse(folder)
    records = {a.path: a for a in result.files}
    skipped = records["plant.ext.xml"]
    assert skipped.record.reader_status == "skipped"
    assert skipped.read.reader_id is None
    assert skipped.findings == ()
    assert skipped.graph is None
    assert skipped.read.version_note is not None
    assert "'plant.xml'" in skipped.read.version_note
    assert records["plant.xml"].read.status == "ok"
    assert not [f for f in result.findings if f.location.file == "plant.ext.xml"]
    files = {f["path"]: f for f in result.report["files"]}
    assert files["plant.ext.xml"]["readerStatus"] == "skipped"
    assert "versionNote" in files["plant.ext.xml"]


def test_analyse_still_refuses_a_model_file_given_alone() -> None:
    from dexpi_kg.api import analyse

    result = analyse(EXTENSION)
    (only,) = result.files
    assert only.read.status == "unsupported-version"
    assert only.findings[0].evidence["reason"] == "dexpiXmlModelFile"


# -------------------------------------------------------- known models and the bounds of imports

COMPLETE = FIXTURES / "synthetic-dexpi-2.0" / "complete-plant.xml"
PLANT_IMPORT = '<Import prefix="Plant" source="https://data.dexpi.org/models/2.0.1/Plant.xml"/>'


@pytest.mark.parametrize("model", ["Process", "MetaData"])
def test_process_and_metadata_models_are_known(tmp_path: Path, model: str) -> None:
    """The Process and MetaData models of the release are known: importing them leaves the file
    ``ok`` and reads nothing."""
    source = f"https://data.dexpi.org/models/2.0.1/{model}.xml"
    assert known_model(source) == model
    path = tmp_path / "plant.xml"
    text = COMPLETE.read_text(encoding="utf-8")
    extra = f'\n  <Import prefix="{model}" source="{source}"/>'
    path.write_text(text.replace(PLANT_IMPORT, PLANT_IMPORT + extra), encoding="utf-8")
    result = read_file(path, context_for(path))
    assert result.status == "ok"
    assert result.findings == ()


def _plant_with_imports(folder: Path, *imports: str) -> Path:
    path = folder / "plant.xml"
    path.write_text(PLANT_TEXT.replace(IMPORT, "\n  ".join(imports)), encoding="utf-8")
    return path


def _load(path: Path, **limits: int) -> tuple[list[dict[str, object]], list[str]]:
    context = ReaderContext(document_key="p", source_file="p", **limits)  # type: ignore[arg-type]
    root = etree.parse(str(path)).getroot()
    outcome = load_imports(path, root, load_class_model(), context, ElementLines(None))
    return [dict(f.evidence) for f in outcome.findings], outcome.read


@pytest.mark.parametrize(
    ("text", "bound"),
    [
        ("1", 1),
        (" 2 ", 2),
        (None, None),
        ("", None),
        ("*", None),
        ("-1", None),
        ("\u00b2", None),
        ("9" * 5000, None),
    ],
)
def test_a_multiplicity_that_is_no_plain_number_is_left_out(
    text: str | None, bound: int | None
) -> None:
    element = etree.Element("ConcreteClass")
    declared = etree.SubElement(element, "DataProperty", name="part")
    if text is not None:
        declared.set("lower", text)
        declared.set("upper", text)
    entry = imports_module._property_entries(element, {}, "X")["part"]
    assert (entry["lower"], entry["upper"]) == (bound or 0, bound)


def test_an_import_of_the_file_itself_is_refused(tmp_path: Path) -> None:
    result = read_variant(tmp_path, "plant.xml")
    assert result.status == "partial"
    assert [f.evidence["cause"] for f in result.findings] == ["selfImport"]


def test_each_imported_file_is_read_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A file imported again, under the same or another prefix, is parsed once; its classes are
    known under every prefix."""
    from dexpi_kg.readers.dexpi_xml import imports

    folder = tmp_path / "in"
    folder.mkdir()
    shutil.copy(EXTENSION, folder / "plant.ext.xml")
    path = _plant_with_imports(
        folder,
        IMPORT,
        IMPORT,
        '<Import prefix="Y" source="plant.ext.xml"/>',
        '<Import prefix="Z" source="./plant.ext.xml"/>',
    )
    parsed: list[Path] = []
    original = imports.parse_document

    def counting(target: Path) -> etree._ElementTree:
        parsed.append(target)
        return original(target)

    monkeypatch.setattr(imports, "parse_document", counting)
    context = ReaderContext(document_key="p", source_file="p")
    root = etree.parse(str(path)).getroot()
    outcome = load_imports(path, root, load_class_model(), context, ElementLines(None))
    assert outcome.findings == []
    assert parsed == [(folder / "plant.ext.xml").resolve()]
    assert all(outcome.model.has_class(f"{p}/CustomEquipment") for p in ("X", "Y", "Z"))


def test_the_number_of_extension_imports_is_bounded(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    folder.mkdir()
    shutil.copy(EXTENSION, folder / "plant.ext.xml")
    others = [f'<Import prefix="E{n}" source="plant.ext.xml"/>' for n in range(5)]
    path = _plant_with_imports(folder, IMPORT, *others)
    findings, read = _load(path, max_extension_imports=2)
    assert read == ["plant.ext.xml", "plant.ext.xml"]
    assert findings == [{"reason": "importLimitReached", "limit": 2, "notRead": 4}]
    result = read_file(path, context_for(path))  # the default limit reads all six
    assert result.status == "ok"


def test_the_total_size_of_the_imported_files_is_bounded(tmp_path: Path) -> None:
    folder = tmp_path / "in"
    folder.mkdir()
    for name in ("a.ext.xml", "b.ext.xml"):
        shutil.copy(EXTENSION, folder / name)
    path = _plant_with_imports(
        folder,
        '<Import prefix="X" source="a.ext.xml"/>',
        '<Import prefix="Y" source="b.ext.xml"/>',
    )
    size = EXTENSION.stat().st_size
    findings, read = _load(path, max_import_bytes=size + size // 2)
    assert read == ["a.ext.xml"]
    assert [(f["reason"], f["cause"]) for f in findings] == [
        ("importNotRead", "importBytesExceeded")
    ]
    findings, read = _load(path, max_import_bytes=2 * size)
    assert (findings, read) == ([], ["a.ext.xml", "b.ext.xml"])
