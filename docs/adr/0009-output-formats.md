# 0009. Output formats: findings, reports and knowledge-graph exports

- Status: accepted (Phase 2 gate approved by the user, 2026-10-08; reviews 025, 031)
- Date: 2026-10-07
- Deciders: the project author

## Context

The tool must produce findings as JSON and HTML, SARIF as a Should, and KG exports in Turtle, GraphML and Neo4j
import format, all byte-identical for the same input and configuration except for an omittable timestamp
(Brief §9; FR-REP-001 to FR-REP-009, FR-EXP-001 to FR-EXP-007, NFR-DET-001). Every export carries licence and
version metadata (FR-EXP-005, category E). Requirements §8 lists the finding fields; "exact names and types are
fixed in the architecture phase", which this ADR does for the report side.

Dependencies on the other ADRs (reconciled in brief 026 after review 025):

- ADR-0004 (data model): the in-memory graph is NetworkX behind a wrapper. The exporters take the
  wrapper's sorted `GraphView`, not a NetworkX object.
- ADR-0005 (identifiers) and ADR-0006 (naming): IRI construction, node labels, relationship types, property
  names and therefore CSV and GraphML key names (FR-KG-003, FR-KG-006). Exporters consume those names; they do
  not invent them. ADR-0006's camelCase also applies to the JSON keys defined here.
- ADR-0007 (provenance): the provenance property names, the XPath syntax that appears in `location`, and the
  one timestamp rule (ADR-0007 §2).
- ADR-0003 (version support): the DEXPI version labels `1.3` and `1.4`.

## Options considered

### Findings and report

1. JSON written with the standard-library `json` module with `sort_keys=True`, validated against a JSON Schema kept in
   the repo (chosen). Dev-only validator: `jsonschema`.
2. A serialisation library (Pydantic and its JSON mode; `orjson`): extra dependencies; Pydantic's field order and
   float handling are additional determinism concerns. Rejected for v1.
3. HTML through a template engine (Jinja2, BSD-3-Clause) versus hand-written rendering with `html.escape`. A
   self-contained single file with inline CSS and a small inline script needs no template engine. Hand-written
   chosen: one fewer runtime dependency; escaping is covered by tests.

### Turtle

| Option | Licence | Determinism | Speed | Verdict |
|---|---|---|---|---|
| `rdflib` 7.6.0 serializer | BSD-3-Clause (PyPI); pulls `pyparsing` (MIT) | I could not establish that its Turtle serializer is byte-stable across versions and platforms (UNVERIFIED; it has its own subject ordering, prefix handling and blank-node naming); a canonicalisation step (`to_canonical_graph`) exists but is a separate, costly operation (UNVERIFIED as a number) | Builds an in-memory triple store first: extra memory and time on 50 000 nodes with several properties each (NFR-PERF-001) | Not as the writer. Used as a dev/test dependency to parse the output (FR-EXP-001 requires it) |
| Hand-written Turtle writer | none (project code) | Full control: sorted subjects, predicates, objects; fixed prefix block; streaming writes | Linear, no intermediate graph | **Chosen** |

Cost of the hand-written writer: escaping and IRI validity are ours. They are bounded by a small, closed set of
constructs (we emit only IRI references, prefixed names, plain and typed literals), and are tested by parsing every
generated file with `rdflib` and comparing triple counts (FR-EXP-001), plus Hypothesis tests on arbitrary strings
in literals.

### GraphML

- `networkx.write_graphml`: depends on ADR-0004 and on NetworkX's insertion order for determinism.
- Hand-written writer (chosen): XML via string building with `xml.sax.saxutils.escape`/`quoteattr`; `<key>` elements
  sorted by id; nodes and edges in the exporter's sorted order. The test loads the file with `networkx.read_graphml`
  (FR-EXP-002; dev dependency). If ADR-0004 makes NetworkX a runtime dependency, replacing the writer by
  `write_graphml` is allowed only if the golden files stay byte-identical.
- GraphML has no list type. Every schema property is single-valued; multi-valued source data are schema
  properties of datatype `json` (for example `genericAttributes`), written as canonical JSON text in a
  `attr.type="string"` key that keeps the property's camelCase name (review 025 m6; no `_json` suffix, which
  the ADR-0006 property regex rejects). Characters that are illegal in XML 1.0 are replaced by U+FFFD and
  counted in the export manifest, not silently lost.

### Neo4j

| Option | Properties | Verdict |
|---|---|---|
| CSV for `neo4j-admin database import full` (offline bulk load) | Fast, deterministic, typed headers; needs an empty or non-existent target database | **Chosen** primary |
| Cypher `LOAD CSV` script over the same CSV files | Works on a running, non-empty database; slower | Could (optional second script) |
| Pure Cypher `CREATE`/`MERGE` statements | Quoting and size problems, slow, order-sensitive | Rejected |

Facts checked against the Neo4j Operations Manual (summarising fetch of
https://neo4j.com/docs/operations-manual/current/import/ and `.../tools/neo4j-admin/neo4j-admin-import/`,
2026-10-07; covers Neo4j 2026.09, 5.26 LTS and 4.4): the import command loads into "a non-existent or empty
database"; a header file or header line describes the fields; header components `:ID`, `:LABEL`, `:START_ID`,
`:END_ID`, `:TYPE`; type suffixes such as `int`, `string`, `boolean`, `string[]`; an `--array-delimiter` option.
I did not obtain the exact header grammar or a complete example command, so the writer is specified from the
Neo4j manual's CSV header page in Phase 3 (UNVERIFIED until then); FR-EXP-003 allows an optional live import
test.

