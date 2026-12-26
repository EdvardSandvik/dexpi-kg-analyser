# Architecture

Status: current for the release candidate of version 1.0.0 (Phase 7, brief 095, 2026-10-20). First
written as a draft in brief 020 (kg-architect, 2026-10-07), reviewed in review 025 (Phase 2 gate) and
revised for its conditions in brief 026 (2026-10-08); the components of Phase 7 (drawing view, XML source
view, exact element lines, links between the views, local user interface) were added in brief 095. This
document describes the components of dexpi-kg-analyser, how data flows between them, where the system can
be extended, and how it handles errors, determinism and performance. Decisions are recorded in
architecture decision records (ADRs, `docs/adr/`); this document summarises them and links to them.

| ADR | Decision | Author |
|---|---|---|
| [0001](adr/0001-record-architecture-decisions.md) | ADRs for every significant decision | author |
| [0002](adr/0002-tooling-and-project-layout.md) | uv, hatchling, ruff, mypy --strict, pytest, `src/` layout | author |
| [0003](adr/0003-dexpi-version-support.md) | One reader per DEXPI version over a shared Proteus core; one version-neutral canonical model | kg-architect |
| [0004](adr/0004-kg-data-model.md) | Typed canonical model, in-memory NetworkX multigraph behind a wrapper, exporters to RDF and property graphs | kg-architect |
| [0005](adr/0005-identifier-policy.md) | One w3id.org namespace; opaque hash IRIs from document key and element key; no versions in IRIs | kg-architect |
| [0006](adr/0006-naming-conventions.md) | PascalCase / UPPER_SNAKE_CASE / camelCase, mechanical mapping to RDF, enforced by tests | kg-architect |
| [0007](adr/0007-provenance.md) | Shared provenance records in memory, flat properties in GraphML and Neo4j, IRI-identified reifiers in RDF | kg-architect |
| [0008](adr/0008-parser-choice.md) | Own lxml reader: safe parse, non-gating XSD validation, own reference resolution; follows ADR-0003's reader design | backend-developer |
| [0009](adr/0009-output-formats.md) | Hand-written deterministic writers for findings JSON, HTML, SARIF, Turtle, GraphML, Neo4j CSV; the finding object, reserved IDs and RDF metadata vocabulary | backend-developer |
| [0010](adr/0010-visualisation-library.md) | Vendored Cytoscape.js in one self-contained HTML file, fed by a plain data structure with schema names | viz-developer |
| [0011](adr/0011-rule-engine-design.md) | Catalogue-driven rule engine: four layers, isolated execution, deterministic findings, exit codes | rules-engineer |
| [0012](adr/0012-drawing-view-and-local-user-interface.md) | Own renderer of the Proteus graphics (`drawing.html`), the side-by-side view (`view.html`), and a local user interface on a standard-library server bound to `127.0.0.1` (`dexpi-kg serve`) | project author, with user decisions |

Records 0001 to 0011 were accepted with the Phase 2 gate (user approval of 2026-10-08, reviews 025 and
031). Record 0012 is accepted for the user decisions it records (2026-10-12, 2026-10-18); its design
details are the author's proposal as built by briefs 083 to 093.

Later decisions are amendments at the end of the record they change; where an amendment differs from the
text above it, the amendment applies:

| Record | Amendments |
|---|---|
| 0003 | 2026-10-08 the association lookup as built (briefs 037, 038); 2026-10-12 one version family, patch levels of a known `SchemaVersion` (brief 069) |
| 0004 | 2026-10-08 input faults and the builder as built (brief 038); 2026-10-09 measured benchmark (brief 045); 2026-10-10 build and export speed-up (brief 051); 2026-10-10 cache lifetimes and a faster RDF view (brief 059) |
| 0008 | 2026-10-08 Proteus schema compilation, the readers as built (brief 037); 2026-10-12 schema selection for a patch level (brief 069); 2026-10-19 element lines from the file's text (brief 090) |
| 0009 | 2026-10-08 the `findingId` hashing input (brief 040); 2026-10-12 `files[].versionNote`, findings schema 1.1.0 (brief 069); 2026-10-12 the `findingId` of a per-file rule (brief 071); 2026-10-13 the `findingId` description, findings schema 1.2.0 (brief 074); 2026-10-19 drawing pages, side-by-side view and `--no-drawing` (brief 086); 2026-10-19 the XML source page and `--no-source` (brief 089); 2026-10-20 the link names of brief 091 (brief 095) |
| 0010 | 1 (2026-10-11, brief 062) the dagre build; 2 (2026-10-11, brief 065) review 064 conditions; 3 (2026-10-12, brief 070) the clustered view and the fcose layout; 4 (2026-10-12, brief 072) the bars above the graph |
| 0011 | 1 (2026-10-09, brief 047) open questions of handoff 046; 2 (2026-10-10, brief 055) one RDF view per graph; 3 (2026-10-11, brief 063) findings attached to nodes by the engine; 4 (2026-10-13, brief 076) references to unmapped elements; 5 (2026-10-13, brief 077) the drawn connection of a signal line |
| 0012 | 2026-10-20 the link names of brief 091 (brief 095) |

