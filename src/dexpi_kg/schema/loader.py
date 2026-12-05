"""Load ``kg_schema.yaml`` into typed records and check its referential integrity.

The loader is strict: an unknown or missing key, a wrong value type and a duplicate mapping key
are errors (:class:`SchemaError`), because a silently ignored typo would change the knowledge
graph. :func:`check_integrity` then checks that every referenced class, relationship, property,
enumeration, datatype and projection exists and that the class hierarchy is acyclic.
"""

from __future__ import annotations

import functools
import importlib.resources
from collections.abc import Hashable, Mapping
from typing import Any, TypeVar

import yaml

from dexpi_kg.schema.types import (
    ALL_EDGES,
    ALL_NODES,
    Cardinality,
    ClassDef,
    Conventions,
    Datatype,
    DexpiLink,
    Enumeration,
    Hierarchy,
    InternalNote,
    OutOfScope,
    Projection,
    PropertyDef,
    RelationshipDef,
    Required,
    Schema,
    SchemaChange,
    SchemaInfo,
)

SCHEMA_RESOURCE = "kg_schema.yaml"
BASES = ("spec", "interpretation", "analyser", "heuristic")
SCOPES = ("schema", "instance")
_T = TypeVar("_T")


class SchemaError(ValueError):
    """The schema file is malformed or inconsistent."""


class _StrictLoader(yaml.SafeLoader):
    """A safe loader that rejects duplicate mapping keys."""


def _construct_mapping(loader: _StrictLoader, node: yaml.MappingNode) -> dict[Hashable, Any]:
    keys: set[Hashable] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node)
        if key in keys:
            raise SchemaError(f"duplicate key {key!r} at line {key_node.start_mark.line + 1}")
        keys.add(key)
    return loader.construct_mapping(node)


_StrictLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_mapping,
)


class _Entry:
    """Typed access to one YAML mapping, with the path used in error messages."""

    def __init__(self, data: object, where: str, required: set[str], optional: set[str]) -> None:
        if not isinstance(data, dict):
            raise SchemaError(f"{where}: expected a mapping")
        unknown = sorted(str(k) for k in data if k not in required | optional)
        if unknown:
            raise SchemaError(f"{where}: unknown keys {unknown}")
        missing = sorted(required - set(data))
        if missing:
            raise SchemaError(f"{where}: missing keys {missing}")
        self.data: dict[str, object] = data
        self.where = where

    def _get(self, key: str, kind: type[_T] | tuple[type, ...], label: str) -> Any:
        value = self.data[key]
        if not isinstance(value, kind) or (isinstance(value, bool) and kind is int):
            raise SchemaError(f"{self.where}.{key}: expected {label}")
        return value

    def text(self, key: str) -> str:
        value: str = self._get(key, str, "a string")
        return value

    def opt_text(self, key: str) -> str | None:
        if self.data.get(key) is None:
            return None
        return self.text(key)

    def flag(self, key: str, default: bool | None = None) -> bool:
        if key not in self.data and default is not None:
            return default
        value: bool = self._get(key, bool, "a boolean")
        return value

    def opt_int(self, key: str) -> int | None:
        if self.data.get(key) is None:
            return None
        value: int = self._get(key, int, "an integer")
        return value

    def texts(self, key: str) -> tuple[str, ...]:
        if self.data.get(key) is None:
            return ()
        values = self._get(key, list, "a list of strings")
        if not all(isinstance(v, str) for v in values):
            raise SchemaError(f"{self.where}.{key}: expected a list of strings")
        return tuple(values)

    def entries(self, key: str) -> list[object]:
        if self.data.get(key) is None:
            return []
        values: list[object] = self._get(key, list, "a list")
        return values


def _info(data: object) -> SchemaInfo:
    e = _Entry(
        data,
        "schema",
        {"id", "title", "version", "status", "base_namespace", "term_namespace"}
        | {"instance_namespace", "ontology_iri", "rdf_prefix", "label_language"},
        {"namespace_note", "adrs"},
    )
    return SchemaInfo(
        id=e.text("id"),
        title=e.text("title"),
        version=e.text("version"),
        status=e.text("status"),
        base_namespace=e.text("base_namespace"),
        term_namespace=e.text("term_namespace"),
        instance_namespace=e.text("instance_namespace"),
        ontology_iri=e.text("ontology_iri"),
        rdf_prefix=e.text("rdf_prefix"),
        label_language=e.text("label_language"),
        namespace_note=e.opt_text("namespace_note"),
        adrs=e.texts("adrs"),
    )


