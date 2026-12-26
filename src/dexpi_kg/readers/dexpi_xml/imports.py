"""Imported extension models of a DEXPI XML file (decision record 0003, amendment, R-17).

A DEXPI XML file names the models whose classes it uses in ``<Import prefix source>``. The Core,
Plant, Process and MetaData models of DEXPI 2.0.x are known (the derived class table holds Core and
Plant; the prefixes of the file name them, R-17b); any other import is an extension model, for
example the ``P13`` model of a converted Proteus 1.3 file that declares ``CustomEquipment`` (a
subclass of ``Plant/ProcessEquipment.ProcessEquipment``) and class extensions with further data
properties.

An extension import is read only when its ``source`` is a relative file name that stays inside the
folder of the input file after symbolic links are resolved: no scheme, no absolute name, no
``..`` out of the folder (NFR-SEC-001). It is read with the safe parser, within the size and depth
limits of the reader context, and never over the network. Its classes are qualified with the
import's prefix (``P13/CustomEquipment``); its own imports of the 2.0.x Core and Plant models give
the prefixes of its supertypes and base types. Imports of the extension model itself are not
followed. Every extension import that cannot be read gives one ``parse`` finding naming it, and
the file is read without it (R-14 then applies to its classes). The work per file is bounded
(R-17a): no import of the file itself, each target parsed once, at most
``ReaderContext.max_extension_imports`` imports and ``max_import_bytes`` bytes read together.

An extension model that is itself one of the input files is not analysed on its own: the
orchestration asks :func:`imported_model_files` for such files and records them as ``skipped``
with a note naming the files that import them (R-18).
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from lxml import etree

from dexpi_kg.model.findings import Finding
from dexpi_kg.model.read_result import ReaderContext
from dexpi_kg.readers.dexpi_xml.classes import ClassModel, Property
from dexpi_kg.readers.diagnostics import parse_finding
from dexpi_kg.readers.elementlines import ElementLines
from dexpi_kg.readers.sniff import sniff
from dexpi_kg.readers.xmlsafe import classify_error, parse_document

#: ``source`` of the known models: the Core, Plant, Process and MetaData models of a DEXPI
#: release (``https://data.dexpi.org/models/2.0.1/Process.xml``; the 2.0.1 Core and Plant models
#: themselves import ``MetaData.xml``) and the Builtin meta model
#: (``https://data.dexpi.org/meta/1.0.0/Builtin``). An import of one of them is never read.
_KNOWN_SOURCE = re.compile(
    r"^https?://data\.dexpi\.org/(?:models/[0-9][0-9.]*/(?P<model>Core|Plant|Process|MetaData)"
    r"\.xml|meta/[0-9][0-9.]*/(?P<meta>Builtin)(?:\.xml)?)$"
)
_CLASS_TAGS = {"ConcreteClass": False, "AbstractClass": True}
#: Element names that only a DEXPI XML model file (a class model, no objects) holds.
MODEL_ELEMENTS = frozenset(
    {"Package", "ConcreteClass", "AbstractClass", "ClassExtension", "Enumeration"}
)
#: A ``lower`` or ``upper`` bound; the length limit keeps a hostile value from failing in ``int``.
_MULTIPLICITY = re.compile(r"[0-9]{1,18}")
_PROPERTY_KINDS = {
    "CompositionProperty": "composition",
    "DataProperty": "data",
    "ReferenceProperty": "reference",
}


@dataclass
class ImportOutcome:
    """The class model extended by the readable extension imports, and the findings."""

    model: ClassModel
    findings: list[Finding] = field(default_factory=list)
    read: list[str] = field(default_factory=list)


def known_model(source: str) -> str | None:
    """``Core``, ``Plant``, ``Process``, ``MetaData`` or ``Builtin`` for a known model's
    ``source``, else ``None``."""
    match = _KNOWN_SOURCE.match(source.strip())
    if match is None:
        return None
    return match.group("model") or match.group("meta")


def instance_prefixes(root: etree._Element) -> dict[str, str]:
    """The ``Import`` prefixes of a file -> the name the reader uses for the model (R-17b).

    A known model gives its name (``C`` -> ``Core`` for ``.../2.0.1/Core.xml``), an extension
    model its own prefix, whose classes the reader qualifies with it (R-17). The first import of
    a prefix wins. Read once per file; the mapper and the value records read every class and
    literal reference with it (:func:`qualify_type`).
    """
    prefixes: dict[str, str] = {}
    for element in root:
        if not isinstance(element.tag, str) or element.tag != "Import":
            continue
        prefix = element.get("prefix") or ""
        if prefix and prefix not in prefixes:
            prefixes[prefix] = known_model(element.get("source") or "") or prefix
    return prefixes


def qualify_type(reference: str, prefixes: Mapping[str, str]) -> str:
    """``C/Diagram.Diagram`` -> ``Core/Diagram.Diagram`` when ``prefixes`` maps ``C`` to Core;
    a reference without a mapped prefix is returned unchanged."""
    prefix, separator, rest = reference.partition("/")
    model = prefixes.get(prefix) if separator and prefix else None
    return reference if model is None or model == prefix else f"{model}/{rest}"


def local_target(source: str, folder: Path) -> tuple[Path | None, str | None]:
    """The file an import names, or why it is refused (``remote``, ``outsideFolder``)."""
    text = source.strip()
    parts = urlsplit(text)
    if parts.scheme or parts.netloc or "\\" in text:
        return None, "remote" if parts.scheme or parts.netloc else "outsideFolder"
    if not text or text.startswith("/") or Path(text).is_absolute():
        return None, "outsideFolder"
    base = folder.resolve()
    target = (base / text).resolve()
    if target == base or base not in target.parents:
        return None, "outsideFolder"
    return target, None


def _depth(root: etree._Element) -> int:
    deepest = 1
    pending = [(root, 1)]
    while pending:
        element, depth = pending.pop()
        deepest = max(deepest, depth)
        pending.extend((child, depth + 1) for child in element if isinstance(child.tag, str))
    return deepest


def _qualify(reference: str, prefixes: Mapping[str, str], own: str) -> str:
    """A class reference of the extension model in the reader's terms (``Plant/...``)."""
    prefix, separator, rest = reference.partition("/")
    if not separator:
        return reference
    if not prefix:
        return f"{own}/{rest}"
    return f"{prefixes.get(prefix, prefix)}/{rest}"


