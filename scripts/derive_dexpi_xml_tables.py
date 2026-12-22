"""Derive the DEXPI 2.0.1 data files of the DEXPI XML reader from the published specification files.

The DEXPI XML schema checks only the generic ``Object``/``Data``/``Components``/``References``
structure; which classes exist, how they inherit and which properties they have is defined in the
model files ``Core.xml`` and ``Plant.xml`` of the specification (DEXPI 2.0.1 section 2.1). The
reader needs that class model, so this script derives two package data files from the published,
hash-pinned files (decision record 0003, amendment of 2026-12-19):

- ``src/dexpi_kg/readers/dexpi_xml/data/classes_2_0_1.json``: every class of the Core and Plant
  models with its abstractness, direct supertypes, address in the reference data library
  (``MetaData/rdl_uri``) and properties (kind, types, multiplicity, and the bound type parameters
  of a bound data type such as the unit type of a physical quantity), every enumeration with its
  literals and their addresses, and every data type (its kind, supertypes and, for an aggregated
  data type, its properties and type parameters) with the primitive types of the Builtin model.
  Descriptions and examples are left out.
- ``src/dexpi_kg/readers/dexpi_xml/data/DEXPI_XML_Schema_2_0_1.xsd``: the vendored schema
  ``vendor/dexpi/dexpi-2.0.1/DEXPI_XML_Schema.xsd`` with its internal entities expanded and the
  document type declaration removed. The published file builds its patterns from internal entities;
  the analyser's safe parser never expands entities and refuses a schema with a document type
  declaration (decision record 0008), so the reader validates against this expanded copy. Nothing
  else changes.

The specification files are CC BY 4.0 (DEXPI e.V.); the derived files keep that licence (source
note in ``vendor/dexpi/SOURCE.md``).

Usage:
    python scripts/derive_dexpi_xml_tables.py [--models DIR] [--check]

``DIR`` holds ``Core.xml`` and ``Plant.xml`` of DEXPI 2.0.1 (default ``.cache/dexpi-2.0.1/``,
git-ignored). Download them from ``https://dexpi.org/specification/2.0.1/html/_static/``. Their
SHA-256 must equal :data:`MODEL_SHA256`. ``--check`` compares the derived files with the committed
ones instead of writing them.

Exit status: 0 success, 1 the committed files differ (``--check``), 2 an input file is missing or
does not match its pinned hash.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MODELS = ROOT / ".cache" / "dexpi-2.0.1"
VENDORED_XSD = ROOT / "vendor" / "dexpi" / "dexpi-2.0.1" / "DEXPI_XML_Schema.xsd"
DATA_DIR = ROOT / "src" / "dexpi_kg" / "readers" / "dexpi_xml" / "data"
CLASSES_FILE = DATA_DIR / "classes_2_0_1.json"
XSD_FILE = DATA_DIR / "DEXPI_XML_Schema_2_0_1.xsd"
SOURCE_URL = "https://dexpi.org/specification/2.0.1/html/_static/"

#: The published bytes of the inputs (values of the 2.0.1 release page; vendor/dexpi/SOURCE.md).
MODEL_SHA256: Mapping[str, str] = {
    "Core.xml": "7136f8440c08c8bf7759c4e9eb614b046cc3196f2f45695122629a2020e61e4a",
    "Plant.xml": "0a5175535c1263464fee653c7b99f38eb810c15824f84155748eac165f50edbf",
}
XSD_SHA256 = "0bd6568b7c52fd59ac4ef6d8547ab2b2aa890c009a3a1bfbc5d7cc18c53b36e6"

_PROPERTY_KINDS = {
    "CompositionProperty": "composition",
    "DataProperty": "data",
    "ReferenceProperty": "reference",
}
_CLASS_TAGS = ("ConcreteClass", "AbstractClass")
#: Data type elements of a model file -> the kind of data type they declare (spec 2.0.1 2.1.2).
_DATATYPE_TAGS: Mapping[str, str] = {
    "AbstractDataType": "abstract",
    "AggregatedDataType": "aggregated",
    "Enumeration": "enumeration",
    "SingletonType": "singleton",
    "BooleanType": "boolean",
    "DateTimeType": "dateTime",
    "DoubleType": "double",
    "IntegerType": "integer",
    "StringType": "string",
    "UndefinedType": "undefined",
}
#: The primitive types of the Builtin model (spec 2.0.1 section 2.2.10, "Data Types"); the model
#: file itself is not an input, so its eight types are written here.
BUILTIN_TYPES: Mapping[str, str] = {
    "Builtin/AnyURI": "string",
    "Builtin/Boolean": "boolean",
    "Builtin/DateTime": "dateTime",
    "Builtin/Double": "double",
    "Builtin/Integer": "integer",
    "Builtin/String": "string",
    "Builtin/Undefined": "undefined",
    "Builtin/UnsignedByte": "integer",
}
_ENTITY = re.compile(r'<!ENTITY\s+([A-Za-z_][\w.-]*)\s+"([^"]*)"\s*>')
_DOCTYPE = re.compile(r"<!DOCTYPE[^\[>]*\[.*?\]\s*>\s*", re.DOTALL)
_REFERENCE = re.compile(r"&([A-Za-z_][\w.-]*);")
_EXPANSION_LIMIT = 32


class InputError(Exception):
    """An input file is missing or does not match its pinned hash (exit status 2)."""


def sha256_of(path: Path) -> str:
    """The SHA-256 of a file's bytes."""
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _checked(path: Path, expected: str) -> Path:
    if not path.is_file():
        raise InputError(f"missing input file: {path}")
    actual = sha256_of(path)
    if actual != expected:
        raise InputError(f"{path.name}: SHA-256 {actual} differs from the pinned {expected}")
    return path