def _conventions(data: object) -> Conventions:
    regexes = {"node_label", "relationship_type", "property", "rdf_class", "rdf_property"}
    e = _Entry(
        data,
        "conventions",
        regexes | {"label_text", "definition"},
        {"label_case", "acronyms", "case_insensitive_unique", "reserved_prefix_inferred"}
        | {"relationship_to_rdf"},
    )
    return Conventions(
        node_label=e.text("node_label"),
        relationship_type=e.text("relationship_type"),
        property=e.text("property"),
        rdf_class=e.text("rdf_class"),
        rdf_property=e.text("rdf_property"),
        label_text=e.text("label_text"),
        definition=e.text("definition"),
        label_case=e.opt_text("label_case"),
        acronyms=e.opt_text("acronyms"),
        case_insensitive_unique=e.flag("case_insensitive_unique", True),
        reserved_prefix_inferred=e.opt_text("reserved_prefix_inferred") or "INFERRED_",
        relationship_to_rdf=e.opt_text("relationship_to_rdf"),
    )


def _datatype(data: object, where: str) -> Datatype:
    e = _Entry(data, where, {"name", "xsd", "neo4j"}, {"note"})
    return Datatype(
        name=e.text("name"), xsd=e.opt_text("xsd"), neo4j=e.text("neo4j"), note=e.opt_text("note")
    )


def _enumeration(data: object, where: str) -> Enumeration:
    e = _Entry(data, where, {"name", "values"}, {"note", "source"})
    return Enumeration(
        name=e.text("name"),
        values=e.texts("values"),
        note=e.opt_text("note"),
        source=e.opt_text("source"),
    )


def _required(e: _Entry) -> Required:
    value = e.data["required"]
    if isinstance(value, bool):
        return value
    if value == "when-enabled":
        return "when-enabled"
    raise SchemaError(f"{e.where}.required: expected a boolean or 'when-enabled'")


def _property(data: object, where: str) -> PropertyDef:
    e = _Entry(
        data,
        where,
        {"name", "label", "definition", "datatype", "applies_to", "required", "group"},
        {"enumeration", "dexpi_attribute", "rdf", "note", "format"},
    )
    return PropertyDef(
        name=e.text("name"),
        label=e.text("label"),
        definition=e.text("definition"),
        datatype=e.text("datatype"),
        applies_to=e.texts("applies_to"),
        required=_required(e),
        group=e.text("group"),
        enumeration=e.opt_text("enumeration"),
        dexpi_attribute=e.opt_text("dexpi_attribute"),
        rdf=e.opt_text("rdf"),
        note=e.opt_text("note"),
        format=e.opt_text("format"),
    )


def _dexpi(data: object, where: str) -> DexpiLink | None:
    if data is None:
        return None
    e = _Entry(
        data,
        where,
        {"concept", "kind"},
        {"spec", "serialisation", "note", "rdl_uri", "version_names", "attributes"},
    )
    names = e.data.get("version_names") or {}
    if not isinstance(names, dict) or not all(
        isinstance(k, str) and isinstance(v, str) for k, v in names.items()
    ):
        raise SchemaError(f"{where}.version_names: expected a mapping of strings")
    return DexpiLink(
        concept=e.text("concept"),
        kind=e.text("kind"),
        spec=e.texts("spec"),
        serialisation=e.opt_text("serialisation"),
        note=e.opt_text("note"),
        rdl_uri=e.opt_text("rdl_uri"),
        version_names=dict(sorted(names.items())),
        attributes=e.texts("attributes"),
    )


def _internal(data: object, where: str) -> InternalNote | None:
    if data is None:
        return None
    e = _Entry(data, where, {"reason"}, set())
    return InternalNote(reason=e.text("reason"))


