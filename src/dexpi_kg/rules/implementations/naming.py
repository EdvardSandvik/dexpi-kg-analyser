"""Category D rules: naming and identifiers.

Three groups, by the subject of the rule in the catalogue:

* ``kg-schema`` (NAME-ID-001 to -011): run-scoped rules over the knowledge graph schema, run once
  per analysis with ``ctx.kg.schema``. The regular expressions come from the schema's own
  ``conventions`` block.
* ``kg-instance`` (NAME-ID-012 to -014, -016 to -020): rules over the node and edge identifiers and
  properties of the graph of one file.
* ``rdf-view`` (NAME-ID-015, -021 to -023): rules over the triples of the Turtle export,
  ``ctx.kg.rdf_triples``, in N-Triples term form.

A rule never sets severity, kind or sources; those come from the catalogue.
"""

from __future__ import annotations

import re
from collections import defaultdict
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from urllib.parse import unquote

from dexpi_kg.export.turtle import DCAT, DCTERMS, OWL, PROV, RDF, RDFS, SKOS, XSD
from dexpi_kg.kg.graph import KnowledgeGraph
from dexpi_kg.kg.iri import node_iri
from dexpi_kg.rules.base import Location, Violation
from dexpi_kg.rules.context import RuleContext
from dexpi_kg.rules.registry import register
from dexpi_kg.schema import to_rdf_name
from dexpi_kg.schema.types import ClassDef, RelationshipDef, Schema

# ----------------------------------------------------------------------------------------------
# Shared helpers


def _pattern(schema: Schema, key: str) -> re.Pattern[str]:
    return re.compile(getattr(schema.conventions, key))


def _bad_convention(key: str, error: re.error) -> Violation:
    return Violation(
        message=f"conventions.{key} of the schema is not a regular expression: {error}",
        evidence={"convention": key},
    )


def _normal_space(text: str) -> str:
    return " ".join(text.split())


@dataclass(frozen=True, slots=True)
class _Term:
    """A class, relationship type or property of the schema, with the fields the rules read."""

    kind: str
    name: str
    label: str
    definition: str


def _classes(schema: Schema) -> Iterator[_Term]:
    for item in schema.classes:
        yield _Term("class", item.name, item.label, item.definition)


def _relationships(schema: Schema) -> Iterator[_Term]:
    for item in schema.relationships:
        yield _Term("relationship", item.name, item.label, item.definition)


def _properties(schema: Schema) -> Iterator[_Term]:
    for item in schema.properties:
        yield _Term("property", item.name, item.label, item.definition)


def _class_and_relationship_terms(schema: Schema) -> list[_Term]:
    return [*_classes(schema), *_relationships(schema)]


def _all_terms(schema: Schema) -> list[_Term]:
    return [*_classes(schema), *_relationships(schema), *_properties(schema)]


def _evidence(term: _Term) -> dict[str, str]:
    return {"kind": term.kind, "name": term.name}


# ----------------------------------------------------------------------------------------------
# NAME-ID-001 to -011: the knowledge graph schema (run-scoped)

_LEGAL_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*")


@register("NAME-ID-001")
def schema_name_convention(ctx: RuleContext) -> Iterator[Violation]:
    """Class names, relationship types and property names against the conventions block."""
    schema = ctx.kg.schema
    checks: tuple[tuple[str, str, Iterable[str]], ...] = (
        ("node_label", "class", [c.name for c in schema.classes]),
        ("relationship_type", "relationship", [r.name for r in schema.relationships]),
        ("property", "property", [p.name for p in schema.properties]),
    )
    for key, kind, names in checks:
        try:
            pattern = _pattern(schema, key)
        except re.error as error:
            yield _bad_convention(key, error)
            continue
        for name in names:
            if pattern.fullmatch(name) is None:
                yield Violation(
                    message=f"The {kind} name {name!r} does not match the {key} convention "
                    f"{pattern.pattern!r}.",
                    evidence={"kind": kind, "name": name, "convention": key},
                )


@register("NAME-ID-002")
def schema_name_characters_and_case(ctx: RuleContext) -> Iterator[Violation]:
    """Names that start with a non-letter, use other characters, or collide by case."""
    schema = ctx.kg.schema
    pools = (
        ("class", [c.name for c in schema.classes]),
        ("relationship", [r.name for r in schema.relationships]),
        ("property", [p.name for p in schema.properties]),
    )
    for kind, names in pools:
        for name in names:
            if _LEGAL_NAME.fullmatch(name) is None:
                yield Violation(
                    message=f"The {kind} name {name!r} does not start with a letter or has "
                    "characters other than letters, digits and underscore.",
                    evidence={"kind": kind, "name": name},
                )
        groups: dict[str, list[str]] = defaultdict(list)
        for name in names:
            groups[name.casefold()].append(name)
        for folded, members in sorted(groups.items()):
            if len(members) > 1:
                yield Violation(
                    message=f"The {kind} names {', '.join(repr(m) for m in members)} differ only "
                    "by case.",
                    evidence={"kind": kind, "names": sorted(members), "folded": folded},
                )


