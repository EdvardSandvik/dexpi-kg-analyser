"""Category E rules: metadata and findability.

META-FAIR-001 to -008 read the knowledge graph of one file; -009, -012 and -013 read the RDF view
of one file; -010 and -011 read the run metadata and run once per analysis.

Conventions used throughout:

* "absent" means the property is not on the node; "blank" means it is present but empty after
  stripping white space. Rules that say "has no value" treat both as missing; rules that say "has no
  attribute" treat only the absent property as missing (see each rule).
* Terms of the RDF view are in N-Triples form (``<iri>``, ``"text"``, ``"text"^^<datatype>``).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import date, datetime

from dexpi_kg.config.loader import parse_instant
from dexpi_kg.kg.graph import KnowledgeGraph
from dexpi_kg.rules.base import Location, Violation
from dexpi_kg.rules.context import RuleContext
from dexpi_kg.rules.registry import register
from dexpi_kg.spec.profiles import version_profile

_RDF_TYPE = "<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>"
_OWL_ONTOLOGY = "<http://www.w3.org/2002/07/owl#Ontology>"
_DCAT_DATASET = "<http://www.w3.org/ns/dcat#Dataset>"
_PROV = "http://www.w3.org/ns/prov#"
_DCTERMS = "http://purl.org/dc/terms/"
_SAMPLE_SIZE = 5


def _is_blank(value: object) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _model_node(graph: KnowledgeGraph) -> str | None:
    """The first ``DexpiModel`` node in IRI order, or ``None``."""
    nodes = graph.nodes("DexpiModel")
    return nodes[0] if nodes else None


def _as_names(value: object) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    if isinstance(value, Iterable):
        return tuple(str(item) for item in value)
    return ()


# ------------------------------------------------------------------------------------ META-FAIR-001


@register("META-FAIR-001")
def no_metadata(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: a ``DexpiModel`` node without an outgoing ``HAS_METADATA`` edge."""
    graph = ctx.kg.graph
    if graph is None:
        return
    for iri in graph.nodes("DexpiModel"):
        if graph.out_edges(iri, "HAS_METADATA"):
            continue
        names = sorted(
            {
                str(name)
                for edge in graph.out_edges(iri, "HAS_DRAWING")
                if not _is_blank(name := graph.properties(edge.target).get("drawingName"))
            }
        )
        message = (
            "The PlantModel has no MetaData element, so a DEXPI reader does not find the drawing "
            "and plant metadata (drawing number, revision, dates) where DEXPI puts them; some of "
            "it may be elsewhere in the file, for example on the Drawing element."
        )
        evidence: dict[str, str] = {}
        if names:
            message += (
                " The Drawing element has the Name '" + "', '".join(names) + "', which is "
                "probably the drawing number."
            )
            evidence["drawingName"] = names[0]
        yield Violation(message=message, location=Location(iri=iri), evidence=evidence)


# ------------------------------------------------------------------------------------ META-FAIR-002


