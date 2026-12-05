# 0006. Naming conventions for the property graph and RDF, and how they are enforced

- Status: accepted (Phase 2 gate approved by the user, 2026-10-08; reviews 025, 031)
- Date: 2026-10-07
- Deciders: the project author

## Context

Brief §7.3 fixes the styles: in the property graph, node labels PascalCase, relationship types
UPPER_SNAKE_CASE, properties camelCase; in RDF, classes UpperCamelCase, properties lowerCamelCase;
"one convention, applied everywhere and enforced by a test". Brief §7.4 adds exactly one
human-readable label and a definition per class and relationship type.

Traceability (literature §14): the property-graph styles are Neo4j's recommendations (`neo4j-naming`:
labels PascalCase, relationship types SCREAMING_SNAKE_CASE, properties camelCase; names start with a
letter, use only letters, digits and underscore, and are case-sensitive). OOPS! P22 asks only that one
convention be used consistently (`oops-catalogue`); the specific RDF styles are a project choice.
OBO FP-012 requires exactly one `rdfs:label` per entity, unique, in plain words with spaces and no
CamelCase or underscores (`obo-principles`); FP-006 requires textual definitions of the form "An A is
a B that C". Literature §15 T1: labels and names are different things and must be kept apart.

Requirements: FR-KG-005 (one label, definition pattern, DEXPI link), FR-KG-006 (regex checks on the
schema and on a built KG), FR-EXP-003 (Neo4j headers conform), FR-RUL-D1 (naming and label rules),
CQ-23.

Two gaps the brief leaves open: how acronyms are written (`sourceXPath` or `sourceXpath`?), and how a
relationship type maps to an RDF property name.

## Options considered

1. **Different names per serialisation, hand-maintained** (e.g. `HAS_NOZZLE` in Neo4j, `nozzle` in
   RDF). Free choice per format, but two vocabularies to keep in sync, which P22 and FR-KG-006 make a
   liability.
2. **One name per term, mechanical mapping where the styles differ.** Classes and data properties use
   the same name in both worlds, because PascalCase equals UpperCamelCase and camelCase equals
   lowerCamelCase. Only relationship types need a transformation, which must be a fixed function.
3. **For acronyms**: keep them in capitals (`sourceXPath`, `dexpiClassURI`); or write them as words
   (`sourceXpath`, `dexpiClassUri`), as the Google Java Style Guide §5.3 prescribes ("XmlHttpRequest",
   not "XMLHTTPRequest"; "newCustomerId", not "newCustomerID").

## Decision

Option 2, with acronyms written as words.

**Names (identifiers in schema, graph and exports).**

| Kind | Style | Regex (in `conventions` of `schema/kg_schema.yaml`) | Example |
|---|---|---|---|
| Node label = RDF class local name | PascalCase / UpperCamelCase | `^[A-Z][a-z0-9]*(?:[A-Z][a-z0-9]*)*$` | `PipingNetworkSegment` |
| Relationship type | UPPER_SNAKE_CASE | `^[A-Z][A-Z0-9]*(?:_[A-Z][A-Z0-9]*)*$` | `HAS_SOURCE_ITEM` |
| Property = RDF data property local name | camelCase / lowerCamelCase | `^[a-z][a-z0-9]*(?:[A-Z][a-z0-9]*)*$` | `sourceXpath` |
| RDF object property (from a relationship type) | lowerCamelCase | same as property | `hasSourceItem` |
| Enumeration value | lowerCamelCase, except values that quote a source verbatim | none (values, not names) | `declared`, `segmentOrientation`; `FromID` (a Proteus attribute name); `1.3` (a DEXPI version label, ADR-0003) |

- **Acronyms are words**: only the first letter is capitalised (`dexpiClassUri`, `sourceXpath`, `is3d`,
  `DexpiModel`). This keeps the regexes simple and makes the relationship-type mapping reversible.
  The PascalCase regex accepts `DexpiModel`, rejects `DEXPIModel`.
- **Relationship type to RDF property**: split the type at `_`, lower-case every word, capitalise the
  first letter of every word but the first, and join: `HAS_SOURCE_ITEM` to `hasSourceItem`,
  `CONNECTED_TO` to `connectedTo`. The inverse (insert `_` before each capital, upper-case) gives the
  type back, because names contain no acronyms in capitals. The schema stores `rdf_name` explicitly
  and the test checks that it equals the function's output.
- **Uniqueness**: all class names, property names and RDF object-property names are unique
  case-insensitively, so no two names differ only by case (Neo4j names are case-sensitive,
  `neo4j-naming`) and no `rdf_name` collides with a data property.
- **Reserved names**: relationship types starting with `INFERRED_` are reserved for inferred
  relationships (ADR-0004). The structural keys `iri`, `label` (node class) and `type` (edge type)
  in the in-memory graph satisfy the property regex. Neo4j import header tokens (`:ID`, `:LABEL`,
  `:START_ID`, `:END_ID`, `:TYPE`) are format syntax defined by ADR-0009 and are not schema names.