def _class(data: object, where: str) -> ClassDef:
    e = _Entry(
        data,
        where,
        {"name", "label", "definition", "abstract"},
        {"parents", "properties", "identifier_property", "dexpi", "internal"},
    )
    return ClassDef(
        name=e.text("name"),
        label=e.text("label"),
        definition=e.text("definition"),
        abstract=e.flag("abstract"),
        parents=e.texts("parents"),
        properties=e.texts("properties"),
        identifier_property=e.opt_text("identifier_property"),
        dexpi=_dexpi(e.data.get("dexpi"), f"{where}.dexpi"),
        internal=_internal(e.data.get("internal"), f"{where}.internal"),
    )


def _cardinality(data: object, where: str) -> Cardinality:
    if data is None:
        return Cardinality()
    e = _Entry(data, where, set(), {"max_out", "max_in"})
    return Cardinality(max_out=e.opt_int("max_out"), max_in=e.opt_int("max_in"))


def _relationship(data: object, where: str) -> RelationshipDef:
    e = _Entry(
        data,
        where,
        {"name", "rdf_name", "label", "definition", "domain", "range", "directed", "basis"},
        {"domain_includes", "range_includes", "composition", "cardinality", "properties"}
        | {"provenance_element", "projections", "derivation", "dexpi", "internal"},
    )
    return RelationshipDef(
        name=e.text("name"),
        rdf_name=e.text("rdf_name"),
        label=e.text("label"),
        definition=e.text("definition"),
        domain=e.text("domain"),
        range=e.text("range"),
        directed=e.flag("directed"),
        basis=e.text("basis"),
        domain_includes=e.texts("domain_includes"),
        range_includes=e.texts("range_includes"),
        composition=e.flag("composition", False),
        cardinality=_cardinality(e.data.get("cardinality"), f"{where}.cardinality"),
        properties=e.texts("properties"),
        provenance_element=e.opt_text("provenance_element"),
        projections=e.texts("projections"),
        derivation=e.opt_text("derivation"),
        dexpi=_dexpi(e.data.get("dexpi"), f"{where}.dexpi"),
        internal=_internal(e.data.get("internal"), f"{where}.internal"),
    )


def _hierarchy(data: object, where: str) -> Hierarchy:
    e = _Entry(
        data, where, {"name", "label", "relation", "scope", "acyclic"}, {"max_parents", "note"}
    )
    return Hierarchy(
        name=e.text("name"),
        label=e.text("label"),
        relation=e.text("relation"),
        scope=e.text("scope"),
        acyclic=e.flag("acyclic"),
        max_parents=e.opt_int("max_parents"),
        note=e.opt_text("note"),
    )


def _projection(data: object, where: str) -> Projection:
    e = _Entry(data, where, {"name", "label", "relationships", "directed"}, {"use"})
    return Projection(
        name=e.text("name"),
        label=e.text("label"),
        relationships=e.texts("relationships"),
        directed=e.flag("directed"),
        use=e.opt_text("use"),
    )


def _out_of_scope(data: object, where: str) -> OutOfScope:
    e = _Entry(data, where, {"name", "label", "elements", "reason"}, {"source"})
    return OutOfScope(
        name=e.text("name"),
        label=e.text("label"),
        elements=e.texts("elements"),
        reason=e.text("reason"),
        source=e.opt_text("source"),
    )


def _change(data: object, where: str) -> SchemaChange:
    e = _Entry(data, where, {"version", "date", "brief", "items"}, set())
    return SchemaChange(
        version=e.text("version"),
        date=e.text("date"),
        brief=e.text("brief"),
        items=e.texts("items"),
    )


def parse_schema(data: object) -> Schema:
    """Build a :class:`Schema` from the parsed YAML document (structure checks only)."""
    sections = {"schema", "conventions", "datatypes", "enumerations", "properties", "classes"}
    top = _Entry(
        data,
        "<top>",
        sections | {"relationships"},
        {"hierarchies", "projections", "out_of_scope", "changes"},
    )

    def each(key: str, build: Any) -> tuple[Any, ...]:
        return tuple(build(item, f"{key}[{i}]") for i, item in enumerate(top.entries(key)))

    return Schema(
        info=_info(top.data["schema"]),
        conventions=_conventions(top.data["conventions"]),
        datatypes=each("datatypes", _datatype),
        enumerations=each("enumerations", _enumeration),
        properties=each("properties", _property),
        classes=each("classes", _class),
        relationships=each("relationships", _relationship),
        hierarchies=each("hierarchies", _hierarchy),
        projections=each("projections", _projection),
        out_of_scope=each("out_of_scope", _out_of_scope),
        changes=each("changes", _change),
    )