@register("NAME-ID-003")
def rdf_names_derived_consistently(ctx: RuleContext) -> Iterator[Violation]:
    """rdf_name is the lowerCamelCase of the type, injective, and not a property name."""
    schema = ctx.kg.schema
    for rel in schema.relationships:
        expected = to_rdf_name(rel.name)
        if rel.rdf_name != expected:
            yield Violation(
                message=f"The relationship {rel.name} has rdf_name {rel.rdf_name!r}; the "
                f"mechanical derivation gives {expected!r}.",
                evidence={"relationship": rel.name, "rdfName": rel.rdf_name, "expected": expected},
            )
    by_rdf: dict[str, list[str]] = defaultdict(list)
    for rel in schema.relationships:
        by_rdf[rel.rdf_name].append(rel.name)
    for rdf_name, types in sorted(by_rdf.items()):
        if len(types) > 1:
            yield Violation(
                message=f"The relationship types {', '.join(sorted(types))} all have rdf_name "
                f"{rdf_name!r}; the mapping is not injective.",
                evidence={"rdfName": rdf_name, "relationships": sorted(types)},
            )
    property_names = {p.name for p in schema.properties}
    for rel in schema.relationships:
        if rel.rdf_name in property_names:
            yield Violation(
                message=f"The rdf_name {rel.rdf_name!r} of {rel.name} is also a property name.",
                evidence={"relationship": rel.name, "rdfName": rel.rdf_name},
            )


@register("NAME-ID-004")
def rdf_names_case_style(ctx: RuleContext) -> Iterator[Violation]:
    """RDF class names UpperCamelCase, RDF property names lowerCamelCase (conventions block)."""
    schema = ctx.kg.schema
    try:
        class_pattern = _pattern(schema, "rdf_class")
    except re.error as error:
        yield _bad_convention("rdf_class", error)
        class_pattern = None
    try:
        property_pattern = _pattern(schema, "rdf_property")
    except re.error as error:
        yield _bad_convention("rdf_property", error)
        property_pattern = None
    if class_pattern is not None:
        for cls in schema.classes:
            if class_pattern.fullmatch(cls.name) is None:
                yield Violation(
                    message=f"The RDF class name {cls.name!r} does not match the rdf_class "
                    f"convention {class_pattern.pattern!r}.",
                    evidence={"kind": "class", "name": cls.name},
                )
    if property_pattern is not None:
        rdf_names: list[tuple[str, str]] = [
            ("relationship", r.rdf_name) for r in schema.relationships
        ]
        rdf_names.extend(("property", p.name) for p in schema.properties)
        for kind, name in rdf_names:
            if property_pattern.fullmatch(name) is None:
                yield Violation(
                    message=f"The RDF property name {name!r} ({kind}) does not match the "
                    f"rdf_property convention {property_pattern.pattern!r}.",
                    evidence={"kind": kind, "name": name},
                )


@register("NAME-ID-005")
def exactly_one_label(ctx: RuleContext) -> Iterator[Violation]:
    """A class or relationship type without a label, or listed twice (two label fields)."""
    schema = ctx.kg.schema
    for kind, items in (("class", schema.classes), ("relationship", schema.relationships)):
        entries: dict[str, list[str]] = defaultdict(list)
        for item in items:
            entries[item.name].append(item.label)
        for name, labels in sorted(entries.items()):
            if len(labels) > 1:
                yield Violation(
                    message=f"The {kind} {name} is declared {len(labels)} times with the labels "
                    f"{', '.join(repr(lab) for lab in labels)}; it must have exactly one label.",
                    evidence={"kind": kind, "name": name, "labelCount": len(labels)},
                )
            elif not labels[0].strip():
                yield Violation(
                    message=f"The {kind} {name} has no label.",
                    evidence={"kind": kind, "name": name, "labelCount": 0},
                )


@register("NAME-ID-006")
def shared_labels(ctx: RuleContext) -> Iterator[Violation]:
    """Two classes, or two relationship types, with one label after normalising case and space."""
    schema = ctx.kg.schema
    for kind, plural, terms in (
        ("class", "classes", list(_classes(schema))),
        ("relationship", "relationship types", list(_relationships(schema))),
    ):
        groups: dict[str, list[str]] = defaultdict(list)
        for term in terms:
            normal = _normal_space(term.label).casefold()
            if normal:
                groups[normal].append(term.name)
        for normal, names in sorted(groups.items()):
            if len(names) > 1:
                yield Violation(
                    message=f"The {plural} {', '.join(names)} share the label {normal!r}.",
                    evidence={"kind": kind, "label": normal, "names": sorted(names)},
                )


@register("NAME-ID-007")
def label_text_format(ctx: RuleContext) -> Iterator[Violation]:
    """A label that does not match label_text, or has leading or trailing spaces."""
    schema = ctx.kg.schema
    try:
        pattern = _pattern(schema, "label_text")
    except re.error as error:
        yield _bad_convention("label_text", error)
        return
    for term in _all_terms(schema):
        if term.label != term.label.strip():
            yield Violation(
                message=f"The label {term.label!r} of the {term.kind} {term.name} has leading "
                "or trailing spaces.",
                evidence=_evidence(term),
            )
        elif pattern.fullmatch(term.label) is None:
            yield Violation(
                message=f"The label {term.label!r} of the {term.kind} {term.name} does not "
                f"match label_text {pattern.pattern!r}.",
                evidence=_evidence(term),
            )


@register("NAME-ID-008")
def definition_present(ctx: RuleContext) -> Iterator[Violation]:
    """A class or relationship type with an empty definition."""
    for term in _class_and_relationship_terms(ctx.kg.schema):
        if not term.definition.strip():
            yield Violation(
                message=f"The {term.kind} {term.name} has no definition.",
                evidence=_evidence(term),
            )


