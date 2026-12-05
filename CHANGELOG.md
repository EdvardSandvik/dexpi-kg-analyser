# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.9.0] - 2026-10-13

Rule freeze (Phase 6): the rule catalogue (version 1.4.0, 87 active rules) is frozen at the tag `v0.9.0-rules-frozen`. Later rule changes need a justification from the specification or a cited source.

### Added
- The reader accepts a further patch level of a known `SchemaVersion` (for example 4.2.1 or 4.1.2) as that version family, validates the file against the schema of the known value, and records a note that the exact release is unknown. The note is the optional field `files[].versionNote` of `findings.json` (findings schema 1.1.0) and a line in `report.html`; it is not a finding.
- The catalogue schema requires `withdrawn_reason` and `withdrawn_on` for a rule with the status `withdrawn`.
- `graph.html` has a clustered view, "Clustered (force directed)", like the default view of the prototype notebook: a force-directed layout in which the composition relationships pull every part close to its owner (equipment with its nozzles, piping network systems with their segments and items, instrumentation functions with their parts). The start is seeded, so the same page always gives the same picture. It is the default arrangement; `#layout=dagre` opens the layered view. Finding marks are three quarters of their earlier size, and the clustered view leaves more space around nodes with many parts. Vendored cytoscape-fcose 2.2.0 with cose-base 2.2.0 and layout-base 2.0.1 (MIT), pinned and hashed (amendment 3 of decision record 0010).

### Changed
- A folder input takes files whose extension is `.xml` in any letter case (`.XML`, `.Xml`); before, they were skipped without a message.
- Rule catalogue 1.4.0. DEXPI-CONF-015 (1.1.0) checks only the predefined data attributes, the `GenericAttribute` children of `GenericAttributes` with `Set="DexpiAttributes"`: its source, DEXPI specification 1.3 section 3.3.4, gives the unit requirement for those attributes only. A numeric value without a unit in a custom attribute set (specification 1.3 section 3.4) or in a tool-specific set is no longer reported. The 35 official examples give no finding before and after (user decision of 2026-10-13 on review 073).
- Findings schema 1.2.0: the `description` of `findings.schema.json` now states the `findingId` rule as implemented, including the case of a rule with emission `per-file` (field `emission`, value `per-file`). No field and no identifier changes; the version rule names a corrected definition as a minor change (amendment of 2026-10-13 to decision record 0009).
- Rule catalogue 1.3.0. META-FAIR-013 (2.0.0) reports one finding per file instead of one per missing item: its message lists every missing item of the dataset declaration in a fixed order (title, description, creator or publisher, issued or modified date). On the 35 official examples it gives 35 findings instead of 105. Its finding identifier depends on the rule and the file only, so it stays the same when an item is added or removed (new catalogue emission value `per-file`; amendment of 2026-10-12 to decision record 0009). The identifiers of all other findings are unchanged.
- `report.html` shows the name of each category next to its letter in the "By category" counts table and in the category filter (for example "A: DEXPI conformance (DEXPI-CONF)", "parse: reading the file"). The names are in `category_names` of `rules/catalogue.yaml`, which `docs/rules/` uses too. `findings.json` is unchanged.
- Rule catalogue 1.2.0. One definition of the version family is used by DEXPI-CONF-005 (2.1.0), DEXPI-CONF-007 (1.2.0), the reader and the schema validation: levels are compared as digit strings without leading zeros (`1.03`, `01.3` and `4.01` are no version values, so DEXPI-CONF-005 now reports them), and a fixed trailing `.0` is not widened.
- DEXPI-CONF-001 (1.1.0) gives no finding for the schema validator's fixed-value error on `PlantInformation@SchemaVersion` when the file's value is in the same family as the schema's fixed value (`4.2.0` against the 4.2 schema); every other schema error still counts.
- A configuration that names a withdrawn rule is refused with exit code 2 and a message that says the rule is withdrawn and since when.
- `graph.html` on large pages: when the page is already filtered to findings and their neighbours, one notice bar carries the zoom hint and there is no filter button; when no node or edge carries a finding, the hint has no filter button. `scripts/fetch_viz_vendor.py` writes `vendor/versions.json` from the lock file. `docs/visualisation.md` shows a large file with the real rules (`graph-rules-large.png`).
- Rule catalogue 1.1.0: DEXPI-CONF-005 (2.0.0) accepts a release of the fixed `ApplicationVersion` (`1.3.1` for `1.3`) and no longer reports the official examples; the known deviations KD-1, KD-2 and KD-5 are withdrawn.

### Removed
- The breadth first, concentric, circle, grid and old force-directed arrangements of `graph.html`; the layered (dagre) arrangement stays as the second choice.
- DEXPI-CONF-006 is withdrawn (87 active rules and one withdrawn): the reader derives the DEXPI version from `SchemaVersion` and reads only the family of 4.1, 4.1.1, 4.2 and 4.2.0, so the rule could not fire on any file the reader accepts. A wrong `SchemaVersion` is still `unsupported-version`; a `SchemaVersion` that does not go with the `ApplicationVersion` is DEXPI-CONF-007. A configuration that names DEXPI-CONF-006 is now an error.

## [0.6.0] - 2026-10-11

### Added
- Phase 5 visualisation:
  - `graph.html`: one self-contained, offline page per graph with the findings overlay (colour by class, severity by border colour and shape, heuristics labelled, inferred edges dashed, arrows on directed relationship types), search, layouts, filters, a node-information panel, a path finder and component statistics;
  - findings in `report.html` link to their node in `graph.html`;
  - large graphs open readably, and above a configurable node limit (`output.graph_node_limit`, default 5 000) a filtered view of the nodes with findings and their neighbours;
  - vendored Cytoscape.js 3.34.3 and cytoscape-dagre 4.0.1 (MIT), pinned and hashed, fetched with `make viz-vendor`;
  - `docs/visualisation.md` with screenshots.