def parse_schema_text(text: str) -> Schema:
    """Parse schema YAML text (structure checks only)."""
    try:
        data = yaml.load(text, Loader=_StrictLoader)
    except yaml.YAMLError as exc:
        raise SchemaError(f"not valid YAML: {exc}") from exc
    return parse_schema(data)


def read_schema_text() -> str:
    """The text of the packaged ``kg_schema.yaml``."""
    resource = importlib.resources.files("dexpi_kg.schema").joinpath(SCHEMA_RESOURCE)
    return resource.read_text(encoding="utf-8")


@functools.cache
def load_schema() -> Schema:
    """Load, parse and check the packaged schema; raises :class:`SchemaError` on any problem."""
    schema = parse_schema_text(read_schema_text())
    problems = check_integrity(schema)
    if problems:
        raise SchemaError("schema integrity problems:\n- " + "\n- ".join(problems))
    return schema


# ---------------------------------------------------------------------------- integrity checks


def _duplicates(names: list[str]) -> list[str]:
    seen: set[str] = set()
    found: list[str] = []
    for name in names:
        if name in seen and name not in found:
            found.append(name)
        seen.add(name)
    return found


def class_cycles(schema: Schema) -> list[str]:
    """Classes that are their own ancestor (each reported once, in file order)."""
    parents: Mapping[str, tuple[str, ...]] = {c.name: c.parents for c in schema.classes}
    cyclic: list[str] = []
    for start in parents:
        stack = list(parents[start])
        visited: set[str] = set()
        while stack:
            current = stack.pop()
            if current == start:
                cyclic.append(start)
                break
            if current in visited:
                continue
            visited.add(current)
            stack.extend(parents.get(current, ()))
    return cyclic