The KG schema is [`src/dexpi_kg/schema/kg_schema.yaml`](../src/dexpi_kg/schema/kg_schema.yaml);
`docs/kg-schema.md` is generated from it in Phase 3 (FR-KG-007).

## 1. Components

```
src/dexpi_kg/
  api.py          analyse(path, config) -> AnalysisResult; the public library API (FR-API-001..003)
  cli.py          dexpi-kg analyse | build-kg | rules list | serve | --version (FR-CLI-001..006)
  config/         load, merge (CLI > file > defaults), validate; effective-config hash (FR-CFG-*)
  readers/        sniff.py, registry.py, base.py, xmlsafe.py, xsd.py, coverage.py, proteus/ (core,
                  profile, graphics, associations, v1_3, v1_4), dexpi_xml/ (2.x stub)  ADR-0003, ADR-0008
                  elementlines.py: exact first and last line of every element (brief 090)
  spec/           DEXPI class, attribute, enumeration and unit tables per version (brief 018)
  model/          canonical model: frozen dataclasses, ElementKey, references, provenance records
  schema/         kg_schema.yaml, its loader, naming checks and the generator of docs/kg-schema.md
  kg/             builder, KnowledgeGraph wrapper, IRI minting, projections, statistics    ADR-0004/5/7
  rules/          rule engine and rule implementations; catalogue in rules/catalogue.yaml  ADR-0011
                  (DEXPI-CONF-036 and -037 read the drawing model through RawXmlAccess.drawing() and
                  draws_itself(); the import of drawing/ is deferred, and drawing/ in turn imports viz/
                  and export/ for its page writer, so the rules layer depends on them at run time)
  causes/         grouping of findings into causes after the rules: signatures, causeId, the
                  declarations of rules/causes.yaml, the known-causes file and the recogniser
                  instrument-supply on the drawing model (types only from drawing/)     ADR-0013
  export/         jsonio, findings, html_report, turtle, graphml, neo4j, safe_write   ADR-0009
                  (SARIF, FR-EXP-006, is a "should" and is not built in version 1)
  viz/            build_view_data() and the self-contained HTML graph with findings overlay ADR-0010
                  navigation.py: the one link set Report, Graph, Drawing, Side by side, XML (brief 091)
  drawing/        graphics reader, drawing model, SVG writer, drawing.html, view.html,
                  element details (briefs 083, 086 to 088, 093)                        ADR-0012
  source/         text decoding, element line ranges, source.html and the view.html XML panel
                  (briefs 089, 090)                                                     ADR-0009 amendment
  ui/             dexpi-kg serve: server, security checks, runs, pages (brief 084)      ADR-0012
```