- The rule engine attaches each finding to the node of its element in the knowledge graph, so findings can be drawn and cross-referenced.

### Changed
- Containment relationships are documented as directed from owner to part (requirement FR-KG-011).
- Every output reports the package version from one source; the package version now follows the release tags.

### Fixed
- Findings about blank nodes in the RDF view get the same identifier in every run.
- The pre-commit whitespace hooks no longer modify vendored files in nested `vendor/` folders.

## [0.5.0] - 2026-10-11

### Added
- Phase 4 rules:
  - the rule engine (architecture decision record 0011, amendments 1 and 2): rules registered against the catalogue, severity, kind and sources taken only from the catalogue and the configuration, error isolation, deterministic finding order, suppression of overlapping findings, known deviations, and run-scoped findings;
  - all 88 catalogue rules (category A 33, C 19, D 23, E 13), each with a positive and a negative fixture; rule catalogue 1.0.0;
  - generated rule documentation in `docs/rules/` (`make rules-docs`, checked for drift);
  - `dexpi-kg rules list` shows which rules are implemented;
  - the official-examples baseline, with counts per example and rule (`make baseline`);
  - `make bench`: a deterministic generator for synthetic plants of 50 000 and 100 000 items, with time and memory limits;
  - Hypothesis property tests for the knowledge graph builder.

### Changed
- `analyse` runs the rules; `build-kg` builds graphs without running them.
- The build and the exports are about two to three times faster, with byte-identical output.
- `make check` requires the Proteus XML schema cache (`make xsd`) unless `ALLOW_MISSING_XSD=1` is set.
- DEXPI-CONF-017 and -020 accept the class and attribute identifiers of both DEXPI 1.3 and 1.4, because the official 1.3.1 examples use 1.4 spellings (user decision).

### Fixed
- A symbolic link loop at or below `--out` is a usage error (exit code 2), not an internal error.
- User-supplied XML schemas with a document type declaration are refused before compilation.
- Refusal messages name the right folder or link, and a refusal leaves no fresh reports behind.

## [0.4.0] - 2026-10-09

### Added
- Phase 3 core build:
  - readers for DEXPI 1.3 and 1.4 (Proteus 4.1, 4.1.1 and 4.2), with safe XML parsing, validation against the Proteus XML schemas (fetched, not vendored, with an in-memory fix for 4.1.1 and 4.2), and a registered stub for DEXPI 2.x;
  - the canonical model, and knowledge graph schema 0.2.0 with a loader, naming checks and generated documentation (`docs/kg-schema.md`);
  - the knowledge graph builder, with stable hashed identifiers, full provenance on every node and edge, statistics, projections, and query functions for the 27 competency questions;
  - exporters for Turtle, GraphML and Neo4j (CSV files with an import script);
  - TOML configuration, `findings.json` with its JSON Schema, and a self-contained `report.html`;
  - the `dexpi-kg` command-line tool (`analyse`, `build-kg`, `rules list`, `--version`) and the `analyse()` library function.
- Synthetic DEXPI 1.3 and 1.4 fixtures and 16 broken-file fixtures, plus golden files for the model, the knowledge graph, the exports and the command-line output.

### Security
- Safe parsing: no entity expansion and no network or file access through document type declarations.
- Outputs cannot be written outside the output folder, including through symbolic links.
- References in user-supplied XML schemas are confined to the schema's own folder.

## [0.3.0] - 2026-10-08

### Added
- Phase 2 architecture: nine architecture decision records, now accepted. They cover version support, the knowledge graph data model, identifiers, naming conventions, provenance, the parser, the output formats, the visualisation library and the rule engine design.
- Knowledge graph schema (`src/dexpi_kg/schema/kg_schema.yaml`) and the architecture description.
- DEXPI 1.3 and 1.4 class, attribute, enumeration and unit tables, with association types (`src/dexpi_kg/spec/`), plus a check script and tests.
- Rule catalogue 0.3.0: 88 rules in categories A, C, D and E, with a JSON Schema and a catalogue test.
- Requirements draft 5 (116 active requirements).

### Changed
- Rule category B (piping and instrumentation diagram topology) is withdrawn by user decision. The analyser flags faults that can be traced in the file or the knowledge graph; it does not judge engineering design. Three former checks return as category A observations (DEXPI-CONF-031 to -033).

## [0.2.0] - 2026-10-07

### Added
- Research notes: DEXPI spec digest, public examples inventory and the prototype notebook review (a pyDEXPI evaluation and literature notes were also written; they are not published).
- Requirements baseline (draft 3.1): 93 FR, 24 NFR and 27 competency questions, with a traceability matrix and known deviations.
- Public fixtures: 35 DEXPI 1.3.1 TrainingTestCases examples (CC BY 4.0), plus the DEXPI 2.0.1 reference P&ID and XSD.
- Bibliography in `docs/sources.md`, with verification statuses.

### Changed
- The version scope is extended to DEXPI 1.3.x and 1.4, with 2.x to follow.

## [0.1.0] - 2026-10-07

### Added
- Repository skeleton: `src/` layout, uv, ruff, mypy --strict, pytest with coverage, pre-commit and GitHub Actions CI.
- Process documentation: original brief, journal, ADR-0001 and ADR-0002.
