"""Turtle export (decision records 0009 section 5, 0007 section 5 and 0004).

The writer is hand-written, with no dependency. It has two functions, as the decision record
says: :func:`rdf_view` yields the triples of the knowledge graph in a stable order, and
:func:`write` serialises them to ``kg.ttl``. The rule engine reads the same iterator, so the rules
check exactly what the Turtle file contains.

Terms are yielded in N-Triples form: ``<iri>`` for a resource, ``"text"`` for a plain literal and
``"text"^^<datatype>`` or ``"text"@language`` for the others. The order is by subject IRI; for each
subject ``rdf:type`` comes first, then the other predicates by prefixed name, and the objects of one
predicate by their serialised form. There are no blank nodes.
"""

from __future__ import annotations

import functools
import gc
import re
import time
from collections.abc import Callable, Iterator
from itertools import groupby
from pathlib import Path
from typing import TypeVar

from dexpi_kg.export.common import (
    ELEMENT_PROVENANCE,
    SPDX_PREFIX,
    TOOL_LICENSE_IRI,
    TOOL_NAME,
    clean_text,
    decimal_text,
    timestamp_of,
)
from dexpi_kg.export.options import ExportOptions, KgSchema
from dexpi_kg.export.safe_write import safe_write_text
from dexpi_kg.kg import EdgeRecord, GraphView, NodeRecord, PropertyValue, run_record_iri
from dexpi_kg.schema import PropertyDef, to_rdf_name

Triple = tuple[str, str, str]
T = TypeVar("T")

RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"
RDFS = "http://www.w3.org/2000/01/rdf-schema#"
OWL = "http://www.w3.org/2002/07/owl#"
XSD = "http://www.w3.org/2001/XMLSchema#"
DCAT = "http://www.w3.org/ns/dcat#"
DCTERMS = "http://purl.org/dc/terms/"
PROV = "http://www.w3.org/ns/prov#"
SKOS = "http://www.w3.org/2004/02/skos/core#"

#: The external vocabularies that the exporter may use, with their prefixes, in the fixed order.
EXTERNAL_PREFIXES: tuple[tuple[str, str], ...] = (
    ("rdf", RDF),
    ("rdfs", RDFS),
    ("owl", OWL),
    ("xsd", XSD),
    ("dcat", DCAT),
    ("dcterms", DCTERMS),
    ("prov", PROV),
    ("skos", SKOS),
)

RDF_TYPE = f"{RDF}type"
_LOCAL = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_IRI = re.compile(r"^[A-Za-z][A-Za-z0-9+.\-]*:[^\x00-\x20<>\"{}|\\^`\ud800-\udfff]*$")
_LANGUAGE = re.compile(r"^[A-Za-z]{1,8}(?:-[A-Za-z0-9]{1,8})*$")
_INTEGER = re.compile(r"^-?[0-9]+$")
_DECIMAL = re.compile(r"^-?[0-9]+(?:\.[0-9]+)?$")
_DATETIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_LICENSE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9.+\-]*$")
_NEEDS_ESCAPE = re.compile('[\\\\"\x00-\x1f\x7f\ud800-\udfff]')
_ESCAPES = {"\\": "\\\\", '"': '\\"', "\n": "\\n", "\r": "\\r", "\t": "\\t"}


def is_valid_iri(text: str) -> bool:
    """Whether ``text`` has the shape of an absolute IRI that can stand inside ``<...>``."""
    return _IRI.match(text) is not None


_ESCAPE_TABLE: dict[int, str] = {
    **{code: f"\\u{code:04X}" for code in (*range(0x20), 0x7F)},
    **{ord(char): escaped for char, escaped in _ESCAPES.items()},
}


def escape_literal(text: str) -> str:
    """Escape a string for a single-line Turtle literal (``ECHAR`` and ``UCHAR``)."""
    if _NEEDS_ESCAPE.search(text) is None:
        return text  # nothing to replace or escape: the common case
    return clean_text(text).translate(_ESCAPE_TABLE)


def iri_term(iri: str) -> str:
    """A resource term in N-Triples form."""
    return f"<{iri}>"