| Component | Input | Output | Must not |
|---|---|---|---|
| **Sniffer** | file path | `SourceSignature` (root, `SchemaVersion`, `ApplicationVersion`) or a finding | load the whole file; raise |
| **Reader registry** | signature | the first matching `ReaderSpec` of the fixed `READERS` tuple, or an `unsupported-version` finding | depend on rules or exporters |
| **Readers** (`proteus-1.3`, `proteus-1.4`, `dexpi-xml-2` stub) | file, signature, `ReaderContext` | `ReadResult` (ADR-0003): canonical model with element keys, resolved references, unresolved-reference records and provenance; reader findings (`parse`, `unsupported-version`, `xsd-unavailable`); XSD result; raw-XML view for category A; mapping-coverage counts (FR-ING-011) | leak XML types into the model (FR-MOD-001) |
| **Canonical model** | from a reader | typed, immutable entities; JSON dump for golden tests (FR-MOD-004) | contain format-specific constructs (node indices, `<Connection>`) |
| **KG builder** | canonical model, schema, run metadata | `KnowledgeGraph` (NetworkX `MultiDiGraph` keyed by IRI) plus build findings | add any label, type or property not in the schema (FR-KG-001) |
| **KnowledgeGraph** | | read API: `nodes`, `edges`, `out_edges`, `in_edges`, `properties`, `provenance`, `projection`, `stats` | be mutated after the build |
| **Rule engine** | catalogue, effective config, `KnowledgeGraph`, canonical model, and for category A the raw XML/XSD result | findings | let one rule's exception stop the others (FR-RUL-006); let non-A rules import readers (FR-RUL-007) |
| **Exporters** (`export/`) | `GraphView` (sorted), schema, run metadata | `kg.ttl`, `kg.graphml`, Neo4j folder with manifest (names in ADR-0009); the `rdf_view()` triple iterator that the rule engine also reads | read the model, the XML or global state; write outside `--out` (FR-EXP-007) |
| **Reporters** (`export/`) | findings, run metadata | `findings.json`, `report.html` (a SARIF file was planned as optional and is not built in version 1) | reorder findings non-deterministically (FR-REP-004) |
| **Viz** | `GraphView`, schema, findings report | `build_view_data()` gives the ADR-0010 data structure; rendered to `graph.html` (self-contained) | load anything from the network (FR-VIZ-003) |
| **Element lines** (`readers/elementlines.py`) | the file's text and the parsed tree | the first line of the start tag and the last line of the end tag of every element; the reader's provenance lines, the schema validation lines and the source view use them (record 0008, amendment of 2026-10-19) | disagree with the parsed tree: when the scan does not match, the reader falls back to the parser's lines and says so in `versionNote` |
| **Graphics reader and drawing writer** (`drawing/`) | the parsed XML tree (a second pass), the knowledge graph for titles and neighbours, the findings | a `DrawingModel` (sheet, primitives, element boxes); deterministic SVG; `drawing.html` and `view.html` per file (record 0012 decisions 5 to 9) | change the canonical model, the knowledge graph or any finding (presentation only); load anything from the network |
| **XML source view** (`source/`) | the file's text, the element lines, the findings | `source.html` (virtual list of the text with line numbers, search, findings marked) and the excerpts of the XML panel of `view.html` (FR-VIZ-009) | interpret the text (it is only decoded and split); be written with `--no-source` |
| **Navigation link set** (`viz/navigation.py`, `viz/templates/navigation.js`) | the pages written for a file and the switched-off views | the one ordered link set Report, Graph, Drawing, Side by side, XML on every page and panel, with `#node=` and `#finding=` fragments (brief 091) | offer a link to a view that was not written |
| **Local server** (`ui/`) | uploads from the browser on the same machine | a run folder `runs/<date>-<time>-<random>/` with `input/`, `out/` (the `analyse` command run in-process) and `run.json`; the home screen and the run page (FR-UI-001, FR-UI-002) | listen on anything but `127.0.0.1`; serve files outside the runs' `out/` folders; add a dependency beyond the standard library |
| **CLI / API** | arguments or a config object | files or an in-memory `AnalysisResult`; exit code | show a traceback (FR-CLI-006) |

## 2. Data flow

```mermaid
flowchart LR
    IN[/"input file or directory<br/>(sorted *.xml, FR-ING-001)"/] --> SN[Sniffer]
    SN -->|SourceSignature| REG{Reader registry}
    REG -->|"PlantModel, 4.1 / 4.1.1"| R13[Proteus 1.3 reader]
    REG -->|"PlantModel, 4.2 / 4.2.0"| R14[Proteus 1.4 reader]
    REG -->|"Model (2.x)"| R2[DEXPI XML 2.x reader<br/>v1: stub]
    REG -->|other| F0[(findings)]
    XSD[["XSD per SchemaVersion<br/>(fetched, not vendored)"]] -.-> R13 & R14
    SPEC[["spec/ class tables"]] -.-> R13 & R14
    R13 & R14 & R2 -->|"canonical model<br/>+ findings"| CM[Canonical model]
    CM --> KB[KG builder]
    SCH[["schema/kg_schema.yaml"]] -.-> KB
    KB --> KG[(KnowledgeGraph<br/>NetworkX MultiDiGraph)]
    KG --> RE[Rule engine]
    CM --> RE
    R13 & R14 -.->|"raw XML / XSD result<br/>(category A only)"| RE
    CAT[["rules/catalogue.yaml<br/>+ effective config"]] -.-> RE
    RE --> F0
    KG --> EX[Exporters]
    SCH -.-> EX
    EX --> TTL[/kg.ttl/] & GML[/kg.graphml/] & NEO[/Neo4j CSV + script + manifest/]
    F0 --> REP[Reporters]
    REP --> JS[/findings.json/] & HT[/report.html/]
    KG --> VZ[Viz]
    F0 --> VZ
    VZ --> GH[/graph.html/]
    TXT[/"file text"/] --> EL[Element lines]
    EL -.->|"exact lines"| R13 & R14
    R13 & R14 -.->|"parsed tree<br/>(second pass)"| DR[Graphics reader<br/>drawing/]
    KG -.->|"titles, neighbours"| DR
    F0 --> DR
    DR --> DH[/drawing.html/] & VH[/view.html/]
    EL --> SV[XML source view<br/>source/]
    F0 --> SV
    SV --> SH[/source.html/]
    NAV[["navigation link set<br/>Report, Graph, Drawing,<br/>Side by side, XML"]] -.-> HT & GH & DH & VH & SH
    UI[Local server<br/>dexpi-kg serve] -->|"uploads, runs analyse"| IN
```