@register("NAME-ID-009")
def definition_pattern(ctx: RuleContext) -> Iterator[Violation]:
    """A non-empty definition that does not match the definition regex (empty ones: -008)."""
    schema = ctx.kg.schema
    try:
        pattern = _pattern(schema, "definition")
    except re.error as error:
        yield _bad_convention("definition", error)
        return
    for term in _class_and_relationship_terms(schema):
        if term.definition.strip() and pattern.match(term.definition) is None:
            yield Violation(
                message=f"The definition of the {term.kind} {term.name} does not match the "
                f"pattern {pattern.pattern!r}.",
                evidence=_evidence(term),
            )


@register("NAME-ID-010")
def definitions_unique(ctx: RuleContext) -> Iterator[Violation]:
    """Classes or relationship types with the same definition after whitespace normalisation."""
    groups: dict[str, list[str]] = defaultdict(list)
    for term in _class_and_relationship_terms(ctx.kg.schema):
        normal = _normal_space(term.definition)
        if normal:
            groups[normal].append(f"{term.kind} {term.name}")
    for normal, names in sorted(groups.items()):
        if len(names) > 1:
            yield Violation(
                message=f"The {', '.join(names)} have the same definition: {normal!r}.",
                evidence={"terms": sorted(names)},
            )


@register("NAME-ID-011")
def link_to_dexpi_concept(ctx: RuleContext) -> Iterator[Violation]:
    """Exactly one of a dexpi block or an internal block (with a reason) per term."""
    schema = ctx.kg.schema
    items: list[tuple[str, ClassDef | RelationshipDef]] = [
        *(("class", c) for c in schema.classes),
        *(("relationship", r) for r in schema.relationships),
    ]
    for kind, item in items:
        has_dexpi = item.dexpi is not None
        has_internal = item.internal is not None and bool(item.internal.reason.strip())
        if has_dexpi == has_internal:
            problem = (
                "both a dexpi block and an internal block"
                if has_dexpi
                else ("neither a dexpi block nor an internal block with a reason")
            )
            yield Violation(
                message=f"The {kind} {item.name} has {problem}; exactly one is required.",
                evidence={"kind": kind, "name": item.name},
            )


# ----------------------------------------------------------------------------------------------
# NAME-ID-012 to -014, -016 to -020: identifiers and properties of the graph of one file


def _graph(ctx: RuleContext) -> KnowledgeGraph | None:
    return ctx.kg.graph


def _minted_iris(graph: KnowledgeGraph) -> Iterator[str]:
    """Node and edge IRIs in IRI order (nodes first)."""
    yield from graph.nodes()
    for edge in graph.edges():
        yield edge.iri


def _path_segments(iri: str, base: str) -> list[str]:
    """The path segments after the base namespace (or after the authority, outside the base)."""
    if iri.startswith(base):
        rest = iri[len(base) :]
    elif "://" in iri:
        rest = iri.split("://", 1)[1].partition("/")[2]
    else:
        rest = iri
    path = rest.split("?", 1)[0].split("#", 1)[0]
    return [segment for segment in path.split("/") if segment]


@register("NAME-ID-012")
def iri_with_file_extension(ctx: RuleContext) -> Iterator[Violation]:
    """A path segment of a minted IRI that ends in a file extension."""
    graph = _graph(ctx)
    if graph is None:
        return
    pattern = re.compile(str(ctx.params["file_extension_pattern"]))
    base = graph.schema.info.base_namespace
    for iri in _minted_iris(graph):
        for segment in _path_segments(iri, base):
            if pattern.search(segment):
                yield Violation(
                    message=f"The IRI {iri} has the path segment {segment!r} with a file "
                    "extension.",
                    location=Location(iri=iri),
                    evidence={"segment": segment},
                )
                break


@register("NAME-ID-013")
def iri_with_version_segment(ctx: RuleContext) -> Iterator[Violation]:
    """A whole path segment of a minted IRI that looks like a version number."""
    graph = _graph(ctx)
    if graph is None:
        return
    pattern = re.compile(str(ctx.params["version_segment_pattern"]))
    base = graph.schema.info.base_namespace
    for iri in _minted_iris(graph):
        for segment in _path_segments(iri, base):
            if pattern.search(segment):
                yield Violation(
                    message=f"The IRI {iri} has the version segment {segment!r}.",
                    location=Location(iri=iri),
                    evidence={"segment": segment},
                )
                break


# RFC 3987, section 2.2: scheme ":" ihier-part ["?" iquery] ["#" ifragment]. The characters are
# iunreserved, reserved, percent-encoded and the Unicode ranges of ucschar (and iprivate in the
# query). The check is a character-level translation of the ABNF, not a full parser.
def _char_class(ranges: Iterable[tuple[int, int]]) -> str:
    """The inside of a regular expression character class for code point ranges."""
    return "".join(f"{chr(low)}-{chr(high)}" for low, high in ranges)