def _types(element: etree._Element, prefixes: Mapping[str, str], own: str) -> list[str]:
    found: list[str] = []
    for child in element:
        if not isinstance(child.tag, str):
            continue
        if child.tag in ("ClassReference", "DataTypeReference") and child.get("type"):
            found.append(_qualify(str(child.get("type")), prefixes, own))
        elif child.tag in ("UnionDataType", "UnionClass", "BoundDataType", "BoundClass"):
            found.extend(_types(child, prefixes, own))
    return found


def _multiplicity(text: str | None) -> int | None:
    """A multiplicity bound of an extension model, or ``None`` when it is absent or no plain
    number (``²`` counts as a digit in Unicode but is not one that ``int`` reads)."""
    match = _MULTIPLICITY.fullmatch((text or "").strip())
    return int(match.group()) if match is not None else None


def _property_entries(
    element: etree._Element, prefixes: Mapping[str, str], own: str
) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for child in element:
        kind = _PROPERTY_KINDS.get(child.tag) if isinstance(child.tag, str) else None
        if kind is None or not child.get("name"):
            continue
        result[str(child.get("name"))] = {
            "kind": kind,
            "types": _types(child, prefixes, own),
            "lower": _multiplicity(child.get("lower")) or 0,
            "upper": _multiplicity(child.get("upper")),
        }
    return result