def literal_term(text: str, datatype: str | None = None, language: str | None = None) -> str:
    """A literal term in N-Triples form."""
    body = f'"{escape_literal(text)}"'
    if datatype is not None:
        return f"{body}^^<{datatype}>"
    if language is not None and _LANGUAGE.match(language):
        return f"{body}@{language}"
    return body


class _Namespaces:
    """The prefixes of one export and the shortening of IRIs to prefixed names."""

    def __init__(self, options: ExportOptions) -> None:
        self.prefixes: tuple[tuple[str, str], ...] = (
            *EXTERNAL_PREFIXES,
            ("dkg", options.term_namespace),
            ("id", options.instance_namespace),
        )
        self._compact: dict[str, str | None] = {}

    def compact(self, iri: str) -> str | None:
        """The prefixed name of ``iri``, or ``None`` when no prefix fits."""
        cache = self._compact
        if iri in cache:
            return cache[iri]
        found: str | None = None
        for prefix, namespace in self.prefixes:
            if iri.startswith(namespace) and _LOCAL.match(iri[len(namespace) :]):
                found = f"{prefix}:{iri[len(namespace) :]}"
                break
        cache[iri] = found
        return found

    def term(self, term: str) -> str:
        """An N-Triples term written with prefixed names where possible."""
        if term.startswith("<"):
            iri = term[1:-1]
            return self.compact(iri) or term
        end = term.rfind('"')
        body, suffix = term[: end + 1], term[end + 1 :]
        if suffix.startswith("^^<"):
            datatype = suffix[3:-1]
            return f"{body}^^{self.compact(datatype) or '<' + datatype + '>'}"
        return term

    def sort_key(self, iri: str) -> str:
        """The prefixed name used to order predicates."""
        return self.compact(iri) or f"<{iri}>"


# ---------------------------------------------------------------------------------------------
# Building the triples


