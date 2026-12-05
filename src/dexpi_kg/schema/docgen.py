"""Generate ``docs/kg-schema.md`` from the knowledge graph schema (FR-KG-007).

Run ``python -m dexpi_kg.schema.docgen`` from the repository root to rewrite the file, or with
``--check`` to exit with status 1 when the committed file differs from the generated text. A test
runs the same comparison, so a stale file fails ``make check``. The output depends only on the
schema, in file order, so it is deterministic.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from dexpi_kg.schema.loader import load_schema
from dexpi_kg.schema.types import (
    ALL_EDGES,
    ALL_NODES,
    ClassDef,
    DexpiLink,
    InternalNote,
    PropertyDef,
    RelationshipDef,
    Schema,
)

DEFAULT_OUTPUT = Path("docs/kg-schema.md")
SOURCE_PATH = "src/dexpi_kg/schema/kg_schema.yaml"

_ABBREVIATIONS = (
    ("ADR", "architecture decision record (files in `docs/adr/`)"),
    ("CAE", "computer-aided engineering"),
    ("CQ", "competency question (`docs/requirements.md` section 7)"),
    ("DEXPI", "Data Exchange in the Process Industry"),
    ("FR, NFR", "functional and non-functional requirement (`docs/requirements.md`)"),
    ("IRI", "Internationalized Resource Identifier"),
    ("JSON", "JavaScript Object Notation"),
    ("KG", "knowledge graph"),
    ("OBO", "Open Biological and Biomedical Ontology Foundry principles"),
    ("OOPS!", "OntOlogy Pitfall Scanner catalogue of pitfalls"),
    ("P&ID", "piping and instrumentation diagram"),
    ("PROV-O", "the World Wide Web Consortium provenance ontology"),
    ("RDF", "Resource Description Framework"),
    ("RDL", "reference data library"),
    ("UTC", "Coordinated Universal Time"),
    ("XML, XSD", "Extensible Markup Language and its schema definition language"),
)


def _cell(text: object) -> str:
    """Text for one Markdown table cell."""
    if text is None or text == "" or text == ():
        return "-"
    if isinstance(text, bool):
        return "yes" if text else "no"
    if isinstance(text, tuple):
        return ", ".join(f"`{item}`" for item in text)
    return _prose(str(text)).replace("|", "\\|")


def _prose(text: str) -> str:
    """Text on one line, with ``<`` escaped so that element names such as <Node> stay visible."""
    return " ".join(text.split()).replace("<", "&lt;")


def _code(name: str | None) -> str:
    return f"`{name}`" if name else "-"


def _table(header: Sequence[str], rows: Sequence[Sequence[object]]) -> list[str]:
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines.extend("| " + " | ".join(_cell(value) for value in row) + " |" for row in rows)
    return lines


def _origin(dexpi: DexpiLink | None, internal: InternalNote | None) -> list[tuple[str, object]]:
    rows: list[tuple[str, object]] = []
    if dexpi is not None:
        rows.append(("DEXPI concept", f"{dexpi.concept} ({dexpi.kind})"))
        if dexpi.attributes:
            rows.append(("DEXPI attributes implemented", dexpi.attributes))
        if dexpi.spec:
            rows.append(("Specification", "; ".join(dexpi.spec)))
        if dexpi.serialisation:
            rows.append(("Serialisation", dexpi.serialisation))
        if dexpi.version_names:
            names = ", ".join(f"{k}: {v}" for k, v in dexpi.version_names.items())
            rows.append(("Names per DEXPI version", names))
        if dexpi.rdl_uri:
            rows.append(("Reference data library URI", dexpi.rdl_uri))
        if dexpi.note:
            rows.append(("Note", dexpi.note))
    if internal is not None:
        rows.append(("Analyser-internal term", internal.reason))
    return rows


def _overview(schema: Schema) -> list[str]:
    info = schema.info
    abstract = sum(1 for c in schema.classes if c.abstract)
    rows: list[tuple[str, object]] = [
        ("Identifier", info.id),
        ("Title", info.title),
        ("Version", info.version),
        ("Status", info.status),
        ("Base namespace", info.base_namespace),
        ("Term namespace", info.term_namespace),
        ("Instance namespace", info.instance_namespace),
        ("Ontology IRI", info.ontology_iri),
        ("RDF prefix", info.rdf_prefix),
        ("Label language", info.label_language),
        ("Namespace note", info.namespace_note),
        ("Decision records", ", ".join(info.adrs)),
        (
            "Contents",
            f"{len(schema.classes)} classes ({abstract} abstract), "
            f"{len(schema.relationships)} relationship types, {len(schema.properties)} "
            f"properties, {len(schema.enumerations)} enumerations",
        ),
    ]
    return ["## Overview", "", *_table(["Field", "Value"], rows), ""]


def _conventions(schema: Schema) -> list[str]:
    c = schema.conventions
    rows: list[tuple[str, object]] = [
        ("Node label (class name)", f"`{c.node_label}`"),
        ("Relationship type", f"`{c.relationship_type}`"),
        ("Property", f"`{c.property}`"),
        ("RDF class", f"`{c.rdf_class}`"),
        ("RDF property", f"`{c.rdf_property}`"),
        ("Label text", f"`{c.label_text}`"),
        ("Definition", f"`{c.definition}`"),
        ("Label case", c.label_case),
        ("Acronyms", c.acronyms),
        ("Case-insensitive uniqueness", c.case_insensitive_unique),
        ("Reserved prefix for inferred relationships", f"`{c.reserved_prefix_inferred}`"),
        ("Relationship type to RDF name", c.relationship_to_rdf),
    ]
    return [
        "## Naming conventions",
        "",
        "Architecture decision record 0006; checked by `tests/schema/test_schema_naming.py`.",
        "",
        *_table(["Rule", "Value"], rows),
        "",
    ]


def _property_rows(schema: Schema, props: Sequence[PropertyDef], owner: str) -> list[list[object]]:
    rows: list[list[object]] = []
    for prop in props:
        declared = [t for t in prop.applies_to if t not in (ALL_NODES, ALL_EDGES)]
        if ALL_NODES in prop.applies_to or ALL_EDGES in prop.applies_to:
            source = "all nodes and edges" if len(prop.applies_to) > 1 else "all"
        elif owner in declared:
            source = "own"
        else:
            source = "inherited from " + ", ".join(t for t in declared if schema.is_a(owner, t))
        rows.append([_code(prop.name), prop.label, prop.datatype, _required(prop.required), source])
    return rows


def _required(value: object) -> str:
    if value == "when-enabled":
        return "when timestamps are enabled"
    return "yes" if value is True else "no"


def _class_section(schema: Schema, cls: ClassDef) -> list[str]:
    subclasses = schema.subclasses(cls.name)
    rows: list[tuple[str, object]] = [
        ("Name", _code(cls.name)),
        ("Abstract", cls.abstract),
        ("Parents", cls.parents),
        ("Subclasses", subclasses),
        ("Identifier property", _code(cls.identifier_property)),
        *_origin(cls.dexpi, cls.internal),
    ]
    props = _property_rows(schema, schema.class_properties(cls.name), cls.name)
    return [
        f"### {cls.label} (`{cls.name}`)",
        "",
        _prose(cls.definition),
        "",
        *_table(["Field", "Value"], rows),
        "",
        "Properties:",
        "",
        *_table(["Name", "Label", "Datatype", "Required", "Source"], props),
        "",
    ]


def _relationship_section(schema: Schema, rel: RelationshipDef) -> list[str]:
    cardinality = ", ".join(
        f"{name} {value}"
        for name, value in (
            ("at most out", rel.cardinality.max_out),
            ("at most in", rel.cardinality.max_in),
        )
        if value is not None
    )
    rows: list[tuple[str, object]] = [
        ("Name", _code(rel.name)),
        ("RDF name", _code(rel.rdf_name)),
        ("Domain", _code(rel.domain)),
        ("Domain includes", rel.domain_includes),
        ("Range", _code(rel.range)),
        ("Range includes", rel.range_includes),
        ("Directed", rel.directed),
        ("Basis", rel.basis),
        ("Composition", rel.composition),
        ("Cardinality", cardinality),
        ("Own properties", rel.properties),
        ("Projections", rel.projections),
        ("Provenance element", rel.provenance_element),
        ("Derivation", rel.derivation),
        *_origin(rel.dexpi, rel.internal),
    ]
    return [
        f"### {rel.label} (`{rel.name}`)",
        "",
        _prose(rel.definition),
        "",
        *_table(["Field", "Value"], rows),
        "",
    ]


def _property_section(prop: PropertyDef) -> list[str]:
    rows: list[tuple[str, object]] = [
        ("Name", _code(prop.name)),
        ("Datatype", prop.datatype),
        ("Enumeration", _code(prop.enumeration)),
        ("Applies to", prop.applies_to),
        ("Required", _required(prop.required)),
        ("Group", prop.group),
        ("DEXPI attribute", prop.dexpi_attribute),
        ("RDF", prop.rdf),
        ("Format", prop.format),
        ("Note", prop.note),
    ]
    return [
        f"### {prop.label} (`{prop.name}`)",
        "",
        _prose(prop.definition),
        "",
        *_table(["Field", "Value"], [r for r in rows if r[1] not in (None, "-")]),
        "",
    ]


def render_markdown(schema: Schema) -> str:
    """The full text of ``docs/kg-schema.md`` for ``schema``."""
    lines: list[str] = [
        "# Knowledge graph schema",
        "",
        "<!-- Generated by `python -m dexpi_kg.schema.docgen` from "
        f"{SOURCE_PATH}. Do not edit by hand. -->",
        "",
        f"This file is generated from [`{SOURCE_PATH}`](../{SOURCE_PATH}), the single source of "
        "truth for the knowledge graph (KG) schema (FR-KG-001). Regenerate it with "
        "`python -m dexpi_kg.schema.docgen`; a test fails when this file and the generated text "
        "differ (FR-KG-007). The design is explained in the architecture decision records (ADR) "
        "0003 to 0007 and in `docs/architecture.md`.",
        "",
        "Abbreviations used in the schema text:",
        "",
        *_table(["Abbreviation", "Meaning"], list(_ABBREVIATIONS)),
        "",
        *_overview(schema),
        *_conventions(schema),
        "## Classes",
        "",
    ]
    for cls in schema.classes:
        lines.extend(_class_section(schema, cls))
    lines.extend(["## Relationship types", ""])
    for rel in schema.relationships:
        lines.extend(_relationship_section(schema, rel))
    lines.extend(["## Properties", ""])
    for prop in schema.properties:
        lines.extend(_property_section(prop))
    lines.extend(
        [
            "## Enumerations",
            "",
            *_table(
                ["Name", "Values", "Source", "Note"],
                [[_code(e.name), e.values, e.source, e.note] for e in schema.enumerations],
            ),
            "",
            "## Datatypes",
            "",
            *_table(
                ["Name", "XML Schema datatype", "Neo4j type", "Note"],
                [[_code(d.name), d.xsd, d.neo4j, d.note] for d in schema.datatypes],
            ),
            "",
            "## Hierarchies",
            "",
            *_table(
                ["Name", "Label", "Relation", "Scope", "Acyclic", "Maximum parents", "Note"],
                [
                    [_code(h.name), h.label, h.relation, h.scope, h.acyclic, h.max_parents, h.note]
                    for h in schema.hierarchies
                ],
            ),
            "",
            "## Projections",
            "",
            *_table(
                ["Name", "Label", "Relationship types", "Directed", "Use"],
                [
                    [_code(p.name), p.label, p.relationships, p.directed, p.use]
                    for p in schema.projections
                ],
            ),
            "",
            "## Out of scope",
            "",
            "Source elements that are not part of the knowledge graph. Readers skip them, together "
            "with all their descendants, and count the skipped elements per entry in the read "
            "result.",
            "",
            *_table(
                ["Name", "Label", "Source elements", "Reason", "Source"],
                [
                    [_code(o.name), o.label, o.elements, o.reason, o.source]
                    for o in schema.out_of_scope
                ],
            ),
            "",
            "## Change list",
            "",
        ]
    )
    for change in schema.changes:
        lines.extend([f"### {change.version} ({change.date}, brief {change.brief})", ""])
        lines.extend(f"- {_prose(item)}" for item in change.items)
        lines.append("")
    return "\n".join(lines).rstrip("\n") + "\n"


def is_current(path: Path, schema: Schema) -> bool:
    """Whether the file at ``path`` equals the generated text."""
    try:
        return path.read_text(encoding="utf-8") == render_markdown(schema)
    except FileNotFoundError:
        return False


def main(argv: Sequence[str] | None = None) -> int:
    """Write the documentation, or with ``--check`` report whether it is current."""
    parser = argparse.ArgumentParser(
        prog="python -m dexpi_kg.schema.docgen",
        description="Generate docs/kg-schema.md from the knowledge graph schema.",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="file to write")
    parser.add_argument("--check", action="store_true", help="exit 1 if the file is stale")
    args = parser.parse_args(argv)
    schema = load_schema()
    output: Path = args.output
    if args.check:
        if is_current(output, schema):
            return 0
        print(f"{output} is stale; run python -m dexpi_kg.schema.docgen", file=sys.stderr)
        return 1
    output.write_text(render_markdown(schema), encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":  # pragma: no cover - entry point
    raise SystemExit(main())
