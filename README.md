# dexpi-kg-analyser

Builds a knowledge graph (KG) from DEXPI P&ID files (Proteus XML, DEXPI 1.3; DEXPI 2.0 planned) and
analyses it for:

- DEXPI and XML conformance problems,
- P&ID topology and connectivity problems,
- KG-quality pitfalls (orphans, dangling references, naming violations, …),
- gaps in metadata, provenance and FAIR-readiness.

Each finding comes with a severity, location, rationale and the source that justifies the rule.

> **Status:** Phase 3 (core build) is complete. The tool reads DEXPI 1.3 and 1.4 files, builds the
> knowledge graph and exports it (Turtle, GraphML, Neo4j comma-separated files, JavaScript Object
> Notation and a HyperText Markup Language report). **Phase 4 (the analysis rules) is in progress**:
> `dexpi-kg analyse` runs the rule engine and the rules implemented so far, and
> `dexpi-kg rules list` shows which catalogue rules are implemented.

## Quick start

```sh
uv sync
.venv/bin/dexpi-kg --version
make xsd     # fetch the Proteus XML schemas into .cache/proteus-xsd/ (needs the network once)
make check
```

`make check` fails when the schema cache is missing, and so does `pytest` for every test that needs
it, because such tests would otherwise skip and the check would pass without them. To check without
the cache on purpose, set `ALLOW_MISSING_XSD=1` (for example `make check ALLOW_MISSING_XSD=1`); the
skipped tests are then listed in the pytest summary. Continuous integration runs `make xsd` first.

## Benchmark and property tests

`make bench` writes synthetic plants of 50 000 and 100 000 plant items into `.cache/bench/`
(git-ignored), runs the whole pipeline on each and prints the wall time and peak memory per stage, with the rule
stage as its own stage and the ten slowest rules listed.
It exits with a non-zero code when 50 000 items take more than 120 seconds or 4 GB, or when the time
for 100 000 items is more than 2.5 times that for 50 000 (requirements NFR-PERF-001 and NFR-PERF-002).
It takes about six minutes and is not part of `make check`. The generator is
`scripts/gen_bench_plant.py`: the same item count and seed give a byte-identical file. On Windows the
peak memory is reported as not available and the memory limit is not asserted.

`make check` also runs Hypothesis property tests of the knowledge graph builder
(`tests/kg/test_kg_properties.py`, 40 generated plants per property): determinism, no dangling
edges, every node typed, full provenance and an origin on every edge.

## Output folder

The `--out` folder is laid out by the number of graphs that were built, not by the number of input
files:

- One graph gives its outputs (`kg.ttl`, `kg.graphml`, `neo4j/`, `graph.html`) directly in the output folder. That is
  the case for a single input file, and also whenever `--combined` is given.
- Several graphs give the outputs of each in `graphs/<file>/`, named by the path of the file relative to
  the input folder.
- A file that gives no graph is not counted. For example, a folder with one valid file and one empty
  file gives one graph, so its outputs go directly in the output folder, and the empty file appears
  only in the findings.
- `--combined` builds one graph for all files instead of one per file.
- `findings.json` and `report.html` are always directly in the output folder.
- `graph.html` is the interactive graph page: it works offline, highlights the findings, and each
  finding with a node in `report.html` links to that node. With `--combined` there is one page for all
  files; `build-kg` writes it without findings. Above `graph_node_limit` nodes (setting in the `[output]`
  table of the configuration file, default 5 000) it shows only the nodes with findings and their
  neighbours and says so. See `docs/visualisation.md`.
- Existing files with the same name are overwritten. Other files in the folder are left in place.
- Nothing is written outside the output folder. The tool refuses to write through a symbolic link that
  leaves the folder it writes to, through a symbolic link that points to nothing, and through a
  symbolic link at the name of a file it writes (even if the link stays inside the output folder). The
  report names and the graph folders are checked before the first write, so such a refusal leaves no
  new output. A refusal at a file inside a graph folder is found only when that file is written, so
  the reports and earlier graphs can already be on disk.

This behaviour is a user decision of 2026-10-09 and may be revisited later.

## Known limitations (version 1)

- **Unmapped input.** The reader and the knowledge graph builder do not yet map the following. Each is
  counted as unmapped in the mapping coverage of the run and is never silently lost:
  - Proteus XML attributes of plant items, such as `Status`, `Revision`, `Specification`,
    `StockNumber` and the `TagName` attribute;
  - `Node@Name`;
  - the second and later `PersistentID` elements of an element (only the first is kept);
  - the plant data elements of `PlantItem`, such as `NominalDiameter`, `Description`, `Weight` and
    `Rating`;
  - `Note` (DEXPI 1.4);
  - the electrical actuating classes (`ActuatingElectricalSystem`, its components and
    `ActuatingElectricalFunction`).
- **Display names have no language tag.** Display names copied from input files are written as
  plain literals, because their language is unknown. Only the knowledge graph schema's own terms are
  expected to carry a language tag (rule NAME-ID-021).
- **Version inconsistencies are not yet reported.** A file that mixes versions, for example a
  `MeasuringSystem` element in a DEXPI 1.3 file, is read, and the unmapped element is recorded. The
  finding itself comes from the rules in Phase 4.
- **Neo4j import.** The option `--multiline-fields=true` and the header format of the Neo4j export
  were checked against the Neo4j 5 Operations Manual (see `docs/sources.md`, key `neo4j-import`),
  but the import has not been run against a Neo4j installation. Run it once before the first release.

## Repository map

| Path | What |
|---|---|
| `src/dexpi_kg/` | Library and CLI |
| `rules/catalogue.yaml` | Single source of truth for analysis rules (Phase 2) |
| `docs/` | Requirements, architecture, ADRs, research, sources, licenses |

## License

Apache-2.0