- **Keys in the project's own JSON and export metadata** follow the property style too (review 025
  M3, m6): the findings JSON fields (`findingId`, `ruleId`, `fixHint`, ADR-0009 §2), the visualisation
  input contract (ADR-0010 §3), and the GraphML graph-level and Neo4j manifest metadata keys
  (`toolLicense`, `kgSchemaVersion`, `dexpiVersions`, `buildTimestamp`, ADR-0009 §6 and §7). No key
  carries a type suffix such as `_json`; a JSON-valued property is marked by its schema datatype.
- **External vocabularies keep their own names** (`rdfs:label`, `prov:wasGeneratedBy`,
  `skos:definition`); the conventions apply to names the project defines.
- **Names that come from DEXPI** are converted, not invented: the DEXPI attribute name in
  UpperCamelCase becomes the property in lowerCamelCase (`TagName` to `tagName`,
  `ProcessInstrumentationFunctionNumber` to `processInstrumentationFunctionNumber`), and a DEXPI
  composition or reference attribute becomes `HAS_` + the singular in UPPER_SNAKE_CASE where that reads
  naturally (`Nozzles` to `HAS_NOZZLE`, `SourceItem` to `HAS_SOURCE_ITEM`). Each schema entry cites
  the DEXPI attribute it comes from (`dexpi` or `dexpi_attribute`). Exception: where a DEXPI name
  is a different serialisation's name, the current DEXPI name is used (`MeasuringSystem`, ADR-0003).

**Labels and definitions (human text, kept apart from names; literature T1).**

- Exactly one `label` per class, relationship type and property: plain words separated by single
  spaces, lower case except proper names and acronyms in capitals (`DEXPI model`, `source XPath`),
  no CamelCase, no underscores or hyphens (regex `^[A-Za-z0-9]+(?: [A-Za-z0-9]+)*$`); unique
  case-insensitively across the schema (FP-012, OOPS! P32). In RDF it is `rdfs:label` with language
  tag `@en`; in the docs it is the heading text.
- Exactly one `definition` per class, relationship type and property, matching
  `^An? .+ is an? .+ that .+` (FP-006, FR-KG-005), unique across the schema (FP-006). For a
  relationship the genus is a kind of relationship ("A has nozzle relationship is a composition
  relationship that ..."). In RDF it is `skos:definition` (SKOS Reference §7, an annotation property).
- The DEXPI link (`dexpi`) or the `internal.reason` is the definition source (FP-006 definition
  source; FR-KG-005 "no DEXPI counterpart" marker).
- Instance nodes get `displayName` (exported as `rdfs:label`): their identifier property, else the
  source element ID, else the class label and the IRI's last 6 characters (Hogan et al. §7.4.3,
  understandability).

**Enforcement.**

1. `tests/schema/test_schema_naming.py` loads `schema/kg_schema.yaml` and asserts for every entry:
   the name matches its regex; names are unique case-insensitively; `rdf_name` equals the mapping
   function's output; there is one label matching the label regex and one definition matching the
   definition regex; labels and definitions are unique; exactly one of `dexpi` and `internal` is set;
   every referenced class, relationship, property and enumeration exists; `applies_to` and the classes'
   and relationships' `properties` lists agree. The regexes are read from the file's `conventions`, and
   a unit test of the checker feeds it known-good and known-bad names (e.g. `DEXPIModel`,
   `has_nozzle`, `sourceXPath`, `HasNozzle` as a relationship type).
2. A KG-level test builds every fixture and asserts that every node label, edge type and property key
   in the graph and in the GraphML and Neo4j headers is a schema name (FR-KG-006, FR-EXP-003).
3. The same checks run as category D rules on the analyser's own output (FR-RUL-D1, FR-RUL-009).

The author's draft of the schema was checked with a prototype of test 1 (outside the repository):
27 classes, 30 relationship types and 80 properties pass.

## Consequences

- Positive: one vocabulary across in-memory graph, Neo4j, GraphML and RDF; the only transformation is
  a tested, reversible function.
- Positive: the schema file is self-describing for the generated docs: name, label and definition are
  separate fields.
- Negative: names that quote DEXPI acronyms look unusual (`dexpiClassUri` rather than
  `dexpiClassURI`); the docs explain the rule once.
- Negative: CQ texts in the requirements use provisional names (`tagNumber`, `sourceXPath`,
  `STARTS_AT`, `MEASURES`); the architecture document maps each CQ to the final names, and the
  requirements analyst may update §7.

## Sources

- Brief §7.3, §7.4; requirements draft 4: FR-KG-005, FR-KG-006, FR-EXP-003, FR-RUL-D1, FR-RUL-009, CQ-23.
- `neo4j-naming`; `oops-catalogue` P22, P32; `obo-principles` (FP-006, FP-012); `hogan2021` §7.4.3;
  the literature notes (unpublished) §3.2, §6, §14, §15 (T1).
- New sources (handoff 020, "Sources to add"): Google Java Style Guide §5.3 "Camel case: defined";
  W3C SKOS Reference §7.
- ADR-0004, ADR-0005, ADR-0009.