_UCSCHAR = _char_class(
    [(0xA0, 0xD7FF), (0xF900, 0xFDCF), (0xFDF0, 0xFFEF)]
    + [(plane * 0x10000, plane * 0x10000 + 0xFFFD) for plane in range(1, 14)]
    + [(0xE1000, 0xEFFFD)]
)
_IPRIVATE = _char_class([(0xE000, 0xF8FF), (0xF0000, 0xFFFFD), (0x100000, 0x10FFFD)])
_CHAR = rf"(?:[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=]|%[0-9A-Fa-f]{{2}}|[{_UCSCHAR}])"
_ALLOWED_CHAR = re.compile(rf"[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%{_UCSCHAR}{_IPRIVATE}]")
_ABSOLUTE_IRI = re.compile(rf"[A-Za-z][A-Za-z0-9+.\-]*:(?P<rest>(?:{_CHAR}|[{_IPRIVATE}])+)?\Z")


def iri_problem(iri: str) -> str | None:
    """Why ``iri`` is not an absolute IRI of RFC 3987, or ``None`` when it is."""
    if re.match(r"[A-Za-z][A-Za-z0-9+.\-]*:", iri) is None:
        return "it is relative (no scheme)"
    if _ABSOLUTE_IRI.match(iri) is None:
        bad = next((ch for ch in iri if _ALLOWED_CHAR.fullmatch(ch) is None), None)
        if bad is not None:
            return f"the character {bad!r} is not allowed"
        return "a percent sign is not followed by two hexadecimal digits"
    if iri.count("#") > 1:
        return "it has more than one fragment separator"
    return None


@register("NAME-ID-014")
def iri_is_absolute_and_valid(ctx: RuleContext) -> Iterator[Violation]:
    """Node and edge IRIs that are relative or break the RFC 3987 syntax."""
    graph = _graph(ctx)
    if graph is None:
        return
    for iri in _minted_iris(graph):
        problem = iri_problem(iri)
        if problem is not None:
            yield Violation(
                message=f"The IRI {iri!r} is not an absolute, valid IRI: {problem}.",
                location=Location(iri=iri),
                evidence={"problem": problem},
            )


@register("NAME-ID-016")
def iri_long_or_with_query(ctx: RuleContext) -> Iterator[Violation]:
    """A minted IRI longer than max_length, or with a query string or fragment."""
    graph = _graph(ctx)
    if graph is None:
        return
    max_length = int(str(ctx.params["max_length"]))
    for iri in _minted_iris(graph):
        reasons: list[str] = []
        if len(iri) > max_length:
            reasons.append(f"it has {len(iri)} characters (limit {max_length})")
        if "?" in iri:
            reasons.append("it has a query string")
        if "#" in iri:
            reasons.append("it has a fragment")
        if reasons:
            yield Violation(
                message=f"The IRI {iri} is not short and plain: {'; '.join(reasons)}.",
                location=Location(iri=iri),
                evidence={"length": len(iri), "maxLength": max_length},
            )


def _id_candidates(graph: KnowledgeGraph) -> dict[tuple[str, str], int]:
    """How many nodes of a file have each element identifier."""
    counts: dict[tuple[str, str], int] = defaultdict(int)
    for iri in graph.nodes():
        provenance = graph.provenance(iri)
        element_id = provenance.get("sourceElementId")
        if isinstance(element_id, str):
            counts[(str(provenance["sourceFile"]), element_id)] += 1
    return counts


@register("NAME-ID-017")
def identifiers_stable(ctx: RuleContext) -> Iterator[Violation]:
    """The IRI of every node with an element identifier is the re-derivation from its provenance.

    A second build in the same process is out of scope (catalogue notes of the rule): the knowledge
    graph layer of the context carries the graph but not the canonical model. The rule re-derives
    each node IRI from the document key and the element key
    (``id:`` + the element identifier, ``~k`` for the k-th duplicate) with the builder's own
    derivation function and compares: an identifier generator that depends on time, object
    identity or iteration order cannot reproduce its IRIs. Nodes whose key is not identifier
    based (positional keys) cannot be re-derived from the graph and are not judged; edges are not
    judged either.
    """
    graph = _graph(ctx)
    if graph is None or not bool(ctx.params["rebuild"]):
        return
    base = graph.schema.info.base_namespace
    keys = {d.source_file: d.document_key for d in graph.documents}
    counts = _id_candidates(graph)
    judged = 0
    differing: list[str] = []
    for iri in graph.nodes():
        provenance = graph.provenance(iri)
        element_id = provenance.get("sourceElementId")
        source_file = str(provenance["sourceFile"])
        if not isinstance(element_id, str) or source_file not in keys:
            continue
        document_key = keys[source_file]
        candidates = [f"id:{element_id}"] + [
            f"id:{element_id}~{k}" for k in range(2, counts[(source_file, element_id)] + 1)
        ]
        judged += 1
        if iri not in {node_iri(base, document_key, key) for key in candidates}:
            differing.append(iri)
    if differing:
        yield Violation(
            message=f"{len(differing)} of {judged} node IRIs cannot be re-derived from their "
            "document key and element identifier; the identifiers are not reproducible.",
            evidence={
                "judged": judged,
                "differing": len(differing),
                "examples": differing[:5],
            },
        )


def _local_part(iri: str) -> str:
    return unquote(iri.rstrip("/").rsplit("/", 1)[-1])