### SARIF

SARIF 2.1.0 is the OASIS Standard of 27 March 2020 ([sarif210]). Producing it needs no dependency (plain JSON
through the same writer as the findings JSON). A summarising fetch of the specification gave: `sarifLog` requires
`version` and `runs`; a `run` requires `tool`; `tool.driver` requires `name`; `level` values include `error`,
`warning`, `note` and `none`. The same fetch listed `locations` and `partialFingerprints` as required on `result`;
I do not believe that is right (I recall only `message` as required) and have not read the clause. Treat all SARIF
details below as UNVERIFIED until the Phase 3 test validates output against the official JSON schema
(`.../v2.1.0/errata01/os/schemas/sarif-schema-2.1.0.json`, URL as returned by the fetch). That schema file's
licence is not checked; it is fetched in tests, not vendored, and the test is skipped when it is absent (user
decision of 2026-10-08, review 025 Q13).

## Decision

### 1. Determinism rules for every writer (NFR-DET-001)

1. Encoding UTF-8 without BOM, `\n` line endings, one trailing newline, on every platform.
2. JSON: `json.dumps(obj, sort_keys=True, indent=2, ensure_ascii=False, separators=(",", ": "), allow_nan=False)`.
   No floats where an integer or a decimal string will do; floats that remain are formatted with `repr` of
   Python floats (shortest round-trip, deterministic on CPython). **`confidence`** (review 025 m7), the one
   decimal property of the schema, is held in memory as an integer per mille (0 to 1000) and written in every
   format as a decimal with exactly three fractional digits (`0.750`): an `xsd:decimal` literal in Turtle, the
   same text in GraphML (`attr.type="double"`) and in the Neo4j `double` column, and a JSON string where it
   appears in findings `evidence`. Ratios in `stats()` are written as integer pairs (`used`, `defined`), not as
   fractions.
3. Never iterate a `set` or an unordered mapping in an exporter; every iteration goes through `sorted()` with an explicit
   key. Sorting is by Unicode code point (`str` comparison), never locale-dependent. A test runs the export with
   `PYTHONHASHSEED` set to 0 and 1234 and with a shuffled input file order (the NFR-DET-001 test).
4. Paths in outputs are relative to the analysed input root (file input: its directory), with `/` separators;
   absolute paths, user names and temporary directories never appear. Output file names are fixed per exporter.
   This includes the **effective configuration** embedded in `findings.json` (FR-CFG-006, ADR-0011 §4; review 025
   m14): every path-valued setting (`xsd.paths.*`, `xsd.dir`, the output directory, the configuration file
   itself) is written relative to the input root when it lies below it, and otherwise as the fixed string
   `<external>`. `configHash` is computed over this redacted form, so it does not depend on the machine. Which XSD
   was actually used is recorded by content, as `files[].xsdSha256`.
5. Timestamps: the one rule is ADR-0007 §2. In short: one value per run, named `buildTimestamp`, taken from
   `SOURCE_DATE_EPOCH` when set (malformed value: exit code 2) or else from the clock; written at exactly the
   places listed there (in this ADR: `findings.json` top level, `report.html` header, GraphML node, edge and graph
   data, Neo4j columns and manifest, Turtle `prov:startedAtTime` on the build activity; never in SARIF); absent,
   not null or empty, everywhere under `--no-timestamp` (TOML `[output] timestamp = false`).
6. Findings order is FR-REP-004: file, severity rank (`critical` < `important` < `minor`), rule ID, line, XPath, then
   `findingId`. Within the report, `files`, `summary` counters and all lists are sorted likewise.
7. Writes go through one function that creates files only below the output directory, refuses to follow a symlink
   out of it, writes to a temporary name in the same directory and renames (FR-EXP-007).
8. **XSD messages** (review 025 m14). libxml2 message texts can change between libxml2 versions. An XSD
   finding's `message` is therefore built from stable fields only (the libxml2 error-type name as lxml
   reports it in `type_name`, such as `SCHEMAV_CVC_COMPLEX_TYPE_4`, the line and the canonical XPath of ADR-0007); the libxml2 text goes into
   `evidence.xsdMessage` after normalisation (whitespace runs collapsed to one space, leading and trailing
   whitespace and a trailing full stop removed). Byte-identity (NFR-DET-001) is defined for one environment,
   that is, for the lxml and bundled libxml2 versions pinned in `uv.lock`; golden files that contain XSD
   findings are regenerated when that pin changes.

### 2. Findings JSON (FR-REP-001, FR-REP-002, FR-REP-004 to FR-REP-006)

File `findings.json`, validated by `findings.schema.json` (JSON Schema draft 2020-12, in the repo under
`src/dexpi_kg/schemas/`). Top-level fields:

| Field | Type | Content |
|---|---|---|
| `schemaVersion` | string | SemVer of the findings schema, starting at `1.0.0`; MAJOR for removed or renamed fields, MINOR for added optional fields or a corrected definition in the schema text (amendment of 2026-10-13). Versions: `1.0.0`, `1.1.0` (amendment of 2026-10-12, `files[].versionNote`), `1.2.0` (amendment of 2026-10-13, `findingId` description). A snapshot test fails if the output shape changes without a version bump (FR-REP-002) |
| `tool` | object | `name`, `version` (analyser version), `catalogueVersion` |
| `buildTimestamp` | string, optional | the run timestamp; see rule 5 and ADR-0007 §2 |
| `configHash` | string | SHA-256 (hex) of the canonical JSON of the effective configuration, after the path redaction of rule 4 |
| `configuration` | object | the effective configuration after the path redaction of rule 4 (FR-CFG-006) |
| `dexpiVersions` | array of strings | DEXPI version labels found, sorted, each exactly `1.3` or `1.4` (ADR-0003), for example `["1.3"]` |
| `files` | array | per input file: `path`, `sha256`, `sizeBytes`, `fileFormat` (schema enumeration), `schemaVersion`, `dexpiVersion` (`1.3` or `1.4`; absent when no reader accepted the file), `readerStatus` (`ok`, `partial`, `failed`, `unsupported-version`, `skipped`), `xsd` (`validated`, `unavailable`, `skipped`), `xsdSha256` (when validated), `mappingCoverage` (FR-ING-011) |
| `summary` | object | counts by `severity`, by `category`, by `kind`, `suppressed` |
| `findings` | array | see below |
| `suppressed` | array | suppressed findings, same shape, listed separately (FR-REP-009) |

Finding object (names fix requirements §8; all required except where stated):

| Field | Type | Notes |
|---|---|---|
| `findingId` | string | `F-` plus the first 16 hex characters of SHA-256 over `ruleId`, a NUL byte and the location key (`location.file`, then the first present of `elementId`, `xpath`, `line`, `iri`; for a run-scoped finding without `iri`, the `message`); identical keys within one report get a `.2`, `.3` suffix in sorted order. A change in an unrelated element does not change it (FR-REP-005) |
| `ruleId` | string | catalogue ID, or one of the reserved IDs below |
| `ruleVersion` | string | version of the rule (catalogue `version`); reserved IDs carry the version fixed in code, starting at `1.0.0`; `catalogueVersion` is report-level |
| `title`, `message` | string | |
| `category` | string | `A`, `C`, `D`, `E` (catalogue categories; B was dropped on 2026-10-08 and the letters are not renumbered), or `parse`, `internal` for reserved findings |
| `severity` | string | `critical`, `important`, `minor` after overrides |
| `kind` | string, conditional | `standard`, `best-practice`, `heuristic`. Required for catalogue findings; **absent** on reserved findings, and the findings schema allows the absence only when `category` is `parse` or `internal` |
| `location` | object | `file` (required), optional `line`, `column`, `xpath`, `elementId`, `iri` (KG node or edge IRI, FR-REP-007); names from ADR-0007. A run-scoped finding (one that belongs to no input file: catalogue subjects `kg-schema` and `run-metadata`, a run-level `internal-error`) has `file` equal to the pseudo-path `run:`; its subject goes into `iri` where one exists, else into `evidence` |
| `rationale`, `fixHint` | string | non-empty (NFR-EXPL-001); fixed texts in code for reserved IDs |
| `sources` | array of strings | citation keys; empty only when `kind` is `heuristic` or absent (FR-REP-008) |
| `evidence` | object | machine-readable details; values are strings, integers, booleans or arrays of these |
| `suppressed` | object, optional | `reason`, only in the `suppressed` array |

Parse and conformance findings share this object (FR-REP-006). In the sort order of rule 6, findings with
`location.file` = `run:` come after all file-scoped findings.

**Reserved IDs** (engine and reader findings that are not catalogue rules; requirements §8, ADR-0011 §5). This
table is the one list; the reader (ADR-0008), the engine (ADR-0011) and the findings schema use it.

| `ruleId` | `category` | Produced by | When |
|---|---|---|---|
| `parse` | `parse` | reader, stages 0 to 2 and 4 (ADR-0008) | not well-formed, empty, binary or unreadable file; guard violation; DTD present and ignored; an element the mapper had to skip |
| `unsupported-version` | `parse` | reader registry (ADR-0003) | root or `SchemaVersion` that no reader accepts, including the DEXPI XML 2.x stub in v1 |
| `xsd-unavailable` | `parse` | reader, stage 3 | the XSD for the file's `SchemaVersion` is not configured or not found |
| `internal-error` | `internal` | engine, orchestration and builder | an exception in a stage or rule, a malformed violation, a builder invariant failure (FR-RUL-006); exit code 3 (ADR-0011 §5) |
| `layer-skipped` | `internal` | engine | a rule layer could not be produced for a file, so its rules did not run (ADR-0011 §3) |

Severities of reserved findings are fixed in code; `internal-error` is `critical` (ADR-0011 §5).

### 3. HTML report (FR-REP-003)

File `report.html`: one self-contained file, inline CSS and a small inline script for filtering, no external
resource references (citation links to sources are plain `<a href>` text, not loaded). Rendered by project code
from the same report object as the JSON, so the counts agree by construction (a test parses the HTML with
`html.parser` and compares counts with the JSON). All dynamic text goes through `html.escape(quote=True)`; the
embedded data (if any) is JSON with `</` escaped. Findings are ordered as in the JSON; the table is filterable by
severity, category and kind. Per finding: rationale, source keys (resolved to reference text from the catalogue;
FR-REP-008), fix hint, and a link to the KG node when the visualisation exists (FR-REP-007). No template engine.