`drawing.html`, `view.html` and `source.html` are written by `analyse` only (not by `build-kg`), once per
input file that gives a knowledge graph, beside the file's `graph.html` (with `--combined` in
`drawings/<file>/`); `--no-drawing` and `--no-source` leave them and their links out (record 0009,
amendments of 2026-10-19). The local server is a front end only: it stores the uploaded files in a run
folder and runs the same `analyse` command on them.

Per input file, the pipeline runs sniff, read, build, rules; files are independent (one KG per file by
default, requirements OQ-1). A combined graph (opt-in) is the union of per-file graphs, which share no
IRIs because document keys differ (ADR-0005, FR-KG-008). Exporters, reporters and viz run once per
output set, after all files.

**Where findings come from.** Findings have two sources only: the catalogue rules of categories A, C, D
and E (ADR-0011), and the reserved IDs of the readers and the engine (ADR-0009 §2). The P&ID topology
category B was dropped by the user on 2026-10-08: the analyser flags faults that can be traced in the
file or in the KG it builds, and does not judge engineering design. The topology itself
(`CONNECTED_TO`, `FLOWS_TO`, item order, components, unconnected nozzles) stays in the KG, where the
competency queries of §7, `stats()` and the visualisation use it for exploration; no rule turns it into
findings.

## 3. Extension points

| To add | Do | Do not touch | Test that guards it |
|---|---|---|---|
| A reader (new DEXPI version or format) | Add a module under `readers/` with a profile and, if needed, hook overrides; add one `ReaderSpec` to the registry tuple | builder, exporters, rules, existing reader modules | FR-ING-006 (dummy reader flows through), FR-ING-014 (1.x module hashes unchanged) |
| A rule | Add the entry to `rules/catalogue.yaml` (id, kind, sources, fixtures, ...), implement the detection function registered under that id, add one positive and one negative fixture; when its evidence names one element or differs by serialisation, declare its cause pattern in `rules/causes.yaml` (ADR-0013) | the KG schema (unless the rule needs a new property, which is a schema change) | FR-RUL-001, FR-RUL-004 meta-tests |
| An exporter | Implement `Exporter.export(view, schema, run_metadata, out_dir)` and register it | the KG, the builder | golden-file test per exporter (FR-EXP-004), FR-KG-004 provenance re-load test |
| A KG class, relationship type or property | Add the entry to `kg_schema.yaml` (name, label, definition, DEXPI link, domain/range, properties), map it in the builder, add a CQ or rule that uses it | IRI derivation | naming and label tests (ADR-0006), FR-KG-001, schema-utilisation report (FR-RUL-C3) |
| An inferred relationship | New type named `INFERRED_...` with `basis: heuristic`, edges with `origin: inferred`, `derivationMethod`, `confidence`; off by default | any spec-defined type | FR-MOD-007, FR-KG-011 |

The schema has a semantic version (`schema.version`). Adding a class, type or property is a minor
change; renaming or removing one, or changing an IRI derivation, is a major change with an ADR.

## 4. Error handling: never crash, always report

- Every stage returns its result together with a list of findings; findings are the only error
  channel towards the user (FR-REP-006).