@register("NAME-ID-018")
def dexpi_id_is_the_identity(ctx: RuleContext) -> Iterator[Violation]:
    """A node whose IRI local part equals its DEXPI element identifier or identifier value."""
    graph = _graph(ctx)
    if graph is None:
        return
    schema = graph.schema
    identifier_property: dict[str, str | None] = {}

    def property_of(label: str) -> str | None:
        if label not in identifier_property:
            identifier_property[label] = next(
                (
                    found.identifier_property
                    for name in (label, *schema.ancestors(label))
                    if (found := schema.get_class(name)) is not None
                    and found.identifier_property is not None
                ),
                None,
            )
        return identifier_property[label]

    for iri in graph.nodes():
        local = _local_part(iri)
        if not local:
            continue
        provenance = graph.provenance(iri)
        candidates: list[tuple[str, str]] = []
        element_id = provenance.get("sourceElementId")
        if isinstance(element_id, str):
            candidates.append(("sourceElementId", element_id))
        name = property_of(graph.label(iri))
        if name is not None:
            value = graph.properties(iri).get(name)
            if value is not None:
                candidates.append((name, str(value)))
        for source, value in candidates:
            if value and local == value:
                yield Violation(
                    message=f"The IRI {iri} ends in {local!r}, which is the {source} of the "
                    "node; the DEXPI identifier must not be the only identity.",
                    location=Location(iri=iri),
                    evidence={"source": source, "value": value},
                )
                break


#: The letter-code parts of a process instrumentation function, in tag order:
#: the function category and the additional functions (spec13 9.22.9 and 9.22.12; spec14 9.23.9
#: and 9.23.12). The modifier (spec14 9.23.10) is not in the knowledge graph.
_FUNCTION_LETTERS: tuple[str, ...] = (
    "processInstrumentationFunctionCategory",
    "processInstrumentationFunctions",
)
_FUNCTION_NUMBER = "processInstrumentationFunctionNumber"


def _function_tag(properties: Mapping[str, object]) -> tuple[str, dict[str, str]]:
    """The whole tag of a process instrumentation function and the parts it is made of.

    The tag is category, functions and number written together without a separator, because
    DEXPI stores the parts apart and no separator. A number that already starts with the letter
    code is taken as the whole tag.
    """
    parts = {
        name: str(properties[name])
        for name in (*_FUNCTION_LETTERS, _FUNCTION_NUMBER)
        if properties.get(name) not in (None, "")
    }
    letters = "".join(parts.get(name, "") for name in _FUNCTION_LETTERS)
    number = parts.get(_FUNCTION_NUMBER, "")
    if letters and number.startswith(letters):
        return number, parts
    return letters + number, parts


@register("NAME-ID-019")
def tag_matches_pattern(ctx: RuleContext) -> Iterator[Violation]:
    """Tags of the scope properties that do not fully match the configured tag pattern.

    For ``processInstrumentationFunctionNumber`` the whole tag is tested (category, functions
    and number, see :func:`_function_tag`); any other scope property is tested as it is.
    """
    graph = _graph(ctx)
    if graph is None:
        return
    pattern = re.compile(str(ctx.params["pattern"]))
    raw_scope = ctx.params["scope_properties"]
    scope = tuple(raw_scope) if isinstance(raw_scope, tuple) else ()
    for iri in graph.nodes():
        properties = graph.properties(iri)
        for name in scope:
            if name not in properties:
                continue
            value = str(properties[name])
            evidence: dict[str, str] = {"property": name, "value": value}
            shown = f"The value {value!r} of {name}"
            if name == _FUNCTION_NUMBER:
                value, parts = _function_tag(properties)
                evidence = {"property": name, "value": value, **parts}
                shown = (
                    f"The tag {value!r} of the process instrumentation function (made of "
                    + ", ".join(f"{part} {text!r}" for part, text in parts.items())
                    + ")"
                )
            if pattern.fullmatch(value) is None:
                yield Violation(
                    message=f"{shown} does not match the tag pattern {pattern.pattern!r}.",
                    location=Location(iri=iri),
                    evidence=evidence,
                )


@register("NAME-ID-020")
def tag_name_consistent_with_parts(ctx: RuleContext) -> Iterator[Violation]:
    """An Equipment node whose tagName lacks a given prefix, sequence number or suffix."""
    graph = _graph(ctx)
    if graph is None:
        return
    for iri in graph.nodes("Equipment"):
        properties = graph.properties(iri)
        parts = {
            name: str(properties[name])
            for name in ("tagNamePrefix", "tagNameSequenceNumber", "tagNameSuffix")
            if name in properties and str(properties[name]) != ""
        }
        if not parts:
            continue
        tag = str(properties.get("tagName", ""))
        missing = [name for name, part in parts.items() if part not in tag]
        if missing:
            yield Violation(
                message=f"The tag name {tag!r} does not contain "
                f"{', '.join(f'{name} {parts[name]!r}' for name in missing)}.",
                location=Location(iri=iri),
                evidence={"tagName": tag, "missing": missing},
            )


# ----------------------------------------------------------------------------------------------
# NAME-ID-015, -021 to -023: the RDF view

_RDF_TYPE = f"<{RDF}type>"
_OWL_ONTOLOGY = f"<{OWL}Ontology>"


def _iri_of(term: str) -> str | None:
    """The IRI of an N-Triples resource term, or ``None`` for a literal or blank node."""
    if term.startswith("<") and term.endswith(">"):
        return term[1:-1]
    return None