def model_contents(
    root: etree._Element, prefix: str
) -> tuple[dict[str, dict[str, Any]], dict[str, tuple[str, Property]]]:
    """The classes and extension properties of an extension model imported as ``prefix``."""
    prefixes: dict[str, str] = {}
    for child in root:
        if isinstance(child.tag, str) and child.tag == "Import":
            name = known_model(child.get("source") or "")
            if name is not None and child.get("prefix"):
                prefixes[str(child.get("prefix"))] = name
    classes: dict[str, dict[str, Any]] = {}
    extensions: dict[str, tuple[str, Property]] = {}
    pending: list[tuple[etree._Element, list[str]]] = [(root, [])]
    while pending:
        node, packages = pending.pop()
        for child in node:
            if not isinstance(child.tag, str) or not child.get("name"):
                continue
            name = str(child.get("name"))
            if child.tag == "Package":
                pending.append((child, [*packages, name]))
                continue
            qualified = f"{prefix}/" + ".".join([*packages, name])
            if child.tag in _CLASS_TAGS:
                classes[qualified] = {
                    "abstract": _CLASS_TAGS[child.tag],
                    "supers": [
                        _qualify(item, prefixes, prefix)
                        for item in (child.get("superTypes") or "").split()
                    ],
                    "properties": _property_entries(child, prefixes, prefix),
                }
            elif child.tag == "ClassExtension" and child.get("baseType"):
                base = _qualify(str(child.get("baseType")), prefixes, prefix)
                for property_name, entry in _property_entries(child, prefixes, prefix).items():
                    extensions[f"{qualified}.{property_name}"] = (
                        base,
                        Property(
                            name=property_name,
                            kind=str(entry["kind"]),
                            types=tuple(entry["types"]),
                            lower=int(entry["lower"]),
                            upper=entry["upper"],
                            rdl_uri=None,
                            declaring_class=qualified,
                            extension=True,
                        ),
                    )
    return classes, extensions


def load_imports(
    path: Path,
    root: etree._Element,
    model: ClassModel,
    context: ReaderContext,
    lines: ElementLines,
) -> ImportOutcome:
    """Extend ``model`` by the extension imports of the file at ``path`` (see the module text).

    The work is bounded per file: an import of the file itself is refused, each target file is
    read once (a second import of it, under another prefix, reuses the parsed file), at most
    ``context.max_extension_imports`` extension imports are considered (one finding names how
    many further ones were not), and the files read together stay within
    ``context.max_import_bytes``.
    """
    outcome = ImportOutcome(model=model)
    classes: dict[str, dict[str, Any]] = {}
    extensions: dict[str, tuple[str, Property]] = {}
    state = _ImportState(context)
    considered = 0
    skipped = 0
    first_skipped: etree._Element | None = None
    for element in root:
        if not isinstance(element.tag, str) or element.tag != "Import":
            continue
        source = element.get("source") or ""
        prefix = element.get("prefix") or ""
        if known_model(source) is not None:
            continue
        if considered >= context.max_extension_imports:
            skipped += 1
            first_skipped = first_skipped if first_skipped is not None else element
            continue
        considered += 1
        cause, detail = _read_one(path, source, prefix, state, classes, extensions)
        if cause is None:
            outcome.read.append(source)
            continue
        outcome.findings.append(
            parse_finding(
                file=context.source_file,
                message=(
                    f"The imported model {source!r} (prefix {prefix!r}) was not read: {detail} "
                    "Objects of its classes are not mapped."
                ),
                severity="important",
                line=lines.line_of(element),
                reason="importNotRead",
                evidence={"source": source, "prefix": prefix, "cause": cause},
            )
        )
    if skipped:
        limit = context.max_extension_imports
        outcome.findings.append(
            parse_finding(
                file=context.source_file,
                message=(
                    f"{skipped} further extension imports were not read: a file is read with at "
                    f"most {limit} extension imports. Objects of their classes are not mapped."
                ),
                severity="important",
                line=lines.line_of(first_skipped) if first_skipped is not None else None,
                reason="importLimitReached",
                evidence={"limit": limit, "notRead": skipped},
            )
        )
    outcome.model = model.extended(classes, extensions)
    return outcome