- **Per file**: a malformed, unreadable, empty or non-DEXPI file gives a parse or detection finding,
  and the run continues with the next file (FR-ING-005). A well-formed but XSD-invalid file is still
  read where the offending elements can be skipped (FR-ING-004); each skipped element gives a finding.
- **References**: an unresolved `FromID`, `ToID`, `ItemID`, `FromNode` or `ToNode` becomes an
  `UnresolvedReference` node and a finding, never an exception (FR-ING-007).
- **Stage boundaries**: the orchestration in `api.py` wraps each stage per file (sniff, read, build) and
  each rule (FR-RUL-006); an unexpected exception becomes an `internal-error` finding with the stage or
  rule id and the exception type, and the remaining stages and rules still run where their inputs exist.
- **Reserved finding IDs** (not catalogue rules; the one list is ADR-0009 §2): `parse`,
  `unsupported-version` and `xsd-unavailable` (category `parse`), `internal-error` and `layer-skipped`
  (category `internal`). They have no `kind`. Findings that belong to no input file carry the pseudo-path
  `run:` in `location.file`.
- **Builder invariants**: an IRI collision (ADR-0005), an undefined label, type or property, or a
  domain/range violation that the builder detects (FR-KG-001) gives an internal-error finding; the
  offending element is not added. These indicate analyser bugs; the self-check (FR-RUL-009) keeps them
  at zero on all fixtures.
- **Exit codes** (FR-CLI-002): 0 success, 1 findings at or above `--fail-on`, 2 usage or configuration
  error (including duplicate document keys, invalid tag regexes and a malformed `SOURCE_DATE_EPOCH`),
  3 internal error. As decided in ADR-0011 §5, **any** `internal-error` finding gives exit code 3, after
  all outputs have been written; `parse`, `unsupported-version` and `xsd-unavailable` findings do not by
  themselves change the exit code. No traceback is shown for codes 1 and 2 (FR-CLI-006); code 3 prints
  a one-line message and points to a log.
- Safe parsing (no external entities, no network, size and depth limits) is ADR-0008's (FR-ING-010,
  NFR-ROB-002).

## 5. Determinism

Same input and configuration give byte-identical outputs, timestamps excepted and switchable
(NFR-DET-001, FR-CLI-003). The design rules:

1. **Inputs**: files are processed in lexicographic order of their POSIX relative paths (FR-ING-001).
2. **Identity**: IRIs depend only on document key, element key and relationship type (ADR-0005); never
   on absolute paths, object identity, `hash()`, `PYTHONHASHSEED`, dict or set order, or time.
3. **Ordering**: every output iterates in a defined order: nodes and edges by IRI, properties by name,
   findings by (file, severity, rule id, location) (FR-REP-004); no output iterates a `set`. JSON is
   written with sorted keys and fixed separators.
4. **Values**: no absolute paths in any output (`sourceFile` is relative, ADR-0007; path settings in
   the embedded configuration are relativised or written as `<external>`, ADR-0009 §1 rule 4); numbers
   have a fixed format (`confidence` with three fractional digits, ADR-0009 §1 rule 2);
   `genericAttributes` is canonical JSON (schema `json` datatype); XSD finding messages are built from
   stable libxml2 fields (ADR-0009 §1 rule 8); an edge derived more than once keeps the provenance of
   the first derivation in document order (ADR-0007 §1).
5. **Time**: one timestamp per run, `buildTimestamp`, from `SOURCE_DATE_EPOCH` if set, else the clock;
   absent everywhere with `--no-timestamp`. ADR-0007 §2 is the single statement of this rule, including
   the complete list of places where the value is written.