### 4. SARIF 2.1.0 (Should; FR-EXP-006, OQ-3)

File `findings.sarif`, written when `--sarif` (or `outputs: [sarif]`) is set; not a release blocker. Proposed
mapping (UNVERIFIED against the schema until Phase 3):

- `version: "2.1.0"`, `$schema` the OASIS schema URL, one `run` per analyser invocation.
- `tool.driver`: `name` `dexpi-kg-analyser`, `version`, `rules` built from the catalogue entries that fired
  (`id`, `name`, `shortDescription` from `title`, `fullDescription` from `rationale`, `help` from `fixHint`,
  `properties` with `category`, `kind`, `sources`).
- `result`: `ruleId`, `message.text`; `level` from severity (`critical` to `error`, `important` to `warning`,
  `minor` to `note`; a table fixed here so that rule authors do not choose per rule);
  `locations[0].physicalLocation.artifactLocation` (`uri` relative, `uriBaseId` `%SRCROOT%`) with `region.startLine`
  only when a line is known; the XPath as a logical location name; `partialFingerprints` with the `findingId`
  under a versioned key; suppressed findings with a `suppressions` entry (kind `external`).
- Parse findings for files that could not be read still carry `artifactLocation`.
- The output is produced by the same sorted, deterministic JSON writer; the test validates it with `jsonschema`
  against the official schema fetched by a script (skipped, with a reason, when absent).

### 5. Turtle (FR-EXP-001, FR-EXP-004, FR-EXP-005)

- Hand-written writer, `kg.ttl`, UTF-8. Prefix block in fixed order: `rdf`, `rdfs`, `owl`, `xsd`, `dcat`, `dcterms`,
  `prov`, `skos`, then the project prefixes `dkg` (term namespace) and `id` (instance namespace) of ADR-0005. Subjects sorted by IRI; for each subject `a` first, then predicates sorted by
  prefixed name, objects sorted by their serialised form; one predicate-object list per subject ending in ` .`.
  No blank nodes (every KG element has an IRI, ADR-0005), so there is no blank-node labelling to stabilise.
- Literals: strings through Turtle `ECHAR`/`UCHAR` escaping (`\\`, `\"`, `\n`, `\r`, `\t` and `\uXXXX` for control
  characters), always with `"..."` single-line form; typed literals use `xsd:integer`, `xsd:decimal`, `xsd:boolean`,
  `xsd:string` implicit; language tags only from `GenericAttribute@Language` and only if syntactically valid,
  otherwise dropped with an export-manifest warning. A numeric literal that does not match its XSD lexical form is
  written as a plain string and counted (RDF 1.1 allows ill-typed literals but tools warn; [rdf11-concepts]).
- Class and property definitions come from the schema in ADR-0004/0006 and are written once, in the same file
  (FR-EXP-001: "defined in the schema's namespace").
- **RDF view** (review 025 Q19). The writer is two functions: `rdf_view(view, schema, run) -> Iterator[Triple]`
  yields the triples in the sorted order above, and the serialiser writes them. The rule engine's `kg` layer gets
  the same iterator for the RDF-view rules (ADR-0011 §3), so the rules check exactly what the Turtle file contains.