class _Builder:
    def __init__(self, view: GraphView, schema: KgSchema, options: ExportOptions) -> None:
        self.view = view
        self.schema = schema
        self._properties: dict[str, PropertyDef | None] = {}
        self.options = options
        self.language = schema.info.label_language
        keys = [d.document_key for d in view.documents]
        base = options.base
        self.dataset = run_record_iri(base, "dataset", keys)
        self.build = run_record_iri(base, "build", keys)
        self.agent = run_record_iri(base, "agent", keys)
        self.timestamp = timestamp_of(view, options)
        self.documents = sorted(n.iri for n in view.nodes if n.label == "SourceDocument")
        self.ontology = options.term_namespace
        self._term_namespace = options.term_namespace
        self._relationships: dict[str, str] = {}

    # -- names -------------------------------------------------------------------------------

    def term_iri(self, name: str) -> str:
        return f"{self._term_namespace}{name}"

    def relationship_iri(self, type_name: str) -> str:
        found = self._relationships.get(type_name)
        if found is None:
            relationship = self.schema.get_relationship(type_name)
            name = relationship.rdf_name if relationship is not None else to_rdf_name(type_name)
            found = self._relationships[type_name] = self.term_iri(name)
        return found

    # -- values ------------------------------------------------------------------------------

    def value_term(self, name: str, value: PropertyValue) -> str:
        """The object term of a property value, typed by the schema datatype."""
        if name not in self._properties:
            self._properties[name] = self.schema.get_property(name)
        prop = self._properties[name]
        datatype = prop.datatype if prop is not None else None
        if type(value) is str and (datatype is None or datatype == "string"):
            return f'"{escape_literal(value)}"'  # the common case: a plain string literal
        if datatype == "iri" and isinstance(value, str) and is_valid_iri(value):
            return iri_term(value)
        if datatype in (None, "boolean") and isinstance(value, bool):
            return literal_term("true" if value else "false", f"{XSD}boolean")
        if datatype in (None, "integer") and isinstance(value, int) and not isinstance(value, bool):
            return literal_term(str(value), f"{XSD}integer")
        if datatype == "decimal":
            if isinstance(value, int) and not isinstance(value, bool) and name == "confidence":
                return literal_term(decimal_text(value), f"{XSD}decimal")
            if isinstance(value, str) and _DECIMAL.match(value):
                return literal_term(value, f"{XSD}decimal")
        if datatype == "dateTime" and isinstance(value, str) and _DATETIME.match(value):
            return literal_term(value, f"{XSD}dateTime")
        return literal_term(str(value) if not isinstance(value, bool) else str(value).lower())

    # -- triples per resource ----------------------------------------------------------------

    def provenance_pairs(self, provenance: dict[str, PropertyValue]) -> list[tuple[str, str]]:
        pairs: list[tuple[str, str]] = []
        for name in ELEMENT_PROVENANCE:
            if name in provenance:
                pairs.append((self.term_iri(name), self.value_term(name, provenance[name])))
        link = provenance.get("sourceDocumentLink")
        if isinstance(link, str):
            pairs.append(
                (self.term_iri("sourceDocumentLink"), self.value_term("sourceDocumentLink", link))
            )
        pairs.append((f"{PROV}wasGeneratedBy", iri_term(self.build)))
        return pairs

    def node_pairs(
        self, node: NodeRecord, asserted: dict[str, list[tuple[str, str]]]
    ) -> list[tuple[str, str]]:
        pairs = [(RDF_TYPE, iri_term(self.term_iri(node.label)))]
        provenance = dict(node.provenance)
        if node.label == "SourceDocument":
            pairs.append((RDF_TYPE, iri_term(f"{PROV}Entity")))
            for name in ("sourceFile", "dexpiVersion"):
                if name in provenance:
                    pairs.append((self.term_iri(name), self.value_term(name, provenance[name])))
        for name, value in node.properties:
            if name == "iri":
                continue
            if name == "displayName":
                pairs.append((f"{RDFS}label", literal_term(str(value))))
            else:
                pairs.append((self.term_iri(name), self.value_term(name, value)))
        pairs.extend(self.provenance_pairs(provenance))
        pairs.extend(asserted.get(node.iri, ()))
        return pairs

    def edge_pairs(self, edge: EdgeRecord) -> list[tuple[str, str]]:
        pairs = [
            (RDF_TYPE, iri_term(f"{RDF}Statement")),
            (f"{RDF}subject", iri_term(edge.source)),
            (f"{RDF}predicate", iri_term(self.relationship_iri(edge.type))),
            (f"{RDF}object", iri_term(edge.target)),
        ]
        for name, value in edge.properties:
            if name != "iri":
                pairs.append((self.term_iri(name), self.value_term(name, value)))
        pairs.extend(self.provenance_pairs(dict(edge.provenance)))
        return pairs

    # -- the vocabulary ----------------------------------------------------------------------

    def label_pairs(self, label: str, definition: str) -> list[tuple[str, str]]:
        return [
            (f"{RDFS}label", literal_term(label, language=self.language)),
            (f"{SKOS}definition", literal_term(definition, language=self.language)),
        ]

    def ontology_pairs(self) -> list[tuple[str, str]]:
        info = self.schema.info
        return [
            (RDF_TYPE, iri_term(f"{OWL}Ontology")),
            (f"{OWL}versionInfo", literal_term(self.schema.version)),
            (f"{DCTERMS}title", literal_term(info.title)),
            (f"{DCTERMS}license", iri_term(TOOL_LICENSE_IRI)),
        ]

    def class_entries(self) -> Iterator[tuple[str, Callable[[], list[tuple[str, str]]]]]:
        for cls in self.schema.classes:

            def pairs(cls_name: str = cls.name) -> list[tuple[str, str]]:
                found = self.schema.get_class(cls_name)
                assert found is not None
                result = [(RDF_TYPE, iri_term(f"{OWL}Class"))]
                result.extend(self.label_pairs(found.label, found.definition))
                result.extend(
                    (f"{RDFS}subClassOf", iri_term(self.term_iri(p))) for p in found.parents
                )
                return result

            yield self.term_iri(cls.name), pairs

    def relationship_entries(self) -> Iterator[tuple[str, Callable[[], list[tuple[str, str]]]]]:
        for rel in self.schema.relationships:

            def pairs(rel_name: str = rel.name) -> list[tuple[str, str]]:
                found = self.schema.get_relationship(rel_name)
                assert found is not None
                result = [(RDF_TYPE, iri_term(f"{OWL}ObjectProperty"))]
                if not found.directed:
                    result.append((RDF_TYPE, iri_term(f"{OWL}SymmetricProperty")))
                result.extend(self.label_pairs(found.label, found.definition))
                result.append((f"{RDFS}domain", iri_term(self.term_iri(found.domain))))
                result.append((f"{RDFS}range", iri_term(self.term_iri(found.range))))
                return result

            yield self.term_iri(rel.rdf_name), pairs

    def property_entries(self) -> Iterator[tuple[str, Callable[[], list[tuple[str, str]]]]]:
        # ``iri`` is the subject, ``displayName`` is rdfs:label and ``buildTimestamp`` is
        # prov:startedAtTime (decision record 0007, section 5): none is a project predicate.
        for prop in self.schema.properties:
            if prop.name in ("iri", "displayName", "buildTimestamp"):
                continue

            def pairs(prop_name: str = prop.name) -> list[tuple[str, str]]:
                found = self.schema.get_property(prop_name)
                assert found is not None
                is_resource = found.datatype == "iri"
                kind = "ObjectProperty" if is_resource else "DatatypeProperty"
                result = [(RDF_TYPE, iri_term(f"{OWL}{kind}"))]
                result.extend(self.label_pairs(found.label, found.definition))
                datatype = next(
                    (d for d in self.schema.datatypes if d.name == found.datatype), None
                )
                if datatype is not None and datatype.xsd is not None:
                    local = datatype.xsd.split(":", 1)[1]
                    result.append((f"{RDFS}range", iri_term(f"{XSD}{local}")))
                if found.name == "sourceDocumentLink":
                    result.append((f"{RDFS}subPropertyOf", iri_term(f"{PROV}wasDerivedFrom")))
                return result

            yield self.term_iri(prop.name), pairs

    # -- the run records ---------------------------------------------------------------------

    def license_term(self) -> str | None:
        text = self.options.data_license
        if text is None:
            return None
        if is_valid_iri(text):
            return iri_term(text)
        if _LICENSE_ID.match(text):
            return iri_term(f"{SPDX_PREFIX}{text}")
        return literal_term(text)

    def dataset_pairs(self) -> list[tuple[str, str]]:
        result = [
            (RDF_TYPE, iri_term(f"{DCAT}Dataset")),
            (RDF_TYPE, iri_term(f"{PROV}Entity")),
            (f"{DCTERMS}title", literal_term("DEXPI knowledge graph")),
            (f"{DCTERMS}conformsTo", iri_term(self.ontology)),
            (f"{PROV}wasGeneratedBy", iri_term(self.build)),
        ]
        result.extend((f"{DCTERMS}source", iri_term(d)) for d in self.documents)
        licence = self.license_term()
        if licence is not None:
            result.append((f"{DCTERMS}license", licence))
        return result

    def build_pairs(self) -> list[tuple[str, str]]:
        result = [
            (RDF_TYPE, iri_term(f"{PROV}Activity")),
            (f"{PROV}wasAssociatedWith", iri_term(self.agent)),
        ]
        result.extend((f"{PROV}used", iri_term(d)) for d in self.documents)
        if self.timestamp is not None:
            result.append((f"{PROV}startedAtTime", literal_term(self.timestamp, f"{XSD}dateTime")))
        return result

    def agent_pairs(self) -> list[tuple[str, str]]:
        return [
            (RDF_TYPE, iri_term(f"{PROV}SoftwareAgent")),
            (f"{DCTERMS}title", literal_term(TOOL_NAME)),
            (self.term_iri("analyserVersion"), literal_term(self.view.build_info.analyser_version)),
            (f"{DCTERMS}license", iri_term(TOOL_LICENSE_IRI)),
        ]