def _qualify(reference: str, model: str) -> str:
    """``/Piping.Pipe`` in model ``Plant`` is ``Plant/Piping.Pipe``; a prefixed name stays."""
    prefix, _, rest = reference.partition("/")
    return f"{prefix or model}/{rest}"


def _rdl_uri(element: etree._Element) -> str | None:
    for data in element.findall("Data"):
        if data.get("property") == "MetaData/rdl_uri":
            return data.findtext("String") or None
    return None


def _types(element: etree._Element, model: str) -> list[str]:
    """The qualified type names of a property, union members and bound types flattened."""
    found: list[str] = []
    for child in element:
        if not isinstance(child.tag, str):
            continue
        if child.tag in ("ClassReference", "DataTypeReference") and child.get("type"):
            found.append(_qualify(str(child.get("type")), model))
        elif child.tag in ("UnionDataType", "UnionClass", "BoundDataType", "BoundClass"):
            found.extend(_types(child, model))
    return found


def _bindings(element: etree._Element, model: str) -> dict[str, list[str]]:
    """The type parameters bound by the bound data types of a property: parameter -> types.

    ``CylinderLength`` is a ``PhysicalQuantity`` whose parameter ``UnitType`` is bound to
    ``LengthUnit``: ``{"Core/PhysicalQuantities.PhysicalQuantity.UnitType":
    ["Core/PhysicalQuantities.LengthUnit"]}``.
    """
    found: dict[str, list[str]] = {}
    for bound in element.iter("BoundDataType"):
        for binding in bound.findall("DataTypeBinding"):
            parameter = binding.get("parameter")
            if parameter:
                found[_qualify(parameter, model)] = _types(binding, model)
    return found


def _properties(element: etree._Element, model: str) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for child in element:
        kind = _PROPERTY_KINDS.get(child.tag) if isinstance(child.tag, str) else None
        if kind is None:
            continue
        upper = child.get("upper")
        entry: dict[str, Any] = {
            "kind": kind,
            "types": _types(child, model),
            "lower": int(child.get("lower", "0")),
            "upper": None if upper is None else int(upper),
        }
        uri = _rdl_uri(child)
        if uri is not None:
            entry["rdl_uri"] = uri
        bindings = _bindings(child, model)
        if bindings:
            entry["bindings"] = bindings
        result[str(child.get("name"))] = entry
    return result


def _datatype(child: etree._Element, model: str, qualified: str) -> dict[str, Any]:
    """The entry of one data type: kind, direct supertypes and, if aggregated, its properties
    and type parameters (parameter -> the types it admits)."""
    entry: dict[str, Any] = {
        "kind": _DATATYPE_TAGS[str(child.tag)],
        "supers": [_qualify(item, model) for item in (child.get("superTypes") or "").split()],
    }
    if child.tag == "AggregatedDataType":
        entry["properties"] = _properties(child, model)
        parameters = {
            f"{qualified}.{parameter.get('name')}": _types(parameter, model)
            for parameter in child.findall("DataTypeParameter")
        }
        if parameters:
            entry["parameters"] = parameters
    return entry