@register("META-FAIR-002")
def drawing_identification_missing(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: a ``MetaData`` node lacks a value for one of ``required_items``."""
    graph = ctx.kg.graph
    if graph is None:
        return
    items = _as_names(ctx.params["required_items"])
    for iri in graph.nodes("MetaData"):
        properties = graph.properties(iri)
        missing = [item for item in items if _is_blank(properties.get(item))]
        if missing:
            yield Violation(
                message="MetaData has no value for " + ", ".join(missing) + ".",
                location=Location(iri=iri),
                evidence={"missingItems": missing},
            )


# ------------------------------------------------------------------------------------ META-FAIR-003


def _is_iso_8601(text: str) -> bool:
    """Whether ``text`` parses as an ISO 8601 date or date-time (``datetime.fromisoformat``)."""
    stripped = text.strip()
    for parse in (datetime.fromisoformat, date.fromisoformat):
        try:
            parse(stripped)
        except ValueError:
            continue
        return True
    return False


@register("META-FAIR-003")
def creation_date_not_iso(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: ``creationDateRepresentation`` is absent or not an ISO 8601 date."""
    graph = ctx.kg.graph
    if graph is None:
        return
    for iri in graph.nodes("MetaData"):
        value = graph.properties(iri).get("creationDateRepresentation")
        if _is_blank(value):
            yield Violation(
                message="MetaData has no CreationDateRepresentation.",
                location=Location(iri=iri),
                evidence={"reason": "absent"},
            )
        elif not _is_iso_8601(str(value)):
            yield Violation(
                message=f"The MetaData creation date {str(value)!r} is not an ISO 8601 date or "
                "date-time.",
                location=Location(iri=iri),
                evidence={"reason": "not-iso-8601", "value": str(value)},
            )


# ------------------------------------------------------------------------------------ META-FAIR-004


@register("META-FAIR-004")
def drawing_without_revision(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: a ``Drawing`` node without the ``drawingRevision`` property."""
    graph = ctx.kg.graph
    if graph is None:
        return
    for iri in graph.nodes("Drawing"):
        if "drawingRevision" not in graph.properties(iri):
            yield Violation(
                message="The Drawing has no Revision attribute.",
                location=Location(iri=iri),
            )


# ------------------------------------------------------------------------------------ META-FAIR-005

_ORIGINATING_SYSTEM = ("originatingSystemVendor", "originatingSystemVersion")


@register("META-FAIR-005")
def originating_system_not_stated(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: ``DexpiModel`` lacks ``originatingSystemVendor`` or ``...Version``.

    One violation per absent property. A present but empty value is not reported: omission is the
    spec's way to transfer the null value, and a stated empty value is a conformance question.
    The message names the element and attribute as the file's version writes them (Proteus
    ``PlantInformation@OriginatingSystemVendor``, DEXPI XML ``EngineeringModel`` data
    ``OriginatingSystemVendorName``; the version profile).
    """
    graph = ctx.kg.graph
    if graph is None:
        return
    holder, *names = version_profile(ctx.dexpi_version).originating_system
    attributes = dict(zip(_ORIGINATING_SYSTEM, names, strict=True))
    for iri in graph.nodes("DexpiModel"):
        properties = graph.properties(iri)
        # Two official examples name the system but give neither vendor nor version (KD-6).
        known = (
            not _is_blank(properties.get("originatingSystem"))
            and _ORIGINATING_SYSTEM[0] not in properties
            and _ORIGINATING_SYSTEM[1] not in properties
        )
        for name in _ORIGINATING_SYSTEM:
            if name not in properties:
                evidence: dict[str, str] = {"property": name}
                if known:
                    evidence["knownDeviation"] = "KD-6"
                yield Violation(
                    message=f"{holder} has no {attributes[name]} attribute, so the exporting "
                    "tool is not identified.",
                    location=Location(iri=iri),
                    evidence=evidence,
                )


# ------------------------------------------------------------------------------------ META-FAIR-006


@register("META-FAIR-006")
def export_date_in_future(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: ``exportDate`` and ``exportTime`` lie after the reference time.

    The reference time is the parameter ``reference_time`` when it is set, otherwise the build
    timestamp of the run (``BuildInfo.build_timestamp``), never the wall clock. Without either (the
    timestamps are disabled) the rule cannot fire. A date or time that does not parse is left to
    the category A rules.
    """
    graph = ctx.kg.graph
    if graph is None:
        return
    configured = ctx.params.get("reference_time")
    reference_text = configured if isinstance(configured, str) else graph.build_info.build_timestamp
    if reference_text is None:
        return
    reference = parse_instant(reference_text)
    if reference is None:
        raise ValueError(f"reference_time {reference_text!r} is not an ISO 8601 instant")
    for iri in graph.nodes("DexpiModel"):
        properties = graph.properties(iri)
        export_date = properties.get("exportDate")
        if _is_blank(export_date):
            continue
        export_time = properties.get("exportTime")
        text = str(export_date).strip()
        if not _is_blank(export_time):
            text = f"{text}T{str(export_time).strip()}"
        exported = parse_instant(text)
        if exported is not None and exported > reference:
            yield Violation(
                message=f"The export date and time {text} lie after the reference time "
                f"{reference_text}.",
                location=Location(iri=iri),
                evidence={"exportDateTime": text, "referenceTime": reference_text},
            )


# ------------------------------------------------------------------------------------ META-FAIR-007

_PLANT_ITEM_CLASSES = ("Equipment", "PipingNetworkSystem", "ProcessInstrumentationFunction")


@register("META-FAIR-007")
def plant_items_without_persistent_id(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: plant items without ``persistentIdentifier``; one violation per file."""
    graph = ctx.kg.graph
    if graph is None:
        return
    missing: set[str] = set()
    total = 0
    for label in _PLANT_ITEM_CLASSES:
        for iri in graph.nodes(label):
            if iri in missing:
                continue
            total += 1
            if _is_blank(graph.properties(iri).get("persistentIdentifier")):
                missing.add(iri)
    if not missing:
        return
    sample = sorted(missing)[:_SAMPLE_SIZE]
    yield Violation(
        message=f"{len(missing)} of {total} plant items (Equipment, PipingNetworkSystem, "
        "ProcessInstrumentationFunction) have no PersistentID with an Identifier; "
        f"for example {', '.join(sample)}.",
        location=Location(iri=_model_node(graph)),
        evidence={"count": len(missing), "total": total, "sample": sample},
    )


# ------------------------------------------------------------------------------------ META-FAIR-008


@register("META-FAIR-008")
def provenance_incomplete(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: a node or edge lacks a provenance property that the schema requires.

    The required set is read from the schema (group ``provenance``, applying to all nodes or all
    edges, ``required: true``) plus the
    properties marked ``when-enabled`` while timestamps are enabled in the effective configuration.
    """
    graph = ctx.kg.graph
    if graph is None:
        return
    required = tuple(
        p.name
        for p in graph.schema.properties
        if p.group == "provenance"
        and ("allNodes" in p.applies_to or "allEdges" in p.applies_to)
        and (p.required is True or (p.required == "when-enabled" and ctx.timestamps_enabled))
    )
    elements: list[tuple[str, str]] = [("node", iri) for iri in graph.nodes()]
    elements.extend(("edge", edge.iri) for edge in graph.edges())
    for kind, iri in elements:
        provenance = graph.provenance(iri)
        missing = [
            name
            for name in required
            if (value := provenance.get(name)) is None
            or (value.__class__ is str and not value.strip())
        ]
        if missing:
            yield Violation(
                message=f"The {kind} {iri} has no value for the provenance "
                f"{'property' if len(missing) == 1 else 'properties'} {', '.join(missing)}.",
                location=Location(iri=iri),
                evidence={"missingProperties": missing, "elementKind": kind},
            )


# ------------------------------------------------------------------------------------ RDF view


_DCTERMS_NAMES = ("title", "description", "creator", "publisher", "issued", "modified")
_INDEXED_CLASSES = frozenset(
    {f"<{_PROV}Activity>", _DCAT_DATASET, _OWL_ONTOLOGY}
)  # the classes whose instances a rule asks for


class _RdfIndex:
    """The part of the triples that the rules on the RDF view read, built in one pass.

    Only the predicates the three rules ask about are kept (the other triples are the bulk of
    the view and nobody reads them here): ``pairs`` maps a subject to its ``(predicate, object)``
    pairs of those predicates, ``typed`` maps a class term to the subjects of that type.
    """

    def __init__(self, triples: Iterable[tuple[str, str, str]], term_namespace: str) -> None:
        wanted = {
            f"<{_PROV}wasAssociatedWith>",
            f"<{_PROV}wasGeneratedBy>",
            f"<{_PROV}startedAtTime>",
            f"<{term_namespace}analyserVersion>",
            f"<{term_namespace}sourceXpath>",
            *(f"<{_DCTERMS}{name}>" for name in _DCTERMS_NAMES),
        }
        self.pairs: dict[str, list[tuple[str, str]]] = {}
        self.typed: dict[str, list[str]] = {}
        for subject, predicate, obj in triples:
            if predicate == _RDF_TYPE:
                if obj in _INDEXED_CLASSES:
                    self.typed.setdefault(obj, []).append(subject)
            elif predicate in wanted:
                self.pairs.setdefault(subject, []).append((predicate, obj))

    def of_type(self, class_term: str) -> list[str]:
        return sorted(set(self.typed.get(class_term, ())))

    def objects(self, subject: str, predicate: str) -> list[str]:
        return [o for p, o in self.pairs.get(subject, ()) if p == predicate]

    def has(self, subject: str, *predicates: str) -> bool:
        wanted = set(predicates)
        return any(p in wanted for p, _ in self.pairs.get(subject, ()))


def _index_of(ctx: RuleContext) -> _RdfIndex:
    """The shared index of the file's triples (built once for the rules that read it)."""
    terms = ctx.kg.schema.info.term_namespace
    return ctx.kg.rdf_derived("metadata-index", lambda triples: _RdfIndex(triples, terms))


def _term(namespace: str, name: str) -> str:
    return f"<{namespace}{name}>"


# ------------------------------------------------------------------------------------ META-FAIR-009


@register("META-FAIR-009")
def generating_activity_missing(ctx: RuleContext) -> Iterator[Violation]:
    """RDF view: the build activity, its agent and the ``prov:wasGeneratedBy`` links.

    Checks, as one finding per file listing the problems: (1) a ``prov:Activity`` exists that is
    ``prov:wasAssociatedWith`` an agent carrying the project term ``analyserVersion``; (2) while
    timestamps are enabled, that activity has ``prov:startedAtTime``; (3) every resource with a
    ``sourceXpath`` (a node or an edge record) points to an activity through
    ``prov:wasGeneratedBy``.
    """
    index = _index_of(ctx)
    terms = ctx.kg.schema.info.term_namespace
    associated = _term(_PROV, "wasAssociatedWith")
    generated = _term(_PROV, "wasGeneratedBy")
    activities = set(index.of_type(_term(_PROV, "Activity")))
    problems: list[str] = []
    versioned = [
        activity
        for activity in sorted(activities)
        if any(
            index.has(agent, _term(terms, "analyserVersion"))
            for agent in index.objects(activity, associated)
        )
    ]
    if not activities:
        problems.append("no prov:Activity for the build")
    elif not versioned:
        problems.append("no build activity is prov:wasAssociatedWith an agent with analyserVersion")
    elif ctx.timestamps_enabled and not any(
        index.has(activity, _term(_PROV, "startedAtTime")) for activity in versioned
    ):
        problems.append("the build activity has no prov:startedAtTime")
    unlinked = sorted(
        subject
        for subject in index.pairs
        if index.has(subject, _term(terms, "sourceXpath"))
        and not any(o in activities for o in index.objects(subject, generated))
    )
    if unlinked:
        problems.append(
            f"{len(unlinked)} resources with provenance have no prov:wasGeneratedBy link to the "
            f"build activity (for example {unlinked[0]})"
        )
    if problems:
        yield Violation(
            message="The generating activity is not recorded completely in the RDF view: "
            + "; ".join(problems)
            + ".",
            evidence={"problems": problems, "unlinkedCount": len(unlinked)},
        )


# ------------------------------------------------------------------------------------ META-FAIR-010


@register("META-FAIR-010")
def no_licence(ctx: RuleContext) -> Iterator[Violation]:
    """Run metadata: no licence statement.

    The tool licence identifier (every export carries it, requirement FR-EXP-005) must be present,
    and the data licence identifier must not be blank when one is configured. A data licence that
    is not configured (``None``) is not a fault. One violation per missing item. Only the run
    metadata is checked: the export artefacts are not visible to a rule.
    """
    run = ctx.kg.run
    if _is_blank(run.tool_license):
        yield Violation(
            message="The run metadata carries no licence identifier for the tool, so no export "
            "can state one (Turtle dcterms:license, GraphML graph key, Neo4j manifest entry).",
            evidence={"missingItem": "toolLicense"},
        )
    if run.data_license is not None and _is_blank(run.data_license):
        yield Violation(
            message="The configured data licence identifier is blank, so no export can state it.",
            evidence={"missingItem": "dataLicense"},
        )


# ------------------------------------------------------------------------------------ META-FAIR-011


@register("META-FAIR-011")
def no_version_metadata(ctx: RuleContext) -> Iterator[Violation]:
    """Run metadata: the analyser version, schema version or DEXPI source version is missing.

    One violation per missing item. Only the run metadata is checked (see META-FAIR-010).
    """
    run = ctx.kg.run
    missing: list[tuple[str, str]] = []
    if _is_blank(run.analyser_version):
        missing.append(("analyserVersion", "analyser version"))
    if _is_blank(run.schema_version):
        missing.append(("schemaVersion", "knowledge graph schema version"))
    if not run.dexpi_versions or any(_is_blank(v) for v in run.dexpi_versions):
        missing.append(("dexpiVersions", "DEXPI source version"))
    for key, label in missing:
        yield Violation(
            message=f"The run metadata has no {label}.",
            evidence={"missingItem": key},
        )


# ------------------------------------------------------------------------------------ META-FAIR-012


@register("META-FAIR-012")
def no_dataset_declaration(ctx: RuleContext) -> Iterator[Violation]:
    """RDF view: neither an ``owl:Ontology`` with the schema IRI nor a named ``dcat:Dataset``."""
    index = _index_of(ctx)
    ontology = f"<{ctx.kg.schema.info.ontology_iri}>"
    declared_ontology = ontology in index.of_type(_OWL_ONTOLOGY)
    named_dataset = any(not s.startswith("_:") for s in index.of_type(_DCAT_DATASET))
    if not (declared_ontology or named_dataset):
        yield Violation(
            message=f"The RDF view declares neither an owl:Ontology with the IRI {ontology} nor "
            "a dcat:Dataset with an IRI, so the metadata attach to nothing identified.",
            evidence={"ontologyIri": ctx.kg.schema.info.ontology_iri},
        )


# ------------------------------------------------------------------------------------ META-FAIR-013


@register("META-FAIR-013")
def no_descriptive_metadata(ctx: RuleContext) -> Iterator[Violation]:
    """RDF view: the dataset lacks a title, a description, a creator or publisher, or a date.

    The dataset is each ``dcat:Dataset`` resource; if there is none, each ``owl:Ontology``
    resource (META-FAIR-012 reports the case of neither). An issued or modified date is expected
    only while timestamps are enabled. One violation per file (emission ``per-file``, rule version
    2.0.0): its message lists every missing item of every dataset, in the fixed order title,
    description, creator or publisher, date. It has no location detail, so its identifier is
    computed from the rule and the file only and does not change with the missing items.
    """
    index = _index_of(ctx)
    datasets = index.of_type(_DCAT_DATASET) or index.of_type(_OWL_ONTOLOGY)
    items: list[tuple[str, str, tuple[str, ...]]] = [
        ("title", "title", ("title",)),
        ("description", "description", ("description",)),
        ("creator", "creator or publisher", ("creator", "publisher")),
    ]
    if ctx.timestamps_enabled:
        items.append(("issued", "issued or modified date", ("issued", "modified")))
    parts: list[str] = []
    lacking: list[str] = []
    missing_keys: list[str] = []
    for dataset in datasets:
        missing = [
            (key, label, names)
            for key, label, names in items
            if not index.has(dataset, *(_term(_DCTERMS, n) for n in names))
        ]
        if not missing:
            continue
        lacking.append(dataset)
        listed = ", ".join(f"no {label} (dcterms:{'/'.join(names)})" for _, label, names in missing)
        parts.append(f"the dataset {dataset} has {listed}")
        missing_keys += [key for key, _, _ in missing if key not in missing_keys]
    if parts:
        text = "; ".join(parts)
        yield Violation(
            message=f"The dataset declaration is incomplete: {text}.",
            evidence={
                "datasets": lacking,
                "missingItems": [key for key, _, _ in items if key in missing_keys],
            },
        )