def check_integrity(schema: Schema) -> list[str]:
    """Referential integrity and acyclicity problems of a schema (empty when consistent)."""
    problems: list[str] = []
    classes = {c.name for c in schema.classes}
    relationships = {r.name for r in schema.relationships}
    properties = {p.name: p for p in schema.properties}
    enumerations = {e.name for e in schema.enumerations}
    datatypes = {d.name for d in schema.datatypes}

    for kind, names in (
        ("class name", [c.name for c in schema.classes]),
        ("relationship name", [r.name for r in schema.relationships]),
        ("property name", [p.name for p in schema.properties]),
        ("enumeration name", [e.name for e in schema.enumerations]),
        ("datatype name", [d.name for d in schema.datatypes]),
        ("projection name", [p.name for p in schema.projections]),
        ("hierarchy name", [h.name for h in schema.hierarchies]),
        ("out-of-scope entry name", [o.name for o in schema.out_of_scope]),
        ("change list version", [c.version for c in schema.changes]),
    ):
        problems.extend(f"duplicate {kind} {name}" for name in _duplicates(names))

    for enumeration in schema.enumerations:
        if not enumeration.values:
            problems.append(f"enumeration {enumeration.name} has no values")
        problems.extend(
            f"enumeration {enumeration.name} repeats value {v}"
            for v in _duplicates(list(enumeration.values))
        )

    for prop in schema.properties:
        where = f"property {prop.name}"
        if prop.datatype not in datatypes:
            problems.append(f"{where}: unknown datatype {prop.datatype}")
        if prop.enumeration is not None:
            if prop.enumeration not in enumerations:
                problems.append(f"{where}: unknown enumeration {prop.enumeration}")
            if prop.datatype != "string":
                problems.append(f"{where}: an enumerated property must have datatype string")
        if not prop.applies_to:
            problems.append(f"{where}: applies_to is empty")
        for target in prop.applies_to:
            if target in (ALL_NODES, ALL_EDGES):
                continue
            if target in classes:
                owner = schema.get_class(target)
                if owner is not None and prop.name not in owner.properties:
                    problems.append(f"{where}: applies to {target}, which does not list it")
            elif target in relationships:
                rel = schema.get_relationship(target)
                if rel is not None and prop.name not in rel.properties:
                    problems.append(f"{where}: applies to {target}, which does not list it")
            else:
                problems.append(f"{where}: applies_to names unknown {target}")

    for cls in schema.classes:
        where = f"class {cls.name}"
        if (cls.dexpi is None) == (cls.internal is None):
            problems.append(f"{where}: exactly one of dexpi and internal must be set")
        for parent in cls.parents:
            if parent not in classes:
                problems.append(f"{where}: unknown parent {parent}")
        for name in cls.properties:
            listed = properties.get(name)
            if listed is None:
                problems.append(f"{where}: unknown property {name}")
            elif cls.name not in listed.applies_to:
                problems.append(f"{where}: lists {name}, whose applies_to omits the class")
        if cls.identifier_property is not None and cls.identifier_property not in {
            p.name for p in schema.class_properties(cls.name)
        }:
            problems.append(
                f"{where}: identifier property {cls.identifier_property} not a property"
            )
        if cls.dexpi is not None and cls.dexpi.attributes:
            problems.append(f"{where}: dexpi.attributes is for association relationships only")
    problems.extend(f"class {name} is its own ancestor" for name in class_cycles(schema))

    seen_attributes: dict[str, str] = {}
    prefix = schema.conventions.reserved_prefix_inferred
    for rel in schema.relationships:
        where = f"relationship {rel.name}"
        if (rel.dexpi is None) == (rel.internal is None):
            problems.append(f"{where}: exactly one of dexpi and internal must be set")
        if rel.basis not in BASES:
            problems.append(f"{where}: unknown basis {rel.basis}")
        if rel.name.startswith(prefix) != (rel.basis == "heuristic"):
            problems.append(f"{where}: the {prefix} prefix and basis heuristic go together")
        if rel.composition and not rel.directed:
            problems.append(f"{where}: a composition must be directed")
        for role, name, includes in (
            ("domain", rel.domain, rel.domain_includes),
            ("range", rel.range, rel.range_includes),
        ):
            if name not in classes:
                problems.append(f"{where}: unknown {role} {name}")
            for included in includes:
                if included not in classes:
                    problems.append(f"{where}: unknown class {included} in {role}_includes")
                elif not schema.is_a(included, name):
                    problems.append(f"{where}: {included} in {role}_includes is not a {name}")
        for name in rel.properties:
            own = properties.get(name)
            if own is None:
                problems.append(f"{where}: unknown property {name}")
            elif rel.name not in own.applies_to:
                problems.append(f"{where}: lists {name}, whose applies_to omits the relationship")
        for name in rel.projections:
            projection = schema.get_projection(name)
            if projection is None:
                problems.append(f"{where}: unknown projection {name}")
            elif rel.name not in projection.relationships:
                problems.append(f"{where}: projection {name} does not list the relationship")
        for limit in (rel.cardinality.max_out, rel.cardinality.max_in):
            if limit is not None and limit < 1:
                problems.append(f"{where}: cardinality limits must be at least 1")
        for attribute in rel.dexpi.attributes if rel.dexpi is not None else ():
            if attribute.count(".") != 1:
                problems.append(f"{where}: DEXPI attribute {attribute} is not Owner.Attribute")
            if attribute in seen_attributes:
                problems.append(
                    f"{where}: DEXPI attribute {attribute} is also in {seen_attributes[attribute]}"
                )
            seen_attributes[attribute] = rel.name

    for projection in schema.projections:
        for name in projection.relationships:
            rel = schema.get_relationship(name)
            if rel is None:
                problems.append(f"projection {projection.name}: unknown relationship {name}")
            elif projection.name not in rel.projections:
                problems.append(
                    f"projection {projection.name}: {name} does not list the projection"
                )
    elements = [element for entry in schema.out_of_scope for element in entry.elements]
    problems.extend(f"out-of-scope element {e} is listed twice" for e in _duplicates(elements))
    for entry in schema.out_of_scope:
        if not entry.elements:
            problems.append(f"out-of-scope entry {entry.name} lists no elements")
    if schema.changes and schema.changes[0].version != schema.info.version:
        problems.append(
            f"the newest change list entry {schema.changes[0].version} is not the schema version "
            f"{schema.info.version}"
        )
    for hierarchy in schema.hierarchies:
        if hierarchy.scope not in SCOPES:
            problems.append(f"hierarchy {hierarchy.name}: unknown scope {hierarchy.scope}")
    return problems