class _ImportState:
    """What the extension imports of one file have read so far: the parsed target files and
    their total size."""

    def __init__(self, context: ReaderContext) -> None:
        self.context = context
        self.roots: dict[Path, etree._Element] = {}
        self.read_pairs: set[tuple[Path, str]] = set()
        self.total_bytes = 0


def _read_one(
    path: Path,
    source: str,
    prefix: str,
    state: _ImportState,
    classes: dict[str, dict[str, Any]],
    extensions: dict[str, tuple[str, Property]],
) -> tuple[str | None, str]:
    """Read one extension import into ``classes`` and ``extensions``; (cause, detail) if not."""
    context = state.context
    if not prefix:
        return "noPrefix", "the import has no prefix."
    target, refused = local_target(source, path.parent)
    if target is None:
        if refused == "remote":
            return "remote", "only a file beside the input file is read, never a web address."
        return "outsideFolder", "the name leaves the folder of the input file."
    if target == path.resolve():
        return "selfImport", "it names the input file itself."
    if (target, prefix) in state.read_pairs:
        return None, ""  # the same import again: its classes are already known
    root = state.roots.get(target)
    if root is None:
        if not target.is_file():
            return "missing", "no such file beside the input file."
        try:
            size = target.stat().st_size
            if size > context.max_file_bytes:
                return "tooLarge", f"it is larger than the limit of {context.max_file_bytes} bytes."
            if state.total_bytes + size > context.max_import_bytes:
                return "importBytesExceeded", (
                    "the extension models of the file together would be larger than the limit "
                    f"of {context.max_import_bytes} bytes."
                )
            state.total_bytes += size
            tree = parse_document(target)
        except (etree.LxmlError, OSError, UnicodeError, MemoryError) as error:
            return "notReadable", f"{classify_error(error).message}."
        root = tree.getroot()
        if context.max_depth is not None and _depth(root) > context.max_depth:
            return "tooDeep", f"its nesting is deeper than the limit of {context.max_depth}."
        if root.tag != "Model":
            return "notAModel", "its root element is not Model."
        state.roots[target] = root
    state.read_pairs.add((target, prefix))
    found_classes, found_extensions = model_contents(root, prefix)
    classes.update(found_classes)
    extensions.update(found_extensions)
    return None, ""


def is_model_file(root: etree._Element) -> bool:
    """Whether a ``Model`` declares classes and holds no object (a DEXPI XML model file)."""
    tags = {child.tag for child in root if isinstance(child.tag, str)}
    return bool(tags & MODEL_ELEMENTS) and "Object" not in tags


def imported_model_files(
    paths: Sequence[Path], *, max_file_bytes: int
) -> dict[Path, tuple[Path, ...]]:
    """The input files that are extension models imported by another input file (R-18).

    Maps each such model file to the input files that import it, in input order. A file counts
    only if another input's ``Import@source`` names it under the rules of :func:`local_target`,
    and its root ``Model`` declares classes and holds no object. Files are sniffed, and only a
    named candidate is parsed, with the safe parser and the size limit; nothing is opened over
    the network, and a file that cannot be read is simply not counted (its own reading reports
    the problem).
    """
    inputs = {path.resolve(): path for path in paths}
    importers: dict[Path, list[Path]] = {}
    for path in paths:
        signature = sniff(path)
        if signature.root != "Model":
            continue
        for source in signature.import_sources:
            if known_model(source) is not None:
                continue
            target, _ = local_target(source, path.parent)
            if target is None or target == path.resolve() or target not in inputs:
                continue
            listed = importers.setdefault(inputs[target], [])
            if path not in listed:
                listed.append(path)
    found: dict[Path, tuple[Path, ...]] = {}
    for model_path, by in importers.items():
        try:
            if model_path.stat().st_size > max_file_bytes:
                continue
            root = parse_document(model_path).getroot()
        except (etree.LxmlError, OSError, UnicodeError, MemoryError):
            continue
        if root.tag == "Model" and is_model_file(root):
            found[model_path] = tuple(by)
    return found