6. **Algorithms**: rules that pick representatives (e.g. a component's "first" node) choose by IRI;
   layouts in the viz use fixed seeds or precomputed positions (ADR-0010).
7. **Tests**: FR-KG-002 (IRIs across directories and hash seeds), NFR-DET-001 (`diff -r` of two output
   trees), golden files per exporter (FR-EXP-004), Hypothesis property tests for the builder
   (NFR-TEST-002).

## 6. Performance

Target: 50 000 elements built, analysed and exported in at most 120 s and 4 GB (NFR-PERF-001,
provisional), with linear scaling (NFR-PERF-002).

- **Reading**: a streaming sniff of the file head, then one full parse into an lxml tree, which is
  held while the file is mapped and its category A rules run (ADR-0008 §2, with a memory trigger for a
  two-pass design); dict indices from ID to element key make reference resolution linear.
- **Building**: one pass over the model; nodes and edges keyed by IRI in dicts; provenance shared per
  document (ADR-0007). A scratch benchmark of the author (ADR-0004; 2026-10-07, i7-6700HQ, Python
  3.11) built a synthetic KG of 50 000 items (155 001 nodes, 242 500 edges) in 4.5 s with NetworkX,
  ran weakly connected components and degree in 0.5 s, and peaked at 432 MB; 100 000 items took
  9.7 s and 837 MB. SHA-256 hashing for IRIs dominated the build time.
- **First `make bench` (2026-10-09, brief 045)**: 50 000 plant items took 105.3 s in total and peaked at
  1.98 GB (read 7.1 s, build 34.0 s, export 63.7 s; no rules yet); 100 000 items took 211.1 s and
  3.33 GB; the ratio is 2.01. The thresholds are met, with 15 s of margin for the rule engine. The
  Turtle export (about 35 s) is the largest single cost. Reference machine: Intel Core i7-6700HQ,
  16 GB, macOS (Darwin 21.6.0), Python 3.11.4. Details: ADR-0004, amendment of 2026-10-09.
- **Speed-up of build and export (2026-10-10, brief 051)**: at 50 000 plant items the build fell from
  33.4 s to 8.7 s and the export from 62.2 s to 36.4 s (100 000 items: 18.1 s and 79.5 s), by
  memoising schema lookups, caching prefix matching in the Turtle writer and sharing one property scan
  between GraphML and Neo4j; no output byte changed. Details: ADR-0004, amendment of 2026-10-10.
- **Phase 7 (2026-10-19, briefs 086 to 090)**: with the drawing, side-by-side and XML source pages,
  `make bench` gives 50 000 items in 92.66 s with a peak of 2.71 GB, and 100 000 items in 185.51 s and
  4.63 GB, ratio 2.00 (handoff 090). The source page adds about 5 s per 50 000 items to the export stage
  (handoff 089); a file without graphics keeps only what its notice shows in `drawing.html` (brief 087).
- **Rules**: each rule should be linear or `O(E log E)` on the KG; rules work on schema projections
  (`projection(name)`, NetworkX views, no copies) and on indexes the engine builds once per file
  (ADR-0011 §8). Rules that cannot meet NFR-PERF-002 are listed here after the first `make bench`.
- **Exports**: streamed writers over sorted iterators (ADR-0009); the Turtle export is the largest
  (about five extra triples per edge for provenance, ADR-0007).
- **Escape hatch**: if `make bench` fails the target, `kg/` can swap NetworkX for rustworkx (measured
  7x faster on components, 22 % less memory) without touching rules or exporters, because they use
  only the wrapper API (ADR-0004).

## 7. Competency questions mapped to the schema

Each CQ of requirements §7 is answered by the schema elements below (names are final, replacing the
provisional ones in §7). "Projection" refers to the `projections` section of the schema. Every CQ gets
an executable query test in `tests/kg/test_kg_competency.py` (FR-KG-010). The CQs that used to trace to the
withdrawn rule category B (CQ-01, 02, 04 to 10, 20, 25) keep their schema mapping below and are
exploration queries: where a question needs a working definition (a "process connection", a "declared
terminator", a direction "contradiction"), the query test states it, and no rule reports the result.

| CQ | Question (short) | Schema elements that answer it | Note |
|---|---|---|---|
| CQ-01 | Unconnected nozzles of equipment X | `Equipment` -`HAS_NOZZLE`-> `Nozzle` with no `CONNECTED_TO` and no incoming `HAS_SOURCE_ITEM` / `HAS_TARGET_ITEM` | projection `pipingConnectivity` |
| CQ-02 | Instrumentation functions without process connection | `ProcessInstrumentationFunction` whose `HAS_SIGNAL_GENERATING_FUNCTION` children have no `HAS_SENSING_LOCATION`, whose `HAS_ACTUATING_FUNCTION` children have no `HAS_ACTUATING_LOCATION` and no path `FULFILLED_BY` -> `ActuatingSystem` -`HAS_SYSTEM_COMPONENT`-> `ActuatingSystemComponent` -`REFERS_TO`-> `PipingComponent` (the operated valve, schema 0.2.0), and whose signal lines (`HAS_LOGICAL_START` / `HAS_LOGICAL_END`) reach no such function | projection `instrumentation`; the query test fixes the working definition of "process connection" |
| CQ-03 | Source element of node N | provenance properties `sourceFile`, `sourceLine`, `sourceXpath`, `sourceElementId` (via `KnowledgeGraph.provenance`) | ADR-0007 |
| CQ-04 | Segments with a missing start or end | `PipingNetworkSegment` without `HAS_SOURCE_ITEM` or without `HAS_TARGET_ITEM` | **partial in the KG**: a segment with no `<Connection>` at all is told apart only through the canonical model (see below) |
| CQ-05 | Elements downstream of nozzle N | `FLOWS_TO` paths from `Nozzle` N; `CONNECTED_TO` pairs without `FLOWS_TO` are reported as direction unknown | projection `flowNetwork`; `directionEvidence` on each edge |
| CQ-06 | Lines ending without nozzle, open end or terminator | `PipingNetworkSegment` chain ends (`HAS_ITEM.order`, `CONNECTED_TO`) that are not a `Nozzle`, `PipeOffPageConnector` or `PropertyBreak` and have no `HAS_SOURCE_ITEM` / `HAS_TARGET_ITEM` | the query test fixes the working definition of "declared terminator" |
| CQ-07 | Tag numbers on more than one element | the class's `identifier_property` (`tagName`, `subTagName`, `pipingComponentNumber`, `processInstrumentationFunctionNumber`, ...) grouped by value within one `sourceFile` | schema field `identifier_property` |
| CQ-08 | Equipment, valves or instruments without tag | `Equipment` without `tagName`; `PipingComponent` without `pipingComponentNumber`; `ProcessInstrumentationFunction` without `processInstrumentationFunctionNumber` | valves: filter `PipingComponent` by `dexpiClass` with the brief 018 class table |
| CQ-09 | Disconnected sub-networks and sizes | connected components of projection `processTopology` (`CONNECTED_TO`, `HAS_NOZZLE`, `HAS_CHAMBER`, `HAS_SUB_EQUIPMENT`) | `KnowledgeGraph.stats()` (FR-KG-009) |
| CQ-10 | Equipment without nozzles | `Equipment` without outgoing `HAS_NOZZLE` | |
| CQ-11 | Orphan nodes | nodes of any class with degree 0 over all relationship types | composition edges (`HAS_PLANT_ITEM` etc.) attach every element, so a KG orphan signals a builder fault; topology isolation is CQ-01/CQ-09 |
| CQ-12 | Nodes with degree above T | degree over all relationship types, or over a projection | threshold from config (FR-CFG-003) |
| CQ-13 | Schema classes and types without instances | `classes` and `relationships` of the schema versus label and type counts (`stats()`) | abstract classes count instances of their subclasses (open issue) |
| CQ-14 | Nodes or edges lacking provenance | the provenance properties (`group: provenance`, `required: true`) on every node and edge; `buildTimestamp` only when enabled | |
| CQ-15 | Duplicated DEXPI IDs; references to missing IDs | `sourceElementId` values occurring on more than one node of one `sourceFile` (their element keys carry `~k`, ADR-0005); `UnresolvedReference` with `referenceAttribute` in {`FromID`, `ToID`, `ItemID`} via `HAS_UNRESOLVED_REFERENCE` | |
| CQ-16 | Tags not matching the configured pattern | `identifier_property` values against the configured regex | config FR-CFG-004; the tag-pattern rule NAME-ID-019 is disabled by default (user decision 2026-10-08) and the user enables it with a project regex |
| CQ-17 | Missing drawing/plant metadata | `DexpiModel` (`originatingSystem`, `originatingSystemVendor`, `originatingSystemVersion`, `exportDate`, `exportTime`), `MetaData` (`drawingNumber`, `revisionNumber`, `creationDateRepresentation`, ...) via `HAS_METADATA`, `Drawing` (`drawingName`, `drawingRevision`) via `HAS_DRAWING` | |
| CQ-18 | Functions of loop L and their signal links | `InstrumentationLoopFunction` -`INCLUDES_FUNCTION`-> `ProcessInstrumentationFunction`; their `HAS_SIGNAL_CONVEYING_FUNCTION` children and those children's `HAS_LOGICAL_START` / `HAS_LOGICAL_END`; since schema 0.2.0 also the Proteus attachment of each signal line (`HAS_SOURCE_ITEM` / `HAS_SOURCE_NODE` / `HAS_TARGET_ITEM` / `HAS_TARGET_NODE` to `SignalNode`s) and, for control loops, the operated valve (`FULFILLED_BY` -> `ActuatingSystem` -`HAS_SYSTEM_COMPONENT`-> `ActuatingSystemComponent` -`REFERS_TO`-> `PipingComponent`) | fully answerable for control loops since schema 0.2.0 |
| CQ-19 | Valves on segment S in order | `PipingNetworkSegment` -`HAS_ITEM` {`order`}-> `PipingComponent`, filtered by `dexpiClass` (valve classes from the brief 018 table) | |
| CQ-20 | Segments whose flow direction contradicts a neighbour | `FLOWS_TO` edges of two segments meeting at a shared chain element in opposite senses; `flowDirection`, `dualFlow` on `PipingNetworkSegment`; `HAS_NODE.flowRole` for component-level evidence | the query test fixes the working definition of a contradiction |
| CQ-21 | DEXPI version and generating tool | `SourceDocument.dexpiVersion`, `fileFormat`; `DexpiModel.originatingSystem`, `originatingSystemVendor`, `originatingSystemVersion`, `schemaVersion`, `applicationVersion` (via `HAS_MODEL`) | |
| CQ-22 | Findings for element N | not in the KG by design (requirements OQ-3 default): findings JSON `location.iri` joined on the node or edge IRI (ADR-0009, FR-REP-007) | **answered outside the KG** (see below) |
| CQ-23 | Names violating the convention | `conventions` regexes applied to `classes`, `relationships`, `properties` of the schema | ADR-0006 test |
| CQ-24 | Different IRIs for the same source element in two runs | node IRIs of two builds joined on (`sourceFile`, `sourceXpath`) or (`sourceFile`, `sourceElementId`) | ADR-0005 |
| CQ-25 | Associations without inverse | edges with `declaredBy` = `forward` or `inverse` on `INCLUDES_FUNCTION`, `HAS_LOGICAL_START`, `HAS_LOGICAL_END`, `HAS_SENSING_LOCATION`, `HAS_ACTUATING_LOCATION`, `FULFILLED_BY`, `REFERS_TO` | **partial**: 11 of the 38 association attributes of 1.3 (12 of 43 in 1.4) in schema 0.2.0, listed in the schema field `dexpi.attributes`; `ASSOCIATED_WITH` edges (any of the 53 `Association@Type` values) are not paired (see below) |
| CQ-26 | `FromNode`/`ToNode` not resolving to a process node of the referenced element | for a `PipingNetworkSegment`: `HAS_SOURCE_NODE` / `HAS_TARGET_NODE` targets that are a `SignalNode` or have `nodeType` other than `process`, or are not owned (`HAS_NODE`) by the `HAS_SOURCE_ITEM` / `HAS_TARGET_ITEM` target; `UnresolvedReference` with `referenceAttribute` `FromNode` / `ToNode` (and, since schema 0.2.0, `FlowIn` / `FlowOut` for bad `ConnectionPoints` indices) | signal lines use the same relationship types since schema 0.2.0, so the query filters the domain class |
| CQ-27 | Inferred edges | edges with `origin` = `inferred` (types named `INFERRED_...`) | none in schema 0.1.0, so the query returns an empty set on all fixtures except a test-only inferring component (FR-MOD-007) |

All 27 CQs map to schema elements. Three are **partial by design** (review 025 m15). The FR-KG-010
meta-test list records them with the scope below, and each one's query test asserts exactly that scope,
so a later extension shows up as a test change:

| CQ | Partial coverage | What the query test covers | What would complete it |
|---|---|---|---|
| CQ-04 | "segment with no `<Connection>`" is not a KG fact: such a segment and one whose `<Connection>` has no `FromID`/`ToID` both lack `HAS_SOURCE_ITEM` / `HAS_TARGET_ITEM` | the KG part (missing start or end); the no-`<Connection>` case is a canonical-model query in the same test module | nothing planned: the distinction belongs to the model layer |
| CQ-25 | in schema 0.2.0, 11 association attributes of 1.3 (12 of 1.4) are typed and paired (`declaredBy`) in seven relationship types; all other associations are unpaired `ASSOCIATED_WITH` edges | the seven types | the class tables now carry association types and opposites for all association attributes (handoff 027); promoting more of them to typed, paired relationships is a minor schema change |
| CQ-22 | findings are not KG nodes (OQ-3 default) | a join of `findings.json` `location.iri` with KG IRIs | a findings-in-KG export, if ever wanted (a new ADR) |