SubjectGroups = list[tuple[str, list[tuple[str, str]]]]
"""Each subject IRI with its ordered ``(predicate IRI, object term)`` pairs."""


def subject_groups(view: GraphView, schema: KgSchema, options: ExportOptions) -> SubjectGroups:
    """The ordered subject groups of a graph, built once (the expensive part of the RDF view).

    The build pauses the cyclic garbage collector (see the comment below). The pause is global to
    the process, not to this call: a thread that runs meanwhile also runs without the collector.
    That does no harm while the analyser is single-threaded.
    """
    # The build allocates millions of tuples and strings and no reference cycle, so the cyclic
    # collector only rescans the growing result: pausing it saves about a third of the time at
    # 50 000 plant items. The previous state is restored, also after an error.
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        return list(_subject_groups(view, schema, options, _Namespaces(options)))
    finally:
        if was_enabled:
            gc.enable()


class RdfViews:
    """The RDF view of each graph of one run, built at most once and shared (decision record 0011).

    The rules read the triples of the Turtle export and the Turtle writer serialises the same
    subject groups, so a run builds them once per graph and options. A graph is identified by an
    ``owner`` object (the caller's graph; an exporter never sees the graph itself, only the view
    the caller makes from it). The cache keeps the owner, so that its identity stays valid.
    """

    def __init__(self) -> None:
        self._groups: dict[tuple[int, ExportOptions], tuple[object, SubjectGroups]] = {}
        self._triples: dict[tuple[int, ExportOptions], tuple[Triple, ...]] = {}
        self._derived: dict[tuple[int, ExportOptions, str], tuple[object, object]] = {}
        self.builds = 0
        self.seconds = 0.0  # wall time spent building subject groups (the benchmark reports it)

    def groups(
        self,
        owner: object,
        make_view: Callable[[], GraphView],
        schema: KgSchema,
        options: ExportOptions,
    ) -> SubjectGroups:
        """The subject groups of ``owner`` under ``options``, built on first use."""
        key = (id(owner), options)
        found = self._groups.get(key)
        if found is None:
            started = time.perf_counter()
            self.builds += 1
            found = (owner, subject_groups(make_view(), schema, options))
            self.seconds += time.perf_counter() - started
            self._groups[key] = found
        return found[1]

    def triples(
        self,
        owner: object,
        make_view: Callable[[], GraphView],
        schema: KgSchema,
        options: ExportOptions,
    ) -> tuple[Triple, ...]:
        """The triples of ``owner`` under ``options`` in N-Triples form, built on first use."""
        key = (id(owner), options)
        found = self._triples.get(key)
        if found is None:
            found = tuple(triples_of(self.groups(owner, make_view, schema, options)))
            self._triples[key] = found
        return found

    def derived(
        self, owner: object, options: ExportOptions, name: str, build: Callable[[], T]
    ) -> T:
        """Something several rules work out from the triples of ``owner``, built once (by name)."""
        key = (id(owner), options, name)
        held = self._derived.get(key)
        if held is None:
            held = (owner, build())  # the owner stays alive, so that its identity stays valid
            self._derived[key] = held
        found: T = held[1]  # type: ignore[assignment]
        return found

    def release_triples(self) -> None:
        """Drop the triple tuples and what rules derived from them; the groups stay."""
        self._triples.clear()
        self._derived.clear()

    def release(self) -> None:
        """Drop everything the cache holds, the subject groups and their owners included.

        ``write_outputs`` calls this when the export is done, so that a library user who keeps the
        analysis result does not keep a copy of every graph's RDF view alive. A
        later export of the same result builds the groups again.
        """
        self.release_triples()
        self._groups.clear()

    def peek(self, owner: object, options: ExportOptions) -> SubjectGroups | None:
        """The subject groups of ``owner`` under ``options`` if they were built, else ``None``."""
        found = self._groups.get((id(owner), options))
        return None if found is None else found[1]


