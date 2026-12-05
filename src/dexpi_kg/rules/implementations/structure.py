"""Category C rules (KG-STRUCT): structure of the knowledge graph.

The first reference rule of the engine for the ``kg`` layer: KG-STRUCT-009, chosen because it needs
only the node and edge lists and has no parameter.
"""

from __future__ import annotations

import functools
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import datetime

from dexpi_kg.export.options import ExportOptions
from dexpi_kg.export.turtle import RDF, RDFS, is_valid_iri, rdf_view
from dexpi_kg.kg.graph import Edge, GraphView, KnowledgeGraph
from dexpi_kg.rules.base import Location, Violation
from dexpi_kg.rules.context import RuleContext
from dexpi_kg.rules.registry import register
from dexpi_kg.schema.types import ALL_EDGES, ALL_NODES, Schema


@register("KG-STRUCT-009")
def isolated_node(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: a node with degree 0 over all relationship types."""
    graph = ctx.kg.graph
    if graph is None:
        return
    for iri in graph.nodes():  # IRI order
        if ctx.kg.degrees[iri] == 0:
            yield Violation(
                message=f"The node {iri} (class {graph.label(iri)}) has no edge.",
                location=Location(iri=iri),
                evidence={"label": graph.label(iri)},
            )


# ---------------------------------------------------------------------------------------------
# Shared helpers


def _declared_nodes(graph: KnowledgeGraph) -> tuple[str, ...]:
    """The nodes that carry data, in IRI order.

    NetworkX creates an implicit node, without data, for an edge endpoint that was never added.
    The wrapper has no list of declared nodes, so a node is declared when its label can be read
    (``KnowledgeGraph.label`` raises ``KeyError`` for an implicit node).
    """
    declared: list[str] = []
    for iri in graph.nodes():
        try:
            graph.label(iri)
        except KeyError:
            continue
        declared.append(iri)
    return tuple(declared)


def _class_closure(schema: Schema) -> dict[str, frozenset[str]]:
    """Each class name to the class itself and all its ancestors (a cycle does not loop)."""
    parents = {c.name: c.parents for c in schema.classes}
    closure: dict[str, frozenset[str]] = {}
    for name in parents:
        seen: set[str] = {name}
        stack = list(parents[name])
        while stack:
            current = stack.pop()
            if current in seen:
                continue
            seen.add(current)
            stack.extend(parents.get(current, ()))
        closure[name] = frozenset(seen)
    return closure


def _strongly_connected_components(
    nodes: Iterable[str], successors: Mapping[str, Sequence[str]]
) -> list[list[str]]:
    """Tarjan's algorithm without recursion; the components in discovery order."""
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    on_stack: set[str] = set()
    stack: list[str] = []
    components: list[list[str]] = []
    counter = 0
    for root in nodes:
        if root in index:
            continue
        work: list[tuple[str, int]] = [(root, 0)]
        while work:
            node, position = work.pop()
            if position == 0:
                index[node] = low[node] = counter
                counter += 1
                stack.append(node)
                on_stack.add(node)
            followers = successors.get(node, ())
            descended = False
            for offset in range(position, len(followers)):
                follower = followers[offset]
                if follower not in index:
                    work.append((node, offset + 1))
                    work.append((follower, 0))
                    descended = True
                    break
                if follower in on_stack:
                    low[node] = min(low[node], index[follower])
            if descended:
                continue
            if low[node] == index[node]:
                component: list[str] = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(member)
                    if member == node:
                        break
                components.append(component)
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
    return components


# ---------------------------------------------------------------------------------------------
# Schema rules (subject kg-schema, run-scoped)


@register("KG-STRUCT-001")
def unconnected_schema_term(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg`` (schema): a class or relationship type that is an isolated vertex.

    The schema graph has the classes and relationship types as vertices; its edges are parent
    links and the links of a relationship to its domain, range and ``*_includes`` classes.
    """
    schema = ctx.kg.schema
    declared = {c.name for c in schema.classes}
    linked: dict[str, int] = dict.fromkeys(declared, 0)  # relationships at a class
    hierarchy: set[str] = set()  # classes with a parent or a child
    for cls in schema.classes:
        for parent in cls.parents:
            if parent in declared:
                hierarchy.add(cls.name)
                hierarchy.add(parent)
    endpoints: dict[str, set[str]] = {}
    for rel in schema.relationships:
        ends = {rel.domain, rel.range, *rel.domain_includes, *rel.range_includes} & declared
        endpoints[rel.name] = ends
        for end in ends:
            linked[end] += 1
    for cls in schema.classes:
        if linked[cls.name] == 0 and cls.name not in hierarchy:
            yield Violation(
                message=(
                    f"The class {cls.name} is in no relationship and has neither a parent nor "
                    "a child."
                ),
                evidence={"kind": "class", "name": cls.name},
            )
    for rel in schema.relationships:
        ends = endpoints[rel.name]
        if all(linked[end] == 1 and end not in hierarchy for end in ends):
            yield Violation(
                message=(
                    f"The relationship type {rel.name} connects only classes that have no other "
                    "relationship, parent or child."
                ),
                evidence={"kind": "relationship", "name": rel.name},
            )


@register("KG-STRUCT-002")
def undeclared_schema_reference(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg`` (schema): a used name that the schema does not declare, per kind."""
    schema = ctx.kg.schema
    classes = {c.name for c in schema.classes}
    relationships = {r.name for r in schema.relationships}
    properties = {p.name for p in schema.properties}
    enumerations = {e.name for e in schema.enumerations}
    projections = {p.name for p in schema.projections}

    def missing(
        kind: str, names: Iterable[str], declared: set[str], owner: str, where: str
    ) -> Iterator[Violation]:
        for name in names:
            if name not in declared:
                yield Violation(
                    message=f"{owner} names the undeclared {kind} {name} in {where}.",
                    evidence={"kind": kind, "name": name, "owner": owner, "field": where},
                )

    for cls in schema.classes:
        owner = f"The class {cls.name}"
        yield from missing("class", cls.parents, classes, owner, "parents")
        yield from missing("property", cls.properties, properties, owner, "properties")
        if cls.identifier_property is not None:
            yield from missing(
                "property", [cls.identifier_property], properties, owner, "identifier_property"
            )
    for rel in schema.relationships:
        owner = f"The relationship type {rel.name}"
        yield from missing("class", [rel.domain], classes, owner, "domain")
        yield from missing("class", [rel.range], classes, owner, "range")
        yield from missing("class", rel.domain_includes, classes, owner, "domain_includes")
        yield from missing("class", rel.range_includes, classes, owner, "range_includes")
        yield from missing("property", rel.properties, properties, owner, "properties")
        yield from missing("projection", rel.projections, projections, owner, "projections")
    for prop in schema.properties:
        owner = f"The property {prop.name}"
        for target in prop.applies_to:
            if target in (ALL_NODES, ALL_EDGES) or target in classes or target in relationships:
                continue
            yield Violation(
                message=(
                    f"{owner} names the undeclared class or relationship type {target} in "
                    "applies_to."
                ),
                evidence={
                    "kind": "class or relationship",
                    "name": target,
                    "owner": owner,
                    "field": "applies_to",
                },
            )
        if prop.enumeration is not None:
            yield from missing(
                "enumeration", [prop.enumeration], enumerations, owner, "enumeration"
            )
    for projection in schema.projections:
        owner = f"The projection {projection.name}"
        yield from missing(
            "relationship", projection.relationships, relationships, owner, "relationships"
        )


@register("KG-STRUCT-003")
def class_hierarchy_cycle(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg`` (schema): strongly connected components of the parents relation."""
    schema = ctx.kg.schema
    declared = {c.name for c in schema.classes}
    successors = {c.name: [p for p in c.parents if p in declared] for c in schema.classes}
    for component in _strongly_connected_components(sorted(declared), successors):
        members = sorted(component)
        if len(members) == 1 and members[0] not in successors[members[0]]:
            continue
        if len(members) == 1:
            message = f"The class {members[0]} is its own parent."
        else:
            message = f"The classes {', '.join(members)} form a cycle of parents."
        yield Violation(message=message, evidence={"classes": members})


@register("KG-STRUCT-004")
def relationship_without_domain_or_range(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg`` (schema): a relationship type whose domain or range is empty or undeclared."""
    schema = ctx.kg.schema
    classes = {c.name for c in schema.classes}
    for rel in schema.relationships:
        problems: list[str] = []
        for role, name in (("domain", rel.domain), ("range", rel.range)):
            if not name.strip():
                problems.append(f"has no {role}")
            elif name not in classes:
                problems.append(f"has the undeclared {role} {name}")
        if problems:
            yield Violation(
                message=f"The relationship type {rel.name} {' and '.join(problems)}.",
                evidence={"name": rel.name, "domain": rel.domain, "range": rel.range},
            )


_SEVERAL_NAMES = re.compile(r"[\s,;|/&]")


@register("KG-STRUCT-005")
def several_domains_or_ranges(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg`` (schema and the generated vocabulary).

    A relationship type is reported when its ``domain`` or ``range`` is not a single name (several
    names in one text), or when the generated vocabulary carries more than one ``rdfs:domain`` or
    ``rdfs:range`` for the property of the relationship.
    """
    schema = ctx.kg.schema
    options = ExportOptions(
        base_iri=schema.info.base_namespace, data_license=None, include_timestamp=False
    )
    view = GraphView(
        schema_version=schema.version,
        build_info=ctx.kg.build_info,
        documents=(),
        nodes=(),
        edges=(),
    )
    counts: dict[tuple[str, str], int] = {}
    for subject, predicate, _ in rdf_view(view, schema, options):
        if predicate in (f"<{RDFS}domain>", f"<{RDFS}range>"):
            key = (subject, predicate)
            counts[key] = counts.get(key, 0) + 1
    for rel in schema.relationships:
        subject = f"<{options.term_namespace}{rel.rdf_name}>"
        problems: list[str] = []
        for role, name in (("domain", rel.domain), ("range", rel.range)):
            triples = counts.get((subject, f"<{RDFS}{role}>"), 0)
            if _SEVERAL_NAMES.search(name.strip()):
                problems.append(f"the {role} {name!r} lists several names")
            elif triples > 1:
                problems.append(f"the generated vocabulary has {triples} rdfs:{role} values")
        if problems:
            yield Violation(
                message=f"The relationship type {rel.name}: {'; '.join(problems)}.",
                evidence={"name": rel.name, "domain": rel.domain, "range": rel.range},
            )


# ---------------------------------------------------------------------------------------------
# Utilisation (per-file metrics)


def _percent(used: int, total: int) -> str:
    return f"{100.0 * used / total:.1f}"


def _utilisation_violation(
    *, what: str, used: int, total: int, missing: Sequence[str], min_ratio: float
) -> Iterator[Violation]:
    if total == 0 or used / total >= min_ratio:
        return
    percent = _percent(used, total)
    yield Violation(
        message=(
            f"{used} of {total} schema {what} are instantiated ({percent} percent), below the "
            f"minimum of {100.0 * min_ratio:.1f} percent."
        ),
        evidence={
            "ratioPercent": percent,
            "instantiated": used,
            "total": total,
            "minRatio": f"{min_ratio:g}",
            "missing": list(missing),
        },
    )


@register("KG-STRUCT-007")
def class_utilisation(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: instantiated classes over schema classes (Seo et al., metric 1).

    An abstract class counts as instantiated when a class below it has a node; a concrete class
    counts only with a node of its own.
    """
    graph = ctx.kg.graph
    if graph is None:
        return
    schema = ctx.kg.schema
    excluded = set(_as_names(ctx.params["exclude_terms"]))
    closure = _class_closure(schema)
    used = {graph.label(iri) for iri in _declared_nodes(graph)}
    below_used: set[str] = set()
    for label in used:
        below_used |= closure.get(label, frozenset())
    names = [c.name for c in schema.classes if c.name not in excluded]
    abstract = {c.name for c in schema.classes if c.abstract}
    instantiated = [n for n in names if n in used or (n in abstract and n in below_used)]
    missing = sorted(set(names) - set(instantiated))
    yield from _utilisation_violation(
        what="classes",
        used=len(instantiated),
        total=len(names),
        missing=missing,
        min_ratio=float(_as_number(ctx.params["min_ratio"])),
    )


@register("KG-STRUCT-008")
def relationship_utilisation(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: instantiated relationship types over schema relationship types (metric 2)."""
    graph = ctx.kg.graph
    if graph is None:
        return
    excluded = set(_as_names(ctx.params["exclude_terms"]))
    names = [r.name for r in ctx.kg.schema.relationships if r.name not in excluded]
    used = {edge.type for edge in graph.edges()}
    instantiated = [n for n in names if n in used]
    yield from _utilisation_violation(
        what="relationship types",
        used=len(instantiated),
        total=len(names),
        missing=sorted(set(names) - set(instantiated)),
        min_ratio=float(_as_number(ctx.params["min_ratio"])),
    )


def _as_names(value: object) -> tuple[str, ...]:
    if isinstance(value, tuple):
        return tuple(str(v) for v in value)
    return ()


def _as_number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise TypeError(f"expected a number, got {value!r}")
    return float(value)


# ---------------------------------------------------------------------------------------------
# Instance rules


@register("KG-STRUCT-010")
def dangling_edge(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: an edge with an endpoint that is not a declared node."""
    graph = ctx.kg.graph
    if graph is None:
        return
    declared = set(_declared_nodes(graph))
    for edge in graph.edges():
        absent = [
            f"{role} {iri}"
            for role, iri in (("source", edge.source), ("target", edge.target))
            if iri not in declared
        ]
        if absent:
            yield Violation(
                message=(
                    f"The edge {edge.iri} ({edge.type}) refers to a node that is not in the "
                    f"graph: {', '.join(absent)}."
                ),
                location=Location(iri=edge.iri),
                evidence={"type": edge.type, "source": edge.source, "target": edge.target},
            )


@register("KG-STRUCT-011")
def undeclared_label_or_type(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: a node label or an edge type that the schema does not declare."""
    graph = ctx.kg.graph
    if graph is None:
        return
    schema = ctx.kg.schema
    classes = {c.name for c in schema.classes}
    relationships = {r.name for r in schema.relationships}
    for iri in _declared_nodes(graph):
        label = graph.label(iri)
        if label not in classes:
            yield Violation(
                message=f"The node {iri} has the label {label}, which the schema does not declare.",
                location=Location(iri=iri),
                evidence={"label": label},
            )
    for edge in graph.edges():
        if edge.type not in relationships:
            yield Violation(
                message=(
                    f"The edge {edge.iri} has the type {edge.type}, which the schema does not "
                    "declare."
                ),
                location=Location(iri=edge.iri),
                evidence={"type": edge.type},
            )


@register("KG-STRUCT-012")
def node_without_label(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: a node whose ``displayName`` is missing or blank."""
    graph = ctx.kg.graph
    if graph is None:
        return
    for iri in _declared_nodes(graph):
        value = graph.properties(iri).get("displayName")
        if not isinstance(value, str) or not value.strip():
            yield Violation(
                message=f"The node {iri} (class {graph.label(iri)}) has no displayName.",
                location=Location(iri=iri),
                evidence={"label": graph.label(iri)},
            )


@register("KG-STRUCT-013")
def domain_and_range(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: the class of each endpoint is, or inherits from, the domain and the range.

    An undirected relationship type is accepted in either orientation, because the stored
    orientation carries no meaning. An endpoint with an undeclared label or without data is left
    to KG-STRUCT-010 and KG-STRUCT-011.
    """
    graph = ctx.kg.graph
    if graph is None:
        return
    schema = ctx.kg.schema
    closure = _class_closure(schema)
    relationships = {r.name: r for r in schema.relationships}
    labels: dict[str, str] = {}
    for iri in _declared_nodes(graph):
        label = graph.label(iri)
        if label in closure:
            labels[iri] = label
    for edge in graph.edges():
        rel = relationships.get(edge.type)
        if rel is None or edge.source not in labels or edge.target not in labels:
            continue
        source, target = labels[edge.source], labels[edge.target]
        forward = rel.domain in closure[source] and rel.range in closure[target]
        backward = (
            not rel.directed and rel.domain in closure[target] and rel.range in closure[source]
        )
        if forward or backward:
            continue
        yield Violation(
            message=(
                f"The edge {edge.iri} ({edge.type}) links a {source} to a {target}, but the "
                f"schema requires a {rel.domain} and a {rel.range}."
            ),
            location=Location(iri=edge.iri),
            evidence={
                "type": edge.type,
                "sourceLabel": source,
                "targetLabel": target,
                "domain": rel.domain,
                "range": rel.range,
            },
        )


_INTEGER_FORM = re.compile(r"^[+-]?[0-9]+$")
_DECIMAL_FORM = re.compile(r"^[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)$")
_DATETIME_FORM = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")


@functools.lru_cache(maxsize=4096)
def _is_date_time(value: str) -> bool:
    """Whether ``value`` is ``YYYY-MM-DDThh:mm:ssZ`` and a valid calendar time (cached: a run has
    one build timestamp, repeated on every node and edge)."""
    if _DATETIME_FORM.match(value) is None:
        return False
    try:
        datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


@functools.lru_cache(maxsize=8192)
def _text_fits(datatype: str, value: str) -> bool:
    """:func:`_fits_datatype` for a text (cached: the same few texts come back on every element,
    for example the document link)."""
    if datatype == "integer":
        return _INTEGER_FORM.match(value) is not None
    if datatype == "decimal":
        return _DECIMAL_FORM.match(value) is not None
    if datatype == "boolean":
        return value in ("true", "false")
    if datatype == "dateTime":
        return _is_date_time(value)
    if datatype == "iri":
        return is_valid_iri(value)
    return True


def _fits_datatype(datatype: str, value: object) -> bool:
    """Whether ``value`` is a lexical form of the schema datatype.

    ``string`` and ``json`` accept every value; an enumeration is not a datatype and is not
    checked here.
    """
    if isinstance(value, str):
        return _text_fits(datatype, value)
    if datatype in ("integer", "decimal"):
        return isinstance(value, int) and not isinstance(value, bool)
    if datatype == "boolean":
        return isinstance(value, bool)
    return datatype not in ("dateTime", "iri")


@register("KG-STRUCT-014")
def ill_typed_value(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: a property or provenance value that does not fit its schema datatype."""
    graph = ctx.kg.graph
    if graph is None:
        return
    # ``string`` and ``json`` accept every value, so only the other datatypes are looked at.
    datatypes = {
        p.name: p.datatype for p in ctx.kg.schema.properties if p.datatype not in ("string", "json")
    }
    edge_iris = [e.iri for e in graph.edges()]
    for iri in (*_declared_nodes(graph), *edge_iris):
        values = {**graph.properties(iri), **graph.provenance(iri)}
        for name, value in values.items():
            datatype = datatypes.get(name)
            if datatype is None or _fits_datatype(datatype, value):
                continue
            yield Violation(
                message=(
                    f"The property {name} of {iri} has the value {value!r}, which is not a "
                    f"lexical form of the datatype {datatype}."
                ),
                location=Location(iri=iri),
                evidence={"property": name, "datatype": datatype, "value": str(value)},
            )


@register("KG-STRUCT-015")
def duplicated_node(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: nodes with the same ``(sourceFile, sourceXpath)``.

    ``SourceDocument`` nodes are left out: they carry the provenance of the root element.
    """
    graph = ctx.kg.graph
    if graph is None:
        return
    groups: dict[tuple[str, str], list[str]] = {}
    for iri in _declared_nodes(graph):
        if graph.label(iri) == "SourceDocument":
            # The document node stands for the file, not for an element: the builder gives it
            # the provenance of the root element, which DexpiModel also carries.
            continue
        provenance = graph.provenance(iri)
        key = (str(provenance["sourceFile"]), str(provenance["sourceXpath"]))
        groups.setdefault(key, []).append(iri)
    for (source_file, xpath), members in sorted(groups.items()):
        if len(members) > 1:
            yield Violation(
                message=(
                    f"{len(members)} nodes stand for the element {xpath} of {source_file}: "
                    f"{', '.join(members)}."
                ),
                location=Location(iri=members[0]),
                evidence={"sourceXpath": xpath, "nodes": members},
            )


@register("KG-STRUCT-016")
def composition_not_a_forest(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: a cycle of composition edges, or a node with too many composition parents."""
    graph = ctx.kg.graph
    if graph is None:
        return
    schema = ctx.kg.schema
    composition = {r.name for r in schema.relationships if r.composition}
    hierarchy = next((h for h in schema.hierarchies if h.name == "composition"), None)
    max_parents = hierarchy.max_parents if hierarchy and hierarchy.max_parents else 1
    successors: dict[str, list[str]] = {}
    parents: dict[str, list[str]] = {}
    for edge in graph.edges():
        if edge.type in composition:
            successors.setdefault(edge.source, []).append(edge.target)
            parents.setdefault(edge.target, []).append(edge.source)
    for component in _strongly_connected_components(sorted(successors), successors):
        members = sorted(component)
        if len(members) == 1 and members[0] not in successors.get(members[0], ()):
            continue
        yield Violation(
            message=f"The composition edges form a cycle through {len(members)} node(s): "
            f"{', '.join(members)}.",
            location=Location(iri=members[0]),
            evidence={"nodes": members},
        )
    for iri in sorted(parents):
        if len(parents[iri]) > max_parents:
            yield Violation(
                message=(
                    f"The node {iri} has {len(parents[iri])} composition parents, but the "
                    f"schema allows {max_parents}."
                ),
                location=Location(iri=iri),
                evidence={"parents": sorted(parents[iri]), "maxParents": max_parents},
            )


@register("KG-STRUCT-017")
def small_component(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: weakly connected components other than the largest, up to ``max_size``."""
    graph = ctx.kg.graph
    if graph is None:
        return
    max_size = int(_as_number(ctx.params["max_size"]))
    parent: dict[str, str] = {iri: iri for iri in graph.nodes()}

    def find(item: str) -> str:
        root = item
        while parent[root] != root:
            root = parent[root]
        while parent[item] != root:
            parent[item], item = root, parent[item]
        return root

    for edge in graph.edges():
        for end in (edge.source, edge.target):
            parent.setdefault(end, end)
        a, b = find(edge.source), find(edge.target)
        if a != b:
            parent[max(a, b)] = min(a, b)
    members: dict[str, list[str]] = {}
    for iri in parent:
        members.setdefault(find(iri), []).append(iri)
    if len(members) < 2:
        return
    ordered = sorted(members.values(), key=lambda m: (-len(m), min(m)))
    distribution: dict[int, int] = {}
    for component in ordered:
        distribution[len(component)] = distribution.get(len(component), 0) + 1
    summary = [f"{size}:{count}" for size, count in distribution.items()]
    for component in ordered[1:]:
        if len(component) <= max_size:
            nodes = sorted(component)
            yield Violation(
                message=(
                    f"A component of {len(nodes)} node(s) is detached from the largest one "
                    f"({len(ordered[0])} nodes); it contains {', '.join(nodes)}."
                ),
                location=Location(iri=nodes[0]),
                evidence={
                    "size": len(nodes),
                    "nodes": nodes,
                    "componentCount": len(ordered),
                    "componentSizeDistribution": summary,
                },
            )


#: The association types of plant-structure membership: "is a part of" / "is a collection
#: including" (ParentStructure) and "is located in" / "is the location of" (PlantArea, PlantSystem,
#: PlantTrain); spec13 6.3.4, 6.6.2, 6.7.2, 6.11.2, 6.13.2, 6.14.2, 6.16.2, 6.17.2 (tables).
_PLANT_STRUCTURE_ASSOCIATIONS: frozenset[str] = frozenset(
    {"is a part of", "is a collection including", "is located in", "is the location of"}
)


def _plant_structure_membership(graph: KnowledgeGraph, schema: Schema, edge: Edge) -> bool:
    """Whether an ``ASSOCIATED_WITH`` edge links a PlantStructureItem with one of its members."""
    if edge.type != "ASSOCIATED_WITH":
        return False
    if graph.properties(edge.iri).get("associationType") not in _PLANT_STRUCTURE_ASSOCIATIONS:
        return False
    return any(
        schema.is_a(graph.label(end), "PlantStructureItem") for end in (edge.source, edge.target)
    )


@register("KG-STRUCT-018")
def supernode(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg``: a node linked to more than ``max_degree`` distinct other nodes.

    Composition edges and plant-structure membership edges are left out; the links between the
    same two nodes (an association and its inverse, or several edges) count as one.
    """
    graph = ctx.kg.graph
    if graph is None:
        return
    maximum = int(_as_number(ctx.params["max_degree"]))
    excluded = set(_as_names(ctx.params["excluded_classes"]))
    schema = ctx.kg.schema
    composition = {r.name for r in schema.relationships if r.composition}
    neighbours: dict[str, set[str]] = {}
    for edge in graph.edges():
        if edge.type in composition or edge.source == edge.target:
            continue
        if _plant_structure_membership(graph, schema, edge):
            continue
        neighbours.setdefault(edge.source, set()).add(edge.target)
        neighbours.setdefault(edge.target, set()).add(edge.source)
    declared = set(_declared_nodes(graph))
    for iri in sorted(neighbours):
        degree = len(neighbours[iri])
        if degree <= maximum or iri not in declared:
            continue
        label = graph.label(iri)
        if label in excluded:
            continue
        yield Violation(
            message=(
                f"The node {iri} (class {label}) is linked to {degree} distinct other nodes apart "
                f"from composition and plant-structure membership, more than {maximum}."
            ),
            location=Location(iri=iri),
            evidence={"degree": degree, "maxDegree": maximum, "label": label},
        )


@register("KG-STRUCT-019")
def blank_node_or_reification(ctx: RuleContext) -> Iterator[Violation]:
    """Layer ``kg`` (subject ``rdf-view``): blank nodes and avoidable ``rdf:Statement`` resources.

    Exempt is the provenance reifier of decision record 0007: a statement whose subject is a
    minted edge IRI (``{base}id/e...``) with exactly one ``rdf:subject``, ``rdf:predicate`` and
    ``rdf:object`` whose triple is also asserted.
    """
    triples = ctx.kg.rdf_triples
    instance_namespace = ExportOptions(
        base_iri=ctx.kg.schema.info.base_namespace
    ).instance_namespace
    rdf_type = f"<{RDF}type>"
    statement = f"<{RDF}Statement>"
    part_names = {f"<{RDF}{part}>": part for part in ("subject", "predicate", "object")}
    parts: dict[str, dict[str, list[str]]] = {}
    statements: list[str] = []
    blanks: set[str] = set()
    # The anchor of a blank node: the smallest (subject, predicate) of a triple that points to it
    # from a node with a name, else the smallest (predicate, object) of a triple that leaves it to
    # one. Parsers give blank nodes random labels, so a label never enters a message or location.
    incoming: dict[str, tuple[str, str]] = {}
    outgoing: dict[str, tuple[str, str]] = {}
    # One pass; the quick tests come first, as nearly every triple needs none of the branches.
    for subject, predicate, obj in triples:
        if subject.startswith("_:"):
            blanks.add(subject)
            if not obj.startswith("_:"):
                outgoing[subject] = min(outgoing.get(subject, (predicate, obj)), (predicate, obj))
        if obj.startswith("_:"):
            blanks.add(obj)
            if not subject.startswith("_:"):
                incoming[obj] = min(incoming.get(obj, (subject, predicate)), (subject, predicate))
        part = part_names.get(predicate)
        if part is not None:
            parts.setdefault(subject, {}).setdefault(part, []).append(obj)
        elif predicate == rdf_type and obj == statement:
            statements.append(subject)
    # Which reified triples are asserted: collect the ones to look for, then one pass over the
    # triples (a set of every triple would cost more memory than the view's own tuples).
    wanted: set[tuple[str, str, str]] = set()
    for subject in statements:
        found = parts.get(subject, {})
        if all(len(found.get(p, ())) == 1 for p in part_names.values()):
            wanted.add((found["subject"][0], found["predicate"][0], found["object"][0]))
    asserted = {triple for triple in triples if triple in wanted} if wanted else set()

    def describe(term: str) -> tuple[str, Location, dict[str, str]]:
        """A description of a blank node that does not depend on its label."""
        if term in incoming:
            named, via = incoming[term]
            return (
                f"the blank node that {named} points to through {via}",
                Location(iri=named.strip("<>")) if named.startswith("<") else Location(),
                {"referencedBy": named, "predicate": via},
            )
        if term in outgoing:
            predicate, value = outgoing[term]
            return (
                f"the blank node with {predicate} {value}",
                Location(),
                {"predicate": predicate, "object": value},
            )
        return "a blank node without a named neighbour", Location(), {}

    for term in sorted(blanks, key=lambda t: (describe(t)[0], t)):
        text, where, anchor = describe(term)
        yield Violation(
            message=f"The RDF view contains {text}.",
            location=where,
            evidence={"kind": "blank node", **anchor},
        )
    for subject in sorted(set(statements)):
        found = parts.get(subject, {})
        minted = subject.startswith(f"<{instance_namespace}e")
        single = all(len(found.get(p, ())) == 1 for p in ("subject", "predicate", "object"))
        exempt = (
            minted
            and single
            and (found["subject"][0], found["predicate"][0], found["object"][0]) in asserted
        )
        if exempt:
            continue
        reason = (
            "its subject is not a minted edge IRI"
            if not minted
            else "it lacks exactly one rdf:subject, rdf:predicate and rdf:object"
            if not single
            else "the reified triple is not asserted"
        )
        if subject.startswith("_:"):
            text, where, anchor = describe(subject)
            yield Violation(
                message=(
                    f"{text[0].upper()}{text[1:]} is an rdf:Statement that is not the provenance "
                    f"reifier: {reason}."
                ),
                location=where,
                evidence={"kind": "rdf:Statement", "reason": reason, **anchor},
            )
            continue
        yield Violation(
            message=f"{subject} is an rdf:Statement that is not the provenance reifier: {reason}.",
            location=Location(iri=subject.strip("<>")),
            evidence={"kind": "rdf:Statement", "term": subject, "reason": reason},
        )