@register("NAME-ID-015")
def ontology_or_base_declared(ctx: RuleContext) -> Iterator[Violation]:
    """No owl:Ontology resource with an IRI (the exporter writes no base declaration at all)."""
    for subject, predicate, obj in ctx.kg.rdf_triples:
        if predicate == _RDF_TYPE and obj == _OWL_ONTOLOGY and _iri_of(subject) is not None:
            return
    yield Violation(
        message="The Turtle export declares no owl:Ontology resource with an IRI and no base "
        "namespace; consumers cannot tell which namespace the names belong to.",
        evidence={"ontologyDeclared": False, "baseDeclared": False},
    )


_LABEL_PREDICATES = (f"<{RDFS}label>", f"<{SKOS}definition>")


def _schema_term_iris(schema: Schema) -> frozenset[str]:
    """The IRIs of the terms of the schema as the exporter writes them."""
    namespace = schema.info.term_namespace
    names = [c.name for c in schema.classes]
    names += [r.rdf_name for r in schema.relationships]
    names += [p.name for p in schema.properties]
    return frozenset(f"<{namespace}{name}>" for name in names)


@register("NAME-ID-021")
def schema_literals_have_language(ctx: RuleContext) -> Iterator[Violation]:
    """rdfs:label and skos:definition literals of schema terms without a language tag."""
    schema = ctx.kg.schema
    language = schema.info.label_language
    if not language:
        return
    terms = _schema_term_iris(schema)
    for subject, predicate, obj in ctx.kg.rdf_triples:
        untagged = obj.startswith('"') and not obj[obj.rfind('"') + 1 :].startswith("@")
        if predicate in _LABEL_PREDICATES and subject in terms and untagged:
            yield Violation(
                message=f"The {predicate[1:-1]} literal {obj} of {subject[1:-1]} has no "
                f"language tag; the schema declares label_language {language!r}.",
                location=Location(iri=subject[1:-1]),
                evidence={"predicate": predicate[1:-1], "literal": obj},
            )


def _terms(*local_names: str) -> frozenset[str]:
    return frozenset(local_names)