def triples_of(groups: SubjectGroups) -> Iterator[Triple]:
    """The N-Triples terms of subject groups, in their order."""
    for subject, ordered in groups:
        subject_term = iri_term(subject)
        for predicate, obj in ordered:
            yield subject_term, iri_term(predicate), obj


def _subject_groups(
    view: GraphView, schema: KgSchema, options: ExportOptions, namespaces: _Namespaces
) -> Iterator[tuple[str, list[tuple[str, str]]]]:
    """Each subject IRI with its ordered, de-duplicated ``(predicate IRI, object term)`` pairs.

    The order is that of :func:`rdf_view`. Both :func:`rdf_view` and :func:`serialise` read it, so
    the Turtle writer does not wrap and unwrap every subject and predicate term.
    """
    builder = _Builder(view, schema, options)

    asserted: dict[str, list[tuple[str, str]]] = {}
    for edge in view.edges:
        asserted.setdefault(edge.source, []).append(
            (builder.relationship_iri(edge.type), iri_term(edge.target))
        )

    entries: list[tuple[str, Callable[[], list[tuple[str, str]]]]] = [
        (builder.ontology, builder.ontology_pairs),
        (builder.dataset, builder.dataset_pairs),
        (builder.build, builder.build_pairs),
        (builder.agent, builder.agent_pairs),
    ]
    entries.extend(builder.class_entries())
    entries.extend(builder.relationship_entries())
    entries.extend(builder.property_entries())
    for node in view.nodes:
        entries.append((node.iri, functools.partial(builder.node_pairs, node, asserted)))
    for edge in view.edges:
        entries.append((edge.iri, functools.partial(builder.edge_pairs, edge)))
    entries.sort(key=lambda entry: entry[0])

    # ``rdf:type`` first, then predicates by prefixed name, then objects by serialised form; the
    # key of a predicate is worked out once.
    predicate_keys: dict[str, tuple[bool, str]] = {}
    sort_key = namespaces.sort_key

    def order(pair: tuple[str, str]) -> tuple[bool, str, str]:
        predicate = pair[0]
        key = predicate_keys.get(predicate)
        if key is None:
            key = predicate_keys[predicate] = (predicate != RDF_TYPE, sort_key(predicate))
        return key[0], key[1], pair[1]

    for subject, make_pairs in entries:
        yield subject, sorted(set(make_pairs()), key=order)