- **RDF metadata vocabulary** (FR-EXP-005; review 025 m5). This is the one place that fixes which term carries
  which version and licence; ADR-0004 §5, ADR-0005 §7 and ADR-0007 §5 and §6 refer here. Checked against DCMI
  Metadata Terms (`dublin_core_terms.ttl`, read 2026-10-08) and DCAT 3 (W3C Recommendation 22 August 2024, read
  2026-10-08).

  | Resource | Triples |
  |---|---|
  | Ontology `{base}def/` | `a owl:Ontology`; `owl:versionInfo` the KG schema version (`schema.version`, e.g. `"0.1.0"`); `dcterms:title`; `dcterms:license <https://spdx.org/licenses/Apache-2.0>` (the vocabulary is part of the tool). No `owl:versionIRI` (ADR-0005 §7) |
  | Dataset `id:n<dataset>` | `a dcat:Dataset, prov:Entity`; `dcterms:title`; `dcterms:conformsTo <{base}def/>` (the schema the data follow; its version is the ontology's `owl:versionInfo` in the same file); `dcterms:source` each `SourceDocument` (which carries `dkg:dexpiVersion`); `prov:wasGeneratedBy` the build activity; `dcterms:license <dataLicense>` **only** when `export.dataLicense` is configured |
  | Build activity `id:n<build>` | ADR-0007 §5: `a prov:Activity`; `prov:used`; `prov:wasAssociatedWith`; `prov:startedAtTime` (the `buildTimestamp`, under the toggle) |
  | Tool agent `id:n<agent>` | `a prov:SoftwareAgent`; `dcterms:title "dexpi-kg-analyser"`; `dkg:analyserVersion`; `dcterms:license <https://spdx.org/licenses/Apache-2.0>` (the tool licence, NFR-LIC-001) |

  Terms deliberately **not** used: `dcterms:hasVersion`, because DCMI defines it as "A related resource that is a
  version, edition, or adaptation of the described resource" and says it "is intended to be used with
  non-literal values", so it cannot carry a version string; `dcat:version` ("The version indicator (name or
  identifier) of a resource", range `rdfs:Literal`), because the dataset has no version of its own and the two
  versions that matter already have one term each (`owl:versionInfo` on the ontology, `dkg:analyserVersion` on
  the agent). `dcterms:license` has range `dcterms:LicenseDocument` and DCMI recommends identifying the licence
  document with a URI, hence the SPDX IRI. `dcterms:conformsTo` is the DCAT 3 property for "the model, schema,
  ontology, view or profile that the cataloged resource content conforms to".

### 6. GraphML (FR-EXP-002, FR-EXP-005)

`kg.graphml`: `<graphml>` with `<key>` declarations first (sorted by `id`), graph-level `<data>` entries for
the metadata items under these key names: `toolLicense`, `analyserVersion`, `kgSchemaVersion`, `dexpiVersions`
(canonical JSON array, as in the findings JSON), `dataLicense` (only when configured) and `buildTimestamp` (under
the toggle), `edgedefault="directed"`,
`<node id>` ordered by node key, `<edge id>` ordered by (source, target, type, edge key), explicit edge ids to
keep parallel edges (a P&ID graph is a multigraph: ADR-0004). Property types map to `boolean`, `int`, `long`, `double`,
`string`; labels and the relationship type are data keys, named per ADR-0006.

### 7. Neo4j import (FR-EXP-003, FR-EXP-005)

Directory `neo4j/`:

- `nodes_<Label>.csv`, one per primary label (sorted), and `rels_<TYPE>.csv`, one per relationship type. Headers use
  `:ID(<id-space>)` (the id space is the dataset), `:LABEL`, `:START_ID(...)`, `:END_ID(...)`, `:TYPE`
  and typed property columns; property names are ADR-0006's. No array columns: every schema property is
  single-valued and `json` properties are `string` columns holding canonical JSON (as in GraphML). Rows are sorted
  by `:ID`; UTF-8, `\n`, all string fields quoted, embedded quotes doubled.
- `import.sh`: the `neo4j-admin database import full` command with these files, in fixed order
  (POSIX shell; Windows users copy the command from `README.txt` written next to it). Optional `load.cypher`
  (`LOAD CSV`) is a Could.
- `manifest.json`: metadata under the GraphML key names of section 6 (`toolLicense`, `analyserVersion`,
  `kgSchemaVersion`, `dexpiVersions`, `dataLicense` when configured), counts of nodes and relationships per label and
  type, escaped or replaced characters, and `buildTimestamp` under the toggle. The count test compares these counts with the CSV
  row counts and the in-memory graph (FR-EXP-003).

### 8. Orchestration and layout

Module `dexpi_kg/export/`: `jsonio.py` (canonical JSON writer), `findings.py`, `html_report.py`, `sarif.py`,
`turtle.py`, `graphml.py`, `neo4j.py`, `safe_write.py`; each exporter is a pure function from the report or
`GraphView` to bytes, plus one I/O function. Exporters are registered by name so that `--format` can select them
and adding one does not change the others. Golden files per exporter and per fixture class (minimal,
equipment-only, full) live under `tests/export/graph/golden/` (FR-EXP-004) and are produced only from public or synthetic
fixtures (NFR-TEST-004).

## Consequences

- No runtime dependency is added by this ADR: the writers are project code on top of the standard library.
  Dev-only additions: `jsonschema` (validate findings and SARIF), `rdflib` (parse Turtle in tests), and `networkx` (read
  GraphML in tests) unless ADR-0004 makes the last a runtime dependency. Versions and licences are in the
  handoff table.
- Hand-written serialisers can be wrong in corners. The mitigation is round-trip tests with independent readers
  (`rdflib`, `networkx`, `jsonschema`) and Hypothesis tests on awkward strings, which also serve the builder's
  property tests (NFR-TEST-002).
- Byte-identity restricts what exporters may use (no unordered iteration, no locale, no absolute paths). The
  determinism test (NFR-DET-001) guards this.
- The findings schema becomes an interface: the version rules above apply from the first release.
- `networkx` 3.7 (latest) needs Python 3.12 or newer, while 3.5 and 3.6 need 3.11 and 3.4.x needs 3.10 or newer
  (PyPI `requires_python`, 2026-10-07). If NetworkX is adopted (ADR-0004) the version range must allow a release
  that supports Python 3.11, or NFR-PORT-001 is violated.
- SARIF stays an optional exporter; its mapping can change without a findings-schema major version.

### Open issues

1. ~~FR-EXP-005 wording.~~ Closed by the user on 2026-10-08 (review 025 Q14): the tool licence goes on the tool
   resource; a data licence is written only through `export.dataLicense`.
2. ~~ADR-0004 to ADR-0007 dependencies.~~ Reconciled in brief 026 (Context).
3. The SARIF mapping, the Neo4j header grammar (confirmed, amendment of 2026-12-26) and the exact Turtle vocabulary terms need verification against the
   primary sources in Phase 3 (UNVERIFIED above).

## Sources

- [sarif210]: OASIS, *SARIF Version 2.1.0*, https://docs.oasis-open.org/sarif/sarif/v2.1.0/sarif-v2.1.0.html,
  accessed 2026-10-07; read through a summarising tool, so status `partial` (already in `docs/sources.md` as UNVERIFIED).
- [neo4j-import] (new): Neo4j Operations Manual, "Import", https://neo4j.com/docs/operations-manual/current/import/ and
  "neo4j-admin database import", https://neo4j.com/docs/operations-manual/current/tools/neo4j-admin/neo4j-admin-import/,
  accessed 2026-10-07, `partial` (summarising fetch; header grammar not obtained).
- [rdf11-concepts]: in `docs/sources.md`.
- [pypi-metadata] (new): PyPI JSON metadata for `rdflib` 7.6.0 (BSD-3-Clause; requires `pyparsing`, MIT),
  `jsonschema` 4.26.0 (MIT; requires `attrs`, `referencing`, `rpds-py`, `jsonschema-specifications`, all MIT),
  `networkx` 3.7 (BSD-3-Clause), https://pypi.org/pypi/<name>/json, accessed 2026-10-07.
- [dcmi-terms] (to add to `docs/sources.md`): DCMI Usage Board, *DCMI Metadata Terms*, 2020-01-20,
  https://www.dublincore.org/specifications/dublin-core/dcmi-terms/ and the RDF file `dublin_core_terms.ttl`,
  accessed 2026-10-08 (definitions of `dcterms:hasVersion`, `license`, `conformsTo`, `source`, `title`).
- [dcat3]: W3C, *Data Catalog Vocabulary (DCAT) - Version 3*, W3C Recommendation 22 August 2024,
  https://www.w3.org/TR/vocab-dcat-3/, accessed 2026-10-08 (`dcat:Dataset`, `dcat:version`, `dcat:hasVersion`,
  `dcterms:conformsTo` and `dcterms:license` usage notes, `prov:wasGeneratedBy` on datasets).