#: The terms of the foreign vocabularies that exist in them, by namespace (decision record 0009,
#: section 5, lists the ones the exporter emits; the table is wider so that a valid term that the
#: exporter starts to use later is not mistaken for a typo). Written from the vocabulary
#: specifications named in the catalogue (rdfs11, owl2-overview, prov-o, dcat3, skos-reference,
#: xmlschema2-2004, dcmi-terms); a guard test checks that every foreign term the exporter writes is
#: in the table. The completeness of the table against the live specifications is UNVERIFIED.
TERM_TABLE: Mapping[str, frozenset[str]] = {
    RDF: _terms(
        "type",
        "Property",
        "Statement",
        "subject",
        "predicate",
        "object",
        "value",
        "first",
        "rest",
        "nil",
        "List",
        "Seq",
        "Bag",
        "Alt",
        "langString",
        "HTML",
        "XMLLiteral",
        "JSON",
        "PlainLiteral",
        "CompoundLiteral",
        "language",
        "direction",
    ),
    RDFS: _terms(
        "Resource",
        "Class",
        "Literal",
        "Datatype",
        "Container",
        "ContainerMembershipProperty",
        "label",
        "comment",
        "subClassOf",
        "subPropertyOf",
        "domain",
        "range",
        "seeAlso",
        "isDefinedBy",
        "member",
    ),
    OWL: _terms(
        "Ontology",
        "Class",
        "Thing",
        "Nothing",
        "ObjectProperty",
        "DatatypeProperty",
        "AnnotationProperty",
        "SymmetricProperty",
        "AsymmetricProperty",
        "ReflexiveProperty",
        "IrreflexiveProperty",
        "TransitiveProperty",
        "FunctionalProperty",
        "InverseFunctionalProperty",
        "NamedIndividual",
        "Restriction",
        "Axiom",
        "Annotation",
        "AllDifferent",
        "AllDisjointClasses",
        "AllDisjointProperties",
        "DataRange",
        "NegativePropertyAssertion",
        "OntologyProperty",
        "DeprecatedClass",
        "DeprecatedProperty",
        "versionInfo",
        "versionIRI",
        "imports",
        "priorVersion",
        "backwardCompatibleWith",
        "incompatibleWith",
        "deprecated",
        "sameAs",
        "differentFrom",
        "equivalentClass",
        "equivalentProperty",
        "disjointWith",
        "inverseOf",
        "complementOf",
        "intersectionOf",
        "unionOf",
        "oneOf",
        "onProperty",
        "onProperties",
        "onClass",
        "onDataRange",
        "onDatatype",
        "allValuesFrom",
        "someValuesFrom",
        "hasValue",
        "hasSelf",
        "minCardinality",
        "maxCardinality",
        "cardinality",
        "minQualifiedCardinality",
        "maxQualifiedCardinality",
        "qualifiedCardinality",
        "propertyChainAxiom",
        "propertyDisjointWith",
        "disjointUnionOf",
        "hasKey",
        "members",
        "distinctMembers",
        "annotatedSource",
        "annotatedProperty",
        "annotatedTarget",
        "assertionProperty",
        "sourceIndividual",
        "targetIndividual",
        "targetValue",
        "topObjectProperty",
        "bottomObjectProperty",
        "topDataProperty",
        "bottomDataProperty",
        "datatypeComplementOf",
        "withRestrictions",
        "real",
        "rational",
    ),
    XSD: _terms(
        "string",
        "boolean",
        "decimal",
        "float",
        "double",
        "duration",
        "dateTime",
        "time",
        "date",
        "gYearMonth",
        "gYear",
        "gMonthDay",
        "gDay",
        "gMonth",
        "hexBinary",
        "base64Binary",
        "anyURI",
        "QName",
        "NOTATION",
        "normalizedString",
        "token",
        "language",
        "NMTOKEN",
        "NMTOKENS",
        "Name",
        "NCName",
        "ID",
        "IDREF",
        "IDREFS",
        "ENTITY",
        "ENTITIES",
        "integer",
        "nonPositiveInteger",
        "negativeInteger",
        "long",
        "int",
        "short",
        "byte",
        "nonNegativeInteger",
        "unsignedLong",
        "unsignedInt",
        "unsignedShort",
        "unsignedByte",
        "positiveInteger",
        "dateTimeStamp",
        "dayTimeDuration",
        "yearMonthDuration",
        "anyAtomicType",
        "anySimpleType",
        "anyType",
    ),
    PROV: _terms(
        "Entity",
        "Activity",
        "Agent",
        "SoftwareAgent",
        "Person",
        "Organization",
        "Collection",
        "EmptyCollection",
        "Bundle",
        "Plan",
        "Role",
        "Location",
        "Influence",
        "Association",
        "Attribution",
        "Communication",
        "Delegation",
        "Derivation",
        "Generation",
        "Invalidation",
        "Revision",
        "Quotation",
        "PrimarySource",
        "Start",
        "End",
        "Usage",
        "InstantaneousEvent",
        "ActivityInfluence",
        "AgentInfluence",
        "EntityInfluence",
        "wasGeneratedBy",
        "wasDerivedFrom",
        "wasAttributedTo",
        "wasAssociatedWith",
        "wasInformedBy",
        "wasInfluencedBy",
        "wasInvalidatedBy",
        "wasRevisionOf",
        "wasQuotedFrom",
        "wasStartedBy",
        "wasEndedBy",
        "used",
        "actedOnBehalfOf",
        "hadPrimarySource",
        "specializationOf",
        "alternateOf",
        "startedAtTime",
        "endedAtTime",
        "atTime",
        "generatedAtTime",
        "invalidatedAtTime",
        "value",
        "hadMember",
        "hadPlan",
        "hadRole",
        "hadActivity",
        "hadGeneration",
        "hadUsage",
        "hadDerivation",
        "atLocation",
        "generated",
        "influenced",
        "agent",
        "entity",
        "activity",
        "influencer",
        "qualifiedAssociation",
        "qualifiedAttribution",
        "qualifiedCommunication",
        "qualifiedDelegation",
        "qualifiedDerivation",
        "qualifiedEnd",
        "qualifiedGeneration",
        "qualifiedInfluence",
        "qualifiedInvalidation",
        "qualifiedPrimarySource",
        "qualifiedQuotation",
        "qualifiedRevision",
        "qualifiedStart",
        "qualifiedUsage",
    ),
    DCAT: _terms(
        "Catalog",
        "Dataset",
        "Distribution",
        "DataService",
        "CatalogRecord",
        "Resource",
        "Relationship",
        "Role",
        "DatasetSeries",
        "catalog",
        "dataset",
        "distribution",
        "service",
        "record",
        "servesDataset",
        "endpointURL",
        "endpointDescription",
        "accessURL",
        "downloadURL",
        "mediaType",
        "byteSize",
        "compressFormat",
        "packageFormat",
        "theme",
        "themeTaxonomy",
        "keyword",
        "landingPage",
        "contactPoint",
        "spatialResolutionInMeters",
        "temporalResolution",
        "startDate",
        "endDate",
        "hadRole",
        "qualifiedRelationship",
        "inSeries",
        "seriesMember",
        "first",
        "last",
        "prev",
        "accessService",
        "centroid",
        "bbox",
        "version",
        "previousVersion",
        "hasVersion",
        "hasCurrentVersion",
        "inCatalog",
    ),
    DCTERMS: _terms(
        "abstract",
        "accessRights",
        "accrualMethod",
        "accrualPeriodicity",
        "accrualPolicy",
        "alternative",
        "audience",
        "available",
        "bibliographicCitation",
        "conformsTo",
        "contributor",
        "coverage",
        "created",
        "creator",
        "date",
        "dateAccepted",
        "dateCopyrighted",
        "dateSubmitted",
        "description",
        "educationLevel",
        "extent",
        "format",
        "hasFormat",
        "hasPart",
        "hasVersion",
        "identifier",
        "instructionalMethod",
        "isFormatOf",
        "isPartOf",
        "isReferencedBy",
        "isReplacedBy",
        "isRequiredBy",
        "isVersionOf",
        "issued",
        "language",
        "license",
        "mediator",
        "medium",
        "modified",
        "provenance",
        "publisher",
        "references",
        "relation",
        "replaces",
        "requires",
        "rights",
        "rightsHolder",
        "source",
        "spatial",
        "subject",
        "tableOfContents",
        "temporal",
        "title",
        "type",
        "valid",
        "Agent",
        "AgentClass",
        "BibliographicResource",
        "FileFormat",
        "Frequency",
        "Jurisdiction",
        "LicenseDocument",
        "LinguisticSystem",
        "Location",
        "LocationPeriodOrJurisdiction",
        "MediaType",
        "MediaTypeOrExtent",
        "MethodOfAccrual",
        "MethodOfInstruction",
        "PeriodOfTime",
        "PhysicalMedium",
        "PhysicalResource",
        "Policy",
        "ProvenanceStatement",
        "RightsStatement",
        "SizeOrDuration",
        "Standard",
        "Box",
        "Period",
        "Point",
        "DCMIType",
        "DDC",
        "IMT",
        "ISO3166",
        "ISO639-2",
        "ISO639-3",
        "LCC",
        "LCSH",
        "MESH",
        "RFC1766",
        "RFC3066",
        "RFC4646",
        "RFC5646",
        "TGN",
        "UDC",
        "URI",
        "W3CDTF",
    ),
    SKOS: _terms(
        "Concept",
        "ConceptScheme",
        "Collection",
        "OrderedCollection",
        "prefLabel",
        "altLabel",
        "hiddenLabel",
        "notation",
        "note",
        "changeNote",
        "definition",
        "editorialNote",
        "example",
        "historyNote",
        "scopeNote",
        "inScheme",
        "hasTopConcept",
        "topConceptOf",
        "broader",
        "narrower",
        "related",
        "broaderTransitive",
        "narrowerTransitive",
        "semanticRelation",
        "member",
        "memberList",
        "mappingRelation",
        "closeMatch",
        "exactMatch",
        "broadMatch",
        "narrowMatch",
        "relatedMatch",
    ),
}