def rdf_view(view: GraphView, schema: KgSchema, options: ExportOptions) -> Iterator[Triple]:
    """The triples of ``kg.ttl`` as ``(subject, predicate, object)`` terms in N-Triples form.

    The order is stable: subjects by IRI; per subject ``rdf:type`` first, then predicates by
    prefixed name, and the objects of a predicate by their serialised form. Equal triples are
    yielded once.
    """
    yield from triples_of(subject_groups(view, schema, options))


# ---------------------------------------------------------------------------------------------
# Writing


def serialise(
    view: GraphView,
    schema: KgSchema,
    options: ExportOptions,
    groups: SubjectGroups | None = None,
) -> str:
    """The complete Turtle text for a graph; ``groups`` are the ones already built, if any."""
    namespaces = _Namespaces(options)
    compact = namespaces.compact
    term = namespaces.term
    lines = [f"@prefix {prefix}: <{namespace}> ." for prefix, namespace in namespaces.prefixes]
    built = groups if groups is not None else _subject_groups(view, schema, options, namespaces)
    for subject, ordered in built:
        lines.append("")
        lines.append(compact(subject) or f"<{subject}>")
        by_predicate = [
            (p, [o for _, o in items]) for p, items in groupby(ordered, key=lambda t: t[0])
        ]
        last = len(by_predicate) - 1
        for index, (predicate, objects) in enumerate(by_predicate):
            name = "a" if predicate == RDF_TYPE else (compact(predicate) or f"<{predicate}>")
            rendered = " ,\n        ".join([term(o) for o in objects])
            end = " ." if index == last else " ;"
            lines.append(f"    {name} {rendered}{end}")
    return "\n".join(lines) + "\n"


def write(
    view: GraphView,
    schema: KgSchema,
    out_dir: Path,
    options: ExportOptions,
    groups: SubjectGroups | None = None,
) -> list[Path]:
    """Write ``kg.ttl`` below ``out_dir`` and return the paths written."""
    return [safe_write_text(out_dir, "kg.ttl", serialise(view, schema, options, groups))]
