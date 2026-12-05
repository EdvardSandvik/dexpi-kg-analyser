"""Schema location, compilation and validation (decision record 0008, stage 3 and section 4).

The Proteus schema files are not part of the repository; ``make xsd`` fetches them into
``.cache/proteus-xsd/``. A file is validated only against the schema of its declared
``SchemaVersion``. The schemas of Proteus 4.1.1 (release candidate 1) and 4.2 do not compile in
libxml2 as published, because ``Symbol`` is listed twice in the content model of
``InformationFlow``; the compiler removes the duplicate reference from the parsed tree in memory
(``docs/research/proteus-xsd-spike.md``). The file on disk stays unchanged.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

from dexpi_kg.model.read_result import ReaderContext, XsdResult, XsdViolation
from dexpi_kg.readers.elementlines import ElementLines
from dexpi_kg.readers.xmlsafe import (
    file_sha256,
    iter_start_elements,
    node_line,
    parse_schema_document,
    schema_reference_problem,
)
from dexpi_kg.spec.version_family import same_version_family

XSD_NAMESPACE = "http://www.w3.org/2001/XMLSchema"
#: Environment variable that names a directory with Proteus schema files.
XSD_DIR_ENVIRONMENT = "DEXPI_KG_XSD_DIR"
#: Default cache directory name below the repository root or the working directory.
DEFAULT_CACHE_DIRECTORY = Path(".cache") / "proteus-xsd"
_XSD_ELEMENT_LIMIT = 100_000


@dataclass(frozen=True, slots=True)
class CompiledSchema:
    """A compiled schema with the facts the report needs."""

    schema: etree.XMLSchema
    path: Path
    sha256: str
    patched: bool


@dataclass(frozen=True, slots=True)
class SchemaProblem:
    """Why no compiled schema is available: a short reason and a detail text."""

    reason: str
    detail: str


_compiled_cache: dict[tuple[str, int, int], CompiledSchema | SchemaProblem] = {}
_fixed_version_cache: dict[tuple[str, int, int], str | None] = {}


def _stat_key(path: Path) -> tuple[str, int, int]:
    stat = path.stat()
    return (str(path.resolve()), stat.st_mtime_ns, stat.st_size)


def declared_schema_version(path: Path) -> str | None:
    """The ``SchemaVersion`` that a Proteus schema file fixes on ``PlantInformation``.

    Read once per file with a streaming parse, so files are matched by content and not by their
    names (the upstream names contain spaces and "release candidate 1").
    """
    key = _stat_key(path)
    if key not in _fixed_version_cache:
        _fixed_version_cache[key] = _read_fixed_version(path)
    return _fixed_version_cache[key]


def _read_fixed_version(path: Path) -> str | None:
    elements, _failure = iter_start_elements(path, limit=_XSD_ELEMENT_LIMIT)
    for name, attributes, _depth in elements:
        if name == "attribute" and attributes.get("name") == "SchemaVersion":
            fixed = attributes.get("fixed")
            if fixed is not None:
                return fixed
    return None


def _default_directories() -> list[Path]:
    root = Path(__file__).resolve().parents[3]
    return [root / DEFAULT_CACHE_DIRECTORY, Path.cwd() / DEFAULT_CACHE_DIRECTORY]


def locate_schema(
    xsd_key: str,
    declared_version: str,
    context: ReaderContext,
    *,
    environ: Mapping[str, str] | None = None,
) -> Path | None:
    """Find the schema file for a version.

    Order: ``context.xsd_paths`` (by the declared version, then by the schema key), the context's
    ``xsd_dir``, the environment variable ``DEXPI_KG_XSD_DIR``, the default cache directories.
    A directory is searched for ``*.xsd`` files whose fixed ``SchemaVersion`` equals ``xsd_key``.
    """
    env = os.environ if environ is None else environ
    for name in (declared_version, xsd_key):
        configured = context.xsd_paths.get(name)
        if configured is not None and configured.is_file():
            return configured
    directories: list[Path] = []
    if context.xsd_dir is not None:
        directories.append(context.xsd_dir)
    if env.get(XSD_DIR_ENVIRONMENT):
        directories.append(Path(env[XSD_DIR_ENVIRONMENT]))
    directories.extend(_default_directories())
    for directory in directories:
        if not directory.is_dir():
            continue
        for candidate in sorted(directory.rglob("*.xsd")):
            if candidate.is_file() and declared_schema_version(candidate) == xsd_key:
                return candidate
    return None


def _remove_duplicate_symbol(document: etree._ElementTree) -> bool:
    """Remove the ``Symbol`` reference from the ``InformationFlow`` content model, if present."""
    namespaces = {"x": XSD_NAMESPACE}
    nodes = document.xpath(
        "//x:element[@name='InformationFlow']//x:element[@ref='Symbol']", namespaces=namespaces
    )
    removed = False
    for node in nodes:
        parent = node.getparent()
        if parent is not None:
            parent.remove(node)
            removed = True
    return removed


def compile_schema(path: Path) -> CompiledSchema | SchemaProblem:
    """Compile a schema file once per file; apply the in-memory patch when needed."""
    try:
        key = _stat_key(path)
    except OSError as error:
        return SchemaProblem("unreadable", f"{path.name}: {error.strerror or error}")
    cached = _compiled_cache.get(key)
    if cached is not None:
        return cached
    outcome = _compile_uncached(path)
    _compiled_cache[key] = outcome
    return outcome


def _compile_uncached(path: Path) -> CompiledSchema | SchemaProblem:
    try:
        digest = file_sha256(path)
        document = parse_schema_document(path)
        reference_problem = schema_reference_problem(path)
    except (etree.LxmlError, OSError) as error:
        return SchemaProblem("unreadable", f"{path.name} cannot be parsed: {error}")
    if reference_problem is not None:
        return SchemaProblem("compileFailed", f"{path.name}: {reference_problem}")
    try:
        return CompiledSchema(etree.XMLSchema(document), path, digest, patched=False)
    except etree.XMLSchemaParseError as first_error:
        if not _remove_duplicate_symbol(document):
            return SchemaProblem("compileFailed", f"{path.name}: {first_error}")
        try:
            return CompiledSchema(etree.XMLSchema(document), path, digest, patched=True)
        except etree.XMLSchemaParseError as second_error:
            return SchemaProblem(
                "compileFailed", f"{path.name} does not compile after the patch: {second_error}"
            )


def canonical_xpath(path: str | None) -> str | None:
    """Add the ``[1]`` that libxml2 omits, so that every element step has a position.

    An ``@Name`` step stays as it is.
    """
    if not path or not path.startswith("/"):
        return path or None
    result = []
    for part in path.split("/")[1:]:
        if not part or part.startswith("@") or "[" in part or part.endswith(")"):
            result.append(part)
        else:
            result.append(f"{part}[1]")
    return "/" + "/".join(result)


def _is_family_version_error(entry: etree._LogEntry, declared: str, fixed: str | None) -> bool:
    """Whether ``entry`` is the fixed-value error on ``PlantInformation@SchemaVersion`` for a value
    of the same family as the schema's fixed value (user decision of 2026-10-12).

    The schema fixes one spelling (``4.2``); a file that declares another spelling or a further
    patch level of it (``4.2.0``, ``4.2.1``) is not a schema violation. Any other error, also
    another error on the same attribute, is kept.
    """
    if fixed is None or entry.type_name != "SCHEMAV_CVC_AU":
        return False
    if not same_version_family(declared, fixed):
        return False
    return (
        entry.message.startswith("Element 'PlantInformation', attribute 'SchemaVersion': ")
        and f"The value '{declared}' does not match the fixed value constraint" in entry.message
    )


def validate(
    tree: etree._ElementTree,
    compiled: CompiledSchema,
    schema_version: str,
    *,
    max_violations: int,
    lines: ElementLines | None = None,
) -> XsdResult:
    """Validate a parsed tree; the violations become findings in rule category A.

    ``schema_version`` is the ``SchemaVersion`` the file declares. When it is in the same family as
    the value the schema fixes, the validator's fixed-value error on it is dropped. With ``lines``
    a violation's line is the first line of the start tag of the element its XPath names; otherwise,
    or when the XPath names no element, the line libxml2 reports.
    """
    compiled.schema.validate(tree)
    fixed = declared_schema_version(compiled.path)
    log = [
        entry
        for entry in compiled.schema.error_log
        if not _is_family_version_error(entry, schema_version, fixed)
    ]
    violations: list[XsdViolation] = []
    for entry in log[:max_violations]:
        path = canonical_xpath(entry.path)
        violations.append(
            XsdViolation(
                line=(
                    lines.line_of_xpath(path, entry.line)
                    if lines is not None
                    else node_line(entry.line)
                ),
                path=path,
                message=entry.message,
                domain_code=entry.type_name,
            )
        )
    if len(log) > max_violations:
        omitted = len(log) - max_violations
        violations.append(
            XsdViolation(
                line=None,
                path=None,
                message=(
                    f"{omitted} further schema violations were omitted (limit {max_violations})."
                ),
                domain_code="OMITTED",
            )
        )
    return XsdResult(
        status="validated",
        violations=tuple(violations),
        schema_version=schema_version,
        xsd_sha256=compiled.sha256,
    )