#: Predicates whose object is a class, datatype or property term (positions that name a term).
_TERM_OBJECT_PREDICATES = frozenset(
    {
        f"<{RDF}type>",
        f"<{RDFS}subClassOf>",
        f"<{RDFS}subPropertyOf>",
        f"<{RDFS}domain>",
        f"<{RDFS}range>",
    }
)


def _datatype_of(literal: str) -> str | None:
    """The datatype IRI of an N-Triples literal term, or ``None``."""
    if not literal.startswith('"'):
        return None
    end = literal.rfind('"')
    suffix = literal[end + 1 :]
    if suffix.startswith("^^<") and suffix.endswith(">"):
        return suffix[3:-1]
    return None


@register("NAME-ID-022")
def foreign_terms_defined(ctx: RuleContext) -> Iterator[Violation]:
    """Terms in the external namespaces that the vocabulary does not define (OOPS! P40)."""
    raw = ctx.params["external_namespaces"]
    namespaces = tuple(raw) if isinstance(raw, tuple) else ()
    seen: dict[str, str] = {}  # IRI -> position of the first use
    # One pass over every triple, so the quick tests come first: a predicate or a term object is
    # looked at once, and only a typed literal has a datatype to extract.
    known_predicates: set[str] = set()
    for _subject, predicate, obj in ctx.kg.rdf_triples:
        if predicate not in known_predicates:
            known_predicates.add(predicate)
            predicate_iri = _iri_of(predicate)
            if predicate_iri is not None:
                seen.setdefault(predicate_iri, "predicate")
        if predicate in _TERM_OBJECT_PREDICATES:
            object_iri = _iri_of(obj)
            if object_iri is not None:
                seen.setdefault(object_iri, "class or property")
        if obj[:1] == '"' and obj[-1:] == ">":
            end = obj.rfind('"^^<')
            if end >= 0:
                seen.setdefault(obj[end + 4 : -1], "datatype")
    for iri in sorted(seen):
        for namespace in namespaces:
            known = TERM_TABLE.get(namespace)
            if known is None or not iri.startswith(namespace):
                continue  # a namespace without a term table cannot be judged
            local = iri[len(namespace) :]
            if local not in known:
                yield Violation(
                    message=f"The term {iri} ({seen[iri]} position) lies in the namespace "
                    f"{namespace} but is not defined there.",
                    location=Location(iri=iri),
                    evidence={"namespace": namespace, "term": local, "position": seen[iri]},
                )
            break


_AXIOM_NAMESPACES = (RDFS, OWL, SKOS)


@register("NAME-ID-023")
def minted_iri_in_base_and_no_redefinition(ctx: RuleContext) -> Iterator[Violation]:
    """Subjects outside the base namespace, and axioms about subjects of foreign vocabularies."""
    base = ctx.kg.schema.info.base_namespace
    foreign = tuple(TERM_TABLE)
    inside = f"<{base}"
    outside: set[str] = set()
    for subject, predicate, obj in ctx.kg.rdf_triples:
        if subject.startswith(inside):
            continue  # the common case: a minted IRI in the base namespace
        subject_iri = _iri_of(subject)
        if subject_iri is None:
            continue
        if any(subject_iri.startswith(namespace) for namespace in foreign):
            predicate_iri = _iri_of(predicate) or ""
            class_declaration = predicate == _RDF_TYPE and any(
                (_iri_of(obj) or "").startswith(namespace) for namespace in _AXIOM_NAMESPACES
            )
            if class_declaration or any(predicate_iri.startswith(ns) for ns in _AXIOM_NAMESPACES):
                yield Violation(
                    message=f"The term {subject_iri} of a foreign vocabulary is the subject of "
                    f"the axiom {predicate} {obj}; it is redefined.",
                    location=Location(iri=subject_iri),
                    evidence={"predicate": predicate, "object": obj},
                )
        elif not subject_iri.startswith(base):
            outside.add(subject_iri)
    for subject_iri in sorted(outside):
        yield Violation(
            message=f"The IRI {subject_iri} is outside the base namespace {base}.",
            location=Location(iri=subject_iri),
            evidence={"baseNamespace": base},
        )