- Review 025 (M1, M2, M3, m5, m6, m7, m14, Q14, Q19) and brief 026.
- Requirements: FR-REP-001 to FR-REP-009, FR-EXP-001 to FR-EXP-007, FR-KG-003, FR-KG-006, NFR-DET-001, NFR-PERF-001,
  NFR-LIC-001, NFR-PORT-001, NFR-EXPL-001, NFR-TEST-002, NFR-TEST-004; §8 (finding fields); §10 OQ-3.
- Brief §8.2 (category E), §9 (outputs, determinism).

## Amendment 2026-10-08: the `findingId` hashing input (brief 040)

Section 2 says that `findingId` is hashed over the rule identifier, a NUL byte and "the location key", but it
does not say how the location fields are joined (handoff 034). The decision above is unchanged. This
amendment fixes the input, so that the identifier is stable across runs and independent of absolute paths.

- The hashed text is the UTF-8 encoding of four parts joined by the NUL character (U+0000): the rule
  identifier (`ruleId`), `location.file`, a field name and a value.
- `location.file` is the path relative to the input root with `/` separators, or the pseudo-path `run:`.
- The field name and value come from the first location field that is present, in this order: `elementId`,
  `xpath`, `line` (the value is the line number in decimal), `iri`. When none of the four is present, the
  field name is `message` and the value is the finding message. This extends the original wording ("for a
  run-scoped finding without `iri`, the `message`") to file-scoped findings that carry no detail, such as an
  empty file, so that two such findings of one rule in one file still differ by message and not only by suffix.
- Naming the field keeps a line number from colliding with an element identifier of the same text.
- The identifier is `F-` followed by the first 16 hexadecimal characters of the SHA-256 digest.
- Identifiers that are equal within one report receive the suffix `.2`, `.3` and so on, in the sorted order
  of the findings (section 1, rule 6). The sort only uses the message and the evidence text to break ties
  that remain after `findingId`, so the result does not depend on the order in which findings were produced.

The definition is also written in the `description` of `src/dexpi_kg/schemas/findings.schema.json` and in the
module documentation of `src/dexpi_kg/export/findings.py`.

## Amendment 2026-10-12: `files[].versionNote`, findings schema 1.1.0 (brief 069)

A file whose `SchemaVersion` is a further patch level of a known value (for example `4.2.1`) is read as
that family. The optional string `files[].versionNote` says so and that the exact release is unknown; the
HTML report prints it as a line below the file's row. It is a note, not a finding, and does not enter any
count. The field is optional, so this is a MINOR change: `schemaVersion` of the report is `1.1.0`.

## Amendment 2026-10-12: the `findingId` of a rule with emission `per-file` (brief 071)

META-FAIR-013 (version 2.0.0, user decision of 2026-10-12) reports one finding per file whose message lists every
missing item of the dataset declaration. The finding has no location detail (no `elementId`, `xpath`, `line` or
`iri`: the dataset declaration is part of the RDF view, not of the input file, and it is not a node of the
knowledge graph, so requirement FR-REP-007 gives it no `iri`). Under the amendment of 2026-10-08 its identifier
would be hashed over the message, so adding or removing one missing item would give a "new" finding.

- A catalogue rule may declare `detection.emission: per-file`: it reports at most one finding per file, which lists
  every problem the rule found.
- For a finding of such a rule with none of the four location fields, the field name is `emission` and the value
  is `per-file`, so the hashed text is `ruleId NUL file NUL emission NUL per-file`. The identifier depends on the
  rule and the file only.
- A location field, when present, still comes first, and every other rule keeps the message as before: the
  identifiers of all other findings are unchanged (checked on the fixture folders `public`, `synthetic`, `broken`
  and `rules` by brief 071).
- The findings JSON format does not change (no field is added or removed), so `schemaVersion` stays `1.1.0`. The
  definition is in the module documentation of `src/dexpi_kg/export/findings.py`; the `description` of
  `src/dexpi_kg/schemas/findings.schema.json` still states the definition of 2026-10-08 (see handoff 071, open
  question 1).
  This is resolved by the amendment of 2026-10-13.

## Amendment 2026-10-13: the `findingId` description, findings schema 1.2.0 (brief 074)

User decision of 2026-10-13 on review 073, minor finding m3: the `description` of
`src/dexpi_kg/schemas/findings.schema.json` is corrected before the rule freeze, so that it states the identifier
rule as implemented. When none of `elementId`, `xpath`, `line` and `iri` is present, the field name is `emission`
with the value `per-file` for a rule whose catalogue `detection.emission` is `per-file`, and `message` with the
finding message for every other rule (amendment of 2026-10-12).

- No field is added, removed or renamed, and no identifier changes; only the published text changes. A consumer
  that recomputes identifiers from the schema text would get a different value from version 1.1.0, so the
  correction is versioned: it is a MINOR change, and `schemaVersion` of the report is `1.2.0`. The versioning
  rule in section 2 now names this case (MINOR also for a corrected definition in the schema text).
- The schema snapshot test (`tests/export/findings/test_findings_report.py`) carries the new hash, and a test
  checks that the description names the per-file case.

## Amendment 2026-10-19: drawing pages, side-by-side view and `--no-drawing` (brief 086)

Architecture decision record 0012 (decisions 4, 8 and 9) adds two pages to the outputs of `dexpi-kg analyse`:
`drawing.html` (the file's own drawing from its Proteus graphics, with the highlight read from `#node=`) and
`view.html` (the drawing and the knowledge graph side by side). Requirements FR-VIZ-006 to FR-VIZ-008.

- **Layout.** The pages are written once per input file that gave a knowledge graph, always with that file's own
  graph (a Proteus `ID` is unique only within its file), next to the graph page that shows that file:

  | Run | Graph page | Drawing pages |
  |---|---|---|
  | One graph (one file, or several of which only one gave a graph) | `graph.html` | `drawing.html`, `view.html` in the output folder |
  | Several graphs | `graphs/<file>/graph.html` | `graphs/<file>/drawing.html`, `graphs/<file>/view.html` |
  | `--combined` (any number of files, even one) | `graph.html` (combined) | `drawings/<file>/drawing.html`, `drawings/<file>/view.html` |

  With `--combined` the drawing's graph link and the side-by-side view's graph pane lead to the combined
  `graph.html` (`../../graph.html`, one level more per folder in the file's relative path); this works because the
  combined graph keeps every file's node identifiers. A file that gave no graph gets no drawing pages; a file with
  a graph but no Proteus graphics gets `drawing.html` with a notice. The folders and page names are checked with
  the safe-path check before the first write, like every other output.
- **Report links.** In `report.html` every finding with a node or edge identifier whose file has drawing pages
  gets "show in drawing" and "show side by side" after "show in graph", with the same percent-encoded fragment
  `#node=<identifier>`. Findings without an identifier, and run-wide findings, get neither.
- **`graph.html` fragment.** `#node=<identifier>&hops=<n>` (n from 1 to 8) also applies the neighbourhood filter
  around the node on load; a plain `#node=` is unchanged.
- **`--no-drawing`** (option of `analyse`) and `drawing = false` in the `[output]` table of the configuration file
  leave out both pages and the two report links. `build-kg` writes no drawing pages (it writes no findings). The
  effective configuration in `findings.json` names `output.drawing` only when it is `false`, so the configuration
  hash of a default run is unchanged.
- **Determinism.** Both pages are deterministic (NFR-DET-001): two runs with `--no-timestamp` give byte-identical
  output trees, per file and combined (`tests/cli/test_drawing_outputs.py`). `view.html` is self-contained like
  `graph.html` and `report.html`: no network resource, one inline script allowed by its hash.
- **Golden files.** `tests/cli/golden/complete_plant_tree.json` gains `drawing.html` and `view.html`; the hashes of
  `graph.html` (viewer script) and `report.html` (the new links) changed; `findings.json` and every export are
  unchanged.

## Amendment 2026-10-19: the XML source page and `--no-source` (brief 089)

User request of 2026-10-19: from an element or a finding, see the XML lines that define it, and read the whole
file. Requirement FR-VIZ-009.

- **Page.** `source.html` shows the input file's text with line numbers, opened at `#node=<identifier>` (the
  lines of the node's element from its start tag to its end tag), `#line=<n>` or `#line=<n>-<m>`;
  `#node=<identifier>&line=<n>-<m>` highlights the lines and keeps the node for the links to the other pages.
  Only the lines in view are put into the document, so files of hundreds of thousands of lines open in well
  under a second. Plain-text search, "go to line", findings marked in the line-number column, links to the
  report and to the file's side-by-side, drawing and graph pages. Self-contained like the other pages: no
  network resource, one inline script allowed by its hash, every text escaped.
- **Layout.** `source.html` goes into the same folder as the file's drawing pages (amendment of brief 086): the
  output folder for one graph, `graphs/<file>/` for several, `drawings/<file>/` with `--combined`. As for the
  drawing, only files that gave a knowledge graph get one, and the page name is checked with the safe-path check
  before the first write.
- **Links.** `report.html`: every finding whose location has lines in its file (by XPath, element `ID` or line)
  gets "show in XML" (`source.html#node=<identifier>&line=<n>-<m>`, or `#line=` alone without a node).
  `drawing.html`: a header link "XML source" and "show in XML" for the element in focus. `graph.html`: "show in
  XML" in the node panel (the page data names the source page of each file, `meta.sourcePages`). `view.html`:
  an XML panel under the two panes (about a third of the height, collapsible) that follows the selection, with
  the element's lines for the elements with findings and the line range and a link to `source.html` for any other
  element, plus a header link "XML source". Inside `view.html` the pane links open in place of the view.
- **Copy of the input.** The output now holds a full copy of each input file's text (about 1.3 times the file
  size for a large file). `--no-source` (option of `analyse`) and `source = false` in the `[output]` table of the
  configuration file leave the page and every link to it out. The effective configuration in `findings.json`
  names `output.source` only when it is `false`, so the configuration hash of a default run is unchanged.
  `build-kg` writes no source page. The local user interface already keeps the input file in its run folder.
- **Reading once.** The file is read once per run for all of this, from the tree the reader already parsed.
- **Determinism and golden files.** Two runs with `--no-timestamp` give byte-identical trees
  (`tests/cli/test_source_outputs.py`). `tests/cli/golden/complete_plant_tree.json` gains `source.html`; the hashes
  of `drawing.html`, `graph.html`, `report.html` and `view.html` changed; `findings.json` and every export are
  unchanged. Finding line numbers are not changed (lines above 65 535 are handled in a later brief).

## Amendment 2026-10-20: the link names (brief 095)

Wording only; no decision changes. Since brief 091 every page that shows an element or a finding
(`report.html`, `graph.html`, `drawing.html`, `view.html`, `source.html`) offers one link set, defined once in
`src/dexpi_kg/viz/navigation.py`, with the words **Report, Graph, Drawing, Side by side, XML**, in that order. A
view that was not written (`--no-drawing`, `--no-source`) is left out of the set. Read the link names in the
amendments above as follows:

| Earlier words in this record | Name on the pages since brief 091 |
|---|---|
| "show in graph" | Graph |
| "show in drawing" | Drawing |
| "show side by side" | Side by side |
| "show in XML", and the header link "XML source" | XML |
| the header links of `view.html` ("Findings report", "Drawing alone", "Knowledge graph alone", "XML source") | the link set: Report, Graph, Drawing, Side by side, XML |

The fragments are those of the amendments above, plus `#finding=<finding identifier>` on the Report and XML links
of a finding (brief 091): `report.html#finding=<id>&node=<id>` marks the finding's row, and
`report.html#node=<id>` shows the findings of that element.

## Amendment 2026-12-22: causes, findings schema 1.4.0 (record 0013)

Record 0013 groups the findings into causes after the rules have run. The findings JSON gets two
optional members, so this is a MINOR change and `schemaVersion` of the report is `1.4.0`:

- the top-level array `causes`, one object per cause (`causeId`, `ruleId`, `title`, `signature`,
  `classification`, `explanation`, `severity`, `count`, `files`, `findingIds`, and when classified
  `classifiedBy`, `reason`, `source`, `knownCauseEntry`, `recogniser`), in the order of record 0013,
  decision 7;
- the member `causeId` of every kept finding (not of a suppressed one).

`causeId` is `C-` and the first 16 hexadecimal characters of the SHA-256 of the canonical JSON of the
cause's signature (record 0013, decision 4); the schema `description` states it. No other member, no
`findingId`, no order and no count changes. `report.html` gets a Causes section after the summary;
section 3 above is otherwise unchanged (`tests/causes/test_cause_outputs.py` checks that every
finding is in exactly one cause and that the flat list keeps every finding).

**Migration.** A consumer of schema 1.3.0 can ignore the two new members; one that validates with
`additionalProperties: false` against the 1.3.0 schema must take the 1.4.0 schema. The effective
configuration gets a `causes` table only when a known-causes file is given, so `configHash` of a run
without one is unchanged.

## Amendment 2026-12-26: own rules, findings schema 1.5.0 (record 0015)

Findings of a user's own rule file have the category `own` and the kind `own`. Both values are new, so
this is a MINOR change and `schemaVersion` is `1.5.0`. `summary.byCategory.own` and `summary.byKind.own`
are written only when there are such findings. `configuration.rules.ownRules` names the rule file, its
SHA-256, its rules and the built-in rules it changes, only when a file is used, so `configHash` of a run
without one is unchanged.

**Migration.** A consumer that switches on `category` or `kind` must accept `own`; one that validates
against the 1.4.0 schema must take the 1.5.0 schema.

## Amendment 2026-12-26: the Neo4j import was run on Neo4j 5.26

The export was imported with `import.sh` into Neo4j 5.26.35 Community and compared with the in-memory graph:
the 35 public DEXPI 1.3 files as one graph, C01V04 alone, the public DEXPI 2.0.1 reference diagram, and the
synthetic 1.3 and 1.4 files. Nodes, relationships, labels, relationship types and every property value were
equal, so the header grammar of section 7 is confirmed. Quotes, line breaks, backslashes, empty strings and
non-Latin text also came through unchanged.

The run found one defect. `neo4j-admin` writes `import.report` to the current folder, and `import.sh` changes to
the export folder, so the import failed (exit code 70) when the Neo4j user could not write there. `import.sh`
now passes `--report-file` with a temporary file and prints its path. `README.txt` describes the option for
those who type the command themselves.