def derive_classes(model_files: Sequence[Path]) -> dict[str, Any]:
    """The class and enumeration table of the model files, in a stable order."""
    classes: dict[str, Any] = {}
    enumerations: dict[str, Any] = {}
    datatypes: dict[str, Any] = {
        name: {"kind": kind, "supers": []} for name, kind in BUILTIN_TYPES.items()
    }
    models: dict[str, str] = {}
    for path in model_files:
        root = etree.parse(str(path)).getroot()
        model = str(root.get("name"))
        models[model] = str(root.get("uri"))
        pending: list[tuple[etree._Element, list[str]]] = [(root, [])]
        while pending:
            node, packages = pending.pop()
            for child in node:
                if not isinstance(child.tag, str):
                    continue
                name = str(child.get("name", ""))
                if child.tag == "Package":
                    pending.append((child, [*packages, name]))
                    continue
                qualified = f"{model}/" + ".".join([*packages, name])
                if child.tag in _CLASS_TAGS:
                    entry: dict[str, Any] = {
                        "abstract": child.tag == "AbstractClass",
                        "supers": [
                            _qualify(item, model)
                            for item in (child.get("superTypes") or "").split()
                        ],
                        "properties": _properties(child, model),
                    }
                    uri = _rdl_uri(child)
                    if uri is not None:
                        entry["rdl_uri"] = uri
                    classes[qualified] = entry
                if child.tag == "Enumeration":
                    enumerations[qualified] = {
                        str(literal.get("name")): _rdl_uri(literal)
                        for literal in child.findall("EnumerationLiteral")
                    }
                if child.tag in _DATATYPE_TAGS:
                    datatypes[qualified] = _datatype(child, model, qualified)
    return {
        "meta": {
            "dexpi_version": "2.0.1",
            "models": dict(sorted(models.items())),
            "source": SOURCE_URL,
            "source_sha256": {path.name: sha256_of(path) for path in model_files},
            "licence_note": (
                "Derived from the DEXPI Specification 2.0.1 model files (CC BY 4.0, (c) DEXPI "
                "e.V.); attribution required, see vendor/dexpi/SOURCE.md."
            ),
            "generator": "scripts/derive_dexpi_xml_tables.py",
            "content": (
                "classes: qualified name -> abstract, direct supertypes, rdl_uri, properties "
                "(kind, types, lower, upper, rdl_uri, bindings); enumerations: qualified name "
                "-> literal -> rdl_uri; datatypes: qualified name -> kind, direct supertypes "
                "and, for an aggregated data type, properties and parameters"
            ),
        },
        "classes": dict(sorted(classes.items())),
        "enumerations": dict(sorted(enumerations.items())),
        "datatypes": dict(sorted(datatypes.items())),
    }


def expand_internal_entities(text: str) -> str:
    """The schema text with its internal general entities expanded and the declaration removed.

    Only entities declared in the internal subset with a literal value are known; a reference to
    any other entity, or an expansion that does not end after a few rounds, raises ``ValueError``.
    The predefined XML entities (``&lt;`` and so on) stay as they are.
    """
    match = _DOCTYPE.search(text)
    if match is None:
        return text
    values: dict[str, str] = dict(_ENTITY.findall(match.group(0)))
    body = text[: match.start()] + text[match.end() :]
    predefined = {"lt", "gt", "amp", "quot", "apos"}

    def substitute(value: str) -> str:
        def replace(found: re.Match[str]) -> str:
            name = found.group(1)
            if name in predefined:
                return found.group(0)
            if name not in values:
                raise ValueError(f"undeclared entity &{name};")
            return values[name]

        return _REFERENCE.sub(replace, value)

    for _ in range(_EXPANSION_LIMIT):
        expanded = {name: substitute(value) for name, value in values.items()}
        if expanded == values:
            break
        values = expanded
    else:
        raise ValueError("the entity expansion does not terminate")
    return substitute(body)


def derived_files(models: Path, xsd: Path = VENDORED_XSD) -> dict[Path, str]:
    """The derived files and their text."""
    model_files = [_checked(models / name, sha) for name, sha in MODEL_SHA256.items()]
    schema_text = _checked(xsd, XSD_SHA256).read_text(encoding="utf-8")
    table = json.dumps(derive_classes(model_files), indent=1, sort_keys=False, ensure_ascii=False)
    return {CLASSES_FILE: table + "\n", XSD_FILE: expand_internal_entities(schema_text)}


def main(argv: Sequence[str] | None = None) -> int:
    """Command-line entry point; see the module docstring."""
    parser = argparse.ArgumentParser(description=str(__doc__).splitlines()[0])
    parser.add_argument("--models", type=Path, default=DEFAULT_MODELS)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    try:
        files = derived_files(args.models)
    except (InputError, ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    differing = []
    for path, text in files.items():
        if args.check:
            current = path.read_text(encoding="utf-8") if path.is_file() else None
            if current != text:
                differing.append(path)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
            print(f"wrote {path.relative_to(ROOT)}")
    for path in differing:
        print(f"differs: {path.relative_to(ROOT)}", file=sys.stderr)
    return 1 if differing else 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
